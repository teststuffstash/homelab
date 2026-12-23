# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `preflight-malformed-block` and
# `base-arm-authoring` comparisons' throwaway copy of the replay harness. Its two clauses define what
# the old launcher's two define — `ib_get`, `ib_refuse_malformed`, and the declared-base read — and
# hand the work to `base_read.py` / `arm.py` (body-adapter.py), translating the answer back: values on
# stdout, lines on stderr, exit codes, `BASE_REF` / `NO_ARM`. The parser is `$HERE/issue_body.py`, where
# the copy holds it. Nothing here holds the text of a line or makes a choice a row of the page makes.
# >>>REPLAY:preflight-body-parser>>>
ib_get() {   # <key> <ref> [legacy-variant — not handed on: the read knows its own]
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/body-adapter.py" get "$1" "$2" "$HERE/issue_body.py"
}
ib_refuse_malformed() {   # <key> <ref>
  _ib_rc=0
  "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/body-adapter.py" refuse "$2" || _ib_rc=$?
  exit "$_ib_rc"
}
# <<<REPLAY:preflight-body-parser<<<
# >>>REPLAY:base-declared-read>>>
_ib_ref="${ORG:-teststuffstash}/${PROJECT}#${ISSUE_N}"
_ib_body="$(gh issue view "$ISSUE_N" --repo "${ORG:-teststuffstash}/${PROJECT}" --json body \
  --jq '.body' 2>/dev/null || true)"
_ib_out="$(mktemp)"; _ib_rc=0
printf '%s' "$_ib_body" | "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/body-adapter.py" base "$_ib_out" "$_ib_ref" "$HERE/issue_body.py" "$ISSUE_N" "$BASE_REF" "$NO_ARM" || _ib_rc=$?
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_ib_out"; rm -f "$_ib_out"
[ "$_ib_rc" -eq 0 ] || exit "$_ib_rc"
# <<<REPLAY:base-declared-read<<<
