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

_Last updated: 2027-01-01 (fu-sweep). One date, the last sweep's; what a sweep did is its commit and
`agents/coordinator/TICK-LOG.md`._

## Secrets (the "secret cleanup" track)

- [ ] **FU-005** — Decide whether an Infisical break-glass second admin is worth codifying (one
      super admin today, signups disabled).
- [ ] **FU-330** — **A scoped jail's Forgejo bot can reach the shared registry push token through a workflow.**
      Found by the #4360 security review, 2026-12-11 (ADR-174). Ruled and LIVE 12-12/13 (#4404, #4432, #4434): push is scoped
      per path in the registry's nginx, and the four Forgejo sites and oracle-fleet hold their own user's token
      ([`secrets.md`](secrets.md) §"its declared repos"). **Next, in order:** drop the `releaser` fallback from the five
      publish scripts (the four sites' `scripts/publish.sh`, oracle-fleet `scripts/lib/registry-push-user.sh`); rotate
      `releaser` (four site CIs could read it until 12-12) and re-sync agent-runtime + agent-coordinator at once;
      `registry-auth-test` into `ci.yaml` (operator-direct); ADR-121 still names one push credential.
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
- [ ] **FU-318** — **Kargo install residuals + the platform-component kind gate (homelab#2798).** Prod install LIVE 2026-10-28
      (#2902). (a) Upstream: ask Kargo to make the management controller's startup cluster-wide Secret list (finalizer cleanup)
      optional — the last cluster-wide Secret read in the hardened install. (b) `tests/kind-kargo/` is on master, but its CI
      wiring `platform-kind-kargo.yaml` lives only on draft #2798 (conflicting, untouched since 10-21). **Next:** the
      operator's call on #2798; then file (a). Generalise the gate when a second component needs one (ROADMAP P1 / ADR-082).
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
      (1) `acme_account` `register()` POSTs `acmeclient/accounts/register` without the uuid → 404 (the controller wants
      `register/<uuid>`; unchanged in 26.7.11); prod hides it, the test-VM harness pre-registers (#2105). (2) os-frr 2.0 dropped
      the neighbour `multiprotocol` field, so the bgp role writes neighbours via `raw`; fixed in 26.7.11 (26.7-only, needs
      `httpx[http2]`). **Next:** (a) UNBLOCKED 2027-01-01 (Galaxy answers again; both nodes on os-frr 2.1_1): rebase
      `fix/oxlorg-opnsense-26-7-11` (pin, `httpx[http2]`, `raw` tasks dropped; untested), open the PR, read the box's test-VM
      verdict, converge attended; (b) the operator files (1) upstream — draft issue in TICK-LOG 2026-12-21, jail tokens cannot
      reach O-X-L.
- [ ] **FU-297** — **OPNsense test VM + rebuild drill + the CARP pair: POINTER.** Test VM, weekly drill, major trial:
      [`opnsense-test-vm.md`](opnsense-test-vm.md); pair history and the pf fix: [`router-move.md`](router-move.md); the box's
      firmware and converge legs, all `on`: [`management-box.md`](management-box.md). Read 2027-01-01: daily MASTER pass `current`
      on 26.7.11p3, converge MASTER step confirmed twice (12-29), PASS carry seen (3), no clone stall since the `no-sync` rules.
      **Next:** (1) read the first UNATTENDED MASTER update; (2) at every router firmware update check
      `gh api repos/opnsense/src/issues/327 --jq .state`; once the fix is in, **remove the temporary `no-sync` rules**
      (router-move.md, "The NAT states": empty `opnsense_nosync_rules`, the haproxy role's two by hand on both nodes);
      (3) first box-run major trial, on a 27.1 offer; (4) the drill refused on 12-27 (nx-02 pool 73 % ≥ 70 %): read the next run.
      Relates FU-013, FU-298.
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

- [ ] **FU-229** — **Nothing alerts on the Garage SLO; CI-hour write churn unattributed.** The ordering gate is met: garage-2
      left the X240 on 2026-12-09 (pve `intel0`, FU-137). Read 2027-01-01, 20 d since the move: availability garage-0/1/2
      99.96/99.98/99.95 % (objective ≥ 99.95 %), p99 read 0.26 s / list 0.70 s (objectives 2 s / 5 s); `GarageClusterFlapping`
      fired twice since 12-22. Nightly shape: the lifecycle worker (00:00Z) expires `allure-reports` objects.
      **Next:** (1) alerts on `garage:s3_latency_seconds:p99_5m` + the 30 d availability burn rate, replayed over the last 30 d
      first (single 5-min windows reach 100 s on PutObject/DeleteObject, so a bare threshold would flap); (2) attribute one
      CI-hour window by bucket (the #499 method). Link: FU-093, FU-137.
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

- [ ] **FU-192** — **Two residues of the ADR-118 tenancy flip** (2026-08-27, step 2). (a) Grafana's tenant list is a committed
      SNAPSHOT — Loki has no wildcard tenant — and it has drifted: on 2027-01-01, 31 of 68 live namespaces are missing from it
      (`kargo`, `registry`, `cert-manager`, `github-mirror`, `homelab-gateway`, the site namespaces …), so their logs are
      invisible in the all-namespace view. (b) The OTel rail writes under a static `monitoring` tenant. The per-tenant rate
      limit is answered (2026-09-24, stays). **Next:** (a) — generate the datasource's tenant list from the live namespaces.
      Detail + options: [`loki-tenancy.md`](loki-tenancy.md) §What tenancy costs the operator.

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

- [ ] **FU-072** — **The kata service-VIP workaround is REMOVED and SOAKED; dead config left: POINTER.** Both legs are
      proven: service VIPs (oracle 432-r1, 2026-09-04) and in-pod kind under kube-dns (oracle-fleet#1150 r3, 2026-11-29,
      e2e leg green in 844 s, #3831). History and revert: [`spikes/kata-service-vip.md`](spikes/kata-service-vip.md)
      §Removal and soak. **Next:** one PR drops the dead LAN-resolver DNS leg (`192.168.2.1/32`, `$docker` block of
      `argocd/resources/agentstack/composition.yaml`) and the `endpoints` read in `agentstack/rbac.yaml` (both roles) and
      `agents/coordinator/rbac.yaml`; check one docker ride after it, then archive. Relates FU-187.

- [ ] **FU-010** — Infisical↔CNPG uses `sslmode=disable` (node-pg rejects CNPG's self-signed
      cert). Fine pod-to-pod; revisit if Cilium transparent encryption lands.
- [ ] **FU-323** — **Prod Postgres frozen at 18.3; `imageName` is declared in git for no cluster.** CNPG's default image
      applies only to NEW clusters: `agent-gateway-pg` (December) came up on 18.7, while forgejo-pg, infisical-pg,
      grafana-pg and oracle-pg stay on 18.3 through every operator bump (now 1.31.0), so 18.6/18.7's CVE fixes never
      arrive. Nothing proposes a bump and ADR-166's prod side has nothing to read. Deferred: an `imageName` move restarts
      each cluster — an attended window (`pg-backup-now` first). **Next:** declare `imageName` in all five Cluster
      manifests (oracle-pg's is in oracle-iac) under a Renovate manager, then move the four to 18.7 in a window.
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
      include). **Next:** this root is still on 5.25.0 (Renovate is off here; `tofu/cloudflare` is on 5.30.0), so the
      re-test is a hand bump + a plan with `CF_INCLUDE_READ_ALL=1`; order normalized → drop the exclude. Alternative if it never does: hard-code the id list (rejected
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
      (operator, 2026-11-12):** Kargo rolls out in the oracle stack first. **Next:** wait for oracle-fleet#1227
      (a release refused by shadow verification has no return path; three refused in a row by 12-30, after 19 promotions);
      then the operator picks an option, one homelab image moves, and a week is measured.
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
      Box wiring DONE (`apply_vm_recreate` mode `on` 2026-11-14, #3372). Renovate tracks the pin since #5773 (2027-01-01; lane automerge).
      **Next:** read the first Renovate bump: the box recreates both runners and both come back online; then archive.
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
      inside the `teststuffstash` boundary). Read 2027-01-01 (27 d): core never below 2048 of 5000;
      GraphQL hit 58 on 12-23 and 0 on 12-30. **Next:** operator decision, accept or App tokens. Relates
      FU-290 (the App-installation sibling), FU-084.

- [ ] **FU-291** — **The reviewer finds in round N what already existed at round N-1's head.** 2026-09-27:
      homelab#2002/#2004 — each late finding = CI run + ride + fix round. MEASURED 2026-12-12
      ([`spikes/review-late-findings.md`](spikes/review-late-findings.md), `scripts/review-late-findings.py`, #4416):
      335 findings in 148 CR rounds N≥2 over 60 d — repeats 50 %, strict late 8 % of decided; a fix round costs a
      median 0.54 h (p75 3.7 h). **Next (reviewer changes = a loop component → stop-and-ask):** (1) a branch-wide
      `git grep -nF` "same-term sites" list per blocking finding (≈1.4–2.7 % of rounds); (2) the bigger lever — check
      round N-1's asks were closed before review N. Re-run the tool after either. Relates ADR-103, FU-046.


- [ ] **FU-169** — **Differential coverage as a REVIEW INPUT (operator design, 2026-08-13).**
      The reviewer can't see whether a PR improves or reduces coverage; the blanket per-repo
      % gate can't say WHICH new lines are uncovered. Target (the SonarQube shape): CI computes
      the branch-vs-master diff coverage and the review runs on a coverage-annotated diff, so
      every missed line needs a stated justification instead of a threshold nobody can argue
      with. Stack-repos-first (pytest-cov exists on sleep); homelab's bash/YAML CI mostly
      exempt. **Next:** pilot on ONE stack repo — diff-coverage step in CI + the annotation
      surfaced to the reviewer. Relates FU-095, ADR-103.
- [ ] **FU-182** — **The pushgateway grows without bound (no TTL on pushed groups).** 4427 groups (11-16) → 6010 (12-18) →
      **7694 (2027-01-01)**, ~120/day; 92 % are `agent_run_phase` + `agent_run`. 168 of 512 MiB (128Mi OOM-looped in 11-06).
      Pattern: [`docs/patterns/observability.md`](patterns/observability.md). **Next:** group hygiene — a cron that deletes
      terminal-ride groups older than the ledger's retention need. It must keep the rides of open Goals: the budget gate
      reads their cost from here. Relates observability §B1.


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

- [ ] **FU-320** — **Island intake: POINTER.** LIVE for the build islands, oracle and idp. Design + evidence:
      [`spikes/island-intake.md`](spikes/island-intake.md) (#2978); rules [`intake.md`](../islands/intake/rules/intake.md); contract
      [`CONTRACT.md`](../islands/intake/CONTRACT.md); not-started list [`island-ladder`](spikes/island-ladder/README.md) §Direction since the spike.
      **Next:** (1) price one whole delivery before any intake limit (meta-state pickup 12-21; five proposed rulings in
      TICK-LOG 12-21, second-jail entry); (2) the replay runner + the edit-PR leg (unbuilt). **Design owed (operator
      2026-12-25):** intake never holds small related items to build one Goal (24 h: coordinators $156 for $42 of worker rides).
      Settle: bot-filing → `agent/queued` ≈ 0 days, two weeks, rides ≤ 2 rounds. Relates FU-270, FU-249, ADR-155, ADR-163, ADR-176.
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

- [ ] **FU-197** — **manifest-lint fetches its built-in schemas from raw.githubusercontent.com on each CI run**, so a GitHub-raw
      error reds the required check (PR#1099, 2026-08-31). Cilium's CRDs are vendored
      ([`scripts/schemas/README.md`](../scripts/schemas/README.md)); `-schema-location default` is still the fallback.
      Measured 2027-01-01: 24 schemas, 4.1 MB. **Next:** vendor those 24 and drop `default`. Without it a built-in kind that is
      not vendored is SKIPPED, not failed, so the same change must fail on a skipped built-in kind. Re-vendor on a
      `K8S_VERSION` bump. Relates FU-144.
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


- [ ] **FU-270** — **The gateway serves every stack; the old `openrouter-proxy` is not retired yet: POINTER.** Contract + status:
      `gateway/` README + specs; codex legs: [the spike §Lighting the
      rail](spikes/codex-subscription-rail.md#lighting-the-rail--2026-10-19-fu-270). All five stacks ride `/sessions` (#4746); codex
      carries workers, reviewers, coordinators and oracle's prober. **Next:** the old proxy's last removal PR (#4822): its 7 quiet days
      ended 2027-01-01, only `POST /report` seen (`router_decisions_total` FALLS as 30-day rows expire, which `increase()` reads as
      growth) — tell the operator, then open it. #5482 (blocked) moves its budget view. The weekly AA pull misses release-day models (terra, 10-26).
      **Operator-only:** the baseline forwarder's 4 forks.
- [ ] **FU-271** — **Gateway HA: BUILT, verdict pending — POINTER.** Goal #4465 / ADR-175: 2 replicas on CNPG
      `agent-gateway-pg` since 2026-12-14. Four nodes hosting a gateway or database pod were drained 2026-12-27: no replica
      loss, no store outage, no 5xx. **Next (operator):** the verdict on #4465, then archive.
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
      since 2026-12-23, #5069; its claim is live since 12-23, #5072; the mission must package the private
      teststuff spec doctrine into specs/conventions.md; per-goal FQDNs via extraFQDNs). The nemotron
      run (`/workspace/idp-bootstrap`, commit 83904b9) is comparison material only. **The idp run =
      research run 2**: settles the doc's Unsettled register, is FU-162's acceptance. Relates FU-095, FU-090(c), ADR-104.

### Observability & evidence — alerts, transcripts, retro, the prober

- [ ] **FU-332** — **Nothing says what watches each LIVE service in `SERVICES.md`.** A 2026-12-16 pass could not map
      rows to detectors (many rows link no manifests; chart-values monitors are invisible). The per-ALERT half is a
      script since 12-22 (#4836): `devbox run -- python3 scripts/alert-dashboard-coverage.py` (2027-01-01: 206 of 513
      rules read no metric a dashboard shows), method + owners for the operator to rule in
      [`spikes/alert-dashboard-coverage.md`](spikes/alert-dashboard-coverage.md). **Next:** a `Watched by` cell per LIVE
      row (alert group / probe / dashboard uid, or `unwatched: <why>`) + a docs-lint check that every LIVE row has one.
- [ ] **FU-303** — **etcd `:2381` metrics listen in plain HTTP on every interface of the three CPs.** Scraped since
      2026-12-09 (#4253, #4257); slow-fsync and slow-commit alerts built (#4418). **Next:** the Talos ingress firewall
      for `:2381` (`cp_cluster_patch` in `tofu/talos.tf`; inside a window; the box applies control-plane config to all
      CPs in parallel, so all three apiservers can restart together, as on 2027-01-01). In the same window
      `talosctl etcd defrag`, one CP at a time, leader last: ~140 of ~335 MB in use, quota 2 GB, no pressure. The stock
      fragmentation alert is replaced by `EtcdDatabaseFragmentedNearQuota` (#5408).

- [ ] **FU-228** — **`agent-transcripts` has no retention.** A refused put is a lost transcript (the writer does not
      retry). Ruled 11-21: ~30 days live; 40Gi since 12-25 (#5422). 2027-01-01: 21.6 of 42.9 GB, +1.8 GB in 7 d (~80 d of
      room); 14.2 GB is older than 30 d. **Operator 2027-01-01: archive, not delete, on the backup Garage (nx-02).** Measured:
      a sample of 8 files compressed 14:1 (zstd -10), so ~1 GB now, ~7 GB a year; the pool there is 4 % full of 300 G. **Next:** a daily job: one
      `tar.zst` per day of transcripts, `sessions.db*` (the three files together) and `run.log` older than 30 d into a new
      bucket + key there; read the archive back against the listing, only then delete. It keeps live what other jobs read:
      `_ledger.jsonl`, `_retro/`, intake receipts, dig, probe and `finding.json` files. Design home:
      [`observability-and-retro.md`](agents/observability-and-retro.md) §A1.
- [ ] **FU-187** — **Quiet-stall detection: a Running agent pod with a silent rail is invisible to every alert**
      (issue-272-r1, 2026-08-26: ~3 h asleep on a black-holed proxy IP, empty run.log, until the 4 h deadline; resight
      10-28, two rides, [incident](incidents/2026-10-28-opencode-2-stdin-hang.md)). The storm watchdog matches run.log
      lines, so an empty log cannot trip it; `AgentQueueStalled` is suppressed by the running pod; the gateway reaps a
      session only when its pod is gone. The launch island classes the deadline kill as a `timeout` strike, so what is
      left is the lost hours. **Next:** a no-growth rule in agent-runtime's `agent-storm-watchdog` (run.log unchanged
      N min, same kill path), with N above the longest silent gate (the shell cap is 1 h); or a gateway signal: no
      request from a session for N min while its pod runs. Relates FU-072.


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
- [ ] **FU-102** — **Prober role (the contract probe): POINTER.** Brief, machinery, build state:
      [`docs/agents/roles.md`](agents/roles.md) §"Role machinery checklists" → prober (report-only by construction).
      **LIVE** on platform (`probe-platform` */6) and oracle (`probe-oracle`), on the responder's rails since 12-21
      (#4748). Runs without a report: 1 of 43 since 12-21 (24 of 26 in the week of 11-02). Interim reader = the seat's
      `/probe-read`, scored in [`spikes/probe-read.md`](spikes/probe-read.md); its rows in `finding-verdicts.jsonl` feed
      the Responder dashboard (#4873). **Next:** Read 1 over the fixed brief's reports (#4754; watermark
      `20261221T064350Z`); a machine reader only after ≥ 3 full reads beat the responder's rate.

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

- [ ] **FU-216** — **Rides' test IO goes over virtiofs to the node's system disk — try a memory-backed `/tmp`.**
      Specimen 2026-09-05 (oracle-fleet#370 r2, wk-metal-04): 24 of 30 min were `devbox run ci`, IO pressure-stall
      82–91 %. Findings: [`spikes/ride-latency-breakdown.md`](spikes/ride-latency-breakdown.md) §Second specimen. Docker
      rides run on nx-01 since, where the same writes wear the BC711 (FU-335). **Next:** one measurement ride on nx-01
      with `emptyDir: {medium: Memory}` at `/tmp` (+ `TMPDIR`) and `du -sh /tmp /work/repo/.venv` at exit → that sets
      `sizeLimit`; then a launch-island change (`islands/launch/specs/pod.md`). The memory counts against the ride's
      envelope (#5739). Operator: a slow day, after oracle's own ci wins.
- [ ] **FU-217** — **A round that dies on its own tool timeout is "gate not observed", and nothing says so.** Filed for
      goose's 600 s shell cap against oracle-fleet's longer suite (#370 r1/r2; evidence:
      [`spikes/ride-latency-breakdown.md`](spikes/ride-latency-breakdown.md)). The cap itself is dormant: worker rides run
      on claude, whose cap is 1 h (`BASH_MAX_TIMEOUT_MS`), and the bucket holds one goose session since 12-18.
      **Next:** (a) read codex's and opencode's shell caps against the longest pre-PR gate; (b) the ride outcome
      (`islands/launch/specs/outcome.md`) separates "gate not observed" from "gate observed red", so it never counts as
      a fix round or feeds a ci-red hypothesis (oracle handoff 2026-09-03, #355 r5). Relates FU-216.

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
- [ ] **FU-019** — Migrate the worker plain `Pod` → agent-sandbox `Sandbox` CR (ADR-078). The controller is not
      installed (no sandbox CRD, 2027-01-01). The pod is the launch island's now: `islands/launch/specs/pod.md`.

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
      **Next:** (c) hp-01 `sn530` (bulk) is 178 GiB over its volumes' caps since 12-23 (62.7 GiB free): `registry-data`
      and `mirror-ghcr-data` both have their replicas on it and on wk-metal-01, while wk-04 `sn530` is empty. Detector
      first: alert on `storage:disk_headroom_at_caps_bytes < 0` (no rule reads it); then move one ghcr replica to wk-04
      (window; check nx-02 is stable first). The old (c), hg5d, cleared (+29.8 GiB). (b) metal fstrim for the image
      store; nx-01 `nvme1n1` still saturated 12-25 → 12-27 with hourly trims, so its cause is the write rate (FU-335).
      Relates ADR-089, ADR-114, FU-211, homelab#934.
- [ ] **FU-049** — **Platform services published as XRDs supersede `SERVICES.md` as the source of truth.**
      Provisionable capabilities (S3/Postgres/…) become typed Crossplane XRDs; discovery is a cluster query
      (`kubectl get xrd`) and the human catalog is *generated* from them rather than hand-curated. Open:
      build-time discovery for an app repo with no cluster creds may still want a generated static catalog.
      **Inherited from FU-107 (2026-07-27), same generation class:** agentstack.md's "what a claim
      renders" table generated from the XRD/Composition, and the stacks-state table from
      `kubectl get agentstacks` (plus `agents/stacks.json` itself — the original mirror problem).
      Design: [`docs/agents/platform-and-stacks.md`](agents/platform-and-stacks.md) §2, ADR-085. Relates
      [[service-discovery]], ADR-076 (app-owned resources via Crossplane).

- [ ] **FU-227** — **Two silent-failure shapes the workflow alerts cannot see — POINTER.**
      [`incidents/2026-09-05-updater-node-cap-responder-dead-triage.md`](incidents/2026-09-05-updater-node-cap-responder-dead-triage.md)
      §Residuals. (b) A session dying inside a Succeeded workflow: counted hourly since 12-22 as
      `triage_runs{lane="now",result="failed"}` and `{lane="probe",result="no-report"}` (#4873); 1 failed responder
      session since 10-05, 1 probe run without a report since 12-21. **Next:** one alert on those two series (they are
      per-ISO-week gauges) + a promtool fixture. (a) PARTIAL: `AgentLoopWorkflowsFailing` (PR#1515) is per namespace; a
      per-template rate needs a Workflow-CR read or the exporter.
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
- [ ] **FU-257** — **The loop-ns `agent-loop-egress` CNP is monitor-only, and it is NOT clean.** Hard-coded
      `enableDefaultDeny.egress: false` (Goal #1162 excluded the flip). 7-day DNS read 2027-01-01, would drop from
      `*-agents`: the `/coordinate` doorbell `agent-loop-eventsource-svc.agent-coordinator` (platform, oracle, idp),
      `loki.loki` (platform), `mcp.minutark.ee` + `minutark.ee` (oracle; in the worker's `extraFQDNs`, which the loop CNP
      never receives), `cafe.github.com` (all five: the gh CLI's telemetry; rides set `DO_NOT_TRACK=1`, loop pods do
      not). DNS-only: IP-direct flows unseen. The selector misses the reviewer pod (no workflow label, oracle-iac#1122).
      **Next:** `DO_NOT_TRACK=1` in the loop pods; select the reviewer; add the doorbell and loki legs; decide
      `extraFQDNs` loop-side; a per-stack enforce dial; re-read, flip oracle first. Relates FU-020, #1056.
- [ ] **FU-319** — **Class-6 substrate (Talos, Kubernetes, Cilium): patches automatic, minors as `major` PRs in attended windows.**
      Operator 2026-12-27; ADR-180, design + build orders: [`management-box.md`](management-box.md) §MB6 (orders 1–3 built, `mode: shadow`).
      Live 2027-01-01: Talos v1.14.8 on 14/14, Cilium 1.20.4, Kubernetes v1.36.1. Merged: the Cilium patch row (#5575, shadow), the
      Kubernetes recipe (#5572), the rollout's Docker test (#5631). `MgmtSubstratePatchBehind` is pending for Kubernetes and Cilium.
      **Kubernetes 1.37 = #3056 DRAFT, on HOLD** for kubernetes#145006 (still open) against our apiservers at ~4.7 GiB of 5000 MiB;
      1.38.0 is out too (12-16). **Next:** attended, in a window (next 2027-01-02 22:00Z): Cilium 1.20.6 (the row's first run), then
      Kubernetes 1.36.8 (#5579, proves the recipe); then ask the operator how the patch alert should behave. Then build order 4, a box
      verb for `upgrade-k8s`, #5578 (conflicts with master; the operator arms it), Talos 1.15 mid-January with row (1) of
      [G18](dependency-upgrades.md#gap-register--open-rows) built first. Relates FU-258, FU-328, #1988.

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

- [ ] **FU-328** — **nx-02's VM disk (`nvme1`, Micron 2200 256 GB) reaches 80 % wear around the end of January 2027.** Read 2027-01-01:
      64 % used (55 % on 12-10), 461 GB/day over 7 d: wk-04 267, ci-runner-02 110 (~0–70 before 12-29; which job is not established).
      The December cuts (#4461–#4463, #4546/#4547) held until ~12-20 (112–217 GB/day); writes rose from 12-24. Writers:
      [ledger §2026-12-14](storage-ledger.md#2026-12-14--nx-02-nvme1-by-device-and-writer-fu-328) + [§2026-12-10](storage-ledger.md#2026-12-10--what-writes-the-worker-vm-disks-fu-328).
      Operator 12-14: no disk change before the writers are cut — to be re-ruled on these numbers. **Next:** (1) the operator's buy,
      ≥ ~1 TB / ≥ ~1.3 PB rated (hardware repo R2; not nx-01's 7600p, it is the scratch disk); (2) attribute ci-runner-02's writes and
      wk-04's unattributed part; (3) re-read wk-04 a week after #5758 (rides keep off it since 01-01). Leftovers: oracle-fleet scratch,
      `imageMinimumGCAge` 2m, arc-runner 2026.10.7 in oracle-iac (`ImagePinDrift`).
      `dig-explained: DiskWearRateHigh` — tracked on nx-02's VM disk (here) and nx-01's BC711 (FU-335) only; this holds every node's firing until a re-test.
- [ ] **FU-335** — **nx-01's system disk (SK hynix BC711 256 GB) takes ~1 TB of writes a day.** Read 2027-01-01: 16 % used, +1 point in 7 d,
      1,004 GB/day over 7 d (peak 4.5 TB on 12-24, 592 GB in the last 24 h); `disk:wear_days_to_full` 309 d (163 on 12-25). The device
      name moved at the 12-27 reboot: it is `nvme0` now, `nvme1` is the 7600p — go by serial CYA5N060310805K39. Last 24 h: 312 of 579 GB
      attributed to containers, 268 of it arc-runners. Deferred: moving work dirs onto scratch volumes spreads the wear and does not
      lower it. **Next:** attribute the rest (image unpack and kata overhead are guesses); then pick memory-backed runner work dirs, a
      scratch-class volume, or a bigger drive. Latency half: [`ephemeral-trim-cadence`](spikes/ephemeral-trim-cadence.md) + FU-093;
      nx-02's twin is FU-328.
- [ ] **FU-322** — **Prometheus holds 25–29 days, not 30: the size cap still binds.** The operator wants 30 days everywhere (2026-11-21).
      Grown 2026-12-08 (#4217): PVC 100Gi, `retentionSize` 85GB. Read 2027-01-01: `storage:prometheus_days_held` peaked at 29.46 and
      fell to 24.96 within 9 days; 4 size-based cuts, 0 time-based. ~2.9 GB/day, 81.5 of 105.5 GB used, so the cap cannot be
      raised enough inside this volume. **Next:** PVC ~120Gi + `retentionSize` ~95GB, after checking headroom for both replicas
      (`live/storage.md` STOR-PROM-30D-*); the PVC is patched by hand (docs/patterns/observability.md). Archive when the series stays
      ≥ 30 across a full week, not at one peak.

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
      `disk:health_counter_unrepresentable` (`live/disks.md` DISK-HEALTH-SIGHTED; only nx-01 nvme0, the BC711, on 2027-01-01).
      **Next:** (b) decide whether NVMe lane width wants a standing metric beyond the fit-time `LnkSta`
      check in [`runbook.md`](runbook.md) §Reading a fleet disk's identity and health. Relates FU-222, FU-093.
- [ ] **FU-288** — **The nx-01/nx-02 BMC passwords are still the vendor default, and the worker verb has no BMC path.** `devbox run bmc`
      reaches both through the management box ([`management-box.md`](management-box.md) §MB4 item 7); `host-maintenance up nx-02` powers on
      from wallet entry `nx-02-bmc-password`, which does not exist (nor nx-01's), so each use types the password by hand. The seat can
      power-cycle either box itself (operator, 2026-12-27). Control planes have `down`/`up` (`controlplane-upgrade.sh`). **Next:** rotate
      both passwords into the two wallet entries `machines.yaml` already names, then a BMC power-on/cycle in `node-maintenance.sh`
      `up`/`down` for nodes with a `bmc:` block. Relates FU-284.
- [ ] **FU-287** — **Every Alloy restart re-reads the kmsg-reader's container log, so kmsg alerts re-fire on old faults** (measured
      2026-09-23; positions on an `emptyDir`). Two alerts now: `KernelOopsCaptured`, and `KataSandboxOomKilled`, which re-fired for 6 h on
      2026-12-31 after an Alloy change (meta-state, #5739). Option (a) is built on branch `fix/fu287-oops-restart-refire` (pushed
      2026-12-12, no PR): positions on a hostPath + chown init, the oops rule sums per-series new lines. Rule-only (b) rejected (no line
      timestamp in the metric). **Next:** operator ruling on the hostPath + root init (5 component-check findings → a PolicyException,
      operator file); then rebase, cover the kata rule too, and land it in a window (rolls Alloy on 14 nodes; the first roll re-reads once
      more). Relates FU-247, FU-190.
- [ ] **FU-249** — **The ADR-148 lanes (`now` responder + grouped deep dig) are LIVE since 2026-10-04 (PR#2212): POINTER.** Evidence:
      [`spikes/responder-week-audit.md`](spikes/responder-week-audit.md) §2026-10-09. Done: the skip of already-dug subjects (#2415; seen in
      the 2027-01-01 run, 8 of 10 explained rows are earlier findings), the `/board-sweep` reader, `now` grouping (#2761), the re-test
      (#3546), recurrence per subject (#5667). dig→worker is FU-320's. `now` lane 10-05 → 01-01: 79 of 111 sessions left no output, 3 landed (Responder dashboard); the
      routing of KubePodNotReady and AgentReviewLoop is the open question. **Next:** #3825's third recommendation (the reads the dig lacks),
      then the lane's own dependency cone. oracle-fleet's 5 rules lack `triage` (not re-read; stack lane). Relates FU-230, FU-231.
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

- [ ] **FU-034** — Buy a network Zigbee coordinator (SLZB-06 class) — unblocks local radios
      (ADR-041, Open).

## One-time ops

- [ ] **FU-333** — **The argo-events chart is held below 2.4.29; nothing removes the hold.** `.github/renovate-global.json`
      `allowedVersions: "<2.4.29"` (#4707) after #4687. Two halves. TLS-status race: fixed by argoproj/argo-events#4314 (merged
      2026-12-26), in no release yet (newest v1.9.14, 12-14). Consumer stores that fail to load after the v1.9.12 store-key change on a
      persistent 3-replica bus (ours, `agents/coordinator/review-argo.yaml`): #4314 does not cover it, and argo-events#4313 closed with
      it open. So "#4313 closed" is NOT the removal signal, though the rule and the override in `docs/dependency-classes.yaml` read that
      way. **Next:** once a release carries #4314, one attended window with the workaround reported in #4313 (bus volumes backed up;
      one replica at a time, delete pod + PVC, let it resync); then remove the rule AND the override in one change and run
      `dependency-coverage`. `.github/` is operator-lane.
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
- [ ] **FU-156** — **Credential-expiry belt: Cloudflare is proven, the other providers are not covered.** Gauge
      `credential_expiry_timestamp_seconds` + `CredentialExpiringSoon` (<30d) / `CredentialExpiryImminent` (<7d), `triage: none` → HA.
      Design: [`docs/secrets.md`](secrets.md) §Credential expiry is telemetry. Cloudflare leg LIVE 2026-10-14 (PR #2559) and proven
      2026-12: it fired on all five tokens, they were re-minted, the earliest expiry is now 2027-12-13. **Next:** the declared-expiry
      half — `.p12`s (`openssl`), the ghcr classic PAT (`GHCR_MIRROR_PULL_EXPIRY`), GitHub PATs, the OpenCode Go key (FU-313) — emitting
      the same gauge under their own `provider`. Relates FU-150, FU-039.
- [ ] **FU-036** — AWS cleanup: delete the orphaned Route53 hosted zone `ZCGRPARGVE3CW` (+ the
      leftover ACM/Sectigo certs its `_*` validation records imply). Needs admin SSO (the jail key
      is read-only). Recipe: `docs/cloudflare.md`. Optionally do it as the first `tofu/aws/` root
      (which would also adopt the audit user, `scripts/aws-bootstrap-audit-user.sh`).
