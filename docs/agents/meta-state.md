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

- **PICKUP (2026-12-23 — nx-02 recovered 13:56Z, router back on it 14:09Z, all backups archiving).** Owed: REPLACE the boot SSD (the
  same drive has left the bus twice, 32 days apart; a mirror is lesson 2) and CPU headroom for a wk-04 outage (lesson 6):
  `docs/incidents/2026-11-20-nx-02-boot-disk.md` §Recurrence 2026-12-23.
- **⚑ ANTHROPIC PROMO 2026-12-21 → 2027-01-03 (operator, verbatim):** "As a holiday gift, you get up to 2x usage until
  Jan 3, 4 PM PT, plus a limit reset to use by Dec 25, 9:59 AM GMT+2. Usage limits and terms apply." / "Your usage goes
  twice as far until Jan 3. What you've used so far stays on the bar, and it fills half as fast from here." EFFECT on the
  gateway's numbers: the anthropic rail's utilization meter fills at ~half rate per token until 2027-01-03 ~00:00Z (+ a
  one-off reset by 12-25 07:59Z) — `gateway_subscription_utilization{rail="anthropic"}`, the 0.95 latch (0.99 from 12-23 09:02Z to 16:43Z), and any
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
  8. Small closes, rec in brackets: #1280 (close), #1237 (close, superseded by #3714), #3424 (close, children done),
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
- **⚑ PICKUP (2026-12-21 — router MASTER legs; FU-297/FU-298; operator: NO other router edits until done).** #4790 +
  #4792 merged 12-21; both MASTER legs `shadow` on master. Firmware MASTER shadow pass clean 12-22 04:44Z ("would
  update nx02 26.7.5 → 26.7.11p3"); converge MASTER shadow NOT yet seen (no router-path span since #4792;
  `ansible-confirmed-opnsense-master` absent) — re-read or hand `converge nx02`, seed the marker if it says live-drift.
  Then (2) operator flips firmware `master: on` → nx02 update ATTENDED (first unattended swap of `.1`); (3) converge
  `master: on`, first pass attended; (4) FU-298 (a) pin `oxlorg.opnsense` 26.7.11 + drop the `raw` neighbours;
  (5) a few days of `state-mismatch` reads on the new pf (GitFetchStalls 0 in 24 h) → then router fix (a) `no-sync`.
  Facts: maintenance persists across reboot (`rc.syshook.d/early/90-carp`); one CARP vhid, nx02 advskew 0 / pve 100,
  preempt 1; both nodes 11/11 BGP. Unproven live (#3539/#3528): "PASS carried from" on a bot update. 27.1 MAJOR trial
  on the drill VM (report-only) when offered.
- **⚑ PICKUP (2026-12-23 22:10Z — FOUR island drives, scan + gateway + launch + retro; for a fresh `/island-drive scan`, same night).**
  Logs `.claude/skills/island-drive/logs/{scan,gateway,launch,retro}-2026-12-23.jsonl`. The gateway's pipeline read needs
  `--title-re '^(post-launch: )?(Goal: )?gateway' --prefix gateway/ --ns homelab`. Re-ruling waits: scan yes, gateway after a clash check,
  launch + retro (not live) yes; search the record before asking the operator (SKILL.md).
  - **Operator, 12-23 evening:** launch goes to the front; the old launcher takes only changes that cannot wait, and each updates the launch
    page; "put them in and monitor what happens" (no approval asked for either half). = ADR-178.
  - **ADR-178, FINISH IT:** (1) PR #5152 (script, pre-push leg, intake rule, ADR) is armed; an independent review was running at the handover:
    read or repeat it over #5152 AND the second half BEFORE step 2, and fix what it finds. (2) After #5152 merges, push the second half direct to
    master: the one commit on branch `direct/old-launcher-ci` (`ci.yaml` step, `.agents/review.md` rule); cherry-pick it alone, delete the branch.
    (3) Watch: the first PRs that touch a member file, and any false red. #5105 and #5147 carry their lines already.
  - **Launch, four Goals on their own bases:** #5113 pod (#5114 riding → #5115 #5116), #5117 card (#5119 #5120 riding → #5121), #5118 pre-flight
    (#5096 merged, #5123 riding → #5122; its `dispatch.md` re-read is done, clean), #5124 outcome + budget (#5125 → #5126 #5127 #5128; #5129).
    Add to #5021's list the seven parts of the old manifest no page covers (scratch report, in the 22:10Z launch log record).
  - **Launch admission shadow** (LIVE 12-23T18:53Z): no miss so far. Flip PR (`LAUNCH_ISLAND_FALLBACK_DEFAULT=0`) no earlier than
    12-24T18:53Z, with ≥40 runs, ≥10 workers', no `launch_island_shadow_last_miss_*`; `admission.md`'s same-key rule (#3713) is stale since #5099.
  - **One worker per pass:** every launch of a scan pass gets the same `--wip` (live + 1), so most are refused and requeued. Fix #5142 (Goal
    #5141) queued; read its PR yourself: the repair pass's holds had no second review. Merge convoy: #5101 (PR #5143, CHANGES_REQUESTED) and
    #5100 (PR #5148). #5088 waits on #5101; #3448's next leg waits for Goal #5133 on master, not for #5088's close.
  - **Scan flip watch until 12-24T07:33Z**: `scan_island_member_erred{member="scan"}` 0 all evening. **Revert**: `SCAN_ISLAND_FALLBACK` to `"1"` in
    `agents/coordinator/coordinate-argo.yaml` and the platform branch of the AgentStack Composition. Closes clean → a log record, then a sitting
    re-reads #3891 and #4920 (no `arbitrate` dispatch since the flip).
  - **Retro: hold Goal #5134's assembly off master until 12-24T08:00Z** (PR #5173, held as a DRAFT: a disarmed PR is re-armed by the review reflex; `gh pr ready` + arm after the judgement): #5080 edits `pipeline.py`, which the first
    island `reconcile` at 07:30Z runs. Children left: PRs #5145 (CHANGES_REQUESTED), #5149. Judge that run by
    `retro_island_member_last_run_timestamp_seconds{member="reconcile",impl="new"}` AFTER 07:30Z, `erred` 0, `findings.json` `checked_at` of that run,
    ≥ 67 findings. **Revert**: `RETRO_ISLAND_FALLBACK_DEFAULT=1` in `islands/retro/bin/member.sh`.
  - **Gateway:** #5105 (circles + sleep onto the gateway) needs the bots again, then THE OPERATOR's approval: the seat merged master into it at 21:42Z,
    and its paths are in no codeowner-read family. After it merges: the first `gateway_sessions_total{stack=~"circles|sleep"}` above 0. #5147 (#5040, git
    broker callers; `agents/agent-session.sh` among others) is a codeowner read. #5146 = assembly of Goal #5046, CHANGES_REQUESTED. #5110 (#5054): body
    edited 21:42Z for a re-review. Then #5050; #4822 after #5105.
  - **For the operator:** Talos 1.14 is out of upstream support since 12-23 (FU-319: Kubernetes first, or Talos first?); no per-ride money cap on the
    paid rail (#5129, written as the drive's ⚖). `agent-transcripts` is at 81 % of 20Gi, ~10 days left (FU-228).
  - Seat's: #5051 (the rows lens is skipped or unmasked on some bodies). `/work/repo` in the container is a leftover test clone.
- **Worker egress alert (12-23):** three causes, three merged fixes: plugin auto-update (#5017), the image mirrors' :443 (#5019, #3712 closed
  with proof), the chart-host probe (#5037). NEXT: five homelab rides started after 13:07Z with no drops to `api.anthropic.com` or the chart
  hosts → close #4167 (`hubble_drop_total{source="homelab"}`; #5047's ride is older and still drops).
- **Seat handoffs waiting** in `/workspace/.handoff/seat/`: four files of 12-22/12-23 (`/handoff`).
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
  levers 2–4; FU-102 Read 1 (`/probe-read`, watermark `20261221T064350Z`); #4659 steps 4–5 (shared run script;
  intake's three `claude -p`). Later sittings: effort per role; levelling load across subscriptions — both wait on
  baseline numbers (after 2027-01-04). `GatewayDispatchShareBelowTarget` (firing since 12-19) = the 12-17..20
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
