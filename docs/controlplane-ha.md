# Control-plane HA — the endpoint, the VIP, and the issuer riding on it

**Built under:** FU-243 (archived 2026-09-22 — three CPs, the `.50` endpoint, all live).

The mechanism behind [ADR-133](adr.md) (three control planes behind a Talos shared VIP) and
[ADR-136](adr.md) (freeze the ServiceAccount issuer). Phasing and the fleet-role reasoning live in
[`../ROADMAP.md`](../ROADMAP.md) §HA model; the address ruling in [`ip-plan.md`](ip-plan.md)
§"The control-plane endpoint VIP"; the node-level install/upgrade recipes in
[`provisioning.md`](provisioning.md). This page owns what neither of those does: **what
`cluster_endpoint` actually decides, why moving it was an outage, and the order that makes the
rest of the program boring.**

## CP1. What `cluster_endpoint` decides

`local.cluster_endpoint` (`tofu/locals.tf`) is one string doing three unrelated jobs:

| It becomes | Read by | Safe to move? |
|---|---|---|
| `cluster.controlPlane.endpoint` in every machine config | a node bootstrapping, KubePrism's seed list | yes |
| the kubeconfig `server:` URL | external `kubectl` — the jail and the [management box](management-box.md) | yes, but `talos_cluster_kubeconfig` does NOT re-render it and `plan` reads clean — §CP8 |
| `--service-account-issuer` **and** `--api-audiences` on kube-apiserver | **every ServiceAccount token ever minted** | **no — this is the one that bites** |

A token carries the `iss`/`aud` it was minted with, and the apiserver rejects one whose `iss` is not
among its configured issuers. Moving the string therefore 401s every token already in the cluster,
at once, with no grace period. Measured live 2026-09-20 11:34Z: cilium-operator, crossplane,
cnpg-operator, longhorn's csi-provisioner and kube-state-metrics all CrashLoopBackOff, ARC runners
wedged so CI stopped, `sum(up)` 48 → 0 — a cluster-wide control-plane outage inside a minute.

**The data plane never noticed.** Running pods kept running and every node read `Ready` throughout,
which is why a node-health rehearsal passed it and why the operator, not the session, found it. The
check that catches this class is a **token-authenticated call**, never a `Ready` column.

## CP2. Why the issuer is frozen rather than migrated

Kubernetes supports issuer rotation: `--service-account-issuer` may be given more than once, the
first minting and all of them validating. **Talos cannot express that.** `cluster.apiServer.extraArgs`
is a string map, a list value is rejected (`unexpected type for yaml sequence: v1alpha1.ArgValue`),
and the upstream flag is a repeatable array — so a comma-joined value would be read as a single
issuer containing a comma. What Talos *does* do is let `extraArgs` **replace** the flag it derives,
and that is the whole of ADR-136:

```yaml
cluster:
  apiServer:
    extraArgs:
      service-account-issuer: https://192.168.2.51:6443   # the value it ALREADY has
      api-audiences: https://192.168.2.51:6443
```

Pinned at the value the cluster already issues with, the pin invalidates nothing — and
`cluster_endpoint` stops being token identity. The string keeps naming `.51` for this cluster's
lifetime. That costs nothing here: no OIDC/JWKS consumer, no custom-audience token, and **zero**
legacy `kubernetes.io/service-account-token` Secrets (checked 2026-09-20), so the issuer is an
opaque identifier whose only valuable property was ever stability.

⚠ The corollary is a rule: **the pinned value must never be "tidied" to match the endpoint.** That
sync is the outage above.

## CP3. The order — pin, join, flip

1. **Pin the issuer.** One apiserver restart per control plane; tokens survive because the value is
   unchanged. **Applied on cp-01 2026-09-20 19:08Z and it played out as rehearsed:** the apiserver
   restarted once, a token minted *before* the apply still authenticated afterwards, and `tofu plan`
   went clean. The restart's collateral was the known list and nothing else — FU-258 dropped the
   backend on **10 of 12** agents (one `rollout restart ds/cilium` restored all 12), `kube-scheduler`
   and `kube-controller-manager` on cp-01 crashlooped while the API was down and recovered on their
   own within ~6 min, and three scrape targets followed them down and back. The Argo controller did
   **not** flood this time (FU-260 stayed quiet at ~2 lines/s). Verify live before moving on:
   `kubectl -n kube-system get pod -l component=kube-apiserver -o jsonpath='{.items[*].spec.containers[0].command}' | tr ',' '\n' | grep -E 'service-account-issuer|api-audiences'`
