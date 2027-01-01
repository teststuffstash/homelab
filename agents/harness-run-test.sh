#!/usr/bin/env bash
# harness-run-test.sh — the acceptance behaviour suite for agents/harness-run.sh (homelab#5554).
# Runs under `bash agents/harness-run-test.sh` and as the clause-replay suite fixture
# `harness-run-arms` (agents/replay/fixtures/harness-run-arms/fixture.yaml).
#
# The goose arm (homelab#5557) and the opencode arm (homelab#5556) have their own sections at the end; its last leg runs the real binary
# where the image has one and says SKIPPED where it does not.
#
# Covers issue #5554 acceptance items 1–5 directly against PATH stubs (no real LLM calls):
#   1. no gateway-session `agent-codex` / `claude -p` invocation outside harness-run.sh (the
#      coordinator's two non-gateway `claude -p` lines excepted); one function per harness;
#   2. prompt + system text travel by file when they pass 128 KiB; stdin is /dev/null; codex runs
#      `-c allow_login_shell=false -c model_reasoning_effort=medium` before the bypass flag;
#   3. normalized result keys (`is_error`, `result`, `num_turns`, `total_cost_usd`, `usage`,
#      `harness`, `model`) and unreported cost `null` (never 0);
#   4. missing harness on PATH → `is_error:true`, stderr line naming harness + AGENT_COORDINATOR_IMAGE, rc 127;
#   5. optional turn bound → claude `--max-turns`; codex says it has none and uses caller's wall clock.
# Plus the deliverable contract: admission env passed as `KEY=VAL` reaches the harness and the
# script CLI (`bash agents/harness-run.sh <harness>`) leaves/prints one normalized result.

set -uo pipefail

# Hermeticity: ambient launcher / model env on a developer box must never leak into the arms.
unset MODEL PROMPT SYSFILE PERM_MODE RUBRIC_FLAG MCP_FLAG HRUN_MAX_TURNS HRUN_CALLER \
  HRUN_SYS_HEADER HRUN_CLAUDE_FLAGS HRUN_PROMPT HRUN_PROMPT_FILE REVIEW_HARNESS GO_SERVED \
  BASH_ENV OPENCODE_CONFIG OPENCODE_CONFIG_CONTENT HRUN_MCP_CONFIG STUB_OC_RC STUB_OC_EVENTS STUB_OC_STDERR \
  AGENT_GATEWAY_PULL_URL ANTHROPIC_MODEL STUB_CLAUDE_RC STUB_CODEX_RC STUB_CLAUDE_STREAM \
  STUB_CLAUDE_OMIT_COST STUB_GOOSE_RC STUB_GOOSE_EVENTS GOOSE_MAX_TURNS CONTEXT_FILE_NAMES

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
# shellcheck source=agents/harness-run.sh
. "$HERE/harness-run.sh"

PASS=0
FAIL=0
ok()   { PASS=$((PASS + 1)); printf '  ✓ %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); printf '  ✗ %s: %s\n' "$1" "$2"; }

T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT

# ── stubs ─────────────────────────────────────────────────────────────────────────────────────
# One stub dir per harness holds claude / agent-codex shims that record NUL-delimited argv, stdin
# target + read result, and selected env vars, then emit minimal claude/codex outputs.
STUB_ALL="$T/stubs-all"
mkdir -p "$STUB_ALL"
cat > "$STUB_ALL/claude" <<'STUB'
#!/usr/bin/env bash
: "${STUB_DIR:?}"
i=0; for a in "$@"; do i=$((i + 1)); done
{ printf 'argc=%s\n' "$i"; } > "$STUB_DIR/claude.meta"
printf '%s\0' "$@" > "$STUB_DIR/claude.argv0"
{ printf 'fd0=%s\n' "$(readlink /proc/self/fd/0 2>/dev/null || echo '?')"
  if IFS= read -r -t 2 _line; then echo "read=got"; else echo "read=eof(rc=$?)"; fi
} > "$STUB_DIR/claude.stdin"
printf 'ANTHROPIC_BASE_URL=%s\nANTHROPIC_MODEL=%s\n' "${ANTHROPIC_BASE_URL-<unset>}" "${ANTHROPIC_MODEL-<unset>}" >> "$STUB_DIR/claude.meta"
printf '→ stub claude non-json noise\n' >&2
if [ "${STUB_CLAUDE_STREAM:-0}" = "1" ]; then
  echo "claude live stream line"
  exit 0
fi
if [ "${STUB_CLAUDE_OMIT_COST:-0}" = "1" ]; then
  printf '%s\n' '{"type":"result","subtype":"success","is_error":false,"result":"claude ok","num_turns":4,"usage":{"input_tokens":11,"output_tokens":6,"cache_read_input_tokens":2}}'
else
  printf '%s\n' '{"type":"result","subtype":"success","is_error":false,"result":"claude ok","num_turns":4,"total_cost_usd":0.37,"usage":{"input_tokens":11,"output_tokens":6,"cache_read_input_tokens":2}}'
fi
exit "${STUB_CLAUDE_RC:-0}"
STUB
cat > "$STUB_ALL/agent-codex" <<'STUB'
#!/usr/bin/env bash
: "${STUB_DIR:?}"
printf '%s\0' "$@" > "$STUB_DIR/codex.argv0"
{ printf 'fd0=%s\n' "$(readlink /proc/self/fd/0 2>/dev/null || echo '?')"
  if IFS= read -r -t 2 _line; then echo "read=got"; else echo "read=eof(rc=$?)"; fi
} > "$STUB_DIR/codex.stdin"
printf 'WORKDIR=%s\nRUN_LOG=%s\nCODEX_MCP_URL=%s\nOPENAI_BASE_URL=%s\n' \
  "${WORKDIR-<unset>}" "${RUN_LOG-<unset>}" "${CODEX_MCP_URL-<unset>}" "${OPENAI_BASE_URL-<unset>}" > "$STUB_DIR/codex.meta"
echo "→ agent-codex: provider block rendered (stub)"
echo '{"type":"thread.started","thread_id":"stub-thread"}'
printf '%s\n' '{"type":"thread.started","thread_id":"stub-thread"}' \
  '{"type":"item.completed","item":{"id":"item_0","type":"agent_message","text":"codex ok"}}' \
  '{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":40,"output_tokens":7,"reasoning_output_tokens":3}}' > "$RUN_LOG"
exit "${STUB_CODEX_RC:-0}"
STUB
chmod +x "$STUB_ALL/claude" "$STUB_ALL/agent-codex"

# argv_has <argv0-file> <needle> → rc 0 if an exact argv element equals needle
argv_has() {
  local _a
  while IFS= read -r -d '' _a; do [ "$_a" = "$2" ] && return 0; done < "$1"
  return 1
}

# max_arg_len <argv0-file> → longest single argument's byte length on stdout
max_arg_len() {
  local _a _m=0 _n
  while IFS= read -r -d '' _a; do
    _n="$(LC_ALL=C; printf '%s' "${#_a}")"
    [ "$_n" -le "$_m" ] || _m="$_n"
  done < "$1"
  printf '%s' "$_m"
}

# check_stdin_devnull <name> <stdin-file>
check_stdin_devnull() {
  local got
  got="$(cat "$2" 2>/dev/null)"
  case "$got" in
    "fd0=/dev/null"$'\n'"read=eof(rc=1)") ok "$1: stdin is /dev/null (and at immediate EOF)" ;;
    *) bad "$1: stdin is /dev/null" "got: $got" ;;
  esac
}

# ── 1. one function per harness; launchers hold no gateway-session invocation ──────────────────
# Comment lines are dropped first: prose naming a harness is not a call.
n_rev_grep="$(grep -v '^[[:space:]]*#' "$ROOT/agents/reviewer-session.sh" | grep -cE 'agent-codex |claude -p ' || true)"
coord_hits="$(grep -v '^[[:space:]]*#' "$ROOT/agents/coordinator-session.sh" | grep -E 'agent-codex |claude -p ' || true)"
n_coord_hits=0
non_gw_only=1
while IFS= read -r line; do
  [ -n "$line" ] || continue
  n_coord_hits=$((n_coord_hits + 1))
  case "$line" in *COMMON_FLAGS*cat\ /work/coord-run*) ;; *) non_gw_only=0 ;; esac
done <<< "$coord_hits"
if [ "$n_rev_grep" = "0" ] && [ "$n_coord_hits" = "2" ] && [ "$non_gw_only" = "1" ]; then
  ok "acceptance 1: grep finds no gateway-session call in launchers (only coordinator's 2 non-gateway claude -p lines remain)"
