# Follow-ups (the FU tracker)

Running list of loose ends and deferred work — the stuff intentionally not finished yet. Bigger
parked *features* live in `ROADMAP.md` → "Backlog / parked features"; this file is the operational
tracker.

**Conventions (the contract):**

- Every item has a stable id **`FU-NNN`** (3 digits, sequential, **never reused**).
  Next free id: **FU-337**. The counter line carries the number and nothing else: why an id was
  minted is the item's own text and `git log`. Ids never issued or retracted the day they were
  filed: **FU-122 burned**, **FU-141 burned**, **FU-175 burned**, **FU-226 burned**.
- **An archive entry may stamp the date after the id or at the end of the entry** — both
  `- **FU-NNN** *(archived YYYY-MM-DD)* — …` and `- **FU-NNN** — … *(archived YYYY-MM-DD)*` are
  read by the freshness check. Prefer the first; it sorts and scans better.
- **Terms link on first use, items link their evidence.** A ⚓ term from [`glossary.md`](glossary.md)
  used in an item links its owning doc or the glossary on first use (`docs-graph-lint` check #3 reads
  this file as one doc); a doc an item links back to must mention the id (`follow-ups-lint`).
- **This file is the only tracker.** Everywhere else — docs, code comments, commit messages —
  reference the id (e.g. `FU-007`), never a free-floating `TODO`. Detailed context may stay near
  the code/doc it concerns; the item here carries the one-liner and links to the detail.
- **An item is ≤10 lines** — symptom, why it's deferred, the next concrete action, a link. That's
  the whole contract, and it is the one that gets broken: between 2026-07-03 and 07-31 the open
  count grew 14% while the file grew 288%, because items became documents.
- **Outgrown it? Make it a POINTER.** The detail moves to a doc (routing table in `CLAUDE.md` →
  "Where things get written down") and the item keeps **status + next action** only. Split of
  authority: **the FU line owns "is it done, what's next"; the doc owns mechanism, evidence and
  history.** The doc backlinks the id. Never grow a second copy here afterwards — edit the doc.
  A pointer's doc **survives archival**: it's documentation, not tracker residue.
  Postmortems go to `docs/incidents/`, programs to `ROADMAP.md`, decisions to `docs/adr.md`.
- **THE BAR — the tracker is for work someone must do LATER, and nothing else.** Measured
  2026-08-07, and the trend is the argument: creation ran **2.4/day** over FU-050→100 and
  **4.4/day** over FU-100→153 — the last 53 ids took 12 days against 24 for the first 100. The
  Agents share of OPEN items went **34% (ids <100) → 92% (ids ≥100)**. The block did not grow
  because the loop has more debt; it grew because every finding became an entry.
  Before adding OR extending, three tests:
  1. **Can I just do it?** Context in hand, ≲5 min, safe now → **do it**. ⚠ **This applies to
     EXTENDING an existing item exactly as it applies to filing a new one** — it keys on the
     ACTION, not the artifact. Adding "Next: port the hold to `ci-red`" to FU-146 was deferring a
     five-minute fix I had already written twice; "I'm only updating an FU" is not an exemption,
     and that is precisely how it was rationalised (2026-08-07).
  2. **Is there a next action someone could start today?** No → it is NOT an FU. A finding goes
     to the owning doc, a session's story to `agents/coordinator/TICK-LOG.md`, an undecided fork
     to `docs/spikes/`. "Watch whether X recurs" is an observation, not a deferral.
  3. **Does an existing item already own this?** Extend it — but re-run test 1 first.
- **Resolving an item:** move it to [`follow-ups-archive.md`](follow-ups-archive.md) in the same
  commit as the fix, trimmed to the grep residue (what shipped / when / acceptance evidence /
  gotcha — a few lines) with an *(archived YYYY-MM-DD)* stamp. References elsewhere stay legal
  while the id is archived; when the entry expires out of the archive (≈a month, once stable),
  delete it and scrub only the **TODO-shaped** references — `FU: FU-NNN` gap-register cells and
  `Tracked by` lines (ADR-116, the name-anchor ruling). Every other reference is a **provenance
  name** — a stable coordinate in a never-reused namespace — and stays untouched, forever.
  **Repointing a TODO-shaped ref = the doc link survives**: the pointer loses the `FU-NNN` but
  gains a link to the doc that outlived it, so the trail doesn't go cold.
  `devbox run follow-ups-lint` checks all of this (TODO-RETIRED fails, TODO-ARCHIVED warns).
  **Then ask who was waiting on it** — `grep -n 'FU-NNN' docs/follow-ups.md` and re-read every
  hit as if filed today. Resolution is a graph walk, not a single edit: the item you just closed
  is often the reason another was deferred, and that one may now be a five-minute fix that
  unblocks a third. Keep going until a pass turns up nothing — one closure can drain a chain, and
  a chain left un-walked is how items outlive their blockers (23 of 57 open items cite an
  already-archived id, 2026-08-07).
  **Check for this actively:** FU-080 sat open at 91 lines with zero remaining work because its
  last leg was archived under a different id. A long item is a good place to look for a done one.
- **Adding an item:** next free id, into the fitting theme section (ids don't encode theme), bump
  the counter above.
- **An item that owns a standing/recurring `triage: dig` alert says so by a marker line** —
  `` `dig-explained: <Alert>[, <Alert>…]` — <reason> `` inside the open item; naming the alert in
  passing does not hold it from the [deep dig](agents/roles.md) (grammar: `agents/deep-dig-select.sh`).
- **Single-writer contract (2026-07-10):** this file is operator/meta-edited ONLY — agents never
  append here. The sequential ids + the counter line make it a guaranteed merge conflict under
  parallel writers, and it doesn't scale past platform loose-ends anyway. Agent-discovered
  shortfalls go to the governing repo's `specs/` as id-free `⚑ gap` flags (ADR-086, oracle-fleet
  ADR-OF-003); coordinator session findings go to the TICK-LOG.

_Last updated: 2026-11-23 (fu-sweep). One date, the last sweep's; what a sweep did is its commit and
`agents/coordinator/TICK-LOG.md`._

## Secrets (the "secret cleanup" track)

- [ ] **FU-005** — Decide whether an Infisical break-glass second admin is worth codifying (one
      super admin today, signups disabled).
