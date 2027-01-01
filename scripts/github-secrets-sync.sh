#!/bin/bash
# github-secrets-sync.sh — sync cluster-minted credentials into CI repo secrets: GitHub Actions,
# and Forgejo Actions for rows whose repo is written `forgejo:<owner>/<repo>` (the name predates
# the second forge; it stays because every pointer below names it).
#
#     devbox run github-secrets-sync                     # sync every mapping row (HOST-side)
#     devbox run github-secrets-sync -- --check          # inventory + source probe (jail-safe)
#     devbox run github-secrets-sync -- --forge forgejo  # only the Forgejo rows (jail-safe)
#     devbox run github-secrets-sync -- --repo forgejo:rasmus/games   # only that repo's rows
#
# --repo takes the repo exactly as the table writes it (repeatable; combines with --check and
# --forge). It exists for a credential that moves one consumer at a time: a row whose new value
# works only after that repo's own change lands must be synced for that repo alone.
#
# THE MAPPING TABLE BELOW IS THE ONE HOME of "which repo secret is a copy of which cluster
# credential" (operator direction 2026-08-26, after the 08-24 Garage rebuild left three stale
# copies that had to be re-derived by hand — docs/garage.md §metadata-restore sweep, third
# consumer class). docs/github-setup.md and the garage restore runbook POINT here; new-stack.sh
# step G adds a row here when a stack grows a publish workflow.
#
# Design (docs/github-setup.md §Garage-read secrets — the ruling this script implements rather
# than replaces): the VALUE's source of truth is the Crossplane Workspace connection Secret,
# never KeePass/tofu — a GitHub Actions secret is a write-only COPY that no reconcile can heal,
# so re-creation of the cluster key (rotation, a metadata restore) makes every copy stale. This
# script makes re-syncing the copies one command instead of an archaeology session.
#
# Runs HOST-side: the jail PAT deliberately lacks the GitHub Secrets permission (verified 403,
# docs/github-setup.md), so `gh secret set` needs the operator's own gh auth (or a
# secrets-capable GITHUB_TOKEN in env — gh honours it). A 403 fails loudly per row, never
# silently. Cluster reads ride tofu/kubeconfig, present on both sides of the jail boundary.
#
# Forgejo rows write through the Forgejo API (`PUT /repos/<o>/<r>/actions/secrets/<name>`) as the
# owner identity, so they run from the jail too. No stored token: each run mints one under basic
# auth from the wallet's `forgejo-rasmus-password` and revokes it on exit
# (scripts/forgejo-run-token.sh) — `read:repository` for --check, `write:repository` for a sync.
# The token and the value travel as a 0600 header file and stdin, never argv. --check on a Forgejo row also lists
# the repo's secret NAMES (write-only values; the names are the copy's existence proof). Why a
# copy and not an ESO PushSecret: that would park a token with repo WRITE on the target in the
# cluster (Forgejo token scopes are per-scope, not per-repo) — for rasmus/life, exactly the
# cluster access the publish model exists to avoid.
set -euo pipefail
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
KUBE=(kubectl --kubeconfig "$ROOT/tofu/kubeconfig")

# ── THE MAPPING ─────────────────────────────────────────────────────────────────────────────
# repo | namespace | connection Secret | pair (reader|writer) | GitHub secret prefix [| environment]
# The pair picks which half of the connection Secret ships: <pair>_access_key_id and
# <pair>_secret_access_key → <PREFIX>_ACCESS_KEY_ID and <PREFIX>_SECRET_ACCESS_KEY.
# ⚠ Pick the right half (docs/github-setup.md): a READER pair authenticates and then 403s on
# PUT — publishers take writer, fetch-only workflows take reader.
# The optional sixth column names a GitHub ENVIRONMENT: the copy is written as a secret of that
# environment instead of the repo (`gh secret set --env`), so only a job that declares it — and
# passes its branch policy — reads it. `release` admits master alone (tofu/github/
# actions_secrets.tf): the scope for a credential a pull-request run must not hold. GitHub rows
# only; the environment must exist already (tofu/github declares it).
MAPPING="
forgejo:rasmus/life         | circles      | circles-source-s3 | writer | CIRCLES_SOURCE_S3
teststuffstash/oracle-fleet | oracle-fleet | allure-reports-s3 | writer | ALLURE_S3
teststuffstash/oracle-fleet | oracle-fleet | ert-snapshots-s3  | reader | ERT_S3_READER
teststuffstash/circles      | circles      | circles-specs-s3  | writer | SPECS_S3
teststuffstash/idp-system   | idp-system   | idp-specs-s3      | writer | SPECS_S3
teststuffstash/homelab      | agent-egress | gateway-specs-s3  | writer | GATEWAY_SPECS_S3
teststuffstash/homelab      | crossplane-system | renovate-cache-s3 | writer | RENOVATE_CACHE_S3 | release
"
# ^ RENOVATE_CACHE_S3: the one key on the `renovate-cache` bucket (argocd/resources/renovate-cache/
#   garage-workspace.yaml), read by .github/workflows/renovate.yaml's two cache steps. Whoever can
#   write that bucket can steer what Renovate proposes (scripts/renovate-cache.sh), hence `release`.
#   Its source Secret exists only once ArgoCD has synced the bucket; until then a full run stops at
#   this row (exit 40). Keep it LAST, so the rows before it are already written when that happens.

