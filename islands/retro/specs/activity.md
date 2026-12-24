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

A collection pass brings the shared activity state (`_retro/activity.json`) up to a time `until`: for every repo in scope it reads from GitHub what changed and what is open, and answers the state with the item records and the events those answers give. A pass is given the state held (or none), the repos in scope and their `scope_source`, the times `since` and `until`, its own time `now`, one way to ask GitHub — a request, a path and a query, gets a status and a body, or no answer — and one way to wait a number of seconds. It reads and writes no store. Which repos are in scope (the live AgentStack claims' repos over the committed `agents/stacks.json` mirror, `scope_source` saying which) is decided by the run that starts the pass (unverified — expected to hold; no row: that run is not built).

**The reads.** Every read is a `GET`. `<repo>` is `<owner>/<name>`.

| read | path | query |
|---|---|---|
| the items changed since a time | `/repos/<repo>/issues` | `state=all`, `since=<since>`, `sort=updated`, `direction=asc`, `per_page=100`, `page=<N>` |
| the open items | `/repos/<repo>/issues` | `state=open`, `per_page=100`, `page=<N>` |
| an item's timeline | `/repos/<repo>/issues/<n>/timeline` | `per_page=100`, `page=<N>` |
| a pull request | `/repos/<repo>/pulls/<n>` | none |
| a pull request's reviews | `/repos/<repo>/pulls/<n>/reviews` | `per_page=100`, `page=<N>` |
| a pull request's commits | `/repos/<repo>/pulls/<n>/commits` | `per_page=100`, `page=<N>` |
| a commit's check runs | `/repos/<repo>/commits/<sha>/check-runs` | `filter=all`, `per_page=100`, `page=<N>` |

A read with `page` is asked from `page=1`, and the next page is asked only when the page before holds 100 rows (for check runs: 100 entries in `check_runs`) (unverified — expected to hold; no row: no recorded page holds 100 rows).

**The items of a pass.** Per repo the pass reads the items changed since `since` and the open items. Every item either list holds is an item of the pass; its row in the list is the item's row. An item is a pull request when its row holds `pull_request`, or when its row is its pull request answer (a pull request no list holds, below). An open item is in the pass whether or not it changed: silence on an open item is what a stall looks like.

**The read of one item.** A pass makes one read per item of it. The read of one item is given the item's repo and number, its row, the held state (or none), `until`, `now`, the way to ask GitHub and the way to wait. It makes the item's reads (Read whole, or not) and answers the item's record (The record of an item) and the item's events (The events), each event as the state will hold it: stored, as held, or replaced (Stored, or replaced). It fails as a pass fails. The state a pass answers holds what the read of each of its items answered, beside what the held state holds and no read answered.

**Read whole, or not.** An item of the pass is read whole when the held state does not hold it, when its row's `updated_at` differs from the `updated_at` of its held record (unverified — expected to hold; no row: every held record of the rows holds its row's `updated_at`), or when its row's `updated_at` is at or after the held state's `collected_until`.

- Read whole: its timeline; and for a pull request the pull request, its reviews, its commits and the check runs of every commit of it — the `sha` at the top level of each row of the commits answer.
- Not read whole: nothing more for an issue; for a pull request the pull request and the check runs of its head commit (`head.sha` of the pull request answer).
- Either way, for a pull request: the check runs of every commit its held record names in `pending_check_shas`. No commit's check runs are read twice in one pass.

⚖ An item that did not change is not read whole again (the option not taken: every item whole on every pass, which asks GitHub for the whole history of every open item every 30 minutes).

