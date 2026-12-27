#!/usr/bin/env bash
# mgmt-window-test — fixture test of the substrate window's CALENDAR (mgmt_window_* in
# mgmt/scripts/mgmt-lib.sh; ADR-180, docs/management-box.md §MB6 "The slot", build order 2), of
# policy/mgmt/plan-input.yaml's `substrate_window` block as committed HERE, and of the Renovate-cron
# lint (scripts/substrate-window-lint.sh). No network, no clock: every instant is a fixed epoch.
# Part of `devbox run mgmt-policy-test` (discovered by mgmt-policy-test-all.sh).
#
# The expected values come from the contract, not from running the code:
#   - the slot: §MB6 "The slot" — the night after the 1st and 3rd Saturday of the month, Sunday
#     00:00–06:00 Europe/Tallinn for releases, settle to 08:00; "in UTC the slot opens on the Saturday
#     itself, at 22:00 in winter and 21:00 in summer"
#   - the literal instants: worked out by hand in the comment beside each (from 2027-01-01 00:00Z =
#     1798761600, a Friday) and cross-checked once against Python's zoneinfo — an implementation
#     that shares no code with `date`
#   - the properties (§MB6 claims them for 2027–2032, re-derived here from tzdata): 144 windows; the
#     window Sunday in the same month as its Saturday, on day 2–8 or 16–22; two windows 14 or 21
#     days apart; no window contains a clock change; 9 of the 72 months begin on a Sunday.
# The calendar's direction is local wall time → instant (`date -d "<local time>"`); the checks read
# the other way (`date -d @<instant>` formatted in the zone and in UTC), so they are not a copy of it.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export REPO="$HERE/../.."
# shellcheck source=mgmt-lib.sh
. "$HERE/mgmt-lib.sh"
POL="$REPO/policy/mgmt/plan-input.yaml"
LINT="$REPO/scripts/substrate-window-lint.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
TAB=$'\t'

pass=0; fail=0
ok() { pass=$((pass+1)); echo "PASS $1"; }
no() { fail=$((fail+1)); echo "FAIL $1 — $2"; }
eq() { [ "$2" = "$3" ] && ok "$1" || no "$1" "want '$3', got '$2'"; }   # <name> <got> <want>

# ── the block as committed ────────────────────────────────────────────────────────────────────
# Contract: the yaml block in §MB6 "The slot", with `mode: shadow` (build order row 2).
SPEC="$(mgmt_window_spec "$POL")"; rc=$?
eq "policy substrate_window reads (rc)" "$rc" 0
eq "policy substrate_window = the slot §MB6 declares, mode shadow" "$SPEC" "Europe/Tallinn${TAB}1,3${TAB}24:00${TAB}6${TAB}2${TAB}1${TAB}19${TAB}shadow"

# every malformed block is refused WHOLE (rc 1, nothing on stdout)
bad() {  # <name> <yq edit>
  local got brc
  _yq "$2" "$POL" >"$T/bad.yaml"
  got="$(mgmt_window_spec "$T/bad.yaml" 2>"$T/bad.err")"; brc=$?
  [ "$brc" = 1 ] && [ -z "$got" ] && grep -q 'substrate_window' "$T/bad.err" && ok "spec refused: $1" || no "spec refused: $1" "rc=$brc out='$got' err='$(cat "$T/bad.err")'"
}
bad "the block absent"            'del(.substrate_window)'
bad "tz a UTC offset"             '.substrate_window.tz = "+02:00"'
bad "tz a bare abbreviation"      '.substrate_window.tz = "EET"'
bad "tz that tzdata does not know" '.substrate_window.tz = "Europe/Nowhere"'
bad "tz absent"                   'del(.substrate_window.tz)'
bad "saturdays empty"             '.substrate_window.saturdays = []'
bad "saturdays 0"                 '.substrate_window.saturdays = [0, 3]'
bad "saturdays 6"                 '.substrate_window.saturdays = [1, 6]'
bad "saturdays repeated"          '.substrate_window.saturdays = [1, 1]'
bad "saturdays a string"          '.substrate_window.saturdays = "1,3"'
bad "opens 25:00"                 '.substrate_window.opens = "25:00"'
bad "opens 24:30"                 '.substrate_window.opens = "24:30"'
bad "opens a number"              '.substrate_window.opens = 24'
bad "release_hours 0"             '.substrate_window.release_hours = 0'
bad "release_hours a string"      '.substrate_window.release_hours = "6"'
bad "settle_hours 2.5"            '.substrate_window.settle_hours = 2.5'
bad "max_releases 0"              '.substrate_window.max_releases = 0'
bad "talos_node_minutes absent"   'del(.substrate_window.talos_node_minutes)'
bad "mode off"                    '.substrate_window.mode = "off"'
bad "mode absent"                 'del(.substrate_window.mode)'
got="$(mgmt_window_spec "$T/nonexistent.yaml" 2>/dev/null)"; rc=$?
[ "$rc" = 1 ] && [ -z "$got" ] && ok "spec refused: the policy file unreadable" || no "spec refused: unreadable file" "rc=$rc out='$got'"

