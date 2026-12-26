---
id: IF-CARD-SWITCH
use-cases: [UC-1]
schema: card-switch.schema.json
---
# The card's switch-over — whose environment card a ride gets

*Did the island write this ride's card, and would it have said what the old one says?* A launcher sources `islands/launch/bin/card.sh` and calls three functions. Whose card the worker reads is one flag. While the old one is read, the island's is written beside it and the two are compared. How the island writes a card is its card run, `python3 -m launch.card_run`; what a card says is [context.md](context.md).

## Interface — the machine half

| requirement | schema path | function | returns |
|---|---|---|---|
| [LAUNCH-CARD-SWITCH-SELECT](#launch-card-switch-select) | `impl`, `card`, `flag` | `launch_island_card_impl`; `launch_island_card <card file> <claims file> <harness> <model> <launcher argv…>` | prints `new` or `old`; 0 · 1 |
| [LAUNCH-CARD-SWITCH-SHADOW](#launch-card-switch-shadow) | `shadow` | `launch_island_card_shadow <old card file> <old NO_ARM> <claims file> <harness> <model> <launcher argv…>` | always 0 |
| [LAUNCH-CARD-SWITCH-REPORT](#launch-card-switch-report) | `launch_island_card`, `launch_island_card_shadow` | — | — |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-CARD-SWITCH-SELECT](#launch-card-switch-select) | the flag and the run | 🚧 WIP → #4024 (its rows are cases in `islands/launch/tests/card_switch/`, passing locally; nothing published) |
| [LAUNCH-CARD-SWITCH-SHADOW](#launch-card-switch-shadow) | the comparison | 🚧 WIP → #4024 (its rows are cases in `islands/launch/tests/card_switch/`, passing locally, those of "Both cards of one dispatch" with the island's card run and the old launcher's card clause, the others with a stand-in card run; nothing published) |
| [LAUNCH-CARD-SWITCH-REPORT](#launch-card-switch-report) | the report | 🚧 WIP → #4024 (its rows are cases in `islands/launch/tests/card_switch/`, passing locally; nothing published) |

### LAUNCH-CARD-SWITCH-SELECT

`launch_island_card_impl` prints whose card the ride gets. `LAUNCH_ISLAND_CARD_FALLBACK` set to `0` selects the island's; unset or empty takes the default, the line `LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT=1` of `islands/launch/bin/card.sh`, which selects the old one. ⚖ Any other value selects the old one, as the admission's flag reads it ([LAUNCH-SWITCH-SELECT](switch-over.md#launch-switch-select)). Not taken: one flag for both members — the two flip on different days.

`launch_island_card` starts the card run with the `python3` on `PATH`, on the launcher's argv, the admission's harness and model and the file that holds the claim read's answer (an empty word when that read failed). It hands the run the launcher's own values of `ROUNDS_MAX`, `AGENT_BASE_IMAGE`, `GROUND_RULES_FILE`, `AGENT_PREFLIGHT` and the seven proxy variables, whether the launcher exported them or not, a variable the launcher has not set staying unset; an unset or empty `GROUND_RULES_FILE` is the ground rules of the checkout the glue stands in. With a card it writes the text to `<card file>` and returns 0. ⚖ With no card — the run said so, ended without its last record, or took more than 30 s (unverified — no row waits) — it returns 1, leaves `<card file>` empty, and the launcher uses the old card. Not taken: a dispatch that stops for want of a card; the old launcher rides without one. The lines of a run that ended with its last record go to stderr, in order, with a card or without one. A run that ended without it has the one line `launch-card: no card — the card run ended without an answer` in their place. The launcher argv holds one `--context-repo` for each repo the launcher clones for the ride, those it adds by itself included; for `circles` those are `https://github.com/teststuffstash/circles-iac.git` and `https://github.com/teststuffstash/homelab.git`.

**World:** `launcher-vars` — the row's cells are its whole condition.

#### Whose card does a ride get?

Legend: `default line` = the value of `LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT` in the file; `flag` = `LAUNCH_ISLAND_CARD_FALLBACK`; `admission flag` = `LAUNCH_ISLAND_FALLBACK`.

| description | world | default line | flag | admission flag | impl? |
|---|---|---|---|---|---|
| shipped-default-old | launcher-vars | 1 | unset | unset | old |
| empty-is-default | launcher-vars | 0 | empty | unset | new |
| zero-new | launcher-vars | 1 | `0` | unset | new |
| one-old | launcher-vars | 0 | `1` | unset | old |
| other-value-old ⚖ | launcher-vars | 0 | `no` | unset | old |
| the-admissions-flag-does-not-flip-it ⚖ | launcher-vars | 1 | unset | `0` | old |

#### What does the island's card hand its launcher?

Legend: `run` = what the card run leaves in its file: its `LINE` records, its `CARD` and its `OUTCOME`, joined by ` + ` (`nothing` = no file content). `card file?` = what `<card file>` holds afterwards. `stderr?` = the lines on stderr, joined by ` + ` (`—` = none).

| description | world | run | rc? | card file? | stderr? |
|---|---|---|---|---|---|
| a card | launcher-vars | `CARD` = `the card` and a line break + `OUTCOME` = `card` | 0 | `the card` and a line break | — |
| a card with a line | launcher-vars | `LINE` = `WARN: x` + `CARD` = `the card` and a line break + `OUTCOME` = `card` | 0 | `the card` and a line break | `WARN: x` |
| no card ⚖ | launcher-vars | `LINE` = `unknown arg: --bogus` + `OUTCOME` = `no-card` | 1 | nothing | `unknown arg: --bogus` |
| a card with no last record ⚖ | launcher-vars | `LINE` = `WARN: x` + `CARD` = `the card` and a line break | 1 | nothing | `launch-card: no card — the card run ended without an answer` |
| a run that ended at once ⚖ | launcher-vars | nothing | 1 | nothing | `launch-card: no card — the card run ended without an answer` |

#### What does the card run get?

Legend: every row calls `launch_island_card` with harness `claude`, model `claude/opus` and the argv `homelab --round 2`. `launcher` = the variables set in the caller's shell and not exported (`none` = none of those the prose names). `claims file` = the argument. `run sees?` = what the card run's process is started with, joined by `; `: a variable and its value, a variable that is unset, or an argument. `<checkout>` = the checkout the glue stands in.

| description | world | launcher | claims file | run sees? |
|---|---|---|---|---|
| an unexported variable reaches it | launcher-vars | `AGENT_BASE_IMAGE=x:y` | `/c.json` | `AGENT_BASE_IMAGE=x:y`; `--claims /c.json`; `--harness claude --model claude/opus`; `-- homelab --round 2` |
| what is not set stays unset | launcher-vars | none | `/c.json` | `ROUNDS_MAX` unset; `AGENT_MIRROR_MCR` unset; `GROUND_RULES_FILE=<checkout>/agents/ground-rules.md` |
| an empty proxy variable stays empty | launcher-vars | `AGENT_MIRROR_MCR=` | `/c.json` | `AGENT_MIRROR_MCR=` |
| the launcher's own ground rules | launcher-vars | `GROUND_RULES_FILE=/g.md` | `/c.json` | `GROUND_RULES_FILE=/g.md` |
| a claim read that failed | launcher-vars | none | the empty word | no `--claims` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-CARD-SWITCH-SELECT.md"

</details>

### LAUNCH-CARD-SWITCH-SHADOW

After the old launcher has rendered its card, it calls `launch_island_card_shadow` with a file that holds that card, with its own arming — `NO_ARM` as it stands then, empty when the ride's PR arms — and with the last arguments of `launch_island_card`, from the claims file on. The island's card is written as `launch_island_card` writes it and compared with the old one; a run that gives a card has its lines left out, for the old launcher printed its own. The shadow changes nothing in the caller's shell, and what it reads are the card run's reads.

**The comparison is by fact.** Each card is split into its parts: the heading, the ground-rules block, and then the fact lines, each known by the text its fact's line starts with in [`context.schema.json`](context.schema.json); the goal lines are the bullet and the quoted lines under it, and the image-volume lines are one part. The parts are named, in the card's order: `heading`, `ground_rules`, `package_proxies`, `context_repos`, `docker`, `egress`, `web_research`, `round`, `write_scope`, `base`, `goal`, `issue_context`, `image_volumes`, `specs_process`, `feedback_tool`, `version_skew`; a line that is none of these is `other`. A part differs when its text differs or one card lacks it. When every part is equal and the two texts are not, `order` differs.

⚖ **The base line is judged by the old launcher's arming.** The old line says `This PR is human-gated: it will NOT auto-merge, which is deliberate.` on every base but `master`, armed or not, so the two texts alone do not tell a ruled difference from a wrong arming. Where the island's card has a base line, `base` differs unless that line says what the old launcher's arming is: armed for an empty `NO_ARM`, human-gated for any other value — also when the two texts are equal. Not taken: the texts alone, which would pass an island card that says "armed" on a ride the old launcher left un-armed.

⚖ **Two differences are ruled and are not counted.** `base`: on a ride the old launcher armed, its line says human-gated where the island's says armed, for the same base — [LAUNCH-CARD-FACTS](context.md#launch-card-facts) rules the island's, for an armed ride only. `goal`: the island's quote ends with empty quoted lines the old one leaves out, and is otherwise the same — the same requirement quotes the last empty line. Each is named after the result as `ruled=<facts>`. Any other difference in either part is counted. Not taken: counting them, which makes every Goal's child a miss and hides a real one; and leaving `base` and `goal` out of the comparison, which would miss a wrong base or a wrong Goal.

The result is one stderr line: `launch-shadow: card repo=<the first argument> task=<task> result=match`, with ` ruled=<facts>` after it when there are ruled differences; or `result=differs facts=<the names, comma-joined, in the order above>`, with ` ruled=<facts>` likewise, and then for each differing fact one line `launch-shadow: difference <fact> old=<text> new=<text>` (unverified — no row reads the texts; each is cut to its first 300 characters and is one line). ⚖ A run that gives no card is `result=no-card`, followed by the run's own lines; an old card that cannot be read, or is empty, is `result=unreadable`. Not taken: either as a difference — no two cards were compared. A dispatch with no `--task` has `task=none`. `LAUNCH_ISLAND_CARD_SHADOW=0` turns the shadow off; any other value, or none, leaves it on. (Unverified — no row: the run's lines after `no-card`, an old card file that cannot be read, `task=none`, another value of the switch.)

A shadow adds at most 70 s to a launch: 30 s for the card run, 10 s for the comparison, and 10 s for each push, of which there are at most three. A card run out of time gives no card; a comparison out of time is `result=unreadable` (unverified — no row waits).

**World:** `launcher-vars` — the row's cells are its whole condition. For "Both cards of one dispatch", `homelab-278-parents` — the recorded parent read of homelab#291, whose Goal #278 has a body that ends in no line break — or `launcher-vars`, as the row names.

#### What does a card shadow say?

Legend: `old NO_ARM` = the second argument (`empty` = the old launcher armed the ride; `1` = it did not). `old card` and `new card` = each side's card, given by its change from `K` (`K` = it is `K`). `K` = the card of a ride of `homelab`, task `issue-291`, into `goal/12-slug`, armed, under Goal #278, as the island writes it, whose quoted Goal ends in the line `  > 1. done`. `result?` = the text of the `launch-shadow: card …` line from `result=` on (`no line` = no line is printed). The `old card` cell may also set `LAUNCH_ISLAND_CARD_SHADOW`. In every row the function returns 0.

| description | world | old NO_ARM | old card | new card | result? |
|---|---|---|---|---|---|
| same-card | launcher-vars | empty | K | K | `result=match` |
| the-ruled-base-line ⚖ | launcher-vars | empty | the base line says human-gated | K | `result=match ruled=base` |
| armed-where-the-old-ride-is-not ⚖ | launcher-vars | 1 | the base line says human-gated | K | `result=differs facts=base` |
| both-not-armed | launcher-vars | 1 | the base line says human-gated | the base line says human-gated | `result=match` |
| human-gated-where-the-old-ride-is-armed ⚖ | launcher-vars | empty | the base line says human-gated | the base line says human-gated | `result=differs facts=base` |
| the-ruled-goal-end ⚖ | launcher-vars | empty | K | one more line `  > ` ends the Goal's quote | `result=match ruled=goal` |
| both-ruled ⚖ | launcher-vars | empty | the base line says human-gated | one more line `  > ` ends the Goal's quote | `result=match ruled=base,goal` |
| another-base-is-counted | launcher-vars | empty | the base line says human-gated and names `goal/13-other` | K | `result=differs facts=base` |
| another-goal-line-is-counted | launcher-vars | empty | the Goal's quote ends in `  > 1. not done` | K | `result=differs facts=goal` |
| docker-differs | launcher-vars | empty | the Docker line is the one of a ride with a daemon | K | `result=differs facts=docker` |
| a-counted-beside-a-ruled | launcher-vars | empty | the base line says human-gated; the round line says round 2 | K | `result=differs facts=round ruled=base` |
| a-fact-one-side-lacks | launcher-vars | empty | K has no issue-context line | K | `result=differs facts=issue_context` |
| ground-rules-differ | launcher-vars | empty | the ground-rules block has one more line | K | `result=differs facts=ground_rules` |
| a-line-no-fact-owns | launcher-vars | empty | the line `- **New: fact.**` stands after the round line | K | `result=differs facts=other` |
| the-order-differs | launcher-vars | empty | the egress and the web-research line change places | K | `result=differs facts=order` |
| no-card ⚖ | launcher-vars | empty | K | the run gives no card | `result=no-card` |
| the-old-card-is-empty ⚖ | launcher-vars | empty | an empty file | K | `result=unreadable` |
| switched-off | launcher-vars | empty | the Docker line is the one of a ride with a daemon; `LAUNCH_ISLAND_CARD_SHADOW=0` | K | no line |

#### Both cards of one dispatch

Legend: `argv` = the launcher's argv, with `--round 1 --recipe .agents/fix.yaml` left out of the cell; harness `claude`, model `claude/opus`; the claims are [LAUNCH-CARD-RUN](card-run.md#launch-card-run)'s `C1`. `issue` = the machine block the issue read answers (`—` = no issue is read). `old side` = the old card is the old launcher's own clause given the same dispatch, and the old `NO_ARM` is the one it derives, both changed only as the cell says (`—` = unchanged). The old side's quoted Goal is made by the old launcher's own expression from the world's recorded Goal. `result?` = as in "What does a card shadow say?".

| description | world | argv | issue | old side | result? |
|---|---|---|---|---|---|
| a ride into master | homelab-278-parents | `homelab --task issue-291` | `Touches: docs/x.md` | — | `result=match` |
| a Goal's child on the Goal's base ⚖ | homelab-278-parents | `homelab --task issue-291` | `Touches: docs/x.md; Base: goal/278-x` | — | `result=match ruled=base` |
| a Goal's child passed --no-arm | homelab-278-parents | `homelab --task issue-291 --no-arm` | `Touches: docs/x.md; Base: goal/278-x` | — | `result=match` |
| the old side did not arm what the island calls armed ⚖ | homelab-278-parents | `homelab --task issue-291` | `Touches: docs/x.md; Base: goal/278-x` | `NO_ARM=1` | `result=differs facts=base` |
| the old side has a daemon the island's does not | homelab-278-parents | `homelab --task issue-291` | `Touches: docs/x.md` | `DOCKER=1` | `result=differs facts=docker` |
| the context repos the launcher adds for circles, handed over as flags ⚖ | launcher-vars | `circles --context-repo https://github.com/teststuffstash/circles-iac.git --context-repo https://github.com/teststuffstash/homelab.git` | — | — | `result=match` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-CARD-SWITCH-SHADOW.md"

</details>

### LAUNCH-CARD-SWITCH-REPORT

Each run is reported to the Pushgateway by a `PUT` per group, at the address, with the bound and with the failure line of [LAUNCH-SWITCH-REPORT](switch-over.md#launch-switch-report). `<repo>` is the launcher's first argument, `none` when it is empty (unverified — no row). The timestamp gauges hold the Unix time of the push (unverified — no row fixes the clock).

- `/metrics/job/launch_island_member/member/card/repo/<repo>`: `launch_island_card_last_run_timestamp_seconds` and `launch_island_card_erred`, each labelled `impl`. `launch_island_card` pushes it with `impl="new"`, erred 1 when it returns 1; `launch_island_card_shadow` pushes it with `impl="old"` and erred 0, whether or not the shadow is switched off.
- `/metrics/job/launch_island_member/member/card-shadow/repo/<repo>`: `launch_island_card_shadow_last_run_timestamp_seconds`, `launch_island_card_shadow_differences` (the number of facts counted) and `launch_island_card_shadow_uncompared` (1 for `no-card` and `unreadable`, else 0). Pushed by a shadow that compared or tried to.
- `/metrics/job/launch_island_member/member/card-shadow-miss/repo/<repo>`: `launch_island_card_shadow_last_miss_timestamp_seconds`, pushed only by a shadow whose result is not `match`.

⚖ The gauges have names of their own. The admission's shadow is counted over every group of `launch_island_shadow_last_run_timestamp_seconds`, and its alert reads `launch_island_member_erred`: a card run under those names would be counted as an admission. Not taken: the admission's gauges with another `member`.

**World:** `launcher-vars` — the row's cells are its whole condition; the Pushgateway is a stand-in that records each request.

#### What does a card run push?

Legend: every row's argv starts `homelab`, so each group's path ends `/repo/homelab`. `run` = the function called and what the card run or the comparison gave. `card group?` = `impl` and erred; `shadow group?` = differences and uncompared; `miss group?` = whether the third group is pushed; `—` = no push of that group. The `run` cell may also set `LAUNCH_ISLAND_CARD_SHADOW`.

| description | world | run | card group? | shadow group? | miss group? |
|---|---|---|---|---|---|
| new-card | launcher-vars | `launch_island_card`, a card | new, 0 | — | — |
| new-no-card ⚖ | launcher-vars | `launch_island_card`, no card | new, 1 | — | — |
| shadow-match | launcher-vars | `launch_island_card_shadow`, `result=match` | old, 0 | 0, 0 | — |
| shadow-match-with-a-ruled-fact ⚖ | launcher-vars | `launch_island_card_shadow`, `result=match ruled=base` | old, 0 | 0, 0 | — |
| shadow-two-facts-differ | launcher-vars | `launch_island_card_shadow`, `result=differs facts=docker,round` | old, 0 | 2, 0 | yes |
| shadow-no-card | launcher-vars | `launch_island_card_shadow`, `result=no-card` | old, 0 | 0, 1 | yes |
| shadow-unreadable | launcher-vars | `launch_island_card_shadow`, `result=unreadable` | old, 0 | 0, 1 | yes |
| shadow-switched-off | launcher-vars | `launch_island_card_shadow`, `LAUNCH_ISLAND_CARD_SHADOW=0` | old, 0 | — | — |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-CARD-SWITCH-REPORT.md"

</details>
