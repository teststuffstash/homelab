#!/usr/bin/env bash
# The CODEX ENTRY CANARY's launcher (GW-CATALOG-CODEX-CANARY §The launcher (codex),
# gateway/specs/endpoints/catalog-codex.md; homelab#5050). Reads GET /catalog/codex and rides the listed
# ids that are DUE (visibility `list`, state `candidate`, `retry_at` null or past) one after another, each
# as an entry canary (`canary: {model: "codex/<id>", provider: "codex"}`, role `prober`, harness `codex`)
# through agents/agent-session.sh under the gateway (/sessions): ids never tried first, newest first, then
# the one tried longest ago; at most `max_per_refresh - admitted_this_refresh` of them. It runs from the
# jail (a verb, as before) and inside the weekly CronWorkflow (argocd/resources/agent-gateway/
# codex-canary-cron.yaml), where the pod's own projected gateway token is the caller.
#
#   bash gateway/scripts/canary-codex.sh [--dry-run] [--prompt "<text>"] [--capture] < /dev/null
#
# --dry-run prints the walk (`== canary n/N: <id>`) and rides nothing.
#
# EXIT CODE (the page's rule): 0 = nothing was due, the gateway deferred (its own answer, printed; the
# run ends), or every ride got under way, whatever its verdict (the view keeps the answer). Not 0 = the
# view cannot be read, it shows `declared: false`, an admission was refused or got no answer (agent-session.sh
# prints that with the word `defer` too, but with `FAIL CLOSED`), or a ride's pod never started.
#
# --capture (GW-CODEX-CAPTURE, the spike §Recorded live protocol experiment): the task is named
# `capture-codex-<ts>` — the prefix the deployed recorder is scoped to — and after the ride the
# session's sanitized four-boundary bundle is pulled (GET /sessions/{id}/capture, the caller's token)
# into CODEX_CAPTURE_DIR (default ~/.claude/codex-capture — restricted storage, never the repo) and
# summarised here: boundaries, header names, event types in order, the terminal's usage. The bundle
# carries no credential by construction; review it before any excerpt reaches the spike or a fixture.
#
# The gateway is the gate and the judge: it admits the ride only on fresh account headroom (its own
# usage poll — GW-CODEX-HEADROOM §Poll; `quota-unknown` / `quota-stale` / `quota-limited` defer), on
# a `ready` credential (GW-CODEX-OAUTH) and under the rail's session cap; the pod's agent-codex renders
# the provider block from the pulled env (agent-runtime) and `codex exec --json` rides
# POST /openai/v1/responses (GW-RAIL-CODEX). Nothing here decides anything.
#
# What it prints is the evidence bundle's SUMMARY — never a token, never a body: the rail's headroom
# gauges and poll counter before and after, the launcher's dispatch banner (the gateway's answer), the
# session rows for the task (GW-SESSIONS-TOKEN: a list carries no token), and the request / token
# counters' deltas on rail="codex". The full transcript is the ride pod's /tmp/run.log (the pod name is
# in the banner) and the gateway's log lines `responses rail=codex session=…`.
#
#   AGENT_GATEWAY_URL        the control plane (default: a port-forward this script opens to svc/agent-gateway;
#                            the CronWorkflow sets it and opens none)
#   AGENT_GATEWAY_CALLER_SA  the dispatcher SA the jail impersonates (default platform-agents/agentstack-loop —
#                            the deployed caller whose roles include `prober`); NOT defaulted where the pod's
#                            projected token file exists (AGENT_GATEWAY_CALLER_TOKEN_FILE, default
#                            /var/run/secrets/agent-gateway/token): that token is the caller
#   CANARY_PROJECT           the project namespace the prober pod runs in (default homelab)
#   KUBECONFIG               the cluster (default tofu/kubeconfig)
set -euo pipefail
cd "$(dirname "$0")/../.."
# the jail names its kubeconfig; a cluster pod has none and kubectl falls back to its ServiceAccount
[ -n "${KUBECONFIG:-}" ] || ! [ -f "$PWD/tofu/kubeconfig" ] || export KUBECONFIG="$PWD/tofu/kubeconfig"
DRY=0; CAPTURE=0
PROMPT="Reply with ONLY the first markdown heading text of README.md (no other words)."
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; shift;;
    --capture) CAPTURE=1; shift;;
    --prompt) PROMPT="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done
