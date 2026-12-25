#!/usr/bin/env bash
# Decision table for the first-party registry's push auth (registry.teststuff.net, ADR-121): WHO
# may write WHERE. No cluster, no registry — the deployed nginx config
# (argocd/resources/registry/registry.yaml, ConfigMap registry-nginx) runs in a real nginx against
# a stub upstream, with htpasswd files rendered from the deployed ExternalSecret template
# (htpasswd-externalsecret.yaml) and lines made by the mint verb (scripts/registry-push-mint.sh).
#
#   devbox run registry-auth-test        (nginx comes from the devbox closure)
#
# THE CONTRACT every expected value below is computed from (not from the config):
#   - GET/HEAD: anonymous, everywhere — except the ping `GET /v2/`, which answers 401 + a Basic
#     challenge without an Authorization header and admits every known user with one.
#   - any other method on /v2/<path>: user `releaser` always; a scoped user only when <path>
#     starts with `<its name>/` after the path is normalised; nobody else.
# "Admitted" = the request reached the stub (its X-Stub header came back). "Refused" = nginx
# answered 401 itself and the stub never saw it.
#
# What is changed between the deployed bytes and the bytes nginx runs here: the listen port, the
# upstream port and the two /etc/nginx directories — each rewrite must hit, or the test fails.
set -uo pipefail

ROOT="${DEVBOX_PROJECT_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
CM="$ROOT/argocd/resources/registry/registry.yaml"
ES="$ROOT/argocd/resources/registry/htpasswd-externalsecret.yaml"
MINT="$ROOT/scripts/registry-push-mint.sh"
STUB="$ROOT/scripts/fixtures/registry-auth/stub-upstream.py"
TMP="$(mktemp -d)"
NGINX_PID=""; STUB_PID=""
cleanup() {
  [ -z "$NGINX_PID" ] || kill "$NGINX_PID" 2>/dev/null
  [ -z "$STUB_PID" ] || kill "$STUB_PID" 2>/dev/null
  wait 2>/dev/null
  rm -rf "$TMP"
}
trap cleanup EXIT
fails=0; n=0
ok()  { n=$((n + 1)); echo "  ok $*"; }
bad() { n=$((n + 1)); echo "  FAIL $*"; fails=$((fails + 1)); }
die() { echo "registry-auth-test: $*" >&2; exit 1; }

for tool in nginx yq curl python3; do command -v "$tool" >/dev/null || die "$tool not on PATH — run through devbox"; done

# ── 1. the user set: one list, three files that must agree ──────────────────────────────────
echo "user set"
mapfile -t USERS < <(bash "$MINT" --users)
[ "${#USERS[@]}" -ge 2 ] || die "the mint verb lists no users"
SCOPED=(); for u in "${USERS[@]}"; do [ "$u" = releaser ] || SCOPED+=("$u"); done
yq 'select(.kind == "ConfigMap" and .metadata.name == "registry-nginx") | .data["default.conf"]' "$CM" > "$TMP/default.conf.src"
yq 'select(.kind == "ConfigMap" and .metadata.name == "registry-nginx") | .data["registry-proxy.inc"]' "$CM" > "$TMP/proxy.inc.src"
[ -s "$TMP/default.conf.src" ] && [ -s "$TMP/proxy.inc.src" ] || die "ConfigMap registry-nginx: default.conf or registry-proxy.inc is empty"
want_prefixes="$(printf '%s\n' "${SCOPED[@]}" | sort)"
got_prefixes="$(sed -nE 's#^ *location \^~ /v2/([^ ]+)/ \{$#\1#p' "$TMP/default.conf.src" | sort)"
if [ "$got_prefixes" = "$want_prefixes" ]; then ok "nginx has one prefix location per scoped user"; else bad "nginx prefix locations [$(echo $got_prefixes)] != scoped users [$(echo $want_prefixes)]"; fi
want_files="$(printf '%s\n' "${SCOPED[@]}" htpasswd ping | sort)"
got_files="$(yq 'select(.metadata.name == "registry-htpasswd") | .spec.target.template.data | keys | .[]' "$ES" | sort)"
if [ "$got_files" = "$want_files" ]; then ok "the htpasswd Secret has one file per scoped user + htpasswd + ping"; else bad "htpasswd files [$(echo $got_files)] != [$(echo $want_files)]"; fi
# The shared proxy settings have ONE home: no proxy_* directive in a /v2/<name>/ location itself.
if awk '/location = \/v2\/ \{/ {ping=1} ping && /^      \}/ {ping=0; next} !ping && /^[^#]*proxy_/ {found=1} END {exit !found}' "$TMP/default.conf.src"; then
  bad "a proxy_* directive sits outside registry-proxy.inc and the ping location"
