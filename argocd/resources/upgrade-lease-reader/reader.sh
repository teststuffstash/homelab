#!/usr/bin/env bash
# upgrade-lease-reader — read every ⚓ upgrade lease (ADR-150) standing in `agent-coordinator` and
# push it to the Pushgateway as ONE fixed group (job upgrade_lease_probe, PUT = replace), so a lease
# the hooks confirm (delete) leaves the group on the next run and a lease nobody confirms keeps a
# name in Prometheus with or without the management box. The record's contract is
# argocd/resources/kube-prometheus-stack-lease/upgrade-lease.sh's header: name upgrade-lease-<slug>,
# label homelab.teststuff.net/upgrade-lease=true, creationTimestamp = started, data subject / chart /
# sha / from / to / expected-end / max-end (RFC3339 UTC) / by / reason.
#
# Series (docs/patterns/observability.md §Batch jobs push — every HELP/TYPE byte-identical on every
# push, zeros pushed, a freshness gauge in the group):
#   upgrade_lease_info{lease,subject,by,chart,sha,from,to} 1           the upgrade in flight
#   upgrade_lease_started_timestamp_seconds{lease,subject}             creationTimestamp
#   upgrade_lease_expected_end_timestamp_seconds{lease,subject}        the one decisive field
#   upgrade_lease_max_end_timestamp_seconds{lease,subject}             the cap renewals never pass
#   upgrade_lease_standing                                                leases standing (0 = nothing in flight)
#   upgrade_lease_malformed                                            leases whose timestamps did not parse
#   upgrade_lease_probe_generated_timestamp_seconds                    freshness
# … and every LIVE declared window (agents/seat-window.sh's registry, ConfigMap responder-window here; live =
# `until` in the future), because a window is the other way an act is in flight — the box's runner verb
# (mgmt-runner.sh → runner-maintenance) and node-maintenance work under one, with no lease:
#   declared_window_info{id,by,node,admit_apply,reason} 1              by mgmt-apply = the box itself
#   declared_window_opened_timestamp_seconds{id} / declared_window_until_timestamp_seconds{id}
#   declared_window_live                                               live windows (0 = none)
# A window's reason is the only text that says WHAT it covers, so it is a label here (cut to 160 characters;
# a few windows stand at once). A missing registry ConfigMap is zero windows; any other failed read pushes
# declared_window_read_ok 0 and no window series, and the leases still push.
# `reason` is free text and stays in the record (never a label). Cardinality: a handful of leases
# ever stand at once; a lease's identity (sha/from/to) is a label on purpose — the whole point is to
# name WHICH upgrade is in flight when several PRs merged close together.
#
# FAILURE SHAPE: a read that fails exits non-zero and pushes NOTHING — "no leases" is never
# inferred from an error. The freshness gauge then ages (UpgradeLeaseProbeStale) and the Job fails
# (CronJobNotSucceeding). Detector only: this script holds no write verb and acts on nothing.
set -euo pipefail

NS="${LEASE_NS:-agent-coordinator}"
LABEL="homelab.teststuff.net/upgrade-lease"
PG="${PUSHGATEWAY_URL:-http://prometheus-pushgateway.monitoring.svc.cluster.local:9091}"
JOB="${PUSH_JOB:-upgrade_lease_probe}"
OUT="${OUT:-/tmp/upgrade-lease.prom}"

esc() { printf '%s' "$1" | tr '\n' ' ' | sed 's/\\/\\\\/g; s/"/\\"/g'; }   # label value escaping
epoch() { date -u -d "$1" +%s 2>/dev/null; }                              # rfc3339 → seconds, or fails

raw="$(kubectl -n "$NS" get configmap -l "$LABEL=true" -o json)"
WIN_CM="${WINDOW_CM:-responder-window}"
wok=1
if ! wraw="$(kubectl -n "$NS" get configmap "$WIN_CM" -o json 2>/tmp/win.err)"; then
  # NotFound = no window was ever declared (zero windows); any other failure is said, never read as zero,
  # and does not cost the lease series their push
  if grep -q NotFound /tmp/win.err; then wraw='{}'; else cat /tmp/win.err >&2; wraw='{}'; wok=0; fi
fi
count="$(printf '%s' "$raw" | jq '.items | length')"
now="$(date -u +%s)"
malformed=0