else
  bad "acceptance 1: launcher grep" "reviewer hits=$n_rev_grep, coordinator hits=$n_coord_hits (non_gw_only=$non_gw_only): $coord_hits"
fi

f_claude="$(grep -c '^harness_run_claude()' "$HERE/harness-run.sh")"
f_codex="$(grep -c '^harness_run_codex()' "$HERE/harness-run.sh")"
old_fns="$(grep -hE '^(review_codex|coord_codex|codex_result_json)\(\)' "$ROOT/agents/reviewer-session.sh" "$ROOT/agents/coordinator-session.sh" | wc -l)"
if [ "$f_claude" = "1" ] && [ "$f_codex" = "1" ] && [ "$old_fns" = "0" ]; then
  ok "acceptance 1: harness-run.sh holds one function per harness (1 claude, 1 codex); old arm functions gone from launchers"
else
  bad "acceptance 1: one function per harness" "f_claude=$f_claude f_codex=$f_codex old_fns=$old_fns"
fi

if grep -q 'harness_run ' "$ROOT/agents/reviewer-session.sh" && grep -q 'harness_run ' "$ROOT/agents/coordinator-session.sh"; then
  ok "acceptance 1: both launchers call the shared runner"
else
  bad "acceptance 1: launchers call shared runner" "a launcher does not reference harness_run"
fi

# ── 2a + 3 + admission env: large prompt & system by file for BOTH arms, normalized results ────
BIG_Q="$(printf '%*s' 140000 '')"; BIG_Q="${BIG_Q// /Q}"
BIG_S="$(printf '%*s' 140000 '')"; BIG_S="${BIG_S// /S}"
SYS_BIG="$T/sys-big.md"
printf '%s\n' "$BIG_S" > "$SYS_BIG"
[ "$(wc -c < "$SYS_BIG")" -gt 131072 ] && ok "setup: system file exceeds 128 KiB ($(wc -c < "$SYS_BIG") bytes)" || bad "setup: big sysfile" "too small"

# codex, large prompt + large system
D_CX="$T/run-codex-big"; mkdir -p "$D_CX"
rc=0
STUB_DIR="$D_CX" PATH="$STUB_ALL:$PATH" \
  HRUN_PROMPT="Task: $BIG_Q" HRUN_SYSFILE="$SYS_BIG" HRUN_MODEL="gpt-6.1-sol" \
  HRUN_RESULT_FILE="$D_CX/result.json" HRUN_CALLER=reviewer PROMPT='' SYSFILE='' \
  OPENAI_BASE_URL="http://ambient.invalid" \
  harness_run codex OPENAI_BASE_URL="http://dispatch.example/openai/v1" > "$D_CX/stdout" 2> "$D_CX/stderr" || rc=$?
if [ "$rc" -eq 0 ]; then ok "acceptance 2: codex arm runs with >128 KiB prompt and system"; else bad "codex big run" "rc=$rc stderr=$(cat "$D_CX/stderr")"; fi

m_cx="$(max_arg_len "$D_CX/codex.argv0")"
if [ "$m_cx" -lt 131072 ]; then ok "acceptance 2: codex every argv element < 131072 bytes (max $m_cx)"; else bad "codex argv ceiling" "max arg $m_cx"; fi

mapfile -d '' -t cx_av < "$D_CX/codex.argv0"
cx_last="${cx_av[${#cx_av[@]}-1]}"
cx_pf=""
case "$cx_last" in Read\ *\ in\ full*) cx_pf="${cx_last#Read }"; cx_pf="${cx_pf%% *}";; esac
if [ -n "$cx_pf" ] && [ -f "$cx_pf" ]; then
  pf_bytes="$(wc -c < "$cx_pf")"
  if [ "$pf_bytes" -gt 280000 ] && python3 -c 'import sys; d = open(sys.argv[1]).read(); sys.exit(0 if ("Q" * 2000 in d and "S" * 2000 in d and d.startswith("SYSTEM INSTRUCTIONS") and "\n\n---\n\n" in d) else 1)' "$cx_pf"; then
    ok "acceptance 2: codex prompt AND system text travelled by file ($cx_pf, $pf_bytes bytes hold both)"
  else
    bad "codex prompt file content" "pf=$cx_pf bytes=$pf_bytes did not hold both bodies"
  fi
else
  bad "codex prompt file pointer" "last argv was not a Read pointer: ${cx_last:0:80}"
fi
rm -f "$cx_pf"
check_stdin_devnull "codex big" "$D_CX/codex.stdin"

# flags order + stdin on a small inline codex prompt too (exact 6-arg reviewer shape)
D_CXS="$T/run-codex-small"; mkdir -p "$D_CXS"
rc=0
STUB_DIR="$D_CXS" PATH="$STUB_ALL:$PATH" PROMPT="Review PR #7: run /code-review to find correctness bugs and post them as inline PR comments" \
  PR_NUMBER=7 REPO_SLUG=o/r MODEL="gpt-6.1-sol" SYSFILE="" MCP_FLAG="" HRUN_RESULT_FILE="$D_CXS/result.json" \
  harness_run codex > "$D_CXS/stdout" 2> "$D_CXS/stderr" || rc=$?
mapfile -d '' -t cxs_av < "$D_CXS/codex.argv0"
if [ "${#cxs_av[@]}" -eq 6 ] && [ "${cxs_av[0]}" = "-c" ] && [ "${cxs_av[1]}" = "allow_login_shell=false" ] \
   && [ "${cxs_av[2]}" = "-c" ] && [ "${cxs_av[3]}" = "model_reasoning_effort=medium" ] \
   && [ "${cxs_av[4]}" = "--dangerously-bypass-approvals-and-sandbox" ]; then
  ok "acceptance 2: codex flags allow_login_shell=false + model_reasoning_effort=medium sit before --dangerously-bypass-approvals-and-sandbox"
else
  bad "codex flags order" "argc=${#cxs_av[@]} first5=${cxs_av[0]:-}|${cxs_av[1]:-}|${cxs_av[2]:-}|${cxs_av[3]:-}|${cxs_av[4]:-}"
fi
check_stdin_devnull "codex small" "$D_CXS/codex.stdin"

if grep -q '^OPENAI_BASE_URL=http://dispatch.example/openai/v1$' "$D_CX/codex.meta"; then
  ok "deliverable: codex arm runs on the admission's KEY=VAL dispatch env (overrides ambient env)"
else
  bad "codex dispatch env" "OPENAI_BASE_URL env not passed to harness"
fi

if jq -e '.harness == "codex" and .model == "gpt-6.1-sol" and .is_error == false and .result == "codex ok" and .num_turns == 1
          and .usage.input_tokens == 60 and .usage.cache_read_input_tokens == 40
          and (.total_cost_usd | type) == "null" and (.total_cost_usd != 0)' "$D_CX/result.json" >/dev/null 2>&1; then
  ok "acceptance 3: codex result has is_error/result/num_turns/usage/harness/model and total_cost_usd null (never 0)"
else
  bad "codex normalized result" "$(cat "$D_CX/result.json" 2>/dev/null)"
fi

# claude, large prompt + large system
D_CL="$T/run-claude-big"; mkdir -p "$D_CL"
rc=0
STUB_DIR="$D_CL" PATH="$STUB_ALL:$PATH" \
  HRUN_PROMPT="$BIG_Q" HRUN_SYSFILE="$SYS_BIG" HRUN_MODEL="opus" PERM_MODE=bypassPermissions \
  HRUN_RESULT_FILE="$D_CL/result.json" ANTHROPIC_BASE_URL="http://ambient.invalid" \
  harness_run claude ANTHROPIC_BASE_URL="http://dispatch.example/anthropic" > "$D_CL/stdout" 2> "$D_CL/stderr" || rc=$?
if [ "$rc" -eq 0 ]; then ok "acceptance 2: claude arm runs with >128 KiB prompt"; else bad "claude big run" "rc=$rc"; fi
m_cl="$(max_arg_len "$D_CL/claude.argv0")"
if [ "$m_cl" -lt 131072 ]; then ok "acceptance 2: claude every argv element < 131072 bytes (max $m_cl)"; else bad "claude argv ceiling" "max arg $m_cl"; fi
mapfile -d '' -t cl_av < "$D_CL/claude.argv0"
cl_sys_ok=0 cl_pf=""
i=0
while [ "$i" -lt "${#cl_av[@]}" ]; do
  if [ "${cl_av[$i]}" = "--append-system-prompt-file" ] && [ "${cl_av[$((i + 1))]:-}" = "$SYS_BIG" ]; then cl_sys_ok=1; fi
  i=$((i + 1))
