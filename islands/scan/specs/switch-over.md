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
the two variables a test sets, the `scan_island_member` family, and the shadow run, which is not a member and does not run in production.

| Requirement | Governs (schema) | What it pins | Status |
|---|---|---|---|
| [SCAN-SWITCH-SELECT](#scan-switch-select) | `entry`, `flag` | an entry point runs the island's member, or the old script when `SCAN_ISLAND_FALLBACK` selects it; output and exit code pass through, and so do the arguments, except the switchboard's, whose member gets the arguments its bullet states | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_switch.py; no evidence publisher for this root · ⚑ gap (2026-11-30, PR #3900 → work #3448): no recorded world — the selected member is a stand-in process |
| [SCAN-SWITCH-REPORT](#scan-switch-report) | `scan_island_member`, `test_seams` | each run is pushed to the Pushgateway — which member ran, its exit code, whether it erred; `ScanIslandMemberErred` fires on a new member that errs for 45 minutes; `ScanIslandDispatchRefusing` and `ScanIslandUpdaterSilent` read the same report | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_switch.py; the alerts' rows are proven by argocd/resources/pushgateway/scan-island-member.promtool-test; no evidence publisher for this root · ⚑ gap (2026-11-30, PR #3900 → work #3448): no recorded Pushgateway world — its answer is a stand-in status |
| [SCAN-SWITCH-SHADOW](#scan-switch-shadow) | `shadow` | the island's pass and the old member's report mode run on one live board behind a write guard; each item they decide differently is one line | 🚧 WIP → #3448 — rule-labelled tests in islands/scan/tests/test_shadow.py; no evidence publisher for this root · ⚑ gap (2026-12-22 → work #3448): no recorded world — both members are stand-in processes |

### SCAN-SWITCH-SELECT

World: none recorded.

- An entry point takes the arguments of the script it replaces — the signals' entry point and the dispatch entry point, whose old code is functions or lines of another script, each take their member's own (the next two bullets), and the switchboard's entry point gives the island's member the arguments its own bullet states — and hands them to the selected member unchanged.
- The signals' entry point is `signals.sh <phase|dispatch|board> [args…]`, member name `signals`, with the arguments of `python3 -m scan_island.signals` ([signals.md](signals.md)); its old code is three function bodies of `agents/coordinator-scan.sh` (the blocks `scan-phase`, `item-class`, `dispatch-phase`), with no argv to keep. Its member is `python3 -m scan_island.signals`. It has no old script: with the old code selected it starts nothing and exits 0. Its caller is every run of the old script, `agents/coordinator-scan.sh`: the scan of every stack that is not on `SCAN_ISLAND_STACKS` (the bullet on the stack's scan below), the daily janitor run of each stack, and a listed stack's scan under the fallback. The island's own run of `scan`, a listed stack's, does not call it; that run pushes its class rows itself ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)). Each of the three blocks asks `scan_island_impl` of `islands/scan/bin/member.sh` — which prints `new` or `old` by the flag's rules (the bullet on `SCAN_ISLAND_FALLBACK` below), and which the entry point itself uses — and calls the entry point when it prints `new`, its own old body otherwise (unverified — expected to hold; no row on this page runs the caller: the blocks are pinned by the replay family `signals-switch`). ⚖ Its exit 2 (arguments that do not parse) counts as erred: a caller bug that pushes nothing; the alternative hides it.
- The dispatch entry point is `dispatch.sh <create> [args…]`, member name `dispatch`, with the arguments of `python3 -m scan_island.dispatch` ([dispatch.md](dispatch.md)); its old code is the item gate and the item create of `agents/coordinator-session.sh` (the function of the block `session-atomic-gate`, and the create pipe of the block `coordinator-pod-manifest`), with no argv to keep. Its member is `python3 -m scan_island.dispatch`. It has no old script: with the old code selected it starts nothing and exits 0. Its caller is the launcher of an item session in a pod (`agents/coordinator-session.sh --item …` with no kubeconfig flag): it asks `scan_island_impl`, and when that prints `new` it skips its own gate, renders its manifest to a JSON file with `kubectl create --dry-run=client -o json` and calls `dispatch.sh create --item "<item>" --loop-ns <ns> --manifest <file>`, exiting with the entry point's exit code when that is not 0; otherwise it runs its own gate and create (unverified — expected to hold; no row on this page runs the caller). ⚖ Its exit 3 (a live same-key pod, or a create that fails: [SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)) does not count as erred: it is the gate's answer to a lost race; the alternative fires the alert on every refused dispatch. Its exits 2 (an item or manifest refused) and 4 (the session-pod read failed) count as erred (its exit 2 has no row: unverified — expected to hold).
- `SCAN_ISLAND_FALLBACK` unset or empty takes the default, the line `SCAN_ISLAND_FALLBACK_DEFAULT=0` of `islands/scan/bin/member.sh`. The value `0` selects the island's member. ⚖ Any other value selects the old script — a caller that sets the flag wants the fallback, so a mistyped value falls back; the alternative, only `1`, runs the new member on a typo. A default line changed to `1` selects the old script for every caller that sets nothing (unverified — expected to hold; no row edits the file).
- The updater's entry point is `update-pr-branch.sh`, member name `updater`; the major handoff's is `major-handoff.sh`, member name `major-handoff`. The island's member is `python3 -m scan_island.updater` / `python3 -m scan_island.major_handoff` with `islands/scan/src` of the entry point's own checkout on `PYTHONPATH`; the old script is `bash agents/update-pr-branch.sh` / `bash agents/major-handoff.sh` of the same checkout. Both are found from the entry point's own location, never from the working directory (unverified — expected to hold; no row runs from another directory).
- Before the member starts, the entry point prints one line on stderr: `scan-island: member=<name> impl=<new|old>`, where `<name>` is the member's name: `updater`, `major-handoff`, or the name its own bullet in this section gives. It prints nothing on stdout (unverified — expected to hold).
- The member's stdout and stderr reach the caller unchanged (unverified — expected to hold; the stand-in prints nothing), and the entry point exits with the member's exit code.
- The review reflex's entry point is `review-reflex.sh`, member name `review-reflex`. It takes no argument, as the old script takes none (its inputs are the environment). Its member is `python3 -m scan_island.review_tick` ([SCAN-REFLEX-RUN](review-reflex.md#scan-reflex-run)); its old script is `bash agents/review-reflex.sh` of the same checkout. Its caller is the `review-platform` CronWorkflow the AgentStack Composition renders (`argocd/resources/agentstack/composition.yaml`, the `review-{{ $stack }}` template, for the platform stack only); that template's `SCAN_ISLAND_FALLBACK` entry reverts this member alone (unverified — expected to hold; no row on this page runs the caller). ⚖ Its exit 4 (an open list it could not read) counts as erred, as the updater's does; the alternative pages on nothing when a strict read never passes. No row starts the real run from the entry point: SCAN-REFLEX-RUN's rows run it directly (unverified — expected to hold).
- The stack's scan entry point is `scan.sh --spawn`, member name `scan`, with the one argument and the environment of the old script (`SCAN_STACK`, `LOOP_NS`, `SCAN_UNIT`, `HOSTNAME`). Its member is `python3 -m scan_island.scan.stack` ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk), the stack's run); its old script is `bash agents/coordinator-scan.sh --spawn` of the same checkout. Its callers are the coordinate Workflow of the perstack Sensor (`agents/coordinator/coordinate-argo.yaml`), and the scan cron the AgentStack Composition renders (`argocd/resources/agentstack/composition.yaml`), both for every stack; the janitor cron calls the old script. Each of the two sets `SCAN_ISLAND_FALLBACK` in its own pod, empty: the default line decides. Every exit but 0 counts as erred. ⚖ The line `SCAN_ISLAND_STACKS=` of `islands/scan/bin/member.sh` lists, separated by spaces, the stacks whose scan is the island's (that line is the only place that names them); taking a name out is that stack's revert. For a stack that is not on it, and for a call with `SCAN_JANITOR=1` (unverified — expected to hold; no row), the entry point itself selects the old script, as the fallback does, and reports `impl=old`: one Sensor serves every stack, so the choice cannot be the caller's line. Not taken: every stack at once — one stack's fault would then be every stack's. The alternative, the new member calling the old script for them, would report those runs as `impl=new`, and `ScanIslandMemberErred` would fire on the old script's faults. ⚖ The arguments and environment are the old script's, not new flags, which the caller's one line would then have to know for each side.
- The switchboard's entry point is `switchboard.sh --switchboard`, member name `switchboard`, with the one argument and the environment of the old script: `SCAN_REPO`, `SCAN_UNIT`, `SCAN_RING_NS`, `SCAN_SOURCE` and `SCAN_RAIL`, the ring's fields as the Sensor's switchboard workflow exports them. Its member is `python3 -m scan_island.scan.wake.switchboard --repo <SCAN_REPO> --unit <SCAN_UNIT> --loop-ns <SCAN_RING_NS> --source <SCAN_SOURCE> --rail <SCAN_RAIL>` ([SCAN-WAKE-DOORBELL](scan-decision.md#scan-wake-doorbell)), each value the variable's own and the empty text when the variable is unset; its old script is `bash agents/coordinator-scan.sh --switchboard` of the same checkout. ⚖ The entry point turns the five variables into the member's arguments, and the member is not given `--switchboard`. The alternative, a member that reads the five variables itself, gives the switchboard two ways to be told its ring, and its rows state the ring as arguments. Every exit but 0 counts as erred: the member exits 4 on a stacks file it could not read, and 2 when its parser refuses the arguments, which a variable whose value starts with `-` and is not `-` alone brings about (the exit 2 is unverified — expected to hold, no row). It has no caller yet: the Sensor's switchboard workflow (`agents/coordinator/coordinate-argo.yaml`) calls the old script.
- The revert path: the environment variable where a caller can set it (the `update-pr-branch` workflow's `fallback` parameter), or a one-line pull request that changes the default — each pod clones master, so it holds from the pod's next start.
- 🚧 WIP — not held by the suite: a member is switched on a comparison whose ruled rows add reads only. Read 2026-11-30 at `dcaa6244`: the major handoff's 12 ruled rows each add one pull-commits read and remove nothing, and its 3 other rows are equal; `tests/compare.py` passes a ruled row on any difference, so the bound is that read, not a gate.

**World:** none recorded. In the first table the selected member is a stand-in process that records its arguments and exits with the code the row gives; what the members decide is `SCAN-UPDATER-*` and `SCAN-HANDOFF-*`. The second table's worlds are the recorded `pr-board` and `pr-handoff` ([worlds/README.md](worlds/README.md)).

#### Which member does an entry point start?

`SCAN_JANITOR` is unset in every row.

In a `switchboard.sh` row the `arguments` cell gives the one argument and then the row's setting of the five variables `SCAN_REPO`, `SCAN_UNIT`, `SCAN_RING_NS`, `SCAN_SOURCE` and `SCAN_RAIL`: `NAME=value` sets the variable to the value, `NAME=` sets it to the empty text, and a variable the cell does not name is unset. In `starts?`, `""` is one empty argument, and the stand-in's record shows it: a run that leaves an empty argument out does not have the row's `starts?`.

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
| scan-default-new | stand-in | `scan.sh` | `--spawn`, `SCAN_STACK=platform`, on the list | unset | 0 | `python3 -m scan_island.scan.stack --spawn` | `scan-island: member=scan impl=new` | 0 |
| scan-listed-stack-new ⚖ | stand-in | `scan.sh` | `--spawn`, `SCAN_STACK=circles`, on the list | unset | 0 | `python3 -m scan_island.scan.stack --spawn` | `scan-island: member=scan impl=new` | 0 |
| scan-fallback-old | stand-in | `scan.sh` | `--spawn`, `SCAN_STACK=platform`, on the list | `1` | 0 | `bash agents/coordinator-scan.sh --spawn` | `scan-island: member=scan impl=old` | 0 |
| scan-other-stack-old ⚖ | stand-in | `scan.sh` | `--spawn`, `SCAN_STACK=newborn`, not on the list | unset | 0 | `bash agents/coordinator-scan.sh --spawn` | `scan-island: member=scan impl=old` | 0 |
| scan-exit-kept | stand-in | `scan.sh` | `--spawn`, `SCAN_STACK=platform`, on the list | unset | 4 | `python3 -m scan_island.scan.stack --spawn` | `scan-island: member=scan impl=new` | 4 |
| switchboard-full-ring-new ⚖ | stand-in | `switchboard.sh` | `--switchboard`, `SCAN_REPO=all`, `SCAN_UNIT=-`, `SCAN_RING_NS=-`, `SCAN_SOURCE=`, `SCAN_RAIL=` | unset | 0 | `python3 -m scan_island.scan.wake.switchboard --repo all --unit - --loop-ns - --source "" --rail ""` | `scan-island: member=switchboard impl=new` | 0 |
| switchboard-capacity-ring-new ⚖ | stand-in | `switchboard.sh` | `--switchboard`, `SCAN_REPO=all`, `SCAN_UNIT=-`, `SCAN_RING_NS=-`, `SCAN_SOURCE=capacity`, `SCAN_RAIL=go` | unset | 0 | `python3 -m scan_island.scan.wake.switchboard --repo all --unit - --loop-ns - --source capacity --rail go` | `scan-island: member=switchboard impl=new` | 0 |
| switchboard-unset-is-empty ⚖ | stand-in | `switchboard.sh` | `--switchboard` | unset | 0 | `python3 -m scan_island.scan.wake.switchboard --repo "" --unit "" --loop-ns "" --source "" --rail ""` | `scan-island: member=switchboard impl=new` | 0 |
| switchboard-fallback-old | stand-in | `switchboard.sh` | `--switchboard`, `SCAN_REPO=all`, `SCAN_UNIT=-`, `SCAN_RING_NS=-`, `SCAN_SOURCE=`, `SCAN_RAIL=` | `1` | 0 | `bash agents/coordinator-scan.sh --switchboard` | `scan-island: member=switchboard impl=old` | 0 |
| switchboard-exit-kept ⚖ | stand-in | `switchboard.sh` | `--switchboard`, `SCAN_REPO=all`, `SCAN_UNIT=-`, `SCAN_RING_NS=-`, `SCAN_SOURCE=`, `SCAN_RAIL=` | unset | 4 | `python3 -m scan_island.scan.wake.switchboard --repo all --unit - --loop-ns - --source "" --rail ""` | `scan-island: member=switchboard impl=new` | 4 |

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
- The member's name is `signals` for `signals.sh`, `dispatch` for `dispatch.sh`, `updater` for `update-pr-branch.sh`, `major-handoff` for `major-handoff.sh`, `review-reflex` for `review-reflex.sh`, `switchboard` for `switchboard.sh` and `scan` for `scan.sh`; `impl` is `new` when `SCAN_ISLAND_FALLBACK` is `0`, or unset or empty under the default line as shipped, and `old` for any other value ([SCAN-SWITCH-SELECT](#scan-switch-select)); for `scan` it is also `old` on a stack that `SCAN_ISLAND_STACKS` does not list and on a `SCAN_JANITOR=1` call. The push of `scan.sh`, its `repo` label the stack's name, is unverified — expected to hold; no row.
- The gateway is `AGENT_PUSHGATEWAY_URL`. Unset, it is the default gateway when the entry point runs in a pod, and nothing is pushed outside one. ⚖ Set and empty turns the push off, in a pod too — the alternative, empty takes the default as `SCAN_ISLAND_FALLBACK` does, leaves a caller no way to switch the report off.
- Two variables exist so that a test sets what production leaves alone. `SCAN_ISLAND_PUSHGATEWAY_DEFAULT` is the default gateway; unset it is `http://prometheus-pushgateway.monitoring.svc.cluster.local:9091`. `SCAN_ISLAND_POD_NAMESPACE_FILE` is the file whose existence means "in a pod"; unset it is `/var/run/secrets/kubernetes.io/serviceaccount/namespace`. No manifest sets either.
- A push is a report, never a gate: it is bounded to 10 seconds (unverified — expected to hold; no row waits), and when it fails — no answer, or an answer that is not 2xx — the entry point prints one more line on stderr, `scan-island: signal push failed (<gateway>) — member=<member> impl=<impl> exit=<code>`, and still exits with the member's exit code.
- The alert `ScanIslandMemberErred` (`argocd/resources/pushgateway/prometheusrule.yaml`) is `scan_island_member_erred{impl="new"} == 1` for 45 minutes: three `*/15` updater passes, of which one failed pass clears at the next. It never fires on `impl="old"` — the old script's faults are the fallback's, not the island's. No run with `impl="new"` carries an exit of the old script: the stack's run of `scan` starts no process of it ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)). ⚖ A handoff runs on demand: one erred run fires after 45 minutes and holds until that repo's next handoff, or a run of the old script — the alternative, the updater only, leaves a handoff that cannot start unseen. The dispatch runs on demand too: one erred run holds until that stack's next item dispatch.
- The alert `ScanIslandDispatchRefusing` (the same file) is `min_over_time(scan_island_member_last_exit_code{impl="new",member="dispatch"}[2h]) == 3 and changes(scan_island_member_last_run_timestamp_seconds{impl="new",member="dispatch"}[2h]) >= 3`, with no `for`: it fires for a stack when, over the two hours that end at the read, the least sample of the dispatch's exit code is 3 and its run timestamp changed three times or more. The dispatch's exit 3 is not erred, and a create that fails exits 3 as a lost race does ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)), so `ScanIslandMemberErred` stays quiet on a stack whose every create fails; this alert reads the same group for that stack. A sample below 3 in the two hours — a run that exited 0 or 2 — keeps it quiet, and so do samples of 4 alone, which are `ScanIslandMemberErred`'s (a sample of 2 keeps it quiet, samples of 4 beside a 3 do not, and it fires at the first read at which both terms hold: each unverified — expected to hold; no row). It never fires on `impl="old"`, nor on another member's series. The second term stands on the run timestamp taking a new value at each run (the first bullet: unverified, no row fixes the clock; the rows of this alert's table set the values). The alert says what was sampled: four runs or more and no run that exited 0. It does not say the refusals span the two hours — a scan pass walks to the lane's next unit after an exit 3, in each lane ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)), so one pass refused on several units gives the four runs and the alert fires in that pass — nor that no item session was created: the group holds the stack's last run only, so a run replaced before the next scrape is not sampled, and a success followed in the same pass by another lane's refusal is not seen. ⚖ Three changes of the run timestamp are four sampled runs, which the `*/30` coordinate cron alone gives a stack in two hours; the alternative, the exit code alone held for some time, fires on one refusal that no later dispatch replaced — the group keeps its last run until the next one. ⚖ An alert on the report, not a second exit code for a create that fails: the alternative ends the scan pass on every failed create and needs the text `kubectl` prints for a pod that already exists, which no world holds ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)).
- The alert `ScanIslandUpdaterSilent` (the same file) is `(time() - max(scan_island_member_last_run_timestamp_seconds{member="updater"}) > 3600) or absent(scan_island_member_last_run_timestamp_seconds{member="updater"})` for 15 minutes: the newest updater run of any repository is more than an hour old, or there is no updater series at all. The updater is woken every 15 minutes for every repository by its cron, and for one repository by the `/update-pr` doorbell ([updater.md](updater.md)); one that never starts leaves nothing erred, so `ScanIslandMemberErred` stays quiet while approved pull requests behind their base stop merging. It reads both `impl` values, so a run of the old script counts as a run (unverified — expected to hold; no row). ⚖ One hour and 15 minutes: the longest gap between two runs in the 14 days to 2026-12-23 was 30 minutes; the alternative, two missed passes, fires on a gap seen in normal running. ⚖ The newest run over all repositories: it shows an updater that runs nowhere. The alternative, one alert per repository, also fires for a repository taken off the cron, whose last group the Pushgateway keeps. The price is two silences not seen: one repository whose runs alone stop, and a stopped cron while doorbell runs, of any repository, come less than an hour apart. On the first arm the alert carries no `member` or `repo` label, on the second `member="updater"`.

