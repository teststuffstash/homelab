#!/usr/bin/env bash
# iac-sentinel-test — drives the REAL scripts/iac-sentinel.sh tick (the open-PR loop) through PATH
# stubs for its external commands: `gh` serves a scripted world (PR list, the head's combined
# status, a tiny tarball), `curl` records every status POST and answers with a scripted HTTP code,
# `gitleaks` exits clean (0) or leak (9). Run by `devbox run sentinel-smoke`.
# Pins the post-on-change rule (GitHub keeps ≤1000 statuses per sha+context; a re-post of an
# unchanged verdict every tick filled sleep-iac#80's head): no prior status → POST; the status this
# sentinel posted last tick, unchanged → no POST; a changed verdict → POST; an unreadable status →
# POST (fail toward judging); a head at the cap → logged as such, not a POST failure, run exits 0;
# and exactly ONE status read per head per tick.
# Verdict reuse: a success/failure posted under the CURRENT verdict key ("[key:…]" in the
# description) is reused without fetching the tree; an older key, an `error`, an unreadable status
# and a worker-authored head are all re-evaluated.
# Also pins the kyverno fail-closed branches (homelab#3704) through a stub kyverno over a one-doc
# tree: an all-zero summary from the enforce pass (the CLI loaded no policy) and a summary-less
# error from the audit pass (policy/iac-audit) are each a PROBE failure — `error` status +
# iac_sentinel_probe_failed — never "0 violations"; audit-pass fails are warnings, never red.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/src"
SHA=0123456789abcdef0123456789abcdef01234567

