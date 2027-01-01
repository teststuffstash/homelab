---
id: IF-SITTING
use-cases: []
---
# Sitting — what the launcher does, stage by stage

## Interface — the machine half

| requirement | declared record | proven by |
|---|---|---|
| [INTAKE-SITTING-ADMIT](#intake-sitting-admit) | `scripts/sitting.sh` | `rule()`-labelled cases that run the script |
| [INTAKE-SITTING-MASK](#intake-sitting-mask) | `scripts/sitting.sh` | `rule()`-labelled cases that run the script |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [INTAKE-SITTING-ADMIT](#intake-sitting-admit) | admission | 🚧 WIP — no evidence publisher for this root (`admitted-on-anthropic`, `admitted-on-codex-at-a-limit`, `deferred-at-a-limit`, `go-rail-released-unused`, `gateway-answers-503`, `author-fails-ruling-nothing`, `lens-deferred-at-a-limit`, `repair-deferred-at-a-limit`, `repair-admitted-on-codex` pass locally against `scripts/sitting.sh`) |
| [INTAKE-SITTING-MASK](#intake-sitting-mask) | the mask | 🚧 WIP — no evidence publisher for this root (`at-the-margin`, `indented-under-a-list-item`, `fenced-page-with-its-own-headings`, `in-a-quote`, `one-table-indented-among-two`, `header-without-separator`, `one-of-two-unkeyed`, `no-decision-table` pass locally against `scripts/sitting.sh`) |

## Admission

### INTAKE-SITTING-ADMIT

Every LLM session of a sitting — the author, each review lens, the repair — is admitted by the gateway on its own before it starts, and released when it ends (unverified by a row — the release of a lens's session, and of a repair's on `claude`). The launcher asks with one `POST <gateway>/sessions` per session, or with two (The second ask, below), `<gateway>` being `AGENT_GATEWAY_URL` (unverified by a row — the default, the cluster's Service), as the caller whose token the file `AGENT_GATEWAY_CALLER_TOKEN_FILE` holds ([INTAKE-ACCESS-GATEWAY](access.md#intake-access-gateway)) (unverified by a row — the caller's token on the request); what the gateway answers is the supplier's ([GW-SESSIONS-ADMIT](../../../gateway/specs/endpoints/sessions.md#gw-sessions-admit)). A sitting whose selection is empty or holds asks for nothing (unverified by a row).

**What it asks for.** The first request of every session has the body Request Q, and only `<task>` differs: `intake-<island>-<day><suffix>`, where `<island>` is `ISLAND` with each `/` written `-` (unverified by a row — a stack island's name), `<day>` is the UTC date the launcher started on, as `YYYY-MM-DD`, and `<suffix>` is empty for the author, `-lens-unit-<i>` or `-lens-rows-<i>` for a lens, and `-repair` for the repair. So a sitting asks for the platform's `coordinator` role, the `heavy` tier, the strongest model of that tier and, in each request, one harness: `claude` first. It names no rail and no model: both are the gateway's answer.

**The second ask.** For the author and for the repair, a first request that is answered with a `defer`, or with a usable `dispatch` on the Go rail (released unused, below), is followed by one more `POST <gateway>/sessions` for the same session: the body Request QC — Request Q with the harness `codex` — and the same `<task>`. Before it the launcher prints `island-intake: <why> — asking for codex` on stdout, `<why>` the first answer's. The second answer is final: it admits the session or refuses it as described below, and a refusal's `<why>` is then the second answer's. A first request refused in any other way (an answer that is not a usable verdict, a dispatch the launcher cannot use, no caller token) is not followed by a second (unverified by a row — the unusable dispatch and the missing token). A lens is asked for once, with Request Q (unverified by a row — the body of a lens's request).

⚖ Two requests, each naming one harness, `claude` first. The alternative not taken is one request that names no harness, so that the harness follows the cell the gateway picks ([GW-SESSIONS-ADMIT](../../../gateway/specs/endpoints/sessions.md#gw-sessions-admit)): the gateway walks the role's rails in the role's order, a Go cell can be reached before a codex one, and the sitting would release that answer unused without ever asking for codex.

⚖ No second request after an answer that is not a usable verdict. The alternative not taken is to ask again after every refusal: a gateway that answers 503, or nothing, has said nothing about a subscription's limit, and the same gateway would answer the second request.

⚖ A lens runs on `claude` only. The alternative not taken is a lens on codex: a lens is confined by the tool list its `claude` is started with, and the codex harness has no equal bound. A lens that is not admitted is not run, and the repair goes on (What a refusal does, below).

**When a lens or the repair is asked for.** Both need `REVIEW=review-repair` (unverified by a row — any other value) and at least one `INTAKE-HOLD` line of the author's output that the launcher keeps. It keeps a line that names an issue of the island's repo, that a `queue` or `goal` ruling of this run names, and that asks for at least one label the launcher may add (unverified by a row — a line that is dropped, and a sitting that keeps none).

A `unit:` line of the author's output gets the unit lens and a `rows:` line the rows lens ([INTAKE-SITTING-MASK](#intake-sitting-mask)). The launcher keeps a line whose first issue is in the island's repo and whose issues all were ruled `queue` or `goal` by this run, and drops a duplicate; `i` numbers the kept lines from 0 in the order the author printed them, both kinds counted together (unverified by a row — a dropped line, a duplicate). A kept line's lens is not asked for when (unverified by a row — every case but a mask that is not complete):

- the run's lens cap, `INTAKE_REVIEW_LENS_MAX` (default 3), is used up;
- the run's deadline leaves no room;
- its base commit is not readable in the clone;
- for a rows lens, also: the pinned snippets release is unavailable, or the mask of its issue is not complete ([INTAKE-SITTING-MASK](#intake-sitting-mask)).

The repair is asked for after the last lens, as one session, whatever the lenses returned (unverified by a row — a lens that ran and failed), unless `islands/intake/rules/intake.md` is missing or empty, or the run's deadline leaves no room (unverified by a row).

**Admitted.** A session is admitted when the answer is a `dispatch` the launcher can use (the unusable one is below) whose `rail` is not `opencode` and whose `model` does not contain `opencode-go/`. The launcher then runs the harness the request named, with every entry of the answer's `env` added to its environment:

- **`claude`** (Request Q) — `claude`, with `--model` set, on the rail `anthropic`, to the answer's `env.ANTHROPIC_MODEL` (unverified by a row — the third entry of Answer D1, `ANTHROPIC_MODEL`, in the environment; that the value is `env`'s and not the answer's `model` without its prefix). On any other admitted rail `--model` is the answer's `model`, on the rail `codex` without its leading `codex/` (unverified by a row — the `--model` of a dispatch on a rail other than `anthropic`). The session's model is that `--model` value.
- **`codex`** (Request QC) — `agent-codex`, started once through the codex arm of `agents/harness-run.sh`, with the text of the prompt the `claude` of that session would be given (unverified by a row — that `agent-codex` is reached through that arm; the prompt; the entry `OPENAI_API_KEY` in the environment). No `claude` runs for that session. What the launcher reads as the session's output — an author's rulings, a repair's answers — is the session's last message (unverified by a row). The session's model is the answer's `model` without its leading `codex/` (unverified by a row — that the value is the answer's `model` and not `env`'s `CODEX_MODEL`).

When the session ends the launcher releases it: `DELETE <gateway>/sessions/<id>`, `<id>` the answer's `session.id`. The receipt of a sitting whose author was admitted carries `rail` = `gateway:<the answer's rail>` and `model` = the session's model. The receipt's `review.repair` of a repair whose session was admitted and exited 0 is `{"status": "ran", "rail": "gateway:<the answer's rail>", "model": <the session's model>}` (unverified by a row — a repair on `claude`). A sitting whose author was admitted and exits 0 exits 0, whatever it ruled.

**Not admitted.** Each case below is the answer to one request: no harness is run on that answer, and `<why>` is the text the launcher gives for it. A session is refused when the last request the launcher sent for it ends in one of these cases (the author and the repair: The second ask, above):

- the answer is a `defer` with reason `R` — a subscription at its limit arrives this way, as the gateway's reason (`rail-window`): `<why>` = `the gateway deferred [R]`. No session exists, so nothing is released.
- the answer is not a usable verdict — a status other than 200, no answer at all, a 200 that is neither verdict (unverified by a row — the last two): `<why>` = `the gateway deferred [<cause>]`, where `<cause>` for a status `S` other than 200 is `gateway-http S: ` followed by the first 200 characters of the answer's body (unverified by a row — a body longer than 200 characters). Nothing is released.
- the answer is a `dispatch` the launcher cannot use — its `harness` is not the one the request named, its `env` is not a map of strings or lacks that harness's model entry (`ANTHROPIC_MODEL` for `claude`, `CODEX_MODEL` for `codex`), it names no `model`, or its `session.id` is not 1–64 characters of letters, digits, `_` and `-`: a session exists, so the launcher releases it at once, and `<why>` = `the gateway deferred [dispatch-unusable: <what was wrong>]` (unverified by a row).
- there is no caller token: no request is sent, and `<why>` = `the gateway deferred [refused-before-request: no gateway caller identity]` (unverified by a row).
- the answer is a usable `dispatch` on the [Go rail](../../../docs/glossary.md) — `rail` is `opencode`, or `model` contains `opencode-go/` (unverified by a row — a dispatch that meets only one of the two): the launcher releases the session at once, unused, and `<why>` = `the gateway answered on the Go rail (<rail> <model>) — released unused` (unverified by a row — a Go-rail answer to the last request of a session: the refusal it then gives).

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

| description | gateway answers | gateway answers the second ask | the author's harness | request? | harness? | release? | stdout line? | receipt? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| admitted-on-anthropic | 200, Answer D1 | — | exits 0, prints nothing | one `POST http://gw.test/sessions`, body Request Q with `<task>` = `intake-gateway-<day>` | `claude` run once: `--model gw-model`; `ANTHROPIC_BASE_URL=http://gw.test/anthropic` and `ANTHROPIC_AUTH_TOKEN=gws_STUB` in its environment; `agent-codex` not run | `DELETE http://gw.test/sessions/s-1` | — | `rail` `gateway:anthropic`, `model` `gw-model` | 0 |
| admitted-on-codex-at-a-limit ⚖ | 200, Answer F1 | 200, Answer D3 | exits 0, prints nothing | two `POST http://gw.test/sessions`, both with `<task>` = `intake-gateway-<day>`: body Request Q, then body Request QC | `agent-codex` run once: `CODEX_MODEL=gw-codex-model` and `OPENAI_BASE_URL=http://gw.test/openai/v1` in its environment; `claude` not run | `DELETE http://gw.test/sessions/s-cx` | `island-intake: the gateway deferred [rail-window] — asking for codex` | `rail` `gateway:codex`, `model` `gw-codex-model` | 0 |
| deferred-at-a-limit ⚖ | 200, Answer F1 | 200, Answer F2 | — | as the second row | none run | none | `island-intake: the gateway deferred [rail-capacity] — exit 1, Argo retries with backoff` | none written | 1 |
| go-rail-released-unused ⚖ | 200, Answer D2 | 200, Answer F2 | — | as the second row | none run | `DELETE http://gw.test/sessions/s-go` | `island-intake: the gateway answered on the Go rail (opencode opencode-go/claude-haiku-5-5) — released unused — asking for codex` | none written | 1 |
| gateway-answers-503 ⚖ | 503, the body `{"error":"down"}` | — | — | as the first row | none run | none | `island-intake: the gateway deferred [gateway-http 503: {"error":"down"}] — exit 1, Argo retries with backoff` | none written | 1 |
| author-fails-ruling-nothing ⚖ | 200, Answer D1 | — | exits 1, prints nothing | as the first row | as the first row | as the first row | `island-intake: gateway — the author session failed and ruled nothing — exit 1, Argo retries` | as the first row | 1 |

Legend: every row runs the launcher with `ISLAND=gateway`, `MODE=apply`, `AGENT_GATEWAY_URL=http://gw.test`, a caller token file that holds a token, and a selection that offers one input, so the sitting reaches its admission. `gateway answers` = the HTTP status and body the recording `curl` gives the first `POST` to `<gateway>/sessions`. `gateway answers the second ask` = the status and body it gives a second `POST` there; `—` = the case gives `curl` no second answer, and a second `POST` would get none. `the author's harness` = what the recording stand-in of the harness the admitting answer names does when run — `claude` for Answer D1, `agent-codex` for Answer D3; `—` = no answer of the row admits the author, so neither is run; `prints nothing` = it rules no input: an author's rulings are lines of its output — for `agent-codex`, of its last message, and the stand-in then records no message. Which input the selection offers, and whatever else of its environment the launcher needs before it reaches its admission, is the case's own set-up and moves no `?` cell. The answer blocks are cut down to the members the launcher reads — a real dispatch carries more (the supplier's schema) — and `gws_STUB` stands for a session token. `<day>` = the UTC date of the run, `YYYY-MM-DD`. `request?` = the `POST`s to `<gateway>/sessions` that `curl` recorded, in order, with their bodies. `harness?` = how often each of `claude` and `agent-codex` was run — `claude` with the `--model` value and the two environment entries it saw, `agent-codex` with the two environment entries it saw; `none run` = neither was run. `release?` = every `DELETE` that `curl` recorded; `none` = no `DELETE`. `stdout line?` = a line the launcher's stdout holds, whole; `—` = no line is asked of this row. `receipt?` = the two fields of the receipt the launcher wrote; `none written` = it wrote no receipt. `exit?` = the launcher's exit status.

#### A lens's and the repair's admission

| description | before this request | gateway answers this request | gateway answers the second ask | task? | harness for it? | receipt? | then? |
|---|---|---|---|---|---|---|---|
| lens-deferred-at-a-limit ⚖ | the author, admitted on Answer D1, ruled its one input `queue`, held one issue for labels and named it in one `unit:` line whose base commit the clone holds, and in no `rows:` line | 200, Answer F1 | — | `intake-gateway-<day>-lens-unit-0`, in one request | none run | `review.lenses` is the one entry `{"lens": "unit", "unit": 0, "status": "deferred: the gateway deferred [rail-window]", "runs": 0, "rail": "", "model": ""}` | the next request is the repair's first: body Request Q with `<task>` = `intake-gateway-<day>-repair` |
| repair-deferred-at-a-limit ⚖ | as the first row, and the unit lens's request was answered 200, Answer D1, and its `claude` exited 0 | 200, Answer F1 | 200, Answer F2 | `intake-gateway-<day>-repair`, in two requests: body Request Q, then body Request QC | none run | `review.repair` is `{"status": "deferred: the gateway deferred [rail-capacity]", "rail": "", "model": ""}` | no later `POST` to `<gateway>/sessions`; exit 0 |
| repair-admitted-on-codex ⚖ | as the second row | 200, Answer F1 | 200, Answer D3; the repair's `agent-codex` exits 0 | as the second row | `agent-codex` run once: `CODEX_MODEL=gw-codex-model` and `OPENAI_BASE_URL=http://gw.test/openai/v1` in its environment; `claude` not run | `review.repair` is `{"status": "ran", "rail": "gateway:codex", "model": "gw-codex-model"}` | `DELETE http://gw.test/sessions/s-cx`, and no later `POST` to `<gateway>/sessions`; exit 0 |

Legend: the first table's Legend holds, with `REVIEW=review-repair`; `INTAKE_REVIEW_LENS_MAX` and `RUN_DEADLINE_S` are unset, so the lens cap is 3 and the run's deadline leaves room for every session a row names, and `islands/intake/rules/intake.md` is in the clone and not empty. `before this request` = what the sitting did up to the request the row is about; every request the cell does not name was answered 200, Answer D1. `gateway answers this request` = the status and body `curl` gives the request the row is about: the first one after those `before this request` names. `gateway answers the second ask` = the status and body `curl` gives the request after the one the row is about, when that request is the same session's second ask, and what the stand-in of the harness it admits does; `—` = the row names no such answer, and a request there is answered as every request the row does not name. `task?` = the `task` of the row's request, or of both its requests, as `curl` recorded them, with the body of each where the cell names one. `harness for it?` = which of `claude` and `agent-codex` was run for that session, read as the first table's `harness?`. `receipt?` = the named part of the receipt the launcher wrote. `then?` = what the launcher did next, read from `curl`'s record and the exit status.

Request Q:

```json
{"stack":"platform","role":"coordinator","task":"<task>","round":0,"tier":"heavy","prefer":"strongest","harness":"claude"}
```

Request QC:

```json
{"stack":"platform","role":"coordinator","task":"<task>","round":0,"tier":"heavy","prefer":"strongest","harness":"codex"}
```

Answer D1:

```json
{"decision":"dispatch","session":{"id":"s-1","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},"rail":"anthropic","harness":"claude","model":"claude/gw-model","env":{"ANTHROPIC_BASE_URL":"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"gw-model"},"context_tokens":200000}
```

Answer D2:

```json
{"decision":"dispatch","session":{"id":"s-go","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},"rail":"opencode","harness":"claude","model":"opencode-go/claude-haiku-5-5","env":{"ANTHROPIC_BASE_URL":"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"claude-haiku-5-5"},"context_tokens":200000}
```

Answer D3:

```json
{"decision":"dispatch","session":{"id":"s-cx","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},"rail":"codex","harness":"codex","model":"codex/gw-codex-model","env":{"OPENAI_BASE_URL":"http://gw.test/openai/v1","OPENAI_API_KEY":"gws_STUB","CODEX_MODEL":"gw-codex-model"},"context_tokens":null}
```

Answer F1:

```json
{"decision":"defer","reason":"rail-window","retry_after_s":600}
```

Answer F2:

```json
{"decision":"defer","reason":"rail-capacity","retry_after_s":60}
```

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-SITTING-ADMIT.md"

</details>

## The mask

### INTAKE-SITTING-MASK

The first pass of a rows lens reads a body's spec tables without their descriptions. Before the launcher asks for a rows lens it writes the **masked page** of the line's first issue, `masked/<n>.md` in the directory pass 1 is started in: that body's spec section, with the description cell of every row of every decision table replaced by a key. `<n>` is the issue's number.

**The spec section** runs from the first line of the body that starts with `## Spec changes` to the next line that starts a `## ` heading, or to the end of the body (unverified by a row — a section that ends with the body). A line inside a fenced code block is not a heading and ends nothing. A fenced code block opens at a line of three or more backticks, with or without an info word after them, and closes at the next line that holds at least as many backticks and nothing else (unverified by a row — a fence of three backticks; a fence of tildes; a fence the section never closes).

**A decision table** is a table whose header's first cell is `description`. Its header line is the line that holds that header, its separator line (`|---|…`) is the line under it, and its rows are the lines under that which start with `|`. A table counts wherever it stands in the section: at the margin, indented, inside a fenced code block, or in a Markdown quote, where each of its lines follows `> `. The indentation and the quote mark are set aside before a line is read as a table line (unverified by a row — a table that is quoted and indented at once; a quote mark with no space after it).

**The keys.** In the masked page the description cell of row `r` of the section's `t`-th decision table reads `r<t>.<r>`, both counted from 1 in the order of the section, and the header's first cell reads `row` (unverified by a row — the header's cell; that every other cell reads as authored). Every line of the section outside a decision table stands in the masked page as authored — the list line, the fence lines, a quoted heading (unverified by a row). A keyed table's own lines are expected at the margin, without the indentation or the quote mark that was set aside (unverified by a row).

**Complete, or no lens.** The mask is complete when the section has at least one header line and every header line heads a keyed table: its separator line follows it, and each of its rows carries a key (unverified by a row — a table with its header and separator lines whose rows are not all keyed). The rows lens is then asked for ([INTAKE-SITTING-ADMIT](#intake-sitting-admit)). In every other case no session is asked for that line, no pass runs, and the receipt's `review.lenses` gains the entry `{"lens": "rows", "unit": <i>, "status": <status>, "runs": 0, "rail": "", "model": ""}`, `<i>` being the line's number among the kept lines:

- the body has no spec section (unverified by a row), or the section has no header line — nothing to mask: `<status>` is `skipped: #<n> carries no description-keyed spec table (nothing to mask)`.
- `u` of the section's `h` header lines head no keyed table, `u` at least 1 — the mask failed: `<status>` is `failed: the mask left <u> of <h> description tables of #<n> unkeyed`, and the launcher prints `⚠ island-intake: rows lens <i> — the mask left <u> of <h> description tables of #<n> unkeyed` on stdout.

A mask that does not run to an answer (the release's code fails) is a failed mask too: `<status>` is `failed: the mask of #<n> did not run (rc <c>)`, printed the same way (unverified by a row).

In every one of these cases no masked page of that line reaches a session (unverified by a row — what the launcher's own working directory then holds at `masked/<n>.md`), the sitting goes on to its next lens (unverified by a row) and then to the repair, and its exit status is what it would have been (unverified by a row).

⚖ The mask is checked header line by header line. The alternative not taken is the count the launcher had, where one key anywhere makes the mask usable: a body with one table at the margin and one indented then gave pass 1 the second table's descriptions, and nothing recorded it.

⚖ A header line with no separator line under it is a failed mask, not a table to key. The alternative not taken keys its rows all the same: the pinned process reads a table only with its separator line, so the page that table is copied to would not join its rows to evidence either, and the record should show the author's slip before a ride copies it.

⚖ A failed mask is recorded and printed, and the sitting goes on. The alternative not taken ends the sitting with exit 1: by then the author's rulings are written, and the review never holds the queue ([`rules/intake.md`](../rules/intake.md) §Review and repair). A gauge with an alert on it is not taken either: the alert rules lie outside this island, and the receipt is the ledger of what a sitting did.

⚖ A table inside a fenced code block is masked. The alternative not taken leaves fenced text as written: a body gives a whole new page inside a fence, and that page's descriptions are the ones the lens must not read first.

⚖ A section with no header line is a skip, not a failed mask, and prints no line. The alternative not taken fails the mask of every section that holds a table and yields no key: a table whose header's first cell is not `description` has no description a first pass could read and no row for a rows lens — a body gives an index row or an interface row as such a table — so a `⚠` line there would report a leak that did not happen. A table that has the `description` header and is not keyed is always a failed mask.

No `**World:**` line: each row's cells, read through the Legend, are the whole input.

#### What pass 1 is given

| description | the spec section holds | masked page? | rows lens asked for? | lens record? | stdout line? |
|---|---|---|---|---|---|
| at-the-margin | Table T, its four lines at the margin | holds `r1.1` and `r1.2`; holds neither `alpha case` nor `beta case` | yes: one `POST http://gw.test/sessions` with `<task>` = `intake-gateway-<day>-lens-rows-1` | — | — |
| indented-under-a-list-item | the line `1. Add the table:`, an empty line, then Table T, each of its lines indented three spaces | as the first row | as the first row | — | — |
| fenced-page-with-its-own-headings ⚖ | a line of four backticks and the word `markdown`; the lines `# Page`, `## Requirement index` and `### X-Y`, an empty line between them; Table T at the margin; a line of four backticks | as the first row | as the first row | — | — |
| in-a-quote | the line `> #### Sub`, then Table T, each of its lines after `> ` | as the first row | as the first row | — | — |
| one-table-indented-among-two | Table T at the margin, an empty line, the line `2. Then:`, an empty line, then Table U, each of its lines indented three spaces | holds `r1.1`, `r1.2`, `r2.1` and `r2.2`; holds none of `alpha case`, `beta case`, `gamma case`, `delta case` | as the first row | — | — |
| header-without-separator ⚖ | Table T at the margin without its separator line: its header line, then its two rows | none: no pass 1 runs | no: the request after the unit lens's is the repair's first, `<task>` = `intake-gateway-<day>-repair` | `{"lens": "rows", "unit": 1, "status": "failed: the mask left 1 of 1 description tables of #7 unkeyed", "runs": 0, "rail": "", "model": ""}` | `⚠ island-intake: rows lens 1 — the mask left 1 of 1 description tables of #7 unkeyed` |
| one-of-two-unkeyed ⚖ | Table T at the margin, whole; an empty line; then Table U at the margin without its separator line | as the sixth row | as the sixth row | `{"lens": "rows", "unit": 1, "status": "failed: the mask left 1 of 2 description tables of #7 unkeyed", "runs": 0, "rail": "", "model": ""}` | `⚠ island-intake: rows lens 1 — the mask left 1 of 2 description tables of #7 unkeyed` |
| no-decision-table ⚖ | one line of prose, an empty line, then a table at the margin whose header's first cell is `Requirement`, with its separator line and one row | as the sixth row | as the sixth row | `{"lens": "rows", "unit": 1, "status": "skipped: #7 carries no description-keyed spec table (nothing to mask)", "runs": 0, "rail": "", "model": ""}` | none |

Legend: the Legend of INTAKE-SITTING-ADMIT's second table holds, and the pinned snippets release is available to the launcher. In every row the author, admitted on Answer D1, ruled its one input `queue`, held issue `#7` for labels and named it in one `unit:` line and then in one `rows:` line, both with a base commit the clone holds; so the `unit:` line is kept line 0 and the `rows:` line kept line 1. Every request to `<gateway>/sessions` is answered 200, Answer D1, and every other `claude` — the unit lens's, the rows lens's and the repair's — exits 0 and prints nothing. The body of `#7` is a `## Deliverable` heading and one line of prose, then the line `## Spec changes`, then the lines the cell `the spec section holds` names, in its order, then a `## Out of scope` heading and one line of prose. Table T is the four lines `| description | n | out? |`, `|---|---|---|`, `| alpha case | 1 | a |`, `| beta case | 2 | b |`; its separator line is the second. Table U is Table T with `gamma case` for `alpha case` and `delta case` for `beta case`. `masked page?` = what the file `masked/7.md` holds in the directory the first `claude` of the rows lens is started in; `none: no pass 1 runs` = no `claude` is run for the rows lens. `rows lens asked for?` = whether `curl` recorded a `POST` to `<gateway>/sessions` whose `<task>` is the rows lens's, and, where it did not, which request follows the unit lens's. `lens record?` = the entry of the receipt's `review.lenses` whose `lens` is `rows`; `—` = no entry is asked of this row. `stdout line?` = a line the launcher's stdout holds, whole; `none` = the stdout holds no line that starts `⚠ island-intake: rows lens`; `—` = no line is asked of this row.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-SITTING-MASK.md"

</details>
