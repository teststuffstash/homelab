#!/usr/bin/env bash
# responder-budget — the daily LLM-triage budget latch for the responder lane (FU-149).
#
# The responder spawns one sonnet session per admitted alert. Until 2026-08-06 the only bound on
# that was FU-113(c)'s cap, which fires when `N_TODAY >= 12` AND `INC_SEEN == 0` — i.e. it blocks a
# NEW incident once twelve are spent, and leaves repeats of an ALREADY-SEEN incident unbounded by
# construction. During the GitHub Actions outage that gap let homelab#111 take three sessions in
# 33 minutes. The subject dedup (FU-133) bounds repeats per RESOURCE; this bounds the DAY.
#
# This one FAILS CLOSED. Nothing else enforces the budget: if the ledger is unreadable we cannot prove
# we are under it, and failing open means the exact unbounded burn the latch exists to stop.
#
# The counter is DERIVED, not stored: the `spawn-<today>-` keys of the responder-seen ledger ARE the
# day's slots. A slot is RESERVED before the gateway is asked and then KEPT or GIVEN BACK (#5328):
#   key    spawn-<day>-<fp>-<run>
#   taken  taken|<epoch>|<fp>|<subject key>|<run>      counts for 300 s, then stops counting
#   record <day>|<incident>|<fp>|<subject key>|<run>   a session: never changed or removed on its day
# Every write here carries the metadata.resourceVersion it was computed from, so the ledger refuses a
# write made against an older state and the run counts again: parallel runs cannot pass the cap
# together. Only a slot that never became a session is ever removed. Until 2026-10-20 the count read
# the `fp-<fp>` VALUES, which every later run re-marks: 15 sessions went through a cap of 12.
# A record is a key nothing else writes.
#
# Verbs (stdout is the answer; reasons for people go to stderr):
#   (none)                                    check + push the gauges. 0 = not used up (some slots may
#                                             only be taken) · 1 = all MAX are records · 3 = unreadable
#   take <fp> <subject key> <run>             0 = slot taken, prints its UTC day · 1 = used up
#                                             (all records) · 3 = WAIT, prints why · 4 = already
#                                             triaged today, prints `alert` or `subject`
#   keep <day> <fp> <subject key> <run> <incident>
#                                             0 = the slot is now a record, and the alert and subject
#                                             read as triaged · 3 = WAIT, prints why
#   give <day> <fp> <run>                     remove this run's own taken slot (never a record)
#   mark <word> <subject key|""> <fp>…        set fp-<fp> (and the subject) to <word>-<today>, never
#                                             over a mark that reads as triaged today
#
#   Env: RESPONDER_DAILY_MAX=12  RESPONDER_LEDGER_NS=agent-coordinator  RESPONDER_LEDGER_CM=responder-seen
#        PUSHGATEWAY=http://prometheus-pushgateway.monitoring.svc.cluster.local:9091 ("" disables the push)
set -u

NS="${RESPONDER_LEDGER_NS:-agent-coordinator}"
CM="${RESPONDER_LEDGER_CM:-responder-seen}"
MAX="${RESPONDER_DAILY_MAX:-12}"
PGW="${PUSHGATEWAY-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"
TODAY="$(date -u +%Y-%m-%d)"
SLOT_TTL=300      # a taken slot stops counting this long after it was taken
RACE_LIMIT=30     # how long a write may keep losing (or failing) before the run waits
# 00:00Z of the day these numbers describe. Pushed alongside them so the ALERT can tell a stale
# sample from a current one across the date boundary — the metrics only refresh when the responder
# runs, and within a day a stale sample is still ACCURATE (the session count only ever grows), but
# one minute past midnight it is flatly wrong. Found live 2026-08-07 01:05Z: the last push was
# 23:21Z, so the alert was still reporting "no further triage today" 65 minutes into a day whose
# budget had reset to 0/12.
DAY_START=$(( $(date -u +%s) / 86400 * 86400 ))