# ── SINGLE-VALUE MAPPINGS ───────────────────────────────────────────────────────────────────
# Same contract as the pair table above, for credentials that are ONE value, not an S3 pair:
# repo | namespace | Secret | key in Secret | GitHub secret name
# Source of truth for these is Infisical (ESO materializes the cluster Secret this reads) —
# same write-only-copy rationale, same host-side requirement, same rule #6 on empty sources.
SINGLES="
teststuffstash/oracle-fleet      | registry | registry-push-token-oracle-fleet | token | REGISTRY_PUSH_TOKEN
teststuffstash/agent-runtime     | registry | registry-push-token | token | REGISTRY_PUSH_TOKEN
teststuffstash/agent-coordinator | registry | registry-push-token | token | REGISTRY_PUSH_TOKEN
teststuffstash/idp-system        | registry | registry-push-token-idp-system | token | REGISTRY_PUSH_TOKEN
teststuffstash/tara-reference    | registry | registry-push-token-tara-reference | token | REGISTRY_PUSH_TOKEN
forgejo:teststuff/teststuff-site | registry | registry-push-token-teststuff-site | token | REGISTRY_PUSH_TOKEN
forgejo:rasmus/games             | registry | registry-push-token-games          | token | REGISTRY_PUSH_TOKEN
forgejo:rasmus/kindergarten      | registry | registry-push-token-kindergarten   | token | REGISTRY_PUSH_TOKEN
forgejo:rasmus/school            | registry | registry-push-token-school         | token | REGISTRY_PUSH_TOKEN
forgejo:rasmus/cad               | registry | registry-push-token-cad            | token | REGISTRY_PUSH_TOKEN
forgejo:idp/idp-standards        | registry | registry-push-token-idp-standards  | token | REGISTRY_PUSH_TOKEN
"
# ^ REGISTRY_PUSH_TOKEN: an ADR-121 first-party registry push credential. The agent-runtime and
#   agent-coordinator rows carry user `releaser` (writes everywhere); every other row its own
#   scoped user (below) —
#   consumed by oracle-fleet release-corpus.yaml's dual-publish (PR#352), and by the build-image.yaml
#   of agent-runtime and agent-coordinator, which publish ONLY there: both images carry the Claude
#   Code binary, which is not ours to hand out from a public ghcr package (FU-274).
#   forgejo:teststuff/teststuff-site: its .forgejo/workflows/ship.yml publishes the site image
#   (tofu/forgejo declares the repo); its other secret, ROLLOUT_TOKEN, is a ServiceAccount token
#   minted by hand — argocd/resources/teststuff-site/teststuff-site-rollout.yaml.
#   forgejo:rasmus/{games,kindergarten,school}: the same ship.yml shape (argocd/resources/<name>/);
#   their copies were set by hand until 2026-12-11. forgejo:rasmus/cad has the same shape and knows
#   only its own user: it never held `releaser`.
#   Each pusher has its own scoped user too (it writes only under /v2/<its name>/,
#   argocd/resources/registry/registry.yaml; its token in Secret registry/registry-push-token-<name>).
#   A row moves to that Secret ONLY once the repo's publish step logs in with the user its token
#   belongs to — a scoped token synced into a repo that still logs in as `releaser` fails its next
#   publish, and any full sync (a Garage rotation) would do that to every such row at once. The
#   four forgejo: site rows have moved: each site's scripts/publish.sh derives the user from the
#   token (an authenticated ping as the repo's own user; else `releaser`), so a sync of these rows
#   is safe at any time. teststuffstash/oracle-fleet has moved the same way: release-corpus.sh and
#   registry-prune.sh derive the user (oracle-fleet scripts/lib/registry-push-user.sh).
#   teststuffstash/idp-system, teststuffstash/tara-reference and forgejo:idp/idp-standards never held `releaser`: each publish step
#   logs in as the repo's own user, with no fallback. The user NAME is not a secret and this table has
#   no literal column.

