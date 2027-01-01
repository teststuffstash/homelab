#!/usr/bin/env bash
# responder-behaviour-test — behavioural harness for responder-argo.yaml's embedded triage script.
#
#   bash agents/coordinator/responder-behaviour-test.sh
#
# WHY THIS EXISTS. The responder's decision logic is ~250 lines of POSIX-sh embedded in an Argo
# WorkflowTemplate. `manifest-lint` cannot see any of it — kubeconform has no schema for
# `argoproj.io` kinds, so both resources in that file come back SKIPPED and the gate validates
# nothing. Every defect this lane has shipped has been in that shell, and #124 shipped two in two
# rounds: a subject key that fell through to a catch-all shared by four namespaces (round 0), and
# a `source` fallback so broad it flipped an unrelated alert's subject (round 1, caught in review).
# Both are one-line changes with cluster-wide blast radius and no schema that could ever catch them.
# So the check has to be behavioural: run the real script, assert on what it decides.
#
# WHAT IT RUNS. The script under test is EXTRACTED FROM THE YAML at run time, never transcribed —
# so this file cannot drift from responder-argo.yaml. Exactly one seam is cut into it: the
# hard-coded in-pod clone path `/work/homelab` is redirected to a temp dir, so the harness needs
# no /work mount and no root. Nothing else is rewritten.
#
# THE STUBS. gh/kubectl/claude/curl/git are replaced by recorders: mutations are logged and never
# performed, reads are served from per-scenario fixtures. `claude` captures the composed brief
# instead of calling a model, which is how the routing default, SUBJ, SELF_NOTE and EGRESS_NOTE are
# asserted. The AgentStack read is deliberately DENIED so routing resolves through the real
# agents/stacks.json fallback belt — the claims under test are the live ones.
#
# WIRED INTO CI since homelab#133 (2026-08-08): `devbox run responder-behaviour-test`, a required
# `ci` step in .github/workflows/ci.yaml. (The original header said "NOT WIRED, deliberately" —
# that predated #133; the wiring was an operator-lane commit exactly because those two files are
# off-limits to the fixer lane. Stale header caught by #360.) It also runs fine by hand; a few
# seconds. See the PRs for #124 and #133.
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
YAML="${YAML:-$REPO/agents/coordinator/responder-argo.yaml}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
BIN="$TMP/bin"; mkdir -p "$BIN" "$TMP/home"
# The script's scratch dir (its alerts.json, rbody.md, triage.log, ts-finding.json, …) is THIS
# run's, never the jail's /tmp: two harness runs overlapping in one jail (parallel seat subagents,
# a gate re-run beside a replay) clobbered each other's files mid-assertion — 18 false reds per
# run on 2026-10-18, 11/32 on 10-15, none reproducible alone (homelab#2600). The script derives
# it from RESPONDER_SCRATCH (its config-defaults block); a pod, where nothing sets it, keeps /tmp.
SCRATCH="$TMP/scratch"; mkdir -p "$SCRATCH"

command -v yq >/dev/null 2>&1 || { echo "responder-behaviour-test: needs yq (devbox run -- bash $0)"; exit 2; }
command -v jq >/dev/null 2>&1 || { echo "responder-behaviour-test: needs jq (devbox run -- bash $0)"; exit 2; }

# ── the script under test, straight out of the manifest ─────────────────────────────────────────
yq -r 'select(.kind == "WorkflowTemplate") | .spec.templates[] | select(.name == "respond") | .container.args[0]' \
   "$YAML" > "$TMP/respond.raw.sh"
[ -s "$TMP/respond.raw.sh" ] || { echo "responder-behaviour-test: could not extract the script from $YAML"; exit 2; }
sed "s#/work/homelab#$TMP/homelab#g" "$TMP/respond.raw.sh" > "$TMP/respond.sh"   # the one seam
bash -n "$TMP/respond.sh" || { echo "responder-behaviour-test: extracted script is not valid shell"; exit 1; }

# ── one day for the whole run ──
# The harness writes today's date into its fixtures and the script reads the clock again, so a run
# that crossed 00:00Z compared two days (27 false reds in `ci`, 2026-12-26). `date` with the day
# format alone answers the day the harness started; every other call is the real clock's.
DAY="${RESPONDER_TEST_DAY:-$(date -u +%F)}"
cat > "$BIN/date" <<EOF
#!/bin/bash
case "\$*" in "-u +%F"|"-u +%Y-%m-%d") echo "$DAY"; exit 0 ;; esac
exec "$(command -v date)" "\$@"
EOF
chmod +x "$BIN/date"

# ── stubs ───────────────────────────────────────────────────────────────────────────────────────
cat > "$BIN/kubectl" <<'EOF'
#!/bin/bash
printf '%s\n' "kubectl $*" >> "$H/calls.log"
case "$*" in
  *agentstacks*)                     [ -f "$H/claims.json" ] && { cat "$H/claims.json"; exit 0; }; exit 1 ;;  # denied → stacks.json belt (a scenario may serve claims)
  *"get applications.argoproj.io"*)  printf '{"items":[]}'; exit 0 ;; # no observation window open
  # The ledger (responder-seen) is KEPT (#5328): patches apply, single keys read back, and a write
  # made against an older resourceVersion is refused. A scenario seeds $H/ledger.json.
  *"cm responder-seen"*)             exec bash "$(dirname "$0")/ledger" "$@" ;;
  # FU-230 leg (b): the declared-window record. ABSENT by default — an unreadable/absent record
  # must read as NO window, so every other scenario exercises that path and a window can only ever
  # silence a name a person deliberately declared.
  *"get cm responder-window -o json"*) [ -f "$H/window.json" ] && { cat "$H/window.json"; exit 0; }; exit 1 ;;
esac
exit 0
EOF
cat > "$BIN/ledger" <<'EOF'
#!/bin/bash
L="$H/ledger.json"
exec 9> "$H/ledger.lock"; flock 9
[ -f "$L" ] || printf '{"data":{}}' > "$L"
jq -e '.metadata.resourceVersion' "$L" >/dev/null || { jq '.metadata.resourceVersion = "1"' "$L" > "$L.new" && mv "$L.new" "$L"; }
_type=""; _p=""; _prev=""
for a in "$@"; do
  [ "$_prev" = "--type" ] && _type="$a"
  [ "$_prev" = "-p" ] && _p="$a"
  _prev="$a"
done
case "$*" in
  *"get cm responder-seen -o jsonpath="*) k="${*##*\{.data.}"; jq -j --arg k "${k%\}*}" '.data[$k] // ""' "$L" ;;
  *"get cm responder-seen -o json"*)
    [ ! -f "$H/read-fails-once" ] || { rm "$H/read-fails-once"; exit 1; }
    cat "$L" ;;
  *"patch cm responder-seen"*)
    if [ "$_type" = json ]; then
      jq --argjson p "$_p" 'reduce $p[] as $o (.; del(.data[$o.path | ltrimstr("/data/")]))' "$L" > "$L.new"
    else
      want="$(jq -r '.metadata.resourceVersion // ""' <<< "$_p")"
      [ -z "$want" ] || [ "$want" = "$(jq -r .metadata.resourceVersion "$L")" ] \
        || { echo 'Error from server (Conflict): the object has been modified' >&2; exit 1; }
      jq --argjson p "$_p" '.data = (((.data // {}) + $p.data) | with_entries(select(.value != null)))' "$L" > "$L.new"
    fi
    jq '.metadata.resourceVersion |= (tonumber + 1 | tostring)' "$L.new" > "$L"
    # $H/keep-answer-lost: the record write is APPLIED and reported as failed. With
    # $H/read-after-lost too, the next read fails once.
    if [ -f "$H/keep-answer-lost" ] && [[ "$_p" == *'"triaged-'* ]]; then
      [ ! -f "$H/read-after-lost" ] || mv "$H/read-after-lost" "$H/read-fails-once"
      echo 'Unable to connect to the server: net/http: request canceled' >&2; exit 1
    fi ;;
esac
exit 0
EOF
cat > "$BIN/gh" <<'EOF'
#!/bin/bash
printf '%s\n' "gh $*" >> "$H/calls.log"
_jq=""; _p=""; _prev=""
for a in "$@"; do
  [ "$_prev" = "--jq" ] && _jq="$a"
  case "$a" in repos/*) _p="$a";; esac
  _prev="$a"
done
_emit() { if [ -n "$_jq" ]; then jq -r "$_jq" 2>/dev/null || true; else cat; fi; }
case "$1 $2" in
  "search issues") { cat "$H/gh/search.json" 2>/dev/null || printf '[]'; } | _emit; exit 0 ;;
  "issue view")    [ -f "$H/gh/issue-$3.json" ] && { _emit < "$H/gh/issue-$3.json"; exit 0; }; exit 1 ;;
  "issue comment"|"issue close"|"issue edit"|"issue reopen") exit 0 ;;
esac
if [ "$1" = "api" ]; then
  case "$_p" in
    *"/issues?"*) r="${_p#repos/}"; r="${r%%/issues?*}"
                  f="$H/gh/verdict-list-$(printf '%s' "$r" | tr / _).json"
                  { [ -f "$f" ] && cat "$f" || printf '[]'; } | _emit; exit 0 ;;
    */issues/*/events)
                  # The human-close probe (#1733). Absent ⇒ exit 1, which the clause reads as
                  # "close actor unreadable" and treats as machine-closed — i.e. exactly today's
                  # reopen behaviour. The guard may only ever ADD a restore.
                  [ -f "$H/gh/events.json" ] && { _emit < "$H/gh/events.json"; exit 0; }; exit 1 ;;
    */issues/77/comments)
                  # The resolve leg's engagement probe (#1733). REST is the authority here — it is
                  # the only endpoint that types a commenter (`.user.type`), which is what the
                  # GraphQL `gh issue view --json comments` the leg used to call cannot do. An
                  # ABSENT recording exits 1 so the rule-#6 "never close on a failed read" branch
                  # stays reachable, exactly as the issue read below does.
                  [ -f "$H/gh/issue-77-comments.json" ] && { _emit < "$H/gh/issue-77-comments.json"; exit 0; }; exit 1 ;;
    */issues/77)    [ -f "$H/gh/issue-77.json" ] && { _emit < "$H/gh/issue-77.json"; exit 0; }; exit 1 ;;
    */issues/123)   { printf '{"id":"123123"}'; } | _emit; exit 0 ;;  # cause issue
    */issues/999)   { cat "$H/gh/verdict-issue.json" 2>/dev/null || printf '{}'; } | _emit; exit 0 ;;  # filed issue
    */issues/*)     { cat "$H/gh/verdict-issue.json" 2>/dev/null || printf '{}'; } | _emit; exit 0 ;;
    */sub_issues)   exit 0 ;;  # POST succeeds silently
  esac
fi
exit 0
EOF
. "$REPO/agents/replay/fixtures/harness-stubs.sh"
hstub_install "$BIN"
cat > "$BIN/stub-answer" <<'EOF'
#!/bin/bash
# Never calls a model; every harness stub lands here. Captures the composed brief so the routing
# default, SUBJ, SELF_NOTE and EGRESS_NOTE the real script built can be asserted on.
h="$1"; brief="$2"; shift 2
printf '%s\n' "$h $*" >> "$H/calls.log"
echo session >> "$H/sessions.log"   # one line per session, safe to count across parallel runs
# Which LLM endpoint + credential the session was handed (FU-270: the gateway's dispatch env rides
# `env` onto the session and must override the pod's old-proxy pair).
printf 'claude-env ANTHROPIC_BASE_URL=%s ANTHROPIC_AUTH_TOKEN=%s\n' "${ANTHROPIC_BASE_URL:-}" "${ANTHROPIC_AUTH_TOKEN:-}" >> "$H/calls.log"
cp "$brief" "$H/brief.txt"
# A real session prints its report; the §A1 capture keeps it in triage.log, and an EMPTY file
# is deliberately not uploaded — so the stub must speak or the capture assertions pass vacuously.
echo "triage report (stub): diagnosis and verdict would be here"
# A scenario may script the session's further output (e.g. REMEDIATION-WOULD lines, goal#818 leg 2).
[ -f "$H/session-says.txt" ] && cat "$H/session-says.txt"
exit "$(cat "$H/session-rc" 2>/dev/null || echo 0)"
EOF
cat > "$BIN/curl" <<'EOF'
#!/bin/bash
printf '%s\n' "curl $*" >> "$H/calls.log"
# Alertmanager's alert list (the FU-230 claim read): served from $H/am.json when the scenario has
# one. ABSENT = an empty 200, which the clause must read as UNREADABLE, never as "nothing firing".
case "$*" in */api/v2/alerts*) [ -f "$H/am.json" ] && cat "$H/am.json" ;; esac
# The pushgateway: what was pushed, for the budget gauges.
case "$*" in */metrics/job/*) cat >> "$H/metrics.log"; exit 0 ;; esac
# The agent-gateway's POST /sessions (FU-270, agents/gateway-admit.sh): the scenario's answer from
# $H/gw-reply.json at $H/gw-http (default 200), written to curl's -o file; the code on stdout (the
# helper's -w). No reply file = a dispatch. $H/gw-hook runs while the request is in flight;
# $H/gw-delay is how long the answer takes. DELETE (the release) succeeds.
case "$*" in
  *"-X DELETE"*/sessions/*) exit 0 ;;
  *"-X POST"*/sessions/*/outcome*) exit 0 ;;
  *"-X POST"*/sessions*)
    [ -f "$H/gw-hook" ] && bash "$H/gw-hook" >&2
    [ -f "$H/gw-delay" ] && sleep "$(cat "$H/gw-delay")"
    _r="$H/gw-reply.json"; [ -f "$_r" ] || _r="$GW_DEFAULT_REPLY"
    _o=""; _p=""; for _a in "$@"; do [ "$_p" = "-o" ] && _o="$_a"; _p="$_a"; done
    [ -z "$_o" ] || cat "$_r" > "$_o"
    cat "$H/gw-http" 2>/dev/null || printf '200'; exit 0 ;;
