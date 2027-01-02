---
id: IF-SCAN-GITHUB-GRAMMAR
use-cases: [UC-1]
schema: github-grammar.schema.json
---
# The GitHub grammar — what the scan family reads and writes on issues and PRs

*Which labels, body keys and machine comments carry the loop's state, and which of them does this
island write?* GitHub is the loop's only state store: the scan holds state, never a call stack.
Today the state rides 15 labels (8 `agent/*` states + 7 class/verdict labels) and 11 body keys
for five facts — admission, class, budget, one lifecycle state, a Goal verdict
([§Interfaces are redrawn at the cut](../../../docs/spikes/context-and-autonomy.md#interfaces-are-redrawn-at-the-cut-operator-2026-10-05)).
ADR-122 (3) already rules the target: **one machine block, one parser**. The parser exists
(`agents/issue_body.py`, 13 keys); admission, the lifecycle state and the Goal verdict stay labels by ruling, and one reader gives the five facts from one read ([SCAN-GH-ONE-BLOCK](#scan-gh-one-block)). The authoritative label table is the brief's
§State machine ([agents/coordinator/README.md](../../../agents/coordinator/README.md)); labels are
provisioned by the AgentStack claim (`labels:` → IssueLabels), never ad hoc. Terms:
[glossary.md](glossary.md), [docs/glossary.md](../../../docs/glossary.md).

## Interface — the machine half

**[`github-grammar.schema.json`](github-grammar.schema.json)** holds the label vocabulary with
its writers, the machine block keys, and the marker shapes.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [SCAN-GH-LABELS](#scan-gh-labels) | `labels` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_gh_labels.py` over recorded worlds `pr-board` and `pr-handoff`; no evidence publisher for this root (comparison: the `*-graphql-drained` rows of `updater`, `major-handoff`, `reflex-breaker` and `fleet-reader-rekey`; fixture: `parks-graphql-drained` of `c4c5-infeasible`, not compared yet) · the four rows whose world is `—` (the two reflex breakers', the park's, the fleet latch's) → #3448 |
| [SCAN-GH-BODY](#scan-gh-body) | `machine_block` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_grammar.py` over recorded world `goal-checkpoint`; no evidence publisher for this root (comparison: `queued-body-tsv`, through the queued clause's entry; fixture: `body-block-malformed`, `touches-malformed`, `issue-body`, `depends-on-retired-format`, not compared yet) |
| [SCAN-GH-MARKERS](#scan-gh-markers) | `markers` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_grammar.py` over recorded world `goal-checkpoint`; no evidence publisher for this root (fixture: `blocked-on-anchor`, `c4c5-infeasible`, `state-fp`, not compared yet) · the `AGENT_INFEASIBLE:` read and the phantom audits' `agent-event` lines → #3448 |
| [SCAN-GH-ONE-BLOCK](#scan-gh-one-block) | `item_facts`, `issue_read` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_item_facts.py` over recorded world `goal-checkpoint`; no evidence publisher for this root (comparison: none — no replay family holds this requirement) |

### SCAN-GH-LABELS

The island writes exactly these labels, and no other writer may (the rest are the coordinator
session's, the worker launcher's or a human's):

| label | written by (this island) | how |
|---|---|---|
| `agent/queued` | the old scan script only (`agents/coordinator-scan.sh`) | restored on a phantom `agent/review` or `agent/in-progress` issue whenever that script runs; for a stack whose scan the island runs, that is its daily run and any scan under `SCAN_ISLAND_FALLBACK` ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)). ⚖ The row stays, with the old script as its writer, and the island's pass never writes the label ([SCAN-CLAUSE-PHANTOM](scan-decision.md#scan-clause-phantom)); the alternative, no row, leaves a writer that still runs off this list |
| `agent/in-progress`, `agent/review` | the scan; `major-handoff.sh` (`agent/in-progress`) | removed on reconcile / on handoff / on an `AGENT_INFEASIBLE:` park; `agent/review` added when an open pull request links an `agent/in-progress` issue; `agent/review` removed when an issue left in review is parked ([SCAN-CLAUSE-PHANTOM](scan-decision.md#scan-clause-phantom)) |
| `agent/blocked` | the scan | added on an `AGENT_INFEASIBLE:` park (IL-T26), and on the park of an issue left in review for 21 days ([SCAN-CLAUSE-PHANTOM](scan-decision.md#scan-clause-phantom)) |
| `agent/done` | the scan | added to a closed issue that a merged pull request links |
| `agent/error` | the scan (fleet latch), the review reflex (impossible verdict state) | added; the scan removes it in two cases only: releasing its own fleet latch, and parking an issue on an `AGENT_INFEASIBLE:` verdict |
| `agent/arbitrate` | the review reflex; the scan | added at the round cap; the scan adds it when an `unarmed-major` PR's rides are exhausted, and removes it when a ruling answers the arbitration ([SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr)) |
| `goal/post-launch` | the scan | added when a Goal's assembly pull request has merged ([SCAN-CLAUSE-GOAL](scan-decision.md#scan-clause-goal)) |
| `merge-conflict` | the updater | added on armed ∧ DIRTY, removed when no longer |
| `ci-retry` | the updater | added, then removed, to re-fire the `labeled` event of a dead `startup_failure` run ([SCAN-UPDATER-DEADRUN](updater.md#scan-updater-deadrun)) |
| `automerge` | the scan | removed from an un-armed `major` pull request (the stamp repair, [SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr)); never added |
| `major/awaiting-human` | `major-handoff.sh` ONLY | added after the evidence check |

Every write rides the REST label endpoints through `gh_label_add` / `gh_label_rm`
(`agents/machine-comment.sh:171-190`), never `gh pr|issue edit --add-label` — that is a GraphQL
mutation, and a drained installation GraphQL pool failed it while REST still served (homelab#2476,
FU-290). A relabel adds the new label before removing the old and re-reads the end state (IL-T16;
the brief's "Never leave a relabel half-applied"). A refused write is one loud line and never
becomes a different write. A picked PR that already carries the reviewer bot's APPROVED at its head is the reflex's impossible verdict state ([SCAN-REFLEX-BREAKER](review-reflex.md#scan-reflex-breaker)). The scan reads `agent-fix` for the board only, never as a dispatch
precondition (ADR-122 (2), ADR-109).

> **External:** MUST — [GitHub REST · Issues › Labels § Add labels to an issue](https://docs.github.com/en/rest/issues/labels#add-labels-to-an-issue) (page and anchor not read this session — verify during implementation) — the endpoint auto-creates a missing label grey; the island creates `merge-conflict` and `agent/arbitrate` first with their colour (`gh label create --force`) — verify during implementation.

**World:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here) (the updater's rows) and [`pr-handoff`](worlds/README.md#recorded-worlds-worldsname--here) (the handoff's row). The four rows whose world is — have no row test: the park's write (the relabel stage), the reflex breakers' writes (the review reflex, `review_reflex.py`) and the fleet latch's (the fleet strike reader, `scan/fleet/strike.py`) are tested under their own requirements, not here (🚧 WIP → #3448, the Interface table).

The updater creates `merge-conflict` idempotently before every add ([SCAN-UPDATER-CONFLICT](updater.md#scan-updater-conflict)); the major handoff adds `major/awaiting-human` with no create, after its evidence check ([SCAN-HANDOFF-GATE](major-handoff.md#scan-handoff-gate)); the review reflex and the escalation create `agent/arbitrate` before its add; every other label is added with no create. A GraphQL write is never issued: the fault of these rows is one no call of the island can meet.

#### Does a label write land while GraphQL is drained?

| description | world | PR / issue state | fault | expect? |
|---|---|---|---|---|
| conflict-dirty-graphql-drained | pr-board | an armed PR gone DIRTY, no `merge-conflict` label | every GraphQL write fails | `merge-conflict` created with its colour, then added, over REST |
| conflict-clear-graphql-drained | pr-board | a CLEAN PR still carrying `merge-conflict` | every GraphQL write fails | `merge-conflict` removed, over REST |
| handoff-graphql-drained | pr-handoff | a `major` PR wearing `agent/in-progress` whose evidence check passes: the bot's APPROVED at head carries the four headings ([SCAN-HANDOFF-GATE](major-handoff.md#scan-handoff-gate)) | every GraphQL write fails | `major/awaiting-human` added, then `agent/in-progress` removed, then the labels re-read, over REST |
| error-approved-at-head-graphql-drained | — | one bot APPROVED verdict already at the head the reflex picked | every GraphQL write fails | `agent/error` added, over REST |
| arbitrate-at-cap-graphql-drained | — | 12 review rounds recorded (the cap); `agent/arbitrate` absent from the repo's labels | every GraphQL write fails | `agent/arbitrate` created with its colour, then added, over REST |
| parks-graphql-drained | — | an issue with an `AGENT_INFEASIBLE:` verdict, wearing `agent/in-progress` and `agent/error` | every GraphQL write fails | `agent/blocked` added, then `agent/in-progress` and `agent/error` removed, then the labels re-read, over REST |
| us-case-labels-graphql-drained | — | four open items the fleet case "us" ([scan-decision.md](scan-decision.md)) latches | every GraphQL write fails | `agent/error` added to each of the four, over REST |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-GH-LABELS.md"

</details>

### SCAN-GH-BODY

Every body-grammar read in the scan goes through the one parser, `agents/issue_body.py`
(`ib_get`, `coordinator-scan.sh:100-112`): the machine block between two `---` lines at the top of
the body, flat `key: value`, the 13 ADR-122 keys case-sensitive. The scan reads `Touches:`
(footprint holds), `Base:` (the lane), `Class:` (the unit's class), `Revert:` and `Budget:`
(the latter through `goal-budget.sh`). A key absent from the block is read from its legacy
line-anchored form when the body has one, and each key read that way prints one `LEGACY-GRAMMAR <key> <ref>` line on stderr — the transition's only
progress meter; a key found in neither prints nothing. The footprint keys (`Touches`, `Base`, `Revert`) are read by `python -m scan_island.grammar body`, through the same issue read and the same parser run as [SCAN-GH-ONE-BLOCK](#scan-gh-one-block)'s reader, with its hold and unreadable lines and exits; when it prints the object it exits 0. A block the parser **refuses** (unknown key, indented or bulleted line, duplicate
key, unterminated fence: exit 2) **holds** the issue, reported once with the parser's own message. A refused block prints the one line `HELD: <owner/repo>#<n> <the parser's message>` on standard output, no object, and exits 3
(rule #6 — every caller treats exit 2 as a hold, never as "absent"). An issue is **exclusive** exactly when the parser answers no `Touches` and the body has a line that begins, after optional spaces and any run of the characters `*`, `_`, `#`, `>`, `-` and space, with `Touches` in any letter case and then an optional run of `*` or `_` before the colon (a bold, bulleted, quoted or heading form the parser cannot read); the reader then reports that line verbatim on standard error as `TOUCHES-MALFORMED <owner/repo>#<n> <the line>`. The scan never guesses a footprint. Bodies the scan *writes* (the
`post-launch:` bucket) are stamped through `issue_body.py set` and must survive their own re-read
before they are posted. A `Depends-on:` line gates nothing (retired 2026-08-07 — native
`blockedBy` edges are the only dependency reader).

**World:** [`goal-checkpoint`](worlds/README.md#recorded-worlds-worldsname--here): issue #3118, its `body` overridden per row.

#### What does the queued lane read from a body?

| description | world | machine block | other body lines | read? |
|---|---|---|---|---|
| block-authored | goal-checkpoint | `Touches: a.md`, `Base: goal/x` | — | `Touches` = `a.md`, `Base` = `goal/x`, `exclusive` false; standard error empty; exit 0 |
| legacy-line | goal-checkpoint | none | `Touches: a.md` at the start of a line | `Touches` = `a.md`, `exclusive` false; one line `LEGACY-GRAMMAR Touches <ref>`; exit 0 |
| block-malformed | goal-checkpoint | `Touches: a.md`, `Foo: 1` (an unknown key) | — | held: one line starting `HELD: <ref> `, no object; exit 3 |
| body-block-malformed | goal-checkpoint | `Touches: a.md` twice (a duplicate key) | — | held: one line starting `HELD: <ref> `, no object; exit 3 |
| touches-malformed | goal-checkpoint | none | `**Touches:** a.md` | `Touches` = null, `exclusive` true; one line `TOUCHES-MALFORMED <ref> **Touches:** a.md`; exit 0 |
| depends-on-retired-format | goal-checkpoint | `Touches: a.md` | `Depends-on: #5` | `Touches` = `a.md`, `exclusive` false; standard error empty; exit 0 |

`<ref>` is `teststuffstash/homelab#3118`; in `read?` an unnamed key of `Touches`, `Base`, `Revert` is null; `—` in `other body lines` means that the body has no other line that starts with a key; `none` in `machine block` means that the body has no block.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-GH-BODY.md"

</details>

### SCAN-GH-MARKERS

The machine comments the island writes or reads; each is anchored at the first characters of a
line, never matched as a substring, so a quote of one is inert — but for the read of an `agent-event`, which is anchored at the first characters of its comment's body (the paragraph on the `agent-event` reader, below):

- writes: `🤖 \`state-fp:<clause>:<hash>\`` on the PR at dispatch ([SCAN-CLAUSE-DEBOUNCE](scan-decision.md#scan-clause-debounce)), deleted again by the launch entry when the unit's launch did not start ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic));
  `<!-- agent-event kind=<k> ts=<iso> -->` lines appended to the item's single
  `<!-- agent-summary -->` comment (`mc_event`, `machine-comment.sh:86` — `arbitrate`,
  `noop-rerun`, `repair`, the phantom audits); `AGENT_ERROR:` on a reflex breaker trip;
- reads: `blocked-on: <human|issue=R|pr=R>` on the newest ruling, `R` a number or `<owner>/<repo>#<number>` (brief §Blocked-on marker);
  `AGENT_INFEASIBLE: <path>` (park), `AGENT_STRIKE` with an `error_class` (the fleet reader),
  `ci-cause:` (the ci-red ruling's cause line).

⚖ ADR-103 (2) rules machine residue out of timelines; the comment markers are the residue — the
redrawn contract is one typed event per ride outcome ([§Interfaces](../../../docs/spikes/context-and-autonomy.md#interfaces-are-redrawn-at-the-cut-operator-2026-10-05)
"Observability"), unverified — expected to replace `agent-event` and `ci-cause:` first.

The reader (`python -m scan_island.grammar markers <owner/repo> <item>`, one REST read of the item's comments, no GraphQL call, nothing written) returns the marker of the newest comment that carries one — the last `blocked-on: ` line of that comment; a value outside `human`, `issue=<i>` and `pr=<p>` reads as no marker. `<i>` and `<p>` are a number, which names an issue or a pull request of the item's own repository, or `<owner>/<repo>#<number>`, which names one of the repository `<owner>/<repo>`; `<owner>` and `<repo>` are of letters, digits, `.`, `_` and `-`. The reader returns the value as the comment carries it. ⚖ The other repository is spelled `<owner>/<repo>#<number>`: GitHub's own reference, which a comment shows as a link, and the form this island prints for a blocker in another repository (`waiting=…,teststuffstash/agent-runtime#3886`, [SCAN-CLAUSE-QUEUED](scan-decision.md#scan-clause-queued)). The alternatives: `<repo>#<number>` with the owner left out, which a reader takes for a repository of any owner; a URL, which spells an issue and a pull request two ways beside the `issue=` and `pr=` that already say which. Whether an item is held on it is the clauses' rule (`changes-requested`, `merge-conflict`, `unarmed-major`, `arbitrate`, `ci-red` hold while it is unresolved). ⚖ The alternative is a reader that answers "held"; it lost because the page gives the hold to the clauses, not to the read.

The reader returns every `state-fp` marker of the item as `{clause, hash}`, oldest comment first; a marker counts at the first characters of a line.

The `agent-event` reader is a function of the marker grammar (`grammar.events`), called by the no-op-round check and the `unarmed-major` entry of [SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr), by the `c4c5-redispatch` entry of [SCAN-CLAUSE-PHANTOM](scan-decision.md#scan-clause-phantom), and by no entry of this page: of a comment whose body starts with `<!-- agent-summary -->` it returns every text `<!-- agent-event kind=<k> ts=<ts> -->` as `(kind, ts)`, in the body's order — `<k>` of lower-case letters and `-`, `<ts>` the characters up to the next space — and of any other body none. ⚖ An event counts wherever it stands in such a body, not only at the first characters of a line: the old member's writer puts the event at the end of its line (`machine-comment.sh:90`), and the anchor is the first characters of the comment's body, so a quote of a summary comment inside another comment is inert. The alternative anchors the event at the first characters of a line, as every other marker of this page is, and reads no event the old member wrote. No row: the rows of the no-op-round check and of the `unarmed-major` entry hold the events ([SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr), `#### Does a no-op round hold a changes-requested unit?` and `#### What does the unarmed-major entry print for a pull request?`).

**World:** [`goal-checkpoint`](worlds/README.md#recorded-worlds-worldsname--here): the comment lists of #3118 and #3270, one comment's `body` overridden per row.

#### Where does a `blocked-on:` marker count?

Legend: every row runs `python -m scan_island.grammar markers teststuffstash/homelab 3118` on the recorded world `goal-checkpoint`, whose comments read of #3118 holds six comments, none with a line starting `blocked-on: `. `the newest comment's body` is the body the row puts in place of the newest comment's: where the cell quotes a line, a body that has that line where the cell says and no other line starting `blocked-on: `; `no such line` is a body with no line starting `blocked-on: `, and where the cell names the comment before it, that comment's body is put in place too, with the quoted first line. The other comments are as recorded. `fault`: `—` means that no read fails. `marker?` is the marker the reader returns; `none` means that it returns none.

| description | world | item | the newest comment's body | fault | marker? |
|---|---|---|---|---|---|
| line1 | goal-checkpoint | #3118 | first line `blocked-on: human` | — | `human` |
| mid | goal-checkpoint | #3118 | third line `blocked-on: issue=7`, at the start of the line | — | `issue=7` |
| absent | goal-checkpoint | #3118 | no such line | — | none |
| quoted | goal-checkpoint | #3118 | a line `> blocked-on: human` | — | none |
| marker-read-graphql-drained | goal-checkpoint | #3118 | first line `blocked-on: human` | every `gh api graphql` call would fail (the fake refuses any call the world does not hold) | `human` |
| mid-line-mention-inert ⚖ | goal-checkpoint | #3118 | one line `the ruling said blocked-on: human yesterday` | — | none |
| older-marker-under-newer-comment ⚖ | goal-checkpoint | #3118 | no such line; the comment before it has first line `blocked-on: human` | — | `human` |
| other-repository-issue ⚖ | goal-checkpoint | #3118 | first line `blocked-on: issue=teststuffstash/agent-runtime#181` | — | `issue=teststuffstash/agent-runtime#181` |
| other-repository-pr | goal-checkpoint | #3118 | first line `blocked-on: pr=teststuffstash/agent-runtime#215` | — | `pr=teststuffstash/agent-runtime#215` |
| repository-without-owner ⚖ | goal-checkpoint | #3118 | first line `blocked-on: issue=agent-runtime#181` | — | none |
| url-is-no-marker ⚖ | goal-checkpoint | #3118 | first line `blocked-on: issue=https://github.com/teststuffstash/agent-runtime/issues/181` | — | none |

(was `absent-graphql-drained`)

`other-repository-issue ⚖`, `repository-without-owner ⚖` and `url-is-no-marker ⚖` are the spelling pin of the reader's paragraph: under the alternative `<repo>#<number>` the row `repository-without-owner` returns a marker; under the URL alternative the row `url-is-no-marker` does and the row `other-repository-issue` does not.

`older-marker-under-newer-comment ⚖`: the alternative is "only the newest comment counts"; the reader's choice follows the old read (`agents/coordinator-scan.sh:1012`, the newest comment that has a marker).

#### Which state fingerprints does an item carry?

Legend: every row runs `python -m scan_island.grammar markers teststuffstash/homelab <item>` on the recorded world `goal-checkpoint`; `comments` is the item's comments read. #3270's, `as recorded (19 comments)`, holds fourteen lines that start with a `state-fp` marker, from the oldest comment on: `goal-checkpoint-b:45e577830cbe`, `merge-conflict:fd566df9f9b0`, `goal-checkpoint-b:3803f56c0ded`, `goal-checkpoint-b:51c2e0ea21c0`, `goal-checkpoint-b:b948a3e70f72`, `assembly-cr:00edca49844d`, `goal-checkpoint-b:612c262c68e3`, `assembly-cr:2069473efa2a`, `goal-checkpoint-b:ed034089be18`, `goal-checkpoint-b:cc76b3ccbc2a`, `assembly-cr:c650201f4f13`, `goal-checkpoint-b:6454b603a894`, `goal-checkpoint-b:df984798cebc`, `goal-checkpoint-b:e17e4ce98551` — and no other `state-fp` marker. #3118's, as recorded, is six comments, none of which holds a `state-fp` marker; a row overrides the body of one of them to the line it quotes. `fingerprints?`: `none` means that the reader returns an empty list.

| description | world | item | comments | fingerprints? |
|---|---|---|---|---|
| recorded-assembly-pr | goal-checkpoint | #3270 | as recorded (19 comments) | 14, oldest first: `goal-checkpoint-b:45e577830cbe`, `merge-conflict:fd566df9f9b0`, `goal-checkpoint-b:3803f56c0ded`, `goal-checkpoint-b:51c2e0ea21c0`, `goal-checkpoint-b:b948a3e70f72`, `assembly-cr:00edca49844d`, `goal-checkpoint-b:612c262c68e3`, `assembly-cr:2069473efa2a`, `goal-checkpoint-b:ed034089be18`, `goal-checkpoint-b:cc76b3ccbc2a`, `assembly-cr:c650201f4f13`, `goal-checkpoint-b:6454b603a894`, `goal-checkpoint-b:df984798cebc`, `goal-checkpoint-b:e17e4ce98551` |
| quoted-fingerprint-inert ⚖ | goal-checkpoint | #3118 | as recorded, one comment's body overridden to the line ``> 🤖 `state-fp:assembly-cr:00edca49844d` `` | none |

`clause:hash` in the row is notation for the `{clause, hash}` object.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-GH-MARKERS.md"

</details>

### SCAN-GH-ONE-BLOCK

The five facts of an issue — admission, class, budget, the lifecycle state, a Goal verdict — are read once, by one reader, from one read of the issue (`gh api repos/<owner/repo>/issues/<n>`): `python -m scan_island.item_facts <owner/repo> <n>` prints them on standard output as one JSON line, the schema's `item_facts`, with its keys in the order `admission`, `class`, `budget`, `state`, `verdict`, and exits 0. It writes nothing. Where each fact lives:

| fact | lives in | printed as |
|---|---|---|
| admission | the label `agent/queued` | `"queued"` when the issue carries it, else `"inert"` |
| class | the machine block's `Class:` | the parser's answer for `Class`, verbatim; `null` when it answers none |
| budget | the machine block's `Budget:`; while the legacy read is served ([SCAN-GH-BODY](#scan-gh-body)), a `Budget:` line outside a block | the parser's answer for `Budget`, verbatim, a string; `null` when it answers none |
| lifecycle state | the labels `agent/in-progress`, `agent/review`, `agent/blocked`, `agent/done`, `agent/error`, `agent/arbitrate` | the list of those the issue carries, without the `agent/` prefix, in this order; `[]` when it carries none |
| Goal verdict | the labels `goal/validated`, `goal/reverted`, `goal/abandoned` | the list of those the issue carries, without the `goal/` prefix, in this order; `[]` when it carries none |

Every other label (`task/*`, `agent-fix`, `goal/post-launch`, …) is not read here.

⚖ Admission and the lifecycle state stay labels; the machine block does not carry them (ruled by the island drive, 2026-11-30, #3461). [Aging](glossary.md#aging) counts from the newest `agent/queued` label event ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)), and a key in the body has no event of its own. Every state write is one REST label call, added before the old one is removed ([SCAN-GH-LABELS](#scan-gh-labels)); a state in the body is a rewrite of the whole body by each of its writers, and one rewrite replaces another's. Plan step P3 gives the labels one vocabulary file and the body grammars one library. The alternative is `Admission:` and `State:` keys in the block. ⚖ The Goal verdict stays the label its verdict authority applies; the alternative is a `Verdict:` key, which a human would have to write through the body's writer.

The block is read through the one parser, `agents/issue_body.py json` with the body on its standard input; the island has no parser of its own. ⚖ The reader prints what the parser answers and judges nothing: a `Budget:` line the parser reads in its legacy form is printed as the budget, and the parser's `LEGACY-GRAMMAR <key> <ref>` line passes through to the reader's standard error (`<ref>` is `<owner/repo>#<n>`); the alternative, the block only, would make this reader disagree with every other reader of the same body while the legacy read is served. `Class` has no legacy form. ⚖ The reader runs the file named by the environment variable `SCAN_ISSUE_BODY` when it is set, else `agents/issue_body.py` under the checkout's root (the directory that holds `islands/`), and runs it with the interpreter the reader itself runs under; the alternative is a copy of the parser inside the island, a second parser. A parser the reader cannot run (the file is absent, or it exits with a status other than 0 or 2) makes the issue unreadable, exit 4. A block the parser refuses (its exit 2: an unknown key such as `State:`, a duplicate key, an unterminated fence) **holds**: the reader prints the one line `HELD: <owner/repo>#<n> <the parser's message>` on standard output, prints no facts line and exits 3. An issue read that fails, answers a body that is not JSON, or lacks a field the schema's `issue_read` requires is **unreadable** ⚖ (the alternative reads an absent field as empty): the reader prints the one line `UNREADABLE: <owner/repo>#<n> <what failed>` on standard output, no facts line, and exits 4; no default is substituted. A `body` that is null is a body with no block.

⚖ An issue that carries two or more state labels, or two or more verdict labels, has them all printed; which one a clause acts on is that clause's ([SCAN-HOLD-TRANSIENT](scan-decision.md#scan-hold-transient) has a row on `agent/in-progress` with `agent/error`). The alternative prints one state by a precedence this page would have to invent. ⚖ The class is the block's `Class:`, never the `task/*` label that mirrors it; a value is printed as written, since the parser checks a block's structure and not its values.

Still open on this page: the legacy line-anchored reads are served ([SCAN-GH-BODY](#scan-gh-body)); the PR side (`merge-conflict`, `major`, `automerge`, `deps-review`) is labels only. `grep -l 'Touches:'` over `agents/ scripts/ .agents/` returning the library and the authoring writer only is P3's settle number.

**World:** [`goal-checkpoint`](worlds/README.md#recorded-worlds-worldsname--here). The issue is the recorded Goal #3118: it carries the labels `task/goal` and `goal/post-launch`, and its machine block has `Class: goal` and `Budget: 10`. A row's `labels added` cell adds those labels to the recorded ones; its `body` cell says what the body is when it is not the recorded one; its `fault` cell is what the issue read answers when it is not the recording.

#### What does the reader print for an issue?

| description | world | labels added | body | fault | admission? | class? | budget? | state? | verdict? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|
| recorded-goal-inert | goal-checkpoint | — | — | — | `"inert"` | `"goal"` | `"10"` | `[]` | `[]` | 0 |
| queued-label-admits | goal-checkpoint | `agent/queued` | — | — | `"queued"` | `"goal"` | `"10"` | `[]` | `[]` | 0 |
| two-state-labels-both-printed ⚖ | goal-checkpoint | `agent/error`, `agent/in-progress` | — | — | `"inert"` | `"goal"` | `"10"` | `["in-progress", "error"]` | `[]` | 0 |
| verdict-label | goal-checkpoint | `goal/validated` | — | — | `"inert"` | `"goal"` | `"10"` | `[]` | `["validated"]` | 0 |
| no-block | goal-checkpoint | `agent/queued` | the one line `no machine block here` | — | `"queued"` | `null` | `null` | `[]` | `[]` | 0 |
| legacy-budget-line ⚖ | goal-checkpoint | — | the two lines `no machine block here` and `Budget: 30` | — | `"inert"` | `null` | `"30"` | `[]` | `[]` | 0 |
| state-key-in-block-holds ⚖ | goal-checkpoint | — | the recorded body with the line `State: review` added inside its block | — | — | — | — | — | — | 3 |
| issue-read-fails | goal-checkpoint | — | — | the issue read fails | — | — | — | — | — | 4 |

In an input column `—` is the recording unchanged. In an expected facts column `—` means no facts line is printed: with exit 3 the one line on standard output starts `HELD: teststuffstash/homelab#3118 `, with exit 4 it starts `UNREADABLE: teststuffstash/homelab#3118 `.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-GH-ONE-BLOCK.md"

</details>
