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
[UC-1](use-cases/uc-1-weekly-series.md) steps ②–③.

## Interface — the machine half

**[`cell.schema.json`](cell.schema.json)** — the CLI, the exit codes, the ride-log lines other steps read.

| Requirement | Governs (schema) | Exit | Status |
|---|---|---|---|
| [RETRO-CELL-PATH](#retro-cell-path) | `cli.cell`, `$defs.dispatch_line`, `$defs.old_proxy_line` | `2` model on platform / no transition model | 🚧 WIP → #4326 — no evidence pipeline yet (world: none; comparison: the `retro-cell-path` and `retro-gateway-cell` clauses of `agents/retro-session.sh`); `⚑ gap (2026-11-07, spike PR #3147 → work #4326)`: 13 old self-routing sites remain on the transition path ([§Self-routing](#self-routing-left-on-the-transition-path)) |
| [RETRO-CELL-KEY](#retro-cell-key) | `$defs.key_cr` | `1` no key, no ride | 🚧 WIP → #4326 — no evidence pipeline yet (fixture: `retro-key`); `⚑ gap (2026-11-07, spike PR #3147 → work #4326)`: old-proxy only — the gateway cell holds no key; deleted with the old proxy |
| [RETRO-CELL-PAYLOAD](#retro-cell-payload) | `cli`, `exit` | `1` over the argv ceiling | 🚧 WIP → #4326 — no evidence pipeline yet (fixture: `argv-payload/retro-handoff`, a launch-island family) |
| [RETRO-CELL-RUNID](#retro-cell-runid) | `$defs.run_id`, `$defs.task_key` | `1` invalid frozen run id | 🚧 WIP → #4326 — no evidence pipeline yet (world: none; comparison: the `retro-window-run-id` lines of `agents/retro-session.sh`) |
| [RETRO-REPORT-FLOOR](#retro-report-floor) | `$defs.report_floor` | `1` with one reason line | 🚧 WIP → #4326 — no evidence pipeline yet (world: `ride-logs`; comparison: `retro-cell-report`) |
| [RETRO-CELL-SELFCHECK](#retro-cell-selfcheck) | `$defs.cell_step` | `1` no report | 🚧 WIP → #4326 — no evidence pipeline yet (world: `ride-logs`; comparison: `retro-cell-report`) |

## Flow overview

```mermaid
flowchart LR
  B["bundle.json → checkout source_revision"] --> A["retro-session.sh: brief from the template"]
  A --> G{"argv ceiling"}
  G -->|over| R1["exit 1, no pod"]
  G --> P{"stack = platform?"}
  P -->|yes| GW["POST /sessions role retro\n(via agent-session.sh)"]
  GW -->|rc 75: refused / fail-closed| OP
  P -->|no| OP["old proxy: transition model,\nown capped key"]
  GW --> L["ride log"]
  OP --> L
  L --> S{"report floor"}
  S -->|no report| F["cell FAILED (continueOn)"]
  S --> OK["cell Succeeded"]
  click P href "#retro-cell-path" "RETRO-CELL-PATH" _self
  click GW href "#retro-cell-path" "RETRO-CELL-PATH" _self
  click OP href "#retro-cell-key" "RETRO-CELL-KEY" _self
  click G href "#retro-cell-payload" "RETRO-CELL-PAYLOAD" _self
  click A href "#retro-cell-runid" "RETRO-CELL-RUNID" _self
  click S href "#retro-report-floor" "RETRO-REPORT-FLOOR" _self
  click F href "#retro-cell-selfcheck" "RETRO-CELL-SELFCHECK" _self
```

## RETRO-CELL-PATH

A cell is a harness (`claude`, `goose`). On the platform stack it is ONE `POST /sessions` admission
for role `retro` — `AGENT_GATEWAY=sessions AGENT_GATEWAY_ROLE=retro` handed to `agent-session.sh`
with `--harness` (the ride command is harness-literal, so the harness narrows the walk to its
dialect) and no model, no key; the caller is the retro pod's projected ServiceAccount token (audience
`agent-gateway`), granted role `retro` and the bind into `openrouter-operator` by the gateway
policy's `callers`. A platform cell that names a model (`claude:opus`) is refused before anything is
assembled. A defer exits like any failed hand-off (unverified — expected to hold; the hand-off answers the cell an exit code, not a defer). Exit 75 from the hand-off (a refusal before any
request, or a fail-closed admission) is the transition fallback: the cell rides the old proxy on its
harness's transition model (`claude` → `opus`, `goose` → `deepseek/deepseek-v4-pro`). Off-platform
stacks ride the old proxy directly — a bare harness on its transition model, `<harness>:<model>` as given. A harness with no transition model and no model is refused with exit 2: off-platform before any hand-off, and ⚖ on the platform stack after the hand-off's exit 75, when the fallback would need the model: the platform stack hands a bare harness to the gateway whatever its name (the option not taken: exit 1, as a failed hand-off exits). The cross-review leg (`--review`) takes the same path with task `retro-rN-xrev` (unverified off the gateway path — expected to hold).

**World:** none — every input is a cell of the row, and `—` in `world` = the row runs in no world. `STACK` is the stack and `CELL` the cell as given (`<harness>` or `<harness>:<model>`). `REVIEW` is the report a cross-review leg reads; `—` = no `--review`. `run_id` is the cell's run id ([RETRO-CELL-RUNID](#retro-cell-runid)). `HANDOFF_RC` is the exit code the gateway hand-off answers; `—` = no gateway hand-off is made. `path?` lists the hand-offs the cell decides, in order: `gateway` = the gateway hand-off with role `retro`, for the row's harness and task; `old-proxy h/m` = the cell rides the old proxy next with `--harness h --model m`; `none` = refused before any hand-off, and `task?` is then `—`; otherwise `task?` is `retro-rN`, rN being `run_id`, with `-xrev` appended under `--review`. `rc?` is `2` on a refusal, the gateway hand-off's exit code when that is not 75, and `0` where the row reaches the old proxy: the old-proxy hand-off is not this requirement's, and its exit code has no row here.

| description | world | STACK | CELL | REVIEW | run_id | HANDOFF_RC | path? | task? | rc? |
|---|---|---|---|---|---|---|---|---|---|
| gateway-claude | — | platform | claude | — | r10 | 0 | gateway | retro-r10 | 0 |
| gateway-goose-review | — | platform | goose | `docs/agents/retros/x.md` | r10 | 0 | gateway | retro-r10-xrev | 0 |
| gateway-handoff-fails | — | platform | claude | — | r10 | 1 | gateway | retro-r10 | 1 |
| ⚖ gateway-fallback-claude | — | platform | claude | — | r10 | 75 | gateway, then old-proxy claude/opus | retro-r10 | 0 |
| gateway-fallback-goose | — | platform | goose | — | r10 | 75 | gateway, then old-proxy goose/deepseek/deepseek-v4-pro | retro-r10 | 0 |
| ⚖ platform-model-refused | — | platform | claude:opus | — | r10 | — | none | — | 2 |
| oracle-bare-harness | — | oracle | goose | — | r10 | — | old-proxy goose/deepseek/deepseek-v4-pro | retro-r10 | 0 |
| oracle-pinned | — | oracle | claude:sonnet | — | r10 | — | old-proxy claude/sonnet | retro-r10 | 0 |
| oracle-unknown-harness | — | oracle | opencode | — | r10 | — | none | — | 2 |
| ⚖ gateway-fallback-unknown-harness | — | platform | opencode | — | r10 | 75 | gateway | retro-r10 | 2 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-CELL-PATH.md"

</details>

### Self-routing left on the transition path

The redrawn contract is the gateway's: the caller names a role and a harness, the gateway names the
model, the rail and the credential. What the retro still decides itself, on the old-proxy branch
(off-platform stacks and the rc-75 fallback), counted on `island/retro` 2026-11-07 — executable lines
only:

| site | where | what the caller decides |
|---|---|---|
| `<harness>:<model>` cell syntax | `retro-session.sh:74-75` | the model, from the cell string |
| `retro_fallback_model` | `retro-session.sh:91-97` (2 model literals: `opus`, `deepseek/deepseek-v4-pro`) | the transition model per harness |
| fallback call sites | `retro-session.sh:99`, `:238` | when the transition model applies |
| `resolve-model.sh --role retro --class audit` | `retro-session.sh:250` | the old `/route` lookup, short-circuited by `--model` |
| rail by harness (`claude` = subscription, no key) | `retro-session.sh:265` | the rail |
| the key mint (`estimate_budget.py --label agent-budget/xs`, `OpenRouterKey` apply + wait) | `retro-session.sh:286-381` | the credential and its cap |
| `RETRO_OPENROUTER_SECRET` pass-through | `retro-session.sh:269`, `:385` | a pinned credential |
| `--model` to the launcher | `retro-session.sh:387` | the model |
| `retroKeySecret` parameter | `retro-argo.yaml:101`, `:367` | a pinned credential |
| the `subscription-capacity` semaphore | `retro-argo.yaml:313` | capacity — the FU-088 claude slot pool, held by BOTH cells (the gateway already admits on capacity) |
| the old-proxy `served_model` branch | `retro-argo.yaml` harvest, `served_model()` | reading the model off the old proxy's line |

Together: 13 sites, 2 model literals. All leave with the old proxy (FU-270's transition table "is
deleted with the old proxy"). Unverified — expected: zero on the gateway branch, which passes only
`--harness`, `--task`, `--run`.

## RETRO-CELL-KEY

On the old-proxy branch a non-subscription cell rides an `OpenRouterKey` it mints for itself — one per
(run, cell), forced to tier `xs` / `budgetUSD: 0.5` (the lane's measured $0.02–0.08 per cell × the
estimator's ×2.0 buffer, never the estimator's fixer-shaped band) — deleting any same-named CR first
(OpenRouter's PATCH cannot extend a key's expiry), reading `secretName` out of the emitted CR, and
waiting up to 120 s for `.status.openrouter.hash` before the hand-off. ⚖ There is no fallback: a mint
that fails ends the ride; the stack fixer's standing key is never spent. A `claude` cell mints
nothing (subscription); `RETRO_OPENROUTER_SECRET` pins a pre-minted key and mints nothing.

**World: [key-world](worlds/README.md)** — `STACK=oracle`, run `r4`, `CELL=goose` unless a row overrides; the stubbed `kubectl` applies the CR and answers `.status.openrouter.hash` on the first read. `—` in `RETRO_OPENROUTER_SECRET` = unset; `—` in `cr_shape` and `budgetUSD?` = no CR is emitted. `cr_shape` is the form of the OpenRouterKey CR the cell's key-mint step emits and then reads back (the stubbed `kubectl apply` input): `inline` = flow-style `metadata` on one line with `name` first, `block` = the same CR with `metadata` rewritten to block style, `labels before name` = flow-style `metadata` on one line with the `labels` key before `name`.

| description | world | CELL | RETRO_OPENROUTER_SECRET | cr_shape | minted? | budgetUSD? | handoff_secret? |
|---|---|---|---|---|---|---|---|
| minted | key-world | goose | — | inline | yes | 0.5 | the CR's `secretName` |
| minted-block-style | key-world | goose | — | block | yes | 0.5 | the CR's `secretName` |
| minted-labels-first | key-world | goose | — | labels before `name` | yes | 0.5 | the CR's `secretName` |
| pinned | key-world | goose | a Secret name | — | no | — | that Secret |
| subscription | key-world | claude | — | — | no | — | none |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-CELL-KEY.md"

</details>

## RETRO-CELL-PAYLOAD

The brief travels base64-encoded inside the ONE `--run` argument handed to `agent-session.sh`, so the
hand-off is refused before any pod is created when that argument would exceed Linux's per-string
ceiling (131 072 bytes, `agents/argv-guard.sh`), naming the run and the brief and the growable inputs
(`--deep-dive-k`, the harness excerpts, the reviewed report). Unverified here — the row lives in the
launch island's `argv-payload/retro-handoff` family.

> **External:** MUST — [Linux execve(2) · NOTES § Limits on size of arguments and environment, MAX_ARG_STRLEN](https://man7.org/linux/man-pages/man2/execve.2.html#NOTES) (32 × page size per string).

## RETRO-CELL-RUNID

The cell's run id is the frozen bundle's `run_id` when present (it must match `r[1-9][0-9]*` as a whole, else the cell refuses with exit 1 and no run id), so a report PR still unmerged when a retry fires keeps its number; only an invocation with no frozen run id (no bundle, or a bundle without a `run_id`) takes the counted one: the number after the last committed report of the series (unverified — expected to hold; the count is an input of every row). The task key is `retro-rN` for the stack's own series and `retro-<series>-rN` for a named one, with `-xrev` appended on a cross-review (unverified for a named series' cross-review — expected to be `retro-<series>-rN-xrev`; no row), ⚖ rN being the cell's run id, so two series never share a transcript prefix (unverified — expected to hold; no row reads a prefix).

**World:** none — every input is a cell of the row, and `—` in `world` = the row runs in no world. `bundle_run_id` is the frozen bundle's `run_id`; `—` = no frozen run id (no bundle, or a bundle without a `run_id`). `counted_run_id` is the run id counted from the committed reports. `series` names a named series; `—` = the stack's own series. `review` says whether the leg is a cross-review. `—` in `RUN_ID?` and in `task_key?` = the cell refuses: no run id and no task key. `rc?` is this requirement's refusal only: `1` when the frozen run id is refused, else `0` (a leg refused for another reason, such as a retro leg with no bundle, has no row here).

| description | world | bundle_run_id | counted_run_id | series | review | RUN_ID? | task_key? | rc? |
|---|---|---|---|---|---|---|---|---|
| ⚖ the frozen run id wins | — | r99 | r6 | — | no | r99 | `retro-r99` | 0 |
| an injected run id is refused | — | `r99; malicious` | r6 | — | no | — | — | 1 |
| no frozen run id | — | — | r6 | — | no | r6 | `retro-r6` | 0 |
| a run id of zero is refused | — | r0 | r6 | — | no | — | — | 1 |
| ⚖ a named series has its own key | — | r99 | r6 | feedback-triage | no | r99 | `retro-feedback-triage-r99` | 0 |
| a cross-review | — | — | r6 | — | yes | r6 | `retro-r6-xrev` | 0 |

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

The island's floor is the command `python3 -m retro_island.report_floor <in> <out> <log|report>`, with `islands/retro/src` on `PYTHONPATH`: the arguments of `agents/retro-report-floor.sh`, so that a caller switches by its command alone. It yields what the table above yields for the text of the file `<in>` and the kind given. A report is written to the file `<out>`, replacing what it held, and the command exits `0` with nothing on stderr. A reason is printed as the one stderr line and the command exits `1`, and `<out>` is not written. ⚖ An `<in>` that names no file is `empty` (the option not taken: a usage error, exit `2`, which the harvest would read as a crash instead of a dead cell's reason line). Fewer than three arguments is usage: one stderr line that names `<log|report>`, exit `2`, nothing written. ⚖ The command is a module of its own (the option not taken: an action of `retro_island.pipeline`, whose actions work on the store; the floor reads and writes the two files it is given). Unverified — expected to hold; no column reads it: that nothing is printed on stdout; that an `<out>` holding a file before a run that exits `1` keeps it; a third argument that is neither `log` nor `report` (expected: usage, exit `2`).

#### Does the command write the report?

| description | world | input | kind | out? | stderr? | exit? |
|---|---|---|---|---|---|---|
| a log with a report writes the block | ride-logs | as recorded | log | the block | — | 0 |
| a log with no markers writes nothing | ride-logs | cut before the `BEGIN-RETRO-REPORT` line (10 lines stay) | log | — | `no-markers` | 1 |
| one content line under the floor writes nothing | ride-logs | the block cut after its 19th content line (its first 22 lines stay) | log | — | `under-floor: 19 content lines < 20` | 1 |
| a report declared as a report is written as it is | ride-logs | the block alone: the two marker lines and every line outside them removed | report | the input | — | 0 |
| ⚖ an input that names no file is empty | ride-logs | the file removed | log | — | `empty` | 1 |
| a missing argument is usage | ride-logs | as recorded | — | — | a usage line | 2 |

Legend: every row runs the command once, `<in>` = a file that holds the entry's `body` with the change the `input` cell names (`the file removed` = `<in>` names a path where no file exists), `<out>` = a path in a directory that exists, where no file exists before the run. `input` is as in the table above. `kind` = the third argument; `—` = the command is given `<in>` and `<out>` only. `out?` = what the file `<out>` holds after the run: `the block` and `the input` as in `report?` above; `—` = no file exists at `<out>`. `stderr?` = the command's whole stderr, one line; `—` = nothing; `a usage line` = one line that names `<log|report>`. `exit?` = the command's exit code.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-REPORT-FLOOR.md"

</details>

## RETRO-CELL-SELFCHECK

The `retro-cell` step runs under `pipefail` (a session that died fails the step: a ride that exits non-zero is a failed step, whatever its log holds, and the floor does not run) and then checks its OWN ride log with the report floor: no report → the step fails with the floor's reason, even when the ride exited 0 (a session that died clean); a report → the step succeeds. The floor reads the log as [RETRO-REPORT-FLOOR](#retro-report-floor)'s kind `log`: a log that does not hold both marker lines gives `no-markers`; a block that holds no line gives `empty`; any other block of N content lines (lines that are neither blank nor start with `#`), N under 20, gives `under-floor: N content lines < 20`; and a log that holds both marker lines and a block of 20 or more content lines holds a report. The DAG's `continueOn {failed, error}` keeps the sibling cell and the harvest running, and the ride log is still an artifact (unverified — expected to hold; the DAG is not this step's, no row). A single-cell series' empty `harnessB` leg is a no-op that starts no ride and succeeds — no report is its contract (unverified — expected to write no log; no row reads a log's absence).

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