esac
exit 0
EOF
# §A1 capture (FU-210): the bucket write recorder. Present ALWAYS, so the difference between the
# two capture paths is the KEY, never the binary — which is the real production shape (the Secret
# is `optional: true`, the image always carries s5cmd).
cat > "$BIN/s5cmd" <<'EOF'
#!/bin/bash
printf '%s\n' "s5cmd $*" >> "$H/calls.log"; exit 0
EOF
cat > "$BIN/git" <<'EOF'
#!/bin/bash
# The script does `rm -rf <clonedir> && git clone … <clonedir>`; point that at this checkout so
# the stacks.json / latch scripts it then reads are the real ones under test.
printf '%s\n' "git $*" >> "$H/calls.log"
if [ "$1" = "clone" ]; then for a in "$@"; do t="$a"; done; ln -sfn "$REPO_UNDER_TEST" "$t"; fi
exit 0
EOF
chmod +x "$BIN"/*
export TMPDIR="$SCRATCH"

# ── assertions ──────────────────────────────────────────────────────────────────────────────────
PASS=0; FAIL=0; FAILED=()
ok()  { PASS=$((PASS+1)); printf '  \033[32m✓\033[0m %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); FAILED+=("$1"); printf '  \033[31m✗\033[0m %s\n       %s\n' "$1" "$2"; }
section() { printf '\n\033[1m%s\033[0m\n' "$1"; }

# $SCRATCH/rbody.md is the script's own scratch file for a body rewrite; clear it per scenario so
# a `grep -c '^last-cleared:'` can never pass on the PREVIOUS scenario's leftovers.
scenario() { H="$TMP/run/$1"; rm -rf "$H"; mkdir -p "$H/gh"; rm -f "$SCRATCH/rbody.md"; export H; }
# `go` is the NO-KEY run, and it says so EXPLICITLY: the four §A1 vars are UNSET here rather than
# merely not-set. A bare `VAR=… cmd` inherits the rest of the caller's environment, and a worker pod
# exports all four for the ride's own transcript capture — so the script under test saw a key,
# uploaded, and the `capture-degrades` assertions reddened (#2572, 2026-10-14). That is a false red
# in a REQUIRED `ci` task, hit by every worker running `devbox run diff-ci` in a pod, and it reads
# exactly like "your change broke the capture path". `env -u` makes the scenario the scenario
# regardless of who calls it.
# Every run sits behind a gateway that dispatches unless the scenario says otherwise (#5328: the
# responder triages on a gateway session or waits).
GW_BASE="http://agent-gateway.agent-egress.svc.cluster.local:8080/anthropic"
printf 'fake-caller-token-projected' > "$TMP/gw-caller-token"
export GW_DEFAULT_REPLY="$TMP/gw-dispatch.json"
printf '%s' '{"decision":"dispatch","session":{"id":"s-resp-gw","token":"gws_RESPONDERTOKEN","expires_at":"2026-11-01T16:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/gw-sonnet-x","env":{"ANTHROPIC_BASE_URL":"'"$GW_BASE"'","ANTHROPIC_AUTH_TOKEN":"gws_RESPONDERTOKEN","ANTHROPIC_MODEL":"gw-sonnet-x"},"context_tokens":200000}' > "$GW_DEFAULT_REPLY"
export AGENT_GATEWAY=sessions AGENT_GATEWAY_CALLER_TOKEN_FILE="$TMP/gw-caller-token"
unset AGENT_GATEWAY_CALLER_SA AGENT_GATEWAY_URL ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN RESPONDER_DAILY_MAX
go() {
  env -u AGENT_TS_ACCESS_KEY_ID -u AGENT_TS_SECRET_ACCESS_KEY \
      -u AGENT_TS_BUCKET -u AGENT_TS_ENDPOINT \
  PAYLOAD="$1" ORG="teststuffstash" HOME="$TMP/home" REPO_UNDER_TEST="$REPO" RESPONDER_SCRATCH="$SCRATCH" \
  PUSHGATEWAY="" PATH="$BIN:$PATH" \
    bash "$TMP/respond.sh" > "$H/out.txt" 2> "$H/err.txt"
  RC=$?; OUT="$(cat "$H/out.txt")"
}
# go_ts — the same run WITH the §A1 transcripts key present. `go` deliberately UNSETS it (above),
# so every other scenario exercises the degrade path (`optional: true` Secret absent) and the
# capture can never be load-bearing for a triage.
go_ts() {
  AGENT_TS_ACCESS_KEY_ID=k AGENT_TS_SECRET_ACCESS_KEY=s \
  AGENT_TS_BUCKET=agent-transcripts AGENT_TS_ENDPOINT=http://garage.garage.svc:3900 \
  PAYLOAD="$1" ORG="teststuffstash" HOME="$TMP/home" REPO_UNDER_TEST="$REPO" RESPONDER_SCRATCH="$SCRATCH" \
  PUSHGATEWAY="" PATH="$BIN:$PATH" \
    bash "$TMP/respond.sh" > "$H/out.txt" 2> "$H/err.txt"
  OUT="$(cat "$H/out.txt")"
}
want()      { grep -qF -- "$2" <<< "$OUT" && ok "$1" || bad "$1" "stdout lacks: $2"; }
wantnot()   { grep -qF -- "$2" <<< "$OUT" && bad "$1" "stdout has: $2" || ok "$1"; }
wantbrief() { grep -qF -- "$2" "$H/brief.txt" 2>/dev/null && ok "$1" || bad "$1" "brief lacks: $2"; }
wantcall()  { grep -qF -- "$2" "$H/calls.log" 2>/dev/null && ok "$1" || bad "$1" "no call: $2"; }
wantnocall(){ grep -qF -- "$2" "$H/calls.log" 2>/dev/null && bad "$1" "unexpected call: $2" || ok "$1"; }
alert()     { printf '{"alerts":[{"status":"firing","fingerprint":"%s","labels":%s}]}' "$1" "$2"; }
resolved()  { printf '{"alerts":[{"status":"resolved","fingerprint":"%s","labels":{"alertname":"%s"}}]}' "$1" "$2"; }
searchhit() { printf '[{"repository":{"nameWithOwner":"%s"},"number":%s}]' "$1" "$2" > "$H/gh/search.json"; }
# `$2` is the REST comments payload — `[{"user":{"login":…,"type":"Bot"|"User"}}]`. The TYPE is
# what the engagement probe reads (#1733): GraphQL returns a Bot's bare login while REST returns
# both the `[bot]` suffix AND the type, and the leg used to test the suffix against the GraphQL
# endpoint, so every machine comment counted as a human for two months. Writing the type at each
# call site is deliberate — it keeps the distinction visible in the scenario rather than hidden in
# a helper.
issuebody() { jq -n --arg b "$1" '{body:$b}' > "$H/gh/issue-77.json"; printf '%s' "$2" > "$H/gh/issue-77-comments.json"; }

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "LEG 1 — AgentWorkerEgressDropped: source IS the namespace, so subject + route recover"
# The #107 story: nine oracle-fleet fires deduped onto homelab's issue because this alert
# aggregates `sum by (source)` and carries no `namespace` label at all.

scenario egress-oracle
go "$(alert f1 '{"alertname":"AgentWorkerEgressDropped","source":"oracle-fleet","severity":"warning"}')"
want      "oracle-fleet → subject ns:oracle-fleet (was the catch-all alert:<name>)" "subject=ns:oracle-fleet"
want      "oracle-fleet → route default oracle / oracle-iac" "stack=oracle repo=teststuffstash/oracle-iac"
wantbrief "oracle-fleet → the fix-payload note is attached" "EGRESS-DROP PAYLOAD"
wantbrief "oracle-fleet → payload names the claim path" "oracle-fleet/agent/agentstack.yaml in oracle-iac"
wantbrief "oracle-fleet → payload names the acceptance probe" "ACCEPTANCE PROBE"
wantbrief "oracle-fleet → STEP 1 routes by the named fix surface" "ROUTE BY THE FIX SURFACE YOU NAME"

# ── #125: the payload must name reads that WORK FROM THE POD, not the jail's `devbox run hubble` ──
# The 2026-08-08 failure was not a missing tool, it was a brief that named an absent one and then
# licensed "cannot verify". These assert the composed brief still carries both reads and, for the
# hubble fallback, its single-node caveat — the exact sentence a session must repeat if it uses it.
wantbrief "oracle-fleet → payload names the Prometheus read that works in-pod" "kube-prometheus-stack-prometheus.monitoring.svc:9090"
wantbrief "oracle-fleet → …with the POLICY_DENIED query scoped to this namespace" 'source="oracle-fleet"'
wantbrief "oracle-fleet → payload names the cilium-agent hubble fallback" "kubectl exec -n kube-system ds/cilium -- hubble observe"
wantbrief "oracle-fleet → …and states its single-node ring-buffer blind spot" "ONE node's ring buffer"
wantbrief "oracle-fleet → 'cannot name it' is gated on having actually run them" "an unrun query is not a blocked one"

scenario egress-sleep
go "$(alert f2 '{"alertname":"AgentWorkerEgressDropped","source":"sleep-tracking"}')"
want "sleep-tracking → route default sleep / sleep-iac" "stack=sleep repo=teststuffstash/sleep-iac"

scenario egress-homelab
go "$(alert f3 '{"alertname":"AgentWorkerEgressDropped","source":"homelab"}')"
want "source=homelab still files PLATFORM-side (the 2026-08-05 case stays correct)" "stack=platform repo=teststuffstash/homelab"

scenario egress-openrouter-operator
go "$(alert f4 '{"alertname":"AgentWorkerEgressDropped","source":"openrouter-operator"}')"
want "source=openrouter-operator files platform-side" "stack=platform repo=teststuffstash/homelab"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "LEG 2 — AgentDispatchCronWoken: project IS the namespace, preventing subject collision"
# homelab#707: two different fingerprints from the same alert class (different projects) with no
# namespace/pod/node/repo/workflow labels would both compute `alert:AgentDispatchCronWoken` and
# subject-dedupe would mark the second as subjdup-* without triaging. Make AgentDispatchCronWoken
# opt into a project-aware subject (like AgentWorkerEgressDropped does with source).

scenario dispatch-cron-homelab
go "$(alert dp1 '{"alertname":"AgentDispatchCronWoken","project":"homelab","severity":"warning"}')"
want      "AgentDispatchCronWoken homelab → subject ns:homelab (was the catch-all alert:<name>)" "subject=ns:homelab"
want      "AgentDispatchCronWoken homelab → routes platform" "stack=platform repo=teststuffstash/homelab"

scenario dispatch-cron-oracle
go "$(alert dp2 '{"alertname":"AgentDispatchCronWoken","project":"oracle-fleet","severity":"warning"}')"
want      "AgentDispatchCronWoken oracle-fleet → subject ns:oracle-fleet" "subject=ns:oracle-fleet"
want      "AgentDispatchCronWoken oracle-fleet → routes oracle" "stack=oracle repo=teststuffstash/oracle-iac"

# Two different fps in one payload with different projects compute different subjects, so both
# triage. This prevents the #707 collision where only one fp per subject fires per 24h.
scenario dispatch-cron-multi-project
go '{"alerts":[{"status":"firing","fingerprint":"dp3","labels":{"alertname":"AgentDispatchCronWoken","project":"homelab"}},{"status":"firing","fingerprint":"dp4","labels":{"alertname":"AgentDispatchCronWoken","project":"oracle-fleet"}}]}'
want "dispatch-cron → first fp triages with subject ns:homelab" "subject=ns:homelab"
want "dispatch-cron → second fp triages with subject ns:oracle-fleet" "subject=ns:oracle-fleet"
want "dispatch-cron multi-project → both subjects are distinct (no collision dedup)" "subject=ns:oracle-fleet"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "ROUND-2 REGRESSION — the source fallback is scoped to ONE alert"
# Round 1 read `.labels.namespace // .labels.source` for EVERY alert, justified by the claim that
# no other rule uses `source`. False: alert RouterRotationStale (in
# argocd/resources/openrouter-proxy/prometheusrule.yaml — cited by NAME, not by line: its expr has
# already moved once, homelab#342) fires on router_rotation_age_seconds with
# source="openrouter-daily-rankings" and carries no `triage: none`, so it flows through here with a
# `source` that is a FEED name. Unscoped, its subject flipped to ns:openrouter-daily-rankings — a
# marker discontinuity that files a duplicate on the next fire. What decides that is the LABEL, not
# the expr's shape: #342's restart-gap bridge aggregates with `max by (source)`, which preserves it,
# so the assertions below are unchanged by that rewrite.

scenario router-rotation-stale
go "$(alert f5 '{"alertname":"RouterRotationStale","source":"openrouter-daily-rankings","severity":"warning"}')"
want    "RouterRotationStale keeps subject alert:RouterRotationStale" "subject=alert:RouterRotationStale"
wantnot "RouterRotationStale does NOT mint ns:openrouter-daily-rankings" "ns:openrouter-daily-rankings"
want    "RouterRotationStale still routes platform-side" "stack=platform repo=teststuffstash/homelab"
wantnot "RouterRotationStale gets no egress payload note" "EGRESS-DROP PAYLOAD"

scenario future-source-alert
go "$(alert f6 '{"alertname":"SomeFutureSourceAlert","source":"not-a-namespace"}')"
want    "any future source-carrying alert keeps the catch-all subject" "subject=alert:SomeFutureSourceAlert"
wantnot "…and never mints a namespace subject from it" "ns:not-a-namespace"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "REGRESSIONS — every other subject shape is byte-identical to pre-#124"

scenario pvc-alert
go "$(alert f7 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"prom-db"}')"
want "PVC alert → pvc:monitoring/prom-db" "subject=pvc:monitoring/prom-db"
want "PVC alert → routes platform" "stack=platform repo=teststuffstash/homelab"

scenario pod-alert
go "$(alert f8 '{"alertname":"PodCrashLoop","namespace":"platform-agents","pod":"coordinator-110038"}')"
want "pod alert → generated suffix stripped" "subject=workload:platform-agents/coordinator"

scenario workflow-alert
go "$(alert f9 '{"alertname":"GithubWorkflowRunFailed","repo":"teststuffstash/oracle-iac","workflow":"ci"}')"
want "workflow alert → workflow:<repo>/<wf>" "subject=workflow:teststuffstash/oracle-iac/ci"

scenario node-alert
go "$(alert f10 '{"alertname":"NodeNotReady","node":"wk-metal-04"}')"
want "node alert → node:<node>" "subject=node:wk-metal-04"

scenario bare-alert
go "$(alert f11 '{"alertname":"SomethingVague"}')"
want "alert with no routable label → catch-all" "subject=alert:SomethingVague"

scenario triage-none
go "$(alert f12 '{"alertname":"OpenRouterKeyBudgetLow","triage":"none"}')"
want       "triage:none skipped by the rule author's declaration" "triage:none"
wantnocall "triage:none spawns no session" "claude -p"

scenario multi-alert
go '{"alerts":[{"status":"firing","fingerprint":"m1","labels":{"alertname":"AgentWorkerEgressDropped","source":"oracle-fleet"}},{"status":"firing","fingerprint":"m2","labels":{"alertname":"NodeNotReady","node":"hp-01"}}]}'
want "multi-alert payload → first alert triaged" "subject=ns:oracle-fleet"
want "multi-alert payload → SECOND alert triaged too (the </dev/null stdin belt holds)" "subject=node:hp-01"

# ── ONE SESSION PER GROUP (2026-10-20): one Alertmanager payload, one dead node ─────────────────
# The wk-metal-04 burst: every DaemonSet pod's KubePodNotReady started at the same instant and rode
# one webhook; each used to get its own session. Same onset bucket + host (the deep dig's key) →
# ONE session, its brief naming the siblings; an alert on another host still gets its own.
scenario group-one-session
go '{"alerts":[
 {"status":"firing","fingerprint":"g0","startsAt":"2026-10-20T01:31:50.72Z","labels":{"alertname":"NodeNotReady","node":"hp-01","triage":"now"}},
 {"status":"firing","fingerprint":"g1","startsAt":"2026-10-20T01:31:50.72Z","labels":{"alertname":"KubePodNotReady","namespace":"garage","pod":"garage-0","job":"kube-state-metrics","triage":"now"}},
 {"status":"firing","fingerprint":"g2","startsAt":"2026-10-20T01:31:50.72Z","labels":{"alertname":"KubePodNotReady","namespace":"loki","pod":"alloy-mr2sh","job":"kube-state-metrics","triage":"now"}},
 {"status":"firing","fingerprint":"g3","startsAt":"2026-10-20T01:31:51.10Z","labels":{"alertname":"KubePodNotReady","namespace":"kube-system","pod":"cilium-9p5ns","job":"kube-state-metrics","triage":"now"}}]}'
n="$(grep -c '^claude -p' "$H/calls.log" 2>/dev/null || true)"
[ "$n" = 2 ] && ok "4 alerts, 2 (onset,host) groups → exactly 2 sessions" || bad "4 alerts, 2 (onset,host) groups → exactly 2 sessions" "claude -p calls: $n"
want      "the first pod alert LEADS its group" "(g1): leads group 2026-10-20T01:00:00Z|cluster — 2 sibling(s)"
want      "…a sibling is recorded against the leader, no session" "(g2): same onset+host group (2026-10-20T01:00:00Z|cluster) as g1"
want      "…and the other sibling too" "(g3): same onset+host group (2026-10-20T01:00:00Z|cluster) as g1"
wantcall  "…marked TRIAGED (a repeat notification skips it), pointing at its leader" '"fp-g2":"'"$DAY"'|grouped:g1"'
wantbrief "the leader's brief says it carries the group" "THIS ALERT LEADS A GROUP"
wantbrief "…and names each sibling" "KubePodNotReady (workload:kube-system/cilium) fp g3"
wantnot   "the node alert on another host is NOT folded into the pod group" "(g0): same onset+host group"

scenario group-no-onset-no-merge
go '{"alerts":[{"status":"firing","fingerprint":"n1","labels":{"alertname":"KubePodNotReady","namespace":"garage","pod":"garage-0","job":"kube-state-metrics"}},{"status":"firing","fingerprint":"n2","labels":{"alertname":"KubePodNotReady","namespace":"loki","pod":"alloy-x","job":"kube-state-metrics"}}]}'
n="$(grep -c '^claude -p' "$H/calls.log" 2>/dev/null || true)"
[ "$n" = 2 ] && ok "no startsAt → no onset → no grouping (each alert its own session)" || bad "no startsAt → no onset → no grouping (each alert its own session)" "claude -p calls: $n"

# ── FU-149 budget: counted from WRITE-ONCE spawn- keys (2026-10-20) ──────────────────────────────
# The count used to read the fp- VALUES, which later runs re-mark (subjdup-/window-/…): 15 sessions
# against a cap of 12 on 2026-10-20, gauge reading 12/12 remaining. These pin the new count.
TD="$DAY"
scenario budget-spawn-keys-bind
jq -n --arg d "$TD" '{data: ([range(12)] | map({key: "spawn-\($d)-x\(.)", value: "\($d)|KubePodNotReady/x"}) | from_entries)
  + ([range(12)] | map({key: "fp-x\(.)", value: "subjdup-\($d)"}) | from_entries)}' > "$H/ledger.json"
go "$(alert b1 '{"alertname":"KubePodNotReady","namespace":"garage","pod":"garage-0","job":"kube-state-metrics","triage":"now"}')"
want       "12 spawn- keys today → budget exhausted, even though every fp- value was re-marked" "budget exhausted"
wantnocall "…and no session spawns" "claude -p"

scenario budget-fp-values-no-longer-count
jq -n --arg d "$TD" '{data: ([range(12)] | map({key: "fp-x\(.)", value: "\($d)|KubePodNotReady/x"}) | from_entries)}' > "$H/ledger.json"
go "$(alert b2 '{"alertname":"KubePodNotReady","namespace":"garage","pod":"garage-0","job":"kube-state-metrics","triage":"now"}')"
wantcall "fp- values alone are not the count — clear to spawn" "claude -p"
jq -e --arg p "spawn-$TD-b2-" --arg v "$TD|KubePodNotReady/garage|b2|" '[.data | to_entries[] | select((.key | startswith($p)) and (.value | startswith($v)))] | length == 1' "$H/ledger.json" >/dev/null \
  && ok "…and the admitted session is on record under its own slot key" || bad "slot record" "$(jq -c '.data' "$H/ledger.json" | head -c 400)"

scenario budget-prunes-old-spawn-keys
jq -n '{data: {"spawn-2026-01-01-old": "2026-01-01|X/y"}}' > "$H/ledger.json"
go "$(alert b3 '{"alertname":"KubePodNotReady","namespace":"garage","pod":"garage-0","job":"kube-state-metrics","triage":"now"}')"
wantcall "an earlier day's spawn- key is pruned (json remove)" '"path":"/data/spawn-2026-01-01-old"'

scenario selfref
go "$(alert f13 '{"alertname":"AgentWorkerEgressDropped","source":"oracle-fleet"}')"
want "Agent* alert is self-referential — may PR, must not auto-merge" "SELF-REFERENTIAL"
want "…and the log names WHICH key matched" "alertname='AgentWorkerEgressDropped'"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "#239 — platform_machinery is the THIRD self-referential key"
# Both original keys INFER machinery from something else: a namespace in the platform set, or an
# `Agent*` name. A platform-machinery alert derived from a PUSHGATEWAY metric carries neither.
# RetroReportOverdue (retro_report_last_success_timestamp — no meaningful namespace, name not
# Agent*) went through the gate on 2026-08-11, took a `fix` verdict, was debounce-queued, and put
# a coordinator ride on the retro belt, which only the jail/operator lane can act on; it ended in
# an agent/error latch (homelab#237). The label is declared by the rule AUTHOR, where the fact is
# known — and these assertions are the reason it is testable at all.

scenario platform-machinery-label
go "$(alert f16 '{"alertname":"RetroReportOverdue","severity":"warning","platform_machinery":"true"}')"
want      "the label alone trips the gate (no namespace, no Agent* name)" "SELF-REFERENTIAL"
want      "…and the log names the label as the matching key" "platform_machinery='true'"
wantbrief "…so the brief carries the never-auto-merge cap" "NEVER enable auto-merge on it"
wantbrief "…and asks for the machine-readable marker the debouncer reads" "self-referential: true"
want      "…while triage still RUNS (the label is not triage:none)" "subject=alert:RetroReportOverdue"

# The #237 shape itself, as a witness: strip the label and this alert is dispatchable again. It
# fails if someone ever makes the gate fire on the alertname instead — which is the rot this
# issue exists to avoid, and would make the assertion above pass for the wrong reason.
scenario platform-machinery-witness
go "$(alert f17 '{"alertname":"RetroReportOverdue","severity":"warning"}')"
wantnot "unlabelled RetroReportOverdue is NOT self-referential (the #237 shape)" "SELF-REFERENTIAL"

# Exact-match on "true": anything else is not a declaration. A truthy-ish test would make a
# future `platform_machinery: "false"` mean its own opposite.
scenario platform-machinery-false
go "$(alert f18 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x","platform_machinery":"false"}')"
wantnot "platform_machinery='false' does NOT trip the gate" "SELF-REFERENTIAL"

# ── the PAIRING: the gate is only as good as the rules that stamp the label ──────────────────────
# The assertions above prove the gate reads the label; these prove the label is actually ON the
# alerts it was minted for. Read straight out of the live PrometheusRules — a rule edit that drops
# a stamp fails HERE, which is the only place it can fail (kubeconform has no opinion about labels,
# and the alert would simply become dispatchable again in silence).
section "#239 — the stamped rule set (asserted against the real PrometheusRules)"
stampval() { # <alertname> <file> → "true" | "unset" | "" (alert not found at all)
  A="$1" yq -r '.spec.groups[].rules[] | select(.alert == strenv(A)) | .labels.platform_machinery // "unset"' \
    "$REPO/$2" 2>/dev/null | head -1
}
stamped() { # <alertname> <file>
  local v; v="$(stampval "$1" "$2")"
  [ "$v" = "true" ] && ok "$1 carries platform_machinery (${2##*/resources/})" \
                    || bad "$1 stamped in $2" "got '${v:-alert not found}'"
}
stamped RetroReportOverdue              argocd/resources/pushgateway/prometheusrule.yaml
# CloudflareZoneSpendToggleEnabled left this list 2026-08-12: retired WITH the spend-probe's
# argo leg (entitlement-gated endpoint — docs/cloudflare.md §spend surface), not un-stamped.
stamped CloudflareZonePlanNotFree       argocd/resources/cloudflare-exporter/prometheusrule.yaml
stamped CloudflareSpendProbeBlind       argocd/resources/cloudflare-exporter/prometheusrule.yaml
stamped GithubAppPermissionDrift        argocd/resources/github-exporter/prometheusrule.yaml
stamped CiDispatchStalled               argocd/resources/github-exporter/prometheusrule.yaml
stamped GithubPaidUsage                 argocd/resources/github-exporter/prometheusrule.yaml
stamped GithubActionsMinutesHigh        argocd/resources/github-exporter/prometheusrule.yaml
stamped GithubStorageHeldHigh           argocd/resources/github-exporter/prometheusrule.yaml
stamped GithubRateLimitLow              argocd/resources/github-exporter/prometheusrule.yaml
# …and the counterexample, so the stamp stays LOAD-BEARING rather than decorative: an alert the
# fixer lane legitimately owns (a red master CI run in a claimed repo) must NOT be stamped.
v="$(stampval GithubWorkflowRunFailed argocd/resources/github-exporter/prometheusrule.yaml)"
[ "$v" = "unset" ] && ok "GithubWorkflowRunFailed stays dispatchable (not stamped)" \
                   || bad "GithubWorkflowRunFailed unstamped" "got '${v:-alert not found}'"

