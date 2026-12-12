#!/usr/bin/env bash
# devbox-update.sh — bump ONE repo's devbox.lock (`devbox update`) and open an auto-merging PR.
#
# Part of the weekly `.github/workflows/devbox-update.yaml` job (FU-022). The point is ALIGNMENT: all
# repos keep `@latest` devbox pins, and one weekly pass re-resolves them together so the shared tools
# (gitleaks/kubectl/uv/gh/jq/python) land on the SAME version everywhere — which is what makes the
# in-cluster nix cache (ADR-083) and the `agent-base` baked toolchain hit instead of re-fetch. Pinning
# per-repo (the original FU-022 idea) drifts between updates; a synchronized bump doesn't.
#
# MAJOR bumps (any tool's leading version integer changed) are labelled `major` — the migration-lens
# marker — and, since 2026-10-07 (operator ruling, docs/dependency-upgrades.md §2 Review), ARMED the
# ADR-141 way: `major` kept, no `automerge` label, so the review reflex dispatches the reviewer with
# the migration lens and its APPROVED completes the merge. CI on the PR proves the toolchain BEFORE
# the merge (the lock self-deploys to CI); the post-merge half is the lock revert chain
# (`workflow-pin-revert`, agents/coordinator/deploy-revert-argo.yaml: a master workflow failing within
# the window after a lock-only merge reverts it, and pin-only-lint check (i) refuses the re-resolve for
# 30 days). The ONE human-lane member is the HUMAN_PACKAGES set (default: opentofu — it stamps the
# tofu state on the management box's first apply, so a lock revert cannot read it back: a one-way
# door no chain can undo): a major of such a package leaves the PR UN-ARMED, coordinator-owned,
# `major/awaiting-human` on the lens's APPROVED (agents/major-handoff.sh), a human merges. The lane is
# written on the body as a line-anchored `lock-lane:` line (mechanical | arm | human — <why>).
# Non-major bumps keep the `automerge` mechanical path.
#
# THE CACHE HOLD (homelab#3233): `devbox update` can resolve a package to a build the binary cache does
# not carry, and devbox then compiles it on every install. Right after the update, every package whose
# new store path no substituter has is put back to its previous lock entry (`cache_hold` →
# scripts/lock-cache-check.sh --hold) and named in its own body section; the rest of the update lands.
# The same script is ci's first step, so a lock from any other source reds with the package named.
#
# A SECOND body section (gap register G17, ADR-141 as amended 2026-10-06) names what the major gate is
# blind to: same-major DOWNGRADES (numeric-tuple compare — openssl 3.6.0 → 3.5.8 when nixpkgs re-pointed
# the default alias to the 3.5 LTS, #2260) and compatibility-LINE moves of the LINE_PACKAGES set
# (`major.minor` moved without a major — python3 3.12 → 3.14, opentofu 1.12 → 1.13 on the same PR).
# It does NOT change the lane: the ruling is "rely on the lens" — the PR stays armed, and the migration
# lens's lock-bump read (agents/lenses/migration.md §Lock bumps) addresses every named item. A class
# un-arms only once the lens finds a downgrade/line move that mattered (graduation, ADR-141's rule).
# `DEVBOX_UPDATE_LIB=1 . scripts/devbox-update.sh` loads only the functions (the self-test's seam —
# scripts/devbox-update-test.sh runs it over #2260's recorded lock diff).
#
# THE VERSION-SET STAMP (homelab#2014 shape (a), operator ruling 2026-10-10). In the homelab leg only
# (the clone carries `version-sets/devbox.json`), the same pass also re-resolves the VERSION SETS —
# claude-code, kind, and kubectl BOUNDED to the fleet's Kubernetes minor (`kubernetes_version` in
# tofu/variables.tf, the one home machines/machines.yaml reads it from) — into ONE file,
# `version-sets/devbox.lock`. Every first-party image that bundles those tools reads it at build time
# (a sparse fetch of homelab master) and pins its installs to it, so the worker, the coordinator +
# reviewer and the seat agree by construction; the drift belt (argocd/resources/version-sets/) checks
# that they do. The stamp rides THIS repo's PR (one PR per repo, same lane rules: its moves join the
# major/downgrade/line lists) and resolves with `--no-install` — nothing in this job runs those tools.
# `fleet_minor` + `bound_kubectl` below are the self-test's seams.
#
# THE BOX FLAKE (class 13, operator ruling 2026-10-10, FU-305). In the homelab leg only (the clone
# carries `mgmt/nixos/flake.lock`), the same pass runs `nix flake update` in `mgmt/nixos` — the
# management box's system closure AND its gate loops' own tools (`boxTools`) — into the SAME weekly
# PR, so nixpkgs moves with the toolchain instead of never (it sat on the install-day rev for a month).
# Its moves (`flake_moves`: per input, rev + lastModified date) get their own body section; an input
# whose `lastModified` went BACKWARDS (a branch re-pointed, the openssl-alias shape) joins the G17
# downgrade list. The lane does not change: the proof is the box's own post-activation gate
# (`mgmt-pull` → `nixos-rebuild test` → `mgmt-confirm`, which boots back on a failure) + `mgmt-tools-test`
# in ci, and the PR's flake.lock diff must pass pin-only-lint check (j) (this App as author, only `locked`
# revs move, each reachable from its declared branch upstream).
# `flake_moves` is the self-test's seam.
#
# THE KNOWN ISSUES (operator ruling 2026-12-12: a recorded known issue instead of a hand pin — a pin
# never moves on its own). `<DEVBOX_DIR>/known-issues.json` beside the lock lists upstream bugs that
# touch a package (`{"issues": [{package, upstream: "owner/repo#n", since, symptom, workaround}]}`).
# After the cache hold, each entry's upstream issue is read (`gh api …/issues/<n>`, state only) and
# decided (`known_issue_decide`): closed AND this pass moved the package's version → the entry leaves
# the file in THIS PR; closed but unchanged → kept until a version move; open → kept (a moved version
# "may still be affected"); a failed read → kept, never removed. The decisions are a body section the
# migration lens reads (agents/lenses/migration.md §Lock bumps): a listed open issue is KNOWN, not a
# reason to pin. Absent file → the step does nothing; any error warns and leaves the file untouched.
# `known_issue_state` (stub `gh`) and `known_issues_step` are the self-test's seams.
#
# Env: GH_TOKEN (contents + pull_requests write on $REPO — a homelab-renovate App token),
#      REPO (owner/name), DEVBOX_DIR (subdir holding devbox.json; default ".", agent-runtime = "agent-base").
# Needs: devbox (on PATH — the workflow sets up single-user Nix), git, gh (the workflow adds it via
#        `devbox global add gh jq` — jq runs the lock diff and the island lock sync).
set -euo pipefail

