# Spike: is the contract probe's output worth a machine reader?

**Question.** The platform contract probe (FU-102, [`agents/roles.md`](../agents/roles.md) §prober;
brief [`.agents/probe.md`](../../.agents/probe.md)) writes a belt-gap report every 6 h to
`s3://agent-transcripts/platform/probe/` and has no reader. Before one is built (deferred to the
islands rewrite, operator 2026-12-21), the seat reads it by hand
([`/probe-read`](../../.claude/skills/probe-read/SKILL.md)) and records here **how often a finding
is real, new and actionable**, and **how close the report's text is to the fix it needs** —
several findings look like missing pieces (no detector, no owner), not bugs.

## Scoring (the skill's step 3–4 vocabulary)

| axis | values |
|---|---|
| verdict | `REAL` · `CLEARED` · `FALSE` · `UNVERIFIED` |
| known | `COVERED <alert>` · `TRACKED <id>` · `NEW` |
| shape | `BUG` · `MISSING-PIECE` · `BY-DESIGN` |
| input vs solution | `CAUSE` · `SYMPTOM` · `WRONG-CAUSE` |

`precision = REAL ∧ NEW ∧ ¬BY-DESIGN / clusters`. **The per-cluster rows live in
[`finding-verdicts.jsonl`](finding-verdicts.jsonl)** (one JSON object per cluster: `lane`, `read`,
`date`, `subject`, `verdict`, `known`, `shape`, `input`, `ref`) — the Responder dashboard's
precision and right-cause tiles read it within the hour of a merge. Read 0's tables below were copied
there once (2026-12-22); from Read 1 a read's block here keeps the narrative and the counts, the rows
go to the JSONL only. Prior expectation (operator): about the
responder's report-only hit rate ([`responder-week-audit.md`](responder-week-audit.md)), i.e. low.

## Ledger

### Read 0 — 2026-12-21, partial (second jail)

from: 20261210T004905Z · to: 20261221T064350Z

Runs: 38 report folders; 35 with a summary block, 3 CLI-noise only (no report), 1 Failed workflow
(12-19 18:41Z, 7 s). Rail: the gateway walked `roles.prober` openrouter-first →
`xiaomi/mimo-v2.6-flash`; moved to the responder's rails the same day. Verified live with
Prometheus at ~07:40Z; NOT classified for shape/input, NOT routed, NOT fed — the baseline only.

| cluster (subject) | runs seen | verdict | known |
|---|---|---|---|
| `agent_board` push dead — circles-agents 27.6 d, sleep-agents 5.3 d (oracle/platform fresh) | most | REAL | NEW |
| `agent_run_total` `increase[24h]` = 0 while runs happen | many | REAL | NEW |
| `agent_scan_phase_start_timestamp` ~6.4 h stale in circles/sleep/oracle | most | REAL (value) — BY-DESIGN not ruled out | NEW |
| `agent_tool_usage` pushed once (12-20), 34 h silent | 1 | REAL | NEW |
| oracle `retro-session` pushgroup 125 d stale | many | REAL | TRACKED #3166 |
| 5 938 pushgroups > 24 h old | several | REAL | TRACKED FU-182 |
| `responder_budget` silent 9.8 d | many | CLEARED (pushed again 12-21 ~07:00Z) | — |
| failed workflows unalerted (`AgentLoopWorkflowsFailing` ≥ 3/h/ns unreachable) | many | UNVERIFIED | — |
| `AgentQueueStalled` unreachable (needs open PRs = 0) | 1 | UNVERIFIED | — |
| `github_pull_request_codeowner_park` 0 series | 1 | UNVERIFIED | — |
| SA `agentstack-loop` holds `delete` — "report-only by construction" false | 1 | UNVERIFIED | — |
| janitor child died on a provider 400 (`deepseek-v4-flash` not in the Go catalog) | 2 | UNVERIFIED | — |
| un-reaped terminal / orphan pods in `platform-agents` | many | UNVERIFIED | — |
| PROBE-FAIL: `list cronworkflows` Forbidden for `agentstack-loop` | most | brief/RBAC gap | — |

