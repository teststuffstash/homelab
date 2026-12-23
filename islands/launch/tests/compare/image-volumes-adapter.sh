# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `image-volumes` comparison's throwaway copy
# of the replay harness. Its `REPLAY:image-volumes` clause defines `resolve_image_volumes` (the name the
# fixtures' own parts call) and hands `IV_CLAIM_JSON` (set or not) to `image-volumes-adapter.py`, which reads it
# into the claim, asks the fixture's `iv_probe` about each reference `image_volume_outcomes` asks about, and
# writes `IV_CARD`, `IV_MOUNT` and `IV_VOLUME` as shell assignments. It decides nothing itself.
# >>>REPLAY:image-volumes>>>
resolve_image_volumes() {
  local _iv_out
  _iv_out="$(mktemp)"
  export -f iv_probe
  if [ -n "${IV_CLAIM_JSON+x}" ]; then
    "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/image-volumes-adapter.py" "$_iv_out" set "$IV_CLAIM_JSON"
  else
    "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/image-volumes-adapter.py" "$_iv_out" unset
  fi
  # shellcheck disable=SC1090  # the adapter's own mktemp output
  . "$_iv_out"; rm -f "$_iv_out"
}
# <<<REPLAY:image-volumes<<<
