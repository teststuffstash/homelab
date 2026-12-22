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
| [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen) | `$defs.bundle` | `1` coverage short · `3` quiet | 🚧 WIP → #4815 — no evidence pipeline yet (suite: `retro-activity-window`) |
| [RETRO-LEDGER-WINDOW](#retro-ledger-window) | `$defs.bundle.properties.ledger` | — | 🚧 WIP → #4815 — no evidence pipeline yet (world: none; comparison: `ledger_window` of `agents/retro_pipeline.py`) |
| [RETRO-PUBLISH-CHECKPOINT](#retro-publish-checkpoint) | `$defs.publication`, `$defs.checkpoint` | `1` hash / contiguity / backwards / no parseable report | 🚧 WIP → #4815 — no evidence pipeline yet (suite: `retro-activity-window`) |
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
window that would start at or after its end is already published and is refused (unverified — expected to end `prepare` with exit `1`; the `RETRO-BUNDLE-FROZEN` leg of #4815 proves it). State is per
series: one series' checkpoint never moves another's. The window reads the series' checkpoint through the store ([RETRO-STORE-READ](#retro-store-read)), under the key `<series>/checkpoint.json`, and reads nothing else; a series whose checkpoint the store does not hold is on its first run. What the window does with a held `until` that is not a Monday 00:00 UTC is unverified — no row runs one.

⚖ A held checkpoint that is not an object, or that holds no `until` in the form of `$defs.timestamp`, is an error the window raises, never a first run (the option not taken: a first run, which would skip every week since the last publication; a store checks no shape, so the window is the requirement that checks the checkpoint it reads, [RETRO-STORE-READ](#retro-store-read)).

⚖ **World:** none — every input is a cell of the row or a constant its legend names, and `—` in `world` = the row runs in no world (the option not taken: the world `local-store`).

⚖ The rows state whether the window is refused, not the exit code: the exit `prepare` gives on a refusal is [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen)'s, whose rows will prove it, since `prepare` also freezes the bundle (the option not taken: a `prepare` that stops after the window, which would be a command that freezes nothing).

| description | world | series | now | checkpoint_of | checkpoint_until | since? | until? | outcome? |
|---|---|---|---|---|---|---|---|---|
| first run covers the preceding week | — | platform | 2026-09-30T13:00:00Z | — | — | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | window |
| ⚖ a missed week extends the next window | — | platform | 2026-09-30T13:00:00Z | platform | 2026-09-14T00:00:00Z | 2026-09-14T00:00:00Z | 2026-09-28T00:00:00Z | window |
| a published week is refused | — | platform | 2026-09-30T13:00:00Z | platform | 2026-09-28T00:00:00Z | — | — | refused |
| a run at the cutoff itself ends there | — | platform | 2026-09-28T00:00:00Z | — | — | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | window |
| another series' checkpoint never moves this window | — | platform | 2026-09-30T13:00:00Z | feedback-triage | 2026-09-28T00:00:00Z | 2026-09-21T00:00:00Z | 2026-09-28T00:00:00Z | window |
| a series reads its own checkpoint | — | feedback-triage | 2026-09-30T13:00:00Z | feedback-triage | 2026-09-14T00:00:00Z | 2026-09-14T00:00:00Z | 2026-09-28T00:00:00Z | window |
| ⚖ a checkpoint without an `until` is never a first run | — | platform | 2026-09-30T13:00:00Z | platform | (none) | — | — | raises |

Legend: every row is the window of one run of the series `series`, computed over a store that holds nothing but the checkpoint `checkpoint_of` names; nothing but the window refuses the run. `series` = `--series`. `now` = `--now`. `checkpoint_of` = the series whose `<series>/checkpoint.json` the store holds; `—` = the store holds no checkpoint. `checkpoint_until`: the checkpoint holds `{"until": <the cell>}` and no other field; `(none)` = the checkpoint holds `{}`; `—` = the store holds no checkpoint. `since?` and `until?` are the two ends of the run's window; `—` = the run has no window. `outcome?`: `window` = the run has its window; `refused` = the window is refused as already published; `raises` = the window raises an error on the checkpoint it reads.

## RETRO-BUNDLE-FROZEN

`prepare` writes the run's [frozen bundle](glossary.md#frozen-bundle) once, at
`_retro/<series>/runs/<until, digits only>/bundle.json`, and every later `prepare` of the same window
returns that same bundle byte for byte, whatever the activity state has become. A ledger-guarded
bundle needs the activity state collected through the window's end (else exit 1) and carries the
activity sample (`retro_activity.py bundle --keep 40`), the windowed ledger slice
([RETRO-LEDGER-WINDOW](#retro-ledger-window)), the last 30 prior findings, `run_id` (one past the
highest of the series' committed reports `docs/agents/retros/*-<series>-rN-*` and the checkpoint's),
`source_revision` (`git rev-parse HEAD` of the clone), `prepared_at`, `series`, `storage_key` and
`bundle_id` = sha256 over the sorted-key JSON of everything else. It never exceeds 60 000 serialized
bytes: prior findings drop oldest-first, then the longer of the two worst-K samples is trimmed;
population counters are final before trimming. `--no-ledger` (a PromQL-guarded series) freezes the
same shape with empty populations and `guard: external`, reading neither activity nor ledger.

**World: [local-store](worlds/README.md)**.

| description | world | existing_bundle | activity_until | no_ledger | bundle? | rc? |
|---|---|---|---|---|---|---|
| a retry reuses the frozen bundle | local-store | yes | (state replaced) | no | the same bytes | 0 |
| coverage short of the cutoff refuses | local-store | no | 2026-09-27T23:30:00Z | no | none written | 1 |
| ⚖ a PromQL series freezes coordinates only | local-store | no | (invalid) | yes | `guard: external`, `task_count` 0 | 0 |

Legend: every row is one `prepare` with `--now` `2026-09-28T05:00:00Z` for a series that has no checkpoint, so its window ends at `2026-09-28T00:00:00Z`; no row's window is refused as quiet. `existing_bundle`: `yes` = an earlier `prepare` of the same window wrote the bundle; `no` = none did. `activity_until` = the `collected_until` of the activity state when the run starts; `(state replaced)` = since the earlier `prepare` the activity state was replaced by one that is no valid activity state; `(invalid)` = the activity state is no valid activity state. `no_ledger` says whether `--no-ledger` is given. `bundle?`: `the same bytes` = the run returns the bundle the earlier `prepare` wrote, byte for byte; `none written` = no bundle is written; otherwise the fields of the bundle the run writes that the cell names (`task_count` = its `ledger.population.task_count`). `rc?` = the exit code: `0` = the run returns a bundle.

## RETRO-LEDGER-WINDOW

The bundle's `ledger` section is the task ledger (`_ledger.jsonl`, emitted by `agents/ledger.py`)
**windowed, never ranked all-time**: only rows whose `ts` lies inside the [window](glossary.md#window) count — at or after its `since`, before its `until`, so a row stamped exactly at the cutoff belongs to the next window. A task is a row's `key`; one row per task, the emit with the latest `ts` superseding an earlier (mid-flight `snapshot`) one, whatever their order in the ledger. Two emits of one task with the same `ts` are unverified — expected to keep the one later in the ledger; no row runs one. A row with no `ts` counts in no window, and a row with no `key` is the task `<project>#<issue>` of its `project` and `issue` fields (unverified — expected to hold; no row runs either).

Population counters are computed over all of the window's tasks before the worst-25 sample: `rows_emitted` = the ledger rows inside the window; `task_count` = the tasks; `snapshot_tasks` = the tasks whose kept row is a `snapshot`; `by_terminal_label` = the tasks per `terminal_label`, `none` for a task whose label is missing or empty; `round_entries` = the rounds of every task; `by_exit_status` = those rounds per `exit_status`, `unknown` for a round whose status is missing or empty; `by_error_class` = those rounds per `error_class`, counting only a round whose class is not missing or empty; `first_touch_by_model` = for each model that ran a task's first round (`unknown` where that round names none), `tasks` (how many tasks it ran first) and `non_clean` (how many of those first rounds did not end `clean`). A task with no rounds counts in no round counter (unverified — expected to hold; no row runs one), and a first round that names no model counts under `unknown` (unverified — expected to hold; no row runs one).

⚖ Only a round recorded `clean` is clean: a first round whose `exit_status` is missing or empty counts in `non_clean`, and in `by_exit_status` under `unknown`; a task whose `terminal_label` is missing or empty counts under `none` (the option not taken: a round with no recorded status left out of `non_clean`, or counted apart from it — that reads an end nobody recorded as a clean one).

The sample (`rows`) is the first 25 tasks in pain order: blocked (`terminal_label` `agent/blocked`) first, then rounds, cost (`total_cost_usd`) and wall time (`wall_time_s`) descending, a missing cost or wall time counting as `0` (for a missing cost unverified — expected to hold; no row's order turns on one). No row holds more than 25 tasks or a tie on all four, so the cut at 25 and the order of a tie are unverified — expected to keep the first 25, and to put the earlier `ts` first in a tie. A sampled row carries those of the ledger row's `key`, `stack`, `ts`, `terminal_label`, `issue_state`, `snapshot`, `budget_tier`, `budget_cap_usd`, `total_cost_usd`, `wall_time_s` and `pr_url` that it holds and are not empty (unverified for every field but `key` — expected to hold; no column reads them), and its `rounds` compacted to `[model, exit_status, error_class, ci]` per round, `null` for a field the round lacks and for an empty `error_class`; an empty `exit_status` or `model` stays `""` (unverified — expected to hold; no row runs an empty field). The section is `{"population": …, "rows": …, "row_fields": "rounds = [model, exit_status, error_class, ci] per round"}` (unverified for `row_fields` — expected to hold; no column reads it). A ledger row whose `rounds` is missing or not a list (a number, in the ledger's oldest rows) counts in no round counter and is sampled with `rounds` `[]` (unverified — expected to hold; no row runs one). The section is computed from the rows and the window alone; reading `_ledger.jsonl` is [RETRO-BUNDLE-FROZEN](#retro-bundle-frozen)'s.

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

Legend: every row is the `ledger` section of one run whose window is the section's, over a ledger that holds the named ledger rows the `ledger` cell lists, one per line, in the cell's order; `—` in `ledger` = the ledger holds no row. Every expected cell but the last two is the population counter of the same name: a number, or a JSON object compared as JSON (the order of its keys does not count). `sample?` = the `key` of each row of the section's `rows`, in order; `—` = `rows` is empty. `first_rounds?` = the `rounds` of the first row of `rows`, as JSON; `—` = `rows` is empty.

## RETRO-PUBLISH-CHECKPOINT

`publish --bundle --report MODEL=PATH … --pr URL` refuses a bundle whose series differs, whose
`bundle_id` does not re-hash, or whose window is not contiguous with the published checkpoint (the
checkpoint's `until` must equal the bundle's `since`, or its `until` on a re-publish; a series that has no checkpoint has none to be contiguous with, so its bundle is never refused as non-contiguous). It parses every
report's findings block ([RETRO-FINDINGS-BLOCK](findings.md#retro-findings-block)) BEFORE coverage
moves: a report without a valid block is excluded and recorded in `findings.report_defects` while its
markdown still lands; only a run with no parseable report refuses (exit `1`). It then writes
`runs/<until>/publication.json` and moves `checkpoint.json` to the bundle's `until` — never backwards.
Publication is independent of whether the report PR has merged.

**World: [local-store](worlds/README.md)**.

| description | world | reports | checkpoint_after? | report_defects? | rc? |
|---|---|---|---|---|---|
| no parseable report keeps the checkpoint | local-store | `opus` (no block) | unchanged | — | 1 |
| a valid report publishes | local-store | `opus` (block) | 2026-09-28T00:00:00Z | [] | 0 |
| ⚖ one block-less cell is a recorded partial | local-store | `opus` (block), `goose` (no block) | 2026-09-28T00:00:00Z | [`goose`] | 0 |

Legend: every row is one `publish` for a series that has no checkpoint, of the bundle `prepare` froze for the window from `2026-09-21T00:00:00Z` to `2026-09-28T00:00:00Z`, its series and its `bundle_id` as frozen. `reports` lists the models `--report` names; `(block)` = that model's report holds one valid findings block, `(no block)` = it holds none. `checkpoint_after?` = the `until` of the series' checkpoint after the run; `unchanged` = the series still has no checkpoint. `report_defects?` = the models `findings.report_defects` of the publication names; `[]` = none; `—` = no publication is written. `rc?` = the exit code: `0` = the run publishes.

## RETRO-STORE-READ

A store holds the series' state: JSON values under the keys of [`$defs.store_keys`](pipeline.schema.json), read with `get(key, default)` and written with `put(key, value)`. ⚖ A store checks no shape: it holds whatever JSON value it is given under the key it is given (the option not taken: a store that refuses a value its key's schema does not admit; the requirement that reads a record checks it). There are two, with the same keys: the bucket (`s3://<bucket>/_retro/<key>`) and a local directory (`<directory>/<key>`, the `--store` of a rehearsal). ⚖ Both keep the keys and the JSON values of the old member's store, so state the old member wrote reads in either, and state either wrote reads in the old member (the option not taken: a layout of its own, which would make the switch-over a migration of the bucket; unverified — expected to hold).

A key that does not exist reads as the caller's default (a first run); any other read failure — auth, network, an unknown s5cmd error — raises and fails the action, so a transient fault never resets a checkpoint or the accumulated activity. ⚖ A value that is held and is not JSON raises as well (the option not taken: it reads as the default, which would reset the state the read could not parse). A write that fails raises.

The bucket is read and written with one `s5cmd` run per call: `cat <object>` for a read and `cp <file> <object>` for a write, `<object>` = `s3://<bucket>/_retro/<key>`. A read is a first run only when its run ends non-zero and the run's stderr holds one of s5cmd's spellings of a missing key (`given object … not found` on Garage, `NoSuchKey`, `specified key does not exist`). ⚖ A run that gives no answer — the command cannot be started, or does not end within 120 seconds — raises (the option not taken: it reads as the default; unverified for the bound, which no row runs — expected to hold). Reads go through the reader key, writes through the writer key. A write to the directory makes the directories its key names, and replaces the file in one step, so that a reader never sees half a value (unverified for the one step — expected to hold).

> **External:** s5cmd 2.3 against Garage reports an absent key as `given object <object> not found`, with exit code 1 and nothing on stdout (read off the wire 2026-10-02, `retro_pipeline.py` `missing()`, and 2026-12-22: `ERROR "cat s3://agent-transcripts/_retro/platform/no-such-key-intake-probe.json": given object s3://agent-transcripts/_retro/platform/no-such-key-intake-probe.json not found`); the other two spellings are the old member's for other backends and were not read on a wire; the rows state what the store does on them.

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
