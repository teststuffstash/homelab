# platform loop retro r17 — opus (Claude Opus 5.5)

## Coverage (window, bundle identity, completeness, late corrections)
- **Window:** `2026-12-14T00:00:00Z` → `2026-12-21T00:00:00Z` (until is exclusive).
- **Bundle:** `bundle_id a328d2c2be1d…98e6`, `run_id r17`, `series platform`, `storage_key platform/runs/20261221T000000Z`.
  - `source_revision 26a05a04`, collected until `2026-12-21T04:30:11Z`, prepared `05:00:09Z`.
  - `scope_source` "live claims over committed mirror". 12 repos in scope.
- **Population (whole window):**
  - 320 tasks and 4,279 events.
  - 86 failure events, 0 infra failures, 20 superseded cancellations.
  - 78 `agent-dispatch` events and 68 worker-stat records (45,525 s of worker duration).
  - Measured worker cost: 0 records.
- **Completeness:**
  - 22 of 320 tasks were selected, each capped at 8 events. The serialized bundle is capped at 60 kB.
  - Ledger: 57 rows / 74 round entries were emitted. Only 23 rows are serialized, so 34 are unseen. Rates below use the `population` counters, not the serialized rows.
- **Late arrivals:** 3,877 in total, 20 serialized. All 20 are dated 2026-08-30 → 09-03:
  - cross-references on sleep-iac#80 and homelab#1224;
  - oracle-fleet#357's original open, labels and "closed unridden" event of 09-03.
  - These are corrections to the Aug/Sep periods only. They add nothing to r17 totals.
- **Ledger fields:** `reviewer_rounds`, `wall_time_s`, `retry_storms` and `$0.00` cost are treated as unreliable per FU-058. Rounds below are counted from trails, and every cost in this window is untracked.
  - **New blind spot, found this run:** the emitter marks review-driven fix rounds as `ci-failed/ci-red`. homelab#4572's rounds 2–4 say `ci=false`, yet PR #4581 has no red check, only one superseded cancellation at `c3292f0d`. That is 3 of the population's 5 `ci-red` entries.
- **Standing stalls (in-window idle):**
  - By design: Goal #4465 (546k s, post-launch); seat-reserved intake parks #4540, #4560, #4514 (~497–500k s each).
  - Anomaly: oracle-fleet#357 (535k s), which is OPEN while labelled `agent/done`.
  - Parks: oracle-fleet#1195 (514k s, F3); #4668 (225k s, F2, launcher-blocked).
  - Latch: #4642, 78 h in `agent/error` (F1).

