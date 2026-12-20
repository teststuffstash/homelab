# worlds/ — the named states the scan's rows run in

A **world** is a named fixture state: expected behaviour is a function of (system, world), so a
row that does not name its world is lying by omission. For this island a world is a set of
**recorded or constructed answers** the replay stubs serve — `gh` (issue/PR lists, views, REST
endpoints) and `kubectl` (pods, workflows) — plus, where a row varies it, an **env condition**
(a stub failure injection, a knob). The replay worlds — the registry and family worlds tabled below — live where the harness keeps
them; nothing of them is copied here. Mechanism: [agents/replay/README.md](../../../../agents/replay/README.md) (§The cleanup
contract, moves 1–2: named registry worlds, table mode, `patches/*.jq` that must change the
base). Terms: [../glossary.md](../glossary.md), [docs/glossary.md](../../../../docs/glossary.md).

## Recorded worlds (`worlds/<name>/` — here)

A **recorded world** is a directory beside this page holding the whole answer of each GitHub read a
surface makes, one file per read, as `gh` printed it: no field removed. Its `provenance.yaml` names
the repo, the item numbers, each read (the `gh` argv, REST path included), the recording time and
the recorder's commit. The recorder is
[`scripts/record_world.py`](../../scripts/record_world.py); a world is re-recorded, never hand-edited. A read a surface starts to make after a world was recorded is added by the recorder (`--add`) for the world's recorded items, for the issues the command names (`--add issue-reads`, `--add source-issue`), or for `master` when the read is of a base's head, with its own recording time and recorder commit in `provenance.yaml`; the reads already recorded are not performed again.

- **Public repos only, no credential.** The recorder reads the repo's visibility first and refuses a
  repo GitHub reports as private. A world holds response bodies only: no request or response
  header, no token.
- **A write is never recorded by performing it.** Each write the surface issues is declared in
  `provenance.yaml` and answered by a hand-written file, `writes/<op>.<status>.json`. Each answer
  validates against that operation's response schema, extracted from GitHub's published REST
  description into `schemas/<op>.<status>.json`; `provenance.yaml` names the description's commit.
  `gh pr merge --auto` prints no JSON: its answer is an exit status. A world that declares no write has no `schemas/` and no `writes/` directory, and its `provenance.yaml` names no description.
