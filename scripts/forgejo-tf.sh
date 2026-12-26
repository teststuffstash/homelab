#!/bin/sh
# devbox forgejo-tofu wrapper — assemble everything `tofu -chdir=tofu/forgejo` needs, then run tofu.
# Unlike tofu/github, this root runs FROM THE JAIL (tofu/forgejo/README.md, ADR-173). One command:
#
#     devbox run forgejo-tofu plan          # or: apply / state list / <any tofu subcommand + args>
#
# Credential: the owner identity (`rasmus`). No stored API token: each run mints a short-lived one
# with exactly the scopes this root needs (write:organization, write:repository, read:user) under
# basic auth from the wallet's `forgejo-rasmus-password`, and revokes it on exit
# (scripts/forgejo-run-token.sh — the library github-secrets-sync.sh's Forgejo rows share).
# A run killed before its trap fired leaves a `forgejo-tf-*` token behind; a later run revokes it
# once it is four hours old (FJ_SWEEP_AGE below).
# The password and the token never reach argv: curl reads them from 0600 files.
#
# A SECOND identity serves only the `forgejo.admin` provider alias (users.tf: creating a user needs
# an instance admin; keys.tf: the provider registers a named user's SSH key through the admin API): the chart admin `forgejo_admin`, password read from the k8s Secret
# forgejo/forgejo-admin-creds with the jail kubeconfig; same per-run token, scopes write:admin read:organization write:repository read:user.
#
# Private input: the repo names this public repo does not publish live in the private Forgejo repo
# teststuff/homelab-private, file forgejo/repos.yaml (tofu/forgejo/private.tf reads it). Each run
# fetches it from that repo's default branch with the owner run token into
# tofu/forgejo/.private/repos.yaml (0600, gitignored, removed on exit) and REFUSES to run tofu if the
# fetch fails or the file is empty. FORGEJO_PRIVATE_REPOS_FILE=<local path> uses that file instead —
# to plan an edit before it is pushed (and for the very first apply, which creates the repo).
#
#     devbox run forgejo-tofu rotate-mirror-token   # the github-mirror bot's push token → Infisical
#     devbox run forgejo-tofu rotate-gitsyncmarks-token [--revoke-older]
#                                                   # the bookmark extension bot's token → the wallet
#     devbox run forgejo-tofu revoke-owner-token <name>   # retire one named token of the owner identity
#                                                   # (no tofu; see that block below — re-run = rotate)
#
# Overrides: FORGEJO_HOST (default https://forgejo.teststuff.net), FORGEJO_TF_USER (default rasmus),
# a pre-set FORGEJO_API_TOKEN (skips the mint — you own its lifecycle), FORGEJO_TF_ALLOW_STALE=1,
# FORGEJO_TF_WRITE_USER=1 (the run's owner token gets write:user instead of read:user — ONLY for a
# run that creates or deletes the owner's GPG key, tofu/forgejo/keys.tf).
set -eu
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
DIR="$ROOT/tofu/forgejo"

# 0. Currency guard (the scripts/github-tf.sh rule): plan/apply/destroy REFUSE while origin/master
#    carries commits HEAD lacks under tofu/forgejo — or tofu/github, whose *.tf this root READS for
#    its mirror-target list (a repo added there and not pulled here would read as "nothing to create").
case "${1:-}" in
  plan|apply|destroy)
    if git -C "$ROOT" fetch -q origin master 2>/dev/null; then
      _missing=$(git -C "$ROOT" rev-list --count HEAD..FETCH_HEAD -- tofu/forgejo tofu/github)
      if [ "$_missing" -gt 0 ] && [ "${FORGEJO_TF_ALLOW_STALE:-}" != 1 ]; then
        echo "forgejo-tf: REFUSED — this checkout lacks $_missing origin/master commit(s) touching tofu/forgejo or tofu/github:" >&2
        git -C "$ROOT" log --oneline HEAD..FETCH_HEAD -- tofu/forgejo tofu/github >&2
        echo "forgejo-tf: pull first, or FORGEJO_TF_ALLOW_STALE=1 to run on this tree anyway." >&2
        exit 1
      fi
    else
      echo "forgejo-tf: WARN — could not fetch origin/master; currency of tofu/forgejo unchecked." >&2
    fi
    ;;
