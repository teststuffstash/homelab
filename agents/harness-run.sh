#!/usr/bin/env bash
# harness-run.sh — ONE runner for an admitted LLM session (Goal #4659 line 1; homelab#5554).
#
# It takes the harness (`claude` or `codex`) and the env the admission answered, a prompt and a
# system file, runs that harness, and leaves ONE normalized result. The reviewer and the
# coordinator keep their own admission and prompts and call this script's arms instead of
# carrying an arm each. Sourcing this file defines functions ONLY (no top-level side effects);
# executing it runs `harness_run` and prints the normalized result JSON last:
#
#   bash agents/harness-run.sh [--max-turns N] <claude|codex> [KEY=VAL ...]
#
# Functions:
#   harness_run <harness> [KEY=VAL ...]     dispatcher → one of the two arm functions below
#   harness_run_claude [KEY=VAL ...]        the claude arm (one function for claude)
#   harness_run_codex  [KEY=VAL ...]        the codex arm (one function for codex)
#   codex_result_json <log> <rc> <model>    codex exec --json stream → claude-shaped result line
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
#                      HRUN_SYS_HEADER (default per caller) and a `---` separator.
#   HRUN_SYS_HEADER    header line for codex's prepended system block.
#   HRUN_CLAUDE_FLAGS  extra claude flags as one space-split string (coordinator passes
#                      $CS_REST_FLAGS). Default: --append-system-prompt-file $HRUN_SYSFILE when
#                      that is set, else $RUBRIC_FLAG (or $SYSFILE) + $MCP_FLAG + --permission-mode $PERM_MODE.
#   HRUN_MAX_TURNS     optional turn bound (or `--max-turns N` to harness_run / the CLI). Passed
#                      to claude as `--max-turns N`; codex has no turn bound, says so on stderr
#                      and relies on the caller's wall-clock bound.
#   HRUN_RESULT_FILE   where the normalized result object is written (default /tmp/result.json).
#                      Set EXPLICITLY EMPTY (`HRUN_RESULT_FILE=`) for coordinator live-stream
#                      mode: claude's stdout streams without `--output-format json`, codex
#                      prints its last agent_message (and no result file is written).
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
harness_run_codex() (
  local caller model sysfile header p p_arg mcp="" pat rep rc _log _pf _wd plen rf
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
  if [ "$caller" != "coordinator" ]; then
    pat='run /code-review to find correctness bugs and post them as inline PR comments'
    rep="read the whole diff (gh pr diff ${PR_NUMBER:-}) and the code around each change to find correctness bugs, and post each one as an inline PR comment (gh api repos/${REPO_SLUG:-}/pulls/${PR_NUMBER:-}/comments -f commit_id=\"\$(cat /tmp/reviewed-head)\" -f path=<file> -F line=<line> -f side=RIGHT -f body=<finding>)"
    case "$p" in *"$pat"*) p="${p//"$pat"/"$rep"}";; *) echo "WARN: codex arm — the /code-review instruction was not found in the prompt; it rides unrewritten" >&2;; esac
  fi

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
      mcp="$(jq -r '.mcpServers["stack-mcp"].url // empty' /tmp/mcp-config.json 2>/dev/null)"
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

# Dispatcher: `harness_run [--max-turns N] <claude|codex> [KEY=VAL ...]`.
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
    *)
      echo "FATAL: harness-run.sh has no arm for harness '${_h:-<empty>}' (supported: claude, codex)" >&2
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
