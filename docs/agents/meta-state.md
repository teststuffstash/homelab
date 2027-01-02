# meta-state — in-flight operator chains (tiny, transient)

One bullet per pending meta-coordinator chain with its NEXT concrete step; delete bullets when
done. **TICK-LOG carries history — this file carries ONLY what a fresh session must pick up.**
(Keep it short: a bloated meta-state is the token-waste a fresh `/meta-coordinate` bootstrap is
meant to avoid — and every design-agents corpus load pays it too: at 75 KB this file cost
~20k tokens per corpus session before the 2026-09-05 prune. A wind-down writes the PICKUP,
never the session's arc — that is TICK-LOG's.)

**`dig-explained: <Alert>[, <Alert>…] — <reason>`** is the ONLY line here the [deep dig](roles.md) (ADR-148,
`agents/deep-dig-select.sh`) reads as "this alert is explained"; a bare mention — the standing-alerts
list every wind-down writes — does NOT count (#2526, 2026-10-12: `RegistryMirrorDanglingLinks` hid from the
dig for days by being listed). Write the marker only when the cause is known; the reason rides into the dig's record.




## Live state (pruned 2027-01-01: every bullet re-verified live; evidence in TICK-LOG; the forward plan is the ROADMAP work map)

- **⚑ PICKUP 2027-01-02 (~16:10Z; the session's arc is in TICK-LOG §2027-01-02 and the drive log `.claude/skills/island-drive/logs/scan-2027-01-02.jsonl`):**
  1. **Gateway PR #5816** (`task` bounded at admission; only a real store fault is an outage — a security read's finding, reproduced): code reviewer round 2 and the
     specs reviewer's re-read pending on head `3317b745a`. The specs re-read of the previous head ended PARTIAL READ (22 rules marked; 15 only because
     `sessions.schema.json` changed). Partial again → split the schema's bound and pattern into a second PR. Until it merges, keep the trial's detail
     (`/home/node/.claude/research-2027-01-02/security-trial.md`) out of public docs; then add its result to `docs/spikes/security-review-in-the-loop.md`.
  2. **Codeowner reads, operator's word 01-02:** #5818 approved (it gates #5808 → #5809 → #5811). As they park, #5808, #5809, #5811, #5813: an Opus reader with
     the named slice in the #5818 record, approve the small, escalate the big. After #5808 lands, `.agents/review.md` needs the lens exception (direct push, `/seat-review` first).
  3. **Review island, Goal #5820** (`goal/5820-own-verdict`; the MAP row is on the base): #5821 merged into it, #5822 (the page) then #5823 (the component) queued.
     Seat acts: run `bash islands/review/scripts/ci.sh` at the assembly PR's head; right after the assembly merges, push the two `ci.yaml` steps + the `docs/ci.md` line
     (text in `/home/node/.claude/research-2027-01-02/sitting-3.md`); next scan same-patch work points at `REVIEW-OWN-SAMEPATCH`. After it: comparison (23 cases), shadow, switch-over — one Goal each.
     Owed: `harness-run.sh`'s page as a launch-intake input (ruling 4); the security reviewer's design sitting (`docs/spikes/security-review-in-the-loop.md`).
  4. **CI split (#5610 closed, PR #5798 + quickfix `750a9810a`):** not yet seen in a real run: a red suite, a cancelled `islands` job, the dead-`islands`-runner fallback.
     `AgentWorkerEgressDropped` fired 3× on 01-02 (homelab → `models.dev`, `api.osv.dev`): tool calls from rides (likely the replay suite reaching a real `opencode`,
     #5813 guards it; `lock-intake-lint.py` is ci-only) — the alert's benign list is what is stale.
  5. **Operator rulings owed from the 01-02 research:** #5673 and #5785 merged over 100 files without the `gate-change` lens — read after the fact / accept; specs
     findings on unchanged rows (#4109: two files recommend opposite answers); evidence publication for island spec roots (one decision for scan, launch, retro, intake);
     the half-answered parks #2601 #3162 #4030 #4110 (one question each in `/home/node/.claude/research-2027-01-02/record/`); #3772 = fix three stale README lines, close; #2555 = close (its alert is deleted).
  6. **Garage:** data volumes 200Gi, layout v8 (PR #5804). Oracle opens its quota PR; the 12-06 larger addition still needs bigger drives.
- **⚑ DO FIRST:**
  1. **#5021:** the launcher's 7-day watch ends 01-01 22:34Z, clean so far → close, after moving its 12-30 comment (a loop session exports its
     broker role for the `gh` wrapper; no `LAUNCH-` rule holds it) into the launch island's next spec leg. Revert = `LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=1`.
  2. **Retro:** the platform report of 12-28 was lost to a hung cell; the fix is merged (#5767, a deadline per cell). Read the Monday 01-04 05:00Z run: the
     cell deadline, and the first platform `publish` on the new code. `RetroReportOverdue` is hidden from the dig behind #3166, another series.
  3. **gaas thermostat is unavailable in Home Assistant since 12-25 ~15:30Z** (all its tuya_local entities), so burner hours do not count. The bill also
     needs the operator's `gaas_burner_kw` + `gaas_price_eur_per_kwh`.
- **⚑ Ride memory (#5739):** nine idp rides on the new envelope, no kill; agent ≤ 668/1024Mi, dind 2658/3072Mi once (#63), else ≤ 734. Read more
  docker rides on dashboard `ride-memory` before raising dind (3584Mi, a PR to idp-iac); then the operator's list of final shapes.
- **ADR-181 (hand-over), not yet seen:** a counted strike with its re-admission, the one-hour session limit, a `Pending` pod deleted by either scan.
  Operator's lane: `AGENT_LOG_DEADLINE_S` (30 min) in the old launcher gives up on a live ride. **#5130:** count on 2027-01-13 the worker
  sessions released `pod-gone` with no outcome (to 01-01: two, idp #60 r1 and #56 r4, minutes after the merge; none since); few or none → close, re-point `outcome.md`'s two `⚑ gap` flags.
- **Goal #4659, Production-leg open:** one reviewer and one coordinator session on rail opencode. Go's monthly window is at 0.78 of its 0.80 stop
  until 01-13; needs an explicit admission or the reset. Accepted at merge, nothing queued: the reviewer pod's command argument (~111 of
  128 KiB, no guard; past it every review stops; fix = `harness-run.sh` as a file); a coordinator `harness-death` strikes the model for
  the item's life. agent-coordinator's runtime smoke starts neither codex, opencode nor goose (operator lane).
- **`patch pods` for the loop accounts:** K8S-N12 in the private notes repo, committed, still UNPUSHED. Cheapest
  option: drop the relabel and the grant: their one reader, the old proxy, is deleted since 01-02 (#4822).
- **⚑ Substrate window (FU-319, ADR-180, `docs/management-box.md` §MB6):** orders 1–3 live in shadow; NEXT order 4 (`rollout-history.jsonl` +
  estimate), 5 (the `pending` readers), 6 (`MgmtSentinelLoopStale` first, then `mode: on`; first windows attended). One PR each, by a
  subagent briefed from §MB6.
  - **`MgmtSubstratePatchBehind` fires ~01-03 22:25Z for Cilium and Kubernetes.** Operator: do both attended bumps first (Cilium box row, `mode: shadow`;
    Kubernetes 1.36.8 = #5579), then ask how the alert should behave. **Never arm a Kubernetes bump.** #3056 (1.37.4) is on a lens HOLD
    (kubernetes#145006, apiserver memory).
  - #5578 (Renovate substrate lane): master merged in 01-01, conflicts settled; the operator arms it (re-run `renovate-lane-lint` first).
- **nx-02:** owed a boot with one drive absent, at the next natural reboot (operator). Operator decision: `garage_capacity` 360G on the 300 G pool
  (`ansible/group_vars/garage_backup.yml`).
- **⚑ LEVELLING SOONER (operator, 12-26):** levelling across subscriptions before the January baseline. Next: its design sitting, brief in
  #2977's 12-26 comment.
- **⚑ ANTHROPIC PROMO 2026-12-21 → 2027-01-04 ~00:00Z (4 PM PT on 01-03):** the anthropic meter fills at ~half rate. Exclude the span (or ×2) from any
  tokens→% fit; re-baseline from 01-04. Then: #2977's Fable multiplier refit (scope readings vs `claude_code_token_usage_tokens_total`, seat = `stack="jail"`)
  and the effort-per-role sitting (#3714). The 0.99 latch (#5498) stands.
- dig-explained: RegistryMirrorColdBlobAbandoned — short bursts of upstream blob fetches (docker.io CloudFront / mcr /
  ghcr) reset or slow while pods reschedule onto empty image stores; the rule working as designed, the blob-warmer is
  the fix leg (dig 12-05/12-13/12-21, all explained)
- dig-explained: KataSandboxOomKilled, RideMemoryNearEnvelope — homelab#5739: the five 2026-12-30/31 idp-system kills
  re-fired unnamed for 6 h on 12-31 12:21Z (the new Alloy stage re-read nx-01's kmsg-reader log); docker rides at their
  5 GiB envelope are the known finding, the fix is #5739 members 3 and 4. Drop this line when #5739 closes.
- **⚑ OPERATOR RULINGS OWED (recommendation first):**
  1. Goal verdicts. Waiting: #4305 on a live `noop-rerun --launch`; #3305 on a dashboard and its reader moves; #4714 not ruled; #818, #3586 parked for
     design sittings. Pre-read 01-02 (`/home/node/.claude/research-2027-01-02/goals/`): #5117 needs one answer (does the live launcher switch count as its production read? pre-read: yes);
     wait — #5256 (the 01-04 retro run), #5685 (01-06 23:42Z), #5725 (01-07 02:31Z), #5204 (one log read before ~01-06), #5046 (two short reads).
  2. `blocked-on: human` with no reply: #2601 #3162 #3772 #4030 #4110 #4109 (a batch ruling sitting).
  3. openrouter-operator#110/#111, security bumps red on `deps-pin-guard`: admin-merge #111 under ADR-154 / `exclude-newer` + `uv lock` / close.
     Unblocks the `ss_stamp_jq` legacy-arm drop.
  4. A fix-round ride keeps gating after its PR merges: cancel live rides at merge / a PR-state watch in the gate / accept.
  5. Small closes: PR #3147 (superseded by `islands/scan/`), #4362 (name an island), snippets#62/#63 (arm or close),
     circles-iac#213 (arm), sleep-iac#80 (close), oracle-fleet#926/#1154 (merged with `Refs` only, alerting), oracle-fleet#1195 (merged by #1212, still open).
  6. `INTAKE_DAILY_MAX=6`: accept the one-day wait / raise. `INTAKE_HOURLY_ISLANDS` += launch/retro: no while the cap binds.
  7. `fu-mint-gate` trial: keep / replace / remove. ADR-142 re-read (FU-293) is overdue.
  8. claude-jail#22's HIGH, the `platform` stack jail mounts homelab RW: accept as the documented exception / stop the mount.
  9. Spec-process mount for oracle: the launcher also reads `SNIPPETS_RELEASE=` / oracle adds a parseable line. Then retire the restated
     process text (homelab `.agents/fix.yaml`, oracle-fleet fix.yaml step 0).
  10. `IslandIntakeUnruledOld` (oracle): oracle-fleet#1197's hold ("after #1195") is over since 12-29: lift it and re-measure; class fix = a deferral
      writes `agent/blocked` + `blocked-on:`. #3166: retire the old Pushgateway group.
  11. One line each: the private security re-review's 84 untracked rows (one pointer FU beside FU-331); a `goal/**` create+delete rule; `lock-intake-lint`
      into stack `ci`; CronJobs without a PriorityClass (one PR); `imageMinimumGCAge` + bigger worker `/var` (FU-328); nx-02 incident lessons (park
      under FU-299); `sensor.plug_opnsense_power` fix / retire.
  12. From the drive: a Forgejo mirror repo for `tara-reference` (alert firing); the weekly report
      pod's two Secrets; #5400 + #5407 as one intake rule; #5437; oracle-fleet#1098; the upstream kata bug behind #5678 (unfiled).
- **⚑ OPERATOR-DIRECT: `ci.yaml` steps** for chart-revert-self-test, `uv-sync-retry-test.sh`, `meta-rotate-test.sh`, `garage-meta-seed-test.sh`,
  node-recreate-self-test, `registry-auth-test` (FU-330): each runs in diff-ci/pre-push only.
- **⚑ Old scan removal = Goal #5799** (base `goal/5799-scan-last-callers`): #5800 merged into the base; #5801 (the Sensor's [switchboard](../glossary.md)) riding, #5802 (janitor
  cron) after it. Their `agents/**` PRs park for the drive's codeowner read. Then #5535 (`graduated` leaves) once the Goal is in production. Operator's direct push:
  the stale comment in `agents/coordinator/reflexes-argo.yaml:36-42` (pin-guarded).
- **Retro switch-overs (#5020), one at a time:** after a clean platform `publish`: `collect`, then `prepare`.
- **Router (FU-297/FU-298):** NO other router edits until #5769 is in. Unproven live (#3539/#3528): "PASS carried from" on a bot update. 27.1 MAJOR
  trial on the drill VM (report-only) when offered.
- **idp handoffs:** four in `/workspace/.handoff/idp/inbox/` (12-23 ×2, 12-25 ×2); the operator has not ruled on order. One second-jail wind-down handoff
  unfiled: `/workspace/.handoff/seat/20270102-0056-specs-reviewer-idp-system.md`.
- **Unfiled, for the next intake:** a merge of master that clears a CHANGES_REQUESTED finding is still held (`islands/scan/specs/review-reflex.md:120`; draft
  issue in `/home/node/.claude/research-2027-01-02/digs/review-merge-only-reread.md`); the gateway's dropped per-session OpenRouter budget key has no operator ruling. #3825 stays open.
  From the 01-02 scan outage (drive log `loopfault` ×2): island intake writes `agent/queued` from a stale read; one item with two lifecycle labels stops a whole
  repo's scan and the pod log names no item. Old-reviewer faults read in source (`/home/node/.claude/research-2027-01-02/review/_SYNTHESIS.md` §9): the SLO gate never fires on a partly burnt
  budget (check which stacks are burnt BEFORE fixing: it starts parking), an unreadable file list reads as "no escapes", hand-titled merges give a false NO TERMINAL,
  `agents/pr-same-patch.sh` ignores whitespace. The sentinel's fail-open path rule is in the same file and is NOT for a public issue until fixed.
- **Spend attribution:** the operator runs a full design session first, build nothing before it (Goal #4714).
- **Second sightings 01-02:** `harvest/goal-open-funded` failed 12-30 and 01-01 the way `arbitrate/goal-child` flaked (parallel workers share one `/tmp` file; fix =
  a private `TMPDIR` in `islands/scan/tests/replay.py`, unfiled); `arc-uv-cache` share-manager again 12-27 00:46Z (an nx-01 drain). The twin CI runs are fixed.
- **The scans' GitHub App drain, cause read 01-02** (`/home/node/.claude/research-2027-01-02/digs/github-app-drain.md`): 12-30 = a self-ringing loop on `idp-system#56` (24 coordinator
  creations in an hour); 12-28 = REST refused 05:30–06:30Z, likely the retro's four parallel GitHub-reading subagents. No metric names the caller; no issue holds it.
- **nx-02 journald, cause confirmed 01-02** (`/home/node/.claude/research-2027-01-02/digs/nx02-journald.md`): 45.7 GB/day per boot SSD, 69–75 on 01-02, from tcpdump denials on every
  `router-wangate@9170` restart. The `network unix stream,` AppArmor rule is a no-op (identical policy); the file has the alternative. Apply in a window (live WAN gate's host).
- **First circles or sleep worker ride on the gateway is unobserved:** check that its pod got through the env pull (no exit 97).
- **Examined 01-02, fix not made** (files in `/home/node/.claude/research-2027-01-02/digs/`): `triage_outcomes.py` drops a `repo#n` PR ref (two lines in `norm_ref`); the dig runs on
  jq 1.6 in the coordinator image, CI tests it on 1.8.2 (latent); all four platform CNPG primaries sit on hp-01 with one replica each on m70s (lasting fix: a
  third zone with a `std` disk; a nine-step restore drill is in the file); gitleaks on idp-system `reqs/slice-1-mined` = 4 false positives (a path allowlist, idp's).
- **Open from the #2977 sitting:** RBAC Layer-1 rulings (CNPG `clusters` read, `workspaces.tf.upbound.io`, `ephemeralrunners`; janitor sweep 6
  script-or-drop); intake spend levers 2–4; FU-102 Read 1 (`/probe-read`, watermark `20261221T064350Z`).
- **Measurements:** ~01-04 count `uv-sync-retry:` lines in ARC CI logs (#4784; flock on Longhorn NFSv4.1 is impossible); #4783's skip path: read
  the receiver log the next time `AgentLoopWorkflowsFailing` fires.
- **Garage (FU-137).** NEVER RUN LIVE: the `garage-meta-seed.sh` peer seed (garage.md step 8). Owed: `diskSelector` on `longhorn-local-xfs` +
  `allow-empty-disk-selector-volume=false` (attended, `tofu/longhorn.tf`); the verbs as PreSync/PostSync hooks (`docs/garage.md`). Unobserved until the next
  main-root Talos apply: #4273's `needs-human` park, #4277, #4285. Oracle's questions: a research-ride route from intake (seat: no); a refused
  experiment stays `deferred (fact)` (seat: yes).
- `ImagePinDrift` = oracle-iac's arc-runner 2026.10.7 pins, notice owed. `ansible/controller-env` python313 lags ansible-core's 3.14, a router-class change.
- **Intake residue:** `intake-select.sh` keeps its own copy of the scan's `blocked-on:` grammar; no `wait: stalled` re-read kind; the intake skill's
  subagents write as the operator (`.claude/skills/intake/SKILL.md:72`); a transcripts-bucket row in `docs/intake/retro.md`; #3141 names no island;
  #4387 #4395 #4514 #4635 = the seat's intake-rules digest work.
- **Security contact LATER (no FU):** a single `security.txt` source + Expires/drift probe; Cloudflare Email Routing for the other domains'
  `security@`/`privacy@`/`abuse@`/`postmaster@`; teststuff.net DMARC `p=quarantine` → `p=reject` once the `dmarc@` reports show only Proton.
- **⚑ KARGO:** `kargo-write-guard` is still `[Warn, Audit]`: the Deny PR once the VAP audit reads clean (no Prometheus series shows it). #2798 → FU-318 (c).
- **wk-metal-04 (Big Data):** the CPU x16 slot stays EMPTY (corrupts data: #2926 #2928 #2931). MX500 at ~35 % used (attr 202; no alert watches it).
- **Host-side, unreadable from the jail:** pop-os `~/.talos/config` may hold the pre-rotation identity (FU-264); pve's "Restore on AC Power Loss" was
  reset by the CMOS clear (a monitor visit or plug-pull test; the x16 NVMe test-fit rides the same visit); laptop3 + opnsense Tuya plugs are unplugged,
  their stale alerts are firing.
- **⚑ UNOBSERVED FIRSTS (read when they happen):** first ride with `/corpus` (ADR-135); first oracle closeout under `.agents/closeout.md`; first
  `CronJobNotSucceeding` on `filesystem-trim`/`gc-mirrors` (21-day threshold); #1942's origin serve-time check (oracle's); first provider MAJOR
  merged on the lens alone (e1748261); a ci-runner recreate that ends with no seat close (12-30/31's needed one, fixed by #5734).
- **⚑ UNBUILT, NO HOME YET (single sightings, detector-first on a second):** `KubeJobFailed` fired 45 series in the 09-16 window (adding it to
  `DECLARED_ALERTS` rejected as too broad); the registry exposes no scraped metric; the reviewer exit-contract keys a merge head differently from its
  standing-aside (false NO TERMINAL); Alertmanager ×2 waits on duplicate-safe receivers; `devbox run` rewrites `devbox.lock`, restore it after each run.
- **⚑ DESIGN INPUTS WITH NO OTHER HOME (operator: not FUs):** drainage-economics clause 2, the nice-to-have pile is corpus-session batch work, no
  new machinery; banked, the operator's own "not yet": an AUTOMATED corpus read on codeowner-parked BLOCKING issues, revisit if parked-PR volume
  freezes dispatch.

## Durable warnings — EVICTED (S4 #765, 2026-08-23)

The section's content moved to its proper homes; this pointer is all that remains:

- Probe & triage discipline (absence-is-fake, deploy-silences-`for:`, info-suppressed,
  counter-vs-throughput, green-surface, bypass actors, written-is-not-applied,
  one-spec-page, operator-lane PRs) → **`docs/runbook.md` §Meta-session probe & triage
  discipline**.
- Shell/tool gotchas (jail shell is bash, `--body-file`, `gh --jq`, `gh pr view` merged, python3
  yaml) → **`agents/jail-subagent-card.md`** (applies to the seat too); pipe-filter-push →
  CLAUDE.md §lanes; apostrophe-in-jq → mechanized in `prompt-transport-lint`.
- goal/-prefix arming → `docs/agents/issue-authoring.md` §Base (was a duplicate);
  label caps + branch-rename-closes-PR → same doc; two-readers → **FU-178**; the
  agent-runtime-fixer-lane status note was stable news and is dropped (the
  reviewer.enabled platform trap survives in the runbook bullet).

## Re-arm on a fresh session

⚑ **Per-SESSION-TYPE since 2026-08-19 (operator direction, the watches-for-codeowner-sessions
sitting).** Both jail session types — the mechanical MAINTENANCE session and the CORPUS session
(design-agents corpus loaded: codeowner reads + FU build + subagent waves) — arm the SAME
standing set below; what differs is cadence and the act rule:

- **ONE [STINT](chainless-redesign.md) PER CORPUS SESSION (operator rule, 2026-08-20).** The corpus bootstrap
  (measured 300–350k cache-creation tokens per load, 2026-09-03/04 — `session-ctx.sh --big`)
  costs only ~6–10 turns' worth of high-ctx re-reads, while every turn re-reads the WHOLE
  context at 0.1× — so at ctx ≥ ~500k a NEW stint always starts a FRESH session (break-even
  turns ≈ 470k / ((ctx−400k)×0.1): 500k→~47, 600k→~23, 800k→~12; a real stint is 150–300+
  turns and stints EXPAND). Trailing work of a few dozen turns may stay warm. Measured basis:
  the 2026-08-19 night session — 459 turns, 275.8M cache-read = ~92% of spend.
- **Ctx wind-down (operator, 2026-08-19): end ~50k tokens BEFORE the context cap — never ride
  into compaction** (a compacted corpus session is no longer a corpus session; a fresh one
  bootstraps from this file + TICK-LOG by design, mid-stint included). Measure with
  `bash scripts/session-ctx.sh` at heartbeats once past ~½ window; at the threshold run the full
  wind-down ritual regardless of in-flight work.
- **Cadence**: the corpus session's heartbeat runs UNDER the ~1h Anthropic cache TTL —
  **2700s**, not 7200 — so the belt that catches a stall is also what keeps the big context
  cache-warm (a wake within TTL is a ~0.1× cache read; past it, a full re-read — the Part A″
  arithmetic, [observability-and-retro.md](observability-and-retro.md) §Part A″). Maintenance
  sessions keep 7200s (light context, cold wakes are cheap). An expected wait past the TTL with
  nothing in flight = WIND DOWN deliberately (write the pickup, **push the batched direct
  commits — ONE master push through the githooks/pre-push lint gate, the 2026-08-30 batch
  rule (seat card §How changes land)** — kill monitors by process, run jail-transcripts-sync,
  exit).
- **Act rule**: a watch event outside the session's type is RECORDED for the other type (board /
  a meta-state row), never acted on — design-shaped events don't get improvised without the
  corpus (the /design ruling applied to watch events); agents-lane events don't derail a
  mechanical sweep.
- **Subagent waves**: the standing set is the level-triggered layer; ad-hoc per-PR watches are
  edge triggers on top and must cover EVERY terminal (new changes-requested, CI-red, breaker
  labels — not just merge). A subagent granted the PR flow owns its own cycle
  (`agents/jail-subagent-card.md`); the seat hears terminals only.

- **meta-events loop (REQUIRED, replaces the standalone needs-meta arm)**: `Monitor` (persistent)
  `bash agents/meta-events.sh` — the FU-166(b) consolidated 120s edge-detected loop (needs-meta
  absorbed as a source via `--once`, + goal-thread User comments, aggregated alert set, doorbell
  famine gauge). Cold state re-emits the standing set = the fresh-session bootstrap view. The
  SEATPR source is the anti-stall piece for seat PRs (PR#568 sat changes-requested overnight on
  2026-08-18 with only an ad-hoc watch armed — the standing set would have surfaced it in ≤120s).
- **needs-meta watch (legacy standalone — do NOT double-arm beside meta-events)**: `Monitor` (persistent) `bash agents/meta-needs-attention.sh`
  — unreviewed platform PRs, `agent/blocked` issues, unlabeled>24h, AND (clause 4, 2026-08-08)
  stack-repo codeowner parks (bot-approved+green+REVIEW_REQUIRED on oracle-fleet/circles — it
  caught circles PR#54 on its first pass; oracle PR#217 had sat 17h). ⚠ verify by process AFTER arming
  (`ps aux | grep NEEDS-META` for an inline variant, the script name for the script one — an
  absence is a claim about your grep, proven again 2026-08-08 05:00Z).
- Backstop heartbeat: `Monitor` (persistent) `while true; do sleep 7200; echo "META-HEARTBEAT:
  sweep due"; done` — **2700 on a corpus session** (the per-type cadence rule above) — every
  sweep runs `bash agents/meta-throughput.sh` FIRST (queue-vs-movement; a THROUGHPUT-STALL line
  is an incident, not calm — 2026-08-09 operator catch), then
  `bash agents/meta-alert-crosscheck.sh` + the board/chain check against this file, then
  `bash scripts/jail-transcripts-sync.sh` (the §A1 jail leg, PR#580 — best-effort, loud skip
  while unreconciled; also run it once at wind-down).
- Handoff watch is NOT standing (operator 2026-08-09: special case) — arm `bash
  agents/meta-handoff-watch.sh` only on rollout days / when a stack jail is known active;
  `/handoff` processes the inbox on demand.
- Loop watches (`agents/meta-watch-loop.sh` per stack) are OPTIONAL rollout-time tools now —
  expect ~10 routine events per real signal (operator 2026-08-08: "too many monitors").
- Probe hygiene: probes in SCRIPT FILES, dry-run under the real interpreter; watch the FAILURE
  signature explicitly; `PROBE-FAIL` over silent empty state. Monitors survive `/clear` and are
  invisible to TaskList — find leftovers by process and kill before re-arming.