cat >"$T/bin/gh" <<'STUB'
#!/usr/bin/env bash
jqx=""; args=()
while [ $# -gt 0 ]; do case "$1" in --jq) jqx="$2"; shift 2 ;; *) args+=("$1"); shift ;; esac; done
printf '%s\n' "${args[*]}" >>"$WORLD/gh.log"
f=""
case "${args[0]:-} ${args[1]:-}" in
  "pr list") f="$WORLD/pr-list.json" ;;
  "api "*) p="${args[1]%%\?*}"
    case "$p" in
      */tarball/*) cat "$WORLD/tree.tgz"; exit 0 ;;
      */commits/*/status) f="$WORLD/status.json" ;;
      */commits/*) f="$WORLD/commit.json" ;;
    esac ;;
esac
[ -n "$f" ] && [ -f "$f" ] || exit 1      # absent world file = the probe fails (gh's non-zero exit)
if [ -n "$jqx" ]; then jq -r "$jqx" "$f"; else cat "$f"; fi
STUB
cat >"$T/bin/curl" <<'STUB'
#!/usr/bin/env bash
out=""; data=""; url=""
while [ $# -gt 0 ]; do case "$1" in
  -o) out="$2"; shift 2 ;; -w|-H|--max-time) shift 2 ;; -d|--data-binary) data="$2"; shift 2 ;;
  -*) shift ;; *) url="$1"; shift ;; esac; done
printf '%s %s\n' "$url" "$data" >>"$WORLD/curl.log"
[ -n "$out" ] && printf '%s' "${POST_BODY:-{\}}" >"$out"
printf '%s' "${POST_CODE:-201}"
STUB
# gitleaks: with GL_LOG set, it also records how many trees sit beside the one it scans (the
# FU-328 drop-each-tree pin: the scratch is a size-limited tmpfs, so one tree at a time).
cat >"$T/bin/gitleaks" <<'STUB'
#!/usr/bin/env bash
if [ -n "${GL_LOG:-}" ] && [ "${1:-}" = detect ]; then  # not the verdict key's `gitleaks version`
  src=""; while [ $# -gt 0 ]; do case "$1" in --source) src="$2"; shift 2 ;; *) shift ;; esac; done
  find "$(dirname "$src")" -mindepth 1 -maxdepth 1 -type d | wc -l >>"$GL_LOG"
fi
exit "${GITLEAKS_RC:-0}"
STUB
# kyverno: the plain worlds' tree has no k8s docs, so it must not run unless the world opts in
# (KYV=1) — then it prints the scripted output for the pass its policy-dir argument names.
cat >"$T/bin/kyverno" <<'STUB'
#!/usr/bin/env bash
[ "${KYV:-0}" = 1 ] || { echo "stub: kyverno must not run (the test tree has no k8s docs)" >&2; exit 64; }
case "${2:-}" in
  *iac-audit*) printf '%b\n' "${KYV_AUDIT_OUT:-pass: 1, fail: 0, warn: 0, error: 0, skip: 0}"; exit "${KYV_AUDIT_RC:-0}" ;;
  *)           printf '%b\n' "${KYV_MAIN_OUT:-pass: 1, fail: 0, warn: 0, error: 0, skip: 0}"; exit "${KYV_MAIN_RC:-0}" ;;
esac
STUB
chmod +x "$T/bin/"*
echo hello >"$T/src/README"
tar -C "$T" -czf "$T/tree.tgz" src
# the kyverno worlds' tree: one k8s doc, so the collect step hands kyverno a non-empty file
mkdir -p "$T/k8s/src"
printf 'apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: c\n  namespace: x\n' >"$T/k8s/src/cm.yaml"
tar -C "$T/k8s" -czf "$T/tree-k8s.tgz" src

bad=0
# run <case> — one tick over a one-PR world; leaves $WORLD/{curl.log,gh.log,out}
run() {
  export WORLD="$T/w-$1"; mkdir -p "$WORLD"; : >"$WORLD/curl.log"; : >"$WORLD/gh.log"
  cp "${TREE:-$T/tree.tgz}" "$WORLD/tree.tgz"
  if [ -n "${PR_LIST:-}" ]; then printf '%s\n' "$PR_LIST" >"$WORLD/pr-list.json"
  else printf '[{"number":7,"headRefOid":"%s","author":{"login":"%s"}}]\n' "$SHA" "${AUTHOR:-someone}" >"$WORLD/pr-list.json"; fi
  echo '{"commit":{"committer":{"date":"2026-01-01T00:00:00Z"}}}' >"$WORLD/commit.json"
  [ -n "${STATUS_JSON:-}" ] && printf '%s\n' "$STATUS_JSON" >"$WORLD/status.json"
  PATH="$T/bin:$PATH" ORG=testorg SENTINEL_REPOS=testrepo SENTINEL_STATUS_TOKEN=dummy \
    SENTINEL_WAKE=cron PUSHGATEWAY="" bash "$HERE/iac-sentinel.sh" >"$WORLD/out" 2>&1
  RC=$?
}
posts() { grep -c '/statuses/' "$WORLD/curl.log"; }
check() {  # <name> <condition-cmd...>
  local name="$1"; shift
  if "$@"; then echo "ok   $name"; else echo "FAIL $name"; sed 's/^/    /' "$WORLD/out"; bad=$((bad + 1)); fi
}
# the status a world serves: GitHub's combined-status shape, built from a recorded POST body
status_from_post() {  # <curl.log line's JSON body>
  jq -c '{state: .state, statuses: [{context: .context, state: .state, description: .description}]}' <<<"$1"
}
# the same status, judged under an OLDER verdict key (the rules or engines changed since)
stale_key() { jq -c '.statuses[0].description |= sub("\\[key:[0-9a-f]+\\]$"; "[key:000000000000]")' <<<"$1"; }
fetched() { grep -q '/tarball/' "$WORLD/gh.log"; }
not_fetched() { ! fetched; }

# 1. no prior status → POST (and the same single read still feeds the cron-serviced accounting)
STATUS_JSON='{"state":"pending","statuses":[{"context":"other-ctx","state":"success","description":"x"}]}' run first
check "no prior iac-sentinel status → one POST" [ "$(posts)" = 1 ]
check "no prior status → state success (clean tree)" grep -q '"state":"success"' "$WORLD/curl.log"
check "a final verdict carries the verdict key" grep -q '\[key:[0-9a-f]\{12\}\]' "$WORLD/curl.log"
check "no prior status on an old head → CRON-SERVICED still logged" grep -q 'CRON-SERVICED' "$WORLD/out"
check "exactly one status read for the head" [ "$(grep -c '/commits/.*/status' "$WORLD/gh.log")" = 1 ]
PREV_POST="$(sed -n 's|^[^ ]*/statuses/[^ ]* ||p' "$WORLD/curl.log")"

