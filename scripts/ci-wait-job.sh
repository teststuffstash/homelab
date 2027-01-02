#!/usr/bin/env bash
# ci-wait-job — wait for a sibling job of THIS workflow run and exit with its verdict (#5610). The
# last step of ci.yaml's `ci` job calls it, so the required context `ci` covers the `islands` job.
#
#   GH_TOKEN=… bash scripts/ci-wait-job.sh <job-name>
#     exit 0  the job succeeded
#     exit 1  it concluded anything else, or the wait ran out, or the jobs API stayed unreadable
#     exit 3  it concluded `failure` with NO failed step: the runner died, not a verdict on the diff
#
# A skipped or cancelled job is exit 1: only `success` passes. The newest attempt of the job counts
# (filter=all): after "re-run failed jobs" a job that had passed keeps its earlier attempt's row.
# The reads use the workflow's own GITHUB_TOKEN (1000 an hour per repository), not the shared PAT.
# Seams for scripts/ci-wait-job-test.sh: CI_WAIT_POLL_S, CI_WAIT_MAX_S, `gh` on PATH.
set -euo pipefail
JOB="${1:?usage: ci-wait-job.sh <job-name>}"
: "${GITHUB_REPOSITORY:?}" "${GITHUB_RUN_ID:?}"
POLL="${CI_WAIT_POLL_S:-30}"; MAX="${CI_WAIT_MAX_S:-7200}"; MAX_BAD=10

bad=0; last=""
while :; do
  row=""
  if jobs="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID/jobs?filter=all&per_page=100")"; then
    row="$(jq -r --arg j "$JOB" '[.jobs[] | select(.name == $j)] | max_by(.run_attempt) // empty
      | [.status, (.conclusion // "-"), ([.steps[]? | select(.conclusion == "failure") | .name] | join("; ")), .html_url]
      | join("\u001f")' <<<"$jobs")" || row=""
  fi
  if [ -z "$row" ]; then
    bad=$((bad + 1))
    echo "ci-wait-job: no readable row for job '$JOB' ($bad/$MAX_BAD)"
    [ "$bad" -lt "$MAX_BAD" ] || { echo "::error::ci-wait-job: job '$JOB' unreadable $MAX_BAD times in a row"; exit 1; }
  else
    bad=0
    IFS=$'\x1f' read -r status conclusion failed url <<<"$row"
    if [ "$status" = completed ]; then
      if [ "$conclusion" = success ]; then echo "ci-wait-job: '$JOB' succeeded — $url"; exit 0; fi
      if [ "$conclusion" = failure ] && [ -z "$failed" ]; then
        echo "::warning::ci-wait-job: '$JOB' died with no failed step — $url"; exit 3
      fi
      echo "::error::ci-wait-job: '$JOB' concluded $conclusion${failed:+ at: $failed} — read its log: $url"; exit 1
    fi
    [ "$status" = "$last" ] || echo "ci-wait-job: '$JOB' is $status after ${SECONDS}s — $url"
    last="$status"
  fi
  [ "$SECONDS" -lt "$MAX" ] || { echo "::error::ci-wait-job: '$JOB' not finished after ${MAX}s"; exit 1; }
  sleep "$POLL"
done
