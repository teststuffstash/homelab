---
name: island-drive
description: >
  Drive ONE island's build unattended for a night — feed island intake so the island's lane is never
  idle, watch every item for a stall against a deadline, re-rule the island's own waits with
  subagents, and keep a per-wake log for later analysis. Use on "/island-drive <island>", "watch over
  the <island> island build", "leave it running on the scan island", "nightly island session".
  The successor of meta-coordinate for island work; meta-coordinate stays for the stack loops.
---

# island-drive — one island, fed and watched until it ships

> **Glance first**: [`../GAPS.md`](../GAPS.md) §island-drive — unpromoted sightings apply until
> closed (contract: [`../README.md`](../README.md)).

An [island drive](../../../docs/glossary.md) is a seat session that owns ONE island's throughput for
a bounded stretch: it does not build, review or decide — workers build, the bots review,
[island intake](../intake/SKILL.md) sittings decide. The drive's three jobs are **feed** (the
island always has work queued), **watch** (no item sits past its deadline unexamined) and
**record** (every wake, act and stall is one log line). Everything it knows is re-read from
durable state each wake; nothing rides on session memory.

**Reads the island only**: `islands/<island>/README.md`, `docs/intake/<island>.md`,
`docs/spikes/island-ladder/<island>.md`, and the drive brief `<island>.md` beside this file when
one exists ([`scan.md`](scan.md)). Never `docs/agents/` wholesale, never the design-agents
question — the point of an island is that no read-everything step exists.

## What the drive may do alone (operator, 2026-11-29)

- **Re-rule the island's own waits.** An item of this island parked `blocked-on: human` or
  `blocked-on: issue=`/`pr=` is re-tested by a subagent sitting (step R of the intake rules) and
  decided when the fact is readable — including rulings the park asked the operator for, while the
  island is not live: a wrong pick is redone, a stalled lane is not recovered. The sitting's
  comment says the drive ruled it and why.
- **Admit the Goals its sittings file for this island**, and cut work onto separate Goal bases so
  tracks do not share a PR cap.
- **Approve an island PR parked on a codeowner path** — the full read first (body, every review's
  full body, the diff of every non-fixture file) — when it is bot-approved and green and its
  failure is undone by a revert PR. A switch-over PR additionally needs the member's replay
  comparison complete, and the old member left callable behind one flag.
- **Not the drive's**: other islands' items and stack repos (count them, never decide them);
  credentials, egress, `.github/workflows/**`, CODEOWNERS, `.agents/review.md`; anything a revert
  PR does not undo. Those are logged as `park` and left for the operator.

## Bootstrap

