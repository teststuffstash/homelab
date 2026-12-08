# Longhorn distributed block storage. Replicated PVs across the always-on, real-disk
# nodes so stateful services no longer need hostPath + node-pinning (ROADMAP storage).
#
# Failure domains = physical boxes (topology zones): the standalone boxes (m70s, hp-01) are
# truly independent. replica=2 + zone soft-anti-affinity
# => the two copies always land in different zones. ⚠ Since thinkcentre left the cluster
# (2026-09-12) and wk-02 left the std tier (2026-09-14) std has exactly TWO nodes, so
# every r=2 std volume must hold one copy on m70s and one on hp-01 — there is no third zone to
# rebuild onto, and replicaSoftAntiAffinity=true means the failure mode is silent co-location,
# not a Pending volume. Re-check before adding std volumes (docs/storage-ledger.md).
#
# Talos: needs the iscsi-tools + util-linux-tools extensions on every node that MOUNTS a
# Longhorn volume, not merely on the ones that serve replicas — so the set is wider than the
# zone maps below (baked into both metal install images for every metal node, and into the
# 'longhorn' VM image for the wk-01/wk-02 VMs via var.nodes.*.longhorn). The namespace
# must be PodSecurity=privileged (Talos enforces baseline; Longhorn's instance-managers
# are privileged), same as monitoring.tf.
#
# ⚠️ BEFORE upgrading Talos to v1.14+: 1.14 mounts EPHEMERAL (/var) `noexec`, which breaks
# Longhorn v1 — instance-manager exec's engine binaries the engine-image DaemonSet drops in
# /var/lib/longhorn/engine-binaries/ (=> "permission denied", storage dies on the post-upgrade
# reboot). We run the v1 data engine (v2-data-engine=false), so we're affected. The fix is this
# document, which must reach a node's config BEFORE it upgrades:
#     apiVersion: v1alpha1
#     kind: VolumeConfig
#     name: EPHEMERAL
#     mount: { secure: false }   # re-enables exec (also drops nosuid/nodev on /var)
# WRITTEN (FU-033 (a)), keyed on the DECLARED version so it lands in the same apply as the bump:
# VMs in talos.tf (per node, the canary override included), metal in metal.tf (the worker version;
# merged into the nodes' own provisioning EPHEMERAL document where one exists).
# (Longhorn v2 / SPDK runs the data plane in-process and is NOT affected — moot if we migrate.)
# Ref: Talos v1.14.0-alpha.1 release notes ("noexec on EPHEMERAL").
#
# ⚠️ AND: 1.14 adds SecurityProfileConfig.workloadIsolation — LEAVE IT OFF. `talosctl gen config`
# emits it true for NEW clusters; an upgraded cluster has no such document and keeps the old
# behaviour, so the upgrade itself is safe. With it ON the kubelet runs in its own PID+mount
# namespace and cannot reach the host iscsid, which kills the in-tree iSCSI path Longhorn v1
# rides. This is a BOOT-FROM-GIT hazard, not an upgrade one: a cluster rebuilt from scratch on
# 1.14+ would isolate by default and break where this one does not (FU-033). A version bump no
# longer re-renders configs against the new minor's contract: talos.tf pins
# `local.talos_config_contract` apart from the install version, so moving it past 1.13 is its own
# deliberate PR — read that plan for this document.
# The PVC labels that put a volume in the daily Longhorn backup (FU-299): the RecurringJob is
# argocd/resources/longhorn-backup/recurringjob.yaml, the class table docs/longhorn-backup.md.
locals {
  longhorn_daily_backup_labels = {
    "recurring-job.longhorn.io/source"             = "enabled"
    "recurring-job-group.longhorn.io/daily-backup" = "enabled"
  }
}

variable "longhorn_version" {
  description = "Longhorn Helm chart version."
  type        = string
  # renovate: datasource=helm depName=longhorn registryUrl=https://charts.longhorn.io
  default = "1.13.0"
}

