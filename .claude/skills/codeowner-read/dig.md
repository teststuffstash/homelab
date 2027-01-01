# codeowner-read family — the deep dig

Paths: ^agents/(deep-dig-select\.sh|deep-dig-test\.sh|deep-dig-fixtures/.*|coordinator/deep-dig-argo\.yaml)$

The [deep dig](../../../docs/glossary.md): the scheduled, grouped half of alert triage (ADR-148) —
its selector, its harness and its CronWorkflow. A PR whose non-replay `agents/` paths are all in
the line above is read against this slice. The dig has no island yet; with the responder it
belongs to the fresh intake build [`islands/README.md`](../../../islands/README.md) lists as not
started, so this slice is a part of agent-loop, written on the operator's word (2026-12-29).

## Read once, at the reader's start

| file | why |
|---|---|
| [`docs/adr.md`](../../../docs/adr.md), the ADR-110 and ADR-148 blocks only | the big/small rubric; the dig/responder split by `triage` label |
| [`.agents/review.md`](../../../.agents/review.md) | what the code reviewer has already judged — not repeated here |
| [`docs/agents/roles.md`](../../../docs/agents/roles.md), the **deep dig** bullet only | the owning text: predicate, the explained set, re-tests, grouping, the finding record, what the session may write — a PR that changes one of these and leaves the bullet is a doc-currency finding |
| [`agents/deep-dig-select.sh`](../../../agents/deep-dig-select.sh), the header comment (to the first function) | the selector's steps and constants, the digest shape (`deep-dig-digest/v1`); the finding (`dig-finding/v1`) is named above `cmd_harvest`, its fields in the brief's output contract in the workflow |
| [`agents/coordinator/deep-dig-argo.yaml`](../../../agents/coordinator/deep-dig-argo.yaml), the header comment and the one script step | how a run clones master, selects, admits, runs the session, harvests and uploads |
| [`islands/intake/scripts/intake-select.sh`](../../../islands/intake/scripts/intake-select.sh), the header's `--source dig` paragraph and the `# ── --source dig` block | a reader of the finding: which fields island intake keys on (the others are in §Seams: the path is the id) |
| [`docs/intake/agent-loop.md`](../../../docs/intake/agent-loop.md) | write tiers, gates, what deploys on merge |

## Read per PR

- The diff, to find the seams — its correctness is the code reviewer's. Around each hunk the
  whole function it sits in (`deep-dig-select.sh`) or the whole scenario (`deep-dig-test.sh`).
  Never the harness whole: it is about 13k tokens.
- Every other reader of a key, field or line the diff changes: `grep` the name over `agents/`,
  `islands/intake/` and `argocd/resources/pushgateway/` (the alert rules on the lane's gauges) on master, and read each hit's function.
- The issue the PR closes, and the Goal it names as parent.

Never `docs/agents/` as a whole, and never `responder-argo.yaml` whole (about 40k tokens): the
subject cascade the selector extracts from it is read at its `>>>REPLAY:responder-subject>>>` block.

## The flow spine

One alert, end to end:

| hop | where |
|---|---|
| an alert stands or recurs: Alertmanager's firing set, Prometheus's `ALERTS` series per day | `dig_fetch_am`, `dig_fetch_prom_day` |
| it gets a subject and a host from the responder's cascade | `dig_subject`, the block extracted from `responder-argo.yaml` |
| the explained set removes it or keeps it: window, open issue, follow-up, `dig-explained:` line, a prior finding | the `explain_*` functions, `dug_within`, `stale_explanation` |
| the rest are grouped by onset hour and host, capped, written as the digest | `cmd_select` |
| the workflow admits one session, which reads the digest and prints one finding per group | `deep-dig-argo.yaml` |
| the harvest stamps each finding with its group's `members` and writes it locally; the workflow uploads it | `cmd_harvest`; `_ts_put` in `deep-dig-argo.yaml` |
| the next night's selector reads the findings back as its prior set; island intake reads them as inputs; the outcomes page counts them | `dig_prior_findings`; `intake-select.sh --source dig`; `triage_outcomes.py` |

The loop closes on itself: a key the selector writes tonight is a key it must match tomorrow, in
findings written before the PR merged.

## Seams this family usually crosses

- **Selector ↔ its own earlier findings.** A changed subject or `members` key meets findings
  already in the bucket, written with the old key. `dig_prior_findings` reads back the longer of
  `DIG_REDIG_DAYS` (7, `explain_prior`) and `DIG_RETEST_HOLD_D` (14, the re-test hold of
  `dug_within`). Say what an old finding does to the new selector: a lost hold, a second dig of
  the same thing, or nothing.
- **One alert, two candidate sources.** A firing candidate comes from Alertmanager, a quiet
  recurring one from the daily `ALERTS` reads. A change that keys the two differently says what a
  finding written for one does to a candidate of the other.
- **Selector ↔ the responder.** The subject cascade is the responder's, and `group-keys` is called
  by the responder's `now` lane. A change to either names what the responder does with it.
- **Finding ↔ island intake.** `intake-select.sh --source dig` keys an input on fields of the
  finding. A changed field names that reader and its filters: the verdict list
  (`INTAKE_DIG_VERDICTS`) and the owner (`finding_owner`).
- **Finding ↔ the outcomes page.** [`agents/triage_outcomes.py`](../../../agents/triage_outcomes.py)
  reads `finding-*.json` and the digest for the responder dashboard; the alert name there is a label.
- **The finding's path is its id.** A finding's join key is its bucket path without `.json`. Five
  readers hold the layout `homelab/dig-<date>/<run>/finding-*.json`: the selector's own read-back
  (the glob in `dig_prior_findings`, which fails silently and so drops both hold windows), the
  outcomes page, `intake-select.sh` (`fid`), intake's receipts ledger and the
  [board-sweep](../board-sweep/SKILL.md) skill. A change to the run directory or the file name
  names all five.
- **What the explained set parses.** The `explain_*` functions read things others write: the
  window ConfigMap, and the `dig-explained:` lines in meta-state and inside open items of
  `docs/follow-ups.md` (one parser; an item's bare mention of an alert explains nothing). A PR that tightens one of those parsers names the writer.
- **Workflow ↔ its alert and its admission.** `DeepDigStale`
  (`argocd/resources/pushgateway/`) reads the `deep_dig_last_run_timestamp_seconds` the workflow
  pushes, and the workflow sources `agents/gateway-admit.sh` for its one session.
- **Selector ↔ the live alert surface.** A rule about labels or series holds only for the labels
  the cluster carries. Where the PR leans on it, one read of Prometheus's `ALERTS` series or the
  Alertmanager API through `devbox run -- kubectl --kubeconfig tofu/kubeconfig …`, shown with its result.
- **Master ↔ the workflow.** The run clones master, so a merge is the deploy: the next 03:30Z run
  takes it, and `DIG_MAX_GROUPS` bounds what one night can do with a re-keyed set.
- **The harness ↔ its riders.** `deep-dig-test.sh` starts other suites beside its own scenarios:
  the island intake harness (three parts), `island-rules-digest-test.sh`,
  `tool-usage-index-test.py`, `triage-outcomes-test.py` and `kube-reads-test.sh`. A change to how
  it runs them names the lane whose gate it moves.

## The island row

The dig has no spec root. The reader reports whether the changed behaviour is one an
`INTAKE-` requirement already holds ([`islands/intake/specs/`](../../../islands/intake/specs/README.md)),
or `none`. `none` is the usual answer until the intake build starts; it is kept in the approval
record and recorded nowhere else.
