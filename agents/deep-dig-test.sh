#!/usr/bin/env bash
# deep-dig-test — behavioural harness for agents/deep-dig-select.sh (ADR-148 (3), FU-249 step 4).
#
#   bash agents/deep-dig-test.sh          (devbox run deep-dig-test)
#
# The selector decides WHAT the deep dig looks at; the model only judges what it is handed. Every
# rule in that selection is a one-line jq/awk predicate with cluster-wide reach and no schema, so —
# like responder-behaviour-test.sh — the check is behavioural: the real script, its outside reads
# served from files through the seams the script declares (DIG_AM_FILE, DIG_PROM_DAY_DIR,
# DIG_WINDOW_FILE, DIG_PRIOR_FILE) and a PATH-stub `gh`, assertions on the digest it emits.
# Hermetic: no network, no cluster, DIG_NOW pinned so ages and onset buckets are stable.
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SEL="$REPO/agents/deep-dig-select.sh"
# The manifest this harness also pins structurally (FU-198): the retry must not hold the
# subscription semaphore. Read with yq, the way responder-behaviour-test.sh reads its own.
YAML="${YAML:-$REPO/agents/coordinator/deep-dig-argo.yaml}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
BIN="$TMP/bin"; mkdir -p "$BIN"

# The harnesses that ride this gate (each is named where its result is read, at the end) start here
# and run beside the dig's own rows: every one is a separate process with its own mktemp dir, so
# the step takes as long as the slowest of them and no longer their sum. The island intake harness runs
# as its three parts (island-intake-test.sh §Parts). DEEP_DIG_TEST_SERIAL=1 runs them one at a time.
RIDERS="$TMP/riders"; mkdir -p "$RIDERS"
rider() { # <name> <command…> → $RIDERS/<name>.log, $RIDERS/<name>.rc
  local name="$1"; shift
  ( "$@" > "$RIDERS/$name.log" 2>&1; echo $? > "$RIDERS/$name.rc" ) &
  [ -z "${DEEP_DIG_TEST_SERIAL:-}" ] || wait $!
}
for part in main review stack; do rider "intake-$part" env INTAKE_TEST_PART="$part" bash "$REPO/islands/intake/tests/island-intake-test.sh"; done
rider digest  bash "$REPO/agents/island-rules-digest-test.sh"
rider toolidx python3 "$REPO/agents/tool-usage-index-test.py"
rider triage  python3 "$REPO/agents/triage-outcomes-test.py"
rider kubereads bash "$REPO/agents/kube-reads-test.sh"
command -v jq >/dev/null 2>&1 || { echo "deep-dig-test: needs jq (devbox run -- bash $0)"; exit 2; }
command -v yq >/dev/null 2>&1 || { echo "deep-dig-test: needs yq (devbox run -- bash $0)"; exit 2; }

PASS=0; FAIL=0; FAILED=()
ok()  { PASS=$((PASS+1)); printf '  \033[32m✓\033[0m %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); FAILED+=("$1"); printf '  \033[31m✗\033[0m %s\n       %s\n' "$1" "$2"; }
section() { printf '\n\033[1m%s\033[0m\n' "$1"; }

# ── the clock: 2026-10-04T06:00:00Z ─────────────────────────────────────────────────────────────
NOW=1791093600
iso() { date -u -d "@$1" +%Y-%m-%dT%H:%M:%SZ; }   # <epoch>

# ── stub gh: `search issues` serves $H/gh-search.json (default: nothing open) ───────────────────
cat > "$BIN/gh" <<'EOF'
#!/bin/bash
printf '%s\n' "gh $*" >> "$H/calls.log"
case "$1 $2" in
  "search issues") cat "$H/gh-search.json" 2>/dev/null || printf '[]'; exit 0;;
esac
exit 0
EOF
chmod +x "$BIN/gh"

# ── scenario plumbing ───────────────────────────────────────────────────────────────────────────
scenario() { H="$TMP/run/$1"; rm -rf "$H"; mkdir -p "$H/prom"; export H; }
am() { printf '%s' "$1" > "$H/am.json"; }                         # the Alertmanager array
promday() { printf '%s' "$2" > "$H/prom/day-$1.json"; }         # <k> <instant-result json>
alert() { # <name> <startsAt-epoch> <labels-json-fragment> [annotations-json] → one AM alert
  jq -nc --arg n "$1" --arg s "$(iso "$2")" --argjson l "$3" --argjson a "${4:-{\}}" \
    '{fingerprint: ($n + "-fp"), startsAt: $s, status: {state: "active"}, labels: ($l + {alertname: $n}), annotations: $a}'
}
day() { # <series-labels-json>... → a Prometheus instant result holding those series
  local arr='[]'; for l in "$@"; do arr="$(jq -nc --argjson a "$arr" --argjson l "$l" '$a + [{metric: $l, value: [0, "1"]}]')"; done
  jq -nc --argjson r "$arr" '{status: "success", data: {resultType: "vector", result: $r}}'
}
# A repo snapshot the FU/meta-state greps read — a scratch copy so the live tracker never leaks in.
REPO_SNAP="$TMP/repo"; mkdir -p "$REPO_SNAP/docs/agents" "$REPO_SNAP/agents/coordinator" "$REPO_SNAP/argocd/platform/values"
cp "$REPO/agents/coordinator/responder-argo.yaml" "$REPO_SNAP/agents/coordinator/"
cp "$REPO/argocd/platform/values/kube-prometheus-stack-triage.yaml" "$REPO_SNAP/argocd/platform/values/"
go() {
  : > "$H/calls.log"
  DIG_NOW="$NOW" DIG_REPO="$REPO_SNAP" DIG_AM_FILE="$H/am.json" DIG_PROM_DAY_DIR="$H/prom" \
  DIG_WINDOW_FILE="$H/window.json" DIG_PRIOR_FILE="$H/prior.json" ORG=teststuffstash \
  PATH="$BIN:$PATH" env ${DIG_ENV:-} bash "$SEL" select --out "$H/digest.json" 2> "$H/err.txt"; RC=$?
  OUT="$(cat "$H/err.txt")"
}
want()   { grep -qF -- "$2" <<< "$OUT" && ok "$1" || bad "$1" "stderr lacks: $2"; }
wantnot(){ grep -qF -- "$2" <<< "$OUT" && bad "$1" "stderr has: $2" || ok "$1"; }
jqok()   { # <label> <jq predicate over the digest>
  # The digest must EXIST and be a digest before a predicate may pass: `jq -e` over an empty file
  # runs the filter zero times and exits 0, which made every assertion here vacuous while the
  # selector's own jq failed to compile on the pod's jq (PR#2212 review). A missing or malformed
  # digest is a failure of the assertion, never a pass.
  if ! [ -s "$H/digest.json" ] || ! jq -e '.schema == "deep-dig-digest/v1"' "$H/digest.json" >/dev/null 2>&1; then
    bad "$1" "no digest produced (rc=$RC): $(head -c 300 "$H/err.txt" | tr '\n' ' ')"; return
  fi
  jq -e "$2" "$H/digest.json" >/dev/null 2>&1 && ok "$1" || bad "$1" "digest fails: $2 — $(jq -c '{counts, groups: [.groups[] | {key, alerts: [.alerts[].alertname]}], explained}' "$H/digest.json" 2>/dev/null)"
}

KSM='{"job":"kube-state-metrics","instance":"10.244.6.51:8080","container":"kube-state-metrics","service":"kube-prometheus-stack-kube-state-metrics","endpoint":"http"}'

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "candidates — standing, recurring, and what never qualifies"

scenario standing
am "[$(alert KubeDeploymentReplicasMismatch $((NOW - 8*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"cf-api-proxy", deployment:"cf-api-proxy", severity:"warning", triage:"dig"}')")]"
go
jqok "a dig alert standing 8h (≥ 6h) is a candidate" '.counts.unexplained == 1'
jqok "…with the responder's own subject (the daemonset/deployment arm)" '.groups[0].alerts[0].subject == "workload:cf-api-proxy/cf-api-proxy"'
jqok "…its standing hours recorded" '.groups[0].alerts[0].standing_h == 8'
jqok "…and a kube-state-metrics alert's host is 'cluster', never the exporter's pod IP" '.groups[0].host == "cluster"'

scenario too-fresh
am "[$(alert KubeDeploymentReplicasMismatch $((NOW - 2*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"cf-api-proxy", deployment:"cf-api-proxy", triage:"dig"}')")]"
go
jqok "a dig alert standing 2h is NOT a candidate (the responder would have been too early too)" '.counts.candidates == 0'

scenario now-and-none-never
am "[$(alert KubePodNotReady $((NOW - 20*3600)) '{"namespace":"a","pod":"p-1","job":"kube-state-metrics","triage":"now"}'), $(alert KubeCPUOvercommit $((NOW - 20*3600)) '{"triage":"none"}'), $(alert SomeStackAlert $((NOW - 20*3600)) '{"namespace":"oracle-fleet"}')]"
go
jqok "triage:now is the responder's — never a dig candidate however long it stands" '.counts.candidates == 0'
want "…and the digest says so in one line" "0 candidate(s)"

scenario recurring-quiet
am '[]'
for k in 0 2 4; do promday $k "$(day '{"alertname":"NodeRebooted","alertstate":"firing","instance":"192.168.2.51:9100","job":"node-exporter","severity":"warning","triage":"dig"}')"; done
go
jqok "an alert present on 3 of 7 days but quiet now is a candidate (recurrence, not level)" '.counts.unexplained == 1'
jqok "…grouped under onset 'recurring'" '.groups[0].onset == "recurring"'
jqok "…with the host from its instance (port stripped)" '.groups[0].host == "192.168.2.51"'
jqok "…days_present counted" '.groups[0].alerts[0].days_present == 3'

scenario recurring-too-few
am '[]'
for k in 0 3; do promday $k "$(day '{"alertname":"NodeRebooted","alertstate":"firing","instance":"192.168.2.51:9100","job":"node-exporter","triage":"dig"}')"; done
go
jqok "2 of 7 days is not recurring" '.counts.candidates == 0'

# A stock-chart name carries no `triage` in Prometheus (the relabel map adds it at SEND time) —
# the selector resolves it from the map as Alertmanager would.
scenario recurring-upstream-unlabelled
am '[]'
for k in 0 1 2; do promday $k "$(day '{"alertname":"KubeNodeNotReady","alertstate":"firing","node":"wk-03","job":"kube-state-metrics","severity":"warning"}')"; done
go
jqok "an upstream name with no label in Prometheus resolves to dig via the relabel map" '.counts.unexplained == 1 and .groups[0].alerts[0].alertname == "KubeNodeNotReady"'
jqok "…and the host comes from the node label" '.groups[0].host == "wk-03"'

scenario recurring-upstream-none
am '[]'
for k in 0 1 2; do promday $k "$(day '{"alertname":"KubeCPUOvercommit","alertstate":"firing","severity":"warning"}')"; done
go
jqok "an upstream name the map classifies 'none' never qualifies" '.counts.candidates == 0'

scenario recurring-stack-unlabelled
am '[]'
for k in 0 1 2; do promday $k "$(day '{"alertname":"OracleGatewayErrorShareHigh","alertstate":"firing","namespace":"oracle-fleet","severity":"warning"}')"; done
go
jqok "a stack rule with no triage anywhere is nobody's (the label is the stack's to declare)" '.counts.candidates == 0'

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "explained — what already owns the condition is recorded and skipped"

scenario explained-window
am "[$(alert KubeDaemonSetRolloutStuck $((NOW - 10*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"kube-system", daemonset:"cilium", triage:"dig"}')")]"
jq -n --arg u "$(iso $((NOW + 3600)))" '{data:{"w-1":({id:"wk-03-1", by:"node-maintenance.sh", until:$u, reason:"wk-03 drain", alerts:["KubeDaemonSetRolloutStuck"]} | tojson)}}' > "$H/window.json"
go
jqok "a declared window naming the alert explains it" '.counts.explained == 1 and (.explained[0].explained_by | startswith("window wk-03-1"))'
jqok "…and nothing is selected" '.counts.selected == 0'