# zone per physical box. wk-02 (zone "proxmox") left this map 2026-09-14 (operator): with r=2 a
# std replica on the pve pool took no write off the network (both replicas ack), its consumers
# barely read, the pool is the fleet's tightest resource, and zone "proxmox" is the same failure
# domain as the VMs that mount the volumes — the box is compute, the SFFs are the storage zones.
# Its default disk was evicted + removed on the node CR first; `longhorn = true` STAYS on the VM
# (it mounts volumes: Home Assistant, Prometheus, Infisical, UniFi).
locals {
  longhorn_zones = {
    "hp-01" = "hp-01"
    # thinkcentre was here until 2026-09-12 (retired from cluster duty → the R12 pilot). m70s is
    # NOT in this map: it carries explicitly-registered tagged disks, not a create-default-disk
    # default disk, so its zone label comes from kubernetes_labels.node_zone (machines.yaml).
  }
  # Bulk-tier zones (ADR-089): nodes that carry ONLY tagged bulk disks — deliberately NOT in
  # longhorn_zones (no create-default-disk label; the disk is registered explicitly on the
  # Longhorn node CR with tags, like the Optane pattern) so no untagged default disk appears.
  longhorn_bulk_zones = {
    "wk-metal-01" = "wk-metal-01" # 500G MX500; ephemeral/compute-tier node (tainted, wipe-on-PXE)
    "wk-metal-04" = "wk-metal-04" # 500G SATA; same tier/shape (2026-08-07) — the third bulk zone.
    # Added because the bulk tier was a PAIR, and one half (wk-02) is a thin-provisioned VM disk on
    # a pve pool that had run to 99.14%. Two disks also meant every 2-replica bulk volume pinned one
    # copy to each, so wk-02 carried 298.5G of promises on 253.3G. A third zone gives the scheduler
    # somewhere to put a replica that is neither wk-02 nor the other laptop.
  }
}

# Label the storage nodes: Longhorn creates a default disk only on create-default-disk
# nodes (createDefaultDiskLabeledNodes below), and uses the zone label for anti-affinity.
resource "kubernetes_labels" "longhorn_storage" {
  for_each    = local.longhorn_zones
  api_version = "v1"
  kind        = "Node"
  metadata { name = each.key }
  labels = {
    "node.longhorn.io/create-default-disk" = "true"
    "topology.kubernetes.io/zone"          = each.value
  }
}

# Every other cluster member gets its zone label from machines.yaml (ADR-114): the two Longhorn
# resources above already own the label for their nodes (same values — machines.yaml is the
# source both agree with), this covers the rest so zone-spread rules can't treat unlabeled
# nodes as one implicit zone (cp-01/wk-01/wk-03 are all the SAME pve failure domain).
resource "kubernetes_labels" "node_zone" {
  for_each = {
    for n, z in local.machine_zones : n => z
    if !contains(keys(local.longhorn_zones), n) && !contains(keys(local.longhorn_bulk_zones), n) && !startswith(n, "ci-runner-") # the runner VMs are not k8s nodes
  }
  api_version = "v1"
  kind        = "Node"
  metadata { name = each.key }
  labels = {
    "topology.kubernetes.io/zone" = each.value
  }
}

# Bulk nodes get ONLY the zone label (anti-affinity), never create-default-disk.
resource "kubernetes_labels" "longhorn_bulk_zone" {
  for_each    = local.longhorn_bulk_zones
  api_version = "v1"
  kind        = "Node"
  metadata { name = each.key }
  labels = {
    "topology.kubernetes.io/zone" = each.value
  }
}

resource "kubernetes_namespace" "longhorn" {
  metadata {
    name = "longhorn-system"
    labels = {
      "pod-security.kubernetes.io/enforce" = "privileged"
      "pod-security.kubernetes.io/warn"    = "privileged"
      "pod-security.kubernetes.io/audit"   = "privileged"
    }
  }
}

