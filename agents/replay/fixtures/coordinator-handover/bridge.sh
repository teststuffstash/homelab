# ── bridge ── the pod the functions run in: a stub launcher whose behaviour the case picks.
T="$(mktemp -d)"
mkdir -p "$T/homelab/agents"
cat > "$T/homelab/agents/agent-session.sh" <<'L'
echo "LAUNCHER argc=$#"; for a in "$@"; do echo "  arg=[$a]"; done
case "${STUB_LAUNCHER:-refuse}" in
  refuse) echo "PREFLIGHT REFUSED: gateway held"; exit 3 ;;
  ride)   echo "pod created"; : > "$STUB_T/pod-exists"; sleep "${STUB_RIDE_S:-2}"; echo "ride ended"; exit 0 ;;
  slow)   sleep "${STUB_RIDE_S:-3}"; echo "slow launcher ended"; exit 0 ;;
esac
L
export STUB_T="$T"
COORD_HOMELAB="$T/homelab"
CS_GW_TASK="coordinator-homelab-issue-2700"
COORD_SUPERVISOR_POLL_S=0.2
COORD_HANDOVER_STEP_S=1
# kubectl: the worker-pod read answers from the stub launcher's marker; a label write is recorded.
kubectl() {
  case " $* " in
    *" get pods "*)
      if [ -e "$T/pod-exists" ]; then
        printf '{"items":[{"metadata":{"name":"agent-homelab-issue-2700-r1","creationTimestamp":"2099-01-01T00:00:00Z"},"status":{"phase":"Pending"}},{"metadata":{"name":"agent-homelab-issue-27-r1","creationTimestamp":"2099-01-01T00:00:00Z"},"status":{"phase":"Running"}}]}'
      else printf '{"items":[]}'; fi ;;
    *" label pod "*) echo "KUBECTL $*"; [ -z "${STUB_LABEL_FAILS:-}" ] ;;
  esac
}
fresh() { rm -rf "$T/h" "$T/pod-exists"; mkdir -p "$T/h"; COORD_HANDOVER_DIR="$T/h"; export STUB_LAUNCHER="$1"; coord_supervisor >/dev/null & CS_SUP_PID=$!; }   # its copy of the launcher's output is the pod log's; the test reads the session's
