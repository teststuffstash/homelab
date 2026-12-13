#!/usr/bin/env bash
# automerge-stamp — the mechanical lane's approval, IN-CLUSTER (merge-path.md §The automerge stamp,
# FSM MP-T15, ADR-170). One pass over one repo's open PRs: every PR in the mechanical `automerge`
# lane that this script can PROVE came from a trusted producer gets ONE homelab-reviewer APPROVED,
# pinned to the head it judged. CI is the gate; this is the distinct-identity approval the
# required-approval ruleset asks for and a producer cannot give itself.
#
# Why here and not in GitHub Actions: an Actions stamp needs the reviewer App key in Actions, where
# a branch's own workflow can read it, and it trusted the LABELS, which any agent token can add.
# This script runs from a fresh clone of homelab master (no PR can edit the code that judges it),
# holds the reviewer token from ESO (agents/coordinator/reviewer-git.yaml), and trusts the PR's
# AUTHOR and CONTENT, never its labels: the labels only select the lane.
#
#   usage: automerge-stamp.sh <org/repo>       (GH_TOKEN = the homelab-reviewer installation token)
#
# THE PREDICATE (all of):
#   - open, not a draft, labelled `automerge` AND `dependencies` (the producer's lane choice);
#   - never `major` (the migration lens runs under this same identity: a stamp at head reads to the
#     lens as "already reviewed" and deadlocks the PR — homelab#2037) and never `agent/error`;
#   - no homelab-reviewer APPROVED whose commit_id is the current head (once per head; a new push
#     dismisses the old approval, so the next head is stamped again);
#   - and ONE trust arm:
#       bump     author is the Renovate App or the deploy App (their PRs are version moves);
#       restore  author is the agents App AND the head ref is `revert-<kind>-<sha8>` for a kind the
#                revert chain opens AND every changed file is in that kind's file set AND the PR's
#                files are exactly <sha8>'s AND every changed file at the head IS its <sha8>^ blob, with
#                <sha8> merged on the default branch and the default branch still at <sha8>'s blob
#                (a revert restores reviewed history, it never invents — the same proof
#                scripts/iac-sentinel.sh and scripts/governance-lint.sh apply to their revert arms,
#                here over EVERY file, since the stamp gates the whole PR);
#       lease    author is the sentinel App AND the head ref is `revert-chart-lease-<sha8>` (the
#                management box's upgrade-lease revert, ADR-150; that key lives on the box and in
#                Infisical, never in Actions).
#   Anything else wearing the two labels is logged NOT STAMPED (an agent can add labels).
#
# Fail-closed everywhere: a read that fails means no stamp this pass (level-triggered — the edge or
# the */15 cron re-runs it). A failed list exits 1 so the Argo run shows red.
set -euo pipefail

SLUG="${1:?usage: automerge-stamp.sh <org/repo>}"
REPO="${SLUG#*/}"
log() { printf 'automerge-stamp[%s]: %s\n' "$REPO" "$*"; }   # no clock: Argo stamps pod logs, and the replay diffs this

# THE TRUST ANCHORS — constants on purpose: an env override would be a second, unreviewed way to
# widen who gets stamped. Logins as `gh pr list --json author` prints them (the live values,
# read 2026-12-04 from the PRs these Apps opened; slugs in docs/github-apps.yaml).
BUMP_AUTHORS='["app/homelab-renovate-1234","app/homelab-deploy-1234"]'
RESTORE_AUTHOR='app/homelab-agents-1234'
LEASE_AUTHOR='app/homelab-sentinel'
REVIEWER_REST_LOGIN='homelab-reviewer[bot]'

if ! prs="$(gh pr list --repo "$SLUG" --state open --limit 100 \
      --json number,isDraft,labels,author,headRefName,headRefOid)"; then
  log "FATAL: gh pr list failed — nothing stamped this pass"
  exit 1
fi

