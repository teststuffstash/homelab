---
id: IF-PREFLIGHT
use-cases: [UC-1]
schema: preflight.schema.json
---
# The pre-flight — the guards of a dispatch, in a row

*May this dispatch go on to the admission?* Each guard's rule is on [dispatch.md](dispatch.md); this page says in which order they run, which dispatch meets which, and what the row of them answers.

## Interface — the machine half

| requirement | schema path | exit codes |
|---|---|---|
| [LAUNCH-PREFLIGHT-ORDER](#launch-preflight-order) | `inputs`, `answer`, `order` | 0 (deferred) · 1 · 3 — none on `continues` and `own ride` |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-PREFLIGHT-ORDER](#launch-preflight-order) | the row | 🚧 WIP → #3861 (its rows are cases in `islands/launch/tests/preflight/`, passing locally against `islands/launch/src/launch/preflight.py` with every read and write answered by the case; nothing published; no component sends a read or a write to GitHub or the pod read to a cluster) |

### LAUNCH-PREFLIGHT-ORDER

The pre-flight runs after the argv is parsed and before the gateway is asked. Its steps are, in this order:

1. **the issue** — `GET /repos/<owner>/<repo>/issues/<n>`;
2. **the base** — the declared `Base:` ([LAUNCH-PREFLIGHT-BODY](dispatch.md#launch-preflight-body));
3. **the ride's own pod** — the pod list, read as the WIP cap reads it;
4. **the duplicate guard**, then **the WIP cap**, given that pod list ([LAUNCH-PREFLIGHT-DUPLICATE](dispatch.md#launch-preflight-duplicate));
5. **the arming** ([LAUNCH-PREFLIGHT-ARM](dispatch.md#launch-preflight-arm));
6. **the goal step** ([LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget)).

The first step that refuses or defers ends the pre-flight with its own exit code and line; no later step reads or writes anything (unverified for a deferral of a later step than the first: no row). A pre-flight whose every step goes on answers `continues` with the ride's base and its `NO_ARM`. The lines a step prints are answered in the order of the steps.

⚖ **A launch whose own pod is live goes straight to the admission.** When the pod list holds a pod named `agent-<repo>-<task>-r<round>` of this launch in any phase but `Succeeded` or `Failed`, the pre-flight answers `own ride`: it runs none of the steps 4 to 6, prints nothing, and the launch goes to the admission's live-holder check, which reports the ride (`→ already riding — pod …`), sends no request and exits 0 ([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher), "A launch that finds its own (task, round) already riding"). Not taken: the guards first — the cap would count the ride's own pod, the duplicate guard would find its own PR and the goal step its own goal, and each would refuse a second launch that harms nothing with a line that asks for a repair. Not taken either: a report and an exit of the pre-flight's own — the admission's live-holder report already is the answer for a live key, and a second one beside it would be the same report twice (#4622). A pod of another round is not the launch's own.

⚖ **The goal step is last.** It is the only step that writes, a comment on the goal, and the one with the most reads. Not taken: the old launcher's order, which gates the goal before it looks for a duplicate, so that a dispatch refused for a duplicate can first post on the goal.

⚖ **The arming's lines come after the refusals of steps 1 to 4.** They say what the ride's PR will do, and a dispatch refused there has no ride. Not taken: the old launcher's order, which prints them first.

**Which dispatch meets which step.** A task `issue-<N>` meets every step. ⚖ A task `research-<N>-<slug>` meets the issue, the base, the arming and the goal step, not steps 3 and 4: a research fan-out rides several times on one issue at once, so an open PR is no duplicate and a cap of one would stop its second ride. ⚖ A task that names no issue — `pr-<N>`, `adhoc-…`, or none passed — meets the arming alone: a person or a drill starts it, and the cap bounds what the scan starts for issues. Not taken: the cap for every task. ⚖ How the ride is started does not matter: a dispatch with `--run`, or an interactive one, meets the steps its task gives it, and a `--recipe` whose task names no issue goes on. Not taken: the old launcher's conditions, under which a `--run` ride of an issue meets no goal gate and a `--recipe` with no issue is refused with exit 2 (unverified — no row passes `--run`). ⚖ Pre-flight off (`AGENT_PREFLIGHT=0`) leaves out steps 1 to 4 for every task, so the ride has no declared `Base:`, as [LAUNCH-CARD-FACTS](context.md#launch-card-facts) says of it; the arming and the goal step stay: it is how a drill rides beside a live ride, and it does not lift a goal's budget. Not taken: every step left out.

**The recipe.** The arming is given `research` for a `--recipe` whose file name starts with `research`, and `fix` for any other recipe and for a dispatch with none.

**What a step reads and answers.** Each rule's home is the step's own requirement on [dispatch.md](dispatch.md), which decides wherever it says more; this list gives what the rows of this page turn on.
- **The issue** makes the `issue` read. An issue whose machine block is malformed — one that holds a key the block's grammar does not know, among others ([LAUNCH-PREFLIGHT-BODY](dispatch.md#launch-preflight-body)) — refuses, exit 1, with `PREFLIGHT REFUSED: malformed machine block on <owner>/<repo>#<n>`.
- **The base** makes no read. The ride's base is `--ref` when the flag is passed, else the `Base:` the issue declares, in its block or as a legacy line ([LAUNCH-PREFLIGHT-BODY](dispatch.md#launch-preflight-body)), else `master` — for an issue that declares none, and for a dispatch that reads no issue.
- **The ride's own pod** makes the `pods` read.
- **The duplicate guard** makes the `pulls` read, the open-PR list. An issue that one open PR of the list links refuses a dispatch without `--work-branch`, exit 3, with `PREFLIGHT REFUSED: issue #<n> already has open PR #<pr> (<owner>/<repo>, branch <head>) — resume it with --work-branch <head>, don't fork it (FU-042).`; with `--work-branch <head>` the dispatch goes on and prints `→ pre-flight: resuming open PR #<pr> on its branch <head> (fix round)`. An issue that no open PR links goes on, and the guard prints nothing.
- **The WIP cap** makes no read. It counts the pods of the pod list that hold a slot and, when they number `AGENT_WIP_LIMIT` or more, refuses, exit 3, with `PREFLIGHT REFUSED: <k> agent pod(s) Running in ns <ns> ≥ WIP limit <limit> (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).`, where `<k>` is that number and `<ns>` the rides' namespace. A `Running` or a `Pending` pod holds a slot, a `Succeeded` pod none; a pod whose `agent` container has terminated holds none though its phase is still `Running`, and neither does an `Unschedulable` `Pending` pod once it is 30 s old ([LAUNCH-PREFLIGHT-DUPLICATE](dispatch.md#launch-preflight-duplicate), "Which pods hold a slot").
- **The arming** makes no read for a dispatch without `--work-branch`, and none where the duplicate guard has run: it is given that guard's answer. `--no-arm` leaves the PR un-armed whatever the base, the recipe and the work branch's open PR are. Without it, a base that is `master` or a `goal/**` branch is armed (`NO_ARM` empty) and any other base is not (`NO_ARM` `1`), but for a `research` recipe into a base that is no `goal/**` branch: that ride is not armed, and prints `→ --no-arm derived from research recipe into <base> (human-gated PR — the weave, FU-105)`. A fix round is also left un-armed by an open PR of its work branch that is an un-armed `major` one or cannot be classified, and says so in a line of its own; a fix round whose open PR is not labelled `major` is armed as its base decides, that read prints nothing, and the arming prints what it prints for the same ride without `--work-branch`. An issue that declares a `Base:`, dispatched without `--ref`, prints `→ Base: <base> (declared on #<n>) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` when the ride is armed. A ride on `master` with a `fix` recipe that is no fix round, of an issue that declares no `Base:` or of no issue, prints nothing, and so does a `--ref` that names a `goal/**` branch on a task that names no issue, with a `fix` recipe and no fix round. The other lines are [LAUNCH-PREFLIGHT-ARM](dispatch.md#launch-preflight-arm)'s.
- **The goal step** makes the `parent` reads up the dispatched issue's chain to its goal; an issue with no goal goes on. On a dispatch the step lets go on it prints one line, `LEGACY-GRAMMAR Budget <owner>/<repo>#<n>`, for each issue whose `Budget:` it reads from a line at column 0 of a body with no machine block that declares it, and nothing else while the body parser can be read. A terminal goal (`goal/validated`, `goal/reverted`, `goal/abandoned`) goes on with no further read. Under a goal that is not terminal and declares a `Budget:`, it makes the `sub-issues` read of the goal, then of each descendant, then the `ledger` read, and sums what the goal's counted children have spent and what is reserved for them: a closed child with an entry in the ledger counts with that recorded spend, and one with none is charged its cap; on a degraded path every counted child is charged its cap and no spend is counted. A sum over the `Budget:` makes the `comments` read of the goal, keeps the goal's one refusal comment (the write `comment`, where the goal does not already state this refusal), and refuses, exit 1, with `PREFLIGHT REFUSED: the decomposition of goal <goal> overruns its Budget.`, where `<goal>` is `#<n>` for a goal in the dispatched issue's repo and `<owner>/<repo>#<n>` for a goal in another The rest is [LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget)'s.

⚖ **An issue read that fails defers**, exit 0, with the line `→ dispatch deferred — directive unreadable (<the call>) — the next pass retries`, the words of [LAUNCH-BUNDLE-DIRECTIVE](context.md#launch-bundle-directive) for the same read. Not taken: the old launcher's answer, which takes it as an issue that declares no base and rides on `master`.

⚖ **One read, one answer.** The pages of the open-PR list are read once in a pre-flight, and the arming of a fix round is given the answer the duplicate guard had; where that guard does not run, the arming makes the read itself (unverified — no row: that the arming decides on that answer, and its own read). Not taken: a second read, whose answer can differ from the first within one dispatch.

**World:** `homelab-open-prs` — the recorded open-PR list, in which PR #4226 (`fix/issue-4222-fix-round-items`, no label, auto-merge armed) is the one that links #4222 and none links #4300 or #4222 besides. `launcher-vars` — the row's cells are its whole condition. In both the issue, the pods and the goal are the row's own input. A row whose `goal` cell states a goal states it whether or not the goal step runs; `calls?` says whether it was asked.

#### What the pre-flight answers

Legend: the repo is `teststuffstash/homelab`, the rides' namespace is `homelab`, the sub-issue item of homelab#1001 is one LAUNCH-BUDGET-ESTIMATE reserves $2 for (a `body` of 2 000 characters, no `agent-budget/*` label) and `AGENT_WIP_LIMIT` is 1. `argv` = the flags after the repo; every row passes `--recipe .agents/fix.yaml` too, but where it names another recipe. `issue` = the machine block of the issue read (`no block` = the body holds no machine block and no legacy `Base:` line; `the read fails`; `—` = the row states none). `pods` = the pods the pod list holds, each `<name> <phase>`, a pod that reports no container status and no condition, with `own` for the launch's own name and `r1` for `agent-homelab-issue-4300-r1` (`none` = an empty list; `—` = the row states none). `goal` = the issue's goal: `no parent`; or `#600, $3 of $1`, a `task/goal` parent #600 that carries no `goal/*` label, with `Budget: 1`, whose one sub-issue is the closed `homelab#1001` with $3 in the ledger and no sub-issue of its own, and which has no comment; `#600, $3 of $5, a legacy line` = the same goal and child with a budget of 5, declared by the line `Budget: 5` at column 0 of a body with no machine block (`—` = the row states none). `exit?` = `continues`; `own ride` = the launch goes straight to the admission; or the exit code. `lines?` = the lines, each whole, in order, joined by ` + ` (`—` = none). `base?` and `no_arm?` = the ride's (`empty (armed)` or `1`; `—` = the pre-flight did not continue). `calls?` = the reads and writes, in order: `issue`, `pods`, `pulls`, `parent` (a read of a parent), `sub-issues` (a read of an issue's sub-issues), `ledger`, `comments` (the goal's list), `comment` (the write) (`—` = it makes no read and no write).

| description | world | argv | issue | pods | goal | exit? | lines? | base? | no_arm? | calls? |
|---|---|---|---|---|---|---|---|---|---|---|
| a fresh ride of an issue | homelab-open-prs | `--task issue-4300` | no block | none | no parent | continues | — | master | empty (armed) | issue, pods, pulls, parent |
| a declared goal base | homelab-open-prs | `--task issue-4300` | `Base: goal/12-slug` | none | no parent | continues | `→ Base: goal/12-slug (declared on #4300) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` | goal/12-slug | empty (armed) | issue, pods, pulls, parent |
| a fix round reads the list once ⚖ | homelab-open-prs | `--task issue-4222 --work-branch fix/issue-4222-fix-round-items` | no block | none | no parent | continues | `→ pre-flight: resuming open PR #4226 on its branch fix/issue-4222-fix-round-items (fix round)` | master | empty (armed) | issue, pods, pulls, parent |
| an issue read that fails ⚖ | launcher-vars | `--task issue-4300` | the read fails | — | — | 0 | `→ dispatch deferred — directive unreadable (GET /repos/teststuffstash/homelab/issues/4300) — the next pass retries` | — | — | issue |
| a malformed block ends it before any other read | launcher-vars | `--task issue-4300` | a block with the unknown key `Nope: x` | — | — | 1 | `PREFLIGHT REFUSED: malformed machine block on teststuffstash/homelab#4300` | — | — | issue |
| a second launch of a live ride is not stopped by the cap its own pod fills ⚖ | homelab-open-prs | `--task issue-4300` | no block | own Running | no parent | own ride | — | — | — | issue, pods |
| a second launch of a live ride is not a duplicate of its own PR ⚖ | homelab-open-prs | `--task issue-4222` | no block | own Running | no parent | own ride | — | — | — | issue, pods |
| a second launch of a live ride is not gated by its goal ⚖ | homelab-open-prs | `--task issue-4300` | no block | own Pending | #600, $3 of $1 | own ride | — | — | — | issue, pods |
| an own pod that has ended is no live ride | homelab-open-prs | `--task issue-4300` | no block | own Succeeded | no parent | continues | — | master | empty (armed) | issue, pods, pulls, parent |
| the pod of another round fills the cap | homelab-open-prs | `--task issue-4300 --round 2` | no block | r1 Running | — | 3 | `PREFLIGHT REFUSED: 1 agent pod(s) Running in ns homelab ≥ WIP limit 1 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` | — | — | issue, pods, pulls |
| a duplicate under a goal over its budget: the goal is not asked ⚖ | homelab-open-prs | `--task issue-4222` | no block | none | #600, $3 of $1 | 3 | `PREFLIGHT REFUSED: issue #4222 already has open PR #4226 (teststuffstash/homelab, branch fix/issue-4222-fix-round-items) — resume it with --work-branch fix/issue-4222-fix-round-items, don't fork it (FU-042).` | — | — | issue, pods, pulls |
| the cap refuses before the arming says anything ⚖ | homelab-open-prs | `--task issue-4300` | `Base: goal/12-slug` | agent-homelab-issue-4301-r1 Running | — | 3 | `PREFLIGHT REFUSED: 1 agent pod(s) Running in ns homelab ≥ WIP limit 1 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` | — | — | issue, pods, pulls |
| a goal over its budget | homelab-open-prs | `--task issue-4300` | `Base: goal/12-slug` | none | #600, $3 of $1 | 1 | `→ Base: goal/12-slug (declared on #4300) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` + `PREFLIGHT REFUSED: the decomposition of goal #600 overruns its Budget.` | — | — | issue, pods, pulls, parent, sub-issues, sub-issues, ledger, comments, comment |
| a research ride meets no duplicate guard and no cap ⚖ | launcher-vars | `--task research-4300-fanout --recipe .agents/research.yaml` | no block | — | no parent | continues | `→ --no-arm derived from research recipe into master (human-gated PR — the weave, FU-105)` | master | 1 | issue, parent |
| pre-flight off reads no issue and still gates the goal ⚖ | launcher-vars | `--task issue-4300`, with `AGENT_PREFLIGHT=0` | — | — | #600, $3 of $1 | 1 | `PREFLIGHT REFUSED: the decomposition of goal #600 overruns its Budget.` | — | — | parent, sub-issues, sub-issues, ledger, comments, comment |
| a dispatch that names no issue ⚖ | launcher-vars | (none) | — | — | — | continues | — | master | empty (armed) | — |
| a pull-request task names no issue ⚖ | launcher-vars | `--task pr-4226 --ref goal/12-slug` | — | — | — | continues | — | goal/12-slug | empty (armed) | — |
| a goal's legacy Budget: line is metered on a dispatch that goes on | homelab-open-prs | `--task issue-4300` | no block | none | #600, $3 of $5, a legacy line | continues | `LEGACY-GRAMMAR Budget teststuffstash/homelab#600` | master | empty (armed) | issue, pods, pulls, parent, sub-issues, sub-issues, ledger |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PREFLIGHT-ORDER.md"

</details>
