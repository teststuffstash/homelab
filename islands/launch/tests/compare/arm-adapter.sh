# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `base-arm-*` and `major-arm-guard-*`
# comparisons' throwaway copy of the replay harness. Its three clauses define what the old launcher's three
# define — `base-arm-guard`, `research-arm-guard`, `major-arm-guard` — and hand each ride's variables state to
# `arm.py` (arm-adapter.py), translating the answer back: the lines on stdout, `NO_ARM` as a shell
# assignment. Nothing here holds the text of a line or makes a choice a row of the page makes.
# >>>REPLAY:base-arm-guard>>>
_arm_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/arm-adapter.py" base "$_arm_out" "$BASE_REF" "$ISSUE_N"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_arm_out"; rm -f "$_arm_out"
# <<<REPLAY:base-arm-guard<<<
# >>>REPLAY:research-arm-guard>>>
_arm_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/arm-adapter.py" research "$_arm_out" "${RESEARCH_RECIPE:-}" "$BASE_REF" "$ISSUE_N"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_arm_out"; rm -f "$_arm_out"
# <<<REPLAY:research-arm-guard<<<
# >>>REPLAY:major-arm-guard>>>
_arm_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/arm-adapter.py" major "$_arm_out" "${ORG:-teststuffstash}/${PROJECT}" "${WORK_BRANCH:-}" "${NO_ARM:-}"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_arm_out"; rm -f "$_arm_out"
# <<<REPLAY:major-arm-guard<<<