# >>>REPLAY:stamp-pick>>>
# One line per mechanical-lane candidate: "<number> <head-sha> <arm> <author> <head-ref>".
# arm = bump | restore | lease | refuse. The labels select; the author + ref decide.
cands="$(printf '%s' "$prs" | jq -r --argjson bump "$BUMP_AUTHORS" \
    --arg restore "$RESTORE_AUTHOR" --arg lease "$LEASE_AUTHOR" '
  .[]
  | select(.isDraft | not)
  | ([ .labels[]?.name ]) as $l
  | select(($l | index("automerge")) != null and ($l | index("dependencies")) != null)
  | select(($l | index("major")) == null)
  | select(($l | index("agent/error")) == null)
  | ((.author.login // "") ) as $a
  | ((.headRefName // "")) as $h
  | (if ($bump | index($a)) != null then "bump"
     elif $a == $restore and ($h | test("^revert-(wf|lock|img|prov|chart|coord)-[0-9a-f]{8}$")) then "restore"
     elif $a == $lease and ($h | test("^revert-chart-lease-[0-9a-f]{8}$")) then "lease"
     else "refuse" end) as $arm
  | "\(.number) \(.headRefOid // "-") \($arm) \(if $a == "" then "-" else $a end) \(if $h == "" then "-" else $h end)"
')"
# <<<REPLAY:stamp-pick<<<

# >>>REPLAY:pin-grammar>>>
# true iff the commit JSON on stdin is pin-only for $kind. Lines are the patch's -/+ lines; chart and
# coord skip `#` comment lines as their producer does, prov does not (mgmt_provider_pin_shape).
# shellcheck disable=SC2016  # a jq program, not shell
PIN_GRAMMAR_JQ='
  def lines($p): [ $p | split("\n")[] | select(test("^[-+]")) | {s: .[0:1], c: .[1:]} ];
  def tagset($ls; $sign): [ $ls[] | select(.s == $sign) | .t ] | unique;
  (.files // []) as $fs
  | ($fs | length) > 0
    and all($fs[]; ((.patch // "") | length) > 0)
    and (
      if $kind == "chart" then
        ($fs | length) == 1
        and ([ lines($fs[0].patch)[] | .c |= gsub("^\\s+|\\s+$"; "") | select(.c | startswith("#") | not) ] as $ls
             | all($ls[]; .c | test("^targetRevision:\\s*\\S+\\s*(#.*)?$"))
               and ([ $ls[] | select(.s == "-") ] | length) == 1
               and ([ $ls[] | select(.s == "+") ] | length) == 1
               and ([ $ls[] | .c | capture("^targetRevision:\\s*(?<v>\\S+)").v ] | unique | length) == 2)
      elif $kind == "coord" then
        [ $fs[] | .filename as $f | lines(.patch)[] | .c |= gsub("^\\s+|\\s+$"; "")
          | select(.c | startswith("#") | not)
          | .t = ( if $f == "argocd/components/agent-images/kustomization.yaml"
                      and (.c | test("^-\\s*\\{\\s*name:\\s*registry\\.teststuff\\.net/agent-coordinator,\\s*newTag:\\s*[A-Za-z0-9._-]+\\s*\\}$"))
                   then (.c | capture("newTag:\\s*(?<t>[A-Za-z0-9._-]+)\\s*\\}$").t)
                   elif (.c | test("^((-\\s*)?image:\\s*|AGENT_COORDINATOR_IMAGE=)registry\\.teststuff\\.net/agent-coordinator:[A-Za-z0-9._-]+$"))
                   then (.c | capture(":(?<t>[A-Za-z0-9._-]+)$").t)
                   else null end) ] as $ls
        | all($ls[]; .t != null)
          and (tagset($ls; "-") | length) == 1 and (tagset($ls; "+") | length) == 1
          and tagset($ls; "-") != tagset($ls; "+")
      elif $kind == "prov" then
        all($fs[]; (.filename | split("/") | last) as $b
          | lines(.patch) as $ls | ($ls | length) > 0
          and all($ls[]; .c as $c
            | if $b == ".terraform.lock.hcl" then
                ($c | test("^\\s*(version\\s*=\\s*\"[0-9][0-9A-Za-z.+-]*\"|constraints\\s*=\\s*\"[-~>=<!,.\\s[:alnum:]]*\"|\"(h1|zh):[A-Za-z0-9+/=]+\",?)\\s*$"))
              elif $b == "versions.tf" then
                ($c | test("^\\s*version\\s*=\\s*\"[-~>=<!,.\\s[:alnum:]]*\"\\s*$"))
              else false end))
      else false end)
'
# <<<REPLAY:pin-grammar<<<

# restore_verified <pr> <head-sha> <head-ref> — 0 only when every changed file is in the kind's file
# set and is exactly the set <sha8> changed, every changed file at <head-sha> is byte-for-byte its
# <sha8>^ blob, <sha8> is merged on the default branch, and the default branch
# still carries <sha8>'s blob (the revert undoes the LATEST change to each file). Reads by the HEAD
# SHA, the same commit the approval pins, so a push between this check and the approval leaves the
# approval on a stale commit (dismissed), never on unchecked content.
restore_verified() {
  local pr="$1" head="$2" ref="$3" kind sha8 files nfiles files_re must def commit parent cfiles st f h w b n v
  [[ "$ref" =~ ^revert-([a-z]+)-([0-9a-f]{8})$ ]] || return 1
  kind="${BASH_REMATCH[1]}"; sha8="${BASH_REMATCH[2]}"
  # THE KIND'S FILE SET — what the chain actually writes for that kind (lock/wf/img: the
  # scripts/governance-lint.sh revert arms; prov: mgmt-lib.sh mgmt_provider_pin_commit; chart and
  # coord: argocd/resources/chart-revert/chart_revert.py TARGETS + the coordinator deploy-pin's
  # files). Checked BEFORE any blob read: a worker names its own branch, so the prefix alone proves
  # nothing — a revert-<kind> head may only restore that kind's files.
  must=""
  case "$kind" in
    wf)    files_re='^\.github/workflows/' ;;
    lock)  files_re='(^|/)devbox\.lock$|^mgmt/nixos/flake\.lock$' ;;
    img)   files_re='^tofu/.*\.tf$' ;;
    prov)  files_re='(^|/)(\.terraform\.lock\.hcl|versions\.tf)$' ;;
    chart) files_re='^argocd/platform/[^/]+\.ya?ml$' ;;
    coord) files_re='^(argocd/components/agent-images/(kustomization\.yaml|images\.env)|argocd/resources/agentstack/composition\.yaml|argocd/resources/registry-cache/gc-mirrors\.yaml)$'
           must='argocd/components/agent-images/kustomization.yaml' ;;
    *)     return 1 ;;
  esac
  files="$(gh api "repos/${SLUG}/pulls/${pr}/files?per_page=100" --jq '.[] | select(.status != "removed") | .filename' 2>/dev/null)" || return 1
  nfiles="$(gh api "repos/${SLUG}/pulls/${pr}" --jq '.changed_files' 2>/dev/null)" || return 1
  # A removed file or a list longer than one page is a shape this check cannot prove: decline.
  [ -n "$files" ] && [ "$(printf '%s\n' "$files" | grep -c .)" = "$nfiles" ] || return 1
  grep -qvE "$files_re" <<< "$files" && return 1
  [ -z "$must" ] || grep -qxF -- "$must" <<< "$files" || return 1
  def="$(gh api "repos/${SLUG}" --jq '.default_branch' 2>/dev/null)" || return 1
  [ -n "$def" ] || return 1
  # The PR undoes the WHOLE of <sha8>: its file set is exactly the commit's (a partial restore of a
  # wider commit is not the chain's shape).
  commit="$(gh api "repos/${SLUG}/commits/${sha8}" 2>/dev/null)" || return 1
  parent="$(printf '%s' "$commit" | jq -r '.parents[0].sha // ""' 2>/dev/null)" || return 1
  [[ "$parent" =~ ^[0-9a-f]{40}$ ]] || return 1
  cfiles="$(printf '%s' "$commit" | jq -r '[.files[]?.filename] | sort | .[]' 2>/dev/null)" || return 1
  [ -n "$cfiles" ] && [ "$cfiles" = "$(printf '%s\n' "$files" | sort)" ] || return 1
  # THE PRODUCER'S PIN GRAMMAR, for the kinds whose paths nobody else guards: chart / coord / prov
  # reverts merge on CI + this approval and deploy, so the reverted commit must itself have been
  # pin-only in the producer's own sense (chart_revert.py classify_commit / classify_image_commit,
  # mgmt-lib.sh mgmt_provider_pin_shape), read off the commit's per-file patches. A missing patch
  # (GitHub truncates large ones) declines. lock is pin-only by construction; wf and img are held by
  # pin-only-lint / the sentinel and governance arms in required CI.
  case "$kind" in chart|coord|prov)
    printf '%s' "$commit" | jq -e --arg kind "$kind" "$PIN_GRAMMAR_JQ" >/dev/null 2>&1 || return 1 ;;
  esac
  st="$(gh api "repos/${SLUG}/compare/${def}...${sha8}" --jq '.status' 2>/dev/null)" || return 1
  case "$st" in behind|identical) ;; *) return 1 ;; esac
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    h="$(gh api "repos/${SLUG}/contents/${f}?ref=${head}"   --jq '.sha' 2>/dev/null)" || return 1
    w="$(gh api "repos/${SLUG}/contents/${f}?ref=${parent}" --jq '.sha' 2>/dev/null)" || return 1
    b="$(gh api "repos/${SLUG}/contents/${f}?ref=${sha8}"   --jq '.sha' 2>/dev/null)" || return 1
    n="$(gh api "repos/${SLUG}/contents/${f}?ref=${def}"    --jq '.sha' 2>/dev/null)" || return 1
    for v in "$h" "$w" "$b" "$n"; do [[ "$v" =~ ^[0-9a-f]{40}$ ]] || return 1; done
    [ "$h" = "$w" ] || return 1
    [ "$n" = "$b" ] || return 1
  done <<< "$files"
  return 0
}

