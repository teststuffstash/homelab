# Islands — agent-loop components built fresh

**Each directory here is a component built new to replace old loop code; most members now
run in production, with the old one as the fallback** — the way [`gateway/`](../gateway/README.md) replaced the old router. A README
(what it replaces, consumer contracts, read set, revert class) and a `specs/` root in the
[allure-behavior-snippets v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/RULES.md)
shape. **The `islands/` location is provisional** — the final home is the operator's
call. It sits outside `agents/` on purpose: the rules that bind that tree stay on the old code while
old and new run side by side. **What runs in production from here:** [`intake/`](intake/README.md), which is running code moved here, not a fresh
build, and the scan members [scan/specs/switch-over.md](scan/specs/switch-over.md) names (each with its
old member behind `SCAN_ISLAND_FALLBACK`), and the retro's daily `reconcile` run and weekly `publish`
([retro/specs/switch-over.md](retro/specs/switch-over.md), behind `RETRO_ISLAND_FALLBACK`), and the launch
island's launcher for every worker ride it can take ([launch/specs/launcher-switch.md](launch/specs/launcher-switch.md),
`launch/bin/launcher.sh`, behind `LAUNCH_ISLAND_RIDE_FALLBACK`) and its admission for the launches the old launcher
makes ([launch/specs/switch-over.md](launch/specs/switch-over.md), `launch/bin/member.sh`, behind
`LAUNCH_ISLAND_FALLBACK`); the other old members each README names are live and authoritative until a separate
switch-over change (a `seat` decision per island).

