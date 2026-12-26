# platform loop retro r16 — Opus 5.5 (claude-opus-5-5)

## Coverage (window, bundle identity, completeness, late corrections)
- **Window:** `2026-12-07T00:00:00Z` → `2026-12-14T00:00:00Z` (end exclusive).
  - Collected until `2026-12-14T04:30:10Z`; prepared `05:00:09Z`; run `r16`; series `platform`.
  - `bundle_id 0841a5d915c6881669aecf7977eaf2b546e654e0b31093a75e0a0bc6b1756f4b`, `source_revision 42df9e84`, `storage_key platform/runs/20261214T000000Z`.
- **Population (whole window):** 451 tasks, 6,416 events, 12 repos.
  - 185 failure events, 0 infra-failure events, 142 superseded cancellations.
  - 79 worker-stat records (35,169 s worker duration); 0 cost-measured records.
- **Ledger:** 66 rows emitted, all `agent/done`, with 79 round entries.
  - Exit statuses: 77 `clean`, 2 `ci-failed`/`ci-red`.
  - First touch: `claude/sonnet` on 62 tasks, 1 non-clean. Model is not attributed for 4 tasks.
- **Sampling:** 21 of 451 tasks serialized (cap 40, max 8 events per task). Deep-dive ranks 1–8 are #3448, #4465, #4470, #4365, #3890, openrouter-operator#111, #4319 and #4024.
  - The trails were completed from GitHub: every review on 220 homelab PRs created 12-07..12-13, and full timelines for every multi-round ledger row.
- **Ledger serialization gap:** only 22 of 66 rows are serialized. Their rounds sum to 39; with the other 44 at one round or more, that gives at least 83 round entries against the stated 79. The row/population counters disagree; I treat the population counters as authoritative and say so here once.
- **Known ledger blind spots (stated once):** `reviewer_rounds`, `wall_time_s`, `retry_storms` and `total_cost_usd` are treated as unreliable per FU-058. Review rounds and wall times below come from PR and issue trails. `$0.00` on these subscription rows means untracked.
- **Late arrivals:** 2,944 observed in-window. The 20 serialized ones all belong to earlier periods:
  - sleep-iac#80: 2026-08 and 2026-10 label and check churn.
  - oracle-fleet#866: 2026-10.
  - They are corrections to those periods only. None changes this window's totals.
- **Previous findings:** `previous_findings` was empty in the bundle (total 54). The r15 report was read from `docs/agents/retros/2026-12-07-platform-r15-opus.md` at master.