[ -n "$cands" ] || { log "no mechanical-lane PRs"; exit 0; }

while read -r pr head arm author ref; do
  [ -n "$pr" ] || continue
  if [ "$arm" = refuse ]; then
    log "#$pr NOT STAMPED — carries automerge+dependencies but author '$author' / head '$ref' matches no trust arm (labels select the lane, they do not earn the approval)"
    continue
  fi
  [[ "$head" =~ ^[0-9a-f]{40}$ ]] || { log "#$pr head sha unreadable ('$head') — skipped (fail-closed)"; continue; }
  # Once per head. Fail-CLOSED: an unreadable review list skips (approving on unknown is what
  # stormed homelab#113/#114 in the hosted era).
  if ! at_head="$(gh api "repos/${SLUG}/pulls/${pr}/reviews?per_page=100" \
        --jq "[.[] | select(.state == \"APPROVED\" and .commit_id == \"${head}\" and .user.login == \"${REVIEWER_REST_LOGIN}\")] | length" 2>/dev/null)"; then
    log "#$pr review list unreadable — skipped (fail-closed; the next pass retries)"
    continue
  fi
  case "$at_head" in ''|*[!0-9]*) log "#$pr review count unparseable ('$at_head') — skipped (fail-closed)"; continue ;; esac
  if [ "$at_head" -gt 0 ]; then
    log "#$pr already stamped at ${head:0:8} — nothing to do"
    continue
  fi
  if [ "$arm" = restore ] && ! restore_verified "$pr" "$head" "$ref"; then
    log "#$pr NOT STAMPED — '$ref' is not a verified restore at ${head:0:8} (a file outside the kind's set or the commit's, a file that differs from its pre-revert blob, a reverted commit not on the default branch or changed since, or a failed read)"
    continue
  fi
  case "$arm" in
    bump)    why="a Renovate/deploy App version bump" ;;
    restore) why="the revert chain's byte-for-byte restore (${ref})" ;;
    lease)   why="the management box's upgrade-lease revert (${ref})" ;;
  esac
  # ⚠ The "(in-cluster automerge stamp" marker is load-bearing: coordinator-scan.sh's stale-stamp
  # repair (ss_stamp_jq) recognizes a stamp by it and dismisses the stamp if the PR later turns out
  # to be an un-armed `major`. The rest of the body is free text.
  if gh api -X POST "repos/${SLUG}/pulls/${pr}/reviews" -f event=APPROVE -f commit_id="$head" \
       -f body="Auto-approved: Renovate automerge dep bump lane — ${why}; CI is the gate (in-cluster automerge stamp, docs/agents/merge-path.md MP-T15)." >/dev/null; then
    log "#$pr STAMPED at ${head:0:8} ($arm)"
  else
    log "#$pr stamp FAILED at ${head:0:8} ($arm) — the next pass retries"
  fi
done <<< "$cands"
