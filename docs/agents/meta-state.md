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




## Live state (pruned 2026-12-22 — every bullet re-verified against GitHub/the cluster/the box by 6 read-only subagents that day, evidence in TICK-LOG 12-22; history is TICK-LOG's; the forward plan is the ROADMAP work map)

- **⚑ PICKUP (2026-12-30 ~22:45Z — rename-leftovers / idp-iac fixer session).** Armed, not merged at stop: homelab #5710
  (rename leftovers), #5715 (gateway + git-broker grant for `idp-iac`, closes #5714 → unblocks idp-iac#13's ride), #5716
  (idp provision bounds + `specs.idp` ReferenceGrant; must merge BEFORE idp-iac#14). idp-iac#15 merged (idp-iac is a fixer).
  #5711 merged 21:48Z → the box recreates both runners: read its ticks. OWED after idp-iac#14 creates
  `idp-system/idp-specs-s3`: a one-row PR to `scripts/github-secrets-sync.sh`
  (`teststuffstash/idp-system | idp-system | idp-specs-s3 | writer | SPECS_S3`), then the operator's host sync
  `--repo teststuffstash/idp-system`. Then trim the rename-leftovers bullet below (lines "Rename leftovers").
- **⚑ PICKUP (2026-12-30 late evening — launch session; arc in TICK-LOG).**
  - **Goal #5685** (launch; ten children #5686–#5694 + #5698 the dashboard, queued, rung 18:5xZ): watch the rides. #5688/#5689
    wait on #5687, #5692 on #5691, #5698 on #5686. #5694 must be on master before #5535 drops `graduated`.
  - **PR #5695 (ADR-181, dispatch handed over or held) — round 5 pending, NOT merged** (head `cc27509b9` pushed 12-30 ~22:40Z;
    `ci` slow, the branch falls BEHIND while the Goal's rides merge). Operator chose option B on round 4's first finding:
    the pod starts the launcher (`coord_supervisor`), the session calls `$COORD_LAUNCH`, sees a refusal or defer with the
    launcher's exit code, and ends once the worker pod exists. Also in: the `Pending`-over-an-hour delete in the island's pod
    stage AND the old janitor; fixtures `coordinator-handover`, `coordinator-handover-compose`, `session-pod-janitor`.
    Next: `bash scripts/pr-wait.sh 5695 --repo teststuffstash/homelab`, fix findings in the PR (clone: scratchpad `coord-fix`,
    or re-clone the branch). After merge read the first coordinator pod log with `→ handed over:` and its ride's outcome
    reported from that pod; then close #3967 and #4398. Reviewer's operator-lane note, unfixed: `AGENT_LOG_DEADLINE_S`
    (30 min) in the old launcher gives up on a live ride.
  - **#5130:** re-ruled `blocked-on: pr=5695`; after the merge count worker sessions reaped with no outcome for 14 d.
  - **#5678:** both experiments posted (the iptables rule lets one packet through; `initcall_blacklist=ptp_kvm_init` as a pod
    annotation gives zero drops, clock +44 ms/h). The 05:00Z launch sitting should cut it as one ride to master; check it did.
    Upstream kata bug unfiled: the operator's, another session.
  - `intake-git.yaml` lists idp-system (pushed, synced); first token with it after 18:58Z — read the 12-31 05:00Z idp sitting.
