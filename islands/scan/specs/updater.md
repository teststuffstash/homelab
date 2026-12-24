---
id: IF-SCAN-UPDATER
use-cases: [UC-1]
schema: updater.schema.json
---
# `update-pr-branch.sh <owner/repo>` — keep one merge-ready PR per lane current

*Which PR in this lane has nothing but currency between it and auto-merge — and is it behind?*
The rulesets require an up-to-date branch (`strict_required_status_checks_policy`), and nothing
else updates PR branches, so a behind PR stalls silently with auto-merge armed and approval
given. The updater is the platform-native merge queue: per pass over one `gh pr list` snapshot
it runs four legs, acting on at most one main-leg update per (repo, base) lane (ADR-111,
ADR-125). It is woken by the `/update-pr` doorbell (the github-exporter's `maybe_dispatch_behind`
edge, payload `{repo}`) or the `*/15` sweep over the `stacks.json` universe, both serialized by
one mutex (`update-pr-argo.yaml`); a lost ring costs nothing. It runs as the `homelab-merge` App
(a workflow `GITHUB_TOKEN` push would not re-trigger `ci`); label writes ride a separate
identity (`UPDATER_LABEL_TOKEN` = `coordinator-git`), because the merge App deliberately holds no
Issues permission; the dead-run leg's calls ride that second identity too ([SCAN-UPDATER-DEADRUN](#scan-updater-deadrun)). Design narrative: [docs/agents/merge-path.md §Updater decision logic](../../../docs/agents/merge-path.md#updater-decision-logic);
the state machine's MP-T02 (update) and MP-T06 (conflict) in
[merge-path-fsm.md](../../../docs/agents/merge-path-fsm.md). Terms: [glossary.md](glossary.md),
[docs/glossary.md](../../../docs/glossary.md).