case "$PROMPT" in *\"*|*\\*|*\$*|*\`*|*$'\n'*) echo "the prompt must carry no double quote, backslash, dollar, backtick or newline (it rides inside the pod's run command, which the pod's shell expands)" >&2; exit 2;; esac
TOKEN_FILE="${AGENT_GATEWAY_CALLER_TOKEN_FILE:-/var/run/secrets/agent-gateway/token}"
pf=""; OWN_PF=""; port=""
cleanup() { [ -n "$pf" ] && kill "$pf" 2>/dev/null || true; }
trap cleanup EXIT
# The port-forward (jail only) is re-opened whenever it is found dead: the first ride (2026-10-22) pulled a new
# agent-base image for ~4 min and the forward had died by the time the launcher's EXIT trap tried to
# release the session — the slot was held until a hand DELETE. Same port every time (`:$port`), so
# AGENT_GATEWAY_URL stays valid for the launcher's own calls too.
open_pf() {
  [ -n "$OWN_PF" ] || return 0
  curl -fsS -o /dev/null --max-time 3 "$AGENT_GATEWAY_URL/healthz" 2>/dev/null && return 0
  [ -n "$pf" ] && kill "$pf" 2>/dev/null || true
  local log; log=$(mktemp)
  kubectl -n agent-egress port-forward svc/agent-gateway "${port:-0}:8080" >"$log" 2>&1 & pf=$!
  for _ in $(seq 1 30); do
    port=$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+) -> 8080$/\1/p' "$log" | head -n 1)
    [ -n "$port" ] && curl -fsS -o /dev/null "http://127.0.0.1:$port/healthz" 2>/dev/null && break
    sleep 1
  done
  [ -n "$port" ] || { echo "port-forward to svc/agent-gateway did not come up:"; cat "$log"; exit 1; }
  export AGENT_GATEWAY_URL="http://127.0.0.1:$port"
}
if [ -z "${AGENT_GATEWAY_URL:-}" ]; then OWN_PF=1; AGENT_GATEWAY_URL="http://127.0.0.1:0"; open_pf; fi
export AGENT_GATEWAY=sessions AGENT_GATEWAY_ROLE=prober
# In a pod the projected token IS the caller; the jail names the SA it impersonates.
if [ ! -r "$TOKEN_FILE" ]; then export AGENT_GATEWAY_CALLER_SA="${AGENT_GATEWAY_CALLER_SA:-platform-agents/agentstack-loop}"; fi
PROJECT="${CANARY_PROJECT:-homelab}"

# The caller's token for the session rows / capture: the pod's own, else one minted for the SA (short-lived, never printed).
caller_token() {
  if [ -r "$TOKEN_FILE" ] && [ -z "${AGENT_GATEWAY_CALLER_SA:-}" ]; then cat "$TOKEN_FILE"; return 0; fi
  kubectl -n "${AGENT_GATEWAY_CALLER_SA%%/*}" create token "${AGENT_GATEWAY_CALLER_SA#*/}" --audience agent-gateway --duration 10m 2>/dev/null || true
}
codex_series() {  # the rail's state as the gateway renders it — gauges, the poll counter, the request/token counters
  curl -fsS "$AGENT_GATEWAY_URL/metrics" | grep -E '^gateway_(subscription_utilization|subscription_reset_seconds|codex_usage_poll_total|requests_total|tokens_total|upstream_auth_rejected_total)\{[^}]*rail="codex"|^gateway_codex_usage_poll_total' || true
}

# ── the view, and the walk ──────────────────────────────────────────────────────────────────
view="$(curl -fsS --max-time 30 "$AGENT_GATEWAY_URL/catalog/codex")" || { echo "== the view GET /catalog/codex cannot be read — no walk"; exit 1; }
printf '%s' "$view" | jq -e '(.models | type) == "array" and (.canary | type) == "object"' >/dev/null 2>&1 || { echo "== the view is not a codex catalog — no walk"; exit 1; }
echo "== catalog: $(jq -r '"\(.models | length) models; canary \(.canary | tojson)"' <<<"$view")"
if [ "$(jq -r '.canary.declared' <<<"$view")" != "true" ]; then
  echo "== the gateway has no codex canary declaration (declared: false) — nothing can be ridden; this is an error, not an empty week"
  exit 1
fi
# Due = visibility list, state candidate, retry_at null or past. Never tried (last_tried_at null) first, newest first
# (the highest version number in the id, compared as numbers; no number = last; ties keep the view's order), then the
# ones tried before, the one tried longest ago first. At most max_per_refresh - admitted_this_refresh.
walk="$(jq -r '
  def epoch: sub("\\.[0-9]+"; "") | sub("\\+00:00$"; "Z") | fromdateiso8601;
  def ver: [ match("[0-9]+(\\.[0-9]+)*"; "g").string | split(".") | map(tonumber) | (. + [0,0,0,0])[:4] ] | max;
  (.canary.max_per_refresh - .canary.admitted_this_refresh | if . < 0 then 0 else . end) as $slots
  | [ .models[] | select(.visibility == "list" and .state == "candidate" and (.retry_at == null or (.retry_at | epoch) <= now)) ] as $due
  | ( [ $due[] | select(.last_tried_at == null) ]
      | sort_by(.id | ver | if . == null then [1, []] else [0, map(-.)] end) )
    + ( [ $due[] | select(.last_tried_at != null) ] | sort_by(.last_tried_at | epoch) )
  | .[:$slots] | .[].id' <<<"$view")" || { echo "== the view could not be walked"; exit 1; }
