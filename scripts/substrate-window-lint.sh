#!/usr/bin/env bash
# substrate-window-lint — Renovate's substrate schedule names the substrate window's own Saturdays
# (ADR-180, docs/management-box.md §MB6 "The slot": "Renovate's schedule is linted against the file,
# not generated from it"; build order 2).
#
# The window is declared once, in policy/mgmt/plan-input.yaml `substrate_window` (the night after the
# 1st and 3rd Saturday of the month, Europe/Tallinn). Renovate proposes a Talos, Kubernetes or Cilium
# bump on a cron in .github/renovate-global.json, so that a substrate PR is born on the day its window
# opens. The two are edited by hand in two files; this fails when they name different days.
#
# What is read from .github/renovate-global.json:
#   the substrate dependencies Renovate proposes   customManagers whose `depNameTemplate` is one of
#                                                  SUBSTRATE_DEPS below — each with its manager
#                                                  (`custom.<customType>`), datasource and package name
#   the schedules that can reach them              EVERY packageRule that carries `schedule` or
#                                                  `automergeSchedule` — at ANY depth: a rule's own
#                                                  key, or one nested in a block of it such as
#                                                  `patch: {schedule: […]}` — and is not SHOWN unable
#                                                  to match a proposed substrate dependency; and such
#                                                  a key anywhere OUTSIDE packageRules (the top level,
#                                                  a top-level `patch` / `minor` / manager block),
#                                                  which is read as matching everything
# Which rules can reach a substrate dependency (Renovate applies every matching rule in order, a later
# one overriding an earlier one's option; within a rule every `match…` field must match — its
# configuration-options page, `packageRules`). A rule is shown UNABLE to match a dependency only by
# one of four matchers this lint can decide — `matchPackageNames`, `matchDepNames`, `matchManagers`,
# `matchDatasources` — when every entry of it is a plain name (letters, digits, `. _ / : -`, not
# beginning with `/` — that is a regex —, an optional leading `!`; compared case-insensitively, as
# Renovate's exact globs are) and the list
# excludes the dependency: a positive list that does not carry it, or a `!` entry that does. A
# pattern (`*`, `/regex/`), a templated datasource, a manager with no `customType`, and every other
# matcher (`matchUpdateTypes`, `matchFileNames`, `matchCurrentVersion`, …) exclude nothing: a rule
# that says only "patch updates, on Mondays" reaches a Talos patch. So a later rule that sets a
# schedule for these dependencies through any matcher is judged, not only one that names them.
# What is checked:
#   - nothing proposed and nothing scheduled → ok, "no substrate schedule declared yet"
#   - every proposed dependency is COVERED: some packageRule carries `schedule`, names it outright,
#     and matches EVERY update of it — its `match…` fields are among the four above and each is
#     decided to match. Otherwise FAIL: some update of it would be proposed on any day.
#   - every judged `schedule` / `automergeSchedule`, each on its own: the days its crons name between
#     the first and the last of the next N windows (6 days of margin each side) are EXACTLY those
#     windows' Saturdays, computed by mgmt_window_list (mgmt/scripts/mgmt-lib.sh) from the policy.
#     A missing Saturday and an extra day both fail, each printed. Each on its own, so the ORDER of
#     the rules does not matter: whichever of them wins for an update, it names the window's days.
#     An explicit `null` is judged too (it resets a schedule to "at any time") and fails.
#   - a preset cannot be read from this file, and a preset can carry a schedule. So `extends` INSIDE
#     a packageRule that can reach a substrate dependency FAILS, whatever it names and at any depth
#     (the rule's own, or `patch: {extends: […]}`); and outside packageRules an `extends` entry of
#     the `schedule:` family (`schedule:weekends`, …) FAILS while a substrate dependency is
#     proposed — the top level's own list, or one nested in a top-level block.
# Not read: the other `extends` presets outside packageRules (`config:recommended`, …) — they are not
# in this file; that none of them sets a schedule is not verified here against their source. And a
# top-level `lockFileMaintenance` block: its schedule is a lock-file refresh's, never a dependency's.
# How a cron is read: five fields, numbers only (`*`, `a`, `a-b`, lists, `/step`); a day matches when
# day-of-month AND month AND day-of-week all match — Renovate ANDs day-of-month with day-of-week
# (stated in #5578's rule from Renovate's source, croner `domAndDow`; not re-verified here). The
# minute must be `*` (Renovate's own rule); the hour field is parsed and NOT judged — this lint is
# about days. The cron's days are read in UTC, Renovate's default; a top-level `timezone` other than
# the policy's `tz` is refused (the day sets would be days of two different calendars). Anything
# this cannot read — a text schedule ("before 4am on Monday"), a named day, a sixth field — FAILS:
# a schedule the lint cannot read is not a schedule it has checked.
#
# Usage: devbox run substrate-window-lint
#        … -- [--renovate FILE] [--policy FILE] [--now EPOCH] [--windows N]
#   --now      the instant the N windows are counted from (default: the clock); the fixture test
#              (mgmt/scripts/mgmt-window-test.sh, part of `devbox run mgmt-policy-test`) passes a fixed one
#   --windows  how many windows ahead (default 24 = a year)
# Exit: 0 ok · 1 the schedule and the window disagree · 2 an input could not be read (also a failure)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export REPO="${REPO:-$HERE/..}"
# shellcheck source=../mgmt/scripts/mgmt-lib.sh
. "$HERE/../mgmt/scripts/mgmt-lib.sh"