CHECK=0; FORGE=""; ONLY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --check) CHECK=1 ;;
    --forge) FORGE="${2:?--forge github|forgejo}"; shift ;;
    --repo) ONLY="$ONLY${2:?--repo <repo as written in the table>}"$'\n'; shift ;;
    *) echo "usage: $0 [--check] [--forge github|forgejo] [--repo <repo>]..." >&2; exit 2 ;;
  esac
  shift
done
# A typo'd forge would skip every row and still print "done" — the stale-copy failure this exists to prevent.
case "$FORGE" in ""|github|forgejo) ;; *) echo "✗ --forge must be github or forgejo, got '$FORGE'" >&2; exit 2 ;; esac
# The same for a typo'd --repo: every name must be a row of one of the tables.
ROWS=$(printf '%s\n%s\n' "$MAPPING" "$SINGLES" | cut -d'|' -f1 | tr -d ' ' | grep -v '^$' | sort -u)
for r in $ONLY; do
  grep -qxF -- "$r" <<< "$ROWS" || { echo "✗ --repo $r is not a row of the mapping tables" >&2; exit 2; }
done
# selected <repo> — the --forge and --repo filters, one predicate for both loops.
selected() {
  [ -z "$FORGE" ] || [ "$(forge_of "$1")" = "$FORGE" ] || return 1
  [ -z "$ONLY" ] || grep -qxF -- "$1" <<< "$ONLY"
}

# shellcheck source=scripts/forgejo-run-token.sh
. "$ROOT/scripts/forgejo-run-token.sh"
# One host for the mint and for the writes: the library's FORGEJO_HOST (https only).
FORGEJO_API="$FJ_API"
FJ_TMP=""; FJ_HDR=""
# A leftover forgejo-sync-* token is swept after an hour: --check in a jail and a sync on the host
# may run at once, and neither may revoke the other's token.
export FJ_SWEEP_AGE=3600 # read by the library
# Revoke the run token BEFORE the directory with the basic-auth file goes; signals are ignored
# while that runs.
fj_cleanup() { trap '' INT TERM HUP; fj_revoke_queued; [ -z "$FJ_TMP" ] || rm -rf "$FJ_TMP"; }
trap fj_cleanup EXIT
trap 'exit 130' INT TERM HUP
# The Forgejo auth header: a per-run token of the owner identity, in a 0600 file (curl -H @file).
# Called ONCE in the main shell below, before the loops: the loops and `printf | put_secret` are
# subshells, so a lazy call there would mint a token per call that the EXIT trap never sees.
fj_header() {
  local scope='["write:repository"]'
  [ "$CHECK" = 1 ] && scope='["read:repository"]'
  FJ_TMP=$(fj_tmpdir) || exit 42
  fj_owner_basic "$FJ_TMP/basic" "${FORGEJO_SYNC_USER:-rasmus}" || exit 42
  fj_mint_run_token "$FJ_TMP/basic" "${FORGEJO_SYNC_USER:-rasmus}" forgejo-sync- "$scope" || exit 42
  FJ_HDR="$FJ_TMP/hdr"
  (umask 077; printf 'Authorization: token %s\n' "$FJ_TOKEN" > "$FJ_HDR")
  FJ_TOKEN=""
}

forge_of() { case "$1" in forgejo:*) echo forgejo ;; *) echo github ;; esac; }

# put_secret <repo> <name> [<environment>]  — the value on stdin.
put_secret() {
  case "$1" in
    forgejo:*)
      local code
      code=$(jq -Rs '{data: .}' | curl -s -o /dev/null -w '%{http_code}' -X PUT -H @"$FJ_HDR" \
        -H 'Content-Type: application/json' --data-binary @- \
        "$FORGEJO_API/repos/${1#forgejo:}/actions/secrets/$2") || code=000
      case "$code" in 201|204) return 0 ;; *) echo "  Forgejo PUT $2 → HTTP $code" >&2; return 1 ;; esac ;;
    *)
      if [ -n "${3:-}" ]; then gh secret set "$2" -R "$1" --env "$3"; else gh secret set "$2" -R "$1"; fi
      ;;
  esac
}

# check_names <repo> <name>...  — Forgejo only: are the copies present (by name)?
check_names() {
  case "$1" in forgejo:*) ;; *) return 0 ;; esac
  local have n miss=""
  have=$(curl -sf -H @"$FJ_HDR" "$FORGEJO_API/repos/${1#forgejo:}/actions/secrets?limit=100" | jq -r '.[].name') \
    || { echo "  ✗ could not list $1 secrets" >&2; return 1; }
  shift
  for n in "$@"; do grep -qx -- "$n" <<< "$have" || miss="$miss $n"; done
  if [ -n "$miss" ]; then echo "  ⚠ copy MISSING on the forge:$miss"; else echo "  ✓ copies present on the forge"; fi
}
# Mint only when a selected row is a Forgejo one.
for r in $ROWS; do
  case "$r" in forgejo:*) selected "$r" && { fj_header; break; } ;; esac
