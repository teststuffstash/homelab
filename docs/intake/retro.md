# Island facts — the retro island (fresh build)

> The §Island facts block for the **retro** island — a component to be BUILT FRESH under
> [`islands/retro/`](../../islands/retro/README.md) beside the old code it replaces; its
> daily `reconcile` run and weekly `publish` are live ([switch-over.md](../../islands/retro/specs/switch-over.md)), the rest is
> read by nothing live. The rules are ONE home — [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md); this
> file holds only the island's facts, under `## Sources` the island's own rows of its §What you read
> table, and under `## What a ride can do` the recipe, write tier, gates and reach. Island index:
> [`islands/README.md`](../../islands/README.md).

Body shape: spec

- **Repo** `teststuffstash/homelab`; island root `islands/retro/` (provisional location — the
  operator picks the final home); specs `islands/retro/specs/` (`RETRO-` ids, contract pages +
  sibling `*.schema.json`, worlds under `specs/worlds/`, the spine use case under
  `specs/use-cases/`). A tests root (`tests/`), its suite (`scripts/ci.sh`, `scripts/evidence.sh`) and first code (`src/retro_island/`) exist; no deploy surface exists — what is there today is the third row of `## Sources` below.
- **Membership** — every `Touches` entry under `islands/retro/`, or a title starting
  `retro island:`. An item on the OLD retro (`retro_*.py`, `retro-session.sh`) — its `Touches` under
  `agents/` — is the agent-loop island's ([agent-loop.md](agent-loop.md)), not this one.
- **Selectable**: `islands/intake/scripts/intake-select.sh` has the row — `--island retro` selects on the
  title and the `islands/retro/` prefix, ahead of agent-loop in precedence.
- **Read set** = [`islands/retro/README.md`](../../islands/retro/README.md) +
  [`islands/retro/specs/README.md`](../../islands/retro/specs/README.md) + the page an item names
  (+ its schema). The old member the item replaces (`agents/retro_activity.py`, `retro_pipeline.py`, `retro_findings.py`, `retro_queue.py`, `retro_guard_expr.py`, `retro-session.sh`, …) may be read to explain a
  difference the comparison shows — never as the source of a component, and never edited. Never `docs/agents/` as a corpus (the design-agents read is operator-typed
  only; [`agents/jail-seat-card.md`](../../agents/jail-seat-card.md) §Design questions) — a design
  doc a page links on first use is read at that section only. A fact outside this set that the
  decision stands on is read with the narrowest GET (intake.md §What you read); any other goes
  under `Unverified`, never a wider read.