resource "helm_release" "longhorn" {
  name       = "longhorn"
  namespace  = kubernetes_namespace.longhorn.metadata[0].name
  repository = "https://charts.longhorn.io"
  chart      = "longhorn"
  version    = var.longhorn_version
  # Release history capped at 3 (FU-304, 2026-10-05: 13 revisions / 2.7 MiB of release Secrets on
  # the apiserver; the provider default 0 = unbounded) — see cilium.tf.
  max_history = 3

  # Wait for the storage nodes to be labelled first so default disks land on them only.
  depends_on = [kubernetes_labels.longhorn_storage]

  values = [yamlencode({
    defaultSettings = {
      # storage only on labelled nodes; everything else stays compute-only
      createDefaultDiskLabeledNodes = true
      defaultDataPath               = "/var/lib/longhorn"
      defaultReplicaCount           = 2
      # least-effort, not best-effort (2026-08-04, homelab#94): rebalance only when a node is
      # genuinely under-used, rather than continuously chasing an even spread — every move is a
      # replica REBUILD, real IO across disks that are already tight (homelab#56 was
      # NodeDiskIOSaturation on wk-02's disk). Standing belt, not the fix: it balances replica
      # COUNT, and #94's imbalance is bytes-and-tiers (at the time: thinkcentre 19 replicas to
      # wk-02's 15). Enabled only now that the metering exists (argocd/resources/longhorn-alerts).
      replicaAutoBalance = "least-effort"
      # Drains: the default `block-if-contains-last-replica` blocks a maintenance window on any
      # replica-1 volume (longhorn-single/-fast/-scratch are replica-1 BY DESIGN) even when the
      # volume is detached and the replica stopped — 2026-09-09, thinkcentre (then a storage node)
      # held two detached coordinator-transcripts volumes. `allow-if-replica-is-stopped` lets the drain proceed when
      # the last replica is stopped (data offline for the window, back with the disk); an
      # ATTACHED last replica still blocks. scripts/node-maintenance.sh preflight names them.
      nodeDrainPolicy             = "allow-if-replica-is-stopped"
      replicaSoftAntiAffinity     = true
      replicaZoneSoftAntiAffinity = true # spread the 2 replicas across zones
      defaultDataLocality         = "best-effort"
      # 100 → 200 (2026-08-04, homelab#94's SECOND firing). At 100 Longhorn may promise only
      # `max - reserved` per disk, and the std tier hit that wall with real free space sitting
      # unused: thinkcentre (then a storage node) had 87.3G free but 0.7G of provisioning
      # headroom, wk-02 99.8G free and -0.1G headroom. A 2Gi transcripts volume could not place ANYWHERE, which stalled the
      # platform coordinator.
      # ⚠ This does NOT create disk. It trades a loud early failure (cannot schedule) for a late
      # destructive one (volume fills mid-write → read-only). It is only safe with metering, and
      # the Longhorn per-disk alert is still an unbuilt item in docs/storage-ledger.md — that is
      # now a prerequisite, not a nice-to-have.
      storageOverProvisioningPercentage = 200
      # Longhorn ≥1.9 renamed the boolean `orphanAutoDeletion` to this semicolon list
      # (`replica-data`, `instance`); the old key was silently dropped from the rendered
      # default-setting ConfigMap, so auto-deletion was OFF while tofu said `true`. Found
      # 2026-09-06: wk-metal-04's maintenance window left four orphaned replica dirs on its
      # bulk disk, and the 141G stale Garage copy blocked the Garage volume's own rebuild
      # onto that disk ("insufficient storage") until the orphans were deleted by hand
      # (scripts/node-maintenance.sh `up` now reports them). Grace period stays at the
      # 300 s default. Orphans on nodes that are down/unknown are never auto-deleted.
      orphanResourceAutoDeletion = "replica-data"
      # A filesystem trim also coalesces the removed snapshots under the volume head (FU-093's
      # "second layer", docs/storage-ledger.md). Without it a snapshot marked removed but parented
      # straight onto volume-head is never merged and keeps its blocks: mirror-ghcr-data held a
      # 133G one, 199G actual on a 161G volume. Run by the `filesystem-trim` RecurringJob
      # (argocd/resources/longhorn-backup/filesystem-trim.yaml); volumes keep `ignored` = follow this.
      removeSnapshotsDuringFilesystemTrim = true
      # Let Longhorn read the Metrics Server (argocd/platform/metrics-server.yaml) so it populates the
      # longhorn_*_cpu/memory_* metrics behind the dashboard's "CPU & Memory" panels.
      kubernetesMetricsServerMetricsEnabled = true
      # ADR-089: system components (instance-manager, CSI, engine-image DS) must run on the
      # bulk-tier node wk-metal-01, which carries the compute-tier taint. Format is Longhorn's
      # own "key=value:Effect" string, not a k8s toleration object.
      # ⚠ DANGER-ZONE setting: Longhorn saves it but leaves status.applied=false until ALL
      # volumes are detached — it will not roll the engine-image/CSI DaemonSets on a live
      # system. Found 2026-07-13: replicas couldn't schedule on wk-metal-01 (no engine image
      # there); bridged by patching the engine-image DS toleration directly (kubectl patch ds
      # engine-image-ei-* — same toleration as below). Same bridge applied 2026-07-16 to the
      # longhorn-csi-plugin DS (FU-081: scratch PVCs must ATTACH on the kata laptops, and the
      # setting didn't propagate to the already-deployed CSI driver either — without it CSINode
      # carries no longhorn driver there and every attach fails). Longhorn applies this setting properly
      # on the next full-detach window (e.g. a Longhorn upgrade); the manual patch is
      # equivalent and idempotent until then.
      taintToleration = "homelab.io/ephemeral=true:NoSchedule"
      # System-managed CSI components (FU-112(b), homelab#1664): the CSI node DaemonSet
      # `longhorn-csi-plugin` is NOT chart-rendered — `helm template` of the pinned chart emits only
      # longhorn-manager (DaemonSet), longhorn-driver-deployer and longhorn-ui (Deployments), and the
      # live DS carries no helm.sh/chart annotation (only longhorn.io/managed-by=longhorn-manager).
      # It is created and reconciled at runtime by longhorn-driver-deployer, so NO `longhornDriver.*`
      # values key can ever reach it — which is why the `resources` key on that line did nothing for
      # seven weeks (see the note there). This setting is the knob that does:
      #   chart 1.12.0 templates/default-setting.yaml:
      #     {{- if not (kindIs "invalid" .Values.defaultSettings.systemManagedCSIComponentsResourceLimits) }}
      #     system-managed-csi-components-resource-limits: {{ .Values.defaultSettings.systemManagedCSIComponentsResourceLimits | quote }}
      # and longhorn-manager acts on it directly — controller/setting_controller.go
      # `updateSystemManagedCSIComponentsResourceLimits()` patches the longhorn-csi-plugin DaemonSet's
      # containers (and the csi-attacher/-provisioner/-resizer/-snapshotter Deployments) in place and
      # rolls them; the keys are the Go struct json tags in types/setting.go
      # (`ComponentResourceLimits`: longhorn-csi-plugin, node-driver-registrar,
      # longhorn-liveness-probe, csi-attacher, csi-provisioner, csi-resizer, csi-snapshotter).
      # ⚠ The setting is the SOURCE OF TRUTH: a component omitted from this JSON has its resources
      # CLEARED (same function, `targetResources = corev1.ResourceRequirements{}`) — list every
      # component you want limited, and re-check on any Longhorn upgrade that the tags still match.
      # GUARANTEED (req==limit) per FU-112(b) — and the memory limit is the load-bearing half: the
      # Talos OOMController ranks `memory_max.hasValue() ? 0.0 : ...`, so a limit is what takes a pod
      # OUT of its victim list (docs/spikes/talos-psi-thresholds.md §1.2). All seven components were
      # BestEffort until 2026-09-14 and were picked ahead of the ride in the #63/#65 bursts and the
      # wk-02 11-kill spree (homelab#1664/#1672). Limits ~2× plausible peaks (csi-plugin is a small
      # Go node service); CPU limits are ceilings, so if the throttling panel (FU-224's 9–21 % read)
      # shows them throttling, raise the number HERE — this setting is live, unlike the dead key.
      systemManagedCSIComponentsResourceLimits = jsonencode({
        "longhorn-csi-plugin"     = { requests = { cpu = "300m", memory = "256Mi" }, limits = { cpu = "300m", memory = "256Mi" } }
        "node-driver-registrar"   = { requests = { cpu = "100m", memory = "128Mi" }, limits = { cpu = "100m", memory = "128Mi" } }
        "longhorn-liveness-probe" = { requests = { cpu = "100m", memory = "128Mi" }, limits = { cpu = "100m", memory = "128Mi" } }
        "csi-attacher"            = { requests = { cpu = "100m", memory = "128Mi" }, limits = { cpu = "100m", memory = "128Mi" } }
        "csi-provisioner"         = { requests = { cpu = "300m", memory = "256Mi" }, limits = { cpu = "300m", memory = "256Mi" } }
        "csi-resizer"             = { requests = { cpu = "100m", memory = "128Mi" }, limits = { cpu = "100m", memory = "128Mi" } }
        "csi-snapshotter"         = { requests = { cpu = "100m", memory = "128Mi" }, limits = { cpu = "100m", memory = "128Mi" } }
      })
    }
    persistence = {
      defaultClass             = true # make `longhorn` the default StorageClass
      defaultClassReplicaCount = 2
      defaultDataLocality      = "best-effort"
      # ADR-089 tier fence: the scheduler picks the EMPTIEST disk, so without this every new
      # standard replica would land on the (huge, wipe-prone, maybe-powered-off) bulk disks.
      # All original disks are tagged "std" (see the tagging note below) — the default class
      # only ever uses those.
      defaultDiskSelector = { enable = true, selector = "std" }
    }
    # FU-299: the BackupTarget `default` → the single-node Garage LXC on nx-02 (tofu/provisioning/
    # backup-target.tf), OUTSIDE Longhorn on purpose — the in-cluster Garage rides Longhorn itself.
    # `s3://<bucket>@<region>/`; the region is Garage's s3_region. The credential Secret (incl.
    # AWS_ENDPOINTS) is an ExternalSecret in argocd/resources/longhorn-backup/. Which volumes get
    # backed up, and the restore recipe: docs/longhorn-backup.md.
    defaultBackupStore = {
      backupTarget                 = "s3://longhorn-backup@garage/"
      backupTargetCredentialSecret = "longhorn-backup-target"
      pollInterval                 = 300
    }
    # single replica of the UI/manager bits is plenty for a homelab
    longhornUI = { replicas = 1 }
    # The user-deployed components need the same taint tolerance as defaultSettings.taintToleration
    # (that setting only covers system-MANAGED pods).
    # FU-112(b): GUARANTEED (req==limit) so the OOMController evicts the ~5Gi tenant ride, not
    # Longhorn's control/CSI plane (homelab#66/#65). BestEffort longhorn-manager/csi died first in the
    # #48 kata-ride OOM → block-device attach broke (FU-116a). Limits ~2× observed peaks (manager
    # ~352Mi, csi small). ⚠ VERIFY post-apply the pods actually gained the resources. VERIFIED
    # 2026-09-14 (homelab#1664): longhorn-manager DID inherit these (container-level limits); the CSI
    # node DaemonSet did NOT — it is not chart-rendered, and is fixed by
    # defaultSettings.systemManagedCSIComponentsResourceLimits below, not by any key on this line.
    # instance-manager/engine-image stay BestEffort: Longhorn-managed, and 1.12 has no memory-resource
    # setting for them (only guaranteed-instance-manager-cpu, CPU-only) — the FU-116 residual.
    # FU-224 (2026-09-08): manager cpu 150m → 300m (req==limit kept, Guaranteed QoS per FU-112b) — the
    # 150m was sized for memory, and the throttling panel read 9–21 % of CFS periods throttled per
    # manager pod (attach/rebuild/scheduling plane, not the data path — instance-manager is unlimited).
    # 2026-11-22 (homelab#3653): manager memory 512Mi → 768Mi (req==limit kept, Guaranteed). hp-01's
    # manager (32 replicas, the most of any node) read 466Mi = 91 % of 512Mi, 7 d peak 493Mi.
    # 768Mi is ~1.56× that peak: the manager now departs from the "~2× observed peaks (manager
    # ~352Mi" sizing in the FU-112(b) comment above, on purpose (1Gi = 2× was not needed).
    longhornManager = { tolerations = [{ key = "homelab.io/ephemeral", operator = "Equal", value = "true", effect = "NoSchedule" }], resources = { requests = { cpu = "300m", memory = "768Mi" }, limits = { cpu = "300m", memory = "768Mi" } } }
    # ⚠ Only the toleration on this line reaches anything: `longhornDriver` maps to the chart's
    # longhorn-driver-deployer Deployment (longhorn-1.12.0 templates/deployment-driver.yaml consumes
    # .Values.longhornDriver.{log.format,priorityClass,tolerations,nodeSelector} — and nothing else).
    # A `resources` key here is DEAD: it sat here from FU-112(b) until 2026-09-14 and reached no pod
    # (homelab#1664 — `helm template` with it set renders the deployer's container as
    # `resources: null`). The CSI node plane's resources come from the setting above.
    longhornDriver = { tolerations = [{ key = "homelab.io/ephemeral", operator = "Equal", value = "true", effect = "NoSchedule" }] }
    # Prometheus ServiceMonitor for longhorn-manager (:9500 longhorn_* metrics: volume
    # robustness/state, node storage, replica counts). Scraped via the relaxed selector
    # (monitoring.tf); alerts on degraded/faulted volumes + low storage live there.
    metrics = { serviceMonitor = { enabled = true } }
    # Chart 1.12.1 renders ingress NetworkPolicies for the manager, webhook, instance-manager, backing-
    # image and recovery-backend pods by DEFAULT (`networkPolicies.restrictInternalTraffic: true`, gated
    # on that key alone — 1.12.0 gated them on `networkPolicies.enabled`, false here). The manager policy
    # admits only longhorn-system pods, so Prometheus in `monitoring` would lose the :9500 scrape above
    # (release notes v1.12.1 "Internal Network Policies", longhorn#13438). Kept OFF = the 1.12.0 shape;
    # adopting them is its own change with a monitoring-namespace allow rule (review on homelab#2463).
    networkPolicies = { restrictInternalTraffic = false }
  })]
}

