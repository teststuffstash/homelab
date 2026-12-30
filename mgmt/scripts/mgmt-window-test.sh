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
# #5593's review: an underscore in the AREA. glibc reads `Europe_x/Tallinn` as UTC and prints only the
# area's leading letters ("Europe") as the abbreviation, which is not the area — so the "the
# abbreviation is the area" control passed it as resolved. An area is letters only.
bad "tz with an underscore in the area (read as UTC by glibc)" '.substrate_window.tz = "Europe_x/Tallinn"'
eq "(control) glibc reads that zone as UTC, abbreviation 'Europe'" "$(TZ=Europe_x/Tallinn date -d @0 '+%Z %z')" "Europe +0000"
_mgmt_window_tz_ok "Europe_x/Tallinn" && no "tz_ok refuses an underscore in the area" "passed" || ok "tz_ok refuses an underscore in the area"
_mgmt_window_tz_ok "America/Argentina/Buenos_Aires" && ok "tz_ok still takes an underscore after the area (America/Argentina/Buenos_Aires)" || no "tz_ok: underscore after the area" "refused"
got="$(mgmt_window_list "Europe_x/Tallinn${TAB}1,3${TAB}24:00${TAB}6${TAB}2" 1798761600 1 2>/dev/null)"; rc=$?
[ "$rc" = 1 ] && [ -z "$got" ] && ok "list refuses that zone too" || no "list refuses Europe_x/Tallinn" "rc=$rc out='$got'"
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
    customManagers: [("siderolabs/talos", "kubernetes/kubernetes", "cilium/cilium") as $d | {customType: "regex", datasourceTemplate: "github-releases", depNameTemplate: $d}]
      + [{customType: "regex", datasourceTemplate: "docker", depNameTemplate: "crossplane/crossplane"}]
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

# ── a schedule that reaches a substrate dependency WITHOUT naming it (#5593's review) ─────────────
# Renovate merges every matching rule in order, a later one overriding an earlier one's option, and
# within a rule every `match…` field must match (its docs, `packageRules`). So the slot rule above is
# overridden by any later rule that matches a substrate dependency through another matcher and sets
# `schedule` or `automergeSchedule`. Each rule below is APPENDED to the passing file (so it is the
# later one), and carries a schedule that is not the window's. `later <name> <rc> <rule json> <grep>`.
later() {
  rn "later.json" "$SLOT" "$SLOT" "| .packageRules += [$3]"
  lint "$1" "$2" later.json "$4"
}
ANYDAY='["* * * * *"]'
later "a later rule by manager alone (matchManagers custom.regex) is judged, and fails" 1 "{matchManagers: [\"custom.regex\"], schedule: $ANYDAY}" \
  'packageRules\[3\]\.schedule (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) .* does not name'
later "… and the output says why a rule that names nothing is judged" 1 "{matchManagers: [\"custom.regex\"], schedule: $ANYDAY}" \
  'does not name cilium/cilium,kubernetes/kubernetes,siderolabs/talos, and nothing in it shows it cannot match'
later "the old manager name (regex) is read as the same manager" 1 "{matchManagers: [\"regex\"], schedule: $ANYDAY}" 'packageRules\[3\]\.schedule .* does not name'
later "a later rule by datasource is judged (automergeSchedule)" 1 "{matchDatasources: [\"github-releases\"], automergeSchedule: $ANYDAY}" \
  'packageRules\[3\]\.automergeSchedule (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) .* does not name'
later "a later rule by matchDepNames is judged — and a text schedule there cannot be read" 2 '{matchDepNames: ["siderolabs/talos"], schedule: ["every weekend"]}' \
  'packageRules\[3\]\.schedule (siderolabs/talos): cannot read "every weekend"'
later "a catch-all by update type (no matcher the lint can decide) is judged" 1 "{matchUpdateTypes: [\"patch\"], automergeSchedule: $ANYDAY}" \
  'packageRules\[3\]\.automergeSchedule (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) .* does not name'
later "a glob in matchPackageNames excludes nothing" 1 "{matchPackageNames: [\"siderolabs/**\"], schedule: $ANYDAY}" 'packageRules\[3\]\.schedule .* does not name'
later "a regex in matchPackageNames excludes nothing" 1 "{matchPackageNames: [\"/talos/\"], schedule: $ANYDAY}" 'packageRules\[3\]\.schedule .* does not name'
later "a negated pattern excludes nothing either" 1 "{matchPackageNames: [\"!ghcr.io/**\"], schedule: $ANYDAY}" 'packageRules\[3\]\.schedule .* does not name'
later "excluding only two of the three leaves the third judged" 1 "{matchPackageNames: [\"!siderolabs/talos\", \"!cilium/cilium\"], schedule: $ANYDAY}" \
  'packageRules\[3\]\.schedule (kubernetes/kubernetes) .* does not name'
