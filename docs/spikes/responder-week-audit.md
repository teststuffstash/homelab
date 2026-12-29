# Responder week 2026-09-04 → 2026-09-11 — every responder-authored issue and comment, classified

Method: one `gh issue list --search "updated:>=2026-09-04"` per `agents/stacks.json` repo (12 repos:
sleep-iac, sleep-tracking, snore-recorder, agent-runtime, agent-coordinator, homelab,
openrouter-operator, oracle-iac, allure-behavior-snippets, oracle-fleet, circles-iac, circles), two
org-wide `gh search issues "alert-fp:"` (body + comments), then `gh issue view --json comments` on the
21 candidates. Responder login = `homelab-agents-1234[bot]` (the `homelab-agents` App; the same login
the coordinator/fixer machinery posts as — triage writes were separated from machinery writes by
marker: `alert-fp:` / `subject:` / `fix-verdict:` / the triage prose vs `<!-- agent-summary -->`,
`ARBITRATE:`, `blocked-on:`, lifecycle-belt comments). Markers per `agents/coordinator/responder-argo.yaml`:
title `🚨 <alertname>: <summary>`, body ends `alert-fp:<fp>` + `fix-verdict: fix|report-only`
(+ `self-referential: true`, `subject:<subj>`, `Touches:`, `related: #N`, `Cause: #n`, `TOOL_GAP:`),
resolve leg rewrites a `last-cleared:` body line (no comment on fix-verdict threads).

**Window shape.** Zero responder output 09-04 → 09-08 16:18Z: every triage session since 09-01 died at
launch (`claude --model claude/sonnet` unparsed, FU-127 class; PR#1522 fixed it 09-08 16:18Z —
TICK-LOG "2026-09-08 — late corpus session", incident `docs/incidents/2026-09-05-updater-node-cap-responder-dead-triage.md`).
All activity below is 09-08 17:21Z → 09-11 02:45Z (~2.5 days). Only homelab and oracle-fleet carry
any responder write; the other 10 repos have none (oracle-iac/circles/sleep-* issues in the window are
all human/coordinator-authored, no `alert-fp:`).

## homelab — NEW issues (5)

| # | date | alert / fp | title | verdict · labels · state | queued / ride | would queuing help | noise | covered elsewhere | seat-actionable |
|---|---|---|---|---|---|---|---|---|---|
| #1546 | 09-09 | AgentAttentionStanding `f321eb335c574c03` | oracle-fleet#361 footprint-held >4h | report-only, self-ref · no labels · OPEN, no human comment; 2 same-fp re-fire comments (09-10 00:02, 09-11 02:45 — SENSIBLE, own thread) | not queued (report-only) | no — issue-metadata / codeowner call, not a PR | yes, machinery alert; but the 09-11 comment is a correct, narrow ask: oracle-fleet PR#554 (`.agents/probe.md`) is BLOCKED `REVIEW_REQUIRED` on the human CODEOWNERS read (verified live now: still OPEN/BLOCKED); #361 still `agent/queued` | TICK-LOG 2026-09-05 13:00Z ("AgentAttentionStanding oracle-fleet = meta-state operator items 5–7"); meta-state OPERATOR-ONLY 1–4 (#361's hold = oracle-iac#485) — the 09-10 re-scope (#361 reopened, blocked on #344 → PR#554) is NOT in TICK-LOG/meta-state | YES now: codeowner-read oracle-fleet PR#554, then close #1546 |
| #1547 | 09-09 | AgentDispatchCronWoken `846621f69905ce77` | platform edge scans crash SIGPIPE (exit 141) | fix, self-ref · agent-fix, agent-budget/lg, agent/blocked · OPEN; re-fire comment 09-10 02:54 confirmed the line (`coordinator-scan.sh:1495` parity-assertion `\| head -1` unguarded; `.github/workflows/ci.yaml` now has TWO `grep -E.*agents/` lines) and the responder session itself opened **PR#1576** (`\| head -1 \|\| true`) | ride r2 on PR#1576 = NO-OP (haiku did not add the ADR-103 replay pin); parked `blocked-on: human` 09-10 03:18Z; PR#1576 OPEN, MERGEABLE, REVIEW_REQUIRED (codeowner-merge on `agents/**`), ci-red on the ratchet only | **yes — and it did**: correct diagnosis, mechanical one-liner, PR exists; blocked only on the replay-pin ratchet + human merge | no. ⚠ overlaps #1456 (same SIGPIPE hunt, CLOSED `agent/done` 09-08 18:23 — its fix evidently missed this site: edge scans still died 09-08 21:31/21:53 and 09-09 18:55) and FU-219 ("site unnamed") — the responder NAMED it | FU-219 (open, still says site unnamed); TICK-LOG 2026-09-05 20:41 (#1456 filed), 2026-09-06 (FU-219), 2026-09-08 mid-morning (#1456 queued); the #1547/#1576 outcome is NOT in TICK-LOG/meta-state; alert cleared 09-10 16:36Z | YES now: add the fixture pin (or ratchet disposition) to PR#1576 and codeowner-merge; update FU-219 with the named site; note #1456's fix was incomplete |
| #1557 | 09-09 | GarageQuorumMembersRestarted `72e5bfab9298980f` | false-positive on the rollout that just fixed it | fix · agent-fix · OPEN; machinery comment = currency-skip (alert resolved 09:08Z → not queued) | not queued (FU-133 leg c currency gate) | no — the seat answered it differently the same hour: PR#1556 `minReadySeconds` 300 keeps rollouts outside the 5-min window; the belt's "2 starts in 5 min" semantics are by design (TICK-LOG: "fired on the ~2-min spacing as designed → PR#1556") | yes — a proof-fire of a belt the seat had merged 30 min earlier (PR#1552), triaged as a defect | TICK-LOG 2026-09-09 morning tail (L8119); docs/garage.md belt notes (#1590) | YES now: close as covered by #1556 (optionally keep the responder's "assert NOT fire on a paced rollout" fixture idea — the #1589 rollout 09-10 18:36/18:42/18:47Z did not fire, which already proves the spacing) |
| #1580 | 09-10 | GithubWorkflowRunFailed oracle-fleet/release-corpus `ef283957225f3d70` | ARC runner evicted mid-job on wk-03 (ephemeral-storage) | fix · agent-fix, **agent/queued** · OPEN; body itself says the path is pin-only GUARDED "no worker can land this as a PR" — yet the debouncer queued it | queued, never ridden (guarded path → would be refused/red) | no — the diagnosis (eviction on wk-03, no ephemeral request) is right, the proposed fix is the one the seat ruled unworkable: "requests compare to allocatable, not to the disk the image store took, and scale sets have no labels" → real fix = a NEW scale set `homelab-ephemeral-large` (#1582) + oracle switching `runs-on` | partial — the same handoff (`20260910-0731`) reached the seat at 07:31Z; the responder's 08:0x issue duplicates the handoff | TICK-LOG 2026-09-10 early ("Oracle handoff 07:31 — runner evicted on wk-03"); meta-state PICKUP (1)–(2) (#1581 belts, #1582 set, oracle must switch runs-on — unverified until Tuesday's 07:17Z run) | YES now: de-queue (drop `agent/queued`), close as covered by #1581/#1582, keep the Tuesday verification in meta-state |
| #1584 | 09-10 | PodEvicted `77aa20350f797717` | arc-runners runner evicted — same event as #1580 | fix, self-ref, `Cause: #1580` · agent-fix · OPEN, no comments | not queued (child of #1580) | no (same as #1580) | yes — duplicate by construction (the #149 one-subject rule forces a second issue for the same event) AND a proof-fire: `PodEvicted` is the seat's new belt (#1581) that "FIRED live 08:03Z" — the responder filed an issue on the detector's replay | TICK-LOG 2026-09-10 early (#1581 `PodEvicted` … FIRED live 08:03Z) | YES now: close with #1580 |

## homelab — responder COMMENTS on existing threads (26) + oracle-fleet (1)

Kind key: SENSIBLE = same problem as the thread's title/problem statement; GRAFT = different problem
attached because the computed `subject:` collapsed onto the thread (the reporter workload —
kube-state-metrics / pushgateway / node-exporter / the cilium DaemonSet — not the failing object).

