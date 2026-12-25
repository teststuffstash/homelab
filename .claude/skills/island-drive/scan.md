# Drive brief — the scan island

The [island-drive](SKILL.md) brief for `islands/scan/`. It holds what is specific to this island
and this push; the island's facts are [`docs/intake/scan.md`](../../../docs/intake/scan.md), its
position is [`docs/spikes/island-ladder/scan.md`](../../../docs/spikes/island-ladder/scan.md).
Edit it as the push moves; delete a section when it is done.

## The operator's ruling (2026-11-29)

> Main goal is to get the islands to production so I don't have to maintain both the old and the
> new version. Even if it is a little rough it is better to switch over and start gathering data
> with the new island instead of codeowners merging the old one.

So the order of value is **switch-over first, polish after**: a member that is compared against
its replay families goes live behind a fallback flag before its last row is proven; the unproven
remainder keeps its `🚧 WIP` mark and is finished against production data. Every `text:` input
below carries `source: operator` and this ruling — a sitting does not re-ask it.

## Where it stands (read 2026-12-23 08:10Z at master `0626dc7c9`; re-read before trusting)

- **Live**, each behind `SCAN_ISLAND_FALLBACK` (members:
  [`switch-over.md`](../../../islands/scan/specs/switch-over.md)): the updater, the major handoff, the review reflex, the
  signals, the item gate and create, and since #4997 (2026-12-23T07:32Z) **the scan decision** for
  [the platform stack](../../../docs/glossary.md); `SCAN_ISLAND_STACKS` in `islands/scan/bin/member.sh` lists the
  stacks it runs for. The old script ends each full run in report mode; a stack not on the list and the janitor
  still run it.
- **The watch** of that flip closes 2026-12-24T07:33Z (meta-state PICKUP has the reads and the revert).
- **After it**: the old script's report run at the end of each full run still writes. The table of those writes is on
  [#3448](https://github.com/teststuffstash/homelab/issues/3448) (2026-12-23); the island builds them one requirement
  at a time (#5013 first), and the report run stays until the ones dispatch or merge depends on are built.
- Caps: read them at the drive's start, never from here.

## The push — the scan decision to production in days (operator, 2026-12-22)

Bigger pieces: one requirement per queued item, and a ride may use subagents
([ADR-177](../../../docs/adr.md), landing in a parallel PR); spec-first stays — each child's rows are
copied from its page. Six requirement tracks, **each one Goal on its own base**, children
requirement-sized:

| track | requirements | needs first |
|---|---|---|
| 1 | the remainder of `SCAN-CLAUSE-PR` (after #4877) | nothing |
| 2 | `SCAN-CLAUSE-GOAL` + the `merged-closeout` unit | nothing |
| 3 | `SCAN-CLAUSE-FLEET` | #4559's ruling |
| 4 | `SCAN-CLAUSE-DEBOUNCE` | nothing |
| 5 | `SCAN-WAKE-DOORBELL` + `SCAN-WAKE-FASTPATH` | nothing |
| 6 | `SCAN-LANE-WALK` — last: it joins the pass | tracks 1–5 assembled |

Then the **shadow leg of the whole pass** (SKILL.md §Switch-over coordinator): the island's pass
beside `coordinator-scan.sh` on the live board, every difference ruled; then **the flip**, then
the watch. The requirements not named above already carry rule-labelled tests (the index row says
which); they ride with the shadow leg's rulings, not as tracks of their own.

Width: every unblocked track has a queued or riding child. Done-when, in order — stop at the
first that needs the operator: (1) tracks 1, 2, 4, 5 cut as Goals with their first child queued;
(2) each assembled; (3) track 6 assembled; (4) the shadow leg reads clean; (5) the flip merged
and its watch closed.

The earlier pushes (T1–T4: the first switch-overs, #3448's track cut, the standing waits) are in
the logs `logs/scan-2026-11-29.jsonl`, `-11-30`, `-12-05`.

## Known traps

- A switch-over assembly merges BEFORE the other tracks' assemblies reach master: the shared spec
  pages (the index, `signals.md`, `scan-decision.md`, `docs/intake/scan.md`) conflicted it three times
  in 70 minutes on 2026-11-30, and each merge of master dismissed the approvals.
- A `codeowner-gate` event is not a gate on an island-only PR: wait for the specs reviewer's verdict
  at head; only a PR with a codeowner path (`agents/**`, the brief) parks for the drive.
- A seat recording for this public repo is read before commit (strings over ~120 characters, kept
  parameter values, other stacks' names) and staged by path.

- A comparison item adds its replay family to the scan row of `scripts/diff-ci.sh` (a file outside the
  island): put the row edit in a seat PR on master first, or the ride stops at `tests/test_gate_selection.py`.
- A late child on an assembly (minted from a review) must be added to the assembly PR's description, and a
  minted child's `Touches` is narrowed to files when it names a directory.
- An approved, up-to-date PR that does not merge: read the commit statuses against the required contexts
  (`iac-sentinel` is serial) and the GraphQL `statusCheckRollup` (a cancelled duplicate `ci` run is re-run).

- `islands/scan/**` has no codeowner; `agents/**`, the coordinator brief and `.claude/**` do.
- A ride on this island is not a docker ride — it does not draw scratch, and its gate is
  `islands/scan/scripts/ci.sh`.
- Twelve requirements share `specs/scan-decision.md` and the specs index: each merge puts the
  siblings behind, so the updater has work — that is churn, not a stall, until a PR sits BEHIND
  and armed for more than its deadline.
- The old scan still gets fixes (#3854's merged-PR lookups): a fix there after a member's
  comparison ran means the comparison is re-run before that member switches.