> **External:** MUST — Prometheus Pushgateway, README § API: a `PUT` replaces every metric of the group the URL names; a `POST` replaces only the metrics of the same name. In-repo: the `PUT` form is `islands/intake/scripts/listed-push.sh` line 26; the `POST` rule is recorded at `agents/coordinator-session.sh` line 458.
> **External:** MUST — Kubernetes mounts a pod's namespace at `/var/run/secrets/kubernetes.io/serviceaccount/namespace`; in-repo: `agents/coordinator-scan.sh` line 334 reads it.

**World:** none recorded. The member is a stand-in that exits with the code the row gives. The Pushgateway is a stand-in at `<gateway>` that records each request it receives — method, path and body — and answers the status the row gives; `<no listener>` is an address where nothing listens, so no request is recorded there. `<pod file>` is a file that exists, `<no file>` a path where none does. Every row runs with `SCAN_ISLAND_PUSHGATEWAY_DEFAULT` and `SCAN_ISLAND_POD_NAMESPACE_FILE` set as its cells say: no row reaches the cluster's gateway.

In the table `#### When does `ScanIslandMemberErred` fire?` the world is `promtool`: no member and no Pushgateway runs; the series the row names holds the row's values over time, a `series` cell `none` (`— no sample`) is no series of the family, and the alert rule is evaluated at the row's `read at` time. The table `#### When does `ScanIslandDispatchRefusing` fire?` has the same world, with two series per row, each carrying the labels of the row's `series labels` cell and one sample a minute from minute 0: `scan_island_member_last_exit_code` holds the values of the row's `exit code over time` cell, and `scan_island_member_last_run_timestamp_seconds` takes a new value at each minute the row's `run timestamp changes at` cell lists and keeps it until the next (`never`: one value throughout). A `fires?` cell `yes` names the alert's `member` and `repo` labels, the stack it fires for; the alert carries the series' other labels as well. The table `#### When does `ScanIslandUpdaterSilent` fire?` has the same world. Each of its series is `scan_island_member_last_run_timestamp_seconds` with `impl="new"` and the labels the `series` cell names, one sample a minute from minute 0; a run "at minute 1" is the value 60 throughout, "every minute" a value that is 60 at minute 0 and grows by 60 each minute. In this table a `yes` cell names every label the alert takes from the series; it carries none of the others.

