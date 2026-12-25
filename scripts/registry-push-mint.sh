#!/usr/bin/env bash
# registry-push-mint.sh — mint (or rotate) ONE push user of the first-party registry
# (registry.teststuff.net, ADR-121): a fresh random token and its htpasswd line, written to
# Infisical as the user's two keys. Who may write where is nginx's decision
# (argocd/resources/registry/registry.yaml); which key feeds which file is
# argocd/resources/registry/htpasswd-externalsecret.yaml.
#
#     devbox run registry-push-mint -- <user>             # mint, write both Infisical keys
#     devbox run registry-push-mint -- <user> --dry-run   # everything except the writes
#     bash scripts/registry-push-mint.sh --users          # the user names this verb accepts
#
# A mint REPLACES the user's credential: nginx takes the new line at the next ESO refresh (≤1h,
# or `kubectl -n registry annotate externalsecret registry-htpasswd force-sync=$(date +%s)
# --overwrite`), and every copy of the old token is dead from then on. After a mint, re-run
# `devbox run github-secrets-sync` so the pushers' CI secrets follow.
#
# Reproducible on purpose (the scripts/make-client-p12.sh rule): openssl is the devbox-PINNED
# binary, called by absolute path, with an EXPLICIT algorithm (apr1, which nginx verifies itself
# on any libc) and never interactive — the token reaches it on stdin. Neither value is printed,
# put in argv or written to disk here; each goes to scripts/infisical-secret.sh on stdin (`KEY=-`),
# which reads it back from Infisical and compares.
#
# The htpasswd line is written FIRST. If the token write then fails, Infisical holds a line whose
# token nobody has: nothing can push as that user until the verb is run again. That is the safe
# half to be left with — the reverse order would hand a token to the sync that nginx refuses.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OPENSSL="$REPO/.devbox/nix/profile/default/bin/openssl"
# The writer, replaceable for scripts/registry-auth-test.sh (it gets `KEY=-` and the value on stdin).
WRITER="${REGISTRY_PUSH_MINT_WRITER:-$REPO/scripts/infisical-secret.sh}"

# THE USERS — the names nginx has a file for. key_suffix <user> prints the Infisical key suffix
# (REGISTRY_PUSH_HTPASSWD<suffix>, REGISTRY_PUSH_TOKEN<suffix>); an unknown name is refused.
USERS="releaser games kindergarten school cad teststuff-site oracle-fleet idp-system idp-standards tara-reference"
key_suffix() {
  case "$1" in
    releaser) echo "" ;;
    games) echo _GAMES ;;
    kindergarten) echo _KINDERGARTEN ;;
    school) echo _SCHOOL ;;
    cad) echo _CAD ;;
    teststuff-site) echo _TESTSTUFF_SITE ;;
    oracle-fleet) echo _ORACLE_FLEET ;;
    idp-system) echo _IDP_SYSTEM ;;
    idp-standards) echo _IDP_STANDARDS ;;
    tara-reference) echo _TARA_REFERENCE ;;
    *) return 1 ;;
  esac
}
usage() { echo "usage: $0 <user> [--dry-run] | --users     (users: $USERS)" >&2; exit 2; }

# htpasswd_line <user> [salt] — the token on stdin, `<user>:$apr1$<salt>$<hash>` on stdout.
htpasswd_line() {
  local hash
  hash="$("$OPENSSL" passwd -apr1 ${2:+-salt "$2"} -stdin)"
  [[ "$hash" =~ ^\$apr1\$[./0-9A-Za-z]{1,8}\$[./0-9A-Za-z]{22}$ ]] \
    || { echo "registry-push-mint: openssl did not return an apr1 hash" >&2; return 1; }
  printf '%s:%s\n' "$1" "$hash"
}

USER_NAME=""; DRY=0; LINE_ONLY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --users) printf '%s\n' $USERS; exit 0 ;;
    --dry-run) DRY=1 ;;
    # The line for a token given on stdin, and nothing else — how the test builds the htpasswd
    # files it runs nginx against, so the format nginx is proven to accept is this verb's own.
    --htpasswd-line) LINE_ONLY=1 ;;
    -*) usage ;;
    *) [ -z "$USER_NAME" ] || usage; USER_NAME="$1" ;;
  esac
  shift
done
[ -n "$USER_NAME" ] || usage
SUFFIX="$(key_suffix "$USER_NAME")" || { echo "registry-push-mint: unknown user '$USER_NAME' (users: $USERS)" >&2; exit 2; }
[ -x "$OPENSSL" ] || { echo "pinned openssl missing ($OPENSSL) — run: devbox install" >&2; exit 1; }

if [ "$LINE_ONLY" = 1 ]; then htpasswd_line "$USER_NAME"; exit; fi

K_LINE="REGISTRY_PUSH_HTPASSWD$SUFFIX"; K_TOKEN="REGISTRY_PUSH_TOKEN$SUFFIX"
# 24 random bytes as hex: 192 bits, and no character a shell, a URL or `user:password` can trip on.
TOKEN="$("$OPENSSL" rand -hex 24)"
[[ "$TOKEN" =~ ^[0-9a-f]{48}$ ]] || { echo "registry-push-mint: openssl rand did not return 48 hex characters" >&2; exit 1; }
LINE="$(printf '%s' "$TOKEN" | htpasswd_line "$USER_NAME")"
# Before anything is written: the line must verify the token. Recompute with the line's own salt.
SALT="$(cut -d'$' -f3 <<<"$LINE")"
[ "$(printf '%s' "$TOKEN" | htpasswd_line "$USER_NAME" "$SALT")" = "$LINE" ] \
  || { echo "registry-push-mint: the htpasswd line does not verify its own token — nothing written" >&2; exit 1; }

echo "openssl: $("$OPENSSL" version)"
if [ "$DRY" = 1 ]; then
  echo "registry-push-mint: DRY RUN for user '$USER_NAME' — nothing written"
  echo "  would write $K_LINE   (the htpasswd line, ${#LINE} chars)"
  echo "  would write $K_TOKEN   (the plain token, ${#TOKEN} chars)"
  exit 0
fi

printf '%s' "$LINE"  | bash "$WRITER" "$K_LINE=-"
printf '%s' "$TOKEN" | bash "$WRITER" "$K_TOKEN=-"
echo "registry-push-mint: user '$USER_NAME' minted ($K_LINE, $K_TOKEN)."
echo "  nginx takes it at the next ESO refresh (≤1h); then: devbox run github-secrets-sync"
