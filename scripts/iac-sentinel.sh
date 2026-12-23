#!/usr/bin/env bash
# iac-sentinel — the IAC-G04 tamper-proof policy evaluation (docs/agents/iac-lane.md L0b).
# Evaluates PR heads against homelab-owned rules and reports to logs + pushgateway metrics.
# ENFORCEMENT (the G01 flip, 2026-08-18): when SENTINEL_STATUS_TOKEN is set (the reviewer-App
# token — never the worker's own identity, which could pass itself), each evaluated PR head
# gets an `iac-sentinel` commit status (success/failure; `error` on probe failure — fail-closed,
# the next tick heals a transient). The -iac repos' rulesets require that context. Empty token =
# the original shadow mode. Engines (operator ruling 2026-08-03: Kyverno is THE rule engine —
# CLI seat now, admission seat later; no engine sprawl):
#   path-rule  — bash/gh: worker-authored PRs must not touch .github/workflows/** (the
#                sleep-iac#28 self-merge hole; belt-of-belt for the planned push ruleset).
#                homelab#2412: a master-sync PR into a goal/** base carries master's own
#                CI-gate edits in its diff against that base, so a touched file counts only
#                when its head content differs from the default branch's at the merge base.
#   kyverno    — policy/iac/*.yaml against every k8s doc in the PR TREE (raw-YAML pass; the
#                hostile PR content is never EXECUTED — no helm, no hooks, tarball extract only)
#   gitleaks   — secret VALUES in the tree (fleet-standard scanner)
# Per-engine wall time is measured on every run (iac_sentinel_engine_seconds) — the data for
# the "when do parallel CI steps pay" question.
#
#   bash scripts/iac-sentinel.sh                      # scan open PRs of $SENTINEL_REPOS
#   bash scripts/iac-sentinel.sh --tree <repo> <ref>  # evaluate one ref (bench/manual)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ORG="${ORG:-teststuffstash}"
SENTINEL_REPOS="${SENTINEL_REPOS:-sleep-iac oracle-iac circles-iac idp-iac homelab}"  # circles-iac added 2026-08-12 (A0 gap); homelab added same day (A5 leg 1: shadow the platform tier-1 lane BEFORE the CODEOWNERS scaffold drops — argocd/resources is -iac-shaped and the tier-1 line's own removal condition is "when IAC-G04 enforces for homelab")
WORKER_AUTHOR="${WORKER_AUTHOR:-app/homelab-agents-1234}"
PUSHGATEWAY="${PUSHGATEWAY:-}"   # e.g. http://prometheus-pushgateway.monitoring.svc:9091 — empty = log-only
POLICY_DIR="${POLICY_DIR:-${HERE}/../policy/iac}"
AUDIT_POLICY_DIR="${AUDIT_POLICY_DIR:-${HERE}/../policy/iac-audit}"  # warn-only BY LOCATION (homelab#3704)
STATUS_TOKEN="${SENTINEL_STATUS_TOKEN:-}"  # reviewer-App token; empty = shadow (no GitHub writes)
SENTINEL_WAKE="${SENTINEL_WAKE:-cron}"     # cron|edge — who woke this run (homelab#650; stated per run)
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*"; }
now_ms() { date +%s%3N; }

