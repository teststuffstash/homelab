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
# job <name> <attempt> <status> <conclusion|null> <step=conclusion|null …> → one job object
job() {
  local name="$1" at="$2" st="$3" co="$4"; shift 4
  printf '%s\n' "$@" | jq -Rnc --arg n "$name" --argjson a "$at" --arg s "$st" --arg c "$co" \
    '{name:$n, run_attempt:$a, status:$s, conclusion:(if $c=="null" then null else $c end), html_url:"u",
      steps:[inputs | select(. != "") | split("=") | {name:.[0], conclusion:(if .[1]=="null" then null else .[1] end)}]}'
}
answer() { jq -sc '{jobs: .}'; }
# verdict <case> <want rc> <want text> <got rc> <output>
verdict() {
  n=$((n + 1))
  { [ "$4" = "$2" ] && grep -qF -- "$3" <<<"$5"; } || { echo "ci-wait-job-test: FAIL [$1] expected exit $2 with '$3', got $4: $5" >&2; fail=1; }
}
new() { w=$((${w:-0} + 1)); W="$T/w$w"; mkdir -p "$W"; export W; }
# waits <case> <rc> <text>: `wait` over the answers $W/1, $W/2, …; the row lands in $W.row
waits() {
  local rc=0 out
  out=$(PATH="$T/bin:$PATH" GITHUB_REPOSITORY=o/r GITHUB_RUN_ID=1 CI_WAIT_POLL_S=0 CI_WAIT_MAX_S="${MAX_S:-60}" \
    bash scripts/ci-wait-job.sh wait islands "$W.row" '(islands/' 2>&1) || rc=$?
  verdict "$1" "$2" "$3" "$rc" "$out"
}
# step <case> <rc> <text> <step name> [<command> …]: one collecting step over the row just saved,
# with the skip key `key` against the map $MAP (default: no file)
step() {
  local c="$1" want="$2" text="$3" name="$4" rc=0 out; shift 4
  out=$(CI_SKIP_MAP="${MAP:-$T/no-map}" bash scripts/ci-wait-job.sh step "$W.row" "$name" key "$@" 2>&1) || rc=$?
  verdict "$c" "$want" "$text" "$rc" "$out"
}
S='scan (islands/s)'; L='launch (islands/l)'; P='publish (islands/p)'
CI=$(job ci 1 in_progress null x=success)

# ── wait: until the job completes, then its verdict on what no suite step carries
new; { echo "$CI"; job islands 1 queued null; } | answer >"$W/1"
     { echo "$CI"; job islands 1 in_progress null setup=success "$S=null"; } | answer >"$W/2"
     { echo "$CI"; job islands 1 completed success setup=success "$S=success" "$L=skipped"; } | answer >"$W/3"
waits waits-then-green 0 succeeded
n=$((n + 1)); [ "$(cat "$W/count")" = 3 ] || { echo "ci-wait-job-test: FAIL [waits-then-green] expected 3 reads" >&2; fail=1; }
step green-suite 0 "success there" "$S" false
step skipped-suite 0 "skipped there" "$L" false
# a step the list does not hold, in a job that succeeded: nothing failed, so it passes (the API left the
# skipped steps out of a completed job's row once — run 53310989091); in a job that failed it stays an error
step absent-in-green-job 0 "the job succeeded" "nope (islands/n)" false
new; job islands 1 completed success | answer >"$W/1"
waits green-no-steps 0 succeeded
step green-no-steps-suite 0 "the job succeeded" "$S" false
new; job islands 1 completed failure setup=success "$S=failure" | answer >"$W/1"
waits red-unknown 0 "the steps below say where"
step unknown-step 1 "no step" "nope (islands/n)" true
# scan red + launch red → the wait passes, both steps are red, and neither runs its command
new; job islands 1 completed failure setup=success "$S=failure" "$L=failure" "$P=skipped" | answer >"$W/1"
waits two-red 0 "the steps below say where"
step two-red-scan 1 "'$S' failed" "$S" true
step two-red-launch 1 "'$L' failed" "$L" true
step two-red-publish 0 "skipped there" "$P"
# this job's map skips a suite that ran and failed there (the two maps disagreed) → still red
printf 'key=false\n' >"$T/map-skip"; printf 'key=true\nother-key=false\n' >"$T/map-run"
MAP="$T/map-skip"; step two-red-map-skips 1 "'$L' failed" "$L" true; unset MAP
# one red: the other stays green
new; job islands 1 completed failure setup=success "$S=success" "$L=failure" | answer >"$W/1"
waits one-red 0 "the steps below say where"
step one-red-scan 0 "success there" "$S" false
step one-red-launch 1 "'$L' failed" "$L" true
# a red setup skips every suite: the wait itself must be red, or `ci` would pass with nothing run
new; job islands 1 completed failure setup=failure "$S=skipped" | answer >"$W/1"; waits setup-red 1 "outside its suites, at: setup"
for c in cancelled skipped timed_out; do
  new; job islands 1 completed "$c" "$S=cancelled" | answer >"$W/1"; waits "job-$c" 1 "concluded $c"
