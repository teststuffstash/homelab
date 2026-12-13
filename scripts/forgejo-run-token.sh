# shellcheck shell=sh
# forgejo-run-token.sh — SOURCED library (POSIX sh; dash and bash): short-lived Forgejo API tokens,
# minted under basic auth for one run and revoked when the run ends. There is no long-lived
# Forgejo API token for scripts any more: the wallet's `forgejo-rasmus-password` (the owner) and
# the k8s Secret forgejo/forgejo-admin-creds (the chart admin) are the two roots, and every
# script run mints exactly the scopes it needs (docs/secrets.md §Forgejo access).
#
# Callers: scripts/forgejo-tf.sh (the tofu/forgejo root), scripts/github-secrets-sync.sh (the
# `forgejo:` rows).
#
#   . scripts/forgejo-run-token.sh
#   fj_tmp=$(fj_tmpdir) || exit 1
#   cleanup() { trap '' INT TERM HUP; fj_revoke_queued; rm -rf "$fj_tmp"; }   # signals ignored while it runs
#   trap cleanup EXIT; trap 'exit 130' INT TERM HUP                         # HUP: dash skips EXIT on an untrapped one
#   fj_owner_basic "$fj_tmp/basic" rasmus                       # wallet → 0600 curl config
#   fj_mint_run_token "$fj_tmp/basic" rasmus forgejo-sync- '["write:repository"]'
#   … use "$FJ_TOKEN" (write it to a 0600 header file; never argv) …
#
# Rules this file keeps: a password or a token never reaches argv or a log line (curl reads them
# from 0600 files, `printf` is a shell builtin); every minted token is queued for revocation; a
# name that goes into a URL is checked against fj_name_ok first.
#
# What outlives a run that is killed without its trap (kill -9, OOM): its token and its 0700
# temp directory with the basic-auth file. The token is revoked by the tool's next run once it
# is older than FJ_SWEEP_AGE; fj_tmpdir removes such directories once they are a day old.
#
# Reads: FORGEJO_HOST (default https://forgejo.teststuff.net; https only), KP_DIR (wallet dir
#        override), FJ_SWEEP_AGE (seconds; fj_mint_run_token leaves younger leftovers alone —
#        default 0 = sweep all, for a tool that never runs twice at once).
# Sets:  FJ_API, FJ_TOKEN, FJ_TOKEN_ID, FJ_REVOKE (the queue), FJ_ADMIN_USER.

: "${FORGEJO_HOST:=https://forgejo.teststuff.net}"
case "$FORGEJO_HOST" in
  https://*[!A-Za-z0-9.:/_-]* | https://)
    echo "forgejo-run-token: FORGEJO_HOST has characters outside a plain https URL" >&2
    return 2
    ;;
  https://*) ;;
  *)
    # The owner's and the admin's passwords travel to this host under basic auth.
    echo "forgejo-run-token: FORGEJO_HOST must be https:// (got a different scheme)" >&2
    return 2
    ;;
esac
FJ_API="${FORGEJO_HOST%/}/api/v1"
FJ_REVOKE="" # "<user> <id> <sudo|-> <basic-file>" lines (the path last: it may hold spaces)
FJ_TOKEN=""
FJ_TOKEN_ID=""
FJ_ADMIN_USER=""

# fj_name_ok <string>: a user login, a token-name prefix or a scope name that is safe in a URL
# path, a header value and a jq string — letters, digits, dot, dash, underscore; no leading dash.
fj_name_ok() {
  case "$1" in
    "" | . | .. | -* | *[!A-Za-z0-9._-]*) return 1 ;;
    *) return 0 ;;
  esac
}

# fj_write_basic <file> <user> <password>: a curl config file `user = "name:password"` (0600;
# quotes and backslashes escaped).
fj_write_basic() {
  fj_name_ok "$2" || {
    echo "forgejo-run-token: refusing a user name outside [A-Za-z0-9._-] for basic auth" >&2
    return 2
  }
  (
    umask 077
    printf 'user = "%s:%s"\n' "$2" "$(printf '%s' "$3" | sed 's/\\/\\\\/g; s/"/\\"/g')" >"$1"
  )
}

