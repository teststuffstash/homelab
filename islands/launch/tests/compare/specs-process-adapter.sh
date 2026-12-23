# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `specs-process` comparison's throwaway copy of
# the replay harness. Its `REPLAY:specs-process-volume` clause hands the claim, the issue body and the launcher
# variables the fixture set to `specs-process-adapter.py`, which derives the state through `specs_process.py` and
# writes `SPECS_PROCESS`; its `REPLAY:render_env_card` clause prints the card's spec-process line for that state.
# The `preflight-body-parser` and `image-volumes` clauses hold nothing the island's side calls: they are here, not
# empty, so that run.sh composes the fixture. It decides nothing itself.
# >>>REPLAY:preflight-body-parser>>>
: # the body is read by base_read.py, inside the specs-process clause
# <<<REPLAY:preflight-body-parser<<<
# >>>REPLAY:image-volumes>>>
: # the fixture's pre.sh stubs iv_digest_of and iv_probe and empties the IV_* variables
# <<<REPLAY:image-volumes<<<
# >>>REPLAY:specs-process-volume>>>
SPECS_PROCESS=""
_sp_out="$(mktemp)"; _sp_rc=0
export -f iv_digest_of
# shellcheck disable=SC2154  # _ib_ref is set by the fixture's pre.sh
printf '%s' "${_ib_body-}" | "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/specs-process-adapter.py" \
  volume "$_sp_out" "$_ib_ref" "$HERE/issue_body.py" "$ORG" "$PROJECT" "$BASE_REF" "$HERE/footprint.sh" \
  "${SPECS_CLAIM_JSON-}" "${EXTRA_SPECS_CLAIM_JSON-}" || _sp_rc=$?
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_sp_out"; rm -f "$_sp_out"
[ "$_sp_rc" -eq 0 ] || exit "$_sp_rc"
# <<<REPLAY:specs-process-volume<<<
# >>>REPLAY:render_env_card>>>
render_env_card() {
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/specs-process-adapter.py" card "$SPECS_PROCESS"
}
# <<<REPLAY:render_env_card<<<
