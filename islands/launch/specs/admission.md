---
id: IF-ADMISSION
use-cases: [UC-1]
schema: admission.schema.json
---
# `gw_admit` · `gw_admit_lane` · `gw_release` — asking the gateway, once

*May this ride run now, with which harness, and what goes in the pod's env?* The launcher's
answer is the gateway's: it sends `(stack, role, task, round, attempt)` and the pod it is about to
create, and takes `dispatch` or `defer` back. The supplier contract is
[`POST /sessions`](../../../gateway/specs/endpoints/sessions.md) —
[GW-SESSIONS-ADMIT](../../../gateway/specs/endpoints/sessions.md#gw-sessions-admit),
[GW-SESSIONS-PULL](../../../gateway/specs/endpoints/sessions.md#gw-sessions-pull),
[GW-SESSIONS-AUTH](../../../gateway/specs/endpoints/sessions.md#gw-sessions-auth),
[GW-SESSIONS-RELEASE](../../../gateway/specs/endpoints/sessions.md#gw-sessions-release),
[GW-SESSIONS-RETRY](../../../gateway/specs/endpoints/sessions.md#gw-sessions-retry) — and is
not restated here. This page pins what the launcher island does with the answer: the shared helper
every admitted launcher sources ([`agents/gateway-admit.sh`](../../../agents/gateway-admit.sh)), and the
worker launcher's own use of it. The caller names no model; that is the redrawn contract, and every
place the code still names one is counted under [LAUNCH-ADMIT-NO-MODEL](#launch-admit-no-model).

## Interface — the machine half

| requirement | schema path | return / exit | stderr line |
|---|---|---|---|
| [LAUNCH-ADMIT-HELPER](#launch-admit-helper) | `gw_admit.args`, `gw_admit.rc`, `gw_admit.outputs`, `gw_admit_lane.rc` | rc 0 · 1 · 2 · 3; lane rc 0 · 1 | `→ gateway(sessions): dispatch …`, `→ gateway(sessions): defer — [<reason>] retry_after=<s>s …` |
| [LAUNCH-ADMIT-BOUND](#launch-admit-bound) | `gw_admit.outputs.defer_reason` (`dispatch-unusable: …`) | rc 3 + one DELETE | `… FAIL CLOSED, releasing and not dispatching.` |
| [LAUNCH-ADMIT-LAUNCHER](#launch-admit-launcher) | `launcher.knobs`, `launcher.bind` | exit 0 · 1 · 2 · 3 · `AGENT_GATEWAY_FALLBACK_EXIT` | `PREFLIGHT REFUSED: --model … under AGENT_GATEWAY=sessions …`, `PREFLIGHT REFUSED: gateway held — …`, `→ session … left to its ride — …`, `→ session … released — pod … is session …'s ride` |
| [LAUNCH-ADMIT-NO-MODEL](#launch-admit-no-model) | `launcher.request` (no model field) | — | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-ADMIT-HELPER](#launch-admit-helper) | the helper | 🚧 WIP → #5021 (the rows of its three tables are cases sourced from this page over the worlds in `worlds/gateway/`, passing locally in `islands/launch/tests` against `islands/launch/src/launch/gateway_admit.py`; nothing published); unverified — the jail-canary caller path (a minted token for `AGENT_GATEWAY_CALLER_SA`) has no row; the island component does not implement the lane (`gw_admit_lane`) yet, and it has no replay row — `agents/deep-dig-test.sh` and `islands/intake/tests/island-intake-test.sh` drive `agents/gateway-admit.sh`, not the island file |
| [LAUNCH-ADMIT-BOUND](#launch-admit-bound) | the helper | 🚧 WIP → #5021 (all 7 rows are cases sourced from this page: 3 against `islands/launch/src/launch/gateway_admit.py`, 4 through `islands/launch/src/launch/launcher_admission.py`; nothing published) |
| [LAUNCH-ADMIT-LAUNCHER](#launch-admit-launcher) | the worker launcher | 🚧 WIP → #5021 (22 of the 24 rows of "Admission through the launcher" and every row of "A key the gateway holds", of "What an exit does to the session" and of "What the pod read answers" are cases sourced from this page over the worlds in `worlds/`, passing locally in `islands/launch/tests` against `islands/launch/src/launch/launcher_admission.py`, `islands/launch/src/launch/exit_release.py` and `islands/launch/src/launch/pod_phase.py`; nothing published) · ⚑ gap (2026-11-25, PR #3788 → work #3409): rows `off` and `other-stack` are refusals of the old launcher (#4822), which the island does not build; the old launcher admits the stacks of its `/sessions` set (`GW_SESSIONS_STACKS`, `agents/gateway-admit.sh`), a set the island does not hold |
| [LAUNCH-ADMIT-NO-MODEL](#launch-admit-no-model) | the worker launcher | ⚑ gap (2026-11-14, PR #3401 → work #3409): a ride of a stack outside the `/sessions` set is refused (#4822), and the old path it took is still in the script — 1 `/route`, 2 `/router-status`, 1 `/opencode-limit`, 1 `--pick-rail`, 2 `/report` + 1 report URL, 3 `model_id.py` parses, 7 model-literal lines in `agent-session.sh` (fixtures pinning the OLD behaviour: `route-request`, `rail-degrade`, `go-rail-latch`, `fu088-ladder`, `model-id-carrier`, `pick-rail`, `strike-retry`, `router-report-*`) |

## The helper

### LAUNCH-ADMIT-HELPER

`gw_admit` speaks `POST /sessions` for its caller and never ends the caller's process: every outcome is a
return code, and the caller decides what it means (`agents/gateway-admit.sh` header, :12–58).
**rc 0** — `dispatch`: `GW_SESSION_ID`, `GW_RAIL`, `GW_HARNESS`, `GW_MODEL`, `GW_WIRE_MODEL` (the
model with its rail prefix stripped — the harness invocation's id; ⚖ except an unbound dispatch of harness `claude` on rail `anthropic`, where it is the answer's `env.ANTHROPIC_MODEL` verbatim, the exact id the gateway dispatched, e.g. `claude-opus-5-6` — a bound call, whose answer carries no env, and every other rail keep the stripped id. Not taken: a table of versions in the launcher, a hand edit at every release), `GW_CONTEXT_TOKENS`,
`GW_ENV_KEYS` (the dispatch's `env_keys`, or on an unbound call the keys of its `env`, joined by commas in the order given) are set; from here the caller owns the release (`gw_release`, on every way out — except the worker launcher once its pod exists: [LAUNCH-ADMIT-LAUNCHER](#launch-admit-launcher), "What an exit does to the session"). A bound
call also sets `GW_PULL_URL` (the dispatch's `pull_url`) and `GW_PULL_PRELUDE` (the in-pod pull,
[LAUNCH-POD-ENV-PULL](pod.md#launch-pod-env-pull)). ⚖ The prelude ends with a command separator, so a caller writes its own command directly after it. Not taken: each caller adding the separator, which one that forgets turns into a pod that runs no harness. On an unbound call the dispatch's
`session.token` and env values go only to the `--env-file`, written 0600, never to a `GW_*` variable.
**rc 1** — `defer`: `GW_DEFER_REASON` is the gateway's `reason`, shown as a value of an answer is ("A reply is quoted, and cut"), and `GW_RETRY_AFTER` is the gateway's `retry_after_s`, shown the same way, no session exists. ⚖ A defer that names no retry gives `GW_RETRY_AFTER=?`, as a fail-closed does. Not taken: an empty value, which a caller's line prints as no time at all.
**rc 3** — fail closed: unreachable, non-200 (the error envelope, redacted by the supplier, is
quoted; a 200 that is neither verdict is never printed, since it could carry a token), or an
unusable dispatch ([LAUNCH-ADMIT-BOUND](#launch-admit-bound)); `GW_DEFER_REASON` names the cause —
`gateway-unreachable`; `gateway-http <status>: <the reply>` for a non-200, and `gateway-http <status>` alone when nothing of the reply is left to quote;
`gateway-http 200, unknown decision '<decision>'` for a 200 that is neither verdict;
`dispatch-unusable: <what>` for an unusable dispatch (`<what>` is `pull_url` for a pull URL that is not this session's, and `harness '<h>' (this launcher runs <the --harnesses list>)` for a harness outside the list) — and `GW_RETRY_AFTER` is `?` in every case.

⚖ **A reply is quoted, and cut.** `<the reply>` is the body of the non-200 answer: a JSON object, list, number, `true`, `false` or `null` written compact, with no space after `,` and `:`; a JSON string as its text, without its quotes; a body that is not JSON as its text. Each line break in it is a space, and so is every other control character (U+0000–U+001F, U+007F–U+009F), and it is cut to its first 200 characters. A reply with no body, or one whose text is empty, leaves `gateway-http <status>` with no `:` after it. The supplier redacts its error envelope, so the code and the start of the message are safe to show, and the code stands first. Not taken: the status alone, which sends the reader of a failed launch to the gateway's log for the cause; and the reply whole, under which one reply of a megabyte is one line of a megabyte.

⚖ **A value of a 200 answer is cut the same way.** What `GW_DEFER_REASON` or a verdict line shows of a 200 answer — the `reason` of a defer, its `retry_after_s` (`GW_RETRY_AFTER`), the `<decision>` of a 200 that is neither verdict, the `<h>` of a harness outside the list, and in the dispatch's line the model and the rail — is the value as its text (a value that is not a string written compact), each line break and each other control character a space, cut to its first 200 characters. The other outputs of a dispatch are whole: `GW_MODEL` and `GW_RAIL` hold what the gateway gave, and only the line shows them cut. Not taken: a cut for non-200 replies alone, under which a 200 answer with a long `reason` floods the same line.

⚖ **The verdict line names its launch.** For rc 0, 1 and 3 the line is one of these, whole. A dispatch: `→ gateway(sessions): dispatch <model> [rail=<rail>,harness=<GW_HARNESS>,session=<GW_SESSION_ID>] (task=<task>, round=<round>)`, where `<model>` and `<rail>` are `GW_MODEL` and `GW_RAIL`, cut as a value of an answer is. A defer: `→ gateway(sessions): defer — [<GW_DEFER_REASON>] retry_after=<GW_RETRY_AFTER>s (task=<task>, round=<round>)`. A fail-closed: the defer's line followed by ` — FAIL CLOSED, not dispatching.`, or by ` — FAIL CLOSED, releasing and not dispatching.` when a session was released ([LAUNCH-ADMIT-BOUND](#launch-admit-bound)): every unusable dispatch that has a session id, an unbound one whose `--env-file` cannot be written included. `<task>` and `<round>` are the request's, the round `0` when none was given. The bracket of a fail-closed holds `GW_DEFER_REASON` whole, the quoted reply with it; a session id is no credential, and no line holds a token. Not taken: the line without them, as today — two launches that defer in one launcher's log cannot be told apart, and the alert on a failing admission points at a bracket that holds a status and no cause.

**rc 2** — refused before any
request: `--stack`, `--role`, `--task` missing, neither or both of `--bind` / `--env-file`, a bind
that is not `<ns>/<sa>/<pod>`, a non-integer round, an attempt < 1. Optional fields reach the request only when given; `--prefer <p>` is sent as the request's `prefer`, and what it may hold is the supplier's to say ([GW-SESSIONS-ADMIT](../../../gateway/specs/endpoints/sessions.md#gw-sessions-admit)) ⚖ — not taken: refusing the option, as the island does today, under which the first bound caller that passes it starts no ride; `attempt` only when > 1; `round` always, 0 when not given. ⚖ An option given with an empty value (`--tier`, `--prefer`, `--harness`, `--rail`, `--canary`) is not given: a launcher passes its unset knobs as empty words. Not taken: refusing the call, which refuses every worker launch that sets no knob. `admission.schema.json` `gw_admit.args` describes the options that are given, so an empty one is not held against it. ⚖ A caller that runs exactly one harness asks for it: with no `--harness`, a `--harnesses` list of one entry is sent as the request's `harness`, and a longer list is not sent; a `--harness` that is given is sent whatever the list holds. So a rail that harness cannot use is the gateway's defer (rc 1). Not taken: sending nothing, which admits a session the launcher then refuses as unusable (rc 3). The caller's identity is a fresh token per call
(the projected file, or — jail canary only — a 10-minute minted token for
`AGENT_GATEWAY_CALLER_SA`), never on argv and never kept after the call (GW-SESSIONS-AUTH). `gw_release` is idempotent: one DELETE however often it is called, a
failed one warns and leaves the slot to the session TTL.
Every call also says its verdict in one stderr line — the outcome and its operative values (a dispatch names the model, rail and harness; a defer its reason and retry; a fail-closed its cause), never a session token. ⚖ The start of that line is pinned for rc 0, 1 and 3 ("The line a caller reads"), because the retro harvest and the coordinator brief read it: a fail-closed starts as a defer does, since the caller requeues both (a key the gateway holds excepted: [LAUNCH-ADMIT-LAUNCHER](#launch-admit-launcher)). Not taken: a wording of its own for a fail-closed. A refusal's (rc 2) line is not pinned; a release that succeeds is silent.

`gw_admit_lane <env-file> …` is the unbound shape for a workflow pod that runs its own claude: the
caller preflight and `gw_admit --harnesses claude --env-file` in one call. Calling it is asking the
gateway: it reads no knob and no stack set, and which stack a session is admitted as is the calling
lane's rule. **rc 0** puts the dispatch env in the array `GW_LLM_ENV` and removes the file; **rc 1**
is "not admitted", and the lane waits: there is no other path to a session. `GW_DEFER_REASON` is
never empty at rc 1: it is the gateway's reason for a defer, the cause of a fail-closed
(`gateway-…`, `dispatch-unusable: …`), or `refused-before-request: <why>` for a call refused before
any request (no env-file path, no caller identity, a missing or malformed field, as a stack that did
not resolve); `GW_RETRY_AFTER` is `?` in the last two, and they add one stderr line,
`gateway admission refused rc=<2|3> — not admitted [<reason>]`. ⚖ A refusal and a fail-closed are
one answer with a defer, because a lane does the same on each. Not taken: a code of their own, which
every lane would then read as a wait anyway (unverified — no row on this page).

**World:** `launcher-vars` + the gateway seam; no row reads an unset value as an empty one.

#### What a call returns

Legend: `args` = the `gw_admit` argv beyond `--stack platform`; `reply` = the seam's answer
(world; `—` = no request, so none); `rc?` = the return code; `outputs?` = the `GW_*` values that matter for the row (`—` =
all empty). A `dispatch` reply is a usable dispatch for harness `claude`. A `503 tokenreview-transient` reply is the body `{"error":{"code":"tokenreview-transient","message":"TokenReview unavailable; retry"}}`. On an unbound row `outputs?` also says what is written to the `--env-file` `F`.

| description | world | args | reply | rc? | outputs? |
|---|---|---|---|---|---|
| bound-dispatch ⚖ | gw-dispatch-bound | `--role coordinator --task 'coordinate platform' --round 0 --tier heavy --bind platform-agents/agentstack-loop/coordinator-platform-1` | dispatch `claude/opus` on anthropic: session `s-coord-1`, `env_keys` `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL`, `pull_url` `…/sessions/s-coord-1/env` | 0 | `GW_WIRE_MODEL=opus`, `GW_ENV_KEYS=ANTHROPIC_BASE_URL,ANTHROPIC_AUTH_TOKEN,ANTHROPIC_MODEL`, `GW_PULL_URL=…/sessions/s-coord-1/env`, `GW_PULL_PRELUDE` non-empty, its last character other than a space a `;` or a newline |
| unbound-dispatch | gw-dispatch-unbound | `--role responder --task 'respond homelab#7' --env-file F` | dispatch `claude/sonnet` with a token and env | 0 | env written 0600 to F; no `GW_*` holds the token |
| unbound-exact-model ⚖ | gw-dispatch-unbound | `--role responder --task 'respond homelab#7' --env-file F` | dispatch `claude/opus` on anthropic whose `env.ANTHROPIC_MODEL` is `claude-opus-5-6` | 0 | `GW_MODEL=claude/opus`, `GW_WIRE_MODEL=claude-opus-5-6` |
| defer | gw-defer | `--role coordinator --task t --round 3 --attempt 2 --bind platform-agents/agentstack-loop/p1` | `defer rail-capacity 120` | 1 | `GW_DEFER_REASON=rail-capacity`, `GW_RETRY_AFTER=120` |
| http-503 | gw-error | `--role responder --task t --env-file F` | 503 `tokenreview-transient` | 3 | `GW_DEFER_REASON=gateway-http 503: {"error":{"code":"tokenreview-transient","message":"TokenReview unavailable; retry"}}` |
| a long reply that is not JSON is cut ⚖ | gw-error | `--role responder --task t --env-file F` | 502 with a body of 5000 `x`, which is not JSON | 3 | `GW_DEFER_REASON` is `gateway-http 502: ` and 200 `x` |
| a reply of two lines is one line ⚖ | gw-error | `--role responder --task t --env-file F` | 502 with the body `a`, a line break, `b` | 3 | `GW_DEFER_REASON=gateway-http 502: a b` |
| a control character in a reply is a space ⚖ | gw-error | `--role responder --task t --env-file F` | 502 with the body `a`, a NUL, `b` | 3 | `GW_DEFER_REASON=gateway-http 502: a b` |
| a reply with no body is its status alone ⚖ | gw-error | `--role responder --task t --env-file F` | 502 with no body | 3 | `GW_DEFER_REASON=gateway-http 502` |
| a long reason of a defer is cut ⚖ | gw-defer | `--role coordinator --task t --bind platform-agents/agentstack-loop/p1` | defer with a `reason` of 5000 `x` and `retry_after_s` 120 | 1 | `GW_DEFER_REASON` is 200 `x`, `GW_RETRY_AFTER=120` |
| no-mode | launcher-vars | `--role responder --task t` | — | 2 | — |
| both-modes | launcher-vars | `--role responder --task t --env-file F --bind a/b/c` | — | 2 | — |
| bad-bind | launcher-vars | `--role coordinator --task t --bind platform-agents/p1` | — | 2 | — |
| bad-round | launcher-vars | `--role coordinator --task t --round x --bind a/b/c` | — | 2 | — |
| missing-role | launcher-vars | `--task t --env-file F` | — | 2 | — |

#### What a live caller's options send

Legend: `args` = the `gw_admit` argv beyond `--stack platform`; `''` is an empty word. `request?` = the whole body of the one `POST /sessions`, where `<bind>` is `{namespace: platform-agents, serviceaccount: agentstack-loop, pod: p1}`. The seam answers the row's world; `reply` = the seam's answer (`the world`, or the world with the dispatch's harness the cell names; `the world` is a usable dispatch of `claude/opus` on rail `anthropic` for harness `claude`); `defer_reason?` = `GW_DEFER_REASON` (`—` = empty).

| description | world | args | request? | rc? | reply | defer_reason? |
|---|---|---|---|---|---|---|
| empty-knobs ⚖ | gw-dispatch-bound | `--role worker --task issue-42 --round 1 --attempt 1 --harness '' --rail '' --canary '' --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: worker, task: issue-42, round: 1, bind: <bind>}` | 0 | the world | — |
| empty-tier ⚖ | gw-dispatch-bound | `--role coordinator --task t --tier '' --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: coordinator, task: t, round: 0, bind: <bind>}` | 0 | the world | — |
| one-harness ⚖ | gw-dispatch-bound | `--role coordinator --task t --harnesses claude --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: coordinator, task: t, round: 0, harness: claude, bind: <bind>}` | 0 | the world | — |
| two-harnesses | gw-dispatch-bound | `--role reviewer --task review-homelab-43 --round 1 --harnesses claude,codex --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: reviewer, task: review-homelab-43, round: 1, bind: <bind>}` | 0 | the world | — |
| empty-harness-one-in-the-list ⚖ | gw-dispatch-bound | `--role coordinator --task t --harness '' --harnesses claude --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: coordinator, task: t, round: 0, harness: claude, bind: <bind>}` | 0 | the world | — |
| given-harness-over-the-list | gw-dispatch-bound | `--role worker --task issue-42 --round 1 --harness claude --harnesses codex --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: worker, task: issue-42, round: 1, harness: claude, bind: <bind>}` | 3 | the world, its dispatch for harness `claude` | `dispatch-unusable: harness 'claude' (this launcher runs codex)` |
| prefer-is-sent ⚖ | gw-dispatch-bound | `--role coordinator --task t --prefer strongest --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: coordinator, task: t, round: 0, prefer: strongest, bind: <bind>}` | 0 | the world | — |
| empty-prefer ⚖ | gw-dispatch-bound | `--role coordinator --task t --prefer '' --bind platform-agents/agentstack-loop/p1` | `{stack: platform, role: coordinator, task: t, round: 0, bind: <bind>}` | 0 | the world | — |

#### The line a caller reads

Legend: every row calls `--role worker --task issue-42 --round 1 --bind platform-agents/agentstack-loop/p1`. `reply` = the seam's answer: `the world`, the world with the change the cell names, or `no answer`. `retry_after?` = `GW_RETRY_AFTER` (`—` = empty). `line?` = the one stderr line that begins `→ gateway(sessions): `, whole; there is exactly one. A cell of several pieces joined by `, then ` gives the line as its pieces one after the other, with nothing between them: a piece in backticks is its text, a space at its start or end included, and 200 `x` is the letter `x` 200 times. `the world` is, for `gw-dispatch-bound`, a usable dispatch of `claude/opus` on rail `anthropic` for harness `claude`, session `s-coord-1`; for `gw-defer`, reason `rail-capacity` with `retry_after_s` 120; for `gw-error`, a 503 with the error code `tokenreview-transient` and the message `TokenReview unavailable; retry` in the error envelope.

| description | world | reply | rc? | retry_after? | line? |
|---|---|---|---|---|---|
| dispatch-line ⚖ | gw-dispatch-bound | the world | 0 | — | `→ gateway(sessions): dispatch claude/opus [rail=anthropic,harness=claude,session=s-coord-1] (task=issue-42, round=1)` |
| defer-line ⚖ | gw-defer | the world | 1 | 120 | `→ gateway(sessions): defer — [rail-capacity] retry_after=120s (task=issue-42, round=1)` |
| defer-without-retry ⚖ | gw-defer | `reason: cells-exhausted`, no `retry_after_s` | 1 | ? | `→ gateway(sessions): defer — [cells-exhausted] retry_after=?s (task=issue-42, round=1)` |
| fail-closed-line ⚖ | gw-error | the world | 3 | ? | `→ gateway(sessions): defer — [gateway-http 503: {"error":{"code":"tokenreview-transient","message":"TokenReview unavailable; retry"}}] retry_after=?s (task=issue-42, round=1) — FAIL CLOSED, not dispatching.` |
| unreachable-line ⚖ | gw-error | no answer | 3 | ? | `→ gateway(sessions): defer — [gateway-unreachable] retry_after=?s (task=issue-42, round=1) — FAIL CLOSED, not dispatching.` |
| unusable-line ⚖ | gw-dispatch-bound | `pull_url` naming session `s-other` | 3 | ? | `→ gateway(sessions): defer — [dispatch-unusable: pull_url] retry_after=?s (task=issue-42, round=1) — FAIL CLOSED, releasing and not dispatching.` |
| unknown-decision-line ⚖ | gw-dispatch-bound | `decision: maybe` | 3 | ? | `→ gateway(sessions): defer — [gateway-http 200, unknown decision 'maybe'] retry_after=?s (task=issue-42, round=1) — FAIL CLOSED, not dispatching.` |
| a long reply does not flood the line ⚖ | gw-error | 502 with a body of 5000 `x`, which is not JSON | 3 | ? | `→ gateway(sessions): defer — [gateway-http 502: `, then 200 `x`, then `] retry_after=?s (task=issue-42, round=1) — FAIL CLOSED, not dispatching.` |
| a long reason of a defer does not flood the line ⚖ | gw-defer | `reason` of 5000 `x` | 1 | 120 | `→ gateway(sessions): defer — [`, then 200 `x`, then `] retry_after=120s (task=issue-42, round=1)` |
| a long unknown decision does not flood the line ⚖ | gw-dispatch-bound | `decision` of 5000 `x` | 3 | ? | `→ gateway(sessions): defer — [gateway-http 200, unknown decision '`, then 200 `x`, then `'] retry_after=?s (task=issue-42, round=1) — FAIL CLOSED, not dispatching.` |
| a long model does not flood the line ⚖ | gw-dispatch-bound | `model` of 5000 `x` | 0 | — | `→ gateway(sessions): dispatch `, then 200 `x`, then ` [rail=anthropic,harness=claude,session=s-coord-1] (task=issue-42, round=1)` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-ADMIT-HELPER.md"

</details>

### LAUNCH-ADMIT-BOUND

A dispatch is checked before anything is built on it; once a session exists, every refusal
releases it before returning rc 3 with `GW_DEFER_REASON=dispatch-unusable: <what>` (:212–268). A refused dispatch leaves no `GW_*` output set but `GW_DEFER_REASON` and `GW_RETRY_AFTER`: the helper it replaces left the refused answer's rail, harness, model and env keys in `GW_*` on rc 3 (rows harness-not-run, unbound-answer-bound, unbound-env-newline), so a caller reading them would act on an answer it was told not to use. An answer that is neither `dispatch` nor `defer` (an unknown `decision`) creates no session — the helper fails closed with rc 3 before any session id is read, so there is nothing to release and no DELETE is sent. `<what>` names every failed check, not just the first, joined by `, `, in the order the helper runs them: `a credential in a bound answer` (bound only), `env_keys` (bound) or `env` (unbound), `pull_url` (bound only), `model`, `rail` (present and not a string), then either `harness '<h>' (this launcher runs <the --harnesses list, comma-joined>)` or `env_keys lacks <the harness's model key>`. On an unbound call the model-key check reads the keys of `env` (the answer's `env_keys` is not consulted), so a missing `env` fails that check too. The
session id must match `^[A-Za-z0-9_-]{1,64}$`. **Bound** (`--bind`): the answer carries no
credential — a `session.token` or an `env` map means the gateway ignored the bind, and the launcher
refuses rather than hold a token (GW-SESSIONS-PULL); `env_keys` is a non-empty list of shell names
(each becomes an in-pod `export`); `pull_url` is `http(s)://<host>/…/sessions/<id>/env` for THIS
id. **Unbound** (`--env-file`): `env` is a non-empty map of shell names to single-line strings (a
newline cannot be a `KEY=VALUE` line), written 0600 and never sourced. **Both**: `model` is
present; the harness is one the caller runs (`--harnesses`, default all four) and its model key is
among the env keys — `ANTHROPIC_MODEL` (claude), `OPENCODE_CONFIG_CONTENT` (opencode),
`GOOSE_MODEL` (goose), `CODEX_MODEL` (codex), matching
[GW-SESSIONS-ENV](../../../gateway/specs/endpoints/sessions.md#gw-sessions-env).

**World:** the gateway seam (`gw-dispatch-bound` / `gw-dispatch-unbound` with one field changed).

#### An unusable dispatch

Legend: `defect` = what is wrong with the answer; `released?` = one DELETE of the session;
`defer_reason?` = `GW_DEFER_REASON` after `dispatch-unusable: `, except a cell marked *(whole)*, which is
the entire `GW_DEFER_REASON` with no such prefix; `via` = the entry point the row runs through:
`gw_admit` (rc as returned) or `launcher` (the worker launcher, which maps rc 3 to exit 1). Apart from its `defect`, each answer is usable: it passes every other check of the prose (for `gw-dispatch-unbound`, a `model`, and harness `claude` with `ANTHROPIC_MODEL` among the keys of `env`).

| description | world | via | defect | released? | rc? | defer_reason? |
|---|---|---|---|---|---|---|
| credential-in-answer ⚖ | gw-dispatch-bound | launcher | `session.token` + `env` in a bound answer, no `env_keys` / `pull_url`; harness `opencode` | yes | 1 (exit) | `a credential in a bound answer, env_keys, pull_url, env_keys lacks OPENCODE_CONFIG_CONTENT` |
| bad-pull-url | gw-dispatch-bound | launcher | `pull_url` not this session's env URL | yes | 1 (exit) | `pull_url` |
| unusable-env | gw-dispatch-bound | launcher | harness `opencode`; `env_keys` is `["BAD KEY"]` (a name that is not a shell name, and not the opencode model key) | yes | 1 (exit) | `env_keys, env_keys lacks OPENCODE_CONFIG_CONTENT` |
| harness-not-run | gw-dispatch-bound | gw_admit | harness `opencode`, caller runs `claude` only | yes | 3 | `harness 'opencode' (this launcher runs claude)` |
| unbound-answer-bound ⚖ | gw-dispatch-unbound | gw_admit | harness `claude`; an unbound call answered with the bound shape: no `env`; `env_keys` = [`ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL`]; `pull_url` present | yes | 3 | `env, env_keys lacks ANTHROPIC_MODEL` |
| unbound-env-newline | gw-dispatch-unbound | gw_admit | an `env` value with a newline | yes | 3 | `env` |
| unknown-decision ⚖ | gw-dispatch-unbound | launcher | `decision: maybe` (with a token) | no | 1 (exit) | *(whole)* `gateway-http 200, unknown decision 'maybe'` (body never printed) |

The `(exit)` rows run through the worker launcher, which maps rc 3 to exit 1
([LAUNCH-ADMIT-LAUNCHER](#launch-admit-launcher)).

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-ADMIT-BOUND.md"

</details>

## The worker launcher

### LAUNCH-ADMIT-LAUNCHER

The worker launcher admits through the gateway when the dispatching pod carries
`AGENT_GATEWAY=sessions` (the Composition sets it on the platform loop pod) **and** the repo's
stack is in the `/sessions` set (`GW_SESSIONS_STACKS`, `agents/gateway-admit.sh`); a ride of any other stack, or without that knob, is refused before any
request (`PREFLIGHT REFUSED`, exit 2; for another stack one `WARN` line stands first), since #4822 deleted the proxy of [the old path](glossary.md#the-old-path)
(`agents/agent-session.sh` `REPLAY:gateway-sessions` and the refusal after it). Before any request it also
refuses (exit 2, no session, no pod): `--model` (the gateway owns the model — a contradiction, not
an override), an interactive ride with neither `--run` nor `--recipe` (the pod pulls its env in its
command, and an interactive pod has none), a non-integer round, an attempt < 1, a canary `AGENT_GATEWAY_CALLER_SA` that is not `<ns>/<sa>`
(whatever the token file holds), and a missing caller token (a canary mint that fails leaves none). The bind is the pod it is about to create — namespace = the repo, ServiceAccount
`agentstack-worker`, name `agent-<repo>-<task>-r<round>` (the pod-name block reuses it verbatim,
[LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)). `--harness` reaches the request only when
explicit (it narrows the walk to that dialect); `AGENT_GATEWAY_RAIL`, `AGENT_GATEWAY_ROLE`,
`AGENT_GATEWAY_CANARY` are operator knobs (`AGENT_GATEWAY_RAIL` is sent as the request's `rail` and `AGENT_GATEWAY_ROLE` as its `role`, in place of `worker`; `AGENT_GATEWAY_ATTEMPT` above 1 is sent as its `attempt`; `AGENT_GATEWAY_CANARY=<model>@<provider>` is split on `@`: the first part becomes the request's `canary.model`, the second its `canary.provider`); `AGENT_GATEWAY_ATTEMPT` is set only by the launcher's
own re-admission ([LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway)). A defer or a
fail-closed is exit 1 — the dispatcher's requeue path; a key the gateway holds is exit 3 (below). From a dispatch on the launcher holds one
session; an exit releases it unless this launch's pod may still be riding. On dispatch the harness and model are the gateway's: an unbound claude ride runs `GW_WIRE_MODEL`, a bound claude ride's pod runs the `ANTHROPIC_MODEL` it pulled ([LAUNCH-POD-ENV-PULL](pod.md#launch-pod-env-pull); `GW_WIRE_MODEL` is then only a label for lines and manifests), opencode
runs `gateway/<GW_WIRE_MODEL>`.

`AGENT_GATEWAY_FALLBACK_EXIT=<n>` (a wrapper that keeps an old-proxy path, FU-270's transition)
turns a refusal before the request and a fail-closed into exit `<n>`; a `defer`, a `--model`
refusal and a key the gateway holds are unchanged by it.

⚑ gap (FU-270): the request's `stack` is the repo's own, but a stack outside the `/sessions` set is refused admission by the launcher, not by the gateway's policy — the redrawn contract
sends the repo's own stack and lets
[GW-SESSIONS-AUTH](../../../gateway/specs/endpoints/sessions.md#gw-sessions-auth)'s `callers`
decide (unverified — expected once the policy names the other stacks). A second admitted stack is unverified — no row.

`AGENT_GATEWAY_URL` replaces the gateway base the request is sent to.

**A (task, round) that is already riding is refused, and it is the gateway that says so** (operator ruling, #4622: "The launchers map 409 → the FU-092 line + exit 3. Then the pre-request gates … are removed"). The launcher looks for no live ride before the request: it reads no pod and lists no session. When the request is answered HTTP 409 with error code `held` ([GW-SESSIONS-RETRY](../../../gateway/specs/endpoints/sessions.md#gw-sessions-retry)), it creates no pod, and it holds no session, so it releases none. It prints `PREFLIGHT REFUSED: gateway held — (task=<task>, round=<round>) is owned by a live session; resume/wait, don't fork (workflow.md idempotency key).`, with the task and the round of the request, after the admission's own fail-closed line, and exits 3, whatever `AGENT_GATEWAY_FALLBACK_EXIT` says. A round or an attempt other than 1 changes nothing in this (unverified — no row). One live ride is not held: a pod that has not pulled its env 300 seconds after its admission. The gateway then admits the second launch and supersedes the waiting ride's session; the pod create refuses that launch with exit 3 ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity)), and the waiting pod's pull fails, which ends that ride (unverified — no row; accepted with the ruling, which leaves the lock to the gateway). ⚖ The error code decides, not the status alone: a 409 with another code is a fail-closed like any other answer that is no 200. Not taken: every 409, as the old launcher reads it — the request has one 409 today, and a later one would be reported to the caller as a healthy ride. ⚖ Whether a 409 is `held` is read from the answer's error code, whatever is left of the reply in the cut reason. Not taken: the reason's text, which the cut of LAUNCH-ADMIT-HELPER ends in the middle of a long envelope.

**An exit of the launcher never cuts the session of a ride that is still running** (operator ruling, #3895: "Once the worker pod exists, a launcher exit does not release its gateway session while that pod is non-terminal"). From a dispatch on, every exit of the launcher decides the release the same way — its own exit, or a signal that ends it (unverified — no row: which signals reach this decision is the caller's wiring; a signal that cannot be handled runs nothing, so nothing is released). A launch has created its pod from the instant its pod create is sent, whatever the create answers — for what its exit reads; what a create that failed says of the pod is the next paragraph's (⚖ so an exit while the create is in flight reads the pod; unverified — no row). Until then, the exit releases the session — one `DELETE /sessions/{id}`, sent with a fresh caller token to the gateway base of the admission — and reads no pod: no pod of this launch can be using it. From then on, the exit reads that pod: the pod its bind names, in the repo's namespace — `agent-<repo>-<task>-r<round>` for a launch named by its (task, round); a clock-named launch reads its bind's pod the same way (unverified — no row). `Succeeded`, `Failed`, or no pod of that name: the session is released. Any other phase (`Running` and `Pending` have rows; `Unknown` is unverified — no row): nothing is released, but for another session's pod after a create that failed (the next paragraph), and one stderr line says so — `→ session <id> left to its ride — pod <namespace>/<name> (<phase>)`. ⚖ A pod read that fails releases nothing either — the launcher does not cut a session that may be a live ride's — with the line `→ session <id> left to its ride — pod <namespace>/<name> unreadable`. A session left this way ends later: by this same decision, when the launcher is still there at the ride's end and its exit after the outcome report meets a terminal pod ([LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway)); else by the gateway's reaper once the pod is terminal or gone, or by the session's TTL when its pod never pulled ([GW-SESSIONS-LIVENESS](../../../gateway/specs/endpoints/sessions.md#gw-sessions-liveness)). The exit after an outcome report is one of these exits: where the report is sent with the pod still `Running` (that rule's row `adhoc-stats-clean`), the session is left to its ride, not released (unverified — no row; that rule's "Then the session is released" is written for a terminal pod). The launcher this replaces released on every exit (`agents/agent-session.sh`, the exit hook of `REPLAY:gateway-sessions`), which cut a running ride's session when its launcher was signalled (2026-11-29, homelab#3461 round 1).

⚖ **After a create that failed, a live pod of another session is not this launch's ride.** A launch whose own pod create failed has made no pod; a pod that has its name is its own only if the create was cut off after the API server stored it. So the exit of such a launch asks the pod for its `homelab.teststuff.net/gateway-session` label too ([LAUNCH-POD-IDENTITY](pod.md#launch-pod-identity) writes it). A pod in a phase that is not `Succeeded` or `Failed` whose label names another session's id releases this launch's session, with the one stderr line `→ session <id> released — pod <namespace>/<name> (<phase>) is session <other id>'s ride`. One whose label names this session's id, and one with no such label, are left as above, with the `left to its ride` line. Not taken: the label at every exit — after a create that succeeded the pod is this launch's own, and the operator's ruling of #3895 stands for it untouched; reading `AlreadyExists` out of `kubectl`'s text, which no page records; and a pod name that two launches cannot share (the Goal's pin 4).

After a create that failed, a pod of the name that is `Succeeded` or `Failed`, no pod of the name, and a read that fails are decided as that first paragraph decides them, whatever label the pod has (unverified — no row for a create that failed); an answer with no second line at all is unverified — no row.

**The pod read** of an exit is `kubectl -n <namespace> get pod <pod> --ignore-not-found -o jsonpath={.status.phase}`, sent once. After a create that failed, the read is `kubectl -n <namespace> get pod <pod> --ignore-not-found -o jsonpath={.status.phase}{"\n"}{.metadata.labels.homelab\.teststuff\.net/gateway-session}`, sent once: its first line is the phase, its second the label's value, and an answer with no second line, or an empty one, is a pod with no such label. An answer with exit 0 is the phase it prints, white space around it left out (unverified — no row), and no such pod when it prints none. ⚖ A pod with no phase yet reads as no such pod. Not taken: a second read that tells the two apart — the API server sets `Pending` when it stores a pod, so the state is not expected on the wire (unverified — not observed). Any other exit is a read that fails, and what it printed is not read.

**World:** `stack-platform` (the `platform` stack row, with `AGENT_GATEWAY=sessions` on the dispatching pod); the rows `off` and `other-stack` run in `launcher-vars` and `stack-other`; the gateway seam answers.

#### Admission through the launcher

Legend: `knobs` = the environment and the flags the row sets (`—` = none beyond the world); `reply` = the seam's answer (world;
`—` = no request, so none); `request?` = what the POST body carries beyond `{stack: platform, role,
task, round}` (→ `<base>` when the request goes to a base other than the default); `minted bearer` = the request's bearer is the token minted for the canary's ServiceAccount, not the token file's; `harness?` = what the launcher runs; `model?` = the dispatch's `GW_MODEL`. `rc?` = the launcher's exit from the admission (0 = dispatched, and the launch goes on to the pod); `—` in `harness?` / `model?` = nothing is run. Unless `knobs` says otherwise, a row launches with `--run`, a whole-number round and a caller token, and without `--model`; a `dispatch` reply is usable (its `env_keys` hold the harness's model key).

| description | world | knobs | reply | request? | harness? | model? | rc? |
|---|---|---|---|---|---|---|---|
| off | launcher-vars | `AGENT_GATEWAY` unset | — | no request | — | — | 2 |
| other-stack | stack-other | `AGENT_GATEWAY=sessions`, a made-up stack `example`, outside the `/sessions` set | — | no request (WARN) | — | — | 2 |
| model-refused | stack-platform | `--model opencode-go/deepseek-v4-flash` | — | no request | — | — | 2 |
| round-refused | stack-platform | `--round r2` | — | no request | — | — | 2 |
| attempt-refused | stack-platform | `AGENT_GATEWAY_ATTEMPT=0` | — | no request | — | — | 2 |
| interactive-refused | stack-platform | no `--run`, no `--recipe` | — | no request | — | — | 2 |
| no-caller-token | stack-platform | token file absent, no canary SA | — | no request | — | — | 2 |
| caller-sa-malformed | stack-platform | `AGENT_GATEWAY_CALLER_SA=agentstack-loop` | — | no request | — | — | 2 |
| caller-mint-fails | stack-platform | canary SA, mint fails | — | no request | — | — | 2 |
| caller-minted | stack-platform · gw-dispatch-bound | canary SA `platform-agents/agentstack-loop`, `AGENT_GATEWAY_RAIL=opencode` | dispatch `opencode-go/deepseek-v4-flash` on opencode (harness opencode) | `rail: opencode`, bind, minted bearer | opencode | `opencode-go/deepseek-v4-flash` | 0 |
| dispatch-opencode | stack-platform · gw-dispatch-bound | `AGENT_GATEWAY_RAIL=opencode` | dispatch `opencode-go/deepseek-v4-flash` on opencode (harness opencode) | `rail: opencode`, bind | opencode | `opencode-go/deepseek-v4-flash` | 0 |
| dispatch-claude-explicit | stack-platform · gw-dispatch-bound | `--harness claude`, `issue-42` r2 | dispatch `opencode-go/deepseek-v4-flash` on opencode (harness claude) | `harness: claude`, bind | claude | `opencode-go/deepseek-v4-flash` | 0 |
| dispatch-claude-subscription | stack-platform · gw-dispatch-bound | `--harness claude` | dispatch `claude/sonnet` on anthropic (harness claude) | `harness: claude`, bind | claude | `claude/sonnet` | 0 |
| dispatch-goose | stack-platform · gw-dispatch-bound | `--harness goose`, `AGENT_GATEWAY_URL=http://gateway.override.invalid:9000` | dispatch `deepseek/deepseek-v4-flash` on openrouter (harness goose) | `harness: goose`, bind → `http://gateway.override.invalid:9000` | goose | `deepseek/deepseek-v4-flash` | 0 |
| dispatch-codex | stack-platform · gw-dispatch-bound | `--harness codex`, `AGENT_GATEWAY_ROLE=prober` | dispatch `codex/gpt-6-astra` on codex (harness codex) | `role: prober`, `harness: codex`, bind | codex | `codex/gpt-6-astra` | 0 |
| dispatch-attempt-2 | stack-platform · gw-dispatch-bound | `AGENT_GATEWAY_ATTEMPT=2` | dispatch `opencode-go/deepseek-v4-flash` on opencode (harness opencode) | `attempt: 2`, bind | opencode | `opencode-go/deepseek-v4-flash` | 0 |
| dispatch-canary | stack-platform · gw-dispatch-bound | `AGENT_GATEWAY_ROLE=prober`, `AGENT_GATEWAY_CANARY=deepseek/deepseek-v4.1-flash@deepinfra` | dispatch `deepseek/deepseek-v4.1-flash` on openrouter (harness opencode) | `role: prober`, `canary: {model: deepseek/deepseek-v4.1-flash, provider: deepinfra}`, bind | opencode | `deepseek/deepseek-v4.1-flash` | 0 |
| defer | stack-platform · gw-defer | — | `defer` with a reason and a retry | bind | — | — | 1 |
| http-503 | stack-platform · gw-error | — | 503 error envelope | bind | — | — | 1 |
| unreachable | stack-platform · gw-error | — | no answer | bind | — | — | 1 |
| fallback-unreachable ⚖ | stack-platform · gw-error | `AGENT_GATEWAY_FALLBACK_EXIT=75` | no answer | bind | — | — | 75 |
| fallback-no-caller-token ⚖ | stack-platform | `AGENT_GATEWAY_FALLBACK_EXIT=75`, no token | — | no request | — | — | 75 |
| fallback-defer | stack-platform · gw-defer | `AGENT_GATEWAY_FALLBACK_EXIT=75` | `defer` with a reason and a retry | bind | — | — | 1 |
| fallback-model-refused | stack-platform | `AGENT_GATEWAY_FALLBACK_EXIT=75`, `--model …` | — | no request | — | — | 2 |

#### A key the gateway holds

Legend: every row launches repo `homelab` with `--task issue-42 --round 1`, a recipe and a caller token, at attempt 1. `knobs` = the environment the row sets beyond the world (`—` = none). `reply` = the answer to the `POST /sessions`: the row's own status and error code, in the error envelope of world `gw-error`; a `message` the cell states is the envelope's. `calls?` = the calls the launcher sends, in order. `rc?` = the launcher's exit from the admission. `refusal?` = the `PREFLIGHT REFUSED: …` line on stderr, whole (`—` = no such line; the admission's own fail-closed line is printed in every row).

| description | world | knobs | reply | calls? | rc? | refusal? |
|---|---|---|---|---|---|---|
| a held key is refused | stack-platform · gw-error | — | 409 `held` | `POST /sessions` | 3 | `PREFLIGHT REFUSED: gateway held — (task=issue-42, round=1) is owned by a live session; resume/wait, don't fork (workflow.md idempotency key).` |
| a wrapper's fallback exit does not take a held key | stack-platform · gw-error | `AGENT_GATEWAY_FALLBACK_EXIT=75` | 409 `held` | `POST /sessions` | 3 | `PREFLIGHT REFUSED: gateway held — (task=issue-42, round=1) is owned by a live session; resume/wait, don't fork (workflow.md idempotency key).` |
| a 409 with another code is a fail-closed ⚖ | stack-platform · gw-error | — | 409 `outcome-conflict` | `POST /sessions` | 1 | — |
| a held key under a long message is still held ⚖ | stack-platform · gw-error | — | 409 `held`, with a `message` of 5000 `x` | `POST /sessions` | 3 | `PREFLIGHT REFUSED: gateway held — (task=issue-42, round=1) is owned by a live session; resume/wait, don't fork (workflow.md idempotency key).` |

#### What an exit does to the session

Legend: every row is a launch of repo `homelab` with `--task issue-42 --round 1` that world `gw-dispatch-bound`, unchanged, has dispatched — so it holds the session `s-coord-1`, and its pod name is `agent-homelab-issue-42-r1` in namespace `homelab`. `pod_created`: `yes` = the create was sent and is not known to have failed; `yes, and it failed` = it was sent, and answered with a failure or was ended for its time; `no` = it was not sent. `pod` = what the pod read answers for that name at the exit: a phase, `none` (no such pod) or `unreadable` (the read fails); `—` = the row reads no pod; `<phase>, of session <id>` = the read, which then asks for the label too, answers that phase and that value of the label, and `<phase>, of no session` = it answers that phase and no label. `pod_read?` = whether the pod was asked for (one read sent, whatever it answers). `released?` = whether one `DELETE /sessions/s-coord-1` is sent. `left_line?` = the `→ session …` line on stderr, whole (`—` = no such line).

| description | world | pod_created | pod | pod_read? | released? | left_line? |
|---|---|---|---|---|---|---|
| an exit before the pod create releases the session | stack-platform · gw-dispatch-bound | no | — | no | yes | — |
| an exit while the pod runs leaves the session to its ride ⚖ | stack-platform · gw-dispatch-bound | yes | Running | yes | no | `→ session s-coord-1 left to its ride — pod homelab/agent-homelab-issue-42-r1 (Running)` |
| a pending pod is still the ride | stack-platform · gw-dispatch-bound | yes | Pending | yes | no | `→ session s-coord-1 left to its ride — pod homelab/agent-homelab-issue-42-r1 (Pending)` |
| a succeeded pod's session is released | stack-platform · gw-dispatch-bound | yes | Succeeded | yes | yes | — |
| a failed pod's session is released | stack-platform · gw-dispatch-bound | yes | Failed | yes | yes | — |
| a pod that is gone holds no session | stack-platform · gw-dispatch-bound | yes | none | yes | yes | — |
| a pod read that fails releases nothing ⚖ | stack-platform · gw-dispatch-bound | yes | unreadable | yes | no | `→ session s-coord-1 left to its ride — pod homelab/agent-homelab-issue-42-r1 unreadable` |
| a failed create beside another session's pod releases the session ⚖ | stack-platform · gw-dispatch-bound | yes, and it failed | Running, of session `s-other` | yes | yes | `→ session s-coord-1 released — pod homelab/agent-homelab-issue-42-r1 (Running) is session s-other's ride` |
| a failed create beside its own session's pod leaves it ⚖ | stack-platform · gw-dispatch-bound | yes, and it failed | Running, of session `s-coord-1` | yes | no | `→ session s-coord-1 left to its ride — pod homelab/agent-homelab-issue-42-r1 (Running)` |
| a failed create beside a pod with no session label leaves it ⚖ | stack-platform · gw-dispatch-bound | yes, and it failed | Pending, of no session | yes | no | `→ session s-coord-1 left to its ride — pod homelab/agent-homelab-issue-42-r1 (Pending)` |

#### What the pod read answers

Legend: every row reads the pod `agent-homelab-issue-42-r1` in namespace `homelab`. `kubectl_rc` and `stdout` = the exit code and the text the `kubectl` call answers (`(empty)` = no text). `answer?` = what the exit's decision is given: a phase, `none` (no such pod) or `unreadable`, the words of the table above. A `stdout` given as two texts with `then` between them is two lines; the rows that state two are the read after a create that failed, and their `answer?` is in the words of the table above.

| description | world | kubectl_rc | stdout | answer? |
|---|---|---|---|---|
| a pod with a phase | stack-platform | 0 | `Running` | Running |
| no text is no such pod ⚖ | stack-platform | 0 | (empty) | none |
| a read that fails is not no such pod | stack-platform | 1 | (empty) | unreadable |
| a read that fails is not believed, whatever it printed | stack-platform | 1 | `Succeeded` | unreadable |
| the read after a failed create answers the pod's session | stack-platform | 0 | `Running`, then `s-other` | Running, of session `s-other` |
| a pod with no session label after a failed create | stack-platform | 0 | `Running`, then (empty) | Running, of no session |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-ADMIT-LAUNCHER.md"

</details>

### LAUNCH-ADMIT-NO-MODEL

**The launcher names no model and holds no latch.** Model, rail, harness, capacity and the context
window are the gateway's answer to one request; the launcher's request carries
`(stack, role, task, round, attempt, bind)` and optionally an explicit harness — no model, no chain,
no deny list, no labels, no urgency, no key reference
([context-and-autonomy.md §Interfaces](../../../docs/spikes/context-and-autonomy.md#interfaces-are-redrawn-at-the-cut-operator-2026-10-05):
"the consumer's real question is may this unit run now, with which harness, and what goes in the
pod's env"). On a gateway ride the old region is skipped whole: the router consult, the rail
degrade, the chainless guard, the model-id parse and the FU-088 gates (:256–262, :347–715).

⚑ gap — **the old path is still in the launcher, and no ride takes it**: the proxy it asked is deleted
(#4822), so a ride the gateway does not admit is refused before any request (`PREFLIGHT REFUSED`, exit 2)
unless its caller names a proxy address of its own (`AGENT_OPENROUTER_PROXY`; unverified — no row). `AGENT_GATEWAY_FALLBACK_EXIT` does not change that exit
(unverified — no row). Its sites are
the launcher choosing for itself. Counted on non-comment lines of the island's members on this
branch (method: `grep -v '^\s*#'` then the endpoint or literal; §Interfaces' 33 for the launcher
is a different method — it counted every routing-shaped statement, these count call sites):

| site | where | count | replaced by |
|---|---|---|---|
| `POST /route` (9-field body: stack, task, role, session, key_ref, chain, deny, labels, urgency) | `agent-session.sh` :368–402 (`REPLAY:route-request`) | 1 call + 1 request assembly (+ 1 `gh issue view` for the labels) | GW-SESSIONS-ADMIT |
| `GET /router-status` (credit floor, capacity down, serving classes) | `agent-session.sh` :496 (`REPLAY:rail-degrade`), :3903 (`REPLAY:strike-retry`) | 2 | GW-SESSIONS-CAPACITY's defer; GW-SESSIONS-RETRY |
| `GET /opencode-limit` (Go window latch) | `agent-session.sh` :2822 (`REPLAY:fu088-gates`) | 1 | GW-SESSIONS-CAPACITY |
| `subscription-latch.sh --pick-rail` (answers `anthropic`; it sends no request) | `agent-session.sh` :2922 | 1 | GW-SESSIONS-CAPACITY |
| `POST /report` + the pod's `AGENT_REPORT_URL` | `agent-session.sh` :3735, :3738 (`REPLAY:router-report`), :3159 | 2 + 1 | GW-SESSIONS-OUTCOME ([LAUNCH-OUTCOME-GATEWAY](outcome.md#launch-outcome-gateway)) |
| `model_id.py --shell` parse of a launcher-held model id | `agent-session.sh` :686, :689, :692 (`REPLAY:model-id-resolution`) | 3 | GW-MODEL-RESOLVE (the gateway strips the rail prefix) |
| model literals (`openrouter/deepseek/deepseek-v4-flash` default, `claude/haiku` fallback ×2, the Go 1 000 000-token window ×2, the claude-default swap ×2) | `agent-session.sh` :101, :590, :1599, :2208, :2213, :2854, :2956 | 7 lines | the policy's tier lists; `context_tokens` (GW-SESSIONS-ENV) |
| the chainless guard (a stack without `workerModel` must be routed authoritatively) | `agent-session.sh` :631 (`REPLAY:chainless-guard`) | 1 | nothing — no chain exists to guard |
| claim knobs read for routing (`workerModel`, `workerModelFallbacks`, `routerMode`, `modelDeny`, `subscriptionFallback`) | `agent-session.sh` `_srow` reads | 9 reads | the claim's `modelDeny` projected into the gateway policy (§Interfaces "Claim") |
| the pricing table (`_MODEL_PRICE`, 10 ids) + the default `--model` | `estimate_budget.py` :89–100, :666 | 11 | [LAUNCH-BUDGET-CR](budget.md#launch-budget-cr)'s ⚑ gap |

The old path's behaviour is still pinned by replay — so that it keeps working until it is deleted,
not as the contract: `route-request/*`, `rail-degrade` (`agents/rail-degrade-replay.sh`),
`go-rail-latch`, `fu088-ladder`, `model-id-carrier`, `pick-rail/*`, `strike-retry`,
`router-report-*`. The launcher's half of the old routing rules is
[docs/agents/model-routing.md](../../../docs/agents/model-routing.md).

_Evidence: none yet — unverified._
