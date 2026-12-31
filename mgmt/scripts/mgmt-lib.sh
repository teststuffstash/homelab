#!/usr/bin/env bash
# mgmt-lib — shared helpers for the management box's two loops (ADR-131, docs/management-box.md
# §MB3): mgmt/scripts/mgmt-sentinel.sh (plan-on-PR) and mgmt/scripts/mgmt-apply.sh (master → apply).
# SOURCED, never run. Tools: bash git curl jq openssl coreutils gnugrep gawk gnused yq — the box's OWN
# closure (mgmt/nixos) — + tofu, read from $REPO's devbox.lock as data (mgmt-tools.sh: never `devbox
# run`, FU-305). No `gh`: the box mints its own App token (mgmt_gh_token) — gh is not in the closure
# and the App IS the identity (ADR-130).
#
# Env the callers set (from /var/lib/mgmt/sentinel.env — mgmt/scripts/mgmt-provision-secrets.sh):
#   MGMT_GH_APP_ID MGMT_GH_APP_INSTALLATION_ID MGMT_GH_APP_KEY_FILE   the homelab-sentinel App
#   ORG (teststuffstash) MGMT_REPO (homelab)
#   MGMT_STATE_DIR   main's LOCAL state lives at $MGMT_STATE_DIR/main/terraform.tfstate (-state=)
#   TOFU_VAR_DIR     $TOFU_VAR_DIR/<root>.tfvars → -var-file= when present
#   TF_PLUGIN_CACHE_DIR  shared provider cache (created on demand)
#   MGMT_SHADOW=1    no GitHub writes (the callers log the would-be status/comment)
#
# Verdict-only leaves the box: mgmt_post_status / mgmt_upsert_comment carry addresses + counts,
# never attribute values. Plan text and `tofu show -json` stay local.

_mgmt_log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*"; }
declare -F log >/dev/null 2>&1 || log() { _mgmt_log "$@"; }   # a sourcing script's own log() wins (iac-sentinel.sh)
# shellcheck source=mgmt-tools.sh
. "$(dirname "${BASH_SOURCE[0]}")/mgmt-tools.sh"   # mgmt_x / mgmt_tree_path — where every tool comes from

MGMT_API="https://api.github.com"
_MGMT_TOKEN=""

# ── the App token ──────────────────────────────────────────────────────────────────────────────
# RS256 JWT (scripts/gh-app-runner-token.sh's primitive) → installation token, cached per run.
# Empty on any failure — callers treat an empty token as SHADOW with a loud line.
_b64url() { openssl base64 -e -A | tr '+/' '-_' | tr -d '='; }
mgmt_gh_token() {
  [ -n "$_MGMT_TOKEN" ] && { printf '%s' "$_MGMT_TOKEN"; return 0; }
  local id="${MGMT_GH_APP_ID:-}" inst="${MGMT_GH_APP_INSTALLATION_ID:-}" key="${MGMT_GH_APP_KEY_FILE:-}"
  if [ -z "$id" ] || [ -z "$inst" ] || [ ! -r "$key" ]; then
    return 1
  fi
  local now header payload unsigned signature jwt tok
  now=$(date +%s)
  header='{"alg":"RS256","typ":"JWT"}'
  payload=$(printf '{"iat":%d,"exp":%d,"iss":"%s"}' "$((now - 60))" "$((now + 540))" "$id")
  unsigned="$(printf '%s' "$header" | _b64url).$(printf '%s' "$payload" | _b64url)"
  signature=$(printf '%s' "$unsigned" | openssl dgst -sha256 -sign "$key" -binary | _b64url) || return 1
  jwt="${unsigned}.${signature}"
  tok=$(curl -fsS --max-time 20 -X POST \
    -H "Authorization: Bearer $jwt" -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" \
    "$MGMT_API/app/installations/$inst/access_tokens" 2>/dev/null | jq -r '.token // empty') || return 1
  [ -n "$tok" ] || return 1
  _MGMT_TOKEN="$tok"; printf '%s' "$tok"
}

# gh_api <method> <path-after-/repos/ORG/REPO or absolute /…> [json-body] → body on stdout.
# Non-2xx → return 1, body on stderr (PROBE-FAIL over silent empty state). Paginates nothing —
# use gh_api_paged for list endpoints.
gh_api() {
  local method="$1" path="$2" body="${3:-}" tok url out code
  tok="$(mgmt_gh_token)" || { echo "gh_api: no App token" >&2; return 1; }
  case "$path" in /*) url="$MGMT_API$path" ;; *) url="$MGMT_API/repos/${ORG}/${MGMT_REPO}/$path" ;; esac
  out="$(mktemp)"
  if [ -n "$body" ]; then
    code=$(curl -sS --max-time 30 -o "$out" -w '%{http_code}' -X "$method" \
      -H "Authorization: Bearer $tok" -H "Accept: application/vnd.github+json" \
      -H "X-GitHub-Api-Version: 2022-11-28" -H "Content-Type: application/json" \
      --data "$body" "$url")
  else
    code=$(curl -sS --max-time 30 -o "$out" -w '%{http_code}' -X "$method" \
      -H "Authorization: Bearer $tok" -H "Accept: application/vnd.github+json" \
      -H "X-GitHub-Api-Version: 2022-11-28" "$url")
  fi
  case "$code" in
    2*) cat "$out"; rm -f "$out"; return 0 ;;
    *)  echo "gh_api: $method $url → HTTP $code: $(head -c 300 "$out")" >&2; rm -f "$out"; return 1 ;;
  esac
}
# gh_api_paged <path> → concatenated JSON array over ?page=1..N (per_page=100)
gh_api_paged() {
  local path="$1" page=1 sep='?' acc='[]' chunk n
  case "$path" in *\?*) sep='&' ;; esac
  while :; do
    chunk="$(gh_api GET "${path}${sep}per_page=100&page=${page}")" || return 1
    n=$(jq 'length' <<<"$chunk") || return 1
    acc=$(jq -c --argjson a "$acc" '. as $b | $a + $b' <<<"$chunk")
    [ "$n" -lt 100 ] && break
    page=$((page + 1))
  done
  printf '%s' "$acc"
}

# mgmt_same_repo_heads — a PR list (JSON array) on stdin → only the PRs whose head branch lives in
# the base repo. The repo is public: any GitHub account can open a fork PR, and the box's unattended
# judges execute head content (the sentinel's `tofu plan`, the router verdict's playbooks). A
# same-repo head needs push access, so these are the org's own identities. A fork head is never
# judged unattended. Its sentinel plan needs a human order (`mgmt-human-plan`); the router verdict
# has no human path, so a router-path fork head needs a re-push as a same-repo branch.
# A deleted fork has `head.repo: null` and is dropped too.
mgmt_same_repo_heads() {
  jq -c '[.[] | select(.head.repo.full_name != null and .head.repo.full_name == .base.repo.full_name)]'
}

# mgmt_post_status <sha> <context> <state> <description> — the enforcement write. Shadow = log only.
# The description is cut at MGMT_STATUS_DESC_MAX BYTES, engine tag included (GitHub's cap is 140
# characters); mgmt_desc_fit reads the same number, so a suffix is appended whole or not at all.
MGMT_STATUS_DESC_MAX=130
mgmt_post_status() {
  local sha="$1" ctx="$2" state="$3" desc="$4"
  desc="$(head -c "$MGMT_STATUS_DESC_MAX" <<< "$desc")"   # GitHub caps description at 140
  if [ "${MGMT_SHADOW:-0}" = 1 ]; then
    log "[shadow] status $ctx=$state on ${sha:0:8}: $desc"; return 0
  fi
  if ! gh_api POST "statuses/$sha" "$(jq -nc --arg s "$state" --arg c "$ctx" --arg d "$desc" \
        '{state:$s, context:$c, description:$d}')" >/dev/null; then
    log "[${sha:0:8}] STATUS POST FAILED ($ctx=$state) — stays pending, next run retries"
    return 1
  fi
  log "[${sha:0:8}] status $ctx=$state: $desc"
}

# mgmt_post_human_stamp — a human `mgmt-tf apply` that stamps the apply loop's baseline (mgmt-tf.sh, the
# ONE human stamp site) leaves $ADIR/human-stamp = "<sha>\t<plan-id>"; the loop posts ONE success on that
# commit under subject `baseline`. On the wire (github-exporter collect_mgmt_apply) it is a newer verdict on
# a span-scoped subject, so it ends every standing root and `stage 1` refusal — the security boundary
# included — which is true: the human applied the whole span the loop refused. It ends no `ansible <group>`
# refusal: that is about LIVE state, which only the group's own read (the bracket or ans_reread) can show.
# Shadow keeps the marker for a tick that can post; a failed post keeps it for the next tick.
mgmt_post_human_stamp() {
  local f="$ADIR/human-stamp" s id
  [ -s "$f" ] || return 0
  s="$(cut -f1 "$f")"; id="$(cut -f2 "$f")"
  [ "${MGMT_SHADOW:-0}" = 1 ] && { log "[shadow] human stamp at ${s:0:8} — not posted, marker kept"; return 0; }
  mgmt_post_status "$s" "$CTX" success "baseline: stamped by a human apply (mgmt-tf plan ${id:0:25}) — the span is accounted for" \
    && rm -f "$f"
}

# mgmt_upsert_comment <pr> <marker> <body-file> — one comment per PR, edited in place.
mgmt_upsert_comment() {
  local pr="$1" marker="$2" bodyf="$3" existing body
  if [ "${MGMT_SHADOW:-0}" = 1 ]; then
    log "[shadow] comment on #$pr ($(wc -l <"$bodyf") lines):"; sed 's/^/    /' "$bodyf"; return 0
  fi
  body="$(jq -Rs --arg m "$marker" '$m + "\n" + .' "$bodyf")"
  existing="$(gh_api_paged "issues/$pr/comments" | jq -r --arg m "$marker" '[.[] | select(.body | startswith($m))][0].id // empty')" || existing=""
  if [ -n "$existing" ]; then
    gh_api PATCH "issues/comments/$existing" "{\"body\":$body}" >/dev/null && log "[#$pr] comment updated"
  else
    gh_api POST "issues/$pr/comments" "{\"body\":$body}" >/dev/null && log "[#$pr] comment posted"
  fi
}

# ── policy ─────────────────────────────────────────────────────────────────────────────────────
# mgmt_policy_load <repo-dir> <ref> → path of a temp copy of policy/mgmt/plan-input.yaml at <ref>
# (origin/master on the box — NEVER the PR's copy). Empty + return 1 when absent.
mgmt_policy_load() {
  local repo="$1" ref="$2" f
  f="$(mktemp --suffix=.yaml)"
  if ! git -C "$repo" show "${ref}:policy/mgmt/plan-input.yaml" >"$f" 2>/dev/null || [ ! -s "$f" ]; then
    rm -f "$f"; echo "policy: policy/mgmt/plan-input.yaml missing at $ref" >&2; return 1
  fi
  printf '%s' "$f"
}
# yq from PATH: the box's closure on the box (FU-305 — a `devbox run yq` from master's tree is what a
# bad devbox.lock wedged), the devbox shell in CI/the jail (a nested `devbox run` per call cost ~150 s
# of the CI step). mgmt_x falls back to devbox in the jail only.
_yq() { ( cd "${REPO:-$PWD}" && mgmt_x yq "$@" ); }
# mgmt_policy_get <policy> <expr> — yq over the policy file, raw lines out
mgmt_policy_get() { _yq -r "$2" "$1"; }

# mgmt_provider_pin_shape <repo> <base> <head> <file> → 0 when the file's diff is the PROVIDER-PIN
# shape (ADR-131 amended 2026-09-27, S9 #1988): what a Renovate provider bump looks like and nothing
# more. In `.terraform.lock.hcl` every changed line is a `version =`, a `constraints =` or an
# `"h1:…"`/`"zh:…"` hash entry; in `versions.tf` every changed line is a `version = "…"`
# constraint. In BOTH, the provider SOURCES — the `provider "registry…/x/y" {` headers, the
# `source = "x/y"` lines — are identical between base and head, and the file exists in base (a new
# lockfile is not a bump). Why this is safe to plan: the box downloads only from sources master
# already trusts, and tofu verifies the zip against the head's h1 hash AND the registry's signature —
# a hostile hash fails `init`, it never runs. What the shape cannot vouch for is the new version's
# BEHAVIOUR: the plan is, and a pin head whose plan is not empty is a failure by construction
# (mgmt-sentinel.sh) — the one thing a human reads.
# rc 1 = not the shape (the deny stands). Reads that fail read as "not the shape", never as a pass.
mgmt_provider_pin_shape() {
  local repo="$1" base="$2" head="$3" f="$4" changed srcs_b srcs_h line_re src_re base_f
  # separate statement: `local f="$4" base_f="${f##*/}"` expands BOTH words before `local` assigns,
  # so base_f took the CALLER's `f` — it worked on the box only because mgmt_stage1's loop variable
  # is also named `f` (drill #2030's self-check found it, 2026-09-27); any other caller got "" → deny
  base_f="${f##*/}"
  git -C "$repo" cat-file -e "$base:$f" 2>/dev/null || return 1
  case "$base_f" in
    .terraform.lock.hcl)
      line_re='^[[:space:]]*(version[[:space:]]*=[[:space:]]*"[0-9][0-9A-Za-z.+-]*"|constraints[[:space:]]*=[[:space:]]*"[-~>=<!,.[:space:][:alnum:]]*"|"(h1|zh):[A-Za-z0-9+/=]+",?)[[:space:]]*$'
      src_re='^[[:space:]]*provider[[:space:]]+"' ;;
    versions.tf)
      line_re='^[[:space:]]*version[[:space:]]*=[[:space:]]*"[-~>=<!,.[:space:][:alnum:]]*"[[:space:]]*$'
      src_re='^[[:space:]]*source[[:space:]]*=' ;;
    *) return 1 ;;
  esac
  changed="$(git -C "$repo" diff --no-color --unified=0 "$base" "$head" -- "$f" | grep -E '^[-+]' | grep -Ev '^(\+\+\+|---) ')" || return 1
  [ -n "$changed" ] || return 1
  if printf '%s\n' "$changed" | sed -E 's/^[-+]//' | grep -Evc -- "$line_re" >/dev/null; then return 1; fi   # any other changed line → not the shape
  srcs_b="$(git -C "$repo" show "$base:$f" 2>/dev/null | grep -E -- "$src_re" | sort)" || srcs_b=""
  srcs_h="$(git -C "$repo" show "$head:$f" 2>/dev/null | grep -E -- "$src_re" | sort)" || srcs_h=""
  [ "$srcs_b" = "$srcs_h" ] || return 1
  return 0
}

# mgmt_addr_types → the MANAGED resource types of the addresses on stdin (one per line; anything
# after a TAB ignored), deduped — module prefixes stripped, `data.` addresses skipped.
mgmt_addr_types() {
  # awk filters, never `grep -v`: on an EMPTY input (main's state list — its state is local and
  # `state list` without -state= reads nothing) grep exits 1, and under the callers' pipefail the
  # whole read failed CLOSED — drill PR #2209: "state-compatibility check FAILED to run" on an
  # empty plan (2026-10-04)
  sed -E 's/\t.*//; s/^(module\.[^.[]+(\[[^]]*\])?\.)*//' | awk '!/^data\./' | sed -E 's/^([^.]+)\..*/\1/' | awk 'NF' | sort -u
}

# mgmt_judged_types <plan-out> <policy exclude types, one per line> → the types a provider-pin head's
# state-compatibility check must judge: the plan's ($out.types), PLUS every type in state ($out.state)
# and in the plan exclusions ($out.excluded + the policy's plan_exclude_types) — an excluded type never
# reaches resource_changes, and a type the check never saw must not pass as compatible (review
# finding on PR#2205). rc 1 when the plan's type list was never written.
mgmt_judged_types() {
  [ -f "$1.types" ] || return 1
  { cat "$1.types"; { cat "$1.state" "$1.excluded" 2>/dev/null; printf '%s\n' "$2" | awk 'NF { print $0 ".x" }'; } | mgmt_addr_types; } | sort -u
}

