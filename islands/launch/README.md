# launch — the ride launcher island

**This directory is the starting CONTRACT of a component to be built fresh, not a description of
running code.** The launch island will be written new under `islands/launch/`, beside the old
launcher it replaces — the way [`gateway/`](../../gateway/README.md) replaced the old router —
against the pages in [specs/](specs/README.md). The location is **provisional** (the final home is
the operator's call). The files under [What this replaces](#what-this-replaces--still-live) are
the running launcher and stay authoritative, member by member, until the change that switches each
over. **Two things here run in production:** the launcher of every worker ride it can take ([`bin/launcher.sh`](bin/launcher.sh),
[specs/launcher-switch.md](specs/launcher-switch.md)), and the admission of the other launches: on every bound call `gw_admit` in `agents/gateway-admit.sh`
sources [`bin/member.sh`](bin/member.sh), and this island's admission answers it; the old one is the
fallback, one line away ([specs/switch-over.md](specs/switch-over.md), #5021). Carved from the spike PR #3147
(`agents/islands/launch/`, 2026-11-07/08); index: [islands/README.md](../README.md).

**What it is.** The launcher turns one dispatch decision (a scan or coordinator saying "ride
issue N of repo R, round r") into one running worker pod, and turns that pod's end into one
outcome. In between it reads the issue, refuses what must not ride, asks the
[agent gateway](../../gateway/README.md) whether the ride may run and on what, assembles the
worker's context (the environment card inside the recipe, the context bundle beside it), writes
the pod, follows it, and reports how it ended. It is the consumer side of the gateway's
`POST /sessions` ([UC-1](../../gateway/specs/use-cases/uc-1-worker-ride.md)) and the producer of
everything a worker sees before its first tool call. Island cut: the one measured on the PR #3147 branch (C8 of its `context-and-autonomy.md` — not on master).

## What this replaces — still live

The old members — the launcher of every launch the island does not make, and the fallback of the rest. A build reads them to explain a difference, never as its source
([Built from the specs](../README.md#built-from-the-specs-never-copied); their replay families are the comparison); this directory edits none of them. "Runtime-read" marks the
files the new component will read in place, never copy. `scripts/old-launcher-lint.sh` reads its
member list from this table ([ADR-178](../../docs/adr.md)): a row that leaves ends the check for its files.

| member | what it is | runtime-read? |
|---|---|---|
| [`agents/agent-session.sh`](../../agents/agent-session.sh) | the launcher (4 067 lines and 56 distinct `REPLAY:` clause markers on master, 2026-11-14) | — |
| [`agents/gateway-admit.sh`](../../agents/gateway-admit.sh) | the shared admission helper (`gw_admit`, `gw_admit_lane`, `gw_release`) — sourced by 4 other launchers and 5 Argo manifests | sourced |
| [`agents/pr-open.sh`](../../agents/pr-open.sh) | written into every recipe ride as `/work/bin/pr-open` (ADR-157) | copied into the pod |
| [`agents/recipe-lint.sh`](../../agents/recipe-lint.sh) | the recipe YAML gate the launcher runs before a pod exists | executed |
| [`agents/estimate_budget.py`](../../agents/estimate_budget.py) | the per-session cap estimator + `--emit-cr` | executed |
| [`agents/model_id.py`](../../agents/model_id.py) + [`agents/model-id-test.sh`](../../agents/model-id-test.sh) | the one model-id parser (old contract — see [specs/admission.md](specs/admission.md#launch-admit-no-model)) | imported |
| [`agents/ground-rules.md`](../../agents/ground-rules.md) | universal worker rules, injected verbatim into every env card | **yes — never move** |
| [`.agents/fix.yaml`](../../.agents/fix.yaml), [`.agents/build.yaml`](../../.agents/build.yaml), [`.agents/probe.md`](../../.agents/probe.md) | homelab's own recipes (fixer, build class, prober) | **yes — never edit from here** |
| replay families (source = a member above; read-only — the comparison) | `agents/replay/fixtures/{argv-max-turns, base-arm-*, major-arm-guard-*, preflight-malformed-block, goal-ancestor, goal-budget-gate, goal-budget-refusal, gateway-admit, gateway-sessions, gateway-sessions-island, gateway-env-pull, gateway-outcome, harness-enforce-default, harness-run-cmd, cred-inject-unconditional, context-prefetch*, agent-session-paginated-reviews, ci-failure-run-select, pf-cm-init, fu042-*, env-card-*, specs-process, image-volumes, context-repos-prelude, opencode-session-config, opencode-hostaliases, nix-registry-env, python-profile-env, ride-size, argv-payload, run-phase-metric, transcript-mirror-probe, post-merge-push, strike-quota-classifier, router-report-*, strike-retry, model-id-carrier, go-rail-latch, fu088-ladder, route-request, resolve-model, pick-rail}` | — |

**Not members, though the spike's cut grouped them here** (consumed, owned elsewhere):
[`agents/resolve-model.sh`](../../agents/resolve-model.sh) — the launcher never calls it (0 call sites);
its callers are the coordinator, scan, retro, dig, intake, responder and fix-debounce launchers.
[`agents/subscription-latch.sh`](../../agents/subscription-latch.sh) — the launcher calls it once (the
`--pick-rail` ladder); review-reflex, reviewer-session, coordinator-session and four manifests
call it too. [`agents/machine-comment.sh`](../../agents/machine-comment.sh) and
[`agents/goal-budget.sh`](../../agents/goal-budget.sh) — shared with the scan (the one machine channel;
the `Budget:` arithmetic). All four are seam libraries in §Interfaces' sense; both routing ones
are old contract that the gateway retires.

## Consumer contracts

The contracts the new build must honour — today's consumers of the old members, which must not
notice the switch-over.

**Exposes** (what other islands call or read):

| interface | consumer | page |
|---|---|---|
| the launcher CLI — argv, exit code, stderr verdict lines | scan (coordinator brief, `coordinator-scan.sh`), retro, research-fanout, drills | [specs/dispatch.md](specs/dispatch.md) |
| `gw_admit` / `gw_admit_lane` / `gw_release` (rc + `GW_*` outputs) | every launcher the gateway admits (coordinator, reviewer, retro, research, dig, intake, responder, fix-debounce) | [specs/admission.md](specs/admission.md) |
| the worker pod — env per harness, harness command, labels | agent-runtime (finalize), the gateway's env pull, monitoring | [specs/pod.md](specs/pod.md) |
| the context bundle (`/work/context/*`) and the environment card | the worker (any harness), the recipe author | [specs/context.md](specs/context.md) |
| the ride outcome — the gateway outcome, the doorbell and `agent_run_phase_seconds` only (the strike comment and the router report are not built) | gateway (strikes), scan (fleet reader, doorbell), monitoring | [specs/outcome.md](specs/outcome.md) |
| the budget estimate — what the Goal gate reserves for a child (`estimate_budget.py`'s estimate; no key CR) | coordinator brief, goal-budget | [specs/budget.md](specs/budget.md) |

**Consumes:**

| from | what | contract |
|---|---|---|
| scan | dispatch params (argv) — launcher-owned per ADR-094 | [specs/dispatch.md](specs/dispatch.md) |
| gateway | `POST /sessions` (bound), `POST /sessions/{id}/outcome`, `DELETE /sessions/{id}`, `GET /sessions?task=` (the late report's list read); the pod's own `POST /sessions/{id}/env` | [GW-SESSIONS-ADMIT](../../gateway/specs/endpoints/sessions.md#gw-sessions-admit), [GW-SESSIONS-PULL](../../gateway/specs/endpoints/sessions.md#gw-sessions-pull), [GW-SESSIONS-OUTCOME](../../gateway/specs/endpoints/sessions.md#gw-sessions-outcome), [GW-SESSIONS-RELEASE](../../gateway/specs/endpoints/sessions.md#gw-sessions-release), [GW-SESSIONS-AUTH](../../gateway/specs/endpoints/sessions.md#gw-sessions-auth) |
| claim | the AgentStack read (`repos[].fixer.{docker, rideSize, egress, imageVolumes}`, `repos[].specs`, `repos[].extraSpecs`, `spec.mcp`) and the `stacks.json` mirror row | `argocd/resources/agentstack/xrd.yaml` |
| GitHub | the issue, its comments, the PR, its reviews and check runs (REST only) | [specs/context.md](specs/context.md) |
| agent-runtime | the pod's `AGENT_RUN_STATS` line (finalize) | [specs/outcome.md](specs/outcome.md) |
| old proxy (until it retires) | `/route`, `/router-status`, `/opencode-limit`, `/anthropic-limit`, `/report`, `/git-token` | ⚑ gap rows on [specs/admission.md](specs/admission.md#launch-admit-no-model) |

## Read set

A session building this island loads: this README, [`specs/`](specs/README.md), the one page its
change touches, the replay fixture its requirement names (read-only — the comparison), the old clause
of `agent-session.sh` it replaces (read to explain a difference), and the supplier page it
consumes ([`gateway/specs/endpoints/sessions.md`](../../gateway/specs/endpoints/sessions.md) — the
section the clause cites, not the page). Design prose, linked where a page leans on it:
[docs/agents/fixer-context.md](../../docs/agents/fixer-context.md) (the worker's three context
layers) and [docs/agents/model-routing.md](../../docs/agents/model-routing.md) (the old routing
rules the gateway retires — the launcher's carriers and strike ladder). Never the whole of
`docs/agents/`.

## Revert class

**Today:** `bin/member.sh` and the admission under `src/launch/` answer every bound launch that does not go
to the island's launcher, from the launcher pod's fresh `master` checkout — a **revert PR**
(`LAUNCH_ISLAND_FALLBACK_DEFAULT=1`), in force from each pod's next start. That flag does not reach a ride
the island's launcher takes, and `LaunchIslandMemberErred` does not see its admission. `bin/launcher.sh` gives every
gateway ride the island's launcher can make, a recipe's or a command's, to the launch run: a **revert PR**
(`LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=1`), in force from each launcher's next start, gives them back to the
old launcher, with the plan run and the comparison beside it. A ride under way keeps the launcher it has. Everything
else here is read by nothing live.

**The launcher:** [`bin/launcher.sh`](bin/launcher.sh) (whose launcher a ride gets, the comparison of the two pods, the report — [specs/launcher-switch.md](specs/launcher-switch.md)). `agents/agent-session.sh` sources it and hands it every ride it can take; the old launcher makes the others, and is the fallback, one line away (#5021).

**The card:** [`bin/card.sh`](bin/card.sh) (whose environment card a ride gets, the shadow comparison, the report — [specs/card-switch.md](specs/card-switch.md)) and the card run `python3 -m launch.card_run` ([specs/card-run.md](specs/card-run.md)) exist. A recipe ride the island's launcher takes gets the island's card, written by the card run's module inside the dispatch run; it goes back to the old card with the ride (`LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=1`). `bin/card.sh` and its flag `LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT` are for the rides the old launcher makes, and nothing live sources them: those rides keep the old launcher's `render_env_card` card ([#5117](https://github.com/teststuffstash/homelab/issues/5117)).
The old launcher runs from the coordinator pod's fresh `master` checkout (`gateway-admit.sh` is
sourced from the same checkout), so a bad change to it is also a **revert PR** (no image pin);
recipes in stack repos revert in their own repo. The island's launcher runs from the same checkout and is
of the same class.

## Open

- The gateway path is opt-in (`AGENT_GATEWAY=sessions`, env-only, no claim field — FU-270) and
  is the `/sessions` set (`GW_SESSIONS_STACKS`: `platform`, `oracle`, `circles`, `sleep` and `idp`
  since 2026-12-24); a stack outside it rides the old self-routing path, and no stack of
  `agents/stacks.json` is outside it today
  ([admission.md](specs/admission.md#launch-admit-no-model)). The new build admits only through
  `POST /sessions`.
- Evidence is local and partial: `tests/` (run by `scripts/ci.sh`, gated at `pr-open` via `diff-ci` and in required `ci`, #3391)
  runs page-sourced `rule()`-labelled cases (`LAUNCH-ADMIT-*`, `-PREFLIGHT-*`, `-DISPATCH-*`, `-BUNDLE-*`,
  `-CARD-*`, `LAUNCH-SWITCH-*`) over the worlds under `specs/worlds/`, and the `gateway-admit` replay
  family as a comparison (`tests/compare/`) between `agents/gateway-admit.sh` and that component,
  every remaining difference ruled in `tests/compare/gateway-admit.rulings.tsv`, and the `argv-max-turns`
  family as a comparison between the old launcher's `REPLAY:argv-parse` clause and `argv.py`, every difference
  ruled in `tests/compare/argv-max-turns.rulings.tsv` (none today: its four rows are equal), and the
  `preflight-malformed-block` and `base-arm-authoring` families as a comparison between the old launcher's
  `REPLAY:preflight-body-parser` and `REPLAY:base-declared-read` clauses and `base_read.py`, every difference
  ruled in `tests/compare/preflight-malformed-block.rulings.tsv` and `tests/compare/base-arm-authoring.rulings.tsv`, and the nine
  `env-card-*` fixtures (`env-card-ground-rules`, `-issue-context-gate`, `-machine-markers`, `-docker-buildkit`,
  `-context-repos`, `-mcp-present`) as a comparison between the old launcher's `REPLAY:render_env_card` clause and
  `card.py` over `card_facts.py` and `ground_rules.py`, every difference ruled in the family's
  `tests/compare/<family>.rulings.tsv` (none today: all nine are equal), and the eight `base-arm-master`,
  `base-arm-nonprotected`, `base-arm-research-goal`, `base-arm-research-master`, `major-arm-guard-ordinary`,
  `-armed-major`, `-unarmed-major` and `-unreadable` fixtures as a comparison between the old launcher's
  `REPLAY:base-arm-guard`, `REPLAY:research-arm-guard` and `REPLAY:major-arm-guard` clauses and `arm.py`, every difference
  ruled in the fixture's `tests/compare/<fixture>.rulings.tsv` (one today: the backticks around `major` in
  `major-arm-guard-unarmed-major`; the adapter makes the old launcher's `gh pr list --head` call, so the comparison
  does not show which call the island makes), and the two fixtures of `image-volumes` (`resolve`, `absent`) as a
  comparison between the old launcher's `REPLAY:image-volumes` clause and `image_volumes.py` with the image-volume
  lines of `card_facts.py`, every difference ruled in `tests/compare/image-volumes-resolve.rulings.tsv` and
  `tests/compare/image-volumes-absent.rulings.tsv` (the adapter asks the fixture's `iv_probe` stub, so the comparison
  does not show how the island asks the registry), the ten fixtures of `specs-process` (`reached`, `not-reached`,
  `field-absent`, `pin-missing`, `pin-unpublished`, `pair-only`, `extra-reached`, `extra-and-primary`,
  `extra-not-reached`, `extra-readme-unpinned`) as a comparison between the old launcher's `REPLAY:specs-process-volume`
  clause, with the card line of its `REPLAY:render_env_card` clause, and `specs_process.py` with the spec-process line of
  `card.py`, every difference ruled in the fixture's `tests/compare/specs-process-<fixture>.rulings.tsv` (seven have a
  ledger; the adapter reads `Touches:` through `base_read.py`, makes the old launcher's `gh api` read and asks the
  fixture's `iv_digest_of` stub, so the comparison does not show how the island reads a file at the ride's base or asks
  the registry), the `goal-budget-refusal` fixture as a comparison between the old
  launcher's `REPLAY:goal-budget-refusal` clause and `budget_refusal.py` given the refusal `goal_step.refusal_body` states, every
  difference ruled in `tests/compare/goal-budget-refusal.rulings.tsv` (the adapter makes the old launcher's comment-list, create and
  patch calls, so the comparison does not show which calls the island makes), and
  the `goal-budget-gate` family (13 rows) as a comparison between the old launcher's `REPLAY:goal-budget-gate` clause and
  `goal_step.py`, every difference ruled in `tests/compare/goal-budget-gate.rulings.tsv` (the adapter makes the old launcher's
  reads and writes and hands each sub-issue item on with a `body` of 2 000 characters, the item reserved the $2 of the
  fixture's `gb_cap`, so the comparison shows neither which calls the island makes nor a child's own cap), and
  the `goal-ancestor` family (5 rows) as a comparison between the old launcher's `REPLAY:goal-ancestor` clause and
  `goal_walk.py` with the Goal lines of `goal_card.py`, every difference ruled in `tests/compare/goal-ancestor.rulings.tsv`
  (the adapter makes the old launcher's parent calls, so the comparison does not show which calls the island makes), and
  the `fu042-guard-a` and `fu042-wip-cap` fixtures as a comparison
  between the old launcher's `REPLAY:fu042-guard-a` and `REPLAY:fu042-wip-cap` clauses and `duplicate.py` and `wip_cap.py`,
  every difference ruled in `tests/compare/fu042-guard-a.rulings.tsv` and `tests/compare/fu042-wip-cap.rulings.tsv` (the
  old launcher's `--jq` tail of the `gh pr list` call, which the adapter does not make, and the pod read's `project`
  label, the fixture's `PROJECT` against the namespace), and the 18 fixtures of `context-prefetch` and
  `context-prefetch-nolabels` (the first holds `ci-red`, `ci-red-unreadable`, `fix-round`,
  `fix-round-arbitration-newer-on-issue`, `-arbitration-newer-on-pr`, `-unreadable`, `-with-arbitration`,
  `untrusted-comments` and the eight `fix-round-cm-*`) as a comparison between the old launcher's
  `REPLAY:context-prefetch` clause and `read_bundle` of `bundle.py` with `bundle_run.py`, each file of the bundle
  compared line by line and every difference ruled in the fixture's `tests/compare/<fixture>.rulings.tsv` (the adapter
  makes the commits read as the fixture's compare call and the run-list read as a `gh run list`, so the comparison does
  not show which calls the island makes for those; no fixture has a run list that answers, so none reaches a
  `ci-failure.md`);
  no other family runs than those the Status cells of [specs/outcome.md](specs/outcome.md), [specs/budget.md](specs/budget.md),
  [specs/pod.md](specs/pod.md), [specs/pod-place.md](specs/pod-place.md), [specs/pod-setup.md](specs/pod-setup.md),
  [specs/bundle-run.md](specs/bundle-run.md) and [specs/pod-manifest.md](specs/pod-manifest.md) name (`strike-quota-classifier`, `gateway-outcome` — compared in `tests/outcome_report/` with every difference ruled in `tests/compare/gateway-outcome.rulings.tsv` — and the families of #5128 and #5129 as they land), nothing is published, and nothing renders into these pages
  ([specs/README.md](specs/README.md) §Rule 5).
- Exit codes mix two defer conventions (exit 0 and exit 1) —
  [LAUNCH-DISPATCH-EXIT](specs/dispatch.md#launch-dispatch-exit).
- Unspecced clauses (fixtures exist, no page): transcript mirror probe, post-merge-push, the retro-ride env
  (`retro-gh-token-env`, `retro-pg-env` — the retro island's lane through this launcher).
- The specs cite old-launcher lines as `agent-session.sh:<n>` against the spike's base (4 016
  lines); master has moved — the `REPLAY:` sentinels are the stable anchor.
