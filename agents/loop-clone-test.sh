#!/usr/bin/env bash
# The bounded homelab clone of the agent-loop workflows (canonical copy: submit-coordinate-perstack
# in agents/coordinator/coordinate-argo.yaml). The scripts live inline in Argo manifests, before any
# checkout exists, so there is nothing to source: this test keeps the copies one text and RUNS it —
# lifted from the manifest, real git, against a server that accepts and never answers.
# Run bare or as the `loop-clone` replay suite. Only the durations are shortened (60 s / 120 s here
# would make the suite take minutes).
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
T="$(mktemp -d)"; SRV=""
trap '[ -z "$SRV" ] || kill "$SRV" 2>/dev/null; rm -rf "$T"' EXIT
FAIL=0
ok()  { printf '  ok   %s\n' "$1"; }
bad() { printf '  FAIL %s\n' "$1"; FAIL=1; }

COMP=argocd/resources/agentstack/composition.yaml
CANON=agents/coordinator/coordinate-argo.yaml
# the three lines, indentation and the site's own failure tail (after the retry's closing brace) cut
snippets() {
  sed -nE -e 's/^ +(export GIT_HTTP_LOW_SPEED_LIMIT=.*)$/\1/p' -e 's/^ +(_clone\(\) .*)$/\1/p' \
    -e 's/^ +(_clone \|\| \{[^}]*\}).*$/\1/p' "$1"
}

# ── every site carries it: <manifest>:<copies>. A manifest with a loop mutex must be listed, unless a PR
# cannot edit it (pin-only GUARDED). island-rules-digest walks history, so its clone is blobless
# instead of shallow — the one difference allowed. ──
SITES="coordinate:2 review:2 update-pr:1 automerge-stamp:1 specs-review:2 fix-debounce:1 retro:3 island-intake:2 deep-dig:1 responder:1 island-rules-digest:1"
eval "$(grep -m1 '^GUARDED=' scripts/pin-only-lint.sh)"
snippets "$CANON" | sed -n 1,3p > "$T/canon"
[ "$(wc -l < "$T/canon")" -eq 3 ] && ok "canonical copy found" || bad "no canonical three-line copy in $CANON"
check() { # <manifest> <copies>
  snippets "$1" > "$T/got"
  case "$1" in */island-rules-digest-argo.yaml) sed -i 's/--filter=blob:none/--depth 1/' "$T/got";; esac
  for _ in $(seq "$2"); do cat "$T/canon"; done > "$T/want"
  if cmp -s "$T/got" "$T/want"; then ok "$1: $2 identical"; else bad "$1: not exactly $2 copies of the canonical clone"; fi
}
for s in $SITES; do check "agents/coordinator/${s%:*}-argo.yaml" "${s#*:}"; done
check "$COMP" 3
for f in $(grep -lE '^ +mutexes:' agents/coordinator/*-argo.yaml); do
  if grep -qE "^($GUARDED)$" <<< "$f"; then continue; fi
  b="${f##*/}"
  case " $SITES " in *" ${b%-argo.yaml}:"*) ;; *) bad "$f holds a loop mutex but is not in SITES";; esac
done

# ── behaviour ──
git init -q -b master "$T/src" && echo hi > "$T/src/file" && git -C "$T/src" add file \
  && git -C "$T/src" -c user.name=t -c user.email=t@example.invalid commit -q -m one
python3 -c '
import socket, sys
s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(16)
open(sys.argv[1], "w").write(str(s.getsockname()[1])); held = []
while True: held.append(s.accept())
' "$T/port" & SRV=$!
for _ in $(seq 300); do [ -s "$T/port" ] && break; sleep 0.1; done
[ -s "$T/port" ] || { echo "FAIL the stalling server did not start"; exit 1; }

# git shim: real git; attempts 1..$STALLS go to the stalling server, later ones to the good repo
mkdir "$T/bin"; REAL_GIT="$(command -v git)"
cat > "$T/bin/git" <<EOF
#!/usr/bin/env bash
n=\$(( \$(cat "$T/n" 2>/dev/null || echo 0) + 1 )); echo "\$n" > "$T/n"
if [ "\$n" -le "\$STALLS" ]; then base="http://127.0.0.1:$(cat "$T/port")/"; else base="file://$T/gh/"; fi
exec "$REAL_GIT" -c "url.\$base.insteadOf=https://github.com/" "\$@"
EOF
chmod +x "$T/bin/git"; mkdir -p "$T/gh/teststuffstash"; ln -s "$T/src" "$T/gh/teststuffstash/homelab.git"

# $1 = seconds for low-speed, $2 = seconds for timeout, $3 = stalled attempts
run() {
  rm -rf "$T/work" "$T/n"; mkdir -p "$T/work/homelab"; echo partial > "$T/work/homelab/leftover"
  { echo 'set -e; _ah="http.extraHeader="'
    sed -e "s#/work/homelab#$T/work/homelab#g" -e "s/SPEED_TIME=60/SPEED_TIME=$1/" -e "s/-k 5 120/-k 5 $2/" "$T/canon"
    echo 'echo REACHED'; } > "$T/run.sh"
  STALLS="$3" PATH="$T/bin:$PATH" NO_PROXY=127.0.0.1 no_proxy=127.0.0.1 timeout 60 bash "$T/run.sh" > "$T/out" 2>&1; RC=$?
}
clean() { [ -f "$T/work/homelab/file" ] && [ ! -e "$T/work/homelab/leftover" ]; }
expect() { if eval "$2"; then ok "$1"; else bad "$1 (rc=$RC, attempts=$(cat "$T/n"))"; sed 's/^/       /' "$T/out"; fi; }
run 1 20 0; expect "healthy: one attempt, clean clone" '[ $RC -eq 0 ] && clean && [ "$(cat "$T/n")" = 1 ]'
run 1 20 1; expect "one stall: the low-speed bound ends it, the retry succeeds" '[ $RC -eq 0 ] && clean && [ "$(cat "$T/n")" = 2 ] && grep -q "too slow" "$T/out"'
# the retry is a real clone under the same bound: 1 s was too short on a loaded machine
run 50 8 1; expect "one stall: timeout alone ends it too" '[ $RC -eq 0 ] && clean && [ "$(cat "$T/n")" = 2 ]'
run 1 20 9; expect "two stalls: exits non-zero after exactly two attempts, script stops" '[ $RC -ne 0 ] && [ $RC -ne 124 ] && [ "$(cat "$T/n")" = 2 ] && ! grep -q REACHED "$T/out"'
exit "$FAIL"
