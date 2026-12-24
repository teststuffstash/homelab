# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the `context-prefetch` families' comparison's
# throwaway copy of the replay harness. Its `REPLAY:context-prefetch` clause is the old launcher's own reads of
# the bundle (the issue, the PR, the reviews, the failing checks — the text between the clause's opening and its
# "Write the bundle to a ConfigMap" comment, spliced in by the test from `agents/agent-session.sh`, in place of the
# marker line below) followed by what is written here: the bundle's variables are handed to
# `bundle-run-adapter.py`, which makes the ConfigMap, clears a stale one and falls back with `bundle_run.py`
# over the harness's `kubectl`, and writes `PF_CONTEXT_PRELUDE` as a shell assignment. The prelude is put in front
# of RUN_CMD as the old clause does. It decides nothing itself; the bundle's reads are compared by their own rows.
# >>>REPLAY:context-prefetch>>>
    if command -v gh >/dev/null 2>&1; then
# @@OLD-READS@@
      _bc_out="$(mktemp)"; _bc_rc=0
      "${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/bundle-run-adapter.py" \
        "$_bc_out" "$NS" "$POD" "$PF_INDEX" "$PF_ISSUE_MD" "${PF_PR_MD:-}" "${PF_REVIEWS_MD:-}" "${PF_ARB_MD:-}" "${PF_CI_FAILURE_MD:-}" || _bc_rc=$?
      # shellcheck disable=SC1090  # the adapter's own mktemp output
      . "$_bc_out"; rm -f "$_bc_out"
      [ "$_bc_rc" -eq 0 ] || exit "$_bc_rc"
      if [ -n "${RUN_CMD:-}" ]; then
        RUN_CMD="${PF_CONTEXT_PRELUDE}${RUN_CMD}"
      fi
      echo "→ context pre-fetch: issue #${PF_ISSUE} + comments materialized (homelab#1175, #1205)"
    fi
# <<<REPLAY:context-prefetch<<<