#### What does a run push?

`SCAN_ISLAND_PUSHGATEWAY_DEFAULT` is `<gateway>`, `AGENT_PUSHGATEWAY_URL` is `<gateway>`, `SCAN_ISLAND_POD_NAMESPACE_FILE` is `<no file>` and the gateway answers 200 in every row; `SCAN_STACK` is unset, except in a row whose `arguments` cell is `none`, where it is `platform`. In a `switchboard.sh` row none of the five variables of its bullet in SCAN-SWITCH-SELECT is set. `not started` — the stand-in is set to exit 1 and is never started: with the old code selected the signals' entry point and the dispatch entry point each start nothing and exit 0 (SCAN-SWITCH-SELECT).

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
| switchboard-new-ok | stand-in | `switchboard.sh` | `--switchboard` | unset | 0 | `PUT /metrics/job/scan_island_member/member/switchboard/repo/global` | `new` | 0 | 0 | 0 |
| switchboard-unreadable-erred | stand-in | `switchboard.sh` | `--switchboard` | unset | 4 | `PUT /metrics/job/scan_island_member/member/switchboard/repo/global` | `new` | 4 | 1 | 4 |
| switchboard-old-erred | stand-in | `switchboard.sh` | `--switchboard` | `1` | 1 | `PUT /metrics/job/scan_island_member/member/switchboard/repo/global` | `old` | 1 | 1 | 1 |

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