# ── THE ROUTING FILTER: what never reaches the lane at all (2026-09-17; `now`-only 2026-10-04) ──
# Tier 0 of the three routing tiers. Since ADR-148 the responder's Alertmanager child route
# carries exactly `triage = "now"`, so a `dig` or `none` alert costs no Sensor trigger, no
# workflow, no clone — `dig` is the grouped deep dig's (deep-dig-argo.yaml), `none` nobody's.
# Nothing downstream can catch a regression here: the route is in a values file kubeconform
# SKIPs, and the in-pod `none|dig` belt would silently absorb a dropped matcher while the
# workflow cost came back. Two readers exist and must agree — the route and
# agents/meta-alert-crosscheck.sh, which would otherwise report every denied alert as stuck
# machinery. So: assert the matcher IS the route's only one, assert the crosscheck applies the
# same predicate, assert the Sensor carries no pause filter, and assert the declarations on the
# rules the filter is FOR.
section "routing — the tier-0 filter (route matcher ⟷ the crosscheck ⟷ the Sensor ⟷ the rule-site labels)"
VALUES="$REPO/argocd/platform/values/kube-prometheus-stack.yaml"
RMATCH="$(yq -r '.alertmanager.config.route.routes[] | select(.receiver == "agent-responder") | .matchers[]' "$VALUES" 2>/dev/null | tr '\n' ' ')"
case "$RMATCH" in
  'triage = "now" ') ok "the responder route takes triage:now and NOTHING else (ADR-148 tier 0)" ;;
  *) bad "responder route is exactly triage = \"now\"" "matchers are: ${RMATCH:-<none>}" ;;
esac
# The crosscheck's predicate, asserted on the SOURCE rather than by running it: its Alertmanager
# read needs the LAN and this harness is hermetic. A dropped `select` here is the loud-but-wrong
# failure (every denied alert reported UNTRIAGED), which is how a belt teaches its reader to
# ignore it — so it is worth a grep-level pin.
XCHK="$REPO/agents/meta-alert-crosscheck.sh"
grep -qF 'select((.labels.triage // "") == "now")' "$XCHK" \
  && ok "meta-alert-crosscheck keeps triage:now only (reader 2 agrees with the route)" \
  || bad "crosscheck keeps triage:now only" "predicate missing from $XCHK"
grep -qF 'routing-dig' "$XCHK" \
  && ok "…and names the dig set once, so a dig alert is the deep dig's, not invisible" \
  || bad "crosscheck names the dig set" "no routing-dig summary line in $XCHK"
grep -qF 'routing-denied' "$XCHK" \
  && ok "…and names the denied set once, so a denied alert is quiet but not invisible" \
  || bad "crosscheck names the denied set" "no routing-denied summary line in $XCHK"
# The Sensor itself carries NO data filter: the 2026-09-16 pause was a never-matching filter on
# `alert-dep`, and ADR-148 replaced the lane rather than un-pausing it — the route above is the
# filter now. A filter left behind here would silently re-pause a lane whose route says `now`.
SFILT="$(yq -r 'select(.kind == "Sensor") | .spec.dependencies[] | select(.name == "alert-dep") | .filters // "none"' "$YAML" 2>/dev/null)"
[ "$SFILT" = "none" ] && ok "the Sensor's alert-dep carries no data filter (the FU-249 pause is gone; the route is the filter)" \
                      || bad "Sensor alert-dep unfiltered" "filters: $SFILT"
# The same rule one level up: a PAUSED lane (a never-matching Sensor filter, the FU-249 shape) is a
# deliberate stop, and without this the crosscheck reports every firing alert as stuck machinery —
# observed live during the 2026-09-17 pause. A belt that cries wolf through a planned stand-down is
# one its reader learns to skip.
grep -qF 'responder PAUSED at the Sensor' "$XCHK" \
  && ok "…and a PAUSED lane reads as a deliberate stop, not as stuck machinery" \
  || bad "crosscheck sees a paused lane" "no pause line in $XCHK"
