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

## Where it stands (read 2026-12-22 17:10Z at master `8963d1ff8`; re-read before trusting)

- **Live** (each member [`islands/scan/specs/switch-over.md`](../../../islands/scan/specs/switch-over.md)
  names, from `islands/scan/bin/`, behind `SCAN_ISLAND_FALLBACK`): the updater and the major handoff
  (Goal #3874), the review reflex for [the platform stack](../../../docs/glossary.md) (Goal #4140), the phase / dispatch / class
  signals (Goal #4141, closed validated 2026-12-08), the launcher's item gate and create (Goal #4305).
  #3874, #4140 and #4305 are open in `goal/post-launch`.
- **Not live: the scan decision.** `agents/coordinator-scan.sh` still decides every clause, hold, wake
  and the lane walk. The 12 requirements of
  [`scan-decision.md`](../../../islands/scan/specs/scan-decision.md) are all `🚧 WIP → #3448`
  (`agent/blocked`, cut slice by slice); the island's pass (`python -m scan_island.scan`) is on
  master, tested over recorded worlds, and writes nothing.
- **Riding**: the `SCAN-CLAUSE-PR` `ci-red` entry, one slice at a time on master — #4840, #4853,
  #4862 merged 2026-12-22, #4877 queued.
- **Waiting on the operator**: #4559 (`blocked-on: human` — what the gateway gives in place of the
  retired proxy reads; holds `SCAN-CLAUSE-FLEET`).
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
