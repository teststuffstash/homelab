# Island facts — island intake

> The §Island facts block for the **intake** island — island intake itself
> ([`islands/intake/`](../../islands/intake/README.md)): the rules, the selector, the launcher, the
> wait and experiment reads. It is RUNNING code: every sitting of every island clones `master` and
> runs it, so a merged change is live at the next run. The rules are ONE home —
> [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md); this file holds only the
> island's facts, under `## Sources` the island's own rows of its §What you read table, and under
> `## What a ride can do` the recipe, write tier, gates and reach.

Body shape: spec

- **Repo** `teststuffstash/homelab`; island root `islands/intake/`; specs `islands/intake/specs/`
  (`INTAKE-` ids, worlds under `specs/worlds/`); the spec root's tests `islands/intake/specs-tests/`
  (its own devbox and uv project), their gate `islands/intake/scripts/ci.sh`. The running code's
  bash harness `islands/intake/tests/island-intake-test.sh` rides `deep-dig-test` and is not the
  spec root's evidence. The workflow manifest (`agents/coordinator/island-intake-argo.yaml`) and the
  alerts (`argocd/resources/pushgateway/prometheusrule.yaml`) lie outside the island's prefix.
- **Membership** — every `Touches` entry under `islands/intake/` or `docs/intake/intake.md`, or a
  title starting `intake island:`.
- **Two sides.** The *spec side* is a page under `specs/`, its cases under `specs-tests/`, a world:
  a row describes the sitting as it runs, and the item changes no script and no rule file. The
  *running side* is everything a live sitting executes or reads: `scripts/**` (except `ci.sh`),
  `rules/**`, `devbox.json`, `devbox.lock`, `tests/**`.
- **Specs over the running code** (operator, 2026-11-22,
  [island-ladder §Direction since the spike](../spikes/island-ladder/README.md#direction-since-the-spike)):
  a page is written from the script's header contract and the behaviour observed by running the
  script in a scratch tree; its rows are proven by `rule("INTAKE-…")` cases in `specs-tests/`
  that drive the real script. The rule files are not specified.
- **A running-side item is queue-ready only when the script it changes has a spec page with
  locally passing cases**, and its body names the rows the change moves. Until then it is the
  seat's PR.
- **Marks**: the forms `islands/intake/specs/README.md` §Rules spells under rule 5.
- **`seat`, always**: `rules/**` (they improve through the wait and escape records and the weekly
  digest, never through a ride); `devbox.json` and `devbox.lock` (every live sitting installs
  them); the manifest, the claim, `.github/**`, `.agents/**`, `tofu/github/**`, CODEOWNERS; a
  credential or App-permission change; the island's final location; the fresh build of intake.

## Sources

| question | read | note |
|---|---|---|
| What a requirement says, and its mark | [`islands/intake/specs/README.md`](../../islands/intake/specs/README.md) §Index, then the page's own requirement index (the `Status` cell) and the requirement's section | the mark's forms: that README, rule 5 |
| What a script promises | its header comment: `sed -n '1,/^set /p' islands/intake/scripts/<script>` (a `.py` script: its module docstring) | a row is written from the header and from running the script in a scratch tree (intake.md §A fact nothing holds); the body carries the commands |
| What the harness already covers of a script | `grep -n '^section ' islands/intake/tests/island-intake-test.sh` | a harness case is a source for a row's inputs, never the row's proof |
| Does the spec root's gate pass, and how many cases | `devbox run -- bash islands/intake/scripts/ci.sh` | prints the pytest count and `== intake island specs ci: green` |
| Which islands the scheduled run walks | `bash islands/intake/scripts/intake-select.sh --list-islands` | reads the checkout only |
| Which worlds are recorded | [`islands/intake/specs/worlds/README.md`](../../islands/intake/specs/worlds/README.md) | a world nobody recorded is recorder work, never a hand-written one |
| The sitting's gauges and alerts | the series `{__name__=~"island_intake_.*"}`; the alerts `IslandIntake*`, `IntakeExperiment*`, `IslandRulesDigestOverdue` in [`argocd/resources/pushgateway/prometheusrule.yaml`](../../argocd/resources/pushgateway/prometheusrule.yaml) | how a sitting runs a query: the LIVE READS block of [`sitting.sh`](../../islands/intake/scripts/sitting.sh) |
| What a sitting did | the receipts under `s3://agent-transcripts/homelab/intake-<island>-<day>/` | the ledger of what was ruled |

No row here is a series an experiment may read: a body on this island carries `Experiment: none`
([intake rules](../../islands/intake/rules/intake.md) §Experiment).

Never: `docs/agents/` as a corpus; another island's files.

## What a ride can do

- **Recipe**: [`.agents/fix.yaml`](../../.agents/fix.yaml) (a `task/build` item:
  [`.agents/build.yaml`](../../.agents/build.yaml)). A `Touches` reaching `islands/intake/specs`
  gets the pinned spec process mounted (the claim's `extraSpecs`).
- **Write tier** (`classify_touches` in [`agents/footprint.sh`](../../agents/footprint.sh), run
  2026-12-11): `islands/intake/**` and `docs/intake/**` = `machine-merge`; the manifest and the
  claim under `agents/**` = `codeowner-merge`; `.github/**` = `codeowner-author`.
- **Gates**: `pr-open` runs `devbox run pr-gate`; the map is
  [`scripts/diff-ci.sh`](../../scripts/diff-ci.sh). Every path under `islands/intake/`, every file
  directly under `agents/`, `docs/intake/**` and the gateway's alert rules
  (`argocd/resources/agent-gateway/prometheusrule.yaml`) select `-- bash islands/intake/scripts/ci.sh`
  — the sitting cases run the launcher from a copy of these paths, and the map row lists what else
  selects it; every path under `islands/intake/` also selects `deep-dig-test` (the harness). A changed `uv.lock` selects the
  lock-intake floor. Then CI, the code reviewer and the specs reviewer's rows review.
- **Reach**: the repo's one claim block — the list is
  [agent-loop.md §What a ride can do](agent-loop.md#what-a-ride-can-do). A `Touches` under
  `islands/intake/` is not a docker ride.
- **Not reachable, so intake reads it and writes it into the body**: anything live outside
  namespace `homelab` — the `island-intake` workflow and its pods, its Secrets, the live claims —
  and a GitHub answer nobody recorded (recording it is the item's own work, or the seat's when the
  read needs the sitting's identity).
