---
id: IF-RETRO-SWITCH-OVER
use-cases: []
schema: switch-over.schema.json
---
# `islands/retro/bin/pipeline.sh` — the entry point, its fallback flag and its run report

*Which implementation runs an action of the retro pipeline, and how is a member that errs or stops noticed?* One entry
point takes the place of `python3 agents/retro_pipeline.py <action> [args…]` in a caller: it starts the island's member
or the old script, chosen by one flag, and reports each run, so that switching a member over is a one-line change that
one line reverts. Each flip is a pull request on the caller (#5020).

## Interface — the machine half

**[`switch-over.schema.json`](switch-over.schema.json)** — the entry point's actions, the flag, the `retro_island_member` metric family and the two test variables.

| Requirement | Governs (schema) | What it pins | Status |
|---|---|---|---|
| [RETRO-SWITCH-SELECT](#retro-switch-select) | `entry`, `flag` | which implementation an action starts; arguments, output and exit code pass through | 🚧 WIP → #5020 — no evidence pipeline yet (world: none) |
| [RETRO-SWITCH-REPORT](#retro-switch-report) | `retro_island_member`, `test_seams` | what each run pushes, and the two alerts that read it | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; the alerts: `retro-island-member.promtool-test`) |

## Flow overview

```mermaid
flowchart LR
  C["caller: pipeline.sh action args"] --> F{"action is on the entry point's list, and the flag is 0 or default"}
  F -- yes --> N["python3 -m retro_island.pipeline"]
  F -- no --> O["python3 agents/retro_pipeline.py"]
  N --> R["PUT retro_island_member to the Pushgateway"]
  O --> R
  R --> A["RetroIslandMemberErred, RetroReconcileStale"]
  click F href "#retro-switch-select" "RETRO-SWITCH-SELECT" _self
  click R href "#retro-switch-report" "RETRO-SWITCH-REPORT" _self
```

## RETRO-SWITCH-SELECT

`islands/retro/bin/pipeline.sh <action> [args…]` takes the arguments of `python3 agents/retro_pipeline.py`. The actions are `collect`, `prepare`, `publish`, `reconcile` and `accept`; any other first argument, or none (unverified for none — expected to hold; no row), is a usage error: one stderr line, exit `2`, nothing started and nothing pushed.

The island's member is `python3 -m retro_island.pipeline <action> [args…]`, with `islands/retro/src` of the entry point's own checkout on `PYTHONPATH`; the old script is `python3 agents/retro_pipeline.py <action> [args…]` of the same checkout. Both are found from the entry point's own location, never from the working directory; nor does the island's member import a module from it (`PYTHONSAFEPATH=1`): the harvest publishes from a checkout of the report's repo.

The island has a [member](glossary.md#member) for each of the five actions. The entry point's list names the actions it starts that member for: `publish`, `reconcile` and `accept`. For these the flag `RETRO_ISLAND_FALLBACK` chooses (unverified for `publish` and `accept` with the old script — expected to hold; no row): `0` starts the island's member; unset or empty takes the default, the line `RETRO_ISLAND_FALLBACK_DEFAULT=0` of `islands/retro/bin/member.sh`, which selects the island's member; ⚖ any other value starts the old script (the option not taken: only `1` does, and a mistyped value runs the new member for a caller that asked for the old one). ⚖ `collect` and `prepare` are not on the list: they start the old script whatever the flag says, until the pull request that switches each one adds it (the option not taken: a second entry point beside this one; the live template serves `collect` and `reconcile` with one line).

Two [members](glossary.md#member) are not actions of the pipeline, and each has a command of its own beside the entry point. `islands/retro/bin/guard-expr.sh` takes the place of `python3 agents/retro_guard_expr.py`: no argument, the answer's body on stdin ([RETRO-GUARD-EXPR](guard.md#retro-guard-expr)). `islands/retro/bin/report-floor.sh <in> <out> <log|report>` takes the place of `bash agents/retro-report-floor.sh` ([RETRO-REPORT-FLOOR](cell.md#retro-report-floor)). The same flag, with the same default line, chooses between the island's member — `python3 -m retro_island.guard_expr`, `python3 -m retro_island.report_floor <in> <out> <log|report>`, with `islands/retro/src` of the command's own checkout on `PYTHONPATH` — and the old script of the same checkout. Both are found from the command's own location; `<in>` and `<out>` are read from the caller's working directory. The arguments, stdin, stdout, stderr and the exit code are the started command's. The two verdict commands need no place in the entry point's list: each has its member, and the caller's line is the switch.

⚖ These two print no line of their own and push nothing to the Pushgateway (unverified for the push — expected to hold; no row) (the option not taken: the entry point's stderr line and its report; the cell and the harvest read the floor's stderr as the reason a report was refused, and a quiet week and a refused report exit `3` and `1` in good order, which the report would call erred).

Before the start the entry point prints one stderr line, `retro-island: member=<action> impl=<new|old>`. The started command's stdout and stderr reach the caller unchanged (unverified — expected to hold; the stand-in prints nothing), and the entry point exits with its exit code.

The revert is the variable where a caller can set it, or a one-line pull request that sets the default to `1`: each pod clones master, so it holds from the next start (unverified — no row edits the file). One run is the exception: a week fired again while its report pull request in this repo is open publishes from that pull request's checkout, and reads the default line there; that run takes the variable, the template's `fallback=1` (unverified — expected to hold; no row).

⚖ **World:** none — every input is a cell of the row; in the first table the started command is a stand-in `python3` that records its arguments and exits with the code the row gives (the option not taken: the real commands in every row; what they decide is their own pages').  The second table and the fourth run the real commands; in the third the stand-in is a `python3` and a `bash`, each first on `PATH` and each recording its arguments.

#### Which command does the entry point start?

| description | world | arguments | `RETRO_ISLAND_FALLBACK` | the command exits | starts? | stderr line? | exit? |
|---|---|---|---|---|---|---|---|
| reconcile runs the island's member | — | `reconcile` | unset | 0 | `python3 -m retro_island.pipeline reconcile` | `retro-island: member=reconcile impl=new` | 0 |
| an empty flag is the default | — | `reconcile` | set, empty | 0 | `python3 -m retro_island.pipeline reconcile` | `retro-island: member=reconcile impl=new` | 0 |
| a flag of 0 is the island's member | — | `reconcile` | `0` | 0 | `python3 -m retro_island.pipeline reconcile` | `retro-island: member=reconcile impl=new` | 0 |
| a flag of 1 is the old script | — | `reconcile --series platform` | `1` | 0 | `python3 agents/retro_pipeline.py reconcile --series platform` | `retro-island: member=reconcile impl=old` | 0 |
| ⚖ any other value is the old script | — | `reconcile` | `yes` | 0 | `python3 agents/retro_pipeline.py reconcile` | `retro-island: member=reconcile impl=old` | 0 |
| a failed run keeps its exit code | — | `reconcile` | unset | 1 | `python3 -m retro_island.pipeline reconcile` | `retro-island: member=reconcile impl=new` | 1 |
| accept passes its arguments | — | `accept --decisions d.json --apply` | unset | 0 | `python3 -m retro_island.pipeline accept --decisions d.json --apply` | `retro-island: member=accept impl=new` | 0 |
| publish passes its arguments | — | `publish --series platform --bundle b.json --pr u` | unset | 0 | `python3 -m retro_island.pipeline publish --series platform --bundle b.json --pr u` | `retro-island: member=publish impl=new` | 0 |
| ⚖ collect is not switched yet | — | `collect` | unset | 0 | `python3 agents/retro_pipeline.py collect` | `retro-island: member=collect impl=old` | 0 |
| ⚖ the flag cannot select the member of an action not on the list | — | `prepare --min-tasks 8` | `0` | 3 | `python3 agents/retro_pipeline.py prepare --min-tasks 8` | `retro-island: member=prepare impl=old` | 3 |
| an unknown action starts nothing | — | `rank` | unset | — | nothing | a usage line | 2 |

Legend: `arguments` = what the entry point is given. `the command exits` = the stand-in's exit code; `—` = no command starts. `starts?` = the one command started, each path relative to the checkout; `nothing` = none. `stderr line?` = the entry point's own stderr line; `a usage line` = a line that names the five actions.

#### Does the real command start?

| description | world | arguments | `RETRO_ISLAND_FALLBACK` | the working directory holds | stderr line? | stdout? | exit? |
|---|---|---|---|---|---|---|---|
| a package of the same name in the working directory is not run | — | `reconcile` | unset | another `retro_island` | `retro-island: member=reconcile impl=new` | `no published findings to reconcile` | 0 |
| the island's member starts from the entry point | — | `reconcile` | unset | nothing | `retro-island: member=reconcile impl=new` | `no published findings to reconcile` | 0 |
| the old script starts from the entry point | — | `reconcile` | `1` | nothing | `retro-island: member=reconcile impl=old` | `no published findings to reconcile` | 0 |

Legend: every row runs the entry point with the real `python3`, with no `PYTHONPATH` of the caller's, from a working directory outside the checkout; `another retro_island` = that directory has a package `retro_island` whose `pipeline` module prints one line, `the wrong package`, and exits 0; after the arguments the cell gives stands `--store <directory>`, a directory that holds nothing. With no publication in the store both implementations print the line of the `stdout?` cell and exit 0 ([RETRO-RECONCILE-RUN](reconcile.md#retro-reconcile-run)). `stderr line?` as above.

#### Which verdict command starts?

| description | world | command | `RETRO_ISLAND_FALLBACK` | the command exits | starts? | exit? |
|---|---|---|---|---|---|---|
| the guard runs the island's member | — | `guard-expr.sh` | unset | 0 | `python3 -m retro_island.guard_expr` | 0 |
| the guard's quiet week keeps its exit code | — | `guard-expr.sh` | `0` | 3 | `python3 -m retro_island.guard_expr` | 3 |
| a flag of 1 runs the old guard | — | `guard-expr.sh` | `1` | 1 | `python3 agents/retro_guard_expr.py` | 1 |
| the floor passes its arguments | — | `report-floor.sh in.log out.md log` | set, empty | 0 | `python3 -m retro_island.report_floor in.log out.md log` | 0 |
| a flag of 1 runs the old floor | — | `report-floor.sh in.log out.md log` | `1` | 1 | `bash agents/retro-report-floor.sh in.log out.md log` | 1 |
| the floor's refusal keeps its exit code | — | `report-floor.sh in.log out.md log` | unset | 1 | `python3 -m retro_island.report_floor in.log out.md log` | 1 |

Legend: `command` = the script under `islands/retro/bin/` and its arguments. `the command exits`, `starts?` and the flag's cells are as in the first table, the stand-in being a `python3` or a `bash`; the script itself is run by the real `bash`. In every row the script itself prints nothing.

#### Do both implementations answer through the verdict commands?

| description | world | command | `RETRO_ISLAND_FALLBACK` | input | stdout? | stderr? | out? | exit? |
|---|---|---|---|---|---|---|---|---|
| the island's guard fires | — | `guard-expr.sh` | unset | `fires` | one line starting `guard: FIRE` | — | — | 0 |
| the old guard fires | — | `guard-expr.sh` | `1` | `fires` | one line starting `guard: FIRE` | — | — | 0 |
| the island's guard fails on an empty answer | — | `guard-expr.sh` | unset | nothing | — | one line starting `GUARD FAILED: ` | — | 1 |
| the old guard fails on an empty answer | — | `guard-expr.sh` | `1` | nothing | — | one line starting `GUARD FAILED: ` | — | 1 |
| the island's floor writes the report | — | `report-floor.sh in.log out.md log` | unset | `a report` | — | — | the report | 0 |
| the old floor writes the report | — | `report-floor.sh in.log out.md log` | `1` | `a report` | — | — | the report | 0 |
| ⚖ the island's floor gives its one reason line, and nothing is added to it | — | `report-floor.sh in.log out.md log` | unset | `no report` | — | `no-markers` | — | 1 |
| ⚖ the old floor gives the same line, and nothing is added to it | — | `report-floor.sh in.log out.md log` | `1` | `no report` | — | `no-markers` | — | 1 |

Legend: every row runs the script with the real `python3` and `bash`, with no `PYTHONPATH` of the caller's, from a working directory outside the checkout that holds nothing but the file the cells name. `input` = the script's stdin for the guard, the file `in.log` for the floor: `fires` = `{"status": "success", "data": {"resultType": "vector", "result": [{"metric": {}, "value": [0, "1"]}]}}`; `nothing` = no byte; `a report` = the line `BEGIN-RETRO-REPORT`, twenty lines `x`, the line `END-RETRO-REPORT`; `no report` = the line `x`. `stdout?` and `stderr?` = everything the script writes to the stream; `one line starting <text>` = exactly one line, compared by its start; `—` = nothing. `out?` = what `out.md` holds after the run: `the report` = the twenty lines `x`; `—` = there is no such file.

## RETRO-SWITCH-REPORT

After the started command exits, the entry point sends the Pushgateway one `PUT <gateway>/metrics/job/retro_island_member/member/<action>/series/<series>`. `<series>` is the value of `--series`, given as `--series X` or `--series=X` (the second form unverified — expected to hold; no row), else `platform`, the command's own default; ⚖ a value that is not lower-case letters, digits and `-` is pushed as `invalid` (the option not taken: the value as given, which can name another group). ⚖ `collect` serves every series and is pushed under `platform` (the option not taken: a group without the label, a second shape of one family). The body holds three gauges, each labelled `impl="new"` or `impl="old"` for the implementation that ran: `retro_island_member_last_run_timestamp_seconds` (the Unix time of the push; unverified, no row fixes the clock), `retro_island_member_last_exit_code` and `retro_island_member_erred` (1 or 0). A `PUT` replaces the group, so the series present name the implementation that ran last.

A run has [erred](glossary.md#erred) when it exits with anything but 0; `prepare`'s exit 3 is a quiet week and has not erred (unverified for exit 3 of another action — expected: erred; no row).

The gateway is `AGENT_PUSHGATEWAY_URL`. Unset, it is the default gateway when the entry point runs in a pod, and nothing is pushed outside one, so an `accept` the seat runs in a jail pushes nothing. ⚖ Set and empty turns the push off, in a pod too (the option not taken: empty takes the default, and a caller has no way to turn the report off). Two variables exist for tests, and no manifest sets either: `RETRO_ISLAND_PUSHGATEWAY_DEFAULT`, the default gateway (unset: `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091`), and `RETRO_ISLAND_POD_NAMESPACE_FILE`, the file whose existence means "in a pod" (unset: `/var/run/secrets/kubernetes.io/serviceaccount/namespace`).

A push is a report, never a gate. It is bounded to 10 seconds (unverified — expected to hold; no row waits). When it gets no answer, or one that is not 2xx, the entry point prints one more stderr line, `retro-island: signal push failed (<gateway>) — member=<action> impl=<impl> exit=<code>`, and still exits with the command's exit code.

Two alerts read the family, for the series `platform`. `RetroIslandMemberErred` is `retro_island_member_erred{impl="new",series="platform"} == 1` for 15 minutes; it never fires on the old script. ⚖ `reconcile` runs once a day, so one erred run holds the alert until the next day's run (the option not taken: two failed days before it fires, which leaves the finding state a day older for no gain); `publish` runs once a week, so its erred run holds the alert until the next week's run, or until the week is fired again (unverified — no row). `RetroReconcileStale` is `time() - max by (series) (max_over_time(retro_island_member_last_run_timestamp_seconds{member="reconcile",series="platform"}[8d])) > 2 * 86400` for 6 hours, whichever implementation ran: a daily run that stops, or that fails before the entry point can report, is seen by nothing else. It is silent until the first run has reported.

⚖ Both alerts name the series `platform`, the only one with a daily `reconcile` (the option not taken: every series; the Pushgateway keeps a group until somebody deletes it, so one run by hand for another series, or one pushed as `invalid`, would hold an alert that no later run clears). A series that gets a daily run of its own joins the two expressions in the pull request that schedules it.

> **External:** MUST — Prometheus Pushgateway, README § API: a `PUT` replaces every metric of the group the URL names. In-repo use: `islands/scan/bin/member.sh`.

⚖ **World:** none — every input is a cell of the row or a constant a legend names. The started command is a stand-in; the Pushgateway is a stand-in that records each request and answers the status the row gives; the alerts are read by `promtool` (the option not taken: a recorded Pushgateway answer, which is an empty body and a status).

#### What does a run push?

| description | world | arguments | `RETRO_ISLAND_FALLBACK` | the command exits | request? | `impl`? | exit code sample? | erred sample? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| a good run of the island's member | — | `reconcile` | unset | 0 | `PUT /metrics/job/retro_island_member/member/reconcile/series/platform` | `new` | 0 | 0 | 0 |
| a failed run has erred | — | `reconcile` | unset | 1 | `PUT /metrics/job/retro_island_member/member/reconcile/series/platform` | `new` | 1 | 1 | 1 |
| the old script reports as old | — | `reconcile` | `1` | 1 | `PUT /metrics/job/retro_island_member/member/reconcile/series/platform` | `old` | 1 | 1 | 1 |
| a named series has its own group | — | `reconcile --series feedback-triage` | unset | 0 | `PUT /metrics/job/retro_island_member/member/reconcile/series/feedback-triage` | `new` | 0 | 0 | 0 |
| ⚖ a series that is no name is pushed as invalid | — | `reconcile --series a/b` | unset | 2 | `PUT /metrics/job/retro_island_member/member/reconcile/series/invalid` | `new` | 2 | 1 | 2 |
| ⚖ collect reports under the default series | — | `collect` | unset | 0 | `PUT /metrics/job/retro_island_member/member/collect/series/platform` | `old` | 0 | 0 | 0 |
| a quiet week has not erred | — | `prepare` | unset | 3 | `PUT /metrics/job/retro_island_member/member/prepare/series/platform` | `old` | 3 | 0 | 3 |
| an unknown action pushes nothing | — | `rank` | unset | — | none | — | — | — | 2 |

Legend: in every row `AGENT_PUSHGATEWAY_URL` is the stand-in gateway, which answers 200. `arguments` and `the command exits` are as in the first table of [RETRO-SWITCH-SELECT](#retro-switch-select). `request?` = the one request the gateway records, `none` = it records none; the next three = the label and the two samples of its body, `—` = there is no request.

#### Which gateway does a run push to?

| description | world | `AGENT_PUSHGATEWAY_URL` | in a pod | requests? | exit? |
|---|---|---|---|---|---|
| in a pod the default gateway is used | — | unset | yes | one | 0 |
| outside a pod nothing is pushed | — | unset | no | none | 0 |
| ⚖ an empty address turns the push off | — | set, empty | yes | none | 0 |
| an address that is set is used outside a pod | — | the stand-in gateway | no | one | 0 |

Legend: every row runs `reconcile` with the flag unset and a command that exits 0; `RETRO_ISLAND_PUSHGATEWAY_DEFAULT` is the stand-in gateway, which answers 200. `in a pod`: `yes` = `RETRO_ISLAND_POD_NAMESPACE_FILE` names a file that exists, `no` = one that does not. `requests?` = what the gateway records.

#### What does a failed push change?

| description | world | the command exits | the gateway | last stderr line? | exit? |
|---|---|---|---|---|---|
| a gateway that does not listen | — | 1 | nothing listens | `retro-island: signal push failed (<gateway>) — member=reconcile impl=new exit=1` | 1 |
| a gateway that answers 500 | — | 0 | answers 500 | `retro-island: signal push failed (<gateway>) — member=reconcile impl=new exit=0` | 0 |

Legend: every row runs `reconcile` with the flag unset and `AGENT_PUSHGATEWAY_URL` set to `<gateway>`, the address the `the gateway` cell describes.

#### When do the two alerts fire?

| description | world | alert | erred samples | last-run samples | read at | fires? |
|---|---|---|---|---|---|---|
| ⚖ an erred run fires | — | `RetroIslandMemberErred` | new: 1 from 0 m | none | 16 m | yes |
| fourteen minutes is not yet | — | `RetroIslandMemberErred` | new: 1 from 0 m | none | 14 m | no |
| the next good run clears it | — | `RetroIslandMemberErred` | new: 1 from 0 m, 0 from 20 m | none | 30 m | no |
| the old script never fires it | — | `RetroIslandMemberErred` | old: 1 from 0 m | none | 60 m | no |
| ⚖ an erred run of another series never fires it | — | `RetroIslandMemberErred` | new, series `invalid`: 1 from 0 m | none | 60 m | no |
| a run that stopped is stale | — | `RetroReconcileStale` | none | run at 0 h | 55 h | yes |
| the old script's silence is stale too | — | `RetroReconcileStale` | none | old: run at 0 h | 55 h | yes |
| ⚖ one run of another series never goes stale | — | `RetroReconcileStale` | none | series `feedback-triage`: run at 0 h | 55 h | no |
| two days and five hours is not yet | — | `RetroReconcileStale` | none | run at 0 h | 53 h | no |
| a run the next day resets it | — | `RetroReconcileStale` | none | runs at 0 h and 24 h | 55 h | no |
| a member that never reported is silent | — | `RetroReconcileStale` | none | none | 55 h | no |

Legend: time starts at 0. `erred samples` = the values of `retro_island_member_erred{member="reconcile",series="platform"}` with the `impl` the cell names, one a minute; `last-run samples` = the values of `retro_island_member_last_run_timestamp_seconds{impl="new",member="reconcile",series="platform"}`, with `impl="old"` where the cell says `old`, one every ten minutes: the time in seconds of the latest run at or before the sample. A cell that names a `series` puts that value in the label in place of `platform`. `none` = no such series. `fires?` = the alert is firing at `read at`. These rows are the cases of [`retro-island-member.promtool-test`](../../../argocd/resources/pushgateway/retro-island-member.promtool-test), read by `devbox run prometheus-rules-lint`.
