# ── bridge ── the per-repo loop variables the merge-conflict clause reads. Every name is a SCAN
# variable set earlier in the per-repo loop (`slug`, `repo`, `prsjson`, `orphans`, `units`), never
# a harness invention. `cr_le_prs` is deliberately NOT set: in the scan the changes-requested clause
# may or may not have filled the per-repo lastEditedAt cache, and the merge-conflict clause must
# fill it itself when it is empty (the `api graphql` CALL below is that read).
slug="$IN_SLUG"
repo="$IN_REPO"
prsjson="$(cat "$REPLAY_WORLD/gh/pr-list.json")"
# The scan sources agents/pr-last-edited.sh at its top (the body-edit leg of reviewable_again).
. "$REPLAY_ROOT/agents/pr-last-edited.sh"
orphans=""
units=""
item_class_push() { :; }
