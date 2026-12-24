---
id: EP-ACTIVITY
use-cases: [UC-1]
schema: activity.schema.json
---
# `retro_activity.py` — the GitHub activity evidence and its pain score

*What happened on the fleet's issues and PRs this week, and which items hurt most?*
[`agents/retro_activity.py`](../../../agents/retro_activity.py) keeps one shared activity state
(`_retro/activity.json`) for every series. `collect` runs every 30 minutes
(`retro-activity-collect`, [`retro-activity-argo.yaml`](../../../agents/coordinator/retro-activity-argo.yaml),
through `retro_pipeline.py collect`); `bundle` is called by `prepare`
([pipeline.md#retro-bundle-frozen](pipeline.md#retro-bundle-frozen)). It reads GitHub only, through
the read-only `retro-git` identity ([`retro-git.yaml`](../../../agents/coordinator/retro-git.yaml)); it does
not join session manifests, token cost or legacy commit statuses, and says so in every bundle's
`limitations`. [UC-1](use-cases/uc-1-weekly-series.md) step ⓪.

## Interface — the machine half

**[`activity.schema.json`](activity.schema.json)** — the event, the item, the state, the bundle task.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [RETRO-ACTIVITY-COLLECT](#retro-activity-collect) | `$defs.state`, `$defs.event`, `$defs.item` | 🚧 WIP → #5020 — no evidence pipeline yet (suite: `retro-activity-window`, world `fake-github`) |
| [RETRO-ACTIVITY-SCORE](#retro-activity-score) | `$defs.task`, `$defs.bundle_population` | 🚧 WIP → #5020 — no evidence pipeline yet (suite: `retro-activity-window`) |
| [RETRO-ACTIVITY-PRUNE](#retro-activity-prune) | `$defs.state.properties.events` | 🚧 WIP → #5020 — no evidence pipeline yet (suite: `retro-activity-window`) |
| [RETRO-RANK-LEGACY](#retro-rank-legacy) | `$defs.legacy_rank_row` | `⚑ gap (2026-12-24, PR #5218 → work #5020)`: no live caller — `retro-argo.yaml` stopped calling `agents/retro-rank.py` when the activity selector replaced it; its fixture `retro-rank-snapshot-exclusion` still says the workflow calls it |

## Flow overview

```mermaid
flowchart LR
  GH["GitHub: issues, timelines, PRs,\nreviews, check runs"] --> C["collect: transactional pass"]
  C --> S["_retro/activity.json\n(events + items)"]
  S --> PR["prune below the oldest\npublished floor"]
  S --> B["bundle: window slice,\nscore, worst-K"]
  B --> P["prepare (pipeline.md)"]
  click C href "#retro-activity-collect" "RETRO-ACTIVITY-COLLECT" _self
  click PR href "#retro-activity-prune" "RETRO-ACTIVITY-PRUNE" _self
  click B href "#retro-activity-score" "RETRO-ACTIVITY-SCORE" _self
```

## RETRO-ACTIVITY-COLLECT

A collection pass reads, per repo in scope (the live AgentStack claims' repos over the committed
`agents/stacks.json` mirror, `scope_source` saying which), every issue/PR updated since the previous
`collected_until` plus every open item, their timelines, PR reviews and the check runs of every PR
commit. It is transactional: any unreadable endpoint fails the pass and the state is not replaced. A
transient error (HTTP 5xx, a timeout, a reset) is retried in place up to 3 attempts; anything else
fails at once. An event's identity is `<repo>:<item>:<kind>:<source id>`; a re-read whose payload
changed **replaces** that event with a new `observed_at` (a correction, never a second round). A
check run's identity is the run alone, so pending → completed corrects. An agent-summary comment's
dated `<!-- agent-event kind=… ts=… -->` lines each become an `agent-<kind>` event at their own time.
Collection never moves backwards and never claims an `until` it did not read.

**World: [fake-github](worlds/README.md)**.

| description | world | api_answers | result? |
|---|---|---|---|
| ⚖ a transient 5xx is retried | fake-github | 504, then 200 | collected |
| a permanent error fails the pass | fake-github | 403 | raises; state unchanged |
| a check completing corrects its event | fake-github | check pending → completed | one event, conclusion updated |
| a closed PR's pending checks are revisited | fake-github | PR closed, its SHA pending | re-read until complete |
| a stats correction is not a new round | fake-github | the same marker re-read with a new cost | one event, new `observed_at` |

## RETRO-ACTIVITY-SCORE

`bundle --since --until --keep 40` slices the events inside the window, groups them per item and
scores each item; the worst 40 by score (ties by key) go into the prompt, compacted to their last 8
events, with all population counters computed before sampling and before PR→issue crediting.

| term | weight | counted when |
|---|---|---|
| failure event | 1000 | a check `failure` / `timed_out`; a `CHANGES_REQUESTED` review; a cancelled check classified `other` |
| infra failure | 500 | a cancelled check whose output says `shutdown signal` / `lost communication` |
| agent pain | 1000 | an `agent-block` / `-strike` / `-arbitrate` / `-park` event; an `agent/error` or `agent/blocked` label added or removed |
| extra round | 500 per round after the first | rounds = max(dispatch markers, stats markers) |
| direct event | 10 | any non-reference event |
| standing stall | 0.005 per second | open idle time after the last substantive event, only on `agent/*` / `task/goal` items and PRs |

A cancellation superseded by a newer SHA (the item's `head_sha`, else its newest check SHA) or by a
"higher priority" request is not pain; it is counted as `superseded_cancellations`. A PR's failure
events and direct events are credited to the issues it cross-references (PR → issue only; PR → PR
never). ⚖ The weights are a ranking device, not a measurement: a week-blocked issue outranks a PR
with a handful of real cancellations.

**World: [fake-github](worlds/README.md)**.

| description | world | events | score_order? |
|---|---|---|---|
| ⚖ a blocked issue outranks a cancellation-only PR | fake-github | issue: `agent/blocked` + a week idle; PR: 3 `other` cancellations | issue first |
| a superseded cancellation is not a failure | fake-github | cancelled check on an old SHA | `failure_events` 0, `superseded_cancellations` 1 |
| ⚖ PR failures roll up to the linked issue | fake-github | PR with 2 failed checks cross-referencing the issue | issue `failure_events` 2 |
| a PR → PR reference credits nothing | fake-github | PR referencing a sibling PR | sibling unchanged |

## RETRO-ACTIVITY-PRUNE

A prune lets the shared activity state forget the events that every series has published, and nothing a series is still owed.

**The floor.** A series that has published holds a checkpoint, `<series>/checkpoint.json` (`$defs.checkpoint` of [`pipeline.schema.json`](pipeline.schema.json), written by [RETRO-PUBLISH-CHECKPOINT](pipeline.md#retro-publish-checkpoint)): its `until` is the end of the series' last published window, its `covered_at` the time that window's bundle was prepared. The floor of a prune is two times taken from the checkpoints of all series: the earliest `until` and the earliest `covered_at`. With no checkpoint there is no floor, and a prune without a floor answers the state as it is.

⚖ The earliest checkpoint decides, never the latest (the option not taken: the latest, which forgets events a series with an older checkpoint has not published yet).

⚖ Each of the two times is the earliest on its own, so they can come from two series (the option not taken: both from the checkpoint with the earliest `until`, which forgets an event that a series with an earlier `covered_at` has not seen).

**Accounted.** An event is accounted when its `occurred_at` is before the floor's `until` and its `observed_at` is at or before the floor's `covered_at`: the published window of every series had it. An event that is not accounted is always kept — a late arrival (it occurred before `until` and was observed after `covered_at`), and an event at or after `until`.

**Retired.** An event stands on the item `<its repo>#<its item>`, which is the item's key in the state's `items`. An item is retired when `items` holds it with `state` `closed`, a `closed_at` before the floor's `until` and no `pending_check_shas` (no such field, or an empty list), or when `items` does not hold it.

⚖ An item the state does not hold is retired (the option not taken: it counts as live, which keeps every reference to an item outside the collected repos for good).

**What is kept.** Of the accounted events:

- a reference (`cross-referenced`, `referenced`) is kept while one of its two ends is not retired. Its ends are the item it stands on and the item its `payload.source.issue` names: `<repository.full_name>#<number>`, with the event's own repo where the source names none. A reference whose payload names no source item has one end, its own item (unverified — expected to hold; no row);
- a lifecycle event (`opened`, `closed`, `reopened`, `merged`) is kept while its item is not retired, and while its item is held. An item is held when an event that is not accounted stands on it — a lifecycle event included — or a kept reference stands on it;
- every other accounted event is dropped.

An item is removed from `items` when it is retired and no kept event stands on it. Every other item, every kept event and every other field of the state stay as they are.

⚖ A reference is kept for its source as well as for the item it stands on (the option not taken: only the item it stands on counts, which drops the link from a pull request that is still open to its issue as soon as the issue is closed and published — the link [RETRO-ACTIVITY-SCORE](#retro-activity-score) credits the pull request's failures over).

⚖ A held item keeps its record and all its lifecycle events: while an event that is not accounted, or a kept reference, stands on a retired item, the item stays in `items` and every lifecycle event of it is kept (the option not taken: a retired item and its lifecycle go whatever else is kept, which leaves an event on an item whose record, opening and closing the state has forgotten).

⚖ A lifecycle event that is not accounted holds its item as any other such event does (the option not taken: only an event that is not a lifecycle event holds, which keeps a late `closed` and forgets the `opened` before it).

⚖ A prune changes no event it keeps: a kept reference's `payload.source` stays as the state held it, with every field (the option not taken: a prune also cuts a `source` down to what the bundle reads, which makes two parts write one field). What a stored `source` holds is the collection pass's to decide ([RETRO-ACTIVITY-COLLECT](#retro-activity-collect)): it stores only what the bundle reads (`type`, `issue.number`, `issue.repository.full_name`, `issue.html_url`), and a state written before it did so can hold more.

⚖ The pruned state holds the kept events in the order of `occurred_at`, then `id`, whatever order the state gave them in (the option not taken: the order given, which leaves the order of the stored events to the pass that wrote last) (unverified — expected to hold; no row reads the order).

⚖ **World:** none — every input is a cell of the row or a constant its legend names; a row's checkpoints and its state are built from its cells (the options not taken: a state collected from recorded GitHub answers, which needs the collection pass, and that is not built; the live state, 19.9 MB on 2026-12-23, which cannot be committed whole).

#### Which floor does a prune take?

| description | world | checkpoints | until? | covered_at? |
|---|---|---|---|---|
| no publication gives no floor | — | — | — | — |
| one checkpoint is the floor | — | `platform`: `2026-09-28T00:00:00Z` / `2026-09-28T05:00:00Z` | `2026-09-28T00:00:00Z` | `2026-09-28T05:00:00Z` |
| ⚖ the oldest floor wins | — | `platform`: `2026-09-28T00:00:00Z` / `2026-09-28T05:00:00Z`; `feedback-triage`: `2026-09-21T00:00:00Z` / `2026-09-23T05:00:00Z` | `2026-09-21T00:00:00Z` | `2026-09-23T05:00:00Z` |
| ⚖ each time is the earliest on its own | — | `platform`: `2026-09-28T00:00:00Z` / `2026-09-28T05:00:00Z`; `feedback-triage`: `2026-09-21T00:00:00Z` / `2026-09-30T05:00:00Z` | `2026-09-21T00:00:00Z` | `2026-09-28T05:00:00Z` |

Legend: `checkpoints` = the checkpoints of all series, each `<series>`: `<until>` / `<covered_at>`, which is the checkpoint `{"until": <until>, "covered_at": <covered_at>, "bundle_id": "1111111111111111111111111111111111111111111111111111111111111111", "run_id": "r1", "report_pr": "https://github.com/teststuffstash/homelab/pull/0"}`; `—` = no series holds a checkpoint. `until?` and `covered_at?` = the two times of the floor; `—` = there is no floor.

#### What does a prune forget?

| description | world | floor | items | events | events_kept? | items_kept? |
|---|---|---|---|---|---|---|
| without a floor nothing is forgotten | — | no | `A` closed | `commented@A` T1/T2 | `commented@A` | `A` |
| an accounted event goes, and its retired item with it | — | yes | `A` closed | `opened@A` T1/T2, `commented@A` T1/T2 | — | — |
| an event at or after the floor's `until` is kept | — | yes | `A` open | `commented@A` T1/T2, `check@A` T3/T4 | `check@A` | `A` |
| ⚖ a late arrival is kept, and holds its item and the item's lifecycle | — | yes | `A` closed | `opened@A` T1/T2, `commented@A` T1/T5 | `opened@A`, `commented@A` | `A` |
| the lifecycle of an open item is kept | — | yes | `A` open | `opened@A` T1/T2, `commented@A` T1/T2 | `opened@A` | `A` |
| a closed item with pending checks is not retired | — | yes | `A` closed, pending | `opened@A` T1/T2, `closed@A` T1/T2, `check@A` T1/T2 | `opened@A`, `closed@A` | `A` |
| ⚖ a reference is kept while its source is live | — | yes | `A` closed; `B` open | `cross-referenced@A←B` T1/T2 | `cross-referenced@A←B` | `A`, `B` |
| a reference between two retired items goes | — | yes | `A` closed; `B` closed | `cross-referenced@A←B` T1/T2 | — | — |
| ⚖ an item the state does not hold is retired | — | yes | `A` closed | `cross-referenced@A←B` T1/T2 | — | — |
| ⚖ a late lifecycle event holds its item's other lifecycle events | — | yes | `A` closed | `opened@A` T1/T2, `closed@A` T1/T5 | `opened@A`, `closed@A` | `A` |
| ⚖ a kept reference keeps its `source` whole | — | yes | `A` closed; `B` open | `cross-referenced@A←B+title` T1/T2 | `cross-referenced@A←B+title` | `A`, `B` |

Legend: every row is one prune of the state its cells build, `{"version": 1, "events": <events>, "items": <items>, "collected_until": "2026-09-28T06:00:00Z", "observed_at": "2026-09-28T06:00:00Z"}`. `floor`: `yes` = the floor `until` `2026-09-28T00:00:00Z`, `covered_at` `2026-09-28T05:00:00Z`; `no` = there is no floor. `items` = what the state's `items` holds, by key: `A` is `o/r#1` and `B` is `o/r#2`, each `{"repo": "o/r", "item": <1 for A, 2 for B>, "title": "t", "url": "https://github.com/o/r/issues/<1 or 2>", "state": "open", "created_at": "2026-09-20T12:00:00Z", "labels": [], "is_pr": false}`; `closed` = the same with `"state": "closed"` and `"closed_at": "2026-09-20T12:00:00Z"`; `closed, pending` = the closed item with `"is_pr": true` and `"pending_check_shas": ["0123456789abcdef0123456789abcdef01234567"]`; an item the cell does not name is not in `items`. `events` = the state's `events`: `<kind>@<item> <occurred>/<observed>` is `{"id": "o/r:<the item's number>:<kind>:1", "occurred_at": <occurred>, "observed_at": <observed>, "repo": "o/r", "item": <the item's number>, "kind": <kind>, "url": "https://github.com/o/r/issues/<the item's number>", "payload": {}}`, and `cross-referenced@A←B` is that event on `A` with the `payload` `{"source": {"type": "issue", "issue": {"number": 2, "repository": {"full_name": "o/r"}}}}`; `cross-referenced@A←B+title` is the same event with one more field in `payload.source.issue`, `"title": "t"`. The `events` cell gives the events in the order the state holds them. The times: `T1` = `2026-09-20T12:00:00Z`, `T2` = `2026-09-20T12:30:00Z`, `T3` = `2026-09-28T01:00:00Z`, `T4` = `2026-09-28T01:30:00Z`, `T5` = `2026-09-28T06:00:00Z`. `events_kept?` = the events the pruned state holds, in any order, each equal in every field to the event the `events` cell gives; `items_kept?` = the keys its `items` holds; `—` = none.

## RETRO-RANK-LEGACY

[`agents/retro-rank.py`](../../../agents/retro-rank.py) pain-ranks the whole ledger (snapshot rows excluded,
the top-KEEP re-read live and closed-with-a-strong-link-merged-PR rows dropped). Its replacement is
the windowed ledger slice ([RETRO-LEDGER-WINDOW](pipeline.md#retro-ledger-window)) plus the activity
score above; nothing on master invokes it. ⚖ Deleting it (with its suite and fixture) or naming a
caller is the open choice — the index row carries the gap.

**World: [rank-ledger](worlds/README.md)**.

| description | world | ledger_rows | top_k? |
|---|---|---|---|
| a snapshot row never ranks | rank-ledger | a `snapshot: true` row that would sort first | absent; exclusion counted |
| ⚖ a closed issue with a merged strong-link PR leaves the rank | rank-ledger | blocked row, issue CLOSED, `fixes #N` merged | absent; counted |
| an unreadable probe keeps the row | rank-ledger | `gh` fails | kept; counted unverified |
