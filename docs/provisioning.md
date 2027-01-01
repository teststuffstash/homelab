# Provisioning — Matchbox PXE + bare-metal Talos onboarding

How bare-metal nodes join the cluster. The PXE pipeline is built and verified; onboarding a new
node is a repeatable recipe. See `docs/runbook.md` for general ops.

## The PXE pipeline

- **Matchbox** runs as a Proxmox **unprivileged LXC** (CTID 210, `192.168.2.30`), deliberately
  out-of-cluster (always-on, survives a cluster `tofu destroy`). Built by `tofu/provisioning/`
  (LXC) + `ansible/matchbox*.yml` (install + TLS). Serves HTTP `:8080` (read API + `/assets`) and
  gRPC `:8081` (for the `poseidon/matchbox` tofu provider).
- **Boot lives on the LXC, not OPNsense** — a dnsmasq **proxy-DHCP + TFTP** on the LXC
  (`ansible/matchbox-proxydhcp.yml`); OPNsense's dnsmasq plugin won't emit the bootfile. The three
  boot files dnsmasq hands out are *staged* by `ansible/matchbox-ipxe-tftp.yml`, which runs no TFTP
  server of its own and ends by fetching each one back over TFTP — `--tags verify` is that probe
  standalone. Nothing tested this before 2026-09-23 and `undionly.kpxe` was missing for months, so
  every BIOS PXE client silently fell back to disk (FU-261).
- **Disk-by-default, install-on-match.** Chain: PXE ROM → iPXE binary (`undionly.kpxe` BIOS /
  `ipxe.efi` UEFI) → `http://192.168.2.30:8080/assets/boot-or-disk.ipxe` → Matchbox `/ipxe`. A MAC
  with a **`matchbox_group`** matches the `talos-worker` profile → boots Talos **maintenance mode**
  (RAM only, disk untouched). An unflagged MAC → 404 → boots local disk.
- The `talos-worker` profile boots Talos maintenance with NO `talos.config` — safe to flag a MAC
  for testing; the actual wipe/install is a separate, deliberate `tofu apply`.

Check what Matchbox will do for a MAC (from the jail):
```bash
devbox run -- curl -s "http://192.168.2.30:8080/ipxe?mac=<aa-bb-cc-dd-ee-ff>"   # 200=flagged→maint, 404=disk
```
Tail PXE attempts: `ssh -i ~/.claude/homelab-pve-ssh/id_ed25519 root@192.168.2.30
"journalctl -u dnsmasq --since '1 hour ago' | grep -i <mac-prefix>"` (`log-dhcp` is on).

## Onboarding recipe (reuse for each new metal node)

