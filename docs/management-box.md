# The management box (R12) — the out-of-band applier

**Decision:** [`adr.md`](adr.md) ADR-129 (the OS + update shape). Which surfaces it may reconcile: §The capability ledger
(FU-097, archived 2026-10-03). **Tracked by:** FU-012 (the state
and credentials that move here). **End-state it serves:**
[`spikes/no-human-in-the-loop.md`](spikes/no-human-in-the-loop.md) — recovery path 5, and this doc
is the build for the pilot that path's §The pilot's build order sequences.

A box whose only job is to hold the dangerous credentials and `main`'s tofu state and to apply
changes to things it is not part of. No workloads, no storage, the fewest reasons to break — the
spike's phrasing, because **this is the recovery root and a recovery root's own recovery is
manual** (a stick in a drawer). Everything below is shaped by that one sentence.

**The pilot is `thinkcentre`** (retired from cluster duty 2026-09-12): it satisfies the row's key
property — dual-homing is possible, `J7B1`/`J8B4` free on chipset root ports — but it is NOT the
permanent box (27.9 W idle for a box doing almost nothing, no AES-NI on the G840, and an x16 CPU
root port absent for unexplained reasons). The role moves to a Tiny when one appears; the private
hardware register's R12 row carries the supply side. The pilot exists to de-risk the SPEC on a box
nobody depends on.

## The one distinction that shapes the update design

The box must be **live** independently. It does not need to be **fresh** independently
(operator, 2026-09-12). If whatever updates it is down, the box keeps running its current
generation with a slightly older glibc, which is a non-event. That is what makes it acceptable for
the cluster — the thing this box exists to rescue — to drive its updates.

The consequence is not optional: **the apply may be remote, the rollback must be LOCAL.** If a bad
closure lands and the updater then dies, nothing cluster-side can undo it. Same rule the spike
states for every deadman — local to the target.

## MB1. Phases

| | Phase | Deliverable | State |
|---|---|---|---|
| **A** | the box is maintainable | OS installed declaratively, SSH credentials + a rotation scheme, `main`'s tofu state and the dangerous creds moved here (FU-012's other half), the probe + the local deadman | ✅ NixOS installed from the stick 2026-09-13; `main`'s state + credential set live here since the same day; every loop runs on its timer (`mgmt-pull` hourly). Open: the box-scoped credential swap (FU-012) |
| **S** | the management sentinel | plan-on-PR: a required `management-sentinel` status on homelab PR heads, evaluated on this box behind an input allowlist — read-only | ✅ a required context since 2026-09-13 (PR#1617) — §MB3. Open: the per-role user + env split and the doorbell (FU-237 (c), (d)); a staleness alert for the loop (FU-305) |
| **B** | one trivial apply | a `tofu apply` of something nobody depends on. The point of the first rollout is the PATH, not the change — §The test surface below | ✅ the apply LOOP (`mgmt/scripts/mgmt-apply.sh` + `mgmt-apply.timer`): master moved → plan → every address on the policy's apply allowlist → apply, else refused with a `management-apply` status. What it applies today: §The capability ledger |
| **C** | triggers | homelab PR merges + drift detection | ✅ the merge trigger IS phase B's apply loop; drift detection is §MB2's belt |
| — | *then* the management network | recovery path 2 and the rest of the spike's original order | ✅ the BMC segment is live since 2026-10-31 (§MB4 item 7). Open: the BMC credential rotation (FU-288) |

## The test surface — the main root's raw-k8s residue, kept on purpose

The ArgoCD lever ([`dependency-upgrades.md`](dependency-upgrades.md) §Tofu is not one class) moved
four helm releases out of the main root and left a class of **raw `kubernetes_*` resources that
ArgoCD does not need to run** — Home Assistant, UniFi + its Mongo, the monitoring namespace's
dashboards and secrets, the forgejo runner and its CNPG Cluster, the kata RuntimeClass, the
`random_password` → Secret residue. ADR-005 allows all of it to move, and **it stays in tofu
deliberately** (operator ruling, 2026-09-13): it is the nondestructive surface this box applies on
its own, where a wrong apply costs a dashboard or a Home Assistant restart and the apply path's
quirks surface cheaply.

The allowlist is `policy/mgmt/plan-input.yaml` `apply_addresses.main` — the one home; its comments
carry each row's reason. It holds every `kubernetes_deployment.*` (a roll is readiness-gated: the
old ReplicaSet stays until the new one is Ready), every `kubernetes_pod_disruption_budget_v1.*`
(a PDB changes nothing running — ADR-140), `kubernetes_config_map.*`, `kubernetes_namespace.*`, the
**named** Services and PVCs of Home Assistant, UniFi and Mongo (a Service change can move a VIP, a
PVC change can re-create, so these never become a glob), `proxmox_download_file.*`,
`kubernetes_node_taint.ephemeral[*]` (the resource ignores changes to its taint list, so its only
plans are the declaration's own create or destroy — `tofu/metal.tf`), and the Talos
config applies behind their own gate (§Talos config applies). One address outside the list refuses
the root whole to a human apply (§When the box refuses).

The residue was step one of a three-step sequence, and all three are taken: the box proved the
path on the residue; Renovate bumps deploy through the box (provider pins, the Deployment image
tags, the helm rows); and the fleet grew the redundancy — three control planes (ADR-133), the
CARP router pair (ADR-144), a second hypervisor — that lets the box operate on more than the
residue. Which surface the box applies on its own today, and which is still a human, is
§The capability ledger. The residue itself is not scheduled to move to ArgoCD: it remains the
box's nondestructive apply surface.

## OS and install

**NixOS**, and the reason is the update criterion rather than taste: this is the one box in the
fleet whose recovery is manual, so an update it cannot undo by itself is the failure that costs
hands. Generations give a rollback that needs no second machine. The fork and the rejected
alternatives are ADR-129.

**Installed once from a USB stick, declaratively.** The stick only gets an SSH-able installer onto
a box with no BMC; the install itself is `disko` + the flake, driven by `nixos-anywhere` from the
jail, so nothing is typed into an installer UI and the result is what git says. `devbox run mgmt-usb`
(`mgmt/scripts/mgmt-usb.sh`) writes the medium on the HOST where the stick is — it probes and confirms the
target device BEFORE building the flake's `installerIso`, so a wrong device costs nothing.

**Not PXE, yet, and not netboot ever.**

- *Netboot as the running system is ruled out*: a netbooted NixOS has no local generations (the
  closure arrives from the network each boot, so rollback means editing the server), and it would
  make the recovery root depend on Matchbox, on dnsmasq for its address, and on the LAN being up
  to boot at all — the inversion this box exists to remove.
- *PXE as the install path is deferred, not rejected*: it needs a non-Talos asset class in Matchbox
  (whose ansible role syncs Talos assets only) plus the flag→install→**unflag** discipline, or a
  PXE-first box with a live group sits in a reinstall loop (a transient flag in the gitignored `tofu/provisioning/flags.local.tf`, FU-244). It
  earns its keep at the **second** install of a config that has stopped churning — i.e. when the
  role moves to the permanent Tiny. Until then the stick has a property PXE cannot have: it works
  with Matchbox, dnsmasq and OPNsense all down, which is the recovery-root property anyway.
- The box stays PXE-first in BIOS harmlessly: an unflagged MAC gets a 404 and boots local disk
  (`provisioning.md`).

## Two pins, two revert paths, one git

"A new tofu broke it" is not an OS question. The toolchain and the system closure are pinned
separately and roll back separately:

| Layer | Pin | Bumped by | Rollback |
|---|---|---|---|
| Toolchain — `tofu`, `talosctl`, `helm`, `ansible` (and the jail's everything) | **`devbox.lock`** (committed, repo root) | the existing weekly [`devbox-update.yaml`](../.github/workflows/devbox-update.yaml) — one synchronized `@latest` re-resolve across repos, auto-merging CI-gated PR. ⚠ Renovate's nix/devbox manager stays disabled on purpose: `@latest` is untrackable ([`renovate.md`](renovate.md) §devbox) | `git revert` the lock commit |
| System closure — kernel, glibc, systemd **+ the loops' own tools** (`yq`, `kubectl`, `jq`, `curl`, `openssl`, `awscli2` — `boxTools`) | `mgmt/nixos/flake.lock` | the same weekly `devbox-update` PR — its homelab leg runs `nix flake update` in `mgmt/nixos` (operator ruling 2026-10-10, class 13 in [`dependency-classes.yaml`](dependency-classes.yaml), FU-305); the file is carved out of the `/mgmt/` owner, replaced by `pin-only-lint` check (j) (the App author only, only `locked` revs move, each rev reachable from its branch upstream); proof = the post-activation `mgmt-confirm` gate + `mgmt-tools-test` | a generation; automatic on a never-boots, see Rollback; `git revert` (the lock revert chain's shape admits the file) |

**The gate's machinery never runs from master's devbox (FU-305).** A bad `devbox.lock` on master
must not be able to silence the gate that would judge its own revert — it did once (2026-10-07;
FU-305 carries the history). So each tool has exactly one source on the box
([`mgmt/scripts/mgmt-tools.sh`](../mgmt/scripts/mgmt-tools.sh) is the one home):

| Tool | Comes from, on the box | Why |
|---|---|---|
| `yq`, `kubectl`, `jq`, `curl`, `openssl`, `git`, `awscli2`, `ssh`, coreutils … | the box's closure (`boxTools`, on every loop unit's `path`) — `mgmt_x` | gate machinery: must not depend on any tree it reads; a missing one fails LOUD (`MGMT_BOX=1`), never a silent devbox fallback |
| `tofu`, `talosctl`, `helm` | the `devbox.lock` of the tree the loop ACTS from (its own master clone), read as **data**: the store path / `NixOS/nixpkgs@<rev>` entry, shape-validated, realised by nix from the signed cache — `mgmt_tree_path` | the version IS part of the change (tofu's state format, the Talos client↔cluster minor, helm 4 vs 3). devbox never runs: no `devbox.json`, no init_hook, no venv. A PR head's `devbox.lock` is never read |
| tofu **providers** | the planned tree's `.terraform.lock.hcl` — the PR head's for the sentinel | the provider-pin gate (§MB3) plans the head's providers, unchanged |
| `ansible` (+ its python) | `devbox run` — the weekly rebuild drill only; the `apply_ansible` plays (§Ansible applies — the apply loop's applier AND the belt's `--check` of them) and the belt's OPNsense `--check` (`scripts/opnsense-playbook.sh` with `OPN_ANSIBLE_BIN` = the resolved bin dir, FU-305) take ansible-core from the tree's `devbox.lock` as data (`mgmt_lock_tool`, store name `python3.N-ansible-core-<ver>`) | report-only on the belt: a bad lock costs one red belt check, never a wedged gate; in the applier it refuses that group with its reason |

**The in-cluster `iac-sentinel` runs the IMAGE's lock, not master's (operator ruling 2026-10-10,
FU-305).** The other required context that a bad lock could silence is posted by a pod
([`sentinel-argo.yaml`](../agents/coordinator/sentinel-argo.yaml)) that clones master — so it copies
`/opt/baked/homelab/devbox.{json,lock}` over the clone's before `devbox run`. The runner image bakes
that pair in [`warm-one.sh`](../docker/arc-runner/warm-one.sh) only AFTER it realised, and the build
fails without it, so the sentinel's lock is always one that realised. **Accepted cost:** the
sentinel's tool versions (kyverno, gitleaks, yq, gh) lag master's lock until the next
`runner-image` build + pin PR — the lock merge itself is the build's trigger, so the lag is one build
(~minutes to an hour). `sentinel-smoke` in `ci` still runs the PR's own lock, so a lock that breaks an
engine reds its own PR first. The same copy guards `pin-only-lint`'s homelab-master toolchain in
the platform repos' `ci` (agent-coordinator, openrouter-operator, agent-runtime) and the reusable.

In the jail every tool still resolves from the devbox shell's PATH (a missing one falls back to
`devbox run`), so the same scripts run in both places. `mgmt-tools-test` (part of
`mgmt-policy-test`) drives the sentinel's no-plan path with a poisoned `devbox` first on PATH and
lints the box scripts + loop units for any `devbox run`.

## The update loop: pull, and the cluster may poke

The box pulls **`master`** on an hourly timer (`mgmt-pull`; ADR-129 as amended). The gate is at
MERGE, not at a second ref: `CODEOWNERS` owns `/mgmt/` (the closure in `mgmt/nixos/` + the box
scripts in `mgmt/scripts/`; the one carve-out is `mgmt/nixos/flake.lock`, §Two pins), and
`scripts/` (the shared verbs the box calls — `node-maintenance`, `maintenance-window`) + `policy/`
stay owned, so every file the box executes from its checkout was a human read before it landed.
That is the ArgoCD shape: follow the branch, gate the merge, roll back locally. Two things are
deliberate: **activation is diff-gated** — `mgmt-pull` runs `nixos-rebuild test` only when
`mgmt/nixos/` changed between the last activated revision and the target, otherwise it just
advances the checkout (the units read `scripts/` and `policy/` at each start, no activation
needed); and **every fetch is authenticated** (`mgmt_git`), failing loudly rather than falling
back to anonymous.

Nothing pushes to the box. A pushed update means something inside the cluster holds a credential
that can rewrite the recovery root, and the spike's §What stays human lists this box beside the CA
keys and the Tier-0 wallet as a trust anchor. Pulling merged commits is the same automation with
no inbound key, and it takes the jail out of the loop. A cluster-side poke that shortens the wait
(the doorbell) is designed and not built — FU-237 (d). A seat that wants a merged `mgmt/` change
live before the next hourly tick runs the same path over ssh: `mgmt-pull` → `nixos-rebuild test` →
stamp → `mgmt-confirm`.

Internet egress on the box is allowed (operator, 2026-09-12), so the pull needs no in-cluster
mirror to work.

## MB2. Detection — the drift belt and the health probe are the same probe

This is the **belt**, not the deadman — it reports, and nothing it says reboots the box
(§Rollback layer 1 says why). **`tofu plan` returning "No changes" asserts the toolchain, the
state's readability, the credentials and the network path in one read-only call.** A non-empty diff or a non-zero exit is
the alarm either way, which is why FU-097's drift belt and this box's own health check are one
mechanism. The probe set (`mgmt/scripts/mgmt-probe.sh`, run by a systemd timer on the box):

