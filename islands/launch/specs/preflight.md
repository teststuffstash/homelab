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

⚖ **A launch whose own pod is live goes straight to the admission.** When the pod list holds a pod named `agent-<repo>-<task>-r<round>` of this launch in any phase but `Succeeded` or `Failed`, the pre-flight answers `own ride`: it runs none of the steps 4 to 6, prints nothing, and the launcher asks the gateway, which holds the key for the live ride and refuses this launch with the line that says to wait for it ([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher), "A (task, round) that is already riding is refused"); where the gateway admits it instead, for a pod that has not pulled its env after 300 s, the pod create refuses it ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)). Not taken: the guards first — the cap would count the ride's own pod, the duplicate guard would find its own PR and the goal step its own goal, and each would refuse a second launch that harms nothing with a line that asks for a repair. Not taken either: a refusal of the pre-flight's own — the gateway's answer is the lock, and a second one beside it was ruled out (#4622). A pod of another round is not the launch's own.

⚖ **The goal step is last.** It is the only step that writes, a comment on the goal, and the one with the most reads. Not taken: the old launcher's order, which gates the goal before it looks for a duplicate, so that a dispatch refused for a duplicate can first post on the goal.

⚖ **The arming's lines come after the refusals of steps 1 to 4.** They say what the ride's PR will do, and a dispatch refused there has no ride. Not taken: the old launcher's order, which prints them first.

**Which dispatch meets which step.** A task `issue-<N>` meets every step. ⚖ A task `research-<N>-<slug>` meets the issue, the base, the arming and the goal step, not steps 3 and 4: a research fan-out rides several times on one issue at once, so an open PR is no duplicate and a cap of one would stop its second ride. ⚖ A task that names no issue — `pr-<N>`, `adhoc-…`, or none passed — meets the arming alone: a person or a drill starts it, and the cap bounds what the scan starts for issues. Not taken: the cap for every task. ⚖ How the ride is started does not matter: a dispatch with `--run`, or an interactive one, meets the steps its task gives it, and a `--recipe` whose task names no issue goes on. Not taken: the old launcher's conditions, under which a `--run` ride of an issue meets no goal gate and a `--recipe` with no issue is refused with exit 2 (unverified — no row passes `--run`). ⚖ Pre-flight off (`AGENT_PREFLIGHT=0`) leaves out steps 1 to 4 for every task, so the ride has no declared `Base:`, as [LAUNCH-CARD-FACTS](context.md#launch-card-facts) says of it; the arming and the goal step stay: it is how a drill rides beside a live ride, and it does not lift a goal's budget. Not taken: every step left out.

**The recipe.** The arming is given `research` for a `--recipe` whose file name starts with `research`, and `fix` for any other recipe and for a dispatch with none.

⚖ **An issue read that fails defers**, exit 0, with the line `→ dispatch deferred — directive unreadable (<the call>) — the next pass retries`, the words of [LAUNCH-BUNDLE-DIRECTIVE](context.md#launch-bundle-directive) for the same read. Not taken: the old launcher's answer, which takes it as an issue that declares no base and rides on `master`.

⚖ **One read, one answer.** The pages of the open-PR list are read once in a pre-flight, and the arming of a fix round is given the answer the duplicate guard had; where that guard does not run, the arming makes the read itself (unverified — no row: that the arming decides on that answer, and its own read). Not taken: a second read, whose answer can differ from the first within one dispatch.

**What the guards answer here**, in the words of their own requirements on [dispatch.md](dispatch.md). The base is `--ref`, else the declared `Base:`, else `master`. A fix ride into `master` or a `goal/**` branch is armed, unless `--no-arm` or its open pull request says otherwise ([LAUNCH-PREFLIGHT-ARM](dispatch.md#launch-preflight-arm)); a research ride into `master` is not, and prints `→ --no-arm derived from research recipe into master (human-gated PR — the weave, FU-105)`. A declared `goal/**` base prints `→ Base: <base> (declared on #<n>) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)`. A malformed block is exit 1, `PREFLIGHT REFUSED: malformed machine block on <owner>/<repo>#<n>`. One open PR that links the issue is exit 3 without `--work-branch`, `PREFLIGHT REFUSED: issue #<n> already has open PR #<pr> (<owner>/<repo>, branch <head>) — resume it with --work-branch <head>, don't fork it (FU-042).`; with its head branch as `--work-branch` the ride goes on, with `→ pre-flight: resuming open PR #<pr> on its branch <head> (fix round)`. As many live pods as the limit is exit 3, `PREFLIGHT REFUSED: <k> agent pod(s) Running in ns <ns> ≥ WIP limit <limit> (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).`; a `Succeeded` pod is not counted. A goal whose spend and caps exceed its `Budget:` is exit 1, `PREFLIGHT REFUSED: the decomposition of goal #<n> overruns its Budget.`; that step reads the parent, the sub-issues of the goal and of each descendant, the ledger and the comments, then writes the comment. Any other step that goes on prints nothing.

**World:** `homelab-open-prs` — the recorded open-PR list, in which PR #4226 (`fix/issue-4222-fix-round-items`, no label, auto-merge armed) is the one that links #4222 and none links #4300 or #4222 besides. `launcher-vars` — the row's cells are its whole condition. In both the issue, the pods and the goal are the row's own input. A row whose `goal` cell states a goal states it whether or not the goal step runs; `calls?` says whether it was asked.

#### What the pre-flight answers

Legend: the repo is `teststuffstash/homelab`, a child's cap is $2 and `AGENT_WIP_LIMIT` is 1. `argv` = the flags after the repo; every row passes `--recipe .agents/fix.yaml` too, but where it names another recipe. `issue` = the machine block of the issue read (`no block`; `the read fails`; `—` = the row states none). `pods` = the pods the pod list holds, each `<name> <phase>` with `own` for the launch's own name and `r1` for `agent-homelab-issue-4300-r1` (`none` = an empty list; `—` = the row states none). `goal` = the issue's goal: `no parent`; or `#600, $3 of $1`, a `task/goal` parent #600 with `Budget: 1`, whose one sub-issue is the closed `homelab#1001` with $3 in the ledger and which has no comment (`—` = the row states none). `exit?` = `continues`; `own ride` = the launch goes straight to the admission; or the exit code. `lines?` = the lines, each whole, in order, joined by ` + ` (`—` = none). `base?` and `no_arm?` = the ride's (`empty (armed)` or `1`; `—` = the pre-flight did not continue). `calls?` = the reads and writes, in order: `issue`, `pods`, `pulls`, `parent` (a read of a parent), `sub-issues` (a read of an issue's sub-issues), `ledger`, `comments` (the goal's list), `comment` (the write); `—` = none.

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

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PREFLIGHT-ORDER.md"

</details>