later "a file matcher beside a manager that matches is judged" 1 "{matchManagers: [\"custom.regex\"], matchFileNames: [\"tofu/**\"], schedule: $ANYDAY}" 'packageRules\[3\]\.schedule .* does not name'
# … and a later rule that reaches them but names the window's own days passes: the slot is not overridden
later "a later rule that may match them and names the window's days passes" 0 "{matchManagers: [\"custom.regex\"], schedule: $SLOT}" \
  'packageRules\[3\]\.schedule (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) .* names exactly the 144'
# NOT judged — shown unable to match any proposed substrate dependency, so any schedule is theirs to choose:
notj() { rn "later.json" "$SLOT" "$SLOT" "| .packageRules += [$2]"; out="$(bash "$LINT" --renovate "$T/later.json" --now "$Y27" --windows 144 2>&1)"; rc=$?
  [ "$rc" = 0 ] && ! grep -q 'packageRules\[3\]' <<<"$out" && ok "lint: not judged — $1" || no "lint: not judged — $1" "rc=$rc: $out"; }
notj "another manager"                     '{matchManagers: ["argocd", "terraform"], schedule: ["before 4am"]}'
notj "another datasource"                  '{matchDatasources: ["docker", "helm"], schedule: ["before 4am"]}'
notj "other packages, named outright"      '{matchPackageNames: ["crossplane/crossplane"], schedule: ["before 4am"]}'
notj "all three excluded by name"          '{matchDepNames: ["!siderolabs/talos", "!kubernetes/kubernetes", "!cilium/cilium"], schedule: ["before 4am"]}'
notj "all three excluded, another case (Renovate compares case-insensitively)" '{matchPackageNames: ["!Siderolabs/Talos", "!kubernetes/kubernetes", "!cilium/cilium"], schedule: ["before 4am"]}'
notj "the custom manager excluded"         '{matchManagers: ["!custom.regex"], schedule: ["before 4am"]}'
notj "one deciding matcher is enough beside others" '{matchManagers: ["argocd"], matchUpdateTypes: ["patch"], matchFileNames: ["**"], schedule: ["before 4am"]}'
notj "a rule that reaches them but sets no schedule" '{matchManagers: ["custom.regex"], automerge: false, minimumReleaseAge: "9 days"}'
# NESTED schedules (the review of #5596): Renovate reads `schedule` inside an update-type block —
# `patch: {schedule: […]}` — of a rule or of the top level, and it overrides the slot exactly as the
# rule's own key does. Every `schedule` / `automergeSchedule` at any depth is judged.
later "a schedule nested in a rule's patch block is judged" 1 "{matchManagers: [\"custom.regex\"], patch: {schedule: $ANYDAY}}" \
  'packageRules\[3\]\.patch\.schedule (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) .* does not name'
later "… a nested automergeSchedule too, in a rule that NAMES the dependency" 1 "{matchPackageNames: [\"siderolabs/talos\"], minor: {automergeSchedule: $ANYDAY}}" \
  'packageRules\[3\]\.minor\.automergeSchedule (siderolabs/talos) .* does not name'
later "… at any depth" 2 '{matchUpdateTypes: ["patch"], major: {pin: {schedule: ["on friday"]}}}' 'packageRules\[3\]\.major\.pin\.schedule .*: cannot read "on friday"'
later "a nested schedule that names the window's days passes" 0 "{matchManagers: [\"custom.regex\"], patch: {schedule: $SLOT}}" 'packageRules\[3\]\.patch\.schedule .* names exactly the 144'
later "an explicit null schedule (a reset to any time) on a rule that can match is judged" 2 '{matchManagers: ["custom.regex"], schedule: null}' 'packageRules\[3\]\.schedule .* is not a non-empty list of strings'
notj "a nested schedule in a rule shown unable to match" '{matchManagers: ["argocd"], patch: {schedule: ["before 4am"]}}'
# a nested schedule does not COVER: the slot rule's own `schedule` moved into its patch block leaves minors unscheduled
rn cover.json null "$SLOT" "| .packageRules[1].patch = {schedule: $SLOT}"
lint "a slot rule whose schedule sits only in its patch block covers nothing" 1 cover.json 'Renovate proposes siderolabs/talos .* no packageRule that names it carries a `schedule` for every update of it'
# a preset inside a rule that can match is not readable — and can carry a schedule
later "a preset inside a rule that can match a substrate dependency fails, whatever it names" 2 '{matchManagers: ["custom.regex"], extends: ["schedule:weekends"]}' \
  'packageRules\[3\]\.extends (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) \["schedule:weekends"\]: a preset is not read'