esac

FJ_USER="${FORGEJO_TF_USER:-rasmus}"
# The per-run token mechanics (mint under basic auth, revoke on exit, sweep leftovers) are the
# shared library scripts/forgejo-run-token.sh; it sets FORGEJO_HOST's default and FJ_API.
. "$ROOT/scripts/forgejo-run-token.sh"
API="$FJ_API"
export FORGEJO_HOST

_tmp=$(fj_tmpdir) || exit 1
PRIV_REPO="${FORGEJO_PRIVATE_REPO:-teststuff/homelab-private}"
PRIV_PATH=forgejo/repos.yaml
PRIV_FILE="$DIR/.private/repos.yaml"
cleanup() {
  trap '' INT TERM HUP      # a second Ctrl-C must not cut the revokes short
  fj_revoke_queued          # every run token, before the basic-auth files go
  rm -rf "$_tmp" "$DIR/.private"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP   # HUP too: dash does not run the EXIT trap on an untrapped one

if command -v kubectl >/dev/null 2>&1; then _kc() { kubectl --kubeconfig "$ROOT/tofu/kubeconfig" "$@"; }
else _kc() { devbox run --quiet -- kubectl --kubeconfig "$ROOT/tofu/kubeconfig" "$@"; }; fi

# The verbs that run no tofu. The two rotate verbs work under admin basic auth and the bot's own
# token only — no owner token, no admin run token.
_verb=tofu
case "${1:-}" in
  rotate-mirror-token | rotate-gitsyncmarks-token) _verb=rotate ;;
  revoke-owner-token) _verb=revoke-owner ;;
esac

# ── revoke-owner-token <name>: retire ONE named token of the owner identity ──────────────────────
# For a hand-made token whose consumer has moved to a bot (jails.tf) — e.g. `gitsyncmarks` once the
# extension holds the bot's token. Basic auth as the owner; exact name match; nothing is minted.
if [ "$_verb" = revoke-owner ]; then
  _name=${2:-}
  fj_name_ok "$_name" || { echo "usage: forgejo-tofu revoke-owner-token <token-name>" >&2; exit 2; }
  case "$_name" in forgejo-tf-* | forgejo-sync-*) echo "forgejo-tf: refused — $_name is a run token (its own run revokes it)" >&2; exit 2 ;; esac
  fj_owner_basic "$_tmp/basic" "$FJ_USER" || exit 1
  _list=$(fj_list_tokens "$_tmp/basic" "$FJ_USER") || { echo "forgejo-tf: could not list $FJ_USER's tokens" >&2; exit 1; }
  _id=$(printf '%s' "$_list" | jq -r --arg n "$_name" '.[] | select(.name == $n) | .id')
  [ -n "$_id" ] || { echo "forgejo-tf: $FJ_USER has no token named $_name (left: $(printf '%s' "$_list" | jq -c '[.[].name]'))" >&2; exit 1; }
  for _i in $_id; do
    fj_revoke "$_tmp/basic" "$FJ_USER" "$_i" || { echo "forgejo-tf: revoking token $_i failed" >&2; exit 1; }
    echo "forgejo-tf: revoked $FJ_USER's token $_name (id $_i)" >&2
  done
  echo "forgejo-tf: $FJ_USER's tokens now: $(fj_list_tokens "$_tmp/basic" "$FJ_USER" | jq -c '[.[].name]')" >&2
  exit 0
fi

