#!/usr/bin/env bash
# mgmt-kata-probe — can a pod on <node> do what a Docker ride needs? The fleet rollout's OWN test of
# the kata runtime (docs/management-box.md §MB4, gap register G18): a Talos patch can carry a kata
# major, and homelab#5611 (kata 3.32 → 4.3 inside v1.14.1 → v1.14.8) was found by the rides it broke.
#
#   mgmt/scripts/mgmt-kata-probe.sh <node>
#
# One throwaway kata pod pinned to the node: a privileged dockerd sidecar and an unprivileged client
# that reach each other only through the ride's own `docker-run` volume. The client asks the daemon
# for its version, then runs a hello-world container. The hello image is made from the client's own
# busybox, so nothing is pulled inside the pod: a registry or WAN fault cannot fail the probe.
#
# Exit 0 = passed · 1 = FAILED (the pod ran; the daemon was unreachable or could not run a container)
# · 2 = could not tell (no pod started, no read, a broken extraction). ONE line on stdout says which.
# The pod is deleted on every exit. Not covered, on purpose: the ride's Longhorn block device
# (Docker's data is on tmpfs here, so the pod fits an 8 GB laptop), pulls, and the network.
#
# The image pin and the volume are READ AS DATA and checked for form, never sourced or imported: neither
# file has a code owner, and this runs on the management box (CODEOWNERS: what the box executes is owned).
# The volume is the line of the launch island's pod_place.py (it launches the worker rides), so the probe
# tests the shape the rides use and an island fix on master releases the hold; the fixture holds the
# read equal to what pod_place answers.
# Env (test seams + tuning): KATA_PROBE_KUBECTL (default kubectl) · KATA_PROBE_POD_PLACE · KATA_PROBE_IMAGES_ENV ·
#   KATA_PROBE_START_TIMEOUT (s until the client runs, the image pull included; default 300) ·
#   KATA_PROBE_RUN_TIMEOUT (s from there to a verdict; default 180) · KATA_PROBE_POLL (s; default 3)
#   KATA_PROBE_RENDER=1 prints the pod and exits.
set -uo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-$REPO/tofu/kubeconfig}"
# On the box `devbox run` may export a path that does not exist there (mgmt-rollout-evidence.sh).
[ -f "$KUBECONFIG" ] || { [ -f /var/lib/mgmt/kubeconfig ] && export KUBECONFIG=/var/lib/mgmt/kubeconfig; }
KUBECTL="${KATA_PROBE_KUBECTL:-kubectl}"
POD_PLACE="${KATA_PROBE_POD_PLACE:-$REPO/islands/launch/src/launch/pod_place.py}"
IMAGES_ENV="${KATA_PROBE_IMAGES_ENV:-$REPO/argocd/components/agent-images/images.env}"
START_TIMEOUT="${KATA_PROBE_START_TIMEOUT:-300}"; RUN_TIMEOUT="${KATA_PROBE_RUN_TIMEOUT:-180}"; POLL="${KATA_PROBE_POLL:-3}"
NS=node-maintenance
NODE="${1:-}"
cannot() { echo "$NODE: could not tell — $*"; exit 2; }
[[ "$NODE" =~ ^[a-z0-9][a-z0-9-]*$ ]] || { echo "usage: mgmt-kata-probe.sh <node>"; exit 2; }
POD="kata-probe-$NODE"

image="$(sed -nE 's#^AGENT_DIND_IMAGE=(ghcr\.io/k3d-io/k3d:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64})$#\1#p' "$IMAGES_ENV" 2>/dev/null)"
[ -n "$image" ] && [ "$(wc -l <<<"$image")" = 1 ] || cannot "images.env holds no single AGENT_DIND_IMAGE of the known form"
vol="$(sed -nE 's/^ *(\{"name": "docker-run", "emptyDir": \{[^{}]*\}\}),?$/\1/p' "$POD_PLACE" 2>/dev/null \
  | jq -sce 'if length == 1 then .[0] else empty end
      | select((keys == ["emptyDir", "name"]) and ((.emptyDir | keys) - ["medium", "sizeLimit"] == []) and (.emptyDir | all(.[]; type == "string")))' 2>/dev/null)" \
  || cannot "the launch island's pod_place.py holds no single docker-run emptyDir line"

# shellcheck disable=SC2016  # expanded in the pod
CLIENT='say() { echo "$1"; printf %s "$1" >/dev/termination-log; }
i=0; until docker version >/dev/null 2>&1; do
  i=$((i + 1)); [ "$i" -lt 45 ] || { say "no Docker daemon behind $DOCKER_HOST after 90s: $(docker version 2>&1 | tail -1)"; exit 11; }; sleep 2
