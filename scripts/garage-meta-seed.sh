#!/bin/bash
# garage-meta-seed — the seat's half of a PEER SEED (docs/garage.md §The loop as built, "Peer seed"):
# put a healthy peer's finished compacted metadata snapshot into a rotating zone's FRESH meta volume,
# verified, so the zone starts with full tables and `repair tables` reconciles only the delta
# (build-out step 7's 2026-09-07 recipe, made a script). The receiving half is the meta-rotate init
# container (argocd/resources/garage-meta-rotation/meta-rotate.sh); this script never touches a
# running Garage pod.
#
#   order <target-pod> <source-pod>   start a read-only helper pod on the SOURCE's node (its data
#                                     volume mounted read-only), pick + hash its latest finished
#                                     snapshot there (meta-rotate.sh pick — the one "finished" rule),
#                                     and write the seed order into ConfigMap garage-meta-rotation-state.
#     … then the rotation's point of no return, by hand (docs/garage.md build-out step 8): delete the
#       target's two PVCs and the pod. The new pod's init container waits for the bytes …
#   send <target-pod>                 wait for the init container's SEED-LISTENING line, push the
#                                     snapshot from the helper (nc, helper → target pod IP), read the
#                                     verdict (SEEDED / SEED-FAIL), remove the helper.
#   cleanup                           remove the helper pod (any time; an abandoned order expires on
#                                     its own at SEED_NOT_AFTER and the helper at its deadline).
#
# Nothing serves the database: the helper only connects OUT, the receiver accepts one connection from
# the helper's pod IP only, and installs the bytes only if their sha256 equals the one written into
# the ConfigMap (writable by the seat and the rotation controller's ServiceAccount, not by the stream).
# A failure of any kind leaves the new pod starting empty — the native `repair tables` path, unchanged.
#
# Run from the repo root inside devbox: `devbox run -- bash scripts/garage-meta-seed.sh order garage-2 garage-0`.
# KUBECTL overrides the client (default: kubectl --kubeconfig tofu/kubeconfig); the self-test uses it.
set -euo pipefail

read -r -a K <<< "${KUBECTL:-kubectl --kubeconfig tofu/kubeconfig}"
K+=(-n garage)
HELPER=garage-meta-seed-src
STATE_CM=garage-meta-rotation-state
SCRIPT_CM=garage-meta-rotate-init
PORT="${SEED_PORT:-3990}"
ORDER_TTL_S="${ORDER_TTL_S:-3600}"     # the order's SEED_NOT_AFTER = now + this; the helper lives this + 30 min
LISTEN_WAIT_S="${LISTEN_WAIT_S:-900}"  # send: how long to wait for the new pod's SEED-LISTENING line
VERDICT_WAIT_S="${VERDICT_WAIT_S:-600}"
POLL_S="${POLL_S:-5}"

die() { echo "garage-meta-seed: $*" >&2; exit 1; }
drop_helper() { "${K[@]}" delete pod "$HELPER" --ignore-not-found --wait=false >/dev/null 2>&1 || true; }
die_helper() { drop_helper; die "$@"; }   # a failure after the helper exists takes it down too
say() { echo "garage-meta-seed: $*"; }
# kv <key> <line> → value; prints nothing (rc 0) for a missing key, so the caller's validation
# — not `set -e` — handles it and takes the helper down.
kv() { if [[ " $2 " =~ \ $1=([^ ]*) ]]; then echo "${BASH_REMATCH[1]}"; fi; }

# Refuse while the rotation controller has a rotation in flight. Its CronJob run keeps the state in
# memory from writing STATE=pending until its terminal finish(), which PUTs the whole ConfigMap back:
# a seed order written in between would be erased (and would itself break the controller's order).
refuse_if_pending() {
  local st tgt started
  st="$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.STATE}' 2>/dev/null || true)"
  [ "$st" = pending ] || return 0
  tgt="$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.ROTATE_TARGET}' 2>/dev/null || true)"
  started="$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.STARTED_AT}' 2>/dev/null || true)"
  "$1" "a controller rotation is in flight (STATE=pending, ROTATE_TARGET=$tgt, STARTED_AT=$started) — wait until it ends (STATE done/failed; the controller marks a run stale after READY+CONVERGE timeouts, 90 min), then order again"
}