## Summary (≤5 lines)
- **Bucket-A ≥6** (r16 ≥4): the first rise after two falls. Four of the six events come from one new surface, the codex/gpt-6.1-terra rail. It went 0 clean out of 5 rides, and both of its first touches failed; claude/sonnet first touches failed on 1 of 49.
- **Biggest operator-time leak:** a repeat-strike `agent/error` latch has no un-latch path. #4642 sat 74.5 h after its root cause #4657 closed. #4668's fleet-fault latch, which carries the marker, freed itself in 1 min.
- **#4110 recurred:** oracle-fleet#1195 spent 3 rides on an environmental kata e2e red that was recorded as a deliberate stop, then parked (open since 12-15).
- **Specs rework is flat:** 11 of 80 agent PRs drew a specs change-request, 0 of 79 were specs-first, and 11 code approvals were dismissed; R10 is 8 of 14 rule tags.
- **No r16 change deployed.** One single-event coordinator miss: a fix-round carrier was sent to a branch workers cannot push (#4674).

## Findings (ranked, ≤6)

**F1 — A repeat-strike `agent/error` latch never un-latches, even after its filed cause closes.**
- **Evidence:**
  - homelab#4642 struck twice with `AGENT_STRIKE model=codex/gpt-6.1-terra error_class=timeout`, at 2026-12-17T11:55:22Z and 17:31:10Z. Both were 4 h hangs.
  - At 17:34:18Z the coordinator applied `agent/error`, posted AGENT_ERROR ("repeat strike … Filed #4657") and wrote no `fleet-fault cause=` marker.
  - #4657 closed at 21:27:28Z via #4666 ("codex worker rides read stdin from /dev/null").
  - #4642 is untouched since: still `agent-fix,agent/error`, last updated 17:34:26Z. That is 74.5 h of stall inside the window after the fix. It is Goal #4638's behaviour child (GW-SESSIONS-RETRY); #4643 is also blocked and the Goal is open.
  - Contrast: #4668's fleet-fault AGENT_ERROR (12-18T06:03:04Z) carries `<!-- fleet-fault cause=teststuffstash/homelab#4672 prs=4668,4669 -->`. The scan un-latched it at 09:30:54Z, 72 s after #4672 closed (09:29:42Z).
- **Mechanism (falsifiable):** the README's FLEET-FAULT UN-LATCH (homelab#1539) keys only on the marker. The STRIKE-channel repeat-strike path files an issue but writes the AGENT_ERROR comment without the marker, so the latch counts as "human-applied … stay human-first".
  - Test: every repeat-strike AGENT_ERROR comment lacks `fleet-fault cause=`, and none was ever un-latched by the scan.
- **Process change:** in the README invariant ("a second strike with the identical `(model, error_class)` pair … routes to the `agent/error` STRIKE-channel path (label + one `AGENT_ERROR:` comment + the one filed issue)"), add: "the AGENT_ERROR comment carries `<!-- fleet-fault cause=<owner/repo>#<filed issue> prs=<n> -->`, so FLEET-FAULT UN-LATCH frees it when the filed issue closes".
- **Expected saving:**
  - Rail 1: one out-of-sitting summons per repeat-strike latch, about €20–30. One this week and still pending.
  - Latency: about 74 h on a Goal child.
  - Rail 3: none.

**F2 — A new harness arm (codex) entered strike-swap and admission rotation unproven, and production issues found its ride-contract defects one by one.**
- **Evidence:**
  - Ledger `first_touch_by_model`: codex/gpt-6.1-terra failed on 2 of 2 tasks, claude/sonnet on 1 of 49.
  - Trail strikes:
    - #4642: 2 × timeout (stdin hang). Fixed by #4666 on 12-17.
    - #4668 (12-18T00:41Z) and #4669 (05:52Z): 2 × `error_class=unknown` (`pr-open` missing from PATH under a login shell). Fixed by #4676 on 12-18 09:28Z.
  - Then a fleet fault (#4672) and phantom `agent/in-progress` clears on #4668 at 01:02Z and 02:02Z.
  - #4668's re-ride, still named "round 1, re-ride after strike", reused `agent-homelab-issue-4668-r1-context`. The ConfigMap collided and argv refused the 139,362-byte bundle (09:37:22Z). #4712 is open and #4668 is blocked since.
  - #4674's codex ride ended `no-op`/AGENT_INFEASIBLE in 2 min.
  - Load moved onto codex because the gateway reported "anthropic rail-window closed (retry_after≈43h)" (#4668, 12-18T02:36:59Z). This happened right after the codex rail widened on 12-17: #4658 (3 slots), #4660/#4664 (reviewer arm), #4665 (coordinator arm).
- **Mechanism:** a strike swaps to any admitted cell. Nothing requires that cell to have completed a ride through `pr-open`. The replay fixture `harness-run-cmd/codex-mcp` checks only the command text (per #4669's Touches), not stdin, PATH or push behaviour.
  - Test: every codex strike this week happened before that cell's first successful `pr-open`.
- **Process change:** in the README invariant "infra failures are **strikes** that swap the model instead of consuming a round", add: "a swap target is a cell with at least one completed `pr-open` ride on record; a cell with none takes its first ride on a label-inert canary issue, never a queued one".
  - Separately, the re-ride ConfigMap reuse is #4712's scope (already filed; link it, don't refile).
- **Expected saving:**
  - Rail 1: the in-sitting strip/re-queue touches on #4668 and #4672 (about €3–8 each), plus F1's latch on #4642. The defect fixes themselves (#4666, #4676) would still be needed.
  - Rail 3: about 9 h of hung or struck pod time (2 × 4 h timeouts plus 2 short strikes). Cash-amortized ≈ $0 marginal; API-equivalent not computed.
- **Confidence:** medium. A canary would have caught 2 of the 4 defects (stdin, PATH), not the ConfigMap reuse or the push allowlist.

**F3 — A built branch refused only by the environmental e2e pre-open leg is still recorded as a deliberate stop (#4110 recurrence, 3rd retro).**
- **Evidence:** oracle-fleet#1195, all on sonnet and all resuming `fix/issue-1195-search-time-budget`:
  - r1: 12-14T20:12 → 22:38Z;
  - r2: 23:07 → 12-15T00:00Z;
  - r3: 00:03 → 00:34Z.
  - Each round posted `AGENT_REPORT: deliberate stop` (ledger `blocked-deliberate/worker-stop-report` ×3). Each was the same artifact (head `c2ef561`, python legs green), refused by `pr-open`'s in-pod kata e2e leg: `ImageVolumeMountFailed`, guest `vdb` ext4 "Buffer I/O error", a different deployment each time.
  - The coordinator parked it at 01:06:48Z ("not re-dispatching a 4th ride"). It has been `agent/blocked` since, with 514k s standing stall.
  - Two phantom `agent/in-progress` clears (12-14T23:02Z, 12-15T01:01Z) followed the stops.
  - #4110 (r14 F3 / r15 F4) has been open and `blocked-on: human` since 12-05 ("nothing can classify 'environment' at that point today").
- **Mechanism:** the stop is a worker report, not a strike, so neither the model swap nor the STRIKE/fleet-fault rule fires. Only per-item LLM judgment ends the loop, at round 4.
- **Process change:** none new. Attach #1195 to #4110 and answer its open question in the README invariant: "an AGENT_REPORT whose branch is built and whose only refusal is a pre-open e2e leg posts `AGENT_STRIKE: error_class=<leg>`". It then reaches the repeat-strike route, and with F1 it un-latches when the fix lands.
- **Expected saving:**
  - Rail 1: one lone park summons (about €20–30, still pending at observation).
  - Rail 3: 2 sonnet rides (about 1 h 20 min).

**F4 — Specs rework: serialization and R10 persist with a flat rate (carries r14/r15 `specs-review-serialized-after-code-approval` and r16 F4 / #4395).**
- **Evidence (80 agent-lane PRs merged 12-14..12-20 in homelab and oracle-fleet):**
  - 11 PRs drew 13 specs CHANGES_REQUESTED: #4511, #4526, #4529, #4581 ×2, #4584, #4618, #4634, #4648, #4650, #4655, oracle-fleet#1191 ×2. r16 had 8 of 64.
  - Rule tags: R10 ×8, R2 ×4, R4 ×1, R1 ×1.
  - 0 of 79 dual-reviewed PRs were specs-first. 11 code approvals were dismissed by specs-driven pushes.
  - Specs CR → final approval took a median of 37 min, 8.1 h summed.
  - oracle-fleet#1191 drew a second specs CR at the unchanged head `a80d6be` (12-14T18:02Z), a wasted pass.
  - 58 of 80 PRs (73%) got first-pass approval from both reviewers.
- **Mechanism:** unchanged from r14–r16. It is rejected not by a new hypothesis but by non-deployment.
- **Process change:** none new. Attach this week's evidence to #4395 and the carried serialization finding.
- **Expected saving:** rail 3 only. About 11 fix rounds plus 11 code re-reviews a week, which is cents. No rail-1 claim.

**F5 — The coordinator dispatches a fix-round carrier onto a branch the worker cannot push.**
- **Evidence:**
  - homelab#4674, "fix round carrier: PR #4673 island-rules digest review corrections", was dispatched 12-18T07:04:48Z on codex.
  - At 07:06:50Z it posted `AGENT_INFEASIBLE: island-rules/2026-12-17 push access … limited to pushing fix/-prefixed branches`.
  - The coordinator ruled the round a no-op on #4673 at 07:47Z. The operator pushed the three corrections by hand at 09:06Z, and #4673 needed a re-review before merging at 09:10Z.
- **Mechanism:** the arbitrate play picks a carrier without reading the worker push allowlist (`fix/` only) against the PR head ref.
  - Test: every AGENT_INFEASIBLE citing push access has a non-`fix/` head.
- **Process change:** in the README `agent/arbitrate` row ("the reflex escalates the PR to the coordinator's tie-break (scan `arbitrate` unit; §arbitrate play)"), add: "a fix round is dispatched only on a `fix/`-prefixed head; otherwise the ruling is posted for the branch owner and the item set `agent/blocked`".
- **Expected saving:** rail 1 trims one in-sitting item (about €3–8; batched with #4672 that morning); rail 3 one ride.
- **Confidence:** low-medium (single event).

## Proposed process changes (table: change | artifact | expected saving | confidence)
| change | artifact | expected saving | confidence |
|---|---|---|---|
| Repeat-strike AGENT_ERROR carries `<!-- fleet-fault cause=<filed issue> prs=… -->` so the #1539 un-latch frees it | README invariant "second strike with the identical `(model, error_class)` pair … STRIKE-channel path" + FLEET-FAULT UN-LATCH clause | rail 1: one €20–30 lone summons per latch (1 this week, pending); about 74 h Goal-child latency | high (direct contrast #4642 vs #4668) |
| A strike swap or admission targets only a cell with a completed `pr-open` ride; a new cell's first ride goes to a label-inert canary | README invariant "infra failures are **strikes** that swap the model" | rail 1: 2 in-sitting touches (€3–8 each) plus F1's latch; rail 3: about 9 h hung or struck pod time (≈ $0 amortized) | medium |
| Built branch + only an e2e pre-open refusal → `AGENT_STRIKE: error_class=<leg>` (answers #4110's open question; no new filing) | README invariant (infra failures are strikes) + STRIKE-channel row | rail 1: one €20–30 park per occurrence (1 pending); rail 3: 2 sonnet rides (about 80 min) | medium-high (3rd recurrence) |
| No new change; attach evidence to #4395 and the carried serialization finding | (existing #4395 / r14–r15 finding) | rail 3: about 11 fix rounds + 11 re-reviews a week, cents | medium |
| Fix round only on a `fix/`-prefixed head; otherwise post the ruling and set `agent/blocked` | README `agent/arbitrate` row (§arbitrate play) | rail 1: €3–8 in-sitting; rail 3: 1 ride | low-medium |

## Task granularity (per deep-dive task: chunked-right / should-have-been-one / fan-out — evidence)
1. **homelab#4465 (Goal gateway HA): chunked-right fan-out, with 2 integration legs.**
   - 11 of 12 descendants were closed by 12-14T15:25Z.
   - The assembly PR #4525 drew one cross-chunk code CR (07:37Z: "the Store's own Postgres connection has none of the vanished-peer timeouts its two sibling connections carry") and three specs CRs on GW-CODEX-HEADROOM. These needed extra legs #4526 (R10 GW-STORE plus a code CR) and #4529 (R10 GW-WIRE-RECORD).
   - Post-assembly sprouts: #4545 (2 rounds) and #4540 (seat-parked).
   - Cross-chunk friction cost about 2 legs of a 12-child build.
2. **oracle-fleet#357 → PR #1191: chunked-right, single task.**
   - 3 rounds, all in-chunk: a code CR for the readiness guard's row and test (17:02Z), then specs R10 twice (17:28Z, and 18:02Z at the same head).
   - A bigger model would not have avoided the R10 legend miss.
   - Anomaly: the issue was reopened at 19:22:24Z by the closeout and is OPEN while labelled `agent/done`.
3. **homelab#4204: should-have-been-one (inventory first).**
   - The first fix covered "only 5 coordinator templates + the AgentStack composition". The seat reopened it on 12-14T17:19Z after a by-device read.
   - Completion needed #4546 (14 unguarded files plus a lint and replay suite) and #4547.
   - Operator lane, with no worker rounds in the window.
4. **homelab#4475 (switch-over): chunked-right, seat-built** (PR #4532, closed 12-14T15:18Z). No loop rounds.
5. **homelab#3448 (scan island tracker): chunked-right serial slicing; fan-out impossible.**
   - Legs share `scan-decision.md`. The legs #4510 (2 rounds), #4633 (2), #4636 (1), #4647 (1), #4653 (1, on xiaomi/mimo-v2.6-flash) and #4668 (blocked by the launcher, F2) each landed in 15–90 min PRs.
   - The repeated friction is specs R2/R4 on SCAN-CLAUSE-PR (#4511, #4650, #4634), the same section re-adjudicated per leg. It costs about 1 round per 3 legs, not a reason to merge them.
6. **oracle-fleet#1191:** see 2.
7. **homelab#4571 (Goal observability): chunked-right, with mild should-have-been-one for its "decide rows" children.**
   - 5 of 6 were closed by 12-15T09:52Z. #4572 took 4 rounds (specs R10 ×2 plus a code CR) and #4573 took 2 (specs R1), both on overlapping spec pages.
   - #4581's reviewer notes sibling goal-branch content (#4584) merging into the PR.
   - One spec-decision task across both pages might have saved 1–2 rounds. The evidence is thin.
8. **homelab#4547: not a loop task** (operator lane, seat-reviewed round 2 APPROVE at 19:21Z). It had 2 post-approval `ci` failures (19:28Z, 19:35Z) before merging at 19:41Z.

## Wins to codify (or "none observed")
- **Exact-slice scan legs land in one round on cheap models.**
  - #4636 → PR #4637: 1 round, both reviewers approved first pass, 16 min open→merge, +228/−20.
  - #4606 → #4607: 17 min.
  - #4653 → #4656: first-pass approval on xiaomi/mimo-v2.6-flash.
  - The body pattern: quote the page's own "Not built, no row (🚧 WIP → #3448)" line, give the exact CLI and `report …` output lines, and state "the recorded world `pr-board` already holds every read and the write … so no recording is needed".
  - Codify in intake bodies: name the recorded world that already covers the slice.
- **The marker-keyed fleet-fault un-latch works**: #4668 was freed 72 s after #4672 closed. That is the model for F1.
- **The STRIKE-channel repeat-strike gate fired correctly** on #4642: no third 4 h ride, and #4657 was filed and fixed the same evening.

## Platform KPIs (bucket-A count · trend · proposed next gate)
**Bucket-A ≥ 6 distinct platform-logic events.** This is a lower bound from trails only; the responder ledger was not read.
1. **12-14T22:38Z → 12-15T01:06Z:** an environmental pre-open refusal was recorded as a deliberate stop ×3 on oracle-fleet#1195 (F3; known class, #4110).
2. **12-17T11:55Z / 17:31Z:** the codex worker arm hung on stdin until the 4 h timeout (#4642 → #4657, fixed by #4666).
3. **12-17T17:34Z:** a repeat-strike latch was written without the un-latch marker, so #4642 stays latched after its fix (F1).
4. **12-18T00:41Z / 05:52Z:** the codex arm's login shell dropped `pr-open` from PATH (#4668, #4669 → fleet fault #4672, fixed by #4676).
5. **12-18T07:04Z:** a fix-round carrier was dispatched to a non-`fix/` branch (#4674, F5).
6. **12-18T09:37Z:** a strike re-ride reused the `r1` context ConfigMap, and argv refused the 139 kB bundle (#4668 → #4712, open).

**Not counted:**
- 39 of 53 `agent/done` closes in homelab were reconciled only by the homelab#1106 belt (median 2.4 min after close), with no C6 merged-closeout. That matches r16's judgment: bookkeeping latency plus an unverified acceptance read, not a demonstrated failure.
- 4 phantom `agent/in-progress` clears after strike/stop exits; the belt worked.
- The ledger `ci-red` mislabel (an emitter defect, see Coverage).

**Trend:** r12 ≥8 → r13 ≥9 → r14 ≥8 → r15 ≥5 → r16 ≥4 → **r17 ≥6**.
- This is the first rise after two falls, so it is not yet the sustained non-fall that triggers the ADR-103 AgentStack-CR revisit.
- 4 of the 6 events sit on one new surface (codex arm rollout, 12-17). As in r16, the gates are not keeping up with new surfaces.

**Proposed next gate:** a per-harness-arm ride-contract replay fixture, extending `agents/replay/fixtures/harness-run-cmd/*` beyond command text. For each arm (claude, codex, …), the spawned command shell must:
- read stdin from `/dev/null`;
- resolve `pr-open` on PATH;
- push only `fix/` refs.

This covers events 2, 4 and 5's class: this week's highest-recurrence unguarded class (3 of 6).

## Predecessor score (deployment evidence and opportunities, or "insufficient evidence")
- **r16 F1 (checkpoint adoption queues seat-built children):** no deployment found by title search of 12-14..12-20 merges. Opportunity: Goal #4638 adoption on 12-17, but its children #4639–#4643 are not seat-built and were queued by `homelab-intake[bot]`, correctly. No recurrence, no test. **Insufficient evidence.**
- **r16 F2 (index-file conflicts on goal heads):** no deployment found. There was 1 `merge-conflict` agent PR in the window: #4498, the r16-F1 orphan, closed. No recurrence opportunity. **Insufficient evidence.**
- **r16 F3 (armed, human-ruled bump → `agent/blocked`; extends #4362):** **not deployed** (#4362 is open). openrouter-operator#111 is still open and armed (`automerge,dependencies,security`) and drew 2 more stamp reviews (12-15T09:30Z dismissed, 12-18T03:40Z approved). **The defect persists.**
- **r16 F4 (#4395, R10):** #4395 is open. The specs CR rate is flat (13.8% vs 12.5%) and R10 share is flat (8 of 14 vs 8 of 12). **Not deployed; no change.**
- **r16 F5 (prove tests under CI parallelism):** no deployment found. Opportunities: 3 of 5 ledger `ci-red` entries are mislabelled review rounds (#4572), and the 1 real red (oracle-fleet#1191 at `0c19f4db`/`17fa364a`, step `ci`) could not be classified (logs blocked). **Insufficient evidence.**
- **r14 F3 / r15 F4 (#4110):** **not deployed** and recurred (F3, oracle-fleet#1195).

## Evidence confidence (what you could NOT verify and why)
TOOL_GAP: gh api repos/<repo>/actions/jobs/<id>/logs — the redirect to productionresultssa4.blob.core.windows.net failed, and I needed the log to classify oracle-fleet#1191's real `ci` failures (the r16 F5 race class or not).

- **Access:** `RETRO_GH_TOKEN` was present. homelab, oracle-fleet and openrouter-operator were drilled. No deep-dive trail lives in the other stack repos, so they were not read.
- **Ledger:** 34 of 57 rows are unserialized, and all cost is untracked ($0.00), so tier calibration and dollar rails can't be scored. Model failure classes rest on the `first_touch_by_model` counters plus trails.
- **Codex canary claim (F2):** whether a canary would have caught each defect is inferred from the defect types, not replayed.
- **C6 skip:** no live-acceptance item was shown to be missed on the 39 belt-only closes.
- **oracle-fleet#357:** why it is OPEN while labelled `agent/done` after the closeout reopen is not explained by the visible comment excerpt.
- **PR enumeration:** merged 12-14..12-20 only, agents App author or `fix/` head (80 PRs). Reviews on unmerged PRs are excluded.
- **Prices and transcripts:** API-equivalent prices were not computed (no meter access). `s3://agent-transcripts/` was not read, so loops inside sessions are unobserved.
- **Bucket-A** is a lower bound.

BEGIN-RETRO-FINDINGS
```retro-findings-json
{"schema_version":1,"findings":[{"mechanism":"repeat-strike-latch-lacks-unlatch-marker","surface":"agents/coordinator/README.md invariants (STRIKE-channel repeat strike) + FLEET-FAULT UN-LATCH","summary":"#4642's repeat-strike AGENT_ERROR (2026-12-17T17:34Z) carries no fleet-fault cause marker, so it stayed latched 74.5h after its filed cause #4657 closed, while #4668's marker-bearing fleet-fault latch un-latched 72s after #4672 closed. Change: the repeat-strike AGENT_ERROR comment carries <!-- fleet-fault cause=<filed issue> prs=... --> so the #1539 un-latch frees it.","evidence":["https://github.com/teststuffstash/homelab/issues/4642","https://github.com/teststuffstash/homelab/issues/4657","https://github.com/teststuffstash/homelab/issues/4668","https://github.com/teststuffstash/homelab/issues/4672"],"related_work":["https://github.com/teststuffstash/homelab/pull/4666"]},{"mechanism":"unproven-harness-cell-admitted-as-strike-swap-target","surface":"agents/coordinator/README.md invariants (infra failures are strikes that swap the model)","summary":"The codex/gpt-6.1-terra arm went 0 clean out of 5+ rides (first touch failed on 2 of 2): stdin hang (#4642 x2), pr-open off PATH (#4668, #4669, fleet fault #4672), r1 ConfigMap reuse (#4712), and a carrier no-op (#4674). The rides arrived while the anthropic window was closed. Change: a strike swap or admission targets only a cell with a completed pr-open ride; a new cell's first ride goes to a label-inert canary.","evidence":["https://github.com/teststuffstash/homelab/issues/4642","https://github.com/teststuffstash/homelab/issues/4668","https://github.com/teststuffstash/homelab/issues/4669","https://github.com/teststuffstash/homelab/issues/4672"],"related_work":["https://github.com/teststuffstash/homelab/issues/4712","https://github.com/teststuffstash/homelab/pull/4676","https://github.com/teststuffstash/homelab/pull/4666","https://github.com/teststuffstash/homelab/pull/4658"]},{"mechanism":"built-branch-env-preopen-refusal-classified-deliberate-stop","surface":"agents/coordinator/README.md invariants (infra failures are strikes) + STRIKE-channel row","summary":"Recurrence: oracle-fleet#1195 spent 3 sonnet rides (2026-12-14T20:12Z to 12-15T00:34Z) on the same built branch, each refused only by the in-pod kata e2e leg (ImageVolumeMountFailed, vdb I/O errors), all recorded blocked-deliberate, then parked for a human (514k s standing stall). Extend #4110: such a report posts AGENT_STRIKE error_class=<leg>.","evidence":["https://github.com/teststuffstash/oracle-fleet/issues/1195"],"related_work":["https://github.com/teststuffstash/homelab/issues/4110"]},{"mechanism":"specs-review-serialized-after-code-approval","surface":"review reflex dispatch (ADR-155 specs gate)","summary":"r17 window: 0 of 79 dual-reviewed agent PRs were specs-first; 11 of 80 drew 13 specs CHANGES_REQUESTED (R10 x8), dismissing 11 code approvals and adding a median 37 min (8.1h total) per PR; oracle-fleet#1191 drew a second specs CR at an unchanged head. No new change: carry, with evidence attached to #4395.","evidence":["https://github.com/teststuffstash/homelab/pull/4581","https://github.com/teststuffstash/homelab/pull/4618","https://github.com/teststuffstash/oracle-fleet/pull/1191","https://github.com/teststuffstash/homelab/pull/4526","https://github.com/teststuffstash/homelab/pull/4655"],"related_work":["https://github.com/teststuffstash/homelab/issues/4395"]},{"mechanism":"fix-round-carrier-on-unpushable-branch","surface":"agents/coordinator/README.md agent/arbitrate row (§arbitrate play)","summary":"#4674, a fix-round carrier for PR #4673's island-rules/2026-12-17 head, ended AGENT_INFEASIBLE in 2 min (workers push only fix/ refs), and the operator pushed the corrections by hand. Change: a fix round is dispatched only on a fix/-prefixed head; otherwise the ruling is posted for the branch owner and the item set agent/blocked.","evidence":["https://github.com/teststuffstash/homelab/issues/4674","https://github.com/teststuffstash/homelab/pull/4673"],"related_work":[]}]}
```
END-RETRO-FINDINGS
