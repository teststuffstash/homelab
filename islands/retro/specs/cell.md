---
id: EP-CELL
use-cases: [UC-1]
schema: cell.schema.json
---
# `retro-session.sh` and the retro-cell step — one ride, one report

*Ride this harness over the frozen bundle and come back with a report — or say clearly that there
is none.* [`agents/retro-session.sh`](../../../agents/retro-session.sh) assembles the brief and hands one
ride to `agent-session.sh` (the launch island's launcher); the `retro-cell` template of
[`retro-argo.yaml`](../../../agents/coordinator/retro-argo.yaml) runs it at the bundle's `source_revision`
and then judges its own ride log. Consumed: the gateway's `POST /sessions` for role `retro`
([`gateway/specs/endpoints/sessions.md`](../../../gateway/specs/endpoints/sessions.md)), through
the shared helper `agents/gateway-admit.sh`; the brief templates `docs/agents/retros/BRIEF.md`,
`CROSS-REVIEW.md` and `SERIES-BRIEF.md` (runtime-read, they stay in place). Exposed: the ride log
(the cell's output artifact), which the harvest reads ([harvest.md](harvest.md)).
[UC-1](use-cases/uc-1-weekly-series.md) steps ②–③. The island's cell is one command, `python3 -m retro_island.cell` ([RETRO-CELL-RUN](#retro-cell-run)); nothing live starts it.

## Interface — the machine half

**[`cell.schema.json`](cell.schema.json)** — the CLI, the exit codes, the ride-log lines other steps read.

| Requirement | Governs (schema) | Exit | Status |
|---|---|---|---|
| [RETRO-CELL-PATH](#retro-cell-path) | `cli.cell`, `$defs.dispatch_line`, `$defs.gateway_handoff` | `2` a cell that names a model | 🚧 WIP → #4326 — no evidence pipeline yet (world: none; comparison: the `retro-cell-path` and `retro-gateway-cell` clauses of `agents/retro-session.sh`); `⚑ gap (2026-11-07, spike PR #3147 → work #4326)`: 3 old self-routing sites remain in the workflow ([§Self-routing](#self-routing-left-on-the-transition-path)) |
| [~~RETRO-CELL-KEY~~](#retro-cell-key) | — | — | removed by PR #5412 (#5386) |
| [RETRO-CELL-PAYLOAD](#retro-cell-payload) | `cli`, `exit` | `1` over the argv ceiling | 🚧 WIP → #4326 — no evidence pipeline yet (fixture: `argv-payload/retro-handoff`, a launch-island family) |
| [RETRO-CELL-RUNID](#retro-cell-runid) | `$defs.run_id`, `$defs.task_key` | `1` invalid frozen run id | 🚧 WIP → #4326 — no evidence pipeline yet (world: none; comparison: the `retro-window-run-id` lines of `agents/retro-session.sh`) |
| [RETRO-REPORT-FLOOR](#retro-report-floor) | `$defs.report_floor` | `1` with one reason line | 🚧 WIP → #4326 — no evidence pipeline yet (world: `ride-logs`; comparison: `retro-cell-report`) |
| [RETRO-CELL-SELFCHECK](#retro-cell-selfcheck) | `$defs.cell_step` | `1` no report | 🚧 WIP → #4326 — no evidence pipeline yet (world: `ride-logs`; comparison: `retro-cell-report`) |
| [RETRO-CELL-RUN](#retro-cell-run) | `cell_run`, `cell_run_exit`, `$defs.payload`, `$defs.gateway_handoff` | `0` a report or a review, or an empty cell · `1` failed · `2` refused | 🚧 WIP → #5020 — no evidence pipeline yet (world: `ride-logs`; comparison: the whole of `agents/retro-session.sh` against a recorder) |

## Flow overview

```mermaid
flowchart LR
  RUN["python3 -m retro_island.cell:\nthe same steps as one command"] --> P{"names a model?"}
  P -->|yes| R2["exit 2, no pod"]
  P -->|no| A["retro-session.sh: brief from the template"]
  B["bundle.json → checkout source_revision"] --> A
  A --> G{"argv ceiling"}
  G -->|over| R1["exit 1, no pod"]
  G --> GW["POST /sessions role retro\n(via agent-session.sh)"]
  GW --> L["ride log"]
  L --> S{"report floor"}
  S -->|no report| F["cell FAILED (continueOn)"]
  S --> OK["cell Succeeded"]
  click P href "#retro-cell-path" "RETRO-CELL-PATH" _self
  click GW href "#retro-cell-path" "RETRO-CELL-PATH" _self
  click R2 href "#retro-cell-path" "RETRO-CELL-PATH" _self
  click G href "#retro-cell-payload" "RETRO-CELL-PAYLOAD" _self
  click A href "#retro-cell-runid" "RETRO-CELL-RUNID" _self
  click S href "#retro-report-floor" "RETRO-REPORT-FLOOR" _self
  click F href "#retro-cell-selfcheck" "RETRO-CELL-SELFCHECK" _self
  click RUN href "#retro-cell-run" "RETRO-CELL-RUN" _self
```

Every stack goes to `POST /sessions`; no cell rides the old proxy. The cell command makes the refusal of
a named model first, before the bundle is read ([RETRO-CELL-RUN](#retro-cell-run)).

## RETRO-CELL-PATH

A cell is a harness (`claude`, `goose`). On every stack it is ONE `POST /sessions` admission for role
`retro` — `AGENT_GATEWAY=sessions AGENT_GATEWAY_ROLE=retro` handed to `agent-session.sh` with
`--harness` (the ride command is harness-literal, so the harness narrows the walk to its dialect) and no
model, no key; the caller is the retro pod's projected ServiceAccount token (audience `agent-gateway`),
granted role `retro` and the bind into the ride namespace by the gateway policy's `callers`. A cell that
names a model (`claude:opus`) is refused with exit 2 on every stack, before any hand-off: the gateway
serves the model. The cross-review
leg (`--review`) takes the same path with task `retro-rN-xrev`.

⚖ The hand-off's exit code is the path's, 75 included: there is no second hand-off (the option not taken:
exit 75 sends the cell to the old proxy on a model of its harness, as this page said before. Every stack
admits at the gateway, and a second path would bring back a model and a key that the caller chooses).

⚖ The path hands over whatever harness it is given, on every stack (the option not taken: it refuses with
exit 2 a harness it does not know, as this page said for a stack off the platform. The gateway knows which
harnesses it serves, and the cell command refuses a harness it has no ride command for before this
decision, [RETRO-CELL-RUN](#retro-cell-run)).

⚖ The path does not set `AGENT_GATEWAY_FALLBACK_EXIT` or `AGENT_GATEWAY_CALLER_SA` (the options not
taken: the first asks the launcher for the exit code of a fallback there is none of; the second names the
account a run without a projected token asks for, as the old member does. A run outside the workflow
sets it in the command's environment, which reaches the hand-off as it is; unverified for the second
variable — expected to hold; no row).

The rows below are this path decision alone: the command's own outcome and exit code are
[RETRO-CELL-RUN](#retro-cell-run)'s.

**World:** none — every input is a cell of the row, and `—` in `world` = the row runs in no world. `STACK` is the stack and `CELL` the cell as given (`<harness>` or `<harness>:<model>`). `REVIEW` is the report a cross-review leg reads; `—` = no `--review`. `run_id` is the cell's run id ([RETRO-CELL-RUNID](#retro-cell-runid)). `HANDOFF_RC` is the exit code the hand-off answers; `—` = no hand-off is made. `path?`: `gateway` = the one hand-off, with role `retro`, for the row's harness and task; `none` = refused before any hand-off, and `task?` is then `—`; otherwise `task?` is `retro-rN`, rN being `run_id`, with `-xrev` appended under `--review` (no row here names a series; a named one's key is [RETRO-CELL-RUNID](#retro-cell-runid)'s). `rc?` is `2` on a refusal, else the hand-off's exit code.

| description | world | STACK | CELL | REVIEW | run_id | HANDOFF_RC | path? | task? | rc? |
|---|---|---|---|---|---|---|---|---|---|
| gateway-claude | — | platform | claude | — | r10 | 0 | gateway | retro-r10 | 0 |
| gateway-goose-review | — | platform | goose | `docs/agents/retros/x.md` | r10 | 0 | gateway | retro-r10-xrev | 0 |
| gateway-handoff-fails | — | platform | claude | — | r10 | 1 | gateway | retro-r10 | 1 |
| ⚖ gateway-75-claude | — | platform | claude | — | r10 | 75 | gateway | retro-r10 | 75 |
| ⚖ gateway-75-goose | — | platform | goose | — | r10 | 75 | gateway | retro-r10 | 75 |
| platform-model-refused | — | platform | claude:opus | — | r10 | — | none | — | 2 |
| oracle-bare-harness | — | oracle | goose | — | r10 | 0 | gateway | retro-r10 | 0 |
| oracle-review | — | oracle | claude | `docs/agents/retros/x.md` | r10 | 0 | gateway | retro-r10-xrev | 0 |
| oracle-model-refused | — | oracle | claude:sonnet | — | r10 | — | none | — | 2 |
| ⚖ unknown-harness | — | oracle | opencode | — | r10 | 0 | gateway | retro-r10 | 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-CELL-PATH.md"

</details>

### Self-routing left on the transition path

The redrawn contract is the gateway's: the caller names a role and a harness, the gateway names the
model, the rail and the credential. Neither `agents/retro-session.sh` nor the cell command decides one of
them. What the workflow still holds of the old path:

| site | where | what the caller decides |
|---|---|---|
| `retroKeySecret` parameter | `retro-argo.yaml:113`, `:389` | a pinned credential; neither launcher reads it |
| the `subscription-capacity` semaphore | `retro-argo.yaml:332` | capacity — the FU-088 claude slot pool, held by BOTH cells (the gateway already admits on capacity) |
| the old-proxy `served_model` branch | `retro-argo.yaml` harvest, `served_model()` | reading the model off the old proxy's line; no launcher prints it since #5386 |

Together: 3 sites. All leave with the old proxy (FU-270's transition table "is deleted with the old
proxy").

<a id="retro-cell-key"></a>

## ~~RETRO-CELL-KEY~~

Removed by PR #5412 (#5386), which took the key mint out of `agents/retro-session.sh`.

## RETRO-CELL-PAYLOAD

The brief travels base64-encoded inside the ONE `--run` argument handed to `agent-session.sh`, so the
hand-off is refused before any pod is created when that argument would reach Linux's per-string
ceiling (131 072 bytes, `agents/argv-guard.sh`), naming the run and the brief and the growable inputs
(`--deep-dive-k`, the harness excerpts, the reviewed report). The cell command's rows are [RETRO-CELL-RUN](#retro-cell-run)'s; the old member's row lives in the
launch island's `argv-payload/retro-handoff` family.

> **External:** MUST — [Linux execve(2) · NOTES § Limits on size of arguments and environment, MAX_ARG_STRLEN](https://man7.org/linux/man-pages/man2/execve.2.html#NOTES) (32 × page size per string).

## RETRO-CELL-RUNID

The cell's run id is the frozen bundle's `run_id` when present (it must match `r[1-9][0-9]*` as a whole, else the cell refuses with exit 1 and no run id), so a report PR still unmerged when a retry fires keeps its number; only an invocation with no frozen run id (no bundle, or a bundle without a `run_id`) takes the counted one: the number after the last committed report of the series (the cell command counts it, [RETRO-CELL-RUN](#retro-cell-run); here the count is an input of every row). The task key is `retro-rN` for the stack's own series and `retro-<series>-rN` for a named one, with `-xrev` appended on a cross-review, ⚖ rN being the cell's run id, so two series never share a transcript prefix (unverified — expected to hold; no row reads a prefix).

**World:** none — every input is a cell of the row, and `—` in `world` = the row runs in no world. `bundle_run_id` is the frozen bundle's `run_id`; `—` = no frozen run id (no bundle, or a bundle without a `run_id`). `counted_run_id` is the run id counted from the committed reports. `series` names a named series; `—` = the stack's own series. `review` says whether the leg is a cross-review. `—` in `RUN_ID?` and in `task_key?` = the cell refuses: no run id and no task key. `rc?` is this requirement's refusal only: `1` when the frozen run id is refused, else `0` (a leg refused for another reason, such as a retro leg with no bundle, has no row here).

| description | world | bundle_run_id | counted_run_id | series | review | RUN_ID? | task_key? | rc? |
|---|---|---|---|---|---|---|---|---|
| ⚖ the frozen run id wins | — | r99 | r6 | — | no | r99 | `retro-r99` | 0 |
| an injected run id is refused | — | `r99; malicious` | r6 | — | no | — | — | 1 |
| no frozen run id | — | — | r6 | — | no | r6 | `retro-r6` | 0 |
| a run id of zero is refused | — | r0 | r6 | — | no | — | — | 1 |
| ⚖ a named series has its own key | — | r99 | r6 | feedback-triage | no | r99 | `retro-feedback-triage-r99` | 0 |
| a cross-review | — | — | r6 | — | yes | r6 | `retro-r6-xrev` | 0 |
| a named series' cross-review | — | — | r6 | feedback-triage | yes | r6 | `retro-feedback-triage-r6-xrev` | 0 |

## RETRO-REPORT-FLOOR

[`agents/retro-report-floor.sh <in> <out> <log|report>`](../../../agents/retro-report-floor.sh) is the ONE
definition of a [report](glossary.md#report), shared by the cell's self-check, the harvest and
`retro-session.sh --review`. The caller declares what `<in>` is. `log`: both markers are required and
the LAST complete block is extracted (zero or one marker → `no-markers`, however long the transcript).
`report`: the file is the report. Either way the content must be non-empty (`empty`) and hold at
least 20 content lines (`under-floor: N content lines < 20`). A content line is a line that is neither blank nor starts with `#`. Exit 0 writes the report to `<out>`;
exit 1 prints exactly one reason line; exit 2 is usage.

**World: [ride-logs](worlds/README.md)** — every row runs on the entry `platform-r12-claude`: `as recorded` is its `body` unchanged, and each other `input` cell names the ONE change made to it. A marker line is a line holding `BEGIN-RETRO-REPORT` or `END-RETRO-REPORT`; the recorded log holds one of each, and the block is the 181 lines between them, 155 of them content lines. An empty marker pair is a `BEGIN-RETRO-REPORT` line followed at once by an `END-RETRO-REPORT` line. `kind` is what the caller declares the input to be. `report?` is the text the floor yields as the report: `the block`, `the input`, or `—` (no report). `—` in `reason?` is no reason line. `rc?` is `0` with a report and `1` with a reason line.

| description | world | input | kind | report? | reason? | rc? |
|---|---|---|---|---|---|---|
| present | ride-logs | as recorded | log | the block | — | 0 |
| missing | ride-logs | cut before the `BEGIN-RETRO-REPORT` line (10 lines stay) | log | — | `no-markers` | 1 |
| ⚖ skeleton | ride-logs | the block cut to its 10 lines that start with `#` | log | — | `under-floor: 0 content lines < 20` | 1 |
| multi-block | ride-logs | three empty marker pairs inserted before the `BEGIN-RETRO-REPORT` line | log | the block | — | 0 |
| ⚖ longlog | ride-logs | the two marker lines removed (191 lines stay) | log | — | `no-markers` | 1 |
| one marker only | ride-logs | the `END-RETRO-REPORT` line removed | log | — | `no-markers` | 1 |
| an empty block | ride-logs | every line of the block removed | log | — | `empty` | 1 |
| ⚖ a report declared as a report | ride-logs | the block alone: the two marker lines and every line outside them removed | report | the input | — | 0 |
| one content line under the floor | ride-logs | the block cut after its 19th content line (its first 22 lines stay) | log | — | `under-floor: 19 content lines < 20` | 1 |

The island's floor is the command `python3 -m retro_island.report_floor <in> <out> <log|report>`, with `islands/retro/src` on `PYTHONPATH`: the arguments of `agents/retro-report-floor.sh`, so that a caller switches by its command alone. It yields what the table above yields for the text of the file `<in>` and the kind given. A report is written to the file `<out>`, replacing what it held, and the command exits `0` with nothing on stderr. A reason is printed as the one stderr line and the command exits `1`, and `<out>` is not written. ⚖ An `<in>` that names no file is `empty` (the option not taken: a usage error, exit `2`, which the harvest would read as a crash instead of a dead cell's reason line). Fewer than three arguments, or a third argument that is neither `log` nor `report`, is usage: one stderr line that names `<log|report>`, exit `2`, nothing written. ⚖ The command is a module of its own (the option not taken: an action of `retro_island.pipeline`, whose actions work on the store; the floor reads and writes the two files it is given). Unverified — expected to hold; no column reads it: that nothing is printed on stdout; that an `<out>` holding a file before a run that exits `1` keeps it.

#### Does the command write the report?

| description | world | input | kind | out? | stderr? | exit? |
|---|---|---|---|---|---|---|
| a log with a report writes the block | ride-logs | as recorded | log | the block | — | 0 |
| a log with no markers writes nothing | ride-logs | cut before the `BEGIN-RETRO-REPORT` line (10 lines stay) | log | — | `no-markers` | 1 |
| one content line under the floor writes nothing | ride-logs | the block cut after its 19th content line (its first 22 lines stay) | log | — | `under-floor: 19 content lines < 20` | 1 |
| a report declared as a report is written as it is | ride-logs | the block alone: the two marker lines and every line outside them removed | report | the input | — | 0 |
| ⚖ an input that names no file is empty | ride-logs | the file removed | log | — | `empty` | 1 |
| a missing argument is usage | ride-logs | as recorded | — | — | a usage line | 2 |
| a kind that is neither is usage | ride-logs | as recorded | review | — | a usage line | 2 |

Legend: every row runs the command once, `<in>` = a file that holds the entry's `body` with the change the `input` cell names (`the file removed` = `<in>` names a path where no file exists), `<out>` = a path in a directory that exists, where no file exists before the run. `input` is as in the table above. `kind` = the third argument; `—` = the command is given `<in>` and `<out>` only. `out?` = what the file `<out>` holds after the run: `the block` and `the input` as in `report?` above; `—` = no file exists at `<out>`. `stderr?` = the command's whole stderr, one line; `—` = nothing; `a usage line` = one line that names `<log|report>`. `exit?` = the command's exit code.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-REPORT-FLOOR.md"

</details>

## RETRO-CELL-SELFCHECK

The `retro-cell` step runs under `pipefail` (a session that died fails the step: a ride that exits non-zero is a failed step, whatever its log holds, and the floor does not run) and then checks its OWN ride log with the report floor: no report → the step fails with the floor's reason, even when the ride exited 0 (a session that died clean); a report → the step succeeds. The floor reads the log as [RETRO-REPORT-FLOOR](#retro-report-floor)'s kind `log`: a log that does not hold both marker lines gives `no-markers`; a block that holds no line gives `empty`; any other block of N content lines (lines that are neither blank nor start with `#`), N under 20, gives `under-floor: N content lines < 20`; and a log that holds both marker lines and a block of 20 or more content lines holds a report. The DAG's `continueOn {failed, error}` keeps the sibling cell and the harvest running, and the ride log is still an artifact (unverified — expected to hold; the DAG is not this step's, no row). A single-cell series' empty `harnessB` leg is a no-op that starts no ride and succeeds — no report is its contract (it writes no log: [RETRO-CELL-RUN](#retro-cell-run)).

**World: [ride-logs](worlds/README.md)** — a row that names the world runs on the entry `platform-r12-claude`, the session's output from the ride log of a `claude` cell: `as recorded` is its `body` unchanged, and each other `input` cell names the ONE change made to it. A marker line is a line holding `BEGIN-RETRO-REPORT` or `END-RETRO-REPORT`; the recorded log holds one of each, and the block is the 181 lines between them, 155 of them content lines. `ride_rc` is the exit code of the cell's ride. `(empty)` in `CELL` = no harness is configured (a single-cell series' `harnessB`). `—` in `world` = the row runs in no world: an empty `CELL` starts no ride, so the row has no exit code and no ride log (`—` in `ride_rc` and in `input`). `rides?` says whether the step started the ride. `step?` is the step's phase. `reason?` is the floor's reason line; `—` = no reason line (the floor found a report, or did not run).

| description | world | CELL | ride_rc | input | rides? | step? | reason? |
|---|---|---|---|---|---|---|---|
| present | ride-logs | claude | 0 | as recorded | yes | Succeeded | — |
| ⚖ missing | ride-logs | claude | 0 | cut before the `BEGIN-RETRO-REPORT` line (10 lines stay) | yes | Failed | `no-markers` |
| ⚖ a skeleton between the markers | ride-logs | claude | 0 | the block cut to its 10 lines that start with `#` | yes | Failed | `under-floor: 0 content lines < 20` |
| an empty block | ride-logs | claude | 0 | every line of the block removed | yes | Failed | `empty` |
| ⚖ a ride that exits non-zero | ride-logs | claude | 1 | as recorded | yes | Failed | — |
| harnessB empty | — | (empty) | — | — | no | Succeeded | — |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-CELL-SELFCHECK.md"

</details>

## RETRO-CELL-RUN

`python3 -m retro_island.cell --stack S [--series NAME] --cell CELL [--bundle FILE] [--review FILE] [--deep-dive-k K] --log FILE` is one cell as one command. It joins the run id and the task key ([RETRO-CELL-RUNID](#retro-cell-runid)), the brief, the payload's ceiling ([RETRO-CELL-PAYLOAD](#retro-cell-payload)), the path ([RETRO-CELL-PATH](#retro-cell-path)) and the self-check ([RETRO-CELL-SELFCHECK](#retro-cell-selfcheck)).

The run's series is `--series`; with no `--series`, an empty one, or one named as the stack, it is the stack's own series. `--cell` is `<harness>` or `<harness>:<model>`. `--bundle` is the frozen bundle; it is required without `--review`. `--review` is a harvested report and makes the run a cross-review. `--deep-dive-k` is `8` when it is not given. `--log` is where the ride log goes.

⚖ A file that stands at `--log` is removed before the first step, so that the log holds this run alone (the option not taken: the run appends to it, or leaves it when nothing rides. An earlier ride's report would then stand for this one).

The run takes these steps in order, and the first that ends it ends it:

1. **The cell.** An empty `--cell` ends the run with exit `0`: nothing rides. A stack that RETRO-GUARD-BUSY ([guard.md](guard.md#retro-guard-busy)) names no ride namespace for is refused. ⚖ So is a harness the command has no ride command for, on every stack: it has one for `claude` and one for `goose` (the option not taken: the hand-off is made and the gateway decides. The ride command is written for one harness, so there is nothing to hand over). RETRO-CELL-PATH's refusal of a cell that names a model is made here too, before the bundle is read.
2. **The run id.** It is the bundle's `run_id` where the bundle holds one, which must match `r[1-9][0-9]*` as a whole or the run fails, else the counted one (RETRO-CELL-RUNID). The counted one is `r` and the highest `<N>` of the files `<day>-<series>-r<N>-<slug>.md` in `docs/agents/retros` of the command's checkout, plus one; `r1` when there is none. A bundle that is no file or no JSON object fails the run.
3. **The reviewed report.** For a cross-review the report floor reads `--review` as its kind `report` ([RETRO-REPORT-FLOOR](#retro-report-floor)); no report fails the run. ⚖ A `--review` that names no file is `empty`, as it is for the floor's command (the option not taken: a usage error of its own).
4. **The brief.** It is a template of `docs/agents/retros` with its placeholders replaced: `CROSS-REVIEW.md` for a cross-review, else `SERIES-BRIEF.md` for a named series, else `BRIEF.md`. The template's header, everything up to and including its first `-->`, and the white space after it are left out; ⚖ of all three templates (the option not taken: the cross-review keeps its header, as the old member does. That header names `{{REPORT}}`, so the report travelled twice). The placeholders are `{{STACK}}`, `{{SERIES}}`, `{{RUN_ID}}`, `{{MAIN_REPO}}` (the stack's main repo: `teststuffstash/homelab`, `teststuffstash/oracle-fleet` or `teststuffstash/sleep-tracking` for `platform`, `oracle` and `sleep`), `{{DEEP_DIVE_K}}`, `{{LEDGER_JSON}}` (the bundle's text without the white space around it), `{{HARNESS_SRC}}` (the excerpts) and `{{REPORT}}` (the reviewed report's text). An excerpt is the line `### <file name> (excerpt)`, a line of three backticks, the file's first 60 lines, a line of three backticks and an empty line; there is one for `agents/coordinator/README.md` and one for `agents/estimate_budget.py`, in this order, and a file that is not there has none. ⚖ The text put in for a placeholder is never read for placeholders (the option not taken: one replacement after the other over the whole text, and a refusal of any brief that still holds two opening braces. A bundle or a report that quotes a template would then be changed, or stop the week). `{{SERIES}}` has a value for a named series only, `{{LEDGER_JSON}}` with a `--bundle` only and `{{REPORT}}` for a cross-review only; the other five always have one. ⚖ A placeholder of the template that is none of the eight, or that has no value in this run, fails the run (the option not taken: it is left in the brief, or becomes empty text, and the model reads a brief with a hole).
5. **The payload.** The ride command is `printf '%s' '<the brief in base64, on one line>' | base64 -d > /tmp/retro-brief.md; ` and then, for `claude`, `claude -p --dangerously-skip-permissions --max-turns ${CLAUDE_MAX_TURNS:-200} '<message>'`, or, for `goose`, `GOOSE_MAX_TOKENS=16384 goose run --text '<message>'`; the pod's shell reads `CLAUDE_MAX_TURNS`, not the command's. `<message>` is `Read /tmp/retro-brief.md and execute it exactly. Your final message must contain the complete report between the markers it specifies.`, with `review` in place of `report` for a cross-review. A ride command of 131 072 bytes or more fails the run.
6. **The hand-off.** There is one, on every stack: RETRO-CELL-PATH's gateway hand-off, one start of `agents/agent-session.sh <ride namespace> --harness <h> --task <task key> --run <ride command>` with `AGENT_GATEWAY=sessions` and `AGENT_GATEWAY_ROLE=retro` in its environment and no `--model` and no `--openrouter-secret`. The task key is `retro-<run id>`, or `retro-<series>-<run id>` for a named series, with `-xrev` appended for a cross-review (RETRO-CELL-RUNID). The rest of the command's environment reaches the hand-off as it is, but for a run whose brief is `SERIES-BRIEF.md`: `AGENT_PR_OPEN=1` is set, since that brief ends in a pull request, and `RETRO_GH_SECRET` is taken out, since that read-only token would replace the one that can open it. ⚖ A named series' cross-review is not such a run (the option not taken: every run of a named series is, as in the old member. `CROSS-REVIEW.md` asks for no pull request).
7. **The log and the verdict.** Before the hand-off the command writes one line of its own: `→ <stack> <run id> cell <harness> (role retro — the gateway serves the model) — brief <n> bytes`, `<n>` the size of the brief. That line, and what the hand-off prints on stdout and stderr, go to `--log` and to the command's stdout as they come. ⚖ A run that makes no hand-off writes no log (the option not taken: a log that holds the reason. The harvest reads a missing log as a cell that never rode). The command then reads the whole log for what the brief asked for. For a cell that is not a cross-review that is a report, and the self-check decides it. ⚖ For a cross-review it is a review: the text between the markers `CROSS-REVIEW.md` names, `BEGIN-RETRO-REVIEW` and `END-RETRO-REVIEW`, the last complete block as the report floor takes its own, with at least one content line (the options not taken: the self-check's report markers, which no cross-review is asked to print; the hand-off's exit code alone, as the old member ends, so that a ride that wrote no review reads as done; the report's floor of 20 content lines, since a review of a short report may be shorter. A block of the outline's headings alone is no review). A hand-off that exits `0` and a log that holds the report, or the review, end the run with exit `0`; every other end is a failed run. ⚖ A hand-off's own exit code is named in the last line and is not the command's (the option not taken: it is passed on. The launcher's `2` would read as this command's refusal, and the workflow tells no code but `0` apart).

A run that ends with a report prints, as its last stdout line, `cell self-check: <cell> produced a report (<N> bytes)`, `<N>` the report's size; one that ends with a review prints `cell self-check: <cell> produced a review (<N> bytes)`, `<N>` the size of the text between the markers. A failed run exits `1`, and its last stderr line starts `CELL FAILED: `. A refused one exits `2`, and its last stderr line starts `CELL REFUSED: `: step 1's refusals and a usage error. A usage error is found before the file at `--log` is touched. Usage errors are an argument the command does not know, one without its value, a run without `--stack`, `--cell` or `--log`, a run with neither `--bundle` nor `--review`, a named series' cross-review without `--bundle` (its reports are filed in its stack's repo, so a count over this checkout is not its run id), a `--cell` of another form than the two above (`claude:`), a `--series` that holds anything but lower-case letters, digits and `-`, and a `--deep-dive-k` that is no positive whole number.

The command reads its templates, its harness sources and the launcher from its own checkout. ⚖ The caller has brought that checkout to the bundle's `source_revision` (the option not taken: the command checks it out. It would then replace the files it runs from).

Unverified — expected to hold; no row: what stands before `openrouter-operator` or another ride namespace on the launcher's command line; that the lines reach stdout as they come; a `--log` that cannot be written (a failed run); a time limit of the command's own (it has none: the ride pod's own deadline, then the cell's, ends a ride that does not); the `claude` and `goose` commands of step 5 and their message, beside the base64 (the comparison reads them).

⚖ **World: [ride-logs](worlds/README.md)** for the rows that name it: the hand-off prints the entry `platform-r12-claude`, `as recorded` or with the ONE change `input` names, as in [RETRO-CELL-SELFCHECK](#retro-cell-selfcheck). No cross-review's log is recorded, so a cross-review's row prints the review log, or the review log with one change: the entry with `RETRO-REVIEW` in place of `RETRO-REPORT` in its two marker lines. Every other input is a cell of the row or a constant of a legend (the option not taken: a recorded launcher run, whose exit code is all the cell reads of it beside the log).

#### Which brief does a cell ride on?

| description | world | stack | series | evidence | review | deep-dive-k | committed reports | sources | template change | brief? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| the stack's own series | ride-logs | platform | — | `{"run_id": "r18"}` | — | — | none | both | — | `S=platform R=r18 M=teststuffstash/homelab K=8 L={"run_id": "r18"} H=[c][e]` | 0 |
| a deep dive of three | ride-logs | platform | — | `{"run_id": "r18"}` | — | 3 | none | both | — | `S=platform R=r18 M=teststuffstash/homelab K=3 L={"run_id": "r18"} H=[c][e]` | 0 |
| a series named as the stack is its own | ride-logs | sleep | sleep | `{"run_id": "r2"}` | — | — | none | both | — | `S=sleep R=r2 M=teststuffstash/sleep-tracking K=8 L={"run_id": "r2"} H=[c][e]` | 0 |
| ⚖ evidence that quotes a placeholder stays as it is | ride-logs | platform | — | `{"run_id": "r18", "x": "{{STACK}} {{NEW}}"}` | — | — | none | both | — | `S=platform R=r18 M=teststuffstash/homelab K=8 L={"run_id": "r18", "x": "{{STACK}} {{NEW}}"} H=[c][e]` | 0 |
| a harness source that is not there has no excerpt | ride-logs | platform | — | `{"run_id": "r18"}` | — | — | none | c only | — | `S=platform R=r18 M=teststuffstash/homelab K=8 L={"run_id": "r18"} H=[c]` | 0 |
| an excerpt ends after 60 lines | ride-logs | platform | — | `{"run_id": "r18"}` | — | — | none | c of 61 lines | — | `S=platform R=r18 M=teststuffstash/homelab K=8 L={"run_id": "r18"} H=[c60][e]` | 0 |
| a named series gets the pointer to its stack's brief | ride-logs | oracle | feedback-triage | `{"run_id": "r9"}` | — | — | none | both | — | `S=oracle N=feedback-triage R=r9 M=teststuffstash/oracle-fleet` | 0 |
| ⚖ a cross-review loses the template's header, and counts its run id over the series' reports | ride-logs | platform | — | — | twenty lines x | — | platform-r9, platform-r17, feedback-triage-r30 | both | — | `S=platform R=r18 M=teststuffstash/homelab P=<the report>` | 0 |
| a series with no committed report starts at r1 | ride-logs | platform | — | — | twenty lines x | — | feedback-triage-r30 | both | — | `S=platform R=r1 M=teststuffstash/homelab P=<the report>` | 0 |
| a cross-review given a bundle takes its run id | ride-logs | platform | — | `{"run_id": "r17"}` | twenty lines x | — | platform-r17 | both | — | `S=platform R=r17 M=teststuffstash/homelab P=<the report>` | 0 |
| ⚖ a reviewed report that quotes a placeholder stays as it is | ride-logs | platform | — | — | twenty lines {{STACK}} | — | platform-r17 | both | — | `S=platform R=r18 M=teststuffstash/homelab P=<the report>` | 0 |
| ⚖ a placeholder the command does not know fails the run | — | platform | — | `{"run_id": "r18"}` | — | — | none | both | `{{NEW}}` added | — | 1 |
| ⚖ a placeholder with no value in this run fails the run | — | platform | — | `{"run_id": "r18"}` | — | — | none | both | `{{REPORT}}` added | — | 1 |

> Legend: every row is one run with `--stack <stack> --cell claude --log <log>`, and `--series`, `--bundle`, `--review` and `--deep-dive-k` each added where its cell is not `—`. `evidence` = the text of the bundle file. `review` = the reviewed report: `twenty lines <t>` = a file of twenty lines, each `<t>`. The hand-off, where one is made, exits `0` and prints the entry as recorded, or, for a cross-review, the review log. The templates are stand-ins of one line each. `BRIEF.md`: `a <!-- {{STACK}} --> S={{STACK}} R={{RUN_ID}} M={{MAIN_REPO}} K={{DEEP_DIVE_K}} L={{LEDGER_JSON}} H={{HARNESS_SRC}}`. `SERIES-BRIEF.md`: `a <!-- {{SERIES}} --> S={{STACK}} N={{SERIES}} R={{RUN_ID}} M={{MAIN_REPO}}`. `CROSS-REVIEW.md`: `a <!-- {{REPORT}} --> S={{STACK}} R={{RUN_ID}} M={{MAIN_REPO}} P={{REPORT}}`. `template change`: `{{<X>}} added` = ` {{<X>}}` stands at the end of `BRIEF.md`'s line. `committed reports` = the files of `docs/agents/retros` beside the templates: `<series>-r<N>` = `2026-12-21-<series>-r<N>-opus.md`; `none` = no such file. `sources`: `both` = `agents/coordinator/README.md` holds the one line `c` and `agents/estimate_budget.py` the one line `e`; `c only` = the second file is not there; `c of 61 lines` = the first file holds 61 lines `c` and the second the one line `e`. `brief?` = the text the ride command's base64 decodes to, white space at its end aside; `[c]` and `[e]` = the excerpt of that file, `[c60]` = the excerpt with sixty lines `c`; `<the report>` = the reviewed report's text; `—` = no hand-off is made. `exit?` = the command's exit code.

#### What does a run of the cell do?

| description | world | stack | series | cell | evidence | review | hand-off exits | input | handoffs? | task? | env? | log? | exit? | says? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| a claude cell rides through the gateway | ride-logs | platform | — | claude | r18 | — | 0 | as recorded | gateway claude | retro-r18 | own | G, O | 0 | `cell self-check: …` |
| a goose cell rides through the gateway | ride-logs | platform | — | goose | r18 | — | 0 | as recorded | gateway goose | retro-r18 | own | G, O | 0 | `cell self-check: …` |
| a cell off the platform stack rides through the gateway too | ride-logs | oracle | — | goose | r9 | — | 0 | as recorded | gateway goose | retro-r9 | own | G, O | 0 | `cell self-check: …` |
| an empty series is the stack's own | ride-logs | platform | empty | claude | r18 | — | 0 | as recorded | gateway claude | retro-r18 | own | G, O | 0 | `cell self-check: …` |
| ⚖ a ride that exits 3 fails the cell, whatever its log holds | ride-logs | platform | — | claude | r18 | — | 3 | as recorded | gateway claude | retro-r18 | own | G, O | 1 | `CELL FAILED: …` |
| ⚖ a ride with no report fails the cell, whatever stood at the log before | ride-logs | platform | — | claude | r18 | — | 0 | cut before the `BEGIN-RETRO-REPORT` line (10 lines stay) | gateway claude | retro-r18 | own | G, O | 1 | `CELL FAILED: …` |
| ⚖ a hand-off that exits 75 fails the cell, and nothing else rides | — | platform | — | claude | r18 | — | 75 | — | gateway claude | retro-r18 | own | G, R | 1 | `CELL FAILED: …` |
| ⚖ a hand-off that exits 75 off the platform stack fails the cell too | — | oracle | — | goose | r9 | — | 75 | — | gateway goose | retro-r9 | own | G, R | 1 | `CELL FAILED: …` |
| a named series' cell can open its pull request | ride-logs | oracle | feedback-triage | claude | r9 | — | 0 | as recorded | gateway claude | retro-feedback-triage-r9 | named | G, O | 0 | `cell self-check: …` |
| ⚖ a cross-review has a task key of its own and ends with a review | ride-logs | platform | — | goose | — | twenty lines x | 0 | the review log | gateway goose | retro-r18-xrev | own | G, O | 0 | `cell self-check: … a review (23207 bytes)` |
| ⚖ a cross-review whose ride printed a report and no review fails | ride-logs | platform | — | goose | — | twenty lines x | 0 | as recorded | gateway goose | retro-r18-xrev | own | G, O | 1 | `CELL FAILED: …` |
| ⚖ a review of one content line is a review | ride-logs | platform | — | goose | — | twenty lines x | 0 | the review log, the block cut after its first content line (its first 4 lines stay) | gateway goose | retro-r18-xrev | own | G, O | 0 | `cell self-check: … a review (216 bytes)` |
| ⚖ a review of headings alone is none | ride-logs | platform | — | goose | — | twenty lines x | 0 | the review log, the block cut to its 10 lines that start with `#` | gateway goose | retro-r18-xrev | own | G, O | 1 | `CELL FAILED: …` |
| ⚖ a named series' cross-review keeps the read-only token | ride-logs | oracle | feedback-triage | claude | r9 | twenty lines x | 0 | the review log | gateway claude | retro-feedback-triage-r9-xrev | own | G, O | 0 | `cell self-check: … a review (23207 bytes)` |
| ⚖ a report under the floor is not reviewed | — | platform | — | goose | — | nineteen lines x | — | — | none | — | — | — | 1 | `CELL FAILED: …` |
| ⚖ a review that names no file is not reviewed | — | platform | — | goose | — | no file | — | — | none | — | — | — | 1 | `CELL FAILED: …` |
| an empty cell rides nothing and succeeds | — | platform | — | empty | r18 | — | — | — | none | — | — | — | 0 | — |
| ⚖ a model is refused before the bundle is read | — | platform | — | claude:opus | no file | — | — | — | none | — | — | — | 2 | `CELL REFUSED: …` |
| a model is refused off the platform stack too | — | oracle | — | claude:sonnet | r9 | — | — | — | none | — | — | — | 2 | `CELL REFUSED: …` |
| ⚖ a harness with no ride command is refused before the gateway is asked | — | platform | — | opencode | r18 | — | — | — | none | — | — | — | 2 | `CELL REFUSED: …` |
| ⚖ a harness with no ride command is refused off the platform stack too | — | oracle | — | opencode | r9 | — | — | — | none | — | — | — | 2 | `CELL REFUSED: …` |
| an unknown stack is refused | — | circles | — | claude | r18 | — | — | — | none | — | — | — | 2 | `CELL REFUSED: …` |
| a refused run id fails the run | — | platform | — | claude | r0 | — | — | — | none | — | — | — | 1 | `CELL FAILED: …` |
| a bundle that is not there fails the run | — | platform | — | claude | no file | — | — | — | none | — | — | — | 1 | `CELL FAILED: …` |
| a bundle that holds no object fails the run | — | platform | — | claude | a list | — | — | — | none | — | — | — | 1 | `CELL FAILED: …` |
| the longest ride command of a claude cell rides | ride-logs | platform | — | claude | r18, 97 972 bytes | — | 0 | as recorded | gateway claude | retro-r18 | own | G, O | 0 | `cell self-check: …` |
| a ride command of the ceiling is refused before any hand-off | — | platform | — | claude | r18, 97 973 bytes | — | — | — | none | — | — | — | 1 | `CELL FAILED: …`, the inputs named |
| a bundle of 100 000 bytes is over the ceiling before any hand-off | — | platform | — | claude | r18, 100 000 bytes | — | — | — | none | — | — | — | 1 | `CELL FAILED: …`, the inputs named |

> Legend: every row is one run with `--stack <stack> --cell <cell> --log <log>`, where a file `<log>` that holds the entry as recorded stands before the run, and `--series`, `--bundle` and `--review` each added where its cell is not `—`; `empty` = an empty value. The templates, both sources and their texts are the first table's; the one committed report is `platform-r17`. `evidence`: `r<N>` = a bundle file that holds `{"run_id": "r<N>"}`; with a size, the same object with a second key, `pad`, whose value of letters `x` fills the file, as `json.dumps` writes it, to that size; `a list` = it holds `[]`; `no file` = the path names none. With these templates a bundle of 97 972 bytes makes a ride command of 131 068 bytes and one of 97 973 bytes a command of 131 072 bytes: base64 grows by four bytes at a time, so no `claude` command lies between the two. `review`: `<n> lines x` = a file of that many lines, each `x`; `no file` = the path names none. In every row the command's environment also holds `RETRO_GH_SECRET=retro-git`, `RETRO_PG_SECRET=pg`, `RETRO_OPENROUTER_SECRET=k` and `AGENT_GATEWAY=off`. `hand-off exits` = the exit code of the hand-off; `—` = none is made. A hand-off that exits `75` prints the one line `gateway admission refused rc=2`; every other prints the entry `input` names. `handoffs?`: `gateway <h>` = the launcher is started once, with `AGENT_GATEWAY=sessions` and `AGENT_GATEWAY_ROLE=retro`, no `AGENT_GATEWAY_FALLBACK_EXIT`, `--harness <h>`, no `--model` and no `--openrouter-secret`; `none` = it is not started. Its first argument is the ride namespace: `openrouter-operator` for `platform`, `oracle-fleet` for `oracle`; `circles` is a stack that has none. `task?` = the `--task` of the start. `env?`: `own` = the launcher gets `RETRO_GH_SECRET=retro-git` and `RETRO_PG_SECRET=pg` and no `AGENT_PR_OPEN`; `named` = it gets `AGENT_PR_OPEN=1` and `RETRO_PG_SECRET=pg` and no `RETRO_GH_SECRET`. `log?` = what the file `<log>` holds after the run, in order: `G` = the command's line, `R` = the refusal's line, `O` = the text `input` names; `—` = there is no file. `exit?` = the command's exit code. `says?`: `cell self-check: …` = the last stdout line is `cell self-check: <cell> produced a report (23207 bytes)`; `cell self-check: … a review (<n> bytes)` = it is `cell self-check: <cell> produced a review (<n> bytes)`; `CELL FAILED: …` and `CELL REFUSED: …` = the last stderr line starts so, and where a hand-off exited with another code than `0` it holds that code; `the inputs named` = that line also holds `r18`, the size of the brief, `the bundle`, `--deep-dive-k`, `the harness excerpts` and `the reviewed report`; `—` = no line starts in any of the three ways.

#### Which arguments are a usage error?

| description | world | arguments | exit? | says? | log? |
|---|---|---|---|---|---|
| an argument the command does not know | — | `--log <log> --stack platform --cell claude --bundle b --nope` | 2 | `CELL REFUSED: …` | as it was |
| an argument cut short | — | `--log <log> --stack platform --cell claude --bund b` | 2 | `CELL REFUSED: …` | as it was |
| an argument without its value | — | `--log <log> --stack platform --cell claude --bundle` | 2 | `CELL REFUSED: …` | as it was |
| no stack | — | `--log <log> --cell claude --bundle b` | 2 | `CELL REFUSED: …` | as it was |
| no cell | — | `--log <log> --stack platform --bundle b` | 2 | `CELL REFUSED: …` | as it was |
| neither a bundle nor a review | — | `--log <log> --stack platform --cell claude` | 2 | `CELL REFUSED: …` | as it was |
| a named series' cross-review without a bundle | — | `--log <log> --stack oracle --series t --cell claude --review r` | 2 | `CELL REFUSED: …` | as it was |
| a cell with an empty model | — | `--log <log> --stack platform --cell claude: --bundle b` | 2 | `CELL REFUSED: …` | as it was |
| a series of other characters | — | `--log <log> --stack oracle --series A_b --cell claude --bundle b` | 2 | `CELL REFUSED: …` | as it was |
| a deep dive of zero | — | `--log <log> --stack platform --cell claude --bundle b --deep-dive-k 0` | 2 | `CELL REFUSED: …` | as it was |
| a deep dive that is no whole number | — | `--log <log> --stack platform --cell claude --bundle b --deep-dive-k 3.5` | 2 | `CELL REFUSED: …` | as it was |
| no log | — | `--stack platform --cell claude --bundle b` | 2 | `CELL REFUSED: …` | as it was |

> Legend: every row is one run of the command with the row's `arguments`; `<log>` is a path, and in the row that does not give it to the command the file stands all the same; no file `b` or `r` exists, and the file `<log>` holds the line `earlier` before the run. No row starts the launcher. `says?` is as in the legend above. `log?`: `as it was` = the file `<log>` holds that line and nothing else after the run.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-CELL-RUN.md"

</details>
