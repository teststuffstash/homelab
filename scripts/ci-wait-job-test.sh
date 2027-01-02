#!/usr/bin/env bash
# ci-wait-job-test — scripts/ci-wait-job.sh against canned jobs-API answers (a `gh` stub that serves
# one file per call, the last one repeating). Runs inside `diff-ci -- --coverage-only`.
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
n=0; fail=0
mkdir -p "$T/bin"
cat >"$T/bin/gh" <<'STUB'
#!/usr/bin/env bash
c=$(( $(cat "$W/count" 2>/dev/null || echo 0) + 1 )); echo "$c" >"$W/count"
f="$W/$c"; [ -e "$f" ] || f=$(ls "$W"/[0-9]* | sort -V | tail -1)
[ -s "$f" ] || exit 1   # an empty answer file = the API call failed
cat "$f"
STUB
chmod +x "$T/bin/gh"
# job <name> <attempt> <status> <conclusion|null> <step conclusion…> → one job object
job() {
  local name="$1" at="$2" st="$3" co="$4"; shift 4
  printf '%s\n' "$@" | jq -Rnc --arg n "$name" --argjson a "$at" --arg s "$st" --arg c "$co" \
    '{name:$n, run_attempt:$a, status:$s, conclusion:(if $c=="null" then null else $c end), html_url:"u",
      steps:[inputs | select(. != "") | {name:("step " + .), conclusion:(if .=="null" then null else . end)}]}'
}
answer() { jq -sc '{jobs: .}'; }
# expect <case> <rc> <text in the output>: the world is $W/1, $W/2, …
new() { W="$T/w$((n + 1))"; mkdir -p "$W"; export W; }
expect() {
  local rc=0 out
  out=$(PATH="$T/bin:$PATH" GITHUB_REPOSITORY=o/r GITHUB_RUN_ID=1 CI_WAIT_POLL_S=0 CI_WAIT_MAX_S="${MAX_S:-60}" \
    bash scripts/ci-wait-job.sh islands 2>&1) || rc=$?
  n=$((n + 1))
  { [ "$rc" = "$2" ] && grep -qF -- "$3" <<<"$out"; } || { echo "ci-wait-job-test: FAIL [$1] expected exit $2 with '$3', got $rc: $out" >&2; fail=1; }
}
CI=$(job ci 1 in_progress null success)

new; { echo "$CI"; job islands 1 queued null; } | answer >"$W/1"
     { echo "$CI"; job islands 1 in_progress null success null; } | answer >"$W/2"
     { echo "$CI"; job islands 1 completed success success skipped; } | answer >"$W/3"
expect waits-then-green 0 succeeded
n=$((n + 1)); [ "$(cat "$W/count")" = 3 ] || { echo "ci-wait-job-test: FAIL [waits-then-green] expected 3 reads" >&2; fail=1; }
new; job islands 1 completed success skipped skipped | answer >"$W/1";     expect every-suite-skipped 0 succeeded
new; job islands 1 completed failure success failure skipped | answer >"$W/1"; expect red-suite 1 "at: step failure"
new; job islands 1 completed cancelled success cancelled | answer >"$W/1"; expect cancelled 1 "concluded cancelled"
new; job islands 1 completed skipped | answer >"$W/1";                     expect skipped-job 1 "concluded skipped"
new; job islands 1 completed timed_out cancelled | answer >"$W/1";         expect timed-out 1 "concluded timed_out"
# a dead runner as GitHub recorded it (homelab#3233: `failure`, 2 steps success, the rest null)
new; jq -c '.jobs[0].name = "islands"' agents/replay/worlds/homelab-dead-runs-3233-3237/gh/api-repos-teststuffstash-homelab-actions-runs-42604863565-jobs-per-page-100.json >"$W/1"
expect dead-runner 3 "no failed step"
# the newest attempt decides, in either order of the list
new; { job islands 2 completed success success; job islands 1 completed failure failure; } | answer >"$W/1"; expect rerun-green 0 succeeded
new; { job islands 1 completed success success; job islands 2 completed failure failure; } | answer >"$W/1"; expect rerun-red 1 "concluded failure"
# reads: one failure is survived, a job that never shows up and an API that stays down are red
new; : >"$W/1"; job islands 1 completed success success | answer >"$W/2"; expect one-bad-read 0 succeeded
new; echo "$CI" | answer >"$W/1";                                          expect no-such-job 1 "unreadable 10 times"
new; : >"$W/1";                                                            expect api-down 1 "unreadable 10 times"
new; job islands 1 in_progress null | answer >"$W/1"; MAX_S=0 expect never-finishes 1 "not finished"

[ "$fail" -eq 0 ] || exit 1
echo "ci-wait-job-test: ok ($n assertions)"