later "… a preset with another name too" 2 '{matchDatasources: ["github-releases"], extends: [":automergePatch"]}' 'packageRules\[3\]\.extends .* a preset is not read'
notj "a preset in a rule shown unable to match" '{matchManagers: ["argocd"], extends: ["schedule:weekends"]}'
# … at any depth, as a schedule is (the second review of #5596: a preset nested in a rule's patch block passed)
later "a preset nested in a rule's patch block fails too" 2 '{matchManagers: ["custom.regex"], patch: {extends: ["schedule:weekends"]}}' \
  'packageRules\[3\]\.patch\.extends (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) \["schedule:weekends"\]: a preset is not read'
later "… whatever it names, at any depth" 2 '{matchUpdateTypes: ["minor"], minor: {pin: {extends: [":automergeMinor"]}}}' 'packageRules\[3\]\.minor\.pin\.extends .* a preset is not read'
notj "a nested preset in a rule shown unable to match" '{matchManagers: ["argocd"], patch: {extends: ["schedule:weekends"]}}'
# the top level matches everything
rn top.json "$SLOT" "$SLOT" "| .patch = {automergeSchedule: $ANYDAY}"
lint "a schedule nested in a top-level patch block is judged" 1 top.json 'the top-level `patch.automergeSchedule` (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) .* does not name'
rn top.json "$SLOT" "$SLOT" '| .regex = {schedule: ["before 4am"]}'
lint "… and one in any other top-level block (a manager block)" 2 top.json 'the top-level `regex.schedule` .*: cannot read "before 4am"'
rn top.json "$SLOT" "$SLOT" '| .extends = ["config:recommended", "schedule:nonOfficeHours"]'
lint "a top-level schedule: preset fails while a substrate dependency is proposed" 2 top.json 'the top-level `extends` (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) \["schedule:nonOfficeHours"\]: a preset is not read'
rn top.json "$SLOT" "$SLOT" '| .patch = {extends: [":automergePatch", "schedule:weekends"]}'
lint "a schedule: preset nested in a top-level block fails too" 2 top.json 'the top-level `patch.extends` (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) \["schedule:weekends"\]: a preset is not read'
rn top.json "$SLOT" "$SLOT" '| .extends = ["config:recommended"] | .patch = {extends: [":automergePatch"]} | .lockFileMaintenance = {schedule: ["before 4am on monday"], extends: ["schedule:weekly"]}'
lint "the presets named today, another nested preset and a lockFileMaintenance block are not judged" 0 top.json 'packageRules\[1\]\.schedule .* names exactly the 144'
out="$(bash "$LINT" --renovate "$T/top.json" --now "$Y27" --windows 144 2>&1)"; grep -q 'top-level' <<<"$out" && no "lint: nothing top-level is judged in that file" "$out" || ok "lint: nothing top-level is judged in that file"
rn top.json "$SLOT" "$SLOT" "| .schedule = $ANYDAY"
lint "a top-level schedule is judged" 1 top.json 'the top-level `schedule` (cilium/cilium,kubernetes/kubernetes,siderolabs/talos) .* does not name'
rn top.json "$SLOT" "$SLOT" '| .automergeSchedule = ["before 4am"]'
lint "a top-level automergeSchedule is judged" 2 top.json 'the top-level `automergeSchedule` (cilium/cilium,kubernetes/kubernetes,siderolabs/talos): cannot read "before 4am"'
jq -n '{schedule: ["before 4am"], packageRules: [], customManagers: [{customType: "regex", depNameTemplate: "crossplane/crossplane"}]}' >"$T/top-none.json"
lint "a top-level schedule with no substrate dependency proposed is nobody's" 0 top-none.json 'no substrate schedule declared yet'
# the COVERING rule must match every update of the dependency it names
rn cover.json "$SLOT" "$SLOT" '| .packageRules[1].matchUpdateTypes = ["patch"]'
lint "a slot rule narrowed to patch updates covers nothing: minors would be proposed on any day" 1 cover.json 'Renovate proposes siderolabs/talos .* no packageRule that names it carries a `schedule` for every update of it'
rn cover.json "$SLOT" "$SLOT" '| .packageRules[1].matchManagers = ["argocd"]'
lint "a slot rule on another manager covers nothing" 1 cover.json 'Renovate proposes cilium/cilium .* no packageRule that names it carries a `schedule`'
rn cover.json "$SLOT" "$SLOT" '| .customManagers |= map(del(.customType))'
lint "a manager the lint cannot name is not shown to be matched: not covered" 1 cover.json 'Renovate proposes kubernetes/kubernetes .* no packageRule that names it carries a `schedule`'
rn cover.json "$SLOT" "$SLOT" '| del(.packageRules[1].matchManagers)'
lint "a slot rule with matchPackageNames alone covers" 0 cover.json 'packageRules\[1\]\.schedule .* names exactly the 144'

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

