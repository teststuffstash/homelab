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

## Where it stands (read 2026-11-30 05:20Z at the first drive's wind-down; re-read before trusting)

- **Live**: the updater and the major handoff run from `islands/scan/bin/` behind `SCAN_ISLAND_FALLBACK`
  (Goal #3874, PR #3914). Evidence and the open residue: the drive's comment on #3874.
- **On master, not live**: the review reflex (pick, breakers, re-arm; `c9-rearm` compared), the GitHub
  grammar reader and `item_facts`, the scan pass skeleton (snapshot, clause registry and ownership, the
  lane walk), the dispatch item argv and `--wip`, signals PHASE + CLASS, the checkpoint (b) hold; the
  recorded worlds `pr-handoff`, `pr-board`, `pr-merges`, `goal-checkpoint`, `issue-board`,
  `kube-workers`, `kube-sessions`, `kube-workflows`, `push-scan`.
- **In flight**: Goal #3916 (the queued clause + the per-base PR cap; assembly pending); the reflex's
  road to switch-over (#3935 → #3933, #3934 → the draft #3936); signals DISPATCH (#3940) and the
  wedge-alert rows (#3941); #3931.
- **Not cut**: the other 8 scan-decision requirements (#3448's remainder), dispatch ATOMIC / ADMISSION /
  RERUN (#3890), the signal families' comparison (#3891), the scan proper's switch-over.
- Caps as read at the drive's start: `REPO_MAX_WIP` 10, `REPO_PR_CAP` 3 per base (it counts armed ∧
  APPROVED PRs), gateway Claude sessions 15, Argo semaphore 15.

## Target for a night

Width: 6 items queued or riding across the tracks (raise it when PR #3865 is live and rides stay
green). Done-when, in order — stop at the first that needs the operator:

1. ~~The updater and the major handoff run from `islands/scan/` in production~~ — done 2026-11-30.
2. ~~#3448 cut into per-track children; reflex and grammar tracks with a merged first PR~~ — done.
3. ~~The scan pass skeleton merged~~ — done, and on master.
4. The review reflex runs from `islands/scan/` in production (#3936, once #3933–#3935 close; its
   caller is `argocd/resources/agentstack/composition.yaml:927`, the agent-loop island's path — the
   operator confirms that cross-island edit first).
5. Goal #3916 assembled, and the next clause Goal cut from #3448 on its own base.
6. #3890 and #3891 re-ruled so the dispatch and signals tracks keep riding.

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

- `islands/scan/**` has no codeowner; `agents/**`, the coordinator brief and `.claude/**` do.
- A ride on this island is not a docker ride — it does not draw scratch, and its gate is
  `islands/scan/scripts/ci.sh`.
- Twelve requirements share `specs/scan-decision.md` and the specs index: each merge puts the
  siblings behind, so the updater has work — that is churn, not a stall, until a PR sits BEHIND
  and armed for more than its deadline.
- The old scan still gets fixes (#3854's merged-PR lookups): a fix there after a member's
  comparison ran means the comparison is re-run before that member switches.
