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
_tok_id=""
cleanup() {
  if [ -n "$_tok_id" ]; then
    curl -fsS -o /dev/null -X DELETE -K "$_tmp/basic" "$API/users/$FJ_USER/tokens/$_tok_id" \
      && echo "forgejo-tf: revoked run token $_tok_id" >&2 \
      || echo "forgejo-tf: ⚠ could not revoke run token $_tok_id — the next run sweeps it" >&2
  fi
  rm -rf "$_tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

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
  # curl config file: `user = "name:password"` (quotes/backslashes escaped) — never argv.
  printf 'user = "%s:%s"\n' "$FJ_USER" "$(printf '%s' "$_pw" | sed 's/\\/\\\\/g; s/"/\\"/g')" > "$_tmp/basic"
  unset _pw

  # Sweep tokens a killed run left behind.
  for _id in $(curl -fsS -K "$_tmp/basic" "$API/users/$FJ_USER/tokens?limit=50" \
               | jq -r '.[] | select(.name | startswith("forgejo-tf-")) | .id'); do
    curl -fsS -o /dev/null -X DELETE -K "$_tmp/basic" "$API/users/$FJ_USER/tokens/$_id" \
      && echo "forgejo-tf: swept stale run token $_id" >&2
  done

  _resp=$(curl -fsS -K "$_tmp/basic" -H 'Content-Type: application/json' -X POST "$API/users/$FJ_USER/tokens" \
          -d "{\"name\":\"forgejo-tf-$(date -u +%Y%m%dT%H%M%SZ)-$$\",\"scopes\":[\"write:organization\",\"write:repository\",\"read:user\"]}") \
    || { echo "forgejo-tf: minting the run token failed (basic auth as $FJ_USER)" >&2; exit 1; }
  _tok_id=$(printf '%s' "$_resp" | jq -r .id)
  FORGEJO_API_TOKEN=$(printf '%s' "$_resp" | jq -r .sha1)
  unset _resp
  [ -n "$FORGEJO_API_TOKEN" ] && [ "$FORGEJO_API_TOKEN" != null ] || { echo "forgejo-tf: mint returned no token" >&2; exit 1; }
  echo "forgejo-tf: minted run token $_tok_id (revoked on exit)" >&2
fi
export FORGEJO_API_TOKEN

# Encrypted Garage state (docs/tofu-state.md): per-root env, then init — the same two lines as
# scripts/github-tf.sh; a bare `tofu init` has no S3 credential and dies first.
TOFU_STATE_ROOT_DIR="$DIR" . "$ROOT/scripts/tofu-state-env.sh" || exit 1
tofu -chdir="$DIR" init -input=false >&2
echo "forgejo-tf: tofu -chdir=tofu/forgejo $*" >&2
# Not exec: the EXIT trap must run to revoke the run token.
tofu -chdir="$DIR" "$@"