2. **Join `wk-metal-02` and the nx-02 VM, back to back.** Never rest at two etcd members —
   [`ip-plan.md`](ip-plan.md) §VIP: at two the VIP is *less* available than at one.
   A *former worker* keeps its Kubernetes Node, so its `nodes.longhorn.io` object is NOT
   garbage-collected — it lingers `Ready=False ManagerPodMissing` (Longhorn does not schedule on a
   CP). Read it is empty (no disks/replicas/engines), `patch … '{"spec":{"allowScheduling":false}}'`
   (the webhook refuses a schedulable one), then delete it; wk-metal-02's lingered until 2026-09-21.
3. **Flip `cluster_endpoint` to the VIP.** Token-neutral by then — but **not free**: it restarts
   the apiserver on EVERY member, together, and the API is unreachable on all of them for ~2 min
   while they come back (measured 2026-09-21; §CP4 carries the numbers and why the rehearsal
   predicted otherwise). Treat it exactly like steps 1 and 2: declared window, C3 fallout expected.
   Re-render the client configs afterwards (`devbox run kubeconfig` / `talosconfig`
   → `scripts/client-configs.sh`) or the jail and the box keep dialling the old address (§CP8).

**All three steps restart apiservers, and on this fleet that has two known fallouts:** on Cilium 1.19.1
with one control plane the agents lost the `10.96.0.1:443` backend fleet-wide without a re-sync (not seen on
1.20.4 with three — [the spike](spikes/cilium-apiserver-restart-backend-loss.md); still check with
`devbox run maint cilium-check`, and `cp-upgrade` gates on it by itself), and SA tokens die if the issuer moves (C1). (The Argo
controller's configmap hot-loop on a restart is gone since v4.1.4 — FU-260, archived 2026-10-14.) Open a window first:
[`/maintenance-window`](../.claude/skills/maintenance-window/SKILL.md).

## CP4. The rehearsal — what a disposable lab control plane settles

The 2026-09-20 rehearsal was run on a *worker*, where the flag that broke the cluster does not
exist. A one-node throwaway **control plane** answers it completely. On the second hypervisor:

```bash
ssh root@192.168.2.59 'qm create 8199 --name cp-upgrade-lab --memory 4096 --cores 2 --cpu host \
  --ostype l26 --scsihw virtio-scsi-pci --net0 virtio,bridge=vmbr0 --serial0 socket --tags "talos,lab"
qm set 8199 --scsi0 nvme-thin:0,import-from=/var/lib/vz/template/iso/talos-v1.14.1-nocloud-amd64.img,discard=on,ssd=1
qm disk resize 8199 scsi0 20G
qm set 8199 --ide2 nvme-thin:cloudinit --ipconfig0 ip=192.168.2.65/24,gw=192.168.2.1 --boot order=scsi0
qm start 8199'
bash scripts/controlplane-lab-install.sh 192.168.2.65 /tmp/cplab   # isolated creds, never committed
```

Read the thin pool before creating it (`pvesm status` on the hypervisor — the pve pool has filled
four times). A lab address is **borrowed for an hour, not assigned**: it is procedure state, so
nothing about it enters `machines.yaml`, dnsmasq or [`ip-plan.md`](ip-plan.md).
⚠ **The `.65`/`.66` above are the 2026-09-20 run's, and both are production now** (cp-02 and
ci-runner-02). Pick a fresh address every time and clear it per `ip-plan.md` (`git grep` + `nmap -sn`).
The FU-264 run (2026-09-22) used `.69` and the `talos-v1.14.1-nocloud` image, because the v1.13.2
image is gone from nx-02 ([`spikes/talos-ca-rotation.md`](spikes/talos-ca-rotation.md)).
Tear down with `qm stop 8199 && qm destroy 8199 --purge` and the addresses are free again.

The probe: mint a token, move the endpoint, see whether the token still authenticates — with the
**control case first**, so a pass means something. Results, 2026-09-20 (Talos v1.13.2, k8s v1.36.1):

