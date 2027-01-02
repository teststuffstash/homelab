# Follow-ups archive (rolling)

Resolved `FU-NNN` items land here, **trimmed to the grep residue**: what shipped, when, the
acceptance evidence, any gotcha. This is a *rolling* buffer, not a permanent record — an entry
stays while the work is fresh (≈a month) so in-flight sessions can still `git grep` the id, then
gets deleted; after that, `git log -S FU-NNN` is the record. `devbox run follow-ups-lint` treats
ids here as still defined (references elsewhere stay legal while archived) and warns when an
entry is past its freshness window. Deleting an expired entry (ADR-116, the name-anchor ruling):
scrub only the **TODO-shaped** references (`FU: FU-NNN` gap-register cells, `Tracked by` lines —
the lint reds them as TODO-RETIRED); every other reference is a **provenance name** — a stable
coordinate in a never-reused namespace — and stays untouched, forever.

- **FU-271** *(archived 2027-01-01)* — **Gateway HA.** Goal #4465 / ADR-175: 2 replicas on CNPG `agent-gateway-pg` since 2026-12-14.
  Node drains on 2026-12-27: replicas never under 2, no store outage, no 5xx. Validated by the operator 2027-01-01.
- **FU-334** *(archived 2027-01-01)* — The specs reviewer held large pull requests on `PARTIAL READ`. #5359 (2026-12-24, #5329) lists
  unchanged rules and changed worlds instead of printing them. No pull request closed after that day carries a `PARTIAL READ` comment;
  assemblies of 114 files (#5673) and 54 files (#5713) got full verdicts. Not re-tried at #4987's size (a 2 MB pack). If it returns: the
  split that worked by hand, [`spikes/specs-review-split.md`](spikes/specs-review-split.md).
- **FU-329** *(archived 2027-01-01)* — longhorn-csi-plugin on wk-04 throttled on `coordinator-transcripts` mounts. No longer daily: the alert
  last fired 2026-12-20 (5 min), 0.27 % of CPU periods throttled over 7 d, 88 NodeStageVolume a day against 159 in 3 h. No fix was made:
  the 300m limit and the shared RWX volume per pod stand. If it returns: the CPU limit in the Longhorn values, or upload transcripts to
  the bucket directly.
- **FU-269** *(archived 2027-01-01)* — **The git credential broker left `openrouter-proxy` (ADR-139 step 1).** Own Deployment
  `git-broker`, 2 replicas (#5078, spec GW-GIT-BROKER); ~20k tokens served in 8 d, no transient or absent answer.
- **FU-262** *(archived 2027-01-01)* — `wk-metal-02` was a control plane with a worker's name. Solved without a rename: FU-315 put a new box in
  as `cp-03` on 2026-12-09 and `wk-metal-02` rejoined as a worker. Read live 2027-01-01: control planes are cp-01, cp-02, cp-03. Convention: ADR-137.
- **FU-258** *(archived 2027-01-01)* — **Cilium dropped the `kubernetes` Service backend on an apiserver restart.** Seen
  twice on 2026-09-20 (Cilium 1.19.1, one CP). Not reproduced on 1.20.4 with 3 CPs: all three apiservers restarted
  together 2027-01-01 00:54Z, and all 14 agents, none restarted since, hold 3 of 3 backends in both `service list` and
  `bpf lb list` ~17 h later. Root cause never found. The guards stay (`maint cilium-check`, the `cp-upgrade` and box-helm
  gates). Evidence: [`spikes/cilium-apiserver-restart-backend-loss.md`](spikes/cilium-apiserver-restart-backend-loss.md).
- **FU-230** *(archived 2027-01-01)* — **The responder sees seat-driven change.** Silences PR#1601, declared windows
  PR#1750, ownership by silence #2418. Claimed path proven 10-13; the named-but-UNCLAIMED path proven 2026-12-27, twice,
  with the window in the brief: 00:18Z (m70s window) found a separate cause and filed #5581; 01:15Z (nx-01 window) read
  expected fallout and filed nothing. Gotcha: the grace's exit 1 reads as a hard-failed pod in `maint check`.
  Mechanism: [`agents/roles.md`](agents/roles.md) §responder.
- **FU-200** *(archived 2027-01-01)* — **Fleet-strike reader, re-keyed.** The scan island's strike stage attributes a class to
  provider, model or neither from the gateway's cooled cells (SCAN-CLAUSE-FLEET); the old reader left production in #5597.
  First live latch: idp-system#82, 2026-12-31.
- **FU-188** *(archived 2027-01-01)* — **Reviewer 404-loop / the combination table.** The table is the gateway's role
  policy (`roles.<role>.rails`); every stack's reviewer is admitted by the gateway (#5391 removed the old path and the
  pin; platform, oracle, idp, circles and sleep reviews all dispatched in the 8 d to 2027-01-01). Failure half:
  `ArgoWorkflowsFailing`. Throughput half: `WorkerPrNoActorStalled` (#3849, fired on real PRs) + `ArgoLockPlaneWedged`
  (#4911). Limits: a non-worker PR nobody reviews has no such alert; the gateway has no author-family exclusion. Old
  proxy's retirement: FU-270, #4746. Postmortem: [`incidents/2026-08-26-reviewer-404-loop.md`](incidents/2026-08-26-reviewer-404-loop.md).
- **FU-178** *(archived 2027-01-01)* — **Doorbells read `agents/stacks.json`, the scan reads the claim.** Superseded: all five
  stacks ride the gateway, which picks the model, so a stale chain in the file reaches no ride. The launchers take only
  repo → stack from it. The claim's `modelDeny` is enforced by nobody on the gateway: `⚑ gap` in
  `gateway/specs/endpoints/anthropic-messages.md` and `islands/launch/specs/admission.md`.
- **FU-172** *(archived 2027-01-01)* — **#447 r1 review residues.** All four sit in the old `openrouter-proxy`, left unfixed: no claim
  sets `only-free`, and the proxy retires under #4746.
- **FU-171** *(archived 2027-01-01)* — **A session longer than its ~1h git token got 401 from `gh`.** The `gh` wrapper asks the git
  broker for a token on every call (agent-coordinator#41/#42, launchers #5658). No 401 in any coordinator or reviewer pod
  2026-12-30 12Z → 01-01 17Z. Not observed: a call made after its start token expired. `git` itself is not covered.
- **FU-167** *(archived 2027-01-01)* — **Replay-harness cleanup.** The moves landed; remaining small families convert when touched
  (`agents/replay/README.md` §The cleanup contract).
- **FU-155** *(archived 2027-01-01)* — Talos PSI-stall shared-fate kills, accepted as rare on 1.14.x, which carries both upstream fixes. 7-day
  Loki kmsg count, 2026-12-25 → 2027-01-01, all 14 nodes: one `OOMController` trigger (wk-metal-03, 12-27 00:05:40Z, a besteffort pod, during
  the Talos rollout). If bursts return: options D/E in [`spikes/talos-psi-thresholds.md`](spikes/talos-psi-thresholds.md) §5.
- **FU-130** *(archived 2027-01-01)* — **CI-gate WAN fetches.** The three fixes stand. The `cache.nixos.org` lookups the soak found are
  most likely devbox's own narinfo check (URL compiled into the binary), not nix: the entrypoint replaces `substituters`.
  Callers of `release-assets.githubusercontent.com` were not traced. `tofu validate` stays out of `ci` (`dependency-upgrades.md`).
- **FU-127** *(archived 2027-01-01)* — **One model-id parser; the structured claim field is moot.** No claim names a worker model and
  the gateway refuses a caller that does. `agents/model_id.py` stays while the old proxy does.
- **FU-013** *(archived 2027-01-01)* — **Stateful data backed up off-cluster: both legs live.** Home Assistant `/config`
  is in the daily Longhorn backup (label in `tofu/homeassistant.tf`, target `s3://longhorn-backup@garage/`, the backup
  LXC): 18 backups, newest Completed 2027-01-01T02:00Z, 753 MB. Router leg: daily config backup under scoped API users,
  accepted 2026-11-23. Scope and restore recipe: [`longhorn-backup.md`](longhorn-backup.md); the 2026-10-03 drill restored
  a test volume, never the Home Assistant one.
- **FU-234** *(archived 2026-12-25)* — **Ride scratch has its own disk tag; the `fast` tier is retired.** #5475:
  `longhorn-scratch` selects `scratch` (nx-01 `intel7600p` alone, wk-metal-01 `mx500` beside `bulk`); `longhorn-fast`
  deleted. Applied 2026-12-25 19:56Z in window seat-1798228419-5699; a ride-shaped 20Gi block volume on nx-01 got its
  replica on `intel7600p`. Inert leftover: the AgentStack claim's `storage.fast` key and its ResourceQuota line. Design:
  [`storage-ledger.md`](storage-ledger.md) §Amendment, 2026-12-25.
- **FU-250** *(archived 2026-12-23)* — **The apex consumer claim's Workspace was red: RUM could not apply.** Ruling
  2026-11-30: RUM is set by hand in the Cloudflare dashboard; `.spec.rum` only declares it and a read-only drift
  Workspace reds on mismatch ([`docs/cloudflare.md`](cloudflare.md) §Web Analytics). Oracle set `rum: "off"` on the
  `minutark` claim; read 2026-12-23: route, mcp and `-rum` Workspaces all Synced/Ready. Closed with #1334 at Goal
  #1302's verdict.
- **FU-327** *(archived 2026-12-13)* — **A goal branch behind master wedged its assembly PR on false specs findings:
      fixed.** Mechanism confirmed on #3821: CI tested the merge ref while the pack's tree/specs were `pull/N/head`
      (affects ANY behind PR). #4410 (merged 2026-12-12 23:22Z): conftest records `git.tested` (+parents),
      `specs-reviewer-session.sh` `pack_tested_tree` overlays the merge tree, the goal/** graft is rebuilt with
      commit-tree. Unchecked: git ≥ 2.38 in the reviewer image (older git warns and falls back).
- **FU-315** *(archived 2026-12-10)* — **wk-metal-02's apiserver GC-thrash at its memory limit: the CP seat moved.**
  `cp-03` (HP EliteBook 830 G6, 12 GB) holds the laptop control-plane seat since 2026-12-09; wk-metal-02 left etcd and
  is an ephemeral/kata worker under the same name, IP and zone (#4250; recipe `controlplane-ha.md` §CP10). etcd =
  cp-01/cp-02/cp-03 (re-read 2026-12-10). No more refill restarts.
- **FU-211** *(archived 2026-12-06)* — **Storage ledger numbers generated: the ADR-171 live page.** `live/storage.md`
  renders every 60 s from `storage:*` rules (#4159, verified 2026-12-05 22:02Z); demand rows (Prometheus 30 d, Garage
  per-zone + oracle addition) #4194 and the physical-disk page `live/disks.md` #4195 followed 12-06. The ledger's
  hand-typed §Current shape table is a pointer. Open leg (checkout sync + the #4034 re-read test) lives in meta-state.
- **FU-240** *(archived 2026-12-04)* — **devbox version skew: converged on 0.23.0 everywhere.** ARC image runs its pin
  (`ENV DEVBOX_USE_VERSION`, #4100) + Renovate `devbox CLI` rule (runner ARG + agent-base tag, one lane/clock);
  agent-runtime `unit` on the baked CLI (agent-runtime#200/#201); jail ENV + host `.aliases` export (claude-jail#18/#19,
  host via `jail-pin`); mgmt box overlay (#4120, Go 1.27 builder). Jail/host/box bump by hand the same week.
- **FU-134** *(archived 2026-11-30)* — **Platform web search (`POST /search` on the old egress proxy): dropped by
      operator ruling** — 0 calls in 7 d (Loki, positive control), never ported to the gateway; claude rides keep
      native WebSearch, other harnesses' env card says "Web research: NO". Handler, `AGENT_SEARCH_URL` and the
      card line removed (PR #4022).
- **FU-007** *(archived 2026-12-11)* — **Forgejo = major-outage FALLBACK ONLY (operator ruling 2026-09-13), never the
  live read path.** Closed by ADR-173: Forgejo repos are code (`tofu/forgejo/`), every GitHub repo is push-copied
  into org `teststuffstash-mirror` every 6 h (`argocd/resources/github-mirror/`, first sync 2026-12-11), and the two
  frozen `sleep-lab` pull-mirrors plus their org were deleted. The cutover recipe in `argocd/README.md` §Forgejo
  cutover stays an emergency procedure.
