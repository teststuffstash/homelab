#!/usr/bin/env bash
# uv-sync-retry — `uv sync "$@"`, run once more when it lost the shared-cache lock race
# (operator ruling 2026-12-21). Every python suite's CI `uv sync` goes through this:
# gateway/scripts/ci.sh and islands/{scan/scripts/suite.sh,launch,intake,retro}/scripts/ci.sh.
#
# Why: the ARC runners share one RWX uv cache (the `arc-uv-cache` Longhorn NFS PVC, mounted
# `local_lock=none`), and uv names a project's editable-build cache entry after the checkout path —
# the same on every runner. Two jobs on different nodes syncing within ~1 s contend for one
# `sdists-v9/editable/<hash>/.lock` over NFS; the loser gets `Input/output error (os error 5)` →
# `Failed to acquire lock on the distribution cache`, which uv treats as fatal. The holder is done
# in seconds, so ONE retry after a short sleep clears it. Any other failure fails at once.
#
# Usage: bash <repo>/scripts/uv-sync-retry.sh --frozen [--quiet …]   (the args go to `uv sync`)
# SYNC_RETRY_SLEEP overrides the 5 s pause (the self-test sets 0). Self-test: scripts/uv-sync-retry-test.sh.
set -uo pipefail

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

# The output stays visible (tee); the exit code is uv's, read from PIPESTATUS — never the tee's.
uv sync "$@" 2>&1 | tee "$log"
rc=${PIPESTATUS[0]}
[ "$rc" -eq 0 ] && exit 0

if grep -qE 'acquire lock|Input/output error' "$log"; then
  pause="${SYNC_RETRY_SLEEP:-5}"
  echo "uv-sync-retry: uv sync lost the shared uv-cache lock (exit $rc) — retrying once in ${pause}s"
  sleep "$pause"
  uv sync "$@"
  exit $?
fi
exit "$rc"
