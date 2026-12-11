#!/usr/bin/env bash
# github-mirror — copy every repo of the GitHub org to the same-named repo of the Forgejo org
# (insurance against losing the GitHub account; docs/runbook.md §GitHub → Forgejo mirror).
#
# One run:
#   1. list the org's repos through the homelab-mirror App installation (ONE paginated REST
#      listing — no other GitHub API call; the bulk is git-over-HTTPS fetches);
#   2. list the Forgejo targets the bot can see (its team covers every repo of the org);
#   3. per repo with a target: fetch heads + tags into a bare cache repo on the PVC, then push
#      heads + tags to Forgejo with force and WITHOUT prune — a ref deleted on GitHub is never
#      deleted on Forgejo. The same for `<repo>.wiki.git` when the GitHub wiki exists and the
#      target's wiki unit is on (unit off: reported as skipped, the code sync is unaffected).
#      An EMPTY target first receives GitHub's default branch alone: Forgejo makes the first branch
#      pushed into an empty repo its default branch, so the copy starts with GitHub's. A target
#      that already holds content and has another default branch is only reported — the bot has
#      write, not admin, and never changes a repo setting (tofu/forgejo/ holds the repair);
#   4. never creates or deletes a Forgejo repo: a GitHub repo without a target and a target
#      without a GitHub repo are only reported (metrics); tofu/forgejo/ owns the repo list;
#   5. pushes the run's metrics to the Pushgateway (PUT: the group is replaced each run).
#
# Not mirrored: refs/pull/* (Forgejo 15 refuses them: "deny updating a hidden ref"), LFS objects
# (LFS is off on the Forgejo side), issues/PR metadata, releases' assets.
#
# Exit: 0 when the run completed (per-repo failures are metrics: GithubMirrorRepoStale), 1 when
# the run could not do its job (credential missing, a listing failed), 2 when the metrics push
# failed. No retries inside: the next schedule is the retry.
set -euo pipefail

GITHUB_ORG="${GITHUB_ORG:-teststuffstash}"
GITHUB_API="${GITHUB_API:-https://api.github.com}"
GITHUB_GIT="${GITHUB_GIT:-https://github.com}"
GITHUB_TOKEN_FILE="${GITHUB_TOKEN_FILE:-/var/run/github-mirror-git/GH_TOKEN}"
FORGEJO_ORG="${FORGEJO_ORG:-teststuffstash-mirror}"
FORGEJO_URL="${FORGEJO_URL:-http://forgejo-http.forgejo.svc.cluster.local:3000}"
FORGEJO_API="${FORGEJO_API:-$FORGEJO_URL/api/v1}"
FORGEJO_GIT="${FORGEJO_GIT:-$FORGEJO_URL}"
FORGEJO_USER="${FORGEJO_USER:-github-mirror}"
FORGEJO_TOKEN_FILE="${FORGEJO_TOKEN_FILE:-/var/run/github-mirror-forgejo/token}"
CACHE_DIR="${CACHE_DIR:-/cache}"
PUSHGATEWAY_URL="${PUSHGATEWAY_URL:-}"   # empty: print the metrics to stdout instead (tests)
NOW="${NOW:-$(date +%s)}"

export GIT_TERMINAL_PROMPT=0
STATE="$CACHE_DIR/state.tsv"   # repo <TAB> first_seen <TAB> last_success (survives runs, not needed for DR)
RUNSTATE="$CACHE_DIR/run.tsv"  # last_run_success
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
METRICS="$WORK/metrics"; mkdir -p "$WORK/fam"; : > "$WORK/fam.order"

log() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; }
# metric <sample line> — samples are grouped per family at push time: the text format wants every
# sample of a family contiguous under its one TYPE line, and the per-repo loop interleaves them.
metric() {
  local fam="${1%%[{ ]*}"
  [ -f "$WORK/fam/$fam" ] || printf '%s\n' "$fam" >> "$WORK/fam.order"
  printf '%s\n' "$1" >> "$WORK/fam/$fam"
}
help_of() {
  case "$1" in
    github_mirror_credential_present) echo "1 = the credential file is mounted and non-empty" ;;
    github_mirror_github_repos) echo "repos the App installation lists in the GitHub org" ;;
    github_mirror_forgejo_targets) echo "repos of the Forgejo org the mirror bot can see" ;;
    github_mirror_repos_without_target) echo "GitHub repos with no same-named Forgejo repo (tofu/forgejo/ creates them)" ;;
    github_mirror_repo_without_target) echo "1 per GitHub repo with no same-named Forgejo repo" ;;
    github_mirror_target_without_source) echo "1 per Forgejo repo with no GitHub repo (left alone)" ;;
    github_mirror_repo_sync_success) echo "1 = this run fetched from GitHub and pushed to Forgejo (wiki included)" ;;
    github_mirror_repo_last_success_timestamp_seconds) echo "last successful sync, or when the pair was first seen if never" ;;
    github_mirror_repo_wiki) echo "1 = the GitHub wiki exists and was pushed this run" ;;
    github_mirror_repo_wiki_skipped) echo "1 = the GitHub wiki exists but the Forgejo target's wiki unit is off, so it was not copied" ;;
    github_mirror_repo_archived) echo "1 = the GitHub repo is archived" ;;
    github_mirror_repo_default_branch_mismatch) echo "1 per Forgejo copy whose default branch is not GitHub's (reported, never changed here)" ;;
    github_mirror_run_success) echo "1 = the run listed both sides and walked every repo" ;;
    github_mirror_run_timestamp_seconds) echo "when this run ended" ;;
    github_mirror_last_run_success_timestamp_seconds) echo "when the last successful run ended (0 = never)" ;;
    *) echo "github-mirror gauge" ;;
  esac
}
render_metrics() {
  local fam
  : > "$METRICS"
  while IFS= read -r fam; do
    { printf '# HELP %s %s\n# TYPE %s gauge\n' "$fam" "$(help_of "$fam")" "$fam"; cat "$WORK/fam/$fam"; } >> "$METRICS"
  done < "$WORK/fam.order"
}

# Credentials are read from their mounted files per use: a kubelet-refreshed Secret volume keeps
# the ~1 h GitHub installation token current across a long run.
gh_token() { tr -d '\n' < "$GITHUB_TOKEN_FILE"; }
fj_token() { tr -d '\n' < "$FORGEJO_TOKEN_FILE"; }

# git with one Authorization header, passed through GIT_CONFIG_* env (never argv, never the URL —
# a token in the URL also makes git try anonymous first). $1 = github|forgejo.
git_as() {
  local who="$1" user tok; shift
  if [ "$who" = github ]; then user=x-access-token; tok="$(gh_token)"; else user="$FORGEJO_USER"; tok="$(fj_token)"; fi
  GIT_CONFIG_COUNT=3 \
    GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="Authorization: Basic $(printf '%s:%s' "$user" "$tok" | base64 | tr -d '\n')" \
    GIT_CONFIG_KEY_1=http.lowSpeedLimit GIT_CONFIG_VALUE_1=1000 \
    GIT_CONFIG_KEY_2=http.lowSpeedTime GIT_CONFIG_VALUE_2=120 \
    git "$@"
}

# curl with a header file (the token never lands in argv). $1 = github|forgejo, rest = curl args.
api() {
  local who="$1" hdr="$WORK/hdr"; shift
  if [ "$who" = github ]; then
    printf 'Authorization: Bearer %s\nAccept: application/vnd.github+json\n' "$(gh_token)" > "$hdr"
  else
    printf 'Authorization: token %s\n' "$(fj_token)" > "$hdr"
  fi
  curl -fsS --max-time 60 -H @"$hdr" "$@"
}

push_metrics() {
  render_metrics
  if [ -z "$PUSHGATEWAY_URL" ]; then cat "$METRICS"; return 0; fi
  curl -fsS --max-time 30 -X PUT --data-binary @"$METRICS" \
    "$PUSHGATEWAY_URL/metrics/job/github_mirror/org/$GITHUB_ORG" >/dev/null
}

finish() { # $1 = run success 0|1
  local ok="$1" last_ok=0
  [ -f "$RUNSTATE" ] && last_ok="$(cat "$RUNSTATE" 2>/dev/null || echo 0)"
  if [ "$ok" = 1 ]; then last_ok="$NOW"; printf '%s\n' "$NOW" > "$RUNSTATE"; fi
  metric "github_mirror_run_success $ok"
  metric "github_mirror_run_timestamp_seconds $NOW"
  metric "github_mirror_last_run_success_timestamp_seconds $last_ok"
  if ! push_metrics; then log "ERROR: metrics push to $PUSHGATEWAY_URL failed"; exit 2; fi
  [ "$ok" = 1 ] || exit 1
  exit 0
}