# Push is best-effort and must never change the verdict: a dead pushgateway is an observability
# fault, not a budget fault. Freshness matters to the alert, so we push on every invocation.
push() { # $1=used $2=remaining $3=blocked $4=probe_ok
  [ -n "$PGW" ] || return 0
  printf '%s\n' \
    "# TYPE responder_triage_sessions_today gauge" \
    "# HELP responder_triage_sessions_today The day's slots in use (UTC): sessions, plus slots taken right now." \
    "responder_triage_sessions_today $1" \
    "# TYPE responder_triage_budget_max gauge" \
    "# HELP responder_triage_budget_max Daily ceiling on spawned triage sessions (RESPONDER_DAILY_MAX)." \
    "responder_triage_budget_max $MAX" \
    "# TYPE responder_triage_budget_remaining gauge" \
    "# HELP responder_triage_budget_remaining Sessions still available today." \
    "responder_triage_budget_remaining $2" \
    "# TYPE responder_triage_blocked gauge" \
    "# HELP responder_triage_blocked 1 = the day's slots are all sessions, or the ledger is unreadable." \
    "responder_triage_blocked $3" \
    "# TYPE responder_triage_probe_ok gauge" \
    "# HELP responder_triage_probe_ok 0 = the budget could not be read, so triage is blocked fail-closed." \
    "responder_triage_probe_ok $4" \
    "# TYPE responder_triage_day_start gauge" \
    "# HELP responder_triage_day_start Unix epoch of 00:00Z of the UTC day these numbers describe — the alert gates on it so a sample cannot outlive its day." \
    "responder_triage_day_start $DAY_START" \
    | curl -fsS --max-time 5 --data-binary @- "$PGW/metrics/job/responder_budget" >/dev/null 2>&1 \
    || echo "responder-budget: pushgateway unreachable ($PGW) — verdict unaffected, dashboard will go stale" >&2
}

# read_ledger — sets LEDGER to the ConfigMap's JSON. No resourceVersion = not a usable read: a write
# could not be conditioned on it.
read_ledger() {
  LEDGER="$(kubectl -n "$NS" get cm "$CM" -o json 2>/dev/null)" || return 1
  printf '%s' "$LEDGER" | jq -e '(.metadata.resourceVersion // "") != ""' >/dev/null 2>&1
}

# write_ledger <data-json> — a merge patch that the API refuses if the ledger moved since read_ledger.
write_ledger() {
  local patch
  patch="$(printf '%s' "$LEDGER" | jq -c --argjson d "$1" '{metadata: {resourceVersion: .metadata.resourceVersion}, data: $d}')" || return 1
  kubectl -n "$NS" patch cm "$CM" --type merge -p "$patch" >/dev/null 2>&1
}

# lost_race — back off before counting again; non-zero once RACE_LIMIT is spent.
lost_race() {
  [ "$SECONDS" -lt "$RACE_LIMIT" ] || return 1
  sleep "0.$(( RANDOM % 8 + 1 ))"
}

