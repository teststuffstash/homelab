---
id: IF-DISPATCH
use-cases: [UC-1]
schema: dispatch.schema.json
---
# `agent-session.sh <repo> …` — the launcher CLI the scan calls

*Ride this task at this round, or say why not.* The scan (the coordinator brief and
`coordinator-scan.sh`), the retro and research launchers and the seat's drills call the launcher
with [dispatch params](glossary.md#dispatch-params); it answers with a pod, or with one stderr
line and an exit code before any pod exists. Everything the launcher can derive from the issue,
the claim or the PR it derives here — the base branch, whether the PR is armed, the recipe class,
the goal's funding — so the caller never has to remember it (ADR-094: dispatch params are
launcher-owned).

## Interface — the machine half

| requirement | schema path | exit codes | stderr verdict line |
|---|---|---|---|
| [LAUNCH-DISPATCH-ARGV](#launch-dispatch-argv) | `argv` | 2 | `unknown arg: <flag>` |
| [LAUNCH-DISPATCH-EXIT](#launch-dispatch-exit) | `exit` | 0 · 1 · 2 · 3 | `PREFLIGHT REFUSED: …`, `FATAL: …`, `→ dispatch deferred — …` |
| [LAUNCH-PREFLIGHT-BODY](#launch-preflight-body) | `argv.task`, `exit` | 1 | `PREFLIGHT REFUSED: malformed machine block on <ref> …` |
| [LAUNCH-PREFLIGHT-ARM](#launch-preflight-arm) | `derived.arm` | — | `→ Base: …`, `→ research recipe into …`, `→ --no-arm derived …` |
| [LAUNCH-PREFLIGHT-DUPLICATE](#launch-preflight-duplicate) | `exit` | 0 · 3 | `PREFLIGHT REFUSED: … (FU-042)`, `PREFLIGHT REFUSED (atomic): …` |
| [LAUNCH-PREFLIGHT-GOAL-BUDGET](#launch-preflight-goal-budget) | `derived.goal`, `exit` | 0 · 1 | `PREFLIGHT REFUSED: the decomposition of goal #<n> overruns its Budget.` |
| [LAUNCH-DISPATCH-RECIPE](#launch-dispatch-recipe) | `argv.recipe`, `derived.recipe` | 2 | `FATAL: <recipe> is not parseable YAML …` |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-DISPATCH-ARGV](#launch-dispatch-argv) | the call | 🚧 WIP → #3861 (its 4 rows are cases sourced from this page, passing locally in `islands/launch/tests` against `islands/launch/src/launch/argv.py`; nothing published; no flag but `--max-turns` has a row, nor has a missing or ill-typed value; the `argv-max-turns` family is not run as a comparison) |
| [LAUNCH-DISPATCH-EXIT](#launch-dispatch-exit) | the call | 🚧 WIP → #3861 (7 of the 8 rows of "Which code a verdict carries" are cases sourced from this page, passing locally in `islands/launch/tests` against the components that meet each verdict — `argv.py`, `base_read.py` with `agents/issue_body.py` called in place, `directive.py` over the recorded world `homelab-1622-issue`, `launcher_admission.py` over `stack-platform` and `gw-defer`, and `duplicate.py` over the recorded world `homelab-open-prs`; nothing published; "the ride ran" has no case — no pod create or follow is built in the island; the `pod?` column is not asserted; the codes of the prose's other verdicts have no row) · ⚖ the two defer conventions |
| [LAUNCH-PREFLIGHT-BODY](#launch-preflight-body) | preflight | 🚧 WIP → #3861 (its 3 rows are cases sourced from this page, passing locally in `islands/launch/tests` against `islands/launch/src/launch/base_read.py`, with `agents/issue_body.py` called in place; nothing published; the unreachable-parser degrade, the other malformed shapes and the `Touches:` / `Budget:` reads have no row; the `preflight-malformed-block` and `base-arm-authoring` families are not run as a comparison) |
| [LAUNCH-PREFLIGHT-ARM](#launch-preflight-arm) | preflight | 🚧 WIP → #3861 (the 8 rows of "The base and the overrides", the 4 rows of "Arming by base and recipe" and the 7 rows of "A fix round's open PR" are cases sourced from this page, passing locally in `islands/launch/tests` against `islands/launch/src/launch/arm.py` — the 8 with `islands/launch/src/launch/argv.py` parsing the flags, the 7 over the recorded world `homelab-open-prs`, each with the line its `line?` cell states; the 11 rows of "What the arming says" are cases sourced from this page, passing locally against the same `arm.py`, with `argv.py` parsing the flags as for the 8; the 11 rows of "The lines of a fix round" are cases sourced from this page over the recorded world `homelab-open-prs`, passing locally against the same `arm.py`, with `argv.py` parsing the flags as for the 8; nothing published; the stream the lines are printed on has no row; the line of a work-branch PR whose `labels` is not a list and the line of a list whose answer is not a list have no row; a research ride on a passed `--ref` that is not a `goal/**` branch, `--no-arm` beside a passed `--ref`, a research ride with `--no-arm`, a research ride on a declared base that is not protected, and which `NOT armed` reason is named when two hold have no line row; a passed `--ref` that names `master` or a `goal/**` branch on a work-branch round and a `--ref` with an empty value have no row; an answer that is not a list, a second page of the list, two open PRs of one head branch and a PR whose `labels` is not a list have no row; the `base-arm-*` and `major-arm-guard-*` families are not run as a comparison) |
| [LAUNCH-PREFLIGHT-DUPLICATE](#launch-preflight-duplicate) | preflight | 🚧 WIP → #3861 (7 of the 9 rows of "Duplicates and the cap" are cases sourced from this page over the recorded world `homelab-open-prs`, passing locally in `islands/launch/tests` against `islands/launch/src/launch/duplicate.py`; its 2 `launcher-vars` rows and the 11 rows of "Which pods hold a slot" are cases sourced from this page, passing locally against `islands/launch/src/launch/wip_cap.py`; the 10 rows of "The pod list and the limit" are cases sourced from this page, each with the answer of the pod read its `pod_read` cell states, passing locally against `read_wip_cap` of the same `wip_cap.py`; nothing published; no component makes the pod read against a cluster, and nothing calls the cap from a pre-flight; a limit written with a sign, with spaces around it or with a decimal point, a limit of `0` beside a live pod, an answer of the pod read that is a JSON value other than an object, an answer whose `items` is not a list, an item of the list that is not an object, a `Succeeded` or `Failed` pod whose `agent` container reports no terminated state, a pod whose only terminated container is not named `agent`, a pod that is not `Pending` with an `Unschedulable` condition, a `PodScheduled` condition that is `False` with another reason, a pod with no readable creation time and a pod with two statuses for its `agent` container have no row; an answer that is not a list, a keyword in another letter case or with a colon, the keyword `implements`, a `#N` that is the head of a longer number, a PR with a `null` body, a second page of the list, three or more linking PRs, two linking PRs under a `--work-branch` and which stream the resume line is printed on have no row; the existing-pod and pod-create-race arms have no row and no fixture; the `fu042-guard-a` and `fu042-wip-cap` families are not run as a comparison) |
| [LAUNCH-PREFLIGHT-GOAL-BUDGET](#launch-preflight-goal-budget) | preflight | 🚧 WIP → #3861 (the 5 rows of "The refusal comment", the 2 rows of "The walk", the 6 rows of "A chain the row states" and the 8 rows of "What a parent read answers" are cases sourced from this page, passing locally in `islands/launch/tests` — the refusal comment against `islands/launch/src/launch/budget_refusal.py`, the walk's 2 rows over the recorded world `homelab-278-parents`, the 6 rows in `launcher-vars`, each with the answers of the parent reads its `parent_reads` cell states, and the 8 rows in `launcher-vars`, each with the HTTP answer its `status` and `body` cells state, against `islands/launch/src/launch/goal_walk.py`, with `agents/issue_body.py` called in place; nothing published; the 14 rows of "The gate" are cases sourced from this page in `launcher-vars`, each with the goal state its `goal_state` cell states, passing locally against `islands/launch/src/launch/goal_gate.py`; the 8 rows of "The dispatch's own reservation" are cases sourced from this page in `launcher-vars`, each with the three terms of the sum and their sum as its cells state them, passing locally against the same `goal_gate.py`; the 15 rows of "A riding child and a child named twice" are cases sourced from this page in `launcher-vars`, each with the entries its `children` cell states, passing locally against the same `goal_gate.py`; the 21 rows of "Which descendants the gate counts" are cases sourced from this page in `launcher-vars`, each with the descendants its `descendants` cell states, passing locally against `islands/launch/src/launch/goal_children.py` and the same `goal_gate.py`; the 9 rows of "The descendants the walk gives" are cases sourced from this page in `launcher-vars`, each with the answers of the sub-issue reads its `sub_issue_reads` cell states, passing locally against `islands/launch/src/launch/goal_descendants.py`; the 4 rows of "The goal's own sub-issue read" are cases sourced from this page in `launcher-vars`, each with the answers of the sub-issue reads its `sub_issue_reads` cell states, passing locally against the same `goal_descendants.py`; the deferral is the walk component's answer, and no row shows a pre-flight that skips the gate or exits 0; no component reads the ledger or sends a sub-issue read to GitHub, and nothing calls the walk of the descendants or the gate from a pre-flight; the 3 rows of "A sub-issue answer's pages" are cases sourced from this page in `launcher-vars`, each with the answers of the sub-issue reads its `sub_issue_reads` cell states, passing locally against `islands/launch/src/launch/goal_descendants.py`; the 2 rows of "The descendants of a recorded goal tree" are cases sourced from this page over the recorded world `homelab-3480-sub-issues`, passing locally against the same `goal_descendants.py`; no component sends a parent read to GitHub, and nothing calls the walk from a pre-flight; the card of an issue with no parent, a 200 whose `number` is not a whole number while its `labels` is a list, or whose `labels` is not a list while its `number` is a whole number, a parent whose label is not an object or that has no `body`, a 404 whose `message` differs from `No parent issue found` in its letter case only, a redirect, a chain that leads back to an issue it already holds, a `Budget:` in the legacy line form on a stated ancestor, a malformed machine block on an ancestor (on the `task/goal` ancestor itself the walk stops on the label and does not read the body, so it refuses nothing there), a parent in another repo, a second refusal comment, a failed create or patch, and the refusal's own exit 1 have no row; the `goal-ancestor`, `goal-budget-gate` and `goal-budget-refusal` families are not run as a comparison) |
| [LAUNCH-DISPATCH-RECIPE](#launch-dispatch-recipe) | the recipe | 🚧 WIP → #3861 (its 6 rows are cases sourced from this page, passing locally in `islands/launch/tests` against `islands/launch/src/launch/recipe.py`, with `agents/recipe-lint.sh` called in place; nothing published; a splice that breaks the YAML, the selection line, the FATAL line's reproduce command and the base64 ride inside the harness command have no row; no replay family exists for a comparison) |

## The call

### LAUNCH-DISPATCH-ARGV

The first argument is the repo (the claim's `repos[].name`, also the pod's namespace). Every other
argument is a flag (`agents/agent-session.sh` `REPLAY:argv-parse`, :100–123): `--task`
`issue-<N>` | `pr-<N>` | `research-<N>-<slug>`, `--round <r>` (default 1), `--recipe <path>` (the
launcher builds the harness command — never `--run` with it), `--work-branch <b>` (a fix round
resumes that PR branch), `--ref <base>`, `--max-turns <n>`, `--context-repo <url>` (repeatable),
and the operator overrides `--harness`, `--model`, `--docker`, `--size`, `--no-arm`,
`--openrouter-secret`, `--no-attach`. A flag the grammar does not know is a usage refusal, never
swallowed — a bare `--help` used to become the repo name: the parse exits 2 with the one stderr line `unknown arg: <flag>`. A parse that meets no unknown flag refuses nothing and prints nothing. `--max-turns` sets both harnesses' caps
at once (`GOOSE_MAX_TURNS` and `CLAUDE_MAX_TURNS`), because the harness is decided after the parse. Without `--max-turns` neither cap is exported.
`--model` is an override on the old path and a refusal on a gateway ride
([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher)).

**World:** `launcher-vars` — the argv is the row's whole condition.

#### What the parse leaves behind

Legend: `argv` = the flags after the repo (`(none)` = no flag); `goose_max_turns?` / `claude_max_turns?` = the
exported caps (`<unset>` = not exported). `—` in a cap cell = the parse refused before any cap was exported. `rc?` = the parse's own exit (0 = it refused nothing, and the launch goes on). `stderr?` = the line the parse prints (`—` = none).

| description | world | argv | goose_max_turns? | claude_max_turns? | rc? | stderr? |
|---|---|---|---|---|---|---|
| documented-goose | launcher-vars | `--max-turns 200` | 200 | 200 | 0 | — |
| documented-claude | launcher-vars | `--max-turns 80` | 80 | 80 | 0 | — |
| no-flag | launcher-vars | (none) | `<unset>` | `<unset>` | 0 | — |
| unknown-flag | launcher-vars | `--bogus-flag` | — | — | 2 | `unknown arg: --bogus-flag` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-DISPATCH-ARGV.md"

</details>

### LAUNCH-DISPATCH-EXIT

The exit code is the caller's whole machine answer; the stderr line is the human one. **0** — the
ride ran (headless: the launcher followed the pod to its end), or it was deferred by a read the
launcher could not make (the issue, its comments, the newest review, the CI log, the open-PR list, the agent-pod list, a parent of the issue) or,
on the old path, by a capacity gate (the Go window, both subscription rails latched, the account
credit floor); or the (task, round) is already riding — a live holder of the same key found before the admission request ([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher), "A live same-key holder"): one `→ already riding — …` line, no request, no new pod. **1** — a refusal about the work: a malformed machine block, a goal over budget, a
chainless stack without a routed verdict; and a capacity defer from the gateway or the old router.
**2** — a usage refusal: an argv the parse refuses (a flag the argv grammar does not know), a `--recipe` that does not exist or does not parse, `--model` or an
interactive ride under the gateway, an argv over the 128 KiB element ceiling. **3** — a refusal
about the cluster: a duplicate PR for the issue, a pod of this (task, round) that is live at the pod create or wins the create race ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)), the WIP cap, a poisoned
`devbox.lock`, a session key expiring within 30 minutes, `pr-open.sh` missing
(`agents/agent-session.sh`: 92, 120, 293–329, 628, 649, 745–755, 1446, 1500, 1631, 1672–1753,
1772–1984, 2103, 2428, 2842–3016, 3049).

⚖ **A deferral exits 0 or 1 depending on who deferred.** The pre-flight reads and the old capacity
gates exit 0 (the dispatcher sees success and the next pass retries); a gateway `defer` and a
router `defer` exit 1 with the same "the next pass retries" meaning. A caller cannot tell a
deferral from a completed ride by the code alone — it reads the stderr line. The redrawn contract
is one deferral code with the reason on the line (unverified — expected once the old gates retire:
the gateway defer is then the only capacity deferral, and the read deferrals can take its code).

Every refusal, every deferral and the already-riding report is met before the launcher creates a pod, so none of them creates one; the already-riding report leaves the holder's pod as it is. A ride that ran leaves its pod, which ends by itself (the pod never restarts).

**World:** each row names its own: `launcher-vars` (the verdict cell is the row's whole condition), `stack-platform` (the recorded platform stack row and `AGENT_GATEWAY=sessions`; with `gw-defer`, the gateway's answer; the pod phase `Running` of the row "the (task, round) is already riding" is its verdict cell's), `homelab-1622-issue` (the recorded issue read, with the comments read failing) and `homelab-open-prs` (the recorded open-PR list, with the one body the row's verdict cell replaces).

#### Which code a verdict carries

Legend: `verdict` = the condition the launcher meets (`decision: defer` = the gateway's answer to the admission request is a `defer`; `with AGENT_GATEWAY=sessions` = the dispatching pod carries that knob, which, with the platform stack row of the row's world, makes the ride one under the gateway — [LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher); `gh api …/issues/<n>/comments` fails = the row's own input: the launcher's read of the dispatched issue's comments — issue #1622 in the row's world — fails, whatever comments that world records); `rc?` = its exit code; `pod?` = whether the launcher created a pod, and which pod of the ride's name exists afterwards (`yes (self-terminating)` = it created the ride's pod, which ends by itself; `no` = it created none; `the holder's only` = none created; the holder's pod is left as it is). In every row the verdict is the one condition the launcher meets: no other refusal or deferral the requirement's prose lists — a malformed machine block, a goal over budget, the WIP cap among them — holds for the ride.

| description | world | verdict | rc? | pod? |
|---|---|---|---|---|
| the ride ran | launcher-vars | headless ride followed to its end | 0 | yes (self-terminating) |
| the (task, round) is already riding ⚖ | stack-platform | a live holder of the same key found before the admission request: `--task issue-42 --round 1`, and the pod `agent-<repo>-issue-42-r1` is `Running` | 0 | the holder's only |
| an unreadable directive defers ⚖ | homelab-1622-issue | `gh api …/issues/<n>/comments` fails | 0 | no |
| a gateway defer ⚖ | stack-platform · gw-defer | `decision: defer` | 1 | no |
| a malformed machine block | launcher-vars | a malformed machine block: the issue's machine block (the `---`-fenced block that declares `Base:`) with an unknown key | 1 | no |
| an unknown flag | launcher-vars | `--bogus-flag`, a flag the argv grammar does not know | 2 | no |
| `--model` on a gateway ride | stack-platform | `--model x` with `AGENT_GATEWAY=sessions` | 2 | no |
| a second open PR for the issue | homelab-open-prs | a duplicate PR for the issue: `--task issue-4222`, and two open PRs say `Fixes #4222` — #4226 as recorded, and #3056 with its body replaced by `Fixes #4222` | 3 | no |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-DISPATCH-EXIT.md"

</details>

## Preflight — refuse before a pod exists

### LAUNCH-PREFLIGHT-BODY

Every body-grammar read goes through the one parser (`agents/issue_body.py`, ADR-122 (3);
`agents/agent-session.sh` `REPLAY:preflight-body-parser`, :48–70): the `---`-fenced machine block
first, the legacy line form as the transition fallback, which prints one
`LEGACY-GRAMMAR <key> <repo>#<n>` line to stderr per fall-through (the migration meter, never
suppressed). A **malformed** block — an unknown key, an indented line, a duplicate key, an
unterminated fence — is not "no declaration": the author believes they declared one, so the
launcher refuses with exit 1 before any pod, branch or key exists. A read that meets no malformed block refuses nothing, and the launch goes on. An unreachable parser (no
python3) is the one degrade: loud, and the key reads as absent. `Base:` is read this way
(`REPLAY:base-declared-read`, :1135); `Touches:` too, when the claim declares `specs`
([LAUNCH-CARD-SPECS-PROCESS](context.md#launch-card-specs-process)); `Budget:` through
`goal-budget.sh` on the same parser. A declared `Base:` that is `master` or a `goal/**` branch is the ride's base and arms its PR when no `--ref`, `--no-arm` or `--work-branch` is passed and the recipe is fix; a research recipe arms into a `goal/**` base and not into `master` ([LAUNCH-PREFLIGHT-ARM](#launch-preflight-arm)).

**World:** `launcher-vars` with the issue body as the row's input; every row reads issue `teststuffstash/homelab#1460`.

#### The `Base:` read

Legend: `body` = how the issue declares `Base: goal/12-slug`; `arm?` = whether the PR will be
armed — a declared `Base:` that is `master` or a `goal/**` branch arms ([LAUNCH-PREFLIGHT-ARM](#launch-preflight-arm)); `meter?` = the `LEGACY-GRAMMAR <key> <repo>#<n>` line on stderr, where `<key>` is the key's name without its colon (`Base`) and `<repo>#<n>` is the issue as `<owner>/<repo>#<n>` (`none` = no such line); `rc?` = the exit of the read (0 = the launch goes on). `armed` in `arm?` = the PR will be armed; `—` in `arm?` / `meter?` = the launch refused before that point. No row passes `--ref`, `--no-arm` or `--work-branch`, and every row rides the fix recipe. In every row the parser is reachable (python3 is present), so the read does not degrade.

| description | world | body | arm? | meter? | rc? |
|---|---|---|---|---|---|
| block-authored | launcher-vars | `---` block, `Base: goal/12-slug` | armed | none | 0 |
| legacy-line | launcher-vars | the legacy line form: column-0 `Base: goal/12-slug` | armed | `LEGACY-GRAMMAR Base teststuffstash/homelab#1460` | 0 |
| block-malformed | launcher-vars | `---` block with an unknown key `Nope` | — | — | 1 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PREFLIGHT-BODY.md"

</details>

### LAUNCH-PREFLIGHT-ARM

Whether the ride's PR is armed for auto-merge is **derived**, never asked for (`--no-arm` stays
as an explicit operator override; finalize reads `AGENT_ARM_PR=0`). The ride's base is `--ref` when the flag is passed, else the issue's declared `Base:`, else `master`. A base that is
`master` or a `goal/**` integration branch forks from it and arms; any other base forks from it,
opens the PR against it and does not arm — stacked work on an unmerged branch is human-gated by
construction (`REPLAY:base-arm-guard`, :1161). An explicit `--ref` wins over the declaration, and the base it names arms or does not by the same rule. `--no-arm` leaves the PR un-armed whatever the base, the recipe and the work branch's open PR are. A
research recipe into a `goal/**` base arms (the human read is the goal's assembly); into anything
else it does not (`REPLAY:research-arm-guard`, :1245). A fix round on an existing branch (`--work-branch`) reads that
branch's open PR: the first PR of the repo's open-PR list whose head branch is the work branch. The list is the read of [LAUNCH-PREFLIGHT-DUPLICATE](#launch-preflight-duplicate), `GET /repos/<owner>/<repo>/pulls?state=open&per_page=100`, every page. An un-armed `major` PR — it carries a label named `major`, and its `auto_merge` is `null` — stays un-armed (the human-merge lane), and an unreadable PR
list — the read of a page fails, or its answer is not a list — is not armed either, and neither is a work-branch PR whose `labels` is not a list — the launcher does not arm what it cannot classify
(`REPLAY:major-arm-guard`, :1263). Any other open PR of the work branch — one not labelled `major`, or a `major` one with auto-merge armed — leaves the arming as the base decides, and so does a work branch with no open PR.

⚖ **The work branch's PR is found in the one open-PR list.** The launcher does not ask for the list of one head branch (`…/pulls?state=open&head=<owner>:<branch>`), and it does not ask `gh pr list --head`. The whole list holds every open PR with its `head.ref`, its `labels` and its `auto_merge`, and it is the list the duplicate-PR guard reads for the same ride.

⚖ **A work branch with no open PR arms as the base decides.** There is no PR to classify, so no PR is left un-armed. Whether a fix round may run on a branch that has no open PR is not this requirement's.

⚖ **The list is read only when it can change the arming.** Without `--work-branch`, or when the base, the recipe or `--no-arm` already leaves the PR un-armed, the launcher does not read the list: the arming is already decided whatever the list holds.

⚖ **The base decides the arming, whoever named it.** A `--ref` that names a branch other than `master` or a `goal/**` branch leaves the PR un-armed, as a declared `Base:` of that name does: auto-merge into a branch that is not protected merges when the PR opens. The old launcher's guard, the one cited above, runs only on a declared `Base:` and arms the base a `--ref` names; that a `--ref` base is un-armed is this page's judgment, not what that guard does.

⚖ **A passed `--ref` wins even when it names `master`.** The launcher tells a passed `--ref master` from no `--ref`: an issue that declares `Base: feature-x` and is dispatched with `--ref master` rides on `master`.

The launcher says what it derived, in at most two lines, and on a fix round in at most one more; `<n>` is the dispatched issue's number. An issue that declares a `Base:` gets one `→ Base:` line, and an issue that declares none gets no such line. With `--ref` passed the line is `→ Base: <declared> declared on #<n> but --ref <ref> was passed — the explicit flag wins`. Without `--ref` it is `→ Base: <base> (declared on #<n>) — forking from it, PR opens against it, auto-merge <arming>`, where `<arming>` is `ARMED (protected integration branch)` when the base, the recipe and `--no-arm` leave the PR armed (on a fix round, before the read of its open PR — the ⚖ "The lines say what was derived"), and otherwise the first of these three that holds: `NOT armed (base is not a protected goal/** or master branch)` for a base that is not `master` or a `goal/**` branch; `NOT armed (--no-arm was passed)` with `--no-arm`; `NOT armed (research recipe)` for a research recipe. A second line follows only without `--no-arm`. A research recipe gets `→ research recipe into <base>: auto-merge ARMED — the human read is the goal's assembly (goal→master), not this hop` into a `goal/**` base, and `→ --no-arm derived from research recipe into <base> (human-gated PR — the weave, FU-105)` into any other base. A recipe that is not research gets `→ --no-arm derived: --ref <ref> is not a protected goal/** or master branch` when `--ref` is passed and names a base that is not `master` or a `goal/**` branch, and no second line otherwise.

⚖ **The lines say what was derived.** The `→ Base:` line's last words are the ride's arming, not the base's alone: a protected declared base under `--no-arm`, or under a research recipe that does not arm, reads `NOT armed`. On a fix round they are the arming that the base, the recipe and `--no-arm` derive, before the read of the work branch's open PR: when that read leaves the PR un-armed, a protected declared base still reads `ARMED`, and the fix round's line, printed after it, says what left the PR un-armed — one line for each read that decided, as a fix round's line comes from the read that decided. Not taken: a fourth `NOT armed (…)` reason on the `→ Base:` line, a wording no launcher prints, which would hold the line until the open-PR list is read. A `--ref` base that leaves the PR un-armed gets its own `→ --no-arm derived:` line, because nothing else would say why the PR is not armed. `--no-arm` gets no line of its own: the operator passed it, and with it a research recipe gets no second line either. The old launcher prints `ARMED` for every protected declared base, whatever `--no-arm` and the recipe then decide, prints no line for a base a `--ref` names, and prints the research recipe's line with `--no-arm` too. A line whose meaning is unchanged keeps the old launcher's wording; the un-armed `major` line of a fix round is the one exception.

On a fix round the read of the work branch's open PR adds one line, after the lines above, when it is what leaves the PR un-armed; `<b>` is the work branch. An un-armed `major` PR gets `→ --no-arm derived: <b> is the branch of an UN-ARMED major PR #<pr> — a fix round never arms the human-merge lane (homelab#2033)`, where `<pr>` is that PR's number. An unreadable PR list, and a work-branch PR whose `labels` is not a list, get `→ --no-arm derived: could not read the open PR for <b> (rule #6 — a fix round must not arm what it cannot classify; the coordinator arms a worker PR itself if it should be armed)`. Any other fix round gets no such line: one whose PR leaves the arming as the base decides, one with no open PR on the work branch, and one whose list is not read.

⚖ **A fix round's line comes from the read that decided.** The un-armed `major` line is plain text, where the old launcher prints `major` between backticks: a terminal line is not Markdown. The unreadable line still says `the open PR for <b>`, though the launcher reads the repo's whole open-PR list: what it could not classify is that PR. A work-branch PR whose `labels` is not a list gets the unreadable line too, because it is the same refusal to arm what cannot be classified. A fix round whose list is not read gets no line from this read, because this read did not decide the arming — an un-armed `major` PR under a base that does not arm prints nothing about `major`.

⚖ **The open PR's own base plays no part.** The launcher reads a work-branch PR's head branch, its labels and its `auto_merge`, and not the branch the PR opens into: a fix round on a declared `goal/**` base whose open PR opens into `master` arms or does not as that PR's labels and auto-merge state decide. Not taken: leaving a fix round un-armed when its PR's base is not the ride's base — the old guard, which asks for the PR's number, labels and auto-merge request only, does not read it either.

> **External:** `GET /repos/<owner>/<repo>/pulls?state=open` answers `auto_merge` as `null` for a PR without auto-merge enabled, and as an object for a PR with it (the recorded world `homelab-open-prs`, 2026-12-08: `null` on three PRs, an object on #4226; not read against GitHub's docs).

**World:** `launcher-vars` for "The base and the overrides", "What the arming says" and "Arming by base and recipe" — the flags, the declared `Base:`, the base and the recipe are the row's whole condition, and no GitHub read decides these rows' arming or their lines; for "A fix round's open PR" and "The lines of a fix round", `homelab-open-prs` — the open-PR list of `teststuffstash/homelab`, recorded into the island ([worlds/README.md](worlds/README.md#github-worlds-recorded-into-the-island)); a row's `work_branch_pr` cell says which recorded PR's labels it replaces, if any, or that the list read fails.

#### The base and the overrides

Legend: `ref` = `--ref` (`—` = the flag is not passed); `declared` = the issue's declared `Base:` (`—` = the issue declares none); `recipe` = fix or research; `no_arm_flag` = `--no-arm` (`passed` = the flag is passed; `—` = it is not); `base?` = the ride's base; `no_arm?` = the derived `NO_ARM` (`empty (armed)` = not set, so the PR arms; `1` = set, so the PR is not armed). No row has a work branch.

| description | world | ref | declared | recipe | no_arm_flag | base? | no_arm? |
|---|---|---|---|---|---|---|---|
| nothing passed, nothing declared | launcher-vars | — | — | fix | — | master | empty (armed) |
| a declared base and no flag | launcher-vars | — | `goal/12-slug` | fix | — | goal/12-slug | empty (armed) |
| a passed ref wins over the declaration ⚖ | launcher-vars | `feature-y` | `goal/12-slug` | fix | — | feature-y | 1 |
| a passed ref to a goal branch | launcher-vars | `goal/12-slug` | `feature-x` | fix | — | goal/12-slug | empty (armed) |
| a passed ref to master ⚖ | launcher-vars | `master` | `feature-x` | fix | — | master | empty (armed) |
| no-arm on a base that arms | launcher-vars | — | — | fix | passed | master | 1 |
| no-arm on a research ride into a goal branch | launcher-vars | — | `goal/418-answers-match-the-printed-law` | research | passed | goal/418-answers-match-the-printed-law | 1 |
| a research ride on a passed ref | launcher-vars | `goal/418-answers-match-the-printed-law` | — | research | — | goal/418-answers-match-the-printed-law | empty (armed) |

#### What the arming says

Legend: `ref` = `--ref` (`—` = the flag is not passed); `declared` = the issue's declared `Base:` (`—` = the issue declares none); `recipe` = fix or research; `no_arm_flag` = `--no-arm` (`passed` = the flag is passed; `—` = it is not); `lines?` = the lines the launcher prints about the base and the arming, each whole, in their order, two lines joined by ` + ` (`—` = it prints none). Every row dispatches issue #1460, and no row has a work branch.

| description | world | ref | declared | recipe | no_arm_flag | lines? |
|---|---|---|---|---|---|---|
| the line of a declared goal base | launcher-vars | — | `goal/12-slug` | fix | — | `→ Base: goal/12-slug (declared on #1460) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` |
| the line of a declared base that is not protected | launcher-vars | — | `feature-x` | fix | — | `→ Base: feature-x (declared on #1460) — forking from it, PR opens against it, auto-merge NOT armed (base is not a protected goal/** or master branch)` |
| no line when nothing is declared or passed | launcher-vars | — | — | fix | — | — |
| the lines of a passed ref over a declaration ⚖ | launcher-vars | `feature-y` | `goal/12-slug` | fix | — | `→ Base: goal/12-slug declared on #1460 but --ref feature-y was passed — the explicit flag wins` + `→ --no-arm derived: --ref feature-y is not a protected goal/** or master branch` |
| the line of a passed ref to master over a declaration ⚖ | launcher-vars | `master` | `feature-x` | fix | — | `→ Base: feature-x declared on #1460 but --ref master was passed — the explicit flag wins` |
| the line of a passed ref with no declaration ⚖ | launcher-vars | `feature-y` | — | fix | — | `→ --no-arm derived: --ref feature-y is not a protected goal/** or master branch` |
| the lines of a research ride into a declared goal base | launcher-vars | — | `goal/418-answers-match-the-printed-law` | research | — | `→ Base: goal/418-answers-match-the-printed-law (declared on #1460) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` + `→ research recipe into goal/418-answers-match-the-printed-law: auto-merge ARMED — the human read is the goal's assembly (goal→master), not this hop` |
| the line of a research ride into master | launcher-vars | — | — | research | — | `→ --no-arm derived from research recipe into master (human-gated PR — the weave, FU-105)` |
| the lines of a research ride into a declared master ⚖ | launcher-vars | — | `master` | research | — | `→ Base: master (declared on #1460) — forking from it, PR opens against it, auto-merge NOT armed (research recipe)` + `→ --no-arm derived from research recipe into master (human-gated PR — the weave, FU-105)` |
| the line of no-arm on a declared goal base ⚖ | launcher-vars | — | `goal/12-slug` | fix | passed | `→ Base: goal/12-slug (declared on #1460) — forking from it, PR opens against it, auto-merge NOT armed (--no-arm was passed)` |
| no line for no-arm when nothing is declared ⚖ | launcher-vars | — | — | fix | passed | — |

#### Arming by base and recipe

Legend: `base` = the declared/derived base; `recipe` = fix or research; `no_arm?` = the derived `NO_ARM` (`empty (armed)` = not set, so the PR arms; `1` = set, so the PR is not armed). No row passes `--ref` or `--no-arm`, and no row has a work branch.

| description | world | base | recipe | no_arm? |
|---|---|---|---|---|
| base-arm-master | launcher-vars | master | fix | empty (armed) |
| base-arm-nonprotected | launcher-vars | feature-x | fix | 1 |
| base-arm-research-master | launcher-vars | master | research | 1 |
| base-arm-research-goal | launcher-vars | goal/418-answers-match-the-printed-law | research | empty (armed) |

#### A fix round's open PR

Legend: `base` = the declared/derived base; `recipe` = fix or research; `work_branch` = `--work-branch`; `work_branch_pr` = the
open PR whose head branch is the work branch, with its labels and its auto-merge state, and whether the row replaces its labels (`as recorded` = the row changes nothing of the list; `none` = no open PR has that head branch; `the list read fails` = the open-PR list read fails, so no PR is known); `no_arm?` = the derived `NO_ARM` (`empty (armed)` = not set, so the PR arms; `1` = set, so the PR is not armed); `line?` = the line the launcher prints about the work branch's open PR, whole (`—` = it prints none). No row passes `--ref` or `--no-arm`. In the row whose `base` is `feature-x` the list is not read, so the base of the recorded PR (`master`) plays no part in it.

| description | world | base | recipe | work_branch | work_branch_pr | no_arm? | line? |
|---|---|---|---|---|---|---|---|
| major-arm-guard-ordinary | homelab-open-prs | master | fix | `fix/issue-4222-fix-round-items` | #4226, as recorded: no label, auto-merge armed | empty (armed) | — |
| major-arm-guard-armed-major ⚖ | homelab-open-prs | master | fix | `fix/issue-4222-fix-round-items` | #4226 with its labels replaced by the one label `major`; auto-merge armed | empty (armed) | — |
| major-arm-guard-unarmed-major ⚖ | homelab-open-prs | master | fix | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | 1 | `→ --no-arm derived: fix/class6-kubernetes-1-37 is the branch of an UN-ARMED major PR #3056 — a fix round never arms the human-merge lane (homelab#2033)` |
| a PR that is neither major nor armed | homelab-open-prs | master | fix | `fix/class6-kubernetes-1-37` | #3056, as recorded: no label, not armed (`auto_merge` `null`) | empty (armed) | — |
| no open PR on the work branch ⚖ | homelab-open-prs | master | fix | `fix/no-such-branch` | none | empty (armed) | — |
| major-arm-guard-unreadable ⚖ | homelab-open-prs | master | fix | `fix/issue-4222-fix-round-items` | the list read fails | 1 | `→ --no-arm derived: could not read the open PR for fix/issue-4222-fix-round-items (rule #6 — a fix round must not arm what it cannot classify; the coordinator arms a worker PR itself if it should be armed)` |
| an un-armed major PR under a base that does not arm ⚖ | homelab-open-prs | feature-x | fix | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | 1 | — |

#### The lines of a fix round

Legend: `ref` = `--ref` (`—` = the flag is not passed); `declared` = the issue's declared `Base:` (`—` = the issue declares none); `recipe` = fix or research; `no_arm_flag` = `--no-arm` (`passed` = the flag is passed; `—` = it is not); `work_branch` = `--work-branch`; `work_branch_pr` = the open PR whose head branch is the work branch, with its labels and its auto-merge state, and whether the row replaces its labels (`as recorded` = the row changes nothing of the list; `none` = no open PR has that head branch; `the list read fails` = the open-PR list read fails, so no PR is known); `list_read?` = whether the launcher reads the open-PR list (`yes` = it makes the one list call, whether that call answers or fails; `no` = it makes none); `no_arm?` = the derived `NO_ARM` (`empty (armed)` = not set, so the PR arms; `1` = set, so the PR is not armed); `lines?` = every line the launcher prints about the base and the arming, the line of the work branch's open PR included, each whole, in their order, lines joined by ` + ` (`—` = it prints none). Every row dispatches issue #1460. Where the base, the recipe or `--no-arm` already leaves the PR un-armed the list is not read (`list_read?` `no`), and the row's `work_branch_pr` cell plays no part in it.

| description | world | ref | declared | recipe | no_arm_flag | work_branch | work_branch_pr | list_read? | no_arm? | lines? |
|---|---|---|---|---|---|---|---|---|---|---|
| a declared goal base with an ordinary PR ⚖ | homelab-open-prs | — | `goal/12-slug` | fix | — | `fix/issue-4222-fix-round-items` | #4226, as recorded: no label, auto-merge armed | yes | empty (armed) | `→ Base: goal/12-slug (declared on #1460) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` |
| a declared goal base with an un-armed major PR ⚖ | homelab-open-prs | — | `goal/12-slug` | fix | — | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | yes | 1 | `→ Base: goal/12-slug (declared on #1460) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` + `→ --no-arm derived: fix/class6-kubernetes-1-37 is the branch of an UN-ARMED major PR #3056 — a fix round never arms the human-merge lane (homelab#2033)` |
| a declared goal base whose list read fails ⚖ | homelab-open-prs | — | `goal/12-slug` | fix | — | `fix/issue-4222-fix-round-items` | the list read fails | yes | 1 | `→ Base: goal/12-slug (declared on #1460) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` + `→ --no-arm derived: could not read the open PR for fix/issue-4222-fix-round-items (rule #6 — a fix round must not arm what it cannot classify; the coordinator arms a worker PR itself if it should be armed)` |
| a research ride into a declared goal base with an ordinary PR ⚖ | homelab-open-prs | — | `goal/418-answers-match-the-printed-law` | research | — | `fix/issue-4222-fix-round-items` | #4226, as recorded: no label, auto-merge armed | yes | empty (armed) | `→ Base: goal/418-answers-match-the-printed-law (declared on #1460) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` + `→ research recipe into goal/418-answers-match-the-printed-law: auto-merge ARMED — the human read is the goal's assembly (goal→master), not this hop` |
| a research ride into a declared goal base with an un-armed major PR ⚖ | homelab-open-prs | — | `goal/418-answers-match-the-printed-law` | research | — | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | yes | 1 | `→ Base: goal/418-answers-match-the-printed-law (declared on #1460) — forking from it, PR opens against it, auto-merge ARMED (protected integration branch)` + `→ research recipe into goal/418-answers-match-the-printed-law: auto-merge ARMED — the human read is the goal's assembly (goal→master), not this hop` + `→ --no-arm derived: fix/class6-kubernetes-1-37 is the branch of an UN-ARMED major PR #3056 — a fix round never arms the human-merge lane (homelab#2033)` |
| a research ride into master with an un-armed major PR ⚖ | homelab-open-prs | — | — | research | — | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | no | 1 | `→ --no-arm derived from research recipe into master (human-gated PR — the weave, FU-105)` |
| a declared base that is not protected, with an un-armed major PR ⚖ | homelab-open-prs | — | `feature-x` | fix | — | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | no | 1 | `→ Base: feature-x (declared on #1460) — forking from it, PR opens against it, auto-merge NOT armed (base is not a protected goal/** or master branch)` |
| a passed ref over a declared goal base, with an un-armed major PR ⚖ | homelab-open-prs | `feature-y` | `goal/12-slug` | fix | — | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | no | 1 | `→ Base: goal/12-slug declared on #1460 but --ref feature-y was passed — the explicit flag wins` + `→ --no-arm derived: --ref feature-y is not a protected goal/** or master branch` |
| no-arm on a declared goal base, with an un-armed major PR ⚖ | homelab-open-prs | — | `goal/12-slug` | fix | passed | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | no | 1 | `→ Base: goal/12-slug (declared on #1460) — forking from it, PR opens against it, auto-merge NOT armed (--no-arm was passed)` |
| nothing declared, with an un-armed major PR | homelab-open-prs | — | — | fix | — | `fix/class6-kubernetes-1-37` | #3056 with its labels replaced by the one label `major`; not armed (`auto_merge` `null`) | yes | 1 | `→ --no-arm derived: fix/class6-kubernetes-1-37 is the branch of an UN-ARMED major PR #3056 — a fix round never arms the human-merge lane (homelab#2033)` |
| nothing declared, no open PR on the work branch | homelab-open-prs | — | — | fix | — | `fix/no-such-branch` | none | yes | empty (armed) | — |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PREFLIGHT-ARM.md"

</details>

### LAUNCH-PREFLIGHT-DUPLICATE

One ride per (issue, round): the pod name is the idempotency key
([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)), and before it the launcher reads the repo's
open PRs (`GET /repos/<owner>/<repo>/pulls?state=open&per_page=100`, every page). An issue's open PRs are the open PRs that strongly link it ("Duplicates and the cap" says when a PR does). An issue with none continues, and the pre-flight prints no line. An issue with two or more open PRs refuses (exit 3) with the line `PREFLIGHT REFUSED: issue #<n> has multiple open PRs — resolve duplicates before dispatching (FU-042).` An issue with one open PR refuses a fresh ride — a dispatch without `--work-branch` — (exit 3) with the line `PREFLIGHT REFUSED: issue #<n> already has open PR #<pr> (<owner>/<repo>, branch <head>) — resume it with --work-branch <head>, don't fork it (FU-042).` A `--work-branch` that is that PR's head branch continues and prints the one resume line `→ pre-flight: resuming open PR #<pr> on its branch <head> (fix round)`; a `--work-branch` that is not that PR's head branch refuses (exit 3) with the line `PREFLIGHT REFUSED: --work-branch <b> does not match open PR #<pr>'s branch <head> — a resume must land on the PR's own branch (FU-042).` An unreadable PR
list — the read of a page fails, or its answer is not a list — defers (exit 0) with the line `→ dispatch deferred — open-PR list unreadable (<the call that failed>), cannot run the duplicate-PR guard (FU-042) — the next pass retries`. A namespace whose live agent pods number the limit or more refuses (exit 3,
`REPLAY:fu042-wip-cap`, :1725) with the line `PREFLIGHT REFUSED: <k> agent pod(s) Running in ns <ns> ≥ WIP limit <limit> (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).`, where `<k>` is the number of live agent pods, `<ns>` the namespace and `<limit>` the limit; with fewer the launch goes on, and the cap prints no line. The limit is the value of `AGENT_WIP_LIMIT` when that is a whole number of 1 or more, written with the digits `0` to `9` only; a variable that is not set, is empty, or holds anything else gives the limit 1. The live agent pods are counted in the answer of one pod read, `kubectl -n <ns> get pods -l app=agent-session,project=<ns> -o json` — the pods of the repo's namespace that carry the two labels every ride's pod carries ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)); the namespace carries the repo's name, so `project=<ns>` is that requirement's `project=<repo>`: `<k>` is the number of items of the answer's `items` list that are live. An unreadable pod list — the read fails, or its answer is not a JSON object with an `items` list — defers (exit 0) with the line `→ dispatch deferred — agent-pod list unreadable (<the read>), cannot run the WIP cap (FU-042) — the next pass retries`, where `<the read>` is that command, whole. An agent pod is live — it holds a slot — unless one of these three holds: its phase is `Succeeded` or `Failed`; its container named `agent` has terminated; or its phase is `Pending`, its `PodScheduled` condition is `False` with the reason `Unschedulable`, and it was created 30 seconds ago or longer ("Which pods hold a slot"). Live is here the cap's own word, not the [live holder](glossary.md#live-holder) of the pod create: a `Running` pod whose `agent` container has terminated is a live holder and holds no slot. A pod that already exists for the (task, round) refuses (:3016), and a
create that loses a race refuses atomically (:3049) — an unreadable race probe keeps the context
bundle rather than deleting what a live pod may have mounted.

⚖ **The open PRs are one REST list.** The launcher reads `GET …/pulls?state=open`, which answers every open PR whole, with its `body` and its `head.ref`. It does not ask `gh pr list`: that is a GraphQL read, and it answers only the fields it is asked for.

⚖ **A keyword links wherever it stands.** The link is read from the body's text alone. A `Fixes #N` inside a code span, inside a quotation, or in a sentence that says the link is withheld, still links. A PR whose body is `null` links nothing.

⚖ **The deferral line names the call.** Its `<the call that failed>` is the REST call of the page that could not be read, as `GET /repos/<owner>/<repo>/pulls?state=open&per_page=100` (`&page=<k>` for a later page).

⚖ **A pod holds a slot until its agent is done or it can never run.** A `Pending` pod holds one: a pod boots in `Pending` for longer than one dispatch pass, and a cap that counts `Running` pods only lets a second ride start beside a booting one. A pod whose phase is `Unknown`, and one that reports no phase, hold one too: neither is known to have ended. A pod whose `agent` container has terminated holds none, though its phase is still `Running`: the agent has exited. A `Pending` pod that is `Unschedulable` stops holding its slot once it is 30 seconds old: it will never run, and the 30 seconds keep a pod that is unschedulable for a moment right after its create from being discounted. Not taken: counting `Running` pods only, and counting every pod whose phase is not `Succeeded` or `Failed`.

⚖ **The cap's line keeps the old launcher's wording.** It says `Running`, though `<k>` counts every live pod, a `Pending` one too. Not taken: a new wording that says `live` — the line's meaning is unchanged.

⚖ **An unreadable pod list defers.** The launcher does not launch without the cap: a pod list it cannot read may hold a live ride, and the next pass reads it again. Not taken: the old launcher's answer, which counts an unreadable list as no pod and goes on; and a refusal (exit 3), which says the cluster is full when nothing is known of it.

⚖ **The pod read carries no field selector.** It asks for every agent pod of the namespace, in any phase. Not taken: `--field-selector=status.phase!=Succeeded,status.phase!=Failed` — which pods hold a slot is said once, in "Which pods hold a slot", and a selector would leave a pod that reports no phase to the API server's reading of the selector.

⚖ **A limit that cannot be read is 1.** With `AGENT_WIP_LIMIT` not set the limit is 1: one ride in a repo's namespace, unless the dispatcher raises it. An empty value, a value that is not a whole number, and `0` are read as not set. Not taken: no cap when the variable is not set; a refusal on a value that cannot be read, where one mistyped variable stops every dispatch of the repo; and `0` taken as written, a limit no count is below.

**World:** `homelab-open-prs` — the open-PR list of `teststuffstash/homelab`, recorded into the island ([worlds/README.md](worlds/README.md#github-worlds-recorded-into-the-island)); a row's `open_prs` cell says which one recorded body it replaces, if any, or that the list read fails. `launcher-vars` for the WIP cap, where a row's `world` cell names it — the `running` cell is the row's whole condition — for "Which pods hold a slot", where the one pod a row states is the row's whole condition, and for "The pod list and the limit", where the value of `AGENT_WIP_LIMIT` and the answer of the pod read, both stated by the row, are its whole condition: no row reads a cluster.

#### Duplicates and the cap

A PR **strongly links** issue `N` when its body carries a closing keyword, in any letter case — `implements`, `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`, `resolve`, `resolves` or `resolved` — as a whole word (no letter, digit or `_` right before it), then an optional colon, one space and `#N`, with no letter, digit or `_` right after `N`. A bare mention, a keyword that is the tail of a longer word (`unresolved #1988`), or a `#N` that is the head of a longer number, does not.

Legend: `issue` = the dispatched issue; `open_prs` = what the world's open PRs say about it, and the one recorded body the row replaces, if any (`the read fails` = the open-PR list read fails; `none` = the row reads no open-PR list, so the duplicate-PR guard neither refuses nor defers);
`work_branch` = `--work-branch` (`—` = none); `running` = the namespace's live agent pods / the limit, `AGENT_WIP_LIMIT` (`—` = the row itself states, whatever its world holds, that the pod list, where the pre-flight reads it, is readable and the live agent pods are fewer than the limit, so the cap neither refuses nor defers); `rc?` = the pre-flight's exit code (`continues` = it refuses nothing and the launch goes on; `0 (deferred)` = exit 0 with the deferral line); `line?` = the one line the pre-flight prints, whole (`—` = it prints none).
No row has a pod of its (task, round), and no row's pod create loses a race.
In the two `launcher-vars` rows the `issue` cell names the project namespace the cap counts in (`test-project`), not an issue number. Their `running` cell is the row's own condition: the count of live agent pods and the limit are the row's inputs, and the row reads no pod list and no open-PR list.

| description | world | issue | open_prs | work_branch | running | rc? | line? |
|---|---|---|---|---|---|---|---|
| MENTION_ONLY | homelab-open-prs | #1988 | #3056 mentions it in prose (`Refs FU-319, FU-258, #1988.`); no PR strongly links it | — | — | continues | — |
| STRONG_LINK ⚖ | homelab-open-prs | #4222 | #4226 says `Fixes #4222`; no other PR strongly links it | — | — | 3 | `PREFLIGHT REFUSED: issue #4222 already has open PR #4226 (teststuffstash/homelab, branch fix/issue-4222-fix-round-items) — resume it with --work-branch fix/issue-4222-fix-round-items, don't fork it (FU-042).` |
| RESUME_MATCH ⚖ | homelab-open-prs | #4222 | #4226 says `Fixes #4222`; no other PR strongly links it | `fix/issue-4222-fix-round-items`, #4226's head branch | — | continues | `→ pre-flight: resuming open PR #4226 on its branch fix/issue-4222-fix-round-items (fix round)` |
| RESUME_MISMATCH ⚖ | homelab-open-prs | #4222 | #4226 says `Fixes #4222`; no other PR strongly links it | `fix/another-branch`, not #4226's head branch | — | 3 | `PREFLIGHT REFUSED: --work-branch fix/another-branch does not match open PR #4226's branch fix/issue-4222-fix-round-items — a resume must land on the PR's own branch (FU-042).` |
| MIDWORD_MENTION ⚖ | homelab-open-prs | #1988 | #3056's body is replaced by `unresolved #1988`; no PR strongly links it | — | — | continues | — |
| DUPLICATE_PRS ⚖ | homelab-open-prs | #4222 | #4226 says `Fixes #4222`, and #3056's body is replaced by `Fixes #4222` | — | — | 3 | `PREFLIGHT REFUSED: issue #4222 has multiple open PRs — resolve duplicates before dispatching (FU-042).` |
| the list read fails ⚖ | homelab-open-prs | #4222 | the read fails | — | — | 0 (deferred) | `→ dispatch deferred — open-PR list unreadable (GET /repos/teststuffstash/homelab/pulls?state=open&per_page=100), cannot run the duplicate-PR guard (FU-042) — the next pass retries` |
| fu042-wip-cap ⚖ | launcher-vars | test-project | none | — | 3 / 3 | 3 | `PREFLIGHT REFUSED: 3 agent pod(s) Running in ns test-project ≥ WIP limit 3 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` |
| below the cap | launcher-vars | test-project | none | — | 2 / 3 | continues | — |

#### Which pods hold a slot

Legend: each row states one agent pod. `phase` = the pod's `status.phase` (`(none)` = the pod reports no phase); `scheduled` = its `PodScheduled` condition (`True` = its status is `True`; `Unschedulable` = its status is `False` and its reason is `Unschedulable`; `—` = the pod reports no such condition); `age` = how long ago the pod was created (its `metadata.creationTimestamp`) when the cap counts; `agent_container` = the state of its container named `agent` (`running`, `waiting` or `terminated`; `—` = the pod reports no status for that container); `holds_slot?` = whether the cap counts the pod as live (`yes` / `no`).

| description | world | phase | scheduled | age | agent_container | holds_slot? |
|---|---|---|---|---|---|---|
| a running pod | launcher-vars | Running | True | 10 min | running | yes |
| a booting pod ⚖ | launcher-vars | Pending | True | 10 min | waiting | yes |
| a pod no scheduler has looked at ⚖ | launcher-vars | Pending | — | 5 s | — | yes |
| a wedged pod ⚖ | launcher-vars | Pending | Unschedulable | 20 min | — | no |
| unschedulable for a moment ⚖ | launcher-vars | Pending | Unschedulable | 29 s | — | yes |
| unschedulable for 30 seconds ⚖ | launcher-vars | Pending | Unschedulable | 30 s | — | no |
| a pod on a lost node ⚖ | launcher-vars | Unknown | True | 10 min | running | yes |
| a pod with no phase ⚖ | launcher-vars | (none) | True | 5 min | — | yes |
| a succeeded pod | launcher-vars | Succeeded | True | 1 h | terminated | no |
| a failed pod | launcher-vars | Failed | True | 1 h | terminated | no |
| the agent has exited ⚖ | launcher-vars | Running | True | 1 h | terminated | no |

#### The pod list and the limit

Legend: every row counts in the namespace `test-project`. `agent_wip_limit` = the value of `AGENT_WIP_LIMIT` (`(not set)` = the variable is not set; `(empty)` = it is set to the empty text); `pod_read` = the answer of the pod read, which the row states (`the read fails` = the read fails; `no items list` = the answer is the JSON object `{}`; `no pod` = an answer whose `items` list is empty; otherwise the pods of the answer's `items` list, in its order, each named by its letter). The four pods a row can state: `R` = phase `Running`, `PodScheduled` `True`, created 10 minutes before the cap counts, its `agent` container running; `P` = phase `Pending`, `PodScheduled` `True`, created 10 minutes before, its `agent` container waiting; `S` = phase `Succeeded`, `PodScheduled` `True`, created 1 hour before, its `agent` container terminated; `W` = phase `Pending`, `PodScheduled` `False` with the reason `Unschedulable`, created 20 minutes before, no status for its `agent` container. `rc?` = the cap's exit code (`continues` = it refuses nothing and the launch goes on; `0 (deferred)` = exit 0 with the deferral line); `line?` = the one line the cap prints, whole (`—` = it prints none).

| description | world | agent_wip_limit | pod_read | rc? | line? |
|---|---|---|---|---|---|
| one live pod and no limit set ⚖ | launcher-vars | (not set) | R | 3 | `PREFLIGHT REFUSED: 1 agent pod(s) Running in ns test-project ≥ WIP limit 1 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` |
| no pod and no limit set | launcher-vars | (not set) | no pod | continues | — |
| only the live pods are counted | launcher-vars | `3` | R, P, S, W | continues | — |
| as many live pods as the limit | launcher-vars | `3` | R, P, R, S | 3 | `PREFLIGHT REFUSED: 3 agent pod(s) Running in ns test-project ≥ WIP limit 3 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` |
| more live pods than the limit | launcher-vars | `2` | R, P, R | 3 | `PREFLIGHT REFUSED: 3 agent pod(s) Running in ns test-project ≥ WIP limit 2 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` |
| an empty limit ⚖ | launcher-vars | (empty) | R | 3 | `PREFLIGHT REFUSED: 1 agent pod(s) Running in ns test-project ≥ WIP limit 1 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` |
| a limit that is not a number ⚖ | launcher-vars | `many` | R | 3 | `PREFLIGHT REFUSED: 1 agent pod(s) Running in ns test-project ≥ WIP limit 1 (FU-042; AGENT_WIP_LIMIT raises it for multi-track dispatch).` |
| a limit of 0 ⚖ | launcher-vars | `0` | no pod | continues | — |
| the pod read fails ⚖ | launcher-vars | `3` | the read fails | 0 (deferred) | `→ dispatch deferred — agent-pod list unreadable (kubectl -n test-project get pods -l app=agent-session,project=test-project -o json), cannot run the WIP cap (FU-042) — the next pass retries` |
| an answer with no items list ⚖ | launcher-vars | `3` | no items list | 0 (deferred) | `→ dispatch deferred — agent-pod list unreadable (kubectl -n test-project get pods -l app=agent-session,project=test-project -o json), cannot run the WIP cap (FU-042) — the next pass retries` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PREFLIGHT-DUPLICATE.md"

</details>

### LAUNCH-PREFLIGHT-GOAL-BUDGET

A child of a funded Goal may not ride past the Goal's `Budget:`. The launcher walks the issue's
native parent chain up to the nearest `task/goal` or `Budget:` ancestor (`REPLAY:goal-ancestor`,
:1300; ADR-102's post-launch lane puts a bucket between child and goal); without one, the direct
parent is used for the card only — no funded goal, nothing to gate. The walk starts at the issue's parent, and `hops?` counts the ancestors it climbs past before it stops. A `task/goal` label stops it wherever it is found. A `Budget:` line stops it only on an ancestor that has no parent: an ancestor with its own `Budget:` line and a parent is a work item, and the walk climbs past it. The walk reads one parent at a time, `GET /repos/<owner>/<repo>/issues/<k>/parent` — first with the dispatched issue as `<k>`, then with each ancestor that carries no `task/goal` label and whose machine block is not malformed; a `task/goal` ancestor ends the reads, and so does an ancestor without that label whose machine block is malformed — the walk refuses there with exit 1 ([LAUNCH-PREFLIGHT-BODY](#launch-preflight-body)) and reads no parent of it. A dispatched issue with no parent has no goal and no direct parent: nothing is gated, and the card gets no goal lines. A walk whose every read answers, and that meets no malformed machine block, prints no line and refuses nothing. A parent read that fails — it gives neither a parent nor the answer that the issue has none — defers (exit 0) with the line `→ dispatch deferred — parent issue unreadable (<the call that failed>), cannot walk to the goal — the next pass retries`, where `<the call that failed>` is that read, whole. A parent read gives a parent when its answer has the HTTP status 200 and a body that is a JSON object with a whole number as its `number` and a list as its `labels`: that object is the parent, and it carries a label when its `labels` list holds an object whose `name` is that label. It gives the answer that the issue has none when its answer has the status 404 and a body that is a JSON object whose `message` is `No parent issue found`. Every other answer is a parent read that fails — an answer with another status, a 404 with any other body, a 200 with any other body — and so is a call that gets no HTTP answer. With a goal, `goal-budget.sh`
sums actual spend for settled children, cap reservations for live keys and this dispatch, and
compares against `Budget:` (`REPLAY:goal-budget-gate`, :1358). **exhausted** refuses with exit 1
and keeps ONE refusal comment on the goal, created once and re-stated in place when the numbers
move (`REPLAY:goal-budget-refusal`, :1362; an unreadable comment list posts nothing and the refusal
still stands). A comment that starts with the legacy `AGENT_BUDGET_REFUSED:` prefix and lacks the marker is that same comment: it is patched in place. ⚖ The refusal comment is the first comment on the goal, oldest first, whose body starts with the marker `<!-- agent-budget-refusal -->` (the schema's `goal_refusal_comment`) or with the legacy `AGENT_BUDGET_REFUSED:`; a later one is left as it is. It is re-stated only when its body differs from the refusal the gate states now. The gate reads the goal's labels first: **terminal** (`goal/validated|reverted|abandoned`) passes through, whatever the goal's `Budget:` line and its sum are. A goal in `goal/post-launch` is not terminal: it is gated against the same `Budget:` line. A settled ride on a subscription rail charges $0 (its tokens are recorded; it has no cost). The gate is **exhausted** when the sum is more than `Budget:`. ⚖ A goal that is not terminal, has a `Budget:` line and whose sum is not more than it — below it or equal to it — is **within**: the dispatch continues. Not taken: exhausted at a sum equal to `Budget:` — the old `goal-budget.sh` compares with `>`, so a sum equal to the budget has always continued. ⚖ A goal with no machine-readable `Budget:` line — a `task/goal` ancestor whose body declares none — is not funded: the gate's verdict is **no-budget**, exit 0; the dispatch continues and nothing is gated. Not taken: refusing the dispatch, which would stop every child of a goal that declares no budget — the old `goal-budget.sh` treats an unparseable `Budget:` as gate off. ⚖ This dispatch is reserved its cap only when the dispatched issue is itself one of the children the gate counts — the goal's descendants that "Which descendants the gate counts" names; otherwise its reservation is $0 — whatever rail it rides (`goal-budget.sh` charges the dispatch by identity, not by rail). ⚖ A dispatched issue that is a counted child is charged its cap once, and which term of the sum holds that cap follows what the gate knows of the child. While the child has no settled spend, its cap is one of the `live caps`, as any live child's is, and `this dispatch` is $0. Once it has settled spend — an earlier round's — and is not riding, that spend is in `settled` ($0 for a subscription ride) and its cap is `this dispatch`. On a degraded path every counted child is charged its cap, the dispatched one among them, whatever its spend; no spend is counted as `settled`, and `this dispatch` is $0. Not taken: the cap in `live caps` and again in `this dispatch`, one cap too many — the old `goal-budget.sh` charges a live or a dispatched child one `spent + cap`; and the cap under `this dispatch` in every case, taken out of `live caps` — the sum is the same, and a live child's cap would then sit in one term or the other depending on which child is dispatched. ⚖ A counted child is riding when it carries the label `agent/in-progress`: a ride of it is in flight, and its key can still spend up to its cap. Off a degraded path, a riding child's cap is one of the `live caps`, whatever the ledger holds for it, and its recorded spend — an earlier round's, $0 for a subscription ride — is in `settled` beside it: such a child is charged its spend and one cap. A riding child that is the dispatched issue is charged that one cap and no second one: its cap stays among the `live caps`, and `this dispatch` is $0. On a degraded path a riding child is charged its cap and nothing more, as every counted child is: none of its spend is in `settled`. Not taken: the recorded spend alone, as for a settled child — the ride in flight can still spend a cap the sum would not hold; the cap alone off a degraded path, which drops money the ledger records as spent; for a riding dispatched child, a second cap under `this dispatch` — the old `goal-budget.sh` charges a live child, dispatched or not, one `spent + cap`; and, on a degraded path, the recorded spend beside the cap — the fallback counts no child's spend as `settled`, and a riding child is charged there as every other child is. ⚖ A child the gate is given twice — two entries with one `<owner>/<repo>#<number>` — is counted once, as its first entry states it; a later entry of that child is left out, on a degraded path too. Not taken: both entries, which charges one child twice; and the last entry in place of the first — the entries of one child say the same wherever one ledger is read, so the choice shows only in a state no read gives, and the first is the one a reader of the list meets. The old `goal-budget.sh` keeps one entry for each `<owner>/<repo>#<number>`, so it never charges a child twice either. ⚖ Which descendants the gate counts follows what is known of each. A descendant has ridden when it is closed, or carries one of the labels `agent/in-progress`, `agent/review`, `agent/done`, `agent/error` and `agent/blocked`. Off a degraded path the gate counts three kinds of descendant. One the ledger holds an entry for is counted as that entry states it — its recorded spend, $0 for a subscription ride — whether or not it has ridden by that test. One that has ridden and has no ledger entry is counted as a live child and charged its cap: a paid ride whose cost never reached the ledger must not count as $0. The dispatched issue, when it is one of the descendants the gate is given, is counted whatever its state: as its ledger entry states it when the ledger holds one, and as a live child when it holds none. A descendant that has never ridden, has no ledger entry and is not the dispatched issue is not counted: it is gated at its own dispatch. A counted descendant is riding when it carries `agent/in-progress`. ⚖ A descendant the gate is given twice — two descendants with one `<owner>/<repo>#<number>` — gives two entries, each as its descendant states it, in their order; the gate then counts that child once, as its first entry states it. The walk of the goal's descendants gives each descendant once; the gate's first-entry rule decides a list it is given with a child twice, which the walk does not give, and the rows of "A riding child and a child named twice" and "Which descendants the gate counts" that name a child twice state such a list. On a degraded path every descendant the gate is given is counted, one that has never ridden too. When the ledger read fails, no entry states a spend: every descendant's entry is a live child's, whatever the ledger would hold for it. When a descendant fetch fails, the ledger was read: a descendant's entry states what the ledger holds for it, as off a degraded path, and one with no ledger entry is a live child. The entries keep the descendants' order. Not taken: every descendant counted off a degraded path, which charges a cap to work nobody started and refuses a Goal whose children were only filed; a ridden descendant with no ledger entry left out, which counts a lost cost record as $0; a descendant with a ledger entry and none of the labels left out, which drops money the ledger records as spent; and, on a degraded path, only the descendants that have ridden — the fallback is the conservative one, and the old `goal-budget.sh` charges every descendant its cap there; and, when the ledger read fails, an entry that states a spend the gate never read — the sum is the same, since a degraded path charges a cap for every entry, and the entry would state what no read gave. ⚖ A goal's descendants are identified by `<owner>/<repo>#<number>`, never by number alone: a cross-repo child whose number equals a same-repo issue's resolves to the issue in its own repo, finds its own project's spend, and is counted once; the same-repo issue of that number is not that child and is not charged for it. An unreachable ledger, or a degraded descendant walk — a descendant fetch below the goal that fails — charges every child the gate counts its full cap (the conservative fallback).
The goal's Goal + Acceptance sections reach the worker through the card
([LAUNCH-CARD-FACTS](context.md#launch-card-facts)).

⚖ **A failed parent read defers.** The launcher does not ride past a goal it could not look for: the chain above the read that failed may hold a funded goal, and the next pass reads it again. Not taken: the old launcher's answer, which takes a parent read that fails as no parent — the ride then goes on with no gate, and with no goal lines on its card; and a refusal (exit 1), which says the work is wrong when only a read failed.

⚖ **Only GitHub's own answer for an issue with no parent is taken as no parent.** GitHub answers 404 both for an issue that has no parent and for an issue or a repo that does not exist; the two differ in the body's `message`, `No parent issue found` and `Not Found`. Only the first says that the issue has no parent. The second says nothing about a parent — the launcher could not look for the goal — so it is a parent read that fails, and the dispatch defers. A 200 whose body is not an issue, and a 404 or a 200 whose body is not JSON, are parent reads that fail for the same reason. Not taken: every 404 as no parent, where a dispatch that names a repo wrongly rides on with no gate; and the old launcher's answer, which takes every answer that is not a parent as no parent.

⚖ **The walk of the goal's descendants.** The gate is given the descendants that a walk of the goal's sub-issues gives. The walk reads the sub-issues of one issue at a time, `GET /repos/<owner>/<repo>/issues/<k>/sub_issues?per_page=100`, where `<owner>/<repo>#<k>` is that issue's own key — first with the goal as `<k>`, then with each descendant it gives, the nearer levels first — and reads the sub-issues of the goal and of its descendants down to six levels below the goal: a descendant seven levels below the goal is given, and its sub-issues are not read. A read answers when its answer is a JSON list each of whose items is an object with a whole number as its `number`, a `repository_url` that ends `/repos/<o>/<r>` for some owner `<o>` and repo `<r>` — the item's own repo, which need not be the read's —, a `state` that is `open` or `closed`, and a list as its `labels`, and when the answer's `Link` header names no `rel="next"` page. Each item is a sub-issue of `<k>`, keyed `<o>/<r>#<number>` by the repo its own `repository_url` names, and its own sub-issues are read in that repo; it is closed when its `state` is `closed`, and it carries a label when its `labels` list holds an object whose `name` is that label. Every other answer — one with an item whose `labels` is not a list among them — and a call that gets no answer is a descendant fetch that fails: the walk gives no item of that answer and reads nothing below it, makes its other reads, and the gate is on its degraded path — unless it is the read of the goal's own sub-issues, which defers the dispatch (the next paragraph). A sub-issue whose key the walk has already given, and the goal itself, is not given again, and its sub-issues are read once. The walk gives its descendants ordered by `<o>/<r>`, then by number as a whole number (`homelab#95` before `homelab#612`). Not taken: an item keyed by the repo of the read that answered it — a child in another repo would fail the read or take the key of a same-numbered issue of the read's repo, and drop out of the sum; the walk stopped at the first read that fails — the descendants the other reads give would drop out of the degraded path's sum, where every descendant given is counted; an item whose `labels` is not a list given as carrying no label — a ridden descendant would then count as one that never rode, and its cap would drop out of the sum; no bound on the depth — the old `goal-budget.sh` bounds its walk at six levels, the bound of the ancestor walk; and the descendants in the order the reads answer them, which changes when GitHub's order does — the old `goal-budget.sh` sorts them by repo, then number.

⚖ **A failed read of the goal's own sub-issues defers.** When the read of the goal's own sub-issues fails, the walk gives no descendant, and the degraded path, which charges a cap to each descendant the gate is given, would charge none: the sum would be $0, and every dispatch under the goal would ride as within, whatever the goal has spent. So the dispatch defers (exit 0) with the line `→ dispatch deferred — goal sub-issues unreadable (<the call that failed>), cannot sum the goal's spend — the next pass retries`, where `<the call that failed>` is that read, whole, and the gate is not called, whatever the ledger answers. A sub-issue read below the goal that fails defers nothing: the walk gives what its other reads give, and the gate is on its degraded path. Not taken: the degraded path over no descendant — the old `goal-budget.sh`'s answer, a sum of $0 when the one read that names every child fails; the dispatched issue's own cap alone, which still drops every other child's spend; a refusal (exit 1), which says the work is wrong when only a read failed; and a deferral on every sub-issue read that fails — a read below the goal leaves the descendants above it, and the degraded path charges each of them its cap.

⚖ **One page holds every sub-issue.** GitHub answers a sub-issue read 30 items to a page unless the call asks for more, and at most 100 to a page; a parent holds at most 100 sub-issues. So each sub-issue read asks for a page of 100, which holds every sub-issue its parent can have, and an answer whose `Link` header names a `rel="next"` page is a read that fails — the goal's own read defers the dispatch, and a read below the goal puts the gate on its degraded path — never a list the walk takes as whole. Not taken: the default page of 30, the old `goal-budget.sh`'s read, which gives a goal with more than 30 children only its first 30 and drops the others' spend from the sum; following each `rel="next"` page, which makes a call per page for a parent that cannot hold a 101st sub-issue, and leaves a partial list when a later page fails; and the items of an answer that names a next page taken as the whole list, which drops the children past the first page without a word.

⚖ **A recorded sub-issue answer names no next page, and a read a world does not record fails.** The recorder keeps an answer's JSON and not its headers, and it refuses a list answer that fills its `per_page`. So a recorded answer of `?per_page=100` holds fewer than 100 items, and GitHub sends no `rel="next"` page for it: the walk is given each recorded answer with no `Link` header. A call the world records no answer for is a read that fails, never an empty list. Not taken: an unrecorded call read as an issue with no sub-issue, which would let a goal the world does not hold pass the gate with no descendant summed; and recording each answer's headers too, which the recorder does not do and which a page that fits in one answer does not need.

> **External:** `GET /repos/<owner>/<repo>/issues/<n>/parent` answers the parent issue whole, with its labels and its body (the recorded world `homelab-278-parents`, 2026-12-06). For an issue with no parent it answers 404 with the body `{"message":"No parent issue found","documentation_url":"https://docs.github.com/rest/issues/sub-issues#get-parent-issue","status":"404"}` (read on homelab#278, 2026-12-06, 2026-12-07 and 2026-12-15; not recorded), and it answers the same for the number of a pull request (read on homelab#4520, 2026-12-15; not recorded). For an issue number or a repo that does not exist it answers 404 with the body `{"message":"Not Found","documentation_url":"https://docs.github.com/rest/issues/sub-issues#get-parent-issue","status":"404"}` (read on homelab#99999999 and on issue 1 of `teststuffstash/no-such-repo-xyz`, 2026-12-15; not recorded). `GET /repos/<owner>/<repo>/issues/<n>/sub_issues` answers 30 items to a page unless `per_page` asks for more, and at most 100 (GitHub REST reference, "List sub-issues", read 2026-12-22); a parent holds at most 100 sub-issues ("You can add up to 100 sub-issues per parent issue", GitHub Docs, "Adding sub-issues", read 2026-12-22). An answer with a later page carries a `Link` header that names it `rel="next"` (read on homelab#3861 with `per_page=2`, 2026-12-22: 24 sub-issues, a `rel="next"` and a `rel="last"` page; not recorded).

**World:** for "The walk", `homelab-278-parents` — the parent reads of the goal #278 tree, recorded into the island ([worlds/README.md](worlds/README.md#github-worlds-recorded-into-the-island)); for "A chain the row states", `launcher-vars` — the answers of the parent reads, which the row states, are its whole condition, and no row reads GitHub; for "What a parent read answers", `launcher-vars` — the HTTP answer of the one parent read, which the row states, is its whole condition, and no row reads GitHub; for "The gate", `launcher-vars` — the goal state the row's `goal_state` cell states, with the cap and the dispatched issue its legend gives, is its whole condition, and no row reads GitHub or the ledger; for "The dispatch's own reservation", `launcher-vars` — the row's input cells, with the cap and the dispatched issue its legend gives, are its whole condition, and no row reads GitHub or the ledger; for "A riding child and a child named twice", `launcher-vars` — the row's input cells, with the cap and the dispatched issue its legend gives, are its whole condition, and no row reads GitHub, the ledger or a label; for "Which descendants the gate counts", `launcher-vars` — the row's input cells, with the cap and the dispatched issue its legend gives, are its whole condition, and no row reads GitHub or the ledger; for "The descendants the walk gives", `launcher-vars` — the answers of the sub-issue reads, which the row states, are its whole condition, and no row reads GitHub or the ledger; for "The goal's own sub-issue read", `launcher-vars` — the answers of the sub-issue reads, which the row states, are its whole condition, and no row reads GitHub or the ledger; for "A sub-issue answer's pages", `launcher-vars` — the answers of the sub-issue reads, which the row states, are its whole condition, and no row reads GitHub or the ledger; for "The descendants of a recorded goal tree", `homelab-3480-sub-issues` — the sub-issue reads of the goal #3480 tree, recorded into the island ([worlds/README.md](worlds/README.md#github-worlds-recorded-into-the-island)); a read the world records no answer for fails, and no row reads the ledger; `launcher-vars` for the refusal comment (the goal's comment list is the row's input).

#### The walk

Legend: `issue` = the dispatched child; `ancestors` = the parent chain the row's world records above it, nearest first, with what each carries; `gate_subject?` = the issue the budget gate reads; `hops?` = the ancestors climbed past.

| description | world | issue | ancestors | gate_subject? | hops? |
|---|---|---|---|---|---|
| bucket-child | homelab-278-parents | homelab#367 | #295 (no `task/goal`, no `Budget:`) → #278 (`task/goal`, `Budget:`) | #278 | 1 |
| direct-child | homelab-278-parents | homelab#291 | #278 (`task/goal`, `Budget:`) | #278 | 0 |

#### A chain the row states

Legend: `issue` = the dispatched child, as `<repo>#<n>`: issue `<n>` of `teststuffstash/<repo>`; `parent_reads` = the answers of the parent reads, which the row states, in the order the walk makes them, joined by ` → ` — the first is the answer of the parent read of the dispatched issue, and each later one is the answer of the parent read of the ancestor before it (`#<k> (<what it carries>)` = the read answers the issue `#<k>` of the same repo, where `task/goal` = it carries that label, `Budget:` = its body's machine block is well-formed and declares `Budget: 8`, and it carries no `task/goal` label, and `nothing` = it carries neither, and its body holds no machine block; `no parent` = the read answers that the issue has no parent; `the read fails` = the read fails). The row states every read the walk makes and no other. `gate_subject?` = the issue the budget gate reads (`#N (card only, no gate)` = the walk found no goal: #N is the direct parent, used for the card only, and the gate reads nothing; `none (no card, no gate)` = the dispatched issue has no parent: no issue is used for the card, and the gate reads nothing; `—` = the walk did not end: the dispatch deferred); `hops?` = the ancestors climbed past (`—` = no gate, so none counted, or the walk did not end: the dispatch deferred); `rc?` = the walk's exit code (`continues` = it refuses nothing and the launch goes on; `0 (deferred)` = exit 0 with the deferral line); `line?` = the one line the walk prints, whole (`—` = it prints none).

| description | world | issue | parent_reads | gate_subject? | hops? | rc? | line? |
|---|---|---|---|---|---|---|---|
| none-fallback | launcher-vars | circles#88 | `#61 (nothing)` → `no parent` | #61 (card only, no gate) | — | continues | — |
| unlabelled-budget | launcher-vars | circles#90 | `#62 (Budget:)` → `no parent` | #62 | 0 | continues | — |
| child-with-budget-and-parent ⚖ | launcher-vars | circles#92 | `#91 (Budget:)` → `#62 (task/goal)` | #62 | 1 | continues | — |
| an issue with no parent | launcher-vars | circles#61 | `no parent` | none (no card, no gate) | — | continues | — |
| the first parent read fails ⚖ | launcher-vars | circles#88 | `the read fails` | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/88/parent), cannot walk to the goal — the next pass retries` |
| a later parent read fails ⚖ | launcher-vars | circles#88 | `#61 (nothing)` → `the read fails` | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/61/parent), cannot walk to the goal — the next pass retries` |

#### What a parent read answers

Legend: every row dispatches circles#88 — issue 88 of `teststuffstash/circles` — and states the HTTP answer of the parent read of that issue, `GET /repos/teststuffstash/circles/issues/88/parent`, which is the one read the walk makes in the row. `status` = the answer's HTTP status (`(none)` = the call gets no HTTP answer); `body` = the answer's body, whole (`(none)` = the call gets no HTTP answer, so there is no body); `gate_subject?` = the issue the budget gate reads, `#<k>` being the issue `#<k>` of the same repo (`none (no card, no gate)` = the dispatched issue has no parent: no issue is used for the card, and the gate reads nothing; `—` = the walk did not end: the dispatch deferred); `hops?` = the ancestors climbed past (`—` = none counted: there is no gate, or the walk did not end and the dispatch deferred); `rc?` = the walk's exit code (`continues` = it refuses nothing and the launch goes on; `0 (deferred)` = exit 0 with the deferral line); `line?` = the one line the walk prints, whole (`—` = it prints none).

| description | world | status | body | gate_subject? | hops? | rc? | line? |
|---|---|---|---|---|---|---|---|
| a parent | launcher-vars | 200 | `{"number":62,"labels":[{"name":"task/goal"}],"body":"x"}` | #62 | 0 | continues | — |
| GitHub's answer for no parent | launcher-vars | 404 | `{"message":"No parent issue found","documentation_url":"https://docs.github.com/rest/issues/sub-issues#get-parent-issue","status":"404"}` | none (no card, no gate) | — | continues | — |
| an issue or a repo that does not exist ⚖ | launcher-vars | 404 | `{"message":"Not Found","documentation_url":"https://docs.github.com/rest/issues/sub-issues#get-parent-issue","status":"404"}` | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/88/parent), cannot walk to the goal — the next pass retries` |
| a server error | launcher-vars | 500 | `{"message":"Server Error"}` | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/88/parent), cannot walk to the goal — the next pass retries` |
| no HTTP answer | launcher-vars | (none) | (none) | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/88/parent), cannot walk to the goal — the next pass retries` |
| a 200 that is not JSON ⚖ | launcher-vars | 200 | `OK` | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/88/parent), cannot walk to the goal — the next pass retries` |
| a 200 that is not an issue ⚖ | launcher-vars | 200 | `{}` | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/88/parent), cannot walk to the goal — the next pass retries` |
| a 404 that is not JSON ⚖ | launcher-vars | 404 | `Not Found` | — | — | 0 (deferred) | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/circles/issues/88/parent), cannot walk to the goal — the next pass retries` |

#### The gate

Legend: each row's `goal_state` cell is the row's own statement of what the gate reads: the goal's labels, its `Budget:` line, the children it counts with each one's settled spend or cap — or, where the cell names no child, their settled spend as one figure — and a read that fails (the ledger, a descendant fetch). `goal_state` = the goal's labels, its `Budget:` line and Σ — the whole sum the gate compares against it, written as `$a settled + $b live caps + $c this dispatch = Σ` (`settled` = recorded spend of settled children — and of a riding child, from its earlier rounds — $0 for a subscription ride; `live caps` = caps charged to children the gate cannot settle — a riding child among them, whatever its recorded spend — or to every child on a degraded path; `this dispatch` = the dispatch's own reservation: the cap of a dispatched issue that is a counted child with settled spend and is not riding, and $0 otherwise — a live or a riding counted child's cap, and every cap on a degraded path, is among the `live caps`); `<repo>#<n>` = issue `<n>` of `teststuffstash/<repo>`, keyed `teststuffstash/<repo>#<n>`; `no Budget: line` = the goal's body declares no machine-readable `Budget:` line. A cell that names no `goal/*` label = the goal carries none, so it is not terminal; a cell that names only a terminal label does not state the goal's `Budget:` line or Σ — it may have either or none — because a terminal goal passes through whatever they are. Every row itself states, as its own input, that a child's cap is $2 and that the dispatched issue (#509, issue 509 of `teststuffstash/homelab`) is not one of the children the row counts, so `this dispatch` is $0 in every row, and that no child the row counts is riding; `verdict?` = the gate's verdict — `terminal`, `no-budget`, `within` or `exhausted`, as the prose defines each; `rc?` = the gate's exit (0 = the gate refuses nothing and the dispatch goes on; 1 = the gate refuses: exhausted).

| description | world | goal_state | verdict? | rc? |
|---|---|---|---|---|
| terminal-validated | launcher-vars | `goal/validated` | terminal | 0 |
| terminal-reverted | launcher-vars | `goal/reverted` | terminal | 0 |
| terminal-abandoned | launcher-vars | `goal/abandoned` | terminal | 0 |
| open-within | launcher-vars | `Budget: $5`, $3.0 settled + $0 live caps + $0 this dispatch = Σ $3.0 | within | 0 |
| cross-repo-within ⚖ | launcher-vars | `Budget: $5`, $4.5 settled (homelab#1001 $3.0 + homelab#1002 $0 + agent-runtime#81 $1.5 + agent-runtime#85 $0) + $0 live caps + $0 this dispatch = Σ $4.5 | within | 0 |
| open-over-budget | launcher-vars | `Budget: $1`, $3.0 settled + $0 live caps + $0 this dispatch = Σ $3.0 | exhausted | 1 |
| post-launch-open | launcher-vars | `goal/post-launch`, `Budget: $1`, $3.0 settled + $0 live caps + $0 this dispatch = Σ $3.0 | exhausted | 1 |
| open-over-budget-degraded ⚖ | launcher-vars | `Budget: $1`, ledger unreachable: $0 settled + $4.0 live caps (the two children, each at its $2 cap; the dispatch is not one of them) + $0 this dispatch = Σ $4.0 | exhausted | 1 |
| colliding-number-exhausted ⚖ | launcher-vars | `Budget: $1`, $4.5 settled (homelab#1001 $3.0 + homelab#1002 $0 + agent-runtime#81 $1.5 + agent-runtime#85 $0, each child counted once, keyed by owner/repo#number; homelab#85 also has its own spend, $2.0, and is not a descendant of the goal: it is outside Σ, never charged to agent-runtime#85, and agent-runtime#85 is never charged homelab#85's $2.0) + $0 live caps + $0 this dispatch = Σ $4.5 | exhausted | 1 |
| degraded-walk-midtree-fail ⚖ | launcher-vars | `Budget: $5`, a descendant fetch fails mid-tree: $0 settled + $8.0 live caps (the four children, each at its $2 cap; the dispatch is not one of them) + $0 this dispatch = Σ $8.0 | exhausted | 1 |
| subscription-ride-within ⚖ | launcher-vars | `Budget: $1`, the one settled child rode a subscription rail: $0.0 settled + $0 live caps + $0 this dispatch = Σ $0.0 | within | 0 |
| subscription-ride-rows | launcher-vars | `Budget: $1`, the goal's four children: homelab#1001 rode a subscription rail ($0) + homelab#1002 $0 + agent-runtime#81 $1.5 (paid) + agent-runtime#85 $0, each keyed by owner/repo#number: $1.5 settled + $0 live caps + $0 this dispatch = Σ $1.5 | exhausted | 1 |
| sum-equals-budget ⚖ | launcher-vars | `Budget: $3`, $3.0 settled + $0 live caps + $0 this dispatch = Σ $3.0 | within | 0 |
| goal-without-budget ⚖ | launcher-vars | `task/goal`, no `Budget:` line, $3.0 settled + $0 live caps + $0 this dispatch = Σ $3.0 | no-budget | 0 |

#### The dispatch's own reservation

Legend: every row dispatches homelab#509 — issue 509 of `teststuffstash/homelab` — under a goal that carries no `goal/*` label, and a child's cap is $2. No child a row counts is riding. `budget` = the goal's `Budget:` line; `children` = the children the gate counts, joined by `; `, each as `<repo>#<n>` — issue `<n>` of `teststuffstash/<repo>`, keyed `teststuffstash/<repo>#<n>` — with what the ledger holds for it (`live` = no settled spend; `settled $x` = its recorded spend is $x; `settled $0 (subscription rail)` = its one settled ride rode a subscription rail); `failed_read` = a read of the gate that fails (`none` = every read answers; `the ledger` = the ledger read fails, so the gate reads no child's spend, whatever the `children` cell says of it; `a descendant fetch` = a descendant fetch fails mid-tree, and the `children` cell names the children the gate counts); `settled?`, `live_caps?`, `this_dispatch?` = the three terms of the sum, as the prose defines each; `sigma?` = their sum — the Σ of "The gate" — which the gate compares against `budget`; an amount is a dollar figure read by its value, so `$1.0` is the amount `$1`; `verdict?` = the gate's verdict (`within`; `exhausted`); `rc?` = the gate's exit (0 = the gate refuses nothing and the dispatch goes on; 1 = the gate refuses: exhausted).

| description | world | budget | children | failed_read | settled? | live_caps? | this_dispatch? | sigma? | verdict? | rc? |
|---|---|---|---|---|---|---|---|---|---|---|
| a live dispatched child is charged one cap ⚖ | launcher-vars | `Budget: $3` | homelab#509 live | none | $0 | $2 | $0 | $2 | within | 0 |
| a live dispatched child beside a settled one | launcher-vars | `Budget: $4` | homelab#1001 settled $1.5; homelab#509 live | none | $1.5 | $2 | $0 | $3.5 | within | 0 |
| a settled dispatched child ⚖ | launcher-vars | `Budget: $2` | homelab#509 settled $1.0 | none | $1.0 | $0 | $2 | $3.0 | exhausted | 1 |
| a settled dispatched child that rode a subscription rail ⚖ | launcher-vars | `Budget: $1` | homelab#509 settled $0 (subscription rail) | none | $0 | $0 | $2 | $2 | exhausted | 1 |
| a dispatched issue that is not a counted child ⚖ | launcher-vars | `Budget: $3` | homelab#1001 live | none | $0 | $2 | $0 | $2 | within | 0 |
| a settled child of another repo with the dispatched issue's number ⚖ | launcher-vars | `Budget: $2` | agent-runtime#509 settled $1.0 | none | $1.0 | $0 | $0 | $1.0 | within | 0 |
| a settled dispatched child when the ledger read fails ⚖ | launcher-vars | `Budget: $2` | homelab#509 settled $1.0 | the ledger | $0 | $2 | $0 | $2 | within | 0 |
| a dispatched child when a descendant fetch fails ⚖ | launcher-vars | `Budget: $5` | homelab#1001 settled $1.5; homelab#509 live | a descendant fetch | $0 | $4 | $0 | $4 | within | 0 |

#### A riding child and a child named twice

Legend: every row dispatches homelab#509 — issue 509 of `teststuffstash/homelab` — under a goal that carries no `goal/*` label, and a child's cap is $2. `budget` = the goal's `Budget:` line; `children` = the entries the gate is given for the children it counts, in their order, joined by `; `, each as `<repo>#<n>` — issue `<n>` of `teststuffstash/<repo>`, keyed `teststuffstash/<repo>#<n>` — with what the gate knows of it: `riding, ` before the rest = the child carries the label `agent/in-progress`, and an entry without it is a child that does not; then what the ledger holds for it (`live` = no recorded spend; `settled $x` = its recorded spend is $x; `settled $0 (subscription rail)` = its one settled ride rode a subscription rail). Two entries with one `<repo>#<n>` are two entries of one child. Each entry states only what the gate is given in it: two entries of one child may state different things — one `riding, `, the other not; one `live`, the other `settled $x` — and the gate reads each as it states it. `failed_read` = a read of the gate that fails (`none` = every read answers; `the ledger` = the ledger read fails, so the gate reads no child's spend, whatever the `children` cell says of it; `a descendant fetch` = a descendant fetch fails mid-tree, and the `children` cell names the entries the gate is given); `settled?`, `live_caps?`, `this_dispatch?` = the three terms of the sum, as the prose defines each; `sigma?` = their sum — the Σ of "The gate" — which the gate compares against `budget`; an amount is a dollar figure read by its value, so `$1.0` is the amount `$1`; `verdict?` = the gate's verdict (`within`; `exhausted`); `rc?` = the gate's exit (0 = the gate refuses nothing and the dispatch goes on; 1 = the gate refuses: exhausted).

| description | world | budget | children | failed_read | settled? | live_caps? | this_dispatch? | sigma? | verdict? | rc? |
|---|---|---|---|---|---|---|---|---|---|---|
| a riding child with recorded spend ⚖ | launcher-vars | `Budget: $3` | homelab#1001 riding, settled $1.5 | none | $1.5 | $2 | $0 | $3.5 | exhausted | 1 |
| a riding child with no recorded spend | launcher-vars | `Budget: $2` | homelab#1001 riding, live | none | $0 | $2 | $0 | $2 | within | 0 |
| a riding child that rode a subscription rail ⚖ | launcher-vars | `Budget: $1` | homelab#1001 riding, settled $0 (subscription rail) | none | $0 | $2 | $0 | $2 | exhausted | 1 |
| a riding dispatched child with recorded spend ⚖ | launcher-vars | `Budget: $4` | homelab#509 riding, settled $1.0 | none | $1.0 | $2 | $0 | $3.0 | within | 0 |
| a riding dispatched child with no recorded spend ⚖ | launcher-vars | `Budget: $3` | homelab#509 riding, live | none | $0 | $2 | $0 | $2 | within | 0 |
| a settled dispatched child beside a riding one | launcher-vars | `Budget: $6` | homelab#509 settled $1.0; homelab#1001 riding, settled $1.5 | none | $2.5 | $2 | $2 | $6.5 | exhausted | 1 |
| a riding child when the ledger read fails | launcher-vars | `Budget: $2` | homelab#1001 riding, settled $1.5 | the ledger | $0 | $2 | $0 | $2 | within | 0 |
| a riding child when a descendant fetch fails ⚖ | launcher-vars | `Budget: $4` | homelab#1001 riding, settled $1.5; homelab#509 live | a descendant fetch | $0 | $4 | $0 | $4 | within | 0 |
| a child named twice ⚖ | launcher-vars | `Budget: $2` | homelab#1001 settled $1.5; homelab#1001 settled $1.5 | none | $1.5 | $0 | $0 | $1.5 | within | 0 |
| a child named twice with two different entries ⚖ | launcher-vars | `Budget: $1` | homelab#1001 live; homelab#1001 settled $0.5 | none | $0 | $2 | $0 | $2 | exhausted | 1 |
| a dispatched child named twice ⚖ | launcher-vars | `Budget: $3` | homelab#509 settled $1.0; homelab#509 settled $1.0 | none | $1.0 | $0 | $2 | $3.0 | within | 0 |
| a child named twice when the ledger read fails ⚖ | launcher-vars | `Budget: $3` | homelab#1001 settled $1.5; homelab#1001 settled $1.5 | the ledger | $0 | $2 | $0 | $2 | within | 0 |
| a child named twice when a descendant fetch fails ⚖ | launcher-vars | `Budget: $2` | homelab#1001 settled $1.5; homelab#1001 settled $1.5 | a descendant fetch | $0 | $2 | $0 | $2 | within | 0 |
| two entries of one child, the first riding ⚖ | launcher-vars | `Budget: $3` | homelab#1001 riding, settled $1.5; homelab#1001 settled $1.5 | none | $1.5 | $2 | $0 | $3.5 | exhausted | 1 |
| two entries of one child, the second riding ⚖ | launcher-vars | `Budget: $3` | homelab#1001 settled $1.5; homelab#1001 riding, settled $1.5 | none | $1.5 | $0 | $0 | $1.5 | within | 0 |

#### Which descendants the gate counts

Legend: every row dispatches homelab#509 — issue 509 of `teststuffstash/homelab` — under a goal that carries no `goal/*` label, and a child's cap is $2. `budget` = the goal's `Budget:` line; `descendants` = the goal's descendants the gate is given, in their order, joined by `; `, each as `<repo>#<n>` — issue `<n>` of `teststuffstash/<repo>`, keyed `teststuffstash/<repo>#<n>` — then its state (`open`; `closed`), then the labels it carries, joined by ` + ` (`no label` = it carries none), then what the ledger holds for it (`no entry` = the ledger holds none; `$x` = its recorded spend is $x; `$0 (subscription rail)` = its one settled ride rode a subscription rail). Two descendants with one `<repo>#<n>` are two descendants of one child, and each gives its own entry. `failed_read` = a read of the gate that fails (`none` = every read answers; `the ledger` = the ledger read fails, so the gate reads no descendant's spend, whatever the `descendants` cell says of it; `a descendant fetch` = a descendant fetch fails mid-tree, and the `descendants` cell names the descendants the gate is given); `entries?` = the entries the gate is given for the children it counts, in the form of the `children` cell of "A riding child and a child named twice" (`—` = it counts none) — the gate's input, which the component answers, and no field of `derived.goal` in `dispatch.schema.json`; `settled?`, `live_caps?`, `this_dispatch?` = the three terms of the sum, as the prose defines each; `sigma?` = their sum — the Σ of "The gate" — which the gate compares against `budget`; an amount is a dollar figure read by its value, so `$1.0` is the amount `$1`; `verdict?` = the gate's verdict (`within`; `exhausted`); `rc?` = the gate's exit (0 = the gate refuses nothing and the dispatch goes on; 1 = the gate refuses: exhausted).

| description | world | budget | descendants | failed_read | entries? | settled? | live_caps? | this_dispatch? | sigma? | verdict? | rc? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a settled, a riding and an unstarted descendant beside the dispatched issue | launcher-vars | `Budget: $6` | homelab#1001 closed, agent/done, $1.5; homelab#1002 open, agent/in-progress, no entry; homelab#1003 open, no label, no entry; homelab#509 open, no label, no entry | none | homelab#1001 settled $1.5; homelab#1002 riding, live; homelab#509 live | $1.5 | $4 | $0 | $5.5 | within | 0 |
| a descendant that has never ridden is not counted ⚖ | launcher-vars | `Budget: $1` | homelab#1001 open, no label, no entry | none | — | $0 | $0 | $0 | $0 | within | 0 |
| a closed descendant with no ledger entry is charged its cap ⚖ | launcher-vars | `Budget: $1` | homelab#1001 closed, no label, no entry | none | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| an open descendant with a ridden label and no ledger entry ⚖ | launcher-vars | `Budget: $1` | homelab#1001 open, agent/blocked, no entry | none | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a descendant with a ledger entry and no ridden label ⚖ | launcher-vars | `Budget: $1` | homelab#1001 open, no label, $1.5 | none | homelab#1001 settled $1.5 | $1.5 | $0 | $0 | $1.5 | exhausted | 1 |
| a settled descendant that rode a subscription rail | launcher-vars | `Budget: $1` | homelab#1001 closed, agent/done, $0 (subscription rail) | none | homelab#1001 settled $0 (subscription rail) | $0 | $0 | $0 | $0 | within | 0 |
| the dispatched issue that has never ridden is counted ⚖ | launcher-vars | `Budget: $1` | homelab#509 open, no label, no entry | none | homelab#509 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a descendant that carries agent/in-progress is riding | launcher-vars | `Budget: $3` | homelab#1001 open, agent/in-progress, $1.5 | none | homelab#1001 riding, settled $1.5 | $1.5 | $2 | $0 | $3.5 | exhausted | 1 |
| a descendant that has never ridden when the ledger read fails ⚖ | launcher-vars | `Budget: $1` | homelab#1001 open, no label, no entry | the ledger | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a descendant that has never ridden when a descendant fetch fails ⚖ | launcher-vars | `Budget: $1` | homelab#1001 open, no label, no entry | a descendant fetch | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a dispatched issue the ledger holds an entry for | launcher-vars | `Budget: $2` | homelab#509 open, agent/blocked, $1.0 | none | homelab#509 settled $1.0 | $1.0 | $0 | $2 | $3.0 | exhausted | 1 |
| a descendant with a ledger entry when the ledger read fails ⚖ | launcher-vars | `Budget: $1` | homelab#1001 closed, agent/done, $1.5 | the ledger | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a descendant with a ledger entry when a descendant fetch fails ⚖ | launcher-vars | `Budget: $1` | homelab#1001 closed, agent/done, $1.5 | a descendant fetch | homelab#1001 settled $1.5 | $0 | $2 | $0 | $2 | exhausted | 1 |
| a descendant that carries agent/queued only | launcher-vars | `Budget: $1` | homelab#1001 open, agent/queued, no entry | none | — | $0 | $0 | $0 | $0 | within | 0 |
| an open descendant that carries agent/review and has no ledger entry | launcher-vars | `Budget: $1` | homelab#1001 open, agent/review, no entry | none | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| an open descendant that carries agent/done and has no ledger entry | launcher-vars | `Budget: $1` | homelab#1001 open, agent/done, no entry | none | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| an open descendant that carries agent/error and has no ledger entry | launcher-vars | `Budget: $1` | homelab#1001 open, agent/error, no entry | none | homelab#1001 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a closed dispatched issue with no ledger entry | launcher-vars | `Budget: $2` | homelab#509 closed, no label, no entry | none | homelab#509 live | $0 | $2 | $0 | $2 | within | 0 |
| a riding dispatched issue with no ledger entry | launcher-vars | `Budget: $1` | homelab#509 open, agent/in-progress, no entry | none | homelab#509 riding, live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a dispatched issue that carries agent/queued and has no ledger entry | launcher-vars | `Budget: $1` | homelab#509 open, agent/queued, no entry | none | homelab#509 live | $0 | $2 | $0 | $2 | exhausted | 1 |
| a descendant named twice ⚖ | launcher-vars | `Budget: $2` | homelab#1001 closed, agent/done, $1.5; homelab#1001 closed, agent/done, $1.5 | none | homelab#1001 settled $1.5; homelab#1001 settled $1.5 | $1.5 | $0 | $0 | $1.5 | within | 0 |

#### The descendants the walk gives

Legend: every row walks the descendants of the goal homelab#600 — issue 600 of `teststuffstash/homelab`. `sub_issue_reads` = the answers of the sub-issue reads, which the row states, joined by `; `, each as `<repo>#<k> → <answer>`: the answer of `GET /repos/teststuffstash/<repo>/issues/<k>/sub_issues?per_page=100`, where `<answer>` is the items of the list it answers, in the list's order, joined by `, `, each as `<repo>#<n> (<state>, <labels>)` — an object whose `number` is `<n>`, whose `repository_url` is `https://api.github.com/repos/teststuffstash/<repo>`, whose `state` is `<state>` (`open`; `closed`), and whose `labels` is a list of one object for each label name `<labels>` gives, joined by ` + ` (`no label` = an empty list; `labels not a list` = its `labels` is `null`) — or `none` = an empty list, or `the read fails` = the read fails; an answer followed by ` (next page)` carries a `Link` header that names a `rel="next"` page, and every other answer carries no `Link` header that names one. The row states every read the walk makes and no other. `descendants?` = the descendants the walk gives, in their order, joined by `; `, each as `<repo>#<n> <state>, <labels>`, as the `descendants` cell of "Which descendants the gate counts" gives a descendant without what the ledger holds (`—` = it gives none); `failed_read?` = `none` = every sub-issue read answers; `a descendant fetch` = a sub-issue read below the goal fails; `the goal's own read` = the read of the goal's own sub-issues fails, and the dispatch defers ("The goal's own sub-issue read"): the walk gives the gate no descendant and no degraded path, since the gate is not called.

| description | world | sub_issue_reads | descendants? | failed_read? |
|---|---|---|---|---|
| a goal's children and a grandchild, in the walk's order, by number not by text ⚖ | launcher-vars | homelab#600 → homelab#612 (open, agent/queued), homelab#95 (closed, agent/done); homelab#612 → none; homelab#95 → homelab#640 (open, no label); homelab#640 → none | homelab#95 closed, agent/done; homelab#612 open, agent/queued; homelab#640 open, no label | none |
| a child in another repo is keyed by its own repo ⚖ | launcher-vars | homelab#600 → homelab#81 (open, no label), agent-runtime#81 (open, agent/in-progress); homelab#81 → none; agent-runtime#81 → none | agent-runtime#81 open, agent/in-progress; homelab#81 open, no label | none |
| a closed child with no label | launcher-vars | homelab#600 → homelab#605 (closed, no label); homelab#605 → none | homelab#605 closed, no label | none |
| a goal with no sub-issue | launcher-vars | homelab#600 → none | — | none |
| a sub-issue read that fails below the goal ⚖ | launcher-vars | homelab#600 → homelab#605 (closed, agent/done), homelab#612 (open, agent/in-progress); homelab#605 → the read fails; homelab#612 → none | homelab#605 closed, agent/done; homelab#612 open, agent/in-progress | a descendant fetch |
| a failed read of the goal's own sub-issues gives no descendant and defers ⚖ | launcher-vars | homelab#600 → the read fails | — | the goal's own read |
| a sub-issue whose labels are not a list fails its read ⚖ | launcher-vars | homelab#600 → homelab#605 (open, agent/done); homelab#605 → homelab#640 (open, labels not a list), homelab#641 (open, no label) | homelab#605 open, agent/done | a descendant fetch |
| a descendant reached twice is given once ⚖ | launcher-vars | homelab#600 → homelab#605 (open, agent/blocked), homelab#612 (open, no label); homelab#605 → homelab#612 (open, no label); homelab#612 → homelab#600 (open, no label) | homelab#605 open, agent/blocked; homelab#612 open, no label | none |
| a descendant seven levels below the goal is given, its sub-issues are not read ⚖ | launcher-vars | homelab#600 → homelab#601 (open, no label); homelab#601 → homelab#602 (open, no label); homelab#602 → homelab#603 (open, no label); homelab#603 → homelab#604 (open, no label); homelab#604 → homelab#605 (open, no label); homelab#605 → homelab#606 (open, no label); homelab#606 → homelab#607 (open, agent/done) | homelab#601 open, no label; homelab#602 open, no label; homelab#603 open, no label; homelab#604 open, no label; homelab#605 open, no label; homelab#606 open, no label; homelab#607 open, agent/done | none |

#### The goal's own sub-issue read

Legend: every row walks the descendants of the goal homelab#600 — issue 600 of `teststuffstash/homelab`. `sub_issue_reads` = the answers of the sub-issue reads, which the row states, in the form of the `sub_issue_reads` cell of "The descendants the walk gives"; the row states every read the walk makes and no other. `rc?` = the exit code the walk gives the dispatch (`0 (deferred)` = the dispatch defers; `—` = the walk defers nothing, and the gate is given the descendants it gives); `line?` = the stderr line the walk gives (`—` = none).

| description | world | sub_issue_reads | rc? | line? |
|---|---|---|---|---|
| the goal's own sub-issue read fails ⚖ | launcher-vars | homelab#600 → the read fails | 0 (deferred) | `→ dispatch deferred — goal sub-issues unreadable (GET /repos/teststuffstash/homelab/issues/600/sub_issues?per_page=100), cannot sum the goal's spend — the next pass retries` |
| the goal's own read answers an item whose labels are not a list ⚖ | launcher-vars | homelab#600 → homelab#605 (open, labels not a list) | 0 (deferred) | `→ dispatch deferred — goal sub-issues unreadable (GET /repos/teststuffstash/homelab/issues/600/sub_issues?per_page=100), cannot sum the goal's spend — the next pass retries` |
| a sub-issue read below the goal fails ⚖ | launcher-vars | homelab#600 → homelab#605 (closed, agent/done); homelab#605 → the read fails | — | — |
| a goal with no sub-issue defers nothing | launcher-vars | homelab#600 → none | — | — |

#### A sub-issue answer's pages

Legend: every row walks the descendants of the goal homelab#600 — issue 600 of `teststuffstash/homelab`. `sub_issue_reads` = the answers of the sub-issue reads, which the row states, in the form of the `sub_issue_reads` cell of "The descendants the walk gives", ` (next page)` included; the row states every read the walk makes and no other. `descendants?` and `failed_read?` are as in "The descendants the walk gives"; `rc?` and `line?` are as in "The goal's own sub-issue read".

| description | world | sub_issue_reads | descendants? | failed_read? | rc? | line? |
|---|---|---|---|---|---|---|
| an answer that names no next page is the whole list | launcher-vars | homelab#600 → homelab#605 (open, agent/done), homelab#612 (closed, no label); homelab#605 → none; homelab#612 → none | homelab#605 open, agent/done; homelab#612 closed, no label | none | — | — |
| the goal's own answer names a next page ⚖ | launcher-vars | homelab#600 → homelab#605 (open, agent/done) (next page) | — | the goal's own read | 0 (deferred) | `→ dispatch deferred — goal sub-issues unreadable (GET /repos/teststuffstash/homelab/issues/600/sub_issues?per_page=100), cannot sum the goal's spend — the next pass retries` |
| an answer below the goal names a next page ⚖ | launcher-vars | homelab#600 → homelab#605 (open, agent/done), homelab#612 (open, agent/in-progress); homelab#605 → homelab#640 (open, no label) (next page); homelab#612 → none | homelab#605 open, agent/done; homelab#612 open, agent/in-progress | a descendant fetch | — | — |

#### The descendants of a recorded goal tree

Legend: every row walks the descendants of the issue its `goal` cell names over the recorded world `homelab-3480-sub-issues` — the sub-issue reads of the goal #3480 tree of `teststuffstash/homelab`, recorded into the island ([worlds/README.md](worlds/README.md#github-worlds-recorded-into-the-island)). Each sub-issue read, `GET /repos/teststuffstash/homelab/issues/<k>/sub_issues?per_page=100`, is answered by the world's file for that call, with no `Link` header; a call the world records no answer for is a read that fails. `goal` = the issue whose descendants are walked, as `homelab#<n>` — issue `<n>` of `teststuffstash/homelab`. `descendants?` and `failed_read?` are as in "The descendants the walk gives"; `rc?` and `line?` are as in "The goal's own sub-issue read".

| description | world | goal | descendants? | failed_read? | rc? | line? |
|---|---|---|---|---|---|---|
| the recorded tree of goal #3480: eight children and two grandchildren, in the walk's order | homelab-3480-sub-issues | homelab#3480 | homelab#3408 closed, agent-fix + agent/done + task/build; homelab#3483 closed, agent-fix + agent/done + task/build; homelab#3484 closed, agent-fix + agent/done + task/build; homelab#3485 closed, agent-fix + agent/done + task/build; homelab#3486 closed, agent-fix + agent/done + task/build; homelab#3780 open, no label; homelab#3791 closed, agent-fix + agent/done + task/fix; homelab#3792 closed, agent-fix + agent/done + task/fix; homelab#3795 closed, agent-fix + agent/done + task/build; homelab#3799 closed, agent-fix + agent/done + task/build | none | — | — |
| a goal whose sub-issue read the world does not record defers ⚖ | homelab-3480-sub-issues | homelab#3959 | — | the goal's own read | 0 (deferred) | `→ dispatch deferred — goal sub-issues unreadable (GET /repos/teststuffstash/homelab/issues/3959/sub_issues?per_page=100), cannot sum the goal's spend — the next pass retries` |

#### The refusal comment

Legend: in every row the gate's verdict is exhausted, so the launcher states a refusal. `existing` = the goal's prior refusal comment, or what the read of the goal's comment list gave (`none` = no comment on the goal starts with the marker or the legacy prefix; `an older body` = a refusal comment whose body differs from the refusal the gate states now (`other comments since` = the goal carries later comments, and none of them starts with the marker or the legacy prefix); `the same body` = its body equals the refusal the gate states now; `a legacy AGENT_BUDGET_REFUSED: comment without the marker` = the goal's refusal comment starts with the legacy prefix and lacks the marker `<!-- agent-budget-refusal -->`; `the comment list read fails` = the read of the goal's comment list fails, so no prior comment is known); `action?` = what the launcher writes (`create one` = it posts one new comment on the goal, the refusal the gate states now; `patch it in place` = it re-states that comment in place, its body replaced by the refusal the gate states now; `none` = no write).

| description | world | existing | action? |
|---|---|---|---|
| first-touch | launcher-vars | none | create one |
| interleaved | launcher-vars | an older body, other comments since | patch it in place |
| legacy | launcher-vars | a legacy `AGENT_BUDGET_REFUSED:` comment without the marker, an older body | patch it in place |
| unchanged | launcher-vars | the same body | none |
| unreadable | launcher-vars | the comment list read fails | none |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PREFLIGHT-GOAL-BUDGET.md"

</details>

## The recipe

### LAUNCH-DISPATCH-RECIPE

The dispatcher passes the default recipe (`.agents/fix.yaml` in the repo's clone); an issue
carrying a `task/<class>` label rides the sibling `.agents/<class>.yaml` when one exists, else the
default with one line saying so (:1462 — deterministic, never model-picked;
[docs/agents/fixer-context.md](../../../docs/agents/fixer-context.md), layer L3). The chosen recipe must parse as YAML
before any pod exists (`agents/recipe-lint.sh`, exit 2 with the reproduce command, :1497); the card
is spliced at its `{{PLATFORM_ENV_CARD}}` marker, else after its `instructions: |` key, else the
ride goes without a card and says so; a splice that breaks the YAML falls back to the un-carded
recipe (a launcher bug, not repo content). ⚖ The first `task/*` label names the class (an issue with two is not refused); only the first line that holds `{{PLATFORM_ENV_CARD}}` alone is the marker (never a mid-line match, never a second marker); the refusal's reproduce command is the parse check's command on the chosen recipe's path. The recipe text then rides base64-encoded inside the
harness command ([LAUNCH-POD-HARNESS-CMD](pod.md#launch-pod-harness-cmd)). unverified — expected:
every recipe in a claim repo carries the marker (`scripts/stack-lint.sh` runs `recipe-lint.sh`; the
marker itself is unlinted).

**World:** `launcher-vars` — the row's cells are its whole condition.

#### Selection and splice

Legend: `label` = the issue's `task/*` label (`none` = it has none); `sibling` = whether `.agents/<class>.yaml` exists (`—` = no `task/*` label, so no sibling is looked for);
`recipe_shape` = marker / `instructions:` only / neither / unparseable — the shape of the recipe the row chooses (unparseable = `agents/recipe-lint.sh` rejects it); `recipe?` = the recipe the ride rides; `card?` = where the card is spliced (`none (WARN)` = the ride goes without a card and stderr says so); `rc?` = the exit (0 = the launch goes on). `—` in `recipe?` / `card?` = the launch refused before any recipe rides. No row's splice breaks the YAML.

| description | world | label | sibling | recipe_shape | recipe? | card? | rc? |
|---|---|---|---|---|---|---|---|
| the default recipe, marker present | launcher-vars | none | — | marker | fix.yaml | at the marker | 0 |
| a task class with its recipe | launcher-vars | `task/build` | yes | marker | build.yaml | at the marker | 0 |
| a task class without its recipe | launcher-vars | `task/docs` | no | marker | fix.yaml | at the marker | 0 |
| no marker ⚖ | launcher-vars | none | — | `instructions:` only | fix.yaml | after `instructions:` | 0 |
| no marker, no instructions | launcher-vars | none | — | neither | fix.yaml | none (WARN) | 0 |
| an unparseable recipe | launcher-vars | none | — | unparseable | — | — | 2 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-DISPATCH-RECIPE.md"

</details>