{
  echo "# HELP upgrade_lease_info One series per upgrade lease standing in agent-coordinator (ADR-150): the upgrade in flight."
  echo "# TYPE upgrade_lease_info gauge"
  echo "# HELP upgrade_lease_started_timestamp_seconds The lease record's creationTimestamp (= started)."
  echo "# TYPE upgrade_lease_started_timestamp_seconds gauge"
  echo "# HELP upgrade_lease_expected_end_timestamp_seconds The lease's expected-end, the one decisive field; a renewal moves it."
  echo "# TYPE upgrade_lease_expected_end_timestamp_seconds gauge"
  echo "# HELP upgrade_lease_max_end_timestamp_seconds The lease's max-end, the cap renewals never pass."
  echo "# TYPE upgrade_lease_max_end_timestamp_seconds gauge"
  while IFS= read -r item; do
    [ -n "$item" ] || continue
    lease="$(esc "$(printf '%s' "$item" | jq -r '.metadata.name')")"
    subject="$(esc "$(printf '%s' "$item" | jq -r '.data.subject // ""')")"
    by="$(esc "$(printf '%s' "$item" | jq -r '.data.by // ""')")"
    chart="$(esc "$(printf '%s' "$item" | jq -r '.data.chart // ""')")"
    sha="$(esc "$(printf '%s' "$item" | jq -r '.data.sha // ""')")"
    from="$(esc "$(printf '%s' "$item" | jq -r '.data.from // ""')")"
    to="$(esc "$(printf '%s' "$item" | jq -r '.data.to // ""')")"
    echo "upgrade_lease_info{lease=\"$lease\",subject=\"$subject\",by=\"$by\",chart=\"$chart\",sha=\"$sha\",from=\"$from\",to=\"$to\"} 1"
    started="$(epoch "$(printf '%s' "$item" | jq -r '.metadata.creationTimestamp // ""')")" || started=""
    ee="$(epoch "$(printf '%s' "$item" | jq -r '.data["expected-end"] // ""')")" || ee=""
    me="$(epoch "$(printf '%s' "$item" | jq -r '.data["max-end"] // ""')")" || me=""
    if [ -n "$started" ] && [ -n "$ee" ] && [ -n "$me" ]; then
      echo "upgrade_lease_started_timestamp_seconds{lease=\"$lease\",subject=\"$subject\"} $started"
      echo "upgrade_lease_expected_end_timestamp_seconds{lease=\"$lease\",subject=\"$subject\"} $ee"
      echo "upgrade_lease_max_end_timestamp_seconds{lease=\"$lease\",subject=\"$subject\"} $me"
    else
      malformed=$((malformed + 1))
      echo "upgrade-lease-reader: $lease has an unparsable timestamp (started='$started' expected-end='$ee' max-end='$me') — info only" >&2
    fi
  done < <(printf '%s' "$raw" | jq -c '.items[]')
  echo "# HELP declared_window_info One series per LIVE declared window (agents/seat-window.sh registry): who opened it (mgmt-apply = the management box), its node, whether it admits the box's apply, its reason."
  echo "# TYPE declared_window_info gauge"
  echo "# HELP declared_window_opened_timestamp_seconds The window's opened_at."
  echo "# TYPE declared_window_opened_timestamp_seconds gauge"
  echo "# HELP declared_window_until_timestamp_seconds The window's until (it lapses then unless renewed)."
  echo "# TYPE declared_window_until_timestamp_seconds gauge"
  wlive=0
  while IFS= read -r w; do
    [ -n "$w" ] || continue
    wid="$(esc "$(printf '%s' "$w" | jq -r '.id // "?"')")"
    wby="$(esc "$(printf '%s' "$w" | jq -r '.by // ""')")"
    wnode="$(esc "$(printf '%s' "$w" | jq -r '.node // ""')")"
    wadm="$(printf '%s' "$w" | jq -r 'if .admit_apply == true then "true" else "false" end')"
    wre="$(esc "$(printf '%s' "$w" | jq -r '(.reason // "") | .[0:160]')")"   # jq slices codepoints, never a byte inside one
    echo "declared_window_info{id=\"$wid\",by=\"$wby\",node=\"$wnode\",admit_apply=\"$wadm\",reason=\"$wre\"} 1"
    wo="$(epoch "$(printf '%s' "$w" | jq -r '.opened_at // ""')")" && echo "declared_window_opened_timestamp_seconds{id=\"$wid\"} $wo"
    wu="$(epoch "$(printf '%s' "$w" | jq -r '.until // ""')")" && echo "declared_window_until_timestamp_seconds{id=\"$wid\"} $wu"
    wlive=$((wlive + 1))
  done < <(printf '%s' "$wraw" | jq -c --arg now "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
             '(.data // {}) | to_entries[] | (.value | fromjson?) // empty | select((.until // "") > $now)')
  echo "# HELP declared_window_read_ok 1 when the window registry was read (0 = the read failed: no declared_window_* series this run)."
  echo "# TYPE declared_window_read_ok gauge"
  echo "declared_window_read_ok $wok"
  if [ "$wok" = 1 ]; then
    echo "# HELP declared_window_live Declared windows live at the last read (0 = none)."
    echo "# TYPE declared_window_live gauge"
    echo "declared_window_live $wlive"
  fi
  echo "# HELP upgrade_lease_standing Upgrade leases standing at the last read (0 = nothing in flight)."
  echo "# TYPE upgrade_lease_standing gauge"
  echo "upgrade_lease_standing $count"
  echo "# HELP upgrade_lease_malformed Leases whose expected-end/max-end/creationTimestamp did not parse as RFC3339 (upgrade_lease_info only)."
  echo "# TYPE upgrade_lease_malformed gauge"
  echo "upgrade_lease_malformed $malformed"
  echo "# HELP upgrade_lease_probe_generated_timestamp_seconds When the reader last read the leases and pushed this group (freshness)."
  echo "# TYPE upgrade_lease_probe_generated_timestamp_seconds gauge"
  echo "upgrade_lease_probe_generated_timestamp_seconds $now"
} > "$OUT"

# PUT replaces the whole group: a confirmed (deleted) lease's series vanish with this push.
curl -fsS --max-time 10 -X PUT --data-binary "@$OUT" "$PG/metrics/job/$JOB" >/dev/null
echo "upgrade-lease-reader: pushed $count lease(s) ($malformed malformed) to $JOB"