- **⚑ PICKUP (2026-12-30 ~11:40Z — Goal #4659's assembly #5673 is on master and deployed; arc in TICK-LOG 12-30).** Also merged:
  #5658 (FU-171 launcher half), #5667, #5676; #5570 pushed direct (`harness-run.sh` in the replay ratchet lists).
  - **No session has run on the new launchers yet.** Read the first reviewer and coordinator session after 10:45Z (pod log:
    the `harness-run` arm, the outcome line, the coordinator's own-pod rail relabel) and the first lane runs (responder, the
    12-31 03:30Z dig). Gateway is on `2026.12.30-g932cabb7ba4d`, 2/2.
  - **#4659's Production-leg is open (a switch-over Goal: no validated label until it is read):** one reviewer and one
    coordinator session on rail opencode. Go's monthly window stood at 0.78 of its 0.80 stop (resets on the 13th), so it needs
    an explicit admission or the reset. goose is not expected to fire (#5665, #5666).
  - **Accepted at merge, nothing queued:** (a) the reviewer pod's single command argument is about 111 KB of the 128 KiB
    limit with no size guard — past it every review stops; the durable fix is `harness-run.sh` delivered as a file;
    (b) a coordinator `harness-death` strikes the model for the item's whole life and repeated deaths end in a
    `cells-exhausted` defer no script reads; (c) #5672 (a lane session at its wall clock loses its answer).
  - **`patch pods` for `agentstack-loop` (five stacks) and `agent-coordinator` is live, accepted by the operator with no
    mitigation in place.** Written up as K8S-N12 in the private notes repo's December security review (committed there,
    unpushed). Its cheapest option: drop the relabel and the grant — only the old proxy reads that label (FU-270).
  - **Seen once, cause unknown:** the updater's merge into #5658 started two `pull_request` CI runs for one head; the
    cancelled one kept the required `ci` rollup red until re-run by hand (`gh run rerun`).
- **⚑ PICKUP (2026-12-30 ~04:50Z — dig changes live, `e2e` → `system-test` done in four stacks; arc in TICK-LOG 12-29 → 12-30).**
  Everything opened is merged: homelab #5640, #5653, #5656, #5659, #5664, #5663; oracle-fleet #1215 + #1217–#1224; circles #165;
  idp-system #53; tara-reference #7. Rulesets require `ci` + `system-test` on those four (read back live 12-29).
  - **Read the first dig run with both changes (12-30 03:30Z, `s3://agent-transcripts/homelab/dig-2026-12-30/`):** did it re-test a
    quiet recurring alert, and did a session use the `prior` findings in its brief. Not read yet. #3825 stays open for the third
    audit recommendation (the reads the dig lacks); #5403 landed as #5667 (12-30), so the 12-31 03:30Z run is the first with the
    per-(alert, subject) count: expect a full night (4 groups, the cap), three second digs and three lost holds — #5403's accepted cost.
  - **Loop gaps seen while shepherding the oracle series (no issue filed):** (a) the review scan does not re-read a PR whose only
    change since a CHANGES_REQUESTED is a merge of master (`reviewer-session.sh` `content_moved` = `merge-only`) — a stacked PR
    whose earlier parts merged stays blocked until a non-merge commit lands; (b) the specs reviewer blocks on older check-10 gaps in
    unchanged rows of every touched rule, and a comment-only edit to a labelled test file touches all its rules.
  - **Rename leftovers, none blocking:** `docs/patterns/kind-ci.md` still teaches `<stack>-e2e-` cluster names; the runner VMs'
    kind janitor (`tofu/templates/ci-runner-cloud-init.yaml.tftpl`) lists no idp-system or tara-reference prefix (oracle-fleet and
    circles kept their old cluster prefixes on purpose so it still matches); homelab's own `tests/kind-kargo/e2e.sh` and the
    env-card "docker-backed e2e gates" line keep the term; circles `goal/17-p0-mvp` needs master for the renamed job.
    `CONTEXT.md`'s "≤5 E2E tests" KEEPS the term (operator 12-30: true end-to-end, matching the glossary row).
  - **Seen, not examined:** gitleaks hits on idp-system branch `reqs/slice-1-mined` (`mined/slice-1/quote-check.md`); the dig
    harness runs on jq ≥ 1.7 while the coordinator image ships 1.6 (one rider case failed under 1.6 + a non-UTC TZ);
    `triage_outcomes.py` ignores a finding's own PR field; `responder-behaviour-test.sh` asserts the admitted-stack set (an
    admission-seam leak into the responder); the dig slice has no recipe for reading stored findings (`devbox run garage-s3 …`).