⚖ An item whose row was updated at or after the held `collected_until` is read whole even when its `updated_at` did not move (the option not taken: only a moved `updated_at` counts, which loses the events of that update that fell at or after the last pass's `until` and were left out of it).

⚖ A pull request the held state holds with a commit in `pending_check_shas`, and that neither list of its repo holds, is an item of the pass too: its row is its pull request answer, which the pass asks for once and which has every field of a list row that a record reads; it is a pull request by that answer, which holds no `pull_request` field; and whether it is read whole is decided as for any other item (the option not taken: one more read, `GET /repos/<repo>/issues/<n>`, for a row whose fields the pull request answer already has) (unverified — expected to hold; no row runs a whole pass on such an item: the world holds no list of `teststuffstash/homelab`).

**A pass is whole or it is nothing.** A read that fails fails the pass: the pass answers no state, and the held state is as it was given (unverified — expected to hold for a read that fails; the one failing row that holds a state fails before any read). A read that gets a status from 500 to 599, or no answer, is asked again, up to three times in all; when the third gets one of those too, the read fails. The pass waits 5 seconds before the second time and 10 before the third, by the way to wait it is given and by no other (unverified — expected to hold; no row reads the waits). Any other status but 200, and a 200 whose body is not the JSON list or object the read gives, fails the read at once (unverified for the body — expected to hold; no row: the world holds no such answer).

**Never backwards.** A pass whose `since` is not before its `until`, or whose `until` is before the held state's `collected_until`, fails before any read.

**The record of an item.** The state's `items` holds one record per item under the key `<repo>#<number>`, written anew by every pass the item is in: `repo`, `item` (the number), `title`, `url` (the row's `html_url`), `state`, `created_at`, `updated_at`, `closed_at`, `labels` (the names of the row's labels) and `is_pr`; for a pull request also `merged_at` and `head_sha` (`head.sha`) from the pull request answer, and `pending_check_shas`: the commits, of those whose check runs this pass read, that have a check run with no `completed_at` or with a `completed_at` at or after `until`, in ascending order. A record holds no other field (unverified — expected to hold; the rows read of a record its key, `is_pr` and `pending_check_shas`). A record of an item that is not in the pass stays as it is (unverified — expected to hold; no row).

**The events.** Each answer gives events. An event is `{"id", "occurred_at", "observed_at", "repo", "item", "kind", "url", "payload"}`, and its `id` is `<repo>:<item>:<kind>:<source id>`.

| from | kind | source id | `occurred_at` | `payload` | `url` |
|---|---|---|---|---|---|
| the item's row | `opened` | the item's number | the row's `created_at` | `{"title": <the row's title>}` | the item's `url` |
| a timeline entry whose `event` is `closed`, `reopened`, `labeled`, `unlabeled` or `referenced` | the entry's `event` | the entry's `id` | the entry's `created_at` | the fields `state`, `commit_id` and `label` the entry has, each as the entry gives it, a `null` too | the entry's `html_url`, else the item's `url` |
| a timeline entry whose `event` is `cross-referenced` | `cross-referenced` | `<source repo>#<source number>@<the entry's created_at>`, the source being the entry's `source.issue` (`repository.full_name`, `number`) | the entry's `created_at` | `{"source": …}`: of the entry's `source` its `type` and, of its `issue`, `number`, `repository.full_name` and `html_url` — nothing else | as above |
| a timeline entry whose `event` is `committed` | `committed` | the entry's `sha` | the entry's `committer.date` | `{}` | as above |
| a timeline entry whose `event` is `commented` and whose `body` does not hold `<!-- agent-summary -->` | `commented` | `<the entry's id>:<the first 16 hex digits of the SHA-256 of the body>` | the entry's `updated_at`, else its `created_at` | `{"body": <the first 8000 characters>, "author": <user.login>, "created_at", "updated_at"}` | as above |
| each line of a `commented` entry whose `body` holds `<!-- agent-summary -->` that holds a marker `<!-- agent-event kind=<kind> ts=<time> -->` | `agent-<kind>` | `<the entry's id>:<kind>:<time>` | `<time>` | `{"body": <the first 2000 characters of the line>, "comment_id": <the entry's id>}`; a `stats` marker adds `cost_usd`, the number after the first `$` of the line, and `duration_s`, the number of the first `· <number>s` of the line, each a float (`734.0`) and each only when the line has it | as above |
| the pull request answer, when its `merged_at` is set | `merged` | the item's number | `merged_at` | `{}` | the item's `url` |
| a row of the reviews answer | `review` | the review's `id` | its `submitted_at` | `{"state": <state>, "body": <the first 8000 characters, "" for none>}` | the review's `html_url` |
| a check run of a commit | `check` | the run's `id` | its `completed_at`, else its `started_at` | `{"name", "conclusion", "sha": <the commit>}`; a run whose `conclusion` is `cancelled` and whose `output` has a `summary` or a `text` that is neither `null` nor empty adds `output_summary` and `output_text`, the first 500 characters of each | the run's `html_url`, else the item's `url` |

