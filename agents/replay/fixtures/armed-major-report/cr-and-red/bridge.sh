# ── bridge ── the per-repo loop variables the armed-major report reads. Every name is a SCAN
# variable set earlier in the per-repo loop (`slug`, `repo`, `prsjson`, `orphans`), never a harness
# invention. `prsjson` is the `gh pr list` payload the scan already holds, so it arrives as a
# recorded world file rather than a stubbed call.
slug="$IN_SLUG"
repo="$IN_REPO"
prsjson="$(cat "$REPLAY_WORLD/gh/pr-list.json")"
orphans=""
units=""
