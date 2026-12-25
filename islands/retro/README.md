# retro — the platform's weekly self-improvement island

**This directory is the starting CONTRACT of a component to be built fresh, not a description of
running code.** The retro island will be written new under `islands/retro/`, beside the old
scripts it replaces — the way [`gateway/`](../../gateway/README.md) replaced the old router —
against the pages in [specs/](specs/README.md). The location is **provisional** (the final home is
the operator's call). The files under [What this replaces](#what-this-replaces--still-live) are
the running retro and stay authoritative, member by member, until the change that switches each over.
**Live from here:** the daily `reconcile` run and the weekly harvest's `publish`, through [`bin/pipeline.sh`](bin/pipeline.sh) with the old
script behind `RETRO_ISLAND_FALLBACK` ([specs/switch-over.md](specs/switch-over.md), #5020). Carved from the spike PR #3147 (`agents/islands/retro/`,
2026-11-07/08); index: [islands/README.md](../README.md).

What the running retro does today, which the new build must keep doing:
The retro reads what the agent fleet did last week and proposes how the process should change. A
deterministic half collects GitHub activity every 30 minutes and windows the task ledger; once a week
per **series** (the platform's own on Mondays, oracle's `feedback-triage` on Wednesdays) a guard
freezes one evidence bundle, one or two LLM cells — each a harness, its model served by the
agent-gateway for role `retro` — write reports, and a harvest files them in git and advances the
series' published window. Each report carries candidate findings; they are deduplicated and
reconciled against live GitHub daily, and become issues only through the seat's explicit acceptance
act. History goes to git and the bucket; GitHub gets only actionable work. Design and its rulings:
[docs/agents/observability-and-retro.md](../../docs/agents/observability-and-retro.md) §Part B. The contract: [specs/](specs/README.md).

## What this replaces — still live

The old members — the running retro. A build reads them to explain a difference, never as its source
([Built from the specs](../README.md#built-from-the-specs-never-copied); their tests and replay fixtures are the comparison); this directory edits none of them:

| kind | files |
|---|---|
| scripts | `agents/retro_activity.py` (collector + score), `agents/retro_pipeline.py` (store, window, bundle, publish, reconcile/accept entry), `agents/retro_findings.py` (candidates → finding state), `agents/retro_queue.py` (acceptance act), `agents/retro_guard_expr.py` (PromQL verdict), `agents/retro-session.sh` (cell launcher), `agents/retro-project.sh` (stack → ride namespace), `agents/retro-report-floor.sh` (the report definition), `agents/retro-rank.py` (legacy ranker — no live caller, [RETRO-RANK-LEGACY](specs/activity.md#retro-rank-legacy)) |
| tests | `agents/retro-activity-test.py`, `agents/retro-pipeline-test.py`, `agents/retro-findings-test.py`, `agents/retro-cadence-test.sh` (runs the three), `agents/retro-rank-test.sh`; `devbox.json` task `retro-test`; `scripts/diff-ci.sh` row `retro-test` |
| manifests | `agents/coordinator/retro-argo.yaml` (WorkflowTemplate `retro-session` + CronWorkflows `retro-session`, `retro-feedback-triage`), `agents/coordinator/retro-activity-argo.yaml` (`retro-activity` + `retro-activity-collect` */30 + `retro-findings-reconcile` 07:30), `agents/coordinator/retro-git.yaml` (the read-only fleet token) — all listed in `agents/coordinator/kustomization.yaml` |
| runtime-read templates (stay in place) | `docs/agents/retros/BRIEF.md`, `docs/agents/retros/CROSS-REVIEW.md`, `docs/agents/retros/SERIES-BRIEF.md` — `retro-session.sh` substitutes them; the rest of `docs/agents/retros/` is the series' output, historical, never edited |
| detector | `RetroReportOverdue` in `argocd/resources/pushgateway/prometheusrule.yaml` (a shared file — the retro owns the three rules `RetroReportOverdue`, `RetroIslandMemberErred` and `RetroReconcileStale` in it) + `argocd/resources/pushgateway/retro-report.promtool-{rules,test}` |
| replay fixtures | `agents/replay/fixtures/retro-quiet-guard`, `retro-gateway-cell`, `retro-key/*`, `retro-cell-report/*`, `retro-harvest`, `retro-harvest-push`, `retro-push-belt`, `retro-activity-window`, `retro-rank-snapshot-exclusion` |
| fixtures it shares with the launch island | `retro-gh-token-env/*`, `retro-pg-env` (pin `agent-session.sh`'s rendering of `RETRO_GH_SECRET` / `RETRO_PG_SECRET`), `argv-payload/retro-handoff` (pins the argv ceiling at the retro hand-off) — the code is the launch island's |

Not members, though named alike: `agents/ledger.py` + the `ledger-reflex` (the emitter the retro
reads — shared observability, `docs/agents/observability-and-retro.md` §B1), the `skill-retro` jail
skill, `agents/meta-needs-attention.sh`'s `retro-batch` container rule.

## Contracts

The contracts the new build must honour — today's consumers of the old members, which must not
notice the switch-over.

**Consumes**

| what | from | how |
|---|---|---|
| `POST /sessions` for role `retro` (caller `agent-coordinator:agent-coordinator`, bind into the ride namespace) | the gateway island — [`gateway/specs/endpoints/sessions.md`](../../gateway/specs/endpoints/sessions.md), [`access.md`](../../gateway/specs/access.md) | through `agent-session.sh` + `agents/gateway-admit.sh` (`AGENT_GATEWAY=sessions`); the served model comes back on the ride log's dispatch line |
| the ride itself (pod, env rendering, `RETRO_GH_TOKEN`, `PGUSER`/`PGPASSWORD`, `pr-open`) | the launch island — `agents/agent-session.sh` | `--harness`, `--task`, `--run`; the old-proxy branch also `--model`, `--openrouter-secret` |
| the task ledger `s3://agent-transcripts/_ledger.jsonl` | the ledger emitter — `agents/ledger.py` | read whole, windowed by `ts` ([RETRO-LEDGER-WINDOW](specs/pipeline.md#retro-ledger-window)) |
| GitHub activity (issues, timelines, reviews, check runs, agent-summary markers) | GitHub via `retro-git` (read-only) | [RETRO-ACTIVITY-COLLECT](specs/activity.md#retro-activity-collect) |
| repo scope | the AgentStack claims (live) over `agents/stacks.json` | `kubectl get agentstacks` |
| a series' guard gauge | Prometheus (`oracle_feedback_untriaged_oldest_age_seconds`, oracle's exporter) | [RETRO-GUARD-EXPR](specs/guard.md#retro-guard-expr) |
| the machine-block parser | `agents/issue_body.py` (ADR-122) | `parse_block`, `get` |

**Exposes**

| what | to | contract |
|---|---|---|
| reports `docs/agents/retros/<date>-<series>-rN-<model>.md` via a PR | the operator, the next run's numbering | [harvest.md](specs/harvest.md) |
| `_retro/<series>/{checkpoint,findings,decisions,…}.json`, `_retro/activity.json` | the seat, the next run | [pipeline.md](specs/pipeline.md), [findings.md](specs/findings.md) |
| `retro_report_last_success_timestamp{job="platform-retro",series,outcome?}` | `RetroReportOverdue` | [RETRO-BELT](specs/harvest.md#retro-belt) |
| `retro_island_member_{last_run_timestamp_seconds,last_exit_code,erred}{member,series,impl}` | `RetroIslandMemberErred`, `RetroReconcileStale` | [RETRO-SWITCH-REPORT](specs/switch-over.md#retro-switch-report) |
| accepted findings as issues (`agent-fix` + `agent/queued`, bound to `retro-batch: <series>-rN`) | the stack loops | [RETRO-ACCEPT-QUEUE](specs/findings.md#retro-accept-queue) |
| a named series' PR on its stack repo (e.g. oracle-fleet's rules PR) | the stack | its brief, `pr-open` (ADR-157) |

## Read set

A session building this island loads: this README, [specs/](specs/README.md) (≈ 60 KB with
schemas), the one page its change touches, the fixture or suite its requirement names (read-only —
the comparison) and the old member file it replaces (read to explain a difference). Then, only if the
change reaches them: [docs/agents/observability-and-retro.md](../../docs/agents/observability-and-retro.md)
§Part B (the design and its rulings), `gateway/specs/endpoints/sessions.md` §GW-SESSIONS-ADMIT (a
cell-path change), `docs/agents/issue-authoring.md` §The lineage contract (a queue/batch change),
`docs/adr.md` ADR-103 (the KPI), ADR-146 (stack series), ADR-157 (a series PR). Not
`docs/agents/` wholesale.

## Revert class

**Today:** the WorkflowTemplate `retro-activity` starts `bin/pipeline.sh` from its pod's fresh `master`
clone: the island's `reconcile`, and the old script for `collect`. The harvest of `retro-session` starts
the island's `publish` the same way. The revert is a **revert PR** or the one
line `RETRO_ISLAND_FALLBACK_DEFAULT=1` in `bin/member.sh`, in force from the next run; a week fired again
while its report PR is open takes the template's `fallback=1` instead ([RETRO-SWITCH-SELECT](specs/switch-over.md#retro-switch-select)).
The old members run from a fresh `git clone --depth 1 -b master` inside the pod (the cells then
check out the bundle's `source_revision`), so a bad change to them also reverts by a **revert PR**;
the image `registry.teststuff.net/agent-coordinator` is referenced **untagged** in all four
templates (it floats) and reverts only by rebuilding it. The detector is `RetroReportOverdue`
(silence > 7 d + 3 h per series); a failed run is otherwise visible only as a Failed workflow.
**At switch-over** (a later, separate change — `seat`): the new component keeps that detector.

## Open

- The specs get a rows review but no evidence: homelab's claim lists `islands/retro/specs` under
  `extraSpecs` (#3379), with no tests root declared, so an unproven row needs its `🚧 WIP` / `⚑ gap` mark.
- Evidence is local and partial: `tests/` (run by `scripts/ci.sh` at `pr-open` via `diff-ci` and in
  required `ci`, #3391) carries `rule()`-labelled cases for `RETRO-GUARD-BUSY`, `RETRO-GUARD-LEDGER`, `RETRO-GUARD-EXPR`, `RETRO-GUARD-QUIET`,
  `RETRO-GUARD-RUN`, `RETRO-REPORT-FLOOR`, `RETRO-HARVEST-NAME`, `RETRO-HARVEST-PARTIAL`, `RETRO-HARVEST-PR`, `RETRO-BELT`, `RETRO-HARVEST-RUN`, the `RETRO-CELL-*` / `RETRO-FINDINGS-*` rows, `RETRO-ACTIVITY-COLLECT`,
  `RETRO-ACTIVITY-SCORE`, `RETRO-ACTIVITY-PRUNE`, `RETRO-COLLECT-RUN`, `RETRO-ACCEPT-QUEUE`, `RETRO-STORE-READ`, `RETRO-RECONCILE-RUN`, `RETRO-SWITCH-SELECT`, `RETRO-SWITCH-REPORT`, `RETRO-WINDOW-CUTOFF`, `RETRO-BUNDLE-FROZEN`, `RETRO-PUBLISH-CHECKPOINT` and `RETRO-LEDGER-WINDOW`, and packs them with `scripts/evidence.sh` (Goal #3384); nothing is published
  (specs §Rule 5).
- The old-proxy transition path — the self-routing sites, the key mint, `retroKeySecret` and the
  `subscription-capacity` semaphore — is old contract; the new build mints no key and rides the old proxy only where
  [RETRO-CELL-PATH](specs/cell.md#retro-cell-path) says. The retro-cell's `subscription` input is declared and read by nothing.
- `retro-rank.py`, its suite and fixture have no live caller.
- The bucket-A count is estimated per cell, computed nowhere; the cells disagree.
- `retro_queue.py` finds its own issues by scanning every issue of the target repo (`state=all`, all
  pages) — a large read against the shared GitHub pool on every acceptance.
- The cells still ride the stack's fixer namespace and may hold its WIP slot (the guard refuses when
  it is busy); "outside the fixer namespace" remains future work in the design doc.