# The day's slots, from a ledger on stdin: {records: n, live: [taken values split on |]}.
slots() { # <day>
  jq -c --arg t "spawn-$1-" --argjson now "$(date -u +%s)" --argjson ttl "$SLOT_TTL" '
    [(.data // {}) | to_entries[] | select(.key | startswith($t)) | .value] as $v
    | {records: ([$v[] | select(startswith("taken|") | not)] | length),
       live: [$v[] | select(startswith("taken|")) | split("|") | select($now - (.[1] | tonumber) < $ttl)]}'
}

take() { # <fp> <subject key> <run>
  local fp="$1" subj="$2" run="$3" day verdict data
  while :; do
    day="$(date -u +%Y-%m-%d)"
    read_ledger || { echo "the ledger $NS/$CM cannot be read"; return 3; }
    verdict="$(printf '%s' "$LEDGER" | jq -r --arg d "$day" --arg fp "$fp" --arg s "$subj" '
        (.data // {}) as $data | ($data["fp-" + $fp] // "") as $seen
        | if $seen == $d or ($seen | startswith($d + "|")) then "alert"
          elif $data[$s] == "triaged-" + $d then "subject" else "" end')" || verdict="unreadable"
    case "$verdict" in
      alert|subject) echo "$verdict"; return 4;;
      unreadable) echo "the ledger $NS/$CM cannot be parsed"; return 3;;
    esac
    verdict="$(printf '%s' "$LEDGER" | slots "$day" | jq -r --arg fp "$fp" --arg s "$subj" --arg run "$run" --argjson max "$MAX" '
        if any(.live[]; .[4] != $run and (.[2] == $fp or .[3] == $s)) then "held"
        elif .records >= $max then "used"
        elif .records + (.live | length) >= $max then "full"
        else "free" end')" || verdict=""
    case "$verdict" in
      held) echo "another run holds a slot for this alert or subject"; return 3;;
      used) return 1;;
      full) echo "all $MAX slots of $day are records or taken, and a taken one may come back"; return 3;;
      free) ;;
      *) echo "the day's slots in $NS/$CM cannot be counted"; return 3;;
    esac
    data="$(jq -nc --arg k "spawn-$day-$fp-$run" --arg v "taken|$(date -u +%s)|$fp|$subj|$run" '{($k): $v}')"
    if write_ledger "$data"; then echo "$day"; return 0; fi
    lost_race || { echo "the slot could not be written in ${RACE_LIMIT}s (the ledger kept changing, or refuses writes)"; return 3; }
  done
}

# recorded <key> <value> — the ledger last read already holds exactly this record.
recorded() {
  printf '%s' "$LEDGER" | jq -e --arg k "$1" --arg v "$2" '(.data // {})[$k] == $v' >/dev/null 2>&1
}

# A write can be applied and still be reported as failed (timeout, lost connection). So this run's own
# record on the ledger is success, on every pass and once more before giving up.
keep() { # <day> <fp> <subject key> <run> <incident>
  local day="$1" fp="$2" subj="$3" run="$4" incident="$5" key="spawn-$1-$2-$4" record taken_at data why
  record="$day|$incident|$fp|$subj|$run"
  while :; do
    if read_ledger; then
      recorded "$key" "$record" && return 0
      taken_at="$(printf '%s' "$LEDGER" | jq -r --arg k "$key" '(.data // {})[$k] // "" | select(startswith("taken|")) | split("|")[1]')" || taken_at=""
      if [ -z "$taken_at" ] || [ $(( $(date -u +%s) - taken_at )) -ge "$SLOT_TTL" ]; then
        echo "the slot expired (${SLOT_TTL}s) before the gateway admitted"; return 3
      fi
      data="$(jq -nc --arg k "$key" --arg v "$record" --arg fk "fp-$fp" --arg fv "$day|$incident" \
        --arg s "$subj" --arg sv "triaged-$day" '{($k): $v, ($fk): $fv, ($s): $sv}')"
      write_ledger "$data" && return 0
      why="the record could not be written in ${RACE_LIMIT}s"
    else
      why="the ledger $NS/$CM cannot be read"
    fi
    lost_race || break
  done
  read_ledger && recorded "$key" "$record" && return 0
  echo "$why"; return 3
}

give() { # <day> <fp> <run>
  local key="spawn-$1-$2-$3"
  while :; do
    if read_ledger; then
      printf '%s' "$LEDGER" | jq -e --arg k "$key" '(.data // {})[$k] // "" | startswith("taken|")' >/dev/null 2>&1 || return 0
      write_ledger "$(jq -nc --arg k "$key" '{($k): null}')" && return 0
    fi
    lost_race || { echo "responder-budget: could not give back $key — it stops counting ${SLOT_TTL}s after it was taken" >&2; return 0; }
  done
}