| Phase | Endpoint move | Token minted before the move |
|---|---|---|
| 1 — control, issuer DERIVED | `.65` → lab VIP `.66` | **401** — the production outage, reproduced on a throwaway |
| 2 — pin applied at the current value | none | **authenticated** (403 = authn ok, authz denied) |
| 3 — the real thing, issuer PINNED | `.65` → `.66` | **authenticated** — survived |

Two further readings from phase 3: the apiserver's flags still showed the pinned `.65` issuer
(Talos really does replace, not merge), and the kube-apiserver container's `startedAt` did **not**
move across the flip or a second flip back.

⚠ **That second reading did NOT generalise, and the real cutover disproved it (2026-09-21).** The
lab is a ONE-NODE cluster; the fleet is three. Flipping `cluster_endpoint` to the VIP restarted
**all three apiservers together** — a ~2 minute window in which `.51`, `.65`, `.183` *and* the VIP
all refused connections — followed by the standard §CP3 fallout: `kube-scheduler` and
`cnpg-operator` crashlooped and recovered on their own within minutes, etcd never lost quorum,
Cilium kept the apiserver backend (13/13). **Three control planes did not make the restarts roll**,
so plan the flip as an apiserver restart on every member at once, inside a window, not as the
free action this paragraph originally promised. What the pin *does* guarantee is the part that
mattered: every ServiceAccount token survived, because the issuer did not move (C1/C2).

## CP5. Promoting a running worker to a control plane

`machine_type` is baked at install, so the `controlplane: true` flag is only half of it: the node
must be **reset to maintenance and reinstalled**. Landing the flag on a running worker and applying
would push a control-plane config at a worker instead — which is why the flag and the reinstall
belong in one sitting. The whole sequence runs inside a
[declared window](glossary.md) (`/maintenance-window`); the generic onboarding steps it reuses are
the [`onboard-metal-node`](../.claude/skills/onboard-metal-node/SKILL.md) skill's.