done
out="$(tar -cC / bin/busybox lib/ld-musl-x86_64.so.1 | docker import - hello 2>&1)" || { say "docker import failed: $out"; exit 12; }
out="$(docker run --rm hello /bin/busybox echo hello 2>&1)"
[ "$out" = hello ] || { say "the daemon answers but cannot run a container: $out"; exit 12; }
say "hello from a container"'

manifest="$(jq -nc --arg pod "$POD" --arg ns "$NS" --arg node "$NODE" --arg img "$image" --arg client "$CLIENT" \
  --argjson vol "$vol" --argjson dl "$((START_TIMEOUT + RUN_TIMEOUT + 60))" '
  {apiVersion: "v1", kind: "Pod",
   metadata: {name: $pod, namespace: $ns, labels: {app: "kata-probe"}},
   spec: {
     runtimeClassName: "kata", restartPolicy: "Never", activeDeadlineSeconds: $dl, terminationGracePeriodSeconds: 5,
     automountServiceAccountToken: false, enableServiceLinks: false,
     nodeSelector: {"kubernetes.io/hostname": $node},
     initContainers: [{
       name: "dind", image: $img, restartPolicy: "Always",
       securityContext: {privileged: true},   # root in the microVM only, as in a ride
       command: ["sh", "-c", "exec dockerd-entrypoint.sh dockerd --host=unix:///run/docker.sock --group=1000 --storage-driver=overlay2"],
       resources: {requests: {cpu: "100m", memory: "256Mi"}, limits: {memory: "768Mi"}},
       volumeMounts: [{name: "docker-run", mountPath: "/run"}, {name: "docker-lib", mountPath: "/var/lib/docker"}]}],
     containers: [{
       name: "client", image: $img, command: ["sh", "-c", $client],
       env: [{name: "DOCKER_HOST", value: "unix:///docker-run/docker.sock"}, {name: "HOME", value: "/tmp"}],
       securityContext: {runAsNonRoot: true, runAsUser: 1000, runAsGroup: 1000, allowPrivilegeEscalation: false, capabilities: {drop: ["ALL"]}},
       resources: {requests: {cpu: "50m", memory: "64Mi"}, limits: {memory: "128Mi"}},
       volumeMounts: [{name: "docker-run", mountPath: "/docker-run"}]}],
     volumes: [$vol, {name: "docker-lib", emptyDir: {medium: "Memory", sizeLimit: "256Mi"}}]}}')" || cannot "the pod did not render"
[ -z "${KATA_PROBE_RENDER:-}" ] || { printf '%s\n' "$manifest"; exit 0; }

k() { "$KUBECTL" --request-timeout=20s -n "$NS" "$@"; }
gone() { "$KUBECTL" -n "$NS" delete pod "$POD" --ignore-not-found --wait=true --timeout=60s >/dev/null 2>&1; }
gone || cannot "an earlier $POD would not go away"
trap 'k delete pod "$POD" --ignore-not-found --wait=false >/dev/null 2>&1' EXIT
err="$(printf '%s\n' "$manifest" | k create -f - 2>&1 >/dev/null)" || cannot "the pod was refused: $(tail -1 <<<"$err")"

# <phase> <client exit code | -> <client ever ran: yes|no> <why it waits, or the client's last words>
state() {
  k get pod "$POD" -o json 2>/dev/null | jq -r '
    (.status.containerStatuses // [] | map(select(.name == "client")) | .[0].state // {}) as $c
    | [.status.phase // "?", ($c.terminated.exitCode // "-" | tostring),
       (if $c.running or ($c.terminated.startedAt // null) then "yes" else "no" end),
       ($c.terminated.message // .status.message // ([.status.conditions[]? | select(.type == "PodScheduled" and .status == "False") | .message] | .[0])
        // $c.waiting.reason // $c.terminated.reason // "no reason given" | gsub("[\n\t]"; " ") | .[0:200])] | @tsv'
}
t0=$SECONDS; ran=0; phase="?"; why="the pod could not be read"
while :; do
  if IFS=$'\t' read -r phase code started msg < <(state) && [ -n "$phase" ]; then
    why="$msg"
    case "$code" in
      0) echo "$NODE: passed — $msg"; exit 0 ;;
      11|12) echo "$NODE: FAILED — $msg"; exit 1 ;;
      -) ;;
      *) cannot "the client ended with exit $code ($msg)" ;;
    esac
    [ "$phase" != Failed ] || cannot "the pod failed before the client did ($msg)"
    if [ "$started" = yes ] && [ "$ran" = 0 ]; then ran=1; t0=$SECONDS; fi
  fi
  if [ "$ran" = 0 ]; then [ $((SECONDS - t0)) -lt "$START_TIMEOUT" ] || cannot "the client did not start within ${START_TIMEOUT}s ($phase: $why)"
  else [ $((SECONDS - t0)) -lt "$RUN_TIMEOUT" ] || cannot "the client gave no verdict within ${RUN_TIMEOUT}s"; fi
  sleep "$POLL"
done