# Packages whose `major.minor` is a compatibility LINE (a runtime, an API client, a state-format
# owner): a line move is reported even when the leading integer stays. kubectl's minor is the
# cluster-skew window; opentofu's stamps the state version (a lock revert cannot read it back);
# python3's is the interpreter the scripts run under; openssl's is the LTS alias nixpkgs points at.
LINE_PACKAGES="${LINE_PACKAGES:-python3 opentofu kubectl openssl}"
# Packages whose MAJOR keeps the PR on the human lane (un-armed): the state-format owner. opentofu's
# first apply after a bump stamps the state with the new version and an older binary refuses to read
# it, so the lock revert chain's `git revert` would leave the management box unable to plan — the
# one move in the lock a chain cannot undo. Line/patch moves of the same package stay armed (the G17
# ruling: the lens reads them; the box moves forward on every lock either way).
HUMAN_PACKAGES="${HUMAN_PACKAGES:-opentofu}"

# lock_moves <old-lock-json> <new-lock-json> → one JSON object: {majors, downgrades, lines}, each a
# list of "pkg: old → new" strings over the packages present in BOTH locks (added/removed ignored).
#   majors     the leading integer changed, or the version is unparseable and changed (the LANE gate,
#              unchanged since FU-022: compare the leading integer, NOT the pin name — `awscli2` is a
#              package name, its version is 2.x; only a real 2→3 counts). Keyed by the package BASE
#              NAME (the `@pin` stripped) so a pin change like `kubernetes-helm@3` → `@latest` is still
#              a 3.x → 4.x bump, not an add+remove.
#   downgrades new < old by numeric-tuple compare (split on `.`, leading digits per component; a
#              component without digits makes the pair unparseable → never flagged, never silent
#              either: it is in `majors` if it changed)
#   lines      LINE_PACKAGES whose major.minor moved UP while the major did not (a major is already in
#              `majors`, a downward line move already in `downgrades` — one row per fact)
lock_moves() {
  jq -n --argjson old "$1" --argjson new "$2" --arg line_pkgs "$LINE_PACKAGES" '
    def base: sub("@[^@]*$"; "");                            # "kubernetes-helm@3" -> "kubernetes-helm"
    def major(v): (v // "") | if test("^[0-9]+") then capture("^(?<n>[0-9]+)").n else null end;
    # numeric tuple: every dot-component must START with digits ("3.14.7" → [3,14,7]; "1.2.3-rc1" → [1,2,3]);
    # otherwise null = unparseable (never compared)
    def tuple(v): (v // "") | split(".") | if all(test("^[0-9]+")) and length > 0
                                             then map(capture("^(?<n>[0-9]+)").n | tonumber) else null end;
    def vermap($p): ($p // {}) | to_entries | map({key: (.key|base), value: .value.version}) | from_entries;
    ($line_pkgs | split(" ") | map(select(length > 0))) as $lines
    | vermap($old.packages) as $op
    | [ vermap($new.packages) | to_entries[] | .key as $k | .value as $nv | ($op[$k]) as $ov
        | select($ov != null and $nv != null)                 # ignore added/removed packages
        | select($ov != $nv)
        | { k: $k, ov: $ov, nv: $nv, om: major($ov), nm: major($nv), ot: tuple($ov), nt: tuple($nv) } ] as $moves
    | { majors:     [ $moves[] | select(.om != .nm or (.om == null)) | "\(.k): \(.ov) → \(.nv)" ],
        downgrades: [ $moves[] | select(.ot != null and .nt != null and .nt < .ot) | "\(.k): \(.ov) → \(.nv)" ],
        lines:      [ $moves[] | select(.om == .nm and .om != null and (.k | IN($lines[])))
                               | select(.ot != null and .nt != null and (.ot[0:2] != .nt[0:2]) and .nt > .ot) | "\(.k): \(.ov) → \(.nv)" ] }
  '
}
# lock_lane <moves-json> → "arm", or "human <pkg: old → new>[; …]" when a HUMAN_PACKAGES member is among
# the majors. Only the majors list decides (a line move of opentofu is informational, G17); a
# non-major PR never asks (it is the mechanical lane).
lock_lane() {
  jq -r --arg hp "$HUMAN_PACKAGES" '
    ($hp | split(" ") | map(select(length > 0))) as $h
    | [ .majors[] | select((split(":")[0]) | IN($h[])) ]
    | if length == 0 then "arm" else "human " + join("; ") end' <<<"$1"
}
# lock_moves_section <downgrades> <lines> → the second body section (markdown), "none" lines when empty.
lock_moves_section() {
  local d="$1" l="$2"
  printf '### Downgrades and compatibility-line moves — read by the lens, PR stays armed (G17, ADR-141 amended 2026-10-06)\n\n'
  printf 'The major gate above reads only the leading integer; these are the moves it is blind to. The migration lens reads the WHOLE lock diff and addresses each line here explicitly (`agents/lenses/migration.md` §Lock bumps). The lane does not change — a class un-arms only once a listed move turns out to have mattered.\n\n'
  printf '**Downgrades** (new version numerically lower than the old):\n'
  if [ -n "$d" ]; then printf '%s\n' "$d" | sed 's/^/- /'; else printf -- '- none\n'; fi
  printf '\n**Compatibility-line moves** (`major.minor` moved, major unchanged; set: %s):\n' "$LINE_PACKAGES"
  if [ -n "$l" ]; then printf '%s\n' "$l" | sed 's/^/- /'; else printf -- '- none\n'; fi
}
# fleet_minor <variables.tf> → "1.36" from `variable "kubernetes_version" { … default = "v1.36.1" }`;
# empty when absent/unparseable (the caller fails loud — never stamp an unbounded kubectl).
fleet_minor() {
  awk '/^variable "kubernetes_version"/ { f = 1 } f && /default/ { print; exit }' "$1" \
    | sed -nE 's/.*"v?([0-9]+)\.([0-9]+)(\.[0-9]+)?".*/\1.\2/p'
}
# bound_kubectl <devbox.json> <major.minor> → rewrites the kubectl spec to `<major.minor>` in place
# (object-form packages, homelab style); prints "moved <old> → <new>" when it changed, nothing otherwise.
bound_kubectl() {
  local cur tmp
  cur="$(jq -r '.packages.kubectl.version // empty' "$1")"
  [ "$cur" = "$2" ] && return 0
  tmp="$(mktemp)"
  jq --arg v "$2" '.packages.kubectl = {version: $v}' "$1" > "$tmp" && mv "$tmp" "$1"
  echo "moved ${cur:-<none>} → $2"
}
# flake_moves <old-flake-lock-json> <new-flake-lock-json> → one JSON object {moves, downgrades}, each a
# list of "<input>: <rev7> (<YYYY-MM-DD>) → <rev7> (<YYYY-MM-DD>)" over the inputs present in BOTH locks
# whose locked rev changed; a downgrade is a move whose `lastModified` decreased (dates in UTC).
flake_moves() {
  jq -n --argjson old "$1" --argjson new "$2" '
    def d: if . == null then "?" else (todate | .[0:10]) end;
    def short: (. // "?") | .[0:7];
    [ ($new.nodes // {}) | to_entries[] | select(.key != "root") | .key as $k | .value.locked as $n
      | (($old.nodes // {})[$k].locked) as $o
      | select($o != null and $n != null and $o.rev != $n.rev)
      | { line: "\($k): \($o.rev | short) (\($o.lastModified | d)) → \($n.rev | short) (\($n.lastModified | d))",
          down: (($n.lastModified // 0) < ($o.lastModified // 0)) } ] as $m
    | { moves: [ $m[].line ], downgrades: [ $m[] | select(.down) | .line ] }'
}
# merge_moves <moves-json>… → one {majors, downgrades, lines} (the stamp lock's moves join the repo lock's)
merge_moves() {
  jq -s '{majors: (map(.majors) | add), downgrades: (map(.downgrades) | add), lines: (map(.lines) | add)}' <<<"$(printf '%s\n' "$@")"
}
# regen_generated → the tool-GENERATED files it re-rendered, one path per line (run from the repo root,
# after the lock moved). A committed file rendered from a pinned tool's own output moves with the lock
# that moves the tool — the Renovate `postUpgradeTasks` shape (G12). Otherwise the tool's bump reds its
# own weekly PR until someone regenerates, and a red ARMED mechanical PR has no actor (G12b — #2919 sat
# red two days on the gh 2.102.0 → 2.103.2 version line alone). The gh `--json` allowlist renders from
# the NEW lock's gh through its nixpkgs flake ref (no devbox install); a field gh DROPPED then reds the
# replay fixture that asks for it, which is the check's real point. Its CODEOWNERS ownership is replaced
# by that same check: `gh-json-fields-allowlist-current` holds the file byte-exact to the head lock's gh.
# A render failure only WARNS and lists nothing: the PR still opens and its CI names the stale file.
# Self-test seam (scripts/devbox-update-test.sh stubs `nix`).
regen_generated() {
  local ref
  [ -f agents/replay/gh-json-fields.sh ] || return 0
  ref="$(jq -r '[.packages | to_entries[] | select(.key | startswith("gh@")) | .value.resolved][0] // empty' devbox.lock 2>/dev/null)"
  if [ -n "$ref" ] && NIX_CONFIG="experimental-features = nix-command flakes
access-tokens = github.com=${GH_TOKEN:-}" nix shell "$ref" -c bash agents/replay/gh-json-fields.sh --write >&2; then
    echo "agents/replay/stubs/gh-json-fields.tsv"
  else
    echo "::warning::[${REPO:-?}] could not regenerate the gh --json allowlist from ${ref:-<no gh in devbox.lock>}" >&2
  fi
  return 0
}

# cache_hold <old-lock-file> <lock-file> → scripts/lock-cache-check.sh --hold: a package whose NEW store
# path no substituter carries goes back to its previous lock entry, so the update never merges a
# from-source build into every consumer's install (homelab#3233). Prints the `held …`/`unheld …` lines.
# A cache that cannot be read fails the run (rc 2) — an unjudged lock is never proposed.
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cache_hold() { bash "$SELF_DIR/lock-cache-check.sh" --hold "$1" "$2"; }
# cache_hold_section <held/unheld lines> → the body section (markdown); empty input → nothing.
cache_hold_section() {
  [ -n "$1" ] || return 0
  printf '### Held at the previous lock entry — the new build is not in the binary cache\n\n'
  printf 'devbox installs a locked store path by download and BUILDS it from source when no substituter has it; these packages keep their previous entry and retry next week (`scripts/lock-cache-check.sh`).\n\n'
  awk '{ printf "- %s`%s` %s — `%s`\n", ($1 == "unheld" ? "**NOT held (no previous entry to fall back to — ci names it)** " : ""), $2, $3, $4 }' <<<"$1"
}

# sync_island_lock <root-lock> <island-lock> → rewrites <island-lock> in place: every package key it shares with <root-lock> takes the root's entry, whole; keys the root lacks stay as they are (homelab#4012 — the `lock vs root` check of islands/intake/tests/island-intake-test.sh).
sync_island_lock() {
  local tmp; tmp="$(mktemp)"
  jq --slurpfile r "$1" '.packages |= with_entries(if $r[0].packages[.key] != null then .value = $r[0].packages[.key] else . end)' "$2" > "$tmp" && mv "$tmp" "$2"
}
# THE KNOWN ISSUES (header): the per-entry decision, the upstream read,
# and the step that rewrites `<DEVBOX_DIR>/known-issues.json` and renders its body section.
# known_issue_decide <entry-json> <old-lock-json> <new-lock-json> <upstream-state> → one line
# "<decision><TAB><plain words>". Pure (jq only). <upstream-state> is `open`, `closed`, or anything
# else = the read failed. The package's versions are those of every lock key `<package>@<anything>`.
#   kept         the package is not in the NEW lock — nothing to judge (checked first)
#   unread       the upstream read failed — the entry stays (an error is never read as "closed")
#   removed      closed AND the package's version moved between the old and the new lock
#   kept-closed  closed, version unchanged — removed by the first pass that moves the version
#   kept-open    still open (when the version moved: the new version may still be affected)
known_issue_decide() {
  jq -rn --argjson e "$1" --argjson old "$2" --argjson new "$3" --arg st "$4" '
    def vers($l): [ ($l.packages // {}) | to_entries[] | select((.key | sub("@[^@]*$"; "")) == $e.package)
                    | .value.version // "?" ] | unique | join(", ");
    vers($old) as $ov | vers($new) as $nv
    | ($ov != $nv) as $moved
    | (if $moved then "\(if $ov == "" then "none" else $ov end) → \($nv)" else $nv end) as $v
    | if $nv == "" then "kept\tpackage not in the lock — kept"
      elif ($st | IN("open", "closed") | not) then "unread\tupstream state could not be read — kept (a failed read never removes an entry)"
      elif $st == "closed" and $moved then "removed\tupstream closed and the version moved (\($v)) — entry removed in this PR"
      elif $st == "closed" then "kept-closed\tupstream closed, version unchanged (\($v)) — kept; removed on the next version move"
      elif $moved then "kept-open\tupstream still open, version moved (\($v)) — kept: the new version may still be affected"
      else "kept-open\tupstream still open (\($v)) — kept" end'
}
# known_issue_state <owner/repo#n> → `open` | `closed`, or nothing when the read failed or the reference
# is malformed. `gh` with the job's GH_TOKEN — the self-test's seam (it stubs `gh` on PATH).
known_issue_state() {
  local ref="$1" st
  [[ "$ref" =~ ^([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)#([0-9]+)$ ]] || return 0
  st="$(GH_TOKEN="${GH_TOKEN:-}" gh api "repos/${BASH_REMATCH[1]}/${BASH_REMATCH[2]}/issues/${BASH_REMATCH[3]}" --jq .state 2>/dev/null)" || return 0
  case "$st" in open|closed) echo "$st" ;; esac
  return 0
}
# known_issues_step <known-issues-file> <old-lock-file> <new-lock-file> [<display-path>] → the body
# section on stdout (nothing for an absent file or an empty list); rewrites the file without the
# `removed` entries (`jq --indent 2`; all removed → `"issues": []`, the file stays). Fail-safe: any
# error prints a ::warning:: on stderr, leaves the file untouched and returns 0 — never fails the run.
known_issues_step() {
  local f="$1" shown="${4:-$1}" old new n i entry pkg up st line dec words tmp keep="[]" body=""
  [ -f "$f" ] || return 0
  _ki_fail() { echo "::warning::[${REPO:-?}] known issues ($shown): $1 — file left untouched" >&2; }
  n="$(jq -e '.issues | if type == "array" then length else error("issues is not a list") end' "$f" 2>/dev/null)" \
    || { _ki_fail "not a {\"issues\": [...]} document"; return 0; }
  [ "$n" -gt 0 ] || return 0
  old="$(jq -c . "$2" 2>/dev/null)" || old='{}'
  new="$(jq -c . "$3" 2>/dev/null)" || { _ki_fail "cannot read the lock $3"; return 0; }
  for ((i = 0; i < n; i++)); do
    entry="$(jq -c ".issues[$i]" "$f")" || { _ki_fail "cannot read entry $i"; return 0; }
    pkg="$(jq -r '.package // empty' <<<"$entry")"; up="$(jq -r '.upstream // empty' <<<"$entry")"
    [ -n "$pkg" ] || { _ki_fail "entry $i has no package"; return 0; }
    st="$(known_issue_state "$up")"
    line="$(known_issue_decide "$entry" "$old" "$new" "$st")" || { _ki_fail "cannot decide $pkg"; return 0; }
    dec="${line%%$'\t'*}"; words="${line#*$'\t'}"
    [ "$dec" = removed ] || keep="$(jq -c --argjson e "$entry" '. + [$e]' <<<"$keep")" || { _ki_fail "cannot keep $pkg"; return 0; }
    if [[ "$up" =~ ^([^/#]+/[^/#]+)#([0-9]+)$ ]]; then
      up="[$up](https://github.com/${BASH_REMATCH[1]}/issues/${BASH_REMATCH[2]})"
    else up="\`${up:-no upstream}\`"; fi
    body+="- \`$pkg\` — $up — $words"$'\n'
  done
  if [ "$(jq length <<<"$keep")" != "$n" ]; then
    tmp="$(mktemp)"
    jq --indent 2 --argjson k "$keep" '.issues = $k' "$f" > "$tmp" 2>/dev/null && jq -e . "$tmp" >/dev/null 2>&1 \
      && mv "$tmp" "$f" || { rm -f "$tmp"; _ki_fail "cannot rewrite"; return 0; }
  fi
  printf '### Known issues (`%s`)\n\n' "$shown"
  printf 'Recorded upstream bugs (`scripts/devbox-update.sh` §KNOWN ISSUES): an entry leaves the file in the weekly PR that moves its package once the upstream issue is closed; an open issue listed here is known, not a reason to pin.\n\n'
  printf '%s' "$body"
  return 0
}
[ "${DEVBOX_UPDATE_LIB:-0}" = 1 ] && return 0

REPO="${REPO:?set REPO=owner/name}"
DIR="${DEVBOX_DIR:-.}"
: "${GH_TOKEN:?set GH_TOKEN}"
BRANCH="devbox-update"

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
git clone -c "http.extraHeader=Authorization: Basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 | tr -d '\n')" --quiet --depth 1 "https://github.com/${REPO}.git" "$WORK/r"
cd "$WORK/r"

echo "[$REPO] devbox update ($DIR)…"
( cd "$DIR" && devbox update )

# The cache hold (cache_hold above) — before anything reads the lock diff, so the move lists, the lane
# and the body describe the lock that is actually proposed.
git show "HEAD:$( [ "$DIR" = "." ] && echo devbox.lock || echo "$DIR/devbox.lock" )" > "$WORK/old.lock" 2>/dev/null || echo '{}' > "$WORK/old.lock"
HELD="$(cache_hold "$WORK/old.lock" "$DIR/devbox.lock")" || { echo "::error::[$REPO] could not read the binary cache — refusing to propose an unjudged lock"; exit 1; }
[ -z "$HELD" ] || { echo "::warning::[$REPO] not in the binary cache — kept at the previous lock entry:"; printf '%s\n' "$HELD" | sed 's/^/  /'; }

# The version-set stamp (header): homelab leg only — the clone carries version-sets/devbox.json.
VS_DIR=""
if [ "$DIR" = "." ] && [ -f version-sets/devbox.json ]; then
  VS_DIR="version-sets"
  MINOR="$(fleet_minor tofu/variables.tf)"
  [ -n "$MINOR" ] || { echo "::error::[$REPO] no kubernetes_version default in tofu/variables.tf — refusing to stamp an unbounded kubectl"; exit 1; }
  BOUND="$(bound_kubectl "$VS_DIR/devbox.json" "$MINOR")"
  [ -z "$BOUND" ] || echo "[$REPO] version-set kubectl bound to the fleet minor: $BOUND"
  echo "[$REPO] devbox update --no-install ($VS_DIR — the version-set stamp, kubectl@$MINOR)…"
  ( cd "$VS_DIR" && devbox update --no-install )
fi

# The box flake (header): homelab leg only — the clone carries mgmt/nixos/flake.lock. The App token
# rides `access-tokens` so the GitHub input lookups are authenticated (the anonymous per-IP throttle
# — memory git-preemptive-auth); scoped to this one nix call, never exported to the rest of the run.
FLAKE_DIR=""
if [ "$DIR" = "." ] && [ -f mgmt/nixos/flake.lock ]; then
  FLAKE_DIR="mgmt/nixos"
  echo "[$REPO] nix flake update ($FLAKE_DIR — the management box closure, class 13)…"
  NIX_CONFIG="experimental-features = nix-command flakes
access-tokens = github.com=$GH_TOKEN" nix flake update --flake "./$FLAKE_DIR"
fi

# The island lock sync (homelab#4012): homelab leg only — islands/intake/devbox.lock carries the
# root lock's entry wherever the root has the package (island-intake-test `lock vs root`), so it
# rides THIS PR instead of turning ci red until someone copies it by hand. Its moves are the root's
# (same entries), so they are not added to the move lists a second time.
ISLAND_LOCK=""
if [ "$DIR" = "." ] && [ -f islands/intake/devbox.lock ]; then
  ISLAND_LOCK="islands/intake/devbox.lock"
  sync_island_lock devbox.lock "$ISLAND_LOCK"
fi

# Tool-GENERATED files (the homelab leg — `regen_generated` above).
GEN_FILES=""
[ "$DIR" != "." ] || GEN_FILES="$(regen_generated)"

# porcelain, not `git diff`: the stamp's lock may be NEW (untracked) on its first run
if [ -z "$(git status --porcelain -- "$DIR/devbox.lock" ${VS_DIR:+"$VS_DIR"} ${FLAKE_DIR:+"$FLAKE_DIR/flake.lock"} ${ISLAND_LOCK:+"$ISLAND_LOCK"} $GEN_FILES)" ]; then
  echo "[$REPO] devbox.lock already current — nothing to do"; exit 0
fi

# The known issues (header): after the cache hold, so the decisions read the lock actually proposed.
KI_FILE=""; KI_SECTION=""
if [ -f "$DIR/known-issues.json" ]; then
  KI_FILE="known-issues.json"; [ "$DIR" = "." ] || KI_FILE="$DIR/known-issues.json"
  KI_SECTION="$(known_issues_step "$KI_FILE" "$WORK/old.lock" "$DIR/devbox.lock" "$KI_FILE")" \
    || { echo "::warning::[$REPO] known issues step failed — $KI_FILE left as it was"; KI_SECTION=""; git checkout -q -- "$KI_FILE" 2>/dev/null || true; }
fi

# The three move lists over the lock diff (lock_moves above): MAJORS decides the lane; the other two
# are the second body section the lens reads.
LOCK="devbox.lock"; [ "$DIR" = "." ] || LOCK="$DIR/devbox.lock"
OLD_LOCK="$(git show "HEAD:$LOCK" 2>/dev/null || echo '{}')"
NEW_LOCK="$(cat "$LOCK")"
MOVES="$(lock_moves "$OLD_LOCK" "$NEW_LOCK")"
if [ -n "$VS_DIR" ]; then
  MOVES="$(merge_moves "$MOVES" "$(lock_moves "$(git show "HEAD:$VS_DIR/devbox.lock" 2>/dev/null || echo '{}')" "$(cat "$VS_DIR/devbox.lock")")")"
fi
MAJORS="$(jq -r '.majors[]' <<<"$MOVES")"
DOWNGRADES="$(jq -r '.downgrades[]' <<<"$MOVES")"
FLAKE_SECTION=""
if [ -n "$FLAKE_DIR" ]; then
  FMOVES="$(flake_moves "$(git show "HEAD:$FLAKE_DIR/flake.lock" 2>/dev/null || echo '{}')" "$(cat "$FLAKE_DIR/flake.lock")")"
  FD="$(jq -r '.downgrades[]' <<<"$FMOVES")"
  # a flake input that went backwards is a G17 downgrade like any other (the lens reads it there)
  [ -z "$FD" ] || DOWNGRADES="$(printf '%s\n%s' "$DOWNGRADES" "$(sed "s|^|$FLAKE_DIR/flake.lock |" <<<"$FD")" | grep . || true)"
  FM="$(jq -r '.moves[]' <<<"$FMOVES")"
  FLAKE_SECTION="$(printf '### Management box closure — `%s/flake.lock` (class 13)\n\n' "$FLAKE_DIR"
    if [ -n "$FM" ]; then printf '%s\n' "$FM" | sed 's/^/- /'; else printf -- '- unchanged\n'; fi
    printf '\nThe box re-activates on merge (`mgmt-pull` → `nixos-rebuild test` → the `mgmt-confirm` gate, which boots the previous generation back on a failure); `mgmt-tools-test` in ci holds the loops to the closure'"'"'s tools; pin-only-lint check (j) holds the diff to on-branch `locked` revs from this App. A revert is `git revert` of this file (docs/management-box.md §Rollback).\n')"
fi
LINES="$(jq -r '.lines[]' <<<"$MOVES")"

git config user.name "homelab-renovate[bot]"
git config user.email "homelab-renovate[bot]@users.noreply.github.com"
git checkout -q -B "$BRANCH"
git add "$DIR/devbox.lock" ${VS_DIR:+"$VS_DIR/devbox.lock" "$VS_DIR/devbox.json"} ${FLAKE_DIR:+"$FLAKE_DIR/flake.lock"} ${ISLAND_LOCK:+"$ISLAND_LOCK"} ${KI_FILE:+"$KI_FILE"} $GEN_FILES
git commit -q -m "chore: devbox update — align the toolchain lock (FU-022)" \
  -m "Weekly synchronized devbox.lock bump so shared tools resolve to the same version across repos (nix cache + agent-base bake hits)."
git push -q --force origin "$BRANCH"

export GH_TOKEN # gh authenticates from this

# Ensure the labels exist (idempotent) so --label can't fail on a repo Renovate hasn't touched yet.
gh label create automerge    --repo "$REPO" --color ededed --force >/dev/null 2>&1 || true
gh label create dependencies --repo "$REPO" --color ededed --force >/dev/null 2>&1 || true
gh label create major        --repo "$REPO" --color b60205 --force >/dev/null 2>&1 || true

BASE_BODY="Weekly synchronized \`devbox update\` (FU-022): keeps \`@latest\` pins but re-resolves the lock so shared tools stay on ONE version across repos → nix cache + agent-base bake hits."
# The second section rides BOTH bodies — it informs the lens, never the lane (G17).
G17_SECTION="$(lock_moves_section "$DOWNGRADES" "$LINES")"
[ -z "$FLAKE_SECTION" ] || G17_SECTION="$(printf '%s\n\n%s' "$G17_SECTION" "$FLAKE_SECTION")"
HELD_SECTION="$(cache_hold_section "$HELD")"
[ -z "$HELD_SECTION" ] || G17_SECTION="$(printf '%s\n\n%s' "$G17_SECTION" "$HELD_SECTION")"
[ -z "$KI_SECTION" ] || G17_SECTION="$(printf '%s\n\n%s' "$G17_SECTION" "$KI_SECTION")"
LANE="$(lock_lane "$MOVES")"   # arm | human <pkg: old → new …>
if [ -n "$MAJORS" ] && [ "$LANE" != arm ]; then
  TITLE="chore: devbox update — MAJOR bump, human review (align toolchain lock)"
  LABELS="major,dependencies"
  BODY="$(printf '%s\n\n⚠️ **MAJOR version bump(s) — human-gated, auto-merge NOT armed:**\n\n%s\n\nA HUMAN_PACKAGES member crossed a major (%s): the state-format owner is a one-way door the lock revert chain cannot undo, so this PR stays UN-ARMED, coordinator-owned — the reviewer investigates the migration under the four headings, `agents/major-handoff.sh` parks it `major/awaiting-human` on the APPROVED, and a human merges (docs/dependency-upgrades.md §2 Review).\n\nlock-lane: human — %s\n\n%s' \
    "$BASE_BODY" "$(printf '%s\n' "$MAJORS" | sed 's/^/- /')" "${LANE#human }" "${LANE#human }" "$G17_SECTION")"
elif [ -n "$MAJORS" ]; then
  TITLE="chore: devbox update — MAJOR bump (align toolchain lock)"
  LABELS="major,dependencies"
  BODY="$(printf '%s\n\n⚠️ **MAJOR version bump(s) — the migration lens is the merge gate (ARMED, ADR-141 way):**\n\n%s\n\nAuto-merge is armed and the `major` label kept: the review reflex dispatches the reviewer with the migration lens (upstream notes, known issues, platform compatibility, evidence) and its APPROVED completes the merge; CHANGES_REQUESTED sends a worker to adapt this branch. CI on this head proves the toolchain before the merge; a master workflow failing after a lock-only merge is reverted by the lock revert chain (`workflow-pin-revert`), and pin-only-lint check (i) refuses the re-resolve for 30 days (docs/dependency-upgrades.md §2 Review, operator ruling 2026-10-07).\n\nlock-lane: arm\n\n%s' \
    "$BASE_BODY" "$(printf '%s\n' "$MAJORS" | sed 's/^/- /')" "$G17_SECTION")"
else
  TITLE="chore: devbox update (align toolchain lock)"
  LABELS="automerge,dependencies"
  BODY="$(printf '%s CI-gated; auto-merges via the automerge label.\n\nlock-lane: mechanical\n\n%s' "$BASE_BODY" "$G17_SECTION")"
fi

PR="$(gh pr list --repo "$REPO" --head "$BRANCH" --state open --json number --jq '.[0].number // empty')"
if [ -z "$PR" ]; then
  PR="$(gh pr create --repo "$REPO" --base master --head "$BRANCH" \
    --label "$LABELS" --title "$TITLE" --body "$BODY" | grep -oE '[0-9]+$')"
else
  gh pr edit "$PR" --repo "$REPO" --title "$TITLE" --body "$BODY" --add-label "$LABELS" >/dev/null
  # keep the gate labels consistent if a re-run flips major<->non-major
  if [ -n "$MAJORS" ]; then gh pr edit "$PR" --repo "$REPO" --remove-label automerge >/dev/null 2>&1 || true
  else                      gh pr edit "$PR" --repo "$REPO" --remove-label major     >/dev/null 2>&1 || true; fi
fi

if [ -n "$MAJORS" ] && [ "$LANE" != arm ]; then
  # The human lane: DON'T arm auto-merge — and DISARM if a re-run flipped an armed PR here (the
  # Monday run edits the open PR in place). FU-041's updater only touches auto-merge-armed PRs, so an
  # un-armed PR simply waits for a human — while CI + the reviewer/coordinator pipeline still run on it.
  gh pr merge "$PR" --repo "$REPO" --disable-auto >/dev/null 2>&1 || true
  echo "::warning::[$REPO] MAJOR bump of a HUMAN_PACKAGES member on #$PR — left for a human (auto-merge NOT armed): ${LANE#human }"
  printf '%s\n' "$MAJORS" | sed 's/^/  /'
  echo "[$REPO] devbox-update PR #${PR} (labelled major, human-gated: ${LANE#human })"
elif [ -n "$MAJORS" ]; then
  # The ARMED major (ADR-141 way): `major` kept, auto-merge armed — the reflex's reviewer runs the
  # migration lens and its APPROVED completes the merge. Same arm call as the mechanical lane below.
  gh pr merge "$PR" --repo "$REPO" --auto --squash \
    || echo "::warning::[$REPO] could not arm auto-merge on #$PR"
  echo "::notice::[$REPO] MAJOR bump on #$PR — ARMED, the migration lens is the merge gate:"
  printf '%s\n' "$MAJORS" | sed 's/^/  /'
  echo "[$REPO] devbox-update PR #${PR} (labelled major + armed)"
else
  # ARM auto-merge — REQUIRED for non-major bumps: the FU-041 updater only touches auto-merge-armed PRs
  # (require_auto_merge_enabled) and GitHub only completes an armed merge. `gh pr merge --auto` is the
  # clean way (no raw GraphQL). Harmless if already armed.
  gh pr merge "$PR" --repo "$REPO" --auto --squash \
    || echo "::warning::[$REPO] could not arm auto-merge on #$PR"
  echo "[$REPO] devbox-update PR #${PR} (labelled + armed)"
fi
