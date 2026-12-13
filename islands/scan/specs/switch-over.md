---
id: IF-SCAN-SWITCH-OVER
use-cases: []
schema: switch-over.schema.json
---
# The switch-over — which member runs in production, and what each run reports

*Which implementation ran a member, and did it err?* An entry point per member under
`islands/scan/bin/` takes the arguments of the old code it replaces and starts either the island's member
(the updater: [updater.md](updater.md); the major handoff: [major-handoff.md](major-handoff.md); each other member: the page its bullet in SCAN-SWITCH-SELECT names) or that old code, chosen by one flag. Each
run is reported to the Pushgateway, so the series present name the member that ran last. Terms:
[glossary.md](glossary.md) — the [entry point](glossary.md#entry-point) and a run that [erred](glossary.md#erred).

## Interface — the machine half

**[`switch-over.schema.json`](switch-over.schema.json)** holds the invocation of each entry point, the flag,
the two variables a test sets, and the `scan_island_member` family.

| Requirement | Governs (schema) | What it pins | Status |
|---|---|---|---|
| [SCAN-SWITCH-SELECT](#scan-switch-select) | `entry`, `flag` | an entry point runs the island's member, or the old script when `SCAN_ISLAND_FALLBACK` selects it; arguments, output and exit code pass through | 🚧 WIP → #3874 — rule-labelled tests in islands/scan/tests/test_switch.py; no evidence publisher for this root · ⚑ gap (2026-11-30, PR #3900 → work #3448): no recorded world — the selected member is a stand-in process |
| [SCAN-SWITCH-REPORT](#scan-switch-report) | `scan_island_member`, `test_seams` | each run is pushed to the Pushgateway — which member ran, its exit code, whether it erred; `ScanIslandMemberErred` fires on a new member that errs for 45 minutes | 🚧 WIP → #3874 — rule-labelled tests in islands/scan/tests/test_switch.py; the alert's rows are proven by argocd/resources/pushgateway/scan-island-member.promtool-test; no evidence publisher for this root · ⚑ gap (2026-11-30, PR #3900 → work #3448): no recorded Pushgateway world — its answer is a stand-in status |

### SCAN-SWITCH-SELECT

World: none recorded.

- An entry point takes the arguments of the script it replaces — the signals' entry point and the dispatch entry point, whose old code is functions or lines of another script, each take their member's own (the next two bullets) — and hands them to the selected member unchanged.
- The signals' entry point is `signals.sh <phase|dispatch|board> [args…]`, member name `signals`, with the arguments of `python3 -m scan_island.signals` ([signals.md](signals.md)); its old code is three function bodies of `agents/coordinator-scan.sh` (the blocks `scan-phase`, `item-class`, `dispatch-phase`), with no argv to keep. Its member is `python3 -m scan_island.signals`. It has no old script: with the old code selected it starts nothing and exits 0. Its caller is every coordinate scan: each of the three blocks asks `scan_island_impl` of `islands/scan/bin/member.sh` — which prints `new` or `old` by the flag's rules (the bullet on `SCAN_ISLAND_FALLBACK` below), and which the entry point itself uses — and calls the entry point when it prints `new`, its own old body otherwise (unverified — expected to hold; no row on this page runs the caller: the blocks are pinned by the replay family `signals-switch`). ⚖ Its exit 2 (arguments that do not parse) counts as erred: a caller bug that pushes nothing; the alternative hides it.
- The dispatch entry point is `dispatch.sh <create> [args…]`, member name `dispatch`, with the arguments of `python3 -m scan_island.dispatch` ([dispatch.md](dispatch.md)); its old code is the item gate and the item create of `agents/coordinator-session.sh` (the function of the block `session-atomic-gate`, and the create pipe of the block `coordinator-pod-manifest`), with no argv to keep. Its member is `python3 -m scan_island.dispatch`. It has no old script: with the old code selected it starts nothing and exits 0. Its caller is the launcher of an item session in a pod (`agents/coordinator-session.sh --item …` with no kubeconfig flag): it asks `scan_island_impl`, and when that prints `new` it skips its own gate, renders its manifest to a JSON file with `kubectl create --dry-run=client -o json` and calls `dispatch.sh create --item "<item>" --loop-ns <ns> --manifest <file>`, exiting with the entry point's exit code when that is not 0; otherwise it runs its own gate and create (unverified — expected to hold; no row on this page runs the caller). ⚖ Its exit 3 (a live same-key pod, or a create that fails: [SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)) does not count as erred: it is the gate's answer to a lost race; the alternative fires the alert on every refused dispatch. Its exits 2 (an item or manifest refused) and 4 (the session-pod read failed) count as erred (its exit 2 has no row: unverified — expected to hold).
- `SCAN_ISLAND_FALLBACK` unset or empty takes the default, the line `SCAN_ISLAND_FALLBACK_DEFAULT=0` of `islands/scan/bin/member.sh`. The value `0` selects the island's member. ⚖ Any other value selects the old script — a caller that sets the flag wants the fallback, so a mistyped value falls back; the alternative, only `1`, runs the new member on a typo. A default line changed to `1` selects the old script for every caller that sets nothing (unverified — expected to hold; no row edits the file).
- The updater's entry point is `update-pr-branch.sh`, member name `updater`; the major handoff's is `major-handoff.sh`, member name `major-handoff`. The island's member is `python3 -m scan_island.updater` / `python3 -m scan_island.major_handoff` with `islands/scan/src` of the entry point's own checkout on `PYTHONPATH`; the old script is `bash agents/update-pr-branch.sh` / `bash agents/major-handoff.sh` of the same checkout. Both are found from the entry point's own location, never from the working directory (unverified — expected to hold; no row runs from another directory).
- Before the member starts, the entry point prints one line on stderr: `scan-island: member=<name> impl=<new|old>`, where `<name>` is the member's name: `updater`, `major-handoff`, or the name its own bullet in this section gives. It prints nothing on stdout (unverified — expected to hold).
- The member's stdout and stderr reach the caller unchanged (unverified — expected to hold; the stand-in prints nothing), and the entry point exits with the member's exit code.
- The review reflex's entry point is `review-reflex.sh`, member name `review-reflex`. It takes no argument, as the old script takes none (its inputs are the environment). Its member is `python3 -m scan_island.review_tick` ([SCAN-REFLEX-RUN](review-reflex.md#scan-reflex-run)); its old script is `bash agents/review-reflex.sh` of the same checkout. Its caller is the `review-platform` CronWorkflow the AgentStack Composition renders (`argocd/resources/agentstack/composition.yaml`, the `review-{{ $stack }}` template, for the platform stack only); that template's `SCAN_ISLAND_FALLBACK` entry reverts this member alone (unverified — expected to hold; no row on this page runs the caller). ⚖ Its exit 4 (an open list it could not read) counts as erred, as the updater's does; the alternative pages on nothing when a strict read never passes. No row starts the real run from the entry point: SCAN-REFLEX-RUN's rows run it directly (unverified — expected to hold).
- The revert path: the environment variable where a caller can set it (the `update-pr-branch` workflow's `fallback` parameter), or a one-line pull request that changes the default — each pod clones master, so it holds from the pod's next start.
- 🚧 WIP — not held by the suite: a member is switched on a comparison whose ruled rows add reads only. Read 2026-11-30 at `dcaa6244`: the major handoff's 12 ruled rows each add one pull-commits read and remove nothing, and its 3 other rows are equal; `tests/compare.py` passes a ruled row on any difference, so the bound is that read, not a gate.

**World:** none recorded. In the first table the selected member is a stand-in process that records its arguments and exits with the code the row gives; what the members decide is `SCAN-UPDATER-*` and `SCAN-HANDOFF-*`. The second table's worlds are the recorded `pr-board` and `pr-handoff` ([worlds/README.md](worlds/README.md)).

#### Which member does an entry point start?

| description | world | entry point | arguments | `SCAN_ISLAND_FALLBACK` | the member exits | starts? | stderr line? | exit? |
|---|---|---|---|---|---|---|---|---|
| signals-phase-new | stand-in | `signals.sh` | `phase dispatch` | unset | 0 | `python3 -m scan_island.signals phase dispatch` | `scan-island: member=signals impl=new` | 0 |
| signals-usage-exit-kept | stand-in | `signals.sh` | `dispatch` | unset | 2 | `python3 -m scan_island.signals dispatch` | `scan-island: member=signals impl=new` | 2 |
| dispatch-create-new | stand-in | `dispatch.sh` | `create --manifest pod.json` | unset | 0 | `python3 -m scan_island.dispatch create --manifest pod.json` | `scan-island: member=dispatch impl=new` | 0 |
| dispatch-refusal-exit-kept | stand-in | `dispatch.sh` | `create --manifest pod.json` | unset | 3 | `python3 -m scan_island.dispatch create --manifest pod.json` | `scan-island: member=dispatch impl=new` | 3 |
| updater-default-new | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | unset | 0 | `python3 -m scan_island.updater teststuffstash/homelab` | `scan-island: member=updater impl=new` | 0 |
| updater-empty-is-default | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | set, empty | 0 | `python3 -m scan_island.updater teststuffstash/homelab` | `scan-island: member=updater impl=new` | 0 |
| updater-zero-new | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | `0` | 0 | `python3 -m scan_island.updater teststuffstash/homelab` | `scan-island: member=updater impl=new` | 0 |
| updater-fallback-old | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | `1` | 0 | `bash agents/update-pr-branch.sh teststuffstash/homelab` | `scan-island: member=updater impl=old` | 0 |
| updater-other-value-old ⚖ | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | `yes` | 0 | `bash agents/update-pr-branch.sh teststuffstash/homelab` | `scan-island: member=updater impl=old` | 0 |
| updater-exit-kept | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | unset | 4 | `python3 -m scan_island.updater teststuffstash/homelab` | `scan-island: member=updater impl=new` | 4 |
| handoff-default-new | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | unset | 0 | `python3 -m scan_island.major_handoff teststuffstash/homelab 3344` | `scan-island: member=major-handoff impl=new` | 0 |
| handoff-refusal-exit-kept | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | unset | 3 | `python3 -m scan_island.major_handoff teststuffstash/homelab 3344` | `scan-island: member=major-handoff impl=new` | 3 |
| handoff-fallback-old | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | `1` | 5 | `bash agents/major-handoff.sh teststuffstash/homelab 3344` | `scan-island: member=major-handoff impl=old` | 5 |
| reflex-default-new | stand-in | `review-reflex.sh` | none | unset | 0 | `python3 -m scan_island.review_tick` | `scan-island: member=review-reflex impl=new` | 0 |
| reflex-fallback-old | stand-in | `review-reflex.sh` | none | `1` | 0 | `bash agents/review-reflex.sh` | `scan-island: member=review-reflex impl=old` | 0 |
| reflex-exit-kept | stand-in | `review-reflex.sh` | none | unset | 4 | `python3 -m scan_island.review_tick` | `scan-island: member=review-reflex impl=new` | 4 |

#### Does the island's member start from the entry point?

With the flag unset, the entry point starts the island's real member, which decides as its own page says: on `pr-board` as recorded the updater finds no armed, behind pull request, issues no write and exits 0 ([SCAN-UPDATER-PICK](updater.md#scan-updater-pick), row `armed-only-noop`); on `pr-handoff` with an empty `reviews` list the handoff refuses, issues no write and exits 3 ([SCAN-HANDOFF-GATE](major-handoff.md#scan-handoff-gate), row `no-approval`).

| description | world | entry point | arguments | writes? | exit? |
|---|---|---|---|---|---|
| updater-real-member | `pr-board`, as recorded | `update-pr-branch.sh` | `teststuffstash/homelab` | none | 0 |
| handoff-real-member | `pr-handoff`, `reviews` empty | `major-handoff.sh` | `teststuffstash/homelab 3344` | none | 3 |

### SCAN-SWITCH-REPORT

World: none recorded.

- After the member exits, the entry point pushes one group to the Pushgateway with `PUT <gateway>/metrics/job/scan_island_member/member/<name>/repo/<repo>`, where `<name>` is the member's name and `<repo>` is the first argument after its `/` when that argument holds a `/`, and otherwise the stack: `SCAN_STACK`, or `global` when it is unset or empty. ⚖ A member with no repository argument is grouped by its stack; the alternative, a grouping label `stack`, changes the family's shape and the alert's labels for every member. The body holds three gauges, each labelled `impl="new"` or `impl="old"` for the member that ran: `scan_island_member_last_run_timestamp_seconds` (the Unix time of the push — unverified, expected to hold; no row fixes the clock), `scan_island_member_last_exit_code` (the member's exit code) and `scan_island_member_erred` (1 or 0). A `PUT` replaces the group, so the series present name the member that ran last. An entry point that starts nothing (one with no old script, the old code selected) pushes the same group with `impl="old"`, exit code 0 and erred 0.
- A run has [erred](glossary.md#erred) when the major handoff exits with anything but 0, 3, 4 or 5 (its exit 5 has no row: unverified — expected to hold), the dispatch exits with anything but 0 or 3, or any other member exits with anything but 0. ⚖ The updater's 4 (a snapshot it could not read, the whole pass held) counts as erred: a strict read that never passes is the fault this build can have and the old script cannot. The handoff's 4 and 5 do not: its caller retries a 4 and a human reads a 5 ([major-handoff.md](major-handoff.md)); the alternative, erred on both, pages on a state the brief already routes.
- The member's name is `signals` for `signals.sh`, `dispatch` for `dispatch.sh`, `updater` for `update-pr-branch.sh`, `major-handoff` for `major-handoff.sh` and `review-reflex` for `review-reflex.sh`; `impl` is `new` when `SCAN_ISLAND_FALLBACK` is `0`, or unset or empty under the default line as shipped, and `old` for any other value ([SCAN-SWITCH-SELECT](#scan-switch-select)).
- The gateway is `AGENT_PUSHGATEWAY_URL`. Unset, it is the default gateway when the entry point runs in a pod, and nothing is pushed outside one. ⚖ Set and empty turns the push off, in a pod too — the alternative, empty takes the default as `SCAN_ISLAND_FALLBACK` does, leaves a caller no way to switch the report off.
- Two variables exist so that a test sets what production leaves alone. `SCAN_ISLAND_PUSHGATEWAY_DEFAULT` is the default gateway; unset it is `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091`. `SCAN_ISLAND_POD_NAMESPACE_FILE` is the file whose existence means "in a pod"; unset it is `/var/run/secrets/kubernetes.io/serviceaccount/namespace`. No manifest sets either.
- A push is a report, never a gate: it is bounded to 10 seconds (unverified — expected to hold; no row waits), and when it fails — no answer, or an answer that is not 2xx — the entry point prints one more line on stderr, `scan-island: signal push failed (<gateway>) — member=<member> impl=<impl> exit=<code>`, and still exits with the member's exit code.
- The alert `ScanIslandMemberErred` (`argocd/resources/pushgateway/prometheusrule.yaml`) is `scan_island_member_erred{impl="new"} == 1` for 45 minutes: three `*/15` updater passes, of which one failed pass clears at the next. It never fires on `impl="old"` — the old script's faults are the fallback's, not the island's. ⚖ A handoff runs on demand: one erred run fires after 45 minutes and holds until that repo's next handoff, or a run of the old script — the alternative, the updater only, leaves a handoff that cannot start unseen. The dispatch runs on demand too: one erred run holds until that stack's next item dispatch.
- The alert `ScanIslandDispatchRefusing` (the same file) is `min_over_time(scan_island_member_last_exit_code{impl="new",member="dispatch"}[2h]) == 3 and changes(scan_island_member_last_run_timestamp_seconds{impl="new",member="dispatch"}[2h]) >= 3`, with no `for`: it fires for a stack when, over the two hours that end at the read, the least sample of the dispatch's exit code is 3 and its run timestamp changed three times or more. The dispatch's exit 3 is not erred, and a create that fails exits 3 as a lost race does ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)), so `ScanIslandMemberErred` stays quiet on a stack whose every create fails; this alert reads the same group for that stack. A sample below 3 in the two hours — a run that exited 0 or 2 — keeps it quiet, and so do samples of 4 alone, which are `ScanIslandMemberErred`'s (a sample of 2 keeps it quiet, samples of 4 beside a 3 do not, and it fires at the first read at which both terms hold: each unverified — expected to hold; no row). It never fires on `impl="old"`, nor on another member's series. The second term stands on the run timestamp taking a new value at each run (the first bullet: unverified, no row fixes the clock; the rows of this alert's table set the values). The alert says what was sampled: four runs or more and no run that exited 0. It does not say the refusals span the two hours — a scan pass walks to the lane's next unit after an exit 3, in each lane ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)), so one pass refused on several units gives the four runs and the alert fires in that pass — nor that no item session was created: the group holds the stack's last run only, so a run replaced before the next scrape is not sampled, and a success followed in the same pass by another lane's refusal is not seen. ⚖ Three changes of the run timestamp are four sampled runs, which the `*/30` coordinate cron alone gives a stack in two hours; the alternative, the exit code alone held for some time, fires on one refusal that no later dispatch replaced — the group keeps its last run until the next one. ⚖ An alert on the report, not a second exit code for a create that fails: the alternative ends the scan pass on every failed create and needs the text `kubectl` prints for a pod that already exists, which no world holds ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)).