# mgmt_schema_upgrades <base-schema.json> <head-schema.json> <types-file> → lines
# "type<TAB>before<TAB>after" for every type in <types-file> (the plan's `$out.types` side channel) whose STORED shape the head's providers
# would change: a raised resource schema version, a raised (or newly added) identity schema version,
# or a type the head no longer has. Inputs are `tofu providers schema -json` of master and of the head.
# Why (S9 #1988, 2026-10-04 — the kubernetes 3 read on #2047): the next apply under the head's
# provider rewrites state at the new version, and the old provider cannot read a newer schema
# version back — after that, reverting the lockfile is no longer a revert (it needs a state restore).
# A bump that keeps every stored version is lockfile-revertable even after applies; this is the
# deterministic half of "may a provider pin ride without a human" (ADR-131 amended). A type master's
# providers do not know is skipped (not a bump of anything in state). rc 1 = a schema unreadable.
mgmt_schema_upgrades() {
  jq -e '.provider_schemas | type == "object"' "$1" >/dev/null 2>&1 && jq -e '.provider_schemas | type == "object"' "$2" >/dev/null 2>&1 || return 1
  jq -rn --slurpfile b "$1" --slurpfile h "$2" --rawfile t "$3" '
    def vers(s; k): [s[0].provider_schemas[] | (.[k] // {}) | to_entries[] | {(.key): .value.version}] | add // {};
    vers($b; "resource_schemas") as $bv | vers($h; "resource_schemas") as $hv |
    vers($b; "resource_identity_schemas") as $bi | vers($h; "resource_identity_schemas") as $hi |
    ($t | split("\n") | map(select(length > 0)) | unique)[] as $ty |
    if $bv[$ty] == null then empty
    elif $hv[$ty] == null then "\($ty)\tschema \($bv[$ty])\tremoved"
    elif $hv[$ty] > $bv[$ty] then "\($ty)\tschema \($bv[$ty])\tschema \($hv[$ty])"
    elif ($hi[$ty] // -1) > ($bi[$ty] // -1) then "\($ty)\tidentity \($bi[$ty] // "none")\tidentity \($hi[$ty])"
    else empty end'
}

# mgmt_provider_schema <dir> <out.json> → `tofu providers schema -json` of the providers <dir>'s
# LOCKFILE pins, nothing else: a scratch root whose required_providers names exactly the lockfile's
# provider/version pairs, the lockfile copied beside it (readonly — the hashes still verify).
# The real root cannot answer this: `providers schema` insists on an initialised BACKEND (S3 +
# encryption env on cloudflare/provisioning), and the schema is the providers', not the state's.
# tofu from PATH (mgmt_tree_path, like mgmt_plan_root). rc 1 = no lockfile, or no schema came back.
mgmt_provider_schema() {
  local dir="$1" out="$2" tmp rc
  [ -n "${REPO:-}" ] && [ -f "$REPO/devbox.json" ] && [ -s "$dir/.terraform.lock.hcl" ] || return 1
  tmp="$(mktemp -d)"
  cp "$dir/.terraform.lock.hcl" "$tmp/"
  awk '/^provider "/ { src = $2; gsub(/"/, "", src); n = split(src, p, "/") }
       /^[[:space:]]*version[[:space:]]*=/ && src != "" { v = $3; gsub(/"/, "", v); printf "    %s = { source = \"%s/%s\", version = \"= %s\" }\n", p[n], p[n-1], p[n], v; src = "" }' \
    "$tmp/.terraform.lock.hcl" | { echo 'terraform {'; echo '  required_providers {'; cat; echo '  }'; echo '}'; } >"$tmp/main.tf"
  export TF_PLUGIN_CACHE_DIR="${TF_PLUGIN_CACHE_DIR:-/var/lib/mgmt/plugin-cache}"
  (
    cd "$REPO" || exit 1
    tofu -chdir="$tmp" init -input=false -lockfile=readonly >/dev/null 2>&1 || exit 1
    tofu -chdir="$tmp" providers schema -json >"$out" 2>/dev/null
  ) && jq -e '.provider_schemas | type == "object"' "$out" >/dev/null 2>&1; rc=$?
  rm -rf "$tmp"; return $rc
}

# mgmt_provider_pin_commit <repo> <ref> <lockfile> <provider-name> <version> → the sha of the commit on
# <ref>'s first-parent line that moved <provider-name> (the source's last segment) TO <version> in
# <lockfile>, IF that commit is provider-pin-only (every file it touches is a lockfile / versions.tf in
# mgmt_provider_pin_shape against its parent). The tofu-provider-revert chain's candidate (S9 #1988,
# agents/coordinator/deploy-revert-argo.yaml). rc 1 + a reason on stderr when the introducing commit
# is not pin-only (the walk STOPS there — an older commit cannot have introduced the current
# version) or none is found in the history the repo holds.
_mgmt_lock_version_of() {  # <name>, the lockfile on stdin → its version (empty when absent)
  awk -v want="$1" '/^provider "/ { src = $2; gsub(/"/, "", src); n = split(src, p, "/"); hit = (p[n] == want) }
       hit && /^[[:space:]]*version[[:space:]]*=/ { v = $3; gsub(/"/, "", v); print v; exit }'
}
mgmt_provider_pin_commit() {
  local repo="$1" ref="$2" lock="$3" name="$4" ver="$5" c before after f files
  for c in $(git -C "$repo" log --first-parent --format=%H "$ref" -- "$lock"); do
    after="$(git -C "$repo" show "$c:$lock" 2>/dev/null | _mgmt_lock_version_of "$name")"
    before="$(git -C "$repo" show "$c^:$lock" 2>/dev/null | _mgmt_lock_version_of "$name")"
    [ "$after" = "$ver" ] && [ "$before" != "$ver" ] || continue
    [ -n "$before" ] || { echo "${c:0:8} ADDS provider $name — not a pin bump" >&2; return 1; }
    files="$(git -C "$repo" diff --name-only "$c^" "$c" --)" || { echo "${c:0:8}: diff unreadable" >&2; return 1; }
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      case "${f##*/}" in
        .terraform.lock.hcl|versions.tf) mgmt_provider_pin_shape "$repo" "$c^" "$c" "$f" || { echo "${c:0:8} moved $name $before→$ver but $f is not in pin shape — not provider-pin-only" >&2; return 1; } ;;
        *) echo "${c:0:8} moved $name $before→$ver but also touches $f — not provider-pin-only" >&2; return 1 ;;
      esac
    done <<<"$files"
    printf '%s\t%s\n' "$c" "$before"; return 0
  done
  echo "no commit on $ref moved $name to $ver in $lock (within the history this clone holds)" >&2; return 1
}

# mgmt_lock_versions <lockfile> → "name<TAB>version" per provider in a .terraform.lock.hcl, where
# name is the source's last segment (`registry.opentofu.org/hashicorp/kubernetes` → kubernetes) —
# the prefix its resource types carry. rc 1 when the file is unreadable or pins nothing.
mgmt_lock_versions() {
  [ -s "$1" ] || return 1
  awk '/^provider "/ { src = $2; gsub(/"/, "", src); n = split(src, p, "/"); name = p[n] }
       /^[[:space:]]*version[[:space:]]*=/ && name != "" { v = $3; gsub(/"/, "", v); printf "%s\t%s\n", name, v; name = "" }' "$1" | grep . 
}

# mgmt_unexercised <lock-versions> <exercised-tsv> <changed-addresses> → "name<TAB>exercised<TAB>locked"
# for every provider that OWNS a changed address (type == name or type starts with name_, longest
# name wins) and whose locked version differs from the one the last successful CHANGING apply ran
# (`exercised`, "unknown" when never recorded). Why (S9 #1988, 2026-10-04): a provider bump plans
# empty, so its create/update/delete code first runs on a later, unrelated apply — the only moment a
# broken provider shows, and long after any merge-time window. Pure: the fixtures feed it files.
mgmt_unexercised() {
  local locks="$1" ex="$2" addrs="$3"
  sed -E 's/\t.*//; s/^(module\.[^.[]+(\[[^]]*\])?\.)*//' "$addrs" | awk '!/^data\./' | sed -E 's/^([^.]+)\..*/\1/' | sort -u \
    | awk -F'\t' -v locks="$locks" -v ex="$ex" '
        BEGIN { while ((getline l < locks) > 0) { split(l, a, "\t"); ver[a[1]] = a[2] }
                while ((getline l < ex) > 0) { split(l, a, "\t"); done[a[1]] = a[2] } }
        { best = ""; for (n in ver) if (($0 == n || index($0, n "_") == 1) && length(n) > length(best)) best = n
          if (best != "") own[best] = 1 }
        END { for (n in own) { e = (n in done) ? done[n] : "unknown"; if (e != ver[n]) printf "%s\t%s\t%s\n", n, e, ver[n] } }' | sort
}

# mgmt_record_exercised <lock-versions> <exercised-tsv> <changed-addresses> → rewrites <exercised-tsv>
# with the locked version of every provider owning a changed address (a successful apply EXERCISED
# them); other providers keep their entry.
mgmt_record_exercised() {
  local locks="$1" ex="$2" addrs="$3" tmp
  tmp="$(mktemp)"
  mgmt_unexercised "$locks" /dev/null "$addrs" | cut -f1,3 >"$tmp.new"
  { [ -f "$ex" ] && awk -F'\t' 'NR == FNR { skip[$1] = 1; next } !($1 in skip)' "$tmp.new" "$ex"; cat "$tmp.new"; } | sort >"$tmp"
  mv -f "$tmp" "$ex"; rm -f "$tmp.new"
}

# mgmt_roots_touched <policy> <files…via stdin, one per line> → root names, one per line (deduped)
# A path under roots[X].dir/ (longest dir wins) → X; a path listed in roots[X].inputs (a file the
# root reads from outside its dir — main's machines/machines.yaml) → X as well; a path under a
# foreign_roots dir → none; anything else → none.
# FAILS CLOSED (rc 1, a line on stderr) when the policy cannot be read — a yq/devbox hiccup, a
# missing file, a roots map with no entries or a root without a dir. An EMPTY result here means
# "no box-held surface touched" = a success status, so a read failure must never degrade into it
# (review finding on homelab#1631: `mapfile < <(…)` discards the producer's rc and pipefail does
# not cover process substitution). Callers capture the output with `$(…) || …`, not mapfile.
mgmt_roots_touched() {
  local pol="$1" f root dir best bestdir foreign n d out
  local -a names dirs foreigns inputs=()
  out="$(mgmt_policy_get "$pol" '.roots | keys | .[]')" || { echo "policy: roots unreadable ($pol)" >&2; return 1; }
  [ -n "$out" ] || { echo "policy: no roots in $pol" >&2; return 1; }
  mapfile -t names <<<"$out"
  for n in "${names[@]}"; do
    d="$(mgmt_policy_get "$pol" ".roots.\"$n\".dir")" && [ -n "$d" ] && [ "$d" != null ] \
      || { echo "policy: root $n has no dir" >&2; return 1; }
    dirs+=("$d")
    # the root's declared out-of-dir inputs ("<root>\t<path>"); `[]?` = none when the key is absent
    d="$(mgmt_policy_get "$pol" ".roots.\"$n\".inputs[]?")" || { echo "policy: roots.$n.inputs unreadable" >&2; return 1; }
    if [ -n "$d" ]; then while IFS= read -r f; do if [ -n "$f" ]; then inputs+=("$n"$'\t'"$f"); fi; done <<<"$d"; fi
  done
  out="$(mgmt_policy_get "$pol" '.foreign_roots[]?')" || { echo "policy: foreign_roots unreadable" >&2; return 1; }
  mapfile -t foreigns <<<"$out"
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    foreign=0
    for dir in "${foreigns[@]}"; do [ -n "$dir" ] || continue; case "$f" in "$dir"/*) foreign=1 ;; esac; done
    [ $foreign = 1 ] && continue
    for dir in "${inputs[@]}"; do if [ "$f" = "${dir#*$'\t'}" ]; then printf '%s\n' "${dir%%$'\t'*}"; fi; done
    best=""; bestdir=""
    for i in "${!names[@]}"; do
      dir="${dirs[$i]}"
      case "$f" in "$dir"/*) [ ${#dir} -gt ${#bestdir} ] && { best="${names[$i]}"; bestdir="$dir"; } ;; esac
    done
    # `if`, not `[ … ] &&`: the loop's exit status is its LAST command's, and under pipefail
    # that status is the pipeline's — a last file outside every root returned 1 from a
    # classifier that had read the policy fine, and the fail-closed callers (#1631) treated it
    # as "policy unreadable": the apply loop failed every tick (box, 2026-09-13 20:52Z).
    if [ -n "$best" ]; then printf '%s\n' "$best"; fi
  done | sort -u
}
# ── what is blocked, said in series — the "Management box — now" dashboard's top row reads these ──
# A refusal used to reach Prometheus as a 1 and a count: which addresses, which merged PRs wait behind
# it and what a human does next lived only in the box journal (2026-12-10: "refused, 4 addresses" for
# 10.8 h told the reader nothing). Label values are ASCII, quote-free and bounded — one bad byte in a
# textfile drops EVERY series in it.
_mgmt_lbl() {  # <text> [max] → a safe label value
  printf '%s' "$1" | tr '\n\t' '  ' | sed -e 's/—/-/g' -e 's/→/->/g' | LC_ALL=C tr -cd '\40-\176' | tr -d '\\"' | cut -c1-"${2:-160}"
}
# mgmt_refusal_next <refusal description> → the next step for a human, by the refusal's shape
mgmt_refusal_next() {
  case "$1" in
    *"helm applies STOPPED"*) echo "read the helm record on the box, then rm /var/lib/mgmt/apply/helm-stopped" ;;
    *"runner STOP marker stands"*|*"recreate FAILED after acting"*) echo "the HELD table's row for the window names the verb log and the release steps (alert MgmtApplyRunnerVerbFailed); closing that window clears the stop" ;;
    ansible\ *) echo "a human reads live against master for that group, then converges or lands a PR (docs/management-box.md)" ;;
    # The helm gate's refusals (mgmt_helm_gate's rules, as mgmt-apply.sh words them) — BEFORE the
    # `*errored*` arm (a split refusal can say "the step's plan errored") and before the generic
    # "human apply" line: nothing here waits on a fleet rollout's taints. With
    # `apply_split: on` a plan whose only hit is helm-not-alone is applied in steps and never gets
    # here; what does is a split that came out wrong, or a root with the switch off.
    *"the split is not clean"*|*"apply_split unreadable"*)
      echo "the box could not split the mixed plan into clean steps: read the box journal (journalctl -u mgmt-apply); a human applies the non-helm addresses, the box then takes the helm release alone" ;;
    *": helm-not-alone "*)
      echo "the plan mixes a helm release with other changes: a human applies the other addresses (scoped plan, read, apply), the box then takes the helm release alone on the next master commit" ;;
    *": helm-action "*)
      echo "the plan installs, replaces or removes a helm release, the box only updates one in place: a human applies it in a window (docs/management-box.md, section: Helm release applies)" ;;
    *": helm-bump "*)
      echo "that helm release is the box's for PATCH upgrades only (its apply_helm row: bump: patch) and this change is a minor, a major, a downgrade or a values change: a human applies it in a window with helm-evidence (docs/runbook.md, section: Class-6 bump: Cilium)" ;;
    *": helm-shadow "*)
      echo "the box would have applied that helm release but its apply_helm row is mode: shadow: read the box journal (journalctl -u mgmt-apply) for the gate and preflight result, then a human applies it in a window, or a policy PR flips the row to on (docs/management-box.md, section: Helm release applies)" ;;
    *": helm-not-listed "*)
      echo "that helm release has no apply_helm row (policy/mgmt/plan-input.yaml): a human applies it in a window, or a PR adds the row (docs/management-box.md, section: Helm release applies)" ;;
    *"helm precondition unreadable"*)
      echo "the box could not read the helm changes of the plan, or the policy: read the box journal (journalctl -u mgmt-apply), then docs/management-box.md, section: Helm release applies" ;;
    *errored*|*"see the box journal"*) echo "read the box journal (journalctl -u mgmt-apply) and fix forward with a PR" ;;
    *"outside the apply allowlist"*|"stage 1:"*|*"human apply"*)
      echo "human apply in a window: devbox run mgmt-tf -- plan, read it, apply <plan-id>. Node taints of a running fleet rollout clear when it ends" ;;
    *) echo "docs/management-box.md, section: When the box refuses" ;;
  esac
}
# mgmt_unapplied_rows <repo> <policy> <base> <head> → one TSV row per commit of base..head that touches
# a surface the box applies (an apply:true root, an apply_ansible group), newest first, at most 40:
# sha8, commit time, PR number (- = none in the subject), surface, subject. rc 1 = a read failed.
mgmt_unapplied_rows() {
  local repo="$1" pol="$2" base="$3" head="$4" c ct subj files roots groups surf pr r ap
  while IFS=$'\t' read -r c ct subj; do
    [ -n "$c" ] || continue
    files="$(git -C "$repo" show --name-only --format= "$c" --)" || return 1
    roots="$(printf '%s\n' "$files" | mgmt_roots_touched "$pol")" || return 1
    surf=""
    for r in $roots; do
      ap="$(mgmt_root_apply "$pol" "$r")" || return 1
      if [ "$ap" = true ]; then surf+="${surf:+ }$r"; fi
    done
    if declare -F ans_groups_touched >/dev/null; then
      groups="$(printf '%s\n' "$files" | ans_groups_touched "$pol")" || return 1
      for r in $groups; do surf+="${surf:+ }ansible:$r"; done
    fi
    [ -n "$surf" ] || continue
    pr="$(grep -o '(#[0-9]*)' <<<"$subj" | tail -1 | tr -d '(#)')"
    printf '%s\t%s\t%s\t%s\t%s\n' "${c:0:8}" "$ct" "${pr:--}" "$surf" "$subj"
  done < <(git -C "$repo" log -n 40 --format='%H%x09%ct%x09%s' "$base..$head" --)
}
# mgmt_apply_blocked_prom <apply-dir> <applied-rev> <master-sha> → the series, from the files the loop
# keeps: refused-rev + refused-desc (every refusal), refused-outside (an allowlist refusal's addresses),
# unapplied.tsv (mgmt_unapplied_rows under a "#<base>..<head>" line — read only while it names THIS span,
# so a human stamp retires it without a write).
mgmt_apply_blocked_prom() {
  local adir="$1" a="$2" sha="$3" r desc c ct pr surf subj
  r="$(cat "$adir/refused-rev" 2>/dev/null)"
  echo "# HELP mgmt_apply_refused_info 1 while a refusal stands: the refused sha, the box's reason, the next step for a human."
  echo "# TYPE mgmt_apply_refused_info gauge"
  if [ -n "$r" ]; then
    desc="$(sed -n 1p "$adir/refused-desc" 2>/dev/null)"
    printf 'mgmt_apply_refused_info{sha="%s",reason="%s",next="%s"} 1\n' \
      "$(_mgmt_lbl "$r" 8)" "$(_mgmt_lbl "${desc:-not recorded}")" "$(_mgmt_lbl "$(mgmt_refusal_next "$desc")" 200)"
  fi
  echo "# HELP mgmt_apply_refused_address 1 per address outside the apply allowlist in the standing refusal (at most 25)."
  echo "# TYPE mgmt_apply_refused_address gauge"
  if [ -n "$r" ] && [ -s "$adir/refused-outside" ]; then
    while IFS= read -r c; do
      [ -n "$c" ] && printf 'mgmt_apply_refused_address{address="%s"} 1\n' "$(_mgmt_lbl "$c")"
    done <"$adir/refused-outside" | sort -u | head -n 25
  fi
  echo "# HELP mgmt_apply_unapplied_commit_timestamp_seconds Commit time of each master commit past the applied baseline that touches a surface the box applies (at most 40)."
  echo "# TYPE mgmt_apply_unapplied_commit_timestamp_seconds gauge"
  if [ -n "$a" ] && [ -n "$sha" ] && [ "$a" != "$sha" ] && [ "$(sed -n 1p "$adir/unapplied.tsv" 2>/dev/null)" = "#$a..$sha" ]; then
    sed 1d "$adir/unapplied.tsv" | while IFS=$'\t' read -r c ct pr surf subj; do
      case "$ct" in ''|*[!0-9]*) continue ;; esac
      printf 'mgmt_apply_unapplied_commit_timestamp_seconds{sha="%s",pr="%s",surface="%s",subject="%s"} %s\n' \
        "$(_mgmt_lbl "$c" 8)" "$(_mgmt_lbl "$pr" 8)" "$(_mgmt_lbl "$surf" 60)" "$(_mgmt_lbl "$subj" 110)" "$ct"
    done
  fi
  return 0
}

# mgmt_roots_touched_at <repo-dir> <ref> <files…via stdin> → mgmt_roots_touched over the policy AT
# <ref> (a temp copy, cleaned up); the classifier's rc survives the cleanup — never end a subshell
# in `rm -f` and read its status (the #1631 fail-open).
mgmt_roots_touched_at() {
  local pol rc
  pol="$(mgmt_policy_load "$1" "$2")" || return 1
  mgmt_roots_touched "$pol"; rc=$?
  rm -f "$pol"
  return $rc
}

# ── the ROUTER surface's classifier (ADR-152 step 1; mgmt-router-verdict.sh posts the verdict) ──
# Here, not in the verdict script, because the `opnsense-test-vm` context has the same scope split
# as `management-sentinel` (docs/management-box.md §MB3): the in-cluster iac-sentinel run posts the
# n/a success for heads touching no router path, the box judges the rest — ONE classifier, read by
# both, from the same master copy of the policy. Fixture-tested by mgmt/scripts/mgmt-router-test.sh.
# mgmt_router_globs <policy> → one glob per line (`*` stays inside a path segment, `**` crosses);
# rc 1 when the list is unreadable or empty — the caller judges nothing then (never "n/a").
mgmt_router_globs() {
  local out
  out="$(mgmt_policy_get "$1" '.router_test_vm.paths[]?')" || return 1
  [ -n "$out" ] || return 1
  printf '%s\n' "$out"
}
# _mgmt_glob_ere <glob> → an anchored ERE. The policy's globs use path characters, `*` and `**` only;
# anything else regex-special is refused (rc 1) rather than half-escaped.
_mgmt_glob_ere() {
  local g="$1"
  case "$g" in *[]\[+?^\$\(\)\{\}\|\\]*) echo "policy: unsupported character in router glob '$g'" >&2; return 1 ;; esac
  g="${g//./\\.}"; g="${g//\*\*/@@}"; g="${g//\*/[^/]*}"; g="${g//@@/.*}"
  printf '^%s$' "$g"
}
# mgmt_router_touched <policy> — changed file paths on stdin → the router paths among them; rc 1 = policy unreadable
mgmt_router_touched() {
  local globs g re=""
  globs="$(mgmt_router_globs "$1")" || { echo "policy: router_test_vm.paths unreadable/empty ($1)" >&2; return 1; }
  while IFS= read -r g; do
    [ -n "$g" ] || continue
    g="$(_mgmt_glob_ere "$g")" || return 1
    re="${re:+$re|}($g)"
  done <<<"$globs"
  grep -E -- "$re" || true
}
# mgmt_router_touched_at <repo-dir> <ref> <files…via stdin> → mgmt_router_touched over the policy AT
# <ref>; the rc survives the temp copy's cleanup (the same shape as mgmt_roots_touched_at).
mgmt_router_touched_at() {
  local pol rc
  pol="$(mgmt_policy_load "$1" "$2")" || return 1
  mgmt_router_touched "$pol"; rc=$?
  rm -f "$pol"
  return $rc
}
mgmt_root_dir()   { mgmt_policy_get "$1" ".roots.\"$2\".dir"; }
# mgmt_root_excludes <policy> <root> <checkout-root-dir> → "-exclude=<addr>" args for every state
# resource of a type in roots[X].plan_exclude_types (github: the admin-only repo settings). Reads
# the STATE's address list (never the PR tree) — the exclusion set cannot be widened by a head.
# rc 1 when the policy or the state list cannot be read — the caller fails the plan rather than
# running it un-excluded (a silently empty exclusion set is the #1631 fail-open class).
mgmt_root_excludes() {
  local pol="$1" root="$2" dir="$3" t types_out addrs
  local -a types
  types_out="$(mgmt_policy_get "$pol" ".roots.\"$root\".plan_exclude_types[]?")" || return 1
  [ -n "$types_out" ] || return 0
  mapfile -t types <<<"$types_out"
  addrs="$( cd "$REPO" && tofu -chdir="$dir" state list 2>/dev/null )" || return 1
  printf '%s\n' "$addrs" \
    | while IFS= read -r addr; do for t in "${types[@]}"; do case "$addr" in "$t".*) printf -- '-exclude=%s\n' "$addr" ;; esac; done; done
}
mgmt_root_apply() { mgmt_policy_get "$1" ".roots.\"$2\".apply // false"; }
# mgmt_root_split <policy> <root> → the root's `apply_split` switch: `on` | `off` (absent = off). rc 1 = the
# policy is unreadable — the apply loop refuses, never reads that as either value.
mgmt_root_split() { mgmt_policy_get "$1" ".roots.\"$2\".apply_split // \"off\""; }
# mgmt_root_exclude_note <policy> <root> → the human line the verdict prints beside "not planned"
mgmt_root_exclude_note() { mgmt_policy_get "$1" ".roots.\"$2\".plan_exclude_note // \"\""; }

# mgmt_stage1 <policy> <repo-dir> <base-sha> <head-sha> → prints hits "rule<TAB>file<TAB>detail",
# one per line; exit 0 with no output = clean; rc 1 = the classifier could not read the policy (no
# verdict — the caller skips the head, never treats it as clean). Pure: reads the trees/diff as
# DATA, executes nothing.
# Only files inside a touched root's dir are judged (foreign roots + non-tofu paths are not this
# box's business). Checks: deny_paths (basename glob), symlinks in the head tree, deny_patterns
# over ADDED lines of the diff.
mgmt_stage1() {
  local pol="$1" repo="$2" base="$3" head="$4"
  local -a files roots dirs denyp denyre
  # EVERY read below is `$(…) || return 1` — never `mapfile < <(…)`, which discards the producer's
  # rc: a failed git diff / policy read would otherwise judge the head CLEAN (empty file list, no
  # dirs, no deny rules) — the #1631 fail-open class, second round.
  local files_out roots_out dirs_out denyp_out denyre_out r
  # The file list is EVERY file any commit in base..head touched, unioned with the endpoint
  # diff (2026-09-28, review on PR#2087 — the sibling of mgmt-apply.sh's span read): a denied
  # file added and reverted inside one span nets to zero at the endpoints and would otherwise
  # never reach the deny rules below. Both reads fail closed.
  local log_out
  files_out="$(git -C "$repo" diff --name-only "$base" "$head" --)" || return 1
  log_out="$(git -C "$repo" log --name-only --format= "${base}..${head}" -- 2>/dev/null)" || return 1
  files_out="$(printf '%s\n%s\n' "$files_out" "$log_out" | grep . | sort -u || true)"
  [ -n "$files_out" ] || return 0
  mapfile -t files <<<"$files_out"
  roots_out="$(printf '%s\n' "${files[@]}" | mgmt_roots_touched "$pol")" || return 1   # classifier failed: no verdict
  [ -n "$roots_out" ] || return 0
  mapfile -t roots <<<"$roots_out"
  dirs_out="$(for r in "${roots[@]}"; do mgmt_root_dir "$pol" "$r" || exit 1; done)" || return 1
  mapfile -t dirs <<<"$dirs_out"
  denyp_out="$(mgmt_policy_get "$pol" '.deny_paths[]?')" || return 1
  denyre_out="$(mgmt_policy_get "$pol" '.deny_patterns[]?')" || return 1
  denyp=(); [ -n "$denyp_out" ] && mapfile -t denyp <<<"$denyp_out"
  denyre=(); [ -n "$denyre_out" ] && mapfile -t denyre <<<"$denyre_out"
  # admit_shapes: the rule-shaped exceptions INSIDE a denied file (ADR-131 amended 2026-09-27). Read
  # from the policy like every rule — absent = none admitted. An admitted file prints an
  # `admitted` line instead of its deny_paths hit; the sentinel separates the two.
  local admit_out admit_pin=0
  admit_out="$(mgmt_policy_get "$pol" '.admit_shapes[]?')" || return 1
  [ -n "$admit_out" ] && grep -qx 'provider-pin' <<<"$admit_out" && admit_pin=1
  local f inside d pat mode base_f
  local -a judged=()
  for f in "${files[@]}"; do
    inside=0
    for d in "${dirs[@]}"; do case "$f" in "$d"/*) inside=1 ;; esac; done
    [ $inside = 1 ] || continue
    judged+=("$f")
    base_f="${f##*/}"
    for pat in "${denyp[@]}"; do
      # shellcheck disable=SC2254
      case "$base_f" in $pat)
        if [ $admit_pin = 1 ] && mgmt_provider_pin_shape "$repo" "$base" "$head" "$f"; then
          printf 'admitted\t%s\tprovider-pin (deny_paths %s)\n' "$f" "$pat"
        else
          printf 'deny_paths\t%s\t%s\n' "$f" "$pat"
        fi ;;
      esac
    done
    mode="$(git -C "$repo" ls-tree "$head" -- "$f" 2>/dev/null | awk '{print $1}')"
    [ "$mode" = "120000" ] && printf 'symlink\t%s\t%s\n' "$f" "mode 120000 in the head tree"
  done
  [ ${#judged[@]} -gt 0 ] || return 0
  # ADDED lines over the judged files, tagged by file — from the endpoint diff AND from every
  # commit's own diff across the span (`git log -p`), because a denied PATTERN added and reverted
  # inside one span is invisible at the endpoints (review on PR#2087, 2026-09-28 — the sibling of
  # the span-wide file list above). Both reads fail closed; hits are de-duplicated at the end.
  local scan cur=""
  scan="$(git -C "$repo" diff --no-color --unified=0 "$base" "$head" -- "${judged[@]}")" || return 1
  local scan_log
  scan_log="$(git -C "$repo" log -p --no-color --unified=0 --format= "${base}..${head}" -- "${judged[@]}" 2>/dev/null)" || return 1
  scan="$(printf '%s\n%s\n' "$scan" "$scan_log")"
  local hits_out=""
  while IFS= read -r line; do
    case "$line" in
      +++\ b/*) cur="${line#+++ b/}"; continue ;;
      +++\ *|---\ *) continue ;;
      +*) line="${line#+}"
          for pat in "${denyre[@]}"; do
            if [ -n "$line" ] && grep -Eq -- "$pat" <<< "$line"; then
              hits_out="${hits_out}deny_patterns"$'\t'"${cur}"$'\t'"${pat}"$'\n'
            fi
          done ;;
    esac
  done <<< "$scan"
  [ -n "$hits_out" ] && printf '%s' "$hits_out" | sort -u
  return 0
}

# ── tofu ───────────────────────────────────────────────────────────────────────────────────────
# mgmt_plan_root <checkout> <policy> <root> <plan-out> [lock:true|false] [plan flags…] → rc 0 no-changes / 2
# changes / 1 error (stderr+stdout captured to <plan-out>.log). main = local state via -state=; a root
# with backend.tf = tofu-state-env.sh in a subshell (the mgmt-probe.sh pattern). The optional plan
# flags are the runner recreate's scope (`-target=<vm> -replace=<vm>`, mgmt/scripts/mgmt-runner.sh) —
# never beside the root's plan_exclude_types: `-target` and `-exclude` cannot be combined, and a
# `-replace` beside `-exclude` is silently ignored (docs/runbook.md §Recreating a Talos VM), so that
# pair is an error here, not a plan.
# An `-exclude=<address>` flag is the apply loop's split step (mgmt_split_step): it MERGES with the
# policy's own excludes and lands in <plan-out>.excluded with them; any other flag beside ANY exclude
# (the policy's or a passed one) is that same error.
# ⚠ EXECUTION SURFACE (review finding on homelab#1619): <checkout> may be an UNTRUSTED PR
# worktree. Nothing of it is ever executed — tofu is the one $REPO's devbox.lock pins (the loop's
# own clone, reset to origin/master each run; read as DATA by mgmt_tree_path, devbox never runs —
# FU-305), it runs FROM $REPO and is pointed at the worktree by ABSOLUTE -chdir; the state-env
# script is $REPO's copy, never the worktree's. Stage 1 judges the tofu tree only, and this is
# what makes that sufficient. The head's own devbox.lock/devbox.json are never read.
mgmt_plan_root() {
  local co="$1" pol="$2" root="$3" out="$4" lock="${5:-false}" dir rel logf varfile stateargs
  local -a pflags=("${@:6}")
  logf="$out.log"
  # an unreadable/empty dir would plan "$co/" — the repo root, no .tf files, "No changes": fail-open
  rel="$(mgmt_root_dir "$pol" "$root")" && [ -n "$rel" ] && [ "$rel" != null ] || { echo "dir of root $root unreadable from the policy — refusing to plan" >"$logf"; return 1; }
  dir="$co/$rel"
  [ -n "${REPO:-}" ] && [ -f "$REPO/devbox.json" ] || { echo "REPO unset or not a checkout — refusing to run tooling from the plan tree" >"$logf"; return 1; }
  command -v tofu >/dev/null 2>&1 || { echo "tofu is not on PATH — the box resolves it from $REPO/devbox.lock (mgmt_tree_path; the loop's log says why it could not)" >"$logf"; return 1; }
  varfile=""; [ -n "${TOFU_VAR_DIR:-}" ] && [ -f "$TOFU_VAR_DIR/$root.tfvars" ] && varfile="-var-file=$TOFU_VAR_DIR/$root.tfvars"
  stateargs=""
  if [ ! -f "$dir/backend.tf" ]; then
    [ -n "${MGMT_STATE_DIR:-}" ] || { echo "MGMT_STATE_DIR unset — cannot plan $root" >"$logf"; return 1; }
    [ -s "$MGMT_STATE_DIR/$root/terraform.tfstate" ] || { echo "no state at $MGMT_STATE_DIR/$root/terraform.tfstate — refusing to plan against an empty state (it would plan to CREATE the world)" >"$logf"; return 1; }
    stateargs="-state=$MGMT_STATE_DIR/$root/terraform.tfstate"
  fi
  mkdir -p "${TF_PLUGIN_CACHE_DIR:-/var/lib/mgmt/plugin-cache}"; export TF_PLUGIN_CACHE_DIR="${TF_PLUGIN_CACHE_DIR:-/var/lib/mgmt/plugin-cache}"
  (
    set +u
    cd "$REPO" || exit 1   # the TRUSTED tree: scripts/ + the tofu pin from origin/master
    if [ -f "$dir/backend.tf" ]; then
      TOFU_STATE_ROOT_DIR="$dir" . "$REPO/scripts/tofu-state-env.sh" >/dev/null 2>&1 || { echo "tofu-state-env.sh failed for $root" >&2; exit 1; }
    fi
    # per-root env hook from the TRUSTED tree (mgmt/scripts/mgmt-root-env/<root>.sh) — e.g. github's App keys
    [ -f "$REPO/mgmt/scripts/mgmt-root-env/$root.sh" ] && . "$REPO/mgmt/scripts/mgmt-root-env/$root.sh"
    tofu -chdir="$dir" init -input=false -lockfile=readonly -lock=false >/dev/null 2>&1 \
      || { echo "tofu init failed for $root" >&2; tofu -chdir="$dir" init -input=false -lockfile=readonly -lock=false 2>&1 | tail -5 >&2; exit 1; }
    excl_out="$(mgmt_root_excludes "$pol" "$root" "$dir")" || { echo "plan_exclude_types for $root could not be resolved (policy or state list unreadable) — not planning un-excluded" >&2; exit 1; }
    excludes=(); [ -n "$excl_out" ] && mapfile -t excludes <<<"$excl_out"
    scope=(); for f in "${pflags[@]}"; do case "$f" in -exclude=?*) excludes+=("$f") ;; *) scope+=("$f") ;; esac; done
    if [ ${#scope[@]} -gt 0 ] && [ ${#excludes[@]} -gt 0 ]; then
      echo "plan flags (${scope[*]}) beside an -exclude for $root (plan_exclude_types or a passed one) — -target/-replace never ride beside -exclude; not planning" >&2; exit 1
    fi
    # what this plan did NOT judge — the verdict must say so (a reviewer reads the comment, not the policy)
    printf '%s\n' "${excludes[@]#-exclude=}" | grep -v '^$' > "$out.excluded" || true
    # every address in state — the verdict's "not planned" set is this minus what the plan carried,
    # so an exclusion's DEPENDENTS (tofu excludes them too, silently) are named as well
    tofu -chdir="$dir" state list 2>/dev/null | sort > "$out.state" || true
    # shellcheck disable=SC2086
    # -no-color: the verdict quotes this log's tail — ANSI escapes made the first cloudflare
    # failure unreadable in the PR comment (homelab#1634)
    tofu -chdir="$dir" plan -no-color -detailed-exitcode -input=false -lock="$lock" -out="$out" $stateargs $varfile "${excludes[@]}" "${scope[@]}"
  ) >"$logf" 2>&1
  local rc=$?
  case $rc in 0|2) return $rc ;; *) return 1 ;; esac
}

# mgmt_plan_changes <checkout> <policy> <root> <plan-out> → lines "address<TAB>actions" for every
# resource change that is not a no-op (actions joined by '+', e.g. delete+create = replace).
# ⚠ Returns 1 (and prints why on stderr) when `tofu show -json` fails — the caller MUST treat that
# as a failed verdict, never as "no changes". The 2026-09-13 false negative: the github root's
# plan file embeds an ENCRYPTED state snapshot, `show` ran without TF_ENCRYPTION (only the plan
# subshell sourced the state env), failed with stderr suppressed, and an empty list was counted as
# +0 ~0 -0 on homelab#1617 while the plan had exit code 2. Same env as the plan, same subshell.
mgmt_plan_changes() {
  local co="$1" pol="$2" root="$3" out="$4" rel dir json
  rel="$(mgmt_root_dir "$pol" "$root")" && [ -n "$rel" ] && [ "$rel" != null ] || { echo "plan summary FAILED for $root: dir unreadable from the policy" >&2; return 1; }
  dir="$co/$rel"
  json="$(
    set +u
    cd "$REPO" || exit 1
    if [ -f "$dir/backend.tf" ]; then
      TOFU_STATE_ROOT_DIR="$dir" . "$REPO/scripts/tofu-state-env.sh" >/dev/null 2>&1 || { echo "tofu-state-env.sh failed for $root (show)" >&2; exit 1; }
    fi
    [ -f "$REPO/mgmt/scripts/mgmt-root-env/$root.sh" ] && . "$REPO/mgmt/scripts/mgmt-root-env/$root.sh"
    tofu -chdir="$dir" show -json "$out" 2>&1
  )" || { echo "plan summary FAILED for $root: $(printf '%s' "$json" | grep -v '^\s*$' | tail -2 | tr '\n' ' ' | cut -c1-300)" >&2; return 1; }
  printf '%s' "$json" | mgmt_plan_digest "$out" \
    || { echo "plan summary FAILED for $root: show -json produced no resource_changes" >&2; return 1; }
}
# mgmt_plan_digest <plan-out> <`tofu show -json` on stdin> → writes the side channels beside
# <plan-out> ($out.planned / .outputs / .install.json / .talos) and prints the changed-resource
# lines "address<TAB>actions". rc 1 when the JSON carries no resource_changes. Pure — the fixture
# tests (mgmt/scripts/mgmt-policy-test.sh) feed it synthetic plans.
mgmt_plan_digest() {
  local out="$1" json rc
  json="$(mktemp)"; cat >"$json"
  _mgmt_plan_digest "$out" "$json"; rc=$?
  rm -f "$json"; return $rc
}
_mgmt_plan_digest() {
  local out="$1" json="$2"
  jq -e '.resource_changes' "$json" >/dev/null 2>&1 || return 1
  # side channel for the verdict: every address the plan carried (no-ops included) — see mgmt_plan_root's $out.state
  jq -r '.resource_changes[]?.address' "$json" | sort > "$out.planned"
  # second side channel: the OUTPUT changes. A plan can have exit code 2 with every resource a
  # no-op — an output-only plan ("You can apply this plan to save these new output values … without
  # changing any real infrastructure"), which is what a new `output` block produces. Read as
  # resource changes alone that is rc=2 with an empty summary, i.e. the INCONSISTENT verdict the
  # #1629 rule installed against a silent zero — and it fired on the first such PR (#1774, the
  # `node_install_targets` output, 2026-09-18). NAMES AND ACTIONS ONLY: an output's VALUE is
  # exactly the kind of live detail the verdict never carries off the box (the #1635 rule).
  jq -r '.output_changes // {} | to_entries[] | select(.value.actions != ["no-op"]) | [.key, (.value.actions | join("+"))] | @tsv' "$json" > "$out.outputs"
  # third side channel, LOCAL ONLY: node_install_targets' before/after (ADR-132 §MB4 layer 2 — the
  # install-impact line). The VALUES stay in this file on the box; mgmt_install_impact reads it and
  # the verdict carries node names + field names only. `null` = the plan has no such output.
  jq -c '.output_changes.node_install_targets // null' "$json" > "$out.install.json"
  # eighth side channel, LOCAL ONLY: the `kubernetes_version` output's change (tofu/outputs.tf) — what
  # makes a Kubernetes version move readable from a plan at all (it otherwise shows only as config
  # applies whose content never leaves the box). mgmt_substrate_shapes reads it (ADR-180, §MB6).
  # `null` = the plan has no such output.
  jq -c '.output_changes.kubernetes_version // null' "$json" > "$out.kver"
  # fourth side channel, LOCAL ONLY: the Talos config applies the plan would make — the apply
  # loop's precondition (mgmt_talos_gate) reads it. "address<TAB>actions<TAB>node<TAB>apply_mode",
  # apply_mode `(unknown)` when known only after apply, `(unset)` when absent (a delete, or a
  # provider/config without the attribute — package A's `apply_mode = "no_reboot"` is what sets it).
  jq -r '.resource_changes[]? | select(.type == "talos_machine_configuration_apply" and .change.actions != ["no-op"])
    | [.address, (.change.actions | join("+")), ((.index // "") | tostring),
       (if ((.change.after_unknown // {}) | if type == "object" then .apply_mode else false end) == true then "(unknown)"
        else ((.change.after // {}).apply_mode // "(unset)") end)] | @tsv' "$json" > "$out.talos"
  # seventh side channel, LOCAL ONLY: the helm_release changes the plan would make — the helm gate
  # (mgmt_helm_gate) and the apply bracket (mgmt/scripts/mgmt-helm.sh, FU-301) read it.
  # "address<TAB>actions<TAB>release<TAB>namespace<TAB>from-version<TAB>to-version<TAB>values" — names and
  # chart versions only (a version is no secret; values never enter this file). The last column is ONE
  # WORD about the release's user values (`values`, `set`, `set_list`, `set_sensitive`, `set_wo`): `same`
  # when the plan leaves them as they are, `changed` otherwise — also when one of them is known only
  # after apply. `after_unknown` mirrors the value's SHAPE: a known list reads `[false]`, a known block
  # list `[{name: false, …}]` — only a `true` LEAF anywhere under the key is "known after apply" (the
  # default-backfill gate below reads it the same way). A row's `bump: patch` (mgmt_helm_gate) reads
  # the word: a version bump that also moves values is not a patch upgrade.
  jq -r '.resource_changes[]? | select(.type == "helm_release" and .change.actions != ["no-op"])
    | (["values", "set", "set_list", "set_sensitive", "set_wo"]) as $vk
    | [.address, (.change.actions | join("+")),
       ((.change.after // .change.before // {}).name // ""), ((.change.after // .change.before // {}).namespace // ""),
       ((.change.before // {}).version // "-"), ((.change.after // {}).version // "-"),
       (if ((.change.after_unknown // {}) as $u | ($u | type) == "object" and any($vk[]; [$u[.] | .. | select(. == true)] | length > 0))
           or ([(.change.before // {})[$vk[]]] != [(.change.after // {})[$vk[]]])
        then "changed" else "same" end)] | @tsv' "$json" > "$out.helm"
  # fifth side channel: every MANAGED resource type the plan carries (no-ops and deletes included —
  # i.e. every type in state or config) — what mgmt_schema_upgrades compares on a provider-pin head
  jq -r '[.resource_changes[]? | select(.mode == "managed") | .type] | unique[]' "$json" > "$out.types"
  # sixth side channel, LOCAL ONLY: the whole `show -json` — before/after VALUES included, so it
  # never leaves the box (the #1635 rule). mgmt_plan_default_backfill reads it on a provider-pin head.
  cp -f "$json" "$out.json"
  jq -r '.resource_changes[]? | select(.change.actions != ["no-op"]) | [.address, (.change.actions | join("+"))] | @tsv' "$json"
}
# mgmt_plan_outputs <plan-out> → lines "output<TAB>actions" for every output whose value the plan
# changes; empty when none. Written by mgmt_plan_changes — call it first (an absent file here means
# the summary never ran, and the caller has already failed the verdict on that).
mgmt_plan_outputs() {
  [ -s "$1.outputs" ] && cat "$1.outputs" || return 0
}
# mgmt_install_impact <plan-out> → the install-time diff of this plan, one line per affected node:
#   "<node>\t<kind>\t<fields, comma-joined>\t<fields whose value is known only after apply>"
# kind: new (the head declares a node the applied state does not) | gone (it drops one) | changed.
# Fields, named — never valued: schematic, installer, version, install disk, EPHEMERAL, role.
# BEFORE is the applied state's value (what master last delivered), AFTER is the head's — so a
# node that was ALREADY drifted from live does not show up here; that is the belt's job (§MB2).
# A field present in only one side is skipped: an output that GROWS a field is not a fleet-wide
# reinstall. Whole-output unknown → one line "*\tunknown\t\t". rc 1 = no side channel / no
# output (the plan carries no node_install_targets) — the caller says "unreadable", never "none".
mgmt_install_impact() {
  local f="$1.install.json"
  [ -s "$f" ] || return 1
  [ "$(cat "$f")" != null ] || return 1
  jq -r '
    def fname: {schematic:"schematic", installer:"installer", version:"version",
                install_disk:"install disk", ephemeral:"EPHEMERAL", role:"role"}[.] // .;
    def fields: ["schematic","installer","version","install_disk","ephemeral","role"];
    . as $c
    | if ($c.after_unknown == true) then "*\tunknown\t\t"
      else
        (($c.before // {}) | keys) as $bk | (($c.after // {}) | keys) as $ak
        | (($bk + $ak) | unique)[] as $n
        | ($c.before[$n]) as $b | ($c.after[$n]) as $a
        | ($c.after_unknown | if type == "object" then .[$n] else null end) as $u
        | if $b == null then [$n, "new", "", ""] | @tsv
          elif ($a == null and $u == null) then [$n, "gone", "", ""] | @tsv
          else
            [ fields[] as $k | select(($u == true) or (($u|type) == "object" and ($u[$k] // false) != false)) | $k ] as $unk
            | [ fields[] as $k | select(($unk | index($k))
                or (($b | has($k)) and (($a // {}) | has($k)) and ($b[$k] != $a[$k]))) | $k ]
            # the installer URL is DERIVED from schematic + version (+ platform): name it only when
            # it moves on its own (the platform half, the ADR-014 ghost class)
            | (if (index("schematic") or index("version")) then map(select(. != "installer")) else . end) as $ch
            | if ($ch | length) == 0 then empty
              else [$n, "changed", ([$ch[] | fname] | join(", ")), ([$unk[] | fname] | join(", "))] | @tsv end
          end
      end' "$f"
}
# mgmt_install_after <plan-out> <node…> → JSON {node: <after value>} for the named nodes whose after
# value is fully known — the NODE_TARGETS_JSON shape mgmt-probe.sh's check_nodes reads. Local only.
mgmt_install_after() {
  local f="$1.install.json"; shift
  jq -c '. as $c | [$ARGS.positional[] as $n
      | select(($c.after[$n] // null) != null
               and ((($c.after_unknown // {}) | if type == "object" then .[$n] else null end) // null) == null)
      | $n] | map({key: ., value: $c.after[.]}) | from_entries' "$f" --args "$@"
}
# mgmt_plan_not_planned <plan-out> → the state addresses the plan did NOT carry (explicit excludes +
# their dependents), one per line; empty when nothing was excluded or the state list is unavailable
mgmt_plan_not_planned() {
  [ -s "$1.state" ] && [ -f "$1.planned" ] || return 0
  comm -23 "$1.state" "$1.planned"
}
# mgmt_plan_counts <changes-lines> → "add change destroy replace"
mgmt_plan_counts() {
  awk -F'\t' 'BEGIN{a=c=d=r=0} $2=="create"{a++} $2=="update"{c++} $2=="delete"{d++} $2~/\+/{r++} END{print a, c, d, r}'
}
# mgmt_plan_default_backfill <plan-out> <changes "address<TAB>actions" on stdin> → the DEFAULT-BACKFILL
# plan shape (ADR-131 amended 2026-10-04, S9 #1988; homelab#2191): every listed change is an in-place
# `update` of a managed resource whose only differences are attributes that are null (or absent) in
# `before` and carry a value in `after`, under an OBJECT (never a new array element), with nothing
# known-after-apply and no replace path — what a provider release that adds an attribute with a
# static default plans against existing state (cloudflare 5.26.0's `include_shadow_metadata = false`
# on six dns records, #2191: a plan its changelog never mentioned). Reads <plan-out>.json (the local
# `show -json`; values stay on the box) and prints "address<TAB>attribute.path" per backfilled
# attribute — NAMES only, never values. rc 0 = every listed change is a backfill; rc 1 = at least one
# is not (offenders + why on stderr) or the list is empty; rc 2 = the JSON is unreadable. Pure —
# the fixture tests (mgmt-policy-test.sh) feed it synthetic plans. A value change, a removed
# attribute, a type change, a create/delete/replace, a data source, an address the plan does not
# carry, or a NEW list/set value (an array anywhere between the anchor and the leaf, in `before` or
# in `after`) all fail it: the shape is "the new provider wrote its defaults", nothing wider.
mgmt_plan_default_backfill() {
  local out="$1" lines res
  lines="$(cat)"; [ -n "$lines" ] || return 1
  jq -e '.resource_changes | type == "array"' "$out.json" >/dev/null 2>&1 || return 2
  res="$(jq -c --arg L "$lines" '
    def leafs: [paths(type != "object" and type != "array")];
    def val($o; $p): ($o | try getpath($p) catch "\u0000unreachable");
    def anchor($b; $p): [range(0; ($p | length) + 1) | $p[:.] | select(val($b; .) != null)] | last;
    # a backfill lives under OBJECTS only: the nearest ancestor present in `before` is an object, and every
    # container `after` creates between it and the leaf is an object too (a brand-new `t: ["x"]` — key
    # absent in `before` — anchors at the root and would pass on `before` alone; review on PR#2214)
    def under_objects($b; $a; $p): (anchor($b; $p)) as $q
      | (($b | getpath($q) | type) == "object")
        and ([range(($q | length); ($p | length)) | $p[:.] as $r | select($r != $q) | ($a | getpath($r) | type)] | all(. == "object"));
    ($L | split("\n") | map(select(length > 0) | split("\t")[0]) | unique) as $want
    | [.resource_changes[]? | select(.address as $a | ($want | index($a)) != null)] as $cs
    | ($cs[] | .address as $addr | .change as $ch | ($ch.before) as $b | ($ch.after) as $a
       | if .mode != "managed" then {address: $addr, ok: false, why: "not a managed resource"}
         elif $ch.actions != ["update"] then {address: $addr, ok: false, why: ("actions " + ($ch.actions | join("+")))}
         elif (($ch.replace_paths // []) | length) > 0 then {address: $addr, ok: false, why: "replace_paths"}
         elif ([($ch.after_unknown // {}) | .. | select(. == true)] | length) > 0 then {address: $addr, ok: false, why: "a value known only after apply"}
         elif ($b | type) != "object" or ($a | type) != "object" then {address: $addr, ok: false, why: "before/after not objects"}
         else (([($a | leafs[]), ($b | leafs[])] | unique) | map(select(. as $p | val($a; $p) != val($b; $p)))) as $diff0
           # leaves only: `s: null → {x: 1}` differs at both ["s"] and ["s","x"]; a path that prefixes another differing path is not reported twice
           | ($diff0 | map(. as $p | select(([$diff0[] | select(. != $p and .[:($p | length)] == $p)] | length) == 0))) as $diff
           | ($diff | map(select(. as $p | (val($b; $p) != null) or (under_objects($b; $a; $p) | not)))) as $bad
           | if ($diff | length) == 0 then {address: $addr, ok: false, why: "an update with no attribute difference"}
             elif ($bad | length) > 0 then {address: $addr, ok: false, why: ("not null→value under an object: " + ($bad | map(map(tostring) | join(".")) | join(", ")))}
             else {address: $addr, ok: true, paths: ($diff | map(map(tostring) | join(".")))} end
         end),
      (($want - ($cs | map(.address)))[] | {address: ., ok: false, why: "not in the plan JSON"})
  ' "$out.json")" || return 2
  if printf '%s\n' "$res" | jq -e 'select(.ok | not)' >/dev/null 2>&1; then
    printf '%s\n' "$res" | jq -r 'select(.ok | not) | [.address, .why] | @tsv' >&2; return 1
  fi
  printf '%s\n' "$res" | jq -r 'select(.ok) | .address as $a | .paths[] | [$a, .] | @tsv'
}
# mgmt_apply_allowed <policy> <root> [whole] <changes-lines on stdin> → prints the addresses OUTSIDE the
# apply allowlist (empty = all allowed). apply:false roots → every address is outside.
# `whole` = the caller states that stdin is the WHOLE plan's changed set (the apply loop, the sentinel's
# verdict line); without it stdin may be a subset (mgmt_runner_admit's rest). It matters for one thing:
# an `apply_helm` row that is not `on` (`mode: shadow`, or a mode the box does not know) is inside the
# allowlist ONLY for a whole plan whose single changed address is that release — the plan its shadow read
# is about, which the loop then refuses (`helm-shadow`). Beside any other change, and for every subset
# caller, the address is OUTSIDE, exactly as before it had a row: a shadow row never lets the box apply
# the rest of a mixed plan (apply_split), nor recreate a VM beside it.
# rc 1 when the allowlist cannot be read — callers treat that as "nothing is allowed", never as
# "all allowed" (an unreadable allowlist reads as EMPTY otherwise, which here is fail-closed by
# accident — every address outside — but the caller must not mistake the rc for a verdict).
mgmt_apply_allowed() {
  local pol="$1" root="$2" whole="${3:-}" addr acts ok pat globs_out held changes n
  local -a globs
  # + the `apply_helm` rows' addresses (FU-301): inside the allowlist, then mgmt_helm_gate + the bracket
  globs_out="$(mgmt_policy_get "$pol" "(.apply_addresses.\"$root\"[]?), (.apply_helm.\"$root\"[]? | select((.mode // \"on\") == \"on\") | .address)")" || return 1
  held="$(mgmt_policy_get "$pol" ".apply_helm.\"$root\"[]? | select((.mode // \"on\") != \"on\") | .address")" || return 1
  globs=(); [ -n "$globs_out" ] && mapfile -t globs <<<"$globs_out"
  changes="$(grep . || true)"; n="$(grep -c . <<<"$changes" || true)"
  while IFS=$'\t' read -r addr acts; do
    [ -n "$addr" ] || continue
    ok=0
    for pat in "${globs[@]}"; do
      # shellcheck disable=SC2254
      case "$addr" in $pat) ok=1 ;; esac
    done
    # a row that is not `on`: an exact address (never a glob), and only when it is the whole plan
    [ $ok = 1 ] || { [ "$whole" = whole ] && [ "$n" = 1 ] && grep -qxF -- "$addr" <<<"$held" && ok=1; }
    [ $ok = 1 ] || printf '%s\n' "$addr"
  done <<<"$changes"
}

# mgmt_talos_gate <policy> <root> <plan-out> → the PRECONDITION on the Talos config applies inside
# the apply allowlist (docs/management-box.md §MB3 "Talos config applies"). Prints one refusal per
# offending change, "rule<TAB>address<TAB>detail"; empty = every one may be applied unattended.
#   talos-action        not an in-place `update` — a create is an onboarding, a delete/replace a
#                       node leaving: both human (the onboard-metal-node / reinstall windows)
#   talos-apply-mode    the planned `apply_mode` is not `no_reboot` — a config Talos may reboot
#                       for is a window, never a loop apply (§MB4 item 4). `(unset)` until the
#                       resources declare it, so the loop refuses before package A lands
#   talos-role-unknown  the node's role is not readable from the plan's node_install_targets
#   talos-controlplane  the node's declared role is controlplane and the root's
#                       `apply_controlplane_config` toggle is not true (default false — the
#                       2026-09-20 CP apply took the API path down while every node read Ready)
# Reads the $out.talos and $out.install.json side channels (mgmt_plan_digest). rc 1 = the side
# channel or the toggle is unreadable — the caller refuses, never reads that as "no Talos change".
mgmt_talos_gate() {
  local pol="$1" root="$2" out="$3" cp addr acts node mode role
  [ -f "$out.talos" ] || { echo "talos side channel missing ($out.talos)" >&2; return 1; }
  [ -s "$out.talos" ] || return 0
  cp="$(mgmt_policy_get "$pol" ".roots.\"$root\".apply_controlplane_config // false")" || return 1
  while IFS=$'\t' read -r addr acts node mode; do
    [ -n "$addr" ] || continue
    if [ "$acts" != update ]; then printf 'talos-action\t%s\t%s\n' "$addr" "$acts"; continue; fi
    if [ "$mode" != no_reboot ]; then printf 'talos-apply-mode\t%s\tapply_mode=%s\n' "$addr" "$mode"; continue; fi
    role=""
    [ -s "$out.install.json" ] && role="$(jq -r --arg n "$node" \
      'if type == "object" then ((.after // {})[$n].role // (.before // {})[$n].role // "") else "" end' "$out.install.json" 2>/dev/null)"
    case "$role" in
      worker) ;;
      controlplane) [ "$cp" = true ] || printf 'talos-controlplane\t%s\tapply_controlplane_config=%s\n' "$addr" "$cp" ;;
      *) printf 'talos-role-unknown\t%s\tnode %s not in node_install_targets\n' "$addr" "${node:-?}" ;;
    esac
  done <"$out.talos"
  return 0
}

# mgmt_talos_nodes <plan-out> → the nodes the plan's Talos config applies configure, "n1,n2" (sorted,
# unique; empty = none): the third column of the $out.talos side channel — the resource's for_each
# key, which is the node's name (the key mgmt_talos_gate reads node_install_targets by). The post-check
# hands the list to `compare --node`, so a key that is not a plain node name is DROPPED, never passed:
# a node that is not named gets no consequence bin and its alerts stay NEW (fail closed).
mgmt_talos_nodes() {
  [ -s "$1.talos" ] || return 0
  cut -f3 "$1.talos" | grep -E '^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$' | sort -u | paste -sd, -
  return 0
}

# mgmt_helm_gate <policy> <root> <plan-out> <changes on stdin> → the PRECONDITION on an unattended
# `helm_release` apply (FU-301, docs/management-box.md §MB3 "Helm release applies"). One refusal per
# offending change, "rule<TAB>address<TAB>detail"; empty = the bracket may run.
#   helm-not-listed  the release is not an `apply_helm.<root>` row (mgmt_apply_allowed already refuses
#                    it — repeated here so the gate holds on its own)
#   helm-action      not an in-place `update` — an install or an uninstall of a substrate release is human
#   helm-bump        the row carries `bump: patch` and the change is not a PATCH UPGRADE: the chart version
#                    must move X.Y.Z → X.Y.Z' with Z' > Z (same major and minor; no pre-release, no
#                    downgrade, no unchanged version) and the release's user values must stay as they are
#                    (the side channel's last column). A minor, a major or a values change of such a
#                    release is a human's, in a window. Any other `bump` value refuses too (fail closed);
#                    a row without the field is not judged — the rule is the row's, never a release name
#   helm-not-alone   the plan changes anything besides ONE helm_release: the record must be about one
#                    release (two changes in one window make both records worthless — the
#                    helm-release-evidence.sh rule), and a second release would need its own lease
#   helm-shadow      the same plan shape for a release whose row is not `on` (`mode: shadow`, or a mode the
#                    box does not know): NOT `helm-not-alone`, so mgmt_split_step never takes that plan
#                    apart and the rest of it is not applied (mgmt_apply_allowed already puts the address
#                    outside there — repeated here so the gate holds on its own). ALONE in the plan a
#                    shadow row passes the gate: the loop runs its preflight reads, then refuses it
# rc 1 = the side channel or the policy is unreadable — the caller refuses, never "no helm change".
mgmt_helm_gate() {
  local pol="$1" root="$2" out="$3" addr acts n listed changes from to vals bump why mode
  [ -f "$out.helm" ] || { echo "helm side channel missing ($out.helm)" >&2; return 1; }
  changes="$(cat)"
  [ -s "$out.helm" ] || return 0
  listed="$(mgmt_policy_get "$pol" ".apply_helm.\"$root\"[]?.address")" || return 1
  n="$(printf '%s\n' "$changes" | grep -c .)"
  while IFS=$'\t' read -r addr acts _ _ from to vals; do
    [ -n "$addr" ] || continue
    grep -qxF "$addr" <<<"$listed" || { printf 'helm-not-listed\t%s\tnot an apply_helm.%s row\n' "$addr" "$root"; continue; }
    [ "$acts" = update ] || { printf 'helm-action\t%s\t%s\n' "$addr" "$acts"; continue; }
    bump="$(mgmt_policy_get "$pol" ".apply_helm.\"$root\"[] | select(.address == \"$addr\") | .bump // \"\"")" || return 1
    if [ -n "$bump" ]; then
      if [ "$bump" != patch ]; then why="row bump: $bump is not a rule the box knows"
      else why="$(mgmt_helm_patch_bump "$from" "$to" "$vals")"; fi
      [ -z "$why" ] || { printf 'helm-bump\t%s\t%s\n' "$addr" "$why"; continue; }
    fi
    [ "$n" -le 1 ] && continue
    mode="$(mgmt_policy_get "$pol" ".apply_helm.\"$root\"[] | select(.address == \"$addr\") | .mode // \"on\"")" || return 1
    if [ "$mode" = on ]; then printf 'helm-not-alone\t%s\t%s changed addresses in the plan\n' "$addr" "$n"
    else printf 'helm-shadow\t%s\tits apply_helm row is mode: %s and the plan holds %s changed addresses — nothing of it is the box'"'"'s\n' "$addr" "$mode" "$n"; fi
  done <"$out.helm"
  return 0
}
# mgmt_helm_patch_bump <from> <to> <values: same|changed> → nothing when the change is a patch upgrade
# (mgmt_helm_gate's `helm-bump`); else ONE line saying why not. Pure. Versions are plain X.Y.Z (a leading
# `v` allowed on both or neither) — anything else, a pre-release included, is not a patch upgrade.
mgmt_helm_patch_bump() {
  local from="$1" to="$2" vals="${3:-}" re='^v?([0-9]+)\.([0-9]+)\.([0-9]+)$' fM fm fp
  [[ "$from" =~ $re ]] || { echo "$from → $to: the applied version is not a plain X.Y.Z"; return 0; }
  fM="${BASH_REMATCH[1]}"; fm="${BASH_REMATCH[2]}"; fp="${BASH_REMATCH[3]}"
  [[ "$to" =~ $re ]] || { echo "$from → $to: the new version is not a plain X.Y.Z (a pre-release is not a patch)"; return 0; }
  [ "${from:0:1}" = v ] && [ "${to:0:1}" != v ] && { echo "$from → $to: the version's shape changed"; return 0; }
  [ "${from:0:1}" != v ] && [ "${to:0:1}" = v ] && { echo "$from → $to: the version's shape changed"; return 0; }
  if [ "$((10#${BASH_REMATCH[1]}))" != "$((10#$fM))" ]; then echo "$from → $to is a MAJOR bump (row bump: patch) — attended"; return 0; fi
  if [ "$((10#${BASH_REMATCH[2]}))" != "$((10#$fm))" ]; then echo "$from → $to is a MINOR bump (row bump: patch) — attended"; return 0; fi
  if [ "$((10#${BASH_REMATCH[3]}))" -lt "$((10#$fp))" ]; then echo "$from → $to is a DOWNGRADE (row bump: patch) — attended"; return 0; fi
  if [ "$((10#${BASH_REMATCH[3]}))" -eq "$((10#$fp))" ]; then echo "$from → $to: the version does not move — a values or config change, not a patch upgrade (row bump: patch) — attended"; return 0; fi
  [ "$vals" = same ] || echo "$from → $to also changes the release's values (${vals:-unread}) — not a patch upgrade alone (row bump: patch) — attended"
  return 0
}
# mgmt_helm_row <policy> <root> <address> → the `apply_helm` row as compact JSON (cap_min, engine_order…)
mgmt_helm_row() { _yq -o=json -I=0 ".apply_helm.\"$2\"[]? | select(.address == \"$3\")" "$1"; }
# mgmt_helm_row_mode <row json> → `on` (the field absent: every row before 2026-12-27) or `shadow`;
# anything else prints nothing and rc 1 — the caller refuses (an unknown mode is never read as `on`).
mgmt_helm_row_mode() {
  local m; m="$(jq -r '.mode // "on"' <<<"$1" 2>/dev/null)" || return 1
  case "$m" in on|shadow) printf '%s' "$m" ;; *) return 1 ;; esac
}
# mgmt_helm_apply_note <policy> <root> <plan-out> <changes on stdin> → ONE line when a helm change that is
# inside the allowlist will still NOT be applied by the box after merge — "rule — address: detail" for the
# first hit of mgmt_helm_gate other than `helm-not-alone` (that one the loop meets in steps, or refuses as
# it always did), else `helm-shadow` for a release whose row is `mode: shadow`. Nothing = the allowlist
# line stands. The sentinel's PR comment prints it, so a reader of a Cilium MINOR bump does not read "the
# box applies after merge" off the row that admits its patches. rc 1 = unreadable (the caller says so).
mgmt_helm_apply_note() {
  local pol="$1" root="$2" out="$3" hits hit addr row mode
  hits="$(mgmt_helm_gate "$pol" "$root" "$out")" || return 1
  hit="$(awk -F'\t' 'NF && $1 != "helm-not-alone" { print $1 " — " $2 ": " $3; exit }' <<<"$hits")"
  [ -z "$hit" ] || { printf '%s\n' "$hit"; return 0; }
  [ -s "$out.helm" ] || return 0
  while IFS=$'\t' read -r addr _; do
    [ -n "$addr" ] || continue
    row="$(mgmt_helm_row "$pol" "$root" "$addr")" || return 1
    mode="$(mgmt_helm_row_mode "$row")" || { printf 'helm row unreadable — %s: unknown mode\n' "$addr"; return 0; }
    [ "$mode" != shadow ] || { printf 'helm-shadow — %s: its apply_helm row is mode: shadow\n' "$addr"; return 0; }
  done <"$out.helm"
  return 0
}
# ── the substrate window's classifier (ADR-180, docs/management-box.md §MB6 "What counts as a substrate
# PR"; build order 1) ───────────────────────────────────────────────────────────────────────────────
# What a head changes of the cluster substrate — a Talos, Cilium or Kubernetes VERSION — read from the
# plan the sentinel already makes, never from file paths. These functions only CLASSIFY: the sentinel
# prints one line into its verdict comment from them (build order 1), and the shadow status and the
# hold ledger further down read the same rows (build order 3). Nothing here withholds anything.
MGMT_SUBSTRATE_CILIUM="helm_release.cilium"   # the Cilium release's address in `main` (tofu/cilium.tf)

# _mgmt_sub_ver <raw> → the version as it may leave the box: a leading `v` dropped, and `?` for
# anything that is not a short plain token. A version is PR-controlled text (a variable default), and
# the comment is public markdown — nothing but [0-9A-Za-z.+-] is ever echoed from it.
_mgmt_sub_ver() {
  local v="${1#v}"
  if [[ "$v" =~ ^[0-9A-Za-z][0-9A-Za-z.+-]{0,39}$ ]]; then printf '%s' "$v"; else printf '?'; fi
}
# mgmt_substrate_shapes <plan-out> [<talos node>…] → the substrate shapes this plan shows against the
# APPLIED state, one per line: "component<TAB>subject<TAB>applied<TAB>planned" (versions through
# _mgmt_sub_ver; `?` = absent, unknown until apply, or not a plain token).
#   talos       one line per NAMED node — the caller (the sentinel's install_impact) names the nodes
#               whose `version` axis moves, differs from live and is window kind upgrade; subject = node
#   cilium      the Cilium release's chart version moves (the $out.helm side channel; a values-only
#               change shows the same version twice and is no shape); subject = -
#   kubernetes  the `kubernetes_version` output's value moves (the $out.kver side channel); subject = -
# Nothing printed = no shape. rc 1 = a side channel is missing or the plan carries no
# `kubernetes_version` output (or, with nodes named, no `node_install_targets`) — the caller says
# "could not classify", never "none".
mgmt_substrate_shapes() {
  local out="$1" n b a row; shift
  [ -f "$out.helm" ] && [ -s "$out.kver" ] || return 1
  [ "$(cat "$out.kver")" != null ] || return 1
  if [ $# -gt 0 ]; then
    [ -s "$out.install.json" ] && [ "$(cat "$out.install.json")" != null ] || return 1
    for n in "$@"; do
      # `?` for an absent or unknown value, never an empty field: `read` folds empty tab fields together
      row="$(jq -r --arg n "$n" 'def s: if type == "string" and length > 0 then . else "?" end;
          [((.before // {})[$n].version | s),
          (if (.after_unknown == true) or ((.after_unknown | type) == "object" and (.after_unknown[$n] == true
                or ((.after_unknown[$n] | type) == "object" and (.after_unknown[$n].version // false) != false)))
           then "?" else ((.after // {})[$n].version | s) end)] | @tsv' "$out.install.json")" || return 1
      IFS=$'\t' read -r b a <<<"$row"
      printf 'talos\t%s\t%s\t%s\n' "$n" "$(_mgmt_sub_ver "$b")" "$(_mgmt_sub_ver "$a")"
    done
  fi
  while IFS=$'\t' read -r row _ _ _ b a _; do
    [ "$row" = "$MGMT_SUBSTRATE_CILIUM" ] && [ "$b" != "$a" ] || continue
    printf 'cilium\t-\t%s\t%s\n' "$(_mgmt_sub_ver "$b")" "$(_mgmt_sub_ver "$a")"
  done <"$out.helm"
  row="$(jq -r 'def s: if type == "string" and length > 0 then . else "?" end;
                if (.actions // ["no-op"]) == ["no-op"] then empty
                else [(.before | s), (if .after_unknown == true then "?" else (.after | s) end)] | @tsv end' "$out.kver")" || return 1
  if [ -n "$row" ]; then
    IFS=$'\t' read -r b a <<<"$row"
    b="$(_mgmt_sub_ver "$b")"; a="$(_mgmt_sub_ver "$a")"
    { [ "$b" = "$a" ] && [ "$a" != '?' ]; } || printf 'kubernetes\t-\t%s\t%s\n' "$b" "$a"
  fi
  return 0
}
# mgmt_substrate_class <from> <to> <box path: on|off> → `patch`, or `attended<TAB><why>`. Pure.
# §MB6: patch = same minor, higher patch, AND the component has a proven unattended box path;
# attended = a minor, a major, a downgrade, anything unparseable, and every component without that path.
mgmt_substrate_class() {
  local from="$1" to="$2" path="$3" re='^([0-9]+)\.([0-9]+)\.([0-9]+)$' fM fm fp
  [[ "$from" =~ $re ]] || { printf 'attended\tthe version it moves from is not a plain X.Y.Z\n'; return 0; }
  fM="${BASH_REMATCH[1]}"; fm="${BASH_REMATCH[2]}"; fp="${BASH_REMATCH[3]}"
  [[ "$to" =~ $re ]] || { printf 'attended\tthe version it moves to is not a plain X.Y.Z\n'; return 0; }
  if [ "$((10#${BASH_REMATCH[1]}))" -lt "$((10#$fM))" ] \
     || { [ "$((10#${BASH_REMATCH[1]}))" -eq "$((10#$fM))" ] && [ "$((10#${BASH_REMATCH[2]}))" -lt "$((10#$fm))" ]; } \
     || { [ "$((10#${BASH_REMATCH[1]}))" -eq "$((10#$fM))" ] && [ "$((10#${BASH_REMATCH[2]}))" -eq "$((10#$fm))" ] && [ "$((10#${BASH_REMATCH[3]}))" -le "$((10#$fp))" ]; }; then
    printf 'attended\ta downgrade\n'; return 0
  fi
  if [ "$((10#${BASH_REMATCH[1]}))" != "$((10#$fM))" ]; then printf 'attended\ta major\n'; return 0; fi
  if [ "$((10#${BASH_REMATCH[2]}))" != "$((10#$fm))" ]; then printf 'attended\ta minor\n'; return 0; fi
  [ "$path" = on ] || { printf 'attended\ta patch, but no unattended box path\n'; return 0; }
  printf 'patch\n'
}
# mgmt_substrate_change <policy> <root> <head plan-out> <master plan-out> <rollout: true|…> [<talos node>…]
#   <the head plan's changes "address<TAB>actions" on stdin>
# → what THIS head changes of the substrate, beyond master's own pending plan (§MB6: "a head is
# classified by what IT changes, never by what master still owes"). <master plan-out> is the plan of
# master ALONE against the same applied state (the provider-pin path's second plan). Lines:
#   held<TAB>component<TAB>from<TAB>to<TAB>class<TAB>why<TAB>nodes   one per (component, from, to); `from` =
#                              what master declares (its plan's value, or the applied one when master
#                              plans no move), `to` = the head's; nodes = how many (talos), else empty
#   master<TAB>component<TAB>version   master's own pending move — the same value in both plans, so not
#                              this head's change
#   pr<TAB>class<TAB>why<TAB>key      once, when anything is held: the PR's ONE class and its key — the
#                              sorted set of its held changes. attended when any change is, when it
#                              holds more than one component, or when the box would not apply the
#                              plan whole after the merge (an address outside the apply allowlist, a
#                              failing Talos or helm gate — or any of the three unreadable)
# The box path, per component, from the switches that already exist: talos = <rollout> is `true`
# (`reconcile_rollout.enabled`, machines/machines.yaml); cilium = its `apply_helm` row reads mode `on`;
# kubernetes = none until a row for its verb exists.
# Nothing printed = the head's plan shows no substrate shape. rc 1 = a plan is unreadable (the
# head's or master's side channels, a master plan with no `kubernetes_version` output).
mgmt_substrate_change() {
  local pol="$1" root="$2" out="$3" mout="$4" rollout="${5:-}" changes shapes comp subj b h m cls why key path row mode
  local outside refused="" hits note held="" own="" pr_class=patch pr_why="" ncomp
  shift 5
  changes="$(grep . || true)"
  shapes="$(mgmt_substrate_shapes "$out" "$@")" || return 1
  [ -n "$shapes" ] || return 0
  [ -f "$mout.helm" ] && [ -s "$mout.kver" ] && [ "$(cat "$mout.kver")" != null ] || return 1
  if [ $# -gt 0 ]; then [ -s "$mout.install.json" ] && [ "$(cat "$mout.install.json")" != null ] || return 1; fi
  while IFS=$'\t' read -r comp subj b h; do
    [ -n "$comp" ] || continue
    # m = what MASTER declares for this value: its own plan's planned value; the applied one when
    # master's plan does not carry it (no move planned there)
    case "$comp" in
      talos)
        m="$(jq -r --arg n "$subj" 'if (.after_unknown == true) or ((.after_unknown | type) == "object" and (.after_unknown[$n] == true
                  or ((.after_unknown[$n] | type) == "object" and (.after_unknown[$n].version // false) != false))) then "?"
              else ((.after // {})[$n].version | if type == "string" then . else "" end) end' "$mout.install.json")" || return 1
        if [ -z "$m" ]; then m="$b"; elif [ "$m" != '?' ]; then m="$(_mgmt_sub_ver "$m")"; fi ;;
      cilium)
        m="$(awk -F'\t' -v a="$MGMT_SUBSTRATE_CILIUM" '$1 == a { print $6; f = 1; exit } END { if (!f) print "" }' "$mout.helm")"
        if [ -z "$m" ]; then m="$b"; else m="$(_mgmt_sub_ver "$m")"; fi ;;
      kubernetes)
        m="$(jq -r 'if .after_unknown == true then "?" elif (.after | type) == "string" then .after else "" end' "$mout.kver")" || return 1
        if [ -z "$m" ]; then m="$b"; elif [ "$m" != '?' ]; then m="$(_mgmt_sub_ver "$m")"; fi ;;
      *) return 1 ;;
    esac
    if [ "$m" = "$h" ] && [ "$h" != '?' ]; then own="$own$comp"$'\t'"$h"$'\n'; continue; fi
    held="$held$comp"$'\t'"$m"$'\t'"$h"$'\n'
  done <<<"$shapes"
  own="$(printf '%s' "$own" | LC_ALL=C sort -u)"
  [ -z "$own" ] || awk -F'\t' '{ printf "master\t%s\t%s\n", $1, $2 }' <<<"$own"
  [ -n "$held" ] || return 0
  # (component, from, to) with its node count — talos lines repeat per node, the others are single
  held="$(printf '%s' "$held" | LC_ALL=C sort | uniq -c | awk '{ n = $1; sub(/^ *[0-9]+ /, ""); print $0 "\t" n }')"
  # would the box apply this plan WHOLE after the merge? (the verdict comment's own apply line)
  if ! outside="$(printf '%s\n' "$changes" | mgmt_apply_allowed "$pol" "$root" whole)"; then refused="the apply allowlist is unreadable"
  elif [ -n "$outside" ]; then refused="$(grep -c . <<<"$outside") address(es) outside the apply allowlist"
  elif ! hits="$(mgmt_talos_gate "$pol" "$root" "$out" 2>/dev/null)"; then refused="the Talos precondition is unreadable"
  elif [ -n "$hits" ]; then refused="$(cut -f1 <<<"$hits" | LC_ALL=C sort -u | paste -sd, -)"
  elif ! note="$(printf '%s\n' "$changes" | mgmt_helm_apply_note "$pol" "$root" "$out" 2>/dev/null)"; then refused="the helm precondition is unreadable"
  elif [ -n "$note" ]; then refused="${note%% *}"; fi
  key=""
  while IFS=$'\t' read -r comp m h subj; do
    [ -n "$comp" ] || continue
    path=off
    case "$comp" in
      talos) [ "$rollout" = true ] && path=on ;;
      cilium) row="$(mgmt_helm_row "$pol" "$root" "$MGMT_SUBSTRATE_CILIUM" 2>/dev/null)" && [ -n "$row" ] \
                && mode="$(mgmt_helm_row_mode "$row")" && [ "$mode" = on ] && path=on ;;
    esac
    IFS=$'\t' read -r cls why <<<"$(mgmt_substrate_class "$m" "$h" "$path")"
    [ "$comp" = talos ] || subj=""
    printf 'held\t%s\t%s\t%s\t%s\t%s\t%s\n' "$comp" "$m" "$h" "$cls" "${why:-}" "$subj"
    key="$key${key:+ + }$comp $m→$h"
    if [ "$cls" != patch ] && [ "$pr_class" = patch ]; then pr_class=attended; pr_why="$comp: $why"; fi
  done <<<"$held"
  ncomp="$(cut -f1 <<<"$held" | LC_ALL=C sort -u | grep -c .)"
  if [ "$ncomp" -gt 1 ]; then pr_class=attended; pr_why="$ncomp components — one release is one component"
  elif [ "$pr_class" = patch ] && [ -n "$refused" ]; then pr_class=attended; pr_why="the box would not apply this plan whole after the merge ($refused)"; fi
  printf 'pr\t%s\t%s\t%s\n' "$pr_class" "$pr_why" "$key"
}
# mgmt_substrate_line <mgmt_substrate_change's lines on stdin> → the ONE line the verdict comment
# carries in build order 1. Component names, versions (through _mgmt_sub_ver) and counts only.
# The "no change" wording says what was CHECKED, not "no version moves": a declared Talos version can
# move without a shape — on a node live already runs it on, or in a reinstall-class window (§MB6).
MGMT_SUBSTRATE_HEAD='**Substrate window** (ADR-180 — shadow mode: nothing is held and this context keeps its state):'
mgmt_substrate_line() {
  awk -F'\t' -v head="$MGMT_SUBSTRATE_HEAD" '
    $1 == "held"   { h = h (h == "" ? "" : ", ") $2 " " $3 "→" $4 ($7 != "" ? " (" $7 " node" ($7 == 1 ? "" : "s") ")" : "") }
    $1 == "master" { m = m (m == "" ? "" : ", ") $2 " " $3 }
    $1 == "pr"     { cls = $2; why = $3 }
    END {
      own = (m == "" ? "" : "master already carries " m ", not yet applied (not this head\047s change)")
      if (h == "") { printf "%s no substrate change at this head%s.\n", head, (own == "" ? " (nothing the window would hold: no node\047s Talos upgrade to a version live does not run, no Cilium chart version move, no Kubernetes version move)" : " — " own); exit }
      if (cls == "patch") rel = "class **patch**: the window\047s clock would release it"
      else rel = "class **attended**" (why == "" ? "" : " (" why ")") ": a person would release it"
      printf "%s this head changes %s — %s%s.\n", head, h, rel, (own == "" ? "" : "; " own)
    }'
}
# mgmt_substrate_unread [<why>] → the same line when the classification could not be made. Build order 1
# fails SOFT: this line, and the verdict as it would have been without the classifier.
mgmt_substrate_unread() {
  printf '%s could not classify this head%s — the verdict above is as it would be without this line.\n' "$MGMT_SUBSTRATE_HEAD" "${1:+ ($1)}"
}

# ── the substrate window's calendar (ADR-180, docs/management-box.md §MB6 "The slot"; build order 2) ──
# WHEN the slot is: `substrate_window` in the policy names it in a local time zone, these answer in
# epoch seconds (so in UTC). They only COMPUTE: their callers are the shadow status below (build
# order 3) and the belt's substrate check; nothing reads `mode` to change behaviour yet. No function
# here reads the clock — the instant is always an argument; a caller passes `date +%s`, a test a fixed one.
# Time zone and daylight saving are tzdata's, reached through `TZ=<zone> date` (GNU coreutils; on the
# box tzdata comes from the closure via systemd's TZDIR) — no rule about the last Sunday of a month
# is written here. Two things are fail-closed on purpose:
#   an unresolvable zone   glibc does not fail on one: it reads it as UTC and prints the name's
#                          leading letters as the abbreviation ("Europe"). _mgmt_window_tz_ok is the
#                          positive control every calendar call makes first.
#   a local time that does not exist (inside a spring-forward gap)   `date` refuses it → rc 1.
# A window is anchored on its SATURDAY (§MB6: "named by its Saturday, never by its Sunday"): the k-th
# Saturday of a month is the Saturday with day-of-month 7(k-1)+1 … 7k.
#   opens        that Saturday at `opens` local; "24:00" = the day's end = the next day 00:00 local
#   release end  opens + release_hours   (elapsed hours — the budget's arithmetic, §MB6 "The budget")
#   settle end   release end + settle_hours
# Elapsed and wall-clock hours are the same thing as long as no window contains a clock change;
# mgmt-window-test.sh proves that for the committed policy over 2027–2032 and fails when it stops.

# _mgmt_window_tz_ok <zone> → rc 0 when the zone is an IANA Area/Location name that tzdata resolves.
# The AREA (before the first `/`) is letters only, as every IANA area is: the control below compares
# glibc's abbreviation with the area, and for an unresolved zone glibc prints only the area's leading
# LETTERS — so `Europe_x/Tallinn` printed `Europe`, differed from `Europe_x`, and passed as resolved
# while being read as UTC (#5593's review).
_mgmt_window_tz_ok() {
  local z="$1" a
  [[ "$z" =~ ^[A-Za-z]+(/[A-Za-z0-9_+-]+)+$ ]] || return 1
  a="$(TZ="$z" date -d @0 +%Z 2>/dev/null)" || return 1
  [ -n "$a" ] && [ "$a" != "${z%%/*}" ]
}
# mgmt_window_spec <policy> → the `substrate_window` block as ONE line:
#   "tz<TAB>saturdays<TAB>opens<TAB>release_hours<TAB>settle_hours<TAB>max_releases<TAB>talos_node_minutes<TAB>mode"
# (saturdays sorted, comma-joined). rc 1 + the reason on stderr when the block is absent, a field is
# absent or malformed, or the zone does not resolve — the whole block is refused, never half of it
# (§MB6: "the policy file is unreadable, or the window cannot be computed" is a hold, not a guess).
mgmt_window_spec() {
  local pol="$1" json row
  json="$(_yq -o=json -I=0 '.substrate_window // null' "$pol")" || { echo "policy: substrate_window unreadable ($pol)" >&2; return 1; }
  row="$(jq -r 'def int: type == "number" and . == floor;
      if type != "object" then "bad\tthe block is absent"
      elif ((.tz | type) != "string") or (.tz | test("^[A-Za-z]+(/[A-Za-z0-9_+-]+)+$") | not) then "bad\ttz is not an IANA Area/Location name"
      elif ((.saturdays | type) != "array") or (.saturdays | length) == 0 or (.saturdays | all(int and . >= 1 and . <= 5) | not)
           or ((.saturdays | unique | length) != (.saturdays | length)) then "bad\tsaturdays is not a list of distinct numbers 1-5"
      elif ((.opens | type) != "string") or (.opens | test("^(([01][0-9]|2[0-3]):[0-5][0-9]|24:00)$") | not) then "bad\topens is not \"HH:MM\" (00:00-24:00, quoted)"
      elif (.release_hours | (int and . >= 1 and . <= 24) | not) then "bad\trelease_hours is not a whole number 1-24"
      elif (.settle_hours | (int and . >= 0 and . <= 24) | not) then "bad\tsettle_hours is not a whole number 0-24"
      elif (.max_releases | (int and . >= 1) | not) then "bad\tmax_releases is not a whole number from 1"
      elif (.talos_node_minutes | (int and . >= 1) | not) then "bad\ttalos_node_minutes is not a whole number from 1"
      elif (.mode != "shadow" and .mode != "on") then "bad\tmode is not shadow|on"
      else ["ok", .tz, (.saturdays | sort | map(tostring) | join(",")), .opens, .release_hours, .settle_hours, .max_releases, .talos_node_minutes, .mode] | @tsv end' <<<"$json")" \
    || { echo "policy: substrate_window unreadable ($pol)" >&2; return 1; }
  case "$row" in
    ok$'\t'*) row="${row#ok$'\t'}" ;;
    *) echo "policy: substrate_window refused — ${row#bad$'\t'}" >&2; return 1 ;;
  esac
  _mgmt_window_tz_ok "${row%%$'\t'*}" || { echo "policy: substrate_window refused — tz '${row%%$'\t'*}' does not resolve (no tzdata for it here)" >&2; return 1; }
  printf '%s\n' "$row"
}
# mgmt_window_list <spec> <from: epoch seconds> <count> → the first <count> windows whose settle end
# lies AFTER <from>, oldest first, one per line:
#   "saturday (YYYY-MM-DD, local)<TAB>opens<TAB>release end<TAB>settle end"   (the three in epoch seconds)
# <spec> is mgmt_window_spec's line. Pure: the clock is never read. rc 1 = the zone does not resolve
# or an opening time does not exist on its day.
mgmt_window_list() {
  local spec="$1" from="$2" want="$3" tz sats opens rel settle _rest y m u first mlen k dom od oy om got open rend n=0 months=0
  IFS=$'\t' read -r tz sats opens rel settle _rest <<<"$spec"
  [[ "$from" =~ ^[0-9]+$ ]] && [[ "$want" =~ ^[0-9]+$ ]] && [[ "$rel" =~ ^[0-9]+$ ]] && [[ "$settle" =~ ^[0-9]+$ ]] \
    && [[ "$sats" =~ ^[1-5](,[1-5])*$ ]] || { echo "window: unusable spec or instant" >&2; return 1; }
  _mgmt_window_tz_ok "$tz" || { echo "window: time zone '$tz' does not resolve (no tzdata for it here)" >&2; return 1; }
  # Start one month before the instant's local month: a window anchored on a month's last Saturday
  # may open, and end, in the next month.
  read -r y m < <(TZ="$tz" date -d "@$from" '+%Y %-m') || return 1
  [ -n "$m" ] || return 1
  m=$((m - 1)); [ "$m" -ge 1 ] || { m=12; y=$((y - 1)); }
  while [ "$n" -lt "$want" ]; do
    # a slot with no Saturday in 14 months (5th Saturdays exist every year) is a bug, not a wait
    months=$((months + 1)); [ "$months" -le $((want * 14 + 14)) ] || { echo "window: no window found" >&2; return 1; }
    u="$(date -u -d "$(printf '%04d-%02d-01' "$y" "$m") 12:00" +%u)" || return 1   # the 1st's weekday, 1 = Monday … 7 = Sunday (the calendar only: no zone)
    first=$(( (13 - u) % 7 + 1 ))                                                 # day-of-month of the month's first Saturday
    case "$m" in
      4|6|9|11) mlen=30 ;;
      2) if [ $((y % 4)) -eq 0 ] && { [ $((y % 100)) -ne 0 ] || [ $((y % 400)) -eq 0 ]; }; then mlen=29; else mlen=28; fi ;;
      *) mlen=31 ;;
    esac
    for k in ${sats//,/ }; do
      dom=$((first + 7 * (k - 1)))
      [ "$dom" -le "$mlen" ] || continue                                          # this month has no k-th Saturday
      oy="$y"; om="$m"; od="$dom"
      if [ "$opens" = "24:00" ]; then                                             # the Saturday's end = the next day's 00:00
        od=$((dom + 1))
        if [ "$od" -gt "$mlen" ]; then od=1; om=$((m + 1)); [ "$om" -le 12 ] || { om=1; oy=$((y + 1)); }; fi
      fi
      od="$(printf '%04d-%02d-%02d %s' "$oy" "$om" "$od" "$([ "$opens" = "24:00" ] && echo 00:00 || echo "$opens")")"
      # local wall time → the instant, by tzdata; read back in the same call so a time `date`
      # normalised into another one is refused rather than used
      got="$(TZ="$tz" date -d "$od" '+%s %Y-%m-%d %H:%M' 2>/dev/null)" && [ "${got#* }" = "$od" ] \
        || { echo "window: '$od' does not exist in $tz" >&2; return 1; }
      open="${got%% *}"; rend=$((open + rel * 3600))
      [ $((rend + settle * 3600)) -gt "$from" ] || continue
      printf '%04d-%02d-%02d\t%s\t%s\t%s\n' "$y" "$m" "$dom" "$open" "$rend" $((rend + settle * 3600))
      n=$((n + 1)); [ "$n" -lt "$want" ] || break
    done
    m=$((m + 1)); [ "$m" -le 12 ] || { m=1; y=$((y + 1)); }
  done
}
# mgmt_window_state <spec> <now: epoch seconds> → "state<TAB>saturday<TAB>opens<TAB>release end<TAB>settle end":
#   open     opens ≤ now < release end   — the window named is this one; a PR may be released
#   settle   release end ≤ now < settle end — this one still; nothing is released in it (§MB6 Carry-over)
#   closed   otherwise                   — the window named is the NEXT one
mgmt_window_state() {
  local now="$2" line open rend st=closed
  line="$(mgmt_window_list "$1" "$now" 1)" && [ -n "$line" ] || return 1
  IFS=$'\t' read -r _ open rend _ <<<"$line"
  if [ "$now" -ge "$rend" ]; then st=settle; elif [ "$now" -ge "$open" ]; then st=open; fi
  printf '%s\t%s\n' "$st" "$line"
}
# mgmt_window_next <spec> <now: epoch seconds> → "saturday<TAB>opens<TAB>release end<TAB>settle end" of the
# first window that opens AFTER now (while one is open or settling, the one after it).
mgmt_window_next() {
  local now="$2" lines
  lines="$(mgmt_window_list "$1" "$now" 2)" || return 1
  awk -F'\t' -v now="$now" '$2 > now { print; f = 1; exit } END { exit !f }' <<<"$lines"
}

# ── the substrate window's shadow status, hold ledger and metrics (ADR-180, docs/management-box.md §MB6
# "The status contract"; build order 3) ───────────────────────────────────────────────────────────
# `mode: shadow`: the sentinel posts the state and the description it posts today, and for a head the
# window WOULD hold it appends one suffix to the description, records the would-be hold in a ledger
# on the box and publishes it as metrics. Nothing is `pending`, nothing is withheld. Every function
# here is called by the sentinel inside a `$(…)` or behind `||`: whatever fails in them, the status
# is the one the sentinel would have posted without them.

# mgmt_substrate_hold <mgmt_substrate_change's lines on stdin> → what the window would hold of this
# head, as ONE line: "class<TAB>components<TAB>what<TAB>key<TAB>why"
#   class       patch | attended — the PR's one class (the `pr` line)
#   components  the held components, sorted and joined with `+` (a metric label: `talos`, `kubernetes+talos`)
#   what        the status wording: "talos 1.14.8→1.14.9" for one change, "talos 2 changes" for
#               several of one component, "2 components" for more than one component
#   key         the hold's key — the sorted set of (component, from, to), as mgmt_substrate_change prints it
#   why         why the class is attended (empty for patch); last, because `read` folds empty tab fields
# Nothing printed = nothing held. rc 1 = the lines are not what mgmt_substrate_change prints (a
# component or a version that is not a plain token, no `pr` line beside a held one) — never a guess.
mgmt_substrate_hold() {
  awk -F'\t' '
    function plain(v) { return v ~ /^[0-9A-Za-z?][0-9A-Za-z.+-]*$/ }
    $0 == "" { next }
    $1 == "held" {
      if ($2 !~ /^(cilium|kubernetes|talos)$/ || !plain($3) || !plain($4)) bad = 1
      n++; seen[$2] = 1; one = $2 " " $3 "→" $4; next }
    $1 == "master" { next }
    $1 == "pr" { npr++; cls = $2; why = $3; key = $4; next }
    { bad = 1 }
    END {
      if (bad) exit 1
      if (n == 0) exit (npr == 0 ? 0 : 1)
      if (npr != 1 || (cls != "patch" && cls != "attended") || key == "" || key ~ /["\\]/) exit 1
      nc = split("cilium kubernetes talos", order, " "); comps = ""; c = 0
      for (i = 1; i <= nc; i++) if (order[i] in seen) { comps = comps (comps == "" ? "" : "+") order[i]; c++ }
      what = (c > 1 ? c " components" : (n > 1 ? comps " " n " changes" : one))
      printf "%s\t%s\t%s\t%s\t%s\n", cls, comps, what, key, why
    }'
}
# mgmt_substrate_shadow_suffixes <mgmt_substrate_hold's line> <mgmt_window_spec's line, or ""> <now>
# → the description suffixes for that hold, one per line, the fullest first (§MB6 "The status
# contract": the held row's wording after "HELD plan ok", behind "would hold:"):
#   patch      " · would hold: talos 1.14.8→1.14.9, opens Sun 01-03 00:00"   (the next opening, on the
#              window's own wall clock; "open until Sun 01-03 06:00" while releases are open; "opens ?"
#              when the policy block or the calendar cannot be read — the hold does not depend on it)
#              " · would hold: talos patch, opens 01-03"   ("open until 06:00")
#              Always an INSTANT, never "now": a status is posted once per head and engine revision,
#              so its text is read days later — a date that has passed says so itself.
#   attended   " · would hold: kubernetes 1.36.1→1.36.8, attended: a person releases"
#              " · would hold: kubernetes, attended"
#   both       " · would hold"
# mgmt_desc_fit picks the first that fits: a suffix is posted whole or not at all. Pure — the clock is
# an argument. rc 1 = the hold line is unusable.
mgmt_substrate_shadow_suffixes() {
  local hold="$1" spec="$2" now="$3" cls comps what _key _why tz st line open="" rend="" when="opens ?" short="opens ?" w s
  IFS=$'\t' read -r cls comps what _key _why <<<"$hold"
  [ -n "$comps" ] && [ -n "$what" ] || return 1
  case "$cls" in
    patch)
      if [ -n "$spec" ] && line="$(mgmt_window_state "$spec" "$now" 2>/dev/null)"; then
        tz="${spec%%$'\t'*}"
        IFS=$'\t' read -r st _ open rend _ <<<"$line"
        # settle: the window named is still this one, already past its release hours — the next one opens
        [ "$st" != settle ] || { open=""; line="$(mgmt_window_next "$spec" "$now" 2>/dev/null)" && IFS=$'\t' read -r _ open _ <<<"$line"; }
        if [ "$st" = open ]; then   # releases are open: until when
          if [[ "$rend" =~ ^[0-9]+$ ]] && w="$(LC_ALL=C TZ="$tz" date -d "@$rend" '+open until %a %m-%d %H:%M' 2>/dev/null)" \
             && s="$(LC_ALL=C TZ="$tz" date -d "@$rend" '+open until %H:%M' 2>/dev/null)" && [ -n "$w" ] && [ -n "$s" ]; then when="$w"; short="$s"; fi
        elif [[ "$open" =~ ^[0-9]+$ ]] && w="$(LC_ALL=C TZ="$tz" date -d "@$open" '+opens %a %m-%d %H:%M' 2>/dev/null)" \
             && s="$(LC_ALL=C TZ="$tz" date -d "@$open" '+opens %m-%d' 2>/dev/null)" && [ -n "$w" ] && [ -n "$s" ]; then when="$w"; short="$s"; fi
      fi
      printf ' · would hold: %s, %s\n' "$what" "$when"
      printf ' · would hold: %s patch, %s\n' "$comps" "$short" ;;
    attended)
      printf ' · would hold: %s, attended: a person releases\n' "$what"
      case "$what" in *" components") s="$what" ;; *) s="$comps" ;; esac
      printf ' · would hold: %s, attended\n' "$s" ;;
    *) return 1 ;;
  esac
  printf ' · would hold\n'
}
# mgmt_desc_fit <the description so far, engine tag included> <candidate suffixes on stdin, best first>
# → the first candidate that fits WHOLE under mgmt_post_status's cut (MGMT_STATUS_DESC_MAX bytes), or
# nothing. So what is posted always starts with exactly what would have been posted without a suffix,
# and a suffix is never cut in the middle (or in the middle of a multi-byte character).
mgmt_desc_fit() {
  local base="$1" c got="" LC_ALL=C   # C: ${#…} counts BYTES — `·` is two, `→` three
  # every line is read, also after the one that fits: a reader that leaves early kills its writer
  # with SIGPIPE, and under `pipefail` the caller then discards the answer it was given
  while IFS= read -r c; do
    [ -n "$c" ] && [ -z "$got" ] || continue
    [ $((${#base} + ${#c})) -gt "$MGMT_STATUS_DESC_MAX" ] || got="$c"
  done
  printf '%s' "$got"
}

# THE HOLD LEDGER — $MGMT_SENTINEL_DIR/held.json (§MB6 "The memo changes"). One JSON object:
#   { "version": 1,
#     "held": { "<key>": {                      the hold's key: the sorted set of (component, from, to)
#         "components": "talos",                the metric label (mgmt_substrate_hold)
#         "what": "talos 1.14.8→1.14.9",        the status wording
#         "changes": [ { "component", "from", "to", "nodes" } ],
#         "since": <epoch>,                     when the key was first seen on any PR
#         "prs": { "<number>": { "since": <epoch>,   when THIS PR was first seen with this key
#                                "class": "patch" | "attended", "why": "",   the PR's class as last
#                                                judged, and why attended — the PR's, not the key's:
#                                                the same bump is attended on a PR whose plan the box
#                                                would not apply whole
#                                "head": "<sha>", "seen": <epoch>,   the last head judged, and when
#                                "state": "would-hold" } } } } }      all `mode: shadow` writes
# Keyed by WHAT changes, never by the head sha: a rebase or an updater merge is a new head of the same
# key and keeps its `since`; a new target version is a new key and starts again. An entry ends — its
# PR leaves `prs`, and a key with no PR left is dropped — when the PR is no longer open (merged or
# closed: mgmt_substrate_ledger_sweep), or when a later head of it is judged with another key or with
# nothing held (mgmt_substrate_ledger_judge). Build order 3 writes only `held` and only "would-hold";
# the later steps ADD to this shape (other `state` values, a release record and an `admitted` map
# beside `held`) without changing a field above, and every write here passes unknown fields through.
# A file that is not this shape is set aside as held.json.corrupt and an empty ledger starts: in
# shadow the ledger is an observation, and losing it costs a `since`, never a verdict.
MGMT_SUBSTRATE_LEDGER_EMPTY='{"version":1,"held":{}}'
_MGMT_SUBSTRATE_LEDGER_OK='type == "object" and .version == 1 and (.held | type) == "object"
  and (.held | all(.[]; type == "object" and (.since | type) == "number" and (.prs | type) == "object"
        and ((.components | type) == "string") and (.components | test("^[a-z]+([+][a-z]+)*$"))
        and (.prs | to_entries | all(.[]; (.key | test("^[0-9]+$")) and (.value | type) == "object" and (.value.since | type) == "number"
                                          and (.value.class == "patch" or .value.class == "attended")))))'
# _mgmt_substrate_ledger_read <file> → the ledger on stdout, compact. No file = the empty ledger.
_mgmt_substrate_ledger_read() {
  local f="$1" j
  [ -e "$f" ] || { printf '%s\n' "$MGMT_SUBSTRATE_LEDGER_EMPTY"; return 0; }
  if j="$(jq -c "select($_MGMT_SUBSTRATE_LEDGER_OK)" "$f" 2>/dev/null)" && [ -n "$j" ] && [ "$(grep -c . <<<"$j")" = 1 ]; then
    printf '%s\n' "$j"; return 0
  fi
  log "substrate ledger: $f is not a readable version-1 ledger — set aside as ${f##*/}.corrupt, an empty one starts" >&2
  mv -f "$f" "$f.corrupt" || return 1
  printf '%s\n' "$MGMT_SUBSTRATE_LEDGER_EMPTY"
}
_mgmt_substrate_ledger_write() {  # <file> <ledger JSON> — whole file or nothing (a rename in its own directory)
  local f="$1" tmp
  tmp="$(mktemp "$f.XXXXXX")" || return 1
  if printf '%s\n' "$2" >"$tmp" && mv -f "$tmp" "$f"; then return 0; fi
  rm -f "$tmp"; return 1
}
# mgmt_substrate_ledger_judge <ledger file> <pr> <head sha> <now> <file of mgmt_substrate_change's lines>
# → records what was just judged for this PR: its entry under the key it holds now (created with
# `since` = now, or kept), and its entries under every other key ended. No held line in the file — or
# no file named ("": a head that planned nothing, so can move no version) — = the head holds nothing:
# only the ending. rc 1 = nothing written (unusable lines, an unwritable ledger).
mgmt_substrate_ledger_judge() {
  local f="$1" pr="$2" sha="$3" now="$4" rowsf="${5:-}" hold="" cur new cls="" comps="" what="" key="" why="" changes
  [[ "$pr" =~ ^[0-9]+$ ]] && [[ "$now" =~ ^[0-9]+$ ]] && [[ "$sha" =~ ^[0-9a-f]+$ ]] || return 1
  [ -z "$rowsf" ] || [ -f "$rowsf" ] || return 1
  [ -z "$rowsf" ] || hold="$(mgmt_substrate_hold <"$rowsf")" || return 1
  [ -z "$hold" ] || IFS=$'\t' read -r cls comps what key why <<<"$hold"
  [ -n "$key" ] || [ -e "$f" ] || return 0          # nothing held and no ledger yet: nothing to end
  changes="$(awk -F'\t' '$1 == "held"' "${rowsf:-/dev/null}" | jq -Rnc '[inputs | split("\t")
      | {component: .[1], from: .[2], to: .[3], nodes: ((.[6] // "") | if test("^[0-9]+$") then tonumber else null end)}]')" || return 1
  cur="$(_mgmt_substrate_ledger_read "$f")" || return 1
  new="$(jq -c --arg pr "$pr" --arg sha "$sha" --argjson now "$now" --arg key "$key" --arg cls "$cls" --arg comps "$comps" \
            --arg what "$what" --arg why "$why" --argjson changes "$changes" '
      .held |= (with_entries(if .key != $key then .value.prs |= del(.[$pr]) else . end) | with_entries(select((.value.prs | length) > 0)))
      | if $key == "" then . else
          .held[$key] = ((.held[$key] // {since: $now, prs: {}})
            | .components = $comps | .what = $what | .changes = $changes
            | .prs[$pr] = ((.prs[$pr] // {since: $now}) | .class = $cls | .why = $why | .head = $sha | .seen = $now | .state = "would-hold"))
        end' <<<"$cur")" && [ -n "$new" ] || return 1
  [ "$new" = "$cur" ] || _mgmt_substrate_ledger_write "$f" "$new"
}
# mgmt_substrate_ledger_sweep <ledger file> <the numbers of the open PRs, one per line, on stdin>
# → ends the entry of every PR that is no longer open (merged or closed — the ledger does not tell them
# apart in build order 3), and prints one "pr<TAB>key<TAB>since" per entry ended. The caller passes
# the list only after it READ it: an empty list ends everything. No ledger = nothing to do.
mgmt_substrate_ledger_sweep() {
  local f="$1" open cur new
  open="$(jq -Rnc '[inputs | select(test("^[0-9]+$"))]')" || return 1
  [ -e "$f" ] || return 0
  cur="$(_mgmt_substrate_ledger_read "$f")" || return 1
  jq -r --argjson open "$open" '.held | to_entries[] | .key as $k | .value.prs | to_entries[]
      | select(.key as $p | $open | index($p) | not) | [.key, $k, .value.since] | @tsv' <<<"$cur" || return 1
  new="$(jq -c --argjson open "$open" '.held |= (with_entries(.value.prs |= with_entries(select(.key as $p | $open | index($p))))
      | with_entries(select((.value.prs | length) > 0)))' <<<"$cur")" && [ -n "$new" ] || return 1
  [ "$new" = "$cur" ] || _mgmt_substrate_ledger_write "$f" "$new"
}
# mgmt_substrate_window_prom <ledger file> <mgmt_window_spec's line, or ""> <now> → the body of
# mgmt_substrate_window.prom (node_exporter's textfile collector; argocd/resources/mgmt-metrics/ reads it).
# The same rule as every box gauge: a 0 is a statement, an unknown is NO series —
#   the calendar unreadable (no spec, or no window computed) → `…_readable 0` and no window series
#   the ledger unreadable                                     → `…_ledger_readable 0` and no held series
# "Closed" is the end of the settle hours (mgmt_window_state's own `closed`): the LAST window is the
# newest one whose settle end is not after <now>. Reads only; the ledger is never written from here.
mgmt_substrate_window_prom() {
  local f="$1" spec="$2" now="$3" led="$MGMT_SUBSTRATE_LEDGER_EMPTY" lok=1 wok=0 mode="" nxt="" last="" lopen="" lclose=""
  if [ -e "$f" ]; then
    led="$(jq -c "select($_MGMT_SUBSTRATE_LEDGER_OK)" "$f" 2>/dev/null)" && [ -n "$led" ] && [ "$(grep -c . <<<"$led")" = 1 ] || { lok=0; led=""; }
  fi
  if [ -n "$spec" ] && [[ "$now" =~ ^[0-9]+$ ]]; then
    mode="${spec##*$'\t'}"
    nxt="$(mgmt_window_next "$spec" "$now" 2>/dev/null | cut -f2)" || nxt=""
    # the last window that has closed: 32 windows from 200 days back cover every admitted slot (two
    # windows of a `saturdays: [5]` slot lie up to four months apart; all five Saturdays are 29 in 200 days)
    last="$(mgmt_window_list "$spec" $((now > 17280000 ? now - 17280000 : 0)) 32 2>/dev/null \
            | awk -F'\t' -v now="$now" '$4 <= now { o = $2; c = $4 } END { if (o != "") print o "\t" c }')" || last=""
    IFS=$'\t' read -r lopen lclose <<<"$last"
    if [[ "$nxt" =~ ^[0-9]+$ ]] && [[ "$lopen" =~ ^[0-9]+$ ]] && [[ "$lclose" =~ ^[0-9]+$ ]] && [[ "$mode" =~ ^(shadow|on)$ ]]; then wok=1; fi
  fi
  echo "# HELP mgmt_substrate_window_updated_timestamp_seconds Unix time the sentinel last wrote these series (ADR-180, docs/management-box.md §MB6)."
  echo "# TYPE mgmt_substrate_window_updated_timestamp_seconds gauge"
  echo "mgmt_substrate_window_updated_timestamp_seconds $now"
  echo "# HELP mgmt_substrate_window_readable 1 = the policy's substrate_window block was read and its calendar computed; 0 = not (no window series then)."
  echo "# TYPE mgmt_substrate_window_readable gauge"
  echo "mgmt_substrate_window_readable $wok"
  if [ $wok = 1 ]; then
    echo "# HELP mgmt_substrate_window_mode The substrate window's mode from the policy: shadow = the sentinel only records what it would hold, on = it withholds."
    echo "# TYPE mgmt_substrate_window_mode gauge"
    echo "mgmt_substrate_window_mode{mode=\"$mode\"} 1"
    echo "# HELP mgmt_substrate_window_next_open_timestamp_seconds Unix time the next substrate window opens."
    echo "# TYPE mgmt_substrate_window_next_open_timestamp_seconds gauge"
    echo "mgmt_substrate_window_next_open_timestamp_seconds $nxt"
    echo "# HELP mgmt_substrate_window_last_open_timestamp_seconds Unix time the last CLOSED substrate window opened."
    echo "# TYPE mgmt_substrate_window_last_open_timestamp_seconds gauge"
    echo "mgmt_substrate_window_last_open_timestamp_seconds $lopen"
    echo "# HELP mgmt_substrate_window_last_close_timestamp_seconds Unix time the last substrate window closed (the end of its settle hours)."
    echo "# TYPE mgmt_substrate_window_last_close_timestamp_seconds gauge"
    echo "mgmt_substrate_window_last_close_timestamp_seconds $lclose"
  fi
  echo "# HELP mgmt_substrate_window_ledger_readable 1 = the hold ledger was read (or does not exist yet: nothing held); 0 = unreadable (no held series then)."
  echo "# TYPE mgmt_substrate_window_ledger_readable gauge"
  echo "mgmt_substrate_window_ledger_readable $lok"
  [ $lok = 1 ] || return 0
  echo "# HELP mgmt_substrate_window_held Open PRs the substrate window holds, by class — in mode shadow: WOULD hold (nothing is withheld)."
  echo "# TYPE mgmt_substrate_window_held gauge"
  jq -r '[.held[] | .prs[] | .class] as $all
    | ("patch", "attended") as $c | "mgmt_substrate_window_held{class=\"\($c)\"} \([$all[] | select(. == $c)] | length)"' <<<"$led" || return 1
  echo "# HELP mgmt_substrate_window_held_since_timestamp_seconds Unix time a PR was first seen holding its key (component, from, to) — in mode shadow: would hold."
  echo "# TYPE mgmt_substrate_window_held_since_timestamp_seconds gauge"
  jq -r '[.held[] | . as $e | .prs | to_entries[] | {pr: (.key | tonumber), c: $e.components, k: .value.class, t: .value.since}] | sort_by(.pr, .c)[]
    | "mgmt_substrate_window_held_since_timestamp_seconds{pr=\"\(.pr)\",component=\"\(.c)\",class=\"\(.k)\"} \(.t)"' <<<"$led"
}

# mgmt_split_step <helm-gate hits> <plan-out>.helm <changes "address<TAB>actions" on stdin> → the ONE step
# the apply loop takes this tick for a plan whose only gate hit is `helm-not-alone` (docs/management-box.md
# §MB3 "Helm release applies"; switch: mgmt_root_split). The rule itself stands — the loop meets it by
# applying in steps, one bracket each:
#   kind<TAB>rest   the plan changes something besides helm releases → everything EXCEPT them
#   kind<TAB>helm   only helm releases are left (two or more) → the FIRST by address, alone
#   exclude<TAB><address>            one per helm release the step's re-plan passes as -exclude
#   expect<TAB><address><TAB><actions>  the changed set the scoped plan must equal (mgmt_split_scope_ok)
# rc 1, nothing printed = not split-able: no hit, a hit of any other rule (helm-action, helm-not-listed —
# those refuse as ever), or nothing to take apart. Pure.
mgmt_split_step() {
  local hits="$1" helmf="$2" changes helms rest first
  changes="$(grep . || true)"
  [ -n "$hits" ] && [ -s "$helmf" ] || return 1
  awk -F'\t' 'NF && $1 != "helm-not-alone" { bad = 1 } END { exit bad }' <<<"$hits" || return 1
  helms="$(cut -f1 "$helmf" | grep . | LC_ALL=C sort -u)"
  rest="$(awk -F'\t' 'NR == FNR { h[$1] = 1; next } !($1 in h)' <(printf '%s\n' "$helms") <(printf '%s\n' "$changes"))"
  if [ -n "$rest" ]; then
    printf 'kind\trest\n'; sed 's/^/exclude\t/' <<<"$helms"; sed 's/^/expect\t/' <<<"$rest"
    return 0
  fi
  [ "$(grep -c . <<<"$helms")" -ge 2 ] || return 1
  first="$(head -1 <<<"$helms")"
  printf 'kind\thelm\n'; sed 1d <<<"$helms" | sed 's/^/exclude\t/'
  awk -F'\t' -v a="$first" '$1 == a { print "expect\t" $0 }' <<<"$changes"
}
# mgmt_split_scope_ok <expected "address<TAB>actions" lines> <the scoped plan's changes> → rc 0 when the two
# sets are EQUAL (order-free). Else rc 1 and one line per difference: "missing<TAB>address<TAB>actions"
# (expected, not planned — tofu excludes an excluded resource's dependents too) or "extra<TAB>…" (planned,
# not expected). A scoped plan can hold more or fewer addresses than were named
# (docs/incidents/2026-09-16-targeted-apply-replaced-three-vms.md) — the loop applies an EQUAL one only.
mgmt_split_scope_ok() {
  local d
  d="$(LC_ALL=C comm -3 <(grep . <<<"$1" | LC_ALL=C sort -u) <(grep . <<<"$2" | LC_ALL=C sort -u) \
       | awk '{ if (substr($0, 1, 1) == "\t") print "extra" $0; else print "missing\t" $0 }')"
  [ -z "$d" ] && return 0
  printf '%s\n' "$d"; return 1
}

# ── non-Talos VM recreates (docs/management-box.md §"Non-Talos VMs: the runner verb") ────────────
# mgmt_runner_candidates <policy> <root> <plan-out> → one line per `proxmox_virtual_environment_vm`
# instance that matches an `apply_vm_recreate.<root>` row's address glob AND needs a recreate:
#   "vm-address<TAB>vm-name<TAB>trigger<TAB>mode<TAB>verb<TAB>covered addresses (space-joined)"
# trigger: `replace` — the plan itself replaces the VM; `seed` — the VM plans no change (it ignores
# its seed id: FU-306's `ignore_changes = [initialization[0].user_data_file_id]`), but a file its
# `initialization` block REFERENCES in the plan's configuration (the cloud-init snippet) is created,
# replaced or updated — the VM would keep booting the old seed. `covered` = the VM + those files: what
# the recreate takes off the ordinary allowlist read. The VM name is the plan's own (`before.name`,
# else `after.name`; `-` when neither) — never a list of runner names. A VM that plans an in-place
# update is NOT a candidate (the recreate would apply it unread). A reference the plan does not
# resolve to one instance address is no trigger (fail closed: the ordinary path refuses the file).
# Reads <plan-out>.json (mgmt_plan_digest's local `show -json`). Sorted by address. rc 1 = the plan
# JSON or the policy is unreadable — the caller refuses, never reads that as "no candidate".
mgmt_runner_candidates() {
  local pol="$1" root="$2" out="$3" rows lines addr name trig cov r pat row
  [ -s "$out.json" ] || { echo "plan JSON missing ($out.json)" >&2; return 1; }
  rows="$(_yq -o=json -I=0 "[.apply_vm_recreate.\"$root\"[]?]" "$pol")" || return 1
  jq -e 'type == "array"' >/dev/null 2>&1 <<<"$rows" || return 1
  [ "$(jq length <<<"$rows")" -gt 0 ] || return 0
  lines="$(jq -r '
    (.configuration.root_module.resources // []) as $cfg
    | ([.resource_changes[]? | {key: .address, value: .change.actions}] | from_entries) as $act
    | [.resource_changes[]?
       | select(.mode == "managed" and .type == "proxmox_virtual_environment_vm" and ((.module_address // "") == ""))
       | . as $vm | "\(.type).\(.name)" as $caddr
       | ([$cfg[] | select(.address == $caddr) | (.expressions.initialization // [])[]
           | .. | objects | (.references? // empty) | .[]] | unique) as $refs
       | [$refs[] | select(($act[.] // ["no-op"]) as $a | $a != ["no-op"] and $a != ["read"])] as $seeds
       | (($vm.change.actions | sort) == ["create", "delete"]) as $repl
       | select($repl or ($vm.change.actions == ["no-op"] and ($seeds | length) > 0))
       | [$vm.address, (($vm.change.before // {}).name // ($vm.change.after // {}).name // "-"),
          (if $repl then "replace" else "seed" end), ([$vm.address] + $seeds | join(" "))]]
    | sort_by(.[0])[] | @tsv' "$out.json")" || return 1
  while IFS=$'\t' read -r addr name trig cov; do
    [ -n "$addr" ] || continue
    row=""
    while IFS= read -r r; do
      pat="$(jq -r '.address // ""' <<<"$r")"; [ -n "$pat" ] || continue
      # shellcheck disable=SC2254
      case "$addr" in $pat) row="$r"; break ;; esac
    done < <(jq -c '.[]' <<<"$rows")
    [ -n "$row" ] || continue
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$addr" "${name:--}" "$trig" \
      "$(jq -r '.mode // "off" | tostring' <<<"$row")" "$(jq -r '.verb // "-"' <<<"$row")" "$cov"
  done <<<"$lines"
}
# mgmt_runner_live <policy> <root> → how many `apply_vm_recreate.<root>` rows are not `off` (absent mode =
# off). 0 = the apply loop does not read the recreate path at all. rc 1 = the policy is unreadable.
mgmt_runner_live() { mgmt_policy_get "$1" "[.apply_vm_recreate.\"$2\"[]? | select((.mode // \"off\") != \"off\")] | length"; }
# mgmt_runner_rest <candidate-lines> <changes "address<TAB>actions" on stdin> → the changes the
# candidates' `covered` sets do not take — what the ordinary allowlist + gates still judge.
mgmt_runner_rest() {
  awk -F'\t' 'NR == FNR { n = split($6, c, " "); for (i = 1; i <= n; i++) cov[c[i]] = 1; next }
              $1 != "" && !($1 in cov)' <(printf '%s\n' "$1") -
}
# mgmt_runner_admit <policy> <root> <plan-out> <active candidate lines> <changes on stdin> → may the box
# recreate a candidate VM this tick? Only when the rest of the plan (what the candidates' `covered` sets do
# not take) is the box's anyway: the Talos precondition clean, every remaining change inside the allowlist.
# A pending admitted helm release does NOT stand it down: the scoped `-target` apply never reaches it, and
# the helm bracket's `helm-not-alone` rule can only hold AFTER the last VM — standing down for it deadlocks
# both. rc 0 admitted · rc 1 not admitted (stdout: why) · rc 2 unreadable (stdout: what) — the caller
# refuses on 2, never reads it as "not admitted".
mgmt_runner_admit() {
  local pol="$1" root="$2" out="$3" ract="$4" rest outside thits
  rest="$(mgmt_runner_rest "$ract")"
  thits="$(mgmt_talos_gate "$pol" "$root" "$out")" || { echo "Talos precondition unreadable"; return 2; }
  outside="$(printf '%s\n' "$rest" | mgmt_apply_allowed "$pol" "$root")" || { echo "apply allowlist unreadable"; return 2; }
  [ -z "$thits" ] || { echo "Talos precondition: $(head -1 <<<"$thits" | cut -f1)"; return 1; }
  [ -z "$outside" ] || { echo "outside the allowlist: $(cut -f1 <<<"$outside" | tr '\n' ' ' | sed 's/ $//')"; return 1; }
  return 0
}
# mgmt_runner_scope <policy> <root> <vm-address> <covered> <scoped changes on stdin> → the box's own
# read of the SCOPED plan before it hands the plan id to the verb (the verb re-checks its VM half):
# one hit per offending change, "rule<TAB>address<TAB>detail"; empty = in scope.
#   runner-not-replaced  the plan does not replace <vm-address> (delete+create, either order)
#   runner-other-vm      it changes any other proxmox_virtual_environment_vm — one VM per tick
#   runner-gated-class   a talos_machine_configuration_apply / helm_release change: those run only
#                        through their own gates and brackets, never inside a runner recreate
#   runner-outside       an address neither in <covered> (the VM's seed files) nor in the allowlist
mgmt_runner_scope() {
  local pol="$1" root="$2" vm="$3" cov=" $4 " changes addr acts seen=0 outside
  changes="$(cat)"
  outside="$(printf '%s\n' "$changes" | mgmt_apply_allowed "$pol" "$root")" || return 1
  while IFS=$'\t' read -r addr acts; do
    [ -n "$addr" ] || continue
    if [ "$addr" = "$vm" ]; then
      seen=1
      case "$acts" in delete+create|create+delete) ;; *) printf 'runner-not-replaced\t%s\tactions %s\n' "$addr" "$acts" ;; esac
      continue
    fi
    case "$addr" in
      proxmox_virtual_environment_vm.*) printf 'runner-other-vm\t%s\t%s\n' "$addr" "$acts"; continue ;;
      talos_machine_configuration_apply.*|helm_release.*) printf 'runner-gated-class\t%s\t%s\n' "$addr" "$acts"; continue ;;
    esac
    case "$cov" in *" $addr "*) continue ;; esac
    grep -qxF "$addr" <<<"$outside" && printf 'runner-outside\t%s\t%s\n' "$addr" "$acts"
  done <<<"$changes"
  [ $seen = 1 ] || printf 'runner-not-replaced\t%s\tnot in the scoped plan\n' "$vm"
  return 0
}
# mgmt_plan_summary <plan-out> <plan-id> <scoped:true|false> → the `MGMT_SUMMARY` JSON of a LOCAL saved
# plan — the shape mgmt/scripts/mgmt-tf.sh `summary` prints from the box (addresses, types, actions,
# a VM's `name`; never a value), which scripts/runner-maintenance.sh's plan_scope reads. The two must
# agree; mgmt-runner-test.sh pins this one against the verb's own reader.
mgmt_plan_summary() {
  jq -c --arg id "$2" --argjson scoped "$3" '{plan_id: $id, scoped: $scoped,
    changes: [.resource_changes[]? | select(.change.actions != ["no-op"] and .change.actions != ["read"])
      | {address, type, actions: .change.actions}
        + (if .type == "proxmox_virtual_environment_vm"
           then {name: ((.change.before // {}).name // (.change.after // {}).name)} else {} end)]}' "$1.json"
}

# ── the declared-window gate (FU-300) ──────────────────────────────────────────────────────────
# The apply loop's WIP 1 across windows it did not open — the reconciler's rule (mgmt-reconcile.sh
# §6, docs/management-box.md §MB4) applied to the root instead of a node: ANY live declared window
# (agents/seat-window.sh's `responder-window` ConfigMap) holds the apply, unless it was opened with
# `--admit-apply` ("I am watching, the box may apply inside my window"). Not node-scoped: an apply
# acts on the whole root. `--admit-reconciler` does NOT admit it — that flag admits a sync of ONE
# node, and the apply loop is a different actor with a wider reach. The loop opens no window of its
# own (its Talos bracket is `maintenance-window.sh snapshot`/`compare`, which declare nothing), so it
# can never hold itself; the reconciler's sync windows DO hold it — a post-check read mid-upgrade
# would see the reboot as a regression.
#
# mgmt_windows_live → the LIVE windows (`until` in the future) as a JSON array. rc 1 = unreadable —
# never `[]`: "we could not look" is not "nothing is open". A missing ConfigMap IS empty (nobody has
# declared one yet), the reconciler's reading too.
_mgmt_windows_get() {  # raw ConfigMap JSON on stdout; the fixture test stubs this
  local kc="${KUBECONFIG:-}"; [ -f "$kc" ] || kc=/var/lib/mgmt/kubeconfig
  ( cd "$REPO" && mgmt_x kubectl --kubeconfig "$kc" -n agent-coordinator get cm responder-window -o json )
}
mgmt_windows_live() {
  local cm err rc
  err="$(mktemp)" || return 1
  cm="$(_mgmt_windows_get 2>"$err")"; rc=$?
  if [ "$rc" != 0 ]; then
    if grep -q NotFound "$err"; then rm -f "$err"; printf '[]\n'; return 0; fi
    rm -f "$err"; return 1
  fi
  rm -f "$err"
  jq -ce --arg now "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    '[(.data // {}) | to_entries[] | (.value | fromjson?) // empty | select((.until // "") > $now)]' <<<"$cm"
}
# mgmt_apply_window_gate → rc 0 = nothing holds the apply; rc 2 = held, one `<id> (<by>): <reason>`
# line per holding window on stdout; rc 1 = the registry is unreadable (the caller defers on it too).
mgmt_apply_window_gate() {
  local live held
  live="$(mgmt_windows_live)" || return 1
  held="$(jq -r '.[] | select((.admit_apply // false) != true)
                 | "\(.id // "?") (\(.by // "?")): \(.reason // "")"' <<<"$live")" || return 1
  [ -z "$held" ] && return 0
  printf '%s\n' "$held"; return 2
}

# mgmt_window_closed <id> → rc 0 = the record is CLOSED (closed_at set) or gone from the registry (seat-window.sh's
# gc prunes a record 4 days after it ended); 1 = it still stands (live, or lapsed without a close); 2 = the
# registry is unreadable. A lapse is not a close: nothing was fixed, so it never clears what waits on a close.
mgmt_window_closed() {
  local cm err rc
  err="$(mktemp)" || return 2
  cm="$(_mgmt_windows_get 2>"$err")"; rc=$?
  if [ "$rc" != 0 ]; then
    if grep -q NotFound "$err"; then rm -f "$err"; return 0; fi
    rm -f "$err"; return 2
  fi
  rm -f "$err"
  case "$(jq -r --arg w "$1" '[(.data // {}) | to_entries[] | (.value | fromjson?) // empty | select(.id == $w)]
           | if length == 0 then "gone" elif any(.[]; (.closed_at // "") != "") then "closed" else "open" end' <<<"$cm" 2>/dev/null)" in
    gone|closed) return 0 ;; open) return 1 ;; *) return 2 ;;
  esac
}
# mgmt_runner_stop_next <vm> <window> <log> → what a human does about a stopped runner recreate (one home: the
# dashboard row, the REFUSED row and MgmtApplyRunnerVerbFailed say the same)
mgmt_runner_stop_next() {
  [ -n "$2" ] || { echo "the box's $1 recreate failed after acting and recorded no window: read $3 on 192.168.2.53, release what it left (bash scripts/runner-maintenance.sh undrain|silence-close $1), then rm /var/lib/mgmt/apply/runner-stopped"; return 0; }
  echo "the box's $1 recreate failed after it opened window $2 (drain, apply, verify or compare: read $3 on 192.168.2.53). Runner healthy (the verify lines ok): bash agents/seat-window.sh close --id $2 and bash scripts/runner-maintenance.sh silence-close $1. Apply or verify failed: the attended recipe (docs/runbook.md, Replacing a ci-runner VM), or bash scripts/runner-maintenance.sh undrain $1 if the old VM still stands. The window holds every apply until it lapses; the stop on further runner recreates ends only when the window is closed (or its record pruned, 4 days after it ended)"
}
# mgmt_apply_holders_prom <adir> <deferred 0|1> <held lines> → the exposition lines that say WHAT holds the box
# (mgmt-apply.sh emit_metrics appends them; the dashboard's HELD table and MgmtApplyRunnerVerbFailed read them):
#   mgmt_apply_runner_stopped               1 while the runner verb's STOP marker stands (mgmt-runner.sh writes
#                                           <adir>/runner-stopped = vm, window, verb log when the verb failed after
#                                           acting); dropped here once the registry shows that window CLOSED (or
#                                           gone). A lapse keeps it, and so does an unreadable registry.
#   mgmt_apply_runner_stopped_info{vm,window,log}
#   mgmt_apply_deferred_window_info{id,by,reason,next}  per window the last tick deferred behind (by mgmt-apply =
#                                           the box's own window), `next` = what a human does about it; the stopped
#                                           verb's window always has a row, deferral or not (a tick that meets its
#                                           own refusal exits before the window gate).
# Label values go through _mgmt_lbl (ASCII, no quotes/backslashes/newlines — never a split multibyte char).
mgmt_apply_holders_prom() {
  local adir="$1" deferred="$2" held="$3" rstop=0 rvm="" rwin="" rlog="" hl hid hby hre hnx rows="" seen=0
  if [ -s "$adir/runner-stopped" ]; then
    IFS='|' read -r rvm rwin rlog < <(tr '\t' '|' <"$adir/runner-stopped")
    rstop=1
    if [ -n "$rwin" ] && mgmt_window_closed "$rwin"; then
      rm -f "$adir/runner-stopped"; rstop=0
      log "runner STOP marker cleared: window $rwin ($rvm) is closed" >&2
    fi
  fi
  echo "# HELP mgmt_apply_runner_stopped 1 while a ci-runner recreate failed after acting and the window it opened is not closed (closing it is the clear; a lapse is not)."
  echo "# TYPE mgmt_apply_runner_stopped gauge"
  echo "mgmt_apply_runner_stopped $rstop"
  if [ "$rstop" = 1 ]; then
    echo "# HELP mgmt_apply_runner_stopped_info The stopped runner recreate: the VM, the window it opened, its verb log."
    echo "# TYPE mgmt_apply_runner_stopped_info gauge"
    printf 'mgmt_apply_runner_stopped_info{vm="%s",window="%s",log="%s"} 1\n' "$(_mgmt_lbl "$rvm")" "$(_mgmt_lbl "$rwin")" "$(_mgmt_lbl "$rlog" 200)"
  fi
  if [ "$deferred" = 1 ] && [ -n "$held" ]; then
    while IFS= read -r hl; do
      [ -n "$hl" ] || continue
      hid="${hl%% (*}"; hby="${hl#* (}"; hby="${hby%%): *}"; hre="${hl#*): }"
      if [ "$rstop" = 1 ] && [ "$hid" = "$rwin" ]; then hnx="$(mgmt_runner_stop_next "$rvm" "$rwin" "$rlog")"; seen=1
      elif [ "$hby" = mgmt-apply ]; then
        hnx="the box's own window: an act of the box runs under it, or one died holding it - journalctl -u mgmt-apply on 192.168.2.53 names it"
      else
        hnx="a declared window: close it when its work is done (bash agents/seat-window.sh close --id $hid), or reopen it with --admit-apply if the box may apply during it"
      fi
      rows+="$(printf 'mgmt_apply_deferred_window_info{id="%s",by="%s",reason="%s",next="%s"} 1' "$(_mgmt_lbl "$hid")" "$(_mgmt_lbl "$hby")" "$(_mgmt_lbl "$hre")" "$(_mgmt_lbl "$hnx" 600)")"$'\n'
    done <<<"$held"
  fi
  if [ "$rstop" = 1 ] && [ "$seen" = 0 ]; then
    rows+="$(printf 'mgmt_apply_deferred_window_info{id="%s",by="mgmt-apply",reason="%s",next="%s"} 1' "$(_mgmt_lbl "$rwin")" "$(_mgmt_lbl "the window the failed $rvm recreate opened")" "$(_mgmt_lbl "$(mgmt_runner_stop_next "$rvm" "$rwin" "$rlog")" 600)")"$'\n'
  fi
  if [ -n "$rows" ]; then
    echo "# HELP mgmt_apply_deferred_window_info Each declared window holding the box: id, who opened it (mgmt-apply = the box itself), reason, the next step."
    echo "# TYPE mgmt_apply_deferred_window_info gauge"
    printf '%s' "$rows"
  fi
}

# ── the post-apply health gate (the unattended /maintenance-window check) ───────────────────────
# mgmt_health <snapshot|compare <file>> — scripts/maintenance-window.sh's probes (firing alert
# names, sum(up), cilium's kubernetes-apiserver backend on every node, hard-failed pods, node
# count), run from the TRUSTED tree like every other tool here. ONE home for the probes: the box
# calls the same script the seat's window does. Its kubectl/jq/curl come from PATH (the box closure;
# the jail's devbox shell). KUBECONFIG: the script falls back to /var/lib/mgmt/kubeconfig on the box.
mgmt_health() { ( cd "$REPO" && bash "$REPO/scripts/maintenance-window.sh" "$@" ); }
# ── the box verdict (FU-302, docs/management-box.md §"The box verdict") ──────────────────────────
# mgmt_verdict [args] → mgmt-verdict.sh's JSON on stdout: the box's OWN read of the cluster (Talos API,
# kube API via the CP VIP, cilium BGP + apiserver backend by exec, LAN HTTP to the BGP VIPs, node
# Ready, ArgoCD health, Prometheus/Alertmanager /-/ready) — it answers with Prometheus or the VIPs
# down. rc 0 ok · 2 degraded · 3 down · 1 could not run. From the same tree as mgmt_health; tools from
# PATH (FU-305: the box closure + the caller's mgmt_tree_path talosctl), never devbox.
mgmt_verdict() { ( cd "$REPO" && bash "$REPO/mgmt/scripts/mgmt-verdict.sh" "$@" ); }
# mgmt_verdict_rank <rc> → the order a bracket compares (0 ok < 1 degraded < 2 down < 3 could not run);
# mgmt_verdict_name <rc> → its word.
mgmt_verdict_rank() { case "$1" in 0) echo 0 ;; 2) echo 1 ;; 3) echo 2 ;; *) echo 3 ;; esac; }
mgmt_verdict_name() { case "$1" in 0) echo ok ;; 2) echo degraded ;; 3) echo down ;; *) echo "unreadable(rc $1)" ;; esac; }
# mgmt_post_check <baseline-file> [<baseline-verdict-rc>] [<nodes "n1,n2">] → polls `compare` after an apply. Waits MGMT_POSTCHECK_SETTLE s
# (default 180: an apiserver restart drops the cilium backend within the first minute — reading
# earlier would pass before the regression exists), then every MGMT_POSTCHECK_INTERVAL s (30)
# until a clean reading or MGMT_POSTCHECK_TIMEOUT s (900) since the apply. rc 0 = a clean reading;
# rc 2 = still regressed at the deadline, the LAST reading's ⚠ lines on stdout. An unreadable probe
# is a regression (maintenance-window's rule: "we could not look" is never ok).
# With a baseline verdict rc (FU-302) a clean reading ALSO needs the box verdict no worse than it —
# ANDed, not replacing: `compare` diffs the alert/scrape view, the verdict adds the reads Prometheus
# cannot give when it is the thing that broke (Talos API, BGP sessions, the VIPs from the LAN).
# With a node list (mgmt_talos_nodes — the nodes the apply configured) `compare` runs `--node <list>`:
# a consequence-class alert pinned to one of THOSE nodes is the apply's own fallout and does not block
# (scripts/maintenance-window.sh §EXPECTED ALERTS); without one the diff is as strict as before.
mgmt_post_check() {
  local base="$1" vbase="${2:-}" nodes="${3:-}" settle="${MGMT_POSTCHECK_SETTLE:-180}" every="${MGMT_POSTCHECK_INTERVAL:-30}"
  local deadline="${MGMT_POSTCHECK_TIMEOUT:-900}" t0 out vj vrc
  local cargs=(compare "$base"); [ -z "$nodes" ] || cargs+=(--node "$nodes")
  t0="$(_mgmt_now)"
  _mgmt_sleep "$settle"
  while :; do
    if out="$(mgmt_health "${cargs[@]}" 2>&1)"; then
      [ -n "$vbase" ] || return 0
      vrc=0; vj="$(mgmt_verdict 2>/dev/null)" || vrc=$?
      [ "$(mgmt_verdict_rank "$vrc")" -le "$(mgmt_verdict_rank "$vbase")" ] && return 0
      out="  ⚠ box verdict worse than its baseline: $(mgmt_verdict_name "$vbase") → $(mgmt_verdict_name "$vrc")$(jq -r '.reasons | if length > 0 then " — " + join("; ") else "" end' <<<"$vj" 2>/dev/null)"
    fi
    [ $(( $(_mgmt_now) - t0 + every )) -le "$deadline" ] || break
    _mgmt_sleep "$every"
  done
  printf '%s\n' "$out" | grep '⚠' | sed 's/^[[:space:]]*⚠[[:space:]]*//'
  [ -n "$(printf '%s\n' "$out" | grep '⚠')" ] || printf '%s\n' "compare failed without a finding: $(printf '%s' "$out" | tail -1)"
  return 2
}
# mgmt_verdict_poll <baseline-rc> [<out-json>] → polls mgmt_verdict every MGMT_POSTCHECK_INTERVAL s until it
# ranks no worse than the baseline, or MGMT_POSTCHECK_TIMEOUT s (no settle — the caller spent it). rc 0 =
# no worse; rc 2 = still worse at the deadline, one finding line on stdout. The last JSON → <out-json>.
# A bracket's "after" half (FU-301's helm_cluster_verdict swap point): baseline = mgmt_verdict's rc before.
# With <require csv> (an `apply_helm` row's `require_ok` — check names of the verdict) a reading passes only
# when ALSO every named check reads `ok` in it: the rank alone cannot see a required read turn bad behind
# a baseline that was already degraded for another reason (Prometheus not ready before, BGP down after).
mgmt_verdict_poll() {
  local vbase="$1" outf="${2:-/dev/null}" req="${3:-}" every="${MGMT_POSTCHECK_INTERVAL:-30}" deadline="${MGMT_POSTCHECK_TIMEOUT:-900}" t0 vj vrc bad=""
  t0="$(_mgmt_now)"
  while :; do
    vrc=0; vj="$(mgmt_verdict 2>/dev/null)" || vrc=$?
    printf '%s\n' "$vj" >"$outf"
    bad=""; [ -z "$req" ] || bad="$(mgmt_verdict_not_ok "$outf" "$req")"
    [ "$(mgmt_verdict_rank "$vrc")" -le "$(mgmt_verdict_rank "$vbase")" ] && [ -z "$bad" ] && return 0
    [ $(( $(_mgmt_now) - t0 + every )) -le "$deadline" ] || break
    _mgmt_sleep "$every"
  done
  if [ "$(mgmt_verdict_rank "$vrc")" -le "$(mgmt_verdict_rank "$vbase")" ]; then
    echo "box verdict: a required read is not ok — $(printf '%s' "$bad" | tr '\n' ';' | sed 's/;/; /g')"
  else
    echo "box verdict worse than its baseline: $(mgmt_verdict_name "$vbase") → $(mgmt_verdict_name "$vrc")$(jq -r '.reasons | if length > 0 then " — " + join("; ") else "" end' <<<"$vj" 2>/dev/null)"
  fi
  return 2
}
# mgmt_verdict_not_ok <verdict.json> <check csv> → one "<check> <status>: <detail>" line per NAMED check of
# a box verdict that does not read `ok` — a check the JSON does not carry (or an unreadable JSON) reads
# `absent`: "we could not look" is never ok. Nothing printed = every named check is ok. Pure.
mgmt_verdict_not_ok() {
  local f="$1" req="$2" c st
  for c in ${req//,/ }; do
    st="$(jq -r --arg c "$c" '[.checks[]? | select(.check == $c)][0] | if . == null then "absent\t" else "\(.status // "absent")\t\(.detail // .reason // "")" end' "$f" 2>/dev/null)" || st=""
    [ -n "$st" ] || st=$'absent\t'
    [ "${st%%$'\t'*}" = ok ] || printf '%s %s: %s\n' "$c" "${st%%$'\t'*}" "${st#*$'\t'}"
  done
  return 0
}
_mgmt_sleep() { sleep "$1"; }   # the fixture test stubs these two with a FAKE clock
_mgmt_now() { date +%s; }       # (a no-op sleep alone left the deadline on the wall clock: ~60 s of busy loop, #1875)

# mgmt_git <git args…> — git with the App token as a per-invocation `http.extraHeader` (the
# PR#1333 pattern: preemptive Basic auth, so GitHub never sees an ANONYMOUS request from this box —
# the per-IP throttle that took the loops down 2026-09-02/03 counts those, and the box's two loops
# made ≈576 of them a day at birth). Per invocation, never `git config`: the token lives ~1 h.
# No token (SHADOW) → plain git, the old behaviour.
mgmt_git() {
  local tok
  if tok="$(mgmt_gh_token 2>/dev/null)" && [ -n "$tok" ]; then
    git -c "http.extraHeader=Authorization: Basic $(printf 'x-access-token:%s' "$tok" | base64 -w0)" "$@"
  else
    git "$@"
  fi
}
# mgmt_clone <dir> <url> — own clone for a loop (never the box's system checkout); reset to
# origin/master ONLY WHEN MASTER MOVED: the level check is one API call for master's sha (the
# App's documented quota), not a git fetch per tick (GitHub's git per-IP limit is undocumented,
# best-effort, and the thing to stay far away from — FU-007's ruling: WAN minimization happens
# INSIDE GitHub). Without a token the check falls back to a fetch, the old behaviour.
mgmt_clone() {
  local dir="$1" url="$2" have want
  if [ ! -d "$dir/.git" ]; then
    mkdir -p "$(dirname "$dir")"
    mgmt_git clone --quiet "$url" "$dir" || return 1
  fi
  have="$(git -C "$dir" rev-parse -q --verify origin/master 2>/dev/null || true)"
  if want="$(gh_api GET branches/master 2>/dev/null | jq -r '.commit.sha // empty')" && [ -n "$want" ]; then
    # ':!devbox.lock': the box's devbox rewrites the lock's plugin_version fields on every run
    # (a devbox version skew box↔jail, FU-240) — a permanently "dirty" clone would fetch every tick
    if [ "$want" = "$have" ] && [ -z "$(git -C "$dir" status --porcelain -- . ':!devbox.lock' 2>/dev/null)" ] \
       && [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" = "$have" ]; then
      return 0   # master unchanged, tree clean at it — no git traffic this tick
    fi
    mgmt_git -C "$dir" fetch --quiet --prune origin master || return 1
  else
    mgmt_git -C "$dir" fetch --quiet --prune origin || return 1
  fi
  git -C "$dir" reset --quiet --hard origin/master || return 1
}

# ── the box's talosconfig, regenerated from the state it holds (2026-12-09) ─────────────────────
# /var/lib/mgmt/talosconfig used to be a one-time copy (mgmt-provision-secrets.sh), so its
# `endpoints:` list — config, derived from git through the main root — was whatever the control
# plane had been on provisioning day. The box holds main's state, and the state holds the rendered
# file (`output "talosconfig"`, a data source: re-read on every apply), so after every successful
# apply of `main` the box rewrites its own copy. Called by BOTH apply paths: mgmt-apply.sh (the
# loop) and mgmt-tf.sh's box-side `apply` (the human).
#
# mgmt_refresh_talosconfig <main root dir> <state file> [dest — default $TALOSCONFIG]
# ALWAYS rc 0: this runs after an apply that already succeeded and must never change its verdict.
#   - an answer that is empty or not a talosconfig (no endpoint list, no client key) → the old
#     file is kept and a WARN is logged; the belt's `talosconfig` check is what notices a copy
#     that then stays stale
#   - identical content → the file is not touched (same inode, same mtime)
#   - changed → temp file beside it, 0600, the old file's owner, then `mv` (atomic: a reader sees
#     the old file or the new one, never half); ONE log line with the endpoint lists old → new.
#     No key material is ever logged — addresses only.
#   - MGMT_SHADOW=1 → nothing is written.
# tofu is the caller's (mgmt_tree_path put the tree-locked one on PATH); `output` reads the state
# file only — no provider, no init, no lock, no var-file (measured on tofu 1.13).
_mgmt_talosconfig_render() { tofu -chdir="$1" output -state="$2" -raw talosconfig; }   # the fixture test's seam is a fake `tofu` on PATH
mgmt_refresh_talosconfig() {
  local dir="$1" statef="$2" dest="${3:-${TALOSCONFIG:-}}" tmp old new
  [ -n "$dest" ] || { log "WARN talosconfig: not refreshed — no destination (TALOSCONFIG unset)"; return 0; }
  if [ "${MGMT_SHADOW:-0}" = 1 ]; then log "[shadow] would refresh $dest from $statef"; return 0; fi
  [ -s "$statef" ] || { log "WARN talosconfig: not refreshed — no state at $statef; $dest kept"; return 0; }
  tmp="$(mktemp "$dest.new.XXXXXX" 2>/dev/null)" || { log "WARN talosconfig: not refreshed — cannot write beside $dest; kept"; return 0; }
  chmod 600 "$tmp" 2>/dev/null
  if ! _mgmt_talosconfig_render "$dir" "$statef" >"$tmp" 2>/dev/null || ! mgmt_talosconfig_valid "$tmp"; then
    rm -f "$tmp"
    log "WARN talosconfig: not refreshed — \`tofu output talosconfig\` from $statef failed or is not a talosconfig (endpoint list + client key); $dest kept"
    return 0
  fi
  # sha256sum, not cmp: the box's unit PATH has coreutils and no diffutils — `cmp: command not found`
  # read as "differs", so every main apply rewrote an identical file and logged it (2026-12-10).
  if [ -f "$dest" ] && [ "$(sha256sum <"$tmp")" = "$(sha256sum <"$dest")" ]; then rm -f "$tmp"; return 0; fi
  old="$(mgmt_talosconfig_endpoints "$dest" 2>/dev/null | tr '\n' ' ')"; new="$(mgmt_talosconfig_endpoints "$tmp" | tr '\n' ' ')"
  if [ -e "$dest" ]; then chown --reference="$dest" "$tmp" 2>/dev/null || true; fi
  if ! mv -f "$tmp" "$dest"; then rm -f "$tmp"; log "WARN talosconfig: not refreshed — could not replace $dest; kept"; return 0; fi
  log "talosconfig: $dest rewritten from the main state — endpoints [${old% }] → [${new% }]"
  return 0
}
