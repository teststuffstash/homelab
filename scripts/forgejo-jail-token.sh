#!/bin/sh
# forgejo-jail-token.sh — the Forgejo credential of a SCOPED JAIL, minted when the jail launches
# and revoked when it exits. Nothing is stored: no wallet entry, no .env line, no key file.
# Called by the host-side jail launchers (claude-jail tools/stack-jail.sh, tools/codex-jail.sh);
# design: docs/secrets.md §Forgejo access, ADR-174; the bots: tofu/forgejo/jails.tf.
#
#   forgejo-jail-token.sh mint   <scope> [--label <name>]   # stdout, ONE line: "<token-id> <token>"
#   forgejo-jail-token.sh revoke <scope> <token-id>          # the launcher's exit trap
#   forgejo-jail-token.sh sweep  <scope> [--all]             # leftovers older than the sweep age (--all: every one)
#   forgejo-jail-token.sh list   <scope>                     # ids, names, scopes — never a value
#   forgejo-jail-token.sh sweep-all                          # the aged sweep over EVERY jail bot (forgejo-tofu runs it)
#
# <scope> is a key of `jail_access` in the private list (teststuff/homelab-private
# forgejo/repos.yaml); its bot user is `jail-<scope>`, a restricted user that is a collaborator on
# exactly the repos that entry lists. The token: scopes `write:repository read:user`, as that bot —
# so it reaches those repos and nothing else, whatever its scope string says. Forgejo tokens have
# no expiry: the lifetime is launch → `revoke`. A jail that died without its launcher's trap leaves
# its token; it is revoked once older than the sweep age by the next `mint` for the same scope, or
# by `sweep-all`, which every `devbox run forgejo-tofu plan|apply` runs.
#
# WHAT A WRITE GRANT REACHES beyond the repo: a bot with `write` can push a workflow, and a
# workflow reads the repo's Actions secrets. The boundary is "the declared repos and what their CI
# holds" (docs/secrets.md §Forgejo access).
#
# WHO CAN CALL IT: whoever can read the k8s Secret forgejo/forgejo-admin-creds — the host and the
# mono jail (the admin kubeconfig). A stack jail's ServiceAccount cannot, so a jail cannot mint
# for itself or for another scope. The script only ever acts for a user named `jail-<scope>` that
# is restricted and not an admin; it refuses anything else, so it cannot be pointed at the operator,
# the instance admin or a service bot.
#
# stdout carries the token line and nothing else; every message goes to stderr. The token is never
# in argv. Exit: 0 ok · 2 usage, or a scope with no active restricted non-admin bot (Forgejo
# answered and said so) · 1 anything else — Forgejo or the cluster unreachable, a failed call. No
# token is printed on a non-zero exit; `revoke` exits 0 only when the token is gone.
#
# Env: FORGEJO_JAIL_KUBECONFIG (default <repo>/tofu/kubeconfig), FORGEJO_JAIL_SWEEP_AGE (seconds,
#      default 259200 = 72 h — the jail's kube token lives as long), FORGEJO_HOST (https only).
# Needs curl, jq, kubectl (kubectl falls back to `devbox run`), GNU date.
set -eu
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)

usage() {
  echo "usage: forgejo-jail-token.sh mint <scope> [--label <name>] | revoke <scope> <token-id> | sweep <scope> [--all] | list <scope> | sweep-all" >&2
  exit 2
}
verb=${1:-}
scope=${2:-}
[ -n "$verb" ] || usage
[ "$verb" = sweep-all ] && scope=all # placeholder; sweep-all takes no scope
[ -n "$scope" ] || usage
# A scope is lowercase letters, digits and '-', at most 34 characters (the login `jail-<scope>`
# then fits Forgejo's 39). It reaches a URL path, a Sudo header and a token name.
case "$scope" in
  -* | *[!a-z0-9-]*) echo "forgejo-jail-token: refused — a scope is [a-z0-9-] only" >&2; exit 2 ;;
esac
[ "${#scope}" -le 34 ] || { echo "forgejo-jail-token: refused — scope longer than 34 characters" >&2; exit 2; }
BOT="jail-$scope"
PREFIX="jail-$scope-"
AGE=${FORGEJO_JAIL_SWEEP_AGE:-259200}
case "$AGE" in "" | *[!0-9]*) echo "forgejo-jail-token: FORGEJO_JAIL_SWEEP_AGE must be a number of seconds" >&2; exit 2 ;; esac

for _t in curl jq; do
  command -v "$_t" >/dev/null 2>&1 || { echo "forgejo-jail-token: $_t not on PATH (run through \`devbox run -q forgejo-jail-token -- …\` in the homelab checkout)" >&2; exit 1; }
done

