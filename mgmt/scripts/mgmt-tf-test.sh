#!/usr/bin/env bash
# mgmt-tf-test — fixture test of mgmt-tf.sh's remote lock span and session guard (the 2026-12-22
# orphaned-provider sighting: a dropped client left a tofu provider holding the box loops' flock).
# The REAL mgmt-tf.sh runs end to end: `ssh` is a stub that plays sshd (it runs the session command
# as its child, like sshd's session process, without a pty — the case nothing signals), `tofu` is a
# stub, the box roots point into a temp dir (MGMT_TF_VAR / MGMT_TF_HL), and the apply clone's
# origin is a throwaway bare repo. Every stub that runs inside the lock span records whether the
# loops' lock is held at that moment (a second open of the lock file, `flock -n`, from OUTSIDE the
# holder's open file description — so it sees the lock exactly as the box's loops would).
# No box, no network.   devbox run mgmt-policy-test   (or: bash mgmt/scripts/mgmt-tf-test.sh)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)"
cleanup() {  # nothing a failed case started may outlive the test
  [ -f "$T/all.pids" ] && while read -r p; do kill -KILL "$p" 2>/dev/null; done <"$T/all.pids"
  rm -rf "$T"
}
trap cleanup EXIT
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
pass=0; fail=0
eq() {  # <name> <want> <got>
  if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1"
  else fail=$((fail+1)); echo "FAIL $1 — want [$2]"; echo "                 got  [$3]"; fi
}

# ── the box: roots, env file, the apply clone (origin = a bare fixture repo) ──────────────────────
V="$T/var"; HL="$T/hl"; LOCK="$V/sentinel/.lock"
mkdir -p "$V/sentinel" "$V/apply" "$HL/mgmt/scripts" "$T/bin" "$T/client" "$T/cred/homelab-pve-ssh" \
  "$T/cred/homelab-mgmt/extra-files/etc/ssh"
: >"$V/env"
git -C "$T" init -q -b master seed && mkdir -p "$T/seed/tofu" && echo x >"$T/seed/tofu/main.tf"
git -C "$T/seed" add -A && git -C "$T/seed" commit -q -m seed
git clone -q --bare "$T/seed" "$T/origin.git"
git clone -q "$T/origin.git" "$V/apply/homelab"
SHA="$(git -C "$T/origin.git" rev-parse master)"
export LOCK T MGMT_TF_VAR="$V" MGMT_TF_HL="$HL" MGMT_TF_GRACE=2
# held|free — what a box loop's `flock -w` would meet right now
cat >"$T/lockstate" <<'EOF'
#!/usr/bin/env bash
flock -n -E 99 "$LOCK" true; case $? in 0) echo free ;; 99) echo held ;; *) echo error ;; esac
EOF
chmod +x "$T/lockstate"

# ── stubs ────────────────────────────────────────────────────────────────────────────────────────
# ssh: plays sshd — the session command runs as its CHILD (stdin passed), the stub's own pid is the
# "connection" a test kills
cat >"$T/bin/ssh" <<'EOF'
#!/usr/bin/env bash
echo $$ >"$T/ssh.pid"
cmd="${*: -1}"
bash -c "$cmd" <&0 &
echo $! >"$T/guard.pid"; echo $! >>"$T/all.pids"
wait $!
EOF
# tofu: init/show answer; plan/apply record the lock state and (plan) write the -out file.
# TOFU_HANG=1: the 2026-12-22 shape — start a "provider" that inherits fd 9 and ignores INT (as
# go-plugin servers do: the host tofu stops them) and TERM (so only the sweep's KILL ends it), then
# hang until INTERRUPTED, which (like tofu's graceful interrupt) is recorded and exits 1
cat >"$T/bin/tofu" <<'EOF'
#!/usr/bin/env bash
shift   # -chdir=tofu
case "$1" in
  init) exit 0 ;;
  show) [ "${2:-}" = -json ] && echo '{"resource_changes":[{"address":"a.b","type":"t","change":{"actions":["update"]}}]}'
        exit 0 ;;
