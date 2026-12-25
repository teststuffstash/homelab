---
id: IF-FOLLOW-RUN
use-cases: [UC-1]
schema: follow-run.schema.json
---
# The follow run — one process stays with a ride until it ends

*Is the ride over, and who has been told?* A launcher that has created a ride's pod starts one process with the ride's session and its own argv. How an end becomes a class, what is reported and who is rung is [outcome.md](outcome.md); this page says how the process watches the pod, when it takes the ride as ended, and what it hands back.

## Interface — the machine half

| requirement | schema path | command | answer |
|---|---|---|---|
| [LAUNCH-OUTCOME-FOLLOW](#launch-outcome-follow) | `arguments`, `variables`, `records` | `python3 -m launch.follow_run --out <file> --bind <namespace>/<serviceaccount>/<pod> --session <id> --gateway <base> --rail <rail> --harness <harness> --created <epoch seconds> --gates <seconds> --stacks <path> -- <launcher argv…>` | the records in `<file>` |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-OUTCOME-FOLLOW](#launch-outcome-follow) | the follow | 🚧 WIP → #3861 (its rows are cases in `islands/launch/tests/follow_run/`, passing locally against `islands/launch/src/launch/follow_run.py`, with a stand-in `kubectl`, gateway, Pushgateway and doorbell; nothing published; no live launcher starts the run) |

### LAUNCH-OUTCOME-FOLLOW

**What it is given.** The bind, the session's id, the gateway's base, the rail and the harness are the admission's. `--created` is the time the pod's create was sent, and `--gates` the whole seconds the phase `dispatch-gates` took. `--stacks` is the path of the stack rows (`agents/stacks.json`), read in place. The launcher's argv stands after `--` and gives the repo, the task, the round and whether the ride had a `--work-branch`; a launcher that got this far has parsed it already. ⚖ An argv the parse refuses all the same ends the run before any call, with the parse's line on its stderr and no answer file. Not taken: an `OUTCOME` for it, which the caller would read as a word about the ride. From its environment the run takes `AGENT_LOG_DEADLINE_S`, `AGENT_GATEWAY_ATTEMPT` (1 when it is not set), `AGENT_GATEWAY_AUTO_ATTEMPTS`, `AGENT_GATEWAY_CANARY`, `AGENT_GATEWAY_CALLER_SA`, `AGENT_GATEWAY_CALLER_TOKEN_FILE`, `AGENT_LOOP_WEBHOOK` and `AGENT_PUSHGATEWAY_URL`, each with the meaning and the default its own requirement gives it.

**The wait.** First the run waits for the pod to be ready, with `kubectl -n <namespace> wait --for=condition=Ready pod/<pod> --timeout=600s`, and goes on whatever that answers. Then it closes the phase `pod-spinup`, which began at `--created`, and publishes it with `dispatch-gates` beside it ([LAUNCH-OUTCOME-PHASES](outcome.md#launch-outcome-phases)).

**The stream.** The run reads the log with `kubectl -n <namespace> logs -f <pod>`. Each such call sends the log from its beginning. The run keeps the longest log it has had, and writes to its stdout, as it arrives, only what goes beyond the log it had already kept. ⚖ Not taken: the last stream's text as the log, which is empty when the pod has gone between two streams; and every stream printed whole, which repeats the ride's log to its reader.

**The end.** When a stream ends, the run reads the pod once, with `kubectl -n <namespace> get pod <pod> --ignore-not-found -o json`. The ride has ended when the pod's phase is `Succeeded` or `Failed`, or when the read exits 0 and prints nothing, which is a pod that is gone. A read that exits with another code, or prints something that is no JSON object, is a pod that cannot be read, and ends nothing. ⚖ How the stream itself ended says nothing: a stream that exits 0 while the pod runs is taken up again like one that fails. Not taken: the old launcher's reading, under which a stream the API server closed ends the ride's bookkeeping while the worker is still at work.

When the pod has not ended and the kept log holds a stats line, the worker is done and only its pod is still closing: the run streams no more, and reads the pod again every 5 s until it has ended, for 60 s at most after that stream. ⚖ After those 60 s the ride has ended all the same — its stats line says so ([LAUNCH-OUTCOME-CLASSIFY](outcome.md#launch-outcome-classify)) — and its session is left to it, as the exit rule leaves every session whose pod still runs. Not taken: reporting at once, which leaves the session of nearly every ride to the gateway's reaper and forbids a second attempt, because the pod's name is still taken.

When the pod has not ended and there is no stats line, the run waits 5 s and streams again. ⚖ It gives up when the kept log has not grown for `AGENT_LOG_DEADLINE_S` seconds (1800 when that is not set, or is not a whole number of 1 or more), counted from the start of the first stream or from the end of the last stream that made the log longer, and asked each time a stream has ended and the pod was read. Not taken: the old launcher's one deadline from the start of the follow, under which a stream that breaks in the second hour of a ride is not taken up again at all. A run that gives up says `→ gave up following <pod> after <n> s without a new log line (<phase>) — the ride goes on without its launcher`, where `<n>` is the deadline and `<phase>` the phase last read or `unreadable`.

⚖ A pod that is there and has ended while the kept log holds no stats line is asked for its log once more, with `kubectl -n <namespace> logs <pod>`. When that call exits 0 and what it prints holds a stats line or is longer than the kept log, it is the log, and what goes beyond the kept log is written to stdout. Not taken: asking only when the kept log is empty, under which a stream that broke before the ride's stats line leaves a finished ride to be classed from a part of its log, and maybe struck and run again.

**What follows the end.** The class is LAUNCH-OUTCOME-CLASSIFY's, from the kept log and the pod last read: its phase, its `status.reason`, and the terminated reason of its container `agent`. A pod that is gone, or that the last read could not read, is `gone` or `unreadable` to the class, as LAUNCH-OUTCOME-CLASSIFY names them, and has neither reason. The outcome, the release and the question of another attempt are [LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway)'s, with one read of the pod's phase for the release. The ring is [LAUNCH-OUTCOME-DOORBELL](outcome.md#launch-outcome-doorbell)'s, and comes last. A ride the run gave up on sends no outcome and rings nobody; the exit rule of [LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher) decides about its session.

**The caller's token.** Each request to the gateway carries a token of its own, read from the token file just before. ⚖ With `AGENT_GATEWAY_CALLER_SA` set to `<namespace>/<serviceaccount>` it is minted instead, with `kubectl -n <namespace> create token <serviceaccount> --audience agent-gateway --duration 10m`, as the dispatch run mints it ([LAUNCH-DISPATCH-RUN](dispatch-run.md#launch-dispatch-run)), and the file is not read. A mint that fails is a request that fails: the outcome or the release is not sent, and the run goes on as after a gateway that did not answer. Not taken: one token for the whole ride, which is dead before most rides end; and the dispatch run's token handed on, which would put it on an argv or in a file.

⚖ **The run does not start the launcher again.** It answers the attempt, and its caller runs the round again. Not taken: starting it from here, which would nest each attempt inside the one before.

⚖ **A run that is told to stop leaves the ride alone.** On `SIGTERM` or `SIGINT` it ends its stream, makes the exit rule's one pod read, releases the session or leaves it as that rule says, and ends with no answer file. It classes nothing, reports nothing and rings nobody. Not taken: a report from the part of the log it had, which would class a ride that is still running.

**What it answers.** ⚖ Every line for the launcher is written to the run's stderr when it is due. Not taken: `LINE` records, as the pre-flight run hands its lines back — a ride lasts hours, and its reader would see them all at its end. The file named by `--out` holds records, each a name, a NUL, a value and a NUL: `CLASS` with the class or `none`, when the ride has ended; `AGAIN` with the attempt to run at, when there is to be one; and last `OUTCOME`, `ended` or `left`. The file is put in place whole, and the exit code of the run says nothing, for the reasons [LAUNCH-PREFLIGHT-RUN](preflight-run.md#launch-preflight-run) gives. A launcher whose follow answers `ended` or `left` without `AGAIN` ends with exit 0, the ride ran ([LAUNCH-DISPATCH-EXIT](dispatch.md#launch-dispatch-exit)).

**How long a call may take.** The wait for Ready bounds itself, and the stream has no bound of its own. Every other `kubectl` call that has not ended after 10 s is ended, and is a call that fails. The gateway's, the Pushgateway's and the doorbell's bounds are their own requirements'.

**What the parts answer in the rows below**, in the words of their own requirements. A stats line with `exit_status` `clean` or with a PR and no failure is no class, and a tasked ride reports it as `clean`; an untasked ride reports `clean` for `exit_status: clean` too. `exit_status: harness-death` is the class `harness-death`, reported as itself. An `agent` container terminated as `OOMKilled`, with no stats line, is the class `oom`, reported as `unknown` with the subclass `oom`. The session is released after the report when its pod is `Succeeded`, `Failed` or gone, whatever the gateway answered to the report. The round is run again at the next attempt when the gateway counted a strike, the ride is tasked, its pod has ended, nothing of it can be resumed (an `oom` leaves that unknown, a `--work-branch` makes it resumable) and its attempt is at most 2. A tasked ride rings unless it is run again; an untasked ride rings nobody, and publishes no phase. A session left to its ride has the line `→ session <id> left to its ride — pod <namespace>/<pod> (<phase>)`.

Unverified — no row: how a `kubectl` call that hangs is ended; `SIGINT` (the row has `SIGTERM`); a container log the node has rotated, whose stream begins later than the one before; a pod whose log is asked for once more and cannot be read; a stream that prints bytes that are no UTF-8; an entry canary; a mint that fails (it has a case and no row); a repo that no stack row lists; that the file is put in place whole; the samples and the group of the push (the rows of LAUNCH-OUTCOME-PHASES hold them for the component); what the run writes to its stdout; its lines on stderr (the line of a run that gives up, the line of a session left to its ride); an argv the parse refuses.

**World:** each row names its own. `stack-platform` — the `platform` stack, graduated, with `homelab` among its repos, is the one row of the file at `--stacks`. The gateway world of a row is the gateway's answer to the outcome; a release is answered 200. A row that names no gateway world sends no outcome.

#### What a follow does

Legend: every row is the pod `agent-homelab-issue-42-r1` in the namespace `homelab` (for the untasked ride `agent-homelab-120000`), with the session `0123abcd`, `--rail opencode`, `--harness opencode`, `--gates 7`, and none of the run's variables set but the addresses of the stand-ins and the token file, unless `ride` sets one before the argv. `ride` = the launcher's argv after `homelab`. `log` = what the one stream prints: `stats <JSON>` = the line `AGENT_RUN_STATS <JSON>`, any other text = that line; the stream then exits 0, except in the row whose `pod` is `Running`, where it stays open until the run is sent `SIGTERM`. `pod` = what every read of the pod answers from then on: its phase, and after a comma the terminated reason of its container `agent` when it has one (`Completed` is left out). `outcome?` = the `OUTCOME` (`no file` = no answer file). `class?`, `again?` = the `CLASS` and `AGAIN` records (`—` = no such record). `calls?` = the calls in order, joined by ` → `: `wait` = the wait for Ready, which exits 0; `push` = the `POST` to the Pushgateway; `logs` = the stream; `more` = the plain `kubectl -n homelab logs <pod>`, which prints what the stream printed; `pod` = the read of the whole pod; `phase` = the read of its phase alone, `kubectl -n homelab get pod <pod> --ignore-not-found -o jsonpath={.status.phase}`; `POST {…}` = the outcome with that body; `DELETE` = the release; `mint` = `kubectl -n platform-agents create token agentstack-loop --audience agent-gateway --duration 10m`, which prints a token that the next request carries; `ring` = the doorbell. A world of a counted strike answers with the class the row reports, as the worlds page says.

| description | world | ride | log | pod | outcome? | class? | again? | calls? |
|---|---|---|---|---|---|---|---|---|
| a clean ride | stack-platform · gw-outcome-clean | `--task issue-42 --recipe .agents/fix.yaml` | `stats {"exit_status":"clean","pr_url":"https://github.com/teststuffstash/homelab/pull/7"}` | Succeeded | ended | none | — | wait → push → logs → pod → `POST {"class":"clean"}` → phase → DELETE → ring |
| a caller token is minted for each request ⚖ | stack-platform · gw-outcome-clean | `AGENT_GATEWAY_CALLER_SA=platform-agents/agentstack-loop --task issue-42 --recipe .agents/fix.yaml` | `stats {"exit_status":"clean"}` | Succeeded | ended | none | — | wait → push → logs → pod → mint → `POST {"class":"clean"}` → phase → mint → DELETE → ring |
| a counted strike asks for another attempt | stack-platform · gw-outcome-strike | `--task issue-42 --recipe .agents/fix.yaml` | `stats {"exit_status":"harness-death"}` | Succeeded | ended | harness-death | 2 | wait → push → logs → pod → `POST {"class":"harness-death"}` → phase → DELETE |
| a strike past the last attempt rings instead | stack-platform · gw-outcome-strike | `AGENT_GATEWAY_ATTEMPT=3 --task issue-42 --recipe .agents/fix.yaml` | `stats {"exit_status":"harness-death"}` | Succeeded | ended | harness-death | — | wait → push → logs → pod → `POST {"class":"harness-death"}` → phase → DELETE → ring |
| a pod killed for its memory has no stats line | stack-platform · gw-outcome-strike | `--task issue-42 --recipe .agents/fix.yaml` | `> build` | Failed, OOMKilled | ended | oom | — | wait → push → logs → pod → more → `POST {"class":"unknown","subclass":"oom"}` → phase → DELETE → ring |
| a report the gateway does not take still ends the session | stack-platform · gw-error | `--task issue-42 --recipe .agents/fix.yaml` | `stats {"exit_status":"clean"}` | Succeeded | ended | none | — | wait → push → logs → pod → `POST {"class":"clean"}` → phase → DELETE → ring |
| an untasked ride rings nobody | stack-platform · gw-outcome-clean | `--recipe .agents/fix.yaml` | `stats {"exit_status":"clean"}` | Succeeded | ended | none | — | wait → logs → pod → `POST {"class":"clean"}` → phase → DELETE |
| a follow that is told to stop leaves the ride alone ⚖ | stack-platform | `--task issue-42 --recipe .agents/fix.yaml` | `> build` | Running | no file | — | — | wait → push → logs → phase |

#### When a follow ends

Legend: every row is the tasked ride of the table above, at attempt 1 on the rail `opencode`, with the stack file of `stack-platform` at `--stacks`. The gateway counts no strike in any row: its answer is `gw-outcome-clean` where the kept log holds `S`, and `gw-outcome-uncounted` in every other row that ends, whatever class the row reports. So no row has an `AGAIN`, and every row that ends rings. `A`, `B` = a log line that is no stats line; `S` = the line `AGENT_RUN_STATS {"exit_status":"clean"}`. `deadline` = `AGENT_LOG_DEADLINE_S` (`—` = not set). `streams` = what each stream prints, whole, and its exit code, the streams joined by ` / ` (`nothing` = no line). `pods` = what each read of the whole pod answers, joined by ` / `: a phase, `gone`, or `unreadable`; `<phase> ×<k>` = that answer <k> times. Streams and reads take no time; only the 5 s waits do. `more` = what the plain `kubectl logs` prints (`—` = it is not asked). `outcome?` = as above. `kept?` = the lines of the log the class is read from. `waited?` = the seconds the run waited in all, from the first stream on. Every stream and every read a row lists is made, in that order (after a stream comes one read; after a stream that leaves a stats line in the kept log only reads follow), and no other. The one read of the pod's phase that the release or the exit rule makes after the end is not among the `pods`: it answers what the row's last read of the whole pod answered (`gone` = no such pod), so the session is released where that is `Succeeded`, `Failed` or `gone`, and left to its ride where it is `Running` or `Pending`.

| description | world | deadline | streams | pods | more | outcome? | kept? | waited? |
|---|---|---|---|---|---|---|---|---|
| a stream that breaks is taken up again | stack-platform · gw-outcome-clean | — | A, 1 / A S, 0 | Running / Succeeded | — | ended | A S | 5 |
| a stream that ends well is no end of the ride ⚖ | stack-platform · gw-outcome-clean | — | A, 0 / A S, 0 | Running / Succeeded | — | ended | A S | 5 |
| a pod that closes after its stats line | stack-platform · gw-outcome-clean | — | S, 0 | Running / Running / Succeeded | — | ended | S | 10 |
| a pod that never closes is waited for 60 s ⚖ | stack-platform · gw-outcome-clean | — | S, 0 | Running ×13 | — | ended | S | 60 |
| a crash without a stats line ends with its pod | stack-platform · gw-outcome-uncounted | — | A, 0 / A, 0 | Running / Failed | A | ended | A | 5 |
| a pod that is gone keeps the log it had ⚖ | stack-platform · gw-outcome-uncounted | — | A B, 1 / nothing, 1 | Running / gone | — | ended | A B | 5 |
| a pod that is gone at once has no log | stack-platform · gw-outcome-uncounted | — | nothing, 1 | gone | — | ended | nothing | 0 |
| an ended pod with no log is asked once more | stack-platform · gw-outcome-uncounted | — | nothing, 1 | Failed | A | ended | A | 0 |
| an ended pod is asked for the stats line its stream lost ⚖ | stack-platform · gw-outcome-clean | — | A, 1 | Succeeded | A S | ended | A S | 0 |
| a pod that cannot be read ends nothing | stack-platform · gw-outcome-uncounted | — | A, 1 / A, 1 | unreadable / Succeeded | A | ended | A | 5 |
| a log that does not grow is given up on | stack-platform | 10 | nothing, 1 / nothing, 1 / nothing, 1 | Pending / Pending / Pending | — | left | nothing | 10 |
| a log that grows starts the deadline anew ⚖ | stack-platform | 10 | A, 1 / A, 1 / A B, 1 / A B, 1 / A B, 1 | Running ×5 | — | left | A B | 20 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-OUTCOME-FOLLOW.md"

</details>