scenario explained-window-expired
am "[$(alert KubeDaemonSetRolloutStuck $((NOW - 10*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"kube-system", daemonset:"cilium", triage:"dig"}')")]"
jq -n --arg u "$(iso $((NOW - 3600)))" '{data:{"w-1":({id:"wk-03-old", until:$u, reason:"old", alerts:["KubeDaemonSetRolloutStuck"]} | tojson)}}' > "$H/window.json"
go
jqok "an EXPIRED window explains nothing" '.counts.unexplained == 1'
jqok "…but rides the digest as HISTORY (FU-230: closed/lapsed windows kept ≥ 4 days)" '.windows | map(.id) == ["wk-03-old"]'

scenario explained-window-tail
am "[$(alert KubeDaemonSetRolloutStuck $((NOW - 10*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"kube-system", daemonset:"cilium", triage:"dig"}')")]"
jq -n --arg c "$(iso $((NOW - 600)))" --arg t "$(iso $((NOW + 600)))" '{data:{"w-1":({id:"wk-03-closed", until:$c, closed_at:$c, tail_until:$t, reason:"closed", alerts:["KubeDaemonSetRolloutStuck"]} | tojson)}}' > "$H/window.json"
go
jqok "a CLOSED window still in its tail explains what it named" '.counts.explained == 1 and (.explained[0].explained_by | startswith("window wk-03-closed"))'

scenario window-history-lookback
am '[]'
jq -n --arg o "$(iso $((NOW - 9*86400)))" --arg y "$(iso $((NOW - 2*86400)))" '{data:{
    "w-o":({id:"too-old", until:$o, closed_at:$o, tail_until:$o, reason:"r", alerts:["X"]} | tojson),
    "w-y":({id:"two-days", until:$y, closed_at:$y, tail_until:$y, reason:"r", alerts:["X"]} | tojson)}}' > "$H/window.json"
go
jqok "history is bounded by the dig lookback (7 d), not the record's retention" '(.windows | map(.id)) == ["two-days"]'

scenario explained-issue
am "[$(alert LonghornDiskBelowSchedulingFloor $((NOW - 30*3600)) '{"node":"hp-01","job":"longhorn-backend","triage":"dig"}')]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":2101,"title":"🚨 LonghornDiskBelowSchedulingFloor: hp-01 stuck system snapshot"}]' > "$H/gh-search.json"
go
jqok "an OPEN issue whose title names the alert explains it" '.explained[0].explained_by == "issue teststuffstash/homelab#2101"'
grep -q 'gh search issues --owner teststuffstash LonghornDiskBelowSchedulingFloor --match title --state open' "$H/calls.log" \
  && ok "…found by an org-wide title search (the route can move between fires)" || bad "org-wide title search" "$(cat "$H/calls.log")"

scenario explained-issue-other-object
am "[$(alert LonghornDiskBelowSchedulingFloor $((NOW - 30*3600)) '{"node":"hp-01","job":"longhorn-backend","triage":"dig"}')]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":2050,"title":"🚨 LonghornDiskBelowSchedulingFloor: m70s below floor","body":"subject:node:m70s"}]' > "$H/gh-search.json"
go
jqok "an open issue about the SAME alert on ANOTHER object explains nothing (a different record)" '.counts.unexplained == 1'

scenario explained-issue-per-class
am "[$(alert GarageWriteProbeFailing $((NOW - 30*3600)) '{"namespace":"monitoring","pod":"prometheus-pushgateway-5f67df54bd-kzjs7","container":"pushgateway","job":"garage_write_probe","service":"prometheus-pushgateway","triage":"dig"}')]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":2060,"title":"🚨 GarageWriteProbeFailing: write probe 400s","body":"nothing"}]' > "$H/gh-search.json"
go
jqok "a per-class subject (alert:<name>) is explained by the title alone" '.explained[0].explained_by == "issue teststuffstash/homelab#2060"'
jqok "…and job beside pod/container/service stays a scrape-target label: the subject is bare" '.explained[0].subject == "alert:GarageWriteProbeFailing"'

scenario explained-issue-workflow-other-repo
am "[$(alert GithubWorkflowRunFailed $((NOW - 30*3600)) '{"repo":"homelab","workflow":"CI","triage":"dig"}')]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":4696,"title":"dig: circles Playwright bumps (GithubWorkflowRunFailed circles/CI)","body":"circles/CI fails on the bump"}]' > "$H/gh-search.json"
go
jqok "a workflow subject is not explained by an issue about ANOTHER repo's CI of the same name" '.counts.unexplained == 1 and .groups[0].alerts[0].subject == "workflow:homelab/CI"'

scenario explained-issue-workflow-same-repo
am "[$(alert GithubWorkflowRunFailed $((NOW - 30*3600)) '{"repo":"homelab","workflow":"CI","triage":"dig"}')]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":9001,"title":"GithubWorkflowRunFailed flake","body":"homelab/CI orders tests badly"}]' > "$H/gh-search.json"
go
jqok "…but an issue naming homelab/CI explains it" '.explained[0].explained_by == "issue teststuffstash/homelab#9001"'

scenario explained-issue-workflow-prefix
am "[$(alert GithubWorkflowRunFailed $((NOW - 30*3600)) '{"repo":"homelab","workflow":"CI","triage":"dig"}')]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":9002,"title":"GithubWorkflowRunFailed homelab/CI-nightly","body":"only homelab/CI-nightly"}]' > "$H/gh-search.json"
go
jqok "…and homelab/CI-nightly is a different workflow, so it explains nothing" '.counts.unexplained == 1'

scenario series-share-prior
SER_A="$(alert RetroReportOverdue $((NOW - 30*3600)) '{"severity":"warning","triage":"dig","platform_machinery":"true"}')"
SER_B="$(alert RetroReportOverdue $((NOW - 30*3600)) '{"series":"feedback-triage","severity":"warning","triage":"dig","platform_machinery":"true"}')"
am "[$SER_A, $SER_B]"
SA='{"alertname":"RetroReportOverdue","alertstate":"firing","severity":"warning","triage":"dig"}'
SB='{"alertname":"RetroReportOverdue","alertstate":"firing","series":"feedback-triage","severity":"warning","triage":"dig"}'
for k in 0 1 2 3 4 5 6; do promday "$k" "$(day "$SA" "$SB")"; done
jq -n --arg ts "$(iso $((NOW - 2*86400)))" '[{schema:"dig-finding/v1", group:"g", alerts:["x"], verdict:"explained", ts:$ts, run:"dig-x/dig-r1-x",
  members:[{alertname:"RetroReportOverdue", subject:"alert:RetroReportOverdue"}]}]' > "$H/prior.json"
go
jqok "the label-less series is explained by the finding on its key" '[.explained[] | select(.subject == "alert:RetroReportOverdue")] | length == 1 and (.[0].explained_by | startswith("dug "))'
jqok "…the feedback-triage series is its own key and stays a candidate" '[.groups[].alerts[] | select(.subject == "alert:RetroReportOverdue{series=feedback-triage}")] | length == 1'
jqok "…the digest counts it unexplained" '.counts.unexplained == 1'

scenario series-router-models
RA="$(alert RouterRunModelUnverifiable $((NOW - 30*3600)) '{"rail":"opencode-go","requested":"step-5","role":"worker","stack":"platform","triage":"dig"}')"
RB="$(alert RouterRunModelUnverifiable $((NOW - 30*3600)) '{"rail":"xiaomi","requested":"mimo-v2.6-flash","role":"worker","stack":"platform","triage":"dig"}')"
am "[$RA, $RB]"
jq -n --arg ts "$(iso $((NOW - 2*86400)))" '[{schema:"dig-finding/v1", group:"g", alerts:["x"], verdict:"explained", ts:$ts, run:"dig-x/dig-r1-x",
  members:[{alertname:"RouterRunModelUnverifiable", subject:"alert:RouterRunModelUnverifiable{rail=opencode-go,requested=step-5,role=worker,stack=platform}"}]}]' > "$H/prior.json"
go
jqok "a finding on one model's series explains only that series" '(.explained | length) == 1 and .counts.unexplained == 1 and (.groups[0].alerts[0].subject | contains("requested=mimo-v2.6-flash"))'

scenario series-mirror-jobs
MA="$(alert RegistryMirrorBlob5xxRate $((NOW - 30*3600)) '{"job":"registry-ghcr","severity":"warning","triage":"dig"}')"
MB="$(alert RegistryMirrorBlob5xxRate $((NOW - 30*3600)) '{"job":"registry-mcr","severity":"warning","triage":"dig"}')"
am "[$MA, $MB]"
jq -n --arg ts "$(iso $((NOW - 2*86400)))" '[{schema:"dig-finding/v1", group:"g", alerts:["x"], verdict:"explained", ts:$ts, run:"dig-x/dig-r1-x",
  members:[{alertname:"RegistryMirrorBlob5xxRate", subject:"alert:RegistryMirrorBlob5xxRate{job=registry-ghcr}"}]}]' > "$H/prior.json"
go
jqok "with no scrape-target label, job is the series: the finding on one mirror explains only that mirror" '[.explained[].subject] == ["alert:RegistryMirrorBlob5xxRate{job=registry-ghcr}"]'
jqok "…and the other mirror stays a candidate" '.counts.unexplained == 1 and [.groups[].alerts[].subject] == ["alert:RegistryMirrorBlob5xxRate{job=registry-mcr}"]'

scenario explained-issue-wrong-title
am "[$(alert LonghornDiskBelowSchedulingFloor $((NOW - 30*3600)) '{"node":"hp-01","job":"longhorn-backend","triage":"dig"}')]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":7,"title":"something about Longhorn generally"}]' > "$H/gh-search.json"
go
jqok "a search hit whose title does NOT carry the alertname explains nothing" '.counts.unexplained == 1'

# A follow-up explains an alert only by a `dig-explained:` marker line inside the OPEN item — the
# meta-state grammar (deep-dig-select.sh DIG_MARKER_AWK). A mention is how an item talks ABOUT an
# alert: FU-093's "Next: read nx-01 `nvme1n1` NodeDiskIOSaturation after the trim" held that alert on
# every one of its 18 December candidate nights (the 2026-12-29 audit, R1).
scenario explained-fu
am "[$(alert PveHostSwapUsed $((NOW - 30*3600)) '{"instance":"192.168.2.59:9100","job":"pve-node","triage":"dig"}')]"
cat > "$REPO_SNAP/docs/follow-ups.md" <<'EOF'
# follow-ups
## open
- [ ] **FU-301** — something else entirely.
- [ ] **FU-302** — **nx-02 swap: PveHostSwapUsed stands by design** until the NUMA rebalance.
      Next: the box's own read.
- [x] **FU-300** — done.
EOF
go
jqok "a BARE mention of the alert in an open follow-up item explains nothing (no marker)" '.counts.explained == 0 and .counts.unexplained == 1'
cat > "$REPO_SNAP/docs/follow-ups.md" <<'EOF'
# follow-ups
## open
- [ ] **FU-301** — something else entirely.
      `dig-explained: PveHostSwapUsedX` — a longer name is another alert.
- [ ] **FU-302** — **nx-02 swap stands by design** until the NUMA rebalance.
      `dig-explained: PveHostSwapUsed` — swap is held by design until the NUMA rebalance.
      Next: the box's own read.
- [x] **FU-300** — done.
EOF
go
jqok "an OPEN follow-up item's marker explains it, by id, its reason carried" '.explained[0].explained_by == "follow-up FU-302: swap is held by design until the NUMA rebalance."'
want "…and the summary line names the reason" "explained PveHostSwapUsed [instance:192.168.2.59:9100] ← follow-up FU-302: swap is held by design"
rm -f "$REPO_SNAP/docs/follow-ups.md"