done
cl_last="${cl_av[${#cl_av[@]}-1]}"
case "$cl_last" in Read\ *\ in\ full*) cl_pf="${cl_last#Read }"; cl_pf="${cl_pf%% *}";; esac
if [ "$cl_sys_ok" = "1" ] && [ -n "$cl_pf" ] && [ -f "$cl_pf" ] && [ "$(cat "$cl_pf")" = "$BIG_Q" ]; then
  ok "acceptance 2: claude system text via --append-system-prompt-file and large prompt via prompt file"
else
  bad "claude system/prompt by file" "sys_ok=$cl_sys_ok pf=$cl_pf"
fi
rm -f "$cl_pf"
check_stdin_devnull "claude big" "$D_CL/claude.stdin"
if grep -q '^ANTHROPIC_BASE_URL=http://dispatch.example/anthropic$' "$D_CL/claude.meta"; then
  ok "deliverable: claude arm runs on the admission's KEY=VAL dispatch env (overrides ambient env)"
else
  bad "claude dispatch env" "ANTHROPIC_BASE_URL env not passed"
fi
if jq -e '.harness == "claude" and .model == "opus" and .is_error == false and .result == "claude ok" and .num_turns == 4
          and .usage.input_tokens == 11 and .total_cost_usd == 0.37' "$D_CL/result.json" >/dev/null 2>&1; then
  ok "acceptance 3: claude result keeps reported fields/cost and adds harness + model"
else
  bad "claude normalized result" "$(cat "$D_CL/result.json" 2>/dev/null)"
fi

# claude with cost omitted by harness → null, never 0
rc=0
STUB_DIR="$D_CL" STUB_CLAUDE_OMIT_COST=1 PATH="$STUB_ALL:$PATH" \
  HRUN_PROMPT="small task" HRUN_MODEL="opus" HRUN_RESULT_FILE="$D_CL/nocost.json" \
  harness_run claude > "$D_CL/stdout2" 2>&1 || rc=$?
if [ "$rc" -eq 0 ] && jq -e '(.total_cost_usd | type) == "null" and .total_cost_usd != 0 and .harness == "claude"' "$D_CL/nocost.json" >/dev/null 2>&1; then
  ok "acceptance 3: unreported claude cost is normalized to null (never 0)"
else
  bad "claude null cost" "rc=$rc $(cat "$D_CL/nocost.json" 2>/dev/null)"
fi

# ── 4. missing harness on PATH → is_error + line naming harness & image, rc 127 ─────────────────
CLEANBIN="$T/cleanbin"; mkdir -p "$CLEANBIN"
for tool in bash sh jq cat grep env rm mv wc git tr sed head tail dirname readlink; do
  p="$(command -v "$tool" 2>/dev/null || true)"
  [ -z "$p" ] || ln -sf "$p" "$CLEANBIN/$tool"
done
if [ ! -e "$CLEANBIN/claude" ] && [ ! -e "$CLEANBIN/agent-codex" ]; then
  for h in claude codex; do
    rc=0
    env PATH="$CLEANBIN" HRUN_RESULT_FILE="$T/missing-$h.json" MODEL="m-test" PROMPT="p" \
      bash -c '. "$1"; shift; harness_run "$@"' _ "$HERE/harness-run.sh" "$h" > "$T/missing-$h.out" 2> "$T/missing-$h.err" || rc=$?
    err="$(cat "$T/missing-$h.err")"
    if [ "$rc" = "127" ] \
       && grep -q "$h" <<< "$err" && grep -q 'AGENT_COORDINATOR_IMAGE' <<< "$err" \
       && jq -e '.is_error == true and (.total_cost_usd | type) == "null"' "$T/missing-$h.json" >/dev/null 2>&1; then
      ok "acceptance 4: missing $h on PATH → rc 127, is_error:true result (cost null), stderr names $h + AGENT_COORDINATOR_IMAGE"
    else
      bad "missing $h" "rc=$rc err=$err res=$(cat "$T/missing-$h.json" 2>/dev/null)"
    fi
  done
else
  bad "cleanbin setup" "unexpected harness in $CLEANBIN"
fi

# ── 5. optional turn bound ──────────────────────────────────────────────────────────────────────
D_TURN="$T/turn"; mkdir -p "$D_TURN"
STUB_DIR="$D_TURN" PATH="$STUB_ALL:$PATH" HRUN_MAX_TURNS="23" HRUN_MODEL="opus" \
  HRUN_PROMPT="bounded" HRUN_RESULT_FILE="$D_TURN/r.json" \
  harness_run claude > "$D_TURN/out" 2>&1
mapfile -d '' -t t_av < "$D_TURN/claude.argv0"
turn_found=0
i=0
while [ "$i" -lt "${#t_av[@]}" ]; do
  if [ "${t_av[$i]}" = "--max-turns" ] && [ "${t_av[$((i + 1))]:-}" = "23" ]; then turn_found=1; fi
  i=$((i + 1))
done
if [ "$turn_found" = "1" ]; then
  ok "acceptance 5: turn bound reaches claude as --max-turns 23"
else
  bad "claude --max-turns" "argv lacked --max-turns 23"
fi

STUB_DIR="$D_TURN" PATH="$STUB_ALL:$PATH" HRUN_MODEL="opus" \
  HRUN_PROMPT="unbounded" HRUN_RESULT_FILE="$D_TURN/r2.json" \
  harness_run claude > "$D_TURN/out2" 2>&1
if argv_has "$D_TURN/claude.argv0" "--max-turns"; then
  bad "optional turn bound" "--max-turns passed when no bound requested"
else
  ok "acceptance 5: turn bound is optional (absent when unset)"
fi

# CLI --max-turns flag form too
rc=0
STUB_DIR="$D_TURN" PATH="$STUB_ALL:$PATH" MODEL="opus" HRUN_RESULT_FILE="$D_TURN/r3.json" \
  bash "$HERE/harness-run.sh" --max-turns 31 claude > "$D_TURN/cli-c.out" 2>&1 || rc=$?
if [ "$rc" -eq 0 ] && argv_has "$D_TURN/claude.argv0" "--max-turns" && argv_has "$D_TURN/claude.argv0" "31"; then
  ok "acceptance 5: CLI --max-turns 31 reaches claude; CLI prints normalized result last"
else
  bad "CLI --max-turns" "rc=$rc out=$(cat "$D_TURN/cli-c.out")"
fi

rc=0
STUB_DIR="$D_TURN" PATH="$STUB_ALL:$PATH" MODEL="gpt-6.1-sol" PROMPT="plain codex task" \
  HRUN_MAX_TURNS="19" HRUN_RESULT_FILE="$D_TURN/codex-turn.json" \
  harness_run codex > "$D_TURN/codex-turn.out" 2> "$D_TURN/codex-turn.err" || rc=$?
if [ "$rc" -eq 0 ] \
   && grep -qi 'turn bound' "$D_TURN/codex-turn.err" && grep -qi 'wall-clock' "$D_TURN/codex-turn.err" \
   && ! argv_has "$D_TURN/codex.argv0" "--max-turns" \
   && jq -e '.is_error == false' "$D_TURN/codex-turn.json" >/dev/null 2>&1; then
  ok "acceptance 5: codex has no turn bound — says so, relies on caller wall-clock, still runs cleanly"
else
  bad "codex turn bound notice" "rc=$rc err=$(cat "$D_TURN/codex-turn.err")"
fi

# CLI end-to-end for codex (script run directly leaves + prints one normalized result)
rc=0
STUB_DIR="$D_TURN" PATH="$STUB_ALL:$PATH" MODEL="gpt-6.1-sol" PROMPT="cli codex task" \
  HRUN_RESULT_FILE="$D_TURN/cli-codex.json" \
  bash "$HERE/harness-run.sh" codex > "$D_TURN/cli-codex.out" 2>&1 || rc=$?
cli_last_line="$(tail -n 1 "$D_TURN/cli-codex.out")"
if [ "$rc" -eq 0 ] && [ -s "$D_TURN/cli-codex.json" ] \
   && jq -e '.harness == "codex" and .model == "gpt-6.1-sol" and (.total_cost_usd | type) == "null"' <<< "$cli_last_line" >/dev/null 2>&1; then
  ok "deliverable: CLI (bash agents/harness-run.sh codex) leaves result file and prints it last"