- **A row's state is the recorded answer with the row's cells applied as value overrides.** An
  override changes the value of a field that exists, or adds a list element copied from a recorded
  element of the same list. ⚖ Where the world records a list empty, an override may fill it with copies of recorded elements of the same list of another item of that world — the same field of the same read, made for another pull request or issue (on `pr-board`: #3557's label as a label of #3147, #3557's reviews in #3147's commit and review probe and in #3147's entry of the open list); the alternative waits for a recording of an item whose own list holds an element, which needs such a pull request to be open on the day of the recording. It never removes a field. A row's fault is apart from its overrides: it replaces the answer of one read — the read fails, answers text that is not JSON, or answers without one named field — or of one write: the write fails, or answers a hand-written error answer the world holds for its operation.
- **Reading is strict on both sides.** The world answers only a read it holds: an unrecorded read
  fails the case. A component that reads an answer lacking a field its page's schema requires
  treats the answer as unreadable and issues no write; it never substitutes a default.
- **Two recorded worlds of one repository are served to one run together** when a surface makes the reads of both: each read is answered by the world that recorded it, a read both worlds hold is refused before the run, and an override or a fault names the second world's answer file as `<world>/<file>`. A write is answered by the world that declares its operation, a fault on a write names that operation, and an operation both worlds declare is refused before the run.

| world | what it is | used by |
|---|---|---|
| `pr-handoff` | one pull request of `teststuffstash/homelab` (#3344) as the major handoff reads it, recorded whole | SCAN-HANDOFF-GATE, SCAN-HANDOFF-ARM (from child 3 of the Goal) |
| `pr-board` | the open pull requests of `teststuffstash/homelab` as the updater and the review reflex read them, with the per-PR reads (the reflex's: the commit and review probe, the pull-commits read, the pull read, the last-edited read, the body-edits read), the check runs read and the status read of the heads of #3557 and #3147, the check runs of `master`'s head and the branch rules of `master`, recorded whole, the issue read of #3491, the source issue #3557's body names, and its comments read, three comments, and the comments read of #3557, an empty list, and of #3147, one comment; it declares eight writes: seven are each answered by a hand-written file for each status named — the update of a pull request's branch (`update-branch`, 202 and 422), the create of a label (`create-label`, 201 and 422), the add of labels (`add-labels`, 200), the remove of a label (`remove-label`, 200 and 404), the update of a pull request (`update-pull`, 200), the create of a comment (`create-comment`, 201 and 403) and the update of a comment (`update-comment`, 200) — and the auto-merge of a pull request (`pr-merge-auto`) is answered by its exit status, 0, with no file | SCAN-UPDATER-PICK, -UNSTRAND, -CONFLICT, -RENOVATE (from child 4 of the Goal); SCAN-REFLEX-PICK, -BREAKER, -REARM; SCAN-CLAUSE-PR (`#### What does the changes-requested entry print for a pull request?`, `#### What does the merge-conflict entry print for a pull request?`, `#### Does a live worker or an item session hold a pull request's unit?`, `#### Does a blocked source issue hold a pull request's unit?`, `#### Does a blocked-on marker hold a pull request's unit?`, `#### Does an unchanged state hold a merge-conflict unit?`, `#### Does a no-op round hold a changes-requested unit?`, `#### What does the escalation write for a no-op round?`, `#### What does the Renovate rebase tick do for a pull request in conflict?` and `#### What does the unarmed-major entry print for a pull request?`); SCAN-LANE-WALK (`#### What does one pass print?`, `#### What does one pass print for a worker pull request with CHANGES_REQUESTED?`, `#### What does one pass print for a worker pull request in conflict?`, `#### What does one pass write for a no-op round?` and `#### What does one pass write for a Renovate pull request in conflict?`, with `issue-board`) |
| `pr-merges` | the commits of one pull request of `teststuffstash/homelab` (#3615) as the PR view and the pull-commits read list them, recorded whole: hand-titled two-parent merges beside GitHub-titled ones | the [merge commit](../glossary.md#merge-commit) definition's wire fact; no row |
| `goal-checkpoint` | Goal #3118 of `teststuffstash/homelab` and its assembly pull request #3270 as the checkpoint decision reads them, recorded whole after the pull request merged, with the comments read of #3270, which holds ten `state-fp:goal-checkpoint-b:` markers, none of them the marker for #3270, and three `state-fp:assembly-cr:` markers — with one `state-fp:merge-conflict:` marker, fourteen `state-fp` markers in its 19 comments — and with the comments read of #3118, six comments, none of which has a line starting `blocked-on: ` or holds a `state-fp` marker; a row's open assembly pull request is a derived element of the recorded open list | SCAN-CLAUSE-GOAL, the trigger (b) hold (from child 2 of the Goal), SCAN-GH-ONE-BLOCK (the issue read), SCAN-GH-MARKERS (the comments reads of #3118 and #3270) |
| `issue-board` | the open issues and open pull requests of `teststuffstash/homelab` as the scan pass reads them, with the comments and events of issues #3448 and #3461, recorded whole, and the issue read and the dependency read of #3887 and of #3448 | SCAN-CLAUSE-OWNERSHIP, SCAN-CLAUSE-QUEUED, SCAN-HOLD-TRANSIENT (the footprint overlap, the item session, the WIP ceiling, the per-base PR cap), SCAN-HOLD-STRUCTURAL (`#### Does a structural set hold a queued unit?`), SCAN-CLAUSE-PHANTOM (`#### What does the clause's entry print for an in-progress issue?`), SCAN-LANE-WALK (its five pass tables with `pr-board`) |

## Recorded kube worlds

A recorded kube world holds the whole answer of each `kubectl` read, one file per read, as `kubectl -o json` printed it, recorded by `scripts/record_kube_world.py`: from namespace `homelab` by a ride (the namespace a ride reads), from namespace `platform-agents` by the seat (a ride cannot read it). At recording every container `env[].value`, `args[]` and `command[]` string is blanked, the field kept; so is a pod's `kubectl.kubernetes.io/last-applied-configuration` annotation, which repeats the manifest with its values. A read is the same read when its verb, resource, namespace, selectors and output format are the same, in any flag order. A world is re-recorded, never hand-edited; a row's state is the recorded answer with the row's cells applied as value overrides; reading is strict on both sides, as for a GitHub world. A write is never performed. A world declares each write its surface issues, and each `kubectl wait`, which writes nothing but which no recording answers, in `provenance.yaml` (`writes`: an `op` name, the `kubectl` argv with `{name}` standing for the object's name, alone or inside a word such as `pod/{name}`, and the exit status that answers it). The fake answers a declared write with that exit status and prints nothing; it records the call, with what a `create -f -` was given on standard input; it applies nothing, so a later read answers as recorded. A write a world does not declare fails the case. The recorder writes the declarations (`--add writes`) as the last block of `provenance.yaml`, replacing the block it finds there, without performing a read.

| world | what it is | used by |
|---|---|---|
| `kube-workers` | the non-terminal `app=agent-session` pods of namespace `homelab` while one ride ran (the ride that recorded it), as the scan lists them, recorded whole | `dispatch#SCAN-DISPATCH-ITEM`; `dispatch#SCAN-DISPATCH-RERUN` (`#### Which item does a no-op re-run carry?`); SCAN-HOLD-TRANSIENT (`#### What does the facts file hold?`, with `kube-sessions`; the table `#### Is a worker live?` keeps constructed state) |
| `kube-sessions` | the `app=agent-coordinator` pods of namespace `platform-agents` (item session pods and the janitor), all of them and then the non-terminal ones, recorded from the seat while one item session ran, recorded whole; it declares two writes, the create of a pod from standard input and the delete of a pod by name, and the wait for a pod to be Ready (`wait-ready`) | `dispatch#SCAN-DISPATCH-ATOMIC` (the launcher's rows); `signals#SCAN-SIGNAL-DISPATCH` (`#### What does the launcher push for its spin-up?`, with `push-scan`); SCAN-HOLD-TRANSIENT (`#### What does the facts file hold?`, with `kube-workers`); no row yet of the rendered pod, SCAN-DISPATCH-ADMISSION and the `--launch` pod of SCAN-DISPATCH-RERUN (#3890) |
| `kube-workflows` | the Argo Workflow objects of namespace `platform-agents` (the scan, review and probe workflows: cron-fired and Sensor-fired), as one list read, recorded from the seat, recorded whole; beyond the pod fields, each template's `script.source`, `podSpecPatch`, `resource.manifest` and the stored template copies are blanked, and parameter values are kept (stack, repo and item names of this public repo) | SCAN-SIGNAL-DISPATCH |
| `kube-reviewers` | the non-terminal `app=agent-reviewer` pods of namespace `platform-agents` (reviewer pods, labelled `project` and `pr`), as the review reflex's run lists them, recorded from the seat while one review ran, recorded whole; it declares one write, the reap of finished reviewer pods (`reap-finished`) | `review-reflex#SCAN-REFLEX-RUN` (Goal #4140) |

## Recorded pushgateway worlds

A recorded pushgateway world holds the answer of the pushgateway's `GET /metrics`, the Prometheus text exposition, recorded by `scripts/record_push_world.py`. The pushgateway serves every stack's groups in one answer, and some of those stacks' repositories are private, so the recorder keeps only the sample lines of the jobs its `provenance.yaml` names under `kept`, and of those only the lines that name the stack `kept` names (by `namespace` or by `project`) and no other `repo`; a line that names no stack is dropped; a kept line is kept byte for byte. A row's state is the recorded answer with the row's cells applied as value overrides: a sample's value changed, or a sample added as a copy of a recorded one with label values changed; no sample is removed. A push (`POST` or `PUT` to `/metrics/job/<job>/…` for a job the world declares) is never performed: the fake answers `200` with an empty body, records the request, and does not apply it. Reading is strict: any other request fails the case. A world is re-recorded, never hand-edited.

| world | what it is | used by |
|---|---|---|
| `push-scan` | the groups `agent_scan_phase` and `agent_board` of namespace `platform-agents` and the `agent_dispatch_phase` groups of project `homelab`, as the pushgateway served them in one `GET /metrics` | SCAN-SIGNAL-PHASE, SCAN-SIGNAL-CLASS, SCAN-SIGNAL-DISPATCH |

## Registry worlds (shared by name — `agents/replay/worlds/`)

| world | what it is | used by |
|---|---|---|
| `circles-29-tree` | the live circles Goal #29 tree as recorded 2026-08-07..09 (reconstructed provenance): the goal, its children, post-launch shapes, merged-PR bodies, the ledger scrape | [SCAN-CLAUSE-GOAL](../scan-decision.md#scan-clause-goal) (`harvest` rows), [SCAN-CLAUSE-PHANTOM](../scan-decision.md#scan-clause-phantom) (`c4c5-*`) |

## Family worlds (fixture-local `worlds/<name>/`, named in `rows.psv`)

| world | family | what it fixes |
|---|---|---|
| `board` | `updater` | one repo, CLEAN base: `#90` armed ∧ CLEAN, `#91` un-armed ∧ BEHIND — the armed-only witness; every PR carries `baseRefName` |
| `base` | `c9-rearm` | worker-authored PRs on master/`goal/**`, one un-armed, one witness |
| `approved` / `recorded-738` | `major-handoff` | oracle-fleet#738 with the bot's APPROVED at head carrying the four headings / as recorded live with `reviews: []` (2026-09-25) |
| `agent-runtime-guarded`, `agent-runtime-guarded-large`, `oracle-fleet-none` | `scan-guarded` | a remote repo's guard declaration as its `ci.yaml` serves it through the API / a large file / no declaration |
| `oracle-fleet` | `classify-touches-repo` | a remote repository's `CODEOWNERS` as the API serves it: one entry, owning `.agents/` |
| `doorbell/<case>` (`collapse`, `switchboard-capacity`, `switchboard-fanout`, `switchboard-routed`, `switchboard-unit`, `fanout`) | `doorbell` | per case, the ring, the pending `coordinate*` workflow list and the `stacks.json` mirror, as the row's cells state them |
| `unit-fast-path-author`, `unit-fast-path-blocked-on`, `fu143-fast-path-goal-head` | the family of the same name | one recorded PR view, as the row's state cell states it |
| `session-belt/fast-path`, `session-belt/fast-path-probe-fail` | `session-belt` | the PR view and the answer of the item session pod probe, as the row's state cell states them |
| `state-fp`, `merge-conflict/debounced`, `unarmed-major/debounced`, `unarmed-major/content-push-rearms`, `ci-red-rounds-two-channels/ci-red-rerun-wake-dispatch`, `assembly-cr-debounced` | the family of the same name (the part before the `/`) | one recorded PR view and its comment timeline, as the row's state cell states them |
| `changes-requested/<case>` (`dispatched`, `blocked-held`, `reviewable-again-held`, `body-edit-held`, `body-edit-specs-reviewer-held`), `merge-conflict/<case>` (`clause`, `null-author`, `source-issue-blocked`), `cr-merge-conflict-deadlock/<case>` (`merge-conflict-side`, `changes-requested-side`), `unarmed-major/<case>` (`cr-emits`, `automerge-red-emits`, `automerge-green-skips`, `deps-review-rides-exhausted`), `unowned-pr-backstop/deps-review-unarmed-old` | the family of the same name (the part before the `/`) | per case, one recorded PR list, as the row's `PR state` cell states it — in a `cr-merge-conflict-deadlock` case a list of several pull requests, one to a row, with the view of each pull request the old member reads and the last-edited answer of each; each of `changes-requested/dispatched`, `changes-requested/reviewable-again-held`, `changes-requested/body-edit-held` and `changes-requested/body-edit-specs-reviewer-held` also holds the view of each pull request of its list the old member reads and the last-edited answer of each; `merge-conflict/source-issue-blocked` also holds the open issue list, in which the pull request's source issue carries `agent/blocked`, and `unarmed-major/deps-review-rides-exhausted` the pull request's view, whose comments hold the five `state-fp:unarmed-major:` markers of its recorded rides |
| `done-phantom-belt`; `c4c5-ambig-decidable/<case>` (`strike-resumable`, `strike-no-resumable`, `no-strike`, `goal-abandoned-branch`, `goal-own-head-merged`) | `done-phantom-belt`; `c4c5-ambig-decidable` | a closed issue still wearing a stale lifecycle label, with a merged PR that strongly links it / goal child #329 with no open PR: its strike comments, the merged PRs and the refs, as the row's cells state them |
| `fleet-fault-unlatch-<case>` (`cause-closed-green`, `cause-open`, `no-marker`, `probe-fail`, `issue-no-pr-list-unreadable`) | the family of the same name | an `agent/error` issue, its fleet-fault marker and the cause's state, as the row's cell states them |
| `c4c5-pod-liveness/<case>` (`both-issues`, `probe-fail`) | `c4c5-pod-liveness` | two `agent/in-progress` issues with no open PR, #100 with a live worker pod and #101 without / the same board with the worker pod read failing |
| `arbitrate/<case>` (`no-op-after-directive-cr-first`, `no-op-after-directive-cr-rerun-spent`) | `arbitrate` | a CHANGES_REQUESTED pull request with an `ARBITRATE:` directive and one no-op round after it, without / with the `kind=noop-rerun` event already written, as the row's state cell states it |
| `coordinator-pick-rail/<case>` (`anthropic`, `go`, `go-goal-lane`, `both`) | `coordinator-pick-rail` | per case, a stub of `subscription-latch.sh` that answers as the row's `latch` cell states; no stack is placed by the case |
| `reflex-tick/<case>` (`proceed`, `skip`) | `reflex-tick` | per case, a stub of `subscription-latch.sh` that answers `--pick-rail` as the row's `latch` cell states |
| `decorrelate-resolution/<case>` (`served-model`, `no-model`, `empty-report`, `malformed-json`) | `decorrelate-resolution` | per case, the old proxy's answer to `GET /report/latest`, as the row's `/report/latest` answer cell states it |
| `verdict` / `inert` | `c4c5-infeasible` | an `AGENT_INFEASIBLE:` line as the first characters of a comment / quoted mid-body, in each on #66, an `agent/in-progress` issue with no worker pod and no open pull request |
| `line1` | `blocked-on-anchor` | a `blocked-on:` marker on the ruling comment's first line |
| `open-pre`, `terminal` | `goal` | an open Goal before its checkpoint with bare / dispositioned members, its findings store and any other queued Goal as the row's cells state them / a closed Goal |
| `homelab-278-tree`, `circles-constructed-parents` | `goal-ancestor` | a recorded deep tree (Goal #278) / constructed parent chains with and without `Budget:` |
| `deep-sprout`, `master-inert` | `harvest` | a sprout several levels below its Goal / a master-lane PR with no Goal ancestor |
| `pair`, `across`, `spread`, `unknown`, `keyclass`, `noprovider`, `mixed-provider`, `mixed-model` | `fleet-reader-rekey` | `AGENT_STRIKE` populations: one (model, provider) pair / one model across providers / spread across both / unattributed / key-class / no provider / mixed |
| the clause-coverage world | `clause-coverage` | one issue per enumerated state, `#80`–`#88` (queued, queued-goal, in-progress, review, review-no-fix, review-frozen, blocked, error, done) |
| (none — env only) | `scan-lane-walk`, `queued-body-tsv`, `reflex-breaker`, `live-worker-pod` | the row's `env` (`ROW=…`, `IN_V_HEAD=…`) constructs the state inside the bridge |

The rows `doorbell/<case>`, `unit-fast-path-author` …, `session-belt/fast-path` …, `state-fp` …, `changes-requested/<case>` …, `done-phantom-belt` …, `fleet-fault-unlatch-<case>`, `arbitrate/<case>`, `coordinator-pick-rail/<case>`, `reflex-tick/<case>` and `decorrelate-resolution/<case>` describe each world by its row's cells: unverified — expected to hold nothing the row's cells leave unsaid.

## Env conditions (cross-cutting)

| condition | meaning |
|---|---|
| `STUB_GH=fail`, `STUB_GH_<call-slug>=fail` | that `gh` call fails (rule #6 rows: an unreadable probe never becomes a write) |
| `STUB_GH_GRAPHQL=drained` | every GraphQL mutation fails "API rate limit already exceeded for installation …" while REST serves — the FU-290 drain shape; label writes must still land ([SCAN-GH-LABELS](../github-grammar.md#scan-gh-labels)) |
| `STUB_KUBECTL=fail` | the pod/workflow read fails |
| `UPDATER_MERGE_READY_ONLY=0` | the pre-#1452 updater pick, kept for the L-scenario comparison |
