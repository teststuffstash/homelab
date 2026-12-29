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
it cannot progress it labels for the coordinator. Every stack of the stacks file is reviewed by its own
per-stack instance (`SCAN_STACK`, `--loop-ns`); a run without `SCAN_STACK` leaves all of them to it
([SCAN-REFLEX-RUN](#scan-reflex-run)). Design narrative:
[docs/agents/merge-path.md](../../../docs/agents/merge-path.md#why-update-before-review-and-why-reviews-serialize-per-repo-base-lane);
MP-T03/MP-T04 in [merge-path-fsm.md](../../../docs/agents/merge-path-fsm.md). Terms:
[glossary.md](glossary.md), [docs/glossary.md](../../../docs/glossary.md).

## Interface — the machine half

**[`review-reflex.schema.json`](review-reflex.schema.json)** holds the pick line, the dispatch
argv and the breaker actions.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [SCAN-REFLEX-GATE](#scan-reflex-gate) | `tick` | 🚧 WIP → #3448 — no evidence pipeline yet (fixture: `reflex-tick`, `slo-teeth`, `reviewer-optout`) · ⚑ gap (2026-11-15, PR #3418 → work #3448): the rail probe is self-routing |
| [SCAN-REFLEX-PICK](#scan-reflex-pick) | `pick`, `dispatch` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_review_reflex.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `review-pick`, `assembly-review-dispatch`) · ⚑ gap (2026-11-23, PR #3698 → work #3448): the old reflex (`agents/review-reflex.sh`) and its review-pick fixtures tell a merge commit by its headline, not its parents |
| [SCAN-REFLEX-BREAKER](#scan-reflex-breaker) | `breaker`, `reads.body_edits` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_review_reflex_writes.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `reflex-breaker`) · appending the `arbitrate` event to an `agent-summary` comment the PR already has → #3448 · ⚑ gap (2026-11-30, PR #3897 → work #4709): the sum of verdicts across every PR of one issue is not read |
| [SCAN-REFLEX-REARM](#scan-reflex-rearm) | `rearm` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_review_reflex_writes.py` over recorded world `pr-board`; no evidence publisher for this root (comparison: `c9-rearm`) |
| [SCAN-REFLEX-RUN](#scan-reflex-run) | `run` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_review_tick.py` over recorded worlds `pr-board` and `kube-reviewers`; no evidence publisher for this root |

### SCAN-REFLEX-GATE

A tick runs only over repos that may be reviewed now: a stack whose error budget is burnt is
parked (`slo-teeth.sh --filter`, fail-open — a dead Prometheus never freezes every merge lane),
a stack whose claim says `reviewer.enabled: false` is dropped (`reviewer-optout.sh`), and when
both subscription rails are latched the whole tick is skipped (`review-reflex.sh:102-114`). A skipped tick lists nothing and exits 0. The parking of a stack whose error budget is burnt, the fail-open on a dead Prometheus and the dropping of an opted-out stack are unverified, no row (their replay families are `slo-teeth` and `reviewer-optout`).

⚑ gap: the rail check is `subscription-latch.sh --pick-rail` — self-routing. Each dispatched
reviewer session already admits through the gateway where it can (the review island's concern);
in the redrawn contract the reflex asks nothing about rails and a reviewer the gateway defers is
the review island's `defer`.

**World:** the replay family `reflex-tick`: each row's world is its case, `reflex-tick/<case>` ([worlds/README.md](worlds/README.md#family-worlds-fixture-local-worldsname-named-in-rowspsv)), a stub of `subscription-latch.sh` that answers `--pick-rail` as the row's `latch` cell states.

Legend — `expect?`: `proceed` = the gate does not end the tick: it logs one line that names the clear rail and says the tick proceeds, and no skip line; `skip (exit 0, nothing listed)` = the gate logs one skip line and the tick exits 0 there, before any list read. In `latch`, `a rail clear` = at least one of the two subscription rails is not latched.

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
`:515` skips it when it is under review). ⚖ A PR that carries `agent/blocked` is parked for a human and is not a candidate, whatever moved on it since its newest verdict (a body edit: unverified — expected to hold; no row): a rebase rewrites its commit, and a review of a parked PR spends a round nobody acts on (homelab#3870; the old member: `agents/review-reflex.sh:360`). Removing the label is the release. The alternative reviews a parked PR again once its content changed. ⚖ A parked PR does not hold its lane: the lane's next-oldest candidate is picked, as for a PR any other label takes out (the old member filters before it takes the oldest); the alternative holds the lane until the label is removed, as a live reviewer does. ⚖ An unreadable ruleset asks for no required context, so a pull request whose `ci` never ran can be reviewed on that pass, with one warning on stderr; the pass goes on and exits 0. The alternative holds every lane while the read fails. An assembly PR (head `goal/**`) is reviewed with the goal rubric
(`--rubric .agents/review-goal.md`) and, like every review, names no model (no `--model`).

⚖ A verdict of the reviewer bot (its review in state APPROVED or CHANGES_REQUESTED) stands on the commit GitHub shows it on, the review's `commit.oid` in the commit and review probe. When that commit is one of the pull request's commits and its `committedDate` is not earlier than the newest non-merge commit's, the verdict counts as newer than that non-merge commit, whatever its `submittedAt`: GitHub moves an approval onto a later commit that leaves the pull request's diff as it was. An APPROVED so shown takes the pull request out of the pick. A CHANGES_REQUESTED so shown leaves it reviewable again by a body edit later than the newest verdict's `submittedAt`, and by nothing else. The alternative, the `submittedAt` alone, picks an approved pull request again, and the first breaker ([SCAN-REFLEX-BREAKER](#scan-reflex-breaker)) puts `agent/error` on it (homelab#5167).

⚖ Only the reviewer bot's verdicts are read so; another reviewer's counts by its `submittedAt` (unverified — expected to hold; no row). The launcher's own gate reads the bot's verdicts only (`agents/reviewer-session.sh`). The alternative, every reviewer's, holds a pull request for a verdict the launcher does not count.

Any other bot verdict counts by its `submittedAt`: one shown on a commit of the pull request with an earlier `committedDate` than the newest non-merge commit's, one whose `commit` is `null`, and one whose `commit.oid` is none of the pull request's commits (the last two: unverified — expected to hold; no row). Unverified — expected to hold, no row: a shown commit with the very `committedDate` of the newest non-merge commit but another commit than it; an APPROVED shown on the newest content with a body edit after it; a verdict shown on a merge commit older than the newest non-merge commit. 🚧 WIP → #3448: a verdict filed on another commit that gives the pull request the same diff (a rebase) is not read as standing on the newest one; no row. Such a pull request is picked, and the launcher's own gate refuses it (`agents/pr-same-patch.sh`, homelab#4786).

The body's edit time is the pull request's `lastEditedAt`, read with `gh api graphql` (one query naming `number` and `lastEditedAt`, the number passed as a variable). It is read only for a CHANGES_REQUESTED candidate with no non-merge commit newer than its newest verdict; a body never edited answers `null` (the old member reads it so: `agents/pr-last-edited.sh:48`, `.lastEditedAt // ""`, and its fixtures hold `"lastEditedAt":null`). ⚖ One read per such candidate, one 1-point query each per pass; the alternative, the old member's one query per repo per pass that names every number in its text (`agents/pr-last-edited.sh:22-23`, `:41-45`), is cheaper on the shared GraphQL pool when several candidates are held, and has no recorded answer a derived list could be served from.

⚖ An unreadable last-edited read leaves that candidate not reviewable again this pass, with one warning on stderr; the pass goes on and exits 0. The read is unreadable when the call exits non-zero, or its answer is not JSON, carries a non-empty `errors`, or lacks the pull request's `number` or the key `lastEditedAt` (the three answer shapes: unverified — expected to hold; no row). The old member does the same (`agents/pr-last-edited.sh:54-57`: a warning, the commit rule alone, never an abort); the alternative is exit 4 for the whole pass.

A condition a row does not state holds its passing value: armed, not a draft, none of `automerge`, `agent/error`,
`agent/arbitrate`, `agent/blocked`, merge state CLEAN, every context green, every required context of the default branch's rules present at head, never reviewed, no live reviewer; a verdict a row states is shown on the newest commit made before it. Check runs are grouped by
context name. A context none of whose runs is non-CANCELLED is not green. The required contexts are the `context` values
under `parameters.required_status_checks` of the elements of type `required_status_checks` in the default branch's rules
read. An open list one of whose entries lacks a field the schema requires of it (`reads.open_list_entry`: `number`, `createdAt`, `mergeStateStatus`, `autoMergeRequest`, `reviewDecision`, `labels`, `headRefOid`, `baseRefName`, `headRefName`) is unreadable: no pick for any lane, one warning on stderr, exit 4. ⚖ The updater's rule for its snapshot; the
alternative is to skip the one entry. Unverified, no row: a reviewer-bot APPROVED newer than the newest non-merge commit by its `submittedAt` alone; a check run concluded anything but SUCCESS, NEUTRAL, SKIPPED, FAILURE or CANCELLED; a commit status PENDING or ERROR; two non-CANCELLED runs of one context; an `agent/blocked` label removed after a verdict; two CHANGES_REQUESTED candidates read in one pass; a second lane beside an unreadable last-edited read, or beside an unreadable list.

For each lane with a pick the reflex prints `pick <owner/repo> #<n> base=<base>` and then `dispatch <owner/repo> <n>`, with
`--rubric .agents/review-goal.md` appended for a `goal/**` head. ⚖ A candidate whose own read (the commit and review probe,
the pull-commits read, the REST pull read, the check-runs or status read) is unreadable is not picked this pass, and the
lane's next-oldest candidate is considered; the alternative holds the whole lane. Unverified — expected to hold; no row.

> **External:** MUST — [GitHub · About protected branches § Dismiss stale pull request approvals](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#dismiss-stale-pull-request-approvals-when-new-commits-are-pushed) (page and anchor not read this session — verify during implementation) — read off the wire: an update-branch merge re-points the review's `commit_id` and the approval survives (PR#1386, 4 updater merges, 2026-09-05), and a commit with one parent that changes no file moves it too (PR#5167, `ac04e01e`, 2026-12-24). In the repository's 300 newest pull requests (read 2026-12-24) each of the 343 approvals followed by merge commits only was shown on a later commit, and none of the 62 CHANGES_REQUESTED followed by any commit was.

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here); each row's cells are value overrides on it. `#101`, `#102`, `#201` are derived elements of the recorded
open list (copied from a recorded element, number and cells overridden). A recorded pull request a row does not name answers the last-edited read `null` and is no candidate in any row, so it takes no lane and adds none: three are un-armed as recorded, and the armed one is CHANGES_REQUESTED with no commit after its newest verdict. A `fault` cell is a fault injected into the named read or call, not a value override; it is the one way a row takes a field away.

Legend — `pick?`: `#<n>` = one `pick` line and one `dispatch` line for that PR, in lane order (lanes sorted by base branch name, as `group_by(.baseRefName)` does, so `goal/x` before `master`); `none` = no line for the
lane, exit 0; `unreadable` = no `pick` and no `dispatch` line, one warning on stderr, exit 4. In `fault` and in an input
cell, `—` is "none" (in `body edit`: not read). In `body edit`, `after` = `lastEditedAt` is later than the newest verdict's `submittedAt`; `before` = it is earlier; `never` = it is `null`; `—` = the read is not made for `#101`. In `pick?`, `none (warning)` = no line for the lane, one warning on stderr, exit 0. `#<n>` (warning) = the lines of `#<n>`, and one warning on stderr, exit 0.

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
| cr-last-edited-unreadable-held ⚖ | pr-board | `#101` → master | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | none | after | `#101`'s last-edited call exits 1 | none (warning) |
| blocked-cr-new-commit-held ⚖ | pr-board | `#101` → master, labelled `agent/blocked` | CLEAN | green | the reviewer bot's CHANGES_REQUESTED | one commit with one parent | — | — | none |
| blocked-oldest-next-picked ⚖ | pr-board | `#101` → master, created 10:00, labelled `agent/blocked`; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | `#102` |
| draft-oldest-next-picked | pr-board | `#101` → master, created 10:00, a draft; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | `#102` |
| automerge-oldest-next-picked | pr-board | `#101` → master, created 10:00, labelled `automerge`; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | `#102` |
| error-oldest-next-picked | pr-board | `#101` → master, created 10:00, labelled `agent/error`; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | `#102` |
| arbitrate-oldest-next-picked | pr-board | `#101` → master, created 10:00, labelled `agent/arbitrate`; `#102` → master, created 11:00 | CLEAN | green | never reviewed | — | — | — | `#102` |
| in-conflict-held | pr-board | `#101` → master | DIRTY | green | never reviewed | — | — | — | none |
| approved-decision-held | pr-board | `#101` → master | CLEAN | green | another reviewer's APPROVED, and the review decision is APPROVED | none | — | — | none |
| failed-check-held | pr-board | `#101` → master | CLEAN | `ci`: one run, FAILURE | never reviewed | — | — | — | none |
| failed-status-held | pr-board | `#101` → master | CLEAN | the commit status `iac-sentinel` is FAILURE | never reviewed | — | — | — | none |
| running-check-held | pr-board | `#101` → master | CLEAN | `ci`: one run, in progress | never reviewed | — | — | — | none |
| neutral-check-admitted | pr-board | `#101` → master | CLEAN | `ci`: one run, NEUTRAL | never reviewed | — | — | — | `#101` |
| skipped-check-admitted | pr-board | `#101` → master | CLEAN | `ci`: one run, SKIPPED | never reviewed | — | — | — | `#101` |
| rules-unreadable-admitted ⚖ | pr-board | `#101` → master | CLEAN | the required context `ci` has no run at head | never reviewed | — | — | the read of the default branch's rules exits 1 | `#101` (warning) |

`not armed` in the open-PRs cell overrides `autoMergeRequest` to null, as `named in --reviewing` stands for the argument; `labelled <name>` puts that one label on the pull request. `a draft` sets `draft` to true in the pull request's REST pull read. A `checks at head` cell that names one context leaves every other context green. `another reviewer's` is a login other than the reviewer bot's. A `review` cell that names a CHANGES_REQUESTED sets the pull request's `reviewDecision` to `CHANGES_REQUESTED`, the CHANGES_REQUESTED the pick reads.

#### Does a verdict GitHub moved to a later commit count?

Legend: every row is `#101` → master with one verdict, the `review` cell's. Its `reviewDecision` is `REVIEW_REQUIRED` beside an APPROVED (a code owner's review is still missing) and `CHANGES_REQUESTED` beside a CHANGES_REQUESTED. The pull request has one commit with one parent made before the verdict, and then the commits of `commits since the newest verdict`, oldest first. `shown on` is the commit the verdict's `commit.oid` names: `the older commit` is the one made before the verdict, the other two name a commit made since it. `body edit` and `pick?` read as in the table above.

| description | world | review | commits since the newest verdict | shown on | body edit | pick? |
|---|---|---|---|---|---|---|
| approved-moved-to-content-held ⚖ | pr-board | the reviewer bot's APPROVED | one commit with one parent | the commit with one parent | — | none |
| approved-moved-to-merge-held ⚖ | pr-board | the reviewer bot's APPROVED | one commit with one parent, then one commit with two parents | the commit with two parents | — | none |
| approved-not-moved-picked | pr-board | the reviewer bot's APPROVED | one commit with one parent | the older commit | — | `#101` |
| cr-moved-held ⚖ | pr-board | the reviewer bot's CHANGES_REQUESTED | one commit with one parent | the commit with one parent | never | none |
| cr-moved-below-merge-held ⚖ | pr-board | the reviewer bot's CHANGES_REQUESTED | one commit with one parent, then one commit with two parents | the commit with one parent | never | none |
| cr-moved-body-edit-picked | pr-board | the reviewer bot's CHANGES_REQUESTED | one commit with one parent | the commit with one parent | after | `#101` |

#### What does the dispatch carry?

Legend: every row is `#101`, the one candidate, with the row's `head branch` and `base`; `dispatch?` is the arguments of its `dispatch` line, `<pr>` being 101.

| description | world | head branch | base | dispatch? |
|---|---|---|---|---|
| goal-head | pr-board | `goal/x` | master | `<owner/repo> <pr> --rubric .agents/review-goal.md`, no model |
| child-head | pr-board | `fix/y` | `goal/x` | `<owner/repo> <pr>`, no rubric, no model |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-PICK.md"

</details>

### SCAN-REFLEX-BREAKER

Two breakers stand before a dispatch. **(1) Impossible state:** a picked PR that already carries a
reviewer-bot APPROVED at head, or a bot verdict at head that no edit of the PR's body answers before the next one (below), cannot legitimately be reviewable — the
reflex adds `agent/error` with an `AGENT_ERROR:` comment and does not dispatch; a human removes the
label (`review-reflex.sh:442-456`, after the oracle-fleet#13 loop). **(2) Rounds exhausted:** when
the bot verdicts summed across every PR referencing the same issue reach `REVIEW_ROUNDS_MAX` (12),
the reflex adds `agent/arbitrate` and an `arbitrate` event and does not dispatch — the scan's
`arbitrate` unit takes over (`:497-510`). An unreadable issue-keyed sum falls back to the per-PR
count (unverified, no row: the sum is not read — the ⚑ gap below — and every row counts the PR's own verdicts). A refused label write is a warning: no comment is written, the dispatch is still skipped, and the entry exits 0.

The verdicts counted are the reviewer bot's reviews (a login starting `homelab-reviewer`) in state APPROVED or
CHANGES_REQUESTED; a verdict is at head when its `commit.oid` is the PR's `headRefOid`. The breakers are an entry of their
own, `python -m scan_island.review_reflex breaker <owner/repo> <pr>`, applied to one PR without the pick; the tick applies
them to each pick. A PR with the bot's APPROVED at head is one the pick never returns, so the first breaker guards against
a pick that is wrong. ⚑ gap (2026-11-30, PR #3897 → work #4709): the sum across every PR of one issue is not read;
the count is the PR's own. ⚖ `agent/arbitrate` is created with the colour `d93f0b` before it is added, every time (a 422
answer means the label exists and is not a fault); `agent/error` is added with no create (the old member:
`agents/review-reflex.sh:500`). The `arbitrate` event is one `<!-- agent-event kind=arbitrate ts=<iso> -->` line, written as
a new comment whose body is the line `<!-- agent-summary -->` followed by the event line. 🚧 WIP → #3448: appending the line
to an `agent-summary` comment the PR already has is not built; no row. The breaker reads the verdicts, never the label: a PR
whose `agent/error` was removed and whose verdicts are unchanged trips again on the next pass (unverified — expected to hold;
no row). `REVIEW_ROUNDS_MAX` is read from the environment, default 12 (unverified — no row runs another value). Unverified, no row: a review by another login, or a bot review in another state, left uncounted; the tick applying the breakers to its picks (every row runs the entry); a `create-label` call answered 422.

A body-edit re-review leaves two bot verdicts on one head commit: the reviewer reviews again a pull request whose body was edited after its own CHANGES_REQUESTED, and its earlier verdict stays on the pull request (homelab#4679; the body-edit leg of the pick is [SCAN-REFLEX-PICK](#scan-reflex-pick)'s). So two or more bot verdicts at head, none of them APPROVED, are an impossible state only when one of them is unanswered. The verdicts at head are taken in the order of their `submittedAt`, and each one but the newest is answered by an edit of the pull request's body later than it and earlier than the next verdict at head. The newest needs no answer here: whether the pull request is reviewable again is the pick's question. One unanswered verdict trips the first breaker. The edit times are the `editedAt` values of the body-edits read: `gh api graphql`, one query naming `number` and `userContentEdits(first:100){nodes{editedAt}}`, the number passed as a variable. The read is made only when two or more bot verdicts are at head and none of them is APPROVED; an APPROVED at head trips the first breaker with no body-edits read.

⚖ The edits are read one by one, so two verdicts at head with no edit between them trip even when the body was edited after both. The alternative is the reviewer's own rule (`agents/reviewer-session.sh`, STEP 0 (b)): it reads the one `lastEditedAt` and takes an edit later than the earlier verdict as that verdict's answer. On a picked pull request that edit is later than every verdict, so no two CHANGES_REQUESTED at head would trip.

⚖ No number of verdicts at one head trips by itself: three verdicts at head, each but the newest answered, dispatch, and the round cap bounds them. The alternative is a cap on the bot verdicts at one head commit.

⚖ An unreadable body-edits read is no decision: no write, no `dispatch` line, one warning on stderr, and the `breaker` entry exits 4. The alternative dispatches, as the reviewer's own gate goes on when its edit time is unread. The read is unreadable when the call exits non-zero, or its answer is not JSON, carries a non-empty `errors`, or lacks the pull request's `number`, its `userContentEdits.nodes` or an entry's `editedAt` (the three answer shapes: unverified — expected to hold; no row). Unverified, no row: an edit at the very `submittedAt` of a verdict (later and earlier are strict, so it answers nothing); two verdicts at head with one `submittedAt`; a pull request with more than 100 body edits (the read lists the 100 newest).

> **External:** MUST — [GitHub GraphQL · PullRequest § userContentEdits](https://docs.github.com/en/graphql/reference/objects#pullrequest) (page and anchor not read this session — verify during implementation) — read off the wire: the answer lists the pull request's creation as an entry whose `editedAt` is its `createdAt`, the newest entry's `editedAt` is its `lastEditedAt`, entries come newest first, and the query costs 1 point (#3557 and #4673 of teststuffstash/homelab, three entries each, 2026-12-20).

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here). Every row runs the `breaker` entry on `#101`, a recorded pull request whose bot reviews are the row's (each a copy of a recorded review with its state, its `submittedAt` and its commit overridden) and whose comments read holds no `agent-summary` comment. In every row `#101`'s body-edits read answers the entry of the pull request's creation, earlier than every verdict of the row, and besides it the edits the row's `body edits` cell lists and no other; each entry is a copy of a recorded entry with its `editedAt` overridden.

#### Does a picked PR trip a breaker?

Legend — `outcome?`, the writes in the order issued:

| literal | writes issued | lines printed |
|---|---|---|
| dispatch | none | one `dispatch` line |
| error-trip | `add-labels` `agent/error`; then `create-comment`, its body starting `AGENT_ERROR:` | no `dispatch` line |
| error-refused | `add-labels` `agent/error`, which fails; no comment | one warning; no `dispatch` line; exit 0 |
| arbitrate-trip | `create-label` `agent/arbitrate` (colour `d93f0b`); then `add-labels` `agent/arbitrate`; then `create-comment`, the `arbitrate` event | no `dispatch` line |
| arbitrate-refused | `create-label` `agent/arbitrate`; then `add-labels`, which fails; no comment | one warning; no `dispatch` line; exit 0 |
| no-decision | none | one warning; no `dispatch` line; exit 4 |

| description | world | bot verdicts on the PR | of them at head | body edits | fault | outcome? |
|---|---|---|---|---|---|---|
| clean | pr-board | 1, CHANGES_REQUESTED | 0 | — | — | dispatch |
| below-cap-dispatches | pr-board | 11, CHANGES_REQUESTED | 0 | — | — | dispatch |
| error-approved-at-head | pr-board | 1, APPROVED | 1 | — | — | error-trip |
| error-two-at-head | pr-board | 2, CHANGES_REQUESTED | 2 | none | — | error-trip |
| error-label-refused | pr-board | 1, APPROVED | 1 | — | the `add-labels` call fails | error-refused |
| arbitrate-at-cap ⚖ | pr-board | 12, CHANGES_REQUESTED | 0 | — | — | arbitrate-trip |
| arbitrate-label-refused ⚖ | pr-board | 12, CHANGES_REQUESTED | 0 | — | the `add-labels` call fails | arbitrate-refused |
| two-at-head-answered-dispatches | pr-board | 2, CHANGES_REQUESTED | 2 | between 1 and 2 | — | dispatch |
| cr-edit-cr-edit-dispatches | pr-board | 2, CHANGES_REQUESTED | 2 | between 1 and 2; after 2 | — | dispatch |
| approved-then-cr-edit-trips | pr-board | 2, APPROVED then CHANGES_REQUESTED | 2 | after 2 (not read) | — | error-trip |
| cr-cr-then-edit-trips ⚖ | pr-board | 2, CHANGES_REQUESTED | 2 | after 2 | — | error-trip |
| three-at-head-answered-dispatches ⚖ | pr-board | 3, CHANGES_REQUESTED | 3 | between 1 and 2; between 2 and 3; after 3 | — | dispatch |
| three-at-head-one-unanswered-trips | pr-board | 3, CHANGES_REQUESTED | 3 | between 2 and 3; after 3 | — | error-trip |
| body-edits-unreadable-no-decision ⚖ | pr-board | 2, CHANGES_REQUESTED | 2 | between 1 and 2 | the body-edits call exits 1 | no-decision |

Legend — `bot verdicts on the PR`: `<n>, <state>` = n verdicts of the reviewer bot, all in that state, each submitted later than the one before; `2, APPROVED then CHANGES_REQUESTED` = two, submitted in that order. `of them at head`: how many of them are at head, none or all of them. `body edits`: the verdicts at head are numbered in the order of their `submittedAt`, 1 the oldest; `between <i> and <j>` = one edit of the body later than verdict i and earlier than verdict j; `after <k>` = one edit later than verdict k, the newest; `none` = no edit besides the creation entry; a list joined by `;` holds each edit it names and no other; `—` = the body-edits read is not made (fewer than two verdicts at head, or an APPROVED at head); `(not read)` after a list = the body holds the edits listed and the read is not made. In `fault`, `—` is none.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-BREAKER.md"

</details>

### SCAN-REFLEX-REARM

A worker-authored PR that arrived un-armed is invisible to the whole merge path, so the reflex
arms it (`gh pr merge --auto --squash`, the C9 belt, `review-reflex.sh:203-257`) — unless it is a
draft, carries `agent/error`, `major` or `major/awaiting-human`, has a `research/` head, or is
based on anything other than the default branch or a `goal/**` branch (stacked work is un-armed on
purpose). A draft is not armed, an un-armed PR of another author is not armed, and an armed PR gets no call (each unverified — expected to hold; no row). A failed arm is non-fatal: one warning on stderr, and the pass exits 0; the scan's orphan backstop reports it. A PR armed in a pass is not picked in that pass: the pick reads the list the pass
started with (the old member: `agents/review-reflex.sh:209-210`).

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here); every row's `#101` is un-armed, not a draft, and its author is overridden to `app/homelab-agents-1234`,
the worker App's login as `gh pr list` prints it. The recorded pull requests a row does not name are not armed in any row: three are un-armed and of another author than the worker, and the fourth is armed. The default branch is `master`.

Legend — `arm?`: `armed` = exactly one `gh pr merge 101 --auto --squash`; `not armed` = none; `arm-failed` = that one call,
one warning, exit 0. In `#101` labels, `—` = the pull request carries no label; in `fault`, `—` = no fault is injected.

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

### SCAN-REFLEX-RUN

The run is `python3 -m scan_island.review_tick`; it takes no argument. Its inputs are the environment: `SCAN_STACK`, `AGENT_REPOS`, `ORG` (unset: `teststuffstash` — unverified — expected to hold; no row names an owner), `REVIEW_CONCURRENCY` (unset: 2 — unverified — expected to hold; no row starts more than one launcher at once), `REVIEWER_NS` (unset: `<SCAN_STACK>-agents` when `SCAN_STACK` is set and non-empty, else `agent-coordinator`), `SCAN_ISLAND_STACKS_FILE` (unset: `agents/stacks.json` of the module's own checkout), and what the decision per repo reads (`REVIEWER_LOGIN`, `WORKER_AUTHOR`, `DEFAULT_BRANCH`, `REVIEW_ROUNDS_MAX`, as [SCAN-REFLEX-PICK](#scan-reflex-pick), [SCAN-REFLEX-BREAKER](#scan-reflex-breaker) and [SCAN-REFLEX-REARM](#scan-reflex-rearm) read them).

The repos: with `SCAN_STACK` set and non-empty, the repos of that stack in the stacks file, sorted, each once; otherwise `AGENT_REPOS` split on spaces when it is set and non-empty, else every stack's repos, sorted, each once (the order: unverified — no row; every such repo is then removed) — and then without the repos of every stack of the stacks file, whether its entry holds `graduated: true`, `graduated: false` or no such key: the run does not read that key. So a run without `SCAN_STACK` keeps only a repo that no stack lists, which only `AGENT_REPOS` can name (the old member chooses its repos at the top of `agents/review-reflex.sh`; the rule here is the operator's ruling of 2026-12-26 on #3448: the global loop goes, with its graduated / not graduated split).

⚖ A run without `SCAN_STACK` leaves every stack of the stacks file to that stack's own run. The alternative reads a missing key as "not graduated": once the key leaves the stacks file (#5535), a run without `SCAN_STACK` would then gate and review every stack's repos beside each stack's own `review-<stack>` run.

The gate: the repos go to `bash agents/slo-teeth.sh --filter <repo>…`, and the repos it keeps to `bash agents/reviewer-optout.sh --filter <repo>…`, both of the module's own checkout. Each prints the repos it keeps, one per line, on stdout; its stderr reaches the run's stderr (unverified — expected to hold; no row reads the run's stderr or `reviewer-optout.sh`'s arguments); its exit code is not read — each helper decides its own fail-open or fail-closed (the old member: `:74`, `:142`). ⚖ A run that has no repo calls neither helper, prints the line below, makes no other call and exits 0. The alternative, a `--filter` call that names no repo, asks a helper to keep nothing. When either keeps no repo the run prints `review-tick: no repo is clear to review this pass` on stderr (that line: unverified — expected to hold; no row reads stderr), makes no other call and exits 0.

The reap: then, before any GitHub read (the order against GitHub reads: unverified — expected to hold; no row), `kubectl -n <ns> delete pod -l app=agent-reviewer --field-selector status.phase==Succeeded --ignore-not-found` and the same call with `status.phase==Failed`, `<ns>` being `REVIEWER_NS` as above; the exit of either is not read (the old member: `:153-156`).

The live reviewers: then one read, `kubectl -n <ns> get pods -l app=agent-reviewer --field-selector=status.phase!=Succeeded,status.phase!=Failed -o json`; each item's labels `project` and `pr` name a pull request under review. ⚖ An unreadable answer — a non-zero exit, an answer that is not JSON, or one without an `items` list — counts as no pull request under review, with one warning on stderr (the warning: unverified — expected to hold; no row reads stderr), and the run goes on: the launcher itself refuses a live pod of the same pull request and head with exit 3 (`agents/reviewer-session.sh:1342-1350`). The alternative, no launch this pass, stops every lane on a kube fault.

Per repo, in the order above: the review reflex's decision for `<ORG>/<repo>` — [SCAN-REFLEX-REARM](#scan-reflex-rearm), [SCAN-REFLEX-PICK](#scan-reflex-pick), [SCAN-REFLEX-BREAKER](#scan-reflex-breaker) — with the `pr` labels of the live items whose `project` is the repo as `--reviewing`. A pull request named in `--reviewing` has a live reviewer, and a lane whose oldest candidate has one gets no `dispatch` line this pass ([SCAN-REFLEX-PICK](#scan-reflex-pick)), so nothing is launched for that lane. A lane's pick ([SCAN-REFLEX-PICK](#scan-reflex-pick): its oldest candidate whose own reads answer, when that candidate has no live reviewer) gets one `dispatch` line, one per lane, unless [SCAN-REFLEX-BREAKER](#scan-reflex-breaker) gives it none: a tripped breaker, or an unreadable body-edits read. In this table every read of `#101` and `#201` answers; a `fault` cell names the one read or process that does not. ⚖ A repo whose open list is unreadable (its `gh pr list` call exits non-zero, or the answer is unreadable as SCAN-REFLEX-PICK states) launches nothing, one warning on stderr names it (the warning: unverified — expected to hold; no row reads stderr; the next repo: no world records a second repo), and the run goes on to the next repo and exits 4 at the end; the alternative, the old member's abort of the whole tick (`:181-185`), leaves every later repo unreviewed.

The launches: each pick that SCAN-REFLEX-PICK prints a `dispatch` line for starts `bash agents/reviewer-session.sh <repo> <n>` of the module's own checkout — `<repo>` the name without the owner — followed by `--rubric .agents/review-goal.md` for a `goal/**` head, then `--loop-ns <SCAN_STACK>-agents` when `SCAN_STACK` is set and non-empty (a launch with `SCAN_STACK` unset, in namespace `agent-coordinator`: unverified — expected to hold; no row, since `kube-reviewers` is recorded in `platform-agents`); in the order of the decisions (repos as above, lanes by base name), with at most `REVIEW_CONCURRENCY` started and not yet exited at once. A launcher's stdout and stderr reach the run's; its exit code does not change the run's; and the run exits only after every launcher it started has exited (the old member: `:527-559`, `:561` `wait`; the last: unverified — expected to hold; no row has a launcher outlive the decisions).

The exit is 0, or 4 when an open list was unreadable. Not carried from the old member: the rail probe ([SCAN-REFLEX-GATE](#scan-reflex-gate)'s `⚑ gap`); no launch carries it (unverified — expected to hold; no row gives a rail input).

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here) serves the reads of `teststuffstash/homelab`, `kube-reviewers` the live read, and [`stand-in`](worlds/README.md#recorded-kube-worlds) the two filters, the launcher and the stacks file; each row's cells are value overrides on them. `#101` and `#201` are derived elements of `pr-board`'s open list, as in SCAN-REFLEX-PICK (copied from a recorded element, number and cells overridden): armed, not a draft, no label, merge state CLEAN, every context green and every required context of `master`'s rules present at head, never reviewed, head `fix/y`, base `master` unless the row says otherwise; neither trips a breaker. A recorded pull request a row does not name is no candidate, takes no lane and is not armed (three are un-armed and of another author than the worker; the armed one is CHANGES_REQUESTED with no commit after its newest verdict). The live list holds the items the `live reviewer pods` cell names — each derived from a recorded item, labels `project` and `pr` overridden, phase `Running` — and no other. The stacks file holds exactly the stacks the `stacks file` cell names; an entry holds a `graduated` key, with the value the cell gives in round brackets after the stack's name, only where the cell gives one. `slo-teeth.sh`, `reviewer-optout.sh` and `reviewer-session.sh` are stand-in processes that record their arguments; the two filters print the repos the `kept` cell gives, and the launcher exits 0 unless the `fault` cell says otherwise. `REVIEW_CONCURRENCY` and `AGENT_REPOS` are unset unless the row gives them; `REVIEWER_NS` is unset in every row.

Legend — `kept`: `<slo-teeth's repos> / <optout's repos>`; `—` = that helper is not called. `kube calls?`: `reap, live` = the two reap calls, then the live read, in namespace `platform-agents`; `none` = no `kubectl` call. `launches?`: each start's arguments after `bash agents/reviewer-session.sh`, in start order; `none` = no start. `slo-teeth argv?`: the arguments of the run's one call of `slo-teeth.sh`; `none` = the run does not call it. In an input cell, `—` is "none".

#### Which repos does a run gate, and what does it start?

| description | world | `SCAN_STACK` | `AGENT_REPOS` | stacks file | kept | `REVIEW_CONCURRENCY` | live reviewer pods | open PRs | fault | slo-teeth argv? | kube calls? | launches? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| stack-repos-gated | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab`, `agent-runtime`; `sleep` → `sleep-tracking` | none / — | — | — | — | — | `--filter agent-runtime homelab` | none | none | 0 |
| global-leaves-every-stack ⚖ | `pr-board`; `kube-reviewers`; `stand-in` | unset | — | `platform` (`graduated: true`) → `homelab`; `sleep` (`graduated: false`) → `sleep-tracking`; `circles` → `circles` | — / — | — | — | — | — | none | none | none | 0 |
| global-keeps-unlisted-repo ⚖ | `pr-board`; `kube-reviewers`; `stand-in` | unset | `homelab sleep-tracking circles elsewhere` | `platform` (`graduated: true`) → `homelab`; `sleep` (`graduated: false`) → `sleep-tracking`; `circles` → `circles` | none / — | — | — | — | — | `--filter elsewhere` | none | none | 0 |
| optout-keeps-none | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / none | — | — | — | — | `--filter homelab` | none | none | 0 |
| one-pick-one-launch | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | — | — | `#101` → master | — | `--filter homelab` | `reap, live` | `homelab 101 --loop-ns platform-agents` | 0 |
| live-reviewer-holds-lane | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | — | `project=homelab`, `pr=101` | `#101` → master | — | `--filter homelab` | `reap, live` | none | 0 |
| live-pod-other-repo | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | — | `project=agent-runtime`, `pr=101` | `#101` → master | — | `--filter homelab` | `reap, live` | `homelab 101 --loop-ns platform-agents` | 0 |
| live-read-unreadable-launches ⚖ | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | — | — | `#101` → master | the live read exits 1 | `--filter homelab` | `reap, live` | `homelab 101 --loop-ns platform-agents` | 0 |
| goal-head-rubric | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | — | — | `#101` → master, head `goal/x` | — | `--filter homelab` | `reap, live` | `homelab 101 --rubric .agents/review-goal.md --loop-ns platform-agents` | 0 |
| two-lanes-one-at-a-time | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | 1 | — | `#101` → master; `#201` → `goal/x` | — | `--filter homelab` | `reap, live` | `homelab 201 --loop-ns platform-agents`, then `homelab 101 --loop-ns platform-agents` started after the first exited | 0 |
| launcher-refusal-not-read | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | — | — | `#101` → master | the launcher exits 3 | `--filter homelab` | `reap, live` | `homelab 101 --loop-ns platform-agents` | 0 |
| open-list-unreadable-exit-4 ⚖ | `pr-board`; `kube-reviewers`; `stand-in` | `platform` | — | `platform` → `homelab` | `homelab` / `homelab` | — | — | `#101` → master | the `gh pr list` call exits 1 | `--filter homelab` | `reap, live` | none | 4 |

The reading of each authored row (description ignored): the repos follow from `SCAN_STACK`, `AGENT_REPOS` and the stacks-file cell by the repos sentence; the gate rows stop at the `kept` cell by the gate sentence; the kube calls follow from the reap and live sentences, the namespace from `REVIEWER_NS` unset and `SCAN_STACK`; each launch follows from the World paragraph (the derived PR is a candidate that trips nothing, every recorded one is not), the `live reviewer pods` cell (`--reviewing` is the live items of the same `project`), the launches sentence and SCAN-REFLEX-PICK's lane order (`goal/x` before `master`); the exit from the exit and per-repo sentences.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-REFLEX-RUN.md"

</details>