# ---- Fast (Optane) tier --------------------------------------------------
# ⚠ NO BACKING DISK SINCE 2026-09-12: the two Intel Optane M10 16GB drives were thinkcentre's,
# and thinkcentre left cluster duty (→ the R12 pilot). They are queued to move to wk-metal-04 as
# ride/ARC scratch, physically — until then this class has ZERO schedulable disks and a
# longhorn-fast PVC stays Pending. Kept declared (not deleted) because the move is planned and a
# StorageClass delete/recreate would orphan the XRD's `fast` storage-quota key; the class had zero
# consumers at retirement, which is what makes that safe (FU-159's scratch-only ruling).
# The drives mount via Talos machine.disks (machines.yaml `longhorn_disks` → metal.tf) at
# /var/lib/longhorn/optane{0,1} and are registered into Longhorn with the "fast" tag
# (scripts/longhorn-register-optane.sh — disk registration on an existing Longhorn node isn't
# cleanly tofu-managed, so it's an idempotent kubectl-patch script, not a resource).
#
# This StorageClass targets those disks. replica=1 + strict-local = lowest latency, no
# redundancy: pure scratch/cache. Both Optane live on ONE node, so a longhorn-fast volume is
# bound to that node's availability and its consumer pod must be schedulable there. NOT the
# default class — opt in by setting storageClassName: longhorn-fast.
resource "kubernetes_storage_class" "longhorn_fast" {
  metadata { name = "longhorn-fast" }
  storage_provisioner    = "driver.longhorn.io"
  reclaim_policy         = "Delete"
  allow_volume_expansion = true
  volume_binding_mode    = "Immediate"
  parameters = {
    numberOfReplicas    = "1"
    diskSelector        = "fast"
    dataLocality        = "strict-local"
    staleReplicaTimeout = "30"
    fsType              = "ext4"
  }
  depends_on = [helm_release.longhorn]
}

