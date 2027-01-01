# A specs review larger than one reviewer's read

Status 2026-12-24: the first step is built (the pack lists unchanged rules and changed worlds,
homelab#5329); the split over several sessions is not built. One manual trial run. Closed 2027-01-01 (FU-334, archived): no
partial read since that step; the split is the fallback if it returns. The
reviewer itself: [`../agents/specs-reviewer.md`](../agents/specs-reviewer.md) §The partial read.

## The requirement (operator, 2026-12-23)

The [specs reviewer](../agents/specs-reviewer.md) reviews a pull request of any size: when the
context pack exceeds one session's read, the review is split over several sessions and joined into
one verdict. Today it posts `PARTIAL READ`, which holds the pull request until someone makes it
smaller. First sighting: homelab#4987, the assembly of Goal #4944 (21 touched rules).

## The trial (homelab#4987 at `37cbb68a0`, by hand, nothing posted)

A script cut the pack by rule into five groups of similar size and checked the cover: every touched
rule in exactly one group, all 408 changed lines assigned. Five subagents read one group each
(masked pass first, then the full text) and wrote a review plus a list of values that other rules
must agree with ("seams", 161 lines). A sixth pass read only the seams and the five reviews. Two
faults were planted in the trial copy: an exit code inside one rule, and a token renamed in one
group while another group still prints the old name.

| Question | Result |
|---|---|
| Did anyone run out of room? | No group reported a partial read. Two said they compared the full sections with the masked ones instead of reading both, and one of them lost part of that output. |
| Planted fault inside a group | found by its own group; two others noticed it too |
| Planted fault across groups | found by all five, because reviewers may open a neighbour page |
| Other blocking findings | eight, seven checked against the page by the seat and true; the eighth (a missing ⚖) was accepted on the rule. The child pull requests carrying this text had been approved. |
| What only the last pass found | two contradictions no group had, and one it raised from pre-existing to blocking |
| Wall time | 4.5 min for the slowest group, 5 min for the last pass (the live limit is 10 min) |
| Tokens (harness count) | 1.26 M for the groups, 0.31 M for the last pass |

A miss: on #4988, whose text group 1 also read, the live reviewer blocked on a row without its ⚖
(`harvest-tokens-passed`); group 1 had read the row and ruled the ⚖ not needed.

Limits: one pull request, one run, no single-session control on the same model. The subagents had
more tools than the live reviewer (Read and Glob) and ran on the seat's model, not the reviewer's.

## What the pack is made of

2,064 KB in `spec-sections.md`. The live reviewer has finished packs of 890 KB (#4966) and 1,004 KB (#4988),
the second by reading every changed row and saying that it left the untouched rows of 18 rules unread.

- 788 KB of the 1,295 KB diff is recorded worlds (JSON fixtures), which a rows review rarely opens.
- SCAN-CLAUSE-PR is 339 KB of the 760 KB of sections. The pull request adds no row to it.
- Seven of the 21 touched rules have no changed line. #4988, three small changes, touches 18 rules.

So a smaller pack comes before a split: list changed worlds instead of printing them, and for a rule
with no changed line give its name and the reason it counts as touched.

## Shape to build from

1. The launcher splits, not the model: a script can prove the cover, a model can only claim it.
   `touched_pairs` in `agents/specs-reviewer-session.sh` already runs one review per spec root and
   joins the verdicts; groups of rules are the same loop with a size limit.
2. The last pass is part of the review, not an option.
3. Any group's block blocks; any group's partial read makes the whole review partial.

## What would settle it

- The same pack on the live reviewer's model, tools and time limit.
- A single session on a trimmed pack of #4987. If it finishes and finds the same, trimming is
  enough for now and the split can wait.
- What one split review costs against the reviewer's session limit.