order() {
  local target="$1" source="$2"
  [[ "$target" =~ ^garage-[0-9]+$ && "$source" =~ ^garage-[0-9]+$ ]] || die "pods are named garage-N"
  [ "$target" != "$source" ] || die "the source must be a PEER of the target"
  refuse_if_pending die
  if "${K[@]}" get pod "$HELPER" -o name >/dev/null 2>&1; then
    die "helper pod $HELPER already exists — finish or 'cleanup' the previous seed first"
  fi
  local ready node src_img sts_img init_img
  ready="$("${K[@]}" get pod "$source" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}')"
  [ "$ready" = True ] || die "source $source is not Ready ($ready)"
  node="$("${K[@]}" get pod "$source" -o jsonpath='{.spec.nodeName}')"
  [ -n "$node" ] || die "source $source has no node"
  # The bytes are an LMDB file of the SOURCE's Garage version; the target runs the StatefulSet's
  # current template (under a partition hold it is the new revision while the peers are the old one).
  src_img="$("${K[@]}" get pod "$source" -o jsonpath='{.spec.containers[?(@.name=="garage")].image}')"
  sts_img="$("${K[@]}" get sts garage -o jsonpath='{.spec.template.spec.containers[?(@.name=="garage")].image}')"
  [ -n "$src_img" ] && [ "$src_img" = "$sts_img" ] \
    || die "source runs '$src_img' but the StatefulSet template (the target's next start) is '$sts_img' — no seed across Garage versions"
  init_img="$("${K[@]}" get sts garage -o jsonpath='{.spec.template.spec.initContainers[?(@.name=="meta-rotate")].image}')"
  [ -n "$init_img" ] || die "the StatefulSet has no meta-rotate init container — nothing would receive the seed"

  say "starting $HELPER on $node with data-$source mounted read-only"
  "${K[@]}" create -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: $HELPER
  labels: { app.kubernetes.io/name: garage-meta-seed, app.kubernetes.io/part-of: garage-meta-rotation }
  annotations: { homelab.io/owner: "scripts/garage-meta-seed.sh — seed $target from $source (docs/garage.md §The loop as built)" }
spec:
  nodeName: $node
  restartPolicy: Never
  activeDeadlineSeconds: $((ORDER_TTL_S + 1800))
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    runAsGroup: 1000
    seccompProfile: { type: RuntimeDefault }
  tolerations:
    - { key: homelab.io/ephemeral, operator: Equal, value: "true", effect: NoSchedule }
  containers:
    - name: src
      image: $init_img
      command: ["sleep", "$((ORDER_TTL_S + 1800))"]
      resources:
        requests: { cpu: 10m, memory: 32Mi }
        limits: { memory: 256Mi }
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities: { drop: [ALL] }
      volumeMounts:
        - { name: data, mountPath: /mnt/data, readOnly: true }
        - { name: script, mountPath: /script }
  volumes:
    - name: data
      persistentVolumeClaim: { claimName: data-$source, readOnly: true }
    - name: script
      configMap: { name: $SCRIPT_CM, defaultMode: 0755 }
EOF
  "${K[@]}" wait --for=condition=Ready "pod/$HELPER" --timeout=300s >/dev/null || die_helper "helper not Ready in 300 s — 'cleanup' and look at its events"
  local picked
  picked="$("${K[@]}" exec "$HELPER" -- /bin/sh /script/meta-rotate.sh pick)" \
    || die_helper "no finished snapshot on $source: $picked"
  echo "$picked"
  local line path bytes sha helper_ip gen now
  line="$(grep -m 1 '^meta-rotate: PICKED ' <<< "$picked")" || die_helper "no PICKED line"
  path="$(kv path "$line")"; bytes="$(kv bytes "$line")"; sha="$(kv sha256 "$line")"
  [[ -n "$path" && "$bytes" =~ ^[0-9]+$ && "$sha" =~ ^[0-9a-f]{64}$ ]] || die_helper "unparseable PICKED line: $line"
  helper_ip="$("${K[@]}" get pod "$HELPER" -o jsonpath='{.status.podIP}')"
  [ -n "$helper_ip" ] || die_helper "helper has no pod IP"
  gen="$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.ROTATE_GENERATION}' 2>/dev/null || true)"
  gen=$(( ${gen:-0} + 1 ))
  now=$(date +%s)
  # Checked again here: the pick above can take a while, and a controller run may have started.
  refuse_if_pending die_helper
  # A full replace, not a merge: no key of an earlier order survives into this one. FINISHED_AT=now
  # makes the controller's NEXT runs refuse for its COOLDOWN (it treats a non-pending STATE as history
  # and cools down from FINISHED_AT), so no later run writes over this order. What it does not cover:
  # a controller run already past its gate when this replace lands (seconds between its gate and its
  # pending write) — the seed then fails closed (empty start), `send` reports no SEED-LISTENING.
  local verb=replace
  "${K[@]}" get configmap "$STATE_CM" -o name >/dev/null 2>&1 || verb=create
  "${K[@]}" "$verb" -f - <<EOF
apiVersion: v1
kind: ConfigMap
metadata:
  name: $STATE_CM
  annotations: { homelab.io/owner: "garage-meta-rotation runtime state, not in git — seed order by scripts/garage-meta-seed.sh" }
data:
  ROTATE_TARGET: "$target"
  ROTATE_GENERATION: "$gen"
  STATE: "seed-ordered"
  STARTED_AT: "$now"
  FINISHED_AT: "$now"
  SEED_FROM: "$source"
  SEED_SNAPSHOT: "$path"
  SEED_BYTES: "$bytes"
  SEED_SHA256: "$sha"
  SEED_SOURCE_IP: "$helper_ip"
  SEED_PORT: "$PORT"
  SEED_NOT_AFTER: "$((now + ORDER_TTL_S))"
EOF
  say "ORDERED gen=$gen target=$target source=$source snapshot=$path bytes=$bytes sha256=$sha helper_ip=$helper_ip not_after=$((now + ORDER_TTL_S))"
  say "next: delete $target's PVCs and pod (build-out step 8), then: bash scripts/garage-meta-seed.sh send $target"
}

