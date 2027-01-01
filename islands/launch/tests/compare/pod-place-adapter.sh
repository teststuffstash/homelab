# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `ride-size`, `opencode-hostaliases` and `guest-kmsg`
# comparisons' throwaway copy of the replay harness. Each clause hands what the fixtures set to `pod-place-adapter.py`
# (→ `src/launch/pod_place.py`) and reads back shell assignments (or, for the kernel log reader, the function's text).
# The layout the fixtures' `post.sh` prints is the adapter's; every value is the component's. It decides nothing itself.
# >>>REPLAY:ride-size>>>
ride_size_envelope() {
  local _out _avx _set=0
  _out="$(mktemp)"
  _avx=0; case "${AFFINITY:-}" in *homelab.io/cpu-avx2*) _avx=1;; esac
  [ -n "${AGENT_LARGE_RIDE_NODES+x}" ] && _set=1
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-place-adapter.py" size "$_out" "${DOCKER:+1}" "${RIDE_SIZE:-}" "$_set" "${AGENT_LARGE_RIDE_NODES:-}" "$_avx" "${RIDE_MEMORY_AGENT:-}" "${RIDE_MEMORY_DIND:-}"
  # shellcheck disable=SC1090  # the adapter's own mktemp output
  . "$_out"; rm -f "$_out"
}
# <<<REPLAY:ride-size<<<
# >>>REPLAY:opencode-hostaliases>>>
_pp_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-place-adapter.py" hostaliases "$_pp_out" "${HARNESS:-}" "${EGRESS_ENFORCE:-}" "${EGRESS_PROFILE:-}"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_pp_out"; rm -f "$_pp_out"
# <<<REPLAY:opencode-hostaliases<<<
# >>>REPLAY:guest-kmsg>>>
_pp_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-place-adapter.py" kmsg "$_pp_out"
# shellcheck disable=SC1090  # the component's own function text
. "$_pp_out"; rm -f "$_pp_out"
# <<<REPLAY:guest-kmsg<<<
