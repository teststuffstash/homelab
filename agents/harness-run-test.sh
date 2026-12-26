#!/usr/bin/env bash
# harness-run-test.sh — the acceptance behaviour suite for agents/harness-run.sh (homelab#5554).
# Runs under `bash agents/harness-run-test.sh` and as the clause-replay suite fixture
# `harness-run-arms` (agents/replay/fixtures/harness-run-arms/fixture.yaml).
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
  AGENT_GATEWAY_PULL_URL ANTHROPIC_MODEL STUB_CLAUDE_RC STUB_CODEX_RC STUB_CLAUDE_STREAM \
  STUB_CLAUDE_OMIT_COST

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
HRUN_RESULT_FILE="$T/stale.json" bash "$HERE/harness-run.sh" opencode > "$T/stale.out" 2>&1 || rc=$?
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

printf '\nharness-run-test: %d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