A timeline entry of any other `event` (`reviewed`, `merged`, `auto_squash_enabled`, `head_ref_deleted`, …) gives no event, and an agent-summary comment gives no `commented` event: its markers are its events, each at its own time. An event with no time, and an event whose time is at or after `until`, is not stored by this pass. The rows of a `commented` entry of another kind, a `reopened` and a `referenced` entry, and the `output_summary` of a cancelled run have no row (unverified — expected to hold: the world holds no such answer).

**Stored, or replaced.** An event the held state does not hold under its `id` is stored with `observed_at` = `now`. An event it holds under that `id` with an equal `payload` stays as held, its `observed_at` too. One it holds with another `payload` is replaced by the event as read, with `observed_at` = `now`: a correction of the same event, never a second one. A check run's identity is the run alone, so a run that was pending and has completed corrects its event; a marker's identity is its comment, kind and time, so a marker read again with another text corrects its event and is not another round. An event the pass does not read stays as held, with every field (unverified — expected to hold; no row).

**The state answered.** `{"version": 1, "events", "items", "collected_until": <until>, "observed_at": <now>, "repos": <the repos in scope, sorted>, "scope_source": <as given>}`, the events in the order of `occurred_at`, then `id` (unverified — expected to hold; no row reads the order).

⚖ What a pass stores for an answer is what the state the old collector wrote holds for it — the same `id` and the same `payload`, a `null` field included — so the first pass after a switch reads the held events as the same events, and not as a flood of corrections (the option not taken: a payload without its `null` fields, which makes every `closed` and `labeled` event of a re-read item a correction with a new `observed_at`, and so a late arrival of the next bundle) (unverified — expected to hold for the `payload` of a `labeled`, `closed`, `merged` and `review` event and for every `url`; no row reads them). The two exceptions are the next two paragraphs.

⚖ A `cross-referenced` entry is named by its source and its time (the option not taken: a hash of the whole entry, which is what the held state has; the entry embeds the whole source issue, so every edit of that issue's body gives the reference a new identity and the state a second event for one reference). A reference the held state holds under a hash is not matched by the pass and stays beside the new one until a prune drops it (unverified — expected to hold; no row: no held state of the rows holds such a reference).

⚖ A `committed` entry is an event, at its `committer.date` and named by its `sha` (the option not taken: no event, which is what the old collector does in effect: it reads a `created_at`, which a `committed` entry does not have, and drops the entry for having no time; [`activity.schema.json`](activity.schema.json) names `committed` as a kind).

⚖ An item's record holds the fields named above and no `observed_at` (the option not taken: the pass's time on every record, which the old collector writes and nothing reads) (unverified — expected to hold; no row reads a whole record).

⚖ A pass leaves a held event it does not read as it is (the option not taken: cutting the `source` of every held reference down to its four fields on every pass; the old collector does that on every pass, so the state it leaves holds no larger `source`) (unverified — expected to hold; no row).