SUBSTRATE_DEPS='["siderolabs/talos","kubernetes/kubernetes","cilium/cilium"]'   # the three customManagers' depNameTemplate (class 6)
cfg="$REPO/.github/renovate-global.json"; pol="$REPO/policy/mgmt/plan-input.yaml"; now=""; count=24
while [ $# -gt 0 ]; do
  case "$1" in
    --renovate) cfg="${2:?}"; shift 2 ;;
    --policy) pol="${2:?}"; shift 2 ;;
    --now) now="${2:?}"; shift 2 ;;
    --windows) count="${2:?}"; shift 2 ;;
    *) echo "substrate-window-lint: unknown argument $1" >&2; exit 2 ;;
  esac
done
[ -n "$now" ] || now="$(date +%s)"
[[ "$now" =~ ^[0-9]+$ ]] && [[ "$count" =~ ^[1-9][0-9]*$ ]] || { echo "substrate-window-lint: --now and --windows take whole numbers" >&2; exit 2; }
die() { echo "substrate-window-lint: FAIL — $*" >&2; exit 2; }

spec="$(mgmt_window_spec "$pol")" || die "the policy's substrate_window could not be read ($pol)"
IFS=$'\t' read -r tz sats _rest <<<"$spec"
[ -s "$cfg" ] && jq -e 'type == "object"' "$cfg" >/dev/null 2>&1 || die "$cfg is not a readable JSON object"

rtz="$(jq -r '.timezone // ""' "$cfg")" || die "$cfg: timezone unreadable"
[ -z "$rtz" ] || [ "$rtz" = "$tz" ] || [ "$rtz" = UTC ] || [ "$rtz" = Etc/UTC ] \
  || die "Renovate's timezone is '$rtz', the window's is '$tz' — their days are days of two different calendars; not judged"
proposed="$(jq -r --argjson deps "$SUBSTRATE_DEPS" '[.customManagers[]? | .depNameTemplate | select(. as $d | $deps | index($d))] | unique | .[]' "$cfg")" \
  || die "$cfg: customManagers unreadable"
