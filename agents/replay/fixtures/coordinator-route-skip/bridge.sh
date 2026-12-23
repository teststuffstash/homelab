# ── bridge ── the launcher's own initial state (line 52 of coordinator-session.sh), a HERE holding a
# counting resolve-model.sh stand-in plus the REAL gateway-admit.sh and model_id.py, then the row's argv.
RUN_CMD=""; LAUNCH=""; SEED=""; STACK=""; STACK_REPOS=""; MAIN_REPO="homelab"; BASE_REF="master"; MODEL="opus"; PERM_MODE="bypassPermissions"; NO_ATTACH=""; ITEM=""; WIP_LIMIT="1"; JANITOR=""; DETACH=""
TICK_PROMPT="tick"
HERE="$(mktemp -d)"
ln -s "$REPLAY_ROOT/agents/gateway-admit.sh" "$HERE/gateway-admit.sh"
ln -s "$REPLAY_ROOT/agents/model_id.py" "$HERE/model_id.py"
cat > "$HERE/resolve-model.sh" <<STUB
#!/bin/sh
echo "RESOLVE-MODEL \$*" >> "$REPLAY_ACTIONS"
echo sonnet
STUB
. "$REPLAY_WORLD/vars.sh"
set -- "${ARGV[@]}"
