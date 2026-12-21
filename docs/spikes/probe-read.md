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

`precision = REAL ∧ NEW ∧ ¬BY-DESIGN / clusters`. Prior expectation (operator): about the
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

## What would settle it

- **Build the machine reader** (a `probe` intake source beside `dig`, the role doc's 🌱 issue filing)
  when ≥ 3 full reads show precision and a `CAUSE` share above the responder's report-only rate,
  and the fed items' outcomes show intake can decide them without the seat.
- **Reshape the brief** from the `FALSE` / `BY-DESIGN` rows each read (one `.agents/probe.md` PR per read).
- **Retire the probe** if full reads keep finding only `TRACKED` or `COVERED` subjects — the
  belts already see what it sees.
