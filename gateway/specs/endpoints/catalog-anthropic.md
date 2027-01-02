---
id: EP-CATALOG-ANTHROPIC
use-cases: [UC-1]
schema: catalog-anthropic.schema.json
---
# GET /catalog/anthropic — the Claude version each family is dispatched as

*Which Claude model a session runs.* The policy names a Claude [family](../glossary.md#family-and-version)
(`claude/opus`); the gateway names the *version* a session starts on, from the benchmark rows the family's score is
already joined to ([GW-MODEL-TIERS](catalog.md#gw-model-tiers)). This page owns that choice and its view
([GW-MODEL-VERSION](#gw-model-version)); like [`/catalog/codex`](catalog-codex.md) the view takes no credential and returns none.

## Interface — the machine half

**[`catalog-anthropic.schema.json`](catalog-anthropic.schema.json)** holds the view's shape (`output`), a family row
(`$defs.family_row`), a version (`$defs.version_row`) and a `not_run` entry (`$defs.not_run_entry`). No error codes: the
view always answers 200 (nothing benched = every family with its bare name and no version, never an error).

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-MODEL-VERSION](#gw-model-version) | `output`, `$defs.family_row`, `$defs.version_row`, `$defs.not_run_entry` | — | v0 |
| [GW-MODEL-REFUSAL](#gw-model-refusal) | `$defs.version_row` (`held`) | — | v0 |

## Flow overview

```mermaid
flowchart LR
  B[("benched set\n(the store)")] --> V["a family's versions\nnewest first"]
  M[("manual rows\n(the file, if mounted)")] --> V
  V --> A{"POST /sessions\nrail anthropic"}
  A -->|a version known, not held| E["env ANTHROPIC_MODEL =\nthe exact id"]
  A -->|none known| F["env ANTHROPIC_MODEL =\nthe bare family name"]
  V --> W["GET /catalog/anthropic"]
  R["the family's first 2xx request"] --> N["not_run"]
  N --> W
  P["the vendor's 404 on the\ndispatched version"] --> H[("held versions\n(the store)")]
  U["claude-cli/&lt;version&gt; seen\non the rail"] --> H
  H -->|held ids skipped| A
  H --> W
  click H href "#gw-model-refusal" "GW-MODEL-REFUSAL" _self
  click A href "#gw-model-version" "GW-MODEL-VERSION" _self
  click W href "#gw-model-version" "GW-MODEL-VERSION" _self
```

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-MODEL-VERSION](#gw-model-version) | the anthropic catalog | — |
| [GW-MODEL-REFUSAL](#gw-model-refusal) | the anthropic catalog | — |

### GW-MODEL-VERSION

The policy names a Claude *family* (`claude/opus`). A session runs one *version* of it. The gateway names that version, so that the model it scored is the model that runs (operator ruling 2026-12-23, homelab#2977).

A family's versions are the ids `anthropic/claude-<family>-<version>` among the ids the tier derivation joins to ([GW-MODEL-TIERS](catalog.md#gw-model-tiers): the benched set, and the manual rows where a file is mounted). `<version>` is one number, or two joined by a dot. An id spelled any other way is no version of a family. Versions are ordered by number, newest first: 5.10 is newer than 5.9, and 6 is newer than 5.6.

⚖ An admission on the `anthropic` rail dispatches the family's newest version that is not held ([GW-MODEL-REFUSAL](#gw-model-refusal)). The session is given its exact id: the vendor prefix dropped and the dot written as `-` (`anthropic/claude-opus-5.6` → `claude-opus-5-6`), the spelling rule the list price already uses. The alternative not taken is the bare family name, which each Claude Code resolves by its own version, so the scored model and the one that runs drift apart unseen. A family with no version, or with every version held, is dispatched by its bare name (`opus`), as before.

⚖ A version needs no score to be dispatched: the newest is the newest. Whether its family is in a list is GW-MODEL-TIERS's question.

The dispatch answer's `model` stays the policy id. The version is kept with the session, and the gateway's dispatch log line carries it as `version=<id>` (both unverified: no row reads the line, or benches a newer version between a bound session's admission and its env pull; expected to answer the version named at admission).

`GET /catalog/anthropic` shows every family that a list of the policy's `rails.anthropic.models` names, sorted by policy id: `policy_id`, `dispatches` (the name an admission would give a session now), `versions`, newest first, each with its `id` (the exact id), `aa_id` (the benchmark row) and `held` ([GW-MODEL-REFUSAL](#gw-model-refusal)), and `not_run`. ⚖ A benched family that no list names is left out: no session can be dispatched on it (the alternative, showing it marked, would list models the gateway never offers). The view makes no upstream read (unverified — expected to make none: its inputs are the store and the manual rows). It takes no credential and returns none (unverified — expected to take and return none). With nothing benched it still answers 200, every family with its bare name and no version.

`not_run` names who did not run what was dispatched. A session dispatched on an exact version is judged by the first request of its family that the vendor answers with a 2xx. When that request names another version, the session's caller and role are listed with the id they used; when it names the dispatched one, that caller and role leave the list. ⚖ Only the first such request counts: a later one is a sub-agent's own choice. ⚖ A family in the rail's `side_models` is not judged, since a harness's side calls name a version the session never chose. A request names a version when its `model` is the id, or the id followed by `-` and an eight-digit date; a bare alias names none and is passed over. ⚖ The list only shows; it changes no dispatch. The alternative, to stop offering the version, would let one launcher that ignores the id take it away from all.

**World: [policy-default](../worlds/README.md#policy-worlds)**, the store holding the benched set and the manual file as each row says.

Legend, every table: `benched` = the anthropic ids in the benched set the store holds (`none` = the store holds no benched set); every one has `intelligence` 50 unless the cell says `no score`. `manual` = the ids in the file `GATEWAY_BENCHMARKS_MANUAL` names (`none` = unset). The world's store starts with the derivation its policy lists stand in for, so the lists do not depend on `benched`. No version is held.

#### Which version a family is dispatched as

The admission is a `reviewer`'s with harness `claude`: rail `anthropic`, tier `heavy`, first model `claude/sonnet`. `model?` = the dispatch answer's `model`. `env_model?` = the env's `ANTHROPIC_MODEL`.

| description | benched | manual | model? | env_model? |
|---|---|---|---|---|
| the newest version is dispatched by its exact id ⚖ | anthropic/claude-sonnet-5.6, anthropic/claude-sonnet-5.5 | none | claude/sonnet | claude-sonnet-5-6 |
| versions are ordered by number, not as text | anthropic/claude-sonnet-5.9, anthropic/claude-sonnet-5.10 | none | claude/sonnet | claude-sonnet-5-10 |
| a version of one number | anthropic/claude-sonnet-5.6, anthropic/claude-sonnet-6 | none | claude/sonnet | claude-sonnet-6 |
| a version without a score is still the newest ⚖ | anthropic/claude-sonnet-5.5, anthropic/claude-sonnet-5.6 (no score) | none | claude/sonnet | claude-sonnet-5-6 |
| a manual row's version counts ⚖ | anthropic/claude-sonnet-5.5 | anthropic/claude-sonnet-5.6 | claude/sonnet | claude-sonnet-5-6 |
| another family's versions name nothing here | anthropic/claude-opus-5.6 | none | claude/sonnet | sonnet |
| an id with the version before the family is no version ⚖ | anthropic/claude-4.5-sonnet | none | claude/sonnet | sonnet |
| nothing benched: the bare family name, as before | none | none | claude/sonnet | sonnet |

#### The view

The families `policy-default`'s anthropic lists name are `claude/haiku`, `claude/opus` and `claude/sonnet`. No session has run. `families?` = the view's rows in order, each `policy_id → dispatches [versions]`, a version as `id = aa_id`.

| description | benched | manual | status? | families? |
|---|---|---|---|---|
| each family shows its versions and the one it is dispatched as | anthropic/claude-sonnet-5.5, anthropic/claude-sonnet-5.6, anthropic/claude-opus-5.5 | none | 200 | claude/haiku → haiku [], claude/opus → claude-opus-5-5 [claude-opus-5-5 = anthropic/claude-opus-5.5], claude/sonnet → claude-sonnet-5-6 [claude-sonnet-5-6 = anthropic/claude-sonnet-5.6, claude-sonnet-5-5 = anthropic/claude-sonnet-5.5] |
| a manual row's version is on the view too | anthropic/claude-sonnet-5.5 | anthropic/claude-sonnet-5.6 | 200 | claude/haiku → haiku [], claude/opus → opus [], claude/sonnet → claude-sonnet-5-6 [claude-sonnet-5-6 = anthropic/claude-sonnet-5.6, claude-sonnet-5-5 = anthropic/claude-sonnet-5.5] |
| a family no list names is not shown ⚖ | anthropic/claude-fable-5.2, anthropic/claude-sonnet-5.6 | none | 200 | claude/haiku → haiku [], claude/opus → opus [], claude/sonnet → claude-sonnet-5-6 [claude-sonnet-5-6 = anthropic/claude-sonnet-5.6] |
| nothing benched is an answer, not an error | none | none | 200 | claude/haiku → haiku [], claude/opus → opus [], claude/sonnet → sonnet [] |

#### Who did not run the dispatched version

`benched` is anthropic/claude-sonnet-5.5, anthropic/claude-sonnet-5.6 and anthropic/claude-haiku-5.5. Each session is a `reviewer`'s with harness `claude` on rail `anthropic`, dispatched on `claude-sonnet-5-6`, unless its cell says `prober` (then model `claude/haiku`, dispatched on `claude-haiku-5-5`). The world observes and no token is presented, so the caller is `null`. `sessions` = the sessions in order, each as its requests' body models, every one answered 200. `not_run?` = the lists of all families together, each entry as `caller · role · id used`. The world's `side_models` is `claude/haiku`.

| description | sessions | not_run? |
|---|---|---|
| a session that ran the dispatched version is not listed | claude-sonnet-5-6 | none |
| a session that ran another version is listed with its role ⚖ | claude-sonnet-5-5 | null · reviewer · claude-sonnet-5-5 |
| a dated spelling is the same version | claude-sonnet-5-6-20261201 | none |
| a sub-agent's other version later is its own choice ⚖ | claude-sonnet-5-6, claude-sonnet-5-5 | none |
| a side call or a bare alias first is passed over | claude-haiku-5-5, sonnet, claude-sonnet-5-5 | null · reviewer · claude-sonnet-5-5 |
| the next session that runs it clears the entry | claude-sonnet-5-5; then a second session: claude-sonnet-5-6 | none |
| a side-call family is not judged ⚖ | prober: claude-haiku-4-5 | none |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-MODEL-VERSION.md"

</details>

### GW-MODEL-REFUSAL

A version can be scored before it can be run: the benchmark feed moves on the vendor's schedule, the Claude Code in the images on the version set's. A version that is refused is **held**: no session is dispatched on it until the hold ends (operator ruling 2026-12-23, homelab#2977: "it cools off and falls back to opus 5.5").

**What is a refusal.** The vendor answers 404 to a request that names the version V its session was dispatched on ([GW-MODEL-VERSION](#gw-model-version) says when a request names a version). ⚖ The status alone decides; the body is not read (unverified — expected to be so, no row sends a body that would differ). The 404 is relayed unchanged (unverified — expected to be, no row reads the relayed answer). ⚖ Nothing else is a refusal: a session that ran another version is shown in `not_run` and holds nothing, because one launcher that ignores the id would then take the version away from every other.

**What is held** ⚖ is V alone, with the time and the Claude Code version that asked, read from the request's `User-Agent` (`claude-cli/<version>`; `null` when it names none, or one over 64 characters ⚖ — the store keys on it). The hold, and the last request seen per Claude Code version, are in the store: every replica acts on them (unverified — no row runs two; expected as for the other marks) and a restart keeps them. The family's next session gets the newest version that is not held. ⚖ With every version held it gets the bare alias, so a hold never keeps a family from being dispatched. What it does to the family's score is [GW-MODEL-TIERS](catalog.md#gw-model-tiers)'s. The walk, the family's cooldowns and its usage scope are untouched (unverified — expected to be, no row compares them across a hold).

**When a hold ends.** The images carry one Claude Code version, so a new version set shows up as another `claude-cli/<version>` on the rail. A hold ends when, since the refusal, the rail has relayed a request from another version, and the last one from the refusing version is at least the policy's `session_ttl_s` old. ⚖ The second half covers a rollout: while old and new images both run, a retry would be refused by the old one, and no session of the old image outlives `session_ttl_s` after its last admission. The alternative not taken, ending the hold at the first sight of a new version, loses a ride to every old pod in between. ⚖ An idle rail ends nothing, and any other version counts, an older one included (a rollback is a change too). ⚖ A request that names no Claude Code version ends no hold: it says nothing about the images. A hold also ends at once when the refusing Claude Code version gets a 2xx on V: the refusal was not about the version.

A ride whose dispatched version was answered 404 and which got no 2xx on its family counts no strike; any other ride is judged by its outcome ([GW-SESSIONS-OUTCOME](sessions.md#gw-sessions-outcome)). The view shows each version's `held`: `cli_version` and `since` (the 404's time; unverified — no row shows it), or `null` when it is not held.

**World: [policy-default](../worlds/README.md#policy-worlds)**, the store holding the benched set.

Legend, every table: the benched set holds `anthropic/claude-sonnet-5.5` and `anthropic/claude-sonnet-5.6`; no version is held at the start unless a cell says so. The session is a `reviewer`'s with harness `claude` on rail `anthropic`, model `claude/sonnet`, dispatched on `claude-sonnet-5-6` at T0. `requests` = what the session sends, in order, as `<body model> → <what the fake vendor answers>` (`200` = `upstream-ok`, `404` = `upstream-404`, `500` = `upstream-500`). `held?` = the held versions on `GET /catalog/anthropic` afterwards, as `id · cli_version` (`none`). `next?` = the `ANTHROPIC_MODEL` of an admission of another task, same role, right after.

#### What holds a version

`user_agent` = every request's `User-Agent`; the version in `claude-cli/2.1.000…` is 65 characters, one over the bound. `status?` = the status the pod gets for the last request.

| description | requests | user_agent | status? | held? | next? |
|---|---|---|---|---|---|
| a 404 on the dispatched version holds it, the previous version is next ⚖ | claude-sonnet-5-6 → 404 | claude-cli/2.1.347 (external, cli) | 404 | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| a session that used another version from the start holds nothing ⚖ | claude-sonnet-5-5 → 200 | claude-cli/2.1.347 (external, cli) | 200 | none | claude-sonnet-5-6 |
| a dated spelling of the version is that version | claude-sonnet-5-6-20261201 → 404 | claude-cli/2.1.347 (external, cli) | 404 | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| a 404 on a version nobody dispatched holds nothing | claude-sonnet-5-6 → 200, claude-sonnet-5-5 → 404 | claude-cli/2.1.347 (external, cli) | 404 | none | claude-sonnet-5-6 |
| a vendor failure is no refusal | claude-sonnet-5-6 → 500 | claude-cli/2.1.347 (external, cli) | 500 | none | claude-sonnet-5-6 |
| a caller that names no Claude Code version is held as null ⚖ | claude-sonnet-5-6 → 404 | curl/8.0 | 404 | claude-sonnet-5-6 · null | claude-sonnet-5-5 |
| a version over 64 characters is read as none ⚖ | claude-sonnet-5-6 → 404 | claude-cli/2.1.0000000000000000000000000000000000000000000000000000000000000 | 404 | claude-sonnet-5-6 · null | claude-sonnet-5-5 |

#### What the family falls back to

`held` = the versions held before the admission. `decision?` / `model?` = the answer's.

| description | held | decision? | model? | next? |
|---|---|---|---|---|
| the newest version that is not held ⚖ | claude-sonnet-5-6 | dispatch | claude/sonnet | claude-sonnet-5-5 |
| an older version held changes nothing | claude-sonnet-5-5 | dispatch | claude/sonnet | claude-sonnet-5-6 |
| every version held: the bare alias, never a held family ⚖ | claude-sonnet-5-6, claude-sonnet-5-5 | dispatch | claude/sonnet | sonnet |

#### When a hold ends

`claude-sonnet-5-6` is held at T0 by `2.1.347`, whose last request is that one unless the cell says otherwise. The world's `session_ttl_s` is 14400. `seen` = later requests on the rail, as `<cli version> at <time>` (`null` = the `User-Agent` is `curl/8.0`); each names `claude-sonnet-5-5` and is answered 200 on a session dispatched on it, unless the cell gives its own `<body model> → <answer>` (then its session was dispatched on `claude-sonnet-5-6` before T0). `ask` = when the next admission comes. `held?` = the hold at `ask`.

| description | seen | ask | held? | next? |
|---|---|---|---|---|
| the same Claude Code a week later: still held | 2.1.347 at T0 + 604000 s | T0 + 604800 s | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| a new version, the old one just seen: still held ⚖ | 2.1.354 at T0 + 3600 s | T0 + 14399 s | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| a new version, the old one gone for session_ttl_s: tried again ⚖ | 2.1.354 at T0 + 3600 s | T0 + 14400 s | none | claude-sonnet-5-6 |
| an old pod during the rollout restarts the wait ⚖ | 2.1.354 at T0 + 3600 s, 2.1.347 at T0 + 10000 s | T0 + 14400 s | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| the rollout over, tried again | 2.1.354 at T0 + 3600 s, 2.1.347 at T0 + 10000 s | T0 + 24400 s | none | claude-sonnet-5-6 |
| an idle rail ends nothing ⚖ | none | T0 + 604800 s | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| a rollback to an older version is a change too ⚖ | 2.1.340 at T0 + 3600 s | T0 + 14400 s | none | claude-sonnet-5-6 |
| a caller that names no Claude Code version ends nothing ⚖ | null at T0 + 3600 s | T0 + 14400 s | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| the refusing version gets a 2xx on it: the hold ends at once ⚖ | 2.1.347 at T0 + 60 s: claude-sonnet-5-6 → 200 | T0 + 61 s | none | claude-sonnet-5-6 |
| another version's 2xx on it does not end it while the old one runs ⚖ | 2.1.354 at T0 + 60 s: claude-sonnet-5-6 → 200 | T0 + 61 s | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |
| a restart keeps the hold | none; a new gateway starts on the same file store at T0 + 60 s | T0 + 61 s | claude-sonnet-5-6 · 2.1.347 | claude-sonnet-5-5 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-MODEL-REFUSAL.md"

</details>
