---
name: probe-read
description: >
  The seat reads the platform contract probe's reports (FU-102 `probe-platform`, every 6 h, S3
  only — no machine reader yet): dedupe the findings across runs, verify each LIVE, classify it
  (bug vs missing piece, tracked vs new), route it to an island, hand island findings to island
  intake as text inputs, and score the read in the spike ledger so the future machine reader is
  built from measured precision. Use on "/probe-read", "read the prober", "what is the probe
  saying", "go through the probe reports", or when a board-sweep wants the prober's view.
---

# probe-read — the contract probe's interim reader

> **Glance first**: [`../GAPS.md`](../GAPS.md) §probe-read — unpromoted sightings apply until
> closed (contract: [`../README.md`](../README.md)).

**Why this is a seat skill and not machinery yet.** The prober ([`docs/agents/roles.md`](../../../docs/agents/roles.md)
§prober, FU-102) writes a belt-gap report every 6 h to `s3://agent-transcripts/platform/probe/<ts>/`
and nothing reads it — its findings repeat for weeks. The machine reader (the role doc's missing
"🌱 issue filing") is deferred to the islands rewrite. Until then the seat reads, and every read is
scored in [`docs/spikes/probe-read.md`](../../../docs/spikes/probe-read.md): that ledger, not
conviction, decides what the reader graduates into. **Expect low precision** (the responder's
report-only triages run at a similar order — [`responder-week-audit.md`](../../../docs/spikes/responder-week-audit.md));
the seat verifies every finding before anything is routed, and nothing here runs unattended.

## Hard rules

- **The report is a lead, never evidence.** Every finding is re-verified live NOW, with a positive
  control (the query returns the healthy siblings too — a probe that errors reads as an empty
  answer). The prober's evidence line is where to look, not what to believe.
- **One finding per SUBJECT, not per report.** The prober repeats itself: cluster by subject
  (metric + job/namespace, workflow template, rule name) and record first-seen, last-seen and
  run count — the run count is how long it sat unread.
- **Prior art before routing** — FU tracker + archive, ADRs, open issues by topic keywords; a
  tracked finding is `TRACKED <id>` and is not fed again (a new fact goes onto that item instead).
- **Scope = the platform claim** (seat triage scope). A finding about a stack's own product is
  reported, never fed; a finding about PLATFORM machinery running in a stack namespace (a
  coordinator, a pushgroup the platform emits) is platform.
- **The skill writes no machinery.** No new detector, alert or brief edit inside a read — those are
  what the routed items are for. Exception: a FALSE finding caused by the brief's own premise is a
  [`.agents/probe.md`](../../../.agents/probe.md) PR (the brief is the prober's spec).

## The read

1. **Fetch since the watermark** — the `to:` line of the last read in the spike ledger
   (folder names are `YYYYMMDDTHHMMSSZ`, so a prefix filter selects by day):
   `devbox run garage-s3 s3 cp --recursive s3://agent-transcripts/platform/probe/ <scratchpad>/probe/ --exclude '*' --include '<YYYYMMDD>*'`
   (one `--include` per day since the watermark; the AWS CLI takes the source as a key PREFIX and
   never expands a `*` in it — an empty download is a failed fetch, never "no new reports"), then
   drop the folders at or before the watermark. Count the runs too: a folder whose `report.md` has
   no `PROBE REPORT` block (CLI noise only), and `kubectl -n platform-agents get workflows -l
   workflows.argoproj.io/cron-workflow=probe-platform` Failed rows, are the prober's own health.
2. **Cluster** the FINDINGS and PROBE-FAILS lines by subject (a subagent may do the extraction over
   >20 reports; it returns the clusters, not the text).
3. **Verify** each cluster live — Prometheus `http://192.168.40.13:9090` (SERVICES.md), read-only
   `kubectl`. Verdict: `REAL` / `CLEARED` (was real, recovered — say since when) / `FALSE` (never
   true; name the premise that misled it) / `UNVERIFIED` (could not settle — say what read is missing).
4. **Classify** each `REAL`:
   - known: `COVERED <alert>` (firing) / `TRACKED <FU or #issue>` / `NEW`;
   - shape: `BUG` (one change in place fixes it) / `MISSING-PIECE` (a detector, emitter, owner or
     contract that does not exist — design-shaped) / `BY-DESIGN` (true but intended — a dormant
     stack, an event-driven heartbeat);
   - input quality vs the solution it needs: `CAUSE` (the report names the cause the fix needs) /
     `SYMPTOM` (right symptom, cause unknown) / `WRONG-CAUSE`.
5. **Route** each `REAL ∧ NEW` to its island — the island whose
   [`docs/intake/<island>.md`](../../../docs/intake/) facts name the subject (the islands table:
   [`islands/README.md`](../../../islands/README.md)); none fits → `platform (no island)`.
6. **Feed island intake** — per [`intake`](../intake/SKILL.md) step 4's dispatch shape: one
   `mode: apply` sitting per island with findings, each finding one `text:` input with
   `source: operator` (the operator ordered the read; `probe` is not a wired source) and its body
   = subject, the live verification, the report paths and run count, the classification. A
   `MISSING-PIECE` is expected to come back `seat` — that outcome is the datum, not a failure.
   `platform (no island)` findings go to the operator's report, not to a sitting.
7. **Score** — append the read to the spike ledger as a `### Read N` block whose first line is
   `from: <first folder> · to: <last folder>` (the next read's watermark), with the read's narrative,
   the route and the sitting's outcome per fed item, and the counts and `precision = REAL ∧ NEW ∧
   ¬BY-DESIGN / clusters`. Each cluster's verdict, known, shape and input go as ONE row to
   [`docs/spikes/finding-verdicts.jsonl`](../../../docs/spikes/finding-verdicts.jsonl) (`"lane":
   "probe"`, `"read": "Read N"`, `subject`, `ref` = the issue it was fed as) — not as a table in the
   ledger; the Responder dashboard reads the JSONL. Re-read earlier rows' fed items: did the queued fix land, and did it need what the
   report said (`CAUSE`) or something else? That second column is the input-vs-solution measure.
8. **Report** to the operator: the `MISSING-PIECE` findings first (they need a ruling), the
   precision beside the previous reads', the brief defects found.

## Graduation

Owned by the spike (§What would settle it): the read becomes a machine reader — a `probe` intake
source beside `dig` — only once the ledger shows a precision and a `CAUSE` share worth automating;
until then the brief is reshaped from the `FALSE` and `BY-DESIGN` rows.
