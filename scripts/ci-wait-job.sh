#!/usr/bin/env bash
# ci-wait-job — carry a sibling job's result into THIS job, one step per step (#5610). The end of
# ci.yaml's `ci` job uses it, so the required context `ci` covers the `islands` job and a red suite
# reads as `ci/<suite step>`, the name the scan's fleet hold compares across runs.
#
#   GH_TOKEN=… ci-wait-job.sh wait <job> <row-file> <carried>
#     Waits for <job> to complete and saves its newest row. Exit 1 only for what no `step` call can
#     report: the job unreadable or unfinished in time, a conclusion other than success/failure
#     (cancelled, skipped, timed_out), a failed step whose name does not contain <carried> (setup).
#   ci-wait-job.sh step <row-file> <step-name> <skip-key> [<command> …]
#     That step's result: success or skipped = 0, failure = 1, no such step = 1. Anything else, or a
#     skip in a job that died (`failure` with no failed step: a lost runner), means no verdict on the
#     diff: <command> runs here and decides; with no <command> it says so and exits 0. Only here
#     does this job's own skip map count: `<skip-key>=false` in it = nothing to run, 0.
#
# The newest attempt counts (filter=all): after "re-run failed jobs" a job that had passed keeps its
# earlier attempt's row. The reads use the workflow's own GITHUB_TOKEN (1000 an hour per repository),
# not the shared PAT. Seams for scripts/ci-wait-job-test.sh: CI_WAIT_POLL_S, CI_WAIT_MAX_S,
# CI_SKIP_MAP, `gh`.
set -euo pipefail
usage() { echo "usage: ci-wait-job.sh wait <job> <row-file> <carried> | step <row-file> <step-name> <skip-key> [<command> …]" >&2; exit 2; }

wait_job() {
  local job="$1" out="$2" carried="$3" bad=0 max_bad=10 last="" jobs row status conclusion url other
  local poll="${CI_WAIT_POLL_S:-60}" max="${CI_WAIT_MAX_S:-6000}"   # the `islands` timeout (90 min) + 10 min to get a runner
  : "${GITHUB_REPOSITORY:?}" "${GITHUB_RUN_ID:?}"
  while :; do
    row=""
    if jobs="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID/jobs?filter=all&per_page=100")"; then
      row="$(jq -c --arg j "$job" '[.jobs[] | select(.name == $j)] | max_by(.run_attempt) // empty
        | {status, conclusion, html_url, steps: [.steps[]? | {name, conclusion}]}' <<<"$jobs")" || row=""
    fi
    if [ -z "$row" ]; then
      bad=$((bad + 1))
      echo "ci-wait-job: no readable row for job '$job' ($bad/$max_bad)"
      [ "$bad" -lt "$max_bad" ] || { echo "::error::ci-wait-job: job '$job' unreadable $max_bad times in a row"; exit 1; }
    else
      bad=0
      status="$(jq -r .status <<<"$row")"; url="$(jq -r .html_url <<<"$row")"
      [ "$status" != completed ] || break
      [ "$status" = "$last" ] || echo "ci-wait-job: '$job' is $status after ${SECONDS}s — $url"
      last="$status"
    fi
    [ "$SECONDS" -lt "$max" ] || { echo "::error::ci-wait-job: '$job' not finished after ${max}s (last seen: ${last:-unread})"; exit 1; }
    sleep "$poll"
  done
  printf '%s\n' "$row" >"$out"
  conclusion="$(jq -r '.conclusion // "none"' <<<"$row")"
  case "$conclusion" in
    success) echo "ci-wait-job: '$job' succeeded — $url"; return 0 ;;
    failure) ;;
    *) echo "::error::ci-wait-job: '$job' concluded $conclusion — $url"; exit 1 ;;
  esac
  other="$(jq -r --arg c "$carried" '[.steps[] | select(.conclusion == "failure") | .name | select(contains($c) | not)] | join("; ")' <<<"$row")"
  [ -z "$other" ] || { echo "::error::ci-wait-job: '$job' failed outside its suites, at: $other — $url"; exit 1; }
  echo "ci-wait-job: '$job' concluded failure; the steps below say where — $url"
}

step_result() {
  local file="$1" name="$2" key="$3" c url died; shift 3
  [ -s "$file" ] || { echo "::error::ci-wait-job: no saved job row at $file"; exit 1; }
  url="$(jq -r .html_url "$file")"
  c="$(jq -r --arg n "$name" '[.steps[] | select(.name == $n)] | if length == 0 then "absent" else (.[0].conclusion // "none") end' "$file")"
  died="$(jq -r '.conclusion == "failure" and ([.steps[] | select(.conclusion == "failure")] | length) == 0' "$file")"
  # A job that succeeded failed no step, whatever its step list says: the jobs API can answer a completed job
  # with its skipped steps missing (run 53310989091: `islands` success, its four skipped suites absent from
  # the row, and every twin here went red on "no step"). The names are held equal by the pairing test.
  if [ "$c" = absent ] && [ "$(jq -r '.conclusion // "none"' "$file")" = success ]; then
    echo "'$name': not in the step list the API gave, and the job succeeded — $url"; return 0
  fi
  # a job that died in its setup may list no later step at all
  [ "$c" = absent ] && [ "$died" = true ] && c=none
  [ "$c" = skipped ] && [ "$died" = true ] && c=none
  case "$c" in
    success|skipped) echo "'$name': $c there — $url"; return 0 ;;
    failure) echo "::error::'$name' failed — read its log: $url"; exit 1 ;;
    absent) echo "::error::no step '$name' in that job — $url"; exit 1 ;;
  esac
  # no map file = a push or a dispatch: every suite runs
  if grep -qxF -- "$key=false" "${CI_SKIP_MAP:-/tmp/ci-skip-map}" 2>/dev/null; then
    echo "'$name' has no result there (the runner died); skipped by the map — $url"; return 0
  fi
  if [ "$#" -eq 0 ]; then
    echo "::warning::'$name' has no result there (the runner died) and does not run here — $url"; return 0
  fi
  echo "::warning::'$name' has no result there (the runner died) — running it here. $url"
  "$@"
}

case "${1:-}" in
  wait) [ "$#" -eq 4 ] || usage; shift; wait_job "$@" ;;
  step) [ "$#" -ge 4 ] || usage; shift; step_result "$@" ;;
  *) usage ;;
esac