# doorbell-collapse (homelab#938 -- ADR-106 (5), ported from coordinator-scan.sh): the
# evaluation is UNSCOPED (re-lists every open head), so N queued sibling submissions re-scan ONE
# world serially behind the mutex -- a merge-heavy evening queued 14, and the clone+tarball IO
# degraded a co-scheduled grafana for half an hour (hp-01 sda at 68% util). A STARTING evaluation
# therefore ABSORBS Pending siblings before its own listing (delete-then-list: a ring arriving
# after the delete creates a fresh Pending, which correctly survives for the next pass). Self is
# Running, not Pending; the HOSTNAME-prefix check is the belt for the no-status-yet window.
# In-cluster only (a jail/manual run has no workflow world); a failed list absorbs NOTHING --
# extra wakes just queue behind the mutex as today (rule #6).
absorb_pending_sentinel_rings() {
  [ -f /var/run/secrets/kubernetes.io/serviceaccount/namespace ] || return 0
  local ns raw names n
  ns="$(cat /var/run/secrets/kubernetes.io/serviceaccount/namespace)"
  if ! raw="$(kubectl -n "$ns" get workflows -o json 2>/dev/null)" \
     || ! jq -e . >/dev/null 2>&1 <<<"${raw:-null}"; then
    log "doorbell-collapse: workflow list PROBE-FAILED in ${ns} -- absorbing nothing (extra wakes just queue)"
    return 0
  fi
  names="$(jq -r --arg self "${HOSTNAME:-}" '.items[]?
      | (.metadata.name // "") as $n
      | select($n | startswith("iac-sentinel"))
      | select(($self | startswith($n)) | not)
      | select((.status.phase // "Pending") == "Pending")
      | $n' <<<"$raw" 2>/dev/null)" || names=""
  for n in $names; do
    if kubectl -n "$ns" delete workflow "$n" --ignore-not-found >/dev/null 2>&1; then
      log "doorbell-collapse: absorbed pending sentinel ring ${ns}/${n} -- this run's re-list covers it"
    else
      log "doorbell-collapse: could not delete ${ns}/${n} (RBAC?) -- it runs behind the mutex instead"
    fi
  done
  return 0
}
absorb_pending_sentinel_rings

METRICS=""
metric() { METRICS="${METRICS}$1\n"; }

push_metrics() {
  [ -n "$PUSHGATEWAY" ] || return 0
  # FU-176: an empty body must never reach the gateway — a push REPLACES the whole
  # job/iac-sentinel group, and a zero-PR tick's empty body used to WIPE
  # iac_sentinel_engine_seconds (2026-08-18: a clean board read as "sentinel blind" while the
  # sentinel was healthy). The cron-tick path appends the heartbeat before calling here; a
  # bench/--tree invocation must NOT (it would reset IacSentinelSilent's clock mid-outage —
  # PR#670 review), and its evaluate() always emits engine/probe rows, so nothing here can be
  # empty — the guard below is the belt for any future metric-less caller.
  [ -n "$METRICS" ] || { log "push_metrics: nothing to push (empty body would wipe the group — FU-176)"; return 0; }
  printf '%b' "$METRICS" | curl -fsS --max-time 10 --data-binary @- \
    "${PUSHGATEWAY}/metrics/job/iac-sentinel" >/dev/null 2>&1 \
    || log "pushgateway push failed (metrics stay in logs)"
}

# read_current_status <repo> <sha> — the head's LATEST `iac-sentinel` status, read once per head
# per tick (the combined-status endpoint returns the newest status per context). Sets CUR_KNOWN=1
# + CUR_STATE/CUR_DESC (both empty = no iac-sentinel status yet); a failed read leaves CUR_KNOWN=0,
# and post_status then posts as before (an unreadable head is never left unjudged).
read_current_status() {
  CUR_KNOWN=0; CUR_STATE=""; CUR_DESC=""
  [ -n "$STATUS_TOKEN" ] || return 0
  local cur
  cur="$(gh api "repos/${ORG}/$1/commits/$2/status?per_page=100" \
           --jq '[.statuses[]|select(.context=="iac-sentinel")]|first // empty|"\(.state)\t\(.description // "")"' 2>/dev/null)" || return 0
  CUR_KNOWN=1
  [ -n "$cur" ] && IFS=$'\t' read -r CUR_STATE CUR_DESC <<<"$cur"
  return 0
}

# post_status <repo> <sha> <state> <description> — the enforcement write, made only when it would
# CHANGE the head's check: GitHub keeps at most 1000 statuses per sha+context, and a re-post of an
# unchanged verdict every tick filled sleep-iac#80's head (2026-09-04) — after which its required
# check could never move again. Liveness never rode these posts (IacSentinelSilent keys on the
# pushgateway heartbeat, iac-lane.md §L0b). A failed POST is loud but non-fatal: the required check
# simply stays pending/stale and the next tick retries; a head AT the cap is logged as such and is
# not a run failure (only a new head push clears it).
post_status() {
  [ -n "$STATUS_TOKEN" ] || return 0
  if [ "${CUR_KNOWN:-0}" = 1 ] && [ "$CUR_STATE" = "$3" ] && [ "$CUR_DESC" = "$4" ]; then
    log "[$1@$2] status unchanged ($3) — not re-posted"
    return 0
  fi
  local code
  code="$(curl -sS --max-time 10 -o "$WORK/status-post.out" -w '%{http_code}' \
       -H "Authorization: token $STATUS_TOKEN" -H "Accept: application/vnd.github+json" \
       "https://api.github.com/repos/${ORG}/$1/statuses/$2" \
       -d "{\"state\":\"$3\",\"context\":\"iac-sentinel\",\"description\":\"$4\"}" 2>/dev/null)" || code="${code:-000}"
  case "$code" in
    2??) ;;
    422)
      if grep -qi 'maximum number' "$WORK/status-post.out" 2>/dev/null; then
        log "[$1@$2] STATUS CAP REACHED — GitHub holds 1000 iac-sentinel statuses on this head and refuses more; its check stays '${CUR_STATE:-?}' until a new head is pushed (wanted: $3)"
      else
        log "[$1@$2] STATUS POST FAILED ($3, HTTP 422) — check stays pending, next tick retries"
      fi ;;
    *) log "[$1@$2] STATUS POST FAILED ($3, HTTP $code) — check stays pending, next tick retries" ;;
  esac
  return 0
}

# post_status_ctx <repo> <sha> <context> <state> <description> — same write, any context (the
# management-sentinel no-root verdict below rides the same App token: ADR-130, one App per role).
post_status_ctx() {
  [ -n "$STATUS_TOKEN" ] || return 0
  if ! curl -fsS --max-time 10 \
       -H "Authorization: token $STATUS_TOKEN" -H "Accept: application/vnd.github+json" \
       "https://api.github.com/repos/${ORG}/$1/statuses/$2" \
       -d "{\"state\":\"$4\",\"context\":\"$3\",\"description\":\"$5\"}" >/dev/null 2>&1; then
    log "[$1@$2] STATUS POST FAILED ($3=$4) — check stays pending, next tick retries"
  fi
}