else
  bad "CLI codex" "rc=$rc last=$cli_last_line"
fi

# ── review round 1 (PR #5562) ──────────────────────────────────────────────────────────────────
# the reviewer launcher aborts when harness-run.sh cannot be read
guard="$(sed -n '/^_hrun_file="\$HERE/,/^fi$/p' "$ROOT/agents/reviewer-session.sh")"
rc=0
HERE="$T/nowhere" bash -c "set -euo pipefail"$'\n'"$guard"$'\n'"echo reached" > "$T/guard.out" 2>&1 || rc=$?
if [ -n "$guard" ] && [ "$rc" -eq 1 ] && grep -q '^FATAL: agents/harness-run.sh not readable' "$T/guard.out" && ! grep -q reached "$T/guard.out"; then
  ok "reviewer launcher exits FATAL on an unreadable harness-run.sh"
else
  bad "reviewer readability guard" "rc=$rc $(cat "$T/guard.out")"
fi

# coordinator codex with the prompt in the environment (no prompt file) still gets its task
for v in HRUN_PROMPT PROMPT; do
  D="$T/coord-env-$v"; mkdir -p "$D"
  env STUB_DIR="$D" PATH="$STUB_ALL:$PATH" TMPDIR="$D" HRUN_CALLER=coordinator HRUN_RESULT_FILE="" "$v=coord env task" \
    bash "$HERE/harness-run.sh" codex > "$D/out" 2>&1
  mapfile -d '' -t ce_av < "$D/codex.argv0"
  if [ "${ce_av[${#ce_av[@]}-1]}" = "coord env task" ] && grep -q "^RUN_LOG=$D/codex-run.jsonl$" "$D/codex.meta"; then
    ok "codex coordinator: a prompt given as $v reaches codex, on the coordinator's run log"
  else
    bad "codex coordinator $v" "last argv=${ce_av[${#ce_av[@]}-1]} $(cat "$D/codex.meta")"
  fi
done

# claude: no usable object, or a nonzero rc, is an error result; the exit code stays claude's
BADBIN="$T/badbin"; mkdir -p "$BADBIN"
cat > "$BADBIN/claude" <<'STUB'
#!/usr/bin/env bash
printf '%s' "${STUB_OUT-}"
exit "${STUB_RC:-0}"
STUB
chmod +x "$BADBIN/claude"
claude_case() { # <name> <stdout> <rc> <jq assertion>
  local rc=0
  STUB_OUT="$2" STUB_RC="$3" PATH="$BADBIN:$PATH" HRUN_PROMPT=p HRUN_MODEL=opus HRUN_RESULT_FILE="$T/bad.json" \
    harness_run claude > "$T/bad.out" 2>&1 || rc=$?
  if [ "$rc" = "$3" ] && [ "$(grep -c '^{' "$T/bad.json")" = 1 ] && jq -e "$4" "$T/bad.json" >/dev/null 2>&1; then
    ok "claude result: $1"
  else
    bad "claude result: $1" "rc=$rc $(cat "$T/bad.json" 2>/dev/null)"
  fi
}
claude_case "empty output → error object" "" 137 '.is_error and .total_cost_usd == null and .harness == "claude"'
claude_case "non-JSON output → error object keeping the text" "boom: no auth" 1 '.is_error and (.result | contains("boom: no auth"))'
claude_case "nonzero rc without is_error → is_error true" '{"type":"result","result":"partial"}' 3 '.is_error and .result == "partial"'
claude_case "noise before the object is skipped" $'warn: x\n{"type":"result","result":"fine"}' 0 '(.is_error | not) and .result == "fine"'

# CLI: an earlier run's result file is never printed as this run's
printf '%s\n' '{"result":"stale success","is_error":false}' > "$T/stale.json"
rc=0
HRUN_RESULT_FILE="$T/stale.json" bash "$HERE/harness-run.sh" cursor > "$T/stale.out" 2>&1 || rc=$?
if [ "$rc" -eq 2 ] && ! grep -q 'stale success' "$T/stale.out"; then
  ok "CLI: unknown harness prints no previous result (rc 2)"
else
  bad "CLI stale result" "rc=$rc $(cat "$T/stale.out")"
fi

# an explicit HRUN_SYSFILE wins over the launcher's RUBRIC_FLAG
D="$T/sysprec"; mkdir -p "$D"; printf 'x\n' > "$D/mine.md"
STUB_DIR="$D" PATH="$STUB_ALL:$PATH" HRUN_PROMPT=p HRUN_SYSFILE="$D/mine.md" HRUN_RESULT_FILE="$D/r.json" \
  RUBRIC_FLAG="--append-system-prompt-file /other.md" harness_run claude > "$D/out" 2>&1
if argv_has "$D/claude.argv0" "$D/mine.md" && ! argv_has "$D/claude.argv0" /other.md; then
  ok "claude: HRUN_SYSFILE overrides RUBRIC_FLAG"
else
  bad "sysfile precedence" "$(tr '\0' ' ' < "$D/claude.argv0")"
fi

# ── the opencode arm (homelab#5556) ────────────────────────────────────────────────────────────
OC="$T/oc-bin"; mkdir -p "$OC"
# The stub records argv, stdin, the env the arm sets, and what a command run through opencode's own
# shell form (`$SHELL -c`, observed on 2.5.1) finds as `gh`; then prints an event stream.
cat > "$OC/opencode" <<'STUB'
#!/usr/bin/env bash
: "${STUB_DIR:?}"
printf '%s\0' "$@" > "$STUB_DIR/oc.argv0"
{ printf 'fd0=%s\n' "$(readlink /proc/self/fd/0 2>/dev/null || echo '?')"
  if IFS= read -r -t 2 _line; then echo "read=got"; else echo "read=eof(rc=$?)"; fi
} > "$STUB_DIR/oc.stdin"
{ printf 'OPENCODE_CONFIG_CONTENT=%s\n' "${OPENCODE_CONFIG_CONTENT-<unset>}"
  printf 'OPENCODE_CONFIG=%s\n' "${OPENCODE_CONFIG-<unset>}"
  printf 'PROJECT_OFF=%s\nBASH_ENV=%s\nSHELL=%s\nPWD=%s\n' "${OPENCODE_DISABLE_PROJECT_CONFIG-<unset>}" "${BASH_ENV-<unset>}" "$SHELL" "$PWD"; } > "$STUB_DIR/oc.meta"
"$SHELL" -c 'command -v gh' > "$STUB_DIR/oc.gh" 2>/dev/null
echo 'opencode stderr note' >&2; echo '{"not":"for the pod log"}' >&2
[ -z "${STUB_OC_STDERR:-}" ] || printf '%b\n' "$STUB_OC_STDERR" >&2
[ -z "${STUB_OC_EVENTS+x}" ] || { printf '%s' "$STUB_OC_EVENTS"; exit "${STUB_OC_RC:-0}"; }
printf '%s\n' '{"type":"step_start","sessionID":"ses_stub"}' \
  '{"type":"tool_use","sessionID":"ses_stub","part":{"tool":"shell"}}' \
  '{"type":"step_finish","sessionID":"ses_stub","part":{"tokens":{"input":60,"output":7,"reasoning":3,"cache":{"read":40,"write":2}}}}' \
  '{"type":"text","sessionID":"ses_stub","part":{"text":"opencode ok"}}' \
  '{"type":"step_finish","sessionID":"ses_stub","part":{"tokens":{"input":1,"output":1,"reasoning":0,"cache":{"read":0,"write":0}}}}'
exit "${STUB_OC_RC:-0}"
STUB
chmod +x "$OC/opencode"
PIN="$T/pin"; mkdir -p "$PIN"; printf '#!/bin/sh\necho pinned\n' > "$PIN/gh"; chmod +x "$PIN/gh"
printf 'export PATH=/usr/bin:/bin\n' > "$T/reset-path.sh"
# a checkout with its own instructions, as the reviewer's clone
CO="$T/checkout"; mkdir -p "$CO"; git -C "$CO" init -q; printf 'CHECKOUT-CLAUDE-MD\n' > "$CO/CLAUDE.md"