The pages were carved from the spike PR #3147 (`agents/islands/`, 2026-11-07/08), which rendered
what that branch's [`context-and-autonomy.md`](../docs/spikes/context-and-autonomy.md) (its C8
section — not on master) measured as separable pieces of the agent loop. They are written against the REDRAWN contracts
(§Interfaces — gateway `POST /sessions`, ADR-122's one machine block); every old-contract site is a
`⚑ gap` row, every unbuilt one `🚧 WIP`. What an island is: [docs/glossary.md](../docs/glossary.md)
("island"). Intake facts per island: [`docs/intake/`](../docs/intake/) — each a row in
`islands/intake/scripts/intake-select.sh`. A stack that wants island intake on its own repo reads
[`intake/CONTRACT.md`](intake/CONTRACT.md).

| Island | Prefix | Specs | Intake facts | What it owns |
|---|---|---|---|---|
| [scan](scan/README.md) | `SCAN-` | [specs/](scan/specs/README.md) | [scan.md](../docs/intake/scan.md) | the coordinator scan's decision + dispatch, the GitHub grammar, the updater, the review reflex, the major handoff, liveness signals |
| [launch](launch/README.md) | `LAUNCH-` | [specs/](launch/specs/README.md) | [launch.md](../docs/intake/launch.md) | the ride: dispatch params × recipe × claim → gateway admission → context bundle → pod env → outcome |
| [retro](retro/README.md) | `RETRO-` | [specs/](retro/specs/README.md) | [retro.md](../docs/intake/retro.md) | the weekly retro series: guard, pipeline, activity, cells, harvest, findings |
| [review](review/README.md) | `REVIEW-` | [specs/](review/specs/README.md) | [review.md](../docs/intake/review.md) | 🚧 frame only: three reviewer types — the code reviewer, the specs reviewer, and a new security reviewer |
| [intake](intake/README.md) | `INTAKE-` | [specs/](intake/specs/README.md) | [intake.md](../docs/intake/intake.md) | island intake as it runs today, moved into one directory (#3575): the rules, the selector, the launcher script, the tests |

`review` is **framed, nothing built**: its README, its index of proposed pages and its facts file exist, and every old
reviewer stays live. The IAC-G04 sentinel is not a member of it (operator, 2027-01-02). Not started: a fresh build of
`intake` (island intake, the deep dig, the responder) — the spike drafted it; it waits. The
[`intake/`](intake/README.md) row above is the running island intake in one place, not that build.

## What every island shares (and what is not built)

- **Evidence is the island's own tests root.** Replay (`agents/replay/`) emits no `rule()` labels
  and no Allure stories, so a requirement is `🚧 WIP` until the island's own tests root proves it.
  scan, launch and retro each have one (`islands/<island>/tests/`, run by its `scripts/ci.sh` at
  `pr-open` and in required `ci`, #3391), built under the four rules below; labelled rows cover
  only part of each page (each requirement index says which).
- **A rows review, no evidence.** homelab's claim lists each island's `specs/` under `extraSpecs`
  (#3379): a PR touching `islands/<island>/specs` gets the specs reviewer's rows review over that
  root, and a worker whose `Touches:` reaches it gets the pinned spec process mounted, versioned by
  that root's `README.md`. The claim declares no tests root for these entries and the pack carries no evidence, so an
  unproven row needs its `🚧 WIP → #<issue>` or `⚑ gap` mark.
- **A browsable site, for an island that opts in.** [`scripts/specs-site.sh`](scripts/specs-site.sh)
  renders an island's README + `specs/` the way the gateway's site does — each rule's tables joined
  to the island's own suite run, linking into that run's Allure report — and publishes it to
  `https://<island>-specs.homelab.teststuff.net` (LAN/VPN; PR previews at `/pr-<N>/`). Opting in is
  a `mkdocs.yml` beside `specs/`, a bucket and a route; scan is the first
  ([scan-specs.homelab.teststuff.net](https://scan-specs.homelab.teststuff.net)). The site is for
  readers: the specs reviewer's pack still carries no evidence for these roots.
- **No spec gate / join ratchet** over these roots (`gateway/scripts/spec_gate.py` resolves its
  root from its own location — `gateway/specs` only).
- **Write tier:** `classify_touches islands/…` = `machine-merge` (verified 2026-11-14).
- **A switch-over edits its member's live callers.** When an island puts a member into production, its
  own switch-over child edits every live caller line of that member, wherever the line lives (`agents/**`,
  the coordinator brief, the AgentStack Composition, an Argo manifest). The entry point keeps the old
  member's interface (argv, exit codes, output), so the caller only repoints. The fallback flag selects the old member, and a
  stack gate may limit the change to the stacks the Goal names. The child never edits the old member's
  logic, a replay fixture or another island's component: that is a change to another owner's code,
  not a caller line, and it goes to that owner's intake. A line's lane is the file's: one on a
  [CODEOWNERS](../CODEOWNERS) path parks the PR for that read; one in a file
  [`scripts/pin-only-lint.sh`](../scripts/pin-only-lint.sh) guards (`GUARDED=`, e.g.
  `agents/coordinator/reflexes-argo.yaml`) cannot land through a PR at all, so that line is the
  operator's direct push, read first through `/seat-review`. When to switch over stays each
  island's decision (its facts file).
  A caller is a consumer of the seam ([context-and-autonomy.md §Direction](../docs/spikes/context-and-autonomy.md#direction-operator-2026-10-05--recorded-not-decided-here)),
  so its owner is not asked first.

## Built from the specs, never copied

An island is a rebuild, not a port. Four rules bind every item on every island:

1. **The page's rows are the test source.** One `rule()`-labelled case per requirement row, its
   inputs and expected cells taken from the page. A component's interface comes from the page's
   inputs and its schema — never from an old member's shell variables, function names or block
   layout. A new file that reproduces an old member's text is a blocking finding.
2. **Worlds are recorded whole.** A world holds the full answer of the surface it stands for
   (GitHub, the gateway, Prometheus), recorded from the live surface with credentials removed —
   from public repos only. The reader parses it strictly: a missing field is an error, never a
   default. The page renders only the fields a row reads. A hand-written supplier answer validates
   against the supplier's schema. Where no recording exists the row is `⚑ gap`, and the recorder
   or the world is the item that comes before the component. **Any island may read any island's
   world** (operator, 2027-01-02): access is not the boundary. The reader follows the rules the
   world was made under — how it was recorded, what was removed, which fields are whole and which
   are overrides — as its owning island states them, and those may differ from its own island's.
   A world whose making is stated nowhere is a `⚑ gap` for the reader: the statement comes first.
3. **New components are Python** (ADR-113: logic is Python), with their own test hooks.
4. **Replay is a comparison, not the gate.** The replay families a page names
   (`agents/replay/fixtures/**`, read-only) run against the old member and the new component;
   every difference gets a ruling in the PR — `spec` (the page is wrong: fix the page), `old` (the
   old member is wrong: the page says so) or `new` (the component is wrong: fix it). An unruled
   difference blocks; equality with the old member is not required and is not the acceptance.

The old members are read to explain a difference, never as the source of a component.
