---
id: IF-LAUNCH-RUN
use-cases: [UC-1]
schema: launch-run.schema.json
---
# The launch run — one process is the launcher of a ride

*Did the ride run, and if not, what should the caller do?* A caller starts one process with the launcher's argv and reads its exit code. How a dispatch comes to its pod is [dispatch-run.md](dispatch-run.md), how a ride is followed to its end is [follow-run.md](follow-run.md); this page says how the two are joined, what the launcher supplies by itself, and with which code it ends.

## Interface — the machine half

| requirement | schema path | command | answer |
|---|---|---|---|
| [LAUNCH-DISPATCH-WHOLE](#launch-dispatch-whole) | `arguments`, `supplied`, `exit` | `python3 -m launch.launch_run --checkout <dir> -- <launcher argv…>` | its exit code; the ride's log on stdout, the launcher's lines on stderr |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-DISPATCH-WHOLE](#launch-dispatch-whole) | the launch | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/launch_run/`, passing locally against `islands/launch/src/launch/launch_run.py`, those of "With both runs" with the island's own two runs and a stand-in `gh`, `kubectl`, gateway, Pushgateway and doorbell, the others with stand-ins for the two runs; nothing published; no case reaches a cluster; the live launcher starts it for every ride that [LAUNCH-SWITCH-RIDE-SELECT](launcher-switch.md#launch-switch-ride-select) gives the island) |

### LAUNCH-DISPATCH-WHOLE

**What it does.** The launch run starts the dispatch run ([LAUNCH-DISPATCH-RUN](dispatch-run.md#launch-dispatch-run)) with the launcher's argv. When that ends as `created`, it starts the follow run ([LAUNCH-OUTCOME-FOLLOW](follow-run.md#launch-outcome-follow)) with what the dispatch run left: its records `BIND`, `SESSION`, `GATEWAY`, `RAIL`, `HARNESS`, `CREATED` and `GATES` are the options of the same names, `--stacks` is `agents/stacks.json` of the checkout, and the argv is the same one. ⚖ Each of the two runs is a process of its own, started by its command. Not taken: calling their code in this process — each decides by itself what it gives back when it is told to stop, and a fault of one would end the process that has to answer for it.

⚖ **It makes no read and no write of its own**: no call of `gh` or `kubectl`, no request to the gateway. Not taken: a second look at the pod or the session here, which would answer beside the run whose requirement decides it.

**What the launcher supplies.** The two runs get the environment the launch run has, changed in three places, and the argv changed in one. A value that is the empty text counts as not set.
- ⚖ `GROUND_RULES_FILE`, when it is not set, is `agents/ground-rules.md` of the checkout. Not taken: leaving it unset, under which every card says its ground rules are missing.
- ⚖ `AGENT_BASE_IMAGE` and `AGENT_DIND_IMAGE` are the values that `argocd/components/agent-images/images.env` of the checkout gives them, whatever the environment says. The file is read as text: a line `<NAME>=<value>` gives a value, any other line is passed over, and of two lines for one name the last counts. A name the file does not give, and a file that is not there, leave the environment's value. Not taken: the environment first — a launcher pod that lives longer than a pin would start rides on the old image; running the file as a shell script, which would run whatever it holds. A ride on another image sets `HARNESS_IMAGE` ([LAUNCH-MANIFEST-WHOLE](pod-manifest.md#launch-manifest-whole)).
- `AGENT_GATEWAY_ATTEMPT` is set on a round that is run again, and only then (below).
- ⚖ A ride of the repo `circles` whose argv passes no `--context-repo` gets two at the end of its argv, `https://github.com/teststuffstash/circles-iac.git` and `https://github.com/teststuffstash/homelab.git`, in this order. One that passes any gets none added. Not taken: the two in the dispatch run, which rides what it is told; and a field of the claim, which is a change of the platform's API for one repo.

**The round again.** When the follow run answers `AGAIN`, the launch run starts over with the dispatch run: the same argv, and `AGENT_GATEWAY_ATTEMPT` set to the number `AGAIN` gave. It ends as that last attempt ends. How often a round may be tried is the follow run's to say ([LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway)); the launch run counts nothing. Each attempt goes through its own pre-flight, so an attempt can be refused where the one before was not.

**The exit code** is that of [LAUNCH-DISPATCH-EXIT](dispatch.md#launch-dispatch-exit) wherever a run gave a verdict. For what is no verdict this page adds to that vocabulary: 1 and 0 for a run that broke, 143 and 130 for a stop.
- The dispatch run ended as `refused` or `deferred`: the code of its `EXIT`.
- The follow run ended as `ended` without `AGAIN`, or as `left`: 0, the ride ran.
- ⚖ The dispatch run left no answer, or one without its last record: 1, with the line `launch: the dispatch run ended without an answer — no ride is followed`. The run has given back what it took, so the next pass may try again, which is what 1 tells a caller. Not taken: 3, a refusal about the cluster, under which a caller looks for a fault that is the launcher's.
- ⚖ The follow run left no answer, or one without its last record: 0, with the line `launch: the follow run ended without an answer — the ride goes on without its launcher`. A pod was made, and 0 is what the caller of a ride that was left gets. Its session ends with the gateway's reaper once the pod has ended ([GW-SESSIONS-LIVENESS](../../../gateway/specs/endpoints/sessions.md#gw-sessions-liveness)). Not taken: 1, under which the caller starts a second ride of a round that is riding.
- ⚖ The launch run was told to stop: 143 on `SIGTERM`, 130 on `SIGINT`, whatever a run answered. Not taken: 0 for a ride that goes on — the caller that stopped its launcher has not seen the ride end. ⚖ A launch run that was told to stop says neither of the two lines about a run that ended without an answer. Not taken: the lines there too — a run that was stopped leaves no answer by its own rule, and nothing is broken.

**Being told to stop.** On `SIGTERM` or `SIGINT` the launch run sends the same signal to the run that is going, waits for it to end, and starts nothing more. Each run decides by its own requirement what becomes of the ride. A dispatch run gives back its session and its ConfigMap; once it has sent its pod's create it reads the pod first, and leaves the session of a live one with a line of its own. The follow run leaves the ride alone. Neither leaves an answer file. ⚖ The signal can also come in the moment after the dispatch run has settled its answer: then `created` stands in the file all the same. The launch run starts no follow run, and says `→ session <id> left to its ride — the launcher was told to stop before it followed the pod`. Not taken: starting the follow run only to stop it, for the one read that finds a pod a few seconds old. A second signal changes nothing (unverified — no row).

**What it prints.** After the dispatch run has ended, its `LINE` records go to the launch run's stderr, one line each, in their order, before any line of the launch run's own; what that run itself wrote to its stderr goes there too. The follow run's stdout and stderr are the launch run's own, so a ride's log and its lines appear while the ride goes on. ⚖ Not taken: lines sent out while the dispatch run is still going — it answers in seconds, and its records are complete or not there. The files the two runs answer in are the launch run's to make and to remove, however it ends; no other user of the machine can read them.

**How the command is used.** `--checkout` is the root of the platform's checkout, as [LAUNCH-DISPATCH-RUN](dispatch-run.md#launch-dispatch-run) takes it. A command line without `--checkout <dir>` and `--` ends with 2 and a usage line, and starts nothing. A launcher argv the parse refuses is the dispatch run's refusal, not this run's.

**What the two runs answer in the rows below**, in the words of their own requirements. A dispatch run leaves the records `LINE`, one for each line, then on `created` `BIND`, `SESSION`, `GATEWAY`, `HARNESS`, `RAIL`, `CREATED` and `GATES`, on `refused` and `deferred` `EXIT`, and last `OUTCOME`. A follow run leaves `CLASS`, maybe `AGAIN`, and last `OUTCOME`. Either leaves no file when it ended on a fault, or was told to stop before its answer was settled; a dispatch run whose answer was settled leaves it. A dispatch whose gateway answers `defer` is deferred with exit 1. With the gateway's `dispatch` and a create that succeeds it ends as `created`; a pod of the ride's name that has `Succeeded` is removed first. A tasked ride whose log ends in a stats line with `exit_status: clean`, in a pod that `Succeeded`, ends without `AGAIN`; one with `exit_status: harness-death` and a strike the gateway counted answers `AGAIN` with the next attempt while its attempt is at most 2. Each of the two reports its class and then releases its session. A ride that is run again rings nobody; one that is not rings the doorbell once. That is a tasked ride; another is never run again and rings nobody.

Unverified — no row: that the follow run gets the seven records and `--stacks` as its options; what the dispatch run itself wrote to its stderr; that a ride's log appears while the ride goes on, and that the files are removed however the run ends (each has a case and no row); a second signal; that the files are private; an `images.env` with two lines for one name; a command line without `--checkout`; a stop that comes while neither run is going; a command ride, whose strike is not run again and which rings nobody ([LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway), [LAUNCH-OUTCOME-DOORBELL](outcome.md#launch-outcome-doorbell): it has a case and no row).

**World:** each row names its own. `launcher-vars` — the row's cells are its whole condition. `stack-platform` — the `platform` stack, with `homelab` among its repos, is the row the runs find in `stacks.json`; the gateway worlds beside it are the gateway's answers, the first to each admission, the second to each outcome in turn, and a release is answered 200.

#### How a launch ends

Legend: every row is `homelab --task issue-42 --round 2 --recipe .agents/fix.yaml`. `dispatch` and `follow` = what each run leaves, one after the other for each time it is started, joined by ` / `: `created`, `ended` and `left` = a whole answer with that `OUTCOME`; `refused 3` and `deferred 0` = with that `EXIT`; `again <n>` = `ended` with `AGAIN` = `<n>`; `nothing` = no answer file; `(stopped)` = the launch run is sent `SIGTERM` while that run is going, `(stopped late)` = it is sent when that run has settled its answer and has not ended yet, `(stopped by INT)` = it is sent `SIGINT`; `—` = the run is not started. A dispatch run that leaves an answer leaves the one line `x` in it, and on `created` the session `s-1`; a run that leaves `nothing` prints nothing either. `rc?` = the exit code. `stderr?` = every line on stderr, joined by ` + `.

| description | world | dispatch | follow | rc? | stderr? |
|---|---|---|---|---|---|
| a ride that ends | launcher-vars | created | ended | 0 | `x` |
| a ride its follow gave up on | launcher-vars | created | left | 0 | `x` |
| a refusal keeps its code | launcher-vars | refused 3 | — | 3 | `x` |
| a deferral keeps its code | launcher-vars | deferred 0 | — | 0 | `x` |
| a round that is run again | launcher-vars | created / created | again 2 / ended | 0 | `x` + `x` |
| a second attempt that is refused | launcher-vars | created / refused 1 | again 2 | 1 | `x` + `x` |
| a round run twice more | launcher-vars | created / created / created | again 2 / again 3 / ended | 0 | `x` + `x` + `x` |
| a dispatch that breaks ⚖ | launcher-vars | nothing | — | 1 | `launch: the dispatch run ended without an answer — no ride is followed` |
| a follow that breaks ⚖ | launcher-vars | created | nothing | 0 | `x` + `launch: the follow run ended without an answer — the ride goes on without its launcher` |
| a stop before the dispatch run answers ⚖ | launcher-vars | nothing (stopped) | — | 143 | none |
| a stop when the answer was settled ⚖ | launcher-vars | created (stopped late) | — | 143 | `x` + `→ session s-1 left to its ride — the launcher was told to stop before it followed the pod` |
| a stop while the ride goes on ⚖ | launcher-vars | created | nothing (stopped) | 143 | `x` |
| an interrupt ⚖ | launcher-vars | created | nothing (stopped by INT) | 130 | `x` |

#### What the two runs are given

Legend: every row's dispatch run answers `created` and its follow run `ended`, unless `case` says `again 2`: then the first follow run answers that and the second `ended`. `repo` = the launcher's first argument; the rest of the argv is `--task issue-42 --recipe .agents/fix.yaml` and what `case` adds. `case` = in what else the row differs (`—` = in nothing): variables of the launch run's environment, or the lines of `images.env` in the checkout `/c`. In the base case none of the variables this table names is set, and `images.env` has the two lines `AGENT_BASE_IMAGE=r/base:1` and `AGENT_DIND_IMAGE=r/dind:1`. `given?` = what both runs are started with, joined by `; `: `<NAME>=<value>` and `<NAME> unset`; `argv +` = what stands after the argv the launch run was given (`nothing` = the same argv); `attempts` = `AGENT_GATEWAY_ATTEMPT` in each round, joined by ` / `, the same for the round's dispatch run and its follow run. The first row states all five values; every other row states those its `case` or its `repo` bears on.

| description | world | repo | case | given? |
|---|---|---|---|---|
| what a launcher supplies by itself ⚖ | launcher-vars | homelab | — | `GROUND_RULES_FILE=/c/agents/ground-rules.md`; `AGENT_BASE_IMAGE=r/base:1`; `AGENT_DIND_IMAGE=r/dind:1`; argv + nothing; attempts unset |
| ground rules of the caller's own | launcher-vars | homelab | `GROUND_RULES_FILE=/g.md` | `GROUND_RULES_FILE=/g.md` |
| empty ground rules are not set ⚖ | launcher-vars | homelab | `GROUND_RULES_FILE=` | `GROUND_RULES_FILE=/c/agents/ground-rules.md` |
| a pin wins over the environment ⚖ | launcher-vars | homelab | `AGENT_BASE_IMAGE=r/base:0` | `AGENT_BASE_IMAGE=r/base:1` |
| a line that is no pin is passed over | launcher-vars | homelab | `images.env` is `# AGENT_BASE_IMAGE=r/base:2` and `AGENT_DIND_IMAGE=r/dind:1` | `AGENT_BASE_IMAGE` unset; `AGENT_DIND_IMAGE=r/dind:1` |
| no pin file leaves the environment ⚖ | launcher-vars | homelab | there is no `images.env`; `AGENT_BASE_IMAGE=r/base:0` | `AGENT_BASE_IMAGE=r/base:0`; `AGENT_DIND_IMAGE` unset |
| the context repos of circles ⚖ | launcher-vars | circles | — | argv + `--context-repo https://github.com/teststuffstash/circles-iac.git --context-repo https://github.com/teststuffstash/homelab.git` |
| context repos of the caller's own ⚖ | launcher-vars | circles | the argv has `--context-repo https://github.com/x/y.git` | argv + nothing |
| a second attempt says so | launcher-vars | homelab | again 2 | attempts unset / 2 |
| an attempt the caller gave is kept until the next | launcher-vars | homelab | `AGENT_GATEWAY_ATTEMPT=2`, and the first follow run answers `again 3` in place of `again 2` | attempts 2 / 3 |

#### With both runs

Legend: the island's own dispatch run and follow run, for the base case of LAUNCH-DISPATCH-RUN: `homelab --task issue-4300 --recipe .agents/fix.yaml`, an issue with the title `t`, the text `x`, no label, comment or parent, no pod, no open PR, a claim that declares nothing, and every create, patch and push succeeding. `log` = the stats line of each pod's log, one after the other, as its `exit_status`; each pod is `Succeeded` when its log ends (`—` = no pod is made). `rc?` = the exit code. `admissions?` = the `attempt` of each `POST /sessions`, in order (`1` = the request names none). `pods?` = how many pods were created. `outcomes?` = the class of each outcome sent, in order. `released?` = how many `DELETE`s of a session were sent. `rings?` = how often the doorbell was rung.

| description | world | log | rc? | admissions? | pods? | outcomes? | released? | rings? |
|---|---|---|---|---|---|---|---|---|
| a clean ride from argv to exit code | stack-platform · gw-dispatch-bound · gw-outcome-clean | clean | 0 | 1 | 1 | clean | 1 | 1 |
| a counted strike, then a clean second attempt | stack-platform · gw-dispatch-bound · gw-outcome-strike · gw-outcome-clean | harness-death / clean | 0 | 1, 2 | 2 | harness-death, clean | 2 | 1 |
| a gateway that defers | stack-platform · gw-defer | — | 1 | 1 | 0 | none | 0 | 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-DISPATCH-WHOLE.md"

</details>