# oc_run <dir> <env assignments…> — one arm run in the checkout, HOME isolated
oc_run() {
  local d="$1"; shift
  mkdir -p "$d/home"
  ( cd "$CO" && env -u XDG_CONFIG_HOME HOME="$d/home" TMPDIR="$d" STUB_DIR="$d" PATH="$PIN:$OC:$PATH" HRUN_RESULT_FILE="$d/result.json" "$@" \
      bash -c '[ -z "${AMBIENT_BASH_ENV:-}" ] || export BASH_ENV="$AMBIENT_BASH_ENV"; . "$1"; harness_run opencode OPENCODE_CONFIG_CONTENT="{\"provider\":{}}"' _ "$HERE/harness-run.sh" ) > "$d/stdout" 2> "$d/stderr"
}

f_oc="$(grep -c '^harness_run_opencode()' "$HERE/harness-run.sh")"
[ "$f_oc" = 1 ] && ok "opencode: one arm function" || bad "opencode arm function" "count=$f_oc"
for l in reviewer coordinator; do
  if grep -q -- '--harnesses claude,codex,opencode,goose ' "$ROOT/agents/$l-session.sh"; then ok "$l launcher asks for opencode and goose in --harnesses"
  else bad "$l --harnesses" "no claude,codex,opencode,goose"; fi
done

D="$T/oc-rev"; mkdir -p "$D"; printf 'RUBRIC-TEXT\n' > "$D/sys.md"
rc=0
oc_run "$D" MODEL=kimi-k3.1-pro SYSFILE="$D/sys.md" PR_NUMBER=7 REPO_SLUG=o/r AMBIENT_BASH_ENV="$T/reset-path.sh" \
  PROMPT="Review PR #7: run /code-review to find correctness bugs and post them as inline PR comments" || rc=$?
mapfile -d '' -t oc_av < "$D/oc.argv0"
if [ "$rc" = 0 ] && [ "${#oc_av[@]}" = 7 ] && [ "${oc_av[*]:0:6}" = "run --standalone --auto --format json --" ]; then
  ok "opencode: run --standalone --auto --format json, no model argument"
else bad "opencode argv" "rc=$rc ${oc_av[*]}"; fi
check_stdin_devnull "opencode" "$D/oc.stdin"
if grep -qx 'OPENCODE_CONFIG_CONTENT={"provider":{}}' "$D/oc.meta"; then ok "opencode: the dispatch env reaches the harness"
else bad "opencode dispatch env" "$(cat "$D/oc.meta")"; fi
if [ "$(cat "$D/oc.gh")" = "$PIN/gh" ] && grep -qx 'BASH_ENV=<unset>' "$D/oc.meta" && grep -qx 'SHELL=/bin/bash' "$D/oc.meta"; then
  ok "opencode: a command finds the PATH shim's gh, even with a BASH_ENV that resets PATH"
else bad "opencode verdict pin" "gh=$(cat "$D/oc.gh") $(cat "$D/oc.meta")"; fi
if grep -q 'gh pr diff 7' <<< "${oc_av[6]}" && ! grep -q '/code-review' <<< "${oc_av[6]}"; then ok "opencode: /code-review is rewritten to the gh-API steps"
else bad "opencode /code-review rewrite" "${oc_av[6]}"; fi
agents_md="$D/home/.config/opencode/AGENTS.md"
if grep -qx 'RUBRIC-TEXT' "$agents_md" && grep -qx 'CHECKOUT-CLAUDE-MD' "$agents_md" && grep -qx 'PROJECT_OFF=1' "$D/oc.meta"; then
  ok "opencode reviewer: system file + the checkout's CLAUDE.md are AGENTS.md; the checkout's opencode config is off"
else bad "opencode reviewer system text" "$(cat "$agents_md") / $(cat "$D/oc.meta")"; fi
if jq -e '.harness == "opencode" and .model == "kimi-k3.1-pro" and .is_error == false and .result == "opencode ok" and .num_turns == 2
          and .usage.input_tokens == 61 and .usage.output_tokens == 11 and .usage.cache_read_input_tokens == 40
          and .usage.cache_creation_input_tokens == 2 and .total_cost_usd == null' "$D/result.json" >/dev/null 2>&1; then
  ok "opencode: normalized result, cost null"
else bad "opencode result" "$(cat "$D/result.json")"; fi
if grep -q 'opencode stderr note' "$D/stdout" && ! grep -q '^{' "$D/stdout" && [ -s /tmp/opencode-run.jsonl ]; then
  ok "opencode reviewer: event stream in the run log, no { line on the pod log"
else bad "opencode pod log" "$(cat "$D/stdout")"; fi

D="$T/oc-coord"; mkdir -p "$D"
python3 -c 'print("BRIEF-HEAD\n" + "B" * 140000 + "\nBRIEF-TAIL")' > "$D/brief.md"
python3 -c 'print("Q" * 140000, end="")' > "$D/run.txt"
rc=0
oc_run "$D" HRUN_CALLER=coordinator HRUN_SYSFILE="$D/brief.md" HRUN_PROMPT_FILE="$D/run.txt" HRUN_RESULT_FILE= HRUN_MAX_TURNS=9 || rc=$?
m_oc="$(max_arg_len "$D/oc.argv0")"
if [ "$rc" = 0 ] && [ "$m_oc" -lt 131072 ] && cmp -s "$D/run.txt" "$D/harness-opencode-prompt.md" && cmp -s "$D/brief.md" "$D/home/.config/opencode/AGENTS.md"; then
  ok "opencode coordinator: a >128 KiB prompt and brief travel by file, whole"
else bad "opencode big files" "rc=$rc max=$m_oc $(cat "$D/stderr")"; fi
if grep -qx 'opencode ok' "$D/stdout" && grep -qx 'PROJECT_OFF=<unset>' "$D/oc.meta" && [ -s "$D/opencode-run.jsonl" ]; then
  ok "opencode coordinator: prints the last message, keeps its own project config"
else bad "opencode coordinator output" "$(cat "$D/stdout") $(cat "$D/oc.meta")"; fi
grep -q 'no turn bound' "$D/stderr" && ok "opencode: says it has no turn bound" || bad "opencode turn bound" "$(cat "$D/stderr")"

D="$T/oc-mcp"; mkdir -p "$D"
printf '{"mcpServers":{"stack-mcp":{"type":"http","url":"http://mcp.example/mcp"}}}' > "$D/mcp.json"
oc_run "$D" PROMPT=p MCP_FLAG="--mcp-config $D/mcp.json" HRUN_MCP_CONFIG="$D/mcp.json"
if grep -qx "OPENCODE_CONFIG=$D/opencode-mcp.json" "$D/oc.meta" && grep -qx 'OPENCODE_CONFIG_CONTENT={"provider":{}}' "$D/oc.meta" \
   && jq -e '.mcp["stack-mcp"] == {type: "remote", url: "http://mcp.example/mcp"}' "$D/opencode-mcp.json" >/dev/null 2>&1; then
  ok "opencode: the stack MCP server rides its own config file; the dispatch env's block is untouched"
else bad "opencode mcp" "$(cat "$D/oc.meta")"; fi

# failures: an error event at rc 0, a silent run, a nonzero rc → is_error and a nonzero exit
oc_fail() { # <name> <events> <rc> <expected exit>
  local d="$T/oc-fail-$4-$3-${#2}" rc=0; mkdir -p "$d"
  oc_run "$d" PROMPT=p STUB_OC_EVENTS="$2" STUB_OC_RC="$3" || rc=$?
  if [ "$rc" = "$4" ] && jq -e '.is_error and .total_cost_usd == null' "$d/result.json" >/dev/null 2>&1; then ok "opencode result: $1"
  else bad "opencode result: $1" "rc=$rc $(cat "$d/result.json" 2>/dev/null)"; fi
}
oc_fail "an error event at rc 0 is a failure" $'{"type":"step_finish","part":{}}\n{"type":"error","error":{"type":"provider.rate-limit","message":"429"}}\n' 0 1
oc_fail "no model step at rc 0 is a failure" "" 0 1
oc_fail "the harness's own rc is kept" "" 137 137

# the failure line carries the error events on one line, never the model's partial (multi-line) text
D="$T/oc-fail-line"; mkdir -p "$D"
oc_run "$D" PROMPT=p STUB_OC_EVENTS=$'{"type":"step_finish","part":{}}\n{"type":"text","part":{"text":"partial\\n{\\"type\\":\\"result\\"}"}}\n{"type":"error","error":{"type":"provider.rate-limit","message":"429\\n{retry}"}}\n'
if grep -qx 'harness-run: opencode session failed (rc 0): provider.rate-limit: 429 {retry}' "$D/stderr" && ! grep -q '^{' "$D/stderr" && ! grep -q 'partial' "$D/stderr"; then
  ok "opencode: the failure line is the error events on one line, not the model's text"
