# Bare-metal Talos workers (PXE-installed via Matchbox, NOT Proxmox VMs).
#
# Deliberately separate from var.nodes / proxmox.tf so adding metal never touches the
# VM cluster — these resources reuse the shared cluster secrets + endpoint only.
# Flow: box PXE-boots Talos (maintenance mode, DHCP-reserved IP) -> `tofu apply` pushes
# this worker config -> Talos installs to disk, reboots, joins the cluster.
# Install image = the **metal** schematic (image.tf): iscsi-tools + util-linux-tools for
# Longhorn, but NO qemu-guest-agent (that VM-only extension hangs the boot on physical HW —
# root cause of the metal flapping, see image.tf). MUST be set or the install goes vanilla.
# Changing it requires a reinstall (reset → maintenance → `tofu apply -replace`).
locals {
  talos_install_image = data.talos_image_factory_urls.metal.urls.installer
  # FU-033 (a) on metal — see the EPHEMERAL VolumeConfig below. Metal has no per-node version
  # override: every metal node's declared version is the worker version.
  metal_ephemeral_insecure = tonumber(split(".", trimprefix(var.talos_version_worker, "v"))[1]) >= 14
}

# The node set + its per-node flags (install_disk / longhorn_disks / pin_hostname / kata) live in
# **machines/machines.yaml** — the one inventory, also read by machines/generate.py for the doc
# tables. `local.metal_nodes` (tofu/locals.tf) reduces it to the entries flagged
# `talos_metal_node: true`; the field semantics are documented there and in the YAML header.
# To add a node: add it to machines.yaml (docs/provisioning.md's onboarding recipe), regenerate
# the tables, apply. There is deliberately no `var.metal_nodes` override any more — a var that
# shadows the YAML would re-create the two-copies drift this indirection exists to remove.