done
# fail_hint <repo> — what a failed write most likely means, per forge.
fail_hint() {
  case "$1" in
    forgejo:*) echo "see the HTTP status above; 401/403 = the owner identity lacks admin on the repo" ;;
    *) echo "403 = this gh auth lacks Secrets write; run on the HOST — docs/github-setup.md" ;;
  esac
}

printf '%s\n' "$MAPPING" | while IFS='|' read -r repo ns conn pair prefix genv; do
  # trim whitespace; skip blanks/comments
  repo=$(echo "$repo" | tr -d ' '); ns=$(echo "$ns" | tr -d ' ')
  conn=$(echo "$conn" | tr -d ' '); pair=$(echo "$pair" | tr -d ' '); prefix=$(echo "$prefix" | tr -d ' ')
  genv=$(echo "${genv:-}" | tr -d ' ')
  [ -n "$repo" ] || continue; case "$repo" in \#*) continue;; esac
  selected "$repo" || continue
  # An environment-scoped copy exists on GitHub only; writing a Forgejo row repo-wide instead
  # would widen the scope the row asked for.
  if [ -n "$genv" ] && [ "$(forge_of "$repo")" != github ]; then
    echo "✗ $repo ${prefix}_*: an environment column ($genv) is a GitHub-only scope" >&2
    exit 2
  fi
  scope=${genv:+ (environment $genv)}

  id=$("${KUBE[@]}" get secret "$conn" -n "$ns" -o "jsonpath={.data.${pair}_access_key_id}" 2>/dev/null | base64 -d) || id=""
  sec=$("${KUBE[@]}" get secret "$conn" -n "$ns" -o "jsonpath={.data.${pair}_secret_access_key}" 2>/dev/null | base64 -d) || sec=""
  if [ -z "$id" ] || [ -z "$sec" ]; then
    echo "✗ $repo ← $ns/$conn (${pair}): SOURCE UNREADABLE/EMPTY — not touching the forge side (rule #6)" >&2
    exit 40
  fi

  if [ "$CHECK" = "1" ]; then
    echo "· $repo$scope  ${prefix}_ACCESS_KEY_ID/_SECRET_ACCESS_KEY  ←  $ns/$conn ${pair} pair (source OK, id ${id:0:6}…)"
    check_names "$repo" "${prefix}_ACCESS_KEY_ID" "${prefix}_SECRET_ACCESS_KEY"
    continue
  fi

  ok=1
  printf '%s' "$id"  | put_secret "$repo" "${prefix}_ACCESS_KEY_ID" "$genv"     || ok=0
  printf '%s' "$sec" | put_secret "$repo" "${prefix}_SECRET_ACCESS_KEY" "$genv" || ok=0
  if [ "$ok" = "1" ]; then
    echo "✓ $repo$scope  ${prefix}_* ← $ns/$conn ${pair} pair (id ${id:0:6}…)"
  else
    echo "✗ $repo$scope  ${prefix}_* — secret write FAILED ($(fail_hint "$repo"))" >&2
    exit 41
  fi
done

printf '%s\n' "$SINGLES" | while IFS='|' read -r repo ns sec key ghname; do
  repo=$(echo "$repo" | tr -d ' '); ns=$(echo "$ns" | tr -d ' ')
  sec=$(echo "$sec" | tr -d ' '); key=$(echo "$key" | tr -d ' '); ghname=$(echo "$ghname" | tr -d ' ')
  [ -n "$repo" ] || continue; case "$repo" in \#*) continue;; esac
  selected "$repo" || continue

  val=$("${KUBE[@]}" get secret "$sec" -n "$ns" -o "jsonpath={.data.${key}}" 2>/dev/null | base64 -d) || val=""
  if [ -z "$val" ]; then
    echo "✗ $repo ← $ns/$sec (${key}): SOURCE UNREADABLE/EMPTY — not touching the forge side (rule #6)" >&2
    exit 40
  fi
  if [ "$CHECK" = "1" ]; then
    echo "· $repo  $ghname  ←  $ns/$sec .$key (source OK, ${val:0:4}…)"
    check_names "$repo" "$ghname"
    continue
  fi
  if printf '%s' "$val" | put_secret "$repo" "$ghname"; then
    echo "✓ $repo  $ghname ← $ns/$sec .$key (${val:0:4}…)"
  else
    echo "✗ $repo  $ghname — secret write FAILED ($(fail_hint "$repo"))" >&2
    exit 41
  fi
done
echo "github-secrets-sync: done ($( [ "$CHECK" = "1" ] && echo check || echo sync ))"
