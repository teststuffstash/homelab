# ── observation point ── not launcher code.
echo "CASE no file"; coord_handover; echo "rc=$?"
echo "CASE a line"
printf '%s\n%s\n' "homelab --task issue-2700 --round 1 --recipe /work/homelab/.agents/fix.yaml" "a second line is not read" > "$COORD_HANDOVER_FILE"
coord_handover; echo "rc=$?"
echo "CASE the ring is the launcher's when a line was handed over"
coord_handover_holds_ring; echo "rc=$?"
: > "$COORD_HANDOVER_FILE"; coord_handover_holds_ring || echo "an empty file: rc=$?"
echo 'homelab --task *' > "$COORD_HANDOVER_FILE"; coord_handover_holds_ring || echo "a line that will be refused: rc=$?"
echo "CASE a semicolon"; echo 'homelab --task issue-2700; id' > "$COORD_HANDOVER_FILE"; coord_handover 2>&1; echo "rc=$?"
echo "CASE a glob"; echo 'homelab --task *' > "$COORD_HANDOVER_FILE"; coord_handover 2>&1; echo "rc=$?"
echo "CASE the relabel fails"
echo "homelab --task issue-2700 --round 1" > "$COORD_HANDOVER_FILE"
( kubectl() { return 1; }; coord_handover 2>&1; echo "rc=$?" )

# The watch. `$$` is this composed script's shell, as it is the pod shell in the pod.
alive() { if kill -0 "$1" 2>/dev/null; then echo alive; else echo gone; fi; }
echo "CASE the limit reaches a grandchild"
( sleep 60 & echo $! > "$T/grandchild"; wait ) &        # an arm: a subshell whose child is the model
_arm=$!
COORD_SESSION_LIMIT_S=1 COORD_SESSION_KILL_GRACE_S=1 coord_session_watch
_rc=0; { wait "$_arm" || _rc=$?; } 2>/dev/null; echo "arm rc=${_rc}"
sleep 0.3; echo "grandchild $(alive "$(cat "$T/grandchild")")"
wait "$CS_WATCH_PID" 2>/dev/null || true
echo "CASE a process that ignores TERM is killed"
( trap '' TERM; sleep 60 & echo $! > "$T/stubborn"; wait ) &
_arm=$!
COORD_SESSION_LIMIT_S=1 COORD_SESSION_KILL_GRACE_S=1 coord_session_watch
_rc=0; { wait "$_arm" || _rc=$?; } 2>/dev/null; echo "arm rc=${_rc}"
wait "$CS_WATCH_PID" 2>/dev/null || true
sleep 0.3; echo "grandchild $(alive "$(cat "$T/stubborn")")"
echo "CASE the arm dies on TERM over a model that ignores it, and the pod disarms as it does"
( ( trap '' TERM; sleep 60 ) & echo $! > "$T/slow"; wait ) &
_arm=$!
COORD_SESSION_LIMIT_S=1 COORD_SESSION_KILL_GRACE_S=1 coord_session_watch
_rc=0; { wait "$_arm" || _rc=$?; } 2>/dev/null; echo "arm rc=${_rc}"
coord_session_disarm
echo "model $(alive "$(cat "$T/slow")")"
echo "CASE a disarmed watch touches nothing"
( sleep 3 & echo $! > "$T/left"; wait ) &
_arm=$!
COORD_SESSION_LIMIT_S=1 COORD_SESSION_KILL_GRACE_S=1 coord_session_watch
coord_session_disarm
sleep 1.5; echo "grandchild $(alive "$(cat "$T/left")")"
_rc=0; { wait "$_arm" || _rc=$?; } 2>/dev/null; echo "arm rc=${_rc}"
rm -rf "$T"
echo "REACHED: end"