# The in-pod belt UNDER tier 0: a `dig` that somehow arrives spawns nothing and leaves a marker.
scenario triage-dig
go "$(alert f12d '{"alertname":"KubePodCrashLooping","namespace":"cloudflared","pod":"cloudflared-596888554d-f7zcn","uid":"740fd5bc","job":"kube-state-metrics","triage":"dig"}')"
want       "triage:dig in-pod → skipped as the deep dig's" "triage:dig"
wantnocall "triage:dig → spawns no session" "claude -p"
wantcall   "triage:dig → leaves a dig- marker (a deliberate skip, FU-113a)" '"dig-'

# The rule-site declarations the filter is FOR. Same shape as the #239 stamp assertions above and
# the same reason: a rule edit that drops one makes the alert dispatchable again in silence, and
# no schema has an opinion about labels. Each entry here is an OPERATOR-QUEUE alert — its remedy
# is an act only the operator can take, so a session could only re-conclude the annotation.
triageval() { # <alertname> <file> → "none" | "now" | "dig" | "unset" | "" (alert not found)
  A="$1" yq -r '.spec.groups[].rules[] | select(.alert == strenv(A)) | .labels.triage // "unset"' \
    "$REPO/$2" 2>/dev/null | head -1
}
notriage() { # <alertname> <file>
  local v; v="$(triageval "$1" "$2")"
  [ "$v" = "none" ] && ok "$1 declares triage:none (${2##*/resources/})" \
                    || bad "$1 declares triage:none in $2" "got '${v:-alert not found}'"
}
notriage CodeownerParkWaiting         argocd/resources/github-exporter/prometheusrule.yaml
notriage BlockingCodeownerParkWaiting argocd/resources/github-exporter/prometheusrule.yaml
notriage GithubVendorOutage           argocd/resources/github-exporter/prometheusrule.yaml
notriage AnthropicVendorDegraded      argocd/resources/github-exporter/prometheusrule.yaml
notriage GithubPaidUsage              argocd/resources/github-exporter/prometheusrule.yaml
notriage GithubActionsMinutesHigh     argocd/resources/github-exporter/prometheusrule.yaml
notriage GithubStorageHeldHigh        argocd/resources/github-exporter/prometheusrule.yaml
notriage AgentAttentionStanding       argocd/resources/pushgateway/prometheusrule.yaml
# …and the counterexamples, so `triage: none` stays a JUDGMENT rather than a habit. Both are
# alerts whose cause lives inside something the lane can read, so both must keep costing a
# session: a red master CI run in a claimed repo, and a rate-limit pool that a loop can drain
# (the FU-084 shape). Since every rule carries a value (none|now|dig, 2026-10-03 — the lint holds
# that), "eligible" reads as a value other than `none`, never as the label being absent.
for pair in "GithubWorkflowRunFailed" "GithubRateLimitLow"; do
  v="$(triageval "$pair" argocd/resources/github-exporter/prometheusrule.yaml)"
  case "$v" in now|dig) ok "$pair stays triage-eligible (investigable from in-cluster reads; triage: $v)" ;;
               *) bad "$pair stays triage-eligible" "got '${v:-alert not found}'" ;; esac
done

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "#125 — the two brief rules that ride EVERY triage, not just egress drops"
# Both are 2026-08-08 failures with no schema that could catch them: a session that re-derived from
# scratch on a thread already carrying the answer, and an authoring path that spliced its own tool
# output into the issue body. They are unconditional text, so any alert shape must carry them.

scenario brief-universal-rules
go "$(alert f14 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"prom-db"}')"
wantbrief "dedup hit → read the prior thread before re-deriving" "READ THAT THREAD BEFORE YOU RE-DERIVE"
wantbrief "…and the --json form is named (the plain view renders empty)" "the plain view renders EMPTY under this token"
wantbrief "bodies are composed with --body-file" "gh issue create --body-file"
wantbrief "…never as an interpolated argument" "NEVER build it as an interpolated double-quoted argument"
wantbrief "the one-subject-per-thread boundary rides every triage, not just the graft-prone ones" "ONE SUBJECT PER THREAD"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "#149 — subject identity: a related-but-different subject files FRESH and links, never grafts"
# 2026-08-08, two live grafts by the same mechanism. #103 was born a wk-01 CPU-containment record
# (NodeSystemSaturation); a NodeMemoryMajorPagesFaults triage commented onto it carrying its OWN
# marker, subject:workload:monitoring/kube-prometheus-stack-prometheus-node-exporter — a subject
# with no prior issue anywhere. The dedup search greps COMMENTS, so that thread is now the org-wide
# hit for both resources, permanently (closing it does not unindex the comment). #100 took a third
# alert class the same way. The instinct was FU-133's anti-fragmentation and it was right; the
# mechanism was marker-attachment and it is drift with a mechanism.
#
# ⚠ WHAT THIS CAN AND CANNOT ASSERT. The org-wide 'subject:' search runs INSIDE the session, not in
# this shell — the harness stubs claude, so no search happens here and no fixture can stage one. The
# only lever the manifest holds is the INSTRUCTION the brief carries, so that is what is asserted:
# for an alert whose subject is exactly the grafted one, the brief must (a) compute that subject as
# its own, and (b) instruct filing fresh + linking whenever the thread found does not already carry
# it. A regression that deleted the boundary would fail here even though no issue is ever touched.

# ⚠ UPDATED 2026-09-16 (#1733, FU-232). This scenario used to send the alert WITHOUT its `job`
# label and assert `subject=workload:monitoring/kube-prometheus-stack-prometheus-node-exporter` —
# i.e. it asserted the GRAFT as correct behaviour, because the shape it sent could not reach the
# reporter discriminator. The payload below is the live one, read off Alertmanager 2026-09-16:
# `job=node-exporter` (the scrape job, which is what declares the pod a REPORTER) and
# `instance=192.168.2.182:9100` (the failing node, the only label that names the object at all).
# The #149 boundary the rest of this scenario asserts is unchanged and is the reason it still
# exists — FU-232 makes the subject name the right thing, #149 keeps one subject per thread, and
# they are independent.
scenario subject-identity-graft
go "$(alert f15 '{"alertname":"NodeMemoryMajorPagesFaults","namespace":"monitoring","pod":"kube-prometheus-stack-prometheus-node-exporter-x7k2p","job":"node-exporter","instance":"192.168.2.182:9100"}')"
want      "the reporter's pod is NOT the subject — the failing target is (FU-232)" \
          "subject=instance:192.168.2.182:9100"
wantnot   "…and the node-exporter workload key that made #103 a magnet is gone" \
          "subject=workload:monitoring/kube-prometheus-stack-prometheus-node-exporter"
wantbrief "comment ONLY where the alert's own subject marker is already on the thread" \
          "is ALREADY a marker on that thread"
wantbrief "a related-but-different subject files its OWN issue" "file your OWN issue and cross-reference by LINK"
wantbrief "…and correlates by LINK, in the 'related: #N' form" "related: #N"
wantbrief "never attach a second subject marker to someone else's thread" \
          "NEVER attach your 'subject:' marker to a thread that does not already carry it"
wantbrief "…because the dedup search greps COMMENTS (the aliasing mechanism is stated)" \
          "the dedup search greps COMMENTS"
wantbrief "grouping belongs at Alertmanager/filing, not to a comment (FU-133 leg a)" \
          "Grouping alerts together is Alertmanager's job at filing time"
wantbrief "the marker rule itself is split: FILE always carries it, a COMMENT only on a match" \
          "a COMMENT carries it ONLY on a thread that already does"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "FU-249 (2) — the subject residuals: live kube-state-metrics / pushgateway / github-exporter shapes"
# The 2026-10-03 replay (spikes/responder-week-audit.md §2026-10-03) found the #1733 reporter rule
# skipped `pod` on EVERY kube-state-metrics alert, so a pod-level one — the honorLabels case the
# rule itself described — keyed to the exporter's address or the per-class key: every PodSigkilled
# in the cluster was ONE subject, and DECIDED-ONCE then muted them all. Every payload below is a
# live label set read off Prometheus's ALERTS on 2026-10-04 (the replay fixtures under
# agents/replay/fixtures/responder-subject/ pin the same shapes at the clause level).

scenario ksm-pod-notready-live
go "$(alert s1 '{"alertname":"KubePodNotReady","namespace":"agent-coordinator","pod":"coordinator-sensor-kfmcv-6d7759c844-b2qm6","job":"kube-state-metrics","triage":"now"}')"
want    "KubePodNotReady (job=kube-state-metrics, target set aggregated away) keys to ITS pod" "subject=workload:agent-coordinator/coordinator-sensor-kfmcv"
wantnot "…not the per-class key that made every KubePodNotReady one subject" "subject=alert:KubePodNotReady"

scenario ksm-pod-uid-live
go "$(alert s2 '{"alertname":"PodSigkilled","namespace":"longhorn-system","pod":"engine-image-ei-a4d05f02-2jrm7","uid":"8a50f29d-dff2-4c6e-85a0-c3e4bf0f5039","container":"engine-image-ei-a4d05f02","job":"kube-state-metrics","instance":"10.244.6.51:8080","service":"kube-prometheus-stack-kube-state-metrics","endpoint":"http"}')"
want    "PodSigkilled (uid present — honorLabels brought the pod) keys to ITS pod" "subject=workload:longhorn-system/engine-image-ei"
wantnot "…never to kube-state-metrics' own address" "subject=instance:10.244.6.51:8080"

scenario ksm-object-level-live
go "$(alert s3 '{"alertname":"GithubTokenMintStale","namespace":"agent-coordinator","pod":"kube-prometheus-stack-kube-state-metrics-fd54d4bcb-ggcf8","container":"kube-state-metrics","job":"kube-state-metrics","instance":"10.244.6.51:8080","service":"kube-prometheus-stack-kube-state-metrics","endpoint":"http"}')"
want    "an object-level kube-state-metrics alert with no object label → the per-class key" "subject=alert:GithubTokenMintStale"
wantnot "…and the reporter's own instance is never a subject" "subject=instance:10.244.6.51:8080"
wantnot "…nor its pod" "kube-prometheus-stack-kube-state-metrics"

scenario cronjob-live
go "$(alert s4 '{"alertname":"CronJobNotSucceeding","namespace":"node-maintenance","cronjob":"fstrim-guard-wk-04","pod":"kube-prometheus-stack-kube-state-metrics-fd54d4bcb-ggcf8","container":"kube-state-metrics","job":"kube-state-metrics","instance":"10.244.6.51:8080","service":"kube-prometheus-stack-kube-state-metrics"}')"
want "cronjob is an object label (the daemonset arm's sibling)" "subject=workload:node-maintenance/fstrim-guard-wk-04"

scenario pushgateway-live
go "$(alert s5 '{"alertname":"GarageWriteProbeFailing","namespace":"monitoring","pod":"prometheus-pushgateway-5f67df54bd-kzjs7","container":"pushgateway","job":"garage_write_probe","service":"prometheus-pushgateway","endpoint":"http"}')"
want    "a pushgateway-fed alert (job = the PUSHED name, service tells the reporter) → per-class key" "subject=alert:GarageWriteProbeFailing"
wantnot "…never the pushgateway's own workload (the #241 magnet under a new name)" "workload:monitoring/prometheus-pushgateway"

scenario github-exporter-live
go "$(alert s6 '{"alertname":"AgentErrorFlagged","namespace":"monitoring","repo":"homelab","pod":"github-exporter-68f95b7779-x9fsd","container":"exporter","job":"github-exporter","instance":"10.244.11.154:9504","service":"github-exporter","endpoint":"http-metrics"}')"
want    "github-exporter is a reporter; a bare repo names the subject" "subject=repo:homelab"
wantnot "…never the exporter's workload" "workload:monitoring/github-exporter"
wantnot "…nor the exporter's address" "subject=instance:10.244.11.154:9504"

# The per-day subject ledger keys on (alertname, subject): PveGuestSwapped was skipped as a
# subject-dup on the day PveHostSwapUsed had triaged the same pve host. The harness cannot stage
# the ledger's read-back (the kubectl stub serves an empty ledger), so it pins the KEY the write
# carries — two names on one instance write two different keys.
scenario subject-ledger-alertname
go '{"alerts":[{"status":"firing","fingerprint":"pv1","labels":{"alertname":"PveHostSwapUsed","instance":"192.168.2.59:9100","job":"pve-node"}},{"status":"firing","fingerprint":"pv2","labels":{"alertname":"PveGuestSwapped","instance":"192.168.2.59:9100","job":"pve-node"}}]}'
want "both pve alerts share the subject (the host)" "subject=instance:192.168.2.59:9100"
k1="subj-$(printf '%s' 'PveHostSwapUsed|instance:192.168.2.59:9100' | sha256sum | cut -c1-16)"
k2="subj-$(printf '%s' 'PveGuestSwapped|instance:192.168.2.59:9100' | sha256sum | cut -c1-16)"
wantcall "the subject-ledger key carries the alertname (PveHostSwapUsed)" "\"$k1\":\"triaged-"
wantcall "…so PveGuestSwapped on the same host writes ITS OWN key, not a subject-dup" "\"$k2\":\"triaged-"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "LEG 2 — the resolve leg keys on the recorded verdict, not on the alert"

scenario resolve-fix
searchhit teststuffstash/oracle-iac 77
issuebody 'evidence
alert-fp:r1
fix-verdict: fix' '[]'
go "$(resolved r1 AgentWorkerEgressDropped)"
want       "fix-verdict: fix → stays OPEN, no comment" "OPEN, no comment"
wantnocall "fix-verdict: fix → never closed" "issue close"
wantnocall "fix-verdict: fix → never commented" "issue comment"
wantcall   "fix-verdict: fix → one guarded body edit" "issue edit"
n="$(grep -c '^last-cleared:' "$SCRATCH/rbody.md" 2>/dev/null || echo 0)"
[ "$n" = "1" ] && ok "fix-verdict: fix → exactly 1 last-cleared line" || bad "last-cleared line count" "got $n"
grep -q '^fix-verdict:' "$SCRATCH/rbody.md" 2>/dev/null && grep -q '^alert-fp:r1' "$SCRATCH/rbody.md" 2>/dev/null \
  && ok "fix-verdict: fix → verdict + alert-fp markers survive the rewrite" \
  || bad "markers survive the rewrite" "a marker was lost"

scenario resolve-fix-second-clear
searchhit teststuffstash/oracle-iac 77
issuebody 'evidence
alert-fp:r1
fix-verdict: fix
last-cleared: 2026-08-07T23:00:00Z — AgentWorkerEgressDropped stopped firing (alert-fp:r1).' '[]'
go "$(resolved r1 AgentWorkerEgressDropped)"
n="$(grep -c '^last-cleared:' "$SCRATCH/rbody.md" 2>/dev/null || echo 0)"
[ "$n" = "1" ] && ok "second clear → still exactly 1 line (N clears never accumulate)" || bad "second-clear line count" "got $n"

