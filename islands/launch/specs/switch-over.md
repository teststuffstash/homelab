---
id: IF-SWITCH-OVER
use-cases: [UC-1]
schema: switch-over.schema.json
---
# The switch-over — which admission a launcher runs, and what each run reports

*Did the island's admission answer this call, and would it have answered as the old one did?* A launcher sources `islands/launch/bin/member.sh` and calls three functions. Which admission runs is one flag. While the old one runs, the island's is run beside it on the same call and answer, and sends the gateway nothing. What the admission itself decides is [admission.md](admission.md).

## Interface — the machine half

| requirement | schema path | function | returns |
|---|---|---|---|
| [LAUNCH-SWITCH-SELECT](#launch-switch-select) | `impl`, `admit`, `flag` | `launch_island_impl <gw_admit argv…>`, `launch_island_admit <gw_admit argv…>` | prints `new` or `old`; rc 0 · 1 · 2 · 3 |
| [LAUNCH-SWITCH-SHADOW](#launch-switch-shadow) | `shadow` | `launch_island_shadow <rc> <request file> <http status> <reply file> <gw_admit argv…>` | always 0 |
| [LAUNCH-SWITCH-REPORT](#launch-switch-report) | `launch_island_member`, `launch_island_shadow`, `test_variables` | — | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-SWITCH-SELECT](#launch-switch-select) | the flag and the run | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/switch/`, passing locally; nothing published) |
| [LAUNCH-SWITCH-SHADOW](#launch-switch-shadow) | the shadow run | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/switch/`, passing locally; nothing published) |
| [LAUNCH-SWITCH-REPORT](#launch-switch-report) | the report | 🚧 WIP → #5021 (its rows are cases in `islands/launch/tests/switch/`, passing locally; nothing published) |

### LAUNCH-SWITCH-SELECT

`launch_island_impl` takes the `gw_admit` argv of the call and prints which admission answers it. `LAUNCH_ISLAND_FALLBACK` set to `0` selects the island's; unset or empty takes the default, the line `LAUNCH_ISLAND_FALLBACK_DEFAULT=0` of `islands/launch/bin/member.sh`, which selects the island's. ⚖ Any other value selects the old one: a caller that sets the flag wants the fallback, so a mistyped value falls back. Not taken: only `1` falls back. The switch and its revert (`1`) are that one default line: each launcher pod clones master, so a change holds from the pod's next start.

⚖ Only a bound call (`--bind` with a value) is ever answered by the island's admission. An unbound call's answer holds the session token, and the shadow run never sees one, so no comparison stands behind it. Not taken: selecting every call at once. ⚖ With `AGENT_GATEWAY_CALLER_SA` set (a canary run from the jail, which mints its caller token with the admin kubeconfig) the old one answers. Not taken: a second mint in the island for a path no pod takes.

`launch_island_admit` runs the island's admission ([LAUNCH-ADMIT-HELPER](admission.md#launch-admit-helper), [LAUNCH-ADMIT-BOUND](admission.md#launch-admit-bound)) with the `python3` on `PATH` and returns its rc. It sets every `GW_*` output in the caller's shell, an output the admission did not give as the empty string, and the caller releases the session as it does today. The request goes to `AGENT_GATEWAY_URL`, by default `http://agent-gateway.agent-egress.svc.cluster.local:8080`; the caller token is read per request from `AGENT_GATEWAY_CALLER_TOKEN_FILE`, by default `/var/run/secrets/agent-gateway/token`, and is never on argv. An admission waits 20 s for its answer and a release 10 s (unverified — no row waits); no answer in that time is `gateway-unreachable`. A call with no caller token is rc 2, before any request. A reply that is not JSON is a fail-closed like any other that is no verdict: `gateway-http <status>: …` for a non-200, `gateway-http 200, unknown decision …` for a 200. ⚖ A redirect is not followed: it is a non-200, so the caller token goes to no address but the gateway's. Not taken: following it.

⚖ An admission process that ends without handing back its verdict is a fail-closed, whatever its exit code: rc 3 with `GW_DEFER_REASON=island-member-failed`, `GW_RETRY_AFTER=?`, and the stderr line `→ gateway(sessions): defer — [island-member-failed] retry_after=?s`. Python ends with 1 on an exception and 2 on a missing file, which are also the codes of a defer and a refusal, so the exit code alone says nothing. A session it was given before it ended is left to its TTL. Not taken: reading the exit code. Not taken: running the old admission in the same call, which hides the fault and may ask twice.

**World:** `launcher-vars` · the gateway seam, answered by a stand-in HTTP server.

#### Which admission answers a call?

Legend: world `launcher-vars` for every row. `default line` = the value of `LAUNCH_ISLAND_FALLBACK_DEFAULT` in the file. `flag` = `LAUNCH_ISLAND_FALLBACK`. `caller SA` = `AGENT_GATEWAY_CALLER_SA`. `call` = `bound` (`--stack platform --role worker --task issue-42 --round 1 --bind homelab/agentstack-worker/agent-homelab-issue-42-r1`) or `unbound` (`--stack platform --role responder --task t --env-file F`).

| description | world | default line | flag | caller SA | call | impl? |
|---|---|---|---|---|---|---|
| reverted-default-old | launcher-vars | 1 | unset | unset | bound | old |
| empty-is-default | launcher-vars | 0 | empty | unset | bound | new |
| zero-new | launcher-vars | 1 | `0` | unset | bound | new |
| shipped-default-new | launcher-vars | 0 | unset | unset | bound | new |
| one-old | launcher-vars | 0 | `1` | unset | bound | old |
| other-value-old ⚖ | launcher-vars | 0 | `no` | unset | bound | old |
| unbound-old ⚖ | launcher-vars | 0 | `0` | unset | unbound | old |
| jail-canary-old ⚖ | launcher-vars | 0 | `0` | `platform-agents/agentstack-loop` | bound | old |

#### What does the island's admission hand its caller?

Legend: every row is the `bound` call of the table above. `gateway` = what the stand-in does with `POST /sessions`: `the world` = answers the row's world. `token file` = whether `AGENT_GATEWAY_CALLER_TOKEN_FILE` names a file that holds a token. `outputs?` = the `GW_*` values that matter for the row; every other one is set and empty, except on rc 0, where the outputs are LAUNCH-ADMIT-HELPER's. `requests?` = every request the stand-in receives, in order.

| description | world | gateway | token file | rc? | outputs? | requests? |
|---|---|---|---|---|---|---|
| dispatch | gw-dispatch-bound | the world | yes | 0 | `GW_SESSION_ID=s-coord-1`, `GW_HARNESS=claude`, `GW_WIRE_MODEL=opus` | `POST /sessions` |
| defer | gw-defer | the world | yes | 1 | `GW_DEFER_REASON=rail-capacity`, `GW_RETRY_AFTER=120` | `POST /sessions` |
| http-503 | gw-error | the world | yes | 3 | `GW_DEFER_REASON` starts `gateway-http 503: `, `GW_RETRY_AFTER=?` | `POST /sessions` |
| no-listener | launcher-vars | nothing listens at the address | yes | 3 | `GW_DEFER_REASON=gateway-unreachable`, `GW_RETRY_AFTER=?` | none |
| redirect-not-followed ⚖ | launcher-vars | 302, `Location` = its own `/elsewhere` | yes | 3 | `GW_DEFER_REASON` starts `gateway-http 302`, `GW_RETRY_AFTER=?` | `POST /sessions` |
| unusable-released | gw-dispatch-bound | the world, `pull_url` naming session `s-other` | yes | 3 | `GW_DEFER_REASON=dispatch-unusable: pull_url`, `GW_RETRY_AFTER=?` | `POST /sessions`, `DELETE /sessions/s-coord-1` |
| no-caller-token | launcher-vars | not asked | no | 2 | none | none |
| reply-not-json | launcher-vars | 200, body `<html>` | yes | 3 | `GW_DEFER_REASON` starts `gateway-http 200, unknown decision`, `GW_RETRY_AFTER=?` | `POST /sessions` |
| ends-1-without-a-verdict ⚖ | launcher-vars | not asked; the `python3` on `PATH` exits 1 at once | yes | 3 | `GW_DEFER_REASON=island-member-failed`, `GW_RETRY_AFTER=?` | none |
| ends-2-without-a-verdict ⚖ | launcher-vars | not asked; the `python3` on `PATH` exits 2 at once | yes | 3 | `GW_DEFER_REASON=island-member-failed`, `GW_RETRY_AFTER=?` | none |
| ends-0-without-a-verdict ⚖ | launcher-vars | not asked; the `python3` on `PATH` exits 0 at once | yes | 3 | `GW_DEFER_REASON=island-member-failed`, `GW_RETRY_AFTER=?` | none |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SWITCH-SELECT.md"

</details>

### LAUNCH-SWITCH-SHADOW

After the old `gw_admit` has answered a bound call, its launcher calls `launch_island_shadow` with the old rc, a file holding the body it sent (an empty word when it sent none), the HTTP status it got (`000` for no answer), a file holding the reply, and the call's argv; the old `GW_*` outputs are read from the caller's shell. The island's admission runs on that argv, its transport answering from the status and the file and recording what it is asked. The shadow sends the gateway no request, reads no token and changes nothing in the caller's shell.

Compared are, in this order: `request` (the two bodies as JSON values; one side sending none and the other one is a difference) and `rc`. Only when both rcs are equal are outputs compared: on rc 0 `GW_SESSION_ID`, `GW_RAIL`, `GW_HARNESS`, `GW_MODEL`, `GW_WIRE_MODEL`, `GW_CONTEXT_TOKENS`, `GW_ENV_KEYS` and `GW_PULL_URL`; on rc 1 `GW_DEFER_REASON` and `GW_RETRY_AFTER`; on rc 3 the text of `GW_DEFER_REASON` before its first `:` or `,`; on rc 2 nothing. ⚖ Not compared: `GW_PULL_PRELUDE`, whose text the island writes its own way; `GW_EXPIRES_AT`, which no caller decides on; an output an rc leaves without meaning (the old helper keeps a refused answer's values: [LAUNCH-ADMIT-BOUND](admission.md#launch-admit-bound)); and the quoted envelope of a fail-closed. Not taken: every output on every rc, which reports a known difference on each refusal.

The result is one stderr line: `launch-shadow: admit stack=<stack> role=<role> task=<task> result=match`, or `result=differs fields=<the names, comma-joined, in the order above>`, then for each field one line `launch-shadow: difference <field> old=<value> new=<value>` (unverified — no row reads the values). ⚖ A shadow that cannot compare (a request file that is not JSON, a component that ends without a result, a file it cannot read, 10 s gone; the last two unverified — no row) says `result=unreadable` and nothing more. Not taken: counting it as a difference, which would send a reader to a disagreement nobody saw. A reply that is not JSON is an answer like any other: both sides fail closed on it. ⚖ An unbound call is not shadowed: no line and no report, because its reply holds the session token. `LAUNCH_ISLAND_SHADOW=0` turns the comparison off; any other value, or none, leaves it on (another value: unverified — no row).

**World:** the gateway seam's worlds, given as files.

#### What does a shadow run say?

Legend: `call` = the `bound` or `unbound` call of "Which admission answers a call?". `reply` = the status and body handed over: `the world` = the row's world, `none` = status `000` and an empty file. The old side holds what the component itself sends and answers for that call and reply, changed only as the `old side` cell says (`—` = unchanged). `result?` = the text of the `launch-shadow: admit …` line from `result=` on; `no line` = no line is printed. In every row the function returns 0 and the gateway's address receives no request.

| description | world | call | reply | old side | result? |
|---|---|---|---|---|---|
| same-dispatch | gw-dispatch-bound | bound | the world | — | `result=match` |
| same-defer | gw-defer | bound | the world | — | `result=match` |
| same-no-answer | launcher-vars | bound | none | — | `result=match` |
| request-differs | gw-dispatch-bound | bound | the world | the body also has `"harness": "claude"` | `result=differs fields=request` |
| output-differs | gw-dispatch-bound | bound | the world | `GW_WIRE_MODEL=claude/opus` | `result=differs fields=GW_WIRE_MODEL` |
| two-fields-differ | gw-dispatch-bound | bound | the world | the body also has `"harness": "claude"`; `GW_RAIL` empty | `result=differs fields=request,GW_RAIL` |
| rc-differs | gw-dispatch-bound | bound | the world | rc 3, `GW_DEFER_REASON=dispatch-unusable: model` | `result=differs fields=rc` |
| sent-nothing-differs | gw-dispatch-bound | bound | the world | no request was sent | `result=differs fields=request` |
| defer-output-differs | gw-defer | bound | the world | `GW_RETRY_AFTER=60` | `result=differs fields=GW_RETRY_AFTER` |
| fail-closed-cause-differs | gw-error | bound | the world | `GW_DEFER_REASON=gateway-unreachable` | `result=differs fields=GW_DEFER_REASON` |
| envelope-not-compared ⚖ | gw-error | bound | the world | `GW_DEFER_REASON=gateway-http 503: other text` | `result=match` |
| reply-not-json | launcher-vars | bound | status `200`, body `<html>` | `GW_DEFER_REASON=gateway-http 200, unknown decision ''` | `result=match` |
| refused-answer-kept ⚖ | gw-dispatch-bound | bound | the world, `pull_url` naming session `s-other` | `GW_MODEL=claude/opus` kept beside rc 3 | `result=match` |
| request-not-json ⚖ | gw-dispatch-bound | bound | the world | the request file holds `{` | `result=unreadable` |
| shadow-without-a-result ⚖ | gw-dispatch-bound | bound | the world; the `python3` on `PATH` exits 1 at once | — | `result=unreadable` |
| unbound-not-shadowed ⚖ | gw-dispatch-unbound | unbound | the world | — | no line |
| switched-off | gw-dispatch-bound | bound | the world | the body also has `"harness": "claude"`; `LAUNCH_ISLAND_SHADOW=0` | no line |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SWITCH-SHADOW.md"

</details>

### LAUNCH-SWITCH-REPORT

Three groups go to the Pushgateway, each by a `PUT`, which replaces the group, so it always holds the last push; `<stack>` and `<role>` are the call's, `none` when the argv gives none (unverified — no row). The functions push them, not the admission process, so a process that never started is reported too. The timestamp gauges hold the Unix time of the push (unverified — no row fixes the clock).

- `/metrics/job/launch_island_member/member/admit/stack/<stack>/role/<role>`: the gauges `launch_island_member_last_run_timestamp_seconds`, `launch_island_member_last_exit_code` and `launch_island_member_erred`, each labelled `impl`. `launch_island_admit` pushes it with `impl="new"`; for a bound call `launch_island_shadow` pushes it with `impl="old"` and the old rc, whether or not the comparison is switched off, so that a revert replaces the island's last run. ⚖ An old run is reported with erred 0 whatever its rc: the old admission's faults are its launcher's to report. Not taken: the island's rule for both, which the scan island uses.
- `/metrics/job/launch_island_member/member/admit-shadow/stack/<stack>/role/<role>`: the gauges `launch_island_shadow_last_run_timestamp_seconds`, `launch_island_shadow_differences` (the number of fields that differ) and `launch_island_shadow_unreadable` (1 or 0). `launch_island_shadow` pushes it when it compared or tried to.
- `/metrics/job/launch_island_member/member/admit-shadow-miss/stack/<stack>/role/<role>`: the gauge `launch_island_shadow_last_miss_timestamp_seconds`, pushed only by a comparison that differs or is unreadable. ⚖ A miss has a group of its own because a match that follows within one scrape replaces the group above, and the miss would never be read. Not taken: reading the last comparison's gauge over time.

⚖ An island run has erred when its rc is 2 or 3. A gateway that is down errs too, beside its own alert. Not taken: counting only an rc outside the four, which stays quiet on an island that refuses every usable answer. The alert `LaunchIslandMemberErred` (`argocd/resources/pushgateway/prometheusrule.yaml`) reads the first group. A ride the island's launcher takes ([LAUNCH-SWITCH-RIDE-SELECT](launcher-switch.md#launch-switch-ride-select)) calls neither function, so its admission is in no group and under no alert (unverified — no row).

The gateway is `AGENT_PUSHGATEWAY_URL`; set and empty turns the report off. Unset, it is `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091` in a pod, and nothing is pushed outside one. `LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT` replaces that address, and `LAUNCH_ISLAND_POD_NAMESPACE_FILE` replaces `/var/run/secrets/kubernetes.io/serviceaccount/namespace`, the file whose existence means "in a pod". A push is a report, never a gate: it is bounded to 10 s (unverified — no row waits), and one that fails is one stderr line, `launch-island: signal push failed` (unverified — no row reads the line), with the function's return code unchanged.

> **External:** MUST — [Prometheus Pushgateway v1.11.5 · README § PUT method](https://github.com/prometheus/pushgateway/blob/v1.11.5/README.md#put-method): a `PUT` replaces every metric of the group the URL names. In-repo: `islands/scan/specs/switch-over.md`, SCAN-SWITCH-REPORT.

**World:** the gateway seam's worlds; the Pushgateway is a stand-in that records each request and answers 200 unless the row says otherwise.

#### What does a run push?

Legend: every row is the `bound` call, so each group's path ends `/stack/platform/role/worker`. `run` = the function called and the rc it had to report. `Pushgateway` = `set` (`AGENT_PUSHGATEWAY_URL` names the stand-in), `default, in a pod` or `default, no pod` (it is unset, `LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT` names the stand-in, and the namespace file exists or not), `empty` (set and empty), `answers 500`. `member group?` = `impl`, exit code and erred; `shadow group?` = differences and unreadable; `miss group?` = whether the third group is pushed; `—` = no push of that group. `returns?` = the function's return code.

| description | world | run | Pushgateway | member group? | shadow group? | miss group? | returns? |
|---|---|---|---|---|---|---|---|
| new-dispatch | gw-dispatch-bound | `launch_island_admit`, rc 0 | set | new, 0, 0 | — | — | 0 |
| new-defer | gw-defer | `launch_island_admit`, rc 1 | set | new, 1, 0 | — | — | 1 |
| new-refused ⚖ | launcher-vars | `launch_island_admit` with no token file, rc 2 | set | new, 2, 1 | — | — | 2 |
| new-fail-closed ⚖ | gw-error | `launch_island_admit`, rc 3 | set | new, 3, 1 | — | — | 3 |
| new-without-a-verdict ⚖ | launcher-vars | `launch_island_admit`, the `python3` on `PATH` exits 1 at once | set | new, 3, 1 | — | — | 3 |
| shadow-match | gw-dispatch-bound | `launch_island_shadow`, old rc 0, a match | set | old, 0, 0 | 0, 0 | — | 0 |
| shadow-differs | gw-dispatch-bound | `launch_island_shadow`, old rc 0, `GW_WIRE_MODEL` differs | set | old, 0, 0 | 1, 0 | yes | 0 |
| shadow-unreadable | gw-dispatch-bound | `launch_island_shadow`, old rc 0, request file `{` | set | old, 0, 0 | 0, 1 | yes | 0 |
| shadow-without-a-result ⚖ | gw-dispatch-bound | `launch_island_shadow`, old rc 0, the `python3` on `PATH` exits 1 at once | set | old, 0, 0 | 0, 1 | yes | 0 |
| shadow-of-a-fail-closed ⚖ | gw-error | `launch_island_shadow`, old rc 3, a match | set | old, 3, 0 | 0, 0 | — | 0 |
| shadow-switched-off | gw-dispatch-bound | `launch_island_shadow`, old rc 0, `LAUNCH_ISLAND_SHADOW=0` | set | old, 0, 0 | — | — | 0 |
| default-in-a-pod | gw-dispatch-bound | `launch_island_admit`, rc 0 | default, in a pod | new, 0, 0 | — | — | 0 |
| default-outside-a-pod | gw-dispatch-bound | `launch_island_admit`, rc 0 | default, no pod | — | — | — | 0 |
| empty-turns-it-off | gw-dispatch-bound | `launch_island_admit`, rc 0 | empty | — | — | — | 0 |
| push-refused | gw-dispatch-bound | `launch_island_admit`, rc 0 | answers 500 | new, 0, 0 | — | — | 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-SWITCH-REPORT.md"

</details>