scenario explained-fu-closed-only
am "[$(alert PveHostSwapUsed $((NOW - 30*3600)) '{"instance":"192.168.2.59:9100","job":"pve-node","triage":"dig"}')]"
cat > "$REPO_SNAP/docs/follow-ups.md" <<'EOF'
- [x] **FU-300** — PveHostSwapUsed was a thing once.
      dig-explained: PveHostSwapUsed — held here once.
EOF
go
jqok "a CLOSED item naming the alert, even by marker, explains nothing" '.counts.unexplained == 1'
rm -f "$REPO_SNAP/docs/follow-ups.md"

scenario explained-meta-state
am "[$(alert MgmtBeltCheckFailing $((NOW - 30*3600)) '{"check":"talos","job":"mgmt-node","triage":"dig"}')]"
printf -- '- `dig-explained: MgmtBeltCheckFailing` — clears when PR#1963 merges.\n' > "$REPO_SNAP/docs/agents/meta-state.md"
go
jqok "an explicit dig-explained marker in meta-state explains it, reason carried" '.explained[0].explained_by == "meta-state: clears when PR#1963 merges."'
rm -f "$REPO_SNAP/docs/agents/meta-state.md"

# 2026-10-12: the seat's wind-down lists every standing alert in meta-state; a bare grep read that
# list as an explanation, so RegistryMirrorDanglingLinks hid from the dig by standing. A mention —
# even in a "Standing, not S9" list — explains nothing; neither does a marker naming another alert
# whose name merely CONTAINS this one.
scenario meta-state-mention-only
am "[$(alert MgmtBeltCheckFailing $((NOW - 30*3600)) '{"check":"talos","job":"mgmt-node","triage":"dig"}')]"
cat > "$REPO_SNAP/docs/agents/meta-state.md" <<'EOF'
  **Standing, not S9:** `LonghornDiskBelowSchedulingFloor` ×2 (FU-093), `MgmtBeltCheckFailing`,
- dig-explained: MgmtBeltCheckFailingX, OtherAlert — a different alert
EOF
go
jqok "a bare meta-state mention (and a marker for a longer name) explains nothing" '.counts.unexplained == 1 and .counts.explained == 0'
rm -f "$REPO_SNAP/docs/agents/meta-state.md"

# The prior findings are what `harvest` REALLY writes: run select, wrap a session block for the
# digest's group in the brief's markers, harvest it with the run's digest (DIG_DIGEST) — never a
# hand-written {alertname, subject} object. That hand-written shape is the one the gate matched
# and no harvested record ever carried: the fixture passed while the live gate re-dug the same
# group four days running (2026-10-06…09).
CFP_ALERT() { alert KubeDeploymentReplicasMismatch "${CFP_ONSET:-$((NOW - 3*86400))}" "$(jq -nc --argjson k "$KSM" --arg d "${1:-cf-api-proxy}" '$k + {namespace:$d, deployment:$d, triage:"dig"}')"; }
prior_from_run() { # <finding-ts-epoch> <verdict> [<pr>] [<related-json>] [<cause>] — harvest a finding for THIS scenario's group 0 → $H/prior.json
  go
  local key; key="$(jq -r '.groups[0].key' "$H/digest.json")"
  # The session's `alerts` prose deliberately names nothing: the stamped members are the key.
  { echo BEGIN-DIG-FINDING
    jq -nc --arg g "$key" --arg v "$2" --arg pr "${3:-}" --argjson rel "${4:-[]}" --arg c "${5:-}" '{schema:"dig-finding/v1", group:$g, alerts:["(the session wrote prose here)"], verdict:$v,
      cause:$c, evidence:[], recommendation:"", pr:$pr, related:$rel, tool_gaps:[]}'
    echo END-DIG-FINDING; } > "$H/prior-dig.log"
  rm -rf "$H/prior-findings"
  DIG_DIGEST="$H/digest.json" DIG_TS="$(iso "$1")" DIG_RUN=dig-x/dig-r1-x bash "$SEL" harvest "$H/prior-dig.log" "$H/prior-findings" >/dev/null 2>&1
  jq -s '.' "$H/prior-findings"/finding-*.json > "$H/prior.json" 2>/dev/null || printf '[]' > "$H/prior.json"
}

scenario explained-prior-dig
am "[$(CFP_ALERT)]"
prior_from_run $((NOW - 2*86400)) cause-found
jq -e '.[0] | has("alertname") | not' "$H/prior.json" >/dev/null 2>&1 && jq -e '.[0].members == [{alertname:"KubeDeploymentReplicasMismatch", subject:"workload:cf-api-proxy/cf-api-proxy"}]' "$H/prior.json" >/dev/null 2>&1 \
  && ok "the harvested record carries the digest's members, no top-level alertname (the real shape)" || bad "harvested prior shape" "$(cat "$H/prior.json")"
go
jqok "a HARVESTED dig finding for the same (alert, subject) 2 days ago explains it (no daily re-dig)" '.counts.unexplained == 0 and (.explained[0].explained_by | startswith("dug "))'

# A cause-found prior explains only the episode it saw: the alert re-firing in an episode that
# STARTED after the finding is dug again (2026-10-28, GoCatalogParseFailed's new vendor cause);
# an `explained` prior keeps its window (a nightly known condition is not re-dug per night).
scenario explained-prior-dig-new-episode
am "[$(CFP_ALERT)]"
prior_from_run $((NOW - 2*86400)) cause-found
CFP_ONSET=$((NOW - 8*3600)); am "[$(CFP_ALERT)]"
go
jqok "a cause-found prior does NOT explain an episode that started after it (the condition is back)" '.counts.unexplained == 1'
am "[$(CFP_ALERT)]"; CFP_ONSET=$((NOW - 3*86400))
scenario explained-prior-dig-new-episode-explained
am "[$(CFP_ALERT)]"
prior_from_run $((NOW - 2*86400)) explained
CFP_ONSET=$((NOW - 8*3600)); am "[$(CFP_ALERT)]"
go
jqok "…an explained prior still does (no per-night re-dig of a known recurring condition)" '.counts.unexplained == 0'
unset CFP_ONSET

scenario explained-prior-dig-stale
am "[$(CFP_ALERT)]"
prior_from_run $((NOW - 9*86400)) unexplained
go
jqok "…but a finding older than the redig window does not (the condition is new again)" '.counts.unexplained == 1'

scenario explained-prior-dig-other-subject
am "[$(CFP_ALERT other)]"
prior_from_run $((NOW - 86400)) cause-found
am "[$(CFP_ALERT)]"
go
jqok "a finding on another SUBJECT of the same alert explains nothing" '.counts.unexplained == 1'

# Findings harvested before the stamp (pre-2026-10-09, still in the bucket) carry only the
# session's `alerts` strings in the brief's "<alertname> (<subject>)" form — the fallback key.
scenario explained-prior-dig-legacy
am "[$(CFP_ALERT)]"
jq -n --arg ts "$(iso $((NOW - 86400)))" '[{schema:"dig-finding/v1", group:"2026-10-03T22:00:00Z|cluster",
  alerts:["KubeDeploymentReplicasMismatch (workload:cf-api-proxy/cf-api-proxy)"], verdict:"unexplained", ts:$ts, run:"dig-x/dig-r1-x"}]' > "$H/prior.json"
go
jqok "a LEGACY (unstamped) finding naming the pair in its alerts strings still explains it" '(.explained[0].explained_by | startswith("dug "))'

scenario explained-prior-dig-legacy-other
am "[$(CFP_ALERT)]"
jq -n --arg ts "$(iso $((NOW - 86400)))" '[{schema:"dig-finding/v1", group:"g", alerts:["KubeDeploymentReplicasMismatch (workload:other/other)"], verdict:"unexplained", ts:$ts}]' > "$H/prior.json"
go
jqok "…and a legacy finding on another subject explains nothing" '.counts.unexplained == 1'

# (5) PRIOR: a selected member carries its earlier finding. The episode rule above still digs a
# new episode after a cause-found prior; the session gets that finding to confirm or refute.
scenario prior-shown-new-episode
am "[$(CFP_ALERT)]"
prior_from_run $((NOW - 2*86400)) cause-found homelab#4242 '[]' "the reflector's lease expired on the old node"
CFP_ONSET=$((NOW - 8*3600)); am "[$(CFP_ALERT)]"
go
# expected values are the prior_from_run inputs above
jqok "a new episode after a cause-found prior is dug, and the member carries that finding: ts, verdict, cause, pr, subject" \
  ".counts.unexplained == 1 and .groups[0].alerts[0].prior == [{finding: \"dig-x/dig-r1-x\", ts: \"$(iso $((NOW - 2*86400)))\", verdict: \"cause-found\",
     subject: \"workload:cf-api-proxy/cf-api-proxy\", cause: \"the reflector's lease expired on the old node\", recommendation: \"\",
     pr: \"homelab#4242\", related: []}]"
cp "$H/digest.json" "$TMP/dig-prior-digest.json"   # the brief-render check (FU-270 section) renders THIS digest
unset CFP_ONSET

# (5) the cap: the newest DIG_PRIOR_SHOW (2), each text cut to DIG_PRIOR_CHARS (600) + "…". Priors
# 8, 9 and 10 days old: outside DIG_REDIG_DAYS (7), so none holds and the member is selected.
scenario prior-shown-capped
am "[$(CFP_ALERT)]"
LONG="$(printf 'x%.0s' $(seq 1 700))"
for d in 8 9 10; do prior_from_run $((NOW - d*86400)) unexplained "" '[]' "${LONG}"; cp "$H/prior.json" "$H/p$d.json"; done
jq -s 'add' "$H/p8.json" "$H/p9.json" "$H/p10.json" > "$H/prior.json"
go
jqok "three earlier findings → the newest two ride, newest first" \
  ".counts.unexplained == 1 and [.groups[0].alerts[0].prior[].ts] == [\"$(iso $((NOW - 8*86400)))\", \"$(iso $((NOW - 9*86400)))\"]"
jqok "…each cause cut to 600 characters plus the ellipsis" '[.groups[0].alerts[0].prior[].cause | length] == [601, 601] and (.groups[0].alerts[0].prior[0].cause | endswith("x…"))'

# The bucket read-back names each finding by its id (<run>/finding-N, every reader's join key): the
# real dig_prior_findings path, through a PATH-stub s5cmd serving a local bucket.
cat > "$BIN/s5cmd" <<'EOF'
#!/bin/bash
# `cp s3://<bucket>/<glob> <dest>/` from $H/bucket, keeping the path below the first wildcard (s5cmd's default)
src="${@: -2:1}"; dst="${@: -1}"; pat="${src#s3://*/}"; pre="${pat%%\**}"
for f in $H/bucket/$pat; do [ -f "$f" ] || continue; r="${f#$H/bucket/$pre}"; mkdir -p "$dst/$(dirname "$r")"; cp "$f" "$dst/$r"; done
EOF
chmod +x "$BIN/s5cmd"
scenario prior-shown-from-bucket
am "[$(CFP_ALERT)]"
prior_from_run $((NOW - 9*86400)) cause-found
mkdir -p "$H/bucket/homelab/dig-$(date -u -d "@$((NOW - 9*86400))" +%Y-%m-%d)/dig-r1-x"
cp "$H/prior-findings/finding-1.json" "$H/bucket/homelab/dig-$(date -u -d "@$((NOW - 9*86400))" +%Y-%m-%d)/dig-r1-x/"
DIG_ENV="-u DIG_PRIOR_FILE AGENT_TS_READER_ID=r AGENT_TS_READER_SECRET=s" go
jqok "a finding read back from the bucket rides with its id (<run>/finding-N)" '.groups[0].alerts[0].prior[0].finding == "dig-x/dig-r1-x/finding-1"'

