---
id: EP-GUARD
use-cases: [UC-1]
schema: guard.schema.json
---
# The guard step — may this series ride this week?

*Is there work worth two paid rides, and is the ride namespace free?* The first step of every run of
the `retro-session` WorkflowTemplate ([`retro-argo.yaml`](../../../agents/coordinator/retro-argo.yaml)
`templates[guard]`). Its consumers are the DAG (the `quiet` output parameter gates both cells and the
harvest), the cells and the harvest (the `evidence` artifact — the [frozen bundle](glossary.md#frozen-bundle)),
and the overdue belt (a quiet week pushes `retro_report_last_success_timestamp` under
`outcome=quiet`). [UC-1](use-cases/uc-1-weekly-series.md) step ①.

## Interface — the machine half

**[`guard.schema.json`](guard.schema.json)** holds the workflow parameters the guard reads, the
Prometheus answer it parses, its outputs and its exit codes.

| Requirement | Governs (schema) | Exit / outcome | Status |
|---|---|---|---|
| [RETRO-GUARD-BUSY](#retro-guard-busy) | `params.stack`, `exit` | `1` refused (busy or unverifiable) | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `agents/retro-project.sh`, the stack's namespace; no replay family holds the probe) |
| [RETRO-GUARD-LEDGER](#retro-guard-ledger) | `params.minWindowTasks`, `outputs.quiet`, `exit`, `$defs.prepare_exit` | `prepare` `0` fire · `3`→quiet · any other → step `1` fail | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-quiet-guard` rows `prepare-*`, and `prepare` of `agents/retro_pipeline.py` for the floor) |
| [RETRO-GUARD-EXPR](#retro-guard-expr) | `params.guardExpr`, `$defs.prometheus_response`, `exit` | verdict `0` fire · `3` quiet · `1` fail → step `0` continue · `1` fail | 🚧 WIP → #5020 — no evidence pipeline yet (world: `prom-instant`; comparison: `retro-quiet-guard` rows `expr-*`) |
| [RETRO-GUARD-QUIET](#retro-guard-quiet) | `outputs.quiet`, `outputs.evidence`, `$defs.quiet_push` | `0` quiet · `1` push failed | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-quiet-guard` rows `quiet-push-*`, `expr-quiet`) |
| [RETRO-GUARD-RUN](#retro-guard-run) | `cli`, `outputs.quiet`, `outputs.evidence`, `exit`, `$defs.guard_query`, `$defs.probe` | `0` fire, or a quiet week pushed · `1` refused or failed | 🚧 WIP → #5020 — no evidence pipeline yet (world: `prom-instant`; comparison: `retro-quiet-guard`) |

## Flow overview

```mermaid
flowchart LR
  B{"ride namespace busy?"} -->|busy / unreadable| F1["exit 1 — refused"]
  B --> G{"guardExpr set?"}
  G -->|no| L["ledger guard:\nprepare --min-tasks"]
  G -->|yes| E["PromQL guard:\nretro_guard_expr.py"]
  E -->|fire| N["prepare --no-ledger"]
  L --> V{"verdict"}
  E -->|quiet / fail| V
  V -->|0| O["quiet=false, bundle → cells"]
  V -->|3| Q["quiet push, quiet=true"]
  V -->|any other| F2["exit 1 — failed run"]
  N -->|0| O
  N -->|any other| F2
  click B href "#retro-guard-busy" "RETRO-GUARD-BUSY" _self
  click L href "#retro-guard-ledger" "RETRO-GUARD-LEDGER" _self
  click E href "#retro-guard-expr" "RETRO-GUARD-EXPR" _self
  click Q href "#retro-guard-quiet" "RETRO-GUARD-QUIET" _self
```

## RETRO-GUARD-BUSY

Both cells ride the stack's fixer namespace (the `PROJECT` that
[`retro-project.sh`](../../../agents/retro-project.sh) maps the stack to: `platform` → `openrouter-operator`,
`oracle` → `oracle-fleet`, `sleep` → `sleep-tracking`) and may hold its WIP slot, so the guard refuses
while any `app=agent-session` pod is listed there, whatever its phase. Only that one namespace is probed — a busy fixer in a
sibling namespace of the same stack (for `platform`, `homelab` is one) never refuses the run. A probe that fails counts as busy, never
as idle. A refusal fails the workflow visibly (exit 1). An unknown stack fails the same way.

The guard names the ride namespace from the stack and asks one probe for it: the list of the pods labelled `app=agent-session` in that namespace, one pod a line of the probe's stdout (today `kubectl get pods -n <namespace> -l app=agent-session --no-headers`). The probe answers with an exit code and its stdout. The namespace is busy when the exit code is not 0, or when stdout holds a line that is not empty. The guard reads nothing else of the probe: what it writes to stderr decides nothing. A busy namespace refuses the run: the guard step exits 1 before any verdict. An idle one lets the guard go on to its verdict. For a stack the map does not hold the guard makes no probe and exits 1.

⚖ A pod counts whatever its phase: a finished pod that is still listed is busy (the option not taken: only a running or a pending pod counts, because a finished one holds no WIP slot. The guard would then read the phase out of each line, and today's guard counts every listed pod).

Unverified — expected to hold; no row: a stdout of spaces alone is busy (a line of spaces is a line that is not empty); a probe that never returns gives this requirement no answer to rule on — the time limit that ends it, and the exit code the step then has, are the guard command's ([RETRO-GUARD-RUN](#retro-guard-run)).

⚖ **World:** none — every input is a cell of the row, the probe's answer included (the option not taken: a recorded answer of the cluster. A recorded entry holds an HTTP status and a body, which a `kubectl` run does not answer). No replay family holds the probe; the comparison is the old member's map from a stack to its namespace, `agents/retro-project.sh`.

#### Is the ride namespace busy?

| description | world | stack | probe exit | probe stdout | probe stderr | pods in `homelab` | namespace? | probes? | rc? |
|---|---|---|---|---|---|---|---|---|---|
| idle ride namespace | — | platform | 0 | nothing | nothing | none | openrouter-operator | 1 | continue |
| a worker rides the ride namespace | — | platform | 0 | `running` | nothing | none | openrouter-operator | 1 | 1 |
| ⚖ the probe itself failed — busy, not idle | — | platform | 1 | nothing | `refused` | none | openrouter-operator | 1 | 1 |
| ⚖ a fixer in a sibling platform namespace does not refuse | — | platform | 0 | nothing | nothing | one running | openrouter-operator | 1 | continue |
| the stderr line of an empty list is not read | — | platform | 0 | nothing | `empty` | none | openrouter-operator | 1 | continue |
| ⚖ a finished pod that is still listed is busy | — | platform | 0 | `finished` | nothing | none | openrouter-operator | 1 | 1 |
| the oracle stack rides `oracle-fleet` | — | oracle | 0 | nothing | nothing | none | oracle-fleet | 1 | continue |
| the sleep stack rides `sleep-tracking` | — | sleep | 0 | `running` | nothing | none | sleep-tracking | 1 | 1 |
| an unknown stack fails before any probe | — | circles | — | — | — | none | — | 0 | 1 |

> Legend: `stack` = the workflow's `stack` (`params.stack` of [`guard.schema.json`](guard.schema.json)); `circles` is a stack that schema does not list and the map does not hold. `probe exit`, `probe stdout`, `probe stderr` = what the probe answers for the namespace it is asked for: its exit code and its two streams; `—` = no probe is made. In the two stream cells `nothing` = the stream is empty; `running` = the one line `agent-homelab-issue-1-r1   1/1   Running   0     5m`; `finished` = the one line `agent-homelab-issue-1-r1   0/1   Completed   0     2h`; `refused` = the one line `Error from server (Forbidden): pods is forbidden`; `empty` = the one line `No resources found in openrouter-operator namespace.` `pods in homelab` = the `app=agent-session` pods in the namespace `homelab`, a sibling of the platform stack's ride namespace: `none`, or `one running`; a probe asked for `homelab` answers with exit 0 and lists them on stdout (`one running` = the `running` line), and the probe cells are the answer for the ride namespace alone. `namespace?` = the namespace every probe of the row is asked for; `—` = none. `probes?` = the number of probes made. `rc?`: `continue` = the guard is not refused and goes on to its verdict; `1` = the guard step exits 1 (`exit` of the schema).

> **External:** kubectl prints "No resources found in <ns> namespace." to STDERR with exit 0 on an
> empty list — the probe reads stdout only (`retro-argo.yaml` guard comment, homelab#237; read live by island intake on 2026-12-24: `kubectl get pods -n openrouter-operator -l app=agent-session --no-headers` gave exit 0, an empty stdout and that line on stderr)

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-GUARD-BUSY.md"

</details>

## RETRO-GUARD-LEDGER

With `guardExpr` empty the guard is the `prepare` command with the floor, `python3 -m retro_island.pipeline prepare --series <series> --output <file> --min-tasks <minWindowTasks>` ([pipeline.md#retro-bundle-frozen](pipeline.md#retro-bundle-frozen) owns the command and what it freezes; the old member is `retro_pipeline.py prepare`, the comparison). The guard command starts it through the entry point ([RETRO-GUARD-RUN](#retro-guard-run)), which starts this command once `prepare` is on the entry point's list ([RETRO-SWITCH-SELECT](switch-over.md#retro-switch-select)) and the old member until then. The verdict is the command's exit code: `0` the window has at least `minWindowTasks` ledger tasks and rides; `3` it has 1 … `minWindowTasks`−1 and is a [quiet week](glossary.md#quiet-week); every other exit code is a failed run — including the `1` of a window with **zero** ledger tasks under a floor above 0, which is a dead ledger source, never a quiet week. A floor of `0` refuses nothing: a window with no task rides.

The guard step branches on the verdict. On `0` it writes the `quiet` output `false` and goes on: the bundle `prepare` wrote is the evidence, and the step exits 0. On `3` the run is a quiet week, and what the step writes, pushes and exits with is [RETRO-GUARD-QUIET](#retro-guard-quiet)'s. On every other exit code the step fails with exit 1 and writes no `quiet` output.

⚖ A failed `prepare` fails the step with exit 1, whatever its own exit code (the option not taken: the step exits with `prepare`'s code, as the old clause does. A usage error would then leave the step with 2, which `exit` of [`guard.schema.json`](guard.schema.json) does not list, and the workflow reads every exit code but 0 the same).

Unverified — expected to hold; no row: a `prepare` that a signal ends; a `minWindowTasks` other than `8` and `0`.

⚖ **World:** none — every input is a cell of the row or a constant its legend names, and `—` in `world` = the row runs in no world (the option not taken: a slice of the bucket's ledger recorded by island intake. A recorded week holds the tasks it happened to have, not a week of 0, 1 or 7 tasks). The old member's states are the comparison: the replay family `retro-quiet-guard`, rows `prepare-ok` and `prepare-fails`, and for the floor the `prepare` of `agents/retro_pipeline.py`.

#### What does the guard step do with `prepare`'s exit code?

| description | world | prepare exit | verdict? | QUIET? | rc? |
|---|---|---|---|---|---|
| prepare-ok | — | 0 | fire | false | 0 |
| prepare-fails | — | 1 | fail | — | 1 |
| ⚖ a usage error of prepare fails the step with 1 | — | 2 | fail | — | 1 |
| a quiet verdict is the quiet week's | — | 3 | quiet week | → | → |

> Legend: `prepare exit` = the exit code of the `prepare` command (`$defs.prepare_exit` of [`guard.schema.json`](guard.schema.json)). `verdict?` = what the step reads it as: `fire` = exit `0`, the window rides; `quiet week` = exit `3`; `fail` = every other exit code. `QUIET?` = the `quiet` output the step writes: `false`; `—` = it writes none. `rc?` = the guard step's exit code (`exit` of the schema): `0` = it goes on, `1` = it failed. `→` = the cell is [RETRO-GUARD-QUIET](#retro-guard-quiet)'s: that requirement says what a quiet week writes and exits with. Under this requirement a quiet verdict decides the verdict alone, neither a `quiet` output nor an exit code.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-GUARD-LEDGER.md"

</details>

The floor prepare applies, over the window's ledger tasks (`min_tasks` 8, the default):

#### Which verdict does the floor give?

| description | world | ledger_tasks | min_tasks | exit? |
|---|---|---|---|---|
| enough tasks ride | — | 8 | 8 | 0 |
| one task short of the floor is a quiet week | — | 7 | 8 | 3 |
| ⚖ a thin week is quiet and rolls forward | — | 3 | 8 | 3 |
| one task is a quiet week | — | 1 | 8 | 3 |
| ⚖ zero tasks is a dead ledger source, not quiet | — | 0 | 8 | 1 |
| a floor of 0 refuses nothing | — | 0 | 0 | 0 |

> Legend: every row is one run of the command `prepare --min-tasks <min_tasks> --output <file> --store <directory> --now 2026-09-28T05:00:00Z`, with no `--series`, `<file>` a path in a directory that exists where no file exists. Its window is `2026-09-21T00:00:00Z` to `2026-09-28T00:00:00Z`. The store directory holds three things: no checkpoint and no bundle; the activity state `{"version": 1, "events": [], "items": {}, "collected_until": "2026-09-28T00:00:00Z", "observed_at": "2026-09-28T05:00:00Z"}`, so the window is covered; and a `_ledger.jsonl` of `ledger_tasks` lines, an empty file for `0`. Each line is the row `{"ts": "2026-09-21T00:00:00Z", "key": "homelab#2001", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}], "total_cost_usd": 0.5}`, the first with that `key` and each next one with the number one higher, so each line is one task of the window. With the window covered, unpublished and without a bundle, the floor alone decides the exit code. `min_tasks` = the floor, the workflow's `minWindowTasks`. `exit?` = the command's exit code, the verdict.

## RETRO-GUARD-EXPR

A named series may guard on its own gauge instead of the ledger: `guardExpr` is one PromQL instant
query, written to yield a single 0/1 sample (`max(<gauge>) > bool <threshold>`). The guard queries
Prometheus once and the command `python3 -m retro_island.guard_expr` rules on the answer, given on stdin (the old member is [`retro_guard_expr.py`](../../../agents/retro_guard_expr.py), the comparison): any sample > 0 fires
(then `prepare --no-ledger` freezes the run's coordinates only); every sample 0 is a quiet week; no
sample, a non-`success` status, unparsable JSON, a malformed or NaN sample, or an unreachable
Prometheus fails the run. ⚖ An absent gauge is a broken exporter, never a quiet week — the same
reasoning as the ledger guard's zero-task rule, so `RetroReportOverdue` still pages.

The command reads its whole stdin as the answer's body and exits with the verdict: `0` fire, `3` a quiet week, `1` fail. ⚖ A `scalar` answer is read as its one sample (the option not taken: a `scalar` answer fails as an answer of the wrong shape). Stdin that holds nothing is unparsable, so a caller that pipes no answer gets a failure, never a quiet week. A fire prints one stdout line starting `guard: FIRE`; a quiet week one stdout line starting `GUARD REFUSED: quiet week`; a failure prints nothing on stdout and one stderr line starting `GUARD FAILED: `. A fire and a quiet week write nothing on stderr. ⚖ A fire and a quiet week report on stdout and a failure on stderr (the option not taken: every verdict on stderr — the guard step's log reads the same either way, and stdout carries no data a caller parses). The guard step branches on the exit code: a fire whose freeze (`prepare --no-ledger`) exits 0 writes the `quiet` output `false` and the step exits 0; a quiet week whose quiet push succeeds on its first attempt (`CURL_RC_1` `0`) writes `quiet` `true` and exits 0 (the push and its retry are [RETRO-GUARD-QUIET](#retro-guard-quiet)'s); a failing verdict, and an answer that never arrives or arrives with an HTTP error status (`curl -sf` fails before the command is started), exits the step 1 before the freeze, and no `quiet` output is written. Unverified — expected to hold; no row reads it: an answer of several samples (one sample > 0 among zeros fires); a malformed sample and a non-empty stdin that is not JSON (each fails); a `scalar` `0` (a quiet week); a `matrix` or `string` answer (fails); that the line a verdict prints is the only line on its stream.

**World: [prom-instant](worlds/README.md)** — `PROM_VALUE` names the recorded answer (`1`, `0`, `absent`, `error`: a Prometheus answer; `down`: no answer); `PREP_RC` and `CURL_RC_1` are the exit codes of the two steps that follow a verdict, the freeze and the first attempt of the quiet push; `prepare_called?` is the argument `prepare` was called with, or `no`; `—` is a step not reached (an input cell) or an output not written (`QUIET?`). The recorded entries hold: `1` = status 200 and a `success` answer of one vector sample of the value `1`; `0` = status 200 and a `success` answer of one vector sample of the value `0`; `absent` = status 200 and a `success` answer whose vector holds no sample; `error` = status 400 and a body whose `status` is `error`; `down` = no answer.

| description | world | PROM_VALUE | PREP_RC | CURL_RC_1 | QUIET? | prepare_called? | rc? |
|---|---|---|---|---|---|---|---|
| expr-fires | prom-instant | 1 | 0 | — | false | `--no-ledger` | 0 |
| expr-quiet | prom-instant | 0 | — | 0 | true | no | 0 |
| ⚖ expr-absent | prom-instant | absent | — | — | — | no | 1 |
| expr-error | prom-instant | error | — | — | — | no | 1 |
| expr-prom-down | prom-instant | down | — | — | — | no | 1 |

> Legend: `QUIET?` = the `quiet` output the guard step writes, `true` or `false`; `—` = none written. `prepare_called?` = as the World line says. `rc?` = the guard step's exit code (`exit` of [`guard.schema.json`](guard.schema.json)): `0` = continue, `1` = failed.

#### Which verdict does the command exit with?

| description | world | PROM_VALUE | stdin | exit? | stdout_starts? | stderr_starts? |
|---|---|---|---|---|---|---|
| ⚖ cmd-fires | prom-instant | 1 | the entry's body | 0 | `guard: FIRE…` | — |
| ⚖ cmd-quiet | prom-instant | 0 | the entry's body | 3 | `GUARD REFUSED: quiet week…` | — |
| ⚖ cmd-absent | prom-instant | absent | the entry's body | 1 | — | `GUARD FAILED: …` |
| cmd-error | prom-instant | error | the entry's body | 1 | — | `GUARD FAILED: …` |
| ⚖ cmd-scalar-fires | — | — | `{"status":"success","data":{"resultType":"scalar","result":[0,"1"]}}` | 0 | `guard: FIRE…` | — |
| cmd-nan | — | — | `{"status":"success","data":{"resultType":"vector","result":[{"metric":{},"value":[0,"NaN"]}]}}` | 1 | — | `GUARD FAILED: …` |
| ⚖ cmd-empty-stdin | — | — | nothing | 1 | — | `GUARD FAILED: …` |

> Legend: every row runs `python3 -m retro_island.guard_expr` once with the row's stdin and no arguments. `world`: `prom-instant` = stdin is the `body` of the recorded entry `PROM_VALUE` names ([worlds](worlds/README.md)); `—` = the row runs in no world and stdin is the `stdin` cell, `nothing` = an empty stdin; `—` in `PROM_VALUE` = no entry is read (`down`, which has no body, is the guard step's, in the table above). `exit?` = the command's exit code: `0` fire, `3` a quiet week, `1` fail (the three values of `$defs.verdict` of [`guard.schema.json`](guard.schema.json)). `stdout_starts?` and `stderr_starts?` = the start of the one line the command writes to that stream (`…` = any text follows); `—` = it writes nothing there.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-GUARD-EXPR.md"

</details>

## RETRO-GUARD-QUIET

A quiet verdict (exit 3 from either guard) is a clean, skipped run: the guard writes
`{"quiet": true}` as the evidence artifact and `true` to the `quiet` output, the cells and the harvest
are skipped by their `when`, nothing is published (the window rolls forward), and the guard pushes
`retro_report_last_success_timestamp <now>` to
`…/metrics/job/platform-retro/series/<series>/outcome/quiet`. The push is retried once after 3 s; a
push that still fails fails the guard, so the workflow phase and the overdue alert agree.

The guard writes both outputs before it pushes, so a guard whose push fails has written them. One attempt is one request: `POST http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/<series>/outcome/quiet` with the body `retro_report_last_success_timestamp <time>` and a line feed, `<time>` the time of that attempt in whole seconds since the epoch. An attempt has landed when the Pushgateway answers with a status from 200 to 299. Any other status, and no answer within 10 seconds, is a failed attempt. After a failed first attempt the guard waits 3 seconds and makes a second, with that attempt's own time. It never makes a third. With a landed attempt the guard step exits 0. When the second has failed too, it exits 1.

⚖ A status outside 200 to 299 is a failed attempt (the option not taken: only a request with no answer fails, as the step's `curl` without `--fail` has it today. A sample the Pushgateway refused would then count as pushed, and the workflow would read Succeeded beside the overdue alert that fires). It is the rule of the harvest's push ([RETRO-BELT](harvest.md#retro-belt)).

Unverified — expected to hold; no row: the status the Pushgateway gives a sample it takes (200 by its documentation; the rule above holds for any status from 200 to 299); the 10 seconds; that the cells and the harvest are skipped, which is the workflow's `when` and no code of the guard; the line feed that ends each output file; that both outputs are written before the push, an order the guard command holds ([RETRO-GUARD-RUN](#retro-guard-run)) — a case of this requirement reads what the outputs hold, not when they are written.

⚖ **World:** none — every input is a cell of the row, an attempt's answer included (the option not taken: a recorded answer of the Pushgateway. Recording one is a push to the live Pushgateway, a write that neither intake nor a ride makes). Every row starts at a quiet verdict, the ledger guard's or the PromQL guard's. The old member's states are the comparison: the replay family `retro-quiet-guard`, rows `quiet-push-ok`, `quiet-push-retry-ok`, `quiet-push-fails` and `expr-quiet`.

#### How often does the guard push, and what does it exit with?

| description | world | answer 1 | answer 2 | push_attempts? | waited? | landed? | QUIET? | evidence? | rc? |
|---|---|---|---|---|---|---|---|---|---|
| quiet-push-ok | — | 200 | — | 1 | — | yes | true | `{"quiet": true}` | 0 |
| quiet-push-retry-ok | — | no answer | 200 | 2 | 3 s | yes | true | `{"quiet": true}` | 0 |
| ⚖ quiet-push-fails | — | no answer | no answer | 2 | 3 s | no | true | `{"quiet": true}` | 1 |
| ⚖ a push the Pushgateway refuses is a failed attempt | — | 400 | 200 | 2 | 3 s | yes | true | `{"quiet": true}` | 0 |
| ⚖ a refusal after no answer fails the guard | — | no answer | 500 | 2 | 3 s | no | true | `{"quiet": true}` | 1 |
| any status from 200 to 299 has landed | — | 202 | — | 1 | — | yes | true | `{"quiet": true}` | 0 |

> Legend: `answer 1`, `answer 2` = what the Pushgateway answers the first, and the second, attempt: an HTTP status, or `no answer` (no answer within 10 seconds); `—` in `answer 2` = the second attempt is not made. `push_attempts?` = the number of requests sent. `waited?` = the wait between the two attempts; `—` = there is no second attempt and no wait. `landed?` = `yes` when an attempt has landed. `QUIET?` = what the `quiet` output holds (`outputs.quiet` of [`guard.schema.json`](guard.schema.json)). `evidence?` = the JSON value the evidence artifact holds (`outputs.evidence`). `rc?` = the guard step's exit code (`exit`): `0` = a clean, skipped run, `1` = the guard failed. ⚖ In the third row the option not taken is a failed guard that writes no output: the two files tell a reader of the failed step that the week was quiet and the push was lost.

#### What is sent?

| description | world | series | time 1 | time 2 | url? | body 1? | body 2? |
|---|---|---|---|---|---|---|---|
| the platform series, one attempt | — | platform | 1798002384 | — | `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/platform/outcome/quiet` | `retro_report_last_success_timestamp 1798002384` | — |
| a named series pushes under its own name, and a retry carries its own time | — | feedback-triage | 1798002384 | 1798002387 | `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/feedback-triage/outcome/quiet` | `retro_report_last_success_timestamp 1798002384` | `retro_report_last_success_timestamp 1798002387` |

> Legend: `series` = the series' name. `time 1`, `time 2` = the clock at the first, and the second, attempt, in whole seconds since the epoch; `—` in `time 2` = the first attempt landed and no second is made; where `time 2` is set, the first attempt got `no answer` (any failed answer gives the same cells). `url?` = the URL every attempt of the row is sent to, by `POST` (`$defs.quiet_push.url` of [`guard.schema.json`](guard.schema.json)). `body 1?`, `body 2?` = the body of the first, and the second, request: the line shown and a line feed (`$defs.quiet_push.body`); `—` = that request is not sent.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-GUARD-QUIET.md"

</details>

The belt that reads the push is [harvest.md#retro-belt](harvest.md#retro-belt).

## RETRO-GUARD-RUN

`python3 -m retro_island.guard --stack S [--series NAME] [--guard-expr Q] [--min-tasks N] --work DIR` is the guard step as one command. It joins the busy probe ([RETRO-GUARD-BUSY](#retro-guard-busy)), the verdict of the ledger guard ([RETRO-GUARD-LEDGER](#retro-guard-ledger)) or of the PromQL guard ([RETRO-GUARD-EXPR](#retro-guard-expr)), the freeze of the bundle and the quiet week ([RETRO-GUARD-QUIET](#retro-guard-quiet)). Its exit code is the guard step's: `0` or `1`.

The run's series is `--series`; with no `--series`, or an empty one, it is the stack's own series, named as the stack. With no `--guard-expr`, or an empty one, the guard is the ledger guard; otherwise it is the PromQL guard and `--guard-expr` is its query. `--min-tasks` is the floor the ledger guard hands `prepare`, `8` when it is not given. `--work` is a directory that exists. The command writes the `quiet` output to `<work>/quiet` and the evidence to `<work>/bundle.json`, each as its value and one line feed, and no other file there.

The run takes these steps in order, and the first that ends it ends it:

1. **The namespace.** The stack's ride namespace is the one RETRO-GUARD-BUSY names. For a stack it names none for, the run makes no probe and exits `1`.
2. **The probe.** One probe of that namespace, `kubectl get pods -n <namespace> -l app=agent-session --no-headers`. A busy namespace refuses the run: exit `1`, before Prometheus is asked and before the entry point is started. ⚖ A probe that has not ended after 30 seconds is a failed probe, so the namespace is busy (the option not taken: no limit, and a probe that hangs holds the step until the workflow's own deadline, two hours later).
3. **The verdict.** The ledger guard starts the entry point once, `islands/retro/bin/pipeline.sh prepare --series <series> --output <work>/bundle.json --min-tasks <N>`, and its exit code is the verdict as RETRO-GUARD-LEDGER reads it: `0` fire, `3` a quiet week, every other code a failed run. The PromQL guard first asks Prometheus once, `GET http://prometheus-operated.monitoring.svc.cluster.local:9090/api/v1/query` with the one parameter `query`, the guard's query. No answer within 20 seconds, or an answer whose status is not from 200 to 299, is a failed run: no verdict is taken and the entry point is not started. Otherwise the answer's body gets the verdict of RETRO-GUARD-EXPR. On a fire the guard starts the entry point once, `islands/retro/bin/pipeline.sh prepare --series <series> --output <work>/bundle.json --no-ledger`: exit `0` is a fire, every other exit code a failed run. On a quiet week or a failing verdict the entry point is not started.
4. **The end.** On a fire the run writes the `quiet` output `false` and exits `0`; the evidence is the bundle the entry point wrote to `<work>/bundle.json`. On a quiet week it writes the evidence `{"quiet": true}` and the `quiet` output `true`, then pushes as RETRO-GUARD-QUIET says, under the run's series, and exits `0` when an attempt has landed and `1` when none has. On a failed run it writes no file and exits `1`.

⚖ The freeze is started through the entry point, `islands/retro/bin/pipeline.sh` of the command's own checkout ([RETRO-SWITCH-SELECT](switch-over.md#retro-switch-select)), not called inside the command's process (the option not taken: the call inside the process. The fallback flag and the run report of the member `prepare` ([RETRO-SWITCH-REPORT](switch-over.md#retro-switch-report)) would then not reach the guard's freeze, and the guard could switch over only after `prepare` has).

⚖ After a fire of the PromQL guard, a freeze that exits `3` is a failed run, never a quiet week (the option not taken: `3` is read as a quiet week whichever guard ran, as the step's shell does today. The gauge has said that there is work, and a freeze without the ledger applies no floor that could say otherwise).

A run that a busy namespace refuses prints one stdout line that starts `GUARD REFUSED: ` and names the namespace. Every other run that exits `1` prints, as its last stderr line, one line that starts `GUARD FAILED: `. ⚖ An argument the command does not know, one without its value, a run without `--stack` or without `--work`, and a `--min-tasks` that is not digits alone (`cli.min_tasks` of [`guard.schema.json`](guard.schema.json)) are each such a failed run, exit `1`, before any probe (the option not taken: exit `2`, as the island's other commands give a usage error. `exit` of [`guard.schema.json`](guard.schema.json) lists `0` and `1`, and the workflow reads every code but `0` the same).

⚖ A run that exits `0`, a fire or a quiet week, prints no line that starts `GUARD REFUSED: ` and none that starts `GUARD FAILED: ` (the option not taken: a quiet week prints a line that starts `GUARD REFUSED: quiet week`, as the command of RETRO-GUARD-EXPR and the step's shell do today. A refusal and a quiet week would then start alike in the step's log, though one fails the workflow and the other does not).

Unverified — expected to hold; no row: the command line of the probe, and what stands before `prepare` on the entry point's, as the command starts them; the 30 and the 20 seconds; the rest of each line a run prints, and what else a fire or a quiet week prints; an argument the command does not know, one without its value, a run without `--stack` or without `--work`, and a `--min-tasks` that is not digits alone (each exit `1`, before any probe); a `--work` that is no directory (a failed run); that the outputs are written before the push; that no third file is written to `--work`; what the entry point leaves at `--output` when it fails, which the guard neither reads nor removes.

**World: [prom-instant](worlds/README.md)** for the rows that name it: the answer Prometheus gives the guard's query is the recorded entry `PROM_VALUE` names. A row takes the entry's `status` and `body` and nothing else of it: the entry's recorded `request` is not compared with the request the guard sends, so each entry answers the query `E` of the legend, and `error` stands for any answer with an error status. `1` = status 200 and a `success` answer of one vector sample of the value `1`; `0` = status 200 and a `success` answer of one vector sample of the value `0`; `absent` = status 200 and a `success` answer whose vector holds no sample; `error` = status 400 and a body whose `status` is `error`; `down` = no answer. A row whose `world` is `—` asks Prometheus nothing and runs in no world. ⚖ The probe's answer, the entry point's exit code and the Pushgateway's answers are cells of the row (the option not taken: recorded answers. A `kubectl` run answers with no HTTP status and body, a push to the live Pushgateway is a write nobody makes for a recording, and the entry point is the island's own). The old member's states are the comparison: the replay family `retro-quiet-guard`, all ten rows.

#### What does a run of the guard do?

| description | world | stack | series | guard-expr | min-tasks | probe | PROM_VALUE | prepare exit | answer 1 | answer 2 | probes? | queries? | prepare_args? | pushes? | quiet? | evidence? | rc? | says? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| a ledger week that rides | — | platform | — | — | — | idle | — | 0 | — | — | 1 | 0 | `--series platform --output <work>/bundle.json --min-tasks 8` | 0 | `false` | as prepare left it | 0 | — |
| ⚖ a quiet ledger week is written and pushed | — | platform | — | — | — | idle | — | 3 | 200 | — | 1 | 0 | `--series platform --output <work>/bundle.json --min-tasks 8` | 1 to platform | `true` | `{"quiet": true}` | 0 | — |
| a quiet week whose push fails twice fails the guard with both outputs written | — | platform | — | — | — | idle | — | 3 | no answer | no answer | 1 | 0 | `--series platform --output <work>/bundle.json --min-tasks 8` | 2 to platform | `true` | `{"quiet": true}` | 1 | `GUARD FAILED: …` |
| a failed prepare fails the guard and writes nothing | — | platform | — | — | — | idle | — | 1 | — | — | 1 | 0 | `--series platform --output <work>/bundle.json --min-tasks 8` | 0 | — | — | 1 | `GUARD FAILED: …` |
| a busy ride namespace refuses the run before any verdict | — | platform | — | — | — | running | — | — | — | — | 1 | 0 | not started | 0 | — | — | 1 | `GUARD REFUSED: …` |
| ⚖ a probe that has not ended after 30 seconds is busy | — | platform | — | — | — | no end | — | — | — | — | 1 | 0 | not started | 0 | — | — | 1 | `GUARD REFUSED: …` |
| an unknown stack fails before any probe | — | circles | — | — | — | — | — | — | — | — | 0 | 0 | not started | 0 | — | — | 1 | `GUARD FAILED: …` |
| the floor is handed to prepare as it is given | — | platform | — | — | 0 | idle | — | 0 | — | — | 1 | 0 | `--series platform --output <work>/bundle.json --min-tasks 0` | 0 | `false` | as prepare left it | 0 | — |
| an empty series and an empty query are the absent ones | — | platform | empty | empty | — | idle | — | 0 | — | — | 1 | 0 | `--series platform --output <work>/bundle.json --min-tasks 8` | 0 | `false` | as prepare left it | 0 | — |
| a named series whose gauge fires is frozen without the ledger | prom-instant | oracle | feedback-triage | `E` | — | idle | 1 | 0 | — | — | 1 | 1 | `--series feedback-triage --output <work>/bundle.json --no-ledger` | 0 | `false` | as prepare left it | 0 | — |
| ⚖ a named series' quiet week is pushed under its own name | prom-instant | oracle | feedback-triage | `E` | — | idle | 0 | — | 200 | — | 1 | 1 | not started | 1 to feedback-triage | `true` | `{"quiet": true}` | 0 | — |
| ⚖ the PromQL guard of a stack's own series pushes under the stack's name | prom-instant | oracle | — | `E` | — | idle | 0 | — | 200 | — | 1 | 1 | not started | 1 to oracle | `true` | `{"quiet": true}` | 0 | — |
| an absent gauge fails the guard | prom-instant | oracle | feedback-triage | `E` | — | idle | absent | — | — | — | 1 | 1 | not started | 0 | — | — | 1 | `GUARD FAILED: …` |
| an answer with an error status fails before any verdict | prom-instant | oracle | feedback-triage | `E` | — | idle | error | — | — | — | 1 | 1 | not started | 0 | — | — | 1 | `GUARD FAILED: …` |
| a Prometheus that gives no answer fails the guard | prom-instant | oracle | feedback-triage | `E` | — | idle | down | — | — | — | 1 | 1 | not started | 0 | — | — | 1 | `GUARD FAILED: …` |
| a fire whose freeze fails fails the guard | prom-instant | oracle | feedback-triage | `E` | — | idle | 1 | 1 | — | — | 1 | 1 | `--series feedback-triage --output <work>/bundle.json --no-ledger` | 0 | — | — | 1 | `GUARD FAILED: …` |
| ⚖ a freeze that exits 3 after a fire is a failed run, never a quiet week | prom-instant | oracle | feedback-triage | `E` | — | idle | 1 | 3 | — | — | 1 | 1 | `--series feedback-triage --output <work>/bundle.json --no-ledger` | 0 | — | — | 1 | `GUARD FAILED: …` |
| a busy namespace is refused before Prometheus is asked | — | oracle | feedback-triage | `E` | — | running | — | — | — | — | 1 | 0 | not started | 0 | — | — | 1 | `GUARD REFUSED: …` |

> Legend: every row is one run of `python3 -m retro_island.guard --stack <stack> --work <work>`, `<work>` an empty directory, with `--series <series>`, `--guard-expr <guard-expr>` and `--min-tasks <min-tasks>` each added where its cell is not `—`. In `series` and `guard-expr`, `—` = the argument is not given, `empty` = it is given with an empty value, and `E` = the query `max(g) > bool 604800`; in `min-tasks`, `—` = not given. `stack`: `circles` is a stack RETRO-GUARD-BUSY names no ride namespace for; the ride namespace of `platform` is `openrouter-operator`, that of `oracle` is `oracle-fleet`. `probe` = what the one probe answers: `idle` = exit code 0 and nothing on either stream; `running` = exit code 0 and the one stdout line `agent-homelab-issue-1-r1   1/1   Running   0     5m`; `no end` = it has not ended after 30 seconds; `—` = no probe is made. `PROM_VALUE` = the recorded entry that answers the query, as the World line gives it; `—` = Prometheus is not asked. `prepare exit` = the exit code of the entry point when it is started; `—` = it is not started. The entry point is stood in for: the stand-in exits with that code, and on `0` it writes the one line `frozen by the stand-in` to the path after `--output`; on any other code it writes nothing. `answer 1`, `answer 2` = what the Pushgateway answers the first, and the second, attempt of the quiet push: an HTTP status, or `no answer`; `—` = that attempt is not made. `probes?` = the number of probes made. `queries?` = the number of requests sent to Prometheus, each a `GET` of `$defs.guard_query.url` of [`guard.schema.json`](guard.schema.json) with `query` = `E`. `prepare_args?` = the arguments that follow `prepare` when the entry point is started, which happens once; `not started` = it is not started. `pushes?` = `0`, or `<n> to <series>`: `<n>` requests sent to the Pushgateway, each a `POST` to `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/<series>/outcome/quiet`. `quiet?` = what `<work>/quiet` holds after the run, without its line feed (`outputs.quiet`); `—` = the file does not exist. `evidence?` = what `<work>/bundle.json` holds after the run: `{"quiet": true}` = that JSON value, the quiet marker of `outputs.evidence`; `as prepare left it` = the file holds what the stand-in wrote, byte for byte (the stand-in's line stands for the bundle and is no bundle of `outputs.evidence`); `—` = the file does not exist. `rc?` = the command's exit code (`exit`). `says?`: `GUARD REFUSED: …` = stdout holds one line that starts `GUARD REFUSED: ` and names the ride namespace; `GUARD FAILED: …` = the last stderr line starts `GUARD FAILED: `; `—` = no line starts either way.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-GUARD-RUN.md"

</details>