- **Built from the specs, never copied** — the four rules are [islands/README.md §Built from the specs](../../islands/README.md#built-from-the-specs-never-copied):
  the page's rows are the test source, worlds are recorded whole, new components are Python, and
  replay is a comparison. A `queue`/`goal` body that asks a worker to match, port or carry over an
  old member is not queue-ready.
- **The evidence pack names its rules** — a `queue`/`goal` body whose acceptance adds a requirement to
  the lists of requirements with labelled cases has `islands/retro/scripts/evidence.sh` in `Touches`.
  The two lists are in [`islands/retro/specs/README.md`](../../islands/retro/specs/README.md#rules--the-pinned-process-and-what-this-island-adds), Rule 5,
  and [`islands/retro/README.md`](../../islands/retro/README.md#open), §Open: their sentences say the
  listed rules are packed by that script, and the script names each packed rule itself (its `PAGES`
  entry and its summary loop).
- **The comparison** = the replay families the island's specs name per requirement
  (`retro-quiet-guard`, `retro-gateway-cell`, `retro-key/*`, `retro-cell-report/*`, `retro-harvest`, `retro-harvest-push`, `retro-push-belt`, `retro-activity-window`) — `agents/replay/fixtures/**`, **read-only** — plus the in-process suites `agents/retro-{activity,pipeline,findings}-test.py` (standalone test scripts of the OLD members, not fixtures: they are part of the comparison, never edited from here): each is run against the old member
  and the new component, and every difference gets a ruling (`spec` / `old` / `new`); equality is not
  required and is not the acceptance. A build item never edits a fixture (an existing
  assertion changed is a red flag, `agents/jail-subagent-card.md`). The runtime-read templates `docs/agents/retros/{BRIEF,CROSS-REVIEW,SERIES-BRIEF}.md` stay in place; reports under `docs/agents/retros/` are historical.
- **Evidence first**: no requirement is proven. Of the 28 in the spec index
  ([`islands/retro/specs/README.md`](../../islands/retro/specs/README.md)), 26 carry
  `🚧 WIP — no evidence pipeline yet` on their page's Status cell (4 of them `→ #3384`) and 2
  (`RETRO-KPI-BUCKET-A`, `RETRO-RANK-LEGACY`) carry `⚑ gap` alone (counted 2026-11-20). The tests
  root `islands/retro/tests/` exists: its `rule("RETRO-…")`-labelled tests (`RETRO-GUARD-EXPR`, `RETRO-REPORT-FLOOR`, under #3384; read 2026-11-23)
  take their cases from the page's rows over recorded worlds, run by `scripts/ci.sh` at `pr-open` and in required `ci` (#3391); nothing is published; a component row is queue-ready only once the evidence it would turn green
  can exist. Rows are COPIED from the page into the issue (`## Spec changes`), never re-authored.
- **Gate / deploy**: CI + the code reviewer, then the specs reviewer: homelab's claim lists
  `islands/retro/specs` under `extraSpecs` (#3379), so a PR touching it gets a rows review over
  this root. The claim's `extraSpecs` entry declares no `tests` root (the labelled tests under
  `islands/retro/tests/` exist, undeclared) and no evidence is published, so the review sees
  neither: an unproven row needs its `🚧 WIP → #<issue>` or `⚑ gap` mark. `gateway/scripts/spec_gate.py`
  reads `gateway/specs` only (no spec gate or join ratchet here). A worker whose `Touches:`
  reaches this root gets the pinned spec process mounted, versioned by `islands/retro/specs/README.md`. No image carries `islands/`.
- **Live on merge**: the retro workflows run a fresh `master` clone, so a merge under `islands/retro/src/` or
  `islands/retro/bin/` is in the next run of an action the entry point starts the island's member for
  ([switch-over.md](../../islands/retro/specs/switch-over.md): the list and the fallback flag, in
  `islands/retro/bin/member.sh`).
- **Switch-over is `seat`**, never `queue`/`goal`: making any live caller (a scan, a workflow, a
  launcher, a Sensor) read or call the new component — or retiring an old member — is a separate
  change the seat designs against the old component's slice.
- **Operator-only**: the island's final location; the switch-over decision; Goal admission
  (breaker #1); credential/App-permission changes; model/rail rulings; anything `.agents/**`,
  `.github/**`, `tofu/github/**` or CODEOWNERS.

## Sources

| question | read | note |
|---|---|---|
| What a requirement says, and its mark (`🚧 WIP → #<issue>`, `⚑ gap`) | [`islands/retro/specs/README.md`](../../islands/retro/specs/README.md) §Index, then the page it links at the requirement's heading (+ its sibling `*.schema.json`) | rows are copied from the page, never re-authored |
| Which worlds are recorded | `ls islands/retro/specs/worlds/` and [`worlds/README.md`](../../islands/retro/specs/worlds/README.md) | a row names its world; a world nobody recorded is recorder work, never a hand-written one |
| What exists of the island's code and tests | `ls islands/retro/ islands/retro/tests/` and [`islands/retro/README.md`](../../islands/retro/README.md) §Open; the suite is `islands/retro/scripts/ci.sh` | a component row is queue-ready only once the evidence it would turn green can exist |
| What the old member does on the same case | the replay family the requirement's index row names: `bash agents/replay/run.sh agents/replay/fixtures/<family>` (families: [`agents/replay/families.tsv`](../../agents/replay/families.tsv)) | read-only; the old member is `agents/retro_*.py`, `agents/retro-session.sh` |
| The island's limits, their live values, its alert rules, a capacity or grants ledger | its own series are `retro_island_*` on the pushgateway, its alert rules in [`argocd/resources/pushgateway/prometheusrule.yaml`](../../argocd/resources/pushgateway/prometheusrule.yaml). Limits and grants are the agent loop's: [agent-loop.md §Sources](agent-loop.md#sources) | an item that turns on a limit or a grant is the agent-loop island's |

No row here is a series an experiment may read: a body on this island carries `Experiment: none` ([intake rules](../../islands/intake/rules/intake.md) §Experiment).

Never: `docs/agents/` as a corpus; an edit under `agents/**`.

## What a ride can do

- **Recipe**: [`.agents/fix.yaml`](../../.agents/fix.yaml) (a `task/build` item: [`.agents/build.yaml`](../../.agents/build.yaml)).
  A `Touches` reaching `islands/retro/specs` gets the pinned spec process mounted (the claim's
  `extraSpecs`).
- **Write tier** (`classify_touches` in [`agents/footprint.sh`](../../agents/footprint.sh), run 2026-11-20):
  `islands/retro/**` and `docs/intake/**` = `machine-merge`. Anything under `agents/**` is
  `codeowner-merge` and **out of this island's scope** — the old members are never edited from
  an island item.
- **Gates**: `pr-open` runs `devbox run pr-gate` — the CI gates the diff selects plus `scan-secrets`; the map is
  [`scripts/diff-ci.sh`](../../scripts/diff-ci.sh).
  `islands/retro/**` selects the island's own suite (`islands/retro/scripts/ci.sh`, in the island's
  devbox), `py-compile-lint`, `docs-graph-lint` and `mermaid-lint`. Then CI, the code reviewer
  and the specs reviewer's rows review.
- **Reach**: the repo's one claim block — the list is [agent-loop.md §What a ride can do](agent-loop.md#what-a-ride-can-do).
  The island's `uv.lock` installs through `profile: python`; a `Touches` under `islands/retro/` is
  not a docker ride.
- **Not reachable, so intake reads it and writes it into the body**: anything live outside
  namespace `homelab`. A ride on this island works from the pages, the recorded worlds and the
  replay fixtures in its checkout; a cluster object or a wire answer the item needs is read by
  intake, or recording it is the item's own work.
