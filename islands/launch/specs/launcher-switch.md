---
id: IF-LAUNCHER-SWITCH
use-cases: [UC-1]
schema: launcher-switch.schema.json
---
# The launcher's switch-over — whose launcher a ride gets

*Would the island have made this pod?* The old launcher sources `islands/launch/bin/launcher.sh`. One flag says whether a ride goes to the island's launcher, the [launch run](launch-run.md). While it does not, the island's [plan run](plan-run.md) says what pod it would have made, and the two pods are compared. The admission and the card have switches of their own ([switch-over.md](switch-over.md), [card-switch.md](card-switch.md)); a ride that goes to the island's launcher uses neither.

## Interface — the machine half

| requirement | schema path | function | returns |
|---|---|---|---|
| [LAUNCH-SWITCH-RIDE-SELECT](#launch-switch-ride-select) | `impl`, `ride`, `flag` | `launch_island_ride_impl <launcher argv…>`; `launch_island_ride <launcher argv…>` | prints `new` or `old`; does not return |
| [LAUNCH-SWITCH-RIDE-SHADOW](#launch-switch-ride-shadow) | `shadow` | `launch_island_ride_shadow <old answer> <old manifest file> <launcher argv…>` | always 0 |
| [LAUNCH-SWITCH-RIDE-REPORT](#launch-switch-ride-report) | `launch_island_ride`, `launch_island_ride_shadow` | — | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-SWITCH-RIDE-SELECT](#launch-switch-ride-select) | the flag and the run | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/launcher_switch/`, passing locally with a stand-in launch run; nothing published; `agents/agent-session.sh` sources the glue; the default is the island's launcher) |
| [LAUNCH-SWITCH-RIDE-SHADOW](#launch-switch-ride-shadow) | the comparison | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/launcher_switch/`, passing locally with a stand-in plan run and `kubectl`; nothing published; `agents/agent-session.sh` calls it for a ride the island could take and the old launcher makes, so under the fallback only) |
| [LAUNCH-SWITCH-RIDE-REPORT](#launch-switch-ride-report) | the report | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/launcher_switch/`, passing locally; nothing published) |

### LAUNCH-SWITCH-RIDE-SELECT

`launch_island_ride_impl` prints whose launcher the ride gets. `LAUNCH_ISLAND_RIDE_FALLBACK` set to `0` selects the island's; unset or empty takes the default, the line `LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=0` of `islands/launch/bin/launcher.sh`, which selects the island's. ⚖ The island's launcher ships as the default since the operator's ruling of 2026-12-25: 28 compared pods without a difference are enough, and what is left is fixed in production (#5021). Not taken: waiting for the rest of #5021's conditions — 40 pods over 24 hours, five fix rounds, five rides with Docker, single rides made whole by the island, a canary of the codex harness. ⚖ Any other value selects the old one, as the admission's flag reads it ([LAUNCH-SWITCH-SELECT](switch-over.md#launch-switch-select)). Not taken: one flag for all members — they flip on different days.

⚖ **Only a launch the island's launcher can make is ever selected**: `AGENT_GATEWAY` is `sessions`, `AGENT_GATEWAY_FALLBACK_EXIT` is not set to a text, and the argv has `--recipe` or makes a [command ride](glossary.md#command-ride) that the dispatch run takes. It takes one whose `--run` text is not empty or blank, whose `--task`, when passed, is `canary-…`, `retro-…` or `capture-codex-…` or starts with `adhoc`, and for which neither `RETRO_GH_SECRET` nor `RETRO_PG_SECRET` is set to a text; an entry canary (`AGENT_GATEWAY_CANARY`) is selected like any other, and so is a launch whose caller token is minted (`AGENT_GATEWAY_CALLER_SA`). Every other launch gets the old one, whatever the flag says. A wrapper that sets a fallback exit waits for a code the launch run never gives; and any other `--run` is one the dispatch run refuses ([LAUNCH-DISPATCH-RUN](dispatch-run.md#launch-dispatch-run)) and the old launcher makes. Not taken: selecting what the dispatch run refuses, which stops the platform's retro on the day of the flip; and keeping the command rides out until a live pair of one was compared — the shadow compares what can be selected, so it would never make that pair. The flip did not wait for one: the ruling above waived it. What a claim declares is not looked at here: a repo whose claim has an image volume is selected, and its ride is asked of its registry as [LAUNCH-CARD-FACTS](context.md#launch-card-facts) says (the list at the end of the next section). The caller asks only for a ride whose stack is in the `/sessions` set, a check it has made before.

Unverified — no row: a command ride whose `--task` is `retro-…`, `capture-codex-…` or starts with `adhoc`; a launch that cannot be selected, with the default line at `0` and the flag unset; a `--recipe` launch with `AGENT_GATEWAY_CANARY`; an empty `--run` text; an empty `--task`; `--run` with a task `pr-<N>` or `research-<N>-<slug>`; `RETRO_PG_SECRET`; an argv with both `--recipe` and `--run`, which either launcher refuses with exit 2; that the caller's own shell keeps its `KUBECONFIG` and `PATH` (it has a case and no row).

`launch_island_ride` takes the place of the calling shell with the launch run ([LAUNCH-DISPATCH-WHOLE](launch-run.md#launch-dispatch-whole)), `python3 -m launch.launch_run --checkout <the checkout the glue stands in> -- <launcher argv…>`, `python3` from `PATH`, in the caller's environment as it is exported, but for `KUBECONFIG` and `PATH` as the next paragraph says. ⚖ It does not return: a signal then reaches the launch run itself, and its exit code is the launcher's. Not taken: a call that returns the code — a shell that waits for a child holds a `SIGTERM` back until the child ends, and the ride would lose its orderly stop. The caller calls it before it has asked the gateway for anything.

⚖ **The cluster the island's runs talk to is the old launcher's.** Where the checkout the glue stands in has a file `tofu/kubeconfig`, the glue starts each run, the launch run and the shadow's, and makes its own `kubectl` call, with `KUBECONFIG` set to that file, whatever it was; without the file `KUBECONFIG` stays the caller's. Where there is no `kubectl` on `PATH`, with or without that file, they get `.devbox/nix/profile/default/bin` of the checkout at the end of `PATH`. A pod's checkout has no such file and its image has `kubectl`, so nothing changes there. The caller's own shell keeps its values. Not taken: a `--kubeconfig` on every call of the island, for the sake of the one place that has the file; and the caller's `KUBECONFIG` first, under which the island's pod could go to another cluster than the old launcher's.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### Whose launcher does a ride get?

Legend: every row has `AGENT_GATEWAY=sessions` and the argv `homelab --task issue-42 --recipe .agents/fix.yaml`, except as `ride` says (`—` = as it is). `default line` = the value of `LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT` in the file; `flag` = `LAUNCH_ISLAND_RIDE_FALLBACK`; `other flags` = the admission's and the card's, `LAUNCH_ISLAND_FALLBACK` and `LAUNCH_ISLAND_CARD_FALLBACK`.

| description | world | default line | flag | other flags | ride | impl? |
|---|---|---|---|---|---|---|
| reverted-default-old | launcher-vars | 1 | unset | unset | — | old |
| shipped-default-new ⚖ | launcher-vars | 0 | unset | unset | — | new |
| empty-is-default | launcher-vars | 0 | empty | unset | — | new |
| zero-new | launcher-vars | 1 | `0` | unset | — | new |
| one-old | launcher-vars | 0 | `1` | unset | — | old |
| other-value-old ⚖ | launcher-vars | 0 | `no` | unset | — | old |
| the-other-members-flags-do-not-flip-it ⚖ | launcher-vars | 1 | unset | both `0` | — | old |
| a-ride-of-the-old-path ⚖ | launcher-vars | 1 | `0` | unset | `AGENT_GATEWAY` is unset | old |
| a-command-for-an-issue ⚖ | launcher-vars | 1 | `0` | unset | `--run x` in the place of `--recipe .agents/fix.yaml` | old |
| a-command-of-its-own ⚖ | launcher-vars | 1 | `0` | unset | `--run x` in the place of `--task issue-42 --recipe .agents/fix.yaml` | new |
| a-command-with-a-task-of-no-form ⚖ | launcher-vars | 1 | `0` | unset | `--task drill-x --run x` in the place of `--task issue-42 --recipe .agents/fix.yaml` | old |
| a-blank-command ⚖ | launcher-vars | 1 | `0` | unset | `--run ' '` in the place of `--task issue-42 --recipe .agents/fix.yaml` | old |
| a-command-whose-pod-needs-a-secret ⚖ | launcher-vars | 1 | `0` | unset | `--task retro-r12 --run x` in the place of `--task issue-42 --recipe .agents/fix.yaml`, and `RETRO_GH_SECRET=retro-git` | old |
| an-interactive-ride ⚖ | launcher-vars | 1 | `0` | unset | no `--recipe` | old |
| a-wrapper-with-a-fallback ⚖ | launcher-vars | 1 | `0` | unset | `AGENT_GATEWAY_FALLBACK_EXIT=75` | old |
| an-empty-fallback-is-none ⚖ | launcher-vars | 1 | `0` | unset | `AGENT_GATEWAY_FALLBACK_EXIT=` | new |
| a-minted-caller ⚖ | launcher-vars | 1 | `0` | unset | `AGENT_GATEWAY_CALLER_SA=platform-agents/agentstack-loop` | new |
| an-entry-canary ⚖ | launcher-vars | 1 | `0` | unset | `--task canary-m --run x` in the place of `--task issue-42 --recipe .agents/fix.yaml`, and `AGENT_GATEWAY_CANARY=m@p` | new |

#### What does the launch run get?

Legend: every row calls `launch_island_ride homelab --task issue-42 --recipe .agents/fix.yaml`, with a command after it that writes `after` to stdout. `run` = the exit code of the launch run. `argv?` = what follows `python3 -m launch.launch_run`, `<checkout>` being the checkout the glue stands in. `rc?` = the exit code of the calling shell. `after?` = whether `after` was written.

| description | world | run | argv? | rc? | after? |
|---|---|---|---|---|---|
| the ride ran ⚖ | launcher-vars | 0 | `--checkout <checkout> -- homelab --task issue-42 --recipe .agents/fix.yaml` | 0 | no |
| a refusal keeps its code | launcher-vars | 3 | `--checkout <checkout> -- homelab --task issue-42 --recipe .agents/fix.yaml` | 3 | no |

#### Which cluster does the launch run talk to?

Legend: every row calls `launch_island_ride homelab --task issue-42 --recipe .agents/fix.yaml` from a glue whose checkout is `/c`. `file` = whether `/c/tofu/kubeconfig` is there. `kubectl` = whether a `kubectl` is on the caller's `PATH`, which is `/usr/bin:/bin` in every row. `KUBECONFIG` = the caller's value (`unset` = none). `KUBECONFIG?` and `PATH?` = what the launch run is started with.

| description | world | file | kubectl | KUBECONFIG | KUBECONFIG? | PATH? |
|---|---|---|---|---|---|---|
| the-jails-own ⚖ | launcher-vars | yes | no | unset | `/c/tofu/kubeconfig` | `/usr/bin:/bin:/c/.devbox/nix/profile/default/bin` |
| the-checkouts-file-wins ⚖ | launcher-vars | yes | yes | `/other` | `/c/tofu/kubeconfig` | `/usr/bin:/bin` |
| a-pod-keeps-what-it-has | launcher-vars | no | yes | `/other` | `/other` | `/usr/bin:/bin` |
| no-file-and-no-kubectl | launcher-vars | no | no | unset | unset | `/usr/bin:/bin:/c/.devbox/nix/profile/default/bin` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SWITCH-RIDE-SELECT.md"

</details>

### LAUNCH-SWITCH-RIDE-SHADOW

The old launcher calls `launch_island_ride_shadow` at one of two points, each after the gateway has given it a session: just before it creates its pod, with the old answer `pod` and a file that holds its manifest; or where it ends without one, with its exit code as the old answer and an empty word for the file. ⚖ A launch that ended before it had a session is not compared: no line and no report. Not taken: a plan with a made-up session; the admission has a shadow of its own, which compares those answers.

The glue writes the caller's `GW_*` outputs and the bind, `<the first argument>/agentstack-worker/$GW_POD`, to an admission file only its user can read, and starts the plan run ([LAUNCH-DISPATCH-PLAN](plan-run.md#launch-dispatch-plan)) on the caller's argv and exported environment, with `KUBECONFIG` and `PATH` as [LAUNCH-SWITCH-RIDE-SELECT](#launch-switch-ride-select) says. `GW_SESSION_TOKEN` is not among them. The old manifest is turned into JSON by `kubectl -n <the first argument> create --dry-run=client -o json -f -`, which creates nothing. `-n` is the namespace the old launcher creates its pod in, and `kubectl` writes it into a manifest that names none. The files the glue made are removed before it returns.

**Which launches are compared.** Those that LAUNCH-SWITCH-RIDE-SELECT could select if the flag were `0`; of any other the shadow says nothing.

**The comparison is by fact.** `outcome` is compared first: `pod` against a plan that ended as `planned`; an exit code against the plan's `EXIT`. When it differs, or the old answer is no pod, nothing else is compared. The other facts, in the order they are named:

- `name` — the pod's name and its namespace.
- `labels` — the labels and the annotations.
- `placement` — affinity, tolerations, node selector, runtime class and host aliases.
- `containers` — the names of the init containers and of the containers, and everything of each container but `agent`, its mounts apart.
- `image` — the image of `agent`.
- `env` — the variables of `agent`, by name.
- `mounts` — for each container each mount path, with what is mounted there and which other mount paths, of any container, mount the same volume. ⚖ A volume's name is not compared: only its source and who shares it. Not taken: the names, which only the manifest itself reads; and the source alone, under which two `emptyDir`s would pass for one.
- `files` — each file the command of `agent` writes by `printf '%s' '<base64>' | base64 -d > <path>`: its path and its text.
- `command` — the rest of that command, those writes taken out, as shell words and operators. ⚖ Quoting that does not change what the shell does is no difference (`master` = `'master'`). A quoted operator, glob, brace, `~`, `#`, `$` or backtick is not the bare one, and a word the shell expands (an unquoted or double-quoted `$` or backtick) is compared as it is written. A command with a here-document is compared as a text. Not taken: the words with their quotes dropped, under which `'$PATH'` would pass for `$PATH`.
- `other` — any field of the manifest that none of these names.

⚖ Two image references with a digest are equal when repository and digest are, whatever tag stands between. Not taken: the texts, which differ for one image. A list whose order carries no meaning (variables, mounts, tolerations) is compared without its order.

⚖ **Differences an island page has ruled are not counted.** The fact is named after the result as `ruled=<facts>`, the ruled facts comma-joined in the order above; any other difference in the same fact is counted, and the fact is then named in both lists. A difference ruled for one side only is counted when it is the other side that has it. Not taken: counting them, under which no ride would ever match; and leaving those facts out. They are:

- `labels`: `homelab.teststuff.net/subscription-session` and `homelab.teststuff.net/rail`, on the old pod only ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)).
- `placement`: in the affinity, the expression that keeps a ride off the avoided nodes — `kubernetes.io/hostname`, operator `NotIn` — on the island's pod only, and with it the affinity itself where it holds nothing else ([LAUNCH-PLACE-NODES](pod-place.md#launch-place-nodes)).
- `env`: `AGENT_REPORT_URL`, `AGENT_SESSION_KEY` and `OPENROUTER_KEY_HASH`, on the old pod only ([LAUNCH-SETUP-REPORT](pod-setup.md#launch-setup-report)); `OPENCODE_CONFIG`, on the old pod only, its value then being in the island's command, right before the harness's name, or on a command ride in an `export`; the value of `AGENT_DISPATCH_EPOCH`, a clock; and the value of `AGENT_TASK` where each side has an `adhoc-<stamp>`, for a launch without a `--task` is named by each launcher's own clock.
- `containers`: in the start script of `dind`, the lines that are a comment, and the path of `buildkitd.toml`: `/docker-run/buildkitd.toml` on the old side for `/run/buildkitd.toml` on the island's, which are one file ([LAUNCH-PLACE-DOCKER](pod-place.md#launch-place-docker)).
- `files`: in the recipe, `/tmp/fix-recipe.yaml`, three things. Blanks at the end of a line. A line that holds nothing, or nothing but `>`, blanks apart: the island ends the card with an empty line, and quotes a Goal's empty lines in another way ([LAUNCH-CARD-FACTS](context.md#launch-card-facts)). The card's base line, the one that starts with `- **Base branch: `. Whether a Goal's quote and the base are right is for the card's own shadow to say ([LAUNCH-CARD-SWITCH-SHADOW](card-switch.md#launch-card-switch-shadow)).
- `command`: `mkdir -p /work/context;`, on the old side only; `OPENCODE_CONFIG=/tmp/opencode-session.json`, on the island's only, right before the harness's name, or on a [command ride](glossary.md#command-ride) in an `export` of its own, with its `;`; on a command ride the frame around the caller's text, `{ <the text> ; } </dev/null` for the bare text, on the island's only, whatever text stands in it, the text itself being compared ([LAUNCH-POD-HARNESS-CMD](pod.md#launch-pod-harness-cmd)); and the text that pulls the ride's variables, where the old side has the caller's `GW_PULL_PRELUDE` and the island its own ([LAUNCH-POD-ENV-PULL](pod.md#launch-pod-env-pull)), which are two texts only while the old admission is selected.

⚖ What is ruled for a command ride is ruled on no other: the glue tells the comparison whether the launch has a `--run`, and on a recipe ride the frame and the `export` are counted. Not taken: ruling them by their form alone, which hides a recipe ride whose worker lost its standard input.

⚖ `GIT_CRED_BROKER_URL` is not on the list: an old launcher that could not reach the git broker gives its pod another address, and the island's would not. Not taken: ruling it, which would hide a launcher that has no way to the broker.

The result is one stderr line: `launch-shadow: ride repo=<the first argument> task=<task> result=match`, with ` ruled=<facts>` after it when there are ruled differences; or `result=differs facts=<the counted facts, comma-joined, in the order above>`, with ` ruled=<facts>` likewise, and then for each counted fact one line `launch-shadow: difference <fact> old=<text> new=<text>` (unverified — no row reads the texts; each is cut to its first 300 characters and is one line). A dispatch with no `--task` has `task=none`. ⚖ A plan run that ends without its last record is `result=no-plan`; an old manifest that cannot be read or turned into JSON is `result=unreadable`. Not taken: either as a difference — no two pods were compared. The plan run's lines are left out, for the old launcher printed its own. `LAUNCH_ISLAND_RIDE_SHADOW=0` turns the shadow off; any other value, or none, leaves it on.

A shadow adds at most 110 s to a launch: 60 s for the plan run, 10 s for `kubectl`, 10 s for the comparison and 10 s for each push, of which there are at most three. A plan run out of time is `no-plan`, either of the others `unreadable` (unverified — no row waits). One plan measured by hand took 9 s.

Unverified — no row: `task=none`; the label `homelab.teststuff.net/rail`, `OPENROUTER_KEY_HASH` and `OPENCODE_CONFIG` right before the harness's name; an `AGENT_TASK` that is an `adhoc-<stamp>` on one side only; blanks at a line's end; what the glue writes to the admission file, and that its files are removed (each has a case and no row); another value of the switch; the order of a list; the fact `placement` apart from the affinity; an answer file only its user can read; `KUBECONFIG` and `PATH` of the plan run and of the `kubectl` call (a case and no row).

**World:** `launcher-vars` — the row's cells are its whole condition.

#### What does a ride's shadow say?

Legend: every row is a ride LAUNCH-SWITCH-RIDE-SELECT could select, `homelab --task issue-42 --recipe .agents/fix.yaml`, whose caller has a session, except as `old` says and in the rows with `C` or `F`. A launch with `AGENT_GATEWAY_FALLBACK_EXIT` set to a text is one it cannot select. `P` = the manifest of a ride of `agent-homelab-issue-42-r1` in namespace `homelab`, whose command writes `/work/bin/pr-open` and `/tmp/fix-recipe.yaml`, sets `PR_OPEN_BASE='master'` and starts `claude`; whose recipe has the card's line `- **Base branch: a, NOT master.**`; whose `agent` has the one variable `AGENT_DISPATCH_EPOCH`; and which has no init container and no affinity. `S` = `P` with an init container `dind` whose start script is the line `exec dockerd` and, before it, `# a` and `echo x > /run/buildkitd.toml`. `C` = `P` whose whole command is `set +e; { echo x ; } 2>&1 | tee /tmp/run.log`, as the old launcher runs a caller's text; `F` = `C` whose command is `set +e; { { echo x ; } </dev/null ; } 2>&1 | tee /tmp/run.log`, as the island does. A row with `C` or `F` is the launch `homelab --task canary-m --run 'echo x'` with `AGENT_GATEWAY_CANARY=m@p`, except as `old` says. `kubectl` gives an old manifest as it is, with the namespace of the call where it has none. `old` = the old answer, and the old manifest by its change from `P` (`pod P` = it is `P`; a number = the old launcher ended with that exit code). `plan` = what the plan run leaves (`P` = `planned` with the manifest `P`; `refused 3` = `refused` with that `EXIT`, `deferred 0` likewise; `nothing` = no answer file). `result?` = the text of the `launch-shadow: ride …` line from `result=` on (`no line` = no line is printed). In every row the function returns 0.

| description | world | old | plan | result? |
|---|---|---|---|---|
| same-pod | launcher-vars | pod P | P | `result=match` |
| both-refuse-alike | launcher-vars | 3 | refused 3 | `result=match` |
| both-defer-alike | launcher-vars | 0 | deferred 0 | `result=match` |
| another-code | launcher-vars | 1 | refused 3 | `result=differs facts=outcome` |
| only-the-old-refuses | launcher-vars | 3 | P | `result=differs facts=outcome` |
| only-the-island-refuses | launcher-vars | pod P | refused 3 | `result=differs facts=outcome` |
| an-old-manifest-names-no-namespace | launcher-vars | pod P without its namespace | P | `result=match` |
| another-pod-name | launcher-vars | pod P named `agent-homelab-issue-42-r2` | P | `result=differs facts=name` |
| the-old-rail-labels ⚖ | launcher-vars | pod P with the label `homelab.teststuff.net/subscription-session: claude` | P | `result=match ruled=labels` |
| the-islands-avoided-nodes ⚖ | launcher-vars | pod P | P whose affinity requires `kubernetes.io/hostname` not in `wk-04` | `result=match ruled=placement` |
| the-avoided-nodes-beside-a-rule-both-have | launcher-vars | pod P whose affinity requires `homelab.io/cpu-avx2` in `true` | P whose affinity requires `homelab.io/cpu-avx2` in `true` and `kubernetes.io/hostname` not in `wk-04` | `result=match ruled=placement` |
| the-old-pod-avoids-a-node ⚖ | launcher-vars | pod P whose affinity requires `kubernetes.io/hostname` not in `wk-04` | P | `result=differs facts=placement` |
| another-node-rule-beside-the-avoided | launcher-vars | pod P | P whose affinity requires `homelab.io/cpu-avx2` in `true` and `kubernetes.io/hostname` not in `wk-04` | `result=differs facts=placement ruled=placement` |
| another-label-is-counted | launcher-vars | pod P with the label `x: y` | P | `result=differs facts=labels` |
| the-old-reporting-variables ⚖ | launcher-vars | pod P with the variables `AGENT_REPORT_URL` and `AGENT_SESSION_KEY` | P | `result=match ruled=env` |
| another-dispatch-second ⚖ | launcher-vars | pod P with another `AGENT_DISPATCH_EPOCH` | P | `result=match ruled=env` |
| a-variable-the-island-lacks | launcher-vars | pod P with the variable `X=1` and `AGENT_REPORT_URL` | P | `result=differs facts=env ruled=env` |
| a-reporting-variable-on-the-islands-side ⚖ | launcher-vars | pod P | P with the variable `AGENT_REPORT_URL` | `result=differs facts=env` |
| the-old-daemons-script ⚖ | launcher-vars | pod S whose script has `# b` for `# a` and `/docker-run/buildkitd.toml` for `/run/buildkitd.toml` | S | `result=match ruled=containers` |
| another-daemon-script | launcher-vars | pod S whose script has `echo y` for `echo x` | S | `result=differs facts=containers` |
| another-image | launcher-vars | pod P whose `agent` has the image `r/base:1` | P with the image `r/base:latest` | `result=differs facts=image` |
| one-digest-two-references ⚖ | launcher-vars | pod P with a volume `iv-process` at `/mnt/snippets` of the image `r/p@sha256:1` | P with a volume `specs-process` at `/mnt/snippets` of the image `r/p:v1@sha256:1` | `result=match` |
| another-digest | launcher-vars | pod P with a volume `v` at `/mnt/snippets` of the image `r/p@sha256:1` | P with a volume `v` at `/mnt/snippets` of the image `r/p@sha256:2` | `result=differs facts=mounts` |
| quotes-are-no-difference | launcher-vars | pod P whose command has `PR_OPEN_BASE=master` | P | `result=match` |
| a-shared-volume-is-not-two ⚖ | launcher-vars | pod S whose `agent` at `/docker-run` and `dind` at `/run` mount one `emptyDir` | S where they mount two `emptyDir`s | `result=differs facts=mounts` |
| a-quoted-dollar-is-no-variable ⚖ | launcher-vars | pod P whose command has `PR_OPEN_BASE=$PATH` | P whose command has `PR_OPEN_BASE='$PATH'` | `result=differs facts=command` |
| a-quoted-operator-is-no-operator ⚖ | launcher-vars | pod P whose command starts with `true ; ` | P whose command starts with `true ';' ` | `result=differs facts=command` |
| the-old-context-directory ⚖ | launcher-vars | pod P whose command has `mkdir -p /work/context;` before its first file | P | `result=match ruled=command` |
| another-base | launcher-vars | pod P whose command has `PR_OPEN_BASE='goal/1-x'` | P | `result=differs facts=command` |
| the-empty-line-after-the-card ⚖ | launcher-vars | pod P | P whose recipe has one more line, which is empty | `result=match ruled=files` |
| the-quoted-goals-empty-lines ⚖ | launcher-vars | pod P whose recipe has one more line `    >` | P whose recipe has two more lines `    > ` | `result=match ruled=files` |
| the-cards-base-line ⚖ | launcher-vars | pod P whose recipe has the line `- **Base branch: b, NOT master.**` for its base line | P | `result=match ruled=files` |
| the-old-admissions-pull-text ⚖ | launcher-vars | pod P whose command starts with `old-pull; `, which is the caller's `GW_PULL_PRELUDE` | P whose command starts with the island's own pull text | `result=match ruled=command` |
| another-recipe-line | launcher-vars | pod P | P whose recipe has one more line `x` | `result=differs facts=files` |
| another-pr-open | launcher-vars | pod P whose `/work/bin/pr-open` has one more line `  > ` | P | `result=differs facts=files` |
| a-counted-beside-a-ruled | launcher-vars | pod P with the variable `AGENT_REPORT_URL` and the label `x: y` | P | `result=differs facts=labels ruled=env` |
| another-deadline | launcher-vars | pod P with `activeDeadlineSeconds: 60` | P with `activeDeadlineSeconds: 14400` | `result=differs facts=other` |
| a-commands-closed-input ⚖ | launcher-vars | pod C | F | `result=match ruled=command` |
| another-text-in-the-frame | launcher-vars | pod C | F whose command has `echo y` for `echo x` | `result=differs facts=command ruled=command` |
| a-frame-on-the-old-side ⚖ | launcher-vars | pod F | C | `result=differs facts=command` |
| a-commands-opencode-config ⚖ | launcher-vars | pod C with the variable `OPENCODE_CONFIG=/tmp/opencode-session.json` | F whose command has `export OPENCODE_CONFIG=/tmp/opencode-session.json; ` right before `{ echo x ; }` | `result=match ruled=env,command` |
| a-frame-on-a-recipe-ride ⚖ | launcher-vars | pod C, and the launch is `homelab --task issue-42 --recipe .agents/fix.yaml` | F | `result=differs facts=command` |
| an-export-on-a-recipe-ride ⚖ | launcher-vars | pod C, and the launch is `homelab --task issue-42 --recipe .agents/fix.yaml` | C whose command has `export OPENCODE_CONFIG=/tmp/opencode-session.json; ` right before `echo x` | `result=differs facts=command` |
| two-clocks-name-one-launch ⚖ | launcher-vars | pod C with the variable `AGENT_TASK=adhoc-20261225T085018Z`, and the launch has no `--task` | F with the variable `AGENT_TASK=adhoc-20261225T085019Z` | `result=match ruled=env,command` |
| another-task | launcher-vars | pod C with the variable `AGENT_TASK=canary-m` | F with the variable `AGENT_TASK=canary-n` | `result=differs facts=env ruled=command` |
| no-plan ⚖ | launcher-vars | pod P | nothing | `result=no-plan` |
| the-old-manifest-is-no-yaml ⚖ | launcher-vars | pod, and `kubectl` exits 1 on the file | P | `result=unreadable` |
| no-session-no-comparison ⚖ | launcher-vars | 1, and `GW_SESSION_ID` is empty | P | no line |
| a-ride-the-island-cannot-make | launcher-vars | pod P, and `AGENT_GATEWAY_FALLBACK_EXIT=75` | P | no line |
| switched-off | launcher-vars | pod P with the label `x: y`; `LAUNCH_ISLAND_RIDE_SHADOW=0` | P | no line |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SWITCH-RIDE-SHADOW.md"

</details>

**What the flip changes that no shadow shows.** The island rules these, and the old launcher does otherwise. Whoever flips reads this list first.

- A pod has no `homelab.teststuff.net/subscription-session` label, by which the old proxy (deleted, #4822) counted subscription rides. ⚖ The lower count is accepted since the flip (PR #5495): the gateway holds the subscription's limits itself. Not taken: waiting until that count decides on no `/sessions` ride; and the label on the island's pod for a reader that retires with the old path (#4822).
- A ride of a repo whose claim declares an image volume has each entry the fence keeps asked of its registry as [LAUNCH-CARD-FACTS](context.md#launch-card-facts), "How an entry's registry is asked", says. `idp-system` is such a repo.
- No fall-back to the git broker for a pod without a credential ([LAUNCH-POD-CRED](pod.md#launch-pod-cred)), and no look at the transcript Secret before the create ([LAUNCH-SETUP-REPORT](pod-setup.md#launch-setup-report)).
- ⚖ `PF_CM_ORPHAN_AGE_S`, the age at which a left-over ConfigMap may be taken, cannot be set. Not taken: the variable; no caller sets it.
- ⚖ A branch that got commits after its PR merged is not looked for, and no comment names it. Not taken: the old launcher's look at the end of a ride — no issue of the organisation carries its comment, and a commit that comes after that look is missed either way.
- A `devbox.lock` with a placeholder path is not refused ([LAUNCH-DISPATCH-EXIT](dispatch.md#launch-dispatch-exit)).

⚖ The shadow ends at the pod's create. Nothing a launcher does after it is compared on a live ride: the follow, the class of the ride's end, the report, the release, another attempt, the ring. The flip did not wait for what #5021 asked in its place (the ruling of 2026-12-25): the first rides after it are read whole instead. Not taken: a comparison at each ride's end, called by the old launcher — a launcher that was killed makes none, and of the ends that are left nearly every one is clean.

### LAUNCH-SWITCH-RIDE-REPORT

Each run is reported to the Pushgateway by a `PUT` per group, at the address, with the bound and with the failure line of [LAUNCH-SWITCH-REPORT](switch-over.md#launch-switch-report). `<repo>` is the launcher's first argument, `none` when it is empty (unverified — no row). The timestamp gauges hold the Unix time of the push (unverified — no row fixes the clock).

- `/metrics/job/launch_island_member/member/ride/repo/<repo>`: `launch_island_ride_last_run_timestamp_seconds`, labelled `impl`. `launch_island_ride` pushes it with `impl="new"` before it starts the launch run; `launch_island_ride_shadow` pushes it with `impl="old"` for each launch it could compare (one that has a session: `GW_SESSION_ID` is not empty), whether or not the shadow is switched off (`LAUNCH_ISLAND_RIDE_SHADOW=0`). ⚖ It says who launched, never how it ended: the glue is gone by then. How the launch run ended is that run's own report ([LAUNCH-DISPATCH-WHOLE](launch-run.md#launch-dispatch-whole), "What it reports"), and a ride's end is told by its phases and its outcome ([outcome.md](outcome.md)). Not taken: an `erred` gauge in this group, which could only ever be 0.
- `/metrics/job/launch_island_member/member/ride-shadow/repo/<repo>`: `launch_island_ride_shadow_last_run_timestamp_seconds`, `launch_island_ride_shadow_differences` (the number of facts the result names after `facts=`; a fact after `ruled=` is not counted) and `launch_island_ride_shadow_uncompared` (1 for `no-plan` and `unreadable`, else 0). Pushed by a shadow that compared or tried to.
- `/metrics/job/launch_island_member/member/ride-shadow-miss/repo/<repo>`: `launch_island_ride_shadow_last_miss_timestamp_seconds`, pushed only by a shadow whose result is not `match`.

⚖ The gauges have names of their own, for the reason [LAUNCH-CARD-SWITCH-REPORT](card-switch.md#launch-card-switch-report) gives. Not taken: the admission's gauges with another `member`.

**World:** `launcher-vars` — the row's cells are its whole condition; the Pushgateway is a stand-in that records each request.

#### What does a ride push?

Legend: every row's argv starts `homelab`, so each group's path ends `/repo/homelab`. `run` = the function called and what the launch run or the comparison gave. `ride group?` = `impl`; `shadow group?` = differences and uncompared; `miss group?` = whether the third group is pushed; `—` = no push of that group.

| description | world | run | ride group? | shadow group? | miss group? |
|---|---|---|---|---|---|
| new-ride ⚖ | launcher-vars | `launch_island_ride`, the launch run exits 0 | new | — | — |
| new-refusal ⚖ | launcher-vars | `launch_island_ride`, the launch run exits 3 | new | — | — |
| shadow-match | launcher-vars | `launch_island_ride_shadow`, `result=match` | old | 0, 0 | — |
| shadow-match-with-a-ruled-fact ⚖ | launcher-vars | `launch_island_ride_shadow`, `result=match ruled=labels` | old | 0, 0 | — |
| shadow-two-facts-differ | launcher-vars | `launch_island_ride_shadow`, `result=differs facts=image,env` | old | 2, 0 | yes |
| shadow-no-plan | launcher-vars | `launch_island_ride_shadow`, `result=no-plan` | old | 0, 1 | yes |
| shadow-unreadable | launcher-vars | `launch_island_ride_shadow`, `result=unreadable` | old | 0, 1 | yes |
| shadow-switched-off | launcher-vars | `launch_island_ride_shadow`, `LAUNCH_ISLAND_RIDE_SHADOW=0` | old | — | — |
| no-session ⚖ | launcher-vars | `launch_island_ride_shadow`, `GW_SESSION_ID` is empty | — | — | — |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SWITCH-RIDE-REPORT.md"

</details>
