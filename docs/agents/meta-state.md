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




## Live state (pruned 2026-10-24 — every bullet re-verified against GitHub/the cluster/the box that day; history is TICK-LOG's; the forward plan is the ROADMAP work map)

- **⚑ ANTHROPIC PROMO 2026-12-21 → 2027-01-03 (operator, verbatim):** "As a holiday gift, you get up to 2x usage until
  Jan 3, 4 PM PT, plus a limit reset to use by Dec 25, 9:59 AM GMT+2. Usage limits and terms apply." / "Your usage goes
  twice as far until Jan 3. What you've used so far stays on the bar, and it fills half as fast from here." EFFECT on the
  gateway's numbers: the anthropic rail's utilization meter fills at ~half rate per token until 2027-01-03 ~00:00Z (+ a
  one-off reset by 12-24 07:59Z) — `gateway_subscription_utilization{rail="anthropic"}`, the 0.95 latch, and any
  tokens→% fit read in this window are NOT baseline. The #2977 ~12-28 read (Fable multiplier refit from scope readings
  vs `claude_code_token_usage_tokens_total`) and the "week of baseline numbers" for the effort/levelling sittings must
  exclude 12-21 → 01-03 or correct ×2; re-baseline from 2027-01-04.
- **⚑ PICKUP (2026-12-21 — FU-320: price the whole delivery before setting intake limits; second-jail handoff,
  TICK-LOG 12-21 evening second-jail entry).** Owner: seat with the operator; five proposed rulings there, none
  authorized. NEXT: trace one complete delivery from intake selection through every PR round to closure, retry included,
  on #2977's gateway data; name the missing joins before choosing a limit; #4789 is the single-round comparison.