**World: [github-activity](worlds/README.md)**. The answers the rows read, by entry (an entry's name is its file name without `.json`):

| entry | what the rows read of it |
|---|---|
| `sleep-iac.changed.20261222T000000Z.p1` | one row: #186, a pull request, `updated_at` `2026-12-23T13:09:43Z` |
| `sleep-iac.open.p1` | two rows: #119, an issue, `created_at` and `updated_at` `2026-10-12T18:29:56Z`, title `snore-recorder: container can't start while the Jabra is unplugged (backstop lost)`; #80, a pull request, `updated_at` `2026-12-18T04:00:27Z` |
| `sleep-iac.changed.20261223T000000Z.p1` | declared: no answer |
| `sleep-iac.0.timeline.p1` | status 404 |
| `sleep-iac.80.commits.p1`, `sleep-iac.80.pull` | three commits, `495b80a21540ec3d498be8b95f8267c875f2bfab`, `7e16f2847a87f9c8e823bc441afe991bbe8ccf94`, `ee1ee488d690f24eaab58fae36c3f29a42b695e3`; the last is `head.sha` |
| `sleep-iac.495b80a21540ec3d498be8b95f8267c875f2bfab.check-runs.p1` | one run: `id` 99312115003, `name` `ci`, `conclusion` `success`, `started_at` `2026-08-30T19:51:40Z`, `completed_at` `2026-08-30T19:51:53Z` |
| `sleep-iac.186.commits.p1`, `sleep-iac.186.pull` | one commit, `7a5d2103fbd5f67daee135dcab39ee7c227b6f88`, which is `head.sha`; `merged_at` `2026-12-23T13:09:41Z` |
| `sleep-iac.186.timeline.p1` | eight entries: one `committed`, two `labeled`, one `auto_squash_enabled`, one `reviewed`, one `merged`, one `closed`, one `head_ref_deleted` |
| `sleep-iac.186.reviews.p1`, `sleep-iac.7a5d2103fbd5f67daee135dcab39ee7c227b6f88.check-runs.p1` | one review; one check run, completed `2026-12-23T13:08:01Z` |
| `homelab.5076.pull` | no `pull_request` field; `title` `retro island: RETRO-SWITCH-SELECT, RETRO-SWITCH-REPORT — entry point, fallback flag, run report, two alerts`, `created_at` `2026-12-23T15:52:58Z`, `merged_at` `2026-12-23T16:09:44Z`, `head.sha` `bffe7b66530e03119478b1f07284e0cd9f5525a8` |
| `homelab.5076.timeline.p1` | eleven entries. Two `committed`: `bb80e9594f5d1f5c9729b78b94e36c79d6fa67a1` (`committer.date` `2026-12-23T15:49:00Z`) and `bffe7b66530e03119478b1f07284e0cd9f5525a8` (`2026-12-23T16:06:06Z`). One `commented`, `id` 7999108612, whose body holds `<!-- agent-summary -->` and one marker line, which ends `tok · 734s <!-- agent-event kind=stats ts=2026-12-23T15:53:29Z -->` and holds no `$`. One `closed`, `id` 40452243322, `created_at` `2026-12-23T16:09:45Z`. Two `cross-referenced`, from issue #5020 of `teststuffstash/homelab` (`created_at` `2026-12-23T16:18:47Z`, `html_url` `https://github.com/teststuffstash/homelab/issues/5020`) and from issue #5177 of it (`2026-12-23T23:34:58Z`), each `source.type` `issue`. And two `reviewed`, one `auto_squash_enabled`, one `merged`, one `head_ref_deleted` |
| `homelab.5076.commits.p1` | two commits, the two `committed` above |
| `homelab.bb80e9594f5d1f5c9729b78b94e36c79d6fa67a1.check-runs.p1` | one run: `id` 158727086643, completed `2026-12-23T15:58:22Z` |
| `homelab.bffe7b66530e03119478b1f07284e0cd9f5525a8.check-runs.p1` | four runs, by `id`: 158736896564 (`name` `ci`, `conclusion` `cancelled`, completed `2026-12-23T16:06:15Z`, its `output` holding `summary` `null` and `text` `null`), 158736914320 (completed `2026-12-23T16:09:38Z`), 158739583178 (completed `2026-12-23T16:09:58Z`), 158739583557 (completed `2026-12-23T16:10:39Z`) |

#### Which reads does a pass make?

| description | world | held | until | reads? | items? |
|---|---|---|---|---|---|
| a first pass reads every item of both lists whole | github-activity | — | `2026-12-24T00:00:00Z` | `lists`, `whole(80)`, `whole(119)`, `whole(186)` | #80, #119, #186 |
| ⚖ an item that did not change is not read whole again | github-activity | `K` | `2026-12-24T00:30:00Z` | `lists`, `head(80)`, `head(186)` | #80, #119, #186 |
| ⚖ an item updated at or after the last pass's `until` is read whole again | github-activity | `K`, collected until `2026-12-23T12:00:00Z` | `2026-12-24T00:00:00Z` | `lists`, `head(80)`, `whole(186)` | #80, #119, #186 |
| the pending checks of a pull request are read again | github-activity | `K`, #80 pending `495b80a21540ec3d498be8b95f8267c875f2bfab` | `2026-12-24T00:30:00Z` | `lists`, `head(80)`, `sleep-iac.495b80a21540ec3d498be8b95f8267c875f2bfab.check-runs.p1`, `head(186)` | #80, #119, #186 |

Legend: every row is one pass over the repo `teststuffstash/sleep-iac` with `since` `2026-12-22T00:00:00Z` and the row's `until`, every answer as the world recorded it. `held` = the state the pass is given; `—` = none. `K` = `{"version": 1, "events": [], "items": <the three records>, "collected_until": "2026-12-24T00:00:00Z", "observed_at": "2026-12-24T00:00:00Z", "repos": ["teststuffstash/sleep-iac"], "scope_source": "explicit repo scope"}`, its records under the keys `teststuffstash/sleep-iac#80`, `#119` and `#186`, each `{"repo": "teststuffstash/sleep-iac", "item": <n>, "title": "t", "url": "https://github.com/teststuffstash/sleep-iac/issues/<n>", "state": "open", "created_at": "2026-08-30T19:51:34Z", "labels": [], "is_pr": <true for 80 and 186, false for 119>, "updated_at": <the `updated_at` of the item's row in the world>}`; `collected until <time>` = `K` with that time as `collected_until` and `observed_at`; `#80 pending <sha>` = `K` with `"pending_check_shas": [<sha>]` in the record of #80. `reads?` = the requests the pass makes, each once and in any order, by the entry that holds the request: `lists` = `sleep-iac.changed.20261222T000000Z.p1` and `sleep-iac.open.p1`; `whole(119)` = `sleep-iac.119.timeline.p1`; `whole(<n>)` of a pull request = `sleep-iac.<n>.timeline.p1`, `sleep-iac.<n>.pull`, `sleep-iac.<n>.reviews.p1`, `sleep-iac.<n>.commits.p1` and `sleep-iac.<sha>.check-runs.p1` of each of its commits; `head(<n>)` = `sleep-iac.<n>.pull` and `sleep-iac.<sha>.check-runs.p1` of its `head.sha`. `items?` = the items the answered state's `items` holds, each under `teststuffstash/sleep-iac#<n>`.

