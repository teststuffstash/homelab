# ── bridge ── the block reads the harvest's clone (`$HL`), the report PR's URL and the report files
# the step committed; rows set the cells that reported and the publish command's exit code.
HL=/work/homelab
REPORT_DIR="${REPORT_DIR:-docs/agents/retros}"
REPORT_PR="${REPORT_PR:-https://github.com/teststuffstash/homelab/pull/4720}"
cd "$(mktemp -d)" && mkdir -p "$REPORT_DIR"
# An older run's report stands in the same directory: it is never republished.
: > "$REPORT_DIR/2026-12-14-${SERIES}-r1-opus.md"
for c in ${CELLS//,/ }; do : > "$REPORT_DIR/${DATE}-${SERIES}-${RUN}-${c}.md"; done

# ── command seams ── record what publishes: the island's entry point, or python3 (the old script).
bash() { printf 'CALL bash %s\n' "$*" >> "$REPLAY_ACTIONS"; return "${PUBLISH_RC:-0}"; }
python3() { printf 'CALL python3 %s\n' "$*" >> "$REPLAY_ACTIONS"; return "${PUBLISH_RC:-0}"; }
set -e
