# Glossary — the launcher's language

One definition per term; other pages link a term instead of repeating it. Platform-wide terms
(stack, AgentStack claim, Goal, `pr-open`, `pr-gate`, ride size class, switchboard) keep their
homelab definitions in [`docs/glossary.md`](../../../docs/glossary.md). The gateway's terms —
[session](../../../gateway/specs/glossary.md#session),
[bind](../../../gateway/specs/glossary.md#bind),
[env pull](../../../gateway/specs/glossary.md#env-pull),
[rail](../../../gateway/specs/glossary.md#rail),
[harness](../../../gateway/specs/glossary.md#harness),
[defer](../../../gateway/specs/glossary.md#defer),
[cell](../../../gateway/specs/glossary.md#cell),
[strike](../../../gateway/specs/glossary.md#strike),
[judge](../../../gateway/specs/glossary.md#judge) — are the supplier's and are used here in
the supplier's meaning. This file defines only what the launcher coins or narrows.

## ride

One worker pod running one recipe, or one command of its caller's own, on one `(repo, task, round)`. The launcher creates it and
reports its end; a ride admitted by the gateway is exactly one [session](../../../gateway/specs/glossary.md#session).

## task

The ride's key on the work item: `issue-<N>`, `pr-<N>`, `research-<N>-<slug>`, a key its caller
made for a ride that names no issue (`canary-<cell>`, `canary-codex-<stamp>-<id>`, `retro-<run>`,
`capture-codex-<stamp>-<id>`, `adhoc…`), or `adhoc-<stamp>` when none is passed. Only `issue-*` and `pr-*` are **tasked** — the doorbell and the
same-round re-admission apply to tasked rides only; a strike applies to a tasked ride and to an
entry canary, whose key is its own.

**Entry canary**: a ride launched with `AGENT_GATEWAY_CANARY` to test one cell of the gateway; untasked, keyed `canary-<cell>`, or for a codex model
`canary-codex-<stamp>-<id>` or, when its traffic is recorded, `capture-codex-<stamp>-<id>`.

## command ride

A ride whose caller passes the pod's command (`--run`) in the place of a recipe: an entry canary, a
retro's cell, a drill. It has no recipe, and so no environment card. Whether it is tasked follows
from its task key, as for any ride; today's callers name no issue.

## round

The logic-attempt counter on a task (`--round`): a `CHANGES_REQUESTED` review or CI red on the
change costs one. The scan owns it; the launcher carries it into the pod name, the card and every
gateway request, and never advances it.

## attempt

The infra-attempt counter inside one round (`AGENT_GATEWAY_ATTEMPT`, default 1): the launcher's
own re-admission after a counted strike, or after an uncounted non-clean outcome on rail `anthropic` (LAUNCH-OUTCOME-GATEWAY), re-enters itself with the same argv and `attempt + 1`.
Sent to the gateway as `post.input.attempt` (GW-SESSIONS-RETRY). Not a round.

## dispatch params

The launcher's argv, written by the scan or the coordinator brief: the repo, `--task`, `--round`,
`--recipe`, `--work-branch`, `--ref`, and the overrides. Launcher-owned (ADR-094): a fact the
launcher can derive (docker, ride size, arming, base branch, recipe class) is derived, never
passed — a flag exists only as an explicit operator override.

## preflight refusal

A refusal before any pod exists: one `PREFLIGHT REFUSED: …` (or `FATAL: …`) line to stderr and a
non-zero exit. No session is held after it (a held session is released on exit), and no comment is
minted — except the goal-budget refusal, which keeps one comment on the goal. A key the gateway
holds is refused after the request, its `PREFLIGHT REFUSED: …` line after the `defer` line, while
the live ride's pod exists.

## deferral

A ride that does not start because a read it needs failed or capacity is not there yet: one
`→ dispatch deferred — …` (or `→ gateway(sessions): defer — …`) line and no pod. The next scan pass
retries. Distinct from a refusal: nothing about the issue is wrong. The two exit conventions for it
are [LAUNCH-DISPATCH-EXIT](dispatch.md#launch-dispatch-exit)'s ⚖ row. A key the gateway holds prints
the `defer` line too, before its refusal, and is no deferral.

## goal step

The part of a pre-flight that asks whether the dispatched issue's goal can still pay for it: the walk to the goal, the read of the goal's labels and `Budget:`, the walk of its descendants, the ledger read, the gate and the refusal comment, made in one order — [LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget).

## context bundle

The files under `/work/context/` in the pod: `index.txt` (every item, `OK` or `MISSING <why>`),
`issue.md`, and on a fix round `pr.md`, `reviews.md`, `arbitration.md`, `ci-failure.md`
([context.md](context.md)). Fetched by the launcher over REST before the pod exists.

## directive channel

Everything a worker treats as its instructions: the recipe, the card, and the bundle. Only trusted
authors write into it ([trust predicate](#trust-predicate)).

## trust predicate

A comment-shaped source reaches the bundle when its author is a GitHub App (`user.type == "Bot"`)
or carries `author_association` `OWNER`, `MEMBER` or `COLLABORATOR`
(`agents/agent-session.sh` `REPLAY:comment-trust`). Everything else is withheld.

## environment card

The per-ride text the launcher writes into the recipe at its `{{PLATFORM_ENV_CARD}}` marker: the
ground rules verbatim, then the ride's own facts (docker, egress, web research, round, write
scope, base, goal, bundle, spec process, image volumes, feedback tool), each computed from the
knob that built the ride. Design: [docs/agents/fixer-context.md](../../../docs/agents/fixer-context.md) (layer L1).

## salvage verdict

Whether a struck ride's work survives on a branch: `none` (nothing to resume — a re-admission
starts clean), `resumable` (a salvaged branch, a `--work-branch` resume, or finalize could not
tell), `unknown` (an OOM kill — finalize may not have run). Only `none` re-admits automatically.

## key retry

A spent or refused key (`budget-403-key`). On any ride but an entry canary it is no model or cell
verdict: no strike, and no outcome is reported for it. An entry canary's is reported as `unknown`
([LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway)).

## the old path

Everything the launcher does to choose a model itself: the `/route` consult, the rail degrade, the
chainless guard, the model-id parse, the FU-088 subscription/Go gates, the router report and the
`/router-status` reads. Until #4822 taken by every ride that the gateway does not admit; such a ride is refused now
([LAUNCH-ADMIT-NO-MODEL](admission.md#launch-admit-no-model)).

## live holder

What already holds a (task, round) when a launch for the same key arrives. Two places refuse for it, and
the launch then exits 3: the gateway, at the admission request, with 409 `held`
([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher)), and the pod create, when a pod of the
ride's name is in any phase other than `Succeeded` or `Failed`
([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)). The live ride goes on, except one whose pod had
not pulled its env after 300 seconds: the gateway gave its session away before the create refused.
The pre-flight's duplicate guards also see a live
pod of the ride's own name; they refuse nothing for it and leave the answer to those two
([LAUNCH-PREFLIGHT-ORDER](preflight.md#launch-preflight-order)).

## shadow run

The island's component run beside the old one on the same live call, changing nothing the ride can see. The admission's is given the old one's answer and sends nothing; its result is a match, a difference or unreadable ([LAUNCH-SWITCH-SHADOW](switch-over.md#launch-switch-shadow)). The environment card's makes its own reads, and its result can also be `no-card` ([LAUNCH-CARD-SWITCH-SHADOW](card-switch.md#launch-card-switch-shadow)). The whole launch's plans the pod the island would have made and compares it with the old launcher's; its result can also be `no-plan` ([LAUNCH-SWITCH-RIDE-SHADOW](launcher-switch.md#launch-switch-ride-shadow)).

## erred

A run of an island component that gave its launcher nothing to go on. For the admission: rc 2 or 3, one that gave no verdict included ([LAUNCH-SWITCH-REPORT](switch-over.md#launch-switch-report)). For the environment card: rc 1, a run that gave no card ([LAUNCH-CARD-SWITCH-REPORT](card-switch.md#launch-card-switch-report)). An old run is never reported as erred.