# Wait until the target's meta-rotate log has a line for generation $2 matching one of the verbs in $3.
await_line() {
  local target="$1" gen="$2" verbs="$3" limit="$4" t0 logs line
  t0=$(date +%s)
  while :; do
    logs="$("${K[@]}" logs "$target" -c meta-rotate 2>/dev/null || true)"
    line="$(grep -E "^meta-rotate: ($verbs) gen=$gen( |$)" <<< "$logs" | tail -n 1 || true)"
    if [ -n "$line" ]; then echo "$line"; return 0; fi
    [ $(( $(date +%s) - t0 )) -lt "$limit" ] || return 1
    sleep "$POLL_S"
  done
}

send() {
  local target="$1" gen path port line ip verdict
  [ "$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.ROTATE_TARGET}')" = "$target" ] \
    || die "the order in $STATE_CM is not for $target — run 'order' first"
  gen="$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.ROTATE_GENERATION}')"
  path="$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.SEED_SNAPSHOT}')"
  port="$("${K[@]}" get configmap "$STATE_CM" -o jsonpath='{.data.SEED_PORT}')"
  [ -n "$path" ] || die "the order carries no SEED_SNAPSHOT — not a seed order"
  "${K[@]}" get pod "$HELPER" -o name >/dev/null 2>&1 || die "helper $HELPER is gone — 'order' again"
  say "waiting up to ${LISTEN_WAIT_S}s for $target's init container to listen (gen=$gen)"
  line="$(await_line "$target" "$gen" 'SEED-LISTENING|SEEDED|SEED-FAIL|SKIP' "$LISTEN_WAIT_S")" \
    || die "no SEED-LISTENING from $target in ${LISTEN_WAIT_S}s — were its PVCs and pod deleted after the order?"
  case "$line" in *SEED-LISTENING*) ;; *) die "the init container did not listen: $line";; esac
  ip="$("${K[@]}" get pod "$target" -o jsonpath='{.status.podIP}')"
  [ -n "$ip" ] || die "$target has no pod IP"
  say "streaming $path → $ip:$port"
  # $1..$3 are positional args of the remote sh, so nothing here is re-parsed by a shell.
  "${K[@]}" exec "$HELPER" -- /bin/sh -c 'nc -w 10 "$1" "$2" < "$3"' sh "$ip" "$port" "$path" \
    || say "nc exited non-zero — the receiver's checksum decides"
  verdict="$(await_line "$target" "$gen" 'SEEDED|SEED-FAIL' "$VERDICT_WAIT_S")" \
    || die "no verdict from $target in ${VERDICT_WAIT_S}s — read: kubectl -n garage logs $target -c meta-rotate"
  echo "$verdict"
  drop_helper
  case "$verdict" in
    *SEEDED*) say "seeded — continue the recipe: client path out, layout, repair tables + repair blocks" ;;
    *) say "seed failed; $target starts EMPTY — the native path stands, continue the recipe unchanged"; exit 1 ;;
  esac
}

case "${1:-}" in
  order)   [ $# -eq 3 ] || die "usage: $0 order <target-pod> <source-pod>"; order "$2" "$3" ;;
  send)    [ $# -eq 2 ] || die "usage: $0 send <target-pod>"; send "$2" ;;
  cleanup) "${K[@]}" delete pod "$HELPER" --ignore-not-found ;;
  *)       sed -n '2,/^set -euo/p' "$0" | sed '$d'; exit 2 ;;
esac
