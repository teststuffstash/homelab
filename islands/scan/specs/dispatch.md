---
id: IF-SCAN-DISPATCH
use-cases: [UC-1]
schema: dispatch.schema.json
---
# The item dispatch — what the scan hands to the launch side

*Run this one item now, in its own pod, with these launcher-owned parameters.* When the
[lane walk](scan-decision.md#scan-lane-walk) picks a [unit](glossary.md#unit), the scan calls
[`agents/coordinator-session.sh`](../../../agents/coordinator-session.sh) with the item argv below
(`coordinator-scan.sh:7262-7265`, the `fu146-dispatch-loop` block). That script renders ONE pod
per `(repo, item)` — `coordinator-<repo>-<item-key>` — exits at pod-Ready (`--detach`, ADR-106
(5): the scan's mutex spans only the deterministic pass), and the pod runs the coordinator brief
over that one item. The parameters are **launcher-owned** (ADR-094): the scan computes them from
GitHub and kube state, the session never assembles them. The consumer on the LLM side is the
**launch island**: inside the pod, admission is `agents/gateway-admit.sh` → the gateway's
[`POST /sessions`](../../../gateway/specs/endpoints/sessions.md) — never `/route` in the
redrawn contract. Terms: [glossary.md](glossary.md), [docs/glossary.md](../../../docs/glossary.md).

## Interface — the machine half

**[`dispatch.schema.json`](dispatch.schema.json)** holds the argv, the `--item` field grammar and
the exit-code contract.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [SCAN-DISPATCH-ITEM](#scan-dispatch-item) | `argv`, `item` | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `coordinator-pod-manifest`); `--model` still sent |
| [SCAN-DISPATCH-ATOMIC](#scan-dispatch-atomic) | `exit` | 🚧 WIP → #3948 — no evidence pipeline yet (fixture: `session-atomic-gate`, `fu146-dispatch-loop-scan`, `fu146-dispatch-loop-exit1`) |
| [SCAN-DISPATCH-ADMISSION](#scan-dispatch-admission) | `admission` | 🚧 WIP → #3890 — no evidence pipeline yet (fixture: `coordinator-gateway-session`, `coordinator-pick-rail`); platform stack only; scan-side rail probe |
| [SCAN-DISPATCH-RERUN](#scan-dispatch-rerun) | `launch` | 🚧 WIP → #3890 — no evidence pipeline yet (fixture: `coordinator-launch-mode`) |

### SCAN-DISPATCH-ITEM

The scan sends `--stack <name> --repos "<repos>" --main-repo <repo> [--loop-ns <stack>-agents]
--wip <N> --detach --item "repo=<r> item=<issue-N|pr-N> clause=<clause> [class=<c>]
[parent=<goal>] [work-branch=<b>] [goal=<g> bucket=<b> harvest=store|inert] [<themes>]"`. Every
`--item` field is a whitespace-free `key=value` token, so the session parses it by splitting on
spaces (`coordinator-session.sh:255-265`; `repo=` and `item=` are required, exit 2 otherwise).
`--wip` is the ADR-097 `AGENT_WIP_LIMIT` for the item's repo — live workers + 1, ceiling-capped,
1 when the probe fails — computed by the scan and carried as pod env. `work-branch` is set only on
a `c4c5-redispatch` whose issue has a resumable branch (a Goal child with an `AGENT_STRIKE`,
IL-T29); its value is one ref, so a branch name with whitespace or a glob is refused rather than
expanded (`fu146-resumable-quoted`). The `goal=… bucket=… harvest=…` triple is the
[harvest disposition](scan-decision.md#scan-clause-goal).

⚑ gap: the old member's argv (the shell launcher path) still sends `--model <coordinatorModel or a Go id>` (`cmodel`, from the stack row
and `rail_model`). In the redrawn contract no caller names a model — the gateway resolves it per
request from the session identity ([GW-MODEL-RESOLVE](../../../gateway/specs/endpoints/anthropic-messages.md#gw-model-resolve)) —
so `--model` leaves this argv; the only routing input the scan keeps is the clause, which maps to
the gateway's `tier` (`goal-decompose`/`goal-checkpoint` → heavy).

**World:** [`kube-workers`](worlds/README.md#recorded-kube-worlds) for `#### What reaches the launcher?`; the launcher's row keeps its replay world.

- The entry `python -m scan_island.dispatch argv` takes the stack arguments, `--unit` and, for a resumable branch, `--work-branch`; the rows hold `--stack platform --repos "agent-runtime agent-coordinator homelab openrouter-operator" --main-repo homelab --loop-ns platform-agents` and `REPO_MAX_WIP` unset. On exit 0 it prints the argv as one JSON array: the stack arguments as given (`--loop-ns` only when given), then `--wip <wip?>`, `--detach`, `--item "<item?>"`. The argv never holds `--model`. `exit?` is the entry's own exit (0 = the argv printed, 2 = the unit refused), not the launcher's `exit` of SCAN-DISPATCH-ATOMIC. `stderr?` is the start of the one line on stderr; `—` there means stderr is empty. In the other columns `—` means: no work branch given; no fault; nothing printed on stdout (`wip?`, `item?`); under a fault, no pod answer.
- A unit is the [glossary's `unit`](glossary.md#unit), `clause|repo|item[|class[|parent]]`. `item?` is its tokens joined by one space, in this order: `repo=`, `item=`, `clause=`, then `class=` and `parent=` when the unit carries them, then `work-branch=` when a work branch is given and passes the check below. An empty fourth field carries no class: the `class=` token is left out and the exit is 0.
- `wip?` is the number of live workers of the unit's repo plus one, and at most the ceiling. The ceiling is `REPO_MAX_WIP`, 10 when unset. A live worker is what [SCAN-HOLD-TRANSIENT](scan-decision.md#scan-hold-transient) defines: a pod whose phase is not `Succeeded`/`Failed`, whose `agent` container has not terminated, and — when it is `Pending` — that is schedulable or younger than 30 s. The pods are those of the read `kubectl -n <repo> get pods -l app=agent-session,project=<repo> --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json`; a pod that read lists with a terminal phase is still not live. `as recorded`: the world's two `Running` pods, both live.
- ⚖ At the ceiling the argv carries the ceiling as `--wip`. New work is held there before it reaches the dispatch ([SCAN-HOLD-TRANSIENT](scan-decision.md#scan-hold-transient)); the in-flight recovery clauses are exempt from that hold and do reach it. The alternative sends `--wip 1` at the ceiling, which is what the old member sends.
- When the pod read fails or its answer is not JSON, `wip?` is 1, one line on stderr starts `scan-island: dispatch: worker-pod probe failed`, and the argv is printed as for any other unit.
- ⚖ A work branch is carried only when it is one token of the schema's `token` pattern (`^[A-Za-z0-9._/=-]+$`). Any other value — whitespace, a glob character — is left out of `item?`, one line on stderr starts `scan-island: dispatch: work branch refused` and names the value, and the exit stays 0. The alternatives: carry the value as one quoted argument (what the old member's replay row holds for both shapes), or refuse the unit with exit 2.
- Exit 2, with one line on stderr that starts `scan-island: dispatch: unit refused`, nothing on stdout and no read made: a unit that has fewer than three or more than five `|`-separated fields, an `item` field that is not `issue-<n>` or `pr-<n>`, a `clause` outside the schema's enum, a non-empty `class` outside the schema's enum, a `parent` that is not digits, or a `repo` that is not one token. ⚖ An unknown clause is refused; the alternative passes it through for the session to judge (the launcher requires only `repo=` and `item=`).
- The launcher renders the item Pod with `serviceAccountName` `agentstack-loop` when `--loop-ns` is given (else `agent-coordinator`), whatever the stack; a projected `gateway-token` volume (`serviceAccountToken`, audience `agent-gateway`, `expirationSeconds` 600, path `token`) mounted read-only at `/var/run/secrets/agent-gateway` on every pod it renders; and, for the platform stack only, the env `AGENT_GATEWAY=sessions` (absent, not empty, for any other stack).
- 🚧 WIP — no row yet: a `Running` pod whose `agent` container has terminated, and a `Pending` pod that cannot be scheduled and is older than 30 s (neither is counted; the recorded world holds no field a row could override to state either); `REPO_MAX_WIP` set; `--loop-ns` absent; the exit-2 arms for the field count, a `class` outside the enum, a non-digit `parent` and a `repo` that is not one token; an empty class field; the `goal=… bucket=… harvest=…` triple; the theme tokens; the `bump-class=` token of an `unarmed-major` unit; the argv of a `noop-rerun` unit (SCAN-DISPATCH-RERUN's); a work branch on a unit whose clause is not `c4c5-redispatch`.

#### What reaches the launcher?

| description | world | unit | work branch | worker pods of the repo | fault | wip? | item? | stderr? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| scan | kube-workers | `queued-dispatch\|homelab\|issue-4242\|fix` | — | as recorded | — | 3 | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | — | 0 |
| wip-counts-an-added-worker | kube-workers | `queued-dispatch\|homelab\|issue-4242\|fix` | — | as recorded, and one more `Running` | — | 4 | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | — | 0 |
| wip-terminal-pod-is-not-live | kube-workers | `queued-dispatch\|homelab\|issue-4242\|fix` | — | as recorded, one of them `Succeeded` | — | 2 | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | — | 0 |
| wip-at-the-ceiling ⚖ | kube-workers | `queued-dispatch\|homelab\|issue-4242\|fix` | — | as recorded, and eight more `Running` | — | 10 | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | — | 0 |
| wip-probe-fails | kube-workers | `queued-dispatch\|homelab\|issue-4242\|fix` | — | — | the pod read fails | 1 | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | `scan-island: dispatch: worker-pod probe failed` | 0 |
| wip-probe-not-json | kube-workers | `queued-dispatch\|homelab\|issue-4242\|fix` | — | — | the pod read answers a body that is not JSON | 1 | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | `scan-island: dispatch: worker-pod probe failed` | 0 |
| three-field-unit | kube-workers | `changes-requested\|homelab\|pr-4243` | — | as recorded | — | 3 | `repo=homelab item=pr-4243 clause=changes-requested` | — | 0 |
| goal-child-resumes-its-branch | kube-workers | `c4c5-redispatch\|homelab\|issue-4242\|fix\|4100` | `fix/issue-4242-x` | as recorded | — | 3 | `repo=homelab item=issue-4242 clause=c4c5-redispatch class=fix parent=4100 work-branch=fix/issue-4242-x` | — | 0 |
| whitespace ⚖ | kube-workers | `c4c5-redispatch\|homelab\|issue-4242\|fix\|4100` | `fix/issue-4242-a b` | as recorded | — | 3 | `repo=homelab item=issue-4242 clause=c4c5-redispatch class=fix parent=4100` | `scan-island: dispatch: work branch refused` | 0 |
| glob ⚖ | kube-workers | `c4c5-redispatch\|homelab\|issue-4242\|fix\|4100` | `fix/issue-4242-*` | as recorded | — | 3 | `repo=homelab item=issue-4242 clause=c4c5-redispatch class=fix parent=4100` | `scan-island: dispatch: work branch refused` | 0 |
| item-key-without-a-kind | kube-workers | `queued-dispatch\|homelab\|4242\|fix` | — | not read | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| unknown-clause ⚖ | kube-workers | `frobnicate\|homelab\|issue-4242\|fix` | — | not read | — | — | — | `scan-island: dispatch: unit refused` | 2 |

#### What does the launcher render? (replay world, not re-sourced)

| description | world | item session | service account? | gateway-token volume? | `AGENT_GATEWAY` env? |
|---|---|---|---|---|---|
| coordinator-pod-manifest | coordinator-pod-manifest | `repo=homelab item=issue-2700` | `agentstack-loop` | projected, audience `agent-gateway`, 600 s, mounted read-only at `/var/run/secrets/agent-gateway` | `sessions` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-DISPATCH-ITEM.md"

</details>

### SCAN-DISPATCH-ATOMIC

One coordinator pod per `(repo, item)`: before `create`, the launcher reaps a terminal same-key
pod, refuses a live one, and uses `kubectl create` — never `apply`, which would adopt the live pod
— as the atomic test-and-set (`session_atomic_gate`, `coordinator-session.sh:600-616`, `:661`).
When it refuses a live same-key pod the launcher prints one `PREFLIGHT REFUSED` line and exits **3**.
Exit **3** means a racing dispatcher won the key: the scan marks the unit tried, prints one
report line and walks to the next unit in the lane; any other non-zero exit flushes the class
rows and ends the scan with that code (`coordinator-scan.sh:7268-7278`). Exit 0 counts the
lane as dispatched.

**World:** constructed dispatch loops (`cases.sh`).

#### What does the scan do with the launcher's exit?

| description | world | exit | expect? |
|---|---|---|---|
| fu146-dispatch-loop-scan | fu146-dispatch-loop-scan | 3 | report line, next unit tried, scan exits 0 when none left |
| fu146-dispatch-loop-exit1 | fu146-dispatch-loop-exit1 | 1 | the scan exits 1 |
| session-atomic-gate | session-atomic-gate | (launcher) a Running same-key pod | `PREFLIGHT REFUSED`, exit 3 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-DISPATCH-ATOMIC.md"

</details>

### SCAN-DISPATCH-ADMISSION

The item session's LLM is admitted by the gateway: on the platform stack, a headless item session
calls `gw_admit --stack platform --role coordinator --task <pod> --tier <heavy|""> --harness
claude` in-pod (the `coordinator-gateway-session` block, `coordinator-session.sh:374-440`) and
runs claude on the env the gateway returned; a `defer` ends the tick with exit 0 and no doorbell;
a refusal before any request or a fail-closed answer falls back, with one loud line, to the old
proxy path (FU-270 transition fallback). The pod's projected token is pod-bound, so the gateway
reaps the session when the pod ends ([GW-SESSIONS-LIVENESS](../../../gateway/specs/endpoints/sessions.md#gw-sessions-liveness)).
The tier follows the unit's clause: `goal-decompose` and `goal-checkpoint` ask `--tier heavy`, every
other clause passes `""`. A missing caller token is a refusal before any request, so it falls back
with one loud line like any other refusal. A `--launch` pod ([SCAN-DISPATCH-RERUN](#scan-dispatch-rerun))
makes no admission: it runs no LLM.

⚑ gaps (the redrawn contract is not reached):
- every other stack's coordinator resolves its model via `resolve-model.sh --role coordinator` →
  the old proxy's `/route` (`coordinator-session.sh:91-140`);
- the scan itself probes `subscription-latch.sh --pick-rail` before each spawn (`coordinator_rail`),
  ends the pass when both rails are latched, and **defers a `goal-decompose`/`goal-checkpoint` unit
  rather than dispatch it on the Go rail** (`goal_lane_clause`, ⚖ — the class pins a specific
  subscription model). In the redrawn contract this is the gateway's `defer` with
  `retry_after_s`; the scan keeps no rail knowledge.

**World:** constructed gateway answers (`rows.psv`); latch answers stubbed.

#### What does the item session do with the gateway's answer?

| description | world | gateway / latch | expect? |
|---|---|---|---|
| dispatch | — | `dispatch` | dispatch (claude on the returned env) |
| goal-heavy-tier | — | `dispatch`, clause `goal-decompose` | goal-heavy-tier (asks `tier: heavy`) |
| defer | — | `defer` | defer (exit 0, no claude) |
| http-503-fallback | — | 503 | http-503-fallback (old-proxy fallback, one loud line) |
| no-token-fallback | — | no caller token mounted | falls back to the old proxy path, one loud line |
| oracle-stack | — | stack ≠ platform | oracle-stack (no gateway admission) |
| launch-pod | — | `--launch` pod | launch-pod (no LLM, no admission) |

#### Which rail does the scan pick before a spawn? (⚑ self-routing, leaves with the gateway defer)

| description | world | latch | expect? |
|---|---|---|---|
| anthropic | coordinator-pick-rail/anthropic | subscription clear | dispatch, stack's coordinatorModel |
| go | coordinator-pick-rail/go | Anthropic latched, Go clear | dispatch with the Go model id |
| go-goal-lane ⚖ | coordinator-pick-rail/go-goal-lane | Anthropic latched, Go clear, unit `goal-decompose` | deferred-capacity, no dispatch |
| both | coordinator-pick-rail/both | both latched | no dispatch this pass |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-DISPATCH-ADMISSION.md"

</details>

### SCAN-DISPATCH-RERUN

A fix round that completed without a push after an ARBITRATE directive is re-run once by the
launcher itself, never by a coordinator session (IL-T31, homelab#1910): the scan executes every
`noop-rerun` unit outside the lane walk by calling `coordinator-session.sh … --item
"repo=<r> item=<key> clause=noop-rerun" --launch "<repo> --task <key> --round <n> --work-branch
<b> --recipe /work/<repo>/.agents/<class>.yaml"`; the pod runs `agents/agent-session.sh` with that
argv — verbatim the brief's fix-round line — and no LLM, no model, no rail (`noop-rerun-exec`,
`coordinator-scan.sh:6661`). Every `--launch` token must be shell-inert or no pod is created
(exit 2). On success the scan writes a `kind=noop-rerun` event, which spends the directive's one
re-run; a refusal is a report line, never a second unit. A no-op round whose directive's re-run is
already spent is not launched a second time: the scan emits the `arbitrate` unit instead.

**World:** the launch-mode bridge; the `arbitrate/no-op-after-directive*` worlds for the emit side.

#### When does a no-op round re-run without a session?

| description | world | state | expect? |
|---|---|---|---|
| coordinator-launch-mode | coordinator-launch-mode | `--launch` with an inert argv | the pod runs `agent-session.sh <argv>`, no claude |
| no-op-after-directive-cr-first | arbitrate/no-op-after-directive-cr-first | first no-op after the directive | one `noop-rerun` unit |
| no-op-after-directive-cr-rerun-spent | arbitrate/no-op-after-directive-cr-rerun-spent | the `kind=noop-rerun` event already written | no second launch — the `arbitrate` unit instead |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-DISPATCH-RERUN.md"

</details>
