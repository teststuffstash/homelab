---
id: IF-CARD-RUN
use-cases: [UC-1]
schema: card-run.schema.json
---
# The card run — one process writes a ride's environment card

*Which card does this dispatch get?* A launcher starts one process with its own argv, and gets the card's text back in a file. What a card says is [context.md](context.md); this page says what the process is given, what it reads and when it gives no card.

## Interface — the machine half

| requirement | schema path | command | answer |
|---|---|---|---|
| [LAUNCH-CARD-RUN](#launch-card-run) | `arguments`, `variables`, `records` | `python3 -m launch.card_run --out <file> --harness <h> --model <m> --parser <path> --footprint <path> [--claims <file>] -- <launcher argv…>` | the records in `<file>` |

## Requirement index

| Requirement | section | Status |
|---|---|---|
| [LAUNCH-CARD-RUN](#launch-card-run) | the run | 🚧 WIP → #4024 (its rows are cases in `islands/launch/tests/card_run/`, passing locally against `islands/launch/src/launch/card_run.py`, with a stand-in `gh` and stand-in registries; nothing published) |

### LAUNCH-CARD-RUN

**What it is given.** The launcher's argv stands after `--` and is parsed as [LAUNCH-DISPATCH-ARGV](dispatch.md#launch-dispatch-argv) says; the ride's repo is `teststuffstash/<the first argument>`. `--harness` and `--model` are the admission's answer. `--claims` names a file that holds the answer of the launcher's one read of the AgentStack claims; the argument left out is a claim read that failed, and so is a file that is not a JSON object with an `items` list. `--parser` is the path of the one body parser and `--footprint` the path of the scan's footprint predicate; both are called in place. From its environment the run takes `ROUNDS_MAX`, `AGENT_BASE_IMAGE`, `GROUND_RULES_FILE`, `AGENT_PREFLIGHT` (`0` = pre-flight off) and the seven proxy variables of [LAUNCH-CARD-FACTS](context.md#launch-card-facts). A recipe whose file name starts with `research` is a research recipe, and any other is a fix recipe.

**The claim's part.** The ride's claim is the first `spec.repos` entry, in the answer's order, whose `name` is the first argument: its `fixer`, `specs` and `extraSpecs`, and the `spec.mcp.endpoint` of the claim that holds it. ⚖ When two entries have the name, the first decides. Not taken: the last one; and no card for a repo listed twice — the old launcher takes the first `specs`, egress and MCP endpoint it finds. ⚖ A read that answers and lists the repo nowhere is a claim that declares nothing: the card has the lines of such a claim. Not taken: no card for a repo no claim lists — the old launcher rides it.

**The reads.** The run reads GitHub with `gh api --include <path>`, and its answer is the status on the first line and the body after the first empty line, whatever `gh` exits with: `gh` exits 1 on a 404 that is an answer. A call that prints no status line got no answer. The reads are made in this order, each only when the card needs it: the issue (`GET /repos/<repo>/issues/<n>`), for a task `issue-<N>` or `research-<N>-<slug>` with pre-flight on; the parents of the issue such a task names, pre-flight on or off, as [LAUNCH-PREFLIGHT-GOAL-BUDGET](dispatch.md#launch-preflight-goal-budget)'s walk reads them; the open-PR list, for a `--work-branch` whose ride would otherwise arm; and the pin file or a further root's `README.md` with the registry's answer, as [LAUNCH-CARD-SPECS-PROCESS](context.md#launch-card-specs-process) says. The issue's body gives the declared `Base:` and `Touches:`, each through the parser. ⚖ For a `research-<N>-<slug>` task the issue gives the declared `Base:` only; its `Touches:` is not used ([LAUNCH-CARD-FACTS](context.md#launch-card-facts) calls such a task a ride with no issue body to read for the footprint, so the process line is `none`). Not taken: reading its `Touches:` too, which would mount the spec process for a footprint that reaches the specs root. With pre-flight off no issue is read, so the ride has no declared `Base:` and no `Touches:` ([LAUNCH-CARD-FACTS](context.md#launch-card-facts)). The issue read answers when its status is 200 and its body is a JSON object whose `body` is a text or `null`, `null` being an issue with no text; every other answer is an issue that cannot be read. Which answers of a parent read are answers is LAUNCH-PREFLIGHT-GOAL-BUDGET's. The registries are asked as [LAUNCH-CARD-SPECS-PROCESS](context.md#launch-card-specs-process) and [LAUNCH-CARD-FACTS](context.md#launch-card-facts), "How an entry's registry is asked", say, each reference of a kept image-volume entry once and after the `gh` reads; `LAUNCH_ISLAND_REGISTRY_URL` replaces `https://ghcr.io` and `LAUNCH_ISLAND_LAN_REGISTRY_URL` replaces `https://registry.teststuff.net`. The run sends no write anywhere.

⚖ **An issue that cannot be read gives no card.** Its base and its footprint would be guesses, and the card is read as ground truth. Not taken: the old launcher's answer, which takes a failed read as an issue that declares nothing and tells the worker its base is `master`.

⚖ **A parser or a predicate that is not there gives no card.** When no file stands at the `--parser` or the `--footprint` path, the run ends before any read. Not taken: LAUNCH-PREFLIGHT-BODY's degrade, which reads the key as absent — the card would state the base `master` for an issue nobody could parse.

⚖ **The card run hands back no line about an image volume.** It asks the registries and writes the card's image-volume lines, and the lines of "The lines of the entries" are its caller's to print: the dispatch run prints them where it asks ([LAUNCH-DISPATCH-RUN](dispatch-run.md#launch-dispatch-run)), and the old launcher prints its own. Not taken: `LINE` records for them here too, which a launcher that runs this beside its own derivation would print twice.

**What it answers.** The file named by `--out` holds records, each a name, a NUL, a value and a NUL: one `LINE` per line for the launcher's stderr; then, when there is a card, one `CARD` with its text; and last `OUTCOME`, `card` or `no-card`. ⚖ `OUTCOME` stands last and the file is put in place whole, so a run that ended early leaves no answer that reads as one; the exit code says nothing. Not taken: the exit code — Python ends with 1 on any fault. A run with no card has one `LINE` that says why: the line of the read or the refusal that ended it, as the page that owns it words it (an issue that cannot be read has the line of [LAUNCH-BUNDLE-DIRECTIVE](context.md#launch-bundle-directive)'s deferral for that call; an argv the parse refuses has the parse's line), or, for a missing file, `launch-card: no card — no body parser at <path>` or `launch-card: no card — no footprint predicate at <path>`. ⚖ A run with a card has no `LINE` but the `WARN` of a ground-rules block that is not available. The lines about the base and the arming and the parser's `LEGACY-GRAMMAR` line are the pre-flight's, which reads the same body: not taken: handing them back here too, which would count each legacy body twice for one dispatch.

**What the parts answer in the rows below**, in the words of their own requirements. A claim read that failed gives the card of a claim that declares nothing. A declared `Base:` is the ride's base, and the ride is armed; the commit `--ref` names is the ride's base, and the ride is not armed; #4226, the open PR on the work branch `fix/issue-4222-fix-round-items` in `homelab-open-prs`, has no label, and leaves the ride armed. The round is the argv's `--round`, and 1 when it has none. The card carries the issue-context line for a task `issue-<N>` whose issue was read, and for no other ride. The parse refuses an argument it does not know with `unknown arg: <argument>`. An issue read that fails has the line `→ dispatch deferred — directive unreadable (GET <path>) — the next pass retries`. A machine block with a key the parser does not know is refused before the parent read, with `PREFLIGHT REFUSED: malformed machine block on <repo>#<n>`. A parent read that answers 404 with the message `No parent issue found` is the answer that there is no parent; a 404 with any other message, and a 503, are reads that fail, with the line `→ dispatch deferred — parent issue unreadable (GET <path>), cannot walk to the goal — the next pass retries`.

Unverified — no row: a claims file that is not a JSON object with an `items` list; a further root's `README.md` read by this run; the `WARN` of missing ground rules as a `LINE`; `ROUNDS_MAX` and the proxy variables reaching the card; that the file is put in place whole; that the run sends no write; how long a `gh` call may take; that the registries are asked after the `gh` reads (both rows of "A claim's image volumes" have no `gh` read).

**World:** each row names its own. `homelab-278-parents` — the recorded parent reads of the goal #278 tree. `homelab-open-prs` — the recorded open-PR list. `homelab-snippets-pin` — the recorded pin file, which names v0.6.9. The registry's answer is no world's: in every row a stand-in registry answers that the image of v0.6.9 is published. No world records the issue itself: its machine block is the row's `issue` cell. A row that names two takes each call's answer from the world that records it. `launcher-vars` — the row's cells are its whole condition.

#### Which card a run writes

Legend: every run has `--harness claude --model claude/opus`, a ground-rules file that is there, no `ROUNDS_MAX`, no proxy variable, `AGENT_BASE_IMAGE=registry.teststuff.net/agent-base:1`, and pre-flight on unless `argv` says otherwise. `argv` = the launcher's argv (`AGENT_PREFLIGHT=0` before it = that variable is set). `claims` = the claims file: `C1` = one claim whose `spec.repos` is `[{name: homelab, fixer: {egress: {enforce: true, profile: python}}, specs: {root: gateway/specs, tests: gateway/tests}}, {name: circles, fixer: {docker: true}}]`, with no `spec.mcp`; `C2` = `C1` followed by a second claim whose `spec.mcp.endpoint` is `https://mcp.example/` and whose `spec.repos` is `[{name: homelab, fixer: {docker: true}}, {name: oracle-iac}]`; `none` = the argument is left out, a claim read that failed. `issue` = the machine block of the issue the task names, its keys joined by `; ` (`no block` = the issue read answers a body with none; `—` = no issue is read). `card?` = the card's facts that tell the row, joined by `; `: `docker` (yes or no), `egress` (`enforced, <profile>` or `monitored`), `base` (the base the base-branch line names and `armed` or `not armed`; `master` = no such line), `goal` (the Goal the goal lines name; `none` = no such lines), `process` (the spec-process line: `mounted`; `none` = no line), `issue context` (yes = the card carries the issue-context line; no = it does not), `mcp` (yes = the feedback-tool line; no = none), `round` (the round the card names). `calls?` = the paths `gh` is asked for, in order, joined by ` → `, with `R` for `/repos/teststuffstash/homelab` (`—` = none).

| description | world | argv | claims | issue | card? | calls? |
|---|---|---|---|---|---|---|
| a dispatch with no task reads nothing | launcher-vars | `homelab --recipe .agents/fix.yaml` | C1 | — | docker no; egress enforced, python; base master; goal none; process none; issue context no; mcp no; round 1 | — |
| an issue under a Goal | homelab-278-parents | `homelab --task issue-291 --round 2 --recipe .agents/fix.yaml` | C1 | `Touches: docs/x.md` | docker no; egress enforced, python; base master; goal #278; process none; issue context yes; mcp no; round 2 | `R/issues/291` → `R/issues/291/parent` |
| the Goal two levels up | homelab-278-parents | `homelab --task issue-367 --recipe .agents/fix.yaml` | C1 | `Touches: docs/x.md` | docker no; egress enforced, python; base master; goal #278; process none; issue context yes; mcp no; round 1 | `R/issues/367` → `R/issues/367/parent` → `R/issues/295/parent` |
| a declared goal base | homelab-278-parents | `homelab --task issue-291 --recipe .agents/fix.yaml` | C1 | `Touches: docs/x.md; Base: goal/12-slug` | docker no; egress enforced, python; base goal/12-slug, armed; goal #278; process none; issue context yes; mcp no; round 1 | `R/issues/291` → `R/issues/291/parent` |
| a footprint that reaches the specs pair | homelab-278-parents · homelab-snippets-pin | `homelab --task issue-291 --ref 4906c99ceafc07312a01aa9b40f06fb1690cb921 --recipe .agents/fix.yaml` | C1 | `Touches: gateway/specs/x.md` | docker no; egress enforced, python; base 4906c99ceafc07312a01aa9b40f06fb1690cb921, not armed; goal #278; process mounted; issue context yes; mcp no; round 1 | `R/issues/291` → `R/issues/291/parent` → `R/contents/gateway/scripts/lib/snippets.sh?ref=4906c99ceafc07312a01aa9b40f06fb1690cb921` |
| a fix round reads the work branch's PR | homelab-278-parents · homelab-open-prs | `homelab --task issue-291 --work-branch fix/issue-4222-fix-round-items --recipe .agents/fix.yaml` | C1 | `Touches: docs/x.md; Base: goal/12-slug` | docker no; egress enforced, python; base goal/12-slug, armed; goal #278; process none; issue context yes; mcp no; round 1 | `R/issues/291` → `R/issues/291/parent` → `R/pulls?state=open&per_page=100` |
| a research task reads its issue for the base ⚖ | homelab-278-parents | `homelab --task research-291-fanout --recipe .agents/research.yaml` | C1 | `Touches: gateway/specs/x.md; Base: goal/12-slug` | docker no; egress enforced, python; base goal/12-slug, armed; goal #278; process none; issue context no; mcp no; round 1 | `R/issues/291` → `R/issues/291/parent` |
| pre-flight off reads the parents and not the issue | homelab-278-parents | `AGENT_PREFLIGHT=0 homelab --task issue-291 --recipe .agents/fix.yaml` | C1 | — | docker no; egress enforced, python; base master; goal #278; process none; issue context no; mcp no; round 1 | `R/issues/291/parent` |
| another repo's own claim entry | launcher-vars | `circles --recipe .agents/fix.yaml` | C1 | — | docker yes; egress monitored; base master; goal none; process none; issue context no; mcp no; round 1 | — |
| the first claim that lists the repo ⚖ | launcher-vars | `homelab --recipe .agents/fix.yaml` | C2 | — | docker no; egress enforced, python; base master; goal none; process none; issue context no; mcp no; round 1 | — |
| the MCP endpoint of the claim that lists the repo | launcher-vars | `oracle-iac --recipe .agents/fix.yaml` | C2 | — | docker no; egress monitored; base master; goal none; process none; issue context no; mcp yes; round 1 | — |
| a repo no claim lists ⚖ | launcher-vars | `nowhere --recipe .agents/fix.yaml` | C1 | — | docker no; egress monitored; base master; goal none; process none; issue context no; mcp no; round 1 | — |
| a claim read that failed | launcher-vars | `circles --recipe .agents/fix.yaml` | none | — | docker no; egress monitored; base master; goal none; process none; issue context no; mcp no; round 1 | — |

#### A claim's image volumes

Legend: as in "Which card a run writes". `C3` = one claim whose `spec.repos` is `[{name: homelab, fixer: {imageVolumes: [{name: corpus, reference: registry.teststuff.net/oracle-fleet/ert-corpus@sha256:d0e86892e2ded179be6588904a20ed0131ce89669e536f4fddcd6fe990bea3f0, mountPath: /corpus}]}}]`. `manifest` = the status with which the LAN registry, a stand-in at the address `LAUNCH_ISLAND_LAN_REGISTRY_URL` names, answers the manifest request for that reference. `volume_line?` = the card's image-volume line, by its key under `card.facts.image_volumes` in `context.schema.json`, filled for the entry. `lines?` = the run's `LINE` records (`none` = it has none). In both rows `OUTCOME` is `card` and `gh` is asked for nothing.

| description | world | argv | claims | manifest | volume_line? | lines? |
|---|---|---|---|---|---|---|
| an entry its registry serves is on the card | launcher-vars | `homelab --recipe .agents/fix.yaml` | C3 | 200 | `x-line-mounted` | none |
| an entry its registry does not serve is on the card as not mounted ⚖ | launcher-vars | `homelab --recipe .agents/fix.yaml` | C3 | 404 | `x-line-not-served` | none |

#### When a run gives no card

Legend: as in "Which card a run writes". `files` = the files at the `--parser` and `--footprint` paths (`both`; `no parser at /none`; `no predicate at /none`). `parent` = the answer of `R/issues/4300/parent` (`—` = it is not asked). `line?` = the one `LINE`, whole. In every row `OUTCOME` is `no-card` and there is no `CARD`.

| description | world | argv | claims | files | issue | parent | line? | calls? |
|---|---|---|---|---|---|---|---|---|
| an argv the parse refuses | launcher-vars | `homelab --bogus` | C1 | both | — | — | `unknown arg: --bogus` | — |
| an issue read that fails ⚖ | launcher-vars | `homelab --task issue-4300 --recipe .agents/fix.yaml` | C1 | both | the read answers 503 | — | `→ dispatch deferred — directive unreadable (GET /repos/teststuffstash/homelab/issues/4300) — the next pass retries` | `R/issues/4300` |
| a malformed machine block | launcher-vars | `homelab --task issue-4300 --recipe .agents/fix.yaml` | C1 | both | a block with the unknown key `Nope: x` | — | `PREFLIGHT REFUSED: malformed machine block on teststuffstash/homelab#4300` | `R/issues/4300` |
| a parent read that fails | launcher-vars | `homelab --task issue-4300 --recipe .agents/fix.yaml` | C1 | both | no block | 503 | `→ dispatch deferred — parent issue unreadable (GET /repos/teststuffstash/homelab/issues/4300/parent), cannot walk to the goal — the next pass retries` | `R/issues/4300` → `R/issues/4300/parent` |
| a body parser that is not there ⚖ | launcher-vars | `homelab --task issue-4300 --recipe .agents/fix.yaml` | C1 | no parser at /none | — | — | `launch-card: no card — no body parser at /none` | — |
| a footprint predicate that is not there ⚖ | launcher-vars | `homelab --task issue-4300 --recipe .agents/fix.yaml` | C1 | no predicate at /none | — | — | `launch-card: no card — no footprint predicate at /none` | — |

#### What gh's output says

Legend: every row is `homelab --task issue-4300 --recipe .agents/fix.yaml` with `C1`. `issue call` and `parent call` = what `gh` prints and its exit code: `<status>, <body>, exit <code>`, where `an issue` = the JSON object of issue 4300 with a body that has no machine block (`nothing` = it prints nothing; `—` = the call is not made). `outcome?` = the run's `OUTCOME`.

| description | world | issue call | parent call | outcome? |
|---|---|---|---|---|
| a 404 that says the issue has no parent is an answer | launcher-vars | 200, an issue, exit 0 | 404, `{"message":"No parent issue found"}`, exit 1 | card |
| a 404 that says not found is a read that fails | launcher-vars | 200, an issue, exit 0 | 404, `{"message":"Not Found"}`, exit 1 | no-card |
| an issue read whose body is not an object | launcher-vars | 200, `[]`, exit 0 | — | no-card |
| an issue read whose body is not JSON | launcher-vars | 200, `<html>`, exit 0 | — | no-card |
| an issue with no text is an answer | launcher-vars | 200, an issue whose `body` is `null`, exit 0 | 404, `{"message":"No parent issue found"}`, exit 1 | card |
| a gh that prints nothing got no answer | launcher-vars | nothing, exit 1 | — | no-card |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "LAUNCH-CARD-RUN.md"

</details>
