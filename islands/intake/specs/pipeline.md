---
id: IF-PIPELINE
use-cases: []
---
# Pipeline — which state each item of an island is in, and what a blocked one waits on

## Interface — the machine half

| requirement | declared record | proven by |
|---|---|---|
| [INTAKE-PIPELINE-STATE](#intake-pipeline-state) | `scripts/intake-select.sh --source pipeline` | `rule()`-labelled cases that run the script |
| [INTAKE-PIPELINE-WAIT](#intake-pipeline-wait) | `scripts/intake-select.sh --source pipeline` | `rule()`-labelled cases that run the script |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [INTAKE-PIPELINE-STATE](#intake-pipeline-state) | the pipeline read | 🚧 WIP — no evidence publisher for this root (`queued-by-label`, `riding-by-label`, `in-review-by-label`, `breaker-outranks-blocked`, `blocked-by-label`, `seat-ruling-without-a-label`, `standing-ruling`, `no-ruling-is-unruled`, `forward-ruling-is-unruled`, `the-newest-ruling-decides`, `label-outranks-ruling`, `failed-verdict-cancels-the-ruling`, `member-by-touches`, `touches-across-two-islands-left-out`, `goal-left-out`, `other-agent-label-left-out`, `counts-name-every-state`, `no-members`, `unknown-island`, `issue-list-unreadable` pass locally against `scripts/intake-select.sh`) |
| [INTAKE-PIPELINE-WAIT](#intake-pipeline-wait) | the pipeline read | 🚧 WIP — no evidence publisher for this root (`waits-on-the-operator`, `waits-on-an-open-issue`, `target-closed-ends-the-wait`, `merged-pr-ends-the-wait`, `goal-in-post-launch-ends-the-wait`, `deleted-target-does-not-end-the-wait`, `the-newest-marker-decides`, `blocked-without-a-marker`, `seat-ruling-without-a-label-waits`, `line-cut-at-160-characters`, `not-blocked-carries-no-wait`, `target-state-unread` pass locally against `scripts/intake-select.sh`) |

## The pipeline read

### INTAKE-PIPELINE-STATE

`intake-select.sh --source pipeline --island <name>` prints one JSON object on stdout — into the file of `--out <file>` when that is given — and exits 0: `{"schema": "island-intake-pipeline/v1", "island", "repo", "ts", "counts", "items"}`. `items` holds one entry per item, ordered by number: `{"number", "title", "state", "updated_at", "waits_on", "wait_ended", "next", "line"}`, where `title` and `updated_at` are the issue's own. An item is an open issue of the repo that the selector's island table gives to this island — its title matches the island's title pattern, or every entry of its `Touches` falls under the island's path prefixes — and that the selector's own candidate rule does not leave out as a Goal or a container: it carries no label `task/goal`, and its title does not start with `post-launch:` or `stint:` ([the jail stint](../../../docs/agents/chainless-redesign.md)) (unverified by a row — the two title prefixes, and the longest-prefix rule between two islands' prefixes). That rule is the selector's, repeated here and not widened: a Goal is admitted by a human, and the two title prefixes name containers. An open issue whose only `agent/` labels are others than the five of the list below (the scan's `agent/done`, `agent/linked`) is not an item either.

⚖ An issue carrying only another `agent/` label is left out: the alternative — line 6 of the list below, `unruled` with `next` `intake` — lost because the selector calls every `agent/` label the loop's own state and never offers such an issue to a sitting, so `intake` would name a mover that never moves.

The state is the first line of this list that holds:

1. a label `agent/error` or `agent/arbitrate` → `breaker`;
2. the label `agent/blocked` → `blocked`;
3. the label `agent/review` → `review`;
4. the label `agent/in-progress` → `riding`;
5. the label `agent/queued` → `queued`;
6. none of those labels: the item's ruling decides. The ruling is the first line of the newest comment whose first line starts with `intake:` — unless a newer comment is a failed experiment verdict (its first line starts with `<!-- experiment-verdict id=` and one of its lines is ``**Experiment `<id>`: fail**``): then the item has no ruling, as the selector's own ruling read has it. A ruling that starts `intake: seat` → `blocked`; one that starts `intake: standing` → `standing`; any other ruling, or no ruling → `unruled`.

⚖ The order of lines 1–5 is a choice: a breaker label outranks `agent/blocked` because it is the state that needs the operator first; the alternative — `agent/blocked` first, as the selector's own wait source reads it — would hide an errored ride behind its older wait.

⚖ Only labels and comments are read: no pull request and no ride pod. The alternative — counting an item with an open pull request as `review` whatever its label — lost because the label carries it within one scan pass and the read stays one issue list.

`next` says who moves the item next: `operator` for `breaker`; `loop` for `review`, `riding` and `queued`; `nobody` for `standing`; `intake` for `unruled`; for `blocked`, what [INTAKE-PIPELINE-WAIT](#intake-pipeline-wait) says. For every state but `blocked`, `waits_on`, `wait_ended` and `line` are the empty string.

`counts` has one key per state — `queued`, `riding`, `review`, `blocked`, `breaker`, `standing`, `unruled` — each the number of items in that state, zero included.

An island name with no row in the island table prints nothing on stdout, `intake-select: no membership row for island '<name>'` on stderr, and exits 2. An issue list that cannot be read prints nothing on stdout, a line starting `intake-select:` on stderr, and exits 2: a failed read is never an island with no items.

Unverified by a row — `agent/arbitrate` as the breaker label; the order among lines 2–5 of the list; the order of `items` by number when the issue list is served in another order; `--out <file>`; the fields `title`, `updated_at`, `schema`, `repo` and `ts`.

No `**World:**` line: each row's cells, read through the Legend, are the whole input — the issue list the seam serves.

#### Which state an item is in

| description | title | Touches | labels | comments | in items? | state? | next? |
|---|---|---|---|---|---|---|---|
| queued-by-label | `scan island: a` | — | `agent-fix`, `task/fix`, `agent/queued` | — | yes | `queued` | `loop` |
| riding-by-label | `scan island: a` | — | `agent-fix`, `agent/in-progress` | — | yes | `riding` | `loop` |
| in-review-by-label | `scan island: a` | — | `agent-fix`, `agent/review` | — | yes | `review` | `loop` |
| breaker-outranks-blocked ⚖ | `scan island: a` | — | `agent/blocked`, `agent/error` | — | yes | `breaker` | `operator` |
| blocked-by-label | `scan island: a` | — | `agent-fix`, `agent/blocked` | — | yes | `blocked` | not read |
| seat-ruling-without-a-label ⚖ | `scan island: a` | — | — | `intake: seat — entry (b): hands on the box` | yes | `blocked` | not read |
| standing-ruling ⚖ | `scan island: a` | — | — | `intake: standing — nothing reads it this month` | yes | `standing` | `nobody` |
| no-ruling-is-unruled | `scan island: a` | — | — | — | yes | `unruled` | `intake` |
| forward-ruling-is-unruled ⚖ | `scan island: a` | — | — | `intake: forward → scan — the gate is the scan's` | yes | `unruled` | `intake` |
| the-newest-ruling-decides | `scan island: a` | — | — | `intake: seat — entry (e): a ruling is pending`; `the ruling: build it`; `intake: standing — not this month` | yes | `standing` | `nobody` |
| label-outranks-ruling ⚖ | `scan island: a` | — | `agent-fix`, `agent/queued` | `intake: standing — not this month` | yes | `queued` | `loop` |
| failed-verdict-cancels-the-ruling ⚖ | `scan island: a` | — | — | `intake: standing — not this month`; `<!-- experiment-verdict id=scan-x -->` ⏎ ``**Experiment `scan-x`: fail**`` | yes | `unruled` | `intake` |
| member-by-touches | `tidy the page` | `islands/scan/specs/x.md` | — | — | yes | `unruled` | `intake` |
| touches-across-two-islands-left-out | `tidy two pages` | `islands/scan/specs/x.md, islands/launch/specs/y.md` | — | — | no | not read | not read |
| goal-left-out ⚖ | `scan island: a` | — | `task/goal` | — | no | not read | not read |
| other-agent-label-left-out ⚖ | `scan island: a` | — | `agent-fix`, `agent/done` | — | no | not read | not read |

Legend: each row is an issue list of one open issue, number 7, served through `INTAKE_ISSUES_JSON`, and the call `--source pipeline --island scan`; every row exits 0. The island `scan` has the title pattern `^scan island:` and the one path prefix `islands/scan/` in the island table; the island `launch` owns `islands/launch/`. `title` = the issue's title. `Touches` = the `Touches` value of the machine block at the top of its body, `—` = a body with no machine block. `labels` = its labels, `—` = none. `comments` = its comments, oldest first, separated by `;`, each cell entry the comment's whole body, `⏎` separating its lines where it has more than one, `—` = no comment. `in items?` = whether `items` has an entry with number 7. `state?`, `next?` = that entry's fields; `not read` = the row does not assert the field (no entry, or [INTAKE-PIPELINE-WAIT](#intake-pipeline-wait) decides it).

#### The counts, and a read that failed

| description | island | issue list | counts? | items? | stderr? | exit? |
|---|---|---|---|---|---|---|
| counts-name-every-state | `scan` | #7 `scan island: a`, labels `agent/queued`; #8 `scan island: b`, labels `agent/blocked`; #9 `scan island: c`, no labels, no comments; #10 `launch island: d`, labels `agent/queued` | `{"queued":1,"riding":0,"review":0,"blocked":1,"breaker":0,"standing":0,"unruled":1}` | numbers 7, 8, 9, in that order | not read | 0 |
| no-members | `scan` | `[]` | `{"queued":0,"riding":0,"review":0,"blocked":0,"breaker":0,"standing":0,"unruled":0}` | `[]` | not read | 0 |
| unknown-island ⚖ | `nosuch` | `[]` | — | — | `intake-select: no membership row for island 'nosuch'` | 2 |
| issue-list-unreadable | `scan` | the seam names a file that does not exist | — | — | `intake-select: …` | 2 |

Legend: `island` = the `--island` value; `scan` and `launch` are the islands of the legend above. `issue list` = what `INTAKE_ISSUES_JSON` serves: open issues, each with its number, title and labels, no `Touches`, and no comments unless stated; `[]` = an empty list. `counts?` = the `counts` object, whole. `items?` = the numbers of `items`, in order. `—` in `counts?` and `items?` = nothing on stdout. `stderr?` = stderr's one line, whole; a cell ending in `…` = the line starts with the text before `…`; `not read` = not asserted. `exit?` = the exit status.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-PIPELINE-STATE.md"

</details>

### INTAKE-PIPELINE-WAIT

For an item whose state is `blocked` ([INTAKE-PIPELINE-STATE](#intake-pipeline-state): the label `agent/blocked` and no breaker label, or none of the lifecycle labels and a ruling that starts `intake: seat`), `--source pipeline` says what it waits on. The marker is read from the newest comment that has a line starting `blocked-on: `: the last such line of that comment, by the scan's one grammar (the selector's `blocked_on_def`) — `blocked-on: human`, `blocked-on: issue=<n>` or `blocked-on: pr=<n>`. `waits_on` is `human`, `issue=<n>` or `pr=<n>`; it is `none` when no comment has such a line or the line is none of the three (unverified by a row — a marker line in another spelling). `line` is the first line of the comment the marker was read from, cut to its first 160 characters; the empty string when `waits_on` is `none`.

A wait on an issue or a pull request has ended when its target is closed or merged, or when the target is an open issue in `goal/post-launch` (a Goal whose work is on the default branch) — what the selector's `landed_at` calls landed. A target that no longer exists has not ended the wait. The targets of all blocked items are read in one target-state read (the selector's `ref_states`; the seam `INTAKE_REFS_JSON` serves `{"<n>": {"state", "closed_at", "post_launch_at"}}` instead): `state` is `OPEN`, `CLOSED`, `MERGED` or — for a target that no longer exists — `missing`, and an open target is in `goal/post-launch` when its `post_launch_at` is not null. `wait_ended` is `yes` or `no` for such a wait, and the empty string for `human` and `none`.

`next` for a blocked item: `operator` when `waits_on` is `human`; `target` while the wait has not ended (the item it waits on moves first); `intake` once it has ended (the next sitting re-reads the item); `unknown` when `waits_on` is `none` or the target no longer exists.

The marker alone decides: a `blocked-on: human` parking whose comment names an issue that has since closed is `human` with `next` `operator` (unverified by a row — the selector's stale source re-offers such an item to a sitting; this read does not repeat that).

⚖ A target that no longer exists does not end the wait, and its `next` is `unknown`: the alternative — an ended wait with `next` `intake` — lost because no sitting's stale read counts a missing target as landed (the selector's `landed_at`), so the panel of ended waits would name a mover that never moves.

A target whose state cannot be read prints nothing on stdout, a line starting `intake-select:` on stderr, and exits 2: an unread target is never "still open". An item that is not `blocked` carries no wait, whatever its comments say.

Unverified by a row — a comment with two marker lines (the last decides); an open pull request as the target; one target-state read for several blocked items.

No `**World:**` line: each row's cells, read through the Legend, are the whole input — the issue list and the target states the seams serve.

#### What a blocked item waits on

| description | labels | comments | target states | waits_on? | wait_ended? | next? | line? | exit? |
|---|---|---|---|---|---|---|---|---|
| waits-on-the-operator | `agent-fix`, `agent/blocked` | `intake: seat — entry (a): a key mint` ⏎ `blocked-on: human` | — | `human` | empty | `operator` | `intake: seat — entry (a): a key mint` | 0 |
| waits-on-an-open-issue | `agent-fix`, `agent/blocked` | `intake: seat — waits on #50` ⏎ `blocked-on: issue=50` | 50: `OPEN`, `post_launch_at` null | `issue=50` | `no` | `target` | `intake: seat — waits on #50` | 0 |
| target-closed-ends-the-wait | `agent-fix`, `agent/blocked` | `intake: seat — waits on #50` ⏎ `blocked-on: issue=50` | 50: `CLOSED` | `issue=50` | `yes` | `intake` | `intake: seat — waits on #50` | 0 |
| merged-pr-ends-the-wait | `agent-fix`, `agent/blocked` | `intake: seat — waits on PR #60` ⏎ `blocked-on: pr=60` | 60: `MERGED` | `pr=60` | `yes` | `intake` | `intake: seat — waits on PR #60` | 0 |
| goal-in-post-launch-ends-the-wait ⚖ | `agent-fix`, `agent/blocked` | `intake: seat — waits on #50` ⏎ `blocked-on: issue=50` | 50: `OPEN`, `post_launch_at` `2026-12-01T00:00:00Z` | `issue=50` | `yes` | `intake` | `intake: seat — waits on #50` | 0 |
| deleted-target-does-not-end-the-wait ⚖ | `agent-fix`, `agent/blocked` | `intake: seat — waits on #50` ⏎ `blocked-on: issue=50` | 50: `missing` | `issue=50` | `no` | `unknown` | `intake: seat — waits on #50` | 0 |
| the-newest-marker-decides | `agent-fix`, `agent/blocked` | `intake: seat — waits on #50` ⏎ `blocked-on: issue=50`; `parked again: the operator's call` ⏎ `blocked-on: human` | 50: `OPEN`, `post_launch_at` null | `human` | empty | `operator` | `parked again: the operator's call` | 0 |
| seat-ruling-without-a-label-waits | — | `intake: seat — entry (b): hands on the box` ⏎ `blocked-on: human` | — | `human` | empty | `operator` | `intake: seat — entry (b): hands on the box` | 0 |
| blocked-without-a-marker ⚖ | `agent-fix`, `agent/blocked` | — | — | `none` | empty | `unknown` | empty | 0 |
| line-cut-at-160-characters | `agent-fix`, `agent/blocked` | a first line of 200 characters — `intake: seat — ` (15 characters) then 185 `x` ⏎ `blocked-on: human` | — | `human` | empty | `operator` | `intake: seat — ` then 145 `x` (160 characters) | 0 |
| not-blocked-carries-no-wait | `agent-fix`, `agent/queued` | `intake: seat — waits on #50` ⏎ `blocked-on: issue=50` | — | empty | empty | not read | empty | 0 |
| target-state-unread ⚖ | `agent-fix`, `agent/blocked` | `intake: seat — waits on #50` ⏎ `blocked-on: issue=50` | the seam serves `{}` — no entry for 50 | — | — | — | — | 2 |

Legend: each row is an issue list of one open issue, number 7, title `scan island: a` (the island `scan` has the title pattern `^scan island:` in the island table), no `Touches`, served through `INTAKE_ISSUES_JSON`, and the call `--source pipeline --island scan`. `labels` = its labels, `—` = none. `comments` = its comments, oldest first, separated by `;`; within a comment `⏎` separates its lines; `—` = no comment. `target states` = what `INTAKE_REFS_JSON` serves, per target number: its `state` (`missing` = the target no longer exists), and `post_launch_at` where stated (null otherwise); `—` = the seam is not set, and the row needs no target read; a target number with no entry in what the seam serves = a target whose state cannot be read. `waits_on?`, `wait_ended?`, `next?`, `line?` = the fields of the entry with number 7; `empty` = the empty string; `not read` = the row does not assert the field; `—` in those four cells = nothing on stdout, and stderr holds one line starting `intake-select:`. `exit?` = the exit status.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-PIPELINE-WAIT.md"

</details>