# ── literal windows of the ruled slot ─────────────────────────────────────────────────────────
# 2027-01-01 00:00Z = 1798761600 and is a Friday → the 1st Saturday is Jan 2, the 3rd Jan 16.
#   window 1: opens Sun Jan 3 00:00 EET (UTC+2) = Jan 2 22:00Z = 1798761600 + 86400 + 22·3600 = 1798927200
#             release end +6 h = 1798948800 (Sun 06:00 local), settle end +2 h = 1798956000 (Sun 08:00)
#   window 2: Jan 16 22:00Z = 1798927200 + 14·86400 = 1800136800
# §MB6's own example status reads "opens Sun 01-03 00:00" / "RELEASED window 2027-01-03".
Y27=1798761600
O1=1798927200; R1=1798948800; S1=1798956000; O2=1800136800
eq "list: the first two windows of 2027" "$(mgmt_window_list "$SPEC" "$Y27" 2)" \
  "2027-01-02${TAB}$O1${TAB}$R1${TAB}$S1"$'\n'"2027-01-16${TAB}$O2${TAB}$((O2 + 21600))${TAB}$((O2 + 28800))"
# Summer: 2027-07-01 is a Thursday → 1st Saturday Jul 3 → opens Sun Jul 4 00:00 EEST (UTC+3) = Jul 3 21:00Z.
#   Jul 3 00:00Z = 1798761600 + 183·86400 = 1814572800 (Jan 31 + Feb 28 + Mar 31 + Apr 30 + May 31 + Jun 30 = 181 days, + 2)
#   + 21 h = 1814648400
eq "list: a summer window opens Saturday 21:00Z" "$(mgmt_window_list "$SPEC" 1814572800 1 | cut -f1,2)" "2027-07-03${TAB}1814648400"

# state / next at the boundaries of window 1 (opens inclusive, release end exclusive — "until Sunday 06:00")
st() { eq "state at $1" "$(mgmt_window_state "$SPEC" "$2" | cut -f1,2)" "$3"; }
st "one second before it opens"      $((O1 - 1)) "closed${TAB}2027-01-02"
st "the opening second"              "$O1"       "open${TAB}2027-01-02"
st "the last release second"         $((R1 - 1)) "open${TAB}2027-01-02"
st "release end (Sunday 06:00)"      "$R1"       "settle${TAB}2027-01-02"
st "the last settle second"          $((S1 - 1)) "settle${TAB}2027-01-02"
st "settle end (Sunday 08:00): the next window is named" "$S1" "closed${TAB}2027-01-16"
eq "state carries the window's three instants" "$(mgmt_window_state "$SPEC" "$O1")" "open${TAB}2027-01-02${TAB}$O1${TAB}$R1${TAB}$S1"
nx() { eq "next at $1" "$(mgmt_window_next "$SPEC" "$2" | cut -f1,2)" "$3"; }
nx "one second before it opens → this one"  $((O1 - 1)) "2027-01-02${TAB}$O1"
nx "the opening second → the one after"     "$O1"       "2027-01-16${TAB}$O2"
nx "while settling → the one after"         "$R1"       "2027-01-16${TAB}$O2"
nx "after settle end → the one after"       "$S1"       "2027-01-16${TAB}$O2"