# ── the box-posted contexts' IN-CLUSTER half (ADR-131, docs/management-box.md §MB3 scope split) ──
# A homelab head that touches NO path of a box-judged surface gets that surface's success HERE, on
# the edge's timescale (seconds after a push), so the management box — a ≤5-min tick — only ever
# answers heads it alone can judge, and a box outage holds only those. Same policy file (THIS
# clone's master copy, never the PR's), same classifier (mgmt-lib's), same App identity. The box
# skips a head that already carries the context, so the two never disagree: a surface-touching
# head gets NOTHING from here and waits for the box's verdict. Operator, 2026-09-13 (homelab#1629:
# a reviewer spawned and stood aside while the box's tick had not come).
# One row per box-posted REQUIRED context — "<context>|<classifier>|<success description>", the
# classifier a mgmt-lib function taking <repo-dir> <ref> with the head's changed paths on stdin and
# printing the surface's paths among them (empty = the surface is untouched; rc ≠ 0 = could not
# classify, post nothing). Adding a box surface = adding a row (ADR-152 step 1 added the second).
# ⚠ The lib lives under mgmt/scripts/ since #2088 (2026-09-15). This probe read `${HERE}/mgmt-lib.sh`
# until 2026-10-27 and the function returned 0 SILENTLY for six weeks — every "no box-held surface"
# status in that window was the box's (`[e:…]` prefix), the in-cluster half was off and nobody saw
# it. mgmt-policy-test now resolves this very line and runs the call shape below; a missing input
# here is a loud line per head, never a quiet return.
MGMT_LIB="${HERE}/../mgmt/scripts/mgmt-lib.sh"
MGMT_POLICY="${HERE}/../policy/mgmt/plan-input.yaml"
MGMT_BOX_SURFACES=(
  "management-sentinel|mgmt_roots_touched_at|no box-held surface touched (in-cluster)"   # the tofu roots — the box plans them
  "opnsense-test-vm|mgmt_router_touched_at|n/a: no router path in this head (in-cluster)" # router_test_vm.paths — the box runs test VM 9110
)
mgmt_box_surfaces_post() {   # <repo> <pr> <sha>
  local repo="$1" pr="$2" sha="$3" present files fetched=0 row ctx fn desc touched
  [ "$repo" = "homelab" ] && [ "$pr" != "-" ] && [ -n "$STATUS_TOKEN" ] || return 0
  [ -f "$MGMT_LIB" ] && [ -f "$MGMT_POLICY" ] || { log "[$repo#$pr] box surfaces: INPUT MISSING ($MGMT_LIB / $MGMT_POLICY) — the in-cluster half is OFF, the box posts every verdict (the #2088 move class)"; return 0; }
  present="$(gh api "repos/${ORG}/${repo}/commits/${sha}/status" --jq '[.statuses[].context]|unique|.[]' 2>/dev/null)" || { log "[$repo#$pr] box surfaces: status probe failed — leaving the head to the box"; return 0; }
  for row in "${MGMT_BOX_SURFACES[@]}"; do
    IFS='|' read -r ctx fn desc <<<"$row"
    grep -qxF -- "$ctx" <<<"$present" && continue   # the box (or an earlier tick) already judged it
    if [ "$fetched" = 0 ]; then   # one file-list read per head, only when some context is still absent
      files="$(gh api "repos/${ORG}/${repo}/pulls/${pr}/files" --paginate --jq '.[].filename' 2>/dev/null)" || { log "[$repo#$pr] box surfaces: file list probe failed — leaving the head to the box"; return 0; }
      fetched=1
    fi
    # the classifier, from the trusted tree; REPO is where devbox resolves (this clone's root).
    # FAIL CLOSED: an empty path list is a SUCCESS status, so the classifier's rc must reach this
    # `||` — the *_at wrappers keep it across their temp-file cleanup and the classifiers fail on
    # any policy read error (a nested-devbox hiccup once read as "no root touched"; review finding
    # on #1631). A failure posts nothing; the box's tick judges the head instead.
    touched="$(REPO="${HERE}/.." bash -c '. "$1"; printf "%s\n" "$3" | "$2" "$REPO" HEAD' _ "$MGMT_LIB" "$fn" "$files" 2>/dev/null)" || { log "[$repo#$pr] $ctx: classifier failed — leaving the head to the box"; continue; }
    if [ -z "$touched" ]; then
      post_status_ctx "$repo" "$sha" "$ctx" success "$desc"
      log "[$repo#$pr@${sha:0:8}] $ctx=success — surface untouched (in-cluster half)"
    else
      log "[$repo#$pr@${sha:0:8}] $ctx: touches $(tr '\n' ' ' <<<"$touched")— the box judges it"
    fi
  done
}

# ── the chain's revert arm (homelab#2561, FU-1990) ───────────────────────────────────────────
# `workflow-pin-revert` / `tofu-image-revert` (agents/coordinator/deploy-revert-argo.yaml) open
# their revert PRs from the SAME App as the worker, so a `git revert` of a pin-only workflow merge
# reads here as a worker editing `.github/workflows/**` — this rule's own violation, on a PR the
# chain is supposed to merge unattended (#2177, #2358: armed, reflex-APPROVED, structurally red).
# The arm admits exactly the chain's shape and nothing else — the SAME predicate
# scripts/governance-lint.sh applies, with the same (prefix, trailer, file set) triple:
#   revert-wf-<sha8>   reverted-pins:    ^\.github/workflows/
#   revert-img-<sha8>  reverted-images:  ^tofu/.*\.tf$
#   - the head ref is `revert-<kind>-<sha8>` and the body carries the kind's line-anchored trailer;
#   - EVERY changed file is one the chain reverts (the kind's file set);
#   - <sha8> is a commit ON the default branch, and per file the head blob IS <sha8>^'s
#     (byte-for-byte) with the default branch still at <sha8>'s — a revert RESTORES, it never
#     invents, and it undoes the LATEST change, never an older state.
# Every read fails CLOSED: a read we could not make is no exemption (the head stays red), and a
# blob sha that is not 40-hex is a read we could not make (`null` must never compare equal).
# ⚖ REACHABILITY, stated not hidden: only the wf row can fire here — this rule matches
# `.github/workflows/` and `scripts/ci`, and `tofu/` is neither. The img row is the CHAIN's
# predicate, kept so the arm stays right if the rule widens; a `revert-img-` head that smuggles a
# CI-gate path is declined by the file set either way.
# Sets RV_KIND/RV_SHA8 for the caller's log line. 0 = exempt, 1 = not the chain's shape.
revert_arm_exempts() {   # <repo> <pr> <ref> <default-branch> <all changed files, one per line>
  local repo="$1" pr="$2" ref="$3" def="$4" files="$5"
  local meta rv_ref rv_body kind sha8 trailer files_re parent st f h w b n v
  RV_KIND=""; RV_SHA8=""
  [ -n "$def" ] && [ -n "$files" ] || return 1
  meta="$(gh api "repos/${ORG}/${repo}/pulls/${pr}" 2>/dev/null)" || return 1
  rv_ref="$(jq -r '.head.ref // ""' <<< "$meta" 2>/dev/null)" || return 1
  rv_body="$(jq -r '.body // ""' <<< "$meta" 2>/dev/null)" || return 1
  [[ "$rv_ref" =~ ^revert-(wf|img)-([0-9a-f]{8})$ ]] || return 1
  kind="${BASH_REMATCH[1]}"; sha8="${BASH_REMATCH[2]}"
  case "$kind" in
    wf)  trailer='reverted-pins:';   files_re='^\.github/workflows/' ;;
    img) trailer='reverted-images:'; files_re='^tofu/.*\.tf$' ;;
  esac
  grep -qE "^[[:space:]]*${trailer}" <<< "$rv_body" || return 1
  grep -qvE "$files_re" <<< "$files" && return 1
  # <sha8> must be a MERGED commit: its first parent readable, and <sha8> an ancestor of the
  # default branch (compare's `behind`/`identical`; a branch-carried sha8 reads `ahead`/`diverged`).
  parent="$(gh api "repos/${ORG}/${repo}/commits/${sha8}" --jq '.parents[0].sha' 2>/dev/null)" || return 1
  grep -Eq '^[0-9a-f]{40}$' <<< "$parent" || return 1
  st="$(gh api "repos/${ORG}/${repo}/compare/${def}...${sha8}" --jq '.status' 2>/dev/null)" || return 1
  case "$st" in behind|identical) ;; *) return 1 ;; esac
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    h="$(gh api "repos/${ORG}/${repo}/contents/${f}?ref=${ref}"    --jq '.sha' 2>/dev/null)" || return 1
    w="$(gh api "repos/${ORG}/${repo}/contents/${f}?ref=${parent}" --jq '.sha' 2>/dev/null)" || return 1
    b="$(gh api "repos/${ORG}/${repo}/contents/${f}?ref=${sha8}"   --jq '.sha' 2>/dev/null)" || return 1
    n="$(gh api "repos/${ORG}/${repo}/contents/${f}?ref=${def}"    --jq '.sha' 2>/dev/null)" || return 1
    for v in "$h" "$w" "$b" "$n"; do grep -Eq '^[0-9a-f]{40}$' <<< "$v" || return 1; done
    [ "$h" = "$w" ] || return 1
    [ "$n" = "$b" ] || return 1
  done <<< "$files"
  RV_KIND="$kind"; RV_SHA8="$sha8"
  return 0
}