# 2. the verdict the sentinel itself posted last tick, same key → reused: NO fetch, NO POST
STATUS_JSON="$(status_from_post "$PREV_POST")" run unchanged
check "same-key verdict → no POST" [ "$(posts)" = 0 ]
check "same-key verdict → the tree is not fetched" not_fetched
check "same-key verdict → said in the log" grep -q 'already judged (success) under key' "$WORLD/out"

# 2b. same verdict under an OLDER key, same tree → re-evaluated; unchanged apart from the key → POST
STATUS_JSON="$(stale_key "$(status_from_post "$PREV_POST")")" run stale-key
check "older-key verdict → the tree is fetched" fetched
check "older-key verdict → one POST (the key moved)" [ "$(posts)" = 1 ]
check "exactly one status read for the head" [ "$(grep -c '/commits/.*/status' "$WORLD/gh.log")" = 1 ]

# 3. a prior verdict under an older key, the rules now find a leak → the verdict changes → POST failure
STATUS_JSON="$(stale_key "$(status_from_post "$PREV_POST")")" GITLEAKS_RC=9 run changed
check "changed verdict → one POST" [ "$(posts)" = 1 ]
check "changed verdict → state failure" grep -q '"state":"failure"' "$WORLD/curl.log"
LEAK_POST="$(sed -n 's|^[^ ]*/statuses/[^ ]* ||p' "$WORLD/curl.log")"

# 4. same state, different description (a stale wording) → POST
STATUS_JSON="$(jq -c '.statuses[0].description = "older wording"' <<<"$(status_from_post "$PREV_POST")")" run desc
check "same state, changed description → one POST" [ "$(posts)" = 1 ]

# 5. the status read fails → POST anyway (an unreadable head is judged, never skipped)
STATUS_JSON="" run probe-fail
check "status read failed → one POST" [ "$(posts)" = 1 ]

# 6. a head at GitHub's cap: the changed verdict is refused with 422 → logged as the cap, not a failure
STATUS_JSON="$(stale_key "$(status_from_post "$PREV_POST")")" GITLEAKS_RC=9 POST_CODE=422 \
  POST_BODY='{"message":"Validation Failed","errors":[{"resource":"Status","code":"custom","message":"This SHA and context has reached the maximum number of statuses."}]}' run capped
check "capped head → POST attempted once" [ "$(posts)" = 1 ]
check "capped head → STATUS CAP REACHED logged" grep -q 'STATUS CAP REACHED' "$WORLD/out"
check "capped head → not a STATUS POST FAILED" bash -c '! grep -q "STATUS POST FAILED" "$1"' _ "$WORLD/out"
check "capped head → the run exits 0" [ "$RC" = 0 ]

# 7. a plain server error still reads as a POST failure (the cap branch is not a catch-all)
STATUS_JSON="$(stale_key "$(status_from_post "$LEAK_POST")")" POST_CODE=500 run server-error
check "server error → STATUS POST FAILED (HTTP 500)" grep -q 'STATUS POST FAILED (success, HTTP 500)' "$WORLD/out"

# 8. kyverno control: both passes summarize normally → success (the stub and tree are live)
KYV=1 TREE="$T/tree-k8s.tgz" STATUS_JSON="" run kyv-clean
check "kyverno clean → state success" grep -q '"state":"success"' "$WORLD/curl.log"
check "kyverno clean → no probe failure logged" bash -c '! grep -q "TOOL ERROR" "$1"' _ "$WORLD/out"

# 9. the enforce pass evaluates NOTHING (all-zero summary, exit 0 — the CLI skipped an unparseable
#    policy dir) → a probe failure, never "0 violations"
KYV=1 TREE="$T/tree-k8s.tgz" STATUS_JSON="" KYV_MAIN_OUT='pass: 0, fail: 0, warn: 0, error: 0, skip: 0' run kyv-vacuous
check "all-zero enforce summary → state error" grep -q '"state":"error"' "$WORLD/curl.log"
check "all-zero enforce summary → TOOL ERROR logged" grep -q 'kyverno TOOL ERROR' "$WORLD/out"
check "all-zero enforce summary → never success" bash -c '! grep -q "\"state\":\"success\"" "$1"' _ "$WORLD/curl.log"