# The two clock-change weekends of 2027, by hand. March 1 2027 is a Monday → Sundays 7, 14, 21, 28: the
# change is Sun Mar 28 (03:00 EET → 04:00 EEST = 01:00Z). The 3rd Saturday is Mar 20 (opens Mar 20 22:00Z,
# winter); April 1 is a Thursday → 1st Saturday Apr 3 → opens Apr 3 21:00Z (summer): the two openings are
# 14 days minus one hour apart.
#   Mar 20 22:00Z = 1798761600 + 78·86400 + 79200 = 1805580000 (Jan 31 + Feb 28 = 59 days, + 19)
#   Apr  3 21:00Z = 1798761600 + 92·86400 + 75600 = 1806786000 (59 + Mar 31 = 90 days, + 2)
eq "spring: the window before the change opens 22:00Z" "$(mgmt_window_list "$SPEC" 1805500000 1 | cut -f1,2)" "2027-03-20${TAB}1805580000"
SPRING=$((Y27 + 86 * 86400 + 5400))   # Sun Mar 28 01:30Z — half an hour after the change
st "spring change Sunday (Mar 28 01:30Z) — no window" "$SPRING" "closed${TAB}2027-04-03"
nx "spring change Sunday → Apr 3 21:00Z" "$SPRING" "2027-04-03${TAB}1806786000"
eq "spring: openings 14 days minus one hour apart" "$((1806786000 - 1805580000))" "$((14 * 86400 - 3600))"
# October 1 2027 is a Friday → Sundays 3, 10, 17, 24, 31: the change is Sun Oct 31 (04:00 EEST → 03:00 EET =
# 01:00Z). The 3rd Saturday is Oct 16 (opens 21:00Z, summer); November 1 is a Monday → 1st Saturday Nov 6 →
# opens Nov 6 22:00Z (winter): 21 days plus one hour apart.
#   Oct 16 21:00Z = 1798761600 + 288·86400 + 75600 = 1823720400 (273 days to Oct 1, + 15)
#   Nov  6 22:00Z = 1798761600 + 309·86400 + 79200 = 1825538400 (304 days to Nov 1, + 5)
eq "autumn: the window before the change opens 21:00Z" "$(mgmt_window_list "$SPEC" 1823700000 1 | cut -f1,2)" "2027-10-16${TAB}1823720400"
AUTUMN=$((Y27 + 303 * 86400 + 1800))  # Sun Oct 31 00:30Z — 03:30 EEST, the hour that happens twice
st "autumn change Sunday (Oct 31 00:30Z) — no window" "$AUTUMN" "closed${TAB}2027-11-06"
nx "autumn change Sunday → Nov 6 22:00Z" "$AUTUMN" "2027-11-06${TAB}1825538400"
eq "autumn: openings 21 days plus one hour apart" "$((1825538400 - 1823720400))" "$((21 * 86400 + 3600))"

# ── pure: no clock read, no ambient zone ──────────────────────────────────────────────────────
# `date` may be called only to convert a GIVEN time (-d / -f): a call without one reads the clock.
date() { case " $* " in *" -d "*|*" -f "*) command date "$@" ;; *) echo "CLOCK-READ: date $*" >>"$T/clock"; return 99 ;; esac; }
: >"$T/clock"
a="$(mgmt_window_spec "$POL"; mgmt_window_list "$SPEC" "$Y27" 3; mgmt_window_state "$SPEC" "$O1"; mgmt_window_next "$SPEC" "$O1")"
[ ! -s "$T/clock" ] && ok "the calendar never reads the clock" || no "the calendar never reads the clock" "$(cat "$T/clock")"
date() { echo "CLOCK-READ: date $*" >>"$T/clock"; return 99; }
b="$(mgmt_window_list "$SPEC" "$Y27" 3 2>/dev/null)"; rc=$?
[ "$rc" != 0 ] && [ -z "$b" ] && ok "(control) the clock trap fires when date is refused" || no "(control) clock trap" "rc=$rc out='$b'"
unset -f date
b="$(export TZ=America/Los_Angeles; mgmt_window_spec "$POL"; mgmt_window_list "$SPEC" "$Y27" 3; mgmt_window_state "$SPEC" "$O1"; mgmt_window_next "$SPEC" "$O1")"
eq "the ambient TZ changes nothing (America/Los_Angeles)" "$b" "$a"
b="$(export TZ=UTC; mgmt_window_spec "$POL"; mgmt_window_list "$SPEC" "$Y27" 3; mgmt_window_state "$SPEC" "$O1"; mgmt_window_next "$SPEC" "$O1")"
eq "the ambient TZ changes nothing (UTC)" "$b" "$a"

