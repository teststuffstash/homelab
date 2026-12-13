#!/usr/bin/env bash
# helm-release-evidence — record what a `helm_release` apply in the main root actually did to the
# cluster: a per-release snapshot before, a timeline while it settles, a snapshot after, and the
# maintenance-window health compare around it. REPORT-ONLY — it never reverts, retries or halts.
#
#   bash scripts/helm-release-evidence.sh run <plan-id> [--label <slug>]   # ATTENDED: apply + record
#   bash scripts/helm-release-evidence.sh snapshot                         # JSON on stdout
#   bash scripts/helm-release-evidence.sh watch <seconds> [<interval>]     # JSONL timeline on stdout
#   bash scripts/helm-release-evidence.sh diff <before.json> <after.json>  # human summary
#   bash scripts/helm-release-evidence.sh verdict <before> <after> <release>  # machine verdict JSON; exit 2 = bad
#   bash scripts/helm-release-evidence.sh upload <evidence-dir>             # → s3://helm-evidence on the backup Garage
#
# WHY DATA, NOT A GATE (operator, 2026-10-02): the box's helm releases are the cluster's network,
# storage and GitOps layers (Cilium, Longhorn, ArgoCD); a bad upgrade there has no clean rollback
# (Longhorn refuses downgrades, a provider-major state rewrite does not revert) and no prod canary
# for the cluster-wide half. A box or responder acting on such a failure would be wrong more often
# than right on today's data, so nothing acts on it yet: every apply is recorded so the failures
# that do happen become the evidence a later detector is tuned on. The first ATTENDED run (#2046,
# the helm provider 2.x → 3.x migration) is the one that writes this verb for the box, the same
# way the box-run Talos rollout began as attended bumps (docs/management-box.md §MB4).
#
# Reads only the Kubernetes API (the Talos-owned control-plane VIP) and `kubectl exec` into the
# cilium agents (kubelet, not the pod network) — none of it depends on Prometheus, which rides a
# Cilium BGP VIP. The maintenance-window snapshot/compare it brackets the apply with DOES read
# Prometheus; an unreadable probe there is reported as such, never as "fine".
#
# `run` applies through `mgmt/scripts/mgmt-tf.sh apply <plan-id>` with MGMT_YES=1 — plan it first
# and read it (`devbox run mgmt-tf -- plan`): passing the id to `run` is the confirmation, and the
# evidence is only as meaningful as the plan you approved.
# `run` declares its OWN maintenance window (refusing while any other is live), banks the window's
# health baseline, and closes it only on a clean check — a regression leaves it open for a human.
#
# Evidence lands in $HELM_EVIDENCE_DIR (default ~/.claude/helm-evidence)/<utc>-<label>/:
#   before.json after.json timeline.jsonl health-before.json health-compare.txt apply.log summary.txt
#   window-open.log window-close.log
# and is then copied OUT of the cluster to s3://helm-evidence/<utc>-<label>/ on the backup Garage LXC
# (`upload`; needs HELM_EVIDENCE_S3_KEY_ID/_SECRET — on the management box they are in its env file).
# The box's own unattended bracket (FU-301, mgmt/scripts/mgmt-helm.sh) writes the same files there.
# Exit (run): the apply's rc; 2 if it applied but the window could not close clean; 3 = refused
# before applying (another live window, unreadable registry, the window did not open).
# Env: HELM_RELEASES ("<release>:<namespace> …"), WATCH_SECS (900), WATCH_INTERVAL (20), KUBECONFIG.
set -euo pipefail