> **External:** MUST — Prometheus Pushgateway, README § API: a `PUT` replaces every metric of the group the URL names; a `POST` replaces only the metrics of the same name. In-repo: the `PUT` form is `islands/intake/scripts/listed-push.sh` line 26; the `POST` rule is recorded at `agents/coordinator-session.sh` line 458.
> **External:** MUST — Kubernetes mounts a pod's namespace at `/var/run/secrets/kubernetes.io/serviceaccount/namespace`; in-repo: `agents/coordinator-scan.sh` line 334 reads it.

**World:** none recorded. The member is a stand-in that exits with the code the row gives. The Pushgateway is a stand-in at `<gateway>` that records each request it receives — method, path and body — and answers the status the row gives; `<no listener>` is an address where nothing listens, so no request is recorded there. `<pod file>` is a file that exists, `<no file>` a path where none does. Every row runs with `SCAN_ISLAND_PUSHGATEWAY_DEFAULT` and `SCAN_ISLAND_POD_NAMESPACE_FILE` set as its cells say: no row reaches the cluster's gateway.

In the table `#### When does `ScanIslandMemberErred` fire?` the world is `promtool`: no member and no Pushgateway runs; the series the row names holds the row's values over time, a `series` cell `none` (`— no sample`) is no series of the family, and the alert rule is evaluated at the row's `read at` time. The table `#### When does `ScanIslandDispatchRefusing` fire?` has the same world, with two series per row, each carrying the labels of the row's `series labels` cell and one sample a minute from minute 0: `scan_island_member_last_exit_code` holds the values of the row's `exit code over time` cell, and `scan_island_member_last_run_timestamp_seconds` takes a new value at each minute the row's `run timestamp changes at` cell lists and keeps it until the next (`never`: one value throughout). A `fires?` cell `yes` names the alert's `member` and `repo` labels, the stack it fires for; the alert carries the series' other labels as well.

