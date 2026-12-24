# shellcheck shell=bash
# Test-side adapter: stands at `agents/agent-session.sh` in the pod-setup families' comparison's throwaway copy of
# the replay harness. Its four clauses (`nix-registry-env`, `python-profile-env`, `context-repos-prelude`,
# `claude-session-ref`) each hand the launcher variables the fixture set to `pod-setup-adapter.py`, which answers
# with `pod_setup.py` the variable the fixture's own post part prints: NIX_ENV, PYTHON_ENV, CTX_PRELUDE, CLAUDE_ENV.
# It decides nothing itself. (A clause runs self-contained, so each call is written out.)
# >>>REPLAY:nix-registry-env>>>
_ps_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-setup-adapter.py" nix "$_ps_out"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_ps_out"; rm -f "$_ps_out"
# <<<REPLAY:nix-registry-env<<<
# >>>REPLAY:python-profile-env>>>
_ps_out="$(mktemp)"; _ps_set=()
if [ -n "${AGENT_PYPI_CACHE_URL+x}" ]; then _ps_set+=("AGENT_PYPI_CACHE_URL=$AGENT_PYPI_CACHE_URL"); fi
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-setup-adapter.py" python "$_ps_out" "${EGRESS_PROFILE:--}" "${_ps_set[@]}"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_ps_out"; rm -f "$_ps_out"
# <<<REPLAY:python-profile-env<<<
# >>>REPLAY:context-repos-prelude>>>
_ps_out="$(mktemp)"
# shellcheck disable=SC2086  # the fixture's list is words by design
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-setup-adapter.py" context "$_ps_out" ${CONTEXT_REPOS:-}
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_ps_out"; rm -f "$_ps_out"
# <<<REPLAY:context-repos-prelude<<<
# >>>REPLAY:claude-session-ref>>>
_ps_out="$(mktemp)"
"${LAUNCH_PYTHON:-python3}" "${LAUNCH_COMPARE_DIR:?LAUNCH_COMPARE_DIR names islands/launch/tests/compare}/pod-setup-adapter.py" claude "$_ps_out" "${PROJECT:-}" "${STACK_LABEL:-}"
# shellcheck disable=SC1090  # the adapter's own mktemp output
. "$_ps_out"; rm -f "$_ps_out"
# <<<REPLAY:claude-session-ref<<<
