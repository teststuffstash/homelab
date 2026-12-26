---
id: IF-SCAN-SIGNALS
use-cases: [UC-1]
schema: signals.schema.json
---
# The scan's signals — phase, dispatch latency, item class (pushgateway)

*Is the scan alive and moving, how long did a dispatch take to reach the launcher, and what does
the board look like this pass?* The scan pushes three metric families to the pushgateway; the
alert rules and `board.sh --machine` are their consumers (they live in
`argocd/resources/pushgateway/prometheusrule.yaml`, not in this island). Every push is a report,
never a gate: an unreachable pushgateway is one stderr line and dispatch proceeds; a jail or
manual run with no pod identity pushes nothing. Terms: [glossary.md](glossary.md),
[docs/glossary.md](../../../docs/glossary.md).

## Interface — the machine half

**[`signals.schema.json`](signals.schema.json)** holds the families, their grouping keys and
labels.

| Requirement | Governs (schema) | Status |
|---|---|---|
| [SCAN-SIGNAL-PHASE](#scan-signal-phase) | `agent_scan_phase` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_signals.py` over recorded world `push-scan`; the wedge alert's rows are proven by `agents/scan-wedge-alert-test.sh`; no evidence publisher for this root (comparison: `scan-phase-marker`) |
| [SCAN-SIGNAL-DISPATCH](#scan-signal-dispatch) | `agent_dispatch_phase` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_signals.py` over recorded worlds `kube-workflows` and `push-scan`; no evidence publisher for this root (comparison: `dispatch-phase`) · the launcher half → #3890 |
| [SCAN-SIGNAL-CLASS](#scan-signal-class) | `agent_board` | 🚧 WIP → #3448 — rule-labelled tests in `islands/scan/tests/test_signals.py` over recorded world `push-scan`, and in `islands/scan/tests/test_scan_classes.py` over `issue-board`; no evidence publisher for this root (comparison: `item-class`, `item-class-batch`) |
| [SCAN-SIGNAL-REVERT](#scan-signal-revert) | — | ⚑ gap (2026-11-30, PR #3900 → work #3891): no detector of a scan that dispatches the wrong unit, no drill |

The form is the one `islands/scan/specs/README.md` §Rule 5 gives a requirement whose cases are sourced from its page over a recorded world; `#3448` is the open issue that form names (no evidence publisher for this root).

### SCAN-SIGNAL-PHASE

At every phase transition the scan pushes `agent_scan_phase_start_timestamp{pod}` (now) and
`agent_scan_in_deterministic{pod}` (1 = the deterministic pass, 0 = blocked on a dispatched
session) to group `job=agent_scan_phase, namespace=<ns>` (`scan_phase`, `coordinator-scan.sh:309`).
Nothing is pushed before the first transition, by design: until then pod lifetime IS the phase
duration, so `AgentCoordinateScanWedged`'s no-marker branch measures it exactly — including a scan
wedged before the script runs (homelab#103: stuck in `git clone`, holding the mutex). The alert
fires when a `coordinate-*`/`switchboard-*` pod (a `switchboard-*` pod: unverified, no row) has run > 900 s with no marker, or has been in the
deterministic phase > 900 s by its marker; a marker older than the pushgateway's restart is not
trusted (unverified, no row). Both conditions count only while the pod is `Running`, and the alert fires once its condition has held for 2 minutes — unverified, no row: no row is read inside the 2 minutes, and no row has a pod that stopped with no marker. The single-writer assumption is the `coordinator-scan` mutex; without it two scans in one
namespace would trade markers and fall back to the pod-lifetime branch (a false positive, never a
missed wedge) — unverified, no row.

The component's entry is `python -m scan_island.signals phase <phase>`. `dispatch` pushes
`agent_scan_in_deterministic` 0, `deterministic` pushes 1; any other phase pushes nothing, prints one
line on standard error and exits 0.

The pod is `SCAN_PHASE_POD`, or `HOSTNAME` when that is unset or empty (unset: unverified, no row — every row sets it empty); with neither, nothing is
pushed and no line is printed on standard error. The namespace is `SCAN_PHASE_NS`; when that is unset or empty it is the content of
`/var/run/secrets/kubernetes.io/serviceaccount/namespace`, and `unknown` when that file cannot be
read — unverified, no row: every row sets `SCAN_PHASE_NS`.

The gateway is `AGENT_PUSHGATEWAY_URL`. Set and empty, nothing is pushed and no line is printed on standard error. Unset, it is
`http://prometheus-pushgateway.monitoring.svc.cluster.local:9091` (the old member's default,
`coordinator-scan.sh:332`, and the address the world's `provenance.yaml` names) — unverified, no row: a
case with the variable unset would call the live gateway.

The push is one `POST` to `<gateway>/metrics/job/agent_scan_phase/namespace/<namespace>` carrying both
samples; `agent_scan_phase_start_timestamp` is the wall clock at the call, in whole seconds. Each metric
name is preceded by its `# TYPE <name> gauge` and `# HELP <name> <text>` lines, the text the one the
gateway already serves for that name — unverified, held by an unlabelled case. A push the gateway
refuses, or one whose connection fails, is one line on standard error; a push the gateway accepts prints no line. The exit is 0 in every case.

**World:** `push-scan` ([worlds/README.md](worlds/README.md#recorded-pushgateway-worlds)).

#### What does a phase transition push?

Legend: the rows hold `SCAN_PHASE_NS=platform-agents`. `pod` names the variable that carries the pod's
name and its value, the other of `SCAN_PHASE_POD` / `HOSTNAME` being empty; `none` leaves both empty. In
`gateway`, `answers` is the world as recorded. `request?` is the one request the gateway received, or
`none`; no row makes a second. `in_deterministic?` is the value of the
`agent_scan_in_deterministic{pod="<pod>"}` sample of that request's body, `not pushed` when there is no
request. `stderr lines?` is the number of lines on standard error.

Where a request is made, its body also holds `agent_scan_phase_start_timestamp{pod="<pod>"}` with a whole
number of seconds read from the wall clock — unverified in the cells: a case checks that it lies between
its own start and end.

| description | world | phase | pod | gateway | request? | in_deterministic? | stderr lines? | exit? |
|---|---|---|---|---|---|---|---|---|
| into-dispatch | push-scan | `dispatch` | `SCAN_PHASE_POD=coordinate-perstack-7g2tl` | answers | `POST /metrics/job/agent_scan_phase/namespace/platform-agents` | 0 | 0 | 0 |
| back-to-deterministic | push-scan | `deterministic` | `SCAN_PHASE_POD=coordinate-perstack-7g2tl` | answers | `POST /metrics/job/agent_scan_phase/namespace/platform-agents` | 1 | 0 | 0 |
| pod-from-hostname | push-scan | `dispatch` | `HOSTNAME=coordinate-perstack-7g2tl` | answers | `POST /metrics/job/agent_scan_phase/namespace/platform-agents` | 0 | 0 | 0 |
| unknown-phase | push-scan | `streaming` | `SCAN_PHASE_POD=coordinate-perstack-7g2tl` | answers | none | not pushed | 1 | 0 |
| no-gateway | push-scan | `dispatch` | `SCAN_PHASE_POD=coordinate-perstack-7g2tl` | `AGENT_PUSHGATEWAY_URL` set and empty | none | not pushed | 0 | 0 |
| no-pod-identity | push-scan | `dispatch` | none | answers | none | not pushed | 0 | 0 |
| refused-push | push-scan | `dispatch` | `SCAN_PHASE_POD=coordinate-perstack-7g2tl` | the push is answered 503 | `POST /metrics/job/agent_scan_phase/namespace/platform-agents` | 0 | 1 | 0 |
| connection-fails | push-scan | `dispatch` | `SCAN_PHASE_POD=coordinate-perstack-7g2tl` | the push's connection is closed without an answer | `POST /metrics/job/agent_scan_phase/namespace/platform-agents` | 0 | 1 | 0 |

#### When does AgentCoordinateScanWedged fire?

**World:** `promtool` — the fixture in `agents/scan-wedge-alert-test.sh` (the replay family `scan-wedge-alert`) over the rule in `argocd/resources/pushgateway/prometheusrule.yaml`, both outside this island; no case of this island's suite runs them.

The series the rows name are the ones `#### What does a phase transition push?` pushes: `agent_scan_phase_start_timestamp` and `agent_scan_in_deterministic`, labelled `pod`, in the group `job=agent_scan_phase, namespace=<ns>`.

Legend: every row is one `coordinate-*` pod that started at 0 s; times are from that start. pod `Running` is the time the pod's phase is `Running`. `marker` gives the two pushed samples from the minute the series first carries them, `none` when nothing was pushed. `read at` is when the alert is read.

| description | world | pod `Running` | marker | read at | fires? |
|---|---|---|---|---|---|
| streaming-ride-19m | promtool | throughout | from 3 min: phase start 180 s, `in_deterministic` 0 | 19 min | no |
| streaming-ride-31m | promtool | throughout | from 3 min: phase start 180 s, `in_deterministic` 0 | 31 min | no |
| no-marker-5m | promtool | throughout | none | 5 min | no |
| no-marker-19m | promtool | throughout | none | 19 min | yes |
| back-in-deterministic-9m | promtool | throughout | from 2 min: phase start 120 s, `in_deterministic` 0; from 11 min: phase start 600 s, `in_deterministic` 1 | 19 min | no |
| back-in-deterministic-18m | promtool | throughout | from 2 min: phase start 120 s, `in_deterministic` 0; from 11 min: phase start 600 s, `in_deterministic` 1 | 28 min | yes |
| marker-outlives-its-pod | promtool | for the first 5 minutes | from 1 min: phase start 60 s, `in_deterministic` 1 | 30 min | no |

The same fixture asserts three more things about a gap in the pod metrics: a gap shorter than 5 minutes keeps a firing alert firing, a longer one resets the 2-minute hold, and a change of the metrics' `instance` label stays one alert. `argocd/resources/pushgateway/scan-wedge-pgw-witness.promtool-test` asserts that a scrape gap does not drop a firing wedge, and that a pushgateway reschedule silences a firing wedge once 5 minutes have passed. These are properties of the rule alone and have no row here.

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-SIGNAL-PHASE.md"

</details>

### SCAN-SIGNAL-DISPATCH

After each dispatch whose pod the launcher created (the launch exited 0), the scan publishes the coordinator-owned phases above the launcher (FU-160); a refused or failed launch is stamped by nothing ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)):
`agent_dispatch_phase_seconds{phase="ring-to-scan"}` — from the Workflow's `creationTimestamp` to
the script's start, emitted only when a doorbell submitted that Workflow (every row is an edge wake; an edge wake of a cron-submitted scan has no row) — and
`{phase="scan"}`, from the script's start (or the previous dispatch) to this one; grouping
`job=agent_dispatch_phase/project/<main-repo>/role/coordinator-scan[/base/<lane base>]`. It also
stamps `agent_dispatch_edge_woken_timestamp` or `agent_dispatch_cron_woken_timestamp` (two
metric names, so an edge dispatch never deletes the record of the last cron one) and a per-clause
`agent_dispatch_wake_clause_timestamp`. The wake
source is read off the scan's own Workflow object: a cron-submitted one carries
`workflows.argoproj.io/cron-workflow`. A cron-submitted scan that a ring was waiting for counts as edge-woken too (below). `AgentDispatchCronWoken` fires on ≥ 2 cron-woken dispatches
on one (project, base) lane in 24 h — a dead doorbell edge, with an id. The launcher half
(`coordinator-session.sh`) publishes `agent_dispatch_phase_seconds{phase="coordinator-spinup"}` (from the start of the gate's read, before the pod's `create`, to `condition=Ready`) and `{phase="coordinator-session"}` (Ready to the end of the headless
tick's log stream) to `job=agent_dispatch_phase/project/<main-repo>/role/coordinator`, the family
re-pushed whole each time; a detached pod pushes its `coordinator-session` row into its own group
`role/coordinator-pod`. ⚖ The `scan` sample then includes the wait for Ready, at most 180 s, which the launcher's own `coordinator-spinup` row counts too (unverified — expected to hold, no row); the alternative stamps before the launch, a wake for a dispatch that may be refused.

> **External:** MUST — [Argo Workflows · CronWorkflow](https://argo-workflows.readthedocs.io/en/latest/cron-workflows/) (page and anchor not read this session — verify during implementation) — the controller labels a submitted Workflow `workflows.argoproj.io/cron-workflow`; observed in the recorded world `kube-workflows`: its 6 cron-submitted Workflows (`probe-platform-*`, `review-platform-*`) carry the label with their CronWorkflow's name, and its 28 Sensor-submitted ones (`coordinate-perstack-*`, `review-perstack-*`) carry `events.argoproj.io/sensor` and no such label.

The component's entry is `python -m scan_island.signals dispatch <project> --scan-start <epoch> [--mark <epoch>] [--clause <clause>] [--unit <unit>] [--base <base>]`, one call per dispatch. `<project>` is the stack's main repo. `--scan-start` is the whole second at which the scan's process started. `--mark` is the whole second of the scan's previous dispatch; absent, it is the scan start. ⚖ The scan passes both and the entry keeps nothing between two calls; the alternative, an object that lives as long as the scan and holds the mark itself, gives this entry a calling shape the phase and board entries do not have. A call whose arguments do not parse (no `--scan-start`, an unknown flag) exits 2 and requests nothing — unverified, no row.

The pod, the namespace and the gateway are read as [SCAN-SIGNAL-PHASE](#scan-signal-phase) states. With an empty `<project>`, no gateway or no pod, `kubectl` is not called, nothing is requested and no line is printed on standard error. ⚖ No pod pushes nothing, as this page's first paragraph says of every push; the alternative pushes the `scan` sample with no wake stamp.

The wake is read with one `kubectl -n <namespace> get workflows.argoproj.io -o json` per call, bounded to 10 seconds (unverified, no row). The scan's Workflow is the item of that list whose `metadata.name` equals the pod's name. When that item exists and has no label `workflows.argoproj.io/cron-workflow`, the call is edge-woken. When the label is present and not empty the scan is cron-submitted, and the call is edge-woken if a ring was waiting for the scan, else cron-woken. A ring was waiting when `SCAN_RINGS_ABSORBED` is a whole number above 0, or when the same list holds a pending sibling as [SCAN-WAKE-DOORBELL](scan-decision.md#scan-wake-doorbell)'s collapse picks one: a Workflow whose name starts `coordinate`, that is not the scan's own, and whose phase is Pending or unset (unset: unverified, no row); one that itself carries the cron label (a pass fired by hand: unverified, no row), or whose `source` parameter is `scan-pass`, does not count here. `SCAN_RINGS_ABSORBED` is the number of pending rings the scan's own collapse deleted, which the stack's run sets ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)); unset, empty or anything else reads as 0 (empty or anything else: unverified, no row; ⚖ the alternative, a wake that is not measured, drops the stamp of a dispatch whose list was read well). ⚖ An empty label is read as no label, edge-woken, as the old member reads it (`coordinator-scan.sh:1303`); the alternative reads it as not measured — unverified, no row. When the read fails or no item has that name, the wake is not measured: no wake stamp, no `ring-to-scan` sample, and no line on standard error (the old member returns nothing from a failed or unparsable read and stamps neither, `coordinator-scan.sh:1301-1302`; absence of both stamps is “not measured”, never “edge”). A read that exits 0 with a body that is not JSON, no `kubectl` on `PATH` and a read that passes its bound are the same case — unverified, no row. An item with neither that label nor a `creationTimestamp` gets the edge stamp and no `ring-to-scan` sample (`coordinator-scan.sh:1306`) — unverified, no row.

⚖ A cron-submitted scan that found a ring waiting is edge-woken: the ring would have brought a scan of the board within minutes, and the cron took its place. The alternative, the Workflow's label alone, calls that dispatch a dead edge: of the 17 cron-submitted passes of the platform stack that dispatched between 2026-12-23T07:32Z and 2026-12-25T11:32Z, 12 had deleted 1 to 8 waiting rings in their own collapse, and 3 more had a ring posted while they ran, before the stamp. ⚖ Both kinds of ring count, the deleted and the one still pending. The alternative, the deleted ones only, leaves those 3, all on 2026-12-25, and two on one lane fire the alert.

⚖ Any waiting ring counts, not only one for the item dispatched, a unit ring among them (a unit ring: unverified, no row). A dead edge can then hide behind another item's ring. The alternative, matching ring to item, has nothing to match on a full ring, which names no item, and the collapse's lines do not say which ring named one. Such an edge was mostly hidden before as well: a full ring that meets no cron pass starts a scan that makes the dispatch. An edge that is dead while the board is quiet still counts: no ring is waiting for that cron pass.

⚖ A pending ring whose `source` is `scan-pass` does not count: the scan's own launch of an earlier repository posted it ([SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic)), so it is no edge that worked. The alternative counts it, and a cron pass that leaves work in one repository then hides a dead edge in the next. A `scan-pass` ring the collapse deleted does count: an earlier scan posted it, and the collapse's lines carry no source. ⚖ The ring a session posts when it ends counts too, also when this scan started that session (unverified, no row): it carries no source, so it reads like any other, and it is the edge the session's end is meant to give. The cost is that a scan with several launches can count a later dispatch as edge-woken because an earlier session of the same scan has ended. The alternative, comparing each ring's time with the scan's launches, drops the rings of other emitters that came in the same minutes.

⚖ Such a call pushes no `ring-to-scan` sample. The sample measures the scan's own Workflow, which no ring submitted; the alternative, the waiting ring's age, is not known for a ring the collapse has deleted.

The first request is one `POST` to `<gateway>/metrics/job/agent_dispatch_phase/project/<project>/role/coordinator-scan`, followed by `/base/<lane>` when `--base` is given; `<lane>` is the base with every `/` replaced by `-`, and then every character outside `A-Za-z0-9._-` dropped (the dropped characters: unverified, no row). A `--base`, `--clause` or `--unit` that is empty, or empty after that, is left out of the path like an absent flag (`coordinator-scan.sh:1395`, `:1405`, `:1407`) — unverified, no row. Its body holds `agent_dispatch_phase_seconds{phase="scan"}`, the wall clock at the call minus the mark, in whole seconds. For a call whose Workflow has no `workflows.argoproj.io/cron-workflow` label it also holds `agent_dispatch_phase_seconds{phase="ring-to-scan"}`, the scan start minus the Workflow's `creationTimestamp` in whole seconds, and 0 when that is negative. It holds one wake stamp, a sample with no label whose value is the wall clock at the call in whole seconds: `agent_dispatch_edge_woken_timestamp` for an edge-woken call, `agent_dispatch_cron_woken_timestamp` for a cron-woken one, and none when the wake is not measured. It holds no other sample.

With `--clause`, a second `POST` follows to `<gateway>/metrics/job/agent_dispatch_phase/project/<project>/role/coordinator-scan/clause/<clause>`, then `/unit/<unit>` when `--unit` is given, then `/base/<lane>` when `--base` is given. Its body holds one sample, `agent_dispatch_wake_clause_timestamp` with no label, the wall clock at the call in whole seconds. `<unit>` is the class a four- or five-field [unit](glossary.md#unit) carries (`build`, `fix`), given bare; the grouping key keeps the wire name `unit` (`coordinator-scan.sh:1317`). `<clause>` and `<unit>` lose every character outside `A-Za-z0-9._-` — unverified, no row. `--unit` without `--clause` changes no request — unverified, no row.

When `SCAN_JANITOR` is `1` the first request holds no wake stamp and no second request is made; the two duration samples are pushed as on any call. The janitor pass is cron-submitted by design and no doorbell rings for it, so its cron label is not a missed edge and does not count toward `AgentDispatchCronWoken`; its session answers no clause, so no clause group is stamped. A cron-labelled Workflow with `SCAN_JANITOR` `1` pushes no `agent_dispatch_cron_woken_timestamp` — unverified, no row.

A first request the gateway refuses, or one whose connection fails (unverified, no row), is one line on standard error; a call whose requests the gateway accepts prints no line. The second request is made whether or not the first was refused. ⚖ A second request that is refused or fails prints no line (one whose connection fails: unverified, no row); the alternative, a line for each, prints two lines for one unreachable gateway. A call whose arguments parsed exits 0 in every case. Each metric name is preceded by its `# TYPE` and `# HELP` lines as in SCAN-SIGNAL-PHASE — unverified, held by an unlabelled case.

What `AgentDispatchCronWoken` sees is unverified here: it is proven by the alert rule's own promtool fixture, outside this island (`argocd/resources/pushgateway/dispatch-cron-woken.promtool-test`). No row states it.

The launcher's `coordinator-spinup` row is pushed by the `create` entry of [SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic) when it is given `--main-repo <repo>`. After the wait for Ready has answered — ⚖ a wait that fails pushes as well, since the time was spent (`coordinator-session.sh:805-806`); the alternative pushes on Ready only — it makes one `POST` to `<gateway>/metrics/job/agent_dispatch_phase/project/<repo>/role/coordinator` whose body holds one sample, `agent_dispatch_phase_seconds{phase="coordinator-spinup"}`, the whole seconds from the start of the entry's session-pod read to the wait's answer, preceded by its `# TYPE` and `# HELP` lines as in [SCAN-SIGNAL-PHASE](#scan-signal-phase). ⚖ The interval opens at the gate's read, where the old launcher opens it (`coordinator-session.sh:598`); the alternative opens at the create. ⚖ The body holds the spin-up sample alone: the island's `create` stops at Ready, as the old launcher's detached path does (`coordinator-session.sh:823-828`), and the pod pushes its `coordinator-session` row into its own group `role/coordinator-pod`; the alternative re-pushes a family the entry never accumulates. The gateway is read as SCAN-SIGNAL-PHASE reads it; the pod identity is not read. With `--main-repo` absent or empty, or no gateway, no request is made. A refused item or manifest, a live same-key pod, a failed create and a failed pod read (exits 2, 3 and 4) push nothing — the exits 2 and 4: unverified, no row. A push the gateway refuses is one line on standard error, `scan_island.signals: push to <path> refused: HTTP <status>` with `<path>` the request's path, and changes neither stdout nor the exit; a push whose connection fails is the same — unverified, no row. When its create succeeds the entry prints the one line `created <namespace>/<pod>` on stdout, `<pod>` being `coordinator-<repo>-<item key>` from the item's `repo=` and `item=` tokens, every character outside `a-z0-9-` replaced by `-` in each, and its exit is 0; stderr is empty unless the wait fails or the spin-up push is refused. A wait that fails prints one line on stderr that starts `scan-island: dispatch: pod not Ready` and leaves stdout and the exit 0 unchanged. A live same-key pod prints one line on stderr that starts `PREFLIGHT REFUSED`; a create that fails prints a first line on stderr that starts `PREFLIGHT REFUSED (atomic)`; both print nothing on stdout and exit 3. A refused item or manifest exits 2 and a failed pod read exits 4, nothing printed on stdout. 🚧 WIP → #3890: the `coordinator-session` row, pushed from inside the pod, has no row: no section of [dispatch.md](dispatch.md) states the pod's command.

**World:** `kube-workflows` ([worlds/README.md](worlds/README.md#recorded-kube-worlds)) and `push-scan` ([worlds/README.md](worlds/README.md#recorded-pushgateway-worlds)) — and the table `#### What does the launcher push for its spin-up?` runs on `kube-sessions` and `push-scan` together, one run serving both; a row's state is the recorded answers with its cells applied.

#### What does a dispatch push for its wake?

Legend: every row calls `dispatch homelab --scan-start <scan start>`, with `--mark <mark>` unless `mark` is `none`, with `SCAN_PHASE_NS=platform-agents` and `SCAN_PHASE_POD=<pod>`; the gateway answers as recorded. The recorded list holds `coordinate-perstack-bhj9j` (no `workflows.argoproj.io/cron-workflow` label, `creationTimestamp` `2026-11-30T03:11:27Z`, which is 1796008287) and `probe-platform-1795999260` (label value `probe-platform`); it holds no item named `coordinate-perstack-7g2tl` or `coordinate-platform-1796008500`. Its only pending siblings are `coordinate-perstack-nk26h` and `coordinate-perstack-pm9cg`, whose `source` parameter is empty. `SCAN_RINGS_ABSORBED` is unset where the cell says `unset`. `first request?` is the one request the gateway received. `ring-to-scan?` is the value of the `agent_dispatch_phase_seconds{phase="ring-to-scan"}` sample of its body and `wake stamp?` the name of its wake stamp sample; `no sample` means the body holds none. `scan?` is the value of its `agent_dispatch_phase_seconds{phase="scan"}` sample: `now − <epoch>` is a whole number between the case's start minus that epoch and the case's end minus it.

The wake stamp's value is a whole number of seconds read from the wall clock — unverified in the cells: a case checks that it lies between its own start and end.

| description | world | pod | workflow list | scan start | mark | `SCAN_JANITOR` | `SCAN_RINGS_ABSORBED` | first request? | ring-to-scan? | scan? | wake stamp? | stderr lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| edge-woken | kube-workflows, push-scan | `coordinate-perstack-bhj9j` | as recorded | 1796008446 | none | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | 159 | now − 1796008446 | `agent_dispatch_edge_woken_timestamp` | 0 | 0 |
| later-dispatch-measures-from-the-mark | kube-workflows, push-scan | `coordinate-perstack-bhj9j` | as recorded | 1796008446 | 1796008500 | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | 159 | now − 1796008500 | `agent_dispatch_edge_woken_timestamp` | 0 | 0 |
| cron-woken | kube-workflows, push-scan | `coordinate-platform-1796008500` | as recorded, and a copy of `probe-platform-1795999260` named `coordinate-platform-1796008500` whose `workflows.argoproj.io/cron-workflow` label is `coordinate-platform`; the phase of `coordinate-perstack-nk26h` and `coordinate-perstack-pm9cg` is `Succeeded` | 1796008446 | none | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | no sample | now − 1796008446 | `agent_dispatch_cron_woken_timestamp` | 0 | 0 |
| cron-submitted-nothing-absorbed | kube-workflows, push-scan | `coordinate-platform-1796008500` | as recorded, and a copy of `probe-platform-1795999260` named `coordinate-platform-1796008500` whose `workflows.argoproj.io/cron-workflow` label is `coordinate-platform`; the phase of `coordinate-perstack-nk26h` and `coordinate-perstack-pm9cg` is `Succeeded` | 1796008446 | none | unset | `0` | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | no sample | now − 1796008446 | `agent_dispatch_cron_woken_timestamp` | 0 | 0 |
| cron-submitted-ring-absorbed ⚖ | kube-workflows, push-scan | `coordinate-platform-1796008500` | as recorded, and a copy of `probe-platform-1795999260` named `coordinate-platform-1796008500` whose `workflows.argoproj.io/cron-workflow` label is `coordinate-platform`; the phase of `coordinate-perstack-nk26h` and `coordinate-perstack-pm9cg` is `Succeeded` | 1796008446 | none | unset | `2` | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | no sample | now − 1796008446 | `agent_dispatch_edge_woken_timestamp` | 0 | 0 |
| cron-submitted-ring-pending ⚖ | kube-workflows, push-scan | `coordinate-platform-1796008500` | as recorded, and a copy of `probe-platform-1795999260` named `coordinate-platform-1796008500` whose `workflows.argoproj.io/cron-workflow` label is `coordinate-platform` | 1796008446 | none | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | no sample | now − 1796008446 | `agent_dispatch_edge_woken_timestamp` | 0 | 0 |
| cron-submitted-own-ring-pending ⚖ | kube-workflows, push-scan | `coordinate-platform-1796008500` | as recorded, and a copy of `probe-platform-1795999260` named `coordinate-platform-1796008500` whose `workflows.argoproj.io/cron-workflow` label is `coordinate-platform`; the `source` parameter of `coordinate-perstack-nk26h` and `coordinate-perstack-pm9cg` is `scan-pass` | 1796008446 | none | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | no sample | now − 1796008446 | `agent_dispatch_cron_woken_timestamp` | 0 | 0 |
| workflow-not-listed | kube-workflows, push-scan | `coordinate-perstack-7g2tl` | as recorded | 1796008446 | none | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | no sample | now − 1796008446 | no sample | 0 | 0 |
| workflow-read-fails | kube-workflows, push-scan | `coordinate-perstack-bhj9j` | the read fails | 1796008446 | none | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | no sample | now − 1796008446 | no sample | 0 | 0 |
| ring-after-start-is-zero | kube-workflows, push-scan | `coordinate-perstack-bhj9j` | as recorded | 1796008200 | none | unset | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | 0 | now − 1796008200 | `agent_dispatch_edge_woken_timestamp` | 0 | 0 |
| janitor-no-wake-stamp | kube-workflows, push-scan | `coordinate-perstack-bhj9j` | as recorded | 1796008446 | none | `1` | unset | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan` | 159 | now − 1796008446 | no sample | 0 | 0 |

#### Which groups does a dispatch push to?

Legend: every row calls `dispatch homelab --scan-start 1796008446` with the flags its cells give (`none` leaves the flag out), `SCAN_PHASE_NS=platform-agents` and `SCAN_PHASE_POD=coordinate-perstack-bhj9j`, the list and the gateway as recorded. In the cells `…` stands for `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator-scan`. `first request?` and `second request?` are the first and the second request the gateway received; `none` means it received no second. `sample in the second request?` is the name of the one sample of that request's body, `no request` when there is none.

| description | world | `--base` | `--clause` | `--unit` | `SCAN_JANITOR` | first request? | second request? | sample in the second request? |
|---|---|---|---|---|---|---|---|---|
| no-lane-no-clause | kube-workflows, push-scan | none | none | none | unset | `…` | none | no request |
| master-lane | kube-workflows, push-scan | `master` | none | none | unset | `…/base/master` | none | no request |
| goal-lane-slash-becomes-dash | kube-workflows, push-scan | `goal/3878-scan-review-reflex` | none | none | unset | `…/base/goal-3878-scan-review-reflex` | none | no request |
| clause-has-its-own-group | kube-workflows, push-scan | none | `changes-requested` | none | unset | `…` | `…/clause/changes-requested` | `agent_dispatch_wake_clause_timestamp` |
| clause-on-a-goal-lane | kube-workflows, push-scan | `goal/3878-scan-review-reflex` | `changes-requested` | none | unset | `…/base/goal-3878-scan-review-reflex` | `…/clause/changes-requested/base/goal-3878-scan-review-reflex` | `agent_dispatch_wake_clause_timestamp` |
| clause-unit-and-lane | kube-workflows, push-scan | `master` | `queued-dispatch` | `build` | unset | `…/base/master` | `…/clause/queued-dispatch/unit/build/base/master` | `agent_dispatch_wake_clause_timestamp` |
| janitor-no-clause-group | kube-workflows, push-scan | none | `changes-requested` | none | `1` | `…` | none | no request |

#### What does a dispatch do when it cannot push?

Legend: every row calls `dispatch <project> --scan-start 1796008446`, with `--clause <clause>` unless `--clause` is `none`, with `SCAN_PHASE_NS=platform-agents`, `SCAN_JANITOR` unset and the list as recorded; an empty `project` is the empty text as the argument. `pod` is the value of `SCAN_PHASE_POD`; `none` leaves it and `HOSTNAME` empty. In `gateway`, `answers` is the world as recorded. `kubectl calls?` is the number of `kubectl` calls and `requests?` the number of requests the gateway received.

| description | world | project | pod | gateway | `--clause` | kubectl calls? | requests? | stderr lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| no-project | kube-workflows, push-scan | empty | `coordinate-perstack-bhj9j` | answers | none | 0 | 0 | 0 | 0 |
| no-gateway | kube-workflows, push-scan | `homelab` | `coordinate-perstack-bhj9j` | `AGENT_PUSHGATEWAY_URL` set and empty | none | 0 | 0 | 0 | 0 |
| no-pod-identity ⚖ | kube-workflows, push-scan | `homelab` | none | answers | none | 0 | 0 | 0 | 0 |
| refused-push | kube-workflows, push-scan | `homelab` | `coordinate-perstack-bhj9j` | every push is answered 503 | none | 1 | 1 | 1 | 0 |
| refused-push-with-clause ⚖ | kube-workflows, push-scan | `homelab` | `coordinate-perstack-bhj9j` | every push is answered 503 | `changes-requested` | 1 | 2 | 1 | 0 |

#### What does the launcher push for its spin-up?

Legend: every row calls `create --item "<item>" --loop-ns platform-agents --manifest <file>` as the tables of [SCAN-DISPATCH-ATOMIC](dispatch.md#scan-dispatch-atomic) do, with the same manifest, and `--main-repo <main repo>` unless `main repo` is `none`. `same-key pod` reads as there: `none` — the recorded list holds no pod named `coordinator-homelab-issue-4242`; `as recorded` — `coordinator-homelab-pr-3911` is recorded `Running`. In `gateway`, `answers` is the world as recorded. `—` in `fault` means no fault. `request?` is the one request the gateway received, `none` when it received none. `spin-up?` is the value of the `agent_dispatch_phase_seconds{phase="coordinator-spinup"}` sample of that request's body, a whole number from 0 to the case's own duration in seconds, rounded up, and `no request` when there is none. `stdout?` is the whole of stdout and `stderr starts?` the start of the first line on stderr; `—` there means it is empty.

| description | world | item | same-key pod | main repo | gateway | fault | request? | spin-up? | stdout? | stderr starts? | exit? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| spin-up-pushed | kube-sessions, push-scan | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | `homelab` | answers | — | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator` | 0 to the case's duration | `created platform-agents/coordinator-homelab-issue-4242` | — | 0 |
| ⚖ not-ready-still-pushes | kube-sessions, push-scan | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | `homelab` | answers | the wait fails | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator` | 0 to the case's duration | `created platform-agents/coordinator-homelab-issue-4242` | `scan-island: dispatch: pod not Ready` | 0 |
| project-is-the-main-repo | kube-sessions, push-scan | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | `agent-runtime` | answers | — | `POST /metrics/job/agent_dispatch_phase/project/agent-runtime/role/coordinator` | 0 to the case's duration | `created platform-agents/coordinator-homelab-issue-4242` | — | 0 |
| ⚖ no-main-repo-no-push | kube-sessions, push-scan | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | none | answers | — | none | no request | `created platform-agents/coordinator-homelab-issue-4242` | — | 0 |
| gateway-disabled | kube-sessions, push-scan | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | `homelab` | `AGENT_PUSHGATEWAY_URL` set and empty | — | none | no request | `created platform-agents/coordinator-homelab-issue-4242` | — | 0 |
| ⚖ refused-push | kube-sessions, push-scan | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | `homelab` | every push is answered 503 | — | `POST /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator` | 0 to the case's duration | `created platform-agents/coordinator-homelab-issue-4242` | `scan_island.signals: push to /metrics/job/agent_dispatch_phase/project/homelab/role/coordinator refused` | 0 |
| live-holder-pushes-nothing | kube-sessions, push-scan | `repo=homelab item=pr-3911 clause=changes-requested` | as recorded | `homelab` | answers | — | none | no request | — | `PREFLIGHT REFUSED` | 3 |
| lost-race-pushes-nothing | kube-sessions, push-scan | `repo=homelab item=issue-4242 clause=queued-dispatch class=fix` | none | `homelab` | answers | the create fails | none | no request | — | `PREFLIGHT REFUSED (atomic)` | 3 |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-SIGNAL-DISPATCH.md"

</details>

### SCAN-SIGNAL-CLASS

Each run of a stack gives every open item that has one its [item class](glossary.md#item-class) and
pushes, once after the stacks loop, `agent_item_class{repo,item,class,who,base} 1` and
`agent_item_class_since_timestamp_seconds{…}` to group `job=agent_board, namespace=<ns>`. The push replaces the
group, so a closed item drops off at the next pass (unverified, no row: the recorded world's gateway does not apply a push). The since-timestamp is carried from the
group's previous state when the FULL label set — `base` included — is unchanged, so an item that
changes lane restarts its clock. Flushing once per pass (not per stack) is what keeps every
stack's rows: the pushgateway replaces per metric name within a group (unverified, no row; the pushgateway's replacement scope was not read this session — verify during implementation).

The component's entry is `python -m scan_island.signals board`. It reads the pass's class rows on
standard input, one per line: `<repo> <item> <class> <who> <base>`, single spaces between the five fields.
The five fields are pushed as given; what produces them for a stack on `SCAN_ISLAND_STACKS` ([switch-over.md](switch-over.md#scan-switch-select)) is the classification below. An empty
line is no row. A line with fewer than five fields is skipped without a line on standard error, and the
other rows are pushed (the old member skips a row that lacks a field, `coordinator-scan.sh:525`). With no row left and no argument `--reads-ok`, nothing is requested, no line is printed on standard error and the exit is 0; the stored group then keeps the last pass's rows (unverified, no row: the recorded world's gateway does not apply a push; the old member returns before any request, `coordinator-scan.sh:504`).

⚖ A row with no base is a line of four fields and is skipped like any short line: the pass that classifies knows its repo's default branch and passes it as the fifth field. The alternative, an entry that reads the default branch itself, gives the entry a read no entry has; the old member fills the base in at this point (`coordinator-scan.sh:528`).

With no row left and the argument `--reads-ok`, the push is one `PUT` to `<gateway>/metrics/job/agent_board/namespace/<namespace>` with an empty body. It is made without the previous-state `GET`. The gateway replaces the whole group with no sample, so every row of the last pass drops off the board and the group's push time is the time of this pass (unverified, no row: the recorded world's gateway does not apply a push). `--reads-ok` is the caller's statement that every read the pass classified from succeeded; the entry does not check it. With at least one row, `--reads-ok` changes nothing: the requests are those of a call without it, and the `POST` carries the rows as `#### What reaches the board?` states (the `POST`'s body with `--reads-ok`: unverified, no row). A `PUT` the gateway refuses, or one whose connection fails (the second unverified, no row), is one line on standard error and exit 0, as for the `POST`. An argument other than `--reads-ok` is ignored, as `board` ignores every other argument.

⚖ A caller that classified nothing because a read failed leaves `--reads-ok` out, or, as the stack's run does, makes no call; the board keeps its stored rows. Those rows are still true, and so are their since-timestamps. Emptying the board on that pass would drop the rows and restart every item's clock, `AgentAttentionStanding`'s 4 h among them. The alternative, a `PUT` on every pass with no row, empties the board on every failed read.

⚖ The board is emptied with a `PUT` that has an empty body, not a `DELETE` of the group. A `DELETE` removes the group together with its push time, so a namespace whose board is empty could not be told apart from one whose scan stopped pushing.

⚖ An argument other than `--reads-ok` is ignored. A misspelt flag then keeps the board, which is the safe side. The alternative, exit 2 as `dispatch` does, makes a caller's typo an erred run.

> **External:** MUST — Prometheus Pushgateway, README § API: a `PUT` replaces every metric of the group the URL names (as [switch-over.md](switch-over.md#scan-switch-report) cites it). Observed on the wire and not read in the README: on Pushgateway 1.11.5, a `PUT` with an empty body to a group that exists leaves the group with no pushed sample and a fresh `push_time_seconds`, and a `DELETE` removes the group. Observed in a seat dry-run against a local Pushgateway 1.11.5 on 2026-12-21; the live gateway reports `pushgateway_build_info{version="1.11.5"}` (read 2026-12-21).

The pod, the namespace and the gateway are read as [SCAN-SIGNAL-PHASE](#scan-signal-phase) states. With no pod (`SCAN_PHASE_POD` and `HOSTNAME` each unset or empty) or no gateway (`AGENT_PUSHGATEWAY_URL` set and empty) nothing is requested, no line is printed on standard error and the exit is 0.

The previous state is one `GET <gateway>/metrics`. The previous since-timestamp of a row is the value of
the `agent_item_class_since_timestamp_seconds` sample whose `job` is `agent_board`, whose `namespace` is
the pass's namespace (a sample equal in the five labels under another `job` or `namespace`: unverified, no row) and whose `repo`, `item`, `class`, `who` and `base` equal the row's; it is carried as
the text the gateway printed, unchanged. A row with no such sample gets the wall clock at the call, in
whole seconds. A row that differs from a stored one only in `who` or `repo` restarts its clock like one
that differs in `class` or `base` — unverified, no row.

The push is one `POST` to `<gateway>/metrics/job/agent_board/namespace/<namespace>` holding, for every
row in the order of standard input, `agent_item_class{repo,item,class,who,base} 1` and
`agent_item_class_since_timestamp_seconds{repo,item,class,who,base} <since>`, and no other sample. Each
metric name is preceded by its `# TYPE` and `# HELP` lines as in SCAN-SIGNAL-PHASE — unverified, held by an
unlabelled case.

When the previous state cannot be read (the `GET` is answered with an error status, or its connection
fails — the second unverified, no row), every row gets the wall clock and the push is made; the failed read prints no line on standard error (the old member
reads an empty answer and gives every row `now`, `coordinator-scan.sh:512-513`, `:546`). A failed read
therefore restarts the since-timestamp of every item.

A push the gateway refuses, or one whose connection fails (unverified, no row), is one line on standard
error and exit 0. A push the gateway accepts prints no line. The exit is 0 on every path of this section.

**World:** `push-scan` ([worlds/README.md](worlds/README.md#recorded-pushgateway-worlds)).

#### What reaches the board?

Legend: every row calls `board` with no argument. The rows hold `SCAN_PHASE_NS=platform-agents` and `SCAN_PHASE_POD=coordinate-perstack-7g2tl`
unless `gateway` says otherwise. `class rows` are the lines on standard input, separated by `;`; `none` is
an empty standard input. `previous state` is the gateway's answer to `GET /metrics`: `as recorded`, the
recording with one named sample's value changed, or `not read` when the row's fault or state leaves the
entry without it. The recording holds eleven items under `agent_board` in namespace `platform-agents`;
among them `agent_item_class_since_timestamp_seconds` for (`homelab`, `issue-3889`, `queued-ready`,
`machine`, `master`) is `1.795999592e+09` and for (`homelab`, `pr-3901`, `riding`, `machine`,
`goal/3878-scan-review-reflex`) is `1.795999894e+09`; it holds no item `issue-4242`, and no sample names `issue-3889` with a label set other than (`homelab`, `queued-ready`, `machine`, `master`). `requests?` lists the
requests the gateway received, in order: `GET` is `GET /metrics`, `POST` is
`POST /metrics/job/agent_board/namespace/platform-agents`; `none` means it received none. `items in the POST?` lists the `item` values of
the `POST` body, each with one `agent_item_class` sample of value `1` and one since sample carrying the
row's five labels; the body holds no other item. `since?` gives, per item of the `POST` in that order and
separated by `;`, the value of its since sample: a quoted text is that text exactly, `now` is a whole
number of seconds between the case's start and end. `no POST` in either column means none was made.
`stderr lines?` is the number of lines on standard error.

| description | world | class rows | previous state | gateway | requests? | items in the POST? | since? | stderr lines? | exit? |
|---|---|---|---|---|---|---|---|---|---|
| one-row | push-scan | `homelab issue-4242 queued-ready machine master` | as recorded | answers | `GET`, `POST` | `issue-4242` | `now` | 0 | 0 |
| several-rows-one-push | push-scan | `homelab issue-4242 queued-ready machine master`; `homelab issue-3889 queued-ready machine master`; `homelab pr-3901 riding machine goal/3878-scan-review-reflex` | as recorded | answers | `GET`, `POST` | `issue-4242`; `issue-3889`; `pr-3901` | `now`; `1.795999592e+09`; `1.795999894e+09` | 0 | 0 |
| unchanged-keeps-since | push-scan | `homelab issue-3889 queued-ready machine master` | as recorded | answers | `GET`, `POST` | `issue-3889` | `1.795999592e+09` | 0 | 0 |
| since-is-read-not-assumed | push-scan | `homelab issue-3889 queued-ready machine master` | the since sample of `issue-3889` changed to `1700000000` | answers | `GET`, `POST` | `issue-3889` | `1700000000` | 0 | 0 |
| class-change-restarts | push-scan | `homelab issue-3889 riding machine master` | as recorded | answers | `GET`, `POST` | `issue-3889` | `now` | 0 | 0 |
| lane-change-restarts | push-scan | `homelab issue-3889 queued-ready machine goal/x` | as recorded | answers | `GET`, `POST` | `issue-3889` | `now` | 0 | 0 |
| short-row-skipped | push-scan | `homelab issue-4242 queued-ready`; `homelab issue-3889 queued-ready machine master` | as recorded | answers | `GET`, `POST` | `issue-3889` | `1.795999592e+09` | 0 | 0 |
| four-fields-no-base-skipped ⚖ | push-scan | `homelab issue-4242 queued-ready machine`; `homelab issue-3889 queued-ready machine master` | as recorded | answers | `GET`, `POST` | `issue-3889` | `1.795999592e+09` | 0 | 0 |
| empty-line-is-no-row | push-scan | an empty line; `homelab issue-3889 queued-ready machine master` | as recorded | answers | `GET`, `POST` | `issue-3889` | `1.795999592e+09` | 0 | 0 |
| no-rows | push-scan | none | not read | answers | none | no POST | no POST | 0 | 0 |
| previous-state-unreadable | push-scan | `homelab issue-3889 queued-ready machine master` | not read | `GET /metrics` is answered 500 | `GET`, `POST` | `issue-3889` | `now` | 0 | 0 |
| refused-push | push-scan | `homelab issue-3889 queued-ready machine master` | as recorded | the push is answered 503 | `GET`, `POST` | `issue-3889` | `1.795999592e+09` | 1 | 0 |
| no-gateway | push-scan | `homelab issue-3889 queued-ready machine master` | not read | `AGENT_PUSHGATEWAY_URL` set and empty | none | no POST | no POST | 0 | 0 |
| no-pod-identity | push-scan | `homelab issue-3889 queued-ready machine master` | not read | answers; `SCAN_PHASE_POD` and `HOSTNAME` empty | none | no POST | no POST | 0 | 0 |

#### What does a pass with no row push?

Legend: the rows hold `SCAN_PHASE_NS=platform-agents` and `SCAN_PHASE_POD=coordinate-perstack-7g2tl` unless `gateway` says otherwise, and the gateway answers as recorded unless `gateway` says otherwise. `class rows` is read as in `#### What reaches the board?`, and `an empty line` is standard input holding one empty line. `argument` is what follows `board` on the command line; `none` means no argument. `requests?` lists the requests the gateway received, in order: `GET` is `GET /metrics`, `POST` is `POST /metrics/job/agent_board/namespace/platform-agents` and `PUT` is `PUT /metrics/job/agent_board/namespace/platform-agents`; `none` means it received none. `PUT body?` is the body of the `PUT`: `empty` is zero bytes, and `no PUT` means none was made. `stderr lines?` is the number of lines on standard error.

| description | world | class rows | argument | gateway | requests? | PUT body? | stderr lines? | exit? |
|---|---|---|---|---|---|---|---|---|
| reads-ok-empties-the-board ⚖ | push-scan | none | `--reads-ok` | answers | `PUT` | empty | 0 | 0 |
| no-flag-keeps-the-board ⚖ | push-scan | none | none | answers | none | no PUT | 0 | 0 |
| reads-ok-with-a-row-pushes-the-row | push-scan | `homelab issue-3889 queued-ready machine master` | `--reads-ok` | answers | `GET`, `POST` | no PUT | 0 | 0 |
| empty-line-only-is-no-row | push-scan | an empty line | `--reads-ok` | answers | `PUT` | empty | 0 | 0 |
| short-row-only-is-no-row | push-scan | `homelab issue-4242 queued-ready` | `--reads-ok` | answers | `PUT` | empty | 0 | 0 |
| other-argument-ignored ⚖ | push-scan | none | `--read-ok` | answers | none | no PUT | 0 | 0 |
| refused-empty-push | push-scan | none | `--reads-ok` | the push is answered 503 | `PUT` | empty | 1 | 0 |
| reads-ok-no-gateway | push-scan | none | `--reads-ok` | `AGENT_PUSHGATEWAY_URL` set and empty | none | no PUT | 0 | 0 |
| reads-ok-no-pod-identity | push-scan | none | `--reads-ok` | answers; `SCAN_PHASE_POD` and `HOSTNAME` empty | none | no PUT | 0 | 0 |

**The classification.** `python -m scan_island.scan.classes <owner/repo> --default-branch <name> --facts <file>` reads what a pass printed ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)) on standard input, the pass's facts file, and the open issue list and the open pull request list, by the same two calls the pass's entries make. For a wait it may read the default branch's rules too (**Who ends a wait** below); that read stops nothing when it fails. It writes nothing and prints one class row, `<repo> <item> <class> <who> <base>`, for each item that has a class: the issues in number order, then the pull requests in number order, then the backlog row. `<repo>` is the name without the owner. `<item>` is `issue-<number>` for an issue, `pr-<number>` for a pull request and `aggregate` for the backlog row. `<base>` of an issue is its block's `Base:` up to the first blank, and the default branch when it declares none or its block does not parse; of a pull request, its base branch; of the backlog row, the default branch.

An open issue gets the first that applies:

1. A `report context-only` line names it, whatever the clause it ends in: no row.
2. It carries `task/goal`: `container machine` when it carries `agent/queued` too, else no row.
3. A `spawn` line of the pass names it: `phantom machine` for the clause `c4c5-redispatch`, `queued-ready machine` for `queued-dispatch`, `riding machine` for any other clause.
4. A `hold` line names it: `queued-held-malformed-block operator` for `body-block-malformed`, `parked-blocked` for `queued-blocked`, with the `who` that **Who ends a wait** below gives, `queued-held-by-ghost operator` for `queued-held-by-ghost`, `footprint-held operator` for `footprint`, `cap-held operator` for `pr-cap-per-base`, `deferred-capacity machine` for `wip-ceiling` and `item-session-in-flight`, and `guarded-path operator` for every `hold structural` line.
5. A `report c4c5-undecidable` line names it: `strike-held operator`; a `report c4c5-block-malformed` line: `strike-held operator` too.
6. It carries `agent/error` or `agent/blocked`: no row.
7. It carries `agent/in-progress`: `riding machine` when its number is in `live_workers` or `session_pods` of the facts file or an open pull request strongly links it (as [SCAN-CLAUSE-PHANTOM](scan-decision.md#scan-clause-phantom) defines the link), else `phantom machine` (`session_pods`: unverified, no row).
8. It carries `agent/review`: `phantom operator` when no open pull request strongly links it, else no row.
9. It carries `agent/queued`: `queued-ready machine`.
10. No row.

An open pull request gets `riding machine` when a `spawn` line names it, else `arbitrate-standing operator` when it carries `agent/arbitrate`, else `ci-red-held machine` when a `report ci-red-held` line names it, else no row (which of two wins, and pull requests after issues in the output: unverified, no row). When at least one open issue carries `agent-fix` and no label that starts with `agent/`, the backlog row is `<repo> aggregate backlog-aggregate operator <default branch>`.

**Who ends a wait.** The `who` of a `parked-blocked` row is `machine` when the loop moves every issue the line's `waiting=` names, else `operator`. What the pass cannot read, does not know, or finds waiting on itself is `operator`.

The loop moves an issue when it is in the open issue list of the pass's own repository, carries none of `agent/blocked`, `agent/error`, `direction-change` and `task/goal`, is strongly linked by no open pull request that the loop does not move, and one of these holds:

- it carries `agent/queued`, and a `spawn queued-dispatch` line names it, or a `hold transient wip-ceiling` or `hold transient item-session-in-flight` line does, or a `hold transient queued-blocked` line does and the loop moves every issue that line waits on. An issue that already stands on the path from the waiting issue, that issue itself among them, is not moved;
- it carries `agent/in-progress` or `agent/review`, and its number is in `live_workers` or `session_pods` of the facts file, or a `spawn` line names it, or an open pull request strongly links it.

The loop moves a pull request when its author is the worker App (`WORKER_AUTHOR`, `app/homelab-agents-1234` without it), it carries none of `agent/blocked`, `agent/error` and `agent/arbitrate`, and one of these holds:

- **a session has it**: a `spawn` line names it, or the blocker it links is in `live_workers` or `session_pods`, or a `report` line names it whose word after `report` ends in `-worker-live` or `-session-in-flight`;
- **a step without a session comes next**, which takes all of these:
  - it is armed and carries no label;
  - no `report` line names it, except `changes-requested-rereview-pending`;
  - its merge state is `BEHIND`, `BLOCKED` or `CLEAN`;
  - it has a check, and every check of it is *clean* or *running*. Clean is a check run concluded `SUCCESS`, `NEUTRAL` or `SKIPPED`, and a commit status in the state `SUCCESS`. Running is a check run with an empty conclusion and the status `QUEUED` or `IN_PROGRESS`, and a commit status in the state `PENDING`. A check run concluded `CANCELLED` is left out when another check run of its name was not cancelled;
  - every context that the default branch's rules require is among its checks;
  - its review decision is `REVIEW_REQUIRED` and its latest reviews are none, or all `DISMISSED`; or it is `CHANGES_REQUESTED` and the `changes-requested-rereview-pending` line names it; or it is `APPROVED`, and the merge state is not `BLOCKED` or a check is running.

The required contexts are read where the reviewer reads them, in the default branch's rules, as [SCAN-REFLEX-PICK](review-reflex.md#scan-reflex-pick) states: no list of them stands here or in the code. The read is one `gh api repos/<owner/repo>/rules/branches/<default branch>`, made at most once a run, and only for a pull request that every other condition lets through.

A state that this list does not name is not moved: the wait is the operator's.

Unverified, no row: a wait through more than one further issue; two issues that both wait on a third; a merge state, a conclusion or a check status that no row names; a pull request whose `author` is `null`; `WORKER_AUTHOR` set to another login; a rules read whose answer has another shape than the reviewer accepts, which counts as one that fails.

⚖ An `agent/review` issue with no pull request is the operator's (7), and the island never puts `agent/queued` back on it. The old script still does so when it runs, 900 s after the issue's last change, when no merged pull request mentions it. For a stack whose scan the island runs, that is the old script's daily run and any scan under `SCAN_ISLAND_FALLBACK` ([SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)); the row can then end before its 4 h. `AgentAttentionStanding` reads `phantom` rows whose `who` is `operator` and pages when one has stood for 4 h; a merge that is still closing its issue is gone long before that. The alternative, the old script's move back to `agent/queued`, pays for merged work again when it is wrong. In the 7 days to 2026-12-24 the old script made that move on no issue and refused it 39 times, because a merged pull request mentioned the issue.

⚖ An abandoned issue is `phantom machine` (2 and 6): the pass sends its ride again by itself, on every pass until one runs, so nobody has to act. The alternative, `operator` for every `phantom` row, pages a person for what the next scan does. ⚖ One whose block the parser refuses is `strike-held operator` (4), as a queued issue with such a block is the operator's (3): the pass sends no ride until somebody repairs the block. The alternative, the old script's `machine`, tells nobody.

⚖ The classes come from the pass's lines first and the labels second. The alternative, a class on every line the pass prints, changes the output that every table of SCAN-LANE-WALK states. A unit that lost its lane gets no line from the pass, so 6 and 8 decide it from its labels.

⚖ An item held by the ceiling or by its own running session is `deferred-capacity machine`; the old script gave it no row. The alternative leaves a queued item off the board while it waits for room.

⚖ An issue that the pass reports `context-only` (its repository runs no workers, [SCAN-LANE-WALK](scan-decision.md#scan-lane-walk)) gets no row, as with the old script: a queued one, a queued Goal and an abandoned `agent/in-progress` one alike. The alternative, the row its labels give (`queued-ready`, `container`, `phantom`), waits on a machine that never comes.

⚖ An issue that carries `agent/blocked` or `agent/error` gets no row, as with the old script (6); this includes one the pass has just parked. The alternative pages the operator for every wait that intake already owns.

⚖ A wait is the machine's only on evidence that the loop moves the blocker next. The alternative, `operator` for every wait, pages for work under way: in the 7 days to 2026-12-25 `AgentAttentionStanding` fired for 11 waiting issues, most of them behind a blocker that was being worked on. The other alternative, `machine` unless a sign says a person is needed, turns every sign the pass does not read into a wait that nobody is told of.

⚖ A re-review line alone does not make a pull request the machine's. `changes-requested-rereview-pending` is printed before the checks, the arming and the merge state are read ([SCAN-CLAUSE-PR](scan-decision.md#scan-clause-pr)), and the reviewer takes no pull request that is un-armed, `DIRTY`, a draft or not green ([SCAN-REFLEX-PICK](review-reflex.md#scan-reflex-pick)). The alternative, the line alone, hides a red or un-armed pull request that no lane takes.

⚖ A draft is the operator's because it is not armed: GitHub disarms a pull request that is converted to a draft (reason "Pull request was converted to draft", read on #5207 and #5209, 2026-12-25). The two list calls do not read `isDraft`. The alternative, one more field in the call, changes a read that every entry of the pass shares. A draft that is armed is not told apart (unverified, no row).

⚖ A commit status has a `state` and no conclusion. `FAILURE` and `ERROR` are the operator's when no line names the pull request. `PENDING` is a check that runs. `EXPECTED` is the operator's: nothing has reported yet, and nothing says that something will. A check run counts as running only in `QUEUED` and `IN_PROGRESS`; `WAITING` is a run held at a gate. The alternative, every state but a failure is running, is silent about a check that never reports.

⚖ A pull request without one of the required contexts is the operator's, and so is one with no check at all. The reviewer takes neither, so nothing the pass sees moves it. The alternative, "no check failed", calls a pull request whose CI never started, or on which a sentinel never reported, the machine's. The cost: in the minutes between a push and the first report the wait reads `operator`.

⚖ The required contexts come from the rules read, one call. The alternative, their names on this page, is a second list that is wrong as soon as the ruleset changes. ⚖ When that read fails the wait is the operator's. The alternative is the reviewer's own choice, that nothing is required; there a wrong answer costs one early review, here it hides a wait. ⚖ A repository whose rules require nothing needs only clean or running checks, as for the reviewer. The alternative, `ci` by name, asks for a check that nothing there says must exist.

⚖ A cancelled check run beside another run of its name is left out, as the updater and the reviewer leave it out. The alternative reads it as a failure, and about a third of the worker's pull requests carry one.

⚖ An approval beside `REVIEW_REQUIRED` is the operator's. Such a pull request waits for a code owner or for the second reviewer, and the two lists do not tell the two apart. The alternative, the machine's, leaves a code owner's wait to `BlockingCodeownerParkWaiting` alone, and the board would say that nobody has to act. An approval that a push dismissed does not count: the reviewer comes again. A review that only comments is the operator's, since no rule here says what follows it.

⚖ An approved pull request that is `BLOCKED` with no check running is the operator's: something other than a review or a run holds it, and the lists do not say what. The alternative, the machine's because GitHub merges next, is silent when GitHub never does.

⚖ `agent/blocked`, `agent/error` and `agent/arbitrate` on the pull request make the wait the operator's, also while a session has it. They mean that a person or a ruling comes next, whatever the session does. The alternative, the session first, reads `machine` until that session ends. ⚖ Any other label makes it the operator's unless a session has it. A worker's pull request in ordinary review carries none, and a label says that something other than the next review moves it. The alternative, a list of the harmful ones, misses the next one that is added.

⚖ A red check that the fleet shares (`ci-red-held`) is the operator's here, although the pull request's own row is `machine`: the red on the default branch needs a fix that no line of this pass shows. The alternative, `machine` as for the pull request, is silent while nobody mends the default branch.

⚖ A merge state GitHub has not computed (`UNKNOWN`) is the operator's for that pass. The next pass reads it again; the cost is that the wait's clock restarts. The alternative, the machine's, says that a pull request flows when GitHub has not said so.

⚖ A queued issue with an open pull request is moved by its own line only, as without one. The alternative, moved by its pull request, passes over an issue that the pass holds.

⚖ Only the worker App's pull requests are moved, also while a session works on the blocker. The scan sends no fix round to another author's. The alternative, any author, calls a pull request that a person is writing the machine's. ⚖ An empty review decision is the operator's: no rule of the repository asks for a review, and the updater asks for an approval of its own that these lists do not settle. The alternative reads it as approved.

⚖ While a session has the blocker, every pull request of the worker App that links it counts as moved. The facts file names the issue a session works on, not the pull request. The alternative, only a pull request that a line names, calls most rides the operator's; the cost ends with the pod.

⚖ A `blocked-on:` marker counts when a line of the pass reports it. The marker holds the units of the entries that read it, so on a pull request in ordinary review, where no entry reads it, the reviewer still moves next. The alternative reads the comments of every blocker's pull request, a call per wait.

⚖ A session that hangs and a reviewer that never comes are not told apart from ones that work. `WorkerPrNoActorStalled` covers a part of that: it fires when nothing has touched a pull request for 3 h, but only for one that is not a draft and whose head is named `fix/issue-<n>-…`, and not while the pull request waits for a code owner or it or its issue is parked. A worker's pull request with another head name is covered by nothing here. The alternative, a clock in this entry, needs a read of what happened last.

⚖ One re-review never comes: GitHub shows the CHANGES_REQUESTED on the newest content commit, the re-review line is printed by the commit's time, and the reviewer holds the pull request ([SCAN-REFLEX-PICK](review-reflex.md#scan-reflex-pick), `cr-moved-held`). The wait reads `machine` here (unverified, no row). The alternative reads the commits and reviews of each such pull request, two calls a wait, for a state that page counts in none of 62.

⚖ Issues that wait on each other are the operator's, since no scan ends such a ring. ⚖ A blocker in another repository is the operator's, since the pass reads one repository. ⚖ A queued blocker with no line is the operator's: it lost its lane or the pass did not decide it, and the lines do not say which. The alternative, `machine` for each, is silent when the wait never ends.

⚖ A blocker whose session hangs counts as moved while its pod is live. A ride's pod ends after 4 h at the latest and a session's after 1 h. The alternative, a clock in this entry, needs a read of what happened last.

⚖ Four classes the old script pushed have no row here: `blockpark` (the pass has no such cap), `queued-held` (it told a queued issue with closed dependencies from one with none), `orphan-unarmed`, and `parked-infeasible` on a pull request in conflict, which is `riding` while its session runs. The alternative keeps names that no alert or panel would tell apart from the ones above. `AgentAttentionStanding` keeps its terms for `blockpark` and `parked-infeasible`; they match nothing.

A list, or a facts file, that cannot be read stops the entry before any row, and so does an open pull request without its `author` or its `latestReviews`: nothing on standard output, one line starting `UNREADABLE: ` on standard error (that line: unverified, no row), exit 4 (of these the open issue list and the missing `latestReviews` have a row). Otherwise it exits 0.

**World (the six tables below; the last two also `pr-board`, for the rules read):** `issue-board` ([worlds/README.md](worlds/README.md#recorded-worlds-worldsname--here)): a row's state is the recorded answer with the row's cells and the table's legend applied as value overrides; the pass's lines and the facts file are inputs of the row, not something the world holds.

#### Which class does an open issue get?

Legend: every row runs the entry for `teststuffstash/homelab` with `--default-branch master`. #3887 is the only open issue that carries any label, and `labels` are all it carries. `block` is its machine block: that one line, or `refused`, a block that holds the line `Base: goal/x` twice, which the parser refuses. `pass line` is all of standard input, `none` an empty one. `live` is `yes` when #3887 is in `live_workers`, and `session_pods` is empty. `linked by an open pull request` is `yes` when the body of an open pull request holds `Implements #3887`, which strongly links #3887, and otherwise no open pull request names #3887. No open pull request carries a label. `class, who and base?` are the last three fields of the one line printed, whose first two are `homelab issue-3887`; `no row` is an empty standard output. Every row exits 0.

| description | world | labels | block | pass line | live | linked by an open pull request | class, who and base? |
|---|---|---|---|---|---|---|---|
| queued-and-spawned | issue-board | `agent/queued` | `Base: goal/x` | `spawn queued-dispatch\|homelab\|issue-3887\|build goal/x` | no | no | `queued-ready machine goal/x` |
| queued-lost-its-lane ⚖ | issue-board | `agent/queued` | `Base: goal/x` | none | no | no | `queued-ready machine goal/x` |
| queued-waits-on-an-issue | issue-board | `agent/queued` | `Base: goal/x` | `hold transient queued-blocked teststuffstash/homelab#3887 waiting=#3448` | no | no | `parked-blocked operator goal/x` |
| queued-behind-a-ghost | issue-board | `agent/queued` | `Base: goal/x` | `hold transient queued-held-by-ghost teststuffstash/homelab#3887 ghost=#3448` | no | no | `queued-held-by-ghost operator goal/x` |
| queued-footprint-held | issue-board | `agent/queued` | `Base: goal/x` | `hold transient footprint teststuffstash/homelab#3887 overlaps=#3448` | no | no | `footprint-held operator goal/x` |
| queued-over-the-pr-cap | issue-board | `agent/queued` | `Base: goal/x` | `hold transient pr-cap-per-base teststuffstash/homelab#3887 base=goal/x armed=3 cap=3` | no | no | `cap-held operator goal/x` |
| queued-under-the-ceiling ⚖ | issue-board | `agent/queued` | `Base: goal/x` | `hold transient wip-ceiling teststuffstash/homelab#3887 live=10 ceiling=10` | no | no | `deferred-capacity machine goal/x` |
| queued-behind-its-session ⚖ | issue-board | `agent/queued` | `Base: goal/x` | `hold transient item-session-in-flight teststuffstash/homelab#3887` | no | no | `deferred-capacity machine goal/x` |
| queued-on-a-guarded-path | issue-board | `agent/queued` | `Base: goal/x` | `hold structural pin-only-guarded teststuffstash/homelab#3887 guarded=policy/x` | no | no | `guarded-path operator goal/x` |
| queued-with-a-broken-block | issue-board | `agent/queued` | refused | `hold fail-closed body-block-malformed teststuffstash/homelab#3887` | no | no | `queued-held-malformed-block operator master` |
| queued-where-no-worker-runs ⚖ | issue-board | `agent/queued` | `Base: goal/x` | `report context-only teststuffstash/homelab#3887 queued-dispatch` | no | no | no row |
| queued-goal-where-no-worker-runs ⚖ | issue-board | `task/goal`, `agent/queued` | `Base: goal/x` | `report context-only teststuffstash/homelab#3887 goal-decompose` | no | no | no row |
| abandoned-where-no-worker-runs ⚖ | issue-board | `agent/in-progress` | `Base: goal/x` | `report context-only teststuffstash/homelab#3887 c4c5-redispatch` | no | no | no row |
| in-progress-with-a-worker | issue-board | `agent/in-progress` | `Base: goal/x` | none | yes | no | `riding machine goal/x` |
| in-progress-with-a-pull-request | issue-board | `agent/in-progress` | `Base: goal/x` | none | no | yes | `riding machine goal/x` |
| in-progress-backed-by-nothing ⚖ | issue-board | `agent/in-progress` | `Base: goal/x` | none | no | no | `phantom machine goal/x` |
| dead-ride-sent-again ⚖ | issue-board | `agent/in-progress` | `Base: goal/x` | `spawn c4c5-redispatch\|homelab\|issue-3887\|build goal/x` | no | no | `phantom machine goal/x` |
| dead-goal-child-held | issue-board | `agent/in-progress` | `Base: goal/x` | `report c4c5-undecidable teststuffstash/homelab#3887 recent` | no | no | `strike-held operator goal/x` |
| dead-ride-with-a-broken-block ⚖ | issue-board | `agent/in-progress` | refused | `report c4c5-block-malformed teststuffstash/homelab#3887` | no | no | `strike-held operator master` |
| review-with-its-pull-request | issue-board | `agent/review` | `Base: goal/x` | none | no | yes | no row |
| review-without-a-pull-request ⚖ | issue-board | `agent/review` | `Base: goal/x` | none | no | no | `phantom operator goal/x` |
| review-in-closeout | issue-board | `agent/review` | `Base: goal/x` | `spawn merged-closeout\|homelab\|issue-3887 goal/x` | no | no | `riding machine goal/x` |
| parked ⚖ | issue-board | `agent/blocked` | `Base: goal/x` | none | no | no | no row |
| errored ⚖ | issue-board | `agent/error` | `Base: goal/x` | none | no | no | no row |
| goal-queued | issue-board | `task/goal`, `agent/queued` | `Base: goal/x` | none | no | no | `container machine goal/x` |
| goal-not-queued | issue-board | `task/goal` | `Base: goal/x` | none | no | no | no row |

#### Which class does an open pull request get?

Legend: as in the table above, but no open issue carries any label. The pull request is #3901, whose base branch is `goal/3878-scan-review-reflex`; `labels` are all it carries, `none` no label. `row?` is the whole of standard output, `none` an empty one.

| description | world | labels | pass line | row? |
|---|---|---|---|---|
| pr-spawned | issue-board | none | `spawn changes-requested\|homelab\|pr-3901 goal/3878-scan-review-reflex` | `homelab pr-3901 riding machine goal/3878-scan-review-reflex` |
| pr-waits-for-a-ruling | issue-board | `agent/arbitrate` | none | `homelab pr-3901 arbitrate-standing operator goal/3878-scan-review-reflex` |
| pr-red-with-the-fleet | issue-board | none | `report ci-red-held teststuffstash/homelab#3901 master-red ci/test` | `homelab pr-3901 ci-red-held machine goal/3878-scan-review-reflex` |
| pr-that-flows | issue-board | none | none | none |

#### What does a repository's classification print?

Legend: every row runs the entry for `teststuffstash/homelab` with `--default-branch master`, an empty standard input and a facts file whose lists are empty. `labelled issues` are the only open issues that carry a label, each with the labels and the block's `Base:` the cell gives, `no Base` a body without a block; no open pull request names one of them or carries a label. `rows?` are the lines of standard output, in order, separated by `;`. `none` is no labelled issue, no fault, or an empty standard output.

| description | world | labelled issues | fault | rows? | exit? |
|---|---|---|---|---|---|
| issues-in-order-then-the-backlog | issue-board | #3887: `agent-fix`, `agent/queued`, Base `goal/x`; #3448: `agent-fix`, `agent/review`, no Base; #3886: `agent-fix`, no Base | none | `homelab issue-3448 phantom operator master`; `homelab issue-3887 queued-ready machine goal/x`; `homelab aggregate backlog-aggregate operator master` | 0 |
| nothing-to-classify | issue-board | none | none | none | 0 |
| unreadable-list-prints-nothing | issue-board | #3887: `agent/queued`, Base `goal/x` | the open issue list read fails | none | 4 |
| pull-request-without-its-reviews | issue-board | #3887: `agent/queued`, Base `goal/x` | the open pull request #3901 has no `latestReviews` | none | 4 |

#### Who ends a wait on another issue?

Legend: every row runs the entry as `#### Which class does an open issue get?` states, with #3887 carrying `agent/queued` and the block `Base: goal/x`. `waiting` is what the pass's line `hold transient queued-blocked teststuffstash/homelab#3887 waiting=<waiting>` names, and `other pass line` is the one line that follows it on standard input, `none` when there is none. `blockers` are the only other open issues that carry a label, each with all its labels; `none` means there is none. #3448 and #3886 are in the recorded open list, and #4242 is not. `live workers` are the numbers in the facts file's `live_workers`, `live sessions` those in its `session_pods`; `none` is an empty list. `pull request` is `none` when no open pull request names one of these issues; `links #<n>` is the recorded pull request #3901 with `Implements #<n>` as its body; the rest of it is as recorded: written by the worker App, armed, `BLOCKED`, `REVIEW_REQUIRED` beside one review, an approval, and every check clean, one of them `ci`. No open pull request carries a label. `who?` is the fourth field of the one line of standard output that starts `homelab issue-3887 parked-blocked `; its last field is `goal/x`. Lines for other issues are not part of the row. Every row exits 0.

| description | world | waiting | blockers | other pass line | live workers | live sessions | pull request | who? |
|---|---|---|---|---|---|---|---|---|
| blocker-sent ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `spawn queued-dispatch\|homelab\|issue-3448\|build master` | none | none | none | `machine` |
| blocker-waits-for-room ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `hold transient wip-ceiling teststuffstash/homelab#3448 live=10 ceiling=10` | none | none | none | `machine` |
| blocker-behind-its-session ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `hold transient item-session-in-flight teststuffstash/homelab#3448` | none | #3448 | none | `machine` |
| blocker-ridden ⚖ | issue-board | `#3448` | #3448: `agent/in-progress` | none | #3448 | none | none | `machine` |
| blocker-in-its-session ⚖ | issue-board | `#3448` | #3448: `agent/in-progress` | none | none | #3448 | none | `machine` |
| blocker-sent-again ⚖ | issue-board | `#3448` | #3448: `agent/in-progress` | `spawn c4c5-redispatch\|homelab\|issue-3448\|build master` | none | none | none | `machine` |
| blocker-in-closeout ⚖ | issue-board | `#3448` | #3448: `agent/review` | `spawn merged-closeout\|homelab\|issue-3448 master` | none | none | none | `machine` |
| blocker-waits-on-a-ridden-issue ⚖ | issue-board | `#3448` | #3448: `agent/queued`; #3886: `agent/in-progress` | `hold transient queued-blocked teststuffstash/homelab#3448 waiting=#3886` | #3886 | none | none | `machine` |
| both-blockers-ridden | issue-board | `#3448,#3886` | #3448: `agent/in-progress`; #3886: `agent/in-progress` | none | #3448, #3886 | none | none | `machine` |
| one-of-two-parked | issue-board | `#3448,#3886` | #3448: `agent/in-progress`; #3886: `agent/blocked` | none | #3448 | none | none | `operator` |
| blocker-waits-on-a-parked-issue ⚖ | issue-board | `#3448` | #3448: `agent/queued`; #3886: `agent/blocked` | `hold transient queued-blocked teststuffstash/homelab#3448 waiting=#3886` | none | none | none | `operator` |
| two-issues-wait-on-each-other ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `hold transient queued-blocked teststuffstash/homelab#3448 waiting=#3887` | none | none | none | `operator` |
| blocker-ridden-with-a-pull-request ⚖ | issue-board | `#3448` | #3448: `agent/in-progress` | none | #3448 | none | links #3448 | `machine` |
| blocker-in-review ⚖ | issue-board | `#3448` | #3448: `agent/review` | none | none | none | links #3448 | `operator` |
| blocker-waits-on-an-issue-with-a-pull-request ⚖ | issue-board | `#3448` | #3448: `agent/queued`; #3886: `agent/in-progress` | `hold transient queued-blocked teststuffstash/homelab#3448 waiting=#3886` | #3886 | none | links #3886 | `machine` |
| blocker-in-another-repository ⚖ | issue-board | `teststuffstash/agent-runtime#3448` | #3448: `agent/in-progress` | none | #3448 | none | none | `operator` |
| blocker-parked-while-ridden ⚖ | issue-board | `#3448` | #3448: `agent/in-progress`, `agent/blocked` | none | #3448 | none | none | `operator` |
| blocker-errored-while-ridden ⚖ | issue-board | `#3448` | #3448: `agent/in-progress`, `agent/error` | none | #3448 | none | none | `operator` |
| blocker-changes-direction ⚖ | issue-board | `#3448` | #3448: `agent/in-progress`, `direction-change` | none | #3448 | none | none | `operator` |
| blocker-is-a-goal ⚖ | issue-board | `#3448` | #3448: `agent/queued`, `task/goal` | `hold transient item-session-in-flight teststuffstash/homelab#3448` | none | #3448 | none | `operator` |
| blocker-queued-with-no-line ⚖ | issue-board | `#3448` | #3448: `agent/queued` | none | none | none | none | `operator` |
| blocker-held-by-a-footprint ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `hold transient footprint teststuffstash/homelab#3448 overlaps=#3886` | none | none | none | `operator` |
| blocker-held-by-the-cap ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `hold transient pr-cap-per-base teststuffstash/homelab#3448 base=master armed=3 cap=3` | none | none | none | `operator` |
| blocker-on-a-guarded-path ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `hold structural pin-only-guarded teststuffstash/homelab#3448 guarded=policy/x` | none | none | none | `operator` |
| blocker-with-a-broken-block ⚖ | issue-board | `#3448` | #3448: `agent/queued` | `hold fail-closed body-block-malformed teststuffstash/homelab#3448` | none | none | none | `operator` |
| blocker-in-progress-with-no-ride ⚖ | issue-board | `#3448` | #3448: `agent/in-progress` | none | none | none | none | `operator` |
| blocker-in-review-with-no-pull-request ⚖ | issue-board | `#3448` | #3448: `agent/review` | none | none | none | none | `operator` |
| blocker-not-admitted ⚖ | issue-board | `#3448` | #3448: `agent-fix` | none | none | none | none | `operator` |
| blocker-not-in-the-list ⚖ | issue-board | `#4242` | none | none | none | none | none | `operator` |

#### Who ends a wait on an issue with a pull request?

Legend: every row runs the entry as `#### Who ends a wait on another issue?` states, with `waiting` `#3448`. `blocker` is all the labels of #3448, and no other open issue but #3887 carries one. `pull request` is the open pull request whose body is `Implements #3448`: #3901, which is armed as recorded, or #3147, which is not. `author` is its author: `worker` is `app/homelab-agents-1234`. `labels` are all its labels. `decision` is its `reviewDecision`, `empty` the empty text. `reviews` are the states of its `latestReviews`, in order, `none` an empty list. `merge state` is its `mergeStateStatus`. `checks` are its checks. `green` is five: the check runs `ci`, concluded `SUCCESS`, and `approve / approve`, concluded `SKIPPED`, and the commit statuses `iac-sentinel`, `management-sentinel` and `opnsense-test-vm`, each in the state `SUCCESS`. `none` is an empty list. Any other cell is `green` with the named check changed: for a commit status the word is its `state`; for a check run `QUEUED`, `IN_PROGRESS` and `WAITING` are its `status`, with an empty conclusion, and any other word is its conclusion; `a second` adds one more check run of that name. `other pass lines` are the lines that follow the `queued-blocked` line on standard input, separated by `;`. `ridden` is `worker` when #3448 is in `live_workers`, `session` when it is in `session_pods`, `no` when it is in neither. `second pull request` is `none`, or #3900 with the body `Implements #3448` too; the rest of #3900 is as recorded: written by the worker App, armed, no label, `CHANGES_REQUESTED` by one of its two latest reviews, `BLOCKED`, its checks `green`. No other open pull request names #3448. The rules read answers as `pr-board` records it: `ci`, `iac-sentinel`, `management-sentinel` and `opnsense-test-vm` are required. `who?` is read as in the table above. Every row exits 0.

| description | world | blocker | pull request | author | labels | decision | reviews | merge state | checks | other pass lines | ridden | second pull request | who? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ordinary-review ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | no | none | `machine` |
| review-waits-for-checks ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `IN_PROGRESS` | none | no | none | `machine` |
| check-queued | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `QUEUED` | none | no | none | `machine` |
| status-pending ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `iac-sentinel` `PENDING` | none | no | none | `machine` |
| check-neutral | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `approve / approve` `NEUTRAL` | none | no | none | `machine` |
| cancelled-beside-a-green-run ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `CANCELLED`, a second `ci` `SUCCESS` | none | no | none | `machine` |
| old-approval-dismissed ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | `DISMISSED` | `BLOCKED` | green | none | no | none | `machine` |
| review-while-behind | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BEHIND` | green | none | no | none | `machine` |
| approved-and-behind ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `APPROVED` | `APPROVED` | `BEHIND` | green | none | no | none | `machine` |
| approved-and-clean | issue-board, pr-board | `agent/review` | #3901 | worker | none | `APPROVED` | `APPROVED` | `CLEAN` | green | none | no | none | `machine` |
| approved-and-checks-run ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `APPROVED` | `APPROVED` | `BLOCKED` | `ci` `IN_PROGRESS` | none | no | none | `machine` |
| changes-requested-and-sent ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | `spawn changes-requested\|homelab\|pr-3901 goal/3878-scan-review-reflex` | no | none | `machine` |
| changes-requested-and-ridden ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | none | worker | none | `machine` |
| changes-requested-in-its-session ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | none | session | none | `machine` |
| worker-live-line-alone | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | `report changes-requested-worker-live teststuffstash/homelab#3901 source=#3448` | no | none | `machine` |
| session-line-alone | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | `report changes-requested-session-in-flight teststuffstash/homelab#3901 item=pr-3901` | no | none | `machine` |
| conflict-worker-live-line | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `DIRTY` | green | `report merge-conflict-worker-live teststuffstash/homelab#3901 source=#3448` | no | none | `machine` |
| red-session-line | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `FAILURE` | `report ci-red-session-in-flight teststuffstash/homelab#3901 item=pr-3901` | no | none | `machine` |
| round-pushed-re-review-next ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | `report changes-requested-rereview-pending teststuffstash/homelab#3901` | no | none | `machine` |
| round-pushed-checks-run ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | `ci` `IN_PROGRESS` | `report changes-requested-rereview-pending teststuffstash/homelab#3901` | no | none | `machine` |
| red-and-sent | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `FAILURE` | `spawn ci-red\|homelab\|pr-3901 goal/3878-scan-review-reflex` | no | none | `machine` |
| conflict-and-sent | issue-board, pr-board | `agent/review` | #3901 | worker | `merge-conflict` | `REVIEW_REQUIRED` | none | `DIRTY` | green | `spawn merge-conflict\|homelab\|pr-3901 goal/3878-scan-review-reflex` | no | none | `machine` |
| in-progress-with-its-pull-request ⚖ | issue-board, pr-board | `agent/in-progress` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | no | none | `machine` |
| both-pull-requests-moved | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | `spawn changes-requested\|homelab\|pr-3900 goal/3874-scan-switch-over` | no | #3900 | `machine` |
| two-pull-requests-while-ridden ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | worker | #3900 | `machine` |
| one-of-two-pull-requests-waits | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | `spawn changes-requested\|homelab\|pr-3901 goal/3878-scan-review-reflex` | no | #3900 | `operator` |
| queued-with-a-pull-request ⚖ | issue-board, pr-board | `agent/queued` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | no | none | `operator` |
| blocker-parked-in-review | issue-board, pr-board | `agent/review`, `agent/blocked` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | no | none | `operator` |
| waits-for-a-codeowner ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | `APPROVED` | `BLOCKED` | green | none | no | none | `operator` |
| one-approval-renewed ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | `DISMISSED`, `APPROVED` | `BLOCKED` | green | none | no | none | `operator` |
| a-review-that-only-comments ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | `COMMENTED` | `BLOCKED` | green | none | no | none | `operator` |
| parked-while-ridden ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | `agent/blocked` | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | worker | none | `operator` |
| errored-while-ridden ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | `agent/error` | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | worker | none | `operator` |
| waits-for-a-ruling-while-ridden ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | `agent/arbitrate` | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | worker | none | `operator` |
| another-label ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | `merge-conflict` | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | no | none | `operator` |
| changes-requested-with-no-line ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | none | no | none | `operator` |
| re-review-line-of-another-pull-request | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | `report changes-requested-rereview-pending teststuffstash/homelab#3900` | no | none | `operator` |
| re-review-not-armed ⚖ | issue-board, pr-board | `agent/review` | #3147 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | green | `report changes-requested-rereview-pending teststuffstash/homelab#3147` | no | none | `operator` |
| re-review-and-red ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | `ci` `FAILURE` | `report changes-requested-rereview-pending teststuffstash/homelab#3901` | no | none | `operator` |
| re-review-and-in-conflict ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `DIRTY` | green | `report changes-requested-rereview-pending teststuffstash/homelab#3901` | no | none | `operator` |
| re-review-and-a-marker-line ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `CHANGES_REQUESTED` | `CHANGES_REQUESTED` | `BLOCKED` | `ci` `IN_PROGRESS` | `report changes-requested-rereview-pending teststuffstash/homelab#3901`; `report ci-red-blocked-on teststuffstash/homelab#3901 human` | no | none | `operator` |
| red-with-no-line | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `FAILURE` | none | no | none | `operator` |
| red-with-the-fleet ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `FAILURE` | `report ci-red-held teststuffstash/homelab#3901 master-red ci/test` | no | none | `operator` |
| status-failed ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `iac-sentinel` `FAILURE` | none | no | none | `operator` |
| status-errored ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `iac-sentinel` `ERROR` | none | no | none | `operator` |
| status-expected ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `iac-sentinel` `EXPECTED` | none | no | none | `operator` |
| check-cancelled-alone | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `CANCELLED` | none | no | none | `operator` |
| check-waits-for-a-person ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | `ci` `WAITING` | none | no | none | `operator` |
| no-check-at-all ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | none | none | no | none | `operator` |
| in-conflict-with-no-line | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `DIRTY` | green | none | no | none | `operator` |
| merge-state-not-computed ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `REVIEW_REQUIRED` | none | `UNKNOWN` | green | none | no | none | `operator` |
| approved-and-blocked-with-nothing-running ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | `APPROVED` | `APPROVED` | `BLOCKED` | green | none | no | none | `operator` |
| decision-empty ⚖ | issue-board, pr-board | `agent/review` | #3901 | worker | none | empty | none | `BLOCKED` | green | none | no | none | `operator` |
| not-armed ⚖ | issue-board, pr-board | `agent/review` | #3147 | worker | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | no | none | `operator` |
| seat-authored ⚖ | issue-board, pr-board | `agent/review` | #3901 | `RasmusSoot` | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | no | none | `operator` |
| seat-authored-while-ridden ⚖ | issue-board, pr-board | `agent/review` | #3901 | `RasmusSoot` | none | `REVIEW_REQUIRED` | none | `BLOCKED` | green | none | worker | none | `operator` |

#### Which checks must a pull request show?

Legend: every row is the row `ordinary-review` of the table above with its cells changed; `checks` and `reviews` are read as there, and `` no `<name>` `` is `green` without that check. `required contexts` is what the rules read answers: `as recorded` names `ci`, `iac-sentinel`, `management-sentinel` and `opnsense-test-vm`; `none` is the recorded answer with an empty list of required checks; `the read fails` is a call that exits 1. `rules reads?` is how many times the run makes that read. `who?` is read as above. Every row exits 0.

| description | world | required contexts | checks | reviews | rules reads? | who? |
|---|---|---|---|---|---|---|
| all-required-present | issue-board, pr-board | as recorded | green | none | 1 | `machine` |
| ci-absent ⚖ | issue-board, pr-board | as recorded | no `ci` | none | 1 | `operator` |
| iac-sentinel-absent ⚖ | issue-board, pr-board | as recorded | no `iac-sentinel` | none | 1 | `operator` |
| management-sentinel-absent ⚖ | issue-board, pr-board | as recorded | no `management-sentinel` | none | 1 | `operator` |
| opnsense-test-vm-absent ⚖ | issue-board, pr-board | as recorded | no `opnsense-test-vm` | none | 1 | `operator` |
| nothing-required ⚖ | issue-board, pr-board | none | no `ci` | none | 1 | `machine` |
| rules-unreadable ⚖ | issue-board, pr-board | the read fails | green | none | 1 | `operator` |
| no-read-when-a-person-is-next | issue-board, pr-board | as recorded | green | `APPROVED` | 0 | `operator` |

<details markdown="1"><summary>Evidence — latest run</summary>

--8<-- "SCAN-SIGNAL-CLASS.md"

</details>

### SCAN-SIGNAL-REVERT

The island's own production guard (P4 (c) of
[§The plan](../../../docs/spikes/context-and-autonomy.md#the-plan-ordered-each-step-one-session--one-pr--a-settle-number)):
a detector built from these signals that tells a bad scan change from a quiet board, the revert
path (a revert PR — the pods clone master), and a drill that drives the chain end to end. Not
built. The nearest pieces are `AgentCoordinateScanWedged` (liveness, not output) and
`AgentDispatchCronWoken` (dead edges); neither detects a scan that runs on time and dispatches the
wrong unit. ⚖ A candidate detector is a sustained `agent_item_class{class="queued-ready"}` count by
lane with zero dispatches — unverified.

The first slice is built for the members that run in production ([switch-over.md](switch-over.md) names them): which member an entry point runs, what each run reports and the alert on a member that errs are [switch-over.md](switch-over.md). Not built: a detector of a scan that dispatches the wrong unit, and a drill.

_Evidence: none yet — unverified._
