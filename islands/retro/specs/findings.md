---
id: EP-FINDINGS
use-cases: [UC-1]
schema: findings.schema.json
---
# Findings — from a report's candidates to (only actionable) issues

*Which of this week's candidate findings are real, already owned, or new work — and who may turn one
into an issue?* A report carries candidates; [`agents/retro_findings.py`](../../../agents/retro_findings.py)
deduplicates them into the series' finding state and reconciles each against live GitHub (GETs
only); [`agents/retro_queue.py`](../../../agents/retro_queue.py) plans and — only on the seat's explicit
acceptance act — files and queues the accepted ones. History stays in git (the report) and the bucket
(`_retro/<series>/findings.json`, publications); GitHub gets an issue only for accepted, still-open
work (the responder-findings direction: issues are ACTIONABLE only). Reconciliation runs at publish,
daily at 07:30 UTC (`retro-findings-reconcile`,
[`retro-activity-argo.yaml`](../../../agents/coordinator/retro-activity-argo.yaml)) and immediately before
every queue write. [UC-1](use-cases/uc-1-weekly-series.md) steps ⑤–⑦.

## Interface — the machine half

**[`findings.schema.json`](findings.schema.json)** — the candidate envelope, the finding state, the
decision, the plan actions.

| Requirement | Governs (schema) | Errors | Status |
|---|---|---|---|
| [RETRO-FINDINGS-BLOCK](#retro-findings-block) | `$defs.envelope`, `$defs.candidate` | `report requires exactly one retro-findings-json block`, `invalid finding envelope`, `candidate contains unsupported fields (acceptance belongs in decisions)`, `finding requires occurrence evidence`, `related_work requires canonical GitHub issue/PR URLs` | 🚧 WIP → #3730 — no evidence pipeline yet (world: `reports`; comparison: suite `retro-activity-window`) |
| [RETRO-FINDINGS-IDENTITY](#retro-findings-identity) | `$defs.finding.id`, `$defs.occurrence` | — | 🚧 WIP → #3730 — no evidence pipeline yet (world: `reports`; comparison: suite `retro-activity-window`) |
| [RETRO-FINDINGS-RECONCILE](#retro-findings-reconcile) | `$defs.reconciliation` | `decision must be an object`, `decision evidence must be URLs`, `matched_work must contain canonical GitHub references`, `canonical_issue must be a GitHub issue URL` | 🚧 WIP → #3730 — no evidence pipeline yet (world: `github-refs`; comparison: `reconcile` of `agents/retro_findings.py`) |
| [RETRO-ACCEPT-QUEUE](#retro-accept-queue) | `$defs.decision`, `$defs.action` | `decision IDs must name existing findings`, `new findings require a --batch or origin_issue before filing`, `batch must be an open retro-batch container`, `accepted new work requires issue repo/title/body`, `new ordinary work requires machine-block Touches and Base: master`, `new work requires a task/* classification`, `acceptance cannot manufacture Goal or lifecycle labels`, `duplicate finding issues require disposition`, `cannot queue issue without Touches` | 🚧 WIP → #3730 — no evidence pipeline yet (worlds: none, `github-refs`, `github-lookups`; comparison: `plan` and `apply` of `agents/retro_queue.py`); `⚑ gap (2026-11-07, spike PR #3147 → work #3730)`: queueing writes the labels `agent-fix` + `agent/queued` and reads `agent/*`, `task/*`, `retro-batch:` titles and its own body marker — 7 grammar sites outside the shared parser ([§Grammar sites](#grammar-sites-outside-the-shared-parser)) |
| [RETRO-KPI-BUCKET-A](#retro-kpi-bucket-a) | `$defs.kpi` | — | `⚑ gap (2026-11-07, spike PR #3147 → work #3730)`: no code computes, stores or exports the count — each cell estimates it in prose |

## Flow overview

```mermaid
flowchart LR
  R["report: one retro-findings-json block"] --> E["extract (strict)"]
  E --> C["combine: identity by mechanism + surface"]
  C --> S["_retro/‹series›/findings.json"]
  S --> RC["reconcile (GET only):\npublish · daily 07:30 · before a write"]
  D["decisions.json (the seat)"] --> RC
  RC --> PL["plan: skip / queue / create-and-queue"]
  PL -->|--apply only| GH["issue filed, bound to retro-batch,\nlabels agent-fix + agent/queued"]
  R --> K["## Platform KPIs (prose)"]
  click E href "#retro-findings-block" "RETRO-FINDINGS-BLOCK" _self
  click C href "#retro-findings-identity" "RETRO-FINDINGS-IDENTITY" _self
  click RC href "#retro-findings-reconcile" "RETRO-FINDINGS-RECONCILE" _self
  click PL href "#retro-accept-queue" "RETRO-ACCEPT-QUEUE" _self
  click K href "#retro-kpi-bucket-a" "RETRO-KPI-BUCKET-A" _self
```

## RETRO-FINDINGS-BLOCK

A report carries exactly one fenced `retro-findings-json` block (between the brief's `BEGIN-RETRO-FINDINGS` / `END-RETRO-FINDINGS` lines): `{"schema_version": 1, "findings": [...]}`, at most six [candidate findings](glossary.md#candidate-finding), an empty list valid; a report with no such block, or with more than one, is refused with `report requires exactly one retro-findings-json block`. A candidate holds only `mechanism`, `surface`, `summary` (non-empty strings), `evidence` (≥ 1 `https://` URL; an empty list, or no `evidence`, is refused with `finding requires occurrence evidence`) and `related_work` (canonical GitHub issue/PR URLs; any other `https://` URL is refused with `related_work requires canonical GitHub issue/PR URLs`). ⚖ A candidate cannot carry acceptance, disposition or queue fields — report text never authorizes itself: a candidate that holds a field outside the five is refused with `candidate contains unsupported fields (acceptance belongs in decisions)`. A report that breaks the envelope in another way is refused with `invalid finding envelope`: a block that is not JSON or holds no JSON object, a `schema_version` other than 1, `findings` that is not a list or holds more than six entries, and a candidate that is no object, whose `mechanism`, `surface` or `summary` is missing, no string or blank, or whose `evidence` or `related_work` is not a list of `https://` URLs. A refused report is excluded from the findings and recorded as a report defect ([RETRO-PUBLISH-CHECKPOINT](pipeline.md#retro-publish-checkpoint)).

⚖ A seventh candidate refuses the whole report (the option not taken: the report is taken with all its candidates, as the old member does, which makes the bound of six a wish of the brief; or its first six are taken, which drops a finding without a trace).

⚖ Every other breach of the envelope gives the one text `invalid finding envelope` (the option not taken: a text for each breach, as the old member gives. The texts are the interface, and a reader needs to know that the report was left out, not which field was wrong).

**World: [reports](worlds/README.md)** — every row of this first table runs on the world's recorded report, which holds one `retro-findings-json` block of six candidates, each with exactly the five fields and each valid as this section requires: the row whose `candidate_fields` lists the five field names on the report as it is, each other row with the ONE change its `block` and `candidate_fields` cells name (`1`: the block kept; `0`: the block removed; `—` in `candidate_fields`: no candidate changed; `+ x`: the field `x` added to one candidate; `x v`: the field `x` of one candidate set to `v` — `[]` is the empty list, and one URL is the list holding that URL). `accepted?` says whether the report's candidates are taken: `no` = the report is excluded from the findings. `error?` is the returned error string; `—` is none.

| description | world | block | candidate_fields | accepted? | error? |
|---|---|---|---|---|---|
| a valid candidate | reports | 1 | mechanism, surface, summary, evidence, related_work | yes | — |
| no block | reports | 0 | — | no | `report requires exactly one retro-findings-json block` |
| ⚖ a candidate claiming acceptance | reports | 1 | + `accepted_by` | no | `candidate contains unsupported fields (acceptance belongs in decisions)` |
| no evidence | reports | 1 | evidence `[]` | no | `finding requires occurrence evidence` |
| a non-canonical related ref | reports | 1 | related_work `https://example.com/x` | no | `related_work requires canonical GitHub issue/PR URLs` |

#### Which blocks are refused?

| description | world | blocks | candidates? | error? |
|---|---|---|---|---|
| an empty list of findings is valid | — | `{"schema_version": 1, "findings": []}` | 0 | — |
| a candidate needs no `related_work` | — | `{"schema_version": 1, "findings": [C]}` | 1 | — |
| six candidates are taken | — | `{"schema_version": 1, "findings": [C, C, C, C, C, C]}` | 6 | — |
| ⚖ a seventh candidate refuses the report | — | `{"schema_version": 1, "findings": [C, C, C, C, C, C, C]}` | — | `invalid finding envelope` |
| two blocks are refused | — | `{"schema_version": 1, "findings": []}` and `{"schema_version": 1, "findings": []}` | — | `report requires exactly one retro-findings-json block` |
| ⚖ a block that is not JSON | — | `not json` | — | `invalid finding envelope` |
| a block that holds no object | — | `[]` | — | `invalid finding envelope` |
| another schema version | — | `{"schema_version": 2, "findings": []}` | — | `invalid finding envelope` |
| findings that are no list | — | `{"schema_version": 1, "findings": {}}` | — | `invalid finding envelope` |
| ⚖ a candidate that is no object | — | `{"schema_version": 1, "findings": [1]}` | — | `invalid finding envelope` |
| ⚖ a candidate without a surface | — | `{"schema_version": 1, "findings": [C without surface]}` | — | `invalid finding envelope` |
| ⚖ a blank mechanism | — | `{"schema_version": 1, "findings": [C with mechanism " "]}` | — | `invalid finding envelope` |
| ⚖ evidence that is no `https://` URL | — | `{"schema_version": 1, "findings": [C with evidence ["http://example.com/x"]]}` | — | `invalid finding envelope` |
| ⚖ a mechanism that is no text | — | `{"schema_version": 1, "findings": [C with mechanism 1]}` | — | `invalid finding envelope` |
| ⚖ a candidate without a mechanism | — | `{"schema_version": 1, "findings": [C without mechanism]}` | — | `invalid finding envelope` |
| ⚖ a candidate without a summary | — | `{"schema_version": 1, "findings": [C without summary]}` | — | `invalid finding envelope` |
| ⚖ evidence that is no list | — | `{"schema_version": 1, "findings": [C with evidence "https://github.com/o/r/issues/1"]}` | — | `invalid finding envelope` |
| ⚖ related work that is no list | — | `{"schema_version": 1, "findings": [C with related_work "https://github.com/o/r/issues/2"]}` | — | `invalid finding envelope` |
| ⚖ related work that is no `https://` URL | — | `{"schema_version": 1, "findings": [C with related_work ["http://example.com/x"]]}` | — | `invalid finding envelope` |
| a candidate with no `evidence` field | — | `{"schema_version": 1, "findings": [C without evidence]}` | — | `finding requires occurrence evidence` |

Legend: every row is one report, `—` in `world` = the row runs in no world. The report is the line `# r` and then, for each text `blocks` gives (` and ` stands between two), one fenced code block with the info string `retro-findings-json` that holds the text. `C` = the candidate `{"mechanism": "m", "surface": "s", "summary": "x", "evidence": ["https://github.com/o/r/issues/1"]}`; `C without <field>` = `C` less that field; `C with <field> <value>` = `C` with that value in that field. `candidates?` = the number of candidates taken from the report; `—` = the report is refused. `error?` = the refusal's text; `—` = none.

## RETRO-FINDINGS-IDENTITY

⚖ A [finding](glossary.md#finding)'s id is `rf-` + the first 16 hex characters of the sha256 of the
JSON array `["<mechanism>", "<surface>"]` — each string first stripped of the whitespace around it,
lower-cased, and with every run of whitespace inside it made one space; the array written with `", "`
between its two strings and every non-ASCII character escaped (`\uXXXX`), then UTF-8 encoded — never an
issue number. The same
mechanism and surface from another cell or a later run add an **occurrence** (model, report sha256,
summary, evidence) to the existing finding instead of a new finding; re-running the same reports adds
nothing (an occurrence equal to one the finding already holds is not added again); a finding nobody
held before starts with its first candidate's fields and the run's time as `first_seen_at`, which it
keeps on every later run; `related_work` accumulates as a set, held in ascending order. Occurrence
history survives every later disposition: a finding that holds a `decision` and a `reconciliation`
gets a new occurrence as any other does, and keeps both fields as they were. ⚖
Semantic duplicates in different words are not merged by the code; cross-review catches them.

⚖ **World: [reports](worlds/README.md)** — every row of this first table runs on the world's recorded report, which holds one `retro-findings-json` block of six candidates with six (`mechanism`, `surface`) pairs that stay different once stripped, lower-cased and with every run of whitespace made one space, every `mechanism` lower-case ASCII; its first candidate has `mechanism` `specs-review-expanding-scope-exhausts-round-bound` and `surface` `specs reviewer rubric (ADR-155)`. In `cells`, `opus` is that report as it is, reported by the model `opus`; `goose` is that report with ONE change — in every candidate, `mechanism` is upper-cased and gets one space before it and one after it, and every space of `surface` becomes two — reported by the model `goose` under the sha256 of the changed text. `previous` lists the cells already added, in order, to the finding state the row starts from; `none` is a first run; `cells` lists the cells the row adds to that state, in order. These rows all run at the same time. `findings?` is the number of findings the returned state holds; `occurrences?` is the number of occurrences each finding holds (`N on each`: every finding holds N); `first_candidate_id?` is the id of the finding that holds the report's first candidate; `state_changed?` says whether the returned state differs from `previous`.

| description | world | previous | cells | findings? | occurrences? | first_candidate_id? | state_changed? |
|---|---|---|---|---|---|---|---|
| a first report | reports | none | `opus` | 6 | 1 on each | `rf-cade61c43dd88076` | yes |
| ⚖ two cells, one mechanism | reports | `opus` | `goose` | 6 | 2 on each | `rf-cade61c43dd88076` | yes |
| a re-run is idempotent | reports | `opus`, `goose` | `opus`, `goose` | 6 | 2 on each | `rf-cade61c43dd88076` | no |

#### What does a finding keep?

| description | world | held | decision | mechanism | related_work | id? | first_seen_at? | occurrences? | related_work? | decision? |
|---|---|---|---|---|---|---|---|---|---|---|
| a non-ASCII pair is escaped before it is hashed | — | no | — | `Résumé  Lost` | — | `rf-0613343209eacec8` | 2026-11-23T05:00:00Z | 1 | — | — |
| a later run keeps the first time and adds an occurrence | — | yes | — | `résumé lost` | — | `rf-0613343209eacec8` | 2026-11-16T05:00:00Z | 2 | `o/r#2` | — |
| related work is a set in ascending order | — | yes | — | `résumé lost` | `o/r#2`, `o/r#1` | `rf-0613343209eacec8` | 2026-11-16T05:00:00Z | 2 | `o/r#1`, `o/r#2` | — |
| a decided finding keeps its history and its decision | — | yes | verified | `résumé lost` | — | `rf-0613343209eacec8` | 2026-11-16T05:00:00Z | 2 | `o/r#2` | verified |

Legend: every row adds one report of the model `goose`, which holds one candidate, at `2026-11-23T05:00:00Z`; `—` in `world` = the row runs in no world. The candidate has the row's `mechanism`, the `surface` `cell`, the `summary` `x`, one evidence URL and the row's `related_work`; `—` in `related_work` = it holds none. `held`: `no` = no previous state; `yes` = the previous state holds one finding, the one that a report of the model `opus` gave at `2026-11-16T05:00:00Z` with the `mechanism` `Résumé  Lost`, the same `surface`, `summary` and evidence and the `related_work` `o/r#2`. `decision`: `verified` = that finding also holds a `decision` and a `reconciliation`, each with the `disposition` `verified`; `—` = it holds neither. `o/r#<n>` = `https://github.com/o/r/issues/<n>`. The expected cells are the one finding the returned state holds: its `id`, its `first_seen_at`, the number of its `occurrences`, its `related_work` in order (`—` = the empty list), and in `decision?` the `disposition` that its `decision` and its `reconciliation` both hold (`—` = it holds neither field).

## RETRO-FINDINGS-RECONCILE

Each finding's disposition is derived, never declared by a report: from the seat's [decision](glossary.md#decision) (if any) and live GETs of every related, matched and canonical URL. A read has errored when it gives no answer, or an answer other than status 200 with a `state` of `open` or `closed`. The table of dispositions is the glossary's ([finding](glossary.md#finding)). ⚖ The disposition is the first of these that holds, in this order (the alternative not taken: an open matched item before a merged one). (1) The decision's disposition is `verified` or `disproved` and the decision gives evidence: that disposition. (2) A read of `matched_work` errored: `insufficient_evidence` ("do not queue duplicate work"). (3) The decision names `matched_work` and gives evidence: `implemented_unverified` when a matched item holds a `merged_at` (a merged matched PR is not verified), else `covered_by_existing_work` when a matched item reads `open`, else `insufficient_evidence` (a closed issue without a merge proves nothing). (4) The decision's disposition is `new_work_needed` and the decision gives evidence: `insufficient_evidence` when a related PR merged after the decision was accepted (that sends the decision back for a substance recheck), else `new_work_needed`. (5) Otherwise `insufficient_evidence`, the default. Mere references never establish coverage: only `matched_work` with evidence does. A finding is `queue_prepared` exactly when its disposition is `new_work_needed`, the decision is accepted (it holds `accepted_by` and `accepted_at`), names a canonical issue and gives evidence, the canonical issue reads `open` and no read errored. A decision is refused, and nothing is derived, when its `evidence` holds a value that is not an `https://` URL (`decision evidence must be URLs`), when its `matched_work` holds a value that is not a canonical GitHub issue or pull-request URL (`matched_work must contain canonical GitHub references`), or when its `canonical_issue` is not a GitHub issue URL (`canonical_issue must be a GitHub issue URL`). A decision that is not an object is refused the same way (`decision must be an object`).

A related PR merged after the decision was accepted when its `merged_at` is a later instant than the decision's `accepted_at`; a merge at the same instant is not later.

⚖ A decision with no `accepted_at` is held by any merged related PR (the option not taken: it is held by none, since there is no time to compare; the merged work would then be queued again without a look).

⚖ The two times are compared as instants, whatever UTC offset each is written with (the option not taken: their texts are compared, as the old member does. `2026-11-15T22:00:00+02:00` is 20:00 UTC, but as a text it stands after a merge at 20:28 UTC, so work that was already merged would be queued again).

⚖ An `accepted_at` that names no instant, because it is no ISO 8601 date and time or carries no UTC offset, holds the decision back as a missing one does: any merged related PR does (the options not taken: a time without an offset is read as UTC, which can place the acceptance hours too late; the decision is refused, which would stop the daily run of the whole series for one field). Such a decision still counts as accepted: it holds an `accepted_at`.

**World: [github-refs](worlds/README.md)** — every row reconciles ONE finding against at most ONE decision. `related` lists the finding's `related_work`, `matched` the decision's `matched_work` and `canonical` the decision's `canonical_issue`, each by the name of a world entry: the reference is the GitHub URL of the issue or pull request the entry's request reads, and the read of that URL answers what the entry holds (`missing`: status 404; `down`: no answer). `—` = none. `requested` is the decision's `disposition`; `—` = the decision names none; `(no object)` = the decision is the JSON text `"verified"`, which has no fields, and the row's other cells for it are `—`. `evidence`: `yes` = the decision's `evidence` holds one `https://` URL, `no` = it holds none. `accepted_at` is the decision's `accepted_at`, with `accepted_by` set beside it; `—` = the decision holds neither. A value in backticks in `matched` or `evidence` is the one value that field holds, as written. A row whose `matched`, `canonical`, `requested`, `evidence` and `accepted_at` cells are all `—` has no decision. `—` in `disposition?` and `queue_prepared?` = the decision is refused and nothing is derived; `error?` is the refusal's text, `—` = none.

| description | world | related | matched | canonical | requested | evidence | accepted_at | disposition? | queue_prepared? | error? |
|---|---|---|---|---|---|---|---|---|---|---|
| no decision | github-refs | pr-merged | — | — | — | — | — | insufficient_evidence | no | — |
| ⚖ a matched merged PR is not proof | github-refs | — | pr-merged | — | — | yes | — | implemented_unverified | no | — |
| a closed issue does not prove a fix | github-refs | — | issue-closed | — | — | yes | — | insufficient_evidence | no | — |
| open matched work covers it | github-refs | — | issue-open | — | — | yes | — | covered_by_existing_work | no | — |
| ⚖ a merged match outranks an open one | github-refs | — | pr-merged, issue-open | — | — | yes | — | implemented_unverified | no | — |
| matched work without evidence covers nothing | github-refs | — | issue-open | — | — | no | — | insufficient_evidence | no | — |
| matched work that answers 404 | github-refs | — | missing | — | — | yes | — | insufficient_evidence | no | — |
| matched work with no answer | github-refs | — | down | — | — | yes | — | insufficient_evidence | no | — |
| verified needs its own evidence | github-refs | — | — | — | verified | no | — | insufficient_evidence | no | — |
| a verified decision with evidence | github-refs | — | — | — | verified | yes | — | verified | no | — |
| an accepted decision with an open canonical issue is prepared | github-refs | — | — | issue-open | new_work_needed | yes | 2026-11-16T00:00:00Z | new_work_needed | yes | — |
| ⚖ a related PR merged after acceptance holds the queue | github-refs | pr-merged | — | issue-open | new_work_needed | yes | 2026-11-15T00:00:00Z | insufficient_evidence | no | — |
| a related PR merged before acceptance does not hold it | github-refs | pr-merged | — | issue-open | new_work_needed | yes | 2026-11-16T00:00:00Z | new_work_needed | yes | — |
| an unaccepted decision is not prepared | github-refs | — | — | issue-open | new_work_needed | yes | — | new_work_needed | no | — |
| a closed canonical issue is not prepared | github-refs | — | — | issue-closed | new_work_needed | yes | 2026-11-16T00:00:00Z | new_work_needed | no | — |
| a related read that errors is not prepared | github-refs | missing | — | issue-open | new_work_needed | yes | 2026-11-16T00:00:00Z | new_work_needed | no | — |
| evidence that is not a URL | github-refs | — | — | — | verified | `not-a-url` | — | — | — | `decision evidence must be URLs` |
| matched work that is not a GitHub reference | github-refs | — | `https://example.com/x` | — | — | yes | — | — | — | `matched_work must contain canonical GitHub references` |
| a canonical issue that is a pull request | github-refs | — | — | pr-merged | new_work_needed | yes | — | — | — | `canonical_issue must be a GitHub issue URL` |
| ⚖ an acceptance written with an offset is compared as an instant | github-refs | pr-merged | — | issue-open | new_work_needed | yes | 2026-11-15T22:00:00+02:00 | insufficient_evidence | no | — |
| ⚖ an acceptance after the merge, written with an offset, does not hold it | github-refs | pr-merged | — | issue-open | new_work_needed | yes | 2026-11-15T19:30:00-02:00 | new_work_needed | yes | — |
| a merge at the instant of the acceptance does not hold it | github-refs | pr-merged | — | issue-open | new_work_needed | yes | 2026-11-15T20:28:47Z | new_work_needed | yes | — |
| ⚖ an acceptance without an offset names no instant | github-refs | pr-merged | — | issue-open | new_work_needed | yes | 2026-11-16T00:00:00 | insufficient_evidence | no | — |
| ⚖ an acceptance that is no time names no instant | github-refs | pr-merged | — | issue-open | new_work_needed | yes | yesterday | insufficient_evidence | no | — |
| an acceptance that names no instant holds nothing without a merged PR | github-refs | — | — | issue-open | new_work_needed | yes | yesterday | new_work_needed | yes | — |
| ⚖ a decision with no acceptance time is held by a merged related PR | github-refs | pr-merged | — | issue-open | new_work_needed | yes | — | insufficient_evidence | no | — |
| a disproved decision with evidence | github-refs | — | — | — | disproved | yes | — | disproved | no | — |
| a decision that is no object | github-refs | — | — | — | (no object) | — | — | — | — | `decision must be an object` |

## RETRO-ACCEPT-QUEUE

`accept --decisions <file>` merges the decisions into `_retro/<series>/decisions.json` (every key must name an existing finding; a key that names none is refused with `decision IDs must name existing findings`) and prints the plan: `skip` (not accepted, or not `new_work_needed` and not an open matched issue, or the canonical issue closed), `queue` (an accepted canonical issue), `create-and-queue` (accepted new work: `issue.repo`, `title`, a body whose machine block carries `Touches` and `Base: master`, a `task/*` label, and no `agent/*` or `task/goal` label; accepted new work that carries an `agent/*` or `task/goal` label is refused with `acceptance cannot manufacture Goal or lifecycle labels`, and no plan is printed). A decision is accepted when it holds `accepted_by` and `accepted_at`; a finding with no decision is not accepted, and ⚖ the plan lists it as `skip` (the option not taken: the plan leaves it out); a decision that holds only one of the two is planned `skip` as well. An open matched issue is a canonical issue that the decision also lists in `matched_work`, on a finding whose disposition is `covered_by_existing_work`, while no pull request of that `matched_work` reads `open`; it is planned `queue`. ⚖ While a pull request of the decision's `matched_work` reads `open`, the finding has no open matched issue and is planned `skip` (the option not taken: the canonical issue is queued beside the open pull request). An accepted finding whose disposition is not `new_work_needed` and that has no open matched issue is planned `skip`, and so is one whose canonical issue reads `closed`. ⚖ A finding one of whose reads errored is planned `skip` (the option not taken: the plan is refused, as the old member does, so that one unreadable issue stops the acceptance of every other finding). Accepted new work without `issue.repo`, `title` or `body` is refused with `accepted new work requires issue repo/title/body`, a body whose machine block lacks `Touches` or `Base: master` with `new ordinary work requires machine-block Touches and Base: master`, and labels with no `task/*` label with `new work requires a task/* classification`. Nothing is written without `--apply`, the seat's acceptance act; scheduled reconciliation never calls it (unverified — expected to hold). The refusals for a missing or unfit batch, the refusal of two marked issues and the refusal of the queue write come after the plan is printed (unverified for two marked issues — expected to hold; no row reads the plan beside that refusal). With `--apply`, every mutation re-plans first (unverified — expected to hold; no row); a new issue needs an open `retro-batch:` container (`--batch`) or the finding's `origin_issue`: with neither it is refused with `new findings require a --batch or origin_issue before filing`, and, for a decision that names no `origin_issue`, a `--batch` issue that is not open, or whose title does not start with `retro-batch:`, is refused with `batch must be an open retro-batch container`; both refusals come before the issue is filed. The parent of a new issue is the decision's `origin_issue`, else the `--batch` issue (so the `origin_issue` where both are given). A new issue is found again by its exact body marker `<!-- retro-finding:<id> -->` before it is created: the act looks for the marker in the bodies of the issues of `issue.repo`; when none holds it, the issue is filed, its body the decision's `issue.body`, an empty line and the marker; ⚖ when one holds it, that issue is taken and none is filed (the option not taken: a new issue is filed beside it); when two or more hold it, the act is refused with `duplicate finding issues require disposition`. The URL of the issue, filed or found, is then written to `acceptance-receipts.json` under the finding's id, and the issue is bound as a native sub-issue of its parent unless it is one already. ⚖ An issue found by its marker that reads `closed` still gets its receipt and its bind, and is not queued (the option not taken: it is refused, or a new issue is filed). A held receipt makes a retry idempotent: the finding is neither looked for nor filed again, the receipt's URL is its canonical issue, and ⚖ while that issue reads `open` it is still bound when it is not yet a sub-issue of its parent (the option not taken: a held receipt goes straight to the queue write). A held receipt whose issue reads `closed` is planned `skip`, and nothing is written, the bind included. A held receipt needs its parent as a new issue does: with no `origin_issue` and no `--batch` the act is refused with `new findings require a --batch or origin_issue before filing` although nothing would be filed, and nothing is written. An accepted canonical issue (the decision holds no `issue`) is never bound, whether `--batch` is given or not. The writes for one finding go out in this order: the issue, the receipt, the bind, the labels; nothing is written after a refusal, and the writes sent before it stand. An issue, new or canonical, is queued with `agent-fix` + `agent/queued` exactly when it is open, holds no `agent/*` label and carries `Touches` — an existing lifecycle decision is never overwritten, and ⚖ an open issue that holds no `agent/*` label and carries no `Touches` is refused with `cannot queue issue without Touches` (the option not taken: it is left unqueued without an error). `acceptance.json` records the completion separately: publication is not disposition, disposition is not dispatch.

⚖ **World:** none, [github-refs](worlds/README.md) and [github-lookups](worlds/README.md) — in the first, second, fourth, fifth and sixth tables every input is a cell of the row or a constant its legend names, and `—` in `world` = the row runs in no world (the option not taken: the canonical issue's answer read from the recorded world `github-refs`); a row of the third table runs in the world its `world` cell names. The two tables under a heading of their own, at the end of the section, run in no world: an answer of GitHub that a row needs and no recorded entry holds is a cell of the row.

| description | world | decision | batch | issue_state | touches | apply | action? | labels_written? | error? |
|---|---|---|---|---|---|---|---|---|---|
| ⚖ a finding with no decision cannot queue | — | none | — | — | — | yes | skip | none | — |
| plan only | — | accepted canonical | — | open, no `agent/*` | yes | no | queue | none | — |
| accepted canonical issue queues | — | accepted canonical | — | open, no `agent/*` | yes | yes | queue | `agent-fix`, `agent/queued` | — |
| ⚖ an existing hold is preserved | — | accepted canonical | — | open, `agent/blocked` | yes | yes | queue | none | — |
| ⚖ an issue without Touches is refused | — | accepted canonical | — | open, no `agent/*` | no | yes | queue | none | `cannot queue issue without Touches` |
| a closed batch refuses | — | accepted new work | closed | — | — | yes | create-and-queue | none | `batch must be an open retro-batch container` |
| ⚖ new work cannot be a Goal | — | accepted new work labelled `task/goal` | — | — | — | no | — | none | `acceptance cannot manufacture Goal or lifecycle labels` |

Legend: `none` in `decision`: the seat recorded no decision for the finding, so nothing is accepted. In this table and the next, every finding has an empty `related_work`. In this table no finding holds a receipt, and no issue holds a finding's marker. `accepted canonical`: a decision that is accepted, gives evidence, asks for `new_work_needed` and names a canonical issue. `accepted new work`: a decision that is accepted, gives evidence, asks for `new_work_needed`, names no canonical issue and no `origin_issue`, and whose `issue` holds `repo`, `title`, a body whose machine block carries `Touches` and `Base: master`, and the label `task/build` unless the cell names another. Neither decision names `matched_work`, and the disposition of a finding with either is `new_work_needed`. `batch` is the issue `--batch` names: `closed` = an issue titled `retro-batch: …` that reads `closed`; `—` = `--batch` is not given. `issue_state` is the canonical issue's `state` and labels as its read answers them (`no agent/*`: it holds no label that starts with `agent/`), and `touches` says whether its body carries `Touches` (`yes` or `no`); `—` in `issue_state` or `touches`: there is no canonical issue. `apply` says whether `--apply` is given. `—` in `action?`: no plan is printed; in `error?`: none. `none` in `labels_written?`: no label is written.

⚖ With `--apply` the act on one finding takes from GitHub only what its reads answer — what an issue reads, which issues hold the marker, whether the issue is a sub-issue of its parent and the `id` of an issue it binds — and, of what a write answers, only its status and the URL of the issue it files (the option not taken: the act's writes run against a world of GitHub's answers, written by hand against GitHub's published schema — a write's answer can be recorded only by writing to a public repo). Each read is one GitHub GET and each write one GitHub POST (both below).

| description | world | decision | batch | receipt | marked | bound | issue_state | touches | writes? | parent? | error? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| new work is filed, bound and queued | — | accepted new work | open | none | 0 | — | — | — | create, receipt, bind, labels | batch | — |
| ⚖ an issue found by its marker is not filed again | — | accepted new work | open | none | 1 | no | open, no `agent/*` | yes | receipt, bind, labels | batch | — |
| ⚖ a held receipt still binds | — | accepted new work | open | held | 1 | no | open, no `agent/*` | yes | bind, labels | batch | — |
| a finished act run again writes nothing | — | accepted new work | open | held | 1 | yes | open, `agent/queued` | yes | none | — | — |
| two marked issues are refused | — | accepted new work | open | none | 2 | no | open, no `agent/*` | yes | none | — | `duplicate finding issues require disposition` |
| new work with no parent is refused before filing | — | accepted new work | — | none | 0 | — | — | — | none | — | `new findings require a --batch or origin_issue before filing` |
| a batch with another title refuses | — | accepted new work | open, titled `sprint 12` | none | 0 | — | — | — | none | — | `batch must be an open retro-batch container` |
| an origin issue is the parent | — | accepted new work with an `origin_issue` | — | none | 0 | — | — | — | create, receipt, bind, labels | origin | — |
| an accepted canonical issue is queued and not bound | — | accepted canonical | — | none | 0 | no | open, no `agent/*` | yes | labels | — | — |
| ⚖ a marked issue that is closed is bound and not queued | — | accepted new work | open | none | 1 | no | closed, no `agent/*` | yes | receipt, bind | batch | — |
| a held receipt whose issue is closed writes nothing | — | accepted new work | open | held | 1 | no | closed, no `agent/*` | yes | none | — | — |
| ⚖ a held receipt with no parent is refused | — | accepted new work | — | held | 1 | no | open, no `agent/*` | yes | none | — | `new findings require a --batch or origin_issue before filing` |
| a finding with a held receipt is not looked for | — | accepted new work | open | held | 2 | no | open, no `agent/*` | yes | bind, labels | batch | — |
| an origin issue goes before the batch | — | accepted new work with an `origin_issue` | open | none | 0 | — | — | — | create, receipt, bind, labels | origin | — |
| an accepted canonical issue is not bound under a batch | — | accepted canonical | open | none | 0 | no | open, no `agent/*` | yes | labels | — | — |
| the writes before a refusal of the queue write stand | — | accepted new work | open | none | 1 | no | open, no `agent/*` | no | receipt, bind | batch | `cannot queue issue without Touches` |

Legend: every row of this table runs the act with `--apply` on one finding. `accepted canonical` and `accepted new work` are the decisions of the legend above; a `decision` cell that ends in "with an `origin_issue`": that decision, which also names an `origin_issue`. `batch` is the issue `--batch` names: `open` = an issue titled `retro-batch: …` that reads `open`; `open, titled` and a title = an issue of that title that reads `open`; `—` = `--batch` is not given. `receipt`: `held` = `acceptance-receipts.json` holds, under the finding's id, the URL of the existing issue; `none` = it holds nothing under that id. `marked` is the number of issues of `issue.repo` whose body holds the finding's marker. The existing issue is the canonical issue of an `accepted canonical` decision, else the issue that holds the marker (with `2` there are two, both read alike, and a held receipt holds the URL of the first). `issue_state` and `touches` are the existing issue's `state`, labels and `Touches`, written as in the legend above, and `bound` says whether it is a sub-issue of the parent already (`yes` or `no`; an `accepted canonical` row has no parent, and `no` there = the issue is a sub-issue of no issue); `—` in `bound`, `issue_state` or `touches`: no such issue exists before the act. An issue the act files reads `open` and holds the labels and the body it was filed with. `writes?` lists the writes the act sends, in order: `create` = the issue is filed, `receipt` = its URL is written to `acceptance-receipts.json`, `bind` = it is bound as a sub-issue, `labels` = `agent-fix` + `agent/queued` are added to it; `none` = no write is sent. `parent?` is the issue the bind names as the parent: `batch` = the `--batch` issue, `origin` = the decision's `origin_issue`; `—` = no bind is sent. `error?` is the refusal's text; `—` = none.

The act's three reads are GitHub GETs, each sent once and taken whole. To read an issue or a pull request is `GET /repos/<repo>/issues/<n>` or `GET /repos/<repo>/pulls/<n>` of its URL, with no query: the read errors as the reads of [RETRO-FINDINGS-RECONCILE](#retro-findings-reconcile) do (`no answer`, `status <n>`, and `no state` for an answer that is not JSON, no object, or holds no `state` of `open` or `closed`), and otherwise answers the `state` and the `merged_at` its answer holds, and with them the `updated_at`, the label names, the `title` and the `body` (`""` for a null body) it holds. ⚖ To look for a finding's marker in `issue.repo` is one issue search, `GET /search/issues` with `q` = `repo:<issue.repo> is:issue in:body "retro-finding:<id>"` and `per_page` = `100`, and the issues that hold the marker are the items of its answer whose `body` holds the marker itself, each by its `html_url`, in the order of the answer (the option not taken: every issue of the repo read, `state=all`, all pages, as the old member does — a cost no world can hold; a search answers every issue whose body matches the words of the phrase, so an item can match and not hold the marker). The sub-issues of a parent issue are `GET /repos/<repo>/issues/<n>/sub_issues` with `per_page` = `100`, each by its `html_url`, in the order of the answer. ⚖ A list read (the marker look or the sub-issues) is unread when it gives no answer or a status other than 200 — a parent that answers 404 included (the option not taken: a missing parent read as one with no sub-issues). An unread list raises out of the act: the act gives no answer, the writes it sent before stand, and none is sent after (the option not taken: a refusal with its own error text; unverified — expected to hold; no row). A search answer whose `incomplete_results` is not `false` or whose `total_count` is not the number of its `items`, a sub-issues answer that lists 100 issues or more, and a parent that is not an issue URL (no GET is sent) are unread as well: no second page is read (⚖ the option not taken: the next page is read until one is short; no parent of the retro is near 100 sub-issues, and a list read in two answers can miss an issue that moved between them).

| description | world | read | entry | status | answer? |
|---|---|---|---|---|---|
| an open issue answers its state | github-refs | read | issue-open | 200 | open |
| a merged pull request answers its merge | github-refs | read | pr-merged | 200 | closed, merged `2026-11-15T20:28:47Z` |
| a read that answers 404 errors | github-refs | read | missing | 404 | error: `status 404` |
| a read with no answer errors | github-refs | read | down | none | error: `no answer` |
| ⚖ the marker look keeps only the issues whose body holds the marker | github-lookups | marked | marked-one | 200 | #4521 |
| no issue holds the marker | github-lookups | marked | marked-none | 200 | none |
| a marker look with no answer is unread | github-lookups | marked | marked-down | none | unread |
| the sub-issues of a parent | github-lookups | children | children-some | 200 | #3385, #3386, #3387, #3388, #3431 |
| a parent with no sub-issues | github-lookups | children | children-none | 200 | none |
| ⚖ a parent that answers 404 is unread | github-lookups | children | children-missing | 404 | unread |
| sub-issues with no answer are unread | github-lookups | children | children-down | none | unread |

Legend: every row of this table makes one read of the act's port, the one `read` names: `read` = read an issue or a pull request, `marked` = look for a finding's marker, `children` = the sub-issues of a parent. `entry` names the entry of the row's world that answers the read, `status` = the HTTP status the row's entry answers, `none` = no answer, and the read's argument is what that entry's request reads: for `read` the URL of the issue or pull request its `path` names, for `children` the URL of the parent issue its `path` names, for `marked` the repo `teststuffstash/homelab` and the marker of the finding id its `q` names. The read sends exactly the GET of the entry's `request` (`method`, `path`, `query`) and nothing else. `answer?` for `read`: the `state` it answers, then `merged` and the `merged_at` when that is set, or `error:` and the error's text (no cell names the other fields a read answers); for `marked` and `children`: the issues taken, in order, each `#<n>` = `https://github.com/teststuffstash/homelab/issues/<n>`, `none` = no issue; `unread` = the read raises.

The act's three GitHub writes are POSTs with a JSON payload, each sent once. To file an issue is `POST /repos/<repo>/issues` with `title`, `body` and `labels`, and the URL of the issue filed is the `html_url` of the answer. ⚖ To bind an issue under a parent is first one read of the issue, `GET /repos/<repo>/issues/<n>` of its URL with no query, for the `id` its answer holds, and then `POST /repos/<parent repo>/issues/<parent n>/sub_issues` with `sub_issue_id` = that `id` (the option not taken: the bind is given an `id` the act read earlier; GitHub's sub-issue write names the sub-issue by its `id`, not by its number — a bind sent so answered 201 on the wire, 2026-12-20, #4693 under #3730). That read belongs to the bind: it is none of the act's three reads above, and only the `id` is taken from it. To add labels to an issue is `POST /repos/<repo>/issues/<n>/labels` with `labels`. ⚖ A write is sent when its answer's status is from 200 to 299, and unsent with no answer or any other status (the option not taken: only the one status GitHub documents for the call counts, 201 for a filing and a bind, 200 for labels — each read on the wire 2026-12-20, on the filing, the bind and the queue labels of #4693; so another 2xx status is sent as well). ⚖ A filing is unsent as well when its answer is not a JSON object whose `html_url` is the URL of an issue of `<repo>`, the repo spelled exactly as the filing gave it (the option not taken: whatever `html_url` the answer holds is taken as the issue's URL). ⚖ An issue whose `id` read gives no answer, a status other than 200 or no integer `id` is unread, and no bind is sent (the option not taken: the bind is skipped and the act goes on to the queue write). An unsent write and an unread `id` raise out of the act as an unread list does: the act gives no answer, the writes it sent before stand, and none is sent after (unverified — expected to hold; no row). A filing with no answer may have filed the issue all the same: the next run's marker look finds it (unverified — expected to hold; no row). So may a filing whose answer's `html_url` spells the repo in another case than the filing gave it, or under the repo's new name after a rename: it is unsent, no receipt is written, and the next run's marker look finds the issue (unverified for that look — expected to hold for another case; for a renamed repo expected only once the decision names the new repo; no row). A bind or a label write whose issue or parent is not an issue URL, and a filing whose repo is not `<owner>/<name>`, are unsent and send no request (unverified for a filing — expected to hold; no row).

| description | world | write | issue | parent | labels | id_read | answer | requests? | result? |
|---|---|---|---|---|---|---|---|---|---|
| a new issue is filed | — | create | — | — | `task/build` | — | 201, `html_url` `https://github.com/o/r/issues/3` | `POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}` | `https://github.com/o/r/issues/3` |
| ⚖ a filing whose answer names no issue of the repo is unsent | — | create | — | — | `task/build` | — | 201, `html_url` `https://github.com/o/other/issues/3` | `POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}` | unsent |
| a filing GitHub refuses is unsent | — | create | — | — | `task/build` | — | 422 | `POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}` | unsent |
| a filing with no answer is unsent | — | create | — | — | `task/build` | — | none | `POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}` | unsent |
| ⚖ an issue is bound under its parent by its id | — | bind | `o/r#2` | `o/r#9` | — | 200, `id` 77 | 201 | `GET /repos/o/r/issues/2`, `POST /repos/o/r/issues/9/sub_issues {"sub_issue_id": 77}` | sent |
| a parent in another repo is bound through that repo | — | bind | `o/r#2` | `p/q#9` | — | 200, `id` 77 | 201 | `GET /repos/o/r/issues/2`, `POST /repos/p/q/issues/9/sub_issues {"sub_issue_id": 77}` | sent |
| ⚖ an issue whose id read answers 404 is not bound | — | bind | `o/r#2` | `o/r#9` | — | 404 | — | `GET /repos/o/r/issues/2` | unread |
| a bind GitHub refuses is unsent | — | bind | `o/r#2` | `o/r#9` | — | 200, `id` 77 | 422 | `GET /repos/o/r/issues/2`, `POST /repos/o/r/issues/9/sub_issues {"sub_issue_id": 77}` | unsent |
| the queue labels are added | — | label | `o/r#2` | — | `agent-fix`, `agent/queued` | — | 200 | `POST /repos/o/r/issues/2/labels {"labels": ["agent-fix", "agent/queued"]}` | sent |
| a label write with no answer is unsent | — | label | `o/r#2` | — | `agent-fix`, `agent/queued` | — | none | `POST /repos/o/r/issues/2/labels {"labels": ["agent-fix", "agent/queued"]}` | unsent |
| ⚖ a label write answered with another 2xx status is sent | — | label | `o/r#2` | — | `agent-fix`, `agent/queued` | — | 202 | `POST /repos/o/r/issues/2/labels {"labels": ["agent-fix", "agent/queued"]}` | sent |
| a filing whose answer holds no URL is unsent | — | create | — | — | `task/build` | — | 201 | `POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}` | unsent |
| a filing whose answer is not JSON is unsent | — | create | — | — | `task/build` | — | 201, not JSON | `POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}` | unsent |
| ⚖ a filing whose answer spells the repo in another case is unsent | — | create | — | — | `task/build` | — | 201, `html_url` `https://github.com/O/R/issues/3` | `POST /repos/o/r/issues {"title": "a finding", "body": "text", "labels": ["task/build"]}` | unsent |
| an issue whose id read has no answer is not bound | — | bind | `o/r#2` | `o/r#9` | — | none | — | `GET /repos/o/r/issues/2` | unread |
| an issue whose id is a text is not bound | — | bind | `o/r#2` | `o/r#9` | — | 200, `id` "77" | — | `GET /repos/o/r/issues/2` | unread |
| an issue whose answer holds no id is not bound | — | bind | `o/r#2` | `o/r#9` | — | 200 | — | `GET /repos/o/r/issues/2` | unread |
| a pull request is not bound | — | bind | `o/r!2` | `o/r#9` | — | — | — | none | unsent |
| a parent that is a pull request binds nothing | — | bind | `o/r#2` | `o/r!9` | — | — | — | none | unsent |
| a pull request is not labelled | — | label | `o/r!2` | — | `agent-fix`, `agent/queued` | — | — | none | unsent |

Legend: every row of this table makes one write of the act's port, the one `write` names: `create` = file an issue, `bind` = bind an issue under a parent, `label` = add labels to an issue. `<repo>#<n>` in `issue` and `parent` = `https://github.com/<repo>/issues/<n>`, and `<repo>!<n>` = `https://github.com/<repo>/pull/<n>`; `—` in `issue`: the write is a filing, in the repo `o/r`, of an issue titled `a finding` with the body `text`; `—` in `parent`: the write is not a bind. `labels` are the labels the write is given, in order; `—` = it is given none (a bind). `id_read` is what the read of the issue's `id` answers: its status and, after it, the `id` the answer holds (a status alone = the answer is an object with no `id`); `none` = no answer; `—` = the write reads no `id`. `answer` is what the POST answers: its status and, after it, the `html_url` the answer holds; a status alone = an answer of that status that is an object with no `html_url`; `not JSON` = its text is `not json`; `none` = no answer; `—` = no POST is sent. `requests?` lists every request the write sends, in order, each its method and path and, for a POST, its JSON payload; a GET is sent with no query; `none` = it sends none. `result?`: for a filing that is sent, the URL it returns; `sent` = the bind or the label write returns; `unsent` = the write raises because a POST was not sent, or could not be, or gave no usable answer; `unread` = the write raises because the `id` was not read.

One run of `accept` plans every finding of the series and, with `--apply`, runs the act on each, over the series' store. The run is given the store as the act is given its port, and reads three keys of it before anything else, each once (unverified for when and how often a key is read — expected to hold; no row reads the store's reads): `<series>/findings.json` (the finding state), `<series>/decisions.json` and `<series>/acceptance-receipts.json`; a key the store does not hold reads as no finding, no decision and no receipt ([RETRO-STORE-READ](pipeline.md#retro-store-read)). ⚖ So a series with no finding state holds no finding, and every decision is refused with `decision IDs must name existing findings` (the option not taken: a refusal with a text of its own, `reconcile published reports before accepting findings`, as the old member gives). The decisions of a run are the stored ones and the ones `--decisions` gives; ⚖ a given decision replaces the stored decision of the same finding whole (the option not taken: its fields are laid over the stored decision's). A key of those decisions that names no finding of the state is refused before the plan, and no plan is printed. A decision whose finding holds a receipt carries the receipt's URL as its `canonical_issue`, in the plan and in every write of `decisions.json`. The plan lists every finding of the state once, in the state's order. Without `--apply` the run ends with the plan. With `--apply` it goes on, in this order. ⚖ When the plan holds a `create-and-queue` whose decision names no `origin_issue` and `--batch` is not given, the run is refused with `new findings require a --batch or origin_issue before filing` before any write (the option not taken: the findings before that one are acted on first, and the act refuses when it reaches it). A finding that holds a receipt is not planned `create-and-queue`, so this refusal does not reach it: with no `origin_issue` and no `--batch` its act is refused with the same text after the first write of `decisions.json`, and that write stands. The decisions are written to `<series>/decisions.json`. The act runs on each finding in the plan's order; an act that files or finds an issue writes its receipt to `<series>/acceptance-receipts.json`, and the act on a canonical issue writes none. ⚖ The run stops at the first finding whose act is refused: that refusal is the run's, no finding after it is acted on, and neither `decisions.json` nor `acceptance.json` is written after it (the option not taken: the run goes on to the next finding and gives every refusal). ⚖ When no act was refused, `decisions.json` is written again, so the decision of a finding whose issue the run filed holds that issue (the option not taken: `decisions.json` is written once, and the filed issue's URL is kept in the receipts only). `<series>/acceptance.json` is written last: the run's time as `checked_at`, the plan as `actions` and the receipts as `receipts` (unverified for the three fields — expected to hold; no cell reads them). A decision that [RETRO-FINDINGS-RECONCILE](#retro-findings-reconcile) refuses is refused by the run with that refusal's text, and no plan is printed. A read of the store that fails, an unread list and an unsent write raise out of the run: it gives no answer, the writes it sent before stand, and none is sent after (unverified — expected to hold; no row).

| description | world | state | stored | given | batch | issues | apply | plan? | writes? | decisions? | error? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| plan only writes nothing | — | a, b | — | a canonical | — | — | no | a queue, b skip | none | — | — |
| an accepted canonical issue is queued and the run recorded | — | a, b | — | a canonical | — | — | yes | a queue, b skip | decisions, a labels, decisions, acceptance | a → `o/r#2` | — |
| a stored decision is planned beside the given one | — | a, b | b canonical | a canonical | — | — | yes | a queue, b queue | decisions, a labels, b labels, decisions, acceptance | a → `o/r#2`, b → `o/r#4` | — |
| ⚖ a given decision replaces the stored one whole | — | a, b | a canonical | a unaccepted | — | — | yes | a skip, b skip | decisions, decisions, acceptance | a | — |
| a decision that names no finding is refused | — | a, b | — | c canonical | — | — | yes | — | none | — | `decision IDs must name existing findings` |
| ⚖ a series with no finding state refuses every decision | — | none | — | a canonical | — | — | yes | — | none | — | `decision IDs must name existing findings` |
| ⚖ new work with no parent refuses the run before any write | — | a, b | — | a canonical, b new work | — | — | yes | a queue, b create-and-queue | none | — | `new findings require a --batch or origin_issue before filing` |
| ⚖ a refused finding stops the run | — | a, b | — | a canonical, b canonical | — | a without Touches | yes | a queue, b queue | decisions | a → `o/r#2`, b → `o/r#4` | `cannot queue issue without Touches` |
| the writes sent before a refusal stand | — | a, b | — | a canonical, b canonical | — | b without Touches | yes | a queue, b queue | decisions, a labels | a → `o/r#2`, b → `o/r#4` | `cannot queue issue without Touches` |
| ⚖ new work is filed and its issue is written into the decisions | — | a, b | — | b new work | open | — | yes | a skip, b create-and-queue | decisions, b create, b receipt, b bind, b labels, decisions, acceptance | b → `o/r#3` | — |
| a held receipt gives its finding a canonical issue | — | a, b | b new work, receipt b | a canonical | open | — | yes | a queue, b queue | decisions, a labels, b bind, b labels, decisions, acceptance | a → `o/r#2`, b → `o/r#4` | — |
| ⚖ a held receipt with no parent stops the run at its act | — | a, b | receipt b | b new work | — | — | yes | a skip, b queue | decisions | b → `o/r#4` | `new findings require a --batch or origin_issue before filing` |
| a stored decision that names no finding is refused | — | a, b | c canonical | a canonical | — | — | yes | — | none | — | `decision IDs must name existing findings` |
| a decision the reconciliation refuses is refused | — | a, b | — | a canonical, b no URL | — | — | yes | — | none | — | `decision evidence must be URLs` |

Legend: every row of this table is one run of `accept` on one series. `state`: `a, b` = `findings.json` holds two findings, `a` and `b`, in that order, each with an empty `related_work`; `none` = the store holds no `findings.json`. `stored` lists the decisions `decisions.json` holds before the run and `given` the ones `--decisions` gives, each as the finding it is keyed by and then its kind; `receipt b` in `stored` = the store holds an `acceptance-receipts.json` with the one receipt `b` → `o/r#4`. `—` in `stored` = the store holds no `decisions.json`, and so does a `stored` that names a receipt alone. The kinds: `canonical` = the `accepted canonical` decision of the first legend, whose canonical issue is `o/r#2` for `a`, `o/r#4` for `b` and `o/r#6` for `c`; `new work` = the `accepted new work` decision of the first legend, its `issue.repo` `o/r`; `unaccepted` = a decision that asks for `new_work_needed`, gives evidence, and holds no `accepted_by`, no `accepted_at`, no canonical issue and no `issue`; `no URL` = the `canonical` decision, its evidence being the one text `not-a-url`. `c` is a finding the state does not hold. `<repo>#<n>` = `https://github.com/<repo>/issues/<n>`. `batch`: `open` = `--batch` names an issue titled `retro-batch: …` that reads `open` and has no sub-issue; `—` = `--batch` is not given. `issues` says what the canonical issues, and the issue of a receipt, read: `—` = each reads `open`, holds no label that starts with `agent/` and carries `Touches`; `a without Touches` and `b without Touches` = the same, but the canonical issue of that finding carries no `Touches`. Unless `stored` names a receipt the store holds no `acceptance-receipts.json` before the run. In every row no issue of `o/r` holds a finding's marker, and an issue the run files is `o/r#3`, which then reads `open` with the labels and the body it was filed with. `apply` says whether `--apply` is given. `plan?` is the plan, in order: each finding and its action; `—` = no plan is printed. `writes?` lists every write of the run, in order: `decisions` = `decisions.json` is written, `acceptance` = `acceptance.json` is written, and a finding followed by `create`, `receipt`, `bind` or `labels` = that write of the act on that finding, as the second table's legend names it; `none` = nothing is written. `decisions?` is what the run's last write of `decisions.json` holds: each decision's finding, in the order of the findings, and after `→` the `canonical_issue` that decision holds (a finding alone: its decision holds none); `—` = `decisions.json` is not written. `error?` is the refusal's text; `—` = none.

⚖ The command line is `python3 -m retro_island.pipeline accept …`: one command for the pipeline's actions (the `cli` of [`pipeline.schema.json`](pipeline.schema.json)), of which the island holds `accept`, `collect` ([RETRO-COLLECT-RUN](collect.md#retro-collect-run)), `prepare` ([RETRO-BUNDLE-FROZEN](pipeline.md#retro-bundle-frozen)), `publish` ([RETRO-PUBLISH-CHECKPOINT](pipeline.md#retro-publish-checkpoint)) and `reconcile` ([RETRO-RECONCILE-RUN](reconcile.md#retro-reconcile-run)) (the option not taken: a command of its own for each action). `accept` takes `--decisions <file>`, a file that holds one JSON object, the decisions keyed by finding id; `--series` (default `platform`); `--store <directory>`, the local store, and without it the bucket ([RETRO-STORE-READ](pipeline.md#retro-store-read); unverified for the bucket — expected to hold); `--batch <url>`; `--apply`; and `--now` (default: the time of the run, in UTC and in the form of `2026-12-22T05:00:00Z` — whole seconds and `Z`; unverified for the default — expected to hold). `accept` without `--decisions`, and a `--series` that is not `[a-z0-9-]+`, are usage errors: the command ends `2` and reads nothing. The command gives the run its store, GitHub through the reads and the writes above, and the machine-block parser: ⚖ `parse_block` of `agents/issue_body.py` in the checkout that holds the command's module (the repository root above `islands/retro/`), whatever directory the command is started from, the platform's one parser, and the island holds no copy of it (the option not taken: the parser's path given as an argument). It prints the run's plan to stdout as one JSON array, each entry as the plan gives it (`id`, `action` and that action's fields), and prints nothing there when the run gives no plan. A run that gives no refusal ends `0`. ⚖ Everything else that is no usage error ends `1` with one line on stderr, `retro pipeline failed: ` and the failure's text, and no traceback: a refusal, a decisions file that cannot be read or does not hold one JSON object, a store that raises (a key it holds whose text is not JSON included), an unread list, an unsent write, and a body whose machine block the parser refuses (the option not taken: an unread list, an unsent write and a refused block end in a traceback, as in the old member, which catches its own refusals only). ⚖ A refusal leaves the plan on stdout when the run gave one (the option not taken: stdout holds a plan only when the command ends `0`). ⚖ When the run raises — a store that raises, an unread list, an unsent write — no plan is printed, and the writes sent before it stand (the option not taken: the plan is printed before the act runs, as the old member does; the run gives its plan with its answer).

| description | world | state | given | args | github | stdout? | stderr? | exit? | files? |
|---|---|---|---|---|---|---|---|---|---|
| the plan is printed and nothing is written | — | a, b | a canonical | `accept --decisions` | answers | a queue, b skip | — | 0 | none |
| with `--apply` the run is recorded | — | a, b | a canonical | `accept --decisions --apply` | answers | a queue, b skip | — | 0 | decisions, acceptance |
| a refusal before the plan prints no plan | — | a, b | c canonical | `accept --decisions` | answers | — | `decision IDs must name existing findings` | 1 | none |
| ⚖ a refusal after the plan leaves the plan on stdout | — | a, b | a canonical, b new work | `accept --decisions --apply` | answers | a queue, b create-and-queue | `new findings require a --batch or origin_issue before filing` | 1 | none |
| ⚖ an unsent write ends the command without a plan | — | a, b | a canonical | `accept --decisions --apply` | labels answer 500 | — | the failure's text | 1 | decisions |
| ⚖ a finding state that is not JSON ends the command | — | not json | a canonical | `accept --decisions` | answers | — | a store failure | 1 | none |
| a decisions file that is not JSON ends the command | — | a, b | not json | `accept --decisions` | answers | — | the failure's text | 1 | none |
| `accept` without `--decisions` is a usage error | — | a, b | — | `accept` | answers | — | usage | 2 | none |
| a series that is not lower-case is a usage error | — | a, b | a canonical | `accept --series Platform --decisions` | answers | — | usage | 2 | none |
| ⚖ a decisions file that holds no object ends the command | — | a, b | a list | `accept --decisions` | answers | — | the failure's text | 1 | none |
| ⚖ a machine block the parser refuses ends the command | — | a, b | b refused block | `accept --decisions` | answers | — | the failure's text | 1 | none |

Legend: every row of this table is one run of the command, `python3 -m retro_island.pipeline` with the arguments `args` names and, after them, `--store <directory>` and `--now 2026-12-22T05:00:00Z`; `--decisions` in `args` = `--decisions <file>`. `state` is what `<directory>/platform/findings.json` holds before the run: `a, b` as in the legend above; `not json` = the text `not json`. The directory holds no other file before the run. `given` is what `<file>` holds: the decisions, written as in the legend above, and `refused block` = the `new work` decision, the `Touches:` line of its machine block standing there twice; `not json` = the text `not json`; `a list` = the text `[]`; `—` = no file is given. `github` says what GitHub answers: `answers` = the canonical issues read as `—` in `issues` says in the legend above, and every write is answered as sent; `labels answer 500` = the same, but the write that adds labels is answered with the status 500. `stdout?` is the plan the command prints, in order: each finding and its action; `—` = it prints nothing to stdout. `stderr?`: a text in backticks = the one line `retro pipeline failed: ` and that text; `the failure's text` = that line, whatever text follows it; `a store failure` = that line followed by a text that is not `decision IDs must name existing findings` (the refusal this run would give if the finding state read as absent); `usage` = the command's usage message, and no such line; `—` = nothing. `exit?` = the exit code. `files?` lists the files of `<directory>/platform/` the run writes: `decisions` = `decisions.json`, `acceptance` = `acceptance.json`; `none` = it writes none.

#### What does the plan say of one finding?

| description | world | accepted | disposition | matched_work | canonical | related | issue | action? | error? |
|---|---|---|---|---|---|---|---|---|---|
| ⚖ a decision that holds only `accepted_by` is not accepted | — | by only | new_work_needed | — | open | — | — | skip | — |
| ⚖ a decision that holds only `accepted_at` is not accepted | — | at only | new_work_needed | — | open | — | — | skip | — |
| an open matched issue is queued | — | both | covered_by_existing_work | canonical | open | — | — | queue | — |
| ⚖ an open matched pull request holds the canonical issue back | — | both | covered_by_existing_work | canonical, open pull request | open | — | — | skip | — |
| a matched issue that is not the canonical one queues nothing | — | both | covered_by_existing_work | another open issue | open | — | — | skip | — |
| a verified finding is not queued | — | both | verified | — | open | — | — | skip | — |
| a closed canonical issue is not queued | — | both | new_work_needed | — | closed | — | — | skip | — |
| ⚖ a canonical issue that cannot be read is not queued | — | both | new_work_needed | — | errored | — | — | skip | — |
| ⚖ related work that cannot be read holds the finding | — | both | new_work_needed | — | open | errored | — | skip | — |
| new work without a repo is refused | — | both | new_work_needed | — | — | — | without `repo` | — | `accepted new work requires issue repo/title/body` |
| new work without a title is refused | — | both | new_work_needed | — | — | — | without `title` | — | `accepted new work requires issue repo/title/body` |
| new work without a body is refused | — | both | new_work_needed | — | — | — | without `body` | — | `accepted new work requires issue repo/title/body` |
| new work with no `issue` at all is refused | — | both | new_work_needed | — | — | — | — | — | `accepted new work requires issue repo/title/body` |
| new work whose body has no `Touches` is refused | — | both | new_work_needed | — | — | — | body without `Touches` | — | `new ordinary work requires machine-block Touches and Base: master` |
| new work whose body has no `Base` is refused | — | both | new_work_needed | — | — | — | body without `Base` | — | `new ordinary work requires machine-block Touches and Base: master` |
| new work on a Goal's branch is refused | — | both | new_work_needed | — | — | — | body with `Base: goal/1-x` | — | `new ordinary work requires machine-block Touches and Base: master` |
| new work with no `task/*` label is refused | — | both | new_work_needed | — | — | — | labels `area/retro` | — | `new work requires a task/* classification` |
| new work labelled `agent/queued` is refused | — | both | new_work_needed | — | — | — | labels `task/build`, `agent/queued` | — | `acceptance cannot manufacture Goal or lifecycle labels` |

Legend: every row plans one finding with one decision that gives evidence, without `--apply`; `—` in `world` = the row runs in no world. `accepted`: `both` = the decision holds `accepted_by` and `accepted_at`; `by only` and `at only` = it holds the one and not the other. `disposition` = what [RETRO-FINDINGS-RECONCILE](#retro-findings-reconcile) gives for the finding, an input here. `canonical` = what the decision's `canonical_issue` reads: `open`, `closed`, or `errored` = its read errored; `—` = the decision names none. `matched_work` = the decision's: `canonical` = the canonical issue, `open pull request` = a pull request that reads `open`, `another open issue` = an issue that reads `open` and is not the canonical one; `—` = none. `related` = the finding's `related_work`: `errored` = one issue whose read errored; `—` = none. `issue` = the decision's `issue`, that of `accepted new work` in the section's first legend with the change the cell names (`without <field>` = less that field; `body without <key>` and `body with <key>: <value>` = that line of the machine block left out or changed; `labels …` = the labels it holds instead); `—` = the decision holds no `issue`. `action?` = the finding's action in the plan; `—` = no plan is given. `error?` = the refusal's text; `—` = none.

#### Which answers of status 200 does a read take?

| description | world | read | body | answer? |
|---|---|---|---|---|
| a read answers every field the act uses | — | read | `{"state": "open", "merged_at": null, "updated_at": "2026-12-20T00:00:00Z", "labels": [{"name": "agent-fix"}], "title": "a finding", "body": null, "number": 2}` | `{"state": "open", "merged_at": null, "updated_at": "2026-12-20T00:00:00Z", "labels": ["agent-fix"], "title": "a finding", "body": ""}` |
| an answer with no state errors | — | read | `{"title": "a finding"}` | `{"error": "no state"}` |
| an answer with another state errors | — | read | `{"state": "merged"}` | `{"error": "no state"}` |
| an answer that is not JSON errors | — | read | `not json` | `{"error": "no state"}` |
| an answer that is JSON and no object errors | — | read | `[]` | `{"error": "no state"}` |
| a search that did not finish is unread | — | marked | `{"total_count": 0, "incomplete_results": true, "items": []}` | unread |
| a search that counts more than it lists is unread | — | marked | `{"total_count": 101, "incomplete_results": false, "items": []}` | unread |
| a search answer that is not JSON is unread | — | marked | `not json` | unread |
| 99 sub-issues are a whole list | — | children | a list of 99 issues | 99 issues |
| ⚖ 100 sub-issues may not be all | — | children | a list of 100 issues | unread |
| a parent that is a pull request is not asked for | — | children of a pull request | no request | unread |

Legend: every row makes one read of the act's port, and GitHub answers its one GET with the status 200 and the text `body`; `—` in `world` = the row runs in no world. `read` = read the issue `https://github.com/o/r/issues/2`; `marked` = look in `o/r` for the marker of the finding `rf-0000000000000001`; `children` = the sub-issues of `https://github.com/o/r/issues/9`; `children of a pull request` = the same of `https://github.com/o/r/pull/9`. `a list of <n> issues` = a JSON array of the objects `{"html_url": "https://github.com/o/r/issues/<i>"}` for `i` from 1 to `n`; `no request` = the read sends no GET, so there is no answer. `answer?`: for `read`, the object the read gives, compared as JSON; `<n> issues` = the `html_url` of each, in order; `unread` = the read raises.

### Grammar sites outside the shared parser

ADR-122 (3) rules one machine block and one parser; §Interfaces of
[context-and-autonomy.md](../../../docs/spikes/context-and-autonomy.md) counts 15 labels and 11 body
keys carrying five facts. `retro_queue.py` already reads the machine block through
`agents/issue_body.py` (`parse_block`, `get`); what it still reads or writes on its own, counted
2026-11-07: the `task/*` requirement, the `agent/*`/`task/goal` refusal, the `agent/*` hold check, the
`agent-fix` + `agent/queued` write, the `retro-batch:` title test (twice), and the
`<!-- retro-finding:<id> -->` body marker found by scanning every issue of the repo
(`state=all`, all pages) — 7 sites. Unverified — expected: after P3 the labels and the container test
come from the one vocabulary file, and the queue fact from the one machine block.

## RETRO-KPI-BUCKET-A

ADR-103 (3) asks the weekly retro to score the [bucket-A count](glossary.md#bucket-a-count) —
platform-logic failure events in the window — with its trend and one proposed next gate; sustained
non-fall is ADR-103's named trigger to revisit label-carried loop state. The brief
(`docs/agents/retros/BRIEF.md`, "score these FIRST, every run") asks each cell to count it from the
responder ledger and platform-repo issues and report it under `## Platform KPIs`. No code computes
it: neither the activity bundle, the ledger slice, the finding state nor any pushed metric carries
it, so each cell's number is its own estimate and two cells of one run disagree (r7 2 vs 13, r8 1
vs 14, r10 6 vs "could not recompute" — the report headings, 2026-10-05 … 11-02). ⚖ The series did not
stop at 38 on 2026-08-31: the cells kept scoring it every run through r10 (2026-11-02); what stopped
is a single comparable number. Unverified — expected once built: the bundle carries a deterministic
count over the window's platform-repo issues and the responder ledger, the report quotes it, and a
gauge carries it per series.

**World:** none — the row states intent, and `—` in `world` = the row runs in no world.

| description | world | window_events | bucket_a? |
|---|---|---|---|
| ⚖ the count is computed, not estimated | — | the window's platform-repo issues + the responder ledger | one integer in the bundle, quoted by every cell |