data "talos_machine_configuration" "metal" {
  for_each = local.metal_nodes

  cluster_name     = var.cluster_name
  cluster_endpoint = local.cluster_endpoint
  # ADR-133: metal is no longer worker-only — `controlplane: true` in machines.yaml promotes a box
  # to a control plane (the laptop CP). Talos bakes machine_type at INSTALL, so flipping the flag
  # on a running node plans a config change that does nothing; the node goes back to maintenance
  # and reinstalls (docs/provisioning.md).
  machine_type       = each.value.controlplane ? "controlplane" : "worker"
  machine_secrets    = talos_machine_secrets.this.machine_secrets
  kubernetes_version = trimprefix(var.kubernetes_version, "v")
  # The machine-config CONTRACT, shared with the VMs and pinned apart from any install version
  # (talos.tf `local.talos_config_contract` — why). The INSTALL version is a different thing:
  # metal keeps the WORKER version on both roles (image.tf `data.talos_image_factory_urls.metal`),
  # deliberately — unlike the VMs, whose version follows their role (image.tf
  # `local.talos_role_version`). The split exists to let the two planes roll independently, and
  # metal's installer image is one factory URL for the whole fleet (`local.talos_install_image`):
  # keying it off the role would fork the metal image per role for no gain, and would install
  # ADR-133's brand-new CP onto whatever the VM control plane happens to trail at. A metal CP
  # converges with the rest of the control plane via `devbox run cp-upgrade`.
  talos_version = local.talos_config_contract

  # Hostname is PINNED via the HostnameConfig document (highest-priority source, overrides DHCP),
  # so a cold-booted node no longer ghosts as `talos-xxx` if it DHCP-discovers before dnsmasq.
  # NOTE the provider quirk (terraform-provider-talos#296): the generated config already contains
  # a `HostnameConfig` doc with `auto: stable`. `auto` and `hostname` are mutually exclusive and
  # setting the legacy `machine.network.hostname` conflicts with it (`static hostname is already
  # set in v1alpha1 config`). The working fix is to patch that doc: set `hostname` AND delete the
  # `auto` key via the strategic-merge `$patch: delete` directive (per #296; field is `hostname`,
  # not `static`, confirmed against the v1.13 HostnameConfig reference).
  # ⚠️ INSTALL-TIME ONLY. Applying a hostname change to a *running* node re-derives the name live
  # and ghosts it (cluster-crashing — al9ef9 in #296, and seen here 2026-06-09). Changing this
  # field requires a reinstall: reset → maintenance → `tofu apply -replace` (a plain apply is a
  # no-op against an already-applied node). See docs/runbook.md.
  config_patches = concat(
    [yamlencode({
      machine = {
        # legacyBIOSSupport only where set: emitting `false` everywhere would rewrite every metal
        # node's config for nothing (machines.yaml `legacy_bios`).
        install = merge({
          disk  = each.value.install_disk
          image = each.value.kata ? data.talos_image_factory_urls.metal_kata.urls.installer : local.talos_install_image
        }, each.value.legacy_bios ? { legacyBIOSSupport = true } : {})
      }
    })],
    [local.registry_mirrors_patch],
    # The endpoint VIP — metal control planes only (talos.tf). A metal CP is an etcd member like
    # any other, so it campaigns for the address on the same terms. The `_dhcp` variant is the
    # load-bearing half: a PXE box's address comes from Talos's DEFAULT dhcp4 operator, which this
    # patch suppresses the moment it names the interface, so it has to ask for DHCP explicitly.
    # The VM variant (local.cp_vip_patch) would leave a metal CP with no address at all — which is
    # what happened to wk-metal-02 on 2026-09-20 (docs/controlplane-ha.md §CP6).
    each.value.controlplane ? [local.cp_vip_patch_dhcp] : [],
    # The patches every control plane carries on the same terms as the VMs (talos.tf
    # local.cp_common_patches: the frozen SA issuer, ADR-136, and the cluster-scoped patch — CNI
    # none, kube-proxy off, the PodSecurity kata exemption). One shared list since homelab#1845,
    # when the cluster patch existed for VMs only and wk-metal-02 deployed flannel fleet-wide.
    each.value.controlplane ? local.cp_common_patches : [],
    # Kata-capable nodes advertise it; the `kata` RuntimeClass (kata.tf) schedules on this label.
    each.value.kata ? [yamlencode({
      machine = { nodeLabels = { "homelab.io/kata" = "true" } }
    })] : [],
    # ARC runner pool. The scale set selects on the homelab.io/ephemeral LABEL while tolerating the
    # same-named TAINT (argocd/platform/arc-runners.yaml) — so the taint alone lets runners past a
    # node without ever sending them there. tofu/talos.tf carries this block for VMs and declines
    # it for metal deliberately: labelling an 8 GB kata laptop would widen the pool onto the
    # headroom a microVM needs. Hence a per-node opt-in rather than `local.ephemeral_nodes`, and
    # boot-from-git rather than the imperative `kubectl label` wk-metal-01/-02 still carry — that
    # one does not survive a reinstall, which is why wk-metal-03/-04 silently left the pool.
    each.value.arc ? [yamlencode({
      machine = { nodeLabels = { "homelab.io/ephemeral" = "true" } }
    })] : [],
    # Kata nodes run k3d/kind-in-dind rides whose kata microVM grows to ~5Gi. Without a memory
    # reservation the kernel global-OOMs the node and takes cilium/longhorn as collateral
    # (FU-112b; incidents #63-66, #68, #69). Reserve memory + raise the HARD eviction threshold
    # so the kubelet EVICTS the (non-critical) ride ~½GiB before the kernel OOMs — cilium/longhorn
    # are system-node-critical and exempt from eviction. KATA NODES ONLY (they alone carry the k3d
    # spikes; desktops/VMs use different math and aren't urgent). Maps are written in FULL: Talos
    # kubelet.extraConfig can replace a nested map, so the cpu/pid/ephemeral + disk-pressure
    # defaults are restated here or they'd be lost (verify via .../proxy/configz after apply).
    each.value.kata ? [yamlencode({
      machine = {
        kubelet = {
          extraConfig = {
            systemReserved = {
              cpu                 = "50m"
              memory              = "512Mi"
              "ephemeral-storage" = "256Mi"
              pid                 = "100"
            }
            kubeReserved = {
              memory = "256Mi"
            }
            evictionHard = {
              "memory.available"   = "512Mi"
              "imagefs.available"  = "15%"
              "imagefs.inodesFree" = "5%"
              "nodefs.available"   = "10%"
              "nodefs.inodesFree"  = "5%"
            }
            # Image GC floor for the ride nodes (2026-09-01). On the two BULK-tier laptops
            # /var/lib/longhorn shares the Talos EPHEMERAL partition with the image store
            # (ADR-089 addendum), and the two floors never met: kubelet only starts GC at 85%
            # USED (default) while Longhorn refuses new replicas under 25% FREE — so every
            # per-build arc-runner/agent-base image accumulated (wk-metal-01: 21 arc-runner
            # builds = 75G of a 185G image store) until both bulk disks sat at ~23% free,
            # `Schedulable=False`, and no `longhorn-scratch` PVC — i.e. no docker:true worker
            # pod — could place fleet-wide (oracle-fleet#328/#329/#330, 2026-09-01). GC now
            # starts at 60% used and prunes unused images down to 50%, which keeps ≥25% free
            # while Longhorn's actual data stays under ~40% of the disk. Cost: re-pulls of old
            # image versions through the registry mirrors — nothing these nodes keep is unique.
            imageGCHighThresholdPercent = 60
            imageGCLowThresholdPercent  = 50
          }
        }
      }
    })] : [],
    # The same image-GC floor for EVERY non-kata metal node (operator, 2026-12-10: the kubelet's
    # cleanup must start before Longhorn's floor, not ten points after it). The collision is a
    # property of the shared partition, not of kata: the image store and /var/lib/longhorn sit on
    # the same Talos EPHEMERAL partition wherever Longhorn has a default disk, and Longhorn stops
    # placing replicas at 75% used while the kubelet default only starts image GC at 85%. This
    # was fenced to a machines.yaml flag, `longhorn_default_disk` (m70s, 2026-09-07), which missed hp-01:
    # its default disk is registered but unscheduled, so the flag was never set, the image store
    # grew to 93 G of 125 G and LonghornDiskBelowSchedulingFloor fired for a day (2026-12-09).
    # The flag is gone, so there is none to forget — the VMs carry the same floor unconditionally (talos.tf). Kata nodes
    # have it in the block above, so this stays fenced to `!kata` — no node gets the keys twice.
    # Only these two keys: the kata block's memory reservations are kata math and stay kata-only.
    !each.value.kata ? [yamlencode({
      machine = {
        kubelet = {
          extraConfig = {
            imageGCHighThresholdPercent = 60
            imageGCLowThresholdPercent  = 50
          }
        }
      }
    })] : [],
    # AVX2 node label (boot-from-git, replaces the imperative `kubectl label`). The Haswell/Broadwell
    # ThinkPads have AVX2; hp-01 does not. Talos applies machine.nodeLabels live.
    contains(local.avx2_nodes, each.key) ? [yamlencode({
      machine = { nodeLabels = { "homelab.io/cpu-avx2" = "true" } }
    })] : [],
    # `kexec: false` (machines.yaml). Talos reboots by kexec when it can, and an upgrade's reboot
    # is one of those; with this sysctl the kernel refuses the kexec load (EPERM), Talos logs
    # "kexec support is disabled via sysctl" and carries on with a normal reboot through the
    # firmware. A sysctl, so it applies live. The kernel does not let it be set back to 0, so
    # removing the flag takes effect at the node's next boot.
    each.value.no_kexec ? [yamlencode({
      machine = { sysctls = { "kernel.kexec_load_disabled" = "1" } }
    })] : [],
    each.value.pin_hostname ? [yamlencode({
      apiVersion = "v1alpha1"
      kind       = "HostnameConfig"
      hostname   = each.key
      auto       = { "$patch" = "delete" }
    })] : [],
    # Format + mount any extra disks under /var/lib/longhorn so longhorn-manager can see them
    # (it host-mounts only that path). Talos partitions (GPT, full disk) + makes a filesystem +
    # mounts. The mountpoint is the entry's `name`, which is ALSO its node.longhorn.io disk key —
    # never rename one that holds replicas, Longhorn would call the old key missing.
    # ⚠ Talos refuses a device that already carries a partition table; `talosctl wipe disk <dev>`
    # first. Prefer /dev/disk/by-id/wwn-* devices — this directive PARTITIONS, so a re-enumerated
    # /dev/sdX on a two-same-size-disk box formats the wrong one (hp-01, 2026-08-25).
    length(each.value.longhorn_disks) > 0 ? [yamlencode({
      machine = {
        disks = [for d in each.value.longhorn_disks : {
          device     = d.device
          partitions = [{ mountpoint = "/var/lib/longhorn/${d.name}" }]
        }]
      }
    })] : [],
    # Cap EPHEMERAL (/var) so a USER VOLUME on the same disk has room. Talos provisions SYSTEM
    # volumes before user volumes and grows the `grow: true` ones last, so an uncapped EPHEMERAL
    # takes the whole install disk and the user volume never provisions — siderolabs/talos
    # discussion #12713, whose maintainer answer IS this cap. Default install behaviour (no cap)
    # is what m70s got on 2026-09-07: EPHEMERAL 510GB of a 512GB disk, zero free space, and the
    # ADR-114 Garage zone had nowhere to live.
    # ⚠ INSTALL-TIME ONLY: "the volume configuration is only applied when the volume has not been
    # provisioned yet". Changing this on a running node does nothing; XFS cannot shrink. Wipe +
    # reinstall (docs/provisioning.md) is the only path, which is why it is cheapest on a new box.
    #
    # FU-033 (a), the metal half of talos.tf's: Talos 1.14 mounts EPHEMERAL (/var) noexec, which
    # kills Longhorn v1's instance-manager (longhorn.tf) — so every metal node carries
    # `mount: {secure: false}` once the metal install version (var.talos_version_worker, the one
    # metal installer URL) is ≥ v1.14, landing in the same apply as the bump, before any node
    # upgrades. Talos accepts ONE document per volume name, so it is MERGED into the provisioning
    # document on the nodes that already declare one, and stands alone on the rest.
    (each.value.ephemeral_max_size != null || each.value.ephemeral_disk_selector != null || local.metal_ephemeral_insecure) ? [yamlencode(merge(
      {
        apiVersion = "v1alpha1"
        kind       = "VolumeConfig"
        name       = "EPHEMERAL"
      },
      (each.value.ephemeral_max_size != null || each.value.ephemeral_disk_selector != null) ? {
        provisioning = merge(
          each.value.ephemeral_max_size != null ? { maxSize = each.value.ephemeral_max_size } : {},
          # diskSelector moves EPHEMERAL off the system disk entirely (ride hosts: image store +
          # scratch on a DRAM-cached NVMe while boot stays on a legacy-bootable SATA bay disk).
          each.value.ephemeral_disk_selector != null ? { diskSelector = { match = each.value.ephemeral_disk_selector } } : {},
        )
      } : {},
      local.metal_ephemeral_insecure ? { mount = { secure = false } } : {},
    ))] : [],
    # User volumes — node-local XFS partitions mounted at /var/mnt/<name> (partition label u-<name>).
    # ADR-114 wants Garage on node-local XFS, NOT Longhorn (engines replicate, storage stores
    # singles), and a DEDICATED partition rather than a hostPath into /var: sharing the Talos
    # ephemeral partition is exactly how the kata laptops' image store starved the bulk tier
    # (ADR-089 addendum, 2026-09-01). `grow: true` here is the other half of #12713's answer —
    # EPHEMERAL is bounded, so this one absorbs the remainder of the disk.
    [for v in each.value.user_volumes : yamlencode(merge({
      apiVersion = "v1alpha1"
      kind       = "UserVolumeConfig"
      name       = v.name
      provisioning = merge({
        diskSelector = { match = "system_disk" }
        },
        try(v.min_size, null) != null ? { minSize = v.min_size } : {},
        try(v.grow, null) != null ? { grow = v.grow } : {},
      )
      filesystem = { type = "xfs" }
    }))]
  )
}