# evaluate_tree <repo> <ref/sha> <pr-number-or-'-'> <author-or-'-'> → violations counted in $VIOLATIONS
# (callers use evaluate() below, which drops the tree afterwards)
evaluate_tree() {
  repo="$1"; ref="$2"; pr="$3"; author="$4"
  VIOLATIONS=0
  GITLEAKS_TOOL_ERROR=0
  KYVERNO_TOOL_ERROR=0
  tree="$WORK/${repo}-${ref}"
  t0=$(now_ms)
  mkdir -p "$tree"
  if [ -n "${SMOKE_SRC:-}" ]; then
    # --smoke (homelab#1134 leg 3): the SAME engines over the LOCAL checkout — tracked files +
    # worktree state, never .git/.devbox (`ls-files`, not a directory walk), no GitHub. This is
    # what `ci` runs so a toolchain-lock bump that breaks an engine reds ITS OWN PR instead of
    # the whole merge path one sentinel tick after it lands (#1131: kyverno 1.19.0, 8/8 PRs).
    if ! git -C "$SMOKE_SRC" ls-files -z --cached --others --exclude-standard \
           | tar -C "$SMOKE_SRC" --null -T - -czf "$tree.tgz" 2>/dev/null \
       || ! tar -xzf "$tree.tgz" -C "$tree" 2>/dev/null; then
      log "[$repo@$ref] SMOKE TREE BUILD FAILED"
      return 1
    fi
  # Tarball fetch, never a clone: no hooks, no submodules — hostile PR content is data here.
  elif ! gh api "repos/${ORG}/${repo}/tarball/${ref}" > "$tree.tgz" 2>/dev/null \
     || ! tar -xzf "$tree.tgz" -C "$tree" --strip-components=1 2>/dev/null; then
    log "[$repo#$pr@$ref] FETCH FAILED — skipping (rule #6: loud, not silently green)"
    metric "iac_sentinel_probe_failed{repo=\"$repo\",pr=\"$pr\"} 1"
    return 1
  fi
  t_fetch=$(( $(now_ms) - t0 ))

  # ── path rule (worker-authored PRs only) ─────────────────────────────────────────────
  t0=$(now_ms)
  if [ "$pr" != "-" ] && [ "$author" = "$WORKER_AUTHOR" ]; then
    # The UNFILTERED file list is read once: the #2412 filter below narrows `touched`, and the
    # revert arm needs every changed file (a revert that smuggles a file outside the chain's shape
    # is not the chain's revert). Same single API call as before.
    all_files="$(gh api "repos/${ORG}/${repo}/pulls/${pr}/files" --paginate --jq '.[].filename' 2>/dev/null || true)"
    touched="$(printf '%s\n' "$all_files" | grep -E '^\.github/workflows/|^scripts/ci' || true)"
    if [ -n "$touched" ]; then
      # homelab#2412 — a master-sync PR into a goal/** base forks from the goal tip, so its diff
      # against that base IS master's content: master's own CI-gate edits were attributed to the
      # worker. The predicate is "content NOT reachable from origin/master", so keep only the
      # files whose head content differs from the default branch's at MB = merge-base(default,
      # head). For a PR based on the default branch MB is the base, so this is a no-op there.
      # Fail CLOSED: a read that cannot see does not clear the head.
      def="$(gh api "repos/${ORG}/${repo}" --jq '.default_branch' 2>/dev/null)" || def=""
      mb=""
      if [ -n "$def" ]; then
        mb="$(gh api "repos/${ORG}/${repo}/compare/${def}...${ref}" --jq '.merge_base_commit.sha' 2>/dev/null)" || mb=""
      fi
      if [ -z "$def" ] || ! grep -Eq '^[0-9a-f]{40}$' <<< "$mb"; then
        log "[$repo#$pr] path-rule: master-reachability read FAILED (default branch '${def:-?}', merge base '${mb:-?}') — refusing to clear the head (homelab#2412)"
        metric "iac_sentinel_probe_failed{repo=\"$repo\",pr=\"$pr\"} 1"
        VIOLATIONS=$((VIOLATIONS + 1))
        touched=""
      else
        own=""
        for f in $touched; do
          head_blob="$(gh api "repos/${ORG}/${repo}/contents/${f}?ref=${ref}" --jq '.sha' 2>/dev/null || echo -)"
          mb_blob="$(gh api "repos/${ORG}/${repo}/contents/${f}?ref=${mb}" --jq '.sha' 2>/dev/null || echo -)"
          [ "$head_blob" = "$mb_blob" ] || own="${own}${f}"$'\n'
        done
        touched="$(printf '%s' "$own" | grep . || true)"
      fi
    fi
    # ── the chain's revert arm (homelab#2561) ─────────────────────────────────────────────
    # A `revert-wf-<sha8>` head whose every changed file is restored byte-for-byte to <sha8>^ is
    # the FU-1990 chain's own revert, not a worker edit — the exemption the arm's header defines.
    # Fail-closed: any read the arm could not make leaves `touched` alone (the head stays red).
    if [ -n "$touched" ] && revert_arm_exempts "$repo" "$pr" "$ref" "$def" "$all_files"; then
      log "[$repo#$pr] path-rule: revert-${RV_KIND}-${RV_SHA8} — the chain's own revert (every changed file restored byte-for-byte to ${RV_SHA8}^, ${RV_KIND} trailer present); the CI-gate touch is not a worker edit (homelab#2561)"
      touched=""
    fi
    if [ -n "$touched" ]; then
      VIOLATIONS=$((VIOLATIONS + 1))
      log "[$repo#$pr] VIOLATION path-rule: worker PR touches CI-gate files:"
      printf '%s\n' "$touched" | sed 's/^/    /'
      metric "iac_sentinel_violations{repo=\"$repo\",pr=\"$pr\",rule=\"workflow-touch\"} 1"
    fi
  fi
  t_path=$(( $(now_ms) - t0 ))

  # ── collect k8s docs (apiVersion+kind) from the tree into one resource file ──────────
  t0=$(now_ms)
  : > "$tree/.sentinel-resources.yaml"
  while IFS= read -r f; do
    # yq (go) parses what it can; unparseable helm-template yaml is skipped here — the raw pass
    # covers plain manifests, the render pass (v2) will cover templated ones.
    # comments are STRIPPED: yq keeps a file's head comment attached to its first doc, and the
    # `---` it then emits can strand that comment as a document of its own — which kyverno
    # refuses to load ("Object 'Kind' is missing"), failing the whole resource file.
    # `kustomize.config.k8s.io/*` docs are EXCLUDED (homelab#1134): a `Kustomization` is
    # kustomize build config, not a cluster object — no policy targets the kind — and it carries
    # no metadata.name, so kyverno ≥1.19 (which indexes loaded resources by kind/ns/name)
    # PANICS on the second one (`kustomizations.kustomize.config.k8s.io "" already exists`),
    # rc=2 with no fail-summary. Verified 2026-09-01: with them dropped, 1.19.0 reproduces
    # 1.18.2's verdicts exactly over this repo's 302 remaining docs.
    docs="$(yq eval-all '(select(tag == "!!map" and .apiVersion != null and .kind != null and (.apiVersion | test("^kustomize\\.config\\.k8s\\.io/") | not))) | ... comments=""' "$f" 2>/dev/null || true)"
    [ -n "$docs" ] && [ "$docs" != "null" ] \
      && printf -- '---\n%s\n' "$docs" >> "$tree/.sentinel-resources.yaml"
  done < <(find "$tree" \( -name '*.yaml' -o -name '*.yml' \) -not -path '*/.github/*' -not -name '.sentinel-resources.yaml')
  n_docs="$(grep -c '^kind:' "$tree/.sentinel-resources.yaml" 2>/dev/null)"
  case "${n_docs:-}" in ''|*[!0-9]*) n_docs=0;; esac
  t_collect=$(( $(now_ms) - t0 ))

  # ── kyverno (THE rule engine) ────────────────────────────────────────────────────────
  t0=$(now_ms)
  if [ "$n_docs" -gt 0 ]; then
    # Per-repo baseline exceptions (policy/iac/exceptions/<repo>.yaml) — read from the
    # sentinel's OWN master clone, never the scanned tree: a hostile PR editing its copy of
    # the exception list changes nothing here.
    exc="$POLICY_DIR/exceptions/${repo}.yaml"
    # No --audit-warn (homelab#3704): the policies are ValidatingPolicies, for which the flag has
    # no effect on 1.20 and on 1.19.2 only relabels every fail "as audit warning" (still counted).
    # Audit-only rules live in $AUDIT_POLICY_DIR and run as their own pass below.
    if [ -f "$exc" ]; then
      kout="$(kyverno apply "$POLICY_DIR" --resource "$tree/.sentinel-resources.yaml" --exceptions "$exc" 2>&1)"
    else
      # Say it. A missing exceptions file is not an error (a repo may legitimately need no
      # waivers) but it CHANGES THE VERDICT, and saying nothing is what made the worktree
      # defect above cost a debugging session: the run looked like it worked and returned 35
      # authentic-looking violations.
      log "[$repo] no exceptions file at $exc — kyverno running with NO exceptions"
      kout="$(kyverno apply "$POLICY_DIR" --resource "$tree/.sentinel-resources.yaml" 2>&1)"
    fi
    krc=$?
    # An all-zero summary over a non-empty resource file is the engine having loaded NO policy:
    # the CLI skips a whole policy dir it cannot parse one file of, says so only at -v 3, and
    # exits 0 (kyverno 1.19.2 on a policies.kyverno.io/v1 PolicyException, homelab#3704) — a
    # silent vacuous pass. Same class as the no-summary error below: a probe failure.
    if grep -qE 'pass: 0, fail: 0, warn: 0, error: 0, skip: 0' <<< "$kout"; then
      krc=3; kout="$(printf 'kyverno evaluated nothing (all-zero summary over %s docs) — no policy loaded from %s\n%s' "$n_docs" "$POLICY_DIR" "$kout")"
    fi
    if [ $krc -ne 0 ]; then
      nfail="$(printf '%s' "$kout" | grep -oE 'fail: [0-9]+' | grep -oE '[0-9]+' | sed -n 1p)"
      [ $krc -eq 3 ] && nfail=""
      if [ -z "$nfail" ]; then
        # homelab#1134 — the gitleaks discrimination, ported: kyverno exiting non-zero WITHOUT a
        # `fail: N` summary is the ENGINE erroring (a broken binary, a flag change, a loader
        # regression — the 1.19.0 bump froze 8/8 open PRs this way), not a manifest violating a
        # policy. A tool error is a PROBE failure: error status, healed next tick — never a
        # "violation" with rule `?` and no detail, which reads as a policy verdict and is
        # permanent instead of self-healing.
        log "[$repo#$pr@$ref] kyverno TOOL ERROR (rc=$krc, no fail-summary) — probe failed, not a finding:"
        # the CLI's deprecation warnings come first (one per policy file) and filled all eight
        # lines, hiding the cause — #3782's was a panic on two fixture XRs with one name
        grep -v ' is deprecated and will be removed ' <<< "$kout" | head -8 | sed 's/^/    /'
        metric "iac_sentinel_probe_failed{repo=\"$repo\",pr=\"$pr\"} 1"
        KYVERNO_TOOL_ERROR=1
      else
        VIOLATIONS=$((VIOLATIONS + nfail))
        log "[$repo#$pr@$ref] VIOLATION kyverno (${nfail} failing):"
        printf '%s\n' "$kout" | grep -E "fail|→|message" | sed -n 1,20p | sed 's/^/    /'
        metric "iac_sentinel_violations{repo=\"$repo\",pr=\"$pr\",rule=\"kyverno\"} ${nfail}"
      fi
    fi
    # The audit pass: every fail here is a WARNING (logged, never a violation, never red). A tool
    # error here is still a probe failure — a broken audit dir must not read as "no warnings".
    if [ -d "$AUDIT_POLICY_DIR" ]; then
      aout="$(kyverno apply "$AUDIT_POLICY_DIR" --resource "$tree/.sentinel-resources.yaml" 2>&1)"
      arc=$?
      nwarn="$(printf '%s' "$aout" | grep -oE 'fail: [0-9]+' | grep -oE '[0-9]+' | sed -n 1p)"
      if { [ $arc -ne 0 ] && [ -z "$nwarn" ]; } || grep -qE 'pass: 0, fail: 0, warn: 0, error: 0, skip: 0' <<< "$aout"; then
        log "[$repo#$pr@$ref] kyverno TOOL ERROR in the audit pass (rc=$arc) — probe failed, not a finding:"
        grep -v ' is deprecated and will be removed ' <<< "$aout" | head -8 | sed 's/^/    /'
        # one series per {repo,pr}: a duplicate label set 400s the whole push (#682)
        [ "${KYVERNO_TOOL_ERROR:-0}" -eq 1 ] || metric "iac_sentinel_probe_failed{repo=\"$repo\",pr=\"$pr\"} 1"
        KYVERNO_TOOL_ERROR=1
      elif [ "${nwarn:-0}" -gt 0 ] 2>/dev/null; then
        log "[$repo#$pr@$ref] kyverno AUDIT warnings: ${nwarn} (policy/iac-audit — reported, not counted as violations)"
      fi
    fi
  fi
  t_kyverno=$(( $(now_ms) - t0 ))

  # ── gitleaks (secret values) ─────────────────────────────────────────────────────────
  t0=$(now_ms)
  # --config from the sentinel's own clone: gitleaks would otherwise auto-read the SCANNED
  # tree's .gitleaks.toml, letting a hostile PR allowlist its own leak.
  gitleaks detect --no-git --source "$tree" --no-banner --exit-code 9 \
    --config "$POLICY_DIR/gitleaks.toml" >/dev/null 2>&1
  grc=$?
  # exit 9 = leaks found — set explicitly so tool errors ≠ findings, and CONSUMED as such
  # (2026-08-19: the old `if ! gitleaks` counted ANY nonzero — a missing/broken binary (127) or
  # a config error read as "secret material in the tree" and would post a failure status with a
  # bogus reason; a tool error is a PROBE failure → error status, healed next tick).
  if [ "$grc" -eq 9 ]; then
    VIOLATIONS=$((VIOLATIONS + 1))
    log "[$repo#$pr@$ref] VIOLATION gitleaks: secret material in the tree (details withheld from logs)"
    metric "iac_sentinel_violations{repo=\"$repo\",pr=\"$pr\",rule=\"gitleaks\"} 1"
  elif [ "$grc" -ne 0 ]; then
    log "[$repo#$pr@$ref] gitleaks TOOL ERROR (rc=$grc) — probe failed, not a finding"
    metric "iac_sentinel_probe_failed{repo=\"$repo\",pr=\"$pr\"} 1"
    GITLEAKS_TOOL_ERROR=1
  fi
  t_gitleaks=$(( $(now_ms) - t0 ))

  total=$(( t_fetch + t_path + t_collect + t_kyverno + t_gitleaks ))
  log "[$repo#$pr@$ref] engines(ms): fetch=$t_fetch path=$t_path collect=$t_collect(docs=$n_docs) kyverno=$t_kyverno gitleaks=$t_gitleaks total=$total violations=$VIOLATIONS"
  for e in fetch:$t_fetch path:$t_path collect:$t_collect kyverno:$t_kyverno gitleaks:$t_gitleaks; do
    # ⚠ label sets must be UNIQUE across every evaluate() of ONE tick: the pushgateway rejects a
    # body carrying duplicate-labeled samples WHOLESALE (probed live 2026-08-19: HTTP 400,
    # "collected before with the same name and label values") — without `pr` here, any tick with
    # ≥2 open PRs in one repo lost its ENTIRE push, heartbeat included (push_failure_time_seconds
    # vs push_time_seconds on the group was the tell; IacSentinelSilent's first firing was this).
    metric "iac_sentinel_engine_seconds{engine=\"${e%%:*}\",repo=\"$repo\",pr=\"$pr\"} $(python3 -c "print(${e##*:}/1000)")"
  done
  return 0
}

# evaluate — evaluate_tree, then DROP that tree (FU-328). Trees used to pile up in $WORK until
# EXIT: one ~80 MB homelab tree (10.5 MB tarball + 69 MB extracted) per open head, 230 MB–1 GB a
# run on the node disk. The workflow's scratch is now a memory-backed emptyDir counted against the
# pod's 1Gi limit, so only one tree may exist at a time; nothing reads a tree after its verdict
# (VIOLATIONS / *_TOOL_ERROR / n_docs are plain variables). Every return path drops it, failed
# fetches included.
evaluate() {
  local rc=0
  evaluate_tree "$@" || rc=$?
  rm -rf "$WORK/${1}-${2}" "$WORK/${1}-${2}.tgz"
  return "$rc"
}

if [ "${1:-}" = "--tree" ]; then
  evaluate "$2" "$3" "-" "-"
  push_metrics
  exit 0
fi

# --smoke [repo-root]: run every engine over the local checkout and exit by the SAME
# discrimination the tick posts as a status — the CI gate homelab#1134 found missing. No
# metrics push (never reset IacSentinelSilent's clock from a bench run — the --tree rule).
#   2 = an ENGINE could not run (the #1131 class: a lock bump broke a required check's tool)
#   1 = a real policy/secret violation in the tree (the sentinel would red this head anyway)
#   0 = clean
if [ "${1:-}" = "--smoke" ]; then
  SMOKE_SRC="$(cd "${2:-$HERE/..}" && pwd)"
  export SMOKE_SRC
  # The repo IDENTITY, not the checkout's directory name. Every other path is HANDED the repo
  # name ($SENTINEL_REPOS, or a CLI arg) and spends it on both `gh pr list --repo ORG/<repo>`
  # and exceptions/<repo>.yaml; --smoke is the only caller whose input is a DIRECTORY, so it is
  # the only one that must reconstruct it. This was `basename $(rev-parse --show-toplevel)`,
  # correct for a clone or actions/checkout — but a linked WORKTREE's toplevel is named after
  # the branch/agent, so the name came out `agent-<id>`/`wt-<slug>`, no exceptions file of that
  # name exists, and the branch below then ran kyverno with NO exceptions AT ALL, silently
  # reporting all 35 baseline namespaces/ClusterRoles as violations. The worktree is the
  # STANDARD seat/subagent lane (the shared checkout must never branch-switch), so that was
  # every worktree session's smoke. Prefer the remote — it names the GitHub repo, which is what
  # the other paths mean by $repo — then the COMMON git dir, which is worktree-invariant.
  smoke_remote="$(git -C "$SMOKE_SRC" remote get-url origin 2>/dev/null || true)"
  smoke_common="$(git -C "$SMOKE_SRC" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [ -n "$smoke_remote" ]; then
    smoke_repo="$(basename -s .git "$smoke_remote")"
  elif [ -n "$smoke_common" ]; then
    smoke_repo="$(basename "$(dirname "$smoke_common")")"
  else
    smoke_repo="$(basename "$SMOKE_SRC")"
  fi
  if ! evaluate "$smoke_repo" "local" "-" "-"; then
    log "SMOKE: tree build failed"; exit 2
  fi
  if [ "${KYVERNO_TOOL_ERROR:-0}" -ne 0 ] || [ "${GITLEAKS_TOOL_ERROR:-0}" -ne 0 ]; then
    log "SMOKE FAIL: an engine could not run — this lock/toolchain would freeze the merge path at the next sentinel tick (homelab#1134)"; exit 2
  fi
  if [ "$VIOLATIONS" -ne 0 ]; then
    log "SMOKE FAIL: $VIOLATIONS violation(s) in the local tree (exceptions: $POLICY_DIR/exceptions/${smoke_repo}.yaml)"; exit 1
  fi
  log "SMOKE OK: engines ran, 0 violations (docs=$n_docs)"; exit 0
fi

# Verdict reuse: every ring re-lists every open head, and each
# homelab head costs ~50-70 s (gitleaks full tree + collect over ~800 docs), so 13 open PRs made a
# run 5-11 min behind the mutex, the required check lagging each new head 10-20 min. A verdict is a
# pure function of (tree = sha, rules, engines), so a success/failure the sentinel posted for this
# sha under the SAME key is reused instead of recomputed. The key hashes everything the verdict
# reads that the sha does not pin: this script, both policy dirs (exceptions + gitleaks.toml
# included) and the engine versions. Any change there re-judges every head once. Never reused:
# `error` (a probe that failed must retry), an unreadable status (judged, as before), and
# worker-authored heads (the path rule + revert arm read the PR and the default branch, which can
# move under a fixed sha). The key rides the status description as "[key:<12 hex>]".
verdict_key() {
  {
    cat "$HERE/iac-sentinel.sh"
    local d f
    for d in "$POLICY_DIR" "$AUDIT_POLICY_DIR"; do
      [ -d "$d" ] || continue
      find "$d" -type f -print 2>/dev/null | LC_ALL=C sort | while read -r f; do
        printf '\n== %s\n' "${f#"$d"/}"; cat "$f"
      done
    done
    kyverno version 2>/dev/null; gitleaks version 2>/dev/null; yq --version 2>/dev/null
  } | sha256sum | cut -c1-12
}
VERDICT_KEY="$(verdict_key)"
KEY_TAG="[key:${VERDICT_KEY}]"
# verdict_reusable <author> — after read_current_status: 0 when this head already carries a final
# verdict made under the current key.
verdict_reusable() {
  [ -n "$STATUS_TOKEN" ] && [ "${CUR_KNOWN:-0}" = 1 ] || return 1
  [ "$1" != "$WORKER_AUTHOR" ] || return 1
  case "$CUR_STATE" in success|failure) ;; *) return 1 ;; esac
  case "$CUR_DESC" in *"$KEY_TAG") return 0 ;; esac
  return 1
}
log "verdict key ${VERDICT_KEY} (heads already judged under it are reused, not re-evaluated)"

