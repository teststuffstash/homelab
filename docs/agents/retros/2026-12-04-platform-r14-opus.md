# platform loop retro r14 — claude-opus-5-5 (Opus 5.5)

## Coverage (window, bundle identity, completeness, late corrections)

**Window and bundle**
- Window: 2026-11-23T00:00:00Z → 2026-11-30T00:00:00Z (end exclusive). This continues directly from r13's cutoff.
- Bundle `287b1e59e41ad13d683d56627c8ee41dfaf0babc391fc78efc4e7f048f6d6b10`: run_id r14, storage key `platform/runs/20261130T000000Z`, source revision `7d56e31`, scope "live claims over committed mirror", 12 repos.
- Collected until 2026-12-04T12:30:08Z and prepared 12:31:37Z. That is about 4.3 days after the normal Monday 05:00 start. "Still needed?" checks use the state at 12-04.

**Whole-window population**
- 421 tasks and 6,819 events.
- 218 failure events, 0 of them infra-failure.
- 91 superseded cancellations.
- 108 dispatches, 101 worker-stat records.
- Worker cost was 0.0 from only 4 measured records, so cost is untracked.

**My own enumeration (used for every rate below)**
- All **57 agent-authored homelab PRs merged in the window**, with every review on them.
- Spot drills into oracle-fleet and circles.
- No rate uses the worst-K sample.

**Completeness**
- Ledger: 65 rows were emitted but **only 21 serialized**; 44 are missing because of the byte cap.
- Tasks: 20 selected, at most 8 events each.
- `previous_findings`: 0 of 43 serialized. I read r13 and r12 directly from `docs/agents/retros/`.

**Ledger rows carrying pre-window rounds (history, not in-window activity)**
- homelab#2588's two deepseek-v4.1-flash:exacto rate-limit rounds date from 2026-10-15.
- circles#135's three deepseek-v4.1-flash:exacto failures date from 2026-10-28.
- So the `first_touch_by_model` figure "deepseek :exacto 2/2 non-clean" is entirely pre-window.

**Late arrivals:** 2,368 in total, 20 serialized. All are corrections to June–July periods and add nothing to this window:
- sleep-tracking#7 events from 2026-06-30 to 07-01.
- homelab#68 events from 2026-07.

**Ledger blind spots (stated once):** I treated `reviewer_rounds`, `wall_time_s`, `retry_storms` and cost 0.00 as unreliable (FU-058). Review rounds come from PR review trails, and wall times are cross-checked against PR open→merge.

