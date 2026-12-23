# Island facts — the scan island (fresh build)

> The §Island facts block for the **scan** island — a component to be BUILT FRESH under
> [`islands/scan/`](../../islands/scan/README.md) beside the old code it replaces; the members its [`specs/switch-over.md`](../../islands/scan/specs/switch-over.md) names run in production. The rules are ONE home — [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md); this
> file holds only the island's facts, under `## Sources` the island's own rows of its §What you read
> table, and under `## What a ride can do` the recipe, write tier, gates and reach. Island index:
> [`islands/README.md`](../../islands/README.md).

Body shape: spec

- **Repo** `teststuffstash/homelab`; island root `islands/scan/` (provisional location — the
  operator picks the final home); specs `islands/scan/specs/` (`SCAN-` ids, contract pages +
  sibling `*.schema.json`, worlds under `specs/worlds/`, the spine use case under
  `specs/use-cases/`). Code (`src/scan_island/`), a tests root (`tests/`), the recorder (`scripts/record_world.py`) and the recorded worlds (§Sources has the read that lists them) exist. The members [`specs/switch-over.md`](../../islands/scan/specs/switch-over.md) names run in production from `islands/scan/bin/`, behind `SCAN_ISLAND_FALLBACK` — that page is the one list of them and of each member's caller; a member it does not name is not deployed. Since 2026-12-23 the scan decision itself is one of them, for the platform stack: a change to `src/scan_island/scan/` is live at the next scan after its merge, and a body on it says how a wrong change would show there.
- **Membership** — every `Touches` entry under `islands/scan/`, or a title starting
  `scan island:`. An item on the OLD scan (`coordinator-scan.sh`) — its `Touches` under
  `agents/` — is the agent-loop island's ([agent-loop.md](agent-loop.md)), not this one.
- **Selectable**: `islands/intake/scripts/intake-select.sh` has the row — `--island scan` selects on the
  title and the `islands/scan/` prefix, ahead of agent-loop in precedence.
- **Read set** = [`islands/scan/README.md`](../../islands/scan/README.md) +
  [`islands/scan/specs/README.md`](../../islands/scan/specs/README.md) + the page an item names
  (+ its schema). The old member the item replaces (`agents/coordinator-scan.sh`, `coordinator-session.sh`, `update-pr-branch.sh`, `review-reflex.sh`, `major-handoff.sh`, … — the list in the README) may be read to explain a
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
  (`clause-coverage`, `queued-*`, `scan-*`, `c4c5-*`, `ci-red-*`, `changes-requested*`, `merge-conflict`, `arbitrate`, `fleet-*`, `goal*`, `doorbell`, `dispatch-phase`, `session-*`, `coordinator-*`, `updater`, `review-pick`, `reflex-*`, `c9-rearm`, `major-handoff`, `item-class*`, `scan-phase-marker`, `scan-wedge-alert`, `state-fp`, …) — `agents/replay/fixtures/**`, **read-only**: each is run against the old member
  and the new component, and every difference gets a ruling (`spec` / `old` / `new`); equality is not
  required and is not the acceptance. A build item never edits a fixture (an existing
  assertion changed is a red flag, `agents/jail-subagent-card.md`). The brief clauses the pages cite (`agents/coordinator/README.md`) stay the decision text.
- **Evidence first**: no requirement is proven. Of the 37 in the spec index
  ([`islands/scan/specs/README.md`](../../islands/scan/specs/README.md)), 36 carry
  `🚧 WIP → #<issue>` and every mark names an issue (the index holds which). The index row records
  `rule("SCAN-…")`-labelled tests in `islands/scan/tests/` for 12 of them: 10 run over recorded
  worlds — `SCAN-CLAUSE-GOAL` only for its trigger (b) hold — and the two `SCAN-SWITCH-*` rows run
  over stand-ins (no recorded world yet). The index lags the test tree: 13 more requirements have
  labelled tests their row does not record yet (25 ids in all — read
  `grep -rhoE '@rule\("SCAN-[A-Z0-9-]+' islands/scan/tests | sort -u`, never this line, to tell
  whether a requirement has tests); `SCAN-SIGNAL-REVERT` carries a dated `⚑ gap` alone (counted
  2026-11-30; the index is the count, this line is its summary). A component row is queue-ready only once the evidence it would turn green
  can exist. Rows are COPIED from the page into the issue (`## Spec changes`), never re-authored.