scenario resolve-report-only
searchhit teststuffstash/homelab 77
issuebody 'evidence
alert-fp:r2
fix-verdict: report-only' '[{"user":{"login":"homelab-agents-1234[bot]","type":"Bot"}}]'
go "$(resolved r2 PVCNearFull)"
want     "report-only, bots only → commented + CLOSED (unchanged)" "commented + CLOSED"
wantcall "report-only, bots only → the ✅ comment is still posted" "issue comment"
wantcall "report-only → close issued" "issue close"

# ── #148: the OTHER churn path. PR#129 gave the single-line treatment to 'fix' verdicts only, so
# report-only + human-engaged kept commenting every clear on a thread that never closes: 27 of the
# 80 comments homelab took on 2026-08-08 were this leg, #63 four in ~2h of PSI flapping. An open
# issue is exactly where a per-clear comment is unbounded, so it gets the body line instead.
scenario resolve-report-only-human
searchhit teststuffstash/homelab 77
issuebody 'evidence
alert-fp:r3
fix-verdict: report-only' '[{"user":{"login":"RasmusSoot","type":"User"}}]'
go "$(resolved r3 PVCNearFull)"
want       "report-only + a human → left OPEN (unchanged)" "left OPEN"
wantnocall "report-only + a human → not closed" "issue close"
wantnocall "report-only + a human → NO ✅ comment any more (#148)" "issue comment"
wantcall   "report-only + a human → one guarded body edit instead" "issue edit"
n="$(grep -c '^last-cleared:' "$SCRATCH/rbody.md" 2>/dev/null || echo 0)"
[ "$n" = "1" ] && ok "report-only + a human → exactly 1 last-cleared line" || bad "open-issue last-cleared count" "got $n"
grep -q '^alert-fp:r3' "$SCRATCH/rbody.md" 2>/dev/null && grep -q '^fix-verdict: report-only' "$SCRATCH/rbody.md" 2>/dev/null \
  && ok "report-only + a human → markers survive the rewrite" \
  || bad "markers survive the rewrite (report-only)" "a marker was lost"

scenario resolve-report-only-human-second-clear
searchhit teststuffstash/homelab 77
issuebody 'evidence
alert-fp:r3
fix-verdict: report-only
last-cleared: 2026-08-07T23:00:00Z — PVCNearFull stopped firing (alert-fp:r3). A human is engaged.' '[{"user":{"login":"RasmusSoot","type":"User"}}]'
go "$(resolved r3 PVCNearFull)"
wantnocall "second clear on an OPEN human-engaged issue → ZERO new comments (the flap case)" "issue comment"
n="$(grep -c '^last-cleared:' "$SCRATCH/rbody.md" 2>/dev/null || echo 0)"
[ "$n" = "1" ] && ok "second clear → still exactly 1 line (N flaps never accumulate)" || bad "second-clear line count (open issue)" "got $n"

scenario resolve-report-only-human-no-marker
searchhit teststuffstash/homelab 77
issuebody 'a body the search matched via a COMMENT — it carries no alert-fp line of its own' '[{"user":{"login":"RasmusSoot","type":"User"}}]'
go "$(resolved r8 PVCNearFull)"
want       "no alert-fp in the body → left untouched, never half-written" "left untouched"
wantnocall "…and still no comment (an unguarded body is not a reason to churn)" "issue comment"
wantnocall "…and still not closed" "issue close"

scenario resolve-no-verdict
searchhit teststuffstash/homelab 77
issuebody 'no verdict line here
alert-fp:r4' '[]'
go "$(resolved r4 PVCNearFull)"
want "no verdict recorded → legacy behaviour (comment + close)" "commented + CLOSED"

scenario resolve-unreadable
searchhit teststuffstash/homelab 77
go "$(resolved r5 PVCNearFull)"                 # no fixture → gh issue view exits 1
want       "unreadable issue → left alone (never close on a failed read)" "left alone"
wantnocall "unreadable issue → not closed" "issue close"
wantnocall "unreadable issue → not commented" "issue comment"

scenario resolve-partial-read
searchhit teststuffstash/homelab 77
printf '{"body":"alert-fp:r6","labels":[' > "$H/gh/issue-77.json"   # truncated, still exit 0
go "$(resolved r6 PVCNearFull)"
want       "PARTIAL read → left alone (the jq -e parse guard)" "left alone"
wantnocall "PARTIAL read → not closed" "issue close"
wantnocall "PARTIAL read → not commented" "issue comment"

scenario resolve-nothing-open
printf '[]' > "$H/gh/search.json"
go "$(resolved r7 PVCNearFull)"
want "resolved with no open issue → nothing to close" "nothing to close"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "VERDICT read-back follows a RE-ROUTED filing"
# STEP 1 can land a session on ANY claimed repo, so searching only (default, platform) would drop
# the verdict: the issue would sit unlabelled and the bell would never ring.

scenario verdict-rerouted
printf '[]' > "$H/gh/search.json"
printf '[]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '[{number:42, body:"alert-fp:v1\nfix-verdict: fix"}]' > "$H/gh/verdict-list-teststuffstash_sleep-iac.json"
jq -n '{body:"alert-fp:v1\nfix-verdict: fix"}' > "$H/gh/verdict-issue.json"
go "$(alert v1 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want     "verdict found on the re-routed repo and labelled agent-fix" "sleep-iac#42 labelled agent-fix"
wantcall "verdict → /fix-verdict bell rung" "/fix-verdict"

# …and APP-ward, not just -iac-ward (#154). STEP 1's own rule routes to the stack's app repo when
# the fix is that stack's application code — a workflow file in a stack repo is app-repo surface.
# Filtering the candidates to `-iac` names made those filings inert: oracle-fleet#228 carried
# 'fix-verdict: fix' and sat unlabelled for ~6h until a human hand-queued it.
scenario verdict-rerouted-app-repo
printf '[]' > "$H/gh/search.json"
printf '[]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '[{number:228, body:"alert-fp:v2\nfix-verdict: fix"}]' > "$H/gh/verdict-list-teststuffstash_oracle-fleet.json"
jq -n '{body:"alert-fp:v2\nfix-verdict: fix"}' > "$H/gh/verdict-issue.json"
go "$(alert v2 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want     "verdict on a claimed APP repo found and labelled agent-fix" "oracle-fleet#228 labelled agent-fix"
wantnot  "app-repo verdict → not written off as unfindable" "nothing to label"
wantcall "app-repo verdict → /fix-verdict bell rung" "/fix-verdict"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "BIND-AT-FILING — Cause: line → native sub-issue edge (ADR-094, S6)"

# When the issue body carries a line-anchored 'Cause: #<n>' marker and the cause issue exists,
# the shell POSTs the native sub-issue edge, same pattern as .agents/fix.yaml. Same repo only.

scenario cause-line-valid
printf '[]' > "$H/gh/search.json"
jq -n '[{number:999, body:"evidence\nalert-fp:c1\nCause: #123\nfix-verdict: fix", id:123999}]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '{body:"evidence\nalert-fp:c1\nCause: #123\nfix-verdict: fix", id:123999}' > "$H/gh/verdict-issue.json"
# Additional fixtures for the cause issue and API calls
jq -n '{id:123123}' > "$H/gh/cause-issue.json"
go "$(alert c1 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want      "cause line present → issue filed with fix-verdict: fix" "labelled agent-fix"
wantcall  "cause line valid → POST to /sub_issues endpoint" "/sub_issues"
want      "cause line valid → logged as 'linked as sub-issue'" "linked as sub-issue"

scenario cause-line-absent
printf '[]' > "$H/gh/search.json"
jq -n '[{number:999, body:"evidence\nalert-fp:c2\nfix-verdict: fix", id:123999}]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '{body:"evidence\nalert-fp:c2\nfix-verdict: fix", id:123999}' > "$H/gh/verdict-issue.json"
go "$(alert c2 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want       "no cause line → issue filed normally" "labelled agent-fix"
wantnocall "no cause line → no /sub_issues POST" "/sub_issues"

scenario cause-line-malformed
printf '[]' > "$H/gh/search.json"
jq -n '[{number:999, body:"evidence\nalert-fp:c3\nCause: invalid\nfix-verdict: fix", id:123999}]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '{body:"evidence\nalert-fp:c3\nCause: invalid\nfix-verdict: fix", id:123999}' > "$H/gh/verdict-issue.json"
go "$(alert c3 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want       "malformed cause line → issue filed normally" "labelled agent-fix"
wantnocall "malformed cause line → no /sub_issues POST" "/sub_issues"

scenario cause-line-already-bound
printf '[]' > "$H/gh/search.json"
jq -n '[{number:999, body:"evidence\nalert-fp:c4\nCause: #123\nfix-verdict: fix", id:123999}]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '{id:123123}' > "$H/gh/cause-issue.json"
# The child issue already has a parent (simulating a previous bind). The stub reads verdict-issue.json
# for the */issues/999 API call, so include parent there.
jq -n '{body:"evidence\nalert-fp:c4\nCause: #123\nfix-verdict: fix", id:123999, parent:{id:123123}}' > "$H/gh/verdict-issue.json"
go "$(alert c4 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want       "already bound → issue filed normally" "labelled agent-fix"
wantnocall "already bound → no /sub_issues POST" "/sub_issues"
want       "already bound → logged as 'skip re-link'" "skip re-link"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "#1733 — a HUMAN's close is a decision the session is told about"
# The reopen belt (FU-133 subject + alert-fp) restores a closed thread so a FLAPPING alert does not
# churn new issues — and it had no opinion about WHO closed the thread. Measured on the live board
# 2026-09-16: homelab#103 closed by the operator and reopened by this lane FIVE times since
# 2026-08-05; #100 and #121 three times each; #542/#811/#241/#538 all reopened after an operator
# close, two of them within 48 h of the 2026-09-14 responder pass.
#
# The BELT is the guard and is pinned by `agents/replay/fixtures/responder-reopen/human-closed`
# (it re-closes after the session, ADR-094: the LLM judges, the shell acts). What THIS section
# asserts is the other half — that the session is TOLD, so it spends no turns on a reopen that gets
# reverted and its own record reads honestly.

scenario human-closed-note
searchhit teststuffstash/homelab 103
printf '[{"event":"closed","actor":{"login":"RasmusSoot","type":"User"},"created_at":"2026-08-30T20:19:41Z"}]' > "$H/gh/events.json"
go "$(alert f20 '{"alertname":"NodeSystemSaturation","namespace":"monitoring","node":"wk-01"}')"
want      "the human close is named in the log" "HUMAN-CLOSED"
wantbrief "the brief names the threads the belt will restore" "HUMAN-CLOSED THREADS"
wantbrief "…and says what to do instead of reopening" "COMMENT on it and leave it closed"
wantbrief "…and keeps the flap case legal (machinery undoing machinery)" \
          "Reopening is for a thread the resolve leg closed when its alert cleared"

scenario machine-closed-no-note
searchhit teststuffstash/homelab 103
printf '[{"event":"closed","actor":{"login":"homelab-agents-1234[bot]","type":"Bot"},"created_at":"2026-08-04T10:07:11Z"}]' > "$H/gh/events.json"
go "$(alert f21 '{"alertname":"NodeSystemSaturation","namespace":"monitoring","node":"wk-01"}')"
wantnot   "a lane-closed thread is NOT flagged — the flap case is untouched" "HUMAN-CLOSED"
wantbrief "…and the ordinary reopen instruction still stands" "REOPEN that one"

scenario close-actor-unreadable
searchhit teststuffstash/homelab 103
go "$(alert f22 '{"alertname":"NodeSystemSaturation","namespace":"monitoring","node":"wk-01"}')"
want      "an unreadable close actor says so by name" "close actor unreadable"
wantnot   "…and does NOT claim a human close it cannot prove" "HUMAN-CLOSED"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "FU-230 — the DECLARED window: grace, then ownership by silence (ruling 2026-10-09)"
# The window used to SKIP every alert it named, cluster-wide. Three defects (2026-10-08/09): the
# record lapsed mid-window (fixed 2 h term → ~8 sessions on the 04:57Z KubePodNotReady burst),
# `close` deleted it one `for:` early (nx-01 13:44Z → 4 sessions 13:45–13:47Z), and a NEW named
# alert was owned by nobody. Now: a named, unclaimed `now` alert waits ONE grace in the
# window-grace step (no semaphore), then `respond` re-reads Alertmanager — claimed (silenced) → no
# session; cleared → no session; else triage with the window in the brief.

_window() { # <alert,alert,...> [extra jq object]
  jq -n --arg a "$1" --argjson x "${2:-{\}}" '{data:{"w-wk-03-1":({id:"wk-03-1", by:"node-maintenance.sh",
      opened_at:"2026-01-01T00:00:00Z", until:"2099-01-01T00:00:00Z", node:"wk-03", note:"",
      reason:"node-maintenance window on wk-03 — planned cordon/drain/shutdown",
      alerts:($a|split(","))} + $x | tojson)}}' > "$H/window.json"
}
_am() { # <fp> <silencedBy-json-array> — Alertmanager's view of one alert, after the grace
  jq -n --arg fp "$1" --argjson s "$2" '[{fingerprint:$fp, labels:{alertname:"x"}, status:{state:(if ($s|length) > 0 then "suppressed" else "active" end), silencedBy:$s, inhibitedBy:[]}}]' > "$H/am.json"
}
KPNR='{"alertname":"KubePodNotReady","namespace":"kube-system","pod":"cilium-przdf"}'

scenario window-claimed
_window "KubePodNotReady,CiliumUnreachableNodes"; _am w1 '["s-123"]'
go "$(alert w1 "$KPNR")"
want     "a named alert the window CLAIMED (silence) spawns no session" "CLAIMED by silence s-123"
wantnot  "…and never reaches the triage" "subject="
wantcall "…with a claimed- marker, so a deliberate stop is not a drop (FU-113a)" '"claimed-'

scenario window-unclaimed
_window "KubePodNotReady,CiliumUnreachableNodes"; _am w1b '[]'
go "$(alert w1b "$KPNR")"
want      "a named alert NOBODY claimed after the grace triages (defect 3: owned by nobody → the responder)" "UNCLAIMED after the grace"
want      "…a real triage" "subject=workload:kube-system/cilium"
wantbrief "…and the brief names the window, id + reason" "DECLARED WINDOW wk-03-1 names this alert — node-maintenance window on wk-03"
wantbrief "…as context to test, never as the conclusion" "a hypothesis to test"
wantnocall "…and writes no window- or claimed- marker" '"claimed-'