# ---- Bulk tier (ADR-089) ---------------------------------------------------
# Big, cheap, replicated capacity for large volumes (Garage S3 data, backups, datasets):
# wk-metal-01's 500G MX500 + wk-02's grown 240G virtual disk, both tagged "bulk"
# (wk-02's disk is dual-tagged "std"+"bulk"; the MX500 is bulk-ONLY so nothing
# platform-critical lives on the wipe-on-PXE laptop). replica=2 across those two zones —
# survives the laptop being reprovisioned or powered off. Like the Optane tier, disk
# registration/tagging is a node-CR patch, not tofu (see scripts/longhorn-tag-disks.sh):
#   wk-metal-01: explicit default-path disk, tags ["bulk"]
#   wk-02/hp-01 default disks: tags ["std"] (+ "bulk" on wk-02)
# Consumers do NOT pick this class directly — stacks get capacity via their claim's
# storage caps (ResourceQuota per StorageClass, docs/agents/agentstack.md).
resource "kubernetes_storage_class" "longhorn_bulk" {
  metadata { name = "longhorn-bulk" }
  storage_provisioner    = "driver.longhorn.io"
  reclaim_policy         = "Delete"
  allow_volume_expansion = true
  volume_binding_mode    = "Immediate"
  parameters = {
    numberOfReplicas    = "2"
    diskSelector        = "bulk"
    dataLocality        = "disabled" # consumer pods can't run on the tainted bulk node anyway
    staleReplicaTimeout = "30"
    fsType              = "ext4"
  }
  depends_on = [helm_release.longhorn]
}

