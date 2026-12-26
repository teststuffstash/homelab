# Spike — island intake: the gateway admits its own ordinary work

_Opened 2026-10-27 (operator ask: an overnight, unattended spike — "the main problem to solve is
adding the `agent/queued` label … right now I am the blocker in queueing issues"). Status:
**a brief + a selector built and run twice against the live pile (dry-run, then apply); no
decision taken here** — the wiring was RULED and BUILT 2026-10-28 (its own CronWorkflow, dig
source first — §Open questions 1, #3004) and the issue pile joined it 2026-11-11 (§Run 3, ADR-163);
a review before queueing and the escape read joined the brief 2026-11-14 (§Run 4);
the remaining rulings in §Open questions are the operator's; tracked by FU-320. Relates: [`context-and-autonomy.md`](context-and-autonomy.md) §The plan **P6**
(machine admission for `agent-fix` filings — "safe once the lens is the gate") and §C7 (islands),
ADR-139 (the island), ADR-155/156 (the specs reviewer — the lens that makes P6 safe here),
ADR-122 (one parser, dispositions), ROADMAP §"Intake is the open front end", FU-270 (the island's
pointer), the coordinator's `goal-decompose` clause (the ancestor:
[`agents/coordinator/README.md`](../../agents/coordinator/README.md))._

## The question

Can a sitting with ONLY the island's context — `gateway/` + the authoring grammar, no corpus —
read the island's unshaped inputs (inert issues, tracker text, meta-state bullets) and leave each
in a state the loop already understands: queued with the spec written into the issue, a Goal
tree whose verdict stays the human's (the question as first posed said "whose assembly keeps the
codeowner read" — on `gateway/**` no such read exists, Open questions 2), a `blocked-on: human` marker naming the one fact
it lacks, or a close with evidence — well enough that the operator reads PRs instead of the pile?

## What was built

- **The brief** — [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md): seven outcomes (`queue`, `goal`,
  `seat`, `fold`, `close`, `standing`, `file`), a five-step procedure (still real? → already
  owned? → needs a human fact? → how big? → worth a ride now?), a queue-ready body shape that
  carries the KEY ROWS (pinned rule 2: "an issue carries a handful of key rows … the implementing
  agent adds boundary rows"), the bot-authored Goal's pins (budget ceiling, `agent/queued` on the
  children only — never on the Goal, so breaker #1 stays the human's; the Goal's verdict is the
  human point, and an assembly has a codeowner read only where its paths are owned), the hard limits (no code, no PRs, never close a human-filed issue — by age
  for the operator's own since ADR-163, §Run 3 — ≤ 3
  queued per sitting, one `intake:` comment per ruling), and the island facts.
- **The selector** — [`islands/intake/scripts/intake-select.sh`](../../islands/intake/scripts/intake-select.sh):
  the deterministic half, in the scan's own shape. Island membership (title, else every `Touches`
  entry under `gateway/**` through the one parser), no `agent/*` label, not a Goal or container,
  no standing `intake:` ruling. Fires at ≥ 3 unruled issues or the oldest ≥ 24 h; exit 2 when a
  read failed (an empty answer is not a verdict).
- **The marker** — a comment whose first line is `intake: <outcome> — <reason>`; a `seat` adds
  the existing `blocked-on: human` line (README §Blocked-on marker), so the scan's suppression
  predicate and the board's ⏸ SOLVE line already read it. No new label, no new grammar.

What it reuses unchanged: `issue_body.py` (the machine block), `classify_touches` (the write
tier), `goal-lint`, `epic_dispositions.py`, the consumer card, the `task/*` labels, the specs
reviewer as the gate on every row the worker lands.

## Run 1 — dry-run (2026-10-27, opus subagent, 153k tokens, 42 tool calls, 6.5 min)

Inputs: the selector's five (`#2782`, `#2768`, `#2753`, `#2684`, `#2650` — 159–263 h unruled)
plus FU-271's text. Wrote nothing. Rulings:

| input | ruling | the one-line reason |
|---|---|---|
| #2782 (janitor-filed) | queue | the GW-MODEL-TIERS index row flags `→ work #2718`, closed 10-20 with items 2 + 5 open; one index-row edit |
| #2753 (janitor-filed) | queue | PR #2710 closed #2685 and left its own flag + gap row on GW-SESSIONS-AUTH; the closure is already proven by two existing rows |
| #2768 (operator-filed) | seat | needs the ruling FU-270 lists as operator-only (what a rail-served-but-unlisted id is) |
| #2684 (operator-filed) | standing | the gap row is honest and its trigger (an SA that must not ride in a listed bind namespace) is not shown |
| #2650 (operator-filed) | seat | two done-whens, one is a maintenance window; the body says the seat sequences it |
| FU-271 (text) | standing, not filed | a measurement then a store decision, after FU-270; the spec already renders it as a gap |