scenario window-cleared
_window "KubePodNotReady"; printf '[]' > "$H/am.json"
go "$(alert w1c "$KPNR")"
want     "a named alert that cleared during the grace spawns no session" "cleared during the grace"
wantcall "…with a window- marker" '"window-'

scenario window-am-unreadable
_window "KubePodNotReady"
go "$(alert w1d "$KPNR")"
want    "an UNREADABLE Alertmanager claims nothing (rule #6)" "Alertmanager unreadable"
want    "…so the named alert triages" "UNCLAIMED after the grace"

scenario window-tail
_window "KubePodNotReady" '{"until":"2026-01-01T01:00:00Z","closed_at":"2026-01-01T01:00:00Z","tail_until":"2099-01-01T00:00:00Z"}'; _am w1e '["s-9"]'
go "$(alert w1e "$KPNR")"
want    "a CLOSED window in its tail still owns what it named (defect 2: the alert fires a for: after close)" "CLAIMED by silence s-9"
want    "…and says it is in its tail" "tail until 2099-01-01T00:00:00Z"

scenario window-tail-over
_window "KubePodNotReady" '{"until":"2026-01-01T01:00:00Z","closed_at":"2026-01-01T01:00:00Z","tail_until":"2026-01-01T01:20:00Z"}'; _am w1f '["s-9"]'
go "$(alert w1f "$KPNR")"
wantnot "a closed window past its tail is history, not a window" "DECLARED WINDOW"
want    "…and the alert triages" "subject=workload:kube-system/cilium"

scenario window-undeclared
_window "KubeDaemonSetRolloutStuck,CiliumUnreachableNodes"
go "$(alert w2 '{"alertname":"GarageClusterFlapping","namespace":"garage","pod":"garage-2"}')"
wantnot   "an UNdeclared alert is not held by an open window" "DECLARED WINDOW wk-03-1 names"
want      "…and triages at once — scoping is by alert NAME, never by node or namespace" "subject=workload:garage/garage-2"
wantbrief "…with the live window in its brief as context" "A DECLARED WINDOW IS LIVE, and it does NOT name this alert"

scenario window-expired
jq -n '{data:{"w-old":({id:"wk-03-old", by:"node-maintenance.sh", opened_at:"2020-01-01T00:00:00Z",
   until:"2020-01-01T03:00:00Z", node:"wk-03", note:"", reason:"an old window",
   alerts:["KubeDaemonSetRolloutStuck"]} | tojson)}}' > "$H/window.json"
go "$(alert w3 '{"alertname":"KubeDaemonSetRolloutStuck","namespace":"kube-system","daemonset":"cilium"}')"
wantnot "an EXPIRED (lapsed) window holds nothing" "DECLARED WINDOW"
want    "…and the alert triages" "subject=workload:kube-system/cilium"
wantnocall "…and no Alertmanager read is spent without a live window" "/api/v2/alerts"

scenario window-absent
go "$(alert w4 '{"alertname":"KubeDaemonSetRolloutStuck","namespace":"kube-system","daemonset":"cilium"}')"
wantnot "an unreadable/absent record reads as NO window (rule #6)" "DECLARED WINDOW"
want    "…and the alert triages" "subject=workload:kube-system/cilium"

# ── the window-grace STEP (its own template, extracted the same way) ──────────────────────────
yq -r 'select(.kind == "WorkflowTemplate") | .spec.templates[] | select(.name == "window-grace") | .container.args[0]' \
   "$YAML" > "$TMP/grace.sh"
bash -n "$TMP/grace.sh" && [ -s "$TMP/grace.sh" ] && ok "the window-grace script extracts and parses" || bad "window-grace extract" "empty or invalid"
grace() { # <payload> [attempt] → $GOUT, $GRC
  GOUT="$(PAYLOAD="$1" GRACE_ATTEMPT="${2:-0}" AM_URL=http://am.test:9093 HOME="$TMP/home" PATH="$BIN:$PATH" bash "$TMP/grace.sh" 2>&1)"; GRC=$?
}
scenario grace-named-unclaimed
_window "KubePodNotReady"; _am g1 '[]'
grace "$(alert g1 "$KPNR")"
[ "$GRC" -eq 1 ] && grep -q 'GRACE: one retry in 10m' <<<"$GOUT" && ok "a named, unclaimed alert DEFERS (exit 1 → the step's 10m retry)" || bad "grace named/unclaimed" "rc=$GRC: $GOUT"
wantcall "…with a deferred- marker the crosscheck reads as 'will retry'" '"deferred-'
scenario grace-retry
_window "KubePodNotReady"; _am g2 '[]'
grace "$(alert g2 "$KPNR")" 1
[ "$GRC" -eq 0 ] && ok "the retry attempt always proceeds — ONE grace, never two" || bad "grace retry" "rc=$GRC: $GOUT"
scenario grace-claimed
_window "KubePodNotReady"; _am g3 '["s-1"]'
grace "$(alert g3 "$KPNR")"
[ "$GRC" -eq 0 ] && ok "an already-claimed alert does not wait" || bad "grace claimed" "rc=$GRC: $GOUT"
scenario grace-unnamed
_window "CiliumUnreachableNodes"; _am g4 '[]'
grace "$(alert g4 "$KPNR")"
[ "$GRC" -eq 0 ] && ok "an alert the window does NOT name does not wait (the narrower scope)" || bad "grace unnamed" "rc=$GRC: $GOUT"
scenario grace-no-window
grace "$(alert g5 "$KPNR")"
[ "$GRC" -eq 0 ] && ok "no window record → no wait (unreadable reads as none)" || bad "grace no window" "rc=$GRC: $GOUT"
scenario grace-am-unreadable
_window "KubePodNotReady"
grace "$(alert g6 "$KPNR")"
[ "$GRC" -eq 1 ] && ok "an unreadable Alertmanager still graces a named alert (a delay, never a drop)" || bad "grace AM unreadable" "rc=$GRC: $GOUT"
scenario grace-dig
_window "KubePodNotReady"; _am g7 '[]'
grace "$(alert g7 '{"alertname":"KubePodNotReady","namespace":"x","pod":"y","triage":"dig"}')"
[ "$GRC" -eq 0 ] && ok "a triage:dig alert never waits (not this lane's)" || bad "grace dig" "rc=$GRC: $GOUT"
scenario grace-tail
_window "KubePodNotReady" '{"until":"2026-01-01T01:00:00Z","closed_at":"2026-01-01T01:00:00Z","tail_until":"2099-01-01T00:00:00Z"}'; _am g8 '[]'
grace "$(alert g8 "$KPNR")"
[ "$GRC" -eq 1 ] && ok "a closed window in its TAIL still graces what it named" || bad "grace tail" "rc=$GRC: $GOUT"

# ── structure: the grace holds NO subscription slot ──────────────────────────────────────────
WT='select(.kind == "WorkflowTemplate")'
# yq prints a `---` separator for each non-matching document of this multi-doc file; drop them.
yqw() { yq -r "$WT | $1" "$YAML" | grep -v -e '^---$' -e '^$'; }
[ "$(yqw '.spec.synchronization // "none"')" = none ] \
  && ok "no WORKFLOW-level semaphore (it would be held through the grace's backoff)" || bad "semaphore placement" "spec.synchronization is set"
[ "$(yqw '.spec.templates[] | select(.name == "respond") | .synchronization.semaphores[0].configMapKeyRef.name')" = subscription-capacity ] \
  && ok "the subscription semaphore sits on the respond step" || bad "semaphore placement" "respond has no subscription-capacity semaphore"
[ "$(yqw '.spec.templates[] | select(.name == "window-grace") | .synchronization // "none"')" = none ] \
  && ok "the window-grace step takes no semaphore" || bad "semaphore placement" "window-grace is synchronized"
_order="$(yqw '.spec.templates[] | select(.name == "main") | [.steps[][].template] | join(",")')"
[ "$(yqw '.spec.entrypoint')" = main ] && [ "$_order" = "window-grace,respond-retry" ] \
  && ok "main runs window-grace BEFORE the respond retry wrapper" || bad "step order" "entrypoint=$(yqw '.spec.entrypoint') order=$_order"

# ── FU-198 (ruling 2026-10-14): the retry must not hold the subscription semaphore ─────────────
# The FU-113(b) retry exists to wait out the FU-088 latch — i.e. to wait for CAPACITY — so a backoff
# that holds a slot is the defect (10-09 01:50–04:50Z: five `respond-*` in backoff held all five
# slots). Whether Argo releases a template-level lock during a backoff was asserted, not observed,
# so the release is made STRUCTURAL: the retry lives on a wrapper steps template, the semaphore on
# the leaf it calls, and every attempt is a fresh node that acquires and releases. These assertions
# are the invariant — putting `retryStrategy` back on the synchronized template, or moving the
# semaphore up onto the wrapper, reds here.
_sync="$(yqw '.spec.templates[] | select(.synchronization != null) | .name')"
[ "$_sync" = respond ] \
  && ok "exactly one template is synchronized, and it is the respond leaf" || bad "FU-198 semaphore placement" "synchronized templates: '$_sync'"
[ "$(yqw '.spec.templates[] | select(.synchronization != null) | .retryStrategy // "none"')" = none ] \
  && ok "the template holding the semaphore carries NO retryStrategy (no backoff can hold a slot)" || bad "FU-198 retry placement" "the synchronized template still carries a retryStrategy"
[ "$(yqw '.spec.templates[] | select(.name == "respond-retry") | .retryStrategy.limit')" = 6 ] \
  && ok "the retry lives on the respond-retry wrapper (limit 6)" || bad "FU-198 retry placement" "respond-retry has no retryStrategy"
_retry_backoff="$(yqw '.spec.templates[] | select(.name == "respond-retry") | .retryStrategy.backoff | [.duration, .factor] | join("x")')"
[ "$_retry_backoff" = "15mx2" ] \
  && ok "…with the FU-113(b) backoff preserved (15m, factor 2)" || bad "FU-198 retry placement" "backoff=$_retry_backoff"
[ "$(yqw '.spec.templates[] | select(.name == "respond-retry") | .synchronization // "none"')" = none ] \
  && ok "…and the wrapper itself takes no semaphore" || bad "FU-198 semaphore placement" "respond-retry is synchronized"
# The caller edge, both halves: main's respond step must point at the wrapper, and the wrapper's
# step at the leaf. Without the first the retry is gone; without the second the triage never runs.
[ "$(yqw '.spec.templates[] | select(.name == "main") | .steps[][] | select(.name == "respond") | .template')" = respond-retry ] \
  && ok "main's respond step calls the retry wrapper" || bad "FU-198 caller edge" "main's respond step does not call respond-retry"
[ "$(yqw '.spec.templates[] | select(.name == "respond-retry") | .steps[][] | .template')" = respond ] \
  && ok "…and the wrapper's step calls the respond leaf" || bad "FU-198 caller edge" "respond-retry does not call respond"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "FU-210 / FU-231 — the §A1 transcript + finding record"
# A triage that files nothing used to leave NOTHING: the 2026-09-03 forgejo-pg-1 session marked the
# subject triaged, filed no issue anywhere, and the probe lane deferred to it as COVERED while the
# alert stood 8 h. The decision was unrecoverable. So every session now writes its transcript, its
# input alert and a typed finding to s3://agent-transcripts/homelab/alert-<fp>/responder-r1-<ts>/.
# What the harness can hold: the prefix shape, WHICH files go up, that the verdict reaches the
# finding record, and — the load-bearing half — that a missing key degrades instead of failing.

scenario capture-degrades
printf '[]' > "$H/gh/search.json"
go "$(alert ts1 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want      "no S3 key → capture skipped, loudly" "no S3 key in pod"
want      "…and the triage itself still completes" "subject=pvc:monitoring/x"
wantnocall "…and nothing is written to the bucket" "s5cmd"

scenario capture-uploads
printf '[]' > "$H/gh/search.json"
printf '[]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
go_ts "$(alert ts2 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want     "the prefix is FU-210's: homelab/alert-<fp>/responder-r1-<ts>" "s3://agent-transcripts/homelab/alert-ts2/responder-r1-"
wantcall "the INPUT alert is captured (the record is replayable)" "cp $SCRATCH/alert-one.json"
wantcall "the session's own words are captured" "cp $SCRATCH/triage.log"
wantcall "…with the A1 manifest beside them" "cp $SCRATCH/ts-manifest.json"
wantcall "…and the FU-231 typed finding record" "cp $SCRATCH/ts-finding.json"
want     "a triage that filed NOTHING still records a finding — the 09-03 shape" "verdict='none' issue='none'"

# The verdict must REACH the record, or the finding is a list of alerts rather than of decisions.
scenario capture-finding-verdict
printf '[]' > "$H/gh/search.json"
printf '[]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '[{number:42, body:"alert-fp:ts3\nfix-verdict: fix"}]' > "$H/gh/verdict-list-teststuffstash_sleep-iac.json"
jq -n '{body:"alert-fp:ts3\nfix-verdict: fix"}' > "$H/gh/verdict-issue.json"
go_ts "$(alert ts3 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
want "the finding carries the verdict and the filed issue" "verdict='fix' issue='teststuffstash/sleep-iac#42'"

# The capture runs BEFORE the post-session belts, so a failure down there cannot cost the
# transcript — that ordering IS the FU-210 property and is worth pinning rather than trusting.
scenario capture-precedes-belts
printf '[]' > "$H/gh/search.json"
go_ts "$(alert ts4 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
tsline="$(grep -n 'transcripts: uploaded' "$H/out.txt" | head -1 | cut -d: -f1)"
vline="$(grep -n 'verdict:' "$H/out.txt" | head -1 | cut -d: -f1)"
{ [ -n "$tsline" ] && [ -n "$vline" ] && [ "$tsline" -lt "$vline" ]; } \
  && ok "the transcript upload precedes the verdict/dispatch belts" \
  || bad "transcript upload precedes the belts" "upload at line ${tsline:-none}, verdict at ${vline:-none}"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "#1274 — REMEDIATION-WOULD shadow marker (dial trial, leg 1)"
# The responder triage session's output gains ONE structured line when its verdict names a
# mechanical remediation it would have performed had the dial been armed. The brief carries the
# instruction unconditionally (no stack conditional); the LLM emits the line whenever a mechanical
# IMPERATIVE remediation applies — independent of fix-verdict — and omits it only when none does.
# An imperative remediation (delete a wedged pod, clear a WAL) is not a PR, so those triages land
# report-only: the old "do NOT emit when report-only" clause suppressed the marker in exactly the
# class the dial measures (a 2026-10-09 triage wrote "No remediation applies, so there is no
# REMEDIATION-WOULD line"). The claude stub captures the brief, so we assert the instruction shape
# here; the LLM-side emission is verified in production by the first real stack-alert triage.