#### When does a pass fail?

| description | world | held | since | until | answers | result? | tries? |
|---|---|---|---|---|---|---|---|
| no answer is asked three times, then fails the pass | github-activity | — | `2026-12-23T00:00:00Z` | `2026-12-24T00:00:00Z` | `sleep-iac.changed.20261223T000000Z.p1` as recorded: no answer | fails | 3 |
| ⚖ a transient 5xx is retried | github-activity | — | `2026-12-22T00:00:00Z` | `2026-12-24T00:00:00Z` | `sleep-iac.186.timeline.p1` answers status 504 with the body `""` once, then as recorded | collected | 2 |
| a 5xx three times fails the pass | github-activity | — | `2026-12-22T00:00:00Z` | `2026-12-24T00:00:00Z` | `sleep-iac.186.timeline.p1` answers status 504 with the body `""` every time | fails | 3 |
| a permanent error fails the pass | github-activity | — | `2026-12-22T00:00:00Z` | `2026-12-24T00:00:00Z` | `sleep-iac.186.timeline.p1` answers as `sleep-iac.0.timeline.p1` does | fails | 1 |
| a pass that does not advance fails before any read | github-activity | — | `2026-12-24T00:00:00Z` | `2026-12-24T00:00:00Z` | as recorded | fails | no read at all |
| a pass never moves backwards | github-activity | `K` | `2026-12-22T00:00:00Z` | `2026-12-23T12:00:00Z` | as recorded | fails | no read at all |

Legend: every row is one pass over the repo `teststuffstash/sleep-iac`. `held` as in the legend above. `answers` = the ONE change to the world's answers: the request of the named entry is answered as the cell says; every other request, and every request where the cell says `as recorded`, as the world recorded it. `result?`: `collected` = the pass answers a state whose `collected_until` is the row's `until`; `fails` = the pass answers no state, and the held state is as it was given. `tries?` = how many times the pass asked the request of the entry the `answers` cell names; `no read at all` = the pass asked GitHub nothing.

#### Which events does an answer give?

