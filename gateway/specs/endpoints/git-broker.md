---
id: EP-GIT-BROKER
use-cases: [UC-1]
schema: git-broker.schema.json
---
# GET /git-token · GET /loop-git-token — the git credential broker, a process of its own

*Which GitHub token a pod may hold for a git operation.* The broker is `python -m agent_gateway git-broker`: a second
process in the gateway's image ([ADR-139](../../../docs/adr.md) step 1), listening on `GATEWAY_PORT` (8080) as the gateway
does. Its callers moved to it from the old proxy (deleted, homelab#4822) by changing the host in their URL and nothing else. The gateway process itself
(`python -m agent_gateway`) serves neither route: both paths answer 404 there.

## Interface — the machine half

**[`git-broker.schema.json`](git-broker.schema.json)** holds the probe answer (`$defs.probe`), the metric family and its bounded
labels (`$defs.metric`) and the three plain-text answers (`errors`). The answers are plain text, not JSON: the loops fetch with
`curl --retry`.

| Requirement | Governs (schema) | Error codes | Status |
|---|---|---|---|
| [GW-GIT-BROKER](#gw-git-broker) | `$defs.probe`, `$defs.metric` | `forbidden` (403), `unresolvable` (404), `unresolvable (transient)` (503) | v0 |

## Flow overview

```mermaid
flowchart LR
  C["GET /git-token?ns=‹ns›\nGET /loop-git-token?ns=‹ns›&role=‹role›"] --> N{"a namespace and a bearer?"}
  N -->|no| F["403 forbidden\n(no review)"]
  N -->|yes| R{"TokenReview\n(no audience)"}
  R -->|API does not perform it| T["503 unresolvable (transient)\nRetry-After 2"]
  R -->|does not authenticate| F
  R -->|a username| U{"this namespace's\nServiceAccount?"}
  U -->|no| F
  U -->|yes| L{"a loop token that exists\nfor this ns and role?"}
  L -->|no| A["404 unresolvable"]
  L -->|yes| S[("labelled Secret in\nagent-coordinator")]
  S -->|token| O["200 the token, as stored"]
  S -->|404 · 403 · unlabelled · no key| A
  S -->|5xx · 401 · unreachable| T
  click R href "#the-review" "The review" _self
  click U href "#who-is-served" "Who is served" _self
  click S href "#what-the-secret-says" "What the Secret says" _self
  click O href "#the-cache" "The cache" _self
  click T href "#gw-git-broker" "GW-GIT-BROKER" _self
```

## Requirement index

| Requirement | Section | Status |
|---|---|---|
| [GW-GIT-BROKER](#gw-git-broker) | the review, who is served, what the Secret says, the cache, the log and the counter, the probes | v0 |

## GW-GIT-BROKER

The git broker hands a loop pod or a ride the GitHub token of its own namespace, once per git operation, so that no pod holds a standing git credential. It mints nothing: External Secrets writes the tokens into labelled Secrets in namespace `agent-coordinator`, and the broker reads one with its own ServiceAccount and answers its value as the plain-text body. It is a process of its own: it opens no store, reads no policy and holds no LLM credential.

| route | who may ask | the Secret it reads | its labels must say | key |
|---|---|---|---|---|
| `GET /git-token?ns=<ns>` | any ServiceAccount of namespace `<ns>` | `agent-git-<ns>` | `homelab.teststuff.net/agent-git-token: "true"` and `platform.teststuff.net/worker-ns: <ns>` | `token` |
| `GET /loop-git-token?ns=<ns>&role=<role>`, where `<ns>` is a loop home `<stack>-agents` | only `system:serviceaccount:<ns>:agentstack-loop` | `loop-git-<stack>` for role `coordinator`, `loop-reviewer-git-<stack>` for `reviewer`, `loop-intake-git-<stack>` for `intake`; no `role`, or an empty one, means `coordinator` | `homelab.teststuff.net/loop-git-token: "true"` and `platform.teststuff.net/loop-ns: <stack>-agents` | `GH_TOKEN` |

The checks run in this order, and the first that fails is the answer. (1) The call names a namespace (an empty `ns` names none) and carries `Authorization: Bearer <token>`; otherwise 403, with no review. (2) The kube TokenReview API reviews the bearer, for the API server's own audience (the review names none), because callers send their pod's default ServiceAccount token; the gateway's own audience `agent-gateway` is neither asked for nor required. A bearer that does not authenticate is 403; a review the API does not perform (any status but 200 or 201, a refused connection, no answer in 10 s) is 503. (3) The reviewed username is `system:serviceaccount:<ns>:agentstack-loop` on `/loop-git-token`, or starts with `system:serviceaccount:<ns>:` on `/git-token`, for the `<ns>` that was sent, whatever it is; otherwise 403. (4) On `/loop-git-token`, the namespace ends in `-agents` and the role is one of the three; otherwise 404, with no Secret read: a caller of `homelab` that is `homelab`'s own loop ServiceAccount passes (3) and stops here. (5) The Secret is read. The kube API's 404 or 403, a missing or different label, and a missing or empty key are each a verdict: 404. Any other failure (a 5xx, a 401, a refused connection, no answer in 10 s) says nothing about the Secret: 503. (Unverified — no row: the 10 s limit, on either call to the API.)

The answers: 200 with the token as stored, 403 `forbidden`, 404 `unresolvable`, 503 `unresolvable (transient)` with `Retry-After: 2`. All four bodies are plain text. The loops fetch with `curl --retry`, which tries a 503 again and gives up on a 403 or 404, so a blip must never be answered as a verdict.

⚖ `/git-token` admits every ServiceAccount of the namespace, as the old proxy did, not `agentstack-worker` alone. The old proxy's log does not say which ServiceAccount asked, so nothing shows who would be cut off; this log names it ⚖ (the alternative is the old log, which names only the namespace). The alternative not taken is to narrow it in the same step that moves the callers.

⚖ A TokenReview the API does not perform is 503, as it is on the gateway's own routes ([GW-SESSIONS-PULL](sessions.md#gw-sessions-pull)). The old proxy answers 403 there, which a loop does not retry. No token is served either way. The alternative not taken is to copy the 403.

A token is kept 60 s. A miss, absent or transient alike, is kept 5 s with its verdict, so a retry inside those 5 s gets the same answer. Entries are per Secret and per process (unverified — no row). The caller is reviewed on every request: the cache never stands in for the review.

`GET /healthz` and `GET /livez` answer 200 `{"ok": true}` and read nothing. ⚖ Readiness does not depend on the kube API: an API blip would take every replica out of the Service at once, and a caller would get a refused connection instead of a 503 it retries. The alternative not taken is a readiness probe that reads the API.

Each call on the two routes is one line of the broker's own in the log, and one count. `GET /metrics` serves `git_broker_requests_total{route,outcome}`, with `route` `git-token` or `loop-git-token` and `outcome` `served`, `refused` (403), `absent` (404), `transient` (503, the Secret read) or `review-transient` (503, the review). All ten series exist from the start at 0. The line reads `GET <path> ns=<ns> → <answer>`, with `role=<role>` after the namespace on `/loop-git-token` (the role the call resolved to, so `coordinator` when none was sent). `<answer>` is `200 served (<Secret>) by <username>`, `403 refused by <username>` (`nobody` when no review named one: no bearer, no namespace, or a bearer that does not authenticate), `404 absent (<Secret>: <reason>)` (`404 absent (no such loop token)` when no Secret was looked for), `503 transient (<Secret>: <reason>)`, or `503 review-transient`. `<reason>` is `kube API <status>`, `kube API unreachable`, `labels refuse it` or `no key <key>` (unverified — no row: the last three reasons, and the `served`, `refused` and `review-transient` outcomes of `/loop-git-token`). A call with no namespace is logged `ns=none`. No line holds a token or a presented bearer; the process logs through the gateway's redacting formatter ([GW-REDACT](sessions.md#gw-redact)), which also masks a GitHub token (`ghs_`, `ghp_`, `gho_`, `ghu_`, `ghr_`, `github_pat_`) that reaches a log call by any other path. An `ns` that is not a DNS-1123 label is logged as `invalid` and a role outside the three as `unknown`, never verbatim ⚖ (the alternative, logging what was sent, lets a caller write lines into the log).

**World: [git-broker](../worlds/README.md#the-git-brokers-secrets-and-callers)** — what the kube API answers the [git broker](../glossary.md#git-broker), for every row below. Every table's legend: `call` = the HTTP request sent; `caller` = the username TokenReview answers for the presented bearer, written `<namespace>:<ServiceAccount>` for `system:serviceaccount:<namespace>:<ServiceAccount>`; `no bearer` = no `Authorization` header; `unauthenticated` = the review says no; `the API does not answer` = the review's connection is refused. `«name»` = the value the world holds for the Secret `name`. `answer?` = the status and the body, plus `Retry-After` where there is one.

#### The review

Legend: `reviews?` = the TokenReviews the broker asked for on this call, and the audience they named. The world's fake API authenticates a bearer only when the review names no audience, as the API server does for a pod's default token. `the API answers 403` = the API refuses the broker's own right to review. No row here but the first reads a Secret.

| description | world | call | caller | reviews? | answer? |
|---|---|---|---|---|---|
| a pod's default token is reviewed for no audience of the gateway's | git-broker | GET /git-token?ns=homelab | homelab:agentstack-worker | one, naming no audience | 200 «agent-git-homelab» |
| a call that names no namespace is refused without a review | git-broker | GET /git-token | homelab:agentstack-worker | none | 403 forbidden |
| a call with no bearer is refused without a review | git-broker | GET /git-token?ns=homelab | no bearer | none | 403 forbidden |
| a bearer that does not authenticate is refused | git-broker | GET /git-token?ns=homelab | unauthenticated | one, naming no audience | 403 forbidden |
| a review the API does not answer is a blip, not a refusal ⚖ | git-broker | GET /git-token?ns=homelab | the API does not answer | one, naming no audience | 503 unresolvable (transient), Retry-After 2 |
| the API refusing the broker's review is a blip too ⚖ | git-broker | GET /git-token?ns=homelab | the API answers 403 | one, naming no audience | 503 unresolvable (transient), Retry-After 2 |

#### Who is served

Legend: `secret_read?` = the Secret read from `agent-coordinator` for this call (`none` = no read). The process is fresh, so its cache is empty.

| description | world | call | caller | answer? | secret_read? |
|---|---|---|---|---|---|
| a ride's worker gets its own repo's token | git-broker | GET /git-token?ns=homelab | homelab:agentstack-worker | 200 «agent-git-homelab» | agent-git-homelab |
| another ServiceAccount of the same namespace is served too ⚖ | git-broker | GET /git-token?ns=homelab | homelab:agentstack-loop | 200 «agent-git-homelab» | agent-git-homelab |
| a worker of another namespace is refused | git-broker | GET /git-token?ns=homelab | circles:agentstack-worker | 403 forbidden | none |
| a namespace that is only the start of the caller's is refused | git-broker | GET /git-token?ns=home | homelab:agentstack-worker | 403 forbidden | none |
| a stack's loop gets its coordinator token | git-broker | GET /loop-git-token?ns=platform-agents&role=coordinator | platform-agents:agentstack-loop | 200 «loop-git-platform» | loop-git-platform |
| no role means coordinator | git-broker | GET /loop-git-token?ns=platform-agents | platform-agents:agentstack-loop | 200 «loop-git-platform» | loop-git-platform |
| an empty role means coordinator | git-broker | GET /loop-git-token?ns=platform-agents&role= | platform-agents:agentstack-loop | 200 «loop-git-platform» | loop-git-platform |
| the reviewer role has its own token | git-broker | GET /loop-git-token?ns=platform-agents&role=reviewer | platform-agents:agentstack-loop | 200 «loop-reviewer-git-platform» | loop-reviewer-git-platform |
| the intake role has its own token | git-broker | GET /loop-git-token?ns=platform-agents&role=intake | platform-agents:agentstack-loop | 200 «loop-intake-git-platform» | loop-intake-git-platform |
| a loop home's other ServiceAccount never gets a loop token | git-broker | GET /loop-git-token?ns=platform-agents&role=reviewer | platform-agents:agentstack-workbench-run | 403 forbidden | none |
| another stack's loop is refused | git-broker | GET /loop-git-token?ns=platform-agents&role=coordinator | circles-agents:agentstack-loop | 403 forbidden | none |
| a role nobody defined has no token | git-broker | GET /loop-git-token?ns=platform-agents&role=admin | platform-agents:agentstack-loop | 404 unresolvable | none |
| a namespace that is no loop home has no loop token | git-broker | GET /loop-git-token?ns=homelab&role=coordinator | homelab:agentstack-loop | 404 unresolvable | none |

#### What the Secret says

Legend: `secret` = what the kube API answers for the one Secret the call reads; `as the world holds it` = labels and key as the world lists them. The caller is `homelab:agentstack-worker` for `/git-token?ns=homelab` and `platform-agents:agentstack-loop` for `/loop-git-token?ns=platform-agents`, whom the table above serves; the cache is empty.

| description | world | call | secret | answer? |
|---|---|---|---|---|
| a Secret labelled for the namespace is served | git-broker | GET /git-token?ns=homelab | as the world holds it | 200 «agent-git-homelab» |
| a Secret that does not exist is a verdict | git-broker | GET /git-token?ns=homelab | 404 | 404 unresolvable |
| a Secret the broker may not read is a verdict | git-broker | GET /git-token?ns=homelab | 403 | 404 unresolvable |
| a Secret without the worker label is not a git token | git-broker | GET /git-token?ns=homelab | no agent-git-token label | 404 unresolvable |
| a Secret labelled for another namespace is not served | git-broker | GET /git-token?ns=homelab | worker-ns circles | 404 unresolvable |
| a Secret without its key has nothing to serve | git-broker | GET /git-token?ns=homelab | no key token | 404 unresolvable |
| a Secret whose key is empty has nothing to serve | git-broker | GET /git-token?ns=homelab | key token empty | 404 unresolvable |
| a loop Secret without the loop label is not served | git-broker | GET /loop-git-token?ns=platform-agents | no loop-git-token label | 404 unresolvable |
| a loop Secret labelled for another loop home is not served | git-broker | GET /loop-git-token?ns=platform-agents | loop-ns circles-agents | 404 unresolvable |
| an API server error is a blip | git-broker | GET /git-token?ns=homelab | 503 | 503 unresolvable (transient), Retry-After 2 |
| the API refusing the broker's own identity is a blip | git-broker | GET /git-token?ns=homelab | 401 | 503 unresolvable (transient), Retry-After 2 |
| an API that cannot be reached is a blip | git-broker | GET /loop-git-token?ns=platform-agents | connection refused | 503 unresolvable (transient), Retry-After 2 |

#### The cache

Legend: `sequence` = the calls to one fresh process, all `GET /git-token?ns=homelab`, and the seconds between them. `fetch` = the caller is `homelab:agentstack-worker`; `fetch as circles` = the caller is `circles:agentstack-worker`. `missing` / `failing` = the kube API answers the Secret read 404 / 503 until `restored`, when the Secret is as the world holds it. `answers?` = the statuses, in order; `kube_reads?` = how many Secret reads were made.

| description | world | sequence | answers? | kube_reads? |
|---|---|---|---|---|
| a token is kept for a minute | git-broker | fetch, +59 s, fetch | 200, 200 | 1 |
| a token older than a minute is read again | git-broker | fetch, +61 s, fetch | 200, 200 | 2 |
| a missing Secret is remembered briefly | git-broker | missing: fetch, restored, +4 s, fetch | 404, 404 | 1 |
| a blip stays a blip while it is remembered | git-broker | failing: fetch, restored, +4 s, fetch | 503, 503 | 1 |
| a missing Secret is looked for again after five seconds | git-broker | missing: fetch, restored, +6 s, fetch | 404, 200 | 2 |
| a remembered blip ends after five seconds | git-broker | failing: fetch, restored, +6 s, fetch | 503, 200 | 2 |
| a kept token is not served to a stranger | git-broker | fetch, +1 s, fetch as circles | 200, 403 | 1 |

#### What is logged and counted

Legend: `secret` as in the table above. `log_line_contains?` = a fragment of the one line the broker writes for the call. `counted?` = the one series that moves, by 1, as `route/outcome`. In every row no line of the process holds the text `fake-` or the presented bearer.

| description | world | call | caller | secret | log_line_contains? | counted? |
|---|---|---|---|---|---|---|
| a served fetch names the Secret and who asked ⚖ | git-broker | GET /git-token?ns=homelab | homelab:agentstack-worker | as the world holds it | GET /git-token ns=homelab → 200 served (agent-git-homelab) by system:serviceaccount:homelab:agentstack-worker | git-token/served |
| a refused fetch names who asked ⚖ | git-broker | GET /git-token?ns=homelab | circles:agentstack-worker | not read | GET /git-token ns=homelab → 403 refused by system:serviceaccount:circles:agentstack-worker | git-token/refused |
| a refused fetch with no bearer says so | git-broker | GET /git-token?ns=homelab | no bearer | not read | GET /git-token ns=homelab → 403 refused by nobody | git-token/refused |
| a call with no namespace is logged as such | git-broker | GET /git-token | homelab:agentstack-worker | not read | GET /git-token ns=none → 403 refused by nobody | git-token/refused |
| an absent token says what the API answered | git-broker | GET /git-token?ns=homelab | homelab:agentstack-worker | 403 | GET /git-token ns=homelab → 404 absent (agent-git-homelab: kube API 403) | git-token/absent |
| a loop fetch names its role | git-broker | GET /loop-git-token?ns=platform-agents | platform-agents:agentstack-loop | 503 | GET /loop-git-token ns=platform-agents role=coordinator → 503 transient (loop-git-platform: kube API 503) | loop-git-token/transient |
| a review the API does not answer is counted apart | git-broker | GET /git-token?ns=homelab | the API does not answer | not read | GET /git-token ns=homelab → 503 review-transient | git-token/review-transient |
| a namespace that is no DNS label is never logged as sent ⚖ | git-broker | GET /git-token?ns=a%0Ab | homelab:agentstack-worker | not read | GET /git-token ns=invalid → 403 refused by system:serviceaccount:homelab:agentstack-worker | git-token/refused |
| a role nobody defined is never logged as sent ⚖ | git-broker | GET /loop-git-token?ns=platform-agents&role=a%0Ab | platform-agents:agentstack-loop | not read | GET /loop-git-token ns=platform-agents role=unknown → 404 absent (no such loop token) | loop-git-token/absent |

#### The probes and the first scrape

Legend: `kube_api` = whether the kube API answers. The process is fresh and has served no token request.

| description | world | kube_api | call | answer? |
|---|---|---|---|---|
| readiness does not wait for the kube API ⚖ | git-broker | cannot be reached | GET /healthz | 200 {"ok": true} |
| liveness reads nothing | git-broker | cannot be reached | GET /livez | 200 {"ok": true} |
| every series is there before the first request | git-broker | cannot be reached | GET /metrics | 200, the ten git_broker_requests_total series at 0 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "GW-GIT-BROKER.md"

</details>