total=0; [ -z "$walk" ] || total="$(printf '%s\n' "$walk" | wc -l | tr -d ' ')"
[ "$total" -gt 0 ] || { echo "== nothing due — nothing to ride"; exit 0; }

# ── one ride ────────────────────────────────────────────────────────────────────────────────
# Returns 0 = under way (the pod was created — the verdict is the view's), 10 = the gateway's own defer (the run
# ends, green), 1 = refused / no answer / the pod never started (the run ends, red).
ride() {  # <id> <task>
  local id="$1" task="$2" out rc=0 verdict=0
  out="$(mktemp)"
  # The ride names NO model on the command line (the gateway owns it under /sessions): the canary body pins
  # codex/<id>; the pod's agent-codex renders the provider block from the pulled env and `codex exec --json`
  # runs — the pod is the sandbox.
  AGENT_GATEWAY_CANARY="codex/${id}@codex" bash agents/agent-session.sh "$PROJECT" --harness codex --task "$task" --round 1 \
    --run "agent-codex --dangerously-bypass-approvals-and-sandbox \"$PROMPT\"" </dev/null >"$out" 2>&1 || rc=$?
  tail -n 40 "$out" | sed 's/^/   /'
  echo "   launcher exit: ${rc}"
  if grep -q 'FAIL CLOSED' "$out"; then
    echo "   the admission was refused or got no answer (FAIL CLOSED) — not the gateway's own defer"; verdict=1
  elif grep -q 'PREFLIGHT REFUSED\|admission refused' "$out"; then
    echo "   the launcher refused before any request"; verdict=1
  elif grep -q 'gateway(sessions): defer — \[' "$out"; then
    echo "   the gateway's own defer (above) — the week's remaining ids wait for the next run"; verdict=10
  elif grep -q '^→ waiting for ' "$out"; then
    verdict=0
  elif [ "$rc" -ne 0 ]; then
    echo "   the ride's pod never started"; verdict=1
  fi
  rm -f "$out"
  return "$verdict"
}

