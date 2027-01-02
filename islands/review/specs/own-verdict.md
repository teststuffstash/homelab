---
id: IF-REVIEW-OWN-VERDICT
use-cases: []
schema: own-verdict.schema.json
---
# `own_verdict` — the own-verdict check

**Has this reviewer already judged this content?** A review is a paid session. This check runs before one starts. It reads one pull request, writes nothing and starts nothing.

Command: `python -m review_island.own_verdict <owner/repo> <pr> [--reviewer <login>]`. `--reviewer` is the identity whose verdicts are *own*, as the pull request view prints its login (not given: `homelab-reviewer`). It prints one JSON object and exits 0 for every answer, 2 for wrong arguments (unverified — no row).

| Field | Value |
|---|---|
| `answer` | `skip`: a verdict stands, no review is needed · `review`: none stands · `re-review`: the newest one asked for changes and the body was edited after it · `anomaly`: an earlier standing verdict was never answered |
| `content_commit` | the content commit's full id, or null when it cannot be told |
| `matched_commit` | the commit a verdict was filed on, when it stands only because the patch is the same; else null |
| `floor` | on `re-review` the time of the newest body edit; else null |
| `body_edit` | the time of the newest body edit, `never`, or `unread` when the read failed or was not made |

⚖ `anomaly` is an answer, not a refusal: the launcher starts the session, which reports it. The alternative, a report with no paid session, is for the `dispatch` page to decide.

Terms: [glossary.md](glossary.md), [docs/glossary.md](../../../docs/glossary.md).

## Interface — the machine half

**[`own-verdict.schema.json`](own-verdict.schema.json)** holds the shape of the answer and of the four reads.

| Read | Made |
|---|---|
| `gh pr view <pr> --repo <owner/repo> --json baseRefName,commits,reviews` | always |
| `gh api repos/<owner/repo>/pulls/<pr>/commits?per_page=100`, for each commit's parents | always |
| `gh api graphql`, `userContentEdits(first:100){nodes{editedAt}}` of the pull request | when the newest standing verdict or an earlier one is CHANGES_REQUESTED and no earlier one is APPROVED; also when the pull request is unreadable |
| `gh api -H "Accept: application/vnd.github.diff" repos/<owner/repo>/compare/<base>...<commit>`, twice | when there is an own verdict and none stands by time or by place |