#### When does `ScanIslandUpdaterSilent` fire?

Proven by the promtool fixture `argocd/resources/pushgateway/scan-island-member.promtool-test`: a case of the fixture that reads at two times is two rows here.

| description | world | series | read at | fires? |
|---|---|---|---|---|
| updater-silent-fires, first read | promtool | `member="updater",repo="homelab"`: a run at minute 1 | 70 minutes | no |
| updater-silent-fires ⚖ | promtool | `member="updater",repo="homelab"`: a run at minute 1 | 80 minutes | yes — no `member` or `repo` label |
| updater-silent-one-repo-alive-quiet ⚖ | promtool | `member="updater",repo="homelab"`: a run at minute 1; `member="updater",repo="circles"`: a run every minute | 80 minutes | no |
| updater-absent-fires, first read | promtool | `member="scan",repo="platform"`: a run every minute; no updater series | 14 minutes | no |
| updater-absent-fires ⚖ | promtool | `member="scan",repo="platform"`: a run every minute; no updater series | 16 minutes | yes — label `member="updater"` |

### SCAN-SWITCH-SHADOW

World: none recorded.

- `shadow.sh <owner/repo> <dir>` is run by the island drive at each wake, from a jail or a pod. It is not an [entry point](glossary.md#entry-point): it replaces nothing, reads no `SCAN_ISLAND_FALLBACK`, and pushes no report. The stack is the one whose `repos` in `agents/stacks.json` hold the repository's name. Other arguments, a repository in no stack, or no `gh` or `kubectl` to be found exit 2 before anything starts; `kubectl` is looked for on the caller's `PATH`, then at `.devbox/nix/profile/default/bin/kubectl` of the checkout (a jail has it only there). (Unverified — expected to hold; no row.)
- **The two calls.** The old member is started as `bash agents/coordinator-scan.sh` with no argument, `SCAN_STACK=<stack>` and `LOOP_NS=<stack>-agents`: without the first it skips the stack, without the second it reads session pods from another namespace than the pass. The pass's `--default-branch`, and the walk's, is the `default_branch` of `gh api repos/<owner/repo>`.
- **The guard.** Both members run with a `PATH` whose first directory holds a `gh`, a `kubectl` and a `curl` that let a read through to the real tool and refuse everything else: exit 1, one stderr line, nothing sent. A read is `gh issue|pr|run|label|repo` with `list`, `view`, `diff` or `checks`; `gh api` with the method GET, given or implied (no field and no `--input`); `gh api graphql` whose query holds no `mutation`; `kubectl get` or `logs`; `curl` with no method but GET, no data, no form and no upload. ⚖ An allowlist, so an unknown call is refused; the alternative, a list of known writes, lets the next one through. ⚖ The old script is not edited and `--spawn` is not used with stubs; both change what is compared.
- The members' own environment holds no `GH_TOKEN` or `GITHUB_TOKEN`, a `HOME` that is an empty directory, and `AGENT_PUSHGATEWAY_URL` set and empty. Only the guard's `gh` holds the token, so a call that goes round the guard has no GitHub credential. Both sides read one cluster: a `kubectl` call that names a `--kubeconfig` keeps it (the old member names `tofu/kubeconfig` of the checkout when that file exists), and the guard adds the same file to a call that names none; without the file, `kubectl` takes the caller's own configuration or the pod's identity (unverified — expected to hold; no row).
- Each refused call is one `would-write` line. ⚖ It does not count as a difference: the old member's writes for clauses the pass lacks would hide every `match`. ⚖ A refused write answers failure; the alternative, a made-up success, needs an answer for each write. A member then prints its "failed" line, and the second table gives that line the same kind as the "done" line.
- **One board.** The order is: facts and pass, old member, facts and pass again. ⚖ An item whose kinds differ between the two pass runs is `moved` and is not compared; the alternative, one pass run, reports every change of the old member's three minutes as a difference. A first pass run that fails ends the shadow without starting the old member.
- **What is compared** is, per item (`issue-<n>` or `pr-<n>`), the set of kinds each side gives it. A pass line's item is `pr-<n>` when the word that gives its kind (for a line that no row of the second table names, the word after `report`) starts with `changes-requested`, `merge-conflict`, `renovate` or `unarmed-major`, and `issue-<n>` otherwise, `<n>` being the number after the line's `#`; a unit's item is the one its text names. A report or hold line has the kind of the second table; an entry of the old member's `noop_units` gives its pull request the kind `changes-requested-noop-rerun`. A unit has the kind `spawn <clause>[|<class>] <base>`. ⚖ The parent and the pass's `bump-class=` and `work-branch=` tokens are left out: the old `c4c5-redispatch` unit never carries a parent and no old unit carries the class, so keeping them reports the same difference on every run (the old unit's text carries no branch; keeping `work-branch=` reports the same difference on every such unit). The old member's stdout is read up to its line `stack <name>: ACTIONABLE —`; what follows repeats the units. ⚖ The old units of the clauses the pass carries first go through the island's own walk (`python3 -m scan_island.scan.walk`), since the old list holds every unit and the pass prints one winner per lane; the alternative reports each loser. The walk itself is therefore not compared here ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk) has its own comparison), and one extra winner on one side can show as two differences.
- **Not built.** An old unit whose clause no entry of the pass answers for prints `not-built <clause> <item>`; an old line of the repository that no row of the second table names prints `not-built report "<its first 120 characters>"`. ⚖ Neither is a difference, and neither is dropped.
- **New only.** A pass line that no row of the second table names gives no kind and prints `new-only <item> <the line's second word>`: for example `report <clause>-blocked`, `report merge-conflict-session-in-flight`, and the `-marked` or `-unmarked` line the pass prints beside each `merge-conflict` and `unarmed-major` spawn. ⚖ It never makes a difference by itself; where the old member decides something else for the item, its own kind does.
- A member that exits non-zero prints `unreadable <new|old> exit=<code> <its first stderr line>`. ⚖ Then nothing is compared: the run prints its `would-write` and `unreadable` lines and the result line, with both counts 0. A second pass run that fails is treated the same (unverified — expected to hold; no row).
- Output on stdout, in this order: `would-write <new|old> <argv>`; `not-built …`; `moved <item>`; `new-only …`; `unreadable …`; `difference <item> new=<kinds> old=<kinds>` (kinds sorted and joined with `,`; `none` for a side without one); last, `result <match|differences|unreadable> compared=<n> differences=<n>`. `compared` counts the items that have a kind on either side and did not move. (Unverified — expected to hold; no row: the two counts, and two kinds joined with `,`.)
- Exit: 0 `match`, 3 `differences`, 4 `unreadable`, 2 usage.
- `<dir>` is created when missing and receives `new-before.txt`, `old.txt`, `old-units.txt` and `new-after.txt`: each member's stdout as printed, and the old units with their bases. The drive's `shadow` log record names them. (Unverified — expected to hold; no row.)