# fj_tmpdir: a fresh 0700 directory for this run's basic-auth and header files, on stdout. Also
# removes this user's `forgejo-run.*` directories older than a day — what a run killed without
# its trap left behind.
fj_tmpdir() {
  find "${TMPDIR:-/tmp}" -maxdepth 1 -type d -user "$(id -u)" -name 'forgejo-run.*' -mmin +1440 \
    -exec rm -rf {} + 2>/dev/null || true
  (
    umask 077
    mktemp -d "${TMPDIR:-/tmp}/forgejo-run.XXXXXXXX"
  )
}

# fj_wallet_get <entry>: the entry's Password on stdout; non-zero when the wallet or the entry is
# unreadable. The caller captures it in a variable — never echo it.
fj_wallet_get() {
  _fj_kd=""
  for _fj_d in "${KP_DIR:-}" "$HOME/.claude/homelab-keepass" "$HOME/Projects/.claude-data/homelab-keepass"; do
    [ -n "$_fj_d" ] && [ -f "$_fj_d/homelab.kdbx" ] && _fj_kd="$_fj_d" && break
  done
  [ -n "$_fj_kd" ] || {
    echo "forgejo-run-token: no KeePass wallet found (KP_DIR / ~/.claude/homelab-keepass)" >&2
    return 1
  }
  if command -v keepassxc-cli >/dev/null 2>&1; then
    keepassxc-cli show -q --no-password -k "$_fj_kd/homelab.keyx" -a Password "$_fj_kd/homelab.kdbx" "$1" 2>/dev/null
  else
    DEVBOX_QUIET=1 NIX_CONFIG="${NIX_CONFIG:-experimental-features = nix-command flakes}" \
      devbox run --quiet -- keepassxc-cli show -q --no-password -k "$_fj_kd/homelab.keyx" -a Password "$_fj_kd/homelab.kdbx" "$1" 2>/dev/null
  fi
}

# fj_wallet_set <entry>: write the value on STDIN (one line) as the entry's Password — the entry
# is created when missing, updated otherwise. Read back by the caller, never echoed here.
fj_wallet_set() {
  fj_name_ok "$1" || return 2
  _fj_kd=""
  for _fj_d in "${KP_DIR:-}" "$HOME/.claude/homelab-keepass" "$HOME/Projects/.claude-data/homelab-keepass"; do
    [ -n "$_fj_d" ] && [ -f "$_fj_d/homelab.kdbx" ] && _fj_kd="$_fj_d" && break
  done
  [ -n "$_fj_kd" ] || {
    echo "forgejo-run-token: no KeePass wallet found (KP_DIR / ~/.claude/homelab-keepass)" >&2
    return 1
  }
  if command -v keepassxc-cli >/dev/null 2>&1; then
    _fj_kp() { keepassxc-cli "$@"; }
  else
    _fj_kp() { DEVBOX_QUIET=1 NIX_CONFIG="${NIX_CONFIG:-experimental-features = nix-command flakes}" devbox run --quiet -- keepassxc-cli "$@"; }
  fi
  if _fj_kp show -q --no-password -k "$_fj_kd/homelab.keyx" "$_fj_kd/homelab.kdbx" "$1" >/dev/null 2>&1 </dev/null; then
    _fj_kp edit -q --no-password -k "$_fj_kd/homelab.keyx" -p "$_fj_kd/homelab.kdbx" "$1" >/dev/null
  else
    _fj_kp add -q --no-password -k "$_fj_kd/homelab.keyx" -p "$_fj_kd/homelab.kdbx" "$1" >/dev/null
  fi
}

# fj_owner_basic <file> [user]: the owner identity's basic-auth file, password from the wallet's
# `forgejo-rasmus-password`.
fj_owner_basic() {
  _fj_pw=$(fj_wallet_get forgejo-rasmus-password) || _fj_pw=""
  [ -n "$_fj_pw" ] || {
    echo "forgejo-run-token: wallet entry forgejo-rasmus-password unreadable" >&2
    return 1
  }
  fj_write_basic "$1" "${2:-rasmus}" "$_fj_pw"
  unset _fj_pw
}