scenario remediation-would-marker
go "$(alert rw1 '{"alertname":"AgentWorkerEgressDropped","source":"oracle-fleet","severity":"warning"}')"
wantbrief "remediation-would → brief carries the REMEDIATION-WOULD instruction" "REMEDIATION-WOULD MARKER"
wantbrief "remediation-would → instruction names the marker format" "REMEDIATION-WOULD: <verb>"
wantbrief "remediation-would → ABSENT only when no imperative remediation applies" "The ONLY reason to omit it: no mechanical imperative remediation applies"
wantbrief "remediation-would → no action = NO marker (never a 'none' line)" "then print NO marker at all (never 'REMEDIATION-WOULD: none'"
wantbrief "remediation-would → the marker is independent of fix-verdict" "This line is INDEPENDENT of your fix-verdict"
wantbrief "remediation-would → PRESENT on a report-only verdict that names one" "a report-only verdict that names an imperative remediation MUST still carry the line"
grep -qF -- "Do NOT emit this line when your verdict is report-only" "$H/brief.txt" 2>/dev/null \
  && bad "remediation-would → no report-only suppression clause" "brief still suppresses the marker on report-only" \
  || ok "remediation-would → no report-only suppression clause"
wantbrief "remediation-would → instruction says at most one per session" "At most one per distinct remediation per session"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "goal#818 leg 2 — the would-lines are TYPED into finding.json (remediation_would)"
# Leg 1 (#1274) taught the session to print the line; until this leg it lived only in triage.log
# prose and nothing could score it. The shell harvests every line-anchored marker deterministically
# (never model-emitted JSON) into {verb,target,reason,raw}; /board-sweep scores the entries into
# docs/agents/remediation-would-scoreboard.md. Three shapes: none → [], one, two (+ an echoed
# duplicate collapsed, + a malformed line kept raw so it is still scored).
wantwould() { # <label> <jq-predicate over the finding>
  jq -e "$2" "$SCRATCH/ts-finding.json" >/dev/null 2>&1 && ok "$1" || bad "$1" "finding.json fails: $2 — got $(jq -c .remediation_would "$SCRATCH/ts-finding.json" 2>/dev/null)"
}

scenario would-none
printf '[]' > "$H/gh/search.json"; rm -f "$SCRATCH/ts-finding.json"
go_ts "$(alert rw0 '{"alertname":"PVCNearFull","namespace":"oracle-fleet","persistentvolumeclaim":"x"}')"
wantwould "no would-line → remediation_would is an EMPTY ARRAY (typed, not absent)" '.remediation_would == []'
wantwould "…and the schema id stays responder-finding/v1 (additive field)" '.schema == "responder-finding/v1"'
want      "…and the finding line reports the count" "remediation_would=0"

scenario would-one
printf '[]' > "$H/gh/search.json"; rm -f "$SCRATCH/ts-finding.json"
printf 'REMEDIATION-WOULD: delete oracle-fleet/pod/ert-mock-7f9c4-x2v1b — CrashLoopBackOff on a config already fixed on master\n' > "$H/session-says.txt"
go_ts "$(alert rw1b '{"alertname":"PVCNearFull","namespace":"oracle-fleet","persistentvolumeclaim":"x"}')"
wantwould "one would-line → one entry" '.remediation_would | length == 1'
wantwould "…parsed into verb / target / reason" '.remediation_would[0] | .verb == "delete" and .target == "oracle-fleet/pod/ert-mock-7f9c4-x2v1b" and .reason == "CrashLoopBackOff on a config already fixed on master"'
wantwould "…with the raw action text kept verbatim" '.remediation_would[0].raw | startswith("delete oracle-fleet/pod/ert-mock-7f9c4-x2v1b — ")'
want      "…and the finding line reports the count" "remediation_would=1"

scenario would-two
printf '[]' > "$H/gh/search.json"; rm -f "$SCRATCH/ts-finding.json"
cat > "$H/session-says.txt" <<'SAYS'
REMEDIATION-WOULD: delete monitoring/pod/loki-0 — WAL replay wedged on a torn segment
some prose that mentions REMEDIATION-WOULD: mid-line is NOT a marker
  - **REMEDIATION-WOULD:** restart oracle-fleet/deployment/ert-mock -- crashloop on a stale config
REMEDIATION-WOULD: delete monitoring/pod/loki-0 — WAL replay wedged on a torn segment
REMEDIATION-WOULD: clear the stuck thing
SAYS
go_ts "$(alert rw2 '{"alertname":"PVCNearFull","namespace":"oracle-fleet","persistentvolumeclaim":"x"}')"
wantwould "two distinct would-lines (+ an echoed duplicate) → entries in order, duplicate collapsed" '[.remediation_would[].verb] == ["delete","restart",null]'
wantwould "…a bulleted/bolded marker still parses (ASCII -- separator accepted)" '.remediation_would[1].target == "oracle-fleet/deployment/ert-mock"'
wantwould "…a mid-line mention is NOT harvested" 'all(.remediation_would[]; .raw | contains("mid-line") | not)'
wantwould "…a malformed line is kept raw with null parts, so it is still scored" '.remediation_would[2] == {verb:null,target:null,reason:null,raw:"clear the stuck thing"}'

# The shell half of the same contract: a REPORT-ONLY verdict whose session named an imperative
# remediation keeps its would-line in finding.json — the harvest never keys on the verdict.
scenario would-report-only
printf '[]' > "$H/gh/search.json"; rm -f "$SCRATCH/ts-finding.json"
jq -n '[{number:42, body:"alert-fp:rw3\nfix-verdict: report-only"}]' > "$H/gh/verdict-list-teststuffstash_homelab.json"
jq -n '{body:"alert-fp:rw3\nfix-verdict: report-only"}' > "$H/gh/verdict-issue.json"
printf 'fix-verdict: report-only\nREMEDIATION-WOULD: delete monitoring/pod/loki-0 — WAL replay wedged on a torn segment\n' > "$H/session-says.txt"
go_ts "$(alert rw3 '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
wantwould "report-only verdict + named imperative remediation → verdict recorded report-only" '.verdict == "report-only"'
wantwould "…and the would-line is STILL typed (never suppressed by the verdict)" '.remediation_would | length == 1 and .[0].verb == "delete" and .[0].target == "monitoring/pod/loki-0"'

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "FU-270 / #5328 — the agent-gateway admits every triage; anything but a dispatch waits"
go_gw() {
  env -u AGENT_TS_ACCESS_KEY_ID -u AGENT_TS_SECRET_ACCESS_KEY -u AGENT_TS_BUCKET -u AGENT_TS_ENDPOINT \
  PAYLOAD="$1" ORG="teststuffstash" HOME="$TMP/home" REPO_UNDER_TEST="$REPO" RESPONDER_SCRATCH="$SCRATCH" \
  PUSHGATEWAY="" PATH="$BIN:$PATH" \
    bash "$TMP/respond.sh" > "$H/out.txt" 2> "$H/err.txt"
  RC=$?; OUT="$(cat "$H/out.txt")"
}
wanterr() { grep -qF -- "$2" "$H/err.txt" && ok "$1" || bad "$1" "stderr lacks: $2"; }
gw_dispatch_reply() { cp "$GW_DEFAULT_REPLY" "$H/gw-reply.json"; }
# source=homelab routes PLATFORM (LEG 1's egress-homelab); source=oracle-fleet routes oracle.
GW_PLATFORM_ALERT='{"alertname":"AgentWorkerEgressDropped","source":"homelab"}'

scenario gw-platform-dispatch
gw_dispatch_reply
go_gw "$(alert gwp1 "$GW_PLATFORM_ALERT")"
wantcall "platform route → POST /sessions as the responder, task alert-<fp>" '"stack":"platform","role":"responder","task":"alert-gwp1"'
wantcall "…the session runs on the GATEWAY's model (rail prefix stripped)" "--model gw-sonnet-x"
wantcall "…on the dispatch env, the only LLM address and credential it has" "claude-env ANTHROPIC_BASE_URL=$GW_BASE ANTHROPIC_AUTH_TOKEN=gws_RESPONDERTOKEN"
wantcall "…and the session is released after the triage" "-X DELETE http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-resp-gw"
[ "$RC" -eq 0 ] && ok "…and the workflow succeeds" || bad "gw dispatch rc" "rc=$RC $(tail -3 "$H/err.txt")"

scenario gw-oracle-stack
gw_dispatch_reply
go_gw "$(alert gwo1 '{"alertname":"AgentWorkerEgressDropped","source":"oracle-fleet"}')"
wantcall "oracle route → POST /sessions as the responder, stack oracle (the /sessions set, #4749)" '"stack":"oracle","role":"responder","task":"alert-gwo1"'
wantcall "…the triage runs on the GATEWAY's dispatch env" "claude-env ANTHROPIC_BASE_URL=$GW_BASE ANTHROPIC_AUTH_TOKEN=gws_RESPONDERTOKEN"

scenario gw-circles-stack
gw_dispatch_reply
go_gw "$(alert gwc1 '{"alertname":"AgentWorkerEgressDropped","source":"circles"}')"
wantcall "circles route → POST /sessions as the responder, stack circles (the /sessions set, #4823)" '"stack":"circles","role":"responder","task":"alert-gwc1"'
wantcall "…the triage runs on the GATEWAY's dispatch env" "claude-env ANTHROPIC_BASE_URL=$GW_BASE ANTHROPIC_AUTH_TOKEN=gws_RESPONDERTOKEN"

scenario gw-sleep-stack
gw_dispatch_reply
go_gw "$(alert gws1 '{"alertname":"AgentWorkerEgressDropped","source":"sleep-tracking"}')"
wantcall "sleep route → POST /sessions as the responder, stack sleep (the /sessions set, #4823)" '"stack":"sleep","role":"responder","task":"alert-gws1"'
wantcall "…the triage runs on the GATEWAY's dispatch env" "claude-env ANTHROPIC_BASE_URL=$GW_BASE ANTHROPIC_AUTH_TOKEN=gws_RESPONDERTOKEN"

scenario gw-idp-stack
gw_dispatch_reply
go_gw "$(alert gwi1 '{"alertname":"AgentWorkerEgressDropped","source":"idp-system"}')"
wantcall "idp route → POST /sessions as the responder, stack idp (the /sessions set, #5248)" '"stack":"idp","role":"responder","task":"alert-gwi1"'
wantcall "…the triage runs on the GATEWAY's dispatch env" "claude-env ANTHROPIC_BASE_URL=$GW_BASE ANTHROPIC_AUTH_TOKEN=gws_RESPONDERTOKEN"

scenario gw-other-stack
printf '%s' '{"items":[{"metadata":{"name":"legacy"},"spec":{"repos":[{"name":"legacy-app"},{"name":"legacy-iac"}]}}]}' > "$H/claims.json"
go_gw "$(alert gwo2 '{"alertname":"AgentWorkerEgressDropped","source":"legacy-app"}')"
wantcall "a stack outside the /sessions set is admitted as stack platform" '"stack":"platform","role":"responder","task":"alert-gwo2"'
want     "…while its route and target repo stay as computed" "stack=legacy repo=teststuffstash/legacy-iac"
wantcall "…and it is triaged on the dispatch env" "claude-env ANTHROPIC_BASE_URL=$GW_BASE"

scenario gw-fallback-503
printf '503' > "$H/gw-http"; printf '{"error":"tokenreview-transient"}' > "$H/gw-reply.json"
go_gw "$(alert gwf1 "$GW_PLATFORM_ALERT")"
wantnocall "gateway 503 (fail-closed) → no triage on any other path" "claude -p"
want "…one line names the reason" "got no session: the gateway deferred [gateway-http 503"
wantcall "…marked deferred-" '"fp-gwf1":"deferred-'
[ "$RC" -ne 0 ] && ok "…and the workflow exits non-zero → Argo's retry" || bad "gw 503 rc" "rc=$RC"

scenario gw-no-token-fallback
mv "$TMP/gw-caller-token" "$TMP/gw-caller-token.off"
go_gw "$(alert gwn1 "$GW_PLATFORM_ALERT")"
mv "$TMP/gw-caller-token.off" "$TMP/gw-caller-token"
wantnocall "no caller token (refused before any request) → no /sessions request" "-X POST http://agent-gateway"
wantnocall "…and no triage" "claude -p"
want "…it waits, and says why" "got no session: the gateway deferred [refused-before-request: no gateway caller identity]"
[ "$RC" -ne 0 ] && ok "…non-zero" || bad "gw no-token rc" "rc=$RC"

scenario gw-defer
printf '%s' '{"decision":"defer","reason":"subscription-sessions-full","retry_after_s":120}' > "$H/gw-reply.json"
go_gw "$(alert gwd1 "$GW_PLATFORM_ALERT")"
wantnocall "gateway defer → no session" "claude -p"
want "…one line names the reason" "triage WAITS — AgentWorkerEgressDropped (gwd1) got no session: the gateway deferred [subscription-sessions-full]"
wantcall "…the fp is marked deferred- (it never read as triaged)" '"fp-gwd1":"deferred-'
grep -E 'patch cm responder-seen .*"subj-[0-9a-f]{16}":"deferred-' "$H/calls.log" >/dev/null \
  && ok "…and so is its subject (the retry is not a subjdup)" || bad "gw defer subject" "no subj- deferred- re-mark"
[ "$RC" -ne 0 ] && ok "…and the workflow exits non-zero → Argo's retry (FU-113b)" || bad "gw defer rc" "rc=$RC"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "#5328 — a slot is taken, then kept or given back; a wait costs no budget and no alert"
seed() { # <records> [age in seconds of one extra TAKEN slot]
  jq -n --arg d "$TD" --argjson n "$1" --arg age "${2:-}" --argjson now "$(date -u +%s)" '{data:
    (([range($n)] | map({key: "spawn-\($d)-x\(.)", value: "\($d)|KubePodNotReady/x"}) | from_entries)
     + (if $age == "" then {} else {("spawn-\($d)-left-r0"): "taken|\($now - ($age | tonumber))|left|subj-left|r0"} end))}' > "$H/ledger.json"
}
led()      { jq -r "$1" "$H/ledger.json"; }
slots()    { led "[.data | keys[] | select(startswith(\"spawn-$TD-\"))] | length"; }
sessions() { cat "$H/sessions.log" 2>/dev/null | wc -l | tr -d ' '; }
is()       { [ "$2" = "$3" ] && ok "$1" || bad "$1" "want '$3', got '$2'"; }
nz()       { [ "$2" -ne 0 ] && ok "$1" || bad "$1" "rc=0"; }
age_taken() { # every taken slot becomes 301 s old (a write, so the version moves)
  jq '.data |= with_entries(if (.value | startswith("taken|")) then .value |= (split("|") | .[1] = ((.[1] | tonumber) - 301 | tostring) | join("|")) else . end)
      | .metadata.resourceVersion |= (tonumber + 1 | tostring)' "$H/ledger.json" > "$H/ledger.aged" && mv "$H/ledger.aged" "$H/ledger.json"
}
one() { alert "$1" "{\"alertname\":\"$2\",\"namespace\":\"garage\",\"pod\":\"$3-0\"}"; }
SUBJ_OF() { printf 'subj-%s' "$(printf '%s' "$1|workload:garage/$2-0" | sha256sum | cut -c1-16)"; }

