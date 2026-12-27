---
id: IF-SITTING
use-cases: []
---
# Sitting — what the launcher does, stage by stage

## Interface — the machine half

| requirement | declared record | proven by |
|---|---|---|
| [INTAKE-SITTING-ADMIT](#intake-sitting-admit) | `scripts/sitting.sh` | `rule()`-labelled cases that run the script |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [INTAKE-SITTING-ADMIT](#intake-sitting-admit) | admission | 🚧 WIP — no evidence publisher for this root (`admitted-on-anthropic`, `deferred-at-a-limit`, `go-rail-released-unused`, `gateway-answers-503`, `author-fails-ruling-nothing`, `lens-deferred-at-a-limit`, `repair-deferred-at-a-limit` pass locally against `scripts/sitting.sh`) |

## Admission

### INTAKE-SITTING-ADMIT

Every LLM session of a sitting — the author, each review lens, the repair — is admitted by the gateway on its own before it starts, and released when it ends (unverified by a row — the release of a lens's and of the repair's session). The launcher asks with one `POST <gateway>/sessions` per session, `<gateway>` being `AGENT_GATEWAY_URL` (unverified by a row — the default, the cluster's Service), as the caller whose token the file `AGENT_GATEWAY_CALLER_TOKEN_FILE` holds ([INTAKE-ACCESS-GATEWAY](access.md#intake-access-gateway)) (unverified by a row — the caller's token on the request); what the gateway answers is the supplier's ([GW-SESSIONS-ADMIT](../../../gateway/specs/endpoints/sessions.md#gw-sessions-admit)). A sitting whose selection is empty or holds asks for nothing (unverified by a row).

**What it asks for.** The request body is Request Q for every session, and only `<task>` differs: `intake-<island>-<day><suffix>`, where `<island>` is `ISLAND` with each `/` written `-` (unverified by a row — a stack island's name), `<day>` is the UTC date the launcher started on, as `YYYY-MM-DD`, and `<suffix>` is empty for the author, `-lens-unit-<i>` or `-lens-rows-<i>` for a lens, and `-repair` for the repair. So a sitting asks for the platform's `coordinator` role, the `heavy` tier, the strongest model of that tier and one harness, `claude`. It names no rail and no model: both are the gateway's answer.

**When a lens or the repair is asked for.** Both need `REVIEW=review-repair` (unverified by a row — any other value) and at least one `INTAKE-HOLD` line of the author's output that the launcher keeps. It keeps a line that names an issue of the island's repo, that a `queue` or `goal` ruling of this run names, and that asks for at least one label the launcher may add (unverified by a row — a line that is dropped, and a sitting that keeps none).

A `unit:` line of the author's output gets the unit lens and a `rows:` line the rows lens (unverified by a row — the rows lens). The launcher keeps a line whose first issue is in the island's repo and whose issues all were ruled `queue` or `goal` by this run, and drops a duplicate; `i` numbers the kept lines from 0 in the order the author printed them, both kinds counted together (unverified by a row — a dropped line, a duplicate, a second line). A kept line's lens is not asked for when (unverified by a row):

- the run's lens cap, `INTAKE_REVIEW_LENS_MAX` (default 3), is used up;
- the run's deadline leaves no room;
- its base commit is not readable in the clone;
- for a rows lens, also: the pinned snippets release is unavailable, or the issue has nothing to mask.

The repair is asked for once, after the last lens, whatever the lenses returned (unverified by a row — a lens that ran and failed), unless `islands/intake/rules/intake.md` is missing or empty, or the run's deadline leaves no room (unverified by a row).

**Admitted.** A session is admitted when the answer is a `dispatch` the launcher can use (the unusable one is below) whose `rail` is not `opencode` and whose `model` does not contain `opencode-go/`. It then runs `claude` with every entry of the answer's `env` added to its environment (unverified by a row — the third entry of Answer D1, `ANTHROPIC_MODEL`) and `--model` set, on the rail `anthropic`, to the answer's `env.ANTHROPIC_MODEL` (unverified by a row — that the value is `env`'s and not the answer's `model` without its prefix). On any other admitted rail `--model` is the answer's `model`, on the rail `codex` without its leading `codex/` (unverified by a row — the `--model` of a dispatch on a rail other than `anthropic`). When the session ends the launcher releases it: `DELETE <gateway>/sessions/<id>`, `<id>` the answer's `session.id`. The receipt of a sitting whose author was admitted carries `rail` = `gateway:<the answer's rail>` and `model` = that `--model` value. A sitting whose author was admitted and exits 0 exits 0, whatever it ruled.

**Not admitted.** In each case below no `claude` runs for that session, and `<why>` is the text the launcher gives:

- the answer is a `defer` with reason `R` — a subscription at its limit arrives this way, as the gateway's reason (`rail-window`): `<why>` = `the gateway deferred [R]`. No session exists, so nothing is released.
- the answer is not a usable verdict — a status other than 200, no answer at all, a 200 that is neither verdict (unverified by a row — the last two): `<why>` = `the gateway deferred [<cause>]`, where `<cause>` for a status `S` other than 200 is `gateway-http S: ` followed by the first 200 characters of the answer's body (unverified by a row — a body longer than 200 characters). Nothing is released.
- the answer is a `dispatch` the launcher cannot use — its `harness` is not `claude`, its `env` is not a map of strings or lacks `ANTHROPIC_MODEL`, it names no `model`, or its `session.id` is not 1–64 characters of letters, digits, `_` and `-`: a session exists, so the launcher releases it at once, and `<why>` = `the gateway deferred [dispatch-unusable: <what was wrong>]` (unverified by a row).
- there is no caller token: no request is sent, and `<why>` = `the gateway deferred [refused-before-request: no gateway caller identity]` (unverified by a row).
- the answer is a usable `dispatch` on the [Go rail](../../../docs/glossary.md) — `rail` is `opencode`, or `model` contains `opencode-go/` (unverified by a row — a dispatch that meets only one of the two): the launcher releases the session at once, unused, and `<why>` = `the gateway answered on the Go rail (<rail> <model>) — released unused`.

⚖ Nothing of a sitting runs on the Go rail. The alternative not taken is to run the session on whatever the gateway dispatched: which models author an island's work is limited on purpose, and widening that is the operator's ruling.

**What a refusal does** depends on the session:

- **the author** — the sitting has no session to rule with: the launcher prints `island-intake: <why> — exit 1, Argo retries with backoff` on stdout, writes no receipt and exits 1; the workflow's retry holds the next attempt.
- **a lens** — that lens does not run. The receipt's `review.lenses` gains the entry `{"lens": <unit|rows>, "unit": <i>, "status": "deferred: <why>", "runs": 0, "rail": "", "model": ""}`, and the sitting goes on to the next lens (unverified by a row) and then the repair: a lens never holds the queue.
- **the repair** — the repair does not run. The receipt's `review.repair` is `{"status": "deferred: <why>", "rail": "", "model": ""}`, and the sitting goes on to its label belt (unverified by a row) and its receipt; its exit status is what it would have been.

A lens or the repair refused by anything but a `defer` is recorded the same way, with that refusal's `<why>` (unverified by a row).

⚖ A refused lens or repair does not end the sitting. The alternative not taken is the author's answer to the same refusal, exit 1 and the workflow's retry: by then the author's rulings are written, and the review never holds the queue ([`rules/intake.md`](../rules/intake.md) §Review and repair).

⚖ A refused author ends the pod with exit 1 and leaves the wait to the workflow's retry. The alternative not taken is to wait inside the pod for the gateway's `retry_after_s`: the pod would hold its selection, already read, for as long as the limit lasts, and the retry reads a fresh one.

**A limit met after admission.** An author session that exits non-zero (an upstream 429 mid-session, the timeout) having ruled nothing is a failed sitting, not a quiet day: the launcher releases the session, writes its receipt, prints `island-intake: <ISLAND> — the author session failed and ruled nothing — exit 1, Argo retries` on stdout and exits 1 (unverified by a row — an author that fails after ruling at least one input: exit 0).

⚖ Exit 1 for a failed author that ruled nothing, where a quiet day exits 0. The alternative not taken is exit 0: the inputs would then wait, unruled, for the next day's run, where the retry sits again on the next model the gateway admits.

No `**World:**` line: each row's cells and the named blocks, read through the Legend, are the whole input.

#### The author's admission

| description | gateway answers | the author's `claude` | request? | claude? | release? | stdout line? | receipt? | exit? |
|---|---|---|---|---|---|---|---|---|
| admitted-on-anthropic | 200, Answer D1 | exits 0, prints nothing | one `POST http://gw.test/sessions`, body Request Q with `<task>` = `intake-gateway-<day>` | run once: `--model gw-model`; `ANTHROPIC_BASE_URL=http://gw.test/anthropic` and `ANTHROPIC_AUTH_TOKEN=gws_STUB` in its environment | `DELETE http://gw.test/sessions/s-1` | — | `rail` `gateway:anthropic`, `model` `gw-model` | 0 |
| deferred-at-a-limit ⚖ | 200, Answer F1 | — | as the first row | not run | none | `island-intake: the gateway deferred [rail-window] — exit 1, Argo retries with backoff` | none written | 1 |
| go-rail-released-unused ⚖ | 200, Answer D2 | — | as the first row | not run | `DELETE http://gw.test/sessions/s-go` | `island-intake: the gateway answered on the Go rail (opencode opencode-go/claude-haiku-5-5) — released unused — exit 1, Argo retries with backoff` | none written | 1 |
| gateway-answers-503 | 503, the body `{"error":"down"}` | — | as the first row | not run | none | `island-intake: the gateway deferred [gateway-http 503: {"error":"down"}] — exit 1, Argo retries with backoff` | none written | 1 |
| author-fails-ruling-nothing ⚖ | 200, Answer D1 | exits 1, prints nothing | as the first row | as the first row | as the first row | `island-intake: gateway — the author session failed and ruled nothing — exit 1, Argo retries` | as the first row | 1 |

Legend: every row runs the launcher with `ISLAND=gateway`, `MODE=apply`, `AGENT_GATEWAY_URL=http://gw.test`, a caller token file that holds a token, and a selection that offers one input, so the sitting reaches its admission. `gateway answers` = the HTTP status and body the recording `curl` gives the `POST`. `the author's claude` = what the recording `claude` does when run; `—` = it is not run; `prints nothing` = it rules no input: an author's rulings are lines of its output. Which input the selection offers, and whatever else of its environment the launcher needs before it reaches its admission, is the case's own set-up and moves no `?` cell. The answer blocks are cut down to the members the launcher reads — a real dispatch carries more (the supplier's schema) — and `gws_STUB` stands for a session token. `<day>` = the UTC date of the run, `YYYY-MM-DD`. `request?` = the `POST`s to `<gateway>/sessions` that `curl` recorded, with their bodies. `claude?` = how often `claude` was run, with the `--model` value and the two environment entries it saw. `release?` = the `DELETE` that `curl` recorded; `none` = no `DELETE`. `stdout line?` = a line the launcher's stdout holds, whole; `—` = no line is asked of this row. `receipt?` = the two fields of the receipt the launcher wrote; `none written` = it wrote no receipt. `exit?` = the launcher's exit status.

#### A lens's and the repair's admission

| description | before this request | gateway answers this request | task? | claude for it? | receipt? | then? |
|---|---|---|---|---|---|---|
| lens-deferred-at-a-limit ⚖ | the author, admitted on Answer D1, ruled its one input `queue`, held one issue for labels and named it in one `unit:` line whose base commit the clone holds, and in no `rows:` line | 200, Answer F1 | `intake-gateway-<day>-lens-unit-0` | not run | `review.lenses` is the one entry `{"lens": "unit", "unit": 0, "status": "deferred: the gateway deferred [rail-window]", "runs": 0, "rail": "", "model": ""}` | the next request is the repair's, `<task>` = `intake-gateway-<day>-repair` |
| repair-deferred-at-a-limit ⚖ | as the first row, and the unit lens's request was answered 200, Answer D1, and its `claude` exited 0 | 200, Answer F1 | `intake-gateway-<day>-repair` | not run | `review.repair` is `{"status": "deferred: the gateway deferred [rail-window]", "rail": "", "model": ""}` | no later `POST` to `<gateway>/sessions`; exit 0 |

Legend: the first table's Legend holds, with `REVIEW=review-repair`. `before this request` = what the sitting did up to the request the row is about; every request the cell does not name was answered 200, Answer D1. `gateway answers this request` = the status and body `curl` gives the request the row is about: the first one after those `before this request` names. `task?` = the `task` of that request, as `curl` recorded it. `claude for it?` = whether `claude` was run for that session. `receipt?` = the named part of the receipt the launcher wrote. `then?` = what the launcher did next, read from `curl`'s record and the exit status.

Request Q:

```json
{"stack":"platform","role":"coordinator","task":"<task>","round":0,"tier":"heavy","prefer":"strongest","harness":"claude"}
```

Answer D1:

```json
{"decision":"dispatch","session":{"id":"s-1","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/gw-model","env":{"ANTHROPIC_BASE_URL":"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"gw-model"},"context_tokens":200000}
```

Answer D2:

```json
{"decision":"dispatch","session":{"id":"s-go","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},"rail":"opencode","harness":"claude","model":"opencode-go/claude-haiku-5-5","env":{"ANTHROPIC_BASE_URL":"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"claude-haiku-5-5"},"context_tokens":200000}
```

Answer F1:

```json
{"decision":"defer","reason":"rail-window","retry_after_s":600}
```

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-SITTING-ADMIT.md"

</details>
