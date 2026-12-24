---
id: EP-HARVEST
use-cases: [UC-1]
schema: harvest.schema.json
---
# The harvest step — reports into git, coverage forward, the overdue belt

*Which reports landed, under what names, in which PR — and has the series reported this week?* The
`harvest` template of [`retro-argo.yaml`](../../../agents/coordinator/retro-argo.yaml) extracts each cell's
report, files it as `docs/agents/retros/<date>-<series>-<run>-<slug>.md` on branch
`retro/<date>-<series>-<run>`, opens (or reuses) the report PR as `coordinator-git`, publishes the
run ([pipeline.md#retro-publish-checkpoint](pipeline.md#retro-publish-checkpoint)) and pushes the
success timestamp. History goes to git (the reports) and the bucket (the publication); no issue is
written here. Its consumers: the operator (reads the merged reports), `RetroReportOverdue`
(`argocd/resources/pushgateway/prometheusrule.yaml`), and the next run's `prepare` (the report files
number the next run). [UC-1](use-cases/uc-1-weekly-series.md) steps ④–⑤.

## Interface — the machine half

**[`harvest.schema.json`](harvest.schema.json)** — the report path, the branch, the PR, the belt push.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [RETRO-HARVEST-NAME](#retro-harvest-name) | `$defs.report_path`, `$defs.served` | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-harvest`) |
| [RETRO-HARVEST-PARTIAL](#retro-harvest-partial) | `$defs.pr.body` | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-harvest` rows `one-cell-dead`, `cell-errored`) |
| [RETRO-HARVEST-PR](#retro-harvest-pr) | `$defs.branch`, `$defs.pr` | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-harvest-push`); the template now says what the PRs do — C9 arms it and it merges on the bot review (2026-10-15 ruling; #3153, #3201) |
| [RETRO-BELT](#retro-belt) | `$defs.belt_push`, `$defs.alert`, `$defs.pr.body` | 🚧 WIP → #5020 — no evidence pipeline yet (world: none; comparison: `retro-push-belt`; the alert: `retro-report.promtool-test`) |

## Flow overview

```mermaid
flowchart LR
  LA["log-a"] --> SM["served model per leg"]
  LB["log-b (optional)"] --> SM
  SM --> SL["slugs: model → harness on collision → -a/-b"]
  SL --> FL["report floor per leg"]
  FL -->|none| X["HARVEST FAILED"]
  FL --> D["dead cells named in the PR body"]
  D --> PR["branch + PR (reuse an open one)"]
  PR --> PUB["retro_pipeline.py publish"]
  PUB --> BELT["push retro_report_last_success_timestamp"]
  click SM href "#retro-harvest-name" "RETRO-HARVEST-NAME" _self
  click SL href "#retro-harvest-name" "RETRO-HARVEST-NAME" _self
  click D href "#retro-harvest-partial" "RETRO-HARVEST-PARTIAL" _self
  click PR href "#retro-harvest-pr" "RETRO-HARVEST-PR" _self
  click BELT href "#retro-belt" "RETRO-BELT" _self
```

## RETRO-HARVEST-NAME

A report is named after its leg's [served model](glossary.md#served-model) — read from the ride log's
dispatch facts, never from the report's prose, so a report that quotes a dispatch line cannot rename
itself. The slug is the model id's last path segment (`claude/opus` → `opus`,
`opencode-go/kimi-k3.1-pro` → `kimi-k3.1-pro`), filtered to `[a-zA-Z0-9.-]`. When both legs' slugs
collide the harness is prefixed (`claude-opus`, `goose-opus`); when they still collide the leg is
suffixed (`-a`, `-b`). Naming depends on the dispatch facts only, so a missing report never changes
the surviving leg's name. A leg with no dispatch line is `<harness>:unserved`. The file name of a
leg's report is `<day>-<series>-<run>-<slug>.md`: `<day>` is the first ten characters of the bundle's
`prepared_at`, `<series>` the series' name (a named series files under its own name, not its stack's),
`<run>` the bundle's `run_id`, `<slug>` the leg's slug.

A leg is a harness and the ride log of its cell. Leg B exists only when the series names a second
harness. A leg's dispatch fact is read from the lines of its log that stand before the first line
holding `BEGIN-RETRO-REPORT`. It is the first of those lines that starts
`→ gateway(sessions): dispatch <model> [`. Only when there is none, it is the first line of the old
proxy's form, `→ <stack> r<N> cell <h>:<model> `, where `<stack>` and `<model>` hold no space, `<N>`
is digits, `<h>` is lower-case letters and digits, and a space ends the model. These are the two lines
[served model](glossary.md#served-model) names. The leg's served value is `<harness>:<model>`, with the
leg's own harness. A log with neither line, and a log that was never written, give
`<harness>:unserved`; the slug of such a leg is `unserved`, and it collides like any other slug.

⚖ The old proxy's line is still read (the option not taken: the gateway's line alone, because the
island admits only through the gateway. A cell that rode the old proxy after the hand-off's exit 75
([RETRO-CELL-PATH](cell.md#retro-cell-path)), or on a stack off the platform, would then file its
report as `unserved`).

⚖ A slug the filter leaves empty is `cell-A` for leg A and `cell-B` for leg B (the option not taken:
`unserved`, which would name a leg that was served).

Unverified — expected to hold; no row: a log that holds both forms before the report (the gateway's
line wins wherever it stands); a leg whose harness differs from the `<h>` of its old-proxy line (the
leg's own harness is used); a single-cell series whose one leg is unserved (its slug is `unserved`:
there is no leg B to collide with).

⚖ **World:** none — every input is a cell of the row, and a log is the lines the legend gives (the
option not taken: recorded ride logs. The one recorded log, [`ride-logs`](worlds/README.md), holds none
of the launcher's lines, and the dispatch fact is one of them). Each gateway `dispatch` line of the legend matches
`$defs.dispatch_line` of [`cell.schema.json`](cell.schema.json), the contract of the line. The old
member's states are the comparison: the replay family `retro-harvest` and its committed logs.

#### How are the two legs named?

| description | world | harness A | log A | harness B | log B | a_served? | b_served? | a_dest? | b_dest? |
|---|---|---|---|---|---|---|---|---|---|
| ⚖ slug | — | claude | `old claude:opus` | goose | `old goose:deepseek/deepseek-v4-pro` | claude:opus | goose:deepseek/deepseek-v4-pro | opus | deepseek-v4-pro |
| ⚖ slug-collision | — | claude | `old claude:opus` | goose | `old goose:opus` | claude:opus | goose:opus | claude-opus | goose-opus |
| ⚖ slug-collision-identical | — | claude | `old claude:opus` | claude | `old claude:opus` | claude:opus | claude:opus | claude-opus-a | claude-opus-b |
| gateway-served | — | claude | `gw claude/opus` | goose | `gw opencode-go/kimi-k3.1-pro` | claude:claude/opus | goose:opencode-go/kimi-k3.1-pro | opus | kimi-k3.1-pro |
| ⚖ gateway-same-model | — | claude | `gw moonshotai/kimi-k3` | goose | `gw moonshotai/kimi-k3` | claude:moonshotai/kimi-k3 | goose:moonshotai/kimi-k3 | claude-kimi-k3 | goose-kimi-k3 |
| ⚖ gateway-fallback | — | claude | `gw claude/opus` | goose | `deferred, then old goose:deepseek/deepseek-v4-pro` | claude:claude/opus | goose:deepseek/deepseek-v4-pro | opus | deepseek-v4-pro |
| ⚖ gateway-report-quotes | — | claude | `quoted` | goose | `old goose:deepseek/deepseek-v4-pro` | claude:unserved | goose:deepseek/deepseek-v4-pro | unserved | deepseek-v4-pro |
| ⚖ single-cell | — | claude | `old claude:opus` | — | — | claude:opus | — | opus | — |
| a leg whose log was never written is unserved | — | claude | `gw claude/opus` | goose | `no file` | claude:claude/opus | goose:unserved | opus | unserved |
| ⚖ a leg with no report still takes part in the collision | — | claude | `gw moonshotai/kimi-k3` | goose | `gw moonshotai/kimi-k3, no report` | claude:moonshotai/kimi-k3 | goose:moonshotai/kimi-k3 | claude-kimi-k3 | goose-kimi-k3 |
| two unserved legs collide like any two | — | claude | `quoted` | goose | `no file` | claude:unserved | goose:unserved | claude-unserved | goose-unserved |
| the filter drops every other character | — | claude | `gw vendor/model_x:free` | goose | `gw claude/opus` | claude:vendor/model_x:free | goose:claude/opus | modelxfree | opus |
| ⚖ a slug the filter empties is named after its leg | — | claude | `gw vendor/___` | goose | `gw claude/opus` | claude:vendor/___ | goose:claude/opus | cell-A | opus |

Legend: `harness A`, `harness B` = the leg's harness; `—` in `harness B` = the series names one harness, there is no leg B, and `log B` is `—`. `log A`, `log B` = the leg's ride log, given as its lines in order; in them `<h>` is the leg's harness, and `the cell line` is `→ oracle r3 cell <h> (role retro — the gateway serves the model) — brief /tmp/b.md (1 bytes)`:
- `old <h>:<m>` = `→ oracle r3 cell <h>:<m> — brief /tmp/b.md (1 bytes)` · `→ streaming pod log` · `BEGIN-RETRO-REPORT` · `x` · `END-RETRO-REPORT`;
- `gw <m>` = the cell line · `→ gateway(sessions): dispatch <m> [rail=r,harness=<h>,session=s,context_tokens=null] (task=retro-r3, round=1)` · `→ streaming pod log` · `BEGIN-RETRO-REPORT` · `x` · `END-RETRO-REPORT`;
- `gw <m>, no report` = the first three lines of `gw <m>`;
- `deferred, then old <h>:<m>` = the cell line · `→ gateway(sessions): defer — [gateway-unreachable] retry_after=?s` · the five lines of `old <h>:<m>`;
- `quoted` = the cell line · `→ streaming pod log` · `BEGIN-RETRO-REPORT` · `→ gateway(sessions): dispatch claude/haiku [rail=anthropic,harness=claude,session=q]` · `END-RETRO-REPORT`;
- `no file` = the log was never written.

`a_served?`, `b_served?` = the leg's served value (`$defs.served` of [`harvest.schema.json`](harvest.schema.json)). `a_dest?`, `b_dest?` = the leg's slug. `—` in an expected cell = there is no leg B and nothing is named for it.

#### What is a report's file called?

| description | world | prepared_at | series | run_id | slug | file? |
|---|---|---|---|---|---|---|
| the platform series | — | `2026-12-21T05:00:41Z` | platform | r17 | opus | `2026-12-21-platform-r17-opus.md` |
| a named series files under its own name | — | `2026-12-23T05:00:12Z` | feedback-triage | r6 | kimi-k3.1-pro | `2026-12-23-feedback-triage-r6-kimi-k3.1-pro.md` |

Legend: `prepared_at` and `run_id` = the bundle's fields; `series` = the series' name; `slug` = a leg's slug, as `a_dest?` above. `file?` = the file name, the last path segment of `$defs.report_path` of [`harvest.schema.json`](harvest.schema.json); the directory is not this requirement's.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-HARVEST-NAME.md"

</details>

## RETRO-HARVEST-PARTIAL

Each configured leg is floor-checked with the report floor in `log` mode
([RETRO-REPORT-FLOOR](cell.md#retro-report-floor)); a leg without a report is named in the PR body as
a ⚠ PARTIAL RUN ("one cell's view, not the cross-checked pair"), and the surviving report still lands.
No report at all fails the harvest. A single-cell series has no leg B and never declares one dead.
An errored cell (its pod died before writing a log, so the artifact is never staged) is the same
dead-cell case.

The harvest stages the reports before it touches git. For each leg in order, A then B, the floor in `log` mode reads the leg's ride log: it yields the text between the log's last complete pair of `BEGIN-RETRO-REPORT` and `END-RETRO-REPORT` lines when that text holds 20 content lines or more, and a reason otherwise. A report is staged under the leg's file name ([RETRO-HARVEST-NAME](#retro-harvest-name)) and the file holds the report's text and nothing else. A leg whose log yields a reason, and a leg whose log was never written, is a dead cell and stages nothing. With one report or more the harvest goes on. Its dead cell, if any, is named in one note for the PR body: the note holds `⚠ **PARTIAL RUN — no report from: <cell>.**`, where `<cell>` is the dead cell's served value, and the words `one cell's view, not the cross-checked pair`. A harvest that goes on has at most one dead cell, because a series has two legs at most. With no dead cell there is no note. With no report the harvest fails, and no note is made.

Unverified — expected to hold; no row: the rest of the note's wording; what a failed harvest prints and exits with (the harvest command's).

⚖ **World:** none — every input is a cell of the row, and a log is the lines the legend gives (the option not taken: recorded ride logs; [RETRO-HARVEST-NAME](#retro-harvest-name) says why not). The old member's states are the comparison: the replay family `retro-harvest`, rows `one-cell-dead` and `cell-errored`.

#### Which reports are staged, and which cells are named dead?

| description | world | harness B | log A | log B | reports? | staged? | pr_body_names? | harvest? |
|---|---|---|---|---|---|---|---|---|
| both legs report | — | goose | `report claude/opus` | `report opencode-go/kimi-k3.1-pro` | 2 | `opus`, `kimi-k3.1-pro` | — | goes on |
| one-cell-dead | — | goose | `report claude/opus` | `dead deepseek/deepseek-v4-pro` | 1 | `opus` | goose:deepseek/deepseek-v4-pro | goes on |
| ⚖ cell-errored | — | goose | `report claude/opus` | `no file` | 1 | `opus` | goose:unserved | goes on |
| leg A is the dead one | — | goose | `dead claude/opus` | `report deepseek/deepseek-v4-pro` | 1 | `deepseek-v4-pro` | claude:claude/opus | goes on |
| ⚖ a report under the floor is a dead cell | — | goose | `report claude/opus` | `short deepseek/deepseek-v4-pro` | 1 | `opus` | goose:deepseek/deepseek-v4-pro | goes on |
| a dead leg does not rename the survivor | — | goose | `report moonshotai/kimi-k3` | `dead moonshotai/kimi-k3` | 1 | `claude-kimi-k3` | goose:moonshotai/kimi-k3 | goes on |
| no report at all fails the harvest | — | goose | `dead claude/opus` | `no file` | 0 | — | — | fails |
| a single-cell series declares no leg dead | — | — | `report claude/opus` | — | 1 | `opus` | — | goes on |
| a single cell with no report fails the harvest | — | — | `dead claude/opus` | — | 0 | — | — | fails |

Legend: every row stages once with harness A `claude`, a bundle whose `prepared_at` is `2026-12-21T05:00:41Z` and whose `run_id` is `r17`, and the series `platform`. `harness B` = leg B's harness; `—` = the series names one harness, there is no leg B, and `log B` is `—`. `log A`, `log B` = the leg's ride log, given as its lines in order; in them `<h>` is the leg's harness, and `the head for <m>` is the three lines `→ oracle r3 cell <h> (role retro — the gateway serves the model) — brief /tmp/b.md (1 bytes)` · `→ gateway(sessions): dispatch <m> [rail=r,harness=<h>,session=s,context_tokens=null] (task=retro-r3, round=1)` · `→ streaming pod log`:
- `report <m>` = the head for `<m>` · `BEGIN-RETRO-REPORT` · twenty lines `x` · `END-RETRO-REPORT`;
- `short <m>` = the same with nineteen lines `x`;
- `dead <m>` = the head for `<m>` alone;
- `no file` = the log was never written.

A line `x` is a content line: it is neither blank nor starts with `#`.

A leg with a head for `<m>` has the served value `<h>:<m>` and the slug that is the last path segment of `<m>`, with `<h>-` before it when both legs' slugs are equal; a leg with no file has `<h>:unserved` and the slug `unserved` ([RETRO-HARVEST-NAME](#retro-harvest-name) rules both). `reports?` = the number of reports staged. `staged?` = the slug of each staged file, in leg order: the file is `2026-12-21-platform-r17-<slug>.md` and holds the twenty lines `x`; `—` = no file is staged. `pr_body_names?` = the served value of the dead cell: the note holds `⚠ **PARTIAL RUN — no report from: <that value>.**` and the words `one cell's view, not the cross-checked pair`; `—` = no note is made. `harvest?` = `goes on` or `fails`.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-HARVEST-PARTIAL.md"

</details>

## RETRO-HARVEST-PR

A retry reuses an OPEN report PR on the branch (re-applying the harvested files on top of its head
and pushing them to its branch); with no open one, a MERGED one is reused, with nothing pushed, only
when its reports already equal the base's; otherwise a new branch is pushed and a PR opened (`retros: <series> <run> (<N> report(s), scheduled
retro)`). The PR body states the ruling it merges under: the bot review merges it and the operator
reads it after merge (operator ruling 2026-10-15). The harvest itself never arms auto-merge —
unverified which component arms it; expected the platform's machine-PR arming.

A series files its reports in its report repo, under its report directory, against the base: the default branch of that repo. The platform series files in `teststuffstash/homelab` under `docs/agents/retros`; a named series may file in its stack's repo. The branch is `retro/<day>-<series>-<run>`, with `<day>`, `<series>` and `<run>` as in a report's file name ([RETRO-HARVEST-NAME](#retro-harvest-name)).

The harvest decides the PR before it pushes, from two facts about that branch in the report repo — its open PR and its merged PR, each a URL or none — and, only when there is a merged PR and no open one, a third: whether the staged reports equal the base's. With an open PR it starts from that PR's head, pushes, and publishes the run under that PR; a merged PR beside it is not read. With no open PR and a merged one whose reports equal the base's, it pushes nothing and publishes under the merged PR. In every other case it starts from the base, pushes the branch, opens a new PR and publishes under that one.

A new PR is opened in the report repo, against the base, from the branch. Its title is `retros: <series> <run> (<N> report(s), scheduled retro)`, `<N>` the number of staged reports. Its body is one paragraph and, when the staging named a dead cell, a blank line and that cell's note ([RETRO-HARVEST-PARTIAL](#retro-harvest-partial)). The paragraph is the ruling sentences and, for a series that names a second harness, the cross-review sentence after one space. The legend under the second table gives both.

⚖ The body's sentences are the ones the report PRs carry today, and the cross-review sentence names today's cell launcher, `agents/retro-session.sh` (the option not taken: new wording, and no cross-review sentence until the island has a cell launcher. The reader of a two-cell report would lose the one instruction the PR gives).

Unverified — expected to hold; no row: a closed PR that was never merged is not read, so the run opens a new PR; whether the push of a branch whose PR has merged can land, and the reads of GitHub and git that give the three facts (the harvest command's).

⚖ **World:** none — every input is a cell of the row (the option not taken: recorded answers of GitHub's PR list. The read of the branch's PRs is the harvest command's and is recorded with it; the decision here takes its three facts as given). The old member's states are the comparison: the replay family `retro-harvest-push`.

#### Which PR does the run publish under?

| description | world | open PR | merged PR | reports equal the base's | starts_from? | pushed? | opened? | report_pr? |
|---|---|---|---|---|---|---|---|---|
| new-pr | — | — | — | — | the base | yes | yes | the new PR |
| open-pr | — | `https://github.com/teststuffstash/homelab/pull/2278` | — | — | the open PR's head | yes | no | `https://github.com/teststuffstash/homelab/pull/2278` |
| ⚖ merged-identical | — | — | `https://github.com/teststuffstash/homelab/pull/2050` | yes | — | no | no | `https://github.com/teststuffstash/homelab/pull/2050` |
| ⚖ a merged PR whose reports differ from the base's gets a new PR | — | — | `https://github.com/teststuffstash/homelab/pull/2050` | no | the base | yes | yes | the new PR |
| an open PR wins over a merged one | — | `https://github.com/teststuffstash/homelab/pull/2278` | `https://github.com/teststuffstash/homelab/pull/2050` | — | the open PR's head | yes | no | `https://github.com/teststuffstash/homelab/pull/2278` |

Legend: `open PR`, `merged PR` = the URL of the branch's open, or merged, report PR in the report repo; `—` = there is none. `reports equal the base's` = `yes` when the staged reports equal the files of the same names under the report directory on the base, `no` when they differ; `—` = the fact is not read (there is an open PR, or no merged one). `starts_from?` = what the pushed commit stands on: `the base` or `the open PR's head`; `—` = nothing is pushed. `pushed?` = `yes` when the harvest pushes the branch, `no` when it pushes nothing. `opened?` = `yes` when it opens a new PR. `report_pr?` = the PR the run is published under; `the new PR` = the one it opens.

#### What does a new PR say?

| description | world | series | stack | report repo | base | report dir | harness B | prepared_at | run_id | staged | dead cell | branch? | opened_in? | title? | body? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| both legs of the platform series report | — | platform | platform | teststuffstash/homelab | master | docs/agents/retros | goose | `2026-12-21T05:00:41Z` | r17 | `opus`, `kimi-k3.1-pro` = 2 | — | `retro/2026-12-21-platform-r17` | teststuffstash/homelab ← master | `retros: platform r17 (2 report(s), scheduled retro)` | ruling · legs |
| a dead cell's note ends the body | — | platform | platform | teststuffstash/homelab | master | docs/agents/retros | goose | `2026-12-21T05:00:41Z` | r17 | `opus` = 1 | goose:deepseek/deepseek-v4-pro | `retro/2026-12-21-platform-r17` | teststuffstash/homelab ← master | `retros: platform r17 (1 report(s), scheduled retro)` | ruling · legs · note |
| a named series files in its stack's repo, and one harness has no cross-review | — | feedback-triage | oracle | teststuffstash/oracle-fleet | master | docs/retros | — | `2026-12-23T05:00:12Z` | r6 | `kimi-k3.1-pro` = 1 | — | `retro/2026-12-23-feedback-triage-r6` | teststuffstash/oracle-fleet ← master | `retros: feedback-triage r6 (1 report(s), scheduled retro)` | ruling |
| the base is the report repo's default branch, whatever its name | — | feedback-triage | oracle | teststuffstash/oracle-fleet | main | docs/retros | — | `2026-12-23T05:00:12Z` | r6 | `kimi-k3.1-pro` = 1 | — | `retro/2026-12-23-feedback-triage-r6` | teststuffstash/oracle-fleet ← main | `retros: feedback-triage r6 (1 report(s), scheduled retro)` | ruling |
| the cross-review sentence names the stack and the series' own report directory | — | feedback-triage | oracle | teststuffstash/oracle-fleet | master | docs/retros | goose | `2026-12-23T05:00:12Z` | r6 | `opus`, `kimi-k3.1-pro` = 2 | — | `retro/2026-12-23-feedback-triage-r6` | teststuffstash/oracle-fleet ← master | `retros: feedback-triage r6 (2 report(s), scheduled retro)` | ruling · legs |

Legend: `series` = the series' name; `stack` = the stack the series reads. `report repo`, `base`, `report dir` = where the series files: the repo, its default branch, the directory of the reports in it. `harness B` = leg B's harness; `—` = the series names one harness. `prepared_at`, `run_id` = the bundle's fields. `staged` = the slug of each staged report, in leg order, then their number. `dead cell` = the served value of the dead cell the staging named; `—` = it named none. `branch?` = the branch (`$defs.branch` of [`harvest.schema.json`](harvest.schema.json)). `opened_in?` = `<repo> ← <base>`: the repo the PR is opened in and the branch it is opened against. `title?` = the PR's title. `body?` = the parts of the PR's body, in order:
- `ruling` = `FU-058 scheduled retro output — merges on the bot review; the operator reads it after merge (operator ruling 2026-10-15). Window and population are frozen in the evidence bundle; findings require explicit acceptance before queueing.`;
- `legs` = one space, then ``Cross-review legs: run `agents/retro-session.sh <stack> --cell <other-cell> --review <report dir>/<report>.md` per report.``, where `<stack>` and `<report dir>` are the row's cells and `<other-cell>` and `<report>` stand in the body as written;
- `note` = a blank line, then the note of the row's dead cell: it holds `⚠ **PARTIAL RUN — no report from: <dead cell>.**` ([RETRO-HARVEST-PARTIAL](#retro-harvest-partial)).

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-HARVEST-PR.md"

</details>

## RETRO-BELT

After publishing, the harvest pushes `retro_report_last_success_timestamp <now>` to
`…/metrics/job/platform-retro/series/<series>`, retried once after 3 s; a push that still fails
amends the PR body (⚠ PUSHGATEWAY PUSH FAILED) instead of leaving a log line. `RetroReportOverdue`
fires when, for any series, the newest sample over 8 days (`max by (series)` of
`max_over_time(…[8d])`, so a pushgateway restart does not page) is older than 7 days + 3 h for 30 min;
a never-pushed metric reads as epoch 0. A quiet week's push ([RETRO-GUARD-QUIET](guard.md#retro-guard-quiet))
lands in the same series under `outcome=quiet` and satisfies the same `max by (series)`.

One attempt is one request: `POST http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/<series>` with the body `retro_report_last_success_timestamp <time>` and a line feed, `<time>` the time of that attempt in whole seconds since the epoch. An attempt has landed when the Pushgateway answers with a status from 200 to 299. Any other status, and no answer within 10 seconds, is a failed attempt. After a failed first attempt the harvest waits 3 seconds and makes a second, with that attempt's own time. It never makes a third. When the second has failed too, the harvest sets the report PR's body to the body this run gives a new PR ([RETRO-HARVEST-PR](#retro-harvest-pr)), followed by a blank line and the warning `⚠ **PUSHGATEWAY PUSH FAILED** — the RetroReportOverdue alert will fire stale until the next successful push. The report itself landed successfully.` A failed push does not fail the harvest: the report has landed.

⚖ A status outside 200 to 299 is a failed attempt (the option not taken: only a request with no answer fails, as the step's `curl` without `--fail` has it today. A sample the Pushgateway refused would then count as pushed, and the belt would report a success it did not have).

Unverified — expected to hold; no row: the status the Pushgateway gives a sample it takes (200 by its documentation; the rule above holds for any status from 200 to 299); the 10 seconds; the amendment of a reused PR's body, which replaces what an earlier run of the week wrote there.

⚖ **World:** none — every input is a cell of the row, an attempt's answer included (the option not taken: a recorded answer of the Pushgateway. Recording one is a push to the live Pushgateway, a write that neither intake nor a ride makes). The old member's states are the comparison: the replay family `retro-push-belt`.

#### How often does the harvest push, and when is the PR body amended?

| description | world | answer 1 | answer 2 | attempts? | waited? | landed? | pr_body_amended? |
|---|---|---|---|---|---|---|---|
| push-ok | — | 200 | — | 1 | — | yes | no |
| push-retry-ok | — | no answer | 200 | 2 | 3 s | yes | no |
| ⚖ push-fails | — | no answer | no answer | 2 | 3 s | no | yes |
| ⚖ a push the Pushgateway refuses is a failed attempt | — | 400 | 200 | 2 | 3 s | yes | no |
| ⚖ a refusal after no answer fails the push | — | no answer | 500 | 2 | 3 s | no | yes |
| any status from 200 to 299 has landed | — | 202 | — | 1 | — | yes | no |

Legend: `answer 1`, `answer 2` = what the Pushgateway answers the first, and the second, attempt: an HTTP status, or `no answer` (no answer within 10 seconds); `—` in `answer 2` = the second attempt is not made. `attempts?` = the number of requests sent. `waited?` = the wait between the two attempts; `—` = there is no second attempt and no wait. `landed?` = `yes` when an attempt has landed. `pr_body_amended?` = `yes` when the report PR's body gets the warning, `no` when it stays as it is.

#### What is sent?

| description | world | series | time 1 | time 2 | url? | body 1? | body 2? |
|---|---|---|---|---|---|---|---|
| the platform series, one attempt | — | platform | 1798002384 | — | `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/platform` | `retro_report_last_success_timestamp 1798002384` | — |
| a named series pushes under its own name, and a retry carries its own time | — | feedback-triage | 1798002384 | 1798002387 | `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/feedback-triage` | `retro_report_last_success_timestamp 1798002384` | `retro_report_last_success_timestamp 1798002387` |

Legend: `series` = the series' name. `time 1`, `time 2` = the clock at the first, and the second, attempt, in whole seconds since the epoch; `—` in `time 2` = the first attempt landed and no second is made; where `time 2` is set, the first attempt got `no answer` (any failed answer gives the same cells). `url?` = the URL every attempt of the row is sent to, by `POST` (`$defs.belt_push.url` of [`harvest.schema.json`](harvest.schema.json)). `body 1?`, `body 2?` = the body of the first, and the second, request: the line shown and a line feed (`$defs.belt_push.body`); `—` = that request is not sent.

#### What does the amended PR body say?

| description | world | run's PR body | amended_body? |
|---|---|---|---|
| the warning follows the body | — | ruling | ruling · warning |
| ⚖ an amended body keeps the dead cell's note | — | ruling · legs · note | ruling · legs · note · warning |

Legend: `run's PR body` = the body this run gives a new PR, in the parts of [RETRO-HARVEST-PR](#retro-harvest-pr) (`ruling`, `legs`, `note`), built for the platform series (stack `platform`) and the report directory `docs/agents/retros`: with no harness B where the cell holds `ruling` alone, with harness B `goose` where it holds `legs`, and with the dead cell `goose:unserved` where it holds `note`. `amended_body?` = the body the report PR is set to after two failed attempts (both got `no answer`; any two failed answers give the same body): the run's PR body unchanged, then `warning` = a blank line and `⚠ **PUSHGATEWAY PUSH FAILED** — the RetroReportOverdue alert will fire stale until the next successful push. The report itself landed successfully.` ⚖ The option not taken in the second row: a body built anew for the amendment, which could drop the note the PR was opened with.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "RETRO-BELT.md"

</details>