esac
echo "$1 $("$T/lockstate")" >>"$T/tofu.lock"
for a in "$@"; do case "$a" in -out=*) : >"${a#-out=}" ;; esac; done
if [ "${TOFU_HANG:-0}" = 1 ]; then
  bash -c 'trap "" INT TERM; while :; do sleep 1; done' &
  echo $! >"$T/provider.pid"; echo $$ >"$T/tofu.pid"; printf '%s\n' $! $$ >>"$T/all.pids"
  trap 'echo interrupted >>"$T/tofu.lock"; exit 1' INT
  : >"$T/hang.ready"
  sleep 300 & wait $!
fi
exit 0
EOF
# git: the stamp's tip check (`git rev-parse origin/master`, the stamp condition) records the lock
# state at that exact point, then runs the real git
REALGIT="$(command -v git)"
cat >"$T/bin/git" <<EOF
#!/usr/bin/env bash
[ "\$*" = "rev-parse origin/master" ] && echo "stamp \$("\$T/lockstate")" >>"\$T/tofu.lock"
exec "$REALGIT" "\$@"
EOF
printf '#!/usr/bin/env bash\necho box\n' >"$T/bin/hostname"
chmod +x "$T/bin/"*
echo 'mgmt_tree_path() { return 1; }' >"$HL/mgmt/scripts/mgmt-tools.sh"
printf '#!/usr/bin/env bash\necho "snapshot $("$T/lockstate")" >>"$T/tofu.lock"\n' >"$HL/mgmt/scripts/mgmt-state-snapshot.sh"
chmod +x "$HL/mgmt/scripts/mgmt-state-snapshot.sh"
echo 'mgmt_refresh_talosconfig() { echo "talosconfig $("$T/lockstate")" >>"$T/tofu.lock"; }' >"$HL/mgmt/scripts/mgmt-lib.sh"
# the client: the real script, beside a stub state pull (the jail half — not under test)
cp "$HERE/mgmt-tf.sh" "$T/client/mgmt-tf.sh"
printf '#!/usr/bin/env bash\nexit 0\n' >"$T/client/mgmt-state-pull.sh"
echo "ssh-ed25519 AAAAfixture box" >"$T/cred/homelab-mgmt/extra-files/etc/ssh/ssh_host_ed25519_key.pub"
export PATH="$T/bin:$PATH" CLAUDE_CRED_DIR="$T/cred" MGMT_HOST=box
client() { timeout 60 bash "$T/client/mgmt-tf.sh" "$@"; }
alive() { local p; p="$(cat "$1" 2>/dev/null)" && [ -n "$p" ] && kill -0 "$p" 2>/dev/null && echo alive || echo gone; }
waitfree() {  # seconds until the lock is free (max $1), or "timeout"
  local i=0; while [ "$i" -le "$1" ]; do [ "$("$T/lockstate")" = free ] && { echo "$i"; return; }; sleep 1; i=$((i+1)); done
  echo timeout
}

# 1. a normal plan: tofu runs under the lock; the plan id comes back; the lock is free afterwards
rm -f "$T/tofu.lock"
out="$(client plan 2>&1 </dev/null)"; rc=$?
eq plan-rc 0 "$rc"
PID="$(printf '%s\n' "$out" | sed -n 's/.*plan id \([^ ]*\) .*/\1/p')"
eq plan-id-is-this-sha "${SHA:0:7}" "${PID##*-}"
eq plan-lock-span "plan held" "$(cat "$T/tofu.lock")"
eq plan-lock-released free "$("$T/lockstate")"

# 2. a FULL apply of that plan, confirmed on STDIN (no MGMT_YES): the y/N prompt reads through the
#    guard; tofu, the snapshot, the talosconfig refresh and the stamp's tip check all run inside ONE
#    lock span (mgmt-tf.sh: "ONE lock span for tofu AND the stamp"); the stamp = the plan's sha
#    (planned from origin/master, unscoped, still the tip); the lock is free once the client returns
rm -f "$T/tofu.lock"
out="$(echo y | client apply "$PID" 2>&1)"; rc=$?
eq apply-rc 0 "$rc"
eq apply-lock-span "apply held
snapshot held
talosconfig held
stamp held" "$(cat "$T/tofu.lock")"
eq apply-stamped "$SHA" "$(cat "$V/apply/applied-rev" 2>/dev/null)"
eq apply-lock-released free "$("$T/lockstate")"