# What a jail run adds around a ride: the session rows for the task, the --capture bundles.
after_ride() {  # <task>
  local task="$1" tok rows sid dir out code
  open_pf
  tok="$(caller_token)"
  echo "   the session rows for task=${task} (no token in a list — GW-SESSIONS-TOKEN)"
  rows="$(curl -fsS "$AGENT_GATEWAY_URL/sessions?task=${task}" ${tok:+-H "Authorization: Bearer $tok"} 2>/dev/null || true)"
  if [ -n "$rows" ]; then
    printf '%s\n' "$rows" | jq -c '(.sessions // .)[]? // . | {id, rail, harness, model, state, requests, tokens_in, tokens_out, requests_incomplete, outcome, released_at}' 2>/dev/null | sed 's/^/   /'
    # Any session of this task still `active` is released here: the launcher's own release rides its EXIT trap through
    # AGENT_GATEWAY_URL, which a dead forward silently fails (the 2026-10-22 ride).
    for sid in $(printf '%s\n' "$rows" | jq -r '(.sessions // .)[]? | select(.state=="active") | .id' 2>/dev/null); do
      printf '   releasing still-active session %s → ' "$sid"
      curl -s -o /dev/null -w '%{http_code}\n' -X DELETE "$AGENT_GATEWAY_URL/sessions/$sid" ${tok:+-H "Authorization: Bearer $tok"}
    done
    if [ "$CAPTURE" = 1 ]; then
      dir="${CODEX_CAPTURE_DIR:-$HOME/.claude/codex-capture}"; mkdir -p "$dir"; chmod 700 "$dir"
      echo "   the capture bundles (GET /sessions/{id}/capture → ${dir}/, restricted; summary only here)"
      for sid in $(printf '%s\n' "$rows" | jq -r '(.sessions // .)[]? | .id' 2>/dev/null); do
        out="$dir/${task}-${sid}.json"
        code="$(curl -s -o "$out" -w '%{http_code}' "$AGENT_GATEWAY_URL/sessions/$sid/capture" ${tok:+-H "Authorization: Bearer $tok"})"
        if [ "$code" != 200 ]; then echo "   session $sid: HTTP $code — $(head -c 200 "$out")"; rm -f "$out"; continue; fi
        chmod 600 "$out"; echo "   session $sid → $out"
        python3 -I - "$out" <<'PY'
import json, sys
b = json.load(open(sys.argv[1]))
recs = b["records"]
print(f"   format={b['format']} complete={b['complete']} records={len(recs)} boundaries={b['boundaries']}")
for r in recs:
    kind = r["boundary"]
    if kind == "upstream-event":
        continue
    hdrs = sorted(r.get("headers", {}))
    if kind == "client-request":
        print(f"   [{r['t_ms']:>6} ms] {kind}: {r['method']} {r['path']} body={r['body_bytes']}B headers={hdrs}")
    elif kind == "upstream-request":
        print(f"   [{r['t_ms']:>6} ms] {kind}: {r['method']} {r['host']}{r['path']} body={r['body_bytes']}B added={r['headers_added']} dropped={r['headers_dropped']}")
    elif kind == "upstream-response":
        kept = {k: v for k, v in r.get("headers", {}).items() if not isinstance(v, dict)}
        print(f"   [{r['t_ms']:>6} ms] {kind}: {r['status']} refusal={r.get('refusal')} first_byte={r['first_byte_ms']}ms headers={hdrs}")
        print(f"            kept values: {kept}")
    elif kind == "client-response":
        print(f"   [{r['t_ms']:>6} ms] {kind}: {r['status']} outcome={r['outcome']} events={r['events']} relayed={r['relayed_bytes']}B usage={r['usage']} cancelled={r['cancelled']} headers={hdrs}")
    else:
        print(f"   [{r['t_ms']:>6} ms] {kind}: {r}")
types = [e.get("event", {}).get("type", "<invalid>" if e.get("invalid") else "[DONE]" if e.get("done") else "?") for e in recs if e["boundary"] == "upstream-event"]
from collections import Counter
print(f"   events ({len(types)}): first {types[:4]} … last {types[-3:]}; by type: {dict(Counter(types))}")
PY
      done
    fi
  else
    echo "   (no rows — read the gateway log: kubectl -n agent-egress logs deploy/agent-gateway | grep ${task})"
  fi
}

if [ "$DRY" != 1 ]; then
  echo "== codex rail before the walk ($(date -u +%FT%TZ))"
  before="$(codex_series)"; printf '%s\n' "$before" | sed 's/^/   /'
fi
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
prefix="$([ "$CAPTURE" = 1 ] && echo capture-codex || echo canary-codex)"
exit_code=0; n=0
while IFS= read -r id; do
  n=$((n + 1))
  echo "== canary ${n}/${total}: ${id}"
  [ "$DRY" != 1 ] || continue
  task="${prefix}-${stamp}-$(printf '%s' "$id" | tr 'A-Z/:._@' 'a-z-----')"
  echo "   project=${PROJECT} role=prober harness=codex task=${task} caller=${AGENT_GATEWAY_CALLER_SA:-the pod token}"
  echo "   prompt: ${PROMPT}"
  v=0; ride "$id" "$task" || v=$?
  # the session rows / capture need the jail's port-forward or --capture; a cron pod prints the launcher's tail only
  if [ "$CAPTURE" = 1 ] || [ -n "$OWN_PF" ]; then after_ride "$task"; fi
  case "$v" in
    0) ;;
    10) echo "== the gateway deferred — the run ends (unverified ids wait for the next run)"; break;;
    *) exit_code=1; echo "== the ride could not be asked or could not be ridden — the run ends"; break;;
  esac
done <<<"$walk"
if [ "$DRY" = 1 ]; then echo "== dry run — nothing dispatched"; exit "$exit_code"; fi
echo "== codex rail after the walk ($(date -u +%FT%TZ))"
after="$(codex_series)"; printf '%s\n' "$after" | sed 's/^/   /'
echo "== deltas (after − before) on rail=\"codex\" counters"
python3 -I - "$before" "$after" <<'PY'
import re, sys
def parse(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r'^(\S+?\{[^}]*\}|\S+) (\S+)$', line.strip())
        if m:
            out[m.group(1)] = float(m.group(2))
    return out
b, a = parse(sys.argv[1]), parse(sys.argv[2])
for k in sorted(set(a) | set(b)):
    if "_total" in k and a.get(k, 0) != b.get(k, 0):
        print(f"   {k}: {b.get(k, 0):g} → {a.get(k, 0):g}")
PY
echo "== evidence: each ride pod's /tmp/run.log (codex exec --json JSONL) and the gateway log lines 'responses rail=codex session=' hold the transcript; GET /catalog/codex shows each id's state and last_tried_at"
exit "$exit_code"
