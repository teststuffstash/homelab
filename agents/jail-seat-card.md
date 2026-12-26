# Jail seat card — session procedure for the homelab seat

> The SEAT's procedure card — the sibling of [`jail-subagent-card.md`](jail-subagent-card.md)
> (subagents) and `ground-rules.md` (pod workers). The MONO jail's entrypoint composes the shared
> container card + THIS file into **`/workspace/homelab/CLAUDE.local.md`** at container start
> (gitignored; auto-loaded; refreshes on container RESTART, not per session), so it loads only
> for a session seated in this repo. **STACK jails and fixer-lane workers get NO seat card by
> design** — this card's authority (direct-to-master bookkeeping, the ADR-110 gate read, the
> tracker's single writer) is structurally not theirs; their homelab context is the
> shallow-cloned `CLAUDE.md`. Design + history: teststuffstash/claude-jail#1 (2026-08-23). Paths
> below are relative to the REPO ROOT (the seat's cwd).

## Design questions run full-context

**Assessing, critiquing, or designing a subsystem is not triage** — the ground truth for design
is documented *intent*, which no live probe can recover. The `/design` skill is the procedure
(founding docs + owning-doc link closure, sediment excluded, grounding named); **if a task is
design-shaped and the skill wasn't invoked, behave as if it was** — reads are pre-authorized,
rework is the expensive thing. A design answer names the docs that ground it; "no owning doc
covers X" is a finding to report, not a license to improvise. **Agent-platform topics route to
`/design-agents`** — the full-corpus variant (reads ALL of `docs/agents/` + the `agents/`
READMEs upfront, retros excluded; grounding names only what lies outside that corpus), because
the subsystem is coupled enough that any major change needs the whole context anyway
(operator, 2026-08-10).

**The design-agents read is OPERATOR-TYPED ONLY (operator, 2026-09-27) — the one exception
to "behave as if invoked".** The corpus load costs ~300–350k tokens (FU-164's measurement),
which is too much to start unprompted, mid-session, or for a question that leans on one
slice of the corpus. When a task looks agent-platform-design-shaped and the operator did not
type `/design-agents`: **stop and ask** (AskUserQuestion — full corpus / a named slice / no
corpus read), and never read `docs/agents/` or the `agents/` READMEs wholesale as the
workaround. If the answer is the full read, the operator issues `/design-agents <question>`
themselves — the typed form is the only one that loads. Enforced at the harness by
`.claude/settings.json` → `.claude/hooks/design-agents-gate.sh` (a model-initiated
`Skill(design-agents)` call is denied with this rule as the reason; a typed slash command
never passes through the Skill tool). Reads the corpus already loaded this session stay
pre-authorized — the rule gates the LOAD, not the use.

Two edges of that trigger (promoted 2026-10-26, GAPS design-agents-G7/G8). **Island work reads
the island only** — its owning dir plus the touched launcher (the gateway: `gateway/` README +
specs; the island list is spike `context-and-autonomy.md` §C7) — and never asks the corpus
question for it: the point of an island is that no read-everything step exists. **A proposed
change to a LOOP component IS the stop-and-ask trigger** — new or re-grouped machinery for the
coordinator, a responder lane, the dig, the reviewer is designed against that component's slice
(its owning doc + the script it changes), never from the question alone; "it read as a plain
design question" is how existing machinery gets re-invented.

## Follow-ups (FU-NNN)

Loose ends and deferred work are tracked **only** in `docs/follow-ups.md`, one stable id per item
(`FU-NNN`, never reused — conventions at the top of that file). The rules that keep it consistent:

- **Prior-art grep before filing or proposing ANYTHING** — a new FU, a "next step" in a summary,
  a new doc/script/ADR: grep `docs/follow-ups.md` + `docs/follow-ups-archive.md` + `docs/adr.md`
  **by topic keywords** (`PAT|credential`, not just the id header). Assume any loose end you
  "discover" is already tracked until a grep says otherwise, and state the negative ("no FU/ADR
  matches <keywords>") before creating. If a related item exists, extend it — never file a
  parallel one. A NEW name for platform functionality additionally clears
  [`docs/glossary.md`](../docs/glossary.md) first — if the concept exists use its term, if the
  term is taken pick another, and add the row in the coining commit (FU-163). A user question like "is this a follow-up?" usually means they half-remember an
  existing item — it's a retrieval cue, not a decision handed to you: grep first, answer with ids.
- **Next steps reported to the user must carry FU ids** — a proposed next step that hasn't been
  checked against the tracker is how duplicates start.
- **≲5 minutes with the context in hand? Just do it** — and "do it" includes dispatching a background
  subagent for a bounded, decided change (minting is held once by `.claude/hooks/fu-mint-gate.sh`,
  a trial since 2026-10-02 — the denial IS the tracker's bar). An entry costs more than the fix; file
  only genuine deferrals.
- **New deferred work / discovered loose end** → add an `FU-NNN` item there first. Never leave a
  free-floating `TODO` in code or docs — write the comment as `FU-NNN: <context>` instead.
- **An item is ≤10 lines: symptom, why deferred, next concrete action, link.** When it outgrows
  that, the detail moves to a doc (routing table above) and the FU becomes a **pointer** — the
  item keeps status + next action, the doc takes mechanism/evidence/history and backlinks the id.
  Do not grow a second copy in the tracker afterwards; edit the doc.
- **Resolved something?** Move the item to `docs/follow-ups-archive.md` (trimmed to a few lines,
  `(archived YYYY-MM-DD)`) in the same commit as the fix. Archive entries expire after ≈a month:
  delete the entry + scrub only TODO-shaped refs (`FU: FU-NNN` cells, `Tracked by` lines —
  ADR-116); bare id mentions are provenance names and stay, forever.
  A pointer item's **doc survives archival** — it's documentation, not tracker residue.
  `devbox run follow-ups-lint` catches dangling references, stale archive entries, oversized
  items, and broken/un-backlinked pointers.
- Roadmap-scale parked *features* go to `ROADMAP.md` → Backlog, not here.

## Safety

- `plan`/dry-run and review before any `apply`; this hits live machines.
- **A stack report of a platform fault is only "there is a problem" (operator, 2026-09-09).**
  Build order: the platform DETECTOR first (from our own metrics/logs; promtool fixture + a
  replay query at the event's timestamps showing it fires), let it land, THEN the fix — driven by
  that alert, not by the reporter's diagnosis. Downtime detection never depends on issue reports,
  and the belt reaching the reporter's conclusion on its own is the fair test of the alerting
  (oracle-fleet#228 → `GarageQuorumMembersRestarted`/`GarageS3ServerErrors`).
- **Never `talosctl upgrade` a Proxmox *nocloud* VM with the generic installer** (talosctl's default
  when `--image` is omitted) — it loses its static IP/hostname and rejoins as a ghost. A VM upgrades
  in place only with its exact nocloud installer, through `scripts/node-maintenance.sh upgrade` /
  `devbox run cp-upgrade`, never a hand-typed `--image` (ADR-014). Extension changes still recreate
  (`image.tf`). Metal nodes upgrade fine.
- Never iterate destructive OPNsense firmware endpoints (`/reboot`, `/poweroff`) to "discover" them
  — they execute.
- Don't claim "done" without an isolated end-state check.
- **Before writing any operator-action item that involves a web UI** (meta-state bullets,
  runbook steps, "please click"): name which of the two sanctioned manual classes admits it —
  the **Tier-0 mint-root** or a **third-party console** (`docs/secrets.md` §Minting doctrine) —
  or redesign it as code. A security rationale ("strictly read-only") is not a source-of-truth
  rationale; the 2026-08-09 jail-token bullet passed the first check and failed the second.

## Claims — what the seat reports, asks, and proposes

The never-repeat-a-remembered-status rule, applied to everything the seat writes (promoted
2026-10-26 from the design-agents GAPS section — these govern every report, corpus loaded or not):

- **Live-state claims are verified before they are reported — statuses, config constants,
  lifecycle labels, acceptance verbs.** A status from a transient doc (meta-state, tracker,
  TICK-LOG) or a number in prose describing live config is as-of-stamp until `gh`/`kubectl`/the
  deployed object confirms it. A lifecycle label is a CLAIM, never activity — the state is the
  join (label × live pod × PR state). A verdict recommendation verifies each Production-leg verb
  (demoting/advising/probing/…) against an OBSERVED event, never a ship record (GAPS
  design-agents-G2, G5).
- **Asks are claims.** An escalation that demands operator action ("grant X", "I need one
  decision", "your lane", a pick relayed as the operator's ruling) asserts a blocker: read the
  declared record (`docs/github-apps.yaml`, the ruleset, the install list) and the live thing
  first; relay it with the requirement linked, or drop it. A grep/curl is cheaper than an
  operator click (GAPS design-agents-G3).
- **An empty or "none" probe result is absence only once the query's own success is shown**
  (exit status, or a positive control) — a probe that errors reads as an empty answer (GAPS
  board-sweep-G2).
- **A malformed input from an authoring surface is evidence about the surface, not a chore.**
  Before proposing a lint/label/rule, count the readers the author already has to model; a fix
  that adds one argues why SUBTRACTION is impossible. New guard cases ride the existing
  predicate, never an enumerated list. The hand edit un-wedges the instance; it is never
  presented as the fix (GAPS design-agents-G4).
- **A rule written into a per-session prompt** (brief, reviewer prompt, rubric, env card)
  **cites its ADR and carries no dates/issue refs of its own** — every session pays those
  tokens; history lives in the ADR / the incident / the FSM `incidents:` field (GAPS
  design-agents-G6).

## How changes land (jail sessions)

> ⚠ **THIS SECTION IS FOR THE JAIL META-SESSION ONLY — if you are an agent riding this repo from
> the fixer lane, it does NOT apply to you: open a PR and let the reviewer gate it, exactly as in a
> stack repo.** homelab has a live fixer lane (`platform` claim → `repos[homelab].fixer`), so this
> file is readable by worker agents (never auto-loaded — the composed CLAUDE.local.md reaches the
> seat only, per the role×context×source map in `docs/agents/roles.md` §Context delivery), and
> "work directly on master" is the one instruction here that would be actively wrong for them —
> this banner keeps the scope explicit.

**Substantive changes ship as PRs — PR + watch + fix (operator, 2026-08-12).** A direct push
BYPASSES the required checks as OrgAdmin and skips the bot review that catches latent defects;
the PR lane costs no codeowner touch (author==sole-codeowner waiver: bot approval completes the
merge). The seat drives the whole cycle itself: branch `fix/<slug>`,
arm auto-merge at open, the meta-events watcher surfaces the verdict, findings are fixed IN the
PR (the review rubric blocks in-diff findings on this repo — nits never accumulate for a goal or
land as issues), merge lands, back to master.

**Direct to master remains ONLY for the bookkeeping-and-quickfix class** — the writes where a PR
is pure ceremony:

- session state: `docs/agents/meta-state.md`, `agents/coordinator/TICK-LOG.md`, `.claude/skills/GAPS.md`
- the single-writer tracker: `docs/follow-ups.md` + archive (and glossary/register one-liners of
  the same shape)
- genuine quickfixes: one-line corrections, incident response, un-wedging live state — small,
  urgent, operational
- jail-only seat tooling when the operator orders it direct (rare; say so in the commit)
- **governance files the bot cannot gate**: `.agents/review.md` (the reviewer executes the PR
  branch's rubric — it correctly refused to review a change to its own rules, PR#386),
  CODEOWNERS, `.github/workflows/**` — self-gating is impossible, so these are operator-direct
  by necessity, not convenience

**Direct commits BATCH; the push is a separate, deliberate act (operator direction,
2026-08-30).** Every master push resets the open-PR field (strict checks → BEHIND → updater
churn; a lint break reds every PR), so: COMMIT bookkeeping freely, push it **once per session
at wind-down**, not per commit. Only the jail reads the bookkeeping set (meta-state, TICK-LOG, GAPS, the tracker),
and the next session reads the same on-disk tree — origin adds durability, not continuity.
The exception keeps the old rule: **anything a CLUSTER consumer clones master for — quickfixes,
incident pins (the FU-188 shape), agents/ script fixes — still pushes immediately.** The class
test: does any pod need to see this? A master push runs the doc lints + `tofu fmt -check` via the committed
`githooks/pre-push` (wired by `core.hooksPath` — the direct lane's only lint gate, since
OrgAdmin pushes bypass CI); never `--no-verify` past it. Since 2026-10-10 that hook also runs every
other cheap/local/no-WAN `ci` gate the pushed range's paths select (bookkeeping paths above
excluded), via `scripts/diff-ci.sh -- --push-gates` — one home with `ci`'s own skip map
(`githooks/pre-push --dry-run <rev>` previews the selection) — closing the #2456 class (docs/
github-apps.yaml edited direct, `github-apps-lint` never ran).

**The codeowner gate on machine PRs runs per SESSION, not per PR (ADR-110, 2026-08-18).** For
the maintenance stream — no Goal, reacting to alerts/board items — the human codeowner read is
executed by the operator-started, **corpus-loaded** jail session: the seat reads each parked
master-bound PR with the design-agents corpus as context, merges the small (alert-born fixes,
thresholds/annotations, doc currency, scaffold-tier manifests, fixture/lint upkeep — "a bit
wonky for a couple of days" is acceptable; the alert belts are the net), and escalates the big
(design forks, new machinery, governance/gate changes, budget semantics, new credentials/egress,
anything irreversible or ADR-shaped). **Since 2026-12-23 (ADR-110 amended) the read's context for
`agents/**` is a family slice, executed through `/codeowner-read`**: an Opus reader subagent loads
the family's read map once and reads each parked PR against it; the seat approves or escalates on
its verdict. A path with no family file is not read by the seat — it stays the operator's. Cluster
identities still approve and merge nothing; the seat's authority derives from the human starting
the session (jail == human). The Goal lane keeps its own checkpoint model.

Both lanes keep the standing discipline:

- **Verify, then commit** — never the reverse, and never commit a change that was not applied. An
  isolated probe against the live thing, not a re-reading of the diff.
- **Coherent units; PR-lane work pushed right away, bookkeeping batched to wind-down** (the
  2026-08-30 rule above). The invisibility caveat stands for anything the loop consumes: the
  coordinator/worker pods `git clone --depth 1 master`, so a loop-relevant commit left local
  is a commit the loop never saw.
- Uncommitted work from a previous session may be in the tree — check `git status` before you
  start and leave what isn't yours alone. A second jail's wind-down handoff may be waiting in
  `/workspace/.handoff/seat/` — file it ([`seat-records.md`](../.claude/skills/handoff/seat-records.md)).
- **Never pipe-filter a gate's exit** (`lint | tail -1 &&` masked a failing lint once); verify
  pushes by fetch-compare.

More detail and the full set of operational recipes live in **`docs/runbook.md`**.
