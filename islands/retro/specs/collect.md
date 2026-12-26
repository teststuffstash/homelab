---
id: EP-COLLECT
use-cases: [UC-1]
schema: collect.schema.json
---
# `retro_island.pipeline collect` — the 30-minute collection run

*What happened on the repos in scope since the last run, and what may the state now forget?* The 30-minute
collection run joins the island's parts — the store ([RETRO-STORE-READ](pipeline.md#retro-store-read)), the pass
([RETRO-ACTIVITY-COLLECT](activity.md#retro-activity-collect)) and the prune
([RETRO-ACTIVITY-PRUNE](activity.md#retro-activity-prune)) — into one run over the shared activity state; the old
member is the `collect` action of [`agents/retro_pipeline.py`](../../../agents/retro_pipeline.py).
[UC-1](use-cases/uc-1-weekly-series.md).

## Interface — the machine half

**[`collect.schema.json`](collect.schema.json)** — the command's arguments, its exit codes and the state it writes.

| Requirement | Governs (schema) | Errors | Status |
|---|---|---|---|
| [RETRO-COLLECT-RUN](#retro-collect-run) | `cli`, `exit`, `state` | — | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `collect` of `agents/retro_pipeline.py`) |

## Flow overview

```mermaid
flowchart LR
  S["activity.json + every series' checkpoint"] --> R["repos in scope"]
  M["committed mirror + live claims"] --> R
  R --> C["one pass over them"]
  C --> P["prune below the checkpoints' floor"]
  P --> W["write activity.json"]
  click C href "#retro-collect-run" "RETRO-COLLECT-RUN" _self
```

## RETRO-COLLECT-RUN

`python3 -m retro_island.pipeline collect [--repo R …] [--store DIR] [--now T]` brings the shared activity state (`activity.json`, one for every series) up to `--now`. `--store` and `--now` are those of [RETRO-RECONCILE-RUN](reconcile.md#retro-reconcile-run).

The run reads the held state and the checkpoints of all series from the store ([RETRO-STORE-READ](pipeline.md#retro-store-read)), then decides the repos in scope, then makes one pass over them ([RETRO-ACTIVITY-COLLECT](activity.md#retro-activity-collect)) with `until` and `now` = `--now`, then prunes the state the pass answers with the floor of the checkpoints ([RETRO-ACTIVITY-PRUNE](activity.md#retro-activity-prune)), and writes the pruned state under `activity.json`. It writes no other key. It prints one line, `activity collection persisted through <--now>`, and exits `0`.

The pass's `since` is the held state's `collected_until`. When the store holds no state it is a first run, and `since` is seven days before the Monday 00:00 UTC at or before `--now`: the start of the window a series with no checkpoint gets ([RETRO-WINDOW-CUTOFF](pipeline.md#retro-window-cutoff)).

⚖ A held state that is not an object with a `collected_until` refuses the run (the option not taken: it is a first run, which starts again from an empty state and drops the evidence every series is still owed).

⚖ A checkpoint that is not an object with an `until` and a `covered_at` refuses the run (the option not taken: it is left out of the floor, so the prune forgets events the series behind it has not published).

**The scope.** With `--repo` the scope is the repos given, and `scope_source` is `explicit repo scope`. Without it the scope is every repo of every stack: the stacks of the committed mirror, `agents/stacks.json` of the command's own checkout, each replaced by the live AgentStack claim of the same name, and the claims the mirror has no stack for; `scope_source` is `live claims over committed mirror`. The claims are the `items` of `kubectl get agentstacks.platform.teststuff.net -o json`, a claim's name its `metadata.name`, its repos the `name` of each entry of its `spec.repos`. A claim read that fails, that does not end within 30 seconds or that answers anything but such a list leaves the mirror alone, and `scope_source` is `committed mirror (live claim read unavailable)`. A repo is in the scope once, however many stacks name it. A name without a `/` is `teststuffstash/<name>`.

⚖ One claim without a list of repos makes the whole claim read unavailable (the option not taken: the claims before it still replace their stacks, a scope that is neither the claims' nor the mirror's).

⚖ A failed claim read does not fail the run (the option not taken: it does, which loses no activity, since a failed run writes nothing, `collected_until` stays and the next run reads from the same time, but which holds back every repo's collection for as long as the claim read fails). The mirror alone can lose a claim-only repo's activity for good: the pass moves `collected_until` to `--now` without reading that repo, so an item of it opened and closed since the pass before, and not updated after `--now`, is read by no later pass (unverified — expected to hold; no row runs two passes).

A run that is refused, whose store raises, whose mirror cannot be read when it is needed or whose pass fails prints `retro pipeline failed: ` and the failure's text as its last stderr line, prints nothing on stdout, writes nothing and exits `1`. A GitHub request that gets no answer is "no answer" of the pass, asked again as the pass says. ⚖ What the store holds is checked before GitHub is asked anything (the option not taken: after the pass, which spends the account's shared request limit on a run that is refused). An argument the command does not know, or one without its value, is a usage error: exit `2`, a first stderr line starting `usage: `, nothing written (unverified — expected to hold; no row).

Unverified — expected to hold; no row or no column reads it: the defaults of `--store` and `--now`; the `observed_at` of the written state (`--now`); a held state or a checkpoint that is JSON and not an object, and a checkpoint without an `until` (each refuses the run); the command the claims are read with; a claim answer that is JSON of another shape (the mirror alone); the 30 seconds; a mirror that cannot be read; a claim list that is empty (the mirror's stacks, `live claims over committed mirror`); a `--repo` without a `/`; that no other key is written.

⚖ **World:** none — every input is a cell of the row or a constant a legend names (the option not taken: the world `github-activity`; what the pass makes of GitHub's answers is proven there, by RETRO-ACTIVITY-COLLECT, and this requirement is about the run that joins the parts).

#### What does a run write?

| description | world | held | checkpoints | GitHub | now | exit? | stdout? | since? | collected_until? | events? | error? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a first run starts a week before the last Monday | — | — | — | empty | `2026-12-24T08:00:00Z` | 0 | `activity collection persisted through 2026-12-24T08:00:00Z` | `2026-12-14T00:00:00Z` | `2026-12-24T08:00:00Z` | none | — |
| the next run starts where the last one ended | — | `S` | — | empty | `2026-12-24T08:00:00Z` | 0 | `activity collection persisted through 2026-12-24T08:00:00Z` | `2026-12-24T07:30:00Z` | `2026-12-24T08:00:00Z` | `old`, `new` | — |
| what every series published is pruned | — | `S` | `platform` at 21 | empty | `2026-12-24T08:00:00Z` | 0 | `activity collection persisted through 2026-12-24T08:00:00Z` | `2026-12-24T07:30:00Z` | `2026-12-24T08:00:00Z` | `new` | — |
| a series that is behind keeps its evidence | — | `S` | `platform` at 21, `feedback-triage` at 14 | empty | `2026-12-24T08:00:00Z` | 0 | `activity collection persisted through 2026-12-24T08:00:00Z` | `2026-12-24T07:30:00Z` | `2026-12-24T08:00:00Z` | `old`, `new` | — |
| ⚖ a held state without a `collected_until` is never a first run | — | `{"version": 1}` | — | empty | `2026-12-24T08:00:00Z` | 1 | — | — | — | — | `retro pipeline failed: …` |
| a held state that is not JSON is never a first run | — | `not json` | — | empty | `2026-12-24T08:00:00Z` | 1 | — | — | — | — | `retro pipeline failed: …` |
| ⚖ a checkpoint without a `covered_at` refuses the run | — | `S` | `platform` at 21, `feedback-triage` without `covered_at` | empty | `2026-12-24T08:00:00Z` | 1 | — | — | — | — | `retro pipeline failed: …` |
| a GitHub that gives no answer fails the run | — | `S` | `platform` at 21 | no answer | `2026-12-24T08:00:00Z` | 1 | — | `2026-12-24T07:30:00Z` | — | — | `retro pipeline failed: …` |
| a run never moves the state backwards | — | `S` | — | empty | `2026-12-24T07:00:00Z` | 1 | — | — | — | — | `retro pipeline failed: …` |

Legend: every row is one run of `collect --repo o/r --store <directory> --now <now>` over a store directory that holds nothing but what the cells name. `held` = the `activity.json` the store holds: `—` = none; `S` = `{"version": 1, "events": [<old>, <new>], "items": {"o/r#1": {"repo": "o/r", "item": 1, "title": "t", "url": "https://github.com/o/r/issues/1", "state": "closed", "created_at": "2026-12-18T12:00:00Z", "updated_at": "2026-12-19T12:00:00Z", "closed_at": "2026-12-19T12:00:00Z", "labels": [], "is_pr": false}}, "collected_until": "2026-12-24T07:30:00Z", "observed_at": "2026-12-24T07:30:00Z", "repos": ["o/r"], "scope_source": "explicit repo scope"}`; any other cell = that text. `old` and `new` are `{"id": "o/r:1:commented:<old or new>", "occurred_at": <occurred>, "observed_at": <observed>, "repo": "o/r", "item": 1, "kind": "commented", "url": "https://github.com/o/r/issues/1", "payload": {}}`, `old` occurred `2026-12-18T12:00:00Z` and observed `2026-12-18T12:30:00Z`, `new` occurred `2026-12-22T12:00:00Z` and observed `2026-12-22T12:30:00Z`. `checkpoints` = the `<series>/checkpoint.json` the store holds, `—` = none: `at 21` = `{"until": "2026-12-21T00:00:00Z", "covered_at": "2026-12-21T05:00:00Z"}`, `at 14` = `{"until": "2026-12-14T00:00:00Z", "covered_at": "2026-12-16T05:00:00Z"}`, `without covered_at` = `{"until": "2026-12-14T00:00:00Z"}`. `GitHub` = what every request is answered: `empty` = status 200 with the body `[]`; `no answer` = none, and the way to wait the command is given returns at once. `stdout?` = the one line the run prints; `—` = nothing. `since?` = the `since` of the first request for changed items; `—` = GitHub is asked nothing. `collected_until?` = the `collected_until` of the written `activity.json`; `—` = the run writes nothing. `events?` = the events the written `activity.json` holds, in any order; `none` = it holds none; `—` = the run writes nothing, and every file of the store is as it was. `error?`: `retro pipeline failed: …` = the last stderr line starts with `retro pipeline failed: `; `—` = no such line.

#### Which repos does a run read?

| description | world | repo_arg | mirror | claims | repos? | scope_source? | claims_read? |
|---|---|---|---|---|---|---|---|
| a claim replaces the mirror's stack of its name, and a stack without a claim stays | — | — | `a`: `x`, `y`; `b`: `z` | `a`: `x`, `w` | `teststuffstash/w`, `teststuffstash/x`, `teststuffstash/z` | `live claims over committed mirror` | yes |
| a claim the mirror does not know is in scope | — | — | `a`: `x` | `a`: `x`; `c`: `v` | `teststuffstash/v`, `teststuffstash/x` | `live claims over committed mirror` | yes |
| ⚖ a claim read that fails leaves the mirror | — | — | `a`: `x`; `b`: `z` | the read fails | `teststuffstash/x`, `teststuffstash/z` | `committed mirror (live claim read unavailable)` | yes |
| a claim answer that is not JSON leaves the mirror | — | — | `a`: `x`; `b`: `z` | `not json` | `teststuffstash/x`, `teststuffstash/z` | `committed mirror (live claim read unavailable)` | yes |
| ⚖ one claim without repos makes the read unavailable | — | — | `a`: `x`; `b`: `z` | `a`: `w`; `b` without `repos` | `teststuffstash/x`, `teststuffstash/z` | `committed mirror (live claim read unavailable)` | yes |
| a repo two stacks name is read once, and a name with an owner keeps it | — | — | `a`: `x`, `o/y`; `b`: `x` | the read fails | `o/y`, `teststuffstash/x` | `committed mirror (live claim read unavailable)` | yes |
| an explicit scope reads no claims | — | `o/r` | `a`: `x` | `a`: `x` | `o/r` | `explicit repo scope` | no |

Legend: every row is one run of `collect --store <directory> --now 2026-12-24T08:00:00Z`, `repo_arg` = the value given with `--repo`, `—` = there is no `--repo`, over a store directory that holds nothing; GitHub answers every request with status 200 and the body `[]`. Each row exits `0`. `mirror` = the stacks of the mirror, `{"stacks": [{"name": <name>, "repos": [<repos>]}, …]}`, given to the command in the place of `agents/stacks.json`: `<name>`: `<repos>`, separated by `;`. `claims` = what the claim read answers: such a list = exit code 0 and `{"items": [{"metadata": {"name": <name>}, "spec": {"repos": [{"name": <repo>}, …]}}, …]}`, in the cell's order; `without repos` = that claim's `spec` is `{}`; `not json` = exit code 0 and that text; `the read fails` = exit code 1. `repos?` = the `repos` of the written `activity.json`, in its order, which are also the repos GitHub is asked about, each asked for its changed items once. `scope_source?` = its `scope_source`. `claims_read?` = whether the claims are read.
