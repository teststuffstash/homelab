# Island facts — the launch island (fresh build)

> The §Island facts block for the **launch** island — a component to be BUILT FRESH under
> [`islands/launch/`](../../islands/launch/README.md) beside the old code it replaces. The part that runs live is named under
> **Live on merge** below. The rules are ONE home — [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md); this
> file holds only the island's facts, under `## Sources` the island's own rows of its §What you read
> table, and under `## What a ride can do` the recipe, write tier, gates and reach. Island index:
> [`islands/README.md`](../../islands/README.md).

Body shape: spec

- **Repo** `teststuffstash/homelab`; island root `islands/launch/` (provisional location — the
  operator picks the final home); specs `islands/launch/specs/` (`LAUNCH-` ids, contract pages +
  sibling `*.schema.json`, worlds under `specs/worlds/`, the spine use case under
  `specs/use-cases/`). A tests root (`tests/`), its suite (`scripts/ci.sh`) and the code (`src/launch/`, entry points in `bin/`) exist; what is there today is the third row of `## Sources` below.
- **Membership** — every `Touches` entry under `islands/launch/`, or a title starting
  `launch island:`. An item on the OLD launcher (`agent-session.sh`) — its `Touches` under
  `agents/` — is the agent-loop island's ([agent-loop.md](agent-loop.md)), not this one. One that can
  wait is forwarded here ([ADR-178](../adr.md)): rule it as a row or a gap of the page that holds the
  behaviour, and never as an edit under `agents/`.
- **Selectable**: `islands/intake/scripts/intake-select.sh` has the row — `--island launch` selects on the
  title and the `islands/launch/` prefix, ahead of agent-loop in precedence.
- **Read set** = [`islands/launch/README.md`](../../islands/launch/README.md) +
  [`islands/launch/specs/README.md`](../../islands/launch/specs/README.md) + the page an item names
  (+ its schema). The old member the item replaces (`agents/agent-session.sh`, `gateway-admit.sh`, `pr-open.sh`, `recipe-lint.sh`, `estimate_budget.py`, `model_id.py`) may be read to explain a
  difference the comparison shows — never as the source of a component, and never edited. Never `docs/agents/` as a corpus (the design-agents read is operator-typed
  only; [`agents/jail-seat-card.md`](../../agents/jail-seat-card.md) §Design questions) — a design
  doc a page links on first use is read at that section only. A fact outside this set that the
  decision stands on is read with the narrowest GET (intake.md §What you read); any other goes
  under `Unverified`, never a wider read.