Partial precision (verified clusters only): 4 REAL ∧ NEW of 7 verified.

#### Read 0 dry run — 2026-12-21 (second jail; operator: "dry run first, track the 4 into how far they would go")

The four `REAL ∧ NEW` rows above were classified, routed and given to island intake in
`mode: dry-run` (nothing written to GitHub). Separately, one ground-truth dig per finding read the code, specs, Loki
and Prometheus; the sittings never saw the digs.

| finding | seat read | sitting (island) | ground truth (dig) | shape | input | the loop would produce |
|---|---|---|---|---|---|---|
| `agent_board` dead in circles/sleep | REAL, routed scan | Goal + 2 children: the `signals` member PUTs an empty group on a no-row pass (spec rows + test, machine-merge), then the old scan's empty-accumulator guard goes (`agents/**`, codeowner) | same cause: no-row passes skip the push (SCAN-SIGNAL-CLASS `no-rows`), so stale rows live forever (circles `pr-148` "riding" 26 d after merge) | BUG | WRONG-CAUSE (reported a dead emitter) | the right fix; the body misses the dig's risk (a pass whose GitHub read fails also has no rows → wipes the board, resets `AgentAttentionStanding`'s clock) |
| `agent_run_total` flat | REAL, routed launch | `file` → agent-loop (brief check 5); launch owns nothing | per-ride gauge `1`, one group per ride (agent-runtime `agent-finalize`) — `increase()` is 0 by construction; rides recorded (18 groups / 24 h) | BY-DESIGN | WRONG-CAUSE | a brief edit only |
| `agent_scan_phase_start_timestamp` stale | REAL, routed scan | `file` → agent-loop (brief check 4); the marker moves only on a dispatch | same: SCAN-SIGNAL-PHASE pushes around dispatches; quiet stacks, no queued work; the "~2 h contract" was born in the brief (`d394a86e1`) | BY-DESIGN | WRONG-CAUSE | a brief edit only |
| `agent_tool_usage` pushed once | stopped at the seat read: the CronWorkflow is weekly (`0 2 * * 0`) | — | — | BY-DESIGN | WRONG-CAUSE | nothing |

**Actionable among the fed `REAL ∧ NEW`: 1 of 4** (ledger precision, over Read 0's 14 clusters: 1 of 14, the other ten unclassified); **0 of 4** named the cause the fix needed. Three of four are the
brief's own premises (a cadence it assumed, a counter it misread, a contract it invented) — the
brief, not the model, is the first thing to fix. The sittings matched the digs on all three they
decided: intake is a better filter than the probe is a detector. One finding was found next to the
four, not by the probe: the model-drift belt matches `model=~"(haiku|sonnet|opus)"` while homelab rides
push `claude/<alias>` since ~2026-10-23, so it has not seen a homelab ride for two months (REAL, NEW — filed as #4766, below).

#### Read 0 rerun — the fixed brief (#4754), run once from the seat

The brief fixed for the three premises above, run as a sonnet seat subagent (the prober's tier
after #4748), reads only, the jail's kubeconfig in place of the pod's SA. Five findings, verified
the same hour:

| finding | verdict | known | shape | input |
|---|---|---|---|---|
| `coordinate-sleep` tick Failed, "`AgentLoopWorkflowsFailing` covers agent-coordinator only" | REAL (one tick); the coverage claim FALSE — the rule matches `.*-agents`, at ≥ 3/h | — | BY-DESIGN (one failure is under the belt's threshold) | WRONG-CAUSE |
| "no probe run since the 42 h-old failure" | FALSE — three later runs Succeeded | — | — | — |
| oracle janitor pod Error 7 h | REAL — `API Error: 400 Model deepseek-v4-flash isn't included in OpenCode Go` (the seat read the log; the probe did not) | NEW | BUG (a retired model pinned) | SYMPTOM |
| circles `agent_board` "27.7 h" old | REAL, but 27.7 **days**; the no-rows skip still not found | NEW (read 0's bug) | BUG | WRONG-CAUSE |
| two `garage_meta_rotation` groups 103 d / 85 d | REAL — dead pods' groups | TRACKED FU-182 | — | CAUSE |

The three premises did not recur (no scan-phase, `agent_run_total` or weekly-job findings). But the
emitter rule did not take on the one finding it was written for, and the run invented two
coverage/absence claims it never queried. Actionable and new: 2 of 5 (the janitor model pin,
read 0's `agent_board`). Brief fix → fewer false shapes, not yet better causes.

#### Read 0 filed — island intake, `mode: apply` (operator: "file them, lets see what happens")

The three REAL ∧ NEW bugs went to island intake as `text:` inputs. The seat ran each queue's
review lenses and repair pass.

| finding | sitting | outcome | review | where it stands |
|---|---|---|---|---|
| `agent_board` stale rows | scan | split: #4767 (the island member's `board --reads-ok`, an empty `PUT` only when every read succeeded) `queue`; #4768 (the old scan computes a per-pass all-reads-ok fact) `file` to agent-loop, blockedBy #4767 | rows: CHANGES_REQUESTED (1 blocking); unit: APPROVED (4 advisory) → 8 changed, 1 declined | #4767 queued; #4768 waits for agent-loop's scheduled sitting |
| janitor's retired Go model | agent-loop | #4765 `seat` (c): the latch's `--pick-rail` Go rung is a rail ruling; options A/B/C, D/E excluded by standing rulings | not reviewed (seat) | waits for the operator |
| model-drift belt misses `claude/` | agent-loop | #4766 `queue`; fail-before/pass-after promtool proven in scratch | unit: APPROVED (1 advisory, declined: this ledger links it) | queued |

What intake added beyond the reports: the scan sitting replaced the dry run's Goal. Its second
child would have edited old-member logic, which the islands' switch-over rule forbids. It also
turned the dig's failed-read risk into an opt-in flag. One process gap surfaced: the sitting put its new
rows under Acceptance, not `## Spec changes`, so the rows lens's mask keyed nothing, and a scheduled
run would have skipped its masked pass.

**The rides (same day):**
- #4766 → #4773 (worker), the body's acceptance verbatim. Queued to merged in ~25 min (14:54Z).
  Live check: both drift recordings healthy with the `claude/` matcher; the requested side
  now counts 7 homelab rides in 2 h (none before); both recordings empty, as the body predicted
  (served = requested).
- #4767 → #4775 (worker): `board --reads-ok`, spec rows and tests, as decided. One CI red was a
  runner-side `EIO` on the shared `arc-uv-cache` RWX lock file (volume healthy, the only one in the
  last 12 failed runs); one re-run, merged. Not active live until #4768 passes the flag.

**Read 0 in one line:** the probe's input was weak (3 of 4 brief premises, 0 of 4 causes right);
the verify step, intake and review turned one real finding plus one found beside a false one
into two merged fixes in hours. The value sits downstream of the probe, which is why the reader
stays a seat read until the brief fix (#4754) shows better causes over full reads.

## What would settle it

- **Build the machine reader** (a `probe` intake source beside `dig`, the role doc's 🌱 issue filing)
  when ≥ 3 full reads show precision and a `CAUSE` share above the responder's report-only rate,
  and the fed items' outcomes show intake can decide them without the seat.
- **Reshape the brief** from the `FALSE` / `BY-DESIGN` rows each read (one `.agents/probe.md` PR per read).
- **Retire the probe** if full reads keep finding only `TRACKED` or `COVERED` subjects — the
  belts already see what it sees.
