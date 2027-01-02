# Island facts — the review island (one component, not live)

> The §Island facts block for the **review** island — a component to be BUILT FRESH under
> [`islands/review/`](../../islands/review/README.md) beside the old code it replaces. One component exists, the
> [own-verdict check](../../islands/review/specs/own-verdict.md); nothing live calls it. The rules are ONE home — [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md); this
> file holds only the island's facts. Island index: [`islands/README.md`](../../islands/README.md).

Body shape: spec

- **Repo** `teststuffstash/homelab`; island root `islands/review/` (provisional location — the operator picks the final
  home); specs `islands/review/specs/` (`REVIEW-` ids). One page, its schema, the world `own-verdict`, the component
  (`python -m review_island.own_verdict`) and its tests exist; nothing live calls the component.
- **Members**: the code reviewer, the specs reviewer and the security reviewer. Who owns what, and what is not the
  island's: [the README](../../islands/review/README.md).
- **Membership** — every `Touches` entry under `islands/review/`, or a title starting `review island:`. An item on an OLD
  member (`reviewer-session.sh`, `specs-reviewer-session.sh`, their manifests; a `reviewer:` title) is the agent-loop
  island's ([agent-loop.md](agent-loop.md)). An item on which pull request is picked, or on review rounds, is the scan
  island's ([scan.md](scan.md)).
- **Selectable**: `islands/intake/scripts/intake-select.sh` has the row — `--island review` selects on the title and the
  `islands/review/` prefix, ahead of agent-loop in precedence. Its index has no requirement row yet, so the gap source
  offers nothing.
- **Read set** = [`islands/review/README.md`](../../islands/review/README.md) +
  [`islands/review/specs/README.md`](../../islands/review/specs/README.md) + the page an item names. The old member may be
  read to explain a difference, never as the source of a component. Never `docs/agents/` as a corpus; a design doc a page
  links is read at that section only. A fact outside this set is read with the narrowest GET, or goes under `Unverified`.