# The compute/ephemeral tier (the laptops + the i5-3570K desktop) — not always-on, vanilla
# install (no Longhorn disk / iscsi). Taint them so stateful services (which tolerate nothing
# special) never schedule there; explicitly-tolerating workloads (e.g. CI runners) still can.
# Membership is the `ephemeral: true` flag in machines/machines.yaml (local.ephemeral_nodes) —
# it used to be four near-identical hand-written resources, one per node.
# Applied AFTER the node joins the cluster (docs/provisioning.md step 7).
resource "kubernetes_node_taint" "ephemeral" {
  for_each = local.ephemeral_nodes

  metadata { name = each.key }
  taint {
    key    = "homelab.io/ephemeral"
    value  = "true"
    effect = "NoSchedule"
  }
  # Its OWN field manager (2026-09-16): both this resource and kubernetes_labels default to the
  # server-side-apply manager "Terraform", and SSA prunes every field that manager owns and the
  # new patch omits — so ANY re-apply of this taint stripped `topology.kubernetes.io/zone` off the
  # node (all six ephemeral nodes, then wk-03 again on a non-forced re-test), and a labels apply
  # could do the reverse to the taint. A distinct manager confines the prune to this resource's
  # own fields. ⚠ NEVER `force = true` here either: `.spec.taints` is an atomic list, so a forced
  # apply makes this resource the owner of the WHOLE list and the next apply drops the cordon and
  # cilium's taints (nx-01 planned "- taint node.kubernetes.io/unschedulable"). The standing
  # conflict on a node cilium-operator has already untainted is unsolved here — the taint's proper
  # home is the Talos machine config (machine.nodeTaints), FU-235.
  field_manager = "tofu-node-taint"
  # The provider reads the node's WHOLE taint list into `taint`, so every taint this resource did
  # not declare — the reconciler's `homelab.io/talos-behind` rollout pressure, a cordon, cilium's
  # startup taint, a memory-pressure taint — planned as an in-place update here, and the box
  # refused the whole root for the length of every rollout (2026-12-09/10). What this gives up:
  # tofu no longer REPAIRS the taint. The provider drops the resource from state (→ a create) only
  # when the node's taint list is EMPTY; a node that loses the ephemeral taint while it carries any
  # other one plans nothing. The detector for that is the belt's `taints` axis (mgmt-probe.sh,
  # declared vs live → MgmtNodeLiveStateDrift), the repair a `-replace` of this address. Likewise
  # an edit to the taint block above is ignored until the resource is replaced.
  lifecycle { ignore_changes = [taint] }
}