| description | world | item | until | kind | events? | payload? | pending? | is_pr? |
|---|---|---|---|---|---|---|---|---|
| a list row gives the item's `opened` | github-activity | `teststuffstash/sleep-iac#119` | `2026-12-24T00:00:00Z` | `opened` | `119` at `2026-10-12T18:29:56Z` | `{"title": "snore-recorder: container can't start while the Jabra is unplugged (backstop lost)"}` | — | `false` |
| a timeline entry of another kind is no event | github-activity | `teststuffstash/sleep-iac#186` | `2026-12-24T00:00:00Z` | every kind | one `opened`, one `committed`, two `labeled`, one `closed`, one `merged`, one `review`, one `check` | — | none | `true` |
| ⚖ a pull request no list holds is a pull request by its pull request answer | github-activity | `teststuffstash/homelab#5076` | `2026-12-24T00:00:00Z` | `opened` | `5076` at `2026-12-23T15:52:58Z` | `{"title": "retro island: RETRO-SWITCH-SELECT, RETRO-SWITCH-REPORT — entry point, fallback flag, run report, two alerts"}` | none | `true` |
| ⚖ a commit is an event at its committer date, named by its sha | github-activity | `teststuffstash/homelab#5076` | `2026-12-24T00:00:00Z` | `committed` | `bb80e9594f5d1f5c9729b78b94e36c79d6fa67a1` at `2026-12-23T15:49:00Z`; `bffe7b66530e03119478b1f07284e0cd9f5525a8` at `2026-12-23T16:06:06Z` | `{}` | none | `true` |
| ⚖ a reference is named by its source and its time, and keeps four fields of the source | github-activity | `teststuffstash/homelab#5076` | `2026-12-24T00:00:00Z` | `cross-referenced` | `teststuffstash/homelab#5020@2026-12-23T16:18:47Z` at `2026-12-23T16:18:47Z`; `teststuffstash/homelab#5177@2026-12-23T23:34:58Z` at `2026-12-23T23:34:58Z` | `{"source": {"type": "issue", "issue": {"number": 5020, "repository": {"full_name": "teststuffstash/homelab"}, "html_url": "https://github.com/teststuffstash/homelab/issues/5020"}}}` | none | `true` |
| an agent-summary comment gives one event per marker, at the marker's time | github-activity | `teststuffstash/homelab#5076` | `2026-12-24T00:00:00Z` | `agent-stats` | `7999108612:stats:2026-12-23T15:53:29Z` at `2026-12-23T15:53:29Z` | `{"body": <the marker's line>, "comment_id": 7999108612, "duration_s": 734.0}` | none | `true` |
| an agent-summary comment is not a `commented` event | github-activity | `teststuffstash/homelab#5076` | `2026-12-24T00:00:00Z` | `commented` | none | — | none | `true` |
| every check run of every commit is an event, a cancelled one too | github-activity | `teststuffstash/homelab#5076` | `2026-12-24T00:00:00Z` | `check` | `158727086643` at `2026-12-23T15:58:22Z`; `158736896564` at `2026-12-23T16:06:15Z`; `158736914320` at `2026-12-23T16:09:38Z`; `158739583178` at `2026-12-23T16:09:58Z`; `158739583557` at `2026-12-23T16:10:39Z` | of `158736896564`: `{"name": "ci", "conclusion": "cancelled", "sha": "bffe7b66530e03119478b1f07284e0cd9f5525a8"}` | none | `true` |
| an event at `until` is not stored | github-activity | `teststuffstash/homelab#5076` | `2026-12-23T16:09:45Z` | `closed` | none | — | `bffe7b66530e03119478b1f07284e0cd9f5525a8` | `true` |
| a check that completes at or after `until` is no event yet, and its commit is pending | github-activity | `teststuffstash/homelab#5076` | `2026-12-23T16:09:00Z` | `check` | `158727086643` at `2026-12-23T15:58:22Z`; `158736896564` at `2026-12-23T16:06:15Z` | — | `bffe7b66530e03119478b1f07284e0cd9f5525a8` | `true` |