# (5) subject forms: a class series with identity labels is `alert:<name>{k=v,…}`, a label-less series
# (or an older finding) the bare `alert:<name>`. A finding under one form is SHOWN to the other (never held
# by it — that is the exact key's job); a sibling series' labelled finding is not shown.
scenario prior-shown-other-form
am "[$SER_B]"
for k in 0 1 2 3 4 5 6; do promday "$k" "$(day "$SB")"; done
jq -n --arg t2 "$(iso $((NOW - 2*86400)))" --arg t1 "$(iso $((NOW - 86400)))" '[
  {schema:"dig-finding/v1", group:"g", alerts:["x"], verdict:"cause-found", cause:"bare-form cause", ts:$t2, run:"dig-x/dig-r1-a",
   members:[{alertname:"RetroReportOverdue", subject:"alert:RetroReportOverdue"}]},
  {schema:"dig-finding/v1", group:"g", alerts:["x"], verdict:"explained", cause:"sibling cause", ts:$t1, run:"dig-x/dig-r1-b",
   members:[{alertname:"RetroReportOverdue", subject:"alert:RetroReportOverdue{series=other}"}]}]' > "$H/prior.json"
go
jqok "a firing series is shown the bare-form finding, not held by it, and not shown a sibling series' finding" \
  '.counts.unexplained == 1 and .groups[0].alerts[0].subject == "alert:RetroReportOverdue{series=feedback-triage}"
   and [.groups[0].alerts[0].prior[] | {subject, cause}] == [{subject: "alert:RetroReportOverdue", cause: "bare-form cause"}]'
scenario prior-shown-other-form-quiet
am "[]"
for k in 0 1 2; do promday "$k" "$(day "$SA")"; done
jq -n --arg t "$(iso $((NOW - 2*86400)))" '[{schema:"dig-finding/v1", group:"g", alerts:["x"], verdict:"explained", cause:"labelled cause", ts:$t, run:"dig-x/dig-r1-c",
   members:[{alertname:"RetroReportOverdue", subject:"alert:RetroReportOverdue{series=feedback-triage}"}]}]' > "$H/prior.json"
go
jqok "…and the quiet label-less (bare) candidate is shown a finding written under a labelled series" \
  '.counts.unexplained == 1 and .groups[0].alerts[0].subject == "alert:RetroReportOverdue" and .groups[0].alerts[0].prior[0].cause == "labelled cause"'

# ────────────────────────────────────────────────────────────────────────────────────────────────
# ────────────────────────────────────────────────────────────────────────────────────────────────
# 3b RE-TEST (deep-dig-select.sh header): an issue / follow-up / meta-state explanation is
# selected anyway when the alert fires now ∧ was present on each of the last DIG_RETEST_D (7)
# daily reads ∧ no finding on (alert, subject) within DIG_RETEST_HOLD_D (14) days; marked
# retest, carrying explained_by, grouped apart, ranked after every fresh group. Never a window,
# never a prior finding. The two live shapes come from the REAL 2026-11-19 digest
# (agents/deep-dig-fixtures/homelab/dig-2026-11-19/…/digest.json — its `explained` rows:
# RouterRunModelUnverifiable ← issue #2555, ControlPlaneNodeMemoryLow ← follow-up FU-315, both
# firing, 7/7 days, standing_h 12 / 11 — startsAt reset, so standing_h is not continuity), the
# org search answer and the FU-315 item as they read that night; the alert labels are the rules'
# own (argocd/resources/openrouter-proxy/prometheusrule.yaml, talos-substrate/prometheusrule.yaml).
section "re-test — a stale issue / follow-up / meta-state explanation is dug once per hold"
DFX="$REPO/agents/deep-dig-fixtures"
RD="$DFX/homelab/dig-2026-11-19/dig-r1-20261119T033004Z/digest.json"
real() { jq -c --arg n "$1" '.explained[] | select(.alertname == $n)' "$RD"; }   # the real explained row
RR_L='{"rail":"opencode-go","stack":"platform","role":"worker","requested":"glm-5","severity":"warning","triage":"dig"}'
CP_L='{"node":"wk-metal-02","instance":"192.168.2.183:9100","job":"node-exporter","severity":"warning","triage":"dig"}'
rr_alert() { alert RouterRunModelUnverifiable $((NOW - $(real RouterRunModelUnverifiable | jq .standing_h) * 3600)) "$RR_L"; }
cp_alert() { alert ControlPlaneNodeMemoryLow $((NOW - $(real ControlPlaneNodeMemoryLow | jq .standing_h) * 3600)) "$CP_L"; }
all_days() { # <series-labels-json>… on every day 0..6, minus the days named in $SKIP
  local k; for k in 0 1 2 3 4 5 6; do case " ${SKIP:-} " in *" $k "*) continue;; esac
    promday "$k" "$(day "$@")"; done; }
RR_S="$(jq -c '. + {alertname:"RouterRunModelUnverifiable", alertstate:"firing"}' <<< "$RR_L")"
CP_S="$(jq -c '. + {alertname:"ControlPlaneNodeMemoryLow", alertstate:"firing"}' <<< "$CP_L")"
# FU-315 as it read that night carried no marker — it held the alert by naming it, the rule before
# 2026-12-29. The marker line a migration would add is appended, so the item explains it TODAY's way.
FU315_WHY="the X250 cannot take the VMs' 5000MiB limit; restart per refill or move the CP role."
fu315() { printf '# follow-ups\n## open\n' > "$REPO_SNAP/docs/follow-ups.md"; cat "$DFX/fu-315.txt" >> "$REPO_SNAP/docs/follow-ups.md"
  printf '      `dig-explained: ControlPlaneNodeMemoryLow` — %s\n' "$FU315_WHY" >> "$REPO_SNAP/docs/follow-ups.md"; }

[ -s "$RD" ] && [ "$(real RouterRunModelUnverifiable | jq -r .explained_by)" = "issue teststuffstash/homelab#2555" ] \
  && [ "$(real ControlPlaneNodeMemoryLow | jq -r .explained_by)" = "follow-up FU-315" ] \
  && ok "the real 2026-11-19 digest is on disk with both standing explanations (a missing fixture is not a pass)" || bad "re-test fixture" "$RD"

scenario retest-live-shapes
am "[$(rr_alert), $(cp_alert)]"; all_days "$RR_S" "$CP_S"
cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"; fu315
go
jqok "both live shapes are selected as re-tests (7/7 days, firing, no finding in 14 d)" \
  '.counts.retests == 2 and .counts.explained == 0 and ([.groups[] | select(.retest)] | length) == 2'