# ── fail closed ───────────────────────────────────────────────────────────────────────────────
got="$(mgmt_window_list "Europe/Nowhere${TAB}1,3${TAB}24:00${TAB}6${TAB}2" "$Y27" 1 2>/dev/null)"; rc=$?
[ "$rc" = 1 ] && [ -z "$got" ] && ok "an unresolvable zone is refused, never read as UTC" || no "unresolvable zone" "rc=$rc out='$got'"
eq "(control) glibc itself does not refuse that zone — it reads it as UTC" "$(TZ=Europe/Nowhere date -d @0 '+%Z %z')" "Europe +0000"
got="$(mgmt_window_list "$SPEC" "not-a-number" 1 2>/dev/null)"; rc=$?
[ "$rc" = 1 ] && [ -z "$got" ] && ok "an instant that is not a number is refused" || no "bad instant" "rc=$rc out='$got'"
# An opening time that does not exist. Cuba moved its clocks at Sunday 00:00 → 01:00 on 2019-03-10 (a
# PAST change: tzdata history, not a projection). March 1 2019 was a Friday → the 2nd Saturday is Mar 9,
# so "24:00" on it is Sun Mar 10 00:00 local — a minute that never was.
got="$(mgmt_window_list "America/Havana${TAB}2${TAB}24:00${TAB}6${TAB}2" 1551441600 1 2>"$T/gap.err")"; rc=$?
[ "$rc" = 1 ] && [ -z "$got" ] && grep -q 'does not exist' "$T/gap.err" && ok "an opening inside a spring-forward gap is refused" || no "opening in a gap" "rc=$rc out='$got' err='$(cat "$T/gap.err")'"

# ── the anchoring is the policy's, not this slot's ────────────────────────────────────────────
# A 5th Saturday: January 2027 has Saturdays 2, 9, 16, 23, 30 → Jan 30, opens Sun Jan 31 00:00 EET = Jan 30
# 22:00Z = 1798761600 + 29·86400 + 79200 = 1801346400. February, March and April 2027 have four Saturdays
# each (no window); May has 1, 8, 15, 22, 29 → May 29, opens May 29 21:00Z (summer) =
# 1798761600 + 148·86400 + 75600 = 1811624400 (120 days to May 1, + 28).
S5="Europe/Tallinn${TAB}5${TAB}24:00${TAB}6${TAB}2"
eq "5th Saturdays: months without one are skipped" "$(mgmt_window_list "$S5" "$Y27" 2 | cut -f1,2)" "2027-01-30${TAB}1801346400"$'\n'"2027-05-29${TAB}1811624400"
# A window anchored in one month that opens in the next: July 2027 has Saturdays 3, 10, 17, 24, 31 → Jul 31,
# opens Sun Aug 1 00:00 EEST = Jul 31 21:00Z = 1798761600 + 211·86400 + 75600 = 1817067600. At Jul 31 23:00Z
# (Aug 1 02:00 local — the instant's local month is AUGUST) it is open.
eq "a window that opens in the month after its Saturday is found from that month" \
  "$(mgmt_window_state "$S5" 1817074800 | cut -f1-3)" "open${TAB}2027-07-31${TAB}1817067600"
# `opens` on the Saturday itself: 22:30 local on Jan 2 2027 = 20:30Z = 1798761600 + 86400 + 73800 = 1798921800
eq "opens \"22:30\" is that Saturday's own evening" "$(mgmt_window_list "Europe/Tallinn${TAB}1${TAB}22:30${TAB}1${TAB}0" "$Y27" 1)" \
  "2027-01-02${TAB}1798921800${TAB}$((1798921800 + 3600))${TAB}$((1798921800 + 3600))"

# ── 2027–2032, the committed policy: the properties §MB6 claims, re-derived ────────────────────
# Read with the zone and the hours the POLICY declares, so a slot change re-proves or reds here.
IFS="$TAB" read -r TZN _ _ REL SETTLE _ <<<"$SPEC"
ALL="$(mgmt_window_list "$SPEC" "$Y27" 150)"
W="$(awk -F'\t' '$1 >= "2027-01-01" && $1 <= "2032-12-31"' <<<"$ALL")"
# 6 years × 12 months × 2 Saturdays = 144
eq "2027–2032: 144 windows" "$(grep -c . <<<"$W")" 144
eq "2027–2032: 24 in every year" "$(cut -c1-4 <<<"$W" | sort | uniq -c | awk '{ printf "%s:%s ", $2, $1 }')" "2027:24 2028:24 2029:24 2030:24 2031:24 2032:24 "
eq "2027–2032: 2 in every one of the 72 months" "$(cut -c1-7 <<<"$W" | sort | uniq -c | awk '$1 == 2 { n++ } END { print n + 0 }')" 72
eq "the list is in order (opens strictly rising)" "$(awk -F'\t' 'NR > 1 && $2 <= p { bad++ } { p = $2 } END { print bad + 0 }' <<<"$W")" 0
# per window, read back from the three instants: "<sat> | <sat weekday> | opens local | opens UTC | release end local | settle end local"
fmt() { cut -f"$1" <<<"$W" | sed 's/^/@/' | TZ="$2" date -f - "+$3"; }
paste -d'|' <(cut -f1 <<<"$W") <(cut -f1 <<<"$W" | date -u -f - '+%a') \
  <(fmt 2 "$TZN" '%a %Y-%m-%d %H:%M %z') <(fmt 2 UTC '%a %Y-%m-%d %H:%M') \
  <(fmt 3 "$TZN" '%a %Y-%m-%d %H:%M %z') <(fmt 4 "$TZN" '%a %Y-%m-%d %H:%M %z') >"$T/w.txt"