# ── the shadow status, the hold ledger and the metrics (build order 3) — the pure half ────────
# The real sentinel runs them end to end in mgmt-sentinel-test.sh; here each function alone, over
# hand-written rows in mgmt_substrate_change's format. Expected values from the contract: §MB6 "The
# status contract" (the held row's wording: `talos 1.14.8→1.14.9 · … · opens Sun 01-03 00:00`,
# `kubernetes 1.36.1→1.36.8 · attended: a person releases`, `2 components · attended: …`) and build
# order row 3 (` · would hold: talos patch, opens …`).
R_TALOS="held${TAB}talos${TAB}1.14.8${TAB}1.14.9${TAB}patch${TAB}${TAB}14"$'\n'"pr${TAB}patch${TAB}${TAB}talos 1.14.8→1.14.9"
R_K8S="held${TAB}kubernetes${TAB}1.36.1${TAB}1.36.8${TAB}attended${TAB}a patch, but no unattended box path${TAB}"$'\n'"pr${TAB}attended${TAB}kubernetes: a patch, but no unattended box path${TAB}kubernetes 1.36.1→1.36.8"
R_TWO="held${TAB}kubernetes${TAB}1.36.1${TAB}1.36.8${TAB}attended${TAB}x${TAB}"$'\n'"held${TAB}talos${TAB}1.14.8${TAB}1.14.9${TAB}patch${TAB}${TAB}14"$'\n'"master${TAB}cilium${TAB}1.20.6"$'\n'"pr${TAB}attended${TAB}2 components — one release is one component${TAB}kubernetes 1.36.1→1.36.8 + talos 1.14.8→1.14.9"
R_TT="held${TAB}talos${TAB}1.14.8${TAB}1.14.9${TAB}patch${TAB}${TAB}13"$'\n'"held${TAB}talos${TAB}1.14.8${TAB}1.14.10${TAB}patch${TAB}${TAB}1"$'\n'"pr${TAB}patch${TAB}${TAB}talos 1.14.8→1.14.10 + talos 1.14.8→1.14.9"
H_TALOS="$(printf '%s\n' "$R_TALOS" | mgmt_substrate_hold)"
eq "hold: one Talos patch" "$H_TALOS" "patch${TAB}talos${TAB}talos 1.14.8→1.14.9${TAB}talos 1.14.8→1.14.9${TAB}"
H_K8S="$(printf '%s\n' "$R_K8S" | mgmt_substrate_hold)"
eq "hold: Kubernetes, attended, the reason last" "$H_K8S" "attended${TAB}kubernetes${TAB}kubernetes 1.36.1→1.36.8${TAB}kubernetes 1.36.1→1.36.8${TAB}kubernetes: a patch, but no unattended box path"
H_TWO="$(printf '%s\n' "$R_TWO" | mgmt_substrate_hold)"
eq "hold: two components — the label is the sorted set, master's own move is not held" "$H_TWO" "attended${TAB}kubernetes+talos${TAB}2 components${TAB}kubernetes 1.36.1→1.36.8 + talos 1.14.8→1.14.9${TAB}2 components — one release is one component"
eq "hold: two Talos changes are one component" "$(printf '%s\n' "$R_TT" | mgmt_substrate_hold | cut -f1-3)" "patch${TAB}talos${TAB}talos 2 changes"
got="$(printf 'master\ttalos\t1.14.9\n' | mgmt_substrate_hold)"; rc=$?
[ "$rc" = 0 ] && [ -z "$got" ] && ok "hold: only master's own move → nothing held" || no "hold: master only" "rc=$rc out='$got'"
got="$(mgmt_substrate_hold </dev/null)"; rc=$?
[ "$rc" = 0 ] && [ -z "$got" ] && ok "hold: no lines → nothing held" || no "hold: empty" "rc=$rc out='$got'"
hbad() {  # <name> <rows> — refused: rc 1, nothing printed
  local got hrc; got="$(printf '%s\n' "$2" | mgmt_substrate_hold)"; hrc=$?
  [ "$hrc" = 1 ] && [ -z "$got" ] && ok "hold refused: $1" || no "hold refused: $1" "rc=$hrc out='$got'"
}
hbad "a held line with no pr line" "held${TAB}talos${TAB}1.14.8${TAB}1.14.9${TAB}patch${TAB}${TAB}14"
hbad "a version that is not a plain token" "held${TAB}talos${TAB}1.14.8${TAB}1.14.9 <b>${TAB}patch${TAB}${TAB}14"$'\n'"pr${TAB}patch${TAB}${TAB}k"
hbad "an unknown component" "held${TAB}etcd${TAB}1${TAB}2${TAB}patch${TAB}${TAB}"$'\n'"pr${TAB}patch${TAB}${TAB}k"
hbad "a class that is neither patch nor attended" "held${TAB}talos${TAB}1.14.8${TAB}1.14.9${TAB}patch${TAB}${TAB}14"$'\n'"pr${TAB}maybe${TAB}${TAB}k"
hbad "a line of another kind" "held${TAB}talos${TAB}1.14.8${TAB}1.14.9${TAB}patch${TAB}${TAB}14"$'\n'"pr${TAB}patch${TAB}${TAB}k"$'\n'"oops"

