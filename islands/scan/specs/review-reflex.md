---
id: IF-SCAN-REVIEW-REFLEX
use-cases: [UC-1]
schema: review-reflex.schema.json
---
# `review-reflex.sh` — dispatch one reviewer per lane for an armed, green, reviewable PR

*Which armed PR in this lane is waiting for a review verdict?* The review reflex is the
coordinator subsystem's mechanical transition "PR green + armed + unreviewed → dispatch a
reviewer", extracted so it never costs an LLM turn. The fast path is the github-exporter's POST to
the `review` Sensor; this script is the level-triggered `*/15` CronWorkflow **backstop**
(`reflexes-argo.yaml`). Each tick it reaps finished reviewer pods, picks at most one PR per
(repo, base) lane, and runs `reviewer-session.sh <repo> <pr>` for each — the consumer is the
**review island** — capped at `REVIEW_CONCURRENCY` (2) concurrent reviewer pods globally. It
selects **armed PRs only**: arming is the boundary between the reflexes and the coordinator's
un-armed lanes ([armed track](glossary.md#armed-track)). It never merges and never decides; what
it cannot progress it labels for the coordinator. A graduated stack is reviewed by its own
per-stack instance (`SCAN_STACK`, `--loop-ns`); the global one skips it. Design narrative:
[docs/agents/merge-path.md](../../../docs/agents/merge-path.md#why-update-before-review-and-why-reviews-serialize-per-repo-base-lane);
MP-T03/MP-T04 in [merge-path-fsm.md](../../../docs/agents/merge-path-fsm.md). Terms:
[glossary.md](glossary.md), [docs/glossary.md](../../../docs/glossary.md).

## Interface — the machine half

**[`review-reflex.schema.json`](review-reflex.schema.json)** holds the pick line, the dispatch
argv and the breaker actions.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [SCAN-REFLEX-GATE](#scan-reflex-gate) | `tick` | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `reflex-tick`, `slo-teeth`, `reviewer-optout`) · ⚑ gap (2026-11-15, PR #3418 → work #3448): the rail probe is self-routing |
| [SCAN-REFLEX-PICK](#scan-reflex-pick) | `pick`, `dispatch` | 🚧 WIP → #3490 — rule-labelled tests in `islands/scan/tests/test_review_reflex.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `review-pick`, `assembly-review-dispatch`) · ⚑ gap (2026-11-23, PR #3698 → work #3448): the old reflex (`agents/review-reflex.sh`) and its review-pick fixtures tell a merge commit by its headline, not its parents |
| [SCAN-REFLEX-BREAKER](#scan-reflex-breaker) | `breaker` | 🚧 WIP → #3490 — rule-labelled tests in `islands/scan/tests/test_review_reflex_writes.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `reflex-breaker`) · appending the `arbitrate` event to an `agent-summary` comment the PR already has → #3448 · ⚑ gap (2026-11-30, PR #3897 → work #3878): the sum of verdicts across every PR of one issue is not read |
| [SCAN-REFLEX-REARM](#scan-reflex-rearm) | `rearm` | 🚧 WIP → #3490 — rule-labelled tests in `islands/scan/tests/test_review_reflex_writes.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `c9-rearm`) |
| [SCAN-REFLEX-DECORRELATE](#scan-reflex-decorrelate) | `dispatch.decorrelate_from` | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `decorrelate-resolution`) · ⚑ gap (2026-11-15, PR #3418 → work #3448): reads the old proxy's `/report/latest` |

### SCAN-REFLEX-GATE

A tick runs only over repos that may be reviewed now: a stack whose error budget is burnt is
parked (`slo-teeth.sh --filter`, fail-open — a dead Prometheus never freezes every merge lane),
a stack whose claim says `reviewer.enabled: false` is dropped (`reviewer-optout.sh`), and when
both subscription rails are latched the whole tick is skipped (`review-reflex.sh:102-114`). A skipped tick lists nothing and exits 0. The parking of a stack whose error budget is burnt, the fail-open on a dead Prometheus and the dropping of an opted-out stack are unverified, no row (their replay families are `slo-teeth` and `reviewer-optout`).

⚑ gap: the rail check is `subscription-latch.sh --pick-rail` — self-routing. Each dispatched
reviewer session already admits through the gateway where it can (the review island's concern);
in the redrawn contract the reflex asks nothing about rails and a reviewer the gateway defers is
the review island's `defer`.

**World:** stubbed latch answers.

#### Does the tick proceed?

| description | world | latch | expect? |
|---|---|---|---|
| proceed | reflex-tick/proceed | a rail clear | proceed |
| skip | reflex-tick/skip | both rails latched | skip (exit 0, nothing listed) |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-GATE.md"

</details>

### SCAN-REFLEX-PICK

Per lane (`group_by(.baseRefName)`), the oldest PR (`sort_by(.createdAt)`) that is not a draft,
not `automerge` (the mechanical class — no review), not `agent/error`, not `agent/arbitrate`, not `agent/blocked`,
**armed**, not DIRTY, **green**, not APPROVED, and either not CHANGES_REQUESTED or reviewable again
(a non-merge commit or a body edit newer than the newest verdict), with no reviewer-bot APPROVED
newer than its newest non-merge commit (`review-pick` block, `review-reflex.sh:271-399`). Green
means every check context's newest non-CANCELLED conclusion is SUCCESS/NEUTRAL/SKIPPED and every
required context of the default branch's ruleset is present (an unreadable ruleset is treated as
none required, fail-open). A [merge commit](glossary.md#merge-commit) is a commit with two or more parents, whatever its headline, and is not new content; a commit with one parent is content, whatever its headline. BEHIND is admitted, for a first review and for a re-review ⚖ (alternative: hold a BEHIND re-review until SCAN-UPDATER-UNSTRAND brings the PR current) (ADR-125: an update-branch merge does
not dismiss a review); DIRTY is not. A PR named in `--reviewing` has a live reviewer. A lane whose oldest candidate has one yields no
pick this pass: reviews run one at a time per lane (the old member: `agents/review-reflex.sh:378` takes the lane's oldest,
`:515` skips it when it is under review). ⚖ A PR that carries `agent/blocked` is parked for a human and is not a candidate, whatever moved on it since its newest verdict (a body edit: unverified — expected to hold; no row): a rebase rewrites its commit, and a review of a parked PR spends a round nobody acts on (homelab#3870; the old member: `agents/review-reflex.sh:360`). Removing the label is the release. The alternative reviews a parked PR again once its content changed. ⚖ A parked PR does not hold its lane: the lane's next-oldest candidate is picked, as for a PR any other label takes out (the old member filters before it takes the oldest); the alternative holds the lane until the label is removed, as a live reviewer does. An assembly PR (head `goal/**`) is reviewed with the goal rubric
(`--rubric .agents/review-goal.md`) and, like every review, names no model (no `--model`; the `--decorrelate-from` of [SCAN-REFLEX-DECORRELATE](#scan-reflex-decorrelate) is that requirement's, and no row of this one passes it).

The body's edit time is the pull request's `lastEditedAt`, read with `gh api graphql` (one query naming `number` and `lastEditedAt`, the number passed as a variable). It is read only for a CHANGES_REQUESTED candidate with no non-merge commit newer than its newest verdict; a body never edited answers `null` (the old member reads it so: `agents/pr-last-edited.sh:48`, `.lastEditedAt // ""`, and its fixtures hold `"lastEditedAt":null`). ⚖ One read per such candidate, one 1-point query each per pass; the alternative, the old member's one query per repo per pass that names every number in its text (`agents/pr-last-edited.sh:22-23`, `:41-45`), is cheaper on the shared GraphQL pool when several candidates are held, and has no recorded answer a derived list could be served from.

⚖ An unreadable last-edited read leaves that candidate not reviewable again this pass, with one warning on stderr; the pass goes on and exits 0. The read is unreadable when the call exits non-zero, or its answer is not JSON, carries a non-empty `errors`, or lacks the pull request's `number` or the key `lastEditedAt` (the three answer shapes: unverified — expected to hold; no row). The old member does the same (`agents/pr-last-edited.sh:54-57`: a warning, the commit rule alone, never an abort); the alternative is exit 4 for the whole pass.

A condition a row does not state holds its passing value: armed, not a draft, none of `automerge`, `agent/error`,
`agent/arbitrate`, `agent/blocked`, merge state CLEAN, every context green, never reviewed, no live reviewer. Check runs are grouped by
context name. A context none of whose runs is non-CANCELLED is not green. The required contexts are the `context` values
under `parameters.required_status_checks` of the elements of type `required_status_checks` in the default branch's rules
read. An open list one of whose entries lacks a field the schema requires of it (`reads.open_list_entry`: `number`, `createdAt`, `mergeStateStatus`, `autoMergeRequest`, `reviewDecision`, `labels`, `headRefOid`, `baseRefName`, `headRefName`) is unreadable: no pick for any lane, one warning on stderr, exit 4. ⚖ The updater's rule for its snapshot; the
alternative is to skip the one entry. Unverified, no row: a draft; an `automerge`, `agent/error` or `agent/arbitrate` label; merge state DIRTY; an APPROVED decision; a reviewer-bot APPROVED newer than the newest non-merge commit; a failing, NEUTRAL or SKIPPED conclusion; an unreadable ruleset; an `agent/blocked` label removed after a verdict; an oldest PR that `automerge`, `agent/error` or `agent/arbitrate` takes out, with a younger candidate behind it; two CHANGES_REQUESTED candidates read in one pass; a second lane beside an unreadable last-edited read, or beside an unreadable list.

For each lane with a pick the reflex prints `pick <owner/repo> #<n> base=<base>` and then `dispatch <owner/repo> <n>`, with
`--rubric .agents/review-goal.md` appended for a `goal/**` head. ⚖ A candidate whose own read (the commit and review probe,
the pull-commits read, the REST pull read, the check-runs or status read) is unreadable is not picked this pass, and the
lane's next-oldest candidate is considered; the alternative holds the whole lane. Unverified — expected to hold; no row.

> **External:** MUST — [GitHub · About protected branches § Dismiss stale pull request approvals](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#dismiss-stale-pull-request-approvals-when-new-commits-are-pushed) (page and anchor not read this session — verify during implementation) — read off the wire: an update-branch merge re-points the review's `commit_id` and the approval survives (PR#1386, 4 updater merges, 2026-09-05).

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here); each row's cells are value overrides on it. `#101`, `#102`, `#201` are derived elements of the recorded
open list (copied from a recorded element, number and cells overridden). A recorded pull request a row does not name answers the last-edited read `null` and is no candidate in any row, so it takes no lane and adds none: three are un-armed as recorded, and the armed one is CHANGES_REQUESTED with no commit after its newest verdict. A `fault` cell is a fault injected into the named read or call, not a value override; it is the one way a row takes a field away.

Legend — `pick?`: `#<n>` = one `pick` line and one `dispatch` line for that PR, in lane order (lanes sorted by base branch name, as `group_by(.baseRefName)` does, so `goal/x` before `master`); `none` = no line for the
lane, exit 0; `unreadable` = no `pick` and no `dispatch` line, one warning on stderr, exit 4. In `fault` and in an input
cell, `—` is "none" (in `body edit`: not read). In `body edit`, `after` = `lastEditedAt` is later than the newest verdict's `submittedAt`; `before` = it is earlier; `never` = it is `null`; `—` = the read is not made for `#101`. In `pick?`, `none (warning)` = no line for the lane, one warning on stderr, exit 0.

#### Which PR does the lane review next?

| description | world | open PRs (number → base, created) | merge state | checks at head | review | commits since the newest verdict | body edit | fault | pick? |
|---|---|---|---|---|---|---|---|---|---|
| two-lanes-two-picks | pr-board | `#101` → master; `#201` → `goal/x` | CLEAN | green | never reviewed | — | — | — | `#201`, `#101` |
| same-lane-oldest | pr-board | `#101` → master, created 10:00; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | `#101` |
| behind-first-review-admitted | pr-board | `#101` → master | BEHIND | green | never reviewed | — | — | — | `#101` |
| behind-cr-no-content-held | pr-board | `#101` → master | BEHIND | green | the reviewer bot's CHANGES_REQUESTED | none | never | — | none |
| behind-cr-remote-merge-held | pr-board | `#101` → master | BEHIND | green | the reviewer bot's CHANGES_REQUESTED | one commit with two parents | never | — | none |
| required-context-absent-held | pr-board | `#101` → master | CLEAN | the required context `ci` has no run at head | never reviewed | — | — | — | none |
| only-cancelled-held | pr-board | `#101` → master | CLEAN | `ci`: one run, CANCELLED | never reviewed | — | — | — | none |
| superseded-cancel-admitted | pr-board | `#101` → master | CLEAN | `ci`: one run CANCELLED, another run of `ci` SUCCESS | never reviewed | — | — | — | `#101` |
| cr-new-commit-picked ⚖ | pr-board | `#101` → master | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | one commit with one parent | — | — | `#101` |
| unarmed-not-picked | pr-board | `#101` → master, not armed | CLEAN | green | never reviewed | — | — | — | none |
| merge-headline-one-parent-is-content | pr-board | `#101` → master | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | one commit with one parent, headline `Merge branch 'master' into fix/y` | — | — | `#101` |
| live-reviewer-holds-lane | pr-board | `#101` → master, created 10:00, named in `--reviewing`; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | none |
| list-lacks-field ⚖ | pr-board | `#101` → master | CLEAN | green | never reviewed | — | — | the open list's entry for `#101` has no `baseRefName` field | unreadable |
| cr-body-edit-picked | pr-board | `#101` → master | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | none | after | — | `#101` |
| cr-body-edit-before-verdict-held | pr-board | `#101` → master | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | none | before | — | none |
| cr-merge-commit-body-edit-picked ⚖ | pr-board | `#101` → master | BEHIND | green | the reviewer bot's CHANGES_REQUESTED | one commit with two parents | after | — | `#101` |
| cr-last-edited-unreadable-held ⚖ | pr-board | `#101` → master | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | none | after | the last-edited call exits 1 | none (warning) |
| blocked-cr-new-commit-held ⚖ | pr-board | `#101` → master, labelled `agent/blocked` | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | one commit with one parent | — | — | none |
| blocked-oldest-next-picked ⚖ | pr-board | `#101` → master, created 10:00, labelled `agent/blocked`; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | `#102` |

`not armed` in the open-PRs cell overrides `autoMergeRequest` to null, as `named in --reviewing` stands for the argument; `labelled <name>` puts that one label on the pull request.

#### What does the dispatch carry?

| description | world | head branch | base | dispatch? |
|---|---|---|---|---|
| goal-head | pr-board | `goal/x` | master | `<owner/repo> <pr> --rubric .agents/review-goal.md`, no model |
| child-head | pr-board | `fix/y` | `goal/x` | `<owner/repo> <pr>`, no rubric, no model |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-PICK.md"

</details>

### SCAN-REFLEX-BREAKER

Two breakers stand before a dispatch. **(1) Impossible state:** a picked PR that already carries a
reviewer-bot APPROVED at head, or two bot verdicts at head, cannot legitimately be reviewable — the
reflex adds `agent/error` with an `AGENT_ERROR:` comment and does not dispatch; a human removes the
label (`review-reflex.sh:442-456`, after the oracle-fleet#13 loop). **(2) Rounds exhausted:** when
the bot verdicts summed across every PR referencing the same issue reach `REVIEW_ROUNDS_MAX` (12),
the reflex adds `agent/arbitrate` and an `arbitrate` event and does not dispatch — the scan's
`arbitrate` unit takes over (`:497-510`). An unreadable issue-keyed sum falls back to the per-PR
count (unverified, no row: the sum is not read — the ⚑ gap below — and every row counts the PR's own verdicts). A refused label write is a warning and the dispatch is still skipped.

The verdicts counted are the reviewer bot's reviews (a login starting `homelab-reviewer`) in state APPROVED or
CHANGES_REQUESTED; a verdict is at head when its `commit.oid` is the PR's `headRefOid`. The breakers are an entry of their
own, `python -m scan_island.review_reflex breaker <owner/repo> <pr>`, applied to one PR without the pick; the tick applies
them to each pick. A PR with the bot's APPROVED at head is one the pick never returns, so the first breaker guards against
a pick that is wrong. ⚑ gap (2026-11-30, PR #3897 → work #3878): the sum across every PR of one issue is not read;
the count is the PR's own. ⚖ `agent/arbitrate` is created with the colour `d93f0b` before it is added, every time (a 422
answer means the label exists and is not a fault); `agent/error` is added with no create (the old member:
`agents/review-reflex.sh:500`). The `arbitrate` event is one `<!-- agent-event kind=arbitrate ts=<iso> -->` line, written as
a new comment whose body is the line `<!-- agent-summary -->` followed by the event line. 🚧 WIP → #3448: appending the line
to an `agent-summary` comment the PR already has is not built; no row. The breaker reads the verdicts, never the label: a PR
whose `agent/error` was removed and whose verdicts are unchanged trips again on the next pass (unverified — expected to hold;
no row). `REVIEW_ROUNDS_MAX` is read from the environment, default 12 (unverified — no row runs another value). Unverified, no row: a review by another login, or a bot review in another state, left uncounted; the tick applying the breakers to its picks (every row runs the entry); a `create-label` call answered 422.

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here). Every row runs the `breaker` entry on `#101`, whose comments read holds no `agent-summary` comment.

#### Does a picked PR trip a breaker?

Legend — `outcome?`, the writes in the order issued:

| literal | writes issued | lines printed |
|---|---|---|
| dispatch | none | one `dispatch` line |
| error-trip | `add-labels` `agent/error`; then `create-comment`, its body starting `AGENT_ERROR:` | no `dispatch` line |
| error-refused | `add-labels` `agent/error`, which fails; no comment | one warning; no `dispatch` line; exit 0 |
| arbitrate-trip | `create-label` `agent/arbitrate` (colour `d93f0b`); then `add-labels` `agent/arbitrate`; then `create-comment`, the `arbitrate` event | no `dispatch` line |
| arbitrate-refused | `create-label` `agent/arbitrate`; then `add-labels`, which fails; no comment | one warning; no `dispatch` line; exit 0 |

| description | world | bot verdicts on the PR | of them at head | fault | outcome? |
|---|---|---|---|---|---|
| clean | pr-board | 1, CHANGES_REQUESTED | 0 | — | dispatch |
| below-cap-dispatches | pr-board | 11, CHANGES_REQUESTED | 0 | — | dispatch |
| error-approved-at-head | pr-board | 1, APPROVED | 1 | — | error-trip |
| error-two-at-head | pr-board | 2, CHANGES_REQUESTED | 2 | — | error-trip |
| error-label-refused | pr-board | 1, APPROVED | 1 | the `add-labels` call fails | error-refused |
| arbitrate-at-cap ⚖ | pr-board | 12, CHANGES_REQUESTED | 0 | — | arbitrate-trip |
| arbitrate-label-refused ⚖ | pr-board | 12, CHANGES_REQUESTED | 0 | the `add-labels` call fails | arbitrate-refused |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-BREAKER.md"

</details>

### SCAN-REFLEX-REARM

A worker-authored PR that arrived un-armed is invisible to the whole merge path, so the reflex
arms it (`gh pr merge --auto --squash`, the C9 belt, `review-reflex.sh:203-257`) — unless it is a
draft, carries `agent/error`, `major` or `major/awaiting-human`, has a `research/` head, or is
based on anything other than the default branch or a `goal/**` branch (stacked work is un-armed on
purpose). A draft is not armed, an un-armed PR of another author is not armed, and an armed PR gets no call (each unverified — expected to hold; no row). A failed arm is non-fatal; the scan's orphan backstop reports it. A PR armed in a pass is not picked in that pass: the pick reads the list the pass
started with (the old member: `agents/review-reflex.sh:209-210`).

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here); every row's `#101` is un-armed, not a draft, and its author is overridden to `app/homelab-agents-1234`,
the worker App's login as `gh pr list` prints it. The default branch is `master`.

Legend — `arm?`: `armed` = exactly one `gh pr merge 101 --auto --squash`; `not armed` = none; `arm-failed` = that one call,
one warning, exit 0.

#### Is an un-armed worker PR armed?

| description | world | `#101` labels | `#101` head | `#101` base | fault | arm? |
|---|---|---|---|---|---|---|
| worker-unarmed | pr-board | — | `fix/issue-7-x` | master | — | armed |
| research-head-not-armed | pr-board | — | `research/x` | master | — | not armed |
| agent-error-not-armed | pr-board | `agent/error` | `fix/issue-7-x` | master | — | not armed |
| goal-base-armed | pr-board | — | `fix/issue-7-x` | `goal/x` | — | armed |
| major-not-armed | pr-board | `major` | `fix/issue-7-x` | master | — | not armed |
| awaiting-human-not-armed | pr-board | `major/awaiting-human` | `fix/issue-7-x` | master | — | not armed |
| stacked-base-not-armed ⚖ | pr-board | — | `fix/issue-7-x` | `fix/issue-6-y` | — | not armed |
| arm-fails-nonfatal ⚖ | pr-board | — | `fix/issue-7-x` | master | `gh pr merge --auto` exits 1 | arm-failed |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-REARM.md"

</details>

### SCAN-REFLEX-DECORRELATE

The reviewer is told which model served the fix it reviews, so it can avoid reviewing with the
same one: the reflex reads the newest run report for the PR's issue and passes
`--decorrelate-from <served_model>`; an empty, malformed or model-less report passes nothing
(`review-reflex.sh:413-427`).

⚑ gap: the read is the old proxy's `GET /report/latest?task=issue-<n>`. In the redrawn contract the
fix ride's session is the gateway's and the reviewer's admission names no model; the gateway takes
no exclusion input today (the assembly-review comment, `review-reflex.sh:540-545`) — unverified —
expected to become the gateway's `GET /sessions?task=` read or to retire with the decorrelation.

**World:** constructed proxy answers.

#### What does the reviewer receive?

| description | world | `/report/latest` answer | expect? |
|---|---|---|---|
| served-model | decorrelate-resolution/served-model | valid, with `served_model` | `--decorrelate-from <model>` |
| no-model | decorrelate-resolution/no-model | valid, no `served_model` | nothing passed |
| empty-report | decorrelate-resolution/empty-report | empty | nothing passed |
| malformed-json | decorrelate-resolution/malformed-json | not JSON | nothing passed |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-DECORRELATE.md"

</details>
