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

## Where it stands (read 2026-11-30 14:15Z at the second drive's wind-down; re-read before trusting)

- **Live**: the updater and the major handoff run from `islands/scan/bin/` behind `SCAN_ISLAND_FALLBACK`
  (Goal #3874); the residue read clean on 2026-11-30 (comment trail in the second drive's log).
- **On master, not live**: the review reflex with its comparison complete (pick, assembly-review-dispatch,
  c9-rearm, breaker; the `agent/blocked` exclusion mirrored) and its page swept; the signals PHASE / DISPATCH /
  CLASS with their comparison (30 cases) and page swept; the grammar reader, `item_facts`, the scan pass
  skeleton, the queued clause's unit and dependency holds, the per-base PR cap; the dispatch item argv and the
  launcher's atomic gate; nine recorded worlds.
- **In flight**: assembly PR #4007 (Goal #3986 — the footprint and item-session holds) and assembly PR #4008
  (Goal #3992 — the item argv's disposition flags and two dispatch comparisons).
- **Waiting on the operator**: the reflex switch-over (#3936) and the signals switch-over (#3991) — one yes/no
  each on a cross-island caller edit.
- **Not cut**: the rest of the scan-decision requirements (#3448, after Goal #3986), the dispatch remainder
  (#3890, after Goal #3992; the rendered pod needs a page that states the pod and its command), the
  `SCAN-SIGNAL-REVERT` remainder (#3891, with #3991), the scan proper's switch-over.
- Caps as read at the second drive's start: `REPO_MAX_WIP` 10, `REPO_PR_CAP` 3 per base, gateway Claude sessions 15.
  The master base lands about one PR per serial `iac-sentinel` run (~15 min): cut work onto Goal bases.

## Target for a night

Width: 6 items queued or riding across the tracks (raise it when PR #3865 is live and rides stay
green). Done-when, in order — stop at the first that needs the operator:

1. ~~The updater and the major handoff run from `islands/scan/` in production~~ — done 2026-11-30.
2. ~~#3448 cut into per-track children; reflex and grammar tracks with a merged first PR~~ — done.
3. ~~The scan pass skeleton merged~~ — done, and on master.
4. The review reflex runs from `islands/scan/` in production (#3936 — its comparison is complete; it
   waits only on the operator's confirmation of the caller edit in
   `argocd/resources/agentstack/composition.yaml`, the agent-loop island's path).
5. ~~Goal #3916 assembled, and the next clause Goal cut from #3448 on its own base~~ — done 2026-11-30
   (Goal #3986).
6. ~~#3890 and #3891 re-ruled so the dispatch and signals tracks keep riding~~ — done 2026-11-30
   (Goal #3992; #3990, #3999; the signals switch-over draft #3991 waits on the operator).
7. Goals #3986 and #3992 assembled; the next clause Goal cut from #3448 and the next dispatch slice
   from #3890, each on its own base.

## Feed, in this order

> T1, T2 and T3 below were fed on 2026-11-30 (log `logs/scan-2026-11-29.jsonl`); they stay as the
> record of what the first drive was asked. The next drive feeds done-when 4–6 above and T4.

**T1 — first switch-over** (`text:`, `source: operator`). Put the two compared members into
production: an entry point per member under `islands/scan/` taking the old script's argv and exit
codes; `update-pr-argo.yaml` and the coordinator brief's major-handoff step call the new one, with
one env flag that selects the old script (the fallback, and the revert drill); the island's own
signal and detector (`SCAN-SIGNAL-REVERT`, the smallest version that shows which member ran and
whether it erred); the pod image or clone carries the island's Python (the island has its own
`uv.lock`). `agents/**` and the brief are codeowner paths: the sitting writes that into the
body, and the PR parks for the drive's read (SKILL.md §What the drive may do alone). Expect a
Goal with 3–4 children on its own base.

**T2 — re-rule #3448** (`reread:`). Its marker is `blocked-on: issue=3656`; Goal #3656 is
assembly-complete (#3796 merged 2026-11-26) and its trial child #3661 reported both arms with no
winner picked. The table format (hand-authored rows or generated from the YAML model) is the
drive's to pick here: one subagent reads `islands/scan/world-model-pilot.md` §Result and names
the format with its numbers; the sitting then cuts #3448 into children **per track with narrow
`Touches`** (a body that says `islands/scan/` holds every sibling):

| track | requirements | needs first | base |
|---|---|---|---|
| review reflex | `SCAN-REFLEX-*` (5) | nothing — own page, the PR world is recorded | its own Goal base |
| GitHub grammar | `SCAN-GH-LABELS`, `-BODY`, `-MARKERS` | nothing; the clauses consume it | master or the skeleton's base |
| worlds | kubectl and pushgateway recordings (`scripts/record_world.py`, the fakes) | serial — one ride at a time on the recorder | master |
| skeleton | `SCAN-CLAUSE-OWNERSHIP`, `SCAN-LANE-WALK` | the grammar's reader | its own Goal base |
| clauses, holds, wakes | the other 10 scan-decision requirements | the skeleton merged | the skeleton's base, then a second |
| dispatch | `SCAN-DISPATCH-*` (4) | the kubectl world | its own Goal base |
| signals | `SCAN-SIGNAL-*` (4) | the pushgateway world | master |

**T3 — the standing waits** (`reread:` each): #3461 (state in the machine block or a label — the
drive rules it, the island is not live), #3550 (carried by #3656 — likely closes), #3553
(unlabelled; the checkpoint (b) marker and a deferred launch), #3775 (unruled; FU-221's relational
red — may belong to the old scan, forward if so).

**T4 — after each member is compared**: its switch-over, in T1's shape. Candidates in the order
they finish; the scan proper is last.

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
