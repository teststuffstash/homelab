# GAPS — the skill gap ledger (ADR-105)

Sightings of skill shortcomings, FU-shaped. The contract lives in [`README.md`](README.md)
§Improvement contract: file on sighting · extend with a date on re-sighting (never a duplicate
line) · ≥2 dates on one entry = a class → promote it INTO the skill as a PR, closing the entry in
the same commit · an entry is ≤10 lines (`devbox run follow-ups-lint` → OVERSIZE-GAP): over the
bar it is a rule (promote) or work (file the `FU-NNN`, leave a pointer) · ≲5-min factual fixes
skip the ledger. History lives in this file's git log, not in the entries. This file is in a
PUBLIC repo — dialogue-level facts only, never tool output.

**2026-10-26 sweep:** every entry with a text fix was promoted in one PR; the "build
it" halves were built as their own PRs the same day (#2930, #2935 — operator: no FU for a decided,
bounded build); handoff-G4 waits on claude-jail#11.

## design

- [x] design-G1 — an answer proposing DOC EDITS never pulled in the writer-side rules. Sighted
      2026-08-11. **promoted→** closure step 2 gains "proposing doc changes ⇒ `docs/README.md`
      §Conventions + docs-cleanup Hard rules" (2026-10-26).
- [x] design-G2 — two design-shaped cues went unrecognised: "multiple passes gave different
      answers" (2026-08-11) and "what should I improve in <X>'s setup" — an audit ran as live-probe
      triage and contradicted the stack's own two-tier cache design (2026-10-16, operator).
      **promoted→** both cues in the trigger list; an audit reads the owning decision first.