> **External:** MUST — [GitHub REST · Pulls § Update a pull request branch](https://docs.github.com/en/rest/pulls/pulls#update-a-pull-request-branch) (page and anchor not read this session — verify during implementation) — merges the base into the head (no rebase), and `expected_head_sha` makes a concurrent push a 422 instead of a clobber — read off the wire (homelab#986); the `commits` connection at `--limit 100` exceeds GitHub's 500,000-node cap and the whole list is rejected — observed 2026-09-05..08.

## Interface — the machine half

**[`updater.schema.json`](updater.schema.json)** holds the per-PR fields the pass reads, the fields
it requires of each per-PR read, and the actions it can emit.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [SCAN-UPDATER-PICK](#scan-updater-pick) | `pr`, `commit_probe`, `pull_commits_read`, `ci_check_read`, `action.update` | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `updater`) |
| [SCAN-UPDATER-UNSTRAND](#scan-updater-unstrand) | `commit_review_probe`, `pull_commits_read`, `action.update` | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `updater`) |
| [SCAN-UPDATER-CONFLICT](#scan-updater-conflict) | `action.label` | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `updater`) |
| [SCAN-UPDATER-RENOVATE](#scan-updater-renovate) | `commit_probe`, `pull_commits_read`, `check_runs_read`, `status_read`, `action.handback` | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater.py over recorded world `pr-board`; the `fu124-nudge` half is the scan clause's, not built (comparison: `updater`, `fu124-nudge`) |
| [SCAN-UPDATER-DEADRUN](#scan-updater-deadrun) | `invocation`, `pr`, `workflow_runs_read`, `run_jobs_read`, `comments_read`, `action.rerun`, `action.refire`, `action.event` | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_updater_deadrun.py over recorded world `pr-board`; no evidence publisher for this root (comparison: `stale-armed-retry`) |

**World for every table below:** [`pr-board`](worlds/README.md#recorded-worlds-worldsname--here) —
one repo, `#90` armed ∧ CLEAN, `#91` un-armed ∧ BEHIND, as overrides on the recorded snapshot;
each row's cells add its pull requests. A pull request a row adds starts with no label and no
review, and its cells set the rest. A recorded entry no cell names stays as recorded; none is
BEHIND, armed ∧ DIRTY, labelled `merge-conflict`, or armed and Renovate-authored, so no leg acts on it. No entry is asked for the lane hold of [SCAN-UPDATER-PICK](#scan-updater-pick) unless an `in flight` cell adds one: `#90` is `CLEAN`, and the one armed recorded entry is `CHANGES_REQUESTED`.

⚖ **The dead-run leg on the other tables.** Every row of the tables of SCAN-UPDATER-PICK, SCAN-UPDATER-UNSTRAND, SCAN-UPDATER-CONFLICT and SCAN-UPDATER-RENOVATE runs the pass with `UPDATER_DEADRUN=0`, so the leg of [SCAN-UPDATER-DEADRUN](#scan-updater-deadrun) makes no read on them. The alternative runs the leg on every row; it lost because the world holds a runs read for two heads only, and each literal below would then count the reads of a leg its table does not ask about.

⚖ A `#n` in a cell names an entry of the recorded snapshot: `#90` and `#91` stand for two recorded
entries the pass reads nothing further for, and the pull requests a row adds stand for the recorded
items whose per-PR reads the world holds, in the order the row names them. A printed or written
number is that entry's recorded number. The alternative re-addresses the recorded reads to the
page's numbers, which serves reads the world does not hold.

**Legend — the `expect?` literals.** Each literal names what one pass issues and prints. Every pass
starts with the one `gh pr list` snapshot; "probe" is the per-candidate commit probe: the `gh pr view --json commits` call, then the pull-commits read `gh api repos/<slug>/pulls/<n>/commits?per_page=100` for the same pull request. Leg 2's probe is the `--json commits,reviews` call followed by the same read, so a literal's "1 (`commits,reviews`), unreadable" covers a failure of either call. The ci read is `gh api repos/<slug>/commits/<headRefOid>/check-runs?per_page=100` for one pull request; the base ci read is `gh api repos/<slug>/commits/heads/<baseRefName>/check-runs?per_page=100`. A probe is unreadable when either call is; when the first is, the second is not issued (unverified — expected to hold: no row fails the first call and counts the second). Every literal but `unreadable-snapshot` exits 0. A quoted line is matched within one printed
line: `…` stands for any text, and `#n` for the pull request of the literal's update (the first
update's, then the next; in the lane-hold literals, the entry that holds). A `—` cell states nothing: no pull request added, no fault, no variable set but the World paragraph's `UPDATER_DEADRUN=0` (`UPDATER_MERGE_READY_ONLY` and `UPDATER_LANE_HOLD` at their defaults); in a `ci` or `in flight` cell it is what the section's World line says.

| literal | probes | updates issued | other observable |
|---|---|---|---|
| `noop` | 0 | none | only the line `no armed+BEHIND PR to update` |
| `noop-probe1` | 1 (the candidate) | none | as `noop` |
| `noop-probe-hold` | 1, unreadable | none | `commit probe unreadable — HOLDING`, then `no armed+BEHIND PR to update` |
| `picks` | 0 | one `update-branch` PUT for the picked PR | `updating #n (oldest armed+BEHIND, FIFO)` |
| `picks-probe1` | 1 | one PUT | as `picks` |
| `picks-probe2` | 2 (both candidates) | one PUT, for the older PR | as `picks` |
| `picks-two-probe2` | 2 | two PUTs, one per base lane | an `updating` line per PR |
| `lane-hop` | 2 | PUT for the older PR (422, skipped), then PUT for the lane's next PR | `update of #n failed (422) — skipping`, then `updating #n (lane hop …)`; gh's stderr passes through |
| `picks-probe1-renovate` | 1, plus the rollup reads (check-runs, status) | one PUT for the Renovate PR | as `picks` |
| `renovate-skip-probe1` | 1, plus the rollup reads | none | `Renovate-authored, untouched and not green … skipping` |
| `renovate-probe-hold` | 1, then the check-runs read fails | none | `commit probe unreadable — HOLDING` |
| `renovate-handback-probe1` | 1, plus the rollup reads | none | hand-back: the PR body is read, then PATCHed with the rebase box ticked; leg 1's `updater[…]: #n … handed back to Renovate` line ⚖, then `no armed+BEHIND PR to update` |
| `sweep-handback-probe1` | 1, plus the rollup reads | none | the same hand-back (body read, PATCH ticking the box), printed by the sweep as `handback[…]` after `no armed+BEHIND PR to update` |
| `sweep-silent-probe1` | 1, plus the rollup reads | none | no hand-back, no label op, no skip line: only `no armed+BEHIND PR to update` |
| `unstrand-yes` | 1 (`--json commits,reviews`) | one PUT for the CR ∧ BEHIND PR | `unstrand: updating CR-and-behind PR #n (new content since verdict)` |
| `unstrand-no` | 1 (`commits,reviews`) | none | `unstrand: … NO new content since the verdict … not updating` |
| `unstrand-hold` | 1 (`commits,reviews`), unreadable | none | `unstrand: … probe unreadable — HOLDING` |
| `dirty-label` | 0 | none | label op (`action.label.op` = add): the label created with `POST …/labels`, then `POST …/issues/n/labels` on the DIRTY PR |
| `label-clear` | 0 | none | label op (`action.label.op` = remove): `DELETE …/issues/n/labels/merge-conflict` |
| `update-fail` | 1 | one PUT for `#101`, which fails | `update of #101 failed (422) — skipping; next pass retries`; gh's stderr on ERR; no label op |
| `unreadable-snapshot` | 0 | none | no label operation, no hand-back; the line `snapshot unreadable`; the pass exits 4 ⚖ |
| `noop-ci1` | 0, plus the ci read (the candidate) | none | as `noop` |
| `noop-ci2` | 0, plus the ci read of both candidates | none | as `noop` |
| `noop-probe1-ci1` | 1, plus the ci read | none | as `noop` |
| `noop-ci1-base` | 0, plus the ci read and the base ci read | none | as `noop` |
| `noop-ci-hold` | 0, plus the ci read, unreadable | none | `ci check read unreadable — HOLDING`, then `no armed+BEHIND PR to update` |
| `inherited-picks` | 0, plus the ci read and the base ci read | one PUT for the pull request | `#n … inherited red`, then `updating #n (oldest armed+BEHIND, FIFO)` |
| `inherited-picks-probe1` | 1, plus the ci read and the base ci read | one PUT | as `inherited-picks` |
| `inherited-picks-two` | 0, plus the ci read of both candidates and one base ci read | one PUT, for the older PR | as `inherited-picks`, the `inherited red` line once per pull request, each with that pull request's own number (the older's first); the `updating` line's `#n` is the older's |
| `lane-held` | 0, plus the ci read of the asked entry | none | `#n … ci in flight since … lane held, not updating`, then `no armed+BEHIND PR to update` |
| `lane-held-probe1` | 1 (the asked entry), plus its ci read | none | as `lane-held` |
| `lane-hold-unreadable` | 0, plus the ci read of the asked entry, unreadable | none | `#n lane hold read unreadable — HOLDING`, then `no armed+BEHIND PR to update` |
| `asked-picks-probe1` | 1 (the candidate), plus the ci read of the asked entry, issued before the probe | one PUT, for the candidate | as `picks` |

The two printed lines are `updater[<slug>]: #<n> ci failed before <base>'s head went green — inherited red, admitted without merge-ready` and `updater[<slug>]: #<n> ci check read unreadable — HOLDING, not updating (rule #6; the */15 cron retries)`. An unreadable base ci read prints `updater[<slug>]: #<n> base check read unreadable — HOLDING, not updating (rule #6; the */15 cron retries)` once for each pull request of that base that reaches the read (unverified — expected to hold: no row fails the base ci read). The lane hold's two printed lines are `updater[<slug>]: #<n> is current and approved, ci in flight since <started_at> — <base> lane held, not updating (homelab#5090)` and `updater[<slug>]: #<n> lane hold read unreadable — HOLDING, <base> lane not updated (rule #6; the */15 cron retries)`.

⚖ An unreadable snapshot exits 4, the island's code for a read that failed before any write
(as [SCAN-HANDOFF-GATE](major-handoff.md#scan-handoff-gate)'s exit 4); a failing `gh pr list` passes gh's own exit status
through. The alternative, any non-zero status, is also what a crash prints. ⚖ Literals with the
same probes and updates differ only by the lines they quote; each one's quoted lines are printed
by no other such literal's pass. That is why `renovate-handback-probe1` quotes leg 1's
`updater[…]` line in full: the sweep's hand-back line ends in the same words.

### SCAN-UPDATER-PICK

Leg 1 updates the oldest PR per lane that is **armed ∧ BEHIND ∧ [merge-ready](glossary.md#merge-ready)**, in a lane the lane hold (below) does not hold
(`update-pr-branch.sh:142`, homelab#1452): `reviewDecision` APPROVED, or `""` (a ruleset that
requires no approval) with the reviewer bot's APPROVED newer than the newest [non-merge commit](glossary.md#merge-commit), or
the `automerge` label. There is **no green requirement** (except for untouched or updater-merged Renovate PRs, see [merge-ready](glossary.md#merge-ready)) — a base-side CI fix can only reach a PR
through an update (2026-07-10). `REVIEW_REQUIRED` is a park: never merge-ready, never commit-probed
(#1649). The commit half of "approved at head" is the per-candidate commit probe (Legend), whose second read tells which commits are [merge commits](glossary.md#merge-commit); an unreadable probe holds. The lane is walked oldest-first and stops at the first
successful update, so a member whose update 422s every pass cannot hold its lane hostage
(#2203). The lane hold is asked first, for each lane that has an armed ∧ BEHIND entry that is not `CHANGES_REQUESTED`; then the admission — the commit probe and, where it is asked, the inherited-red leg's reads — is made for every armed ∧ BEHIND pull request of the lanes that are not held, oldest first, before any lane is walked. `UPDATER_MERGE_READY_ONLY=0` restores the pre-#1452 pick (armed ∧ BEHIND), and the inherited-red leg is then not asked.

**Lane hold** (homelab#5090). Leg 1 issues no update in a lane that holds a pull request *in flight*: an entry of the snapshot on the lane's base that is armed, in a `mergeStateStatus` other than `BEHIND`, `DIRTY` and `CLEAN`, approved — `reviewDecision` `APPROVED`, or the `automerge` label, or `""` with the reviewer bot's APPROVED newer than its newest [non-merge commit](glossary.md#merge-commit) (the commit probe, Legend) — and whose newest `ci` check run at its head (the ci read, Legend; newest by `started_at`) is not `completed` and started less than `UPDATER_LANE_HOLD_MAX_S` seconds (default `2700`) before the pass's clock. The pass's clock is the `--now <unix s>` argument of the invocation or, without it, the wall clock in UTC, read once when the pass starts. The hold is asked once in a pass for each lane that has an armed ∧ BEHIND entry that is not `CHANGES_REQUESTED`, before the first candidate of that lane is probed, and for no other lane: a lane whose only armed ∧ BEHIND entries are `CHANGES_REQUESTED` is leg 2's, and leg 2 is not held. The entries of the lane that are armed, in such a `mergeStateStatus` and `APPROVED`, labelled `automerge`, or `""` with a bot APPROVED in `reviews[]` are asked oldest first: the commit probe where the decision is `""`, then the ci read. The first one in flight holds the lane, and no later entry is read. In a held lane leg 1 probes, reads, updates and hands back no candidate in that pass, the inherited-red leg is asked for none, and the pass prints one line. An entry that is not in flight holds nothing: a head with no `ci` check run, a newest `ci` run that is `completed` whatever its conclusion, one with no `started_at`, or one that started `UPDATER_LANE_HOLD_MAX_S` seconds or more before the clock. An unreadable commit probe or ci read of an asked entry holds the lane with a line (rule #6): the one `lane hold read unreadable` line (Legend) for either read, and after an unreadable commit probe that entry's ci read is not issued. `UPDATER_LANE_HOLD=0` turns the hold off, and `UPDATER_MERGE_READY_ONLY=0` does not ask it. Legs 2 and 3 and the hand-back sweep are not held. The hold ends without a write: the run completes and the pull request merges or is red, the base moves and the pull request is `BEHIND` — it is then a candidate of the walk like any other, oldest first — or the run passes the age. (Unverified — expected to hold: no row has an asked entry whose commit probe is unreadable, one labelled `automerge`, one whose bot approval is older than its newest non-merge commit, a run with no `started_at`, two asked entries in one lane, a held lane with a leg-2 candidate, a lane whose only armed ∧ BEHIND entry is `CHANGES_REQUESTED`, or an `UPDATER_LANE_HOLD_MAX_S` other than its default.)

⚖ The lane is held. The alternative brings the lane's next pull request current in every pass; it lost because each merge then makes the others `BEHIND` and the next update cancels a run that had nothing but minutes left (homelab#5090: one approved pull request, eleven cancelled runs in 100 minutes). ⚖ What is in flight is read from the snapshot and one ci read, not remembered: the alternative holds only for the pull request the updater updated last, which needs a store between passes and misses a pull request another mover brought current. ⚖ Every `mergeStateStatus` but `BEHIND`, `DIRTY` and `CLEAN` is asked. The alternative asks `BLOCKED` alone, the state read on the wire; it lost because GitHub may answer `UNKNOWN` while it recomputes after a push, and the wider set costs the reads of one more entry (unverified — expected to hold: every row's entry in flight is `BLOCKED`). ⚖ The age is 2700 s, from the run's `started_at`. The alternative has no age; it lost because one hung run would park the lane. The longest of the 500 newest green `ci` runs to 2026-12-23 took 24.6 minutes. ⚖ A head with no `ci` check run is not in flight. The alternative holds for it, a head just pushed; it lost because such a hold has no `started_at` to age and so no end. The cost is one update: a pass that reads a head between its update and its first `ci` check run updates one more pull request of the lane, and the next pass holds. Read 2026-12-23 on `teststuffstash/homelab`: that check run's `started_at` was 9 to 12 s after the update's merge commit at eight updated heads, and the passes of homelab#5090 updated 20 to 22 s apart. ⚖ A Renovate-authored entry is asked like any other and `APPROVED` is enough: the green half of its [merge-ready](glossary.md#merge-ready) is not read, since a run in flight is never green (unverified — expected to hold: no row's entry in flight is Renovate-authored). ⚖ The hold is leg 1's whole walk, the inherited-red admission included, and not leg 2's: the alternative holds every update of the lane; it lost because a `CHANGES_REQUESTED` pull request cannot merge, so its update cannot move the base under the one in flight.

**Inherited red** (homelab#2588; operator-ruled 2026-10-15: one predicate inside this pick, no new mover). A pull request that is armed ∧ BEHIND, not `CHANGES_REQUESTED`, not authored by Renovate and not merge-ready is still updated, in a lane that is not held, when its red is its base's ([inherited red](glossary.md#inherited-red)): the newest `ci` check run at its head is `completed` with conclusion `failure`, the newest `ci` check run at the head of its base branch is `completed` with conclusion `success`, and the first started before the second (`started_at`). `ci` is the check the rulesets require; newest is by `started_at`. ⚖ A `ci` run with no `started_at` has not started: it is newer than every run that has one, and it is not `completed`, so that head is not an inherited red. Two times that are equal are not one before the other: at the two heads that is not an inherited red; the alternative, a refresh on a tie, spends a CI cycle on a run that may already hold the base's fix (unverified — expected to hold: no row has two `ci` runs at one head, a run with no `started_at`, or equal times). The leg is asked where the admission gives such a pull request up — the `REVIEW_REQUIRED` park whatever its reviews, no bot approval, a bot approval older than the newest non-merge commit — and nowhere else: a merge-ready pull request and one whose commit probe holds never reach it. ⚖ A pull request carrying `agent/error` or `agent/arbitrate` is never asked: the leg makes neither of its reads for it. The exclusion is this leg's alone and the admission above is unchanged: a merge-ready pull request carrying either label is still updated, a `REVIEW_REQUIRED` park or one with no bot approval gets no read at all, and one with a stale bot approval is commit-probed by the admission as before and then not asked (unverified — expected to hold: both breakered rows carry `agent/error`; no row carries `agent/arbitrate`, and no row adds a merge-ready pull request with a breaker label). The leg reads the pull request's check runs (the ci read, Legend) and, only when they show that failure, its base's (the base ci read), at most once per base per pass (unverified — expected to hold: no row runs the leg on two bases). A newest `ci` run that is not `completed`, a conclusion other than `failure` at the pull request or other than `success` at the base, or no `ci` check run at either, is not an inherited red (unverified for the pull request's own head — expected to hold: the rows show a base with no `ci` run and a base that is not `success`; none shows a pull request whose newest `ci` run is in flight or absent). An unreadable ci read or base ci read holds that pull request with a line; the base's answer, unreadable or not, is kept for the pass, so every pull request of that base that reaches the base ci read holds on the one read, each with its own line; an answer that lacks a field the schema's `ci_check_read` requires is unreadable. An admitted pull request joins the lane walk as a merge-ready one does: oldest first, one landed update per lane (unverified — expected to hold: no row puts a merge-ready and an admitted pull request in one lane, and none answers 422 to an admitted one's update). After the update its `ci` run starts after its base's, so the leg retires itself; a pull request red for its own reason costs one update and one CI cycle.

⚖ The leg reads check runs, not workflow runs: the merge App holds `checks: read` and no Actions permission (`docs/github-apps.yaml`), and `gh run list` needs the second. ⚖ The base's run is the one at the base's head, not the base's newest successful run: while the head is red or in flight, an update merges that head in. ⚖ The base is the pull request's own base, not always the default branch. A `goal/**` head carries a `ci` check run only while it is the head of an open pull request (`CI` runs on `pull_request`, and on `push` to master only), so on a goal lane the leg seldom acts (unverified — expected to hold: no row runs the leg on a `goal/**` base). ⚖ A Renovate-authored pull request is never asked, a worker-pushed one included: an untouched or updater-merged one's currency is [SCAN-UPDATER-RENOVATE](#scan-updater-renovate)'s, and a worker-pushed one rides the admission above but not this leg. The alternative asks a worker-pushed one as any other pull request; it lost because that requirement's probe already reads the same head's check runs against `check_runs_read`, and one wire read would then answer to two schema parts (unverified — expected to hold: no row adds a Renovate-authored pull request to this table, and no row of SCAN-UPDATER-RENOVATE adds one that is BEHIND and not `APPROVED`). ⚖ A failed `ci` run that was re-run after the base went green starts after it, and the leg does not act (unverified — expected: the read lists a re-run in place of the run it replaces).

> **External:** MUST — [GitHub REST · Checks § List check runs for a Git reference](https://docs.github.com/en/rest/checks/runs#list-check-runs-for-a-git-reference) — `{ref}` takes `heads/<branch>`; each run carries `name`, `status`, `conclusion` and `started_at`; a branch that does not exist answers 422 — read off the wire 2026-11-26 on `teststuffstash/homelab` (`heads/master`: one `ci` run, `success`; `heads/goal/3305-runtime-tiers`: two `approve / approve` runs, `skipped`, no `ci` run; a deleted branch: 422 `No commit found for SHA`).
>
> **External:** MUST — [GitHub REST · Checks § List check runs for a Git reference](https://docs.github.com/en/rest/checks/runs#list-check-runs-for-a-git-reference) — a current, approved, armed pull request whose required `ci` is running lists `mergeStateStatus` `BLOCKED` and exactly one `ci` check run at its head, `status` `in_progress`, `conclusion` null, with a `started_at`; a workflow run cancelled within seconds by a second run of the same head leaves no check run — read off the wire 2026-12-23T18:36Z on `teststuffstash/homelab` (#5073 at `4f4c62c0`, #5072 at `d2c6b29a`, #5095 at `1aa838ee`).

⚖ A snapshot entry that lacks a field the schema's `pr` requires makes the snapshot unreadable, and
the pass issues no write for any PR. The alternative is to skip that one PR and continue. The whole
pass holds because one list query returns every entry, so a missing field is a changed answer
shape, not one odd PR; holding is also the cheaper side to reverse. ⚖ `pr` requires every field
the pass reads. A required field that is null where the schema allows no null, or of another type,
reads as absent. A review's `author` may be null (a deleted account); it is then no one's verdict.
A review's `submittedAt` may not: a pending review, the only kind without one, is visible only to
its author, never to the pass's identity. ⚖ A commit probe answer that lacks a field the schema's
`commit_probe` requires is unreadable, as a non-JSON body is, and that PR holds. ⚖ A pull-commits answer that lacks a field the schema's `pull_commits_read` requires, or an element for a commit of the first read, is unreadable, and that PR holds (unverified — expected to hold as the failed read does: the updater's rows fail the read, none removes a field or an element; `SCAN-HANDOFF-GATE` has both rows).

**World:** the one above. A pull request a `base` cell names is armed ∧ BEHIND, and the pull
requests were created in the order the cell names them. A commit a cell describes has one parent unless the cell says two. A commit with two parents is a merge commit and a commit with one is content, whatever its headline. A pull request a row adds has one `ci` check run at its head, `completed` with conclusion `success`, unless the `ci` cell says otherwise. The `ci` cell gives the newest `ci` check run at the pull request's head, then the one at its base's head, each as its conclusion and the time it started, the times on one day; `—` leaves the head as this line sets it, and the base's is then not read. A pull request a `base` cell names is not Renovate-authored. A label a `review` cell names is on that pull request. The `in flight` cell adds one more pull request, created after those of the `base` cell and standing for the next recorded item after theirs: armed, not Renovate-authored, with the base, `mergeStateStatus`, review and newest `ci` check run at its head that the cell gives, and the time of the pass's clock on the same day, which the case gives the pass as `--now`; `—` adds none, the lane then holds no entry asked for the hold, the case gives no `--now` and no row's expected value depends on the clock. The `review` and `ci` cells describe the pull requests of the `base` cell only.

#### Which PR does the main leg update?

| description | world | base | review | ci | in flight | fault | env | expect? |
|---|---|---|---|---|---|---|---|---|
| armed-only-noop | pr-board | — | — (no armed ∧ BEHIND PR: `#90` is CLEAN, `#91` un-armed) | — | — | — | — | noop |
| fifo-pick | pr-board | `#101`, `#102` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit (both PRs) | — | — | — | — | picks-probe2 (`#101`, the older) |
| lane-hop-wedged-oldest | pr-board | `#101`, `#102` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit (both PRs) | — | — | the `update-branch` PUT for `#101` answers 422 | — | lane-hop (`#102` updated in the same pass) |
| two-lanes-two-updates | pr-board | `#101` → master, `#110` → goal/x | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit (both PRs) | — | — | — | — | picks-two-probe2 (one per base) |
| same-lane-one-update | pr-board | `#110`, `#111` → goal/x | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit (both PRs) | — | — | — | — | picks-probe2 (one) |
| unreviewed-behind-no-update | pr-board | `#101`, `#102` → master | `reviewDecision ""`, no review, no `automerge` label | — | — | — | — | noop-ci2 |
| bot-approved-head-update | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | — | — | — | picks-probe1 |
| stale-approval-no-update | pr-board | `#142` → master | `reviewDecision ""`, the bot's APPROVED is older than a later content commit (stale) | — | — | — | — | noop-probe1-ci1 |
| probe-unreadable | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | — | the commit probe for `#141` answers a non-JSON body | — | noop-probe-hold |
| parents-unreadable | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | — | the pull-commits read for `#141` fails | — | noop-probe-hold |
| hand-titled-merge-after-approval-update | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest content commit; a later commit has two parents and the headline `Merge master into <head>` | — | — | — | — | picks-probe1 |
| merge-titled-content-after-approval-no-update ⚖ | pr-board | `#142` → master | `reviewDecision ""`, the bot's APPROVED is older than a later commit with one parent and the headline `Merge branch 'master' into <head>` (content: stale) | — | — | — | — | noop-probe1-ci1 |
| parked-approved-head-no-update | pr-board | `#150` → master | `REVIEW_REQUIRED` (park); `latestReviews` bot COMMENTED, `reviews[]` bot APPROVED at head | — | — | — | — | noop-ci1 |
| park-skip | pr-board | `#130` → master | `REVIEW_REQUIRED` (park); `latestReviews` bot APPROVED | — | — | — | — | noop-ci1 |
| merge-ready-only-off-legacy-pick | pr-board | `#101`, `#102` → master | `reviewDecision ""`, no review, no `automerge` label (not merge-ready) | — | — | — | `UPDATER_MERGE_READY_ONLY=0` | picks |
| snapshot-lacks-field ⚖ | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | — | the snapshot's entry for `#141` has no `baseRefName` field | — | unreadable-snapshot |
| inherited-red-unreviewed-update | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label | PR `failure` 10:00; base `success` 11:00 | — | — | — | inherited-picks |
| inherited-red-parked-update ⚖ | pr-board | `#130` → master | `REVIEW_REQUIRED` (park); `latestReviews` bot APPROVED | PR `failure` 10:00; base `success` 11:00 | — | — | — | inherited-picks |
| inherited-red-stale-approval-update | pr-board | `#142` → master | `reviewDecision ""`, the bot's APPROVED is older than a later content commit (stale) | PR `failure` 10:00; base `success` 11:00 | — | — | — | inherited-picks-probe1 |
| inherited-red-base-red-no-update | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label | PR `failure` 10:00; base `failure` 11:00 | — | — | — | noop-ci1-base |
| inherited-red-fresh-no-update | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label | PR `failure` 12:00; base `success` 11:00 | — | — | — | noop-ci1-base |
| inherited-red-base-no-ci-run-no-update ⚖ | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label | PR `failure` 10:00; base: no `ci` run (one `approve / approve` run, `skipped`, 11:00) | — | — | — | noop-ci1-base |
| inherited-red-breakered-no-update ⚖ | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label; the PR carries `agent/error` | PR `failure` 10:00; base `success` 11:00 | — | — | — | noop |
| inherited-red-breakered-stale-approval-no-update ⚖ | pr-board | `#142` → master | `reviewDecision ""`, the bot's APPROVED is older than a later content commit (stale); the PR carries `agent/error` | PR `failure` 10:00; base `success` 11:00 | — | — | — | noop-probe1 |
| inherited-red-ci-unreadable-hold ⚖ | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label | — | — | the check-runs read for `#101`'s head answers an error | — | noop-ci-hold |
| inherited-red-two-one-base-read | pr-board | `#101`, `#102` → master | `reviewDecision ""`, no review, no `automerge` label | PR `failure` 10:00 (both PRs); base `success` 11:00 | — | — | — | inherited-picks-two (`#101`, the older) |
| in-flight-holds-lane ⚖ | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `APPROVED`; `ci` `in_progress`, started 11:50; the pass runs at 12:00 (600 s) | — | — | lane-held (`#160`; `#141` is not probed) |
| in-flight-other-lane-no-hold | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → goal/x, `BLOCKED`, `APPROVED`; `ci` `in_progress`, started 11:50; the pass runs at 12:00 (600 s) | — | — | picks-probe1 |
| in-flight-run-completed-no-hold | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `APPROVED`; `ci` `completed`, `failure`, started 11:50; the pass runs at 12:00 (600 s) | — | — | asked-picks-probe1 |
| in-flight-at-the-age-no-hold ⚖ | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `APPROVED`; `ci` `in_progress`, started 11:15; the pass runs at 12:00 (2700 s) | — | — | asked-picks-probe1 |
| in-flight-parked-not-asked ⚖ | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `REVIEW_REQUIRED`, no `automerge` label; `ci` `in_progress`, started 11:50; the pass runs at 12:00 (600 s) | — | — | picks-probe1 |
| in-flight-bot-approved-holds | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates its newest non-merge commit; `ci` `in_progress`, started 11:50; the pass runs at 12:00 (600 s) | — | — | lane-held-probe1 (`#160`) |
| in-flight-ci-unreadable-hold ⚖ | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `APPROVED`; `ci` unreadable; the pass runs at 12:00 | the check-runs read for `#160`'s head answers an error | — | lane-hold-unreadable (`#160`) |
| in-flight-hold-off | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `APPROVED`; `ci` `in_progress`, started 11:50; the pass runs at 12:00 (600 s) | — | `UPDATER_LANE_HOLD=0` | picks-probe1 |
| in-flight-holds-inherited-red ⚖ | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label | PR `failure` 10:00; base `success` 11:00 | `#160` → master, `BLOCKED`, `APPROVED`; `ci` `in_progress`, started 11:50; the pass runs at 12:00 (600 s) | — | — | lane-held (`#160`; neither the ci read of `#101` nor the base ci read is issued) |
| ⚖ in-flight-legacy-pick-not-asked | pr-board | `#101` → master | `reviewDecision ""`, no review, no `automerge` label (not merge-ready) | — | `#160` → master, `BLOCKED`, `APPROVED`; `ci` `in_progress`, started 11:50; the pass runs at 12:00 (600 s) | — | `UPDATER_MERGE_READY_ONLY=0` | picks |
| in-flight-no-ci-run-no-hold ⚖ | pr-board | `#141` → master | `reviewDecision ""`, the bot's `reviews[]` APPROVED post-dates the newest non-merge commit | — | `#160` → master, `BLOCKED`, `APPROVED`; no `ci` check run at its head (one `approve / approve` run, `skipped`); the pass runs at 12:00 | — | — | asked-picks-probe1 |

⚖ `merge-titled-content-after-approval-no-update`: the alternative is the title test, as for the handoff's row.

⚖ `inherited-red-parked-update`: the alternative leaves a park whose newest bot review is APPROVED unread, as the commit probe does; it lost because that pull request was green when it was approved and is the one a codeowner is about to merge. ⚖ `inherited-red-base-no-ci-run-no-update`: the alternative reads every check run of the base's head as its rollup; it lost because a goal head read that way is green on two skipped `approve / approve` runs (the External line). ⚖ `inherited-red-ci-unreadable-hold`: the alternative is a silent no; the page's rule for this leg is that an unreadable read holds with a line. ⚖ `inherited-red-breakered-no-update` and `inherited-red-breakered-stale-approval-no-update`: the alternative refreshes a breakered pull request like any other, its red being its base's and not its own; it lost because a breaker label hands the pull request to a human, and an update starts a CI cycle and new loop work on it — the exclusion #2588 lists as filed ("`agent/error` / `agent/arbitrate` excluded") and the one [SCAN-UPDATER-UNSTRAND](#scan-updater-unstrand) already makes ("breaker labels exclude it"). The second row is the first with a stale approval: the admission's commit probe is issued, the leg's reads are not.

⚖ `in-flight-holds-lane`: the alternative updates `#141` while `#160`'s run is in flight; the Lane hold paragraph says why it lost. ⚖ `in-flight-no-ci-run-no-hold`: the alternative holds for a head that shows no `ci` run yet; it lost because that hold has no start to age, and the Lane hold paragraph gives what the miss costs. ⚖ `in-flight-at-the-age-no-hold`: the alternative holds at exactly the age (`≤`); the page says less than. ⚖ `in-flight-ci-unreadable-hold`: the alternative updates as if nothing were in flight; the page's rule is that an unreadable read holds with a line. ⚖ `in-flight-holds-inherited-red`: the alternative admits an inherited red past the hold, since it is not merge-ready and cannot merge; it lost because the hold stands before the lane's walk and a park a codeowner is about to merge can move the base. ⚖ `in-flight-legacy-pick-not-asked`: the alternative holds the legacy pick too, under `UPDATER_MERGE_READY_ONLY=0`; it lost because the hold has its own switch, `UPDATER_LANE_HOLD=0`, and the legacy pick is the escape hatch that must still run when merge-readiness is off. ⚖ `in-flight-parked-not-asked`: the alternative holds the lane for any armed, current entry whose `ci` is in flight, a park a codeowner has not yet asked for included; it lost because a parked entry that is not asked for review cannot merge on its own, so its run does not move the base, and the hold would stall the lane behind a human.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-UPDATER-PICK.md"

</details>

### SCAN-UPDATER-UNSTRAND

Leg 2 closes the CHANGES_REQUESTED ∧ BEHIND crack: an armed PR in that state is updated only when
its newest [non-merge commit](glossary.md#merge-commit) post-dates the newest reviewer-bot verdict — the fix round has
landed and needs currency to be reviewed again; breaker labels exclude it; unreadable commit or
review data holds (`update-pr-branch.sh:362`, rule #6). ⚖ A commit-and-review probe answer that
lacks a field the schema's `commit_review_probe` requires is unreadable, and that PR holds.

**World:** the one above, plus `#120` → master, armed ∧ BEHIND, `reviewDecision`
CHANGES_REQUESTED, not Renovate-authored, carrying no label. The `probe` cell is its commit-and-review probe, its
times on one day. A commit the cell describes has one parent unless the cell says two; the probe is the commit-and-review call followed by the pull-commits read. A commit with two parents is a merge commit and a commit with one is content, whatever its headline. Leg 1 neither probes nor updates `#120`: `CHANGES_REQUESTED` is not merge-ready, and the inherited-red leg is not asked for it.

#### Is a changes-requested, behind PR brought current?

| description | world | probe | expect? |
|---|---|---|---|
| unstrand-yes | pr-board | newest non-merge commit 12:00 after the bot's CHANGES_REQUESTED 11:00 | unstrand-yes |
| unstrand-no | pr-board | newest non-merge commit 10:00 before the bot's CHANGES_REQUESTED 11:00; the 12:00 commit has two parents and the headline `Merge branch 'master' into <head>` (a merge commit, not content) | unstrand-no |
| unstrand-no-hand-titled-merge | pr-board | a content commit 10:00 before the bot's CHANGES_REQUESTED 11:00; the 12:00 commit has two parents and the headline `Merge master into <head>` | unstrand-no |
| unstrand-yes-merge-titled-content ⚖ | pr-board | a content commit 10:00 before the bot's CHANGES_REQUESTED 11:00; the 12:00 commit has one parent and the headline `Merge branch 'master' into <head>` | unstrand-yes |
| unstrand-unreadable | pr-board | unreadable (non-JSON body) | unstrand-hold |
| unstrand-parents-unreadable | pr-board | commits and reviews readable; the pull-commits read fails | unstrand-hold |

⚖ `unstrand-yes-merge-titled-content`: the alternative is the title test, as for the main leg's row.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-UPDATER-UNSTRAND.md"

</details>

### SCAN-UPDATER-CONFLICT

Leg 3 labels every armed ∧ DIRTY PR `merge-conflict` (creating the label idempotently first) and
removes the label once the PR is no longer armed-and-DIRTY (`update-pr-branch.sh:412`). The
updater never resolves a conflict: the label is what the scan's `merge-conflict` clause reads
([SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr)). A failed `update-branch` (a 422 — race or
conflict, deliberately not told apart, homelab#1007) is a skip; the next pass re-lists.

**World:** the one above; the `#90 before the pass` and `#101` cells change it. `#101` is merge-ready by [SCAN-UPDATER-PICK](#scan-updater-pick)'s admission, one commit probe, so leg 1 issues its update.

#### Does an armed, conflicted PR carry the label — and only while it is?

| description | world | #90 before the pass | #101 | fault | expect? |
|---|---|---|---|---|---|
| conflict-dirty | pr-board | armed ∧ DIRTY, no `merge-conflict` label | — | — | dirty-label (`action.label.op` = add) |
| conflict-clear | pr-board | carries `merge-conflict`, no longer armed ∧ DIRTY | — | — | label-clear (`action.label.op` = remove) |
| update-fail | pr-board | as the World sets it (armed ∧ CLEAN, no label) | armed ∧ BEHIND, not DIRTY, `reviewDecision ""`, the bot's APPROVED post-dates its newest non-merge commit | the `update-branch` PUT for `#101` answers 422 | update-fail (the `update-branch` PUT for `#101` is attempted and 422s, the skip line prints, and no `merge-conflict` label op is issued for `#101`) |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-UPDATER-CONFLICT.md"

</details>

### SCAN-UPDATER-RENOVATE

Renovate owns its own currency (ADR-141, ADR-153): `rebaseWhen: behind-base-branch` is the org
default, so an **untouched** Renovate PR (author Renovate ∧ every non-merge commit
Renovate-authored, both login shapes normalized — homelab#2007) is left alone; an updater merge
commit would make Renovate stop maintaining it. One exception: an untouched Renovate PR that is
armed, APPROVED and green is merge-ready, and the updater takes it unless its lane is held ([SCAN-UPDATER-PICK](#scan-updater-pick), Lane hold). An updater-merged pull request is an untouched one that also carries a merge commit by another login: it is merge-ready on the same terms (armed, APPROVED, green), and when it is BEHIND and not merge-ready leg 1 hands it back, in a lane that is not held; a current one is the sweep's. A Renovate PR the updater
already merged into and that is not merge-ready is **handed back** by ticking Renovate's own
rebase checkbox (leg 1b, `update-pr-branch.sh:331`), so Renovate rebuilds the branch and owns it
again. A Renovate PR that is armed, current (not BEHIND, so outside legs 1 and 2) and
updater-merged is swept by leg 1b (`update-pr-branch.sh` hand-back sweep): a concluded red (or
CHANGES_REQUESTED) is handed back; a pending, absent or green rollup is left silent — pending waits
for the next pass. A worker-pushed Renovate PR (the FU-046 `deps-review` shape) is no longer Renovate's and
rides the ordinary legs, except the inherited-red leg of [SCAN-UPDATER-PICK](#scan-updater-pick), which asks no Renovate-authored pull request. A Renovate-authored PR with any non-merge commit by a login other than
Renovate's is worker-pushed even when it also carries updater merge commits: it is neither
untouched nor updater-merged, so it has no green requirement and is never handed back. Leg 1 and
the sweep read a Renovate-authored PR's commits and its rollup (check-runs, status) in one probe,
before its class is known; for a worker-pushed PR the rollup is read but not required green. A CANCELLED check that a same-named sibling outlives is not red (#2754);
an unreadable rollup holds. The probe's order is the view call, the pull-commits read, then the rollup reads (check-runs, status). When the view call or the pull-commits read is unreadable the rollup reads are not issued, and the pass prints what any unreadable commit probe prints (`noop-probe-hold`). A rollup that reports no check runs is not green
(`renovate_green` requires at least one concluded check, `agents/renovate-currency.sh:54`). The island's predicate functions live in `islands/scan/src/scan_island/renovate.py` (the shell
original, `agents/renovate-currency.sh`, remains for the scan's FU-124 nudge until retired).
⚖ The check-runs and status reads are taken raw and read against the schema's `check_runs_read`
and `status_read`; an answer that lacks a field is unreadable and holds. The old member projects
both through `--jq` with defaults, so an absent `check_runs` reads there as none reported.

**World:** the one above, plus `#150` → master, armed, authored by Renovate (the list prints
`app/homelab-renovate-1234`; a Renovate commit's author is `homelab-renovate-1234[bot]`), its body
carrying Renovate's unticked rebase checkbox `- [ ] <!-- rebase-check -->`. A worker commit and
an updater merge commit (two parents; headline `Merge branch 'master' into <head>`) are authored by a login other than
Renovate's. Any other commit a cell describes has one parent unless the cell says two. The `checks` cell is the whole rollup, each check a check run; the status read reports
none.

#### Whose currency is this Renovate PR?

| description | world | review | commits | checks | fault | expect? |
|---|---|---|---|---|---|---|
| renovate-untouched-no-update ⚖ | pr-board | `APPROVED`, BEHIND | Renovate only | none reported | — | renovate-skip-probe1 |
| renovate-untouched-green-update | pr-board | `APPROVED`, BEHIND | Renovate only | `ci` success | — | picks-probe1-renovate |
| renovate-untouched-red-no-update | pr-board | `APPROVED`, BEHIND | Renovate only | `ci` failure | — | renovate-skip-probe1 |
| renovate-worker-pushed-update | pr-board | `APPROVED`, BEHIND | Renovate + a worker commit + an updater merge commit | none reported | — | picks-probe1-renovate |
| renovate-updater-merged-red-handback | pr-board | `APPROVED`, BEHIND | Renovate + an updater merge commit | `ci` success, `system-test` failure | — | renovate-handback-probe1 |
| renovate-superseded-cancel-green-update | pr-board | `APPROVED`, BEHIND | Renovate + an updater merge commit | `ci` cancelled, outlived by `ci` success | — | picks-probe1-renovate |
| renovate-hand-titled-merge-red-handback | pr-board | `APPROVED`, BEHIND | Renovate + a two-parent commit by another login, headline `Merge master into <head>` | `ci` success, `system-test` failure | — | renovate-handback-probe1 |
| renovate-merge-titled-worker-commit-update ⚖ | pr-board | `APPROVED`, BEHIND | Renovate + a one-parent commit by another login, headline `Merge branch 'master' into <head>` | `ci` failure | — | picks-probe1-renovate |
| renovate-parents-unreadable-hold | pr-board | `APPROVED`, BEHIND | Renovate only | not read | the pull-commits read for the PR fails | noop-probe-hold |
| renovate-checks-unreadable-hold | pr-board | `APPROVED`, BEHIND | Renovate only | unreadable | the check-runs read for the PR's head answers an error | renovate-probe-hold |
| renovate-merged-current-red-handback | pr-board | `REVIEW_REQUIRED`, no review, PR CURRENT (BLOCKED, not BEHIND) | Renovate + an updater merge commit | `ci` success, `system-test` failure | — | sweep-handback-probe1 |
| renovate-merged-current-pending-noop ⚖ | pr-board | `REVIEW_REQUIRED`, no review, PR CURRENT (BLOCKED, not BEHIND) | Renovate + an updater merge commit | `ci` success, `system-test` in progress | — | sweep-silent-probe1 |

The first new row is the page's `renovate-updater-merged-red-handback` with the merge titled by hand: a two-parent commit is a merge commit, so the PR is untouched and updater-merged, and its red is handed back. ⚖ `renovate-merge-titled-worker-commit-update`: a one-parent commit by another login is content, so the PR is worker-pushed and has no green requirement; the alternative, the title test, hands it back.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-UPDATER-RENOVATE.md"

</details>

### SCAN-UPDATER-DEADRUN

Leg 4 starts again a workflow run that died at an armed pull request's head. A run that died is no verdict on the diff: no step of it failed. No other mover reads it, since the checks and the approve reflex are fired by events, so one lost run leaves the pull request armed and blocked until a person re-runs it (ADR-162; homelab#3233, homelab#3237, homelab#5227). The leg runs after legs 1 to 3 and the hand-back sweep, and changes nothing they decide.

⚖ The leg is the updater's, not a stage of the scan pass, where the old member has it (`agents/coordinator-scan.sh`, the `stale-armed-retry` block). The updater already holds the armed snapshot of every stack's repositories and runs every 15 minutes; the scan pass runs from the island for one stack only, and a stage there would stand in front of every dispatch.

**Who is asked.** Every entry of the snapshot that is armed, whose `mergeStateStatus` is not `CLEAN`, and that carries none of `major/awaiting-human`, `agent/error`, `agent/arbitrate` and `merge-conflict`, oldest first; an entry this pass updated or handed back is not asked, because its head has moved (unverified — expected to hold: no row updates a pull request and asks it). An entry whose hand-back was only attempted (held or refused) is not asked either, although its head has not moved (unverified — expected to hold: no row covers it). ⚖ A `CLEAN` entry is not asked. The alternative is the old member's, every armed entry; it lost because nothing blocks a `CLEAN` pull request, and the read would be made on every pass for nothing. For each asked entry the leg makes the runs read, `gh api repos/<slug>/actions/runs?head_sha=<headRefOid>&per_page=100`, and groups the runs by `workflow_id`.

**Which run is a candidate.** A group in which any run is not `completed` is still running and is left. Otherwise the group's newest run decides, newest by `created_at` and then by `id`: with the conclusion `success`, `skipped` or `neutral` the workflow is satisfied; with `failure`, `timed_out`, `cancelled` or `startup_failure` the run is a candidate; any other conclusion leaves the group. A candidate has a *twin* when another run of its group concluded `success`.

⚖ The newest run decides, also beside a twin. The alternative is the old member's: any `success`, `skipped` or `neutral` run satisfies the group. It lost because GitHub shows the required check by the newer run: #5227 stood approved and blocked from 05:24Z to 05:40Z on 2026-12-24 with `CI` run 51516047001 `success` and run 51516047172, created in the same second, `cancelled`.

**When.** A candidate without a twin waits: the leg leaves it, with no line and no further read, until its `updated_at` is `UPDATER_DEADRUN_GRACE_S` seconds (default `3600`) or more before the pass's clock ([SCAN-UPDATER-PICK](#scan-updater-pick), Lane hold). The hour is for GitHub's own retry and for an event that supersedes the run. ⚖ A candidate with a twin does not wait. The alternative waits the same hour; it lost because the twin already ran green at this head, so no other run is coming, and the pull request is blocked for that hour (#5145 about 30 minutes and #4002 50 minutes before a person acted).

**Dead or failed.** For a candidate that is not a `startup_failure` the leg makes the jobs read, `gh api repos/<slug>/actions/runs/<id>/jobs?per_page=100`. The run is dead when no step of any job concluded `failure`. A run with a failed step is the diff's red and stays with the `ci-red` and `unarmed-major` entries of [SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr): the leg leaves it, with no line. A `startup_failure` has no jobs and is dead without the read.

**The bound.** For a pull request with a dead run the leg reads its comments once, `gh api repos/<slug>/issues/<n>/comments?per_page=100`, every page, and takes the `ci-retry` events ([SCAN-GH-MARKERS](github-grammar.md#scan-gh-markers), the `agent-event` reader) whose line holds ``at head `<h>` ``, `<h>` being the first 12 characters of `headRefOid`. The bound is tested first: with `UPDATER_DEADRUN_MAX` (default `3`) or more of them the leg writes nothing for that pull request and prints the exhausted line. ⚖ Below the bound, a dead run whose `updated_at` is not later than the `ts` of the newest of those events has been acted on: it is left, with no line, until that `ts` is `UPDATER_DEADRUN_GRACE_S` seconds or more before the pass's clock, and from then on it is acted on again and counted as any dead run is. So one death is acted on at most once in an hour. A `startup_failure` of a workflow that does not listen to `labeled` (`CI` is one) gets no new run from the re-fired event; it is fired again an hour apart until the bound, and the exhausted line, printed on every pass from then on, is its report. The alternative is the old member's, which acts on every pass once the hour is over; it spent two of three tries on one startup failure in 37 s (homelab#4094, 2026-12-04T11:02:50Z and 11:03:27Z).

**The act.** ⚖ A dead run with a twin is re-run whole (`gh run rerun <id> --repo <slug>`): that call was read to work on run 51516047172. The alternative re-runs its failed jobs only, as for any other dead run; it is not known to restart a run whose one job was cancelled before its first step. ⚖ A `startup_failure` run with a twin is not re-run whole but has its event re-fired, as below: the whole re-run lost because GitHub refuses to re-run a `startup_failure` (unverified — expected to hold: no row covers it). A dead run without a twin that is not a `startup_failure` has its failed jobs re-run (`gh run rerun <id> --repo <slug> --failed`). GitHub refuses to re-run a `startup_failure`, so its event is fired again: the label `ci-retry` is added to the pull request and then removed, once for a pull request in a pass however many of its workflows died at startup. After at least one act that GitHub accepted, the leg appends one line to the pull request's `agent-summary` comment, or writes that comment when the read holds none: ``- `<ts>` · CI-RETRY <k>/<max> at head `<h>` — <acts>: the run died with no failed step, which is not a verdict on this diff (ADR-162). <!-- agent-event kind=ci-retry ts=<ts> -->``. `<k>` is the number of events counted plus one, `<max>` is `UPDATER_DEADRUN_MAX`, and `<acts>` names each accepted act, joined by `, `: `` `<workflow name>` (<conclusion>, run <id> re-run) `` or `` `<workflow name>` (startup_failure, run <id> — `labeled` event re-fired) ``. It is one event for a pull request in a pass. An act GitHub refuses prints the refused line (`<act>` is `re-run` or `re-fire`) and is not counted; when every act was refused the leg writes no event.

**Identity.** ⚖ Every call of the leg, the reads included, rides `UPDATER_LABEL_TOKEN`. The merge App holds neither an Actions nor an Issues permission, and `coordinator-git` holds `actions: write` (`agents/coordinator/git-token.yaml`). The alternative gives the merge App both permissions, which is a change of an App's permissions. The leg takes no other token: it does not fall back to `GH_TOKEN` as the label calls of [SCAN-UPDATER-CONFLICT](#scan-updater-conflict) do, because `GH_TOKEN` is the merge App's and cannot re-run a run. Without the variable the leg makes no call and prints the skipped line (unverified — expected to hold: no row unsets it). `UPDATER_DEADRUN=0` turns the leg off: it makes no call and prints no line.

**Unreadable.** A runs read, a jobs read or a comments read that fails, or whose answer lacks a field the schema's `workflow_runs_read`, `run_jobs_read` or `comments_read` requires, holds that pull request with a line; the leg goes on to the next (rule #6; unverified for the jobs and comments reads — expected to hold: the one unreadable row fails the runs read). The leg changes no exit code: a pass that read its snapshot exits 0.

The printed lines are `updater[<slug>]: #<n> ci-retry <k>/<max> — <acts>`, `updater[<slug>]: #<n> ci-retry EXHAUSTED — <count> re-runs at head <h> and a workflow run still dies without a failed step (ADR-162)`, `updater[<slug>]: #<n> ci-retry: <act> of <workflow name> run <id> REFUSED — human check`, `updater[<slug>]: #<n> <workflow runs|jobs of run <id>|comments> unreadable — HOLDING, not re-run (rule #6; the */15 cron retries)` and `updater[<slug>]: dead-run leg skipped — UPDATER_LABEL_TOKEN unset`.

After a re-run the head's `ci` run is in flight, and the lane hold of [SCAN-UPDATER-PICK](#scan-updater-pick) then reads that pull request as any other in flight. The old scan's block still runs in every stack's report run: it reads the same events for the same bound, and a run the leg has started again is not `completed`, so it leaves that group (unverified — expected to hold: no row runs both members).

> **External:** MUST — [GitHub REST · Actions § List workflow runs for a repository](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository) (read 2026-12-24) — the parameter `head_sha` "Only returns workflow runs that are associated with the specified `head_sha`", and the page's example run carries `id`, `name`, `status`, `conclusion`, `workflow_id`, `created_at`, `updated_at` and `run_attempt`. The page does not say what a re-run does to those fields; the wire reading below does: the run keeps its `id` and its `run_attempt` rises. Read off the wire 2026-12-24 on `teststuffstash/homelab` at head `c6908ec1`: `CI` runs 51516047001 and 51516047172, both created 05:15:20Z; attempt 1 of the second was `cancelled` at 05:15:22Z with one job `ci`, `cancelled`, and no step; after `gh run rerun` at 05:40:38Z its attempt 2 concluded `success` at 05:49:04Z. Both reads answer without credentials on a public repository.

**World:** the one above, with the leg on (no `UPDATER_DEADRUN`) and `UPDATER_LABEL_TOKEN` set. Each row adds `#101` → master: armed, `BLOCKED`, `APPROVED`, not Renovate-authored, with no label unless the `labels` cell names one, so legs 1 to 3 and the sweep issue nothing for it. `#101` stands for the recorded #3557, as the page's ⚖ paragraph on `#n` says, so no other recorded entry is armed; `#90` is `CLEAN` and is not asked. `#101`'s head is `c6908ec1324322ce356f607e5dc2fae9ddf95b0c`, whose runs read the world holds: four runs, two of them of the workflow `CI`, A (51516047001) and B (51516047172), created in the same second, B the newer by `id`; the other two are of other workflows and `success`, and stay so. The `CI runs` cell gives A's and B's state for the row: a conclusion names a `completed` run, `in_progress` one that is not, and the seconds are how long before the pass's clock the run's `updated_at` is; the case gives the clock as `--now`. The `jobs` cell is the answer of B's jobs read. The `events` cell is `#101`'s comments read: `none` is the recorded answer, an empty list; otherwise the read holds one comment that starts with `<!-- agent-summary -->` and carries the `ci-retry` events the cell counts, each on a line that holds ``at head `c6908ec13243` ``. ⚖ `#101` takes the head of #5227, a merged pull request, by an override of `headRefOid`; the alternative, #3557's own recorded head, holds one `CI` run, so no row could show a twin.

#### Is a run that died at an armed PR's head started again?

Legend: `reads?` lists the leg's reads for `#101` in order (`runs`, `jobs` of B, `comments`); `none` means that the leg makes no read for it. `writes?` lists the leg's writes in order; `none` means that it issues no write. A comment in `writes?` is created when the `events` cell is `none`; otherwise it is the update of the one comment the read holds, whose new body is the read's body followed by the line. `line_contains?` quotes a fragment of a line of the leg, matched within one printed line, `…` standing for any text; `none` means that the leg prints no line for `#101`. Every row also prints `no armed+BEHIND PR to update` and exits 0. A `—` cell states nothing: no label, a read that is not made, no fault, no variable set.

| description | world | labels | CI runs | jobs | events | fault | env | reads? | writes? | line_contains? |
|---|---|---|---|---|---|---|---|---|---|---|
| twin-cancelled-rerun ⚖ | pr-board | — | A `success`; B `cancelled`, 480 s | one job, `cancelled`, no step | none | — | — | runs, jobs, comments | the re-run of B, whole; then one comment holding the line ``CI-RETRY 1/3 at head `c6908ec13243` — `CI` (cancelled, run 51516047172 re-run): …`` with its `ci-retry` event | `#101 ci-retry 1/3 — …` |
| twin-older-cancelled-satisfied | pr-board | — | A `cancelled`, 480 s; B `success` | — | — | — | — | runs | none | none |
| twin-failed-step-left | pr-board | — | A `success`; B `failure`, 480 s | one job, `failure`, one step `failure` | — | — | — | runs, jobs | none | none |
| lone-death-after-the-hour-rerun | pr-board | — | A `cancelled`, 7300 s; B `failure`, 7200 s | one job, `failure`, its one step `cancelled` | none | — | — | runs, jobs, comments | the re-run of B's failed jobs; then one comment holding the line ``CI-RETRY 1/3 at head `c6908ec13243` — `CI` (failure, run 51516047172 re-run): …`` with its `ci-retry` event | `#101 ci-retry 1/3 — …` |
| lone-death-inside-the-hour-left | pr-board | — | A `cancelled`, 1100 s; B `failure`, 1020 s | — | — | — | — | runs | none | none |
| lone-death-at-the-hour-rerun | pr-board | — | A `cancelled`, 3700 s; B `failure`, 3600 s | one job, `failure`, its one step `cancelled` | none | — | — | runs, jobs, comments | the re-run of B's failed jobs; then one comment holding the line ``CI-RETRY 1/3 at head `c6908ec13243` — `CI` (failure, run 51516047172 re-run): …`` with its `ci-retry` event | `#101 ci-retry 1/3 — …` |
| failed-step-left | pr-board | — | A `cancelled`, 7300 s; B `failure`, 7200 s | one job, `failure`, one step `failure` | — | — | — | runs, jobs | none | none |
| startup-failure-refired | pr-board | — | A `cancelled`, 7300 s; B `startup_failure`, 7200 s | — | none | — | — | runs, comments | the label `ci-retry` added to `#101`, then removed; then one comment holding the line ``CI-RETRY 1/3 at head `c6908ec13243` — `CI` (startup_failure, run 51516047172 — `labeled` event re-fired): …`` with its `ci-retry` event | `#101 ci-retry 1/3 — …` |
| acted-death-not-acted-again ⚖ | pr-board | — | A `cancelled`, 7300 s; B `startup_failure`, 7200 s | — | one, its `ts` 600 s before the clock (later than B's `updated_at`) | — | — | runs, comments | none | none |
| acted-death-still-dead-after-the-hour-refired ⚖ | pr-board | — | A `cancelled`, 11000 s; B `startup_failure`, 10900 s | — | two, the newest's `ts` 3600 s before the clock (later than B's `updated_at`) | — | — | runs, comments | the label `ci-retry` added to `#101`, then removed; then the update of that comment, holding the line ``CI-RETRY 3/3 at head `c6908ec13243` — `CI` (startup_failure, run 51516047172 — `labeled` event re-fired): …`` with its `ci-retry` event | `#101 ci-retry 3/3 — …` |
| died-again-rerun-2-of-3 | pr-board | — | A `cancelled`, 7300 s; B `failure`, 7200 s | one job, `failure`, its one step `cancelled` | one, its `ts` 10000 s before the clock (earlier than B's `updated_at`) | — | — | runs, jobs, comments | the re-run of B's failed jobs; then the update of that comment, holding the line ``CI-RETRY 2/3 at head `c6908ec13243` — `CI` (failure, run 51516047172 re-run): …`` with its `ci-retry` event | `#101 ci-retry 2/3 — …` |
| retries-exhausted | pr-board | — | A `cancelled`, 7300 s; B `failure`, 7200 s | one job, `failure`, its one step `cancelled` | three, the newest's `ts` 10000 s before the clock (earlier than B's `updated_at`) | — | — | runs, jobs, comments | none | `#101 ci-retry EXHAUSTED — 3 re-runs at head c6908ec13243 …` |
| run-in-flight-left | pr-board | — | A `success`; B `in_progress` | — | — | — | — | runs | none | none |
| breakered-not-asked | pr-board | `agent/arbitrate` | A `success`; B `cancelled`, 480 s | — | — | — | — | none | none | none |
| runs-unreadable-hold | pr-board | — | A `success`; B `cancelled`, 480 s | — | — | the runs read for `#101`'s head answers an error | — | runs (fails) | none | `#101 workflow runs unreadable — HOLDING, not re-run …` |
| rerun-refused | pr-board | — | A `cancelled`, 7300 s; B `failure`, 7200 s | one job, `failure`, its one step `cancelled` | none | the re-run of B's failed jobs fails: `gh` exits 1 | — | runs, jobs, comments | the re-run of B's failed jobs, refused; no comment | `#101 ci-retry: re-run of CI run 51516047172 REFUSED — human check` |
| leg-off | pr-board | — | A `success`; B `cancelled`, 480 s | — | — | — | `UPDATER_DEADRUN=0` | none | none | none |

⚖ `twin-cancelled-rerun`: three choices meet in this row. Under "any green run satisfies the group" the leg reads the runs and stops; under "a twin waits the hour" it stops at 480 s; under "failed jobs only" the write is the other call. The paragraphs **Which run is a candidate**, **When** and **The act** say why each lost. ⚖ `acted-death-not-acted-again` and `acted-death-still-dead-after-the-hour-refired`: the alternative fires the event again on every pass after the hour, as the old member does; a second alternative never fires it again, and leaves a workflow that does not listen to `labeled` dead with no line. The paragraph **The bound** says why the hour between two acts was taken.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-UPDATER-DEADRUN.md"

</details>
