# ── observation point ── not launcher code.
echo "CASE outside a detached item pod"
_rc=0; COORD_HANDOVER_DIR="" coord_launch homelab --task issue-2700 2>&1 || _rc=$?; echo "rc=${_rc}"

echo "CASE the launcher refuses while the session watches"
fresh refuse
_rc=0; coord_launch homelab --task issue-2700 --round 1 --recipe "/work/a b;c*.yaml" 2>&1 || _rc=$?; echo "rc=${_rc}"
if coord_launch_riding; then echo "riding=yes"; else echo "riding=no"; fi
_rc=0; coord_launch homelab --task issue-2700 2>&1 || _rc=$?; echo "a second launch: rc=${_rc}"
coord_handover_end; echo "end rc=$?"

echo "CASE the worker pod exists: the session is released, the launcher lives on"
fresh ride
_rc=0; coord_launch homelab --task issue-2700 --round 1 2>&1 || _rc=$?; echo "rc=${_rc}"
if coord_launch_riding; then echo "riding=yes"; else echo "riding=no"; fi
coord_handover_end 2>&1; echo "end rc=$? rc-file=$(cat "$T/h/rc")"

echo "CASE no worker pod within the watch: released all the same"
fresh slow
_rc=0; COORD_HANDOVER_WATCH_S=1 coord_launch homelab --task issue-2700 2>&1 || _rc=$?; echo "rc=${_rc}"
( STUB_LABEL_FAILS=1; coord_handover_end 2>&1; echo "end rc=$?" )
wait "$CS_SUP_PID" 2>/dev/null || true

echo "CASE nothing handed over"
fresh refuse
if coord_launch_riding; then echo "riding=yes"; else echo "riding=no"; fi
coord_handover_end; echo "end rc=$?"

# The watch. `$$` is this composed script's shell, as it is the pod shell in the pod.
alive() { if kill -0 "$1" 2>/dev/null; then echo alive; else echo gone; fi; }
unset CS_SUP_PID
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
echo "CASE the limit leaves the supervisor's launcher alone"
fresh slow
STUB_RIDE_S=4 coord_launch homelab >/dev/null 2>&1 &     # no --task: it only watches; a session's child
_sess=$!
sleep 0.6
COORD_SESSION_LIMIT_S=1 COORD_SESSION_KILL_GRACE_S=1 coord_session_watch
_rc=0; { wait "$_sess" || _rc=$?; } 2>/dev/null; echo "the session's watcher rc=${_rc}"
coord_session_disarm
echo "supervisor $(alive "$CS_SUP_PID")"
coord_handover_end >/dev/null 2>&1; echo "launcher rc-file=$(cat "$T/h/rc")"
echo "CASE a disarmed watch touches nothing"
unset CS_SUP_PID
( sleep 3 & echo $! > "$T/left"; wait ) &
_arm=$!
COORD_SESSION_LIMIT_S=1 COORD_SESSION_KILL_GRACE_S=1 coord_session_watch
coord_session_disarm
sleep 1.5; echo "grandchild $(alive "$(cat "$T/left")")"
_rc=0; { wait "$_arm" || _rc=$?; } 2>/dev/null; echo "arm rc=${_rc}"
rm -rf "$T"
echo "REACHED: end"
