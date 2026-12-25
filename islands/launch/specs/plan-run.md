---
id: IF-PLAN-RUN
use-cases: [UC-1]
schema: plan-run.schema.json
---
# The plan run — which pod a dispatch would have got

*What would the island have done with this dispatch?* A launcher that has its session, and is about to create its pod, starts one process with its own argv and the gateway's answer. The process does what the [dispatch run](dispatch-run.md) does up to the create, changes nothing anywhere, and leaves the pod it would have made in a file.

## Interface — the machine half

| requirement | schema path | command | answer |
|---|---|---|---|
| [LAUNCH-DISPATCH-PLAN](#launch-dispatch-plan) | `arguments`, `records` | `python3 -m launch.plan_run --out <file> --checkout <dir> --admission <file> -- <launcher argv…>` | the records in `<file>` |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-DISPATCH-PLAN](#launch-dispatch-plan) | the plan | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/plan_run/`, passing locally against `islands/launch/src/launch/plan_run.py`, with a stand-in `gh` and `kubectl`; nothing published; the launcher's shadow starts it, [LAUNCH-SWITCH-RIDE-SHADOW](launcher-switch.md#launch-switch-ride-shadow)) |

### LAUNCH-DISPATCH-PLAN

**What it does.** The plan run goes through the steps of [LAUNCH-DISPATCH-RUN](dispatch-run.md#launch-dispatch-run) in their order, by their rules and with their reads, each made once, and stops where that run would send its pod's create. The first step that ends that run ends this one, with the same outcome, the same exit code and the same lines. `--checkout` and the argv after `--` are that run's. ⚖ This run supplies to itself what [LAUNCH-DISPATCH-WHOLE](launch-run.md#launch-dispatch-whole) says a launcher supplies — the ground rules, the two pinned images and the context repos of `circles` — by that requirement's rules. Not taken: its caller setting them — the caller is the old launcher, and a value it set wrong would be read as the island's.

⚖ **It changes nothing.** Where the dispatch run writes, this run goes on as if the write had been done and had succeeded:
- The goal's refusal comment is not written, and the goal's comment list, which is read only for that write, is not read; the refusal stands, with its code and its line.
- The gateway is not asked. ⚖ The answer is the caller's (below). Not taken: an admission of its own, which the gateway would refuse as held by the caller's session, or give in its place. So the run needs no caller token, reads none and has none minted, and a dispatch without one is planned like any other.
- The bundle's ConfigMap is not made. ⚖ The pod has the volume of one that was made at the first try, and no line says that it was written. Not taken: a look at the ConfigMap of that name, which is the caller's own.
- No phase is pushed, no finished pod is removed, and no pod is created. The pod's phase is read in one case only: a pod of the launch's own name that the pod list holds as live, where the caller's answer is the gateway's `dispatch` and the phase decides, as in the dispatch run.

So its calls are the `gh` reads, the pod list, the claims, the read of `agent-uv-cache`, the registry's questions and, under a goal with a `Budget:`, the ledger read ([LAUNCH-PREFLIGHT-LEDGER](ledger.md#launch-preflight-ledger)), and nothing it holds has to be given back. The pod list is read before the caller's pod is made, so a caller that starts this run after its create would find its own ride there and be refused.

**The gateway's answer.** `--admission` names a file of records, each a name, a NUL, a value and a NUL: the outputs of [LAUNCH-ADMIT-HELPER](admission.md#launch-admit-helper) by their names, and `BIND`, the bind that was sent. `GW_SESSION_ID`, `GW_RAIL`, `GW_HARNESS`, `GW_MODEL`, `GW_WIRE_MODEL`, `GW_ENV_KEYS`, `GW_PULL_URL`, `GW_PULL_PRELUDE` and `BIND` must be there and not be empty; `GW_CONTEXT_TOKENS` may be empty or left out; any other record is passed over. ⚖ A file that cannot be read, or lacks one of them, ends the run before any read as `refused`, exit 2, with the line `launch-plan: the admission file has no <name>`, which names the first that is missing in the order above (`GW_SESSION_ID` for a file that cannot be read). Not taken: a plan with a hole in it, whose every comparison would differ. ⚖ The dispatch run's step 1, the argv, comes before the look at this file. Not taken: the file first — an argv that is refused is the old launcher's answer too, and that is what is compared.

⚖ **The pod's name is the island's own.** The bind is made by the rule of [LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher); only a ride named by the clock takes the six digits at the end of the given `BIND`'s name, and a `BIND` that does not end in six digits is then one that is missing. Not taken: the given bind as it is, under which a launcher that names its pod wrong would find the island agreeing.

**What it answers.** The file named by `--out` holds records of the same form. First one `LINE` for each line, as the dispatch run gives them. ⚖ The admission gives no line here, because none was made. Not taken: the line of a dispatch the island did not ask for. Then, when the dispatch goes through, `MANIFEST` with the pod's manifest as the create would have sent it, and `BUNDLE` with the keys of the bundle, sorted and joined by commas, empty when the ride has none; on `refused` and `deferred`, `EXIT` with the exit code. Last `OUTCOME`: `planned`, `refused` or `deferred`. The file is put in place whole, and the run's own exit code says nothing, for the reasons [LAUNCH-PREFLIGHT-RUN](preflight-run.md#launch-preflight-run) gives. A run that is told to stop, or that fails on a fault, leaves no answer file. The answer holds no token: a manifest names the session and never its token ([LAUNCH-POD-ENV-PULL](pod.md#launch-pod-env-pull)).

**What the steps answer in the rows below**, in the words of LAUNCH-DISPATCH-RUN. A dispatch of the base case goes on through every step, and its last line is that of its place, `→ ride size class: standard (agent 6 CPU, 4Gi)`; only the write of a bundle has a later one. With pre-flight off a ride has no bundle; a fix round's bundle has `pr.md`, `reviews.md` and `arbitration.md` beside the two files every bundle has. The image of `agent` is `AGENT_BASE_IMAGE`, and the recipe in the command holds the card, which begins with the ground rules. A live pod of the ride's own name, once the gateway has admitted the launch, refuses it, exit 3, with `PREFLIGHT REFUSED: pod <namespace>/<pod> is <phase> — this (task, round) is already riding`. One open PR that links the issue refuses a dispatch without `--work-branch`, exit 3, with `PREFLIGHT REFUSED: issue #<n> already has open PR #<pr> (<owner>/<repo>, branch <branch>) — resume it with --work-branch <branch>, don't fork it (FU-042).` Comments that cannot be read defer, exit 0. A goal whose spend and caps exceed its `Budget:` refuses, exit 1, with `PREFLIGHT REFUSED: the decomposition of goal #<n> overruns its Budget.`, and the dispatch run would then write one comment on the goal. A command of 131072 bytes or more is refused, exit 2; a recipe of 110 000 bytes makes one.

Unverified — no row: a research task, whose name comes from the clock; its `BIND` without six digits; an `--admission` that cannot be read; which of two missing names is named; `GW_CONTEXT_TOKENS` empty or left out; another record passed over; an argv and an admission file that are both bad; the context repos of `circles` and the image of the Docker daemon, which this run supplies; that the goal's comment list is not read; that the answer holds no token; a run that is told to stop; the registry's questions; that the file is put in place whole.

**World:** each row names its own. `stack-platform` — the `platform` stack, with `homelab` among its repos, is the row the run finds in `stacks.json`. `homelab-4193-fix-round` — the recorded fix round of issue #4191 on PR #4193, branch `fix/issue-4191-extra-specs`. The issue, the pods, the open PRs, the parent, the claims and the admission file are the row's own input unless the row's world records them.

#### What a plan answers

Legend: **the base case** is that of LAUNCH-DISPATCH-RUN, "What a run answers": `homelab --task issue-4300 --recipe .agents/fix.yaml` with `AGENT_STACK_CACHE=0`; the issue #4300 has the title `t`, the text `x`, no label, no comment and no parent; no pod, no open PR, no `agent-uv-cache`, and a claim that declares nothing. `GROUND_RULES_FILE` and `AGENT_BASE_IMAGE` are not set; the checkout's `agents/ground-rules.md` is the line `the rules of the checkout`, and its `images.env` has the one line `AGENT_BASE_IMAGE=r/base:1`. Its admission file holds `GW_SESSION_ID=s-1`, `GW_RAIL=anthropic`, `GW_HARNESS=claude`, `GW_MODEL=claude/opus`, `GW_WIRE_MODEL=opus`, `GW_CONTEXT_TOKENS=200000`, `GW_ENV_KEYS=ANTHROPIC_BASE_URL,ANTHROPIC_AUTH_TOKEN,ANTHROPIC_MODEL`, `GW_PULL_URL=http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-1/env`, a `GW_PULL_PRELUDE` and `BIND=homelab/agentstack-worker/agent-homelab-issue-4300-r1`. `differs` = the one thing in which the row is not the base case (`—` = nothing). `outcome?` = the `OUTCOME`. `exit?` = the `EXIT` (`—` = no such record). `pod?` = the name of the pod in `MANIFEST` (`—` = no such record). `bundle?` = `BUNDLE` (`—` = no such record, `empty` = it is there and empty). `writes?` = every call of the run that is not a read (`none` = there was no such call). `last_line?` = the last `LINE`, whole (`not stated` = the row does not say).

| description | world | differs | outcome? | exit? | pod? | bundle? | writes? | last_line? |
|---|---|---|---|---|---|---|---|---|
| a dispatch that goes through ⚖ | stack-platform | — | planned | — | agent-homelab-issue-4300-r1 | index.txt,issue.md | none | `→ ride size class: standard (agent 6 CPU, 4Gi)` |
| the pod's name is not taken from the caller ⚖ | stack-platform | the `BIND` is `homelab/agentstack-worker/agent-homelab-issue-4300-r9` | planned | — | agent-homelab-issue-4300-r1 | index.txt,issue.md | none | not stated |
| a finished pod of the name is no holder | stack-platform | the pod list holds `agent-homelab-issue-4300-r1`, `Succeeded` | planned | — | agent-homelab-issue-4300-r1 | index.txt,issue.md | none | not stated |
| pre-flight off has no bundle | stack-platform | `AGENT_PREFLIGHT=0` | planned | — | agent-homelab-issue-4300-r1 | empty | none | not stated |
| a fix round's bundle | stack-platform · homelab-4193-fix-round | the task is `issue-4191` with `--work-branch fix/issue-4191-extra-specs`; the issue has no parent; the open-PR list holds #4193 alone, with that head branch, no label and the text `Fixes #4191`; the head's check runs are an empty list | planned | — | agent-homelab-issue-4191-r1 | arbitration.md,index.txt,issue.md,pr.md,reviews.md | none | not stated |
| a caller that asks too late | stack-platform | the pod list holds `agent-homelab-issue-4300-r1`, `Running`, and the read of the phase answers `Running` | refused | 3 | — | — | none | `PREFLIGHT REFUSED: pod homelab/agent-homelab-issue-4300-r1 is Running — this (task, round) is already riding` |
| a second open PR | stack-platform | one open PR, #7 with the head branch `b`, says `Fixes #4300` | refused | 3 | — | — | none | `PREFLIGHT REFUSED: issue #4300 already has open PR #7 (teststuffstash/homelab, branch b) — resume it with --work-branch b, don't fork it (FU-042).` |
| a goal over its budget is refused without a comment ⚖ | stack-platform | the parent is the goal #9, labelled `task/goal`, with `Budget: $1`; #4300 is its one sub-issue, open and labelled `agent-budget/md`, a cap of $2; the ledger has no entry, so the sum is $0 settled + $2 live caps + $0 this dispatch = $2 | refused | 1 | — | — | none | `PREFLIGHT REFUSED: the decomposition of goal #9 overruns its Budget.` |
| comments that cannot be read | stack-platform | the read of the comments answers 502 | deferred | 0 | — | — | none | `→ dispatch deferred — directive unreadable (GET /repos/teststuffstash/homelab/issues/4300/comments?per_page=100) — the next pass retries` |
| a command too long | stack-platform | `.agents/fix.yaml` is 110000 bytes long | refused | 2 | — | — | none | `PREFLIGHT REFUSED: the pod command for agent-homelab-issue-4300-r1 is <n> bytes — at or over the 131072-byte limit of one argument; no pod was created`, `<n>` being the command's length |
| an admission without a session ⚖ | stack-platform | the admission file has no `GW_SESSION_ID` | refused | 2 | — | — | none | `launch-plan: the admission file has no GW_SESSION_ID` |

#### What a plan supplies by itself

Legend: every row is the base case above and ends as `planned`; `differs` as there. `image?` = the image of `agent` in `MANIFEST`. `rules?` = the line of ground rules in the card that the pod's command writes with the recipe.

| description | world | differs | image? | rules? |
|---|---|---|---|---|
| the checkout's pins and ground rules ⚖ | stack-platform | — | r/base:1 | `the rules of the checkout` |
| a pin wins over the caller's image ⚖ | stack-platform | `AGENT_BASE_IMAGE=r/base:0` | r/base:1 | `the rules of the checkout` |
| ground rules of the caller's own | stack-platform | `GROUND_RULES_FILE` names a file that is the line `other rules` | r/base:1 | `other rules` |

#### Which calls a plan makes

Legend: every row is the base case above; `differs` as there. `calls?` = every call of the run, in order, joined by ` → `: a path = the `gh` GET of it, with `R` for `/repos/teststuffstash/homelab`; `pods` = the pod list; `claims` = the claim read; `uv claim` = the read of `agent-uv-cache`.

| description | world | differs | calls? |
|---|---|---|---|
| the reads of a dispatch and no write ⚖ | stack-platform | — | `R/issues/4300` → pods → `R/pulls?state=open&per_page=100` → `R/issues/4300/parent` → claims → `R/issues/4300/comments?per_page=100` → uv claim |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-DISPATCH-PLAN.md"

</details>
