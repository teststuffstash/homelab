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
| [RETRO-ACCEPT-QUEUE](#retro-accept-queue) | `$defs.decision`, `$defs.action` | `decision IDs must name existing findings`, `new findings require a --batch or origin_issue before filing`, `batch must be an open retro-batch container`, `accepted new work requires issue repo/title/body`, `new ordinary work requires machine-block Touches and Base: master`, `new work requires a task/* classification`, `acceptance cannot manufacture Goal or lifecycle labels`, `duplicate finding issues require disposition`, `cannot queue issue without Touches` | 🚧 WIP → #3730 — no evidence pipeline yet (world: none; comparison: `plan` and `apply` of `agents/retro_queue.py`); `⚑ gap (2026-11-07, spike PR #3147 → work #3730)`: queueing writes the labels `agent-fix` + `agent/queued` and reads `agent/*`, `task/*`, `retro-batch:` titles and its own body marker — 7 grammar sites outside the shared parser ([§Grammar sites](#grammar-sites-outside-the-shared-parser)) |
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

A report carries exactly one fenced `retro-findings-json` block (between the brief's `BEGIN-RETRO-FINDINGS` / `END-RETRO-FINDINGS` lines): `{"schema_version": 1, "findings": [...]}`, at most six [candidate findings](glossary.md#candidate-finding), an empty list valid; a report with no such block is refused with `report requires exactly one retro-findings-json block` (unverified for a report with several blocks — expected to be refused the same way; no row). A candidate holds only `mechanism`, `surface`, `summary` (non-empty strings), `evidence` (≥ 1 `https://` URL; an empty list is refused with `finding requires occurrence evidence`) and `related_work` (canonical GitHub issue/PR URLs; any other value is refused with `related_work requires canonical GitHub issue/PR URLs`). ⚖ A candidate cannot carry acceptance, disposition or queue fields — report text never authorizes itself: a candidate that holds a field outside the five is refused with `candidate contains unsupported fields (acceptance belongs in decisions)`. A report that breaks the envelope in another way (a `schema_version` other than 1, or `findings` that is not a list) is refused with `invalid finding envelope` (unverified — expected to hold; no row). A refused report is excluded from the findings and recorded as a report defect ([RETRO-PUBLISH-CHECKPOINT](pipeline.md#retro-publish-checkpoint)).

**World: [reports](worlds/README.md)** — every row runs on the world's recorded report, which holds one `retro-findings-json` block of six candidates, each with exactly the five fields and each valid as this section requires: the row whose `candidate_fields` lists the five field names on the report as it is, each other row with the ONE change its `block` and `candidate_fields` cells name (`1`: the block kept; `0`: the block removed; `—` in `candidate_fields`: no candidate changed; `+ x`: the field `x` added to one candidate; `x v`: the field `x` of one candidate set to `v` — `[]` is the empty list, and one URL is the list holding that URL). `accepted?` says whether the report's candidates are taken: `no` = the report is excluded from the findings. `error?` is the returned error string; `—` is none.

| description | world | block | candidate_fields | accepted? | error? |
|---|---|---|---|---|---|
| a valid candidate | reports | 1 | mechanism, surface, summary, evidence, related_work | yes | — |
| no block | reports | 0 | — | no | `report requires exactly one retro-findings-json block` |
| ⚖ a candidate claiming acceptance | reports | 1 | + `accepted_by` | no | `candidate contains unsupported fields (acceptance belongs in decisions)` |
| no evidence | reports | 1 | evidence `[]` | no | `finding requires occurrence evidence` |
| a non-canonical related ref | reports | 1 | related_work `https://example.com/x` | no | `related_work requires canonical GitHub issue/PR URLs` |

## RETRO-FINDINGS-IDENTITY

⚖ A [finding](glossary.md#finding)'s id is `rf-` + the first 16 hex characters of the sha256 of the
JSON array `["<mechanism>", "<surface>"]` — each string first stripped of the whitespace around it,
lower-cased, and with every run of whitespace inside it made one space; the array written with `", "`
between its two strings and every non-ASCII character escaped (`\uXXXX`), then UTF-8 encoded
(unverified for a non-ASCII pair — expected to hold; the recorded report's pairs are ASCII) — never an
issue number. The same
mechanism and surface from another cell or a later run add an **occurrence** (model, report sha256,
summary, evidence) to the existing finding instead of a new finding; re-running the same reports adds
nothing (an occurrence equal to one the finding already holds is not added again); a finding nobody
held before starts with its first candidate's fields and the run's time as `first_seen_at` (unverified
— expected to keep that time on every later run; every row runs at one time); `related_work`
accumulates as a set (unverified — expected to hold; no row reads it). Occurrence history survives
every later disposition (unverified — expected to hold once RETRO-FINDINGS-RECONCILE is built). ⚖
Semantic duplicates in different words are not merged by the code; cross-review catches them.

⚖ **World: [reports](worlds/README.md)** — every row runs on the world's recorded report, which holds one `retro-findings-json` block of six candidates with six different (`mechanism`, `surface`) pairs; its first candidate has `mechanism` `specs-review-expanding-scope-exhausts-round-bound` and `surface` `specs reviewer rubric (ADR-155)`. In `cells`, `opus` is that report as it is, reported by the model `opus`; `goose` is that report with ONE change — in every candidate, `mechanism` is upper-cased and gets one space before it and one after it, and every space of `surface` becomes two — reported by the model `goose` under the sha256 of the changed text. `previous` lists the cells already added, in order, to the finding state the row starts from; `none` is a first run; `cells` lists the cells the row adds to that state, in order. Every row runs at the same time. `findings?` is the number of findings the returned state holds; `occurrences?` is the number of occurrences each finding holds (`N on each`: every finding holds N); `first_candidate_id?` is the id of the finding that holds the report's first candidate; `state_changed?` says whether the returned state differs from `previous`.

| description | world | previous | cells | findings? | occurrences? | first_candidate_id? | state_changed? |
|---|---|---|---|---|---|---|---|
| a first report | reports | none | `opus` | 6 | 1 on each | `rf-cade61c43dd88076` | yes |
| ⚖ two cells, one mechanism | reports | `opus` | `goose` | 6 | 2 on each | `rf-cade61c43dd88076` | yes |
| a re-run is idempotent | reports | `opus`, `goose` | `opus`, `goose` | 6 | 2 on each | `rf-cade61c43dd88076` | no |

## RETRO-FINDINGS-RECONCILE

Each finding's disposition is derived, never declared by a report: from the seat's [decision](glossary.md#decision) (if any) and live GETs of every related, matched and canonical URL. A read has errored when it gives no answer, or an answer other than status 200 with a `state` of `open` or `closed`. The table of dispositions is the glossary's ([finding](glossary.md#finding)). ⚖ The disposition is the first of these that holds, in this order (the alternative not taken: an open matched item before a merged one). (1) The decision's disposition is `verified` or `disproved` and the decision gives evidence: that disposition. (2) A read of `matched_work` errored: `insufficient_evidence` ("do not queue duplicate work"). (3) The decision names `matched_work` and gives evidence: `implemented_unverified` when a matched item holds a `merged_at` (a merged matched PR is not verified), else `covered_by_existing_work` when a matched item reads `open`, else `insufficient_evidence` (a closed issue without a merge proves nothing). (4) The decision's disposition is `new_work_needed` and the decision gives evidence: `insufficient_evidence` when a related PR's `merged_at` is later than the decision's `accepted_at` (a related PR merged after acceptance sends the decision back for a substance recheck; unverified for a decision with no `accepted_at` — expected: any merged related PR holds it; no row. Unverified for two times written with different UTC offsets — expected to compare as instants; every row writes both in `Z` form), else `new_work_needed`. (5) Otherwise `insufficient_evidence`, the default. Mere references never establish coverage: only `matched_work` with evidence does. A finding is `queue_prepared` exactly when its disposition is `new_work_needed`, the decision is accepted (it holds `accepted_by` and `accepted_at`), names a canonical issue and gives evidence, the canonical issue reads `open` and no read errored. A decision is refused, and nothing is derived, when its `evidence` holds a value that is not an `https://` URL (`decision evidence must be URLs`), when its `matched_work` holds a value that is not a canonical GitHub issue or pull-request URL (`matched_work must contain canonical GitHub references`), or when its `canonical_issue` is not a GitHub issue URL (`canonical_issue must be a GitHub issue URL`). A decision that is not an object is refused the same way (`decision must be an object`; unverified — expected to hold; no row).

**World: [github-refs](worlds/README.md)** — every row reconciles ONE finding against at most ONE decision. `related` lists the finding's `related_work`, `matched` the decision's `matched_work` and `canonical` the decision's `canonical_issue`, each by the name of a world entry: the reference is the GitHub URL of the issue or pull request the entry's request reads, and the read of that URL answers what the entry holds (`missing`: status 404; `down`: no answer). `—` = none. `requested` is the decision's `disposition`; `—` = the decision names none. `evidence`: `yes` = the decision's `evidence` holds one `https://` URL, `no` = it holds none. `accepted_at` is the decision's `accepted_at`, with `accepted_by` set beside it; `—` = the decision holds neither. A value in backticks in `matched` or `evidence` is the one value that field holds, as written. A row whose `matched`, `canonical`, `requested`, `evidence` and `accepted_at` cells are all `—` has no decision. `—` in `disposition?` and `queue_prepared?` = the decision is refused and nothing is derived; `error?` is the refusal's text, `—` = none.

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

## RETRO-ACCEPT-QUEUE

`retro_pipeline.py accept --decisions <json>` merges the decisions into `_retro/<series>/decisions.json` (every key must name an existing finding; a key that names none is refused with `decision IDs must name existing findings`; unverified — expected to hold; no row) and prints the plan: `skip` (not accepted, or not `new_work_needed` and not an open matched issue, or the canonical issue closed), `queue` (an accepted canonical issue), `create-and-queue` (accepted new work: `issue.repo`, `title`, a body whose machine block carries `Touches` and `Base: master`, a `task/*` label, and no `agent/*` or `task/goal` label; accepted new work that carries an `agent/*` or `task/goal` label is refused with `acceptance cannot manufacture Goal or lifecycle labels`, and no plan is printed). A decision is accepted when it holds `accepted_by` and `accepted_at`; a finding with no decision is not accepted, and ⚖ the plan lists it as `skip` (the option not taken: the plan leaves it out); a decision that holds only one of the two is planned `skip` as well (unverified — expected to hold; no row). An open matched issue is a canonical issue that the decision also lists in `matched_work`, on a finding whose disposition is `covered_by_existing_work`, while no pull request of that `matched_work` reads `open`; it is planned `queue` (unverified — expected to hold; no row). ⚖ While a pull request of the decision's `matched_work` reads `open`, the finding has no open matched issue and is planned `skip` (the option not taken: the canonical issue is queued beside the open pull request; unverified — expected to hold; no row). An accepted finding whose disposition is not `new_work_needed` and that has no open matched issue is planned `skip`, and so is one whose canonical issue reads `closed` (unverified — expected to hold; no row). ⚖ A finding one of whose reads errored is planned `skip` (the option not taken: the plan is refused; unverified — expected to hold; no row). Accepted new work without `issue.repo`, `title` or `body` is refused with `accepted new work requires issue repo/title/body`, a body whose machine block lacks `Touches` or `Base: master` with `new ordinary work requires machine-block Touches and Base: master`, and labels with no `task/*` label with `new work requires a task/* classification` (unverified — expected to hold; no row). Nothing is written without `--apply`, the seat's acceptance act; scheduled reconciliation never calls it. The refusals for a missing or unfit batch and the refusal of the queue write come after the plan is printed. With `--apply`, every mutation re-plans first (unverified — expected to hold; no row); a new issue needs an open `retro-batch:` container (`--batch`) or the finding's `origin_issue`: with neither it is refused with `new findings require a --batch or origin_issue before filing` (unverified — expected to hold; no row), and, for a decision that names no `origin_issue`, a `--batch` issue that is not open, or whose title does not start with `retro-batch:`, is refused with `batch must be an open retro-batch container` (unverified for the title — expected to hold; the row's batch is closed); it is found again by its exact body marker `<!-- retro-finding:<id> -->` before it is created (receipts in `acceptance-receipts.json` make a retry idempotent; two marked issues are refused with `duplicate finding issues require disposition`); it is bound as a native sub-issue of its parent (unverified from the body marker to the bind — expected to hold; no row files a new issue). An issue, new or canonical, is queued with `agent-fix` + `agent/queued` exactly when it is open, holds no `agent/*` label and carries `Touches` (unverified for a new issue — expected to hold; every row queues a canonical issue) — an existing lifecycle decision is never overwritten, and ⚖ an open issue that holds no `agent/*` label and carries no `Touches` is refused with `cannot queue issue without Touches` (the option not taken: it is left unqueued without an error). `acceptance.json` records the completion separately (unverified — expected to hold; no row): publication is not disposition, disposition is not dispatch.

⚖ **World:** none — every input is a cell of the row, and `—` in `world` = the row runs in no world (the option not taken: the canonical issue's answer read from the recorded world [github-refs](worlds/README.md)).

| description | world | decision | batch | issue_state | touches | apply | action? | labels_written? | error? |
|---|---|---|---|---|---|---|---|---|---|
| ⚖ a finding with no decision cannot queue | — | none | — | — | — | yes | skip | none | — |
| plan only | — | accepted canonical | — | open, no `agent/*` | yes | no | queue | none | — |
| accepted canonical issue queues | — | accepted canonical | — | open, no `agent/*` | yes | yes | queue | `agent-fix`, `agent/queued` | — |
| ⚖ an existing hold is preserved | — | accepted canonical | — | open, `agent/blocked` | yes | yes | queue | none | — |
| ⚖ an issue without Touches is refused | — | accepted canonical | — | open, no `agent/*` | no | yes | queue | none | `cannot queue issue without Touches` |
| a closed batch refuses | — | accepted new work | closed | — | — | yes | create-and-queue | none | `batch must be an open retro-batch container` |
| ⚖ new work cannot be a Goal | — | accepted new work labelled `task/goal` | — | — | — | no | — | none | `acceptance cannot manufacture Goal or lifecycle labels` |

Legend: `none` in `decision`: the seat recorded no decision for the finding, so nothing is accepted. `accepted canonical`: a decision that is accepted, gives evidence, asks for `new_work_needed` and names a canonical issue. `accepted new work`: a decision that is accepted, gives evidence, asks for `new_work_needed`, names no canonical issue and no `origin_issue`, and whose `issue` holds `repo`, `title`, a body whose machine block carries `Touches` and `Base: master`, and the label `task/build` unless the cell names another. `batch` is the issue `--batch` names: `closed` = an issue titled `retro-batch: …` that reads `closed`; `—` = `--batch` is not given. `issue_state` is the canonical issue's `state` and labels as its read answers them (`no agent/*`: it holds no label that starts with `agent/`), and `touches` says whether its body carries `Touches` (`yes` or `no`); `—` in `issue_state` or `touches`: there is no canonical issue. `apply` says whether `--apply` is given. `—` in `action?`: no plan is printed; in `error?`: none. `none` in `labels_written?`: no label is written.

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
