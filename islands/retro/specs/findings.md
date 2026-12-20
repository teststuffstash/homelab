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

⚖ **World: [reports](worlds/README.md)** — every row runs on the world's recorded report, which holds one `retro-findings-json` block of six candidates with six (`mechanism`, `surface`) pairs that stay different once stripped, lower-cased and with every run of whitespace made one space, every `mechanism` lower-case ASCII; its first candidate has `mechanism` `specs-review-expanding-scope-exhausts-round-bound` and `surface` `specs reviewer rubric (ADR-155)`. In `cells`, `opus` is that report as it is, reported by the model `opus`; `goose` is that report with ONE change — in every candidate, `mechanism` is upper-cased and gets one space before it and one after it, and every space of `surface` becomes two — reported by the model `goose` under the sha256 of the changed text. `previous` lists the cells already added, in order, to the finding state the row starts from; `none` is a first run; `cells` lists the cells the row adds to that state, in order. Every row runs at the same time. `findings?` is the number of findings the returned state holds; `occurrences?` is the number of occurrences each finding holds (`N on each`: every finding holds N); `first_candidate_id?` is the id of the finding that holds the report's first candidate; `state_changed?` says whether the returned state differs from `previous`.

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

`retro_pipeline.py accept --decisions <json>` merges the decisions into `_retro/<series>/decisions.json` (every key must name an existing finding; a key that names none is refused with `decision IDs must name existing findings`; unverified — expected to hold; no row) and prints the plan: `skip` (not accepted, or not `new_work_needed` and not an open matched issue, or the canonical issue closed), `queue` (an accepted canonical issue), `create-and-queue` (accepted new work: `issue.repo`, `title`, a body whose machine block carries `Touches` and `Base: master`, a `task/*` label, and no `agent/*` or `task/goal` label; accepted new work that carries an `agent/*` or `task/goal` label is refused with `acceptance cannot manufacture Goal or lifecycle labels`, and no plan is printed). A decision is accepted when it holds `accepted_by` and `accepted_at`; a finding with no decision is not accepted, and ⚖ the plan lists it as `skip` (the option not taken: the plan leaves it out); a decision that holds only one of the two is planned `skip` as well (unverified — expected to hold; no row). An open matched issue is a canonical issue that the decision also lists in `matched_work`, on a finding whose disposition is `covered_by_existing_work`, while no pull request of that `matched_work` reads `open`; it is planned `queue` (unverified — expected to hold; no row). ⚖ While a pull request of the decision's `matched_work` reads `open`, the finding has no open matched issue and is planned `skip` (the option not taken: the canonical issue is queued beside the open pull request; unverified — expected to hold; no row). An accepted finding whose disposition is not `new_work_needed` and that has no open matched issue is planned `skip`, and so is one whose canonical issue reads `closed` (unverified — expected to hold; no row). ⚖ A finding one of whose reads errored is planned `skip` (the option not taken: the plan is refused; unverified — expected to hold; no row). Accepted new work without `issue.repo`, `title` or `body` is refused with `accepted new work requires issue repo/title/body`, a body whose machine block lacks `Touches` or `Base: master` with `new ordinary work requires machine-block Touches and Base: master`, and labels with no `task/*` label with `new work requires a task/* classification` (unverified — expected to hold; no row). Nothing is written without `--apply`, the seat's acceptance act; scheduled reconciliation never calls it. The refusals for a missing or unfit batch, the refusal of two marked issues and the refusal of the queue write come after the plan is printed (unverified for two marked issues — expected to hold; no row reads the plan beside that refusal). With `--apply`, every mutation re-plans first (unverified — expected to hold; no row); a new issue needs an open `retro-batch:` container (`--batch`) or the finding's `origin_issue`: with neither it is refused with `new findings require a --batch or origin_issue before filing`, and, for a decision that names no `origin_issue`, a `--batch` issue that is not open, or whose title does not start with `retro-batch:`, is refused with `batch must be an open retro-batch container`; both refusals come before the issue is filed. The parent of a new issue is the decision's `origin_issue`, else the `--batch` issue (unverified for a decision that names an `origin_issue` while `--batch` is given — expected: the `origin_issue`; no row). A new issue is found again by its exact body marker `<!-- retro-finding:<id> -->` before it is created: the act looks for the marker in the bodies of the issues of `issue.repo`; when none holds it, the issue is filed, its body the decision's `issue.body`, an empty line and the marker; ⚖ when one holds it, that issue is taken and none is filed (the option not taken: a new issue is filed beside it); when two or more hold it, the act is refused with `duplicate finding issues require disposition`. The URL of the issue, filed or found, is then written to `acceptance-receipts.json` under the finding's id, and the issue is bound as a native sub-issue of its parent unless it is one already. ⚖ An issue found by its marker that reads `closed` still gets its receipt and its bind, and is not queued (the option not taken: it is refused, or a new issue is filed). A held receipt makes a retry idempotent: the finding is neither looked for nor filed again (unverified for the look — expected: the marker is not looked for; every row with a held receipt has one marked issue), the receipt's URL is its canonical issue, and ⚖ while that issue reads `open` it is still bound when it is not yet a sub-issue of its parent (the option not taken: a held receipt goes straight to the queue write). A held receipt whose issue reads `closed` is planned `skip`, and nothing is written, the bind included (unverified — expected to hold; no row). A held receipt needs its parent as a new issue does: with no `origin_issue` and no `--batch` the act is refused with `new findings require a --batch or origin_issue before filing` although nothing would be filed, and nothing is written (unverified — expected to hold; no row). An accepted canonical issue (the decision holds no `issue`) is never bound (unverified where `--batch` is given — expected: no bind is sent; the row gives no `--batch`). The writes for one finding go out in this order: the issue, the receipt, the bind, the labels; nothing is written after a refusal (unverified for a refusal that comes after a write — expected: the writes sent before it stand; every row's refusal comes before the first write). An issue, new or canonical, is queued with `agent-fix` + `agent/queued` exactly when it is open, holds no `agent/*` label and carries `Touches` — an existing lifecycle decision is never overwritten, and ⚖ an open issue that holds no `agent/*` label and carries no `Touches` is refused with `cannot queue issue without Touches` (the option not taken: it is left unqueued without an error). `acceptance.json` records the completion separately (unverified — expected to hold; no row): publication is not disposition, disposition is not dispatch.