- **⚑ PICKUP (2026-12-21 afternoon — every stack onto the gateway; TICK-LOG 12-21 second entry).** Ruling #4746 (oracle
  first). NEXT: the agent-loop island's sitting rules #4749 (the launchers' three platform-only gates) — until it is built
  no oracle role but the prober rides `/sessions`; then read the first oracle coordinator/worker dispatch
  (`gateway_sessions_total{stack="oracle"}`), which releases #4751. NOT confirmed: #4761's callers are in the DEPLOYED
  policy. #2977 now waits on #4752 (PR #4760). OPEN, unread: why `AgentLoopWorkflowsFailing` fired 10:51Z and reverted
  the agent-coordinator deploy (#4744; the pin is still 2026.12.17). #4758 follow-ups, none filed: the ci-runner VMs
  carry no cache env (attended rebuild); the nested playwright container's reach to the PyPI cache is untested.
- **⚑ PICKUP (2026-12-21 — #2977 design sitting: subscription meters, per-role rulings; TICK-LOG 12-21).** READ IN A WEEK
  (~12-28): what the gateway island built from the #2977 comment of 12-21 (parts A–D: the `usage-scopes` header read, the
  scope gate, list price with cache reads free, the role's axis), then refit the Fable multiplier from the scope
  readings against `claude_code_token_usage_tokens_total` (seat = `stack="jail"`; method and scripts are NOT kept — the
  comment's F5 has the numbers). PR #4731 (intake step 4: branched cuts, closed #4560) MERGED 12-21 06:54Z on the bot's approval — first
  branched cut not yet observed (the scan island's next cut on #3448). #4704 check DONE: reviewer + specs reviewer admitted `claude/opus` on #4711 (12-20 22:13Z / 22:15Z). Fable scope
  at 39 % of its cap on 12-21 06:30Z, two days into the week — this sitting ran on Fable with five research subagents.
  12-21 EVENING (TICK-LOG same entry), open: (a) ROUTER FIX — HELD by the operator 12-21 night until the router migration is done (the MASTER legs #4790 firmware + #4792 converge landed, flipped `on`, nx02 on the new firmware, both auto-update legs proven); then nx02's firmware update (26.7.5 → 26.7.11p3 changes pf/pfsync code) re-read the `state-mismatch` rate first, one change at a time. Detector condition MET 12-21 ~21:00Z (3 live series, incl. #4790's reviewer). Was: once `GitFetchStalls` counts live stalls (series
  `loki_process_custom_git_fetch_tail_stall_lines_total`; none since the 18:45Z roll), `no-sync` on the outbound NAT
  WAN TCP 443 via opnsense-as-code in a window (read-only `pfctl -si` baseline; observe one :00 burst: state-mismatch
  flat, no frozen GitHub states) — operator-ruled; (b) MEASURE the uv lock collisions: count `uv-sync-retry:` lines in
  ARC CI logs (#4784) after ~2 weeks; flock on Longhorn NFSv4.1 is impossible (drill), the next options are another
  filesystem or a uv workaround (`--no-install-project` / `--no-editable`, per-slot checkout path) — operator: retry
  first, then measure; (c) #4786 MERGED 20:17Z — the scan island's own pick (`review_reflex`) lacks the same-patch hold,
  ruled `new` in `islands/scan/tests/comparison/review-pick.rulings` → the scan island's lane (an island-intake text input); (d) `.github/workflows/ci.yaml` steps for the
  chart-revert self-test and `uv-sync-retry-test.sh` (operator-lane; both run in diff-ci/pre-push only); (e) #4783's
  skip path unproven live — read the receiver log the next time `AgentLoopWorkflowsFailing` fires.
  Handoffs FILED 12-21 (TICK-LOG 12-21 takeover entry). Open from them: #4765 operator ruling (A/B/C, the latch's
  dead Go id); #4768 → a ride touching `agents/**` = codeowner read (until then #4775 is inert, circles/sleep boards
  stale); two loop-component forks held for the operator (chart-revert candidate predicate — weigh against the #4744
  read; a Renovate rebase re-opens review — same-patch case in the own-verdict predicate); RBAC Layer-1 rulings
  (CNPG `clusters` read, `workspaces.tf.upbound.io` check, `ephemeralrunners`; janitor sweep 6 script-or-drop);
  intake spend levers 2–4 (Sources rows + `touched_rules` in agent-base, specs-reviewer incremental re-push, no
  in-session wait >5 min). FU-102 Read 1 (`/probe-read`, watermark `20261221T064350Z`). `GatewayDispatchShareBelowTarget`
  (cause not read), #4705/#4703 open with no ruling, #4659 steps 4–5. Later design sittings the operator named: effort per role; levelling load
  across subscriptions in the gateway — both wait on a week of baseline numbers.
- **⚑ PICKUP (2026-12-18 — codex fallover read + fixes; TICK-LOG 12-18).** Merged #4678 (single-harness admit),
  #4676 (codex worker PATH), #4675 (reviewer own-verdict gate). #4677's reviewer half landed 12-20 (#4679 / #4700); the island-rules digest PR head can't take a fix round (rides push `fix/` only); the
  launch island's Python `gateway_admit.py` does not yet send the single harness (#4678 body). CHECK after the
  12-19 22:00Z reset: #4668 re-dispatches and a codex worker ride opens its PR.
- **⚑ PICKUP (2026-12-17 — codex for the claude-only callers, #4659; TICK-LOG 12-17).** Steps 1–3 DONE: reviewer
  codex arm (#4660, reasoning medium #4664), coordinator codex arm (#4665 — prompt via a FILE: the 161 KB brief
  exceeds MAX_ARG_STRLEN as argv). #4657 (codex worker rides hung on stdin) fixed by #4666. NEXT: watch the first
  coordinator tick the gateway admits on codex (pod log `rail=codex`, transcript `harness: codex`); its pod still
  carries the FU-088 `subscription-session: claude` label (over-count, header-noted). CHECK: the codex heavy list
  moved off the 18:24Z derivation (`GET /catalog/tiers`); compare the next codex verdicts with a seat review.
  Anthropic resets ~12-19 22:00Z.
- **⚑ PICKUP (2026-12-16 — CI health + caches; detail TICK-LOG 12-16).** LIVE: CI Health (`ci-health`) and Caches
  (`caches`) dashboards, `AgentLedger*` + `Cache*` alerts. OPERATOR: close #1280 (evidence in its TICK-LOG entry)?
  Open thresholds: the Cache* alerts are a coarse floor — re-size from ~2 weeks of data (bot comment on #4628:
  devbox-search `none` 503s sit in the CacheServingErrors denominator). Discussed, not filed: ci-cause class
  definitions in README §ci-cause + review rulings writing no `ci-cause:` line; runner-loss series ("failed, no failed
  step") in the github-exporter; arc-uv-cache I/O probe. Next week: FU-332. (CI runners through the npm + PyPI caches: done 12-21, #4758.)
- **⚑ PICKUP (2026-12-14 late — scan island #3448 split; TICK-LOG 12-14).** #3448 body trimmed 62k → 25k (archive comment
  7714419167); FLEET/REFLEX-GATE/-DECORRELATE proxy reads split to #4559. Lane idle 10:35Z → day end = the
  `INTAKE_DAILY_MAX=6` cap (operator-confirmed). TEST: the first sitting on #3448 after 00:00Z 12-15 — does it cut
  the next parts (no-op-round check, `state-fp:merge-conflict:` write, …) as a `blockedBy` chain? If it cuts one again,
  that is #4560 (intake cut depth) unfixed; rule #4560 on the intake island's next sitting.
- **⚑ PICKUP (2026-12-14 — gateway HA, from the second jail; detail TICK-LOG 12-14).** OPERATOR: rule Goal #4465's
  verdict from issuecomment-7705609181 (open points: reviewer rides record no outcome, 0 of 332 in 7 d; drill 2 was a
  --pod-selector drain, not a full node; no opencode/codex worker ride covered) → then archive FU-271. SEAT: on/after
  2026-12-28 a PR drops `pvc.yaml` from argocd/resources/agent-gateway/kustomization.yaml (SQLite rollback window
  over; the app prunes the PVC). SEAT: agent-gateway-pg is the 4th platform CNPG cluster pinned to m70s/hp-01
  (Goal pin 8) — decide whether the pattern spreads.
- **⚑ PICKUP (2026-12-14 wind-down — primary seat; detail TICK-LOG 12-14).** Landed: #4502, #4539, #4548, #4546/#4547,
  #4556 (agent* dashboards by owner). DUE: 12-16 RE-READ nx-02 nvme1 daily writes (was ~273, wk-04 sda ~227) — FU-328's
  next lever only after that (operator: no disk change before the writers are cut); the first reviewer strike under
  #4548 (an outcome row for a `review-homelab-*` session). #4465 verdict: seat advised HOLD — two acid-test legs
  unmet (outcome recorded on a streaming ride — possible since #4548; a full-node drain, wk-01 the clean pick) + a few
  clean days; the operator has no HA panels to read → #4552 (gateway observability design: HA row, live tier → rail/model
  table, spend from the gateway) is the gateway island's. Sunday 12-20 ~03:46Z drill: `mgmt_opnsense_drill_version_match`
  1, score ~4 (#4497). Exporter job series ~1300 (983 on 12-14); maxRunners 12 under a weekday burst (12-14: peak 9).
  OPERATOR, open: none from this session's list (Cloudflare, GitHub applies, governance edits, both loop rulings done).
- **⚑ PICKUP (2026-12-13 — second-jail handoffs 12-11 → 12-12 filed; detail in TICK-LOG 12-11/12-12).** SEAT: Goal #4409
  (Islands dashboard) — publisher scheduled (#4482, 12-13); left: its verdict, "Pipeline read — age" < 30 min over the scheduled runs. Retro: check the 05:00Z sittings cut
  #4326/#3730's next legs; a transcripts-bucket row in `docs/intake/retro.md` (small PR). #4366: read a sitting for a
  `stopping them` line. Reviewer took 3 h to re-dispatch #4410 (scan intake input). OPERATOR: #4362 (armed major +
  CHANGES_REQUESTED, no actor) and the old scan's merge-conflict × CHANGES_REQUESTED stopgap (#3841/#4382) — both loop
  picks; host `devbox run github-tofu apply` for #4438's creation policies (better after a secret-scanning PR for public
  repos — held by the mint gate, build it); route the private 2026-12 security re-review (84 untracked rows; FU-331 filed);
  26 docs-comb rulings in TICK-LOG 12-12.
- **⚑ PICKUP (2026-12-11 — Forgejo repos as code, ADR-173).** LIVE: `tofu/forgejo` root (#4347/#4344; `devbox run
  forgejo-tofu plan|apply`, 11 repos adopted, org `teststuffstash-mirror` (renamed in place, #4351) + 20 empty copy targets, `teststuff/teststuff-site`
  publishing). Sync job LIVE (#4346, ns `github-mirror`, every 6 h): the `homelab-mirror` App is registered (#4355), first run 12-11 16:31Z
  synced 20/20. Default-branch fix #4356 (homelab copy repaired; alert `GithubMirrorDefaultBranchMismatch`). Private repo
  names live in Forgejo `teststuff/homelab-private` `forgejo/repos.yaml` (#4357; checkout `/workspace/homelab-private`;
  the wrapper fetches it per run); `presentations`/`therapy`/`car-fleet` deleted on GitHub 12-11, copies kept archived. OWED:
  (b) DONE #4350 — bot `github-mirror` + write team in tofu, token via `devbox run forgejo-tofu rotate-mirror-token`
  (in the cluster Secret); (c) DONE direct `cffebf4ef` — Renovate foreign-roots += `tofu/forgejo/**`, `ci.yaml` step `github-mirror-test`;
  (d) DONE — `sleep-lab` mirrors + org deleted, FU-007 archived. Forgejo access as code (ADR-174) LIVE on the
  homelab side 12-11: run-token library + sync on per-run tokens (#4358), operator SSH/GPG keys in `keys.tf` (#4359), bot
  `jail-<scope>` per scoped jail (life-codex, games, kindergarten, school) + `scripts/forgejo-jail-token.sh` (#4360);
  tokens `teststuff-bootstrap`, `registry-write`, `jail-api` revoked, wallet `forgejo-api-token` removed; claude-jail #21
  merged (`FORGEJO_TOKEN` + `tea` gone). DONE 12-12: the `FORGEJO_TOKEN=` line is out of the host `.env`; the owner's
  `gitsyncmarks` token is revoked (the extension holds the bot's — no bot-authored commit seen yet, newest is 12-10);
  #4361 merged in a window, Forgejo restarted, a `jail-games` token's fork answers 409 "reached maximum limit";
  claude-jail #22 MERGED, pulled and launched end to end (`life-codex --shell`: refs over HTTPS with the bot's
  token, revoked on exit, list empty after). FU-330 is ruled (pickup below). OPERATOR: #22's open HIGH:
  the `platform` stack jail mounts the homelab checkout read-write, so it can rewrite what the host launcher runs
  (mint helper, `tofu/kubeconfig`) — closing it means that jail stops mounting the host checkout read-write
  (operator ruling). `games`/`kindergarten`/`school` are still mono aliases: their bots apply only once launched scoped.
- **⚑ PICKUP (2026-12-12 — registry push per path, FU-330).** LIVE: nginx per-path users (#4404, restart 20:47Z in
  a window, live proof 40/40), the four Forgejo sites publish as their own user (#4432; access log shows each
  user's 201s, pods rolled). oracle-fleet leg DONE 2026-12-13: #4434 merged, oracle-iac#1247 merged (the ExternalSecret
  reads `REGISTRY_PUSH_TOKEN_ORACLE_FLEET`, SecretSynced), operator ran the host `github-secrets-sync` (ALLURE_S3_*,
  ERT_S3_READER_*, REGISTRY_PUSH_TOKEN set). Then FU-330's tail: fallback removal,
  `releaser` rotation (breaks agent-runtime/agent-coordinator pushes until re-synced), the `ci.yaml` step
  (operator-direct), and ADR-121 still names one push credential.
- **⚑ PICKUP (2026-12-09 — Garage on dedicated disks, FU-137: ALL THREE LEGS RAN; ledger §2026-12-08/09).** garage-2
  lives on wk-02 `intel0` (zone `proxmox`, layout v7, `partition: 0`, mx500 back to `bulk` alone). Close-out PR #4254
  (ledger, zone set, capability-ledger row) merged. wk-02 facts a later session needs: VM 8112 carries a
  ROOT-set `args: -set device.hostpci0.x-msix-relocation=bar2` (tofu ignores `kvm_arguments`, #4248) — a recreate of
  wk-02 stops at tofu's VM start, hand steps in `tofu/README.md` §PCI passthrough. BUILT 12-09 (#4256, merged, no pod roll): the PEER metadata
  seed for a fresh-volume zone rotation — `scripts/garage-meta-seed.sh order|send` + a `meta-rotate.sh` branch;
  garage.md step 8 + §The loop as built carry the recipe. NEVER RUN LIVE: the first real rotation proves the
  read-only mount of a peer's data volume, the transfer rate, Garage's start on a seeded DB with no layout role
  (assign new id + remove old in ONE layout version), and the counter tables (`garage bucket info` compare).
  OPERATOR-LANE: `ci.yaml` steps for `meta-rotate-test.sh` and `garage-meta-seed-test.sh` (PR body has them). Research verdict on the engine cost
  is in the ledger entry; raw-XFS / `metadata_fsync` stay FU-223's. Also owed, unchanged: `diskSelector` on
  `longhorn-local-xfs` itself + `allow-empty-disk-selector-volume=false` (attended, class replace); wk-metal-01 is a kata node again, LIVE 2026-12-10 08:03Z (#4255; attended re-image, TICK-LOG §2026-12-10 morning).
  BOX STATE 2026-12-10 20:30Z: master stamped through every merge of the day, no refusal, no post-check marker.
  Router pair converged (dnsmasq + Kea 0 differences on both nodes). NOT YET SEEN LIVE, each waits for the next
  main-root Talos apply or rollout: #4273's exit-5 `needs-human` park and a rollout with no taint refusal; #4277
  (no `cmp` error, no talosconfig rewrite line); #4285 (the post-check passing `--node` and skipping
  `scope: vendor` alerts). "Management box — now" first row: panels + queries confirmed, pixels never seen.
  SUBSCRIPTION CREDENTIAL: all three steps live (#4284, #4286, #4323 merged 2026-12-11 08:21Z — the eleven
  in-namespace `claude-session` copies are gone, the `agent-egress/claude-session-<ns>` ones serve; only the
  homelab identity's ref has carried a live request, the other ten match by content). Token rotation is the
  operator's call. Gateway rollouts drop in-flight sessions for ~4 min (single Recreate replica) — FU-271 sighting.
  hp-01: image-GC floor 60/50 live on every metal node (#4274), default disk 79 → 31 %, alert cleared.
  OPERATOR QUESTIONS LEFT OPEN (oracle handoffs, answers in oracle `done/`): a research-ride route from intake
  (seat recommends no), a refused experiment stays `deferred (fact)` (recommend yes). (PyPI-cache leg + index env
  for the intake sitting: done, #4324.) Goal-end design parked:
  `docs/spikes/goal-end-conditions.md`. `ci.yaml` has no `node-recreate-self-test` step (operator-direct
  file).
- **⚑ PICKUP (2026-12-10 — disk wear, FU-328; the wk-04 live test is answered: probes write ~0, ledger §2026-12-10).**
  #4294 `ImagePinDrift` MERGED + verified live (pending on agent-base 2026.11.16, arc-runner 2026.10.7, coordinator
  2026.10.10 + 10.5; fires ~12-13). Deploy-pins agent-runtime#205 + agent-coordinator#37 admin-merged (operator's
  word; seat reviews on the PRs) — write whichever pin file exists + the Component line; first live run on the old
  layout clean (#4296 merged, #4298 open). NEXT: (1) after #4298 lands, rebase #4299 (the move to
  `argocd/components/agent-images/`, DIRTY vs #4296, UNARMED — every launcher's pin path moves, merge attended)
  and re-render; read its new chart-revert rule as a design point (an agent-base pin line in the shared Component
  is skipped when picking the coordinator pin to revert — fu-1990 design Part 7); open a window, arm, watch.
  (2) After merge, operator-direct: CODEOWNERS (`/agents/images.env` carve-out stale, `/agents/coordinator/
  kustomization.yaml` carve-out droppable), `.agents/review.md:39`, `.agents/fix.yaml:119`, `tofu/github/` comments;
  then the deploy-pins drop the old path (guarded file → seat-review + admin merge). (3) arc-runner 2026.10.7 lives in
  oracle-iac `oracle-fleet/infra/workflow-{retention,whatif,edge-contract}.yaml` — an outbound notice to oracle
  (Renovate customManager, ADR-166 7-day delay). (4) FU-328 next 2 (`imageMinimumGCAge` + bigger worker `/var`) is
  the operator's ruling — not yet asked as a concrete pick. `DiskWearRateHigh` on nx-02 is a stale 7-d slope until ~12-15/16: read
  `increase(node_disk_written_bytes_total{instance="192.168.2.59:9100",device="nvme1n1"}[1d])` (~180 GB) before acting.
- **⚑ PICKUP (2026-12-13 wind-down — spend attribution; the operator runs a FULL design session on it).** Direction:
  cost is attributable per island / role / stack so each optimizes itself and weighs cost in its decisions (not for
  billing; oracle-fleet's MCP-description token tax is the model). What exists: the gateway logs every request with its
  session and four token classes, and each dispatch with stack/role/task/model (Loki, tenant `agent-egress`);
  `gateway_tokens_total` carries role and stack since #4575 (12-15), no model; the cost ledger is a `⚑ gap` in `gateway/specs/endpoints/metrics.md`.
  First numbers: TICK-LOG 12-13 wind-down. WATCH meanwhile: `gateway_subscription_utilization{rail="anthropic",window="7d"}`
  (0.24 at 21:13Z, latch at 0.95, reset 12-19 22:00Z) — if it runs ahead of ~0.13/day, lower `INTAKE_DAILY_MAX` (6) first.
  No design was done in the wind-down session; do not build attribution before that session.
- **⚑ PICKUP (2026-12-13 late — scan island on hourly intake ticks; TICK-LOG 12-13 late).** (a) OBSERVED 12-13 22:39Z: the
  22:00Z tick re-read #3448 unattended and cut #4503 (one slice, as designed). Still to watch: a tick that re-reads
  #3448 with a part still moving = the `Origin:` hold (#4487) missed.
  Cap: `INTAKE_DAILY_MAX=6` per UTC day — a `hold: daily cap` line in Loki (tenant `agent-coordinator`) means raise it or
  accept. (b) OPERATOR, open: add `launch` / `retro` to `INTAKE_HOURLY_ISLANDS` (each has trackers whose wait ended: #3861,
  #4024, #3730). (c) "Slow down" = delete the second `schedules` line in `island-intake-argo.yaml`; its replacement is a
  ring from the scan island when a blocker closes, after the switch-over (no item filed — it is a scan requirement to cut
  then). (d) Still from 12-10: #3890 should be a `reread` carrying `answered`, ruled `goal` under the 12-08 YES.
- **⚑ PICKUP (2026-12-06 — live pages, from the 12-05 second-jail handoff).** storage (#4159 + demand rows #4194) and
  disks (#4195) pages render in-cluster. OWED: (4) the next island-intake sitting pod has `/work/homelab/live/storage.md`
  (sidecar log `live-pages:` lines); then the TEST: substrate intake re-reads #4034 against `live/storage.md` and its
  ruling is compared with draft #4151 (never merge/arm #4151). Trim cadence: VERDICT 2026-12-13 keep hourly (matched-load
  p50 52 → 28 ms; PR #4455). NEXT: carry the purchase ranking (spare area first) to the hardware repo's R2.
- **⚑ PICKUP (2026-12-12 — iac-sentinel verdict reuse, #4433).** MERGED 2026-12-12 23:52Z. READ: the next sentinel ring's log shows
  `verdict key …` + `already judged … reused` lines and its run time drops from 5–11 min to the new heads' cost (the
  first ring re-posts every head once with the `[key:…]` tag). Same night: ARC maxRunners 8 → 12 (#4435, seat-reviewed,
  admin-merged) — if rides go Pending on nx-01, come back down.

- **⚑ PICKUP (2026-12-05 — automerge stamp, ADR-170 phase 2 DONE).** Callers + reusable deleted, REVIEWER_APP_* org
  secrets destroyed (operator host apply, 4 destroys). Residue: drop coordinator-scan.sh's legacy hosted-body arm in
  ss_stamp_jq (+ its stamp-and-label fixture) once openrouter-operator#110/#111 — the last open PRs with a hosted
  stamp — are closed. Also queued for agent-loop intake from r14: #4109, #4110.

- **⚑ PICKUP (2026-12-22 — router MASTER legs; TICK-LOG 12-21 night; supersedes the 12-04 router-build bullet).**
  LIVE: test-VM leg `on`; BACKUP leg `on` — first UNATTENDED update 12-19 05:13Z (opnsense-pve → 26.7.11p3,
  os-frr 2.1_1). nx02 still 26.7.5 / os-frr 1.55, `MgmtRouterFirmwareBehind` firing. MERGED 12-21 21:55Z: #4790 —
  the firmware MASTER leg (`router_firmware.master.mode: shadow`; maintenance over root ssh, canary = check + live
  reads on the peer as MASTER, never a rollback of the node holding `.1`, `maint-failed`/`snapshot-failed`/
  `canary-failed` STOP + `MgmtRouterFirmwareMasterStopped`). #4792 — the class-9 MASTER converge
  (`apply_ansible.opnsense.master: shadow`, `master_cap_min` 75, own lease `ansible/opnsense-master`, shared
  `ans_carp_maint`/`ans_live` in mgmt-ansible.sh, cross-lease exclusion with the firmware legs) — MERGED 12-22 (bf3f4050, one review round).
  NEXT, in order (operator: no other router edits until done): (1) after #4792 merges, read one shadow pass of each
  (`journalctl -u mgmt-router-firmware`; the mgmt-apply journal on a router-path span or re-read) — seed
  `ansible-confirmed-opnsense-master` after a hand `converge nx02` if the converge shadow says live-drift;
  (2) operator flips `router_firmware.master.mode: on` → the first box-run nx02 update ATTENDED (first unattended
  swap of `.1`); (3) flip the converge `master: on`, first pass attended; (4) both nodes on 26.7.11p3 → FU-298 (a)
  pin `oxlorg.opnsense` 26.7.11 + drop the `raw` neighbours; (5) a few days of stall/`state-mismatch` reads on the
  new pf → then decide router fix (a) `no-sync`. Facts: maintenance persists across reboot (`rc.syshook.d/early/90-carp`);
  one CARP vhid, nx02 advskew 0 / pve 100, preempt 1; both nodes 11/11 BGP. Still open from the 12-04 bullet: the
  27.1 MAJOR trial on the drill VM (report-only) when offered; FU-297 (3)/(4).

- **⚑ PICKUP (2026-12-08 ~21:50Z — scan island, after the verdict sweep; TICK-LOG 12-08).** No drive ran; the loop was
  left to cook overnight (operator: read in the morning where it still needs a seat, then `/island-drive scan` in a
  fresh session if the lane idled).
  - **Goals**: 14 closed `goal/validated` (the 13 "Production-leg: nothing deploys" ones + #4141 signals). OPEN: #4140
    (reflex switch-over, assembled by PR #4187 at 20:16Z; first island run 20:30Z clean — give it days), #3874
    (updater + handoff, 7 clean days — verdict is the operator's, recommended validate), #3389 (held: #3448 is its open
    child — detach or close first). The 13 closed Goals' post-launch buckets are still open and empty.
  - **Scan pass**: #3448 → `blocked-on: issue=4220` (the structural hold, cut 21:31Z; check it got queued and rode).
  - **Dispatch switch-over**: operator ruled YES on #3890 (comment 21:4xZ: a caller child may edit
    `agents/coordinator-session.sh`'s atomic-gate block + create pipe, one `env:` line per replay fixture);
    `agent/blocked` removed so the 05:00Z island-intake reads it from the pile and cuts the Goal. Verify that happened.
  - **Stall cause fixed**: waits on a Goal issue never ended (a Goal closes at verdict, not assembly) → PR #4219: the
    intake selector treats a `goal/post-launch` target as landed. The label→instant derivation is proven by one live read only.
  - **Unlooked**: intake run `island-intake-frfl2`'s gateway sitting failed once ("pod deleted" after 22 min), retry
    succeeded. SCAN-REFLEX-BREAKER's rounds-ceiling gap names closed Goal #3878 as owner — needs a new one before the
    other stacks' reflex switches. Proposal not yet designed: a shadow run of the island's scan pass beside the old scan
    (unit-difference report; feeds SCAN-SIGNAL-REVERT #3891). 17 other `blocked-on: human` items platform-wide, unread.
  - Still untracked from the 11-30/12-05 drives: `BlockingCodeownerParkWaiting` on goal-base/merged PRs; #4002
    (cancel-in-progress cancels the newer `ci`); a description-only CHANGES_REQUESTED deadlocks. Open: #4167.
- **⚑ PICKUP (2026-11-29 — scan-island queueing + codeowner-path unblocks; TICK-LOG 11-28 late).** NEXT:
  - **#3845 (no-actor detector) is QUEUED** for a ride; when it merges, #3846 (merge-conflict takes a pushed-round
    CR PR) re-rules on the next scan sitting. #3826 queued too (`agents/**` → parks for the ADR-110 read).
  - **Operator read-after:** #3848, #3850, #3851, #3852, #3855, #3856, #3857 merged on bot approval alone.
    #3773 (FU-147) closed by the operator 11-29.
  - **#1898 / #3855:** first worker ride after 23:30Z should read its CI with `gh run list` without a 403.
- **⚑ PICKUP (2026-11-28 — Python 3.15 platform catch-up; TICK-LOG 11-27 late).** Merged: allure#36, openrouter-operator#123
  + #124 (pin guard admits a whole-set Python move), homelab#3833 (root devbox + pods + `python-set.py` check). NEXT:
  - agent-runtime#196 (agent-base → 3.15) merged 11-28 16:05Z, image built, deploy pin homelab#3844 merged 16:20Z
    (`2026.11.28-gdc5b3f403519`). NEXT: read the first worker ride's `agent-finalize` on it (bookkeeping lines, no traceback).
  - Operator items done 11-28: #195 closed (transient nix fetch), agent-runtime#197 pins `devbox-version` (unit red
    → green unblocks #196's review — the reflex reads ANY red check as not-green), `ci.yaml` comment fixed,
    `flash-irrigation` venv guard now rebuilds a stale-python venv (esphome 2026.11.1 validates on 3.15).
    `ansible/controller-env` python313 lags ansible-core's 3.14 (router-class change, not a platform pin).
- **⚑ PICKUP (2026-11-27 — the 11-25 list worked off; TICK-LOG 11-27).**
  - **Goal #3305 is live (2026-11-27):** #3784 merged 09:28Z, deployed as `2026.11.27-ge1cae356dd7c` (#3827). Read at
    11:30Z: `gateway_tier_evidence_age_seconds` = 41333 (the derivation's age, ~11.5 h), `TierEvidenceStale` not firing.
    Left: the Goal's post-launch edit (`argocd/resources/agent-gateway/` still mounts the snapshot and its comments,
    the policy's priced-rail lists); the specs reviewer's non-blocking note (catalog r53.6/r66.5/r69.3: "ordered by
    cost per clean ride" is wrong for a priceless rail) — both gateway intake's. The Goal's verdict is the operator's.
  - **PR #3782 (ADR-169, `repos[].provision[]`) MERGED 2026-11-27 ~10:00Z** (seat security review + fixes; operator
    armed it). NEXT (FU-326): migration step 1 = stack PRs adding the entries with `adopt … mode: observe` (the
    fixtures are the entries). Operator: the migration doc stays public; the schema is reshaped AFTER the migration.
    The bot's two unverified points are the observe step's to prove (external-name reuses the legacy state; a
    `global_alias` change updates in place). #3828 (a sentinel tool error prints its cause) merged 11:04Z.
  - **Goal #3803 assembly #3821 MERGED 2026-11-27 13:39Z** (the seat merged master into the goal branch — FU-327 is
    the stall's class). The switch is on: first Go usage poll `accepted` at 13:40Z on the image before the counter.
    Pin #3829 merged 13:48Z. Acceptance 4 read 21:17Z: `accepted` +359 in 6 h, the three `rail="opencode"` series
    present (monthly 0.6, weekly 0.4, rolling 0 — vendor % not cross-read), no `GoUsagePoll*` in 6 h. UNREAD: a Go-rail
    `POST /sessions` dispatch (8 h: opencode 0, anthropic 10). Verdict: operator's.
  - #3810 (the specs reviewer rings `/coordinate` after CHANGES_REQUESTED, #3809) merged 13:22Z on the operator's word.
  - `/workspace/teststuff` (operator's checkout): 5 unpushed commits that conflict with Forgejo main on LOG.md/STATE.md
    (the second jail pushed 8dfe0f9 on top of remote main, 11-22). The `pull --rebase` is the operator's.
  - #3563's experiment bound passed 11-27 13:14Z, but the experiments step last ran 05:03Z: the 11-28 05:00Z run decides
    it — read exactly ONE verdict comment, and the 11-29 run writes nothing (bullet below).
  - Scan/launch Goals #3656 and #3480 are assembled and on master (#3796, #3793), open post-launch: the verdicts are the operator's.
  - Gateway intake inputs filed by the seat: #3764 (the Go usage reading — now Goal #3803, bullet below); the
    fact on #3538. Scan intake: #3826 (five unscoped merged-PR lookups). Unrouted: #3825 (episodic dig alerts).
  - Not filed, the operator has the options: a read door per island for intake's credentialed reads; the
    reviewer-comment route for unchanged-row findings. The 11-25 specs sweep's advisory list and two judgment rows
    (GW-RAIL-CODEX read-timeout count, GW-RAIL-OPENROUTER "canonical pair") are in that session's report only.
- **⚑ PICKUP (2026-11-23 — cleanup trio; RULINGS OWED, operator: "too late to rule today"; TICK-LOG 11-23 ×2).**
  OPERATOR, recommendation first:
  1–4 DONE or moved 2026-11-25 (TICK-LOG 11-25): #3721 merged; `goal/3656-scan-checkpoint-b` cut and its five children queued;
     #3482 was already cut by intake and assembled 11-24 (#3739) — it was never held; #2588 → #3776 and FU-168/201/147/199/221
     → #3771–#3775, all inputs of the scan island's intake. #3722 merged. **#3480 (launch second
     leg): the operator LIFTED the 11-16 hold on 11-25 — branch cut, five children queued.**
  5. FU-315: DONE 2026-12-09 — cp-03 took the seat, wk-metal-02 is a worker (#4250).
  6. FU-297: BACKUP router firmware route. Rec: low-priority gateway via the peer's LAN address.
  7. FU-250: RULED 2026-11-30 — RUM fully manual (operator turned minutark OFF); claim `rum` declares, drift = Synced=False (#4027 merged; #1334 + oracle-iac#486 commented). Open: oracle sets `rum: "off"` (handoff filed) → `pr-oracle-fleet-minutark-rum` green → archive FU-250.
  8. FU-311: user rate pool hit 0 on 11-13. Rec: App installation tokens per jail class.
  9. FU-134: DROPPED 2026-11-30 (PR #4022).
  10. Second sweep running (framing signal): FU-298 (file upstream or accept the workaround as permanent), FU-280 (accept),
      FU-293 (ADR-142 re-read overdue since 10-28), FU-318 (land or drop #2798's workflow).
  OPEN, no ruling needed: #3704 kyverno 1.20 rejects the legacy `policy/iac` PolicyException (policy/** → seat/operator-direct);
  intake sitting OOM: one kill in a week (oracle 11-23), agent-loop peaked 977 MiB 11-26 — #3832 raises 1Gi → 2Gi;
  allure-behavior-snippets#36 (`tests/Dockerfile` 3.13 → 3.15): the py3.15 park was LIFTED 10-28 (oracle-fleet#883), the
  10-31 disarm cited it stale; the real block is `zstandard` with no 3.15 musl wheel (build-base, or a `-slim` stage); openrouter-operator#110/#111
  (bullet below). Docs-comb judgment calls (PR reports #3719–#3722): codex column in `gateway/specs/access.md` + its
  10-15 stamp; ROADMAP's done three-CP-promotion section; ARCHITECTURE "OPNsense firewall as code" planned → partial?;
  CONTEXT.md rebuild-over-HA wording; claim `extraSpecs` `tests:` for scan/launch/retro; facts files call Goal admission
  operator-only vs ADR-164 letting intake admit within the ceiling; 7 ownerless WIP scan rows; the intake skill's subagent
  sittings write as the operator — `argo submit --from cronworkflow/island-intake` instead?
- **⚑ PICKUP (2026-11-22 — intake on its own App; island suites gated by required `ci`; FU-320).**
  #3627 merged: master `ci` runs the scan/launch/retro suites (run 45048719148, all three green). #3672/#3676/#3677/#3682
  merged: intake sits as `homelab-intake` (Secret `intake-git`; read-only `intake-read-git` for oracle-iac), and
  `required-checks` has `do_not_enforce_on_create` (probe: goal ref create 201 / delete 204). NEXT:
  - After the 2026-11-23 05:00Z `island-intake` run: its first write is authored by `homelab-intake[bot]`, and it cut
    `goal/3656-…` and the #3480/#3482 Goal branches (or said why not). Then weigh a create+delete rule on `goal/**` with
    homelab-intake the only non-admin bypass (it can delete a goal ref today — gap row on the access page).
  - #3683 and #3678 (jail-cluster rig, ADR-167) MERGED 11-22; #3688 fixed the rig's ghcr blob egress + `list`; smoke PASSED
    (SERVICES row LIVE). Operator: k3d is not a goal (kind is proven) — if k3d breaks again, document it unsupported, no rework.
- **⚑ PICKUP (2026-11-21 — nx-02 incident RECOVERED; [draft](../incidents/2026-11-20-nx-02-boot-disk.md); FU-299, FU-322).**
  The pair is whole: nx-02 MASTER, both router disks 32 GB, `check` 18/18. Owed:
  - Route the draft §Lessons with the operator: WAL-vs-service, mirrored boot (boot-only pair; ZFS+UEFI vs LVM raid1),
    backup target on two hosts, paging.
  - Bay-swap test if the SA400 drops again.
  - hp-01 Longhorn default disk at 79 % (`LonghornDiskBelowSchedulingFloor`, responder's).
  - Gateway #3622 LIVE (anthropic 5h/7d 0.95, `latch_scope: model`); the rail was unlatched from the second jail on 11-21 and
    reviews flow. The `catalog: docs parse failed (no Endpoints table)` warning is #3533 (blocked on one operator ruling:
    may the `docs` source read the rail's public `/go/v1/models` for limits only).
  - Fable weekly limit spent 11-21 (second jail: role `coordinator`, 45 sessions / ~1.2M output tokens in 7 d vs 3
    reviewer sessions). The only `--prefer strongest` caller is the intake sitting (`islands/intake/scripts/sitting.sh`,
    tier heavy → Fable), so this is FU-320's spend. It also killed the seat's Fable subagents. `latch_scope: model`
    (#3622) keeps opus serving next time; open: whether intake's prefer=strongest needs a Fable budget share (FU-320).
  - Open question: why reviewer sessions only ever land on anthropic (policy lists opencode + codex).
- **⚑ PICKUP (2026-11-19 — island rules learning loop; TICK-LOG 11-19 second entry; FU-320, FU-249, ADR-164).**
  FIRST LIVE RESULTS READ 11-20 (TICK-LOG 11-20): dig re-test, the sitting's forward/release/wait read and the digest's
  unattended merge (#3565) all worked. STILL OWED: read #3533's release on the 11-21/22 05:00Z sitting (it and #3538
  were not offered — parked <3 d); `TierEvidenceStale` re-cut is due (dig: seat; intake folded it).
  NEXT BUILDS: the replay runner + the edit-PR leg (cases in `islands/intake/tests/fixtures/wait-cases/`); cron
  sittings for the other islands (17 waits parked there, unclassified: scan 6, agent-loop 5, commons 3, retro 2,
  launch 1). FU-315 closed 2026-12-09 (cp-03 took the CP seat).
- **⚑ PICKUP (2026-11-20 evening — intake IS its own island; outcome experiments in build; TICK-LOG 11-20 third entry; FU-320).**
  Goal #3574 BUILT BY SEAT SUBAGENTS AND ON MASTER (assembly #3598, 18:37Z; children #3575–#3581 closed; the operator said
  "finish this" for the codeowner merge). LIVE-PROVEN 11-20: `can-i` as `island-intake` (reads yes; pods/exec/configmaps/
  secrets no), one dry-run sitting `island-intake-cpsr9` (gateway island, 21 min, Succeeded: base image, install 14 s,
  gateway admitted the caller on Fable, two lens runs, uploads, metrics; peak 360 MiB → limit 3Gi → 1Gi, #3609
  merged). NOT YET SEEN: the first FULL WALK (05:00Z 11-21, nine islands in sequence under `parallelism: 1` — read that every
  island got a step, that one failing does not stop the rest, the `island_intake_listed_timestamp_seconds` push, the 23 h
  deadline); anything for a stack island (no stack declares `repos[].intake.facts`; oracle was told via
  `/workspace/.handoff/oracle/done/20261120-1915-platform-island-intake-contract-ready.md`). Verdict on #3574 is the
  operator's (human authority) — it stays open, post-launch.
  RESIDUE: intake's own items still ride the GATEWAY's sitting (no membership row or facts file for `islands/intake/`);
  `docs/intake/{launch,retro}.md` say no tests root is declared while both hold labelled tests (unchecked against the
  claim); the wait ledger double-counts 22 lines moved into `docs/intake/gateway.md` (ages out in 30 d);
  `.claude/skills/intake/SKILL.md` step 4 stale (operator-direct path); nothing bumps the agent-base tag in
  `agents/coordinator/kustomization.yaml` (agent-runtime deploy-pin needs one sed); the island devbox lock has no update lane
  and pins a newer nixpkgs than the image (harmless in the dry run); three facts-file reads are seat-only.
  GOAL #3586 ASSEMBLED + ON MASTER 11-21 (assembly #3637 admin-merged 18:30Z on the operator's word, `a330c03f`; children
  A–E #3608 #3610 #3611 #3624 #3632 + assembly fixes #3642 #3645). LIVE: `island-intake` runs `experiments → islands →
  sitting → experiments-failed`; label `experiment/open` provisioned (quickfix `50634967`: its 174-char description
  422'd every repo's IssueLabels — alert for that class is #3650); #3563 labelled, dry-run read = `pending`.
  NEXT: the Production-leg read — #3563 decided at its bound (2026-11-27T13:14Z with the 5-min settle): exactly ONE
  verdict comment, a second run writes nothing. Goal stays open post-launch; the verdict is the operator's.
- **ADR-166 Renovate follow-through (#3652, merged 2026-11-22 17:15Z).** The image clock is VERIFIED: every scheduled run
  since (23:04Z, 05:09Z, 17:03Z 11-23) logs `image-clock: 36 package(s) observed … 52 allowedVersions rule(s)`, and the
  postgres N-alpine rule for oracle-fleet is in the effective config. oracle-fleet#1098 stays open as "abandoned", not autoclosed (FU-323).
  Open operator calls: `lock-intake-lint` into the stack/platform repos' `ci` (Renovate 44.221 raises transitive uv.lock
  security PRs that skip the cooldown; worker `uv lock` additions are the other un-aged intake — 2 versions <7 d in ~4
  months; an optional reviewer line "a new direct dep names its importer" rides the same call). openrouter-operator:
  #113 closed 11-21; #110 (target virtualenv 21.14.9, itself vulnerable) stays OPEN until #111 merges — Renovate
  recreates a closed vulnerability PR while master is still vulnerable. #111 (armed, approved, red on deps-pin-guard =
  ADR-154's admin-merge route): "wait for the 7-day floor" does NOT converge — Renovate re-locked it 11-21 22:44Z to
  virtualenv 21.15.12 (uploaded 22:12Z, floor 11-28 ~22:12Z) and virtualenv ships every 1–3 days. Converging route is
  docs/renovate.md's own: `[tool.uv] exclude-newer` ≥7 d back + `uv lock` (fixed ≥21.14.13 exists aged, e.g. 21.15.6
  of 11-06), or admin-merge whichever head lock-intake-lint passes. Scan routing armed non-major #111 to unarmed-major:
  unchecked, a loop component → stop-and-ask.
- **Router residue (from the 2026-11-17 session; the package-route ruling is moot — the mirror #4096 serves both nodes).**
  Drill score CLEARED (read 2026-12-21: realism 1, was 25; `version_match` 1, built = prod 26.7.5). Unproven live from #3539/#3528:
  "PASS carried from" on a bot update, the hourly re-read of a drifted group, the 7-day re-post.

- **⚑ PICKUP (2026-11-20 — scan island Goal #3490 on master, built overnight by seat subagents; TICK-LOG 11-19/20).**
  Operator instruction 11-19 evening: build unattended, "I can redo decisions in the morning". DONE: #3561 merged
  (`a715541b`; island gate 324 passed on master; required `ci` runs it since #3627). OPERATOR
  READS: the ⚖ choices + the reviewer's open spec questions, both in #3561's body and on #3490. NEXT, none started:
  (a) #3550 is not one ride — the split into cuts A–F is on the issue; its `blocked-on: issue=3491` is now a closed
  target, so the next scan sitting re-decides it (no scan sitting is scheduled); (b) #3448's wait fact (#3490's assembly
  on master) is true — next sitting cuts it into a Goal; (c) #3553 trace is on the issue (FU-199), ruling unmade;
  (d) `docs/intake/scan.md` got a one-line currency fix only — the 13 unowned index rows and the ADR-164 wording are
  still owed (FU-320); (e) the intake identity still cannot cut a `goal/**` branch (422, IL-G02) — untracked class.

- **⚑ PICKUP (2026-11-16 — the gateway becomes self-sufficient before any new island leg; TICK-LOG 11-16; FU-320).**
  OPERATOR GATE: retro #3482 and launch #3480 are written and their goal branches UNCUT on purpose (scan #3490 was
  lifted for one night by the operator and is on master — the 11-20 bullet below). Order when it
  lifts: gateway first, then retro — with retro's own intake doing the work on the schedule. The bar: the island defines and
  ships its OWN metrics, monitors and improves them (the oracle-fleet#1082 shape: a claim per change — PromQL + pass
  threshold + baseline — judged on prod). RULED the same evening: (1) Kargo for the gateway POSTPONED — metric claims first,
  on the existing pin-PR deploy; (2) the shared intake rules are likely their own island soon; (3) oracle is NOT wired into
  platform intake yet — trial the shape with the specs review in homelab first; (4) where the extracted claim package lives:
  not now. NEXT (a fresh gateway session, island read only): write the gateway's next Goal from the two mining reports in
  `~/.claude/oracle-mining-2026-11-16/` (seat prep list vs the loop's Goal are both in there) — release identity on
  `/healthz`, a synthetic-traffic label, outcome alerts, its dashboard as code (it has none), the claims file + judge, loop
  self-metrics; and the open question from 11-16: the gateway path dropped the per-session OpenRouter budget key with no
  ruling recorded (prompt in TICK-LOG 11-16). SEAT, from the intake report: split the gateway's FACTS out of `islands/intake/rules/intake.md`; the specs-reviewer rule tally, THEN
  rule #3495 (the escape read's first filing against intake's own rules); a `wait: stalled` re-read kind in `intake-select.sh`.
  OVERNIGHT TRIAL (operator: "lets see in the morning how it went"): five operator-origin gateway inputs filed 11-16
  ~21:00Z — #3501 (release on /healthz), #3502 (real vs synthetic traffic), #3503 (dashboard as code), #3504 (outcome
  alerts), #3505 (claim per change + loop self-metrics, Goal-sized) — and a gateway sitting hand-submitted
  (`island-intake-bthpn`; the 05:00Z cron follows). MORNING READ: each one's ruling; what was queued, dispatched, built;
  whether #3308's footprint still held the `gateway/src` ones (the scan fix PR decides that); whether #3505 stalled on a
  goal-branch cut again.
  FIXES MERGED 11-16: #3507 (22:03Z — a no-strike goal child is decided from its goal base; a writer-less footprint holds
  no sibling) and #3508 (22:52Z — the scan's `dead-ride-record` pass writes the terminal record the dead launcher could
  not; the janitor keeps a Failed pod 1 h for it). FIRST LIVE PASS, read at 22:55Z: the 22:09Z scan resumed #3303 on its
  branch, re-dispatched #3308 and dispatched #3420 (→ PR #3511, in review); #3501 dispatched 22:41Z, running. MORNING
  CHECKS: (i) #3308-r2 died 3 min in (exit 255, both containers at once, while devbox was still copying nix store paths) —
  the coordinator parked it `blocked-on: human`; is there an `AGENT_STRIKE` on #3308 from the new pass (the first live
  proof of #3508)? what kills a kata ride during the nix copy (r1's cgroup hit its 5 GiB ceiling — the classifier reads
  `unknown`, kata never reports `OOMKilled`)? (ii) #3303-r2 sat Pending 44 min+: the `agentstack-storage` quota is 40Gi of
  `longhorn-scratch` = TWO 20Gi `docker-lib` volumes, and the dead #3308-r2 pod holds one until the janitor reaps it
  (now ≥1 h after death) — a dead ride costs half the stack's docker-ride capacity for an hour; (iii) #3309 still waits
  on #3308; (iv) #3503 (dashboard) got no ruling from the 21:00Z sitting — did the 05:00Z one rule it?
  JAIL FAULT, unfiled: `devbox run` rewrites `devbox.lock` (`nodejs_22` plugin_version 0.0.6 → 0.0.5, since #3471) and the
  pre-push hook's devbox wrappers then die 127 after the gate passes — direct master pushes fail; restore the lock after
  every devbox run. LIVE since 11-16: six platform components at 2 replicas + required anti-affinity + PDB (#3500);
  pushgateway limit 512Mi (#3496; FU-182 still owns the growth — 4.4k groups). Not done: Alertmanager ×2 waits on
  duplicate-safe receivers (responder, deploy-pin revert); `RetroReportOverdue` is #3166's stale series, not the pushgateway.

- **⚑ PICKUP (2026-11-15 evening — islands rebuilt from specs; TICK-LOG 11-15 evening; FU-320).** SEAT: (a)+(b) done 11-16 (#3418 merged; the next-leg sittings wrote Goals #3490 #3480 #3482 — see the 11-16 bullet); (c) first live sightings still owed: #3460's selector on a real fix round, #3458's sentinel run,
  #3456's diff base on a goal-branch master merge. OPERATOR: (d) verdicts on Goals #3384 #3390 (assemblies merged)
  and #3389; (e) the agent-runtime half — `agent-finalize` skips the `agent/review` flip on a `no-op` round;
  (f) specs-reviewer rules — operator direction: TALLY which rule rejects the most before any brief or rule change
  (the verdict line carries the ids; rough count today: R10 ≈ 8 blocks, E-NO_EVIDENCE 3, R2 2); a decidable rule goes
  to a lint/script, not the LLM pass; rule 10's `🚧 WIP → #<issue>` may be the thing that is wrong — a pointer to an
  ADR / plan step may be the correct mark; intake and Goal decomposition do NOT file placeholder issues to satisfy it
  (second sighting on #3450 after #3401; the seat filed #3461 that way — keep, re-scope or close it); a reviewer
  finding new blockers on old text in round five is a known pattern, the code reviewer did it before; (g) sleep-iac#80 needs a
  new head commit to leave the status cap. Superseded in the bullet below: its (c) is answered (new shape, Python)
  and #3337 is merged.

- **⚑ PICKUP (2026-11-15 day — island forward + pr-hold re-read on master; TICK-LOG 11-15 day; FU-320).** OPERATOR:
  (a) what may release a PR-level `blocked-on: human` besides a human comment — until ruled, `INTAKE_PR_HOLDS` stays
  off and a `pr-hold` row is report-only; (b) confirm or revert #3428's split amendment (an input the sitting may not
  close stays open; parts for other islands are verbatim copies). SEAT: (c) trial issues open and unruled — #3425,
  #3427 (dependency-upgrades), #3426 (agent-loop); #3424 open with its `intake: split` ruling; the 11-16 05:00Z sitting ran `island=gateway` only and ruled none —
  the first unattended `forward`/split read is still owed; (d) `intake-select.sh` copies the scan's `blocked-on:`
  grammar (a second reader) — fold into one definition; (f) PR #3147's draft `intake-select` spec predates `pr-hold` and `forward`; (g) a plain `forward` and
  the hop cap have run only in the selector tests and one hand-written comment (#3427).

- **⚑ PICKUP (2026-11-15 — intake review stage live, islands scan/launch/retro started; TICK-LOG 11-14 → 15; FU-320).**
  OPERATOR: (a) verdicts on Goals #3384 #3390 #3389 when their assemblies land; (b) #3391 — DONE by #3627; (c) launch island: fresh launcher = bash carrying the same blocks over
  the same shell variables, or a new shape with its own test hooks? — the rest of that island stays unfiled until
  answered; (d) intake-workflow defects, unfixed: a dry-run's author/repair sessions hold the write token (only the
  prompt stops a write); unanswered findings miss the issue when a repair half-runs; a queue ruling without a hold line
  can be lost; (e) gateway inputs, unfiled: concurrent heavy Go sessions admitted against the 5-hour window;
  `gw_admit_lane` hard-codes the claude harness; (f) eight spec defects landed unnoticed on master/goal branches — the
  `real-landed` verdicts in the trial notes `~/.claude/intake-trial-2026-11-14/{v0,v1}/score/`; (g) still owed:
  #3309, #3308, #3337, PR #3147 (now partly carved into `islands/`), oracle handoff `20261113-1746-…` unclaimed (its
  three rules-home defects fixed by #3378; asks 1–2 + the issue-review wiring not started). SEAT: (h) an escape read
  per island worker PR as it merges — first sightings in `~/.claude/intake-trial-2026-11-14/night/escape-3401.md`; a
  brief change needs a second sighting; (i) unproven on a real author: the unit lens inside 1200 s, the repair's
  unanswered findings.

- **⚑ PICKUP (2026-11-14 — runner recreate on; TICK-LOG 11-14).** The next ci-runner template change is the first unattended
  recreate expected to need no seat close (#3372): read its journal for "window closed by the verb" + `management-apply=success`.
- **⚑ HANDOFF INBOX (2026-11-16; oracle ×2, circles empty).** Grafana plugin handoff CLOSED (the chart already defaulted
  `preinstall_auto_update` off; #3499 states it explicitly). Both 11-16/11-21 oracle tasks answered 11-22 (#3685; #3686/#3687).
  `20261113-1746-oracle-stack-intake-island-wiring.md`: A1.2–A1.4 done (#3378); OPERATOR rulings owed before any build — (1) wire
  `--island oracle` now, and with which research egress; (2) Experiment authoring in the shared `islands/intake/rules/intake.md` or oracle-only;
  (3) oracle adopts the platform review-repair stage (#3381) or gets its own `issue-review` sitting. Partial result not yet written back.
- **⚑ PICKUP (2026-11-08 — oracle-fleet spec-process mount; operator ruling owed).** oracle-fleet#1026 made `scripts/lib/snippets.sh` set
  `SNIPPETS_RELEASE=<url>` and `SNIPPETS_WHEEL="file://…"`, so `sp_pin_version` (`agents/agent-session.sh`) parses nothing from it (checked against master 11-08; the gateway's still
  parses, #3228 kept the line). Oracle rides reaching `specs/` should be unmounted since 11-08 12:45Z; NOT confirmed in logs (the launcher's mount lines are not in the oracle Loki tenants).
  Ruling: fix in the launcher (also read `SNIPPETS_RELEASE=`; the seat's recommendation) or add a parseable pin line in oracle-fleet. Delete this bullet when done.

- **⚑ PICKUP (2026-11-08 — scan island specs vs replays, PR #3147 `spike/agent-loop-subcut`; operator reads it in another session).**
  Landed on the PR: `agents/islands/scan/pilot/updater/` (update-pr-branch.sh ported to Python against the replay family as oracle:
  43/43, bash family 43/43, 7/9 mutations caught, ~3× the bash in code lines, 12 bash findings incl. 3 arguable bugs — three reviewer
  identities, leg 2 null guards, leg 1 silent skip on a malformed probe) and `pilot/recorder/` (full-shape worlds: bash harness 43/43
  and the strict port 43/43 on the full copy, 0/43 strict on the trimmed original; a missing `author` meant "not Renovate", a missing
  `reviews` meant "unreviewed"). OPERATOR RULINGS OWED: (1) keep the sanitised oracle-fleet recording in the public tree? (2) replace
  the real updater family's world with the full-shape copy?  (4) fix bash findings 2/3/4 before any further port. Also in the session's scratchpad only (not on the PR):
  the world-mining catalog (391 item-bearing worlds, most persona fields unknown) — re-mine with `pilot`-style recorder data if wanted.
- **Gateway specs residue (the next gateway PR's; TICK-LOG 11-07).** `metrics.schema.json` `rail_choice_reason` lacks `order`;
  GW-SESSIONS-ADMIT citations in `agents/gateway-admit.sh` + `agents/agent-session.sh` comments.
- **Intake owed: #3139, #3141** (unruled since 11-01, no labels).
- **⚑ PICKUP (2026-10-29 — specs process delivery; TICK-LOG 10-29).** Retire the restated process text now that the card + mount
  carry it: homelab `.agents/fix.yaml` "Specs are the pinned process"; oracle-fleet `.agents/fix.yaml` step 0 (the oracle seat's).
  Read the first specs ride's `→ spec process:` log line.
- **Security contact + company mail (operator 2026-10-27/28, no FU — pointers below own status).** teststuff.net
  mail is LIVE on Proton (homelab#2974 + #2976 merged + applied); addresses + reasoning in the private teststuff
  repo `docs/company-email.md`. Disclosure policy text = `tofu/github/files/SECURITY.md` (its ONLY home) →
  homelab#3001 MERGED + APPLIED 2026-10-28: public `teststuffstash/.github` serves it as the org default (every
  repo's Security tab), PVR on all 13 public repos (verified via API). minutark.ee security page naming the lead + its own `security.txt`
  + contact → `info@teststuff.net`: oracle-fleet#943 (oracle loop). The minutark page URL = the CVP "security
  leader" link (e-äriregister entry meanwhile). LATER: the homelab single `security.txt` source + Expires/drift
  probe (minutark's copy becomes a consumer); Cloudflare Email Routing for every OTHER domain's
  `security@`/`privacy@`/`abuse@`/`postmaster@`; teststuff.net DMARC `p=quarantine` → `p=reject` once the
  `dmarc@` reports show only Proton sending.
- **⚑ PICKUP (2026-10-28 — minio-client → rclone; TICK-LOG 10-28).** oracle-fleet#939 done — owed: a PR dropping `minio-client` from
  oracle-fleet `devbox.json`/lock + the `ci.yaml` `mc` comment. circles#135 stalled on `agent/error` since 10-28 (3 strikes,
  homelab#3002, no r3): un-wedge, then the same drop in circles. G12b (#2995) re-prove after #3241/ADR-162 on the next red or
  stale ARMED automerge PR whose ride carries `bump-class=automerge` (operator to pick).
- **Component-check judgment reads (no other home; counts as of 10-25):** sa-automount 47, ro-rootfs 40, secret-role-verbs 37,
  probes 16, the agent-coordinator wildcard role, the infisical bootstrap Job.
- **⚑ KARGO (LIVE since 10-28).** Seat: `kargo-write-guard` is still `[Warn, Audit]` — the Deny PR once the VAP audit reads clean.
  #2798 (draft): close after the operator rules on `platform-kind-kargo.yaml` (FU-318 c). Residuals: FU-317, FU-318 (a)/(c).
- **⚑ ESCALATED → operator:** #2588 is `agent/error` again after the 10-31 re-queue. #2589 (`agent/in-progress` + `agent/error`)
  must land before [stint](chainless-redesign.md) #1418 closes.
- **wk-metal-04 (Big Data):** the CPU x16 slot stays EMPTY (corrupts data — #2926 #2928 #2931). Seat one-off: read `garage layout
  history` = one version (the last unread item from the 10-26 garage-0 rebuild; needs an exec).
- **⚑ wk-metal-04 on Big Data (#2758).** Watch the MX500's lifetime used (attr 202 = 34 %, flat since 10-20; no alert watches it).
  **OPERATOR:** does `sensor.plug_opnsense_power` (live, ~56 W) meter this box, or retire it (`docs/router-move.md`)?
- **⚑ OPEN GOALS / CONTAINERS (verdicts are the operator's):** #818 G-B HELD (4-clause verdict posted). #1302 G-G post-launch
  (#1311/#1334; RUM residual = FU-250). #1418 S8 stint closes after #2589. Newest: #3384 #3390 #3389 (top bullet).
- **⚑ OPERATOR-OWED (one list, re-verified 2026-11-16):**
  (2) Garage: prod v2.6.0 since 2026-12-13 (#4233); backup LXC v2.6.0 via the box's apply_ansible.garage_backup (#4464/#4485) — lockstep now gated + detected. Earlier: prod was on **v2.5.0** since 2026-11-13 17:29Z (#3341 proposer, #3345 verbs, #3344 the bump —
  ONE-WAY, attended). Rulings: a one-way release = stop and escalate; v2 → v3 stays human. Owed by the seat: the
  verbs as PreSync/PostSync hooks with stop-and-page, no revert lease (#3358 fixed preflight/verify; its
  node-by-node snapshot has not run live yet). 
  (3) Reads owed: #2183's three calls (`MgmtApplyDeferredByWindow` at 6 h; reconciler node windows hold the apply loop;
  `--admit-apply` apart from `--admit-reconciler` — the DEFERRED path is proven live 10-05); the `fu-mint-gate` trial
  verdict (replace it if it doesn't change behaviour); the ADR-142 re-read **2026-10-28** (gate-change PRs, lens
  verdicts, DIFFERS lines, weakened gates; revert = `/scripts/` in CODEOWNERS + governance-lint GOVERNANCE); the r8
  reports (#2522, merged on the bot by ruling — read after).
  (4) Prod routers: see the 2026-11-17 router PICKUP above (26.7.9_3 offered, REBOOT needed).
  (5) pop-os `~/.talos/config` may still hold the pre-rotation identity (FU-264 rotated the CA 09-22).
  #1882's "3 flagged choices" were never recorded.
  (6) pve's CMOS clear reset "Restore on AC Power Loss" — UNREADABLE headless: a monitor/GPU visit or a deliberate
  plug-pull test; until then pve may stay dark after a power cut. The pve x16 NVMe test-fit also rides a pve visit.
  (7) Human-next-mover PR: sleep-iac#80 (`merge-conflict`; needs a new head commit to leave the status cap).
  (8) Operator/seat sittings, open: #1237 (E1), #1280 (kind-timing evidence),
  #1370 (FU-171 resight).
  (9) Cloudflare `Cache Purge` onto tofu-apply vs relying on oracle-fleet#414's Cache-Control: undecided.
  (10) Whether the 10 `cronjob-needs-priority` Audit-warned CronJobs get a PriorityClass each (10-09).
  (11) HA plugs laptop3/laptop4/pve offline since 10-03 (`HomeAssistantPowerSensorStale` ×6, Tuya — not platform).
- **⚑ UNOBSERVED FIRSTS (read when they happen; no action until then):**
  `fixer.imageVolumes` (#1808, ADR-135): the first ride with `/corpus` mounted. The first oracle
  closeout under `.agents/closeout.md` (#1806, ADR-134). The first real `CronJobNotSucceeding` fire on a weekly job:
  is the 21-day threshold tolerable? The origin mark's SERVE-TIME check (#1942), owed by oracle: a null `origin`
  column means the header does not survive the tunnel hop. Also check whether our platform-stack deny on
  `deepseek/deepseek-v4-flash-0731` was meant to cover the permaslug-spelled cell, against which it is INERT.
  The first provider MAJOR merged on the lens's APPROVED alone (rule e1748261). READABLE NOW, unread: the r8 F1 ratchet step
  (CI on #3270 / #3416 / #3418); the FU-143 goal-child closeout on the children of Goals #3389 #3390 #3384.
- **⚑ UNBUILT, NO HOME YET (single sightings — detector-first on a second):** `fstrim-guard-<node>`
  is nodeName-pinned ON PURPOSE (the manifest: "must still run when cordoned") — so while a node is
  OFF in a window its guard sits Pending and `CronJobNotSucceeding` fires (2026-09-27, wk-04): a window
  consequence for GAPS maintenance-window-G5's EXPECTED class, not a skip-on-cordon change. `KubeJobFailed`
  fired 45 series during the 09-16 window, and adding it to `DECLARED_ALERTS` was rejected as too broad.
  Separately, the registry exposes no scraped metric, so push throughput has no belt. The OPNsense firmware
  daily-check belt (official path, no Renovate). The reviewer exit-contract keys a merge head differently from the
  reviewer's standing-aside (false NO TERMINAL).
- **⚑ HYGIENE (11-16):** Zombie runs
  32217689970 + 34748702282 (still `queued`): operator UI or ignore. Phantom closes: oracle-fleet #25 #24 #22 #7 (`agent/review`),
  sleep-tracking#7 (`agent/blocked`) — relabel. sleep-iac's inert `:dependencyDashboard`; agent-runtime `deps-pin-guard.sh`
  pre-#83 (unverified). #1988 closes when its base-image half has its own home.
- **⚑ DESIGN INPUTS WITH NO OTHER HOME (operator: deliberately not FUs — pick up in a
  design-agents sitting; re-ruled 2026-10-15):**
  - **Drainage economics RULING (2026-08-31, operator-confirmed; TICK-LOG 2026-08-31 has the arc)** — STANDS
    (re-confirmed 2026-10-15: batching works). (1) blocking defects (incoming blockedBy from a stuck stack issue /
    live wedge / 🚨) queue immediately, master-lane, hotfix-class, every filing door wires the edge; (2) the
    nice-to-have pile is corpus-session batch work — no new machinery; (3) the Touches classifier survives as a
    LINT (#1102). Clause 2's premise (gate reads are the binding resource) is revisited by the next admission
    spike, not by an ADR today (operator 2026-10-15). Banked, operator's own "not yet": an AUTOMATED design-agents
    corpus read on codeowner-parked BLOCKING issues — revisit if parked-PR volume freezes dispatch.
  - **v1.3.1 BANKED** (PR#1220, "deserves a place when it works"): `Origin:` line + typed defer/release +
    checkpoint theme-FORMATION are S8 originals — do not build piecemeal ahead of S8; delta 1 (park economics)
    landed independently (PR#1375/#1376/#1352).
  - Ruled 2026-10-15 and removed from this list: the role×stack×service access inventory (stack-transcript
    reads, jail `TOOL_GAP:`) is **P2 scope** (the gateway island); goal/**-fix-protects-nothing and
    long-lived-runner-state are DROPPED (dissolved by ADR-126 themes + hotfix master lane / runner cloud-init +
    replace); the dispatch-declared `requires:` FU is NOT filed (MCP on every harness was built to avoid the matrix).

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

- **ONE STINT PER CORPUS SESSION (operator rule, 2026-08-20).** The corpus bootstrap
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
- **Doorbell residual (#2975 proven live 11-16 — `specs-review-edge-*` Succeeded):** `docs/agents/specs-reviewer.md` §Reach — an island
  adopting the lens must also carry the App-permission diff (`statuses: read`, #2973). One line, next docs pass.