#### What does a run push?

`SCAN_ISLAND_PUSHGATEWAY_DEFAULT` is `<gateway>`, `AGENT_PUSHGATEWAY_URL` is `<gateway>`, `SCAN_ISLAND_POD_NAMESPACE_FILE` is `<no file>` and the gateway answers 200 in every row; `SCAN_STACK` is unset, except in a row whose `arguments` cell is `none`, where it is `platform`. `not started` — the stand-in is set to exit 1 and is never started: with the old code selected the signals' entry point and the dispatch entry point each start nothing and exit 0 (SCAN-SWITCH-SELECT).

| description | world | entry point | arguments | `SCAN_ISLAND_FALLBACK` | the member exits | request path? | `impl`? | exit code sample? | erred sample? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|
| signals-new-ok ⚖ | stand-in | `signals.sh` | `board` | unset | 0 | `PUT /metrics/job/scan_island_member/member/signals/repo/global` | `new` | 0 | 0 | 0 |
| signals-usage-erred ⚖ | stand-in | `signals.sh` | `dispatch` | unset | 2 | `PUT /metrics/job/scan_island_member/member/signals/repo/global` | `new` | 2 | 1 | 2 |
| signals-fallback-starts-nothing ⚖ | stand-in | `signals.sh` | `board` | `1` | `not started` | `PUT /metrics/job/scan_island_member/member/signals/repo/global` | `old` | 0 | 0 | 0 |
| dispatch-new-ok ⚖ | stand-in | `dispatch.sh` | `create --manifest pod.json` | unset | 0 | `PUT /metrics/job/scan_island_member/member/dispatch/repo/global` | `new` | 0 | 0 | 0 |
| dispatch-refused-not-erred ⚖ | stand-in | `dispatch.sh` | `create --manifest pod.json` | unset | 3 | `PUT /metrics/job/scan_island_member/member/dispatch/repo/global` | `new` | 3 | 0 | 3 |
| dispatch-read-failed-erred ⚖ | stand-in | `dispatch.sh` | `create --manifest pod.json` | unset | 4 | `PUT /metrics/job/scan_island_member/member/dispatch/repo/global` | `new` | 4 | 1 | 4 |
| dispatch-fallback-starts-nothing ⚖ | stand-in | `dispatch.sh` | `create --manifest pod.json` | `1` | `not started` | `PUT /metrics/job/scan_island_member/member/dispatch/repo/global` | `old` | 0 | 0 | 0 |
| updater-new-ok | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | unset | 0 | `PUT /metrics/job/scan_island_member/member/updater/repo/homelab` | `new` | 0 | 0 | 0 |
| updater-new-held-erred ⚖ | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | unset | 4 | `PUT /metrics/job/scan_island_member/member/updater/repo/homelab` | `new` | 4 | 1 | 4 |
| updater-old-erred | stand-in | `update-pr-branch.sh` | `teststuffstash/oracle-fleet` | `1` | 1 | `PUT /metrics/job/scan_island_member/member/updater/repo/oracle-fleet` | `old` | 1 | 1 | 1 |
| handoff-ok | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | unset | 0 | `PUT /metrics/job/scan_island_member/member/major-handoff/repo/homelab` | `new` | 0 | 0 | 0 |
| handoff-refused-not-erred | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | unset | 3 | `PUT /metrics/job/scan_island_member/member/major-handoff/repo/homelab` | `new` | 3 | 0 | 3 |
| handoff-unreadable-not-erred ⚖ | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | unset | 4 | `PUT /metrics/job/scan_island_member/member/major-handoff/repo/homelab` | `new` | 4 | 0 | 4 |
| handoff-crash-erred | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | unset | 1 | `PUT /metrics/job/scan_island_member/member/major-handoff/repo/homelab` | `new` | 1 | 1 | 1 |
| reflex-new-ok ⚖ | stand-in | `review-reflex.sh` | none | unset | 0 | `PUT /metrics/job/scan_island_member/member/review-reflex/repo/platform` | `new` | 0 | 0 | 0 |
| reflex-unreadable-erred ⚖ | stand-in | `review-reflex.sh` | none | unset | 4 | `PUT /metrics/job/scan_island_member/member/review-reflex/repo/platform` | `new` | 4 | 1 | 4 |
| reflex-old-erred | stand-in | `review-reflex.sh` | none | `1` | 1 | `PUT /metrics/job/scan_island_member/member/review-reflex/repo/platform` | `old` | 1 | 1 | 1 |