jqok "…each carries its explaining record verbatim (the session reads it, tests its claim)" \
  "[.groups[].alerts[] | {alertname, subject, by: .retest.explained_by}] | sort_by(.alertname) == [
     {alertname: \"ControlPlaneNodeMemoryLow\", subject: $(real ControlPlaneNodeMemoryLow | jq .subject), by: \"follow-up FU-315: $FU315_WHY\"},
     {alertname: \"RouterRunModelUnverifiable\", subject: \"alert:RouterRunModelUnverifiable{rail=opencode-go,requested=glm-5,role=worker,stack=platform}\", by: \"issue teststuffstash/homelab#2555\"}]"
jqok "…in groups of their own (key retest|…)" '(.groups | length) == 2 and all(.groups[]; .key | startswith("retest|"))'
want "…and the summary line says RE-TEST with the record" "RE-TEST ← issue teststuffstash/homelab#2555"

scenario retest-meta-state
am "[$(rr_alert)]"; all_days "$RR_S"
printf -- '- `dig-explained: RouterRunModelUnverifiable` — latch self-clears in 7 d.\n' > "$REPO_SNAP/docs/agents/meta-state.md"
go
jqok "a dig-explained: line is the third re-testable kind" '.groups[0].retest and .groups[0].alerts[0].retest.explained_by == "meta-state: latch self-clears in 7 d."'
rm -f "$REPO_SNAP/docs/agents/meta-state.md"

scenario retest-hold
am "[$(rr_alert)]"; all_days "$RR_S"; cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"
prior_from_run $((NOW - 10*86400)) explained    # 10 d: outside DIG_REDIG_DAYS (7), inside the 14-d hold
go
jqok "a finding on (alert, subject) 10 days ago holds the re-test: explained by the issue again, nothing selected" \
  '.counts.selected == 0 and .explained[0].explained_by == "issue teststuffstash/homelab#2555"'
scenario retest-hold-expired
am "[$(rr_alert)]"; all_days "$RR_S"; cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"
prior_from_run $((NOW - 15*86400)) explained
jq -e '.[0].members | length > 0' "$H/prior.json" >/dev/null 2>&1 || bad "re-test hold prior" "the harvested prior carries no members"
go
jqok "…past the 14-d hold it is re-tested again (once per hold)" '.counts.retests == 1'

scenario retest-window
am "[$(rr_alert)]"; all_days "$RR_S"; cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"
jq -n --arg u "$(iso $((NOW + 3600)))" '{data:{"w-1":({id:"w-rr", until:$u, reason:"r", alerts:["RouterRunModelUnverifiable"]} | tojson)}}' > "$H/window.json"
go
jqok "a declared window is never re-tested (present-tense, lease-bound)" '.counts.selected == 0 and (.explained[0].explained_by | startswith("window w-rr"))'

scenario retest-not-continuous
am "[$(rr_alert)]"; SKIP=3 all_days "$RR_S"; cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"
go
jqok "6 of 7 days is not continuous: the issue still explains it" '.counts.selected == 0 and .explained[0].explained_by == "issue teststuffstash/homelab#2555"'
am '[]'; all_days "$RR_S"
go
# Until 2026-12-29 this asserted "…nor is 7/7 days but quiet NOW" (not selected). 3b's quiet arm
# reverses it on purpose: quiet now on ≥ 4 of 7 reads IS a re-test.
jqok "7/7 days but quiet NOW is a re-test since the quiet arm (was: not selected)" '.counts.retests == 1 and .groups[0].alerts[0].firing == false'
rm -f "$H"/prom/day-*.json; SKIP="1 2 4 6" all_days "$RR_S"     # quiet, 3 of 7: a candidate (≥ DIG_RECUR_DAYS), under the quiet bar (4)
go
jqok "…nor is quiet NOW on 3 of 7 days (the quiet arm needs ≥ DIG_RETEST_QUIET_D = 4)" '.counts.selected == 0 and .counts.explained == 1 and .explained[0].firing == false'

# 3b's QUIET arm (the 2026-12-29 audit, R1): an alert that fires in episodes is never firing at the
# 03:30Z read, so the firing arm alone never re-tested one. Quiet now ∧ present on ≥ 4 of the last
# 7 daily reads (DIG_RETEST_QUIET_D, the header's default) ∧ no finding within the hold → re-test.
scenario retest-quiet-recurring
am '[]'; SKIP="2 4 6" all_days "$RR_S"; cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"
go
jqok "a QUIET alert present on 4 of 7 days, held by an issue, is selected as a re-test" \
  '.counts.retests == 1 and .counts.explained == 0 and .groups[0].retest and .groups[0].alerts[0].retest.explained_by == "issue teststuffstash/homelab#2555"'
jqok "…keyed on the quiet candidate's labelled subject, its series', onset 'recurring', grouped apart" \
  '.groups[0].alerts[0].subject == "alert:RouterRunModelUnverifiable{rail=opencode-go,requested=glm-5,role=worker,stack=platform}" and .groups[0].alerts[0].firing == false and (.groups[0].key | startswith("retest|recurring|"))'
jqok "…and the digest states the quiet bar it used" '.params.retest_quiet_d == 4'
# Its own finding then holds it for DIG_RETEST_HOLD_D — the firing form too: one series, one key.
prior_from_run $((NOW - 10*86400)) explained    # harvested from the quiet re-test above
jq -e '.[0].members == [{alertname:"RouterRunModelUnverifiable", subject:"alert:RouterRunModelUnverifiable{rail=opencode-go,requested=glm-5,role=worker,stack=platform}"}]' "$H/prior.json" >/dev/null 2>&1 \
  && ok "the quiet re-test's harvested finding carries the labelled subject" || bad "quiet re-test prior" "$(cat "$H/prior.json")"
go
jqok "…held afterwards: 10 d later the same quiet shape is explained by the issue again, nothing selected" \
  '.counts.selected == 0 and .explained[0].explained_by == "issue teststuffstash/homelab#2555"'
am "[$(rr_alert)]"; all_days "$RR_S"
go
jqok "…and the FIRING 7/7 re-test of the same alert (same labelled subject) is held by that finding too" \
  '.counts.selected == 0 and (.explained[0].subject | startswith("alert:RouterRunModelUnverifiable{")) and .explained[0].explained_by == "issue teststuffstash/homelab#2555"'
DIG_ENV="DIG_RETEST_HOLD_D=9" go
jqok "…until its hold expires (the finding is 10 d old, hold 9 d)" '.counts.retests == 1'

scenario retest-quiet-held-by-firing
am "[$(rr_alert)]"; all_days "$RR_S"; cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"
prior_from_run $((NOW - 10*86400)) explained    # a FIRING re-test's finding: the labelled subject
jq -e '.[0].members[0].subject | startswith("alert:RouterRunModelUnverifiable{")' "$H/prior.json" >/dev/null 2>&1 \
  && ok "the firing re-test's harvested finding carries the labelled subject" || bad "firing re-test prior" "$(cat "$H/prior.json")"
am '[]'; rm -f "$H"/prom/day-*.json; SKIP="2 4 6" all_days "$RR_S"
go
jqok "a firing series' re-test finding holds the quiet re-test of the same series (same subject)" \
  '.counts.selected == 0 and .explained[0].subject == "alert:RouterRunModelUnverifiable{rail=opencode-go,requested=glm-5,role=worker,stack=platform}"'
am "[$(alert RouterRunModelUnverifiable $((NOW - 12*3600)) '{"rail":"opencode-go","stack":"platform","role":"worker","requested":"kimi-k3","severity":"warning","triage":"dig"}')]"
all_days "$RR_S" "$(jq -c '.requested = "kimi-k3"' <<< "$RR_S")"
go
jqok "…but never ANOTHER labelled series: a firing kimi-k3 series is re-tested on its own hold" \
  '.counts.retests == 1 and (.groups[0].alerts[0].subject | contains("requested=kimi-k3"))'

# An alert with no identity labels keys the same bare subject firing or quiet — exact match, as before.
scenario retest-quiet-unlabelled
RO_L='{"severity":"warning","triage":"dig","platform_machinery":"true"}'
RO_S="$(jq -c '. + {alertname:"RetroReportOverdue", alertstate:"firing"}' <<< "$RO_L")"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":3166,"title":"RetroReportOverdue: the oracle retro group"}]' > "$H/gh-search.json"
am '[]'; SKIP="1 3" all_days "$RO_S"
go
jqok "an unlabelled class alert, quiet on 5 of 7, held by an issue: a re-test on its bare subject" \
  '.counts.retests == 1 and .groups[0].alerts[0].subject == "alert:RetroReportOverdue"'
prior_from_run $((NOW - 3*86400)) explained
am "[$(alert RetroReportOverdue $((NOW - 30*3600)) "$RO_L")]"; all_days "$RO_S"
go
jqok "…its firing form keys the same bare subject, so the finding explains it outright (prior dig, as before)" \
  '.counts.selected == 0 and .explained[0].subject == "alert:RetroReportOverdue" and (.explained[0].explained_by | startswith("dug "))'

# The live shape the audit named: NodeDiskIOSaturation on nx-01's BC711, quiet at every 03:30Z read,
# present on 3–6 of 7 days through December, held by FU-093's bare "Next: read … after the trim".
scenario nodediskio-nx01-live-shape
NDIO_S='{"alertname":"NodeDiskIOSaturation","alertstate":"firing","container":"node-exporter","device":"nvme1n1","endpoint":"http-metrics","instance":"192.168.2.58:9100","job":"node-exporter","namespace":"monitoring","pod":"kube-prometheus-stack-prometheus-node-exporter-x","service":"kube-prometheus-stack-prometheus-node-exporter","severity":"warning"}'
am '[]'; SKIP="1 3 5" all_days "$NDIO_S"
cat > "$REPO_SNAP/docs/follow-ups.md" <<'EOF'
## open
- [ ] **FU-093** — **Storage-tier ledger + metering: POINTER.** **Next:** (b) metal
      fstrim for the image store; read nx-01 `nvme1n1` `NodeDiskIOSaturation` after the trim; (c) hg5d …
EOF
go
jqok "FU-093's bare mention no longer explains NodeDiskIOSaturation on nx-01: a FRESH candidate (no re-test)" \
  '.counts.explained == 0 and .counts.retests == 0 and .groups[0].alerts[0].subject == "instance:192.168.2.58:9100" and (.groups[0].retest | not)'
printf -- '      dig-explained: NodeDiskIOSaturation — CI write bursts on the BC711; hourly fstrim did not stop them.\n' >> "$REPO_SNAP/docs/follow-ups.md"
go
jqok "…with a marker it is explained, and quiet on 4 of 7 it is re-tested carrying that record" \
  '.counts.retests == 1 and .groups[0].alerts[0].retest.explained_by == "follow-up FU-093: CI write bursts on the BC711; hourly fstrim did not stop them."'
rm -f "$REPO_SNAP/docs/follow-ups.md"

scenario retest-fresh-first
am "[$(rr_alert), $(alert KubeDeploymentReplicasMismatch $((NOW - 8*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"cf-api-proxy", deployment:"cf-api-proxy", triage:"dig"}')")]"
all_days "$RR_S"; cp "$DFX/gh-search-RouterRunModelUnverifiable.json" "$H/gh-search.json"
DIG_ENV="DIG_MAX_GROUPS=1" go
jqok "with one slot the FRESH group is selected and the re-test is deferred by name (fresh first)" \
  '.groups[0].retest == false and .groups[0].alerts[0].alertname == "KubeDeploymentReplicasMismatch" and .deferred[0].retest == true'
rm -f "$REPO_SNAP/docs/follow-ups.md"

grep -q 'retest: true' "$YAML" && grep -q 'retest.explained_by' "$YAML" \
  && ok "the dig brief carries the re-test rule (deep-dig-argo.yaml)" || bad "re-test brief" "no retest rule in $YAML"

section "grouping — onset and host are the correlation keys; the cap defers, never drops"

scenario group-same-onset-host
T0=$((NOW - 12*3600))
am "[$(alert NodeMemoryMajorPagesFaults $((T0 + 600)) '{"instance":"192.168.2.182:9100","job":"node-exporter","container":"node-exporter","namespace":"monitoring","triage":"dig"}'), \
     $(alert NodeDiskIOSaturation $((T0 + 1500)) '{"instance":"192.168.2.182:9100","job":"node-exporter","container":"node-exporter","namespace":"monitoring","triage":"dig"}'), \
     $(alert NodeDiskIOSaturation $((T0 + 1500)) '{"instance":"192.168.2.186:9100","job":"node-exporter","container":"node-exporter","namespace":"monitoring","triage":"dig"}')]"
go
jqok "two alerts on one host inside one onset bucket are ONE group" '(.groups | map(select(.host == "192.168.2.182")) | length) == 1 and (.groups[] | select(.host == "192.168.2.182") | .alerts | length) == 2'
jqok "the same alert on another host is its own group" '(.groups | map(select(.host == "192.168.2.186")) | length) == 1'
jqok "the larger group ranks first" '.groups[0].host == "192.168.2.182"'
jqok "the group key is onset|host" '.groups[0].key == (.groups[0].onset + "|" + .groups[0].host)'

scenario group-different-onset
am "[$(alert NodeMemoryMajorPagesFaults $((NOW - 30*3600)) '{"instance":"192.168.2.182:9100","job":"node-exporter","container":"node-exporter","triage":"dig"}'), \
     $(alert NodeDiskIOSaturation $((NOW - 7*3600)) '{"instance":"192.168.2.182:9100","job":"node-exporter","container":"node-exporter","triage":"dig"}')]"
go
jqok "the same host with onsets a day apart is two groups (two stories)" '.counts.groups == 2'

# Alertmanager's startsAt carries FRACTIONAL seconds ("…:50.72Z"), which jq's fromdateiso8601 does
# not parse — the onset used to fall back to NOW, so every firing alert landed in the run's own hour
# bucket (2026-10-20's digest: a 7 h-standing alert with onset 03:00, the run's hour).
scenario group-fractional-startsAt
T0=$((NOW - 12*3600))
am "$(printf '[%s,%s]' "$(alert NodeMemoryMajorPagesFaults $((T0 + 600)) '{"node":"n9","triage":"dig"}')" \
                       "$(alert NodeDiskIOSaturation $((NOW - 30*3600)) '{"node":"n9","triage":"dig"}')" \
      | jq -c 'map(.startsAt |= sub("Z$"; ".72Z"))')"
go
jqok "a fractional startsAt keeps its REAL onset bucket (not the run's)" '[.groups[].onset] | index("'"$(iso $(( (T0 + 600) / 3600 * 3600 )))"'") != null'
# The image's jq 1.6 adds the local daylight-saving offset in fromdateiso8601, so the bucket above
# is right only in UTC. This toolchain's jq has no such offset, so the pin is the guard itself:
# the selector exports TZ=UTC before any function is defined or run.
[ "$(grep -n '^export TZ=UTC$' "$SEL" | head -1 | cut -d: -f1)" -lt "$(grep -n '^[a-z_]*() {' "$SEL" | head -1 | cut -d: -f1)" ] 2>/dev/null \
  && ok "the selector computes in UTC whatever TZ it is started with" || bad "selector TZ" "no 'export TZ=UTC' ahead of the first function in $SEL"
jqok "…so two onsets a day apart on one host stay two groups" '.counts.groups == 2'

# group-keys — the responder's `now`-lane use of the same key (one session per group, 2026-10-20).
scenario group-keys-mode
printf '%s' '{"alerts":[
 {"status":"firing","fingerprint":"k1","startsAt":"2026-10-20T01:31:50.72Z","labels":{"alertname":"KubePodNotReady","namespace":"garage","pod":"garage-0","job":"kube-state-metrics","triage":"now"}},
 {"status":"firing","fingerprint":"k2","startsAt":"2026-10-20T01:31:51.10Z","labels":{"alertname":"KubePodNotReady","namespace":"loki","pod":"alloy-mr2sh","job":"kube-state-metrics","triage":"now"}},
 {"status":"firing","fingerprint":"k3","startsAt":"2026-10-20T01:31:50Z","labels":{"alertname":"NodeNotReady","node":"hp-01","triage":"now"}},
 {"status":"firing","fingerprint":"k4","labels":{"alertname":"KubePodNotReady","namespace":"x","pod":"y","job":"kube-state-metrics","triage":"now"}},
 {"status":"firing","fingerprint":"k5","startsAt":"2026-10-20T01:31:50Z","labels":{"alertname":"CiliumUnreachableNodes","triage":"dig"}},
 {"status":"resolved","fingerprint":"k6","startsAt":"2026-10-20T01:31:50Z","labels":{"alertname":"KubePodNotReady","namespace":"z","pod":"z","triage":"now"}}]}' \
  | DIG_REPO="$REPO_SNAP" bash "$SEL" group-keys > "$H/keys.tsv" 2>/dev/null
k() { awk -F'\t' -v f="$1" '$1 == f { print $2 }' "$H/keys.tsv"; }
[ "$(k k1)" = "2026-10-20T01:00:00Z|cluster" ] && [ "$(k k1)" = "$(k k2)" ] \
  && ok "two kube-state pod alerts, same onset hour → one key (host 'cluster', the dig's rule)" || bad "group-keys same group" "k1=$(k k1) k2=$(k k2)"