- [ ] design-G3 — dates 2026-11-20, 2026-12-04, 2026-12-09 (skill-retro): a design-shaped question about an existing
      subsystem got options with no read of what had been tried; the skill was never invoked and the operator
      pointed at the history each time ("We took oracles proposal, tried it and modified it"; "look into the history
      regarding option 1"). Fix shape (closure step 4 + triggers): cue "a recommendation or option list for an
      existing subsystem"; before proposing, grep the sediment (TICK-LOG, spikes, handoffs, incidents) for each
      option's terms and state its earlier outcome.

## board-sweep

- [x] board-sweep-G1 — the sweep pipeline knew ONE context (the design-agents corpus) while the
      platform grew islands with their own owning docs. Sighted 2026-10-10 (operator). Closed by
      #2219 (island-first rule, the §C7 islands table, meta-state as CORRECTLY-WAITING's input).
- [x] board-sweep-G2 — a probe that ERRORS reads as an empty answer: a malformed PromQL printed
      "none" and the sweep reported history lost (2026-10-14, operator); a zsh no-word-split loop
      sent one malformed delete and the unchanged listing was explained away (~2026-10-21).
      **promoted→** the live-verify hard rule, the seat card §Claims and the subagent card: an
      empty/"none" read is absence only once the query's own success is shown (2026-10-26).
- [ ] board-sweep-G3 — a read-only sweep subagent downloaded the lane records (dig/responder
      findings) into the SHARED checkout as an untracked `lane/` dir (2026-10-31; the seat moved it
      out). The gather step names no destination — it should say "the scratchpad, never the tree".

- [ ] board-sweep-G4 — the gather step's org-wide `gh search issues` with a slashed label
      (`label:"agent/blocked"`) returns 0 while 44 are open (2026-12-22, a sweep subagent's positive
      control caught it). Read agent/* labels per repo (`gh issue list --label`) or GraphQL `labels:`
      filters, never the search qualifier.
- [ ] board-sweep-G5 — sighted 2027-01-01: parallel sweep subagents stopped each other's port-forwards (`pkill -x kubectl`, a
      match on a shared port), so sibling Loki reads in that half hour may have read empty. Fix shape: the brief gives each
      subagent its own local port and forbids killing by name. Same run: one subagent read a falling gauge with
      `increase()` and reported a quiet service as busy; a brief names the metric's type when it asks for a trend.

## codeowner-read

- [ ] codeowner-read-G1 — sighted 2026-12-23 (its first night): 3 of 5 parked `agents/**` PRs had family `none` (#5105, #5147,
      #5148: the scan scripts, the Argo manifests under `agents/coordinator/`, the responder test), and the skill has no step
      for a one-off widening to non-family files; #5105 was read that way on the operator's word. The skill also gives no size
      for a read (two reader runs: 293k and 363k tokens). Fix shape: a widening step that needs the operator's yes, and a
      read map for the scan scripts and manifests if they keep parking.

## handoff

- [x] handoff-G1 — a stack's DIAGNOSIS of a platform fault was acted on as a diagnosis (09-08
      stall, 09-09 quorum loss). Operator ruling 2026-09-09: detect → let it fire on the real
      condition (replay) → fix from the alert. **promoted→** step 3 carries that order (2026-10-26).
- [x] handoff-G2 — the queue was worked by hand with the skill never invoked, though its trigger
      matched (2026-10-16, ~10-22, 10-23: "is there a handoff/proposal from oracle…").
      **promoted→** the description gains those cue phrases (2026-10-26).
- [x] handoff-G3 — an inbox file judged "already resolved" was left in `inbox/` unverified
      (2026-10-16). **promoted→** step 2's already-resolved exit: same verify, `## Result: already
      resolved — <evidence>`, move to `done/` (2026-10-26). Resight 2026-11-01: 11 files from
      2026-09-05 → 10-21 still sat in `inbox/` (6 of them long resolved) — the promoted step holds
      only when the skill is invoked on EVERY inbox file, not the ones the operator named; done by
      a fork that day.
- [x] handoff-G4 — two shapes the protocol lacked, improvised the same way three times (2026-10-16,
      10-19, ~10-22): OUTBOUND mono→stack notices written to `<stack>/done/`, and a second jail's
      durable record (step 6 collides with second-jail rule 2). Operator 2026-10-26: expand the
      protocol for now; the direction is stack↔platform comms that need no live seat
      (`platform-request` label); "a useful antipattern to keep an eye on". The skill half landed
      (step 6, mission line); the protocol half is claude-jail#11 (`tools/handoff.md`), merged
      2026-11-22. **promoted→** a second jail's durable records ride a typed one-time wind-down
      handoff (`handoff/seat-records.md`, homelab#3673).
- [ ] handoff-G5 — sighted 2026-12-10: six clone subagents dispatched in parallel for handoff tasks shared the
      seat's scratchpad and wrote the same file names (`pr-body.md`, `diff-ci.log`); #4278 was opened with a
      sibling's PR body. Improvised mid-run: "name your files with a prefix unique to you". Fix shape: the
      dispatch gives each subagent its OWN scratch directory beside its clone (a line for
      `agents/jail-subagent-card.md`, not this skill).
- [ ] handoff-G6 — dates 2026-11-13, 11-14, 11-22, 11-23, 12-04 (skill-retro): sessions, second jails most often,
      offered an FU or wrote `fu-new`/`pickup` records for work buildable in-session; memory `solve-dont-file` holds the
      ruling, no skill text does. Fix shape: seat-records `fu-new` gets a required `why not solved now` field
      (operator-deferred, or needs the primary); second-jail rule 6: a buildable loose end is built in the PR lane;
      the seat card's "≲5 min" becomes "decided and bounded: build it; an FU only for an operator-chosen deferral".
- [ ] handoff-G7 — handoff-G3's class again, `seat/` side: dates 2026-12-04, 12-06, 12-10 (skill-retro). Second-jail
      wind-down files waited days until the operator raised them, though the seat card says file at session start.
      Fix shape: mechanical — a SessionStart hook (or the meta-state bootstrap) prints the count and age of `seat/`
      and `inbox/` files; text-only fallback: the description gains "at the start of every primary session".

## meta-coordinate

- [x] meta-coordinate-G1 — a PR review read the diff but truncated the BODY; a worker's finding
      was merged past unread (2026-08-11, operator; resight same day on bot review bodies).
      **promoted→** the review duty reads the body AND every review's full body, no truncation.

## island-drive

- [ ] island-drive-G1 — new skill, written 2026-11-29 from one evening's hand-run sittings and no
      drive yet: the deadlines in `pipeline.sh` (queued 60m, ride 240m, PR 120m) and the brief's
      target width are first guesses. The first drive's log is the evidence to re-size them from.
      Sighted 2026-11-30 (first drive, log `island-drive/logs/scan-2026-11-29.jsonl`): `pipeline.sh` prints a
      native blocked-by wait and a merged-goal-child awaiting its close as `STALL` (most STALL lines of the
      night); queued→ride took 7–35 min, the tail from scan convoys.
- [ ] island-drive-G2 — 2026-11-30: the bootstrap's two Monitors cannot run as written — the harness caps a
      Monitor at 30 min, so the 50-min heartbeat never fires. The drive re-armed `meta-events` at each expiry
      and used the expiry as the heartbeat.
- [ ] island-drive-G3 — 2026-11-30: the `codeowner-gate: bot-approved + REVIEW_REQUIRED` event (and
      `BlockingCodeownerParkWaiting`) fires on the code reviewer's approval alone. Island-only PRs merge on
      the two bot approvals and need no drive approval; 9 of the first 16 drew a specs CHANGES_REQUESTED
      minutes after the event. The skill's "bot-approved + green + REVIEW_REQUIRED → the codeowner read" row
      must say: wait for the specs reviewer's verdict at head, and only a PR with a codeowner path parks.
- [ ] island-drive-G4 — 2026-11-30: a seat-dispatched rows lens gets no `process/` or `masked/` input, so
      every one built its own mask (the rule file forbids it) and siblings shared an unpacked process tree.
      The skill's §Sittings needs the launcher's mask step or a pointer to the script that does it.
      Resight 2026-12-11 (second jail, retro lenses): one lens refused to run, three built the mask with `_mask`.
- [ ] island-drive-G5 — 2026-11-30: a repair pass that labels N issues raises N doorbell edges; ~9 scans
      queue on the scan mutex (FAMINE convoy, 5–13 min each time). "Ring the doorbell once" should become
      "do not ring after a repair pass; one scan reads every label".
- [ ] island-drive-G6 — 2026-11-30: the switch-over assembly lost the merge race to master three times in
      70 min (shared spec pages: the index, `signals.md`, `scan-decision.md`, the facts file), and each drive
      merge dismissed the approvals. The brief needs an order: a switch-over PR merges before the other
      tracks' assemblies, or the shared pages get one owning child per night. Same shape: an armed, DIRTY
      PR got no merge-conflict ride for ~110 min (#3908) — the drive merges master itself after one scan.
- [ ] island-drive-G7 — 2026-11-30: seat acts in a clone stage named paths, never `git add -A` (a `/tmp`
      symlink reached PR #3930), and a recording for the public repo is read before commit — that read
      found an unblanked `last-applied-configuration` annotation the recorder's own guard missed (#3913).
- [ ] island-drive-G8 — 2026-11-30: `log.sh … snapshot -` read nothing (the heredoc was python's stdin);
      fixed in place the first wake. Kept as a sighting: the skill's tooling shipped unrun.

- [ ] island-drive-G9 — 2026-11-30 (second drive, log `island-drive/logs/scan-2026-11-30.jsonl`): G2–G5 re-sighted
      as written (30-min Monitor expiry used as the heartbeat; 14 false codeowner-gate/park events on island-only
      PRs; the rows lens needs the mask step — done by hand this time from `islands/intake/scripts/sitting.sh`
      `_mask` + the pinned wheel, the recipe §Sittings should carry; one ring per repair pass held). G6 re-sighted
      twice (Goal #3946's assembly conflicted with master on two shared pages).
- [ ] island-drive-G10 — 2026-11-30: `pipeline.sh` prints an item with an `intake: standing` ruling as
      `unruled` (#3775 all day), and a queued item's age counts the time it was natively blocked (STALL at 71–101 m
      for #3988/#3989 the minute their blocker closed). Both read as work for the drive and are not.
      Resight 2026-12-12 (second jail): `standing` items (#3712 #3775 #3891 #3715 …) overstate the unruled pile;
      read each item's last `intake:` comment. Goal #4409's pipeline read fixes the dashboard, not `pipeline.sh`.
- [ ] island-drive-G11 — 2026-11-30: the stall table has no row for "approved, up to date, green — still
      BLOCKED". Two causes met: the required `iac-sentinel` status not yet posted (serial, ~15 min per run; read
      the commit statuses against the ruleset's required contexts), and the latest required `ci` being a CANCELLED
      duplicate run (read `statusCheckRollup` via GraphQL — `gh pr checks --required` says pass; re-run the
      cancelled run). The drive approved #4002 on a wrong theory before reading the rollup.
- [ ] island-drive-G12 — 2026-11-30: an assembly PR needs the drive after every late child: the description must
      gain the child (coverage line + Spec changes block) or the code reviewer blocks, and a description-only
      CHANGES_REQUESTED is cleared only by dismissing it (the reviewer stands aside on its own verdict). The skill
      should list both acts under the review row; a loop-minted fix child may also carry a directory-wide
      `Touches` that holds it behind an unrelated ride (#4013) — narrow it on sight.
- [ ] island-drive-G13 — 2026-11-30: a lens subagent's Write to the scratchpad can be refused by the harness
      ("return findings as text"); the lens prompts should say "write the findings file with a shell heredoc".
      Resight 2026-12-11 (lens + sitting subagents refused Write; the seat relayed findings by hand).
      And the seat's own facts PR (#3996) took three rounds because counts were taken from the index, not the
      test tree — a facts-file PR states where each count was read.
- [ ] island-drive-G14 — 2026-12-05 (third drive, log `island-drive/logs/scan-2026-12-05.jsonl`): G1/G10 re-sighted
      (every merged goal child and every native blocked wait printed as STALL), G3/G9 re-sighted (5 false
      `BlockingCodeownerParkWaiting`/codeowner-gate events on goal-base or merged PRs), G5 re-sighted (FAMINE convoy
      after a hand re-queue, drained in ~5 min), G12 acted on (#4168 → #4170 added to assembly #4165's body). G4's
      mask recipe ran from a seat script this time (prep-rows: pinned wheel extracted once, `_mask` body per issue,
      staged `p1-<n>`/`case-<n>` dirs) — the skill should ship it beside `pipeline.sh`.
- [ ] island-drive-G15 — 2026-12-05: a seat act's PR into a Goal base (`Fixes #4143`, PR #4172) does not close its
      issue (the keyword is inert off master, and the loop's closeout skips seat-made issues), so its native
      `blockedBy` dependant (#4144) sat queued 23 min after the merge. The drive closes a seat issue by hand, with a
      comment, the moment its goal-base PR merges.
- [ ] island-drive-G16 — 2026-12-05: a ride lost to the gateway 401 `session-released` (#4142 r1) is a branchless
      strike the scan HOLDS every pass (the #3774 class) — the stall table's "riding, no pod" row should say: read
      the gateway log for `superseded`, re-queue by hand (in-progress → queued) with the cause, as on #4095. The
      supersede's admit-to-create window was closed by PR #4161 the same night.
- [ ] island-drive-G17 — 2026-12-23 (fourth drive, log `island-drive/logs/scan-2026-12-22.jsonl`), what the switch-over
      section lacks: (a) read an assembly's evidence size before opening it — over ~1 MB the specs reviewer reads it in
      part and holds it; land the Goal in parts, then label `goal/post-launch` by hand (FU-334); (b) check a PR's
      `Spec changes:` list against every ⚖ row before the specs verdict (cost a round on four PRs); (c) a flip PR edits a
      clause file, so it needs a replay fixture (ADR-103) from its first push; (d) arm the flip only after a shadow run
      in which both sides print the same `spawn`; (e) a ring made before the caller syncs starts the OLD scan and
      absorbs later rings — ring once after the sync; (f) finished scan pods go quickly: read their log in Loki
      (tenant `platform-agents`). G5 re-sighted.
- [ ] island-drive-G18 — 2026-12-23: seat clones. A clone OF a clone has the first clone as `origin`, so its
      `origin/master` is stale and a push goes nowhere (card's rename rule, unmet); two clones share one uv environment,
      so tests ran the other clone's code — one `UV_PROJECT_ENVIRONMENT` per clone. Both gave a green or red that meant nothing.
- [ ] island-drive-G19 — 2026-12-23: (a) an intake sitting's cause can be wrong while its numbers are right — #5011 named
      the scan as the label's writer, the worker is; the unit lens found it, so give the unit lens the claim to refute, not
      only the body; (b) a change that makes an old member run LESS needs the full list of what that member WRITES first;
      (c) before calling a PR wedged, read when its last ci ended: the reflexes look every 5–15 min (#5006, a false alarm);
      (d) the drive's own grant ("while the island is not live") lapses at its flip — the brief must say what holds after.
- [ ] island-drive-G20 — 2026-12-23 (four islands at once, logs `*-2026-12-23.jsonl`): (a) §Sittings names no source for `process/` +
      `masked/`; `prep-rows.sh` beside the skill now builds them (closes G4 when the step cites it). (b) One spawn per LANE per scan: an item on
      its own Goal base took the shared gateway files before older master items; the drive orders by native edges, set BEFORE the labels.
      (c) 19 queued, 2 riding: ≥3 armed PRs on master stop new master rides, and each merge re-runs the others' CI. More sittings do not
      help then; read the hold lines first. (d) A background command ending in `tail`/`echo` reports success for a failed verb: end it with
      the verb's own exit. (e) A sitting ran `pkill kubectl`: prompts say "end only processes you started, by pid".
- [ ] island-drive-G21 — 2026-12-23 evening (sixth drive, same logs): (a) before a merge that lowers a limit, read what every enforcer of it
      believes NOW, not only that the new limit is deployed (#5005, the old proxy's stale 0.95); (b) a member's shadow runs on the pod's Python
      and through the real entry point, not the jail's `python3 -m`; (c) a member's metric can come from a ride trying it in its own pod: judge a
      first run by its timestamp; (d) a job that "finished but opened no PR" → read the gate's red rows first, they may be red on master at the
      pod's path; (e) `FU-124: nudged updater` lines in a scan log are branch updates; (f) every event got its own reply, ~100 of them no-ops, and
      the context reached 600k: answer only what needs an act, wind down by ~300k.
- [ ] island-drive-G22 — 2026-12-23 night (seventh drive, same logs): (a) "riding" in `pipeline.sh` is a label: the drive reported four starts that were
      four refused sessions; count worker pods (`agent-<repo>-issue-*` Running) before saying an item rides. (b) A queued item stuck on master's lane: a
      Goal base of its own is its own lane and PR cap (#5096 rode within minutes after 126 min queued). (c) A new child's `Touches` never names a whole
      `tests/` directory: the footprint hold ignores `Base:`, and #5096's held 13 siblings (`fp_conflict` shows it). (d) A sitting is told a ruling to follow:
      ask it to check that no later one replaced it (#3713 → #4622). (e) A body fix made while the review runs is never re-read (#5110): edit it again.
      (f) G21(f) re-sighted: 520k tokens, most of it one reply per event and full subagent reports.
      (g) Disarming a PR is no hold: the review reflex re-arms every open non-draft one (#5173, 13 min). Hold = `gh pr ready --undo`.
      (h) `pr-wait … | tail` in the background exits 0 on its timeout: a wait is a merge only when `gh pr view` says MERGED (#5152).
- [ ] island-drive-G23 — 2026-12-26 (log `scan-2026-12-25.jsonl`): (a) a flip PR needs ONE repo-wide sweep for "platform only" / "not live"
  before the first push — #5502 took five review rounds, four of them stale copies; (b) a spec page that repeats a switch's value makes every later flip a
  spec review: name the line, not its value; (c) before a stack flips, search the old member for behaviour that depends on the stack (repositories
  without a `fixer` were missed); (d) read the OLD member's own log at each flip: four stacks had scanned nothing for 4.5 h with exit 0.
- [ ] island-drive-G24 — 2027-01-02 (log `island-drive/logs/scan-2027-01-02.jsonl`): (a) a seat sitting creates its issues unlabelled and holds the labels for
      the lenses (8 min here); the hourly machine intake reads them as undecided and rules them itself. Its 13:00Z run wrote `agent/queued` onto #5800 at
      13:21Z, by then riding; at the move to review the item had two lifecycle labels and every platform scan of homelab exited 3 for ~20 min. §Sittings must
      say: the sitting posts an `intake: seat — held for the lenses` comment (or the labels' hold is some marker the selector skips) the moment it creates an
      issue. (b) a scan pod that ends `report repo-stopped <repo> exit=3` names no item: run `python3 -m scan_island.scan <repo> --facts <file>` (read-only;
      `devbox run -- env PYTHONPATH=islands/scan/src LOOP_NS=<stack>-agents …`, facts from `scan_island.scan.facts`) and read its `OWNERSHIP-CONFLICT` line.
      (c) `devbox run` does not pass an exported `PYTHONPATH`; set it with `env` inside the command.

## onboard-metal-node

- [x] onboard-G1 — post-install registrations that `Ready` does not gate (BGP neighbour 07-28,
      zone label 09-07). **promoted→** the "Post-install registrations" section with a standing
      add-to-it instruction.
- [x] onboard-G2 — step 1's credential line was a month stale after the provisioning root moved
      to the Garage S3 backend (2026-09-07). Fixed same commit; lesson: a skill touching a tofu
      root inherits that root's state config.
- [x] onboard-G3 — step 2 still named `dnsmasq-dhcp.py` as the applier; LAN DHCP is Kea on both
      CARP nodes (2026-10-20). **promoted→** step 2: the reservation is edited in `HOSTS`, applied
      with `kea-dhcp.py` to both nodes via `opnsense-router-node.sh converge` (2026-10-26).
- [x] onboard-G4 — replacement hardware under an EXISTING node name had no path (Big Data →
      wk-metal-04, 2026-10-20: entry kept, disks re-matched by eui, a re-registered dead disk's
      slot open to replicas ~30 s before fencing, single-replica salvage). **promoted→** the
      "Variant: replacement hardware under an existing node name" section (2026-10-26).
- [ ] onboard-G5 — sighted 2026-12-09 (second jail, cp-03). (1) Step 5 shows `MGMT_REF=origin/<branch>` on
      the PLAN only; `mgmt-tf apply` checks out MGMT_REF too (default origin/master), so a branch plan applied
      without it errors "each.value cannot be used" and leaves the plan stale. (2) `mgmt-tf apply` prompts y/N and
      aborts with no tty (improvised `echo y |`). (3) No path for a NEW box straight into the control-plane role
      (`controlplane: true`; the fsync probe is impossible before the join) — improvised, written as
      `controlplane-ha.md` §CP10.

## design-agents

> **Routing (operator 2026-10-26): design-agents is semi-deprecated — context is read per island
> (spike `context-and-autonomy.md` §C7; oracle-fleet#935's read map is the track-unit shape).** A
> promotion from this section goes to the seat card (cross-cutting rules) or to the islands table
> (read scoping), never into the skill's own text. Every entry below closed into
> `agents/jail-seat-card.md` §Claims / §Design questions on 2026-10-26.

- [x] design-agents-G1 — statuses and config constants lifted from transient docs were repeated
      although live state contradicted them (2026-08-11, 08-23). **promoted→** live-state claims
      verified (statuses AND config constants) — now the seat card §Claims.
- [x] design-agents-G2 — a lifecycle LABEL was reported as activity (2026-09). **promoted→**
      §Claims: a label is a claim; join it with the live pod/PR before reporting.
- [x] design-agents-G3 — a machine's DEMANDED OPERATOR ACTION relayed without reading the declared
      record one grep away (2026-08-30; resights 09-02, 10-15, 10-17, 10-19 — the last three with
      the corpus unloaded, so a skill-contract rule never reached them). **promoted→** asks-are-
      claims in the seat card §Claims. The fleet half stays the `agents/ground-rules.md` bullet
      (PR#1044) + ADR-122's intake contract; a belt on brief-clause compliance is unbuilt, no FU —
      file one on the next machine-lane resight.
- [x] design-agents-G4 — per-instance hand fixes and "one more reader" proposals where the operator
      wanted the authoring SURFACE fixed by subtraction (2026-09-01 ×2, 09-03, 10-15: "a lot of
      conditions that will go stale"). **promoted→** §Claims: count the readers the surface already
      has; a fix that adds one argues why subtraction is impossible; new cases ride the existing
      predicate; the hand edit is the un-wedge, never the fix.
- [x] design-agents-G5 — a Goal's readiness relayed as DUE from shipped machinery while its
      acceptance verbs named unobserved events (2026-09-02). **promoted→** §Claims: acceptance verbs
      verify against an observed event, never a ship record.
- [x] design-agents-G6 — incident history written into per-session briefs (2026-09-11; resight
      2026-10-14, self-caught). **promoted→** §Claims: a rule in a per-session prompt cites its ADR
      and carries no dates/issue refs. Mechanical twin (a lint on brief files) unbuilt; file it if
      the class resights.
- [x] design-agents-G7 — the island exemption lived only in auto-memory; the seat asked the corpus
      question on gateway work (2026-10-17, operator). **promoted→** §Design questions: island work
      reads the island only, never the corpus question.
- [x] design-agents-G8 — a change to a loop component designed with no slice read and no
      stop-and-ask (2026-10-20, operator: the dig already groups). **promoted→** §Design questions:
      a proposed change to a loop component IS the stop-and-ask trigger.
- [ ] design-agents-G9 — G3's class recurs (asks are claims): dates 2026-11-12, 11-19, 11-21, 11-25, 12-04
      (skill-retro). Island asks reached the operator as relayed rulings without the legwork ("it asks for a decision
      without doing any of the legwork"); a capability ask came unprobed ("You have loki access"). The machine half
      is the closed ruling list in `islands/intake/rules/intake.md`. Fix shape (seat card §Claims): before relaying an
      island's `blocked-on: human`, check it against that closed list — not on it → back to the island's intake with
      the reason; a capability ask is probed first (memory `probe-before-operator-only`).
- [ ] design-agents-G10 — G1's class recurs (live-state claims): dates 2026-11-21, 11-27, 12-05 (skill-retro).
      "reviewers are sonnet" from a script header (they ran opus); a CP answer from doctrine against a node running
      out of RAM; a pve slot fact from a September doc. Fix shape (seat card §Claims, one example line): a script
      header's or doc's stated model, slot or role is a claim — read the deployed thing before building on it.

## tofu-apply

- [x] tofu-apply-G1 — `tf-apply -auto-approve` exited 127 AFTER `Apply complete!` (2026-08). The
      reproduce half is dead (`tf-apply` refuses since 09-13; `mgmt-tf.sh` propagates the remote
      rc). **promoted→** Gotchas: a non-zero exit after a completed apply means verify the end
      state, never re-run or roll back (2026-10-26).
- [x] tofu-apply-G2 — a `machines.yaml` `longhorn_disks` apply REBOOTS the node (2026-09). Both
      apply resources run `apply_mode = "no_reboot"` since 09-22, so the apply refuses instead.
      **promoted→** the skill routes a disks change through `node-maintenance settle|down` → reboot
      → `up` (2026-10-26).
- [x] tofu-apply-G3 — a github-provider apply that 403s PERSISTS the planned state (2026-09; the
      proxmox resight: a VM apply's post-check). **promoted→** three rules: `github-tofu` applies
      outside the jail with the org-admin wallet; a failed apply is not a no-op (`state rm` +
      `import`, re-plan); a `proxmox_virtual_environment_vm` apply is checked with `qm config`
      against the plan before `node-maintenance up` (2026-10-26).
- [ ] tofu-apply-G4 — dates 2026-11-22, 11-30, 12-04 (skill-retro): operator-run host applies (github-tofu,
      cloudflare-token) run from the SHARED checkout; the skill names neither the ref it must be on nor the seat's
      unpushed bookkeeping commits there (a branch switch hid 9 commits; a host pull hit "divergent branches").
      Fix shape (§operator-run applies): before the hand-over the seat (1) pushes/rebases its bookkeeping so a host
      pull fast-forwards; (2) names the ref — a PR branch is switched to only on the operator's word and back on
      "applied"; (3) gives the exact command, incl. a `GITHUB_TOKEN=` prefix when a host env token would shadow it.

## intake

- [ ] intake-G1 — an issue body stated a platform mechanism from an old PR's text ("prometheus-operator expands
      the PVC from a grown volumeClaimTemplate", #4034 from PR #1756) while the 09-17 TICK-LOG already recorded
      a hand patch; the window found it live. Sighted 2026-12-08 (second jail). The fact now lives in
      docs/patterns/observability.md (#4218). Fix shape: a "how it applies" claim in a body is read from the
      owning doc or a live read, not from a PR description. Resight 2026-12-05 (skill-retro): #4034 was planned from
      the month-old storage ledger, not the Longhorn objects ("not the first time I have to correct it"); live pages
      (ADR-171) followed. Promotion text: a capacity/placement fact comes from the live page or object, never a dated table.
- [ ] intake-G2 — sighted 2026-12-11 (second jail, two sessions): `INTAKE_DAILY_MAX` (2 apply sittings per island
      per UTC day) counts a hand-submitted sitting, so a morning hand feed refused the evening's hand run ("hold:
      daily cap"), and a sitting that rules nothing (scan's 0 of 2) still spends one. Step 4 names the hand submit,
      not the cap. Improvised: waited for 00:00Z, submitted per island. Fix shape: one clause on that line — the
      cap, how to read today's count, "a hand run spends one of today's two".
- [ ] intake-G3 — sighted 2026-12-21 (second jail, #4767): a sitting wrote a `spec` body's new rows under Acceptance,
      not `## Spec changes`; the rows lens's mask keys only that section, so the masked pass had nothing to read (a
      scheduled run records it `skipped: nothing to mask`). Improvised: the seat's repair prompt moved the rows under
      `## Spec changes`. Fix home is likely the island rules (`islands/intake/rules/intake.md` §A queue-ready body,
      spec shape: "new rows live under `## Spec changes`"), not this skill's text.

- [ ] intake-G4 — sighted 2026-12-27 (#5599): a seat-run sitting bound its new issue under a live Goal and held
      the labels for the lenses; the Goal's checkpoint adopted the undispositioned member and queued it, and the item
      was dispatched before the repaired body landed. "Write, do not label" does not hold under someone else's
      Goal. Fix shape (skill step 4 + island-drive §Sittings): bind a filed issue to its Goal only in the repair
      pass, after the labels; until then name the Goal in prose.

## maintenance-window

- [x] maintenance-window-G1 — a fix that addressed only the instances in view, reported as the
      class (2026-09). **promoted→** Hard-won: a class fix closes only with the enumeration — every
      site listed, the count stated, a self-test case per site (2026-10-26).
- [x] maintenance-window-G2 — the alert watch was a snippet the seat re-typed; seven copies between
      2026-09-21 and 10-23, each with its own defect. **built→** `maint watch` (one process per window,
      seeded from `baseline.json`, seen-set dedupe, `WATCH BLIND`, lease renewal) and `node-maintenance
      up` starting a VM — #2935 (2026-10-26); live proof = the next real window.
- [x] maintenance-window-G3 — one state slot per user clobbered concurrent windows (2026-09-22).
      **fixed→** state keyed by window id, `--id`, `list` verb, self-test §7.
- [x] maintenance-window-G4 — the stock meta-alerts (`Watchdog`, `InfoInhibitor`) and a
      deliberately fired detector blocked `close` (2026-09-23, 09-24, 10-05, 10-15, 10-20).
      **promoted→** `check`/`close` drop the two meta-alerts (`META_ALERTS`, self-test §6); a fired
      detector is `claim`ed; `open --expect` for one the responder must also see rides the same PR.
- [x] maintenance-window-G5 — `close` refused on the window's OWN consequences and on alerts the seat
      had already `claim`ed (six dates 2026-09-27 → 10-23). **built→** claimed alerts honoured (#2929),
      EXPECTED bins for node-pinned consequence classes + `open --expect` (#2935, 2026-10-26); the
      rollout-settles-before-baseline rule is skill text.
- [x] maintenance-window-G6 — a proof that may cut the seat's own network path ran with no
      self-revert (2026-10-08, nine hours blind). The dead-man half shipped 2026-10-09 (#2399).
      **promoted→** the skill asks "does your own session ride what you are about to move?" → arm
      the dead-man first, probe from outside the cut (2026-10-26).
- [x] maintenance-window-G7 — urgent restarts and a key-rotation rollout ran with no window
      (2026-10-17; weak resight 10-22, an ArgoCD sync rolling the single-replica gateway).
      **promoted→** triggers + hard rule: urgent is not exempt — incident restarts, key rotations,
      single-replica sync-restarting merges (2026-10-26).
- [x] maintenance-window-G8 — the watch's `NEW <name>` line never reached the seat mid-window:
      `maint watch` ran as a background shell task, which interrupts only on EXIT (2026-10-28,
      11-19, 12-08, 12-09). **promoted→** §Arm the watch: a line monitor tails the watch's output
      file and is re-armed on expiry; the watch stays the lease-renewing background task (2026-12-09).
- [ ] maintenance-window-G9 — `host-maintenance.sh down pve` failed its cp leg (rc 1) on a post-shutdown
      cilium read that was UNREADABLE for a moment although cp-01 had shut down cleanly; the message used the
      upgrade path's "after the install" wording. Sighted 2026-12-08 (second jail). Improvised: `maint
      cilium-check`, then a second `down pve` (it resumed correctly). Fix shape: retry that read before
      failing the step. Resight 2026-11-21 (skill-retro): `down` failed at its first `qm shutdown` (host root
      read-only); finished by hand (QMP ACPI shutdown + `node-maintenance down` per node); `up` did the CARP take-back
      inside the verb and the WAN dropped. Fix shape: re-run `down`; the read-only-root fallback; a router host's
      `up` stops before the take-back and waits for an attended go condition.
- [ ] maintenance-window-G10 — sighted 2026-12-09 (second jail, #4247). The skill has no class for an additive
      RBAC/admission merge and no rule for a second jail facing the primary's hours-long window. Operator: "Do it
      without the maintenance, it is just a 'small argocd change' … Primary is doing s3 migration so it will take
      hours". Improvised: armed without a window, verified after the merge. Resight 2026-11-16 (skill-retro): a
      single-replica Grafana merge — "Grafana downtime does not bother me, do it". Fix shape: narrow the merge
      trigger to singletons whose outage IS the incident (gateway, router/WAN, Garage, Prometheus/Alertmanager);
      others merge armed, verified after; a second jail beside the primary's long window opens none of its own.
- [ ] maintenance-window-G11 — dates 2026-11-21, 11-25 (skill-retro): every new alert is CLAIM or HAND OFF, but a
      HAND OFF still blocks `close`, so both windows closed with `--force` (reserved for a dead session's slot);
      #4285 added `scope: vendor` for vendor alerts only. Fix shape: a `maint handoff --id --alert --match` verb that
      records it, so `check`/`close` print HANDED OFF and stop blocking (a build); until then the skill says plainly
      that `--force` after a spoken hand-off is the path. Resight 2026-12-23: three unrelated alerts, closed with `--force`.
- [ ] maintenance-window-G12 — sighted 2026-12-14 (second jail, gateway switch-over #4532): nothing says how to stop
      a GitOps-managed Deployment inside a window — a hand `kubectl scale` is reverted by selfHeal, and the root app
      reverts a paused child Application. Improvised: automated off on the root `platform` AND the child, both
      syncPolicies recorded, restored and compared after (the gateway README documents it for that case, #4537).
- [ ] maintenance-window-G13 — sighted 2026-12-26/27 (Talos v1.14.8 box-run rollout, #5571): the skill has no
      guidance for a rollout the BOX runs for hours while the seat watches — whether the seat opens a window at all
      (a seat window HOLDS the box), what the watch is (the improvised `rollout-watch.sh`), and when a
      workload-health hold may be acked (not when the held node is genuinely down: nx-01 stood ~7 h). Resight
      12-27 (#5439): an ArgoCD-run operator roll watched with another improvised script (`cnpg-watch.sh`). Fix shape:
      a "watching a machine-run rollout" section — the window with `--admit-reconciler`/`--admit-apply`, one watch verb.
- [ ] maintenance-window-G14 — sighted 2026-12-23: the "alerts:" line `maint open` prints is the responder's skip list, and was
      read as the firing set. Fix shape: label the line as what it is.

## opnsense-as-code

- [x] opnsense-as-code-G1 — the test-VM gate was invisible from the skill and ran only the four
      plays, so a PR touching another role got a green report that never ran its code (2026-10-13,
      #2537 failed on the production BACKUP). **promoted→** the skill's "Validate a router-role PR on
      the test VM" section (script, env line, reading the plays-under-test header); **built→** #2930:
      the play set derives from the PR's touched paths, step `all` joins by default (2026-10-26).
## docs-cleanup

- [x] docs-cleanup-G1 — a generated marker-delimited block was hand-edited; the pre-push hook caught
      it (2026-10-14). **promoted→** first hard rule: fix `machines.yaml`, re-run
      `machines/generate.py`, never the block (2026-10-26).
- [ ] docs-cleanup-G2 — the §Scale note keeps edits in the main session; on 2026-10-31 (operator:
      "let subagents go over all docs") nine per-island fact-check subagents each EDITED their own
      partition in a clone + PR (9 PRs, all approved without a requested change; tracker/ADR
      corrections came back to the seat). Found what the comb never did: committed conflict
      markers on master (#2946 → gate #3082), a register failing its own `--check`. One sighting —
      a second run like it promotes "fan out edits by island, tracker stays with the seat".
      Resight 2027-01-01: four subagents, each editing its partition in its own clone, integrated by the seat as ONE
      PR: about 60 files, no conflict between partitions. Two dates: promote into §Scale.

## second-jail

- [ ] second-jail-G1 — REOPENED 2026-12-12 (skill-retro): the 10-26 promotion (rule 1 covers every operator checkout
      under `/workspace`, after a ~10-17 reset of `/workspace`) over-reached. Dates 2026-11-22, 11-25, 12-08: hardware-
      repo work parked or left behind, operator overrode each time ("only homelab is off limits to second jail").
      Fix shape (rule 1): clone-only for `/workspace/homelab` and `/workspace` (claude-jail); other operator repos are
      edited, fast-forwarded and pushed directly when clean; ask only before discarding or committing the
      operator's uncommitted changes.
- [x] second-jail-G2 — rule 2 over-applied to the hardware repo ("you can edit the hardware repo",
      2026-10-13). **promoted→** rule 2's list is homelab's records; other repos follow their own
      protocol (2026-10-26).
- [x] second-jail-G3 — invoked mid-session after an unpushed primary-seat commit; nothing handed it
      over (2026-10-13). **promoted→** "Invoked mid-session?" block: list prior writes/commits,
      finish under the old role or hand to the primary, then the rules start (2026-10-26).
- [x] second-jail-G4 — rule 3 says "open a PR, let the bot review" and not "arm it at open": #3684 was
      opened unarmed to hold the merge behind a maintenance window, and no review came for 25 min
      (2026-11-22; the reflex reads armed PRs only). Improvised: open the window first (a lease the
      background watch renews), then arm. Resight 2026-12-05 (#4175, #4181/#4182, same improvisation).
      **promoted→** rule 3: a merge that is a live act opens its window before arming (2026-12-06).
- [x] second-jail-G5 — rule 2 bars codeowner reads and shared writes, and the operator ordered acts
      by name anyway: an intake sitting (issue + label writes, 2026-11-29) and a codeowner read of
      #3873 (2026-11-30). Improvised both times: the typed order wins for that act. **promoted→**
      rule 2: an operator-named act is admitted for that act only; issue/label writes are not
      rule-2 records (2026-12-04, #4098).
- [ ] second-jail-G6 — sighted 2026-12-09 (#4247). Two repo gates rule 3 does not mention cost a CI or review
      round each: a Composition change needs a `Render-change:` line in the PR body (xr-render), and a new
      cluster-scoped object needs its sentinel baseline on master FIRST (iac-sentinel reads
      `policy/iac/exceptions/homelab.yaml` from its own master clone; #4249). Fix shape: a "PR-lane preflight"
      pointer beside the PR-lane recipe, not in this skill. Resight 2026-12-12 (#4406): a body said "needs a hand
      mgmt-tf apply" where the [management sentinel](../../docs/management-box.md) already says "inside the apply allowlist" — the preflight
      should name the sentinel's line as the source for "is this live on merge". Resight 2026-12-23: a clause-file change
      (`reviewer-git.yaml`) needs a replay change or a README note (ADR-103); a non-pin `.github/workflows/**` edit is
      refused in a PR, so it needs the operator's yes for a direct push up front.
- [ ] second-jail-G7 — sighted 2026-12-11: nothing says whether a hand `argo submit --from
      cronworkflow/island-intake` or `devbox run ring platform` is a rule-4 live act; treated as not
      (documented doorbells, no window). Resight 2026-12-11 (night feed, same reading). Same night: a Goal
      assembly merge that switches a loop member live (#4322) was treated AS a rule-4 act (window before
      the approval, closed after the first live read).
- [ ] second-jail-G8 — sighted 2026-12-11: `pkill -f 'pr-wait.sh 4322'` inside a background shell killed that
      shell (exit 144, the known pkill self-match); the close-out has no line on stopping one's own
      background waits.
- [ ] second-jail-G9 — sighted 2026-11-21 (skill-retro): rule 1's verb list ("never write, checkout, commit, stash or
      reset") does not name `fetch`; a second jail ran `git fetch` in `/workspace/homelab` per goal branch and
      reported it as a rule break. Fix shape: name `fetch` (ref writes are writes) or allow remote-ref updates;
      either way read with `git -C <clone>`.
- [ ] second-jail-G10 — sighted 2026-12-13 (second jail, Goal #4465): seat-built Goal children labelled `agent-fix` +
      `task/build` WITHOUT `agent/queued` were still queued by an island-intake sitting, and the loop built two in
      parallel with the seat (#4498 duplicate closed, #4505 merged). Improvised: removed `agent-fix` from the rest.
      Fix shape: the skill says leave `agent-fix` off seat-built children (or a seat-owned marker intake respects).
- [ ] second-jail-G11 — sighted 2026-12-22: rule 3 does not say whether a merge that only ADDS sidecar-read dashboard ConfigMaps
      (nothing rolls) is a live act. Improvised: no window, the reason in the PR. Fix shape: one line naming it as not one.
- [ ] second-jail-G12 — sighted 2026-12-23: `stack-lint` from a clone prints "green" with the cluster unreachable (no
      `tofu/kubeconfig` in a clone, every live row PROBE-FAILED). Improvised: `KUBECONFIG=/workspace/homelab/tofu/kubeconfig`.
      Fix shape: the lint exits non-zero when every live row failed; the clone recipe names the variable.
- [ ] second-jail-G13 — sighted 2026-12-23: a direct push runs its gates for up to 10 minutes and then loses the race when
      master moves (c998de0a5 needed two pushes). Same class as seat-card-G1: rebase right before pushing, expect the retry.

## seat-review

- [ ] seat-review-G1 — the red-by-design check (`pin-only-lint`) runs EARLY in `ci`, so every later
      gate is skipped and the PR carries no evidence for them; the skill's Limits only say the
      red-by-design check stays unrun. Improvised 2026-11-22 (#3652): a local `diff-ci` selects
      everything once `ci.yaml` changes (incl. report-only WAN gates CI never runs: 18+ min, no end);
      `gh workflow run CI --ref <branch>` (dispatch skips `pin-only-lint`) ran all gates in ~16 min
      and caught a `github-apps-lint` defect the subagent's diff read missed. Skill should say:
      dispatch CI on the branch, read the PR-only skipped steps against the diff, record both.
      Resight 2026-11-29 (skill-retro, #3869): handed over as red by `pin-only-lint` while the red gate was the
      ADR-103 ratchet replay. "Red by design" names every failed step and means only the guarded check.
      Resight 2026-12-27 (#5589): dispatched at the start; 50+ min on a busy pool, the hand-off waited. Promote.
- [ ] seat-review-G2 — dates 2026-11-21, 2026-12-09 (skill-retro): the scope line ("a change the bot cannot review
      … by design") made the seat refuse two legitimate uses until overridden: the reviewer rail latched for hours
      ("seat review, dont stop because of the latch") and a draft PR the bot skips. Fix shape: both join the
      description's triggers; the rule against routing around a reviewer that DID run stays.
- [ ] seat-review-G3 — sighted 2026-11-22 (skill-retro, #3627): the review read the diff and verified none of its
      runtime claims ("Did it check any of the facts?"). Fix shape: the prompt lists the PR's runtime claims (runs
      on a runner, needs no credentials, …) and marks each verified/unverified, as the subagent card's report does.
      Resight 2026-12-27 (#5589): the brief listed nine runtime claims this way; the review verified seven against
      source and found the one blocking defect in a script the PR did not touch (the Garage backup). Two dates: promote.

## seat-card

> Cross-cutting seat rules with no owning skill (README routing → `agents/jail-seat-card.md`).

- [ ] seat-card-G1 — dates 2026-11-20, 2026-12-08 (skill-retro): the wind-down bookkeeping push lost the race to
      master twice — a batch holding a non-bookkeeping commit made the pre-push gates run ~10 min; on 12-08 the
      operator overrode never-`--no-verify` ("Skip the checks, just push"). Fix shape (§How changes land): a local
      commit touching a non-bookkeeping path is pushed on its own when made, never in the wind-down batch, so that
      push stays doc-lint-fast; rebase-and-retry is the recovery; `--no-verify` stays operator-only.

## skill-retro

- [ ] skill-retro-G1 — sighted 2026-12-12 (the run itself). (1) `skill-retro-scan.sh`'s live-session skip used
      `find -newermt`, which bfs rejects silently — fixed by #4411. (2) Transcripts for 10-26 → 11-12 were gone: the
      7-week gap outran retention, so step 5 needs a cadence ("at least every ~3 weeks"). (3) The skill does not say
      stack-jail transcripts (`.claude-data-<stack>/`) are out of scope (they run stack skills with own ledgers).