**World:** none recorded. The two members are stand-in processes at the members' own paths in a copy of the checkout's layout — `agents/coordinator-scan.sh` for the old member, the island's `scan.facts` and `scan.run` for the pass — and the real `gh`, `kubectl` and `curl` behind the guard are recording stand-ins first on `PATH`; the walk and the guard are the island's own. The pass's `scan.walk` runs as shipped.

#### What does a shadow run print?

Legend: every row runs `shadow.sh teststuffstash/homelab <dir>`; the members are stand-ins at the members' own paths. `pass, first run` and `pass, second run` are the pass's stdout, `same` the first run's. `old lines` are the old member's lines and `old units` its unit list, each unit with its base; `—` is none. `H` is `hold transient footprint teststuffstash/homelab#42 overlaps=#41`; `F` is the old line `[homelab] ⏳ footprint held (ADR-097: overlaps an in-progress issue's Touches):` followed by `  issue #42 — t (declared: x)`. `lines?` is stdout without its last line; `result?` is the last line's second word. In every row the old stand-in exits 1 unless it is started with no argument, with `SCAN_STACK=platform`, `LOOP_NS=platform-agents` and `AGENT_PUSHGATEWAY_URL` empty, and without `GH_TOKEN` and `GITHUB_TOKEN`. In every row the events read of an issue is unreadable, so no unit is aged ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)). A cell `exits <n>, stderr <text>` is a stand-in that prints nothing on stdout, prints `<text>` on stderr and exits `<n>`; `not started` is a member, or a second pass run, that the shadow does not start. In the row whose `old units` holds two units, both are of the lane `master`, and the walk takes the `changes-requested` unit, which is before `queued-dispatch` in the clause priority of [SCAN-LANE-WALK](scan-decision.md#scan-lane-walk).