# ── the owner identity: everything except users.tf and the SSH key in keys.tf ──────────────────────────────────
# A leftover `forgejo-tf-*` token (a run killed before its trap) is swept once it is older than
# four hours — longer than any plan or apply, so a second run started meanwhile (a plan beside an
# apply, the rotate verb) never revokes a live run's token. rotate-mirror-token works under admin
# basic auth and the bot's own token only: no owner token is minted for it.
export FJ_SWEEP_AGE=14400 # read by the library
if [ -z "${FORGEJO_API_TOKEN:-}" ] && [ "$_verb" = tofu ]; then
  fj_owner_basic "$_tmp/basic" "$FJ_USER" || exit 1
  # write:user covers every /user/* write (keys, e-mail addresses, settings), so a run gets it only
  # on request: the one resource that needs it is the owner's GPG key (keys.tf), which is created
  # on whichever account owns this token — hence only for the default owner, never a pre-set token.
  _user_scope=read:user
  if [ "${FORGEJO_TF_WRITE_USER:-}" = 1 ]; then
    [ "$FJ_USER" = rasmus ] || { echo "forgejo-tf: FORGEJO_TF_WRITE_USER=1 is for the owner rasmus only (keys.tf's GPG key lands on the token's account)" >&2; exit 2; }
    _user_scope=write:user
    echo "forgejo-tf: this run's owner token carries write:user (FORGEJO_TF_WRITE_USER=1)" >&2
  fi
  fj_mint_run_token "$_tmp/basic" "$FJ_USER" forgejo-tf- "[\"write:organization\",\"write:repository\",\"$_user_scope\"]" || exit 1
  FORGEJO_API_TOKEN=$FJ_TOKEN
fi
[ "$_verb" != tofu ] || export FORGEJO_API_TOKEN

# ── the instance admin: ONLY the `forgejo.admin` provider alias (users.tf, keys.tf's SSH key, repos.tf's user_repo) and the bot-token mint ──
# Creating a user needs an instance admin and `rasmus` is not one. The admin is the chart's
# `forgejo_admin`, whose password is the main root's random_password, delivered as the k8s Secret
# forgejo/forgejo-admin-creds (tofu/forgejo.tf); the jail reads it with its kubeconfig. Same
# per-run token pattern, scopes `write:admin read:organization write:repository read:user`. The
# last three serve repos.tf's user_repo: the provider asks GET /orgs/<owner> first and takes any
# answer but 404 for an org (without an organization scope it is 403, and the create goes to the org
# route); then it creates through /admin/users/<owner>/repos and reads and edits the repo.
_ab=""
if [ -z "${TF_VAR_forgejo_admin_token:-}" ] || [ "$_verb" = rotate ]; then
  _ab="$_tmp/admin-basic"
  fj_admin_basic "$_ab" "$ROOT/tofu/kubeconfig" || exit 1
  _au=$FJ_ADMIN_USER
fi
if [ -z "${TF_VAR_forgejo_admin_token:-}" ] && [ "$_verb" = tofu ]; then
  fj_mint_run_token "$_ab" "$_au" forgejo-tf- '["write:admin","read:organization","write:repository","read:user"]' || exit 1
  TF_VAR_forgejo_admin_token=$FJ_TOKEN
fi
export TF_VAR_forgejo_admin_token
FJ_TOKEN=""