#### Which gateway does a run push to?

The entry point is `update-pr-branch.sh`, the arguments `teststuffstash/homelab`, `SCAN_ISLAND_FALLBACK` unset, the member exits 0, and `SCAN_ISLAND_PUSHGATEWAY_DEFAULT` is `<gateway>`, which answers 200, in every row.

| description | world | `AGENT_PUSHGATEWAY_URL` | `SCAN_ISLAND_POD_NAMESPACE_FILE` | requests the gateway records? | exit? |
|---|---|---|---|---|---|
| url-unset-in-pod | stand-in | unset | `<pod file>` | one | 0 |
| url-unset-outside-pod | stand-in | unset | `<no file>` | none | 0 |
| url-empty-disables ⚖ | stand-in | set, empty | `<pod file>` | none | 0 |
| url-set-outside-pod | stand-in | `<gateway>` | `<no file>` | one | 0 |

#### What does a failed push change?

`SCAN_ISLAND_FALLBACK` is unset and `SCAN_ISLAND_POD_NAMESPACE_FILE` is `<no file>` in both rows.

| description | world | entry point | arguments | the member exits | `AGENT_PUSHGATEWAY_URL` | the gateway answers | last stderr line? | exit? |
|---|---|---|---|---|---|---|---|---|
| gateway-not-listening | stand-in | `update-pr-branch.sh` | `teststuffstash/homelab` | 4 | `<no listener>` | nothing listens | `scan-island: signal push failed (<no listener>) — member=updater impl=new exit=4` | 4 |
| gateway-answers-500 | stand-in | `major-handoff.sh` | `teststuffstash/homelab 3344` | 0 | `<gateway>` | 500 | `scan-island: signal push failed (<gateway>) — member=major-handoff impl=new exit=0` | 0 |