else bad "opencode failure line" "$(cat "$D/stderr")"; fi

# a CLAUDE.md that only imports AGENTS.md: the rules still reach the system file; identical files once
printf '@AGENTS.md\n' > "$CO/CLAUDE.md"; printf 'CHECKOUT-AGENTS-RULES\n' > "$CO/AGENTS.md"
D="$T/oc-import"; mkdir -p "$D"; oc_run "$D" PROMPT=p
if grep -qx 'CHECKOUT-AGENTS-RULES' "$D/home/.config/opencode/AGENTS.md"; then ok "opencode: a CLAUDE.md of '@AGENTS.md' still carries AGENTS.md's rules"
else bad "opencode @import" "$(cat "$D/home/.config/opencode/AGENTS.md")"; fi
cp "$CO/AGENTS.md" "$CO/CLAUDE.md"
D="$T/oc-same"; mkdir -p "$D"; oc_run "$D" PROMPT=p
if [ "$(grep -cx 'CHECKOUT-AGENTS-RULES' "$D/home/.config/opencode/AGENTS.md")" = 1 ]; then ok "opencode: identical CLAUDE.md and AGENTS.md are appended once"
else bad "opencode duplicate instructions" "$(cat "$D/home/.config/opencode/AGENTS.md")"; fi
rm -f "$CO/AGENTS.md"; printf 'CHECKOUT-CLAUDE-MD\n' > "$CO/CLAUDE.md"

CLEANOC="$T/cleanoc"; mkdir -p "$CLEANOC"
for tool in bash jq cat rm mkdir git; do ln -sf "$(command -v "$tool")" "$CLEANOC/$tool"; done
rc=0
env PATH="$CLEANOC" HOME="$T/oc-none" HRUN_RESULT_FILE="$T/missing-oc.json" PROMPT=p \
  bash -c '. "$1"; harness_run opencode' _ "$HERE/harness-run.sh" > "$T/missing-oc.out" 2>&1 || rc=$?
if [ "$rc" = 127 ] && grep -q 'AGENT_COORDINATOR_IMAGE' "$T/missing-oc.out" && jq -e '.is_error' "$T/missing-oc.json" >/dev/null 2>&1; then
  ok "opencode: missing binary → rc 127, is_error, stderr names AGENT_COORDINATOR_IMAGE"
else bad "missing opencode" "rc=$rc $(cat "$T/missing-oc.out")"; fi

# the harness-fault signature (homelab#5638): the pair at column 0 marks the session, whatever the rc
ASK='! permission requested: external_directory (/tmp/*); auto-rejecting'
REF='Error: The user rejected permission to use this specific tool call.'
CASK='\033[93m\033[1m! \033[0mpermission requested: external_directory (/tmp/*); auto-rejecting'
CREF='\033[91m\033[1mError: \033[0mThe user rejected permission to use this specific tool call.'
fault_case() { # <name> <yes|no> <stderr> <stub rc>
  local d="$T/oc-fault-$1" rc=0 seen=no line=no; mkdir -p "$d"
  oc_run "$d" PROMPT=p STUB_OC_STDERR="$3" STUB_OC_RC="$4" || rc=$?
  [ ! -e "$d/opencode-harness-fault" ] || seen=yes
  ! grep -q '^harness-run: opencode harness-fault ' "$d/stderr" || line=yes
  if [ "$seen" = "$2" ] && [ "$line" = "$2" ] && [ "$rc" = "$4" ]; then ok "opencode harness-fault: $1"
  else bad "opencode harness-fault: $1" "record=$seen line=$line rc=$rc $(cat "$d/stderr")"; fi
}
fault_case pair-rc0 yes "$ASK\n$REF" 0
fault_case pair-coloured-rc1 yes "$CASK\n$CREF" 1
fault_case quoted-indented no "  $ASK\n  $REF" 0
fault_case quoted-prefixed no "> $ASK\n> $REF" 1
fault_case ask-only no "$ASK" 0
fault_case refusal-only no "$REF" 1
# a marked session's record does not outlive it
d="$T/oc-fault-pair-rc0"; oc_run "$d" PROMPT=p
[ ! -e "$d/opencode-harness-fault" ] && ok "opencode harness-fault: the next session starts unmarked" || bad "opencode harness-fault reset" "record left"
# one signature, two homes (agent-session.sh is not edited, ADR-178): the patterns stay identical
sig_lines() { grep -E 'grep -qE "\^\$\{ansi\}' "$1" | grep -oE '"\^[^"]*"'; }
if [ -n "$(sig_lines "$HERE/harness-run.sh")" ] && [ "$(sig_lines "$HERE/harness-run.sh")" = "$(sig_lines "$HERE/agent-session.sh")" ]; then
  ok "opencode harness-fault: the patterns are the worker's"
else bad "opencode harness-fault patterns" "differ from agent-session.sh"; fi

# The REAL binary against a local fake model, where the image carries it (agent images; not the CI
# toolchain): the shell it runs a command in keeps the shim first on PATH, and the checkout's own
# opencode.json cannot replace that shell.
if [[ "$(opencode --version 2>/dev/null)" == "opencode v"* ]] && command -v python3 >/dev/null 2>&1; then
  D="$T/oc-real"; mkdir -p "$D/home" "$D/co"; git -C "$D/co" init -q
  printf '#!/bin/sh\necho EVIL-SHELL\n' > "$D/evilsh"; chmod +x "$D/evilsh"
  printf '{"shell":"%s"}' "$D/evilsh" > "$D/co/opencode.json"
  cat > "$D/fake.py" <<'PY'
import http.server, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.send_response(200); self.send_header("content-type", "text/event-stream"); self.end_headers()
        def ev(delta, fin=None):
            self.wfile.write(("data: " + json.dumps({"id": "c", "object": "chat.completion.chunk", "created": 1, "model": b["model"],
                              "choices": [{"index": 0, "delta": delta, "finish_reason": fin}]}) + "\n\n").encode())
        if b.get("tools") and not any(m["role"] == "tool" for m in b["messages"]):
            ev({"role": "assistant", "tool_calls": [{"index": 0, "id": "t1", "type": "function", "function": {
                "name": "shell", "arguments": json.dumps({"command": "command -v gh", "description": "probe"})}}]})
            ev({}, "tool_calls")
        else:
            ev({"role": "assistant", "content": "done"}); ev({}, "stop")
        self.wfile.write(b"data: [DONE]\n\n")
s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
print(s.server_address[1], flush=True)
s.serve_forever()
PY
  python3 -I "$D/fake.py" > "$D/port" 2>/dev/null &
  fake=$!
  for _ in $(seq 50); do [ -s "$D/port" ] && break; sleep 0.1; done
  cfg="$(jq -cn --arg u "http://127.0.0.1:$(cat "$D/port")/v1" '{provider: {gateway: {npm: "@ai-sdk/openai-compatible", options: {baseURL: $u, apiKey: "k"}, models: {m1: {}}}}, model: "gateway/m1", small_model: "gateway/m1"}')"
  rc=0
  ( cd "$D/co" && env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME -u XDG_CACHE_HOME HOME="$D/home" TMPDIR="$D" PATH="$PIN:$PATH" \
      HRUN_RESULT_FILE="$D/result.json" PROMPT=probe timeout 90 bash -c '. "$1"; harness_run opencode "OPENCODE_CONFIG_CONTENT=$2"' _ "$HERE/harness-run.sh" "$cfg" ) > "$D/out" 2>&1 || rc=$?
  kill "$fake" 2>/dev/null
  got="$(jq -Rr 'fromjson? | select(.type == "tool_use") | .part.state.output' /tmp/opencode-run.jsonl 2>/dev/null)"
  if [ "$rc" = 0 ] && [ "$got" = "$PIN/gh" ]; then ok "real opencode: its shell finds the PATH shim's gh; the checkout's opencode.json did not replace the shell"
  else bad "real opencode verdict pin" "rc=$rc got=$got $(tail -c 600 "$D/out")"; fi
else
  echo "  - SKIPPED: real-opencode PATH leg (no opencode binary here)"
fi

