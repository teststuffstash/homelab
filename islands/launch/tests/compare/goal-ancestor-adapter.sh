# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `goal-ancestor` comparison's throwaway copy of the
# replay harness. Its `REPLAY:goal-ancestor` clause hands the bridge's variables to `goal-ancestor-adapter.py`,
# which makes the old launcher's parent calls, hands `walk` their answers and `goal_card` the subject's answer,
# and leaves the walk's subject and the Goal lines' quoted lines for `post.sh` to print as `GOAL_PARENT` and
# `GOAL_CARD`. A walk that defers or refuses ends the script with its code. Nothing here holds the text of a line.
# >>>REPLAY:goal-ancestor>>>
GAA_DIR="$(mktemp -d)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/goal-ancestor-adapter.py" \
  "${ORG}/${PROJECT}" "$ISSUE_N" "$REPLAY_ROOT/agents/issue_body.py" "$GAA_DIR"
GAA_RC=$?
if [ "$GAA_RC" -ne 0 ]; then exit "$GAA_RC"; fi
if [ -f "$GAA_DIR/subject" ]; then
  # shellcheck disable=SC2034  # read by the fixture's post.sh, spliced after this block
  GOAL_PARENT="$(cat "$GAA_DIR/subject")"
  GOAL_CARD="$(cat "$GAA_DIR/card"; printf x)"
  GOAL_CARD="${GOAL_CARD%x}"
fi
# <<<REPLAY:goal-ancestor<<<