#### When does `ScanIslandMemberErred` fire?

Proven by the promtool fixture `argocd/resources/pushgateway/scan-island-member.promtool-test`.

| description | world | series | value over time | read at | fires? |
|---|---|---|---|---|---|
| signals-erred-fires | promtool | `scan_island_member_erred{impl="new",member="signals",repo="platform"}` | 1 throughout | 46 minutes | yes — labels `member="signals"`, `repo="platform"` |
| dispatch-erred-fires | promtool | `scan_island_member_erred{impl="new",member="dispatch",repo="platform"}` | 1 throughout | 46 minutes | yes — labels `member="dispatch"`, `repo="platform"` |
| new-erred-45m-fires | promtool | `scan_island_member_erred{impl="new",member="updater",repo="homelab"}` | 1 throughout | 46 minutes | yes — labels `member="updater"`, `repo="homelab"` |
| new-erred-44m-quiet | promtool | `scan_island_member_erred{impl="new",member="updater",repo="homelab"}` | 1 throughout | 44 minutes | no |
| new-erred-recovers-quiet | promtool | `scan_island_member_erred{impl="new",member="updater",repo="homelab"}` | 1 for 30 minutes, then 0 | 46 minutes | no |
| old-erred-quiet | promtool | `scan_island_member_erred{impl="old",member="updater",repo="homelab"}` | 1 throughout | 2 hours | no |
| handoff-erred-fires ⚖ | promtool | `scan_island_member_erred{impl="new",member="major-handoff",repo="oracle-fleet"}` | 1 throughout | 46 minutes | yes — labels `member="major-handoff"`, `repo="oracle-fleet"` |
| no-series-quiet | promtool | none | — no sample | 2 hours | no |
| reflex-erred-fires | promtool | `scan_island_member_erred{impl="new",member="review-reflex",repo="platform"}` | 1 throughout | 46 minutes | yes — labels `member="review-reflex"`, `repo="platform"` |