1. `git status` + `git pull --rebase` on master; read `docs/agents/meta-state.md` (the PICKUP names
   the drive's open threads) and the brief `<island>.md` here.
2. `bash .claude/skills/island-drive/pipeline.sh <island>` — the island's whole pipeline in one
   read (states, ages, `STALL` / `WAIT` / `IDLE` verdicts; exit 2 = a failed read, never "empty").
   Log it: `… pipeline.sh <island> --json | bash .claude/skills/island-drive/log.sh <island> snapshot -`.
3. `bash agents/meta-throughput.sh` once — is the fleet moving at all; a `THROUGHPUT-STALL` at
   bootstrap re-orders the night around the cork.
4. Arm two persistent Monitors, no more:
   - `bash agents/meta-events.sh` — parks, new issues, seat PRs, alerts (edge-triggered).
   - the heartbeat: `while true; do sleep 3000; echo "DRIVE-HEARTBEAT"; done` — 50 minutes, inside
     the 1-hour prompt-cache window, so a quiet night never re-reads the context uncached.
5. Log `start` with the island, the brief's target for the night, and the caps as deployed
   (`REPO_MAX_WIP`, `REPO_PR_CAP`, the gateway's `rails.anthropic.max_sessions`) — read, not remembered.

## Each wake (heartbeat or event), in this order

1. **Read**: `pipeline.sh <island> --json` → `snapshot` record. Compare with the previous
   snapshot: what moved (merged, opened, re-labelled) gets a `moved` record each.
2. **Stalls first.** Every `STALL` line is examined NOW by its owner's evidence, not by patience:
   | line | read | usual act |
   |---|---|---|
   | queued, no ride | the newest `coordinate-platform` scan log's hold line for the item | a footprint hold → narrow `Touches` or wait for the named sibling; PR cap → another base; nothing → `devbox run ring platform` once |
   | riding, no pod | the ride's stop report on the issue, `s3://agent-transcripts/<repo>/issue-<n>/` | infra strike → the scan re-dispatches; a deliberate stop → a subagent sitting re-rules the body |
   | review, PR untouched | `gh pr view` (reviews in full) + `gh run list --commit <sha>` | CHANGES_REQUESTED with no round → the scan's clause owns it, ring once; bot-approved + green + REVIEW_REQUIRED → the codeowner read above; red CI → read the log, file or fix |
   | breaker | the audit comment | root-cause the class, then clear with an audit comment |
   Each gets a `stall` record (item, state, age, what was read, the act) and, when the act starts a
   wait, an `expect` record (the next event and its deadline).
3. **Expired waits.** Re-read the open `expect` records: one past its deadline is a stall — step 2.
4. **Waits.** For each `WAIT` line not re-tested this drive: one subagent sitting on it (`reread:`
   input, §Sittings). Log `rerule` with the outcome.
5. **Feed.** When `queued + riding` is below the brief's target width — and always on `IDLE` — run
   a sitting over the next inputs in the brief's order (its `text:` blocks, the island's unruled
   issues, its spec gap rows). Ring the doorbell once after labels land. Log `feed`.
6. **Close the wake**: a `wake` record — counts, what was done, the open `expect` set. One line to
   the terminal, no more: the operator is asleep and the log is the report.

A wake that finds nothing to do says so in its `wake` record and ends. Never fill a quiet wake
with reading.

## Sittings (the feed and the re-rules)

The seat dispatches, sittings decide (the [intake skill](../intake/SKILL.md)'s hard rules hold).
A drive sitting is three background subagents, and the main thread reads only their final lines:

1. **The sitting** — prompt: read `agents/jail-subagent-card.md`, `islands/intake/rules/intake.md`
   in full, `docs/intake/<island>.md`; the inputs (`reread:` / `issues:` / `text:` with its
   `source:` line); `mode: apply`; a scratchpad report path; "write bodies, hold labels and the
   `intake:` comment for §Review and repair". Give it the base sha (`git rev-parse origin/master`)
   and tell it to read files with `git show <sha>:<path>` — the shared checkout may be behind.
2. **The two lenses**, in parallel, once the sitting returns `## Review units`: one subagent per
   `unit:` line on `intake-review-unit.md`, one per `rows:` line on `intake-review-rows.md`, each
   writing a findings file in the scratchpad. Never the sitting's own agent.
3. **The repair pass** — SendMessage to the SAME sitting agent with both findings paths: answer
   every finding by id, post the `intake: review` comment, then the labels, then the outcome
   comment; read the labels back.

Then `devbox run ring platform`. A sitting takes ≤ 3 `queue` outcomes; more inputs = another
sitting (a second part), not a bigger one. A lacked fact that the sitting reports is a facts-file
PR the same wake (small, armed, `pr-wait` in the background).

## The log

`bash .claude/skills/island-drive/log.sh <island> <kind> key=value…` appends one JSON line to
`logs/<island>-<date>.jsonl`. It is written for a reader who was not there: every record names
its item and carries the evidence path, never a bare verdict.

| kind | when | must carry |
|---|---|---|
| `start` / `wind-down` | once each | target, caps as read / what is left, in what state |
| `snapshot` | every wake | the `pipeline.sh --json` object |
| `moved` | an item changed state since the last snapshot | `item`, `from`, `to` |
| `stall` | a `STALL` line or an expired `expect` | `item`, `state`, `age_m`, `read` (what was read), `cause`, `act` |
| `expect` | a wait started | `item`, `event`, `deadline` (UTC) |
| `feed` / `rerule` | a sitting finished | `inputs`, `outcomes`, `report` (path), `tokens` (the subagents' sum) |
| `approve` / `park` | a codeowner-path PR read | `pr`, `why`, for a park: whose it is |
| `error` | a probe failed, a tool refused, a subagent died | `what`, `output` (the first line) |
| `wake` | end of every wake | `n`, `did`, `open_expects` |

The log is bookkeeping: commit it with the wind-down (and after any wake that acted), push at
wind-down with the rest.

## Wind-down

Stop when the brief's target is met, when every remaining item is a `park`, or when the session
nears its context limit (wind down ~50k tokens early; a fresh `/island-drive` re-bootstraps from
the log and meta-state and loses nothing). In order: a last snapshot; a `wind-down` record;
`docs/agents/meta-state.md` PICKUP rewritten to what is left (each line with its issue or PR id);
a TICK-LOG entry pointing at the log file; kill both Monitors; remove `logs/<island>.current`;
commit; push.

## Anti-stall rules (inherited from meta-coordinate, unchanged)

- **Every wait has an expected next event and a deadline** — that is what an `expect` record is.
- **Monitor silence is never evidence of progress**; the heartbeat's `pipeline.sh` read is the
  level-triggered check behind every edge.
- **An empty answer is absence only when the read's own success is shown** — `pipeline.sh` exits 2
  and prints `PROBE-FAIL`; treat any other tool the same way.
- **A subagent's verdict is a claim about its investigation**: before acting on it, read the
  report section that carries the evidence.
- **Never a poll loop on GitHub**: PR waits are `scripts/pr-wait.sh` in the background; the
  doorbell is rung once per label change.
