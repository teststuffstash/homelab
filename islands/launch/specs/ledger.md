---
id: IF-LEDGER
use-cases: [UC-1]
schema: ledger.schema.json
---
# The spend ledger — what a goal's descendants have cost

*What has this issue's work already cost?* A ride pushes its tokens to the Pushgateway when it ends, and its cost when it was billed one; a ride whose push never arrives has left nothing there. The goal's gate ([LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget)) sums what that ledger holds; this page says how it is read.

## Interface — the machine half

| requirement | schema path | answer |
|---|---|---|
| [LAUNCH-PREFLIGHT-LEDGER](#launch-preflight-ledger) | `request`, `metrics`, `entry` | an entry per asked issue the ledger holds, or a read that fails |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-PREFLIGHT-LEDGER](#launch-preflight-ledger) | the read | 🚧 WIP → #3861 (its rows are cases in `islands/launch/tests/ledger/`, passing locally against `islands/launch/src/launch/ledger_read.py` over a stand-in server; nothing published; no pre-flight that runs live calls it) |

### LAUNCH-PREFLIGHT-LEDGER

The ledger is read once per dispatch: one `GET <address>/metrics`, where the address is `AGENT_PUSHGATEWAY_URL`, by default `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091` (unverified — no row: the default, and that one request is made). ⚖ A variable that is set and empty takes the default, as the old launcher's reader has it. Not taken: no address, as the [report](switch-over.md#launch-switch-report) reads it — an empty value there turns a report off, and here it would put every goal on caps. An answer that takes more than 30 s is a read that fails (unverified — no row waits). The read is given the issues it is asked about, each `<owner>/<repo>#<n>`, and answers an entry for each of them the ledger holds.

A line belongs to an issue when its `project` label is the issue's repo name and its `issue` label is the issue's number in decimal digits. The label names no owner, and every repo that rides is `teststuffstash`'s. The issue's **spend** is the sum of its `agent_run_cost_usd` lines, over every round, role, model and exit status. An issue with no such line and with a line of `agent_run_tokens_in` or `agent_run_turns` rode on a **subscription**: its entry has spend $0. ⚖ An issue that has both is an entry with the spend its cost lines give, and is no subscription entry. Not taken: a mark for the subscription round too — the gate charges a settled ride its spend either way.

⚖ **An answer that holds no line of an issue is an answer.** The ledger then has no entry for it, and the gate says what a child without one is charged. Not taken: an answer with no ride at all read as a failed read, as the old launcher takes it — the Pushgateway was emptied, and the gate charges each ridden child its cap in both cases, but on a failed read it charges a cap for each child that never rode as well. The sum of an emptied ledger is the lower one, and that is the choice: the Pushgateway did answer, and an unridden child has spent nothing.

⚖ **A cost that is no amount fails the read.** A line of `agent_run_cost_usd` for an asked issue whose value is not a finite number of 0 or more (a negative and an infinite value: unverified — no row) makes the whole read fail, and the gate charges caps. Not taken: the line left out or read as 0, the old launcher's answer — a spend nobody could read would then count as none.

Any other status than 200, and a call that gets no answer, is a read that fails.

> **External:** MUST — [Prometheus text exposition format](https://prometheus.io/docs/instrumenting/exposition_formats/#text-based-format): a sample line is a metric name, its labels in braces in any order, and a value; `NaN` is a value.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### What the ledger answers

Legend: `lines` = the sample lines of the answer that tell the row, joined by `; `, each as `<metric> <repo> <issue> r<round> = <value>`, where `cost`, `tokens` and `turns` are `agent_run_cost_usd`, `agent_run_tokens_in` and `agent_run_turns` (every other label is as a worker's ride has it); a metric written out in full is that metric; `(none)` = the answer holds no sample line; `status <n>` = the answer's status, 200 where the cell names none; `nothing listens at the address` = the call gets no answer. `asked` = the issues asked about, `teststuffstash/` left out. `entries?` = the entries, joined by `; `, each `<issue> $<spend>`, with ` (subscription)` for a subscription entry (`none` = the read answers and holds none of them; `the read fails`).

| description | world | lines | asked | entries? |
|---|---|---|---|---|
| one priced ride | launcher-vars | cost homelab 1002 r2 = 0.018 | homelab#1002 | homelab#1002 $0.018 |
| the rounds of an issue are summed | launcher-vars | cost homelab 1007 r1 = 0.0244; cost homelab 1007 r2 = 0.0085 | homelab#1007 | homelab#1007 $0.0329 |
| a ride on a subscription | launcher-vars | tokens homelab 1001 r1 = 183420; turns homelab 1001 r1 = 30 | homelab#1001 | homelab#1001 $0 (subscription) |
| turns alone are a ride | launcher-vars | turns homelab 1001 r1 = 30 | homelab#1001 | homelab#1001 $0 (subscription) |
| a priced round and a subscription round ⚖ | launcher-vars | cost homelab 1001 r1 = 1.5; tokens homelab 1001 r1 = 900; tokens homelab 1001 r2 = 183420 | homelab#1001 | homelab#1001 $1.5 |
| one number in two repos | launcher-vars | cost agent-runtime 85 r1 = 1.5; cost homelab 85 r1 = 2 | agent-runtime#85, homelab#85 | agent-runtime#85 $1.5; homelab#85 $2 |
| only what is asked is answered | launcher-vars | cost homelab 1002 r1 = 0.018; cost homelab 1004 r1 = 0.0381 | homelab#1002 | homelab#1002 $0.018 |
| an issue label that only starts with the number | launcher-vars | cost homelab 10022 r1 = 4; cost homelab adhoc-1002 r1 = 4 | homelab#1002 | none |
| a metric whose name only starts the same | launcher-vars | `agent_run_cost_usd_total` homelab 1002 r1 = 4 | homelab#1002 | none |
| an answer with no ride in it ⚖ | launcher-vars | (none) | homelab#1002 | none |
| a cost that is no amount ⚖ | launcher-vars | cost homelab 1002 r1 = 0.018; cost homelab 1002 r2 = NaN | homelab#1002 | the read fails |
| an answer that is no 200 | launcher-vars | (none), status 503 | homelab#1002 | the read fails |
| no answer | launcher-vars | nothing listens at the address | homelab#1002 | the read fails |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PREFLIGHT-LEDGER.md"

</details>