for variant in defer 503; do
  scenario "two-runs-$variant"; seed 11
  if [ "$variant" = defer ]; then printf '%s' '{"decision":"defer","reason":"subscription-sessions-full","retry_after_s":120}' > "$H/gw-reply.json"
  else printf '503' > "$H/gw-http"; printf '{"error":"x"}' > "$H/gw-reply.json"; fi
  go "$(one t1 AlertOne one)"
  nz      "[$variant] run 1, not admitted, exits non-zero" "$RC"
  is      "[$variant] …with no claude run" "$(sessions)" 0
  is      "[$variant] …and 11 slots after it (the twelfth was given back)" "$(slots)" 11
  rm -f "$H/gw-reply.json" "$H/gw-http"
  go "$(one t2 AlertTwo two)"
  is      "[$variant] run 2, admitted, runs one session" "$(sessions)" 1
  is      "[$variant] …and the ledger holds 12" "$(slots)" 12
done

fifteen() { # → 15 runs at once over $H's ledger; rcs in $H/rc.N
  local i
  for i in $(seq 15); do
    ( mkdir -p "$H/s$i"
      PAYLOAD="$(one "p$i" "Alert$i" "obj$i")" ORG=teststuffstash HOME="$TMP/home" REPO_UNDER_TEST="$REPO" \
      RESPONDER_SCRATCH="$H/s$i" PUSHGATEWAY="" PATH="$BIN:$PATH" AGENT_TS_ACCESS_KEY_ID="" \
        bash "$TMP/respond.sh" > "$H/out.$i" 2> "$H/err.$i"
      echo $? > "$H/rc.$i" ) &
  done
  wait
}
# Each run does `rm -rf <clonedir> && git clone` (a symlink here). Parallel runs would race on it, so
# the link is made once and both verbs are inert for them.
mkdir -p "$TMP/bin-par"; printf '#!/bin/bash\nexit 0\n' > "$TMP/bin-par/git"; cp "$TMP/bin-par/git" "$TMP/bin-par/rm"; chmod +x "$TMP/bin-par"/*
parallel_case() { rm -rf "$TMP/homelab"; ln -s "$REPO" "$TMP/homelab"; PATH_WAS="$BIN"; BIN="$TMP/bin-par:$BIN"; fifteen; BIN="$PATH_WAS"; }

scenario fifteen-admit; seed 11; echo 3 > "$H/gw-delay"
parallel_case
is "15 runs, one free slot, a slow admitting gateway: exactly one claude run" "$(sessions)" 1
is "…12 records" "$(led "[.data | to_entries[] | select((.key | startswith(\"spawn-$TD-\")) and (.value | startswith(\"taken|\") | not))] | length")" 12
is "…and 12 slots in all" "$(slots)" 12
n="$(grep -lE 'triage WAITS|budget exhausted' "$H"/out.* | wc -l | tr -d ' ')"
is "…the 14 others waited or stopped at the budget" "$n" 14

scenario fifteen-defer; seed 11; echo 3 > "$H/gw-delay"
printf '%s' '{"decision":"defer","reason":"subscription-sessions-full","retry_after_s":120}' > "$H/gw-reply.json"
parallel_case
is "15 runs, every request deferred: no claude run" "$(sessions)" 0
is "…and 11 slots, all records" "$(slots)" 11

# The second run arrives WHILE the first holds its slot: the gateway hook runs it in flight.
scenario one-alert-two-runs
cat > "$H/gw-hook" <<'HOOK'
rm "$H/gw-hook"
RESPONDER_SCRATCH="$H" bash "$H/../../respond.sh" > "$H/out2.txt" 2>&1; echo $? > "$H/rc2"
HOOK
go "$(one d1 AlertDup dup)"
nz   "the second run of one alert waits while the first holds its slot" "$(cat "$H/rc2")"
grep -q 'another run holds a slot' "$H/out2.txt" && ok "…and says so" || bad "held slot reason" "$(cat "$H/out2.txt")"
is   "…one claude run" "$(sessions)" 1
is   "…one record" "$(slots)" 1
is   "…the alert reads as triaged" "$(led '.data["fp-d1"] | split("|")[0]')" "$TD"
is   "…and so does its subject" "$(led ".data[\"$(SUBJ_OF AlertDup dup)\"]")" "triaged-$TD"
go "$(one d1 AlertDup dup)"
is   "a retry of the second run starts no session" "$(sessions)" 1
is   "…and the alert still reads as triaged" "$(led '.data["fp-d1"] | split("|")[0]')" "$TD"

scenario killed-while-asking
echo 'kill -9 0' > "$H/gw-hook"
{ PAYLOAD="$(one k1 AlertKill kill)" ORG=teststuffstash HOME="$TMP/home" REPO_UNDER_TEST="$REPO" RESPONDER_SCRATCH="$SCRATCH" \
  PUSHGATEWAY="" PATH="$BIN:$PATH" setsid -w bash "$TMP/respond.sh" > "$H/out.txt" 2>&1; } 2>/dev/null || true
is "a run killed while it asks leaves its taken slot and nothing else" "$(led '[.data[] | split("|")[0]] | join(",")')" taken
rm "$H/gw-hook"; age_taken
go "$(one k1 AlertKill kill)"
is "…and more than five minutes later the next run triages the alert" "$(sessions)" 1
is "…which now reads as triaged" "$(led '.data["fp-k1"] | split("|")[0]')" "$TD"

scenario slot-expires-in-own-run
declare -f age_taken > "$H/gw-hook"; echo age_taken >> "$H/gw-hook"
go "$(one e1 AlertExpire expire)"
is "a slot older than five minutes at admission: no claude run" "$(sessions)" 0
wantcall "…the gateway session is released" "-X DELETE http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-resp-gw"
nz "…and the exit is non-zero" "$RC"
want "…naming the expiry" "the slot expired"
is "…leaving no slot" "$(slots)" 0

# The API commits the record but kubectl exits non-zero: the run's own record is success.
for variant in write-only write-and-read; do
  scenario "keep-answer-lost-$variant"; seed 11; : > "$H/keep-answer-lost"
  [ "$variant" = write-only ] || : > "$H/read-after-lost"
  go "$(one l1 AlertLost lost)"
  is "[$variant] a record write applied but reported failed: one claude run" "$(sessions)" 1
  is "[$variant] …exit 0" "$RC" 0
  is "[$variant] …and one record for it, 12 slots in all" "$(led "[.data | to_entries[] | select((.key | startswith(\"spawn-$TD-l1-\")) and (.value | startswith(\"$TD|\")))] | length") $(slots)" "1 12"
done

# The same on the last attempt: SECONDS starts past RACE_LIMIT, so there is no second pass.
scenario keep-answer-lost-last-attempt; : > "$H/keep-answer-lost"
jq -n --arg d "$TD" --argjson now "$(date -u +%s)" '{data: {("spawn-\($d)-l2-r1"): "taken|\($now)|l2|subj-l2|r1"}}' > "$H/ledger.json"
SECONDS=31 PATH="$BIN:$PATH" bash "$REPO/agents/responder-budget.sh" keep "$TD" l2 subj-l2 r1 X/y > "$H/out.txt" 2>&1
is "a lost answer with the 30 s spent: keep still succeeds" "$?" 0

scenario left-behind-old; seed 11 301
go "$(one o1 AlertOld old)"
is "11 records + a slot taken more than five minutes ago: the run is admitted" "$(sessions)" 1

pgw() { PAYLOAD="$1" ORG=teststuffstash HOME="$TMP/home" REPO_UNDER_TEST="$REPO" RESPONDER_SCRATCH="$SCRATCH" \
  PUSHGATEWAY=http://pgw.test:9091 PATH="$BIN:$PATH" bash "$TMP/respond.sh" > "$H/out.txt" 2> "$H/err.txt"; RC=$?; OUT="$(cat "$H/out.txt")"; }
scenario left-behind-fresh; seed 11 0
pgw "$(one f1x AlertFresh fresh)"
is "11 records + a slot taken a moment ago: no session" "$(sessions)" 0
nz "…it waits, exit non-zero" "$RC"
wantnocall "…the gateway is not asked" "-X POST http://agent-gateway"
is "…writes no budget- marker" "$(led '[.data[] | select(startswith("budget-"))] | length')" 0
is "…and pushes responder_triage_blocked 0" "$(grep '^responder_triage_blocked ' "$H/metrics.log" | sort -u)" "responder_triage_blocked 0"

scenario used-up; seed 12
pgw "$(one u1 AlertUsed used)"
is "12 records: the run ends with exit 0" "$RC" 0
is "…with a budget- marker" "$(led '.data["fp-u1"]')" "budget-$TD"
is "…and responder_triage_blocked 1" "$(grep '^responder_triage_blocked ' "$H/metrics.log" | sort -u)" "responder_triage_blocked 1"

scenario ledger-unreadable; printf 'not json' > "$H/ledger.json"
pgw "$(one z1 AlertZ z)"
nz "an unreadable ledger waits" "$RC"
is "…with no session" "$(sessions)" 0
is "…and responder_triage_blocked 1" "$(grep '^responder_triage_blocked ' "$H/metrics.log" | sort -u)" "responder_triage_blocked 1"

scenario mixed-payload
printf '{"data":{"fp-m4":"%s|X/y"}}' "$TD" > "$H/ledger.json"
MIXED='{"alerts":[{"status":"firing","fingerprint":"m1","labels":{"alertname":"AlertA","namespace":"garage","pod":"a-0"}},{"status":"firing","fingerprint":"m2","labels":{"alertname":"AlertB","namespace":"garage","pod":"b-0"}},{"status":"firing","fingerprint":"m3","labels":{"alertname":"AlertC","namespace":"garage","pod":"c-0"}},{"status":"firing","fingerprint":"m4","labels":{"alertname":"AlertD","namespace":"garage","pod":"d-0"}}]}'
cat > "$H/gw-hook" <<'HOOK'
echo x >> "$H/posts"
[ "$(grep -c . "$H/posts")" != 2 ] || printf '%s' '{"decision":"defer","reason":"full","retry_after_s":1}' > "$H/gw-reply.json"
HOOK
go "$MIXED"
nz "mixed payload: the second alert is not admitted, the run exits non-zero" "$RC"
is "…the first reads as triaged" "$(led '.data["fp-m1"] | split("|")[0]')" "$TD"
is "…the second and third deferred-" "$(led '.data["fp-m2"] + " " + .data["fp-m3"]')" "deferred-$TD deferred-$TD"
is "…and the second's subject" "$(led ".data[\"$(SUBJ_OF AlertB b)\"]")" "deferred-$TD"
is "…while a mark behind that reads as triaged today stays" "$(led '.data["fp-m4"]')" "$TD|X/y"
rm "$H/gw-hook" "$H/gw-reply.json"; : > "$H/sessions.log"
go "$MIXED"
is "run 2 starts exactly the two missing sessions" "$(sessions)" 2
is "…exit 0" "$RC" 0

scenario grace-keeps-triaged
printf '{"data":{"fp-gk":"%s|X/y"}}' "$TD" > "$H/ledger.json"
_window "KubePodNotReady"; _am gk '[]'
grace "$(alert gk "$KPNR")"
is "the window grace's deferred- never replaces a triaged mark" "$(led '.data["fp-gk"]')" "$TD|X/y"

# ────────────────────────────────────────────────────────────────────────────────────────────────
section "homelab#5558 — one triage per harness: the admitted harness, its answer, its log, its outcome"
printf 'fake-caller-token-projected' > "$TMP/gw-caller-token"
rm -rf "$TMP/homelab"
for h in claude codex opencode goose; do
  scenario "harness-$h"; printf '[]' > "$H/gh/search.json"
  hstub_reply "$h" "s-resp-$h" > "$H/gw-reply.json"
  echo "REMEDIATION-WOULD: delete ns/pod/$h — because" > "$H/session-says.txt"
  go_ts "$(alert "h$h" '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
  wantcall "$h: the triage runs on the admitted harness, with the brief" "$h "
  wantbrief "$h: …the composed brief reaches it" "You are the RESPONDER"
  grep -qF "REMEDIATION-WOULD: delete ns/pod/$h" "$SCRATCH/triage.log" \
    && ok "$h: triage.log holds the answer from the normalized result" || bad "$h: triage.log" "$(head -5 "$SCRATCH/triage.log" | tr '\n' ' ')"
  wantcall "$h: outcome clean is reported" "/sessions/s-resp-$h/outcome -d {\"class\":\"clean\",\"subclass\":\"triage\"}"
  [ "$h" = claude ] || wantcall "$h: its run log is uploaded" "cp $SCRATCH/$h-run.jsonl"
done
scenario harness-dies; printf '[]' > "$H/gh/search.json"; echo 1 > "$H/session-rc"
hstub_reply codex s-resp-die > "$H/gw-reply.json"
go "$(alert hdie '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
wantcall "a session that dies → outcome harness-death" '/sessions/s-resp-die/outcome -d {"class":"harness-death","subclass":"rc=1"}'
want     "…and the run says the triage failed" "WARN: triage session failed"
scenario harness-maxturns; printf '[]' > "$H/gh/search.json"
hstub_reply claude s-resp-turns > "$H/gw-reply.json"
HSTUB_SUBTYPE=error_max_turns go "$(alert hturns '{"alertname":"PVCNearFull","namespace":"monitoring","persistentvolumeclaim":"x"}')"
grep -qx 'session error: error_max_turns' "$SCRATCH/triage.log" \
  && ok "a claude session ended by its turn bound says so in triage.log" || bad "error subtype" "$(head -5 "$SCRATCH/triage.log" | tr '\n' ' ')"

printf '\n\033[1mRESULT: %d passed, %d failed\033[0m\n' "$PASS" "$FAIL"
if [ "$FAIL" -ne 0 ]; then printf 'failed:\n'; printf '  - %s\n' "${FAILED[@]}"; exit 1; fi
