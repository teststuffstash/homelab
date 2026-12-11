#!/bin/sh
# devbox forgejo-tofu wrapper — assemble everything `tofu -chdir=tofu/forgejo` needs, then run tofu.
# Unlike tofu/github, this root runs FROM THE JAIL (tofu/forgejo/README.md, ADR-173). One command:
#
#     devbox run forgejo-tofu plan          # or: apply / state list / <any tofu subcommand + args>
#
# Credential: the owner identity (`rasmus`) — but NOT the wallet's `forgejo-api-token`, which has no
# organization scope (it is the repo-scoped token github-secrets-sync.sh uses). Each run mints a
# short-lived token with exactly the scopes this root needs (write:organization, write:repository,
# read:user) under basic auth from the wallet's `forgejo-rasmus-password`, and revokes it on exit.
# A run killed before its trap fired leaves a `forgejo-tf-*` token behind; the next run sweeps it.
# The password and the token never reach argv: curl reads them from 0600 files.
#
# A SECOND identity serves only the `forgejo.admin` provider alias (users.tf — creating a user needs
# an instance admin): the chart admin `forgejo_admin`, password read from the k8s Secret
# forgejo/forgejo-admin-creds with the jail kubeconfig; same per-run token, scopes write:admin read:user.
#
#     devbox run forgejo-tofu rotate-mirror-token   # the github-mirror bot's push token → Infisical
#                                                   # (no tofu; see that block below — re-run = rotate)
#
# Overrides: FORGEJO_HOST (default https://forgejo.teststuff.net), FORGEJO_TF_USER (default rasmus),
# a pre-set FORGEJO_API_TOKEN (skips the mint — you own its lifecycle), FORGEJO_TF_ALLOW_STALE=1.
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

FORGEJO_HOST="${FORGEJO_HOST:-https://forgejo.teststuff.net}"
FJ_USER="${FORGEJO_TF_USER:-rasmus}"
API="$FORGEJO_HOST/api/v1"
export FORGEJO_HOST

