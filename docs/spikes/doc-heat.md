# Spike — doc-heat: measure which markdown actually gets read

_Opened 2026-08-11 (operator + jail design session). Status: **PROMOTED 2026-08-30 (operator
ruling — the settle bar was met by run 1, S5 #983)**: doc-heat is a STANDING docs-cleanup
input (the skill's comb step names it), not an open experiment. v0 = jail-transcript parser +
static report: `devbox run doc-heat` → `~/.claude/doc-heat/report.html`; **v1 (BUILT 2026-12-12)**
adds the cluster source: `devbox run doc-heat -- --fetch <dir> --since YYYYMMDD` (§v1). ⚠ Heat data from
before the S5 rewrite describes text that no longer exists — the first post-S5 read ran 2026-09-05
(§Settle test — run 2). Tracker pointer: FU-164._

## Question

Can transcript-derived read/grep heat over the repo's markdown identify documentation that is
worthless (never consulted, no class excuse) or misplaced (search lands in A, the answer is
read from B) — reliably enough to drive docs-cleanup deletions with evidence instead of taste?

## Heat doctrine (from the founding session)

- **The living/historical split already exists** (`scripts/docs-graph-lint.sh` `is_historical()`
  + the docs-cleanup Hard rules + /design layer 4) — the report CONSUMES it, never re-invents
  it. Cold sediment is the system working. (A second consumer of the split now exists; if a
  third arrives, promoting the case list to one shared home rides an ordinary docs-cleanup —
  the ≥2-pattern rule's call, not a deferral.)
- **Deletion signal = heat × class × age — never heat alone.** Recovery runbooks are rare-read,
  highest-value (boot-from-git); brand-new files are cold by age, not by worth (v0's own first
  run listed the just-committed skills files as cold-living — correctly, and uselessly without
  the age column).
- **Blind spots, declared on the report itself:** auto-injected context (CLAUDE.md, memory,
  skill bodies) never appears as a Read; the OPERATOR's own reading (GitHub/editor) is
  invisible; /design mandates full-file reads of owning docs, flattening their line signal
  (sessions are taggable by skill markers to separate the modes).
- **Line heat is approximate**: counts anchor to line numbers at read time; files drift. Good
  enough for "which section of runbook.md earns its place", not for forensic line claims.
- **Misplacement signatures** (future analysis, data already captured): grep-hit-in-A →
  Read-B chains; a hot single section inside an otherwise-cold large doc (split/move candidate).

## Measured (2026-08-11, 66 jail sessions)

891 Read calls (477 ranged, 332 on `.md`) vs **2,787 grep/bash calls touching `.md`** — the
grep channel is 8× the Read channel; a Read-only heatmap would be untruthful. First full run:
80/104 repo `.md` files touched; hottest = `docs/follow-ups.md` (6 whole + 98 ranged reads +
197 grep hits) — the tracker-as-hub, as designed.

## v0 (BUILT) — jail only

`scripts/doc-heat.py`: Read channel (file_path + offset/limit) + grep channel (`path.md:NNN`
refs in tool results) → per-file/per-line counts with the historical class + git age →
`data.json` + a self-contained coverage-style `report.html` (sequential-ramp line gutter,
light/dark, blind-spot banner, cold-living table framed as "candidates to judge, not a delete
list"). The data schema carries a `source` dimension from day one (`jail` today).

## v1 (BUILT 2026-12-12) — cluster leg, separate + combined views

Same parser over `s3://agent-transcripts` slices (transcripts-sync; cluster slices complete since
FU-140). `scripts/doc-heat.py --cluster <dir>` reads a local mirror (Claude Code `*.jsonl`, subagent
files included, and goose `sessions.db` for the August-era workers); `--fetch <dir> --since
YYYYMMDD` downloads the slice first with the read-only browse key (`scripts/garage-s3.sh`);
`--since` / `DOC_HEAT_SINCE` windows both sources. Path normalization per session:
`/work/homelab/` (every stack's coordinator clone) and `/work/context-repos/homelab/` always map to
this repo; `/work/repo/` and relative paths only when the session's project is homelab;
`/work/context/homelab/` only before 2026-09-05 (from then on `/work/context/` is the pre-fetch
bundle, never a repo). `-crashnet-` salvage dirs count only when their transcript was never
uploaded from its own run dir (1,556 of 1,558 in the window were duplicates). **Operator
requirement (2026-08-11) held:** the report has a jail view, a cluster view (with a per-role
column) and a combined view that sums them while keeping each source's score in its own column;
line tooltips split by source. The same pass emits this spike's sibling sweep
([context-repos](context-repos.md) §Measurement) — one parser, two consumers.

Three instrument changes ride v1, and they also change the jail numbers: a **shell-read channel**
(a `.md` path handed to cat/sed/head/tail/awk/less in a Bash/shell call — 2,819 jail calls in the
window against 122 Read calls, so it is the second-biggest channel after grep); the jail session's
**own subagent transcripts** (`<sid>/subagents/`, 435 files v0 skipped) now count toward it, with
paths in jail scratchpad clones normalized; and absolute `path.md:NNN` refs in tool results now
match (v0 dropped them).

### v1 result (2026-12-12, window 2026-11-12 → 12-12)

**Coverage.** Jail: 103 sessions (the archive starts 11-13), 93 touched repo markdown, 304/464
files. Cluster: 3,522 sessions, **867 touched homelab markdown** — reviewer 373/1,257,
coordinator 181/1,577, worker 149/484, intake 144/148, dig 17/25, responder 2/27 — 251/464
files. Of the 381 living docs: 196 read by both, 51 jail-only, 16 cluster-only, **118 cold in
both**.

**Hottest (combined score, jail · cluster):** `islands/intake/rules/intake.md` (400 · 1,174, the
one doc where cluster heat dominates), `agents/coordinator/TICK-LOG.md` (1,245 · 313),
`docs/follow-ups.md` (1,001 · 181), `docs/adr.md` (865 · 117), `islands/scan/specs/scan-decision.md`
(496 · 425), `gateway/specs/endpoints/sessions.md` (294 · 521), `agents/coordinator/README.md`
(386 · 330), `docs/agents/meta-state.md` (618 · 62).

**Jail and cluster read different repos-within-the-repo.** The jail's heat is bookkeeping
(TICK-LOG, the tracker, ADRs, meta-state, the subagent card, management-box); the cluster's is
island specs and intake facts — `intake.md` in 126 of the 144 intake sessions that read any
markdown, each `docs/intake/<island>.md` in 43–51 (one island per run), coordinators read `islands/scan/specs/*` (scan-decision, dispatch, signals,
updater, review-reflex), reviewers spread widest (TICK-LOG in 51 sessions, dependency-upgrades
30, management-box 22). Over the design-agents corpus the cluster is light except
`issue-authoring.md` (181 · 38 sessions), `meta-state.md` and `specs-reviewer.md`; `merge-path.md`
(jail 96 · cluster 4), `roles.md` (139 · 18) and `agentstack.md` (135 · 8) are jail-read docs,
and `fixer-context.md` / `spec-gate-tiering.md` had zero cluster sessions. Jail-hot,
cluster-cold: `tofu/README.md`, the handoff and docs-cleanup skills, `docs/loki-tenancy.md`.

**Cold in both (118), by class:** 56 `islands/intake/tests/` fixtures and 22
`docs/spikes/island-intake-fixtures/` case files (test data, not docs — expected); 13
`agents/replay/` fixture briefs; 11 `.claude/skills/` bodies, 3 `agents/lenses/` and 2 `.agents/`
recipes (`probe.md`, `ci-optimizer.md`) — **all prompt-injected, so blind, not cold**; the
remainder is small: `docs/spikes/no-human-in-the-loop.md` (already kept on class excuse in run
1), `goal-lane-v1.1-fu165-pilot.md`, `goal-end-conditions.md`, the two
`docs/patterns/request-flow/example-*-rendered.md` outputs, `islands/intake/specs/facts.md` and
`wait-ledger.md` (one day old — cold by age).

**What v1 did NOT deliver, honestly:** run 1 expected the cluster leg to make recipes, lenses and
the coordinator brief measurable. It does not — they reach cluster sessions rendered into the
prompt (`reviewer-session.sh` lenses, the Composition's recipes), never as a Read, so the cluster
view is exactly as blind to them as the jail view is to skills. Measuring them needs a fourth,
**injected** channel: Claude Code transcripts carry the rendered system prompt (the
`prompt_snapshot` attachment; goose keeps it in `sessions.recipe_json`), so matching doc text
against it is feasible. The heat in this run therefore says nothing about those files.

## Serving (when the report earns it)

The bookmarkable page (= the CONTEXT.md "webservice" contract) rides the existing static-site
seam: a Crossplane-declared Garage bucket + scoped write key (wallet-delivered to the jail;
`GARAGE_S3_ENDPOINT` port-forward fallback as in `garage-s3.sh`), website-enable with a
namespaced alias (`homelab-doc-heat` — the alias IS the hostname, `docs/garage.md`
§Static-website serving), then the OPNsense cert/HAProxy/Unbound name (runbook §HTTPS name,
sign-before-haproxy order). Deliberately NOT built in v0 — the report must first prove it
changes docs-cleanup decisions.

## What would settle it — MET (settle test run 1, below)

The bar was: one docs-cleanup pass citing heat evidence for ≥3 delete/merge/move decisions the
operator accepts. Run 1 (2026-08-26, the S5 #983 trims) met it. What remains is the OPERATOR's
promote-vs-close call (FU-164): serve the report + wire it into the docs-cleanup skill, or
close the spike and delete the generator.

## Settle test — run 1 (2026-08-26, S5 #983)

150 sessions, 101/125 files. The pass used per-line heat (cold spans = lines never TARGETED by
a ranged read or grep — whole-file corpus loads do not flatten it), which turned out to be the
yield; file-level cold mostly survived on class excuses, as the doctrine predicted.

**Heat-cited decisions (3 accepted trims, −214 lines from the two hottest corpus docs):**
model-routing §M10's superseded narrative (a 74-line measured-cold span → the what-stands
block); issue-authoring's FU-143 implementation contract + soak forensics (88 cold lines of
shipped-and-archived history → the invariant + two lessons + FSM pointers); issue-authoring's
two-hop cascade (40 cold lines — where heat ALSO caught a staleness no lint could see: the
section still described the ADR-111-retired hosted updater). Every line cut here was paid on
every design-agents corpus load (then believed ~110k tokens; measured 300–350k in run 2).

**Candidates correctly REJECTED on class excuse (the doctrine working):**
`tofu/cloudflare/README.md` (0 heat since 07-13 — root-README/recovery class, rare-read
highest-value) and `spikes/no-human-in-the-loop.md` (1 hit — live spike backing FU-097, two
inbound links). Blind spots confirmed as declared: skills/`ground-rules.md` (auto-injected,
never Read) and cluster-consumed docs (recipes, lenses, the coordinator brief) are invisible
to the jail-only v0 — do not judge those from this report; the v1 cluster leg is what makes
them measurable.

**Verdict input:** heat changed decisions — the ≥3 bar is met, and the line-level channel
found both trim mass and a staleness class the lints structurally miss. The promote-vs-close
call (serve the report; wire it into docs-cleanup as a standing input) is the operator's.

## Settle test — run 2 (2026-09-05, the post-S5 read — FU-164's scheduled follow-up)

Two runs from one sitting: all-time (218 sessions, 106/143 files) and a **windowed** run
(`DOC_HEAT_SRC` = a symlink dir of the 37 transcripts modified since 2026-08-31 — the
generator takes the source dir from the environment, so a window costs nothing to build).
The window is the one that matters post-S5: pre-S5 heat describes text the #984 comb rewrote.

**The load itself, measured for the first time** (`scripts/session-ctx.sh --big` on the
2026-09-03 and 2026-09-04 corpus sessions): **299k and 346k cache-creation tokens** per
design-agents corpus load — not the ~110k the skill had carried since the 2026-08-18 trim.
The read plan is ~820 KB / 9,900 lines; docs/agents grew 516→645 KB between 08-19 and 09-05,
45 % of it meta-state.md (17→75 KB, pruned to its contract the same day). Ten loads in the
six windowed days.

**Windowed heat over the design-agents read plan:** 72 % of its 9,900 lines were never
targeted by a ranged read or grep — whole-loaded only. Longest never-targeted runs:
replay README 385 (below the index — already grep-only by the read plan), merge-path 370,
observability-and-retro 331, issue-authoring 328, iac-lane 277, chainless-redesign 271,
roles 218, model-routing 171. The coordinator brief shows 0 % cold because its whole reads
arrive as ranged chunks — an instrument artifact, so it is unmeasured rather than clean
(the v1 cluster leg is also what would measure it from the consumer side).

**Decisions:** none cut in this run — it is the measurement that files the trims as the S5
stint's fifth original (homelab#1393, #983's method), so the accepted decisions land as
run 3 there. What run 2 settles: the windowing recipe (environment-driven source dir), and
that the corpus cost line in the skill is a measured figure from now on.

## Settle test — run 3 (2026-09-05, S5 original 5 — homelab#1393)

Run 2's measurement filed the trims; this is the execution, by #983's method (a cold narrative
span becomes a short what-stands block plus a pointer to the owning doc/FSM/ADR — nothing silently
deleted). Heat cited per decision is run 2's **windowed** figure (the 37 transcripts since
2026-08-31), which is the authoritative one post-S5.

**−396 net lines across the eight design-agents corpus files, paid on every 300–350k-token load:**

| file (cold % · longest cold run) | decision | net |
|---|---|---|
| `agents/replay/README.md` (50 % · 385) | the eleven per-family essays → **twelve distilled seam patterns (S1–S12)**, which is what the cleanup contract's move 3 always specified ("this README keeps only doctrine"); the no-fixture-applies register → kept **by CLASS** (declaration-to-the-scheduler · text outside every `>>>REPLAY:` sentinel · the retro lane's standing debt) with every issue id retained as provenance. Generated index block untouched. | **−149** |
| `docs/agents/merge-path.md` (99 % · 370) | the S7 currency debt: the hosted-updater narrative (adRise action, reusable workflow, `MERGE_GH_APP_*` org secrets, Actions `concurrency` groups, §Updater token as a GitHub-Actions credential, §Rollout phases) → what-stands + ADR-111 / MP-T02 / MP-T06 pointers; the layered-breakers bullet → three design rules + MP-T03; worked examples M/L → their totals. §The problem, §Constraints, §Options considered, §Why update-before-review, §Post-merge-push hazard untouched. | **−50** |
| `docs/agents/observability-and-retro.md` (98 % · 331) | the 2026-07-08 prior-art survey → the four decisions it produced (incl. the Langfuse rejection); Part A′'s ranked breakdown → its one-line takeaway + the phase-metric pointer; the `AgentCoordinateScanWedged` build narrative → the doctrine + the replay fixtures that pin it (its still-open `Forbid` half kept in full); the multi-model pilot's run-1+2 log → the routing verdict table + three standing lessons + the run-3 shape. | **−50** |
| `docs/agents/issue-authoring.md` (81 % · 328) | the pre-ADR-102 "keeping the goal in view" history, the §As-built table's duplication, the sprout-index run narratives and §Down-payment, §Base:'s rename story (rules kept), and the §Dependencies 2026-08-09 miss → compressed. Deliberately untouched, per the stint plan: §The lineage contract, §Label semantics, §The goal container / consumer card, §Goal lane versions, both ⚖ BANKED blocks (S8 rewrites those). | **−30** |
| `docs/agents/iac-lane.md` (98 % · 277) | the first ≥2-pending set-pass narrative → its currency lesson; the three "landed 2026-08-0x" precondition paragraphs → one, with the ordering rationale kept; the sentinel's measured-overhead table → the rule it produced. **Most of this file's cold mass survived on class excuse** — see the rejections below. | **−12** |
| `docs/agents/chainless-redesign.md` (95 % · 271) | the OpenCode Go probed-facts log → what the probing SETTLED (transport, per-model tool-compat, registry-poor ⇒ curated snapshot, cacheRead-decides-capacity), numbers pointed at [`opencode-model-matrix.md`](opencode-model-matrix.md); §Rollout status → live state + three lessons. §The jail stint, §The claim-knob ledger, §The cost rethink, §Preconditions untouched. | **−39** |
| `docs/agents/roles.md` (98 % · 218) | §Context delivery's dated sighting pile-up → four findings that still bind (the map above it is the current truth, and the section's own closing paragraph says the refactor executed); the responder entry's build narratives compressed, its POLICY_DENIED runbook kept whole-command (`responder-argo.yaml` points here for it). | **−42** |
| `docs/agents/model-routing.md` (69 % · 171) | §M1a's taxonomy-drift narrative → the two-field lesson + the fixture-matched-the-code lesson + the operator ruling (verbatim); M11a's emitter table → a pointer to the metric family. §M10 was already trimmed in run 1. | **−24** |

**Candidates REJECTED on class excuse (the doctrine working, and worth naming):**
`iac-lane.md` §Governance-changes-batch-into-a-CHECKPOINT (an OPEN operator pile — cold because
nobody has re-read it since it was written, not because it is spent) and §Progressive delivery
(entirely forward-looking rungs); `merge-path.md` §Sequence and its worked scenario S (the one
visual for the whole design); `issue-authoring.md` §Gate the merge, not the launch (an operator
ruling quoted verbatim — no other home); `chainless-redesign.md` §Build order (items 2–6 are open
work and item 6 carries a trap that costs a revert to relearn); every ⚖ BANKED / ⚖ RULED block in
the corpus.

**What run 3 adds to the settle record:** the method scales — a second pass over a corpus the
first pass had already combed still found 1,038 lines of removable narrative, and the two classes
it removed are stable ones (*shipped-and-anchored mechanism* whose current home is an FSM row,
script header or fixture; and *dated evidence* whose verdict is stated above it). The re-measure
is the acceptance: `session-ctx.sh --big` on the first corpus session after this merge, against
run 2's 299k/346k.

## Settle test — run 4 (2026-09-14, the SELECTIVE corpus-load trial — operator-ordered)

**Question:** can the heat data pick a design-agents SUBSET for a codeowner session, and what goes
wrong without the whole corpus (the 2026-08-10 full-corpus ruling's counterfactual, run once on
purpose)? **Method:** the run-2 windowing recipe (`DOC_HEAT_SRC` = the 42 transcripts since
2026-09-05) → per-file whole / ranged / grep heat. Whole-file heat is FLAT across the read plan
(every corpus file whole-read in ~40 of 215 sessions — that is the skill's own load, not a
signal), and ranged heat on the big files is the run-2 instrument artifact (100 % "targeted"),
so selection used the GREP channel (which files a session actually consults: meta-state 77,
issue-authoring 45, coordinator brief 21, roles 13, agentstack/merge-path 9, model-routing 8,
workflow 8; chainless 2, fixer-context/research-and-specs 0) plus the codeowner-queue audit's
CORPUS-SUBSET map (owning sections per PR topic).

**Loaded (≈235 KB):** CONTEXT + ARCHITECTURE + glossary; meta-state whole; issue-authoring whole
(the hottest doc by consultation); the two generated FSM views whole (the session's edit
surface, #1424); coordinator brief §State machine, §goal-checkpoint, §arbitrate → §infeasible,
§Blocked-on (≈75 of 132 KB); chainless-redesign §The corpus batch session / §The jail stint;
ADR-110/126/127/128 blocks. **Skipped, grep-only:** model-routing, observability-and-retro,
merge-path.md, roles, workflow, iac-lane, agentstack, platform-and-stacks, research-and-specs,
fixer-context, spec-gate-tiering, both READMEs, replay README (index grepped).

**Cost (`session-ctx.sh`):** 192k ctx at the end of the load (162k cache-creation, board + PR
reads included) against run 2's 299k / 346k for the full plan — about half. The stint's work on
that context: two codeowner reads (#1576, #1540 — each with an isolated replay probe against
master, both merged), the #1231 verdict recommendation, the #1640 theme-1 child drafts, the #1424
delegation, five audited responder closes, PR#1646.

**What went wrong, honestly:** nothing the two reads needed sat in a skipped doc — but both PRs
were scan-clause + fixture work, exactly the topic the audit's map had already sectioned; the
one ambiguity met (the proxy's shadow `served=` log line) was settled by grepping the code, not
the corpus; the session's one real miss (a scratch clone's `origin` is the shared checkout, not
GitHub — a push landed a stray ref there, removed) was process, not context. **Unexercised:** no
design fork was ruled this sitting, so the trial says nothing about the 2026-08-10 miss class
(claims about unread files — the FSM `replay:` fields, model-routing §M1a). Verdict input: for
the CODEOWNER-READ stream the topic map + grep heat is a sufficient selector at half the cost;
for design questions the trial is not evidence either way. The call stays the operator's.

## Links

FU-164 (pointer) · [context-repos.md](context-repos.md) (the shared sweep — FU-117 archived) ·
[`docs/glossary.md`](../glossary.md) (live — hot ungreppable terms feed it; FU-163 archived) ·
FU-058 (retro transcript slices precedent) · docs-cleanup skill (the consumer) · `scripts/docs-graph-lint.sh`
(the living/historical split).