# ── rotate-mirror-token: the github-mirror bot's push token → Infisical (not in tofu state) ──────
# Mints a `write:repository` token FOR the bot (admin basic auth + `Sudo: github-mirror`), writes
# it to Infisical GITHUB_MIRROR_FORGEJO_TOKEN (scripts/infisical-secret.sh, read back), proves it
# lists the org's repos and cannot create one, forces an ESO resync and waits (bounded) until the
# cluster Secret github-mirror/github-mirror-forgejo carries it, and only THEN revokes the bot's
# older `github-mirror-push-*` tokens — never the one the cluster still holds, so a CronJob run during
# a rotation never meets a revoked token. Re-run = rotate.
if [ "${1:-}" = rotate-mirror-token ]; then
  BOT=github-mirror; ORG=teststuffstash-mirror
  _new=$(curl -fsS -K "$_ab" -H "Sudo: $BOT" -H 'Content-Type: application/json' -X POST "$API/users/$BOT/tokens" \
         -d "{\"name\":\"github-mirror-push-$(date -u +%Y%m%dT%H%M%SZ)\",\"scopes\":[\"write:repository\"]}") \
    || { echo "forgejo-tf: minting the $BOT token failed (does the user exist? apply first)" >&2; exit 1; }
  _new_id=$(printf '%s' "$_new" | jq -r .id)
  printf '%s' "$_new" | jq -j .sha1 > "$_tmp/bot-token"; unset _new   # -j: no trailing newline (the last-eight compare below)
  printf 'header = "Authorization: token %s"\n' "$(cat "$_tmp/bot-token")" > "$_tmp/bot-hdr"
  _fail() { echo "forgejo-tf: $1 — revoking the new token $_new_id" >&2
            curl -fsS -o /dev/null -X DELETE -K "$_ab" -H "Sudo: $BOT" "$API/users/$BOT/tokens/$_new_id" || true; exit 1; }
  _c=$(curl -s -o "$_tmp/list" -w '%{http_code}' -K "$_tmp/bot-hdr" "$API/repos/search?limit=50")
  _n=$(jq '[.data[] | select(.owner.login == "'"$ORG"'")] | length' "$_tmp/list" 2>/dev/null) || _n=0
  [ "$_c" = 200 ] && [ "$_n" -gt 0 ] || _fail "new token cannot list the $ORG repos (HTTP $_c, $_n seen)"
  _c=$(curl -s -o /dev/null -w '%{http_code}' -K "$_tmp/bot-hdr" -H 'Content-Type: application/json' -X POST \
       "$API/orgs/$ORG/repos" -d '{"name":"forgejo-tf-probe-must-fail","private":true}')
  if [ "$_c" = 201 ]; then  # the probe must never leave a repo behind
    curl -fsS -o /dev/null -X DELETE -K "$_ab" "$API/repos/$ORG/forgejo-tf-probe-must-fail" || true
  fi
  [ "$_c" = 403 ] || _fail "new token got HTTP $_c on repo create, expected 403 — scope/team wider than declared"
  bash "$ROOT/scripts/infisical-secret.sh" GITHUB_MIRROR_FORGEJO_TOKEN=- < "$_tmp/bot-token" || _fail "Infisical write failed"
  # Cluster pickup: force-sync the ExternalSecret (refreshInterval is 1 h), then compare the
  # Secret's last eight characters with the new token's — values never printed.
  _new8=$(tail -c 8 "$_tmp/bot-token")
  _cluster8() { _kc -n github-mirror get secret github-mirror-forgejo -o jsonpath='{.data.token}' 2>/dev/null | base64 -d 2>/dev/null | tail -c 8; }
  _kc -n github-mirror annotate externalsecret github-mirror-forgejo --overwrite "force-sync=$(date +%s)" >/dev/null 2>&1 \
    || echo "forgejo-tf: ⚠ could not annotate the ExternalSecret for a resync" >&2
  _i=0; _have=$(_cluster8)
  while [ "$_have" != "$_new8" ] && [ $_i -lt 30 ]; do sleep 10; _i=$((_i + 1)); _have=$(_cluster8); done
  if [ "$_have" = "$_new8" ]; then
    echo "forgejo-tf: cluster Secret github-mirror/github-mirror-forgejo carries the new token" >&2
  else
    echo "forgejo-tf: ⚠ the cluster Secret did not pick the new token up within 5 min — keeping the token it holds; the next rotation (or a re-run once ESO synced) revokes it" >&2
  fi
  # Revoke every older push token except one whose last eight match what the cluster holds now.
  for _id in $(curl -fsS -K "$_ab" -H "Sudo: $BOT" "$API/users/$BOT/tokens?limit=50" \
               | jq -r --argjson keep "$_new_id" --arg held "$_have" \
                   '.[] | select((.name | startswith("github-mirror-push-")) and .id != $keep and .token_last_eight != $held) | .id'); do
    curl -fsS -o /dev/null -X DELETE -K "$_ab" -H "Sudo: $BOT" "$API/users/$BOT/tokens/$_id" \
      && echo "forgejo-tf: revoked older $BOT token $_id" >&2
  done
  echo "forgejo-tf: $BOT token $_new_id live in Infisical GITHUB_MIRROR_FORGEJO_TOKEN (list 200, create 403)" >&2
  exit 0
