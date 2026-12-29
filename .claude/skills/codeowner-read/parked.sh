#!/usr/bin/env bash
# codeowner-read: list the machine PRs parked for the codeowner read, each with its read family.
# Parked = open, not draft, bot-authored, reviewDecision REVIEW_REQUIRED, the code reviewer's
# latest review APPROVED, every check green, and at least one file under agents/.
# Family = the first family file beside this script (every *.md but SKILL.md) whose `Paths:`
# regex matches EVERY non-replay agents/ path of the PR; no such file → family `none`.
# Output, one PR per line, tab-separated: number, head sha (8), family, the agents/ paths.
# Exit 0 with no lines = nothing parked (the list call itself succeeded); any gh failure exits 1.
set -euo pipefail
REPO="${1:-teststuffstash/homelab}"
HERE="$(cd "$(dirname "$0")" && pwd)"

family_of() { # stdin: paths, one per line
  local paths f re
  paths="$(grep -v '^agents/replay/' || true)"
  [ -n "$paths" ] || { echo none; return; }
  for f in "$HERE"/*.md; do
    [ "$(basename "$f")" = SKILL.md ] && continue
    re="$(sed -n 's/^Paths: *//p' "$f" | head -1)"
    [ -n "$re" ] || continue
    if ! grep -qvE "$re" <<<"$paths"; then basename "$f" .md; return; fi
  done
  echo none
}

nums="$(gh pr list --repo "$REPO" --state open --limit 200 \
  --json number,isDraft,reviewDecision,author \
  --jq '.[] | select(.isDraft|not) | select(.reviewDecision=="REVIEW_REQUIRED") | select(.author.is_bot) | .number')"
for n in $nums; do
  j="$(gh pr view "$n" --repo "$REPO" --json headRefOid,files,reviews,statusCheckRollup)"
  jq -e '
    ([.files[].path | select(startswith("agents/"))] | length > 0)
    and ([.reviews[] | select(.author.login=="homelab-reviewer")] | last | .state=="APPROVED")
    and (.statusCheckRollup | length > 0)
    and ([.statusCheckRollup[] | (.conclusion // .state)
          | select(. != "SUCCESS" and . != "SKIPPED" and . != "NEUTRAL")] | length == 0)
  ' >/dev/null <<<"$j" || continue
  paths="$(jq -r '.files[].path | select(startswith("agents/"))' <<<"$j")"
  fam="$(family_of <<<"$paths")"
  printf '%s\t%s\t%s\t%s\n' "$n" "$(jq -r '.headRefOid[0:8]' <<<"$j")" "$fam" \
    "$(grep -v '^agents/replay/' <<<"$paths" | paste -sd' ' -)"
done