- **Built from the specs, never copied** — the four rules are
  [islands/README.md §Built from the specs](../../islands/README.md#built-from-the-specs-never-copied). A body that asks a
  worker to match, port or carry over an old member is not queue-ready.
- **The comparison** = [the replay families the README claims](../../islands/review/README.md#the-replay-families-it-claims),
  `agents/replay/fixtures/**`, read-only. Every difference gets a ruling (`spec` / `old` / `new`).
- **Gate / deploy**: CI, the code reviewer, then the specs reviewer's rows review: homelab's claim lists
  `islands/review/specs` under `extraSpecs`, with no tests root. ⚠ Until the live claim carries that entry, the specs
  reviewer approves a page here mechanically, without reading its rows; check it before the first page is queued
  (§Sources). Nothing under `islands/review/` is read live.
- **Operator-only**: the island's final location; Goal admission; the switch-over decision; credential and
  App-permission changes (a new reviewer identity is one); rulesets; model and rail rulings; anything `.agents/**`,
  `.github/**`, `tofu/github/**` or CODEOWNERS.

## Build order

Each step is a Goal the operator admits; a queued item is one requirement
([ADR-177](../adr.md#adr-177--a-build-islands-queued-item-is-one-requirement-and-a-ride-may-build-it-with-subagents-2026-12-22)).

| # | Step | State |
|---|---|---|
| 1 | **Recorder and worlds**: a text read (a pull request's diff, a compare diff) and the 404 GitHub sends for an issue with no parent; then record one homelab pull request with both bots' verdicts, and #4687 | 🚧 part done (#5820): world `own-verdict` (#4673, #4687) and its text read; the 404 for an issue with no parent is not recorded |
| 2 | **First page**: `own-verdict`, its rows, `rule()` cases and a Python component | 🚧 #5820: page, rows on the island's own world and component exist; nothing live calls it |
| 3 | **Comparison**: the 23 `reviewer-own-verdict` cases, every difference ruled | waits on 2 |
| 4 | **Shadow**: the new check beside the old one, differences reported | waits on 3; its call line is under `agents/`, a codeowner read |
| 5 | **Switch-over of that one member**, with a fallback flag and an alert on its errors | waits on a clean shadow |
| 6 | **The next pages**, one Goal each: admission; dispatch with gates; facts with lenses; verdict with session; then the specs gate | no ruling is missing |
| 7 | **The launcher's switch-over** | every code-reviewer page; its four callers move together ([README](../../islands/review/README.md#consumer-contracts)) |

- The first step that adds tests also adds the island's row in `scripts/diff-ci.sh` and its step in `ci.yaml`. The
  second is the operator's direct push.
- **Waits on the security design sitting**: every page of the security reviewer
  ([what is open](../spikes/security-review-in-the-loop.md#what-would-settle-it)). A hand-run trial comes before it. An
  item that builds any part of the security reviewer is not queue-ready.
- **Not this island's items**: retiring `re-review.sh`, retiring the global `review` workflow, the small repair of the ASVS
  lens, the launch page for `harness-run.sh`.

## Seams

| With | What crosses | State of the contract |
|---|---|---|
| scan | which pull request, the argv, the exit code; [five rules both sides must state alike](../spikes/island-ladder/review.md#the-scan-seam) | scan's half is written ([review-reflex.md](../../islands/scan/specs/review-reflex.md)); review's is not. Scan's merge-commit definition is adopted |
| launch | admission, its answers, release, the harness run | written for admission ([admission.md](../../islands/launch/specs/admission.md)); ⚑ gap for the harness run |
| gateway | `/sessions`, outcome | written ([sessions.md](../../gateway/specs/endpoints/sessions.md)) |
| pod boot, clone, git token, image pins | one shared boot, kept as copies today | ⚑ gap: no page; the largest seam by co-change |
| the specs evidence pack | the run metadata the pack reads | ⚑ gap |
| the scan's harvest | where an advisory finding must stand to be kept | ⚑ gap: ruled 2027-01-02 that it is kept without a container too, not built |

## Known faults of the old members

Inputs for the pages: a comparison will meet them, and each is a likely `old` ruling. They live in `agents/`, so a fix
before the rebuild is the agent-loop island's. **Reproduced** = run with a failing case; **read** = seen in the source,
not run; neither says it changed a real review.

| Fault | How known |
|---|---|
| The burnt-budget gate does not fire on a partly burnt budget: the recording rule has no `bool`, so it stores the error ratio, and `slo-teeth.sh` asks for `== 1` | reproduced (promtool) |
| A merge commit titled by hand makes the exit contract report no terminal after a real verdict | reproduced, with a control |
| An unreadable changed-file list reads as "no path escapes the footprint" | reproduced (stubs) |
| An approval GitHub moved onto a rebased commit counts for the code reviewer and not for the specs reviewer | reproduced (classify block, hand-written input) |
| A failed read of an issue's parent gives container `none`, the stricter answer; the code's own comment wants `unknown` | read |
| A failed label or file read attaches no lens and says nothing, also for the two blocking lenses | read |
| The silent-dedup record is lost: the prompt and the pod name it by two different process ids | read |
| A goal pull request on the reflex's path runs with an empty rubric when the repo has no goal rubric | read; ruled 2027-01-02 |
| The reviewer pod's command argument is near the size limit, with no guard | as written in [meta-state](../agents/meta-state.md); not measured |

## Sources

| question | read | note |
|---|---|---|
| Which pages and ids are proposed, and which are written | [`islands/review/specs/README.md`](../../islands/review/specs/README.md) §Index | rows are copied from a page, never re-authored; today one page exists, `own-verdict` |
| Whether the live claim lists the specs root | `kubectl get agentstacks.platform.teststuff.net platform -o json`, `.spec.repos[].extraSpecs`; declared in [`agentstack.yaml`](../../agents/fixer/openrouter-operator/agentstack.yaml) | the merged file is not the live claim until ArgoCD has synced it |
| What the old member does on the same case | `bash agents/replay/run.sh agents/replay/fixtures/<family>` | read-only |
| Which recorded worlds already hold a fact | [`islands/scan/specs/worlds/README.md`](../../islands/scan/specs/worlds/README.md), `ls islands/scan/specs/worlds/ islands/launch/specs/worlds/` | a world answers only the exact read it holds |
| Who calls an old member | [README §Consumer contracts](../../islands/review/README.md#consumer-contracts) | a caller added since is found by `grep -rn 'reviewer-session.sh' agents islands argocd` |
| The operator's rulings on this island | [README §Rulings](../../islands/review/README.md#rulings-the-frame-stands-on), [the security spike](../spikes/security-review-in-the-loop.md#ruled-2027-01-02) | not reopened by a sitting |
| Limits, grants, live values, alert rules | the agent loop's: [agent-loop.md §Sources](agent-loop.md#sources) | an item that turns on one is the agent-loop island's |

No row here is a series an experiment may read: a body on this island carries `Experiment: none` ([intake rules](../../islands/intake/rules/intake.md) §Experiment).

Never: `docs/agents/` as a corpus; an edit under `agents/**` other than a switch-over child's caller lines.

## What a ride can do

- **Recipe**: [`.agents/fix.yaml`](../../.agents/fix.yaml) (a `task/build` item: [`.agents/build.yaml`](../../.agents/build.yaml)).
  A `Touches` reaching `islands/review/specs` gets the pinned spec process mounted (the claim's `extraSpecs`).
- **Write tier** (`classify_touches` in [`agents/footprint.sh`](../../agents/footprint.sh), run 2027-01-02):
  `islands/review/**` and `docs/intake/**` = `machine-merge`; `agents/reviewer-session.sh` = `codeowner-merge`.
- **Gates**: `pr-open` runs `devbox run pr-gate` — the CI gates the diff selects
  ([`scripts/diff-ci.sh`](../../scripts/diff-ci.sh)) plus `scan-secrets`. The island's suite is `bash islands/review/scripts/ci.sh`.
- **Reach**: the repo's one claim block — [agent-loop.md §What a ride can do](agent-loop.md#what-a-ride-can-do).
- **Worlds come from public repos only.** The specs reviewer also serves a private repo; a row about it is an override on
  a homelab recording.
- **Not reachable, so intake reads it and writes it into the body**: anything live outside namespace `homelab`, a
  reviewer pod included.
