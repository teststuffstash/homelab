---
id: IF-POD-SETUP
use-cases: [UC-1]
schema: pod-setup.schema.json
---
# What a ride's pod is given — its tools' variables, its record, its disk

*What does the worker find when it starts, and what does the ride leave behind?* This page is about the pod of a ride the gateway admitted, as [pod.md](pod.md) is, which owns the model's and git's half of the environment.

## Interface — the machine half

| requirement | schema path | exit codes |
|---|---|---|
| [LAUNCH-SETUP-TOOLS](#launch-setup-tools) | `tools` | — |
| [LAUNCH-SETUP-REPORT](#launch-setup-report) | `report`, `telemetry`, `annotations` | — |
| [LAUNCH-SETUP-DISK](#launch-setup-disk) | `volumes`, `mounts`, `clones`, `lines` | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-SETUP-TOOLS](#launch-setup-tools) | tools | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/pod_setup/`, passing locally against `islands/launch/src/launch/pod_setup.py`; the `nix-registry-env` and `python-profile-env` families run as a comparison, every difference ruled; nothing published) |
| [LAUNCH-SETUP-REPORT](#launch-setup-report) | record | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/pod_setup/`, passing locally against `islands/launch/src/launch/pod_setup.py`; `claude-session-ref/gateway-ride` runs as a comparison, every difference ruled; nothing published) |
| [LAUNCH-SETUP-DISK](#launch-setup-disk) | disk | 🚧 WIP → #5211 (its rows are cases in `islands/launch/tests/pod_setup/`, passing locally against `islands/launch/src/launch/pod_setup.py` with the cluster read and the registry question answered by the case; `context-repos-prelude` runs as a comparison, every difference ruled; nothing published) |

## Tools

### LAUNCH-SETUP-TOOLS

Every ride's pod has the variables of the table "What every ride has". Most of them stop a tool from calling home: such a call is not allowed out of the pod, so the tool would wait for a timeout and an alert would count the drops. The others point a tool at a copy inside the network, or lift a limit that is shorter than a repo's gate. Three more say who answers or what nix may do: `PIP_TRUSTED_HOST` is the host of the Python address — without its scheme, port and path. `GOOSE_MODE` is `auto` because nobody is there to be asked. `NIX_CONFIG` turns on the `nix-command` and `flakes` features, which the devbox tools need, and empties `flake-registry` so nix does not fetch the global registry (a call home).

A ride whose claim's `fixer.egress.profile` is `python` also has the four variables of the table "The Python package index". They come together or not at all: `uv` writes the index it used into `uv.lock`, so an index without `UV_FROZEN` would rewrite every lock file a ride touches.

`GOOSE_MAX_TURNS` is the value of `--max-turns`, else the launcher's own `GOOSE_MAX_TURNS`, else `200`. ⚖ A launcher variable that is not a whole number of 1 or more written with the digits `0` to `9` counts as not set. Not taken: passing it on — goose would then run to its own default of 1000.

⚖ A package address is the launcher variable's value whenever that is set, an empty value too: `AGENT_NPM_CACHE_URL` for npm, `AGENT_PYPI_CACHE_URL` for Python (an empty one: unverified — no row) and `AGENT_DEVBOX_SEARCH_HOST` for `DEVBOX_SEARCH_HOST`. Not taken: the default for an empty value — the environment card prints the same addresses by the same rule ([LAUNCH-CARD-FACTS](context.md#launch-card-facts)). Not taken either: the old pod's fixed `DEVBOX_SEARCH_HOST`, which the card can contradict.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### What every ride has

Legend: `variable` = the variable's name; `given` = the flag or the launcher variable the row sets (`—` = none; `''` = set and empty); `value?` = the variable's value in the pod, in which `⏎` is a line break.

| description | world | variable | given | value? |
|---|---|---|---|---|
| a gate may run for an hour by default | launcher-vars | `BASH_DEFAULT_TIMEOUT_MS` | — | `3600000` |
| a gate may run for an hour at most | launcher-vars | `BASH_MAX_TIMEOUT_MS` | — | `3600000` |
| devbox looks for no update | launcher-vars | `DEVBOX_NO_UPDATE_CHECK` | — | `1` |
| devbox's launcher keeps its version | launcher-vars | `VERSION_CACHE_TTL` | — | `31536000` |
| devbox sends no telemetry | launcher-vars | `DEVBOX_DISABLE_TELEMETRY` | — | `1` |
| tools that honour the common switch send none | launcher-vars | `DO_NOT_TRACK` | — | `1` |
| allure sends no analytics | launcher-vars | `ALLURE_NO_ANALYTICS` | — | `1` |
| deno looks for no update | launcher-vars | `DENO_NO_UPDATE_CHECK` | — | `1` |
| claude updates no plugin | launcher-vars | `FORCE_AUTOUPDATE_PLUGINS` | — | `0` |
| opencode does not update itself | launcher-vars | `OPENCODE_DISABLE_AUTOUPDATE` | — | `1` |
| uv takes the interpreter that is there | launcher-vars | `UV_PYTHON_PREFERENCE` | — | `only-system` |
| devbox resolves a new package inside | launcher-vars | `DEVBOX_SEARCH_HOST` | — | `http://192.168.40.27` |
| the devbox search is a variable ⚖ | launcher-vars | `DEVBOX_SEARCH_HOST` | `AGENT_DEVBOX_SEARCH_HOST=http://search.invalid` | `http://search.invalid` |
| nix has flakes and no global registry | launcher-vars | `NIX_CONFIG` | — | `experimental-features = nix-command flakes⏎flake-registry =` |
| npm goes through the cache | launcher-vars | `NPM_CONFIG_REGISTRY` | — | `http://npm-cache.teststuff.net/` |
| the npm cache is a variable | launcher-vars | `NPM_CONFIG_REGISTRY` | `AGENT_NPM_CACHE_URL=http://npm.invalid/` | `http://npm.invalid/` |
| an empty npm cache is given as it is ⚖ | launcher-vars | `NPM_CONFIG_REGISTRY` | `AGENT_NPM_CACHE_URL=''` | `''` |
| goose asks nobody before it acts | launcher-vars | `GOOSE_MODE` | — | `auto` |
| goose stops after 200 turns | launcher-vars | `GOOSE_MAX_TURNS` | — | `200` |
| a turn limit from the flag | launcher-vars | `GOOSE_MAX_TURNS` | `--max-turns 40` | `40` |
| a turn limit of the launcher's own | launcher-vars | `GOOSE_MAX_TURNS` | `GOOSE_MAX_TURNS=60` | `60` |
| a turn limit that is no number is not set ⚖ | launcher-vars | `GOOSE_MAX_TURNS` | `GOOSE_MAX_TURNS=many` | `200` |

#### The Python package index

Legend: `profile` = the claim's `fixer.egress.profile` (`—` = not declared); `cache` = `AGENT_PYPI_CACHE_URL` (`—` = not set). The other columns are the variables of those names in the pod (`—` = the pod does not have it).

| description | world | profile | cache | UV_DEFAULT_INDEX? | PIP_INDEX_URL? | PIP_TRUSTED_HOST? | UV_FROZEN? |
|---|---|---|---|---|---|---|---|
| a python ride uses the cache | launcher-vars | python | — | `http://192.168.40.34/simple/` | `http://192.168.40.34/simple/` | `192.168.40.34` | `1` |
| the trusted host is the address without its port | launcher-vars | python | `http://pypi.invalid:8080/simple/` | `http://pypi.invalid:8080/simple/` | `http://pypi.invalid:8080/simple/` | `pypi.invalid` | `1` |
| any other profile has none of the four | launcher-vars | node | — | — | — | — | — |
| no profile has none of the four | launcher-vars | — | — | — | — | — | — |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SETUP-TOOLS.md"

</details>

## Record

### LAUNCH-SETUP-REPORT

The pod reports its own end: `agent-finalize` pushes the ride's numbers, uploads its transcript, opens or arms its pull request, and reads what it needs from the pod's environment. The launcher gives it who the ride is, what it runs on and where to report.

**What does not vary** (unverified — no row): `NODE_NAME` is the pod's `spec.nodeName`; `AGENT_TS_ENDPOINT` is `http://garage.garage.svc.cluster.local:3900` and `AGENT_TS_BUCKET` `agent-transcripts`; `AGENT_TS_ACCESS_KEY_ID` and `AGENT_TS_SECRET_ACCESS_KEY` are references to the keys `writer_access_key_id` and `writer_secret_access_key` of the Secret `agent-transcripts-s3` in the pod's namespace, both optional, so a namespace without the Secret runs the ride and uploads nothing. The launcher does not look at the Secret ⚖ (not taken: the old launcher's look and its line about the answer — the launcher's account may not read Secrets, so the line says nothing about the upload). `AGENT_DISPATCH_EPOCH` is the launcher's clock at the manifest, in whole seconds since 1970. `AGENT_PUSHGATEWAY_URL` is the launcher's own, or `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091` when that is not set or is empty.

**What varies.** `PROJECT` is the repo's name, and `REPO_URL` follows from it: `https://github.com/teststuffstash/<repo>.git`. `AGENT_STACK` is the stack the repo belongs to. `AGENT_TASK` and `AGENT_ROUND` are the dispatch's; a dispatch with no `--task` has the task `adhoc-<stamp>` ([LAUNCH-DISPATCH-ARGV](dispatch.md#launch-dispatch-argv)). `BASE_REF` is the base the pre-flight found. `WORK_BRANCH` is the value of `--work-branch`, and `AGENT_ARM_PR` is `0` when the pre-flight answered that the ride must not arm; without the flag, or on an armed ride, the variable is left out and not given empty.

**The rail** is the dispatch's, in the words the cost records have used since before the gateway: `opencode` is `opencode-go` (the [Go rail](../../../docs/glossary.md)), `anthropic` is `subscription`, any other is its own name. ⚖ Not taken: the gateway's names as they are — one ledger would then hold two names for one rail.

**The model** is the dispatch's `GW_MODEL`, in `MODEL` and in the pod's annotation `agent.teststuff.net/struck-model`, which the reader of a ride that died without a record takes first. ⚖ Both hold the same value on a ride of the gateway. Not taken: the annotation left out — that reader is another island's, and looks for it.

⚖ **Three variables of the old pod are not given** (unverified — no row): `AGENT_REPORT_URL`, `AGENT_SESSION_KEY` and `OPENROUTER_KEY_HASH`. The first is the old proxy's report, which the ride's outcome to the gateway replaces ([outcome.md](outcome.md)); the other two name an OpenRouter key, and a ride of the gateway has none ([LAUNCH-POD-CRED](pod.md#launch-pod-cred)). Without them `agent-finalize` sends no such report and records the cost as unknown, as it does today for a ride that holds no key.

**Telemetry.** A ride whose harness is `claude` also sends Claude Code's own metrics and logs to the cluster's collector: `CLAUDE_CODE_ENABLE_TELEMETRY` is `1`, `OTEL_METRICS_EXPORTER` and `OTEL_LOGS_EXPORTER` are `otlp`, `OTEL_EXPORTER_OTLP_PROTOCOL` is `http/protobuf`, `OTEL_EXPORTER_OTLP_ENDPOINT` is `http://otel-collector.monitoring.svc.cluster.local:4318`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` is `1`, and `OTEL_RESOURCE_ATTRIBUTES` is `service.name=claude-code,role=worker,stack=<stack>,project=<repo>` — `service.name` names the program that sends them, `role` says the ride is a worker's (not a coordinator's or a reviewer's) (the values of the first six: unverified — no row). No other harness has any of the seven. ⚖ Telemetry follows the harness, not the rail. Not taken: telemetry on the rail's name — a claude harness on the Go rail is still claude.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### Who the ride says it is

Legend: every row is a ride of `homelab`, a repo of the stack `platform`. `ride` = the dispatch, where a row differs from `--task issue-42 --round 1 --recipe .agents/fix.yaml` (`—` = it does not); `base` and `no_arm` = what the pre-flight answered; `variable` = the variable's name; `value?` = its value (`absent` = the pod does not have it).

| description | world | ride | base | no_arm | variable | value? |
|---|---|---|---|---|---|---|
| the repo | launcher-vars | — | master | (empty) | `PROJECT` | `homelab` |
| the repo's address | launcher-vars | — | master | (empty) | `REPO_URL` | `https://github.com/teststuffstash/homelab.git` |
| the stack | launcher-vars | — | master | (empty) | `AGENT_STACK` | `platform` |
| the task | launcher-vars | — | master | (empty) | `AGENT_TASK` | `issue-42` |
| a ride with no task has the dispatch's stamped one | launcher-vars | no `--task`, dispatched at 2026-12-23T00:10:52Z | master | (empty) | `AGENT_TASK` | `adhoc-20261223T001052Z` |
| the round | launcher-vars | `--round 3` | master | (empty) | `AGENT_ROUND` | `3` |
| the base the pre-flight found | launcher-vars | — | goal/12-slug | (empty) | `BASE_REF` | `goal/12-slug` |
| a first round forks a branch of its own | launcher-vars | — | master | (empty) | `WORK_BRANCH` | absent |
| a fix round goes on with its branch | launcher-vars | `--work-branch fix/issue-42-x` | master | (empty) | `WORK_BRANCH` | `fix/issue-42-x` |
| an armed ride says nothing about arming | launcher-vars | — | master | (empty) | `AGENT_ARM_PR` | absent |
| a ride that must not arm says so | launcher-vars | — | master | 1 | `AGENT_ARM_PR` | `0` |

#### What the ride says it runs on

Legend: `rail`, `harness` and `model` = the dispatch's; `rail?` = `AGENT_RAIL`; `harness?` = `HARNESS`; `model?` = `MODEL` and the annotation, one value; `telemetry?` = `OTEL_RESOURCE_ATTRIBUTES` of a ride of `homelab` in the stack `platform` (`none` = the pod has none of the seven telemetry variables).

| description | world | rail | harness | model | rail? | harness? | model? | telemetry? |
|---|---|---|---|---|---|---|---|---|
| the subscription ⚖ | launcher-vars | anthropic | claude | `claude/sonnet` | `subscription` | `claude` | `claude/sonnet` | `service.name=claude-code,role=worker,stack=platform,project=homelab` |
| the Go rail ⚖ | launcher-vars | opencode | opencode | `opencode-go/deepseek-v4-flash` | `opencode-go` | `opencode` | `opencode-go/deepseek-v4-flash` | none |
| claude on the Go rail sends telemetry too ⚖ | launcher-vars | opencode | claude | `opencode-go/deepseek-v4-flash` | `opencode-go` | `claude` | `opencode-go/deepseek-v4-flash` | `service.name=claude-code,role=worker,stack=platform,project=homelab` |
| any other rail keeps its name ⚖ | launcher-vars | openrouter | goose | `deepseek/deepseek-v4-flash` | `openrouter` | `goose` | `deepseek/deepseek-v4-flash` | none |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SETUP-REPORT.md"

</details>

## Disk

### LAUNCH-SETUP-DISK

**The uv cache.** When the pod's namespace has the claim `agent-uv-cache` (`kubectl -n <namespace> get pvc agent-uv-cache`), the pod mounts it at `/uv-cache` and has `UV_CACHE_DIR` = `/uv-cache`. Otherwise it has neither: the variable without the mount would send `uv` to a directory that is not there. ⚖ A read that fails is a claim that is not there. Not taken: a deferral — a ride without the cache is only slower.

**The stack's devbox cache.** A repo may publish its tools as an image, `ghcr.io/teststuffstash/<repo>/devbox-cache:latest`. When the registry serves its manifest to an anonymous caller, the pod mounts the image read-only at `/stack-cache` with pull policy `Always`, and the launcher prints `→ stack devbox-cache: mounting <image> (FU-096)`. When it does not, nothing is mounted and the line is `→ stack devbox-cache absent for <repo> (no public :latest at ghcr) — cold bring-up (FU-096: publish via devbox-cache.reusable.yml + make the package public)`. `AGENT_STACK_CACHE` set to anything but `1` switches it off, an empty value counting as not set (unverified — no row): the registry is not asked and no line is printed. ⚖ The tag moves, on purpose. Not taken: a digest — the entrypoint uses the cache only where its `devbox.lock` is the clone's own, so a wrong image is ignored.

**The claim's image volumes and the spec process.** Each entry whose outcome is `mounted` ([LAUNCH-CARD-FACTS](context.md#launch-card-facts), "Which outcome an image-volume entry has") is the volume `iv-<name>`, mounted read-only at the entry's path; an entry with any other outcome mounts nothing. A mounted spec process ([LAUNCH-CARD-SPECS-PROCESS](context.md#launch-card-specs-process)) is the volume `specs-process`, its image by digest, mounted read-only at `/mnt/snippets`. ⚖ Not taken: the old pod's name `iv-process`, which a claim's entry named `process` has too, and a pod with two volumes of one name is refused. ⚖ When a mounted entry's path is `/mnt/snippets`, holds it or lies below it, the entry keeps its place and the spec process is not mounted, with the line `WARN: spec process NOT mounted — /mnt/snippets collides with the claim's image volume <name>`. Not taken: the process first — the claim asked for its entry by name, and the old launcher keeps it too. The pull policy of both is `IfNotPresent` (unverified — no row).

**The context bundle** that is a ConfigMap ([LAUNCH-BUNDLE-DELIVERY](context.md#launch-bundle-delivery)) is the volume `context-bundle`, the ConfigMap `<pod>-context`, mounted at `/work/context` (the names of the claim and the ConfigMap behind a volume: unverified — no row). A bundle that travels in the command, and no bundle, add no volume.

**The order** is the uv cache, the stack's cache, the claim's entries in the claim's order, the spec process, the bundle.

**Context repos.** Each `--context-repo` is cloned in the pod before the harness starts, one level deep and with no credential, to `/work/context-repos/<name>`, the name being the address's last part without `.git`; a `/` that ends the address is not a part. The text starts with `mkdir -p /work/context-repos; `, and each clone is one command that ends with `; `. ⚖ The address, the path and the warning are each one single-quoted shell word, as every value from outside is ([LAUNCH-POD-HARNESS-CMD](pod.md#launch-pod-harness-cmd)). Not taken: the old launcher's bare address. A clone that fails prints `WARN: context clone failed: <address>` and the ride goes on; the card tells the worker what that line means. ⚖ Only the flags name repos. Not taken: the old launcher's default of two repos for `circles`, a trial for one stack: the card is written from the flags alone, and a repo's standing choice belongs in its claim.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### What the pod mounts

Legend: every row is the ride `agent-homelab-issue-42-r1` of `homelab`. `uv claim` = what the read of `agent-uv-cache` answers (`there`, `not there`, `fails`); `stack cache` = `served` or `not served`, the registry's answer (`off` = `AGENT_STACK_CACHE=0`); `images` = the image volumes as `<name> <path> <outcome>`, and `process mounted` for a mounted spec process (`—` = none); `bundle` = how the bundle arrives (`ConfigMap`, `command`, `none`). `mounts?` = every volume this section adds, in order, as `<volume> <path>`, with ` ro` for read-only (`none` = no volume). `UV_CACHE_DIR?` = the variable (`—` = absent). `lines?` = the lines this section prints — the stack cache's line and the spec-process collision WARN (`—` = none); the lines printed while the outcomes are derived ([LAUNCH-CARD-FACTS](context.md#launch-card-facts)) are left out.

| description | world | uv claim | stack cache | images | bundle | mounts? | UV_CACHE_DIR? | lines? |
|---|---|---|---|---|---|---|---|---|
| nothing there, nothing mounted | launcher-vars | not there | not served | — | none | none | — | `→ stack devbox-cache absent for homelab (no public :latest at ghcr) — cold bring-up (FU-096: publish via devbox-cache.reusable.yml + make the package public)` |
| both caches and a bundle ⚖ | launcher-vars | there | served | — | ConfigMap | `uv-cache /uv-cache`, `stack-cache /stack-cache ro`, `context-bundle /work/context` | `/uv-cache` | `→ stack devbox-cache: mounting ghcr.io/teststuffstash/homelab/devbox-cache:latest (FU-096)` |
| an unreadable claim is no claim ⚖ | launcher-vars | fails | off | — | none | none | — | — |
| only what is served is mounted | launcher-vars | not there | off | `a /corpus/a mounted`, `b /corpus/b not served` | none | `iv-a /corpus/a ro` | — | — |
| the spec process ⚖ | launcher-vars | not there | off | process mounted | ConfigMap | `specs-process /mnt/snippets ro`, `context-bundle /work/context` | — | — |
| a claim's volume at the process's path stays ⚖ | launcher-vars | not there | off | `s /mnt/snippets mounted`, process mounted | none | `iv-s /mnt/snippets ro` | — | `WARN: spec process NOT mounted — /mnt/snippets collides with the claim's image volume s` |
| a bundle in the command mounts nothing | launcher-vars | not there | off | — | command | none | — | — |

#### Which repos are cloned beside the ride's own

Legend: `repo` = the ride's repo; `flags` = the `--context-repo` addresses, in order (`—` = none); `clones?` = the commands put before the harness, whole (`—` = none).

| description | world | repo | flags | clones? |
|---|---|---|---|---|
| no flag, no clone ⚖ | launcher-vars | circles | — | — |
| one repo, and a failed clone only warns ⚖ | launcher-vars | homelab | `https://github.com/teststuffstash/circles-iac.git` | `mkdir -p /work/context-repos; git clone --depth 1 --quiet 'https://github.com/teststuffstash/circles-iac.git' '/work/context-repos/circles-iac' \|\| echo 'WARN: context clone failed: https://github.com/teststuffstash/circles-iac.git'; ` |
| an address that ends in a slash | launcher-vars | homelab | `https://github.com/teststuffstash/circles-iac/` | `mkdir -p /work/context-repos; git clone --depth 1 --quiet 'https://github.com/teststuffstash/circles-iac/' '/work/context-repos/circles-iac' \|\| echo 'WARN: context clone failed: https://github.com/teststuffstash/circles-iac/'; ` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SETUP-DISK.md"

</details>
