---
name: island-drive
description: >
  Drive ONE island's build unattended for a night — feed island intake so the island's lane is never
  idle, watch every item for a stall against a deadline, re-rule the island's own waits with
  subagents, and keep a per-wake log for later analysis. Use on "/island-drive <island>", "watch over
  the <island> island build", "leave it running on the scan island", "nightly island session".
  The drive also owns each member's switch-over (shadow, flip, watch) and reads every odd loop event,
  on any island, as a possible loop fault. The successor of meta-coordinate for island work; meta-coordinate stays for the stack loops.
---

# island-drive — one island, fed and watched until it ships

> **Glance first**: [`../GAPS.md`](../GAPS.md) §island-drive — unpromoted sightings apply until
> closed (contract: [`../README.md`](../README.md)).

An [island drive](../../../docs/glossary.md) is a seat session that owns ONE island's throughput for
a bounded stretch: it does not build, review or decide — workers build, the bots review,
[island intake](../intake/SKILL.md) sittings decide. The drive's three jobs are **feed** (the
island always has work queued), **watch** (no item sits past its deadline unexamined) and
**record** (every wake, act and stall is one log line) — plus the island's **switch-overs** and a
**loop-fault watch** (the two sections below §Sittings). Everything it knows is re-read from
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
  **On a live island** (operator, 2026-12-23): the scan island, yes; the gateway, partly — the
  sitting first checks the ruling against the designs already waiting there and lists each as fits
  or clashes; a ruling that clashes goes to the operator as one plain question.
- **Before any question goes to the operator**, one Sonnet subagent searches the record for it (ADRs,
  follow-ups and archive, spikes, TICK-LOG, issues open and closed, memory). An answered question is
  acted on with its source; a half-answered one is asked only for the missing part (operator, 2026-12-23).
- **Admit the Goals its sittings file for this island**, and cut work onto separate Goal bases so
  tracks do not share a PR cap.
- **Approve an island PR parked on a codeowner path** — the full read first (body, every review's
  full body, the diff of every non-fixture file) — when it is bot-approved and green and its
  failure is undone by a revert PR. A switch-over PR additionally needs the member's replay
  comparison complete, its shadow leg read (§Switch-over coordinator), and the old member left
  callable behind one flag. The revert of a flip is always the drive's to make.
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
   - the heartbeat: `while true; do sleep 1500; echo "DRIVE-HEARTBEAT"; done` — 25 minutes. The
     harness caps a Monitor at 30 minutes, so both Monitors expire: re-arm each on its expiry
     (the wake that sees the expiry runs as a heartbeat wake).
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
   The rows lens's `process/` and `masked/<n>.md` come from `devbox run -- bash
   .claude/skills/island-drive/prep-rows.sh <dir> <issue>…`, run before the lens starts.
3. **The repair pass** — SendMessage to the SAME sitting agent with both findings paths: answer
   every finding by id, post the `intake: review` comment, then the labels, then the outcome
   comment; read the labels back.

Then `devbox run ring platform`. A sitting takes ≤ 3 `queue` outcomes; more inputs = another
sitting (a second part), not a bigger one. A lacked fact that the sitting reports is a facts-file
PR the same wake (small, armed, `pr-wait` in the background).

## Switch-over coordinator

The drive OWNS each member's (and each scan clause's) path to production — the operator's
2026-11-29 ruling: switch over rough, polish on production data. Three legs, in order; each is a
log record, and none is skipped because the comparison was clean.

1. **Shadow.** The new code runs beside the old on the LIVE board and writes nothing; its output
   is compared with the old member's on the same read. How: the member's entry point under
   `islands/scan/bin/` in a shadow (report-only) mode, run by the drive each wake, against the old
   member's own report. Report mode is not read-only: the old scan without `--spawn` still labels,
   comments and closes, so both sides run behind a write guard — the scan's is
   `islands/scan/bin/shadow.sh <owner/repo> <dir>` (#4931), never the bare script. Each
   wake is a `shadow` record: member, both outputs' paths, `match` or the differences, each
   ruled `spec` / `old` / `new` as the replay comparison rules them. A `new` that is wrong goes
   to the island's intake as a child of the member's Goal, never a hand patch. **No shadow mode
   for a member yet?** The drive files it as that member's next child (a sitting input), not a
   seat-built harness.
2. **Flip.** One PR that changes the default — the line `SCAN_ISLAND_FALLBACK_DEFAULT` in
   `islands/scan/bin/member.sh`, or the member's caller line (`agents/**`, the Composition: a
   codeowner path). The drive may approve it under §What the drive may do alone once it is
   bot-approved, green and revertable, and the shadow leg has shown every difference ruled over
   the brief's minimum of wakes. Log `flip` (pr, member, merge sha, the shadow records it rests on).
3. **Watch.** For N hours after the merge reaches the pods (the brief names N per member; 24
   when it names none): `ScanIslandMemberErred{member=<name>}` and the member's own report
   (`scan_island_member_*`, the old member's belts it replaces). An `expect` record opens the
   watch (event: no erred series and no new stall class, deadline: merge + N). **Revert** =
   `SCAN_ISLAND_FALLBACK`: the caller's variable where it has one (at once), else a one-line PR
   of the default — log `revert` (member, trigger, evidence path, PR), then the fault goes
   through §Loop-fault watch. A watch that ends clean closes the member's switch-over leg.

One member flips at a time; a second flip waits for the first watch to close.

## Loop-fault watch

Modelled on meta-coordinate's anti-stall discipline: the drive is the loop's reader, not only
this island's feeder.

- **Every odd event is a possible LOOP fault** — a stall, an odd ride outcome (a strike, a stop
  with no PR, a PR outside its `Touches`, a rework round), a review bounce (CHANGES_REQUESTED,
  a dismissed approval, a reviewer standing aside), an intake decision (a park, a re-ask, a
  ruling a re-rule flips) — on ANY island, from `meta-events` and the island boards. Other
  islands are counted and read, never decided.
- **The question**: would the loop, working as designed, have produced this? Yes → an instance;
  its `stall` record suffices. No or unsure → read the machine's own evidence (the scan log's
  hold line, the stop report, the review body in full, the intake comment) until the cause is
  named or the read is logged as inconclusive.
- **A confirmed fault** is a `loopfault` record and its fix through the right lane: an island's
  own item → a `text:` input to that island's intake (its sitting decides); a platform fix → a
  seat PR; a skill gap → `../GAPS.md`. A fault in an old member the island replaces is also
  checked against the new member's page: a row that would carry it, or a gap to file.
- **Never a hand-edit of the instance presented as the fix.** A hand edit may un-wedge the
  item; the `loopfault` record names the class fix and its id, or says none exists yet.
- **Same class seen again** → extend the first record's `class`, never a new one; a second
  sighting makes the fix this wake's work.
- **Throughput on every heartbeat**: `bash agents/meta-throughput.sh` — a `THROUGHPUT-STALL` is
  a loop fault until shown otherwise, whatever this island's own board says.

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
| `shadow` | each shadow-leg run | `member`, `new` / `old` (output paths), `result` (`match` or the differences, each ruled) |
| `flip` | a switch-over PR merged | `member`, `pr`, `sha`, `shadow` (the records it rests on) |
| `revert` | a flip undone | `member`, `trigger`, `evidence`, `via` (variable or PR) |
| `loopfault` | a confirmed loop fault, any island | `island`, `item`, `event`, `cause`, `class`, `lane`, `fix` (id, or `none yet`) |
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