# the suffixes. Monday 2026-12-28 00:00Z = 1798761600 − 4·86400 = 1798416000: closed, the next window is
# window 1 above — Sun Jan 3 00:00 Tallinn. §MB6's own example reads "opens Sun 01-03 00:00".
NOW0=$((Y27 - 4 * 86400))
eq "suffixes: a patch, closed — the next opening on the window's own wall clock" "$(mgmt_substrate_shadow_suffixes "$H_TALOS" "$SPEC" "$NOW0")" \
  " · would hold: talos 1.14.8→1.14.9, opens Sun 01-03 00:00"$'\n'" · would hold: talos patch, opens 01-03"$'\n'" · would hold"
eq "suffixes: the ambient TZ changes nothing" "$(export TZ=America/Los_Angeles; mgmt_substrate_shadow_suffixes "$H_TALOS" "$SPEC" "$NOW0" | head -1)" " · would hold: talos 1.14.8→1.14.9, opens Sun 01-03 00:00"
# O1 + 1 h: the window's release hours are open — until R1, Sun Jan 3 06:00 Tallinn. An instant, never
# "now": the status is posted once per head and read days later.
eq "suffixes: a patch while the window is open names the end of its release hours" "$(mgmt_substrate_shadow_suffixes "$H_TALOS" "$SPEC" $((O1 + 3600)) | head -2)" \
  " · would hold: talos 1.14.8→1.14.9, open until Sun 01-03 06:00"$'\n'" · would hold: talos patch, open until 06:00"
eq "suffixes: no form says 'now'" "$(for t in "$NOW0" $((O1 + 3600)) $((R1 + 3600)); do mgmt_substrate_shadow_suffixes "$H_TALOS" "$SPEC" "$t"; mgmt_substrate_shadow_suffixes "$H_K8S" "$SPEC" "$t"; done | grep -c 'now')" 0
# R1 + 1 h: settle (release hours over) — nothing is released in it, so the NEXT window: Jan 16's, Sun Jan 17
eq "suffixes: a patch in the settle hours names the next window, not this one" "$(mgmt_substrate_shadow_suffixes "$H_TALOS" "$SPEC" $((R1 + 3600)) | head -1)" \
  " · would hold: talos 1.14.8→1.14.9, opens Sun 01-17 00:00"
eq "suffixes: a patch with no readable calendar still says it would hold" "$(mgmt_substrate_shadow_suffixes "$H_TALOS" "" "$NOW0" | head -2)" \
  " · would hold: talos 1.14.8→1.14.9, opens ?"$'\n'" · would hold: talos patch, opens ?"
eq "suffixes: attended — a person, no clock" "$(mgmt_substrate_shadow_suffixes "$H_K8S" "$SPEC" "$NOW0")" \
  " · would hold: kubernetes 1.36.1→1.36.8, attended: a person releases"$'\n'" · would hold: kubernetes, attended"$'\n'" · would hold"
eq "suffixes: two components" "$(mgmt_substrate_shadow_suffixes "$H_TWO" "$SPEC" "$NOW0" | head -2)" \
  " · would hold: 2 components, attended: a person releases"$'\n'" · would hold: 2 components, attended"
got="$(mgmt_substrate_shadow_suffixes "" "$SPEC" "$NOW0")"; rc=$?
[ "$rc" = 1 ] && [ -z "$got" ] && ok "suffixes: an empty hold line is refused" || no "suffixes: empty hold" "rc=$rc out='$got'"

# the fit: bytes, not characters. MGMT_STATUS_DESC_MAX is mgmt_post_status's own cut (130).
eq "(control) the cut is 130 bytes" "$MGMT_STATUS_DESC_MAX" 130
bytes() { local LC_ALL=C; printf '%s' "${#1}"; }
SFX="$(mgmt_substrate_shadow_suffixes "$H_TALOS" "$SPEC" "$NOW0")"
# full = 16 (" · would hold: ", the dot is 2 bytes) + 21 ("talos 1.14.8→1.14.9", the arrow is 3) + 23 = 60; short = 16 + 11 + 13 = 40; least = 14
eq "(control) the three candidates are 60, 40 and 14 bytes" "$(while IFS= read -r l; do bytes "$l"; echo; done <<<"$SFX" | tr '\n' ' ')" "60 40 14 "
fit() { printf '%s\n' "$SFX" | mgmt_desc_fit "$1"; }
pad() { printf '%*s' "$1" '' | tr ' ' x; }
eq "fit: 70 bytes so far → the full suffix (70 + 60 = 130, the last byte that fits)" "$(fit "$(pad 70)")" " · would hold: talos 1.14.8→1.14.9, opens Sun 01-03 00:00"
eq "fit: 71 → the short one" "$(fit "$(pad 71)")" " · would hold: talos patch, opens 01-03"
eq "fit: 90 → still the short one (90 + 40 = 130)" "$(fit "$(pad 90)")" " · would hold: talos patch, opens 01-03"
eq "fit: 91 → the least" "$(fit "$(pad 91)")" " · would hold"
eq "fit: 116 → the least (116 + 14 = 130)" "$(fit "$(pad 116)")" " · would hold"
eq "fit: 117 → nothing: a suffix is never cut" "$(fit "$(pad 117)")" ""
eq "fit: a description already over the cut → nothing" "$(fit "$(pad 200)")" ""
# multi-byte characters in the description count as bytes: 23 arrows = 69 bytes + 1 = 70 → full; 24 arrows = 72 → short
eq "fit: the description's own multi-byte characters are counted in bytes" "$(fit "$(printf '→%.0s' $(seq 23))x")|$(fit "$(printf '→%.0s' $(seq 24))")" \
  " · would hold: talos 1.14.8→1.14.9, opens Sun 01-03 00:00| · would hold: talos patch, opens 01-03"