# one line per judged (rule, key):
#   "index|top<TAB>key<TAB>the dependencies it names or may match<TAB>its value, as JSON
#    <TAB>those it may match WITHOUT naming them, or -<TAB>those it names and matches every update of, or -"
# key = the key's path inside the rule (or the file, for `top`): `schedule`, `patch.automergeSchedule`,
# `extends` — only the rule's OWN `schedule` (no dot) counts for the coverage check below.
rules="$(jq -r --argjson deps "$SUBSTRATE_DEPS" '
    def tmpl: if type == "string" and (contains("{{") | not) then . else null end;
    def norm: if . == "regex" then "custom.regex" elif . == "!regex" then "!custom.regex" else . end;
    # decide($vals) — a matcher list against the values a dependency has for it → "yes" (matches
    # every one), "no" (matches none), "maybe" (a pattern, an unknown value, or it depends)
    def decide($vals):
      if (type != "array") or (all(.[]; type == "string" and test("^!?[A-Za-z0-9._:-][A-Za-z0-9._/:-]*$")) | not) or ($vals | any(. == null)) then "maybe"
      else (map(ascii_downcase | norm)) as $l
        | [$l[] | select(startswith("!") | not)] as $pos | [$l[] | select(startswith("!")) | .[1:]] as $neg
        | [$vals[] | ascii_downcase | . as $v | ((($pos | length) == 0 or ($pos | index($v)) != null) and (($neg | index($v)) == null))] as $m
        | if all($m[]; .) then "yes" elif any($m[]; .) then "maybe" else "no" end
      end;
    def verdict($r; $d):
      [ (if $r | has("matchPackageNames") then ($r.matchPackageNames | decide([$d.pkg, $d.name] | unique)) else empty end),
        (if $r | has("matchDepNames") then ($r.matchDepNames | decide([$d.name])) else empty end),
        (if $r | has("matchManagers") then ($r.matchManagers | decide([$d.mgr])) else empty end),
        (if $r | has("matchDatasources") then ($r.matchDatasources | decide([$d.ds])) else empty end) ] as $v
      | ([$r | keys[] | select(startswith("match")) | select(IN("matchPackageNames", "matchDepNames", "matchManagers", "matchDatasources") | not)] | length) as $other
      | if any($v[]; . == "no") then "no" elif $other == 0 and ($v | length) > 0 and all($v[]; . == "yes") then "yes" else "maybe" end;
    def dash: if length == 0 then "-" else join(",") end;
    # every `schedule` / `automergeSchedule` / `extends` key at any depth of the input, as [path, value]
    # — a null value included (an explicit null resets a schedule to "at any time")
    def judged: . as $o | [paths | select((.[-1] | type) == "string" and (.[-1] as $k | ["schedule", "automergeSchedule", "extends"] | index($k)))]
                | map([(map(tostring) | join(".")), (. as $p | $o | getpath($p))]) | .[];
    def is_ext: test("(^|\\.)extends$");
    [.customManagers[]? | select(.depNameTemplate as $d | $deps | index($d))
      | {name: .depNameTemplate, pkg: ((.packageNameTemplate // .depNameTemplate) | tmpl), ds: (.datasourceTemplate | tmpl),
         mgr: (if (.customType | type) == "string" then "custom." + .customType else null end)}] as $prop
    | ((.packageRules // []) | to_entries[]
        | .key as $i | .value as $r
        | ([$r.matchPackageNames[]? | select(. as $d | $deps | index($d))] | unique) as $named
        | ([$prop[] | select(verdict($r; .) != "no") | .name] | unique) as $may
        | ([$named[] | select(. as $n | [$prop[] | select(.name == $n)] | length > 0 and all(.[]; verdict($r; .) == "yes"))]) as $sure
        | select((($named + $may) | length) > 0)
        | ($r | judged) as $e
        | [$i, $e[0], (($named + $may) | unique | join(",")), ($e[1] | tojson), (($may - $named) | dash), ($sure | dash)] | @tsv),
      (select(($prop | length) > 0)
        | (del(.packageRules, .customManagers, .lockFileMaintenance) | judged) as $j
        # outside packageRules only the `schedule:` family of presets is judged (see "Not read" in the header)
        | (if ($j[0] | is_ext) then [$j[0], [$j[1][]? | select(type == "string" and startswith("schedule:"))]] else $j end) as $e
        | select(($e[0] | is_ext | not) or (($e[1] | length) > 0))
        | ["top", $e[0], ([$prop[].name] | unique | join(",")), ($e[1] | tojson), ([$prop[].name] | unique | dash), "-"] | @tsv)' "$cfg")" || die "$cfg: packageRules unreadable"

where="policy saturdays [$sats], $tz"
if [ -z "$proposed" ] && [ -z "$rules" ]; then
  echo "substrate-window-lint: ok — no substrate schedule declared yet: ${cfg#"$REPO"/} proposes no Talos, Kubernetes or Cilium update and schedules none (it arrives with the class-6 lane, #5578). Nothing to hold against the window ($where)."
  exit 0
fi

rc=0
# a proposed dependency must be COVERED by a rule that carries `schedule` (branch creation — the day a
# PR is born): one that names it and matches every update of it (the last field)
for d in $proposed; do
  awk -F'\t' -v d="$d" '$1 != "top" && $2 == "schedule" { n = split($6, a, ","); for (i = 1; i <= n; i++) if (a[i] == d) f = 1 } END { exit !f }' <<<"$rules" \
    || { echo "substrate-window-lint: FAIL — Renovate proposes $d (a customManager) and no packageRule that names it carries a \`schedule\` for every update of it (a rule that names it outright, with no matcher beyond matchPackageNames, matchDepNames, matchManagers and matchDatasources, each read to match it): it would be proposed on any day, not on the window's Saturday" >&2; rc=1; }
done

if [ -n "$rules" ]; then
  wins="$(mgmt_window_list "$spec" "$now" "$count")" && [ "$(grep -c . <<<"$wins")" = "$count" ] || die "the next $count windows could not be computed"
  first="$(head -1 <<<"$wins" | cut -f1)"; last="$(tail -1 <<<"$wins" | cut -f1)"
  # every calendar day from 6 days before the first window Saturday to 6 days after the last one:
  # "YYYY-MM-DD day-of-month month weekday(0 = Sunday … 6 = Saturday)". Noon UTC + whole days: no zone, no clock change.
  d0="$(date -u -d "$first 12:00" +%s)" && d1="$(date -u -d "$last 12:00" +%s)" || die "the window Saturdays could not be read back"
  days="$(seq $((d0 - 6 * 86400)) 86400 $((d1 + 6 * 86400)) | sed 's/^/@/' | date -u -f - '+%Y-%m-%d %-d %-m %w')" || die "the days between $first and $last could not be listed"
  while IFS=$'\t' read -r idx key named entries unnamed _sure; do
    [ -n "$idx" ] || continue
    if [ "$idx" = top ]; then at="the top-level \`$key\`"; else at="packageRules[$idx].$key"; fi
    # why a rule that names no substrate dependency is judged, and what makes it not judged
    why=""
    if [ "$idx" = top ]; then why=" It matches every dependency, the substrate ones included ($unnamed) — the lint does not work out which rule overrides it for which update. Put that schedule in a packageRule that excludes them (\`matchPackageNames: [\"!siderolabs/talos\", \"!kubernetes/kubernetes\", \"!cilium/cilium\"]\`), or give it the window's days."
    elif [ "$unnamed" != - ]; then why=" This rule does not name $unnamed, and nothing in it shows it cannot match: where it matches, its \`$key\` overrides the slot's. Exclude the substrate dependencies from it (\`matchPackageNames: [\"!siderolabs/talos\", \"!kubernetes/kubernetes\", \"!cilium/cilium\"]\` — plain names in matchPackageNames, matchDepNames, matchManagers or matchDatasources are what the lint can read), or give it the window's days."; fi
    case "$key" in
      extends|*.extends)   # a preset: not in this file, so not read — and a preset can carry a schedule
        echo "substrate-window-lint: FAIL — $at ($named) $(jq -c . <<<"$entries" 2>/dev/null): a preset is not read by this lint and can carry a schedule. Write the schedule out as crons where it can be judged, or keep the preset out of a rule that can match a substrate dependency.$why" >&2
        [ "$rc" = 1 ] || rc=2; continue ;;
    esac
    crons="$(jq -r 'if type == "array" and length > 0 and all(type == "string") then .[] else error("not a list of strings") end' <<<"$entries" 2>/dev/null)" \
      || { echo "substrate-window-lint: FAIL — $at ($named) is not a non-empty list of strings.$why" >&2; [ "$rc" = 1 ] || rc=2; continue; }
    out="$(awk -v crons="$crons" '
      # field(spec, lo, hi, set) → fills set[v] for every value the cron field names; 0 = unreadable
      function field(spec, lo, hi, set,    n, parts, i, p, step, a, b, r, v) {
        n = split(spec, parts, ",")
        if (n == 0) return 0
        for (i = 1; i <= n; i++) {
          p = parts[i]; step = 1
          if (p ~ /\//) { if (p !~ /^[^\/]+\/[0-9]+$/) return 0; step = p; sub(/^.*\//, "", step); sub(/\/.*$/, "", p); step += 0; if (step < 1) return 0 }
          if (p == "*") { a = lo; b = hi }
          else if (p ~ /^[0-9]+$/) { a = p + 0; b = (parts[i] ~ /\//) ? hi : a }
          else if (p ~ /^[0-9]+-[0-9]+$/) { split(p, r, "-"); a = r[1] + 0; b = r[2] + 0 }
          else return 0
          if (a < lo || b > hi || a > b) return 0
          for (v = a; v <= b; v += step) set[v] = 1
        }
        return 1
      }
      BEGIN {
        nc = split(crons, c, "\n")
        for (i = 1; i <= nc; i++) {
          if (split(c[i], f, " ") != 5) { print "unreadable\t" c[i] "\tnot five fields (a text schedule is not read)"; bad = 1; continue }
          if (f[1] != "*") { print "unreadable\t" c[i] "\tthe minute field must be *"; bad = 1; continue }
          delete hh; delete dd; delete mm; delete ww
          if (!field(f[2], 0, 23, hh) || !field(f[3], 1, 31, dd) || !field(f[4], 1, 12, mm) || !field(f[5], 0, 7, ww)) { print "unreadable\t" c[i] "\ta field is not numbers, ranges, lists or steps"; bad = 1; continue }
          if (7 in ww) ww[0] = 1
          for (v in dd) D[i, v] = 1
          for (v in mm) M[i, v] = 1
          for (v in ww) W[i, v] = 1
        }
      }
      FNR == NR { sat[$1] = 1; next }                 # the window Saturdays
      { named = 0
        for (i = 1; i <= nc; i++) if ((i, $2) in D && (i, $3) in M && (i, $4) in W) named = 1
        if (named && !($1 in sat)) { print "extra\t" $1 "\t" wd[$4]; bad = 1 }
        if (!named && ($1 in sat)) { print "missing\t" $1; bad = 1 }
        if (named) hit++ }
      END { print "named\t" hit + 0; exit bad }
      BEGIN { split("Sunday Monday Tuesday Wednesday Thursday Friday Saturday", w7, " "); for (i = 1; i <= 7; i++) wd[i - 1] = w7[i] }
    ' <(cut -f1 <<<"$wins") <(printf '%s\n' "$days"))"; arc=$?
    shown="$(jq -r 'join(" | ")' <<<"$entries")"
    if [ "$arc" = 0 ]; then
      echo "substrate-window-lint: ok — $at ($named) [$shown] names exactly the $count window Saturdays $first … $last ($where)"
      continue
    fi
    if grep -q '^unreadable' <<<"$out"; then
      [ "$rc" = 1 ] || rc=2
      awk -F'\t' -v at="$at ($named)" '$1 == "unreadable" { printf "substrate-window-lint: FAIL — %s: cannot read \"%s\" — %s\n", at, $2, $3 }' <<<"$out" >&2
      [ -z "$why" ] || echo " $why" >&2
      continue
    fi
    rc=1
    {
      echo "substrate-window-lint: FAIL — $at ($named) [$shown] does not name the window's Saturdays ($where; $first … $last):"
      [ -z "$why" ] || echo " $why"
      echo "  $(grep -c '^missing' <<<"$out") window Saturday(s) the cron does not name$(awk -F'\t' '$1 == "missing" && n++ < 4 { printf "%s %s", (n == 1 ? ":" : ","), $2 }' <<<"$out")$([ "$(grep -c '^missing' <<<"$out")" -gt 4 ] && echo ', …')"
      echo "  $(grep -c '^extra' <<<"$out") day(s) the cron names that open no window$(awk -F'\t' '$1 == "extra" && n++ < 4 { printf "%s %s (%s)", (n == 1 ? ":" : ","), $2, $3 }' <<<"$out")$([ "$(grep -c '^extra' <<<"$out")" -gt 4 ] && echo ', …')"
      echo "  Change one side so both name the same days: \`saturdays\` in policy/mgmt/plan-input.yaml (codeowner-gated) or the cron in .github/renovate-global.json (operator-direct)."
    } >&2
  done <<<"$rules"
fi
[ "$rc" = 0 ] || echo "substrate-window-lint: FAILED (docs/management-box.md §MB6 \"The slot\")" >&2
exit "$rc"
