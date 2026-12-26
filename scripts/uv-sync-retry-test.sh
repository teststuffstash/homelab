#!/usr/bin/env bash
# uv-sync-retry-test — drives the REAL scripts/uv-sync-retry.sh against a stub `uv` on PATH.
# `bash scripts/uv-sync-retry-test.sh` (diff-ci row `-- bash scripts/uv-sync-retry-test.sh`).
#
# The stub plays a script of outcomes, one per call (a line of $T/plan: `lock`, `eio`, `other`
# or `ok`), records each call's argv in $T/calls and exits as the outcome says. Every expected
# value below is derived FROM the helper's contract (its header): retry exactly once, and only
# when the failed run's output names `acquire lock` or `Input/output error`; anything else fails
# at once with uv's own exit code; args pass through unchanged to every call.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
HELPER="$HERE/uv-sync-retry.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin"
cat >"$T/bin/uv" <<'EOF'
#!/usr/bin/env bash
# One outcome per call, consumed from the top of $T/plan.
n=$(( $(wc -l <"$STUB_DIR/calls") + 1 ))
printf '%s\n' "$*" >>"$STUB_DIR/calls"
case "$(sed -n "${n}p" "$STUB_DIR/plan")" in
  ok)    echo "Resolved 12 packages"; exit 0 ;;
  # the 2026-12-21 scan-island log, verbatim shape (uv 0.12.22)
  lock)  cat >&2 <<'ERR'
error: Failed to build `scan-island @ file:///home/runner/_work/homelab/homelab/islands/scan`
  cause: Failed to acquire lock on the distribution cache
  cause: Could not acquire lock
  cause: failed to lock `/uv-cache/sdists-v9/editable/43dc1c739bccb5a6/.lock`: Input/output error (os error 5)
ERR
         exit 2 ;;
  # the bare errno line alone (a lock failure worded without "acquire lock")
  eio)   echo "error: failed to open file \`/uv-cache/x/.lock\`: Input/output error (os error 5)" >&2; exit 2 ;;
  other) echo "error: The lockfile at \`uv.lock\` needs to be updated, but \`--frozen\` was provided." >&2; exit 3 ;;
  *)     echo "stub uv: no outcome planned for call $n" >&2; exit 99 ;;
esac
EOF
chmod +x "$T/bin/uv"
export PATH="$T/bin:$PATH" STUB_DIR="$T" SYNC_RETRY_SLEEP=0

fails=0
# case_ <name> <expected exit> <expected calls> <expect retry line: yes|no> <plan outcomes…>
case_() {
  local name="$1" want_rc="$2" want_calls="$3" want_retry="$4"; shift 4
  printf '%s\n' "$@" >"$T/plan"; : >"$T/calls"
  local out rc
  out="$(bash "$HELPER" --frozen --quiet 2>&1)"; rc=$?
  local calls; calls=$(wc -l <"$T/calls")
  local retried=no; grep -q '^uv-sync-retry: .*retrying once' <<<"$out" && retried=yes
  local bad=""
  [ "$rc" = "$want_rc" ] || bad+=" exit=$rc(want $want_rc)"
  [ "$calls" = "$want_calls" ] || bad+=" calls=$calls(want $want_calls)"
  [ "$retried" = "$want_retry" ] || bad+=" retry-line=$retried(want $want_retry)"
  # args pass through unchanged on every call (the stub records uv's argv: `sync` + the helper's args)
  grep -qvx -- 'sync --frozen --quiet' "$T/calls" && bad+=" argv=$(tr '\n' '|' <"$T/calls")"
  # the failed run's output is shown, never swallowed: a planned failure's message reaches the log
  case " $* " in *" lock "*) grep -q 'Failed to acquire lock' <<<"$out" || bad+=" lock-output-hidden" ;; esac
  case " $* " in *" other "*) grep -q 'needs to be updated' <<<"$out" || bad+=" other-output-hidden" ;; esac
  if [ -n "$bad" ]; then echo "FAIL $name:$bad"; printf '%s\n' "$out" | sed 's/^/    | /'; fails=$((fails + 1))
  else echo "ok   $name"; fi
}

# clean sync → one call, uv's 0, no retry
case_ clean-sync               0 1 no  ok
# the lock race, holder done before the retry → second call succeeds: 2 calls, exit 0
case_ lock-then-ok             0 2 yes lock ok
# a lock failure that names only the errno → same retry
case_ eio-then-ok              0 2 yes eio ok
# an unrelated failure → no retry: 1 call, uv's own exit (3)
case_ unrelated-fails-at-once  3 1 no  other
# the race lost twice → exactly ONE retry: 2 calls, the retry's exit (2)
case_ lock-twice-retries-once  2 2 yes lock lock
# the retry hits a different error → that error's exit (3), no third call
case_ lock-then-other          3 2 yes lock other

if [ "$fails" -ne 0 ]; then echo "uv-sync-retry-test: $fails case(s) FAILED"; exit 1; fi
echo "uv-sync-retry-test: all cases passed"