| thread | comment(s) | alert / fp | kind | verdict | diagnosis quality / speculation | noise | covered elsewhere | seat-actionable |
|---|---|---|---|---|---|---|---|---|
| #100 LonghornDiskAlmostFull thinkcentre/optane0 (subject `workload:longhorn-system/longhorn-manager`, OPEN) | 09-09 01:11 | LonghornNodeOverProvisioned wk-metal-04 179.8% `8f19cc5a34c74588` | GRAFT (3rd node, 3rd alert class, says so itself) | report-only, self-ref | evidence good (rebuild replica of `data-garage-0` double-booking 161 GB; bulk tier ≥100% committed on both members). Speculation: *"`docs/storage-ledger.md`'s 2026-09-07-evening zone-rotation entry … is very likely the origin of this exact rebuild"* — plausible, unverified | yes — transient (cleared 01:36Z); moot since 09-09 evening (garage-0 → 7600p `intel1`, `sata500` → `slow-bulk`, TICK-LOG 2026-09-09 20:00Z) | TICK-LOG 2026-09-09 early ("#500/#100 (nix-cache/optane) — none garage" — dismissed; it was in fact garage's rebuild) + 2026-09-09 evening (wk-metal-04 demote) | nothing; thread stays a #149-class graft magnet (documented in responder-argo.yaml header) |
| #1013 GarageTableEmpty is-zero FP (subject `workload:garage/garage-0`, OPEN) | 09-09 02:03 | GarageDiskFillingUp garage-0 metadata 88.6% `f3b2c0521ab67ce5` | GRAFT (same pod, different problem: capacity vs a rule FP) | report-only | mechanism partly right (LMDB never shrinks; rotation loop unarmed = FU-137 next) but missed the real cause the seat found 3 h later (born bloated by native-resync seeding, not "recurring") | yes — resolved by the seat the same morning: rotation loop built PR#1549, first run 08:45Z garage-0 27.83 → 4.68 GB | TICK-LOG 2026-09-09 early + morning; FU-137 pointer; garage.md §Metadata reclamation | nothing (done). #1013 itself (is-zero FP, fix scoped in #977) is a separate open item |
| #103 NodeSystemSaturation wk-01 (subject `…node-exporter` — THE #149 graft thread) | 09-10 01:00 | NodeMemoryMajorPagesFaults m70s 3688/s `ca4004fb1c4f5028` | GRAFT (different node, different alert; the marker itself is the 08-08 graft) | report-only | Speculation: *"m70s, being the newest node with the most free capacity, is where that pre-existing gap [cross-namespace TopologySpread] is surfacing first — same mechanism, new node."* Likely WRONG: m70s hosts **garage-1**; the seat's 09-10 design read attributes major faults on zone nodes to the LMDB page cache ("16 GB for the LMDB page cache (X240 at 8 GB: 200–1,800 major faults/s)"), and the 09-09 evening seat had just moved oracle's ERT delta onto m70s (oracle-iac#711 "m70s freed for the delta") — a heavy Garage writer on the zone node | mostly — no action taken, alert cleared 01:38Z | partial: TICK-LOG 2026-09-10 afternoon (zone-node envelope, page-cache faults) + memory fleet-roles ("no rides on zone nodes"); not by node name; no FU for the cross-namespace spread gap (the comment grepped, negative — consistent) | needs light digging: one PromQL (`rate(node_vmstat_pgmajfault{instance="192.168.2.56:9100"}[5m])` vs garage-1 LMDB size / the delta job's schedule) settles LMDB-vs-burst; then it is the fleet-roles direction, not a spread constraint |
| #114 AgentReviewLoop renovate-approve (subject `workload:monitoring/github-exporter`, OPEN) | 09-08 17:21 | AgentErrorFlagged oracle-fleet#521 `1f1925a3c10293bb` | GRAFT (self-declared: "independent of true root cause") | report-only, self-ref | correct pointer: root cause = oracle-fleet#523 (`scripts/e2e-serve.sh` state leak), filed by the fleet's own ci-red ride 1 min before the alert | yes — pure cross-reference; the alert was the symptom of a stack fault already on file | TICK-LOG 2026-09-08 late corpus (L7961: "the first responder investigation in ≥7 days"; L8043: #523 latched agent/error on 4 green PRs, cleared by hand, #1539 filed + queued) | nothing (done) |
| #153 PodSigkilled Prometheus no memory limit (subject `…prometheus-0`, OPEN, label `agent/review` stale) | 09-08 20:53 | PrometheusHighQueryLoad 19/20 slots `bcb2c42c40d38506` | GRAFT-lite (same pod, different problem; the OOM half was fixed by PR#171 + the 8Gi limit) | **fix** — `Touches: argocd/platform/values/kube-prometheus-stack.yaml`, codeowner-merge | verified live (`prometheus_engine_queries` 19/20, `query.max-concurrency` at binary default 20, 65 groups/358 rules/128 targets); proposes `prometheusSpec.query.maxConcurrency: 40`. Not speculative | no — real capacity ceiling | **NOT covered**: no TICK-LOG/meta-state/FU hit for `PrometheusHighQueryLoad` / `maxConcurrency`; the verdict sits in a COMMENT so the dispatch half never read it (it reads the issue BODY — ADR-122 (2)); no ride | **would queuing have helped: YES** (one-line values bump). Needs light digging: is it recurring (the garage-upstream dashboard #1573 + SLO rules #1561/#1588 landed after the fire and add query load), then bump and re-evaluate. Own issue warranted (the thread is the OOM record) |
| #241 RegistryMirrorDanglingLinks (subject `workload:monitoring/prometheus-pushgateway` = every pushgateway-served gauge, OPEN) | 09-10 06:13 · 09-11 02:18 | RegistryBucketCommitHeadroomLow `05a2574b1c2274df` · GarageBucketQuotaNear ert-snapshots 84% `34e3f94625377353` | GRAFT ×2 (different subsystems entirely — first-party registry quota; an oracle-iac bucket) | report-only ×2 | both accurate reads of the seat's own NEW belts (#1577) on their proof-fires; first one correctly names "a newly-shipped alert seeing pre-existing headroom for the first time"; ownership split (ADR-085) stated right | yes ×2 — the seat merged fix #1578 (32Gi → 48Gi) against the firing alert the same hour; ert-snapshots/allure-reports are oracle-iac's, told in the handoff result | TICK-LOG 2026-09-10 early ("Belt replay, live (06:10Z)"); meta-state PICKUP (2) "Firing by design at wind-down: GarageBucketQuotaNear on ert-snapshots 84 % and allure-reports 89 % — both oracle-iac's (told)"; FU-203, FU-228 | nothing. ⚠ #241 is now the org-wide search hit for every pushgateway alert (Garage bucket gauges, registry, mirror, agent metrics) — a structural graft magnet |
| #500 AgentRunPhaseSlow nix-cache (subject `alert:AgentRunPhaseSlow`, reopened by the responder; was CLOSED 08-26; label `agent-fix` from its prior life) | 09-09 00:12 | same fp `5cdda578ba513dcd` re-fire | SENSIBLE (same fp) | report-only, self-ref | good: verified PR#512's fix intact (20Gi, 66% used, `max_size=16g` + resolver both live); n=3 window (59 s/137 s/112 s vs baseline p50 46 s) = thin-sample variance, the weakness RasmusSoot flagged 08-23. Circumstantial only: *"live node churn … TaintManagerEviction … ~3min before startsAt. This is circumstantial, not confirmed"* (flagged as such) | yes — the RULE is the noise (n=3 current window); cleared 12:54Z | TICK-LOG 2026-09-09 early ("#500/#100 — none garage"); meta-state (4) older DEFERRED-STUCK note (09-05) | YES now: close #500 again; the 5-minute fix is a `count(...) >= N` sample floor on the `AgentRunPhaseSlow` expr (no FU found for it — grep `AgentRunPhaseSlow` in the open tracker is negative) |
| #542 KubeDaemonSetRolloutStuck cilium / wk-03 (subject `…kube-state-metrics`, OPEN) | 09-09 17:10 | same alert, node thinkcentre `7a89cabb930c2070` | SENSIBLE-ish (same DaemonSet, same alert; different node) | report-only, self-ref | correct — found the cordon-before-unreachable ordering and hypothesis 3 (the operator's `node-maintenance down thinkcentre` after the PR#1564 drain-policy fix) is exactly what happened | yes — planned maintenance (TICK-LOG 2026-09-09 evening: three live drive windows on thinkcentre) | TICK-LOG 2026-09-09 evening "the drive windows" | nothing. Structural: `scripts/node-maintenance.sh` creates NO Alertmanager silence (grep `silence` negative) → every window costs responder sessions (see totals) |
| #811 KubeStatefulSetReplicasMismatch loki — Garage quota (subject `workload:loki/kube-prometheus-stack-kube-state-metrics`, OPEN) | 09-09 17:03 · 09-10 00:19 · 09-10 00:24 | KubeDaemonSetRolloutStuck alloy `97db97188377ed7c` · KubeStatefulSetReplicasMismatch loki `5ff978ed0c31381e` · KubePodCrashLooping loki-0 `4fb0c64cb42d7fd3` | c1 GRAFT (alloy on thinkcentre — maintenance); c2/c3 GRAFT-by-cause (loki-0 crashlooping again, but WAL corruption, not the quota) | report-only ×3, c2/c3 carry `REMEDIATION-WOULD: delete /loki/tsdb-index/wal … chunks/index rebuild from Garage S3` | c1 correct (maintenance, cites commit 3e51f67). **c2 is the correct Loki diagnosis, 5 h before the seat found "Loki dead 11.5 h, nobody read the alert" at ~05:1xZ** — exact segment, cause class (unclean termination = hp-01's 17:17Z plug cycle), remedy (what the seat then did from a helper pod). c3 adds nothing (same pod UID) | c1 yes (maintenance); c2 NO — genuine, actionable, and unread; c3 yes (second rule on the same condition) | TICK-LOG 2026-09-10 early ("Loki dead 11.5 h") + incident doc + runbook §Power-loss; **meta-state PICKUP (4) asks "why no responder issue for an 11-h KubePodCrashLooping — dedup against #811 is the first suspect"** → confirmed here: the triage landed as comments on #811 via the collapsed kube-state-metrics subject, not as an issue; AND it came 6 h after `startsAt` (18:15Z → 00:19Z). Hypothesis for the 6 h: the FU-149 daily latch (`RESPONDER_DAILY_MAX=12`) was spent on the thinkcentre storm (≥8 sessions 17:00–17:20Z) + hp-01; the burst of triages at 00:02/00:15/00:19/00:24/01:00Z is a 00:00Z reset signature. Verify: `ResponderTriageBudgetExhausted` / the pushgateway budget gauge for 09-09 | YES now: answer meta-state (4) with this; then decide the two structural fixes (silence during maintenance windows; budget spent on planned noise) — both un-tracked (grep negative) |
| #857 PodSigkilled cilium-agent OOMController (subject `workload:kube-system/cilium`, OPEN, FU-155's symptom thread) | 09-09 17:00 · 17:03 · 17:08 · 17:16 · 17:20 · 09-10 00:15 · 09-11 01:10 | CiliumUnreachableNodes `228182143727a74e` · KubeletInstanceUnreachable `9bbb71f9cedbb3eb` · KubePodNotReady alloy-7nj5k `c0bb40a7032f4b58` · PodSigkilled engine-image `f96312bf19f394c7` · PodSigkilled runner-image-prepull `38930a1e9a79276a` · ContainerMemoryNearLimit cilium-agent wk-metal-04 85% `37bfa7be524507bc` · same on wk-03 86% `b8c024a1fd5945a7` | c1 GRAFT (subject match, different mechanism); c2–c5 = "related by LINK" cross-reference comments WITHOUT a subject marker (the #149-compliant form) — 4 comments in 17 min on one thread; c6/c7 GRAFT-lite (same container, but limit creep ≠ shared-fate kill) | report-only ×7 | c1–c5 all correct (thinkcentre cordon→drain→shutdown = the seat's windows; c4 even caught the second cycle 27 min later = the seat's second window). c6/c7: solid evidence (cilium-agent working set 432Mi/512Mi flat on wk-metal-04; 85% on the 16Gi VM wk-03 — "weakens the kata-fit framing"), defers to the FU-155 tune-vs-accept ruling | c1–c5 yes (maintenance storm, 5 sessions); c6/c7 no — new evidence on a live operator question | c1–c5: TICK-LOG 2026-09-09 evening. c6/c7: partially — FU-155 "cilium-agent's residual exposure … folds into the same ruling"; meta-state (7)–(8) CPU/request-tax discussion ranks "cilium-agent Burstable" as the cheapest lever (CPU); FU-224/PR#1519 raised cilium CPU limit to 500m 09-08 — memory 512Mi untouched; `ContainerMemoryNearLimit` itself: no TICK-LOG/FU hit | needs light digging: fleet-wide `container_memory_working_set_bytes{container="cilium-agent"}` vs 512Mi over 14 d → decide 512Mi → 768Mi (or Burstable memory) under the meta-state (7) lever discussion; a worker COULD do the `tofu/cilium.tf` bump but the number is the operator's kata-fit call |
| #882 KubeNodeNotReady wk-01 (subject `…kube-state-metrics`, OPEN) | 09-09 17:05 | KubeNodeUnreachable thinkcentre `703f59d6746abc8f` | GRAFT (different node) | report-only | Speculation: *"most consistent with FU-032's known thinkcentre-specific bad-cable class recurring, though I cannot rule out an unlogged planned cordon/power action"* — the second was true, the first (cable) wrong; it did name the cordon ordering | yes (maintenance) | TICK-LOG 2026-09-09 evening | nothing |
| #884 EndpointProbeFailing specs.oracle — Garage wipe (subject `ns:monitoring`, OPEN, 2 human replies) | 09-09 01:39 · 09-10 08:30 | same fp `1763380031d0c94e` re-fire · GarageClusterFlapping garage-2 `49b03e57e5d0cc1f` | c1 SENSIBLE (same fp); c2 GRAFT (new alert class, ns:monitoring collapse) | report-only ×2 | c1 "transient probe blip, no fix surface" — seat corrected 05:55: the blip had a cause (probe landing on garage-0's hourly SA400 stall, #903). c2: node right, device wrong — Speculation: *"specific to the `sdc` spindle backing garage's local-xfs volume(s)"* and *"Plausibly downstream of the active rf=3 rebalancing work … heavier resync fan-out onto peers during/after a rotation"* — seat corrected 08:38: `sdc` is the `data-garage-2` Longhorn iSCSI virtual disk; what saturated was CPU (Longhorn instance-manager 1.6 of 4 cores) under oracle's corpus release with garage-2 as S3 coordinator | c1 partly (cause existed); c2 no — real belt fire, wrong mechanism, seat-corrected in-thread | TICK-LOG 2026-09-09 early (#884 given its cause) + 2026-09-10 early ("#884 re-fire 08:25Z … the responder's read corrected"); PRs #1585 (arc-large prefers the laptop without a zone), #1589 (Garage CPU 500m); FU-137 pointer (no storage zone on a 4-core laptop) | nothing left (done; cleared 14:28Z). Consider closing #884 — its original problem (08-24 wipe) is ADR-114/rf=3 done; it now serves as the `ns:monitoring` graft magnet |
| #903 KubePersistentVolumeFillingUp meta-garage-0 (subject `pvc:garage/meta-garage-0`, OPEN, `agent/blocked`, 1 human reply) | 09-09 01:08 | same PVC, new fp `7bb1691990b0a38c` | SENSIBLE (same PVC, same alert) | **fix** | WRONG on the deciding fact — Speculation: *"Chronic metadata regrowth from sustained overwrite-PUT churn … The 30Gi sizing from #903 bought ~2 weeks of headroom at this churn rate, not a durable fix"* + "(a) another PVC expansion … or (b) fix the churn at the source via oracle-fleet#499". Seat 05:55: the PVC was re-cut 09-07 (PR#1498 step 8) and born bloated by native-resync seeding (27.9 GB vs 6.3 GB snapshot-seeded); neither (a) nor (b) is the answer → snapshot-seeded rotation (PR#1548 doc fix + PR#1549 loop; run 08:45Z → 4.68 GB) | no — but had it been queued the worker would have expanded a PVC for nothing | TICK-LOG 2026-09-09 early + morning; FU-137; garage.md §Metadata reclamation (corrected) | YES now: close #903 (cleared 08:51Z; garage-0 rotated again onto the 7600p 09-09/10; loop live) |
| oracle-fleet#228 GithubWorkflowRunFailed oracle-fleet/CI e2e race (subject `workflow:oracle-fleet/CI`, OPEN, 1 human reply) | 09-09 07:39 | run #1015 evidence-publish quorum failure `6542f2e3831b1769` (no `fix-verdict:` line — prose "transient, self-resolved") | SENSIBLE (same workflow, different failure) | none / transient | **correct and valuable**: ArgoCD `garage` sync 07:22:34Z → all three pods restarted within 31 s → quorum-of-2 delete failed at 07:22:50Z; the "PDB/maxUnavailable" suggestion was the wrong lever (STS rollouts wait on readiness, not PDBs) but the finding drove the seat's detector-first build (PR#1552 `GarageS3ServerErrors` + `GarageQuorumMembersRestarted`) and fix (PR#1555 readiness probe + `minReadySeconds`, PR#1556 300 s) — seat replied on-thread 09:45 | no — the one triage this week that the seat built on directly (and the origin of the "detection before fix" ruling) | TICK-LOG 2026-09-09 morning ("Operator ruling … Applied to oracle-fleet#228's rollout-quorum-loss comment"); memory `detection-before-fix.md`; seat card §Safety | nothing (done). #228 stays open as oracle's own CI-race record |

Excluded (same login, not responder): #887 and #1467 timelines (coordinator agent-summary / ARBITRATE / lifecycle belts), the `currency-skip` on #1557 and the agent-summary + park on #1547 (dispatch half).

## Totals