mark() { # <word> <subject key|""> <fp>…
  local word="$1" subj="$2" day data fps
  shift 2
  fps="$(printf '%s\n' "$@" | jq -Rsc 'split("\n") | map(select(. != ""))')"
  while :; do
    day="$(date -u +%Y-%m-%d)"
    if read_ledger; then
      data="$(printf '%s' "$LEDGER" | jq -c --arg d "$day" --arg w "$word" --arg s "$subj" --argjson fps "$fps" '
          (.data // {}) as $data | ($w + "-" + $d) as $v
          | ([$fps[] | "fp-" + . | . as $k | ($data[$k] // "") | select((. == $d or startswith($d + "|")) | not) | {($k): $v}]
             + (if $s != "" and $data[$s] != "triaged-" + $d then [{($s): $v}] else [] end))
          | add // {}')" || data=""
      [ "$data" = "{}" ] && return 0
      [ -n "$data" ] && write_ledger "$data" && return 0
    fi
    lost_race || { echo "responder-budget: could not write the $word- markers — the alert edge and Argo's retry still hold" >&2; return 0; }
  done
}

case "${1:-check}" in
  take) shift; take "$@"; exit $?;;
  keep) shift; keep "$@"; exit $?;;
  give) shift; give "$@"; exit $?;;
  mark) shift; mark "$@"; exit $?;;
  check) ;;
  *) echo "responder-budget: unknown verb '$1'" >&2; exit 2;;
esac

json="$(kubectl -n "$NS" get cm "$CM" -o json 2>/dev/null)" || json=""
# An ABSENT ConfigMap is a legitimate cold start (the workflow creates it just after this runs), not
# a probe failure — it means zero sessions today. An unreadable one (RBAC, API down) is different
# and must not be mistaken for zero, which is why the two cases are split.
if [ -z "$json" ]; then
  if kubectl -n "$NS" get cm "$CM" >/dev/null 2>&1; then
    echo "responder-budget: PROBE-FAIL — $NS/$CM exists but could not be read as JSON; blocking triage fail-closed (see the header)" >&2
    push 0 0 1 0
    exit 3
  fi
  echo "responder-budget: ledger $NS/$CM does not exist yet (cold start) — 0 sessions today, clear to spawn" >&2
  push 0 "$MAX" 0 1
  exit 0
fi

counted="$(printf '%s' "$json" | slots "$TODAY" 2>/dev/null | jq -r '"\(.records) \(.live | length)"' 2>/dev/null)" || counted=""
case "$counted" in
  [0-9]*' '[0-9]*) records="${counted% *}"; used=$(( records + ${counted#* } )) ;;
  *)
    echo "responder-budget: PROBE-FAIL — could not count today's sessions from $NS/$CM; blocking triage fail-closed" >&2
    push 0 0 1 0
    exit 3 ;;
esac

remaining=$(( MAX - used )); [ "$remaining" -lt 0 ] && remaining=0

# Prune the spawn- keys of EARLIER days — they count nothing any more. Best-effort and after the
# count, so a failed patch can never change the verdict (a leftover key is only a few bytes).
stale="$(printf '%s' "$json" | jq -c --arg t "spawn-$TODAY-" \
  '[(.data // {}) | keys[] | select(startswith("spawn-") and (startswith($t) | not)) | {op: "remove", path: "/data/\(.)"}]' 2>/dev/null)" || stale=""
case "$stale" in ''|'[]') ;; *) kubectl -n "$NS" patch cm "$CM" --type json -p "$stale" >/dev/null 2>&1 \
  || echo "responder-budget: could not prune earlier days' spawn- keys — harmless, retried next run" >&2 ;; esac

if [ "$records" -ge "$MAX" ]; then
  echo "responder-budget: BUDGET EXHAUSTED — $records/$MAX LLM triage sessions spawned today (UTC $TODAY); no further sessions will be launched until 00:00Z. Alerts still fire and still route to Home Assistant; raise RESPONDER_DAILY_MAX or fix the storm." >&2
  push "$used" 0 1 1
  exit 1
fi

push "$used" "$remaining" 0 1
echo "responder-budget: $used/$MAX spawned or taken today, $remaining remaining — not used up" >&2
exit 0