# 10. the audit pass errors (non-zero, no summary) → a probe failure, not "no warnings"
KYV=1 TREE="$T/tree-k8s.tgz" STATUS_JSON="" KYV_AUDIT_OUT='Error: failed to load policy/iac-audit' KYV_AUDIT_RC=1 run kyv-audit-err
check "audit-pass tool error → state error" grep -q '"state":"error"' "$WORLD/curl.log"
check "audit-pass tool error → logged as such" grep -q 'kyverno TOOL ERROR in the audit pass' "$WORLD/out"

# 11. the audit pass evaluates nothing (all-zero, exit 0) → a probe failure too
KYV=1 TREE="$T/tree-k8s.tgz" STATUS_JSON="" KYV_AUDIT_OUT='pass: 0, fail: 0, warn: 0, error: 0, skip: 0' run kyv-audit-vacuous
check "all-zero audit summary → state error" grep -q '"state":"error"' "$WORLD/curl.log"

# 12. audit-pass fails are WARNINGS: logged, status stays success
KYV=1 TREE="$T/tree-k8s.tgz" STATUS_JSON="" KYV_AUDIT_OUT='pass: 0, fail: 2, warn: 0, error: 0, skip: 0' KYV_AUDIT_RC=1 run kyv-audit-warn
check "audit fails → state success" grep -q '"state":"success"' "$WORLD/curl.log"
check "audit fails → AUDIT warnings logged" grep -q 'kyverno AUDIT warnings: 2' "$WORLD/out"

# 13. a same-key verdict on a WORKER-authored head is re-evaluated (the path rule reads the PR and
#     the default branch, which move under a fixed sha)
AUTHOR=app/homelab-agents-1234 STATUS_JSON="$(status_from_post "$PREV_POST")" run worker
check "worker head, same key → the tree is fetched" fetched
check "worker head, unchanged verdict → no POST (the post-on-change guard)" [ "$(posts)" = 0 ]
check "worker head, unchanged verdict → said in the log" grep -q 'status unchanged (success)' "$WORLD/out"

# 14. an `error` status is never reused, whatever its description says
STATUS_JSON="$(jq -c '.statuses[0].state = "error" | .state = "error"' <<<"$(status_from_post "$PREV_POST")")" run prior-error
check "prior error → the tree is fetched" fetched
check "prior error → one POST (success)" [ "$(posts)" = 1 ]

# 15. a same-key FAILURE is reused too (it stays red without a recompute)
STATUS_JSON="$(status_from_post "$LEAK_POST")" GITLEAKS_RC=0 run reuse-failure
check "same-key failure → no POST" [ "$(posts)" = 0 ]
check "same-key failure → the tree is not fetched" not_fetched

# 16. FU-328: each tree is DROPPED once judged — two open heads, and at the second head's scan the
#     work dir holds one tree (its own), not two. Expected per scan: 1 (only the head under
#     evaluation exists); a sentinel that keeps trees to EXIT logs 1 then 2.
SHA2=89abcdef0123456789abcdef0123456789abcdef
PR_LIST="$(printf '[{"number":7,"headRefOid":"%s","author":{"login":"a"}},{"number":8,"headRefOid":"%s","author":{"login":"b"}}]' "$SHA" "$SHA2")" \
  GL_LOG="$T/gl-trees.log" STATUS_JSON="" run two-heads
check "two heads → both scanned" [ "$(grep -c . "$T/gl-trees.log")" = 2 ]
check "two heads → one tree on disk at each scan (each dropped after its verdict)" \
  [ "$(sort -u "$T/gl-trees.log" | tr -d ' ')" = 1 ]

[ "$bad" -eq 0 ] || { echo "iac-sentinel-test: $bad check(s) failed"; exit 1; }
echo "iac-sentinel-test: OK"
