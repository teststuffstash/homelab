---
id: EP-RECONCILE
use-cases: [UC-1]
schema: reconcile.schema.json
---
# `retro_island.pipeline reconcile` — the daily reconcile run

*Which findings does the series hold today, and what does each one's disposition say?* The daily run of
the CronWorkflow `retro-findings-reconcile` joins the island's parts — the findings block
([RETRO-FINDINGS-BLOCK](findings.md#retro-findings-block)), the identity ([RETRO-FINDINGS-IDENTITY](findings.md#retro-findings-identity)),
the reconcile ([RETRO-FINDINGS-RECONCILE](findings.md#retro-findings-reconcile)) and the store
([RETRO-STORE-READ](pipeline.md#retro-store-read)) — into one run over a series' store; the old member is the
`reconcile` action of [`agents/retro_pipeline.py`](../../../agents/retro_pipeline.py).
[UC-1](use-cases/uc-1-weekly-series.md).

## Interface — the machine half

**[`reconcile.schema.json`](reconcile.schema.json)** — the command's arguments, its exit codes, the state it writes and a `work` entry.

| Requirement | Governs (schema) | Errors | Status |
|---|---|---|---|
| [RETRO-RECONCILE-RUN](#retro-reconcile-run) | `cli`, `exit`, `state` | `no report carries a valid retro-findings-json block` | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `reconcile` of `agents/retro_pipeline.py`) |

## Flow overview

```mermaid
flowchart LR
  P["publications of the series"] --> R["every report → findings block"]
  R --> I["identity: held state + candidates"]
  D["decisions.json"] --> C["reconcile each finding"]
  I --> C
  G["GitHub GETs, once per URL"] --> C
  C --> W["write findings.json"]
  click R href "#retro-reconcile-run" "RETRO-RECONCILE-RUN" _self
```

## RETRO-RECONCILE-RUN

`python3 -m retro_island.pipeline reconcile [--series S] [--store DIR] [--now T]` brings one series' finding state up to date. `--series` defaults to `platform`, `--now` to the present time, and without `--store` the store is the bucket ([RETRO-STORE-READ](pipeline.md#retro-store-read)). A series that is not lower-case letters, digits and `-` is a usage error, exit `2` (unverified — expected to hold; no row).

The run lists the series' publications. When there is none it prints `no published findings to reconcile`, writes nothing and exits `0`. Otherwise it reads the held finding state (`<series>/findings.json`; none on a first run), the seat's decisions (`<series>/decisions.json`, an object keyed by finding id; none when the store holds no such key) and each publication, and takes every report of every publication, in the order of the publications' windows and, inside one, in the order its `reports` holds them.

A report whose findings block is refused ([RETRO-FINDINGS-BLOCK](findings.md#retro-findings-block); a report with no block is refused with `report requires exactly one retro-findings-json block`) gives no candidate and is one entry of the new state's `report_defects`: `{"model": <its key in reports>, "report": <the sha256, in lower-case hex, of its markdown encoded as UTF-8>, "error": <the refusal's text>}`. It is also one stderr line, `WARN: report <model> excluded from findings — <the refusal's text>` (unverified — expected to hold; no column reads it). `report_defects` holds this run's defects only: every run reads every publication again. When no report of any publication parses, the run is refused with `no report carries a valid retro-findings-json block: ` and each defect as `<model>: <error>`, joined with `; `.

The candidates of the reports that parsed are added to the held state at `--now` ([RETRO-FINDINGS-IDENTITY](findings.md#retro-findings-identity)): one finding per mechanism and surface, one occurrence per model and report (the report as its sha256 in lower-case hex, the `report` of a defect), and an occurrence the finding already holds is not added again. So a run over the same publications adds nothing.

Each finding then gets two fields. `decision` is its entry in `decisions.json`, `{}` when it has none. `reconciliation` is what [RETRO-FINDINGS-RECONCILE](findings.md#retro-findings-reconcile) gives for that decision and the GitHub reads of the finding's URLs: with no decision the disposition is `insufficient_evidence`; with a decision that asks for `verified` and gives an `https://` URL as evidence it is `verified`; its `work` holds one entry per URL the finding names (its `related_work` and the decision's `matched_work` and `canonical_issue`; `evidence` is never read). An entry of an answered read has exactly the four fields `state`, `merged_at`, `updated_at` and `labels` (the label names), a field the answer lacks being `null` and missing labels the empty list; an entry of a read that errored has exactly the one field `error`. ⚖ No other field of the answer is written, its `title` and `body` in particular (the option not taken: the whole read the acceptance act makes, [RETRO-ACCEPT-QUEUE](findings.md#retro-accept-queue), which holds both and would copy issue texts into the state). The `reason` it holds is free text for a reader: no page pins it. A finding's decision is checked before any of that finding's URLs is read, and a decision whose evidence is not an `https://` URL refuses the run with `decision evidence must be URLs`; URLs of the findings before it may have been read (unverified — no row holds two findings and a refusal); the other refusals of a decision refuse the run the same way (unverified — expected to hold; no row).

⚖ `decisions.json` is the one place a decision is read from: a finding whose held state carries a decision that `decisions.json` does not hold gets `{}` (the option not taken: the old member's, which keeps the decision the finding held, so a decision the seat removes stays in force).

⚖ A decision for an id that no finding has is ignored (the option not taken: it refuses the run, as `accept` does; the daily run has nobody to correct the file).

⚖ Each distinct URL is read from GitHub once per run, and every finding that names it gets that answer (the option not taken: one read per finding and URL; the account's request limit is shared, and two reads of one URL can disagree inside one state).

⚖ A read that gives no answer does not refuse the run: the state is written with the error in the finding's `work` (the option not taken: the held state is kept; the next daily run reads again either way, and the written error is what shows the outage).

The run then writes the state under `<series>/findings.json`, its `checked_at` being `--now`, prints `reconciled <series>: <n> findings, <d> report defects` and exits `0`. It writes no other key, and it sends GitHub nothing but GETs. A refused run, and a run whose store raises, prints `retro pipeline failed: ` and the failure's text as its last stderr line, prints nothing on stdout, writes nothing and exits `1`.

Unverified — expected to hold; no row or no column reads it: the defaults of `--series`, `--now` and `--store`; the order of publications and of reports; the `report` and `error` of a `report_defects` entry, and that an earlier run's defects are dropped; several defects joined with `; `; the state's `checked_at`; that no other key is written.

⚖ **World:** none — every input is a cell of the row or a constant the legend names, and `—` in `world` = the row runs in no world (the option not taken: the worlds `reports` and `github-refs`; what a report and a GitHub answer decide is proven there, by the three requirements above, and this one is about the run that joins them).

| description | world | publications | held | decisions | issue | exit? | stdout? | findings? | dispositions? | occurrences? | work? | defects? | reads? | error? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| no publication writes nothing | — | — | — | — | open | 0 | `no published findings to reconcile` | — | — | — | — | — | 0 | — |
| a published finding is written | — | `p1`: opus = `a` | — | — | open | 0 | `reconciled platform: 1 findings, 0 report defects` | a | insufficient_evidence | 1 | open | none | 1 | — |
| a later publication adds a finding and an occurrence | — | `p1`: opus = `a`; `p2`: opus = `a+b` | — | — | open | 0 | `reconciled platform: 2 findings, 0 report defects` | a, b | insufficient_evidence, insufficient_evidence | 2, 1 | open, open | none | 1 | — |
| a run over the same publication adds nothing | — | `p1`: opus = `a` | `a` | — | open | 0 | `reconciled platform: 1 findings, 0 report defects` | a | insufficient_evidence | 1 | open | none | 1 | — |
| a held finding no publication names is kept | — | `p1`: opus = `b` | `a` | — | open | 0 | `reconciled platform: 2 findings, 0 report defects` | a, b | insufficient_evidence, insufficient_evidence | 1, 1 | open, open | none | 1 | — |
| a report with no block is a recorded defect | — | `p1`: opus = `a`, goose = `none` | — | — | open | 0 | `reconciled platform: 1 findings, 1 report defects` | a | insufficient_evidence | 1 | open | goose | 1 | — |
| no report parses, and the held state stays | — | `p1`: opus = `none` | `a` | — | open | 1 | — | — | — | — | — | — | 0 | `no report carries a valid retro-findings-json block: opus: report requires exactly one retro-findings-json block` |
| the seat's decision decides its finding | — | `p1`: opus = `a` | — | a: verified | open | 0 | `reconciled platform: 1 findings, 0 report defects` | a | verified | 1 | open | none | 1 | — |
| ⚖ a decision for no finding is ignored | — | `p1`: opus = `a` | — | b: verified | open | 0 | `reconciled platform: 1 findings, 0 report defects` | a | insufficient_evidence | 1 | open | none | 1 | — |
| a decision without a URL refuses the run | — | `p1`: opus = `a` | `a` | a: evidence `not-a-url` | open | 1 | — | — | — | — | — | — | 0 | `decision evidence must be URLs` |
| ⚖ a decision the seat removed is gone | — | `p1`: opus = `a` | `a`, verified | — | open | 0 | `reconciled platform: 1 findings, 0 report defects` | a | insufficient_evidence | 1 | open | none | 1 | — |
| ⚖ a GitHub that gives no answer does not refuse the run | — | `p1`: opus = `a` | — | — | no answer | 0 | `reconciled platform: 1 findings, 0 report defects` | a | insufficient_evidence | 1 | error | none | 1 | — |
| ⚖ a URL two findings name is read once | — | `p1`: opus = `a+b` | — | — | open | 0 | `reconciled platform: 2 findings, 0 report defects` | a, b | insufficient_evidence, insufficient_evidence | 1, 1 | open, open | none | 1 | — |
| a held state that is not JSON is never a first run | — | `p1`: opus = `a` | `not json` | — | open | 1 | — | — | — | — | — | — | 0 | the store's failure |

> Legend: every row is one run of the series `platform` with `--now` `2026-12-23T07:30:00Z` over a store directory that holds nothing but what the cells name. `publications`: `p1` = `platform/runs/20261214T000000Z/publication.json`, `p2` = `platform/runs/20261221T000000Z/publication.json`, each holding `{"reports": {<model>: <markdown>, …}}` with the models and markdowns the cell lists, in its order; `—` = the store holds no publication. A markdown is the line `# report` followed, for `a`, by one fenced code block with the info string `retro-findings-json` and the content `{"schema_version": 1, "findings": [<candidate a>]}`; for `b`, by the same with candidate `b`; for `a+b`, by one such block with the candidates `a` and `b`; for `none`, by nothing. Candidate `a` is `{"mechanism": "a", "surface": "s", "summary": "x", "evidence": ["https://example.com/e"], "related_work": ["https://github.com/o/r/issues/1"]}`; candidate `b` is the same with `mechanism` `b`. `held` = the `platform/findings.json` the store holds before the run: `—` = none; `a` = a valid state (`schema_version` 1) with the one finding `a`, its one occurrence that of model `opus` and the markdown `a`, its `decision` `{}` and no `reconciliation`; `a`, verified = the same with the `decision` that the `decisions` cell `a: verified` describes; `not json` = the text `not json`. `decisions` = `platform/decisions.json`: `—` = the store holds none; `<x>: verified` = it holds, under the id of the finding that candidate `<x>` makes, `{"disposition": "verified", "evidence": ["https://example.com/e"]}`; `evidence` and a value = the same decision with that value as its one evidence. `issue` = what GitHub answers to the read of `https://github.com/o/r/issues/1`: `open` = status 200 with `{"state": "open", "updated_at": "2026-12-20T00:00:00Z", "labels": [], "title": "t", "body": "text"}`; `no answer` = none. `stdout?` = the one line the run prints; `—` = nothing. `findings?`, `dispositions?`, `occurrences?`, `work?` and `defects?` read the `platform/findings.json` the run wrote: `findings?` the findings by their candidate's letter, in the order of the letters; the next three, for each of these in the same order, its `reconciliation.disposition`, the number of its occurrences and what its `reconciliation.work` holds for the URL (`open` = exactly `{"state": "open", "merged_at": null, "updated_at": "2026-12-20T00:00:00Z", "labels": []}`; `error` = an object whose one field is `error`); `defects?` = the `model` of each entry of `report_defects` (`none` = the list is empty). `—` in these five = the run wrote nothing and the store holds what it held. `reads?` = the number of GitHub GETs the run made. `error?` = the text after `retro pipeline failed: ` in the last stderr line, `the store's failure` = whatever text the store raised; `—` = no such line.