# and what mgmt_post_status then cuts is nothing: the fitted description survives `head -c 130` whole
d="$(pad 90)$(fit "$(pad 90)")"; eq "fit: the fitted description is what the status cut leaves" "$(head -c "$MGMT_STATUS_DESC_MAX" <<<"$d")" "$d"

# the ledger
L="$T/ledger/held.json"; mkdir -p "$T/ledger"
printf '%s\n' "$R_TALOS" >"$T/r-talos"; printf '%s\n' "$R_K8S" >"$T/r-k8s"; printf '%s\n' "$R_TWO" >"$T/r-two"; : >"$T/r-none"
led() { jq -cS "$1" "$L"; }
mgmt_substrate_ledger_judge "$L" 101 aaaa "$NOW0" "$T/r-none"; rc=$?
[ "$rc" = 0 ] && [ ! -e "$L" ] && ok "ledger: nothing held and no ledger → no file is made" || no "ledger: nothing held" "rc=$rc"
mgmt_substrate_ledger_judge "$L" 101 aaaa "$NOW0" "$T/r-talos"; rc=$?
eq "ledger: a first hold (rc)" "$rc" 0
eq "ledger: … is an entry under its key, would-hold since now" "$(led '.')" \
  "{\"held\":{\"talos 1.14.8→1.14.9\":{\"changes\":[{\"component\":\"talos\",\"from\":\"1.14.8\",\"nodes\":14,\"to\":\"1.14.9\"}],\"components\":\"talos\",\"prs\":{\"101\":{\"class\":\"patch\",\"head\":\"aaaa\",\"seen\":$NOW0,\"since\":$NOW0,\"state\":\"would-hold\",\"why\":\"\"}},\"since\":$NOW0,\"what\":\"talos 1.14.8→1.14.9\"}},\"version\":1}"
# a rebase: a new head of the same key an hour later keeps `since`, moves `head` and `seen`
mgmt_substrate_ledger_judge "$L" 101 bbbb $((NOW0 + 3600)) "$T/r-talos"
eq "ledger: a new head of the same key keeps its since" "$(led '.held["talos 1.14.8→1.14.9"].prs["101"]')" "{\"class\":\"patch\",\"head\":\"bbbb\",\"seen\":$((NOW0 + 3600)),\"since\":$NOW0,\"state\":\"would-hold\",\"why\":\"\"}"
# a second PR with the same key: its own since, the key's since stays the first
mgmt_substrate_ledger_judge "$L" 102 cccc $((NOW0 + 7200)) "$T/r-talos"
eq "ledger: a second PR under the same key has its own since" "$(led '.held["talos 1.14.8→1.14.9"] | [.since, .prs["101"].since, .prs["102"].since]')" "[$NOW0,$NOW0,$((NOW0 + 7200))]"
# the class is the PR's, not the key's: the same bump on a PR whose plan the box would refuse is attended
sed "s/^pr${TAB}patch${TAB}/pr${TAB}attended${TAB}the box would not apply this plan whole/" "$T/r-talos" >"$T/r-talos-att"
mgmt_substrate_ledger_judge "$L" 105 abab $((NOW0 + 8000)) "$T/r-talos-att"
eq "ledger: one key, two PRs, two classes" "$(led '.held["talos 1.14.8→1.14.9"].prs | map_values(.class)')" '{"101":"patch","102":"patch","105":"attended"}'
printf '101\n102\n' | mgmt_substrate_ledger_sweep "$L" >/dev/null
# a changed target: PR 101 now holds two components — a new key, a fresh since; it leaves the old key
mgmt_substrate_ledger_judge "$L" 101 dddd $((NOW0 + 9000)) "$T/r-two"
eq "ledger: a changed target is a new key and starts again; the old key keeps the other PR" "$(led '[.held | to_entries[] | {k: .key, c: (.value.prs | map(.class) | unique | join(",")), l: .value.components, p: (.value.prs | map_values(.since))}] | sort_by(.k)')" \
  "[{\"c\":\"attended\",\"k\":\"kubernetes 1.36.1→1.36.8 + talos 1.14.8→1.14.9\",\"l\":\"kubernetes+talos\",\"p\":{\"101\":$((NOW0 + 9000))}},{\"c\":\"patch\",\"k\":\"talos 1.14.8→1.14.9\",\"l\":\"talos\",\"p\":{\"102\":$((NOW0 + 7200))}}]"
