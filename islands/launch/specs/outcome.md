---
id: IF-OUTCOME
use-cases: [UC-1]
schema: outcome.schema.json
---
# The ride's end — one class, reported where it is counted

*How did the ride end, and who needs to know?* When the launcher follows a headless ride to its
end, it reduces the end to one class, reports it to the gateway before releasing the session
([GW-SESSIONS-OUTCOME](../../../gateway/specs/endpoints/sessions.md#gw-sessions-outcome) owns
the vocabulary and the strike store), may re-admit the same round after a counted strike or an uncounted non-clean anthropic outcome, rings its
stack's doorbell, and publishes its two phase timings on the way. The contract is one typed outcome
per ride, to the one store that counts it
([context-and-autonomy.md §Interfaces](../../../docs/spikes/context-and-autonomy.md#interfaces-are-redrawn-at-the-cut-operator-2026-10-05),
"Observability"; ADR-103 (2)).

**A launcher that does not outlive its ride reports nothing.** In the cluster the launcher runs
inside a coordinator session's time-bounded shell and is often killed mid-follow (the `ride` phase
survived on 5 of 24 rides measured 2026-08-12). The gateway's reaper then ends the session
([GW-SESSIONS-LIVENESS](../../../gateway/specs/endpoints/sessions.md#gw-sessions-liveness)) with no
outcome and no strike from the launcher: the ⚑ gap of [LAUNCH-OUTCOME-GATEWAY](#launch-outcome-gateway). The late report of LAUNCH-OUTCOME-GATEWAY gives such a ride its outcome afterwards; no running pass calls it yet (#5130).

## Interface — the machine half

| requirement | schema path | written to |
|---|---|---|
| [LAUNCH-OUTCOME-CLASSIFY](#launch-outcome-classify) | `err_class` | — (the launcher's state) |
| [LAUNCH-OUTCOME-GATEWAY](#launch-outcome-gateway) | `gateway_outcome` | `POST /sessions/{id}/outcome`, then `DELETE /sessions/{id}`; a re-entry of the launcher; a late report: `GET /sessions?task=`, then `POST /sessions/{id}/outcome` |
| [LAUNCH-OUTCOME-DOORBELL](#launch-outcome-doorbell) | `doorbell` | `POST <loop webhook>/coordinate` |
| [LAUNCH-OUTCOME-PHASES](#launch-outcome-phases) | `run_phase` | the Pushgateway |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-OUTCOME-CLASSIFY](#launch-outcome-classify) | the class | `🚧 WIP → #5124 (the component, its rows as cases and the comparison with the replay family strike-quota-classifier: #5126; nothing published)` |
| [LAUNCH-OUTCOME-GATEWAY](#launch-outcome-gateway) | the class | `🚧 WIP → #5124 (the component, its rows as cases and the comparison with the replay family gateway-outcome: #5127; the 22 rows of "What a late report sends" are cases sourced from this page, passing locally against islands/launch/src/launch/late_report.py; nothing published) · ⚑ gap (2026-12-23, PR #5172 → work #5130): no outcome when the launcher does not outlive the ride — the late report is built, its rows cases that pass locally, and no running pass calls it` |
| [LAUNCH-OUTCOME-DOORBELL](#launch-outcome-doorbell) | signals | `🚧 WIP → #5124 (the component, its rows as cases and the comparison with the doorbell of the replay family strike-retry: #5128; nothing published)` |
| [LAUNCH-OUTCOME-PHASES](#launch-outcome-phases) | signals | `🚧 WIP → #5124 (the component, its rows as cases and the comparison with the replay family run-phase-metric: #5128; nothing published)` |

## The class

### LAUNCH-OUTCOME-CLASSIFY

A headless ride **has ended** when its log holds an `AGENT_RUN_STATS {…}` line, when its pod's phase is `Succeeded` or `Failed`, or when its pod is gone. ⚖ A launcher that stops following a ride that has not ended (the log stream failed and the follow deadline passed), or that finds no stats line and cannot read the pod, classifies nothing. Not taken: the old launcher's reading of the partial log, which calls a running ride `unknown`, a strike.

An ended ride is reduced to one **class** and one **kind**. The last stats line of the log decides when there is one; the pod and the log decide when there is none.

**With a stats line**, the first rule that matches:
1. `exit_status` is `clean` or `blocked-deliberate`: no class. A deliberate stop is the worker's decision, not a failure of the ride.
2. `exit_status` is `budget-403`: `error_class` `budget-exhausted-key` gives `budget-403-key`, `budget-exhausted-account` gives `budget-403-account`, `http-403-other` gives `http-403-other`, anything else `budget-403`.
3. `exit_status` is `failed` or `ci-failed`: `unknown`, whatever the `error_class`.
4. `error_class` is `harness-death`, `harness-fault`, `auth-storm`, `timeout`, `provider-5xx`, `no-pr`, `turn-cap` or `tool-loop`: that class.
5. `exit_status` is `harness-death`, `auth-storm` or `timeout`: that class. `no-artifact`: `no-pr`.
6. Anything else: `unknown`.

An `unknown` from a stats line is then read against the log, first match: the config line gives `harness-death`, the permission pair `harness-fault`, the server-error line `harness-death` (the three signatures are defined below).

⚖ The stats line's `strike_by_pod` is not read: a ride the pod's finalize step struck is classed as any other. Not taken: the old launcher's second mapping for such a ride, which takes `error_class` whole, so that `http-401-storm` reached the gateway as `unknown`, a strike on the model, where `auth-storm` is a strike on the cell.

**With no stats line**, the first rule that matches. A signature is a line of the log; case is ignored unless the rule says otherwise.
1. The pod's reason is `DeadlineExceeded`: `timeout`.
2. The `agent` container's terminated reason is `OOMKilled`: `oom`.
3. The pod's runtime class starts with `kata` (`kata` or `kata-docker`), the `agent` container's terminated reason is `Error`, and the `agent` container and the `dind` sidecar both ended with exit code 255: `oom`. On kata the pod's memory limit kills the VM process, not a container, so no `OOMKilled` is recorded and every container ends with 255 at once. A node reboot ends them with 255 too, with the reason `Unknown`: that is no match. ⚖ The signature is an inference: another death of the VM that records the same facts, a node-wide OOM or a hypervisor crash, also reads `oom` and so gets no automatic re-admission. Not taken: leaving the signature `unknown`, which re-admits the round into the same envelope that killed it.
4. The config line, `Configuration is invalid` or `Unrecognized key`: `harness-death`.
5. The permission pair, on harness `opencode` only, case kept: a line that starts `! permission requested: ` and ends its request with `; auto-rejecting`, and a line that starts `Error: The user rejected permission to use this specific tool call`. Terminal colour codes are ignored wherever they stand in the line; any other character before the text, a space too, is quoted text and no match: `harness-fault`.
6. On harness `goose` only, the code `-32602` with a space, `:`, `,` or the line's end after it, and no letter, digit, `_`, `-` or backtick before it; on any harness `EOF while parsing`, `response may have been truncated`, `context_length_exceeded` or `panicked at`: `harness-death`.
7. The server-error line, case kept: `"name": "UnknownError"` or `Unexpected server error`: `harness-death`.
8. `429` with `quota` or `limit` after it on the line; `monthly`, `limit` and `reached` in that order; or `rate limit exceeded`: `quota`.
9. `key limit exceeded` or `check your account with your provider to add more credits`: `budget-403-key`.
10. `insufficient credit`, `insufficient fund`, `402 payment`, `payment required` or `out of credit`: `budget-403-account`.
11. `insufficient quota`, `quota exceeded` or `budget exceeded`: `budget-403`.
12. On harness `goose` only, case kept: a line that starts `Warning: Response reached the model's output-token limit` with a next line that starts `You MUST call the final_output tool NOW`, the name with or without a quote character on each side: `turn-cap`.
13. Three or more lines that hold `authentication failed`, `401 unauthorized`, `403 forbidden`, `invalid api key` or `no auth credentials`: `auth-storm`.
14. `context deadline exceeded`, `request timed out` or `operation timed out`: `timeout`.
15. None of these: `unknown`.

**The kind.** No class is kind `none`. `budget-403-key` is a [key retry](glossary.md#key-retry). `budget-403` is `neither`: a budget ran out, which says nothing of the model or the cell. Every other class is a `strike` when the ride has no PR. When it has one, only `harness-death`, `harness-fault`, `auth-storm`, `timeout`, `quota`, `budget-403-account`, `http-403-other`, `turn-cap` and `oom` are strikes, and any other class is dropped: no class, kind `none`. A ride has a PR when its stats line names one (`pr_url`).

**World:** `launcher-vars`: the row's cells are the ride's whole end.

#### Has the ride ended

Legend: `stats` = whether the log holds a stats line; `pod` = the phase the pod read answers (`gone` = no such pod; `unreadable` = the read fails); `ended?` = whether the end is classified.

| description | world | stats | pod | ended? |
|---|---|---|---|---|
| a stats line while the pod still reads Running | launcher-vars | yes | Running | yes |
| a pod that failed without a stats line | launcher-vars | no | Failed | yes |
| a pod that succeeded without a stats line | launcher-vars | no | Succeeded | yes |
| a pod that is gone | launcher-vars | no | gone | yes |
| a launcher that gave up on a running pod ⚖ | launcher-vars | no | Running | no |
| a pod that cannot be read ⚖ | launcher-vars | no | unreadable | no |

#### What a stats line says

Legend: `pr` = whether the stats line names a PR; `exit_status`, `error_class` = its fields (`—` = empty); `log` = the log's other line or lines, joined by ` ⏎ ` (`—` = none that matters); `class?` = the class (`none` = no class); `kind?` = `strike`, `key retry`, `neither` or `none`.

| description | world | harness | pr | exit_status | error_class | log | class? | kind? |
|---|---|---|---|---|---|---|---|---|
| stats-clean | launcher-vars | opencode | yes | clean | — | — | none | none |
| stats-deliberate-stop ⚖ | launcher-vars | opencode | no | blocked-deliberate | worker-stop-report | — | none | none |
| stats-config-death | launcher-vars | opencode | no | failed | — | `Configuration is invalid: unknown key "experimental_enable_loop" in config file` | harness-death | strike |
| stats-harness-fault | launcher-vars | opencode | no | failed | — | `! permission requested: external_directory (/tmp/*); auto-rejecting` ⏎ `Error: The user rejected permission to use this specific tool call.` | harness-fault | strike |
| stats-provider-5xx | launcher-vars | opencode | no | failed | — | `"name": "UnknownError",` | harness-death | strike |
| stats-unknown | launcher-vars | opencode | no | failed | — | `Operation completed successfully` | unknown | strike |
| stats-unknown-with-pr | launcher-vars | opencode | yes | failed | — | `Operation completed successfully` | none | none |
| stats-failed-keeps-unknown ⚖ | launcher-vars | opencode | no | failed | timeout | — | unknown | strike |
| stats-harness-death-with-pr | launcher-vars | opencode | yes | harness-death | — | — | harness-death | strike |
| stats-truncation ⚖ | launcher-vars | goose | no | harness-death | goose-32602-truncation | — | harness-death | strike |
| stats-turn-cap | launcher-vars | goose | no | harness-death | turn-cap | — | turn-cap | strike |
| stats-auth-storm ⚖ | launcher-vars | goose | no | auth-storm | http-401-storm | — | auth-storm | strike |
| stats-timeout | launcher-vars | claude | no | timeout | timeout | — | timeout | strike |
| stats-tool-loop | launcher-vars | goose | no | no-artifact | tool-loop | — | tool-loop | strike |
| stats-no-artifact | launcher-vars | opencode | no | no-artifact | — | — | no-pr | strike |
| stats-budget-403-key | launcher-vars | claude | no | budget-403 | budget-exhausted-key | — | budget-403-key | key retry |
| stats-budget-403-account | launcher-vars | claude | no | budget-403 | budget-exhausted-account | — | budget-403-account | strike |
| stats-http-403-other-with-pr | launcher-vars | claude | yes | budget-403 | http-403-other | — | http-403-other | strike |
| stats-budget-403-residual | launcher-vars | claude | no | budget-403 | insufficient-quota | — | budget-403 | neither |

#### What the pod and the log say

Legend: the log holds no stats line, so the ride has no PR. `pod_reason`, `agent_reason` = the pod's reason and the `agent` container's terminated reason (`—` = none); `agent_exit`, `dind_exit` = the `agent` container's and the `dind` sidecar's exit codes, `runtime` = the pod's runtime class (`—` = none); `class?`, `kind?` as above; `log` = the log's lines joined by ` ⏎ ` (`—` in `log` = an empty log: no line at all, not "none that matters"); `␠␠` at a line's start = two spaces.

| description | world | harness | pod_reason | agent_reason | agent_exit | dind_exit | runtime | log | class? | kind? |
|---|---|---|---|---|---|---|---|---|---|---|
| rawlog-deadline-first | launcher-vars | opencode | DeadlineExceeded | — | — | — | — | `Configuration is invalid: unknown key "enable_new_pipeline" in config file` | timeout | strike |
| rawlog-oomkilled-outranks-log | launcher-vars | opencode | — | OOMKilled | — | — | — | `Error code 429: Rate limit exceeded` | oom | strike |
| rawlog-agent-error-not-oom | launcher-vars | opencode | — | Error | — | — | — | `> build · minimax-m3.1-flash` | unknown | strike |
| rawlog-kata-vm-kill ⚖ | launcher-vars | opencode | — | Error | 255 | 255 | kata | `Error code 429: Rate limit exceeded` | oom | strike |
| rawlog-kata-docker-vm-kill | launcher-vars | opencode | — | Error | 255 | 255 | kata-docker | `$ cd /work/repo && devbox run diff-ci` | oom | strike |
| rawlog-kata-agent-255-only | launcher-vars | opencode | — | Error | 255 | 0 | kata | `$ cd /work/repo && devbox run diff-ci` | unknown | strike |
| rawlog-runc-both-255 | launcher-vars | opencode | — | Error | 255 | 255 | — | `$ cd /work/repo && devbox run diff-ci` | unknown | strike |
| rawlog-kata-node-reboot | launcher-vars | opencode | — | Unknown | 255 | 255 | kata | `$ cd /work/repo && devbox run diff-ci` | unknown | strike |
| rawlog-config-death | launcher-vars | opencode | — | — | — | — | — | `Unrecognized key "loop_max_retries" in config file` | harness-death | strike |
| rawlog-harness-fault | launcher-vars | opencode | — | — | — | — | — | `! permission requested: external_directory (/tmp/*); auto-rejecting` ⏎ `Error: The user rejected permission to use this specific tool call.` | harness-fault | strike |
| rawlog-harness-fault-content-echo | launcher-vars | opencode | — | — | — | — | — | `␠␠! permission requested: external_directory (/tmp/*); auto-rejecting` ⏎ `␠␠Error: The user rejected permission to use this specific tool call.` | unknown | strike |
| rawlog-harness-fault-goose-harness | launcher-vars | goose | — | — | — | — | — | `! permission requested: external_directory (/tmp/*); auto-rejecting` ⏎ `Error: The user rejected permission to use this specific tool call.` | unknown | strike |
| rawlog-32602-goose | launcher-vars | goose | — | — | — | — | — | `-32602: Could not interpret tool use parameters` | harness-death | strike |
| rawlog-32602-claude-harness | launcher-vars | claude | — | — | — | — | — | `-32602: Could not interpret tool use parameters` | unknown | strike |
| rawlog-32602-content-echo-goose | launcher-vars | goose | — | — | — | — | — | `the class goose-32602-truncation in a test` | unknown | strike |
| rawlog-truncated-any-harness | launcher-vars | claude | — | — | — | — | — | `response may have been truncated` | harness-death | strike |
| rawlog-provider-5xx | launcher-vars | opencode | — | — | — | — | — | `"name": "UnknownError",` | harness-death | strike |
| rawlog-quota | launcher-vars | opencode | — | — | — | — | — | `Error code 429: Rate limit exceeded` | quota | strike |
| rawlog-budget-403-key | launcher-vars | opencode | — | — | — | — | — | `Error: API key limit exceeded for this session` ⏎ `Request failed: 403 Forbidden` | budget-403-key | key retry |
| rawlog-add-more-credits | launcher-vars | goose | — | — | — | — | — | `warning: Please check your account with your provider to add more credits, then resend your message to continue.` | budget-403-key | key retry |
| rawlog-budget-403-account | launcher-vars | opencode | — | — | — | — | — | `Error: insufficient credit to complete the request` | budget-403-account | strike |
| rawlog-budget-403-residual | launcher-vars | opencode | — | — | — | — | — | `Error: insufficient quota for this request` | budget-403 | neither |
| rawlog-output-token-cap | launcher-vars | goose | — | — | — | — | — | `Warning: Response reached the model's output-token limit and may be incomplete.` ⏎ `You MUST call the final_output tool NOW with the final output for the user.` | turn-cap | strike |
| rawlog-output-token-cap-claude-harness | launcher-vars | claude | — | — | — | — | — | `Warning: Response reached the model's output-token limit and may be incomplete.` ⏎ `You MUST call the final_output tool NOW with the final output for the user.` | unknown | strike |
| rawlog-output-token-content-echo | launcher-vars | goose | — | — | — | — | — | `Warning: Response reached the model's output-token limit` ⏎ `Now implementing the fix.` | unknown | strike |
| rawlog-auth-storm | launcher-vars | opencode | — | — | — | — | — | `401 Unauthorized` ⏎ `401 Unauthorized` ⏎ `403 Forbidden` | auth-storm | strike |
| rawlog-two-auth-failures | launcher-vars | opencode | — | — | — | — | — | `401 Unauthorized` ⏎ `401 Unauthorized` | unknown | strike |
| rawlog-timeout | launcher-vars | opencode | — | — | — | — | — | `context deadline exceeded` | timeout | strike |
| rawlog-empty | launcher-vars | opencode | — | — | — | — | — | — | unknown | strike |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-OUTCOME-CLASSIFY.md"

</details>

### LAUNCH-OUTCOME-GATEWAY

An ended ride's class becomes at most **one** outcome in the supplier's vocabulary, sent as `POST /sessions/{id}/outcome` to the gateway base of the admission with a fresh caller token. Then the session is released, whether or not an outcome was sent or accepted, by the exit rule of [LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher): the launcher reads its pod, and sends one `DELETE /sessions/{id}` when the pod is `Succeeded`, `Failed` or gone. On any other phase, or a pod it cannot read, it releases nothing: a stats line ends the ride, but its pod may still run, and a session is not cut while its pod does (operator ruling, #3895). A late report (below) releases nothing: its session has ended.

**A tasked ride** (`issue-*`, `pr-*`):
- kind `none` reports `clean`, with the subclass `worker-stop-report` when the stats line says `blocked-deliberate`;
- a strike reports its class when it is `harness-death`, `harness-fault`, `auth-storm`, `timeout`, `provider-5xx`, `no-pr`, `unknown`, `turn-cap` or `tool-loop`; `quota` reports `harness-gave-up`; every other class reports `unknown`;
- a key retry reports nothing. ⚖ Kind `neither` reports nothing either: a budget that ran out is no fact about the model or the cell. Not taken: the old launcher's `clean`, which refutes the task's strikes on a ride that did not do its job.

A strike's `subclass` is the stats line's `error_class` when it has one, else the ride's own class; it is left out when it equals the class sent.

**An untasked ride** is read from its stats line only; the pod's phase is no witness, since a pod whose harness failed still ends `Succeeded`. It reports `clean` when the stats line says `exit_status: clean`, and nothing otherwise: an untasked ride's key is its own (`adhoc-<stamp>`), so a strike there would steer no later ride. An **entry canary** (a ride launched with `AGENT_GATEWAY_CANARY`) has a key, `canary-<cell>`, that names its cell, so its stats line is reported as a tasked ride's is, a strike included. ⚖ Two rulings, each departing from a rule named here. (1) A canary's strike is reported with the class and subclass a tasked ride's strike has (harness-death stays harness-death, per outcome.schema.json), which reverses the rule above that an untasked ride reports `clean` or nothing; only a key retry (`budget-403-key`) or kind `neither` (`budget-403`) reports `unknown`, with the subclass a strike would have, so that every stats line of a canary is a verdict on its cell, as in the old launcher (PR #5107). Not taken: reporting nothing, as for any other untasked ride, which leaves the cell a candidate to be tried again at each refresh; and, for a key retry or kind `neither`, reporting nothing as a tasked ride does. (2) A canary with no stats line sends only the release, as any untasked ride does and unlike a tasked ride: with no stats line nothing says the cell failed (the harness may never have written one), so a strike would charge the cell for an absent witness. Not taken: reporting a strike, as a tasked ride with no stats line does; the cost accepted is that the cell stays a candidate to be tried again at each refresh.

Rounds are not outcomes: a `CHANGES_REQUESTED` or a red CI on the change is the scan's round, never sent (GW-SESSIONS-OUTCOME, "Rounds ≠ strikes"). A report the gateway does not accept prints one `WARN` line (the line: unverified, no row), is not sent again, and counts nothing. The session's row is not read back: only the old router's report used it.

**A ride that has not ended** ([LAUNCH-OUTCOME-CLASSIFY](#launch-outcome-classify)) sends nothing here. ⚖ Its session is left to the exit rule of [LAUNCH-ADMIT-LAUNCHER](admission.md#launch-admit-launcher).

A launcher that holds no session — the admission was off, or gave none — sends nothing, neither an outcome nor a release, and does not run itself again.

**Re-admission.** The launcher runs itself again with its original arguments and `AGENT_GATEWAY_ATTEMPT` = attempt + 1, and exits with that run's code, when all five hold: the gateway's answer counted a strike — ⚖ or the ride is on rail `anthropic`, its reported class is not `clean` and its outcome request succeeded with `strike` null (a refused model id, or a last relayed answer of 429: the gateway holds that cell and counts nothing, so the ride is spent and the next admission meets the cooled cell; not on the opencode rail, where a strike-free non-clean outcome is the backing-off no-verdict case) —, the ride is tasked, its pod is `Succeeded`, `Failed` or gone, its [salvage verdict](glossary.md#salvage-verdict) is `none`, and the attempt is at most `AGENT_GATEWAY_AUTO_ATTEMPTS` (default 2; another value: unverified, no row). It is the same round, and the gateway's walk skips the struck cell ([GW-SESSIONS-RETRY](../../../gateway/specs/endpoints/sessions.md#gw-sessions-retry)). Otherwise, after a counted strike or such an uncounted anthropic outcome, one line names the condition that failed and the coordinator decides. The salvage verdict is `unknown` for class `oom`; else `resumable` when the stats line names a `salvaged_branch` or says `salvage_undetermined` (the second: unverified, no row), or the ride had a `--work-branch`; else `none`. ⚖ A pod that has not ended blocks the re-admission because the next attempt of the round takes the same pod name. Not taken: waiting here for the pod to end, which is the launcher's own process to do before it reads the pod.

The classes the launcher never sends (`no-verdict`, `wrong-verdict`, `invented-findings`, `repetition`, `stream-incomplete`, `refused`) are a reviewer's, a judge's or the gateway's own.

**The late report.** A ride whose launcher did not outlive it has a session the gateway ended and no outcome. A late report gives it one afterwards. For one ended ride — its task key, its pod's name, its harness, its log (the text its caller read, or none) and its pod read — it lists the task's sessions, `GET /sessions?task=<task>` at the gateway base with a fresh caller token, picks the ride's session, and sends that session the one `POST /sessions/{id}/outcome` a tasked ride's end gives above: the same class, the same subclass, and nothing for a key retry or kind `neither`. The supplier takes an outcome for 86 400 s after a session's release or expiry from the caller that admitted it, and lists to a caller the sessions it admitted ([GW-SESSIONS-OUTCOME](../../../gateway/specs/endpoints/sessions.md#gw-sessions-outcome), [GW-SESSIONS-AUTH](../../../gateway/specs/endpoints/sessions.md#gw-sessions-auth)), so a late report runs under the identity of the launcher that admitted the ride.

**The ride's session** is, of the listed sessions whose `bind.pod` is the ride's pod name, ⚖ the one listed last, which the supplier's order makes the one created last. A dispatch of the same round that starts again at attempt 1 takes the same pod name, and the gateway admits it as new ([GW-SESSIONS-RETRY](../../../gateway/specs/endpoints/sessions.md#gw-sessions-retry)); the pod now under that name, whose log the late report is given, is the one the later launcher made. Not taken: the highest `attempt`, which picks an earlier dispatch's attempt 2 over the later dispatch's attempt 1; and the first listed, which gives the earlier ride the class of the later one's log. ⚖ The attempts of one round share one pod name ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)), and the pod a late report reads is the last attempt's; the launcher that ran itself again reported each earlier one. Not taken: every such session that has no outcome, which gives an earlier attempt the class of a later attempt's log.

A late report sends nothing when:
- the list read fails, or no listed session is the ride's;
- the session's `outcome` is not null: the launcher or a judge has reported;
- ⚖ the session's `state` is `active`: its launcher may still follow the ride and report. Not taken: a report on an active session, which races that launcher — the second reporter, with another class, is refused with 409 `outcome-conflict`;
- ⚖ the session's `release_reason` is `released` or `superseded`: a launcher released it itself, after its own report, so no outcome there is a report the rule above keeps silent or one the gateway did not accept, which is not sent again; and a superseded session is a re-admission's. So a late report is for a session whose `release_reason` is `pod-gone` and for one whose `state` is `expired` and whose `release_reason` is null;
- the ride has not ended ([LAUNCH-OUTCOME-CLASSIFY](#launch-outcome-classify));
- ⚖ it is handed no log — the pod is gone, or its caller's log read failed. Not taken: the `unknown` strike LAUNCH-OUTCOME-CLASSIFY gives an empty log, which would charge the model for a log the late reader came too late for. A log that was read and holds no line, from a pod that is still there and has ended, is not that case: it is the empty log the launcher would have read, and is reported as the rule above reports it, `unknown`;
- ⚖ the ride is untasked, an entry canary included. Not taken: a canary's late report as its stats line is reported above; the cost accepted is that of a canary with no stats line, a cell tried again at the next refresh.

⚖ Unlike the launcher's report, a late report is followed by no release and no re-admission: it sends no `DELETE` — the session has ended — and runs nothing again, since no launcher is left to run itself and the scan may have dispatched the task since; the strike it counts steers that dispatch ([GW-SESSIONS-RETRY](../../../gateway/specs/endpoints/sessions.md#gw-sessions-retry)). Not taken: a re-admission from the late report, a second ride of a round the scan may already be riding. A late report the gateway does not accept prints the one `WARN` line the launcher's report prints there and is not sent again; a list read that fails prints one `WARN` line too (the text of either line: unverified, no row).

**World:** each row's `world` is the gateway's answer to the report; `launcher-vars` = the row sends no report. The session is `0123abcd` unless the row says it holds none. The pod read after the report answers `Succeeded` unless the row names another phase. In "What a late report sends" the answer of the list read is the row's own input, its `sessions` cell, the session is the one that cell names, and no pod read follows the report.

#### What is sent, and whether the round is tried again

Legend: `task` = the ride's task key (`canary-x` = an entry canary); `end` = how the ride ended: the class with its kind, and what the stats line says where that decides (`no stats line` = the log holds none; every other cell has one unless it says so; `the launcher holds no session` = the ride was launched with none; `rail anthropic` = the admission's rail is anthropic, else it states none); `salvage`, `attempt` = the verdict, which the `end` cell's facts give, and the attempt counter; `sent?` = the requests, in order (`POST {…}` = the outcome body, `DELETE` = the release, `nothing`); `again?` = `attempt n` = the launcher runs itself again at that attempt, else `no`, with the condition that failed after a counted strike (or an uncounted anthropic outcome).

| description | world | task | end | salvage | attempt | sent? | again? |
|---|---|---|---|---|---|---|---|
| off | launcher-vars | issue-42 | the launcher holds no session | none | 1 | nothing | no |
| tasked-clean | gw-outcome-clean | issue-42 | no class, `exit_status: clean` | none | 1 | `POST {class: clean}`, `DELETE` | no |
| deliberate-stop ⚖ | gw-outcome-clean | issue-42 | no class, `exit_status: blocked-deliberate` | none | 1 | `POST {class: clean, subclass: worker-stop-report}`, `DELETE` | no |
| tasked-strike-retry | gw-outcome-strike | issue-42 | `harness-death`, strike, no stats line | none | 1 | `POST {class: harness-death}`, `DELETE` | attempt 2 |
| strike-at-attempt-2 | gw-outcome-strike | issue-42 | `harness-death`, strike, no stats line | none | 2 | `POST {class: harness-death}`, `DELETE` | attempt 3 |
| strike-pod-still-running ⚖ | gw-outcome-strike | issue-42 | `harness-death`, strike, `exit_status: harness-death`; the pod reads `Running` | none | 1 | `POST {class: harness-death}` | no: the pod has not ended |
| failed-with-a-pr | gw-outcome-clean | issue-42 | no class, `exit_status: failed`, `pr_url` named | none | 1 | `POST {class: clean}`, `DELETE` | no |
| budget-account | gw-outcome-strike | issue-42 | `budget-403-account`, strike, `error_class: budget-exhausted-account` | none | 1 | `POST {class: unknown, subclass: budget-exhausted-account}`, `DELETE` | attempt 2 |
| tasked-cap-reached | gw-outcome-strike | issue-42 | `harness-death`, strike, no stats line | none | 3 | `POST {class: harness-death}`, `DELETE` | no: the attempt cap |
| subclass-from-stats ⚖ | gw-outcome-strike | issue-42 | `harness-death`, strike, `error_class: goose-32602-truncation` | none | 1 | `POST {class: harness-death, subclass: goose-32602-truncation}`, `DELETE` | attempt 2 |
| tasked-salvage | gw-outcome-strike | issue-42 | `harness-death`, strike, no stats line, `--work-branch` set | resumable | 1 | `POST {class: harness-death}`, `DELETE` | no: the salvage verdict |
| salvaged-branch | gw-outcome-strike | issue-42 | `harness-death`, strike, `exit_status: harness-death`, a `salvaged_branch` named | resumable | 1 | `POST {class: harness-death}`, `DELETE` | no: the salvage verdict |
| harness-fault | gw-outcome-strike | issue-42 | `harness-fault`, strike, no stats line | none | 1 | `POST {class: harness-fault}`, `DELETE` | attempt 2 |
| quota-gave-up ⚖ | gw-outcome-strike | issue-42 | `quota`, strike, no stats line | none | 1 | `POST {class: harness-gave-up, subclass: quota}`, `DELETE` | attempt 2 |
| oom-no-readmit ⚖ | gw-outcome-strike | issue-42 | `oom`, strike, no stats line | unknown | 1 | `POST {class: unknown, subclass: oom}`, `DELETE` | no: the salvage verdict |
| a strike the gateway did not count ⚖ | gw-outcome-uncounted | issue-42 | `quota`, strike, no stats line | none | 1 | `POST {class: harness-gave-up, subclass: quota}`, `DELETE` | no |
| anthropic-nostrike-retry ⚖ | gw-outcome-uncounted | issue-42 | `harness-death`, strike, no stats line, rail anthropic | none | 1 | `POST {class: harness-death}`, `DELETE` | attempt 2 |
| anthropic-nostrike-cap-reached ⚖ | gw-outcome-uncounted | issue-42 | `harness-death`, strike, no stats line, rail anthropic | none | 3 | `POST {class: harness-death}`, `DELETE` | no: the attempt cap |
| key-retry-silent ⚖ | launcher-vars | issue-42 | `budget-403-key`, key retry | none | 1 | `DELETE` | no |
| budget-residual-silent ⚖ | launcher-vars | issue-42 | `budget-403`, neither | none | 1 | `DELETE` | no |
| report-fails | gw-error | issue-42 | `harness-death`, strike, no stats line | none | 1 | `POST {class: harness-death}`, `DELETE` | no |
| not-ended ⚖ | launcher-vars | issue-42 | no stats line; the pod reads `Running` (the follow deadline passed) | none | 1 | nothing | no |
| adhoc-stats-clean | gw-outcome-clean | adhoc-1 | no class, `exit_status: clean`; the pod reads `Running` | none | 1 | `POST {class: clean}` | no |
| adhoc-succeeded ⚖ | launcher-vars | adhoc-1 | no stats line, the pod's phase is `Succeeded` | none | 1 | `DELETE` | no |
| adhoc-succeeded-failed-stats ⚖ | launcher-vars | adhoc-1 | `unknown`, strike, `exit_status: failed`, the pod's phase is `Succeeded` | none | 1 | `DELETE` | no |
| canary-clean | gw-outcome-clean | canary-x | no class, `exit_status: clean` | none | 1 | `POST {class: clean}`, `DELETE` | no |
| canary-failed ⚖ | gw-outcome-strike | canary-x | `unknown`, strike, `exit_status: failed` | none | 1 | `POST {class: unknown}`, `DELETE` | no: the ride is untasked |
| canary-no-stats ⚖ | launcher-vars | canary-x | no stats line, the pod's phase is `Succeeded` | none | 1 | `DELETE` | no |
| canary-key-retry ⚖ | gw-outcome-strike | canary-x | `budget-403-key`, key retry, `error_class: budget-exhausted-key` | none | 1 | `POST {class: unknown, subclass: budget-exhausted-key}`, `DELETE` | no: the ride is untasked |

#### What a late report sends

Legend: every row is a late report on harness `opencode`, for a ride whose pod is named `agent-homelab-issue-42-r1` — but the `adhoc-1` row's, an untasked ride's, whose pod has a clock name, `agent-homelab-084512` ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)). `task` = the ride's task key. `sessions` = what the list read answers: the sessions in the answer's order, joined by `; `, each as `<id>: attempt <a>, pod <bind.pod>, <state>, outcome <outcome>` — `<state>` is `active`, `expired`, `expired (<release_reason>)` (expired, and released too), or `released (<release_reason>)`, and `<outcome>` is `null` or the class of the outcome the session holds (`none` = an empty list; `the read fails` = the list read fails). `end` = how the ride ended: the class with its kind, and what the stats line says where that decides (`no stats line` = the log holds none; `the pod is gone, no log` = the pod read answers that there is no such pod, and the late report is handed no log; `the log read failed` = the pod is still there and has ended, its caller's read of the log failed, and the late report is handed no log; `an empty log` = the log was read and holds no line). `sent?` = the requests the late report sends after the list read, in order (`POST /sessions/<id>/outcome {…}` = the outcome body sent to that session; `nothing`).

| description | world | task | sessions | end | sent? |
|---|---|---|---|---|---|
| a reaped session gets its strike | gw-outcome-strike | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `harness-death`, strike, no stats line | `POST /sessions/s1/outcome {class: harness-death}` |
| a reaped session of a ride that did its job | gw-outcome-clean | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | no class, `exit_status: clean` | `POST /sessions/s1/outcome {class: clean}` |
| the subclass is the launcher's | gw-outcome-strike | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `quota`, strike, no stats line | `POST /sessions/s1/outcome {class: harness-gave-up, subclass: quota}` |
| an expired session is reported too | gw-outcome-strike | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, expired, outcome null | `harness-death`, strike, no stats line | `POST /sessions/s1/outcome {class: harness-death}` |
| the last attempt of the round is the ride's ⚖ | gw-outcome-strike | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (released), outcome harness-death; s2: attempt 2, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `harness-death`, strike, no stats line | `POST /sessions/s2/outcome {class: harness-death}` |
| two sessions at the same attempt: the one listed last is the ride's ⚖ | gw-outcome-strike | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null; s2: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `harness-death`, strike, no stats line | `POST /sessions/s2/outcome {class: harness-death}` |
| a later dispatch's first attempt is the ride's, not an earlier one's second ⚖ | gw-outcome-strike | issue-42 | s1: attempt 2, pod agent-homelab-issue-42-r1, released (released), outcome harness-death; s2: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `harness-death`, strike, no stats line | `POST /sessions/s2/outcome {class: harness-death}` |
| a session that holds an outcome is left alone | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome harness-death | `harness-death`, strike, no stats line | nothing |
| an active session is its launcher's to report ⚖ | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, active, outcome null | `harness-death`, strike, no stats line | nothing |
| a session its launcher released is not reported again ⚖ | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (released), outcome null | `harness-death`, strike, no stats line | nothing |
| a session its launcher released stays silent once expired ⚖ | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, expired (released), outcome null | `harness-death`, strike, no stats line | nothing |
| a superseded session is a re-admission's ⚖ | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (superseded), outcome null | `harness-death`, strike, no stats line | nothing |
| the pod of another round is another ride | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r2, released (pod-gone), outcome null | `harness-death`, strike, no stats line | nothing |
| no session is listed | launcher-vars | issue-42 | none | `harness-death`, strike, no stats line | nothing |
| a list read that fails | launcher-vars | issue-42 | the read fails | `harness-death`, strike, no stats line | nothing |
| a pod that is gone leaves no log ⚖ | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | the pod is gone, no log | nothing |
| a log its caller could not read ⚖ | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | the log read failed | nothing |
| an empty log of an ended pod is reported as the launcher's ⚖ | gw-outcome-strike | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `unknown`, strike, an empty log; the pod reads `Failed` | `POST /sessions/s1/outcome {class: unknown}` |
| a key retry stays silent | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `budget-403-key`, key retry | nothing |
| a ride that has not ended | launcher-vars | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, expired, outcome null | no stats line; the pod reads `Running` | nothing |
| an untasked ride is not reported late ⚖ | launcher-vars | adhoc-1 | s1: attempt 1, pod agent-homelab-084512, released (pod-gone), outcome null | no class, `exit_status: clean` | nothing |
| a report the gateway does not accept is sent once | gw-error | issue-42 | s1: attempt 1, pod agent-homelab-issue-42-r1, released (pod-gone), outcome null | `harness-death`, strike, no stats line | `POST /sessions/s1/outcome {class: harness-death}` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-OUTCOME-GATEWAY.md"

</details>

## What the island does not build

<a id="launch-outcome-strike-comment"></a>
<a id="launch-outcome-route-retry"></a>

- **The strike comment** (`AGENT_STRIKE:` / `KEY-RETRY:` on the issue). The scan and the ledger read it, and two others write it: the pod's finalize step, and for a ride whose finalize step never ran the scan's dead-ride pass (`agents/ride-ended.sh`), which still runs blocks of the old launcher (#5131). The launcher reports to the gateway only. The contract of that pass is its header and the replay families `dead-ride-record` and `strike-comment-post`. ⚑ gap (2026-12-23, PR #5172 → work #5130): no comment is written when finalize's own was refused, when the `agent` container ended with exit 0 and no stats line, or when the pod is gone or has no terminated `agent` container before the pass reads it.
- **The router report** (`POST /report`) and **the same-round retry through `/route`**. Both served the old proxy, which is deleted (#4822); the old launcher still sends the report, and it fails harmlessly.

## Signals

### LAUNCH-OUTCOME-DOORBELL

When a tasked ride — one whose task key starts `issue-` or `pr-` — has ended, its launcher rings its stack's doorbell once: `POST <base>/coordinate` with a JSON body and `Content-Type: application/json`, where `<base>` is `AGENT_LOOP_WEBHOOK`, by default `http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000`. The scan's next pass then runs now instead of on its schedule. The body is `{"repo": <repo>, "unit": "-"}`; for a repo that a stack row lists it also holds `"stack": <stack>` and `"loop_ns": "<stack>-agents"`. ⚖ It does so whatever that row says of `graduated`, and whether or not the row has the key: the operator ruled on 2026-12-26 that the split goes (#3448). Not taken: reading a missing key as not graduated, under which every ring would name only its repo once the key has left `agents/stacks.json`. `unit` is always sent, because the Sensor reads the key. The [switchboard](../../../docs/glossary.md) routes a ring that names only a repo. The ring has 5 s; a failed one prints nothing and changes nothing (unverified, no row). A launch that runs itself again does not ring: the run it started does, at its own end.

**World:** `stack-platform` — the `platform` stack, with `homelab` among its repos — for its own repos; `launcher-vars` for a row that states its stack. `AGENT_LOOP_WEBHOOK` is `http://doorbell.test` unless the row says it is unset.

#### Who is rung, and with what

Legend: `ride` = the task key, and what the row adds; `stack` = the stack row that lists the repo: its name, and what the row says of its `graduated` key (`the world` = the world's row; `none` = no stack row lists the repo); `rung?` = the address, or `no`; `body?` = the JSON body as a value, key order aside (`—` = nobody is rung, so there is no body).

| description | world | ride | repo | stack | rung? | body? |
|---|---|---|---|---|---|---|
| a repo of a stack | stack-platform | issue-42 | homelab | the world | `http://doorbell.test/coordinate` | `{"repo":"homelab","stack":"platform","loop_ns":"platform-agents","unit":"-"}` |
| a stack whose row says graduated is false ⚖ | launcher-vars | issue-42 | idp-system | `idp`, `graduated` false | `http://doorbell.test/coordinate` | `{"repo":"idp-system","stack":"idp","loop_ns":"idp-agents","unit":"-"}` |
| a stack whose row has no graduated key ⚖ | launcher-vars | issue-42 | idp-system | `idp`, no `graduated` key | `http://doorbell.test/coordinate` | `{"repo":"idp-system","stack":"idp","loop_ns":"idp-agents","unit":"-"}` |
| a repo of no stack | launcher-vars | pr-7 | test-project | none | `http://doorbell.test/coordinate` | `{"repo":"test-project","unit":"-"}` |
| the default address | stack-platform | issue-42, `AGENT_LOOP_WEBHOOK` unset | homelab | the world | `http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000/coordinate` | `{"repo":"homelab","stack":"platform","loop_ns":"platform-agents","unit":"-"}` |
| an untasked ride rings nobody | stack-platform | adhoc-1 | homelab | the world | no | — |
| a launch that runs itself again | stack-platform | issue-42 at attempt 1, which runs itself again at attempt 2 | homelab | the world | no | — |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-OUTCOME-DOORBELL.md"

</details>

### LAUNCH-OUTCOME-PHASES

The launcher times the two phases it owns and publishes each as it closes: `dispatch-gates`, from the launcher's start to the pod create, and `pod-spinup`, from there to the pod's Ready. Closing a phase records the whole seconds since the last close (or the start) and sends one `POST` of the gauge family `agent_run_phase_seconds` to `<pushgateway>/metrics/job/agent_run_phase/project/<repo>/issue/<n>/round/<r>/role/worker`, where `<n>` is the task key without a leading `issue-`. Each push holds every phase closed so far, one sample `agent_run_phase_seconds{phase="<phase>"} <seconds>` each, because a push replaces the family in its group. The list ends at Ready: a later phase would be missing on every ride the launcher does not outlive, and the pod's finalize step publishes the inside of the ride.

Nothing is pushed when `AGENT_PUSHGATEWAY_URL` is set and empty. ⚖ Nothing is pushed for an untasked ride, one whose task key starts neither `issue-` nor `pr-`: its key is its start time, so each would leave a group of its own. The clock moves on all the same. An unknown phase name prints one line, pushes nothing and leaves the clock. A push that fails within its 5 s prints one warning per launcher and changes nothing about the ride.

**World:** `launcher-vars`: repo `openrouter-operator`, round 2, the launcher started at 0 s, the Pushgateway `http://pushgateway.test`.

#### What each close publishes

Legend: `task` = the task key; `gateway` = what the Pushgateway does (`off` = `AGENT_PUSHGATEWAY_URL` is empty); `closes` = the phases closed and when, on the launcher's clock; `group?` = the `issue/…` part of the address (`—` = no push); `pushes?` = the samples of each push, `phase seconds`, pushes separated by ` / ` (`none` = no push); `lines?` = how many warning lines are printed.

| description | world | task | gateway | closes | group? | pushes? | lines? |
|---|---|---|---|---|---|---|---|
| run-phase-metric | launcher-vars | issue-42 | answers | dispatch-gates at 7 s, pod-spinup at 41 s | issue/42 | dispatch-gates 7 / dispatch-gates 7, pod-spinup 34 | 0 |
| a pull request task keeps its prefix | launcher-vars | pr-12 | answers | dispatch-gates at 7 s | issue/pr-12 | dispatch-gates 7 | 0 |
| an unknown phase leaves the clock | launcher-vars | issue-42 | answers | ride at 3 s, dispatch-gates at 7 s | issue/42 | dispatch-gates 7 | 1 |
| an untasked ride publishes nothing ⚖ | launcher-vars | adhoc-1 | answers | dispatch-gates at 7 s, pod-spinup at 41 s | — | none | 0 |
| no Pushgateway | launcher-vars | issue-42 | off | dispatch-gates at 7 s, pod-spinup at 41 s | — | none | 0 |
| a refused push warns once | launcher-vars | issue-42 | refuses | dispatch-gates at 9 s, pod-spinup at 11 s | issue/42 | dispatch-gates 9 / dispatch-gates 9, pod-spinup 2 | 1 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-OUTCOME-PHASES.md"

</details>