# ── credentials: both must be present, or the run reports which one is missing and stops ──
mkdir -p "$CACHE_DIR"
creds_ok=1
for c in github:"$GITHUB_TOKEN_FILE" forgejo:"$FORGEJO_TOKEN_FILE"; do
  if [ -s "${c#*:}" ]; then metric "github_mirror_credential_present{credential=\"${c%%:*}\"} 1"
  else metric "github_mirror_credential_present{credential=\"${c%%:*}\"} 0"; creds_ok=0
       log "ERROR: no ${c%%:*} credential at ${c#*:} (see docs/runbook.md §GitHub → Forgejo mirror)"; fi
done
[ "$creds_ok" = 1 ] || finish 0

# ── 1. GitHub: the installation's repos (name, archived, has_wiki, default branch), 100 per page ──
: > "$WORK/gh.tsv"
page=1
while :; do
  if ! api github "$GITHUB_API/installation/repositories?per_page=100&page=$page" > "$WORK/gh.json"; then
    log "ERROR: GitHub listing failed (page $page)"; finish 0
  fi
  n="$(jq '.repositories | length' "$WORK/gh.json")"
  jq -r --arg o "$GITHUB_ORG" '.repositories[] | select(.owner.login == $o)
    | [.name, (.archived | tostring), (.has_wiki | tostring), (.default_branch // "")] | @tsv' "$WORK/gh.json" >> "$WORK/gh.tsv"
  total="$(jq '.total_count' "$WORK/gh.json")"
  [ "$n" -gt 0 ] && [ $((page * 100)) -lt "$total" ] || break
  page=$((page + 1))
done
sort -u -o "$WORK/gh.tsv" "$WORK/gh.tsv"

# ── 2. Forgejo: the targets the bot sees (name, wiki branch, wiki unit, empty, default branch —
# the last column may be blank), 50 per page (the server's cap) ──
: > "$WORK/fj.tsv"
page=1
while :; do
  if ! api forgejo "$FORGEJO_API/repos/search?limit=50&page=$page" > "$WORK/fj.json"; then
    log "ERROR: Forgejo listing failed (page $page)"; finish 0
  fi
  n="$(jq '.data | length' "$WORK/fj.json")"
  jq -r --arg o "$FORGEJO_ORG" '.data[] | select(.owner.login == $o)
    | [.name, (.wiki_branch // "main"), ((.has_wiki // false) | tostring), ((.empty // false) | tostring),
       (.default_branch // "")] | @tsv' "$WORK/fj.json" >> "$WORK/fj.tsv"
  [ "$n" -ge 50 ] || break
  page=$((page + 1))
done
sort -u -o "$WORK/fj.tsv" "$WORK/fj.tsv"

cut -f1 "$WORK/gh.tsv" | sort -u > "$WORK/gh.names"
cut -f1 "$WORK/fj.tsv" | sort -u > "$WORK/fj.names"
comm -23 "$WORK/gh.names" "$WORK/fj.names" > "$WORK/no-target"
comm -13 "$WORK/gh.names" "$WORK/fj.names" > "$WORK/no-source"
log "GitHub: $(wc -l < "$WORK/gh.names") repos; Forgejo targets: $(wc -l < "$WORK/fj.names");" \
    "without target: $(wc -l < "$WORK/no-target"); targets without GitHub repo: $(wc -l < "$WORK/no-source")"

metric "github_mirror_github_repos $(wc -l < "$WORK/gh.names")"
metric "github_mirror_forgejo_targets $(wc -l < "$WORK/fj.names")"
metric "github_mirror_repos_without_target $(wc -l < "$WORK/no-target")"
while IFS= read -r r; do
  [ -n "$r" ] || continue
  log "DRIFT: GitHub repo $r has no Forgejo target $FORGEJO_ORG/$r (tofu/forgejo/ creates it; not created here)"
  metric "github_mirror_repo_without_target{repo=\"$r\"} 1"
done < "$WORK/no-target"
while IFS= read -r r; do
  [ -n "$r" ] || continue
  log "NOTE: Forgejo $FORGEJO_ORG/$r has no GitHub repo (left alone)"
  metric "github_mirror_target_without_source{repo=\"$r\"} 1"
done < "$WORK/no-source"

# ── 3. per repo: fetch into the cache, push without prune ──
# fetch_cache <cache-dir> <source-url> — the cache tracks GitHub exactly (pruned); it is a
# working copy, not the backup.
fetch_cache() {
  [ -d "$1" ] || git init -q --bare "$1"
  git_as github -C "$1" fetch -q --prune --no-tags "$2" '+refs/heads/*:refs/heads/*' '+refs/tags/*:refs/tags/*'
}
# push_target <cache-dir> <target-url> [extra refspec] — force, never prune, never delete.
push_target() {
  local cache="$1" url="$2"; shift 2
  [ -n "$(git -C "$cache" for-each-ref --count=1 refs/heads refs/tags)" ] || return 0  # empty source
  git_as forgejo -C "$cache" push -q --force "$url" '+refs/heads/*:refs/heads/*' '+refs/tags/*:refs/tags/*' "$@"
}
# push_default_first <cache-dir> <target-url> <branch> — for an EMPTY target: that one branch,
# alone. Forgejo 15 makes the first branch pushed into an empty repo its default branch; a push
# of every head at once leaves the choice to ref order (observed on 15.0.12, 2026-12-11: an
# `agent/…` branch became the default of the homelab copy). No repo setting is written.
push_default_first() {
  git_as forgejo -C "$1" push -q --force "$2" "+refs/heads/$3:refs/heads/$3"
}
has_head() { git -C "$1" rev-parse -q --verify "refs/heads/$2" >/dev/null; }
# label_value <string> — a Prometheus label value: backslash and double quote escaped.
label_value() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }
# wiki_exists <url> as <who>: the wiki repo answers ls-remote. GitHub answers "not found" for a
# repo whose wiki has no page yet, and Forgejo for one never initialized.
wiki_exists() { git_as "$1" ls-remote -q "$2" >/dev/null 2>&1; }

touch "$STATE"
: > "$WORK/state.new"
synced=0; failed=0
while IFS=$'\t' read -r name archived has_wiki gh_default; do
  [ -n "$name" ] || continue
  wiki_branch="$(awk -F'\t' -v n="$name" '$1 == n { print $2 }' "$WORK/fj.tsv")"
  [ -n "$wiki_branch" ] || continue   # no target: reported above
  fj_wiki="$(awk -F'\t' -v n="$name" '$1 == n { print $3 }' "$WORK/fj.tsv")"
  fj_empty="$(awk -F'\t' -v n="$name" '$1 == n { print $4 }' "$WORK/fj.tsv")"
  fj_default="$(awk -F'\t' -v n="$name" '$1 == n { print $5 }' "$WORK/fj.tsv")"
  first_seen="$(awk -F'\t' -v n="$name" '$1 == n { print $2 }' "$STATE")"; first_seen="${first_seen:-$NOW}"
  last_ok="$(awk -F'\t' -v n="$name" '$1 == n { print $3 }' "$STATE")"; last_ok="${last_ok:-0}"
  ok=1; wiki=0; wiki_skipped=0
  cache="$CACHE_DIR/repos/$name.git"; mkdir -p "$CACHE_DIR/repos"
  if ! fetch_cache "$cache" "$GITHUB_GIT/$GITHUB_ORG/$name.git"; then
    log "FAIL $name: fetch from GitHub"; ok=0
  else
    # The default branch is compared only when GitHub's exists in the cache: an empty source has
    # none, and the listing names a default branch for an empty repo on both sides.
    if [ -n "$gh_default" ] && has_head "$cache" "$gh_default"; then
      if [ "$fj_empty" = true ]; then
        log "$name: empty target — pushing the default branch $gh_default first"
        push_default_first "$cache" "$FORGEJO_GIT/$FORGEJO_ORG/$name.git" "$gh_default" \
          || log "$name: default-branch-first push failed"   # the full push below decides ok
      elif [ -n "$fj_default" ] && [ "$fj_default" != "$gh_default" ]; then
        log "DRIFT: $FORGEJO_ORG/$name default branch is $fj_default, GitHub's is $gh_default" \
            "(not changed here; mirror_default_branch in tofu/forgejo/mirror-targets.tf sets it)"
        metric "github_mirror_repo_default_branch_mismatch{repo=\"$name\",github_default=\"$(label_value "$gh_default")\",forgejo_default=\"$(label_value "$fj_default")\"} 1"
      fi
    fi
    if ! push_target "$cache" "$FORGEJO_GIT/$FORGEJO_ORG/$name.git"; then
      log "FAIL $name: push to Forgejo"; ok=0
    fi
  fi
  gh_wiki=0
  if [ "$ok" = 1 ] && [ "$has_wiki" = true ] && wiki_exists github "$GITHUB_GIT/$GITHUB_ORG/$name.wiki.git"; then gh_wiki=1; fi
  if [ "$gh_wiki" = 1 ] && [ "$fj_wiki" != true ]; then
    # The target's wiki unit is off (tofu/forgejo/ decides): no wiki repo to push into. Reported,
    # never a failure of the code sync.
    log "SKIP $name: GitHub wiki exists, Forgejo target has its wiki unit off — wiki not copied"
    wiki_skipped=1
  elif [ "$gh_wiki" = 1 ]; then
    wcache="$CACHE_DIR/repos/$name.wiki.git"
    wurl="$FORGEJO_GIT/$FORGEJO_ORG/$name.wiki.git"
    if ! fetch_cache "$wcache" "$GITHUB_GIT/$GITHUB_ORG/$name.wiki.git"; then
      log "FAIL $name: wiki fetch from GitHub"; ok=0
    else
      # Forgejo 15 serves <repo>.wiki.git only once the wiki holds a page — an HTTP push to a
      # never-initialized wiki fails. The one API write this job makes: a placeholder page that
      # the force push below replaces (the wiki git repo of an EXISTING repo, never a repo).
      if ! wiki_exists forgejo "$wurl"; then
        log "$name: initializing the Forgejo wiki (placeholder page, replaced by the push)"
        printf '{"title":"Home","content_base64":"%s","message":"github-mirror: initialize the wiki"}' \
          "$(printf 'Placeholder; the GitHub wiki replaces it on the next push.' | base64 | tr -d '\n')" > "$WORK/wiki.json"
        api forgejo -X POST -H 'Content-Type: application/json' --data-binary @"$WORK/wiki.json" \
          "$FORGEJO_API/repos/$FORGEJO_ORG/$name/wiki/new" >/dev/null || log "$name: wiki init call failed"
      fi
      # GitHub's wiki branch is `master`; Forgejo shows its repo's wiki_branch. Push the source
      # HEAD's branch onto that one too, so the copy is what the Forgejo UI renders.
      head="$(git_as github ls-remote -q --symref "$GITHUB_GIT/$GITHUB_ORG/$name.wiki.git" HEAD 2>/dev/null \
        | awk '$1 == "ref:" { sub("^refs/heads/", "", $2); print $2 }' || true)"
      extra=()
      if [ -n "$head" ] && [ "$head" != "$wiki_branch" ] && git -C "$wcache" rev-parse -q --verify "refs/heads/$head" >/dev/null; then
        extra=("+refs/heads/$head:refs/heads/$wiki_branch")
      fi
      if push_target "$wcache" "$wurl" "${extra[@]}"; then wiki=1
      else log "FAIL $name: wiki push to Forgejo"; ok=0; fi
    fi
  fi
  if [ "$ok" = 1 ]; then last_ok="$NOW"; synced=$((synced + 1)); log "ok   $name$([ "$wiki" = 1 ] && echo ' (+wiki)')"
  else failed=$((failed + 1)); fi
  printf '%s\t%s\t%s\n' "$name" "$first_seen" "$last_ok" >> "$WORK/state.new"
  # never succeeded yet: age from when the pair was first seen, so a new target is not stale at once
  ts="$last_ok"; [ "$ts" != 0 ] || ts="$first_seen"
  metric "github_mirror_repo_sync_success{repo=\"$name\"} $ok"
  metric "github_mirror_repo_last_success_timestamp_seconds{repo=\"$name\"} $ts"
  metric "github_mirror_repo_wiki{repo=\"$name\"} $wiki"
  metric "github_mirror_repo_wiki_skipped{repo=\"$name\"} $wiki_skipped"
  metric "github_mirror_repo_archived{repo=\"$name\"} $([ "$archived" = true ] && echo 1 || echo 0)"
done < "$WORK/gh.tsv"
cat "$WORK/state.new" > "$STATE"
log "done: $synced synced, $failed failed"
finish 1