# shellcheck source=scripts/forgejo-run-token.sh
. "$ROOT/scripts/forgejo-run-token.sh"
_tmp=$(fj_tmpdir) || exit 1
_pending="" # a minted token id that has not reached stdout yet
cleanup() {
  trap '' INT TERM HUP
  # Interrupted between the mint and the print: the caller never learned the id, so revoke it here.
  if [ -n "$_pending" ]; then
    fj_revoke "$_tmp/admin" "$BOT" "$_pending" "$BOT" 2>/dev/null &&
      echo "forgejo-jail-token: interrupted — revoked the unprinted token $_pending" >&2
  fi
  rm -rf "$_tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

fj_admin_basic "$_tmp/admin" "${FORGEJO_JAIL_KUBECONFIG:-$ROOT/tofu/kubeconfig}" || exit 1

# sweep-all: the aged sweep over every jail bot — what bounds a token whose scope is never launched
# again. A jail bot here = an active, restricted, non-admin user named jail-*.
if [ "$verb" = sweep-all ]; then
  _users=$(curl -fsS --max-time 60 -K "$_tmp/admin" "$FJ_API/admin/users?limit=200") || { echo "forgejo-jail-token: could not list users" >&2; exit 1; }
  for _b in $(printf '%s' "$_users" | jq -r '.[] | select((.login | startswith("jail-")) and .restricted == true and .is_admin == false) | .login'); do
    fj_name_ok "$_b" || continue
    _l=$(fj_list_tokens "$_tmp/admin" "$_b" "$_b") || { echo "forgejo-jail-token: ⚠ could not list $_b's tokens" >&2; continue; }
    [ "$(printf '%s' "$_l" | jq 'length')" -gt 0 ] || continue
    fj_sweep "$_tmp/admin" "$_b" "$_b-" "$AGE" "$_b"
  done
  exit 0
fi

# The target must be a bot of the declared shape: exactly this login, restricted, not an admin.
# 404 = no such bot (exit 2); any other failure is an outage, not a refusal (exit 1).
_code=$(curl -sS --max-time 60 -o "$_tmp/user" -w '%{http_code}' -K "$_tmp/admin" "$FJ_API/users/$BOT") || { echo "forgejo-jail-token: Forgejo unreachable reading user $BOT" >&2; exit 1; }
case "$_code" in
  200 | 404) ;;
  *) echo "forgejo-jail-token: reading user $BOT failed (HTTP $_code) — Forgejo or the admin credential, not the scope" >&2; exit 1 ;;
esac
_u=$(cat "$_tmp/user")
_ok=$(printf '%s' "$_u" | jq -r --arg l "$BOT" 'if (.login == $l and .restricted == true and .is_admin == false and .active == true) then "ok" else "no" end' 2>/dev/null) || _ok=no
if [ "$_ok" != ok ]; then
  echo "forgejo-jail-token: refused — no active restricted non-admin user $BOT (is '$scope' a jail_access entry, and was \`devbox run forgejo-tofu apply\` run?)" >&2
  exit 2
fi
unset _u

case "$verb" in
  mint)
    label=launch
    if [ "${3:-}" = --label ]; then label=${4:-}; elif [ -n "${3:-}" ]; then usage; fi
    case "$label" in "" | -* | *[!A-Za-z0-9._-]*) echo "forgejo-jail-token: refused — a label is [A-Za-z0-9._-] only" >&2; exit 2 ;; esac
    [ "${#label}" -le 40 ] || { echo "forgejo-jail-token: refused — label longer than 40 characters" >&2; exit 2; }
    fj_sweep "$_tmp/admin" "$BOT" "$PREFIX" "$AGE" "$BOT" || true
    # name: jail-<scope>-<UTC stamp>-<label>-<pid>-<random> — the stamp right after the prefix is
    # what the sweep reads; the tail keeps two launches in the same second apart.
    _rand=$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')
    trap '' INT TERM HUP # the mint and the queueing of its id are one step
    fj_mint "$_tmp/admin" "$BOT" "$PREFIX$(date -u +%Y%m%dT%H%M%SZ)-$label-$$-$_rand" '["write:repository","read:user"]' "$BOT" || exit 1
    _pending=$FJ_TOKEN_ID
    trap 'exit 130' INT TERM HUP
    echo "forgejo-jail-token: minted token $FJ_TOKEN_ID for $BOT — revoke with: forgejo-jail-token.sh revoke $scope $FJ_TOKEN_ID" >&2
    printf '%s %s\n' "$FJ_TOKEN_ID" "$FJ_TOKEN"
    _pending=""
    FJ_TOKEN=""
    ;;
  revoke)
    id=${3:-}
    case "$id" in "" | *[!0-9]*) usage ;; esac
    # Only a token this script minted for this scope: the id must be one of the bot's jail-<scope>-* tokens.
    _list=$(fj_list_tokens "$_tmp/admin" "$BOT" "$BOT") || { echo "forgejo-jail-token: ⚠ could not list $BOT's tokens — token $id NOT revoked" >&2; exit 1; }
    _own=$(printf '%s' "$_list" | jq -r --arg p "$PREFIX" --argjson id "$id" '[.[] | select(.id == $id and (.name | startswith($p)))] | length') || { echo "forgejo-jail-token: ⚠ unreadable token list — token $id NOT revoked" >&2; exit 1; }
    if [ "$_own" != 1 ]; then
      echo "forgejo-jail-token: token $id is not a live $PREFIX* token of $BOT (already revoked?)" >&2
      exit 0
    fi
    fj_revoke "$_tmp/admin" "$BOT" "$id" "$BOT" || { echo "forgejo-jail-token: ⚠ could not revoke token $id ($BOT) — the next mint for '$scope' sweeps it once it is older than ${AGE}s" >&2; exit 1; }
    echo "forgejo-jail-token: revoked token $id ($BOT)" >&2
    ;;
  sweep)
    case "${3:-}" in
      --all) AGE=0 ;;
      "") ;;
      *) usage ;;
    esac
    fj_list_tokens "$_tmp/admin" "$BOT" "$BOT" >/dev/null || { echo "forgejo-jail-token: could not list $BOT's tokens — nothing swept" >&2; exit 1; }
    fj_sweep "$_tmp/admin" "$BOT" "$PREFIX" "$AGE" "$BOT"
    ;;
  list)
    _list=$(fj_list_tokens "$_tmp/admin" "$BOT" "$BOT") || { echo "forgejo-jail-token: could not list $BOT's tokens" >&2; exit 1; }
    printf '%s' "$_list" | jq -r '.[] | "\(.id)\t\(.name)\t\(.scopes | join(","))"'
    ;;
  *) usage ;;
esac