eq "(control) one read-back row per window" "$(grep -c . "$T/w.txt")" 144
cnt() { awk -F'|' "$1"' { n++ } END { print n + 0 }' "$T/w.txt"; }
# the anchor: a Saturday, the 1st (day 1–7) or 3rd (day 15–21) of its month
eq "every anchor is a Saturday" "$(cnt '$2 == "Sat"')" 144
eq "every anchor is day 1–7 or 15–21 (the 1st / 3rd Saturday)" "$(cnt '{ d = substr($1, 9, 2) + 0 } (d >= 1 && d <= 7) || (d >= 15 && d <= 21)')" 144
# opens: Sunday 00:00 local, the day after the anchor, in the SAME month, on day 2–8 or 16–22
eq "every window opens Sunday 00:00 local" "$(cnt '$3 ~ /^Sun [0-9-]+ 00:00 /')" 144
eq "the window Sunday is in the same month as its Saturday" "$(cnt 'substr($3, 5, 7) == substr($1, 1, 7)')" 144
eq "the window Sunday is the day after its Saturday" "$(cnt '{ a = substr($1, 9, 2) + 0; b = substr($3, 13, 2) + 0 } b == a + 1')" 144
eq "the window Sunday is day 2–8 or 16–22" "$(cnt '{ d = substr($3, 13, 2) + 0 } (d >= 2 && d <= 8) || (d >= 16 && d <= 22)')" 144
# in UTC it opens on the Saturday itself (the SAME date as the anchor) — what Renovate's UTC cron names
eq "in UTC every window opens on its own Saturday" "$(cnt '$4 ~ /^Sat / && substr($4, 5, 10) == $1')" 144
# both seasons. Summer time runs from the last Sunday of March to the last Sunday of October, and a
# window Sunday is never later than the 22nd: so the 14 windows of April–October are summer (21:00Z,
# +0300) and the 10 of November–March are winter (22:00Z, +0200) — 6 × 14 = 84 and 6 × 10 = 60.
eq "summer: 84 windows open Saturday 21:00Z (+0300)" "$(cnt '$4 ~ / 21:00$/ && $3 ~ / \+0300$/')" 84
eq "winter: 60 windows open Saturday 22:00Z (+0200)" "$(cnt '$4 ~ / 22:00$/ && $3 ~ / \+0200$/')" 60
eq "summer windows are exactly those of April–October" "$(cnt '{ m = substr($1, 6, 2) + 0 } ($3 ~ / \+0300$/) == (m >= 4 && m <= 10)')" 144
# release end and settle end on the WALL clock, same Sunday, same UTC offset as the opening: elapsed
# hours and wall-clock hours agree, i.e. no window contains a clock change
rh="$(printf '%02d:00' "$REL")"; sh_="$(printf '%02d:00' $((REL + SETTLE)))"
end_at() { awk -F'|' -v h="$1" -v c="$2" '{ split($3, o, " "); split($c, e, " ") } e[1] == "Sun" && e[2] == o[2] && e[3] == h && e[4] == o[4] { n++ } END { print n + 0 }' "$T/w.txt"; }   # <HH:MM> <column>
eq "release end is Sunday $rh local, the opening's own day and offset" "$(end_at "$rh" 5)" 144
eq "settle end is Sunday $sh_ local, the opening's own day and offset" "$(end_at "$sh_" 6)" 144
eq "(control) the ruled hours are 06:00 and 08:00" "$rh $sh_" "06:00 08:00"

