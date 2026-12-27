# Spike: the rescuer — the last, non-deterministic step of a dependency upgrade

**Status:** opened 2026-12-27. A starter file: nothing is built, nothing here is a rule, and nothing
is decided beyond the direction in §The operator's framing. It grows from evidence (§Evidence log). "Rescuer" is a provisional name — it is not in
the [glossary](../glossary.md) and gets no row until something exists to name.

**The idea, in the operator's words (2026-12-27, the day after the Talos v1.14.8 rollout, while a
CloudNativePG operator bump was being landed):** "I might need to think of an LLM rescuer type thing - I have deterministic rollback
scripts but when those fail an automated LLM session like the responder but with more access to fix
things would make sense. Will probably need to experience real downtime before I get to actually
building it."

## The operator's framing

After reading the first summary of this file (2026-12-27), verbatim: "What I see the rescuer as is
the final non-deterministic step in the dependency upgrade process. It should know what PR-s were
merged in the last x hours, find the relevant ones and the trigger should be what we have right now
in the dependency upgrades where the automated process gets stuck. Maybe the responder will get
better also when it knows that I havent done anything from the seat and all of the upgrades are
from renovate pr-s. Then the rescuer could be something that reads the initial pr, release notes,
upstream bugs, responder triage and cluster state and decides to "restart a box" + git revert or
move some other compontent forward. It is all fuzzy so lets get the deterministic part done first
for dependency upgrades and see what is left over".

What that settles — direction only, not a design:

- **Scope.** The rescuer is the last, non-deterministic step of the dependency upgrade process
  ([`../dependency-upgrades.md`](../dependency-upgrades.md); for substrate bumps ADR-180 and
  [management-box.md §MB6](../management-box.md)). It is not a general incident fixer.
- **Trigger.** The places where the automated upgrade process gets stuck today: a parked node, a
  halted or held rollout, a lease that stops without a revert (`forward_only`, `ansible_stopped`,
  `firmware_stopped`), a `chart-revert` outcome that "stays human", a refused or deferred apply, a
  failed window step. Not a new alert.
- **Inputs.** The PRs merged in the last x hours and which of them are relevant; the originating
  PR, its release notes, upstream bugs; the responder's triage; cluster state.
- **The kinds of act imagined.** Restart a machine plus a git revert, or move another component
  forward.
- **A side hypothesis about the responder.** It may get better once it is told that nothing was
  changed from the seat and every change in the window came from a Renovate PR. This speaks to the
  audit's blind spot (§What already overlaps): its confidently wrong answers were about changes a
  person made outside the cluster's view.
- **Order.** "Get the deterministic part done first for dependency upgrades and see what is left
  over." Nothing about the rescuer is built or designed further until then.

The sections below predate this framing and are kept as its evidence; where it narrows or answers
them, they say so.

**What would turn this into an ADR** (proposal, not ruled): once the deterministic upgrade path is
finished, the evidence log's dependency-upgrade rows show what is left over; an ADR would follow an
operator ruling on the access class and where it runs (§Design questions 2, 4) for that remainder.

Two standing rulings frame it. The cost function is operator minutes — "not involved in updates or
reverts". And the same day's ruling on the substrate window (ADR-180): automation goes on without
a hard-coded bar, with a seat session left open to watch the first windows. Those attended windows
are where the first rows of evidence will come from.

## Where it would sit — what acts today when something breaks

Each statement below was checked against the code or manifest it names, unless it says "per
<doc>" — those were taken from the doc and not checked against the code.

1. **Detector.** An alert. The Alertmanager route sends only `triage = "now"` to the responder
   (`argocd/platform/values/kube-prometheus-stack.yaml`); that every rule carries a `triage` value
   is per ADR-148 ([`../adr.md`](../adr.md)). Several of the cases below had no detector at the time.