_tmp=$(umask 077; mktemp -d)
_revoke=""   # "<basic-file> <user> <id>" lines: every run token, revoked on exit
cleanup() {
  printf '%s' "$_revoke" | while read -r _b _u _i; do
    [ -n "$_i" ] || continue
    curl -fsS -o /dev/null -X DELETE -K "$_b" "$API/users/$_u/tokens/$_i" \
      && echo "forgejo-tf: revoked run token $_i ($_u)" >&2 \
      || echo "forgejo-tf: ⚠ could not revoke run token $_i ($_u) — the next run sweeps it" >&2
  done
  rm -rf "$_tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

if command -v kubectl >/dev/null 2>&1; then _kc() { kubectl --kubeconfig "$ROOT/tofu/kubeconfig" "$@"; }
else _kc() { devbox run --quiet -- kubectl --kubeconfig "$ROOT/tofu/kubeconfig" "$@"; }; fi

# write_basic <file> <user> <password>: a curl config file, `user = "name:password"` (quotes and
# backslashes escaped) — the password never reaches argv.
write_basic() {
  printf 'user = "%s:%s"\n' "$2" "$(printf '%s' "$3" | sed 's/\\/\\\\/g; s/"/\\"/g')" > "$1"
}

# mint_run_token <basic-file> <user> <scopes-json> → sets _minted; sweeps the user's leftover
# forgejo-tf-* tokens first and queues the new one for revocation on exit.
mint_run_token() {
  for _id in $(curl -fsS -K "$1" "$API/users/$2/tokens?limit=50" \
               | jq -r '.[] | select(.name | startswith("forgejo-tf-")) | .id'); do
    curl -fsS -o /dev/null -X DELETE -K "$1" "$API/users/$2/tokens/$_id" \
      && echo "forgejo-tf: swept stale run token $_id ($2)" >&2
  done
  _resp=$(curl -fsS -K "$1" -H 'Content-Type: application/json' -X POST "$API/users/$2/tokens" \
          -d "{\"name\":\"forgejo-tf-$(date -u +%Y%m%dT%H%M%SZ)-$$\",\"scopes\":$3}") \
    || { echo "forgejo-tf: minting the run token failed (basic auth as $2)" >&2; exit 1; }
  _id=$(printf '%s' "$_resp" | jq -r .id)
  _minted=$(printf '%s' "$_resp" | jq -r .sha1)
  unset _resp
  [ -n "$_minted" ] && [ "$_minted" != null ] || { echo "forgejo-tf: mint returned no token ($2)" >&2; exit 1; }
  _revoke="$_revoke$1 $2 $_id
"
  echo "forgejo-tf: minted run token $_id ($2, revoked on exit)" >&2
}

# ── the owner identity: everything except the user resource ──────────────────────────────────
if [ -z "${FORGEJO_API_TOKEN:-}" ]; then
  _kd=""
  for _d in "${KP_DIR:-}" "$HOME/.claude/homelab-keepass" "$HOME/Projects/.claude-data/homelab-keepass"; do
    [ -n "$_d" ] && [ -f "$_d/homelab.kdbx" ] && _kd="$_d" && break
  done
  [ -n "$_kd" ] || { echo "forgejo-tf: no KeePass wallet found (KP_DIR / ~/.claude/homelab-keepass)" >&2; exit 1; }
  if command -v keepassxc-cli >/dev/null 2>&1; then _kp() { keepassxc-cli "$@"; }
  else export DEVBOX_QUIET=1 NIX_CONFIG="${NIX_CONFIG:-experimental-features = nix-command flakes}"; _kp() { devbox run --quiet -- keepassxc-cli "$@"; }; fi
  _pw=$(_kp show -q --no-password -k "$_kd/homelab.keyx" -a Password "$_kd/homelab.kdbx" forgejo-rasmus-password 2>/dev/null) || _pw=""
  [ -n "$_pw" ] || { echo "forgejo-tf: wallet entry forgejo-rasmus-password unreadable" >&2; exit 1; }
  write_basic "$_tmp/basic" "$FJ_USER" "$_pw"; unset _pw
  mint_run_token "$_tmp/basic" "$FJ_USER" '["write:organization","write:repository","read:user"]'
  FORGEJO_API_TOKEN=$_minted
fi
export FORGEJO_API_TOKEN

# ── the instance admin: ONLY the `forgejo.admin` provider alias (users.tf) and the bot-token mint ──
# Creating a user needs an instance admin and `rasmus` is not one. The admin is the chart's
# `forgejo_admin`, whose password is the main root's random_password, delivered as the k8s Secret
# forgejo/forgejo-admin-creds (tofu/forgejo.tf); the jail reads it with its kubeconfig. Same
# per-run token pattern, scopes `write:admin read:user`.
_ab=""
if [ -z "${TF_VAR_forgejo_admin_token:-}" ] || [ "${1:-}" = rotate-mirror-token ]; then
  _au=$(_kc -n forgejo get secret forgejo-admin-creds -o jsonpath='{.data.username}' 2>/dev/null | base64 -d) || _au=""
  _ap=$(_kc -n forgejo get secret forgejo-admin-creds -o jsonpath='{.data.password}' 2>/dev/null | base64 -d) || _ap=""
  [ -n "$_au" ] && [ -n "$_ap" ] || { echo "forgejo-tf: Secret forgejo/forgejo-admin-creds unreadable (kubeconfig?)" >&2; exit 1; }
  _ab="$_tmp/admin-basic"; write_basic "$_ab" "$_au" "$_ap"; unset _ap
fi
if [ -z "${TF_VAR_forgejo_admin_token:-}" ] && [ "${1:-}" != rotate-mirror-token ]; then
  mint_run_token "$_ab" "$_au" '["write:admin","read:user"]'
  TF_VAR_forgejo_admin_token=$_minted
fi
export TF_VAR_forgejo_admin_token
unset _minted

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

# Encrypted Garage state (docs/tofu-state.md): per-root env, then init — the same two lines as
# scripts/github-tf.sh; a bare `tofu init` has no S3 credential and dies first.
TOFU_STATE_ROOT_DIR="$DIR" . "$ROOT/scripts/tofu-state-env.sh" || exit 1
tofu -chdir="$DIR" init -input=false >&2
echo "forgejo-tf: tofu -chdir=tofu/forgejo $*" >&2
# Not exec: the EXIT trap must run to revoke the run tokens.
tofu -chdir="$DIR" "$@"
