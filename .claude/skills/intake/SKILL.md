---
name: intake
description: >
  The seat's admission pass — nothing that needs no operator input may sit waiting for it. Fans
  island intake out over every island: one sitting subagent per island (islands/intake/rules/intake.md rules +
  docs/intake/<island>.md facts) over every undecided issue and every tracker item whose next step is
  mechanical, so each leaves in exactly one loop-readable state (queued / Goal tree / closed with
  evidence / standing / `blocked-on: human` naming the ONE missing fact). Use on "/intake",
  "queue what can be queued", "clean up the open issues", "what is waiting on me", "admission
  pass", or as the middle stage of a cleanup (board-sweep → intake → fu-sweep → docs-cleanup).
---

# intake — admission without the operator in the path

> **Glance first**: [`../GAPS.md`](../GAPS.md) §intake — unpromoted sightings apply until closed
> (contract: [`../README.md`](../README.md)).

**The invariant this skill owns:** the operator's queue holds only items that need the operator,
each as ONE line naming the missing fact — an entry of the brief's step-3 closed list (a mint, a
window, a pending ruling, a verdict). Everything else leaves the pass queued, closed with
evidence, or `standing`. The human gate stays where it
was designed — the PR read, the Goal's verdict, and the assembly read where its paths are owned (ADR-110), breaker #1 on Goals — and moves off
the pile.

No new mechanism: [island intake](../../../docs/glossary.md) is the sitting
([`islands/intake/rules/intake.md`](../../../islands/intake/rules/intake.md) — outcomes, procedure, hard limits), its
selector is [`intake-select.sh --island`](../../../islands/intake/scripts/intake-select.sh), each island's
facts are in [`docs/intake/`](../../../docs/intake/). This skill fans the sitting out across the
islands and feeds it the inputs the selector cannot see. Design + evidence:
[`docs/spikes/island-intake.md`](../../../docs/spikes/island-intake.md) (FU-320).

## Hard rules

- **Sittings decide, the seat dispatches.** The seat never decides an item from its own context — it
  would need every island's read set at once, the corpus problem islands exist to remove. One
  subagent per island; split an island over ~12 inputs into parts (each part gets its own ≤ 3
  `queue` cap).
- **Scope = the platform claim's repos** (seat triage scope). A stack repo's pile belongs to its
  stack loop/jail — report its counts, never decide it.
- **Operator-filed is decidable by age (ADR-163).** The brief's §Hard limits lets a sitting close
  or rewrite an old, stale operator-login issue on the evidence and edit a recent one lightly (a
  would-be close there is `seat`). Any OTHER
  human's issue is never closed, folded or rewritten — one operator line.
- **A loop-component design is `seat`, never `queue`** (the design-agents stop-and-ask trigger;
  [`docs/intake/agent-loop.md`](../../../docs/intake/agent-loop.md)).
- **Subagents write nothing into `/workspace/homelab`** — downloads, bodies and reports go to the
  scratchpad, under per-dispatch names (a shared `pr-body.md` put one PR's body on another,
  2026-10-31).

## The pass

1. **Board truth** — run [`board-sweep`](../board-sweep/SKILL.md) (or reuse today's report). Its
   do-nows on bot-filed items (superseded digests, empty post-launch buckets of validated Goals,
   latches whose cause has reset) are the seat's to execute now, each with an evidence comment.
2. **Select per island** — `bash islands/intake/scripts/intake-select.sh --island <i> --json` for every
   island `island_members` knows (exit 2 = a failed probe, never "nothing to do"). The
   board-sweep's ISLAND column is the positive control: an island issue the selector misses
   either carries a lifecycle label / an `intake:` outcome, or the table has a hole — fix the table
   by PR, never hand-decide around it. Bot-filed issues no island claims are the agent-loop
   sitting's attribution inputs (`kind: attribution`; it names their island and `split`s), so the
   report's `none` list holds only HUMAN-filed unclaimed issues. No scheduled sitting selects
   those, so they are the seat's: add each to the agent-loop sitting (step 4) as a `kind: attribution`
   input, which names its island or decides it within §Hard limits (another human's issue: `seat`). Two sightings of one shape = a new island row.
3. **Add the text inputs** — tracker items whose **Next:** is mechanical (decided, bounded; no
   window, mint, ruling or measurement) become `text:` inputs (`source: FU-NNN`) of their island's
   sitting, which `file`s and decides them; the seat then points the FU line at the issue (the
   tracker's single writer). Meta-state bullets of the same shape likewise.
4. **Dispatch** — one `mode: apply` sitting per island/part, in parallel, background. The dispatch
   prompt carries only: read `agents/jail-subagent-card.md`, then `islands/intake/rules/intake.md` in full, then
   `docs/intake/<island>.md` (in place of §Island facts — every island, the gateway included, has
   one); the inputs; the board-sweep report path as a DRAFT to re-verify, never to replay; the
   report path (scratchpad, island-named). A seat subagent writes under the operator's login (the
   jail token); the scheduled sitting writes as island intake's own App `homelab-intake` (#3682).
   **A seat-dispatched sitting has no launcher, so the seat runs its §Review and repair**: when the
   sitting returns its `## Review units`, one fresh subagent per lens line, then the repair pass as
   a SendMessage to the same sitting agent (the three-step shape in
   [island-drive](../island-drive/SKILL.md) §Sittings; sighted 2026-11-29 on homelab#3296, where the
   sitting stopped with the body written and no label).
   An island's pile alone, with no text inputs, is the scheduled run's — submit it by hand as
   `argo -n agent-coordinator submit --from cronworkflow/island-intake -p island=<i>`
   ([`islands/intake/README.md`](../../../islands/intake/README.md) §Schedule).
5. **Collect** — each report (table + bodies + **Facts I lacked**). `deferred (cap)` inputs go to
   one more sitting. A lacked fact that recurs across sittings is a facts-file edit (PR); a rule
   gap is a GAPS entry here.
6. **Report** — to the operator only: the `seat` outcomes grouped by the ONE ruling that unblocks
   them (one ruling often clears several), the Goal verdicts owed, the close candidates on other
   humans' and on recent operator-login issues. Counts for the rest. A TICK-LOG entry (condition → command) is the next pass's
   watermark.

## Pipeline

[`board-sweep`](../board-sweep/SKILL.md) → **intake** → [`fu-sweep`](../fu-sweep/SKILL.md) (the
non-mechanical remainder) → [`docs-cleanup`](../docs-cleanup/SKILL.md). The docs comb fans out by
island the same way: one fact-check subagent per island's owning docs, each in its own clone with
its own PR; the tracker/ADR corrections they find come back to the seat.

## Graduation

The daily [`island-intake`](../../../agents/coordinator/island-intake-argo.yaml) CronWorkflow
(05:00Z) holds a sitting for every island `intake-select.sh --list-islands` prints — each with a
selector row and a facts file, the claim-declared stack islands included (homelab#3579) — on the
dig source AND its issue pile, waits included (`intake-select.sh --source pile`: undecided issues +
`agent/blocked` / `intake: seat` items re-read once their wait is days old), as `homelab-intake`.
So this skill no longer hand-runs any island's pile; a sitting here is for text inputs and for a
pass the operator asks for, and its reports stay evidence (days from filing to `agent/queued`;
`seat` outcomes the operator answers with "decidable from the island's text").
