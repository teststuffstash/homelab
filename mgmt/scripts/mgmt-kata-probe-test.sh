#!/usr/bin/env bash
# mgmt-kata-probe-test — the kata probe's verdicts (mgmt/scripts/mgmt-kata-probe.sh) against a fake
# kubectl: passed / FAILED / could not tell, the pod it renders, and that it always cleans up. No cluster.
#   bash mgmt/scripts/mgmt-kata-probe-test.sh   (runs inside `devbox run mgmt-policy-test`)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export KATA_PROBE_KUBECTL="$T/kubectl" CALLS="$T/calls" POD_JSON="$T/pod.json" KUBECONFIG="$T/none"
export KATA_PROBE_START_TIMEOUT=1 KATA_PROBE_RUN_TIMEOUT=1 KATA_PROBE_POLL=0.2
cat >"$T/kubectl" <<'EOF'
#!/usr/bin/env bash
echo "$*" >>"$CALLS"
case "$*" in
  *" create "*) cat >/dev/null; [ -z "${FAKE_REFUSED:-}" ] || { echo "Error from server (Forbidden): no" >&2; exit 1; } ;;
  *" get pod "*) [ -z "${FAKE_UNREADABLE:-}" ] || exit 1; cat "$POD_JSON" ;;
esac
EOF
chmod +x "$T/kubectl"
pass=0; fail=0
check() { local n="$1"; shift; if "$@"; then pass=$((pass+1)); echo "PASS $n"; else fail=$((fail+1)); echo "FAIL $n"; echo "     rc=$rc out=$out"; fi; }
probe() { : >"$CALLS"; out="$(bash "$HERE/mgmt-kata-probe.sh" wk-metal-02 2>&1)"; rc=$?; }
ended() { jq -nc --argjson c "$1" --arg m "$2" '{status:{phase:(if $c == 0 then "Succeeded" else "Failed" end),containerStatuses:[{name:"client",state:{terminated:{exitCode:$c,message:$m,startedAt:"2026-12-28T22:00:00Z"}}}]}}' >"$POD_JSON"; }
cleaned() { tail -1 "$CALLS" | grep -q "delete pod kata-probe-wk-metal-02 "; }

ended 0 "hello from a container"; probe
check "the client said hello → 0, and the pod is deleted" eval '[ $rc = 0 ] && [[ "$out" == "wk-metal-02: passed — hello"* ]] && cleaned'
ended 11 "no Docker daemon"; probe
check "no daemon behind the socket (#5611) → 1, with the client's words" eval '[ $rc = 1 ] && [ "$out" = "wk-metal-02: FAILED — no Docker daemon" ] && cleaned'
ended 12 "cannot run a container"; probe
check "a daemon that cannot run a container → 1" eval '[ $rc = 1 ] && cleaned'
ended 137 ""; probe
check "a client killed from outside → 2, never a Docker verdict" eval '[ $rc = 2 ] && [[ "$out" == *"could not tell"*"exit 137"* ]] && cleaned'
echo '{"status":{"phase":"Failed","message":"Pod was evicted"}}' >"$POD_JSON"; probe
check "the pod failed before the client ran → 2" eval '[ $rc = 2 ] && [[ "$out" == *evicted* ]] && cleaned'
echo '{"status":{"phase":"Pending","conditions":[{"type":"PodScheduled","status":"False","message":"0/14 nodes are available"}]}}' >"$POD_JSON"; probe
check "never scheduled → 2, saying why" eval '[ $rc = 2 ] && [[ "$out" == *"did not start"*"0/14 nodes"* ]] && cleaned'
echo '{"status":{"phase":"Running","containerStatuses":[{"name":"client","state":{"running":{}}}]}}' >"$POD_JSON"; probe
check "a client that never ends → 2" eval '[ $rc = 2 ] && [[ "$out" == *"no verdict"* ]] && cleaned'
FAKE_UNREADABLE=1 probe
check "an unreadable API → 2" eval '[ $rc = 2 ] && cleaned'
FAKE_REFUSED=1 probe
check "a refused pod → 2, with the reason" eval '[ $rc = 2 ] && [[ "$out" == *refused*Forbidden* ]]'
echo 'DOCKER_VOLUMES=x' >"$T/launcher"; KATA_PROBE_LAUNCHER="$T/launcher" probe
check "a launcher without the volume block → 2, no pod created" eval '[ $rc = 2 ] && [ ! -s "$CALLS" ]'

# The pod itself, from the committed launcher: docker-run is the ride's, whatever its shape is.
KATA_PROBE_RENDER=1 probe
want="$(sed -n '/# >>>REPLAY:docker-volumes>>>/,/# <<<REPLAY:docker-volumes<<</p' "$REPO/agents/agent-session.sh" >"$T/block"; DOCKER_VOLUMES=""; . "$T/block"; printf 'volumes:%s\n' "$DOCKER_VOLUMES" | yq -o=json '.volumes[] | select(.name == "docker-run")' | jq -Sc .)"
check "docker-run is the launcher's own volume" eval '[ -n "$want" ] && [ "$(jq -Sc ".spec.volumes[] | select(.name == \"docker-run\")" <<<"$out")" = "$want" ]'
check "kata, pinned to the node, no API token; only the sidecar is privileged" eval 'jq -e ".spec | .runtimeClassName == \"kata\" and .nodeSelector[\"kubernetes.io/hostname\"] == \"wk-metal-02\" and .automountServiceAccountToken == false and .initContainers[0].securityContext.privileged and .containers[0].securityContext.runAsNonRoot" >/dev/null <<<"$out"'
check "the name is not a ride's (mgmt-rollout-evidence.sh counts agent-*)" eval '[ "$(jq -r .metadata.name <<<"$out")" = kata-probe-wk-metal-02 ]'
echo "mgmt-kata-probe-test: $pass passed, $fail failed"; [ "$fail" = 0 ]