What the sitting caught that the pile did not say: **both janitor bodies claimed
`gateway/specs/**` is a codeowner path; `classify_touches` says `machine-merge`** — the island's
specs are worker-writable (three worker PRs with spec rows merged that week: #2862, #2883,
#2961). The bodies it drafted name the exact flag text to delete (grep count 1 against the live
page), the rows that already evidence the closure, the ⚖ alternative, and "verify during
implementation" where it could not read (`spec_gate.py`'s pointer grammar).

Its "Facts I lacked" list became four brief amendments before run 2: a text input ruled
`standing`/`close` is report-only (no `file`); `seat` on an item whose body keeps it out of the
loop writes the comment only, no labels; a `⚑ gap` flag whose work issue closed has two honest
fixes (file the successor, or re-point at the residue comment ⚖); the pinned RULES.md is in the
read set.

## Run 2 — apply (2026-10-27 ~21:20Z, opus subagent, 152k tokens, 41 tool calls, 6.5 min)

Same inputs, the amended brief, writes granted; run 1's output handed over as a draft to
re-verify, not to replay. Every claim re-checked live (the flag lines, the merged PRs, the
deployed `policy.json` callers, `classify_touches` with a positive control). Written:

| input | ruling | written |
|---|---|---|
| #2782 | queue | body rewritten; `agent-fix` + `task/fix` + `agent/queued`; the flag re-pointed at a filed successor |
| ↳ **#2977** | file → standing | the successor work issue for #2718's three standing shortfalls (parseable block, done-when per shortfall, the trigger to pick one up); `intake: standing`, no labels |
| #2753 | queue | body rewritten (the world column restored; a stale fixture-SA spelling in the world prose found and parked ⚖ out of scope); same labels |
| #2768 | seat | `agent-fix` + `agent/blocked`; `blocked-on: human` naming the ruling |
| #2650 | seat, comment only | no labels — the body keeps it out of the loop (the amended rule) |
| #2684 | standing | comment only |
| FU-271 | standing, report-only | nothing |