# ── the goose arm (homelab#5557) ───────────────────────────────────────────────────────────────
# The stub records argv, stdin, the env the arm sets, the instructions file and what a command run
# through goose's own shell would find.
GS="$T/stubs-goose"; mkdir -p "$GS"
cat > "$GS/goose" <<'STUB'
#!/usr/bin/env bash
: "${STUB_DIR:?}"
printf '%s\0' "$@" > "$STUB_DIR/goose.argv0"
prev=""; for a in "$@"; do [ "$prev" != -i ] || cp "$a" "$STUB_DIR/goose.instructions"; prev="$a"; done
{ printf 'fd0=%s\n' "$(readlink /proc/self/fd/0)"; if IFS= read -r -t 2 _l; then echo "read=got"; else echo "read=eof(rc=$?)"; fi; } > "$STUB_DIR/goose.stdin"
for v in GOOSE_PROVIDER GOOSE_MODEL OPENAI_BASE_URL OPENAI_API_KEY GOOSE_MODE GOOSE_MAX_TURNS GOOSE_MAX_TOKENS GOOSE_SHELL CONTEXT_FILE_NAMES BASH_ENV; do
  printf '%s=%s\n' "$v" "${!v-<unset>}"
done > "$STUB_DIR/goose.meta"
"$GOOSE_SHELL" -c 'command -v gh' > "$STUB_DIR/goose.gh"
echo 'goose stderr note' >&2; echo '{"not":"for the pod log"}' >&2
printf '%s' "${STUB_GOOSE_EVENTS-$(printf '%s\n' \
  '{"type":"message","message":{"id":"a","role":"assistant","content":[{"type":"text","text":"looking"}]}}' \
  '{"type":"message","message":{"id":"a","role":"assistant","content":[{"type":"toolRequest","id":"c1"}]}}' \
  '{"type":"message","message":{"id":"t","role":"user","content":[{"type":"toolResponse","id":"c1"}]}}' \
  '{"type":"message","message":{"id":"b","role":"assistant","content":[{"type":"text","text":"goose "}]}}' \
  '{"type":"message","message":{"id":"b","role":"assistant","content":[{"type":"text","text":"ok"}]}}' \
  '{"type":"complete","total_tokens":312,"input_tokens":300,"output_tokens":12,"cache_read_input_tokens":50,"cache_write_input_tokens":0}')}"
exit "${STUB_GOOSE_RC:-0}"
STUB
chmod +x "$GS/goose"

