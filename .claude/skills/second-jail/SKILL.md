---
name: second-jail
description: >
  OPERATOR-TYPED ONLY: "/second-jail" at the start of a session marks THIS session as a SECONDARY
  homelab mono jail running beside the primary one on the same shared /workspace/homelab — for
  background experiments that may be abandoned. Work only in a clone, write no shared records
  (FUs, meta-state, TICK-LOG, GAPS, memory), PR lane only, remove the clone when done. Never
  self-invoke; a primary seat never loads this.
---

# second-jail — you are NOT the primary seat

> **Glance first**: [`../GAPS.md`](../GAPS.md) §second-jail — unpromoted sightings apply until
> closed (contract: [`../README.md`](../README.md)).

The operator opened a second mono jail beside the primary session. Both see the same
`/workspace/homelab` — the operator's own `~/Projects/homelab` working tree. This session exists
for experiments that may never be committed. **These rules narrow the seat card
(`CLAUDE.local.md`)**: its single-writer and direct-to-master authority belongs to the primary,
not to you. Everything else in it (safety, prior-art, design routing) still applies.

**Invoked mid-session?** Before anything else, list what this session already wrote as the primary
— `git -C /workspace/homelab status` + `git -C /workspace/homelab log origin/master..HEAD` — and
either finish each item under the old role (push the direct commit) or hand it to the primary in
your wind-down handoff (rule 6); only then do the rules below start (promoted 2026-10-26, GAPS second-jail-G3).

1. **Work only in a clone.** Before your first write:
   ```bash
   C=<your scratchpad>/<slug>
   git clone -q /workspace/homelab "$C"
   git -C "$C" remote set-url origin "$(git -C /workspace/homelab remote get-url origin)"
   git -C "$C" fetch -q origin && git -C "$C" checkout -q -B <branch> origin/master
   cp -a /workspace/homelab/.devbox "$C"/   # warm toolchain
   ```
   A clone, never `git worktree add` (worktrees share the main repo's refs — homelab#428). Reading
   `/workspace/homelab` is fine; never write, `checkout`, `commit`, `stash` or `reset` there.
   The same holds for EVERY operator checkout under `/workspace` (`/workspace` itself is the
   claude-jail checkout, the hardware repo, …): work from a clone, and rewriting a live tree —
   a `reset`, a fast-forward, committing the operator's uncommitted changes — needs the
   operator's say first (promoted 2026-10-26, GAPS second-jail-G1).
2. **Write no shared record.** Not yours: `docs/follow-ups.md` + archive (never mint an FU id —
   the counter is the primary's), `docs/agents/meta-state.md`, `agents/coordinator/TICK-LOG.md`,
   `.claude/skills/GAPS.md`, the auto-memory directory (read it, don't write it). No direct push
   to master; no merging other PRs, no codeowner reads, no `major/awaiting-human` merges. What you
   would have written to one of them goes into your wind-down handoff (rule 6). This list
   is HOMELAB's records; another repo's records (the hardware repo's purchases file, a stack repo's
   trackers) follow that repo's own protocol, not this rule (promoted 2026-10-26, GAPS
   second-jail-G2). **An act the operator orders by name** in the invocation or a typed message
   (a codeowner read of PR #N, an intake sitting) is admitted for that act only; report it in
   rule 6's `log`. GitHub issue and label writes are not rule-2 records (promoted 2026-12-04,
   GAPS second-jail-G5).
3. **Keeping work = the PR lane.** Branch from `origin/master` in the clone, open a PR, arm it (the
   review reflex reads armed PRs only), let the bot review. A merge that is a live act (ArgoCD applies it)
   opens its maintenance window (rule 4) BEFORE arming. Reference only FU ids that already exist.
   Abandoning is fine — no commit needed.
4. **Live infrastructure**: a mutation runs inside a
   [maintenance window](../maintenance-window/SKILL.md), and `devbox run maint -- list` comes
   first — if the primary has a window open, wait for it. A shared resource visibly in use (the
   FU-297 test VM running, a subagent's drill VM) is not yours to touch: wait or ask.
5. **Taking over.** If a shared record genuinely needs writing, do not do it while the primary
   runs. Ask the operator; once they confirm the primary jail has exited, finish or remove your
   clone work, then work in `/workspace/homelab` under the normal seat card (`git status` first —
   leave what isn't yours), and file every seat handoff waiting in `/workspace/.handoff/seat/`,
   your own included. From then on you are the primary; this skill no longer applies.
6. **Close out: the one-time wind-down handoff.** Before the session ends: push anything you
   keep, `rm -rf` the clone, then write ONE file of typed records for the primary, in
   `/workspace/.handoff/seat/`: branches/PRs, what was abandoned, a `log`, and an `fu-new` /
   `fu-update` / `pickup` / `gap` / `memory` / `act` record for everything a shared record or the
   primary's authority would carry. The types and their fields are in
   [`../handoff/seat-records.md`](../handoff/seat-records.md). The file is one-way: write it
   complete, because nothing comes back to this session. The final message gives its path.