- **⚑ PICKUP (S9 class-6 automation, FU-319 / #1988; wound down 2026-12-27 ~22:15Z).** Rulings: memory
  `substrate-upgrade-cadence`, ADR-180, `docs/management-box.md` §MB6 Rulings 1–10. Cluster: Talos v1.14.8 14/14, CNPG operator
  1.31.0 (#5439, with the new PreSync backup hook #5594), wk-01/wk-02 at 8 cores, nx-01 `kexec: false` (its cold-reboot effect is
  untested until its next reboot).
  - **Substrate window: build orders 1–3 are merged (#5592, #5593, #5596) — classifier, slot + calendar + cron lint, shadow status
    + ledger + metrics + alerts; seen live on the box 12-27 22:11Z (#5579, #3056 `would hold … attended`). Nothing is held yet. NEXT: build order 4** (the per-sync record `rollout-history.jsonl` and the
    estimate), then 5 (the `pending` exception in the four review predicates + `pr-wait`, the scan's PR cap, the updater), then 6
    (`MgmtSentinelLoopStale` first, then `mode: on`; first windows attended by an open seat session). Each as one PR by a
    subagent briefed from §MB6; the row's own proof is in the build-order table.
  - **Operator, 12-27: "we do k8s and cilium and then decide the alerting"** — `MgmtSubstratePatchBehind` (new in #5596) will
    fire ~a week after its series appears for Kubernetes and Cilium; do the two attended bumps first (Cilium 1.20.x patch through
    the box row, still `mode: shadow`, #5575; Kubernetes 1.36.8 = **#5579** DRAFT via `talosctl upgrade-k8s` in a window), then
    ask the operator how that alert should behave. **#3056** (1.37.4 DRAFT, `major` + `major/awaiting-human`) is on a lens HOLD:
    kubernetes#145006 vs our apiservers at ~4.8–5.0 GiB of a 5000 MiB GOMEMLIMIT. **Never arm a Kubernetes bump.**
  - **#5578** Renovate substrate lane: NOT armed; needs a merge of master first (#5593 and #5596 touched `scripts/diff-ci.sh` and
    `docs/renovate.md`); the operator arms it — by ruling 4 it proposes on the window's own Saturday.
  - **Galaxy (503 since 12-26 ~21:00Z): TEMPORARY `hostRules` + `pruneStaleBranches: false` in `.github/renovate-global.json` —
    remove both when `https://galaxy.ansible.com/api/` is 200 again** (nothing reminds anyone). The package cache (#5589) is live
    and proven for save/restore; stale-on-outage serving is unproven.
  - Rescuer: `docs/spikes/rescuer.md` (#5595) — the last non-deterministic step of a dependency upgrade; operator: deterministic
    part first, nothing to build. FU-336: responder / deep-dig briefs vs real access — per-grant rulings owed (the dig's
    cluster-wide exec and ConfigMap writes first); `agents/kube-reads.sh` prints the write grants since #5598, not yet seen in a
    live brief.
  - Unexamined: `DiskHealthCounterUnrepresentable` nx-01 nvme0 `media_errors` (12-27 08:50Z); `OpnsenseConfigUnattributedRevision`
    `(root)` (08:46Z); all four platform CNPG primaries sit on hp-01 after the operator roll; a plugin restore on CNPG 1.31 is
    untested; four older idp handoffs (12-23 ×2, 12-25 ×2) in `/workspace/.handoff/idp/inbox/` — operator not yet ruled on order.
  - Scratch clones kept under the session scratchpad for the open PRs only: `renovate-substrate`, `rs2` (#5578), `k8s-bumps`
    (#5579, #3056).
- **⚑ PICKUP (2026-12-28 — nx-02 recovered 21:55Z after its boot SSD's THIRD drop; root + swap now LVM raid1 on two drives).**
  #5629 (runbook §nx-02's boot mirror) merged 12-29 11:39Z on the operator's word. Open decision (operator): `garage_capacity` 360G on
  the 300 G pool (`ansible/group_vars/garage_backup.yml`) — lowering it is a live layout change.
  Done 12-29 (window `seat-1798530161-3246`): the 480 G leg pulled hot, root stayed writable; no TRIM reaches either drive behind
  the SAS3008 (fstrim trims 0 B); a secure erase took the 480 G from 49 to 480 MB/s writes; mirror rebuilt 08:06Z. The backup target (`local-lvm`,
  CT 220) is on a mirrored 300 G pool since 12-29 10:03Z (window `seat-1798532565-8757`). The 960 G pulled hot 10:31Z, mirror back in a
  minute (window `seat-1798540226-9417`). Raw ATA TRIM reaches the 960 G; its sustained write floor (~10 GiB fast, then
  ~39 MB/s) is the drive model's own. Owed: a boot with one drive absent, at the next natural reboot (operator). nx-01's 12-27 slot-0 loss
  keeps the shared backplane a candidate. `docs/incidents/2026-11-20-nx-02-boot-disk.md` §Recurrence 2026-12-28.
- **PICKUP (2026-12-23 — nx-02 recovered 13:56Z, router back on it 14:09Z, all backups archiving).** Owed: REPLACE the boot SSD (the
  same drive has left the bus twice, 32 days apart; a mirror is lesson 2) and CPU headroom for a wk-04 outage (lesson 6):
  `docs/incidents/2026-11-20-nx-02-boot-disk.md` §Recurrence 2026-12-23.
- **⚑ PICKUP (2026-12-27 — Goal #4659, every caller on every subscription).** #5554, #5555 merged into the Goal branch.
  #5553 CLOSED 12-27: image `agent-coordinator:2026.12.27-ge0860651e925` (agent-coordinator#40, pin #5600) carries
  opencode (the `-baseline` build) and goose; one tool call each from a pod on `hp-01` (no AVX2) on a gateway session.
  #5556 dispatched 12-27 ~22:55Z; #5557 and #5558 follow it in order — check they ride. #5599 (spec page for
  `islands/intake/scripts/sitting.sh`, admission first; operator: "page first") rides as a Goal child; #5559 waits on it
  (`blocked-on: issue=5599`) with two open points for its re-read (the lens's tool bound on codex; background subagents
  in one codex session). Still owed: #5570 (the `ci.yaml` ratchet line, operator lane, before or at assembly); the
  workflows' runtime smoke in agent-coordinator starts neither codex, opencode nor goose (operator lane).
- **⚑ LEVELLING SOONER (operator, 2026-12-26):** the gateway's levelling across subscriptions is wanted before the January
  baseline, and instead of putting opencode first for workers (declined). Next: its design sitting, brief in #2977's 12-26 comment.
- **⚑ ANTHROPIC PROMO 2026-12-21 → 2027-01-03 (operator, verbatim):** "As a holiday gift, you get up to 2x usage until
  Jan 3, 4 PM PT, plus a limit reset to use by Dec 25, 9:59 AM GMT+2. Usage limits and terms apply." / "Your usage goes
  twice as far until Jan 3. What you've used so far stays on the bar, and it fills half as fast from here." EFFECT on the
  gateway's numbers: the anthropic rail's utilization meter fills at ~half rate per token until 2027-01-03 ~00:00Z (+ a
  one-off reset by 12-25 07:59Z) — `gateway_subscription_utilization{rail="anthropic"}`, the latch (0.99 since 12-25 #5498, standing; the operator wants no revert), and any
  tokens→% fit read in this window are NOT baseline. The reset was USED 12-23 ~16:15Z (0.98 → 0;
  #5005 merged). The #2977 ~12-28 read (Fable multiplier refit from scope readings
  vs `claude_code_token_usage_tokens_total`) and the "week of baseline numbers" for the effort/levelling sittings must
  exclude 12-21 → 01-03 or correct ×2; re-baseline from 2027-01-04.
- dig-explained: RegistryMirrorColdBlobAbandoned — short bursts of upstream blob fetches (docker.io CloudFront / mcr /
  ghcr) reset or slow while pods reschedule onto empty image stores; the rule working as designed, the blob-warmer is
  the fix leg (dig 12-05/12-13/12-21, all explained)
- **⚑ OPERATOR RULINGS OWED (2026-12-22 cleanup; evidence TICK-LOG 12-22 — recommendation first):**
  1. Goal verdicts — RULED 2026-12-23 (evidence: the sitting's live reads, TICK-LOG 12-23): 19 of 26 validated (10
     nothing-deploys at assembly; #3874 #4140 #3574 #3118 #3300 #4571 #1302 #4409 #3803 on production reads). Seven stay
     `goal/post-launch`: #818 and #3586 PARKED — each wants its own design sitting on why it never took off (818: teeth
     never fired, dial never rendered; 3586: 3 experiments vs 300+ `Experiment: none`); #3305 waits for a dashboard of
     its reads first (the policy.json list / benchmarks.json removal its Production-leg names also never shipped);
     #4714 not ruled — "the agent dashboards need more work, maybe not with this goal"; #4465 HOLD for a full-node
     drain of a node hosting a gateway pod (none on 12-23: no maintenance, agents busy), then archive FU-271; #4305
     HOLD for its acid test, a live `noop-rerun --launch` dispatch; #4638 re-read `session-released` after
     2026-12-30T14:40Z.
  3. 9 `blocked-on: human` asks with no reply and no seat record: #2601 #3162 #2182 #3772 #3967 (#4398 waits)
     #4030 #3714 #4054 (#3145 waits) #4540 — a batch ruling sitting (rec) / back to intake / leave.
  4. openrouter-operator#110/#111 — armed security bumps red 46 d (`deps-pin-guard`: lock delta not pin-only;
     Renovate re-locks virtualenv every 1–3 d, now 21.19.0): admin-merge #111 under ADR-154 (rec) / `exclude-newer` +
     `uv lock` / close and let Renovate re-raise. Unblocks the `ss_stamp_jq` legacy-arm drop (+ its fixture).
  5. oracle-fleet#1195 — the change is built on `fix/issue-1195-search-time-budget` (c2ef561), three rides refused at
     the in-pod e2e by kata guest disk errors; = #4110's class (unruled since 12-05, with #4109): a human opens the PR
     and lets GitHub CI judge e2e (rec) / rule #4110 first.
  6. A fix-round ride keeps gating after its PR merges (oracle handoff 12-14, answered in `oracle/done/`):
     `pr-open` step 3/6 cover calls after the merge; a gate already RUNNING is never cancelled — loop component,
     stop-and-ask: cancel live rides at merge (coordinator/merged-closeout) / a PR-state watch in the gate / accept.
  8. Small closes, rec in brackets: #1237 (close, superseded by #3714), #3424 (close, children done),
     PR #3147 (close — the pilot is superseded by `islands/scan/`; check its comment-author trust note has an owner),
     #4362 (name an island so intake sees it), allure-behavior-snippets#62/#63 (arm or close — unarmed get no
     review), circles-iac#213 (deploy-bot PR approved 12-04, never armed), sleep-iac#80 (conflicting since 08-30, armed;
     close), oracle-fleet#926/#1154 (`agent/review` though their PRs merged with `Refs` only — the oracle loop's;
     oracle's worker PR template should use a closing keyword).
  9. `INTAKE_DAILY_MAX=6` binds (32 `hold: daily cap` lines in 7 d): raise / accept the one-day wait (rec, during the
     promo meters are not baseline). `INTAKE_HOURLY_ISLANDS` += launch/retro: rec no while the cap binds.
  10. `fu-mint-gate` trial: keep permanently (rec — new FUs fell ~100/month → ~13/month, not all its doing) / replace
     / remove. ADR-142 re-read (FU-293) is 8 weeks overdue.
  11. claude-jail#22's HIGH — the `platform` stack jail mounts homelab RW (can rewrite host-run helpers/kubeconfig;
     the launcher only skips its bot token): accept as the documented exception (rec; CLAUDE.md carves it out) / stop
     the RW mount. `games`/`kindergarten`/`school` are still mono aliases (bots apply once launched scoped).
  12. Spec-process mount for oracle: `sp_pin_version` parses only `SNIPPETS_WHEEL=…/releases/download/v…`; oracle's
     pin is `SNIPPETS_RELEASE=` + a `file://` wheel → oracle rides reaching `specs/` get no spec process (code read,
     not Loki-confirmed). Launcher also reads `SNIPPETS_RELEASE=` (rec) / oracle adds a parseable line. Only then
     retire the restated process text (homelab `.agents/fix.yaml:125`, oracle-fleet fix.yaml step 0).
  13. `IslandIntakeUnruledOld` (oracle) latched 7.5 d: today's oracle sitting ruled oracle-fleet#1197 `deferred` on your
     body hold ("re-measure after #1195 lands"; #1195 `agent/blocked` since 12-15) and a deferral writes no label —
     intake writes `agent/blocked` + `blocked-on: issue=1195` for held items (rec, fixes the class) / lift the hold /
     the alert skips held inputs. #3166 (old oracle retro group, last success 08-17): retire the Pushgateway group
     (rec) / run it / leave to #3715.
  14. Others, one line each: #4765 A/B/C (the latch's dead Go id); route the private 2026-12 security re-review's 84
     untracked rows (rec: one pointer FU beside FU-331); `goal/**` create+delete rule with homelab-intake as bypass vs
     accept; `lock-intake-lint` into stack/platform `ci`; 12 CronJobs lack a PriorityClass (`cronjob-needs-priority`,
     was 10; rec one PR); FU-328 next-2 (`imageMinimumGCAge` + bigger worker `/var`); nx-02 incident draft §Lessons
     (rec: park under FU-299); `sensor.plug_opnsense_power` meters Big Data? (stale 6 d, not ~56 W) fix / retire.
- **⚑ OPERATOR-DIRECT: `ci.yaml` steps** for chart-revert-self-test, `uv-sync-retry-test.sh`, `meta-rotate-test.sh`,
  `garage-meta-seed-test.sh`, node-recreate-self-test, `registry-auth-test` (FU-330) — each runs in diff-ci/pre-push
  only (0 matches in `ci.yaml` on master; `github-mirror-test` is the positive control).
- **⚑ PICKUP (2026-12-26 — router MASTER legs; FU-297/FU-298; operator: NO other router edits until done).** Firmware is
  DONE: leg `on` (#5552), nx02 26.7.5 → 26.7.11p3 attended 19:22–19:33Z, both nodes on 26.7.11p3, daily timer running.
  Left, in order: (1) read the 12-27 04:42Z pass (expect `current` on both nodes); (2) converge `master: on`
  (`apply_ansible.opnsense.master`) — FLIPPED 12-29 (#5645; the uncertain-toggle STOP #5641); two attended box passes CONFIRMED the same day (#5646 16:12Z, #5642 18:22Z); (3) FU-298 (a) pin
  `oxlorg.opnsense` 26.7.11 + drop the `raw` neighbours; (4) a few days of `state-mismatch` reads on the new pf
  (GitFetchStalls 0 in 24 h) → then router fix (a) `no-sync`. **(4) is READ (#5613, 12-28; #5628 records it in `router-move.md`):** it still climbs on 26.7.11p3
  (+59,515 in 10 h, three episodes under CI-ride load, each of five stalls follows a jump). Fix (a) is ON THE PAIR since 12-29 18:36Z (#5642) as a TEMPORARY workaround — the cause is FreeBSD PR 298646 / opnsense/src#327, not in 26.7.11 (router-move.md; removal in FU-297). OWED: the `state-mismatch` read across a CI-ride burst with the rules in (baseline 7,572 at 18:37Z; `/var/tmp/pfdiag` on both nodes, counters + pfsync capture, self-stops ~17:14Z 12-30 — read it, then `rm -rf` it), then close #5613. (3) waits on Galaxy (503 all of 12-29): branch `fix/oxlorg-opnsense-26-7-11` is pushed, no PR, untested;
  it is TWO rules (LAN-in + WAN-out leg).
  Facts: maintenance persists across reboot (`rc.syshook.d/early/90-carp`); one CARP vhid, nx02 advskew 0 / pve 100,
  preempt 1; both nodes 11/11 BGP. Unproven live (#3539/#3528): "PASS carried from" on a bot update. 27.1 MAJOR trial
  on the drill VM (report-only) when offered.
- **⚑ PICKUP (2026-12-26 ~08:45Z — island drive STOPPED on the operator's word at 96 % weekly usage; reset 22:00Z).** The loop runs on alone,
  nothing of the drive's is in flight. Logs `.claude/skills/island-drive/logs/*-2026-12-25.jsonl`. The gateway board read needs
  `--title-re '^(post-launch: )?(Goal: )?gateway' --prefix gateway/ --ns homelab`. Launch comes first; retro gets no new work (operator 12-25).
  - **Scan: all five stacks are on the new scan** (#5502 #5517 #5518 #5519), clean 05:00Z → 08:26Z. Watch to 12-27 05:00Z:
    `scan_island_member_erred{member="scan",impl="new"}` 0. **Revert** = the stack's name out of `SCAN_ISLAND_STACKS`, `islands/scan/bin/member.sh`.
  - **The old scan goes completely (operator 12-26, #3448):** #5534 (router without the `graduated` test) was riding at 08:26Z. Then the drive's
    switch: point the Sensor's [switchboard](../glossary.md) at the island's, not started for rings that carry `loop_ns`; then drop `graduated` from the claims,
    Composition, `stacks.json`, readers. One scan Goal with the missing daily janitor run; add to it: `major-handoff.sh` called with no
    repository pushes a group `global` that no later run clears (log, 12-26 08:3xZ).
  - **Launcher: the island's launches every worker ride since 12-25 22:34Z** (#5495); watch to 2027-01-01. Seen whole: #5513, a repair round (#5522).
    Unseen: a real docker task, a task of another stack, a failed task. **Revert** = `LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=1`, `islands/launch/bin/launcher.sh`.
  - **After 22:00Z, ONE launch Goal sitting:** lift the holds on #4024 and #3861 (comments of 12-25); first child = an ALERT on worker rides (none
    covers the new launcher). Then their other cases; #5486 (unblocked); the two faults on #5021 (same-second pod name holds a slot 4 h; the refusal
    prints the wrong line); and four launcher faults: a red check on page 2 of check runs is missed, two failed jobs share one 200-line cut, a
    skipped run listed first defers every pass, a failed page 2 of PR comments keeps page 1's ruling.
  - **Old proxy:** the last removal PR needs 7 quiet days (health checks and `POST /report` aside), no caller by grep; TELL the operator before
    opening it; keep the data volume; drop `router-self-test` + `proxy-self-test` from `ci.yaml` and `devbox.json`.
  - **Retro switch-overs (#5020), one at a time:** `publish`: watch Monday 12-28 05:00Z (`retro_island_member_erred{member="publish",impl="new"}` 0), then
    `collect`, `prepare`; 12-30 05:00Z `feedback-triage`. #3145 waits for the codex canary, 12-29 09:17Z.
  - **#5439 (cloudnative-pg 0.30.0) stays a draft**: land it attended only (`devbox run pg-backup-now`, check restore points, arm, watch five clusters).
  - **Operator's:** `tara-reference` has no Forgejo mirror repo (`tofu/forgejo`, alert since 12-26 00:18Z); each island's CI suite as its own parallel
    job (recommended); #3166; the weekly report pod's two Secrets (recommended); #5400 + #5407 as one intake rule; #4827 re-queue (#5403 waits);
    #5437 (codeowner paths); FU-228 30-day cleanup (`agent-transcripts` at 81 % on 12-23); FU-328 nx-02 pool 78 % holds the runner image on wk-04;
    FU-319 Kubernetes or Talos first; `openrouter-operator#110`, `oracle-fleet#1098` (arbitrate).
  - Test flake seen once: `test_comparison[arbitrate/goal-child]`, master run 51895795491; a second sighting makes the fix.
- **Worker egress alert (12-23):** three causes, three merged fixes: plugin auto-update (#5017), the image mirrors' :443 (#5019, #3712 closed
  with proof), the chart-host probe (#5037). NEXT: five homelab rides started after 13:07Z with no drops to `api.anthropic.com` or the chart
  hosts → close #4167 (`hubble_drop_total{source="homelab"}`; #5047's ride is older and still drops).
- **Seat handoffs waiting** in `/workspace/.handoff/seat/`: seven files of 12-22/12-23 (`/handoff`); `20261223-0905-anthropic-limit-99.md` is superseded by #5498.
- **CI runners share one volume (12-23, no home yet; second sighting makes the fix):** 07:47Z the share-manager of the RWX
  `arc-uv-cache` stopped answering, Longhorn's `auto-delete-pod-when-volume-detached-unexpectedly` deleted all six runner
  pods and three CI jobs died (master's too); reruns cured it. Earlier: `EIO` on the same volume
  ([probe-read](../spikes/probe-read.md), #4775). Why the share-manager stopped: not found.
- **⚑ PICKUP (2026-12-21 — FU-320: price the whole delivery before setting intake limits; second-jail handoff,
  TICK-LOG 12-21 evening second-jail entry).** Owner: seat with the operator; five proposed rulings there, none
  authorized. NEXT: trace one complete delivery from intake selection through every PR round to closure, retry included,
  on #2977's gateway data; name the missing joins before choosing a limit; #4789 is the single-round comparison.
- **⚑ PICKUP (2026-12-21 — every stack onto the gateway, #4746).** #4749 (the launchers' three platform-only gates)
  building — a ride took it 12-22 07:17Z; until it lands only the prober rides `/sessions` for oracle. NEXT: read the
  first oracle coordinator/worker dispatch (`gateway_sessions_total{stack="oracle"}`) → releases #4751.
- **⚑ PICKUP (2026-12-21 — #2977 sitting).** ~12-28: read what the gateway island built from the 12-21 comment
  (A–D; #4807 closed, C/D next), then refit the Fable multiplier from the scope readings vs
  `claude_code_token_usage_tokens_total` (seat = `stack="jail"`; exclude the promo window). Open: #4768 (→ #4775
  inert, circles/sleep boards stale until a codeowner read of a ride touching `agents/**`); RBAC Layer-1 rulings (CNPG
  `clusters` read, `workspaces.tf.upbound.io`, `ephemeralrunners`; janitor sweep 6 script-or-drop); intake spend
  levers 2–4; FU-102 Read 1 (`/probe-read`, watermark `20261221T064350Z`); #4659 (now a Goal, pickup above). Later
  sitting: effort per role, waits on baseline numbers (after 2027-01-04). `GatewayDispatchShareBelowTarget` (firing since 12-19) = the 12-17..20
  anthropic-weekly defers (coordinator 73, reviewer 31; 0 since 12-20) — should clear ~12-26; dig if not.
- **Board-sweep 12-22 follow-through:** `RetroReportOverdue{series="feedback-triage"}` — `retro-feedback-triage`
  (Wed 05:00Z) last succeeded 12-02, the 12-09/12-16 runs failed (cron 5 ok / 4 failed); read the 12-23 run, root-cause
  from its pod log before filing (no record names this series; #3715 is the unbuilt per-stack retro). #2555 should
  name the prober + current models for `RouterRunModelUnverifiable` (mimo-v2.6-flash, opencode-go/step-5 — source of
  the step-5 row unknown). `NodeNetworkReceiveDropStorm` wk-metal-01 unexplained (12-09, 12-12). Dig key defects → #4827.
- **12-21 measurements due:** (b) count `uv-sync-retry:` lines in ARC CI logs (#4784) ~01-04 — flock on Longhorn
  NFSv4.1 is impossible; next options another filesystem or `--no-install-project`/`--no-editable`/per-slot path;
  (e) #4783's skip path: read the receiver log the next time `AgentLoopWorkflowsFailing` fires. Cache* alert
  thresholds re-size ~12-30 from 2 weeks of data (devbox-search `none` 503s sit in CacheServingErrors' denominator).
- **Scan island (unfiled):** its own pick (`review-reflex.sh`, run by every stack's review reflex) lacks the
  same-patch hold — ruled `new` in `islands/scan/tests/comparison/review-pick.rulings:18`; file as a scan intake
  input. #4559: SCAN-REFLEX-DECORRELATE keep/retire is `blocked-on: human` on the issue.
- **Gateway residue (untracked):** the launch island's `gateway_admit.py` (`_request_body`) never sends a single
  `--harnesses` entry as `harness` (#4678 body); `gw_admit_lane` hard-codes `--harnesses claude`
  (`agents/gateway-admit.sh:289`) — file both as gateway intake inputs. #4677 unlabelled. The gateway's dropped
  per-session OpenRouter budget key (11-16) has no ruling. Spend attribution: the operator runs a full design session
  first, build nothing before it (`gateway_tokens_total` has role+stack, no model; cost ledger `⚑ gap` in
  `gateway/specs/endpoints/metrics.md`; dashboards Goal #4714).
- **Gateway HA (12-14):** on/after 2026-12-28 a PR drops `pvc.yaml` from
  `argocd/resources/agent-gateway/kustomization.yaml` (SQLite rollback window over; the app prunes the PVC).
  agent-gateway-pg is the 4th platform CNPG cluster pinned to m70s/hp-01 — decide whether the pattern spreads.
- **Garage dedicated disks (FU-137).** NEVER RUN LIVE: the `garage-meta-seed.sh` peer seed (garage.md step 8 — proves
  the read-only peer mount, transfer rate, a seeded start with no layout role, counter tables). Owed: `diskSelector`
  on `longhorn-local-xfs` + `allow-empty-disk-selector-volume=false` (attended class replace, `tofu/longhorn.tf:427`).
  The verbs as PreSync/PostSync hooks with stop-and-page (`docs/garage.md:840`) unbuilt. Unobserved until the next
  main-root Talos apply: #4273's exit-5 `needs-human` park, #4277, #4285. Operator questions from oracle handoffs:
  a research-ride route from intake (seat: no); a refused experiment stays `deferred (fact)` (seat: yes).
- **FU-328 (disk wear):** check the deploy-pin repos (agent-runtime, agent-coordinator) dropped the old pin path;
  arc-runner 2026.10.7 notice to oracle (`ImagePinDrift`). `ansible/controller-env` python313 lags ansible-core's 3.14
  — a router-class change, after the router migration.
- **Intake residue:** `intake-select.sh` keeps its own copy of the scan's `blocked-on:` grammar (fold into one
  definition); no `wait: stalled` re-read kind; the intake skill's seat subagents write as the operator
  (`.claude/skills/intake/SKILL.md:72` — `argo submit --from cronworkflow/island-intake` instead?); a transcripts-bucket
  row in `docs/intake/retro.md` (small PR); #3141 names no island so intake never offers it (51 d); #4387 #4395
  #4514 #4635 = the seat's own intake-rules digest work (5–10 d old).
- **Security contact LATER (no FU):** a single `security.txt` source + Expires/drift probe; Cloudflare Email Routing
  for the other domains' `security@`/`privacy@`/`abuse@`/`postmaster@`; teststuff.net DMARC `p=quarantine` →
  `p=reject` once the `dmarc@` reports show only Proton.
- **⚑ KARGO:** `kargo-write-guard` is still `[Warn, Audit]` — the Deny PR once the VAP audit reads clean. #2798 → FU-318 (c).
- **wk-metal-04 (Big Data):** the CPU x16 slot stays EMPTY (corrupts data — #2926 #2928 #2931). MX500 attr 202 = 34 %,
  flat since 10-20 (no alert watches it).
- **Host-side, unreadable from the jail:** pop-os `~/.talos/config` may hold the pre-rotation identity (FU-264
  rotated the CA 09-22); pve's CMOS clear reset "Restore on AC Power Loss" (a monitor/GPU visit or a plug-pull test;
  the pve x16 NVMe test-fit rides the same visit); laptop3 + opnsense Tuya plugs are unplugged (no lease; their stale alerts cleared only on the 12-22 entry reload and will re-fire).
- **Tuya / gaas (12-22, PR #4835 armed, awaiting the bot review — fix findings IN the PR; all three legs already LIVE):**
  (1) fence DNS leg (Unbound DNSBL, source-scoped) — pve/laptop4 stopped all cloud retries; gaas still hammers 443 at
  3 fixed IPs (firmware fallback list, log noise only); (2) the stale pve/laptop4 readings were the plugs no longer
  PUSHING dps 18-20 — `force: true` overlay (scripts/ha-tuya-local.sh) fixed it live; (3) gaas package + Home→Gaas view.
  ⚑ UNOBSERVED: the first burner cycle since 09:29Z — verify `sensor.gaas_burner_hours` moves; the bill reads €0 until
  the operator sets `input_number.gaas_burner_kw` + `gaas_price_eur_per_kwh` (asked 12-22).
- **⚑ UNOBSERVED FIRSTS (read when they happen):** first ride with `/corpus` (#1808, ADR-135); first oracle closeout
  under `.agents/closeout.md` (#1806); first `CronJobNotSucceeding` on a weekly job (`filesystem-trim`/`gc-mirrors`,
  21-day threshold); #1942's origin serve-time check (oracle's); first provider MAJOR merged on the lens alone
  (e1748261); the next ci-runner template change = first unattended recreate with no seat close (#3372: "window
  closed by the verb" + `management-apply=success`).
- **⚑ UNBUILT, NO HOME YET (single sightings — detector-first on a second):** `KubeJobFailed` fired 45 series in the
  09-16 window (adding it to `DECLARED_ALERTS` rejected as too broad); the registry exposes no scraped metric (no push
  throughput belt); the reviewer exit-contract keys a merge head differently from its standing-aside (false NO
  TERMINAL); Alertmanager ×2 waits on duplicate-safe receivers (responder, deploy-pin revert); `devbox run` rewrites
  `devbox.lock` — restore it after each run.
- **⚑ DESIGN INPUTS WITH NO OTHER HOME (operator: not FUs):** drainage-economics clause 2 — the nice-to-have pile is
  corpus-session batch work, no new machinery (clause 1 lives in ADR-126 + `issue-authoring.md`; clause 3's lint
  #1102 closed); banked, the operator's own "not yet": an AUTOMATED corpus read on codeowner-parked BLOCKING issues
  — revisit if parked-PR volume freezes dispatch.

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
