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
| [RETRO-GUARD-BUSY](#retro-guard-busy) | `params.stack`, `exit` | `1` refused (busy or unverifiable) | 🚧 WIP → #3384 — no evidence pipeline yet (no fixture: the busy probe sits above the `retro-quiet-guard` markers) |
| [RETRO-GUARD-LEDGER](#retro-guard-ledger) | `params.minWindowTasks`, `outputs.quiet`, `exit` | `0` fire · `3`→quiet · `1` fail | 🚧 WIP → #3384 — no evidence pipeline yet (fixture: `retro-quiet-guard` rows `prepare-*`; `local-store` for the floor itself) |
| [RETRO-GUARD-EXPR](#retro-guard-expr) | `params.guardExpr`, `$defs.prometheus_response`, `exit` | verdict `0` fire · `3` quiet · `1` fail → step `0` continue · `1` fail | 🚧 WIP → #3384 — no evidence pipeline yet (world: `prom-instant`; comparison: `retro-quiet-guard` rows `expr-*`) |
| [RETRO-GUARD-QUIET](#retro-guard-quiet) | `outputs.quiet`, `outputs.evidence`, `$defs.quiet_push` | `0` quiet · `1` push failed | 🚧 WIP → #3384 — no evidence pipeline yet (fixture: `retro-quiet-guard` rows `quiet-push-*`, `expr-quiet`) |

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
  V -->|1| F2["exit 1 — failed run"]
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

> **External:** kubectl prints "No resources found in <ns> namespace." to STDERR with exit 0 on an
> empty list — the probe reads stdout only (`retro-argo.yaml` guard comment, homelab#237; verify during
> implementation of an evidence row).

## RETRO-GUARD-LEDGER

With `guardExpr` empty the guard is `retro_pipeline.py prepare --min-tasks <minWindowTasks>`
([pipeline.md#retro-bundle-frozen](pipeline.md#retro-bundle-frozen) owns what prepare freezes). The
verdict is prepare's exit code: `0` the window has at least `minWindowTasks` ledger tasks and rides;
`3` it has 1 … `minWindowTasks`−1 and is a [quiet week](glossary.md#quiet-week); `1` anything else —
including **zero** ledger tasks, which is a dead ledger source, never a quiet week.

**World: [guard-bridge](worlds/README.md)** — `prepare` is an exit code.

| description | world | PREP_RC | CURL_RC_1 | QUIET? | rc? |
|---|---|---|---|---|---|
| prepare-ok | guard-bridge | 0 | — | false | 0 |
| prepare-fails | guard-bridge | 1 | — | — | 1 |
| quiet-push-ok | guard-bridge | 3 | 0 | true | 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-GUARD-LEDGER.md"

</details>

The floor prepare applies, over the window's ledger tasks (`min_tasks` 8, the default):

| description | world | ledger_tasks | min_tasks | exit? |
|---|---|---|---|---|
| enough tasks ride | local-store | 8 | 8 | 0 |
| ⚖ a thin week is quiet and rolls forward | local-store | 3 | 8 | 3 |
| ⚖ zero tasks is a dead ledger source, not quiet | local-store | 0 | 8 | 1 |

## RETRO-GUARD-EXPR

A named series may guard on its own gauge instead of the ledger: `guardExpr` is one PromQL instant
query, written to yield a single 0/1 sample (`max(<gauge>) > bool <threshold>`). The guard queries
Prometheus once and the command `python3 -m retro_island.guard_expr` rules on the answer, given on stdin (the old member is [`retro_guard_expr.py`](../../../agents/retro_guard_expr.py), the comparison): any sample > 0 fires
(then `prepare --no-ledger` freezes the run's coordinates only); every sample 0 is a quiet week; no
sample, a non-`success` status, unparsable JSON, a malformed or NaN sample, or an unreachable
Prometheus fails the run. ⚖ An absent gauge is a broken exporter, never a quiet week — the same
reasoning as the ledger guard's zero-task rule, so `RetroReportOverdue` still pages.

The command reads its whole stdin as the answer's body and exits with the verdict: `0` fire, `3` a quiet week, `1` fail. ⚖ A `scalar` answer is read as its one sample (the option not taken: a `scalar` answer fails as an answer of the wrong shape). Stdin that holds nothing is unparsable, so a caller that pipes no answer gets a failure, never a quiet week. A fire prints one stdout line starting `guard: FIRE`; a quiet week one stdout line starting `GUARD REFUSED: quiet week`; a failure prints nothing on stdout and one stderr line starting `GUARD FAILED: `. ⚖ A fire and a quiet week report on stdout and a failure on stderr (the option not taken: every verdict on stderr — the guard step's log reads the same either way, and stdout carries no data a caller parses). The guard step branches on the exit code: a fire whose freeze (`prepare --no-ledger`) exits 0 writes the `quiet` output `false` and the step exits 0; a quiet week whose quiet push succeeds on its first attempt writes `quiet` `true` and exits 0 (the push and its retry are [RETRO-GUARD-QUIET](#retro-guard-quiet)'s); a failing verdict, and an answer that never arrives or arrives with an HTTP error status (`curl -sf` fails before the command is started), exits the step 1 before the freeze, and no `quiet` output is written. Unverified — expected to hold; no row reads it: an answer of several samples (one sample > 0 among zeros fires); a malformed sample and a non-empty stdin that is not JSON (each fails); a `scalar` `0` (a quiet week); a `matrix` or `string` answer (fails); that the line a verdict prints is the only line on its stream.

**World: [prom-instant](worlds/README.md)** — `PROM_VALUE` names the recorded answer (`1`, `0`, `absent`, `error`: a Prometheus answer; `down`: no answer); `PREP_RC` and `CURL_RC_1` are the exit codes of the two steps that follow a verdict, the freeze and the first attempt of the quiet push; `prepare_called?` is the argument `prepare` was called with, or `no`; `—` is a step not reached (an input cell) or an output not written (`QUIET?`).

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

**World: [guard-bridge](worlds/README.md)** — `PREP_RC=3` (the ledger guard's quiet verdict).

| description | world | CURL_RC_1 | CURL_RC_2 | push_attempts? | QUIET? | rc? |
|---|---|---|---|---|---|---|
| quiet-push-ok | guard-bridge | 0 | — | 1 | true | 0 |
| quiet-push-retry-ok | guard-bridge | 1 | 0 | 2 | true | 0 |
| ⚖ quiet-push-fails | guard-bridge | 1 | 1 | 2 | true | 1 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-GUARD-QUIET.md"

</details>

The belt that reads the push is [harvest.md#retro-belt](harvest.md#retro-belt).
