# platform loop retro r15 — claude-opus-5-5 (Opus 5.5)

## Coverage (window, bundle identity, completeness, late corrections)

**Window and bundle**
- Window: `2026-11-30T00:00:00Z` → `2026-12-07T00:00:00Z` (exclusive), from the bundle's own `window`.
- Collected until `2026-12-07T04:30:08Z`; covered at `04:30:09Z`; prepared at `05:00:10Z`.
- Run `r15`, series `platform`, `storage_key platform/runs/20261207T000000Z`.
- `bundle_id 6a380fa7…830d`, `source_revision 9ab0f89a`, scope "live claims over committed mirror", 12 repos.

**Population** (whole window; all rates below use this, not the worst-K sample)
- 469 tasks and 8,900 events.
- 235 failure events, 0 infra failure events, 120 superseded cancellations.
- 30 agent pain events.
- 137 worker-stat records totalling 104,927 s, so a mean ride is about 12.8 min.
- 0 worker cost records were measured.

**Completeness**
- Only 20 tasks are serialized (cap 40). Deep-dive set = ranks 1–8.
- Ledger: 100 rows emitted with 155 round entries, but only 21 rows are serialized. Ledger counters are taken as given.
- `previous_findings` is empty in the bundle (`previous_findings_total 47`). I read the r14 report from `docs/agents/retros/2026-12-04-platform-r14-opus.md` instead.
- I fully enumerated reviews on all 148 homelab `fix/`, `goal/`, `agent/` and `seat/` PRs merged in the window. 106 of them are agent-authored and spec-reviewed.
- oracle-fleet and openrouter-operator were only spot-drilled.

**Ledger blind spots (stated once)**
- `reviewer_rounds` is ignored. Review rounds are counted from PR review trails.
- `wall_time_s` is cross-checked against PR open→merge times.
- `retry_storms` is ignored; in-session loops are unobserved.
- `total_cost_usd` of 0.00 means untracked, not free.

**Late corrections** (329 late arrivals, 20 serialized). These belong to their original periods, not to this window's totals:
- homelab#3118: 11 events from 2026-11-01 (label `task/goal`, the operator admission comment, cross-references).
- homelab#2798: CI failure on 2026-10-21.
- homelab#3002: cross-references on 10-28 and 10-31.
- homelab#3056: CI success on 10-31.
- openrouter-operator#111: `automerge` and `dependencies` labels on 11-05.
- sleep-iac#80: CI success on 08-30.