## Summary (≤5 lines)
- **Bucket-A ≥4** (r15 ≥5): the second fall in a row. The newest class is goal-checkpoint adoption putting `agent/queued` on 9 children of Goal #4465 that their bodies mark seat-built. The loop dispatched 3 of them; 2 collided with operator PRs.
- **Most operator time went to merge conflicts.** Island index files (`islands/*/specs/README.md`, `…/worlds/README.md`) caused 3 operator hand-merges in 3 days (#4322, #4382, #4441), each after a 14–19 h DIRTY stall. In 2 of the 3, the bot had already posted the exact resolution.
- **A security fix has been stuck for 39 days.** openrouter-operator#111 (2 CVEs) is red on the same pin guard since a human was asked on 11-05. This window it still drew 5 stamp approvals and all 3 of the population's ci-retries.
- **Specs rework is down to 8 of 64 agent PRs.** All 9 specs change-requests were fixed in exactly one round each. R10 (a condition stated only in a row's description) is 8 of the 12 cited keys; it extends the open #4395. Serialization (r15 F3) persists: 0 of 64 PRs got the specs review first.
- **r15 F2 deployed 12-12 (#4384), effect unproven:** the post-deploy specs-CH rate is flat (4/14 vs 4/29), and its exact class (⚖ rows) recurred once (#4436).

## Findings (ranked, ≤6)

**F1 — Goal-checkpoint adoption queues seat-built children, so the loop and the operator build the same issue (bucket-A).**
- **Evidence (all 2026-12-13):**
  - #4465's `epic-dispositions` marks #4466–#4475 "adopted by=checkpoint" at 17:34:24–43Z.
  - `homelab-agents-1234[bot]` then labelled #4466–#4474 `agent/queued` at 17:34:50–17:35:08Z. All nine bodies say "Built by a seat subagent (not dispatched by the loop: no `agent/queued`)".
  - The coordinator's item judgment declined 6: #4466 17:40, #4467 18:39, #4468 17:45, #4469 18:43, #4470 20:08 (it explicitly noticed the bot queued it), #4471 20:13.
  - It dispatched 3: #4473 at 20:17, #4472 at 20:46, #4474 at 23:03.
  - #4473: the operator opened #4494 at 20:30Z. The loop opened #4498 at 20:59Z (2,293 s; 305k in + 6.36M cached / 49k out tokens). Its round-2 ci-red fix was refused by the FU-042 preflight at 21:07Z. #4498 is **still open**, DIRTY, against a closed issue.
  - #4472: the operator opened #4499 at 21:20Z. The loop opened #4501 at 21:33Z (2,612 s; 572k in + 5.41M cached / 47k out tokens) and drew a reviewer CHANGES_REQUESTED. #4501 was closed as a duplicate at 21:45Z.
  - #4474: built by the loop and merged (#4505). Whether the operator intended that is unverified.
- **Mechanism (falsifiable):** the checkpoint's "adopted" disposition applies `agent/queued` without reading the body's seat-built marker. The README makes `agent/queued` "the ONE dispatch precondition (ADR-122 (2))", so the only remaining guard is per-item LLM judgment, and it held 6 of 9 times.
  - Test: no adopted child that lacks the marker was declined, and all 9 marked children were labelled within 18 s of each other.
- **Process change:** in the README state-machine row `agent/queued`, add to the "Set by" cell: "never by a goal-checkpoint adoption on a child whose body says `not dispatched by the loop`". Guard it with the replay fixture proposed under KPIs.
- **Expected saving:**
  - Rail 1: one in-sitting cleanup per collision (close #4498, triage #4501's carried-over directive), about €3–8 each, so about €6–16 this week. It also removes the risk of two diverging implementations reaching one goal base.
  - Rail 3: 2 wasted Sonnet rides (about 82 min, about 12.1M tokens mostly cached) plus 1 reviewer pass and 1 refused fix dispatch. Cash-amortized cost is about $0 marginal; the API-equivalent was not computed (no meter access).

**F2 — Conflicts on island index files wait 14–19 h for an operator hand-merge, even when the bot has already posted the resolution.**
- **Evidence:**
  - **#4322** (Goal #4305 assembly): DIRTY 12-11 08:00Z on one hunk of `islands/scan/specs/worlds/README.md`. The bot posted the exact resolution at 07:56Z. The scan's merge-conflict ruling at 10:59Z reads "A `goal/**` head takes no worker push and no `update-branch` … `blocked-on: human`". The operator merged at 21:46Z: 13.8 h.
  - **#4441** (Goal #4409 assembly): DIRTY 12-12 22:48Z on `islands/intake/specs/README.md`. The conflict was caused by master's #4365, which merged 19:58Z with a new Status column. The bot posted a resolution "verified with a local `git merge origin/master`". The operator merged 12-13 18:13Z: 19.4 h.
  - **#4382** (#4377, a non-goal fix branch): labelled `merge-conflict` 12-12 01:44Z on `islands/scan/specs/README.md` and `…/worlds/README.md`. No merge-conflict unit appears on the PR. The operator merged master at 18:21Z: 16.6 h. This explains the ledger's 64,875 s wall for #4377.
  - **Contrast, #4241** (launch `worlds/README.md`, non-goal head): the loop's merge-conflict resume resolved it in 21 min (12-09 06:30 → 06:38Z).
  - Across 220 PRs created in the window there were 10 `merge-conflict` label events on 8 PRs. Every operator hand-merge on an agent-authored PR was on an index file.
- **Mechanism:** index and worlds pages are append-hot files shared by every leg of an island. A goal head refuses worker pushes by rule, so even a mechanical, pre-verified index-only resolution waits for a seat sitting.
  - Test: every operator merge commit's `# Conflicts:` list contains only `islands/*/specs/README.md` or `…/worlds/README.md`.
- **Process change:** in the README bullet "**Your writes are labels, comments and merge-state via `gh`**", add one clause: "merge-state includes a master-merge commit onto a `goal/**` head when the only conflict is in `islands/*/specs/README.md` or `islands/*/specs/worlds/README.md` and you posted and verified the resolution by a local `git merge`".
- **Expected saving:**
  - Rail 1: 3 operator touches this week (2 on goal heads in scope, plus #4382). In-sitting that is about €3–8 each; any that forced a lone summons costs €20–30. So about €6–16 per week, up to about €60.
  - Latency: about 50 h of assembly and PR DIRTY time this week. #4382's missing unit is a separate, unverified gap; see Evidence confidence.

**F3 — A red, human-escalated Renovate security bump keeps drawing automation and never resurfaces to a human.**
- **Evidence:**
  - openrouter-operator#111 (filelock v4, CVE-2026-112936/112907) has been open since 11-05.
  - The coordinator ruled on 11-05 23:23Z: not worker-fixable, "Needed from a human". `deps-pin-guard` refuses a structural lock delta.
  - The delta is unchanged at today's head: `platformdirs` removed and `packaging` added under python-discovery/virtualenv (`gh pr diff`).
  - In-window, 5 stamp "Auto-approved" reviews landed on red heads, one after each Renovate rebase: 12-09 09:08, 12-10 02:14, 12-10 21:55, 12-12 09:09 and 12-13 03:49Z.
  - 3/3 ci-retries were spent 12-07 19:12–21:03Z, two of them on `startup_failure` caused by the retry's own `labeled` re-fire. These are all 3 of the population's `agent-ci-retry` events.
  - Standing stall in-window is 72,614 s. No human touch appears on the trail since 11-05.
- **Related work:** #3870 (closed 11-30) fixed re-review-on-rebase for the reflex, but the in-cluster automerge stamp (ADR-170 phase 2, this repo's #128) is a new path with the same symptom. #4362 (open) is the sibling "armed lock PR has no actor" sink. #2152 (closed) is the earlier armed+red non-loop class.
- **Mechanism:** the ruling is a comment only. The PR keeps `automerge` armed and carries no human-gate label, so the stamp and the ci-retry treat every rebase as fresh, while nothing presents it to a sitting.
- **Process change:** in the README state-machine row `agent/blocked`, extend "Set by": "coordinator — also when its ruling on an ARMED bump ends `Needed from a human`". The label already excludes the item by selector and is the surface a sitting reads. Extend #4362; do not file a separate issue.
- **Expected saving:**
  - Rail 1: turns a silent 39-day security stall into one batched in-sitting item (about €3–8) instead of a later lone security summons (about €20–30).
  - Rail 3: about 5 stamp passes and 3 CI runs a week, which is cents.

**F4 — Specs rework: R10 description-only conditions dominate, every change-request converges in one round, and serialization persists. This extends #4395 and carries r15 F3.**
- **Evidence (homelab agent PRs created in-window):**
  - 9 specs change-requests on 8 of 64 specs-reviewed PRs: #4237, #4341, #4372, #4382, #4397, #4399, #4422 ×2, #4436. Code change-requests: 6.
  - Classes cited: R10 ×8, R2 ×2, R4 ×1, R7 ×1.
  - One repeated key: `cell#RETRO-CELL-PATH` on #4372 (12-11 23:17Z) and #4399 (12-12 07:46Z), consecutive `cell.md` legs. r15 had 13 repeated keys.
  - #4422 drew its round-3 R10 (`INTAKE-PIPELINE-WAIT`, 12-12 20:35Z) on text unchanged since the round-1 head `10cfefdd`. Round 2 touched only the STATE table (code reviewer at a8eacab9: "the only change is … 3 lines"). Pass-1 regenerated candidates (`r3.12`) rather than carrying them forward.
  - Specs-first: 0 of 64. 11 code approvals were dismissed by specs-driven pushes (13 more on operator PRs).
- **Mechanism:**
  - R10: the intake bullet "Read every row the body touches, without its description" is applied by the body author, and the description leak escapes it (#4395's own diagnosis of #4372).
  - #4422: the specs reviewer's pass 1 is resampled per head, so a new blocking item can appear on an unchanged row of the same PR.
- **Process change:** none new. Attach #4422, #4237 and #4382 as evidence to #4395, and keep r15 F3 carried. A candidate for #4395's seat (no new filing): the specs reviewer adjudicates all pass-1 candidates at the first head and carries them forward, instead of resampling at each head.
- **Expected saving:** rail 3 only. About 3–5 fix rounds a week (about 13–20 min each) and about 11 code re-reviews, which is cents. No rail-1 claim.

**F5 — Tests written by the worker race under CI's parallel run; this is the only ci-red class in the ledger.**
- **Evidence:**
  - #4319 → PR #4373, 12-12. "Attempt 2 of the same check is red again, on DIFFERENT rows … this diff's own fixture race" (00:40Z). The reviewer's CHANGES_REQUESTED followed: "a2685619 silenced the wrong writer" (00:54Z). That is 2 extra rounds.
  - #4484 → PR #4489, 12-13. "sentinel in test_switch.py is xdist-order-dependent" (ci-red round, 19:55Z). The reviewer's CHANGES_REQUESTED followed on the `pytest.skip` workaround (20:08Z). That is 2 extra rounds.
  - These are the ledger's 2 of 2 `ci-red` rows.
- **Mechanism:** the worker proves its tests in a single serial order. CI collects and runs in parallel (`xdist` / "started ∥ above"), so order and shared-fixture races surface only in CI. The first fix then tends to mask the race rather than remove it.
- **Process change:** the fix recipe's prove step runs touched test files twice under the CI's parallel mode before PR open. The recipe text is **not in the brief's excerpts**; the seat names the clause at master.
- **Expected saving:** rail 3. About 4 rounds this week (2 ci-red rides plus 2 change-request rounds, about 13–20 min each, plus re-reviews), cents amortized. No rail-1 claim.

## Proposed process changes (table: change | artifact | expected saving | confidence)
| change | artifact | expected saving | confidence |
|---|---|---|---|
| Checkpoint adoption never sets `agent/queued` on a child marked "not dispatched by the loop"; add a replay fixture for it | README state-machine row `agent/queued` ("Set by" cell) | rail 1: €6–16/week in-sitting cleanup; rail 3: 2 Sonnet rides (about 82 min, about 12M tokens) per collision pair | high (mechanism directly observed) |
| Master-merge onto a `goal/**` head allowed when the only conflict is in an island index or worlds page and the resolution is posted and verified | README bullet "Your writes are labels, comments and merge-state via `gh`" | rail 1: about 3 operator touches/week (€6–16 in-sitting, up to about €60 if lone); about 50 h DIRTY latency | medium (the operator may want goal heads seat-only by policy) |
| Coordinator sets `agent/blocked` when its ruling on an armed bump ends "Needed from a human" (extend #4362) | README state-machine row `agent/blocked` ("Set by") | rail 1: one €20–30 lone security summons avoided; rail 3: about 5 stamp passes + 3 CI runs/week | medium |
| No new change; attach R10 evidence (#4422, #4237, #4382) to #4395 and keep r15 F3 carried | (existing #4395 / r15 F3) | rail 3: about 3–5 fix rounds/week | medium |
| Prove touched tests twice under CI's parallel mode before PR open | worker fix recipe (not excerpted; to be named at master) | rail 3: about 4 rounds/week | low-medium |

## Task granularity (per deep-dive task: chunked-right / should-have-been-one / fan-out — evidence)
- **#3448** (scan rule-labelled tests umbrella) — **chunked-right.**
  - The in-window legs #4483 and #4484 were cut "files disjoint".
  - #4484's 2 extra rounds (xdist sentinel, then the skip workaround) were in-chunk test work. 0 rounds went on cross-chunk friction.
- **#4465** (Goal: gateway HA, 12 children) — **fan-out was right; ownership was the friction, not size.**
  - 2 duplicate builds (F1).
  - 3 of the week's 10 merge-conflict labels hit this goal base (#4491, #4498, #4499). #4491 needed 5 merge commits as parallel siblings landed.
  - The rework was integration and ownership, not in-chunk defects. One larger-model task would have serialized 10 independent store/HA slices for no gain.
- **#4470** — **chunked-right.** Seat-built; the coordinator correctly declined the loop dispatch at 20:08Z. Its only friction was goal-base churn: operator merge commits on #4491.
- **#4365** — **chunked-right (GOOD run).**
  - 1 round; both reviewers approved first pass; PR #4419 open→merge in 19 min (12-12 19:39→19:58Z).
  - Cross-chunk cost: its master merge made Goal #4409's assembly #4441 DIRTY on the same index, which cost the 19.4 h stall and an operator merge (F2).
- **#3890** (dispatch-track umbrella) — **chunked-right.**
  - Leg #4377 → PR #4382: 2 extra rounds, both in-chunk spec findings.
  - Its 16.6 h stall was cross-chunk: index conflicts with sibling legs (F2), costing 0 rounds but one operator touch.
- **openrouter-operator#111** — **N/A (single dependency bump).** It needs a human-owned route, not re-chunking (F3).
- **#4319** — **chunked-right.**
  - The wait on its sibling #4318 (gateway island) went through `blocked-on` with 0 rounds burned.
  - Its 2 extra rounds were an in-chunk fixture race (F5).
  - Open→merge was 17.3 h, mostly the codeowner wait for `agents/**` (approval 01:34 → operator 17:12Z), which is by design.
- **#4024** (launch evidence umbrella) — **chunked-right.** In-window legs #4390/#4396 and #4448 landed in 1 round each (not among the multi-round ledger rows).

## Wins to codify (or "none observed")
- **One-round convergence on reviewer-literal directives.** All 9 in-window specs change-requests on agent PRs, and the code change-requests on #4454, #4325, #4373 and #4489, were cleared by a single fix round.
  - Each time, the ARBITRATE directive quoted the reviewer's `Satisfied by` verbatim, limited the edit ("Edit ONLY `<file>`"), and numbered the steps with an explicit commit/prove step.
  - Fix rounds landed 12–25 min after the change-request (#4422: 20:16→20:33Z and 20:35→20:53Z; #4399: 07:46→07:59Z).
  - Codify in the §arbitrate play: "a fix directive quotes `Satisfied by` verbatim, names the only file(s) touched, numbers its steps, and ends in commit + `git show --stat HEAD`."
- **Exact-text intake bodies.** #4365 (old block → new block, one-file `Touches`) went 1 round, first approval, 19 min.
- **Bot-precomputed conflict resolutions** (#4322, #4441) were applied by the operator "exactly as the … comment says". The procedure works; only the actor is wrong (F2).

## Platform KPIs (bucket-A count · trend · proposed next gate)
**Bucket-A ≥ 4 distinct platform-logic events.** This is a trail-derived lower bound; the responder ledger was not read.
1. **12-13 17:34Z** — goal-checkpoint adoption put `agent/queued` on 9 seat-built children of #4465 (F1).
2. **12-13 20:17Z / 20:46Z / 23:03Z** — coordinator item judgment dispatched 3 of them against the body directive. It is the same prompt-level miss, counted once.
3. **12-09 → 12-13** — the automerge stamp approved a red, human-escalated PR (openrouter-operator#111) on every Renovate rebase, 5 times (F3). One class, counted once.
4. **12-07 19:12–21:03Z** — ci-retry spent 3 of 3 on `startup_failure` re-fired by its own `labeled` event, on a red already ruled non-environmental (openrouter-operator#111).

**Not counted:**
- #4382's 16.6 h with no visible merge-conflict unit: the mechanism is unverified.
- The 59 issues where the homelab#1106 belt reconciled `agent/done` because merged-closeout C6 "was skipped". That is near-universal for master merges this window and costs only bookkeeping latency. Worth a look, but not a failure event.

**Trend:** r11 5–6 → r12 ≥8 → r13 ≥9 → r14 ≥8 → r15 ≥5 → **r16 ≥4**. This is the second consecutive fall, so there is no sustained non-fall to trigger the ADR-103 AgentStack-CR revisit. However, 3 of the 4 events this week are new classes on new paths (checkpoint adoption, ADR-170 stamp), so the gates are not keeping up with new surfaces.

**Proposed next gate:** a replay fixture for **checkpoint adoption on seat-built children**. Given a Goal whose child body carries "not dispatched by the loop", the checkpoint's `adopted` disposition must write no `agent/queued`, and the scan must emit no dispatch unit for it. This is the highest-recurrence unguarded class this week: 9 mislabels and 3 misfires in one event.

## Predecessor score (deployment evidence and opportunities, or "insufficient evidence")
- **r15 F2** (⚖ on the page row): **deployed** as #4384 ("intake rules: a judgment stands on the page text"), merged 12-12 05:27Z. The bullet is now in `islands/intake/rules/intake.md`.
  - Post-deploy opportunities: 14 non-mechanical specs-reviewed agent PRs → 4 with a specs change-request (#4397, #4399, #4422, #4436).
  - Pre-deploy in-window: 29 → 4. So there is **no fall in rate**.
  - The exact class recurred once: #4436's R2 on three rows that a `⚖` prose choice decides (12-12 21:57Z). There were 2 R2s pre-deploy (one on #4341, plus operator PRs).
  - Verdict: **insufficient evidence of effect**, with one same-class escape.
- **r15 F1** (read prior `Verdict:` lines per key): no deployment found. Repeated keys fell from 13 to 1 (`RETRO-CELL-PATH`), which is confounded by fewer specs change-requests overall and smaller legs. **Insufficient evidence** to attribute.
- **r15 F3 / r14 F5 / r13 F3** (specs at the first head): **not deployed.** It recurred on 64 of 64 PRs, with 11 code approvals dismissed.
- **r15 F4 / #4110** (environmental pre-open refusal is a strike): still `agent/blocked`. No in-window opportunity (no such exit in the ledger). **Insufficient evidence.**
- **r15 F5** (post-launch digest): no filing found by search. Not scored.

## Evidence confidence (what you could NOT verify and why)
TOOL_GAP: gh run view --log-failed / gh api actions/jobs/<id>/logs — the log fetch from results-receiver.actions.githubusercontent.com failed, which I needed to quote openrouter-operator#111's current guard message. The failing step name and `gh pr diff` stood in for it.

- **Access:** `RETRO_GH_TOKEN` was present. homelab and openrouter-operator were reachable and drilled. The other 10 stack repos were not drilled because no deep-dive trail lives there.
- **Ledger:** row and population counters disagree (see Coverage), and 44 of 66 rows are unserialized.
  - Tier calibration can't be assessed: no `budget_tier` field in any serialized row, and cost is untracked.
  - Model failure classes can't be split: one model (`claude/sonnet`) did every first touch.
- **#4382:** why no merge-conflict unit was dispatched between 01:44Z and 18:21Z is unknown. Scan logs are not reachable from here.
- **F1:** whether the operator wanted #4474 loop-built is unverified. Its PR #4505 merged with both approvals.
- **Bucket-A:** a lower bound from GitHub trails only. The responder ledger and `s3://agent-transcripts/` were not read, so model-level loops inside sessions are unobserved.
- **Prices:** API-equivalent prices were not computed. Token counts are quoted from the ride stats instead.
- **PR enumeration:** limited to homelab PRs created 12-07..12-13 (220). Reviews on PRs created before the window but reviewed inside it are not included in the specs rates.
- **Artifacts:** README.md is cited from the brief's excerpt. `islands/intake/rules/intake.md` was read at master. The worker fix recipe (F5) was not excerpted and is not named.

BEGIN-RETRO-FINDINGS
```retro-findings-json
{"schema_version":1,"findings":[{"mechanism":"checkpoint-adoption-queues-seat-built-children","surface":"goal-checkpoint adoption / agent/queued label","summary":"Goal #4465's checkpoint adoption put agent/queued on 9 children whose bodies say 'not dispatched by the loop' (2026-12-13 17:34Z); the coordinator dispatched 3, and 2 collided with operator PRs (#4498 still open and orphaned, #4501 closed as a duplicate). Change: the README agent/queued 'Set by' cell excludes checkpoint adoption on seat-built children, plus a replay fixture.","evidence":["https://github.com/teststuffstash/homelab/issues/4465","https://github.com/teststuffstash/homelab/issues/4472","https://github.com/teststuffstash/homelab/issues/4473","https://github.com/teststuffstash/homelab/issues/4470","https://github.com/teststuffstash/homelab/pull/4498","https://github.com/teststuffstash/homelab/pull/4501"],"related_work":[]},{"mechanism":"index-file-conflict-waits-for-seat-merge","surface":"islands/*/specs/README.md and islands/*/specs/worlds/README.md on goal/** heads","summary":"Conflicts confined to island index/worlds pages left 3 agent PRs DIRTY for 13.8-19.4h until an operator hand-merged, twice after the bot had posted a verified resolution. Change: the README merge-state bullet allows a master-merge onto a goal/** head for index-only conflicts with a posted, verified resolution.","evidence":["https://github.com/teststuffstash/homelab/pull/4322","https://github.com/teststuffstash/homelab/pull/4441","https://github.com/teststuffstash/homelab/pull/4382","https://github.com/teststuffstash/homelab/pull/4241"],"related_work":[]},{"mechanism":"human-escalated-armed-bump-not-gated","surface":"automerge stamp / ci-retry on armed Renovate PRs","summary":"openrouter-operator#111 (filelock CVE bump) has been red on deps-pin-guard since a 2026-11-05 'Needed from a human' ruling, yet drew 5 stamp approvals and 3 ci-retries in-window and was never resurfaced. Change: the coordinator sets agent/blocked when its ruling on an armed bump ends 'Needed from a human'.","evidence":["https://github.com/teststuffstash/openrouter-operator/pull/111"],"related_work":["https://github.com/teststuffstash/homelab/issues/4362","https://github.com/teststuffstash/homelab/issues/3870","https://github.com/teststuffstash/homelab/issues/2152"]},{"mechanism":"specs-r10-description-only-condition","surface":"islands/intake/rules/intake.md / specs reviewer pass 1","summary":"R10 (a condition only the row description states) is 8 of 12 specs change-request keys on agent PRs; #4422 drew a second R10 at round 3 on a row unchanged since round 1 because pass 1 resamples per head. No new change: add evidence to #4395; the specs-first serialization (r15 F3) persists on 64 of 64 PRs.","evidence":["https://github.com/teststuffstash/homelab/pull/4422","https://github.com/teststuffstash/homelab/pull/4237","https://github.com/teststuffstash/homelab/pull/4382","https://github.com/teststuffstash/homelab/pull/4372"],"related_work":["https://github.com/teststuffstash/homelab/issues/4395"]},{"mechanism":"worker-tests-race-under-ci-parallelism","surface":"worker fix recipe prove step","summary":"Both ledger ci-red rows are worker-written tests that raced under CI's parallel run (#4373 fixture race, #4489 xdist-order sentinel), each costing a ci-red round plus a change-request round for a masking fix. Change: the recipe's prove step runs touched test files twice under CI's parallel mode before PR open.","evidence":["https://github.com/teststuffstash/homelab/pull/4373","https://github.com/teststuffstash/homelab/pull/4489"],"related_work":[]}]}
```
END-RETRO-FINDINGS