# a head that holds nothing any more ends the PR's entry; a key with no PR left is dropped
mgmt_substrate_ledger_judge "$L" 101 eeee $((NOW0 + 9100)) "$T/r-none"
eq "ledger: a head that holds nothing ends its entry" "$(led '.held | keys')" '["talos 1.14.8→1.14.9"]'
# unknown fields pass through every write (what the later build steps add)
jq -c '.admitted = {"x": 1} | .held["talos 1.14.8→1.14.9"].prs["102"].release = {"until": 5}' "$L" >"$T/l.tmp" && mv "$T/l.tmp" "$L"
mgmt_substrate_ledger_judge "$L" 103 ffff $((NOW0 + 9200)) "$T/r-k8s"
eq "ledger: fields this step does not know survive a write" "$(led '[.admitted, .held["talos 1.14.8→1.14.9"].prs["102"].release]')" '[{"x":1},{"until":5}]'
# the sweep: 102 is no longer open (merged or closed), 103 is
ended="$(printf '103\n999\n' | mgmt_substrate_ledger_sweep "$L")"; rc=$?
eq "ledger sweep: a PR that is no longer open ends, and is named" "$rc|$ended" "0|102${TAB}talos 1.14.8→1.14.9${TAB}$((NOW0 + 7200))"
eq "ledger sweep: the open PR's entry stays" "$(led '.held | map_values(.prs | keys)')" '{"kubernetes 1.36.1→1.36.8":["103"]}'
ended="$(printf '103\n' | mgmt_substrate_ledger_sweep "$L")"
eq "ledger sweep: nothing to end → nothing printed" "$ended" ""
# refused inputs write nothing
cp "$L" "$T/l.before"
printf 'held\ttalos\t1\t2 <b>\tpatch\t\t1\npr\tpatch\t\tk\n' >"$T/r-bad"
mgmt_substrate_ledger_judge "$L" 103 abcd "$NOW0" "$T/r-bad"; rc=$?
[ "$rc" = 1 ] && cmp -s "$L" "$T/l.before" && ok "ledger: unusable rows → rc 1, the ledger untouched" || no "ledger: unusable rows" "rc=$rc"
mgmt_substrate_ledger_judge "$L" "10;3" abcd "$NOW0" "$T/r-k8s"; rc=$?
[ "$rc" = 1 ] && cmp -s "$L" "$T/l.before" && ok "ledger: a PR number that is not a number → rc 1, untouched" || no "ledger: bad pr" "rc=$rc"
# a corrupt ledger is set aside and an empty one starts — the write that found it still lands
for c in '{' '[]' '{"version":2,"held":{}}' '{"version":1,"held":{"k":{"since":1,"components":"talos","prs":{"x; rm":{"since":1,"class":"patch"}}}}}' \
         '{"version":1,"held":{"k":{"since":1,"components":"talos","prs":{"7":{"since":1,"class":"x\"} 1"}}}}}' \
         '{"version":1,"held":{"k":{"since":1,"components":"ta\"los","prs":{}}}}'; do
  printf '%s\n' "$c" >"$L"; rm -f "$L.corrupt"
  mgmt_substrate_ledger_judge "$L" 104 abcd "$NOW0" "$T/r-talos" 2>"$T/l.err"; rc=$?
  [ "$rc" = 0 ] && [ "$(cat "$L.corrupt" 2>/dev/null)" = "$c" ] && [ "$(led '.held | keys')" = '["talos 1.14.8→1.14.9"]' ] && grep -q 'set aside' "$T/l.err" \
    && ok "ledger: a corrupt file is set aside, an empty one starts — $(cut -c1-30 <<<"$c")" || no "ledger: corrupt '$c'" "rc=$rc $(cat "$T/l.err") $(cat "$L")"
done
# an unwritable place: rc 1, nothing else
mgmt_substrate_ledger_judge "$T/no-such-dir/held.json" 104 abcd "$NOW0" "$T/r-talos" 2>/dev/null; rc=$?
eq "ledger: an unwritable ledger → rc 1" "$rc" 1