ROOT="${DEVBOX_PROJECT_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
export KUBECONFIG="${KUBECONFIG:-$ROOT/tofu/kubeconfig}"
# Same fallback as maintenance-window.sh / node-maintenance.sh: on the management box the client
# config lives in /var/lib/mgmt/, and devbox exports the checkout path regardless.
[ -f "$KUBECONFIG" ] || { [ -f /var/lib/mgmt/kubeconfig ] && export KUBECONFIG=/var/lib/mgmt/kubeconfig; }
# Only the verbs that READ the cluster need it — diff/verdict/upload work on files (and run in CI).
need_kube() { [ -f "$KUBECONFIG" ] || { echo "helm-release-evidence: no kubeconfig at $KUBECONFIG" >&2; exit 1; }; }
RELEASES="${HELM_RELEASES:-cilium:kube-system longhorn:longhorn-system argocd:argocd argocd-apps:argocd}"
# stderr goes to $EVIDENCE_ERRLOG (default: discarded), never into a captured JSON read — kubectl
# warnings on stderr would otherwise be parsed as the object.
K() { kubectl --request-timeout=20s "$@" 2>>"${EVIDENCE_ERRLOG:-/dev/null}"; }
now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# ── reads ────────────────────────────────────────────────────────────────────────────────────────
# Every read writes JSON to a FILE; a failed read writes {"error": "..."} in its place, never an
# empty value a later diff would read as "nothing there". Files, not shell variables, because a
# namespace's Secret list is far past the 128 KiB a single exec argument may carry (`jq --argjson`
# with it died E2BIG on the first live run) — every combine below is `--slurpfile`/stdin.
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fail() { jq -nc --arg e "$1" '{error:$e}'; }

get_ns() { # <ns> <kinds> <tag> → $T/ns-<ns>-<tag>.json, one read per namespace per snapshot, shared
  # by every release in it. Secrets are their own read: helm keeps its release history as Secrets,
  # megabytes per namespace, which the 20 s timeline has no use for.
  [ -s "$T/ns-$1-$3.json" ] && return 0
  K get "$2" -n "$1" -o json > "$T/ns-$1-$3.json" || { fail "read failed: get $2 -n $1" > "$T/ns-$1-$3.json"; return 1; }
}

helm_state() { # <rel> <ns>
  local m
  helm history "$1" -n "$2" --max 1 -o json > "$T/h.json" 2>>"${EVIDENCE_ERRLOG:-/dev/null}" \
    || { fail "read failed: helm history $1"; return; }
  m="$(helm get manifest "$1" -n "$2" 2>/dev/null | sha256sum | cut -c1-16)"
  jq -c --arg m "$m" '.[-1] | {revision, status, chart, app_version, updated, manifest_sha:$m}' "$T/h.json"
}