# two windows are 14 or 21 days apart (anchor to anchor, in calendar days)
G="$(cut -f1 <<<"$W" | sed 's/$/ 12:00/' | date -u -f - +%s | awk 'NR > 1 { print ($1 - p) / 86400 } { p = $1 }')"
eq "143 gaps between 144 windows" "$(grep -c . <<<"$G")" 143
eq "every gap is 14 or 21 days" "$(sort -n <<<"$G" | uniq | tr '\n' ' ')" "14 21 "
# inside a month the 1st and 3rd Saturday are 14 days apart: 72 such gaps at least
[ "$(grep -c '^14$' <<<"$G")" -ge 72 ] && [ "$(grep -c '^21$' <<<"$G")" -ge 1 ] \
  && ok "gap counts: $(grep -c '^14$' <<<"$G") of 14 days, $(grep -c '^21$' <<<"$G") of 21 days" || no "gap counts" "$(sort -n <<<"$G" | uniq -c | tr '\n' ' ')"

# the clock changes themselves, FROM TZDATA: every day of 2027-01-01 … 2033-01-01 at noon UTC, its UTC
# offset in the zone; a change day is one whose offset differs from the day before
seq "$((Y27 + 43200))" 86400 "$((Y27 + 43200 + 2192 * 86400))" | sed 's/^/@/' | TZ="$TZN" date -f - '+%Y-%m-%d %a %-d %-m %z' \
  | awk 'NR > 1 && $5 != p { print } { p = $5 }' >"$T/dst.txt"
eq "tzdata: 12 clock changes in 2027–2032 (two a year)" "$(grep -c . "$T/dst.txt")" 12
eq "tzdata: every change is on a Sunday, day 25–31, of March or October" "$(awk '$2 == "Sun" && $3 >= 25 && $3 <= 31 && ($4 == 3 || $4 == 10) { n++ } END { print n + 0 }' "$T/dst.txt")" 12
eq "tzdata: the 2027 changes are Mar 28 and Oct 31 (the hand-derived fixtures above)" "$(awk '$1 ~ /^2027/ { printf "%s ", $1 }' "$T/dst.txt")" "2027-03-28 2027-10-31 "
# no window's Saturday or Sunday is a change day, and no change instant lies inside any window
eq "no window Saturday or Sunday is a clock-change day" \
  "$(awk -F'|' 'NR == FNR { split($0, a, " "); ch[a[1]] = 1; next } ($1 in ch) || (substr($3, 5, 10) in ch) { n++ } END { print n + 0 }' "$T/dst.txt" "$T/w.txt")" 0
# the nearest a change day comes to a window Sunday, in days (a change is day 25–31, a window Sunday ≤ 22)
near="$( { cut -d' ' -f1 "$T/dst.txt" | sed 's/$/ 12:00 c/'; cut -d'|' -f3 "$T/w.txt" | cut -d' ' -f2 | sed 's/$/ 12:00 w/'; } \
  | while read -r d t k; do printf '%s %s\n' "$(command date -u -d "$d $t" +%s)" "$k"; done \
  | awk '$2 == "c" { c[++nc] = $1 } $2 == "w" { w[++nw] = $1 } END { m = 1e9; for (i = 1; i <= nc; i++) for (j = 1; j <= nw; j++) { d = c[i] - w[j]; if (d < 0) d = -d; if (d < m) m = d } print m / 86400 }')"
[ "${near:-0}" -ge 3 ] 2>/dev/null && ok "the nearest clock change to any window Sunday is $near days away" || no "nearest clock change" "'$near' days"
# the two change weekends of EVERY year: the Saturday 22:30Z before each change (00:30 or 01:30 local on
# the change Sunday — the slot's own hours, had a window been there) is closed, and the next window
# opens later, on a Sunday at 00:00 local
n=0
while read -r d _; do
  t=$(( $(command date -u -d "$d 12:00" +%s) - 13 * 3600 - 1800 ))
  s="$(mgmt_window_state "$SPEC" "$t" | cut -f1)"; o="$(mgmt_window_next "$SPEC" "$t" | cut -f2)"
  [ "$s" = closed ] && [ -n "$o" ] && [ "$o" -gt "$t" ] && [ "$(TZ="$TZN" command date -d "@$o" '+%a %H:%M')" = "Sun 00:00" ] && n=$((n + 1))
done <"$T/dst.txt"
eq "all 12 change weekends: no window open, the next one opens Sunday 00:00 local" "$n" 12