# the metrics. A fresh ledger: PR 201 a Talos patch since NOW0, PR 202 Kubernetes (attended) an hour later.
rm -f "$L" "$L.corrupt"
mgmt_substrate_ledger_judge "$L" 201 aaaa "$NOW0" "$T/r-talos"; mgmt_substrate_ledger_judge "$L" 202 bbbb $((NOW0 + 3600)) "$T/r-k8s"
# At NOW0 the last CLOSED window is the one of Dec 19 (window 1 − 14 days): opened O1 − 14·86400 =
# 1797717600, closed (settle end, +8 h) 1797746400; the next opens at O1.
LO=$((O1 - 14 * 86400)); LC=$((LO + 28800))
prom="$(mgmt_substrate_window_prom "$L" "$SPEC" "$NOW0" | grep -v '^#')"
eq "prom: the calendar, the mode and the held PRs" "$prom" "mgmt_substrate_window_updated_timestamp_seconds $NOW0
mgmt_substrate_window_readable 1
mgmt_substrate_window_mode{mode=\"shadow\"} 1
mgmt_substrate_window_next_open_timestamp_seconds $O1
mgmt_substrate_window_last_open_timestamp_seconds $LO
mgmt_substrate_window_last_close_timestamp_seconds $LC
mgmt_substrate_window_ledger_readable 1
mgmt_substrate_window_held{class=\"patch\"} 1
mgmt_substrate_window_held{class=\"attended\"} 1
mgmt_substrate_window_held_since_timestamp_seconds{pr=\"201\",component=\"talos\",class=\"patch\"} $NOW0
mgmt_substrate_window_held_since_timestamp_seconds{pr=\"202\",component=\"kubernetes\",class=\"attended\"} $((NOW0 + 3600))"
eq "prom: every series has its HELP and TYPE" "$(mgmt_substrate_window_prom "$L" "$SPEC" "$NOW0" | grep -c '^# TYPE mgmt_substrate_window_[a-z_]* gauge$')" 9
# the last window flips at its CLOSE (the settle end), not at its opening or at the end of releases:
# one second before window 1's settle end the last closed window is still December's
eq "prom: the last window is the last CLOSED one — a second before window 1 closes" "$(mgmt_substrate_window_prom "$L" "$SPEC" $((S1 - 1)) | grep '^mgmt_substrate_window_last_')" \
  "mgmt_substrate_window_last_open_timestamp_seconds $LO"$'\n'"mgmt_substrate_window_last_close_timestamp_seconds $LC"
eq "prom: … and at its close it is window 1, the next is window 2" "$(mgmt_substrate_window_prom "$L" "$SPEC" "$S1" | grep '^mgmt_substrate_window_\(last\|next\)_')" \
  "mgmt_substrate_window_next_open_timestamp_seconds $O2"$'\n'"mgmt_substrate_window_last_open_timestamp_seconds $O1"$'\n'"mgmt_substrate_window_last_close_timestamp_seconds $S1"
eq "prom: while window 1 is open the next opening is window 2's" "$(mgmt_substrate_window_prom "$L" "$SPEC" $((O1 + 60)) | grep '^mgmt_substrate_window_next_')" "mgmt_substrate_window_next_open_timestamp_seconds $O2"
# unknown is no series: no calendar → readable 0 and no window series; the held series stay
eq "prom: no calendar → readable 0, no window series, the held ones stay" "$(mgmt_substrate_window_prom "$L" "" "$NOW0" | grep -v '^#' | cut -d' ' -f1 | sed 's/{.*//' | sort -u | tr '\n' ' ')" \
  "mgmt_substrate_window_held mgmt_substrate_window_held_since_timestamp_seconds mgmt_substrate_window_ledger_readable mgmt_substrate_window_readable mgmt_substrate_window_updated_timestamp_seconds "
eq "prom: … readable is 0" "$(mgmt_substrate_window_prom "$L" "" "$NOW0" | grep '^mgmt_substrate_window_readable')" "mgmt_substrate_window_readable 0"
# no ledger yet = nothing held, said as zeros; a corrupt one = ledger_readable 0 and NO held series, and it is not touched
eq "prom: no ledger yet → readable, zero held" "$(mgmt_substrate_window_prom "$T/ledger/none.json" "$SPEC" "$NOW0" | grep '^mgmt_substrate_window_\(ledger\|held\)')" \
  "mgmt_substrate_window_ledger_readable 1"$'\n'"mgmt_substrate_window_held{class=\"patch\"} 0"$'\n'"mgmt_substrate_window_held{class=\"attended\"} 0"
echo '{' >"$L"
eq "prom: a corrupt ledger → ledger_readable 0 and no held series" "$(mgmt_substrate_window_prom "$L" "$SPEC" "$NOW0" | grep '^mgmt_substrate_window_\(ledger\|held\)')" "mgmt_substrate_window_ledger_readable 0"
[ "$(cat "$L")" = '{' ] && [ ! -e "$L.corrupt" ] && ok "prom: … and the metrics writer never touches the ledger" || no "prom: ledger touched" "$(cat "$L")"

echo "mgmt-window-test: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