workloads() { # <rel> <ns> — the release's DaemonSets/Deployments/StatefulSets with their roll state
  get_ns "$2" ds,deploy,sts wl || { cat "$T/ns-$2-wl.json"; return; }
  jq -c --arg r "$1" '[.items[] | select(.metadata.annotations["meta.helm.sh/release-name"] == $r) | {
      kind, name: .metadata.name, generation: .metadata.generation,
      observed: .status.observedGeneration,
      desired:   (.status.desiredNumberScheduled // .spec.replicas // 0),
      ready:     (.status.numberReady // .status.readyReplicas // 0),
      updated:   (.status.updatedNumberScheduled // .status.updatedReplicas // 0),
      available: (.status.numberAvailable // .status.availableReplicas // 0),
      selector:  .spec.selector.matchLabels }]' "$T/ns-$2-wl.json"
}

pods() { # <ns> <workloads-file> — every pod behind the release's workloads
  local sel
  : > "$T/pods.jsonl"
  while IFS= read -r sel; do
    [ -n "$sel" ] || continue
    K get pods -n "$1" -l "$sel" -o json > "$T/p.json" || { fail "read failed: pods -l $sel"; return; }
    jq -c '[.items[] | {
        name: .metadata.name, uid: .metadata.uid, node: .spec.nodeName, phase: .status.phase,
        started: .status.startTime,
        ready: ([.status.containerStatuses[]?.ready] | all),
        restarts: ([.status.containerStatuses[]?.restartCount] | add // 0),
        images: ([.spec.containers[].image] | unique) }]' "$T/p.json" >> "$T/pods.jsonl"
  done < <(jq -r 'if type == "array" then .[] | .selector // {} | to_entries | map("\(.key)=\(.value)") | join(",") else empty end' "$2")
  jq -sc 'add // [] | unique_by(.uid)' "$T/pods.jsonl"
}

secrets() { # <rel> <ns> — chart-owned Secrets: did the upgrade rotate them? (a hash, never a value)
  local n sha
  get_ns "$2" secrets sec || { cat "$T/ns-$2-sec.json"; return; }
  jq -r --arg r "$1" '.items[] | select(.metadata.annotations["meta.helm.sh/release-name"] == $r) | .metadata.name' "$T/ns-$2-sec.json" |
    while IFS= read -r n; do
      sha="$(jq -cS --arg n "$n" '.items[] | select(.metadata.name == $n) | .data // {}' "$T/ns-$2-sec.json" | sha256sum | cut -c1-16)"
      jq -c --arg n "$n" --arg sha "$sha" '.items[] | select(.metadata.name == $n)
          | {name: $n, rv: .metadata.resourceVersion, data_sha: $sha}' "$T/ns-$2-sec.json"
    done | jq -sc '.'
}

# ── component-specific reads (what "broken" looks like for each layer) ───────────────────────────
cilium_bgp() { # per agent: its BGP sessions — the layer the router peers with
  local p
  : > "$T/bgp.jsonl"
  for p in $(K get pods -n kube-system -l k8s-app=cilium -o jsonpath='{range .items[*]}{.metadata.name}:{.spec.nodeName}{"\n"}{end}'); do
    if K exec -n kube-system "${p%%:*}" -c cilium-agent -- cilium-dbg bgp peers -o json > "$T/b.json"; then
      jq -c --arg node "${p##*:}" '[.[]? | {node:$node, peer:."peer-address", state:."session-state",
          uptime_s:((."uptime-nanoseconds" // 0) / 1e9 | floor)}]' "$T/b.json" >> "$T/bgp.jsonl"
    else
      jq -nc --arg node "${p##*:}" '[{node:$node, error:"exec failed"}]' >> "$T/bgp.jsonl"
    fi
  done
  jq -sc 'add // []' "$T/bgp.jsonl"
}

longhorn_state() {
  K get settings.longhorn.io -n longhorn-system -o json > "$T/ls.json" || { fail "read failed: longhorn settings"; return; }
  K get volumes.longhorn.io -n longhorn-system -o json > "$T/lv.json" || { fail "read failed: longhorn volumes"; return; }
  jq -nc --slurpfile s "$T/ls.json" --slurpfile v "$T/lv.json" '{
      settings: [$s[0].items[] | {name: .metadata.name, value, applied: .status.applied}],
      volumes:  [$v[0].items[] | {name: .metadata.name, state: .status.state,
                 robustness: .status.robustness, engine: .status.currentImage, node: .status.currentNodeID}]}'
}

argocd_apps() {
  K get applications.argoproj.io -n argocd -o json > "$T/a.json" || { fail "read failed: argocd applications"; return; }
  jq -c '[.items[] | {name: .metadata.name, health: (.status.health.status // "?"), sync: (.status.sync.status // "?")}]' "$T/a.json"
}

# ── verbs ────────────────────────────────────────────────────────────────────────────────────────
cmd_snapshot() {
  local rel ns
  rm -f "$T"/ns-*.json; : > "$T/rel.jsonl"
  for r in $RELEASES; do
    rel="${r%%:*}"; ns="${r##*:}"
    helm_state "$rel" "$ns" > "$T/rh.json"; workloads "$rel" "$ns" > "$T/rw.json"
    pods "$ns" "$T/rw.json" > "$T/rp.json"; secrets "$rel" "$ns" > "$T/rs.json"
    jq -nc --arg rel "$rel" --arg ns "$ns" --slurpfile h "$T/rh.json" --slurpfile w "$T/rw.json" \
      --slurpfile p "$T/rp.json" --slurpfile s "$T/rs.json" \
      '{($rel): {namespace:$ns, helm:$h[0], workloads:$w[0], pods:$p[0], secrets:$s[0]}}' >> "$T/rel.jsonl"
  done
  cilium_bgp > "$T/sb.json"; longhorn_state > "$T/sl.json"; argocd_apps > "$T/sa.json"
  jq -nc --arg at "$(now)" --slurpfile rel "$T/rel.jsonl" --slurpfile bgp "$T/sb.json" \
    --slurpfile lh "$T/sl.json" --slurpfile argo "$T/sa.json" \
    '{at:$at, releases:($rel | add), cilium_bgp:$bgp[0], longhorn:$lh[0], argocd:$argo[0]}'
}

# One compact line per tick: the signals that move during a roll. Cheap enough at 20 s.
tick() {
  local rel ns
  rm -f "$T"/ns-*.json; : > "$T/trel.jsonl"
  for r in $RELEASES; do
    rel="${r%%:*}"; ns="${r##*:}"
    workloads "$rel" "$ns" > "$T/tw.json"; pods "$ns" "$T/tw.json" > "$T/tp.json"
    jq -nc --arg rel "$rel" --slurpfile w "$T/tw.json" --slurpfile p "$T/tp.json" '{($rel): {
        workloads: ($w[0] | if type == "array" then map({(.name): "\(.ready)/\(.desired) upd=\(.updated) gen=\(.observed)/\(.generation)"}) | add else . end),
        restarts: ($p[0] | if type == "array" then map(.restarts) | add // 0 else . end),
        not_ready: ($p[0] | if type == "array" then map(select(.ready | not) | .name) else . end)}}' >> "$T/trel.jsonl"
  done
  cilium_bgp > "$T/tb.json"; longhorn_state > "$T/tl.json"; argocd_apps > "$T/ta.json"
  jq -nc --arg at "$(now)" --slurpfile rel "$T/trel.jsonl" --slurpfile bgp "$T/tb.json" \
    --slurpfile lh "$T/tl.json" --slurpfile argo "$T/ta.json" '{at:$at, releases:($rel | add),
      bgp_established: ($bgp[0] | if type == "array" then map(select(.state == "established")) | length else . end),
      bgp_total: ($bgp[0] | if type == "array" then length else . end),
      longhorn_robustness: ($lh[0].volumes // [] | group_by(.robustness) | map({(.[0].robustness // "?"): length}) | add),
      argocd: ($argo[0] | if type == "array" then group_by("\(.health)/\(.sync)") | map({("\(.[0].health)/\(.[0].sync)"): length}) | add else . end)}'
}

cmd_watch() {
  local secs="${1:-${WATCH_SECS:-900}}" step="${2:-${WATCH_INTERVAL:-20}}" end
  end=$(( $(date +%s) + secs ))
  while [ "$(date +%s)" -lt "$end" ]; do tick; sleep "$step"; done
}

cmd_diff() { # <before> <after>
  jq -rn --slurpfile a "$1" --slurpfile b "$2" '
    ($a[0]) as $A | ($b[0]) as $B |
    "before \($A.at)  after \($B.at)",
    ( $B.releases | keys[] as $r |
      ($A.releases[$r]) as $x | ($B.releases[$r]) as $y |
      "== \($r): revision \($x.helm.revision) → \($y.helm.revision) (\($y.helm.status)), chart \($x.helm.chart) → \($y.helm.chart), manifest \(if $x.helm.manifest_sha == $y.helm.manifest_sha then "UNCHANGED" else "CHANGED \($x.helm.manifest_sha) → \($y.helm.manifest_sha)" end)",
      ( [$y.workloads[]? | . as $w | ($x.workloads[]? | select(.name == $w.name)) as $o
          | select($o.generation != $w.generation) | "   rolled: \($w.kind)/\($w.name) gen \($o.generation) → \($w.generation), ready \($w.ready)/\($w.desired)"] | .[] ),
      ( ([$x.pods[]?.uid]) as $old | [$y.pods[]? | select(.uid as $u | $old | index($u) | not)] | length |
          "   pods replaced: \(.) of \($y.pods | length)" ),
      # restarts DURING: a surviving pod (same uid) counts its delta, a new pod its whole count — a
      # replaced pod takes its old count with it (the plain sum read -137 on longhorn 1.12.1, 12/12 replaced)
      ( ([$x.pods[]? | {key: .uid, value: (.restarts // 0)}] | from_entries) as $old
        | [$y.pods[]? | (.restarts // 0) - ($old[.uid] // 0)] | add // 0 | "   container restarts during: \(.)" ),
      ( [$y.secrets[]? | . as $s | ($x.secrets[]? | select(.name == $s.name)) as $o
          | select($o.data_sha != $s.data_sha) | "   secret rotated: \($s.name)"] | .[] ) ),
    "== cilium BGP: \([$A.cilium_bgp[] | select(.state == "established")] | length)/\($A.cilium_bgp | length) → \([$B.cilium_bgp[] | select(.state == "established")] | length)/\($B.cilium_bgp | length) established; sessions reset: \([$B.cilium_bgp[] | . as $s | ($A.cilium_bgp[] | select(.node == $s.node and .peer == $s.peer)) as $o | select(($s.uptime_s // 0) < ($o.uptime_s // 0))] | length)",
    "== longhorn: settings changed \([$B.longhorn.settings[]? | . as $s | ($A.longhorn.settings[]? | select(.name == $s.name)) as $o | select($o.value != $s.value or $o.applied != $s.applied) | "\($s.name)=\($o.value)→\($s.value) applied=\($s.applied)"])",
    "   robustness \($A.longhorn.volumes | group_by(.robustness) | map({(.[0].robustness // "?"): length}) | add) → \($B.longhorn.volumes | group_by(.robustness) | map({(.[0].robustness // "?"): length}) | add)",
    "== argocd: \($A.argocd | group_by("\(.health)/\(.sync)") | map({("\(.[0].health)/\(.[0].sync)"): length}) | add) → \($B.argocd | group_by("\(.health)/\(.sync)") | map({("\(.[0].health)/\(.[0].sync)"): length}) | add)"'
}

# verdict <before.json> <after.json> <release> — the MACHINE reading of a snapshot pair (FU-301): one
# JSON object {release, ok, findings[]} on stdout; exit 0 = ok, 2 = a finding, 1 = unusable input.
# What "bad" means here is deliberately coarse — the operator's 2026-10-02 ruling is that nothing
# DIAGNOSES a substrate failure yet; this only answers "is the cluster at least where it was, and did
# the release finish rolling", which is what a forward-only applier needs to know before it does
# anything else. Every rule compares AFTER against BEFORE (a baseline that was already degraded is
# not the apply's fault), and an unreadable read is a finding, never a pass:
#   status       every release reads helm status `deployed`
#   rolled       the applied release's workloads: observed == generation, ready == updated == desired
#   pods         the applied release's pods all Ready
#   bgp          cilium BGP sessions established ≥ before
#   longhorn     no volume newly `faulted`, `degraded` count ≤ before
#   argocd       Applications Healthy ≥ before; no Application newly Degraded/Missing
# The management box calls this through its verdict seam (mgmt/scripts/mgmt-helm.sh, the FU-302 swap
# point) beside the maintenance-window compare; the jail's `run` prints it into summary.txt.
cmd_verdict() {
  local b="$1" a="$2" rel="$3"
  jq -e '.releases' "$b" >/dev/null 2>&1 && jq -e '.releases' "$a" >/dev/null 2>&1 \
    || { echo "verdict: unreadable snapshot(s): $b $a" >&2; return 1; }
  jq -n --slurpfile b "$b" --slurpfile a "$a" --arg rel "$rel" '
    ($b[0]) as $B | ($a[0]) as $A |
    def arr(x): if (x | type) == "array" then x else null end;
    def est(x): [x[]? | select(.state == "established")] | length;
    def rob(x; r): [x[]? | select(.robustness == r)] | length;
    def bad(x): [x[]? | select(.health == "Degraded" or .health == "Missing") | .name];
    [
      ( $A.releases | to_entries[] | select((.value.helm.status // "unreadable") != "deployed")
        | "status: \(.key) is \(.value.helm.status // (.value.helm.error // "unreadable"))" ),
      ( if ($A.releases[$rel] // null) == null then "rolled: release \($rel) absent from the after snapshot"
        elif arr($A.releases[$rel].workloads) == null then "rolled: \($rel) workloads unreadable"
        else ( $A.releases[$rel].workloads[]
               | select(.observed != .generation or .ready != .desired or .updated != .desired)
               | "rolled: \(.kind)/\(.name) ready \(.ready)/\(.desired) updated \(.updated) gen \(.observed)/\(.generation)" )
        end ),
      ( if ($A.releases[$rel] // null) == null then empty
        elif arr($A.releases[$rel].pods) == null then "pods: \($rel) pods unreadable"
        else ( $A.releases[$rel].pods[] | select(.ready | not) | "pods: \(.name) not Ready on \(.node // "?")" ) end ),
      ( if arr($A.cilium_bgp) == null or arr($B.cilium_bgp) == null then "bgp: unreadable"
        elif est($A.cilium_bgp) < est($B.cilium_bgp) then "bgp: established \(est($B.cilium_bgp)) → \(est($A.cilium_bgp))"
        else empty end ),
      ( if arr($A.longhorn.volumes) == null or arr($B.longhorn.volumes) == null then "longhorn: volumes unreadable"
        else ( if rob($A.longhorn.volumes; "faulted") > rob($B.longhorn.volumes; "faulted") then "longhorn: faulted \(rob($B.longhorn.volumes; "faulted")) → \(rob($A.longhorn.volumes; "faulted"))" else empty end ),
             ( if rob($A.longhorn.volumes; "degraded") > rob($B.longhorn.volumes; "degraded") then "longhorn: degraded \(rob($B.longhorn.volumes; "degraded")) → \(rob($A.longhorn.volumes; "degraded"))" else empty end )
        end ),
      ( if arr($A.argocd) == null or arr($B.argocd) == null then "argocd: unreadable"
        else ( ([$A.argocd[] | select(.health == "Healthy")] | length) as $ha | ([$B.argocd[] | select(.health == "Healthy")] | length) as $hb
               | if $ha < $hb then "argocd: Healthy \($hb) → \($ha)" else empty end ),
             ( bad($B.argocd) as $old | bad($A.argocd)[] | select(. as $n | $old | index($n) | not) | "argocd: \(.) newly Degraded/Missing" )
        end )
    ] as $f | {release: $rel, ok: ($f | length == 0), findings: $f}' | tee "$T/verdict.json"
  jq -e '.ok' "$T/verdict.json" >/dev/null && return 0 || return 2
}

# upload <dir> — the record leaves the jail/box for the BACKUP Garage (the Longhorn backup target's LXC,
# docs/longhorn-backup.md), never the in-cluster one: a record of a broken substrate must survive the
# substrate (FU-301). s3://$HELM_EVIDENCE_BUCKET/<dir basename>/… with the bucket's own key
# (HELM_EVIDENCE_S3_KEY_ID / _SECRET — the box's env file, wallet `helm-evidence-key-id` / `-secret`).
# rc 1 = no credentials or the copy failed; a caller logs it and keeps the local copy.
cmd_upload() {
  local d="${1:?upload <evidence-dir>}"
  [ -d "$d" ] || { echo "upload: no such dir $d" >&2; return 1; }
  [ -n "${HELM_EVIDENCE_S3_KEY_ID:-}" ] && [ -n "${HELM_EVIDENCE_S3_SECRET:-}" ] \
    || { echo "upload: HELM_EVIDENCE_S3_KEY_ID/_SECRET unset — record kept only at $d" >&2; return 1; }
  AWS_ACCESS_KEY_ID="$HELM_EVIDENCE_S3_KEY_ID" AWS_SECRET_ACCESS_KEY="$HELM_EVIDENCE_S3_SECRET" \
  AWS_DEFAULT_REGION=garage AWS_EC2_METADATA_DISABLED=true \
    aws --endpoint-url "${HELM_EVIDENCE_S3_ENDPOINT:-http://192.168.2.73:3900}" s3 cp --recursive --only-show-errors \
      "$d" "s3://${HELM_EVIDENCE_BUCKET:-helm-evidence}/$(basename "$d")/" \
    && echo "  record → s3://${HELM_EVIDENCE_BUCKET:-helm-evidence}/$(basename "$d")/ (backup Garage)"
}

cmd_run() { # <plan-id> [--label <slug>]
  local plan="${1:-}" label="helm-apply"; shift || true
  [ -n "$plan" ] || { echo "run: <plan-id> required (devbox run mgmt-tf -- plan prints it)" >&2; exit 64; }
  [ "${1:-}" = "--label" ] && label="$2"
  local W="$ROOT/scripts/maintenance-window.sh"
  # THE WINDOW IS THIS VERB'S OWN (operator, 2026-10-02): a helm apply always runs inside a declared
  # maintenance window, and never inside someone else's — another live window means another
  # session is changing the cluster, and two changes in one window make both records worthless.
  local live; live="$(bash "$ROOT/agents/seat-window.sh" list 2>&1)" \
    || { echo "run: cannot read the window registry — refusing (an unread registry is not an empty one)" >&2; printf '%s\n' "$live" >&2; exit 3; }
  if ! grep -q '^no live seat window' <<<"$live"; then
    echo "run: a maintenance window is already open — refusing to apply inside another session's change:" >&2
    printf '%s\n' "$live" >&2; exit 3
  fi
  local dir
  dir="${HELM_EVIDENCE_DIR:-$HOME/.claude/helm-evidence}/$(date -u +%Y%m%dT%H%M%SZ)-$label"
  mkdir -p "$dir"
  echo "evidence → $dir"
  # `open` takes the health baseline (refusing to bank one built from unread probes) and declares
  # the window to the responder; its baseline is this record's health-before.
  # The window must outlive the whole run: the apply (helm's own waits — argocd's 900 s timeout the
  # longest) + the settle + the snapshot/check. Sized from WATCH_SECS, never a constant: a fixed
  # hour expired mid-settle for any WATCH_SECS past ~40 min, and an expired window reads to the
  # responder as an unattended cluster (review finding on PR#2179).
  local hours=$(( (${WATCH_SECS:-900} + 1800 + 3599) / 3600 ))
  bash "$W" open --reason "helm_release apply $plan ($label) — scripts/helm-release-evidence.sh" --hours "$hours" \
    2>&1 | tee "$dir/window-open.log" || { echo "run: window did not open — not applying" >&2; exit 3; }
  local wid; wid="$(sed -n 's/^  maintenance-window slot: \([^ ]*\) .*/\1/p' "$dir/window-open.log" | head -1)"
  [ -n "$wid" ] || { echo "run: could not read the window id from 'open' — not applying (check 'devbox run maint -- list')" >&2; exit 3; }
  cp "${MAINT_STATE_DIR:-$HOME/.claude/maintenance-window}/$wid/baseline.json" "$dir/health-before.json" 2>/dev/null || true
  cmd_snapshot > "$dir/before.json"
  echo "  before: $(jq -r '[.releases | to_entries[] | "\(.key)@\(.value.helm.revision)"] | join(" ")' "$dir/before.json")"
  # The timeline starts BEFORE the apply so the roll's first seconds are on it.
  cmd_watch "$(( ${WATCH_SECS:-900} + 600 ))" "${WATCH_INTERVAL:-20}" > "$dir/timeline.jsonl" & local wpid=$!
  local t0 t1 rc=0; t0="$(now)"
  # MGMT_YES=1: invoking `run` with a plan id IS the confirmation — mgmt-tf's own prompt would sit
  # unseen behind the log redirect. The apply output is still on the terminal (tee).
  MGMT_YES=1 bash "$ROOT/mgmt/scripts/mgmt-tf.sh" apply "$plan" 2>&1 | tee "$dir/apply.log" || rc=${PIPESTATUS[0]}
  t1="$(now)"
  echo "  apply rc=$rc ($t0 → $t1); settling ${WATCH_SECS:-900}s"
  sleep "${WATCH_SECS:-900}"; kill "$wpid" 2>/dev/null || true; wait "$wpid" 2>/dev/null || true
  cmd_snapshot > "$dir/after.json"
  local crc=0
  bash "$W" check --id "$wid" > "$dir/health-compare.txt" 2>&1 || crc=$?
  { echo "plan $plan  apply rc=$rc  $t0 → $t1  window $wid"; cmd_diff "$dir/before.json" "$dir/after.json"
    echo "== health compare (maintenance-window check, rc=$crc)"; cat "$dir/health-compare.txt"; } > "$dir/summary.txt"
  cat "$dir/summary.txt"
  cmd_upload "$dir" || echo "  ⚠ the record was NOT copied to the backup Garage — upload it by hand: $0 upload $dir"
  # Close only on a clean check: `close` refuses otherwise and the window STAYS OPEN for a human —
  # report-only means this verb never forces it shut over a regression it just recorded.
  if bash "$W" close --id "$wid" > "$dir/window-close.log" 2>&1; then
    echo "  window $wid closed"
  else
    echo "  ⚠ window $wid LEFT OPEN — the cluster is not back to baseline (window-close.log); read it, then 'devbox run maint -- close --id $wid' (FORCE=1 to leave a known item, and say so)"
    [ "$rc" -ne 0 ] || rc=2
  fi
  return "$rc"
}

case "${1:-}" in
  snapshot) shift; need_kube; cmd_snapshot ;;
  watch)    shift; need_kube; cmd_watch "$@" ;;
  diff)     shift; cmd_diff "$@" ;;
  run)      shift; need_kube; cmd_run "$@" ;;
  verdict)  shift; cmd_verdict "$@" ;;
  upload)   shift; cmd_upload "$@" ;;
  *) echo "usage: helm-release-evidence.sh run <plan-id> [--label s] | snapshot | watch <secs> [<interval>] | diff <before> <after> | verdict <before> <after> <release> | upload <dir>" >&2; exit 64 ;;
esac