| Check | Asserts |
|---|---|
| `tofu plan` → empty on the **cone-clean** roots only: `provisioning` and `github` (read-only PAT + the three App keys via `mgmt/scripts/mgmt-root-env/github.sh`) | toolchain + remote state + encryption passphrase + Garage reachable + no drift. ⚠ NOT "every migrated root": `infisical`'s provider auth port-forwards into the live cluster, `cloudflare`'s cloudflared Deployment half rides the kubernetes provider, and `main` rides the kubernetes/Talos providers — a plan of any of the three asserts the cluster is up, the opposite of what this box probes. The SENTINEL still plans `cloudflare` and `main` per PR head (§MB3): a plan-on-PR may assert the cluster, the belt may not |
| `talosctl version` against a live node | no client/server skew after a toolchain bump |
| **the node diff** (`check_nodes`, 2026-09-21; the Kubernetes-facing axes the same day) | DECLARED (`tofu output node_install_targets` — the same expression the upgrade verb passes as `--image` — with its `.ephemeral` install-time half, and `node_declared_k8s`: the labels/taints tofu itself sets, `tofu/outputs.tf`) vs LIVE, per node, seven axes: **reachable** / **version** / **schematic** (`talosctl version`, the `schematic` extension — each read endpointed at the node it reads, `-e <ip> -n <ip>` — why: the `talosconfig` bullet in [§Credentials](#credentials)), **registered** (a Node object exists — wk-metal-02's ~12 h, 2026-09-21) / **labels** / **taints** (the Node object, compared over the union of keys tofu declares, so an imperative `kubectl label` on one of those keys is drift too) and **ephemeral_disk** (`volumestatus EPHEMERAL` vs `systemdisk`, plus the selector's `disk.<field>` for the `disk.transport == "nvme"` form) | that the fleet runs what git says. This is §MB4 layer 1 — the diff install-time drift needs, because `talos_machine_configuration_apply` records DELIVERY and Talos honours install-time fields only on the next install, so state is truthful, `plan` is clean, and the node still runs the wrong image (nx-01 after #1717). ⚠ It REPORTS, never fails the probe: a version gap is the normal state of a rollout in progress, and a belt that reds the box on every window teaches everyone to ignore it. Publishes `mgmt_node_drift{node,axis}` (0 = checked and matched, which "no series" cannot say; a read failure publishes no series rather than a false 1). **Unreadable is never drift**, per axis: a `talosctl` read that exits non-zero — or a `get extensions` that returns no resource table — publishes nothing for that axis and is logged; only a read that SUCCEEDED and shows no `schematic` row, or another id, is schematic drift (the same for the EPHEMERAL disk reads). Until 2026-12-10 a failed extensions read fell into the "no schematic row" branch and was published as drift — one of the holes behind the 2026-12-09 sync loop. The `version` read stays the `reachable` axis: a node that does not answer at all is that axis's finding. The reconciler reads an absent axis as "not read this tick" (§MB4). **A failed read is still seen:** every read behind the two axes that go silent (schematic, ephemeral_disk) publishes `mgmt_node_read_failed{node,axis}` — 1 = failed this run, 0 = read — and **`MgmtNodeReadFailing`** fires when the same node and axis failed for 2 h (`MgmtNodeMissing`'s window; one good read resets it). A cause shared by the fleet (a talosctl bump that changes the `get extensions` table) fires it once per node. The "too long" judgement of a DRIFT belongs to the `MgmtNode*` alerts' `for:` (`argocd/resources/mgmt-metrics/`) |
| **the talosconfig check** (`check_talosconfig`, 2026-12-10) | the `endpoints:` list of the box's own `talosconfig` equals the control planes the main STATE declares (`node_install_targets`, role `controlplane`) — text against text, no Talos call. `drift` names the addresses that are not declared and the ones missing; an unreadable declaration is a skip, never a drift. The file's lifecycle: §Credentials |
| **the runner seed check** (`check_seeds`) | DECLARED (the snippet content `source_raw[0].data` each `proxmox_virtual_environment_vm.ci_runner*` references, read from the main root's STATE — not a plan, because after a human apply the state holds the new content while the VM booted the old) vs LIVE (the VM's own `ci_runner_seed_info{vm,sha256}`, the sha256 of `/var/lib/cloud/instance/user-data.txt` its cloud-init writes at boot to the `ci-runner-node` exporter) | that each runner booted the seed tofu now holds — the consumed-trigger case §Non-Talos VMs describes, which no plan shows. Reports, never fails (a read failure is `unparseable` and publishes no series). Publishes `mgmt_runner_seed_declared_info{vm,sha256}`, VM names from the state; `MgmtRunnerSeedDrift` (`argocd/resources/mgmt-metrics/`) owns the join and the `for:` |
| **the substrate-currency check** (`check_substrate`, 2026-09-23 — FU-254) | DECLARED (the `default` of `talos_version_{controlplane,worker}` / `kubernetes_version` / `cilium_version` in `tofu/variables.tf`, read straight out of the checkout — deliberately not a `tofu output`: none carries the last two, and `node_install_targets` needs the main state and an initialised root) vs UPSTREAM (each project's GitHub releases, drafts and prereleases dropped). It asserts the one thing every other check here takes for granted: **that the declaration itself is still current** — Talos 1.13 left community support at the 1.14.0 release (2026-09-03) and the fleet learned it from a conversation, not a mechanism. Renovate cannot fill this: class 6 in [`dependency-upgrades.md`](dependency-upgrades.md) is deliberately "must not auto-deploy". Publishes `mgmt_substrate_minors_behind{component}` (0 = current), `mgmt_substrate_newer_minor_released_timestamp_seconds{component}` (the first release of the OLDEST upstream minor newer than the declared one — no series when current or when that time is unknown, never a 0), `mgmt_substrate_supported{component}` (0 = EOL) and a fetch-age series. **One alert per axis, on our clock, not upstream's**: `MgmtSubstrateBehind` (`argocd/resources/mgmt-metrics/`) is held back while that newer minor is KNOWN to be younger than 7 days — the floor [`adr.md`](adr.md) ADR-166 (as amended) sets for cluster substrate — and, since the substrate window (§MB6 "Detection", ADR-180), until the first window that opens at least 7 days after the release has closed (`mgmt_substrate_newer_minor_window_close_timestamp_seconds`, computed here from the policy's calendar; no calendar → no such series, and the release clock alone decides); it fires after 7 d of not being held back, when we could and should have taken it (a release time the probe could not read counts as old — unknown fails toward alerting, 7 days after the component is first seen behind). The PATCH axis is the same rule on its own series — `mgmt_substrate_patches_behind{component}` (upstream patches of the declared minor newer than the declared version), `mgmt_substrate_newer_patch_released_timestamp_seconds` and `…_window_close_timestamp_seconds` → `MgmtSubstratePatchBehind`; once class-6 bumps are proposed automatically it reads "the proposed bump did not merge". The support gauge alerts nothing and is dashboard-only: an upstream that ends support for the previous minor on the day the next one ships made its alert fire for a release we would not take yet, and stay firing until a planned bump. Declared-vs-live is not this check's — that is the node diff above (`MgmtNode*Drift`). ⚠ **The support windows are hand-encoded constants** in the check (Talos: the CURRENT minor only — community support for 1.13 ended on the 1.14.0 release date, so one minor behind is already EOL; Kubernetes and Cilium: three minors) — nothing here discovers a policy, so an upstream that changes its window makes the EOL gauge lie quietly until that table is corrected. ⚠ The upstream answer is **cached 6 h**: the belt ticks every 15 min, and a fetch per tick would be ~288 GitHub API calls a day against a 60/hour anonymous per-IP budget for an answer that moves a few times a year. A component whose release list cannot be read publishes NO series rather than a false "current" |
| **the router firmware currency check** (`check_firmware`, 2026-11-17 — class 14, ADR-152 program step 1) | per CARP node (`ansible/router-nodes/inventory.yml`) and the test VM: is an update OFFERED, and since when? The router's own `firmware/check` is the authority ([`opnsense-test-vm.md`](opnsense-test-vm.md) §The official update path), and `GET core/firmware/status` is only that check's cached answer — a node nobody checked answers "requires to check for update first" (opnsense-pve, 2026-11-17) — so the belt **runs the check**: a `POST core/firmware/check` when the node's `last_check` is over 24 h old (config-neutral, ~3 s), at most once an hour per node, never while `firmware/running` says a job is busy, its poll bounded at 90 s per node and 180 s per tick (the unit's `TimeoutStartSec` is 30 min); it never calls `update`/`upgrade` (that is step 4). Identity: the dedicated `firmware` API user (`OPN_FIRMWARE_API_*`, held only by this box), never `automation` — OPNsense has ONE ACL for the whole firmware API (`page-system-firmware-manualupdate`, package installs included), so the identity every play runs as stays unable to install packages (operator, 2026-11-17; the ruling beside `opnsense_api_users`); no pair → the check skips `no-input` and `MgmtRouterFirmwareUnread` sees the missing series. The test VM reads with its own pair. Publishes `mgmt_router_firmware_read_ok{node,role}` for every router tried and, for a reading that counts, `…_info{version,offered}`, `…_update_available`, `…_update_needs_reboot`, `…_last_check_timestamp_seconds` and `…_update_offered_since_timestamp_seconds` (box-kept, seeded from the router's `last_check`). `MgmtRouterFirmwareBehind` (offered > 7 d — `MgmtSubstrateBehind`'s week) and `MgmtRouterFirmwareUnread` (no usable reading 6 h, or a check > 2 d old) judge `role="node"` only, in `argocd/resources/mgmt-metrics/router-firmware.yaml`. Reports, never fails the probe; an unread node publishes no currency series. **The same node loop reads each router's root filesystem** (2026-11-21, [`incidents/2026-11-20-nx-02-boot-disk.md`](incidents/2026-11-20-nx-02-boot-disk.md) — a full disk kept Unbound from starting and nothing alerted): `GET diagnostics/system/system_disk` (df's `/` row in bytes), as the same `firmware` user — its ACL is `page-system-login-logout` ("Lobby: Dashboard", read-only widget endpoints), granted beside its firmware privilege because no pair the box holds could read it. Publishes `mgmt_router_disk_read_ok{node,role}` and, for a reading that counts, `mgmt_router_disk_size_bytes` / `mgmt_router_disk_avail_bytes` (df's avail, negative past 100 %); `MgmtRouterDiskLow` (under 20 % available for 30 m) and `MgmtRouterDiskUnread` (no reading 6 h) judge `role="node"` only, in `argocd/resources/mgmt-metrics/router-disk.yaml`. `SKIP=firmware` skips both readings |
| `ansible --check` on an OPNsense play + every `apply_ansible` group's plays (Matchbox, since 2026-10-26 — §Ansible applies) | the collection + the pinned httpx interpreter + the API credential still work, and the recap's `changed=` count is read for drift — class 9 in [`dependency-upgrades.md`](dependency-upgrades.md) is the sharpest unreconciled-surface gap. ⚠ **A partial belt, by construction:** `ansible-playbook --check` exits 0 even when tasks report `changed` (only a task *error* is non-zero), so the exit code alone proves plumbing, not currency — hence the recap parse; and `oxlorg.opnsense.raw` tasks with `action: post` return `changed=False` in check mode by design, so **advanced-settings drift stays invisible** no matter how the recap is parsed |
| **the prometheus-operator CRD owner check** (`check_kps_crds`, 2026-10-07 — ADR-151, gap G16) | every `monitoring.coreos.com` CRD's `operator.prometheus.io/version` equals the running `kube-prometheus-stack-operator` image tag. The pair moves in one Renovate group, but a failed CRD sync, a stack bump merged outside the group, or a lease revert of the stack pin alone (ADR-150 never downgrades CRDs) leave the operator on a schema it did not ship — kube-state-metrics exports no CRD annotations, so the read is this kubectl probe; reason `skew` names the drifted CRDs |
| each credential it holds, read once | a rotation did not lock the box out |

The metric *shape* copies the Garage write probe: the verdict **and** a `*_last_run_timestamp`, so
a staleness alert catches "the box is wedged" and not only "the box says no". This is FU-102's
prober contract applied to its first non-stack consumer — the spike's line is that *the prober is
the human*.

**The transport is the textfile collector** (FU-252's ruling, below): the probe writes
`mgmt_probe_<mode>.prom` — the verdict, `mgmt_probe_last_run_timestamp{mode}` and the node diff —
into `/var/lib/node-exporter-textfile/`, which the cluster Prometheus scrapes as job `mgmt-node`.
Alerts, in `argocd/resources/mgmt-metrics/`, by how long
each axis may legitimately differ: `MgmtNodeMissing` (reachable/registered, 2 h — longer than a
reinstall window), `MgmtNodeLiveStateDrift` (labels/taints, 1 h — applied live), `MgmtNodeInstallDrift`
(schematic/ephemeral_disk, 24 h — only a window fixes them), and `MgmtBeltStale` /
`MgmtBeltMetricsAbsent` for the belt itself. **`MgmtBeltCheckFailing` (2 h = 8 ticks) reads the
belt's own VERDICTS** — `mgmt_probe_check{check,status}` — so a check that fails on every tick is seen
cluster-side, not only in the box journal. Each series also carries a **`reason`** — one word
from the probe's fixed vocabulary (`REASONS` in `mgmt/scripts/mgmt-probe.sh`: `drift`, `skew`,
`unreachable`, `toolchain`, `failed`, …), never free text — which the alert's summary prints, so
a cluster-side reader can say *why* without ssh; the full verdict line stays in journald. The
`ansible` check judges per router NODE: a node that does not answer reads `unreachable`, not an
opaque run failure. The **version** axis has no box-side alert:
`TalosFleetVersionSplit` (`argocd/resources/talos-substrate/`, `for: 24h`) already owns the
stalled-rollout case from `kube_node_info`, with no transport at all.

⚠ **Known hole:** Prometheus is in-cluster, so a cluster-down event blinds the detector. Acceptable
for freshness-class breakage and irrelevant to the local deadman (which needs no alerting to
work). The spike's "alerts leave by two independent paths" was reframed 2026-10-02: no human
notification, the box's own Prometheus-free view for its own gates instead — built 2026-10-10 as
[the box verdict](#the-box-verdict--the-boxs-own-read-of-the-cluster) (§MB3).

### A standing refusal is a third verdict shape

The shape above has two states — alive, and wedged. The apply loop has a third: **alive, correct,
and saying no for days.** It once refused `main` for four days and 1101 ticks, every tick running
perfectly, while a verdict-plus-`_last_run_timestamp` alert would have stayed green: the verdict
is not an error and the timestamp is fresh. Two properties make it worth its own detector:

- **It ratchets.** A refusal writes `refused-rev` and deliberately does not stamp the apply
  baseline, so every later master commit touching the root joins its residue to the same pending
  apply. The human apply grows monotonically and gets less reviewable the longer it stands — the
  cost of tolerating it is not flat.
  The marker names ONE sha: a tick that finds master moved past it removes it before re-judging
  (a refusal of the new head is written again), so `mgmt_apply_refused` never describes a head
  that is no longer master — an `apply_split` step or a deferral used to leave the old reason up.
- **Its GitHub surface is a commit status, and a status is not a check-run.**
  `GET /commits/<sha>/check-runs` does not return it; a reader that wants the truth asks
  `GET /commits/<sha>/status`.

So the metric the loop needs is **age of the oldest unapplied residue** (and its address count),
not liveness. The transport is the hypervisors' pattern: the box runs node_exporter with the
textfile collector (`mgmt/nixos/hosts/mgmt/default.nix`, 9100 open to the LAN only),
`mgmt-apply.sh` writes `mgmt_apply_*` on every exit, and the cluster Prometheus scrapes it as the
static job `mgmt-node`. **The residue-age belt is `MgmtApplyResidueStanding`** (github-exporter,
from master's commit status). It reads EVERY `management-apply` status of the last master commits (the box posts
several on one commit: each root, each ansible bracket, the stamp, the re-read) as one verdict stream,
**per subject** — the description's `<subject>:` prefix, never a list — and this model says which
verdict ends which standing refusal (the exporter's header holds the same table; its self-test walks
every row):

| Kind | Subject | Ends when |
|---|---|---|
| restated | a root (`main`), `stage 1` (incl. the security boundary, and its legacy `ansible <g>: security-boundary` text), `policy` (an ansible row the box cannot run as written) — every `refuse()`: it writes `refused-rev`, so the box restates it on each new master commit | a box status on a NEWER commit (the loop got past it); a newer commit left without a status for 30 min; a later span-scoped verdict on the SAME commit (the `baseline:` stamp) |
| stamped | a root failure posted after an apply, then stamped (`<root>: … applied, POST-CHECK regressed` / `… applied, STOPPED on the verdict`) — never restated | a later success of the same root, or the `baseline:` stamp — never another root, never a group's event |
| group | `ansible <group>` — live state or the box's means to read it (drift, check-failed, unreachable, pair, runner, toolchain, STOPPED) | a later success of the same group: the bracket's clean/confirmed branch, or the hourly re-read (§Ansible applies); nothing else. While it stands the box re-posts it every 7 days (`… refused since <epoch> …`, same run, same age) |

"A newer commit left without a status for 30 min" is the OPTIMISTIC reading of a status-less commit: it
also happens while a declared window defers the loop or the box is down. The refusal then blanks, and
when the box restates it `since` returns but the alert's 1 h `for:` restarts — a held or dead loop is
`MgmtApplyDeferredByWindow`'s, `MgmtApplyLoopStale`'s and `MgmtBoxDown`'s, not this alert's.

A group refusal is not restated after a human stamp, so two things keep it visible: the exporter's
retention never drops a standing run, and the box re-posts a still-dirty group refusal every
`ANS_REPOST_DAYS` (7, `mgmt/scripts/mgmt-ansible.sh`) carrying the run's first epoch — inside the
exporter's cold walk after a restart (≤500 master commits, about 19 days on 2026-11-17), with its
original age. `github_mgmt_apply_since_floored` is 1 only when that walk was capped and nothing it read
is older than the run's first retained failure (a refusal whose start, and any re-post, lie beyond it
is not seen at all). A lost group-success post is retried: the re-read marker stays armed
(`success-unposted`) until a success post lands. Reading only the newest commit missed the router's 2026-10-31 → 11-17 refusal: unrelated clean
applies (11-11, 11-14) read as cleared, and every status-less head published nothing
(`collect_mgmt_apply`, fixture shapes 4–7 in `argocd/resources/github-exporter/mgmt-apply.promtool-test`). The box-side belts in `argocd/resources/mgmt-metrics/` cover what a
status cannot show — a loop or box that stopped posting: `MgmtApplyLoopStale`,
`MgmtApplyMetricsAbsent`, `MgmtBoxDown`. The operator's at-a-glance PROGRESS view is the Grafana
dashboard **"Management box — now"** (`https://grafana.teststuff.net`,
`argocd/resources/mgmt-metrics/dashboard-mgmt-box.json`): the first row says what is BLOCKED and what to
do — the refusal's reason and next step (`mgmt_apply_refused_info`, the next step by the refusal's shape:
`mgmt_refusal_next`), the addresses outside the allowlist (`mgmt_apply_refused_address`), the merged PRs
that wait behind it (`mgmt_apply_unapplied_commit_timestamp_seconds`, PR links) and every node the
reconciler is not idle on with its reason (`mgmt_reconcile_node_info`); then in-flight leases and the
box's lifecycle stats, progress from cluster truth below (ArgoCD app health, running versions, the
`management-apply` status on master), the Mgmt*/UpgradeLease* alerts as a 7-day timeline — not a
belt, a read.

## MB3. The management sentinel — plan-on-PR (ADR-131)

The decision: [`adr.md`](adr.md) ADR-131. The tofu lane has no L1 today ([`agents/iac-lane.md`](agents/iac-lane.md)
§Assurance layers — the manifest diff is the -iac repos'), and it cannot have one anywhere but
here: a plan needs the state and the credentials, and FU-012's whole point is that those leave
the jail for this box and never enter the cluster or the CI plane. So the box evaluates PR heads,
and the design is shaped by the one way it differs from the iac-sentinel (§L0b): **the iac-sentinel
never executes PR content; `tofu plan` does.** It downloads and runs the provider binaries the PR's
`required_providers`/lockfile name, evaluates `data` sources (`external` runs a program, `http`
exfiltrates), reads the PR's locals and var files — all with the root's credentials in the
environment. A worker-authored head is hostile by assumption (the sentinel runs BEFORE review), so
plan-on-PR without a pre-execution gate is remote code execution on the recovery root. And the repo
is public, so a fork PR is anyone's head: the unattended judges (this timer and the router verdict)
take only heads whose branch lives in the repo itself (`mgmt_same_repo_heads` in `mgmt-lib.sh`), which
needs push access. A fork head's `management-sentinel` waits for a human order (`mgmt-human-plan`);
`opnsense-test-vm` has no human path, so a fork head that touches a router path merges only after a
re-push as a same-repo branch.

**One verdict per (head, engine revision).** The timer judges a head once — the `management-sentinel`
status IS the memo — but the memo is keyed to the engine that wrote it: the status description
starts with `[e:<rev>]`, a hash of `mgmt/scripts/mgmt-sentinel.sh`, `mgmt/scripts/mgmt-lib.sh` and
`policy/mgmt/plan-input.yaml` as master holds them. A change to any of the three re-judges every
open head on the next tick, so a sentinel fix or a policy widening reaches a parked PR without a
push and without `mgmt-human-plan`.

**Two stages, and the first never executes anything:**

| Stage | Reads | Does | Fails as |
|---|---|---|---|
| 1 — input allowlist | the PR tree as DATA, the policy from **master** (`git show origin/master:policy/mgmt/…`), never the PR's copy | for each touched root: the diff vs base may touch only allowlisted file classes (`*.tf` declaration bodies, `*.tfvars.example`, docs) and none of the deny list — `.terraform.lock.hcl`, `required_providers`/`terraform {}` blocks, `backend`/`encryption` config, `data "external"`/`data "http"`, any `provisioner`, `.terraformrc`/CLI-config-shaped files, symlinks, files outside the root | `failure`, rule named |
| 2 — the plan | the head **merged onto master** in an **ephemeral worktree** — what would land, never the bare head: a stale fork otherwise reads every master change since as the PR's own (#2047 showed the FU-289 unpark as its change, 2026-09-28); a head that does not merge gets a failure verdict and no plan (`git worktree add` under `/var/lib/mgmt/sentinel/`, removed after) — never this box's own checkout, which is the system's source at `master` | `tofu plan -detailed-exitcode -input=false -lock=false -lockfile=readonly` with providers from a **local mirror** pre-populated from master's lockfile (`tofu providers mirror`, refreshed by the pull loop); network reach is the provider APIs the root already needs | engine error → `error` (fail-closed, healed next run); plan error → `failure` |

The first form of the policy is the iac-sentinel's own bash path-rule shape (file classes + a
grep-shaped declaration deny list); Kyverno over `hcl2json` output is the v2 when a rule needs
structure — the same "v2 when serial time reaches job-overhead scale" threshold as §L0b. The file
lives in `policy/mgmt/` (a sibling of `policy/iac/`, whose `*.yaml` glob is Kyverno-only), already
under the `/policy/` CODEOWNERS row — so it is read from master, codeowner-gated, and **lands first
as its own change**: a PR that needs a wider allowlist is red until master's copy widens, exactly the
`policy/iac/exceptions/*` ordering rule.

**Wake — a level timer today; the edge is designed, not built.** A `*:0/5` timer runs the
sentinel: a box that only polls is already correct, and the unit is a oneshot, so runs serialize
by construction. The designed edge (FU-237 (d)) is a socket-activated HTTP doorbell that the
in-cluster `iac-sentinel` run (`agents/coordinator/sentinel-argo.yaml`) pokes after its own
evaluation; the payload is ignored and the box re-lists open homelab heads itself (the
`/coordinate` doctrine: a doorbell is never a work item), which keeps "the cluster may poke it but
holds no credential into it" literally true. It is a merge-wait optimization only.

**Verdict-only leaves the box.** The plan output can carry sensitive attribute values and the
state's shape, so it stays in the journal. What leaves: the `management-sentinel` commit status
(the `post_status` shape of `scripts/iac-sentinel.sh`) and one PR comment listing changed resource
ADDRESSES with add/change/destroy counts from `tofu show -json` — plus, on the same terms, the
NAMES of the outputs whose value the plan changes (that same JSON's `.output_changes` key, read
into the summary's `$out.outputs` side channel) — never values (one exception, §MB6: the Talos,
Cilium and Kubernetes VERSIONS a head moves, each echoed only as a short plain token), both under the
`homelab-sentinel` App (ADR-130; the App row in [`github-apps.yaml`](github-apps.yaml) already
grants `statuses`+`pull_requests` write for this). The box holds that App's private key as one more
wallet-provisioned root-only file (§Credentials), so the key sits in two stores — Infisical for the
in-cluster poster, the env tree here — one identity, two seats.

**Scope split, one classifier.** A required context must be present on EVERY head, and the
recovery root must not become the merge gate for doc PRs. So the in-cluster `iac-sentinel` run posts
`management-sentinel: success` for heads whose diff touches no root in the policy's root list, and
the box posts for the rest — both readers of the same master copy of the policy file, so there is
one classifier. The root list: `main` (apply-allowlisted), `provisioning`, `github` and
`cloudflare` (the last three plan-only: the box holds a read-only PAT plus the App keys the
count-gated org secrets need, and the read-only twin of the Cloudflare write token
(`tofu/cloudflare-token/mgmt-read.tf`), so both plans are clean; applies stay on the host / in the
jail). Ansible is not planned here: a router-path head gets its own verdict on the test VM
(§The router surface, below).
A status whose description starts with `[e:…]` was posted by the box; the in-cluster one says
"(in-cluster)". `mgmt-policy-test` resolves the in-cluster poster's own inputs and runs its call
shape over every `MGMT_BOX_SURFACES` row, so a moved file fails the fixture instead of silently
switching the in-cluster half off — which happened once (2026-09-15 → 2026-10-27, found by #2971):
the box posted every n/a itself and the box-outage property this split exists for did not hold.

**Goal children get a base-pass, not a plan (FU-295).** The `required-checks` ruleset
requires this context on `goal/**` bases too, and a box that judged master-bound heads only left
every approved Goal child BLOCKED (the ADR-142 control drill #2093; Goal #2273's children). Nothing
on a goal branch reaches an apply — the goal→master assembly PR is the only road to a box-held root,
and it is master-bound, so it gets both stages in full. A head whose base is `goal/**` therefore
gets `success` "base goal/… — box surface judged at the assembly PR to master" in one tick, no
stage 1, no plan; other non-master bases are not required and stay unjudged.

**Privilege — the design, and today's residual.** The design: the plan runs as its own unix user
with its own `EnvironmentFile`, never as root with the belt's file — one consumer, one token, at
its tier — with read-only credential variants where the provider's model allows (Proxmox roles
do; the state key + passphrase cannot be less than a full state read, which is the residual
ADR-131 names). **Today the sentinel unit runs as root off the one `/var/lib/mgmt/env`** the belt
and the apply loop also read; the split is FU-237 (c). The sentinel publishes no freshness series
either, so a stalled sentinel shows only as PRs waiting on their required check — the
`MgmtSentinelLoopStale` alert is FU-305's open deliverable.

**The substrate window — designed; its classifier, its calendar and its shadow status are built.**
The same status is designed to withhold a substrate bump (a Talos, Kubernetes or Cilium version)
until a fixed slot twice a month: §MB6 ([ADR-180](adr.md), FU-319). Built so far: the verdict
comment's **Substrate window** line — what the head changes of the three versions beyond master's
own pending plan, and the class it would be held in (build order 1); the slot itself, declared in
the policy with `mode: shadow` (build order 2); and the shadow status (build order 3) — a head the
window would hold keeps its `success` and gains ` · would hold: …` at the end of its description.
No state changes and nothing is withheld.

**Build state** (FU-237): the policy file, the sentinel + its timer, status and comment posting
under the App, the required context pinned to `homelab-sentinel`'s integration id in
`tofu/github/repo_rulesets.tf` and the in-cluster no-root poster are live. Open: (c) the per-role
user + env split, (d) the doorbell.

**The execution surface, precisely** (the #1619 review finding): stage 1 judges only the tofu
tree, so stage 2 must execute NOTHING else from the head — every tool call runs from the loop's
OWN clone reset to `origin/master` (tofu as that clone's `devbox.lock` pins it, read as data —
§Two pins), tofu is pointed at the worktree by absolute `-chdir`, and the state-env script is
master's copy. A PR's `devbox.json`/`devbox.lock`, `scripts/`, hooks — never executed or read. The policy also denies
the JSON/auto variants of tfvars and config (`*.tfvars.json`, `*.auto.tfvars*`, `*.tf.json`)
and remote module sources (init would fetch them) — and, since the #1635 review, **new
`kubernetes_*` data sources and `import` blocks**: a plan READS what those name with the root's
credentials, which for the kubernetes provider is the cluster-admin kubeconfig (`main` and
`cloudflare` both ride it; no scoped variant exists yet — FU-012's next mint), and an error
quoted back would make the sentinel an existence oracle for any object from any PR. The same
review narrowed what an errored plan posts: the tofu `Error:` headlines only, never the body —
plus, since 2026-09-28, the `on <file> line N, in <block>:` POSITION lines (a file, a line, a block
header; never a value), because a worker adapting a provider major (#2046: helm 3 rejects the
`kubernetes {}` block) cannot read the box journal and a headline alone is not actionable.

**What the verdict covers, per root — the reviewer's expectation.** `main`: everything, and the
apply allowlist decides what ships. `provisioning`: everything, plan only. `github`: repo rulesets
(the pinned required checks), org secrets, deploy keys — **not** the 13 `github_repository` settings
nor the org ruleset (GitHub returns those only to an admin-WRITE token, `plan_exclude_types`).
`cloudflare`: the tunnel, its remote config, DNS + DNSSEC, the mTLS pair, the rulesets and the zone
settings — **not** the tunnel TOKEN data source (a credential read no Read group covers; 401 even
under the jail's read-all token) nor its two in-cluster dependents, the cloudflared Secret and
Deployment, which tofu drops with it. In both cases the comment lists what was not planned, with
counts — the set is *state minus what the plan carried*, so an exclusion's dependents are named,
not just the policy's types — with the policy's per-root `plan_exclude_note` as the reason, and
the status description carries the count. A worker, reviewer or coordinator reading a green
`management-sentinel` on a PR that edits repo settings or the cloudflared half should read it as
"the parts the box can see are clean", never as "applied-equivalent".

**An OUTPUT-ONLY plan is a real plan.** A new `output` block gives `plan` exit code 2 with every
RESOURCE a no-op — "save these new output values … without changing any real infrastructure". Read
through resource changes alone that is exit-2-with-an-empty-summary, which is the silent zero the
2026-09-13 false negative installed the INCONSISTENT verdict against (§the `github` root), and it
duly failed the first PR to add one (#1774's `node_install_targets`, 2026-09-18). So the summary
carries a second side channel — `$out.outputs`, the changed output names from `.output_changes`
in `tofu show -json` — and only exit 2 with NEITHER is
inconsistent. The apply loop **applies** such a plan rather than skipping it: outputs live in the
state, so an unapplied one would leave §MB2's drift belt (the same `plan`, its rc the alarm)
reporting `main` as drifted forever. Nothing is offered to the apply allowlist because no address
is touched.

**The install-impact line (ADR-132, §MB4 layer 2).** The plan is blind to one class by
construction: Talos honours the schematic, `install.disk`, the EPHEMERAL `VolumeConfig` and
`machine_type` only on the next install, so a head that changes them plans as a clean in-place
config apply (nx-01 after #1717 — §MB4 item 1). So `main`'s verdict carries a second section,
computed from the plan's own `node_install_targets` output (`tofu/outputs.tf` — per node:
schematic, installer, version, role, install disk, EPHEMERAL): its BEFORE is the applied
declaration, its AFTER is this head, and every node whose install-time fields differ is named
with the fields that moved — *"this head changes the install of nx-01 (EPHEMERAL) → one
reinstall window"*. For the upgrade-class axes (schematic, version) the head's value is then
diffed against LIVE by `mgmt-probe.sh`'s own `check_nodes` (fed the head's declaration through
`NODE_TARGETS_JSON`, answers through `NODE_DRIFT_OUT`), so a head that only codifies what already
runs costs no window. Window kinds: **upgrade** (schematic / version / installer — the
`node-maintenance.sh upgrade` path), **reinstall** (install disk / EPHEMERAL / role — Talos never
re-partitions, and `machine_type` is baked at install), **install** (a new node). The same
names-only rule as the rest of the verdict: node names and FIELD names leave the box, never a
schematic id, disk path or selector. The status description gains ` · install: <node> <kind>`
(or ` · install: N windows`); a head that moves no install gets *"Install impact: none"* in the
comment and nothing in the description. It is advisory — the status stays green; the line is
what the codeowner read refuses on, not a gate. Two limits, named: a node that was ALREADY
drifted from live before this head is not listed (that is the belt's `mgmt_node_drift`, §MB2),
and the reinstall-class axes compare head vs applied declaration only — their live reader
(`volumestatus`) is FU-235's next axis. **`machines/machines.yaml` selects `main`** since the
same change (`roots.main.inputs` in the policy): `locals.tf` yamldecodes it, and before this a PR
touching only the inventory got "no box-held surface touched" and was never planned — #1716
onboarded nx-01 that way. The inventory is pure data (no path or exec surface), so stage 1 does
not judge it; the apply loop now sees inventory-only master commits too (and refuses them to a
human apply like any `metal.tf` change outside the allowlist).

**Human applies of `main` — plan, then apply THAT plan.** `main`'s state lives on the box
(`/var/lib/mgmt/state/main/terraform.tfstate`, local backend via `-state=`;
[`tofu-state.md`](tofu-state.md)), so the jail's `devbox run tf-plan|tf-apply` REFUSE and point at
**`devbox run mgmt-tf -- <plan|apply|…>`** (`mgmt/scripts/mgmt-tf.sh`: ssh to the box, a
COMMITTED ref — `MGMT_REF=origin/<branch>` — under the loops' flock). A human apply of main is
therefore push-then-apply; the working tree is not something the box can see. Every `plan` saves
itself to `/var/lib/mgmt/plan/<id>.bin` beside a human-readable `.txt` and a `.meta`, and prints
the id; `apply` takes that id and nothing else — no `-target`, no `-replace`, no bare `apply`. The
scoping lives inside the plan, so a scoped run is still one command pair, but the apply can no
longer be typed differently from the plan a human read. Tofu refuses a plan whose state serial has
moved, which is the "the world changed while you were reading" check a human cannot perform
reliably; the incident that forced this is
[2026-09-16](incidents/2026-09-16-targeted-apply-replaced-three-vms.md).
The box side runs as its own process group that ends with the ssh session (pty HUP, or a watchdog
on its sshd parent → tofu's graceful INT, then any orphan swept), so a dropped client cannot leave a
process holding the loops' flock (2026-12-22: a provider plugin held it 22 min; fixture
`mgmt/scripts/mgmt-tf-test.sh`).
`management-apply` is the second status context the App posts: on the master commit the box
applied (or refused) — the "deployed" signal a PR author reads after merge. Fixtures for the
policy, stage 1 and the plan summary: `devbox run mgmt-policy-test` (every deny rule fires on a
fixture; a `ci` step).

### The router surface — the `opnsense-test-vm` verdict

The sentinel's second surface: **every open homelab PR head gets an `opnsense-test-vm` status from
the box** — [`mgmt/scripts/mgmt-router-verdict.sh`](../mgmt/scripts/mgmt-router-verdict.sh), unit +
timer `mgmt-router-verdict` (`*:1/10`). A master-bound head touching a router path
(`router_test_vm.paths` in `policy/mgmt/plan-input.yaml`, read from master — the plays, their roles and
values, the node inventories, the collection pin, the controller python, `opnsense/*.py`) is validated
on test VM 9110 by **master's** `scripts/opnsense-test-vm.sh` (the five steps, + step `all` when a play
outside the floor or a script moved — [`opnsense-test-vm.md`](opnsense-test-vm.md)): PASS → `success`,
FAIL → `failure`, could-not-run → `error`, retried up to three times. The report, scrubbed of
credentials, is the PR comment (marker `<!-- opnsense-test-vm -->`); the harness's own lines are the
journal. Every other head gets `success` "n/a: no router path in this head" and a `goal/**` child the
assembly pass, so **the context never skips** and can be required (`tofu/github/variables.tf`: a
check that can be absent deadlocks the merge).

- **The same scope split as `management-sentinel`.** The n/a success is posted by the
  in-cluster `iac-sentinel` run seconds after a push (`scripts/iac-sentinel.sh`, the
  `MGMT_BOX_SURFACES` table — one row per box-posted required context, the classifier
  `mgmt_router_touched` in `mgmt-lib.sh` shared with the box's loop); the box's loop backstops it and
  skips a head that already carries the context. So a silent box holds only router-path heads, as it
  holds only root-touching heads for the plan — never every PR.
- **Required-check shape — the operator's ruling.** The ruleset's list reads `ci`,
  `iac-sentinel`, `management-sentinel`, `opnsense-test-vm`: the last three are one mechanic and one
  identity (the sentinel App), and `opnsense-test-vm` is a narrow surface beside two generic names.
  Accepted as the one exception — nothing else in sight needs a verdict of this kind. **The next
  box-judged surface that wants its own required context triggers the refactor instead**: one
  generic context (a `management-sentinel` whose description names the surface, or `ci` calling the
  box) with the surfaces hidden behind it, never a fifth row in the ruleset.

- **PR code runs sandboxed.** Ansible roles run `connection: local`, `opnsense/*.py` and the collection
  are code — on this box, unboxed, a hostile head would read `/var/lib/mgmt/env`. So everything that
  executes the head's code (galaxy install, the controller-env flake, `ansible-playbook`, the scripts)
  runs as the system user `mgmt-opnsense-test` with a clean environment (`OPN_TEST_RUN_AS`); the
  harness, guard, inventory and overrides are master's and alone hold the hypervisor key; the plays'
  own root ssh to the VM gets a per-run key. The sentinel's stage-1 allowlist is the tofu answer to the
  same threat; for ansible the answer is the sandbox, not a deny list. The sandbox is a uid, not a
  network boundary, so a fork head never reaches it: only same-repo heads are judged.
- **One VM, newest head.** Its own flock (never the sentinel/apply lock — a 15-min run must not stall
  an apply), its own clone under `/var/lib/mgmt-router` (0711; `/var/lib/mgmt` stays 0700). A run whose
  PR head moves is killed by the watchdog; the new head is judged next tick. Memo per head sha.
- **A PASS carries to unchanged content.** Master requires up-to-date branches, so every master merge
  makes the merge bot update every open PR — a new head sha with no verdict, ~20 min of the one VM
  each (2026-11-17: `fe4d665d` merged a non-router master commit into #3525 and re-ran for 20 min
  after a PASS). Before a run the loop computes the head's **content key** (`mgmt_router_key`, a
  sha256 over git object ids only — nothing of the head executes): the router-path blobs at head,
  base and their merge-base (the plays under test come from that diff) plus the glob list; master's
  harness (`scripts/opnsense-test-vm.sh`, `ansible/test-vm/**`, `ansible/inventory.yml`, the verdict
  script); `devbox.lock`'s entries for the tools the harness runs (ansible, python3, yq-go, jq, curl,
  openssl); and the test VM's baseline identity (`9110/baseline@<snaptime>` from `qm config
  --snapshot`, which a rebaseline or a VM rebuild replaces —
  [`opnsense-test-vm.md`](opnsense-test-vm.md) §Recipes). A key equal to a recorded **PASS** posts
  `success` "PASS carried from `<sha8>` — router content unchanged" at once: no VM, no PR comment (the
  status description is the record; the earlier run's comment stays). A FAIL is never carried (a step
  assertion can be a flake or VM state — the next run arbitrates; the per-sha memo still stops a FAIL
  head re-running itself), nor an `error`. A key is checked right before each head's slot, so a PASS
  earlier in the same pass carries to a later head with identical router content. The record is
  box-local `/var/lib/mgmt-router/keys/passes` (0700 — the sandbox user can traverse
  `/var/lib/mgmt-router`, never this dir; a file not owned by the loop or group/world-writable is
  ignored), one line per PASS, pruned to 500 lines / 30 days; a lost or corrupt record costs a run,
  never a false success. Unbuilt: ordering pending heads by key.
- **Credentials:** the test VM's own pair (`OPN_TESTVM_API_*` ← wallet `opnsense-test-api-*`) and the
  pve seed key — nothing that opens the router.
- **Belts:** `mgmt_router_verdict_*` (textfile) → `MgmtRouterVerdictStale` / `-Errored` /
  `-MetricsAbsent` ([`router-verdict.yaml`](../argocd/resources/mgmt-metrics/router-verdict.yaml)).
  Carries count in `mgmt_router_verdict_carried_total` (+ `_last_carry_timestamp_seconds`) and never
  touch `_last_result` / `_last_verdict_timestamp_seconds` (the last REAL run: `-Errored` keeps reading
  the VM's health); `-Stale` reads the pass's end, which a carry-only pass writes too.
- **Retry a head left red after three errors:** on the box, `rm /var/lib/mgmt-router/done/<sha>.errors`.
- A head changing the harness itself (`scripts/opnsense-*.sh`, `ansible/test-vm/**`) is NOT a router
  path: the box runs master's copy, so it is judged after it lands (the seat's run + the weekly drill).

### When the box refuses — the human plan

A stage-1 refusal posts `failure` on `management-sentinel`, a **required** context, and three
mechanisms interlock: branch protection blocks the merge (correct — the box has not judged the
change), `agents/review-reflex.sh` never dispatches a reviewer (its pick needs every present check
green), and `agents/reviewer-session.sh` stands aside at STEP 0 on a concluded failure. So a PR the
box legitimately declines to plan got **no merge and no review** — first hit on **#1718** (a second
`proxmox` provider instance for the nx-02 hypervisor; `tofu/providers.tf` is a `deny_paths` entry,
so the refusal was exactly right), and every `providers.tf` / `versions.tf` / `backend.tf` /
`*.tfvars` / `*.sh` / `provider "…" {}` change under a planned root is the same shape.

**The ruling (operator, 2026-09-16): the gate stays as it is — the timer never plans a refused
head, and there is no author-based relaxation** (a bot-vs-human split of the refusal was considered
and rejected as a second, messier gate). What was missing was the mechanism behind the policy's own
sentence, *"or gets a human plan in the jail"*: **`devbox run mgmt-human-plan -- <pr>`**
(`mgmt/scripts/mgmt-human-plan.sh` → ssh → the box's `mgmt-sentinel.sh --human-plan <pr>`). It is the
same sentinel run, for ONE head, ordered by a human who has read the diff — the act `mgmt-tf plan`
already was, with a verdict at the end: stage 1 runs and is **reported, not enforced** (its hits
print in the terminal and in the verdict comment as "overridden"), stage 2 plans as usual, the plan
text is shown in the terminal for the human to read and stays on the box, and the status + comment
post under `homelab-sentinel` — marked **HUMAN PLAN**, overridden rules named — only after a y/N
confirmation on the exact head sha (`--yes` for a seat session; a push during the plan aborts the
post). A later push is a new head the box refuses again; re-read, re-run. The reviewer then reads a
green context whose description says `human plan: … — stage 1 overridden: deny_paths providers.tf`,
so the review knows what the box did not judge on its own.

**The provider-pin shape (ADR-131 amended 2026-09-27, S9 #1988) — the one refusal that became a
rule.** A Renovate provider bump touches exactly the two files stage 1 denies by name, and six of
them (tls, proxmox, github, cloudflare, random, infisical; 2026-09-25..27) planned `+0 ~0 -0` under
human orders — the human read added nothing. `admit_shapes: [provider-pin]` in the policy admits a
`.terraform.lock.hcl` / `versions.tf` whose diff is ONLY `version =` / `constraints =` / `"h1:…"`
`"zh:…"` lines (`version = "…"` lines in `versions.tf`), with every provider source — the
`provider "registry…/x/y" {` headers, the `source =` lines — identical between base and head and the
file present in base (`mgmt_provider_pin_shape` in `mgmt/scripts/mgmt-lib.sh`; fixtures in
`mgmt-policy-test`). Stage 2 then plans with the HEAD's providers: `init` downloads from the sources
master already trusts and tofu verifies the zip against the head's h1 hash and the registry's
signature, so a hostile hash fails `init` and never runs. What the shape cannot vouch for is the new
version's behaviour — the plan does: **a pin head must plan empty**; a non-empty plan fails
`management-sentinel` with `provider bump changes the plan: <root>(+a ~c -d) — human read`, and the
comment names the root. **And the revert must stay a revert (S9 #1988, 2026-10-04):** an empty plan says nothing
about what the NEXT apply writes — under the head's provider it rewrites state at that provider's
schema versions, and the old provider cannot read a newer version back, so after one apply a
lockfile revert would need a state restore. Stage 2 therefore also compares, per root, the
`tofu providers schema -json` of master's lockfile against the head's (`mgmt_provider_schema` — a
scratch root built from the lockfile alone, since `providers schema` wants an initialised backend)
over every managed type in the plan, the state and the plan exclusions (`mgmt_judged_types` → `mgmt_schema_upgrades`): a raised schema version, a raised
or newly added identity version, or a removed type fails the context with `provider bump changes
stored state: <root>(<types>) — human read`. Additive attributes pass — the old provider drops
attributes it does not know when it reads state. The kubernetes 3 major (#2047) passed it: zero
version moves across all three roots, so its lockfile revert is a revert even after applies. **"Empty" is relative to master's own pending plan:** when a pin head plans changes, the sentinel
plans master alone for that root, and an identical address/action set passes (the pin adds nothing)
— without it, the one pin that must merge while master carries residue, the provider revert below,
would park on a human by construction. **…or a default backfill (2026-10-04, #2191):** what the pin
adds beyond master's own plan may be in-place updates whose only differences are attributes null in
`before` and set in `after`, under an object (never a new array element), nothing known-after-apply,
no replace — `mgmt_plan_default_backfill` over the local `show -json`, admitted by the policy's
`admit_plan_shapes`. That is what a provider release that adds an attribute with a static default
plans against existing state: cloudflare 5.26.0 added `include_shadow_metadata = false` to
`cloudflare_dns_record` and six records planned `~6`; its changelog never mentioned the attribute,
so no release-notes reader — the reflex's "CI is the gate" approval had already landed — would have
caught it, and the PR sat 30 h on a human read while the updater re-planned it 32 times. The old
provider ignores attributes it does not know when it reads state and the schema check still guards
the version, so the revert stays a revert; the comment names address + attribute, never a value. A
value change, a removed attribute, a create/delete/replace or an address master's plan does not
explain all remain the human read. That failure is the whole human lane for this class; a human who agrees
with the change orders `mgmt-human-plan` as before. On the Renovate side provider pins ride the
`automerge` lane, and the infisical / cloudflare-token / forgejo roots (`foreign_roots`, no box plan) are
excluded from the terraform manager (`.github/renovate-global.json`) rather than merged unplanned;
the lane's proof is [`dependency-upgrades.md`](dependency-upgrades.md) §Last proven end to end.

**A provider bump's first real test is a LATER apply (S9 #1988).** A pin plans empty,
so the new provider's create/update/delete code first runs on some unrelated change, days after any
merge-time window. `mgmt-apply.sh` therefore keeps, per root, the provider versions the last
successful CHANGING apply ran (`$ADIR/exercised-<root>.tsv`, written by `mgmt_record_exercised` for
the providers owning a changed address). When an apply ERRORS and a provider owning one of its
addresses is locked at a version that record does not hold (`mgmt_unexercised`), the refusal names
it (`apply errored on a provider no apply had run yet: kubernetes 2.38.0→3.2.1`) and the box
publishes `mgmt_apply_errored_unexercised{root,provider,exercised,locked}` →
**`MgmtApplyErroredOnNewProvider`** (`argocd/resources/mgmt-metrics/`, promtool-fixtured) — the
signal the provider revert chain keys on. With no record file yet nothing is attributed (fail
closed); a fresh box is seeded by hand with the versions its applies have demonstrably run.

The apply side has the same wedge and the same clearing act: `mgmt-apply.sh` refuses a master span
that hits stage 1 or leaves the apply allowlist and waits "for a new commit or a human apply" — but
its baseline (`applied-rev`) only ever advanced on its own applies, so every later master carried
the same hit forever. A **full** apply of `origin/master` now stamps the baseline and clears
`refused-rev` on success; a scoped one does not (finish with a full one). The stamp is the ONE human
stamp site, and it is observable: it leaves `/var/lib/mgmt/apply/human-stamp`, and the apply loop's next
tick posts `baseline: stamped by a human apply (mgmt-tf plan <id>) — the span is accounted for` on the
stamped commit (`mgmt_post_human_stamp`, `mgmt/scripts/mgmt-lib.sh`) — what ends a standing root or
`stage 1` refusal for `MgmtApplyResidueStanding` (§"A standing refusal is a third verdict shape"). Since the plan-id change
that verdict is read from the PLAN's `.meta` — was it unscoped, was it taken from `origin/master` —
rather than from the apply's own flags, which a plan-file apply no longer has. **Since 2026-09-28
the loop ADMITS the provider-pin shape on a master span exactly as the sentinel does on a head**
— it used to read stage 1's `admitted` line as a hit, so the first auto-merged provider bump
(#2075) parked every later master on "stage 1: admitted on master diff — human apply" until a
human apply; now the plan and the apply allowlist are the gate for that span, as for any other.
**And the span's surface is what any commit in it touched, not the endpoint diff** (same day, the
tofu-image-revert drill): a bad image tag and its revert net to zero files, so the loop stamped
past a span whose first half had already reached the cluster (the apply had errored on the
provider's rollout wait, `wait_for_rollout`, after the object was written) — `git log --name-only`
over the span now decides whether a root plans.

The probe that found the third gap (same day): a `provider "proxmox" {}` block placed in any other
`.tf` file passed stage 1 — the deny on `providers.tf` was a basename rule and no pattern matched the
block. `deny_patterns` now carries `^[[:space:]]*provider[[:space:]]+"` (the `provider =` meta-argument on
a resource stays allowed), with both cases in `mgmt-policy-test`.

### Talos config applies — the precondition, the toggle, the health gate

A Talos version or config bump rolls out on merge with no human apply: `apply_addresses.main`
holds `proxmox_download_file.*` (seed images; a VM re-pointing at one is a
`proxmox_virtual_environment_vm` change, which stays outside and refuses the plan whole) and
`talos_machine_configuration_apply.node[…]` / `.metal[…]`. Inside the allowlist is not enough
for a Talos config apply. Three more things stand between the plan and the apply:

1. **The precondition** (`mgmt_talos_gate` in `mgmt/scripts/mgmt-lib.sh`, read from the plan's own
   `tofu show -json` through the `$out.talos` side channel). Every changed
   `talos_machine_configuration_apply` must be an in-place `update` (a create is an onboarding and
   a delete/replace is a node leaving: rule `talos-action`) whose planned **`apply_mode` is
   `no_reboot`** (rule `talos-apply-mode`; `(unset)` and `(unknown)` refuse too). `no_reboot` is
   what makes the §MB4 item 4 line mechanical: a config Talos can only take by rebooting fails
   the apply and lands in a window instead. The resources declare the attribute (`tofu/talos.tf`,
   `tofu/metal.tf`, #1874). The gate reads it from the PLAN, not from a belief about the source:
   a resource that loses it plans without `no_reboot` and refuses to a human apply. A failure refuses the whole root as before (status
   `failure`, the rule named, the addresses in the journal).
2. **The control-plane toggle**: `roots.main.apply_controlplane_config` in the policy —
   **`true` since 2026-09-22** (operator ruling). A node whose declared `role` in the plan's
   `node_install_targets` output is `controlplane` stays a human apply while the toggle is off
   (rule `talos-controlplane`). A node the output does not name is refused (`talos-role-unknown`).
   No list of node names exists anywhere in the gate. The operator owns the toggle; it
   exists because of the [2026-09-20](../.claude/skills/maintenance-window/SKILL.md) lesson, where a
   control-plane config apply took the cluster's API path down while every node read `Ready`.
3. **The post-apply health gate**, the unattended form of the seat's `/maintenance-window`. Before
   the apply the loop takes a baseline with `scripts/maintenance-window.sh snapshot`. That is the
   window's own probes: firing alert names, `sum(up)`, cilium's `10.96.0.1:443` apiserver backend
   on every agent, hard-failed pods and the node count. It is the same script with one set of
   verdicts, minus the CI probe (the box has no `gh`). An unreadable baseline is a probe failure:
   no apply, no stamp, and the next tick retries. After a successful apply the loop waits
   `MGMT_POSTCHECK_SETTLE` (180 s), then runs `compare` every 30 s until it gets a clean reading or
   900 s have passed. A clean reading gives `success … · post-check clean`. A regression still
   standing at the deadline sets **`management-apply` to `failure`** with the regressed probes
   named (`main: applied, POST-CHECK regressed: NEW firing alerts: …`). It also writes
   `/var/lib/mgmt/apply/post-check-failed`, which sets `mgmt_apply_post_check_failed` to 1 and
   fires **`MgmtApplyPostCheckFailed`** (`argocd/resources/mgmt-metrics/`, promtool-fixtured).
   **Nothing is reverted.** Under the rollout policy below the default is forward and a revert is
   a human commit. The sha is still stamped because the apply happened. The marker clears on the
   next clean post-check, or by hand (`rm` it) once the cluster is whole.
   **The loop passes the nodes it configured**: the plan's `$out.talos` side channel names them
   (`mgmt_talos_nodes`) and the check runs `compare <baseline> --node <n1,n2>`. A
   consequence-class alert whose every firing instance is pinned to one of those nodes is the
   apply's own fallout and does not fail the check — a control plane's static pod restarting
   with its kubelet (`ControlPlaneComponentRestarted`) is the usual one — and neither does an
   alert whose rule is labelled `scope: vendor`. The class, the pins and the label live in the
   script's header, §EXPECTED ALERTS. Still failing the check: the same alert on a node the plan
   did not configure, any name outside the class, lost scrape targets, a missing cilium backend,
   more hard-failed pods, a node gone, a box verdict worse than its baseline, and any probe or
   node context that could not be read. A known overlap: while
   master's head carries that `failure`, the github-exporter reads it as a standing refusal, so
   `MgmtApplyResidueStanding` would also fire if master stayed on that commit for 24 h.

Fixtures: `mgmt-policy-test` feeds synthetic plans through the loop's own digest. It covers
`no_reboot` allowed, `auto`/unset/unknown refused, a CP with the toggle off refused and on
allowed, create/delete/replace refused, an unknown role refused, seed images allowed, a VM change
outside, the post-check polling (clean, transient, still regressed at the deadline), and the
configured nodes reaching `compare --node`.
`maint-self-test` pins the `snapshot`/`compare` verbs and both non-blocking bins.

### Declared windows hold the apply loop

The box never applies in the middle of someone else's maintenance (a router move), whatever the
class (operator ruling). So a span that would plan first reads the live
[declared windows](glossary.md) — the same record and the same rule as the reconciler's WIP 1
(§MB4), applied to a root instead of a node — and while any holds it the tick **defers**: no plan,
no apply, no stamp, no status, one `DEFERRED` journal line naming the window ids, exit 0. A window
opened with `--admit-apply` (`agents/seat-window.sh`, `scripts/maintenance-window.sh`) does not
hold it; `--admit-reconciler` does not admit the apply. The loop opens no window itself (its
Talos bracket above is `snapshot`/`compare`), so it never holds itself; the reconciler's sync
windows do hold it. An unreadable record defers as a PROBE-FAIL. A span touching no `apply: true`
root still stamps. Mechanism and fixtures: `mgmt_apply_window_gate` in `mgmt/scripts/mgmt-lib.sh`,
`mgmt-policy-test`. Visibility: `mgmt_apply_deferred_window{,s,_unreadable}` →
**`MgmtApplyDeferredByWindow`** after 6 h (`argocd/resources/mgmt-metrics/`) — a deferral posts no
status and completes its tick, so neither `MgmtApplyResidueStanding` nor `MgmtApplyLoopStale` sees
it; an unreadable record also trips `MgmtApplyLoopStale`.

### Helm release applies — forward only, evidence-bracketed

The main root owns four substrate `helm_release`s (Cilium, Longhorn, argo-cd, argocd-apps;
[`dependency-upgrades.md`](dependency-upgrades.md) class 4). The ruling (operator, 2026-10-10,
"for now"): **the box MAY apply a reviewed helm bump — forward only, evidence-bracketed, stop and
alert on a bad verdict, never revert / retry / remediate** — nothing acts on a substrate failure
until breakage data exists. All four are rows; Cilium's admits **patch upgrades only**
(§[The Cilium row](#the-cilium-row--patch-upgrades-only) below): a Cilium minor or major stays an
attended, human-merged act — a human runs `scripts/helm-release-evidence.sh` under a window
([runbook](runbook.md) §"Class-6 bump: Cilium").

**What admits a release.** `policy/mgmt/plan-input.yaml` `apply_helm.main` — one row per release
(`address`, `cap_min` = the ⚓ lease's deadline, Longhorn's `engine_order`), codeowner-gated like the
rest of the file; the rows widen `mgmt_apply_allowed`, and `mgmt_helm_gate` (`mgmt/scripts/mgmt-lib.sh`)
narrows it again: the change must be an in-place `update` (`helm-action` — an install or uninstall of a
substrate release is human), a patch upgrade where the row says `bump: patch` (`helm-bump` — the chart
version moves X.Y.Z → X.Y.Z' with Z' > Z and the release's values stay as they are; a minor, a major, a
downgrade, a pre-release or a values change is human), and the ONLY change in the plan (`helm-not-alone`
— two changes in one window make both records worthless, and a second release would need its own
lease). Plan side channel `$out.helm`: address, release, namespace, from/to chart version and one word
on the values (`same`/`changed`) — never values. Two more row fields: `require_ok` names
[box verdict](#the-box-verdict--the-boxs-own-read-of-the-cluster) checks that must read `ok` before and
after, whatever the verdict's rank; `mode: shadow` (absent = on) runs the gate and every preflight
READ, journals them, and then refuses the release to a human (`helm-shadow`) as if it had no row — no
window, no lease, no apply, nothing created in the cluster. A shadow row widens the allowlist only
for a plan whose **single** change is that release (the plan the shadow read is about): beside any
other change its address is outside the allowlist, as before the row, so the whole plan is refused —
`apply_split` below never applies the rest of such a plan, and a VM recreate beside it stands down
(`mgmt_apply_allowed`; the gate repeats it as `helm-shadow`, a rule `mgmt_split_step` does not take
apart). The sentinel's PR comment says so too: a
release the gate or its row's mode keeps from the box reads "inside the apply allowlist, but the box
will NOT apply it after merge", never "the box applies after merge" (`mgmt_helm_apply_note`).

**A mixed plan is applied in steps (`apply_split`, operator 2026-12-10).** The rule is unchanged — one
release, alone, per bracket — but a plan that fails ONLY `helm-not-alone` no longer waits for a human
where `roots.<root>.apply_split: on` (set for `main`; absent = off = the old refusal): no later commit
can un-mix such a plan, so the refusal only [ratchets](#a-standing-refusal-is-a-third-verdict-shape).
The loop takes ONE step per tick (`mgmt_split_step`): while the plan changes anything besides helm
releases, the step is **everything except the releases**; once only releases are left (two or more), it
is **the first release by address, alone**. A step is a re-plan of master through the same
`mgmt_plan_root`, with the held-back releases passed as `-exclude`, into its own file
(`plan-<root>-step.bin`); its changed set must EQUAL the expected one (`mgmt_split_scope_ok` — tofu
excludes an excluded resource's dependents too, and a scoped plan can hold more or fewer addresses than
were named), else the loop refuses with `helm-not-alone and the split is not clean (<n> expected, <m>
planned)`. The scoped plan then goes through the same allowlist, Talos gate, helm gate and STOP marker
as any plan, and through the same bracket (the health baseline + post-check for a Talos step, this
section's bracket for a release). **A step never stamps and ends the tick** — like the
[runner verb](#non-talos-vms-the-runner-verb), the next tick re-plans master from scratch, and the last,
unscoped apply (the one release left, alone) is the one that stamps. What halts it: a failed scope
check or gate (a refusal, as ever); a bad helm verdict (the STOP marker refuses the next release); and
a step whose Talos post-check regressed — the loop then refuses the rest of the sequence (`split halted
— the previous step's post-check regressed`) instead of applying the release five minutes later, until
a human has read it and removed `$ADIR/post-check-failed` and `$ADIR/refused-rev`. Any hit of another
rule (`helm-action`, `helm-not-listed`) refuses as before, and a pending runner-VM recreate is taken
first (it exits the tick before the helm gate is read).

**The bracket** (`mgmt/scripts/mgmt-helm.sh`, sourced by `mgmt-apply.sh`):

1. **Preflight refusals** — a refusal posts `failure` and waits for a new commit or a human, like any
   other (`refused-rev`): `helm-live-drift` — the running release is not what the box last applied
   (status not `deployed`, revision, chart or user values ≠ the STATE FILE's `metadata`, compared as a
   hash; the refreshed plan cannot answer this, its `before` already reads live); for Longhorn also
   `lh-settings-drift` (a declared `defaultSettings` key ≠ its live Setting; a per-engine value
   `{"v1":"2","v2":"2"}` matches a scalar 2), `lh-volume-unhealthy` (faulted/degraded, or attached and
   not healthy); for a row with `require_ok`, `verdict-not-ok` (a named box-verdict check is not `ok`; a
   verdict that could not run is a read failure, retried next tick); for Cilium `cilium-unsettled` and
   `cilium-preflight` (§The Cilium row); and for Longhorn `lh-backup` — **a fresh restore point** (Longhorn refuses downgrades, so restore IS
   its rollback, [`longhorn-backup.md`](longhorn-backup.md)): an on-demand Backup of every daily-class
   volume on the backup Garage (the §Restore recipe; label `homelab.io/restore-point: fu301`) plus
   `scripts/pg-backup.sh now`. The long half runs off the loops' shared lock; the saved plan is the
   guard (tofu refuses it if the state serial moved).
2. **Begin** — a declared window (`agents/seat-window.sh`, by `mgmt-apply`: the reconciler waits it out,
   the responder graces the roll's alert names), the ⚓ upgrade lease `agent-coordinator/upgrade-lease-tofu-helm-<release>`
   (subject `tofu/helm_release.<name>` — here the BOX is the ADR-150 actor: it arms, verifies and
   deletes), the [box verdict](#the-box-verdict--the-boxs-own-read-of-the-cluster)'s
   baseline (DOWN or unrunnable = no apply), the evidence `before` + timeline.
3. The apply — the loop's own `tofu apply <plan>`.
4. **Longhorn engines.** `concurrent-automatic-engine-upgrade-per-node-limit` is 0, so a chart upgrade
   moves no volume. The box moves them one at a time to the manager's `--engine-image`, least valuable
   disk class first (`engine_order`: scratch → none → bulk → slow-bulk → std; an unnamed class last),
   each waited to the new image and back to its old robustness; the first that does not come back stops it.
   **The wait is bounded at 60 min per volume** (`HELM_ENGINE_TIMEOUT`, ≈2× the first breakage record
   below): one patch, then reads only — Longhorn's own retry converging inside the bound is a pass,
   logged with what the box saw meanwhile; waiting on the substrate is not the box acting on it.
   **Longhorn's read is not the consumer's** (the second breakage record below): after an ATTACHED
   volume converges, the box reads the pods mounting its PVC (Longhorn's `kubernetesStatus` names it;
   the pod list comes from the kube API with the box's own kubectl) against a baseline taken just before
   the patch. Every pod must stay Ready, the same pod (uid), with no restart, for 2 min
   (`HELM_CONSUMER_SOAK`); a restart, a replaced or vanished pod, or a container waiting in
   `CreateContainerError`/`CrashLoopBackOff`/`RunContainerError` is an immediate STOP before the next move,
   and NotReady is waited up to 15 min (`HELM_CONSUMER_TIMEOUT`), reads only. The FAIL line names the
   volume and the pod. **A 1-replica attached volume is never moved live — the box moves it OFFLINE
   through a HOLD** (`helm_lh_offline_move`, 2026-10-11; until then it was refused — "attended engine
   move required" — the conservative reading of the 2026-10-02 ruling, replaced by the operator's
   direction that the box and ArgoCD do these on their own). No second replica carries the frontend
   through a live move, and that is the shape that broke twice. The hold is the recovery the seat ran
   by hand on garage-1, step for step: **cordon the replica's node → delete the pod(s) mounting the PVC
   → wait `detached` (≤ 5 min, `HELM_HOLD_TIMEOUT`) → patch → uncordon → wait the replacement whole.**
   It works because every 1-replica consumer here is zone-pinned — the garage StatefulSet and the CNPG
   clusters carry a *required* pod anti-affinity on `topology.kubernetes.io/zone` and each zone is one
   node — so the replacement pod has nowhere to schedule while the node is cordoned, and the kube
   attach/detach controller releases the volume (garage-1: detached 10 s after the delete, Ready 33 s
   after the uncordon). The hold never touches the workload object (no scale, no spec patch): ArgoCD
   sees nothing to self-heal, and a pod delete is the restart its controller handles anyway (a CNPG
   primary fails over). Siblings move together: every plan volume the held pod mounted (garage's data +
   meta) is patched inside the one hold, and skipped at its own turn. Preconditions, each a FAIL with
   nothing touched: a consumer pod with no controller, a pod not on the replica's node, no consumer pod
   on record (a UI/API attachment), the node already cordoned (someone else's hold). Two aborts
   RELEASE the hold (uncordon) with nothing patched: a replacement pod scheduled on another node (the
   workload is not pinned — attended), or no `detached` inside the bound. After the patch the uncordon
   runs on every path, then the release wait: as many pods mounting the PVC as were held, all Ready, no
   restart, no crash/create error, for the 2-min soak, bounded at 15 min — a FAIL there is the pod
   named, the engine already moved. An unreadable replica count is still REFUSED before the first
   patch (`REFUSE <vol>: replica count unreadable attached`) — the box cannot tell live from offline. A
   DETACHED 1-replica volume moves offline without a hold, as it always did.
   **The moves run in their OWN bracket and unit** (since 2026-10-10 night — the first run held the apply
   tick for hours and hit the unit's 5 h cap): the apply tick only notices v1 volumes off the manager's
   engine and `systemctl start --no-block mgmt-helm-engines.service` (`mgmt/scripts/mgmt-helm-engines.sh`,
   its own clone, `TimeoutStartSec=infinity`, `restartIfChanged = false`); the chart bracket (items 1–3,
   5) confirms the chart roll alone. **Its lease renews on PROGRESS**: one move budget = the 60-min wait
   + the settle/verdict tail; begin sets `expected-end` = now + one budget and fixes `max-end` = now +
   moves × 60 min + the tail; each CONVERGED volume renews `expected-end` = now + one budget, never past
   `max-end` (the window renews with it). No convergence, no renewal: a hung or killed run's lease runs out
   within one budget and the lease loop's `forward_only` fires `MgmtHelmApplyStopped` — the ADR-150
   dead-man unchanged; renewal is ADR-150 (2)'s own "renewals never pass `max-end`".
5. **Verdict** (`helm_cluster_verdict`): the evidence `verdict` verb AND the box verdict (FU-302),
   both Prometheus-free. The evidence rules compare after against before: every release `deployed`;
   the applied release rolled (observed = generation, ready = updated = desired) with every pod Ready;
   BGP established ≥ before; no Longhorn volume newly faulted or more degraded; Healthy Applications
   ≥ before and none newly Degraded/Missing. The box verdict is polled (`mgmt_verdict_poll`) until it
   ranks no worse than its baseline — and, for a row with `require_ok`, until every named check reads
   `ok` (the rank alone passes degraded → degraded: Prometheus not ready before, a BGP session down after). It REPLACED the maintenance-window `compare` (the declared swap,
   2026-10-10): drill 1 stopped a clean roll on a Prometheus alert name (`GithubRateLimitLow`, GitHub's
   API quota), and a cone-scope of alert names (#2459) was the interim. **Good** → lease deleted, window closed, `management-apply` success
   "helm verdict clean". **Bad** (or an errored apply) → **STOP**: the lease and the window are KEPT,
   `/var/lib/mgmt/apply/helm-stopped` refuses every later helm apply, `mgmt_apply_helm_stopped` →
   **`MgmtHelmApplyStopped`** (critical, triage none — no agent acts on a substrate failure). The sha
   is still stamped (the apply happened). Nothing reverts.

**The record** leaves the box for the **backup Garage LXC** (`s3://helm-evidence/<utc>-box-<release>-<version>/`,
192.168.2.73, the bucket's own key in the env file — [`longhorn-backup.md`](longhorn-backup.md) §The
target), never the in-cluster Garage: a record of a broken substrate must outlive the substrate.
`helm-release-evidence.sh upload` is the one writer (the jail's attended `run` uploads the same way).

**The lease loop** reads a `tofu/` subject past its deadline as outcome **`forward_only`** (§MB5): no
revert PR, ever; counted each tick → the second arm of `MgmtHelmApplyStopped` (the box that died
mid-bracket and never wrote a verdict). **Clearing a stop**: read `summary.txt`, then `rm
/var/lib/mgmt/apply/helm-stopped`, `kubectl -n agent-coordinator delete cm upgrade-lease-tofu-helm-<release>`,
`devbox run maint -- close --id <window>`. The unit's `TimeoutStartSec` is 5 h for this bracket.
**Resume.** A STOP inside the engine moves leaves the chart applied and volumes on the old engine. On a
tick whose master is already applied, with the longhorn row present and no marker, the apply tick starts
the engines unit again (`helm_lh_engines_run`: window, lease, verdict baseline, the remaining moves in
order, verdict) — so clearing the stop IS the resume. The box never resumes itself while the marker
stands. **A stale lease is a STOP, not a wedge:** any bracket that finds its release's lease still
standing reads it — live (inside `expected-end`) = in flight, not begun; PAST DUE = its actor died or
stopped unconfirmed → the marker is written naming the lease (`MgmtHelmApplyStopped`), so a killed run
never leaves the loop refusing quietly every tick. One documented clear covers both: marker + lease.

**Breakage records — the data the 2026-10-02 ruling waits for** (one dated line each; the record is the
detail):

- **2026-10-10, longhorn 1.12.0 → 1.12.1, first engine move** — `meta-garage-2` (garage ns, 1 replica,
  attached, no disk selector) patched 17:47Z; its new replica died at 17:48:23Z with `bind: address
  already in use` on the volume's unix socket; the box's 900 s bound STOPPED it (18:28Z verdict, nothing
  reverted); Longhorn replaced the replica at 18:18:23Z and converged by itself (≈31 min) — read at
  19:10Z: engine + replica v1.12.1, healthy. Result: the bound became 60 min (this section, item 4).
  Record: `s3://helm-evidence/20261010T174318Z-box-longhorn-1.12.1/` (`breakage.txt` beside it).
- **2026-10-10/11, longhorn 1.12.1, the resumed engine moves: a CONSUMER outage behind a converged read**:
  `meta-garage-1` (garage ns, pvc-55869afd, 1 replica on m70s, attached, consumed by `garage-1`) logged
  `ok` (converged in 1839 s, healthy). Its frontend nevertheless served ENODATA (err 61) on every read and
  write, and the `garage-1` container segfaulted at 21:03:58Z. Garage has been at 2/3 since. The
  per-move check read only Longhorn's `currentImage`/robustness, so the box kept moving the remaining
  volumes and noticed only at the final verdict (STOPPED 00:23Z 10-11, argocd Healthy 80 → 79, garage
  Progressing). The replica dir was reused (data on disk; a frontend/engine fault, not an empty replica).
  **Read of the fault** (the engine instance-manager log on m70s): the live upgrade replaced the engine
  process at 21:03:13Z (`InstanceReplace`, "Upgrading frontend" over the volume's unix data socket with
  the OLD replica process as its only backend), the old replica process was shut down at 21:03:43Z and
  the old engine hung up — the one-replica live move has no second backend to carry the frontend across
  that hand-off, and the frontend came out serving ENODATA. **Recovery (seat, 2026-10-11 06:30Z, window
  `m70s-1791700208-1245`):** cordon m70s + delete the stuck pod → both garage-1 volumes `detached` in
  10 s (the replacement pod Pending, unschedulable: required zone anti-affinity, one node per zone) → a
  manual `longhorn-api` attachment ticket + `blkid` and `xfs_repair -n` through the CSI plugin pod on
  m70s: both XFS superblocks intact, the meta filesystem clean (the kubelet's `mkfs.xfs` attempts had
  failed on the first write and overwritten nothing) → ticket removed, uncordon → garage-1 Ready 33 s
  later, `garage status` 3/3 healthy, resync queue draining. Result: the per-move consumer check
  (#2490), and the HOLD — the box's offline move of a 1-replica attached volume, item 4 (the refusal
  #2490 added stood for one night). Record: the run's `s3://helm-evidence/` entry.

**Observability ruling (operator, 2026-10-11).** Progress and
outcome of a box-run apply are read from **cluster truth** — Longhorn's EngineImage reference counts and each
Volume's current vs declared engine image (kube-state-metrics customResourceState), helm release secrets,
Application health — never from the box's own metrics: the box can be mistaken about itself (the apply loop
logged "starting" the engines unit every tick while it was running, #2495), and a box that disappears for
24 h must leave alerts that still work. The box's `mgmt_*` series carry **lifecycle only** — started,
working, stopped on something — and, above all, WHICH applies are in flight when several PRs merged close
together. The in-flight record already lives in the cluster (the ⚓ leases, MB5); what did not survive the
box was their evaluation (`mgmt_lease_active`/`_expired` are box textfile metrics) — hence the cluster-side
lease reader (MB5). The record stays off the box (the backup Garage + the `management-apply` commit status).

#### The Cilium row — patch upgrades only

Cilium was out of the box's rows by ruling alone (operator 2026-10-10: class 6, attended), not by a
mechanism the bracket lacked: the box sits outside the change's cone
([`dependency-upgrades.md`](dependency-upgrades.md) §the dependency-cone rule) — the kube API through
the Talos-owned CP VIP on L2, `kubectl exec` through the kubelet, the window and the lease as
ConfigMaps, the record on the backup Garage LXC — so none of its reads or writes ride the network it
changes. The ruling of 2026-12-27 hands it Cilium's **patch** upgrades; a minor or major keeps the
attended path, because that is where the upgrade notes, the Gateway API CRD set and the vendored CRD
schemas move ([runbook](runbook.md) §"Class-6 bump: Cilium"). The row
(`helm_release.cilium`: `bump: patch`, `require_ok: [cilium-backend, bgp]`, `cap_min: 60`) and what it
adds to the bracket above:

| Step | What the box does | Stops as |
|---|---|---|
| gate | `helm-bump`: only `X.Y.Z → X.Y.Z'`, `Z' > Z`, values untouched | refused — a human, in a window |
| preflight | `verdict-not-ok`: **every agent holds the `10.96.0.1:443` apiserver backend** (`cilium-backend` — [FU-258](spikes/cilium-apiserver-restart-backend-loss.md)'s gate, maintenance-window probe 3, one home) and every BGP session is established (`bgp`) | refused |
| preflight | `cilium-unsettled`: the agent DaemonSet is at rest (generation observed, desired = updated = Ready) | refused |
| preflight | `cilium-preflight`: upstream's pre-flight check for the NEW version — the chart rendered with `preflight.enabled`, from the state file's repository and `k8sServiceHost`/`Port`: a DaemonSet that pulls the new images on every node, a Deployment that validates the live policies. Created, waited whole (≤ 10 min, `HELM_CILIUM_PREFLIGHT_TIMEOUT`; as many Ready pods as there are agents), deleted on every path. If any object of that manifest already exists, nothing is created and nothing deleted | refused |
| begin → apply | the bracket as for any row: window, ⚓ lease `upgrade-lease-tofu-helm-cilium`, box-verdict baseline, evidence `before`, `tofu apply` (helm waits the DaemonSet roll, `maxUnavailable: 2`) | STOP on an errored apply |
| verdict | the evidence verdict (every Cilium workload rolled and Ready, BGP established ≥ before) and the box verdict no worse than its baseline **with `cilium-backend` and `bgp` reading `ok`** | STOP: lease + window kept, `MgmtHelmApplyStopped` |

Nothing here remediates: a backend an agent lost in the roll is a STOP, and the `rollout restart
ds/cilium` that recovers it (FU-258) is a human's — as is any rollback (`git revert` of the version
line, then the attended path). **The row ships `mode: shadow`**: a merged Cilium patch bump is gated
and read, the result journalled (`journalctl -u mgmt-apply`: `helm preflight clean` or the refusal
lines), then refused to a human exactly as before. In shadow the pre-flight DaemonSet is not created
(shadow writes nothing), so that step first runs live in the first `on` run. The operator flips the
row to `on` after a clean shadow read of a real bump; the flip commit is itself a master move, so the
box re-plans and takes the pending bump on that tick — which makes the first `on` run an attended one.

### The box verdict — the box's own read of the cluster

The box's go/no-go reads of the cluster must not all ride Prometheus: Prometheus rides a Cilium
BGP VIP the router carries, so those reads go blind exactly when the cluster or the router has a
bad day. The operator's ruling: **no out-of-band notification** — "if I am home I will notice,
otherwise it burns until I get home" — but the box needs its OWN verdict for its OWN gates. That
is [⚓ the box verdict](glossary.md): `mgmt/scripts/mgmt-verdict.sh`
(jail: `devbox run mgmt-verdict [-- --format text] [-- --prom <url>]`; box, FU-305's tool rule — no devbox:
`MGMT_BOX=1 bash /var/lib/homelab/mgmt/scripts/mgmt-verdict.sh --format text`), one JSON object —
`{verdict: ok|degraded|down, reasons[], checks[{check, status, reason, detail, items}], sources}` —
and exit 0 ok · 2 degraded · 3 down · 1 could not run. The script's header is the rule table (one
home); in short, worst read wins and "could not look" is never ok:

| Read | Path | Worst it can say |
|---|---|---|
| `kube-api` — `/readyz` through the kubeconfig's server, the CP VIP `192.168.2.50` | L2 | down |
| `talos` — `talosctl version` to every node `machines.yaml` declares (a `reconcile` key) | L2, no kube | down (CP quorum lost), else degraded |
| `nodes` — Node Ready | kube API | degraded |
| `cilium-backend` — [maintenance-window](../scripts/maintenance-window.sh) probe 3, **sourced** (one home) | kube exec | degraded |
| `bgp` — `cilium-dbg bgp peers` in every agent | kube exec | down (no session anywhere), else degraded |
| `vips` — LAN HTTP connect to every `bgp=advertise` LoadBalancer VIP; list cached for an API outage | **the router** | down (none answers), else degraded |
| `prometheus` / `alertmanager` — `/-/ready` | the router | **degraded, never down** — the verdict outlives them |
| `argocd` — Application health summary (Degraded/Missing) | kube API | degraded |
| `pods` — probe 4, hard-failed pods | kube API | never judged (`info`; a bracket diffs two verdicts) |

Everything but `vips` and the readiness pair is L2 from the box, so the verdict answers through a
router outage too — ADR-152's premise (the router's revert must be local; the box's reads must not ride it).
A kube-dependent read is `skip` (`kube-api-down`) while the API is down: the cause counts once.

**Where it gates — and whether it replaces or ANDs the Prometheus read:**

| Gate | How the verdict is used |
|---|---|
| `mgmt-apply`, every span that would plan | **ANDed with the window gate**: DOWN defers exactly like a window (no plan/apply/stamp/status, exit 0, `mgmt_apply_deferred_verdict` → **`MgmtApplyDeferredByVerdict`** after 2 h, `triage: dig` — standing alone it is the box disagreeing with Prometheus); a verdict that cannot run defers as PROBE-FAIL; degraded proceeds |
| `mgmt-apply`, the Talos bracket's post-check | **ANDed** with `maintenance-window.sh compare` (alerts + `sum(up)` from Prometheus, cilium/pods/nodes from kube): a clean reading also needs the verdict no worse than its fresh baseline (ok < degraded < down < could not run); a DOWN/unrunnable baseline refuses the apply. Prometheus stays required — a Talos apply with observability blind is not one the box takes alone |
| `mgmt-reconcile`, before any sync | **ANDed** with `MgmtRolloutDifferential` from Prometheus (rollout on only; unreadable = halt): DOWN or unrunnable refuses the sync (node pending, retried next tick), switch on or off; degraded proceeds (the verb's floors and the workload-health hold judge the finer grain); never on a revert rollout (the differential's carve-out). With Prometheus unreadable the differential still halts |
| the helm bracket (`mgmt-helm.sh`) | **Replaces** the Prometheus read: the evidence verdict + the box verdict polled no worse than its begin baseline; a DOWN/unrunnable baseline refuses the apply (§Helm release applies). A row's `require_ok` reads single checks of the same verdict: each must be `ok` in the preflight (else refused) and in the final poll (else STOP) — Cilium's row names `cilium-backend` and `bgp` |
| `mgmt-lease` (ADR-150, §MB5) | **not wired, by design**: an expired lease has one meaning, and a verdict would make the dumb box smart. The CONFIRM is the in-cluster PostSync hook, which reads Prometheus `/-/ready` because the subject IS Prometheus |

**What the helm bracket calls** (`helm_cluster_verdict`, §Helm release applies): at begin `vbase=0;
mgmt_verdict >"$d/box-verdict-before.json" || vbase=$?` (DOWN/unrunnable = no apply), at the end
`mgmt_verdict_poll "$vbase" "$d/box-verdict-after.json" "<the row's require_ok>"` — rc 0 no worse (and
the named checks `ok`) within `MGMT_POSTCHECK_TIMEOUT`, rc 2 + one finding line. From a shell: the CLI above,
exit ranked by `mgmt_verdict_rank` (`mgmt-lib.sh`).

**Last proven: 2026-10-10 on the box** (PR #2452): `ok` — 13/13 Talos, 13/13 Ready, 26/26 BGP
sessions, 26/26 VIPs, 80 Applications Healthy — while Prometheus agreed; with `--prom`/`--am`
pointed at a dead port the verdict read `degraded` naming only those two, every direct read still
`ok`; with a kubeconfig pointed at a dead port it read `down` (`kube-api`), Talos still 13/13 and
the VIPs still 26/26 from the cache. The gates themselves have met no real DOWN yet. Fixtures:
`mgmt-verdict-test` (fake kubectl/talosctl/curl, inside `mgmt-policy-test`), the reconciler's
verdict cases in `mgmt-reconcile-test`, the post-check's in `mgmt-policy-test`, the alert in
`mgmt-metrics.promtool-test`.

### Ansible applies — Matchbox first

The box is the ONE ansible applier outside ArgoCD (operator ruling 2026-10-26), in
[ADR-152](adr.md)'s program order — Matchbox first (near-zero cone: nothing reads it until the next
netboot), then the router's BACKUP (ROADMAP §Deploy paths step 3). A merged `ansible/matchbox*.yml`
/ `group_vars` / role change is applied by the bracket below; nobody re-runs the playbooks by hand.

**What admits a group.** `policy/mgmt/plan-input.yaml` `apply_ansible.<group>` — codeowner-gated, read
from master like the rest of the file: `plays` (in order), `paths` (bash case globs over the span's
files — every commit's, `git log --name-only`, as for the roots), `mode` (`shadow` | `on`, the
operator's toggle), `hosts`, `cap_min` (the ⚓ lease's deadline), `window_alerts`, `health`. A span
touching a group's paths runs it behind every gate a root has — the declared-window gate (FU-300) and
the box verdict (FU-302) first, `refused-rev` on a refusal, the `management-apply` status — after the
tofu roots, off the loops' shared lock (no tofu state is touched).

**The bracket** (`mgmt/scripts/mgmt-ansible.sh`, sourced by `mgmt-apply.sh`; the helm bracket's shape):

1. **Toolchain** — ansible-core as the clone's `devbox.lock` pins it, read as DATA (`mgmt_lock_tool`,
   §Two pins — devbox never runs in a gate loop; a bad lock refuses this group with its reason).
2. **Target** — `--check --diff` of every play at master. changed=0 everywhere → live already IS master
   (a hand converge, or a no-op change): nothing to apply, status success (`backup-only` runs as `on` here, so
   the router row posts it too — that success is what ends the group's standing refusal for
   `MgmtApplyResidueStanding`), the group's confirmed sha
   advances. The diff hunks go to the journal.
3. **Drift — the preflight refusal.** The same plays at the sha this group was last CONFIRMED at
   (`$ADIR/ansible-confirmed-<group>` — an OBSERVATION, written in any mode by every check that read
   live == a declaration: a clean target (= master), a clean drift read (= that sha), a confirmed
   apply; the previous master when there is none) run `--check` from a
   throwaway worktree. Anything but changed=0 refuses to a human: `ansible-live-drift` (live already
   differs from what was declared before this span — the `helm-live-drift` analogue: the box never
   applies on top of a state nobody declared), `ansible-check-failed` / `ansible-unreachable` (could
   not look is never clean). Reading against the CONFIRMED sha rather than the bare previous master is
   what lets a shadowed span stay correct: a change the box only shadowed is not live, so the next
   span reads it as pending, not as drift — and the flip from `shadow` to `on` applies it. A human converge clears a drift refusal: the next span's
   target check reads changed=0.
4. **Begin** — a stale lease of this group is a STOP (its actor died); a declared window
   (`agents/seat-window.sh`: the reconciler and the apply loop wait it out — a netboot reinstall never
   races a Matchbox converge) and `agent-coordinator/upgrade-lease-ansible-<group>` — the group key with `_` → `-`, an RFC 1123
   name (`ans_lease_name`: `garage_backup` → `upgrade-lease-ansible-garage-backup`) — (subject
   `ansible/<group>` as written, from = the confirmed sha, to = master, `expected-end` = begin + `cap_min`).
5. **Apply** — the plays the target `--check` MEASURED as changed, in order, each under
   `MGMT_ANSIBLE_TIMEOUT` (900 s); the rest are converged by that read (a 0-diff DHCP script would still
   wipe and re-add — the first BACKUP converge restarted Kea on the standby for nothing).
6. **Confirm** — a second `--check` is changed=0 AND the row's `health` passes (Matchbox: HTTP `:8080/`
   and the iPXE entry script answer, `matchbox` + `dnsmasq` `active` on the LXC over the play's own ssh;
   the ipxe play's own TFTP verify already ran inside the apply). Good → lease deleted, window closed,
   confirmed sha = master, status success. Bad, or an apply that failed → **STOP**: lease and window
   KEPT, `/var/lib/mgmt/apply/ansible-stopped` refuses every later ansible apply (shadow rows still
   evaluate), `mgmt_apply_ansible_stopped` → **`MgmtAnsibleApplyStopped`** (warning, `triage: none`;
   second arm: the lease loop's outcome `ansible_stopped` — a box that died mid-bracket). The sha is
   stamped (the apply happened). Never a revert, never a retry.

**Shadow** (`mode: shadow`, and every row while the loop itself is SHADOW): steps 1–3 and the would-be
apply in the journal (`[shadow] ansible matchbox: would apply …` / `would REFUSE — …`), the metrics, no
lease, no window, no status; the span still stamps. Metrics (textfile, job `mgmt-node`):
`mgmt_apply_ansible_last_run_timestamp_seconds{group,mode,outcome}` (converged | shadow | applied |
refused | stopped) and `mgmt_apply_ansible_would_change{group}`. **Clearing a stop**: read the record
(`ansible-stopped` names the dir under `/var/lib/mgmt/apply/ansible/`: `summary.txt`, one log per play
and phase), then `rm /var/lib/mgmt/apply/ansible-stopped`, `kubectl -n agent-coordinator delete cm
upgrade-lease-ansible-<group>` (the group key with `_` → `-`: `upgrade-lease-ansible-garage-backup`), `devbox run maint -- close --id <window>`.

**The standing-refusal re-read.** Every group refusal whose truthful end is the group reading clean —
`ansible-live-drift`, `ansible-check-failed`, `ansible-unreachable`, `ansible-pair-unhealthy`, a runner or
toolchain the box could not start, a STOP (read only once a human cleared the marker and lease) — arms
`$ADIR/ansible-reread-<group>`. Never the security boundary (subject `stage 1`) or a policy fault (subject
`policy`): both are span verdicts, ended by a newer evaluated commit or the human stamp. On an IDLE tick (master applied, or the loop waiting on THAT group's
refusal at the current sha — `refused-desc` names the refusing subject), outside declared windows and off the shared lock, the loop re-runs ONE
armed group's target `--check` at most every `reread_min` (row knob, default 60) through the bracket
itself (`ans_reread` → `ans_bracket` with `ANS_REREAD=1` and an empty span): clean → step 2's clean
branch (confirmed sha = master, `ansible <group>: live matches master …` posted — in every enforcing mode,
`backup-only` included); still dirty → nothing posted, the group's metric refreshed. Skipped while
`ansible-stopped` or the group's lease stands. In the waiting case a clean read also lifts `refused-rev`,
so the next tick runs the span on. This is what ends a hand-converged refusal within the hour instead of
at the next span that happens to touch the group.

**The belt sees what the loop does not look at.** The loop only reads a group when a span touches its
paths; a hand edit on the LXC between merges is the belt's: `check_ansible` (§MB2) runs every play of
every `apply_ansible` group in `--check` beside the router's — one play list, the policy's — so live
drift on Matchbox reads `drift` on `matchbox-lxc` (`MgmtBeltCheckFailing`).

**The plays must be check-clean.** `--check` is the diff, so a role that reports `changed` on
every check run (a download into `/tmp`, a `get_url` without a checksum, a mask on a package that
is already gone) refuses itself on the box (`ansible-check-failed`); the fix is in the role.

**Last proven: 2026-10-26** — the shadow tick on #2948, then the first unattended apply on #2950:
window + lease opened, 3 changes applied, confirm `--check` clean, health ok, lease deleted,
window closed, `management-apply` success. No Matchbox span has needed an apply since
(`mgmt_apply_ansible_last_run_timestamp_seconds{group="matchbox",outcome="applied"}` still reads
that run, 2026-11-12).

**Credentials.** Nothing new: the Matchbox plays ssh as root with the Proxmox seed key — the jail's
`~/.claude/homelab-pve-ssh/id_ed25519`, the box's provisioned copy `/var/lib/mgmt/pve-ssh/id_ed25519`
(`PVE_SSH_KEY` on the apply and belt units; `ansible/group_vars/matchbox.yml` defaults to the jail path).

**The second group: the backup Garage LXC** (`apply_ansible.garage_backup`, `mode: on` from the start —
operator 2026-12-13, the first merge attended). Same bracket, same ssh identity
(`group_vars/garage_backup.yml` reads `PVE_SSH_KEY` as matchbox's does), one play
(`ansible/garage-backup.yml`). Its version is the in-cluster Garage's (`scripts/vendor-garage-chart.sh`
rewrites it, `ci` reds a split — [`dependency-upgrades.md`](dependency-upgrades.md) class 19), so a
Garage bump is one span for both. Two differences from Matchbox: the role snapshots the metadata under
the running binary before a binary change (a minor can be one-way; the copy lands in
`/var/lib/garage/pre-upgrade/`), and the restart gaps the S3 target for Longhorn and CNPG for seconds,
so the window graces `LonghornBackupTargetDown` and `GarageBackupMetricsAbsent`. Confirm = a second
`--check` changed=0 + `:3903/health` + the `garage` unit. `GarageBackupVersionSkew` is the belt behind it.

### Router config converge — the rolling path

The same bracket, a second `apply_ansible` row (`opnsense`), with the four router differences ADR-152
names made mechanical: the CARP BACKUP first (`mode: backup-only`), then — in the same bracket, only once
the BACKUP part confirmed — the MASTER through CARP maintenance (the row's `master:` key, [below](#the-master-step)).
What it adds to §Ansible applies:

- **The target is the CARP BACKUP, read live** (`target: carp-backup`): every router node in
  `ansible/router-nodes/inventory.yml` answers `diagnostics/interface/get_vip_status` for the row's
  `vip` (`.1`); exactly one MASTER and one BACKUP or the span is refused (`ansible-pair-unhealthy` —
  a node down, INIT, two MASTERs). Never a static name: after a failover the OTHER node is the canary.
  Every play runs `--limit <backup>`; `backup-only` is the only non-shadow mode a `carp-backup` row
  admits, and the MASTER is reached only by the MASTER step.
- **The BACKUP must hold its own config.** OPNsense's XMLRPC config sync (`core/hasync`
  `synchronizetoip`) would overwrite a BACKUP-only converge from the un-converged MASTER at the next
  sync, and ADR-152 (3)'s canary would read the MASTER's config. Read 2026-10-26 on both nodes:
  `synchronizetoip` empty, no sync items — pfsync (state) only, config is per node (the box converges each
  node itself; by hand it is `opnsense-router-node.sh converge <node>`). The read is a refusal on every run: sync
  switched on refuses the span.
- **The plays** are the router plays the box may run (`bgp`, `unbound`, `haproxy`, `system`) plus the
  DHCP API scripts (`opnsense/dnsmasq-dhcp.py`, `opnsense/kea-dhcp.py`), whose new `OPN_CHECK=1` is their
  `--check`: a read-only diff and an ansible-shaped recap line. The scripts run under the node's
  `scripts/opnsense-router-node.sh script-env <node>` (converge's own rule: a LIVE node serves Kea with
  the pair's HA peers). A script WITHOUT `OPN_CHECK` support is never run in a check phase — it would
  ignore the flag and write (the first jail smoke did exactly that, below).
- **The security boundary is a path policy** (ADR-152 (4); the program's one open fork, **ruled
  2026-10-26: the sentinel's `deny_paths` shape, per row, in the policy file** — one home, read from
  master, codeowner-gated — over a role-level list in the applier): the row's `deny_paths` name the
  WAN-firewall + port-forward surface (`opnsense/tuya-egress.py`: filter + `d_nat` rules), WireGuard,
  ACME + ddclient (the DNS credentials), the API users and CARP (pair mechanics, and a password the box
  does not hold). A span touching one is refused to a human (`stage 1: security-boundary (ansible <group>)`
  — subject `stage 1`, because it is a verdict on the SPAN like the sentinel's `deny_paths`, so it ends with
  the human apply's stamp, never with a read of the row's plays, which exclude the denied ones), whatever else it
  holds; those plays are not in the row's list either. One WAN rule IS box-converged, by decision (2026-12-29, #5642): the `opnsense-system` role's `opnsense_nosync_rules` may pass WAN-**out** (outbound TCP 443 with `no-sync`); the role asserts every entry is `lan`/`in` or `wan`/`out`, so the list cannot open WAN inbound — that stays the human's. A `group_vars/opnsense.yml` edit to one of those
  plays' values selects the row and converges nothing (the plays that read it are not run) — the human
  path stays `opnsense-router-node.sh converge`.
- **The revert is LOCAL, armed before the apply** (ADR-152 (2)): after the window and the lease, the box
  ssh-es to the BACKUP (the seed root key = the pve key) and copies the live `/conf/config.xml` aside
  (`/conf/box-revert.xml`, plus the config-history head in `/root/box-revert.log`), then starts a sleeper
  ON THE NODE: unless cancelled within `revert_min` (30), it restores that copy and reboots the node — a
  BACKUP reboot is the pair's proven move, and it comes back BACKUP (its skew) on the pre-apply config.
  No arm, no apply. Confirm good → the box cancels it; anything else → STOP and the restore fires by
  itself: the revert, by construction, needing nothing from the box (whose own path rides the router).
  The box's ⚓ lease (`cap_min` 45) is the OUTER timer. Not reboot-proof (the FU-308 dead-man's shape):
  a node that reboots mid-bracket comes up on the converged config with nothing armed, which the
  confirm then reads. Why not the history API's `revert_backup`: it rewrites `config.xml` and applies
  nothing (`BackupController::revertBackupAction` — `restoreBackup` + `save`); the reboot is what makes
  the restored config the running one. **Rehearsed on the test VM 9110 (2026-10-26, the real functions):**
  armed 90 s → an Unbound host override added via the API → 21:48:12Z `FIRED … restoring … rebooting`
  → API back, the override gone; armed 600 s → cancelled → flag, copy and sleeper gone; a second arm
  over a live one refused.
- **The confirm** adds the read-only serving-rules check (`scripts/opnsense-router-node.sh check
  <node>`, which now takes the unit's `OPN_API_KEY`/`SECRET` like `opnsense-playbook.sh`) and the
  pair's CARP map UNCHANGED (the BACKUP still BACKUP, the MASTER untouched) to the second `--check`;
  `settle_s` (60) before it.
- **Runner** (`runner: opnsense`): the oxlorg modules need httpx — the interpreter is
  `ansible/controller-env` built by the box's own nix (data from the clone, never devbox) and the
  collection is installed by the lock-pinned `ansible-galaxy`; the haproxy/system roles' one ssh
  read (anti-lockout, hostname) gets `OPN_SSH_KEY` = the box's `PVE_SSH_KEY` (the node's root key IS
  the pve key — the first box shadow tick failed both plays on the jail's `$HOME` path); the credential is whatever pair
  `/var/lib/mgmt/env` carries (step 0 made it the `automation` user, #2942) — never minted here.
- **Last proven, and where it stands (read 2026-11-12).** One unattended BACKUP converge has
  CONFIRMED: #2955 on 2026-10-27 — target `opnsense-pve`, the node-local restore armed and then
  cancelled, `check pve` ok, the CARP map unchanged, the node's config history attributing every
  write to `automation@192.168.2.53` (the box). **Both router spans since then were REFUSED** with
  `ansible-live-drift`: the `management-apply` status on `f50222b1` (2026-10-31) and on `5f5f8916`
  (2026-11-08) reads "live differs from ce90ef49 before this span (opnsense/kea-dhcp.py:192.168.2.71=2)".
  Kea on the BACKUP differs from what the box last confirmed, so by step 3 of the bracket the box
  applies nothing there until a human converges the node (`opnsense-router-node.sh converge pve`)
  or a commit declares the difference. The MASTER was converged by hand (`converge nx02`) until the
  operator flipped the MASTER step `on` (2026-12-29); the box converges it since.

#### The MASTER step

ADR-152 step 3's rolling part: `ans_master_step` in
[`mgmt/scripts/mgmt-ansible.sh`](../mgmt/scripts/mgmt-ansible.sh) (its header is the step list), policy
`apply_ansible.opnsense.master: off | shadow | on` — landed `shadow`, the OPERATOR flipped it `on` 2026-12-29, the first `on`
pass to be attended. It runs only after the BACKUP part confirmed (applied + confirmed, or already clean): the
converged BACKUP is the canary.

- **Its own reads.** The MASTER's `--check` of master (`--limit <master>`, its own script-env); clean →
  nothing (`ansible-last-opnsense-master` `converged`). The drift read uses the MASTER's OWN confirmed sha
  (`$ADIR/ansible-confirmed-opnsense-master`, else the previous master) — the MASTER keeps its own confirmed record (it is converged in
  its own step, and was hand-converged before 2026-12-29), so the BACKUP's record says nothing about it; a clean read (any mode) is recorded, so a shadow tick seeds it.
- **Preflight** (shadow too): no router firmware lease or STOP marker, the MASTER is the skew-preferred
  node (`ans_skew_preferred` — leave hands `.1` back only to it), `check` ok on both nodes, and the live reads
  (`ans_live`: DNS + any HTTP reply through `.1` from the box, BGP Established — the baseline both nodes'
  counts are compared to later). A failure is
  refused under subject `ansible opnsense: MASTER step: <rule>` and arms the re-read.
- **On**: its own ⚓ lease `upgrade-lease-ansible-opnsense-master` (`master_cap_min` 75 ≥ `revert_min` + 25:
  maintenance + canary before the arm, leave + the check as MASTER after the cancel) + a window → CARP
  maintenance ON the MASTER (`ans_carp_maint` — the toggle read-first, the one home it shares with
  [the firmware MASTER leg](#router-firmware--the-master-leg)) → the map reads swapped → settle → the
  CANARY: `check` + `ans_live` on the peer, now MASTER (fail → leave, map == original, STOP — nothing
  applied) → the node-local restore armed on the old MASTER, now BACKUP IN maintenance, so its config copy
  carries the maintenance flag: if it fires, the node reboots into maintenance = BACKUP → apply the plays
  its read measured changed → confirm in maintenance (`--check` clean, `check`, map still swapped) →
  cancel the restore → leave → map == original → `check` + `ans_live` as MASTER → confirmed.
- **STOP** (`$ADIR/ansible-stopped`, subject `ansible/opnsense-master`, `MgmtAnsibleApplyStopped`; lease +
  window kept): a restore that will not ARM once maintenance was entered is a STOP too (a retry would swap
  the pair every tick); before the cancel, the restore stays ARMED and the node stays in maintenance while the
  peer serves; after the leave, the box re-enters maintenance. A toggle that was sent and did not settle
  (`ans_carp_maint` rc 2) is a STOP with no further toggle sent, as on the firmware leg: the remote php may
  still land, and a second toggle on top of it would flip the node the wrong way. A human leaves maintenance by hand
  (`scripts/opnsense-router-node.sh carp-maintenance <node> leave`) once the record is read.
- **Mutual exclusion with the firmware legs.** The router row (both parts) does not start while a router
  firmware lease stands (in flight or unreadable → PROBE-FAIL, the next tick retries; past its end — or no readable
  end at all → refused `router-firmware-busy`); the firmware BACKUP and MASTER legs refuse while either ansible router lease
  stands or `ansible-stopped` names the router row (`ans_router_cfg_gate`). Each side reads the other's
  leases again once its own lease is created (two passes starting together cannot both miss), and its
  records by their default path (`/var/lib/mgmt/apply`, `/var/lib/mgmt-router/firmware`).
- Fixtures: `ans_master_mode` / `ans_master_action` and the step's paths (`m-*`) in
  `mgmt-ansible-test.sh`; metrics: `mgmt_apply_ansible_last_run_timestamp_seconds{group="opnsense-master"}`.

**A script without `OPN_CHECK` support is never run in a check phase** (`_ans_playbook` refuses it,
fixture `py-no-check-support-*`): it would ignore the flag and write. A span whose drift base
predates check mode therefore refuses once (`ansible-check-failed`), by design.

### Router certificate carry — nightly, as `automation`

The CARP BACKUP cannot order a certificate (the WAN gate gives it no WAN link), so its copies follow
the MASTER's Let's Encrypt renewals only through
[`scripts/opnsense-cert-carry.sh`](../scripts/opnsense-cert-carry.sh): each renewed cert + key from
the MASTER's trust store onto the BACKUP under the same refid, the BACKUP's ACME row status, one
HAProxy reconfigure ([`router-move.md`](router-move.md) §The identity the new router carries). The box
runs it nightly — unit + timer `mgmt-cert-carry` (03:15 UTC, hours after the routers' 00:00
Europe/Tallinn acme.sh cron), wrapper [`mgmt/scripts/mgmt-cert-carry.sh`](../mgmt/scripts/mgmt-cert-carry.sh)
from a detached worktree (the drill's reason):

- **A certificate the BACKUP never held arrives UNBOUND**: the carry does not touch frontends, and the HAProxy play's `--check` counts a
  missing binding as unchanged, so no box run attaches it. Run the HAProxy play on the BACKUP once (`idp-gw-frontend` served no
  certificate there from its creation until 2027-01-01).
- **Who is MASTER is read live**, with the converge's own resolver (`ans_carp_map` +
  `ans_carp_backup` in `mgmt-ansible.sh`, §Router config converge): exactly one MASTER + one BACKUP
  and hasync config sync off, or the run fails. After a failover the arguments swap by themselves;
  the carry script's own guard (refuse unless `<master>` is CARP MASTER) still runs.
- **Declared windows hold it** (`mgmt_apply_window_gate`, §Declared windows hold the apply loop): a
  live window not opened with `--admit-apply` — the box's own BACKUP converge opens one — means no
  router call that night (outcome `held`).
- **Identity: the `automation` API user**, the env file's pair. The carry needed one privilege it
  lacked, `page-system-certmanager` (trust/cert/search answered 403 on both nodes, 2026-11-17; every
  other call already answered it) — declared in `opnsense_api_users`, applied once by the seat with
  `scripts/opnsense-api-users.sh` (an API-users edit is on the human side of ADR-152 (4)'s
  `deny_paths`; the box never applies it). It adds no reach: the box already holds root ssh to both
  nodes (the seed key) and the `backup-puller` pair, whose `config.xml` download carries every
  private key. Revisions are attributed to `automation`, so the click detector stays quiet — each
  root-key run used to be a row. The env file's `OPN_BACKUP_API_*` (the puller's pair) are unset
  before the carry, which would read them as the backup node's own creds. Root's pair is a jail
  opt-in only (`OPN_AS_ROOT=1`).
- **Metrics + the belt**: `mgmt_cert_carry_*` in `mgmt_cert_carry.prom` — last run, success,
  outcome (`ok`/`warn`/`failed`/`held`), certs carried, first run, last success. Only an `ok` run
  advances the last-success stamp, so the ONE alert, `MgmtCertCarryStale`
  ([`cert-carry.yaml`](../argocd/resources/mgmt-metrics/cert-carry.yaml)), fires after 50 h without
  one, whatever the cause (failed, warned, held every night, the timer gone). By hand on the box:
  `systemctl start mgmt-cert-carry`, `journalctl -u mgmt-cert-carry`; a plan without writes:
  `MGMT_CERT_CARRY_DRY=1` (no metrics). Fixture: `mgmt/scripts/mgmt-cert-carry-test.sh`.

### Router firmware — the test-VM leg

ADR-152 program step 4 (ROADMAP §Deploy paths), its first leg: firmware moves on test VM 9110 before
any CARP node meets it. [`mgmt/scripts/mgmt-router-firmware.sh`](../mgmt/scripts/mgmt-router-firmware.sh),
unit + timer `mgmt-router-firmware` (daily 04:40 UTC), mode from master's policy
(`router_firmware.mode`: `off` | `shadow` | `on` — the operator flips it).

- **The mirror step** first: each CARP node's `firmware.mirror` = policy `router_firmware.mirror` (the
  `firmware` user's pair, `OPN_FIRMWARE_API_*`; read back after the set; never a reset to the default; a
  failure is a journal WARN — a node that cannot fetch is the belt's `MgmtRouterFirmwareUnread`), and
  `offer` sets the same on the test VM after its rollback ([§The router package mirror](#the-router-package-mirror)).
- **The pass**: `offer` rolls the VM back to `baseline` and runs the router's own `firmware/check`
  (the official path's authority — [`opnsense-test-vm.md`](opnsense-test-vm.md) §The official update
  path); nothing offered → `current`; a major (`status: upgrade`) → `major`, attended (ADR-152: box-run
  after one drill along this path) — 9110 untouched, and in mode `on` the **major trial** runs instead
  (below); otherwise `candidate` updates to the series head + the bootstrap's
  `PLUGINS` and snapshots `candidate` on top of the UNTOUCHED `baseline`; master's harness
  (`scripts/opnsense-test-vm.sh --ref <master> --steps "1 2 4 5 all"`, `OPN_TEST_SNAPSHOT=candidate`,
  router code as the sandbox user) judges master's router code on the new firmware; PASS → `promote`
  (candidate becomes `baseline`), FAIL or could-not-run → `discard`. The verbs are the bootstrap's.
- **The major trial** (mode `on`, a major offered): the pass lets go of 9110's lock and runs
  `scripts/opnsense-drill.sh --major <X.Y> --ref <master>` — the rebuild drill's throwaway VM 9199 built at
  the series head, the major taken by the official path, then converge + behaviour probes + compare
  ([`opnsense-test-vm.md`](opnsense-test-vm.md) §The major trial). Never on 9110: its baseline is prod's
  series, and a promoted major would judge every router PR on firmware prod does not run. Report-only —
  the major stays attended; the verdict is `mgmt_router_firmware_major_trial_result{major,result}`
  (`pass`/`fail`/`error`) + `_timestamp_seconds`, record in `/var/lib/mgmt-router/firmware/major-trial`.
  Cadence (`mgmt_fw_trial_due`, fixture-tested): once per offered major, a PASS fresh for 7 days, a
  fail/error retried by the next daily pass. Shares the weekly drill's lock (`OPN_DRILL_LOCK`) — a trial
  that meets a running drill refuses (`error`) and retries the next day.
- **No lease, no window**: the target is no production state and the revert is structural — the
  baseline moves only on a PASS. The ⚓ lease opens with the BACKUP leg
  ([§Router firmware — the BACKUP leg](#router-firmware--the-backup-leg)), which installs only the
  version this leg records as the baseline.
- **One VM**: the pass holds the router verdict's flock (`/var/lib/mgmt-router/.lock`) for its whole
  run. A promote replaces the baseline's `snaptime`, so every carried PR verdict re-runs on the new
  firmware (§The router surface, the content key) — by design.
- **Credentials**: the test VM's own pair (`OPN_TESTVM_API_*`) and the pve key — the router verdict's.
- **Metrics + belt**: `mgmt_router_firmware_leg_*{leg="test-vm"}` in `mgmt_router_firmware_leg.prom`
  (mode, offered-since, outcome — `current`/`major`/`unknown`/`shadow`/`promoted`/`failed`/`error` — last run, last
  promote + version). ONE alert, `MgmtRouterFirmwareTestLegBehind`
  ([`router-firmware.yaml`](../argocd/resources/mgmt-metrics/router-firmware.yaml)): the leg is `on`
  and has seen the test VM's baseline offered an update for 2 days without a promote — the leg's own clock
  (`mgmt_router_firmware_leg_offered_since_timestamp_seconds`, kept in mode `on` across failed passes; the probe's
  role="test" reading cannot serve: it reads the live VM, which runs the candidate during a pass), whatever
  the cause — a FAIL is the case it exists for: those CARP nodes must not take an update master's plays
  fail on. A standing major keeps the clock too, so the alert is also the major's notice — read the
  trial's result beside it. By hand: `systemctl start mgmt-router-firmware`, `journalctl -u mgmt-router-firmware`.
  Fixture: `mgmt/scripts/mgmt-router-firmware-test.sh`.
- **Proven by hand 2026-12-02** (the seat, the same verbs, the box's flock held): `offer` read
  26.7.7 → 26.7.10p1 offered; `candidate` built 26.7.10p1 (os-frr 2.1_1) in 4 min; master@2fcedfe0's
  harness PASS on it (steps 1 2 4 5 all, every play + script); `promote` → `baseline` = 26.7.10p1.

### Router firmware — the BACKUP leg

ADR-152 program step 4, its second leg: the live CARP BACKUP takes exactly the firmware the test-VM
leg judged. [`mgmt/scripts/mgmt-router-firmware-backup.sh`](../mgmt/scripts/mgmt-router-firmware-backup.sh),
run by the `mgmt-router-firmware` unit right after the test-VM leg (whatever that leg's outcome); mode from
master's policy (`router_firmware.backup.mode`: `off` | `shadow` | `on`, landed `shadow`, `on` since 2026-12-13 — the operator
flips it). The header is the step list; the shape:

- **Which version**: the test-VM leg records the version its baseline holds (`firmware/baseline` under
  `/var/lib/mgmt-router` — the offer's `from`, moved by a promote). The BACKUP's own `firmware/check`
  (through [the mirror](#the-router-package-mirror)) must offer EXACTLY that version, or the pass is
  `wait`: an offer the test VM has not judged waits for the pass after its promote. A major is `major`
  (attended). The confirm reads the running version too, so a series head that moved between the check
  and the update reverts rather than lands unjudged.
- **Which node**: the CARP BACKUP, read live with the converge's resolver (`ans_carp_map` +
  `ans_carp_backup`: one MASTER + one BACKUP, hasync config sync off), never a name. The MASTER is never
  touched here — it is [the MASTER leg](#router-firmware--the-master-leg)'s, which runs next; this leg
  refuses while that leg's lease or STOP marker stands (mid-pass, the old MASTER is the live BACKUP).
- **Preflight, read-only and in `shadow` too**: a declared window holds the pass (`held`); a lease of
  this leg already standing, the BACKUP failing its serving-rules `check`
  (`scripts/opnsense-router-node.sh check`), or its hypervisor's VM storage at or above `pool_max`
  (`vm-pool`) refuses it (`refused`). Nothing is touched before all of them pass.
- **The bracket (`on`)**: a declared window + the ⚓ lease `upgrade-lease-router-firmware-backup`
  (subject `router-firmware/backup`, `cap_min`); a CLEAN-shutdown snapshot `fw-pre` (`vm-snapshot` —
  the VM is started again whatever happens) and the node back as BACKUP on its old version; then
  `firmware/update` as the `firmware` user, with the reboot it asks for.
- **Confirm**: the running version IS the target, the serving-rules `check` passes, and the pair's CARP
  map is unchanged (`mgmt_fwb_confirm`) → snapshot dropped, lease deleted, window closed: `updated`.
- **Revert**: anything else → `vm-rollback fw-pre` (started) and the same three reads against the old
  version: confirmed → `reverted`, lease and window ended; not confirmed → `stopped`, lease and window
  KEPT. Both write the STOP marker `firmware/backup-stopped`: the test VM passed what the BACKUP failed,
  and every later pass refuses until a human reads why and removes it. A lease left past its deadline is
  the lease loop's `firmware_stopped` (never a revert PR — the snapshot was the revert).
- **Why a snapshot, not the node-local config restore** of §Router config converge: a firmware update
  changes packages and the kernel, which a `config.xml` copy cannot restore. The clean shutdown costs the
  pair its redundancy for a minute more than the update's own reboot; a BACKUP reboot is the pair's
  proven move.
- **Credentials**: the `firmware` pair (check, update, reboot), the `automation` pair (the CARP map and
  the `check`), the pve key (the hypervisor verbs — `scripts/opnsense-router-node.sh vm-*`, by the
  node's VMID and nothing else). All already in `/var/lib/mgmt/env` / on the box.
- **Metrics + belt**: `mgmt_router_firmware_backup_*` in `mgmt_router_firmware_backup.prom` (mode, outcome
  — `off`/`current`/`major`/`unknown`/`wait`/`shadow`/`held`/`refused`/`updated`/`reverted`/`stopped`/`error`
  — the STOP marker, last run, last update + version). ONE alert, `MgmtRouterFirmwareBackupStopped`
  ([`router-firmware.yaml`](../argocd/resources/mgmt-metrics/router-firmware.yaml)): the marker stands.
  Production falling behind is the belt's `MgmtRouterFirmwareBehind`, whatever the leg's outcome. By
  hand: `systemctl start mgmt-router-firmware` runs both legs. Fixtures: `mgmt_fwb_action` and
  `mgmt_fwb_confirm` in `mgmt/scripts/mgmt-router-firmware-test.sh`; the lease outcome in
  `mgmt-lease-test.sh`.

### Router firmware — the MASTER leg

ADR-152 program step 4, its third leg: the live CARP MASTER takes the version the BACKUP already runs,
through CARP maintenance. [`mgmt/scripts/mgmt-router-firmware-master.sh`](../mgmt/scripts/mgmt-router-firmware-master.sh),
run by the `mgmt-router-firmware` unit after the BACKUP leg; mode from master's policy
(`router_firmware.master.mode`, `on` since 2026-12-26 — the operator). For FU-297, stop
`mgmt-router-firmware.timer` and wait for any active service to finish. Verify both inactive.
Ship the guard in shadow and verify the box checkout contains it before enabling the policy.
For the first run, with the timer still stopped, run `mkdir /run/mgmt-router-firmware-attended`
on the box immediately before `systemctl start mgmt-router-firmware`. The first eligible pass
consumes the directory before opening its window. Remove any unused directory after the pass.
A reboot clears this permission. Until a confirmed update writes `firmware/master-last-update`,
the MASTER leg requires both permission and an inactive timer. A skipped pass does not qualify.
Verify that record and the pair before restarting and checking the daily timer.
The header is the step list;
the helpers both CARP legs share are `mgmt-router-firmware-carp-lib.sh`. What differs from
[the BACKUP leg](#router-firmware--the-backup-leg):

- **Order**: the live BACKUP must ALREADY run exactly the test VM's baseline and the MASTER be offered
  exactly that version (`mgmt_fwm_action`), else `wait`. So the BACKUP leg goes first — in the same pass
  or an earlier one; a STOP marker of either leg refuses both.
- **Preflight** adds: no lease of EITHER firmware leg, no router config converge (`ans_router_cfg_gate`: its leases, or an ansible STOP on the router row — the BACKUP leg reads it too), and the serving-rules `check` on BOTH nodes, and the MASTER is the skew-preferred node (lower `advskew` than its peer — leave hands `.1` back only to it; a failed-over pair refuses). Maintenance survives the update's reboot: config.xml carries the flag and the boot hook `rc.syshook.d/early/90-carp` re-applies demotion 240 (read on 26.7.11p3, 2026-12-21).
- **Maintenance, not a failover by reboot**: the leg enters CARP maintenance on the MASTER over its root
  ssh (the pve key; the box holds no root API pair) with `carp_set_status.php maintenance` — a TOGGLE, so
  it reads the demotion AND the config flag first and toggles only when they agree and differ from the
  goal (`ans_maint_toggle` in `mgmt-ansible.sh` — one home with [the router-config MASTER step](#the-master-step); the 2026-10-08 trap, [`router-move.md`](router-move.md)), then waits for the
  CARP map to read swapped. Maintenance is written to `config.xml`: it survives the snapshot shutdown
  and the update's reboot, so the target comes back BACKUP every time.
- **The canary** (ADR-152 (3)): after a settle, on the peer as MASTER on the new version: its serving-rules
  `check` (config reads) plus live reads from the box, which rides `.1` — a DNS answer and any HTTP reply over HTTPS
  through the VIP (one retry), and BGP Established ≥ the peer's preflight count. The as-MASTER confirm after the
  update repeats the live reads on the target. Maintenance that does not enter or swap is `maint-failed`
  (nothing tested); a snapshot fault is `snapshot-failed` (STOP — it would repeat the failover daily); a
  failed as-MASTER confirm re-enters maintenance and hands `.1` over BEFORE any rollback, keyed on the live CARP map (never a
  rollback of the serving node). A canary failure leaves maintenance before anything is updated: `canary-failed` +
  STOP marker.
- **Confirm twice**: in maintenance (version, `check`, map still swapped), then after leaving (map back
  to the original, `check` on the target as MASTER) → `updated`.
- **Revert**: the snapshot `fw-pre-master` is taken in maintenance, so a rollback boots BACKUP on the old
  version; confirmed → leave → `reverted` + STOP marker. Not confirmed → `stopped`: lease + window kept
  and the node LEFT in maintenance — the peer serving `.1` is the safe state (its WAN leg proven
  2026-10-09; `RouterMasterWanDark` guards a dark WAN).
- **No FU-308 dead-man**: it is a `/tmp` sleeper that dies with the update's reboot, and alive it would
  leave maintenance mid-update. The lease (`firmware_stopped` at expiry) and the alert are the outer timer.
- **Lease**: `upgrade-lease-router-firmware-master` (subject `router-firmware/master`); `cap_min` ≥ the
  worst case in the header (maintenance + canary + the BACKUP leg's ≈95 + leave ≈ 120 min, plus up to 12 min each after update and rollback for [pfsync demotion](incidents/2026-11-20-nx-02-boot-disk.md) to clear before handback, policy 150).
  The unit's `TimeoutStartSec` holds all three legs.
- **Metrics + belt**: `mgmt_router_firmware_master_*` in `mgmt_router_firmware_master.prom` (the BACKUP
  leg's shape; outcomes add `maint-failed`, `snapshot-failed`, `canary-failed`). ONE alert, `MgmtRouterFirmwareMasterStopped`
  ([`router-firmware.yaml`](../argocd/resources/mgmt-metrics/router-firmware.yaml)). Fixtures:
  `mgmt_fwm_action` in `mgmt-router-firmware-test.sh`, the maintenance helpers (`ans_carp_swap` / `ans_maint_toggle` / `ans_skew_preferred`) in `mgmt-ansible-test.sh`; the lease
  outcome in `mgmt-lease-test.sh`.

### The router package mirror

The CARP BACKUP has no WAN behind the gate, so it cannot reach `pkg.opnsense.org` (`mgmt_router_firmware_read_ok{node="opnsense-pve"}` 0, read
2026-12-04 — the firmware belt's `MgmtRouterFirmwareUnread`). Ruled 2026-11-30 (FU-297 (1)): it fetches
from a LAN mirror on this box — not a route via the peer, not a swap window. The box serves a
**pull-through cache** of `pkg.opnsense.org` at **`http://192.168.2.53/`** (nginx in
[`default.nix`](../mgmt/nixos/hosts/mgmt/default.nix), port 80 open to `192.168.2.0/24` only), the
same paths as upstream (`/FreeBSD:15:amd64/26.7/latest/…`, `…/sets/…`). Every router may use it; the
nodes share the box's L2.

- **Trust**: packages and sets are signed and the router verifies them (`pkg` fingerprints, the
  sets' `.sig`), so plain HTTP adds none. Upstream is fetched over verified TLS.
- **One caching rule for every path**: upstream sends ETag/Last-Modified and no cache headers, so a
  stored file is re-validated after a minute with a conditional GET (304 when unchanged — the
  mutable `meta.conf`/`packagesite.pkg`/`changelog.txz` stay current, the versioned `.pkg` and sets
  cost a header) and served stale while upstream is unreachable. No list of filenames to go stale.
  `X-Cache-Status` on every reply says which (`MISS`/`HIT`/`REVALIDATED`/`STALE`).
- **A cache, not storage**: `/var/cache/nginx/opnsense-pkg`, 30 GB cap, 120 d idle eviction; deleting
  it loses nothing.
- **It cannot wedge the box**: the upstream name resolves per request, so DNS down at boot or at
  activation does not fail the unit (a failed unit degrades systemd — what mgmt-confirm's gate reads).
- **Detection**: no belt of its own. A node that fetches through it reads `firmware/check` through
  it, so a broken mirror is that node's `MgmtRouterFirmwareUnread` — the existing alert
  ([§MB2](#mb2-detection--the-drift-belt-and-the-health-probe-are-the-same-probe)).
- **Proven 2026-12-04** on the box before merge (the built closure's nginx config, on loopback):
  `meta.conf` MISS → HIT → REVALIDATED after 60 s; `kernel-26.7.10-amd64.txz` (33 MB) MISS 1.9 s →
  HIT 0.05 s, byte-identical to upstream. **Live 2026-12-04** (#4091, gate PASS): each router's own
  `firmware/check` with `firmware.mirror` set to it for the one check, then set back to the default —
  test VM 9110 `connection ok / repository ok` (26.7.10p2 offered), and the BACKUP `opnsense-pve`,
  its FIRST reading ever: 26.7.5, 92 updates, 318 MiB, reboot; `pkg/2.8.4` + the sets' HEADs in the
  access log, 304 revalidations.
- **Every router points at it** (ruled 2026-12-04): both CARP nodes and test VM 9110, so a failover
  changes nothing and every node installs the bytes the test VM was judged on. The value is policy
  `router_firmware.mirror`; the firmware leg's `mirror` step sets it daily in mode `on` (a router's
  firmware settings are the `firmware` API user's — the ACL that also installs, never `automation` —
  so it rides the box's firmware path, not a converge play). The test VM gets it inside `offer`,
  after the rollback, and a promote carries it into the baseline: the test VM is the mirror's daily
  canary ([§Router firmware — the test-VM leg](#router-firmware--the-test-vm-leg)). The cost: with
  the box down no node can read an offer — `MgmtRouterFirmwareUnread` on both.

### The capability ledger — what the box has been TESTED doing on its own (FU-097)

The one answer to "what does the box do on its own, what is attended, and what is still a human at
a keyboard". One row per surface. **Mode today** is one of:

- **unattended** — a merge to master is the only human act; the box plans, gates, applies and
  confirms (or stops and alerts) on its own;
- **attended** — a verb does the work, but a human starts it and watches it inside a
  [declared window](glossary.md);
- **manual** — a human runs the steps.

A surface becomes `unattended` with its first unattended success, never with a belief about what
it could do. On a box-applied surface the codeowner read is an **intent review** (does the plan +
install-impact line do what the issue asked, given what the fleet and the box already run?):
intent and plan disagreeing is BLOCKING even when every check is green
([`.agents/review.md`](../.agents/review.md)). The cross-class view — every dependency class, what
is still manual and what it waits on — is [`dependency-upgrades.md`](dependency-upgrades.md); this
table is the box's half. A row's reads are as of the newest date it carries.

| Surface | Mode today (toggle) | Last proven | Evidence | Waiting on, to become unattended |
|---|---|---|---|---|
| Plan-on-PR sentinel: `main`, `provisioning`, `github`, `cloudflare` (`management-sentinel`, a verdict, never an apply) | unattended (required context) | every PR head since 2026-09-13 | §MB3; cloudflare plans with the read-only `cloudflare-mgmt-read` token | — (hardening open: FU-237 (c)/(d), FU-305) |
| Router config: test-VM verdict on every PR head (`mgmt-router-verdict`, the `opnsense-test-vm` status — §MB3 "The router surface") | unattended (required context since 2026-10-27; a verdict, never an apply) | 2026-12-29 (last router-path head judged, `mgmt_router_verdict_last_verdict_timestamp_seconds`) | ADR-152 step 1; PR code sandboxed as `mgmt-opnsense-test` | — |
| Main root, raw-k8s residue (the apply allowlist) | unattended (always on) | since 2026-09-13; loop ticking clean 2026-11-12 | every `management-apply` tick; §The test surface | — |
| Main root, any address outside the allowlist (Proxmox VMs, an unnamed Service/PVC, a node onboarding) | manual: `devbox run mgmt-tf -- plan`, then `apply <plan-id>`, in a window | — | §MB3 "When the box refuses" | a per-surface ruling + policy row; none pending except the host verb below (the runner's row is `on` since 2026-11-14) |
| Talos config apply, workers (`no_reboot`, health-gated) | unattended | 2026-09-22 | #1875; the 1.14.1 bump auto-applied 09:43:54Z, post-check clean | — |
| Talos config apply, control planes | unattended (`apply_controlplane_config: true`) | 2026-09-22 | the same apply, CP rows included | — |
| Talos install rollout, workers + CPs (`mgmt-reconcile`) | unattended once the bump is merged (`reconcile_rollout.enabled: true`) | 2026-12-27 | #5571: 14/14 v1.14.8, 2026-12-26 23:15Z → 12-27 09:35Z, control planes last. nx-01 did not come back by itself (parked): a person power-cycled it through its BMC and uncordoned it. Four halts: three on the workload-health hold, one `unreadable` (Prometheus was Pending while wk-04 drained). Before it, #1879: 13/13 v1.14.1, 2026-09-22 | the mechanism: nothing. The bump PR is human-proposed and operator-attended as class 6 (FU-319; a Renovate proposer is #1988's substrate row). |
| Reconciler park/verify + window close on a failed sync | unattended; the window close on a failed sync is **harness only** | 2026-12-27 (park and clearing) | #5571: nx-01 parked `verb-failed` 2026-12-27 01:48Z, cleared at the 07:54Z tick after the node was back and verified. The window close: #1887 fixture cases only | a live window close on a failed sync (harness only so far) |
| Rollout workload-health hold | unattended | 2026-12-27 | #5571: three holds live (2026-12-26 23:17Z, 12-27 01:47Z and 08:44Z), the first released by an ack given by hand. Before it, #1891 and the replay of 2026-09-22 | — |
| Talos reinstall class (install disk, EPHEMERAL, role, a new node) | manual: a human window (`node-maintenance.sh`, the onboarding skill) | — | reported as drift, never synced (§MB4) | FU-244 (PXE flags inside one sync), FU-235 (`install_disk` axis), FU-288 (BMC path) |
| Kubernetes version | attended: an operator window around a human bump PR | never through the box (v1.36.1 predates it) | none yet; the recipe is [runbook §Class-6 bump: Kubernetes](runbook.md#class-6-bump-kubernetes--talosctl-upgrade-k8s-inside-a-window-that-holds-the-box-fu-319) (read-only dry-runs 2026-12-27) | FU-319 |
| Cilium minor / major (`helm_release`, class 6 — the box refuses it: `helm-bump`) | attended: `devbox run helm-evidence` under a window | 2026-10-31 | #3061 (1.19.10) then #3054 (1.20.4), evidence on the backup Garage | nothing: attended and human-merged by ruling (operator 2026-12-27) |
| Cilium patch upgrade (`apply_helm` row, `bump: patch` — §The Cilium row) | **shadow** (`mode: shadow`: gated and read, then refused to a human) | never | harness only (`mgmt-helm-test`, `mgmt-policy-test`) | a clean shadow read of a real patch bump, then the operator's flip to `on` and that first run attended (FU-319) |
| Helm release apply, argo-cd + argocd-apps (`apply_helm`, forward only — §Helm release applies) | unattended (policy rows) | 2026-11-12 | #3279 argo-cd 10.12.0 → 10.12.1: `management-apply` success 00:20:51Z, "helm verdict clean"; the same for #3252 (11-11) and #3249 (11-10). First: 2026-10-10 (#2464); first major 2026-10-11 (#2488). Records `s3://helm-evidence/` | — |
| Helm release apply, longhorn (restore point + ordered engine moves + the HOLD for 1-replica volumes) | unattended (policy row); majors stay a human merge by ruling | 2026-10-11 | longhorn 1.13.0 (#2487): chart bracket CONFIRMED 07:17:46Z, `mgmt-helm-engines` 42/42 moves, 9 holds, CONFIRMED 09:00:14Z. Records `s3://helm-evidence/20261011T07*-box-longhorn-*`; the two breakage records are in §Helm release applies | — |
| The box verdict as a gate (apply, reconcile, helm) | unattended (always on) | 2026-10-10 (the read) | §The box verdict; the gates have met no real DOWN — harness only | the first real DOWN |
| Matchbox (`ansible/matchbox*.yml`; `apply_ansible.matchbox`, §Ansible applies) | unattended (`mode: on`) | 2026-10-26 | #2950: proxydhcp=2 + ipxe-tftp=1 applied 23:14:12Z, confirm clean, health ok, lease + window closed | — |
| Backup Garage LXC (`ansible/garage-backup.yml`; `apply_ansible.garage_backup`, §Ansible applies) | unattended by policy (`mode: on` since 2026-12-13) | 2026-12-13 | #4464, attended: pre-upgrade snapshot, v2.3.0 → v2.6.0, confirm clean, CONFIRMED 310c30ae (its first try was refused on a lease name, fixed in #4485) | the first unattended version change |
| Router config converge, CARP BACKUP (`apply_ansible.opnsense`, §Router config converge — the rolling path) | unattended (`mode: backup-only`) | 2026-12-29 (`mgmt_apply_ansible_last_run_timestamp_seconds{group="opnsense",outcome="applied"}`) | First: #2955 CONFIRMED on opnsense-pve 2026-10-27; the 2026-10-31 and 2026-11-08 spans REFUSED `ansible-live-drift` (kea-dhcp.py on the BACKUP), cleared 2026-11-17 by the seat's converge of both nodes + `ansible-confirmed-opnsense` seeded to 7126007a. The node-local restore FIRING is proven on test VM 9110 only | — |
| Router config converge, CARP MASTER (`apply_ansible.opnsense.master`, §Router config converge — the rolling path, the MASTER step) | `on` by policy since 2026-12-29 (`master: on`, the operator's flip); attended so far; by hand it is `scripts/opnsense-router-node.sh converge <node>`, seat-run in a window | 2026-12-29 16:18Z–16:26Z, the first box run (#5646, one Unbound change; attended by the seat): maintenance, canary ok on opnsense-pve, apply, confirm clean, opnsense-nx02 MASTER again; the box's own GitHub reads failed once at each swap. A second (#5642) confirmed the same day, 18:36Z, read by the seat as it ended | fixtures `ans_master_mode` / `ans_master_action` + the step's paths (`m-*`, `mgmt-ansible-test.sh`); belt `MgmtAnsibleApplyStopped`; the test VM + the weekly rebuild drill are the plays' test surfaces (FU-297) | a few attended box runs read, then unattended |
| Router security-boundary plays (WAN firewall + port forwards, WireGuard, ACME, ddclient, API users, CARP) | manual, by design | — | the `deny_paths` of the `opnsense` row refuse them (ADR-152 (4)) | nothing — stays human |
| Router firmware, test-VM leg (`mgmt-router-firmware`, daily — §Router firmware — the test-VM leg) | unattended by policy: **on** since 2026-12-04 (`router_firmware.mode: on`; shadow #4053 → on #4086 after a clean shadow tick on 2026-12-02) | 2026-12-19 (promoted 26.7.11p3, `mgmt_router_firmware_leg_last_promote_timestamp_seconds`) | fixture `mgmt-router-firmware-test.sh`; belt `MgmtRouterFirmwareTestLegBehind` | — |
| CARP nodes' package mirror setting (`firmware.mirror`, the leg's `mirror` step — §Router firmware — the test-VM leg) | unattended by policy (`router_firmware.mirror`; rides `router_firmware.mode: on`, so no shadow tick) | 2026-12-04 (attended: the seat set both CARP nodes, FU-297 (1); the set + read-back by hand on 9110 first) | fixture `mgmt_fw_mirror_action`; belt `MgmtRouterFirmwareUnread` | the first box write: the pass after merge (2026-12-05 04:40Z), or the seat's attended set before it |
| Router firmware, CARP BACKUP (`mgmt-router-firmware-backup`, after the test-VM leg — §Router firmware — the BACKUP leg) | unattended by policy (`router_firmware.backup.mode: on` since 2026-12-13) | 2026-12-19, pve 26.7.11p1 → 26.7.11p3 unattended | fixtures `mgmt_fwb_action` / `mgmt_fwb_confirm`; belt `MgmtRouterFirmwareBackupStopped` | `on` 2026-12-13 after clean shadow passes 12-12 + 12-13; first attended update confirmed 12-13 |
| Router firmware, CARP MASTER (`mgmt-router-firmware-master`, after the BACKUP leg — §Router firmware — the MASTER leg) | unattended by policy (`router_firmware.master.mode: on` since 2026-12-26), after one attended update; a major stays manual (seat API calls, test VM 9110 first — [`opnsense-test-vm.md`](opnsense-test-vm.md) §The official update path) | 2026-12-26 (attended), nx02 26.7.5 → 26.7.11p3 | fixtures `mgmt_fwm_action` / `ans_maint_toggle`; belt `MgmtRouterFirmwareMasterStopped` | the first unattended update |
| Router BACKUP certificate carry (`mgmt-cert-carry`, nightly, as `automation` — §Router certificate carry) | unattended | 2027-01-01 (`mgmt_cert_carry_last_success_timestamp_seconds`; first run 2026-11-17) | #3526; fixture `mgmt-cert-carry-test.sh` | — |
| OPNsense rebuild drill (`mgmt-opnsense-drill`, weekly) | unattended (a drill, changes nothing in prod) | 2026-12-20 (`mgmt_opnsense_drill_last_run_timestamp_seconds`); the 12-27 run refused: nx-02's pool at 73 %, over the 70 % floor (FU-297) | [`opnsense-test-vm.md`](opnsense-test-vm.md) | — |
| ci-runner VM replace (`runner-maintenance`; `apply_vm_recreate.main`, §Non-Talos VMs) | attended: `devbox run runner-maint -- run <plan-id> <vm>`; the box wiring is **on** since 2026-11-14 (`mode: "on"`; shadow homelab#3366 → on after a clean shadow tick on be5f7fcf) | 2026-10-08 (attended) | both runners recreated by the verb; §Non-Talos VMs below. 2026-11-14: the box recreated both runners unattended twice — each VM replaced cleanly, each gate failed on signals not about the VM, closed by the seat (→ #3370, #3372). 2026-12-30/31 the same again for #5711 (→ #5729, #5734) | the first unattended run that closes clean |
| Talos worker VM recreate (`node-maintenance recreate`, a tofu replace of one `var.nodes` VM) | attended: `devbox run node-maintenance -- recreate <vm> <plan-id>` ([runbook §Recreating a Talos VM](runbook.md#recreating-a-talos-vm-a-tofu-replace---exclude-shaped-never--target)) | 2026-12-09 (attended, wk-02): refusal checks, window, `down` and the apply ran as written; the apply then failed at VM start for a hardware reason (the passed-through 7600p, [`tofu/README.md`](../tofu/README.md) §PCI passthrough), so the verb stopped with its window open, as designed, and `recreate-config` + `up` + `verify` finished it by hand. The verb's own tail (boot wait → `up` → `verify` → close) is still unproven live | fixture `node-recreate-self-test` (the refusals, the order, the maintenance-mode config); control planes refused | the first attended run; box wiring not built (`apply_vm_recreate` knows only the runner verb) |
| Proxmox host maintenance (`host-maintenance`, nx-02 / pve) | attended: `devbox run host-maint -- preflight\|down\|up <host>` | 2026-10-09 (attended, nx-02) | §Hypervisor below | box wiring not built, no tracking item (2026-11-12); FU-288 for the BMC power path |
| Upgrade-lease revert for an ArgoCD chart whose cone holds its own detector (`mgmt-lease`, §MB5) | unattended | 2026-10-10 (drill) | revert #2441 opened by the box, merged with zero hand acts — [`dependency-upgrades.md`](dependency-upgrades.md) §Last proven end to end | — |
| The box's own NixOS closure (`mgmt-pull` → `nixos-rebuild test` → `mgmt-confirm`; `flake.lock` from the weekly `devbox-update` PR) | unattended; a closure that never boots needs hands (§Rollback layer 2) | 2026-12-28 (`mgmt_probe_last_run_timestamp{mode="gate"}`) | §The update loop, §Two pins | the never-boots class waits on the permanent box (UEFI + vPro) — hardware |
| Reinstall of the box itself | manual, by design (the stick + `nixos-anywhere`) | 2026-09-13 | §OS and install | nothing — a recovery root's own recovery is manual |
| Applies of the plan-only roots (`provisioning`, `github`, `cloudflare`) and the foreign roots (`infisical`, `cloudflare-token`, `forgejo`) | manual: from the jail / the host | — | `apply: false` / `foreign_roots` in the policy | no ruling to move them; the credential prerequisite is FU-012 |
| Talos PKI (rotate-ca) | manual (seat-run FROM the box, 2026-09-22; FU-264) | — | not a box capability | nothing planned |

### Non-Talos VMs: the runner verb

The two GitHub Actions runner VMs (`tofu/ci-runner.tf`, Debian + cloud-init, not Talos) take a
cloud-init template edit only through a recreate: since FU-306 the edit re-renders the snippet file
and replaces no VM, and neither the snippet nor a `proxmox_virtual_environment_vm` replace is in the
apply allowlist, so the box refuses that plan to a human apply. The runner
is stateless; the replace is safe exactly when no job is running on it. `node-maintenance.sh`
covers Talos nodes only, so the runner has its own verb,
[`scripts/runner-maintenance.sh`](../scripts/runner-maintenance.sh) (`devbox run runner-maint`):
`drain <vm>` removes the declared labels (`var.github_runner_labels`; workflows route on
`proxmox-vm`) from every registration of the VM through the runner-registrar App and waits until
all read idle (a timeout or an unreadable API restores them and refuses, exit 2); `undrain` restores
them; `verify` is the read-only health check (every slot `online` with the full label set, the VM's
`ci-runner-node` exporter `up`). `run <plan-id> <vm>` is the bracket: it refuses (3) while another
window is live or unless the saved plan's only VM change is a replace of the VM named `<vm>`
(`mgmt-tf summary`, filtered on the box, because the snippet in the plan carries the App key). It
then opens its own window, takes a `snapshot` baseline, drains, applies the plan id, waits for
`verify`, and closes only on a clean `compare`. It is report-only and never reverts. Between the
baseline and the drain it also opens Alertmanager silences (`instance=~"<ip>(:[0-9]+)?"`, plus
`TargetDown{job="ci-runner-node"}`, which is job-wide), owner-tagged so close expires only its own;
a failure leaves them with the window, and `silence-close <vm>` expires them once you have finished.

**The box wiring is the operator's toggle** (`apply_vm_recreate.main` `mode` in
`policy/mgmt/plan-input.yaml`; its current value is the capability-ledger row above). Under `off` and
`shadow` the box refuses a runner template change to a human apply exactly as before (shadow first
journals the scoped plan and its scope check), and the [runbook recipe](runbook.md#replacing-a-ci-runner-vm--drained-one-at-a-time)
is the path. Mechanism: [`mgmt/scripts/mgmt-runner.sh`](../mgmt/scripts/mgmt-runner.sh) (its header is
the step list), the reads in `mgmt-lib.sh` (`mgmt_runner_candidates`, `_rest`, `_scope`), fixtures in
`mgmt-runner-test` (inside `mgmt-policy-test`). The shape:

- **The policy maps an address glob to a verb**: the row `proxmox_virtual_environment_vm.ci_runner*` →
  `runner-maintenance`, with `mode` `off` | `shadow` | `on` (the operator's toggle, the `apply_ansible`
  convention). The allowlist stays a list of addresses, and the verb is the gate for this one shape.
- **The trigger is the seed file, not a VM replace** — the design predated FU-306. Both runner VMs
  ignore `initialization[0].user_data_file_id` (`tofu/ci-runner.tf`), so a template edit plans only the
  snippet file's re-create and no VM diff. The loop's unscoped plan of master names the VM anyway: the
  plan JSON's `configuration` lists what each VM's `initialization` block references, and a matched VM
  that plans no change while a file it references is created/replaced/updated is a `seed` candidate (a
  matched VM the plan replaces outright is a `replace` one). A VM with an in-place update is not a
  candidate. The shape was checked against a real `tofu show -json` (a dependant whose reference is
  ignored plans `no-op` beside the replaced resource). Not covered: a human apply that re-creates the
  snippet WITHOUT the recreate (an unscoped `mgmt-tf apply`, or the runbook's unscoped `-replace` plan
  of the other VM) consumes the trigger — that VM keeps its old seed until a recreate is planned by hand.
  The belt's runner seed check (§MB2) detects it: `MgmtRunnerSeedDrift` fires when a VM's booted seed
  differs from the one the state holds, and its annotation carries the attended recipe.
- **The VM name is read from the plan JSON** (the VM's `name`), never from a list of runner names.
- **Admitted only when the rest of the plan is the box's anyway**: every change the candidates do not
  cover inside the allowlist, the Talos precondition clean. An admitted helm change rides along untouched
  (the scoped apply never reaches it) and goes through its own bracket once the last VM is done — the
  bracket's "alone" rule cannot hold before that, so standing down for it would deadlock both (seen
  2026-11-14: argocd 10.14.0 + the #3313 snippets). Otherwise the ordinary path decides (and refuses the
  snippet to a human).
- **One VM per tick, scoped with `-target`, not `-exclude`.** The box plans
  `-target=<vm> -replace=<vm>`: the VM and its dependencies (its own snippet, the seed image) and
  nothing else, so the other runner's snippet stays pending and its trigger survives for the next tick.
  `-replace` beside `-exclude` is silently ignored ([runbook](runbook.md) §Recreating a Talos VM), so
  the design's "`-exclude` the other runner" bullet became this; `mgmt_plan_root` refuses the pair. The
  snippet re-create rides in the same scoped apply as its VM's replace, which is what the new VM boots.
  The box then checks the scoped plan itself (that VM replaced, no other VM, no Talos/helm change, the
  rest its seed files or allowlisted) and hands the plan id to `runner-maintenance run <plan-id> <vm>`,
  which re-checks its VM half and runs the bracket above. `mgmt-runner.sh` doubles as the verb's
  `MGMT_TF` on the box (`summary`/`apply` of the locally saved plan — `mgmt-tf.sh` reaches the box over
  ssh and cannot run on it).
- **The verdict.** Verb 0 → `management-apply` success naming the VM, no stamp. 1 (failed after acting:
  its window and silences stay open, and that window holds the loop), 2 (drain refused, labels restored),
  3 (refused before a window) → a refusal naming it, `refused-rev` like any other. Exit 1 also writes the STOP marker `$ADIR/runner-stopped` (VM, the window the verb left open, its log): the box exports it as `mgmt_apply_runner_stopped{,_info}`, refuses every further recreate while it stands (the window itself holds every apply only until it lapses), and drops it once that window is CLOSED or its record is pruned (a lapse fixed nothing and keeps it); `MgmtApplyRunnerVerbFailed` fires 10 min in, and the dashboard's HELD table carries the next step. Without it a failed verb read as an ordinary held window once the refusal ended at the next commit (2026-12-30). The lease reader also publishes every live declared window (`declared_window_info`), so an act under a window — this verb, node-maintenance — shows as in flight beside the leases. The same VM still a
  candidate after its recreate at the same sha is refused as a perpetual diff, never recreated twice.
- **CI outcomes are not the verb's health signal** (operator ruling, 2026-11-14). The verb's own `verify`
  (every registration online with its labels, the exporter up) plus the cluster compare decide; the
  compare declares `GithubWorkflowRunFailed` expected (`compare --expect`, `scripts/runner-maintenance.sh`
  `CI_OUTCOME_ALERTS`; the replaced VM's own boot, `NodeRebooted` on its instance, likewise — `RECREATE_ALERTS`, 2026-12-31) and its window opens `--no-ci` (close skips the stranded-CI probe, which needs a
  `gh` the box does not have), because a red run anywhere in the fleet is routine and says nothing about the VM,
  and even a re-run green job would not prove it. A runner change that breaks a build shows up as that
  stack's red CI, and the stack reports it or makes the version bump on its side. Seen on the first
  unattended run: oracle-fleet's own lint failure (started before the window) failed ci-runner-01's run,
  and ci-runner-02's clean run failed at close on "CI status UNREADABLE". Its new-alert diff is likewise
  **scoped to the VM** (`--scope-ip/-vm/-prefix CiRunner` on the window and the compare — its instance,
  a `vm`/`name`/`host` label, which covers the pve guest alerts, or a `CiRunner*` name): an alert about
  anything else in the fleet prints out of scope and passes — round two failed on the agent platform's
  `BlockingCodeownerParkWaiting`. The hard-failed-pod probe rides the same scope: a failed pod counts only
  when it runs on the VM (which runs none), so an agent pod in Error elsewhere prints out of scope and passes
  — 2026-12-30's ci-runner-01 run failed on exactly that (`scripts/maintenance-window.sh` header §SCOPE). The
  other cluster probes (nodes, targets, cilium) stay strict.
- **The final full apply stamps.** A scoped apply does not advance `applied-rev`; the tick after
  the last runner plans master unscoped, and that apply stamps as any other.
- **Shadow** makes the scoped plan and its scope check and writes the would-be `run` to the journal,
  then lets the ordinary path refuse as before. The sentinel's PR comment names the VMs the box will
  recreate when the row is `on`.

**Trying it (operator):** flip the row to `mode: shadow` (a codeowner-gated policy PR), merge a runner
template change, read the tick (`journalctl -u mgmt-apply` on the box: `VM recreate candidate …`,
`scoped plan … in scope`, `[shadow] would run …`), then flip to `on`; the next template change runs it.
The first unattended success moves the ledger row.

### Hypervisor: the host verb

A whole Proxmox host (nx-02, pve) goes down through
[`scripts/host-maintenance.sh`](../scripts/host-maintenance.sh) (`devbox run host-maint --
preflight|down|up <host>`): a composer over the verbs above — guests read live from `qm`/`pct list`
and classified by name, then the runner verb, `node-maintenance` (control planes via
`controlplane-upgrade.sh`), `pct shutdown`, and the router node's `carp-maintenance` last, in the
order [runbook §Proxmox host maintenance](runbook.md#proxmox-host-maintenance-window-updates--reboot)
gives. It opens its own host window (an `instance` silence + a declared window). **Attended**;
box wiring is not built (the runner verb's is, `on` since 2026-11-14).

## MB4. The end state — master is truth, the box reconciles (ADR-132)

**Tracked by:** FU-235 (the diff), FU-244 (flags out of git). The ArgoCD model
applied to what ArgoCD cannot reach: the tofu roots and the metal fleet. Layers, in build order.

1. **The diff.** `talos_machine_configuration_apply` records *delivery*; Talos honours install-time fields
   (schematic, `install.disk`, the EPHEMERAL `VolumeConfig`) only on the next install. So state is truthful,
   `plan` is clean, and the node runs the wrong image — nx-01 after #1717: `nodeLabels` took, the schematic and
   EPHEMERAL did not. The reconciler's diff is declared (`machines/machines.yaml`, the schematic ids tofu
   outputs) vs live (`talosctl get extensions` — the `schematic` extension's version — and `volumestatus`;
   labels and taints from the API), per node, one gauge each, on the belt (§MB2). It is the detector first,
   the sync's completion condition second.
2. **The pre-merge impact line.** The sentinel's `tofu plan` is blind to this class, so its verdict grows a
   line computed from the PR head's declaration against live: *"this head changes the install of nx-01
   (schematic, EPHEMERAL disk) → one reinstall window"*. That sentence is what the codeowner read refuses;
   a `machines.yaml` typo that would re-image the fleet is caught here, never by the WIP limit. **Built
   2026-09-21** — §MB3 "The install-impact line" (live comparison on the schematic/version axes; the
   layout axes wait on `volumestatus`).
3. **Sync policy in the declaration.** `reconcile: auto | manual` per node in
   `machines/machines.yaml` (absent = manual; `machines/generate.py` refuses `auto` on a non-Talos
   box). A `manual` node still shows its diff as drift; the box does nothing. **Every Talos node is
   `auto`, control planes included**, behind ONE switch — `reconcile_rollout.enabled`, **on since
   2026-09-22**; off, the reconciler owns only `reconcile_rollout.pilot` (wk-03). Hypervisors and
   the router are not Talos and are not reconciled here. See
   [The rollout as built](#the-rollout-as-built).
4. **Runtime gates = `node-maintenance.sh`'s refusals plus a queue.** WIP 1: no second window before the
   first node is Ready, uncordoned and Longhorn healthy. Preflight refusals stay; above them a fleet floor (no
   window while Longhorn is degraded, or while a service's PodDisruptionBudget says no; Garage's says
   no while a zone is down or still resyncing, see [garage.md §Voluntary disruption](garage.md#voluntary-disruption--may-a-zone-go-now-2026-09-22)).
   One attempt per diff, then a parked failed
   state with an alert — a bad disk must never become a reinstall loop. Talos gives the runtime/install line
   mechanically: the box applies machine configs in `no_reboot` mode, so anything needing a reboot fails the
   apply and lands in a window instead — **set 2026-09-22** as `apply_mode = "no_reboot"` on both
   `talos_machine_configuration_apply` resources (`tofu/talos.tf`, `tofu/metal.tf`; the provider default
   `auto` reboots). Talos judges only the v1alpha1 document; other documents (VolumeConfig, HostnameConfig)
   are install-time and pass. The config is rendered against a pinned contract
   (`local.talos_config_contract`, `tofu/talos.tf`), not the install version, so a version bump moves
   installers and declared versions only. **Enforced by the apply loop since 2026-09-22:**
   it auto-applies a Talos config change only when the planned `apply_mode` is `no_reboot`, only on workers
   unless `apply_controlplane_config` is on, and brackets it with the health gate — §MB3 "Talos config applies".
5. **Operation state is the controller's.** The open window, the PXE flag, the step reached: held on the box,
   surfaced as status (a metric, a commit status, a meta-event), never a commit. A flag is set and cleared
   inside one sync — which is why `matchbox.tf` holds no per-node group and FU-244 moves today's transient
   flags out of the tracked tree (`flags.local.tf`, gitignored; a live flag shows as drift until unflagged).

**Layers 3–5 are `mgmt/scripts/mgmt-reconcile.sh`, the `mgmt-reconcile` unit + a
`*:4/10` timer** — hand-rolled, another box loop in the belt/apply style, because the FU-242 spike
ruled the controller substrate out ([`spikes/tofu-controller-on-the-box.md`](spikes/tofu-controller-on-the-box.md)).
Each tick, for the `auto` nodes only:

- **Declared** = `node_install_targets` from `main`'s *applied* state — the expression the upgrade verb
  passes as `--image`, so a merged declaration syncs once the apply path has applied it, never before.
  **Live** = `mgmt-probe.sh`'s own `check_nodes` (`NODE_TARGETS_JSON` = the auto nodes, `DRY_RUN=1`) —
  one diff, used as the trigger and again as the completion condition.
- **A node that was not read is not acted on.** An absent `reachable` / `version` / `schematic` axis
  (§MB2: a failed read publishes nothing) means no action this tick: the node keeps its state and is
  in neither the in-sync nor the behind set. The same holds for the completion read after a sync: a
  verb exit 0 followed by an unreadable read is neither "synced" nor a park — the node is `pending`
  with `.unconfirmed` in `state.json`, and the next readable tick settles it (diff zero → idle, with
  the verb's time as the rollout's `synced_at`; a readable non-zero diff → the `diff-disagrees` park).
  That wait has a deadline: still unreadable 1 h after the verb returned
  (`RECONCILE_UNCONFIRMED_TIMEOUT`), the node is **`parked`, cause `unconfirmed`** — `MgmtReconcileParked`
  reports it — and it clears like a `verb-failed` park (diff zero AND `node-maintenance.sh verify`).
  A node that simply cannot be read, with no sync owed, is `MgmtNodeReadFailing` at 2 h (§MB2).
- **A diff is acted on only when it is seen twice.** The same diff — node, declared key, drifting
  axes — must be read on two consecutive ticks before the node is synced, starts or joins a rollout,
  or gets the pressure taint. The first reading is recorded (`.seen` in `state.json`: key, axes,
  first-seen time) and the node is `pending`, "install diff seen once"; a tick that reads anything
  else (clean, other axes, another key, unreadable) drops the sighting. Every node's sighting is
  recorded on the tick it is first seen, so a fleet confirms together: one tick (10 min) per
  declaration, not per node. While a first sighting waits for its second tick a running rollout is
  not judged done — but only for a sighting declared at a version NEWER than the rollout's target: a
  newer declared target re-keys every node at once, and the tick in between must not end the rollout
  it is about to supersede. Any other first sighting holds nothing open.
- **A confirmed version or schematic gap** → `node-maintenance.sh upgrade <node>`, run INSIDE the oneshot (the
  unit is the window). Everything the verb already refuses on stays the verb's: preflight, its WIP 1
  (another node cordoned or NotReady), the fleet floors (Longhorn degraded, a PodDisruptionBudget
  spanning several nodes already at 0, CNPG instances), the FU-033 gate, the post-install verify. The
  drain respects every PDB; one that does not complete is a refusal (exit 2, uncordoned, retried next
  tick), never a park. The verb knows no service: Garage's "may a zone go" lives in its own budget
  ([garage.md §Voluntary disruption](garage.md#voluntary-disruption--may-a-zone-go-now-2026-09-22)). The loop adds WIP 1 across windows it did
  not open — ANY live [declared window](glossary.md) (`agents/seat-window.sh`'s record) refuses the tick,
  the target's own included (the check runs before the verb opens its window, so a window there is a
  person's hands-on work), unless it is on the target and opened with `--admit-reconciler` — the
  attended sync, 2026-09-22 — and one sync per tick, the rest queued. The record is a sign on the
  door, not a lock (`open` is a blind merge patch; an undeclared drain is invisible to it): the hard
  serialization stays the verb's live WIP 1.
- **One attempt per declared target** (`version/schematic`). The verb's exit 2 is a refusal with nothing
  touched → `pending`, retried next tick. Exit 4 is a declared path no retry can pass — a cross-minor downgrade or a
  skipped minor — → `parked` at once: across a minor Talos backs out only by `talosctl rollback` or a
  reinstall — and `talosctl rollback` only briefly: **after a good boot Talos removes the upgrade
  fallback** (`removing fallback entry` in machined's log — nx-01, 2026-09-22), so it works only in the
  short window after the upgrade reboot; after that a cross-minor back-out is a reinstall. **Within a
  minor, reverting the declaration IS a rollback** (2026-09-22): the verb allows
  a patch downgrade, and Talos's older installer refuses on its own, before touching disk, if the
  running config holds a document it does not know. Any other failure, a zero exit that leaves the diff non-zero, or
  a sync the loop died in (found `syncing` by the next tick) → **`parked`** on that key, never retried.
  A new declared key clears any park. **The attempt itself is on record, and outlives its park**
  (2026-12-10): `state.json` holds `.attempt` {key, at, outcome} per node, written when the verb
  returns 0 (`ok`), 4 (`impossible`) or any other code but 2 (`failed`), or when a sync is found
  interrupted — never on exit 2, whose retries stay unlimited. While the record names the declared
  key, a confirmed diff on that key is never synced again: the node parks with cause
  **`attempt-spent`**, its reason naming when the attempt ran and how it ended. Like `diff-disagrees`
  that park goes back to idle when the diff reads zero, but the record stays, so the next confirmed
  diff on the key parks again. Only a new declared key retires the record, or a human (below): a node
  that leaves the reconciler's scope (`reconcile: manual`, a smaller pilot, the rollout switch off)
  loses its state and its series, but keeps `.attempt` and its attempts counter, so coming back in
  scope does not buy a second sync on the same key. On
  2026-12-09 the rule did not survive its own park: sync ok → a failed read parked the node
  `diff-disagrees` → a clean read cleared the park → the next failed read synced it again (wk-01
  thirteen times in 12.5 h). This record is also what keeps a node from being synced twice in one
  rollout; a node the rollout marked `already` (on the target when it started) has no attempt on
  record and may be synced once. **What the diff reaching zero means depends on the park's
  recorded cause** (FU-276, #1884): a `diff-disagrees`, `impossible` or `attempt-spent` park clears
  on diff zero — the diff is what failed. A **`verb-failed`, `interrupted` or `unconfirmed`** park does not: the version is usually
  already right (nx-01 rebooted onto the target, the verb exited 1 on a hung cilium-agent, and the
  diff "cleared" the park two minutes later with the node off the pod network). It clears only when
  the read-only **`node-maintenance.sh verify <node>`** passes — Ready and uncordoned, Longhorn back,
  the budgets over its pods whole and none spanning nodes at 0, CNPG full, the declared version and
  schematic, and cilium-agent on *that* node Ready and holding the apiserver backend — re-asked every
  tick; until then the node stays `parked`, out of the in-sync set, and the rollout does not count it.
  An unreadable check is a fail. **The failed verb's window** (it deliberately exits 1 with its window
  open) **is closed by the reconciler at park time** — `node-maintenance.sh silence-close <node>`,
  which touches only the verb's own silences and its `--by node-maintenance.sh` declared record, never
  a seat's window — so the broken node's alerts reach a person, the park is the one record, and the
  next tick is not refused by a leftover window until `SILENCE_HOURS` runs out (option (i) of #1884;
  the same on an `interrupted` park). A node the verb left cordoned still stops the next sync through
  the verb's own live WIP 1. By hand: `rm /var/lib/mgmt/reconcile/state.json` once the node is whole
  — that drops every park, attempt record, sighting and attempt counter (or edit the one node's entry).
- **Not reconciled, reported only:** labels/taints (tofu's apply path owns them — `MgmtNodeLiveStateDrift`),
  `ephemeral_disk` (reinstall-class — a human window), anything on a `manual` node. With the rollout
  switch off a declared `controlplane` is refused even if marked `auto`; with it on, a control plane
  syncs through `controlplane-upgrade.sh`, last. The loop never runs tofu.
- **State** = `/var/lib/mgmt/reconcile/state.json`; **status** = `mgmt_reconcile_node_state{node,state}`
  (idle | pending | syncing | parked) + `mgmt_reconcile_sync_started_timestamp_seconds{node}` +
  `mgmt_reconcile_sync_attempts_total{node,outcome}` (ok | failed | impossible | interrupted — one per
  real attempt, never for an exit-2 refusal; published at 0 from a node's first tick; kept in
  `state.json`, so clearing that file restarts it, an ordinary counter reset; it survives the node's
  time out of scope) through the textfile. Alerts (`argocd/resources/mgmt-metrics/`, promtool-fixtured): `MgmtReconcileParked` (5m),
  `MgmtReconcileSyncStuck` (a window past 3h; the unit's hard stop is 5h, after which the next tick parks),
  `MgmtReconcileSyncLoop` (three real attempts on one node in 6h, read from the attempts counter, so a
  gate refusing the node every tick cannot fire it; with one attempt per key on record it means three
  declared keys in 6h, a human clearing `state.json`, or the guard bypassed),
  `MgmtReconcileLoopStale` (no evaluation for an hour with no sync open), `MgmtReconcileMetricsAbsent`.
  A long `pending` has no alert of its own, because each way to stay pending has one: a diff that never
  syncs is `MgmtNodeInstallDrift` / `TalosFleetVersionSplit` at 24h, a node the box cannot read is
  `MgmtNodeReadFailing` at 2h, and an unconfirmed sync parks after 1h (`MgmtReconcileParked`).
- The state machine is fixture-tested against a fake verb: `devbox run mgmt-reconcile-test` (also run by
  `mgmt-policy-test`, which CI runs on every `mgmt/scripts/mgmt-*` change). The unit is `restartIfChanged =
  false`: a `mgmt-pull` activation must never kill a window mid-install.

Not built here: layer 5's PXE flags (FU-244 — the verb in use is an in-place upgrade, which needs none) and
any sync of the reinstall class.
6. **BMC duty, split by caller on one inventory.** The same primitives (power, boot-device override, SOL,
   virtual media where Redfish exists) serve two callers: the reconciler for lifecycle on `reconcile: auto`
   nodes (Tinkerbell's Rufio is the prior art — a `Machine` per BMC, power/boot Tasks over bmclib), and the
   human for hypervisor reinstalls and recovery (ISO over virtual media, BIOS over SOL) — a runbook, never a
   loop. `machines.yaml` gains `bmc:` beside `plug:`; `node-maintenance.sh` is the first caller.
7. **Two networks.** The box's second NIC is the management-network leg and the BMCs (the Nutanix
   twin's two IPMI ports) sit behind it, so nothing but the box can speak to BMC firmware (it is
   unpatchable). The segment is `192.168.15.0/24` ([`ip-plan.md`](ip-plan.md)) on its own 5-port
   switch. Addressing is static, set in each BMC; the addresses live in `machines.yaml` `bmc:`
   (item 6) and are rendered into the box's hosts file; there is no DHCP server on the segment and
   no route to it from the LAN. Open: the factory BMC credentials rotated into wallet entries
   (`<node>-bmc-password`) that the maintenance verbs read — FU-288.

   **LIVE since 2026-10-31.** Each address mirrors its owner's LAN last octet: the box's
   mgmt NIC `192.168.15.53` (the TP-Link card, `enp2s0`, matched by MAC in
   `mgmt/nixos/hosts/mgmt/default.nix` like the LAN leg), `nx-01-bmc` `.15.58`, `nx-02-bmc` `.15.59`
   (`machines.yaml` `bmc:`, rendered to `mgmt/nixos/hosts/mgmt/bmc.json` for the box's hosts file and
   the verbs). The 5-port carries exactly three cables — `enp2s0` and the two NX dedicated IPMI ports,
   no uplink — so only the box reaches a BMC (the jail's direct path was probed dead after the move).
   The mgmt leg is `RequiredForOnline=no`: a dead switch must never hold `network-online.target` (a
   degraded systemd fails mgmt-confirm's gate). Both BMCs are pinned to the **dedicated** LAN port
   (`raw 0x30 0x70 0x0c 1 0`; read back `raw 0x30 0x70 0x0c 0` → `00`) — the factory **failover**
   mode (`02`) falls back to the host's LAN1 when the dedicated port has no link at BMC boot, which
   would put a BMC back on the LAN.

   **Adding a BMC** (the move's recipe, reusable): add its `bmc:` entry, and have the box carry a
   transition address on its LAN NIC (`192.168.15.254/24`, route metric above the mgmt NIC's) for as
   long as the BMC is still cabled to the LAN. Over its current LAN address: `lan set 1 ipsrc static`
   (keeps the address), `netmask 255.255.255.0`, then `ipaddr 192.168.15.x` (the session drops there).
   No gateway step: the X10 firmware REFUSES `defgw ipaddr 0.0.0.0`, and clears the old gateway to
   `0.0.0.0` by itself once the address leaves its subnet. Pin dedicated, move the cable, verify with
   `devbox run bmc -- <node> lan print 1` (`ip route get` on the box names `enp2s0`), drop the
   transition address and the BMC's DHCP reservation. Recovery if one goes dark: an in-band
   `ipmitool` (KCS, no network) from the host's shell, if it has one.

   **Access from the operator's workstation.** SSH forwards TCP only and IPMI-over-LAN
   is UDP 623, so the two kinds of access take two paths, both through the box, as one `mgmt/scripts`
   verb behind `devbox run` tasks:

   | Need | Path | Command shape |
   |---|---|---|
   | ipmitool — power, sensors, `chassis bootdev`, SOL | ipmitool runs ON the box (`ssh -t` for SOL); the wrapper sends the password over the ssh session's stdin, the box side exports it as `IPMI_PASSWORD` and runs `ipmitool -E` (which reads that variable) — never argv | `devbox run bmc -- nx-02 power status` / `-- nx-02 sol` |
   | web GUI (443), HTML5 iKVM, virtual-media upload | `ssh -L <local>:<bmc>:443` through the box; the task picks a free local port and prints `https://localhost:<port>` | `devbox run bmc-web -- nx-02` |

   Considered and not taken as the default: a WireGuard peer for the workstation on the box (routes UDP
   too, so raw ipmitool/Java iKVM work unchanged — but the workstation then reaches BMC firmware directly,
   which is the thing the segment removes; the fallback if the wrappers prove clumsy); `sshuttle` (TCP-only,
   so no gain over `-L`); a socat UDP relay (fragile for RMCP+ sessions). The jail uses the same two
   tasks — it already has ipmitool in its image, but after the move only the box can reach a BMC.

**The substrate is the hand-rolled box loops.** A single-node k3s with Flux's source controller +
tofu-controller as the reconcile engine was spiked and rejected (FU-242):
[`spikes/tofu-controller-on-the-box.md`](spikes/tofu-controller-on-the-box.md) §Verdict. Prior art
and why none of it fits as-is: Flux tofu-controller and Burrito (the model, but in-cluster state +
creds), Atlantis (the sentinel by another name, pre-merge apply), Sidero Omni / CAPI+CAPT /
Tinkerbell / Metal3 (the metal half).

**Where it stands (2026-11-12).** The operator's sequence was box first, control planes second,
router last, and every step of it is live: the diff belt (FU-235), the impact line, the box-run
maintenance verbs, `reconcile: auto` with WIP 1, ADR-133's three control planes, the CARP pair
([`router-move.md`](router-move.md) §Status) and the management network (item 7). The fleet
rollout switch has been on since it rolled 13/13 nodes to v1.14.1 (#1879, 2026-09-22); the latest
rollout took 14/14 nodes to v1.14.8 (#5571, 2026-12-26 → 27, §The capability ledger).
Open on this section: the `install_disk` axis (FU-235),
PXE flags inside one sync (FU-244), a BMC path in the maintenance verbs (FU-288).

### The rollout policy — forward by default, less than a day

The reconciler syncs one node per tick with WIP 1 and nothing else. That is enough for one `auto` node
and not for a fleet: a symptom two hours after the last node is done meets "what changed in the last
24 hours?", which always names the upgrade, and with every node on the new version the claim cannot
be tested. The rules:

- **Default forward.** A new alert on its own neither halts nor reverts a rollout, and the responder
  never reverts. Rolling back on the first alert means never moving forward in practice: the symptom may be a fluke or
  a stack's own change, and a single stack's CI that a script update fixes is not a platform verdict.
  **But a broken workload PAUSES it, never reverts it** (FU-278, operator 2026-09-22): a PLATFORM
  workload (any namespace that is not a stack's app namespace) unhealthy since the rollout started, or
  an important stack workload (≥ 2 replicas/instances or a PodDisruptionBudget) unhealthy on the SAME
  revision it had then, holds the next window until it is healthy again or a human acks. A stack
  workload on a new revision, or a stack singleton, is the stack's own business — logged, never a
  hold. The 2026-09-22 rollout is why: wk-04's window moved Forgejo onto hp-01, where it crash-looped
  (the FU-277 DNS trap), and the rollout took cp-01, cp-02 and wk-metal-02 down after it — between
  windows it read node Ready, cilium and multi-node budgets, which a single-replica Deployment never
  moves. [The hold as built](#the-rollout-as-built).
- **Revert is a human commit**, backed by a **differential** signal: worse on upgraded nodes than on
  not-yet-upgraded ones, starting after each node's own upgrade, seen across stacks. Only that
  evidence halts the rollout automatically. Within a minor the reverted declaration is then a
  rollback the reconciler runs (`node-maintenance.sh upgrade` allows a patch downgrade within a minor since #1867, and refuses a cross-minor one with exit 4, which the reconciler parks); across a minor it is `talosctl
  rollback` — only while the upgrade fallback exists, i.e. shortly after the upgrade reboot (Talos
  removes it after a good boot) — or a reinstall.
- **Less than a day, end to end.** Drift from git is a tax: with master at 1.14.2 and the fleet split,
  nobody can say which version a node runs without looking. `TalosFleetVersionSplit` /
  `MgmtNodeInstallDrift` at 24 h are the rollout's deadline, not a threshold to tune.
- **Soak = evidence, in hours, never wall time.** A canary stage ends when each canary TYPE has been
  exercised on the new version, with a timeout: nx-01 after one ride + one ARC job, wk-03 after ARC
  jobs, a storage node after a Longhorn replica rebuilt onto it with its Garage zone healthy, a
  control plane after its etcd member is healthy and its apiserver serves. Time passing on an idle
  node proves nothing.
- **The rollout creates the pressure.** Workloads do not move to a new node on their own (a CNPG
  instance stays where it is until evicted). So a rollout taints every not-yet-upgraded node
  `PreferNoSchedule` (e.g. `homelab.io/talos-behind`) and clears the taint as each one upgrades. Every drain then lands its
  pods on upgraded nodes, and the new version carries real work within hours. That same load is what the
  differential compares. A preference, so it never blocks scheduling when the upgraded nodes are full.
- **One rollout per substrate** (Talos), not a soak matrix per component. Per-component soaks end in
  every node running a unique combination — the 500-feature-flags failure.
- **Order:** the canaries first, then the least dangerous pool first — ephemeral, regular, the Garage/Longhorn zones, the
  control planes — as `node-maintenance.sh order` already ranks them.

**The exercise predicate:** `mgmt/scripts/mgmt-rollout-evidence.sh <node> <since>` answers
"has this node carried its own kind of work on its current install since then?" — exit 0 yes, 1
not yet, 2 cannot tell (any read failed; the caller asks again, and owns the timeout). It types the
node from live facts, never a list, and every type that applies must hold:

| Type | Is one when | Evidence since `<since>` |
|---|---|---|
| control plane | label `node-role.kubernetes.io/control-plane` | etcd service healthy, its member a voter with no errors; `kube-apiserver-<node>` Ready and `/readyz` ok on the node's own IP |
| ARC | label `homelab.io/ephemeral=true` **and** ≥ 14 runner pods there in the 7 d before | ≥ 1 job concluded `success` on a runner pod placed there |
| ride | ≥ 14 worker rides (`agent-<project>-…`, controller-less) there in the 7 d before | ≥ 1 ride created since then reached `Succeeded` there |
| Longhorn | a replica CR placed there | ≥ 1 replica running on a `healthy` volume, either rebuilt since then (`healthyAt`) or reused across the reboot under an instance-manager pod of the current boot (started ≥ min(since, the node's Ready transition): Longhorn keeps a reused replica's old `healthyAt`) |
| Garage | a Garage zone named after the node | the zone connected in every peer's view for 10 min |
| worker | none of the above | ≥ 1 non-DaemonSet pod scheduled since then that is Ready or Succeeded |

A label alone never makes a type: the history threshold is what keeps a node that sees a ride every
few days from holding a stage for days. The ARC job outcome reads
`github_ci_job_completed_timestamp{runner_name,conclusion}` from the GitHub exporter, joined to the
runner pod's node. The runner pod is deleted seconds after its job, and kube-state-metrics saw 6 of
~100 such terminations in 6 h. A stale exporter, or one without that series, reads as "cannot tell",
never as "no job". Fixtures: `devbox run mgmt-rollout-evidence-test`.

**The differential:** `MgmtRolloutDifferential` (`argocd/resources/mgmt-metrics/`, group
`mgmt-rollout`) is the one automatic halt. PromQL cannot order version strings, and a rollback
drill moves nodes down. So **upgraded** means "this node's current Talos version first appeared in
the last 2 d" (`kube_node_info{os_image}`). **Behind** means "on a version no node moved to in that
horizon". A node that ran the new version before the horizon is on neither side. The alert compares
two per-node signals, each averaged per node and zero-filled:

- **container-restarts** — containers with a restart in the last hour
- **unready-pods** — scheduled, unfinished pods not Ready, averaged over 30 min

An upgraded node is compared only 75 min after both its version change and its last boot, which
excludes the upgrade's own DaemonSet restarts. It fires when all of these hold for 30 min:

- the upgraded mean is ≥ 3× the behind mean + 1
- the upgraded side has ≥ 3 restarting containers or ≥ 2 unready pods, in ≥ 2 namespaces
- ≥ 2 nodes are still behind

Replayed against 2026-09-21 06:00Z → 2026-09-22 08:00Z (the 1.13.2 → 1.13.10 roll, the wk-03 1.14
canary and its rollback drill), it stayed silent throughout. Without the 75-min settle, the same
replay reads 2.3–3.0 restarts per upgraded node across 3–4 namespaces during the 09-21 roll,
against about 0 behind. That is the reboot transient, and the settle window is what keeps it out of
the comparison. The promtool fixture fails if any single guard is loosened.

**The stages, the repel taint and the halt read** are the orchestration in the next section.

### The rollout as built

`mgmt/scripts/mgmt-reconcile.sh`, same unit and timer, same one-sync-per-tick oneshot — every guarantee
above holds unchanged (WIP 1 incl. declared windows and `--admit-reconciler`, one attempt per
declared key → park, the verb's exit 2 = retried refusal / 4 = parked impossible path,
`restartIfChanged = false`, the metrics). What the switch adds is **which node a tick may sync**:

- **The switch** is `reconcile_rollout.enabled` at the top of `machines/machines.yaml` — a commit,
  so flipping it is reviewable and the box picks it up on its next pull. **On since 2026-09-22**
  (operator; built off, #1876). **Off:** the reconciler owns only `reconcile_rollout.pilot` (wk-03), first candidate in inventory
  order, control planes refused — the pre-rollout behaviour, pinned by running the whole original
  test suite a second time with the switch explicitly off. **To flip:** set `enabled: true` in a
  one-line PR; nothing moves until a declared bump is applied. Flipping it off mid-rollout lifts the
  taints and retires the record; nodes already moved stay where they are.
- **Target.** A rollout moves ONE declared version: the newest declared version among the `auto`
  nodes with a **confirmed** diff (seen on two consecutive ticks, §MB4) — one reading never starts a
  rollout. Why it started is on record: `rollout.json` `.cause` lists the nodes whose confirmed diff
  did, each with its drifting axes, declared key, first-seen and confirmed times; the `START` line
  logs it, and `mgmt_reconcile_rollout_cause_info{node,axes,key}` carries it until the rollout is
  done; a supersede writes the new target's cause there and keeps the old one in its `superseded[]`
  entry (on 2026-12-09 a rollout to the version every node already ran started off one failed read,
  and nothing recorded why). Its members are the nodes declared at it — a node that already runs it (the
  tofu canary override, `var.nodes.*.talos_version`) is a member that is already done. A node
  declared at another version waits, `pending`, for this rollout to end: one rollout at a time.
- **Stage `canary`.** One canary per node **type** — `class/role/schematic/storage`, storage =
  `order`'s GARAGE=yes or LH>0 (`ORDER_FORMAT=tsv`, the ranking's own columns) — the least risky of
  each, synced one per tick in rank order. A type whose member already runs the target uses that
  node and skips the sync. Control planes are never canaries: they go last, and
  `controlplane-upgrade.sh`'s post-check (etcd member healthy, apiserver serving) IS their
  predicate. Then the stage waits until `mgmt-rollout-evidence.sh <node> <synced-at>` exits 0 for
  every canary (1 and 2 = not yet; a missing script = not yet, logged once), bounded by
  `RECONCILE_CANARY_TIMEOUT` (4 h). **On timeout it advances anyway** — default forward — with
  `mgmt_reconcile_rollout_canary_timed_out` = 1 and **`MgmtRolloutCanaryTimedOut`**.
- **Stage `fleet`.** The rest in `node-maintenance.sh order`'s ranking, workers first; a control
  plane only when no worker of the rollout is left to sync, one at a time, through
  `controlplane-upgrade.sh <node>` (which now keeps the same 2/4/5/1 exit contract: its gates refuse
  with 2, the shared verb's 4 and 5 pass through, a failure after the install is 1). Exit 5 is the
  verb's schematic guard — a sync that would add or remove extensions needs a human's
  `ALLOW_SCHEMATIC_CHANGE=1`, so the node parks with cause `needs-human` (nothing touched, no attempt
  on record) and clears on diff zero, after the attended re-image. A parked node does
  not block the stages — the verb's own WIP 1 does, live.
- **`halted`.** Before any rollout sync the loop reads `ALERTS{alertname="MgmtRolloutDifferential"}`;
  firing — or unreadable (an unreadable gate is a no; **`MgmtRolloutHaltUnreadable`** after 1 h) —
  stops new syncs and lifts the pressure (no more work pushed onto nodes that look worse). It
  resumes where it was when the alert clears. It never reverts anything. The same stage carries the
  workload-health hold (next bullet), read after the differential; the differential's reason wins
  when both apply.
- **The workload-health hold (FU-278).** At rollout start (before the first canary) the loop
  snapshots every workload into `rollout.json` (`.wh.baseline`) through the read-only
  `node-maintenance.sh workload-health` — one JSON line per workload keyed by its TOP OWNER (a pod's
  ReplicaSet → its Deployment; StatefulSet; DaemonSet; a CNPG pod → its `Cluster.postgresql.cnpg.io`;
  other owner kinds as themselves; bare pods — agent rides —, Job/CronJob/Workflow pods, ARC runner
  pods and finished pods excluded), with a **revision** (Deployment: the current ReplicaSet's
  pod-template-hash; StatefulSet: `updateRevision`; DaemonSet/other: the pods' revision hash; CNPG:
  the pods' image), a **class** and a **healthy** verdict. Unhealthy = any counted pod with a
  container or init container in CrashLoopBackOff / Error / ImagePullBackOff / ErrImagePull /
  CreateContainerConfigError, or not Ready for more than `WH_NOT_READY_GRACE` (5 min, from the Ready
  condition's `lastTransitionTime`). **Classes** come from the live AgentStack claims: a stack's app
  namespaces are its claim's repo names (a fixer repo's namespace IS its repo name —
  `argocd/resources/agentstack/xrd.yaml`), the `platform` claim's own repos excluded; everything else
  — `<stack>-agents`, `agent-coordinator`, `forgejo`, `garage`, … — is PLATFORM; a stack workload is
  STACK-IMPORTANT with ≥ 2 replicas/instances or a PDB over its pods, else STACK-SINGLETON. Claims
  unreadable = the whole read unreadable. **The rule**, evaluated right after each window returns and
  again before each next one: a workload unhealthy now that was healthy (or absent) in the snapshot —
  PLATFORM → hold whatever its revision; STACK-IMPORTANT on the snapshot's revision → hold; a new
  revision or a STACK-SINGLETON → logged once per revision. Already unhealthy at the snapshot → never
  holds. An unreadable read, or no baseline yet → hold (`workload-health-unreadable`). The hold is the
  differential's `halted` stage with reason `workload-health`: no new sync, the pressure lifted,
  nothing reverted, each workload named with revision and since-when (the journal, the nodes'
  `pending` reasons, `mgmt_reconcile_rollout_workload_held{workload,class,revision}`). It releases
  when the held workloads are healthy again, or on a **human ack**: `touch
  /var/lib/mgmt/reconcile/workload-health.ack` on the box — every workload held at that moment stops
  holding for the rest of this rollout (`.wh.acked`), the file is consumed, and a workload that goes
  bad later still holds. Not on a revert rollout (the differential's carve-out: the revert is the
  fix). **`MgmtRolloutHeldOnWorkloadHealth`** after 30 min. **Replayed** against 2026-09-22
  (fixtures reconstructed from kube-state-metrics, `scripts/fixtures/workload-health-2026-09-22/`):
  with the 09:45Z baseline it holds at 12:54:45Z — the read before cp-01's sync — on exactly
  `forgejo/Deployment/forgejo@68f79d44d9` (init `configure-gitea` CrashLoopBackOff), and at 10:30:45Z,
  before wk-metal-04's window, on `garage/StatefulSet/garage` (garage-2 not Ready 23 min after its
  zone's window — the backlog ADR-140's budget now answers); every other pre-window read of that day
  is clean.
- **The kata probe (gap register [G18](dependency-upgrades.md#gap-register--open-rows); operator, 2026-12-29).**
  A Talos patch can carry a kata major, so the rollout runs its own test instead of waiting for a
  ride to fail (#5611). Once the first `kata: true` node runs the target, in the same tick,
  `mgmt/scripts/mgmt-kata-probe.sh` starts one throwaway kata pod on it: a client must reach a
  Docker daemon through the rides' own `docker-run` volume (read as data from the launch island's `pod_place.py`, never executed: it has no code owner) and run a
  hello-world container. Once per target: every kata node installs the same image. Failed → stage
  `halted`, reason `kata-probe`; could not run → `kata-probe-unreadable`. Neither times out, unlike
  the canary evidence, and a held rollout is not `done`. The probe repeats every tick and a pass
  resumes, or a human's `touch /var/lib/mgmt/reconcile/kata-probe.ack`. Never on a revert.
  **`MgmtRolloutHeldOnKataProbe`** after 15 min. Not covered: the ride's Longhorn block device,
  image pulls, the network. Run by hand: `devbox run -- bash mgmt/scripts/mgmt-kata-probe.sh <node>`.
- **Revert.** A declared target OLDER than the last rollout's is a human revert commit: a `revert`
  rollout with no canary stage, not halted by the differential (that is what asked for it), the
  nodes the last rollout moved first. Within a minor the verb allows it; across one it is exit 4 →
  parked.
- **Supersede.** A NEWER target mid-rollout (a patch merged): the not-yet nodes switch to it and
  skip the intermediate version; the nodes already on the old target wait for the NEXT rollout
  (which, being the same target, starts at `fleet`); the stage restarts at `canary`, because the new
  version has proved nothing yet. Recorded in `superseded[]`. The fleet may briefly hold three
  versions (not-yet, old target, new target) — the price of never re-syncing a node twice in one
  rollout (held by the attempt record, §MB4: a second confirmed diff on the same key parks
  `attempt-spent`; such a park does not block the stages and keeps the node in the behind set).
- **Pressure.** Every member not on the target carries
  `homelab.io/talos-behind=<target>:PreferNoSchedule`; removed from a node the moment its sync
  completes, from all when the rollout ends, halts, or the switch goes off. Idempotent, and no other
  taint key is ever read or written. The belt's taint axis compares only keys tofu declares, so the
  taint is not drift.
- **State + status.** `/var/lib/mgmt/reconcile/rollout.json` beside `state.json` (its own file:
  `rm state.json` to clear a park must not restart a rollout) — target, kind, stage,
  `started_at`/`stage_since`, `cause`, canaries by type, evidence times, per-node `synced_at`,
  `superseded[]`, `kata_probe` (target, node, result, detail). Series: `mgmt_reconcile_rollout_stage{target,kind,stage}`,
  `…_started_timestamp_seconds`, `…_canary_wait_started_timestamp_seconds`,
  `…_canary_exercised{node,type}`, `…_canary_timed_out`, `…_halted{reason}` (`differential`,
  `unreadable`, `workload-health`, `workload-health-unreadable`, `kata-probe`, `kata-probe-unreadable`),
  `…_workload_held{workload,class,revision}`, `…_kata_probe_held{node,result,detail}`,
  `…_node_synced_timestamp_seconds{node,target}`, `…_cause_info{node,axes,key}` (while not `done`) —
  emitted only while the switch is on. The rollout's
  alerts live in `argocd/resources/mgmt-metrics/reconcile-rollout.yaml`; the 24 h deadline is NOT
  re-alerted there — `TalosFleetVersionSplit` / `MgmtNodeInstallDrift` already are it.
- **Unit.** Unchanged: one sync per tick keeps the unit a window, and `TimeoutStartSec = 5h` already
  covers the CP verb (its extra snapshot + cilium roll are minutes on top of the shared verb).
- **Tests:** `devbox run mgmt-reconcile-test` — fake verb, CP verb, ranking, evidence, Prometheus
  and kubectl: canary-per-type selection, the override canary, evidence gating and timeout-forward,
  CPs last via the CP verb, halt + resume (and unreadable), taints on/off without touching other
  keys, supersede, revert, one-rollout-at-a-time, the switch off mid-rollout; the 2026-12-09 replay
  (a read that lies on and off starts nothing on one sighting and syncs a key once), unreadable
  reads before and after a sync, the cause record and the attempts counter; the workload-health
  hold (snapshot, each class, the revision split, absent/already-unhealthy, unreadable read and
  baseline, the ack, the after-window read, revert exempt, the 2026-09-22 replay) and the
  `workload-health` read itself against synthetic dumps.

## MB5. The upgrade lease — commit-confirm on a deadline (ADR-150)

**The class.** An upgrade whose dependency cone holds the detector that would judge it — kube-prometheus-stack
IS Prometheus + Alertmanager; a node-by-node substrate rollout — cannot be reverted by an alert: the bump
that stops Prometheus stops the alert that would name it, and no absence read can tell a bad bump from a
full disk. [ADR-150](adr.md) rules COMMIT-CONFIRM instead, with this box as the actor because it is
outside every cluster cone: the actor DECLARES the upgrade with a deadline, VERIFIES and DELETES the
declaration, and the box REVERTS whatever is still declared past its deadline. The box never diagnoses — an
expired [⚓ upgrade lease](glossary.md) has exactly one meaning, "this upgrade was not confirmed", which is
what makes a dumb box safe. A healthy roll that outlasts its deadline reverts; the fix is that subject's
deadline, never a smarter box.

**The record** (the cluster half, `argocd/resources/kube-prometheus-stack-lease/`): one ConfigMap per
in-flight upgrade in ns `agent-coordinator` — a sibling of the `responder-window` registry, read on the same
path (§Declared windows hold the apply loop, FU-300) — label `homelab.teststuff.net/upgrade-lease=true`,
`creationTimestamp` = started, data `subject` (the Application file) / `chart` / `sha` / `from` / `to` /
`expected-end` / `max-end` / `by` / `reason`. ONE decisive field: `expected-end`; a renewal moves it, never
past `max-end`. The Application's **PreSync** hook creates it when the sync starts (the cluster's clock, so
ArgoCD's git-poll lag and this box's tick are both outside the window; no sync → no lease → no revert); the
**PostSync** hook runs the subject's REAL checks and deletes it. ⛔ A declared window HOLDS the apply loop
(§MB3) and NEVER this timer: a window arms nothing, and an unconfirmed upgrade reverts whether or not a
seat has one open.

**The loop** — `mgmt/scripts/mgmt-lease.sh`, `mgmt-lease.timer` at `*:3/5` (offset from the sentinel's
`*:0/5` and the apply loop's `*:2/5`; the three share one flock), its own clone under `/var/lib/mgmt/lease`,
the policy `policy/mgmt/upgrade-leases.yaml` read from MASTER (the sentinel principle). Per tick: read the
leases (unreadable → PROBE-FAIL, `mgmt_lease_unreadable 1` — never "no leases"); for every lease with
`expected-end` in the past: (1) the ledger — master's pin in the subject file is no longer the lease's
`to`, or a PR for branch `revert-chart-lease-<sha8>` (of the pin commit) exists → `already`; (2) the subject
must be in the policy → else `no_policy`; (3) the **pin commit** is resolved — the lease's `sha` is the revision
the sync ran at, which a delayed sync makes a later unrelated commit, so the loop walks the subject file's last
20 commits at/before it for the newest whose change to the file is exactly the lease's from → to pair (none →
`not_pin_only`), and that commit must be **pin-only** — it touched nothing but the subject `file` +
the policy's `keep` + `regen` files, and inside `file`/`keep` every changed non-comment line is a
`targetRevision:` line with `file`'s one pair equal to the lease's from/to (the predicate of
`argocd/resources/chart-revert/chart_revert.py`) → else `not_pin_only`; (4) the revert: `git revert` of the
pin commit on a branch off master, the `keep` files restored to its FORWARD content (**a lease revert never
downgrades CRDs** — `argocd/platform/prometheus-operator-crds.yaml`, ADR-151) and amended into the one
commit, the `regen` files (the upstream alert list + triage map, rendered from the pin) reverted with it;
(5) push the branch, open the PR (`revert: <chart> chart <to> → <from> (upgrade lease expired)`, labels
`automerge` + `dependencies`, auto-merge armed — the reflex approves, CI gates, never a direct push), its
LAST body line `reverted-charts: <chart>@<to>` = `pin-only-lint` check (h)'s 30-day memory, so Renovate's
re-proposal of the reverted version stays red until a newer one exists. Outcomes: `reverted` · `already` ·
`no_policy` · `not_pin_only` · `conflict` (never forced) · `forward_only` (a box helm apply's lease,
subject `tofu/…` — never reverted, §MB3 "Helm release applies") · `error` (push/PR/label/arm failed — the lease stays,
and the next tick RESUMES where it stopped: a branch already on origin → the PR step, an open PR missing
its labels or arm → labels + arm; never a rebuild, whose new sha could not be pushed over the branch). Metrics via the textfile (job `mgmt-node`): `mgmt_lease_active`,
`mgmt_lease_expired`, `mgmt_lease_revert_total{outcome}` (every outcome pre-initialised at 0),
`mgmt_lease_last_run_timestamp_seconds`, `mgmt_lease_unreadable`. Belts
(`argocd/resources/mgmt-metrics/upgrade-lease.yaml`): `MgmtLeaseRevertFailed` (`now` — the box refused to
guess, a person finishes), `MgmtLeaseExpiredUnreverted` (`dig` — the PR exists but is not landing),
`MgmtLeaseLoopStale`, `MgmtLeaseMetricsAbsent`. Tests: `devbox run mgmt-policy-test` →
`mgmt/scripts/mgmt-lease-test.sh` (a bare fixture origin; the real clone/revert/push path; every GitHub
call recorded).

**The cluster-side reader (operator ruling 2026-10-11).** Alerts about a box-run upgrade
are built on CLUSTER truth, never on this box's self-reported metrics: the box's only useful signals are
lifecycle — started, working, stopped on something — and above all WHICH applies are in flight when several
PRs merged close together, and those must survive the box disappearing for a day. The record already does
(the lease ConfigMaps above); its evaluation did not — `mgmt_lease_active` / `mgmt_lease_expired` are
computed here, so a box that vanished mid-bracket left a lease nobody expired and no alert naming the
unconfirmed upgrade. `argocd/resources/upgrade-lease-reader/` closes that: a 2-minute CronJob in
`monitoring` (its own ServiceAccount; `get`/`list` on ConfigMaps in `agent-coordinator` and no write verb)
reads the label and PUTs one Pushgateway group, job `upgrade_lease_probe` —
`upgrade_lease_info{lease,subject,by,chart,sha,from,to}`,
`upgrade_lease_{started,expected_end,max_end}_timestamp_seconds{lease,subject}`, `upgrade_lease_standing`,
`upgrade_lease_probe_generated_timestamp_seconds` — so a confirmed lease leaves the group on the next run
and an unconfirmed one keeps a name with or without the box. Detector only (detection before fix,
2026-09-09): it acts on nothing, the revert stays `mgmt-lease`'s. Belts (`prometheusrule.yaml` there):
`UpgradeLeaseInFlight` (info, dashboard/API-only — the what-is-in-flight read a seat takes from the alert
list), `UpgradeLeasePastExpectedEnd` (warning — standing past its deadline, unconfirmed whether the box is
alive or not), `UpgradeLeaseOrphaned` (critical, `now` — a lease stands while `mgmt-lease` has not ticked for
15 min or its series are gone with the box: nothing will expire it, the deadline is a person's),
`UpgradeLeaseProbeStale` / `UpgradeLeaseProbeAbsent` (the reader itself). Replay of 2026-10-11's two
brackets (chart 07:04:57→07:17:46Z; engines 07:22:33→~08:50Z, expected-end renewed on progress): InFlight
only — the fixture's first two cases.

**Credential (ADR-150 (5)).** The loop pushes and opens PRs as the box's own identity, the
`homelab-sentinel` App (§Credentials), with `contents: write` + `pull_requests: write` declared in
[`github-apps.yaml`](github-apps.yaml) and granted: the reverts push
(`mgmt_lease_revert_total{outcome="reverted"}` = 2, `GithubAppPermissionDrift` silent — read
2026-11-12). A push the App cannot make lands as outcome `error` with the 403 in the journal and
`MgmtLeaseRevertFailed` firing — loud, never a crash. `MGMT_SHADOW=1` builds the revert commit
locally and logs the would-be push + PR. The subjects are the rows of
`policy/mgmt/upgrade-leases.yaml`; the first is kube-prometheus-stack (`dependency-upgrades.md`
§Worked case), and `chart-revert` (ADR-149) keeps argo-workflows. Last proven: the 2026-10-10
drill, revert #2441 ([`dependency-upgrades.md`](dependency-upgrades.md) §Last proven end to end).

## MB6. The substrate window — the sentinel withholds substrate bumps until a fixed slot (ADR-180)

> **DESIGN — only build orders 1 to 3 are built** (the classifier, which writes one line into the
> verdict comment; the slot's policy block, calendar and Renovate-cron lint; and the shadow status —
> a suffix on the description of a head the window would hold, the hold ledger, the metrics and the
> two alert changes; all three withhold nothing — §Build order). The decision is [`adr.md`](adr.md) ADR-180; the
> tracker is FU-319 ([`follow-ups.md`](follow-ups.md)). Until the rest of the build order lands, a
> substrate bump merges and rolls exactly as §MB3 and §MB4 describe today.

A substrate bump — a new Talos, Kubernetes or Cilium version (dependency class 6,
[`dependency-upgrades.md`](dependency-upgrades.md)) — is the one change whose merge takes nodes
down. Nothing decides WHEN that merge happens: today a person picks the moment by hand, and once
Renovate proposes the bumps (#5578) an armed Talos patch PR merges the minute its review lands, at
any hour. This section designs the **substrate window**
([`glossary.md`](glossary.md)): a fixed slot twice a month in which such a PR may merge, enforced by
the `management-sentinel` status that §MB3 already posts on every head.

**The operator's rulings (2026-12-27) — decided, not re-opened here:**

1. Cluster substrate is Talos, Kubernetes and Cilium. Patches update automatically: Renovate
   proposes, the box applies, the existing scripts watch. A substrate MINOR is handled as a major:
   a `major` PR with the migration-lens read, merged by a person in an attended window. The floor
   is Renovate's 7-day cooldown (ADR-166 as amended).
2. Substrate maintenance happens in a fixed window, twice a month, on the weekend. The proposal
   was "Sunday around 02:00 Tallinn time", to be checked against external traffic.
3. "I would rather leave the PRs open if they are not applied at once, let them merge when the
   window is open." Not merge-early-and-let-the-box-wait.
4. No third required check — the two sentinel checks already slow every PR. The responsibility
   goes into `management-sentinel`: "It is then responsible for calculating the downtime hours and
   when something can merge."
5. "It needs to be stable" before Talos patches run unattended; no CPU overcommit against the
   Kubernetes workers.

What does not move: cluster identities approve and merge nothing (ADR-110). The sentinel only
withholds or gives a status; GitHub's auto-merge does the merge.

### The slot

**The night after the 1st and the 3rd Saturday of the month — Sunday 00:00 to 06:00
Europe/Tallinn for releases, with work expected to be finished by 08:00** (ruled as recommended,
§Rulings 1).

Measured 2026-12-27: `sum(increase(cloudflare_edge_requests_total{host=~"(mcp\\.|www\\.)?minutark\\.ee"}[1h]))`
over 26.8 days, 218,716 requests, bucketed by Europe/Tallinn hour of week. The sample is thin (3–4
values per bucket) and counts every edge request, crawlers included, not only MCP calls.

| 6-hour window (Europe/Tallinn) | Mean requests in the window | Note |
|---|---|---|
| Fri 23:00 – Sat 05:00 | 406 | the quietest of the whole week; starts on a weekday |
| **Sun 00:00 – 06:00** | **443** | busiest single hour seen in it: 461 |
| Sun 02:00 – 08:00 | 572 | |
| Sat 00:00 – 06:00 | 737 | one hour reached 1,712 |
| Sat 22:00 – Sun 04:00 | 4,569 | one hour at 12,657 — a burst at Sat 22–23, seen once |

Sunday hours 00–04 average 39–89 requests an hour; weekday working hours average 400–1,000. So the
operator's Sunday night is confirmed as the quietest weekend night. Three things follow from the
numbers:

- **The slot opens at 00:00, not 02:00.** A full Talos rollout took about 4.5 h of rolling
  (below). Opened at 02:00 it ends near 07:00–08:00; opened at 00:00 it ends inside the quiet
  hours. The cost is the tail of the Saturday-22:00 burst, which was seen once in the sample.
- **Not Friday night**, although its row is the lowest: 406 against 443 is inside this sample's
  noise, the ruling says weekend, and the hour after it is not quiet — Sat 00:00–06:00 averages
  737 with one hour at 1,712, so a Friday-night rollout that runs long meets Saturday-morning
  traffic, where a Sunday one meets 100–155 requests an hour.
- **Releases stop at 06:00, work may run to 08:00.** The two Sunday rows imply roughly 100–155
  requests an hour for Sun 06:00–08:00 (derived from the table, not measured separately) — still a
  quarter of a weekday hour.

**Declared once, as code:** a `substrate_window` key in `policy/mgmt/plan-input.yaml` — the file
the sentinel already reads from master, codeowner-gated under `/policy/`:

```yaml
substrate_window:
  tz: Europe/Tallinn      # an IANA zone name, never a UTC offset
  saturdays: [1, 3]       # the weekends whose SATURDAY is the 1st / 3rd Saturday of the month
  opens: "24:00"          # the end of that Saturday = Sunday 00:00 local
  release_hours: 6        # a PR may be released until Sunday 06:00
  settle_hours: 2         # a release must be estimated to finish by Sunday 08:00
  max_releases: 1         # PRs released per window; a higher value is the operator's (§Rulings 5)
  talos_node_minutes: 19  # the estimate's seed until three syncs of a node type are on record
  mode: shadow            # shadow | on
```

- **The weekend is named by its Saturday, never by its Sunday.** "The 1st Sunday" is ambiguous: in
  9 of the 72 months of 2027–2032 the 1st Sunday comes before the 1st Saturday, so "1st Sunday"
  and "the Sunday of the first weekend" are a week apart, and the Saturday of that weekend can lie
  in the previous month. Anchored on the Saturday, the window Sunday is always in the same month
  (day 2–8 or 16–22) and two windows are 14 or 21 days apart.
- **Time zone.** The box computes the slot in the named zone (`TZ=Europe/Tallinn`, tzdata from its
  closure). In UTC the slot opens on the Saturday itself, at 22:00 in winter and 21:00 in summer.
  Daylight saving changes on the LAST Sunday of March and October (day 25–31), which is never a
  window Sunday, so no window ever contains a clock change (checked for 2027–2032, 144 windows).
- **Renovate's schedule is linted against the file, not generated from it.** The lane PR #5578
  proposes `schedule: ["* * 1-7 * 6", "* * 15-21 * 6"]` — the 1st and 3rd Saturday in UTC, which
  are the same two Saturdays, so a substrate PR is born on the day its window opens. A check
  (in `mgmt-policy-test`, offline) computes the next 24 windows from `substrate_window` and fails
  when Renovate's cron names a different set of days. Generating
  `.github/renovate-global.json` was rejected: `/.github/` is operator-direct, and a generated
  file there would make every slot change two hand edits anyway.
- Renovate's schedule bounds when a branch is created. It does not bound the merge: #5578's body
  states, from Renovate's source, that with `platformAutomerge` GitHub auto-merge is armed at PR
  creation and `automergeSchedule` neither delays nor cancels it. That reading was not re-verified
  for this design; the design does not depend on it, because the hold is the sentinel's.

**As built (build order 2, #5593).** The block above is in `policy/mgmt/plan-input.yaml` as written,
`mode: shadow`; nothing reads `mode` to change behaviour. The calendar is four functions in
`mgmt/scripts/mgmt-lib.sh`, none of which reads the clock — the instant is an argument, in epoch
seconds, and so are the answers:

| Function | Answers |
|---|---|
| `mgmt_window_spec <policy>` | the block as one validated line, or a refusal of the WHOLE block (a field absent or malformed, a zone tzdata does not know) |
| `mgmt_window_list <spec> <from> <n>` | the next n windows whose settle end is after `from`: the Saturday, and the instants it opens, its release hours end and its settle ends |
| `mgmt_window_state <spec> <now>` | `open` (a PR may be released), `settle` (release hours over, settle not) or `closed`, with the window meant — the next one when closed |
| `mgmt_window_next <spec> <now>` | the first window that opens after `now` |

`mgmt/scripts/mgmt-window-test.sh` (part of `mgmt-policy-test`) proves them over 2027–2032 with
the committed policy, re-deriving this section's claims from tzdata instead of quoting them: 144
windows, two in each of the 72 months; every anchor a Saturday on day 1–7 or 15–21; every window
Sunday in its Saturday's month, on day 2–8 or 16–22; in UTC every opening on its own Saturday, 84
at 21:00 (April–October) and 60 at 22:00; release end at 06:00 and settle end at 08:00 on the wall
clock in all 144; the 143 gaps are 14 days (118) or 21 days (25); the 12 clock changes are all on a
Sunday of day 25–31, none on a window's Saturday or Sunday, the nearest 7 days from a window
Sunday; and 9 of the 72 months begin on a Sunday. The lint is `scripts/substrate-window-lint.sh`
(`devbox run substrate-window-lint`; the same script runs inside `mgmt-policy-test` over the
committed pair, and as a `diff-ci` row the pre-push hook selects on an edit of either file).
Readings the build had to fix:

- **Time zone and clock changes are tzdata's, through `TZ=<zone> date`** — no rule about a last
  Sunday is written in the code. The box has it (tzdata in the closure, `TZDIR` in systemd's
  environment; read 2026-12-27) and so does the devbox shell CI runs in. glibc does not fail on a
  zone it cannot find: it reads it as UTC. So every calendar call first checks that the zone
  resolved (an unresolved `Area/City` prints `Area` as its abbreviation), and refuses otherwise.
  The area is letters only, as every IANA area is: glibc prints only the area's leading letters,
  so `Europe_x/Tallinn` printed `Europe`, passed that check and was read as UTC (fixed in #5596).
- **`release_hours` and `settle_hours` are elapsed hours from the opening**, the arithmetic of
  §The budget. They equal the wall-clock 06:00 and 08:00 only while no window contains a clock
  change — which the test asserts for the committed slot, so a slot edit that breaks it reds there.
- **`opens` is a time on the Saturday**, `"24:00"` being its end. An opening that does not exist
  on its day (inside a spring-forward gap) is refused, not moved.
- **`saturdays` admits 1–5.** A month with no 5th Saturday has no such window. The same-month and
  no-clock-change properties are proven for `[1, 3]` only; another choice re-runs the proof.
- **What the lint reads.** The substrate dependencies Renovate proposes are the `customManagers`
  whose `depNameTemplate` is `siderolabs/talos`, `kubernetes/kubernetes` or `cilium/cilium`. Judged
  is EVERY `packageRule` that carries `schedule` or `automergeSchedule` and is not shown unable to
  match one of them — and such a key at the top level (widened in #5596: until then only a rule
  that NAMED a dependency was judged, so a later rule reaching them through `matchManagers`,
  `matchDepNames`, `matchDatasources` or a catch-all overrode the slot unseen; Renovate merges every
  matching rule in order, the later one winning). The key is read at any depth — a rule's own, or
  one nested in a block such as `patch: {schedule: […]}`, and outside `packageRules` any block's.
  A rule is shown unable to match only by a plain
  name list in `matchPackageNames`, `matchDepNames`, `matchManagers` or `matchDatasources` that
  excludes the dependency; a pattern and every other matcher exclude nothing. A preset (`extends`)
  inside a rule that can match fails, at any depth, as does a `schedule:` preset outside
  `packageRules`: neither can be read. Each judged list,
  on its own, must name exactly the next 24 windows' Saturdays — a missing Saturday and an extra
  day both fail — so the order of the rules does not matter. And each proposed dependency must be
  covered: a rule with `schedule` that names it and matches every update of it. With nothing
  proposed and nothing scheduled (master until #5578 lands) it passes and says "no substrate
  schedule declared yet". What the other top-level presets (`config:recommended`, …) carry is not read. A cron is read as five numeric fields,
  day-of-month AND day-of-week (Renovate's reading, as #5578's rule states it from Renovate's
  source — not re-verified here), in UTC; a text schedule, a named day or another Renovate
  `timezone` cannot be read and fails. The hour field is not judged.

**Attended changes do not use the night slot.** A minor, a major, and every Kubernetes bump need a
person (rulings 1 and §Kubernetes below). Their slot is the same weekend's daytime, and it is
opened by the person: a hand release (§Escape hatches) inside a
[declared window](glossary.md). Rejected: a second, daytime entry in `substrate_window` — the box
would then release attended PRs on a clock, which is the opposite of attended.

### What counts as a substrate PR

Derived from the PLAN the sentinel already makes, never from file paths: a path rule holds a
comment edit in `tofu/variables.tf` and misses a per-node override in another file.

| Component | The plan shape that is held | Read from |
|---|---|---|
| Talos | the install-impact line names a node whose `version` axis moves and differs from LIVE (window kind **upgrade**) — the fleet default or one node's `talos_version` override | `node_install_targets`, §MB3 "The install-impact line" |
| Cilium | `helm_release.cilium` changes its chart version | the `$out.helm` side channel, §MB3 "Helm release applies" |
| Kubernetes | the planned value of the `kubernetes_version` output differs from the applied one | `.output_changes` — the output exists since build order 1 (`tofu/outputs.tf`); without it the plan shows only fourteen config applies whose content never leaves the box |

**A head is classified by what IT changes, never by what master still owes.** The sentinel plans
the head merged onto master against the APPLIED state (§MB3 stage 2), and the install-impact line's
"before" is the applied declaration too. So a substrate bump that is merged but not yet applied —
the minutes before the apply tick, a declared window deferring the loop, a refused master, an
attended bump waiting for its person — shows in the plan of EVERY head that plans `main`. Read
naively, each unrelated PR would be posted `pending`, and for the `attended` class no clock would
ever release it. The sentinel already solved this once, for provider pins: "empty" there is read
relative to master's own pending plan (§MB3 "The provider-pin shape"). The classifier uses the same
second plan:

- When a head's plan shows any of the three shapes, the sentinel plans **master alone** (the
  pin path's `mgmt_plan_root` on a master worktree) and reads the same three values from it.
- A component whose planned value is the SAME in both plans is master's own pending move, not this
  head's: it is not a substrate change of this head, and the verdict comment says so ("master
  already carries talos 1.14.9, not yet applied").
- A component whose value differs is this head's change, with `from` = what master declares (the
  master plan's value, or the applied one when master plans no move) and `to` = the head's.
- Master's plan unreadable → `error`, the engine's existing fail-closed state that the next tick
  heals — never `pending`, which would park an unrelated PR on a calendar.

The extra plan costs one `main` plan per master commit while a substrate move is pending, not one
per head: it is keyed by (master sha, state serial) and reused. Once the apply loop has applied the
bump, the applied declaration is the new one, no head's plan shows it, and the second plan is not
made. **While a released bump is rolling** — applied, nodes still moving — an unrelated head is
judged as on any other day: its install-impact rows exist only for nodes whose declaration the
head itself moves, so the fleet being behind its declaration holds nobody (that gap is the belt's,
§MB2). Unrelated PRs keep merging during a rollout; the apply loop's own gates (declared windows,
the box verdict, `apply_split`) decide what is applied when, as today.

Each held change gets a **class** from its two versions and from what the box can do today:
`patch` — same minor, higher patch, AND the component has a proven unattended box path — or
`attended` — a minor, a major, a downgrade, anything unparseable, and every component without that
path. The path is read from the switches that already exist, not from a new one: Talos has one
(`reconcile_rollout.enabled` in `machines/machines.yaml`); Cilium has one only when its `apply_helm` row reads `mode: on` (it
reads `shadow` today); Kubernetes has none until a row for its verb exists (§Kubernetes).

**A PR has one class and one key, whatever it changes.** The PR's class is `attended` if ANY of
its held changes is. Its key is the whole sorted set of its held changes — `{(talos, 1.14.8,
1.14.9), (kubernetes, 1.36.1, 1.36.8)}` — and a hold, a release and a hand release all stand on
that set, so adding or dropping a component is a new key. **A PR that holds more than one
component is never released by the clock**, even when each change alone is a patch: one release
is one component (the helm bracket's `helm-not-alone` reason — two changes in one window make both
records worthless), and a Kubernetes bump must not ride out on a Talos patch. Its status says
`HELD plan ok · 2 components · attended: a person releases`. The same holds for a `patch` PR whose
plan the box would not apply whole after the merge — an address outside the apply allowlist, a
failing Talos or helm gate (the verdict comment's existing "the box will NOT apply it after merge"
line): released by the clock it would become a merged, unapplied bump, so it is `attended`. A
fork head is `attended` by construction (only `mgmt-human-plan` judges it). Two open PRs for one
component are taken oldest first; when the first merges, the second's `from` moves, which is a new
key and a fresh hold.

**Not held**, explicitly: a Talos config change with no version move (§MB3 "Talos config applies");
a schematic-only change (the reconciler already parks it `needs-human`, §MB4); the reinstall-class
axes (install disk, EPHEMERAL, role — a human window by construction); a Cilium values change with
the chart version unchanged (the box refuses it to a human, `helm-bump`); VM sizing and every other
Proxmox change (outside the apply allowlist — a human apply); every other root and every other
address. A head that only codifies what already runs moves nothing against live and is not held.

Rejected: holding by Renovate branch name or label (a hand-written bump would pass), and holding
every plan with a node-impacting change (VM sizing and config applies are a human's or are
`no_reboot` — the hold would only add a wait to work that already has a gate).

**As built (build order 1, #5592).** `mgmt_substrate_shapes` → `mgmt_substrate_change` →
`mgmt_substrate_line` in `mgmt/scripts/mgmt-lib.sh`; the sentinel calls them once per head whose
`main` planned (`substrate_classify` in `mgmt/scripts/mgmt-sentinel.sh`, a human plan included)
and appends ONE line to the verdict comment — *"**Substrate window** (ADR-180 — shadow mode:
…): this head changes talos 1.14.8→1.14.9 (14 nodes) — class **patch**: the window's clock
would release it."* Nothing else reads the classification, and it fails soft: whatever goes wrong
inside it, the line reads "could not classify" and the status is the one the sentinel would have
posted without it (`mgmt/scripts/mgmt-sentinel-test.sh` runs the real script end to end over every
shape above, both replays, and a classifier made to crash). Master's own plan is made only for a
head that shows a shape, and kept per (master sha, state serial) under
`/var/lib/mgmt/sentinel/substrate-master/`. Four readings the build had to fix, each the
fail-closed one:

- **The Talos shape is one node at a time, and a head may hold several Talos changes.** The nodes
  are the install-impact rows of window kind upgrade whose `version` axis moves and is not what
  live runs (a row live could not be read for counts as moving). Each distinct (from, to) among
  them is one held change — a fleet bump beside one node's override is two — and they are one
  component. A declared version that moves on a reinstall-class row, or to what live already
  runs, is no shape; so the "no substrate change" line names what was checked and never says
  that no version moves.
- **`from` and `to` are echoed only as short plain tokens** (`[0-9A-Za-z.+-]`, the leading `v`
  dropped). A version is PR-controlled text in a public comment; anything else prints `?`, and a
  `?` on either side is "unparseable", so `attended`.
- **A `kubernetes_version` output with no applied value** (the commit that adds the output, until
  the box has applied it) is master's own pending move on every head that merely carries it; a
  head that sets a different value meanwhile moves from what master declares. Where neither the
  state nor master has a value, `from` is `?` — `attended`, never "no change".
- **"Would the box apply the plan whole" is the verdict comment's own apply line**, with one
  difference: a VM recreate the box runs itself (`apply_vm_recreate`) still counts as outside the
  allowlist here, so a patch beside one is `attended`.

### The status contract

`management-sentinel` keeps one context and gains one state. The sentinel never posts `pending`
today — an unjudged head has NO status — so a posted `pending` gets exactly one meaning.

| State | Posted | Description (cut at 130 bytes, the `[e:<rev>] ` tag included) |
|---|---|---|
| no substrate change | `success` | as today |
| refused (stage 1, plan error, a non-empty provider pin) | `failure` / `error` | as today — a refusal wins over a hold |
| **held** | `pending` | `HELD plan ok · talos 1.14.8→1.14.9 · ~5.6h · opens Sun 01-03 00:00` — for the attended class `HELD plan ok · kubernetes 1.36.1→1.36.8 · attended: a person releases` |
| **released** | `success` | `RELEASED window 2027-01-03 · plan ok · talos 1.14.8→1.14.9`, or `RELEASED BY HAND · <reason>` |

"Plan acceptable" and "may merge now" are kept apart by the first word: `HELD plan ok` says the
plan passed both stages and only the calendar withholds the merge. The verdict comment carries the
rest: the estimate and where it comes from, the queue position, the next two openings.

Three rules keep the long `pending` cheap for everything that reads it:

- **Posted once per (head, engine revision, hold state) — never a heartbeat.** The scan's settle
  hold treats a pending entry younger than 30 minutes as "still settling"; a re-posted pending
  would hold it forever.
- **The hold is keyed by what changes — (component, from, to) — not by the head sha.** A Renovate
  rebase or an updater merge makes a new head; the sentinel plans it as it plans every head and
  posts the same state. A different target version is a different key and starts again.
- **The memo changes.** Today one verdict per (head, engine revision) is final (§MB3). A held head
  must be re-posted on release, so held heads live in a hold ledger on the box
  (`/var/lib/mgmt/sentinel/held.json`), not in the `done/` memo. An engine-revision change
  re-judges every open head as today; the re-judge reads the ledger, so it re-posts the state the
  ledger holds and never a bare `success`.

**Who writes this status** — every path that can post `success` on the context must go through the
classifier, or the hold is a suggestion. Found by grep for the context over `mgmt/`, `scripts/`,
`agents/` and the workflows: two programs, five paths that post `success`.

| # | Writer | Today | Under the hold |
|---|---|---|---|
| 1 | the box timer's verdict (`mgmt-sentinel.sh`, the final `post_verdict`) | `success` on a clean plan | classifies; `pending` for a held change |
| 2 | **`mgmt-human-plan`** — the same script with `--human-plan`, which skips the memo and posts on a y/N | `success` marked HUMAN PLAN, at any hour | **the same classifier, the same `pending`**: a human plan overrides stage 1, never the calendar. The description reads `HELD human plan ok · … · stage 1 overridden: …`. Releasing is a separate, recorded act (`mgmt-window release`, §Failure and escape hatches); the two verbs are not merged, so a person who only wanted a refused head planned cannot roll a fleet by accident |
| 3 | the box's goal-child base-pass (base `goal/**`, FU-295) | `success`, no plan | unchanged: nothing on a goal branch reaches an apply; the assembly PR to master is planned in full and is the one held |
| 4 | the box's "no box-held surface touched" | `success`, no plan | unchanged: a head that touches no root's inputs cannot move a version — the three pins live in `tofu/variables.tf` and `machines/machines.yaml`, both inputs of `main` |
| 5 | the in-cluster half (`scripts/iac-sentinel.sh`, `mgmt_box_surfaces_post`) | the same no-surface `success`, only when the context is absent | unchanged, for the same reason; it shares the classifier of path 4 (§MB3 "Scope split") |

The two failure posts (stage 1, a head that does not merge) withhold already. The App key that may
post this context sits in two seats (§MB3); the in-cluster seat's code has path 5 only.

**Who reads this status** — enumerated by grep over the non-fixture code for `management-sentinel`,
`statusCheckRollup`, `commits/<sha>/status` and `check-runs`, and, after the review found one the
grep could not see, a second sweep for readers that key on `reviewDecision` or the arm instead of
on checks. Sixteen readers. Seven need a change, and all seven are ruled: 2, 4, 5, 6 and 7
(§Rulings 2), 14 (§Rulings 8) and 9 (§Rulings 9):

| # | Reader | What a long `pending` does to it | Needs |
|---|---|---|---|
| 1 | GitHub's ruleset and auto-merge | the merge waits — the purpose | nothing |
| 2 | [`agents/review-reflex.sh`](../agents/review-reflex.sh) `green` (the `*/15` backstop) | the PR is not green, so no reviewer is dispatched | **a change** (§Review before the window) |
| 3 | the github-exporter's review edge (`maybe_dispatch_review`, `ci_state == "success"`) | never rings for a held PR | **no change, by design**: its GraphQL walk reads only the head's AGGREGATE rollup state (`statusCheckRollup { state }`), which cannot tell a held sentinel from CI still running — admitting `pending` there would dispatch reviewers onto running CI, and a per-context read would grow a query that has already hit GitHub's resource ceiling once. A held PR is picked up by reader 2 within 15 minutes, which is nothing against a wait of days |
| 4 | [`agents/reviewer-session.sh`](../agents/reviewer-session.sh) STEP 0 (`checks-pending`) | a dispatched reviewer stands aside | **a change** |
| 5 | [`agents/specs-reviewer-session.sh`](../agents/specs-reviewer-session.sh) `green` — homelab's second required approval (ADR-155) | `ci-not-green — waiting` | **a change** |
| 6 | the scan island's reflex ([`review-reflex.md`](../islands/scan/specs/review-reflex.md) §SCAN-REFLEX-PICK and its Python member) | the same predicate; "a commit status PENDING" is listed there as unverified, no row | **a change** (the rule and a row) |
| 7 | [`scripts/pr-wait.sh`](../scripts/pr-wait.sh) | pending is "keep waiting": exit 5 after 30 minutes | **a change**: a typed "held for the window" exit |
| 8 | the scan's `unarmed-major` unit (`pr_rollup_settling`, the `STATE_FP_JQ_UNARMED` fold) | holds 30 minutes per pending post, then ignores it; the lens reads an un-armed `major` in any state | no change — the no-heartbeat rule |
| 9 | the updater ([`agents/update-pr-branch.sh`](../agents/update-pr-branch.sh) leg 1 and its sweep, `renovate-currency.sh`) | Two cases. **A Renovate PR**: `renovate_green` reads `pending` as not green, so an untouched one is left to Renovate; one that also carries an updater merge commit — released, brought current, then held again — is HANDED BACK by leg 1 after the next master move (the rebase box is ticked; Renovate rebuilds the branch). The sweep's hand-back fires on a concluded red only. **Any other author**: leg 1 takes an armed, BEHIND, `APPROVED` PR as merge-ready on the snapshot alone, with no check read — so a held, approved, hand-written substrate PR would get master merged into it on every master move for up to three weeks, a CI run and a `main` plan each time (the #887 cost: 36 merge commits on a PR whose content never changed) | Renovate: no change — the hand-back is the right owner for a PR that will wait weeks; its price is in §The sequencer. Other authors: **a change** (§Rulings 9) — leg 1 treats a held PR as a park (it is not merge-ready), beside its codeowner-park skip. Until it lands (build order 5), the interim rule costs nothing: a hand-written substrate PR stays un-armed while held, and the person arms it at the hand release |
| 10 | the exporter's park and reflex-wait series → `CodeownerParkWaiting`, `BlockingCodeownerParkWaiting` | no row (they need `ci_state` success) — silent | no change |
| 11 | the seat's watchers (`agents/meta-needs-attention.sh`, `agents/meta-events.sh`) | silent, for the same reason | no change; the seat sees a held PR on the dashboard (§Detection) |
| 12 | `.claude/skills/codeowner-read/parked.sh` | not listed (needs every check green) | no change |
| 13 | `WorkerPrNoActorStalled` (a `fix/issue-*` head untouched 3 h) | would fire on a WORKER-authored held PR | no change while substrate PRs are Renovate's; named so the first hand-written one is not a surprise |
| 14 | the scan's PR budget ([`agents/coordinator-scan.sh`](../agents/coordinator-scan.sh) `per_base_armed` against `REPO_PR_CAP`, default 3 per base) | counts every armed, `APPROVED` PR as machine-flowing. With the early review this design asks for, a held Talos PR holds one of master's three slots for up to 21 days; with Cilium in the sequence, two of three — new work on homelab is held at the cap | **a change** (§Rulings 8): a held PR is a park — it waits on a calendar as a codeowner park waits on a person, and the cap split already keeps parks out of this count, so `per_base_armed` leaves it out (build order 5) |
| 15 | the scan's frozen-PR belt (armed, `APPROVED`, green, BEHIND, unmoved) | silent — it requires green, and its own note says pending is not green | no change |
| 16 | the seat's displays (`agents/board.sh`, `agents/meta-watch-loop.sh`) | show the PR armed and approved, with no reason why it does not merge | no change; the dashboard row (§Detection) carries the reason |

`agents/automerge-stamp.sh` and `agents/major-handoff.sh` read no check and are unaffected. Hits
not opened: the launch and retro islands' check readers, which read FAILURE and report.

**As built (build order 3, #5596) — the shadow status.** While the policy reads `mode: shadow`
the sentinel posts the state and the description it posted before, and for a `success` whose
classification holds something it appends ONE suffix to the description, in the held row's wording
behind "would hold:". Nothing is `pending`; a `failure` or `error` gets no suffix (a refusal wins
over a hold); a human plan gets the same suffix after its own text.

| Class | Full form | Short form | Least |
|---|---|---|---|
| patch | ` · would hold: talos 1.14.8→1.14.9, opens Sun 01-03 00:00` — the next opening on the window's own wall clock; `open until Sun 01-03 06:00` while releases are open; `opens ?` when the calendar cannot be read | ` · would hold: talos patch, opens 01-03` | ` · would hold` |
| attended | ` · would hold: kubernetes 1.36.1→1.36.8, attended: a person releases` — for several components `2 components`, for several Talos changes `talos 2 changes` | ` · would hold: kubernetes, attended` | ` · would hold` |

- **An instant, never "now".** A status is posted once per head and engine revision, so the
  suffix is read days after it was written: it names the opening (or the end of the release hours)
  as it stood when the head was judged, and is not re-posted when that window passes. The live
  calendar is the metrics'.
- **The cut.** The sentinel cuts a description at 130 BYTES, engine tag included (`[e:<rev>] ` is
  12 of them; `·` is two and `→` three). So the suffix is the first of the three forms that fits WHOLE under that cut, and
  none when not even the least fits (a description of 117 bytes or more): what is posted always
  begins with exactly the bytes posted before this step, and a suffix is never cut. The replay of
  the 2026-12-26 Talos bump is the long case — 90 bytes with its `provisioning` half, so it carries
  the short form, 130 bytes exactly.
- **Who reads the description.** Found by grep for every read of a status `description` and of the
  `commits/<sha>/status` / `statuses` endpoints over `agents/`, `scripts/`, `mgmt/`, `islands/`,
  `argocd/`, the workflows, hooks and skills — two readers, neither of which can see the suffix
  change anything: the sentinel's own memo (`verdicted`, `startswith` on the engine tag) and
  `scripts/pr-wait.sh`, which prints the description of a `failure` or `error` only. Every other
  reader in the table above reads state, context and times. `scripts/iac-sentinel.sh` matches the
  END of a description (`[key:…]`), but only of its own `iac-sentinel` context.
- **The hold ledger** is `/var/lib/mgmt/sentinel/held.json` (the sentinel's own directory, under
  its lock): `{version: 1, held: {<key>: {components, what, changes, since, prs: {<number>:
  {since, class, why, head, seen, state}}}}}`. The key is the classifier's — the sorted set of
  (component, from, to) — never the head sha, so a new head of the same key keeps its `since` and
  a new target starts again. The class is the PR's, not the key's (the same bump is `attended` on
  a PR whose plan the box would not apply whole). In shadow every entry's `state` is `would-hold`.
  An entry ends when a later head of the PR is judged with another key or with nothing held (a
  head that plans nothing, or only a root other than `main`, included — the three pins are inputs
  of `main`), and when the PR is no longer open — merged or closed, which
  this step does not tell apart: each pass ends the entries of every PR missing from the open list
  it just read. Later steps ADD to the shape (other states, the release record, the `admitted`
  map beside `held`); every write passes fields it does not know through.
- **Fail soft.** The suffix, the ledger write and the metrics each run where their failure cannot
  reach the verdict: whatever dies in them, the state and the description up to the suffix are the
  ones posted without this step (`mgmt-sentinel-test.sh` kills each function in turn and compares).
  A head whose classification could not be made gets no suffix and no entry; a ledger write that
  fails after its status was posted is not retried until that PR's next head (the head is judged).
- **What the ledger does not follow, in shadow.** Only a `success` writes: a head that is refused,
  errors or cannot be classified leaves the PR's previous entry as it was, so the metrics can name
  a hold that the PR's current head no longer shows. And a PR closed and reopened on the SAME head
  is not recorded again until its next head or the next engine revision (the head is already
  judged). Both cost at most a misleading reminder here; build order 6 decides them together with
  the corrupt-ledger rule, because there the ledger is what the status is posted from. A ledger that is not
  the shape above is set aside as `held.json.corrupt` and an empty one starts — in shadow the
  ledger is an observation, and losing it costs a `since`. **That is right for shadow only:** once
  the ledger carries release or admitted records (build order 6) a silent restart loses them, so
  that step must decide what an unreadable ledger means there.
- **The metrics** are written by the sentinel at the end of every pass to the box's textfile
  directory (`mgmt_substrate_window.prom`, the path every box loop uses):
  `mgmt_substrate_window_held{class}` (the count), `…_held_since_timestamp_seconds{pr,component,class}`
  (the age; `component` is the sorted set, `kubernetes+talos`), `…_next_open_timestamp_seconds`,
  `…_last_open_…` and `…_last_close_timestamp_seconds` (the last CLOSED window; closed = the end of
  the settle hours, the calendar's own `closed`), `…_mode{mode}` (`shadow`: held means WOULD hold),
  `…_readable` and `…_ledger_readable` (0 = no window series / no held series — unknown is never a
  zero) and `…_updated_timestamp_seconds`. No dashboard row yet.
- **Not in this step:** a fork head is not yet classed `attended` by construction (only a human
  plan judges one); the verdict comment does not yet carry the estimate, the queue position or the
  next two openings.

### Review before the window

Readers 2–6 are one predicate, "a PR is reviewed only when every check is green", in five places.
So a held PR would get its first review when the window opens, and a `CHANGES_REQUESTED` at 00:10
costs the whole window and two or three more weeks.

**The smallest change: in four of them — readers 2, 4, 5 and 6 — a `management-sentinel` status
that is PRESENT with state `pending` counts as passing.** Each of the four reads the head's checks
per context already (the reflex's list query, the reviewer's own `gh pr view`, the specs
reviewer's rollup), so no description is parsed, no label is added and no API call is added there.
The fifth, the exporter's edge (reader 3), sees only an aggregate and stays as it is; a held PR
reaches its review through the `*/15` backstop. It is safe to read `pending` that way because the
sentinel posts it for nothing else, and an unjudged head has no status at all (the reflex already
treats an absent required context as not green). The reviewer's STEP 0 gains the same exception
and reads the status description and the verdict comment, so the review knows it is reading a plan
that is accepted and waiting. A forged `pending` buys an early review and no merge.

Rejected: a label the sentinel sets (a second signal that can disagree with the status); a second
context for "plan ok" (ruling 4); posting `success` until the approval lands and withholding
afterwards (the approval and the merge are the same instant — the race is lost by construction).

**This is a change to a loop component, ruled yes on 2026-12-27** (§Rulings 2). The review reflex
and the reviewer sessions are the agent loop's; this design only states what it needs from them.
Each of the four lands with its owner's records in the same change: the rule and a row in
[`review-reflex.md`](../islands/scan/specs/review-reflex.md), the replay fixtures under
`agents/replay/fixtures/review-pick/`, and the narrative in
[`agents/merge-path.md`](agents/merge-path.md) §Chosen design. Grounding for this subsection: the
files of readers 2–6 at the predicate, `agents/coordinator/review-argo.yaml`'s header, and
§Chosen design item 3 — not the rest of the agent-platform corpus.

An un-armed `major` PR needs none of this: the scan's `unarmed-major` unit dispatches the migration
lens in every check state, and `major-handoff.sh` parks it for a person.

### The sequencer

A box loop step inside the sentinel tick (`*:0/5`), run only while a window is open and
`mode: on`. It releases **one PR at a time**.

**Order: Cilium, then Talos, then Kubernetes — among the components that are in the `patch` class.
On the day this is switched on that is Talos alone.** Cilium joins the sequence only after three
things, none of which this design does: its `apply_helm` row is flipped to `mode: on` after a clean
shadow read (§MB3 "The Cilium row"), that first `on` run has been attended and has closed clean,
and Renovate's lane arms a Cilium patch (#5578 opens it as an un-armed `major`; the lane file is
operator-direct). Until then a Cilium bump is `attended` and released by a person, like
Kubernetes. Releasing it by the clock earlier would merge a bump the box then refuses
(`helm-shadow`) — a merged, unapplied bump, the state ruling 3 rejects.

**One exception to the order: a PR that can only be released on the 30-minute floor goes first**
— one whose estimate does not fit what is left once the PRs ordered ahead of it have run. Such a
PR can only be released in the window's first 30 minutes (§The budget), and with `max_releases: 1` a
Cilium release ahead of it would take that slot in every window, for ever. It takes the first
place and is the window's release.

- *Kubernetes last* follows upstream: each Talos release supports a range of Kubernetes versions
  ([upgrading Kubernetes](https://docs.siderolabs.com/kubernetes-guides/advanced-guides/upgrading-kubernetes),
  the support matrix), and Cilium publishes the Kubernetes versions each release is tested against
  (the compatibility list the [runbook](runbook.md)'s Kubernetes recipe reads), so both must
  already be where the new Kubernetes needs them.
- *Cilium before Talos* is this design's reasoning, not upstream guidance — none was found that
  orders a CNI patch against an OS patch. The Cilium bracket is short (its lease caps it at 60
  minutes) and ends on an explicit verdict, so the Talos rollout starts on a confirmed network and
  takes its workload-health baseline after it. The Cilium roll reaches every node before any node
  is "upgraded", so `MgmtRolloutDifferential` still compares like with like. And the long change
  goes last, where an overrun delays nothing queued behind it.
- Within a component, one minor at a time and the current minor's newest patch first: Cilium's
  [upgrade guide](https://docs.cilium.io/en/stable/operations/upgrade/) says so, and for Talos the
  box's own verb enforces it (`node-maintenance.sh` refuses a skipped minor, exit 4).

**Before a release** every one of these must hold, read by the box itself: the PR is in the `patch`
class with a single held component (so that component has a box path that is on, and the box
would apply the plan whole), armed, approved, not DIRTY, every other required context green; the
[box verdict](#the-box-verdict--the-boxs-own-read-of-the-cluster) reads `ok`; no declared window is
live that the apply loop would defer on; no [upgrade lease](glossary.md) stands; no rollout is in
flight and no hand release stands unmerged (one at a time includes a person's); no stop or park marker stands (`helm-stopped`, `post-check-failed`, a parked node); master
is fully applied (no `refused-rev`) — a release onto a refused master only joins its residue; and
the budget fits, or the window has been open for less than 30 minutes — the floor every PR has, whatever its estimate (§The budget).

**The budget.** `now + merge lead + start lag + estimate ≤ opens + release_hours + settle_hours`.
It is an EXPECTATION that stops late starts, not a bound on when the work ends; what it leaves out
is listed below.

- *Merge lead*, 45 minutes: at release a Renovate PR is usually BEHIND (the updater leaves a held,
  not-green Renovate PR alone). Once released it is armed, approved and green, the updater's
  merge-ready exception brings it current within its 15-minute pass, CI runs again, and the
  sentinel passes the new head on its next tick because the key is unchanged and the release
  record stands. **The release record lasts exactly this long**: 45 minutes from the release, not
  until 06:00 (§Carry-over).
- *Start lag*, 45 minutes for Talos: the merge is not the rollout's start. The apply loop's tick
  (≤ 5 minutes), the config apply and its post-check (a 3-minute settle, then up to 15 minutes),
  and the reconciler's two sightings of the diff before it acts (two 10-minute ticks, §MB4). For
  Cilium the lag is the apply tick; its bracket is the estimate.
- *Talos estimate*: nodes not on the target × a per-node time × 1.25. **The data for the per-node
  time is not recorded today.** `rollout.json` holds `started_at`, `stage_since`, the current
  `halt_reason` / `halted_from` (overwritten at each halt) and one `synced_at` per node;
  `state.json` holds a sync's start only while it runs. Wall time from those includes every halt
  and stall: the rollout of 2026-12-26/27 (measured 2026-12-27: 14 nodes, about 4.5 h of rolling,
  plus a 6 h stall on nx-01 — its SATA boot disk hung across the upgrade's kexec; fixed since,
  `kexec: false`, #5585) reads as about 45 minutes a node from them, 13 h for the fleet, which fits
  no window. So the recording is new work (build order 4): at each sync's end the reconciler
  appends one line to `rollout-history.jsonl` — node, type, target, the sync's start and end, the
  outcome — and nothing about halts, because time spent halted is not time a node takes. The
  per-node time is the median of a node type's last three `ok` syncs, each capped at 60 minutes (a
  longer sync is a stall: `MgmtReconcileSyncStuck`'s business, not a planning number), plus one
  10-minute tick per node, plus the expected canary wait (next item). Until three syncs of a type
  are on record the policy's seed is used: 19 minutes a node all-in, from the 4.5 h above (ticks
  and that rollout's canary wait included). With the seed a full fleet is 5.6 h: with the lead and
  the lag it is 7.1 h, which fits only when released before about 00:50.
- *The canary wait is counted as expected, and its worst case is stated, not budgeted.* After the
  last canary syncs, the reconciler waits for every canary type to carry its own kind of work — an
  ARC job, a ride, a rebuilt replica (§MB4) — for up to `RECONCILE_CANARY_TIMEOUT`, 4 hours, and
  then advances anyway. That wait belongs to no node's sync. `rollout.json` does record it
  (`canary_wait_started`, one time per canary under `evidence`), so the history line of a rollout
  carries it and the estimate adds the median of the last three. One sample exists, as the seat
  read it from the box: the 2026-12-26/27 rollout had its canaries synced by 00:17Z and their
  evidence complete at 00:31Z — 14 minutes, on a Sunday at 02:30 local, the slot's own hours.
  **Worst case:** on a night when no ride or ARC job lands on a canary, the same release ends 4
  hours later — a fleet released at 00:00 would finish near 11:00 instead of 07:00. Budgeting the
  timeout would mean no fleet rollout ever fits, so it is not budgeted: the bound is the rollout
  policy's own (default forward at 4 h, `MgmtRolloutCanaryTimedOut`), and the first attended
  windows (§Rulings 6) are where the median is checked against Sunday nights.
- *Also not counted, by decision:* time spent `halted` (a workload-health hold lasts until the
  workload is healthy or a person acks it), a drain refused and retried each tick, a stalled
  sync. None has a planning value; each has its alert (§Detection), and the 24-hour deadline is
  the bound on all of them together.
- *An estimate that fits no window must not hold the PR for ever.* No release means no rollout,
  no new history, and the same estimate next time. So the budget only stops LATE starts, and
  **every PR has the same minimum allowance: the window's first 30 minutes.** A PR is released
  when its estimate fits what is left, or, whatever its estimate, when the window has been open
  for less than 30 minutes. Without that floor an estimate just UNDER what a whole window offers
  (`release_hours + settle_hours − lead − lag`) could be released only in the first few minutes,
  while one just over it had half an hour. A release made on the floor alone carries
  `estimate exceeds what is left` in the status description and sets
  `mgmt_substrate_window_estimate_exceeds`. A rollout is never
  interrupted at the close as it is, and its 24-hour deadline alerts own the overrun.
- *Cilium estimate*: the row's `cap_min` (60 minutes) — the lease's own bound.

**Done** is the box's own evidence, never a merge event. Cilium: `management-apply` success with
"helm verdict clean" on the merge commit and the lease deleted. Talos: `management-apply` success
with "post-check clean", then the rollout's stage `done` for the target with no node parked and
the node diff at zero on the version axis. In both cases the box verdict is no worse than at the
window's opening. Then, if `max_releases` and the budget allow, the next PR.

**Stop on any halt.** A rollout in `halted` (the differential, the workload-health hold, an
unreadable gate), a helm STOP, a failed post-check or a parked node ends releases for this window.
A STANDING stop or park marker also blocks every later window until a person clears it — the
existing clearing acts, nothing new. The rollout of 2026-12-26/27 halted three times on the
workload-health hold and once `unreadable` (Prometheus was Pending while wk-04 drained; eased since,
#5584); each of those would have ended the window's releases, which is the intent.

**Carry-over.** A PR not released by 06:00, the end of `release_hours`, stays held, its status
re-posted once with the next opening. `settle_hours` (to 08:00) is only the end the budget aims
at; nothing is released in it and nothing is taken back at it.

**A release is taken back by its own clock, not the window's.** Every release record expires 45
minutes — the merge lead — after it was made. A release at 05:50 therefore stands until 06:35,
past the end of releases, and one at 00:05 ends at 00:50 rather than lingering to 06:00, where a
merge at 05:55 would start a five-hour rollout on a budget computed at 00:05. When a record
expires un-merged (CI went red, master moved twice), the sentinel's own tick re-posts `pending`
on the STANDING head — the same take-back as a hand release's expiry (§Failure and escape
hatches) — so a late green cannot merge it. Inside the release hours the sequencer may release
the same PR again if every precondition and the budget still hold; a re-release does not count a
second time against `max_releases`. If it is a Renovate PR carrying the updater's merge, the
updater hands it back to Renovate after the next master move (reader 9) and the rebuilt head may
need its review again — which the `pending` exception gives it, long before the next window.

A rollout still running at 08:00 is not interrupted — the reconciler's own rules and its 24-hour
deadline alerts own it — and what it took goes into the history that sizes the next estimate.

### Kubernetes

Held with no release by the clock, with the reason in the status: **there is no box path.** Merged
with no `talosctl upgrade-k8s` window open, the box applies the new images to every node in one
parallel config apply and all three apiservers restart together ([runbook](runbook.md) §"Class-6
bump: Kubernetes"). Today the only guard is a convention — the PR stays a draft. The hold replaces
the convention with the required check. A person releases it by hand from inside the recipe's
window. When a box verb for `upgrade-k8s` exists and has one attended success in the capability
ledger, Kubernetes patches move to the `patch` class by one policy line. Minors stay
person-released under ruling 1, for every component.

### Failure and escape hatches

| Case | What happens |
|---|---|
| The box or the sentinel is down during the window | nothing is released — `pending` stays, the PRs carry over. Fail closed; `MgmtBoxDown` and the held-past-window signal say so |
| The box dies, or its sentinel tick wedges, AFTER posting a release `success` and before taking it back | **the one place this design fails open, and nothing on the box can close it** — a dead box runs no dead-man. Two things bound it. (1) What the stale `success` can do: a WINDOW release is posted only on a head that is approved with every other check green, so it either merges within the minute (the intended merge) or the PR is BEHIND and needs a new head, which has NO status while the box is down and cannot merge. A HAND release has no such precondition — it may be posted on a head still waiting for its review — so its stale `success` is bounded only by the person who ordered it watching the PR, and by gate (2). What is left in both cases is a current head whose other state flips later — an approval dismissed and given again, a red check re-run green — with the box still down: that PR merges outside the window. (2) What a merge outside a release can do: **the apply loop is the second gate.** A master span whose plan carries a substrate change that the ledger does not ADMIT for its key is DEFERRED — no apply, no rollout, the existing deferral shape (§MB3 "Declared windows hold the apply loop") with reason `substrate-unreleased` → `MgmtApplyDeferredUnreleasedSubstrate` after 1 hour. **Admission is not the release record, which is gone by then** (a window release lasts 45 minutes, a hand release ends at the merge): when a PR has merged while its release record was live — judged by the MERGE's own time (GitHub's `mergedAt`) against the record's interval, never by when a tick happened to see it, so a merge in the record's last minute that the next tick sees after expiry is still admitted — the sentinel writes an `admitted` entry for that key and the merge commit, and that entry stands until the box has applied the change and the rollout for that target is done — only then is it closed. A merge with no live record at that moment gets no entry. A person admits a change that is already on master — the bypass case, and a direct push, which has no PR for the release verb to take — with `devbox run mgmt-window -- admit <master-sha> --reason "<why>"` (the same people, the same confirmation as a hand release), or reverts it. The match is on the whole key, and a key is the set of held changes in the unapplied span: two separately admitted bumps that are both still unapplied (a hand release merged while an earlier one waits on a declared window) form a span that matches neither entry and needs `admit` — it fails closed. That gate also catches every other road around the status: an administrator's merge, a direct push, a forged status. It leaves a merged, unapplied bump — the state ruling 3 rejects for the normal path, accepted here as the failure state because the alternative is a fleet rollout at an unplanned hour. A wedged tick with the box alive is `MgmtSentinelLoopStale`, which is FU-305's open deliverable and is built before `mode: on` (build order 6, §Rulings 10) |
| An urgent security patch outside the slot | a hand release: `devbox run mgmt-window -- release <pr> --reason "<why>" [--hours N]` — the `mgmt-human-plan` shape (ssh to the box, the head sha confirmed, `--yes` for a seat). **It is recorded in the hold ledger under the hold's own key — (component, from, to) — with an expiry, 24 hours unless `--hours` says otherwise; it is not a status on one head.** The ruleset is strict, so a BEHIND PR gets a new head before it can merge; while the record stands the sentinel posts `success` marked `RELEASED BY HAND · <reason>` on every head of that PR whose plan carries the same key. The record ends at the merge, at its expiry, or when the target version changes. **A release that ends un-merged is taken back on the head that carries it:** the sentinel's own tick — every tick, window open or not, since the sequencer step runs only inside one — re-posts `pending` on the STANDING head the moment its record is gone. A `success` left on a head that is current with master but still waiting for an approval or a red check would otherwise auto-merge days later, outside any window. Until that re-post has been read back, the tick counts the release as live and alerts as a failed status write does. The reason goes into the verdict comment and `mgmt_substrate_window_hand_release_total`. The person watches the rollout as an attended one, in a declared window that admits the box. Who may order it: the operator, or a seat in an operator-started session (§Rulings 3) |
| A revert of a substrate bump | a downgrade is `attended` class: a human commit (§MB4 "The rollout policy"), hand-released |
| A rollout still running when the window closes | it finishes under §MB4's rules; no further release |
| A person opens a declared window AFTER a release, before the apply | the precondition was read at the release and cannot be read again once the PR has merged: the apply loop defers on the window as it does today, and the bump is merged and unapplied until the window closes (`MgmtApplyDeferredByWindow` at 6 h). Accepted — a person's hands-on work outranks the calendar |
| A person's declared window is live at 00:00 | no release while it stands — the apply loop would defer on it, and a merged, unapplied bump is the state ruling 3 rejects. The box's own windows (a helm bracket, a reconciler sync) are its in-flight work, not a person's |
| An upgrade lease stands | no release until it is gone; past due, it is a stop. The lease timer itself is held by nothing here (ADR-150 (6)) |
| The policy file is unreadable, or the window cannot be computed | every substrate head stays `pending`; a computation error is a sentinel `error`, healed next tick |

### Detection

Built before the hold withholds anything (detection before fix).

| Question | Answer |
|---|---|
| A rollout or bracket that went wrong inside the window | existing: `MgmtRolloutHeldOnWorkloadHealth`, `MgmtRolloutHaltUnreadable`, `MgmtReconcileParked`, `MgmtReconcileSyncStuck`, `MgmtHelmApplyStopped`, `MgmtApplyPostCheckFailed`, `TalosFleetVersionSplit` / `MgmtNodeInstallDrift` at 24 h, `UpgradeLeasePastExpectedEnd` |
| A window passed and a `patch` PR is still held | **new: `MgmtSubstrateHeldPastWindow`** — the box publishes `mgmt_substrate_window_held_since_timestamp_seconds{pr,component,class}` and `mgmt_substrate_window_last_close_timestamp_seconds`; it fires for a `patch`-class PR held since before the last window OPENED, an hour after that window closed. At most one firing per PR per window; the summary carries the reason the sequencer logged (not approved, budget, a stop marker). Lifecycle of the box's own gate, which is the class of signal the box may carry (§MB3, the observability ruling) |
| An update is adoptable and has not been taken | existing `MgmtSubstrateBehind`, **with its clock changed**: today it fires 14 days after an upstream minor (§MB2). With windows 14 or 21 days apart it would fire on nearly every minor before a window in which to take it had existed. The new hold-back: until the first window that opens at least 7 days after the release has closed. `check_substrate` gains the patch axis on the same rule, so a broken Renovate proposer shows as "a patch a window could have taken" and not as silence |
| A substrate change reached master without a release | **new: `MgmtApplyDeferredUnreleasedSubstrate`** — the apply loop's deferral above, standing for an hour. Fires only on a real bypass or a box that died mid-release |
| The sentinel itself stopped | not covered today: `MgmtSentinelLoopStale` is FU-305's open deliverable, and a prerequisite of `mode: on` (§Rulings 10). A long `pending` makes it more important — a wedged sentinel and a held PR look the same on the PR |

The dashboard "Management box — now" gains one row: held PRs, class, estimate, next opening.

**As built (build order 3, #5596)** — `argocd/resources/mgmt-metrics/`, each with promtool
fixtures (fire, not fire, the boundary):

- **`MgmtSubstrateHeldPastWindow`** (`substrate-window.yaml`): a `patch`-class
  `mgmt_substrate_window_held_since_timestamp_seconds` that is LESS than the last closed window's
  opening, from 1 hour to 25 hours after that window closed. Both ends are in the expression, so it
  fires once, for under a day, after each window a PR misses, and never stands. In shadow it reads
  the would-hold ledger: nothing was withheld, so it says a patch PR stayed open across a whole
  window. The summary cannot carry the sequencer's reason yet — there is no sequencer.
- **`MgmtSubstrateBehind`'s clock** (`prometheusrule.yaml`): a second hold-back beside the 7-day
  floor — until `mgmt_substrate_newer_minor_window_close_timestamp_seconds`, the close of the first
  window that opens at least 7 days after the release, which the belt's `check_substrate` computes
  from the policy's calendar (§MB2). **The `for: 7d` is kept and now starts at that close** — a
  reading this build made: a minor is taken by a person in that weekend's daytime, after the night
  slot closes, so the close itself is not yet "nobody took it". It fires 7 days after the window,
  14 to 35 days after the release. With no window series (no calendar on the box) the rule is the
  release clock it was, and every fixture written for that clock is unchanged.
- **The patch axis is `MgmtSubstratePatchBehind`**, the same expression on
  `mgmt_substrate_patches_behind` (upstream patches of the DECLARED minor newer than the declared
  version) and its two time series. Its own name because the rules lint pins one expression per
  alert name; a second rule under `MgmtSubstrateBehind` would have left one of the two unpinned.
  Until Renovate's class-6 lane lands (#5578) nothing proposes a substrate patch, so the alert is
  the reminder that a hand-written bump is due. It fires a week after the first window that could
  take the newer patch closed — a week after the component's first sample when that window has
  already closed, which is the case for Kubernetes and Cilium on 2026-12-27 (FU-319's next two
  attended bumps) — and stands until the bump is taken, as `MgmtSubstrateBehind` does for a minor.

### Build order

Each step is its own PR and is safe alone. Nothing withholds a merge before step 6. A built step
carries ✅ and its PR.

| # | Step | Proof |
|---|---|---|
| 1 | ✅ built 2026-12-27 (#5592) — the `kubernetes_version` output; the classifier in the sentinel (`mgmt_substrate_change` → component, from, to, class) writing only one extra line into the verdict comment | `mgmt-policy-test` fixtures: each shape, each not-held case; the 2026-12-26 Talos bump and #5579's Kubernetes head replayed — in `mgmt-sentinel-test.sh` (the real sentinel, end to end, every posted status asserted unchanged) and `mgmt-policy-test.sh` (the pure half). Both replays are rebuilt from the box's own verdict comments and posted descriptions of those heads: the sentinel keeps no plan of a judged head |
| 2 | ✅ built 2026-12-27 (#5593) — `substrate_window` in the policy with `mode: shadow`; the calendar function (`mgmt_window_spec` / `_list` / `_state` / `_next`); the Renovate-cron lint (`substrate-window-lint`) | fixtures for 2027–2032: day sets, both DST seasons, the Saturday-in-the-same-month property — `mgmt-window-test.sh`, which also runs the lint over #5578's cron, over mutated ones, and over the committed file (§The slot "As built") |
| 3 | ✅ built 2026-12-27 (#5596) — shadow status: `success` as today plus ` · would hold: talos patch, opens …` in the description; the hold ledger; the metrics; `MgmtSubstrateHeldPastWindow`; the `MgmtSubstrateBehind` clock and its patch axis (`MgmtSubstratePatchBehind`) | promtool fixtures; `mgmt-sentinel-test.sh` (every status literal of step 1 still asserted, the suffix beside it, the ledger over two passes, each new function killed in turn); `mgmt-window-test.sh` and `mgmt-probe-test.sh` (the pure halves). **Still owed: one real Renovate substrate PR read in shadow** — none exists until #5578 lands and opens one (§The status contract "As built") |
| 4 | The per-sync record and one line per rollout with its canary wait (`rollout-history.jsonl`, written by the reconciler — new recording; only the canary wait is in today's files), the estimate with its seed, its cap, the start lag and the exceeds-the-window rule, printed in the verdict comment | `mgmt-reconcile-test`: a halted and a stalled rollout leave the per-node time unchanged; an estimate over the window still releases at the opening, and so does one just UNDER what a whole window offers when the window has been open 10 minutes (the floor), while the same estimate at minute 31 does not. The estimate compared with the next real rollout |
| 5 | The readers: the `pending` exception in the four per-context review predicates (readers 2, 4, 5, 6), `pr-wait`'s typed exit — ruled yes (§Rulings 2); the scan's PR cap leaves a held PR out (reader 14, §Rulings 8); the updater's leg 1 treats a held non-Renovate PR as a park (reader 9, §Rulings 9). Each lands with its owner's spec row, fixtures and narrative | replay fixtures `review-pick/sentinel-held-admitted` and `…-absent-held`; the spec row; `pr-wait-test`; a replay fixture each for the cap and for leg 1 |
| 6 | `MgmtSentinelLoopStale` (FU-305's deliverable) first — a prerequisite, §Rulings 10. Then `mode: on` with `max_releases: 1`, Talos patches only: the sentinel posts `pending` on every writer path, `mgmt-human-plan` included; the sequencer releases; the apply loop defers an unadmitted substrate change and admits one merged under a live release record until it is applied (proof: a window release that merges and applies 50 minutes later, a hand release that merges, a direct push admitted by hand, and a bypass that is deferred); the hand-release and `admit` verbs with its keyed, expiring record. No count of clean rollouts or shadow windows gates the flip (§Rulings 6) | `mgmt-policy-test` over a fake clock: every precondition, master's own pending move not held, carry-over, a rebased head, a human plan of a held head (`pending`), a PR with two components and one whose plan the box would refuse (never released by the clock), an over-window estimate taking the first place, a release record expiring 45 minutes after a 05:50 release, a merge with no release record deferred by the apply loop, a merge whose `mergedAt` lies inside its record but which the tick first sees after the record expired (admitted, not deferred), a hand release across a new head and past its expiry, a released-but-unmerged head re-posted `pending` when its own 45-minute release record expires (a 05:50 release at 06:35, not at the 06:00 end of releases) AND at a hand release's expiry with no window open (the standing head, not a new one), stop on halt. The first windows attended by an open seat session |
| 7 | Cilium patches join the sequence: the `apply_helm` row at `mode: on` with its first attended run closed clean (§MB3 "The Cilium row"), and the Renovate lane arming a Cilium patch — both outside this design, both operator acts | the capability ledger's Cilium patch row reads unattended |
| 8 | Kubernetes patches to the `patch` class after the `upgrade-k8s` box verb's first attended success. `max_releases` above 1 is put to the operator with the evidence of the first clean windows (§Rulings 5) | the capability ledger's rows |

### Rulings on the open questions (operator, 2026-12-27)

1. **The slot: as recommended.** Sunday 00:00–06:00 Europe/Tallinn after the 1st and 3rd Saturday.
2. **The loop change: yes.** A present `pending` `management-sentinel` counts as passing for review
   dispatch (§Review before the window). The ruling was given on five places; the review of this
   design found that the fifth, the exporter's edge, reads only an aggregate state and cannot
   apply it, so it lands in four. Each lands with its owner's spec, fixtures and narrative.
3. **Who may hand-release: both** — the operator, and a seat in an operator-started session.
4. **The proposing day stays the window's own Saturday** (#5578). A PR that misses its review
   waits for the next window.
5. **`max_releases`: not ruled** ("no idea about this"). It starts at 1, this design's default, and
   the step to 2 is put to the operator with the evidence of the first clean windows.
6. **The bar before `mode: on`: switch it on, and attend the first windows.** A seat session is
   left open to watch them; nothing about that is hard-coded, and no count of clean rollouts or
   shadow windows gates the flip. Shadow mode remains the first build step, as a way to read what
   the sentinel WOULD hold before it withholds anything.
7. **The apply loop's second gate and the `admit` verb: keep — yes.** The `substrate-unreleased`
   deferral, the `admitted` entry and `mgmt-window admit` stay as §Failure and escape hatches
   describes them (build order 6).
8. **The scan's PR cap leaves held PRs out: yes.** `per_base_armed` against `REPO_PR_CAP` counts a
   held PR as a park (reader 14).
9. **The updater's leg 1 treats a held non-Renovate PR as a park: yes** (reader 9).
10. **`MgmtSentinelLoopStale` (FU-305) is a prerequisite of `mode: on`: yes** (build order 6).

Unverified, stated so: how the sentinel judges a real Renovate Talos patch head (#5578 says the
same — that bump also touches the plan-only `provisioning` root and the Matchbox play, whose
applies this window does not wait for); whether GitHub keeps a bot approval across a Renovate
rebase of a held PR (the sequencer releases only what GitHub itself shows approved, so a lost
approval costs a window, not safety); external impact per drained node — the 2026-12-26/27 rollout
took Grafana, Prometheus, Forgejo, Infisical and the registry down for 3–10 minutes when wk-04
drained, and what minutark's visitors saw was not measured.

## Rollback — three layers

1. **It boots but the closure is bad** → `mgmt-confirm.service`, started by the pull (never by a
   timer), runs `MODE=gate`: sshd still listening on 22, authorized keys still parse, the gateway
   answers, systemd not degraded, the store writable. None of those may skip. On failure its only
   action is **`systemctl reboot`**, which lands on the untouched boot default because
   `nixos-rebuild test` never promoted anything.
   ⚠ Two rules from the 2026-09-12 review, both load-bearing: **never `--rollback`** (it demotes
   the generation *before* the good one, and on a first update it exits non-zero — under systemd's
   `set -e` script wrapper that would skip the reboot and leave the broken closure live); and the
   gate must test only **box-local** properties, because a gate that fails on a fleet fault would
   power-cycle this box precisely when the cluster is having a bad day. Fleet checks live in the
   **belt** below, which reports and never acts.
2. **It never boots** (kernel/initrd class) → ⛔ **THERE IS NO AUTOMATIC RECOVERY, in either
   bootloader branch.** Settled 2026-09-12 rather than assumed: `bootCounting` **does not exist**
   in this pin (`grep -rn bootCounting` over nixos-26.05 rev `21a67dc` returns nothing), and it is
   a systemd-boot feature regardless, while the config ships `bootMode = "bios"` — settled by the 2026-09-13
   firmware read (§Open below). So a kernel or initrd that activates cleanly and then fails to boot needs **hands** — with
   no BMC and no PiKVM nobody can pick a previous entry remotely. Accepted limit of the pilot; it
   is also the strongest argument for the permanent box being UEFI with vPro. Do kernel-class
   bumps while someone can reach the power button.
3. **A tool version is wrong for the fleet** → `git revert` the `devbox.lock` commit (tofu/talosctl/
   helm) or the `mgmt/nixos/flake.lock` commit (the loops' own tools); the next tick / pull returns
   the old version. The revert itself can always merge: the sentinel's verdict on a lock-only head
   needs no tool from the reverted lock (§Two pins).

⚠ **The one asymmetry: tofu state format.** A newer `tofu` can write a state version an older
binary refuses to read — **general OpenTofu behaviour, NOT verified against our pin and recorded
nowhere in this repo**, so treat it as the conservative assumption it is. What the corpus does say
is the cost if it bites: a root that loses its state "does not fail loudly — it plans to **create**
everything it already owns" ([`tofu-state.md`](tofu-state.md)). So a toolchain bump's canary is `plan`
only — **never let a first `apply` be the test of a new tofu** — and the timestamped state backups
are the belt. This is also why `main`'s out-of-cone copy belongs here.

## Credentials

**The closure holds no secrets, structurally:** the repo is public and `/nix/store` is
world-readable, so anything the flake can see, every process can. That single fact shapes all of
this section.

- **SSH authorized keys are declarative** (`mgmt/nixos/hosts/mgmt/keys/*.pub`, read by the flake), so
  rotation is a diff: add the new key, rebuild, verify, remove the old — two commits, never a
  lockout. Only the PUBLIC half is there — the credential's existence and scope stay config, the
  private half is data: [`secrets.md`](secrets.md) §Minting doctrine (precedent: `tofu/ci-runner.tf`
  commits a pubkey the same way). ⚠ Track them: a flake sees only tracked files. `jail.pub` is the
  pve-ssh-seed key the jail already uses for Proxmox; the operator's laptop key is the second.
- **Everything else is a FILE outside the store, placed by ONE script** —
  `mgmt/scripts/mgmt-provision-secrets.sh`. It stages a tree from the Tier-0 wallet
  (`~/.claude/homelab-mgmt/extra-files/`: the sshd host key at `etc/ssh/`, the belt's credentials
  as `var/lib/mgmt/env`, plus `talosconfig`/`kubeconfig` beside it, all root-only `0600`) and that
  tree is what `nixos-anywhere --extra-files` ships at **install**; `--push` rsyncs the same tree
  onto the running box for a **rotation**. Units read the env file via `EnvironmentFile=` at each
  start, so a rotation restarts nothing. This borrows the appliance tier's FILE shape (read once at
  provision, plaintext, mode 600) with the **wallet** as the store — the snore-recorder appliance
  reads from Infisical, which this box cannot (in-cluster, i.e. the dependency it exists to escape),
  so it is a new pattern, not an inherited one. **Not** `sops-nix`/agenix: the lab rejected them for
  giving no real at-rest protection when the key shares the disk (`secrets.md` §Why no SOPS).
- **The box's `talosconfig` supplies the client certificate, never the route.** The file is two
  things: the client key (a secret) and an `endpoints:` list that is **config** — the declared
  control planes (`tofu/locals.tf` `controlplane_ips`), rendered into the main root's `talosconfig`
  output. A copy of a derived file must follow its declaration, so: the box **rewrites its own
  copy from the state it holds after every successful apply of `main`** — the apply loop and the
  box side of `mgmt-tf apply` both call `mgmt_refresh_talosconfig` (`mgmt/scripts/mgmt-lib.sh`;
  atomic, and it keeps the old file when the answer is not a talosconfig); the belt's
  **`talosconfig` check compares the copy's endpoints with the control planes the state declares**
  (§MB2 — `MgmtBeltCheckFailing` covers it); `mgmt-provision-secrets.sh` **refuses** to ship a
  `tofu/talosconfig` whose endpoints are not the control planes the checkout declares; and the
  jail's copy is refreshed with `devbox run talosconfig` (`scripts/client-configs.sh` — from the
  box's state, writing the box's copy too). Until 2026-12-10 it was a
  provision-time copy, so its `endpoints:` list was whatever the control plane was that day. Every
  Talos read the box makes (`mgmt-probe.sh`'s node diff and skew check, `mgmt-verdict.sh`,
  `mgmt-rollout-evidence.sh`) therefore names its endpoint itself — the node it reads, `-e <ip> -n
  <ip>`: each node's apid answers for itself, so a per-node read needs no control plane and no
  third machine. On 2026-12-09 the list still named wk-metal-02 after it left the control plane, a
  third of the node diff's reads failed, and the reconciler re-synced healthy nodes for 12.5 h
  (since 2026-12-10 an unreadable read is not drift and a key is synced once — §MB2, §MB4;
  `MgmtReconcileSyncLoop` is the belt behind that). The upgrade verbs pick a live control plane
  themselves (`pick_cp_endpoint`, `scripts/node-maintenance.sh`).
- **The host key is wallet data, not config** (`mgmt-ssh-host`, minted once by `keepass-init.sh`):
  `services.openssh.hostKeys` only names the path — sshd *generates* a key when the path is empty,
  and a reinstall that regenerates it silently breaks the jail's `known_hosts`. So `--extra-files`
  is not optional. The push path pins the box's host key from that same wallet entry instead of
  trusting on first use.
- **`/var/lib/mgmt/state/` is DATA, and a reinstall wipes it.** The main root's state lives
  nowhere else — so a reinstall restores it from a snapshot before anything plans:
  [`tofu-state.md`](tofu-state.md) §Snapshots (the mechanism, both copies, the restore recipe).
- **A version bump never touches a secret.** `nixos-rebuild test|boot` rebuilds the closure from
  git and leaves `/etc/ssh`, `/var/lib/mgmt` and `/root` alone; only a *reinstall* re-provisions
  (`--extra-files`), and only a *rotation* re-runs the script. Authorized keys are the one credential
  that rotates through git.
- **Which credentials, and whose:** the env file carries exactly what the belt's cone-clean checks
  need (the Garage state key + the state passphrase, the Cloudflare token — the read-only
  `homelab-mgmt-read` since FU-238's cloudflare leg, the write key before — and the Matchbox-Proxmox token,
  the OPNsense `automation` API pair — never root's since 2026-10-26, FU-013 — plus the read-only `backup-puller` pair for the drill's compare and the `firmware` pair for the firmware belt, the box's alone) **and, since 2026-09-13, the main root's `TF_VAR_*` set** (the
  `keepass-env.sh` list, one table line each) + `main.tfvars` + the runner App key
  `ci-runner.tf` reads by path + the `homelab-sentinel` App key, plus the file-shaped ones the `provisioning` root reads by path — the
  Matchbox gRPC client files and the **Proxmox SSH seed key** (found one plan at a time on the
  box's first day, 2026-09-13) — and the root's gitignored `terraform.tfvars`. The main root's
  `TF_VAR_*` set moved with `main` on 2026-09-13 (§The capability ledger). ⚠ Today's entries are the **jail's**, a phase-A shortcut against the
  doctrine's "one consumer, one token, at its tier"; the script's table is one line per credential
  so each swaps for a box-scoped entry as it is minted (FU-012's next). The state passphrase is
  shared by nature — it is the state's key, not a consumer's. The **sentinel's** own env file
  (§MB3's per-role split) is still a residual: today one env file serves the belt, the sentinel
  and the apply loop.
- ⚠ The box is a **consumer** of Tier-0, never its home: the wallet stays with the operator, and the
  scripts that read it (`keepass-env.sh`, `tofu-state-env.sh`, `opnsense-playbook.sh`) all yield to
  a pre-set environment, which is how the same probe runs in the jail (wallet) and on the box (env
  file). Proven 2026-09-13: the belt passes 4/4 **under its unit on the installed box**, the env
  file alone; the gate 5/5 under `mgmt-confirm`, which promoted generation 2.

## Open, and deliberately not built yet

Every open item on this box with its tracker (read 2026-11-12, rows updated since). The per-surface answer to "what is
still a human" is §The capability ledger.

| Open | State | Tracked by |
|---|---|---|
| Box-scoped credentials — today's entries are the jail's; first a scoped read-only kubeconfig for the box's plans | not minted | FU-012 |
| The substrate window: `management-sentinel` holds substrate bumps for a fixed slot and releases them one at a time | designed (§MB6, ADR-180); build orders 1–3 built, `mode: shadow`, nothing withheld yet | FU-319 |
| The sentinel's per-role unix user + env file; the doorbell edge | designed (§MB3), not built | FU-237 (c), (d) |
| `MgmtSentinelLoopStale`; `pkgs.devbox` off the `mgmt-belt` unit's `path` | not built | FU-305 |
| The `install_disk` axis of the node diff | not built | FU-235 |
| PXE flags set and cleared inside one reconciler sync (the reinstall class) | the interim shape is live (`flags.local.tf`); the reconciler half is not built | FU-244 |
| BMC credentials rotated into the wallet; a BMC path in `node-maintenance` | half landed | FU-288 |
| Router MASTER converge and router firmware on the CARP nodes as box runs | converge: the MASTER step `on` since 2026-12-29, its first box run CONFIRMED the same day (#5646, attended) (`apply_ansible.opnsense.master` — §Router config converge — the rolling path). Firmware: the BACKUP leg `on` since 2026-12-13, the MASTER leg `on` since 2026-12-26, its first update attended (§Router firmware — the BACKUP leg / the MASTER leg) | ROADMAP §Deploy paths |
| ci-runner VM replace as a box-run verb | `on` since 2026-11-14; no unattended run has closed clean yet (§The capability ledger) | no tracking item 2026-11-23 |
| Proxmox host maintenance as a box-run verb | attended today (§Hypervisor), box wiring not designed | no tracking item 2026-11-12 |
| The pilot's replacement (a Tiny; UEFI + vPro) — and with it a PXE install path and an automatic boot-failure rollback | waits on hardware | the private hardware register's R12 row |
| A CI gate on `mgmt/nixos/` (`nix flake check`) | deliberately not built: the repo's CI is a list of `devbox run` steps, and the step wants the nix cache warm on the runner first | — |

**The pilot's firmware, settled (read 2026-09-13):** UEFI-capable, but a CSM firmware whose
BIOS-setup priority is authoritative — a UEFI install landed, yet the firmware re-derives the NVRAM
order from the setup list on every boot (legacy entries first), so an `efibootmgr -o` was
overwritten and the box booted the stick. So `bootMode = "bios"`: GRUB in the BIOS-boot partition
is what the setup's "disk" entry boots, with no NVRAM dependency. Setup order for the pilot: disk
first, USB and PXE removed. `bootCounting` is moot while the pilot stays `bios`; for a UEFI
permanent box one `nix eval` settles it.

## Prior art worth knowing before trusting NixOS here

This lab's one lived NixOS-on-hardware attempt was **abandoned**: snore-recorder pivoted from
NixOS-on-Pi to Raspberry Pi OS Lite + systemd (2026-06-25, that repo's `CLEANUP.md`) after a
runtime USB-boot problem on ARM. It does not transfer to an x86 box with a local disk, but it does
mean nobody here has run NixOS in anger — which is exactly what the pilot is for.

And the snore deployment shape is NOT the model for updating this box: its ansible Job runs
**inside the cluster**, and pointing that at the recovery root would put the cluster in the root's
dependency cone. It is also deployment, not OS upgrade.