## Summary (≤5 lines)
- The specs reviewer is the main source of rework: 40 specs change requests (CH) against 15 code CH on 106 agent PRs. 16 of the 29 PRs with a specs CH were flagged on a requirement key an earlier PR in the same week was already flagged on.
- Two intake rules merged 12-01 (#3958 and #4032) had a measurable early effect: specs CH per PR fell from 0.51 to 0.19 and E-NO_EVIDENCE fell from 9 to 0. The R2 class (⚖ on the row) and R4 class (schema shape) were untouched by those rules and are half of what remains.
- The specs reviewer still runs only after a code APPROVE (106/106 PRs), so 39 code verdicts were dismissed. r14's propagation and serialization changes were never filed. r14's strike and unchanged-row changes (#4110, #4109) are parked waiting for a human ruling, and the strike class recurred on oracle-fleet#1155.
- Bucket-A is at least 5 (r14: at least 8), the first fall in five runs, but 4 of the 5 events fall on 11-30, a single island-drive day.

## Findings (ranked, ≤6)

**F1 — The same requirement keys are re-flagged across chunks and across successive Goals of one umbrella. This extends r14 F4; propagation is not filed and recurred.**
- **Evidence:** 13 requirement keys drew a blocking specs CH on two or more in-window PRs:
  - `dispatch#SCAN-DISPATCH-ITEM`: #3908, #3944, #3968, #3998, #4008.
  - `scan-decision#SCAN-HOLD-TRANSIENT`: #3925 (Goal #3916, 11-30T03:00Z), #3997 (Goal #3986, 11-30T11:09Z), #4082 ×2 (Goal #4071, 12-04T06:33/06:47Z), and assembly #4094 (12-04T09:14Z).
  - `SCAN-DISPATCH-RERUN`: #3908, #3954, #3968, #4079.
  - `SCAN-SIGNAL-DISPATCH`: #3900, #3914, #3926, #3929.
  - `LAUNCH-PREFLIGHT-GOAL-BUDGET`: #3966, assembly #3982, then the rework child #3983's PR #3984 ×2.
  - Also SCAN-DISPATCH-ATOMIC, SCAN-DISPATCH-ADMISSION, SCAN-SIGNAL-CLASS, SCAN-SIGNAL-PHASE, SCAN-SIGNAL-REVERT, SCAN-LANE-WALK, SCAN-REFLEX-PICK and SCAN-GH-LABELS.
  - **Totals:** 16 of the 29 PRs with a specs CH carried a key already flagged on an earlier PR. Those 16 PRs drew 23 of the 40 specs CH, i.e. 23 fix rounds.
  - The repeats continue after the 12-01 intake fixes: #4079, #4082 and #4094 are 3 of the 7 post-fix PRs with a specs CH.
  - The deep-dive umbrellas #3448, #3890 and #3891 are cut slice by slice into Goals (`intake: goal — … the next slice is Goal #…`). Each slice re-meets its predecessor's findings.
- **Mechanism (falsifiable):** a specs verdict on key K lives only on its PR. The next slice's intake body and worker never read it.
  - Test: in each repeat pair, the later issue body was authored after the earlier CH and does not mention K's earlier code. Checked for SCAN-HOLD-TRANSIENT: #3925's R2 came at 11-30T03:00Z and #4082's R2 on 12-04, on another `⚖` alternative.
- **Process change:** add one sentence to `islands/intake/rules/intake.md` §Both shapes, "Quote before you author" (read at master; not in the brief's excerpts): "for each requirement K the body touches, read the `Verdict:` lines naming `<page>#K` on the last merged PRs and answer each blocking class in `## Spec changes`."
  - r14's §arbitrate-play propagation stays for siblings that are already open. Extend that candidate; don't refile it.
- **Expected saving:** rail 3 only.
  - Roughly 4–10 fix rounds a week if half the repeats are pre-empted. Each round is one worker ride (about 13 min mean) plus 2 reviewer rides, with about 20–25 min of latency.
  - Cash-amortized cost is about $0 marginal. The API-equivalent can't be computed because there are no token records.

**F2 — The 12-01 intake rules removed E-NO_EVIDENCE, but R2 (⚖ missing on the page row) and R4 (expected keys absent from the sibling schema) have no intake reading.**
- **Evidence:**
  - Window-wide: 17 specs CH reviews on 12 PRs cite R2 or R4: #3901, #3904 ×2, #3925, #3929, #3939, #3954, #3966 ×2, #3998, #4008 ×2, #4079, #4082 ×2, #4094.
  - Pre/post split around #3958 (PR #4035, merged 12-01T06:34Z) and #4032 (PR #4037, merged 12-01T07:33Z):
    - Before: 32 specs CH on 63 PRs. 22 of 63 PRs (35%) had at least one. 9 CH reviews cited E-NO_EVIDENCE.
    - After: 8 CH on 43 PRs. 7 of 43 PRs (16%) had at least one. 0 cited E-NO_EVIDENCE. R2 and R4 account for 4 of the 8.
  - Assembly impact: #4094's R4 CH held the assembly 3 h 44 m open→merge. #4008's two R2 CH took 2 h 01 m.
  - #4082 drew R2 twice: the fix round added the row to the PR body's ⚖ list but not to the page row.
- **Mechanism:** intake.md "Which ⚖ is which" defines ⚖ in the issue body only. No bullet asks the author to put ⚖ on the page row, or to check a row's expected columns against `*.schema.json`. Rule 4 and rows check 2/4 therefore surface only at review.
  - Test: none of the 12 issue bodies names the schema file in `Touches` or a page-row ⚖ edit.
- **Process change:** add one bullet to intake.md §Both shapes: "A row that holds only under a ⚖ choice carries `⚖` in its page description cell and is listed under `Spec changes:`. Every expected column key it writes exists in the sibling `*.schema.json`, else the schema edit is in the body and the schema file in `Touches`."
- **Expected saving:** rail 3. About 2–4 fix rounds a week at the post-fix rate, plus assembly latency (about 2–4 h per assembly hit).

**F3 — The specs reviewer is still serialized after code approval. This carries r14 F5 / r13 F3, which were never filed.**
- **Evidence:**
  - 106 of 106 spec-reviewed agent PRs: the first specs verdict came after a standing code APPROVE. On no PR did it precede the code verdict or follow a code CH.
  - 39 code verdicts were dismissed by specs-driven pushes (32 before 12-01, 7 after).
  - The same happened in oracle-fleet: PR #1159 had 3 dismissed code verdicts around 2 specs CH (12-01T01:56–03:18Z).
- **Mechanism:** the reflex dispatches specs only at a code-approved head, so each specs round discards a code approval.
- **Process change:** as carried, dispatch the specs reviewer at the first head together with the code reviewer.
- **Expected saving:** rail 3 only. About 39 code re-review rides a week (cents amortized) plus overlapped round latency. No rail-1 claim.

**F4 — A built branch refused only by an environmental pre-open leg is still recorded as a deliberate stop. This extends #4110; r14 F3 recurred.**
- **Evidence (oracle-fleet#1155):**
  - Haiku round 1 (11-30T20:32→22:42Z) built the change; the pr-gate python stage was green, with 2,807 tests passing.
  - The e2e serve leg failed: "RED on sandbox overlayfs/EXT4 fault (ImageVolumeMountFailed) — PR not opened".
  - It was recorded as `blocked-deliberate/worker-stop-report` (ledger) rather than a strike.
  - A phantom `agent/in-progress` was cleared at 23:01Z, round 2 was a sonnet no-op, and the PR opened 12-01T01:35Z. The ledger wall time is 17,308 s.
  - This is the same fault class as r14's oracle-fleet#943 and #1150.
- **Mechanism:** unchanged from r14. #4110 is parked `blocked-on: human` (intake 12-05T06:09Z: "nothing can classify 'environment' at that point today").
- **Process change:** none new. Attach this evidence to #4110 for the seat's ruling.
- **Expected saving:** rail 3. 2 extra rides (about 2 h of haiku plus a no-op) and about 3 h of latency. No park and no rail-1 cost this window.

**F5 — Post-launch Goals accumulate with no verdict moment: 29 open, 0 verdicts this window (low confidence).**
- **Evidence:**
  - 29 open `goal/post-launch` Goals; 27 were created since November; 0 closed in the window. Each one also holds an open `post-launch:` bucket issue.
  - 8 of the bundle's top-20 tasks are post-launch Goals, each with 2.1–5.9×10⁵ s of in-window standing stall: #3874, #3959, #3992, #3986, #3879, #3916, #3946, #4071. Their assembly-complete comments are dated 11-30T04:35Z–12-04T12:46Z.
  - #3874 has had live acceptance evidence posted since 11-30T05:17Z ("observed on the live cluster") and still has no verdict.
- **Mechanism:** assembly-complete moves the Goal to post-launch (ADR-102), but nothing presents the verdict-human Goals to a sitting. They wait for an unprompted operator read.
  - Caveat: many islands are not switched over yet, so some deferral is by design.
- **Process change:** `agents/coordinator-scan.sh`, which already creates the post-launch bucket (per #3894's body), lists each post-launch Goal older than 7 days, with its latest evidence comment, in one weekly digest read at the Monday sitting.
- **Expected saving:** rail 1, counterfactual. A verdict taken in a batch with B≈8–10 costs about €2–3 plus €5–8 in minutes, against €20–30 for a lone summons. Board noise drops by up to 58 open issues.

## Proposed process changes (table: change | artifact | expected saving | confidence)

| change | artifact | expected saving | confidence |
|---|---|---|---|
| Read prior specs `Verdict:` lines naming `<page>#K` and answer each class in `## Spec changes` (extends r14 F4; keep its open-sibling propagation) | `islands/intake/rules/intake.md` §Both shapes "Quote before you author" + `agents/coordinator/README.md` §arbitrate play | rail 3: about 4–10 fix rounds/week (23 repeat rounds this window), about 20–25 min latency each | medium |
| A ⚖-only row carries ⚖ on the page row; its expected keys exist in the sibling schema, or the schema is in `Touches` | `islands/intake/rules/intake.md` §Both shapes ("Which ⚖ is which" neighbour) | rail 3: about 2–4 rounds/week; about 2–4 h per affected assembly (#4094, #4008) | medium |
| Specs reviewer dispatched at the first head together with the code reviewer (carried r13 F3 / r14 F5) | review reflex dispatch (ADR-155 specs gate) | rail 3: about 39 re-review rides/week (cents) | low-medium |
| No new change; add oracle-fleet#1155 to #4110's evidence | `agents/coordinator/README.md` invariants ("infra failures are **strikes**") | rail 3: 2 rides and about 3 h per event | medium (mechanism); ruling pending |
| Weekly digest of post-launch Goals older than 7 d, with their evidence comments, for the Monday sitting | `agents/coordinator-scan.sh` (post-launch bucket creator) | rail 1: about €15–25 per verdict that would otherwise be a lone summons | low |

## Task granularity (per deep-dive task: chunked-right / should-have-been-one / fan-out — evidence)
- **homelab#3448 (umbrella, scan-decision and github-grammar): fan-out, correct.**
  - 0 rounds. Its 35 failure events are inbound CI from referenced PRs.
  - Sliced into Goals #3916 → #3986 → #4071 → #4133 → #4178, with 5 re-cuts in the window.
  - Cross-slice friction is specs repetition on SCAN-HOLD-TRANSIENT and SCAN-LANE-WALK (F1): 5 CH reviews across 3 Goals, against in-slice work that mostly merged first time.
- **homelab#3890 (dispatch track): fan-out, chunked right, with index friction early on.**
  - Goals #3946 → #3992 → #4067 → #4134.
  - On 11-30, concurrent chunks #3908 (master), #3954 (Goal #3916) and #3968 (Goal #3946) each spent 2 specs rounds on the same 4 SCAN-DISPATCH-* index marks between 01:20 and 07:56Z: 6 rounds of cross-chunk friction.
  - Fixed in substance by #3958 plus separate Status-sweep items. No repeat after 12-01 except R2/R4 (F2).
- **homelab#3891 (signals track): fan-out, with heavy cross-chunk friction on the index.**
  - SCAN-SIGNAL-* E-NO_EVIDENCE hit #3900 ×2, assembly #3914 and #3926 ×3, with 6 CH reviews between 00:16 and 04:13Z.
  - #3926's last block was ruled "a PR-body gap" by arbitration (04:16Z).
  - The later sweep items (#3990, #3999) were the right shape.
- **homelab#3874 (Goal, scan switch-over): chunked right.**
  - #3875 / PR #3900 took 4 rounds. 2 of them were signals-track marks (cross-track) and 1 was a code CH.
  - Assembly #3914 drew 1 R10 CH (01:49→05:12Z). Live acceptance was observed at 05:17Z. Since then the Goal has been a standing post-launch wait (F5).
- **homelab#3959 (Goal, launch third leg): chunked right, but integration rework came out of an in-chunk gap.**
  - #3961 / PR #3966 drew 2 specs CH (R2/R10) on LAUNCH-PREFLIGHT-GOAL-BUDGET.
  - Assembly #3982 drew R10 on the same key and sat 11 h 45 m. It minted #3983 / PR #3984, with 2 more R10 CH.
  - #3962 (7 min) and #3963 (10 min) merged clean.
  - Its class fix was #4032 ("a total shows its terms").
- **homelab#3992 (Goal, argv comparison): chunked right, with assembly rework.**
  - #3998's R2 on SCAN-DISPATCH-ITEM recurred as 2 R2 CH on assembly #4008.
  - #3994's out-of-Touches `scripts/diff-ci.sh` row needed operator PR #4000 (24 min).
- **homelab#3976 → PR #3981: chunked right — good-run contrast.**
  - 1 round; code and specs both approved at first review; 14 min open→merge.
- **homelab#3994 → PR #4004: chunked right.**
  - Round 1 was a deliberate stop on a commons gate row: cross-chunk friction, fixed in substance (later bodies such as #4150 and #4184 carry "the gate row").
  - Round 3 was one missing assertion: in-chunk work.

## Wins to codify (or "none observed")
- **Intake bullet from specs evidence (#3958 → PR #4035; #4032 → PR #4037).** E-NO_EVIDENCE went from 9 CH reviews to 0, and specs CH per PR from 0.51 to 0.19.
  - The reusable procedure: a recurring specs class becomes one intake.md §Both shapes bullet, with acceptance being a grep. F1 and F2 reuse it.
  - This is effectiveness evidence, already deployed. Don't refile.
- **"Gate row in Touches."** After #3978 and #3994 stopped on `scripts/diff-ci.sh`, later children (#4150, #4184) put the row edit in scope. 0 further stops. Already absorbed by authoring.
- **#3978's coordinator move.** When the pr-open gate was refused because master was red, it wired a native blockedBy edge on #3976 and re-queued. #3978 merged about 1 h later with no human touch.
- **Good run: #3976 / PR #3981.** 14 min, first-review approvals from both reviewers.

## Platform KPIs (bucket-A count · trend · proposed next gate)

**Bucket-A ≥ 5 distinct platform-logic events.** This is a trail-derived lower bound; the responder ledger was not read.
1. homelab#3976 (11-30T07:57Z): the island's review pick did not mirror the old member's `agent/blocked` exclusion, so master went red.
2. homelab#3978 (11-30T08:54Z): the `diff-ci.sh` scan row did not select replay families. The built branch was stopped.
3. homelab#3994 (11-30T10:55Z): the same class with new families. It needed operator PR #4000.
4. homelab#4012 (11-30T13:04Z): devbox-update does not sync `islands/intake/devbox.lock`, so the weekly bump PR went red.
5. oracle-fleet#1155 (11-30T22:42Z): an environmental pre-open refusal was recorded as a deliberate stop (F4).

**Not counted:**
- Duplicate `in-progress → review` belt comments on oracle-fleet#1155 (12-01T02:07 and 02:20Z): possibly a legitimate round re-label, unverified.
- #4167, egress drops to api.anthropic.com: ride infrastructure, not loop logic.
- #3957: origin 11-29, pre-window; fixed in window by PR #3974.

**Trend:** r11 5–6 → r12 ≥8 → r13 ≥9 → r14 ≥8 → **r15 ≥5**. This is the first fall. However, 4 of the 5 events fall on 11-30 (one drive day) and the counting method is mixed, so treat it as tentative. Events 1–4 were guarded or fixed in-window (#3981, #3985's gate-selection test, #4000, #4047).

**Proposed next gate (carried):** a replay fixture for strike classification. A worker exit whose AGENT_REPORT has `built: true` with an environment-class pre-open refusal must record an AGENT_STRIKE with an `error_class`, never a deliberate stop.
- This is the only class this week that is still unguarded and recurring (r14: 4 events; r15: 1).
- It is blocked on #4110's seat ruling.

## Predecessor score (deployment evidence and opportunities, or "insufficient evidence")
- **r14 F1 (Model-unavailable is a strike):** not deployed; evidence appended to #3002 on 12-04. **Insufficient evidence:** no model-unavailable exit in the in-window ledger (the only no-op was oracle-fleet#1155 round 2).
- **r14 F2 (unchanged-row specs finding goes to a follow-up):** filed as #4109 (12-04), parked `blocked-on: human` at 12-05T06:09Z. Not deployed. Opportunities are probable but unverified: #3900 and #3926 were blocked on SCAN-SIGNAL-* marks owned by #3891. I did not diff those against the merge base.
- **r14 F3 (env pre-open refusal is a strike):** filed as #4110, parked. Not deployed. **Recurred:** oracle-fleet#1155 (F4).
- **r14 F4 (propagate specs findings to siblings):** not filed (no matching issue found). **Recurred:** 16 repeat-key PRs (F1).
- **r14 F5 / r13 F3 (specs at the first head):** not filed. **Recurred:** 106/106 PRs, 39 dismissed code verdicts (F3).
- **r13 F1 lineage (#3655 → in-window #3958, #4032):** deployed 12-01. **Positive early signal:**
  - Specs CH per PR 0.51 → 0.19; PRs with a specs CH 35% → 16%.
  - Mean open→merge 84 → 25 min.
  - E-NO_EVIDENCE 9 → 0.
  - Confounded: the post-12-01 PRs are mostly small comparison children. Medium confidence.

## Evidence confidence (what you could NOT verify and why)
TOOL_GAP: gh run view --log-failed — the job log fetch from results-receiver.actions.githubusercontent.com timed out (egress), needed to find why openrouter-operator#111/#110 security bumps are red.

- **openrouter-operator#111 and #110** are both `[security]` automerge bumps, open since 11-05 with red `ci`. #111 was re-approved by the stamp 3 times on 12-05 while red. The cause is unread, so this is noted as a standing stall, not a finding.
- **Ledger:** 79 of 100 rows are not serialized. Model and tier calibration can't be assessed: cost is untracked and only 3 rows carry `budget_tier`. First-touch non-clean rates are taken as given: claude/sonnet 8 of 94; haiku 1 of 1 (oracle-fleet#1155, an environment fault, not the model).
- **Specs statistics** are homelab-only, from full review enumeration. Requirement keys come from `Verdict:` lines. The pre/post split is by PR creation time, not issue authoring time.
- **F1:** "authored after the earlier CH" is verified for the SCAN-HOLD-TRANSIENT chain only.
- **F5:** whether each post-launch Goal is verdict-ready (island live) was checked only for #3874.
- **Bucket-A:** a lower bound from GitHub trails. The responder ledger and `s3://agent-transcripts/` were not read, so model-level loops inside sessions are unobserved.
- **Access:** `RETRO_GH_TOKEN` was present. homelab, oracle-fleet and openrouter-operator were reachable. Other stack repos were not drilled because no deep-dive trail lives there.
- **Artifacts:** intake.md and `coordinator-scan.sh` are cited from master reads (intake.md at HEAD, coordinator-scan.sh via #3894's body), not from the brief's excerpts.

BEGIN-RETRO-FINDINGS
```retro-findings-json
{"schema_version":1,"findings":[{"mechanism":"specs-finding-not-propagated-to-sibling-children","surface":"agents/coordinator/README.md §arbitrate play","summary":"r15: 13 requirement keys re-flagged on 2-5 in-window PRs; 16 of 29 specs-CH PRs (23 of 40 specs CH rounds) carried a key already flagged earlier, including across successive Goals of one umbrella (SCAN-HOLD-TRANSIENT: #3925 Goal #3916, #3997 Goal #3986, #4082 x2 and assembly #4094 Goal #4071) and after the 12-01 intake fixes. Extend: besides open-sibling propagation, add an intake.md 'Quote before you author' read of prior Verdict: lines naming <page>#K, answered in ## Spec changes.","evidence":["https://github.com/teststuffstash/homelab/pull/3925","https://github.com/teststuffstash/homelab/pull/3997","https://github.com/teststuffstash/homelab/pull/4082","https://github.com/teststuffstash/homelab/pull/4094","https://github.com/teststuffstash/homelab/pull/3908","https://github.com/teststuffstash/homelab/pull/3968","https://github.com/teststuffstash/homelab/pull/4008"],"related_work":["https://github.com/teststuffstash/homelab/issues/3958","https://github.com/teststuffstash/homelab/issues/3655"]},{"mechanism":"intake-reading-misses-specs-r2-r4-classes","surface":"islands/intake/rules/intake.md §Both shapes","summary":"After #3958/#4032 (12-01) removed E-NO_EVIDENCE (9->0 CH), R2 (a row holding only under a ⚖ choice lacks ⚖ on the page row) and R4 (expected keys absent from the sibling *.schema.json) remain unguarded at intake: 17 CH reviews on 12 PRs window-wide, 4 of 8 post-fix specs CH, assembly #4094 held 3h44m, #4082 drew R2 twice. Proposed: one §Both shapes bullet requiring page-row ⚖ plus Spec changes listing and schema-key presence (schema in Touches).","evidence":["https://github.com/teststuffstash/homelab/pull/4082","https://github.com/teststuffstash/homelab/pull/4094","https://github.com/teststuffstash/homelab/pull/4008","https://github.com/teststuffstash/homelab/pull/3904","https://github.com/teststuffstash/homelab/pull/3966"],"related_work":["https://github.com/teststuffstash/homelab/issues/3958","https://github.com/teststuffstash/homelab/issues/4032"]},{"mechanism":"specs-review-serialized-after-code-approval","surface":"review reflex dispatch (ADR-155 specs gate)","summary":"r15: on 106/106 spec-reviewed agent PRs the first specs verdict followed a standing code APPROVE; 39 code verdicts were DISMISSED by specs-driven pushes (also oracle-fleet PR #1159, 3 dismissed). Carried: dispatch the specs reviewer at the first head together with the code reviewer.","evidence":["https://github.com/teststuffstash/homelab/pull/3926","https://github.com/teststuffstash/homelab/pull/3908","https://github.com/teststuffstash/oracle-fleet/pull/1159"],"related_work":[]},{"mechanism":"built-branch-env-preopen-refusal-classified-deliberate-stop","surface":"agents/coordinator/README.md invariants (infra failures are strikes) + STRIKE-channel row","summary":"r15 recurrence: oracle-fleet#1155 haiku r1 built and passed the python stage but the e2e serve leg was RED on ImageVolumeMountFailed (11-30T22:42Z); recorded blocked-deliberate/worker-stop-report, not a strike; phantom clear, a sonnet no-op round, PR ~3h later. Extend #4110 (parked blocked-on: human) with this evidence; no refile.","evidence":["https://github.com/teststuffstash/oracle-fleet/issues/1155","https://github.com/teststuffstash/oracle-fleet/pull/1159"],"related_work":["https://github.com/teststuffstash/homelab/issues/4110"]},{"mechanism":"post-launch-goal-verdict-never-scheduled","surface":"agents/coordinator-scan.sh post-launch bucket (goal/post-launch)","summary":"29 goal/post-launch Goals open (27 since November), 0 closed in the window; 8 of the bundle's top-20 tasks are post-launch Goals with 2.1-5.9e5 s in-window standing stall; #3874 has live acceptance evidence since 11-30T05:17Z and no verdict. Proposed: one weekly digest of post-launch Goals older than 7 d with their latest evidence comment, read in the Monday sitting (low confidence: some islands are not yet switched over).","evidence":["https://github.com/teststuffstash/homelab/issues/3874","https://github.com/teststuffstash/homelab/issues/3959","https://github.com/teststuffstash/homelab/issues/3992","https://github.com/teststuffstash/homelab/issues/3894"],"related_work":[]}]}
```
END-RETRO-FINDINGS
