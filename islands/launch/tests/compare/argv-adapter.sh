# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `argv-max-turns` comparison's
# throwaway copy of the replay harness. Its `REPLAY:argv-parse` clause hands the row's argv to
# `argv.py` (argv-adapter.py) as the flags after the repo — the family's rows carry no repo, the
# clause stands after the launcher's `shift` — and translates the answer back: the exported caps,
# the stderr line, the exit code. It decides nothing itself.
# >>>REPLAY:argv-parse>>>
_av_out="$(mktemp)"; _av_rc=0
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/argv-adapter.py" "$_av_out" "$@" || _av_rc=$?
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_av_out"; rm -f "$_av_out"
[ "$_av_rc" -eq 0 ] || exit "$_av_rc"
set --
# <<<REPLAY:argv-parse<<<