# "in 9 of the 72 months the 1st Sunday comes before the 1st Saturday" — i.e. the month begins on a Sunday
m9="$(for y in 2027 2028 2029 2030 2031 2032; do for m in 01 02 03 04 05 06 07 08 09 10 11 12; do echo "$y-$m-01"; done; done | date -u -f - +%a | grep -c '^Sun$')"
eq "9 of the 72 months begin on a Sunday (the '1st Sunday' ambiguity)" "$m9" 9

# ── the Renovate-cron lint ────────────────────────────────────────────────────────────────────
# Fixtures in the shape of the class-6 lane (#5578: the three customManagers, the slot rule, the
# Talos lane's automergeSchedule). --now 2027-01-01 with 144 windows = the whole of 2027–2032.
rn() {  # <file> <schedule json> [<automergeSchedule json>] [<extra top-level jq>]
  jq -n --argjson s "$2" --argjson a "${3:-null}" '{
    packageRules: [
      {matchPackageNames: ["!siderolabs/talos", "!kubernetes/kubernetes", "!cilium/cilium"], schedule: ["before 4am"]},
      ({matchManagers: ["custom.regex"], matchPackageNames: ["siderolabs/talos", "kubernetes/kubernetes", "cilium/cilium"]} + (if $s == null then {} else {schedule: $s} end)),
      ({matchPackageNames: ["siderolabs/talos"], matchUpdateTypes: ["patch"], automerge: true} + (if $a == null then {} else {automergeSchedule: $a} end))
    ],
    customManagers: [{depNameTemplate: "siderolabs/talos"}, {depNameTemplate: "kubernetes/kubernetes"}, {depNameTemplate: "cilium/cilium"}, {depNameTemplate: "crossplane/crossplane"}]
  } '"${4:-}" >"$T/$1"
}
lint() {  # <name> <want rc> <file> <grep in output>
  local out lrc
  out="$(bash "$LINT" --renovate "$T/$3" --now "$Y27" --windows 144 2>&1)"; lrc=$?
  [ "$lrc" = "$2" ] && grep -q -- "$4" <<<"$out" && ok "lint: $1 (rc $2)" || no "lint: $1" "want rc $2 + '$4', got rc $lrc: $out"
}
SLOT='["* * 1-7 * 6", "* * 15-21 * 6"]'   # #5578's cron, verbatim
rn ok.json "$SLOT" "$SLOT"
lint "#5578's cron names exactly the 144 window Saturdays (schedule)" 0 ok.json 'packageRules\[1\]\.schedule .* names exactly the 144 window Saturdays 2027-01-02 … 2032-12-18'
lint "… and so does the Talos lane's automergeSchedule" 0 ok.json 'packageRules\[2\]\.automergeSchedule (siderolabs/talos) .* names exactly the 144'
rn one.json '["* * 1-7,15-21 * 6"]'
lint "the same days written as one cron pass" 0 one.json 'names exactly the 144'
rn seven.json '["* 0-5 1-7 * 6", "* * 15-21 1-12 7"]' '["* * 1-7 * 6", "* * 15-21 * 6"]'
lint "day-of-week 7 is Sunday, as 0 is: the 3rd SUNDAYS fail (hour and month fields read, not judged)" 1 seven.json '72 window Saturday(s) the cron does not name'
rn mut-814.json '["* * 8-14 * 6", "* * 15-21 * 6"]' "$SLOT"
lint "the 2nd Saturday instead of the 1st fails" 1 mut-814.json '72 window Saturday(s) the cron does not name: 2027-01-02'
lint "… and names the days that open no window" 1 mut-814.json '72 day(s) the cron names that open no window: 2027-01-09 (Saturday)'
rn mut-sun.json '["* * 1-7 * 0", "* * 15-21 * 6"]' "$SLOT"
lint "a Sunday cron fails" 1 mut-sun.json 'the cron names that open no window: 2027-01-03 (Sunday)'
rn mut-half.json '["* * 1-7 * 6"]' "$SLOT"
lint "only the 1st Saturday fails (72 windows unnamed, no extra day)" 1 mut-half.json '72 window Saturday(s) the cron does not name: 2027-01-16'
rn mut-every.json '["* * * * 6"]' "$SLOT"
lint "every Saturday fails" 1 mut-every.json 'day(s) the cron names that open no window: 2027-01-09 (Saturday)'
rn mut-am.json "$SLOT" '["* * 8-14 * 6"]'
lint "a wrong automergeSchedule fails on its own" 1 mut-am.json 'packageRules\[2\]\.automergeSchedule (siderolabs/talos) .* does not name'
rn mut-text.json '["before 4am on Saturday"]' "$SLOT"
lint "a text schedule is not read — a failure" 2 mut-text.json 'cannot read "before 4am on Saturday"'
rn mut-name.json '["* * 1-7 * SAT", "* * 15-21 * 6"]' "$SLOT"
lint "a named day is not read — a failure" 2 mut-name.json 'cannot read "\* \* 1-7 \* SAT"'
rn mut-none.json null "$SLOT"
lint "proposed, with no schedule on any rule that names it, fails" 1 mut-none.json 'Renovate proposes kubernetes/kubernetes .* no packageRule that names it carries a `schedule`'
rn mut-tz.json "$SLOT" "$SLOT" '| .timezone = "America/Los_Angeles"'
lint "another Renovate timezone is refused" 2 mut-tz.json "Renovate's timezone is 'America/Los_Angeles'"
jq -n '{packageRules: [{matchPackageNames: ["!siderolabs/talos"], schedule: ["before 4am"]}], customManagers: [{depNameTemplate: "crossplane/crossplane"}]}' >"$T/none.json"
lint "no substrate manager and no substrate schedule: ok, said plainly" 0 none.json 'no substrate schedule declared yet'
echo '{' >"$T/broken.json"
lint "an unreadable Renovate file is a failure" 2 broken.json 'not a readable JSON object'
out="$(bash "$LINT" --renovate "$T/ok.json" --policy "$T/bad.yaml" --now "$Y27" 2>&1)"; rc=$?   # bad.yaml: the last refused block above
[ "$rc" = 2 ] && grep -q 'substrate_window could not be read' <<<"$out" && ok "lint: an unreadable policy block is a failure (rc 2)" || no "lint: unreadable policy" "rc=$rc: $out"
# the committed pair, at the fixed instant: whatever .github/renovate-global.json says HERE must pass
out="$(bash "$LINT" --now "$Y27" --windows 144 2>&1)"; rc=$?
[ "$rc" = 0 ] && ok "lint: the committed .github/renovate-global.json against the committed policy — $(grep -c . <<<"$out") line(s): $(head -1 <<<"$out" | cut -c1-110)…" || no "lint: the committed pair" "rc=$rc: $out"

