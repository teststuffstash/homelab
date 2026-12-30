# Jail skills — index + the improvement contract (ADR-105)

The procedures this jail runs as `/<name>`. Each skill is doctrine distilled from paid lessons;
treat a skill edit like a doc edit (routing table, one home per fact).

| Skill | What it is |
|---|---|
| [design](design/SKILL.md) | Full-context mode for design questions (owning doc + link closure) |
| [design-agents](design-agents/SKILL.md) | `/design` for the agent platform — full-corpus read; **operator-typed only** (2026-09-27), the `.claude/hooks/` gate denies self-invocation |
| [board-sweep](board-sweep/SKILL.md) | Sweep the live board: what the loop did, and what escalated unseen |
| [probe-read](probe-read/SKILL.md) | Read the contract probe's reports (no machine reader yet): dedupe, verify live, classify, route to island intake, score in [`spikes/probe-read.md`](../../docs/spikes/probe-read.md) |
| [docs-cleanup](docs-cleanup/SKILL.md) | Fine-comb grooming: sync every doc with tracker truth |
| [intake](intake/SKILL.md) | Admission pass: one island-intake sitting per island, so nothing that needs no operator input waits on the operator |
| [fu-sweep](fu-sweep/SKILL.md) | Triage every open FU and act (pipeline: board-sweep → this → docs-cleanup) |
| [meta-coordinate](meta-coordinate/SKILL.md) | Resume the meta-coordinator role in a fresh session |
| [island-drive](island-drive/SKILL.md) | Drive ONE island's build unattended: feed island intake, watch every item against a deadline (`pipeline.sh`), re-rule the island's own waits, keep a per-wake log; briefs per island beside it ([scan](island-drive/scan.md)) |
| [handoff](handoff/SKILL.md) | Process the stack-jail → mono-jail work queue |
| [maintenance-window](maintenance-window/SKILL.md) | Wrap ANY live change in a [declared window](../../docs/agents/roles.md) + baseline + alert watch — the others run inside it |
| [onboard-metal-node](onboard-metal-node/SKILL.md) | PXE-onboard a bare-metal Talos worker |
| [opnsense-as-code](opnsense-as-code/SKILL.md) | Router changes as code (Unbound/HAProxy/ACME/BGP/DHCP) |
| [tofu-apply](tofu-apply/SKILL.md) | Run tofu correctly (secrets, `-chdir`, plan-first) |
| [skill-retro](skill-retro/SKILL.md) | Batched retro over jail transcripts → the GAPS ledger |
| [seat-review](seat-review/SKILL.md) | The platform reviewer run by hand (a sonnet subagent with the bot's own instructions) on an operator-path change — a red-by-design guarded-file PR or a direct-to-master edit — before the operator admin-merges |
| [codeowner-read](codeowner-read/SKILL.md) | The ADR-110 codeowner read on machine PRs parked under `agents/**`: one Opus reader subagent per family slice ([launcher](codeowner-read/launcher.md), [dig](codeowner-read/dig.md)), a batch of PRs per load; the seat approves the small, escalates the big |
| [second-jail](second-jail/SKILL.md) | A SECONDARY mono jail beside the primary: clone-only, no shared records (a typed wind-down handoff carries them to the primary), PR lane; **operator-typed only** |

## Improvement contract

Skills improve from evidence on the FU tracker's mechanics — never from single-session
conviction (the contracts-emerge-from-patterns rule) and never by self-editing mid-flight:

- **A sighting** (an operator correction to skill-guided work, a step the session improvised,
  wrong-skill routing) becomes one FU-shaped entry in [`GAPS.md`](GAPS.md) — at latest during
  the session's consolidation step. [`skill-retro`](skill-retro/SKILL.md) is the belt: it mines
  finished transcripts for the sightings nobody filed.
- **Re-sighting extends** the matching entry with a date — never a duplicate line. An entry
  with **≥2 dates is a class**: propose promotion.
- **Promotion** moves the distilled rule INTO the skill with dated provenance ("operator catch
  YYYY-MM-DD") and closes the entry in the same commit — **as a PR, with no operator nod** (ruled
  2026-10-26: the nod was never exercised in two months while entries grew to 95 lines; the bot
  review is the gate, the operator reads skill PRs like any other). Only DOCTRINE still asks —
  who decides, what the seat may do alone, a new credential or egress. Plain factual wrongness
  (the "was never true" class) is fixed directly, no entry needed.
- **An entry is ≤10 lines, like a tracker item** (`devbox run follow-ups-lint` → OVERSIZE-GAP). Over
  the bar it is one of two things: a RULE, so promote it; or WORK (a verb to build, a script to
  change), so file the `FU-NNN` and leave a pointer line. History lives in git, not in the entry.
- **design-agents entries route elsewhere** (operator 2026-10-26: the skill is semi-deprecated,
  context is read per island): cross-cutting rules go to `agents/jail-seat-card.md`, read-scoping
  ones to the islands table (spike `context-and-autonomy.md` §C7) — never into that skill's text.
- **≲5-minute factual fixes skip the ledger** — edit the skill, done.
- An entry that grows into real deferred WORK graduates to a proper `FU-NNN`
  (`docs/follow-ups.md` stays the only tracker); the entry becomes a pointer line.
- **Glance-step**: every skill opens by glancing at its GAPS section (an absent section = no sightings yet) — unpromoted sightings
  apply until closed.
- GAPS.md is in a PUBLIC repo — dialogue-level facts only, never tool output.

## Writer-side doc rules (for any context editing docs)

The routing table and its three rules ride `CLAUDE.md` (auto-loaded everywhere). What is NOT
auto-loaded: `docs/README.md` §Conventions (formats) and the docs-cleanup Hard rules
(historical records are read-only in content) — read both before non-trivial doc edits.
