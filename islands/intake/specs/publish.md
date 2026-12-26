---
id: IF-PUBLISH
use-cases: []
---
# Publish — the pipeline read of every listed island, as one Pushgateway group

## Interface — the machine half

| requirement | declared record | proven by |
|---|---|---|
| [INTAKE-PUBLISH-GROUP](#intake-publish-group) | `scripts/pipeline-publish.sh` | `rule()`-labelled cases that run the script |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [INTAKE-PUBLISH-GROUP](#intake-publish-group) | the publish | 🚧 WIP — no evidence publisher for this root (`one-island-one-blocked-item`, `island-without-items`, `failed-read-of-one-island`, `answer-not-json`, `label-values-escaped`, `title-cut-at-80-characters`, `no-argument-takes-the-listed-islands`, `no-pushgateway`, `pushgateway-unreachable` pass locally against `scripts/pipeline-publish.sh`) |

## The publish

### INTAKE-PUBLISH-GROUP

`pipeline-publish.sh [<island> …]` publishes the pipeline read of each island named as an argument — with no argument, of each island `intake-select.sh --list-islands` prints, in that order — as one Pushgateway group: one `PUT` of a text exposition to `$PUSHGATEWAY/metrics/job/island_intake_pipeline`. A `PUT` replaces the group whole, so an item that closed keeps no series.

The read of an island is the answer of `intake-select.sh --source pipeline --island <island>` ([INTAKE-PIPELINE-STATE](pipeline.md#intake-pipeline-state)). With `INTAKE_PIPELINE_DIR` set, the script reads `<dir>/<island>.json` instead and runs no selector. A read has failed when the selector exits non-zero or — with the seam — the file is absent or does not hold a JSON object (unverified by a row — the selector's own exit; and that without the seam the script reads the issue list once, `gh issue list --repo teststuffstash/homelab --state open --limit 500 --json number,title,body,labels,createdAt,updatedAt,author,comments`, and serves it to every selector call through `INTAKE_ISSUES_JSON`).

The exposition holds four series, each family's samples together and in this order, a family's `# TYPE <name> gauge` line written once before its first sample and left out when the family has no sample:

1. `island_intake_pipeline_publish_timestamp_seconds <now>` — `now` is `INTAKE_NOW` when that is set, else the clock, in epoch seconds;
2. `island_intake_pipeline_probe_ok{island="<island>"}` — `1` for an island whose read succeeded, `0` for one whose read failed; islands in argument order;
3. `island_intake_pipeline_items{island="<island>",state="<state>"} <count>` — for each island whose read succeeded, in argument order, seven samples from the answer's `counts`, in the order `queued`, `riding`, `review`, `blocked`, `breaker`, `standing`, `unruled`, a zero included;
4. `island_intake_pipeline_item_updated_timestamp_seconds{island="<island>",repo="<repo>",item="<number>",state="<state>",waits_on="<waits_on>",wait_ended="<wait_ended>",next="<next>",title="<title>",line="<line>"} <updated_at in epoch seconds>` — one sample per entry of the answer's `items`, islands in argument order, an island's items in the answer's order; `repo` is the answer's `repo`.

An island whose read failed has its `probe_ok` sample and no other. `title` is cut to its first 80 characters. Every label value is escaped as the exposition format asks: `\` becomes `\\`, `"` becomes `\"`, a line feed becomes `\n`.

The script never fails its caller. With no `PUSHGATEWAY` it sends nothing, prints `island-intake: no PUSHGATEWAY — island_intake_pipeline_* not pushed` on stdout and exits 0. When the `PUT` fails it prints `island-intake: pushgateway unreachable — island_intake_pipeline_* not pushed (the previous publish stays in force)` on stdout and exits 0.

⚖ Exit 0 on a failed push is a choice: the alternative — a red workflow step — lost because the dashboard shows a stale publish by the age of `island_intake_pipeline_publish_timestamp_seconds`, and the sibling `listed-push.sh` already answers a failed push this way.

⚖ A family with no sample has no `# TYPE` line: the alternative — four `# TYPE` lines always — leaves an empty family for the Pushgateway's parser to accept or refuse.

No `**World:**` line: each row's cells and the named blocks, read through the Legend, are the whole input — the arguments, the files of the seam directory, the environment and what `curl` answers.

#### What one publish sends

| description | arguments | seam directory | environment | curl exits | request? | body? | stdout? | exit? |
|---|---|---|---|---|---|---|---|---|
| one-island-one-blocked-item | `scan` | `scan.json` = answer S1 | `PUSHGATEWAY=http://pgw:9091`, `INTAKE_NOW=1797100000` | 0 | one `PUT` to `http://pgw:9091/metrics/job/island_intake_pipeline` | body B1 | empty | 0 |
| island-without-items ⚖ | `retro` | `retro.json` = answer S2 | as the first row | 0 | as the first row | body B2 | empty | 0 |
| failed-read-of-one-island | `scan`, `retro` | `scan.json` = answer S1; no `retro.json` | as the first row | 0 | as the first row | body B3 | empty | 0 |
| answer-not-json ⚖ | `scan` | `scan.json` holds the text `not json` | as the first row | 0 | as the first row | body B4 | empty | 0 |
| label-values-escaped | `scan` | `scan.json` = answer S1 with the item's `title` set to `a "quoted" \ title` and its `line` to the two lines `one` and `two` | as the first row | 0 | as the first row | body B1 with `title="a \"quoted\" \\ title"` and `line="one\ntwo"` in the item sample | empty | 0 |
| title-cut-at-80-characters | `scan` | `scan.json` = answer S1 with the item's `title` set to 100 characters: `scan island: ` (13 characters) then 87 `y` | as the first row | 0 | as the first row | body B1 with `title="scan island: ` then 67 `y` and `"` (80 characters between the quotes) in the item sample | empty | 0 |
| no-argument-takes-the-listed-islands ⚖ | none | empty | as the first row | 0 | as the first row | the publish-timestamp family of body B1, then the `# TYPE island_intake_pipeline_probe_ok gauge` line and one `island_intake_pipeline_probe_ok{island="<name>"} 0` sample per name that `intake-select.sh --list-islands` prints in the checkout, in that order; nothing else | empty | 0 |
| no-pushgateway | `scan` | `scan.json` = answer S1 | `INTAKE_NOW=1797100000`; `PUSHGATEWAY` not set | not called | none | — | `island-intake: no PUSHGATEWAY — island_intake_pipeline_* not pushed` | 0 |
| pushgateway-unreachable ⚖ | `scan` | `scan.json` = answer S1 | as the first row | 7 | as the first row | body B1 | `island-intake: pushgateway unreachable — island_intake_pipeline_* not pushed (the previous publish stays in force)` | 0 |

Legend: `arguments` = the script's arguments, `none` = no argument. `seam directory` = the files of the directory `INTAKE_PIPELINE_DIR` names (set in every row), `empty` = a directory with no file. `environment` = what else is set. `curl exits` = the exit status of the recording `curl` that is first on `PATH`; `not called` = it recorded no call. `request?` = the method and URL `curl` was called with; `none` = no call. `body?` = the request body, line for line; `—` = no request. `stdout?` = the script's stdout. `exit?` = its exit status. Every row runs the script in the checkout. The updated-at of answer S1's item, `2026-12-12T08:00:00Z`, is `1797062400` in epoch seconds.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "INTAKE-PUBLISH-GROUP.md"

</details>

Answer S1:

```json
{"schema":"island-intake-pipeline/v1","island":"scan","repo":"teststuffstash/homelab","ts":"2026-12-12T18:00:00Z","counts":{"queued":0,"riding":0,"review":0,"blocked":1,"breaker":0,"standing":0,"unruled":0},"items":[{"number":7,"title":"scan island: a","state":"blocked","updated_at":"2026-12-12T08:00:00Z","waits_on":"issue=50","wait_ended":"yes","next":"intake","line":"intake: seat — waits on #50"}]}
```

Answer S2:

```json
{"schema":"island-intake-pipeline/v1","island":"retro","repo":"teststuffstash/homelab","ts":"2026-12-12T18:00:00Z","counts":{"queued":0,"riding":0,"review":0,"blocked":0,"breaker":0,"standing":0,"unruled":0},"items":[]}
```

Body B1:

```text
# TYPE island_intake_pipeline_publish_timestamp_seconds gauge
island_intake_pipeline_publish_timestamp_seconds 1797100000
# TYPE island_intake_pipeline_probe_ok gauge
island_intake_pipeline_probe_ok{island="scan"} 1
# TYPE island_intake_pipeline_items gauge
island_intake_pipeline_items{island="scan",state="queued"} 0
island_intake_pipeline_items{island="scan",state="riding"} 0
island_intake_pipeline_items{island="scan",state="review"} 0
island_intake_pipeline_items{island="scan",state="blocked"} 1
island_intake_pipeline_items{island="scan",state="breaker"} 0
island_intake_pipeline_items{island="scan",state="standing"} 0
island_intake_pipeline_items{island="scan",state="unruled"} 0
# TYPE island_intake_pipeline_item_updated_timestamp_seconds gauge
island_intake_pipeline_item_updated_timestamp_seconds{island="scan",repo="teststuffstash/homelab",item="7",state="blocked",waits_on="issue=50",wait_ended="yes",next="intake",title="scan island: a",line="intake: seat — waits on #50"} 1797062400
```

Body B2:

```text
# TYPE island_intake_pipeline_publish_timestamp_seconds gauge
island_intake_pipeline_publish_timestamp_seconds 1797100000
# TYPE island_intake_pipeline_probe_ok gauge
island_intake_pipeline_probe_ok{island="retro"} 1
# TYPE island_intake_pipeline_items gauge
island_intake_pipeline_items{island="retro",state="queued"} 0
island_intake_pipeline_items{island="retro",state="riding"} 0
island_intake_pipeline_items{island="retro",state="review"} 0
island_intake_pipeline_items{island="retro",state="blocked"} 0
island_intake_pipeline_items{island="retro",state="breaker"} 0
island_intake_pipeline_items{island="retro",state="standing"} 0
island_intake_pipeline_items{island="retro",state="unruled"} 0
```

Body B3:

```text
# TYPE island_intake_pipeline_publish_timestamp_seconds gauge
island_intake_pipeline_publish_timestamp_seconds 1797100000
# TYPE island_intake_pipeline_probe_ok gauge
island_intake_pipeline_probe_ok{island="scan"} 1
island_intake_pipeline_probe_ok{island="retro"} 0
# TYPE island_intake_pipeline_items gauge
island_intake_pipeline_items{island="scan",state="queued"} 0
island_intake_pipeline_items{island="scan",state="riding"} 0
island_intake_pipeline_items{island="scan",state="review"} 0
island_intake_pipeline_items{island="scan",state="blocked"} 1
island_intake_pipeline_items{island="scan",state="breaker"} 0
island_intake_pipeline_items{island="scan",state="standing"} 0
island_intake_pipeline_items{island="scan",state="unruled"} 0
# TYPE island_intake_pipeline_item_updated_timestamp_seconds gauge
island_intake_pipeline_item_updated_timestamp_seconds{island="scan",repo="teststuffstash/homelab",item="7",state="blocked",waits_on="issue=50",wait_ended="yes",next="intake",title="scan island: a",line="intake: seat — waits on #50"} 1797062400
```

Body B4:

```text
# TYPE island_intake_pipeline_publish_timestamp_seconds gauge
island_intake_pipeline_publish_timestamp_seconds 1797100000
# TYPE island_intake_pipeline_probe_ok gauge
island_intake_pipeline_probe_ok{island="scan"} 0
```