[ "$(k k3)" = "2026-10-20T01:00:00Z|hp-01" ] && ok "a node-labelled alert keys to its node" || bad "group-keys node host" "k3=$(k k3)"
[ "$(k k4)" = "solo:k4" ] && ok "no startsAt → solo key (groups with nothing)" || bad "group-keys solo" "k4=$(k k4)"
grep -q $'^k5\t' "$H/keys.tsv" && bad "group-keys skips dig" "k5 listed" || ok "triage:dig never forms a responder group"
grep -q $'^k6\t' "$H/keys.tsv" && bad "group-keys skips resolved" "k6 listed" || ok "a resolved alert is not a member"
[ "$(awk -F'\t' '$1 == "k1" { print $4 }' "$H/keys.tsv")" = "workload:garage/garage-0" ] \
  && ok "…and the subject column is the responder's own cascade" || bad "group-keys subject" "$(cat "$H/keys.tsv")"

scenario group-cap-defers
am "[$(alert A1 $((NOW - 50*3600)) '{"node":"n1","triage":"dig"}'), $(alert A2 $((NOW - 40*3600)) '{"node":"n2","triage":"dig"}'), $(alert A3 $((NOW - 30*3600)) '{"node":"n3","triage":"dig"}')]"
DIG_ENV="DIG_MAX_GROUPS=2" go
jqok "with the cap at 2, two groups are selected" '.counts.selected == 2 and (.groups | length) == 2'
jqok "…and the third is DEFERRED, named, not dropped" '(.deferred | length) == 1 and (.deferred[0].alerts[0] | startswith("A3"))'
jqok "…longest-standing first among equal sizes" '.groups[0].alerts[0].alertname == "A1"'
want "the summary names the deferred group" "deferred"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "recurrence is counted per (alertname, subject), never per alertname (homelab#5403)"

wf() { jq -nc --arg r "$1" --arg w "$2" '{alertname:"GithubWorkflowRunFailed", alertstate:"firing", repo:$r, workflow:$w, severity:"warning", triage:"dig"}'; }
WF_CI="$(wf homelab CI)"; WF_BI="$(wf agent-runtime build-image)"
wf_days() { # <k of the days that also hold build-image>…
  local k; for k in 0 1 2 3 4 5 6; do case " $* " in *" $k "*) promday "$k" "$(day "$WF_CI" "$WF_BI")";; *) promday "$k" "$(day "$WF_CI")";; esac; done; }

scenario key-quiet-workflow
am '[]'; wf_days 3
go
jqok "quiet: homelab/CI on 7/7 is the one candidate (days 7), agent-runtime/build-image on 1 is none" \
  '.counts.candidates == 1 and [.groups[].alerts[] | {subject, days_present}] == [{subject: "workflow:homelab/CI", days_present: 7}] and .spread == []'

scenario key-firing-not-standing
am "[$(alert GithubWorkflowRunFailed $((NOW - 2*3600)) '{"repo":"agent-runtime","workflow":"build-image","triage":"dig"}')]"; wf_days 0
go
jqok "firing 2h and on 1 read: not a candidate on homelab/CI's 7 days; CI's quiet candidate is not hidden by it" \
  '[.groups[].alerts[] | {subject, firing}] == [{subject: "workflow:homelab/CI", firing: false}]'
wf_days 0 1 2
go
jqok "…firing 2h and on 3 reads itself, it is one, with its own count" \
  '[.groups[].alerts[] | select(.firing) | {subject, days_present}] == [{subject: "workflow:agent-runtime/build-image", days_present: 3}]'

scenario key-quiet-per-node
am '[]'
nr() { printf '{"alertname":"NodeRebooted","alertstate":"firing","node":"%s","job":"%s","severity":"warning","triage":"dig"}' "$1" "${2:-a}"; }
for k in 0 1 2; do promday "$k" "$(day "$(nr n1)" "$(nr n1 b)" "$(nr n2)")"; done
go
jqok "two nodes on 3 reads each are two candidates; two series of one key in one read are one day" \
  '[.groups[].alerts[] | {subject, host, days_present}] | sort_by(.subject) == [{subject: "node:n1", host: "n1", days_present: 3}, {subject: "node:n2", host: "n2", days_present: 3}]'

scenario key-spread
fs() { printf '{"alertname":"%s","alertstate":"firing","instance":"%s:9100","job":"node-exporter","severity":"%s"}' "$1" "$2" "$3"; }
F=NodeFilesystemAlmostOutOfSpace
am '[]'
promday 0 "$(day "$(fs $F h1 warning)")"
promday 1 "$(day "$(fs $F h1 warning)")"
promday 2 "$(day "$(fs $F h2 warning)")"
promday 3 "$(day "$(fs $F h3 critical)")"
go
jqok "keys recurring only together are listed in spread — the critical (now) key adds neither day nor key" \
  '.spread == [{alertname: "NodeFilesystemAlmostOutOfSpace", days_present: 3, keys: [{subject: "instance:h1:9100", days_present: 2}, {subject: "instance:h2:9100", days_present: 1}]}]'
jqok "…in no group and no count" '.groups == [] and .counts.candidates == 0'
want "…and the summary names it" "spread NodeFilesystemAlmostOutOfSpace: 3/7d"
rm -f "$H"/prom/day-*.json
for k in 0 1 2; do promday "$k" "$(day "$(fs $F "h$k" critical)")"; done
go
jqok "a name with no dig key is never listed" '.spread == [] and .counts.candidates == 0'

scenario key-retest-hold-exact
am "[$SER_B]"
printf '[{"repository":{"nameWithOwner":"teststuffstash/homelab"},"number":3166,"title":"RetroReportOverdue: the oracle retro group"}]' > "$H/gh-search.json"
for k in 0 1 2 3 4 5 6; do promday "$k" "$(day "$SB")"; done
jq -n --arg t "$(iso $((NOW - 10*86400)))" '[{schema:"dig-finding/v1", group:"g", alerts:["x"], verdict:"explained", ts:$t, run:"dig-x/dig-r1-a",
  members:[{alertname:"RetroReportOverdue", subject:"alert:RetroReportOverdue"}]}]' > "$H/prior.json"
go
jqok "a finding on the label-less series does not hold the re-test of {series=…}" \
  '.counts.retests == 1 and .groups[0].alerts[0].subject == "alert:RetroReportOverdue{series=feedback-triage}"'

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "rule #6 — unreadable reads fail in the safe direction"

scenario am-unreadable
rm -f "$H/am.json"
go
[ "$RC" -ne 0 ] && ok "an unreadable Alertmanager is exit non-zero (no digest, no silent empty run)" || bad "AM unreadable → non-zero" "rc=$RC"
want "…and says so" "PROBE_FAILED"

scenario prom-day-missing
am "[$(alert KubeDeploymentReplicasMismatch $((NOW - 8*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"x", deployment:"x", triage:"dig"}')")]"
go
jqok "missing Prometheus days degrade to zero recurrence, the standing alert still qualifies" '.counts.unexplained == 1 and .groups[0].alerts[0].days_present == 0'
want "…with a note per unreadable day" "unreadable"

scenario digest-shape
am "[$(alert KubeDeploymentReplicasMismatch $((NOW - 8*3600)) "$(jq -nc --argjson k "$KSM" '$k + {namespace:"x", deployment:"x", triage:"dig"}')" '{"summary":"x mismatch","description":"read the rollout"}')]"
go
jqok "the digest carries its schema, timestamp and params" '.schema == "deep-dig-digest/v1" and .ts == "2026-10-04T06:00:00Z" and .params.standing_h == 6'
jqok "…and each alert's labels + annotations (the rule author's runbook hints ride along)" '.groups[0].alerts[0].annotations.description == "read the rollout" and .groups[0].alerts[0].labels.deployment == "x"'

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "harvest — the session's finding blocks become records, invalid ones are dropped loudly"

scenario harvest-ok
cat > "$H/dig.log" <<'EOF'
Looking at group one...
BEGIN-DIG-FINDING
{"schema":"dig-finding/v1","group":"2026-10-03T18:00:00Z|192.168.2.182","alerts":["NodeMemoryMajorPagesFaults (instance:192.168.2.182:9100)"],"verdict":"cause-found","cause":"the X240's 8 GB with a Longhorn rebuild","evidence":["prometheus node_memory → 95%"],"recommendation":"","pr":"","related":[],"tool_gaps":[]}
END-DIG-FINDING
some prose
BEGIN-DIG-FINDING
{"schema":"dig-finding/v1","group":"recurring|192.168.2.51","alerts":["NodeRebooted (instance:192.168.2.51:9100)"],"verdict":"explained","cause":"","evidence":[],"recommendation":"","pr":"","related":["FU-247"],"tool_gaps":[]}
END-DIG-FINDING
BEGIN-DIG-FINDING
{"schema":"dig-finding/v1","group":"x","verdict":"maybe"}
END-DIG-FINDING
EOF
jq -n '{schema:"deep-dig-digest/v1", groups:[{key:"2026-10-03T18:00:00Z|192.168.2.182", alerts:[
  {alertname:"NodeMemoryMajorPagesFaults", subject:"instance:192.168.2.182:9100", standing_h:12},
  {alertname:"NodeDiskIOSaturation", subject:"instance:192.168.2.182:9100", standing_h:11}]}]}' > "$H/digest.json"
DIG_DIGEST="$H/digest.json" DIG_TS=2026-10-04T06:30:00Z DIG_RUN=dig-2026-10-04/dig-r1-x bash "$SEL" harvest "$H/dig.log" "$H/findings" > "$H/h.out" 2> "$H/h.err"; RC=$?
[ "$RC" -eq 0 ] && ok "harvest exits 0 when at least one block validates" || bad "harvest rc" "rc=$RC"
[ "$(ls "$H/findings"/finding-*.json 2>/dev/null | wc -l | tr -d ' ')" = "2" ] && ok "two valid blocks → two finding files" || bad "finding count" "$(ls "$H/findings")"
jq -e '.ts == "2026-10-04T06:30:00Z" and .run == "dig-2026-10-04/dig-r1-x" and .verdict == "cause-found"' "$H/findings/finding-1.json" >/dev/null 2>&1 \
  && ok "the record carries ts + run beside the session's fields" || bad "finding-1 shape" "$(cat "$H/findings/finding-1.json")"
jq -e '.members == [{alertname:"NodeMemoryMajorPagesFaults", subject:"instance:192.168.2.182:9100"}, {alertname:"NodeDiskIOSaturation", subject:"instance:192.168.2.182:9100"}]' "$H/findings/finding-1.json" >/dev/null 2>&1 \
  && ok "the record is stamped with ALL its digest group's members (the shell's key, not the session's alerts prose)" || bad "finding-1 members" "$(cat "$H/findings/finding-1.json")"
grep -q 'finding-2.*not a group of the run.s digest' "$H/h.err" && jq -e '.members == []' "$H/findings/finding-2.json" >/dev/null 2>&1 \
  && ok "a block whose group is not in the digest is kept, unstamped, and said so" || bad "unknown group stamp" "$(cat "$H/h.err")"
grep -q 'did not validate' "$H/h.err" && ok "the block with an unknown verdict is dropped LOUDLY" || bad "invalid block dropped loudly" "$(cat "$H/h.err")"
grep -q '2 finding(s) written .* (1 dropped)' "$H/h.out" && ok "…and the summary counts both" || bad "harvest summary" "$(cat "$H/h.out")"

