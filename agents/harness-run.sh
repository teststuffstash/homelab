#!/usr/bin/env bash
# harness-run.sh — ONE runner for an admitted LLM session (Goal #4659 line 1; homelab#5554).
#
# It takes the harness (`claude`, `codex`, `opencode` or `goose`) and the env the admission answered, a prompt and a
# system file, runs that harness, and leaves ONE normalized result. The reviewer and the
# coordinator keep their own admission and prompts and call this script's arms instead of
# carrying an arm each. Sourcing this file defines functions ONLY (no top-level side effects);
# executing it runs `harness_run` and prints the normalized result JSON last:
#
#   bash agents/harness-run.sh [--max-turns N] <claude|codex|opencode|goose> [KEY=VAL ...]
#
# Functions:
#   harness_run <harness> [KEY=VAL ...]     dispatcher → one of the arm functions below
#   harness_run_claude [KEY=VAL ...]        the claude arm (one function for claude)
#   harness_run_codex  [KEY=VAL ...]        the codex arm (one function for codex)
#   harness_run_opencode [KEY=VAL ...]      the opencode arm (one function for opencode)
#   harness_run_goose  [KEY=VAL ...]        the goose arm (one function for goose)
#   goose_result_json <log> <rc> <model>    goose run stream-json stream → the same line
#   codex_result_json <log> <rc> <model>    codex exec --json stream → claude-shaped result line
#   opencode_result_json <log> <rc> <model> opencode run --format json stream → the same line
# The optional `[KEY=VAL ...]` arguments are passed to `env` for the harness process (the
# coordinator's dispatch env from `gw_admit --env-file`).
#
# Inputs (environment; `HRUN_*` overrides the launcher's existing variable):
#   HRUN_CALLER        reviewer (default) | coordinator — keeps each caller's prompt framing,
#                      missing-binary text, workdir/log paths and stdout contract byte-identical.
#   HRUN_MODEL         model name (default $MODEL). claude gets `--model`; the result JSON's
#                      `model` field carries it (codex gets its model via CODEX_MODEL from env,
#                      as agent-codex renders config.toml from it — never a `--model` argv flag).
#   HRUN_PROMPT        prompt text (default $PROMPT).
#   HRUN_PROMPT_FILE   read the prompt from this file instead (verbatim for file transport).
#   HRUN_SYSFILE       system prompt / rubric file (default $SYSFILE). claude passes it as
#                      `--append-system-prompt-file`; codex (no such flag) prepends it with
#                      HRUN_SYS_HEADER (default per caller) and a `---` separator; opencode reads it as
#                      the global `AGENTS.md` in its config directory.
#   HRUN_SYS_HEADER    header line for codex's prepended system block.
#   HRUN_CLAUDE_FLAGS  extra claude flags as one space-split string (coordinator passes
#                      $CS_REST_FLAGS). Default: --append-system-prompt-file $HRUN_SYSFILE when
#                      that is set, else $RUBRIC_FLAG (or $SYSFILE) + $MCP_FLAG + --permission-mode $PERM_MODE.
#   HRUN_MAX_TURNS     optional turn bound (or `--max-turns N` to harness_run / the CLI). Passed
#                      to claude as `--max-turns N`, to goose as GOOSE_MAX_TURNS (200 when unset); codex
#                      and opencode have no turn bound, say so on stderr and rely on the caller's wall clock.
#   HRUN_RESULT_FILE   where the normalized result object is written (default /tmp/result.json).
#                      Set EXPLICITLY EMPTY (`HRUN_RESULT_FILE=`) for coordinator live-stream
#                      mode: claude's stdout streams without `--output-format json`, codex,
#                      opencode and goose print their last message (and no result file is written).
#   HRUN_MCP_CONFIG    the claude-shaped MCP config codex, opencode and goose read the URL from when
#                      MCP_FLAG is set (default /tmp/mcp-config.json).
#   HRUN_MAX_ARGV_BYTES  argv string ceiling for inline prompt text (default 120000, safely under
#                      Linux MAX_ARG_STRLEN = 131072). Above it the prompt travels by FILE and
#                      argv carries a one-line `Read <file> in full ...` pointer. claude's system
#                      text always travels by file (`--append-system-prompt-file`).
#
# Result object (`claude --output-format json` shape, plus `harness` and `model`):
#   `is_error`, `result`, `num_turns`, `total_cost_usd`, `usage` are always present; a cost the
#   harness does not report is `null`, NEVER 0. A harness binary missing from PATH writes the
#   error object (`is_error:true`, when a result file is configured), prints a FATAL line naming
#   the harness and AGENT_COORDINATOR_IMAGE (the image to bump), and returns 127.