# 3. the prompt answered "n": aborted, rc 1 crosses the hop, tofu never ran
rm -f "$T/tofu.lock"
out="$(echo n | client apply "$PID" 2>&1)"; rc=$?
eq abort-rc 1 "$rc"
eq abort-said "yes" "$(printf '%s\n' "$out" | grep -q 'mgmt-tf: aborted' && echo yes)"
eq abort-no-tofu "" "$(cat "$T/tofu.lock" 2>/dev/null)"

# 4. the remote script's own exit code crosses the guard: an unknown plan id is rc 2
client apply nosuchplan >/dev/null 2>&1 </dev/null; eq unknown-plan-rc 2 "$?"

# 5. summary: stdout passes through the guard (one MGMT_SUMMARY line; -T, no lock)
got="$(client summary "$PID" 2>/dev/null </dev/null | sed -n 's/^MGMT_SUMMARY //p' | jq -c '[.plan_id, .changes[0].address]')"
eq summary-stdout "[\"$PID\",\"a.b\"]" "$got"

# 6. THE SIGHTING: the client is killed mid-plan (no pty, so nothing signals the remote side). The
#    "connection" (the ssh stub) and the client die by SIGKILL while tofu hangs inside the lock span
#    with an INT/TERM-ignoring provider holding fd 9. Want (mgmt-tf.sh, the session guard): the
#    watchdog sees the session gone (≤1 s) → INT to the group → tofu takes its graceful interrupt
#    and the script (the leader) ends → the provider, left over, gets TERM, MGMT_TF_GRACE=2 s, KILL
#    — so the lock is free within 1 + 2 + slack ≤ 8 s, and neither tofu nor the provider survives.
rm -f "$T/tofu.lock" "$T/hang.ready" "$T"/{tofu,provider,ssh,guard}.pid
TOFU_HANG=1 bash "$T/client/mgmt-tf.sh" plan </dev/null >/dev/null 2>&1 & cpid=$!
for _ in $(seq 100); do [ -f "$T/hang.ready" ] && break; sleep 0.1; done
eq kill-hang-reached yes "$([ -f "$T/hang.ready" ] && echo yes)"
eq kill-control-lock-held held "$("$T/lockstate")"      # positive control: the probe sees a held lock
kill -KILL "$cpid" "$(cat "$T/ssh.pid")" 2>/dev/null; wait "$cpid" 2>/dev/null
w="$(waitfree 8)"
eq kill-lock-released-within-8s yes "$([ "$w" != timeout ] && echo yes)"
eq kill-tofu-gone gone "$(alive "$T/tofu.pid")"
eq kill-provider-gone gone "$(alive "$T/provider.pid")"
eq kill-guard-gone gone "$(alive "$T/guard.pid")"
eq kill-tofu-interrupted-gracefully "plan held
interrupted" "$(cat "$T/tofu.lock")"

# 7. the pty shape: sshd HUPs the session's command when the connection drops. HUP to the guard →
#    the same path: tofu interrupted gracefully, the lock free within the grace, no survivor; the
#    script's own exit code (tofu's interrupted exit 1) is still what the client returns.
#    (Case 6's leftovers are killed first, so a failure there cannot fail this case too.)
[ -f "$T/all.pids" ] && while read -r p; do kill -KILL "$p" 2>/dev/null; done <"$T/all.pids"
rm -f "$T/tofu.lock" "$T/hang.ready" "$T"/{tofu,provider,ssh,guard}.pid
TOFU_HANG=1 bash "$T/client/mgmt-tf.sh" plan </dev/null >/dev/null 2>&1 & cpid=$!
for _ in $(seq 100); do [ -f "$T/hang.ready" ] && break; sleep 0.1; done
eq hup-control-lock-held held "$("$T/lockstate")"
kill -HUP "$(cat "$T/guard.pid")"
w="$(waitfree 8)"
eq hup-lock-released-within-8s yes "$([ "$w" != timeout ] && echo yes)"
eq hup-tofu-gone gone "$(alive "$T/tofu.pid")"
eq hup-provider-gone gone "$(alive "$T/provider.pid")"
eq hup-tofu-interrupted-gracefully "plan held
interrupted" "$(cat "$T/tofu.lock")"
for _ in $(seq 100); do kill -0 "$cpid" 2>/dev/null || break; sleep 0.1; done
kill -KILL "$cpid" 2>/dev/null; wait "$cpid"; eq hup-client-rc 1 "$?"

echo "mgmt-tf-test: $pass passed, $fail failed"
[ "$fail" = 0 ]