| description | world | pass, first run | old lines | old units | pass, second run | lines? | result? | exit? |
|---|---|---|---|---|---|---|---|---|
| same-hold | stand-in | `H` | `F` | — | same | none | `match` | 0 |
| both-silent | stand-in | — | — | — | same | none | `match` | 0 |
| old-only | stand-in | — | `F` | — | same | `difference issue-42 new=none old=footprint` | `differences` | 3 |
| new-only-hold | stand-in | `H` | — | — | same | `difference issue-42 new=footprint old=none` | `differences` | 3 |
| hold-against-unit | stand-in | `H` | — | `queued-dispatch\|homelab\|issue-42\|build` base `master` | same | `difference issue-42 new=footprint old=spawn queued-dispatch\|build master` | `differences` | 3 |
| same-unit | stand-in | `spawn queued-dispatch\|homelab\|issue-42\|build master` | — | `queued-dispatch\|homelab\|issue-42\|build` base `master` | same | none | `match` | 0 |
| unit-base-differs | stand-in | `spawn queued-dispatch\|homelab\|issue-42\|build goal/x` | — | `queued-dispatch\|homelab\|issue-42\|build` base `master` | same | `difference issue-42 new=spawn queued-dispatch\|build goal/x old=spawn queued-dispatch\|build master` | `differences` | 3 |
| ⚖ bump-class-left-out | stand-in | `spawn unarmed-major\|homelab\|pr-43 master bump-class=automerge` | — | `unarmed-major\|homelab\|pr-43` base `master` | same | none | `match` | 0 |
| ⚖ work-branch-left-out | stand-in | `spawn c4c5-redispatch\|homelab\|issue-42\|build goal/x work-branch=fix/issue-42-a` | — | `c4c5-redispatch\|homelab\|issue-42\|build` base `goal/x` | same | none | `match` | 0 |
| ⚖ lane-loser-not-compared | stand-in | `spawn changes-requested\|homelab\|pr-43 master` | — | `changes-requested\|homelab\|pr-43` base `master`; `queued-dispatch\|homelab\|issue-42\|build` base `master` | same | none | `match` | 0 |
| ⚖ moved-not-compared | stand-in | — | `F` | — | `H` | `moved issue-42` | `match` | 0 |
| ⚖ clause-not-built | stand-in | — | — | `infra-enrich\|homelab\|issue-44` base `master` | same | `not-built infra-enrich issue-44` | `match` | 0 |
| ⚖ unknown-line-not-built | stand-in | — | `[homelab] ⚠ direction-change — human sweep needed BEFORE dispatch:`, then `  issue #42 — t` | — | same | `not-built report "[homelab] ⚠ direction-change — human sweep needed BEFORE dispatch:"` | `match` | 0 |
| ⚖ new-only-kind | stand-in | `report changes-requested-blocked teststuffstash/homelab#43` | — | — | same | `new-only pr-43 changes-requested-blocked` | `match` | 0 |
| ⚖ marker-beside-agreed-spawn | stand-in | `report merge-conflict-unmarked teststuffstash/homelab#43`, then `spawn merge-conflict\|homelab\|pr-43 master` | — | `merge-conflict\|homelab\|pr-43` base `master` | same | `new-only pr-43 merge-conflict-unmarked` | `match` | 0 |
| ⚖ parent-left-out | stand-in | `spawn c4c5-redispatch\|homelab\|issue-42\|build\|9 master` | — | `c4c5-redispatch\|homelab\|issue-42\|build` base `master` | same | none | `match` | 0 |
| other-repo-ignored | stand-in | — | `F` with `[agent-runtime]` in place of `[homelab]` | — | same | none | `match` | 0 |
| ⚖ pass-fails | stand-in | exits 4, stderr `UNREADABLE: x` | not started | not started | not started | `unreadable new exit=4 UNREADABLE: x` | `unreadable` | 4 |
| ⚖ old-fails | stand-in | `H` | exits 1, stderr `boom` | — | same | `unreadable old exit=1 boom` | `unreadable` | 4 |

In `clause-not-built` the clause is one that no entry of the pass answers for at the pull request's base; the row takes another such clause when `infra-enrich` is carried.

#### Which old line and which pass line are one decision?

