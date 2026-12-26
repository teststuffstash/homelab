---
id: IF-POD-MANIFEST
use-cases: [UC-1]
schema: pod-manifest.schema.json
---
# The whole pod — every part in one manifest

*Is this everything the ride's pod is?* Each part has its own page, and this one says how they are joined. It is about the pod of a ride the gateway admitted, as [pod.md](pod.md) is.

## Interface — the machine half

| requirement | schema path | exit codes |
|---|---|---|
| [LAUNCH-MANIFEST-WHOLE](#launch-manifest-whole) | `manifest`, `rc`, `lines`, `error` | 2 (a command too long) |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-MANIFEST-WHOLE](#launch-manifest-whole) | the manifest | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/pod_manifest/`, passing locally against `islands/launch/src/launch/pod_manifest.py`; `argv-payload/over-ceiling` and `argv-payload/warn-band` run as a comparison, every difference ruled; nothing published; no case creates a pod) |

## The manifest

### LAUNCH-MANIFEST-WHOLE

The manifest is one `Pod` of `apiVersion: v1`, written as JSON, which `kubectl create -f -` takes as it takes YAML. It has one ordinary container, `agent`, whose image is `HARNESS_IMAGE`, else `AGENT_BASE_IMAGE`, else `registry.teststuff.net/agent-base:latest`, a variable that is empty counting as not set. ⚖ Not taken: an empty variable taken as the image's name, which no pod can start with. ⚖ Not taken: refusing a launch that has no pin, as a missing `pr-open` is refused — the values are the old pod's, which falls back to `latest`. Its `args` are `bash`, `-c` and the command of the ride ([LAUNCH-POD-HARNESS-CMD](pod.md#launch-pod-harness-cmd)) (unverified — no row); it names no `command`, so the image's entry point runs first.

**Every part comes from its page and is not changed on the way.** The name, namespace, labels, account, restart policy and deadline are [LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)'s. The model's and git's variables and the volume `gateway-token` are [LAUNCH-POD-ENV-PULL](pod.md#launch-pod-env-pull)'s and [LAUNCH-POD-CRED](pod.md#launch-pod-cred)'s. Resources, node rules, security fields and the Docker daemon are [pod-place.md](pod-place.md)'s. The other variables, the annotation, the caches, the image volumes, the bundle's volume and the clones are [pod-setup.md](pod-setup.md)'s. A ride with a Docker daemon has the init container `dind` and the volumes `docker-run` and `docker-lib`. A uv cache that is there is the volume `uv-cache`, a stack devbox cache that is served is the volume `stack-cache`, and a bundle in a ConfigMap is the volume `context-bundle`; a bundle in the command, and no bundle, add no volume. `CLAUDE_CODE_ENABLE_TELEMETRY` is in the pod of a ride whose harness is `claude`, and in no other. The size class in the label `ride-size` is the class the resources were chosen by (unverified — no row). Into the command go, as the caller's text, first the bundle's text ([LAUNCH-BUNDLE-RUN](bundle-run.md#launch-bundle-run)), then the clones (unverified — no row).

⚖ **A name that two parts give is an error of the island, not a choice**: a variable, a volume or a mount path that comes twice raises an error that names it, and no manifest is answered (what the launch process then exits with is #5021's). Not taken: the later one wins, as Kubernetes does for variables — which one that is would depend on the order the parts are joined in.

**The command has a longest length.** Linux takes one argument of at most 131072 bytes, its closing zero byte counted, so a command of 131072 bytes or more, counted in UTF-8 and not in characters (unverified — no row; `argv-payload/over-ceiling` holds it), would fail inside a pod that already holds a session. The launcher measures it before the pod's create. At that length it answers no manifest and exit 2, with the line `PREFLIGHT REFUSED: the pod command for <pod> is <n> bytes — at or over the 131072-byte limit of one argument; no pod was created`. At 80 % of it or more, in whole percent rounded down, the launch goes on with the line `⚠ the pod command for <pod> is <n> bytes — <p>% of the 131072-byte limit of one argument`. ⚖ Not taken: the old launcher's wording of the two, which names the kernel's constant and spreads the refusal over several lines. The session of a refused launch is given back like that of every launch that ends without a pod ([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher)).

**World:** `launcher-vars` — the row's cells are its whole condition.

#### What a ride's pod holds

Legend: every row is the ride `agent-homelab-issue-42-r1` with its bundle in a ConfigMap, no uv cache, no stack devbox cache and no image volume, except as `ride` says; `docker` = whether the ride has a Docker daemon. `containers?` = the init containers and then the containers, by name. `volumes?` = the names of the pod's volumes, in any order. `telemetry?` = whether the pod has `CLAUDE_CODE_ENABLE_TELEMETRY`. In every row each mount of `agent` names a volume of the pod, except the device of a sidecar, which is the sidecar's own.

| description | world | ride | docker | containers? | volumes? | telemetry? |
|---|---|---|---|---|---|---|
| a plain claude ride | launcher-vars | harness claude | no | `agent` | `gateway-token`, `context-bundle` | yes |
| an opencode ride with a daemon | launcher-vars | harness opencode | yes | `dind`, `agent` | `gateway-token`, `context-bundle`, `docker-run`, `docker-lib` | no |
| a ride with both caches | launcher-vars | harness goose, uv cache there, stack devbox cache served | no | `agent` | `gateway-token`, `context-bundle`, `uv-cache`, `stack-cache` | no |
| a bundle in the command has no volume | launcher-vars | harness claude, bundle in the command | no | `agent` | `gateway-token` | yes |

#### Which image

Legend: the two variables of the launcher (`—` = not set, `''` = set and empty); `image?` = the image of `agent`.

| description | world | HARNESS_IMAGE | AGENT_BASE_IMAGE | image? |
|---|---|---|---|---|
| the pinned image | launcher-vars | — | `registry.invalid/agent-base:v1` | `registry.invalid/agent-base:v1` |
| an image for one ride wins | launcher-vars | `registry.invalid/trial:1` | `registry.invalid/agent-base:v1` | `registry.invalid/trial:1` |
| an empty one is not set ⚖ | launcher-vars | `''` | `registry.invalid/agent-base:v1` | `registry.invalid/agent-base:v1` |
| no pin at all ⚖ | launcher-vars | — | — | `registry.teststuff.net/agent-base:latest` |

#### How long a command may be

Legend: `bytes` = the command's length in UTF-8; `rc?` = the exit code (0 = the launch goes on); `line?` = the line, whole, for the pod `agent-homelab-issue-42-r1` (`—` = none).

| description | world | bytes | rc? | line? |
|---|---|---|---|---|
| just under 80 % | launcher-vars | 104857 | 0 | — |
| 80 % warns ⚖ | launcher-vars | 104858 | 0 | `⚠ the pod command for agent-homelab-issue-42-r1 is 104858 bytes — 80% of the 131072-byte limit of one argument` |
| the longest that starts | launcher-vars | 131071 | 0 | `⚠ the pod command for agent-homelab-issue-42-r1 is 131071 bytes — 99% of the 131072-byte limit of one argument` |
| one byte more is refused ⚖ | launcher-vars | 131072 | 2 | `PREFLIGHT REFUSED: the pod command for agent-homelab-issue-42-r1 is 131072 bytes — at or over the 131072-byte limit of one argument; no pod was created` |

#### A name given twice

Legend: `twice` = what two parts both give; `answer?` = what the join gives instead of a manifest: the raised error (`error` in the schema).

| description | world | twice | answer? |
|---|---|---|---|
| a variable ⚖ | launcher-vars | the variable `PROJECT` | an error that names `PROJECT` |
| a volume ⚖ | launcher-vars | the volume `context-bundle` | an error that names `context-bundle` |
| a mount path ⚖ | launcher-vars | the path `/work/context` | an error that names `/work/context` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-MANIFEST-WHOLE.md"

</details>
