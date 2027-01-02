# Review — position on the island maturity ladder, and the carve it rests on

> Part of the island-ladder spike ([README](README.md)). Read at homelab `a861b69c5`, 2027-01-02, six weeks after the
> other pages. Subagents read the old reviewers part by part, in seventeen files, and the seat reconciled them; this page
> keeps what is worth having in the repo. Nothing was read from the cluster.

## What it is

The review island will own the loop's reviewers: code, specs and, new, security
([islands/review/README.md](../../../islands/review/README.md)). It replaces `agents/reviewer-session.sh` (1 721 lines)
and `agents/specs-reviewer-session.sh` (2 129 lines) with their helpers and manifests. Only the frame exists.

## Position

| Rung | State | Evidence |
|---|---|---|
| R1 Boundary | reached | README, [facts file](../../intake/review.md), selector row, claim entry |
| R2 Specs | absent | [an index](../../../islands/review/specs/README.md) of proposed pages and ids; no page |
| R3 Evidence | absent | no tests root |
| R4 Worlds | absent | scan's `pr-board` and `pr-merges` hold many of the facts, in other field sets; a text diff and a 404 need a recorder change |
| R5 Gates | partial | the specs reviewer reads the root under `extraSpecs`; no suite, no `ci.yaml` step |
| R6 Replaces the old | absent | no family compared; [what it claims](../../../islands/review/README.md#the-replay-families-it-claims) |
| R7 Metrics, R8 Feedback loop | absent | the old specs reviewer's `specs_review_*` are the agent loop's until a switch-over |
| R9 Intake | partial | selectable; no sitting has run |
| R10 Learns | absent | — |

Next steps, in order: [the facts file's build order](../../intake/review.md#build-order).

## Seams, ranked by December co-change

34 commits of December 2026 touched `reviewer-session.sh`, `specs-reviewer-session.sh`, `re-review.sh`,
`review-argo.yaml` or `specs-review-argo.yaml` (`git log --since=2026-12-01 --until=2027-01-01`, re-run for this page). A
commit counts for a seam when it also changed the other side's file. The grouping is a reading of files and titles.

| Rank | Seam | Commits | What the contract must say |
|---|---|---|---|
| 1 | pod boot, clone, git token, image pins | 11 | consume one shared boot; review holds no copy |
| 2 | gateway and launch: admission, deferral, outcome | 6, and 2 on review's side only | the helper's four return codes, review's exits, the release rule, the error code `held` and not "any 409" |
| 3 | scan's review reflex | 4, and 1 comment-only | the next section |
| 4 | the specs evidence and its pack | 2 | the run metadata the pack reads |
| 5 | the ring and stack routing | 1, and 1 counted in rank 3 | one body shape |
| 6 | `harness-run.sh` | 1 | the file is from 2026-12-30, so the count says little |
| 7 | the rubric and the review code | 0 | its path, which version is read, what happens when it is absent |

Most of the coupling is shared plumbing, not review logic. An island that only calls a shared boot, admission and
harness run would have avoided much of it. That is a reading, not tested.

### The scan seam

The commit count hides this one, because a rule changed on both sides in two separate pull requests. It is the only seam
about review decisions. Five rule changes in one month needed both sides:

| Rule | Review side | Scan side |
|---|---|---|
| a body edit re-opens a review | `e9f0235c7` | `082770c83` |
| the same patch after a rebase is not new content | `41af3c662` | the same commit, in the old reflex |
| a verdict GitHub moved onto a later commit | `11c7624b1` | `f3db316c6` |
| the decorrelate flag removed | `e27da395f` | `259cf8419` |
| `graduated` no longer read | `af7139c8d` | `2778518df` |

What the contract has to settle:

1. **Merge commit.** Scan: two or more parents, the title decides nothing
   ([glossary](../../../islands/scan/specs/glossary.md#merge-commit)). Both old reviewers read three title prefixes.
   Scan's rule is adopted; it costs one REST read.
2. **A merge can still change what the reviewer reads.** Two pull requests are known where merging master alone cleared
   the findings; the pick held one of them for 31 minutes, until an empty commit. Pick and launcher must change together.
3. **Two change requests on one commit, then one edit.** Scan trips `agent/error`; the old reviewer dispatches. Scan's
   ⚖ rule is the one to adopt.
4. **The same patch after a rebase.** The launcher holds it; scan's pick does not, so the lane starves on the 15-minute
   path. Scan's to fix (`islands/scan/tests/comparison/review-pick.rulings`).
5. **Exit code 0** covers "reviewed" and five kinds of "not reviewed". Both reflexes ignore it.

## Ownership: what was disputed

| Point | For | Against | Now |
|---|---|---|---|
| the IAC-G04 sentinel | posts a verdict on a pull request head; shares the event source and the accounts | no model, rubric, session or gateway call; its own App by decision ([ADR-130](../../adr.md#adr-130--one-github-app-per-writing-role-and-every-required-status-context-pinned-to-its-poster-2026-09-13)); another image; 2 shared commits since 11-15, of its 41 and the reviewers' 45 | out (operator, 2027-01-02) |
| `harness-run.sh` | the code reviewer embeds it | other callers use the same file: the coordinator session, intake, the responder, the dig, fix-debounce, the rules digest | launch's (operator, 2027-01-02) |
| `re-review.sh` | its snapshots are written by the code reviewer | nothing in the repo runs it | retired (operator, 2027-01-02) |
| `slo-teeth.sh`, `reviewer-optout.sh` | scan calls them review's knobs | the November draft said "calls, does not own" | review's: their only effect is to refuse a review |
| the exporter's own copy of the pick | — | no island claims it | ⚑ gap |

## Where the readings disagreed

| Point | Said | Finding |
|---|---|---|
| size of `reviewer-own-verdict` | "about 30"; 23 | 23, counted |
| size of the island | 70, 75, 133 and 169 cases | different units and dates; [how this one is counted](../../../islands/review/README.md#the-replay-families-it-claims) |
| the silent-dedup record | a working terminal; lost in production | lost: two process ids. The exit stays 0 because the old stand-aside still counts |
| a goal pull request with no goal rubric | reviewed with an empty rubric; with the default one | both, by path: the reflex's passes the missing file, the event's passes none |
| "a repo in no claim is reviewed" | true; false | true of the opt-out predicate, false of the launcher, which exits 2 |
| the rail label on the pod | behaviour to add; drop it | drop: only writers and tests were found |

## How far to trust this

- **Backed by a command shown with its output**: the case counts, the caller list, the co-change counts, and the faults
  the [facts file](../../intake/review.md#known-faults-of-the-old-members) marks as reproduced.
- **A subagent's reading, or the seat's**: who should own a piece, the order of work, the seam groups, the proposed ids,
  and every fault marked as read.
- **Weakest**: "no issue found" rests on keyword searches. The specs reviewer's tick has 3 replay cases and a self-test
  of its pure functions, so much of its behaviour is known from reading only.
- The November drafts of the spike (PR #3147) give structure and wording, not rows to copy. They hold no own-verdict
  gate, verdict pin or outcome report.

## Not verified

- Live state: which member runs per stack, metric values, claims, and whether any fault changed a real review.
- No replay family or island suite was run for the synthesis.
- Whether anyone runs `re-review.sh` by hand.
