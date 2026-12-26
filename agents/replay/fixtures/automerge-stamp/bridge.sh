# bridge — run the REAL stamp script against the stubbed world. Invoked by path (nothing copied,
# so nothing can drift), repo pinned to the fixture universe.
bash "$REPLAY_ROOT/agents/automerge-stamp.sh" teststuffstash/testrepo