- **Writes:** 5 new issues + 28 triage comments = 33 responder writes on 19 threads, 26 distinct fingerprints (3 same-fp re-fires on #1546 ×2 / #1547 ×1). All homelab except one comment on oracle-fleet#228. Ten of twelve repos: zero responder activity.
- **Sensible vs graft (28 comments):** 9 SENSIBLE (#1546 ×2, #1547, #1580's `related:` link, #500, #884 c1, #903, oracle-fleet#228, #542) vs **19 GRAFT** (#100, #1013, #103, #114, #153, #241 ×2, #811 ×3, #857 ×7, #882, #884 c2). Every graft is the *collapsed-subject* class: the computed subject is the REPORTER (kube-state-metrics → #811/#882/#542; pushgateway → #241; node-exporter → #103; the cilium DS → #857; `ns:monitoring` → #884), so the #149 rule is followed to the letter and still lands unrelated problems on five magnet threads. No FU tracks this (grep `collapsed subject|computed subject|reporter` negative); the #149 header in responder-argo.yaml describes the failure but the subject key still does it.
- **Verdicts:** issues — 4 `fix` (#1547, #1557, #1580, #1584) / 1 report-only (#1546). Comments — 2 `fix` (#153, #903) / 25 report-only / 1 no line (#228). **Queued:** 1 (#1580 — on a pin-only-GUARDED path its own body says no worker can land; never ridden). **Rides:** 1 (#1547 → PR#1576, r2 no-op, parked `blocked-on: human`). **Currency-skipped:** 1 (#1557).
- **Would queuing have helped:** 2 — #1547 (yes, and the responder session itself opened the PR; blocked on the ADR-103 replay pin + codeowner merge) and #153 (a one-line `maxConcurrency` values bump; its `fix` verdict sits in a comment the dispatch half never reads). The other `fix` verdicts would have shipped the wrong fix (#1580/#1584 ephemeral request on the general set; #903 PVC expansion) or a redundant one (#1557).
- **Noise:** 24 of 33 writes. By class: planned-maintenance storm on thinkcentre 09-09 17:00–17:20Z = **9 writes / ≥8 sessions** (#542, #882, #811 c1, #857 c1–c5, and the #100/#1013-adjacent cordon reads) with no silence issued by `node-maintenance.sh`; the seat's own belt proof-fires triaged as defects = 4 (#1557, #1584, #241 ×2); known/cleared/self-referential machinery = 7 (#1546 ×3, #500, #114, #100, #1013); speculative-and-wrong = 4 (#882 cable, #884 c2 spindle/resync, #903 churn regrowth, #103 job-burst). **Genuine signal = 6**: oracle-fleet#228 (quorum loss → the detector-first build), #811 c2 (Loki WAL, 5 h ahead of the seat, unread), #1547 (SIGPIPE site named — #1456's fix had missed it), #153 (query concurrency), #857 c6/c7 (cilium-agent memory creep evidence), #1580 (right cause, wrong fix).
- **Covered in TICK-LOG / meta-state / FU:** 16 of 19 threads. **Not covered:** #153 PrometheusHighQueryLoad (nowhere); #857 c6/c7 ContainerMemoryNearLimit (only obliquely via FU-155 + meta-state (7)); #103 m70s major faults (only via the 09-10 zone-node envelope read, not by node). Two facts the records have WRONG or open: meta-state (4) "no responder issue for the 11-h Loki crashloop" → it exists as #811 c2/c3 (00:19Z), delayed ~6 h (daily-budget reset signature at 00:00Z — hypothesis, verify); FU-219 "site unnamed" → named by #1547 (`coordinator-scan.sh:1495`).
- **Seat-actionable now vs needs digging:** now = 11 (close/de-queue #1557, #1580, #1584, #903, #500; merge PR#1576 + update FU-219; codeowner-read oracle-fleet PR#554 → close #1546; answer meta-state (4) from #811; nothing further on #114, #241, #542, #882, #884, #1013, #100, #228). Digging = 3 (#153 recurrence + bump; #857 c6/c7 fleet-wide cilium-agent memory read → sizing call; #103 one PromQL: LMDB page cache vs job burst on m70s).

## Structural findings (for the operator's pass)

1. **The subject key is the reporter, not the failing object** — 19/28 comments are grafts onto five magnet threads (#811, #882, #542 via kube-state-metrics; #241 via pushgateway; #103 via node-exporter; #857 via the cilium DS; #884 via `ns:monitoring`). Each comment dutifully says "same computed-subject quirk". Untracked.
2. **Maintenance windows are invisible to the responder** — no silence from `node-maintenance.sh`; 09-09's three thinkcentre windows cost ≥8 sessions of the 12/day budget and (hypothesis) starved the hp-01 outage (17:17Z) and Loki death (17:55Z) of a same-day triage until the 00:00Z reset. Untracked (grep `silence`, `RESPONDER_DAILY` negative in the tracker; FU-149 archived).
3. **Detector-first produces proof-fires the responder triages as defects** (#1557, #1584, #241 ×2) — 4 sessions on belts the seat had merged the same hour.
4. **`fix` verdicts in comments are inert** (#153) — the dispatch half reads the issue body only (ADR-122 (2)); a `fix` on a grafted thread can never queue.
5. **#1580 was queued on a path its own body declares un-landable** (pin-only GUARDED) — the debouncer does not read the `classify_touches` sentence.
6. **#1456 closed `agent/done` 09-08 without fixing the SIGPIPE** — the responder's #1547/PR#1576 found the actual site the next day; FU-219 still says "site unnamed".

## OPEN responder issues (19) — what to do / where the context is

> **Status 2026-09-14 (the seat's pass, operator-scoped — see the dated section at the end):**
> every "YES now" row below is executed; the table is kept as the audit's record.

| issue | what to do | context |
|---|---|---|
| homelab#1546 AgentAttentionStanding (oracle-fleet#361) | codeowner-read oracle-fleet PR#554 (`.agents/probe.md`, bot-approved, BLOCKED REVIEW_REQUIRED — verified now), then close | #1546 09-11 comment; #361 reopened 09-10 12:23 blocked on #344 → PR#554 |
| homelab#1547 AgentDispatchCronWoken SIGPIPE | add the ADR-103 replay pin (sentinel + fixture per the round-2 ARBITRATE on PR#1576) or a ratchet disposition, codeowner-merge PR#1576; update FU-219 with the named site; note #1456's fix was incomplete | PR#1576 comments 03:07/03:18Z; FU-219; TICK-LOG 2026-09-06 |
| homelab#1557 GarageQuorumMembersRestarted FP | close as covered by PR#1556 (`minReadySeconds` 300; the 09-10 18:36Z rollout did not fire) | TICK-LOG 2026-09-09 morning tail |
| homelab#1580 GithubWorkflowRunFailed release-corpus | drop `agent/queued`, close as covered by #1581/#1582; keep Tuesday's 07:17Z run verification in meta-state (oracle must switch `runs-on`) | TICK-LOG 2026-09-10 early "Oracle handoff 07:31"; meta-state PICKUP (1) |
| homelab#1584 PodEvicted (Cause: #1580) | close with #1580 | same |
| homelab#903 KubePersistentVolumeFillingUp meta-garage-0 | close — rotated twice (08:45Z loop run → 4.68 GB; 09-09/10 onto the 7600p); loop live | TICK-LOG 2026-09-09 early/morning/20:00Z; FU-137 |
| homelab#500 AgentRunPhaseSlow (reopened by responder) | close; 5-minute fix = sample floor on the rule (n=3 windows fire) | #500 09-09 comment; RasmusSoot 08-23 comment on the same weakness |
| homelab#153 PodSigkilled Prometheus → PrometheusHighQueryLoad | file/own: check recurrence since the 09-09/10 dashboards+rules landed, bump `prometheusSpec.query.maxConcurrency` (20 → 40) in `argocd/platform/values/kube-prometheus-stack.yaml` | #153 09-08 comment (evidence complete); nothing in TICK-LOG/FU |
| homelab#857 PodSigkilled cilium-agent (FU-155 thread) | read c6/c7: fleet-wide cilium-agent working set vs 512Mi → decide the memory limit under the meta-state (7) lever discussion; the thinkcentre-storm comments c1–c5 need nothing | FU-155; meta-state (7)–(8); FU-224/PR#1519 (CPU only) |
| homelab#811 loki crashlooping (Garage quota) | answer meta-state (4): the Loki WAL triage exists here (c2, 00:19Z), delayed ~6 h — verify the daily-budget hypothesis; original quota problem long fixed (16Gi) → consider closing #811 so it stops being the kube-state-metrics magnet | TICK-LOG 2026-09-10 early; incident doc; runbook §Power-loss |
| homelab#884 EndpointProbeFailing specs.oracle (Garage wipe) | nothing pending (#1585/#1589 landed, cleared 14:28Z); consider closing — its 08-24 problem is ADR-114 done and it is now the `ns:monitoring` magnet | TICK-LOG 2026-09-10 early "#884 re-fire" |
| homelab#103 NodeSystemSaturation wk-01 (node-exporter magnet) | one PromQL on m70s major faults vs garage-1 LMDB / the ERT delta schedule; then it is fleet-roles direction (no rides on zone nodes), not a spread constraint | TICK-LOG 2026-09-10 afternoon (zone-node envelope); memory fleet-roles-direction |
| homelab#100 LonghornDiskAlmostFull optane0 (longhorn-manager magnet) | nothing (transient rebuild; wk-metal-04 re-disked 09-09) | TICK-LOG 2026-09-09 evening |
| homelab#1013 GarageTableEmpty is-zero FP | nothing from this week's comment (rotation loop live); the original FP fix is scoped in #977 | FU-137; #977 |
| homelab#114 AgentReviewLoop (github-exporter magnet) | nothing (oracle-fleet#523 owns it; #1539 queued) | TICK-LOG 2026-09-08 late |
| homelab#241 RegistryMirrorDanglingLinks (pushgateway magnet) | nothing (#1578 landed; ert-snapshots/allure-reports are oracle-iac's, told) | TICK-LOG 2026-09-10 early; FU-203, FU-228 |
| homelab#542 KubeDaemonSetRolloutStuck (kube-state-metrics magnet) | nothing (maintenance); structural: silence during `node-maintenance` windows | TICK-LOG 2026-09-09 evening |
| homelab#882 KubeNodeNotReady wk-01 (kube-state-metrics magnet) | nothing (maintenance) | same |
| oracle-fleet#228 GithubWorkflowRunFailed CI e2e | nothing (seat replied 09:45; belts + fix landed); oracle's own record | TICK-LOG 2026-09-09 morning |


## Blind-reader read (2026-09-11, operator question: "if I had no TICK-LOG, is the signal good enough?")

Each of the 33 writes re-judged on its own text only — could a reader with no session history act on
it correctly?

| class | writes | examples |
|---|---|---|
| Correct AND actionable on its own | 6 | #153 (19/20 query slots verified, concrete `maxConcurrency` bump); #1547 (+ re-fire: exact SIGPIPE line, PR#1576 opened); #811 c2/c3 (Loki WAL corruption + the exact remediation); oracle-fleet#228 (ArgoCD sync rolled all three Garage pods in 31 s → quorum delete failed); #1546's 09-11 comment (PR#554 waits on the codeowner read) |
| Correct, right action = nothing | 8 | #114 (points at the already-filed root cause), #542, #500 (fix intact, thin sample), #241 ×2 (new belts seeing pre-existing headroom), #1546 ×2, #1580's diagnosis half |
| Confidently WRONG — a blind reader would do the wrong thing | 9 | #1557 (belt worked as designed, says fix the belt), #903 (chronic churn → another PVC expansion; it was born bloated by seeding), #1580/#1584 (the fix the seat ruled unworkable), #884 c1 ("no fix surface") + c2 ("the sdc spindle"), #103 (spread gap; it is the LMDB page cache), #882 (bad cable), #1013 |
| Evidence only, no conclusion | 10 | #857 ×7 (five = the maintenance storm, two = real cilium-agent memory-creep data), #100, #811 c1 |

**Reading:** ~1 in 5 writes is good enough to act on blind. The 9 wrongs are not "more research
needed" hedges — each states a wrong cause with confidence. All 7 non-duplicate wrongs share one
shape: the cause was something a human did outside the cluster's view (a maintenance window, a PVC
re-cut, a rotation loop just built, a belt shipped 30 min earlier) and the session filled the gap
with a plausible story instead of "unknown". The responder is good when the fault lives inside one
pod/log/gauge it can read; wrong whenever the cause is seat-driven change. The one find that was
faster than the seat (#811 c2, Loki WAL, ~5 h ahead) landed as comment 2 on an unrelated Garage-quota
thread and was not read.

## Design read (2026-09-11, operator conversation — direction, NO decision, nothing built)

Grounding: `agents/coordinator/responder-argo.yaml` (the clone at L336; the brief at L683 names only
`docs/` + `stacks.json`; the ArgoCD observation-window line at L553), `agents/meta-events.sh`
(FU-166 — the seat's consolidated 120 s event loop), `/workspace/tools/handoff.md` (host-filesystem,
no network, "user at the keyboard on both ends"), FU-210 (responder transcript upload to the bucket
under `homelab/alert-<fp>/`), FU-195 (silences live on an emptyDir), ADR-106 (the findings store:
append, consume at checkpoints, never 1:1 issue mints), ADR-122 (dispatch reads the issue body
grammar only — a `fix` verdict in a comment is inert), `docs/agents/README.md` §Open ("a homelab MCP
capability surface — never built; revisit only if a consumer appears"). Corpus NOT loaded
(`docs/agents/iac-lane.md` §Who owns a symptom may qualify this).

Facts that shape it:
- The responder DOES clone homelab master (all coordinator-type pods do) — that is where FU-032's
  cable story came from. The clone gives it history (the tracker, the docs), never the present: the
  brief does not route it to TICK-LOG/meta-state, and by the 2026-08-30 push-batching rule the
  current session's arc is not on master until wind-down anyway. A git change log would not help.
- The handoff channel cannot carry this: a pod cannot reach the host mount, and its contract is a
  request-for-work with a `Result`, not a finding stream.
- The seat's "ping me" channel already exists: `meta-events.sh` polls sources (alert, newissue,
  seatpr, goalcmt, famine, [stint](../glossary.md), blockpark) and prints deltas; a Monitor line wakes the seat.

Operator direction (2026-09-11): **GitHub issues are for ACTIONABLE things; history accumulates in
git or an S3 bucket, never in issue threads.** Silence is part of the equation, and the seat wants to
be told directly (during a maintenance window) about what the responder finds — with a triage
"bucket" BEFORE any issue is filed.

Shape proposed (each leg tracked: FU-230 silence + declared window, FU-231 bucket-first findings,
FU-232 reporter-keyed subject grafts):
1. `node-maintenance.sh settle/down` opens a node-scoped Alertmanager silence, `up` expires it —
   deterministic, no responder change; removes 5 of the 9 wrongs and 5 of the 7 #857 comments.
   **Shipped as PR#1601, 2026-09-12 — the label taxonomy is the lesson.** One 9-min `m70s` window
   cost THREE triage sessions (#261/#884/#1600) because `node=` alone catches almost nothing, so a
   window now silences `instance=~<ip>`, `node=<name>`, the Garage health set on a zone node, and
   the node's **pod names**; `PodSigkilled` carries no node key and fires up to 30 m late, so that
   last silence deliberately outlives the window.
   ⚠ **It still leaks the DaemonSet-rollout class — sighted 2026-09-16 (#542 recurrence #3).** An
   `nx-01` wipe+reinstall window silenced all four arms at 08:08:46Z and `KubeDaemonSetRolloutStuck`
   fired anyway, costing a responder session. That alert is labelled by namespace + daemonset: it
   carries neither `node` nor `instance`, and the pod that went Pending (`cilium-przdf`) was minted
   AFTER the silence, so the pod-name arm held only its predecessors. Every arm the taxonomy keys on
   is absent by construction, so any multi-reboot window leaks this class. Leg 2 is the fix that
   generalises — match on the DECLARED WINDOW, not on labels the alert does not carry; enumerating
   `daemonset=~…` arms per alert name is the losing game this sighting demonstrates.
2. A seat-written cluster record (ConfigMap, the `responder-seen` shape) declaring the change window
   — who is at the seat, what is being rolled, which objects to expect alerts on, until when — that
   the responder brief prints exactly like the ArgoCD observation-window line. Costs no push. An
   alert outside the declared window reads as "outside your window" (the "I knocked out hp-01"
   signal); scoping stays per expected alert name + object, never a whole namespace (garage-2
   flapping and the write-probe 400s were REAL during the rf=3 rollout).
3. Report-only findings go to the transcripts bucket under FU-210's prefix as a typed finding record
   next to the transcript; `meta-events.sh` gains a `triage` source (new prefixes since last tick →
   the seat sees the Loki-WAL class in ≤2 min). Issues only on `fix-verdict: fix` + a named surface
   (ADR-122 grammar) + outside a declared window. That removes the magnet threads' reason to exist.
4. MCP stays unbuilt: the push direction needs no server (producer = responder, consumer = the
   seat's Monitor); the read side ("what fired on hp-01 in the last hour, what did triage say") is
   `garage-s3.sh` + jq from the jail today. An MCP server is the packaged read for a consumer without
   jail tooling (a stack jail, a phone) — none has appeared (README's standing rule).
Term hygiene: "seat window" / "triage bucket" are NOT coined here — glossary check (FU-163) at build.

## Executed (2026-09-14, seat pass — "only the alerts/responder updates", operator-scoped, no sweep)

What moved, row by row (TICK-LOG 2026-09-14 midday cont.; the machine truth is the board):

| row | outcome |
|---|---|
| #1557, #1580, #1584, #903, #500 | closed by the operator 06:00Z on this audit's rows (#1584 re-closed 13:xxZ after the wk-03 disk/GC fix landed) |
| #1547 → PR#1576 | merged 06:02Z at the codeowner read; #1547 closed `agent/done`; #1598 (its park alert) closed |
| #153 | **fix landed**: Prometheus already carried the 8Gi limit live; the query-slots graft → PR#1679 `query.maxConcurrency` 40, live 11:23Z; closed |
| #114 | **fix landed after 5 weeks**: the inline `renovate-approve.yaml` replaced by the reusable caller in sleep-tracking (#149) + circles (#95), admin-merged (the App lacks `workflows`); closed |
| #811 | closed on substance (loki-0 stable since 09-12, quota 20Gi); meta-state (4) answered from c2 |
| #1013, #542, #100, #261, #121 | closed on substance (rule guard present; node churn; Optanes left with thinkcentre → FU-234; single reboot + the repeat-class detectors exist; annotation already post-FU-038) |
| #857 | pointer added: wk-02 (a VM) took an 11-kill OOMController spree 09:15Z with 5 GiB free — spike `talos-psi-thresholds.md` §7; FU-155's tune-vs-accept ruling is where it lands |
| #1546, #241, #103, #882, #884 | left as-is (stack lane / graft reads / the serial console now waits for wk-03's next reboot on #882) |

Two machinery defects this pass found that the week's audit could not see:

- **SILENT class the crosscheck cannot detect** — every `respond-*` run carrying a 22-alert
  `PodSigkilled` payload (58–65 KB) died on `configmaps is forbidden`: Argo v4.0 offloads an
  oversized template into a ConfigMap the controller's ClusterRole could not create, while every
  smaller run succeeded and wrote its ledger entry. The wk-02 spree got no issue. PR#1678
  `controller.rbac.writeConfigMaps: true`, verified `can-i` → yes.
- **A control-plane blackout locks sessions out for 15 min** — cp-01's 70 s power-cycle (#1687)
  made the proxy's `ref: resolve` miss four times 7 s apart (one per negative-TTL expiry); each
  fresh miss counted on the cred circuit (#1020 covered only blips shorter than the TTL) → a ride
  died on it ten minutes later (#1620 round 2). PR#1691: transient kube-API failures answer 503 +
  Retry-After and never count.

Structural findings, status: (1) reporter-keyed subject grafts — still FU-232, the magnet threads
above were closed rather than re-keyed; (2) maintenance windows invisible — **built** (FU-230 leg
a: `node-maintenance.sh settle/down` opens node + pod-scoped silences, `up` expires them; today's
three windows cost no triage session); (3) proof-fires — unchanged; (4) `fix` verdicts in comments
inert — confirmed again by #153, done by hand; (5) the debouncer queuing a guarded path — the
**currency gate (FU-133 leg c)** is the live behaviour now: a resolved alert is NOT queued and the
machine asks a human to say "the defect outlives the alert" — the four remaining fixer-lane items
(#1675 trim cadence, #1594 fixtures, #1664 csi-plugin limits, #1672 cron stagger) were queued by
hand that way on 2026-09-14, each with its target narrowed in the comment; no Goal — four unrelated
alert-born fixes are the maintenance stream, not a theme (ADR-126); (6) #1456's incomplete fix —
closed by #1547/PR#1576.


## The 2026-09-16 pass — a second week measured, and the four legs that shipped (#1733)

Operator, 2026-09-16: *"it still does mostly noise. Either turn it off completely or do the build
that was planned."* This section is the second measurement and what it changed about the plan; the
§Design read above is still the direction, and two of its three legs are still open on purpose.

### The window — 2026-09-11 → 2026-09-16

**40 triage sessions · 20 homelab issues · 32 alerts DROPPED unread at the FU-149 daily cap**
(25 on 09-14, 7 by midday on 09-16). Sessions per day: 1 · 7 · 8 · 12 (cap hit) · 1 · 11.
Roughly 8 of the 20 issues were genuinely actionable — #1594 (master red on stale footprint
fixtures), #1661/#1664/#1672/#1675 (all fixed, `agent/done`), #1687 (cp-01 undersized),
#1730/#1731 (nx-01 missing the kata runtime handler, found within 20 min of the condition). The
lane's catch rate is real. What it costs to get is what moved.

### The four generators, each measured rather than inferred

1. **The machine undoes the operator's own closes.** The reopen belt (FU-133 subject + `alert-fp`)
   restores a closed thread so a FLAPPING alert does not churn new issues — a good rule with no
   opinion about WHO closed the thread. Read off the close/reopen event streams 2026-09-16:

   | thread | history |
   |---|---|
   | **#103** | closed by the operator and reopened by the lane **5×** (2026-08-05 → 09-10) |
   | #100, #121 | 3× each |
   | #542, #811 | closed by the operator 09-14 10:25Z → **reopened by the lane 09-16** |
   | #241, #538 | reopened after an operator close |

   Each reopen also spends a triage session and posts a comment. Untracked before this pass
   (grep negative on FU/ADR).

2. **Standing conditions are re-triaged every UTC day, forever.** The subject ledger keys on
   `triaged-<TODAY>`, so a condition that outlives a midnight buys a fresh session daily. The
   sessions say so in their own words: #1598 carries five — *"Re-fired with identical state —
   confirming, not re-deriving"*, *"Re-fired again … same continuous instance"* — and #1663
   *"Same signature as the last two triages"*. ~40 % of the window's sessions. Untracked.

3. **The resolve leg's auto-close has been dead since it was written.** It tested
   `.author.login | test("\[bot\]$")` against `gh issue view --json body,comments`, and its own
   comment asserted *"gh renders App logins with a [bot] suffix HERE (REST)"*. That endpoint is
   **GraphQL**, which returns a Bot's bare login (`homelab-agents-1234`); REST returns both the
   suffix and a `.user.type` of `Bot`. So every machine comment counted as a human, the leg took
   its "someone owns it" branch on its OWN prior comment, and the bots-only close could only fire
   on a thread with zero comments. Live count: **24 open 🚨 issues, 17 whose alert had already
   cleared, 13 carrying the leg's own `A human is engaged` line.** The same REST-vs-GraphQL
   mismatch the reviewer hit (FU-069) — which the dead comment named as the reason it did not
   apply here. Untracked.

4. **FU-232's graft, still live and now corrupting the dedup key.** #1644's subject was
   `workload:arc-runners/kube-prometheus-stack-kube-state-metrics`; #1663's was written with
   backticks and a trailing comma, so its marker matched nothing.

FU-230's class — seat-driven change invisible — produced **one** of the twenty (#1600, the m70s
window). Leg (a) is holding; the 09-16 `nx-01` wipe leaked only the `KubeDaemonSetRolloutStuck`
class, as FU-230 already records.

### What the measurement changed about the plan

**FU-231 was aimed at the destination and the binding cost was the DECISION.** Routing report-only
findings to a bucket would have moved generators 1–3 rather than removing them — the seat would
get a `triage` meta-event every morning reading "nothing is different". It is also blocked: FU-210
is open, responder sessions leave no transcript, and the bucket has no `homelab/alert-<fp>/` prefix
to write beside (verified empty). So the order flipped, and the principle the evidence points at is:

> **The responder decides once per (subject, condition); re-confirmation is a body line, not a
> session — and a human's close is final.**

### The four legs, as built (all deterministic shell in `agents/coordinator/responder-argo.yaml`)

| leg | what | pinned by |
|---|---|---|
| **R1** | the pre-snapshot reads each reopen candidate's newest `closed` event actor; the post-session belt re-closes any reopen of a User-closed thread, with one comment that is also the last word. The session is TOLD which threads those are, so it spends no turns on a reopen that gets reverted | `responder-reopen/human-closed`; `responder-behaviour-test.sh` §#1733 |
| **R2** | DECIDED-ONCE: an OPEN issue whose title names THIS alert and whose body carries a `fix-verdict:` line means the condition is judged — the re-fire becomes one rewritten `still-firing:` body line and no session is spawned. Title-anchored on purpose, so a DIFFERENT alert class on one subject still triages (the #1686 shape) | `responder-decided-once/{decided,witness-different-alert}` |
| **R3** | the engagement probe moves to REST and keys on `.user.type`; an unreadable probe never closes (rule #6) | `responder-engagement/{bots-only,human-engaged,probe-failed}` |
| **R4** | FU-232: object labels before `pod`, `pod` skipped when `job` names a monitoring scrape job, then node → `instance:` → per-class `alert:<name>` | `responder-subject/{daemonset-reporter-pod,node-exporter-instance,statefulset,witness-pod-owned}` |

Two things worth carrying forward from the build itself:

- **The ratchet earned its keep on a check its own author believed.** R2's predicate was written
  `test("^fix-verdict:…"; "im")` and matched nothing: on jq 1.6 `^` is STRING-anchored and jq's
  `"m"` flag means "dot matches newline", not "anchor at line boundaries". `(?m)` inline is
  required. The fixture caught it before it shipped, where it would have read as "the gate simply
  never fires".
- **A test can assert a bug as correct.** `responder-behaviour-test.sh` §#149's graft scenario sent
  the alert WITHOUT its `job` label and asserted
  `subject=workload:monitoring/…node-exporter` — the graft — as the expected value. It passed
  through the whole of FU-232's life. The scenario now carries the live payload.

### What was deliberately NOT built on 2026-09-16 — and what the 09-17 sitting then built

- ~~**FU-230 leg (b)** (the declared-window ConfigMap): real, re-weighed to non-binding — build it
  when a second window class leaks.~~ **The trigger fired the same evening** (wk-03's shutdown, five
  leaked classes, silenced by hand for 8 h) and leg (b) shipped 2026-09-17: `agents/seat-window.sh`
  writes a `responder-window` record, `node-maintenance.sh settle/down` opens it and `up` closes it,
  and the responder skips a session for the DECLARED NAMES only. Design home:
  [`../agents/roles.md`](../agents/roles.md) §Role machinery checklists, the responder bullet (the glossary's **declared window**).
- ~~**FU-231's bucket**: blocked on FU-210; re-read after #1733 soaks.~~ **FU-210 shipped
  2026-09-17** (per-alert transcript + input alert + manifest under
  `homelab/alert-<fp>/responder-r1-<ts>/`), so the prefix exists and FU-231's PRODUCER half rides
  it — a typed `finding.json` beside every transcript, the no-issue triage included. ⚠ The
  SWITCH ("issues only on `fix-verdict: fix`") is **not** flipped and cannot be as sketched:
  report-only issues are DECIDED-ONCE's anchor, and moving that anchor into the bucket needs a pod
  READ the write-only transcripts key will never grant.
- **The MCP server**: unchanged, no consumer (`docs/agents/README.md` §Open).

### The 2026-09-17 sitting — the routing filter, and the hole #1733 left

Two things the 09-16 measurement did not name, both shipped the next day:

1. **The alerts that should never have reached the lane at all.** `triage: none` was honoured only
   INSIDE the pod, so a self-describing alert still bought an Argo workflow and a git clone — 154 of
   the ledger's 1190 entries are that marker. It is now a matcher on the responder's own
   Alertmanager route, alongside `severity != "info"`, and five operator-queue rules gained the
   declaration `CodeownerParkWaiting` already carried by operator ruling (2026-08-12):
   `AgentAttentionStanding` (19 firing series in the 7 d to 09-17; the `#1546` row above is the
   measured case), `BlockingCodeownerParkWaiting`, and the three GitHub spend/quota rules. Not
   denied, deliberately: `KubeJobFailed`, the loudest arrival of the window at 48 firing series —
   every one of them one genuinely broken CronJob (`fstrim-guard-wk-01`), so a deny would have
   hidden the fault rather than the noise.
2. **A human's close was invisible to DECIDED-ONCE.** The gate keys on an OPEN issue, so an
   operator close — the strongest *stop* available — left the lane blind: no open record, a full
   session, and a NEW issue filed against that close, every UTC day the condition stood. Generator
   #1 of the 09-16 list was only half fixed: the reopen belt stops a REOPEN and the session simply
   files a fresh issue instead. A User close now decides for 14 days, and nothing is written on a
   thread a person ended.

## The 2026-10-03 audit — the week the responder was paused, replayed both ways (→ ADR-148)

Method: the 7 d of `ALERTS` (218 firing series, ~60 names) replayed through the pre-#1733 gates and
the current ones (#1733/#1748–#1750): Alertmanager's route + 3 h re-delivery, the fp and subject
ledgers, DECIDED-ONCE, the human-close shelf, the declared windows (reconstructed from TICK-LOG —
Alertmanager kept only the last ~3 days of silences), the 12/day budget.

| | old (`1450ff43`) | new (current) |
|---|---|---|
| triage sessions | 92 | 62–85 (report-only vs fix anchors) |
| days the budget ran out | every full day | 3–6 of 8 |
| (alert, day) never triaged | 68 | 4–26 |

The new gates work as designed — standing conditions cost one session, the 09-27/09-30 reboot noise
none — and the budget still binds. **Then each firing alert was dug into, with the responder's own
reach:** three paid (AgentDispatchCronWoken → four dispatch defects, FU-168; AgentErrorFlagged →
the docker.io mirror refusing the pinned MinIO image, red CI on 11 sleep-tracking PRs, #150;
LonghornDiskBelowSchedulingFloor → a 57 GB stuck system snapshot, FU-093), seven did not (the Pve
swap trio = placement facts; the three `Mgmt*` = cause only in the box's journal; the HA plug =
out of reach). All three wins had stood for days; none needed minutes. **Value is per firing, not
per alert name** — which is why the filter became a rule-site declaration plus a dynamic "standing
and unexplained" selection rather than a deny-list.

Subject-key residuals the replay surfaced (FU-249 step 2): pod-level kube-state-metrics alerts
(`job=kube-state-metrics`, `pod` = the failing pod) skip their `pod` and key to `alert:<name>` or
the exporter's IP — every KubePodNotReady in the cluster becomes ONE subject, and DECIDED-ONCE then
mutes them all; github-exporter and pushgateway-pushed jobs are missing from the reporter list; the
witness fixture uses `job=kubelet`, a shape that never occurs live; the per-day subject ledger is
blind to alertname (PveGuestSwapped skipped the day PveHostSwapUsed triaged).

## 2026-10-09 — the two ADR-148 lanes against three days of TICK-LOG (10-07 → 10-09)

Method: the TICK-LOG entries 10-07 → 10-09 as the record of what happened; `ALERTS` by `triage`
(15-min steps; stock rules resolved through `kube-prometheus-stack-triage.yaml`); the
`responder-seen` ledger; the `respond-*` workflows still retained; every `dig-*` and `alert-*`
record in `agent-transcripts`. Operator framing: the lane the operator calls *disabled* is the
pre-#2212 per-blip responder; the `now` lane + the deep dig are its replacement, and they behaved
far better (the DIMM window's 36 `dig` alerts cost no session — the old lane would have triaged
them).

| what happened | `now` lane | deep dig | found by |
|---|---|---|---|
| 10-07 pve RAM window | 16 `window-` skips — worked | — | planned |
| 10-07 box loops wedged (FU-305) | no alert exists | — | seat |
| 10-08 ci-runner-01 root fs 100% | no alert existed (FU-306 since) | — | oracle jail |
| 10-08 runner-maintenance window | — | 10-09: "no record of the cause" (TICK-LOG not pushed yet) | planned |
| 10-08 19:40 → 04:46 WAN loss (CARP maintenance left on) | 5 runs failed, then held all 5 `subscription-capacity/claude` slots in a 4 h retry (`ArgoLockPlaneWedged`) | 04:58: "cluster DNS outage, root cause not established" — the record landed 05:29 | operator |
| 04:57 aftermath (arc listeners vs a cache with no upstream) | ~8 per-pod `KubePodNotReady` sessions, each "transient"; one blamed the gap on `for` + backoff | — | — |
| 10-09 DIMM window | gate-only while open; 4 sessions 13:45–13:47 right after `up` closed it | next run would read 3 windows as a 3-day recurrence | planned |
| nightly Garage lifecycle churn (FU-229) | — | re-dug 10-06, 07, 08, 09 | known |

Every `now` firing of the period was window or outage aftermath; the real faults had no alert.
Gaps, each with its owner:

1. **The declared window's lifetime is not the window's.** `maintenance-window.sh open` declares
   `--hours 2`: window 2's declaration lapsed ~20:59Z while the skill window stood to 05:21Z (no
   `window-` ledger entry on 10-08); `close`/`up` delete the record before `for: 15m` aftermath
   fires; and during a window a new `now` alert is owned by nobody (muted by name, waved off by the
   seat). Fix shape (operator, 2026-10-09): ownership by SILENCE — claims leased while the window
   is open, a tail at close, a responder GRACE instead of a by-name skip; closed windows kept as
   per-day history for the dig. → FU-230.
2. **The dig's 7-day dedup never matched** — `explain_prior` keys on `{alertname, subject}`, the
   harvester writes `{group, alerts:["Name (subject)"]}`, and the fixture fed the key shape the
   code expected (the 09-16 "a test can assert a bug as correct" class, again). → FU-249.
3. **A dig `explained` verdict dies with the run** — `explain_fu` needs the literal alert name in an
   FU, so "explained by FU-229, add the name" repeats nightly. → FU-249.
4. **No reader for either lane's records** — `dig-*` findings and the `now` lane's triage prose
   reach no seat surface (`roles.md` §deep dig: "surfacing … is the next step, not built"); the
   `now` lane's `finding.json` is metadata only (`verdict: none`, the reasoning sits in
   `triage.log`). → FU-231 (a), FU-249.
5. **The `now` lane does not group** — one cause, N per-fingerprint sessions, each blind to the
   pattern the dig's onset/host grouping would show. → FU-249.
6. **The lane inside its own dependency cone** — WAN gone → failed runs retried while holding the
   subscription slots; ADR-149's cone rule has no responder clause. → FU-249.
7. **Unplanned incidents have no machine-readable record** before the wind-down push — rule, not
   record type: an incident opens a window (gap 1's verbs). → FU-230.

## The 2026-12-29 audit — a month of the deep dig, 2026-11-27 → 2026-12-29

Operator question (issue #3825's thread, 2026-12-29): "I see a lot of nothing from the dig — am I
spending tokens incorrectly or is it missing tools?" One Opus subagent read every nightly run of
the window from the bucket (`s3://agent-transcripts/homelab/dig-<date>/dig-r1-<ts>/`: digest,
findings, transcript), replayed the selector's daily read against Prometheus, and wrote the report
below; the seat confirmed two of its claims against master (the selector's daily read is
`max_over_time(ALERTS[1d])`; `explain_fu` accepts any open follow-up that contains the alert name).
The paths `data/`, `data-nov/`, its own `scripts/` directory (not this repo's `scripts/`) and the
`*.json` extracts it cites were its working files and are not kept: `data/` and `data-nov/` are downloads of the bucket runs named above.
"Mine" and "my" in the report are the subagent's. Nothing here is a ruling. What followed the same
day: the operator ordered R1 and R2 built, each as its own change (in work on the branches
`fix/dig-explained-needs-marker` and `fix/dig-prior-in-brief`, no PR open when this was written); R3
(the missing reads) is not started and nothing tracks it beyond issue #3825's thread.

**Corrections the seat's review of the text found (the report is otherwise as written):**

- Code references describe the selector AS OF THE WINDOW. `explain_issue` reducing a workflow
  subject to the bare workflow name (`CI`) was fixed by #5640, merged 2026-12-29; line numbers
  cited for `agents/deep-dig-select.sh` are from before that merge.
- Counts "on N nights" for one explanation record are ALERT-NIGHTS (one alert on one night), so a
  record can exceed the 33 nights of the window (#2555: 41 alert-nights).
- Three sets of figures do not add up and were not recomputed: the meta-state count is 4 in §3 and
  2 in the nightly table; the class table sums to 523 of the 525 candidates; the `TOOL_GAP` table
  lists 25 lines and 16 findings against the stated 21 lines in 15 findings. Read each as accurate
  to within those differences.

### The answer

1. The dig is not mostly silent. Over 33 nights it ran 24 sessions and wrote 59 findings, and 34 of those named a cause (33 `cause-found`, 1 `fix-proposed`). It selected nothing on 9 nights (27%). Sessions ran on 24 nights: 3 (9%) found no cause and 21 (64%) found at least one. (measured)
2. Where it stays quiet, the explained set is the main reason. 448 of 525 candidate alert-nights (85%) were explained before any session ran. 204 (39%) were held because a dig had looked in the last 7 days. 65 (12%) were held by a record that really covers the condition. **177 (34%) were held by a weak record: one that is stale or covers a different condition (117), or a follow-up that only mentions the alert name in passing (60).** That is outcome (b). (measured counts; which records are weak is my reading of each record, listed in §3)
3. Selection does see short episodes. The daily read is `max_over_time(ALERTS{alertstate="firing"}[1d])`, not an instant. My replay of it agreed with the digests' `days_present` on 274 of 276 alert-nights. A true 03:30Z instant read would have seen NodeDiskIOSaturation on 0 days. So (c) blind selection is small. It hits only alerts that fire on fewer than 3 days in any 7-day window (GarageClusterFlapping: 5 days in 30, never a candidate). (measured)
4. #3825's premise does not hold. The dig selected NodeDiskIOSaturation on nx-01 four times: 10-30 (`unexplained`), then 11-07, 11-15 and 11-23 (`cause-found`). Every finding was written to the bucket and none led to an issue. In December it fired on 12 days (up to 350 min a day). On all 18 nights it was a candidate, the selector dropped it as explained by **FU-093**. FU-093's only use of the name is a "Next: read … after the trim" line, which board-sweep commit `27b97c327` added on 11-23. (measured)
5. (d) Missing tools rarely decide a verdict. 15 findings carry 21 `TOOL_GAP` lines. About 4 of 59 findings stayed `unexplained` mainly for lack of a read: node packet capture or ethtool counters (twice), the `workspaces.tf.upbound.io` CRD, and node events. On 12-15 the session's kube reads grew to include nodes, events, Longhorn and pods/log, which closed the most common gap. (measured)
6. (e) Tokens are small and mostly well spent. Each session made 5 to 21 tool calls, with a median of 1.6 min and an 80-turn cap it never came near. In total: 19.0 M input-side tokens (17.1 M of them cache reads) and 254 k output tokens. **The waste is repetition.** GithubCiWallTimeDrift was dug 7 times (4 times between 12-24 and 12-28) and GithubWorkflowRunFailed 8 times, mostly reaching the same conclusion. Those two alerts make up 15 of the 59 findings (25%). No session ever read an earlier dig finding from the bucket. (measured)
7. My recommendations, in order of value per token:
   (R1) Give follow-ups the same explicit-marker rule meta-state got on 10-12, and let the re-test apply to quiet recurring alerts (today it needs `firing == true` and presence on 7 of 7 days). That reopens the 177 weak-record alert-nights.
   (R2) Do not re-dig a new episode of an alert whose last `cause-found` already led to an open issue or a folded ruling. Put the prior finding into the brief instead.
   (R3) Add node-level reads (talosctl pcap, ethtool, discard/TRIM state) and the CRD reads that came back Forbidden. A per-step CI duration metric would replace the gh run-list paging that hit the GitHub App rate limit on 12-28.

All numbers marked "measured" come from files under `data/` (my download), `nights.json`, `alerts30d.json`, `blips.json` and the queries named below. Everything under `scripts/`, `data/`, `data-nov/` and `rendered/` is relative to the audit's working directory (a jail scratchpad, not kept).

#### Shares by class (measured)

| Class | Nights (of 33) | Alert-nights (of 525 candidates) |
|---|---|---|
| (a) Correct silence: held by a fresh dig (204) or by a record that covers the condition (65) | n/a | 269 (51%) |
| (b) Suppressed by a weak record (stale or mismatched 117, passing FU mention 60) | 9 nights had no session, and 42 of their 127 explained alert-nights were weak-record ones | 177 (34%) |
| (c) Blind selection | 0 nights (selection matched the replay) | not a candidate, so not countable here; 1 of 10 dig-class blip alerts (GarageClusterFlapping) was never selected |
| (d) Session could not conclude for lack of tools | 2 nights (12-06, 12-09) partly | ~4 of 59 findings |
| (e) Session spent turns badly | 0 nights by tokens; repetition on 4 of 5 nights 12-24…12-28 | 15 of 59 findings were repeat digs of two CI alerts |
| Selected and dug | 24 nights | 75 (14%), plus 2 deferred |

---

### 1. What the dig did, night by night

Source: `data/dig-<date>/dig-r1-*/{digest.json,manifest.json,finding-N.json,<uuid>.jsonl}`, extracted by `scripts/extract.py` into `nights.json`. Fates come from the live gauge `triage_finding_info{lane="dig"}` (saved as `fates.json`); `n/a` means the gauge no longer carries that finding. Token counts are summed per unique `message.id` from `message.usage`. Wall time runs from the transcript's first timestamp to its last. Explained reasons are: dug = a prior dig finding within 7 d; issue = an open issue whose title names the alert; FU = an open follow-up line; meta = a `dig-explained:` line. No window explained anything all month.

| Date | Cand. | Expl. (dug/issue/FU/meta) | Groups / sel. / retest / def. | Verdicts | Fates | Tool calls | API calls | Input-side tokens (cache read) | Output tokens | Wall min | Model | Class |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-27 | 20 | 16 (10/1/4/1) | 3 / 3 / 0 / 0 | cause-found:1 unexplained:2 | n/a:3 | 11 | 11 | 0.56 M (0.50 M) | 10155 | 1.4 | sonnet | C |
| 2026-11-28 | 19 | 16 (7/5/4/0) | 3 / 3 / 0 / 0 | cause-found:1 explained:2 | n/a:3 | 18 | 19 | 1.15 M (1.07 M) | 13506 | 2.0 | sonnet | C |
| 2026-11-29 | 16 | 16 (8/5/3/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-11-30 | 15 | 14 (4/5/5/0) | 1 / 1 / 0 / 0 | cause-found:1 | landed:1 | 5 | 6 | 0.23 M (0.19 M) | 3241 | 0.5 | sonnet | C |
| 2026-12-01 | 17 | 13 (5/3/5/0) | 4 / 4 / 0 / 0 | cause-found:2 explained:2 | explained:2 folded:1 landed:1 | 12 | 13 | 0.58 M (0.53 M) | 10942 | 1.7 | sonnet | C |
| 2026-12-02 | 18 | 18 (10/3/5/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-03 | 15 | 15 (8/3/4/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-04 | 14 | 14 (6/4/4/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-05 | 15 | 12 (6/1/5/0) | 3 / 3 / 1 / 0 | cause-found:1 explained:2 | explained:2 landed:1 | 14 | 12 | 0.62 M (0.56 M) | 8494 | 1.5 | sonnet | C |
| 2026-12-06 | 15 | 13 (5/3/5/0) | 1 / 1 / 0 / 0 | unexplained:1 | unread:1 | 12 | 12 | 0.60 M (0.54 M) | 6127 | 1.6 | sonnet | B |
| 2026-12-07 | 13 | 12 (7/2/3/0) | 1 / 1 / 0 / 0 | cause-found:1 | landed:1 | 8 | 9 | 0.43 M (0.37 M) | 7656 | 1.1 | sonnet | C |
| 2026-12-08 | 12 | 10 (5/4/1/0) | 2 / 2 / 1 / 0 | cause-found:1 explained:1 | explained:1 unread:1 | 7 | 7 | 0.31 M (0.26 M) | 3901 | 0.8 | sonnet | C |
| 2026-12-09 | 14 | 9 (4/3/2/0) | 4 / 4 / 0 / 0 | explained:2 unexplained:2 | explained:2 unread:2 | 11 | 12 | 0.64 M (0.58 M) | 14805 | 2.2 | sonnet | B |
| 2026-12-10 | 16 | 16 (10/2/4/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-11 | 21 | 14 (10/1/3/0) | 3 / 3 / 2 / 0 | cause-found:2 explained:1 | explained:1 rejected:1 unread:1 | 7 | 7 | 0.45 M (0.38 M) | 6288 | 1.0 | sonnet | C |
| 2026-12-12 | 16 | 14 (12/1/1/0) | 2 / 2 / 0 / 0 | cause-found:1 explained:1 | explained:1 issue-open:1 | 19 | 19 | 1.72 M (1.60 M) | 12599 | 1.9 | sonnet | C |
| 2026-12-13 | 16 | 15 (10/4/1/0) | 1 / 1 / 0 / 0 | explained:1 | explained:1 | 5 | 5 | 0.31 M (0.24 M) | 3535 | 0.6 | sonnet | B |
| 2026-12-14 | 16 | 15 (10/3/2/0) | 1 / 1 / 0 / 0 | cause-found:1 | closed:1 | 9 | 9 | 0.54 M (0.48 M) | 4010 | 1.2 | sonnet | C |
| 2026-12-15 | 18 | 15 (8/3/4/0) | 2 / 2 / 0 / 0 | cause-found:1 explained:1 | explained:1 folded:1 | 12 | 11 | 0.74 M (0.66 M) | 9674 | 1.4 | sonnet | C |
| 2026-12-16 | 13 | 13 (6/4/3/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-17 | 13 | 11 (5/4/2/0) | 2 / 2 / 0 / 0 | cause-found:2 | closed:1 folded:1 | 19 | 19 | 1.11 M (1.04 M) | 11107 | 2.5 | sonnet | C |
| 2026-12-18 | 13 | 13 (4/7/2/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-19 | 13 | 11 (3/6/2/0) | 2 / 2 / 0 / 0 | cause-found:2 | closed:1 issue-open:1 | 14 | 14 | 0.78 M (0.71 M) | 8522 | 1.4 | sonnet | C |
| 2026-12-20 | 13 | 10 (5/4/1/0) | 3 / 3 / 2 / 0 | cause-found:2 explained:1 | explained:1 folded:1 landed:1 | 5 | 5 | 0.20 M (0.16 M) | 5444 | 0.7 | sonnet | C |
| 2026-12-21 | 14 | 11 (5/5/1/0) | 2 / 2 / 0 / 0 | cause-found:1 explained:1 | explained:1 landed:1 | 7 | 7 | 0.31 M (0.26 M) | 5631 | 0.7 | sonnet | C |
| 2026-12-22 | 11 | 11 (5/5/1/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-23 | 11 | 11 (5/5/1/0) | 0 / 0 / 0 / 0 | - | - | - | - | - | - | - | no session | A |
| 2026-12-24 | 12 | 10 (2/5/3/0) | 2 / 2 / 0 / 0 | cause-found:2 | issue-open:1 unread:1 | 15 | 15 | 1.00 M (0.92 M) | 11057 | 1.9 | sonnet | C |
| 2026-12-25 | 13 | 10 (3/3/4/0) | 3 / 3 / 0 / 0 | cause-found:3 | issue-open:1 landed:2 | 21 | 13 | 1.16 M (1.05 M) | 17608 | 5.5 | claude-sonnet-5-6 | C |
| 2026-12-26 | 17 | 14 (2/6/6/0) | 3 / 3 / 0 / 0 | cause-found:2 explained:1 | explained:1 landed:2 | 20 | 13 | 0.98 M (0.88 M) | 15620 | 3.0 | claude-sonnet-5-6 | C |
| 2026-12-27 | 22 | 16 (5/5/6/0) | 3 / 3 / 1 / 0 | cause-found:2 explained:1 | explained:1 issue-open:1 unread:1 | 21 | 14 | 1.38 M (1.24 M) | 17906 | 2.2 | claude-sonnet-5-6 | C |
| 2026-12-28 | 26 | 17 (3/8/6/0) | 6 / 4 / 0 / 2 | cause-found:3 explained:1 | explained:1 issue-open:2 landed:1 | 21 | 16 | 1.69 M (1.55 M) | 23593 | 4.5 | claude-sonnet-5-6 | C |
| 2026-12-29 | 28 | 23 (6/8/8/1) | 4 / 4 / 0 / 0 | cause-found:1 explained:2 fix-proposed:1 | explained:2 landed:1 unread:1 | 16 | 15 | 1.47 M (1.35 M) | 22307 | 2.8 | claude-sonnet-5-6 | C |

Class key: A = nothing selected (no session); B = a session ran and found no cause; C = at least one `cause-found` or `fix-proposed`.

**Totals (measured).** 525 candidate alert-nights. 448 explained (counts field; the per-entry list has 450 because 12-16 lists RetroReportOverdue twice). 61 groups, 59 dug and 2 deferred (both on 12-28). 7 re-test alerts. 59 findings: 33 `cause-found`, 1 `fix-proposed`, 20 `explained`, 5 `unexplained`. 24 sessions made 309 tool calls and 283 API calls, using 18.98 M input-side tokens (17.10 M cache read) and 253,728 output tokens over 44 min of session wall time in all. No run failed: there is no `WARN`, max-turns or `PROBE_FAILED` line in any `dig.log` or `select.log`. All 9 no-session nights were "0 unexplained" (`select.log` line 1), not admission failures.

**Model and route (from manifest.json and the transcripts' `message.model`).** Until 12-24 the run was `sonnet` (`claude-sonnet-5-5`); from 12-25 it was `claude-sonnet-5-6`. Every run was `rail: gateway:anthropic`, `session_key: coordinator-claude`.

### 2. What became of the findings

**Fates (live gauge `triage_finding_info{lane="dig"}`, 53 findings from 11-30 to 12-29; the 6 findings from 11-27/28 have aged out):** landed 12, issue-open 7, folded 4, closed 3, rejected 1, explained 18, unread 8. The `fix-proposed` finding of 12-29 (PodEvicted) reads `unread`, but its PR homelab#5634 "monitoring: PodEvicted ends an hour after the eviction" is **MERGED** (2026-12-29 03:55Z, GraphQL read). The fate logic does not credit a finding's own `pr` field.

Ruled `cause-found` findings and what happened to them (fate and ref from the gauge; issue states from one GraphQL call):

| Night / finding | Alert | Claimed cause (short) | Fate / ref | Right? |
|---|---|---|---|---|
| 11-30 f1 | TierEvidenceStale | the benchmarks re-cut is manual, with no scheduled owner | landed #3942 | plausible; it landed |
| 12-01 f3 | GithubCiWallTimeDriftBlind | the Prometheus size cap trims history below 14 d | landed #4034 (PVC grown to 100Gi, #4217) | confirmed by the 12-09 finding (retention regrowing after #4217) |
| 12-05 f1 | GithubCiWallTimeDrift | the scan island suite grew | landed #4123 (xdist) | right; the same drift returned as suites kept growing |
| 12-07 f1 | DiskWearRateHigh nx-02 | a small, worn Micron 2200S under heavy writes | landed #4204 | not checked |
| 12-11 f3 | RouterRunModelUnverifiable (re-test) | #2555 is stale and names old models | rejected #4318 | #2555 is still OPEN, untouched since 10-31, and suppressed the alert on 41 alert-nights |
| 12-12 f1 | AgentDispatchCronWoken | no doorbell when a WIP slot frees | issue-open #4398 | #4398 is OPEN; the 12-27 re-test said #4398 did not fit the new samples |
| 12-17 f2, 12-24 f2, 12-25 f1, 12-26 f2, 12-28 f4 | GithubCiWallTimeDrift | island suites grew (scan, launch, retro) | folded #4123, unread, landed #5395, landed #5525, issue-open #5610 | consistent across runs; the same conclusion rebuilt five times |
| 12-19 f2 | GithubWorkflowRunFailed circles/CI | Playwright image through the cold mirror; e2e red after bumps | issue-open #4696 | #4696 is OPEN, and it now suppresses GithubWorkflowRunFailed for homelab/CI too (§3) |
| 12-20 f3 | RetroReportOverdue (re-test) | **#3166 does not cover this series**: feedback-triage had been stale for 18 d | landed #4698 | a real miss uncovered by the re-test |
| 12-21 f1 | RegistryMirrorDanglingLinks | weekly gc-mirrors vacuum without a refcount | landed #4733 | plausible |
| 12-25 f3 | etcdDatabaseHighFragmentationRatio | a defrag is due on all three CPs | landed #5405 | plausible |
| 12-28 f1 | GitFetchStalls | pf NAT-state class on the CARP master, recurring after 26.7.11p3 | issue-open #5613 | not checked (needs a pf read; this was the session's TOOL_GAP) |
| 12-28 f3 | DiskHealthCounterUnrepresentable | NVMe names swapped at the 12-27 reboot; device-keyed suppression | landed #5614 | strong evidence in the finding (serials swapped) |
| 12-29 f1 | KubeContainerWaiting prepull | the pool gate reads a stale pve meter | landed #5636 | not checked |

**November NodeDiskIOSaturation findings (`data-nov/`), read in full:**
- 11-07 f1: blames bursty ARC-runner and agent writes on nx-01's BC711 (`nvme1n1`, /var). Evidence: 113 of 113 high-queue samples had a runner or agent pod on the node. Correct about the drive and the trigger.
- 11-15 f2: same trigger, but it **misidentifies the drive as the Intel 7600p**, contradicting 11-07. Recommends scoping or raising the threshold.
- 11-23 f1: cites the seat's no-TRIM hypothesis and the one-shot fstrim on 11-22, and says the hypothesis is not yet tested.

So the dig found the trigger but not the amplifier (no TRIM). The amplifier was found by hand. TRIM work followed: #3708 (11-23), hourly trim #4169 (12-05), spike verdict "keep hourly" #4455 (12-13). The alert still fired on 12 days in December (§6).

**Are `explained` verdicts real explanations?** I read all 20 `explained` findings' cause and recommendation fields (`findings_index.txt`) and 12 findings in full (list below). Most name a concrete record and test it against data:
- RetroReportOverdue on 12-05: reads the stale pushgateway group with its timestamp.
- ControlPlaneNodeMemoryLow on 12-08: apiserver working set against GOMEMLIMIT.
- LonghornDiskBelowSchedulingFloor on 12-09: the replica move traced to #4217.

A minority are restatements of the "self-clears / by design" kind:
- RegistryMirrorColdBlobAbandoned, dug 3 times, each time "the rule working as designed".
- KubeDaemonSetRolloutStuck on 12-26: "the FU-208 pool gate holding by design".
- NodeRebooted twice: "planned reboots".

Those are correct, but they recur. For alerts that are expected by design, the right fix is a rule change (inhibit during a window, raise `for:`), not an `explained` finding every 8 days. 19 of 59 findings carry an empty or "No action / None" recommendation (14 `explained`, 5 `cause-found`).

Findings read in full: 11-07 f1, 11-15 f2, 11-23 f1 (all NodeDiskIOSaturation); 12-06 f1; 12-12 f2; 12-14 f1; 12-15 f1 and f2; 12-28 f1 to f4. That is 12.
Transcripts read end to end (rendered with `scripts/render-transcript.py < file`; output in `rendered/`): 12-06, 12-13, 12-20, 12-25, 12-28.

What the transcripts show:
- Sessions open with one compound Bash call that fetches 7 d of ALERTS episodes and greps the repo. They then go straight to the data.
- None reads earlier dig findings from S3: 0 tool calls touch `agent-transcripts` or `s3`, across all 24 sessions.
- `docs/follow-ups.md` is grepped in 54 calls and `gh search issues` runs in 31 calls, one or more per session. The brief requires the issue search.
- On 12-06 the session wrote "out of scope for the time I had" after 1.6 min and 12 calls, with 68 turns and 58 min left. It then logged a `TOOL_GAP` for a Loki query it simply did not run. That is not a missing tool.

### 3. "A lot of nothing": why

**Nights.** A 9 (27%), B 3 (9%), C 21 (64%). The 9 A nights held 127 explained alert-nights: 62 dug, 38 issue, 27 FU.

**The explained set by record (alert-nights suppressed over 33 nights; from `nights.json`):**

| Record | Alert(s) | Alert-nights | Assessment | Evidence |
|---|---|---|---|---|
| prior dig, `explained` | 15 names | 88 | by design (7-d hold) | digest `explained_by: dug … (explained)` |
| prior dig, `cause-found` | 19 names | 85 | by design | same |
| prior dig, `unexplained` | 4 names | 31 | **by design, but holds an unresolved condition**: NodeNetworkReceiveDropStorm on 11 nights, GithubCiWallTimeDrift on 9 | same |
| issue #2555 | RouterRunModelUnverifiable | 41 | **stale**: the 12-11 re-test says it names old models; OPEN, last updated 10-31 | finding 12-11 f3; GraphQL |
| issue #3166 | RetroReportOverdue | 28 | **partial**: covers the oracle group only; the 12-20 re-test found an 18-day-stale feedback-triage series it does not cover | finding 12-20 f3 |
| issue #4167 | AgentWorkerEgressDropped | 22 | **mismatched (my inference)**: its title blames api.anthropic.com drops, but the alert's own expression over 30 d shows the top drops going to ntp.ubuntu.com, Canonical IPs 185.125.190.x and 91.189.91.x, prometheus-community/kyverno helm repos and 192.168.40.31 (each 680–1412), against 412 to *anthropic*; closed 12-28, after which FU-072 took over on 12-29 | query in §6 |
| follow-up FU-093 | NodeDiskIOSaturation | 18 | **stale/bare**: "Next: read nx-01 `nvme1n1` NodeDiskIOSaturation after the trim", never done while it fired on 12 days; also matched the m70s (.56) instance on 3 nights, which FU-093 does not name | `docs/follow-ups.md:805`; `git log -S` → `27b97c327` |
| follow-up FU-093 | LonghornDiskBelowSchedulingFloor | 12 | covers it (item (c), hg5d) | follow-ups.md:801–807 |
| follow-up FU-247 | PodSigkilled | 19 | **passing mention** (a BMC/kmsg item: "OOMs stay PodSigkilled's") | follow-ups.md:972 |
| follow-up FU-227 | AgentLoopWorkflowsFailing | 13 | **passing mention** ("(a) PARTIAL: AgentLoopWorkflowsFailing (PR#1515)" = the rule shipped) | follow-ups.md:824 |
| issue #4398 | AgentDispatchCronWoken | 13 | covered until the 12-27 re-test found it does not fit | finding 12-27 f3 |
| follow-up FU-315 | ControlPlaneNodeMemoryLow | 11 | covers it (confirmed by the 12-08 re-test) | finding 12-08 f2 |
| follow-up FU-072 | AgentWorkerEgressDropped | 11 | **passing mention** ("the regression signature (a bare pod IP in AgentWorkerEgressDropped") | follow-ups.md:276 |
| follow-up FU-328 | DiskWearRateHigh | 9 | covers it | follow-ups.md:883 |
| follow-up FU-268 | TargetDown | 8 | **passing mention** | follow-ups.md:995 |
| issue #4696 | GithubWorkflowRunFailed | 8 | **scope mismatch**: the issue is about circles Playwright bumps, but it explains `workflow:homelab/CI` (7 nights) and `homelab/renovate` (1). In the window the subject token for `workflow:homelab/CI` was just `CI`, which the title contains ("master CI red"); fixed by #5640 | `explain_issue` in `agents/deep-dig-select.sh` |
| follow-up FU-228, FU-311 | GarageBucketQuotaNear, GithubRateLimitLow | 5 + 4 | **passing mention** (history) | follow-ups.md:679, 444 |
| others (#3538, #5223, #3162, #4034, #5582, #5530, FU-250) | | 20 | covers it (not individually verified) | |
| meta-state `dig-explained:` | RegistryMirrorColdBlobAbandoned, TierEvidenceStale | 4 | explicit by design | |

Sums: prior dig 204. Weak records 177, made up of stale or mismatched 117 (#2555 41, #3166 28, #4167 22, #4696 8, FU-093/NodeDiskIOSaturation 18) and passing FU mentions 60. Records that cover the condition 65. Meta 4. Total 450.

**Why weak records last for weeks (from the code).**
- `explain_fu` (`agents/deep-dig-select.sh:162–168`) accepts any line of an open FU that contains the alert name. This is the same bare-mention class `explain_meta` was hardened against on 2026-10-12 (its own comment, l.170–175).
- The re-test (`stale_explanation`, l.225–229) needs `.firing == true and days_present >= 7`. A quiet recurring alert, which describes every blip alert, is never firing at 03:30Z, so its issue or FU explanation is **never re-tested**.
- The candidate subject comes from one label set per alertname (the `LATEST` reduce, l.245–246). Two instances of the same alert collapse into one subject, and one record then explains both (FU-093 explaining m70s).

### 4. Tokens: spent well or not

- **Size.** Per session: median 12 tool calls and 1.55 min; maximum 21 calls and 5.5 min. Context grows from about 47 k to about 140 k over a session (12-28: 46,918 → 140,492 input-side tokens per call). The brief is 3 k–16 k tokens (12-11 is the largest, 64 KB, with 36 KB of `windows` history). I estimate the brief at about 11% of input-side tokens: brief bytes ÷ 4 × API calls, divided by the total.
- **Where turns go** (multi-label count over 309 Bash calls; every tool call was Bash): file reads/greps 269, Prometheus 178, gh 150, Loki 54, kubectl 46, git 44, Alertmanager 2. There were no subagents and no talosctl/ssh. The "files" count is inflated by `| head`/`grep` in pipes.
- **Output by night.** The four heaviest nights (12-12, 12-27, 12-28, 12-29; 1.4–1.7 M input-side) all produced `cause-found` findings that were later consumed (issue-open or landed). The light nights (12-13, 12-20: 5 calls) closed `explained`/re-test groups correctly. Tokens track work done. I found no long failed-command loops: there are 3 `is_error` results in total, all on 12-29.
- **Waste patterns (measured):**
  1. **Re-digging the same alert.** GithubCiWallTimeDrift has 7 findings (11-27, 12-05, 12-17, 12-24, 12-25, 12-26, 12-28) and GithubWorkflowRunFailed 8. Because of `explain_prior`'s new-episode rule (l.208–220: a `cause-found` prior explains only the episode it saw), a flapping alert with a new `startsAt` every day is re-dug the next morning. GithubCiWallTimeDrift `startsAt` was 12-24T00:23, 12-24T11:23, 12-25T19:23, 12-27T15:23 (digests). Each re-dig rebuilt the per-step CI timings from `gh api …/runs` paging. On 12-28 this hit `HTTP 403: API rate limit exceeded for installation ID 142724430` (12-28 transcript).
  2. **NodeDiskIOSaturation in November**, re-dug exactly every 8th day (10-30, 11-07, 11-15, 11-23), each time from scratch.
  3. **Prior findings are never read.** There were 0 S3 reads. The digest carries only `dug <ts> (<verdict>)`, not the cause.
  4. **Repeated repo reads.** follow-ups.md was grepped 54 times and meta-state read 20 times. These are cheap; they are not a token problem.

### 5. Missing tools

**`TOOL_GAP` lines (findings; 21 lines in 15 findings, deduped by resource):**

| Resource | Count | Findings | Changed a verdict? |
|---|---|---|---|
| nodes / events (before 12-15) | 5 | 11-27 f1, 12-01 f3, 12-06 f1, 12-09 f1 (events), 11-15 f2 (Nov) | partly (12-06 `unexplained`); **closed 12-15**: briefs from 12-15 list nodes, events, Longhorn, pods/log (checked by grepping every `brief.md`) |
| talosctl pcap / ethtool on wk-metal-01 | 2 | 11-27 f3, 12-09 f3 | **yes**: NodeNetworkReceiveDropStorm stayed `unexplained` twice |
| CRDs: workspaces.tf.upbound.io | 2 | 12-01 f2, 12-09 f1 | yes for 12-09 (`unexplained`) |
| CRDs: stages.kargo.akuity.io, analysisruns.argoproj.io | 2 | 12-15 f1, f2 | no (Prometheus stood in) |
| CRDs: cronworkflows.argoproj.io | 1 | 12-20 f3 | no (the cause was found anyway) |
| CRDs: ephemeralrunners.actions.github.com | 1 | 12-11 f1 | no |
| replicas/nodes.longhorn.io (before 12-15) | 2 | 12-01 f3, 12-07 f1 | no (recommendation hedged) |
| Proxmox per-VM disk writes | 1 | 12-07 f1 | no (proxy used) |
| OPNsense pf state counters | 1 | 12-28 f1 | the mechanism stays inferred |
| router store run_reports | 1 | 12-11 f3 | no |
| Forgejo CI status | 1 | 12-11 f1 | no |
| S3 intake receipts | 1 | 12-01 f1 | no (Loki used) |
| per-step CI duration metric | 1 | 12-24 f2 | no, but it is the reason for the gh paging cost |
| pods/log agent-coordinator, Loki arc-runners | 2 | 12-15 f2, 12-06 f1 | the 12-06 one is a self-limit, not a missing grant |
| Nov NodeDiskIOSaturation: node shell / talosctl for TRIM/discard state; nodes | 2 | 11-15 f2, 11-23 f1 | **yes**: no TRIM state read, so the session could not test the TRIM hypothesis |

**Denied or failed reads in tool results that were not reported as a TOOL_GAP** (grep over every `tool_result`; most matches for "error", "403" or "cannot" are log content, not failed reads; the failed reads are):
- 12-28: the gh **GitHub App rate limit, 403** (twice). Not reported.
- 12-28: `apps.frontendobservability.grafana.crossplane.io` Forbidden. Not reported.
- 12-29: `nodes/proxy` Forbidden on wk-01 (a kubelet stats read for the DiskPressure finding). Not reported.
- 12-29: `devbox: command not found` (twice). Not reported.
- 12-15 and 12-20: the Kargo, analysisruns and cronworkflows Forbiddens. Reported.
- 11-27 and 12-01: Prometheus `parse error` (4). Self-inflicted query errors, recovered.

**Reads that would have changed a verdict (my ranking):**
1. Node-level reads through talosctl: pcap or ethtool counters for wk-metal-01 (2 `unexplained`), and discard/fstrim state plus per-device latency for nx-01 (the November TRIM question).
2. The `workspaces.tf.upbound.io` CRD read (1 `unexplained`).
3. A per-step CI duration series or a larger GitHub budget. It would not change a verdict, but it would remove the most expensive repeated work.

### 6. The recurring blip alerts (30 d of Prometheus)

Method:
- `scripts/alerts_pull.py`: `ALERTS{alertstate="firing"}` at a 60 s step in 6-day chunks, from 2026-11-29T19:23Z to 2026-12-29T19:23Z (retention 31d). 640 series.
- `scripts/blips.py`: identity = alertname plus host-like labels. Episodes split on gaps over 5 min, or over the rule group's interval + 5 min (hourly groups from `/api/v1/rules`). Without that adjustment, the hourly-evaluated GithubCiWallTimeDrift and GithubCiWallTimeDriftBlind looked like 363 and 158 five-minute "blips". They are standing alerts with hourly samples.
- Triage resolved from the rule's own label, else from `kube-prometheus-stack-triage.yaml` (134 names).
- Filter: at least 5 distinct days, median episode under 4 h.

| Alert (identity) | Triage | Days | Episodes | Median / max min | Firing min | Dig's handling (33 nights) |
|---|---|---|---|---|---|---|
| InfoInhibitor (7 namespaces) | none | 5–30 | 10–397 | 1–20 / up to 9455 | – | excluded by the selector, by design |
| **AgentWorkerEgressDropped** | dig | 26 | 309 | 3 / 30 | 1693 | always explained: #4167 (22), FU-072 (11); **never dug** |
| BlockingCodeownerParkWaiting repo=homelab | none | 19 | 57 | 4 / 749 | 3851 | not dig-routed |
| UpgradeLeaseInFlight | none | 16 | 27 | 12 / 464 | 760 | not dig-routed |
| **RegistryMirrorColdBlobAbandoned** | dig | 15 | 19 | 31 / 57 | 682 | dug 3× (12-05, 12-13, 12-21), `explained` each time; held 15 nights |
| **NodeDiskIOSaturation** 192.168.2.58 nvme1n1 (nx-01) | dig | 12 | 29 | 10 / 296 | 828 | held by FU-093 on 18 nights; prior `cause-found` 3; never dug in Dec |
| **ControlPlaneNodeMemoryLow** wk-metal-02 | dig | 10 | 26 | 14 / 7295 | 11061 | FU-315 (11), re-tested 12-08 `explained`; standing 12-03…12-09, not a blip once it settles |
| **AgentLoopWorkflowsFailing** | dig | 9 | 17 | 43 / 50 | 548 | always FU-227 (passing mention, 13); **never dug** |
| CPUThrottlingHigh (2 instances) | none | 8 | 5–11 | 6–150 | – | not dig-routed |
| **AgentRunPhaseSlow** | dig | 8 | 16 | 22.5 / 92 | 418 | #3162 (4); not a candidate on most nights (<3/7 days until 12-26) |
| AgentAttentionStanding repo=homelab | none | 8 | 12 | 199.5 / 1675 | 4567 | not dig-routed |
| **NodeNetworkReceiveDropStorm** 192.168.2.182 enp0s25 (wk-metal-01) | dig | 7 | 12 | 21.5 / 76 | 285 | dug 11-27 and 12-09, both `unexplained`; held 11 nights by that verdict |
| **GarageClusterFlapping** (garage-0/1/2, one condition) | dig | 5 | 6 | 72 / 164 | ~555 | **never a candidate**: replayed days-in-window never reached 3 (max 2) |
| **GitFetchStalls** | dig | 5 | 3 | 170 / 180 | 434 | dug 12-28 `cause-found` → #5613 (open) |
| **WorkerPrNoActorStalled** repo=homelab | dig | 5 | 6 | 216 / 810 | 1698 | dug 12-15 `explained` (5 nights held) |

**What the dig-class blips mean.** Each rule expression is from `/api/v1/rules`. "Shown" means a query result; "inferred" means my reading.

1. **AgentWorkerEgressDropped**
   - Rule: `sum by (source)(rate(hubble_drop_total{reason="POLICY_DENIED",…}[5m])) > 0` for 2m. Any denied flow from an agent namespace fires it.
   - Shown: firing minutes come mostly from `source=homelab` (1188 of ~1744 samples), then oracle-fleet (481). Episode onsets cluster at 05–07Z and 21Z. Over 30 d, the drops matching the alert's exclusions go to ntp.ubuntu.com hosts and Canonical IPs (about 9 k in total), prometheus-community/kyverno helm repos (about 2.5 k) and 192.168.40.31 (about 1.5 k). Only 412 go to *anthropic*.
   - Inferred: an Ubuntu-based image in homelab rides tries NTP-over-TCP or connectivity checks, plus helm repo fetches, all blocked by policy. The open record (#4167, now closed, then FU-072) names a different destination.
   - Verdict: **real chronic condition and noise at the same time**. It is never dug, and it is suppressed by a mismatched record.
2. **RegistryMirrorColdBlobAbandoned**
   - Rule: a blob GET 5xx and a GET slower than 25 s in the same 30 m window.
   - Shown (from the dig's own findings): bursts when cold blobs are pulled after rescheduling or bumps.
   - Verdict: **noise by design**, about 30–60 min on 15 days. Either re-threshold it or make warming the fix. Three `explained` digs say the same thing.
3. **NodeDiskIOSaturation, nx-01**
   - Rule: stock, `rate(node_disk_io_time_weighted_seconds_total[5m]) > 10` for 30m.
   - Shown: Dec firing minutes per day were 12-04 12, 12-05 14, 12-12 101, 12-13 33, 12-14 9, 12-15 12, 12-21 67, 12-22 72, 12-23 350, 12-24 96, 12-25 55, 12-26 7. Onsets fall at 14Z and 20–22Z. Nothing since 12-26. The 12-27 reboot swapped NVMe names, so the BC711 is now `nvme0` (finding 12-28 f3).
   - Inferred: CI/ARC write bursts on the BC711 (November findings). Hourly fstrim since 12-05 did not stop the episodes.
   - Verdict: **real chronic condition, unexplained since the trim**.
4. **ControlPlaneNodeMemoryLow, wk-metal-02.** Memory available under 35% on a control-plane node. It stood continuously from 12-03 to 12-09, until wk-metal-02 left control-plane duty (FU-315 and the 12-08 re-test). **Real; resolved by the role change.**
5. **AgentLoopWorkflowsFailing**
   - Rule: 3 or more Failed/Error Argo workflows per hour in agent namespaces.
   - Shown: mostly `agent-coordinator` (421 of 555 samples). 12-21 to 12-24 is the heaviest stretch (180 min on 12-21).
   - Verdict: **unknown**. Nobody dug it, and the record that hides it only says the rule shipped.
6. **AgentRunPhaseSlow.** The median phase time in the last hour is more than 2× the older median. Shown: phases `llm-loop` (243) and `devbox-install` (177), from 12-23 to 12-27. **Unknown**; probably real variance during the island port wave (inferred).
7. **NodeNetworkReceiveDropStorm, wk-metal-01.** More than 1000 rx drops/s for 90 m on the X240's enp0s25. Two digs: daily clusters at about 02:31Z and 05:01Z in November, and traffic-correlated bursts in December. **Unknown, blocked on a node capture** (TOOL_GAP).
8. **GarageClusterFlapping**
   - Rule: 5 or more failed health probes per hour.
   - Shown: firing days 12-08, 12-09, 12-22, 12-26 and 12-27, on all three Garage nodes together. That points to cluster-wide events, not one node.
   - Inferred: they coincide with the storage/Garage windows of 12-09/10 and the nx-02/nx-01 outages of 12-23 and 12-27 named in other findings.
   - Verdict: probably **real but explained by maintenance**. Never selected.
9. **GitFetchStalls.** 6 or more stalled git-fetch lines in 3 h (from Loki). Dug once: the pf NAT-state class on the CARP master, open as #5613. **Real.**
10. **WorkerPrNoActorStalled.** A worker PR untouched for over 3 h. Dug 12-15: three different PRs, each with its own trigger. **The rule working as designed.**

**NodeDiskIOSaturation and the "one instant read per day" question, tested directly:**
- The selector's day read is `max_over_time(ALERTS{alertstate="firing"}[1d])` at `now − k·1d` for k = 0..6 (`agents/deep-dig-select.sh:117–124`). That is a 24-hour window read, not an instant.
- Replay (`scripts/dayread_check.py`) over every explained alert on nights 12-07 to 12-29 (the full lookback inside retention): **digest `days_present` equals the replay on 274 of 276 alert-nights**. The 2 differences are on 12-07, the first night with a full lookback, where retention clips the oldest window.
- For NodeDiskIOSaturation the replay matched the digest on 16 of the 17 nights it was a candidate with a full lookback inside retention (3–6 days present). The one miss is 12-07, clipped by retention. **A true 03:30Z instant read would have seen it on 0 days every night** (positive control: the same instant method sees InfoInhibitor agent-coordinator on 29 of 30 days and ControlPlaneNodeMemoryLow on 7 days while it was standing).
- So the selector saw the short episodes every night they reached 3 of 7 days. **What kept it out:**
  - Nov 1–26: the 7-day prior-finding hold after each dig (10-30, 11-07, 11-15, 11-23; `data-nov/` digests).
  - 11-27 to 11-29: the 11-23 `cause-found` hold.
  - 12-06 onward: **follow-up FU-093** on all 18 nights it was a candidate (`nights.json`).
  - Other nights: fewer than 3 days present.
  - The re-test could never fire: the alert was `firing: false` at every 03:30Z read (digest `firing` field), and `stale_explanation` requires `true`.
  - It was never grouped and deferred.

### Not verified

- Whether the November NodeDiskIOSaturation findings were ever read or ruled by intake. The fate gauge no longer carries November ids; #3825 says no issue existed.
- Whether a "landed" fate was really caused by the dig finding. Several refs (#4034, #4123) existed before the finding cited them.
- The correctness of most `cause-found` causes. I checked only the ones in §2 marked confirmed or plausible, against later findings or issue states. #4204, #5636 and #5613 were not checked.
- The mapping of the AgentWorkerEgressDropped drops to a workload, and the destination port. The `destination_port` label is absent in the query result.
- GarageClusterFlapping's link to maintenance windows. I did not read the window ConfigMap.
- AgentLoopWorkflowsFailing and AgentRunPhaseSlow causes. No query beyond label breakdowns.
- Session wall time is from transcript timestamps, not the Argo workflow duration.
- The `files` tool-category count is inflated by pipes. The category split is a regex over Bash commands, not a parser.
- RBAC on the 12-15 widening: I inferred it from the rendered brief text, not by reading the RBAC object.
- That the 9 no-session nights also had no silent workflow failures. I read the bucket only, not Argo history.