Legend: every row runs `shadow.sh teststuffstash/homelab <dir>` twice. With the pass printing `pass line` and the old member printing `[homelab] ` and `old line`, the run is a `match`; with the pass silent, it prints `difference <item> new=none old=<kind?>`. `…` is any text. In the row `cr-noop-rerun` the old member prints no line and its `noop_units` holds the entry. `/` separates a line from the item line under it, which starts with two spaces. `R` is `teststuffstash/homelab`. An old line is recognised by its start, never by a text inside an item's title. `kind?` is the pass line's word after `report`, or its word after `hold transient`, `hold structural` or `hold fail-closed`, except: `changes-requested-escalated` for `changes-requested-arbitrated`, `changes-requested-arbitrate-failed` and `changes-requested-noop-round`; `unarmed-major-escalated` for `unarmed-major-arbitrated`, `unarmed-major-arbitrate-failed`, `unarmed-major-rides-exhausted` and `unarmed-major-noop-ride`; `renovate-rebase-tick` for `renovate-rebase-ticked` and `renovate-rebase-tick-failed`.

| description | world | old line | pass line | item | kind? |
|---|---|---|---|---|---|
| body-block | stand-in | `⛔ BODY-BLOCK MALFORMED: …` / `⛔ issue #42 — …` | `hold fail-closed body-block-malformed R#42` | issue-42 | `body-block-malformed` |
| queued-blocked | stand-in | `⏳ queued-blocked (…` / `issue #42 — …` | `hold transient queued-blocked R#42 waiting=#41` | issue-42 | `queued-blocked` |
| ghost | stand-in | `⏳ queued-held-by-ghost — …` / `issue #42 — …` | `hold transient queued-held-by-ghost R#42 ghost=#41` | issue-42 | `queued-held-by-ghost` |
| guarded-unread | stand-in | `⛔ GUARDED-SET PROBE-FAILED — …` / `issue #42 — …` | `hold structural guarded-set-unreadable R#42` | issue-42 | `guarded-set-unreadable` |
| pin-only-guarded | stand-in | `⛔ pin-only GUARDED path — …` / `issue #42 — …` | `hold structural pin-only-guarded R#42 guarded=a` | issue-42 | `pin-only-guarded` |
| operator-lane | stand-in | `⛔ operator-lane path — …` / `issue #42 — …` | `hold structural operator-lane R#42` | issue-42 | `operator-lane` |
| governance-unread | stand-in | `⛔ GOVERNANCE-SET PROBE-FAILED — …` / `issue #42 — …` | `hold structural governance-set-unreadable R#42` | issue-42 | `governance-set-unreadable` |
| governance | stand-in | `⛔ GOVERNANCE path — …` / `issue #42 — …` | `hold structural governance R#42 governance=a` | issue-42 | `governance` |
| footprint | stand-in | `⏳ footprint held (…` / `issue #42 — …` | `hold transient footprint R#42 overlaps=#41` | issue-42 | `footprint` |
| footprint-released | stand-in | `⏳ footprint NOT holding siblings — in-progress issue #42 …` | `report footprint-released R#42` | issue-42 | `footprint-released` |
| wip-ceiling | stand-in | `⏳ project WIP at ceiling (…` / `issue #42 — …` | `hold transient wip-ceiling R#42 live=3 ceiling=3` | issue-42 | `wip-ceiling` |
| item-session | stand-in | `⏳ held (item session in flight) — …` / `issue #42 — …` | `hold transient item-session-in-flight R#42` | issue-42 | `item-session-in-flight` |
| pr-cap | stand-in | `⏳ PR budget (…` / `issue #42 — …` | `hold transient pr-cap-per-base R#42 base=master armed=3 cap=3` | issue-42 | `pr-cap-per-base` |
| c4c5-malformed | stand-in | `⛔ issue #42 — machine block MALFORMED …` | `report c4c5-block-malformed R#42` | issue-42 | `c4c5-block-malformed` |
| c4c5-undecidable | stand-in | `⛔ goal child in an undecidable state — …` / `issue #42 — …` | `report c4c5-undecidable R#42 recent` | issue-42 | `c4c5-undecidable` |
| cr-worker-live | stand-in | `⏳ changes-requested held — a worker is already riding issue #42 …` / `PR #43` | `report changes-requested-worker-live R#43 source=#42` | pr-43 | `changes-requested-worker-live` |
| cr-session | stand-in | `⏳ changes-requested held (item session in flight) — …` / `PR #43` | `report changes-requested-session-in-flight R#43 source=#42` | pr-43 | `changes-requested-session-in-flight` |
| cr-source-blocked | stand-in | `⏳ changes-requested held — source issue #42 …` / `PR #43` | `report changes-requested-source-blocked R#43 source=#42` | pr-43 | `changes-requested-source-blocked` |
| cr-blocked-on | stand-in | `⏳ changes-requested BLOCKED-ON — PR #43: …` | `report changes-requested-blocked-on R#43 human` | pr-43 | `changes-requested-blocked-on` |
| cr-rereview | stand-in | `⏳ changes-requested held (re-review pending — …` / `PR #43` | `report changes-requested-rereview-pending R#43` | pr-43 | `changes-requested-rereview-pending` |
| cr-noop-rerun | stand-in | none; `noop_units` holds `noop-rerun\|homelab\|pr-43\|…` | `report changes-requested-noop-rerun R#43 round=2` | pr-43 | `changes-requested-noop-rerun` |
| ⚖ cr-noop-escalated | stand-in | `⚠ changes-requested NO-OP round → agent/arbitrate: PR #43 …` | `report changes-requested-arbitrated R#43` | pr-43 | `changes-requested-escalated` |
| ⚖ cr-noop-write-refused | stand-in | `⚠ changes-requested no-op arbitrate FAILED to label PR #43 …` | `report changes-requested-arbitrate-failed R#43` | pr-43 | `changes-requested-escalated` |
| ⚖ cr-noop-reason | stand-in | `changes-requested no-op on PR #43 is not a re-run case — …` | `report changes-requested-noop-round R#43` | pr-43 | `changes-requested-escalated` |
| mc-worker-live | stand-in | `⏳ merge-conflict held — a worker is already riding issue #42 …` / `PR #43` | `report merge-conflict-worker-live R#43 source=#42` | pr-43 | `merge-conflict-worker-live` |
| mc-source-blocked | stand-in | `⏳ merge-conflict held — source issue #42 …` / `PR #43` | `report merge-conflict-source-blocked R#43 source=#42` | pr-43 | `merge-conflict-source-blocked` |
| mc-blocked-on | stand-in | `⏳ merge-conflict held — PR #43 is blocked-on: …` | `report merge-conflict-blocked-on R#43 human` | pr-43 | `merge-conflict-blocked-on` |
| mc-debounced | stand-in | `⏳ merge-conflict DEBOUNCED — PR #43: …` | `report merge-conflict-debounced R#43 abc` | pr-43 | `merge-conflict-debounced` |
| mc-seat | stand-in | `⚠ merge-conflict PR #43 is seat-authored …` | `report merge-conflict-seat-authored R#43` | pr-43 | `merge-conflict-seat-authored` |
| mc-null-author | stand-in | `⚠ merge-conflict PR #43 has a NULL author …` | `report merge-conflict-null-author R#43` | pr-43 | `merge-conflict-null-author` |
| tick-adapted | stand-in | `⏳ merge-conflict Renovate PR #43 carries a non-Renovate commit …` | `report renovate-rebase-adapted R#43` | pr-43 | `renovate-rebase-adapted` |
| tick-already | stand-in | `⏳ merge-conflict Renovate PR #43: rebase already requested …` | `report renovate-rebase-requested R#43` | pr-43 | `renovate-rebase-requested` |
| tick-no-checkbox | stand-in | `⚠ merge-conflict Renovate PR #43 has no rebase checkbox …` | `report renovate-rebase-no-checkbox R#43` | pr-43 | `renovate-rebase-no-checkbox` |
| ⚖ tick-now | stand-in | `✓ merge-conflict Renovate PR #43: rebase requested …` | `report renovate-rebase-ticked R#43` | pr-43 | `renovate-rebase-tick` |
| ⚖ tick-write-refused | stand-in | `⚠ merge-conflict Renovate PR #43: could not tick …` | `report renovate-rebase-tick-failed R#43` | pr-43 | `renovate-rebase-tick` |
| um-blocked-on | stand-in | `⏳ unarmed-major held — PR #43 is blocked-on: …` | `report unarmed-major-blocked-on R#43 human` | pr-43 | `unarmed-major-blocked-on` |
| um-settling | stand-in | `⏳ unarmed-major SETTLING — PR #43: …` | `report unarmed-major-settling R#43 pending=1` | pr-43 | `unarmed-major-settling` |
| um-debounced | stand-in | `⏳ unarmed-major DEBOUNCED — PR #43: …` | `report unarmed-major-debounced R#43 abc` | pr-43 | `unarmed-major-debounced` |
| ⚖ um-exhausted | stand-in | `⚠ unarmed-major RIDES EXHAUSTED → agent/arbitrate: PR #43 …` | `report unarmed-major-arbitrated R#43` | pr-43 | `unarmed-major-escalated` |
| ⚖ um-exhausted-reason | stand-in | `⚠ unarmed-major RIDES EXHAUSTED → agent/arbitrate: PR #43 …` | `report unarmed-major-rides-exhausted R#43` | pr-43 | `unarmed-major-escalated` |
| ⚖ um-exhausted-refused | stand-in | `⚠ unarmed-major rides exhausted on PR #43 …` | `report unarmed-major-arbitrate-failed R#43` | pr-43 | `unarmed-major-escalated` |
| ⚖ um-noop | stand-in | `⚠ unarmed-major RIDE CHANGED NOTHING → agent/arbitrate: PR #43 …` | `report unarmed-major-noop-ride R#43` | pr-43 | `unarmed-major-escalated` |
| ⚖ um-noop-refused | stand-in | `⚠ unarmed-major ride changed nothing on PR #43 …` | `report unarmed-major-arbitrate-failed R#43` | pr-43 | `unarmed-major-escalated` |

