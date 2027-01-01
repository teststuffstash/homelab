---
id: IF-POD
use-cases: [UC-1]
schema: pod.schema.json
---
# The worker pod — its identity, its env per harness, its command

*What runs, as whom, holding what.* The launcher writes one Pod (`kubectl create`, never `apply`)
in the repo's namespace and follows it. Three consumers read it: agent-runtime's entrypoint and
finalize (the command, the env), the gateway (the pod's projected token at its env pull —
[GW-SESSIONS-PULL](../../../gateway/specs/endpoints/sessions.md#gw-sessions-pull)), and
monitoring (the labels). The env contract below is the launcher's half; the LLM env's *values* are
the gateway's ([GW-SESSIONS-ENV](../../../gateway/specs/endpoints/sessions.md#gw-sessions-env)),
pulled by the pod itself.

## Interface — the machine half

| requirement | schema path | exit codes |
|---|---|---|
| [LAUNCH-POD-IDENTITY](#launch-pod-identity) | `metadata.name`, `metadata.labels`, `spec.serviceAccountName`, `spec.restartPolicy`, `spec.activeDeadlineSeconds` | 3 (a live holder, a create that fails) |
| [LAUNCH-POD-ENV-PULL](#launch-pod-env-pull) | `env.gateway`, `volumes.gateway-token`, `command.prelude` | the pod exits 97 before the harness |
| [LAUNCH-POD-CRED](#launch-pod-cred) | `env.OPENROUTER_API_KEY`, `env.GIT_CRED_BROKER_URL` | — |
| [LAUNCH-POD-HARNESS-CMD](#launch-pod-harness-cmd) | `command.harness`, `command.run`, `command.session_config`, `env.PR_OPEN_BASE` | 3 (no `pr-open`) |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-POD-IDENTITY](#launch-pod-identity) | identity | 🚧 WIP → #5113 (every row of its two tables is a case sourced from this page, passing locally in `islands/launch/tests`; nothing published; no replay family runs the old launcher's create gate, so there is no comparison) |
| [LAUNCH-POD-ENV-PULL](#launch-pod-env-pull) | env | 🚧 WIP → #5113 (every row of its tables is a case sourced from this page, passing locally in `islands/launch/tests/pod_env/` against `islands/launch/src/launch/pod_env.py`, with its comparison; nothing published) |
| [LAUNCH-POD-CRED](#launch-pod-cred) | env | 🚧 WIP → #5113 (every row of its tables is a case sourced from this page, passing locally in `islands/launch/tests/pod_env/` against `islands/launch/src/launch/pod_env.py`, with its comparison; nothing published) |
| [LAUNCH-POD-HARNESS-CMD](#launch-pod-harness-cmd) | command | 🚧 WIP → #5113 (every row of its tables is a case sourced from this page, passing locally in `islands/launch/tests/pod_command/` against `islands/launch/src/launch/pod_command.py`, with its comparison; nothing published) |

This page describes the pod of a ride the gateway admitted, the only kind the island launches. The pods of [the old path](glossary.md#the-old-path) — an OpenRouter key or a reference to one, `GOOSE_PROVIDER=openrouter`, a model id the launcher parsed, the flip from opencode to goose under enforced egress — are not described and not built: that path ends with #3409. Where the pod runs is [pod-place.md](pod-place.md)'s, its other variables, volumes and clones are [pod-setup.md](pod-setup.md)'s, and the whole manifest is [pod-manifest.md](pod-manifest.md)'s. The command of a [command ride](glossary.md#command-ride) is under [LAUNCH-POD-HARNESS-CMD](#launch-pod-harness-cmd).

## Identity

### LAUNCH-POD-IDENTITY

A ride's pod is the pod its session is bound to. Its name, namespace and ServiceAccount are the three parts of the bind the admission sent, `<namespace>/<serviceaccount>/<pod>` ([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher)). They are read from the bind and never computed a second time, so the pod that pulls its env is the pod the gateway admitted. An `issue-<N>` or `pr-<N>` ride is named `agent-<repo>-<task>-r<round>`; every other ride takes its name from the clock, `agent-<repo>-<HHMMSS>`.

The pod never restarts (`restartPolicy: Never`). `activeDeadlineSeconds` is `AGENT_POD_DEADLINE_S`, or 14400 when that is not set; the outcome `timeout` is read from this deadline. ⚖ A value that is empty, or is not a whole number of 1 or more written with the digits `0` to `9` only, counts as not set. Not taken: passing it on, which fails at the create, after a session was admitted. The labels are `app=agent-session`, `project=<repo>` (the bind's namespace, which carries the repo's name), `ride-size=<class>`, the class the launcher was given, and `homelab.teststuff.net/gateway-session=<session id>`. There is no other label.

⚖ No label names the rail, because no label counts the ride. The gateway counts it: it admits a session on a rail only while that rail holds fewer than `rails.<rail>.max_sessions` active sessions, whatever their role or stack ([GW-SESSIONS-ADMIT](../../../gateway/specs/endpoints/sessions.md#gw-sessions-admit)), and a ride's session is one of them from its admission until it is released or expires. Not taken: a label that names the rail, taken from the dispatch, as the old launcher writes one for the old proxy's two counts of running pods (`SUBSCRIPTION_MAX_RUNNING`, `OPENCODE_MAX_RUNNING`); one ride would then stand under two bounds that disagree. Until that proxy retires (#4822) its counts do not see the island's rides, so it lets a session of [the old path](glossary.md#the-old-path) start that it would have held back while such a ride ran (unverified: no row).

**The create is the lock.** For an `issue-<N>` or `pr-<N>` ride the launcher reads the pod of the ride's name once: `kubectl -n <ns> get pod <pod> --ignore-not-found -o jsonpath={.status.phase}`. An answer with no text means no pod has the name. `Succeeded` or `Failed` is a finished ride: it is removed with `kubectl -n <ns> delete pod <pod> --ignore-not-found`, with the line `→ reaped pod <ns>/<pod> (<phase>)` when the delete succeeds. Any other phase is a live holder: nothing is written, and the launch ends with exit 3 and the line `PREFLIGHT REFUSED: pod <ns>/<pod> is <phase> — this (task, round) is already riding`. Then the launcher sends `kubectl -n <ns> create -f -` with the manifest on standard input. It never sends `apply`, which would adopt a live pod. A create that succeeds is exit 0: the launch goes on, and no line is answered for it. A create that fails is exit 3, with the line `PREFLIGHT REFUSED (atomic): pod <ns>/<pod> was not created — <cause>`. `<cause>` is the first line `kubectl` printed on stderr that holds more than white space and does not start with `Warning:`, whole; when stderr holds no such line, it is the text `kubectl printed no error line` (a line of white space alone before the error: unverified — no row). ⚖ Not taken: the first line whatever it is — `kubectl` printed a warning before its error on the one refusal read live (2026-12-25, a pod with two host aliases of one address — [LAUNCH-PLACE-NODES](pod-place.md#launch-place-nodes) writes them; the order is not read against `kubectl`'s documentation); the last line; and only a line that starts `Error` — the launcher reads no cause out of `kubectl`'s text, it only passes over what `kubectl` itself marks as a warning. ⚖ Every failed create is exit 3, whatever made it fail: the launcher reads the exit status, and `kubectl`'s text for each cause is recorded nowhere. Not taken: exit 0, a deferral, when the API did not perform the create — the caller would read a launch that made no pod as a ride that ran. A ride named by the clock is not read first: its launch starts at the create.

⚖ A pod read that fails, and a delete that fails, do not stop the create, and answer no line. The create is the test: a pod that is still there fails it. Not taken: ending the launch on a failed read, as the scan island's gate does. That gate reads a whole namespace's sessions and ends a pass that the next one repeats; here one admitted session waits on one name.

**What becomes of the context bundle.** A launch that ends with exit 3 leaves the ConfigMap `<pod>-context` in place when a pod of the name exists, because that pod may have it mounted, and lets the exit remove it when none does ([LAUNCH-BUNDLE-DELIVERY](context.md#launch-bundle-delivery)). After a live holder, one exists. After a failed create, the launcher asks once more with the same read. ⚖ A read that fails counts as a pod that exists: one ConfigMap too many is the cheaper mistake. Not taken: removing it, which could take the bundle from a ride that is running. The ConfigMap is named after the pod, so after a live holder it is the name of that ride's own bundle.

⚖ **The scan island's gate is another pod's.** `SCAN-DISPATCH-ATOMIC` (`islands/scan/specs/dispatch.md`) creates the coordinator's item session, `coordinator-<repo>-<item>` in `<stack>-agents`. This requirement creates the worker pod, `agent-<repo>-<task>-r<round>` in the repo's namespace. Neither calls the other. Not taken: one gate for both, which would tie two islands' exits together for the few lines they share.

**World:** `launcher-vars` — the row's cells are its whole condition; the pod phases and the answers of `kubectl` are the row's own inputs.

#### The pod's name and fields

Legend: `bind` = the bind of the admitted session; `session` = its session id; `rail` = the rail the gateway's dispatch names for the session (it decides no other cell of the row; the dispatch's harness is `claude` on `anthropic`, `opencode` on `opencode` and `openrouter`, `codex` on `codex`); `size` = the ride's size class; `deadline` = `AGENT_POD_DEADLINE_S` (`—` = not set, `''` = set and empty); `pod?` = the pod as `<namespace>/<name>`; `account?` = `spec.serviceAccountName`; `labels?` = every label; `deadline?` = `spec.activeDeadlineSeconds`. In every row `spec.restartPolicy` is `Never`.

| description | world | bind | session | rail | size | deadline | pod? | account? | labels? | deadline? |
|---|---|---|---|---|---|---|---|---|---|---|
| an issue's ride | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | anthropic | standard | — | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 14400 |
| a pull request's ride, its second round, large | launcher-vars | `agent-runtime/agentstack-worker/agent-agent-runtime-pr-7-r2` | `s-2` | anthropic | large | — | `agent-runtime/agent-agent-runtime-pr-7-r2` | `agentstack-worker` | `app=agent-session`, `project=agent-runtime`, `ride-size=large`, `homelab.teststuff.net/gateway-session=s-2` | 14400 |
| a ride named by the clock | launcher-vars | `homelab/agentstack-worker/agent-homelab-120000` | `s-3` | anthropic | standard | — | `homelab/agent-homelab-120000` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-3` | 14400 |
| a deadline is passed on | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | anthropic | standard | `7200` | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 7200 |
| a deadline of zero is not set ⚖ | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | anthropic | standard | `0` | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 14400 |
| an empty deadline is not set ⚖ | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | anthropic | standard | `''` | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 14400 |
| a deadline that is no number is not set ⚖ | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | anthropic | standard | `4h` | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 14400 |
| a ride on the Go rail carries the same four labels ⚖ | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | opencode | standard | — | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 14400 |
| a ride on the OpenRouter rail carries the same four labels ⚖ | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | openrouter | standard | — | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 14400 |
| a ride on the Codex rail carries the same four labels ⚖ | launcher-vars | `homelab/agentstack-worker/agent-homelab-issue-42-r1` | `s-1` | codex | standard | — | `homelab/agent-homelab-issue-42-r1` | `agentstack-worker` | `app=agent-session`, `project=homelab`, `ride-size=standard`, `homelab.teststuff.net/gateway-session=s-1` | 14400 |

#### The create gate

Legend: every row launches into namespace `homelab`. `pod` = the ride's pod name, in which `issue-42-r1` stands for `agent-homelab-issue-42-r1` and `120000` for `agent-homelab-120000`. `first read` = what the pod read before the create answers: a phase, `none` (exit 0, no text) or `fails` (`—` = the row makes no such read). `delete` and `create` = what those calls answer: `ok`, `fails`, or for a create `fails: <the lines on stderr, in order, joined by ` + `>`, and `fails with no text` for one that prints nothing on stderr (`—` = the row makes no such call). `second read` = what the pod read after a failed create answers, in the same words. `calls?` = the calls sent, in order: `get`, `delete` and `create` are the three commands of the prose, on the row's pod. `rc?` = the exit code (0 = the launch goes on). `lines?` = every line answered, in order (`none` = no line). `bundle?` = what a launch that ends here does with the ConfigMap: `stays` or `removed` (`—` = the launch goes on).

| description | world | pod | first read | delete | create | second read | calls? | rc? | lines? | bundle? |
|---|---|---|---|---|---|---|---|---|---|---|
| a fresh key | launcher-vars | issue-42-r1 | none | — | ok | — | get, create | 0 | none | — |
| a finished holder is reaped | launcher-vars | issue-42-r1 | Succeeded | ok | ok | — | get, delete, create | 0 | `→ reaped pod homelab/agent-homelab-issue-42-r1 (Succeeded)` | — |
| a failed holder is reaped | launcher-vars | issue-42-r1 | Failed | ok | ok | — | get, delete, create | 0 | `→ reaped pod homelab/agent-homelab-issue-42-r1 (Failed)` | — |
| a running holder refuses | launcher-vars | issue-42-r1 | Running | — | — | — | get | 3 | `PREFLIGHT REFUSED: pod homelab/agent-homelab-issue-42-r1 is Running — this (task, round) is already riding` | stays |
| a pending holder refuses | launcher-vars | issue-42-r1 | Pending | — | — | — | get | 3 | `PREFLIGHT REFUSED: pod homelab/agent-homelab-issue-42-r1 is Pending — this (task, round) is already riding` | stays |
| a holder of unknown phase refuses | launcher-vars | issue-42-r1 | Unknown | — | — | — | get | 3 | `PREFLIGHT REFUSED: pod homelab/agent-homelab-issue-42-r1 is Unknown — this (task, round) is already riding` | stays |
| a lost race refuses and keeps the bundle | launcher-vars | issue-42-r1 | none | — | fails: `pods "agent-homelab-issue-42-r1" already exists` | Pending | get, create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-issue-42-r1 was not created — pods "agent-homelab-issue-42-r1" already exists` | stays |
| a create that made no pod refuses, and gives the bundle up ⚖ | launcher-vars | issue-42-r1 | none | — | fails: `error validating data` | none | get, create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-issue-42-r1 was not created — error validating data` | removed |
| an unreadable pod after a failed create keeps the bundle ⚖ | launcher-vars | issue-42-r1 | none | — | fails: `connection refused` | fails | get, create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-issue-42-r1 was not created — connection refused` | stays |
| a first read that fails does not stop the create ⚖ | launcher-vars | issue-42-r1 | fails | — | ok | — | get, create | 0 | none | — |
| a reap that fails does not stop the create ⚖ | launcher-vars | issue-42-r1 | Succeeded | fails | fails: `pods "agent-homelab-issue-42-r1" already exists` | Succeeded | get, delete, create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-issue-42-r1 was not created — pods "agent-homelab-issue-42-r1" already exists` | stays |
| a ride named by the clock starts at the create | launcher-vars | 120000 | — | — | ok | — | create | 0 | none | — |
| a failed create of a ride named by the clock is read after | launcher-vars | 120000 | — | — | fails: `error validating data` | none | create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-120000 was not created — error validating data` | removed |
| a warning before the error is not the cause ⚖ | launcher-vars | 120000 | — | — | fails: `Warning: spec.hostAliases[1].ip: duplicate ip "127.0.0.1"` + `Error from server (AlreadyExists): pods "agent-homelab-120000" already exists` + `a line after the error` | Running | create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-120000 was not created — Error from server (AlreadyExists): pods "agent-homelab-120000" already exists` | stays |
| a create that prints only a warning names no cause ⚖ | launcher-vars | issue-42-r1 | none | — | fails: `Warning: spec.hostAliases[1].ip: duplicate ip "127.0.0.1"` | none | get, create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-issue-42-r1 was not created — kubectl printed no error line` | removed |
| a create that prints nothing names no cause ⚖ | launcher-vars | issue-42-r1 | none | — | fails with no text | none | get, create, get | 3 | `PREFLIGHT REFUSED (atomic): pod homelab/agent-homelab-issue-42-r1 was not created — kubectl printed no error line` | removed |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-POD-IDENTITY.md"

</details>

## Env

### LAUNCH-POD-ENV-PULL

A ride's pod carries **no LLM credential, literal or by reference**. The whole of its LLM env is two plain values: `AGENT_GATEWAY_PULL_URL`, the dispatch's `pull_url`, and `AGENT_GATEWAY_ENV_KEYS`, the dispatch's `env_keys` joined by commas in the order given. The pod proves who it is with a projected ServiceAccount token: volume `gateway-token`, audience `agent-gateway`, `expirationSeconds` 600 (the shortest the API allows), file `token`, mounted read-only at `/var/run/secrets/agent-gateway`.

The pull runs first in the pod's command, before the harness and outside its log. It is the admission's `GW_PULL_PRELUDE` ([LAUNCH-ADMIT-HELPER](admission.md#launch-admit-helper)), used as it is: it reads the token, sends `POST <pull_url>` (30 s, three retries), and exports the listed keys from the answer's `env`. A pull that fails, an answer that lacks a listed key, and a listed key whose value is not a string each end the pod with exit **97** before the harness starts. ⚖ The pull says what it did on the pod's stderr, before the harness and outside its log; it writes nothing to the pod's stdout, which stays the harness's. A pull that succeeded prints `gateway(sessions): env pulled (<AGENT_GATEWAY_ENV_KEYS>)`: the names of the keys, never a value. A pull that failed — no answer, or an answer whose status curl counts as an error — lets curl print its own error, one line for each attempt, each beginning `curl: (` and, for an answer that was refused, naming its status; then the pull prints `gateway(sessions): env pull FAILED at <pull_url> - the harness does not start`. The listed keys are read from the answer in their order, and the pull ends at the first one the answer does not hold as a string, with one line that names that key and no later one: `gateway(sessions): the env pull answer lacks <key> as a string - the harness does not start`. No line holds a part of the answer or of the token. Not taken: a silent pull, as today, after which a pod that ended with 97 does not say whether the gateway refused it, was not there, or answered something else. What curl words after `curl: (` was read with curl 8.23.0 (a 409: one line, `curl: (22) The requested URL returned error: 409`; no answer: one line for each of four attempts); for another version, verify during implementation.

⚖ **An answer that is not JSON lacks its first listed key.** A 200 whose body is not a JSON object with an `env` object holds no listed key as a string, so the pull ends at the first listed key, with that key's line. Before it the tool that reads the answer prints one line of its own, which begins `jq: ` and holds nothing of the answer (read with jq 1.8.2: 74 bytes for an answer of 1 000 000 characters; for another version, verify during implementation); for an answer that is JSON it prints none. Not taken: counting such an answer as a pull that failed, which would say the gateway did not answer when it did.

A key of the answer that is not listed is not exported. The gateway serves a session's env once ([GW-SESSIONS-PULL](../../../gateway/specs/endpoints/sessions.md#gw-sessions-pull)), and the pod never restarts, so it never asks twice.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### The LLM env slot

Legend: `pull_url` = the dispatch's, in which `<gw>` stands for `http://agent-gateway.agent-egress.svc.cluster.local:8080`; `env_keys` = the dispatch's list, in order; `llm_env?` = every variable of the slot with its value; `token?` = the audience, the lifetime in seconds and the read-only mount path of the projected token.

| description | world | pull_url | env_keys | llm_env? | token? |
|---|---|---|---|---|---|
| three keys, in the dispatch's order | launcher-vars | `<gw>/sessions/0123abcd/env` | `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL` | `AGENT_GATEWAY_PULL_URL=<gw>/sessions/0123abcd/env`, `AGENT_GATEWAY_ENV_KEYS=ANTHROPIC_BASE_URL,ANTHROPIC_AUTH_TOKEN,ANTHROPIC_MODEL` | `agent-gateway`, 600, `/var/run/secrets/agent-gateway` |
| one key | launcher-vars | `<gw>/sessions/s-2/env` | `OPENCODE_CONFIG_CONTENT` | `AGENT_GATEWAY_PULL_URL=<gw>/sessions/s-2/env`, `AGENT_GATEWAY_ENV_KEYS=OPENCODE_CONFIG_CONTENT` | `agent-gateway`, 600, `/var/run/secrets/agent-gateway` |

#### What the pull does before the harness

Legend: every row's `AGENT_GATEWAY_ENV_KEYS` is `A,B`. The gateway is a stand-in, an HTTP server at a local address; the pull is made by `curl` itself; and `<url>` is the row's `AGENT_GATEWAY_PULL_URL`, `http://<that address>/sessions/s-1/env`. `answer` = what the pull gets: the JSON body of a 200; `fails` = nothing listens at the address, and curl ends with an error after its retries; `refused, 409` = the gateway answers status 409 with a body; `200, not JSON` = a 200 whose body is 1 000 000 `x`. `exported?` = the variables of `A`, `B` and `C` the harness sees, with their values (`—` = the harness does not start). `exit?` = the exit code the pull ends the pod with (`—` = it does not end it, and the harness starts). `says?` = every line of the pod's stderr before the harness, in order, joined by ` then `, and the pod's stdout holds none before the harness: a line in backticks is that line whole; `curl's errors` = one line or more, each beginning `curl: (`; `curl's error, which names 409` = one line that begins `curl: (` and holds `409`; `jq's error` = one line that begins `jq: ` and is under 200 characters.

| description | world | answer | exported? | exit? | says? |
|---|---|---|---|---|---|
| a whole answer starts the harness ⚖ | launcher-vars | `{"env": {"A": "x", "B": "y"}}` | `A=x`, `B=y` | — | `gateway(sessions): env pulled (A,B)` |
| a key nobody listed is not exported | launcher-vars | `{"env": {"A": "x", "B": "y", "C": "z"}}` | `A=x`, `B=y` | — | `gateway(sessions): env pulled (A,B)` |
| a pull that fails ⚖ | launcher-vars | fails | — | 97 | curl's errors then `gateway(sessions): env pull FAILED at <url> - the harness does not start` |
| a pull the gateway refuses names its status ⚖ | launcher-vars | refused, 409 | — | 97 | curl's error, which names 409, then `gateway(sessions): env pull FAILED at <url> - the harness does not start` |
| an answer that lacks a listed key ⚖ | launcher-vars | `{"env": {"A": "x"}}` | — | 97 | `gateway(sessions): the env pull answer lacks B as a string - the harness does not start` |
| a listed key whose value is not a string | launcher-vars | `{"env": {"A": "x", "B": 42}}` | — | 97 | `gateway(sessions): the env pull answer lacks B as a string - the harness does not start` |
| an answer that is not JSON lacks its first key and floods nothing ⚖ | launcher-vars | 200, not JSON | — | 97 | jq's error then `gateway(sessions): the env pull answer lacks A as a string - the harness does not start` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-POD-ENV-PULL.md"

</details>

### LAUNCH-POD-CRED

What a ride's pod holds beside the pulled env. For the model: nothing. It has no `OPENROUTER_API_KEY`, neither a key nor a reference to one, and no `OPENROUTER_HOST`. For git it holds an address, never a token: `GIT_CRED_BROKER_URL` is `<broker>/git-token?ns=<namespace>`, where the namespace is the bind's, and the pod asks there once per git operation with its own ServiceAccount token ([GW-GIT-BROKER](../../../gateway/specs/endpoints/git-broker.md#gw-git-broker)). `<broker>` is `AGENT_GIT_BROKER`, or `http://git-broker.agent-egress.svc.cluster.local:8080` when that is not set or is empty ⚖ (not taken: an empty value that selects the old proxy — how the old launcher's knob read until that proxy was deleted, #4822).

⚖ The launcher gives the broker's address and does not ask first whether the broker answers. Not taken: a health check with the old proxy's address as the fallback. The old launcher had that check from #5040 until the old proxy was deleted (#4822); it gives the broker's address the same way now.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### What the pod holds for git and for the model

Legend: `harness` = the dispatch's; `namespace` = the bind's; `AGENT_GIT_BROKER` = the knob (`—` = not set, `''` = set and empty); `openrouter?` = the names among `OPENROUTER_API_KEY` and `OPENROUTER_HOST` that the pod's env has (`none` = neither); `git_broker?` = `GIT_CRED_BROKER_URL`.

| description | world | harness | namespace | AGENT_GIT_BROKER | openrouter? | git_broker? |
|---|---|---|---|---|---|---|
| cred-inject-unconditional/gateway | launcher-vars | opencode | `homelab` | — | none | `http://git-broker.agent-egress.svc.cluster.local:8080/git-token?ns=homelab` |
| a claude ride holds the same | launcher-vars | claude | `agent-runtime` | — | none | `http://git-broker.agent-egress.svc.cluster.local:8080/git-token?ns=agent-runtime` |
| a goose ride holds no OpenRouter key either | launcher-vars | goose | `homelab` | — | none | `http://git-broker.agent-egress.svc.cluster.local:8080/git-token?ns=homelab` |
| a codex ride holds the same | launcher-vars | codex | `homelab` | — | none | `http://git-broker.agent-egress.svc.cluster.local:8080/git-token?ns=homelab` |
| another broker address | launcher-vars | opencode | `homelab` | `http://broker.example.test:9000` | none | `http://broker.example.test:9000/git-token?ns=homelab` |
| an empty address is not set ⚖ | launcher-vars | opencode | `homelab` | `''` | none | `http://git-broker.agent-egress.svc.cluster.local:8080/git-token?ns=homelab` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-POD-CRED.md"

</details>

## Command

### LAUNCH-POD-HARNESS-CMD

The launcher builds the command of a recipe ride from the dispatch and the carded recipe. The harness is the dispatch's, whatever the claim says about egress ⚖: the pulled env is that harness's, so another one would start without a provider. Not taken: a line that says so on an enforced-egress ride. `--harness` reaches the gateway with the request ([LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher)), and an answer for another harness is refused there ([LAUNCH-ADMIT-BOUND](admission.md#launch-admit-bound)). So here the two never differ, and the command is built without reading the flag or the claim's egress.

The pod's command is one `bash -c` string, in this order. The pull of [LAUNCH-POD-ENV-PULL](#launch-pod-env-pull). `set +e`. A group in braces whose output, both streams, goes through `tee /tmp/run.log`. Then `HARNESS_EXIT=${PIPESTATUS[0]} PATH=/opt/agent/.devbox/nix/profile/default/bin:$PATH agent-finalize /tmp/run.log`, so that agent-runtime's finalize runs, and knows the harness's exit code, however the harness ended. The group of a recipe ride holds, in order: the install of `pr-open`; the text the caller hands in, as it is (the bundle's argv fallback, the clones of the context repos), which ends with its own command separator when it is not empty ⚖ (as the pull does; not taken: adding one, which turns a text that has it into a syntax error); the harness's config file, where it has one; the recipe; the harness.

A file is written into the pod with `printf '%s' '<its bytes in base64, on one line>' | base64 -d > <path>`. `pr-open` is `agents/pr-open.sh`, written to `/work/bin/pr-open` and made executable, with `/work/bin` put first on `PATH` and the ride's base exported as `PR_OPEN_BASE`. A checkout without that file, or with an empty one, refuses a ride that has the install before any pod: exit 3, with the line `PREFLIGHT REFUSED: agents/pr-open.sh is missing or empty — a ride that opens a pull request needs it`. The recipe is written to `/tmp/fix-recipe.yaml` ([LAUNCH-DISPATCH-RECIPE](dispatch.md#launch-dispatch-recipe)). ⚖ A value that comes from outside the launcher — the MCP address, the base, the dispatched model, the text of a prompt — is written as one single-quoted shell word, a `'` in it as `'\''`; the text of `--run` is not such a value and stands as it is. Not taken: quoting only what needs it, which leaves the reader to work out whether a value did.

**claude** runs `claude -p --model "$ANTHROPIC_MODEL"`, then `--mcp-config /tmp/mcp-config.json` when the stack declares an MCP address, then `--dangerously-skip-permissions --max-turns <n> --append-system-prompt-file /tmp/fix-recipe.yaml` and its prompt. ⚖ The model is the variable the pod pulled, expanded in the pod, so the command names no model and the session runs the exact id the gateway scored. The old launcher makes the same change in #5045. Not taken: the dispatch's `GW_WIRE_MODEL`, a name of the model's family; and no `--model` at all, which leaves the CLI on its own default when the variable is missing. `<n>` is `CLAUDE_MAX_TURNS`, or 200 when that is not a whole number of 1 or more written with the digits `0` to `9` only ⚖ (not taken: passing it on, which fails inside a pod that already holds a session). `CLAUDE_CODE_MAX_CONTEXT_TOKENS=<c>` stands before `claude` when the dispatch declares `context_tokens`; without it the harness keeps its own window, never a guess.

**goose** runs `GOOSE_MAX_TOKENS=16384 goose run --recipe /tmp/fix-recipe.yaml --params issue=<N>`, then `--with-streamable-http-extension <the MCP address>` when there is one. Its model is in the pulled env.

**opencode** runs `OPENCODE_CONFIG=/tmp/opencode-session.json opencode run -m <model>` and its prompt, with standard input closed (`</dev/null`: it reads an open one as more prompt and waits for its end). `<model>` is `gateway/` and the dispatch's `GW_WIRE_MODEL`, the provider and the id the pulled env holds ([GW-SESSIONS-ENV](../../../gateway/specs/endpoints/sessions.md#gw-sessions-env)). The config file grants every permission, because nobody is there to be asked. ⚖ The variable stands in the command, beside the file it names. Not taken: a line of the pod's env, which names a file that another part of the pod has to write.

**codex** runs the image's `agent-codex -c allow_login_shell=false --dangerously-bypass-approvals-and-sandbox` and its prompt, with standard input closed; `CODEX_MCP_URL=<the MCP address>` stands before it when there is one. A login shell would put `PATH` back and lose `pr-open`. Its model is in the pulled env.

**A [command ride](glossary.md#command-ride)** runs the text of `--run` where a recipe ride has the recipe and the harness. ⚖ The text stands in the group as it is: nothing in it is quoted, changed or read. So it names its own prompt and turn limit; the ride gets neither from here, nor `CLAUDE_CODE_MAX_CONTEXT_TOKENS` (unverified — no row), and an MCP address only in opencode's config file. `CLAUDE_MAX_TURNS` is not in the pod, so `--max-turns` does not reach a claude text, while a goose one has `GOOSE_MAX_TURNS` from the pod's env ([LAUNCH-SETUP-TOOLS](pod-setup.md#launch-setup-tools)). The model is in the pulled env. Not taken: a command made here from a prompt — each caller passes flags of its own, and a canary has to run what the gateway is judging. The group holds, in order:
- the install of `pr-open` with the export of `PR_OPEN_BASE`, ⚖ only when `AGENT_PR_OPEN` is set to a text. Not taken: every command ride — a canary and a retro's report open no pull request, and a checkout without the file would refuse them;
- the text the launcher hands in, as for a recipe ride (unverified — no row);
- on harness `opencode`, its config file, the same as a recipe ride's, ⚖ with the stack's MCP server when it declares an address, and after the file `export OPENCODE_CONFIG=/tmp/opencode-session.json; `. Not taken: a file with the grants alone, which gives a canary fewer tools than the rides it stands for; the variable before the command, as a recipe ride has it, which reaches only the first of a text's commands. ⚖ No other harness has a config file here, whether or not the stack declares an MCP address (codex: unverified — no row). Not taken: claude's file, which the text does not name;
- `{ <the text of --run> ; } </dev/null`. ⚖ The launcher closes the text's standard input: opencode and codex read an open one as more prompt and wait for its end, and the pod's is never closed. Not taken: leaving it to the text — each caller would have to know it, and one that forgets holds its pod until the deadline. A text that ends in a command separator is a syntax error in the pod (unverified — no row).

The prompts are fixed, `<N>` being the ride's issue number ⚖ (the words today's rides get; not taken: new wording, which would change what a worker is told in the same step that changes who launches it):

- claude: `The appended system prompt is this repo's recipe (goose format) with the platform environment card at the top — TRUST the card over any assumption. Follow the recipe exactly; your task is its prompt with issue=<N>. End your final message with the JSON object its response schema describes (single line, all required keys).`
- opencode and codex: `Read /tmp/fix-recipe.yaml (goose-format recipe) and follow its instructions exactly. Issue: <N>.`

The config files are JSON on one line, without spaces, with the keys in the order shown; `stack-mcp` is the server's name in each. claude's, written only on a recipe ride with an MCP address, is `{"mcpServers":{"stack-mcp":{"type":"http","url":"<address>"}}}`. opencode's is always written: `{"$schema":"https://opencode.ai/config.json","permission":{"*":"allow"}}`, with `,"mcp":{"stack-mcp":{"type":"remote","url":"<address>"}}` before the last brace when there is an address. The claim's list of MCP tools is the card's, and decides nothing here.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### The command per harness

Legend: every row is a ride of issue 19 on base `master`, and the caller hands in no text. `harness` and `wire_model` = the dispatch's harness and `GW_WIRE_MODEL`; `ctx` = its `context_tokens` (`—` = not declared); `mcp` = the address the stack declares (`—` = none); `turns` = `CLAUDE_MAX_TURNS` (`—` = not set). `config_file?` = the config file written before the recipe, and its content (`none` = no such file). `command?` = the harness's command, whole, after the recipe is written; in it `<P>` stands for that harness's prompt as one single-quoted word. `agents/pr-open.sh` is in the checkout.

| description | world | harness | wire_model | ctx | mcp | turns | config_file? | command? |
|---|---|---|---|---|---|---|---|---|
| harness-run-cmd/claude ⚖ | launcher-vars | claude | `haiku` | — | — | — | none | `claude -p --model "$ANTHROPIC_MODEL" --dangerously-skip-permissions --max-turns 200 --append-system-prompt-file /tmp/fix-recipe.yaml <P>` |
| harness-run-cmd/claude-gateway | launcher-vars | claude | `deepseek-v4-flash` | 1000000 | — | — | none | `CLAUDE_CODE_MAX_CONTEXT_TOKENS=1000000 claude -p --model "$ANTHROPIC_MODEL" --dangerously-skip-permissions --max-turns 200 --append-system-prompt-file /tmp/fix-recipe.yaml <P>` |
| harness-run-cmd/claude-mcp | launcher-vars | claude | `haiku` | — | `https://mcp.oracle.teststuff.net/mcp` | — | `/tmp/mcp-config.json`: `{"mcpServers":{"stack-mcp":{"type":"http","url":"https://mcp.oracle.teststuff.net/mcp"}}}` | `claude -p --model "$ANTHROPIC_MODEL" --mcp-config /tmp/mcp-config.json --dangerously-skip-permissions --max-turns 200 --append-system-prompt-file /tmp/fix-recipe.yaml <P>` |
| a turn limit is passed on | launcher-vars | claude | `haiku` | — | — | `40` | none | `claude -p --model "$ANTHROPIC_MODEL" --dangerously-skip-permissions --max-turns 40 --append-system-prompt-file /tmp/fix-recipe.yaml <P>` |
| a turn limit that is no number is not set ⚖ | launcher-vars | claude | `haiku` | — | — | `many` | none | `claude -p --model "$ANTHROPIC_MODEL" --dangerously-skip-permissions --max-turns 200 --append-system-prompt-file /tmp/fix-recipe.yaml <P>` |
| harness-run-cmd/goose | launcher-vars | goose | `deepseek/deepseek-v4-flash` | — | — | — | none | `GOOSE_MAX_TOKENS=16384 goose run --recipe /tmp/fix-recipe.yaml --params issue=19` |
| harness-run-cmd/goose-mcp | launcher-vars | goose | `deepseek/deepseek-v4-flash` | — | `https://mcp.oracle.teststuff.net/mcp` | — | none | `GOOSE_MAX_TOKENS=16384 goose run --recipe /tmp/fix-recipe.yaml --params issue=19 --with-streamable-http-extension 'https://mcp.oracle.teststuff.net/mcp'` |
| a quote in the MCP address stays inside its word ⚖ | launcher-vars | goose | `deepseek/deepseek-v4-flash` | — | `https://mcp.example.test/a'b` | — | none | `GOOSE_MAX_TOKENS=16384 goose run --recipe /tmp/fix-recipe.yaml --params issue=19 --with-streamable-http-extension 'https://mcp.example.test/a'\''b'` |
| harness-run-cmd/opencode ⚖ | launcher-vars | opencode | `deepseek-v4.1-flash` | 1000000 | — | — | `/tmp/opencode-session.json`: `{"$schema":"https://opencode.ai/config.json","permission":{"*":"allow"}}` | `OPENCODE_CONFIG=/tmp/opencode-session.json opencode run -m 'gateway/deepseek-v4.1-flash' <P> </dev/null` |
| opencode with an MCP address | launcher-vars | opencode | `deepseek-v4.1-flash` | 1000000 | `https://mcp.oracle.teststuff.net/mcp` | — | `/tmp/opencode-session.json`: `{"$schema":"https://opencode.ai/config.json","permission":{"*":"allow"},"mcp":{"stack-mcp":{"type":"remote","url":"https://mcp.oracle.teststuff.net/mcp"}}}` | `OPENCODE_CONFIG=/tmp/opencode-session.json opencode run -m 'gateway/deepseek-v4.1-flash' <P> </dev/null` |
| codex | launcher-vars | codex | `gpt-6-astra` | — | — | — | none | `agent-codex -c allow_login_shell=false --dangerously-bypass-approvals-and-sandbox <P> </dev/null` |
| harness-run-cmd/codex-mcp | launcher-vars | codex | `gpt-6-astra` | — | `https://mcp.oracle.teststuff.net/mcp` | — | none | `CODEX_MCP_URL='https://mcp.oracle.teststuff.net/mcp' agent-codex -c allow_login_shell=false --dangerously-bypass-approvals-and-sandbox <P> </dev/null` |

#### The order of the pod's command

Legend: every row is a ride of issue 19. `base` = the ride's base; `mcp` as above; `caller_text` = the text the caller hands in (`—` = none); `pr_open` = `agents/pr-open.sh` in the checkout: `there`, `absent` or `empty`. `order?` = the parts of the command in their order, `{` and `}` being the group whose output goes to the log (`—` = no command is built): `pull` = `GW_PULL_PRELUDE`; `pr-open` = the install; `caller` = the caller's text; `config`, `recipe` = the two file writes; `harness`; `finalize`. `PR_OPEN_BASE?` = the value the command exports (`—` = no command). `rc?` = 0 when the launch goes on, else the exit code. `line?` = the line answered (`none` = no line).

| description | world | harness | base | mcp | caller_text | pr_open | order? | PR_OPEN_BASE? | rc? | line? |
|---|---|---|---|---|---|---|---|---|---|---|
| the pull is first and outside the log | launcher-vars | claude | `master` | — | — | there | pull, `set +e`, {, pr-open, recipe, harness, }, finalize | `master` | 0 | none |
| the caller's text and a config file come before the recipe ⚖ | launcher-vars | claude | `goal/7-x` | `https://mcp.oracle.teststuff.net/mcp` | `mkdir -p /work/context; ` | there | pull, `set +e`, {, pr-open, caller, config, recipe, harness, }, finalize | `goal/7-x` | 0 | none |
| no pr-open refuses | launcher-vars | claude | `master` | — | — | absent | — | — | 3 | `PREFLIGHT REFUSED: agents/pr-open.sh is missing or empty — a ride that opens a pull request needs it` |
| an empty pr-open refuses | launcher-vars | claude | `master` | — | — | empty | — | — | 3 | `PREFLIGHT REFUSED: agents/pr-open.sh is missing or empty — a ride that opens a pull request needs it` |

#### The command of a command ride

Legend: every row is a command ride on base `master`; the launcher hands in no text of its own. `harness`, `mcp` and `pr_open` as in the tables above. `AGENT_PR_OPEN` = the variable (`—` = not set, `''` = set and empty). `run` = the text of `--run`. `order?` = the parts of the pod's command in their order, in the words of "The order of the pod's command"; `config` = the write of the config file and the `export` after it; `run` = `{ `, the text byte for byte as the `run` cell has it, and ` ; } </dev/null` (`—` = no command is built). `PR_OPEN_BASE?` = the value the command exports (`—` = none). `config_file?` = the config file's path and its content (`none` = no such file; `—` = no command is built). `rc?` and `line?` as above.

| description | world | harness | mcp | AGENT_PR_OPEN | pr_open | run | order? | PR_OPEN_BASE? | config_file? | rc? | line? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| the text of --run is the harness's command ⚖ | launcher-vars | claude | — | — | there | `claude -p --max-turns ${CLAUDE_MAX_TURNS:-200} 'say "x"'` | pull, `set +e`, {, run, }, finalize | — | none | 0 | none |
| an opencode command finds its grants ⚖ | launcher-vars | opencode | — | — | there | `opencode run "say x"` | pull, `set +e`, {, config, run, }, finalize | — | `/tmp/opencode-session.json`: `{"$schema":"https://opencode.ai/config.json","permission":{"*":"allow"}}` | 0 | none |
| an opencode command with an MCP address ⚖ | launcher-vars | opencode | `https://mcp.oracle.teststuff.net/mcp` | — | there | `opencode run "say x"` | pull, `set +e`, {, config, run, }, finalize | — | `/tmp/opencode-session.json`: `{"$schema":"https://opencode.ai/config.json","permission":{"*":"allow"},"mcp":{"stack-mcp":{"type":"remote","url":"https://mcp.oracle.teststuff.net/mcp"}}}` | 0 | none |
| a claude command gets no MCP file ⚖ | launcher-vars | claude | `https://mcp.oracle.teststuff.net/mcp` | — | there | `claude -p 'say x'` | pull, `set +e`, {, run, }, finalize | — | none | 0 | none |
| a codex command | launcher-vars | codex | — | — | there | `agent-codex --dangerously-bypass-approvals-and-sandbox "say x"` | pull, `set +e`, {, run, }, finalize | — | none | 0 | none |
| a goose command | launcher-vars | goose | — | — | there | `GOOSE_MAX_TOKENS=16384 goose run --text 'say x'` | pull, `set +e`, {, run, }, finalize | — | none | 0 | none |
| a command whose caller asks for pr-open ⚖ | launcher-vars | claude | — | `1` | there | `claude -p 'say x'` | pull, `set +e`, {, pr-open, run, }, finalize | `master` | none | 0 | none |
| an empty AGENT_PR_OPEN is not set ⚖ | launcher-vars | claude | — | `''` | there | `claude -p 'say x'` | pull, `set +e`, {, run, }, finalize | — | none | 0 | none |
| no pr-open refuses a command that asked for it | launcher-vars | claude | — | `1` | absent | `claude -p 'say x'` | — | — | — | 3 | `PREFLIGHT REFUSED: agents/pr-open.sh is missing or empty — a ride that opens a pull request needs it` |
| no pr-open does not stop a command that did not ask ⚖ | launcher-vars | claude | — | — | absent | `claude -p 'say x'` | pull, `set +e`, {, run, }, finalize | — | none | 0 | none |

#### Which harness runs

Legend: `dispatch` = the harness of the gateway's answer; `egress` = the claim's `fixer.egress.enforce` (`enforced` or `monitor`); `explicit` = the value of `--harness` (`—` = not passed); `harness?` = the harness whose command is in the pod's command, read from that command. `agents/pr-open.sh` is in the checkout.

| description | world | dispatch | egress | explicit | harness? |
|---|---|---|---|---|---|
| harness-enforce-default/gateway ⚖ | launcher-vars | opencode | enforced | — | opencode |
| a `--harness` the gateway has answered changes nothing | launcher-vars | opencode | enforced | `opencode` | opencode |
| harness-enforce-default/monitor-untouched | launcher-vars | opencode | monitor | — | opencode |
| a dispatched goose is goose | launcher-vars | goose | enforced | — | goose |
| a dispatched claude is claude | launcher-vars | claude | monitor | — | claude |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-POD-HARNESS-CMD.md"

</details>
