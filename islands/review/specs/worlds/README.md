# worlds/ — the named states the review island's rows run in

A **world** is a named state: expected behaviour is a function of (system, world). Here it is a
directory of **recorded** GitHub answers, one file per read, byte for byte as `gh` printed them: JSON
reads as `.json`, a diff as `.diff`. Its `provenance.json` names the repository, the recorder and, for
every answer file, the exact argv, the time of the read and the file's SHA-256.

The recorder is [`scripts/record_world.py`](../../scripts/record_world.py); its header holds the
command. It reads the repository's visibility first (that answer is not stored), records public
repositories only, and writes nothing when a read fails, an answer is not what its kind should be,
a list fills its page, an answer holds a GitHub token, or the world already exists.

## Rules for using a world

- A world is re-recorded, never edited by hand.
- A read the world does not hold fails the case.
- A row's state is the recorded answer with values changed, or with a list element added that is a
  copy of a recorded element of the same list; an empty list may take copies from the same list of
  the world's other pull request.
- In a text answer an override changes characters inside recorded lines, and adds or removes no line.
- Only a row's `fault` takes an answer or a field away.

## The worlds

### `own-verdict`

Two pull requests of `teststuffstash/homelab`, recorded on 2027-01-02.

| Pull request | Reads it holds |
|---|---|
| #4673, #4687 | `gh pr view … --json baseRefName,commits,reviews` (`pr-view.<n>.json`) |
| #4673, #4687 | the REST commit list (`pulls.<n>.commits.json`) |
| #4673, #4687 | the body's edit times, GraphQL `userContentEdits` (`graphql.user-content-edits.<n>.json`) |
| #4687 | the diff of `master...<oid>` for the three commits below (`compare.master...<oid>.diff`) |

**#4687** (closed, never merged) has one commit, `c3622af9882c3429bbdd7f4cddf133ecbf25ef2f`, made
2026-12-20T16:41:37Z. `homelab-reviewer` gave it three CHANGES_REQUESTED, each on a different commit:

| Submitted | On commit |
|---|---|
| 2026-12-19T11:27:53Z | `fd3da0d0f70ecfb37f47735c3a41c02f8671f4ff` |
| 2026-12-20T11:38:22Z | `1d860ca4c2f49ccf3c55ba55e4634556c9507333` |
| 2026-12-20T16:46:50Z | `c3622af9882c3429bbdd7f4cddf133ecbf25ef2f` |

Its body was never edited: `userContentEdits.nodes` is an empty list. Its three diffs are the same
bytes, with the `git patch-id --verbatim` id `3388896e5260…`.

**#4673** (merged) carries verdicts of both bots. Its commits have one parent each:

| Commit | Made | Reviews on it |
|---|---|---|
| `dc5a7f70` | 2026-12-18T06:37:00Z | three COMMENTED, then CHANGES_REQUESTED (06:47:34Z), by `homelab-reviewer` |
| `70575913` | 2026-12-18T09:06:12Z | APPROVED by `homelab-reviewer` (09:10:19Z) and by `homelab-specs-reviewer` (09:10:36Z) |

Its body was edited at 06:37:03Z, 07:07:50Z and 07:07:53Z. Its diffs are not recorded: they name
another stack.
