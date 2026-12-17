# ── bridge (family-shared) ── seams only. A PATH-shim agent-codex that RECORDS its argv and the three
# env vars review_codex hands it (WORKDIR, RUN_LOG, CODEX_MCP_URL) to $STUB_REC, prints a banner line
# plus one JSON line on stdout (review_codex must keep `^{` lines off the pod log), writes a codex
# event stream to $RUN_LOG and exits $STUB_CODEX_RC. The clause runs from a non-git temp dir, so
# WORKDIR resolves to the pod's /work/repo fallback rather than whatever checkout runs the harness.
_stubdir="$(mktemp -d)"
export STUB_REC="$_stubdir/agent-codex.rec" STUB_CODEX_RC=0
cat > "$_stubdir/agent-codex" <<'STUB'
#!/usr/bin/env bash
{ echo "CALL agent-codex argc=$#"
  i=0; for a in "$@"; do i=$((i + 1)); printf 'ARG%d %s\n' "$i" "$a"; done
  echo "ENV WORKDIR=${WORKDIR-<unset>}"
  echo "ENV RUN_LOG=${RUN_LOG-<unset>}"
  echo "ENV CODEX_MCP_URL=${CODEX_MCP_URL-<unset>}"; } > "$STUB_REC"
echo "→ agent-codex: provider block rendered (stub)"
echo '{"type":"thread.started","thread_id":"stub-thread"}'
printf '%s\n' '{"type":"thread.started","thread_id":"stub-thread"}' \
  '{"type":"item.completed","item":{"id":"item_0","type":"agent_message","text":"stub verdict"}}' \
  '{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":40,"output_tokens":7,"reasoning_output_tokens":3}}' > "$RUN_LOG"
exit "$STUB_CODEX_RC"
STUB
chmod +x "$_stubdir/agent-codex"
PATH="$_stubdir:$PATH"
cd "$(mktemp -d)"
PR_NUMBER=42 REPO_SLUG=teststuffstash/demo MODEL=gpt-6.1-sol MCP_FLAG='' SYSFILE=''