⚖ **World:** none, [github-refs](worlds/README.md) and [github-lookups](worlds/README.md) — in the first, second and fourth tables every input is a cell of the row, and `—` in `world` = the row runs in no world (the option not taken: the canonical issue's answer read from the recorded world `github-refs`); a row of the third table runs in the world its `world` cell names.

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

Legend: every row of this table runs the act with `--apply` on one finding. `accepted canonical` and `accepted new work` are the decisions of the legend above; a `decision` cell that ends in "with an `origin_issue`": that decision, which also names an `origin_issue`. `batch` is the issue `--batch` names: `open` = an issue titled `retro-batch: …` that reads `open`; `open, titled` and a title = an issue of that title that reads `open`; `—` = `--batch` is not given. `receipt`: `held` = `acceptance-receipts.json` holds, under the finding's id, the URL of the existing issue; `none` = it holds nothing under that id. `marked` is the number of issues of `issue.repo` whose body holds the finding's marker. The existing issue is the canonical issue of an `accepted canonical` decision, else the issue that holds the marker (with `2` there are two, and both read alike). `issue_state` and `touches` are the existing issue's `state`, labels and `Touches`, written as in the legend above, and `bound` says whether it is a sub-issue of the parent already (`yes` or `no`; an `accepted canonical` row has no parent, and `no` there = the issue is a sub-issue of no issue); `—` in `bound`, `issue_state` or `touches`: no such issue exists before the act. An issue the act files reads `open` and holds the labels and the body it was filed with. `writes?` lists the writes the act sends, in order: `create` = the issue is filed, `receipt` = its URL is written to `acceptance-receipts.json`, `bind` = it is bound as a sub-issue, `labels` = `agent-fix` + `agent/queued` are added to it; `none` = no write is sent. `parent?` is the issue the bind names as the parent: `batch` = the `--batch` issue, `origin` = the decision's `origin_issue`; `—` = no bind is sent. `error?` is the refusal's text; `—` = none.

The act's three reads are GitHub GETs, each sent once and taken whole. To read an issue or a pull request is `GET /repos/<repo>/issues/<n>` or `GET /repos/<repo>/pulls/<n>` of its URL, with no query: the read errors as the reads of [RETRO-FINDINGS-RECONCILE](#retro-findings-reconcile) do (`no answer`, `status <n>`, and `no state` — unverified — expected to hold; no row), and otherwise answers the `state` and the `merged_at` its answer holds, and with them the `updated_at`, the label names, the `title` and the `body` (`""` for a null body) it holds (unverified — expected to hold; no row reads them). ⚖ To look for a finding's marker in `issue.repo` is one issue search, `GET /search/issues` with `q` = `repo:<issue.repo> is:issue in:body "retro-finding:<id>"` and `per_page` = `100`, and the issues that hold the marker are the items of its answer whose `body` holds the marker itself, each by its `html_url`, in the order of the answer (the option not taken: every issue of the repo read, `state=all`, all pages, as the old member does — a cost no world can hold; a search answers every issue whose body matches the words of the phrase, so an item can match and not hold the marker). The sub-issues of a parent issue are `GET /repos/<repo>/issues/<n>/sub_issues` with `per_page` = `100`, each by its `html_url`, in the order of the answer. ⚖ A list read (the marker look or the sub-issues) is unread when it gives no answer or a status other than 200 — a parent that answers 404 included (the option not taken: a missing parent read as one with no sub-issues). An unread list raises out of the act: the act gives no answer, the writes it sent before stand, and none is sent after (the option not taken: a refusal with its own error text; unverified — expected to hold; no row). A search answer whose `incomplete_results` is not `false` or whose `total_count` is not the number of its `items`, a sub-issues answer that lists 100 issues or more, and a parent that is not an issue URL (no GET is sent) are unread as well: no second page is read (unverified — expected to hold; no row reads such an answer).

| description | world | read | entry | answer? |
|---|---|---|---|---|
| an open issue answers its state | github-refs | read | issue-open | open |
| a merged pull request answers its merge | github-refs | read | pr-merged | closed, merged `2026-11-15T20:28:47Z` |
| a read that answers 404 errors | github-refs | read | missing | error: `status 404` |
| a read with no answer errors | github-refs | read | down | error: `no answer` |
| ⚖ the marker look keeps only the issues whose body holds the marker | github-lookups | marked | marked-one | #4521 |
| no issue holds the marker | github-lookups | marked | marked-none | none |
| a marker look with no answer is unread | github-lookups | marked | marked-down | unread |
| the sub-issues of a parent | github-lookups | children | children-some | #3385, #3386, #3387, #3388, #3431 |
| a parent with no sub-issues | github-lookups | children | children-none | none |
| ⚖ a parent that answers 404 is unread | github-lookups | children | children-missing | unread |
| sub-issues with no answer are unread | github-lookups | children | children-down | unread |

Legend: every row of this table makes one read of the act's port, the one `read` names: `read` = read an issue or a pull request, `marked` = look for a finding's marker, `children` = the sub-issues of a parent. `entry` names the entry of the row's world that answers the read, and the read's argument is what that entry's request reads: for `read` the URL of the issue or pull request its `path` names, for `children` the URL of the parent issue its `path` names, for `marked` the repo `teststuffstash/homelab` and the marker of the finding id its `q` names. The read sends exactly the GET of the entry's `request` (`method`, `path`, `query`) and nothing else. `answer?` for `read`: the `state` it answers, then `merged` and the `merged_at` when that is set, or `error:` and the error's text (no cell names the other fields a read answers); for `marked` and `children`: the issues taken, in order, each `#<n>` = `https://github.com/teststuffstash/homelab/issues/<n>`, `none` = no issue; `unread` = the read raises.

The act's three GitHub writes are POSTs with a JSON payload, each sent once. To file an issue is `POST /repos/<repo>/issues` with `title`, `body` and `labels`, and the URL of the issue filed is the `html_url` of the answer. ⚖ To bind an issue under a parent is first one read of the issue, `GET /repos/<repo>/issues/<n>` of its URL with no query, for the `id` its answer holds, and then `POST /repos/<parent repo>/issues/<parent n>/sub_issues` with `sub_issue_id` = that `id` (the option not taken: the bind is given an `id` the act read earlier; GitHub's sub-issue write names the sub-issue by its `id`, not by its number — a bind sent so answered 201 on the wire, 2026-12-20, #4693 under #3730). That read belongs to the bind: it is none of the act's three reads above, and only the `id` is taken from it. To add labels to an issue is `POST /repos/<repo>/issues/<n>/labels` with `labels`. ⚖ A write is sent when its answer's status is from 200 to 299, and unsent with no answer or any other status (the option not taken: only the one status GitHub documents for the call counts, 201 for a filing and a bind, 200 for labels — each read on the wire 2026-12-20, on the filing, the bind and the queue labels of #4693; unverified for a 2xx status other than the documented one — expected: sent; no row). ⚖ A filing is unsent as well when its answer is not a JSON object whose `html_url` is the URL of an issue of `<repo>`, the repo spelled exactly as the filing gave it (the option not taken: whatever `html_url` the answer holds is taken as the issue's URL; unverified for an answer that is no JSON object or holds no `html_url` — expected: unsent; no row). ⚖ An issue whose `id` read gives no answer, a status other than 200 or no integer `id` is unread, and no bind is sent (the option not taken: the bind is skipped and the act goes on to the queue write; unverified for no answer and for an answer with no integer `id` — expected: unread; no row). An unsent write and an unread `id` raise out of the act as an unread list does: the act gives no answer, the writes it sent before stand, and none is sent after (unverified — expected to hold; no row). A filing with no answer may have filed the issue all the same: the next run's marker look finds it (unverified — expected to hold; no row). So may a filing whose answer's `html_url` spells the repo in another case than the filing gave it, or under the repo's new name after a rename: it is unsent, no receipt is written, and the next run's marker look finds the issue (unverified — expected to hold for another case; for a renamed repo expected only once the decision names the new repo; no row). A bind or a label write whose issue or parent is not an issue URL, and a filing whose repo is not `<owner>/<name>`, are unsent and send no request (unverified — expected to hold; no row).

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

Legend: every row of this table makes one write of the act's port, the one `write` names: `create` = file an issue, `bind` = bind an issue under a parent, `label` = add labels to an issue. `<repo>#<n>` in `issue` and `parent` = `https://github.com/<repo>/issues/<n>`; `—` in `issue`: the write is a filing, in the repo `o/r`, of an issue titled `a finding` with the body `text`; `—` in `parent`: the write is not a bind. `labels` are the labels the write is given, in order; `—` = it is given none (a bind). `id_read` is what the read of the issue's `id` answers: its status and, after it, the `id` the answer holds; `—` = the write reads no `id` (it is not a bind). `answer` is what the POST answers: its status and, after it, the `html_url` the answer holds; a status alone = an answer of that status that holds no `html_url`; `none` = no answer; `—` = no POST is sent. `requests?` lists every request the write sends, in order, each its method and path and, for a POST, its JSON payload; a GET is sent with no query. `result?`: for a filing that is sent, the URL it returns; `sent` = the bind or the label write returns; `unsent` = the write raises because a POST was not sent or gave no usable answer; `unread` = the write raises because the `id` was not read.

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