done
# a dead runner as GitHub recorded it (homelab#3233: `failure`, 2 steps success, the rest null)
new; jq -c '.jobs[0].name = "islands"' agents/replay/worlds/homelab-dead-runs-3233-3237/gh/api-repos-teststuffstash-homelab-actions-runs-42604863565-jobs-per-page-100.json >"$W/1"
waits dead-runner 0 "the steps below say where"
dead=$(jq -r '[.steps[] | select(.conclusion == null) | .name][0]' "$W.row"); done_=$(jq -r '[.steps[] | select(.conclusion == "success") | .name][0]' "$W.row")
step dead-runs-here 0 "ran-it" "$dead" echo ran-it
step dead-runs-here-red 1 "running it here" "$dead" false
step dead-keeps-a-result 0 "success there" "$done_" false
step dead-publish 0 "does not run here" "$dead"
MAP="$T/map-skip"; step dead-map-skips 0 "skipped by the map" "$dead" false
step dead-publish-map-skips 0 "skipped by the map" "$dead"
MAP="$T/map-run"; step dead-map-runs 0 "ran-it" "$dead" echo ran-it; unset MAP
step dead-no-row 0 "ran-it" "$S" echo ran-it
# dead with the later steps marked skipped; and dead after a red suite: the red stays, the rest runs here
new; job islands 1 completed failure setup=null "$S=skipped" | answer >"$W/1"
waits dead-skipped 0 "the steps below say where"; step dead-skipped-suite 0 "ran-it" "$S" echo ran-it
new; job islands 1 completed failure setup=success "$S=failure" "$L=null" | answer >"$W/1"
waits red-then-dead 0 "the steps below say where"
step red-then-dead-scan 1 "'$S' failed" "$S" true; step red-then-dead-launch 0 "ran-it" "$L" echo ran-it
# the newest attempt decides, in either order of the list
new; { job islands 2 completed success "$S=success"; job islands 1 completed failure "$S=failure"; } | answer >"$W/1"
waits rerun-green 0 succeeded; step rerun-green-suite 0 "success there" "$S" false
new; { job islands 1 completed success "$S=success"; job islands 2 completed failure "$S=failure"; } | answer >"$W/1"
waits rerun-red 0 "the steps below say where"; step rerun-red-suite 1 "'$S' failed" "$S" true
# reads: one failure is survived; a job that never shows up, an API that stays down, no end in time
new; : >"$W/1"; job islands 1 completed success "$S=success" | answer >"$W/2"; waits one-bad-read 0 succeeded
new; echo "$CI" | answer >"$W/1";                                    waits no-such-job 1 "unreadable 10 times"
new; : >"$W/1";                                                      waits api-down 1 "unreadable 10 times"
new; job islands 1 in_progress null | answer >"$W/1"; MAX_S=0;       waits never-finishes 1 "not finished"; unset MAX_S
step no-row-file 1 "no saved job row" "$S" true