# ── an unknown top-level key breaks no reader of the policy ───────────────────────────────────
# The box's loops read this file from master on every tick. Their reads go through these functions;
# each must answer the same with the new block, without it, and with a key nobody knows.
_yq 'del(.substrate_window)' "$POL" >"$T/without.yaml"
_yq '.zz_unknown_future_key = {"a": [1, 2], "b": "c"}' "$POL" >"$T/unknown.yaml"
reads() {  # <policy> → every generic read, concatenated
  local p="$1" r
  printf 'tofu/main.tf\ntofu/provisioning/main.tf\ntofu/github/x.tf\ntofu/infisical/x.tf\ndocs/x.md\nmachines/machines.yaml\n' | mgmt_roots_touched "$p"; echo "rc=$?"
  for r in $(mgmt_policy_get "$p" '.roots | keys | .[]'); do
    echo "$r dir=$(mgmt_root_dir "$p" "$r") apply=$(mgmt_root_apply "$p" "$r") split=$(mgmt_root_split "$p" "$r") runner=$(mgmt_runner_live "$p" "$r")"
    printf 'helm_release.cilium\tupdate\nhelm_release.longhorn\tupdate\nkubernetes_config_map.x\tupdate\nproxmox_virtual_environment_vm.x\tupdate\n' | mgmt_apply_allowed "$p" "$r" whole; echo "rc=$?"
  done
  mgmt_helm_row "$p" main helm_release.cilium; echo "rc=$?"
  mgmt_policy_get "$p" '.router_test_vm.paths[]?, .deny_paths[]?, .deny_patterns[]?, .admit_shapes[]?, .admit_plan_shapes[]?, .foreign_roots[]?, .router_firmware.mode, (.apply_ansible | keys | .[])'; echo "rc=$?"
}
base="$(reads "$T/without.yaml" 2>&1)"
[ "$(grep -c . <<<"$base")" -ge 20 ] && ! grep -q 'rc=[1-9]' <<<"$base" && ok "(control) the generic reads return content ($(grep -c . <<<"$base") lines, every rc 0)" || no "(control) generic reads" "$base"
eq "readers: the same answers with substrate_window as without it" "$(reads "$POL" 2>&1)" "$base"
eq "readers: the same answers with a key nobody knows" "$(reads "$T/unknown.yaml" 2>&1)" "$base"

echo "mgmt-window-test: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
