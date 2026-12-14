# platform loop retro r16 — goose

## Coverage (window, bundle identity, completeness, late corrections)

- **Window:** `[2026-12-07T00:00:00Z, 2026-12-14T00:00:00Z)`; collected through `2026-12-14T04:30:10Z`, prepared `2026-12-14T05:00:09Z`.
- **Bundle:** `0841a5d915c6881669aecf7977eaf2b546e654e0b31093a75e0a0bc6b1756f4b`; source revision `42df9e8452dee2746d067f24e86b8405ab2c42a1`; run `r16`, scope `live claims over committed mirror`.
- Whole-window activity covers **451 tasks / 6,416 events**, including 185 failure events and 142 superseded cancellations. The emitted ledger separately covers **66 completed tasks / 79 rounds**: 77 clean and two CI-failed. Only **22 ledger rows** and 21 activity tasks were serialized, with at most eight events per task; serialized-row rates are therefore not fleet estimates.
- I drilled ranks 1–8 across homelab and openrouter-operator, including linked children, reviews, checks and duplicates. GOOD-run contrast: [#4365 / PR #4419](https://github.com/teststuffstash/homelab/pull/4419), one round and first-pass dual approval.
- **Late corrections:** 2,944 late arrivals, only 20 serialized. Examples include sleep-iac#80 events dated August 30 and oracle-fleet#866 events dated October 15. They correct their original periods and are excluded from r16 activity totals.

## Summary (≤5 lines)
- The strongest new waste is ownership admission: two seat-owned gateway children were also built by the loop, consuming 4,905 subscription-worker seconds before duplicate guards acted.
- Two CI arbitrations prescribed patches before proving the failing writer or preserved test invariant; both required rejection and another round.
- Carried review serialization remains rampant: 20/20 review-bearing serialized PRs ran specs after standing code approval; eight had blocking specs rework and nine dismissed code verdicts.
- Comparable bucket-A core is **≥13 versus r15’s ≥5**: non-fall, so the ADR-103 label-state reconsideration trigger needs operator review.
- Chunking was generally sound; first-pass wins came from pinned-SHA prototypes, exact edits and executable acceptance.

## Findings (ranked, ≤6)

### F1 — Seat-owned Goal children are auto-queued before ownership or duplicate-PR admission runs

**Evidence.** On December 13, [#4473](https://github.com/teststuffstash/homelab/issues/4473) and [#4472](https://github.com/teststuffstash/homelab/issues/4472) both explicitly said “Built by a seat subagent (not dispatched by the loop: no `agent/queued`)”, yet the loop dispatched each:

- #4473 produced duplicate bot [PR #4498](https://github.com/teststuffstash/homelab/pull/4498): **66 turns, 305,220 uncached + 6,357,989 cached input, 49,045 output tokens, 2,293 s**. CI then went red, and the FU-042 guard refused round 2 with `blocked-on: human` because operator PR #4494 already existed ([refusal](https://github.com/teststuffstash/homelab/pull/4498#issuecomment-7680388437)).
- #4472 produced duplicate bot [PR #4501](https://github.com/teststuffstash/homelab/pull/4501): **60 turns, 572,191 uncached + 5,407,430 cached input, 47,434 output tokens, 2,612 s**. Its fix round was refused and the PR closed in favor of seat PR #4499 ([closeout](https://github.com/teststuffstash/homelab/pull/4501#issuecomment-7680969475)).
- The same stray queue was caught before dispatch on [#4470](https://github.com/teststuffstash/homelab/issues/4470#issuecomment-7679479371), proving the ownership text was available to the admission path.

Combined observed duplicate draw: **877,411 uncached + 11,765,419 cached input, 96,479 output tokens and 4,905 active worker seconds**.

**Mechanism.** Goal adoption treats `agent-fix` children as loop-buildable and restores `agent/queued` without honoring the existing seat-build directive. FU-042 detects duplicate PRs only after the first unwanted worker/PR, so it bounds repair rather than preventing duplication.

**Process change.** Add to the excerpted `README.md` state-machine `agent/queued` row:

> Before adoption restores this label or dispatch acts on it, read the child’s ownership directive. The exact “Built by a seat subagent (not dispatched by the loop: no `agent/queued`)” shape is not dispatchable: leave/remove `agent/queued`; an existing open PR for that child must be resolved before any build dispatch.

**Expected saving.** The two observed initial duplicate rounds and their token/second totals are the upper bound. One explicit duplicate-PR human-disposition item is rail 1: **€3–8 if handled in an existing sitting**; no out-of-sitting summons was proven. Rail 2 is none. Rail 3 cash-amortized price is monthly fee × unavailable binding-window share, marginal ≈$0 under headroom; API-equivalent dollars are unknown without the exact Sonnet list/version, not zero. Confidence: **high mechanism / medium counterfactual**.

**Related work.** The late duplicate guard is existing [#4238](https://github.com/teststuffstash/homelab/issues/4238); this proposal moves ownership admission earlier rather than refiling that guard.

### F2 — CI-red arbitration prescribes symptom suppression before proving semantic safety

**Evidence.**

- On December 12, [#4373’s arbitration](https://github.com/teststuffstash/homelab/pull/4373#issuecomment-7640293149) localized SIGPIPE to a session-row `printf` and prescribed silencing it. The [blocking review](https://github.com/teststuffstash/homelab/pull/4373#pullrequestreview-6309074439) found this was the **wrong writer**; round 3 had to fix `gw_auth_header` in both process-substitution bridges.
- On December 13, [#4489’s CI arbitration](https://github.com/teststuffstash/homelab/pull/4489#issuecomment-7679284083) prescribed `pytest.skip` for an empty xdist sentinel. The [reviewer rejected the fail-open guard](https://github.com/teststuffstash/homelab/pull/4489#pullrequestreview-6321928965); [round 3](https://github.com/teststuffstash/homelab/pull/4489#issuecomment-7679494074) restored all three assertions in module-scoped teardown.

The two third rounds consumed **99,087 uncached + 594,231 cached input, 4,090 output tokens and 292 worker seconds**.

**Mechanism.** The `agent/arbitrate` text bounds flip-flop and debounce but does not require a CI-red directive to identify the observed writer/owner and invariant being preserved. A plausible green-making patch can therefore destroy the test’s evidentiary value or silence an unrelated writer.

**Process change.** Append to the excerpted `README.md` `agent/arbitrate` row:

> A prescriptive CI-red fix must name the observed failing writer/owner, the invariant preserved, and the replay proving both. Never replace an assertion with a skip or suppress output merely to green the action stream; without that proof, dispatch diagnosis or a bounded rerun instead.

**Expected saving.** Upper bound: **two rejected patch rounds plus two review cycles**, with the raw draw above. No operator-touch or paid-API saving was observed. Rail 3 cash-amortized price is the unmeasured monthly-window share, marginal ≈$0 under headroom; API-equivalent dollars are unpriced because exact list/version data is absent. Confidence: **medium**.

### Already tracked — not refiled

- **Specs after code approval:** 20/20 review-bearing serialized PRs, eight with blocking specs CH and nine dismissed code verdicts. This extends r15’s existing `specs-review-serialized-after-code-approval` candidate rather than creating a renamed duplicate.
- Intake row-read escapes already have [#4387](https://github.com/teststuffstash/homelab/issues/4387) and [#4395](https://github.com/teststuffstash/homelab/issues/4395); the judgment-mark rule landed through [#4376](https://github.com/teststuffstash/homelab/issues/4376).
- The #4382 CHANGES_REQUESTED × merge-conflict deadlock and armed-major no-actor class already have stopgap [PR #4502](https://github.com/teststuffstash/homelab/pull/4502); it was open and unarmed at observation, so no effectiveness is claimed.
- openrouter-operator#111’s structural lock graph already has the human admin-route ruling in [openrouter-operator#113](https://github.com/teststuffstash/openrouter-operator/issues/113#issuecomment-7069258255). Repeated red CI cannot make that graph pin-only; no worker fix is proposed.

## Proposed process changes (table: change | artifact | expected saving | confidence)

| change | artifact | expected saving | confidence |
|---|---|---|---|
| Honor seat-build ownership before restoring/acting on `agent/queued`; resolve an existing PR before build dispatch | `README.md`, state-machine `agent/queued` row | Upper bound: 2 Sonnet rounds; 877,411 uncached + 11,765,419 cached input, 96,479 output, 4,905 s. Rail 1: €3–8 for one in-sitting duplicate disposition. Rail 2: none. Rail 3: cash-amortized window share unpriced, marginal ≈$0 under headroom; API-equivalent dollars unknown, raw tokens above | High mechanism / medium saving |
| Require named writer/owner, preserved invariant and replay proof before a prescriptive CI-red patch | `README.md`, state-machine `agent/arbitrate` row | Upper bound: 2 Sonnet rounds/review cycles; 99,087 uncached + 594,231 cached input, 4,090 output, 292 s. Rail 1: none evidenced. Rail 2: none. Rail 3: cash-amortized window share unpriced, marginal ≈$0 under headroom; API-equivalent dollars unknown | Medium |
| Carried: request code and specs against the same first head; replay must prove specs does not await standing code approval | Existing r15 `review reflex dispatch (ADR-155 specs gate)` candidate; document the entry condition in `README.md` `agent/review` | Counterfactual cap in this biased sample: 9 dismissed code verdicts/re-review rides; rail 3 only, amortized cents and unpriced API-equivalent. No reliable wall-time saving inferred from overlapping trails | High recurrence / low-medium saving |

## Task granularity (per deep-dive task: chunked-right / should-have-been-one / fan-out — evidence)

| Deep-dive task | Verdict and evidence |
|---|---|
| [#3448](https://github.com/teststuffstash/homelab/issues/3448) | **Fan-out — chunked right.** Sampled slices #4314, #4383, #4388, #4391, #4449, #4488 and #4504 were first-pass dual approvals. Parallel #4483/#4484 had disjoint footprints. #4489’s three rounds were local xdist/assertion rework, not cross-chunk integration. |
| [#4465](https://github.com/teststuffstash/homelab/issues/4465) | **Fan-out.** Twelve Goal descendants separated store, database, shutdown, shared state, outage and migration legs; burn-down reached 9/12 closed by 23:49Z. #4491 absorbed an `app.py` conflict with #4493. The failure was missing seat/loop ownership admission, not excessive decomposition. |
| [#4470](https://github.com/teststuffstash/homelab/issues/4470) | **Chunked-right.** One coherent OAuth/fencing transaction. PR #4491 had six blocking code/spec verdicts and one sibling-base conflict, but these were substantive assurance and integration within one leg; absorbing the whole Goal would enlarge conflict surface. |
| [#4365](https://github.com/teststuffstash/homelab/issues/4365) | **Chunked-right.** One-file mechanical follow-up: one worker round, first-pass code/spec approval, PR open→merge about 19 minutes. Combining it with #4333 would recreate the same-file dependency the seat avoided. |
| [#3890](https://github.com/teststuffstash/homelab/issues/3890) | **Chunked-right.** Entry-point and launcher children #4312/#4320 were first-pass and ~12–13 minutes each; Status sweep #4382 properly waited for production switch-over. Its three rounds were row semantics plus the known scan deadlock, not a case for coupling an 87-row sweep to deployment. |
| [openrouter-operator#111](https://github.com/teststuffstash/openrouter-operator/pull/111) | **Chunked-right as one atomic PR.** Five red heads and repeated automatic approval/dismissal were not worker rounds. The resolved lock graph cannot be split or hand-edited into a false pin-only shape; the needed route is human structural disposition. |
| [#4319](https://github.com/teststuffstash/homelab/issues/4319) | **Chunked-right.** Launcher report production, router consumption and replay contract form one semantic transaction. Three rounds included the wrong-writer correction; splitting producer from consumer would obscure exactly that end-to-end failure. Bot approval→human approval accounted for ~15.6 idle hours. |
| [#4024](https://github.com/teststuffstash/homelab/issues/4024) | **Chunked-right; keep implementation serial.** Ten in-window child PRs generally merged in 12–30 minutes; seven inspected PRs were first-pass. #4241’s extra round was merge synchronization and #4341’s was local judgment-mark prose. Parallel edits would contend on the shared `context.md` index and invalidate successive row reads. |

No deep-dive evidence supports **should-have-been-one**.

## Wins to codify (or "none observed")

- **Prototype the exact edit before dispatch.** #4365’s intake supplied a scratch-tree prototype, exact replacement text, executable acceptance and measured selector counts; PR #4419 used **337 s**, six turns and received first-pass dual approval.
- **Pinned SHA + recorded world + explicit prior-row rulings.** #4024’s serial children repeatedly landed first-pass. Codify this as the shared-page evidence procedure rather than parallelizing edits.
- **Mutation-check the test fixture.** [#4483’s intake](https://github.com/teststuffstash/homelab/issues/4483#issuecomment-7678522653) prototyped five fixes and proved a half-edit produced exactly six failures before first-pass PR #4488.
- **Preserve assertions when repairing order-dependent tests.** The accepted #4489 teardown fixture is the reusable alternative to fail-open skips; the task-specific fix is merged and is not being refiled.

## Platform KPIs (bucket-A count · trend · proposed next gate)

**Bucket-A count:** **≥33 literal occurrences**, comprising **≥13 comparable core events** plus 20 review-serialization occurrences. The core convention matches r15, which reported serialization separately:

1. December 7 Go-rail served-model evidence missing: #4318/#4319.
2. December 7 armed-major CHANGES_REQUESTED had no actor: agent-runtime#198 / #4362.
3. December 8–10 #3890 missed the operator’s six-minute answer until the sitting re-read.
4–5. December 9 #4237 and December 12 #4382 post-edit row re-read failures.
6. December 11 #4306 worker-finish doorbell died with its coordinator session (#4398).
7. December 11 #4341 judgment-mark escape (#4376).
8. December 11 #4372 description-only condition escape (#4395).
9. December 12 #4382 CH × merge-conflict deadlock.
10–11. December 12 #4373 and December 13 #4489 unsafe CI-arbitration directives.
12–13. December 13 #4473/#4498 and #4472/#4501 duplicate seat/loop builds.

The additional **20** are the 20/20 review-bearing serialized PRs whose first specs verdict followed standing code approval; #4498 and #4501 had no returned bot review. The count is a lower bound because the responder ledger and complete event census were unavailable.

**Trend:** comparable core **r15 ≥5 → r16 ≥13**, a non-fall. The literal ≥33 has no like-for-like r15 denominator. This sustained non-fall is the named reason to revisit label-carried loop state/AgentStack CR status under ADR-103; it is not evidence for a platform rewrite.

**Proposed next gate:** a first-head review-reflex replay with a non-mechanical-spec PR. Assert code and specs requests occur in the **same first-head dispatch batch**, specs never waits for `APPROVED`, and a specs-only PR still takes the mechanical path. This is the highest-recurrence unguarded class: 20 occurrences, eight with blocking rework. Seed negative controls from #4382 and #4422.

## Predecessor score (deployment evidence and opportunities, or "insufficient evidence")

- **r15 first-head specs dispatch:** no deployment found; it recurred on 20/20 review-bearing serialized PRs, with eight blocking-specs tasks and nine dismissed code verdicts. This is recurrence evidence, not effectiveness evidence.
- **r15 strike/unchanged-row work:** [#4110](https://github.com/teststuffstash/homelab/issues/4110) and [#4109](https://github.com/teststuffstash/homelab/issues/4109) remain open and blocked. No suitable r16 post-deployment opportunity exists: **insufficient evidence**.
- **Earlier #3958/#4032 intake lineage:** r15 measured an encouraging but confounded 0.51→0.19 specs-CH/PR and 35%→16% PR incidence after [#4035](https://github.com/teststuffstash/homelab/pull/4035) and [#4037](https://github.com/teststuffstash/homelab/pull/4037). R16’s worst-first 22-row sample cannot provide a valid follow-up rate; no regression or continued effectiveness is asserted.
- **#4376 judgment-mark rule:** deployed December 12 after #4341. Later spec reviews exercised different rows and requirements, leaving insufficient matched opportunities for a causal score.

## Evidence confidence (what you could NOT verify and why)

TOOL_GAP: gh run view --log-failed — needed for openrouter-operator#111’s failed-step logs; downloads timed out, so verification used job/step metadata, the current structural diff and preserved #113 guard evidence.

- The responder ledger was not supplied. Only 22/66 ledger rows and 21/451 activity tasks were serialized; bucket-A is therefore a lower bound and no whole-population multi-round or review rate is claimed.
- `reviewer_rounds` was ignored in favor of verdict trails. `wall_time_s` was cross-checked against PR open→merge and includes queue/review idle. `retry_storms` excludes in-session model loops. Zero subscription cost means **untracked**, not free.
- Worker sessions, deployments, legacy statuses and exact token prices were unavailable. There were zero measured worker-cost records; `worker_cost_usd` is null. Savings are observed-draw upper bounds, not billed dollars or verified future effectiveness.
- Model/tier calibration is not defensible: 62/66 first touches were recorded, all Sonnet, and budget tiers/list prices were absent.
- Live GitHub checks established current related-work state, but production effectiveness of merged scan, gateway or island changes was not inferred from merges.

BEGIN-RETRO-FINDINGS
```retro-findings-json
{"schema_version":1,"findings":[{"mechanism":"seat-build-adoption-auto-queues-and-duplicates-work","surface":"README.md state machine agent/queued","summary":"Two Goal children explicitly marked as seat-built were auto-queued and built again by the loop; the existing duplicate-PR preflight acted only after two unwanted worker PRs. Require the ownership/duplicate check before restoring or acting on agent/queued.","evidence":["https://github.com/teststuffstash/homelab/issues/4470#issuecomment-7679479371","https://github.com/teststuffstash/homelab/pull/4498#issuecomment-7680388437","https://github.com/teststuffstash/homelab/pull/4501#issuecomment-7680969475"],"related_work":["https://github.com/teststuffstash/homelab/issues/4238"]},{"mechanism":"ci-arbitration-suppresses-invariant","surface":"README.md state machine agent/arbitrate","summary":"Two CI-red directives prescribed symptom suppression before proving the failing writer or preserved test invariant, causing rejection and another round in each trail. Require a named writer/owner, invariant and replay proof; otherwise dispatch diagnosis or a bounded rerun.","evidence":["https://github.com/teststuffstash/homelab/pull/4373#issuecomment-7640293149","https://github.com/teststuffstash/homelab/pull/4373#pullrequestreview-6309074439","https://github.com/teststuffstash/homelab/pull/4489#issuecomment-7679284083","https://github.com/teststuffstash/homelab/pull/4489#pullrequestreview-6321928965","https://github.com/teststuffstash/homelab/pull/4489#issuecomment-7679494074"],"related_work":[]}]}
```
END-RETRO-FINDINGS
