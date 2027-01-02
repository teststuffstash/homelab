# review specs — the index

> 🚧 **One page is written** ([own-verdict](own-verdict.md)); its component exists and nothing live calls it. This is the
> list of pages the island will have, with the requirement ids proposed for them. An id here is a proposal until its page exists. What the island is, its members and the rulings behind this
> list: [../README.md](../README.md).

## Rules

- **The process** is pinned, as on every island:
  **[RULES.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/RULES.md)**,
  **[CONVENTIONS.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/CONVENTIONS.md)**.
- **How a page becomes code**: [islands/README.md §Built from the specs](../../README.md#built-from-the-specs-never-copied).
- **What a page looks like**: the template in [the scan's index](../../scan/specs/README.md#contract-page-template).
- **Ids** start with `REVIEW-`.
- **The gate**: homelab's claim lists this root under `extraSpecs`, so a pull request that touches it gets a
  [rows review without evidence](../../README.md#what-every-island-shares-and-what-is-not-built).
- Terms: [docs/glossary.md](../../../docs/glossary.md). "Merge commit" is
  [the scan's definition](../../scan/specs/glossary.md#merge-commit).

## Index

Replay families per page: [../README.md](../README.md#the-replay-families-it-claims).

### Code reviewer

| Page | What it will pin | Proposed ids (`REVIEW-…`) | Status |
|---|---|---|---|
| [`own-verdict`](own-verdict.md) | has this reviewer already judged this content, so that no review starts | `VERDICT-CONTENT`, `OWN-LIVE`, `OWN-MOVED`, `OWN-SAMEPATCH`, `OWN-EDIT`, `OWN-ANOMALY`, `OWN-UNREADABLE` | 🚧 WIP → #5820 — rule-labelled tests in [`tests/test_own_verdict.py`](../tests/test_own_verdict.py) over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |
| `dispatch` | the argv, which end it was, one review per head, the pod's create and labels | `DISPATCH-CLI`, `DISPATCH-OUTCOME` (⚑ gap), `DISPATCH-CURRENCY`, `DISPATCH-ONCE`, `DISPATCH-CREATE`, `DISPATCH-LABELS` | not written |
| `gates` | the stack's off switch and its burnt error budget | `OPTOUT-OFF`, `OPTOUT-ON`, `OPTOUT-UNCLAIMED`, `OPTOUT-UNREADABLE`, `OPTOUT-FILTER`, `OPTOUT-GATE`, `OPTOUT-ONE-READ`, `OPTOUT-SCOPE`, `SLO-BURNT` (⚑ gap), `SLO-CLEAR`, `SLO-UNREADABLE`, `SLO-FILTER`, `SLO-GATE`, `SLO-NO-WITHDRAW` | not written |
| `admission` | what a review asks the gateway, and what it reports back; links launch's rows and states only the differences | `ADMIT-STACK`, `ADMIT-REQUEST`, `ADMIT-DISPATCH`, `ADMIT-WAIT`, `ADMIT-HELD`, `ADMIT-RELEASE` (the #3895 ruling), `OUTCOME-CLASS`, `OUTCOME-SILENT`, `OUTCOME-REPORT`, `OUTCOME-RETRY`, `OUTCOME-RETRY-TIME`, `OUTCOME-NO-SECOND-POST` | not written |
| `session` | what the pod runs with; the harness run itself is launch's page | `POD-TOKEN`, `POD-TOKEN-RENEW`, `POD-MCP`, `RUN-CODEX-PROMPT` | not written |
| `facts` | what the reviewer is told about the pull request | `FACT-ISSUE`, `FACT-FOOTPRINT`, `FACT-DECLARED`, `FACT-COMPELLED`, `FACT-DEPTH`, `FACT-CONTAINER` | not written |
| `lenses` | which rubric and lenses are attached, and which of them may block | `RUBRIC-PICK` (the goal rubric and its fallback), `LENS-SELECT`, `LENS-POSTURE`, `LENS-HARVEST` (an advisory finding is kept without a container too) | not written |
| `verdict` | what ends a session, which commit a verdict files on, the rings after it; what counts as new content is [`REVIEW-VERDICT-CONTENT`](own-verdict.md#review-verdict-content) on `own-verdict` | `VERDICT-TERMINAL`, `VERDICT-ROUND`, `VERDICT-ASIDE`, `VERDICT-PIN`, `VERDICT-DROP`, `VERDICT-SCOPE`, `VERDICT-DEFER`, `VERDICT-TOOLGAP`, `VERDICT-DOORBELL`, `DOORBELL-COORDINATE` | not written |

### Specs reviewer

| Page | What it will pin | Proposed ids (`REVIEW-SPECS-…`) | Status |
|---|---|---|---|
| `specs-gate` | which pull request a tick takes, and what it submits | `CLASSIFY`, `LIVE`, `CODE-FIRST`, `GREEN`, `ANOMALY`, `PARTIAL`, `REOPEN`, `EDIT-READ`, `MECHANICAL`, `PICK`, `ROOTS`, `JOIN`, `ADMIT`, `RETRY`, `SUBMIT`, `DOORBELL`, `EXIT`, `BELTS`, `NO-TOKEN`, `ROW-SCOPE` (⚖ #4109) | not written |
| `specs-pack` | what the reviewer reads | `PACK`, `DIFF-BASE`, `TESTED-TREE`, `LATE-EVIDENCE`, `LISTED`, `STAGED`, `ROUND`, `CONFINE` | not written |

### Security reviewer

The ids come from the operator's rulings of 2027-01-02
([7(a)–(h)](../../../docs/spikes/security-review-in-the-loop.md#ruled-2027-01-02)). **Ruled** = what the requirement
says is decided. **Sitting** = it waits on the design sitting, so no row can be written.

| Page | Proposed id (`REVIEW-SECURITY-…`) | What it will pin | Basis | Status |
|---|---|---|---|---|
| `security-gate` | `ASSEMBLY` | every Goal assembly gets a security review | ruled, 7(a) | not written |
| `security-gate` | `DIFF` | it reads the whole net diff of the Goal's branch against its base, not the children one by one | ruled, 7(a) | not written |
| `security-gate` | `REQUIRED` | its approval is required on an assembly; the ruleset change is the operator's | ruled, 7(a) | not written |
| `security-gate` | `HOLD` | a label any role can set holds a merge until this reviewer approved | ruled, 7(b) | not written |
| `security-gate` | `HOLD-CLEAR` | who may take that label off | ⚑ gap: **sitting**, 7(h) | not written |
| `security-gate` | `BRIEF` | what the reviewer is, and what it runs | ⚑ gap: **sitting**, 7(h) | not written |
| `security-findings` | `BLOCKING` | a finding blocks only when it names the input an attacker sends and the line in this diff that takes it; the worker sees only these | ruled, 7(d) | not written |
| `security-findings` | `FOLLOW-UP` | a real finding outside the diff, or hardening with no input named, becomes one issue for intake | ruled, 7(d) | not written |
| `security-findings` | `DISMISSED` | what cannot apply here is one line of reasoning in a file in the repo, and the next review reads it and does not raise it again | ruled, 7(d) | not written |
| `security-weekly` | `WEEKLY` | a scheduled review, when enough code changed | ruled, 7(c) | not written |
| `security-weekly` | `WEEKLY-THRESHOLD` | what "enough code changes" means | ⚑ gap: **sitting**, 7(h) | not written |
| `security-weekly` | `WEEKLY-FINDINGS` | where the weekly findings go | ⚑ gap: **sitting**, 7(h) | not written |

### All three

| Page | What it will pin | Proposed ids (`REVIEW-…`) | Status |
|---|---|---|---|
| `switch-over` | which member runs in production, its shadow run, its report | `SWITCH-SELECT`, `SWITCH-SHADOW`, `SWITCH-REPORT` | not written |

Terms the pages share: [glossary.md](glossary.md). The recorded worlds: [worlds/README.md](worlds/README.md).

**No page on purpose:** the re-review tool (retired) and the IAC-G04 sentinel (not a member) —
[rulings 3 and 2](../README.md#rulings-the-frame-stands-on).