#### When does `ScanIslandDispatchRefusing` fire?

Proven by the promtool fixture `argocd/resources/pushgateway/scan-island-member.promtool-test`.

| description | world | series labels | exit code over time | run timestamp changes at | read at | fires? |
|---|---|---|---|---|---|---|
| every-run-refused-fires ⚖ | promtool | `impl="new",member="dispatch",repo="platform"` | 3 throughout | minutes 30, 60, 90 and 120 | 121 minutes | yes — labels `member="dispatch"`, `repo="platform"` |
| three-changes-fires ⚖ | promtool | `impl="new",member="dispatch",repo="platform"` | 3 throughout | minutes 30, 60 and 90 | 121 minutes | yes — labels `member="dispatch"`, `repo="platform"` |
| two-changes-quiet ⚖ | promtool | `impl="new",member="dispatch",repo="platform"` | 3 throughout | minutes 60 and 90 | 121 minutes | no |
| one-stale-refusal-quiet ⚖ | promtool | `impl="new",member="dispatch",repo="platform"` | 3 throughout | never | 18 hours | no |
| a-success-in-the-window-quiet | promtool | `impl="new",member="dispatch",repo="platform"` | 3, but 0 from minute 60 to minute 89 | minutes 30, 60, 90 and 120 | 121 minutes | no |
| read-failures-quiet | promtool | `impl="new",member="dispatch",repo="platform"` | 4 throughout | minutes 30, 60, 90 and 120 | 121 minutes | no |
| refusing-old-impl-quiet | promtool | `impl="old",member="dispatch",repo="platform"` | 3 throughout | minutes 30, 60, 90 and 120 | 121 minutes | no |
| another-member-quiet | promtool | `impl="new",member="major-handoff",repo="homelab"` | 3 throughout | minutes 30, 60, 90 and 120 | 121 minutes | no |