# fj_admin_basic <file> <kubeconfig>: the chart admin's basic-auth file, from the k8s Secret
# forgejo/forgejo-admin-creds (tofu/forgejo.tf). Sets FJ_ADMIN_USER.
fj_admin_basic() {
  if command -v kubectl >/dev/null 2>&1; then
    _fj_kc() { kubectl --kubeconfig "$_fj_kcfg" "$@"; }
  else
    _fj_kc() { devbox run --quiet -- kubectl --kubeconfig "$_fj_kcfg" "$@"; }
  fi
  _fj_kcfg=$2
  FJ_ADMIN_USER=$(_fj_kc -n forgejo get secret forgejo-admin-creds -o jsonpath='{.data.username}' 2>/dev/null | base64 -d) || FJ_ADMIN_USER=""
  _fj_pw=$(_fj_kc -n forgejo get secret forgejo-admin-creds -o jsonpath='{.data.password}' 2>/dev/null | base64 -d) || _fj_pw=""
  [ -n "$FJ_ADMIN_USER" ] && [ -n "$_fj_pw" ] || {
    echo "forgejo-run-token: Secret forgejo/forgejo-admin-creds unreadable (kubeconfig $2?)" >&2
    return 1
  }
  fj_write_basic "$1" "$FJ_ADMIN_USER" "$_fj_pw"
  unset _fj_pw
}

# _fj_curl <basic-file> <sudo|-> <curl args…>: curl under basic auth, as <sudo> when given (an
# instance admin acting for another user).
_fj_curl() {
  _fj_b=$1
  _fj_s=$2
  shift 2
  if [ "$_fj_s" = - ] || [ -z "$_fj_s" ]; then
    curl -fsS --max-time 60 -K "$_fj_b" "$@"
  elif ! fj_name_ok "$_fj_s"; then
    echo "forgejo-run-token: refusing a Sudo user outside [A-Za-z0-9._-]" >&2
    return 2
  else
    curl -fsS --max-time 60 -K "$_fj_b" -H "Sudo: $_fj_s" "$@"
  fi
}

# fj_list_tokens <basic-file> <user> [sudo]: the user's tokens as JSON (names, ids, scopes, last
# eight — never a value).
fj_list_tokens() {
  fj_name_ok "$2" || return 2
  _fj_pg=1
  _fj_all='[]'
  while [ "$_fj_pg" -le 20 ]; do
    _fj_one=$(_fj_curl "$1" "${3:--}" "$FJ_API/users/$2/tokens?limit=50&page=$_fj_pg") || return 1
    [ "$(printf '%s' "$_fj_one" | jq 'length')" -gt 0 ] 2>/dev/null || break
    _fj_all=$(printf '%s\n%s' "$_fj_all" "$_fj_one" | jq -c -s 'add | map({id, name, scopes, token_last_eight})') || return 1
    _fj_pg=$((_fj_pg + 1))
  done
  printf '%s\n' "$_fj_all"
}

# fj_revoke <basic-file> <user> <id> [sudo]
fj_revoke() {
  fj_name_ok "$2" || return 2
  case "$3" in "" | *[!0-9]*) return 2 ;; esac
  _fj_curl "$1" "${4:--}" -o /dev/null -X DELETE "$FJ_API/users/$2/tokens/$3"
}

# fj_sweep <basic-file> <user> <name-prefix> <min-age-seconds> [sudo]: revoke the user's tokens
# whose name starts with the prefix and whose name stamp (the 16 characters after the prefix,
# YYYYmmddTHHMMSSZ) is older than min-age. 0 = every one of them (a tool with one run at a time);
# a tool that may run twice at once passes an age no live run reaches.
fj_sweep() {
  if ! fj_name_ok "$2" || ! fj_name_ok "$3"; then return 2; fi
  case "$4" in "" | *[!0-9]*) return 2 ;; esac
  _fj_cut=$(date -u -d "@$(($(date -u +%s) - $4))" +%Y%m%dT%H%M%SZ) || return 1
  _fj_list=$(fj_list_tokens "$1" "$2" "${5:--}") || {
    echo "forgejo-run-token: ⚠ could not list $2's tokens — leftovers not swept this run" >&2
    return 0
  }
  for _fj_id in $(printf '%s' "$_fj_list" |
    jq -r --arg p "$3" --arg cut "$_fj_cut" --argjson all "$([ "$4" = 0 ] && echo true || echo false)" \
      '.[] | select(.name | startswith($p)) | select($all or ((.name | ltrimstr($p) | .[0:16]) < $cut)) | .id'); do
    # A failed revoke (already gone, a transient 5xx) never blocks the run: the next one retries.
    if fj_revoke "$1" "$2" "$_fj_id" "${5:--}" 2>/dev/null; then
      echo "forgejo-run-token: swept leftover token $_fj_id ($2, $3*)" >&2
    else
      echo "forgejo-run-token: ⚠ could not sweep leftover token $_fj_id ($2) — the next run retries" >&2
    fi
  done
  return 0
}