- **Gate / deploy**: CI + the code reviewer, then the specs reviewer: homelab's claim lists
  `islands/scan/specs` under `extraSpecs` (#3379), so a PR touching it gets a rows review over
  this root. The claim's `extraSpecs` entry declares no `tests` root (the labelled tests under
  `islands/scan/tests/` exist, undeclared) and the specs site's evidence is for browsing only, so the
  review sees neither: an unproven row needs its `🚧 WIP → #<issue>` or `⚑ gap` mark. `gateway/scripts/spec_gate.py`
  reads `gateway/specs` only (no spec gate or join ratchet here). A worker whose `Touches:`
  reaches this root gets the pinned spec process mounted, versioned by `islands/scan/specs/README.md`. **The members [`specs/switch-over.md`](../../islands/scan/specs/switch-over.md) names are live**: each caller that page names runs its member's entry point under `islands/scan/bin/` from the pod's clone of master, with the image's `python3` (3.11) and no install; `SCAN_ISLAND_FALLBACK` selects the old code. Nothing else under `islands/` is read live.
- **Switch-over is a `goal` on its own base**, one member at a time, once that member's replay
  comparison has every difference ruled: an entry point under `islands/scan/bin/` takes the old
  script's argv and exit codes, the live caller calls it, and ONE flag selects the old script
  (the fallback and the revert drill). Switch-over comes before polish — an unproven remainder
  keeps its `🚧 WIP` mark and is finished against production data
  ([drive brief §The operator's ruling](../../.claude/skills/island-drive/scan.md)). The child
  that edits the caller edits the member's live caller lines wherever they live
  ([islands/README.md §What every island shares](../../islands/README.md#what-every-island-shares-and-what-is-not-built)
  — `agents/**`, the brief, the AgentStack Composition); its body names them, and each line takes its
  file's lane as that section says (a CODEOWNERS path parks the PR for the [island drive](../glossary.md)'s
  codeowner read; a `pin-only-lint`-guarded file is the operator's direct push). Retiring an old
  member stays a separate, later change.
- **The island drive's, while the island is not live**: admitting the Goals a sitting files for
  this island, and re-ruling its own waits
  ([island-drive §What the drive may do alone](../../.claude/skills/island-drive/SKILL.md)).
- **Operator-only**: the island's final location; credential/App-permission changes; model/rail
  rulings; anything `.agents/**`, `.github/**`, `tofu/github/**` or CODEOWNERS; anything a
  revert PR does not undo.

## Sources

| question | read | note |
|---|---|---|
| What a requirement says, and its mark (`🚧 WIP → #<issue>`, `⚑ gap`) | [`islands/scan/specs/README.md`](../../islands/scan/specs/README.md) §Index, then the page it links at the requirement's heading (+ its sibling `*.schema.json`) | rows are copied from the page, never re-authored |
| Which worlds are recorded | `ls islands/scan/specs/worlds/` and [`worlds/README.md`](../../islands/scan/specs/worlds/README.md) | a row names its world; a world nobody recorded is recorder work, never a hand-written one |
| What exists of the island's code and tests | `ls islands/scan/ islands/scan/tests/` and [`islands/scan/README.md`](../../islands/scan/README.md) §Open; the suite is `islands/scan/scripts/suite.sh` | a component row is queue-ready only once the evidence it would turn green can exist |
| What the old member does on the same case | the replay family the requirement's index row names: `bash agents/replay/run.sh agents/replay/fixtures/<family>` (families: [`agents/replay/families.tsv`](../../agents/replay/families.tsv)) | read-only; the old member is `agents/coordinator-scan.sh` and the members the README lists |
| Where the loop's pods and workflows live | worker pods (`agent-homelab-issue-*`): namespace `homelab`; item session pods (`coordinator-homelab-issue-<n>`) and the `coordinate-*` workflows: namespace `platform-agents` | a ride's kube reads are bound to `homelab`; a `platform-agents` recording is made from the seat |
| Which Python a live caller runs the island on | the coordinator image (`node:26-bookworm-slim` + apt `python3`): Python 3.11, no `uv`, no devbox | an entry point a pod calls runs from the clone on that Python; the island's own gate runs the `uv.lock` Python |
| What the live scan decided and did | the `coordinate-*` pod's log in namespace `platform-agents`; a finished pod is soon gone, then Loki (tenant header `X-Scope-OrgID: platform-agents`, [loki-tenancy.md](../loki-tenancy.md)) | its first line of the island is `scan-island: member=scan impl=new`; `not-built` lines are the shadow run's only |
| Who wrote a comment the loop reads | `gh api "repos/<owner/repo>/issues/comments?since=<ISO time>&per_page=100"`, every page, field `user.type` | an App is `Bot`; a count says which repositories and since when |
| The order of an issue's events or comments | GitHub answers both oldest first, 100 to a page, and ignores `direction=desc` on an issue's events (read 2026-12-23) | "the newest" needs every page |
| When a clause last dispatched | `agent_dispatch_wake_clause_timestamp` in Prometheus | the Pushgateway keeps old groups: bound the age in the query |
| The island's limits, their live values, its alert rules, a capacity or grants ledger | the member report `scan_island_member_*` (group `job=scan_island_member`; `curl -s "$PROMETHEUS/api/v1/query" --data-urlencode 'query=scan_island_member_erred'`) and the alerts `ScanIslandMemberErred` and `ScanIslandDispatchRefusing` in [`argocd/resources/pushgateway/prometheusrule.yaml`](../../argocd/resources/pushgateway/prometheusrule.yaml) — the live members' only. The old member's are the agent loop's: [agent-loop.md §Sources](agent-loop.md#sources) | an item that turns on a live value is about the old member, and is the agent-loop island's |

No row here is a series an experiment may read: a body on this island carries `Experiment: none` ([intake rules](../../islands/intake/rules/intake.md) §Experiment).

Never: `docs/agents/` as a corpus; an edit under `agents/**` other than a switch-over child's caller lines.

## What a ride can do

- **Recipe**: [`.agents/fix.yaml`](../../.agents/fix.yaml) (a `task/build` item: [`.agents/build.yaml`](../../.agents/build.yaml)).
  A `Touches` reaching `islands/scan/specs` gets the pinned spec process mounted (the claim's
  `extraSpecs`).
- **Write tier** (`classify_touches` in [`agents/footprint.sh`](../../agents/footprint.sh), run 2026-11-20):
  `islands/scan/**` and `docs/intake/**` = `machine-merge`. Anything under `agents/**` is
  `codeowner-merge` and **out of this island's scope** — the old members are never edited from
  an island item; the one exception is a switch-over child's caller lines (above).
- **Gates**: `pr-open` runs `devbox run pr-gate` — the CI gates the diff selects plus `scan-secrets`; the map is
  [`scripts/diff-ci.sh`](../../scripts/diff-ci.sh).
  `islands/scan/**` selects the island's own suite (`islands/scan/scripts/suite.sh`, in the island's
  devbox), `py-compile-lint`, `docs-graph-lint` and `mermaid-lint`. Then CI, the code reviewer
  and the specs reviewer's rows review.
- **Reach**: the repo's one claim block — the list is [agent-loop.md §What a ride can do](agent-loop.md#what-a-ride-can-do).
  The island's `uv.lock` installs through `profile: python`; a `Touches` under `islands/scan/` is
  not a docker ride.
- **Not reachable, so intake reads it and writes it into the body**: anything live outside
  namespace `homelab`. A ride on this island works from the pages, the recorded worlds and the
  replay fixtures in its checkout; a cluster object or a wire answer the item needs is read by
  intake, or recording it is the item's own work.