- **Built from the specs, never copied** — the four rules are [islands/README.md §Built from the specs](../../islands/README.md#built-from-the-specs-never-copied):
  the page's rows are the test source, worlds are recorded whole, new components are Python, and
  replay is a comparison. A `queue`/`goal` body that asks a worker to match, port or carry over an
  old member is not queue-ready.
- **The comparison** = the replay families the island's specs name per requirement
  (`gateway-*`, `context-prefetch*`, `env-card-*`, `base-arm-*`, `major-arm-guard-*`, `goal-budget-*`, `harness-*`, `strike-*`, `argv-*`, `specs-process`, `image-volumes`, `run-phase-metric`, …) — `agents/replay/fixtures/**`, **read-only**: each is run against the old member
  and the new component, and every difference gets a ruling (`spec` / `old` / `new`); equality is not
  required and is not the acceptance. A build item never edits a fixture (an existing
  assertion changed is a red flag, `agents/jail-subagent-card.md`). The supplier contract is the gateway's ([`gateway/specs/endpoints/sessions.md`](../../gateway/specs/endpoints/sessions.md)) — consumed, never re-declared; `agents/ground-rules.md` and the `.agents/` recipes are read in place.
- **Evidence first**: a requirement's mark is the Status cell in its page's `## Requirement index`; the page is found through
  the spec index ([`islands/launch/specs/README.md`](../../islands/launch/specs/README.md)). The marks are read there and counted nowhere else. The tests
  under `islands/launch/tests/` are `rule("LAUNCH-…")`-labelled and
  take their cases from the page's rows over recorded worlds, run by `scripts/ci.sh` at `pr-open` and in required `ci` (#3391); nothing is published; a component row is queue-ready only once the evidence it would turn green
  can exist. Rows are COPIED from the page into the issue (`## Spec changes`), never re-authored.
- **Gate / deploy**: CI + the code reviewer, then the specs reviewer: homelab's claim lists
  `islands/launch/specs` under `extraSpecs` (#3379), so a PR touching it gets a rows review over
  this root. The claim's `extraSpecs` entry declares no `tests` root (the labelled tests under
  `islands/launch/tests/` exist, undeclared) and no evidence is published, so the review sees
  neither: an unproven row needs its `🚧 WIP → #<issue>` or `⚑ gap` mark. `gateway/scripts/spec_gate.py`
  reads `gateway/specs` only (no spec gate or join ratchet here). A worker whose `Touches:`
  reaches this root gets the pinned spec process mounted, versioned by `islands/launch/specs/README.md`. No image or manifest carries `islands/launch/`.
- **Live on merge**: the launcher pods and the seat run a fresh or shared `master` checkout, so a merge under
  `islands/launch/src/` or `islands/launch/bin/` is in the next launch, through two callers.
  `agents/gateway-admit.sh` asks `bin/member.sh` first on every bound admission
  ([switch-over.md](../../islands/launch/specs/switch-over.md)). `agents/agent-session.sh` sources `bin/launcher.sh`, which
  gives every ride the island can make to the launch run, from the pre-flight to the ride's end; under the fallback it
  compares the two pods instead ([launcher-switch.md](../../islands/launch/specs/launcher-switch.md)). Which side serves is the default at the top of each
  script (`LAUNCH_ISLAND_FALLBACK_DEFAULT`, `LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT`; `0` = the island). The card
  (`bin/card.sh`) has no live caller; the island's card itself is in every recipe ride the island makes. A body whose `Touches` reaches `src/` or `bin/` says what the change does to a live
  launch, and waits while [#5021](https://github.com/teststuffstash/homelab/issues/5021) holds a comparison window.
- **Switch-over is `seat`**, never `queue`/`goal`: making any live caller (a scan, a workflow, a
  launcher, a Sensor) read or call the new component — or retiring an old member — is a separate
  change the seat designs against the old component's slice.
- **Operator-only**: the island's final location; the switch-over decision; Goal admission
  (breaker #1); credential/App-permission changes; model/rail rulings; anything `.agents/**`,
  `.github/**`, `tofu/github/**` or CODEOWNERS.

## Sources

| question | read | note |
|---|---|---|
| What a requirement says, and its mark (`🚧 WIP → #<issue>`, `⚑ gap`) | [`islands/launch/specs/README.md`](../../islands/launch/specs/README.md) §Index, then the page it links at the requirement's heading (+ its sibling `*.schema.json`) | rows are copied from the page, never re-authored |
| Which worlds are recorded | `ls islands/launch/specs/worlds/` and [`worlds/README.md`](../../islands/launch/specs/worlds/README.md) | a row names its world; a world nobody recorded is recorder work, never a hand-written one. A ride records a GitHub world with `islands/launch/scripts/record_gh_world.py`: the worker's egress baseline allows `api.github.com` (`argocd/resources/agentstack/composition.yaml`) |
| What exists of the island's code and tests | `ls islands/launch/ islands/launch/tests/` and [`islands/launch/README.md`](../../islands/launch/README.md) §Open; the suite is `islands/launch/scripts/ci.sh` | a component row is queue-ready only once the evidence it would turn green can exist |
| What the old member does on the same case | the replay family the requirement's index row names: `bash agents/replay/run.sh agents/replay/fixtures/<family>` (families: [`agents/replay/families.tsv`](../../agents/replay/families.tsv)) | read-only; the old member is `agents/agent-session.sh` and the members the README lists |
| The island's limits, their live values, its alert rules, a capacity or grants ledger | its own series are `launch_island_*` on the pushgateway, its alert rules in [`argocd/resources/pushgateway/prometheusrule.yaml`](../../argocd/resources/pushgateway/prometheusrule.yaml). Limits and grants are the agent loop's: [agent-loop.md §Sources](agent-loop.md#sources) | an item that turns on a limit or a grant is the agent-loop island's |

No row here is a series an experiment may read: a body on this island carries `Experiment: none` ([intake rules](../../islands/intake/rules/intake.md) §Experiment).

Never: `docs/agents/` as a corpus; an edit under `agents/**`.

## What a ride can do

- **Recipe**: [`.agents/fix.yaml`](../../.agents/fix.yaml) (a `task/build` item: [`.agents/build.yaml`](../../.agents/build.yaml)).
  A `Touches` reaching `islands/launch/specs` gets the pinned spec process mounted (the claim's
  `extraSpecs`).
- **Write tier** (`classify_touches` in [`agents/footprint.sh`](../../agents/footprint.sh), run 2026-11-20):
  `islands/launch/**` and `docs/intake/**` = `machine-merge`. Anything under `agents/**` is
  `codeowner-merge` and **out of this island's scope** — the old members are never edited from
  an island item.
- **Gates**: `pr-open` runs `devbox run pr-gate` — the CI gates the diff selects plus `scan-secrets`; the map is
  [`scripts/diff-ci.sh`](../../scripts/diff-ci.sh).
  `islands/launch/**` selects the island's own suite (`islands/launch/scripts/ci.sh`, in the island's
  devbox), `py-compile-lint`, `docs-graph-lint` and `mermaid-lint`. Then CI, the code reviewer
  and the specs reviewer's rows review.
- **Reach**: the repo's one claim block — the list is [agent-loop.md §What a ride can do](agent-loop.md#what-a-ride-can-do).
  The island's `uv.lock` installs through `profile: python`; a `Touches` under `islands/launch/` is
  not a docker ride.
- **Not reachable, so intake reads it and writes it into the body**: anything live outside
  namespace `homelab`. A ride on this island works from the pages, the recorded worlds and the
  replay fixtures in its checkout; a cluster object or a wire answer the item needs is read by
  intake, or recording it is the item's own work.