# ---- Scratch tier (FU-081, ADR-089 addendum) --------------------------------
# Throwaway per-ride volumes: the docker-mode agent pods' /var/lib/docker (agent-session.sh
# mounts one as an ephemeral BLOCK PVC — kata hotplugs it as virtio-blk, the one disk shape
# where overlay2 works inside the microVM). replica=1 on the bulk disks: scratch data on the
# roomy pool, and losing a replica just kills a ride that dies with it anyway. No fsType —
# consumers take volumeMode: Block and mkfs themselves.
# ---- Single-replica standard tier (homelab#94) ------------------------------
# For volumes whose durability already lives somewhere else — the coordinator transcript stores
# are synced to Garage by transcripts-sync, so the second replica buys re-attach convenience, not
# safety. It costs more than it looks: a 2-replica volume needs TWO schedulable std disks, and on
# 2026-08-04 there was exactly one (hp-01 under the 25% minimal-available floor, wk-02 at the
# storageOverProvisioningPercentage=100 ceiling) — so the janitor pod hung 40min on a volume that
# could not place. Same std fence as the default class, half the disks required.
# FU-132 migrates the existing coordinator-transcripts PVCs onto this (storageClassName is
# immutable — it needs a delete+recreate, and the live volumes are patched to 1 replica already).
resource "kubernetes_storage_class" "longhorn_single" {
  metadata { name = "longhorn-single" }
  storage_provisioner    = "driver.longhorn.io"
  reclaim_policy         = "Delete"
  allow_volume_expansion = true
  volume_binding_mode    = "Immediate"
  parameters = {
    numberOfReplicas    = "1"
    diskSelector        = "std"
    dataLocality        = "best-effort"
    staleReplicaTimeout = "30"
  }
  depends_on = [helm_release.longhorn]
}

