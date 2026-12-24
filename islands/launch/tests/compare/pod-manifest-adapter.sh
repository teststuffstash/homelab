# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `argv-payload` comparison's throwaway copy of the
# replay harness. Its one clause hands the fixture's pod name, its command and the ceiling `ag_limit` answers to
# `pod-manifest-adapter.py` (→ `src/launch/pod_manifest.py`), and ends the launch with the exit code it answers.
# It decides nothing itself.
# >>>REPLAY:argv-payload-ceiling>>>
_pm_rc=0
printf '%s' "$WRAPPED" | "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-manifest-adapter.py" "$POD" "$(ag_limit)" || _pm_rc=$?
[ "$_pm_rc" -eq 0 ] || exit "$_pm_rc"
# <<<REPLAY:argv-payload-ceiling<<<
