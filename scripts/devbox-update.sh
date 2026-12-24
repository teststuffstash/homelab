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
# `version-sets/devbox.lock`. claude-code is NOT a devbox package there (ADR-179): its entry is
# written by `stamp_claude_code` from Anthropic's own release pointer (`$CLAUDE_RELEASES_URL/latest`
# + that release's manifest — the version and the linux-x64 binary's sha256), under the same
# `claude-code@latest` key and `version` field, so every reader of the stamp is unchanged. nixpkgs
# only re-fetched that binary, behind a channel that can sit a week (2026-12-24: Opus/Sonnet 5.6
# needed 2.1.354, the channel held 2.1.347). A mid-week run of this job IS the bump lever; a
# release to hold back is one x.y.z line in `version-sets/claude-code.pin` (absent = latest). Every first-party image that bundles those tools reads it at build time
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
# touch a package (`{"issues": [{package, upstream: "owner/repo#n", since, symptom, workaround}]}`,
# `since` = the recorded affected version). Each run reads every entry's upstream issue (`gh api
# …/issues/<n>`: `state`, `state_reason`, `closed_at`) and decides it (`known_issue_decide`) against
# master's COMMITTED lock (HEAD as cloned), never the proposed one: removed only when ALL hold —
# closed as completed; the committed version is not `since`; the committed entry's `last_modified` is
# later than `closed_at`. Otherwise kept, the failing condition named: closed any other way
# (not_planned, duplicate — repoint that one by hand) means not fixed; open stays (a version this run
# moves "may still be affected"); a failed read, or a completed close without closed_at, is unread.
# This run's proposed move is informational ("judged again once that lands"). Because removal reads
# committed state it depends on no pending lock PR, runs before the "already current" exit, and is
# level-triggered (recomputed every run). The weekly LOCK PR stays lock-only (the lock revert chain
# and governance-lint's revert-lock arm admit lock-only merges); a removal rides a SEPARATE PR:
# branch `known-issues-prune`, force-reset to one commit on the default branch each run, touching
# only that file, on the mechanical lane (`automerge` + `dependencies`, armed — the automerge stamp's
# bump arm covers this App's PRs). The lock PR's body section lists every decision and links the
# prune PR (the migration lens reads it, agents/lenses/migration.md §Lock bumps: a listed open issue
# is KNOWN, not a reason to pin). Absent file → nothing; any error (including no readable committed
# lock) warns, leaves the file untouched and opens no prune PR; a prune PR that cannot be opened warns.
# `known_issue_state` + `known_issues_prune_pr` (stub `gh`), `known_issues_pass`, `known_issues_judge`
# and the two renderers are the self-test's seams.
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
# Anthropic's Claude Code release bucket (ADR-179): `/latest` is the newest version as plain text,
# `/<version>/manifest.json` carries each platform's binary name + sha256. The self-test's seam.
CLAUDE_RELEASES_URL="${CLAUDE_RELEASES_URL:-https://downloads.claude.ai/claude-code-releases}"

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
# claude_code_entry <version> <manifest-json> → the stamp's `claude-code@latest` lock entry (one JSON
# object: version, the linux-x64 binary URL as `resolved`, its sha256 under systems.x86_64-linux,
# the release's buildDate as last_modified). Fails (no output) unless the version is a plain
# x.y.z, the manifest is that version's, and it carries a 64-hex checksum + a plain file name.
claude_code_entry() {
  jq -nce --arg v "$1" --arg base "$CLAUDE_RELEASES_URL" --argjson m "$2" '
    ($m.platforms["linux-x64"] // {}) as $p
    | select(($v | test("^[0-9]+\\.[0-9]+\\.[0-9]+$")) and $m.version == $v
             and (($p.checksum // "") | test("^[0-9a-f]{64}$"))
             and (($p.binary // "") | test("^[A-Za-z0-9._-]+$")))
    | { last_modified: ($m.buildDate // ""), resolved: "\($base)/\($v)/linux-x64/\($p.binary)",
        source: "anthropic-releases", version: $v, systems: {"x86_64-linux": {sha256: $p.checksum}} }'
}
# claude_code_pin <pin-file> → the held-back version, or nothing when the file is absent or holds
# only comments/blank lines; rc 1 on anything that is not one plain x.y.z (a typo must not read as
# "no pin" and let `latest` through).
claude_code_pin() {
  local v
  [ -f "$1" ] || return 0
  v="$(grep -vE '^[[:space:]]*(#|$)' "$1" | tr -d '[:space:]' || true)"
  [ -n "$v" ] || return 0
  [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::[${REPO:-?}] claude-code: $1 holds '$v' — want one x.y.z line (or no file)" >&2; return 1; }
  printf '%s\n' "$v"
}
# stamp_claude_code <stamp-lock-file> <committed-stamp-lock-json> [<pin-file>] → writes the
# `claude-code@latest` entry into the stamp (keys kept sorted, devbox's own order): Anthropic's
# `latest` pointer, or the version <pin-file> holds back to (`version-sets/claude-code.pin` — the
# lever out of a bad release or a pin-only-lint (i) refusal, since claude-code is not in the
# stamp's devbox.json for a devbox pin to act on). Runs AFTER `devbox update`, which drops any lock
# entry its devbox.json does not list. A pointer or manifest that cannot be read, or fails
# claude_code_entry, KEEPS the committed entry with a warning on the scheduled run (the cache-hold
# shape: an upstream hiccup never drops a member or fails the weekly PR) — but FAILS a hand run
# (`workflow_dispatch`), whose whole point is the bump: it must not end green having changed
# nothing. With no committed entry to keep it returns 1 — a stamp without claude-code would un-pin
# three images.
stamp_claude_code() {
  local lock="$1" old v m entry="" tmp pin what="Anthropic's latest pointer"
  old="$(jq -c '.packages["claude-code@latest"] // empty' <<<"$2" 2>/dev/null || true)"
  pin="$(claude_code_pin "${3:-/nonexistent}")" || return 1
  if [ -n "$pin" ]; then
    v="$pin"; what="the pin $pin (${3})"
    echo "::warning::[${REPO:-?}] claude-code is HELD at $pin by $3 — remove the file to follow Anthropic's latest again" >&2
  else
    v="$(curl -fsS --retry 3 -m 30 "$CLAUDE_RELEASES_URL/latest" | tr -d '[:space:]')" || v=""
  fi
  if [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] \
     && m="$(curl -fsS --retry 3 -m 30 "$CLAUDE_RELEASES_URL/$v/manifest.json")"; then
    entry="$(claude_code_entry "$v" "$m" 2>/dev/null)" || entry=""
  fi
  if [ -z "$entry" ]; then
    [ -n "$old" ] || { echo "::error::[${REPO:-?}] claude-code: could not read $what from $CLAUDE_RELEASES_URL and the committed stamp has no entry to keep" >&2; return 1; }
    [ "${GITHUB_EVENT_NAME:-}" != workflow_dispatch ] || { echo "::error::[${REPO:-?}] claude-code: could not read $what from $CLAUDE_RELEASES_URL — a hand run that cannot bump fails instead of keeping the committed entry" >&2; return 1; }
    echo "::warning::[${REPO:-?}] claude-code: could not read $what from $CLAUDE_RELEASES_URL (pointer + manifest) — kept at the committed stamp entry" >&2
    entry="$old"
  fi
  tmp="$(mktemp)"
  jq --argjson e "$entry" '.packages["claude-code@latest"] = $e | .packages |= (to_entries | sort_by(.key) | from_entries)' "$lock" > "$tmp" \
    && mv "$tmp" "$lock"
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
# THE KNOWN ISSUES (header): the per-entry decision, the upstream read, the judging pass, the two
# renderings (the lock PR's section, the prune PR's body) and the prune PR itself.
# known_issue_decide <entry-json> <committed-lock-json> <proposed-lock-json> <upstream-state> → one line
# "<decision><TAB><plain words>". Pure (jq only). Removal reads COMMITTED state only (master's lock as
# cloned); the proposed lock (this run's `devbox update`, `{}` when none) is informational.
# <upstream-state> (known_issue_state's output): `open`, `closed@<closed_at>` (closed as completed),
# `closed:<reason>` (closed any other way, reason may be empty), anything else = the read failed.
# The package's versions are those of every lock key `<package>@<anything>`; its build time is the
# OLDEST `last_modified` among them (a key without one → unknown).
#   kept         the package is not in the committed lock — nothing to judge (checked first)
#   unread       the upstream read failed — the entry stays (an error is never read as "closed")
#   kept-unfixed closed as not_planned / duplicate / without a reason — the bug is not fixed upstream
#   removed      closed as completed AND the committed version is not the entry's `since` AND the
#                committed entry's `last_modified` is LATER than the issue's `closed_at`
#   kept-closed  closed as completed, but one of the two lock conditions fails (named in the words)
#   kept-open    still open (when this run moves the version: the new version may still be affected)
known_issue_decide() {
  jq -rn --argjson e "$1" --argjson old "$2" --argjson new "$3" --arg st "$4" '
    def keys_of($l): [ ($l.packages // {}) | to_entries[] | select((.key | sub("@[^@]*$"; "")) == $e.package) | .value ];
    def vers($l): [ keys_of($l)[] | .version // "?" ] | unique | join(", ");
    def ts: if type == "string" then (try (sub("\\.[0-9]+"; "") | fromdateiso8601) catch null) else null end;
    def day: if . == null then "?" else todate[0:10] end;
    vers($old) as $cv | vers($new) as $pv
    | (keys_of($old) | map(.last_modified | ts)) as $lms
    | (if ($lms | length > 0 and all(. != null)) then ($lms | min) else null end) as $lm
    | ($e.since // "") as $since
    | (if $pv != "" and $pv != $cv then "; this PR moves it \($cv) → \($pv) — the entry is judged again once that lands" else "" end) as $note
    | if $cv == "" then "kept\tpackage not in master'"'"'s lock — kept"
      elif ($st | test("^(open|closed@.+|closed:.*)$") | not) then "unread\tupstream state could not be read — kept (a failed read never removes an entry)"
      elif $st == "closed:duplicate" then "kept-unfixed\tupstream closed as duplicate — kept; repoint the entry to the canonical issue by hand"
      elif ($st | startswith("closed:")) then "kept-unfixed\tupstream closed as \(($st | ltrimstr("closed:")) as $r | if $r == "" then "(no reason recorded)" else $r end) — kept: only a close as completed removes an entry"
      elif ($st | startswith("closed@")) then
        ($st | ltrimstr("closed@") | ts) as $ca
        | if $ca == null then "unread\tupstream closed_at could not be read — kept (a failed read never removes an entry)"
          elif $cv == $since then "kept-closed\tupstream closed (completed) \($ca | day), but master still locks \($cv) — the recorded affected version — kept\($note)"
          elif $lm == null then "kept-closed\tupstream closed (completed) \($ca | day), but master'"'"'s \($e.package) entry carries no last_modified — cannot show its build postdates the close — kept\($note)"
          elif $lm <= $ca then "kept-closed\tupstream closed (completed) \($ca | day), but master'"'"'s \($e.package) build (\($cv), \($lm | day)) predates the close — kept\($note)"
          else "removed\tupstream closed (completed) \($ca | day); master locks \($cv) (not the affected \($since)), built \($lm | day), after the close — entry removed" end
      elif $pv != "" and $pv != $cv then "kept-open\tupstream still open (master locks \($cv)); this PR moves it \($cv) → \($pv) — kept: the new version may still be affected"
      else "kept-open\tupstream still open (master locks \($cv)) — kept" end'
}
# known_issue_state <owner/repo#n> → `open`, `closed@<closed_at>` (closed as completed), `closed:<reason>`
# (any other close, reason possibly empty), or nothing when the read failed, the reference is malformed,
# or a completed close carries no closed_at. `gh` with the job's GH_TOKEN — the self-test's seam.
known_issue_state() {
  local ref="$1" raw st reason at
  [[ "$ref" =~ ^([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)#([0-9]+)$ ]] || return 0
  raw="$(GH_TOKEN="${GH_TOKEN:-}" gh api "repos/${BASH_REMATCH[1]}/${BASH_REMATCH[2]}/issues/${BASH_REMATCH[3]}" \
        --jq '[.state, (.state_reason // ""), (.closed_at // "")] | @tsv' 2>/dev/null)" || return 0
  # split by hand: `read` with a TAB IFS collapses empty fields (tab is IFS whitespace)
  st="${raw%%$'\t'*}"; reason=""; at=""
  if [ "$st" != "$raw" ]; then raw="${raw#*$'\t'}"; reason="${raw%%$'\t'*}"; [ "$reason" = "$raw" ] || at="${raw#*$'\t'}"; fi
  case "$st" in
    open)   echo open ;;
    closed) if [ "$reason" = completed ]; then [ -n "$at" ] && echo "closed@$at"; else echo "closed:$reason"; fi ;;
  esac
  return 0
}
# known_issues_judge <known-issues-file> <committed-lock-file> <proposed-lock-file> <out-dir> [<display-path>]
# → writes <out-dir>/decisions.tsv (package, upstream, decision, words — one row per entry) and, when an
# entry is `removed`, <out-dir>/pruned.json (the file without those entries, `jq --indent 2`; all removed
# → `"issues": []`). Never touches the file itself. Absent file or empty list → writes nothing. An
# unreadable committed lock is an error (it would read every package as absent or moved); an unreadable
# or absent proposed lock is `{}` (informational only). Fail-safe: any error prints a ::warning:: on
# stderr, writes nothing, returns 0 — never fails the run.
_ki_fail() { echo "::warning::[${REPO:-?}] known issues (${KI_SHOWN:-?}): $1 — file left untouched, no prune PR" >&2; }
known_issues_judge() {
  local f="$1" out="$4" old new n i entry pkg up st line dec keep="[]" rows=""
  local KI_SHOWN="${5:-$1}"
  [ -f "$f" ] || return 0
  n="$(jq -e '.issues | if type == "array" then length else error("issues is not a list") end' "$f" 2>/dev/null)" \
    || { _ki_fail "not a {\"issues\": [...]} document"; return 0; }
  [ "$n" -gt 0 ] || return 0
  old="$(jq -ce 'if type == "object" and (.packages | type) == "object" then . else error("no packages") end' "$2" 2>/dev/null)" \
    || { _ki_fail "cannot read the committed lock $2"; return 0; }
  new="$(jq -c . "$3" 2>/dev/null)" && [ -n "$new" ] || new='{}'
  for ((i = 0; i < n; i++)); do
    entry="$(jq -c ".issues[$i]" "$f")" || { _ki_fail "cannot read entry $i"; return 0; }
    pkg="$(jq -r '.package // empty' <<<"$entry")"; up="$(jq -r '.upstream // empty' <<<"$entry")"
    [ -n "$pkg" ] || { _ki_fail "entry $i has no package"; return 0; }
    st="$(known_issue_state "$up")"
    line="$(known_issue_decide "$entry" "$old" "$new" "$st")" || { _ki_fail "cannot decide $pkg"; return 0; }
    dec="${line%%$'\t'*}"
    [ "$dec" = removed ] || keep="$(jq -c --argjson e "$entry" '. + [$e]' <<<"$keep")" || { _ki_fail "cannot keep $pkg"; return 0; }
    rows+="$pkg"$'\t'"${up:-}"$'\t'"$line"$'\n'
  done
  if [ "$(jq length <<<"$keep")" != "$n" ]; then
    jq --indent 2 --argjson k "$keep" '.issues = $k' "$f" > "$out/pruned.json" 2>/dev/null && jq -e . "$out/pruned.json" >/dev/null 2>&1 \
      || { rm -f "$out/pruned.json"; _ki_fail "cannot render the pruned file"; return 0; }
  fi
  printf '%s' "$rows" > "$out/decisions.tsv"
  return 0
}
# known_issues_pass <devbox-dir> <out-dir> [<proposed-lock-file>] → the caller's half (run from the repo
# root): when <devbox-dir>/known-issues.json exists, reads the COMMITTED lock (`git show HEAD:<lock>`)
# into <out-dir>/committed.lock and judges against it. No committed lock, or one that cannot be read →
# the warning, nothing judged (never the `{}` fallback the cache hold uses). Returns 0.
known_issues_pass() {
  local dir="$1" out="$2" f lock KI_SHOWN
  f="known-issues.json"; lock="devbox.lock"
  [ "$dir" = "." ] || { f="$dir/known-issues.json"; lock="$dir/devbox.lock"; }
  KI_SHOWN="$f"
  [ -f "$f" ] || return 0
  git show "HEAD:$lock" > "$out/committed.lock" 2>/dev/null || { rm -f "$out/committed.lock"; _ki_fail "no committed $lock to judge against"; return 0; }
  known_issues_judge "$f" "$out/committed.lock" "${3:-/dev/null}" "$out" "$f"
}
# _ki_link <owner/repo#n> → a markdown link (anything else → the text in backticks)
_ki_link() {
  if [[ "$1" =~ ^([^/#]+/[^/#]+)#([0-9]+)$ ]]; then printf '[%s](https://github.com/%s/issues/%s)' "$1" "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
  else printf '`%s`' "${1:-no upstream}"; fi
}
# known_issues_section <decisions.tsv> <display-path> <prune-ref> → the lock PR's body section, one line
# per entry; a `removed` line ends with <prune-ref> (the prune PR, or why there is none). Empty → nothing.
known_issues_section() {
  local pkg up dec words
  [ -s "$1" ] || return 0
  printf '### Known issues (`%s`)\n\n' "$2"
  printf 'Recorded upstream bugs (`scripts/devbox-update.sh` §KNOWN ISSUES), judged against master'"'"'s COMMITTED lock: an entry is dropped by a separate prune PR once its upstream issue is closed as completed, master locks a version other than the recorded affected one, and that build postdates the close. A version move in this PR is informational until it lands. An open issue listed here is known, not a reason to pin.\n\n'
  while IFS=$'\t' read -r pkg up dec words; do
    printf -- '- `%s` — %s — %s%s\n' "$pkg" "$(_ki_link "$up")" "$words" "$([ "$dec" = removed ] && printf ' in %s' "$3")"
  done < "$1"
}
# known_issues_prune_body <decisions.tsv> <display-path> → the prune PR's body (the removed entries only).
known_issues_prune_body() {
  local pkg up dec words
  printf 'The weekly `devbox-update` job dropped these entries from `%s` (`scripts/devbox-update.sh` §KNOWN ISSUES). Each was judged against master'"'"'s COMMITTED `devbox.lock`, not a proposed one: the upstream issue is closed as completed, master already locks a version other than the recorded affected one, and that lock entry was built after the close. So this PR depends on no pending lock PR, and arming it on the mechanical lane is safe. It touches only that file.\n\n' "$2"
  while IFS=$'\t' read -r pkg up dec words; do
    [ "$dec" = removed ] && printf -- '- `%s` — %s — %s\n' "$pkg" "$(_ki_link "$up")" "$words"
  done < "$1"
  printf '\nCI-gated; auto-merges via the automerge label.\n'
}
# known_issues_prune_pr <file-path> <pruned.json> <base-sha> <decisions.tsv> → the prune PR's number on
# stdout. Branch `known-issues-prune` force-reset to ONE commit on <base-sha> each run (removal is
# level-triggered on committed state, so a pending removal is recomputed every run) that changes only
# the file; built with git plumbing (a private index), so the working tree and HEAD are never touched.
# The mechanical lane's labels + arm (mirrors the non-major lock PR). Any failure warns and prints
# nothing; returns 0 — never fails the run.
KI_PRUNE_BRANCH="known-issues-prune"
known_issues_prune_pr() {
  local f="$1" pruned="$2" base="$3" dec="$4" body pr blob tree commit idx title="chore: known-issues — drop entries fixed upstream"
  _kp_fail() { echo "::warning::[${REPO:-?}] could not open the known-issues prune PR ($1) — remove the entries by hand" >&2; }
  body="$(known_issues_prune_body "$dec" "$f")"
  idx="$(mktemp)"; rm -f "$idx"
  if blob="$(git hash-object -w "$pruned" 2>/dev/null)" \
     && GIT_INDEX_FILE="$idx" git read-tree "$base" 2>/dev/null \
     && GIT_INDEX_FILE="$idx" git update-index --add --cacheinfo "100644,$blob,$f" 2>/dev/null \
     && tree="$(GIT_INDEX_FILE="$idx" git write-tree 2>/dev/null)" \
     && commit="$(git commit-tree "$tree" -p "$base" -m "$title" \
          -m "Dropped by the weekly devbox-update job (scripts/devbox-update.sh §KNOWN ISSUES): judged against master's committed lock." 2>/dev/null)" \
     && git push -q --force origin "$commit:refs/heads/$KI_PRUNE_BRANCH" 2>/dev/null; then
    rm -f "$idx"
    GH_TOKEN="${GH_TOKEN:-}" gh label create automerge    --repo "$REPO" --color ededed --force >/dev/null 2>&1 || true
    GH_TOKEN="${GH_TOKEN:-}" gh label create dependencies --repo "$REPO" --color ededed --force >/dev/null 2>&1 || true
    pr="$(GH_TOKEN="${GH_TOKEN:-}" gh pr list --repo "$REPO" --head "$KI_PRUNE_BRANCH" --state open --json number --jq '.[0].number // empty' 2>/dev/null)" || pr=""
    if [ -z "$pr" ]; then
      pr="$(GH_TOKEN="${GH_TOKEN:-}" gh pr create --repo "$REPO" --base master --head "$KI_PRUNE_BRANCH" --label automerge,dependencies \
              --title "$title" --body "$body" 2>/dev/null | grep -oE '[0-9]+$')" || pr=""
    else
      GH_TOKEN="${GH_TOKEN:-}" gh pr edit "$pr" --repo "$REPO" --title "$title" --body "$body" --add-label automerge,dependencies >/dev/null 2>&1 || true
    fi
    if [ -n "$pr" ]; then
      GH_TOKEN="${GH_TOKEN:-}" gh pr merge "$pr" --repo "$REPO" --auto --squash >/dev/null 2>&1 || echo "::warning::[${REPO:-?}] could not arm auto-merge on the prune PR #$pr" >&2
      echo "$pr"
    else _kp_fail "gh pr create"; fi
  else
    rm -f "$idx"; _kp_fail "commit/push"
  fi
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
BASE_SHA="$(git rev-parse HEAD)"   # the default branch as cloned — the known-issues prune PR's base
git config user.name "homelab-renovate[bot]"
git config user.email "homelab-renovate[bot]@users.noreply.github.com"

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
  stamp_claude_code "$VS_DIR/devbox.lock" "$(git show "HEAD:$VS_DIR/devbox.lock" 2>/dev/null || echo '{}')" "$VS_DIR/claude-code.pin"
  echo "[$REPO] version-set claude-code (Anthropic's latest pointer, or $VS_DIR/claude-code.pin): $(jq -r '.packages["claude-code@latest"].version' "$VS_DIR/devbox.lock")"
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

# The known issues (header): judged against the COMMITTED lock (HEAD, as cloned) — never the proposed
# one, which only adds the informational "this PR moves it" note — and BEFORE the "already current"
# exit: a removal needs no lock move this run. The file is never part of the lock-only PR; a removal
# rides its own prune PR, based on master and armed on the mechanical lane.
KI_FILE=""; KI_OUT="$WORK/ki"; KI_SECTION=""; mkdir -p "$KI_OUT"
if [ -f "$DIR/known-issues.json" ]; then
  KI_FILE="known-issues.json"; [ "$DIR" = "." ] || KI_FILE="$DIR/known-issues.json"
  ( known_issues_pass "$DIR" "$KI_OUT" "$DIR/devbox.lock" ) || echo "::warning::[$REPO] known issues step failed — $KI_FILE left as it was"
  if [ -s "$KI_OUT/decisions.tsv" ]; then
    KI_REF=""
    if [ -f "$KI_OUT/pruned.json" ]; then
      KI_PR="$(known_issues_prune_pr "$KI_FILE" "$KI_OUT/pruned.json" "$BASE_SHA" "$KI_OUT/decisions.tsv")"
      if [ -n "$KI_PR" ]; then KI_REF="#$KI_PR"; echo "[$REPO] known-issues prune PR #$KI_PR"
      else KI_REF="no prune PR (it could not be opened — see the job log; remove by hand)"; fi
    fi
    KI_SECTION="$(known_issues_section "$KI_OUT/decisions.tsv" "$KI_FILE" "$KI_REF")"
  fi
fi

# porcelain, not `git diff`: the stamp's lock may be NEW (untracked) on its first run
if [ -z "$(git status --porcelain -- "$DIR/devbox.lock" ${VS_DIR:+"$VS_DIR"} ${FLAKE_DIR:+"$FLAKE_DIR/flake.lock"} ${ISLAND_LOCK:+"$ISLAND_LOCK"} $GEN_FILES)" ]; then
  echo "[$REPO] devbox.lock already current — nothing to do"; exit 0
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

git checkout -q -B "$BRANCH"
git add "$DIR/devbox.lock" ${VS_DIR:+"$VS_DIR/devbox.lock" "$VS_DIR/devbox.json"} ${FLAKE_DIR:+"$FLAKE_DIR/flake.lock"} ${ISLAND_LOCK:+"$ISLAND_LOCK"} $GEN_FILES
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