scenario harvest-none
printf 'the session died before its first turn\n' > "$H/dig.log"
bash "$SEL" harvest "$H/dig.log" "$H/findings" > "$H/h.out" 2>&1; RC=$?
[ "$RC" -ne 0 ] && ok "no block at all → non-zero (the workflow log says the transcript is the only record)" || bad "harvest none rc" "rc=$RC"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "FU-198 — the retry must not hold the subscription semaphore"
# The `dig` retry exists to wait out a gateway defer — i.e. to wait for CAPACITY — so a backoff that
# holds a slot is the defect (the same class #2563 fixes for `respond`; here the lock sat one level
# up, on `workflowSpec.synchronization`, and was held through every backoff). Whether Argo releases
# a template-level lock during a backoff was asserted, not observed, so the release is made
# STRUCTURAL: the retry lives on a wrapper steps template, the semaphore on the leaf it calls, and
# every attempt is a fresh node that acquires and releases. These assertions are the invariant —
# putting `retryStrategy` back on the synchronized template, moving the semaphore up onto the
# wrapper, or back to the workflow, reds here.
CW='select(.kind == "CronWorkflow")'
# yq prints a `---` separator for each non-matching document; drop them.
yqw() { yq -r "$CW | $1" "$YAML" | grep -v -e '^---$' -e '^$'; }
[ "$(yqw '.spec.workflowSpec.synchronization // "none"')" = none ] \
  && ok "no WORKFLOW-level semaphore (it would be held through every retry backoff)" || bad "FU-198 semaphore placement" "workflowSpec.synchronization is set"
_sync="$(yqw '.spec.workflowSpec.templates[] | select(.synchronization != null) | .name')"
[ "$_sync" = dig ] \
  && ok "exactly one template is synchronized, and it is the dig leaf" || bad "FU-198 semaphore placement" "synchronized templates: '$_sync'"
[ "$(yqw '.spec.workflowSpec.templates[] | select(.synchronization != null) | .synchronization.semaphores[0].configMapKeyRef.name')" = subscription-capacity ] \
  && ok "…and it is the subscription-capacity semaphore" || bad "FU-198 semaphore placement" "the synchronized template does not take subscription-capacity"
[ "$(yqw '.spec.workflowSpec.templates[] | select(.synchronization != null) | .retryStrategy // "none"')" = none ] \
  && ok "the template holding the semaphore carries NO retryStrategy (no backoff can hold a slot)" || bad "FU-198 retry placement" "the synchronized template still carries a retryStrategy"
[ "$(yqw '.spec.workflowSpec.templates[] | select(.name == "dig-retry") | .retryStrategy.limit')" = 3 ] \
  && ok "the retry lives on the dig-retry wrapper (limit 3)" || bad "FU-198 retry placement" "dig-retry has no retryStrategy"
_retry_backoff="$(yqw '.spec.workflowSpec.templates[] | select(.name == "dig-retry") | .retryStrategy.backoff | [.duration, .factor] | join("x")')"
[ "$_retry_backoff" = "30mx2" ] \
  && ok "…with the original backoff preserved (30m, factor 2)" || bad "FU-198 retry placement" "backoff=$_retry_backoff"
[ "$(yqw '.spec.workflowSpec.templates[] | select(.name == "dig-retry") | .synchronization // "none"')" = none ] \
  && ok "…and the wrapper itself takes no semaphore" || bad "FU-198 semaphore placement" "dig-retry is synchronized"
# The caller edge, both halves: the entrypoint must be the wrapper, and the wrapper's step the leaf.
# Without the first the retry is gone; without the second the dig never runs.
[ "$(yqw '.spec.workflowSpec.entrypoint')" = dig-retry ] \
  && ok "the entrypoint is the retry wrapper" || bad "FU-198 caller edge" "entrypoint=$(yqw '.spec.workflowSpec.entrypoint')"
[ "$(yqw '.spec.workflowSpec.templates[] | select(.name == "dig-retry") | .steps[][] | .template')" = dig ] \
  && ok "…and the wrapper's step calls the dig leaf" || bad "FU-198 caller edge" "dig-retry does not call dig"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "homelab#5324 — the four gateway lanes carry no old-proxy address and no ref: credential"
for _m in deep-dig fix-debounce island-intake island-rules-digest; do
  _f="$REPO/agents/coordinator/$_m-argo.yaml"
  grep -qE 'openrouter-proxy|ANTHROPIC_(BASE_URL|AUTH_TOKEN)|AGENT_GATEWAY,|subscription-latch|resolve-model' "$_f" \
    && bad "$_m: no way back to the old proxy" "$(grep -nE 'openrouter-proxy|ANTHROPIC_(BASE_URL|AUTH_TOKEN)|AGENT_GATEWAY,|subscription-latch|resolve-model' "$_f")" \
    || ok "$_m: no way back to the old proxy"
done

section "FU-270 — the dig's session is admitted by the agent-gateway (the manifest's script, run)"
# The gateway rollout (#1640/#1769, rulings 2026-11-01): the dig acts for the platform, so its ONE
# session admits as stack platform, role responder, through agents/gateway-admit.sh's unbound lane
# shape; the dispatch env is the only LLM address and credential the claude call has (homelab#5324).
# Anything but a dispatch — a defer, a refusal before a request, a fail-closed — is exit 1 → Argo's
# retry, and no session. The script is EXTRACTED
# from the manifest (island-intake-test.sh's seams: /tmp and the clone path redirected; the clone and
# the selector stubbed — the selection is not what is under test).
yq -r "$CW | .spec.workflowSpec.templates[] | select(.name == \"dig\") | .container.args[0]" "$YAML" \
  | sed -e "s#/tmp/#$TMP/dr/#g" -e "s#/work/homelab#$TMP/dw/homelab#g" > "$TMP/dig-script.sh"   # /tmp/ FIRST: $TMP is under /tmp
DBIN="$TMP/dbin"; mkdir -p "$DBIN"
cat > "$DBIN/git" <<EOF
#!/bin/bash
[ -n "\${STUB_GIT_ACTIVE:-}" ] && { echo "git stub re-entered" >&2; exit 97; }; export STUB_GIT_ACTIVE=1
dest="\${@: -1}"; mkdir -p "\$dest"; (cd "$REPO" && $(command -v git) ls-files -z | tar --null -T - -cf -) | (cd "\$dest" && tar -xf -)
cat > "\$dest/agents/deep-dig-select.sh" <<'SEL'
#!/bin/bash
case "\$1" in
  select) if [ -s "$TMP/dig-render-digest.json" ]; then cp "$TMP/dig-render-digest.json" "\$3"; else   # a REAL selector digest, for the brief render
          jq -n '{ts:"2026-10-04T06:00:00Z", params:{}, counts:{candidates:2, selected:1, explained:0},
                  groups:[{key:"onset|wk-02"}], explained:[], deferred:[], windows:[]}' > "\$3"; fi;;
  harvest) mkdir -p "\$3"; printf '{"verdict":"unexplained","group":"onset|wk-02","cause":"c","pr":""}' > "\$3/finding-1.json";;
esac
SEL
EOF
. "$REPO/agents/replay/fixtures/harness-stubs.sh"
hstub_install "$DBIN"
cat > "$DBIN/stub-answer" <<'EOF'
#!/bin/bash
h="$1"; shift 2
for a in "$@"; do case "$a" in --model) m=1;; *) [ -n "${m:-}" ] && { echo "claude --model $a" >> "$H/calls.log"; m=""; };; esac; done
echo "session $h" >> "$H/calls.log"
[ "$h" != claude ] || echo "claude-argv $*" | grep -o -- '--max-turns [0-9]*' >> "$H/calls.log"
[ "$h" != goose ] || echo "goose-turns ${GOOSE_MAX_TURNS:-}" >> "$H/calls.log"
printf 'claude-env ANTHROPIC_BASE_URL=%s ANTHROPIC_AUTH_TOKEN=%s\n' "${ANTHROPIC_BASE_URL:-}" "${ANTHROPIC_AUTH_TOKEN:-}" >> "$H/calls.log"
[ ! -f "$H/session-hang" ] || sleep 30
echo "BEGIN-DIG-FINDING"; echo '{}'; echo "END-DIG-FINDING"
EOF
cat > "$DBIN/curl" <<'EOF'
#!/bin/bash
echo "curl $*" >> "$H/calls.log"
case "$*" in
  */metrics/job/deep_dig*) cat >> "$H/push.txt"; exit 0 ;;
  *"-X DELETE"*/sessions/*) exit 0 ;;
  *"-X POST"*/sessions/*/outcome*) exit 0 ;;
  *"-X POST"*/sessions*)
    [ -f "$H/gw-reply.json" ] || { printf '000'; exit 7; }
    _o=""; _p=""; for _a in "$@"; do [ "$_p" = "-o" ] && _o="$_a"; _p="$_a"; done
    [ -z "$_o" ] || cat "$H/gw-reply.json" > "$_o"
    cat "$H/gw-http" 2>/dev/null || printf '200'; exit 0 ;;
