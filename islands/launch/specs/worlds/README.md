# worlds/ — the states the launcher's rows run in

A **world** is a named fixture state: expected behaviour is a function of (launcher, world). The
launcher's worlds are the replay harness's ([`agents/replay/README.md` §The cleanup contract](../../../../agents/replay/README.md)),
named here so a row can say which one it runs in. Apart from the gateway seam, whose files live in
[`gateway/`](gateway/), the stack rows recorded into [`stacks/`](stacks/), and the GitHub worlds recorded into [`github/`](github/), this directory holds no world files of its own: each other world lives where its
fixture family keeps it, and this page is the index.

A launcher world has up to three halves, and a row names the halves its case varies:

- **a recorded GitHub state** — `world/gh/*.json` responses served by the `gh` stub, keyed by the
  invocation they answer (reads die when unrecorded, writes are recorded as actions); for a world
  recorded into the island, one JSON file per REST answer under [`github/`](github/), read by the strict
  reader ([§GitHub worlds recorded into the island](#github-worlds-recorded-into-the-island));
- **a launcher-variable state** — the shell variables the clause reads, set per row in
  `rows/<id>/vars.sh` (the stack row, argv flags, `STATS`, `ERR_CLASS`, …);
- **the gateway seam** — `curl` shadowed in the family's bridge: the POST body is the asserted
  request, the row's `GW_REPLY_HTTP` / `GW_REPLY_BODY` is the gateway's answer, a DELETE is a
  release.

## Recorded GitHub worlds

| world | lives in | what it is |
|---|---|---|
| `homelab-278-tree` | `agents/replay/fixtures/goal-ancestor/worlds/` | the goal #278 tree: a bucket child (#367) two hops below a funded `task/goal`, and a direct child (#291); the goal's title is `Goal: platform FU build-out — the designed-but-unbuilt blitz (FU-165 pilot)`, and its body has an `## Acceptance` section and no `## Goal` section |
| `circles-constructed-parents` | `agents/replay/fixtures/goal-ancestor/worlds/` | constructed circles parents, as the base holds them: the parent of circles#88 is #61 (no `task/goal` label, no `Budget:` line), and the parent read of #61 answers `null` (no parent); the parent of circles#90 and of #91 is #62 (no `task/goal` label, no `Budget:` line), and no parent read of #62 is recorded — the replay stub refuses that read, and the old launcher takes a refused parent read as no parent; the parent of circles#92 is #91 (no `task/goal` label, a `Budget:` line). The replay family's rows patch #62: one adds a `Budget:` line, one the `task/goal` label. No row of the island's pages runs in this world: the chains it was built for are stated by the rows of "A chain the row states" on [dispatch.md](../dispatch.md#launch-preflight-goal-budget), in `launcher-vars` |
| `gate-homelab-278` | `agents/replay/fixtures/goal-budget-gate/worlds/` | goal #278 with its children, their spend ledger and the `Budget:` line — the gate's base. No row of the island's pages runs in this world: the gate's rows on [dispatch.md](../dispatch.md#launch-preflight-goal-budget) state their goal state in `launcher-vars` |
| `gate-homelab-278-cross` | `agents/replay/fixtures/goal-budget-gate/worlds/` | the same goal with children in two repos (homelab#1001, homelab#1002, agent-runtime#81, agent-runtime#85); the world also records homelab#85 with its own spend, outside the goal's descendants. No row of the island's pages runs in this world: the gate's rows on [dispatch.md](../dispatch.md#launch-preflight-goal-budget) state their goal state in `launcher-vars` |
| `gate-homelab-278-no-ledger` | `agents/replay/fixtures/goal-budget-gate/worlds/` | `gate-homelab-278` with the ledger unreachable (the cap-sum fallback). No row of the island's pages runs in this world: the gate's rows on [dispatch.md](../dispatch.md#launch-preflight-goal-budget) state their goal state in `launcher-vars` |
| `issue-1175-fix-round` | `agents/replay/fixtures/context-prefetch/*/world/` | issue #1175 on `test-project` with comments, PR #42 (`fix/issue-1175-test`), its reviews, inline comments, check runs; each `context-prefetch/<case>` carries its own copy with its case's delta (the fixture dir name says which) |
| `agent-session-paginated-reviews` | `agents/replay/fixtures/agent-session-paginated-reviews/world/` | hand-written: the reviews answer of one PR (`foo/bar` #1) in two pages, all four by `Bot` users on 2026-09-08 — page 1 holds `reviewer1` (10:00) and `reviewer2` (11:00), page 2 holds `reviewer3` (12:00, `CHANGES_REQUESTED`, the newest) and `reviewer4` (09:00, the oldest) — and an empty inline-comment list; it holds no PR read and no comment list |
| `ci-red-base` | `agents/replay/fixtures/ci-failure-run-select/ci-failure-run-select/worlds/base/` | a fix branch with one run concluded `failure` and a newer skipped run (constructed — its `provenance.yaml` says so) |
| `fu042-guard-a` | `agents/replay/fixtures/fu042-guard-a/fu042-guard-a/world/` | one open-PR list (#366, #400, #401, #402) read for issues #344, #351, #352 and #353: a prose mention, a closing link, a mid-word mention, two closing links |
| `major-arm-guard-ordinary` | `agents/replay/fixtures/major-arm-guard-ordinary/world/` | the work branch's open-PR list: one PR (#1516), labelled `agent/review` and not `major`, with auto-merge armed |
| `major-arm-guard-armed-major` | `agents/replay/fixtures/major-arm-guard-armed-major/world/` | the work branch's open-PR list: one PR (#2070), labelled `dependencies` and `major`, with auto-merge armed |
| `major-arm-guard-unarmed-major` | `agents/replay/fixtures/major-arm-guard-unarmed-major/world/` | the work branch's open-PR list: one PR (#2033), labelled `dependencies`, `major` and `agent/in-progress`, with `autoMergeRequest` `null` |
| `major-arm-guard-unreadable` | `agents/replay/fixtures/major-arm-guard-unreadable/` (it has no `world/` directory: its `fixture.yaml` sets `STUB_GH=fail`) | no list is recorded: the open-PR list read fails |

## GitHub worlds recorded into the island

Each world is a directory under [`github/`](github/): one JSON file per REST answer, recorded whole from a public repo, and a `provenance.json` that says when and how it was recorded and which call each file answers. The strict reader (`islands/launch/tests/gh_worlds.py`) answers only a call the provenance names; any other call is an error, never a default.

A world is recorded by [`scripts/record_gh_world.py`](../../scripts/record_gh_world.py) `<world> <path> [<path> …]`, each `<path>` a REST path that starts `/repos/<owner>/<repo>/`. The recorder reads the repo first and refuses one GitHub does not report as public. It makes each read once, with `gh api`, and writes the answer byte for byte, one file per read; `provenance.json` holds each file's SHA-256. It refuses, and writes nothing, when a read fails, when an answer is not JSON, when a list answer fills its `per_page` (it may be cut), when an answer holds a GitHub token, and when the world already exists: a world is never recorded over, and never edited by hand. `homelab-1622-issue` and `homelab-278-parents` were recorded before the recorder existed: island intake made their reads, and the issues that added them carried the answers (#4056, #4190).

| world | what it is |
|---|---|
| `homelab-1622-issue` | homelab#1622 (closed, label `agent-fix`, title `fleet-strike: error_class=unknown`) and its two comments, in the answer's order — `homelab-agents-1234[bot]` (`Bot` / `CONTRIBUTOR`, created `2026-09-13T15:06:24Z`) and `RasmusSoot` (`User` / `COLLABORATOR`, created `2026-09-13T21:22:16Z`): the issue half of a dispatch, the issue read and the comments read |
| `homelab-278-parents` | the parent reads of the goal #278 tree, recorded 2026-12-06: the parent of homelab#367 is the bucket #295 (no label, no machine block); the parent of #295 and of homelab#291 is the goal #278 (title `Goal: platform FU build-out — the designed-but-unbuilt blitz (FU-165 pilot)`; labels `agent-fix`, `task/goal`, `goal/validated`; a `Budget: 60` line; an `## Acceptance` section and no `## Goal` section) — the issue-tree half of a goal child's dispatch |
| `homelab-4193-fix-round` | one fix round of `teststuffstash/homelab`, recorded with the recorder after its PR merged: issue #4191 (closed) with its comments, and PR #4193 (`fix/issue-4191-extra-specs` into `master`, merged, opened by `homelab-agents-1234[bot]`) with its 2 commits, its 4 reviews, an empty inline-comment list and the PR conversation's comments. The reviews are all by `Bot` users, on 2026-12-06, in the answer's order, oldest first: `DISMISSED` (05:56:04Z), `CHANGES_REQUESTED` (05:59:23Z), `APPROVED` (06:12:05Z), `APPROVED` (06:15:18Z). The issue's 5 comments are all by `Bot` users, on the same day: two by `homelab-intake[bot]` (`NONE`; 05:35:54Z and 05:36:03Z) and three by `homelab-agents-1234[bot]` (`CONTRIBUTOR`; 05:49:43Z, 06:06:30Z and 06:15:59Z). The PR conversation's 2 comments are by `homelab-agents-1234[bot]` (`Bot` / `CONTRIBUTOR`; 05:54:00Z and 06:06:32Z). A `Bot` / `CONTRIBUTOR` comment that starts `ARBITRATE:` is on the issue (06:06:30Z) and on the PR conversation (06:06:32Z), and no other comment starts so. It holds no compare read, no check runs and no open-PR list — the PR half of a fix round, with the issue half of the same dispatch |
| `homelab-open-prs` | the open-PR list of `teststuffstash/homelab`: the one answer of `GET /repos/teststuffstash/homelab/pulls?state=open&per_page=100`, recorded with the recorder at the time its `provenance.json` gives — every PR that was open then, each whole (its number, body, head and base branch, labels, `auto_merge` and `draft` among its fields), on one page. It holds 4 PRs, all into `master` and none labelled: #4226 (head branch `fix/issue-4222-fix-round-items`, opened by `homelab-agents-1234[bot]`, not a draft, `auto_merge` set), whose body says `Refs #4222` and then `Fixes #4222` (inside a code span, in a sentence that calls the link withheld); and three drafts opened by `RasmusSoot`, each with `auto_merge` `null` — #3147 (`spike/agent-loop-subcut`), #3056 (`fix/class6-kubernetes-1-37`), whose body says `Refs FU-319, FU-258, #1988.`, and #2798 (`exp/kargo-kind`). The `Fixes #4222` of #4226 is the list's only closing keyword before an issue number |
| `homelab-3147-ci-red` | a red PR head of `teststuffstash/homelab`, recorded with the recorder at the time its `provenance.json` gives: PR #3147 (open, a draft, `spike/agent-loop-subcut` into `master`, opened by `RasmusSoot`; its head commit is `dd452d85`), and four reads about that head. The head commit's 2 check runs: `ci` (`completed`, `failure`) and `approve / approve` (`completed`, `skipped`). The branch's run list, 10 runs on one page, all `completed`, newest first: for the head commit a `CI` run concluded `failure` (id 42514820511, created 2026-11-08T19:23:42Z) and, two seconds older, a `renovate-approve` run concluded `skipped` (id 42514817988); below them the runs of four earlier commits, a `renovate-approve` run concluded `skipped` beside each `CI` run — `CI` concluded `failure` (`f0d7d45f`), `failure` (`f07fd57d`, created in the same second as its `renovate-approve` run, which the list puts first), `cancelled` (`5dcbee8c`) and `success` (`c440d6ee`). The jobs of the failing run 42514820511: one job, `ci`, concluded `failure`, whose one failed step is step 38, `shellcheck-lint (devbox run shellcheck-lint)`. The annotations of the failing check run: two, both of level `failure`. It holds no log (a log is text, and the recorder records JSON answers only), and no issue, review or comment — the CI half of a fix round |
| `homelab-3480-sub-issues` | the sub-issue reads of the goal #3480 tree of `teststuffstash/homelab`, recorded with the recorder at the time its `provenance.json` gives: 11 answers of `GET /repos/teststuffstash/homelab/issues/<n>/sub_issues?per_page=100`, one for the goal and one for each descendant. The goal's answer holds 8 items, in this order: #3483, #3484, #3485, #3486, #3408, #3780, #3795 and #3799. #3483's answer holds one item, #3792, and #3408's one item, #3791. Every other answer is an empty list. Every item is of `teststuffstash/homelab`. #3780 is open with no label. Every other item is closed: #3791 and #3792 are labelled `agent-fix`, `agent/done` and `task/fix`, and the rest `agent-fix`, `agent/done` and `task/build`. It holds no parent read, no ledger and no issue body read on its own — the issue-tree half of a goal's budget gate, read downward |
| `homelab-snippets-pin` | the contents read of the pin file of `teststuffstash/homelab`, recorded with the recorder at the time its `provenance.json` gives: the one answer of `GET /repos/teststuffstash/homelab/contents/gateway/scripts/lib/snippets.sh?ref=4906c99ceafc07312a01aa9b40f06fb1690cb921`, a JSON object of `type` `file` and `encoding` `base64` whose `content` decodes to the file's text, which has the line `SNIPPETS_WHEEL=https://github.com/teststuffstash/allure-behavior-snippets/releases/download/v0.6.9/allure_behavior_snippets-0.6.9-py3-none-any.whl`. It holds no other file and no registry answer — the pin half of the card's two reads |

## Launcher-variable worlds

| world | what it fixes |
|---|---|
| `launcher-vars` | no recorded API state — the row's whole condition is in `rows/<id>/vars.sh` and the `env` column. The default world of every gateway-seam and outcome row. |
| `stack-platform` | [`stacks/stack-platform.json`](stacks/stack-platform.json): the `platform` row of `agents/stacks.json` recorded whole, with the commit it was read at, and `AGENT_GATEWAY=sessions` — a stack of the `/sessions` set. The world holds no pod: a row in it that names a pod states that pod's phase itself, as its own input |
| `stack-other` | `launcher-vars` with a stack row outside the `/sessions` set — the old path; the island builds no case in it (Goal #3480 pin 6) |

## The gateway seam

| world | what the shadowed gateway answers |
|---|---|
| `gw-dispatch-bound` | 200 `dispatch` with `session.id`, `rail`, `harness`, `model`, `env_keys`, `pull_url` and no credential — the shape of [`gateway/specs/use-cases/uc-1/bind-response.json`](../../../../gateway/specs/use-cases/uc-1/bind-response.json) |
| `gw-dispatch-unbound` | 200 `dispatch` with `session.token` and an `env` map (the unbound lane's shape) |
| `gw-defer` | 200 `defer` with a `reason` and `retry_after_s` |
| `gw-error` | a non-200 (503 `tokenreview-transient`, or the status and error code a row states, in the same envelope), or no answer (unreachable); it also stands for a report that is not accepted |
| `gw-list` | 200 with `sessions`: one whole session row (`GET /sessions?task=`), active and bound — the list a late report reads ([LAUNCH-OUTCOME-GATEWAY](../outcome.md#launch-outcome-gateway)) |
| `gw-outcome-strike` | `POST /sessions/{id}/outcome` answers 200, a counted strike (the file holds `harness-death`, scope `model`; a row that reports another class reads the same answer with that class and its supplier scope) |
| `gw-outcome-uncounted` | 200, the outcome stored and `strike: null`, as after a relayed 429 |
| `gw-outcome-clean` | 200, class `clean`, `strike: null` |

The seam's answers are hand-written, not recorded from a live gateway, and each file's `body` is
validated in the gate against the supplier's schema
([`sessions.schema.json`](../../../../gateway/specs/endpoints/sessions.schema.json)): `post.dispatch_bound`,
`post.dispatch`, `post.defer`, `list.output`, `outcome.output`, and the error envelope of `errors.tokenreview-transient`. Requests will be
validated by the cases #3484 builds.
