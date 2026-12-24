# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `context-prefetch` families' comparison's
# throwaway copy of the replay harness. Its `REPLAY:context-prefetch` clause hands the fixture's launcher
# variables to `bundle-run-adapter.py`, which makes the island's reads of the bundle and its ConfigMap calls over
# the harness's `gh` and `kubectl`. What comes back is shell assignments: the three files the fixtures' `post.sh`
# looks into, the text the component puts in front of the command, and, for a deferral, its code (the script
# ends there with it). It decides nothing itself.
# >>>REPLAY:context-prefetch>>>
_bc_out="$(mktemp)"; _bc_rc=0
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/bundle-run-adapter.py" \
  "$_bc_out" "$NS" "$POD" "$PF_SLUG" "$PF_ISSUE" "${WORK_BRANCH:-}" "${PF_PR:-}" || _bc_rc=$?
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_bc_out"; rm -f "$_bc_out"
[ "$_bc_rc" -eq 0 ] || exit "$_bc_rc"
[ -z "${BC_DEFER:-}" ] || exit "$BC_DEFER"
if [ -n "${RUN_CMD:-}" ]; then
  RUN_CMD="${PF_CONTEXT_PRELUDE}${RUN_CMD}"
fi
# <<<REPLAY:context-prefetch<<<