| Requirement | Governs (schema) | Status |
|---|---|---|
| [REVIEW-VERDICT-CONTENT](#review-verdict-content) | `content_commit`, the pull-commits read | 🚧 WIP → #5820 — rule-labelled tests in `tests/test_own_verdict.py` over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |
| [REVIEW-OWN-LIVE](#review-own-live) | `answer`, the pull request view | 🚧 WIP → #5820 — rule-labelled tests in `tests/test_own_verdict.py` over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |
| [REVIEW-OWN-MOVED](#review-own-moved) | `answer` | 🚧 WIP → #5820 — rule-labelled tests in `tests/test_own_verdict.py` over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |
| [REVIEW-OWN-SAMEPATCH](#review-own-samepatch) | `matched_commit`, the compare read | 🚧 WIP → #5820 — rule-labelled tests in `tests/test_own_verdict.py` over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |
| [REVIEW-OWN-EDIT](#review-own-edit) | `floor` | 🚧 WIP → #5820 — rule-labelled tests in `tests/test_own_verdict.py` over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |
| [REVIEW-OWN-ANOMALY](#review-own-anomaly) | `answer`, the body-edits read | 🚧 WIP → #5820 — rule-labelled tests in `tests/test_own_verdict.py` over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |
| [REVIEW-OWN-UNREADABLE](#review-own-unreadable) | `body_edit` | 🚧 WIP → #5820 — rule-labelled tests in `tests/test_own_verdict.py` over recorded world own-verdict; no evidence publisher for this root (comparison: reviewer-own-verdict, not run yet) |

### REVIEW-VERDICT-CONTENT

The **[content commit](glossary.md#content-commit)** is the pull request's newest commit that is not a [merge commit](../../scan/specs/glossary.md#merge-commit): of the commits with fewer than two parents, the one with the latest `committedDate`. ⚖ When several share that time, as after a rebase of several commits, it is the one listed last in the pull request's view, which lists a commit after its parents (read 2027-01-02 on the 12 commits of #5167); the alternative calls the pull request unreadable. A commit's message decides nothing. A merge commit above it is not new content. A pull request with more than 100 commits is unverified, no row. A null `content_commit`, given when the content commit cannot be told, is unverified, no row. ⚖ A merge of the base branch is not new content even when it changes what the reviewer would read; the alternative compares the diff before and after, and scan's pick and this check would have to change together (a merge that changes what the reviewer would read: unverified, no row).

The old reviewer tells a merge commit by three headline prefixes; expected ruling `old`.

**World:** `own-verdict`, #4673, its two commits overridden to the row's. Legend: A and B are the two commits in list order; `1p` is one parent, `2p` two. Times are 2026-12-18, UTC.

#### Which commit is the content commit?

| description | world | A | B | content commit? |
|---|---|---|---|---|
| newest-one-parent | own-verdict | 1p, 06:37:00 | 1p, 09:06:12 | B |
| merge-above | own-verdict | 1p, 06:37:00 | 2p, 09:06:12, headline `Merge branch 'master' into fix/x` | A |
| hand-titled-merge-above ⚖ | own-verdict | 1p, 06:37:00 | 2p, 09:06:12, headline `Merge remote branch` | A |
| merge-headline-one-parent ⚖ | own-verdict | 1p, 06:37:00 | 1p, 09:06:12, headline `Merge branch 'master' into fix/y` | B |
| latest-by-time-not-by-place ⚖ | own-verdict | 1p, 09:06:12 | 1p, 06:37:00 | A |
| same-time-last-listed ⚖ | own-verdict | 1p, 09:06:12 | 1p, 09:06:12 | B |

_Evidence: none yet — unverified._

### REVIEW-OWN-LIVE

An **[own verdict](glossary.md#own-verdict)** is a review by the reviewer the command names, in state APPROVED or CHANGES_REQUESTED. A DISMISSED or COMMENTED review is none, and neither is any review by another login. An own verdict **[stands](glossary.md#stand)** when it was submitted at or after the content commit's `committedDate`. One standing verdict that nothing re-opens is answered `skip`. With no own verdict at all the answer is `review`. `--reviewer` with another login, and its default `homelab-reviewer`, are unverified, no row.

⚖ The time decides, also when GitHub shows the verdict on an older commit: scan's pick counts it the same way. The alternative counts only the commit shown, and would re-open a verdict given while a commit was being pushed. ⚖ A verdict in the content commit's own second stands; scan's pick asks for a later one ([SCAN-REFLEX-PICK](../../scan/specs/review-reflex.md#scan-reflex-pick)).

**World:** `own-verdict`, #4673. Legend: the content commit is `70575913`, made 09:06:12 on 2026-12-18, UTC; its predecessor is `dc5a7f70`. `reviews` lists every review that is not COMMENTED, as login, state and time; `own` is the reviewer. The reviewer's three recorded COMMENTED reviews are there in every row. `shown on` is the commit GitHub shows the verdict on, `—` when the row has no own verdict. `later commit` is a commit added after the content commit, `—` for none. The body's newest edit is 07:07:53. `edits read?` says whether the body-edits read is made.

#### Does an own verdict hold the review back?

| description | world | reviews | shown on | later commit | answer? | edits read? |
|---|---|---|---|---|---|---|
| approved-stands | own-verdict | own APPROVED 09:10:19 | `70575913` | — | skip | no |
| changes-requested-stands | own-verdict | own CHANGES_REQUESTED 09:10:19 | `70575913` | — | skip | yes |
| merge-after-the-verdict | own-verdict | own APPROVED 09:10:19 | `70575913` | two parents, 09:20:00 | skip | no |
| same-second-stands ⚖ | own-verdict | own APPROVED 09:06:12 | `70575913` | — | skip | no |
| shown-on-older-commit-stands ⚖ | own-verdict | own APPROVED 09:10:19 | `dc5a7f70` | — | skip | no |
| never-reviewed | own-verdict | none | — | — | review | no |
| dismissed-is-no-verdict | own-verdict | own DISMISSED 09:10:19 | — | — | review | no |
| others-do-not-count | own-verdict | `homelab-specs-reviewer` CHANGES_REQUESTED 09:10:36; `RasmusSoot` APPROVED 09:12:00 | — | — | review | no |

_Evidence: none yet — unverified._

### REVIEW-OWN-MOVED

GitHub can show a verdict on a later commit than the one it was given on. An own verdict submitted before the content commit also stands when the commit GitHub shows it on is a commit of the pull request whose `committedDate` is not earlier than the content commit's. No diff is read. A verdict whose `commit` is null is shown on no commit (unverified — expected to hold; no row). ⚖ This is scan's rule too ([SCAN-REFLEX-PICK](../../scan/specs/review-reflex.md#scan-reflex-pick)); the alternative, the time alone, reviews an approved pull request again.

The old reviewer accepts only the content commit itself, not a merge commit above it; expected ruling `old`.

**World:** `own-verdict`, #4673. Legend: the content commit is `70575913`, made 09:06:12 on 2026-12-18, UTC. The one own verdict was submitted at 08:00:00, before it. M is a commit with two parents added at 09:20:00. `body edit` is the newest edit. `diffs read?` counts the compare reads.

#### Does a verdict GitHub moved still stand?

| description | world | own verdict | shown on | M | body edit | answer? | diffs read? |
|---|---|---|---|---|---|---|---|
| approved-moved-to-content ⚖ | own-verdict | APPROVED | `70575913` | absent | 07:07:53 | skip | 0 |
| changes-requested-moved-to-content ⚖ | own-verdict | CHANGES_REQUESTED | `70575913` | absent | 07:07:53 | skip | 0 |
| approved-moved-to-merge-above ⚖ | own-verdict | APPROVED | M | present | 07:07:53 | skip | 0 |
| moved-then-edited ⚖ | own-verdict | CHANGES_REQUESTED | `70575913` | absent | 09:30:00 | re-review | 0 |

_Evidence: none yet — unverified._

### REVIEW-OWN-SAMEPATCH

A rebase that leaves the pull request's whole diff as it was is not new content. When no own verdict stands by time or by place, the newest own verdict's shown commit is compared with the content commit. Each side is the diff from the base branch to that commit, and they are the same when `git patch-id --verbatim` gives one id for both. Then every own verdict shown on that older commit stands, and `matched_commit` names it. Different ids: none stands, and the answer is `review`. A base branch whose name holds a slash in the compare read is unverified, no row.

⚖ Only the newest own verdict's commit is compared; a verdict shown on any other commit does not stand by its patch. The alternative compares every own verdict's commit, and would answer `anomaly` on a pull request that was rebased twice with the same patch and refused each time.

⚖ The whole diff is compared, not one commit's: a rebased branch of several commits can keep its newest commit and change an earlier one. ⚖ Whitespace counts: a changed indentation in a YAML file is new content. The old reviewer uses `--stable`, which ignores whitespace and would skip it; expected ruling `old`. The run that shows it is under External below.

This requirement owns what "the same patch" means. Scan's pick does not have the rule yet: its page marks it `🚧 WIP → #3448`, with no row ([SCAN-REFLEX-PICK](../../scan/specs/review-reflex.md#scan-reflex-pick)), and that row follows this one. Until then scan may choose a pull request that this check answers with `skip`.

**World:** `own-verdict`, #4687. Legend: the content commit is `c3622af9`, made 2026-12-20T16:41:37Z. In every row the verdict of 16:46:50Z on it is DISMISSED, so the newest own verdict is the one of 2026-12-20T11:38:22Z on `1d860ca4`. An older CHANGES_REQUESTED, of 2026-12-19T11:27:53Z on `fd3da0d0`, is recorded too and does not stand. The recorded diffs at all three commits are equal. `its state` is that verdict's state. `diff at content` is the recorded diff, or the change made to it. `body edit` is the newest edit, `never` for none. `matched?` is `matched_commit`, `null` for none.

#### Does a verdict survive a rebase?

| description | world | its state | diff at content | body edit | answer? | matched? |
|---|---|---|---|---|---|---|
| same-patch-stands ⚖ | own-verdict | CHANGES_REQUESTED | as recorded | never | skip | `1d860ca4` |
| same-patch-approved-stands ⚖ | own-verdict | APPROVED | as recorded | never | skip | `1d860ca4` |
| same-patch-at-other-lines ⚖ | own-verdict | CHANGES_REQUESTED | hunk starts at line 26, not 16; other blob ids | never | skip | `1d860ca4` |
| changed-patch-is-new-content | own-verdict | CHANGES_REQUESTED | the added line says `2.4.30`, not `2.4.29` | never | review | null |
| changed-indentation-is-new-content ⚖ | own-verdict | CHANGES_REQUESTED | the added line has two more leading spaces | never | review | null |
| same-patch-then-edited ⚖ | own-verdict | CHANGES_REQUESTED | as recorded | 2026-12-20T12:00:00Z | re-review | `1d860ca4` |

> **External:** MUST — [git-patch-id § --verbatim](https://git-scm.com/docs/git-patch-id#Documentation/git-patch-id.txt---verbatim) — whitespace is not stripped. Run 2027-01-02 with git 2.47.3 on the recorded diff: the same id with the hunk moved and the blob ids changed; another id with `2.4.30`, and another with the two extra spaces, for which `--stable` gives the same id.

_Evidence: none yet — unverified._

### REVIEW-OWN-EDIT

The author may answer a CHANGES_REQUESTED in the pull request's body. When the newest standing verdict is CHANGES_REQUESTED and the body was edited later than it, the answer is `re-review` and `floor` is the newest edit's time. An edit at the verdict's own second or earlier answers nothing. A pull request with more than 100 body edits is unverified, no row. ⚖ An edit never re-opens an APPROVED; the alternative would pay for a review after every correction of a description.

**World:** `own-verdict`, #4673. Legend: the content commit was made 09:06:12 on 2026-12-18, UTC. The one own verdict was submitted at 09:10:19. `body edits` lists every edit later than the recorded ones, the newest of which is 07:07:53; `none` for no later edit. `floor?` is `null` for none.

#### Does a body edit re-open the review?

| description | world | own verdict | body edits | answer? | floor? |
|---|---|---|---|---|---|
| edit-after-re-opens | own-verdict | CHANGES_REQUESTED | 09:30:00 | re-review | 09:30:00 |
| newest-edit-is-the-floor | own-verdict | CHANGES_REQUESTED | 09:30:00; 09:40:00 | re-review | 09:40:00 |
| edit-before-answers-nothing | own-verdict | CHANGES_REQUESTED | none | skip | null |
| edit-in-the-same-second ⚖ | own-verdict | CHANGES_REQUESTED | 09:10:19 | skip | null |
| edit-after-approval ⚖ | own-verdict | APPROVED | 09:30:00 | skip | null |

_Evidence: none yet — unverified._

### REVIEW-OWN-ANOMALY

Two standing verdicts are ordinary when the first was answered. Standing verdicts are taken in the order they were submitted. Each one but the newest must be a CHANGES_REQUESTED with a body edit later than it and earlier than the next. If one is not, the answer is `anomaly`. An earlier APPROVED is never answered, so the edits are then not read. This is decided before [REVIEW-OWN-EDIT](#review-own-edit).

⚖ The edits are read one by one, so an edit after both of two change requests answers only the second. Scan's breaker rules the same ([SCAN-REFLEX-BREAKER](../../scan/specs/review-reflex.md#scan-reflex-breaker)), but counts only verdicts shown on the head commit: with a merge commit above two unanswered ones, scan dispatches and this check answers `anomaly`. The alternative, and the old reviewer, reads only the last edit and takes it as the answer to both; expected ruling `old`.

**World:** `own-verdict`, #4673. Legend: the content commit was made 09:06:12 on 2026-12-18, UTC. `standing verdicts` are the reviewer's own, in order. `body edits` lists every edit later than the recorded ones, the newest of which is 07:07:53; `none` for no later edit. `edits read?` says whether the body-edits read is made.

#### Was every earlier verdict answered?

| description | world | standing verdicts | body edits | answer? | edits read? |
|---|---|---|---|---|---|
| answered-then-approved | own-verdict | CHANGES_REQUESTED 09:10:00; APPROVED 09:40:00 | 09:20:00 | skip | yes |
| answered-then-changes-again | own-verdict | CHANGES_REQUESTED 09:10:00; CHANGES_REQUESTED 09:40:00 | 09:20:00 | skip | yes |
| answered-twice | own-verdict | CHANGES_REQUESTED 09:10:00; CHANGES_REQUESTED 09:40:00 | 09:20:00; 09:50:00 | re-review | yes |
| never-answered | own-verdict | CHANGES_REQUESTED 09:10:00; APPROVED 09:40:00 | none | anomaly | yes |
| one-edit-after-both ⚖ | own-verdict | CHANGES_REQUESTED 09:10:00; CHANGES_REQUESTED 09:40:00 | 09:50:00 | anomaly | yes |
| approved-then-changes | own-verdict | APPROVED 09:10:00; CHANGES_REQUESTED 09:40:00 | 09:50:00 | anomaly | no |
| one-of-three-unanswered ⚖ | own-verdict | CHANGES_REQUESTED 09:10:00; CHANGES_REQUESTED 09:40:00; CHANGES_REQUESTED 10:10:00 | 10:00:00; 10:20:00 | anomaly | yes |

> **External:** MUST — [GitHub GraphQL · PullRequest § userContentEdits](https://docs.github.com/en/graphql/reference/objects#pullrequest) (anchor not read — verify during implementation) — read off the wire 2027-01-02: #4673 lists three entries, the first 3 seconds after its first commit; #4687, never edited, lists none.

_Evidence: none yet — unverified._

### REVIEW-OWN-UNREADABLE

An answer is unreadable when the call fails, is not JSON, or lacks a field the schema requires. Each of the three cases below gives one warning line on stderr, whatever made it unreadable. A pull-commits call that fails is unverified, no row. A `body_edit` of `never` is unverified, no row.

- **The pull request** is unreadable when its view or its pull-commits read is, when a commit of the view has no entry in the pull-commits answer, or when it has no content commit. ⚖ The answer is then `review`: an unread pull request must not go unreviewed. The body edits are still read and handed over, so that the session can see an edit. Scan's pick holds such a pull request for the pass.
- **The body edits** unreadable: ⚖ the newest standing verdict stands and the answer is `skip`, because nothing shows that it was answered. Scan's pick does the same. The alternative would repeat a paid review on every failed read.
- **A diff** unreadable or empty: ⚖ there is no match, and the answer is `review`. An empty diff is unverified, no row.

**World:** `own-verdict`. Legend: `pull request` names the recorded one; its state is as recorded except for `changed`, where `—` is no change. `fault` is the read that fails or the field taken away. `body_edit?` and `warnings?` are the field and the number of warning lines. As recorded, #4687's verdict of 16:46:50Z on `c3622af9` is CHANGES_REQUESTED and stands, and its body was never edited.

#### What is answered when a read fails?

| description | world | pull request | changed | fault | answer? | body_edit? | warnings? |
|---|---|---|---|---|---|---|---|
| view-is-not-json ⚖ | own-verdict | #4673 | — | the view answers text | review | 2026-12-18T07:07:53Z | 1 |
| view-lacks-a-field ⚖ | own-verdict | #4673 | — | one review has no `submittedAt` | review | 2026-12-18T07:07:53Z | 1 |
| commit-without-parents ⚖ | own-verdict | #4673 | — | `70575913` has no entry in the pull-commits answer | review | 2026-12-18T07:07:53Z | 1 |
| no-content-commit ⚖ | own-verdict | #4673 | both commits have two parents | — | review | 2026-12-18T07:07:53Z | 1 |
| view-and-edits-unreadable ⚖ | own-verdict | #4673 | — | the view answers text; the body-edits call fails | review | unread | 2 |
| edits-unreadable ⚖ | own-verdict | #4687 | — | the body-edits call fails | skip | unread | 1 |
| edits-unreadable-two-verdicts ⚖ | own-verdict | #4673 | the own verdicts are CHANGES_REQUESTED at 09:10:00 and 09:40:00 on 2026-12-18 | the body-edits call fails | skip | unread | 1 |
| diff-unreadable ⚖ | own-verdict | #4687 | the review of 16:46:50Z is DISMISSED | the compare read at `c3622af9` fails | review | unread | 1 |

_Evidence: none yet — unverified._