⚖ The `-escalated` and `renovate-rebase-tick` kinds hold a reason, a done write and a refused write together: behind the guard no write succeeds, and the decision to escalate is what is compared. The alternative keeps them apart and reports the guard's own effect.

The old member's `⏳ changes-requested trigger held (project WIP …` and `⏳ BLOCKPARK budget (…` have no pass line and stay `not-built`.

#### Which calls does the guard let through?

Legend: a member stand-in issues the one call, then exits 0 and prints nothing. `reaches the tool?` says whether the recording stand-in behind the guard received it. A refused call exits 1 for the member and is the run's one `would-write` line; every row's shadow exits 0.

| description | world | the member's call | reaches the tool? |
|---|---|---|---|
| list-read | stand-in | `gh issue list --repo teststuffstash/homelab` | yes |
| api-get | stand-in | `gh api repos/teststuffstash/homelab/issues/42` | yes |
| api-get-with-field | stand-in | `gh api -X GET search/issues -f q=x` | yes |
| graphql-query | stand-in | `gh api graphql -f query='query { viewer { login } }'` | yes |
| pods-read | stand-in | `kubectl --kubeconfig k -n homelab get pods -o json` | yes |
| http-get | stand-in | `curl -fsS --max-time 5 http://gateway.example/metrics` | yes |
| label-write | stand-in | `gh issue edit 42 --repo teststuffstash/homelab --add-label agent/arbitrate` | no |
| body-write | stand-in | `gh pr edit 43 --repo teststuffstash/homelab --body x` | no |
| api-put | stand-in | `gh api -X PUT repos/teststuffstash/homelab/pulls/43/update-branch` | no |
| api-implied-post | stand-in | `gh api repos/teststuffstash/homelab/issues/42/comments -f body=x` | no |
| graphql-mutation | stand-in | `gh api graphql -f query='mutation { x }'` | no |
| pod-delete | stand-in | `kubectl -n homelab delete pod x` | no |
| push | stand-in | `curl -fsS --data-binary @- http://gateway.example/metrics/job/x` | no |
| ⚖ unknown-verb | stand-in | `gh workflow run x.yaml` | no |