fi

# ── rotate-gitsyncmarks-token: the bookmark extension bot's token → the wallet ────────────────────
# The bot `gitsyncmarks` (jails.tf) is a collaborator on the bookmarks repo only. Its token lives
# in a browser extension on the operator's devices, so the store is the wallet (entry
# `forgejo-gitsyncmarks-token`), where the operator copies it from. Mints `write:repository
# read:user` FOR the bot (admin basic auth + `Sudo:`), proves it sees at least one repo, cannot
# read a repo it has no grant on and cannot create one, writes it to the wallet and reads it back.
# Older `gitsyncmarks-*` tokens of the bot stay valid — the extension still holds one — until a run
# with --revoke-older, which keeps only the token the wallet holds.
if [ "${1:-}" = rotate-gitsyncmarks-token ]; then
  BOT=gitsyncmarks; ENTRY=forgejo-gitsyncmarks-token
  case "${2:-}" in "" | --revoke-older) ;; *) echo "usage: forgejo-tofu rotate-gitsyncmarks-token [--revoke-older]" >&2; exit 2 ;; esac
  if [ "${2:-}" = --revoke-older ]; then
    _held=$(fj_wallet_get "$ENTRY" | tail -c 9 | tr -d '\n') || _held=""
    [ "${#_held}" = 8 ] || { echo "forgejo-tf: wallet entry $ENTRY unreadable — nothing revoked" >&2; exit 1; }
    _list=$(fj_list_tokens "$_ab" "$BOT" "$BOT") || { echo "forgejo-tf: could not list $BOT's tokens" >&2; exit 1; }
    printf '%s' "$_list" | jq -e --arg h "$_held" 'any(.[]; .token_last_eight == $h)' >/dev/null \
      || { echo "forgejo-tf: the wallet's token is not a live $BOT token — nothing revoked (rotate first)" >&2; exit 1; }
    for _id in $(printf '%s' "$_list" | jq -r --arg h "$_held" '.[] | select((.name | startswith("gitsyncmarks-")) and .token_last_eight != $h) | .id'); do
      fj_revoke "$_ab" "$BOT" "$_id" "$BOT" || { echo "forgejo-tf: ⚠ revoking older $BOT token $_id failed — re-run" >&2; exit 1; }
      echo "forgejo-tf: revoked older $BOT token $_id" >&2
    done
    unset _held
    echo "forgejo-tf: $BOT keeps only the token the wallet entry $ENTRY holds" >&2
    exit 0
  fi
  fj_mint "$_ab" "$BOT" "gitsyncmarks-$(date -u +%Y%m%dT%H%M%SZ)" '["write:repository","read:user"]' "$BOT" \
    || { echo "forgejo-tf: minting the $BOT token failed (does the user exist? apply first)" >&2; exit 1; }
  _new_id=$FJ_TOKEN_ID
  (umask 077; printf '%s' "$FJ_TOKEN" > "$_tmp/bot-token"; printf 'header = "Authorization: token %s"\n' "$FJ_TOKEN" > "$_tmp/bot-hdr")
  FJ_TOKEN=""
  _fail() { echo "forgejo-tf: $1 — revoking the new token $_new_id" >&2
            fj_revoke "$_ab" "$BOT" "$_new_id" "$BOT" || true; exit 1; }
  _c=$(curl -s -o "$_tmp/list" -w '%{http_code}' -K "$_tmp/bot-hdr" "$API/repos/search?limit=50")
  _n=$(jq '.data | length' "$_tmp/list" 2>/dev/null) || _n=0
  [ "$_c" = 200 ] && [ "$_n" -gt 0 ] || _fail "new token sees no repo (HTTP $_c, $_n seen) — is the bot_access grant applied?"
  _c=$(curl -s -o /dev/null -w '%{http_code}' -K "$_tmp/bot-hdr" "$API/repos/$PRIV_REPO")
  [ "$_c" = 404 ] || _fail "new token got HTTP $_c reading $PRIV_REPO, expected 404 — the bot reaches more than its grant"
  _c=$(curl -s -o /dev/null -w '%{http_code}' -K "$_tmp/bot-hdr" -H 'Content-Type: application/json' -X POST \
       "$API/user/repos" -d '{"name":"forgejo-tf-probe-must-fail","private":true}')
  if [ "$_c" = 201 ]; then  # the probe must never leave a repo behind
    curl -fsS -o /dev/null -X DELETE -K "$_ab" "$API/repos/$BOT/forgejo-tf-probe-must-fail" || true
  fi
  [ "$_c" = 403 ] || _fail "new token got HTTP $_c on repo create, expected 403"
  { cat "$_tmp/bot-token"; echo; } | fj_wallet_set "$ENTRY" || _fail "wallet write failed"
  [ "$(fj_wallet_get "$ENTRY" | tail -c 9 | tr -d '\n')" = "$(tail -c 8 "$_tmp/bot-token")" ] || _fail "wallet read-back does not match"
  echo "forgejo-tf: $BOT token $_new_id is in the wallet entry $ENTRY ($_n repo(s) visible, other repos 404, create 403)" >&2
  echo "forgejo-tf: paste it into the GitSyncMarks extension on every device, then: devbox run forgejo-tofu rotate-gitsyncmarks-token --revoke-older" >&2
  exit 0