Bare-metal nodes are declared in **[`machines/machines.yaml`](../machines/machines.yaml)** — the one
inventory — as an entry flagged `talos_metal_node: true` with an `install_disk` (plus the optional
`longhorn_disks` / `pin_hostname` / `kata` / `avx2` / `ephemeral` / `kexec` flags; field semantics in that
file's header — `kexec: false` is for a box that must always reboot through its firmware). `tofu/locals.tf` reduces those entries to `local.metal_nodes`, which `tofu/metal.tf`
consumes — there is deliberately no `var.metal_nodes` map any more, so a node fact is edited in
exactly one place. After **any** edit to the YAML, regenerate the doc tables:
`devbox run -- python3 machines/generate.py` (re-running must produce an empty diff). Steps:

1. **Flag the MAC** — add a `matchbox_group` selecting the MAC to the `talos-worker` profile in
   `tofu/provisioning/flags.local.tf` (gitignored — the shape is in `matchbox.tf`'s header), then
   `devbox run -- tofu -chdir=tofu/provisioning apply -target=matchbox_group.<x>`
   (`source scripts/keepass-env.sh` exports `TF_VAR_proxmox_api_token`).
2. **Reserve its IP** in `opnsense/dnsmasq-dhcp.py` (`hwaddr → ip`, maintenance IP == node IP) (the data file; the
   serving Kea reads it, ADR-145) and converge both router nodes
   (`bash scripts/opnsense-router-node.sh converge <node>`, the onboarding skill's step). Run `dig`/the matchbox curl above
   to confirm 200.
3. **PXE-boot it into maintenance** (or USB ISO if PXE firmware is flaky — see below). It comes up
   at the reserved IP.
4. **Read its install disk:** `devbox run -- talosctl -n <ip> get disks --insecure` → pick the real
   SSD (not loop devices / USB stick / Optane). Add the node to `machines/machines.yaml` (or fill in
   the existing entry) with `talos_metal_node: true` + that `install_disk`, then
   `devbox run -- python3 machines/generate.py` and commit the regenerated tables.
5. **Install:** the main root runs on the management box (`docs/runbook.md` §the main root): push the
   branch, `MGMT_REF=origin/<branch> devbox run mgmt-tf -- plan -target='talos_machine_configuration_apply.metal["<name>"]'`,
   read the plan (a `-target` drags in whole resources — FU-248's incident), then `devbox run mgmt-tf -- apply <plan-id>`.
   Talos wipes the disk, installs, reboots.
6. ⚠️ **Remove the Matchbox flag** before/at the post-install reboot
   (`tofu -chdir=tofu/provisioning destroy -target=matchbox_group.<x>`) so the reboot boots from
   disk and doesn't loop back into maintenance/reinstall, then delete the group from
   `flags.local.tf`. No tracked file holds a per-node group — flags are procedure state (FU-244),
   and `devbox run machines-lint` fails on one in git.
6b. **Apply the zone label** — `zone:` in `machines.yaml` is NOT part of the machine config; it is a
   separate tofu resource in `tofu/longhorn.tf`, so the install leaves the node unlabelled:
   the same plan-by-id path, `devbox run mgmt-tf -- plan -target='kubernetes_labels.node_zone["<name>"]'` (or `longhorn_storage` /
   `longhorn_bulk_zone` when the node carries Longhorn disks — the `node_zone` `for_each` excludes
   those two sets). Then read the label back off the node.
   ⚠ Nothing fails without it. The node goes `Ready` either way, and ADR-114's zone-spread simply
   cannot distinguish an unlabelled node — which is how replicas quietly land in one failure
   domain. Missed on m70s (2026-09-07), the box bought to BE a third zone.
7. **Taint laptop/compute-tier nodes** ephemeral so Longhorn/stateful workloads don't schedule
   there — set `ephemeral: true` on its YAML entry (`local.ephemeral_nodes` →
   `kubernetes_node_taint.ephemeral["<name>"]`, `homelab.io/ephemeral`). Apply this **after** the
   node is Ready — while it still carries transient not-ready/cilium taints, `kube-controller-manager` owns
   `.spec.taints` and the apply conflicts (`kubectl wait --for=condition=Ready node/<name>` first).
   ⚠ Ready is not always enough: `cilium-operator-generic` keeps ownership of `.spec.taints` on a
   node whose agent-not-ready taint it stripped (nx-01, 2026-09-16 — Ready for 18 h, still
   `Field manager conflict`). **Never answer that with `force = true`**: taints are an atomic list
   and a forced apply makes tofu the owner of the whole list (the next apply drops the cordon and
   cilium's taints). Separately — and independent of force — the taint resource and
   `kubernetes_labels` used to share the default `Terraform` field manager, so **every re-apply of
   the taint stripped `topology.kubernetes.io/zone` off the node** (all six ephemeral nodes on
   2026-09-16, then wk-03 again on a non-forced re-test); the taint resource now carries its own
   `field_manager`. Re-read zone labels after any taint apply. The durable home for the taint is
   the Talos machine config — FU-235.
8. **Peer it with OPNsense BGP** — add the node IP to `bgp_node_ips` in
   `ansible/group_vars/opnsense.yml` and run
   `bash scripts/opnsense-playbook.sh ansible/opnsense-bgp.yml`. Cilium's BGP nodeSelector is
   every non-control-plane node, but OPNsense/FRR only accepts explicit neighbors — a worker
   missing from that list sits BGP `idle` forever and advertises no VIPs (the
   `state != established` Prometheus alert). A control plane is never listed ([`bgp.md`](bgp.md)).
   ⚠ **This step applies to EVERY new node, VM workers included** — it is not PXE/metal-specific.
   Missed twice now: the metal nodes at their 2026-06-11 onboarding, then the wk-03 VM at its
   2026-08-18 capacity-day onboarding (caught by the alert the same day).

## Known-good examples (entries in `machines/machines.yaml`)

- `wk-metal-01` — ThinkPad X240, .182, `/dev/sda` (500GB MX500), ephemeral tier, BIOS/legacy PXE.
  ⚠ a **Longhorn BULK zone** (ADR-089) — a wipe destroys bulk replicas; drain first. A kata node
  again since 2026-12-09 (it was not while it carried the garage-2 zone, 2026-09-16 → 12-09).
- `wk-metal-02` — ThinkPad X250, .183, `/dev/sda` (128GB SanDisk), legacy PXE; ephemeral tier,
  kata node. Was a CONTROL PLANE 2026-09-20 → 2026-12-09 (ADR-133); back to a worker when `cp-03`
  took the seat (FU-315) — the demotion recipe is [`controlplane-ha.md`](controlplane-ha.md) §CP10.
- `cp-03` — HP EliteBook 830 G6 (i5-8265U, 8+4 GB), .57, `/dev/sda` (Samsung MZNLN256 SATA M.2),
  UEFI PXE (BIOS: Secure Boot off, network boot on — F10 setup, Esc → F9/F12 menus; from Windows
  OOBE `shutdown /r /fw /t 0` lands in setup). **Control plane** since 2026-12-09 (ADR-133,
  FU-315), joined as a fresh install (no worker life first). etcd sync-write ~6.4 ms (etcd's dd
  probe, under etcd load) — 4× the X250, under the 10 ms line.
- `wk-metal-03` — laptop i5-6200U, .184, `/dev/sda`, ephemeral tier, **kata node** (`kata: true`
  → the `metal_kata` install image + `homelab.io/kata` label).
- `wk-metal-04` — **HP "Big Data" (the retired router) since 2026-10-20**, i5-2500/24GB, .186,
  `/dev/disk/by-id/wwn-0x500a0751e87b861f` (MX500 — `sdb` beside the two 7600p, hence the wwn; the
  original i5-3570K box died and its 7600p pair moved over with the identity), ephemeral tier, **kata node**. The roomy
  one; deliberately left without `avx2: true`, so it is out of `local.avx2_nodes` (Ivy Bridge has no
  AVX2 — Sandy Bridge neither — so goose rides schedule here but opencode SIGILLs) — see the comment on its
  `machines/machines.yaml` entry, and `local.avx2_nodes` in `tofu/locals.tf`.
- `hp-01` — .54, `/dev/disk/by-id/wwn-0x5001b44e2face231` (by wwn since 2026-09-24 — two identical
  128GB SATA SSDs make `/dev/sda` unsafe, #1965), Longhorn, WoL-capable.
- `m70s` — Lenovo ThinkCentre M70s SFF, .56, **`/dev/disk/by-id/nvme-Micron_MTFDHBA512TDV_21052D0C4364`**
  — ⚠ by-id since 2026-09-12: the OEM Micron enumerates as `nvme1n1` now that the Garage data disk
  (Samsung PM961, x16 LP) took `nvme0n1`. (The first NVMe install disk in the
  fleet — every earlier metal node installs to `/dev/sdX`), storage tier: **not** ephemeral, **not**
  kata, `zone: m70s`. Onboarded 2026-09-07 as ADR-114's third PHYSICAL Garage zone. UEFI PXE
  (`ipxe.efi`), and PXE-first in BIOS by operator choice so a wipe+reinstall needs no console —
  safe because an unflagged MAC 404s at Matchbox and chains to disk. No AVX2 (Pentium Gold G6400),
  `vmx` present. Its OEM disk arrived carrying a Windows GPT; the installer repartitioned it
  without a manual `talosctl wipe disk` (that step is for `longhorn_disks` entries, not the
  install disk).
- `thinkcentre` — ⚠ **RETIRED from cluster duty 2026-09-12** (→ the R12 management-box pilot;
  runbook §"Retire a node from cluster duty"). Kept as a known-good example because the quirks
  below are the box's, not the role's: .53, `/dev/sdb` (120GB Kingston), Longhorn + 2×Optane fast
  tier. Originally
  onboarded via **USB ISO** (`devbox run talos-usb`) when PXE appeared broken — the culprit was a
  **bad NIC cable** (100Mbps + link flapping), replaced 2026-06-11; it PXE-onboards fine now.

## Upgrading a node's Talos — metal AND nocloud VM

`talosctl upgrade` cordons the node, drains it, installs, reboots, then rejoins and uncordons
itself. What you must get right is `--image`, on three axes — **platform, schematic, version**:

```bash
devbox run -- talosctl --talosconfig tofu/talosconfig -n <node ip> -e <a healthy CP ip> \
  upgrade --image <factory installer URL>
```

| Node | Installer URL comes from |
|---|---|
| metal | `data.talos_image_factory_urls.metal.urls.installer` (= `local.talos_install_image`, top of `tofu/metal.tf`) |
| metal with `kata: true` (`machines/machines.yaml`) | `data.talos_image_factory_urls.metal_kata` — pass THIS one |
| VM (nocloud) | `data.talos_image_factory_urls.vm["<longhorn\|plain>-<role version>"].urls.installer` — the `longhorn` flag in `variables.tf` picks the schematic, the ROLE picks the version (`tofu/image.tf`) |

⚠ **Never the generic `ghcr.io/siderolabs/installer`** — which is exactly what `talosctl upgrade`
defaults to when `--image` is omitted. On a nocloud VM it installs the **metal** platform, so the
nocloud datasource is never read again and the node rejoins as a DHCP-addressed `talos-xxxxx`
ghost. That is ADR-014's failure, root-caused 2026-09-18. The pinned talosctl also trails the
fleet by a patch, so the default would downgrade as well. **Always pass `--image`.**

⚠ **The schematic is part of the node's identity.** Upgrading with the wrong one silently strips
extensions: probed 2026-09-18 on `wk-03` (a `longhorn = true` VM) upgraded with the PLAIN
schematic — iscsi-tools vanished and longhorn-manager crashlooped on
`nsenter … iscsiadm: No such file or directory`. The same trap on metal is the `metal_kata` row
above (and FU-076's reverse case). `talosctl get extensions` reports the live schematic id —
compare it after every upgrade, not just the version.

Point `-e` at a control-plane node, never the worker itself: talosctl performs the drain
**client-side** and fetches kubeconfig over `MachineService/Kubeconfig`, which is control-plane
only. (Symptom when you get this wrong: the install succeeds but the node may not reboot; a
manual `talosctl reboot` then boots the staged version.)

For a control-plane node, run the dedicated wrapper from [the management box](management-box.md):

```bash
devbox run cp-upgrade -- cp-01
```

**To move every node that trails its declaration**, don't loop by hand — `upgrade-behind` walks
`node-maintenance order`'s ranking, skips anything already at its declared version, sends control
planes through `cp-upgrade` and workers through `upgrade`, waits for the fleet to be whole (all
`Ready`, Cilium clean) between nodes, and stops at the first failure. `DRY=1` prints the plan. Run it
on the box as a transient unit, so a dropped ssh session cannot strand a control plane mid-upgrade:

```bash
systemd-run --unit=node-upgrade-behind --collect --working-directory=/var/lib/homelab \
  -p EnvironmentFile=/var/lib/mgmt/env --setenv=HOME=/root --setenv=PATH="$PATH" \
  devbox run node-maintenance -- upgrade-behind cp        # or: worker | all
journalctl -fu node-upgrade-behind
```

`--setenv=PATH` is load-bearing: a transient unit gets systemd's bare PATH, and devbox then dies on
"unable to source Nix profile" (2026-09-21, first real run). `DRY=1` goes in as `--setenv=DRY=1`.

**A node the reconciler owns** — `reconcile: auto` in `machines/machines.yaml`, every Talos node
since `reconcile_rollout.enabled` went on (2026-09-22) — needs none of this: the box's
reconciler runs this same `upgrade` verb on it (a control plane: `controlplane-upgrade.sh`) once the
applied declaration moves, one attempt per declared target, and parks it with an alert if that
attempt fails — [`management-box.md`](management-box.md) §MB4 (layers 3–5 and the rollout as built).

On the box the verbs read the declaration from the local main state and the client configs from
`/var/lib/mgmt/` by themselves (2026-09-21 — before that, every box-side run died on
`localhost:8080`, because `devbox run` points KUBECONFIG at a checkout path the box does not have).

It requires at least three Ready control planes, selects a healthy endpoint other than the target,
checks that etcd has an odd membership of at least three, takes an etcd snapshot under
`/var/lib/mgmt/etcd-snapshots/`, and then enters the same WIP-1 maintenance path workers use. It
verifies the declared version and schematic plus unchanged etcd membership after the node rejoins.
It also gates on Cilium's backend for the in-cluster apiserver Service either side of the reboot —
restarting an apiserver dropped it fleet-wide with no re-sync on Cilium 1.19.1
([closed spike](spikes/cilium-apiserver-restart-backend-loss.md)) — refusing to start on an already
broken fleet and rolling `ds/cilium` after the rejoin only when an agent is genuinely missing it.
The full path was rehearsed on 2026-09-19 with a separate one-node cluster on a disposable nx-02
VM: Talos v1.13.2 → v1.13.10 preserved the nocloud IP, hostname, schematic and etcd identity. The
reproducible lab installer is `scripts/controlplane-lab-install.sh`; its generated credentials are
ephemeral and must never be committed.

**The drain respects PodDisruptionBudgets and fails closed.** Probed 2026-09-18 on v1.13.10: a
`minAvailable: 1` PDB over a 1-replica pod made `talosctl … --drain` retry the eviction, then exit
1 **without rebooting** — while `kubectl drain` errored the same way. So a Longhorn last replica
on the node is a *stuck upgrade*, not data loss; clear it first with
`scripts/node-maintenance.sh settle <node>`. Never pass `--legacy`: that forces the old node-side
drain, the one siderolabs/talos#9882 reported ignoring PDBs.

**A version move has three satellites outside `tofu/`** — the Matchbox PXE assets
(`ansible/group_vars/matchbox.yml`), the Matchbox boot profile
(`tofu/provisioning/variables.tf`) and the USB fallback (`scripts/talos-usb.sh`). All three must
follow `var.talos_version_worker`, and a "keep in lockstep" comment was the only thing holding
them: the profile served v1.13.2 while the fleet ran v1.13.10, and the next box to PXE-boot got
the `page_table_check` kernel and never came up ([FU-246](follow-ups-archive.md), 2026-09-21); the bump that fixed it drifted
again a day later when the fleet moved to v1.14.1, and `talos-usb.sh` had been missed entirely.
`devbox run machines-lint` now fails naming each stale pin and the apply that follows it — the
asset download (`ansible/matchbox-talos-assets.yml`) and
`tofu -chdir=tofu/provisioning apply`. CI runs that lint, so the drift cannot reach master.

## Recovering a node whose INSTALLED config is broken

The onboarding recipe above assumes the box can be talked to. When the *installed* machine config
is what broke the network, it cannot — and the obvious move does not work:

⚠ **PXE does not force maintenance mode.** Talos reads its machine config from the **STATE
partition**, so a profile with no `talos.config` argument boots the kernel from the network and
then runs whatever is on disk. `wk-metal-02` PXE-booted cleanly three times on 2026-09-21
(matchbox logs 05:24, 05:32, 05:39) and came up as a `controlplane` running the broken config every
time; the only thing that changed between boots was the kernel version.

⚠ **`talosctl reset` needs the network the node just lost.** It is the documented way back to
maintenance ([onboarding step 6](#onboarding-recipe-reuse-for-each-new-metal-node)), and it is
unreachable in exactly the case you need it.

What works, from the console, with no network on the node — add one kernel arg to the PXE profile:

```
talos.experimental.wipe=system
```

Talos resets the system disk and reboots. With STATE gone the next PXE boot has no config to read
and lands in maintenance, which is where the normal recipe resumes. Measured 2026-09-21: wipe boot
05:47:42Z → maintenance `apid` answering 05:49:20Z.

Two things that bite:

- **Swap the profile back before that next boot**, or the box wipes in a loop — the post-wipe
  reboot PXEs again and re-reads the same arg. Point the group at the plain profile the moment
  matchbox logs the wipe boot's kernel fetch (here: swap took 15 s against a wipe-plus-reboot of
  ~90 s). Automate the swap rather than racing it by hand.
- **The flag is procedure state.** It belongs in `tofu/provisioning/flags.local.tf` — untracked
  (`*.local.tf`), FU-244 — never a commit.

## Firmware reality (why USB sometimes)

Smart-plug power alone isn't enough — some boxes need a display/console for a one-time BIOS change
(enable Network Stack / PXE OpROM, Secure Boot off, NIC first). The ThinkCentre needed exactly that
one-time visit (and its "PXE never works" turned out to be a bad cable, not firmware — USB ISO
remains the fallback for genuinely PXE-less boxes). This is the argument for vPro/AMT boxes.