esac
exit 0
EOF
printf '#!/bin/bash\necho "$*" >> "$H/s3.log"\n' > "$DBIN/s5cmd"
chmod +x "$DBIN"/*
printf 'fake-caller-token-projected' > "$TMP/gw-caller-token"
DIG_GW_BASE="http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic"
dig_run() { # <scenario>
  H="$TMP/dig-$1"; rm -rf "$H" "$TMP/dr" "$TMP/dw"; mkdir -p "$H" "$TMP/dr" "$TMP/dw" "$TMP/dhome"; export H
  [ "$1" = dispatch ] && printf '%s' '{"decision":"dispatch","session":{"id":"s-dig-1","token":"gws_DIGTOKEN","expires_at":"2026-10-04T10:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/gw-dig-model","env":{"ANTHROPIC_BASE_URL":"'"$DIG_GW_BASE"'","ANTHROPIC_AUTH_TOKEN":"gws_DIGTOKEN","ANTHROPIC_MODEL":"gw-dig-model"},"context_tokens":200000}' > "$H/gw-reply.json"
  [ "$1" = defer ] && printf '%s' '{"decision":"defer","reason":"subscription-sessions-full","retry_after_s":600}' > "$H/gw-reply.json"
  [ "$1" = fallback ] && { printf '{"error":"down"}' > "$H/gw-reply.json"; printf '502' > "$H/gw-http"; }
  ( cd "$TMP" && env -u AGENT_TS_ACCESS_KEY_ID -u AGENT_TS_SECRET_ACCESS_KEY -u AGENT_TS_READER_ID -u AGENT_TS_READER_SECRET \
      PATH="$DBIN:$PATH" HOME="$TMP/dhome" GH_TOKEN=x PUSHGATEWAY="" AGENT_TS_BUCKET=b AGENT_TS_ENDPOINT=e \
      AGENT_GATEWAY_CALLER_TOKEN_FILE="$TMP/gw-caller-token" \
      bash "$TMP/dig-script.sh" ) > "$H/out.txt" 2> "$H/err.txt"
  RC=$?
}
dcall()   { grep -qF -- "$2" "$H/calls.log" 2>/dev/null && ok "$1" || bad "$1" "no call: $2 | $(tail -3 "$H/err.txt" "$H/out.txt" 2>/dev/null | tr '\n' ' ')"; }
dnocall() { grep -qF -- "$2" "$H/calls.log" 2>/dev/null && bad "$1" "unexpected call: $2" || ok "$1"; }

dig_run dispatch
dcall   "dispatch → POST /sessions as stack platform, role responder, task dig-<day>" '"stack":"platform","role":"responder","task":"dig-'
dcall   "…the session runs on the GATEWAY's model (rail prefix stripped)" "claude --model gw-dig-model"
dcall   "…and its dispatch env reaches claude" "claude-env ANTHROPIC_BASE_URL=$DIG_GW_BASE ANTHROPIC_AUTH_TOKEN=gws_DIGTOKEN"
dcall   "…and the EXIT trap releases the session" "-X DELETE http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-dig-1"
[ "$RC" -eq 0 ] && ok "…and the run succeeds" || bad "dig gw dispatch rc" "rc=$RC $(tail -3 "$H/out.txt")"

# The brief as DEPLOYED renders the selector's real digest, earlier findings included: the digest
# the PRIOR scenario built (prior-shown-new-episode) goes through the manifest's script.
cp "$TMP/dig-prior-digest.json" "$TMP/dig-render-digest.json"
dig_run dispatch
rm -f "$TMP/dig-render-digest.json"
grep -qF '"prior": [' "$TMP/dr/brief.md" && grep -qF "the reflector's lease expired on the old node" "$TMP/dr/brief.md" \
  && grep -qF '"finding": "dig-x/dig-r1-x"' "$TMP/dr/brief.md" \
  && ok "the rendered brief carries a member's earlier finding (id, cause) from the real digest" \
  || bad "brief prior block" "$(grep -c prior "$TMP/dr/brief.md" 2>/dev/null) prior line(s) in $TMP/dr/brief.md"
grep -qF 'your job is what is NEW' "$TMP/dr/brief.md" \
  && ok "…and tells the session to confirm or refute that cause, not re-derive it" || bad "brief prior rule" "no prior rule in the rendered brief"
grep -qF '`unexplained`: NO cause was found' "$TMP/dr/brief.md" && grep -qF 'so the cause is still open: dig it' "$TMP/dr/brief.md" \
  && ok "…and an unexplained prior leaves the cause open (the rule depends on the verdict)" || bad "brief prior verdict rule" "no unexplained wording in the rendered brief"
grep -qF "covers its whole group, not only this alert" "$TMP/dr/brief.md" \
  && ok "…and says a finding's cause covers its group" || bad "brief prior group rule" "no group wording in the rendered brief"

dig_run defer
dnocall "defer → no session" "claude --model"
grep -qF "the gateway deferred [subscription-sessions-full]" "$H/out.txt" && ok "…the defer is said" || bad "dig gw defer line" "$(tail -3 "$H/out.txt")"
[ "$RC" -eq 1 ] && ok "…and exit 1 → the dig-retry wrapper's backoff" || bad "dig gw defer rc" "rc=$RC"

dig_run fallback
grep -qF "gateway admission refused rc=3 — not admitted [gateway-http 502" "$H/err.txt" && ok "gateway 502 (fail-closed) → the one line naming the cause" || bad "dig fail-closed line" "$(cat "$H/err.txt")"
dnocall "…and no claude run" "claude --model"
[ "$RC" -eq 1 ] && ok "…and exit 1 → the dig-retry wrapper's backoff" || bad "dig fail-closed rc" "rc=$RC"

# One row per harness (homelab#5558): the admitted harness runs the session, its normalized answer is
# harvested, its own run log is uploaded and its outcome reported; a hung one meets the wall clock.
for h in claude codex opencode goose; do
  H="$TMP/dig-$h"; rm -rf "$H" "$TMP/dr" "$TMP/dw"; mkdir -p "$H" "$TMP/dr" "$TMP/dw" "$TMP/dhome"; export H
  hstub_reply "$h" "s-dig-$h" > "$H/gw-reply.json"
  ( cd "$TMP" && env -u AGENT_TS_READER_ID -u AGENT_TS_READER_SECRET PATH="$DBIN:$PATH" HOME="$TMP/dhome" TMPDIR="$TMP/dr" CODEX_HOME="$TMP/dhome/.codex" \
      GH_TOKEN=x PUSHGATEWAY="" AGENT_TS_BUCKET=b AGENT_TS_ENDPOINT=e AGENT_TS_ACCESS_KEY_ID=k AGENT_TS_SECRET_ACCESS_KEY=s \
      AGENT_GATEWAY_CALLER_TOKEN_FILE="$TMP/gw-caller-token" bash "$TMP/dig-script.sh" ) > "$H/out.txt" 2> "$H/err.txt"
  RC=$?
  dcall "$h: the admission names all four harnesses (no narrowing field)" '"task":"dig-'
  dnocall "$h: …no harness is asked for" '"harness":'
  dcall "$h: the session runs on the admitted harness" "session $h"
  grep -qF "1 finding(s)" "$H/out.txt" && ok "$h: the answer is read from the normalized result and harvested" || bad "$h harvest" "$(tail -5 "$H/out.txt" "$H/err.txt" | tr '\n' ' ')"
  dcall "$h: outcome clean is reported" "/sessions/s-dig-$h/outcome -d {\"class\":\"clean\",\"subclass\":\"dig\"}"
  if [ "$h" != claude ]; then
    grep -qF "cp $TMP/dr/$h-run.jsonl" "$H/s3.log" && ok "$h: its run log is uploaded" || bad "$h run log" "$(tr '\n' ' ' < "$H/s3.log")"
  fi
  case "$h" in claude) dcall "claude: the 80-turn bound" "--max-turns 80";; goose) dcall "goose: the 80-turn bound" "goose-turns 80";; esac
done
H="$TMP/dig-hang"; rm -rf "$H" "$TMP/dr" "$TMP/dw"; mkdir -p "$H" "$TMP/dr" "$TMP/dw"; export H
hstub_reply opencode s-dig-hang > "$H/gw-reply.json"; : > "$H/session-hang"
( cd "$TMP" && env -u AGENT_TS_ACCESS_KEY_ID -u AGENT_TS_READER_ID PATH="$DBIN:$PATH" HOME="$TMP/dhome" TMPDIR="$TMP/dr" DIG_SESSION_TIMEOUT=2 \
    GH_TOKEN=x PUSHGATEWAY="" AGENT_TS_BUCKET=b AGENT_TS_ENDPOINT=e AGENT_GATEWAY_CALLER_TOKEN_FILE="$TMP/gw-caller-token" \
    bash "$TMP/dig-script.sh" ) > "$H/out.txt" 2> "$H/err.txt"
dcall "a harness with no turn bound meets the wall clock → outcome timeout" "/sessions/s-dig-hang/outcome -d {\"class\":\"timeout\"}"

# The session clock ends inside the workflow deadline. A `timeout` shim records the clock the
# session was given; WORKFLOW_CREATED is what Argo renders from {{workflow.creationTimestamp}}.
printf '#!/bin/bash\necho "timeout $*" >> "$H/calls.log"\nexec %s "$@"\n' "$(command -v timeout)" > "$DBIN/timeout"; chmod +x "$DBIN/timeout"
aged_run() { # <scenario> <seconds since the workflow was created> [stub subtype]
  H="$TMP/dig-$1"; rm -rf "$H" "$TMP/dr" "$TMP/dw"; mkdir -p "$H" "$TMP/dr" "$TMP/dw"; export H
  hstub_reply claude "s-dig-$1" > "$H/gw-reply.json"
  ( cd "$TMP" && env -u AGENT_TS_ACCESS_KEY_ID -u AGENT_TS_READER_ID PATH="$DBIN:$PATH" HOME="$TMP/dhome" TMPDIR="$TMP/dr" \
      WORKFLOW_CREATED="$(date -u -d "@$(( $(date +%s) - $2 ))" +%Y-%m-%dT%H:%M:%SZ)" HSTUB_SUBTYPE="${3:-}" \
      GH_TOKEN=x PUSHGATEWAY=http://pgw AGENT_TS_BUCKET=b AGENT_TS_ENDPOINT=e AGENT_GATEWAY_CALLER_TOKEN_FILE="$TMP/gw-caller-token" \
      bash "$TMP/dig-script.sh" ) > "$H/out.txt" 2> "$H/err.txt"
}
[ "$(yqw '.spec.workflowSpec.activeDeadlineSeconds')" = 3600 ] && ok "the deadline the clamp counts from is 3600 s" || bad "deadline" "the clamp says 3600"
aged_run late 2000
_c="$(sed -n 's/^timeout -k 30 \([0-9]*\) bash .*harness-run.*/\1/p' "$H/calls.log" 2>/dev/null)"
[ "${_c:-0}" -ge 1200 ] && [ "${_c:-0}" -le 1300 ] && ok "a late attempt's clock is clamped to the deadline less the margin" || bad "clock clamp" "clock=${_c:-none}"
aged_run spent 3100
dnocall "too little time left → no session" "session claude"
dnocall "…and no outcome against the model" "/outcome"
grep -qx 'deep_dig_session_ran 0' "$H/push.txt" 2>/dev/null && ok "…and the metrics say no session ran" || bad "spent session_ran" "$(grep '^deep_dig_session_ran' "$H/push.txt" 2>/dev/null | tr '\n' ' ')"
grep -qF "no session started" "$H/out.txt" && ok "…and it says why" || bad "spent clock line" "$(tail -5 "$H/out.txt" "$H/err.txt" | tr '\n' ' ')"
aged_run turns 0 error_max_turns
grep -qx 'deep_dig_session_ran 1' "$H/push.txt" 2>/dev/null && ok "a session that started and failed still counts as ran" || bad "failed session_ran" "$(grep '^deep_dig_session_ran' "$H/push.txt" 2>/dev/null | tr '\n' ' ')"
grep -qx 'session error: error_max_turns' "$TMP/dr/dig.log" && ok "a claude session ended by its turn bound says so in dig.log" || bad "error subtype" "$(tr '\n' ' ' < "$TMP/dr/dig.log")"

printf '\n\033[1mRESULT: %d passed, %d failed\033[0m\n' "$PASS" "$FAIL"
# The riders started at the top are read here, each with its whole log.
wait
rider_rc() { cat "$RIDERS/$1.rc" 2>/dev/null || echo missing; }
# The dig's CONSUMER (FU-320): island intake admits the dig's island findings, so its harness rides
# this gate — diff-ci's deep-dig-test row also selects on the selector's path for that reason.
INTAKE_RC=0
for part in main review stack; do
  printf '\n\033[1m── island intake (the dig'"'"'s consumer) — part %s ──\033[0m\n' "$part"
  cat "$RIDERS/intake-$part.log" 2>/dev/null
  [ "$(rider_rc "intake-$part")" = 0 ] || INTAKE_RC="$part:$(rider_rc "intake-$part")"
done
# The island rules digest (FU-320) reads the selector's island table and rides the same CronWorkflow
# shape, so its harness rides this gate too; its self-test pins the LIVE set, so diff-ci's deep-dig-test
# row also selects the rule files that set is derived from (islands/intake/, gateway/*.md, docs/intake/, the digest brief).
printf '\n\033[1m── island rules digest ──\033[0m\n'
cat "$RIDERS/digest.log" 2>/dev/null; DIGEST_RC="$(rider_rc digest)"
# The tool-usage index (homelab#4428) has no gate of its own, so its self-test rides this one.
printf '\n\033[1m── tool-usage index ──\033[0m\n'
cat "$RIDERS/toolidx.log" 2>/dev/null; TOOLIDX_RC="$(rider_rc toolidx)"
# The triage-outcomes join (the Responder dashboard's feed) reads this lane's records: same gate.
printf '\n\033[1m── triage outcomes ──\033[0m\n'
cat "$RIDERS/triage.log" 2>/dev/null; TRIAGE_RC="$(rider_rc triage)"
# The briefs' generated access list (agents/kube-reads.sh — the dig's step (4), the responder's and
# intake's kube paragraph) has no gate of its own, so its fixture test rides this one.
printf '\n\033[1m── kube access list (kube-reads) ──\033[0m\n'
cat "$RIDERS/kubereads.log" 2>/dev/null; KUBEREADS_RC="$(rider_rc kubereads)"
if [ "$FAIL" -ne 0 ]; then printf 'failed:\n'; printf '  - %s\n' "${FAILED[@]}"; exit 1; fi
[ "$INTAKE_RC" = 0 ] || { echo "island-intake-test FAILED (part:rc=$INTAKE_RC)"; exit 1; }
[ "$DIGEST_RC" = 0 ] || { echo "island-rules-digest-test FAILED (rc=$DIGEST_RC)"; exit 1; }
[ "$TOOLIDX_RC" = 0 ] || { echo "tool-usage-index-test FAILED (rc=$TOOLIDX_RC)"; exit 1; }
[ "$TRIAGE_RC" = 0 ] || { echo "triage-outcomes-test FAILED (rc=$TRIAGE_RC)"; exit 1; }
[ "$KUBEREADS_RC" = 0 ] || { echo "kube-reads-test FAILED (rc=$KUBEREADS_RC)"; exit 1; }
