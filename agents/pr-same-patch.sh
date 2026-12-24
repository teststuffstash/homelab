#!/usr/bin/env bash
# pr-same-patch.sh — THE same-patch read of the review edge (2026-12-21, #4687): has the content
# commit already been reviewed under another sha? Sourced by both readers — the launcher's
# own-verdict gate (agents/reviewer-session.sh) and the reflex pick (agents/review-reflex.sh) — so
# the gate never skips a PR the pick keeps choosing (one pick per lane: a pick the gate skips every
# tick starves the lane), and the comparison, the candidate rule and the failure posture have one
# home (the reviewer-own-verdict and review-pick replay families pin it).
#
#   pr_same_patch_merge <owner/repo> <reviewer-login> <prs-json-array> [<jq-prefilter>]
#       stdout = the array, each PR whose patch matches gaining
#       .samePatchVerdict = {commit, content, state, submittedAt}: the newest own verdict, the
#       commit it was filed on, and the content commit whose patch equals it.
#
# WHY. Renovate (rebaseWhen: behind-base-branch) re-makes its non-merge commit on every run with the
# SAME patch. Keyed on commit time alone, the review edge re-read #4687 three times in 29 h. A
# rebase is not new content — the update-branch merge tolerance (homelab#1422) sibling.
#
# CANDIDATE: the newest own APPROVED/CHANGES_REQUESTED review ([bot] suffix tolerated; DISMISSED is
# an ended round, never a verdict) is OLDER than the newest non-merge commit and was filed on a
# different commit (review .commit.oid) — or on the SAME commit (GitHub moved it onto a later
# commit it was submitted before, #2182: reported with commit == content, no compare read, there
# being nothing to compare). <jq-prefilter> narrows further (the reflex passes its cheap
# pick selects so unarmed/draft PRs cost no read).
#
# THE COMPARISON: `git patch-id --stable` of the PR's WHOLE diff at each commit — GitHub's
# compare/<base>...<commit>, i.e. against that commit's own merge base. Never a per-commit id: on a
# rebased multi-commit branch the newest commit alone reads "same" while an earlier one changed, and
# a squash of an unchanged series reads "different"; the review reads the PR diff, so that is what
# is compared. patch-id ignores line numbers and blob ids, so a rebase onto a master that moved the
# hunk still matches; a changed context line does not (conservative: it reviews).
#
# BUDGET: per candidate, two REST diff reads (+ one pulls/<n> read when the array lacks
# .baseRefName). None without a candidate.
#
# FAILURE POSTURE: FAIL OPEN. Any failed read, an empty diff, an oversized diff GitHub refuses ⇒ no
# match ⇒ the PR is unchanged and reviews as before. Always exits 0.
pr_patch_id() {
  local slug="$1" base="$2" oid="$3" d
  d="$(gh api -H "Accept: application/vnd.github.diff" "repos/${slug}/compare/${base}...${oid}" 2>/dev/null)" || return 0
  [ -n "$d" ] || return 0
  # Always exit 0 (callers run under set -euo pipefail): a failed patch-id prints nothing = no match.
  printf '%s\n' "$d" | git patch-id --stable 2>/dev/null | awk 'NR == 1 { print $1 }' || true
  return 0
}

pr_same_patch_merge() {
  local slug="$1" me="$2" prs="$3" pre="${4:-.}" cands n base v c state at pv pc out
  cands="$(printf '%s' "$prs" | jq -r --arg me "$me" '
    def is_merge: (.messageHeadline // "") | (startswith("Merge branch ") or startswith("Merge remote-tracking branch ") or startswith("Merge pull request "));
    .[]? | '"$pre"'
    | select((.reviews | type) == "array" and (.commits | type) == "array")
    | ([ .commits[] | select(is_merge | not) | select((.committedDate // "") != "") ] | sort_by(.committedDate) | last) as $c
    | ([ .reviews[]
         | select(((.author.login // "") | sub("\\[bot\\]$"; "")) == $me)
         | select(.state == "APPROVED" or .state == "CHANGES_REQUESTED") ] | sort_by(.submittedAt) | last) as $v
    | select($c != null and $v != null)
    | select(($v.submittedAt // "") < $c.committedDate)
    | select(($v.commit.oid // "") != "" and ($c.oid // "") != "")
    | "\(.number) \(.baseRefName // "-") \($v.commit.oid) \($c.oid) \($v.state) \($v.submittedAt)"' 2>/dev/null)" || cands=""
  if [ -z "$cands" ]; then printf '%s' "$prs"; return 0; fi
  out="$prs"
  while read -r n base v c state at; do
    [ -n "$n" ] || continue
    # THE SAME-COMMIT CASE (#2182): GitHub shows the verdict on the content commit itself although it
    # was submitted before that commit was made (seen on #5167: an approval moved onto a later empty
    # commit). One commit, nothing to compare: the verdict is read as filed on the content commit.
    if [ "$v" = "$c" ]; then
      out="$(printf '%s' "$out" | jq -c --argjson n "$n" --arg v "$v" --arg s "$state" --arg a "$at" \
        'map(if .number == $n then .samePatchVerdict = {commit: $v, content: $v, state: $s, submittedAt: $a} else . end)' 2>/dev/null)" || out="$prs"
      continue
    fi
    if [ "$base" = "-" ]; then
      base="$(gh api "repos/${slug}/pulls/${n}" 2>/dev/null | jq -r '.base.ref // empty' 2>/dev/null)" || base=""
      [ -n "$base" ] || continue
    fi
    pv="$(pr_patch_id "$slug" "$base" "$v")"
    [ -n "$pv" ] || continue
    pc="$(pr_patch_id "$slug" "$base" "$c")"
    [ "$pv" = "$pc" ] || continue
    out="$(printf '%s' "$out" | jq -c --argjson n "$n" --arg v "$v" --arg c "$c" --arg s "$state" --arg a "$at" \
      'map(if .number == $n then .samePatchVerdict = {commit: $v, content: $c, state: $s, submittedAt: $a} else . end)' 2>/dev/null)" || out="$prs"
  done <<<"$cands"
  printf '%s' "$out"
  return 0
}