Legend: `item` = the item the row reads, and how the state is made. An item of `teststuffstash/sleep-iac`: one pass over that repo with no held state, `since` `2026-12-22T00:00:00Z`, the row's `until`, every answer as recorded. `teststuffstash/homelab#5076`: the read of one item — repo `teststuffstash/homelab`, number 5076, its row the answer of `homelab.5076.pull` — with no held state, so the item is read whole, the row's `until`, `now` `2026-12-24T00:35:00Z`, and the world's answers for it (`homelab.5076.timeline.p1`, `.pull`, `.reviews.p1`, `.commits.p1` and the check runs of its two commits). `kind` = the kind the row reads; `every kind` = all the events on the item. `events?` = the events of that kind the state holds on the item — for `teststuffstash/homelab#5076`, those the read answers — each `<source id>` at `<occurred_at>` — its `id` is `<repo>:<item>:<kind>:<source id>` — and for `every kind` how many of each kind, with no event of a kind the cell does not name; `none` = no such event. `payload?` = the `payload` of the row's event (of the first where the cell names several, of the one it names where it says `of`); `<the marker's line>` = the line of the comment's body that holds the marker, whole; `—` = the row does not read it. `pending?` = the `pending_check_shas` of the item's record; `none` = an empty list; `—` = the record has no such field. `is_pr?` = the `is_pr` of the item's record. The record is the one the state holds, for `teststuffstash/homelab#5076` the one the read answers.

#### What does a second read change?

| description | world | item | held_event | events_after? | observed_at? |
|---|---|---|---|---|---|
| a check completing corrects its event | github-activity | `teststuffstash/sleep-iac#80` | `check` `99312115003` at `2026-08-30T19:51:40Z`, `{"name": "ci", "conclusion": null, "sha": "495b80a21540ec3d498be8b95f8267c875f2bfab"}` | one `check` `99312115003`, at `2026-08-30T19:51:53Z`, `conclusion` `success` | `2026-12-24T00:35:00Z` |
| an event read again with an equal payload keeps its `observed_at` | github-activity | `teststuffstash/sleep-iac#80` | `check` `99312115003` at `2026-08-30T19:51:53Z`, `{"name": "ci", "conclusion": "success", "sha": "495b80a21540ec3d498be8b95f8267c875f2bfab"}` | one `check` `99312115003`, at `2026-08-30T19:51:53Z`, `conclusion` `success` | `2026-12-24T00:00:00Z` |
| a stats correction is not a new round | github-activity | `teststuffstash/homelab#5076` | `agent-stats` `7999108612:stats:2026-12-23T15:53:29Z` at `2026-12-23T15:53:29Z`, `{"body": "old", "comment_id": 7999108612, "cost_usd": 1.0}` | one `agent-stats` `7999108612:stats:2026-12-23T15:53:29Z`, at `2026-12-23T15:53:29Z`, its `payload` `{"body": <the marker's line>, "comment_id": 7999108612, "duration_s": 734.0}` | `2026-12-24T00:35:00Z` |

Legend: every row is a read with `now` `2026-12-24T00:35:00Z` and `until` `2026-12-24T00:30:00Z` over a held state that holds the one event the `held_event` cell gives: `<kind>` `<source id>` at `<occurred_at>`, `<payload>` is `{"id": "<repo>:<item>:<kind>:<source id>", "occurred_at": <occurred_at>, "observed_at": "2026-12-24T00:00:00Z", "repo": <the item's repo>, "item": <the item's number>, "kind": <kind>, "url": "https://github.com/<repo>/pull/<the item's number>", "payload": <payload>}`. For `teststuffstash/sleep-iac#80` the read is one pass over `teststuffstash/sleep-iac` with `since` `2026-12-22T00:00:00Z`, every answer as recorded, and the held state is `K` of the first legend with that event in `events` and `"pending_check_shas": ["495b80a21540ec3d498be8b95f8267c875f2bfab"]` in the record of #80. For `teststuffstash/homelab#5076` the read is the read of one item as the legend above gives it, here with a held state: `{"version": 1, "events": [<the event>], "items": {}, "collected_until": "2026-12-24T00:00:00Z", "observed_at": "2026-12-24T00:00:00Z"}`. `events_after?` = the events the answered state — for `teststuffstash/homelab#5076`, the read — holds under the held event's `id`, with the fields the cell names. `observed_at?` = the `observed_at` of that event.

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
