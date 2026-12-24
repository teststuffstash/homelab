---
id: IF-BUNDLE-RUN
use-cases: [UC-1]
schema: bundle-run.schema.json
---
# The bundle's ConfigMap — made, given to the pod, removed

*Who made this ConfigMap, and who takes it away?* What the bundle holds and how it arrives is [context.md](context.md)'s ([LAUNCH-BUNDLE-DELIVERY](context.md#launch-bundle-delivery)); this page is about the calls.

## Interface — the machine half

| requirement | schema path | exit codes |
|---|---|---|
| [LAUNCH-BUNDLE-RUN](#launch-bundle-run) | `configmap`, `mode`, `command_text`, `lines` | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-BUNDLE-RUN](#launch-bundle-run) | the calls | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/bundle_run/`, passing locally against `islands/launch/src/launch/bundle_run.py` over an injected `kubectl`; the `context-prefetch/fix-round-cm-*` fixtures run as a comparison, every difference ruled; nothing published; no case reaches a cluster) |

## The calls

### LAUNCH-BUNDLE-RUN

**The create.** The bundle is one ConfigMap, `<pod>-context` in the pod's namespace, whose `data` has one key for each file of the bundle, the file's text as its value. The launcher sends `kubectl -n <namespace> create -f -` with it on standard input. When that succeeds the bundle is delivered as a ConfigMap.

**A ConfigMap of that name may be there already**, left by an earlier attempt at the same ride. Only when the create's error text holds `AlreadyExists` does the launcher look further, with at most two reads: the pod of the ride's name (`kubectl -n <namespace> get pod <pod> --ignore-not-found -o jsonpath={.status.phase}`), and, when there is no such pod or its phase is `Succeeded` or `Failed`, the ConfigMap's owner and age (`kubectl -n <namespace> get configmap <pod>-context --ignore-not-found -o json`: the name of its first owner of kind `Pod`, and its `creationTimestamp`). The ConfigMap is **stale** when its owner is the ride's pod, or when it has no owner of kind `Pod` and is 900 seconds old or older. A stale one is deleted (`kubectl -n <namespace> delete configmap <pod>-context --ignore-not-found`) and the create is sent once more. In every other case nothing is deleted: a pod in any other phase may have it mounted, a young one without an owner may be another launcher's that is about to create its pod, and a read that fails says nothing, nor does one that finds no ConfigMap any more (the last: unverified — no row). ⚖ A read that fails keeps the ConfigMap and falls back to the command. Not taken: treating the failed read as stale and recreating it (compare [pod.md](pod.md)'s "A read that fails counts as a pod that exists"). The second create is sent whatever the delete answered (a delete that fails: unverified — no row). ⚖ The bound is 900 seconds: a launcher creates its pod soon after its bundle — the gates between the two took 76 seconds at most over 3 698 rides (30 days to 2026-12-21, homelab#4712) — so a bundle that old and without an owner is nobody's. Not taken: a bound nearer to those 76 seconds, which one slow launch would cross and lose its bundle; the price of 900 is that a retry inside it carries its bundle in the command.

**The fallback.** When the last create failed, the bundle travels in the pod's command: `index.txt`, its lines rewritten as LAUNCH-BUNDLE-DELIVERY says, and `issue.md`. The text for the command is `mkdir -p /work/context; ` and then for each of the two `printf '%s' '<the file in base64, on one line>' | base64 -d > /work/context/<file>; `. ⚖ A bundle that is a ConfigMap gives the command no text. Not taken: the old launcher's `mkdir -p /work/context` there too — the mount makes the directory.

**The lines**, one for each thing that happened: `→ context pre-fetch: ConfigMap <name> already exists (same-key pod <pod> <phase, or absent>, <why>) — a stale bundle; deleting it and recreating once`, in which `<why>` is `bundle owned by it` or `bundle has no Pod owner, created <creationTimestamp>, older than 900s`; `→ context pre-fetch: bundle written to ConfigMap <name> in ns <namespace> (off argv)`; `→ context pre-fetch: ConfigMap creation failed — falling back to argv delivery: <the first line of the last create's error>`.

**The pod takes it over.** After the pod's create, when the bundle was delivered as a ConfigMap, the launcher reads the pod's uid (`kubectl -n <namespace> get pod <pod> -o jsonpath={.metadata.uid}`; an answer with no text is a read that fails, unverified — no row) and makes the pod the ConfigMap's one owner (`kubectl -n <namespace> patch configmap <pod>-context --type=merge`, with an `ownerReferences` entry of kind `Pod`, `blockOwnerDeletion` false), so the cluster removes the bundle with the pod. When either call fails the ride goes on, with the line `→ context pre-fetch: ownerReference patch failed — <name> stays until a later launch of the same key finds it stale`. After a fallback (the bundle is in the command) neither call is made: a ConfigMap of that name may be another launcher's. ⚖ Not taken: the old launcher's silence about a uid it could not read, which leaves the same ConfigMap behind; and the end of its line, `falls back to the launcher's own cleanup` — once the pod exists, no launcher removes the ConfigMap.

**A launch that ends without a pod removes its own ConfigMap**, with the same delete, once. It removes nothing when it made none (a fallback leaves the ConfigMap it met), when its pod was created, or when the create gate answered that the bundle stays ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity), "What becomes of the context bundle"). ⚖ A delete that fails prints nothing and changes no exit code (unverified — no row). Not taken: a line for it — the ConfigMap has no owner, so the next launch of the same key finds it stale after 900 seconds.

**World:** `launcher-vars` — the row's cells are its whole condition; the answers of `kubectl` and the clock are the row's own inputs.

#### What the create meets

Legend: every row is the ride `agent-homelab-issue-42-r1` in namespace `homelab`; its ConfigMap is `agent-homelab-issue-42-r1-context`. `create` = what the first create answers: `ok`, `exists` (the error's first line is `Error from server (AlreadyExists): configmaps "agent-homelab-issue-42-r1-context" already exists`) or `forbidden` (the error's first line is `Error from server (Forbidden): configmaps is forbidden`). `pod` = what the pod read answers: a phase, `none` (exit 0, no text) or `fails`. `bundle` = what the read of the ConfigMap answers: its owner of kind `Pod` (`no owner` = none) and its age in seconds on the injected clock, or `fails`. `second create` = in the same words as `create`. `—` = the row makes no such call. `calls?` = the calls sent, in order. `mode?` = how the bundle arrives: `ConfigMap` or `command`, which `delivery.mode` of `context.schema.json` calls `configmap` and `argv-fallback`. `last?` = the last line printed: `written` (the bundle was written to the ConfigMap), or `fallback: exists` / `fallback: forbidden` (the creation failed, with the first line of that error). `stale?` = the `<why>` of the stale line, in which `<t>` stands for the ConfigMap's `creationTimestamp` (`—` = no such line).

| description | world | create | pod | bundle | second create | calls? | mode? | stale? | last? |
|---|---|---|---|---|---|---|---|---|---|
| a fresh name | launcher-vars | ok | — | — | — | create | ConfigMap | — | written |
| a refused create is not looked into | launcher-vars | forbidden | — | — | — | create | command | — | fallback: forbidden |
| a failed ride's leftover goes | launcher-vars | exists | Failed | `agent-homelab-issue-42-r1`, 60 | ok | create, get pod, get configmap, delete configmap, create | ConfigMap | `bundle owned by it` | written |
| its pod is gone and it still names it | launcher-vars | exists | none | `agent-homelab-issue-42-r1`, 60 | ok | create, get pod, get configmap, delete configmap, create | ConfigMap | `bundle owned by it` | written |
| a bundle without an owner is stale at 900 seconds ⚖ | launcher-vars | exists | none | no owner, 900 | ok | create, get pod, get configmap, delete configmap, create | ConfigMap | `bundle has no Pod owner, created <t>, older than 900s` | written |
| at 899 seconds it may be another launcher's | launcher-vars | exists | none | no owner, 899 | — | create, get pod, get configmap | command | — | fallback: exists |
| another pod's bundle is left alone | launcher-vars | exists | none | `agent-homelab-120000`, 5000 | — | create, get pod, get configmap | command | — | fallback: exists |
| a live pod's bundle is left alone | launcher-vars | exists | Running | — | — | create, get pod | command | — | fallback: exists |
| an unreadable pod decides nothing ⚖ | launcher-vars | exists | fails | — | — | create, get pod | command | — | fallback: exists |
| an unreadable bundle decides nothing ⚖ | launcher-vars | exists | Succeeded | fails | — | create, get pod, get configmap | command | — | fallback: exists |
| the create is sent twice at most | launcher-vars | exists | Failed | `agent-homelab-issue-42-r1`, 60 | exists | create, get pod, get configmap, delete configmap, create | command | `bundle owned by it` | fallback: exists |

#### What the command writes

Legend: the bundle's files are `index.txt`, the lines `index.txt  OK`, `issue.md  OK` and `pr.md  OK`; `issue.md`, the line `# Issue #42`; and `pr.md`, the line `# PR #43`. Each line ends with a line break. `mode` = how the bundle arrives; `text?` = the text for the command, whole (`—` = none).

| description | world | mode | text? |
|---|---|---|---|
| a mounted bundle writes nothing ⚖ | launcher-vars | ConfigMap | — |
| a bundle in the command writes two files, and its index says what is missing | launcher-vars | command | `mkdir -p /work/context; printf '%s' 'aW5kZXgudHh0ICBPSwppc3N1ZS5tZCAgT0sKcHIubWQgIE1JU1NJTkcgIGFyZ3YgZmFsbGJhY2sgKENvbmZpZ01hcCBjcmVhdGUgcmVmdXNlZCkK' \| base64 -d > /work/context/index.txt; printf '%s' 'IyBJc3N1ZSAjNDIK' \| base64 -d > /work/context/issue.md; ` |

#### What becomes of the ConfigMap

Legend: `mode` = how the bundle arrived; `pod` = how the launch went on: `created`, `never tried` (it ended before the pod's create), or the create gate's answer for the bundle, `stays` or `removed`. `uid read` and `patch` = what those calls answer (`—` = not made). `calls?` = the calls sent, in order (`none` = no call). `line?` = `patch failed` for the line of that text, `—` for none.

| description | world | mode | pod | uid read | patch | calls? | line? |
|---|---|---|---|---|---|---|---|
| the pod owns its bundle | launcher-vars | ConfigMap | created | ok | ok | get pod uid, patch configmap | — |
| a failed patch does not stop the ride ⚖ | launcher-vars | ConfigMap | created | ok | fails | get pod uid, patch configmap | patch failed |
| no uid, no patch ⚖ | launcher-vars | ConfigMap | created | fails | — | get pod uid | patch failed |
| a bundle in the command has no owner to set | launcher-vars | command | created | — | — | none | — |
| a launch that ends early takes its bundle away | launcher-vars | ConfigMap | never tried | — | — | delete configmap | — |
| a create that made no pod takes it away | launcher-vars | ConfigMap | removed | — | — | delete configmap | — |
| a bundle a pod may have mounted stays | launcher-vars | ConfigMap | stays | — | — | none | — |
| a create that made no pod has no ConfigMap to take away | launcher-vars | command | removed | — | — | none | — |
| a launch that made none removes none | launcher-vars | command | never tried | — | — | none | — |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-BUNDLE-RUN.md"

</details>