# State moves for the four resources the for_each above replaces (same node, same taint, same
# provider id) — so this refactor plans as a pure no-op instead of destroy+create, which would
# briefly untaint a live node and let stateful pods land on it.
moved {
  from = kubernetes_node_taint.laptop
  to   = kubernetes_node_taint.ephemeral["wk-metal-01"]
}

moved {
  from = kubernetes_node_taint.laptop_x250
  to   = kubernetes_node_taint.ephemeral["wk-metal-02"]
}

moved {
  from = kubernetes_node_taint.laptop_kata
  to   = kubernetes_node_taint.ephemeral["wk-metal-03"]
}

moved {
  from = kubernetes_node_taint.desktop_kata
  to   = kubernetes_node_taint.ephemeral["wk-metal-04"]
}

resource "talos_machine_configuration_apply" "metal" {
  for_each = local.metal_nodes

  client_configuration        = talos_machine_secrets.this.client_configuration
  machine_configuration_input = data.talos_machine_configuration.metal[each.key].machine_configuration
  node                        = each.value.ip
  endpoint                    = each.value.ip
  # no_reboot: a change Talos cannot apply live FAILS the apply instead of rebooting the node —
  # the full note is on talos.tf `talos_machine_configuration_apply.node`.
  apply_mode = "no_reboot"
}