else ok "proxy settings live only in registry-proxy.inc (and the ping)"; fi

# ── 2. the mint verb ────────────────────────────────────────────────────────────────────────
echo "mint verb"
cat > "$TMP/writer.sh" <<'W'
#!/usr/bin/env bash
# stands in for scripts/infisical-secret.sh: record the key and the stdin value
[ $# -eq 1 ] || { echo "writer: want ONE argument, got $#" >&2; exit 9; }
case "$1" in *=-) ;; *) echo "writer: value not on stdin: $1" >&2; exit 9 ;; esac
cat > "$WRITER_DIR/${1%=-}"
echo "${1%=-}" >> "$WRITER_DIR/.order"
W
mkdir "$TMP/w"
out="$(REGISTRY_PUSH_MINT_WRITER="$TMP/writer.sh" WRITER_DIR="$TMP/w" bash "$MINT" nobody 2>&1)"; rc=$?
if [ "$rc" = 2 ] && [ -z "$(ls -A "$TMP/w")" ]; then ok "unknown user refused (exit 2), nothing written"; else bad "unknown user: exit $rc, wrote [$(ls -A "$TMP/w")]: $out"; fi
out="$(REGISTRY_PUSH_MINT_WRITER="$TMP/writer.sh" WRITER_DIR="$TMP/w" bash "$MINT" games --dry-run 2>&1)"; rc=$?
if [ "$rc" = 0 ] && [ -z "$(ls -A "$TMP/w")" ]; then ok "--dry-run exits 0 and calls no writer"; else bad "--dry-run: exit $rc, wrote [$(ls -A "$TMP/w")]: $out"; fi
if grep -qE '\$apr1\$|[0-9a-f]{48}' <<<"$out"; then bad "--dry-run printed a hash or a token"; else ok "--dry-run prints neither value"; fi
for u in "${USERS[@]}"; do
  rm -rf "$TMP/w"; mkdir "$TMP/w"
  out="$(REGISTRY_PUSH_MINT_WRITER="$TMP/writer.sh" WRITER_DIR="$TMP/w" bash "$MINT" "$u" 2>&1)"; rc=$?
  # the keys the ExternalSecrets read for this user — from the manifests, not from the verb
  k_line="$(U="line_${u//-/_}" yq 'select(.metadata.name == "registry-htpasswd") | .spec.data[] | select(.secretKey == strenv(U)) | .remoteRef.key' "$ES")"
  es_name="registry-push-token-$u"; [ "$u" = releaser ] && es_name="registry-push-token"
  k_tok="$(N="$es_name" yq 'select(.metadata.name == strenv(N)) | .spec.data[0].remoteRef.key' "$ES")"
  if [ "$rc" != 0 ] || [ -z "$k_line" ] || [ -z "$k_tok" ]; then bad "mint $u: exit $rc, manifest keys [$k_line] [$k_tok]: $out"; continue; fi
  if [ "$(cat "$TMP/w/.order")" != "$k_line"$'\n'"$k_tok" ]; then bad "mint $u: wrote [$(tr '\n' ' ' < "$TMP/w/.order")], the manifests read [$k_line $k_tok] (line first)"; continue; fi
  line="$(cat "$TMP/w/$k_line")"; tok="$(cat "$TMP/w/$k_tok")"
  salt="$(cut -d'$' -f3 <<<"$line")"
  # independent of the verb: the pinned openssl, the stored salt, the stored token
  again="$u:$(printf '%s' "$tok" | "$ROOT/.devbox/nix/profile/default/bin/openssl" passwd -apr1 -salt "$salt" -stdin)"
  if [ "${line%%:*}" = "$u" ] && [ "$line" = "$again" ] && [ ${#tok} -ge 32 ]; then ok "mint $u: $k_line verifies $k_tok"; else bad "mint $u: the stored line does not verify the stored token"; fi
  if grep -qF -e "$tok" -e "$line" <<<"$out"; then bad "mint $u printed a value"; fi
done

# ── 3. fixture credentials → the htpasswd directory, through the deployed template ──────────
declare -A TOKEN=()
mkdir "$TMP/lines" "$TMP/htpasswd"
for u in "${USERS[@]}"; do
  TOKEN[$u]="fixture-token-of-$u"
  printf '%s' "${TOKEN[$u]}" | bash "$MINT" --htpasswd-line "$u" > "$TMP/lines/line_${u//-/_}" || die "no htpasswd line for $u"
done
# The template's only construct is `{{ .line_<user> | trim }}` on a line of its own; anything
# else is a render this test cannot do, and it says so instead of guessing.
while read -r file; do
  F="$file" yq 'select(.metadata.name == "registry-htpasswd") | .spec.target.template.data[strenv(F)]' "$ES" > "$TMP/tpl"
  : > "$TMP/htpasswd/$file"
  while IFS= read -r tl; do
    [ -n "$tl" ] || continue
    if [[ "$tl" =~ ^\{\{\ \.(line_[a-z_]+)\ \|\ trim\ \}\}$ ]] && [ -s "$TMP/lines/${BASH_REMATCH[1]}" ]; then
      cat "$TMP/lines/${BASH_REMATCH[1]}" >> "$TMP/htpasswd/$file"
    else die "htpasswd template file '$file': cannot render line: $tl"; fi
  done < "$TMP/tpl"
done <<<"$got_files"

# ── 4. nginx on the deployed config ─────────────────────────────────────────────────────────
python3 "$STUB" "$TMP/stub.port" & STUB_PID=$!
PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
for _ in $(seq 1 100); do [ -s "$TMP/stub.port" ] && break; python3 -c 'import time; time.sleep(0.05)'; done
[ -s "$TMP/stub.port" ] || die "the stub upstream did not start"
SPORT="$(cat "$TMP/stub.port")"
mkdir "$TMP/conf.d" "$TMP/t"
# rewrite <file> <count|+> <from> <to> — a rewrite that does not hit the expected number of lines is a failure
rewrite() {
  local hits; hits="$(grep -cF -- "$3" "$1")"
  if [ "$2" = + ]; then [ "$hits" -ge 1 ]; else [ "$hits" = "$2" ]; fi || die "rewrite '$3' in $(basename "$1"): $hits hits, want $2"
  FROM="$3" TO="$4" python3 -c 'import os,sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace(os.environ["FROM"], os.environ["TO"]))' "$1"
}
cp "$TMP/default.conf.src" "$TMP/conf.d/default.conf"; cp "$TMP/proxy.inc.src" "$TMP/conf.d/registry-proxy.inc"
rewrite "$TMP/conf.d/default.conf" 1 "listen 5001;" "listen 127.0.0.1:$PORT;"
rewrite "$TMP/conf.d/default.conf" 1 "http://127.0.0.1:5000" "http://127.0.0.1:$SPORT"
rewrite "$TMP/conf.d/registry-proxy.inc" 1 "http://127.0.0.1:5000" "http://127.0.0.1:$SPORT"
rewrite "$TMP/conf.d/default.conf" + "/etc/nginx/conf.d/" "$TMP/conf.d/"
rewrite "$TMP/conf.d/default.conf" + "/etc/nginx/htpasswd/" "$TMP/htpasswd/"
if grep -q '/etc/nginx' "$TMP/conf.d/"*; then die "an /etc/nginx path survived the rewrite"; fi
# The image's nginx.conf, reduced to what matters here: conf.d/*.conf loaded at http level.
cat > "$TMP/nginx.conf" <<C
daemon off;
pid $TMP/nginx.pid;
error_log $TMP/error.log info;
events {}
http {
  access_log off;
  client_body_temp_path $TMP/t/body;
  proxy_temp_path $TMP/t/proxy;
  fastcgi_temp_path $TMP/t/fcgi;
  uwsgi_temp_path $TMP/t/uwsgi;
  scgi_temp_path $TMP/t/scgi;
  include $TMP/conf.d/*.conf;
}
C
start_nginx() {
  nginx -p "$TMP" -e "$TMP/error.log" -c "$TMP/nginx.conf" 2>"$TMP/nginx.stderr" & NGINX_PID=$!
  for _ in $(seq 1 100); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/healthz")" = 200 ] && return 0
    kill -0 "$NGINX_PID" 2>/dev/null || break
    python3 -c 'import time; time.sleep(0.05)'
  done
  cat "$TMP/nginx.stderr" "$TMP/error.log" >&2 2>/dev/null; die "nginx did not start on the deployed config"
}
stop_nginx() { kill "$NGINX_PID" 2>/dev/null; wait "$NGINX_PID" 2>/dev/null; NGINX_PID=""; }

# req <method> <path> [user] [password] → $CODE, $REACHED (yes|no), headers in $TMP/hdr, body in $TMP/body
req() {
  local auth=(); [ -z "${3:-}" ] || auth=(-u "$3:${4:-}")
  local how=(-X "$1" -o "$TMP/body"); [ "$1" != HEAD ] || how=(-I -o /dev/null)   # -X HEAD would wait for a body
  CODE="$(curl -s -m 20 --path-as-is "${how[@]}" -D "$TMP/hdr" -w '%{http_code}' ${auth[@]+"${auth[@]}"} "http://127.0.0.1:$PORT$2")"
  if grep -qi '^X-Stub: reached' "$TMP/hdr"; then REACHED=yes; else REACHED=no; fi
}
# expect <admit|refuse> <label> — after a req
expect() {
  if [ "$1" = admit ]; then
    if [ "$CODE" = 200 ] && [ "$REACHED" = yes ]; then ok "$2 → admitted"; else bad "$2: want admitted, got HTTP $CODE (reached upstream: $REACHED)"; fi
  else
    if [ "$CODE" = 401 ] && [ "$REACHED" = no ] && grep -qi '^WWW-Authenticate: Basic' "$TMP/hdr"; then ok "$2 → 401 + challenge"
    else bad "$2: want 401 + Basic challenge from nginx, got HTTP $CODE (reached upstream: $REACHED)"; fi
  fi
}
# may_write <user> <normalised path below /v2/> — THE CONTRACT (header), nothing read from the config
may_write() {
  [ "$1" = releaser ] && return 0
  local s; for s in "${SCOPED[@]}"; do [ "$1" = "$s" ] && [[ "$2" == "$s/"* ]] && return 0; done
  return 1
}

start_nginx
echo "nginx $(nginx -v 2>&1 | sed 's/.*nginx\///') on the deployed config, port $PORT → stub $SPORT"

# Image repositories: every scoped prefix, the real nested ones, the platform images, and names
# that only LOOK like a scoped prefix (longer, shorter, nested under another name).
REPOS=("${SCOPED[@]}" oracle-fleet/ert-corpus idp-system/tara-login agent-base agent-coordinator
       games-evil gamesx game school2 teststuff-site-x teststuff oracle-fleet-x oracle idp-system-x idp
       idp-standards-x idp-standard tara-reference/tara-login tara-reference-x tara evil/games)

echo "writes: every user × every repository (PUT manifest)"
for u in "${USERS[@]}"; do
  for r in "${REPOS[@]}"; do
    req PUT "/v2/$r/manifests/t" "$u" "${TOKEN[$u]}"
    if may_write "$u" "$r/manifests/t"; then expect admit "$u PUT /v2/$r/"; else expect refuse "$u PUT /v2/$r/"; fi
  done
done

echo "writes: every write method"
for m in POST PATCH PUT DELETE; do
  req "$m" "/v2/games/blobs/uploads/u1" games "${TOKEN[games]}";        expect admit  "games $m /v2/games/blobs/uploads/"
  req "$m" "/v2/school/blobs/uploads/u1" games "${TOKEN[games]}";       expect refuse "games $m /v2/school/blobs/uploads/"
  req "$m" "/v2/agent-base/blobs/uploads/u1" games "${TOKEN[games]}";   expect refuse "games $m /v2/agent-base/blobs/uploads/"
  req "$m" "/v2/agent-base/blobs/uploads/u1" releaser "${TOKEN[releaser]}"; expect admit "releaser $m /v2/agent-base/blobs/uploads/"
  req "$m" "/v2/games/manifests/t";                                     expect refuse "anonymous $m /v2/games/manifests/"
  req "$m" "/v2/agent-base/manifests/t";                                expect refuse "anonymous $m /v2/agent-base/manifests/"
done
req DELETE "/v2/oracle-fleet/ert-corpus/manifests/sha256:abc" oracle-fleet "${TOKEN[oracle-fleet]}"; expect admit "oracle-fleet DELETE /v2/oracle-fleet/ert-corpus/manifests/"
req DELETE "/v2/games/manifests/sha256:abc" oracle-fleet "${TOKEN[oracle-fleet]}";                   expect refuse "oracle-fleet DELETE /v2/games/manifests/"
req DELETE "/v2/agent-base/manifests/sha256:abc" oracle-fleet "${TOKEN[oracle-fleet]}";              expect refuse "oracle-fleet DELETE /v2/agent-base/manifests/"
# A cross-repository mount is a write to the TARGET only: `from` is read, and reads are anonymous.
req POST "/v2/games/blobs/uploads/?mount=sha256:abc&from=agent-base" games "${TOKEN[games]}";   expect admit  "games mount INTO games from agent-base"
req POST "/v2/agent-base/blobs/uploads/?mount=sha256:abc&from=games" games "${TOKEN[games]}";   expect refuse "games mount INTO agent-base from games"

echo "writes: wrong credentials"
req PUT "/v2/games/manifests/t" games "wrong";                      expect refuse "games, wrong password, PUT /v2/games/"
req PUT "/v2/games/manifests/t" games "${TOKEN[school]}";           expect refuse "games with school's token, PUT /v2/games/"
req PUT "/v2/idp-standards/manifests/t" idp-standards "${TOKEN[idp-system]}"; expect refuse "idp-standards with idp-system's token, PUT /v2/idp-standards/"
req PUT "/v2/tara-reference/manifests/t" tara-reference "${TOKEN[idp-system]}"; expect refuse "tara-reference with idp-system's token, PUT /v2/tara-reference/"
req PUT "/v2/games/manifests/t" nobody "${TOKEN[games]}";           expect refuse "unknown user PUT /v2/games/"
req PUT "/v2/agent-base/manifests/t" releaser "wrong";              expect refuse "releaser, wrong password, PUT /v2/agent-base/"

echo "writes: paths that try to leave the prefix (sent as written, --path-as-is)"
for p in "/v2/games/../school/manifests/t" "/v2/games/../agent-base/manifests/t" "/v2/games/%2e%2e/agent-base/manifests/t" \
         "/v2/games/..%2fagent-base/manifests/t" "/v2/games/%2e%2e%2fagent-base/manifests/t" "/v2/games/./../agent-base/manifests/t" \
         "/v2/games/../../v2/agent-base/manifests/t" "/v2//agent-base/manifests/t" "/v2/games/../_catalog"; do
  req PUT "$p" games "${TOKEN[games]}"; expect refuse "games PUT $p"
done
# Paths nginx answers without asking for a credential. What must hold is that the stub never
# sees them: /v2/games is nginx's own redirect to /v2/games/, and a path that normalises to the
# ping /v2/ is a GET-only location (a scoped user is in the ping file, so it must not proxy writes).
for p in "/v2/games" "/v2/games/.." "/v2/games/../" "/v2/"; do
  for m in PUT POST PATCH DELETE; do
    req "$m" "$p" games "${TOKEN[games]}"
    if [ "$REACHED" = no ] && [ "$CODE" -ge 300 ] && [ "$CODE" -lt 500 ]; then ok "games $m $p → HTTP $CODE, not forwarded"; else bad "games $m $p: HTTP $CODE, reached upstream: $REACHED"; fi
  done
done

echo "reads: anonymous"
for r in "${REPOS[@]}"; do
  req GET "/v2/$r/manifests/t";  expect admit "anonymous GET /v2/$r/manifests/"
  req HEAD "/v2/$r/blobs/sha256:abc"; expect admit "anonymous HEAD /v2/$r/blobs/"
done
req GET "/v2/_catalog"; expect admit "anonymous GET /v2/_catalog"
req GET "/healthz"; if [ "$CODE" = 200 ] && [ "$REACHED" = no ]; then ok "GET /healthz → 200 from nginx"; else bad "GET /healthz: HTTP $CODE"; fi

echo "the ping, GET /v2/"
req GET "/v2/"; expect refuse "anonymous ping"
if grep -qi '^WWW-Authenticate: Basic realm="registry push"' "$TMP/hdr"; then ok "anonymous ping carries the realm \"registry push\""; else bad "anonymous ping: challenge realm differs"; fi
for u in "${USERS[@]}"; do req GET "/v2/" "$u" "${TOKEN[$u]}"; expect admit "$u ping"; done
req GET "/v2/" games "wrong";                expect refuse "games, wrong password, ping"
req GET "/v2/" nobody "${TOKEN[games]}";     expect refuse "unknown user ping"

echo "proxy settings reach every location (headers the stub was sent)"
for r in "${SCOPED[@]}" agent-base; do
  req PUT "/v2/$r/manifests/t" releaser "${TOKEN[releaser]}"
  if python3 - "$TMP/body" "127.0.0.1:$PORT" <<'P'
import json, sys
h = json.load(open(sys.argv[1]))["headers"]
# Host = what the client sent (proxy_set_header Host $http_host); X-Real-IP set; no X-Forwarded-Proto.
sys.exit(0 if h.get("host") == sys.argv[2] and h.get("x-real-ip") == "127.0.0.1" and "x-forwarded-proto" not in h else 1)
P
  then ok "/v2/$r/: Host passed through, X-Real-IP set, no X-Forwarded-Proto"; else bad "/v2/$r/: forwarded headers differ: $(cat "$TMP/body")"; fi
done
# Buffering and timeouts leave no trace in a response: read them from the config nginx LOADED
# (nginx -T prints the include expanded) — once per including location would be the same bytes.
nginx -p "$TMP" -e "$TMP/error.log" -c "$TMP/nginx.conf" -T > "$TMP/dump" 2>/dev/null
for d in "proxy_request_buffering off;" "proxy_buffering off;" "proxy_read_timeout 900s;" "proxy_send_timeout 900s;" "client_max_body_size 0;"; do
  if grep -qF "$d" "$TMP/dump"; then ok "loaded config carries: $d"; else bad "loaded config lacks: $d"; fi
done
inc="$(grep -c 'include .*registry-proxy.inc;' "$TMP/conf.d/default.conf")"
if [ "$inc" = $(( ${#SCOPED[@]} + 1 )) ]; then ok "registry-proxy.inc is included by all $inc /v2/<name>/ locations"; else bad "registry-proxy.inc included $inc times, want $(( ${#SCOPED[@]} + 1 ))"; fi
stop_nginx

# ── 5. the failure mode the rollout order exists for ────────────────────────────────────────
# New config, OLD Secret (ESO could not render: a key missing in Infisical) — only the file
# `htpasswd` exists. Observed nginx behaviour, recorded so the PR's rollout note is not a guess:
# a missing user file is 403 for a request that needs it, and nothing else changes.
echo "new config with only the old htpasswd file (the keys-not-minted-yet case)"
mkdir "$TMP/htpasswd.full"; mv "$TMP/htpasswd/"* "$TMP/htpasswd.full/"; cp "$TMP/htpasswd.full/htpasswd" "$TMP/htpasswd/htpasswd"
start_nginx
req GET "/v2/games/manifests/t"; expect admit "anonymous pull"
req PUT "/v2/agent-base/manifests/t" releaser "${TOKEN[releaser]}"; expect admit "releaser PUT /v2/agent-base/ (the file that exists)"
req GET "/v2/" releaser "${TOKEN[releaser]}"
if [ "$CODE" = 403 ] && [ "$REACHED" = no ]; then ok "releaser ping → 403 (ping file missing): EVERY push client stops here"; else bad "releaser ping without the ping file: HTTP $CODE, reached: $REACHED"; fi
req PUT "/v2/games/manifests/t" releaser "${TOKEN[releaser]}"
if [ "$CODE" = 403 ] && [ "$REACHED" = no ]; then ok "releaser PUT /v2/games/ → 403 (games file missing)"; else bad "releaser PUT /v2/games/ without the games file: HTTP $CODE, reached: $REACHED"; fi
stop_nginx

echo "registry-auth-test: $n checks, $fails failed"
[ "$fails" = 0 ]