resource "kubernetes_storage_class" "longhorn_scratch" {
  metadata { name = "longhorn-scratch" }
  storage_provisioner    = "driver.longhorn.io"
  reclaim_policy         = "Delete"
  allow_volume_expansion = true
  volume_binding_mode    = "Immediate"
  parameters = {
    numberOfReplicas    = "1"
    diskSelector        = "bulk"
    dataLocality        = "best-effort" # a ride on wk-metal-01 can land next to its replica
    staleReplicaTimeout = "30"
  }
  depends_on = [helm_release.longhorn]
}

# ---- Node-local XFS singles (ADR-114 as amended 2026-09-07) ---------------------------
# For engines that replicate THEMSELVES (Garage rf=3, CNPG replica-1 + zone anti-affinity):
# storage stores singles. replica=1 + strict-local = the volume lives on the disk of the node
# the consumer pod runs on, full stop — a pod that lands elsewhere fails to attach instead of
# quietly reading over the network (the zone pin must stay true or the engine's failure-domain
# math is wrong). XFS because every other class here is ext4 by configuration, and ext4's inode
# limits were the one real argument in ADR-114 (loki/ert object counts); fsType cannot change on
# an existing volume, so this is a NEW class and consumers migrate by PVC recreation. Binding
# WAITS for the consumer: with Immediate, Longhorn would place the replica before the scheduler
# picked a node, and strict-local would then pin the pod to wherever Longhorn guessed. No
# diskSelector on purpose — the consumer's node affinity is the fence (one disk per zone node),
# and the zone disks carry the `garage` tag, selected per volume CR (longhorn-tag-disks.sh). Placement rulings + measured
# engine overhead: docs/storage-ledger.md §2026-09-07.
resource "kubernetes_storage_class" "longhorn_local_xfs" {
  metadata { name = "longhorn-local-xfs" }
  storage_provisioner    = "driver.longhorn.io"
  reclaim_policy         = "Delete"
  allow_volume_expansion = true
  volume_binding_mode    = "WaitForFirstConsumer"
  parameters = {
    numberOfReplicas    = "1"
    dataLocality        = "strict-local"
    staleReplicaTimeout = "30"
    fsType              = "xfs"
  }
  depends_on = [helm_release.longhorn]
}

