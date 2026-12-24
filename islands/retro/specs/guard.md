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
| [RETRO-GUARD-BUSY](#retro-guard-busy) | `params.stack`, `exit` | `1` refused (busy or unverifiable) | 🚧 WIP → #5020 — no evidence pipeline yet (no fixture: the busy probe sits above the `retro-quiet-guard` markers) |
| [RETRO-GUARD-LEDGER](#retro-guard-ledger) | `params.minWindowTasks`, `outputs.quiet`, `exit`, `$defs.prepare_exit` | `prepare` `0` fire · `3`→quiet · any other → step `1` fail | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-quiet-guard` rows `prepare-*`, and `prepare` of `agents/retro_pipeline.py` for the floor) |
| [RETRO-GUARD-EXPR](#retro-guard-expr) | `params.guardExpr`, `$defs.prometheus_response`, `exit` | verdict `0` fire · `3` quiet · `1` fail → step `0` continue · `1` fail | 🚧 WIP → #5020 — no evidence pipeline yet (world: `prom-instant`; comparison: `retro-quiet-guard` rows `expr-*`) |
| [RETRO-GUARD-QUIET](#retro-guard-quiet) | `outputs.quiet`, `outputs.evidence`, `$defs.quiet_push` | `0` quiet · `1` push failed | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-quiet-guard` rows `quiet-push-*`, `expr-quiet`) |

## Flow overview

```mermaid
flowchart LR
  B{"ride namespace busy?"} -->|busy / unreadable| F1["exit 1 — refused"]
  B --> G{"guardExpr set?"}
  G -->|no| L["ledger guard:\nprepare --min-tasks"]
  G -->|yes| E["PromQL guard:\nretro_guard_expr.py"]
  E -->|fire| N["prepare --no-ledger"]
  L --> V{"verdict"}
  N --> V
  E -->|quiet / fail| V
  V -->|0| O["quiet=false, bundle → cells"]
  V -->|3| Q["quiet push, quiet=true"]
  V -->|any other| F2["exit 1 — failed run"]
  click B href "#retro-guard-busy" "RETRO-GUARD-BUSY" _self
  click L href "#retro-guard-ledger" "RETRO-GUARD-LEDGER" _self
  click E href "#retro-guard-expr" "RETRO-GUARD-EXPR" _self
  click Q href "#retro-guard-quiet" "RETRO-GUARD-QUIET" _self
```

## RETRO-GUARD-BUSY

Both cells ride the stack's fixer namespace (the `PROJECT` that
[`retro-project.sh`](../../../agents/retro-project.sh) maps the stack to: `platform` → `openrouter-operator`,
`oracle` → `oracle-fleet`, `sleep` → `sleep-tracking`) and may hold its WIP slot, so the guard refuses
while any `app=agent-session` pod runs there. Only that one namespace is probed — a busy fixer in a
sibling namespace of the same stack (for `platform`, `homelab` is one) never refuses the run. A probe that fails counts as busy, never
as idle. A refusal fails the workflow visibly (exit 1). An unknown stack fails the same way.

**World:** none committed — unverified, expected to behave as the rows say.

| description | world | stack | pods_in_PROJECT | pods_in_sibling | probe | rc? |
|---|---|---|---|---|---|---|
| idle ride namespace | — | platform | none | — | ok | continue |
| a worker rides the ride namespace | — | platform | ≥ 1 | — | ok | 1 |
| ⚖ the probe itself failed — busy, not idle | — | platform | — | — | error | 1 |
| ⚖ a fixer in a sibling platform namespace does not refuse | — | platform | none | ≥ 1 in `homelab` | ok | continue |

> Legend: every row is one guard run for the stack `stack`; `PROJECT` is its ride namespace, as the paragraph above maps it. `world`: `—` = the row runs in no world. `pods_in_PROJECT` = the `app=agent-session` pods in the ride namespace, `none` or `≥ 1`; `—` = not known, the probe gave no answer. `pods_in_sibling` = those in another namespace of the same stack; `—` = the row names none there. `probe` = `ok` when the list of the ride namespace's pods answered, `error` when it failed. `rc?`: `continue` = the guard is not refused and goes on to its verdict; `1` = it exits 1.

> **External:** kubectl prints "No resources found in <ns> namespace." to STDERR with exit 0 on an
> empty list — the probe reads stdout only (`retro-argo.yaml` guard comment, homelab#237; verify during
> implementation of an evidence row).

## RETRO-GUARD-LEDGER

With `guardExpr` empty the guard is the `prepare` command with the floor, `python3 -m retro_island.pipeline prepare --series <series> --output <file> --min-tasks <minWindowTasks>` ([pipeline.md#retro-bundle-frozen](pipeline.md#retro-bundle-frozen) owns the command and what it freezes; the old member is `retro_pipeline.py prepare`, the comparison). The verdict is the command's exit code: `0` the window has at least `minWindowTasks` ledger tasks and rides; `3` it has 1 … `minWindowTasks`−1 and is a [quiet week](glossary.md#quiet-week); every other exit code is a failed run — including the `1` of a window with **zero** ledger tasks under a floor above 0, which is a dead ledger source, never a quiet week. A floor of `0` refuses nothing: a window with no task rides.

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

> Legend: `prepare exit` = the exit code of the `prepare` command (`$defs.prepare_exit` of [`guard.schema.json`](guard.schema.json)). `verdict?` = what the step reads it as: `fire`, `quiet week` or `fail`. `QUIET?` = the `quiet` output the step writes: `false`; `—` = it writes none. `rc?` = the guard step's exit code (`exit` of the schema): `0` = it goes on, `1` = it failed. `→` = the cell is [RETRO-GUARD-QUIET](#retro-guard-quiet)'s: that requirement says what a quiet week writes and exits with. Under this requirement a quiet verdict decides the verdict alone, neither a `quiet` output nor an exit code.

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

The command reads its whole stdin as the answer's body and exits with the verdict: `0` fire, `3` a quiet week, `1` fail. ⚖ A `scalar` answer is read as its one sample (the option not taken: a `scalar` answer fails as an answer of the wrong shape). Stdin that holds nothing is unparsable, so a caller that pipes no answer gets a failure, never a quiet week. A fire prints one stdout line starting `guard: FIRE`; a quiet week one stdout line starting `GUARD REFUSED: quiet week`; a failure prints nothing on stdout and one stderr line starting `GUARD FAILED: `. A fire and a quiet week write nothing on stderr. ⚖ A fire and a quiet week report on stdout and a failure on stderr (the option not taken: every verdict on stderr — the guard step's log reads the same either way, and stdout carries no data a caller parses). The guard step branches on the exit code: a fire whose freeze (`prepare --no-ledger`) exits 0 writes the `quiet` output `false` and the step exits 0; a quiet week whose quiet push succeeds on its first attempt writes `quiet` `true` and exits 0 (the push and its retry are [RETRO-GUARD-QUIET](#retro-guard-quiet)'s); a failing verdict, and an answer that never arrives or arrives with an HTTP error status (`curl -sf` fails before the command is started), exits the step 1 before the freeze, and no `quiet` output is written. Unverified — expected to hold; no row reads it: an answer of several samples (one sample > 0 among zeros fires); a malformed sample and a non-empty stdin that is not JSON (each fails); a `scalar` `0` (a quiet week); a `matrix` or `string` answer (fails); that the line a verdict prints is the only line on its stream.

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

Unverified — expected to hold; no row: the status the Pushgateway gives a sample it takes (200 by its documentation; the rule above holds for any status from 200 to 299); the 10 seconds; that the cells and the harvest are skipped, which is the workflow's `when` and no code of the guard; the line feed that ends each output file; that both outputs are written before the push, an order the guard command holds (a later item) — a case of this requirement reads what the outputs hold, not when they are written.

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