# >>>REPLAY:reviewer-codex-result>>>
# codex_result_json <codex exec --json log> <codex rc> <model> → ONE line: the fields the readers of
# claude's `--output-format json` object take (subtype, is_error, result, num_turns, usage,
# total_cost_usd), from codex's event stream (codex-rs exec_events.rs: thread.started, turn.completed
# {usage}, turn.failed {error}, error, item.completed {item: {type: agent_message, text}}). The log
# also carries agent-codex's stderr lines — anything not a JSON object is skipped. usage maps to
# claude's split: codex's input_tokens INCLUDES cached_input_tokens, claude's excludes cache reads.
# num_turns counts completed items (messages, commands, tool calls) — codex exec runs ONE turn.
# total_cost_usd is null: codex computes no cost (a subscription rail). The raw sums ride codex_usage.
codex_result_json() {
  [ -r "${1:-}" ] && jq -cRn --argjson rc "${2:-1}" --arg model "${3:-}" '
    [inputs | fromjson? | objects | select(.type | type == "string")] as $ev
    | [$ev[] | select(.type == "turn.completed") | .usage // {}] as $u
    | ($u | map(.input_tokens // 0) | add // 0) as $in
    | ($u | map(.cached_input_tokens // 0) | add // 0) as $cached
    | ($u | map(.output_tokens // 0) | add // 0) as $out
    | ($u | map(.reasoning_output_tokens // 0) | add // 0) as $reason
    | [$ev[] | if .type == "turn.failed" then (.error.message // "turn failed")
               elif .type == "error" then (.message // "error") else empty end] as $fail
    | ([$ev[] | select(.type == "item.completed" and .item.type == "agent_message") | .item.text // ""] | last // "") as $msg
    | (($rc != 0) or ($fail | length > 0)) as $err
    | {type: "result", subtype: (if $err then "error_during_execution" else "success" end), is_error: $err,
       harness: "codex", model: $model,
       session_id: ([$ev[] | select(.type == "thread.started") | .thread_id] | first // null),
       result: (if $msg != "" then $msg else ($fail | join("; ")) end),
       num_turns: ([$ev[] | select(.type == "item.completed")] | length),
       total_cost_usd: null,
       usage: {input_tokens: ([$in - $cached, 0] | max), output_tokens: $out, cache_read_input_tokens: $cached},
       codex_usage: {input_tokens: $in, cached_input_tokens: $cached, output_tokens: $out, reasoning_output_tokens: $reason}}' \
    "$1" 2>/dev/null \
    || jq -cn --arg model "${3:-}" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "codex",
       model: $model, result: "codex run log unreadable", num_turns: 0, total_cost_usd: null, usage: {}}'
}
# <<<REPLAY:reviewer-codex-result<<<

# The claude arm. `--max-turns` from HRUN_MAX_TURNS; stdin always /dev/null; large prompt by file.
harness_run_claude() (
  local model sysfile prompt pf p_arg rf rc plen
  # A prompt passed in the environment (`HRUN_PROMPT=... harness_run ...`, or an exported $PROMPT)
  # rides EVERY child's execve env (`cat`, `jq`, `claude`) and fails with E2BIG once it passes
  # MAX_ARG_STRLEN (131072), before argv is even built. Keep the value in a non-exported local in
  # this subshell and unset the env vars so children never inherit prompt text.
  local _hr_prompt_env="${HRUN_PROMPT+x}" _prompt_val="${HRUN_PROMPT-}" _prompt_var="${PROMPT-}"
  unset HRUN_PROMPT PROMPT
  local -a flags=() turn_flags=() env_cmd=() _rf=() _mf=()
  model="${HRUN_MODEL:-${MODEL:-}}"
  sysfile="${HRUN_SYSFILE-${SYSFILE:-}}"
  rf="${HRUN_RESULT_FILE-/tmp/result.json}"
  if ! command -v claude >/dev/null 2>&1; then
    echo "FATAL: harness claude is not on PATH in this image — session cannot run (bump AGENT_COORDINATOR_IMAGE)" >&2
    [ -z "$rf" ] || jq -cn --arg model "$model" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "claude",
       model: $model, result: "claude not on PATH", num_turns: 0, total_cost_usd: null, usage: {}}' > "$rf"
    return 127
  fi
  [ $# -eq 0 ] || env_cmd=(env "$@")

  if [ -n "${HRUN_CLAUDE_FLAGS+x}" ]; then
    # Caller flag string (CS_REST_FLAGS shape), IFS word-split by contract, never globbed.
    read -r -a flags <<< "$HRUN_CLAUDE_FLAGS"
  else
    flags=()
    if [ -z "${HRUN_SYSFILE+x}" ] && [ -n "${RUBRIC_FLAG:-}" ]; then
      read -r -a _rf <<< "$RUBRIC_FLAG"; flags+=("${_rf[@]}")
    elif [ -n "$sysfile" ] && [ -s "$sysfile" ]; then
      flags+=(--append-system-prompt-file "$sysfile")
    fi
    if [ -n "${MCP_FLAG:-}" ]; then
      read -r -a _mf <<< "$MCP_FLAG"; flags+=("${_mf[@]}")
    fi
    [ -z "${PERM_MODE:-}" ] || flags+=(--permission-mode "$PERM_MODE")
  fi
  [ -z "${HRUN_MAX_TURNS:-}" ] || turn_flags=(--max-turns "$HRUN_MAX_TURNS")

  # System text travels by file above; the prompt travels inline only while well under
  # MAX_ARG_STRLEN (131072), else by file with a one-line pointer on argv.
  if [ -n "$_hr_prompt_env" ]; then prompt="$_prompt_val"; else prompt="$_prompt_var"; fi
  [ -z "${HRUN_PROMPT_FILE:-}" ] || prompt="$(cat "$HRUN_PROMPT_FILE")"
  plen="$(LC_ALL=C; printf '%s' "${#prompt}")"
  if [ "$plen" -gt "${HRUN_MAX_ARGV_BYTES:-120000}" ]; then
    pf="${TMPDIR:-/tmp}/harness-claude-prompt.md"
    if [ -n "${HRUN_PROMPT_FILE:-}" ]; then
      cat "$HRUN_PROMPT_FILE" > "$pf"
    else
      printf '%s' "$prompt" > "$pf"
    fi
    p_arg="Read ${pf} in full and follow it exactly."
  else
    p_arg="$prompt"
  fi

  if [ -z "$rf" ]; then
    # Coordinator live-stream mode: claude prints to the pod log (no --output-format json file).
    "${env_cmd[@]}" claude -p --model "$model" "${flags[@]}" "${turn_flags[@]}" "$p_arg" </dev/null
    return $?
  fi
  "${env_cmd[@]}" claude -p --model "$model" "${flags[@]}" "${turn_flags[@]}" --output-format json "$p_arg" </dev/null > "$rf"
  rc=$?
  # Keep claude's fields verbatim (cost included — a subscription cost claude computed stays), add
  # harness/model, default only what a sparse object might omit (cost null, never 0), and mark a
  # nonzero rc as an error. Noise ahead of the object is skipped, as the launcher's `^{` parse does.
  # No object at all (claude killed, silent, or non-JSON output) → the error object, so the result
  # file never stays empty or raw; the raw text rides `result` and the pod log.
  local norm='if length == 1 and (.[0] | type) == "object" then .[0] else error("no result object") end
    | . + {harness: "claude", model: (if $model != "" then $model else (.model // "") end)}
    | .is_error = ((.is_error // false) or $rc != 0) | .result = (.result // "") | .num_turns = (.num_turns // 0)
    | .total_cost_usd = (.total_cost_usd // null) | .usage = (.usage // {})'
  if jq -cs --arg model "$model" --argjson rc "$rc" "$norm" "$rf" > "${rf}.hrun" 2>/dev/null \
     || sed -n '/^{/,$p' "$rf" | jq -cs --arg model "$model" --argjson rc "$rc" "$norm" > "${rf}.hrun" 2>/dev/null; then
    mv "${rf}.hrun" "$rf"
  else
    echo "harness-run: claude left no result object (rc ${rc})" >&2
    head -c 4000 "$rf" | sed 's/^/claude raw output: /' >&2
    jq -cn --arg model "$model" --argjson rc "$rc" --rawfile raw "$rf" '{type: "result", subtype: "error_during_execution",
       is_error: true, harness: "claude", model: $model,
       result: (if $raw != "" then $raw[0:4000] else "claude produced no output (rc \($rc))" end),
       num_turns: 0, total_cost_usd: null, usage: {}}' > "${rf}.hrun" && mv "${rf}.hrun" "$rf"
  fi
  return "$rc"
)

# >>>REPLAY:reviewer-codex-invoke>>>
# harness_run_codex — the codex arm (agent-codex, the image's seam, renders $CODEX_HOME/config.toml
# from the pulled OPENAI_BASE_URL/CODEX_MODEL (+ CODEX_MCP_URL) and runs `codex exec --json` in
# $WORKDIR, teeing to $RUN_LOG). codex has no --append-system-prompt-file: the system file is
# PREPENDED to the prompt. For the reviewer, /code-review (a claude skill codex lacks) is rewritten
# to the gh-API equivalent. codex flags: `-c allow_login_shell=false` (#4669 verdict-pin PATH shim)
# and `-c model_reasoning_effort=medium` BEFORE --dangerously-bypass-approvals-and-sandbox.
# _hrun_no_code_review <arm> — rewrites the caller's `p`: /code-review is a Claude Code skill, so a
# harness without it is told the gh-API equivalent. One home for the codex and opencode arms.
_hrun_no_code_review() {
  local pat rep
  pat='run /code-review to find correctness bugs and post them as inline PR comments'
  rep="read the whole diff (gh pr diff ${PR_NUMBER:-}) and the code around each change to find correctness bugs, and post each one as an inline PR comment (gh api repos/${REPO_SLUG:-}/pulls/${PR_NUMBER:-}/comments -f commit_id=\"\$(cat /tmp/reviewed-head)\" -f path=<file> -F line=<line> -f side=RIGHT -f body=<finding>)"
  case "$p" in *"$pat"*) p="${p//"$pat"/"$rep"}";; *) echo "WARN: $1 arm — the /code-review instruction was not found in the prompt; it rides unrewritten" >&2;; esac
}

harness_run_codex() (
  local caller model sysfile header p p_arg mcp="" rc _log _pf _wd plen rf
  local -a env_cmd=()
  # Same E2BIG guard as harness_run_claude: never pass prompt text down in a child's environment.
  local _hr_prompt_env="${HRUN_PROMPT+x}" _prompt_val="${HRUN_PROMPT-}" _prompt_var="${PROMPT-}"
  unset HRUN_PROMPT PROMPT
  caller="${HRUN_CALLER:-reviewer}"
  model="${HRUN_MODEL:-${MODEL:-}}"
  rf="${HRUN_RESULT_FILE-/tmp/result.json}"
  if ! command -v agent-codex >/dev/null 2>&1; then
    if [ "$caller" = "coordinator" ]; then
      echo "FATAL: the gateway admitted this tick on the codex rail, but agent-codex is not on PATH in this image (bump AGENT_COORDINATOR_IMAGE)" >&2
      [ -z "$rf" ] || jq -cn --arg model "$model" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "codex",
         model: $model, result: "agent-codex not on PATH", num_turns: 0, total_cost_usd: null, usage: {}}' > "$rf"
    else
      echo "FATAL: the gateway admitted this review on the codex rail, but agent-codex is not on PATH in this image — no review runs (bump AGENT_COORDINATOR_IMAGE)" >&2
      [ -z "$rf" ] || jq -cn --arg model "$model" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "codex",
         model: $model, result: "agent-codex not on PATH", num_turns: 0, total_cost_usd: null, usage: {}}' > "$rf"
    fi
    return 127
  fi
  [ $# -eq 0 ] || env_cmd=(env "$@")

  # HRUN_MAX_TURNS: codex has no --max-turns; say so and leave bounding to the caller's wall clock.
  if [ -n "${HRUN_MAX_TURNS:-}" ]; then
    echo "harness-run: codex has no turn bound (--max-turns ${HRUN_MAX_TURNS} not applicable) — relying on the caller's wall-clock bound" >&2
  fi

  sysfile="${HRUN_SYSFILE-${SYSFILE:-}}"
  if [ -z "${HRUN_SYS_HEADER:-}" ]; then
    if [ "$caller" = "coordinator" ]; then
      header="SYSTEM INSTRUCTIONS — the coordinator brief. Follow it as system-level rules for this whole session."
    else
      header="SYSTEM INSTRUCTIONS — the project review rubric and the attached lenses. Follow them as system-level rules for this whole session."
    fi
  else
    header="$HRUN_SYS_HEADER"
  fi

  if [ -n "${HRUN_PROMPT_FILE:-}" ]; then p="$(cat "$HRUN_PROMPT_FILE")"
  elif [ -n "$_hr_prompt_env" ]; then p="$_prompt_val"
  else p="$_prompt_var"; fi
  # /code-review is rewritten for the reviewer only.
  [ "$caller" = "coordinator" ] || _hrun_no_code_review codex

  if [ -n "${HRUN_PROMPT_FILE:-}" ] && [ "$caller" = "coordinator" ]; then
    # Coordinator always hands codex a prompt FILE (the live brief is >128 KiB) and keeps its
    # exact byte layout: header + brief verbatim + separator + the run prompt verbatim.
    _pf="${TMPDIR:-/tmp}/coord-codex-prompt.md"
    _wd="$PWD"
    _log="${TMPDIR:-/tmp}/codex-run.jsonl"
    { if [ -n "$sysfile" ] && [ -s "$sysfile" ]; then
        printf '%s\n\n' "$header"
        cat "$sysfile"
        printf '\n\n---\n\n'
      fi
      cat "$HRUN_PROMPT_FILE"
    } > "$_pf"
    p_arg="Read ${_pf} in full and follow it exactly: it holds your system instructions (the coordinator brief), then your task."
  else
    if [ -n "$sysfile" ] && [ -s "$sysfile" ]; then
      p="${header}"$'\n\n'"$(cat "$sysfile")"$'\n\n---\n\n'"${p}"
    fi
    plen="$(LC_ALL=C; printf '%s' "${#p}")"
    if [ "$caller" = "coordinator" ]; then
      _wd="$PWD"; _log="${TMPDIR:-/tmp}/codex-run.jsonl"; _pf="${TMPDIR:-/tmp}/coord-codex-prompt.md"
    else
      _wd="$(git rev-parse --show-toplevel 2>/dev/null || echo /work/repo)"
      _log="/tmp/codex-run.jsonl"; _pf="${TMPDIR:-/tmp}/review-codex-prompt.md"
    fi
    if [ "$plen" -gt "${HRUN_MAX_ARGV_BYTES:-120000}" ]; then
      printf '%s' "$p" > "$_pf"
      p_arg="Read ${_pf} in full and follow it exactly."
    else
      p_arg="$p"
    fi
    if [ -n "${MCP_FLAG:-}" ]; then
      mcp="$(jq -r '.mcpServers["stack-mcp"].url // empty' "${HRUN_MCP_CONFIG:-/tmp/mcp-config.json}" 2>/dev/null)"
    fi
    echo "→ codex arm: agent-codex in ${_wd} (model ${MODEL:-?}${mcp:+; mcp $mcp})"
  fi

  rm -f "$_log"
  # The JSONL stays in RUN_LOG; only agent-codex's non-JSON lines (its banner, codex's stderr) reach
  # the pod log. stdin is /dev/null: codex exec appends a piped stdin to the prompt (homelab#4657).
  # allow_login_shell=false: codex runs the model's commands in a LOGIN shell by default, and
  # /etc/profile re-assigns PATH for uid 1000 — dropping /tmp/verdict-pin from the front (homelab#3444).
  # model_reasoning_effort=medium (operator, 2026-12-17): unset, the model's advertised default applies.
  ( export WORKDIR="$_wd" RUN_LOG="$_log"
    [ -z "$mcp" ] || export CODEX_MCP_URL="$mcp"
    "${env_cmd[@]}" agent-codex -c allow_login_shell=false -c model_reasoning_effort=medium \
      --dangerously-bypass-approvals-and-sandbox "$p_arg" </dev/null | grep -v '^{'
    exit "${PIPESTATUS[0]}" )
  rc=$?

  if [ -n "$rf" ]; then
    codex_result_json "$_log" "$rc" "$model" > "$rf"
  fi
  if [ "$caller" = "coordinator" ]; then
    jq -rRn '[inputs | fromjson? | objects | select(.type == "item.completed" and .item.type == "agent_message") | .item.text] | last // empty' \
      "$_log" 2>/dev/null
  fi
  return "$rc"
)
# <<<REPLAY:reviewer-codex-invoke<<<

# >>>REPLAY:harness-opencode>>>
# opencode_result_json <opencode run --format json log> <rc> <model> → ONE line, codex_result_json's
# shape. Events (opencode 2.5.1, observed): step_start, tool_use {part}, text {part.text},
# step_finish {part.tokens: {input, output, reasoning, cache: {read, write}}}, retry, error {error:
# {type, message}}. tokens.input already excludes cache reads. A log with no step_finish did no
# model step: an error whatever the rc. total_cost_usd is null: the dispatch env's provider block
# carries no price, so opencode's own cost is 0, which is not a report.
opencode_result_json() {
  [ -r "${1:-}" ] && jq -cRn --argjson rc "${2:-1}" --arg model "${3:-}" '
    [inputs | fromjson? | objects | select(.type | type == "string")] as $ev
    | [$ev[] | select(.type == "step_finish") | .part.tokens // {}] as $t
    | [$ev[] | select(.type == "error") | "\(.error.type // "error"): \(.error.message // "no message")"] as $fail
    | ([$ev[] | select(.type == "text") | .part.text // ""] | last // "") as $msg
    | (($rc != 0) or ($fail | length > 0) or ($t | length == 0)) as $err
    | {type: "result", subtype: (if $err then "error_during_execution" else "success" end), is_error: $err,
       harness: "opencode", model: $model,
       session_id: ([$ev[] | .sessionID // empty] | first // null),
       result: (if $msg != "" then $msg else ($fail | join("; ")) end),
       num_turns: ([$ev[] | select(.type == "text" or .type == "tool_use")] | length),
       total_cost_usd: null,
       usage: {input_tokens: ($t | map(.input // 0) | add // 0),
               output_tokens: ($t | map((.output // 0) + (.reasoning // 0)) | add // 0),
               cache_read_input_tokens: ($t | map(.cache.read // 0) | add // 0),
               cache_creation_input_tokens: ($t | map(.cache.write // 0) | add // 0)}}' \
    "$1" 2>/dev/null \
    || jq -cn --arg model "${3:-}" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "opencode",
       model: $model, result: "opencode run log unreadable", num_turns: 0, total_cost_usd: null, usage: {}}'
}

# harness_fault_sig <stderr file> — the worker's `harness-fault` signature (agent-session.sh
# harness_fault_sig, homelab#2867): opencode auto-rejected a permission and the tool call died on it.
# The PAIR, each line at column 0 (ANSI colour codes allowed), read off opencode's own stderr only.
harness_fault_sig() {
  local esc ansi
  esc="$(printf '\033')"; ansi="(${esc}\[[0-9;]*m)*"
  grep -qE "^${ansi}! ${ansi}permission requested: .*; auto-rejecting" "$1" 2>/dev/null \
    && grep -qE "^${ansi}Error: ${ansi}The user rejected permission to use this specific tool call" "$1" 2>/dev/null
}
# What the callers read after the arm (its subshell hands no variable up): a record file for a caller
# in the same shell (the coordinator), and one column-0 line on the pod log for a caller outside the
# pod (the reviewer's launcher).
_hrun_fault_record() { printf '%s' "${TMPDIR:-/tmp}/opencode-harness-fault"; }
harness_fault_seen() { [ -e "$(_hrun_fault_record)" ]; }

# harness_run_opencode — the opencode arm. Provider, token and model are the dispatch env's one
# variable, OPENCODE_CONFIG_CONTENT (GW-SESSIONS-ENV); the arm names no model. The system file is the
# global AGENTS.md in the config directory. `--standalone` runs a private server, so the model's
# commands inherit THIS process's env (the dispatch env, the verdict-pin PATH) and not that of a
# background service; `--auto` approves what is not denied (the claude arm's bypassPermissions).
# The shell is `<shell> -c`, non-login (observed on 2.5.1): no profile re-assigns PATH; SHELL is
# pinned and BASH_ENV dropped so nothing else does. stdin is /dev/null (opencode >=2 waits on a
# piped stdin). The reviewer runs in the PR's checkout, where the PR's own opencode.json could
# replace that shell and load plugins: its project config is off, and the project's CLAUDE.md and
# AGENTS.md (one copy when identical), which that switch also drops, are appended to the system text.
# Returns 127 (no binary) or 126 (the session could not be set up) before any model request.
# A session whose stderr carries harness_fault_sig is marked, whatever its rc; the rc and the result
# object are unchanged.
harness_run_opencode() (
  local caller model sysfile p p_arg="" rf rc _log _pf _wd plen cfg mcp="" doc res f _err
  local -a env_cmd=()
  # Same E2BIG guard as harness_run_claude: never pass prompt text down in a child's environment.
  local _hr_prompt_env="${HRUN_PROMPT+x}" _prompt_val="${HRUN_PROMPT-}" _prompt_var="${PROMPT-}"
  unset HRUN_PROMPT PROMPT
  caller="${HRUN_CALLER:-reviewer}"
  model="${HRUN_MODEL:-${MODEL:-}}"
  rf="${HRUN_RESULT_FILE-/tmp/result.json}"
  _err="${TMPDIR:-/tmp}/opencode-stderr.log"
  rm -f "$(_hrun_fault_record)" "$_err"
  _fail() {  # <rc> <result text>
    echo "FATAL: the gateway admitted this session on the opencode harness, but $2 — no session runs (bump AGENT_COORDINATOR_IMAGE if the image lacks it)" >&2
    [ -z "$rf" ] || jq -cn --arg model "$model" --arg r "$2" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "opencode",
       model: $model, result: $r, num_turns: 0, total_cost_usd: null, usage: {}}' > "$rf"
    return "$1"
  }
  command -v opencode >/dev/null 2>&1 || { _fail 127 "opencode is not on PATH"; return; }
  [ $# -eq 0 ] || env_cmd=(env "$@")
  if [ -n "${HRUN_MAX_TURNS:-}" ]; then
    echo "harness-run: opencode has no turn bound (--max-turns ${HRUN_MAX_TURNS} not applicable) — relying on the caller's wall-clock bound" >&2
  fi

  if [ "$caller" = "coordinator" ]; then
    _wd="$PWD"; _log="${TMPDIR:-/tmp}/opencode-run.jsonl"
  else
    _wd="$(git rev-parse --show-toplevel 2>/dev/null || echo /work/repo)"; _log="/tmp/opencode-run.jsonl"
  fi

  sysfile="${HRUN_SYSFILE-${SYSFILE:-}}"
  cfg="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
  mkdir -p "$cfg" && rm -f "$cfg/AGENTS.md" || { _fail 126 "its config directory ${cfg} is not writable"; return; }
  # A named system file that is missing fails as claude's --append-system-prompt-file does.
  [ -z "$sysfile" ] || [ -r "$sysfile" ] || { _fail 126 "the system file ${sysfile} is not readable"; return; }
  {
    [ -z "$sysfile" ] || cat "$sysfile"
    if [ "$caller" != "coordinator" ]; then
      for f in "$_wd/CLAUDE.md" "$_wd/AGENTS.md"; do
        [ -s "$f" ] || continue
        # a CLAUDE.md may only import AGENTS.md (`@AGENTS.md`, not expanded here): both go in
        [ "${f##*/}" != AGENTS.md ] || ! cmp -s "$_wd/CLAUDE.md" "$f" || continue
        printf '\n\n---\n\nPROJECT INSTRUCTIONS (%s of the checkout):\n\n' "${f##*/}"; cat "$f"
      done
    fi
  } > "$cfg/AGENTS.md" || { _fail 126 "the system file could not be written to ${cfg}"; return; }

  if [ -n "${HRUN_PROMPT_FILE:-}" ]; then p="$(cat "$HRUN_PROMPT_FILE")"
  elif [ -n "$_hr_prompt_env" ]; then p="$_prompt_val"
  else p="$_prompt_var"; fi
  [ "$caller" = "coordinator" ] || _hrun_no_code_review opencode
  plen="$(LC_ALL=C; printf '%s' "${#p}")"
  if [ "$plen" -gt "${HRUN_MAX_ARGV_BYTES:-120000}" ]; then
    _pf="${TMPDIR:-/tmp}/harness-opencode-prompt.md"
    printf '%s' "$p" > "$_pf"
    p_arg="Read ${_pf} in full and follow it exactly."
  else
    p_arg="$p"
  fi

  # The stack's MCP server rides a second config FILE, which opencode merges with the dispatch env's
  # OPENCODE_CONFIG_CONTENT: the provider block is never rewritten.
  if [ -n "${MCP_FLAG:-}" ]; then
    mcp="$(jq -r '.mcpServers["stack-mcp"].url // empty' "${HRUN_MCP_CONFIG:-/tmp/mcp-config.json}" 2>/dev/null)"
    if [ -n "$mcp" ]; then
      doc="${TMPDIR:-/tmp}/opencode-mcp.json"
      jq -cn --arg url "$mcp" '{"$schema": "https://opencode.ai/config.json", mcp: {"stack-mcp": {type: "remote", url: $url}}}' > "$doc"
    fi
  fi
  echo "→ opencode arm: opencode run in ${_wd} (model ${model:-?}${mcp:+; mcp $mcp})" >&2

  rm -f "$_log"
  # The event stream stays in the run log; only stderr reaches the pod log, without `{` lines.
  ( cd "$_wd" || exit 126
    export SHELL=/bin/bash OPENCODE_DISABLE_AUTOUPDATE=1 OPENCODE_DISABLE_MODELS_FETCH=1 OPENCODE_DISABLE_SHARE=1
    unset BASH_ENV ENV
    [ "$caller" = "coordinator" ] || export OPENCODE_DISABLE_PROJECT_CONFIG=1
    [ -z "$mcp" ] || export OPENCODE_CONFIG="$doc"
    "${env_cmd[@]}" opencode run --standalone --auto --format json -- "$p_arg" </dev/null 2>&1 >"$_log" | grep -v '^{' | tee "$_err"
    exit "${PIPESTATUS[0]}" )
  rc=$?
  if harness_fault_sig "$_err"; then
    : > "$(_hrun_fault_record)"
    echo "harness-run: opencode harness-fault — the harness auto-rejected its own permission" >&2
  fi

  res="$(opencode_result_json "$_log" "$rc" "$model")"
  [ -z "$rf" ] || printf '%s\n' "$res" > "$rf"
  if [ "$caller" = "coordinator" ]; then
    jq -rRn '[inputs | fromjson? | objects | select(.type == "text") | .part.text] | last // empty' "$_log" 2>/dev/null
  fi
  # An error event or a run with no model step is a failed session even at rc 0.
  if [ "$(jq -r '.is_error' <<<"$res" 2>/dev/null)" != "false" ]; then
    # The error events, never the model's text, on ONE line: the launcher reads a `{` line as the
    # start of the result JSON.
    f="$(jq -rRn '[inputs | fromjson? | objects | select(.type == "error") | "\(.error.type // "error"): \(.error.message // "no message")"]
      | join("; ") | gsub("[\r\n]+"; " ")' "$_log" 2>/dev/null | head -c 500)"
    echo "harness-run: opencode session failed (rc ${rc}): ${f:-no error event in the run log}" >&2
    [ "$rc" -ne 0 ] || rc=1
  fi
  return "$rc"
)
# <<<REPLAY:harness-opencode<<<

# >>>REPLAY:harness-goose>>>
# goose_result_json <goose run --output-format stream-json log> <rc> <model> → ONE line,
# codex_result_json's shape. Events (goose 1.60.2, observed): message {message: {role, content:
# [text | toolRequest | toolResponse | error]}} (assistant text arrives in chunks sharing the
# message id), error {error}, complete {input_tokens, output_tokens, cache_read_input_tokens,
# cache_write_input_tokens}. input_tokens INCLUDES the cache reads. A log with no `complete` did not
# finish: an error whatever the rc. total_cost_usd is null: goose reports none.
goose_result_json() {
  [ -r "${1:-}" ] && jq -cRn --argjson rc "${2:-1}" --arg model "${3:-}" '
    [inputs | fromjson? | objects | select(.type | type == "string")] as $ev
    | [$ev[] | select(.type == "message") | .message | .id as $id | .role as $role
       | .content[]? | {id: $id, role: $role, type: .type, text: (.text // "")}] as $c
    | (reduce $c[] as $x ({segs: [], open: null};
        if $x.role == "assistant" and $x.type == "text" then
          (if .open == $x.id and (.segs | length) > 0 then .segs[-1] += $x.text else .segs += [$x.text] | .open = $x.id end)
        else .open = null end) | .segs | map(select(test("\\S")))) as $msgs
    | [$ev[] | select(.type == "error") | .error // "error" | tostring] as $fail
    | ([$ev[] | select(.type == "complete")] | last) as $done
    | (($rc != 0) or ($fail | length > 0) or ($done == null)) as $err
    | ($done.cache_read_input_tokens // 0) as $cached
    | {type: "result", subtype: (if $err then "error_during_execution" else "success" end), is_error: $err,
       harness: "goose", model: $model, session_id: null,
       result: (($msgs | last) // ($fail | join("; "))),
       num_turns: (($msgs | length) + ([$c[] | select(.type == "toolRequest")] | length)),
       total_cost_usd: null,
       usage: {input_tokens: ([($done.input_tokens // 0) - $cached, 0] | max),
               output_tokens: ($done.output_tokens // 0),
               cache_read_input_tokens: $cached,
               cache_creation_input_tokens: ($done.cache_write_input_tokens // 0)}}' \
    "$1" 2>/dev/null \
    || jq -cn --arg model "${3:-}" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "goose",
       model: $model, result: "goose run log unreadable", num_turns: 0, total_cost_usd: null, usage: {}}'
}

# harness_run_goose — the goose arm, the second harness of the openai dialect. Provider, base URL,
# token and model are the dispatch env's GOOSE_PROVIDER / OPENAI_BASE_URL / OPENAI_API_KEY /
# GOOSE_MODEL (GW-SESSIONS-ENV); the arm names no model. The prompt is always a file (`-i`), and the
# system text is prepended to it: goose drops `--system` beside `-i` (observed on 1.60.2).
# `--no-profile` with the `developer` builtin only; GOOSE_MODE=auto approves (the claude
# arm's bypassPermissions); GOOSE_MAX_TURNS is the turn bound (HRUN_MAX_TURNS, else 200).
# GOOSE_MAX_TOKENS=16384: the default cut tool calls off (-32602). The shell is pinned and BASH_ENV
# dropped, so the verdict-pin PATH stands. The reviewer runs in the PR's checkout, and goose RUNS the
# hooks of the working directory's `.agents/plugins/` (observed on 1.60.2): the directory is moved
# out of the checkout first. Its AGENTS.md / .goosehints loading is off there too, and the project's
# CLAUDE.md and AGENTS.md are appended to the system text, as the opencode arm does.
# Returns 127 (no binary) or 126 (the session could not be set up) before any model request.
harness_run_goose() (
  local caller model sysfile p rf rc _log _pf _sys _wd res f mcp="" hints header moved=""
  local -a env_cmd=() mcp_flags=()
  # Same E2BIG guard as harness_run_claude: never pass prompt text down in a child's environment.
  local _hr_prompt_env="${HRUN_PROMPT+x}" _prompt_val="${HRUN_PROMPT-}" _prompt_var="${PROMPT-}"
  unset HRUN_PROMPT PROMPT
  caller="${HRUN_CALLER:-reviewer}"
  model="${HRUN_MODEL:-${MODEL:-}}"
  rf="${HRUN_RESULT_FILE-/tmp/result.json}"
  _fail() {  # <rc> <result text>
    echo "FATAL: the gateway admitted this session on the goose harness, but $2 — no session runs (bump AGENT_COORDINATOR_IMAGE if the image lacks it)" >&2
    [ -z "$rf" ] || jq -cn --arg model "$model" --arg r "$2" '{type: "result", subtype: "error_during_execution", is_error: true, harness: "goose",
       model: $model, result: $r, num_turns: 0, total_cost_usd: null, usage: {}}' > "$rf"
    return "$1"
  }
  command -v goose >/dev/null 2>&1 || { _fail 127 "goose is not on PATH"; return; }
  [ $# -eq 0 ] || env_cmd=(env "$@")

  if [ "$caller" = "coordinator" ]; then
    _wd="$PWD"; _log="${TMPDIR:-/tmp}/goose-run.jsonl"; hints='["CLAUDE.md","AGENTS.md",".goosehints"]'
    header="SYSTEM INSTRUCTIONS — the coordinator brief. Follow it as system-level rules for this whole session."
  else
    _wd="$(git rev-parse --show-toplevel 2>/dev/null || echo /work/repo)"; _log="/tmp/goose-run.jsonl"; hints='[]'
    header="SYSTEM INSTRUCTIONS — the project review rubric and the attached lenses. Follow them as system-level rules for this whole session."
    if [ -e "$_wd/.agents/plugins" ] || [ -L "$_wd/.agents/plugins" ]; then
      moved="$(mktemp -d)" && mv "$_wd/.agents/plugins" "$moved/" \
        || { _fail 126 "the checkout's .agents/plugins could not be moved out of goose's reach"; return; }
      echo "→ goose arm: the checkout's .agents/plugins moved to ${moved}/plugins — its hooks do not run" >&2
    fi
  fi

  sysfile="${HRUN_SYSFILE-${SYSFILE:-}}"
  _sys="${TMPDIR:-/tmp}/harness-goose-system.md"
  # A named system file that is missing fails as claude's --append-system-prompt-file does.
  [ -z "$sysfile" ] || [ -r "$sysfile" ] || { _fail 126 "the system file ${sysfile} is not readable"; return; }
  {
    [ -z "$sysfile" ] || cat "$sysfile"
    if [ "$caller" != "coordinator" ]; then
      [ -z "$moved" ] || printf '\n\nThe checkout'\''s .agents/plugins directory was moved to %s/plugins: read it there.\n' "$moved"
      for f in "$_wd/CLAUDE.md" "$_wd/AGENTS.md"; do
        [ -s "$f" ] || continue
        [ "${f##*/}" != AGENTS.md ] || ! cmp -s "$_wd/CLAUDE.md" "$f" || continue
        printf '\n\n---\n\nPROJECT INSTRUCTIONS (%s of the checkout):\n\n' "${f##*/}"; cat "$f"
      done
    fi
  } > "$_sys" || { _fail 126 "the system file could not be written to ${_sys}"; return; }

  if [ -n "${HRUN_PROMPT_FILE:-}" ]; then p="$(cat "$HRUN_PROMPT_FILE")"
  elif [ -n "$_hr_prompt_env" ]; then p="$_prompt_val"
  else p="$_prompt_var"; fi
  [ "$caller" = "coordinator" ] || _hrun_no_code_review goose

  _pf="${TMPDIR:-/tmp}/harness-goose-prompt.md"
  {
    [ ! -s "$_sys" ] || { printf '%s\n\n' "$header"; cat "$_sys"; printf '\n\n---\n\n'; }
    printf '%s' "$p"
  } > "$_pf" || { _fail 126 "the prompt could not be written to ${_pf}"; return; }

  if [ -n "${MCP_FLAG:-}" ]; then
    mcp="$(jq -r '.mcpServers["stack-mcp"].url // empty' "${HRUN_MCP_CONFIG:-/tmp/mcp-config.json}" 2>/dev/null)"
    [ -z "$mcp" ] || mcp_flags=(--with-streamable-http-extension "$mcp")
  fi
  echo "→ goose arm: goose run in ${_wd} (model ${model:-?}${mcp:+; mcp $mcp})" >&2

  rm -f "$_log"
  # The event stream stays in the run log; only stderr reaches the pod log, without `{` lines.
  ( cd "$_wd" || exit 126
    export SHELL=/bin/bash GOOSE_SHELL=/bin/bash GOOSE_MODE=auto GOOSE_DISABLE_KEYRING=1 GOOSE_TELEMETRY_ENABLED=false \
      GOOSE_DISABLE_SESSION_NAMING=true GOOSE_MAX_TOKENS=16384 GOOSE_MAX_TURNS="${HRUN_MAX_TURNS:-200}" CONTEXT_FILE_NAMES="$hints"
    unset BASH_ENV ENV
    "${env_cmd[@]}" goose run --no-session --no-profile --with-builtin developer -q --output-format stream-json \
      "${mcp_flags[@]}" -i "$_pf" </dev/null 2>&1 >"$_log" | grep -v '^{'
    exit "${PIPESTATUS[0]}" )
  rc=$?

  res="$(goose_result_json "$_log" "$rc" "$model")"
  [ -z "$rf" ] || printf '%s\n' "$res" > "$rf"
  if [ "$caller" = "coordinator" ]; then
    jq -r 'if .is_error then empty else .result end' <<<"$res" 2>/dev/null
  fi
  # An error event or a run that never completed is a failed session even at rc 0.
  if [ "$(jq -r '.is_error' <<<"$res" 2>/dev/null)" != "false" ]; then
    f="$(jq -rRn '[inputs | fromjson? | objects | select(.type == "error") | .error | tostring]
      | join("; ") | gsub("[\r\n]+"; " ")' "$_log" 2>/dev/null | head -c 500)"
    echo "harness-run: goose session failed (rc ${rc}): ${f:-no error event in the run log}" >&2
    [ "$rc" -ne 0 ] || rc=1
  fi
  return "$rc"
)
# <<<REPLAY:harness-goose<<<

# Dispatcher: `harness_run [--max-turns N] <claude|codex|opencode|goose> [KEY=VAL ...]`.
harness_run() {
  local HRUN_MAX_TURNS="${HRUN_MAX_TURNS-}"
  if [ "${1:-}" = "--max-turns" ]; then
    HRUN_MAX_TURNS="${2:-}"
    export HRUN_MAX_TURNS
    shift 2
  fi
  local _h="${1:-}"
  [ $# -eq 0 ] || shift
  case "$_h" in
    claude) harness_run_claude "$@" ;;
    codex)  harness_run_codex "$@" ;;
    opencode) harness_run_opencode "$@" ;;
    goose) harness_run_goose "$@" ;;
    *)
      echo "FATAL: harness-run.sh has no arm for harness '${_h:-<empty>}' (supported: claude, codex, opencode, goose)" >&2
      return 2 ;;
  esac
}

if [[ "${BASH_SOURCE[0]:-}" == "${0:-}" && "${BASH_SOURCE[0]:-}" == *harness-run.sh ]]; then
  _hrun_rc=0
  _hrun_rf="${HRUN_RESULT_FILE-/tmp/result.json}"
  # A previous run's result must never print as this one's (an unknown harness writes none).
  [ -z "$_hrun_rf" ] || rm -f "$_hrun_rf"
  harness_run "$@" || _hrun_rc=$?
  if [ -n "$_hrun_rf" ] && [ -s "$_hrun_rf" ]; then
    cat "$_hrun_rf"
  fi
  exit "$_hrun_rc"
fi
