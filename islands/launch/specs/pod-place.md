---
id: IF-POD-PLACE
use-cases: [UC-1]
schema: pod-place.schema.json
---
# Where a ride's pod runs — its size, its nodes, its Docker daemon

*Which node takes this ride, and what does it get there?* This page is about the pod of a ride the gateway admitted, as [pod.md](pod.md) is. Whether a ride has a Docker daemon is not decided here ([LAUNCH-CARD-FACTS](context.md#launch-card-facts), "Which ride has a Docker daemon").

## Interface — the machine half

| requirement | schema path | exit codes |
|---|---|---|
| [LAUNCH-PLACE-SIZE](#launch-place-size) | `size`, `resources`, `lines` | — |
| [LAUNCH-PLACE-NODES](#launch-place-nodes) | `spec.tolerations`, `spec.affinity`, `spec.hostAliases`, `spec.securityContext`, `spec.terminationGracePeriodSeconds`, `container.securityContext` | — |
| [LAUNCH-PLACE-DOCKER](#launch-place-docker) | `spec.runtimeClassName`, `spec.initContainers`, `spec.volumes`, `container.env`, `container.volumeMounts` | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-PLACE-SIZE](#launch-place-size) | size | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/pod_place/`, passing locally against `islands/launch/src/launch/pod_place.py`; the `ride-size` family runs as a comparison, every difference ruled; nothing published) |
| [LAUNCH-PLACE-NODES](#launch-place-nodes) | nodes | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/pod_place/`, passing locally against `islands/launch/src/launch/pod_place.py`; the `opencode-hostaliases` family runs as a comparison, every difference ruled; nothing published) |
| [LAUNCH-PLACE-DOCKER](#launch-place-docker) | Docker | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/pod_place/`, passing locally against `islands/launch/src/launch/pod_place.py`; the `guest-kmsg` family runs as a comparison, every difference ruled; nothing published; no case starts a daemon) |

## Size

### LAUNCH-PLACE-SIZE

A ride has one of two size classes, `standard` and `large`. The class is `--size` when the flag is passed, else the claim's `fixer.rideSize`, else `standard`; a claim that could not be read declares none (unverified — no row), and an empty value counts as not declared. Any other text in the claim is `standard`, with the line `WARN: unknown ride size class '<text>' (fixer.rideSize / --size) — using standard`. ⚖ Not taken: a refusal — a typing error in a claim would then stop every ride of the repo.

The class and the daemon decide what the agent container and, on a Docker ride, the `dind` container ask for. **A container's memory request is its memory limit**, in every class: a node whose containers together may use more than it has kills processes of rides that did nothing wrong (it happened, 2026-07-27). CPU may go over its request. The amounts, as CPU request / CPU limit / memory: a `standard` agent asks for 500m / 6 / 4Gi, and beside a daemon for 500m / 2 / 2Gi, with `dind` at 500m / 2 / 2560Mi; a `large` agent asks for 2 / 8 / 10Gi with or without a daemon, and its `dind` for 1 / 6 / 6Gi. ⚖ The amounts. They are the old launcher's `ride_size_envelope` (`agents/agent-session.sh`, block `REPLAY:ride-size`) carried over unchanged, not derived anew; its comment above the function is the source. `standard` was sized to fit the 8G laptop nodes (dind 2560Mi + agent 2Gi + 512Mi runtime overhead = 5120Mi against about 6.3Gi allocatable), which is why beside a daemon the standard agent drops from 4Gi to 2Gi; `large` (about 16.5Gi) fits only the ride tier (nx-01), so its agent keeps 10Gi and nothing shrinks. Not taken: one agent size whatever the daemon — it would not fit the laptops beside dind. The launcher prints one line, `→ ride size class: <class> (agent <CPU limit> CPU, <memory>)`, and on a Docker ride `→ ride size class: <class> (agent <CPU limit> CPU, <memory>; dind <CPU limit> CPU, <memory>)`, after a `WARN` line when there is one. ⚖ Not taken: the old launcher's wording, which prints the limits as YAML.

**A container's own memory.** The claim's `fixer.rideMemory` may give the agent container (`agent`) and, on a Docker ride, the `dind` container (`dind`) a memory of its own, `<n>Mi` or `<n>Gi` with `n` from 1 and no leading zero; that memory replaces the class's for that container, request and limit alike, and the CPU stays the class's. A `dind` value on a ride without a daemon is not used. A value of any other shape is not used, with the line `WARN: fixer.rideMemory.<container> is not <n>Mi or <n>Gi — using the class's`, printed after the class's `WARN` line and before the size line (both lines on one ride: unverified — no row); the size line names the memory used. ⚖ A value of another shape falls back to the class's memory. Not taken: a refusal — as with an unknown class, a typing error in a claim would then stop every ride of the repo; the claim's schema already refuses such a value at the API, so this is the second check. On a Docker ride that uses either value the runtime class is `kata-docker` ([LAUNCH-PLACE-DOCKER](#launch-place-docker)); an `agent` value alone does so too (unverified — no row). ⚖ The two amounts are the stack's, and they bring the larger overhead with them. Not taken: a third size class — the class bundles CPU, memory and a node pin, and a repo that runs out of the daemon's memory needs none of the rest (homelab#5739); and the larger overhead for every Docker ride, which would push the standard envelope past the 8G laptops.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### A ride's class and what it asks for

Legend: `--size` = the flag's value (`—` = not passed); `rideSize` = the claim's `fixer.rideSize` (`—` = not declared, `''` = declared and empty); `rideMemory` = the claim's `fixer.rideMemory`, as `<container>=<value>` joined by `, ` (`—` = not declared); `docker` = whether the ride has a Docker daemon. `class?` = the class. `agent?` and `dind?` = the container's CPU request, CPU limit and memory, as `<request> / <limit> / <memory>` (`—` = the pod has no such container). `lines?` = the lines printed, whole, in order, joined by ` + `.

| description | world | --size | rideSize | rideMemory | docker | class? | agent? | dind? | lines? |
|---|---|---|---|---|---|---|---|---|---|
| no class named ⚖ | launcher-vars | — | — | — | no | standard | 500m / 6 / 4Gi | — | `→ ride size class: standard (agent 6 CPU, 4Gi)` |
| no class named, with a daemon ⚖ | launcher-vars | — | — | — | yes | standard | 500m / 2 / 2Gi | 500m / 2 / 2560Mi | `→ ride size class: standard (agent 2 CPU, 2Gi; dind 2 CPU, 2560Mi)` |
| a large ride ⚖ | launcher-vars | — | large | — | no | large | 2 / 8 / 10Gi | — | `→ ride size class: large (agent 8 CPU, 10Gi)` |
| a large ride with a daemon ⚖ | launcher-vars | — | large | — | yes | large | 2 / 8 / 10Gi | 1 / 6 / 6Gi | `→ ride size class: large (agent 8 CPU, 10Gi; dind 6 CPU, 6Gi)` |
| the flag wins over the claim | launcher-vars | standard | large | — | no | standard | 500m / 6 / 4Gi | — | `→ ride size class: standard (agent 6 CPU, 4Gi)` |
| a class nobody knows ⚖ | launcher-vars | — | xl | — | no | standard | 500m / 6 / 4Gi | — | `WARN: unknown ride size class 'xl' (fixer.rideSize / --size) — using standard` + `→ ride size class: standard (agent 6 CPU, 4Gi)` |
| an empty class is none | launcher-vars | — | `''` | — | no | standard | 500m / 6 / 4Gi | — | `→ ride size class: standard (agent 6 CPU, 4Gi)` |
| a class in another letter case is unknown | launcher-vars | — | Large | — | no | standard | 500m / 6 / 4Gi | — | `WARN: unknown ride size class 'Large' (fixer.rideSize / --size) — using standard` + `→ ride size class: standard (agent 6 CPU, 4Gi)` |
| a container's own memory, with a daemon ⚖ | launcher-vars | — | — | agent=1Gi, dind=3Gi | yes | standard | 500m / 2 / 1Gi | 500m / 2 / 3Gi | `→ ride size class: standard (agent 2 CPU, 1Gi; dind 2 CPU, 3Gi)` |
| only the daemon's memory of its own | launcher-vars | — | — | dind=3584Mi | yes | standard | 500m / 2 / 2Gi | 500m / 2 / 3584Mi | `→ ride size class: standard (agent 2 CPU, 2Gi; dind 2 CPU, 3584Mi)` |
| the agent's own memory without a daemon | launcher-vars | — | — | agent=3Gi, dind=3Gi | no | standard | 500m / 6 / 3Gi | — | `→ ride size class: standard (agent 6 CPU, 3Gi)` |
| a memory of another shape is not used ⚖ | launcher-vars | — | — | agent=3G | yes | standard | 500m / 2 / 2Gi | 500m / 2 / 2560Mi | `WARN: fixer.rideMemory.agent is not <n>Mi or <n>Gi — using the class's` + `→ ride size class: standard (agent 2 CPU, 2Gi; dind 2 CPU, 2560Mi)` |
| a large ride keeps its CPU under its own memory | launcher-vars | — | large | agent=2Gi | yes | large | 2 / 8 / 2Gi | 1 / 6 / 6Gi | `→ ride size class: large (agent 8 CPU, 2Gi; dind 6 CPU, 6Gi)` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PLACE-SIZE.md"

</details>

## Nodes

### LAUNCH-PLACE-NODES

**Every ride tolerates the ride nodes' taint**, `homelab.io/ephemeral=true:NoSchedule` (operator `Equal`), whatever its harness, class or runtime (unverified — no row: the legend states it).

**Three things in the pod's affinity narrow the nodes, and a ride that has more than one needs each of them.** On a Docker ride the runtime class narrows them too ([LAUNCH-PLACE-DOCKER](#launch-place-docker)). The opencode binary needs AVX2, so a ride whose harness is `opencode` requires `homelab.io/cpu-avx2` in `true`. A `large` ride requires `kubernetes.io/hostname` in the names of `AGENT_LARGE_RIDE_NODES`, separated by white space, and `nx-01` when that is not set or holds no name (of white space alone: unverified — no row). ⚖ Not taken: an empty list lifting the pin — a launcher that empties the list to lift the pin still gets nx-01, as an empty address is given as it is below. ⚖ A large ride is pinned by name. Not taken: the ride nodes' shared label, which nodes with too little memory and a storage node carry too. Every ride keeps off the avoided nodes, as the next paragraph says. The expressions a ride has stand in one node selector term, in the order AVX2, the large nodes, the avoided nodes, which means "and"; two terms would mean "or". A ride with none of the three has no affinity.

**No ride runs on a node the launcher is told to avoid.** Every ride, whatever its harness or class, requires `kubernetes.io/hostname` not in (operator `NotIn`) the names of `AGENT_RIDE_AVOID_NODES`, separated by white space, and not in `wk-04` when that variable is not set. A list that is set and holds no name lifts the rule: the ride has no such expression (of white space alone: unverified — no row).

⚖ The default names one node, `wk-04`. It has no taint, so a ride with no daemon and no pin may land there, and its disk is a volume on nx-02's VM disk, which stood at 64 % of its rated endurance on 2027-01-01 (homelab#5756). Not taken: pinning every ride to the ride nodes by name, as a large ride is — a ride would then wait whenever nx-01 is down, where today it runs on another node; and a preference in place of a requirement, which the scheduler may overrule.

⚖ An empty list lifts the rule, where an empty list of large nodes is the default. Not taken: the default for an empty list — a large ride must have a pin, and this rule must have an end: the list is emptied, or the default is taken off this page, once that disk is replaced.

⚖ The rule holds for a large ride too, and the two lists are not reconciled: a node named in both takes no ride, and a large ride whose every node is avoided is not scheduled. Not taken: leaving the rule off a ride that is pinned — a list of large nodes that names an avoided node would then bring the writes back.

**Some names are pointed at the pod itself.** Where the claim's `fixer.egress.enforce` is `true`, a call to a host that is not allowed hangs until it times out, and some tools make such calls with no switch to stop them. For those the pod's `hostAliases` map the names to `127.0.0.1`, where the call fails at once. Up to three entries stand in this order: for harness `opencode`, `models.dev` and `models.opencode.ai`; for a claim whose `fixer.egress.profile` is not `node`, `registry.npmjs.org`; for every such ride, `prometheus-community.github.io` and `kyverno.github.io`. A claim that declares no profile is not `node`. A ride whose egress is not enforced, or whose claim could not be read, has no `hostAliases`.

**The pod runs as nobody special.** The pod's `fsGroup` is 1000 and its `terminationGracePeriodSeconds` 5. The agent container runs as user and group 1000 with `runAsNonRoot`, no privilege escalation, every capability dropped and the seccomp profile `RuntimeDefault`, on every ride, a Docker ride too (unverified — no row: these fields do not vary).

**World:** `launcher-vars` — the row's cells are its whole condition.

#### Which nodes, and which names stay home

Legend: `harness` = the dispatch's; `class` = the ride's size class; `large_nodes` = `AGENT_LARGE_RIDE_NODES` (`—` = not set, `''` = set and empty); `avoid_nodes` = `AGENT_RIDE_AVOID_NODES` (`—` = not set, `''` = set and empty); `enforce` and `profile` = the claim's `fixer.egress` fields (`—` = not declared). `affinity?` = the expressions of the one term, in order, joined by ` and `, an expression that requires a label's value to be among the names as `<label>` in `<names>` and one that requires it to be none of them as `<label>` not in `<names>`, `<names>` being the names in the order the variable holds them, each in code marks, joined by `, ` (`none` = the pod has no affinity). `aliases?` = the entries, in order, each as its names, joined by `; `, every one for `127.0.0.1` (`none` = the pod has no `hostAliases`). In every row the pod has the toleration.

| description | world | harness | class | large_nodes | avoid_nodes | enforce | profile | affinity? | aliases? |
|---|---|---|---|---|---|---|---|---|---|
| a claude ride has no node rule ⚖ | launcher-vars | claude | standard | — | `''` | — | — | none | none |
| opencode needs AVX2 | launcher-vars | opencode | standard | — | `''` | false | — | `homelab.io/cpu-avx2` in `true` | none |
| a large ride is pinned by name ⚖ | launcher-vars | claude | large | — | `''` | — | — | `kubernetes.io/hostname` in `nx-01` | none |
| a large opencode ride needs both | launcher-vars | opencode | large | — | `''` | — | — | `homelab.io/cpu-avx2` in `true` and `kubernetes.io/hostname` in `nx-01` | none |
| the list of large nodes is a variable | launcher-vars | goose | large | `nx-01 nx-03` | `''` | — | — | `kubernetes.io/hostname` in `nx-01`, `nx-03` | none |
| an empty list is the default ⚖ | launcher-vars | goose | large | `''` | `''` | — | — | `kubernetes.io/hostname` in `nx-01` | none |
| enforced opencode with no profile | launcher-vars | opencode | standard | — | `''` | true | — | `homelab.io/cpu-avx2` in `true` | `models.dev`, `models.opencode.ai`; `registry.npmjs.org`; `prometheus-community.github.io`, `kyverno.github.io` |
| enforced opencode on the node profile | launcher-vars | opencode | standard | — | `''` | true | node | `homelab.io/cpu-avx2` in `true` | `models.dev`, `models.opencode.ai`; `prometheus-community.github.io`, `kyverno.github.io` |
| enforced claude on the python profile | launcher-vars | claude | standard | — | `''` | true | python | none | `registry.npmjs.org`; `prometheus-community.github.io`, `kyverno.github.io` |
| a ride keeps off the avoided node ⚖ | launcher-vars | claude | standard | — | — | — | — | `kubernetes.io/hostname` not in `wk-04` | none |
| an opencode ride keeps off it too | launcher-vars | opencode | standard | — | — | false | — | `homelab.io/cpu-avx2` in `true` and `kubernetes.io/hostname` not in `wk-04` | none |
| a large ride is pinned and keeps off it ⚖ | launcher-vars | claude | large | — | — | — | — | `kubernetes.io/hostname` in `nx-01` and `kubernetes.io/hostname` not in `wk-04` | none |
| a large opencode ride has all three | launcher-vars | opencode | large | — | — | — | — | `homelab.io/cpu-avx2` in `true` and `kubernetes.io/hostname` in `nx-01` and `kubernetes.io/hostname` not in `wk-04` | none |
| the list of avoided nodes is a variable | launcher-vars | claude | standard | — | `wk-02 wk-01` | — | — | `kubernetes.io/hostname` not in `wk-02`, `wk-01` | none |
| a node in both lists stays in both ⚖ | launcher-vars | goose | large | `wk-04 nx-03` | — | — | — | `kubernetes.io/hostname` in `wk-04`, `nx-03` and `kubernetes.io/hostname` not in `wk-04` | none |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PLACE-NODES.md"

</details>

## Docker

### LAUNCH-PLACE-DOCKER

A ride with a Docker daemon runs in a small virtual machine (`runtimeClassName: kata`, or `kata-docker` when its claim gives a container its own memory — [LAUNCH-PLACE-SIZE](#launch-place-size)), and its daemon runs beside the agent in the container `dind`. A value that is not `<n>Mi` or `<n>Gi` gives no container a memory of its own, and the ride keeps `kata`. ⚖ `kata-docker` reserves 2304Mi beside the containers where `kata` reserves 512Mi: the virtual machine gets kata's base memory (2048Mi) on top of the containers' limits, and a machine that touches all of it outgrows a 512Mi reserve, so the node kills it (homelab#5739). Not taken: changing `kata` — its reserve is what lets a standard Docker ride fit an 8G laptop. The two classes and their reserves are platform objects (`tofu/kata.tf`, `argocd/resources/agentstack/runtimeclass-kata-docker.yaml`); only the name is this page's. A ride without one has none of what this section describes.

**The sidecar.** `dind` is an init container that restarts always, so the kubelet starts it before the agent and keeps it running. It is privileged, which is root in the virtual machine and not on the node. Its image is `AGENT_DIND_IMAGE`, or `ghcr.io/k3d-io/k3d:5-dind` when that is not set or is empty (empty: unverified — no row). Two volumes serve it: `docker-run`, an `emptyDir` in memory (`medium: Memory`) that it mounts at `/run` and the agent at `/docker-run`, and `docker-lib`, an ephemeral claim of 20Gi on `longhorn-scratch`, `ReadWriteOnce` and in `Block` mode, which it gets as the device `/dev/docker-scratch` (the medium, the size, class and modes: unverified — no row). ⚖ The daemon's data is on a block volume. Not taken: a directory of the node — the virtual machine sees that over a shared file system on which the daemon's `overlay2` does not work.

⚖ `docker-run` is in memory, so the daemon's socket is a file of the virtual machine itself. Not taken: an `emptyDir` on the node's disk — since the node's runtime moved to kata 4 the agent sees the files of such a volume and cannot connect to a socket on it (#5611); and a TCP address on the pod's loopback, which takes the socket away from the group that guards it.

**Before the daemon starts**, the sidecar, in this order: raises the inotify limits (524288 watches, 512 instances); makes `/dev/kmsg` when it is not there; mounts the device at `/var/lib/docker`, making an ext4 file system on it when it does not mount, and ends the container with `FATAL: scratch block volume mount failed` when it still does not; writes `/etc/docker/daemon.json` (MTU 1350, storage driver `overlay2`, the Docker Hub mirror as registry mirror, and all three mirrors as insecure registries); writes `/run/buildkitd.toml`, the file the agent reads as `/docker-run/buildkitd.toml` ⚖ (not taken: the old launcher's `/docker-run/buildkitd.toml`, a path the sidecar does not mount), which names the mirror of each of `docker.io`, `ghcr.io` and `mcr.microsoft.com` and lets each mirror be plain HTTP; and starts the kernel log reader. Then the daemon runs on `unix:///run/docker.sock` for group 1000. No row holds these steps (unverified). With an empty mirror address the two files hold an empty address, as today (unverified — no row).

**The kernel log reader.** The virtual machine's kernel log reaches no other place, so the sidecar copies `/dev/kmsg` to its own output, each record after `guest-kmsg: `, and to `/run/guest-kmsg.log`, which the agent reads as `/docker-run/guest-kmsg.log` when a gate is red. A record is copied once: a line that starts with a space continues the record before it and is left out, and a record whose sequence number is not above the last one copied is left out, because a reader that opens the log again gets it from its start.

> **External:** MUST — [Linux v6.18 · `Documentation/ABI/testing/dev-kmsg` § Description, the paragraph "The output format consists of a prefix …"](https://github.com/torvalds/linux/blob/v6.18/Documentation/ABI/testing/dev-kmsg): a record is "a prefix carrying the syslog prefix including priority and facility, the 64 bit message sequence number and the monotonic timestamp in microseconds, and a flag field", the fields "separated by a ','", and the text "starts directly after the ';'".

**What the agent gets** is six variables: `DOCKER_HOST` = `unix:///docker-run/docker.sock`, `BUILDKITD_TOML` = `/docker-run/buildkitd.toml` (both unverified — no row), and four addresses. Each address has its launcher variable, and when that is not set the address is the default: `NIX_CACHE_URL` is `AGENT_NIX_CACHE_URL` or `http://192.168.40.23`, `REGISTRY_MIRROR_DOCKER_IO` is `AGENT_MIRROR_DOCKER_IO` or `http://192.168.40.20`, `REGISTRY_MIRROR_GHCR` is `AGENT_MIRROR_GHCR` or `http://192.168.40.21`, `REGISTRY_MIRROR_MCR` is `AGENT_MIRROR_MCR` or `http://192.168.40.31`. ⚖ An address is the launcher variable's value whenever that is set, an empty value too. Not taken: the default for an empty value — the environment card prints the same addresses by the same rule ([LAUNCH-CARD-FACTS](context.md#launch-card-facts)), and a card and a pod that disagree send the worker to the wrong place.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### What a Docker ride adds

Legend: `docker` = whether the ride has a Docker daemon; `rideMemory` = the claim's `fixer.rideMemory`, as in LAUNCH-PLACE-SIZE (`—` = not declared); `variables` = the launcher variables that are set (`—` = none). `runtime?` = `spec.runtimeClassName`; `image?` = the image of the init container `dind`; `volumes?` = the volumes this section adds; `addresses?` = the agent's four address variables, in the order `NIX_CACHE_URL`, `REGISTRY_MIRROR_DOCKER_IO`, `REGISTRY_MIRROR_GHCR`, `REGISTRY_MIRROR_MCR`, joined by `, ` (`''` = given, and empty). `—` = the pod has none.

| description | world | docker | rideMemory | variables | runtime? | image? | volumes? | addresses? |
|---|---|---|---|---|---|---|---|---|
| no daemon, nothing added | launcher-vars | no | — | — | — | — | — | — |
| a daemon with every default | launcher-vars | yes | — | — | kata | `ghcr.io/k3d-io/k3d:5-dind` | `docker-run`, `docker-lib` | `http://192.168.40.23`, `http://192.168.40.20`, `http://192.168.40.21`, `http://192.168.40.31` |
| every address is a variable | launcher-vars | yes | — | `AGENT_NIX_CACHE_URL=http://nix.invalid`, `AGENT_MIRROR_DOCKER_IO=http://hub.invalid`, `AGENT_MIRROR_GHCR=http://ghcr.invalid`, `AGENT_MIRROR_MCR=http://mcr.invalid`, `AGENT_DIND_IMAGE=registry.invalid/dind:1` | kata | `registry.invalid/dind:1` | `docker-run`, `docker-lib` | `http://nix.invalid`, `http://hub.invalid`, `http://ghcr.invalid`, `http://mcr.invalid` |
| an empty address is given as it is ⚖ | launcher-vars | yes | — | `AGENT_NIX_CACHE_URL=''` | kata | `ghcr.io/k3d-io/k3d:5-dind` | `docker-run`, `docker-lib` | `''`, `http://192.168.40.20`, `http://192.168.40.21`, `http://192.168.40.31` |
| a daemon whose container has its own memory ⚖ | launcher-vars | yes | dind=3Gi | — | kata-docker | `ghcr.io/k3d-io/k3d:5-dind` | `docker-run`, `docker-lib` | `http://192.168.40.23`, `http://192.168.40.20`, `http://192.168.40.21`, `http://192.168.40.31` |
| a memory of another shape keeps kata | launcher-vars | yes | dind=3G | — | kata | `ghcr.io/k3d-io/k3d:5-dind` | `docker-run`, `docker-lib` | `http://192.168.40.23`, `http://192.168.40.20`, `http://192.168.40.21`, `http://192.168.40.31` |

#### What the kernel log reader copies

Legend: `log` = the lines read, in order, joined by ` ⏎ ` (a leading space is part of a line). `copied?` = the records written to the file, in order, joined the same way; the sidecar's output holds the same records, each after `guest-kmsg: `. A record's line is `<priority and facility>,<sequence number>,<time>,<flags>;<text>`: the sequence number is its second field.

| description | world | log | copied? |
|---|---|---|---|
| a record is copied, its continuation is not | launcher-vars | `6,10,100,-;EXT4-fs (vdb): mounted filesystem ⏎  SUBSYSTEM=block ⏎ 3,11,200,-;overlayfs: failed to resolve lowerdir` | `6,10,100,-;EXT4-fs (vdb): mounted filesystem ⏎ 3,11,200,-;overlayfs: failed to resolve lowerdir` |
| a log read again from its start is not copied twice | launcher-vars | `6,10,100,-;EXT4-fs (vdb): mounted filesystem ⏎ 3,11,200,-;overlayfs: failed to resolve lowerdir ⏎ 6,10,100,-;EXT4-fs (vdb): mounted filesystem ⏎ 3,11,200,-;overlayfs: failed to resolve lowerdir ⏎ 4,12,300,-;I/O error, dev vdb` | `6,10,100,-;EXT4-fs (vdb): mounted filesystem ⏎ 3,11,200,-;overlayfs: failed to resolve lowerdir ⏎ 4,12,300,-;I/O error, dev vdb` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-PLACE-DOCKER.md"

</details>