# fj_mint <basic-file> <user> <token-name> <scopes-json> [sudo] → FJ_TOKEN, FJ_TOKEN_ID.
# Does NOT queue the token: the caller owns its lifetime (fj_mint_run_token is the queued form).
fj_mint() {
  if ! fj_name_ok "$2" || ! fj_name_ok "$3"; then
    echo "forgejo-run-token: refusing user/token name outside [A-Za-z0-9._-]" >&2
    return 2
  fi
  FJ_TOKEN=""
  FJ_TOKEN_ID=""
  printf '%s' "$4" | jq -e 'type == "array" and length > 0 and all(.[]; type == "string" and test("^[a-z]+:[a-z]+$"))' >/dev/null 2>&1 || {
    echo "forgejo-run-token: scopes must be a JSON array of \"<read|write>:<area>\" strings" >&2
    return 2
  }
  _fj_resp=$(_fj_curl "$1" "${5:--}" -H 'Content-Type: application/json' -X POST "$FJ_API/users/$2/tokens" \
    -d "{\"name\":\"$3\",\"scopes\":$4}") || {
    echo "forgejo-run-token: minting a token for $2 failed (basic auth, or the user does not exist)" >&2
    return 1
  }
  FJ_TOKEN_ID=$(printf '%s' "$_fj_resp" | jq -r .id)
  FJ_TOKEN=$(printf '%s' "$_fj_resp" | jq -r .sha1)
  unset _fj_resp
  [ -n "$FJ_TOKEN" ] && [ "$FJ_TOKEN" != null ] || {
    echo "forgejo-run-token: mint returned no token ($2)" >&2
    return 1
  }
}

# fj_mint_run_token <basic-file> <user> <name-prefix> <scopes-json> [sudo]: sweep the user's
# leftover <prefix>* tokens older than FJ_SWEEP_AGE seconds (a younger one may be a live run of
# the same tool elsewhere), mint `<prefix><UTC stamp>-<pid>`, queue it for fj_revoke_queued.
fj_mint_run_token() {
  fj_sweep "$1" "$2" "$3" "${FJ_SWEEP_AGE:-0}" "${5:--}" || return 1
  fj_mint "$1" "$2" "$3$(date -u +%Y%m%dT%H%M%SZ)-$$" "$4" "${5:--}" || return 1
  FJ_REVOKE="$FJ_REVOKE$2 $FJ_TOKEN_ID ${5:--} $1
"
  echo "forgejo-run-token: minted run token $FJ_TOKEN_ID ($2, revoked on exit)" >&2
}

# fj_revoke_queued: revoke every queued token — call it from the EXIT trap, BEFORE removing the
# directory that holds the basic-auth files.
fj_revoke_queued() {
  printf '%s' "$FJ_REVOKE" | while read -r _fj_qu _fj_qi _fj_qs _fj_qb; do
    [ -n "$_fj_qi" ] || continue
    if fj_revoke "$_fj_qb" "$_fj_qu" "$_fj_qi" "$_fj_qs"; then
      echo "forgejo-run-token: revoked run token $_fj_qi ($_fj_qu)" >&2
    else
      echo "forgejo-run-token: ⚠ could not revoke run token $_fj_qi ($_fj_qu) — the next run sweeps it" >&2
    fi
  done
  FJ_REVOKE=""
}