fi

# Every tofu run also sweeps the scoped jails' leftover tokens (older than 72 h): the bound on a
# token whose jail died without its launcher's trap and whose scope is not launched again.
case "${1:-}" in
  plan | apply) sh "$ROOT/scripts/forgejo-jail-token.sh" sweep-all || echo "forgejo-tf: ⚠ jail-token sweep failed (not blocking)" >&2 ;;
esac

# ── the private repo list: fetched (or copied from the override) before tofu runs ────────────────
(umask 077; mkdir -p "$DIR/.private")
rm -f "$PRIV_FILE"
if [ -n "${FORGEJO_PRIVATE_REPOS_FILE:-}" ]; then
  (umask 077; cp -- "$FORGEJO_PRIVATE_REPOS_FILE" "$PRIV_FILE") \
    || { echo "forgejo-tf: REFUSED — cannot read FORGEJO_PRIVATE_REPOS_FILE=$FORGEJO_PRIVATE_REPOS_FILE" >&2; exit 1; }
  echo "forgejo-tf: private repo list from the LOCAL file $FORGEJO_PRIVATE_REPOS_FILE (not from Forgejo)" >&2
else
  (umask 077; printf 'header = "Authorization: token %s"\n' "$FORGEJO_API_TOKEN" > "$_tmp/owner-hdr")
  (umask 077; curl -fsS --max-time 60 -K "$_tmp/owner-hdr" -o "$PRIV_FILE" "$API/repos/$PRIV_REPO/raw/$PRIV_PATH") \
    || { rm -f "$PRIV_FILE"
         echo "forgejo-tf: REFUSED — could not fetch $PRIV_PATH from $PRIV_REPO (default branch) on $FORGEJO_HOST." >&2
         echo "forgejo-tf: tofu is not run without the private repo list; FORGEJO_PRIVATE_REPOS_FILE=<local copy> overrides." >&2
         exit 1; }
  echo "forgejo-tf: private repo list fetched from $PRIV_REPO ($PRIV_PATH)" >&2
fi
[ -s "$PRIV_FILE" ] || { echo "forgejo-tf: REFUSED — the private repo list is empty" >&2; exit 1; }

# Encrypted Garage state (docs/tofu-state.md): per-root env, then init — the same two lines as
# scripts/github-tf.sh; a bare `tofu init` has no S3 credential and dies first.
TOFU_STATE_ROOT_DIR="$DIR" . "$ROOT/scripts/tofu-state-env.sh" || exit 1
tofu -chdir="$DIR" init -input=false >&2
echo "forgejo-tf: tofu -chdir=tofu/forgejo $*" >&2
# Not exec: the EXIT trap must run to revoke the run tokens.
tofu -chdir="$DIR" "$@"