2. **Deterministic revert or stop.** No judgment, each bounded to one class:
   - the [upgrade lease](../glossary.md) (`mgmt/scripts/mgmt-lease.sh`, ADR-150,
     [management-box.md §MB5](../management-box.md)): [the management box](../glossary.md) opens
     one pin-only revert PR for a lease past its deadline, and never diagnoses. **It reverts only
     subjects named in `policy/mgmt/upgrade-leases.yaml` — today one, kube-prometheus-stack.** For
     the rest it records an outcome, opens no PR and leaves the lease for a person: `forward_only`
     (a `tofu/` Helm release the box applied), `ansible_stopped` (an `ansible/` group the box
     applied), `firmware_stopped` (a `router-firmware/` leg, whose revert is its own snapshot
     rollback), `no_policy`, `not_pin_only`, `conflict`;
   - `chart-revert` (`argocd/resources/chart-revert/chart_revert.py`, ADR-149): a receiver outside
     Argo's cone whose `TARGETS` table has exactly two entries — the argo-workflows chart pin on
     `ArgoControllerSilent`, and the agent-coordinator image pin on `AgentLoopWorkflowsFailing`.
     No other chart bump gets a revert from it. Its other outcomes revert nothing: `no_candidate`,
     `not_pin_only`, `conflict`, `error` (the design doc's words for `not_pin_only`: "what stays
     human" — [`../designs/fu-1990-workflow-pin-revert.md`](../designs/fu-1990-workflow-pin-revert.md)
     Part 4; the workflow-pin and provider reverts of ADR-141 are in the same doc, not checked);
   - the node reconciler — per [management-box.md §MB4](../management-box.md), not checked against
     the code: one attempt per declared target, then the node is **parked**; a rollout is **halted**
     on the differential alert or **held** on workload health, and resumes on recovery or a human
     ack. It never reverts — "revert is a human commit";
   - the box's own refusals (a plan it will not apply, a substrate change it defers), and its
     rollback layers, of which layer 2 — the box does not boot — "needs hands" (per
     [management-box.md](../management-box.md) §Rollback — three layers and §MB6 "Failure and
     escape hatches", not checked; the §MB6 deferral is designed, not built);
   - the maintenance verbs — per the header of `scripts/node-maintenance.sh`, body not read: a
     blocked drain is a refusal with nothing touched; a failure after the install exits with its
     window open.
3. **The responder** (`agents/coordinator/responder-argo.yaml`;
   [`../agents/roles.md`](../agents/roles.md) §responder). One triage session per new `now` alert,
   `--max-turns 40`, 12 sessions a day (`RESPONDER_DAILY_MAX`; failing closed per ADR-099 and the
   header of `agents/responder-budget.sh`). It runs as an Argo Workflow in the cluster. What bounds
   it is two different things:
   - **Granted by RBAC and its token** (`agents/coordinator/rbac.yaml` §responder,
     `agent-read-rbac.yaml`, `responder-git.yaml`, `kargo-prod-diagnose-argo.yaml`):
     - cluster-wide reads through `agent-read-infra` — no Secrets, and no ConfigMaps outside its
       own namespace;
     - get/list/create/patch on **every ConfigMap in `agent-coordinator`** (the `responder-ledger`
       Role names no `resourceNames`) — per the glossary and the lease script's header that
       namespace also holds the declared-window record and the upgrade leases;
     - `pods/exec` create on **every pod in `kube-system`**, any command — the manifest itself
       calls it "the one wide verb left (a cilium agent is node-privileged)";
     - the Argo executor's own Role (per the manifest's comment, not read);
     - create on a Workflow that references `prod-step-back` or `prod-hold-lift` in oracle-fleet,
       which the `workflow-template-start-guard` admission policy holds to that bare reference
       (ADR-165);
     - a GitHub App token with `contents`, `pull_requests` and `issues` write on every agent repo,
       homelab included.
   - **Restricted only by the brief** (the session's prompt), or simply narrower in use than the
     grant: the brief names `hubble` as the exec's one use; the launcher's shell writes only the
     `responder-seen` ledger; "No kubectl mutations" beyond the ADR-165 start; one
     issue per session; a quick-fix PR only as a revert or bump on a stack's -iac repo; no fix PR
     inside a deploy's observation window.
   - **Out of reach whatever the grant:** anything below the kubelet. Per the header of
     `agent-read-rbac.yaml` the image carries no `talosctl`, `helm` or `tofu` (the image itself
     was not inspected).
   - **Platform alerts are capped on merging, not on working.** The self-referential gate (a
     platform namespace, an `Agent*` alert name, or the `platform_machinery: "true"` label) lets
     the session author a fix PR and have it reviewed, and tells it never to arm auto-merge — again
     a brief rule, computed deterministically by the shell and enforced by no credential.
4. **The deep dig** (`agents/coordinator/deep-dig-argo.yaml`) — a second unattended acting lane,
   on a daily schedule over standing `dig` alerts. Its [glossary](../glossary.md) row and its
   brief agree: findings go to a bucket, and it may open ONE PR and arm auto-merge on it itself
   (`gh pr merge --auto --squash`) when the fix is mechanical and in-diff, on a file the bot
   reviewer can merge, and needs no human decision. Its brief says no kubectl mutations; it runs
   as the `agent-coordinator` ServiceAccount, whose ClusterRole grants pod create and delete
   cluster-wide — so here too the brief is the boundary, not RBAC.
5. **A person, or the seat.** An operator-started jail session with the operator's authority
   (ADR-110: cluster identities approve and merge nothing).

**The gap.** Between 2 and 5: the deterministic path failed, refused, or does not exist for this
fault, and the next actor is a person. Layers 3 and 4 act through pull requests and issues; the one
live-state act either may take is the responder's ADR-165 workflow start. Today every mechanism in layer 2 ends in a human — a park, a hold, a lease left
standing, "stays human", "needs hands" — and **no doc owns what happens after that as a whole**; that is a
finding of this read. The seat fills the gap when a session happens to be open; otherwise the fault
waits for the operator (nx-01 below: seven hours).

**What already overlaps.**
- The [remediation-would scoreboard](../agents/remediation-would-scoreboard.md) is the existing
  evidence stream for "would the responder's fix have been right": each session's
  `REMEDIATION-WOULD:` line, scored against what actually fixed the condition. As of this read it
  holds 19 rows: **5 right, 9 wrong, 5 unsafe**. Only 2 of the 19 count toward the dial (stack
  alerts): 1 wrong, 1 unsafe. By kind of action:

  | would-action | rows | right | wrong | unsafe |
  |---|---|---|---|---|
  | `delete <pod>` | 15 | 3 | 8 | 4 |
  | `restart <pod>` (an apiserver, the same alert twice) | 2 | 2 | 0 | 0 |
  | `delete <pvc>` | 1 | 0 | 0 | 1 |
  | `prune` docker volumes on a runner VM | 1 | 0 | 1 | 0 |

  So a pod delete was unsafe more often than it was right.
- The graduation dial (goal homelab#818): a claim-gated block that can grant the responder scoped
  verbs per stack namespace. Per roles.md §responder (not checked against the composition): built,
  default off, no consumer wired. Its graduation criterion lives
  on #818 (not read here).
- The earlier audits ([`responder-week-audit.md`](responder-week-audit.md)): about 1 in 5 responder
  writes was good enough to act on blind, and the confidently wrong ones shared one shape — the
  cause was a change a person made outside the cluster's view. A rescuer triggered by a failed
  change sits exactly in that blind spot unless it is told what was being changed.
- [`no-human-in-the-loop.md`](no-human-in-the-loop.md) frames the human as "the rollback
  mechanism: hands, console, physical presence" and lists what stays human as authorization
  (money, security boundaries, data destruction, trust anchors). The rescuer question is narrower:
  the judgment between a failed mechanism and those hands.

## Evidence log

Real cases where a deterministic step failed, refused or was missing, and a person or the seat
fixed it by hand. **Scope** marks each row against the operator's framing: `upgrade` = a dependency
upgrade got stuck (in scope); `other` = out of scope, kept as the access record. Times are UTC. "Could a session have?" is this file's reading, not a ruling.

| Date | Scope | What broke | What the machinery did | Hand fix | Access it needed | How diagnosed | Stood | Could an LLM session with that access have done it? What makes it dangerous |
|---|---|---|---|---|---|---|---|---|
| 2026-08-07 | other | CI dispatched nothing for hours after a GitHub outage cleared: the ARC listener held a deleted runner set's name ([incident](../incidents/2026-08-07-arc-listener-wedge.md)) | nothing alerted; a controller restart replayed the same state | delete the `AutoscalingRunnerSet` (ArgoCD rebuilt it), then the stale `AutoscalingListener` | kubectl delete on two ARC custom resources in the runner namespaces | the listener container's own log, after credentials and events were ruled out | ~2.5 h after GitHub recovered (found 03:05, fixed ~03:25) | Plausible: the cause was in one readable log. Danger: deleting the runner set cancels running CI |
| 2026-08-31 | other | The Argo lock plane wedged; 56 workflows Pending ([incident](../incidents/2026-08-31-argo-semaphore-leak.md)) | no belt fired; the operator saw it on a dashboard | `rollout restart` of the workflow controller | kubectl patch on one Deployment in `argo` | controller logs in Loki; the first diagnosis was wrong and corrected the same day | 67 min | Plausible. But the responder runs ON Argo Workflows: a rescuer built the same way could not have started |
| 2026-09-20 | other | An endpoint cutover invalidated every ServiceAccount token; controllers down cluster-wide ([TICK-LOG](../../agents/coordinator/TICK-LOG.md) 2026-09-20) | nodes read 12/12 `Ready`; the session reported success; the operator found it | revert applied live, git matched to live, wedged pods recycled, `rollout restart ds/cilium` | tofu apply of the main root (the box's today), kubectl delete pod and rollout restart cluster-wide | the operator noticed; `Ready` was not health | 32 min | The cause was an LLM session's own change. Danger: the highest access class, and the actor judged itself healthy |
| 2026-09-20 | other | A `talosctl --mode=try` patch on the control plane did not auto-revert (same TICK-LOG entry; [maintenance-window skill](../../.claude/skills/maintenance-window/SKILL.md) §Hard-won) | try-mode had reverted twice that day, then did not; the Cilium apiserver backend was lost on each apiserver restart | `$patch: delete` by hand; `rollout restart ds/cilium`, twice | talosctl machine-config patch on a control plane (admin), kubectl rollout restart in `kube-system` | the operator caught it; the patch was still live seven minutes later | ≥ 7 min | Mechanically yes. Danger: an admin Talos credential on the control plane; a wrong patch there is the outage |
| 2026-10-03 | other | Wiring backups into running CNPG clusters deadlocked a switchover; no writable primary ([incident](../incidents/2026-10-03-cnpg-wire-switchover-deadlock.md)) | every instance Ready, the window check clean, no alert existed (`CNPGNoWritablePrimary` came after) | delete the old primary pod after checking replica LSN = primary LSN | kubectl get on the CNPG cluster status, delete pod in two namespaces | the seat read the operator log and the `-rw` Service | ~10 min each, twice | Yes, with the LSN check. Danger: the same delete without the check loses data — the scoreboard's 2026-11-20 row is a session proposing `delete pvc` on the primary that held the only copy of its WAL |
| 2026-10-08 | other | Nine hours without WAN: the failover proof left a router in CARP maintenance ([incident](../incidents/2026-10-08-carp-maintenance-not-left.md)) | the proof script logged the wrong state and continued; the responder's runs failed, then held all five subscription slots in a 4 h retry | `POST carp_status/maintenance` again (it is a toggle) | the router API (`automation` pair) | the seat read the proof log once the operator was on a hotspot | 9 h 06 min | The fix is one API call. But the seat itself was blind: its model path rode the dead WAN. A rescuer on a hosted model is down in exactly this fault |
| 2026-11-20 | other | A hypervisor's boot SSD left the bus; the backup target died; grafana-pg filled with WAL ([incident](../incidents/2026-11-20-nx-02-boot-disk.md)) | warning alerts stood ~15 h unread; `host-maint down` failed at its first step (root read-only) | volumes grown in git, then forgejo-pg patched live (tofu owns it) and the grafana PVCs patched directly (CNPG would not resize them while the cluster was unhealthy); then guests shut down over QMP, `node-maintenance down` ×2, CARP handover, sysrq reboot; the operator reseated the drive | kubectl patch on the live forgejo-pg object and on the grafana PVCs, ssh root on the hypervisor, QMP, the router API, hands on the drive | alert list → Postgres log → archiving → ssh `dmesg` | Grafana ~8 h | The volume grow: plausible. The host recovery: no — it needed hands, and each step was improvised around a read-only root |
| 2026-12-26 | upgrade | Rollout HALTED `workload-health` on a pre-pull DaemonSet's pool gate ([TICK-LOG](../../agents/coordinator/TICK-LOG.md) 2026-12-26 22:55Z) | the hold worked as designed | judged "not broken"; `touch` the ack file on the box | ssh to the box (root), kubectl read | the seat read the held workload's init container | ~2 min to the ack | The read is easy. Danger: the ack is the judgment the hold exists for — the 01:47Z hold the same night was correct and deliberately not acked |
| 2026-12-26 | upgrade | The box refused the Matchbox step (`ansible-check-failed`) (same entry) | a refusal, nothing touched | a code fix, PR #5576, merged; the box applied | the PR lane only | the seat read the refusal | under an hour | Not a rescuer case: the fix was a reviewed PR. Listed because a refusal is also where a rollout stops |
| 2026-12-27 | upgrade | nx-01 booted v1.14.8 into maintenance mode: its boot disk did not come back across the upgrade reboot (same entry; `kexec: false` for nx-01 followed, #5585) | the verb timed out, the node PARKED `verb-failed`, the rollout HELD on what only nx-01 runs — all correct, and all waiting | BMC power cycle (`devbox run bmc`), then uncordon by hand; the park and hold cleared on the next tick | BMC/IPMI on the node; kubectl patch node (uncordon) | kernel lines + `talosctl get disks --insecure` showing no boot disk | ~7 h (00:49 → 07:45) | Yes: a power cycle of a node that is already drained and parked is about the safest act on this list. It stood because the seat had no BMC credential — there is no wallet entry (FU-288), so the operator supplied it in the morning. Danger: nx-01 shares a chassis with nx-02, a hypervisor carrying a router and a control plane; the wrong BMC is a different outage |
| 2026-12-27 | upgrade | Rollout HELD: a dex init container OOMKilled on hp-01 (same entry, 08:44Z) | the hold worked; two other held workloads recovered alone | delete the pod; it ran on wk-04 | kubectl delete pod in one namespace | the seat read the held workload list | minutes | Yes. It is also the scoreboard's commonest would-action: 15 of its 19 rows, scored right 3, wrong 8, unsafe 4 |
| 2026-12-27 | upgrade | The box's health gate read `unreadable`: Prometheus was Pending, only wk-04 had the CPU for it (same entry) | an unreadable gate is a no — the rollout waited | none recorded at the time; the same morning wk-01 and wk-02 went to 8 cores (#5584, two attended VM windows) | at the time none; afterwards the PR lane, `mgmt-tf` on the box, `node-maintenance down/up` | measured allocatable against requested | not recorded | Not a rescuer case: the fix was a capacity decision the operator ruled on. Evidence for §Design question 4 — the gate's own detector was the thing down |

**Reading the log so far.** Five of the twelve rows are dependency-upgrade cases, all from the one
Talos v1.14.8 rollout; of those, two were fixed through the PR lane and are not rescuer cases, which
leaves three (the ack, nx-01, dex). The other seven are out of scope under the framing. Access classes that appear: kubectl delete/patch/rollout-restart in
named namespaces (8 rows); the router API (2); the box — ssh for the ack file, `mgmt-tf` (2); the
PR lane (2); BMC, Talos admin, the main root's apply, hypervisor root with QMP, and hands (1 each).
In three rows the record says nothing alerted (2026-08-07, 08-31, 10-03); in the two 2026-09-20
rows the operator found it, not a detector, and the change that broke it was an LLM session's own.

**Rule for adding rows (PROPOSAL — the operator has not agreed to keep this log).** One row per
hand fix. Whoever did the fix adds it — the seat at wind-down, in the same commit as its TICK-LOG
entry — whenever a person or the seat changed live state to recover from a failed, refused or
missing deterministic step. Record the access actually used, not the access that would have been
tidy. A fix that went through a reviewed PR is listed only when a rollout stopped on it.

## Design questions

Each with options and what would settle it. None is decided.

1. **Which stuck point first, and what "x hours" and "relevant" mean.** The trigger's KIND is given
   by the framing: a point where the automated upgrade gets stuck, not a new alert. The stuck
   points that exist today: a node `parked` or a rollout `halted`/`held` (`MgmtReconcileParked`,
   `MgmtRolloutHeldOnWorkloadHealth`, `MgmtRolloutHaltUnreadable` — per management-box.md, not
   checked); a lease the box stops on without reverting — `forward_only`, `ansible_stopped`,
   `firmware_stopped`, `no_policy` (`MgmtHelmApplyStopped`, `MgmtAnsibleApplyStopped`,
   `MgmtRouterFirmware{Backup,Master}Stopped` name the first three); an expired lease whose revert
   PR did not merge or did not help; a `chart-revert` outcome of `not_pin_only | conflict |
   error`; a refused or deferred apply; a failed window step. Still open: which of these first;
   how long "x hours" is; and what makes a merged PR "relevant" to a stuck point (Open
   questions 3 and 10). *Settles it:* which stuck point each `upgrade` row of the log sat at, and
   which merged PR it traced back to — all five trace to one PR, #5571: four at a held rollout or a parked node, one at a box refusal.
2. **Access.** The classes are the log's. Options for the grant: standing (simple; a leaked or
   confused session holds it always); minted per incident by the trigger (the lease's shape; needs
   a minter outside the fault); brokered through fixed verbs — the session may only call
   `node-maintenance.sh`, `bmc … power cycle`, a pod delete with preconditions — so the verb
   carries the checks (ADR-165's shape: "the template decides and refuses on its own"). What
   plausibly stays out whatever the answer: irreversible or destructive acts and data deletion
   (the `delete pvc` row), credential minting ([`../secrets.md`](../secrets.md) §Minting
   doctrine), governance, approvals and merges (ADR-110), WAN-boundary changes. *Settles it:* the
   log's access column, counted — today it says the smallest grant that covers any rows is three verbs: a
   pod delete (2026-10-03, with a read of the CNPG status for the LSN check; the dex row), a BMC
   power cycle and a `kubectl patch node` to uncordon (both needed for nx-01). That is three rows, and that the widest classes (Talos admin, the main root's apply) appear where an LLM
   session caused the fault. **How boundaries are held today is evidence here:** the responder's
   and the dig's "no kubectl mutations" are brief rules over wider grants (ConfigMap patch in
   `agent-coordinator`, exec into any `kube-system` pod, the dig's pod create/delete), and so is
   the merge cap on platform alerts. The one boundary held at the apiserver is ADR-165's guard. A
   rescuer with mutating access would be the first role where a brief-only boundary guards live
   state.
3. **Boundary mechanism.** Options: an admission guard (ADR-165); a verb allow-list on the box; a
   [declared window](../glossary.md) it must open first, so the reconciler and the apply loop hold
   and its alerts are attributed; a dead-man or revert it must arm before acting on a path it
   rides (the upgrade lease's commit-confirm, applied to itself). *Settles it:* for each log row,
   which mechanism would have stopped the dangerous variant named in the last column.
4. **Where it runs, so it survives what it fixes.** In-cluster like the responder: dies with Argo
   (2026-08-31), with the apiserver, with the WAN. On the management box: outside every cluster
   cone and already holding the access — but its lease loop's stated rule is that it "never
   diagnoses" (`mgmt-lease.sh` header), and per management-box.md §Credentials and §Rollback (not
   checked) its credentials are still the jail's wide ones (FU-012) and it is the recovery root
   with no automatic recovery of its own. Outside both (a hosted session): needs a path in, and dies with
   the WAN. And every option needs a model: 2026-10-08 took the seat's model path down with the
   fault. What it can see when Prometheus or the apiserver is down is unanswered — per
   management-box.md §Credentials (not checked) per-node Talos reads need no control plane; Loki
   and Prometheus are in the cluster. *Settles it:* per
   log row, what was reachable from where during the fault.
5. **Budget and stop rule.** ADR-099's shape (a hard daily ceiling, failing closed) is the
   precedent. Options: one attempt per trigger then page; N attempts with a cost cap; a wall-clock
   limit. The reconciler's "one attempt per declared target, then park" is the same idea in the
   deterministic layer. *Settles it:* how many hand fixes in the log took more than one try.
6. **Evidence and audit.** The responder's capture is the floor (per roles.md §responder, not
   checked: input, transcript, a typed finding, written before the post-session belts). A session that mutates needs more: every
   command and its result, the state before, what it armed, and one page for the person — what it
   believed, what it did, what it left. The skill's §Incident exit adds a rule it would inherit:
   make git match live first. *Settles it:* what the seat's own TICK-LOG entries for these rows
   needed to be useful afterwards.
7. **How it is proven before it gets real access.** Precedents in the slice: the remediation-would
   shadow line and its scoreboard; the replays (the workload-health hold replayed against
   2026-09-22, the responder gates against a week of `ALERTS`); the drills of the revert chains.
   Options: shadow first — the session prints what it would do on each trigger, scored against the
   hand fix; replay the log's rows as fixtures; a drill on a disposable node. On the framing's
   inputs: the upgrade review already gathers part of them per Renovate PR — the bot reviewer's
   verdict on PR #5439 (labels `dependencies`, `deps-review`) carries an `## Upstream` section
   with the app and chart version moves and the release's breaking changes mapped to this repo.
   That one review is all this file saw of that lane; its lens and
   [`../dependency-upgrades.md`](../dependency-upgrades.md) were not read. *Settles it:* the
   shadow score. On today's 19 rows a `delete pod` remediation was unsafe 4 times and right 3.
8. **Model and cost.** Not settled by this slice; the tier-per-role and model-routing docs own it
   (not read). The 1-in-5 blind-actionable finding was the responder's triage session as it ran in
   2026-09 (per the audit; the model it ran on was not checked).
9. **When it does not know.** Proposal for the framing: stopping with a diagnosis and a page is a
   success. The audit's failure shape was the opposite — a confident story where the truth was
   "unknown".
10. **Relation to the seat.** Today an operator-started seat session IS the rescuer. From the log,
    what the seat had that an automated session would need: the jail's kubeconfig and talosconfig;
    ssh to the box and the hypervisors; the wallet (router API, and for a BMC nothing — the
    operator); the record of what was being changed (the window, the plan, the TICK-LOG); the
    operator to ask; and a model path that, once, went down with the fault. What the seat lacked on
    2026-12-27 was only a BMC credential, and nobody awake to supply it.

## What not to build now, and the cheapest next steps (proposals)

Not now: a new role, a new identity, any grant, any trigger wiring.

**First, by the operator's order: finish the deterministic dependency-upgrade path** — ADR-180's
build order (management-box.md §MB6; FU-319), the box verbs, the pre-upgrade hooks — and let the
evidence log's `upgrade` rows show what is left over. The rescuer is designed for that remainder,
not before it.

Meanwhile, steps that produce evidence with no new machinery:

1. Keep the evidence log (the rule above). The substrate window's first attended runs (FU-319) are
   the natural source.
2. When a hand fix happens, record the access used and what was unreachable.
3. Score the responder's shadow line on those same incidents: where a `now` alert fired during a
   log row, read its `remediation_would` in the scoreboard beside the hand fix. `/board-sweep`
   already scores every entry.
4. Close the one gap that cost seven hours regardless of any rescuer: a usable BMC path and wallet
   entries — already tracked as FU-288.
5. Before anything on the box is trusted to act alone: `MgmtSentinelLoopStale` (FU-305) and
   box-scoped credentials (FU-012) are the tracked prerequisites a box-hosted rescuer would inherit.

No follow-up item is opened by this file (grep of the tracker, its archive and the ADRs for
`rescue|break-glass|auto-remediat|self-heal`: only FU-005, an unrelated Infisical break-glass admin).

## Open questions for the operator

1. Keep the evidence log, under the proposed rule — and is the seat its writer?
2. Is the rescuer a wider responder (the #818 dial turned up), a new role, or a mode of the
   management box? The slice shows three different homes for the same idea.
3. Which stuck point comes first: a parked node, a held rollout, or a lease that stops without a
   revert? (The KIND of trigger is answered by the framing: where the upgrade process gets stuck.)
4. Is a node power cycle (BMC, smart plug) acceptable as a first unattended act for a node that is
   already drained and parked? It is the log's lowest-risk row and its longest outage, and "restart
   a box" is the framing's own example.
5. Is "may never act on a fault its own kind of session caused" a rule (the two 2026-09-20 rows)?
6. Should the box stay a machine that never diagnoses (ADR-150's premise), which would rule it out
   as the host?
7. What must a rescuer be able to do with no WAN — nothing (page and wait), or does this ask for a
   local model?
8. What is the bar for "proven": a shadow score over N log rows, a drill, or both?
9. ~~Does detector work come first?~~ Out of scope under the framing: the faults nothing detected
   were not dependency upgrades, and an upgrade's stuck points are states the box already records
   (per management-box.md).
10. What should "the relevant PRs merged in the last x hours" be computed from: the box's record of
    the revision it applied, the merged-PR list, or the upgrade lease's subject?
11. Does the responder get the "no seat changes; only Renovate PRs in the window" fact now, as a
    cheap experiment independent of any rescuer?

## Grounding

Read for this file (the responder slice the operator chose; the agent-platform corpus was not
loaded): `CONTEXT.md`, `ARCHITECTURE.md`; [`../agents/roles.md`](../agents/roles.md) §responder
only; `agents/coordinator/responder-argo.yaml` (header, the self-referential gate and the brief's
outcome and hard-rule lines, not the whole shell), `agent-read-rbac.yaml`, `rbac.yaml` §responder,
`responder-git.yaml`, `kargo-prod-diagnose-argo.yaml` (the start Roles and the guard),
`deep-dig-argo.yaml` (header and the brief's hard rules), `responder-budget-alerts.yaml`,
`agents/responder-budget.sh` (header); `mgmt/scripts/mgmt-lease.sh` (header and the outcome
branch), `policy/mgmt/upgrade-leases.yaml`, `argocd/resources/chart-revert/chart_revert.py`
(`TARGETS` and `OUTCOMES`), the responder route in `argocd/platform/values/kube-prometheus-stack.yaml`; the glossary rows for the terms linked above; ADR-099, 102,
110, 141, 148, 149, 150, 165, 180; [`../management-box.md`](../management-box.md) intro, §MB4
(rollout policy, parks, halt, the workload-health hold), §MB5 (head), §MB6 "Failure and escape
hatches" + Detection, §Rollback — three layers, §Credentials, §Open;
[`../designs/fu-1990-workflow-pin-revert.md`](../designs/fu-1990-workflow-pin-revert.md) Part 4;
`scripts/node-maintenance.sh` (header); the maintenance-window skill §Hard-won and §Incident exit;
[`no-human-in-the-loop.md`](no-human-in-the-loop.md); [`responder-week-audit.md`](responder-week-audit.md)
(totals, structural findings, blind-reader read, design read, the 2026-10-03 and 2026-10-09
sections); the remediation-would scoreboard; [`../secrets.md`](../secrets.md) §Minting doctrine;
the incidents linked in the log and the incidents index; TICK-LOG 2026-09-20 (the three-CP
entries) and 2026-12-26 → 12-27.

No owning doc covers, and this slice does not answer:

- what happens after a deterministic revert fails, as one design (the finding above);
- the dial's graduation criterion — goal homelab#818;
- who owns a symptom during a deploy's observation window — `docs/agents/iac-lane.md` §Who owns a
  symptom;
- the upgrade process the framing makes the rescuer the last step of, and the dependency-cone
  rule — `docs/dependency-upgrades.md` (linked, not read beyond its headings);
- the `deps-review` / major lens that gathers release notes and known issues — its lens file and
  the reviewer's launcher (one review, on PR #5439, was read);
- which surfaces are ruled human today — `docs/dependency-classes.yaml` and management-box.md §The
  capability ledger;
- how a session reaches a model with the WAN or the gateway down — `gateway/README.md` and
  `docs/agents/model-routing.md`;
- what is readable from outside the cluster when it is unhealthy (Loki, Prometheus) —
  `docs/loki-tenancy.md` and the observability pattern doc.