1. **Take it out of the ride pool first**, as its own change (#1814's shape), so nothing new lands
   on the node while you are draining it.
2. **Measure etcd fsync before the join** — etcd's own probe, on the node, through a pod:
   `dd if=/dev/zero of=/tmp/etcdtest bs=2300 count=1000 oflag=dsync`. Under ~10 ms per write is
   what etcd wants. A CP that cannot fsync quickly is a cluster-wide latency problem, and this
   costs three minutes *before* the box is load-bearing (wk-metal-02's X250: 1.60 s ⇒ ~1.6 ms).
3. `kubectl cordon` + `kubectl drain --ignore-daemonsets --delete-emptydir-data`.
4. **Flag the MAC** in `tofu/provisioning/flags.local.tf` (gitignored — never commit a flag, FU-244) and apply that root (its own S3 backend —
   `keepass-env.sh` *and* `tofu-state-env.sh`, per the onboarding skill's step 1).
5. `kubectl delete node <name>` — the join recreates the object; the worker-era one would otherwise
   carry stale labels and taints into its CP life.
6. `talosctl reset --graceful=false --reboot --wipe-mode all` → it PXE-boots into maintenance.
7. `devbox run mgmt-tf -- plan -target='talos_machine_configuration_apply.metal["<name>"]'`, read it,
   then `apply <plan-id>` (an apply carries no flags of its own — FU-248) —
   installs with `machine_type: controlplane`, and `metal.tf` conditions the VIP patch and the
   issuer pin on the same flag, so the new CP gets both at birth.
8. **Unflag** (destroy the matchbox group) so the post-install reboot comes off disk, then
   **watch it take its DHCP lease** before trusting the install: the box is only reachable while
   the router hands it `.183`, and a config that claims its interface can take that away silently
   (§CP6). `dnsmasq/leases/search` on OPNsense is the check that does not need the node.
9. **Post-install, none of which `Ready` gates:** re-apply the zone label
   (`kubernetes_labels.node_zone` — the Node object is new); **do NOT add a control plane to
   `bgp_node_ips`** — since 2026-10-13 the control planes do not peer at all, so VIP ingress never
   lands on one ([`bgp.md`](bgp.md); a CP neighbour would sit `active` forever); and confirm etcd
   membership grew by exactly one.
10. Finish with a **full, unscoped** plan of master applied by its id: a scoped plan does not stamp
    the box's apply-loop baseline, and the plan's own `.meta` is what decides that now.

⚠ **Do not stop here.** Two etcd members is the one state worse than one — go straight on to the
next join.

## CP6. The VIP patch takes the interface — and with it, the address

`wk-metal-02` was reinstalled as a control plane on 2026-09-20, the apply ran clean, and the box
never came back: no ARP on `.183`, no DHCP lease on the router, 7.3 W at the plug. The console (read
by the operator the next morning) showed Talos up and healthy, failing NTP lookups against
**8.8.8.8** — Talos's compiled-in fallback resolver, i.e. *nothing had handed it a DNS server*.

**Cause — the VIP patch, and it was not a fluke.** A VIP has to hang off an interface, so
`local.cp_vip_patch` writes `machine.network.interfaces`. Naming a link there moves it into Talos's
`ConfigMachineConfiguration` layer, and the **default-layer `dhcp4` operator is emitted only for
physical links that no layer configures** (`internal/app/machined/pkg/controllers/network/operator_config.go`:
*"interface is configured explicitly, don't run default dhcp4"*). `dhcp` itself defaults to false.
So the patch quietly withdrew the node's only address source:

| | Address source | Effect of the patch |
|---|---|---|
| cp-01, cp-02 (nocloud VM) | `ConfigPlatform` — the Proxmox datasource | none: the link was *already* configured, so there was no default `dhcp4` operator to lose |
| wk-metal-02 (PXE metal) | the **default** `dhcp4` operator | fatal: `talos.platform=metal` supplies no network config and the disk-boot cmdline carries no `ip=`, so the node has no address at all |

Verifiable without the box, on any live node — `talosctl get operatorspecs` reads `layer: default`
for a metal worker's `dhcp4/enp0s31f6`, while cp-01 lists **only** `vip/eth0`, and
`talosctl get addressspecs` shows cp-01's `.51/24` as `layer: platform` against wk-metal-03's
`.184/24` as `layer: operator`.

**The fix** is one line, and it is what upstream's own VIP example has always carried:
`tofu/talos.tf` now keeps two variants of the patch off one `cp_vip_interface` — the
platform-addressed one for the VMs and `cp_vip_patch_dhcp` (`dhcp: true`) for metal, which
`metal.tf` uses. The VMs deliberately do **not** get `dhcp: true`: their MACs have no dnsmasq
reservation, so a lease would come from the `.100–.245` pool and give `eth0` a second, arbitrary
address.

**The lesson is about the verification, not the YAML.** The patch *was* rehearsed —
`--mode=try` on cp-01, confirmed additive (§CP3's note). That rehearsal was structurally incapable
of catching this: it ran on the one address source the patch cannot disturb. **A config patch that
claims a network interface must be rehearsed on a node whose address comes from the layer it is
about to displace** — for this fleet, that means a metal node, and the cheap version is
`talosctl patch --mode=try --timeout 1m` against a metal *worker*, which reverts itself if the node
goes silent.

Two adjacent findings from the same night, both filed: the BIOS PXE chainload was broken
(`undionly.kpxe` missing on the Matchbox LXC — [FU-261](follow-ups-archive.md), fixed 2026-09-23), which is why three reboots
read as "PXE just doesn't take"; and nothing alerts on a **declared node that is simply absent**
from the cluster — the extreme case of [FU-235](follow-ups.md)'s declared-vs-live diff.

## CP7. When the broken config is the installed one

§CP6's defect left `wk-metal-02` unable to network *from its own install*, and that is a state the
§CP5 recipe cannot re-enter: PXE does not force maintenance mode (Talos reads its config from the
STATE partition) and `talosctl reset` needs the network the node just lost. The way back is to wipe
STATE from the kernel command line — **recipe, caveats and the measured timings in
[`provisioning.md`](provisioning.md) §"Recovering a node whose INSTALLED config is broken"**, which
owns it because it is a node-level procedure, not a control-plane one.

Done on 2026-09-21: wipe 05:47:42Z → maintenance 05:49:20Z → corrected config applied → `Ready` as
a control plane 05:52:09Z, `.183` held at `layer: operator` (the default DHCP operator restored),
etcd 2 members, BGP `established` with 25 routes. cp-02 followed immediately, taking the cluster to
**three control planes and three etcd members**.

⚠ **One thing this episode is NOT evidence of.** The Matchbox PXE assets were pinned at v1.13.2
while `var.talos_version_worker` had moved to v1.13.10, and that drift was fixed mid-recovery — but
it caused none of this. Both kernel versions chainloaded and booted fine; the config on disk was
the whole story. The lockstep fix stands on [FU-246](follow-ups-archive.md)'s own merits, and the first
diagnosis that blamed the kernel was wrong.

## CP8. The kubeconfig does not follow the endpoint (FU-259)

`talos_cluster_kubeconfig` is a **resource, not a data source**: it calls the API once at create
time and keeps what it got. Its arguments (`node`, `endpoint`, `client_configuration`) never
mention `local.cluster_endpoint`, so moving the endpoint changes nothing it tracks — `plan` reads
`No changes` while `tofu output -raw kubeconfig` keeps serving the old `server:` URL. The
talosconfig half has no such problem: `data.talos_client_configuration` is a data source, re-read
every plan, and it listed all three control planes correctly the same day.

Measured on the 2026-09-21 cutover: the flip reached all 13 machine configs and every apiserver,
and the kubeconfig output still read `https://192.168.2.51:6443` — so the jail and the
[management box](management-box.md) kept dialling cp-01 and the VIP bought them nothing. A second
bug hid it for a day (`client-configs.sh` printed success without writing the jail's copy, #1823).

Two guards, both added 2026-09-21:

- **`check "kubeconfig_endpoint_current"`** (`tofu/talos.tf`) compares the captured
  `kubernetes_client_configuration.host` against `local.cluster_endpoint` and **warns on every
  plan** while they differ — the sentinel's plan-on-PR and the box's apply loop both surface it.
- **`scripts/client-configs.sh` refuses to write** a kubeconfig whose `server:` disagrees with the
  `cluster_endpoint` output, on the box and in the jail, rather than reinstating the old address
  on both sides.

A warning rather than a failure, and no `replace_triggered_by`, because **this root cannot plan
the fix unscoped**: the `kubernetes`/`helm` providers are configured from this resource, so a
planned replacement puts their host and certs in `(known after apply)` and the whole plan errors.
Blocking would wedge the apply loop on a condition it has no way to resolve. The recovery is the
scoped pair, then the re-render, then a full apply to restamp the apply-loop baseline:

```bash
devbox run mgmt-tf -- plan -replace=talos_cluster_kubeconfig.this -target=talos_cluster_kubeconfig.this
devbox run mgmt-tf -- apply <plan-id>   # the id that plan printed, after reading it
devbox run kubeconfig
devbox run mgmt-tf -- plan && devbox run mgmt-tf -- apply <plan-id>   # full — stamps applied-rev
```

⚠ A `-target` on this root is the FU-248 landmine — it once replaced three workers. The plan-id
contract is what keeps that honest: the scope lives in the plan file, so the apply cannot be typed
differently from the plan you read. Check the unscoped plan is `No changes` before starting.

**Done 2026-09-21**, in that order and with the plan read first — the scoped plan touched exactly
one resource (`talos_cluster_kubeconfig.this will be replaced, as requested`, `1 to add, 1 to
destroy`) and nothing was dragged in. `tofu/kubeconfig` and the box's copy now read
`https://192.168.2.50:6443`, an authenticated `kubectl get nodes` through it returns 13 `Ready`,
and the full plan afterwards is `No changes`.

## CP9. A control plane that misses the cluster patch is not inert (homelab#1845)

The **cluster-scoped** CP patch (CNI `none`, kube-proxy off, the PodSecurity `runtimeClasses:
[kata, kata-docker]` exemption — matched by class name, so a new kata class joins the list before any pod uses it, the scheduler/controller-manager metric binds) lived inline in the VM config
only. `metal.tf` gave a metal CP the VIP and issuer patches, never this one, so wk-metal-02 ran
Talos's defaults from its 2026-09-21 05:50Z reinstall. Two effects, both fleet-wide:

- **Its apiserver refused every kata+dind ride.** It held the endpoint VIP, so every docker-mode
  fixer dispatch hit it (oracle-fleet#679). Found from a stack issue; the belt it lacked is now
  `PodSecurityEnforceDenied` (`argocd/resources/pod-admission-alerts/`), which fires per instance.
- **As a control plane it applied the default bootstrap manifests:** a `kube-flannel` DaemonSet
  on all 13 nodes beside Cilium. Mostly harmless only by luck: `cni-exclusive` kept Cilium as
  the pod CNI, Cilium's identical per-node /24 routes won, and the VXLAN ports differ (4789 vs
  8472). It still wired two pods that started before Cilium on wk-metal-02 onto a `cni0` bridge
  outside Cilium. Setting `cni: none` later does **not** prune what Talos already applied: the
  objects, `flannel.1`/`cni0` and `/etc/cni/net.d/10-flannel.conflist*` were removed by hand.

Structural fix: `local.cp_common_patches` is the one list both configs consume (#1847, #1848).
Per-apiserver acceptance, reusable for any admission question: `kubectl --server=https://<cp>:6443
apply --dry-run=server -f <pod>` against each control plane, not the VIP.

The flannel half now has a belt: `KubeSystemWorkloadUndeclared` (`argocd/resources/talos-substrate/`,
group `kube-system-declared`) fires on any kube-system DaemonSet/Deployment/StatefulSet outside the
declared set — its fixture replays this day, firing 10 min after 05:50Z.

**Tracked by:** FU-268 — the belt for the next divergence (nothing fired for ~10 h this time);
the per-CP `cluster:` config comparison is still open.

## CP10. Replacing a control plane, and demoting the old one to a worker

First run 2026-12-09: `cp-03` (EliteBook 830 G6) took `wk-metal-02`'s seat (FU-315), and the X250
went back to ride duty under its own name, IP and zone. Join first, leave second — the cluster
passes through FOUR etcd members (quorum 3), never two. The whole sequence is one
[declared window](glossary.md).

1. **Onboard the new box as a control plane** — the onboarding skill's steps 1–6 with
   `controlplane: true` on its `machines.yaml` entry; a fresh install needs no §CP5 reset. Check
   `talosctl etcd members` grew by one and `etcd status` shows every member on the same raft index.
2. **Measure etcd fsync on the new member** (§CP5 step 2's probe, a pod pinned to it). With four
   members a slow disk costs nothing; at three, its fsync is on the commit path whenever it leads.
   Run the same probe on an existing CP back to back — the load is part of the number.
3. **Redeclare the old box** in `machines.yaml`: drop `controlplane`, add the worker tier's flags
   (`ephemeral`, `kata`, …) — the change lands with the reinstall, never on a running CP.
4. Flag its MAC (gitignored `flags.local.tf`), then `kubectl cordon` + `drain`.
5. `talosctl -n <ip> reset --graceful=true --reboot --wipe-mode all` — **graceful** is what makes it
   leave etcd cleanly (≈ 70 s to `members=3`). ⚠ If it held the VIP, the API endpoint is dark until
   another CP claims it (< 1 min on 2026-12-09) — a `kubectl` call in that gap times out; retry.
6. `kubectl delete node <name>` once it is in maintenance mode — the worker join creates a fresh
   object without the control-plane role and taint.
7. `mgmt-tf plan -target='talos_machine_configuration_apply.metal["<name>"]'` reads as an
   **in-place update** (a maintenance node takes it as an install); apply, then **unflag at once**.
8. After `Ready`: a full plan shows the worker's taint + zone label (and the new CP's zone label) —
   apply it; re-add the worker to `bgp_node_ips` and run `opnsense-bgp.yml` on BOTH router nodes;
   `cilium bgp peers` on it must read `established` to both.
9. **Confirm the scrape followed the swap** — etcd, kube-scheduler and kube-controller-manager
   are found by node discovery on the control-plane label
   (`argocd/resources/talos-substrate/scrapeconfig.yaml`, FU-303), so nothing is edited; check
   `up{job=~"kube-etcd|kube-scheduler|kube-controller-manager"}` lists the new CP and not the old
   one. A change to `cluster.etcd` args lands in the etcd spec but Talos does not restart etcd for
   it (and refuses `service etcd restart`) — it takes a reboot per member, one at a time.
10. **Refresh the jail's `talosconfig`** — `devbox run talosconfig`, after the full apply of step 8
    (and after any other change to the control-plane set, §CP5 included): its endpoint list is the
    declared control planes, and the checkout's copy does not follow by itself. The box needs no
    step ([`management-box.md`](management-box.md) §Credentials).
