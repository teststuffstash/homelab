---
id: EP-PIPELINE
use-cases: [UC-1]
schema: pipeline.schema.json
---
# `retro_pipeline.py` and the `_retro/` store — the window, the frozen bundle, the checkpoint

*Which week does this run account for, what evidence does it read, and when has the week been
covered?* [`agents/retro_pipeline.py`](../../../agents/retro_pipeline.py) owns the series' state in the
`agent-transcripts` bucket under `_retro/` (or a local `--store` directory, the same keys). Its
actions: `collect` (wraps the activity collector — [activity.md](activity.md)), `prepare` (freeze the
window's bundle — called by the guard, [guard.md](guard.md)), `publish` (advance the checkpoint —
called by the harvest, [harvest.md](harvest.md)), `reconcile` and `accept` (the findings — 
[findings.md](findings.md)). [UC-1](use-cases/uc-1-weekly-series.md) steps ①, ⑤.

## Interface — the machine half

**[`pipeline.schema.json`](pipeline.schema.json)** — the CLI, the exit codes and every `_retro/` record.

| Requirement | Governs (schema) | Exit | Status |
|---|---|---|---|
| [RETRO-WINDOW-CUTOFF](#retro-window-cutoff) | `$defs.window`, `$defs.checkpoint.until` | `1` already published | 🚧 WIP → #4815 — no evidence pipeline yet (world: none; comparison: `prepare` of `agents/retro_pipeline.py`) |
| [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen) | `$defs.bundle` | `1` coverage short · `3` quiet | 🚧 WIP → #4815 — no evidence pipeline yet (world: none; comparison: `prepare` of `agents/retro_pipeline.py`) |
| [RETRO-LEDGER-WINDOW](#retro-ledger-window) | `$defs.bundle.properties.ledger` | — | 🚧 WIP → #4815 — no evidence pipeline yet (world: none; comparison: `ledger_window` of `agents/retro_pipeline.py`) |
| [RETRO-PUBLISH-CHECKPOINT](#retro-publish-checkpoint) | `$defs.publication`, `$defs.checkpoint` | `1` series / hash / contiguity / backwards / no parseable report | 🚧 WIP → #4815 — no evidence pipeline yet (world: none; comparison: `publish` of `agents/retro_pipeline.py`) |
| [RETRO-STORE-READ](#retro-store-read) | `$defs.store_keys` | `1` unreadable | 🚧 WIP → #4815 — no evidence pipeline yet (world: none; comparison: `Store` of `agents/retro_pipeline.py`) |

## Flow overview

```mermaid
flowchart LR
  C["collect (*/30)"] --> A["_retro/activity.json"]
  A --> P["prepare: window from the checkpoint"]
  LG["_ledger.jsonl"] --> P
  P --> B["runs/‹until›/bundle.json (frozen)"]
  B --> CELLS["cells + harvest"]
  CELLS --> PUB["publish: findings parsed, publication.json"]
  PUB --> K["checkpoint.json moves forward"]
  K --> P
  click P href "#retro-window-cutoff" "RETRO-WINDOW-CUTOFF" _self
  click B href "#retro-bundle-frozen" "RETRO-BUNDLE-FROZEN" _self
  click LG href "#retro-ledger-window" "RETRO-LEDGER-WINDOW" _self
  click PUB href "#retro-publish-checkpoint" "RETRO-PUBLISH-CHECKPOINT" _self
  click A href "#retro-store-read" "RETRO-STORE-READ" _self
```

## RETRO-WINDOW-CUTOFF

A run's [window](glossary.md#window) ends at the Monday 00:00 UTC at or before `--now` and starts at
the series' checkpoint `until` — or seven days earlier on a first run. Only publication moves the
checkpoint, so a refused, failed or missed week is folded into the next window, never skipped. A
window that would start at or after its end is already published and is refused (the `prepare` command then exits `1`, [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen)). State is per
series: one series' checkpoint never moves another's. The window reads the series' checkpoint through the store ([RETRO-STORE-READ](#retro-store-read)), under the key `<series>/checkpoint.json`, and reads nothing else; a series whose checkpoint the store does not hold is on its first run.

⚖ A held `until` that is not a Monday 00:00 UTC is taken as it is: the window starts there (the options not taken: it is refused, which holds the series until someone repairs the store by hand; it is moved to a Monday, which reads some days twice or never).

⚖ A held checkpoint that is not an object, or that holds no `until` in the form of `$defs.timestamp`, is an error the window raises, never a first run (the option not taken: a first run, which would skip every week since the last publication; a store checks no shape, so the window is the requirement that checks the checkpoint it reads, [RETRO-STORE-READ](#retro-store-read)).

⚖ **World:** none — every input is a cell of the row or a constant its legend names, and `—` in `world` = the row runs in no world (the option not taken: the world `local-store`).

⚖ The rows state whether the window is refused, not the exit code: the exit `prepare` gives on a refusal is [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen)'s, since `prepare` also freezes the bundle (the option not taken: a `prepare` that stops after the window, which would be a command that freezes nothing).

| description | world | series | now | checkpoint_of | checkpoint_until | since? | until? | outcome? |
|---|---|---|---|---|---|---|---|---|
| first run covers the preceding week | — | platform | 2026-09-30T13:00:00Z | — | — | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | window |
| ⚖ a missed week extends the next window | — | platform | 2026-09-30T13:00:00Z | platform | 2026-09-14T00:00:00Z | 2026-09-14T00:00:00Z | 2026-09-28T00:00:00Z | window |
| a published week is refused | — | platform | 2026-09-30T13:00:00Z | platform | 2026-09-28T00:00:00Z | — | — | refused |
| a run at the cutoff itself ends there | — | platform | 2026-09-28T00:00:00Z | — | — | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | window |
| another series' checkpoint never moves this window | — | platform | 2026-09-30T13:00:00Z | feedback-triage | 2026-09-28T00:00:00Z | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | window |
| a series reads its own checkpoint | — | feedback-triage | 2026-09-30T13:00:00Z | feedback-triage | 2026-09-14T00:00:00Z | 2026-09-14T00:00:00Z | 2026-09-28T00:00:00Z | window |
| ⚖ a checkpoint without an `until` is never a first run | — | platform | 2026-09-30T13:00:00Z | platform | (none) | — | — | raises |
| ⚖ a checkpoint inside a week starts the window there | — | platform | 2026-09-30T13:00:00Z | platform | 2026-09-16T12:00:00Z | 2026-09-16T12:00:00Z | 2026-09-28T00:00:00Z | window |
| ⚖ an `until` that is a date alone raises | — | platform | 2026-09-30T13:00:00Z | platform | 2026-09-14 | — | — | raises |
| ⚖ a checkpoint that is no object raises | — | platform | 2026-09-30T13:00:00Z | platform | (a list) | — | — | raises |

Legend: every row is the window of one run of the series `series`, computed over a store that holds nothing but the checkpoint `checkpoint_of` names; nothing but the window refuses the run. `series` = `--series`. `now` = `--now`. `checkpoint_of` = the series whose `<series>/checkpoint.json` the store holds; `—` = the store holds no checkpoint. `checkpoint_until`: the checkpoint holds `{"until": <the cell>}` and no other field; `(none)` = the checkpoint is `{}`; `(a list)` = the checkpoint is `[]`; `—` = the store holds no checkpoint. `since?` and `until?` are the two ends of the run's window; `—` = the run has no window. `outcome?`: `window` = the run has its window; `refused` = the window is refused as already published; `raises` = the window raises an error on the checkpoint it reads.

## RETRO-BUNDLE-FROZEN

`prepare` freezes the run's [frozen bundle](glossary.md#frozen-bundle) once, for the window [RETRO-WINDOW-CUTOFF](#retro-window-cutoff) gives it, under the store key `<series>/runs/<until without its - and :>/bundle.json`; the bundle's `storage_key` is that key without `/bundle.json`. A window refused as already published (one that would start at or after its end) writes nothing. When the store already holds a value under the window's key, `prepare` returns that value as it is held and writes nothing, whatever the activity state has become. Otherwise a ledger-guarded run needs the activity state (the store key `activity.json`) collected through the window's end: a state the store does not hold, a state with no `collected_until`, or one whose `collected_until` is before the window's `until` refuses the run, and nothing is written.

⚖ `prepare` checks no shape of the value the store holds under the window's key: whatever JSON value it holds there is the retry's bundle, returned as it is held (the option not taken: a held value that `$defs.bundle` does not admit is refused, which would hold every retry of the window until someone repaired the store by hand; a store checks no shape either, [RETRO-STORE-READ](#retro-store-read)).

The bundle a ledger-guarded run writes carries every field of the activity sample as the sample holds it — the sample is what the activity component returns for the state, the window and the checkpoint's `covered_at` (its `population`, `tasks`, `late_arrivals`, …; [activity.md](activity.md) computes it) — and, set by `prepare` over any field of the same name: `schema_version` `1`; `window`; `ledger`, the section [RETRO-LEDGER-WINDOW](#retro-ledger-window) windows from the ledger's rows (the rows of `_ledger.jsonl`; a row stamped at or after the window's `since` and before its `until` is a task of the window, one task per `key`); `previous_findings`, the last 30 of the series' prior findings (the `findings` of `<series>/findings.json`, none when the store holds no such key), each cut to those of its `id`, `mechanism`, `surface`, `summary` and `related_work` it holds; `previous_findings_total`, how many prior findings there are; `run_id`, `r` and one past the highest `N` among the series' committed reports (a file under `docs/agents/retros/` whose name holds `-<series>-r<N>-`) and the checkpoint's `run_id` (`r1` when there is neither); `source_revision`, the commit of the clone; `prepared_at`, `--now`; `series`; `storage_key`; `selected_task_count`, the number of `tasks`; and `bundle_id`.

⚖ `bundle_id` is the sha256, in lower-case hex, of the bundle's other fields serialized as Python's `json.dumps(…, sort_keys=True)` serializes them (its default separators `, ` and `: `, non-ASCII escaped) and encoded as UTF-8 (the option not taken: a compact or canonical-JSON serialization — the bundles already in the bucket were hashed this way, and `publish` re-hashes what it is given, [RETRO-PUBLISH-CHECKPOINT](#retro-publish-checkpoint)).

A bundle, one made with `--no-ledger` included, never exceeds 60 000 bytes as `json.dumps` serializes it with its default separators, measured before `selected_task_count` and `bundle_id` are set. While it would be larger, the oldest of the prior findings it keeps drops; when none is left, the longer of the two worst-K samples (`tasks`, the ledger's `rows`) loses its last entry, `tasks` on a tie. Nothing else is cut: a bundle that is larger with those three lists empty refuses the run, and nothing is written. The population counters (the activity sample's `population`, unverified for a bundle that is cut — expected to hold; no row — and the ledger's) and `previous_findings_total` are final before the cut, and `selected_task_count` counts the `tasks` left. `--no-ledger` (a PromQL-guarded series) reads neither the activity state nor the ledger, and freezes the same shape with empty samples: `guard` `external`, `tasks` `[]`, `late_arrivals` `[]`, `ledger` `{"population": {"task_count": 0}, "rows": []}` and `selected_task_count` `0`, beside the fields `prepare` sets. The floor on the window's ledger tasks (`--min-tasks`) is [RETRO-GUARD-LEDGER](guard.md#retro-guard-ledger)'s. It is applied before the bundle is written, so a window it refuses writes nothing and its retry prepares again.

⚖ The prior findings go before any task or ledger row (the option not taken: the samples are cut first, so that the cells always see what earlier runs found; the old member cuts in this order, and the bundles of the two are compared when `prepare` switches over). Between the two samples the longer one is cut, and `tasks` on a tie (the options not taken: one of the two always first, or `rows` on a tie; cutting the longer keeps the two samples near one length).

⚖ A bundle that no cut brings within the budget refuses the run (the option not taken: it is written over the budget, as the old member writes it, and a cell then meets it at the ceiling of its argument).

⚖ The budget holds for a `--no-ledger` bundle too (the option not taken: such a bundle is written uncut, as the old member writes it; the cell hands the bundle over inside one argument, which has a ceiling, [RETRO-CELL-PAYLOAD](cell.md#retro-cell-payload), whatever the guard was).

⚖ `prepare` takes the activity sample, the ledger's rows, the names of the committed reports and the commit of the clone as arguments; reading them is the command's (the option not taken: a `prepare` that reads them itself, whose rows would then need a clone and a ledger).

`python3 -m retro_island.pipeline prepare [--series S] [--store DIR] [--now T] [--output FILE] [--min-tasks N] [--no-ledger]` is the command; `--series`, `--store` and `--now` are those of [RETRO-RECONCILE-RUN](reconcile.md#retro-reconcile-run) (so the series is `platform` when no `--series` is given), `--output` defaults to `/work/bundle.json` and `--min-tasks` to `8`. A `--min-tasks` that is not a whole number of 0 or more is a usage error: exit `2`, a first stderr line starting `usage: `, nothing written. The command takes the sample from [RETRO-ACTIVITY-SCORE](activity.md#retro-activity-score), the ledger's rows from the store ([RETRO-STORE-READ](#retro-store-read)), the names of the committed reports from `docs/agents/retros/` of its own checkout and the commit from `git rev-parse HEAD` there. A run that has its bundle, frozen or held, writes it to `--output` as one line of JSON, prints one line, `frozen activity bundle <its bundle_id>` (`none` where a held value has no `bundle_id`), and exits `0`.

The floor: a window with fewer than `--min-tasks` ledger tasks, but at least one, is a quiet week — the command prints one stderr line that starts `GUARD REFUSED: <n> ledger task(s)`, `<n>` being the number of tasks, and exits `3`. A window with none, under a floor above 0, is refused as a failed run, exit `1`. The window and the coverage are checked before the floor, so a thin week whose activity state is short of the cutoff exits `1`, not `3`. A run with `--no-ledger` has no floor. ⚖ A bundle the store already holds for the window has none either (the option not taken: the floor is applied to the held bundle's count; that bundle passed it when it was frozen, and a retry with another floor would drop a run whose cells may have ridden). So on a retry exit `0` says that the window has its bundle, which is wider than the `0` of [RETRO-GUARD-LEDGER](guard.md#retro-guard-ledger).

A refused run, a window with no ledger tasks under a floor, a store that raises, and a commit that cannot be read each print `retro pipeline failed: ` and the failure's text as the last stderr line and exit `1`. A run that exits with anything but `0` prints nothing on stdout, writes nothing to the store and no output file, with one exception: an `--output` that cannot be written ends the run with exit `1` after the bundle is frozen, and the retry returns that bundle.

Unverified — expected to hold; no row or no column reads it: the defaults of `--store`, `--now` and `--output`; a store that raises; that `source_revision` and the report names are those of the checkout; a commit that cannot be read; an `--output` that cannot be written.

⚖ **World:** none — every input is a cell of the row or a constant this section names, and `—` in `world` = the row runs in no world (the option not taken: the world `local-store`, the old member's suite).

| description | world | series | checkpoint | activity_until | held | no_ledger | ledger | reports | prior_findings | outcome? | storage_key? | run_id? | guard? | task_count? | previous_finding_ids? | previous_findings_total? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| a ledger-guarded run freezes the window's bundle | — | platform | — | 2026-09-28T00:00:00Z | no | no | `start` | — | — | frozen | platform/runs/20260928T000000Z | r1 | — | 1 | — | 0 |
| ⚖ a retry returns the value the window's key holds | — | platform | — | (invalid) | yes | no | `start` | — | — | held | — | — | — | — | — | — |
| coverage short of the cutoff refuses | — | platform | — | 2026-09-27T23:30:00Z | no | no | `start` | — | — | refused | — | — | — | — | — | — |
| ⚖ no activity state refuses | — | platform | — | — | no | no | `start` | — | — | refused | — | — | — | — | — | — |
| ⚖ an activity state with no `collected_until` refuses | — | platform | — | (invalid) | no | no | `start` | — | — | refused | — | — | — | — | — | — |
| ⚖ a PromQL series freezes coordinates only | — | feedback-triage | — | (invalid) | no | yes | `start` | — | — | frozen | feedback-triage/runs/20260928T000000Z | r1 | external | 0 | — | 0 |
| a published week is refused | — | platform | `{"until": "2026-09-28T00:00:00Z"}` | 2026-09-28T00:00:00Z | no | no | `start` | — | — | refused | — | — | — | — | — | — |
| the run id is one past the checkpoint's | — | platform | `{"until": "2026-09-21T00:00:00Z", "run_id": "r14"}` | 2026-09-28T00:00:00Z | no | no | — | `2026-09-21-platform-r12-opus.md`, `2026-09-14-oracle-r40-opus.md` | — | frozen | platform/runs/20260928T000000Z | r15 | — | 0 | — | 0 |
| the run id counts only the series' own reports | — | platform | — | 2026-09-28T00:00:00Z | no | no | — | `2026-09-21-platform-r12-opus.md`, `2026-09-14-platform-r9-goose.md`, `2026-09-14-oracle-r40-opus.md` | — | frozen | platform/runs/20260928T000000Z | r13 | — | 0 | — | 0 |
| the last 30 prior findings | — | platform | — | 2026-09-28T00:00:00Z | no | no | — | — | `f1` … `f31` | frozen | platform/runs/20260928T000000Z | r1 | — | 0 | `f2` … `f31` | 31 |
| ⚖ the run id ignores a series whose name ends in this one's | — | form | — | 2026-09-28T00:00:00Z | no | no | — | `2026-09-21-platform-r12-opus.md` | — | frozen | form/runs/20260928T000000Z | r1 | — | 0 | — | 0 |

Legend: every row is one `prepare` of the series `series` with `--now` `2026-09-28T05:00:00Z`, so its window ends at `2026-09-28T00:00:00Z` and starts at the checkpoint's `until`, or at `2026-09-21T00:00:00Z` when the store holds no checkpoint; it is given the commit `0123456789abcdef0123456789abcdef01234567` and, for any state, the activity sample `{"population": {"task_count": 0}, "tasks": [], "late_arrivals": []}`. The store holds nothing but what the input cells name. Every row runs with no floor (`min_tasks` `0`). `checkpoint` = the `<series>/checkpoint.json` the store holds; `—` = it holds none. `activity_until`: a time = the store holds the activity state `{"version": 1, "events": [], "items": {}, "collected_until": <the cell>, "observed_at": "2026-09-28T05:00:00Z"}`; `(invalid)` = it holds `{"invalid": true}`; `—` = it holds no activity state. `held`: `yes` = the store holds `{"bundle_id": "0000000000000000000000000000000000000000000000000000000000000000"}` under the window's key; `no` = it holds nothing there. `no_ledger` says whether `--no-ledger` is given. `ledger` = the ledger's rows: `start` = the one row `{"ts": "2026-09-21T00:00:00Z", "key": "homelab#2001", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}], "total_cost_usd": 0.5}`; `—` = no row. `reports` = the file names under `docs/agents/retros/`; `—` = none. `prior_findings`: `f1` … `f31` = `<series>/findings.json` holds `{"findings": [...]}`, the 31 findings `{"id": "f<i>", "mechanism": "m", "surface": "s", "summary": "x", "related_work": [], "status": "open"}` for `i` from 1 to 31, in that order; `—` = the store holds no `<series>/findings.json`. `outcome?`: `frozen` = `prepare` returns a bundle it writes under `<storage_key?>/bundle.json`, whose `bundle_id` re-hashes; `held` = it returns the value the store holds under the window's key, as it is held, and writes nothing; `refused` = it refuses the run and writes nothing. The other expected cells are fields of a `frozen` bundle, `—` on a `held` or `refused` row: `storage_key?`, `run_id?` and `previous_findings_total?` = its field of the same name; `guard?` = its `guard`, `—` = it holds none; `task_count?` = its `ledger.population.task_count`; `previous_finding_ids?` = the `id` of each of its `previous_findings`, in order (`f2` … `f31` = the ids `f2` to `f31`, in that order), `—` = none.

#### Does the `prepare` command freeze a bundle?

| description | world | arguments | checkpoint | activity_until | held | ledger | exit? | stdout? | output? | task_count? | store? | error? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| a week with enough tasks is frozen | — | `--min-tasks 8` | — | 2026-09-28T00:00:00Z | no | 8 tasks | 0 | `frozen activity bundle <id>` | the bundle | 8 | the bundle is added | — |
| the floor is 8 when none is given | — | — | — | 2026-09-28T00:00:00Z | no | 7 tasks | 3 | — | — | — | as it was | `GUARD REFUSED: 7 ledger task(s)…` |
| ⚖ a thin week is quiet and writes nothing | — | `--min-tasks 8` | — | 2026-09-28T00:00:00Z | no | 3 tasks | 3 | — | — | — | as it was | `GUARD REFUSED: 3 ledger task(s)…` |
| ⚖ a week with no task is a failed run, not a quiet one | — | `--min-tasks 8` | — | 2026-09-28T00:00:00Z | no | 0 tasks | 1 | — | — | — | as it was | `retro pipeline failed: …` |
| ⚖ a ledger the store does not hold is a week with no task | — | `--min-tasks 8` | — | 2026-09-28T00:00:00Z | no | — | 1 | — | — | — | as it was | `retro pipeline failed: …` |
| with a floor of 0 an empty week is frozen | — | `--min-tasks 0` | — | 2026-09-28T00:00:00Z | no | 0 tasks | 0 | `frozen activity bundle <id>` | the bundle | 0 | the bundle is added | — |
| ⚖ a retry returns the held bundle whatever the floor | — | `--min-tasks 8` | — | 2026-09-28T00:00:00Z | yes | 3 tasks | 0 | `frozen activity bundle <id>` | the bundle | — | as it was | — |
| a run with no ledger has no floor | — | `--no-ledger --min-tasks 8` | — | — | no | — | 0 | `frozen activity bundle <id>` | the bundle | 0 | the bundle is added | — |
| coverage short of the cutoff fails the run | — | `--min-tasks 8` | — | 2026-09-27T23:30:00Z | no | 8 tasks | 1 | — | — | — | as it was | `retro pipeline failed: …` |
| a published week fails the run | — | `--min-tasks 8` | `{"until": "2026-09-28T00:00:00Z"}` | 2026-09-28T00:00:00Z | no | 8 tasks | 1 | — | — | — | as it was | `retro pipeline failed: …` |
| a floor that is no number is a usage error | — | `--min-tasks many` | — | 2026-09-28T00:00:00Z | no | 8 tasks | 2 | — | — | — | as it was | a usage error |
| a floor below 0 is a usage error | — | `--min-tasks -1` | — | 2026-09-28T00:00:00Z | no | 8 tasks | 2 | — | — | — | as it was | a usage error |
| a thin week short of the cutoff is a failed run | — | `--min-tasks 8` | — | 2026-09-27T23:30:00Z | no | 3 tasks | 1 | — | — | — | as it was | `retro pipeline failed: …` |
| a held value without a `bundle_id` is named `none` | — | `--min-tasks 8` | — | 2026-09-28T00:00:00Z | no id | 8 tasks | 0 | `frozen activity bundle none` | the bundle | — | as it was | — |

Legend: every row is one run of the command — `prepare`, then the cell's `arguments` (`—` = none), then `--output <file> --store <directory> --now 2026-09-28T05:00:00Z`, with no `--series`, `<file>` a path in a directory that exists where no file exists — over a store directory that holds nothing but what the cells name. `checkpoint`, `activity_until` and `held` are as in the first legend, and `no id` in `held` = the store holds `{"series": "platform"}` under the window's key. `ledger` = the `_ledger.jsonl` the store directory holds: `<n> tasks` = `n` lines, each the row `start` of the first legend, the first with the `key` `homelab#2001` and each next one with the number one higher; `0 tasks` = an empty file; `—` = there is no such file. `stdout?` = the one line the command prints, `<id>` being the `bundle_id` of the bundle in `output?`; `—` = nothing. `output?`: `the bundle` = `<file>` holds one line, the JSON value the store holds under `platform/runs/20260928T000000Z/bundle.json` after the run; `—` = there is no file. `task_count?` = the `ledger.population.task_count` of that bundle; `—` = there is no bundle, or it holds none. `store?`: `the bundle is added` = the store holds that one key more, and every other file as it was; `as it was` = every file is as it was, and there is no other. `error?`: `GUARD REFUSED: <n> ledger task(s)…` = the one stderr line starts with that text; `retro pipeline failed: …` = the last stderr line starts with `retro pipeline failed: `; `a usage error` = the first stderr line starts with `usage: `; `—` = nothing on stderr.

#### What does the 60 000-byte budget cut?

| description | world | no_ledger | tasks | ledger_rows | prior_findings | bytes_before | outcome? | tasks? | ledger_rows? | previous_finding_ids? | selected_task_count? | task_count? | previous_findings_total? | bytes_after? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| prior findings go oldest first | — | no | — | — | `f1` … `f31` | 0 + 0 + 30 items of 3 000 + 2 000 = 92 000 | frozen | — | — | `f13` … `f31` | 0 | 0 | 31 | 59 000 |
| ⚖ prior findings go before any task or ledger row | — | no | `t1` … `t10` | `l1` … `l5` | `f1` … `f10` | 10 + 5 + 10 items of 3 000 + 2 000 = 77 000 | frozen | `t1` … `t10` | `l1` … `l5` | `f7` … `f10` | 10 | 5 | 10 | 59 000 |
| ⚖ then the longer sample is cut, `tasks` on a tie | — | no | `t1` … `t15` | `l1` … `l10` | `f1` … `f5` | 15 + 10 + 5 items of 3 000 + 2 000 = 92 000 | frozen | `t1` … `t9` | `l1` … `l10` | — | 9 | 10 | 5 | 59 002 |
| ⚖ a longer ledger sample is cut before `tasks` | — | no | `t1` … `t5` | `l1` … `l20` | — | 5 + 20 + 0 items of 3 000 + 2 000 = 77 000 | frozen | `t1` … `t5` | `l1` … `l14` | — | 5 | 20 | 0 | 59 000 |
| a bundle of exactly the budget is not cut | — | no | `t1` … `t10` | `l1` … `l5` | `f1` … `f4` | 10 + 5 + 4 items of 3 000 + 3 000 = 60 000 | frozen | `t1` … `t10` | `l1` … `l5` | `f1` … `f4` | 10 | 5 | 4 | 60 000 |
| one byte over the budget drops one finding | — | no | `t1` … `t10` | `l1` … `l5` | `f1` … `f4` | 10 + 5 + 4 items of 3 000 + 3 001 = 60 001 | frozen | `t1` … `t10` | `l1` … `l5` | `f2` … `f4` | 10 | 5 | 4 | 57 001 |
| ⚖ a run with no ledger has the same budget | — | yes | — | — | `f1` … `f31` | 0 + 0 + 30 items of 3 000 + 2 000 = 92 000 | frozen | — | — | `f13` … `f31` | 0 | 0 | 31 | 59 000 |
| ⚖ a bundle no cut brings within the budget is refused | — | no | `t1` | — | `f1` | 1 + 0 + 1 items of 3 000 + 60 001 = 66 001 | refused | — | — | — | — | — | — | — |

Legend: every row is one `prepare` of the series `platform` with `--now` `2026-09-28T05:00:00Z`, no floor (`min_tasks` `0`), no committed report and a commit as long as `bytes_before` needs, over a store that holds no checkpoint, no bundle and, unless `no_ledger` is `yes`, an activity state collected through `2026-09-28T00:00:00Z`. `no_ledger` says whether `--no-ledger` is given. `tasks` = the `tasks` of the activity sample, in its order. `ledger_rows` = the tasks the ledger holds in the window, in the pain order of [RETRO-LEDGER-WINDOW](#retro-ledger-window). `prior_findings` = the findings `<series>/findings.json` holds, oldest first; the bundle keeps the last 30. `—` in an input cell = none. An item is one entry of the bundle's `tasks`, of its ledger's `rows` or of its `previous_findings`; each serializes to 2 998 bytes, and with the separator `, ` before the next one it counts as 3 000. `bytes_before` = the size of the bundle before the cut: the items of `tasks`, of `rows` and of `previous_findings` in that order, then the rest, that is the total less 3 000 for each item, then the total. So a dropped item takes 3 000 bytes off, and the last one of a list, which has no separator, 2 998. `outcome?`: `frozen` = `prepare` writes the bundle and returns it; `refused` = it refuses the run and writes nothing, and every other expected cell is `—`. `tasks?`, `ledger_rows?` and `previous_finding_ids?` = the entries of the three lists of the written bundle, in order (on a `frozen` row `—` = the list is empty). `selected_task_count?` and `previous_findings_total?` = its fields of the same name; `task_count?` = its `ledger.population.task_count`; `bytes_after?` = its size, measured as the budget measures it.

#### What does the bundle carry beside its samples?

| description | world | given | field | value? |
|---|---|---|---|---|
| the shape's version | — | — | `schema_version` | `1` |
| the run's window | — | — | `window` | `{"since": "2026-09-21T00:00:00Z", "until": "2026-09-28T00:00:00Z"}` |
| the commit of the clone | — | — | `source_revision` | `"0123456789abcdef0123456789abcdef01234567"` |
| the time of the run | — | — | `prepared_at` | `"2026-09-28T05:00:00Z"` |
| the series | — | — | `series` | `"platform"` |
| the sample's own counters | — | sample `{"population": {"task_count": 4}}` | `population` | `{"task_count": 4}` |
| a field of the sample that `prepare` does not know is carried | — | sample `{"covered_at": "2026-09-28T04:30:00Z"}` | `covered_at` | `"2026-09-28T04:30:00Z"` |
| a field `prepare` sets goes over the sample's | — | sample `{"series": "oracle"}` | `series` | `"platform"` |
| a prior finding is cut to its five fields | — | finding `{"id": "f1", "mechanism": "m", "surface": "s", "summary": "x", "related_work": [], "status": "open", "occurrences": []}` | `previous_findings` | `[{"id": "f1", "mechanism": "m", "surface": "s", "summary": "x", "related_work": []}]` |
| a field a prior finding lacks is not added | — | finding `{"id": "f1", "status": "open"}` | `previous_findings` | `[{"id": "f1"}]` |

Legend: every row is the bundle of the first table's row `a ledger-guarded run freezes the window's bundle`, with one change to what `prepare` is given. `given`: `sample` = the activity sample holds these fields beside, or in place of, those of the first legend; `finding` = `platform/findings.json` holds this one finding; `—` = no change. `value?` = the bundle's field `field`, compared as JSON.

## RETRO-LEDGER-WINDOW

The bundle's `ledger` section is the task ledger (`_ledger.jsonl`, emitted by `agents/ledger.py`)
**windowed, never ranked all-time**: only rows whose `ts` lies inside the [window](glossary.md#window) count — at or after its `since`, before its `until`, so a row stamped exactly at the cutoff belongs to the next window. A task is a row's `key`; one row per task, the emit with the latest `ts` superseding an earlier (mid-flight `snapshot`) one, whatever their order in the ledger. Of two emits of one task with the same `ts` the one later in the ledger is kept. A row with no `ts` counts in no window, and a row with no `key` is the task `<project>#<issue>` of its `project` and `issue` fields.

Population counters are computed over all of the window's tasks before the worst-25 sample: `rows_emitted` = the ledger rows inside the window; `task_count` = the tasks; `snapshot_tasks` = the tasks whose kept row is a `snapshot`; `by_terminal_label` = the tasks per `terminal_label`, `none` for a task whose label is missing or empty; `round_entries` = the rounds of every task; `by_exit_status` = those rounds per `exit_status`, `unknown` for a round whose status is missing or empty; `by_error_class` = those rounds per `error_class`, counting only a round whose class is not missing or empty; `first_touch_by_model` = for each model that ran a task's first round (`unknown` where that round names none), `tasks` (how many tasks it ran first) and `non_clean` (how many of those first rounds did not end `clean`). A task with no rounds counts in no round counter. A label, an `exit_status`, an `error_class` or a first round's `model` that is empty counts as a missing one.

⚖ Only a round recorded `clean` is clean: a first round whose `exit_status` is missing or empty counts in `non_clean`, and in `by_exit_status` under `unknown`; a task whose `terminal_label` is missing or empty counts under `none` (the option not taken: a round with no recorded status left out of `non_clean`, or counted apart from it — that reads an end nobody recorded as a clean one).

The sample (`rows`) is the first 25 tasks in pain order: blocked (`terminal_label` `agent/blocked`) first, then rounds, cost (`total_cost_usd`) and wall time (`wall_time_s`) descending, a missing cost or wall time counting as `0`; in a tie on all four the earlier `ts` comes first. A sampled row carries those of the ledger row's `key`, `stack`, `ts`, `terminal_label`, `issue_state`, `snapshot`, `budget_tier`, `budget_cap_usd`, `total_cost_usd`, `wall_time_s` and `pr_url` that it holds and are not empty (`false` and `0` are values, not empty; a ledger row that holds no `key` is sampled without one), and its `rounds` compacted to `[model, exit_status, error_class, ci]` per round, `null` for a field the round lacks and for an empty `error_class`; an empty `exit_status` or `model` stays `""`. The section is `{"population": …, "rows": …, "row_fields": "rounds = [model, exit_status, error_class, ci] per round"}`. ⚖ A ledger row whose `rounds` is missing or not a list (a number, in the ledger's oldest rows) counts in no round counter and is sampled with `rounds` `[]` (the option not taken: the value is carried as it is held, as the old member does, so that a reader of `rounds` meets a number where it expects a list). The section is computed from the rows and the window alone; reading `_ledger.jsonl` is [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen)'s.

⚖ **World:** none — every input is a cell of the row or a constant this section names, and `—` in `world` = the row runs in no world (the option not taken: a slice of the bucket's `_ledger.jsonl` recorded by island intake — a recorded week holds the rows it happened to have, not a row at the cutoff or a superseded snapshot). The window of every row is `{"since": "2026-09-21T00:00:00Z", "until": "2026-09-28T00:00:00Z"}`. The ledger rows the `ledger` cells name, each one line of `_ledger.jsonl`:

- `aug` = `{"ts": "2026-08-25T10:00:00Z", "key": "homelab#913", "terminal_label": "agent/blocked", "rounds": [{"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}]}`
- `snap` = `{"ts": "2026-09-27T18:30:34Z", "key": "oracle-fleet#753", "terminal_label": "agent/blocked", "snapshot": true, "rounds": [{"model": "m", "exit_status": "ci-failed", "error_class": "ci-red", "ci": false}]}`
- `done` = `{"ts": "2026-09-27T20:00:00Z", "key": "oracle-fleet#753", "terminal_label": "agent/done", "rounds": [{"model": "haiku", "exit_status": "clean", "ci": true}, {"model": "haiku", "exit_status": "clean", "ci": true}]}`
- `cutoff` = `{"ts": "2026-09-28T00:00:00Z", "key": "homelab#2000", "terminal_label": "agent/blocked", "rounds": [{"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}, {"model": "m", "exit_status": "clean"}]}`
- `start` = `{"ts": "2026-09-21T00:00:00Z", "key": "homelab#2001", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}], "total_cost_usd": 0.5}`
- `stuck` = `{"ts": "2026-09-22T09:00:00Z", "key": "homelab#2002", "terminal_label": "agent/blocked", "rounds": [{"model": "sonnet", "exit_status": "max-turns", "error_class": "budget"}], "total_cost_usd": 0.2}`
- `costly` = `{"ts": "2026-09-23T09:00:00Z", "key": "homelab#2003", "terminal_label": "agent/done", "rounds": [{"model": "opus", "exit_status": "clean", "ci": true}], "total_cost_usd": 3.0}`
- `slow` = `{"ts": "2026-09-24T09:00:00Z", "key": "homelab#2004", "terminal_label": "agent/done", "rounds": [{"model": "opus", "exit_status": "clean", "ci": true}], "total_cost_usd": 3.0, "wall_time_s": 900}`
- `bare` = `{"ts": "2026-09-25T09:00:00Z", "key": "homelab#2005", "snapshot": true, "rounds": [{"model": "sonnet"}]}`
- `again` = `{"ts": "2026-09-21T00:00:00Z", "key": "homelab#2001", "terminal_label": "agent/blocked", "rounds": [{"model": "haiku", "exit_status": "max-turns"}]}`
- `undated` = `{"key": "homelab#2006", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}`
- `keyless` = `{"ts": "2026-09-25T10:00:00Z", "project": "homelab", "issue": 2001, "terminal_label": "agent/done", "rounds": [{"model": "opus", "exit_status": "clean", "ci": true}]}`
- `idle` = `{"ts": "2026-09-25T11:00:00Z", "key": "homelab#2007", "terminal_label": "agent/blocked", "rounds": []}`
- `nomodel` = `{"ts": "2026-09-25T12:00:00Z", "key": "homelab#2008", "terminal_label": "agent/done", "rounds": [{"exit_status": "clean", "ci": true}]}`
- `empties` = `{"ts": "2026-09-25T13:00:00Z", "key": "homelab#2009", "terminal_label": "", "rounds": [{"model": "", "exit_status": "", "error_class": "", "ci": false}]}`
- `free` = `{"ts": "2026-09-22T08:00:00Z", "key": "homelab#2010", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}`
- `later` = `{"ts": "2026-09-22T10:00:00Z", "key": "homelab#2011", "terminal_label": "agent/done", "total_cost_usd": 0, "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}`
- `full` = `{"ts": "2026-09-25T14:00:00Z", "key": "homelab#2012", "stack": "platform", "project": "homelab", "issue": 2012, "terminal_label": "agent/done", "issue_state": "closed", "snapshot": false, "budget_tier": "medium", "budget_cap_usd": 5, "total_cost_usd": 0, "wall_time_s": 60, "pr_url": "https://github.com/o/r/pull/1", "reviewer_rounds": 0, "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}`
- `unpriced` = `{"ts": "2026-09-22T11:00:00Z", "key": "homelab#2013", "terminal_label": "agent/done", "rounds": [{"model": "sonnet", "exit_status": "clean", "ci": true}]}`
- `counted` = `{"ts": "2026-09-25T15:00:00Z", "key": "homelab#2014", "terminal_label": "agent/done", "rounds": 3}`
- `nullrounds` = `{"ts": "2026-09-25T16:00:00Z", "key": "homelab#2015", "terminal_label": "agent/done", "rounds": null}`
- `noroundsfield` = `{"ts": "2026-09-25T17:00:00Z", "key": "homelab#2016", "terminal_label": "agent/done"}`
- `n1` … `n26` = for each `i` from 1 to 26 the row `{"ts": "2026-09-26T00:<i in two digits>:00Z", "key": "homelab#<3000 + i>", "terminal_label": "agent/done", "rounds": [{"model": "m", "exit_status": "clean"}]}`

| description | world | ledger | rows_emitted? | task_count? | snapshot_tasks? | by_terminal_label? | round_entries? | by_exit_status? | by_error_class? | first_touch_by_model? | sample? | first_rounds? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ⚖ an August blocked task never re-ranks | — | aug, snap, done, cutoff | 2 | 1 | 0 | `{"agent/done": 1}` | 2 | `{"clean": 2}` | `{}` | `{"haiku": {"tasks": 1, "non_clean": 0}}` | oracle-fleet#753 | `[["haiku", "clean", null, true], ["haiku", "clean", null, true]]` |
| a mid-flight snapshot alone is the task's row | — | snap | 1 | 1 | 1 | `{"agent/blocked": 1}` | 1 | `{"ci-failed": 1}` | `{"ci-red": 1}` | `{"m": {"tasks": 1, "non_clean": 1}}` | oracle-fleet#753 | `[["m", "ci-failed", "ci-red", false]]` |
| ⚖ the latest emit wins whatever its line | — | done, snap | 2 | 1 | 0 | `{"agent/done": 1}` | 2 | `{"clean": 2}` | `{}` | `{"haiku": {"tasks": 1, "non_clean": 0}}` | oracle-fleet#753 | `[["haiku", "clean", null, true], ["haiku", "clean", null, true]]` |
| a row stamped at the window's start counts | — | start | 1 | 1 | 0 | `{"agent/done": 1}` | 1 | `{"clean": 1}` | `{}` | `{"sonnet": {"tasks": 1, "non_clean": 0}}` | homelab#2001 | `[["sonnet", "clean", null, true]]` |
| a row stamped at the cutoff belongs to the next window | — | cutoff | 0 | 0 | 0 | `{}` | 0 | `{}` | `{}` | `{}` | — | — |
| ⚖ blocked first, then rounds, cost and wall time | — | start, stuck, costly, slow, done | 5 | 5 | 0 | `{"agent/done": 4, "agent/blocked": 1}` | 6 | `{"clean": 5, "max-turns": 1}` | `{"budget": 1}` | `{"sonnet": {"tasks": 2, "non_clean": 1}, "opus": {"tasks": 2, "non_clean": 0}, "haiku": {"tasks": 1, "non_clean": 0}}` | homelab#2002, oracle-fleet#753, homelab#2004, homelab#2003, homelab#2001 | `[["sonnet", "max-turns", "budget", null]]` |
| ⚖ a task with no label and a round with no exit status | — | bare | 1 | 1 | 1 | `{"none": 1}` | 1 | `{"unknown": 1}` | `{}` | `{"sonnet": {"tasks": 1, "non_clean": 1}}` | homelab#2005 | `[["sonnet", null, null, null]]` |
| an empty ledger counts nothing | — | — | 0 | 0 | 0 | `{}` | 0 | `{}` | `{}` | `{}` | — | — |
| ⚖ of two emits at one time the later line wins | — | start, again | 2 | 1 | 0 | `{"agent/blocked": 1}` | 1 | `{"max-turns": 1}` | `{}` | `{"haiku": {"tasks": 1, "non_clean": 1}}` | homelab#2001 | `[["haiku", "max-turns", null, null]]` |
| a row with no time counts nowhere | — | undated | 0 | 0 | 0 | `{}` | 0 | `{}` | `{}` | `{}` | — | — |
| ⚖ a row with no key is its project's issue | — | start, keyless | 2 | 1 | 0 | `{"agent/done": 1}` | 1 | `{"clean": 1}` | `{}` | `{"opus": {"tasks": 1, "non_clean": 0}}` | (none) | `[["opus", "clean", null, true]]` |
| a task with no rounds counts in no round counter | — | idle | 1 | 1 | 0 | `{"agent/blocked": 1}` | 0 | `{}` | `{}` | `{}` | homelab#2007 | `[]` |
| a first round that names no model counts as `unknown` | — | nomodel | 1 | 1 | 0 | `{"agent/done": 1}` | 1 | `{"clean": 1}` | `{}` | `{"unknown": {"tasks": 1, "non_clean": 0}}` | homelab#2008 | `[[null, "clean", null, true]]` |
| ⚖ an empty label, status and class read as missing | — | empties | 1 | 1 | 0 | `{"none": 1}` | 1 | `{"unknown": 1}` | `{}` | `{"unknown": {"tasks": 1, "non_clean": 1}}` | homelab#2009 | `[["", "", null, false]]` |
| a row with no cost sorts after one with a cost | — | free, costly | 2 | 2 | 0 | `{"agent/done": 2}` | 2 | `{"clean": 2}` | `{}` | `{"sonnet": {"tasks": 1, "non_clean": 0}, "opus": {"tasks": 1, "non_clean": 0}}` | homelab#2003, homelab#2010 | `[["opus", "clean", null, true]]` |
| ⚖ a tie puts the earlier row first, a missing cost being 0 | — | later, free | 2 | 2 | 0 | `{"agent/done": 2}` | 2 | `{"clean": 2}` | `{}` | `{"sonnet": {"tasks": 2, "non_clean": 0}}` | homelab#2010, homelab#2011 | `[["sonnet", "clean", null, true]]` |
| ⚖ a missing cost does not sort above a cost of 0 | — | unpriced, later | 2 | 2 | 0 | `{"agent/done": 2}` | 2 | `{"clean": 2}` | `{}` | `{"sonnet": {"tasks": 2, "non_clean": 0}}` | homelab#2011, homelab#2013 | `[["sonnet", "clean", null, true]]` |
| no more than 25 tasks are sampled, and all are counted | — | n26, n25, n24, n23, n22, n21, n20, n19, n18, n17, n16, n15, n14, n13, n12, n11, n10, n9, n8, n7, n6, n5, n4, n3, n2, n1 | 26 | 26 | 0 | `{"agent/done": 26}` | 26 | `{"clean": 26}` | `{}` | `{"m": {"tasks": 26, "non_clean": 0}}` | homelab#3001, homelab#3002, homelab#3003, homelab#3004, homelab#3005, homelab#3006, homelab#3007, homelab#3008, homelab#3009, homelab#3010, homelab#3011, homelab#3012, homelab#3013, homelab#3014, homelab#3015, homelab#3016, homelab#3017, homelab#3018, homelab#3019, homelab#3020, homelab#3021, homelab#3022, homelab#3023, homelab#3024, homelab#3025 | `[["m", "clean", null, null]]` |
| ⚖ a row whose rounds are a number counts in no round counter | — | counted | 1 | 1 | 0 | `{"agent/done": 1}` | 0 | `{}` | `{}` | `{}` | homelab#2014 | `[]` |
| ⚖ a row whose rounds are null counts in no round counter | — | nullrounds | 1 | 1 | 0 | `{"agent/done": 1}` | 0 | `{}` | `{}` | `{}` | homelab#2015 | `[]` |
| ⚖ a row that holds no rounds counts in no round counter | — | noroundsfield | 1 | 1 | 0 | `{"agent/done": 1}` | 0 | `{}` | `{}` | `{}` | homelab#2016 | `[]` |

Legend: every row is the `ledger` section of one run whose window is the section's, over a ledger that holds the named ledger rows the `ledger` cell lists, one per line, in the cell's order; `—` in `ledger` = the ledger holds no row. Every expected cell but the last two is the population counter of the same name: a number, or a JSON object compared as JSON (the order of its keys does not count). `sample?` = the `key` of each row of the section's `rows`, in order; `(none)` = that row holds no `key`; `—` = `rows` is empty. `first_rounds?` = the `rounds` of the first row of `rows`, as JSON; `—` = `rows` is empty.

#### What does a sampled row carry?

| description | world | ledger | first_row? | row_fields? |
|---|---|---|---|---|
| an empty text is not carried | — | empties | `{"key": "homelab#2009", "ts": "2026-09-25T13:00:00Z", "rounds": [["", "", null, false]]}` | `rounds = [model, exit_status, error_class, ci] per round` |
| ⚖ `false` and `0` are carried, a field outside the eleven is not | — | full | `{"key": "homelab#2012", "stack": "platform", "ts": "2026-09-25T14:00:00Z", "terminal_label": "agent/done", "issue_state": "closed", "snapshot": false, "budget_tier": "medium", "budget_cap_usd": 5, "total_cost_usd": 0, "wall_time_s": 60, "pr_url": "https://github.com/o/r/pull/1", "rounds": [["sonnet", "clean", null, true]]}` | `rounds = [model, exit_status, error_class, ci] per round` |

Legend: every row is the `ledger` section of one run as in the legend above, `ledger` included. `first_row?` = the first row of the section's `rows`, compared as JSON. `row_fields?` = the section's `row_fields`.

## RETRO-PUBLISH-CHECKPOINT

`publish` publishes one run of a series. It is given the series, `--now`, the store ([RETRO-STORE-READ](#retro-store-read)), the frozen bundle [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen) wrote for the run, each report's model and markdown, and the URL of the report PR (`--pr`). It refuses the run, and writes nothing, when the bundle's `series` is not the series; when the bundle's `bundle_id` does not re-hash (the sha256 of the bundle's other fields, serialized as [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen) serializes them); when the store holds a checkpoint for the series (`<series>/checkpoint.json`) whose `until` is neither the bundle's `since` (the next week) nor the bundle's `until` (a re-publish of the published week); when the bundle's `until` is before that checkpoint's `until`, so the checkpoint never moves backwards; or when no report parses. A series whose store holds no checkpoint has none to be contiguous with, so its bundle is never refused as non-contiguous. A held checkpoint that is not an object, or that holds no `until` in the form of `$defs.timestamp`, refuses the run and nothing is written, as [RETRO-WINDOW-CUTOFF](#retro-window-cutoff) raises on it. ⚖ That holds for the empty values `{}` and `[]` as well (the option not taken: they read as no checkpoint, as in the old member, and the run then moves a coverage it could not read).

Every report's findings block is parsed before anything is written ([RETRO-FINDINGS-BLOCK](findings.md#retro-findings-block)): a report whose markdown holds one fenced code block with the info string `retro-findings-json` and the content `{"schema_version": 1, "findings": []}` parses, with no candidate, and a report that holds no such block is refused with `report requires exactly one retro-findings-json block`. A refused report is excluded from the findings and recorded in the publication's `findings.report_defects` as `{"model": <its model>, "report": <the sha256, in lower-case hex, of its markdown encoded as UTF-8>, "error": <the refusal's text>}`, in the order the reports are given, while its markdown is still published. Only a run in which no report parses is refused: one model's missing block is a recorded partial, never a lost week. ⚖ `publish` takes each markdown as it is given and applies no report floor: the floor of 20 content lines is [RETRO-REPORT-FLOOR](cell.md#retro-report-floor)'s, applied by the cell and the harvest before `publish` is given the report, so a report of fewer content lines that parses is published (the option not taken: `publish` applies the floor again and refuses such a report as a defect).

⚖ When two reports of one model are given, the publication holds the later one's markdown, and the findings and `report_defects` count both reports (the option not taken: the run is refused; `--report` names a model once per leg, and a second report under one name would then lose the week).

A run that is not refused writes the publication under `<the bundle's storage_key>/publication.json`, then the checkpoint under `<series>/checkpoint.json` (unverified — expected in that order; no row observes the order), each replacing what the store held under its key. The publication is `{"bundle_id": <the bundle's>, "window": <the bundle's>, "report_pr": <--pr>, "published_at": <--now>, "reports": {<model>: <its markdown>, …}, "findings": <the finding state>}`, the keys of `reports` in the order the reports are given. The finding state is what [RETRO-FINDINGS-IDENTITY](findings.md#retro-findings-identity) gives when the candidates of the reports that parsed are added, in the order the reports are given, to no previous state at `--now` (its `checked_at` is `--now`), each report's candidates with its model and, as each occurrence's `report`, the sha256 in lower-case hex of its markdown encoded as UTF-8 — the value `report_defects` uses — with `report_defects` set. The checkpoint is `{"until": <the bundle's window until>, "covered_at": <the bundle's covered_at, else its prepared_at>, "bundle_id": <the bundle's>, "run_id": <the bundle's>, "report_pr": <--pr>}`. Publication does not depend on whether the report PR has merged (unverified — expected to hold; `publish` reads no PR state, and no row varies it).

⚖ The checkpoint's `covered_at` is the bundle's own `covered_at`: the `observed_at` of the activity state the bundle was made from ([RETRO-ACTIVITY-SCORE](activity.md#retro-activity-score)), so whatever was observed later counts as not yet published (the option not taken: the bundle's `prepared_at`, which the old member writes; a collection pass that starts before the bundle is prepared and ends after its state was read observes events no bundle holds, and the next prune would forget them). A bundle that holds no `covered_at`, or `null`, gives its `prepared_at`: a bundle made with `--no-ledger` read no activity state.

⚖ A bundle whose `until` is before the held checkpoint's `until` is refused before anything is written, the publication included (the option not taken: the old member's order, which writes the publication and then refuses to move the checkpoint). Only a bundle whose window ends before it starts can be contiguous with the checkpoint and still move it backwards; [RETRO-WINDOW-CUTOFF](#retro-window-cutoff) never gives such a window.

⚖ The finding state of a publication carries no reconciliation: deciding a finding against GitHub is [RETRO-FINDINGS-RECONCILE](findings.md#retro-findings-reconcile)'s, in the `reconcile` action, which reads the publications' `reports` again (the option not taken: the old member's reconciliation with GitHub reads disabled, which gives each finding a decision that read nothing).

⚖ `publish` takes the bundle as a JSON object and each report as its model and its markdown. Reading the `--bundle` file and the `--report MODEL=PATH` files is the `publish` command's (`publish --bundle --report MODEL=PATH … --pr URL`; the option not taken: a `publish` that reads the bundle and report files itself, given their paths). `python3 -m retro_island.pipeline publish --bundle FILE --report MODEL=PATH [--report MODEL=PATH …] --pr URL [--series S] [--store DIR] [--now T]` is the command; `--series`, `--store` and `--now` are those of [RETRO-RECONCILE-RUN](reconcile.md#retro-reconcile-run), so the series is `platform` when no `--series` is given. `--bundle`, at least one `--report` and `--pr` are required, and each `--report` is `MODEL=PATH` with a model and a path of at least one character each (`cli.report` of [`pipeline.schema.json`](pipeline.schema.json)): a run without one of the three, or with a `--report` that holds no `=`, nothing before its first `=` or nothing after it, is a usage error — exit `2`, a first stderr line starting `usage: `, nothing written. ⚖ A `--report`'s model is the text before its first `=` and its path the rest (the option not taken: the last `=`, which splits a path that holds one; the harvest's models are file names, which hold none). The command reads the bundle file as JSON and each report file as text, in the order the `--report`s are given, and gives them to `publish`. A published run prints one line, `published evidence coverage through <the bundle's window until>`, and exits `0`. A refused run, a bundle file or a report file that cannot be read, a bundle file that is not JSON or does not hold a JSON object with a `window` (its `since` and `until`), a `storage_key`, a `prepared_at` and a `run_id`, and a store that raises each print `retro pipeline failed: ` and the failure's text as the last stderr line, print nothing on stdout, write nothing and exit `1`.

⚖ The stdout of a published run is that one line (the option not taken: the publication as JSON; no caller reads it, and the publication is in the store).

Unverified — expected to hold; no row or no column reads it: the defaults of `--store` and `--now`; a store that raises; a bundle object without a `window`, a `storage_key` or a `prepared_at` (exit `1`, nothing written; the row reads one without a `run_id`).

⚖ **World:** none — every input is a cell of the row or a constant its legend names, and `—` in `world` = the row runs in no world (the option not taken: the world `local-store`, the old member's suite, whose entry describes no report).

| description | world | checkpoint | bundle_series | since | until | bundle_id | reports | outcome? | checkpoint_after? | report_defects? |
|---|---|---|---|---|---|---|---|---|---|---|
| no parseable report is refused, and no checkpoint is written | — | — | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (no block) | refused | — | — |
| a valid report publishes | — | — | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | published | 2026-09-28T00:00:00Z | [] |
| ⚖ one block-less cell is a recorded partial | — | — | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block), `goose` (no block) | published | 2026-09-28T00:00:00Z | [`goose`] |
| a window that starts at the checkpoint publishes | — | 2026-09-21T00:00:00Z | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | published | 2026-09-28T00:00:00Z | [] |
| ⚖ the published week publishes again | — | 2026-09-28T00:00:00Z | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | published | 2026-09-28T00:00:00Z | [] |
| a window that leaves a gap is refused | — | 2026-09-14T00:00:00Z | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | refused | 2026-09-14T00:00:00Z | — |
| a bundle of another series is refused | — | — | feedback-triage | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | refused | — | — |
| a bundle that does not re-hash is refused | — | — | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | 0…0 | `opus` (block) | refused | — | — |
| ⚖ coverage never moves backwards | — | 2026-10-05T00:00:00Z | platform | 2026-10-05T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | refused | 2026-10-05T00:00:00Z | — |
| ⚖ a held checkpoint without an `until` refuses the run | — | (none) | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | refused | (none) | — |
| ⚖ a held checkpoint that is no object refuses the run | — | (a list) | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | refused | (a list) | — |
| a held `until` that is a date alone refuses the run | — | 2026-09-21 | platform | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | re-hashes | `opus` (block) | refused | 2026-09-21 | — |

Legend: every row is one `publish` of the series `platform` with `--now` `2026-09-28T06:00:00Z` and `--pr` `https://github.com/teststuffstash/homelab/pull/1`, over a store that holds nothing but the checkpoint the `checkpoint` cell names. `checkpoint`: a time = the store holds, under `platform/checkpoint.json`, `{"until": <the cell>, "covered_at": "2026-09-14T05:00:00Z", "bundle_id": "1111111111111111111111111111111111111111111111111111111111111111", "run_id": "r1", "report_pr": "https://github.com/teststuffstash/homelab/pull/0"}`; `(none)` = it holds `{}` there; `(a list)` = it holds `[]` there; `—` = it holds no checkpoint. The bundle is `{"schema_version": 1, "series": <bundle_series>, "window": {"since": <since>, "until": <until>}, "ledger": {"population": {"task_count": 0}, "rows": []}, "run_id": "r2", "source_revision": "0123456789abcdef0123456789abcdef01234567", "prepared_at": "2026-09-28T05:00:00Z", "storage_key": "<bundle_series>/runs/<until without its - and :>", "bundle_id": <bundle_id>}`; `bundle_id`: `re-hashes` = the sha256 of the bundle's other fields as [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen) serializes them, `0…0` = 64 zeros. `reports` lists, in the order they are given, the models whose report `publish` is given: `(block)` = its markdown is the line `# <model>`, then one fenced code block with the info string `retro-findings-json` and the content `{"schema_version": 1, "findings": []}`; `(no block)` = its markdown is the line `# <model>` alone. `outcome?`: `published` = `publish` returns, and the store holds the publication and the checkpoint the section gives; `refused` = `publish` refuses the run, and the store holds what it held before. `checkpoint_after?` = the `until` of `platform/checkpoint.json` after the run; `(none)` = the store holds `{}` there; `(a list)` = it holds `[]` there; `—` = the store holds none. `report_defects?` = the `model` of each entry of the publication's `findings.report_defects`, in order, each entry's `error` being `report requires exactly one retro-findings-json block`; `[]` = none; `—` = no publication is written.

#### What does the checkpoint call covered?

| description | world | bundle_covered_at | covered_at? |
|---|---|---|---|
| ⚖ a week is covered up to the pass its bundle was made from | — | 2026-09-28T04:30:00Z | 2026-09-28T04:30:00Z |
| a bundle that read no activity state is covered up to its own time | — | — | 2026-09-28T05:00:00Z |
| a `covered_at` of `null` reads as none | — | null | 2026-09-28T05:00:00Z |

Legend: every row is the `publish` of the row `a valid report publishes` above, its bundle holding one more field, `covered_at`, with the value `bundle_covered_at` gives; `null` = JSON's `null`; `—` = the bundle holds no such field. The bundle's `prepared_at` is `2026-09-28T05:00:00Z` and its `bundle_id` re-hashes. `covered_at?` = the `covered_at` of the `platform/checkpoint.json` the store holds after the run.

#### What does a publication say of its reports?

| description | world | before | reports | reports? | findings? | occurrences? | report_defects? | decided? |
|---|---|---|---|---|---|---|---|---|
| ⚖ a finding is published without a decision | — | — | `opus` (C) | `opus` 1 | 1 | `opus` 1 | [] | no |
| one candidate of two models is one finding | — | — | `opus` (C), `goose` (C) | `opus` 1, `goose` 2 | 1 | `opus` 1, `goose` 2 | [] | no |
| ⚖ of two reports of one model the later is published | — | — | `opus` (C), `opus` (no block) | `opus` 2 | 1 | `opus` 1 | `opus` 2 | no |
| a publication replaces the one held | — | a publication | `opus` (block) | `opus` 1 | 0 | none | [] | — |

Legend: every row is the `publish` of the row `a valid report publishes` above with the reports `reports` lists, in that order. `(block)` and `(no block)` are as in the first legend; `(C)` = the markdown is the line `# <model>`, then one fenced `retro-findings-json` block with the content `{"schema_version": 1, "findings": [{"mechanism": "m", "surface": "s", "summary": "x", "evidence": ["https://github.com/o/r/issues/1"]}]}`. `before`: `a publication` = the store holds `{"reports": {"haiku": "old"}}` under `platform/runs/20260928T000000Z/publication.json` before the run; `—` = it holds none. The expected cells are read from the publication under that key after the run, whose `report_pr` is `https://github.com/teststuffstash/homelab/pull/1` and whose `published_at` is `2026-09-28T06:00:00Z` in every row. In them `<model> <n>` names the `n`-th report given, and that model. `reports?` = the keys of its `reports` in order, each with the report whose markdown it holds. `findings?` = the number of its findings. `occurrences?` = the occurrences of its one finding in order, each `model` with the report whose sha256 its `report` holds; `none` = there is no finding. `report_defects?` = its `findings.report_defects` in order, each `model` with the report whose sha256 its `report` holds; `[]` = none. `decided?`: `no` = its finding holds no `decision` and no `reconciliation`; `—` = there is no finding.

#### Does the `publish` command publish?

| description | world | arguments | bundle file | report files | exit? | stdout? | reports? | checkpoint_after? | error? |
|---|---|---|---|---|---|---|---|---|---|
| a published run prints its coverage | — | `--bundle b.json --report opus=opus.md --pr <pr>` | the bundle | `opus.md` (block) | 0 | `published evidence coverage through 2026-09-28T00:00:00Z` | `opus` | 2026-09-28T00:00:00Z | — |
| ⚖ the model is the text before the first `=` | — | `--bundle b.json --report 2026-09-28-platform-r2-opus.md=r=1.md --pr <pr>` | the bundle | `r=1.md` (block) | 0 | `published evidence coverage through 2026-09-28T00:00:00Z` | `2026-09-28-platform-r2-opus.md` | 2026-09-28T00:00:00Z | — |
| reports are published in the order given, a block-less one too | — | `--bundle b.json --report opus=opus.md --report goose=goose.md --pr <pr>` | the bundle | `opus.md` (block), `goose.md` (no block) | 0 | `published evidence coverage through 2026-09-28T00:00:00Z` | `opus`, `goose` | 2026-09-28T00:00:00Z | — |
| a refused run writes nothing | — | `--bundle b.json --report opus=opus.md --pr <pr>` | another series | `opus.md` (block) | 1 | — | — | — | `retro pipeline failed: …` |
| no parseable report writes nothing | — | `--bundle b.json --report opus=opus.md --pr <pr>` | the bundle | `opus.md` (no block) | 1 | — | — | — | `retro pipeline failed: …` |
| a bundle file that is not JSON writes nothing | — | `--bundle b.json --report opus=opus.md --pr <pr>` | not json | `opus.md` (block) | 1 | — | — | — | `retro pipeline failed: …` |
| a report file that does not exist writes nothing | — | `--bundle b.json --report opus=opus.md --pr <pr>` | the bundle | — | 1 | — | — | — | `retro pipeline failed: …` |
| ⚖ a run without `--pr` is a usage error | — | `--bundle b.json --report opus=opus.md` | the bundle | `opus.md` (block) | 2 | — | — | — | a usage error |
| ⚖ a report without `=` is a usage error | — | `--bundle b.json --report opus.md --pr <pr>` | the bundle | `opus.md` (block) | 2 | — | — | — | a usage error |
| a report with no model is a usage error | — | `--bundle b.json --report =opus.md --pr <pr>` | the bundle | `opus.md` (block) | 2 | — | — | — | a usage error |
| a report with no path is a usage error | — | `--bundle b.json --report opus= --pr <pr>` | the bundle | `opus.md` (block) | 2 | — | — | — | a usage error |
| a bundle file that does not exist writes nothing | — | `--bundle b.json --report opus=opus.md --pr <pr>` | — | `opus.md` (block) | 1 | — | — | — | `retro pipeline failed: …` |
| a bundle without a `run_id` writes nothing | — | `--bundle b.json --report opus=opus.md --pr <pr>` | no run id | `opus.md` (block) | 1 | — | — | — | `retro pipeline failed: …` |

Legend: every row is one run of the command — `publish`, then the cell's `arguments`, then `--store <directory> --now 2026-09-28T06:00:00Z`, with no `--series` — over a store directory that holds nothing, from a working directory that holds nothing but the files the cells name. `<pr>` = `https://github.com/teststuffstash/homelab/pull/1`. `bundle file` = what `b.json` holds: `the bundle` = the bundle of the first table's legend with `bundle_series` `platform`, `since` `2026-09-21T00:00:00Z`, `until` `2026-09-28T00:00:00Z` and a `bundle_id` that re-hashes, as JSON; `another series` = the same with `bundle_series` `feedback-triage` (its `bundle_id` re-hashing); `no run id` = `the bundle` without its `run_id` (its `bundle_id` re-hashing); `not json` = the text `not json`; `—` = there is no such file. `report files` = the files the working directory holds besides `b.json`: `(block)` and `(no block)` = the markdown the first table's legend gives a report of that kind, for the model whose `--report` names the file; `—` = it holds none. `exit?` = the command's exit code. `stdout?` = the one line it prints; `—` = nothing. `reports?` = the keys of the written `platform/runs/20260928T000000Z/publication.json`'s `reports`, in order; `—` = no publication is written. `checkpoint_after?` = the `until` of `platform/checkpoint.json` after the run; `—` = the store holds none. `error?`: `retro pipeline failed: …` = the last stderr line starts with `retro pipeline failed: `; `a usage error` = the run stops at its arguments and the first stderr line starts with `usage: `; `—` = neither. In every row with `—` in `reports?` the store directory holds nothing after the run.

## RETRO-STORE-READ

A store holds the series' state: JSON values under the keys of [`$defs.store_keys`](pipeline.schema.json), read with `get(key, default)` and written with `put(key, value)`; `publications(series)` lists the keys of a series' publications, and `checkpoints()` the keys of all series' checkpoints. ⚖ A store checks no shape: it holds whatever JSON value it is given under the key it is given (the option not taken: a store that refuses a value its key's schema does not admit; the requirement that reads a record checks it). There are two, with the same keys: the bucket (`s3://<bucket>/_retro/<key>`) and a local directory (`<directory>/<key>`, the `--store` of a rehearsal). ⚖ Both keep the keys and the JSON values of the old member's store, so state the old member wrote reads in either, and state either wrote reads in the old member (the option not taken: a layout of its own, which would make the switch-over a migration of the bucket; unverified — expected to hold).

A key that does not exist reads as the caller's default (a first run); any other read failure — auth, network, an unknown s5cmd error — raises and fails the action, so a transient fault never resets a checkpoint or the accumulated activity. ⚖ A value that is held and is not JSON raises as well (the option not taken: it reads as the default, which would reset the state the read could not parse). A write that fails raises.

The bucket is read, written and listed with one `s5cmd` run per call: `cat <object>` for a `get`, `cp <file> <object>` for a `put`, `<object>` = `s3://<bucket>/_retro/<key>`, and `ls` for a list (below). A `get` is a first run only when its run ends non-zero and the run's stderr holds one of s5cmd's spellings of a missing key (`given object … not found` on Garage, `NoSuchKey`, `specified key does not exist`). ⚖ A run that gives no answer — the command cannot be started, or does not end within 120 seconds — raises (the option not taken: it reads as the default; unverified for the bound, which no row runs — expected to hold). Reads go through the reader key, writes through the writer key. A write to the directory makes the directories its key names, and replaces the file in one step, so that a reader never sees half a value (unverified for the one step — expected to hold).

`publications(series)` answers the keys `<series>/runs/<until>/publication.json` the store holds, in ascending order, which is the order of their windows; a run directory that holds no `publication.json` is not listed. The bucket answers it from one run with the reader key, `ls s3://<bucket>/_retro/<series>/runs/*/publication.json`: each stdout line is one object, and its last word is the object's key after `<series>/runs/`. A run that ends non-zero with `no object found` in its stderr is a series with no publication, and the list is empty. ⚖ Every other failure raises, `NoSuchKey` included (the option not taken: `NoSuchKey` reads as an empty list, as in the old member; no list was ever seen to answer it, and an empty list ends the daily run without a trace).

`checkpoints()` answers the keys `<series>/checkpoint.json` the store holds, in ascending order. The bucket answers it from one run with the reader key, `ls s3://<bucket>/_retro/*/checkpoint.json`: each stdout line is one object, and its last word is the object's key after `_retro/`. What a run that ends non-zero, or gives no answer, means is as for `publications(series)`: `no object found` is the empty list, every other failure raises.

`ledger()` answers the rows of the task ledger, one JSON value per line of `_ledger.jsonl`, in the order of the lines; a blank line is no row. The ledger is not one of the series' keys: in the bucket it is the object `s3://<bucket>/_ledger.jsonl`, beside `_retro/`, read with one `cat` run and the reader key; in a directory it is the file `<directory>/_ledger.jsonl`. A store never writes it (unverified — expected to hold; no row). ⚖ A ledger the store does not hold has no rows, by the same spellings of a missing key as a `get` (the option not taken: it raises; a floor above 0 already fails a week with no task, and a store a rehearsal starts from holds no ledger). Every other failure raises, a run that gives no answer included. ⚖ A line that is not JSON raises (the option not taken: the line is skipped, which counts a week's tasks short and can turn a full week into a quiet one).

> **External:** s5cmd 2.3 against Garage reports an absent key as `given object <object> not found`, with exit code 1 and nothing on stdout (read off the wire 2026-10-02, `retro_pipeline.py` `missing()`, and 2026-12-22: `ERROR "cat s3://agent-transcripts/_retro/platform/no-such-key-intake-probe.json": given object s3://agent-transcripts/_retro/platform/no-such-key-intake-probe.json not found`); the other two spellings are the old member's for other backends and were not read on a wire; the rows state what the store does on them. Read 2026-12-23: the list of a series with no publication answers exit code 1, nothing on stdout and `ERROR "ls s3://agent-transcripts/_retro/no-such-series/runs/*/publication.json": no object found`; the list of a bucket that does not exist answers exit code 1 and `NoSuchBucket: Bucket not found`. Read 2026-12-24: the list of the checkpoints answers exit code 0 and one line per object, `2026/12/23 05:06:24               241  feedback-triage/checkpoint.json` and `2026/12/21 05:47:08               237  platform/checkpoint.json`; the same list with a file name no series holds answers exit code 1, nothing on stdout and `ERROR "ls s3://agent-transcripts/_retro/*/no-such-checkpoint.json": no object found`.

⚖ **World:** none — every input is a cell of the row or a constant its legend names, and `—` in `world` = the row runs in no world. What the bucket answers is the exit code and the two streams of the `s5cmd` run (the option not taken: a recorded world of the bucket's answers — a recorded entry holds an HTTP status and a body, which an `s5cmd` run does not answer, and the answer to a wrong key can be recorded only by sending one).

| description | world | call | key | value | exit | stdout | stderr | command? | key_used? | result? |
|---|---|---|---|---|---|---|---|---|---|---|
| a held key reads its value | — | get | `platform/checkpoint.json` | — | 0 | `{"until": "2026-12-14T00:00:00Z"}` | — | `cat s3://agent-transcripts/_retro/platform/checkpoint.json` | reader | `{"until": "2026-12-14T00:00:00Z"}` |
| an absent key is a first run | — | get | `platform/checkpoint.json` | — | 1 | — | `ERROR "cat s3://agent-transcripts/_retro/platform/checkpoint.json": given object s3://agent-transcripts/_retro/platform/checkpoint.json not found` | `cat s3://agent-transcripts/_retro/platform/checkpoint.json` | reader | the default |
| an absent key spelled `NoSuchKey` is a first run | — | get | `platform/checkpoint.json` | — | 1 | — | `NoSuchKey` | `cat s3://agent-transcripts/_retro/platform/checkpoint.json` | reader | the default |
| an absent key spelled by its message is a first run | — | get | `platform/checkpoint.json` | — | 1 | — | `The specified key does not exist.` | `cat s3://agent-transcripts/_retro/platform/checkpoint.json` | reader | the default |
| ⚖ an unreadable bucket never resets state | — | get | `platform/checkpoint.json` | — | 1 | — | `AccessDenied` | `cat s3://agent-transcripts/_retro/platform/checkpoint.json` | reader | raises |
| ⚖ a held value that is not JSON raises | — | get | `platform/checkpoint.json` | — | 0 | `not json` | — | `cat s3://agent-transcripts/_retro/platform/checkpoint.json` | reader | raises |
| ⚖ a run with no answer raises | — | get | `platform/checkpoint.json` | — | none | — | — | `cat s3://agent-transcripts/_retro/platform/checkpoint.json` | reader | raises |
| a write goes through the writer key | — | put | `platform/checkpoint.json` | `{"until": "2026-12-14T00:00:00Z"}` | 0 | — | — | `cp <file> s3://agent-transcripts/_retro/platform/checkpoint.json` | writer | written |
| a failed write raises | — | put | `platform/checkpoint.json` | `{"until": "2026-12-14T00:00:00Z"}` | 1 | — | `AccessDenied` | `cp <file> s3://agent-transcripts/_retro/platform/checkpoint.json` | writer | raises |

Legend: every row of this table is one call of the bucket store for the bucket `agent-transcripts`. `call` = `get` or `put`; `key` = the key the call is given; `value` = the value a `put` is given, `—` = the call is a `get`. Every `get` is given the default `"first run"`. `exit`, `stdout` and `stderr` are what the call's one `s5cmd` run answers: its exit code and what it wrote to each stream; `—` = it wrote nothing to that stream; `none` in `exit` = the run gave no answer. `command?` = the arguments of that run after `s5cmd --endpoint-url <endpoint>`; `<file>` = a file that holds the value as JSON when the run starts. `key_used?` = the key the run is made with, `reader` or `writer`. `result?`: for a `get`, the value it answers, `the default` = the default it was given; `written` = the `put` returns; `raises` = the call raises.

| description | world | held | call | key | value | result? | holds? |
|---|---|---|---|---|---|---|---|
| an absent file is a first run | — | — | get | `platform/checkpoint.json` | — | the default | — |
| a held file reads its value | — | `{"until": "2026-12-14T00:00:00Z"}` | get | `platform/checkpoint.json` | — | `{"until": "2026-12-14T00:00:00Z"}` | `{"until": "2026-12-14T00:00:00Z"}` |
| ⚖ a file that is not JSON raises | — | `not json` | get | `platform/checkpoint.json` | — | raises | `not json` |
| a write is held under its key | — | — | put | `platform/checkpoint.json` | `{"until": "2026-12-14T00:00:00Z"}` | written | `{"until": "2026-12-14T00:00:00Z"}` |
| a write replaces the held value whole | — | `{"until": "2026-12-07T00:00:00Z", "run_id": "r12"}` | put | `platform/checkpoint.json` | `{"until": "2026-12-14T00:00:00Z"}` | written | `{"until": "2026-12-14T00:00:00Z"}` |
| a write makes the directories its key names | — | — | put | `platform/runs/20261214T000000Z/bundle.json` | `{"series": "platform"}` | written | `{"series": "platform"}` |

Legend: every row of this table is one call of the directory store on a directory that exists and holds nothing but the file `held` names. `held` = the text the file `<directory>/<key>` holds before the call; `—` = the file does not exist. `call`, `key`, `value`, the default a `get` is given and `result?` are as in the legend above. `holds?` = what the file `<directory>/<key>` holds after the call: the JSON value it holds, `not json` = the text it held before, unchanged; `—` = the file does not exist.

| description | world | exit | stdout | stderr | command? | key_used? | publications? |
|---|---|---|---|---|---|---|---|
| the publications of a series are listed in order | — | 0 | `2026/12/21 05:47:08             88607  20261221T000000Z/publication.json` / `2026/12/14 05:40:56             61828  20261214T000000Z/publication.json` | — | `ls s3://agent-transcripts/_retro/platform/runs/*/publication.json` | reader | `platform/runs/20261214T000000Z/publication.json`, `platform/runs/20261221T000000Z/publication.json` |
| a series with no publication | — | 1 | — | `ERROR "ls s3://agent-transcripts/_retro/platform/runs/*/publication.json": no object found` | `ls s3://agent-transcripts/_retro/platform/runs/*/publication.json` | reader | none |
| ⚖ a list the bucket refuses is never an empty one | — | 1 | — | `AccessDenied` | `ls s3://agent-transcripts/_retro/platform/runs/*/publication.json` | reader | raises |
| ⚖ a list with no answer raises | — | none | — | — | `ls s3://agent-transcripts/_retro/platform/runs/*/publication.json` | reader | raises |
| ⚖ a list that answers `NoSuchKey` is never an empty one | — | 1 | — | `NoSuchKey` | `ls s3://agent-transcripts/_retro/platform/runs/*/publication.json` | reader | raises |

Legend: every row is one `publications("platform")` of the bucket store for the bucket `agent-transcripts`. `exit`, `stdout`, `stderr`, `command?` and `key_used?` are as in the first table's legend; ` / ` in `stdout` separates two lines. `publications?` = the keys the call answers, in order; `none` = the empty list; `raises` = the call raises.

| description | world | held | publications? |
|---|---|---|---|
| a directory lists its publications in order | — | `platform/runs/20261221T000000Z/publication.json`, `platform/runs/20261214T000000Z/publication.json`, `feedback-triage/runs/20261214T000000Z/publication.json` | `platform/runs/20261214T000000Z/publication.json`, `platform/runs/20261221T000000Z/publication.json` |
| a run that was not published is not listed | — | `platform/runs/20261221T000000Z/bundle.json` | none |

Legend: every row is one `publications("platform")` of the directory store on a directory that holds nothing but the files `held` names, each holding `{}`. `publications?` is as in the legend above.

| description | world | exit | stdout | stderr | command? | key_used? | checkpoints? |
|---|---|---|---|---|---|---|---|
| the checkpoints of all series are listed in order | — | 0 | `2026/12/21 05:47:08               237  platform/checkpoint.json` / `2026/12/23 05:06:24               241  feedback-triage/checkpoint.json` | — | `ls s3://agent-transcripts/_retro/*/checkpoint.json` | reader | `feedback-triage/checkpoint.json`, `platform/checkpoint.json` |
| no series has published | — | 1 | — | `ERROR "ls s3://agent-transcripts/_retro/*/checkpoint.json": no object found` | `ls s3://agent-transcripts/_retro/*/checkpoint.json` | reader | none |
| ⚖ a checkpoint list the bucket refuses is never an empty one | — | 1 | — | `AccessDenied` | `ls s3://agent-transcripts/_retro/*/checkpoint.json` | reader | raises |
| ⚖ a checkpoint list with no answer raises | — | none | — | — | `ls s3://agent-transcripts/_retro/*/checkpoint.json` | reader | raises |

Legend: every row is one `checkpoints()` of the bucket store for the bucket `agent-transcripts`. `exit`, `stdout`, `stderr`, `command?` and `key_used?` are as in the legends above. `checkpoints?` = the keys the call answers, in order; `none` = the empty list; `raises` = the call raises.

| description | world | held | checkpoints? |
|---|---|---|---|
| a directory lists the checkpoints of all series in order | — | `platform/checkpoint.json`, `feedback-triage/checkpoint.json`, `platform/runs/20261221T000000Z/bundle.json` | `feedback-triage/checkpoint.json`, `platform/checkpoint.json` |
| a series that has not published is not listed | — | `platform/runs/20261221T000000Z/bundle.json` | none |

Legend: every row is one `checkpoints()` of the directory store on a directory that holds nothing but the files `held` names, each holding `{}`. `checkpoints?` is as in the legend above.

| description | world | exit | stdout | stderr | command? | key_used? | rows? |
|---|---|---|---|---|---|---|---|
| the ledger is read from beside the series' keys | — | 0 | `{"key": "homelab#1"}` / `{"key": "homelab#2"}` | — | `cat s3://agent-transcripts/_ledger.jsonl` | reader | `homelab#1`, `homelab#2` |
| ⚖ a ledger the bucket does not hold has no rows | — | 1 | — | `ERROR "cat s3://agent-transcripts/_ledger.jsonl": given object s3://agent-transcripts/_ledger.jsonl not found` | `cat s3://agent-transcripts/_ledger.jsonl` | reader | none |
| a ledger the bucket refuses raises | — | 1 | — | `AccessDenied` | `cat s3://agent-transcripts/_ledger.jsonl` | reader | raises |
| ⚖ a ledger line that is not JSON raises | — | 0 | `{"key": "homelab#1"}` / `not json` | — | `cat s3://agent-transcripts/_ledger.jsonl` | reader | raises |
| ⚖ a ledger read with no answer raises | — | none | — | — | `cat s3://agent-transcripts/_ledger.jsonl` | reader | raises |

Legend: every row is one `ledger()` of the bucket store for the bucket `agent-transcripts`. `exit`, `stdout`, `stderr`, `command?` and `key_used?` are as in the legends above. `rows?` = the `key` of each row the call answers, in order; `none` = no row; `raises` = the call raises.

| description | world | held | rows? |
|---|---|---|---|
| a directory's ledger is read, a blank line is no row | — | `{"key": "homelab#1"}` / (blank) / `{"key": "homelab#2"}` | `homelab#1`, `homelab#2` |
| ⚖ a directory with no ledger has no rows | — | — | none |
| ⚖ a directory's ledger line that is not JSON raises | — | `{"key": "homelab#1"}` / `not json` | raises |

Legend: every row is one `ledger()` of the directory store on a directory that holds nothing but the file `_ledger.jsonl` with the lines `held` gives, separated by ` / `, `(blank)` being an empty line; `—` = the directory holds no file. `rows?` is as in the legend above.