## Summary (≤5 lines)
1. **Specs review is still the round sink.** 19 of 57 agent PRs (33%) got specs CHANGES_REQUESTED (31 verdicts). R10 was the first-round blocker on 15 of them. 7 requirement keys were flagged on 2–4 sibling PRs each, so a lesson from one child doesn't reach the next.
2. **The r13 F1 fix (#3655, intake "read every row", merged 11-24T06:01Z) shows an early positive signal.** R10 hit 10 of 30 pre-deployment-authored PRs (33%) but only 3 of 20 post-deployment ones (15%). The sample is small. Two of the three escapes were on pre-existing rows of the same page, in two concurrent siblings.
3. **Two exit kinds bypass the strike channel:**
   - "Model unavailable" no-ops: circles#148 parked, and the operator hand-wrote the fix.
   - Built-but-unopened environmental pr-open refusals: 4 issues, 6 rides, 2 parks.
4. **The specs reviewer still runs only after a code APPROVE, on 57/57 PRs** (r13 F3, not deployed). That cost 23 dismissed code verdicts, each re-reviewed.
5. **Bucket-A ≥8, flat against r13's ≥9.** That makes four runs without a fall. Proposed next gate: a replay fixture for strike classification, which covers 5 of the 8 events.

## Findings (ranked, ≤6)

**F1 — A "Model unavailable" exit is recorded as a no-op, not a strike, so the router keeps serving dead cells and the item parks for a human.**
- **Evidence (circles#135 → PR #148):**
  - Sonnet built round 1 cleanly (PR opened 11-23T20:40Z).
  - The ci-red fix rounds were then served:
    - deepseek-v4-flash:exacto twice: no-ops at 18 s, head unmoved (ARBITRATE 21:01:59Z).
    - deepseek-v4-pro:exacto after a tier re-grade sm→lg: "`Model unavailable: openrouter/deepseek/deepseek-v4-pro:exacto` after 23s" (park comment 21:07:58Z).
  - The ledger shows 4 no-op rounds on those cells.
  - The item was parked `blocked-on: human` with no strike recorded. The operator then committed the fix by hand on 11-25T18:27Z ("sign rclone with Garage region…"), about 45 h later.
- **History (pre-window):** the same failure ("Model unavailable", 2026-10-28) produced homelab#3002, which is still open. Intake had ruled it "not worth a ride" on 11-22 because "the router already excludes a task's struck cells". Exclusion works only on strikes, and these exits were never recorded as strikes.
- **Mechanism (falsifiable):** the README invariant "a no-op round — stats posted, HEAD unmoved — is not a logic round" catches provider-unavailable exits before the strike rule does. So neither the struck-cell exclusion nor the identical-`(model, error_class)` swap ever fires.
  - Test: every in-window no-op under 60 s with `Model unavailable` in its last log lines has no AGENT_STRIKE.
- **Process change:** in the README invariants, add one clause after the no-op sentence: "…unless the run log carries a provider/model-unavailable error, which is a **strike** (`error_class=model-unavailable`) and swaps the model." Extend #3002 rather than filing a new issue.
- **Expected saving:**
  - Rail 1: one out-of-sitting summons plus hand-coding, about €20–30 + ~20 min ≈ **€45–55 per event**, plus about 45 h of latency.
  - Rail 3: 3 wasted rides (seconds each, cents).

**F2 — Specs findings on rows the PR didn't author are charged to whichever PR touches the page: an escalation to the operator, and the same fix done twice.**
- **Evidence:**
  - **PR #3731 (homelab#3699, a one-sentence fix):** the specs reviewer raised R10 on an *unchanged* row, r20.1 GW-CODEX-HEADROOM (11-24T05:59Z). The coordinator escalated it as "a scope decision, not a fix round" (06:04Z). The operator ruled option (b) on 11-25T16:35Z: the row fix rides a separate issue (#3746), and the PR keeps its one sentence. The merge followed about 35 h after PR open.
  - **Concurrent siblings on `gateway/specs/endpoints/sessions.md`:** PR #3838 (#3791) and PR #3841 (#3807) were both queued in the same intake sitting (11-28T05:37Z). Both got R10 on the **same two pre-existing rows**: GW-REDACT "upstream 401 body is summarised" and GW-SESSIONS-PULL r59.4 "pulled token rides the data plane" (06:09Z and 06:58Z).
    - #3838 fixed them and merged at 06:42Z.
    - #3841's round-3 directive (07:02Z) still ordered a fresh edit of the same rows.
- **Mechanism:** the specs rubric adjudicates every row on a page in scope ("rows on pages in scope are not 'outside Touches'", ARBITRATE on #3791). Pre-existing debt is therefore billed to the first PR to touch the page, or to every concurrent one.
  - Test: the R10 keys on #3838 and #3841 exist at the merge base of both branches.
- **Process change:** make the operator's 2026-11-25 ruling on PR #3731 the default in the README §arbitrate play. A specs finding on a row the PR neither adds nor changes goes to a Follow-up, deduplicated against open issues on the same row-key, and does not block the PR. When a merged sibling has already fixed the row-key on base, the directive is "merge base", not an edit. This is related to r12 F1 (unchanged rows go to Follow-ups, not deployed) and to #3655 clause (c).
- **Expected saving:**
  - Rail 1: one escalation per week, about €20–30, plus about 35 h of latency.
  - Rail 3: one duplicate fix round (1 coordinator + 1 worker + 2 re-review rides).

**F3 — A built branch with an environmental pr-open refusal ends as a "deliberate stop", outside the strike channel: 4 issues, 6 rides, 2 parks.**
- **Evidence (each AGENT_REPORT says the work was built and CI-green locally, but no PR was opened):**
  - homelab#3804 (11-27T06:24Z): `gateway-specs-site-e2e`, pip install of playwright failed with an SSL error.
  - homelab#3807 (11-28T06:25Z): the playwright image/mirror.
  - oracle-fleet#943, r1 14:36Z and r2 17:24Z on 11-27: kind `ImageVolumeMountFailed`.
  - oracle-fleet#1150, r1 16:06Z and r2 17:24Z on 11-28: the same fault.
  - The homelab pair recovered after one extra ride each. The oracle pair each burned 2 rides and parked.
  - #1150 needed a seat to remove a blockedBy edge (11-29T18:09Z) before round 3 went green on another node.
  - #943's park was prose only. It stayed parked about 34.5 h after the cause, homelab#3831, closed (11-29T19:50Z), and was released only by an intake sitting on 12-01T06:23Z, about 85 h parked in total.
- **Mechanism:** the ledger records these as `blocked-deliberate / worker-stop-report`, not strikes. So the identical-`error_class` ≥2-distinct-issues-in-24h fleet rule doesn't fire. #943 r2 → #1150 r1 was 22 h 42 m apart, inside 24 h. Without that rule there is no `fleet-fault cause=` marker, and the #1539 auto un-latch has nothing to key on.
- **Process change:** in the README invariant "infra failures are strikes", add: "an AGENT_REPORT with `built: true` whose only refusal is a `class=environment` pre-open leg is a **strike** (`error_class=<leg>`), not a deliberate stop". The existing STRIKE-channel path (one AGENT_ERROR, one filed issue with the fleet-fault marker, #1539 un-latch on close) then applies unchanged.
- **Expected saving:**
  - Rail 1: one seat act (#1150 edge removal, €5–30 depending on the sitting), and #943 released about 34 h sooner.
  - Rail 3: 2 second rides (about 1 h of sonnet each).

**F4 — Specs findings don't carry to sibling children or to the assembly, so the same requirement gets flagged 2–4 times.**
- **Evidence:** 7 requirement keys were flagged on two or more PRs, covering 13 of the 19 specs-blocked PRs:

| Requirement key | Flagged on PRs | Notes |
|---|---|---|
| SCAN-CLAUSE-GOAL | #3783 → #3786 → #3790 → assembly #3796 | sequential children of Goal #3656 |
| LAUNCH-ADMIT-LAUNCHER | #3778 → #3789 → assembly #3793 | Goal #3480 |
| LAUNCH-ADMIT-BOUND | #3778, #3793 | Goal #3480 |
| GW-METRICS | assembly #3821 → #3824 | Goal #3803 |
| SCAN-REFLEX-BREAKER | #3698, #3897 | |
| GW-REDACT | #3838, #3841 | see F2 |
| GW-SESSIONS-PULL | #3838, #3841 | see F2 |

- **Assembly PRs:** 3 of 5 drew change requests (#3793: 1 code CH naming 5 robustness defects plus 2 specs CH; #3796: 2 specs CH; #3821: 4 specs CH and 5 h 27 m open→merge). They minted 4 rework child issues, each a full dispatch/review cycle: #3795, #3798, #3799, #3822. #3822's own PR #3824 drew 2 more specs CH.
- **Mechanism:** a child's specs verdict lives only on its own PR. The next child's worker, and the assembly author, never see "R10 on K: cells need prose", so they reintroduce the same defect class on new rows of K.
  - Test: the sibling flagged second was dispatched after the first sibling's CH on K. Checked for #3789: dispatched after #3778's 20:48Z CH.
- **Process change:** in the README §arbitrate play, add: when the coordinator rules a specs CH on requirement K blocking, it appends one `Prior specs finding on K: <code> — <one line>` bullet to every *open* sibling under the same Goal whose `Touches` include K's page.
- **Expected saving:**
  - Rail 3: about 10 repeat flags → **about 6–8 fix rounds/week**, plus some of the 3 assembly-minted specs child cycles.
  - No rail-1 claim.

**F5 — The specs reviewer still waits for the code reviewer's APPROVE, so every specs fix discards a code approval (r13 F3, not deployed).**
- **Evidence:**
  - On **57 of 57** specs-reviewed agent PRs, the first specs verdict followed a code APPROVE that was still standing or later dismissed.
  - 11 PRs had code CH before the first specs verdict.
  - **23 code-reviewer verdicts were DISMISSED** by specs-driven pushes and then re-reviewed. In an 8-PR sample, every dismissed verdict but one was an APPROVE.
  - Example, PR #3789: code AP → spec CH 00:08Z → code AP dismissed → spec CH 00:26Z → code AP dismissed → AP/AP 00:36Z.
- **Mechanism:** specs findings on rows present at the first head wait for code convergence. Each specs round then invalidates the code approval.
- **Process change:** as r13 proposed, the review reflex dispatches the specs reviewer at the first head together with the code reviewer.
- **Expected saving:**
  - Rail 3 only: about 23 code re-review rides/week (cents at amortized price), plus overlapping round latency.
  - No rail-1 event this window (r13 had one round-bound breach).
- **Confidence:** low-medium. The ordering may be a deliberate cost choice.

## Proposed process changes (table: change | artifact | expected saving | confidence)

| change | artifact | expected saving | confidence |
|---|---|---|---|
| A `Model unavailable` exit is a strike (`error_class=model-unavailable`), not a no-op; extend #3002 | `agents/coordinator/README.md` invariants (no-op round sentence) | rail 1: about €45–55 per event (circles#148 summons plus hand fix), about 45 h latency; rail 3: 3 rides | medium-high |
| Specs findings on rows the PR neither adds nor changes go to a deduplicated Follow-up; a row already fixed by a merged sibling gets "merge base" | `agents/coordinator/README.md` §arbitrate play | rail 1: about €20–30 per escalation (#3731), about 35 h; rail 3: 1 duplicate round (#3841) | medium |
| `built: true` plus a `class=environment` pre-open refusal is a strike, so the fleet-fault marker and #1539 un-latch apply | `agents/coordinator/README.md` invariants ("infra failures are strikes") + STRIKE-channel row | rail 1: €5–30 (one seat act), #943 about 34 h sooner; rail 3: 2 rides | medium |
| A blocking specs CH on requirement K appends a `Prior specs finding on K` bullet to open same-Goal siblings touching K's page | `agents/coordinator/README.md` §arbitrate play | rail 3: about 6–8 fix rounds/week plus part of the 3 assembly-minted specs child cycles | low-medium |
| Specs reviewer dispatched at the first head together with the code reviewer (r13 F3, carried) | review reflex dispatch (ADR-155 specs gate) | rail 3: about 23 code re-review rides/week (cents) | low-medium |

## Task granularity (per deep-dive task: chunked-right / should-have-been-one / fan-out — evidence)

- **homelab#3448: fan-out, correct as an umbrella.**
  - 0 rounds. Its 17 failure events are inbound CI from referenced PRs.
  - The seat re-cut it on 11-23 (intake) and 11-29T22:53Z (operator), and then twice more after the window.
  - The cost is waiting, by design (`blocked-on:` chain), not chunk friction.
- **homelab#3408 → PR #3789: chunked right, with sibling friction.**
  - 4 rounds. R10 on LAUNCH-ADMIT-LAUNCHER, the requirement #3778 had already been flagged on 3 h earlier (F4).
  - The rounds went on cross-chunk repetition, not in-chunk work.
- **homelab#3480 (Goal, 5 children): should-have-been-one for #3484+#3485+#3486.**
  - All three edit the same admission component, `islands/launch/src/launch/gateway_admit.py`.
  - Code CH on that component: #3785 ×1, #3787 ×2, #3788 ×2.
  - The assembly #3793 still found **5 blocking robustness defects** in `gateway_admit.py` (→ #3795) plus 2 specs CH (→ #3799). That is integration rework the child reviews missed.
  - One larger-model task on the component would have been reviewed whole.
- **homelab#3656 (Goal): chunked right, but should have been a fan-out with a shared prior-findings brief.**
  - SCAN-CLAUSE-GOAL was flagged on #3783, #3786, #3790 and assembly #3796 (→ #3798).
  - These were sequential children, not concurrent ones, so serializing them would not help; F4's propagation would.
- **homelab#3791 → PR #3838: chunked right.**
  - 1 specs round, on pre-existing rows that its concurrent sibling #3807 also paid for (F2).
  - Open→merge took 49 min.
- **homelab#3461 → PR #3896: chunked right.**
  - 3 rounds (R10 on SCAN-GH-LABELS plus a code CH), all in-chunk.
  - Open→merge took 53 min.
- **homelab#3305 (Goal): chunked right, but there was integration friction from goal-branch age.**
  - The assembly PR #3784 opened DIRTY: `goal/3305-runtime-tiers` was **384 commits behind master**, with 13 conflict hunks in 7 files.
  - The coordinator escalated correctly, since workers push only to `fix/`.
  - Two seat sessions followed (11-25T22:19Z trial, 11-27T09:02Z attended merge), costing about 36 h.
  - The cause was the 13-day goal branch, not the chunk boundaries. Not filed as a finding: 1 instance.
- **oracle-fleet#1029 → PR #1143: chunked right.**
  - 2 rounds (1 specs CH); open→merge took 1 h 50 m.
  - Live-acceptance closeout was done by the agent (`tools/list` read 11-27T19:28Z).

## Wins to codify (or "none observed")
- **homelab#3846 → PR #3859 (good-run spot check):**
  - 15 min open→merge, 2 commits; both bots approved at first review, specs saying "no blocking finding".
  - A real spec change: 4 rows added, 5 cells changed, a ⚑ gap in two index tables.
  - The body dictated `## Spec changes` verbatim, with a `grep -c` acceptance line. It was authored after #3655, which already codifies this shape ("Quote before you author" plus "Read every row the body touches"), so it is effectiveness evidence, not a new recipe item.
- **The coordinator's handling of #1150:** it filed one fault (#3831), extended it with sibling evidence instead of filing a second, and wired a **native blockedBy edge**. That is the machine-readable wait F3 generalizes. #943, parked in the same window with prose only, is the contrast.

## Platform KPIs (bucket-A count · trend · proposed next gate)

**Bucket-A ≥8 distinct platform-logic events.** This is a lower bound counted from GitHub trails; the responder ledger was not read.
1. circles#148: Model-unavailable no-ops not recorded as strikes, and the router re-served dead :exacto cells (11-23T20:47–21:07Z).
2. An intake repair session ended rc≠0 (11-23T07:09Z, one sitting; #2588 and #3690 got the same 11-finding text). This recurs from r13 #9.
3. homelab#3804: built, but the environmental pr-open refusal was recorded as a deliberate stop (11-27).
4. oracle-fleet#943: same (11-27).
5. homelab#3807: same (11-28).
6. oracle-fleet#1150: same (11-28).
7. #3731: the coordinator escalated an unchanged-row specs finding to the operator (11-24T06:04Z).
8. homelab#3727: AGENT_STRIKE with `error_class=unknown`, an unclassified strike (11-24T06:14Z).

Not counted:
- The standing stale latches the operator released by hand in the 11-23 sweep (#3596, #3594, #3501, oracle-fleet#965, #1563, #1571, circles#135). These are standing, from earlier windows, and tracked in #3709 → #4029/#4030.
- The #3784 goal-branch conflict.
- 36 in-window #1106 belt reconciliations (C6 is effectively skipped on master merges; structural and harmless).

**Trend:** r11 5–6 → r12 ≥8 → r13 ≥9 → r14 ≥8. The counting methods are mixed, so this is flat, not a fall. It is the **fourth run without a fall**. The ADR-103 trigger (revisit label-carried loop state) is flagged for the operator, not asserted. F3's prose park versus a blockedBy edge is that problem in small form.

**Proposed next gate: a replay fixture for strike classification.**
- A worker exit whose log carries `Model unavailable`, or an AGENT_REPORT with `built: true` and a `class=environment` refusal, records an AGENT_STRIKE with an `error_class`. It never records a no-op or deliberate stop.
- This is the highest-recurrence unguarded class this week: 5 of 8 events (F1 + F3).
- r13's proposed gate (reflex skips parked PRs) had no opportunity this window.

## Predecessor score (deployment evidence and opportunities, or "insufficient evidence")

- **r13 F1 (R10 at authoring) — deployed in substance, early signal positive, low confidence.**
  - Deployed as #3655 → PR #3729, merged 2026-11-24T06:01:45Z. It adds the `islands/intake/rules/intake.md` bullet "Read every row the body touches", clauses (a)–(c), instead of the issue-authoring recipe.
  - Opportunities in-window:
    - Agent PRs whose issue was authored after deployment: R10 on **3 of 20 (15%)**, any specs CH on 5/20.
    - Authored before deployment: R10 on **10 of 30 (33%)**, any specs CH on 11/30.
  - The post-deployment set mixes in non-spec bodies.
  - The escapes:
    - #3791 and #3807 both passed intake (11-28T05:37Z), yet R10 fired on pre-existing rows. Clause (c) should have covered #3807, which adds to GW-SESSIONS-PULL.
    - #3822 was coordinator-minted from an assembly review and **bypassed intake**.
  - These escapes feed F2 and F4.
- **r13 F2 (park not un-latched) — not deployed; recurred.**
  - #3709 was open throughout the window and split on 12-01 into #4029/#4030.
  - Recurrences: 7 latches released by hand on 11-23, and #943 parked about 34.5 h after its cause closed.
- **r13 F3 (specs at first head) — not deployed; recurred** on 57/57 PRs with 23 dismissed code verdicts. Carried as F5.
- **r13 F4 (reviewer skips parked PRs) — insufficient evidence.** oracle-fleet#1051 merged 11-22, and I saw no reviewer re-review of a parked PR in-window.
- **r13 F5 (#3680/#3681 `classify_touches` verify) — 1 opportunity, no false park.**
  - homelab#2588's AGENT_INFEASIBLE on `islands/scan/**` (11-23T07:59Z, after deployment) was parked.
  - On 11-25 the operator ruled that the work belongs to the scan island (#3776), upholding the park in substance.
  - The AGENT_REPORT "blocked by Touches" shape did not recur: all 4 in-window deliberate stops were environmental (F3).
- **r12 F1 (unchanged rows → Follow-ups) — not deployed.** The operator's #3731 ruling (b) is a manual instance of it, which feeds F2.

## Evidence confidence (what you could NOT verify and why)
- **Ledger:** 44 of 65 emitted rows were not serialized, so ledger counters are taken as given. The 9 `blocked-deliberate` rounds are only 7 accounted for in serialized rows and trails.
- **Cost:** none measured (4 records, $0.0). Rail-2/3 savings are given in rides, not dollars. Rail-1 figures use the €100/h batch-entry model with estimated sitting membership.
- **Bucket-A** is a trail-derived lower bound. I did not read the responder ledger or `s3://agent-transcripts/`, so model-level retry loops inside sessions are unobserved. #3727's `unknown` strike was not investigated.
- **Review enumeration** is complete for homelab agent PRs merged in-window. oracle-fleet and circles were only spot-drilled, so the specs rates are homelab-only.
- **F1:** I inferred that the two 18 s deepseek-v4-flash no-ops were also `Model unavailable` from the ARBITRATE text and their duration. Only the v4-pro exit's error text is quoted in the trail.
- **F2:** that the R10 rows on #3838/#3841 pre-date both branches comes from the review text ("pre-existing", unchanged rows), not from a diff of the merge base.
- **F4:** the claim that the next sibling was dispatched after the earlier CH is verified for #3789 only.
- **Cross-repo access:** homelab, oracle-fleet and circles were all reachable with the fleet read token. No named tool failed, so there are no TOOL_GAP lines.

BEGIN-RETRO-FINDINGS
```retro-findings-json
{"schema_version":1,"findings":[{"mechanism":"model-unavailable-exit-classified-noop-not-strike","surface":"agents/coordinator/README.md invariants (no-op round vs strike)","summary":"circles#148 ci-red fix rounds were served deepseek-v4-flash:exacto (2x 18s no-op) and deepseek-v4-pro:exacto ('Model unavailable', 23s); recorded as no-ops, no strike, so struck-cell exclusion never fired; parked blocked-on: human and the operator hand-committed the fix ~45h later. Proposed: a Model-unavailable exit is a strike (error_class=model-unavailable), not a no-op; extend #3002.","evidence":["https://github.com/teststuffstash/circles/pull/148","https://github.com/teststuffstash/circles/issues/135"],"related_work":["https://github.com/teststuffstash/homelab/issues/3002"]},{"mechanism":"specs-finding-on-pre-existing-row-charged-to-touching-pr","surface":"agents/coordinator/README.md §arbitrate play (specs CHANGES_REQUESTED ruling)","summary":"Specs R10 on rows the PR did not author: PR #3731 (one-sentence fix) escalated to the operator, ~35h, ruled (b) row fix via #3746; concurrent siblings PR #3838 and PR #3841 both fixed the same pre-existing GW-REDACT and GW-SESSIONS-PULL rows. Proposed: findings on rows the PR neither adds nor changes become a deduplicated Follow-up; a row already fixed by a merged sibling gets 'merge base', not an edit.","evidence":["https://github.com/teststuffstash/homelab/pull/3731","https://github.com/teststuffstash/homelab/pull/3838","https://github.com/teststuffstash/homelab/pull/3841"],"related_work":["https://github.com/teststuffstash/homelab/issues/3655","https://github.com/teststuffstash/homelab/issues/3746"]},{"mechanism":"built-branch-env-preopen-refusal-classified-deliberate-stop","surface":"agents/coordinator/README.md invariants (infra failures are strikes) + STRIKE-channel row","summary":"4 issues (homelab#3804, #3807, oracle-fleet#943, #1150) built and pushed but no PR because an in-pod e2e leg failed environmentally (playwright SSL/image, kind ImageVolumeMountFailed); recorded as blocked-deliberate, not strikes: 6 rides, 2 parks, a seat edge removal, #943 parked ~34h after cause #3831 closed. Proposed: built:true plus a class=environment refusal is a strike, so the fleet-fault marker and #1539 un-latch apply.","evidence":["https://github.com/teststuffstash/oracle-fleet/issues/943","https://github.com/teststuffstash/oracle-fleet/issues/1150","https://github.com/teststuffstash/homelab/issues/3804","https://github.com/teststuffstash/homelab/issues/3807"],"related_work":["https://github.com/teststuffstash/homelab/issues/3831","https://github.com/teststuffstash/homelab/issues/3709"]},{"mechanism":"specs-finding-not-propagated-to-sibling-children","surface":"agents/coordinator/README.md §arbitrate play","summary":"7 requirement keys flagged on 2-4 PRs each (SCAN-CLAUSE-GOAL on #3783/#3786/#3790/#3796; LAUNCH-ADMIT-LAUNCHER on #3778/#3789/#3793; GW-METRICS on #3821/#3824), covering 13 of 19 specs-blocked PRs; 3 of 5 assembly PRs minted rework children (#3795, #3798, #3799, #3822). Proposed: a blocking specs CH on requirement K appends a 'Prior specs finding on K' bullet to open same-Goal siblings touching K's page.","evidence":["https://github.com/teststuffstash/homelab/pull/3796","https://github.com/teststuffstash/homelab/pull/3793","https://github.com/teststuffstash/homelab/pull/3821","https://github.com/teststuffstash/homelab/pull/3789"],"related_work":[]},{"mechanism":"specs-review-serialized-after-code-approval","surface":"review reflex dispatch (ADR-155 specs gate)","summary":"r14 recurrence: on 57/57 specs-reviewed agent PRs the first specs verdict followed a code APPROVE; 23 code-reviewer verdicts were dismissed by specs-driven pushes and re-reviewed (e.g. PR #3789, PR #3698). Proposed (carried from r13): dispatch the specs reviewer at the first head together with the code reviewer.","evidence":["https://github.com/teststuffstash/homelab/pull/3789","https://github.com/teststuffstash/homelab/pull/3698","https://github.com/teststuffstash/homelab/pull/3860"],"related_work":[]}]}
```
END-RETRO-FINDINGS
