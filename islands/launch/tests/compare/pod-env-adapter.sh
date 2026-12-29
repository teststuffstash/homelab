# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `gateway-env-pull` and `cred-inject-unconditional`
# comparisons' throwaway copy of the replay harness. Its two clauses hand the fixture's variables to
# `pod-env-adapter.py` (→ `src/launch/pod_env.py`, `pod_identity.py`) and read back shell assignments. The layout
# the fixtures' `post.sh` prints is the adapter's; every value is the component's. It decides nothing itself.
# >>>REPLAY:gateway-env-pull>>>
_pe_out="$(mktemp)"
if [ -n "${GW_SESSIONS:-}" ]; then
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-env-adapter.py" pull "$_pe_out" "$POD" "$NS" "$GW_SESSION_ID" "$GW_PULL_URL" "$GW_ENV_KEYS"
else
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-env-adapter.py" none "$_pe_out"
fi
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_pe_out"; rm -f "$_pe_out"
# <<<REPLAY:gateway-env-pull<<<
# >>>REPLAY:cred-inject>>>
_pe_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-env-adapter.py" cred "$_pe_out" "$HARNESS" "$NS"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_pe_out"; rm -f "$_pe_out"
# <<<REPLAY:cred-inject<<<
