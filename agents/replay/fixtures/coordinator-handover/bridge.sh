# ── bridge ── the pod the functions run in: a stub launcher, a file for the handed-over line.
T="$(mktemp -d)"
mkdir -p "$T/homelab/agents"
cat > "$T/homelab/agents/agent-session.sh" <<'L'
echo "LAUNCHER argc=$# argv=$*"
exit 7
L
COORD_HOMELAB="$T/homelab"
CS_GW_TASK="coordinator-homelab-issue-2700"
COORD_HANDOVER_FILE="$T/coord-launch"