for repo in $SENTINEL_REPOS; do
  prs="$(gh pr list --repo "${ORG}/${repo}" --state open --json number,headRefOid,author \
           --jq '.[] | "\(.number) \(.headRefOid) \(.author.login)"' 2>/dev/null)" || {
    log "[$repo] PR list PROBE FAILED — skipped"; continue; }
  [ -n "$prs" ] || { log "[$repo] no open PRs"; continue; }
  while read -r num sha author; do
    [ -n "$num" ] || continue
    # homelab#650 backstop accounting: a CRON tick posting the FIRST iac-sentinel status on a
    # head that is old enough for the edge to have fired = A MISSED RING, said loudly (the
    # "cron-serviced dispatch is a defect with an id" rule, transposed). This is what earns the
    # backstop its sparse cadence (hourly since 2026-08-20; operator: sensors do the heavy
    # lifting) and would earn "no cron at all" if it stays silent. Heads younger than 10min are
    # skipped — the exporter's 120s poll simply may not have fired yet.
    # The ONE status read per head per tick: it feeds both this accounting and post_status's
    # change test (the backstop's own `have` probe used to be a second read of the same endpoint).
    read_current_status "$repo" "$sha"
    if [ "$SENTINEL_WAKE" = "cron" ] && [ -n "$STATUS_TOKEN" ]; then
      if [ "$CUR_KNOWN" = 1 ] && [ -z "$CUR_STATE" ]; then
        age=$(( $(date +%s) - $(date -d "$(gh api "repos/${ORG}/${repo}/commits/${sha}"                 --jq '.commit.committer.date' 2>/dev/null || echo now)" +%s 2>/dev/null || date +%s) ))
        if [ "$age" -gt 600 ]; then
          log "[$repo#$num@$sha] ⚠ CRON-SERVICED — first status by the BACKSTOP on a ${age}s-old head: the edge missed this ring (homelab#650)"
          # {repo,pr} like every sibling per-PR metric — an unlabeled line duplicates when TWO
          # virgin heads hit one tick, and a duplicate label set 400s the WHOLE push (the exact
          # #682 class this file just got fixed for; caught by the PR#702 review).
          metric "iac_sentinel_cron_serviced_timestamp_seconds{repo=\"$repo\",pr=\"$num\"} $(date +%s)"
        fi
      fi
    fi
    mgmt_box_surfaces_post "$repo" "$num" "$sha"
    if verdict_reusable "$author"; then
      log "[$repo#$num@$sha] already judged ($CUR_STATE) under key ${VERDICT_KEY} — reused, not re-evaluated"
      metric "iac_sentinel_verdict_reused{repo=\"$repo\",pr=\"$num\"} 1"
      continue
    fi
    if evaluate "$repo" "$sha" "$num" "$author"; then
      if [ "${GITLEAKS_TOOL_ERROR:-0}" -ne 0 ] || [ "${KYVERNO_TOOL_ERROR:-0}" -ne 0 ]; then
        # an engine that could not run means the verdict is INCOMPLETE — fail closed as a probe
        # error (never success, and never a "violation" with a bogus reason); next tick retries.
        post_status "$repo" "$sha" error "sentinel probe failed (engine tool error) — retries next tick"
      elif [ "$VIOLATIONS" -eq 0 ]; then
        post_status "$repo" "$sha" success "0 violations (kyverno + gitleaks + path-rule) ${KEY_TAG}"
      else
        post_status "$repo" "$sha" failure "$VIOLATIONS violation(s) — details in the iac-sentinel workflow logs ${KEY_TAG}"
      fi
    else
      # fetch/probe failure: fail CLOSED (error state), not silently green — transient
      # failures heal on the next tick, which re-evaluates every open PR head.
      post_status "$repo" "$sha" error "sentinel probe failed — retries next tick"
    fi
  done <<EOF2
$prs
EOF2
done
# FU-176: the per-tick heartbeat — CRON-TICK PATH ONLY (never --tree: a manual bench run with
# PUSHGATEWAY set would reset IacSentinelSilent's staleness clock and mask the outage being
# debugged). Appending it here also guarantees a zero-PR tick pushes a non-empty body, which is
# what stops the group wipe. Freshness keys on this metric (iac-lane.md §L0b); engine rows exist
# only for ticks that evaluated a PR.
metric "iac_sentinel_last_run_timestamp_seconds $(date +%s)"
# homelab#650: state the wake source, so "% of evaluations edge-served" is a number (the FU-144
# acceptance shape). A DISTINCT metric name per source — never a label on the heartbeat: a POST
# replaces per metric NAME within the group, so a labeled heartbeat would let an edge run erase
# the cron's series (and vice versa). changes(edge)/changes(cron+edge) is the ratio.
metric "iac_sentinel_wake_${SENTINEL_WAKE}_timestamp_seconds $(date +%s)"
log "wake=${SENTINEL_WAKE} (homelab#650 edge accounting)"
push_metrics