# ── pairing: every step of `islands` after its setup has its twin in `ci` and the reverse: same name,
#    same order, the skip key and the command as the fallback's (no command for the publish), last in
#    `ci`. The twin's `if:` has no map term: it reports whatever ran there.
pairing() {
  yq -o=json . "$1" | jq -r '
    def key: (.if // "") | [scan("steps\\.diff\\.outputs\\.([a-z-]+) != .false.")[0]];
    (.jobs.islands.steps) as $i | (.jobs.ci.steps) as $c
    | ($i | map(.id == "ready") | index(true)) as $r | ($c | map(.id == "islands") | index(true)) as $w
    | if $r == null or $w == null then "the ready step or the wait step is gone" else
        ($i[$r + 1:]) as $a | ($c[$w + 1:]) as $b
        | (if ($a | map(.name)) != ($b | map(.name)) then "the step names differ: \($a | map(.name)) vs \($b | map(.name))" else empty end),
          ($a[] | select(.name | contains("(islands/") | not) | "no (islands/ in the name: \(.name)"),
          (range([($a | length), ($b | length)] | min) as $k | $a[$k] as $x | $b[$k] as $y
            | (if ($x | key | length) != 1 then "no skip key: \($x.name)" else empty end),
              (if $y.if == "${{ !cancelled() && steps.islands.outcome == \u0027success\u0027 }}" then empty else "the twin does not always report: \($y.name)" end),
              (($x.run | rtrimstr("\n") | ltrimstr("devbox run -- ")) as $cmd
                | (if ($x.name | contains("publish")) then "" else " " + $cmd end) as $fb
                | if ($y.run | rtrimstr("\n") | endswith("ci-wait-job.sh step /tmp/islands-job.json \"\($x.name)\" \($x | key[0])\($fb)")) then empty else "the twin runs something else: \($y.name)" end))
      end'
}
Y=.github/workflows/ci.yaml
out=$(pairing "$Y"); n=$((n + 1)); [ -z "$out" ] || { echo "ci-wait-job-test: FAIL [pairing] $out" >&2; fail=1; }
# its teeth: each edit must be named
teeth() { cp "$Y" "$T/y.yaml"; yq -i "$2" "$T/y.yaml"; local o; o=$(pairing "$T/y.yaml"); n=$((n + 1)); grep -qF -- "$3" <<<"$o" || { echo "ci-wait-job-test: FAIL [pairing-$1] expected '$3', got: $o" >&2; fail=1; }; }
teeth twin-gone 'del(.jobs.ci.steps[] | select(.name == "Launch island suite*"))' "the step names differ"
teeth suite-gone 'del(.jobs.islands.steps[] | select(.name == "Retro island suite*"))' "the step names differ"
teeth new-suite '.jobs.islands.steps += [{"name": "New (islands/new/scripts/ci.sh)", "run": "x"}]' "the step names differ"
teeth key '(.jobs.ci.steps[] | select(.name == "Scan island suite*")).run |= sub("bash-islands-scan-scripts", "bash-islands-retro-scripts")' "runs something else: Scan"
teeth default-if '(.jobs.ci.steps[] | select(.name == "Retro island suite*")).if |= sub("!cancelled.. && ", "")' "does not always report: Retro"
teeth map-term '(.jobs.ci.steps[] | select(.name == "Scan specs site publish*")).if |= sub("success. ", "success\u0027 && steps.diff.outputs.x != \u0027false\u0027 ")' "does not always report: Scan specs"
teeth wrong-command '(.jobs.ci.steps[] | select(.name == "Launch island suite*")).run |= sub("islands/launch/scripts/ci.sh\n", "islands/scan/scripts/ci.sh\n")' "runs something else: Launch"

[ "$fail" -eq 0 ] || exit 1
echo "ci-wait-job-test: ok ($n assertions)"