- [ ] **FU-330** — **A scoped jail's Forgejo bot can reach the shared registry push token through a workflow.**
      Found by the #4360 security review, 2026-12-11 (ADR-174). Ruled 2026-12-12 (operator): push is scoped per
      path in the registry's nginx. LIVE 12-12 (#4404, #4432): users `games`, `kindergarten`, `school`,
      `teststuff-site`, `oracle-fleet`, each writing only under `/v2/<name>/`; the four Forgejo sites publish as
      their own user and no longer hold `releaser`. [`secrets.md`](secrets.md) §"its declared repos" holds the
      rule. oracle-fleet leg DONE 12-13 (#4434, oracle-iac#1247, host secrets sync). **Next:** drop the `releaser`
      fallback from the five scripts (`github-secrets-sync.sh:88-91` "else releaser"), rotate `releaser` (four site
      CIs could read it until 12-12; breaks agent-runtime/agent-coordinator pushes until re-synced), add
      `registry-auth-test` to `ci.yaml` (operator-direct), ADR-121 still names one push credential.
- [ ] **FU-331** — **A management-box verdict sandbox has no egress limit.** Found by the private 2026-12 platform
      security re-review (row GOV-N3; details stay there until fixed). Since #4437 only same-repo heads reach it, so
      this is defence against a hostile agent-authored head. **Next:** list one verdict run's destinations, then an
      owner-matched egress rule in the box's NixOS firewall allowing only those, inside a maintenance window.
- [ ] **FU-325** — **Agent pods hold credentials where the model can print them; nothing watches transcripts for one.**
      Incident [2026-10-29](incidents/2026-10-29-worker-env-dump-to-breached-provider.md): a worker ran `printenv`
      into a prompt and a vendor notice told us 24 days later. The exposed key is rotated (#3684); the class is open.
      The design (credential classes, sidecar, belt, build order) is in the private platform security review and
      registers here as an ADR + `docs/agents/credential-boundary.md` when its step 4 lands. Same class: an intake
      sitting's model sessions share the shell's uid, so #3765's unset env is hygiene, not a boundary. **Next:**
      step 1, alone — the transcript leak belt (gitleaks + a per-pod env tripwire over each new transcript object,
      alert `AgentTranscriptLeak`, positive control cut from the #3016 r1 run log); then the launcher's dead
      `OPENROUTER_API_KEY` branch, the worker sidecar, the loop roles, the lint.
- [ ] **FU-326** — **A stack repo can still reach platform credentials and cluster scope through ArgoCD (beside ADR-168).**
      Found by the #3768 security review, 2026-11-25. Mechanism, inventory and the six-step migration:
      [`stack-workspace-migration.md`](stack-workspace-migration.md) (ADR-169, `repos[].provision[]`, #3782 merged
      2026-11-27; the seat's review findings are a comment there). Open beside the migration: Applications in
      AppProject `default`; the provision bounds are keyed on an AgentStack name the stack itself writes; no per-stack
      storage ceiling; no gate keeps a platform bucket out of a stack's alias prefix; oracle-fleet's Infisical
      allowlist carries the platform `REGISTRY_PUSH_TOKEN`. **Next:** the migration steps (stack PRs, observe first);
      then the interim guard for project `default` (Warn/Audit first). After the last row (operator, 2026-11-27):
      reshape the schema into small namespaced claim kinds and drop the adoption-only fields.
- [ ] **FU-317** — **apiserver audit logs never leave the CPs.** Talos writes `kube-apiserver` audit
      logs on each control plane, but nothing ships them to Loki — so "who wrote this RBAC/Secret" has no
      answer off-node (found by the Kargo RBAC hardening, homelab#2798: a denied escalation is visible only
      as a VAP metric). **Next:** a kmsg-reader-shaped DaemonSet/Talos `machine.logging` route for the audit
      file into its own Loki tenant, retention bounded (the log is large); then a Kargo-identity query panel.
- [ ] **FU-318** — **Kargo install residuals + the platform-component kind gate (homelab#2798).** (a) Upstream:
      ask Kargo to make the management controller's startup cluster-wide Secret list (finalizer cleanup)
      optional — the last cluster-wide Secret read in the hardened install. (b) DONE 2026-11-08 (#3221,
      installed live on both runners).
      (c) `tests/kind-kargo/` is the first platform-component gate on the VM runner (ROADMAP P1 / ADR-082 cover
      stack gates only) — generalise when a second component needs one. Prod install LIVE 2026-10-28 (#2902).
      (c)'s CI wiring `platform-kind-kargo.yaml` lives only on draft #2798 (the e2e is on master) — operator lands or drops it.
- [ ] **FU-299** — **Backups: Longhorn target LIVE + drilled; every CNPG Cluster backed up by default (ADR-147) + drilled.**
      Longhorn → [`longhorn-backup.md`](longhorn-backup.md); Postgres → [`postgres.md`](postgres.md) §Backups (plugin,
      admission-wired, daily + `pg-backup-now`; infisical-pg restore 85 s, 704/704 tables). Rollout incident:
      [`2026-10-03-cnpg-wire-switchover-deadlock`](incidents/2026-10-03-cnpg-wire-switchover-deadlock.md).
      Daily job + UniFi settings-only `.unf` (01:00Z; the never-working autobackup was a corrupt Mongo
      collection, dropped) = PR#2196, applied + first run 2026-10-03 (3 backups, unit = epoch s).
      UniFi schedule as code (init container) + `UnifiAutobackupStale` belt = PR#2197, live 2026-10-03.
      **Next:** off-site copy — PARKED by the operator (2026-10-03: AWS-class target needs IAM + billing
      limits first; no cluster write access to an unbounded store yet) → a periodic restore drill.
- [ ] **FU-298** — **`oxlorg.opnsense` 26.1.11 vs a fresh router + os-frr 2.x (two defects).**
      (1) `acme_account` `register()` POSTs `acmeclient/accounts/register` without the uuid → 404 (the controller
      wants `register/<uuid>`; unchanged in 26.7.11); prod hides it, the test-VM harness pre-registers (#2105).
      (2) os-frr 2.0 dropped the neighbour `multiprotocol` field, so 26.1.11's `frr_bgp_neighbor` fails — the bgp
      role writes neighbours via `raw` since 10-26. Upstream
      #487 MERGED 12-15, released in 26.7.11 (12-16: 26.7-only, modules not backward-compatible, needs `httpx[http2]`).
      **Next:** (a) READY (both nodes on os-frr 2.1_1 since 12-26): bump the pin to 26.7.11 through the
      test-VM harness and drop the `raw` neighbour tasks; (b) the operator files (1) upstream (operator 12-21: next week, ~12-28) — unreported there,
      jail tokens cannot reach O-X-L; draft issue in TICK-LOG 2026-12-21.
- [ ] **FU-297** — **OPNsense test VM + rebuild drill + the CARP pair: POINTER.** Router-config PRs validated on
      VM 9110, box-posted on every head (ADR-152 step 1); a weekly from-nothing drill scores prod's click-ops residue —
      [`opnsense-test-vm.md`](opnsense-test-vm.md) (§The realism score, §The major trial); pair history: [`router-move.md`](router-move.md) §Status.
      Routers fetch from the box's LAN mirror since 12-04 (#4096,
      [`management-box.md`](management-box.md) §The router package mirror); firmware legs `on`: BACKUP 12-13 (#4458),
      MASTER 12-26 (#5552; attended, both nodes on 26.7.11p3). Drill read 12-21: realism 1, `version_match` 1.
      **Next:** (1) read the first UNATTENDED MASTER pass; (2) the converge MASTER step is `on` (flipped 12-29, #5645; the uncertain-toggle STOP is #5641): its first live pass, attended
      (ROADMAP §Deploy paths step 3), then the WAN `no-sync` rules (#5642; #5613; router-move.md, "The NAT states") — a TEMPORARY workaround for FreeBSD PR 298646 /
      opnsense/src#327: **REMOVE them (empty `opnsense_nosync_rules`, the role kept; the haproxy role's two by hand on both nodes — it only creates) once a firmware update brings the fix**,
      checked at every router firmware update (`gh api repos/opnsense/src/issues/327 --jq .state`); (3) rule on CI for `scripts/opnsense-drill.sh` (#2493); (4) #3539's first live PASS carry; (5) the
      firmware MAJOR TRIAL on the drill VM, report-only (#4063; proven 25.7 → 26.1 → 26.7 from the jail 12-04, #4066)
      — next: the first box-run on a 27.1 offer with the leg `on`. Relates FU-013, FU-298.
- [ ] **FU-309** — **Nothing moves displaced pods back after a maintenance window.** 2026-10-09 DIMM
      window: wk-04's pods piled onto wk-01/wk-02 (~99 % of 3900 m CPU requests; wk-04 ~20 % of 15900 m) and
      stayed; fstrim guards failed admission (`OutOfcpu`) until #2404's PriorityClass (TICK-LOG 2026-10-09
      14:05–15:05Z). 2026-12-22: m70s at 3554/3950 m stalled the box's longhorn engine move ~7 h — the new
      instance-manager is `nodeName`-bound, so no PriorityClass preempts (TICK-LOG). Priority ranks, it does not
      rebalance. Operator: "I will need one eventually, not a priority now." **Next:** evaluate the
      kubernetes-sigs descheduler (`LowNodeUtilization`, PDB-respecting, under `argocd/resources/`) vs topology
      spread; detector-first (a node-imbalance alert from kube-state-metrics requests). Relates FU-289, FU-285.
- [ ] **FU-208** — **runner image is oversized for the sentinel (4.9 GiB for a devbox-lint job).**
      Rollout shape SHIPPED 2026-09-04 (PR#1367): two DaemonSets split on `topology.kubernetes.io/zone`
      — metal two-at-a-time, pool VMs one-at-a-time behind an init gate on
      `pve_lvm_thin_pool_data_percent` < 75. The 09-05 "permanent hold" (post-trim floor ~80 %) is gone:
      pve's pool reads 48 % on 2026-09-24 and `runner-image-prepull-pve` is 4/4 Ready. **Next:** a
      sentinel-scoped closure (or a second, small image for `agents/coordinator/sentinel-argo.yaml`) —
      hundreds of MB, not 4.9 GiB. Relates FU-015, FU-093, FU-207, #80.

- [ ] **FU-205** — **WAN-upstream accounting — what hits GitHub/PyPI/ghcr/… from where: POINTER.** Operator ask
      2026-09-02 (two same-day WAN-limit incidents); hard constraint: FAMILY traffic never reaches the cluster.
      Design pass DONE 2026-12-12 → [`spikes/wan-upstream-accounting.md`](spikes/wan-upstream-accounting.md) (#4408):
      count at the homelab sources (nginx cache-miss logs → Loki, Cilium flows-to-world, nftables textfile counters on
      the CI VMs / mgmt box / jail host, one Grafana join); Insight stays an on-router completeness check; the homelab
      VLAN is rejected. **Next:** the operator's closed list in the spike — (1) source-side counting is the design, the
      VLAN leaves; (2) Insight GUI-only or a homelab-filtered puller; (3) router total WAN bytes into Prometheus?;
      (4) the jail-host leg in claude-jail? Side finding for FU-322: hubble port-distribution + drop ≈150k series.

- [ ] **FU-223** — **Does Longhorn honour `fsync` end-to-end — and what does it cost in CPU?** The
      2026-09-07 A/B measured a Longhorn replica-1 volume at **1.9× the fsync'd IOPS of raw XFS on the same
      device**. That is not physically possible for a flushed write, so the engine plausibly acks flushes
      it has not pushed. It matters because ADR-114's `metadata_fsync = true` exists to stop the LMDB wipe
      mechanism, and on a Longhorn meta volume it may not mean what it says. The same rig answers the CPU
      question (the engine's cost is CPU: `instance-manager` 0.5–0.9 core per zone node). Numbers:
      [storage-ledger](storage-ledger.md) §2026-09-07 + its amendment. **Next:** one experiment,
      same device: write with fsync → hard-stop the replica → verify the acked writes survived, and
      measure CPU per fsync'd IOP at queue depth one, raw XFS vs replica-1. It settles fsync honesty
      AND whether Garage moves to node-local storage. Not on the X240. Link: ADR-114, FU-137.

- [ ] **FU-229** — **Garage SLO breached on its own 30-day window and nothing alerts; CI-hour
      write churn unattributed.** 30-day reads 2026-09-10: availability garage-0/1/2 98.0/99.90/98.1 %
      (objective ≥ 99.95 %); p99 read 4.1 s / list 10.3 s (objectives 2 s / 5 s); rules exist (#1588).
      **No belt yet, by ordering (operator, 2026-09-13):** garage-2 leaves the X240 FIRST (resights 09-13/16/22).
      **Nightly shape (2026-10-03):** Garage's lifecycle worker (00:00Z) expires ~60–72k `allure-reports`
      objects/night since 10-01; meta volumes take 20–44 MB/s until table GC drains (~02:30Z), wk-metal-01
      `sdb` ~90 % busy → `GarageClusterFlapping`. **Next, in order:** (1) garage-2 off the X240 (third std
      SFF; ledger via FU-137); (2) THEN alerts on `garage:s3_latency_seconds:{p50,p99}_5m` + the 30d burn
      rate; (3) attribute one CI-hour window by bucket (the #499 method). Link: FU-093, FU-137.
- [ ] **FU-280** — **The first-party registry left Garage S3; the roll is bound by pve's uplink, not the volume. POINTER.**
      CUT OVER 2026-09-24 (ADR-121 amended): `registry.teststuff.net` = `registry-fs` on the 150Gi `registry-data`
      volume. **2026-10-14 the whole S3 half is gone** (#2558, #2560; FU-279's MPUs aborted first). Re-measured
      10-14, network first: ~75 MB/s uncontended; the 10-13 ~10 MB/s does not reproduce (a latency stall during
      the m70s PAUSE storm). A two-node roll from pve VMs saturates pve's 1 GbE (the hairpin through the wk-04
      ingress VIP). **Next (operator):** shorten the path (registry-fs beside the ingress, or in-cluster pullers
      off the VIP) vs accept ~21 MB/s per pve node; separately, `intel1` co-location (registry-data beside
      garage-0). Evidence: [`spikes/registry-filesystem-backend.md`](spikes/registry-filesystem-backend.md) §2026-10-14 re-measure.
- [ ] **FU-274** — **First-party images still ride the ghcr pull-through mirror.** Its biggest tenants
      were ours (`oracle-fleet-ingester`, `agent-base`, `oracle-fleet-static-site`: 320 revisions on
      2026-09-22), so our release churn sets the mirror's size, and its only size knob is the TTL (#1870:
      168h + 150Gi). Serve first-party images from `registry.teststuff.net` (ADR-121's "later"); the mirror
      then holds third-party images only. **Done 2026-11-13:** `agent-base` + `agent-coordinator` publish
      there only (#3330, keep-set `scripts/registry-keep-set.sh`; forced — both carry the Claude Code binary
      and their public ghcr packages are now deleted). **Next:** the two oracle images — reuse the keep-set
      script, then dual-publish → pin flip per image. Relates FU-196, FU-203, FU-280.
- [ ] **FU-194** — **homelab#541's kernel-log carve-out is STILL not true for a jail, after
      ADR-118 shipped** (found 2026-08-27 by testing the claim rather than restating it). The
      carve-out promises "any session with LogQL access reads kernel-log lines" — the motivating
      use case for the whole read door. But `kmsg-reader` runs in namespace `loki`, so its lines are
      tenant **`loki`** (verified: 11 kmsg streams there, 0 elsewhere), and granting a jail that
      tenant hands over the log store's own namespace. **Next:** either move `kmsg-reader` to its
      own namespace so the tenant is grantable alone (one namespace + a RoleBinding), or accept
      kernel truth as operator-only and FIX THE CARVE-OUT TEXT in
      `agents/coordinator/agent-read-rbac.yaml`, which promises a capability nothing provides.
      Detail: [`loki-tenancy.md`](loki-tenancy.md) §How a stack jail reads its logs. Relates FU-193.

- [ ] **FU-193** — **The Loki read door serves a self-signed, unpinnable cert** (2026-08-27,
      ADR-118 step 3). kube-rbac-proxy gets no `--tls-cert-file`, so it generates a cert at startup
      and a new one on every restart — callers use `curl -k` and cannot pin. Authentication is
      unaffected (the bearer token is TokenReviewed server-side), so this is
      confidentiality-vs-LAN-MITM, not identity. **Next:** decide whether a jail-facing API earns a
      `teststuff.net` HAProxy/ACME pair (ADR-088) or whether LAN-trust is the right posture, as
      `argo.teststuff.net` already chose. Detail: [`loki-tenancy.md`](loki-tenancy.md) §How a stack
      jail reads its logs.

- [ ] **FU-192** — **Three residues of the ADR-118 tenancy flip, all deferred deliberately**
      (2026-08-27, step 2). (a) Grafana's tenant list is a SNAPSHOT — Loki has no wildcard tenant,
      so an all-namespace view must enumerate, and a namespace added later is invisible there
      until someone edits the datasource. (b) ANSWERED 2026-09-24: the per-namespace baseline peaks
      at 1.23 MB/s (`argo`, 25 d), next 0.35 (`longhorn-system`), so the per-tenant 8 MB/s binds only
      a runaway and stays — the win is banked (doc updated). (c) the OTel rail writes under a static
      `monitoring` tenant. **Next:** (a) — generate the datasource's tenant list from the live
      namespaces instead of a committed snapshot. Detail + options:
      [`loki-tenancy.md`](loki-tenancy.md) §What tenancy costs the operator.

- [ ] **FU-191** — **The admission-controller seat: engine UNDECIDED (Kyverno vs OPA Gatekeeper),
      gated on a SECOND use case** (operator, 2026-08-27). §L0b settled the **CLI** seat only; a
      webhook in the pod-creation path is a different job (`failurePolicy`, HA — a broken one
      blocks pod creation cluster-wide), so it is decided on evidence per the ≥2-pattern rule,
      not by the CLI incumbent. **Use case 1** is tenant labelling — mutating a pod to carry the
      tenant its namespace declares, which is what would let ADR-118 go tenant==**stack** without
      a namespace→stack map in Alloy ([`loki-tenancy.md`](loki-tenancy.md) §Why tenant ==
      namespace). **Next:** collect use case 2, then judge on webhook blast radius, authoring
      model, and whether ONE engine can serve both seats. ⚠ Nothing is built until it is chosen.
      Relates FU-106 (IAC-G04), ADR-118; the §L0b narrowing is [`iac-lane.md`](agents/iac-lane.md).

- [ ] **FU-190** — **A mounted-ConfigMap change in `argocd/resources/**` does not roll its
      workload; the trigger is a hand-bumped annotation, and forgetting it is SILENT.** Four sightings:
      Alloy + `StatefulSet/loki` (08-27, ADR-118), `blackbox` (08-31, a belt shipped dead), `cf-api-proxy`
      (09-03). **Audit 2026-10-03:** of 20 long-running raw workloads mounting a ConfigMap, 5 use
      `configMapGenerator`, 6 a hand-bumped annotation, 9 NOTHING (blackbox, cf-api-proxy, loki-rbac-proxy,
      3 mirrors, registry, registry-fs, runner-image-prepull-pve). **Next:** choose kustomize
      `configMapGenerator` (proven in [`otel-collector/`](../argocd/resources/otel-collector/kustomization.yaml);
      ⚠ with prune, a rollback references the pruned old CM) or a CI check that reddens when a config
      moves without its consumer's annotation. Relates ADR-083.
- [ ] **FU-137** — **Garage durability + metadata reclamation: POINTER.** Fired 2026-08-24 (meta LMDB
      wiped with the pve thin pool — [incident](incidents/2026-08-24-pve-thin-pool-garage-meta-wipe.md),
      homelab#884). **ADR-114** + addendum + 2026-09-07 amendment answer both halves; mechanism and
      numbers live in [`garage.md`](garage.md) and the [ledger](storage-ledger.md). Done: rf=3 across
      three physical zones (09-07); the unattended rotation loop (09-09); garage-1 on its own PM961
      (09-12; slid onto m70s's shared `nvme` 2026-10-13 — ledger §the selector-less audit, #4218; moved back 2026-12-08 night with the `garage` disk fence, #4228 — ledger §2026-12-08/09; garage-2 → pve `intel0`, #4229/#4230 merged 2026-12-09, leg 3 ran); CNPG required zone anti-affinity (09-21, #1840/#1842, oracle-iac#900); CNPG replica-1
      (09-21, #1843 — ledger §2026-09-21; stack clusters wait on a zone node label). **Next:** the
      backup CronJob (ADR-114's logical-deletion class). Operator intent: metadata maintenance is
      unattended. Relates FU-013, FU-012, FU-093, FU-223, ADR-031.

- [ ] **FU-072** — **The kata service-VIP workaround is REMOVED; soaking: POINTER.** PR#1372 (2026-09-04)
      deleted `resolve_ep`, the rewrites and `dnsPolicy: None`, so every ride uses service DNS. The
      service-VIP leg is PROVEN (oracle 432-r1). The dind/kind leg is unexercised. History, symptom
      matrix, the two legs and the regression signature (a bare pod IP in `AgentWorkerEgressDropped`
      → `git revert 773ad63e`): [`spikes/kata-service-vip.md`](spikes/kata-service-vip.md) §Removal
      and soak. **Next:** watch the first in-pod `devbox run e2e` (a `task/build` ride) under kube-dns;
      once soaked, drop the dead CNP LAN-resolver DNS leg and the `endpoints`-read grants. Relates
      FU-116, FU-187.

- [ ] **FU-010** — Infisical↔CNPG uses `sslmode=disable` (node-pg rejects CNPG's self-signed
      cert). Fine pod-to-pod; revisit if Cilium transparent encryption lands.
- [ ] **FU-323** — **Prod Postgres frozen at 18.3; `imageName` undeclared for three of four clusters.**
      CNPG's default image applies only to NEW clusters (1.30.2 notes), and every live Cluster
      carries `spec.imageName: …postgresql:18.3-system-trixie` — so no chart bump moves a minor:
      18.6/18.7's CVE fixes never arrive. Only forgejo-pg's comes from git (tofu); grafana-pg,
      infisical-pg, oracle-pg exist only live, so nothing proposes a bump and ADR-166's prod side
      has nothing to read. Deferred: an `imageName` move restarts each cluster — an attended
      window (`pg-backup-now` first). **Next:** declare `imageName` in every Cluster manifest under
      a Renovate manager, bump to 18.7 in a window, cnpg chart 0.29.1 → 0.29.2 alongside.
- [ ] **FU-012** — **Remote/encrypted tofu state backend + the dangerous creds off the jail:
      POINTER.** Hard prerequisite for anything that plans/applies off the operator's machine (the
      FU-097 drift belt, the out-of-cluster applier). Migration state, the per-root cone rulings,
      the `use_lockfile = false` ruling and the runbook: [`docs/tofu-state.md`](tofu-state.md) —
      4 of 5 roots on encrypted Garage state (3 since 2026-08-04, github 2026-09-13 — FU-238); **`main`'s state + the dangerous
      creds MOVED to the R12 box 2026-09-13** (the jail applies main through `devbox run mgmt-tf`).
      **Next:** box-scoped credentials — the `mgmt/scripts/mgmt-provision-secrets.sh` table is the JAIL's
      entries, swapped one line each as minted; **first: a scoped read-only kubeconfig for the box's
      plans** (the #1635 finding — `main` + `cloudflare` plan PR heads with the admin kubeconfig;
      stage 1 denies new `kubernetes_*` data sources / `import` blocks meanwhile). Snapshots: #1834. Relates FU-097, FU-136.
- [ ] **FU-013** — Home Assistant `/config` (and other stateful data) backup → Garage S3 with the
      bucket-id in git — the missing "boot-from-git" DR leg (Longhorn replicates in-cluster, it
      doesn't DR). `tofu/homeassistant.tf`. **Router leg LIVE 2026-09-29:** prod users + keys
      minted (#2108), un-suspended (#2117), first run proven. Router leg ACCEPTED 2026-11-23: in 18 d the
      unattributed-revision alert fired only on attended root writes (11-18 router session, 11-22 users
      play); daily backup green. **Automation key DONE 2026-10-26:** every play + `opnsense/*.py` runs as `automation`
      (the wrapper, the node converge, the box's env, the test-VM harness); 11 privileges added (the
      403s on test VM 9110), root only for the users play. **Next:** the HA `/config` leg.
- [ ] **FU-039** — **Platform self-service (XRD claims) — next legs: POINTER.** Design,
      completion table and open legs of the public-ingress leg (test claim, zone-phase rulesets,
      product zones, the edge-metrics GraphQL poller — its edge-5xx belt landed 2026-10-29 as
      `CloudflareEdgeHost5xxRatio`, #3019): [`docs/cloudflare.md`](cloudflare.md) §PublicRoute + §Observability. The first consumers
      are live and checked (homelab#1334); the ha retrofit (consumer #2) landed 2026-10-26 (§Remote
      access — the cloudflared pin's manual edge, G16 resight). Per-stack thin PRs remain: LAN
      subdomain opt-in (ADR-092), git repos, AppProject/ns. **Next:** zone-phase ruleset aggregation
      (one claim per phase per zone today — on teststuff.net the ha claim holds the custom phase).
      Program: `ROADMAP.md` → "Platform self-service via Crossplane". Relates ADR-076, ADR-085, ADR-092, ADR-101.
- [ ] **FU-282** — The PublicRoute **origin mark** reads the homelab's WAN address from
      `wg.teststuff.net` — the WireGuard endpoint's ddclient record (ADR-090). Correct value,
      misleading name: a reader of the Composition has no reason to expect the VPN endpoint to be
      load-bearing for an edge header, and renaming/retiring that record would silently break the
      mark. **Next:** give ddclient a second target (`egress.teststuff.net`,
      `ansible/group_vars/opnsense.yml` + a router apply) and repoint `$egressRecord` in
      `argocd/resources/publicroute/composition.yaml` — one line each, but it needs a live
      OPNsense apply, which is why it is not in the build. Cosmetic until then: the mark works.
      Detail: [`docs/cloudflare.md`](cloudflare.md) §PublicRoute — origin mark.
- [ ] **FU-055** — Flip the `oracle-fleet` repo `private` → `public` when that stack reaches its
      planned open-sourcing milestone ("P3" in its design doc, kept out-of-repo). The flip is a
      `tofu/github/repos.tf` visibility change + `allow_forking = true` (GitHub forces forking on
      public repos), applied outside the jail. `oracle-iac` stays private permanently.

- [ ] **FU-237** — **Build the management sentinel (ADR-131)** — plan-on-PR for the tofu roots,
      evaluated on the R12 box behind a pre-execution input allowlist, verdict-only back under
      `homelab-sentinel`. **Steps 1–3 BUILT 2026-09-13**; (a) the flip LIVE (PR#1617); (b) the
      in-cluster no-root poster LIVE (#1631); `mgmt-policy-test` is a `ci` step; **(e) the
      stage-1-refusal wedge (no merge, no review — #1718) RULED + BUILT 2026-09-16, PR#1721:**
      gate unchanged, `devbox run mgmt-human-plan -- <pr>` posts the human plan's verdict, a full
      `mgmt-tf apply` stamps the apply baseline, `provider "…" {}` denied everywhere — §MB3 "When
      the box refuses". **Next:** (c) the per-role user + env split; (d) the doorbell edge (lower
      priority). Design + build state: [`management-box.md`](management-box.md) §MB3. Relates
      FU-012, FU-097, ADR-130.
- [ ] **FU-241** — **One SSH seed key now opens root on BOTH hypervisors.** `tofu/providers.tf`'s
      `nx02` alias reuses `var.proxmox_ssh_private_key_file` (the pve seed), so a compromise of the
      jail/box key is a compromise of pve AND nx-02. Deferred, not ignored: the key is already the
      root-of-trust for pve and splitting it buys nothing until the two boxes differ in trust (a
      guest-workload hypervisor, or nx-02 leaving after the R11 noise trial). **Next:** mint a
      second seed at the first reason to distinguish them; until then the DR step is written down
      in both `providers.tf` and the nx-02 row of `machines/machines.yaml`. Relates FU-012.
- [ ] **FU-244** — **Transient PXE flags leave git (ADR-132 consequence).** `tofu/provisioning/matchbox.tf`
      says groups are transient and holds none — yet `nx_01_diag` was committed 2026-09-16 (f844711a) because
      the live flag existed in git nowhere. Rule: a flag is procedure state, never a commit. Interim shape:
      `tofu/provisioning/flags.local.tf` (gitignored `*.local.tf`) holds per-node groups; flag = write + targeted
      apply, unflag = delete + targeted destroy; the box's provisioning plan shows a live flag as drift until
      unflagged (the belt); a lint refuses `matchbox_group` in TRACKED provisioning files; provisioning.md
      steps 1/6 + the onboarding skill rewritten around it. (`nx_01_diag` is gone — #1822 dropped it,
      2026-09-21; no flag stands in git.) Shape + lint LIVE (PR#2199, 2026-10-04: matchbox.tf header, `machines-lint`
      check 3). **Next / end state:** the reconciler sets and clears flags inside one sync. Relates FU-235.
- [ ] **FU-239** — **`homelab-jail-read-all` plans as a standing group-order permutation (2026-09-13).**
      The API's read-back order for its 146 + 45 filtered groups is arbitrary (not catalog/id/name
      order — measured), provider 5.x compares positionally, and 5.25.0 (#1636) did not fix it.
      Mitigated: `scripts/cloudflare-token-tf.sh` excludes the resource from plan/apply by default
      and runs a targeted plan that reports REAL `+`/`-` elements (`CF_INCLUDE_READ_ALL=1` to
      include). **Next:** re-test on each provider bump; if a release normalizes group order,
      drop the default exclude. Alternative if it never does: hard-code the id list (rejected
      2026-08-12 as a frozen catalog) or `ignore_changes` (loses the widening signal).
      `docs/cloudflare.md` gotcha 3 addendum. Relates FU-156, FU-157.
- [ ] **FU-070** — **Main-repo bootstrap: MIDDLE GROUND BUILT 2026-08-03 (operator ruling —
      template repo REJECTED: unexercised templates stale by construction).** `new-stack --from
      <donor>` mechanically copies the shared surfaces from the LIVING donor checkout (content
      can't stale; the surface LIST asserts loudly when it does) + emits a VANILLA deployable
      chart/Dockerfile (pipeline-proof day one — product shape arrives via specs/goal issues)
      + prints the LLM-adaptation worklist (the judgment half). First consumer circles DONE
      2026-08-03 (circles a34b261). **Next:** the cross-stack drift role (roles.md) owns long-term convergence — this
      item closes when that role exists. Relates FU-052.
- [ ] **FU-016** — SLSA Phase-1: cosign signing + SBOM + scan on the hosted runners (both tiers).
      Plan: `docs/slsa.md`.
- [ ] **FU-017** — Merge the two runner GitHub Apps (`homelab-arc-…` + `homelab-runner-registrar`)
      — both need only org self-hosted-runners R/W. `docs/github-setup.md` §2.

- [ ] **FU-185** — **Shellcheck gate on the agent glue.** The 2026-08-24 audit: ~13 shell defects,
      disproportionately SILENT (SC2318 = the `local`-expansion bug that killed every scout tick for 6 days, #854).
      ADR-113 rules the split (bash = glue, logic = Python). **Gate LIVE 2026-10-31:** `shellcheck-lint` (#3081,
      baseline `scripts/shellcheck-baseline.txt`) + its `ci` step; dataflow analysis OFF since #3102 (4.3 GiB on
      coordinator-scan.sh, #3094; needs the `large` runner class, #3132). scripts/ burnt to 0 (#4425, 2026-12-13;
      baseline 135 → 86). **Next:** the 86 left are agents/** (human tier; proposals in the 2026-12-12 TICK-LOG), and
      `meta-needs-attention.sh` can exit 0 on an empty read after an inner gh failure (the NEEDSMETA arm mass-clears
      + re-emits; the ALERT twin quickfixed f703ec39) — fail loud on a gh error. Relates ADR-113, #854.

- [ ] **FU-321** — **Deploying an in-repo image costs a second master commit (the auto-bump pin PR).**
      141 of 949 master commits in 30 days were image bumps (127 `agent-gateway`, 14 ARC runner; measured
      2026-11-12). Options — Kargo patching the Application, a pins repo, a content-addressed tag — in
      [`spikes/deploy-pin-without-git-commits.md`](spikes/deploy-pin-without-git-commits.md). **Deferred
      (operator, 2026-11-12):** Kargo rolls out in the oracle stack first. **Next:** once that rollout has
      run unattended, the operator picks an option; then move one homelab image and measure a week.
      Relates FU-318, #3088.

## Agents
- [ ] **FU-293** — **`scripts/` is one flat directory and path-based ownership cannot cut it.**
      Inventory by executor 2026-09-28 (~26 CI gates, 16 box, 1 cluster pod, ~45 seat-only; 143/146
      commits in a month seat-authored). First cuts the same day: the box's closure → `mgmt/`
      (PR#2088) and the rest of `scripts/` un-owned + worker-authorable under the
      [ADR-142](adr.md) trial (gate-change lens + gate-drift report). **Next:** the trial
      re-reads 2026-10-28 (10-05 re-read: keep) (revert or keep; the box verbs + `mgmt/` stay owned
      until the box is decided); then decide whether the seat-only scripts move out of `scripts/`.

Sub-grouped 2026-08-07 — the block had reached 34 of the tracker's 57 open items and read as one
lump, so nothing could be scanned by concern. The groups are the loop's own stages, not invented
taxonomy: an item belongs where its NEXT ACTION lands. Keep them; adding a sixth group is a signal
the block needs pruning, not more headings.

### Dispatch & issue lifecycle — the scan's clauses, holds, doorbells, and how an item moves

- [ ] **FU-292** — **Runtime-major adoptables have no harvest.** The migration lens now lists what a new
      Python/Node/Go release lets the code adopt as ordinary `Follow-ups:` bullets (PR#2025 + this
      change), but a Renovate PR has no container (ADR-127), so no merged-closeout harvest turns them
      into an issue — the seat files one backlog issue per runtime bump by hand (openrouter-operator#80
      → the py314 items landed in #82). **Why deferred:** the container rule is a design ruling; the fix
      is a harvest target for dependency PRs (one issue per runtime bump on the repo), not a lens edit.
      **Next:** decide the harvest's owner (coordinator scan at the bump's merge vs the stint closeout)
      standalone (#2014 closed 10-31 without it): the scan island at the bump's merge vs the retro island's harvest; until then the lens tells the reviewer to write the bullets anyway.
- [ ] **FU-306** — **ci-runner VM replaces are still a human apply; the attended verb is proven.**
      `scripts/runner-maintenance.sh run` recreated both runners 2026-10-08 (incident
      [2026-10-06-ci-runner-disk-full-key-in-plans](incidents/2026-10-06-ci-runner-disk-full-key-in-plans.md)).
      **RULED 2026-10-14 (runner pin):** Renovate-track `github_runner_version`, and a pin bump must NOT replace a VM
      (it lands at the next attended recreate; the runner self-updates in place). Tofu half DONE (#2579, 10-14).
      Box wiring DONE (`apply_vm_recreate` mode `on` 2026-11-14, #3372). **Next:** Renovate-track the pin — a
      `# renovate: datasource=github-releases depName=actions/runner` line over the default in `tofu/ci-runner.tf`
      (no `.github/` touch); check its lane first (a merged bump now recreates unattended). Then archive.
- [ ] **FU-305** — **A devbox toolchain bump wedged the management box's loops; the sentinel failed SILENT.**
      10-07 #2362 → every box `devbox run` exit 1, no sentinel verdict. Class fix #2457 (no gate loop runs devbox; iac-sentinel
      runs the BAKED lock) — management-box.md §Two pins. Caveat: devbox logs the mgmt PAT (`--option access-tokens`) into the
      root-only unit journal on an internal error — redact before shipping box logs.
      10-31 resight: #2919 left the box venv stale → devbox's 'overwrite? (y/n)' prompt fails w/o a TTY → the belt's OPNsense
      leg (still `devbox run`) exit 1 → `MgmtBeltCheckFailing{check=ansible}` since 10-28 11:19Z; #2457 missed it. Un-wedged
      10-31; class fix #3052 (`5df5ea7f`: ansible from `devbox.lock`, `OPN_ANSIBLE_BIN`; first box tick 14:17Z PASS). 11-01, a
      SECOND wedge: an un-timed `kubectl exec` into a hung cilium agent froze every loop, the sentinel starved 3 h+, nothing
      alerted (bounded, #3123). **Next:** (1) drop `pkgs.devbox` + its stale comment from the `mgmt-belt` unit `path` with the next
      `mgmt/nixos` change; (2) `MgmtSentinelLoopStale` (replays 10-07 20:15–21:10Z + 11-01) — the ORIGINAL deliverable; archive.
- [ ] **FU-311** — **Every jail shares ONE user-PAT rate pool.** All mono/stack jail PATs (and their
      subagents, and `exporter-pat`) are the operator's identity, and GitHub counts the primary limit per
      USER: one 5000/h core pool (two PATs read one counter, 2026-10-10). A seat subagent's hand-rolled
      `gh` poll loop drained it ~13:59Z (~140 req/min) — reviews stalled in every jail, `pr-wait` read
      false reds (#2440). Shipped: the pool's real core series (#2442 → `GithubRateLimitLow` sees it) and
      the jail-card rule "wait on PRs through `pr-wait`, ≥1 min polls" (claude-jail#4). Deferred: the
      structural lever — jails off the shared user identity (App installation tokens per jail class
      inside the `teststuffstash` boundary). **Next:** decide that after a week of the series. Relates
      FU-290 (the App-installation sibling), FU-084.

- [ ] **FU-291** — **The reviewer finds in round N what already existed at round N-1's head.** 2026-09-27:
      homelab#2002/#2004 — each late finding = CI run + ride + fix round. MEASURED 2026-12-12
      ([`spikes/review-late-findings.md`](spikes/review-late-findings.md), `scripts/review-late-findings.py`, #4416):
      335 findings in 148 CR rounds N≥2 over 60 d — repeats 50 %, strict late 8 % of decided; a fix round costs a
      median 0.54 h (p75 3.7 h). **Next (reviewer changes = a loop component → stop-and-ask):** (1) a branch-wide
      `git grep -nF` "same-term sites" list per blocking finding (≈1.4–2.7 % of rounds); (2) the bigger lever — check
      round N-1's asks were closed before review N. Re-run the tool after either. Relates ADR-103, FU-046.

- [ ] **FU-178** — **Two readers, one mirror: the doorbells read `agents/stacks.json` while the
      scan reads the live cluster claim** — a claim change (chain redirect, knob flip) reaches
      the scan in minutes and the doorbell side only when someone remembers to sync the file
      (found live 2026-08-02: a redispatch rode the file's stale chain two hours after the claim
      moved). Rescued 2026-08-19 (the untracked-work sweep — its only home was a meta-state durable
      warning). **Next:** doorbell-side callers (`coordinator-session.sh`, `agent-session.sh`,
      `coordinate-ring.sh`) read the cluster with the file as the probe-failed belt — the same
      merge `stacks_json()` already does; or extract that seam for the launchers. Relates
      FU-049 (generating the mirror), ADR-085.

- [ ] **FU-169** — **Differential coverage as a REVIEW INPUT (operator design, 2026-08-13).**
      The reviewer can't see whether a PR improves or reduces coverage; the blanket per-repo
      % gate can't say WHICH new lines are uncovered. Target (the SonarQube shape): CI computes
      the branch-vs-master diff coverage and the review runs on a coverage-annotated diff, so
      every missed line needs a stated justification instead of a threshold nobody can argue
      with. Stack-repos-first (pytest-cov exists on sleep); homelab's bash/YAML CI mostly
      exempt. **Next:** pilot on ONE stack repo — diff-coverage step in CI + the annotation
      surfaced to the reviewer. Relates FU-095, ADR-103.
- [ ] **FU-182** — **The pushgateway grows without bound (no TTL on pushed groups).** Writer twin of homelab#807;
      the 08-24 HELP-line log flood fixed (agent-runtime#84, homelab#811). Groups 3223 (10-03) → **3631 (10-14)**,
      ~37/day; **4427 (11-16)** — the 128Mi limit OOM-looped from 11-06 (23 kills), raised to 512Mi as a stopgap. Pattern: [`docs/patterns/observability.md`](patterns/observability.md). **Next:** group hygiene —
      a cleanup pass (cron or push-time) deleting terminal-ride groups older than the ledger's retention need,
      sized so reads stay flat. Relates FU-131, observability §B1.


- [ ] **FU-283** — **A hung CI run or runner has no watchdog** (oracle handoff, 2026-09-23). Run side: oracle-fleet
      PR #716's `ci` hung 53 + 41 min (normal 16–31) and the coordinator's ci-red directive gates on a run-level
      `failure`, so #709 sat parked ~3 h until a human cancelled. Runner side, 2 sightings: `lh5df` (nx-01, 12-09 →
      12-12, ~3 d) and `vq6sm` (wk-metal-03, 12-12 20:53Z → 12-13 16:16Z, deleted in a window). Cause: the listener acks a
      job and blocks forever on `GetJobMessageAsync` (runner 2.338.2, no deadline) — no Worker starts, GitHub fails the
      job at +10 min, the pod never exits. `ArcRunnerPodOverstayed` caught both only at ~16.5 h, and stood 60 h on
      sighting 1 with no one acting (a `triage: dig` routing gap). Runner belt LIVE 2026-12-13 (#4492):
      `ArcRunnerAliveAfterJobDone` (pod alive 15 min after its job completed; vq6sm replay fires ~16 h earlier) + exporter
      `filter=all`/`run_attempt` (lh5df's re-run gap; partial-re-run copies no longer go negative). **Next:** run side —
      alert at 2× a workflow's p95 wall. Push-triggered `sync` queues behind a full pool. Relates FU-200.

- [ ] **FU-171** — **A session longer than its ~1h git token gets 401 from `gh`, both arms.** `<stack>-agents`
      holds no git Secret, so `LOOP_FETCH`'s one token at PREP is all a session has. 12 sightings: 8 in #1370
      (closed 12-29, the evidence log), oracle #328 (09-01), reviewer #447 (08-14) and PR#1228 (09-01, verdicts lost), #2181 (10-06). Coordinators have
      a by-hand re-fetch in the brief since 12-24 (#5325); the reviewer has nothing.
      **Ruled 2026-12-29:** with no token file, the `gh` wrapper fetches from the git broker for its own role.
      Wrapper = agent-coordinator#41 + #42; launcher half = #5658 (merged 12-30). Both halves live.
      **Next:** verify on a session whose start token expires mid-run (coordinator pods end at 3600 s, so not
      "a >60-min coordinator"): a second `role=` broker line from it and a `gh` call that works after the expiry. Relates FU-170, #435.
- [ ] **FU-172** — **#447 r1 review residues (operator merged wittingly, 2026-08-14).** The
      verdict died in posting (FU-171); the operator merged #447 direct (08:11Z). Findings are
      preserved in S3 (`reviewer-r1-20260814T075318Z`). Remaining: (1) only-free guardrail
      admits ANY `opencode/` id on the paid key — sentinel warns only (ACCEPTED RISK under the
      "assume free for now" direction; fail-closed decision later); (2) the zen metering
      self-test is vacuous (≈0.0 passes with no row recorded); (3) pre-existing hole: the
      only-free check admits `opencode-go/<id>:free` before the rail denial; (4) `_opencode_scrub`
      drops OpenAI-shaped function tools on the /api surface (since #421; relates #448).
      Next: (2)+(3) small PR; (1) decide with FU-170's signal choice; (4) #448 closed 08-17 (re-scoped to the LiteLLM SDK) — re-check whether `_opencode_scrub` still drops tools.
- [ ] **FU-167** — **Replay-harness cleanup: POINTER.** Plan, evidence, and per-move status —
      including stint #661's bulk execution (table batches 2–4, move-7 suite fold-in, the #354
      adversarial acceptance PASSED first try):
      [`agents/replay/README.md`](../agents/replay/README.md) §The cleanup contract.
      Moves 1 + 4 and sprout #678 DONE (verified 2026-10-03). **Next (fix-density, no deadline):**
      straggler small families as touched.
      Relates ADR-097, ADR-103, FU-168.

- [ ] **FU-090** — **Sprout index / issue authoring: POINTER.** All legs, the breaker-#1 gate,
      the shipped sub-issue lineage (2026-08-02), the `Touches:` contract (ADR-097) and the
      retro-checkpoint terminal: [`docs/agents/issue-authoring.md`](agents/issue-authoring.md).
      Sprout series shipped (#209 `goal_sprouts_filed_total`; IL-G04 closed 2026-10-14), depth gate in the reviewer
      (rule 7) — **no machine Next left**; what remains is the operator-deferred list below.
      **Operator-deferred:** `issueAuthoring.selfQueue` (10-13: subscription
      rides now settle at $0 in the pre-flight — #2545, retro r8 F2);
      the goal lane's PHASE-keyed model/checkpoint design (a `GOAL_MODEL` knob turns the wrong
      axis — [`model-routing-history.md`](spikes/model-routing-history.md) §M10 ⚖, 2026-08-11; design before wiring).
      Relates FU-087, FU-044, FU-111, ADR-094, TICK-LOG §Loop safety.
- [ ] **FU-200** — **The brief's fleet-strike rule: reader BUILT, re-key open.** "Same `error_class=` on ≥2 issues
      in 24 h ⇒ one `AGENT_ERROR` + one platform issue" (retro r4 F2) was prose; 09-01's four `unknown` strikes went
      uncorrelated. Reader BUILT (#1235; IL-T30 in [`issue-lifecycle-fsm.md`](agents/issue-lifecycle-fsm.md));
      09-13 it latched five ISSUES for one PROVIDER fault. **Next:** re-key provider/model/neither against the gateway's
      strike store (GW-SESSIONS-OUTCOME; Goal #1640 closed superseded 2026-11-01). Relates FU-199, agent-runtime#85, model-routing §M1a.

- [ ] **FU-320** — **Island intake: the gateway admits its own ordinary work (P6 first leg).** Brief
      [`islands/intake/rules/intake.md`](../islands/intake/rules/intake.md), selector `islands/intake/scripts/intake-select.sh`, design + evidence
      [`spikes/island-intake.md`](spikes/island-intake.md) (#2978). WIRED: dig source 2026-10-28 (#3004 + #3008, `island-intake`
      CronWorkflow 05:00Z, receipts = the ruled-input ledger); issue pile + re-reads 2026-11-11 (#3259, ADR-163; `prefer: strongest`).
      **Review-and-repair LIVE 11-15** (#3378/#3381, spike §Run 4), `gap` + `escape` sources, scan/launch/retro intake islands (`docs/intake/`);
      **learning loop 11-19** (ADR-164); **own island 11-20** (#3570, Goal #3574 → #3598, [`CONTRACT.md`](../islands/intake/CONTRACT.md));
      **own App 11-22** (`homelab-intake`, #3676/#3677/#3682). Ordered not-started list: [`spikes/island-ladder/README.md`](spikes/island-ladder/README.md) §Direction since the spike.
      **Next:** spend — price one whole delivery before any intake limit (meta-state pickup 12-21; five proposed rulings in TICK-LOG 12-21 second-jail entry); post-#4793 read DONE 12-22 (ADR-176): 33 bodies #4795–#4872 carry 0 code blocks (#4789 had ~58 python blocks), 26 PRs merged, 5 got CHANGES_REQUESTED (1 round each; row-level spec findings + one real worker bug #4818, none from a missing requirement) — residual: spec bodies still 10–25 KB of verbatim page prose; the replay runner + the edit-PR leg (unbuilt). **Design owed (operator 2026-12-25):** intake always queues — it never holds small related items to build one Goal, and nothing in the loop suggests it (24 h: coordinators $156 for $42 of worker rides, 49 master merges).
      oracle-fleet as second island RULED (facts in the stack repo, ADR-160, #3209). Settle: bot-filing → `agent/queued`
      ≈ 0 days, two weeks, rides ≤ 2 rounds. Relates FU-270, FU-249, ADR-139, ADR-155/156, ADR-122.
- [ ] **FU-220** — **Locked python rides no longer use the PyPI cache; recovering it needs a
      TRANSPARENT cache, which is a trust decision.** `UV_FROZEN=1` (2026-09-07, PR#1485) stops uv
      rewriting committed locks to the LAN index, at the price of `--frozen` installs fetching
      files.pythonhosted.org over the WAN — all four python-profile repos (homelab since #3225) commit a lock, so the
      `/packages/` zone is fed only by unlocked paths now. Mechanism, the measured uv behaviour
      and the two named costs of the transparent shape (forged certs for public hostnames in
      sandbox pods; hostAliases delete the upstream fallback) live in
      [`patterns/python-stack.md`](patterns/python-stack.md) §caches. **Next:** measure what the
      bypass costs (wheel bytes/ride × rides/week) before spending anything — operator decision. Also decides jail-cluster
      pods (#3678, 11-22: the rig's egress drops files.pythonhosted.org, no `uv sync --frozen` gate runs). Relates #1300/#1413. CI leg done 12-21 (#4758, same doc); untested: ci-runner VMs carry no cache env (attended rebuild), the nested playwright container's reach to the PyPI cache.

- [ ] **FU-197** — **manifest-lint fetches every kubeconform schema from raw.githubusercontent.com
      on each CI run — uncached, so a GitHub-raw hiccup reds the required check.** Bit PR#1099
      (2026-08-31): the runner got HTTP 400 on a schema fetch (a guaranteed-404 kustomization
      lookup; the jail saw 404 for the same URL) and kubeconform hard-failed the lint. The
      kustomization class is excluded now (`manifest-lint.sh`, same commit), but every REAL schema
      fetch (~101/run) still rides the public internet with no mirror — unlike images (ghcr/MCR
      mirrors) and nix (shared /nix). **Next:** vendor the used schema set into the repo (or bake a
      `-schema-location` cache into the warm ARC runner volume) so the lint is hermetic; grep
      showed no existing FU/ADR covers schema caching (FU-144 is the schema-BLIND-kinds half).
- [ ] **FU-255** — **floating-tag pulls through the pull-through mirrors (the homelab#1739 exposure).** A *tag*
      pull revalidates live upstream on every request and neither mirror bounds that fetch (ADR-091 update). Audit
      DONE 2026-12-12 (inventory in TICK-LOG 2026-12-12 second-jail token batch): #4424 digest-pins `alpine:3.24` in the
      11 node-fstrim CronJobs (had drifted across 3 digests); xr-render/publicroute-tf-validate refuse undigested refs;
      `AGENT_DIND_IMAGE` pinned; live `IfNotPresent` floating tags are not exposed (a pin rolls each workload).
      **Next:** the one exposure left, `playwright/python:v1.62.0` via mirror-mcr in `gateway-specs-site-e2e` — a Renovate
      customManager for `PLAYWRIGHT_VERSION` in `.github/renovate-global.json` (operator-direct), then the digest pin
      (oracle-fleet's `static-site-check.sh` has the same shape).
- [ ] **FU-153** — **in-pod CI and in-CI CI disagree under kind, and no lever says which is right.**
      circles#19 r2 reported `ci_passed: true` from the ride; Actions failed the SAME gate twice
      (`HTTP 000000`, 4 assertions). Not a missing capability — the claim carries
      `repos[circles].fixer.docker: true` (flipped FOR #19) and the pod really is kata +
      native-sidecar `dind` + `DOCKER_HOST`, so the worker CAN run kind. The two environments simply
      differ (kata microVM dind vs the ARC runner). The re-run lever now EXISTS (FU-148 archived
      2026-10-03: environmental reds retry once via `actions:write`); the in-pod re-run and the
      which-environment-is-right reveal remain. **Operator direction
      2026-08-07:** give each stack coordinator both levers, and make the lever REVEAL which
      environment is telling the truth. Relates FU-148, FU-072 (kata networking), ADR-097.
- [ ] **FU-130** — **CI-gate WAN fetches: the three fixes merged 2026-08-05; the soak FAILED 2026-10-24.** helm-unittest
      from devbox (`kubernetes-helmPlugins.helm-unittest`) instead of a 23 MB release pull — circles#15 + sleep-tracking#115;
      agent-runtime#30 switches the ride's nix `extra-substituters` → `substituters`; `stack-lint` CACHE-01 probes what the
      LAUNCHER probes + `new-stack` step E2. **Soak:** 7 d of Hubble DNS: ride namespaces still resolve `cache.nixos.org`
      + `release-assets.githubusercontent.com` (lookup ≠ fetch). **Next:** one ride's `nix show-config substituters` +
      those names' egress verdict; find the caller. Residues: `tofu validate` (`dependency-upgrades.md`); ARC
      stale-warm-store — [incident 2026-08-11](incidents/2026-08-11-wk-metal-02-default-route-loss.md).
- [ ] **FU-044** — **Roll-FORWARD on a broken deploy — the remaining LLM half: POINTER.** Deterministic rollback
      LIVE (argocd-notifications → `/deploy-degraded` → `deploy-revert`); first hop dead 07-27→10-04 (#2217, belt
      `ArgoCDNotificationDeliveryFailing`); trigger now needs a Degraded caused by THIS deploy (#2539, fail-closed);
      multi-source `oncePer` fixed (#2538); parse belt `ArgoCDNotificationTriggerStalled` (#2541). Design, rulings,
      history: [`docs/agents/iac-lane.md`](agents/iac-lane.md) §"ArgoCD health is NOT the post-deploy gate" +
      §"Auto-revert does NOT generalize". **Next:** dispatch a worker against the APP repo off ArgoCD health
      events, in-cluster; operator prereq: app CI hardened. Deep acceptance = FU-102. Relates FU-041, FU-090.

### Models, cost & routing


- [ ] **FU-180** — **Subscription budgets + fair-scheduling window shares (chainless
      cost-rethink directions 3–4).** Phantom caps are gone: #2545 (10-13) charges
      subscription rides $0 against `Budget:` (#278 had closed at $76/$60 phantom); real subscription budgets do not exist yet; the design —
      work-conserving per-stack window shares, budgets metering TOTAL cost across roles/rails —
      is [`chainless-redesign.md`](agents/chainless-redesign.md) §The cost rethink. Rescued
      2026-08-19: its build home was "a later wave of #420", which closed at the stint pilot.
      **Next:** the accounting half = the gateway's cost-ledger ⚑ gap (gateway specs README); the scheduler
      half is a design sitting before any Goal whose `Budget:` must be real. Relates FU-088.


- [ ] **FU-127** — **One model-id parser LANDED; the structured claim field is the rest.**
      `agents/model_id.py` is the single `{rail, harness, model}` implementation (overloaded
      prefixes incl. the cloaked `openrouter/<codename>` case); migrated callers =
      agent-session.sh, research-fanout.sh, `estimate_budget.normalize_model`; the proxy's
      unavoidable copy is drift-pinned by `devbox run model-id-test` (AST-extracted).
      **Next:** the structured `{rail,harness,model}` form in claims + `stacks.json` (string
      stays canonical; also where a future local-vLLM rail lands). The routed-RESPONSE carrier
      shipped as G-A child #776; the claim-field half rides the goal's checkpoint-minted claim
      reshape. **Gates ADR-139 step 3** (FU-270): `routing` joins as a field. Relates FU-095, ADR-096.
- [ ] **FU-269** — **The git credential broker leaves `openrouter-proxy` (ADR-139 step 1).**
      `/git-token` + `/loop-git-token` are stateless (read the minted `agent-git-<ns>` Secret,
      TokenReview, short cache) yet roll with every router change — oracle-fleet#679-r2 cloned at
      16:59:04Z mid-roll and died with an empty password (2026-09-21). **Next:** built as the gateway/
      launch island's git-broker leg (⚑ gap rows LAUNCH-POD-CRED and the gateway README's git broker), not a split of
      the old proxy; agent-runtime#144 (retry) stays. Relates ADR-087, FU-089.
- [ ] **FU-270** — **`agent-gateway` LIVE in parallel to the untouched old proxy (#2606): POINTER.** Contract + status:
      the island's README + specs (`gateway/`); history: TICK-LOG 10-15 → 10-24, #3105 #3108; codex legs: [the spike §Lighting the
      rail](spikes/codex-subscription-rail.md#lighting-the-rail--2026-10-19-fu-270). Live: the PLATFORM session pod rides
      `AGENT_GATEWAY=sessions` (#2788); codex rail lit 10-22, subscriptions on every role (ruled 10-23, #2845), codex MCP
      (#2844), harness-scoped strikes (#2880); the harness-follows-the-cell ruling is #2870 (queued). **Next (seat):** tier lists
      derive at every catalog refresh (#3309), no snapshot to re-cut; codex candidates from the account's eligible ids → #3145,
      the dead snapshot + stale deploy comments → #5648 (both queued 12-29, behind #5557); the weekly AA pull misses release-day
      models (terra, 10-26); read the first platform worker ride through `/sessions` and the first non-prober codex ride. **Operator-only:**
      #2867's strike-accounting + version-drift findings; the baseline forwarder's 4 forks; oracle prober
      codex child (#2904/#2905 live) waits on oracle-fleet#933 → arm oracle-iac#1141 (TICK-LOG 10-24).
- [ ] **FU-271** — **Gateway HA waits for a measured store (ADR-139, deferred).** In-process
      semaphores/breakers/in-flight/latches double every cap at 2 replicas, so HA needs a session
      store (Redis/Valkey-class — not a platform service today) + a durable one (CNPG or SQLite).
      **Next:** measure store ops per request × RTT from a wired-node pod per candidate, against the
      LLM budget (p50 6.4 s / p10 2.1 s, 2026-09-21); then pick, then 2 replicas. After FU-270.
      Sighting 2026-12-10: a policy sync (#4286) rolled the single Recreate replica — down
      20:17:11Z → 20:21:03Z; one in-flight reviewer (#4291) ended with no verdict and zero usage,
      re-dispatched by the backstop at 20:30Z. Every policy or image change costs this gap.
      **2026-12-14: BUILT by Goal #4465 / ADR-175** — 2 replicas on CNPG `agent-gateway-pg` since 15:20Z
      (RollingUpdate, zone spread, PDB; 2 pods + 2 pg instances Running, read 12-14). Verdict pending
      (operator, evidence on #4465); archive when ruled.
- [ ] **FU-272** — **Vendor status pages out of `github-exporter`.** 11 of its 13 collectors read
      GitHub; `collect_vendor_status` + `collect_anthropic_status` poll vendor status pages — scope
      creep under a source-named exporter (exporters are named by the system they read, ADR-139).
      **Next:** a small `vendor-status` exporter owning those two (same ConfigMap-script pattern),
      metric names unchanged so dashboards/alerts keep reading. Glossary: pending renames.
- [ ] **FU-126** — **Multi-model spec-writer fan-out: same mission → N researcher rides on N
      models → N un-armed `research/*` PRs → operator compares and cherry-picks.** Platform legs
      BUILT 2026-08-02: `agents/research-fanout.sh` + model-slug branch rules in both research
      recipes + oracle research.yaml. Process home: [`research-and-specs.md`](agents/research-and-specs.md).
      **Remaining:** first consumer run (idp-system specs: the `idp` stack is being bootstrapped
      since 2026-12-23, #5069; needs its claim live; the mission must package the private
      teststuff spec doctrine into specs/conventions.md; per-goal FQDNs via extraFQDNs). The nemotron
      run (`/workspace/idp-bootstrap`, commit 83904b9) is comparison material only. **The idp run =
      research run 2**: settles the doc's Unsettled register, is FU-162's acceptance. Relates FU-095, FU-090(c), ADR-104.

### Observability & evidence — alerts, transcripts, retro, the prober

- [ ] **FU-332** — **Nothing says what watches each LIVE service in `SERVICES.md`.** A 2026-12-16 pass could not map
      rows to detectors (many rows link no manifests; chart-values monitors are invisible), and the PyPI/npm/devbox-search
      caches had no metrics, alerts or dashboard at all — CI reds in a stack were the only detector. **Next:** a
      `Watched by` cell per LIVE row (alert group / probe / dashboard uid, or `unwatched: <why>`) + a docs-lint check
      that every LIVE row carries one; then the gap list is mechanical. Parked by the operator to the week of
      2026-12-21 (token budget); the caches' own detectors went to the PR lane separately on 2026-12-16.
- [ ] **FU-303** — **etcd `:2381` metrics listen in plain HTTP on every interface of the three CPs.** Scraped since
      2026-12-09 (#4253, #4257); the slow-fsync belt is BUILT (#4418, 2026-12-12: EtcdWalFsyncSlow +
      EtcdBackendCommitSlow, >1 % of a member's ops over 128 ms in 30 m, floor 100, `for: 30m`, dig; replay silent,
      positive control at 0.1 %/10 returns cp-01/cp-02; cp-01 runs 16–57 ms 1-hour p99, cp-02 tracks wk-04 disk load on
      nx-02). **Next:** the Talos ingress firewall for `:2381` (`cp_cluster_patch` in `tofu/talos.tf`; a Talos apply per
      CP, inside a window). In the same window `talosctl etcd defrag`, one CP at a time, leader last:
      `etcdDatabaseHighFragmentationRatio` repeats since 2026-12-24 (~140 of 285 MB in use, quota 2 GB: no pressure).

- [ ] **FU-228** — **`agent-transcripts` has no retention — 5Gi → 20Gi bought time, not a policy.**
      The bucket sat at 98 % (5.3 GB, 26.7k objects, ~1 GB/week of ride exhaust) the hour
      `GarageBucketQuotaNear` first ran (2026-09-10, #1577); the 2026-08-03 claim was "11× actual".
      A refused put is a lost transcript — the writer key is put-only, nothing retries — and the
      transcripts feed the retro (observability-and-retro.md §A1/B) and doc-heat (FU-164). Cap raised
      to 20Gi (#1579) ≈ 4 months at today's rate. **Next:** decide what to keep (per-issue tail? the
      retro's window? everything, and a bigger claim?) and implement it as an S3 lifecycle rule or a
      sync-job sweep — the design question belongs to `docs/agents/observability-and-retro.md`.
      Read 2026-11-23: 12.62 GB / 20 GiB (59 %), ~0.64 GB/wk → runway to ~early March (operator 11-21: keep 30 d, grow storage). 2026-12-25: 91 %, 1–1.5 GB/day → 40Gi (#5422), ~2 weeks; the 30-day retention is the next action. Sibling `allure-reports` (now 20Gi, 12 %) is oracle-iac's.
- [ ] **FU-187** — **Quiet-stall detection: a Running agent pod with a silent rail is invisible
      to every belt** (issue-272-r1, 2026-08-26: opencode slept ~3h on a black-holed proxy IP,
      0-byte run.log, until the 4h activeDeadline reap — which ALSO skips finalize: no strike,
      no label flip, the goal child re-entered the FU-143 ⛔ hold; both costs paid on #272 in
      one day). The storm watchdog matches run.log LINES so an empty log can't trip it;
      `AgentQueueStalled` is suppressed BY the running pod; phase metrics push only at finalize.
      **Next:** pick the cheap belt — a no-growth clause in agent-storm-watchdog (run.log
      unchanged Nm ⇒ the same kill path WITH strike bookkeeping, beating the reap), or the
      proxy-side signal (key silent Nm while its ride pod Runs); the SIGTERM-trap finalize on
      deadline is the agent-runtime half. Relates FU-072. Resight 10-28: opencode 2.x stdin hang, 2 rides ([incident](incidents/2026-10-28-opencode-2-stdin-hang.md)).

- [ ] **FU-188** — **Reviewer 404-loop / the combination table — POINTER.** Postmortem, belt audit, yaml-in-git
      ruling, legs: [`incidents/2026-08-26-reviewer-404-loop.md`](incidents/2026-08-26-reviewer-404-loop.md) §Residual
      work. Build = the dated role×harness×rail×model table in git; router filters on it, launcher derives from it.
      (b) router half SHIPPED (PR#1929); (d) failure half SHIPPED (`ArgoWorkflowsFailing`), verdict-throughput half
      open. Reviewer pin: on the gateway for the platform (#3116, policy rails + `harness: claude`), old-proxy path for other stacks; Goal #1769 closed superseded 2026-11-01. **Next:** the table IS the gateway's
      role policy (`roles.<role>.rails`, access.md); what remains is moving other stacks off the old proxy (FU-270; ruled 2026-12-21: every stack, oracle first — #4746).

- [ ] **FU-164** — **doc-heat — POINTER.** Doctrine, v0 (`devbox run doc-heat`), settle runs 1–3, serving plan:
      [`docs/spikes/doc-heat.md`](spikes/doc-heat.md). PROMOTED 08-30 (docs-cleanup input); post-S5 read 09-05
      (trims = homelab#1393). v1 cluster leg BUILT 2026-12-12 (#4417, spike §v1: of 381 living docs 118 read by
      neither) + the context-repos sweep. **Next:** an "injected" channel — recipes, lenses and the coordinator brief
      arrive in the prompt, so a Read-based count cannot see them. Relates FU-058.


- [ ] **FU-067** — **Hubble flow EXPORT → Alloy → Loki (denied-flows event drill-down) — only if
      the drop `destination` label proves insufficient.** Context (2026-07-12): the FU-020 ride's
      ~150 POLICY_DENIED drops were unclassifiable post-hoc (flow ring buffer rotates in minutes);
      fixed at the METRIC level (`drop:…destinationContext=dns|ip` + `dns:query` — Prometheus now
      names denied destinations and attempted lookups, panels on the `agent-issue` dashboard). If
      per-flow detail (pod/port/timing) is ever needed durably: Hubble's built-in
      `hubble.export` (static filter verdict=DROPPED → node file) tailed by the existing Alloy
      DaemonSet into Loki — ALL maintained components. Explicitly REJECTED: the `hubble-otel`
      OTLP adapter (blog-circulated pattern) — the project is archived/unmaintained; Cilium has
      no supported native OTel emitter. Relates FU-020.
- [ ] **FU-102** — **Prober role (the contract probe): POINTER.** Brief + machinery checklist +
      build state: [`docs/agents/roles.md`](agents/roles.md) §"Role machinery checklists" →
      prober (report-only by construction). **LIVE** on platform (`probe-platform` */6) and oracle (`probe-oracle`).
      2026-12-21: rides the responder's rails (#4748, no OpenRouter); the brief reads each metric's emitter first
      (#4754); interim reader = the seat's `/probe-read`, scored in [`spikes/probe-read.md`](spikes/probe-read.md) (Read 0:
      1 of 4 actionable, 0 of 4 causes right; two merged fixes came from verify + intake). **Next:** Read 1 over the
      fixed brief's cron reports (watermark `20261221T064350Z`); re-measure the max-turns deaths on the new tier.

- [ ] **FU-230** — **The responder cannot see seat-driven change: POINTER.** (a) silences PR#1601, (b) declared
      windows PR#1750, ownership by SILENCE #2418 (10-09). Mechanism: [`agents/roles.md`](agents/roles.md) §responder;
      evidence: [`spikes/responder-week-audit.md`](spikes/responder-week-audit.md) §2026-10-09 gap 1. **Proven 10-13**
      (window seat-1791909319-922): `KubePodNotReady` grace 16:59Z → claimed 17:00Z → respond 17:13Z, no session;
      post-`up` pod silence ran 10-10 (wk-04). The grace's exit 1 reads as a hard-failed pod in `maint check`.
      **Next:** a real window's named-but-UNCLAIMED alert triaged with the window in the brief.
- [ ] **FU-231** — **Findings to the bucket, issues only for actionable verdicts: POINTER**
      (operator direction 2026-09-11). Producer half shipped PR#1749 — a typed
      `finding.json` (`responder-finding/v1`) beside every transcript, the no-issue triage
      included. ⚠ **The SWITCH stays OFF and cannot be flipped as sketched:** report-only issues
      are DECIDED-ONCE's anchor (#1733), and moving that anchor into the bucket needs a pod read
      the write-only transcripts key will never grant. (a) the CONSUMER is DONE: island intake reads
      report-only `finding.json` as `kind: responder` (FU-320, `intake-select.sh`). **Next:** (b) only — re-read the
      switch against an anchor that does not need an open issue. Evidence + the MCP exclusion:
      [`../spikes/responder-week-audit.md`](spikes/responder-week-audit.md) §Design read.

### Roles & platform capabilities — new lanes, sandboxes, context delivery

- [ ] **FU-216** — **Rides' test IO rides virtiofs onto the shared laptop disk — try a memory-backed
      `/tmp`.** The 2026-09-05 specimen (oracle-fleet#370 r2): 24 of 30 min were `devbox run ci`,
      pytest 641 s in-pod vs 381–430 s on ARC, node IO pressure-stall 82–91 % the whole ride — a
      Longhorn neighbour on the same partition; the pod has NO volume for `/work`/`/tmp`, both are
      rootfs over virtiofs. Findings + envelope math + kata-ci-gate precedent (3 Gi tmpfs guest-OOMed):
      [`spikes/ride-latency-breakdown.md`](spikes/ride-latency-breakdown.md) §Second specimen.
      **Next:** one measurement ride on `wk-metal-04` with `emptyDir: {medium: Memory}` at `/tmp`
      (+ `TMPDIR`) and `du -sh /tmp /work/repo/.venv` at exit → that number sets `sizeLimit`; then
      the launcher flag. Operator: pick up on a slow day, AFTER oracle's own ci/e2e big wins.
- [ ] **FU-217** — **Goose's 600 s shell-tool timeout is shorter than oracle-fleet's suite — rides
      re-run or die on it.** #370 r1 looped 300→600→500 s and died exit 255 (no transcript, no
      strike); r2 lost a full 600 s run, then wrapped the second in a 900 s poll. Not a named strike
      class (model-routing.md's `timeout` is the provider one). Evidence: the same spike section.
      **Next:** either raise the worker recipe's tool timeout above the measured suite (or make it
      per-project), or teach the recipe scoped pytest (touched paths / `-x -q`) — decide once
      oracle's suite is optimised, since that may shrink under 600 s on its own. Second half
      (oracle handoff 2026-09-03, #355 r5): a round that dies on its OWN tool timeout is a
      "gate not observed" outcome — the ride stats/verdict must distinguish it from "gate
      observed red" so it never counts as a fix round or feeds a ci-red hypothesis. Relates FU-216.

- [ ] **FU-106** — **Build out the -iac lane: POINTER.** Role, doctrine, lane taxonomy, the
      IAC-G01..G10 gap register with per-gap status, assurance layers and the sentinel
      (G01 ENFORCEMENT FLIP live since 2026-08-18 — §L0b has the full state):
      [`docs/agents/iac-lane.md`](agents/iac-lane.md) (+ `iac-lane-fsm.yaml`, lint-checked).
      **Next:** the G06 advisory lens. (Flip soak ANSWERED 2026-10-03: real `iac-sentinel` reds gated
      #1945/#2177/#2190 and cleared on fix.) Relates FU-087/FU-093, FU-176, ADR-084, ADR-076.
- [ ] **FU-177** — **Make conflicting IP assignment impossible (operator ask, 2026-08-18).**
      Host IPs live in FOUR uncoordinated homes — `opnsense/dnsmasq-dhcp.py` (reservations),
      `machines/machines.yaml` (cluster hosts), `tofu/variables.tf` var.nodes (VM statics),
      `SERVICES.md` (VIPs) — and nothing checks cross-file uniqueness: the U6LiteBasement
      reservation sat on wk-03's static .63 until it caused a day of readiness flapping
      (#553; docs/ip-plan.md governs RANGES, not addresses). Next: rung 1 = a `devbox run
      ip-lint` that parses all four sources and fails CI on any duplicate address (cheap,
      catches the whole class); rung 2 (the real fix, decide after rung 1) = machines.yaml
      or a sibling becomes the ONE address book that dnsmasq-dhcp.py + tofu consume, per the
      machines.yaml generator pattern. Relates ADR-088, FU-049.
- [ ] **FU-019** — Migrate the worker plain `Pod` → agent-sandbox `Sandbox` CR (ADR-078).
      `agents/agent-session.sh`.

- [ ] **FU-094** — **Tiered spec gate — PROPOSAL ONLY (operator 2026-07-24: "will consider
      once I have more data and cleaned up the specs").** Write-up:
      `docs/agents/spec-gate-tiering.md`. Kernel: meta-9 measured 16 codeowner spec gates/72h
      with 0 rejections — the gate's value migrated to issue-time ⚖ pre-decision; ~half the
      gates were mechanical diffs (marker flips, event-list syncs, provenance notes). Do NOT
      implement before the operator re-opens this.
- [ ] **FU-059** — **W1 DECIDED + built (2026-07-10, ADR-086): coordinator commits ⚑ spec gap-flags
      to open agent PR branches during merge-forward arbitration (record-in-git; issues = work
      pointers only). Remaining scope = W2+ (direct fixes/seeds), still needs design.** Original:
      **Coordinator write tiers (W1/W2) — needs its own ADR first.** Today the coordinator's
      stack-repo clones (`/work/<repo>`, the per-stack context — platform-and-stacks.md) are **read-only reference**: its
      only writes are labels/comments/merge-state via `gh`. A future tier could let the coordinator write
      *directly* to a stack repo (open a PR from the clone, push a trivial fix, seed a spec) instead of always
      dispatching a worker — but that blurs the coordinator(orchestrator) vs worker(builder) split and touches
      budget/credential/review-gate assumptions, so it must be designed in an ADR before any code. Relates
      the `AgentStack` claim (would carry the tier as policy — platform-and-stacks.md) and the merge-path reflexes.

- [ ] **FU-093** — **Storage-tier ledger + metering: POINTER.** Rule, history, meters, status:
      [`docs/storage-ledger.md`](storage-ledger.md); live numbers: `live/storage.md` + `live/disks.md` (ADR-171).
      Shipped: Longhorn + Garage metering, pve fstrim, thin-pool meter, weekly `filesystem-trim` (#3045), per-disk
      scheduled bytes/tags/replica joins (#4159), demand rows (#4194), physical disks (#4195). **Next:** (b) metal
      fstrim for the image store; read nx-01 `nvme1n1` `NodeDiskIOSaturation` after the trim; (c) hg5d holds 10 std
      replicas past its caps (−19.1 GiB): detector first — alert on `storage:disk_headroom_at_caps_bytes < 0` for std —
      then move 1–2 replicas → hp-01 intel7600p (window). Relates ADR-089, ADR-114, FU-211, homelab#934.
- [ ] **FU-049** — **Platform services published as XRDs supersede `SERVICES.md` as the source of truth.**
      Provisionable capabilities (S3/Postgres/…) become typed Crossplane XRDs; discovery is a cluster query
      (`kubectl get xrd`) and the human catalog is *generated* from them rather than hand-curated. Open:
      build-time discovery for an app repo with no cluster creds may still want a generated static catalog.
      **Inherited from FU-107 (2026-07-27), same generation class:** agentstack.md's "what a claim
      renders" table generated from the XRD/Composition, and the stacks-state table from
      `kubectl get agentstacks` (plus `agents/stacks.json` itself — the original mirror problem).
      Design: [`docs/agents/platform-and-stacks.md`](agents/platform-and-stacks.md) §2, ADR-085. Relates
      [[service-discovery]], ADR-076 (app-owned resources via Crossplane).

- [ ] **FU-227** — **Two silent-failure shapes the workflow belts cannot see — POINTER.**
      [`incidents/2026-09-05-updater-node-cap-responder-dead-triage.md`](incidents/2026-09-05-updater-node-cap-responder-dead-triage.md)
      §Residuals; belt home FU-188 (d). **Next:** (b) a triage session dying inside a Succeeded workflow (156 in 7 d;
      the prober's max-turns deaths and the 12-21 oracle janitor's Go-400 Error pod, cause #4765, are the same shape) — push `responder_triage_sessions_failed` from
      `responder-budget.sh`, alert ≥3/24 h (no rule yet, 10-14). (a) PARTIAL: `AgentLoopWorkflowsFailing` (PR#1515)
      per namespace; per-TEMPLATE rate is the residue (no template label — a Workflow-CR read or the exporter).
- [ ] **FU-256** — **Worker rides share a namespace with the stack's prod workloads; should they
      move into `<stack>-agents`?** FU-080 moved only the LOOP there; a fixer ride still runs in
      the repo namespace (`NS="$PROJECT"`, `agents/agent-session.sh`), beside the database and
      the writer-key Secret, separated by zero RBAC + the worker CNP. Operator raised it
      2026-09-20 ("so any rules apply equally") and deferred it: a bigger rollout than oracle's
      data-access need, which `fixer.egress.ownServices` answers in either topology. Everything
      keyed on ns==repo moves with it (git-token scoping, TokenReview identity, per-repo egress
      profile, scratch quota, `agent-read-app` bindings, tenancy labels). **Next:** a
      `/design-agents` pass that inventories those surfaces and rules go/no-go — ADR-shaped.
      Relates FU-080 (archived), FU-068 (archived), ADR-093.
- [ ] **FU-257** — **The loop-ns `agent-loop-egress` CNP is monitor-only with no owner for its
      enforce flip, and it is NOT clean.** Hard-coded `enableDefaultDeny.egress: false` (Goal
      #1162 closed 2026-09-14 excluding the flip). 7-day DNS read (`hubble_dns_queries_total`, 2026-09-20) — would-drop from `*-agents`:
      `agent-loop-eventsource-svc.agent-coordinator` (the `/coordinate` doorbell — oracle,
      platform), `mcp.minutark.ee` (oracle-agents ~1k; a worker `extraFQDNs` entry the loop CNP
      never receives), `cafe.github.com` (all four, unclassified — no worker ns queries it).
      DNS-only: IP-direct flows unseen. ⚠ 2026-10-17: the selector MISSES the reviewer — a plain
      `app=agent-reviewer` pod (`reviewer-session.sh --loop-ns`), no workflow label (oracle-iac#1122).
      **Next:** select the reviewer pod too; add the doorbell leg; decide `extraFQDNs` loop-side; classify
      `cafe.github.com`; per-stack enforce dial; re-harvest, flip oracle first. Relates FU-020, #1056.
- [ ] **FU-258** — **Cilium drops the `kubernetes` Service backend on an apiserver restart — POINTER.** Evidence +
      settling experiment: [`docs/spikes/cilium-apiserver-restart-backend-loss.md`](spikes/cilium-apiserver-restart-backend-loss.md).
      Guard: `cp-upgrade` gates the backend (`devbox run maint cilium-check`); every OTHER apiserver restart is
      unguarded — run it by hand. **Next:** not reproduced at agent level on 1.20.4 with 3 CPs (11-19 FU-315 window:
      cilium 13/13; 11-21 cp-02) — but that probe cannot see one of three backends dropped. Owed: spike step 1's
      `cilium-dbg service list` / `bpf lb list` on 3 nodes at the next deliberate apiserver restart (the FU-315
      refill window); no repro → step 3, close. Relates FU-246, FU-253.
- [ ] **FU-319** — **Class-6 substrate (Talos, Kubernetes, Cilium): patches automatic, minors as `major` PRs in attended windows.**
      Operator 2026-12-27: Renovate proposes, the box applies, weekend slot once or twice a month; a substrate minor is a major
      (ADR-166 amended: 7-day floor). `MgmtSubstrateBehind` fires once a minor has been adoptable for 7 d — past the floor and its first window (docs/management-box.md §MB2).
      Done: Cilium 1.20.4 (2026-10-31). Talos v1.14.8 (#5571, box-run rollout 2026-12-26 23:15Z → 12-27 09:35Z, 14/14; nx-01 needed a cold power cycle — TICK-LOG). Built, not landed: Renovate
      lane #5578, the box Helm row for Cilium patches #5575 (`mode: shadow`), the Kubernetes recipe #5572, 1.36.8 DRAFT #5579.
      **Kubernetes 1.37 = #3056 DRAFT (v1.37.4), on HOLD** for kubernetes#145006 (1.37 apiserver memory regression) against our
      apiservers at ~5 GiB of a 5000 MiB limit — operator: wait for the revert, add headroom, or accept. "Wait for Cilium 1.21"
      is dropped (research 12-27: no 1.37-specific incompatibility; the ecosystem ships the pair).
      **Next:** 1.36.8 attended (proves the recipe) → a box verb for `upgrade-k8s`; Cilium 1.20.6 attended as the row's first run;
      Talos 1.15.x mid-January; the pre-pull pool gate reads BOTH hypervisors' pools and held the rollout. Slot: management-box.md §MB6 (ADR-180) — build orders 1–3 built (#5592 the classifier's comment line, #5593 the policy block + calendar + Renovate-cron lint, #5596 the shadow status + hold ledger + metrics + alerts; nothing held), next is order 4. Before the next Talos bump: catch a major hidden in it (kata 4 in #5571 → #5611) — [gap register G18](dependency-upgrades.md#gap-register--open-rows). Relates FU-258, FU-328, #1988.

- [ ] **FU-334** — **The specs reviewer cannot review a pull request larger than one session's read.** It posts
      `PARTIAL READ` and holds the pull request (first: #4987, 21 rules; second: #5319, 57 lines, 14 rules → pack trim filed as #5329). Operator 2026-12-23: a requirement, for a
      later session. Trial by hand worked: [`spikes/specs-review-split.md`](spikes/specs-review-split.md). **Next:** trim
      the pack (changed worlds listed, not printed; unchanged rules named only), re-read #4987 in one session on the
      live model, then build the split in `agents/specs-reviewer-session.sh` if that is not enough.
- [ ] **FU-336** — **The responder's and the deep dig's instructions and their real access do not match.** Found
      reading the code for the rescuer spike (`docs/spikes/rescuer.md`, PR #5595; 2026-12-27). The generated list
      (`agents/kube-reads.sh`) prints the WRITE grants too since #5598, so each brief now carries them: the responder
      — create/patch on every ConfigMap in `agent-coordinator` (the declared-window record and the upgrade leases live
      there), `pods/exec` in `kube-system`, `workflows` create in `oracle-fleet` (ADR-165); the deep dig, as the
      `agent-coordinator` ServiceAccount — cluster-wide pods create/delete, `pods/exec`, ConfigMaps
      create/delete/patch, openrouterkeys writes. The briefs' rules still say ledger only, hubble only, no kubectl
      mutations; the git token writes to every agent repo. Operator, 2026-12-27: "make the instructions and actual
      access match". **Next:** per grant, narrow the RBAC to the brief (`resourceNames`, an own ServiceAccount for the
      dig) or keep it and say why — each is a ruling on a loop component, read against its owning slice.

## Hardware & nodes

- [ ] **FU-328** — **nx-02's VM disk wears out (~100–140 d to 80 % at 180–250 GB/day, 55 % on 12-10).** Used Micron
      2200 256 GB (`nvme-thin`); belt `DiskWearRateHigh` (#4171). Writers: [ledger §2026-12-10](storage-ledger.md#2026-12-10--what-writes-the-worker-vm-disks-fu-328)
      + [§2026-12-14](storage-ledger.md#2026-12-14--nx-02-nvme1-by-device-and-writer-fu-328) (by device: wk-04 227 of 273
      GB/day). (1) LIVE 12-13: #4461/#4462/#4463 tmpfs scratch (per pod ~241 → ~168 MB; no node-level drop). **Next:**
      `var-run-argo` on tmpfs on all 21 Argo manifest files LIVE 12-14 19:42Z (#4546/#4547, lint + replay guard; #4204
      closed) — re-read 12-22: nvme1 ~131 GB/day (was ~273), wk-04 sda ~78 (was ~227). Operator 12-14: NO disk change before the writers are cut. Then: oracle-fleet
      scratch (stack issue); placement off wk-04 only if still needed; image-GC leg (~7–25 GB/day, `imageMinimumGCAge`
      is 2m live); one pin file DONE (#4298/#4299); `ImagePinDrift` fires since 12-13 on arc-runner 2026.10.7 in oracle-iac `infra/workflow-*.yaml` (outbound notice); replacement ≥ ~1 TB / ≥ ~1.3 PB
      rated — hardware repo R2 (operator's buy). Not nx-01's 7600p: it stays there as the scratch disk (12-25).
      `dig-explained: DiskWearRateHigh` — tracked on nx-02's VM disk (here) and nx-01's BC711 (FU-335) only; this holds every node's firing until a re-test.
- [ ] **FU-335** — **nx-01's system disk (BC711 256 GB) wears out in ~160 days at the current write rate.**
      2.1 TB in the 24 h to 2026-12-25 20:00Z (0.1–0.4 TB/day before ~12-21); `live/disks.md` puts it at 100 % in
      163 d, under the 180 d target. Per day: arc-runners ~1,010 GB, ride `agent` containers ~420 GB, ~1,700 GB
      attributed to no container (image unpack and kata overhead are guesses). Deferred: moving work dirs onto
      scratch volumes spreads the wear and does not lower it. **Next:** attribute the unattributed writes on
      `nvme1n1`; then pick memory-backed runner work dirs, a scratch-class volume, or a bigger drive. Latency
      half: [`ephemeral-trim-cadence`](spikes/ephemeral-trim-cadence.md) + FU-093; nx-02's twin is FU-328.
- [ ] **FU-329** — **longhorn-csi-plugin on wk-04 throttles on `coordinator-transcripts` mount churn.**
      `CPUThrottlingHigh` (limit 300m) daily ~06Z: 159 NodeStageVolume in 3 h for ONE RWX PVC that every
      per-namespace coordinator/janitor/crashnet pod mounts. Deferred: a design pick. **Next:** cheap leg = the
      CSI plugin CPU limit in the Longhorn values (window); class leg = stop mounting a shared PVC per pod
      (upload transcripts to the bucket directly).
- [ ] **FU-322** — **Prometheus holds ~18 days, not 30.** The 45 GB `retentionSize` wins over `retention: 31d`
      (SERVICES.md). The operator wants 30 days of data everywhere (2026-11-21, nx-02 incident: the 10-09
      drill's counters were already gone when the take-back outage needed them). Deferred: "a bigger problem
      for another day". 2026-12-06 live (`live/storage.md` STOR rows, #4194): holds 14.7 d; 30 d needs 90.4 GiB vs the 55 GiB
      PVC (+35.4) at r=2 on std — hp-01 `hg5d` binds (headroom-at-caps −19.1 → −54.6 GiB), m70s `nvme` +0.4.
      GROWN 2026-12-08 (#4217, closes #4034): PVC 100Gi, `retentionSize` 85 GB, hp-01 replica on intel7600p; the
      operator patched the PVC by hand (the operator does not expand it — docs/patterns/observability.md). Draft
      #4151 closed. Read 12-09: `storage:prometheus_days_held` 12.7, PVC 100Gi. **Next:** archive when it reads
      ≥ 30 (≈ 2026-12-26, ~1 day per day).

- [ ] **FU-289** — **nx-02 swaps CI memory despite free host RAM; NUMA/VFIO placement. POINTER.**
      [Diagnosis, counters, placement, detectors, boot-disk move, the DIMM window](spikes/nx-02-numa-placement.md).
      Done: detectors (#2040/#2042), wk-04 `numa_pin`, SA400 boot disk, ci-runner-02 unparked (#2048); DIMM
      window closed 2026-10-09 13:47Z (nx-02 125 GiB, nx-01 64 GB mixed parts). Soak PASSED: `PveNumaNodeMemoryLow`/
      `PveHostSwapUsed` silent 10-09→10-24. **Next (operator):** the VM memory re-plan
      (wk-04/cp-02/ci-runner-02; cp-02's apiserver now runs 5000MiB, #2807). Relates FU-266, FU-280.
- [ ] **FU-285** — **Pulling a Longhorn disk silently CO-LOCATES both replicas, and
      `replica-replenishment-wait-interval` does NOT prevent it.** 2026-09-23 wk-metal-04 swap: all four
      `bulk` cache volumes rebuilt onto `wk-metal-01` with BOTH copies on one disk, despite the interval
      raised 600 → 28800 s. **Found 2026-10-03 (Longhorn v1.12.0 source):** co-location is governed by
      `replica-disk-soft-anti-affinity` + `replica-soft-anti-affinity` (both `true` live; per-StorageClass
      override exists); the wait applies only while a failed replica is "potentially reusable" (FailedAt,
      NodeID+DiskID set, retries < max, not EvictionRequested). **Next:** name which condition a pulled
      disk fails, then name it in [`runbook.md`](runbook.md) §Single worker maintenance (the knob is
      named there since 2026-10-03). Relates FU-093, ADR-089.
- [ ] **FU-284** — **Disk health is metered fleet-wide; one gap remains: POINTER.** `smartctl_exporter`
      on every Talos node + a textfile twin on pve/nx-02, nine growth-based belts (BUILT 2026-09-23).
      Mechanism + evidence: [`storage-ledger.md`](storage-ledger.md) §Build (Disk HEALTH metering). Leg (a) DONE
      2026-12-12 (#4426): counters ≥ 2^53 are excluded from the growth belts and surfaced as
      `disk:health_counter_unrepresentable` (`live/disks.md` DISK-HEALTH-SIGHTED; only nx-01 nvme1 today).
      **Next:** (b) decide whether NVMe lane width wants a standing metric beyond the fit-time `LnkSta`
      check in [`runbook.md`](runbook.md) §Reading a fleet disk's identity and health. Relates FU-222, FU-093.
- [ ] **FU-288** — **Maintenance verbs lack a usable BMC path** (BMC boxes from `machines.yaml` `remote_power`).
      Half landed 2026-10-09: `host-maintenance up nx-02` powers on via ipmitool keyed to wallet entry
      `nx-02-bmc-password` (#2401) — the entry does not exist, so the 10-09 window hand-typed it again. Resight 2026-12-27:
      nx-01 hung in maintenance mode mid-rollout and the seat could not power-cycle it (no `nx-01-bmc-password` either).
      `node-maintenance.sh` (nx-01) has no BMC path; CPs have no `down` verb (GAPS `maintenance-window-G2`).
      Design: [`management-box.md`](management-box.md) §MB4 item 7. **Next:** wallet entries for both
      BMCs (operator; rotation rides the management-segment move), then `--bmc` in node-maintenance
      `up`/`down` keyed off `remote_power`, plus the `cp-down`/`cp-up` pair. Relates FU-284.
- [ ] **FU-287** — **Every Alloy restart re-counts the kernel-oops lines still in the kmsg-reader's
      container log, so `KernelOopsCaptured` re-fires on old faults** (measured 2026-09-23; positions on an
      `emptyDir`; `sum by (node)` transiently doubles). Option (a) BUILT 2026-12-12 on branch
      `fix/fu287-oops-restart-refire` (pushed, no PR): positions on a hostPath `/var/lib/alloy` + busybox chown init,
      the rule sums per-series new lines (removes the doubling), promtool cases 5/6. Rule-only (b) rejected (no line
      timestamp in the metric). **Next:** operator ruling on the hostPath + root init (+5 component-check findings → a
      PolicyException in `policy/component/exceptions.yaml`, operator file); then the PR inside a window (rolls the
      alloy DaemonSet on 14 nodes; the first roll re-reads once more). Relates FU-247, FU-190.
- [ ] **FU-155** — **PSI-stall shared-fate kills RECUR on hardened nodes: POINTER.** Mechanism, evidence
      (incl. the 2026-09-16 FU-246 driver, the 2026-09-28 wk-03 thrash with no kill) and the ⚖ recommendation:
      [`spikes/talos-psi-thresholds.md`](spikes/talos-psi-thresholds.md) §5/§7 (symptom thread homelab#857).
      **Next:** the fleet is on 1.14.x, which carries both upstream fixes (Option A overtaken) — count Talos
      `OOMController` triggers fleet-wide over a 7-day Loki kmsg window: none/rare → archive as accepted; recurring →
      spike §5 options D/E. Relates FU-139/FU-112, ADR-044.
- [ ] **FU-249** — **The ADR-148 lanes (`now` responder + grouped deep dig) are LIVE since 2026-10-04 (PR#2212); the
      old per-blip lane is gone: POINTER.** Steps (1)–(4) done (labels PR#2193; subject residuals, `now` routing,
      filter deleted, deep dig PR#2212). Evidence + the 10-07→10-09 mapping (seven gaps, owners named):
      [`spikes/responder-week-audit.md`](spikes/responder-week-audit.md) §2026-10-09. **Next:** (a) LANDED #2415 (re-dig skip keyed on harvest-stamped
      members) — proof owed: a re-firing subject the dig skips. (b)+(c) reader LIVE: `/board-sweep` (#2416), first
      run 2026-10-14 set a `dig-explained:` marker (#2555); its lane anomalies are the next input (dig 10-10 "5
      findings, wrote 2"; no responder triage 10-11/10-14; dig TOOL_GAPs — TICK-LOG 2026-10-14). (d) `now`-lane grouping LANDED
      #2761 (10-20). (e) the lane's own dependency cone. (f) dig→worker: island findings → island intake (FU-320, 10-28;
      replay 10-05→10-28 = 1 dispatchable cause). (g) re-test LANDED #3546 and PROVEN 11-20 (`deep-dig-1795145400` re-tested two explained alerts: `explained`, records kept). oracle-fleet's 5 rules lack `triage` (stack lane). Relates FU-230, FU-231.
- [ ] **FU-247** — **Alert on a captured kernel oops.** The `page_table_check` oops sat unread in Loki
      for six days (2026-09-10). **Detector LANDED + PROVEN LIVE 2026-09-23** (#1948): an Alloy
      `stage.metrics` counter on the kmsg stream → `KernelOopsCaptured` per node, a sender-side metric
      (ADR-118; [`loki-tenancy.md`](loki-tenancy.md) §The belt could not stay in the ruler); synthetic
      `kernel BUG at` acceptance on wk-03. **2026-10-03:** both firings since (wk-04 10-01, nx-01 10-02) were
      memcg OOM-killer `Call Trace:` dumps, not oopses — RESOLVED 2026-10-10 (#2428: the marker is now
      `RIP: 0010:`, kmsg fixture in `prometheus-rules-lint`; OOMs stay `PodSigkilled`'s). **Next (install-time, the console half):** nx-01's BMC SOL is `ttyS1`, the metal image
      ships `console=tty0` only — add `console=ttyS1,115200` to the image-factory `extraKernelArgs`. Relates FU-155.
- [ ] **FU-235** — **Declared node state vs live: detected on every axis but one.** The box belt's
      `mgmt_node_drift{node,axis}` (#1828/#1831/#1859/#1861) covers reachable/version/schematic/
      registered/labels/taints/ephemeral_disk, alerting via `MgmtNodeMissing`/`LiveStateDrift`/
      `InstallDrift`; the reconciler (#1864) did its first live sync as the 1.14 rollout (#1879, 13/13,
      2026-09-22). Read 2026-09-24: all seven axes 0 on all 13 nodes, including the kata-label and nx-01
      taint drift this item was filed for. `kubernetes_node_taint` still cannot own `.spec.taints`
      (home = `machine.nodeTaints`): it is detected, not fixed. **Next:** the `install_disk` axis.
      [`management-box.md`](management-box.md) §MB2/§MB4. Relates FU-218, FU-072, FU-252.

- [ ] **FU-277** — **Talos ≥ v1.14 puts the DHCP search domain in every metal-node pod's resolv.conf.**
      v1.14.0 "applies DHCPv4 search domains": `teststuff.net` (dnsmasq) → pod search + ndots:5, so
      `x.ns.svc.cluster.local` tried `….teststuff.net` first → the CF `*.local` wildcard → 127.0.0.1.
      2026-09-22 ~12:50–13:50Z: Forgejo (moved wk-04→hp-01) + Alertmanager→responder dialled loopback.
      Mitigated at the router: Unbound NXDOMAIN for `local.teststuff.net` (opnsense-unbound
      `unbound_nxdomain_wildcards`). VMs are static — unaffected. **Next:** decide whether nodes drop
      the DHCP search (Talos ResolverConfig) so cluster lookups stop leaking to the router; and a
      detector — an in-cluster FQDN probe from a metal node (nothing named the cause; ~1 h down).
      [`cloudflare.md`](cloudflare.md) rollout gotcha 1.
- [ ] **FU-268** — **No detector for control planes whose `cluster:` config differs.** wk-metal-02 ran without the CP
      cluster patch for ~10 h (2026-09-21, [controlplane-ha.md §CP9](controlplane-ha.md)); live matched git, git
      differed per CP. Leg 2 BUILT (#4423, 2026-12-12): `KubeSystemWorkloadUndeclared` (6-name hand list; fixture
      rebuilds 09-21, replay 12-01→12-12 silent). A wholly missing patch now trips `TargetDown` via FU-303's per-CP
      targets; a PARTIAL divergence (apiServer env, admissionControl, cni) has no metric. **Next (leg 1):** the cheap
      half alone — a tofu `check {}` that every CP's rendered `cluster:` minus a declared per-node allow-list is
      identical (plan-time refusal); then a mgmt-probe `cluster_config` axis on `mgmt_node_drift` (declared hash as a
      tofu output vs live `talosctl get machineconfig`, a box rebuild). Relates FU-235, FU-243, #1845.
- [ ] **FU-262** — **`wk-metal-02` is a control plane wearing a worker's name.** One of the three
      CPs since 2026-09-21 (ADR-133), still `wk-` in `kubectl get nodes`, etcd membership, BGP peer
      lists and every dashboard. The convention is settled — [ADR-137](adr.md): CPs are `cp-NN`,
      workers keep ad-hoc names — so the target name is **`cp-03`**.
      **Why deferred:** the hostname is pinned at INSTALL (`HostnameConfig`, `metal.tf`, provider
      #296); changing it on a running node ghosts it, and the rename drops etcd to two members
      while it runs. It also touches machines.yaml, the dnsmasq reservation, `bgp_node_ips` and the
      generated tables. **Next:** do it with the box's NEXT reinstall for any other reason, never
      as its own outage. Relates FU-243.

- [ ] **FU-034** — Buy a network Zigbee coordinator (SLZB-06 class) — unblocks local radios
      (ADR-041, Open).

## One-time ops

- [ ] **FU-333** — **The argo-events chart is held below 2.4.29; nothing removes the hold.** `.github/renovate-global.json`
      `allowedVersions: "<2.4.29"` (#4707) after #4687: upstream argoproj/argo-events#4313 (TLS-status race; fix PR
      argoproj/argo-events#4314 unmerged) and the v1.9.12 store-key change that breaks consumer stores on a persistent
      3-replica bus (ours, `agents/coordinator/review-argo.yaml`). Class 1 of the dependency register reads incomplete
      (`proposer` gap, the `argo-events` override in `docs/dependency-classes.yaml`) while it stands. **Next:** when a
      released chart fixes both halves, or the operator takes it as an attended window (bus volumes backed up, one
      replica at a time): remove the rule AND the override in one change, then `dependency-coverage`; name this id in
      the rule's `description` meanwhile (`.github/` is operator-lane).
- [ ] **FU-157** — **Cloudflare platform tokens are USER tokens; migrate to ACCOUNT tokens
      opportunistically.** All of tofu/cloudflare-token mints `cloudflare_api_token` (tied to the
      operator's user). Account tokens (`cloudflare_account_token`) are org-owned, have a coarser
      catalog (single DNS perm — no DNS vs DNS-Settings split, operator observation 2026-08-09),
      and the provider's 5.13.0 policy-order fix covers THEM (api_token still needs our sort()
      workaround). Not urgent for a 1-person org: migrate per-token whenever one next needs a
      re-mint anyway, never as a big-bang (each migration = mint + store + consumer re-verify).
      Doctrine reminder while doing any of it: permission SEMANTICS come from the target
      endpoint's "accepted permissions" docs line, never the catalog name (`devbox run
      cloudflare-token-audit` renders minted reality readably). Relates FU-156.
- [ ] **FU-156** — **Credential-expiry BELT (re-scoped 2026-08-08, operator: dates-in-git is the
      wrong system).** Gauge `credential_expiry_timestamp_seconds` + `CredentialExpiringSoon` (<30d) /
      `CredentialExpiryImminent` (<7d), `triage: none` → HA; `CredentialExpiryProbeBlind` for a dead
      poller. Design: [`docs/secrets.md`](secrets.md) §Credential expiry is telemetry. **Cloudflare
      live-poll leg LIVE 2026-10-14 (PR #2559, verified: 5 series = the 5 expiring tokens, earliest 2027-01-01;
      probe_ok 1; rules loaded)** (`cloudflare-credential-expiry-probe`). **Next:** the declared-expiry half — `.p12`s (`openssl`), the ghcr classic PAT
      (`GHCR_MIRROR_PULL_EXPIRY`), GitHub PATs, the OpenCode Go key (FU-313) — emitting the same gauge under their own `provider`.
      Relates FU-150 (silent-expiry class), FU-039.
- [ ] **FU-036** — AWS cleanup: delete the orphaned Route53 hosted zone `ZCGRPARGVE3CW` (+ the
      leftover ACM/Sectigo certs its `_*` validation records imply). Needs admin SSO (the jail key
      is read-only). Recipe: `docs/cloudflare.md`. Optionally do it as the first `tofu/aws/` root
      (which would also adopt the audit user, `scripts/aws-bootstrap-audit-user.sh`).
