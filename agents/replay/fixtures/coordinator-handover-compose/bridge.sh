# ── bridge ── the launcher variables the two blocks read; the row picks the dispatch.
ITEM=""; DETACH=""; LAUNCH=""
RUNNER='coord_gw_claude; RC=$?; upload_transcripts'
case "${ROW:-}" in
  item)          ITEM="repo=homelab item=issue-2700 clause=queued-dispatch"; DETACH=1 ;;
  launch)        ITEM="repo=homelab item=pr-2700 clause=noop-rerun"; DETACH=1; LAUNCH="homelab --task pr-2700 --round 2"
                 RUNNER='bash /work/homelab/agents/agent-session.sh homelab --task pr-2700 --round 2; RC=$?' ;;
  janitor)       DETACH=1 ;;
esac