# ---- Node-local std singles for CNPG (ADR-114: engines replicate, storage stores singles) ------
# The Postgres sibling of longhorn-local-xfs: replica=1 + strict-local, but FENCED to the std tier.
# longhorn-local-xfs has no diskSelector (the Garage pods' zone affinity is its fence), which would
# let a CNPG volume land on m70s's PM961 — the Garage zone's DEDICATED disk (tag `garage`). Here the
# fence is `std`, and the consumer's node affinity must name nodes that have a std disk: a pod
# scheduled onto a diskless node (wk-01/wk-04 today) gets a volume that can never place. The
# CNPG Clusters pin `topology.kubernetes.io/zone In [hp-01, m70s]` for exactly that reason —
# grow the list when a std disk joins another untainted zone. Placement ruling + why r2 was
# retired for Postgres: docs/storage-ledger.md §2026-09-21.
resource "kubernetes_storage_class" "longhorn_local_std" {
  metadata { name = "longhorn-local-std" }
  storage_provisioner    = "driver.longhorn.io"
  reclaim_policy         = "Delete"
  allow_volume_expansion = true
  volume_binding_mode    = "WaitForFirstConsumer"
  parameters = {
    numberOfReplicas    = "1"
    diskSelector        = "std"
    dataLocality        = "strict-local"
    staleReplicaTimeout = "30"
    fsType              = "xfs"
  }
  depends_on = [helm_release.longhorn]
}
