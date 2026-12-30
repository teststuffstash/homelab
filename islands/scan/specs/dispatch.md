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
| [SCAN-DISPATCH-ITEM](#scan-dispatch-item) | `argv`, `item` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_dispatch.py` over recorded world `kube-workers`; no evidence publisher for this root (comparison: `fu146-resumable-quoted`; fixture: `coordinator-pod-manifest`, not compared yet) · the rendered pod and the theme tokens → #3890 · ⚑ gap (2026-11-30, PR #3968 → work #3890): `--model` still sent |
| [SCAN-DISPATCH-ATOMIC](#scan-dispatch-atomic) | `exit` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_dispatch.py` over recorded world `kube-sessions`, and in `islands/scan/tests/test_scan_launch.py` over stand-in processes (the launch of a pass); no evidence publisher for this root (comparison: `session-atomic-gate`; fixture: `fu146-dispatch-loop-scan`, `fu146-dispatch-loop-exit1`, not compared yet) · the `create` entry runs in production since Goal #4305 ([switch-over.md](switch-over.md#scan-switch-select)) · the scan's two exit rows → #3890 |
| [SCAN-DISPATCH-ADMISSION](#scan-dispatch-admission) | `admission` | 🚧 WIP → #3890 — no evidence pipeline yet (fixture: `coordinator-gateway-session`, `coordinator-pick-rail`, `coordinator-adopt-model`) · ⚑ gap (2026-11-30, PR #3968 → work #3890): the old script's scan-side rail probe |
| [SCAN-DISPATCH-RERUN](#scan-dispatch-rerun) | `launch` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_dispatch_rerun.py` over recorded world `kube-workers` (the `launch` entry reads none), and in `islands/scan/tests/test_scan_launch.py` over recorded world `pr-board` (the re-run's launch); no evidence publisher for this root (fixture: `coordinator-launch-mode`, `arbitrate/no-op-after-directive*`, not compared yet) · the `--launch` pod and the emit side → #3890 |

### SCAN-DISPATCH-ITEM

The scan sends `--stack <name> --repos "<repos>" --main-repo <repo> [--loop-ns <stack>-agents]
--wip <N> --detach --item "repo=<r> item=<issue-N|pr-N> clause=<clause> [class=<c>]
[parent=<goal>] [work-branch=<b>] [goal=<g>] [bucket=<b>] [harvest=store|inert] [<themes>] [bump-class=<c>]"`. Every
`--item` field is a whitespace-free `key=value` token, so the session parses it by splitting on
spaces (`coordinator-session.sh:255-265`; `repo=` and `item=` are required, exit 2 otherwise).
`--wip` is the ADR-097 `AGENT_WIP_LIMIT` for the item's repo — live workers + the launches of the pass, counted once by the launch of the pass ([SCAN-DISPATCH-ATOMIC](#scan-dispatch-atomic)), live workers + 1 for a call that is given no limit, ceiling-capped,
1 when the probe fails — computed by the scan and carried as pod env. `work-branch` is set only on
a `c4c5-redispatch` whose issue has a resumable branch (a Goal child with an `AGENT_STRIKE`,
IL-T29, or an abandoned Goal child's pushed `fix/issue-<n>-*` branch, which the unit carries as its last token `work-branch=<b>`); its value is one ref, so a branch name with whitespace or a glob is refused rather than
expanded (`fu146-resumable-quoted`). The `goal=… bucket=… harvest=…` triple is the
[harvest disposition](scan-decision.md#scan-clause-goal).

⚑ gap: the old member's argv (the shell launcher path) still sends `--model <coordinatorModel or a Go id>` (`cmodel`, from the stack row
and `rail_model`). In the redrawn contract no caller names a model — the gateway resolves it per
request from the session identity ([GW-MODEL-RESOLVE](../../../gateway/specs/endpoints/anthropic-messages.md#gw-model-resolve)) —
so `--model` leaves this argv; the only routing input the scan keeps is the clause, which maps to
the gateway's `tier` (`goal-decompose`/`goal-checkpoint` → heavy).

**World:** [`kube-workers`](worlds/README.md#recorded-kube-worlds) for `#### What reaches the launcher?` and the four tables that follow it; the row of `#### What does the launcher render?` keeps its replay world, the family `coordinator-pod-manifest` (`agents/replay/fixtures/coordinator-pod-manifest/`, one case). Its bridge passes no flag: it pins as variables the stack, the namespace and the service account that a dispatch given `--loop-ns platform-agents` has in the old member (`agents/coordinator-session.sh`), and the old member's manifest template renders the pod of the row's item session from them. The row's `service account?` cell is that pin as rendered; that `--loop-ns` gives the service account has no row yet (#3890).

- The entry `python -m scan_island.dispatch argv` takes the stack arguments, `--unit`, for a resumable branch `--work-branch`, and the caller's harvest disposition (`--goal`, `--bucket`, `--harvest`) and bump class (`--bump-class`) and the limit its caller has counted (`--wip`); the rows hold `--stack platform --repos "agent-runtime agent-coordinator homelab openrouter-operator" --main-repo homelab`, and `--loop-ns platform-agents` and `REPO_MAX_WIP` unset unless a table's own column gives them. `--wip` is not given unless a table's own column gives it. On exit 0 it prints the argv as one JSON array: the stack arguments as given (`--loop-ns` only when given), then `--wip <wip?>`, `--detach`, `--item "<item?>"`. The argv never holds `--model`. `exit?` is the entry's own exit (0 = the argv printed, 2 = the unit refused), not the launcher's `exit` of SCAN-DISPATCH-ATOMIC. `stderr?` is the start of the one line on stderr; `—` there means stderr is empty. In the other columns `—` means: no work branch given; no fault; nothing printed on stdout (`wip?`, `item?`); under a fault, no pod answer.
- A unit is the [glossary's `unit`](glossary.md#unit), `clause|repo|item[|class[|parent]]`. `item?` is its tokens joined by one space, in this order: `repo=`, `item=`, `clause=`, then `class=` and `parent=` when the unit carries them, then `work-branch=` when a work branch is given and passes the check below, then `goal=`, `bucket=` and `harvest=`, then `bump-class=`, each when its flag is given (below). An empty fourth field carries no class: the `class=` token is left out and the exit is 0.
- `wip?` is the value of `--wip` when it is given, as given and with no pod read. Without it, or with the empty text (unverified, no row), `wip?` is the number of live workers of the unit's repo plus one, and at most the ceiling. ⚖ The caller that knows how many launches it makes counts once and hands the number down; the alternative takes the number of launches and counts the pods at each call, and the limits of one pass then drift apart as workers start and end. The ceiling is `REPO_MAX_WIP` when that is a whole number of 1 or more, and 10 when it is unset. ⚖ A value that is empty, not a whole number, or less than 1 is read as unset; the alternative refuses the unit on such a knob, and lost because one mistyped knob would then stop every dispatch of the stack. A live worker is what [SCAN-HOLD-TRANSIENT](scan-decision.md#scan-hold-transient) defines: a pod whose phase is not `Succeeded`/`Failed`, whose `agent` container has not terminated, and — when it is `Pending` — that is schedulable or younger than 30 s. The pods are those of the read `kubectl -n <repo> get pods -l app=agent-session,project=<repo> --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json`; a pod that read lists with a terminal phase is still not live. `as recorded`: the world's two `Running` pods, both live.
- ⚖ At the ceiling the argv carries the ceiling as `--wip`. New work is held there before it reaches the dispatch ([SCAN-HOLD-TRANSIENT](scan-decision.md#scan-hold-transient)); the in-flight recovery clauses are exempt from that hold and do reach it. The alternative sends `--wip 1` at the ceiling, which is what the old member sends.
- When the pod read fails or its answer is not JSON, `wip?` is 1, one line on stderr starts `scan-island: dispatch: worker-pod probe failed`, and the argv is printed as for any other unit.
- ⚖ A work branch is carried only when it is one token of the schema's `token` pattern (`^[A-Za-z0-9._/=-]+$`). Any other value — whitespace, a glob character — is left out of `item?`, one line on stderr starts `scan-island: dispatch: work branch refused` and names the value, and the exit stays 0. The alternatives: carry the value as one quoted argument (what the old member's replay row holds for both shapes), or refuse the unit with exit 2.
- Exit 2, with one line on stderr that starts `scan-island: dispatch: unit refused`, nothing on stdout and no read made: a unit that has fewer than three or more than five `|`-separated fields, an `item` field that is not `issue-<n>` or `pr-<n>`, a `clause` outside the schema's enum (`c4c5-redispatch`, `arbitrate`, `changes-requested`, `merge-conflict`, `unarmed-major`, `infra-enrich`, `ci-red`, `merged-closeout`, `goal-checkpoint`, `goal-decompose`, `queued-dispatch`, `noop-rerun`), a non-empty `class` outside the schema's enum (`fix`, `build`, `goal`, `research`), a `parent` that is not digits, a `repo` that is not one token, a `--goal` or `--bucket` that is not digits, a `--harvest` outside `store` and `inert`, a `--bump-class` outside `automerge` and `deps-review`, a `--wip` that is not a whole number of 1 or more, written in digits, or `--bucket` or `--harvest` given without `--goal`. ⚖ An unknown clause is refused; the alternative passes it through for the session to judge (the launcher requires only `repo=` and `item=`). ⚖ A `--wip` that is not a whole number of 1 or more, written in digits, is refused; the alternative reads it as not given and counts the pods (live workers + 1, as for the empty text and as a malformed `REPO_MAX_WIP` is read as unset), and lost because the caller counted the limit itself, so a malformed value is that caller's fault, and counting the pods would quietly launch the unit under the old one-launch limit and hide the fault, where the refusal stops that one unit with a line naming it.
- The harvest disposition the scan resolved for the unit ([SCAN-CLAUSE-GOAL](scan-decision.md#scan-clause-goal)) is given as `--goal <n>`, `--bucket <n>` and `--harvest <store|inert>`. Each flag given adds its token (`goal=<n>`, `bucket=<n>`, `harvest=<value>`); a flag not given, or given the empty text, adds none (as an empty `--work-branch` adds none), so a unit with no Goal ancestor carries none of the three and a Goal whose bucket was not resolved carries no `bucket=`. ⚖ They are flags of this entry, beside `--work-branch`; the alternative carries them as further `|` fields of the unit, and lost because the doorbell's `unit` field shares the [glossary's `unit`](glossary.md#unit). ⚖ `--bucket` or `--harvest` without `--goal` is refused; the alternative carries them, and lost because a disposition names its Goal first. ⚖ A disposition may be partial, each flag given adds its own token; the alternative refuses a disposition missing its bucket or its harvest with exit 2, and lost because a Goal whose bucket was not resolved still carries `goal=` and `harvest=` and a `goal-checkpoint` unit carries `goal=` and `bucket=` without a harvest, and which units carry which tokens is the clauses' rule, not the entry's.
- `--bump-class <automerge|deps-review>` adds `bump-class=<value>` as the last token of `item?`: the class of an `unarmed-major` unit's pull request, as the brief reads it on the dispatch line (`agents/coordinator/README.md` §Dependency major bumps, ADR-162).
- ⚖ The entry checks neither a disposition nor a bump class against the unit's clause: which units carry them is the rule of the clause that emits the unit, and a copy of it here would drift. The alternative refuses `--bump-class` on a clause other than `unarmed-major`, and a disposition on a clause other than `merged-closeout`, `goal-checkpoint`, `arbitrate` and `changes-requested`.
- The launcher renders the item Pod with `serviceAccountName` `agentstack-loop` when `--loop-ns` is given (else `agent-coordinator`), whatever the stack; a projected `gateway-token` volume (`serviceAccountToken`, audience `agent-gateway`, `expirationSeconds` 600, path `token`) mounted read-only at `/var/run/secrets/agent-gateway` on every pod it renders; and, for a stack on `GW_SESSIONS_STACKS` (`agents/gateway-admit.sh`), the env `AGENT_GATEWAY=sessions` (absent, not empty, for any other stack: unverified — expected to hold; no row).
- 🚧 WIP → #3890 — no row yet: a `Running` pod whose `agent` container has terminated, and a `Pending` pod that cannot be scheduled and is older than 30 s (neither is counted; the recorded world holds no field a row could override to state either); the theme tokens of a `goal-checkpoint` unit (`themes=`, `theme-complete=`: no page states their grammar, and the entry takes no flag for them); a work branch on a unit whose clause is not `c4c5-redispatch`; a work branch given together with a disposition (`work-branch=` comes before `goal=`, as the order above states — unproven); a `REPO_MAX_WIP` that is a whole number written with a sign or with spaces around it; a `REPO_MAX_WIP` of exactly `1`; a disposition flag or `--bump-class` given the empty text (read as not given — unproven); a bump class on a unit whose clause is not `unarmed-major` (carried — unproven).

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
| two-field-unit | kube-workers | `queued-dispatch\|homelab` | — | not read | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| six-field-unit | kube-workers | `queued-dispatch\|homelab\|issue-4242\|fix\|4100\|x` | — | not read | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| class-outside-the-enum | kube-workers | `queued-dispatch\|homelab\|issue-4242\|chore` | — | not read | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| parent-not-digits | kube-workers | `c4c5-redispatch\|homelab\|issue-4242\|fix\|goal-4100` | — | not read | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| repo-not-one-token | kube-workers | `queued-dispatch\|home lab\|issue-4242\|fix` | — | not read | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| empty-class-field | kube-workers | `queued-dispatch\|homelab\|issue-4242\|` | — | as recorded | — | 3 | `repo=homelab item=issue-4242 clause=queued-dispatch` | — | 0 |
| empty-class-with-a-parent | kube-workers | `c4c5-redispatch\|homelab\|issue-4242\|\|4100` | — | as recorded | — | 3 | `repo=homelab item=issue-4242 clause=c4c5-redispatch parent=4100` | — | 0 |

#### Where does the ceiling come from?

Legend: every row calls the entry with the unit `queued-dispatch|homelab|issue-4242|fix`, no work branch and `--loop-ns platform-agents`. `REPO_MAX_WIP` is the variable's value in the entry's environment; `empty` is the variable set to the empty text. `worker pods of the repo` reads as in the table above; "as recorded, and eleven more `Running`" is the two recorded pods and eleven copies of the first, thirteen live workers. Every row exits 0 with an empty stderr, and its argv is that of the row `scan` but for `--wip`.

| description | world | `REPO_MAX_WIP` | worker pods of the repo | wip? |
|---|---|---|---|---|
| knob-below-the-count | kube-workers | `2` | as recorded | 2 |
| knob-above-the-default | kube-workers | `12` | as recorded, and eleven more `Running` | 12 |
| knob-not-reached | kube-workers | `12` | as recorded | 3 |
| knob-empty ⚖ | kube-workers | empty | as recorded, and eleven more `Running` | 10 |
| knob-not-a-number ⚖ | kube-workers | `many` | as recorded, and eleven more `Running` | 10 |
| knob-zero ⚖ | kube-workers | `0` | as recorded, and eleven more `Running` | 10 |

#### Which limit does a caller's count give?

Legend: every row calls the entry with the unit `queued-dispatch|homelab|issue-4242|fix`, no work branch, `--loop-ns platform-agents` and `REPO_MAX_WIP` not set. `--wip` is the flag's value; `—` means the flag is not given. `worker pods of the repo` is `as recorded` (two live) or `not read`: the entry makes no `kubectl` call. `wip?` is the argv's `--wip`; `—` means nothing is printed on stdout. `stderr?` is the start of the one line on stderr; `—` means stderr is empty.

| description | world | `--wip` | worker pods of the repo | wip? | stderr? | exit? |
|---|---|---|---|---|---|---|
| limit-not-given | kube-workers | — | as recorded | 3 | — | 0 |
| limit-given ⚖ | kube-workers | `8` | not read | 8 | — | 0 |
| limit-zero ⚖ | kube-workers | `0` | not read | — | `scan-island: dispatch: unit refused` | 2 |
| limit-not-a-number ⚖ | kube-workers | `six` | not read | — | `scan-island: dispatch: unit refused` | 2 |

#### Which stack arguments does the argv carry?

Legend: every row calls the entry with `--stack platform --repos "agent-runtime agent-coordinator homelab openrouter-operator" --main-repo homelab`, the unit `queued-dispatch|homelab|issue-4242|fix`, no work branch, `REPO_MAX_WIP` not in the environment and the worker pods as recorded. `--loop-ns` is the flag's value; `—` means the flag is not given. `argv?` is the JSON array on stdout. Every row exits 0 with an empty stderr.

| description | world | `--loop-ns` | argv? |
|---|---|---|---|
| loop-ns-given | kube-workers | `platform-agents` | `["--stack", "platform", "--repos", "agent-runtime agent-coordinator homelab openrouter-operator", "--main-repo", "homelab", "--loop-ns", "platform-agents", "--wip", "3", "--detach", "--item", "repo=homelab item=issue-4242 clause=queued-dispatch class=fix"]` |
| loop-ns-absent | kube-workers | — | `["--stack", "platform", "--repos", "agent-runtime agent-coordinator homelab openrouter-operator", "--main-repo", "homelab", "--wip", "3", "--detach", "--item", "repo=homelab item=issue-4242 clause=queued-dispatch class=fix"]` |

#### What do the caller's disposition and bump class add to the item?

Legend: every row calls the entry with the stack arguments of the row `scan`, no work branch, `REPO_MAX_WIP` not in the environment and the worker pods as recorded. `goal`, `bucket`, `harvest` and `bump class` are the values of `--goal`, `--bucket`, `--harvest` and `--bump-class`; `—` means the flag is not given. `item?` is the argv's `--item` value, and `—` there means nothing is printed on stdout. `stderr?` is the start of the one line on stderr; `—` means stderr is empty. On exit 0 the argv is otherwise that of the row `scan`; on exit 2 no read is made.

| description | world | unit | goal | bucket | harvest | bump class | item? | stderr? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| harvest-store | kube-workers | `merged-closeout\|homelab\|issue-4242` | `4100` | `4105` | `store` | — | `repo=homelab item=issue-4242 clause=merged-closeout goal=4100 bucket=4105 harvest=store` | — | 0 |
| harvest-inert | kube-workers | `merged-closeout\|homelab\|issue-4242` | `4100` | `4105` | `inert` | — | `repo=homelab item=issue-4242 clause=merged-closeout goal=4100 bucket=4105 harvest=inert` | — | 0 |
| bucket-not-resolved ⚖ | kube-workers | `merged-closeout\|homelab\|issue-4242` | `4100` | — | `store` | — | `repo=homelab item=issue-4242 clause=merged-closeout goal=4100 harvest=store` | — | 0 |
| checkpoint-carries-its-goal ⚖ | kube-workers | `goal-checkpoint\|homelab\|issue-4100` | `4100` | `4105` | — | — | `repo=homelab item=issue-4100 clause=goal-checkpoint goal=4100 bucket=4105` | — | 0 |
| no-flag-given | kube-workers | `merged-closeout\|homelab\|issue-4242` | — | — | — | — | `repo=homelab item=issue-4242 clause=merged-closeout` | — | 0 |
| disposition-on-any-clause ⚖ | kube-workers | `c4c5-redispatch\|homelab\|issue-4242\|fix\|4100` | `4100` | `4105` | — | — | `repo=homelab item=issue-4242 clause=c4c5-redispatch class=fix parent=4100 goal=4100 bucket=4105` | — | 0 |
| major-armed-by-design | kube-workers | `unarmed-major\|homelab\|pr-4243` | — | — | — | `automerge` | `repo=homelab item=pr-4243 clause=unarmed-major bump-class=automerge` | — | 0 |
| major-for-deps-review | kube-workers | `unarmed-major\|homelab\|pr-4243` | — | — | — | `deps-review` | `repo=homelab item=pr-4243 clause=unarmed-major bump-class=deps-review` | — | 0 |
| bump-class-comes-last ⚖ | kube-workers | `unarmed-major\|homelab\|pr-4243` | `4100` | — | — | `automerge` | `repo=homelab item=pr-4243 clause=unarmed-major goal=4100 bump-class=automerge` | — | 0 |
| bucket-without-a-goal ⚖ | kube-workers | `merged-closeout\|homelab\|issue-4242` | — | `4105` | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| harvest-without-a-goal ⚖ | kube-workers | `merged-closeout\|homelab\|issue-4242` | — | — | `store` | — | — | `scan-island: dispatch: unit refused` | 2 |
| goal-not-digits | kube-workers | `merged-closeout\|homelab\|issue-4242` | `#4100` | — | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| bucket-not-digits | kube-workers | `merged-closeout\|homelab\|issue-4242` | `4100` | `post-launch` | — | — | — | `scan-island: dispatch: unit refused` | 2 |
| harvest-outside-the-enum | kube-workers | `merged-closeout\|homelab\|issue-4242` | `4100` | `4105` | `keep` | — | — | `scan-island: dispatch: unit refused` | 2 |
| bump-class-outside-the-enum | kube-workers | `unarmed-major\|homelab\|pr-4243` | — | — | — | `major` | — | `scan-island: dispatch: unit refused` | 2 |

#### What does the launcher render? (replay world, not re-sourced)

| description | world | item session | stack | namespace (the bridge's pin for `--loop-ns`) | service account? | gateway-token volume? | `AGENT_GATEWAY` env? |
|---|---|---|---|---|---|---|---|
| coordinator-pod-manifest | coordinator-pod-manifest | `repo=homelab item=issue-2700` | `platform` | `platform-agents` | `agentstack-loop` | projected, audience `agent-gateway`, 600 s, mounted read-only at `/var/run/secrets/agent-gateway` | `sessions` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-DISPATCH-ITEM.md"

</details>

### SCAN-DISPATCH-ATOMIC

One coordinator pod per `(repo, item)`: before `create`, the launcher reaps a terminal same-key
pod, refuses a live one, and uses `kubectl create` — never `apply`, which would adopt the live pod
— as the atomic test-and-set (`session_atomic_gate`, `coordinator-session.sh:600-616`, `:661`).
When it refuses a live same-key pod the launcher prints one `PREFLIGHT REFUSED` line and exits **3**.
The old member's rule for the exit: exit **3** means a racing dispatcher won the key: the scan marks the unit tried, prints one
report line and walks to the next unit in the lane; any other non-zero exit flushes the class
rows and ends the scan with that code (`coordinator-scan.sh:7268-7278`). Exit 0 counts the
lane as dispatched. When exit 3 leaves no unit to try in a lane, that lane dispatches nothing this pass and the scan goes on to the next lane; a pass that ends with no other failure exits 0. Those sentences, and the two rows of `#### What does the scan do with the launcher's exit?`, are the old member's; the island's rule is the launch entry's, in the bullet below ([#4949](switch-over.md#scan-switch-select) rules the island's run of the whole stack).

**World:** [`kube-sessions`](worlds/README.md#recorded-kube-worlds) for `#### What does the launcher do with a same-key pod?` and `#### Does the launcher wait for the pod to be Ready?`; the two rows of `#### What does the scan do with the launcher's exit?` keep their replay worlds, the families `fu146-dispatch-loop-scan` and `fu146-dispatch-loop-exit1` (`agents/replay/fixtures/<family>/`, one case each: a constructed dispatch loop in `cases.sh`, in which the launcher exits with the row's `exit`). `stand-in` for `#### What does the launch of a pass do?` and `#### Which units of a pass are launched, and with what limit?`: the launcher, harvest and signal processes are stand-in processes set through the three seams `SCAN_ISLAND_LAUNCHER`, `SCAN_ISLAND_HARVEST` and `SCAN_ISLAND_SIGNALS`. The doorbell is a stand-in too: it records each POST and answers 200, or the status the row names (`⚖ ring-refused`). In both tables the worker pods are those of [`kube-workers`](worlds/README.md#recorded-kube-worlds), two live, and the open issue list is that of [`issue-board`](worlds/README.md#recorded-worlds-worldsname--here), as recorded unless a cell says otherwise; the re-run row reads its pull request and comments from `pr-board`, and the open pull request list is `issue-board`'s.

- The island's launch of a pass is the entry `python -m scan_island.scan.launch <owner/repo> --stack <s> --repos "<names>" --main-repo <name> --loop-ns <ns> --scan-start <epoch>`. It reads a pass's standard output ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)) and acts on these lines: `spawn <unit> <lane>`, with at most one last token (`bump-class=<c>`, `assembly=pr-<n>`, `assembly-ci-red=pr-<n>` or `work-branch=<b>`); `ring <owner/repo>`; `report <clause>-noop-rerun <owner/repo>#<n> round=<k>`. Every other line is printed through and causes nothing. The processes it starts are named by `SCAN_ISLAND_LAUNCHER`, `SCAN_ISLAND_HARVEST` and `SCAN_ISLAND_SIGNALS`, the three seams a test sets; production sets none.
- ⚖ The launcher call is `bash agents/coordinator-session.sh` of the same checkout with the arguments that `python -m scan_island.dispatch argv` prints for the unit. The alternative renders the pod in the island, which is #3890's work and is not needed to switch.
- ⚖ For a `merged-closeout`, `arbitrate`, `changes-requested` or `goal-checkpoint` unit the harvest stage runs first, fed the one line `unit <unit> <lane>`, and its `goal=`, `bucket=` and `harvest=` tokens become the argv's flags; a harvest that prints no token gives none. The alternative harvests in the pass (#4946's pin). ⚖ `bump-class=` becomes `--bump-class` and `work-branch=<b>` becomes `--work-branch` (the dispatch entry checks the name, as it checks one given by a caller); the two `assembly` tokens are the marker stage's and are dropped — the alternative passes them on, a token the brief does not know.
- **What a run launches is decided before its first launcher call.** The re-run lines and the `spawn` lines of every clause but `queued-dispatch` are work in flight and are always launched. The `spawn queued-dispatch` lines are taken in their order, and one is held when its footprint overlaps, or else when there is no room. A held line gets no launcher call and no signal; one `report launch-held <unit> …` line is printed for it, before the first launcher call of a `spawn` line, and the unit stays queued for a later pass.
- *Overlap*: the footprint of the line's issue overlaps that of another launch of the run that writes files. Those are: every re-run line and every `spawn` line of `c4c5-redispatch`, `changes-requested`, `merge-conflict`, `unarmed-major`, `infra-enrich` and `ci-red`, wherever it stands; and the earlier `spawn queued-dispatch` lines this run launches. A `pr-<n>` item has the footprint of its source issue ([SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr)). The line printed ends `overlaps=issue-<n>[,issue-<m>…]`, work in flight first, each in the order of its lines. Footprint and overlap are [SCAN-HOLD-TRANSIENT](scan-decision.md#scan-hold-transient)'s, the paths it leaves out of the comparison included; a unit of class `goal` is not tested and holds nothing, as there. The bodies come from the open issue list and the open pull request list, read once with that hold's calls, and only when the run has a line to test and another to test it against.
- ⚖ The units of one pass are compared here, after the walk: the footprint hold compares a unit with issues in progress only, and it lets go of an abandoned issue in the very pass that redispatches it. The alternative compares them in the hold, before the walk, where a unit that then loses its lane would hold a winner. ⚖ A pull request that names no source issue (a dependency bump) holds nothing; the alternative gives it the footprint `*`, and every open bump's ride then stops all new work.
- ⚖ An issue the list does not hold has the footprint `*` here. The alternative launches it, as the footprint hold prints such a unit unchanged; it lost because nothing says what its ride writes, and waiting costs one pass. ⚖ A comparison that cannot answer counts as an overlap: a list that cannot be read, a body the parser cannot read, a pull request the list does not hold, an `fp_conflict` that fails. The queued line is held, work in flight and the first queued line with nothing beside it are launched, the exit does not change, and one line on standard error says what failed; `overlaps=` names the item (`pr-<n>` when its source issue is not known). The alternative exits 4, as the hold's stage does; it lost because one unreadable body would then stop every launch of the pass, fix rounds included.
- *Room*: the repo's live workers and the launches counted ahead reach the ceiling (`REPO_MAX_WIP`, [SCAN-DISPATCH-ITEM](#scan-dispatch-item)); the line printed ends `live=<l> ahead=<a> ceiling=<c>`. `<l>` is the count of live workers of SCAN-DISPATCH-ITEM's pod read, which the run makes once, before its first launcher call. `<a>` is the launches of work in flight plus the `spawn queued-dispatch` lines already taken. ⚖ Work in flight takes its places first, wherever its line stands; the alternative counts in line order, and a queued unit then takes the place of a fix round. ⚖ Every launch counts as one place, also of a clause whose session starts no worker (`merged-closeout`, `goal-checkpoint`); the alternative counts only those that start one, and wins a place only at the ceiling's edge.
- Every launcher call of the run, a re-run's too, is made with the argv entry's `--wip <limit>`: `<l>` plus the number of launches decided, at most the ceiling. That number stands whatever a launch answers. ⚖ One limit for all, so the rides start in whatever order their sessions reach the launcher. The alternatives: count + k for the k-th launch, which refuses a session that arrives after a later one; and the ceiling itself, under which a ride the scan did not count defers nothing (ADR-097: the scan raises the limit "per extra dispatch"). ⚖ A launch refused with exit 3 keeps its place and its footprint, since a live session rides that item. The alternative decides again after each launch, and gives back one place for one pass.
- ⚖ When the pod read cannot be read, every `spawn queued-dispatch` line that is not held for overlap is held with `live=unreadable`, work in flight is launched with the limit 1, and one line on standard error starts `scan-island: dispatch: worker-pod probe failed`. The alternative launches the queued lines at the limit 1 too; with one worker live each of them is refused, after a session, a claim line and two label writes.
- The run counts its own repo only: one launch entry runs per repo of the stack, on that repo's pods and its own ceiling. Unverified — expected to hold, no row: that; a held queued line overlapping a later one (it holds nothing); two items in one `overlaps=`; a line that both overlaps and has no room; that a held line gets no signal; a re-run line, or a queued line of class `goal`, in `ahead=` or held for room; that the lists are read once and only when needed; a re-run whose own read then fails, which stays counted; a pull request with no source issue beside a queued line, but for the re-run row.
- Launches run in the order of the lines, one at a time. Exit 0: the dispatch signal ([SCAN-SIGNAL-DISPATCH](signals.md#scan-signal-dispatch)), with this launch's lane, clause and class, `--scan-start` and, from the second created pod on, `--mark` with the second of the signal before it, as the scan does. `--unit` of a spawn whose unit has no class is left out. Exit 3: `report launch-refused <unit>`, no signal, and the next line. ⚖ The lane then dispatches nothing more in this pass. The alternative is the old member's sentence "walks to the next unit in the lane", which needs the walk to print its losers; it lost because the item-session holds take a running session's unit out before the walk, so exit 3 is a true race (no dispatch sample with exit 3 in Prometheus in the 7 d to 2026-12-23).
- ⚖ Any other exit: `report launch-failed <unit> exit=<n>`, no further launch, no ring, and the entry exits with that code. The alternative goes on with the next line, which repeats a broken launch once per lane.
- Around the launches the entry calls `signals phase dispatch` before the first and `signals phase deterministic` after the last; without a launch it calls neither. ⚖ The alternative, no phase call, lets `AgentCoordinateScanWedged` count up to 180 s of each launch's wait as deterministic time. Unverified — expected to hold, no row.
- The ring is one `POST` to `<AGENT_LOOP_WEBHOOK>/coordinate` with `{"repo": "<name>", "stack": "<stack>", "loop_ns": "<ns>", "unit": "-", "source": "scan-pass"}`. ⚖ The alternative, one unit ring per unit left, is sent by the fast path to a full scan for every clause but `changes-requested`. A refused ring is one warning and changes no exit. Unverified — the warning is on standard error and no cell carries it.
- ⚖ It rings only when no launch of a `spawn` line exited other than 0. A `ring` line that stands beside `spawn` lines then follows at least one created pod, and a lane drains by one per pass. A held line withholds no ring. ⚖ When every `spawn` line of the run is held the ring is still made: the next pass finds the repo full, or its pods unreadable, before the walk, and prints no `ring` line for it. The alternative withholds it, and an `arbitrate` unit the escalation rang for then waits for another wake. A `ring` line with no `spawn` line is the escalation's (#4946): it labelled a pull request `agent/arbitrate`, that label takes the pull request out of the escalating clause, so the line is not printed for it again, and the ring brings its `arbitrate` unit. The alternative rings whatever the launches answered, which rings again on every pass while a launch is refused.
- ⚖ A cron-woken pass rings like an edge-woken one; the alternative, the old member's rule that a cron-woken scan never rings, leaves its leftovers to the next cron. Unverified — expected to hold, no row.
- The no-op re-runs of the pass are launched by [SCAN-DISPATCH-RERUN](#scan-dispatch-rerun) before the `spawn` lines.

- The island's launcher step is the entry `python -m scan_island.dispatch create --item "<item>" [--loop-ns <ns>] --manifest <file> [--main-repo <repo>]`. With `--main-repo` it also pushes the launcher's spin-up row after the wait ([SCAN-SIGNAL-DISPATCH](signals.md#scan-signal-dispatch)). It takes one item and a Pod manifest, a JSON object in `<file>`; it names the pod, runs the gate and creates the pod. ⚖ The manifest is an input of this entry; the alternative renders it inside the entry, as the old member does, and waits on the container's command, which no section of this page states.
- The pod's name is `coordinator-<repo>-<item key>`, from the item's `repo=` and `item=` tokens, with every character outside `a-z0-9-` replaced by `-` in each (`coordinator-session.sh:265`). The namespace is the `--loop-ns` value, and `agent-coordinator` without it (`:222`). An item with no `repo=` token or no `item=` token is refused: exit 2, one line on stderr that starts `scan-island: dispatch: item refused`, nothing on stdout, no `kubectl` call (`:261-262`).
- The gate reads the namespace's session pods once, `kubectl -n <ns> get pods -l app=agent-coordinator -o json`, and takes the item of that list whose `metadata.name` is the pod's name as the same-key pod. With no such item the create proceeds. A same-key pod whose `status.phase` is `Succeeded` or `Failed` is reaped first, with `kubectl -n <ns> delete pod <pod> --ignore-not-found`; ⚖ a delete that fails prints nothing and does not stop the create (`:609-611`) — the alternative stops on a failed delete, as the failed pod read below does; it lost because the create is the test: a pod the delete left in place fails the create, which exits 3. A same-key pod in any other phase is live: no write is issued, the one line on stderr starts `PREFLIGHT REFUSED` and names the pod and its phase, nothing is printed on stdout, and the exit is 3 (`:613-615`).
- The create is `kubectl -n <ns> create -f -`, given on standard input the manifest with `metadata.name` set to the pod's name. `apply` is never issued. When the create succeeds, stdout is the one line `created <ns>/<pod>` and the exit is 0; stderr is empty unless the wait below fails or the spin-up push is refused ([SCAN-SIGNAL-DISPATCH](signals.md#scan-signal-dispatch)). When it fails, the first line on stderr starts `PREFLIGHT REFUSED (atomic)`, the error text `kubectl` printed follows it, nothing is printed on stdout and the exit is 3: ⚖ a create that fails, for whatever reason, reads as a lost race (`:660-661`). The alternative exits 3 only when the create answers that the pod already exists and gives any other create failure another non-zero exit, which ends the scan pass; it lost because no world holds the text `kubectl` prints for either answer, so the entry reads the exit status only. The comparison of #3890 rules it again.
- ⚖ When the pod read fails, or its answer is not a JSON object with an `items` list, no write is issued, the one line on stderr starts `scan-island: dispatch: session-pod read failed`, nothing is printed on stdout and the exit is 4 — a non-zero exit other than 3, so by the first paragraph's rule the scan flushes the class rows and ends the pass with that code. The alternative is the old member's: a failed read reads as no same-key pod and the create proceeds (`:607`), the create still being the test.
- After a create that succeeds, the entry waits for the pod to be Ready with `kubectl -n <ns> wait --for=condition=Ready pod/<pod> --timeout=180s` and returns when the wait has answered — with `--main-repo`, after the spin-up push that follows it (at most the push's 5 s bound); it issues no wait after a refusal, a failed read or a failed create. ⚖ A wait that fails — the pod not Ready within 180 s, or the call failing — changes neither stdout nor the exit: stdout is still `created <ns>/<pod>`, the exit is 0, and one line on stderr starts `scan-island: dispatch: pod not Ready` and names the pod. Nothing the wait prints, on stdout or on stderr, is passed on — unverified, no row: the world's wait prints nothing. The alternative exits non-zero, which by the first paragraph's rule ends the scan pass; it lost because the pod exists and holds its key, so one slow schedule or image pull would stop every other lane of the pass for an item already dispatched. ⚖ The bound is 180 s, the live launcher's (`coordinator-session.sh:804`), so the switch-over changes no timing; the alternative, no bound, holds the scan's mutex across a pod that is never scheduled. 🚧 WIP → #3890 — no row yet: `--loop-ns` absent (the world holds no read of namespace `agent-coordinator`); a same-key pod whose `status.phase` is empty, which is live; a repo or item key that holds a character outside `a-z0-9-`; a manifest file that is absent or does not hold a JSON object (exit 2, one line on stderr that starts `scan-island: dispatch: manifest refused`, no `kubectl` call — unverified); a delete and a create that both fail (exit 3 — unverified); a pod read whose answer is JSON but not an object, or an object with no `items` list (exit 4, as the sentence above states — unproven); the `kubectl` error text after the `PREFLIGHT REFUSED (atomic)` line (the fake prints what a case's fault gives it, no recorded text); an item that is refused and a manifest that is refused in one call (the item is checked first and its line is the one printed — unverified); a manifest whose `metadata.labels` lacks `app=agent-coordinator` (the entry passes the manifest through unchanged, and the gate's read never lists the pod it makes — unproven; rendering the manifest is #3890's).

#### What does the launcher do with a same-key pod?

Legend: every row calls `create --item "<item>" --loop-ns platform-agents --manifest <file>`, the file holding `{"apiVersion": "v1", "kind": "Pod", "metadata": {"labels": {"app": "agent-coordinator"}}, "spec": {}}`. `same-key pod` is the item of the recorded list that carries the pod's name: `none` — the list holds no pod named `coordinator-homelab-issue-4242`; `as recorded` — `coordinator-homelab-issue-3296` is recorded `Succeeded` and `coordinator-homelab-pr-3911` is recorded `Running`; `as recorded, its phase <P>` — that pod with its `status.phase` set to `<P>`; `not read` — the entry stops before the read. `writes?` lists, in call order, the writes the entry issued: `delete <pod>` is `kubectl -n platform-agents delete pod <pod> --ignore-not-found`, `create <pod>` is `kubectl -n platform-agents create -f -` given the manifest with `metadata.name` `<pod>`; `none` means no write call. The wait for Ready (the table below) is not a write and is not listed. `stderr starts?` is the start of the first line on stderr, and `—` there means stderr is empty; on the two `PREFLIGHT REFUSED` rows of a live pod the line also names the pod and its phase. `—` in `fault` means no fault; in `same-key pod`, that the read gives no answer. On exit 0 stdout is the one line `created platform-agents/<pod>`; on any other exit stdout is empty.

| description | world | item | same-key pod | fault | writes? | stderr starts? | exit? |
|---|---|---|---|---|---|---|---|
| no-holder | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | — | create `coordinator-homelab-issue-4242` | — | 0 |
| terminal-holder-is-reaped | kube-sessions | `repo=homelab item=issue-3296 clause=queued-dispatch class=fix` | as recorded | — | delete `coordinator-homelab-issue-3296`, create `coordinator-homelab-issue-3296` | — | 0 |
| failed-holder-is-reaped | kube-sessions | `repo=homelab item=issue-3296 clause=queued-dispatch class=fix` | as recorded, its phase `Failed` | — | delete `coordinator-homelab-issue-3296`, create `coordinator-homelab-issue-3296` | — | 0 |
| session-atomic-gate | kube-sessions | `repo=homelab item=pr-3911 clause=changes-requested` | as recorded | — | none | `PREFLIGHT REFUSED` | 3 |
| pending-holder-is-live | kube-sessions | `repo=homelab item=pr-3911 clause=changes-requested` | as recorded, its phase `Pending` | — | none | `PREFLIGHT REFUSED` | 3 |
| create-loses-the-race ⚖ | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | the create fails | create `coordinator-homelab-issue-4242` | `PREFLIGHT REFUSED (atomic)` | 3 |
| reap-failure-does-not-stop-the-create ⚖ | kube-sessions | `repo=homelab item=issue-3296 clause=queued-dispatch class=fix` | as recorded | the delete fails | delete `coordinator-homelab-issue-3296`, create `coordinator-homelab-issue-3296` | — | 0 |
| session-pod-read-fails ⚖ | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | — | the pod read fails | none | `scan-island: dispatch: session-pod read failed` | 4 |
| session-pod-read-not-json ⚖ | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | — | the pod read answers a body that is not JSON | none | `scan-island: dispatch: session-pod read failed` | 4 |
| item-without-a-repo | kube-sessions | `item=issue-4242 clause=queued-dispatch class=fix` | not read | — | none | `scan-island: dispatch: item refused` | 2 |
| item-without-an-item-key | kube-sessions | `repo=homelab clause=queued-dispatch class=fix` | not read | — | none | `scan-island: dispatch: item refused` | 2 |

#### Does the launcher wait for the pod to be Ready?

Legend: every row calls `create` as in the table above, with the same manifest, and `same-key pod` and `fault` read as there; `the wait fails` is the wait call failing. `wait?` is `wait <pod>` when the entry issued `kubectl -n platform-agents wait --for=condition=Ready pod/<pod> --timeout=180s` after its create, and `none` when it issued no wait. `stdout?` is the whole of stdout, and `—` there means stdout is empty. `stderr starts?` is the start of the first line on stderr, and `—` there means stderr is empty.

| description | world | item | same-key pod | fault | wait? | stdout? | stderr starts? | exit? |
|---|---|---|---|---|---|---|---|---|
| ready | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | — | wait `coordinator-homelab-issue-4242` | `created platform-agents/coordinator-homelab-issue-4242` | — | 0 |
| reaped-holder-is-waited-for | kube-sessions | `repo=homelab item=issue-3296 clause=queued-dispatch class=fix` | as recorded | — | wait `coordinator-homelab-issue-3296` | `created platform-agents/coordinator-homelab-issue-3296` | — | 0 |
| not-ready-in-time ⚖ | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | the wait fails | wait `coordinator-homelab-issue-4242` | `created platform-agents/coordinator-homelab-issue-4242` | `scan-island: dispatch: pod not Ready` | 0 |
| live-holder-is-not-waited-for | kube-sessions | `repo=homelab item=pr-3911 clause=changes-requested` | as recorded | — | none | — | `PREFLIGHT REFUSED` | 3 |
| lost-race-is-not-waited-for | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | the create fails | none | — | `PREFLIGHT REFUSED (atomic)` | 3 |
| failed-read-is-not-waited-for | kube-sessions | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | — | the pod read fails | none | — | `scan-island: dispatch: session-pod read failed` | 4 |

#### What does the launch of a pass do?

Legend: every row runs the entry with `--stack platform`, the platform stack's four repositories, `--main-repo homelab`, `--loop-ns platform-agents`, and the row's lines on standard input. `B` is `spawn queued-dispatch\|homelab\|issue-3887\|build goal/x`; `C` is `spawn merged-closeout\|homelab\|issue-3448 master`; `D` is `spawn queued-dispatch\|homelab\|issue-3885\|build master`; `R` is `ring teststuffstash/homelab`. `launcher exits` gives the exit of each launcher call in order. `item?` names the `--item` value of each launcher call. `signal calls?` counts the dispatch signal calls; each is made after its launch and carries `--scan-start`. `lines?` is standard output; a warning is one line on standard error. `REPO_MAX_WIP` is empty. The recorded footprints of #3887 and #3885 do not overlap. `harvest prints` is the harvest process's standard output: `the line unchanged` is the `unit` line it was fed, and `—` means it is not called, no line of the row being of a harvested clause. In `launcher exits`, `none made` means no launcher call.

| description | world | pass output | harvest prints | launcher exits | item? | signal calls? | rings? | lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| created-stamped | stand-in | B | — | 0 | `repo=homelab item=issue-3887 clause=queued-dispatch class=build` | one: `--clause queued-dispatch --unit build --base goal/x` | none | none | 0 |
| ⚖ refused-goes-on | stand-in | C, B | the line unchanged | 3, 0 | `repo=homelab item=issue-3448 clause=merged-closeout`; `repo=homelab item=issue-3887 clause=queued-dispatch class=build` | one, for B | none | `report launch-refused merged-closeout\|homelab\|issue-3448` | 0 |
| ⚖ failed-stops | stand-in | C, B, R | the line unchanged | 4 | `repo=homelab item=issue-3448 clause=merged-closeout` | none | none | `report launch-failed merged-closeout\|homelab\|issue-3448 exit=4` | 4 |
| second-launch-marked | stand-in | B, D | — | 0, 0 | `repo=homelab item=issue-3887 clause=queued-dispatch class=build`; `repo=homelab item=issue-3885 clause=queued-dispatch class=build` | two: the first without `--mark`, the second with `--mark` at the second of the first | none | none | 0 |
| ⚖ harvest-tokens-passed | stand-in | C | `unit merged-closeout\|homelab\|issue-3448 master goal=3118 bucket=3127 harvest=store` | 0 | `repo=homelab item=issue-3448 clause=merged-closeout goal=3118 bucket=3127 harvest=store` | one | none | none | 0 |
| bump-class-passed | stand-in | `spawn unarmed-major\|homelab\|pr-3147 master bump-class=automerge` | — | 0 | `repo=homelab item=pr-3147 clause=unarmed-major bump-class=automerge` | one | none | none | 0 |
| work-branch-passed | stand-in | `spawn c4c5-redispatch\|homelab\|issue-3887\|build goal/x work-branch=fix/issue-3887-a` | — | 0 | `repo=homelab item=issue-3887 clause=c4c5-redispatch class=build work-branch=fix/issue-3887-a` | one | none | none | 0 |
| ⚖ assembly-token-dropped | stand-in | `spawn goal-checkpoint\|homelab\|issue-3118 goal/3118-go-headroom assembly=pr-3270` | `unit goal-checkpoint\|homelab\|issue-3118 goal/3118-go-headroom goal=3118 bucket=3127` | 0 | `repo=homelab item=issue-3118 clause=goal-checkpoint goal=3118 bucket=3127` | one | none | none | 0 |
| ⚖ created-rings | stand-in | B, R | — | 0 | as `created-stamped` | one | one, the body the ring bullet gives | none | 0 |
| ⚖ refused-no-ring | stand-in | B, R | — | 3 | as `created-stamped` | none | none | `report launch-refused queued-dispatch\|homelab\|issue-3887\|build` | 0 |
| ⚖ ring-without-spawn | stand-in | R | — | none made | none | none | one | none | 0 |
| ⚖ ring-refused | stand-in | B, R; the doorbell answers 500 | — | 0 | as `created-stamped` | one | one | none | 0 |
| other-lines-through | stand-in | `hold transient wip-ceiling teststuffstash/homelab#3887 live=10 ceiling=10` | — | none made | none | none | none | that line | 0 |

#### Which units of a pass are launched, and with what limit?

Legend: every row runs the entry as in the table above. `E` is `spawn queued-dispatch\|homelab\|issue-3885\|build goal/a`; `F` is `spawn queued-dispatch\|homelab\|issue-3882\|build goal/b`; `G` is `spawn queued-dispatch\|homelab\|issue-3883\|build goal/c`; `K` is `G` with the class `goal`; `J` is `spawn queued-dispatch\|homelab\|issue-4242\|build goal/e`; `L` is `spawn queued-dispatch\|homelab\|issue-3886\|build goal/f`; `H` is `spawn c4c5-redispatch\|homelab\|issue-3887\|build goal/d`; `P` is `spawn merge-conflict\|homelab\|pr-3901 goal/h`; `N` is `report changes-requested-noop-rerun teststuffstash/homelab#3147 round=2`; `R` is `ring teststuffstash/homelab`. In the recorded lists the source issue of pull request #3901 is #3881, and #3147 names none; #3881, #3882 and #3883 all name `islands/scan/specs/review-reflex.md`; #3886 and #3887 both name `islands/scan/specs/scan-decision.md`; no other two of #3881, #3882, #3883, #3885, #3886 and #3887 that stand in one row overlap; #4242 is not listed. `REPO_MAX_WIP` is the variable's value; `—` means it is empty, so the ceiling is 10. `fault` names what fails, `—` nothing; `the comparison` is `SCAN_FOOTPRINT_SH` set to a path that holds no file. `launcher exits` reads as above. `launches?` gives each launcher call in order, the `item=` of its `--item` and its `--wip`. `lines?` is standard output, the line `N` itself, which is printed through, left out. `rings?` is the number of doorbell calls. Every row exits 0.

| description | world | pass output | `REPO_MAX_WIP` | fault | launcher exits | launches? | rings? | lines? |
|---|---|---|---|---|---|---|---|---|
| all-start ⚖ | stand-in + kube-workers + issue-board | E, F | — | — | 0, 0 | `issue-3885` at 4; `issue-3882` at 4 | none | none |
| overlap-held ⚖ | stand-in + kube-workers + issue-board | E, F, G | — | — | 0, 0 | `issue-3885` at 4; `issue-3882` at 4 | none | `report launch-held queued-dispatch\|homelab\|issue-3883\|build overlaps=issue-3882` |
| redispatch-holds-an-overlap ⚖ | stand-in + kube-workers + issue-board | E, L, H | — | — | 0, 0 | `issue-3885` at 4; `issue-3887` at 4 | none | `report launch-held queued-dispatch\|homelab\|issue-3886\|build overlaps=issue-3887` |
| fix-round-holds-an-overlap ⚖ | stand-in + kube-workers + issue-board | F, P | — | — | 0 | `pr-3901` at 3 | none | `report launch-held queued-dispatch\|homelab\|issue-3882\|build overlaps=issue-3881` |
| goal-class-not-tested | stand-in + kube-workers + issue-board | F, K | — | — | 0, 0 | `issue-3882` at 4; `issue-3883` at 4 | none | none |
| unlisted-issue-overlaps ⚖ | stand-in + kube-workers + issue-board | E, J | — | — | 0 | `issue-3885` at 3 | none | `report launch-held queued-dispatch\|homelab\|issue-4242\|build overlaps=issue-3885` |
| list-unreadable ⚖ | stand-in + kube-workers + issue-board | E, F | — | the open issue list read | 0 | `issue-3885` at 3 | none | `report launch-held queued-dispatch\|homelab\|issue-3882\|build overlaps=issue-3885` |
| comparison-fails ⚖ | stand-in + kube-workers + issue-board | E, F, H | — | the comparison | 0 | `issue-3887` at 3 | none | `report launch-held queued-dispatch\|homelab\|issue-3885\|build overlaps=issue-3887`, `report launch-held queued-dispatch\|homelab\|issue-3882\|build overlaps=issue-3887` |
| no-room ⚖ | stand-in + kube-workers + issue-board | E, F | `3` | — | 0 | `issue-3885` at 3 | none | `report launch-held queued-dispatch\|homelab\|issue-3882\|build live=2 ahead=1 ceiling=3` |
| work-in-flight-first ⚖ | stand-in + kube-workers + issue-board | E, H | `3` | — | 0 | `issue-3887` at 3 | none | `report launch-held queued-dispatch\|homelab\|issue-3885\|build live=2 ahead=1 ceiling=3` |
| work-in-flight-not-held ⚖ | stand-in + kube-workers + issue-board | H | `2` | — | 0 | `issue-3887` at 2 | none | none |
| pods-unreadable ⚖ | stand-in + kube-workers + issue-board | E, H | — | the worker pod read | 0 | `issue-3887` at 1 | none | `report launch-held queued-dispatch\|homelab\|issue-3885\|build live=unreadable` |
| refused-keeps-its-footprint ⚖ | stand-in + kube-workers + issue-board | F, G | — | — | 3 | `issue-3882` at 3 | none | `report launch-held queued-dispatch\|homelab\|issue-3883\|build overlaps=issue-3882`, `report launch-refused queued-dispatch\|homelab\|issue-3882\|build` |
| re-run-counts ⚖ | stand-in + kube-workers + issue-board + pr-board | N, E | — | — | 0, 0 | `pr-3147` at 4; `issue-3885` at 4 | none | none |
| held-beside-a-launch-rings | stand-in + kube-workers + issue-board | F, G, R | — | — | 0 | `issue-3882` at 3 | one | `report launch-held queued-dispatch\|homelab\|issue-3883\|build overlaps=issue-3882` |
| all-held-still-rings ⚖ | stand-in + kube-workers + issue-board | E, R | `2` | — | none made | none | one | `report launch-held queued-dispatch\|homelab\|issue-3885\|build live=2 ahead=0 ceiling=2` |

#### What does the scan do with the launcher's exit? (the old member's, replay worlds, not re-sourced)

| description | world | exit | expect? |
|---|---|---|---|
| fu146-dispatch-loop-scan | fu146-dispatch-loop-scan | 3 | report line, next unit tried, scan exits 0 when none left |
| fu146-dispatch-loop-exit1 | fu146-dispatch-loop-exit1 | 1 | the scan exits 1 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-DISPATCH-ATOMIC.md"

</details>

### SCAN-DISPATCH-ADMISSION

The item session's LLM is admitted by the gateway: on a stack that `GW_SESSIONS_STACKS` (`agents/gateway-admit.sh`)
lists — `platform`, `oracle`, `circles`, `sleep` and `idp`, all five today — a headless item session calls `gw_admit --stack <stack> --role coordinator --task <pod> --tier <heavy|""> --harness
claude` in-pod (the `coordinator-gateway-session` block, `coordinator-session.sh:374-440`) and
runs claude on the env the gateway returned; a `defer` ends the tick with exit 0, no claude run and no doorbell;
a refusal before any request or a fail-closed answer (an HTTP 503 among them) ends the tick the same way, with one line
that names the reason. The pod's projected token is pod-bound, so the gateway
reaps the session when the pod ends ([GW-SESSIONS-LIVENESS](../../../gateway/specs/endpoints/sessions.md#gw-sessions-liveness)).
The tier follows the unit's clause: `goal-decompose` and `goal-checkpoint` ask `--tier heavy`, every
other clause passes `""`. A missing caller token is a refusal before any request, so the tick waits
like after any other refusal. A `--launch` pod ([SCAN-DISPATCH-RERUN](#scan-dispatch-rerun))
makes no admission: it runs no LLM.

A coordinator session of a stack that `GW_SESSIONS_STACKS` does not list — none today — is refused by the launcher before a pod exists, unless it is a `--launch` pod: one line on stderr that starts `PREFLIGHT REFUSED:` and exit 2, no admission and no LLM (the old member: `agents/coordinator-session.sh`, homelab#5539; unverified, no row — the replay case is `coordinator-route-skip/scan-item-outside`).

⚑ gap (2026-11-30, PR #3968 → work #3890): the old script's scan itself probes `subscription-latch.sh --pick-rail` before each spawn (`coordinator_rail`),
  ends the pass when both rails are latched, and **defers a `goal-decompose`/`goal-checkpoint` unit
  rather than dispatch it on the Go rail** (`goal_lane_clause`, ⚖ — the class pins a specific
  subscription model). In the redrawn contract this is the gateway's `defer` with
  `retry_after_s`; the scan keeps no rail knowledge. The scan of a stack on `SCAN_ISLAND_STACKS` ([switch-over.md](switch-over.md#scan-switch-select)) is there already: it probes no rail and defers no unit for one, and the gateway's answer decides in the item session. Until then, the old script's scan, which every other stack runs: with the subscription clear it dispatches a unit on the stack's `coordinatorModel`; with Anthropic latched and the Go rail clear, it defers a `goal-decompose` or `goal-checkpoint` unit of a stack other than `platform` — no dispatch, and the unit's [item class](glossary.md#item-class) is written `deferred-capacity` — and dispatches a unit of any other clause with the Go model id. On the `platform` stack, whose item session the gateway admits, it dispatches such a goal unit on the stack's `coordinatorModel` (fixture: `coordinator-pick-rail/go-goal-lane-gateway`; no row yet → #3890).

**World:** for `#### What does the item session do with the gateway's answer?`, the replay family `coordinator-gateway-session` (`agents/replay/fixtures/coordinator-gateway-session/`, table mode): its rows name no world (`—`), and each row's state is its `gateway / latch` cell, a constructed gateway answer. Of the family's cases seven have a row here; among those with none are `unreachable-wait` and `interactive` (#3890). For `#### Which rail does the scan pick before a spawn?`, the replay family `coordinator-pick-rail`: each row's case is named by its `world` cell (`coordinator-pick-rail/<case>`), and the latch answers what the row's `latch` cell states, from a stub. The family holds five cases and four have a row here; `go-goal-lane-gateway` (the `platform` stack's goal units on a Go pick) has no row yet (#3890). The `go` case passes no clause (its bridge calls `rail_model`, which reads none) and the `go-goal-lane` case places no stack (`goal_lane_clause` reads none), so the `go` row's clause condition and the `go-goal-lane ⚖` row's stack condition are unverified; the stack-dependent path is `go-goal-lane-gateway`'s (#3890). The old member runs in both (`agents/coordinator-session.sh`, `agents/coordinator-scan.sh`).

#### What does the item session do with the gateway's answer?

| description | world | gateway / latch | expect? |
|---|---|---|---|
| dispatch | — | stack `platform`, `dispatch` | dispatch (claude on the returned env) |
| goal-heavy-tier | — | stack `platform`, `dispatch`, clause `goal-decompose` | goal-heavy-tier (asks `tier: heavy`) |
| defer | — | stack `platform`, `defer` | defer (exit 0, no claude) |
| http-503-wait ⚖ | — | stack `platform`, HTTP 503 | http-503-wait (exit 0, no claude, no doorbell, one line naming the reason) |
| no-token-wait ⚖ | — | stack `platform`, no caller token mounted | no-token-wait (exit 0, no claude, no doorbell, one line naming the reason) |
| oracle-stack | — | stack `oracle`, `dispatch` | oracle-stack (claude on the returned env, the request naming the stack `oracle`) |
| launch-pod | — | `--launch` pod | launch-pod (no LLM, no admission) |

Legend: `—` in `world`: the row names no world. In `gateway / latch`, a stack is the session's stack, a backticked `dispatch` or `defer` the gateway's decision, `HTTP 503` its answer's status. Where an `expect?` cell has brackets, the words before them are the row's name again and what the session does is in the brackets; a cell with no brackets states what the session does.

#### Which rail does the scan pick before a spawn? (⚑ self-routing, leaves with the gateway defer)

| description | world | latch | expect? |
|---|---|---|---|
| anthropic | coordinator-pick-rail/anthropic | subscription clear | dispatch, stack's coordinatorModel |
| go | coordinator-pick-rail/go | Anthropic latched, Go clear, unit of any clause other than `goal-decompose`/`goal-checkpoint` | dispatch with the Go model id |
| go-goal-lane ⚖ | coordinator-pick-rail/go-goal-lane | Anthropic latched, Go clear, unit `goal-decompose` of a stack other than `platform` | deferred-capacity, no dispatch |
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
re-run; a refusal is a report line, never a second unit; the island's entry that executes the units is the launch entry of [SCAN-DISPATCH-ATOMIC](#scan-dispatch-atomic). A no-op round whose directive's re-run is
already spent is not launched a second time: the scan emits the `arbitrate` unit instead.

**World:** for `#### When does a no-op round re-run without a session?`, the replay family `coordinator-launch-mode` (one case: the launcher given `--launch`) and the cases `arbitrate/no-op-after-directive-cr-first` and `arbitrate/no-op-after-directive-cr-rerun-spent` of the replay family `arbitrate` ([worlds/README.md](worlds/README.md#family-worlds-fixture-local-worldsname-named-in-rowspsv)), the old member running in each; [`kube-workers`](worlds/README.md#recorded-kube-worlds) for `#### Which item does a no-op re-run carry?`; none for `#### What does the scan hand a no-op re-run?` — the `launch` entry makes no read; [`pr-board`](worlds/README.md) for `#### What does a no-op re-run launch?` — its pull, comments and issue reads and its `agent-summary` comment writes, with the launcher a stand-in process.

- The scan builds the call of a `noop-rerun` unit from two entries of the island. The `--item` comes from the entry `python -m scan_island.dispatch argv` given the three-field unit `noop-rerun|<repo>|<key>`, with the stack arguments of [SCAN-DISPATCH-ITEM](#scan-dispatch-item), in the launch of a pass its `--wip` ([SCAN-DISPATCH-ATOMIC](#scan-dispatch-atomic)), and no other flag; it exits 0, and the `--item` of the argv it prints is `repo=<repo> item=<key> clause=noop-rerun`. The `--launch` comes from the entry `python -m scan_island.dispatch launch --repo <repo> --task <key> --round <round> --work-branch <branch> --class <class>`, and the scan appends what that entry prints to the argv. ⚖ The launch line is its own entry; the alternative builds it inside `argv` from a further flag `--round`, and lost because a `noop-rerun` unit would then carry its class and its work branch by rules other than the ones `argv` holds for every other clause.
- On exit 0 the `launch` entry prints one JSON array of two strings: `--launch`, then the launch line `<repo> --task <key> --round <round> --work-branch <branch> --recipe /work/<repo>/.agents/<class>.yaml`, every value as given. stderr is empty.
- Exit 2, with one line on stderr that starts `scan-island: dispatch: launch refused`, nothing on stdout and no read made: a flag missing or given the empty text, a `--repo` or `--work-branch` that is not one token of the schema's `token` pattern (`^[A-Za-z0-9._/=-]+$`), a `--task` that is not `issue-<n>` or `pr-<n>`, a `--round` that is not digits, a `--class` outside the item schema's `class` enum (`fix`, `build`, `goal`, `research`). So every token of the launch line is shell-inert, or nothing is printed. ⚖ Every class of the enum is accepted; the recipe is read in the item's own repository, by the brief's mapping (`agents/coordinator/README.md`: "your dispatch unit carries `class=<c>` (from the issue's `task/*` label) → use `.agents/<c>.yaml` VERBATIM"). The alternative accepts only `fix` and `build`, the recipes homelab holds.

- ⚖ A `noop-rerun` line of the pass, of any clause, is launched before the `spawn` lines and takes no lane. Its key is `issue-<m>` when the pull request's body names a source issue, else `pr-<n>`; its class is that issue's `task/<c>` label, else `fix` (a source issue without the label is unverified — expected to hold, no row); its branch is the pull request's head ref. Exit 0 writes one `kind=noop-rerun` event on the pull request's `agent-summary` comment (updated when there is one, else created), which spends the re-run; any other exit is `report noop-rerun-refused <owner/repo>#<n>`, no event, and the entry goes on. The re-run gets no dispatch signal, as it is no lane's dispatch, and its exit withholds no ring. An event write that is refused is one warning; the next pass may then re-run once more. The order, the ring and the refused write are unverified — expected to hold, no row. The alternative leaves the line as a report; the pull request then gets no unit and no escalation from any entry, and stands still for good.
- ⚖ A read of the re-run that fails — the pull read, or the source issue read — is the same `noop-rerun-refused` line: no launch, no event, exit 0. Unverified — expected to hold, no row for the source issue read. The alternative, exit 4, withholds every launch of the pass for one re-run.

#### When does a no-op round re-run without a session?

| description | world | state | expect? |
|---|---|---|---|
| coordinator-launch-mode | coordinator-launch-mode | `--launch` with an inert argv | the pod runs `agent-session.sh <argv>`, no claude |
| no-op-after-directive-cr-first | arbitrate/no-op-after-directive-cr-first | first no-op after the directive | one `noop-rerun` unit |
| no-op-after-directive-cr-rerun-spent | arbitrate/no-op-after-directive-cr-rerun-spent | the `kind=noop-rerun` event already written | no second launch — the `arbitrate` unit instead |

#### Which item does a no-op re-run carry?

Legend: the row calls `python -m scan_island.dispatch argv --stack platform --repos "agent-runtime agent-coordinator homelab openrouter-operator" --main-repo homelab --unit "<unit>"` and no other flag, over the worker pods as recorded. `item?` is the `--item` value of the argv on stdout.

| description | world | unit | item? | exit? |
|---|---|---|---|---|
| noop-rerun-item | kube-workers | `noop-rerun\|homelab\|pr-4243` | `repo=homelab item=pr-4243 clause=noop-rerun` | 0 |

#### What does the scan hand a no-op re-run?

Legend: every row calls `python -m scan_island.dispatch launch` with the five flags; a column's cell is its flag's value, and `—` there means the flag is not given. `launch?` is the second string of the JSON array on stdout, and `—` there means nothing is printed on stdout. `stderr?` is the start of the one line on stderr, and `—` there means stderr is empty. `none` in `world`: the entry reads nothing.

| description | world | repo | task | round | work branch | class | launch? | stderr? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| noop-rerun-launch | none | `homelab` | `pr-4243` | `2` | `fix/issue-4242-x` | `fix` | `homelab --task pr-4243 --round 2 --work-branch fix/issue-4242-x --recipe /work/homelab/.agents/fix.yaml` | — | 0 |
| issue-key-build-recipe | none | `homelab` | `issue-4242` | `3` | `build/issue-4242-y` | `build` | `homelab --task issue-4242 --round 3 --work-branch build/issue-4242-y --recipe /work/homelab/.agents/build.yaml` | — | 0 |
| branch-with-whitespace | none | `homelab` | `issue-4242` | `2` | `fix/issue-4242-a b` | `fix` | — | `scan-island: dispatch: launch refused` | 2 |
| branch-with-a-glob | none | `homelab` | `issue-4242` | `2` | `fix/issue-4242-*` | `fix` | — | `scan-island: dispatch: launch refused` | 2 |
| branch-missing | none | `homelab` | `issue-4242` | `2` | — | `fix` | — | `scan-island: dispatch: launch refused` | 2 |
| round-not-digits | none | `homelab` | `issue-4242` | `two` | `fix/issue-4242-x` | `fix` | — | `scan-island: dispatch: launch refused` | 2 |
| round-missing | none | `homelab` | `issue-4242` | — | `fix/issue-4242-x` | `fix` | — | `scan-island: dispatch: launch refused` | 2 |
| task-without-a-kind | none | `homelab` | `4242` | `2` | `fix/issue-4242-x` | `fix` | — | `scan-island: dispatch: launch refused` | 2 |
| class-outside-the-enum | none | `homelab` | `issue-4242` | `2` | `fix/issue-4242-x` | `chore` | — | `scan-island: dispatch: launch refused` | 2 |
| repo-not-one-token | none | `home lab` | `issue-4242` | `2` | `fix/issue-4242-x` | `fix` | — | `scan-island: dispatch: launch refused` | 2 |

#### What does a no-op re-run launch?

Legend: every row gives the launch entry ([SCAN-DISPATCH-ATOMIC](#scan-dispatch-atomic)) the one line `report changes-requested-noop-rerun teststuffstash/homelab#<n> round=2`, with the stack arguments of the table there. `lines` is standard output. `launch?` is the `--launch` value of the launcher call: the branch is the pull request's recorded head ref, and #3491's recorded labels include `task/build`. The recorded head ref of #3147 is `spike/agent-loop-subcut`, of #3557 `build/3491-recorded-worlds`.

| description | world | pull request | launcher exits | item? | launch? | writes? | lines after the report line? | exit? |
|---|---|---|---|---|---|---|---|---|
| ⚖ rerun-by-pull-request | pr-board | #3147, no source issue | 0 | `repo=homelab item=pr-3147 clause=noop-rerun` | `homelab --task pr-3147 --round 2 --work-branch spike/agent-loop-subcut --recipe /work/homelab/.agents/fix.yaml` | one `kind=noop-rerun` event on #3147 | none | 0 |
| ⚖ rerun-by-source-issue | pr-board | #3557, source issue #3491 | 0 | `repo=homelab item=issue-3491 clause=noop-rerun` | `homelab --task issue-3491 --round 2 --work-branch build/3491-recorded-worlds --recipe /work/homelab/.agents/build.yaml` | one `kind=noop-rerun` event on #3557 | none | 0 |
| ⚖ rerun-refused | pr-board | #3147, no source issue | 3 | as `⚖ rerun-by-pull-request` | as `⚖ rerun-by-pull-request` | none | `report noop-rerun-refused teststuffstash/homelab#3147` | 0 |
| ⚖ rerun-unreadable | pr-board | #3147, its pull read fails | none made | none | none | none | `report noop-rerun-refused teststuffstash/homelab#3147` | 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-DISPATCH-RERUN.md"

</details>