End state: the selector went from `fire: 5` to `hold: 0`; the seat rang the platform doorbell
after the run. Run 2 graded run 1: same ruling on all six, two bodies changed (the #2782 flag
form — the draft had named the closed issue, which neither honest fix allows; #2753's table had
dropped the page's `world` column). Facts it lacked: whether `spec_gate.py` reads the `→ work`
pointer (marked "verify during implementation" — the worker's); whether a listed bind namespace
holds an SA that must not ride (#2684's own trigger, `kubectl` forbidden by the brief); which
`Origin` a filed successor takes (now ruled in the brief: the input being ruled); rule 10's flag
grammar for a requirement-level gap tracked by an FU id (`health.md`'s HA row — pinned-text
territory, §Open questions 4).

## Run 3 — 2026-11-11: the pile nobody re-read

Measured by the seat on the live pile before a fresh sitting. 26 issues carried an intake ruling;
9 of them sat open with `agent/blocked` and had never been read again, because the selector skips
anything labelled or ruled. Of 4 rulings a fresh read changed, 3 were re-reads of earlier
`seat`/blocked rulings whose blocking fact had moved: #3108 had been blocked 10 days on a blocker
that was one ride's own, and #2650 waited on a done-when that had already happened. 18 of 28
gateway issues were under the operator's login, nearly all written by jail sessions, so the "never
close a human-filed issue" limit left most of the pile only `seat` to end in. The dig source's text
match also put two findings that are not the gateway's into its sitting (homelab#3162, kata node
memory; homelab#3166, a retro report): both cite `argocd/resources/pushgateway/…`, which contains
`gateway/`.

What changed: the age-aware ownership rule (ADR-163), the `reread:` input with procedure step R
and the `requeue` outcome, a wider live read set (in the [brief](../../islands/intake/rules/intake.md)); the
selector's `--source pile` and a dig match on the island's alerts and evidence paths; the cron
running both sources in one sitting (§Open questions 1).

**The sittings (2026-11-11, two seat-run Fable subagents on the amended brief, apply; ~200k tokens,
~9 min + ~2 min).** Ten inputs — nine issues (three unruled, four waits, two standing) and one operator
text — then #2650 again in a second sitting with a seat-supplied fact:

| input | ruling | what decided it |
|---|---|---|
| #3108 (reread, blocked 10 d) | requeue | the ride record: work built, branch salvaged; the sibling ride #3119 passed the same gate 25 min later — the blocker was that ride's own |
| #3180 (bot-filed) | queue | both gap rows live; every path `machine-merge` |
| #3191 (operator login, 5 d) | queue, body extended | the deployed catalog carries `:free` candidates today; the body's claim about the fixtures was partly wrong and was corrected beside the original |
| text (operator: "the seat re-cuts the snapshot today; the missing schedule stays open") | fold → #3231, nothing filed | the same change as #3231's residue |
| #3231 (reread) | seat, rewritten | the one-off re-cut was the seat's; the residue is the missing schedule, whose runner and identity are a human fact |
| #3145 (operator login) | seat | no recorded `/models` answer, no candidate rule |
| #2650 (reread) | unchanged, then split | the first sitting did not connect the 10-22 live canary to done-when (b); told to verify it on the page, the second filed the codex half as #3258 (queue) and narrowed #2650 to goose/opencode |
| #2768, #2684, #2977 (rereads) | unchanged, no write | the ruling still pending; neither standing trigger fired |

Graded against the seat's own dry-run over the same nine issues (read-only, before the sitting):
the same ruling on five (#3108, #3180, #2768, #2684, #2977). On three the sitting ruled otherwise
and held up: #3191 (`queue`, where the dry-run said `standing` — the sitting read the deployed
catalog and found the `:free` candidates the dry-run had not looked for), #3231 and #3145 (`seat`,
where the dry-run would have queued a rewrite — each names a human fact the dry-run had assumed
away). One was the sitting's miss: #2650, the class "a done-when that already happened is
recorded on the page under another name". All four queued issues closed by merge the same evening (#3260, #3261, #3263, #3264).

**What the rides showed that the sittings could not:** three of the four finished their work and
could not open a PR — the worker's `pr-open` gate selects a docker leg
(`gateway-specs-site-e2e`) and a chart-fetch leg (`component-check`) that no worker pod can run.
The seat opened those PRs by hand; the proposed class fix, homelab#3262 (a gate whose environment
is absent is a loud skip), closed unmerged — rides and CI run the same gates
([`deploy-pin-without-git-commits.md`](deploy-pin-without-git-commits.md)); the chart-fetch half closed
as #3088 (2026-11-22).

**The cron, in-cluster (dry-run, 22:40Z):** the gateway served the sitting `claude/fable` (the
admission's `prefer: strongest`, homelab#3266/#3271, over a heavy list that reads `[opus, fable]`
after the 11-11 re-cut); the pile source fired with one member and one re-read (#2768,
unchanged); the receipt carried both.

**Facts the sittings lacked** (the read-set evidence): the identity that may run a scheduled
re-cut; the ServiceAccounts in the listed bind namespaces (#2684's trigger); whether worker-pod
egress blocks npm (#2650); `GET /sessions?task=` answers a non-judge caller only its own
sessions, so the ride record is the read that works; §Island facts' pinned-process version had
drifted from `gateway/specs/README.md`.

## Run 4 — 2026-11-14: the review trial

**Question:** would a review of the bodies intake writes, before they are queued, have caught what
the worker PRs' reviewers later found? **Truth:** six gateway worker PRs built from intake bodies
(#3260, #3264, #3324, #3327, #3336, #3337) plus a held-out stack Goal (private repo, not
committed here); each blocking review finding classed A–E by the brief that is now
[`islands/intake/rules/intake-escape.md`](../../islands/intake/rules/intake-escape.md). **Method:** each Goal or single was
frozen as a case (bodies, human comments, edges, base sha); two lenses ran on each, as fresh
sessions with no view of the PRs — a unit review (cross-issue, against the base) and the pinned
specs reviewer's `rows.md` mapped onto the issue body with its masked first pass. Two brief
iterations (v0, v1) and one cross-model run, each finding scored against what merged
(real-fixed / real-landed / moot / refuted / open). Fixtures:
[`island-intake-fixtures/`](island-intake-fixtures/) — `cases/<case>/` (the gateway cases),
`truth/pr-*.md`, `score-v1/*.md`.

**Numbers.**
- 14 of 31 gateway PR findings were intake escapes (A/B/C); 12 of 13 change-request rounds came
  from the specs reviewer. Intake is clean where it COPIES rows and defective where it AUTHORS
  tables.
- v1: the rows lens blocked on 10 of 26 known defects (7 of 12 on the untuned holdout); the unit
  lens found 13 real blockers with 1 wrong, mostly cross-issue defects the rows lens cannot see.
  The two lenses agree at blocking posture on 3 of 50 distinct findings — complements, not
  duplicates. Wrong-block share of decided findings 31% (v0) → 24% (v1); the controls (#3011,
  #2782, #2753 — zero review rounds) drew changes on 0/3 (unit) and 1/3 (rows).
- Agreement is not a gate: the same brief run twice agrees on about half its findings; findings
  both runs raise are 80% precise against 61% for one run, but a "≥ 2 runs" gate halves recall on
  the truth set (6/26 against 14/26). Hence one review, one repair, no loop.
- A second vendor added no real defect the strong model missed (#3118: posture only; holdout:
  3/12 against 5/12).
- Hand-tuned rule lists lost to a 36-line brief; the final lenses are that brief and `rows.md`
  unchanged plus an input mapping.

**Decided (operator, 2026-11-14).** Review live, platform first:
[`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md) §Review and repair — two lenses once each
([unit](../../islands/intake/rules/intake-review-unit.md), [rows](../../islands/intake/rules/intake-review-rows.md)), one
author repair pass answering every finding by id, queue regardless, unresolved findings and
advisories posted for the worker (the trial's one landed defect was an advisory nobody carried:
#3180's `health.md:8`). One strong model, no agreement gate. Each island runs its own ESCAPE READ
(step E): the PRs of issues it queued that drew changes, one record per finding, a class seen
twice filed against the brief or the facts file; the frozen cases are the regression set. Two
authoring rules the trial earned joined §A queue-ready body (quote before you author; an
exception names the universal it breaks — #3302's allowlist contradicted a sibling's universal).

**Open.**
- Not catchable at intake: on a goal-branch PR `Fixes #N` does not link, so the PR specs reviewer
  never gets the issue's rows (5 of 5 PRs); old spec debt a shared-file edit pulls in; late
  findings (FU-291).
- The lenses' first live runs are unscored: the escape read is how they get scored.
- Whether a lens brief should change on its own escape records, or only by a seat-run re-score on
  the fixtures, is unruled.

## Reading

- **The lens-is-the-gate premise held for the ordinary class.** Two queue rulings, both one-line
  spec edits with the key rows written, both on bot-filed issues; the worker's recipe already
  knows the ratchet; the specs reviewer gates the rows. Nothing in that path needs the operator.
- **The `seat` class is where the operator's minutes go, and it is now ONE line each** — the fact
  needed, not a pile to re-read: a ruling (#2768), a done-when pick + a window (#2650).
- **`standing` is the outcome the pile lacked.** Without it, every honest gap row re-surfaces as
  an unlabelled issue forever; with it, the selector skips it and the gap stays rendered in the
  spec (rule 10), which is where it belongs.
- **No Goal was needed by this pile** — the `goal` path (branch, children, dispositions,
  `goal-lint`, children queued, Goal unqueued) is written but unexercised. It is the path the
  operator asked for ("a goal with a branch where the same codeowners validation happens"); it
  needs a Goal-sized input to prove it.

## Open questions (the operator's)

1. **Wiring — RULED 2026-10-28 (operator): its own CronWorkflow, the dig as the first source.**
   Not a scan clause: scan units are item-shaped (`clause|repo|issue-N` — lanes, WIP, dispatch
   markers all key on an item) and the scan pod holds no bucket READER key, while an intake
   sitting is a batch over a pile. `agents/coordinator/island-intake-argo.yaml` runs daily at
   05:00Z (after the 03:30Z [deep dig](../agents/roles.md)): `intake-select.sh --source dig` →
   one sitting (goal-decompose class) on `islands/intake/rules/intake.md` → a `receipt.json` per run (the
   ledger of ruled inputs) → one `/coordinate` ring when it queued. Spend is a budget knob
   (`INTAKE_DAILY_MAX`, the responder's cap shape), not code. Why the dig first: its
   `cause-found` findings reached a worker only through the seat (the 10-25 Go-catalog cause was
   dispatched ~45 h later as #2933); intake folds same-cause findings before filing, so the dig
   needs no issue author. The gateway's own dedup store is a later concern (operator, same
   ruling). **The issue pile is the second source (operator, 2026-11-11):** after the dig
   selection the same workflow runs `intake-select.sh --source pile` — the island's unruled issues
   plus its waits (`agent/blocked`, or a latest `intake: seat`, ≥ 3 days old, re-read at most once
   in 7 days — the receipt is that ledger too) — and ONE sitting rules both input sets, one receipt.
   A dig finding is the island's when one of its alerts is defined in the island's alert-rule file,
   or, for an alert no island's rules define, when its evidence cites a path under the island's
   `Touches` prefixes; prose that mentions the island no longer selects. Other islands' piles stay
   seat-run (question 5).
2. **Budget ceiling for a bot-authored Goal — RULED 2026-11-12 (operator): 30**
   (`INTAKE_GOAL_BUDGET_USD`; "whatever, we don't have proper counting yet anyway"). Both
   Goal-shaped dry-runs of that day stopped on the old 10 because no read prices a ride; an
   unpriced Goal now takes the ceiling. P6 said "Goals stay human" — the human point is the
   Goal's verdict: **gateway assemblies stay machine-merged (operator, same day: "let it be
   autonomous")** after #3270 merged on two bot approvals (`gateway/**` has no codeowner; the
   brief had claimed an assembly read that never existed there). The one read the operator keeps
   on the island: a change adding an upstream read on a subscription credential or letting an
   account-bound value into a committed file.
   **An operator text that answers a parked question is the ruling, lean or not (operator,
   same day):** #3231 came back `seat` after three operator statements because "leaning towards
   runtime" was read as too weak to reverse recorded rulings.
   **A recorded ruling is not a pending one (same day):** #3145 sat `seat` twice asking for a
   ruling to "replace" the codex candidate rule, which GW-MODEL-TIERS already records and which
   was executable given a catalog view and an entry canary — the sitting filed both (#3296,
   #3310) once told so. **The loop may launch an entry canary itself, one ride per rail per
   refresh (operator, same day: "2. yes")** — before it, #3310 could build the codex gate but a
   new id still needed a jail-launched ride in an operator window.
3. **Human-filed issues — RULED 2026-11-11 (ADR-163):** intake may close, fold and rewrite
   issues under the operator's login, weighted by age; any other human's issue stays `seat`. The
   rule is the brief's (§Hard limits).
   **A wait may hide a parity gap — RULED 2026-11-12 (operator):** a `seat` on #3145 (the codex
   catalog leg) parked the whole item on a candidate ruling, although half of what it lacked —
   the account's model list — is a read the gateway already serves for two other rails
   (`/catalog/opencode`, `/catalog/openrouter`). The sitting now checks parity across the island's
   sibling sets before `seat` and files the facility siblings already have; it fills gaps the
   contract implies and never invents a feature or carries the pending ruling. The rule is the
   brief's (§The procedure, step 3).
4. **The `⚑ gap` flag grammar for a closed work issue** (run 1's finding): rule 10 names a work
   issue; the island already uses `⚑ gap (date, homelab#N)` for residue. One form or the other
   belongs in the pinned text (allure-behavior-snippets), not here.
5. **Other islands.** The brief's rules are island-agnostic; §Island facts now names a per-island
   facts file (`docs/intake/<island>.md`; the gateway's is `docs/intake/gateway.md`). oracle-fleet has the same shape (specs, reviewer, read map) — the second island is
   where the brief's generality is tested. **Facts + membership written for five platform islands**
   (agent-loop, substrate, dependency-upgrades, mgmt-box, router-pair): [`../intake/`](../intake/) +
   `intake-select.sh --island` (one table, first row wins); open until a sitting runs on one.
   **Stack islands — ruled 2026-11-07 (ADR-160):** a stack island's facts, read set and unit split
   live in the STACK repo (oracle-fleet's tracks / `docs/process/read-map.yaml` are already further
   along than homelab's island split, and its terms are due rework there); the platform owns only
   the general launch mechanics (when an intake sitting starts, its selector source, the outcome
   grammar). oracle asked first (handoff 2026-11-07: admission for its bot-filed feedback-triage
   issues).

## What would settle it

Days from bot filing to `agent/queued` ≈ 0 on the island without a seat touch (P6's own settle
number), over two weeks of selector firings; the queued issues' rides merging at ≤ 2 review
rounds (the rows were right); zero `seat` rulings the operator answers with "that was decidable
from the island's own text" (the read set was enough).