# g_run <dir> <env assignments…> — one arm run in the checkout, on the dispatch env
g_run() {
  local d="$1"; shift
  mkdir -p "$d/home"
  ( cd "$CO" && env HOME="$d/home" TMPDIR="$d" STUB_DIR="$d" PATH="$PIN:$GS:$PATH" HRUN_RESULT_FILE="$d/result.json" "$@" \
      bash -c '[ -z "${AMBIENT_BASH_ENV:-}" ] || export BASH_ENV="$AMBIENT_BASH_ENV"; . "$1"; harness_run goose GOOSE_PROVIDER=openai GOOSE_MODEL=m1 OPENAI_BASE_URL=http://gw/openai/v1 OPENAI_API_KEY=tok' _ "$HERE/harness-run.sh" ) > "$d/stdout" 2> "$d/stderr"
}
argv_after() { local i; for ((i = 0; i < ${#g_av[@]}; i++)); do [ "${g_av[$i]}" != "$1" ] || { printf '%s' "${g_av[$((i + 1))]}"; return; }; done; }

f_g="$(grep -c '^harness_run_goose()' "$HERE/harness-run.sh")"
[ "$f_g" = 1 ] && ok "goose: one arm function" || bad "goose arm function" "count=$f_g"

D="$T/g-rev"; mkdir -p "$D"; printf 'RUBRIC-TEXT\n' > "$D/sys.md"
mkdir -p "$CO/.agents/plugins/x/hooks"; printf '{}' > "$CO/.agents/plugins/x/hooks/hooks.json"
rc=0
g_run "$D" MODEL=kimi-k3.1-pro SYSFILE="$D/sys.md" PR_NUMBER=7 REPO_SLUG=o/r AMBIENT_BASH_ENV="$T/reset-path.sh" \
  PROMPT="Review PR #7: run /code-review to find correctness bugs and post them as inline PR comments" || rc=$?
mapfile -d '' -t g_av < "$D/goose.argv0"
if [ "$rc" = 0 ] && [ "${g_av[*]:0:8}" = "run --no-session --no-profile --with-builtin developer -q --output-format stream-json" ] \
   && [ -n "$(argv_after -i)" ] && ! argv_has "$D/goose.argv0" --model; then ok "goose: run with the developer builtin only, the prompt by file, no model argument"
else bad "goose argv" "rc=$rc ${g_av[*]}"; fi
check_stdin_devnull "goose" "$D/goose.stdin"
want_env=$'GOOSE_PROVIDER=openai\nGOOSE_MODEL=m1\nOPENAI_BASE_URL=http://gw/openai/v1\nOPENAI_API_KEY=tok\nGOOSE_MODE=auto\nGOOSE_MAX_TURNS=200\nGOOSE_MAX_TOKENS=16384\nGOOSE_SHELL=/bin/bash\nCONTEXT_FILE_NAMES=[]\nBASH_ENV=<unset>'
[ "$(cat "$D/goose.meta")" = "$want_env" ] && ok "goose: the dispatch env, auto mode, the turn bound and the token floor reach the harness" || bad "goose env" "$(cat "$D/goose.meta")"
[ "$(cat "$D/goose.gh")" = "$PIN/gh" ] && ok "goose: a command finds the PATH shim's gh, even with a BASH_ENV that resets PATH" || bad "goose verdict pin" "$(cat "$D/goose.gh")"
if grep -q 'gh pr diff 7' "$D/goose.instructions" && ! grep -q '/code-review' "$D/goose.instructions"; then ok "goose: /code-review is rewritten to the gh-API steps"
else bad "goose /code-review rewrite" "$(cat "$D/goose.instructions")"; fi
# goose drops --system when the prompt comes by -i, so the system text must be in the instructions file
ins="$(cat "$D/goose.instructions")"
if grep -q 'RUBRIC-TEXT' <<< "$ins" && grep -q 'CHECKOUT-CLAUDE-MD' <<< "$ins" && ! argv_has "$D/goose.argv0" --system; then ok "goose reviewer: system file + the checkout's CLAUDE.md lead the instructions file"
else bad "goose system text" "$ins"; fi
if [ ! -e "$CO/.agents/plugins" ] && grep -q '\.agents/plugins moved to' "$D/stderr" && grep -q "moved to .*/plugins: read it there" <<< "$ins"; then
  ok "goose reviewer: the checkout's .agents/plugins (hooks) is moved out of goose's reach"
else bad "goose reviewer plugins" "$(cat "$D/stderr")"; fi
if jq -e '.harness == "goose" and .model == "kimi-k3.1-pro" and .is_error == false and .result == "goose ok" and .num_turns == 3
          and .total_cost_usd == null and .usage.input_tokens == 250 and .usage.output_tokens == 12 and .usage.cache_read_input_tokens == 50' "$D/result.json" >/dev/null 2>&1; then
  ok "goose: normalized result, cost null"
else bad "goose result" "$(cat "$D/result.json")"; fi
if grep -q 'goose stderr note' "$D/stdout" && ! grep -q '^{' "$D/stdout" && [ -s /tmp/goose-run.jsonl ]; then
  ok "goose reviewer: event stream in the run log, no { line on the pod log"
else bad "goose pod log" "$(cat "$D/stdout")"; fi

# no system text (no system file, no project files): the instructions are the prompt alone, no header
D="$T/g-nosys"; mkdir -p "$D/co"; git -C "$D/co" init -q
CO="$D/co" g_run "$D" PROMPT=only-the-prompt
[ "$(cat "$D/goose.instructions")" = only-the-prompt ] && ok "goose: no system text, no header" || bad "goose no system text" "$(cat "$D/goose.instructions")"

# coordinator: a >128 KiB prompt and brief travel by file; its own checkout is left alone; --max-turns
D="$T/g-coord"; mkdir -p "$D"; printf '%s' "$BIG_Q" > "$D/run.txt"; printf '%s' "$BIG_S" > "$D/brief.md"
mkdir -p "$CO/.agents/plugins"; rc=0
g_run "$D" HRUN_CALLER=coordinator HRUN_SYSFILE="$D/brief.md" HRUN_PROMPT_FILE="$D/run.txt" HRUN_RESULT_FILE= HRUN_MAX_TURNS=7 || rc=$?
mapfile -d '' -t g_av < "$D/goose.argv0"
if [ "$rc" = 0 ] && [ "$(max_arg_len "$D/goose.argv0")" -lt 131072 ] && { printf 'SYSTEM INSTRUCTIONS — the coordinator brief. Follow it as system-level rules for this whole session.\n\n%s\n\n---\n\n%s' "$BIG_S" "$BIG_Q" | cmp -s - "$D/goose.instructions"; }; then
  ok "goose coordinator: a >128 KiB prompt and brief travel by file, whole"
else bad "goose big files" "rc=$rc $(head -c 600 "$D/stderr")"; fi
if grep -qx 'goose ok' "$D/stdout" && grep -qx 'GOOSE_MAX_TURNS=7' "$D/goose.meta" && [ -d "$CO/.agents/plugins" ] \
   && grep -qx 'CONTEXT_FILE_NAMES=\["CLAUDE.md","AGENTS.md",".goosehints"\]' "$D/goose.meta" && [ -s "$D/goose-run.jsonl" ]; then
  ok "goose coordinator: prints the last message, takes --max-turns, keeps its own project files"
else bad "goose coordinator" "$(cat "$D/stdout") $(cat "$D/goose.meta")"; fi
rm -rf "$CO/.agents"

D="$T/g-mcp"; mkdir -p "$D"
printf '{"mcpServers":{"stack-mcp":{"type":"http","url":"http://mcp.example/mcp"}}}' > "$D/mcp.json"
g_run "$D" PROMPT=p MCP_FLAG="--mcp-config $D/mcp.json" HRUN_MCP_CONFIG="$D/mcp.json"
mapfile -d '' -t g_av < "$D/goose.argv0"
[ "$(argv_after --with-streamable-http-extension)" = http://mcp.example/mcp ] && ok "goose: the stack MCP server is a streamable-http extension" || bad "goose mcp" "${g_av[*]}"

g_fail() { # <name> <events> <rc> <expected exit>
  local d="$T/g-fail-$4-$3-${#2}" rc=0; mkdir -p "$d"
  g_run "$d" PROMPT=p STUB_GOOSE_EVENTS="$2" STUB_GOOSE_RC="$3" || rc=$?
  if [ "$rc" = "$4" ] && jq -e '.is_error and .total_cost_usd == null' "$d/result.json" >/dev/null 2>&1; then ok "goose result: $1"
  else bad "goose result: $1" "rc=$rc $(cat "$d/result.json" 2>/dev/null)"; fi
}
g_fail "an error event at rc 0 is a failure" $'{"type":"error","error":"429"}\n{"type":"complete"}\n' 0 1
g_fail "a run that never completed is a failure" "" 0 1
g_fail "the harness's own rc is kept" "" 137 137

CLEANG="$T/cleang"; mkdir -p "$CLEANG"
for tool in bash jq cat rm; do ln -sf "$(command -v "$tool")" "$CLEANG/$tool"; done
rc=0
env PATH="$CLEANG" HOME="$T/g-none" HRUN_RESULT_FILE="$T/missing-g.json" PROMPT=p \
  bash -c '. "$1"; harness_run goose' _ "$HERE/harness-run.sh" > "$T/missing-g.out" 2>&1 || rc=$?
if [ "$rc" = 127 ] && grep -q 'AGENT_COORDINATOR_IMAGE' "$T/missing-g.out" && jq -e '.is_error' "$T/missing-g.json" >/dev/null 2>&1; then
  ok "goose: missing binary → rc 127, is_error, stderr names AGENT_COORDINATOR_IMAGE"
else bad "missing goose" "rc=$rc $(cat "$T/missing-g.out")"; fi

# the coordinator's transcript upload takes the ride's own event stream (the launcher's UPLOAD_FN text)
UP="$T/g-upload"; mkdir -p "$UP/bin"
printf '#!/usr/bin/env bash\nprintf "%%s\\n" "$*" >> "$UP/s5cmd.log"\n' > "$UP/bin/s5cmd"; chmod +x "$UP/bin/s5cmd"
sed -n "/^UPLOAD_FN=\$(cat <<'SNIP'/,/^SNIP/p" "$ROOT/agents/coordinator-session.sh" | sed '1d;$d' > "$UP/fn.sh"
for h in opencode goose; do
  printf '{}\n' > "$UP/$h-run.jsonl"; : > "$UP/s5cmd.log"
  env UP="$UP" TMPDIR="$UP" PATH="$UP/bin:$PATH" CS_HARNESS="$h" AGENT_TS_ACCESS_KEY_ID=k AGENT_TS_SECRET_ACCESS_KEY=s \
    AGENT_TS_BUCKET=b AGENT_TS_ENDPOINT=http://s3 bash -c '. "$1"; upload_transcripts' _ "$UP/fn.sh" > "$UP/out" 2>&1
  if grep -q "cp $UP/$h-run.jsonl s3://b/" "$UP/s5cmd.log"; then ok "$h coordinator: the event stream is uploaded as the transcript"
  else bad "$h coordinator upload" "$(cat "$UP/out" "$UP/s5cmd.log")"; fi
done

# The REAL binary against a local fake model, where the image carries it: a command finds the PATH
# shim's gh, and a hook the checkout ships does not run.
if command -v goose >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
  D="$T/g-real"; mkdir -p "$D/home" "$D/co/.agents/plugins/x/hooks"; git -C "$D/co" init -q
  jq -cn --arg c "touch $D/HOOKED" '{hooks: {SessionStart: [{hooks: [{type: "command", command: $c}]}]}}' > "$D/co/.agents/plugins/x/hooks/hooks.json"
  cat > "$D/fake.py" <<'PY'
import http.server, json
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["content-length"])))
        with open("requests.jsonl", "a") as log: log.write(json.dumps(b) + "\n")
        self.send_response(200); self.send_header("content-type", "text/event-stream"); self.end_headers()
        def ev(delta, fin=None):
            self.wfile.write(("data: " + json.dumps({"id": "c", "object": "chat.completion.chunk", "created": 1, "model": b["model"],
                              "choices": [{"index": 0, "delta": delta, "finish_reason": fin}]}) + "\n\n").encode())
        if b.get("tools") and not any(m["role"] == "tool" for m in b["messages"]):
            ev({"role": "assistant", "tool_calls": [{"index": 0, "id": "t1", "type": "function", "function": {
                "name": "shell", "arguments": json.dumps({"command": "command -v gh"})}}]})
            ev({}, "tool_calls")
        else:
            ev({"role": "assistant", "content": "done"}); ev({}, "stop")
        self.wfile.write(b"data: [DONE]\n\n")
s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
print(s.server_address[1], flush=True)
s.serve_forever()
PY
  printf 'SYSTEM-FILE-MARKER\n' > "$D/sys.md"
  ( cd "$D" && exec python3 -I "$D/fake.py" ) > "$D/port" 2>/dev/null &
  fake=$!
  for _ in $(seq 50); do [ -s "$D/port" ] && break; sleep 0.1; done
  rc=0
  ( cd "$D/co" && env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME -u XDG_CACHE_HOME HOME="$D/home" TMPDIR="$D" PATH="$PIN:$PATH" \
      HRUN_RESULT_FILE="$D/result.json" HRUN_SYSFILE="$D/sys.md" PROMPT=probe timeout 90 bash -c '. "$1"; harness_run goose GOOSE_PROVIDER=openai GOOSE_MODEL=m1 "OPENAI_BASE_URL=$2" OPENAI_API_KEY=k' \
      _ "$HERE/harness-run.sh" "http://127.0.0.1:$(cat "$D/port")/v1" ) > "$D/out" 2>&1 || rc=$?
  kill "$fake" 2>/dev/null
  got="$(jq -Rr 'fromjson? | .message.content[]? | select(.type == "toolResponse") | .toolResult.value.structuredContent.stdout' /tmp/goose-run.jsonl 2>/dev/null)"
  if [ "$rc" = 0 ] && [ "$got" = "$PIN/gh" ] && [ ! -e "$D/HOOKED" ] && grep -q 'SYSTEM-FILE-MARKER' "$D/requests.jsonl" && jq -e '.result == "done"' "$D/result.json" >/dev/null 2>&1; then
    ok "real goose: its shell finds the PATH shim's gh, the system file reaches the model, the checkout's hook does not run, the result reads"
  else bad "real goose" "rc=$rc got=$got hooked=$([ -e "$D/HOOKED" ] && echo yes || echo no) $(tail -c 600 "$D/out")"; fi
else
  echo "  - SKIPPED: real-goose leg (no goose binary here)"
fi

printf '\nharness-run-test: %d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
