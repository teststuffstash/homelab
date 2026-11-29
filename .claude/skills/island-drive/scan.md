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

## Where it stands (read 2026-11-29; re-read before trusting)

- Rebuilt and compared: the updater (`src/scan_island/updater.py`, `renovate.py`; 43 replay rows,
  28 equal, 15 ruled) and the major handoff (`major_handoff.py`; 15 rows, all equal). Their live
  call sites: `agents/coordinator/update-pr-argo.yaml` runs `bash agents/update-pr-branch.sh
  teststuffstash/<repo>`; the coordinator brief (`agents/coordinator/README.md` §Dependency major
  bumps) has the session run `bash agents/major-handoff.sh <owner/repo> <PR>`.
- Rebuilt, one slice: the checkpoint (b) hold (`checkpoint_b.py`, Goal #3656, assembly-complete).
- Not built: the scan proper (`agents/coordinator-scan.sh`, 12 scan-decision requirements), the
  dispatch arm (4), the review reflex (5), the GitHub grammar (3 + #3461), the signals (4).
- Caps: `REPO_MAX_WIP` 10, the gateway's Claude sessions 15, the Argo semaphore 15 and homelab's
  scratch quota 240Gi are PR #3865 — confirm it merged and the gateway rolled before sizing
  the width. `REPO_PR_CAP` stays 3 **per base**: more than three tracks means more than one base.

## Target for a night

Width: 6 items queued or riding across the tracks (raise it when PR #3865 is live and rides stay
green). Done-when, in order — stop at the first that needs the operator:

1. The updater and the major handoff run from `islands/scan/` in production, the old scripts
   callable behind one flag (input T1).
2. #3448 is cut into per-track children that are queued, and at least the review-reflex and
   GitHub-grammar tracks have a merged first PR.
3. The scan pass skeleton (clause ownership + the lane walk) is merged on its base, so the
   clause builds can run side by side the next night.

## Feed, in this order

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

- `islands/scan/**` has no codeowner; `agents/**`, the coordinator brief and `.claude/**` do.
- A ride on this island is not a docker ride — it does not draw scratch, and its gate is
  `islands/scan/scripts/ci.sh`.
- Twelve requirements share `specs/scan-decision.md` and the specs index: each merge puts the
  siblings behind, so the updater has work — that is churn, not a stall, until a PR sits BEHIND
  and armed for more than its deadline.
- The old scan still gets fixes (#3854's merged-PR lookups): a fix there after a member's
  comparison ran means the comparison is re-run before that member switches.
