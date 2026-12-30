#!/usr/bin/env bash
# mgmt-reconcile — the management box's NODE reconciler (ADR-132 §MB4 layers 3–5,
# docs/management-box.md §MB4). For every node `machines/machines.yaml` declares `reconcile: auto`,
# it compares the DECLARED install (node_install_targets from main's applied state — the same
# expression the upgrade verb passes as --image) with LIVE (mgmt-probe.sh's own node diff, run for
# those nodes only), and when the version or schematic axis differs it runs the existing verb:
# `node-maintenance.sh upgrade <node>` (a control plane: `controlplane-upgrade.sh <node>`). It adds
# only what the verb does not know:
#
#   WIP 1        one sync per tick and the unit is a oneshot, so one window at a time by
#                construction; ANY live declared window (agents/seat-window.sh's record) refuses
#                the tick — on another node, seat-wide, or on the target itself — unless it is on
#                the target AND was opened with --admit-reconciler (the attended canary). The
#                check runs BEFORE the verb opens its own window, so a window on the target at
#                that moment is always someone else's. The verb's own WIP 1 (no other node cordoned or
#                NotReady) and its fleet floors (Longhorn degraded, a multi-node PDB at 0 — Garage's, CNPG
#                instances) stay the verb's — they are not re-implemented here.
#   unreadable   a node whose reachable/version/schematic axis is ABSENT from the diff was not read
#                this tick (mgmt-probe.sh publishes nothing for a failed read, never a false drift):
#                no action, its state stays what it was, and it is in neither the in-sync nor the
#                behind set. The same after a sync: a verb exit 0 whose completion read is unreadable
#                is "cannot tell yet" — the node goes `pending` with `.unconfirmed` {key, at} in
#                state.json (the attempt is on record, the verb's own verify passed, nothing is
#                parked); the next READABLE tick settles it: diff zero → idle, and the rollout gets
#                its synced record with the verb's time; a readable non-zero diff → the
#                `diff-disagrees` park the same read would have given a tick earlier. It has a
#                DEADLINE: still unreadable RECONCILE_UNCONFIRMED_TIMEOUT (1h) after the verb
#                returned → PARKED, cause `unconfirmed` (nobody can say what the node runs), which
#                MgmtReconcileParked reports; it clears like a `verb-failed` park — diff zero AND
#                `node-maintenance.sh verify` passes. Unreadable is never unseen either: the probe
#                publishes mgmt_node_read_failed{node,axis} and MgmtNodeReadFailing judges how long.
#   seen twice   a diff is acted on only when the SAME diff (node, declared key, drifting axes) was
#                read on two consecutive ticks. The first reading is recorded (`.seen` {key, axes,
#                first} in state.json) and the node is `pending` ("install diff seen once"); the next
#                tick confirms it (`.seen.confirmed`) and only then is the node a candidate — for a
#                sync, for a rollout's start, for a rollout's pressure taint. Any tick that does not
#                read that same diff (clean, other axes, another key, unreadable) drops the sighting,
#                and so does a sync attempt: a diff read after the verb ran starts from one again. (A
#                tick that could not evaluate at all — exit 1 — read nothing and changes nothing.)
#                Every node's sighting is recorded on the tick it is first seen, so a fleet confirms
#                together: one tick of delay per declaration, not per node.
#   one attempt  keyed on the DECLARED target (version/schematic). A verb exit 2 is a REFUSAL
#                (a gate said no, nothing was touched) and is retried on the next tick; exit 4 is an
#                impossible declared path; exit 5 is the verb's schematic guard — the sync would change
#                the node's extensions, which only a human's flag admits (ALLOW_SCHEMATIC_CHANGE=1 /
#                KEEP_SCHEMATIC=1): nothing was touched, no retry passes it, so the node PARKS with
#                cause `needs-human` and that reason, with NO attempt on record (2026-12-10:
#                wk-metal-01 gained kata, exit 2, refused every tick). It clears like `impossible`
#                — on diff zero, i.e. after the attended re-image; any other non-zero exit — or a zero exit that leaves the
#                diff non-zero, or a sync the loop died in the middle of — PARKS the node on that key.
#                A parked node is never retried for the same key: a bad disk must not become a
#                reinstall loop. A NEW declared key (the next commit) un-parks it. The park records
#                its CAUSE, and the cause decides what the diff reaching zero means (FU-276, #1884):
#                a `diff-disagrees` / `impossible` park clears on diff zero (the diff is what
#                failed); a `verb-failed` / `interrupted` park does NOT — there the version is
#                usually already right (nx-01, 2026-09-22: rebooted onto the target, exit 1 on a
#                hung cilium-agent, "cleared" two minutes later), so it clears only when the
#                READ-ONLY `node-maintenance.sh verify <node>` passes (Ready + uncordoned, the
#                Longhorn/budget/CNPG floors, the declared version+schematic, cilium on that node);
#                until then it stays parked and out of INSYNC. An unreadable verify is a fail.
#                The attempt itself is ON RECORD (`.attempt` {key, at, outcome} in state.json),
#                written when the verb returns 0 (ok), 4 (impossible) or any other non-2 code
#                (failed), or when a sync is found interrupted — never on exit 2. While it names the
#                declared key, a confirmed diff on that key never syncs again, whatever happened to
#                the park in between: the node PARKS with cause `attempt-spent` (2026-12-09: sync ok
#                → a bad read parked it `diff-disagrees` → a clean read cleared the park → the next
#                bad read synced it again, thirteen times). Like `diff-disagrees` that park goes back
#                to idle when the diff reads zero, but the record stays, so the next confirmed diff
#                on the key parks again. The record goes only when the DECLARED key changes, or by
#                hand — a node LEAVING the reconciler's scope (reconcile: manual, a smaller pilot,
#                the rollout switch off) loses its state, never its `.attempt` or its counter, so
#                coming back in scope does not buy a second sync on the key. This is also "never twice in one rollout"; a node the rollout marked `already`
#                (on the target at its start) has no attempt on record and may be synced once.
#                By hand: `rm /var/lib/mgmt/reconcile/state.json` (or edit the node's entry) — that
#                drops the parks, the attempt records, the sightings and the attempt counters.
#   its window   a verb that exits non-0/2/4 leaves its window OPEN by design (Ready timeout, a
#                failed floor or verify). At park time the reconciler closes THAT window —
#                `node-maintenance.sh silence-close <node>`, which touches only the records the
#                verb made (`--by node-maintenance.sh`, its own silences), never a seat's — so the
#                broken node's alerts reach a person and the park is the one record. Without it the
#                leftover window refused every next tick (WIP 1) until SILENCE_HOURS ran out. The
#                same on an `interrupted` park. A node the verb left cordoned still stops the next
#                sync — through the verb's own live WIP 1, which is the right stop.
#   rollback     after a GOOD boot Talos removes the upgrade fallback (`removing fallback entry` in
#                machined's log, nx-01 2026-09-22), so `talosctl rollback` works only in the short
#                window after the upgrade reboot; after that, backing out across a minor is a
#                reinstall. Within a minor, reverting the declaration is the rollback (below).
#   state        /var/lib/mgmt/reconcile/state.json on the box (per node) + rollout.json beside it
#                (the fleet rollout, below), surfaced as mgmt_reconcile_* through the node_exporter
#                textfile — never a commit (§MB4 layer 5). mgmt_reconcile_sync_attempts_total
#                {node,outcome} (ok|failed|impossible|interrupted) counts the attempts above — exit 2
#                never counts. It lives in state.json (`.attempts`), so a human clearing that file
#                restarts it at 0, which Prometheus reads as an ordinary counter reset.
#
# THE FLEET ROLLOUT (FU-273, §MB4 "The rollout as built") — gated by ONE switch in machines.yaml,
# `reconcile_rollout.enabled`. Switch OFF: the reconciler owns only `reconcile_rollout.pilot` (absent
# = every auto node), picks the first candidate in inventory order, refuses a control plane — the
# pre-rollout behaviour, byte-for-byte (the tests pin it). Switch ON, over every auto node:
#
#   target       a rollout moves ONE declared version across the fleet: the newest declared version
#                among the nodes with a CONFIRMED diff (seen twice, above) — one reading never starts
#                one. rollout.json's `.cause` records which nodes' diffs started it (node, axes, key,
#                first seen, confirmed), the START line logs it, and
#                mgmt_reconcile_rollout_cause_info{node,axes,key} carries it until the rollout is done.
#                A supersede records the NEW target's cause there and keeps the one it replaces in
#                its `superseded[]` entry. Its members are the auto nodes declared at it (a canary
#                override that already runs it is a member, already done). One rollout at a time: a
#                node declared at another version waits for this one to finish.
#   canary       stage 1: one canary per node TYPE (class × role × schematic from node_install_targets,
#                × storage — `order`'s GARAGE/LH columns), the least risky of each, synced one per
#                tick; then the stage waits until mgmt-rollout-evidence.sh says EXERCISED for every
#                canary, bounded by RECONCILE_CANARY_TIMEOUT (4h) — on timeout it advances ANYWAY and
#                says so (mgmt_reconcile_rollout_canary_timed_out, MgmtRolloutCanaryTimedOut): default
#                forward, never a wall-clock soak that blocks. Control planes are never canaries.
#   fleet        stage 2: the rest in `node-maintenance.sh order`'s ranking (least dangerous first),
#                workers before control planes; a CP only when no worker of the rollout is left to
#                sync, through controlplane-upgrade.sh (etcd quorum, snapshot, cilium gate).
#   halt         MgmtRolloutDifferential firing (or unreadable — an unreadable gate is a no) → stage
#                `halted`: no new sync, the pressure taints lifted; it resumes when the alert clears.
#   verdict      (FU-302) the BOX VERDICT — mgmt-verdict.sh, the box's own Prometheus-free read (Talos
#                API, kube API via the CP VIP, BGP, the VIPs, node Ready, ArgoCD). Read right before any
#                sync, switch on or off: DOWN, or a verdict that cannot run, refuses the sync (pending,
#                retried next tick — nothing touched). Degraded proceeds (the verb's own floors and the
#                workload hold judge the finer grain). ANDed with the differential, never replacing it:
#                with Prometheus unreadable the differential still halts. Never on a revert rollout
#                (the differential's carve-out: the revert is the fix).
#   hold         (FU-278, operator ruling 2026-09-22) the WORKLOAD read. At rollout start the loop
#                snapshots every workload's health (`node-maintenance.sh workload-health`: top owner,
#                class, revision, healthy) into rollout.json; after each window returns and again
#                before each next one it re-reads and compares. A workload unhealthy NOW that was
#                healthy (or absent) in the snapshot: PLATFORM (any non-stack namespace) → HOLD,
#                whatever its revision; STACK-IMPORTANT (≥2 replicas/instances or a PDB) on the SAME
#                revision as the snapshot → HOLD (likely the rollout); a stack workload on a NEW
#                revision, or a STACK-SINGLETON → logged once, never a hold. Already unhealthy at the
#                snapshot → never holds. An unreadable read (or no baseline yet) → hold. The hold is
#                stage `halted` with reason `workload-health` (`-unreadable`): no new sync, pressure
#                lifted, nothing reverted; it names each workload, revision and since-when, and
#                releases when the held workloads are healthy again OR a human acks:
#                `touch /var/lib/mgmt/reconcile/workload-health.ack` on the box acknowledges every
#                workload held at that moment for the rest of this rollout (the file is consumed; a
#                workload that goes bad later still holds). Never on a revert rollout — the
#                differential's carve-out, for the same reason: the revert is the fix.
#                Nothing is ever reverted here — a revert is a human commit; a declared target OLDER
#                than the last rollout's starts a `revert` rollout (no canary, not halted by the
#                differential, the nodes the last rollout moved go first).
#   kata probe   (gap register G18, operator ruling 2026-12-29) the rollout's OWN test of the kata runtime,
#                never a wait for a ride. Once the first `kata: true` node (machines.yaml) runs the
#                target, mgmt-kata-probe.sh starts one throwaway kata + Docker pod on it, in the same
#                tick as the sync. A pass is recorded in rollout.json (`.kata_probe`) and it never
#                runs again for that target. FAILED → `halted`, reason `kata-probe`; could not tell →
#                `kata-probe-unreadable`. Neither times out (the canary evidence does): the probe
#                runs again every tick and a pass releases the hold, as does a human's
#                `touch /var/lib/mgmt/reconcile/kata-probe.ack` (consumed; for that target). A held
#                rollout is not called done, even with no node left to sync. Never on a revert.
#   pressure     every member not yet on the target carries homelab.io/talos-behind=<target>:
#                PreferNoSchedule, removed as each one syncs and from all when the rollout ends,
#                halts, or the declaration moves on. Only that key is ever touched.
#   supersede    a NEWER target mid-rollout: the not-yet nodes switch to it (skipping the
#                intermediate version — fine within a minor; a skipped minor is the verb's exit 4),
#                the ones already synced to the old target get the new one in the NEXT rollout,
#                and the stage restarts at canary (the new version has proved nothing yet).
#
# What it deliberately does NOT do: labels/taints drift is reported by the belt and left alone
# (tofu's apply path owns them — `mgmt_node_drift`, MgmtNodeLiveStateDrift; the talos-behind key is
# not one tofu declares, so the belt never reads it); ephemeral_disk drift is reinstall-class (Talos
# never re-partitions) and stays a human window; a `manual` node's diff is drift on the belt and
# nothing else; it never runs tofu.
#
# Exit 0 = the tick evaluated (any verdict). Exit 1 = it could not read an input; nothing was run
# and last-run is not stamped, so MgmtReconcileLoopStale sees a loop that cannot look.
#
# Test seams (mgmt/scripts/mgmt-reconcile-test.sh — the state machine against a fake verb):
#   RECONCILE_DIR  RECONCILE_MACHINES_JSON  RECONCILE_TARGETS_JSON  RECONCILE_WINDOWS_JSON
#   RECONCILE_DIFF_CMD "<cmd> <targets-file> <drift-out>"   RECONCILE_VERB "<cmd> upgrade <node>"
#   RECONCILE_VERIFY "<cmd> <node>" (the health check; 0 = pass)
#   RECONCILE_UNCONFIRMED_TIMEOUT (s — how long a sync's completion read may stay unreadable)
#   RECONCILE_WINDOW_CLOSE "<cmd> <node>" (closes the verb's own window records)   MGMT_TEXTFILE_DIR
#   rollout: RECONCILE_CP_VERB "<cmd> <node>"   RECONCILE_ORDER_CMD "<cmd>" (order's TSV rows)
#            RECONCILE_EVIDENCE <path> (run as `bash <path> <node> <since>`)
#            RECONCILE_DIFFERENTIAL_CMD "<cmd>" (prints the firing count; non-zero exit = unreadable)
#            RECONCILE_KUBECTL "<cmd>" (kubectl for the taints)   RECONCILE_CANARY_TIMEOUT (s)
#            RECONCILE_KATA_PROBE_CMD "<cmd> <node>" (0 = passed, 1 = failed, other = could not tell)
#            RECONCILE_WORKLOAD_HEALTH_CMD "<cmd>" (workload-health's JSON lines; non-zero = unreadable)
#   RECONCILE_VERDICT_CMD "<cmd>" (the box verdict: JSON on stdout, rc 0 ok / 2 degraded / 3 down / other = could not run)
set -uo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)" || exit 1
export HOME="${HOME:-/root}"
DIR="${RECONCILE_DIR:-/var/lib/mgmt/reconcile}"
STATE="$DIR/state.json"
RO_FILE="$DIR/rollout.json"   # its own file: `rm state.json` (clearing a park) must not restart a rollout
TEXTDIR="${MGMT_TEXTFILE_DIR:-/var/lib/node-exporter-textfile}"
MAIN_STATE="${MAIN_STATE:-/var/lib/mgmt/state/main/terraform.tfstate}"
CANARY_TIMEOUT="${RECONCILE_CANARY_TIMEOUT:-14400}"
UNCONFIRMED_TIMEOUT="${RECONCILE_UNCONFIRMED_TIMEOUT:-3600}"
EVIDENCE="${RECONCILE_EVIDENCE:-$REPO/mgmt/scripts/mgmt-rollout-evidence.sh}"
PROM="${NM_PROM:-http://192.168.40.13:9090}"
TAINT_KEY=homelab.io/talos-behind
WH_ACK="$DIR/workload-health.ack"   # FU-278: a human's ack of the workloads held right now
KP_ACK="$DIR/kata-probe.ack"        # G18: a human's "go on without the kata probe" for this target
mkdir -p "$DIR" || exit 1
# bash's own clock, not a `date` per call (the same output as `date -u +%H:%M:%SZ` / `date -u +%s`).
# The local TZ is UTC for this printf only; log runs no child that could inherit it.
log() { local TZ=UTC0; printf '%(%H:%M:%SZ)T %s\n' -1 "$*"; }
now() { printf '%s\n' "$EPOCHSECONDS"; }

exec 9>"$DIR/.lock"; flock -n 9 || { log "another tick holds the lock — a sync is running"; exit 0; }
# Tools (FU-305): yq/kubectl/jq from the box's closure on PATH; tofu + talosctl as THIS checkout's
# devbox.lock pins them (the tree the reconciler acts on), read as data — devbox never runs here.
# shellcheck source=mgmt-tools.sh
. "$REPO/mgmt/scripts/mgmt-tools.sh"
mgmt_tree_path "$REPO" || log "WARN a tree-locked tool is unresolvable from $REPO/devbox.lock (why above) — the steps that need it fail with that reason"

ST='{}'; [ -s "$STATE" ] && ST="$(jq -c . "$STATE" 2>/dev/null)" || true
[ -n "$ST" ] || { log "FATAL state file $STATE does not parse — refusing to guess (fix or remove it)"; exit 1; }
RO=''; if [ -s "$RO_FILE" ]; then RO="$(jq -c . "$RO_FILE" 2>/dev/null)" || RO=''
  [ -n "$RO" ] || { log "FATAL rollout file $RO_FILE does not parse — refusing to guess (fix or remove it)"; exit 1; }; fi
rollout_on=false
save() {
  local t; t="$(mktemp "$DIR/.state.XXXXXX")" && printf '%s\n' "$ST" >"$t" && mv -f "$t" "$STATE"
  if [ -n "$RO" ]; then t="$(mktemp "$DIR/.state.XXXXXX")" && printf '%s\n' "$RO" >"$t" && mv -f "$t" "$RO_FILE"; fi
}
set_node() {  # <node> <state> <key> <reason> [cause — parks only: verb-failed|interrupted|diff-disagrees|impossible|needs-human|attempt-spent|unconfirmed|guard]
  ST="$(jq -c --arg n "$1" --arg s "$2" --arg k "$3" --arg r "$4" --arg c "${5:-}" --argjson t "$(now)" \
    '.[$n] = ((.[$n] // {}) + {state:$s, key:$k, reason:$r, cause:$c}
              + (if (.[$n].state // "") != $s then {since:$t} else {} end))' <<<"$ST")"
}
field() { jq -r --arg n "$1" --arg f "$2" '.[$n][$f] // ""' <<<"$ST"; }
drop()  { ST="$(jq -c --arg n "$1" --arg f "$2" 'if has($n) then del(.[$n][$f]) else . end' <<<"$ST")"; }   # <node> <field>
# A REAL sync attempt (the verb got past its refusals): the record the one-attempt rule reads, and
# the counter MgmtReconcileSyncLoop reads. Never called for a verb exit 2.
attempt_record() {  # <node> <key> <outcome: ok|failed|impossible|interrupted> [at — default now]
  ST="$(jq -c --arg n "$1" --arg k "$2" --arg o "$3" --argjson t "${4:-$(now)}" \
    '.[$n] = ((.[$n] // {}) + {attempt: {key: $k, at: $t, outcome: $o}})
     | .[$n].attempts[$o] = ((.[$n].attempts[$o] // 0) + 1)' <<<"$ST")"
}
iso() { local TZ=UTC0; printf '%(%FT%TZ)T' "$1"; }   # <epoch>
# A park's cause. A park written before causes existed (no field) is read from its reason, so a
# box upgraded mid-park does not clear a failed-verb park on the diff alone.
park_cause() {
  local c; c="$(field "$1" cause)"
  if [ -z "$c" ]; then case "$(field "$1" reason)" in
    "verb exited 0 but"*) c=diff-disagrees ;;   # the old exit-0 park shares the prefix below (review, #1887)
    "verb exited "*) c=verb-failed ;; interrupted*) c=interrupted ;; esac; fi
  printf '%s' "$c"
}
# The read-only health check a verb-failed/interrupted park must pass before diff zero clears it
# (node-maintenance.sh verify: never cordons, drains or opens a window). Non-zero = not healthy OR
# could not tell — the same answer (rule #6: never fail into a write).
node_verify() {  # <node>
  if [ -n "${RECONCILE_VERIFY:-}" ]; then $RECONCILE_VERIFY "$1"; return; fi
  ( cd "$REPO" && INSTALL_TARGETS="$tf" bash scripts/node-maintenance.sh verify "$1" )
}
# Close the window the verb left open (its own silences + its `--by node-maintenance.sh` declared
# record — silence-close touches nothing else, a seat's window least of all). Best effort: a
# failure is logged, and the leftover window then refuses ticks until it expires, as before.
close_verb_window() {  # <node>
  local rc=0
  if [ -n "${RECONCILE_WINDOW_CLOSE:-}" ]; then $RECONCILE_WINDOW_CLOSE "$1" || rc=$?
  else ( cd "$REPO" && bash scripts/node-maintenance.sh silence-close "$1" ) || rc=$?; fi
  if [ "$rc" = 0 ]; then log "$1: closed the verb's own window (silences + its declared record) — the park is the record now"
  else log "$1: closing the verb's own window FAILED (exit $rc) — it blocks new syncs until it expires"; fi
}

emit() {  # [stamp]
  [ -d "$TEXTDIR" ] || return 0
  [ "${1:-}" = stamp ] && now >"$DIR/last-run"
  local lr body tmp; lr="$(cat "$DIR/last-run" 2>/dev/null)"
  body="$(jq -r --argjson lr "${lr:-0}" '
    # in scope = has a state; an out-of-scope node keeps only its attempt record and publishes nothing
    (to_entries | map(select(.value.state != null))) as $e |
    "# HELP mgmt_reconcile_last_run_timestamp_seconds Last tick of the node reconciler that evaluated (any verdict).",
    "# TYPE mgmt_reconcile_last_run_timestamp_seconds gauge",
    "mgmt_reconcile_last_run_timestamp_seconds \($lr)",
    "# HELP mgmt_reconcile_node_state 1 for the state a reconcile:auto node is in (idle|pending|syncing|parked).",
    "# TYPE mgmt_reconcile_node_state gauge",
    ($e[] | .key as $n | .value.state as $s
      | ("idle","pending","syncing","parked") as $x
      | "mgmt_reconcile_node_state{node=\"\($n)\",state=\"\($x)\"} \(if $s == $x then 1 else 0 end)"),
    "# HELP mgmt_reconcile_sync_started_timestamp_seconds When the running sync of this node began (0 = none running).",
    "# TYPE mgmt_reconcile_sync_started_timestamp_seconds gauge",
    ($e[] | "mgmt_reconcile_sync_started_timestamp_seconds{node=\"\(.key)\"} \(if .value.state == "syncing" then .value.since else 0 end)"),
    "# HELP mgmt_reconcile_node_info Per node that is not idle: since when (the value), its state and the reason the reconciler gives (ASCII, at most 160 chars).",
    "# TYPE mgmt_reconcile_node_info gauge",
    ($e[] | select(.value.state != "idle")
      | "mgmt_reconcile_node_info{node=\"\(.key)\",state=\"\(.value.state)\",reason=\"\((.value.reason // "") | gsub("—"; "-") | gsub("→"; "->") | gsub("[^ -~]"; "") | gsub("[\"\\\\]"; "") | .[0:160])\"} \(.value.since // 0)"),
    "# HELP mgmt_reconcile_sync_attempts_total Real sync attempts of this node, by how the verb ended (ok|failed|impossible|interrupted). A gate refusal (verb exit 2, nothing touched) is not an attempt. Kept in state.json: clearing that file restarts it at 0.",
    "# TYPE mgmt_reconcile_sync_attempts_total counter",
    ($e[] | .key as $n | .value.attempts as $a | ("ok","failed","impossible","interrupted") as $o
      | "mgmt_reconcile_sync_attempts_total{node=\"\($n)\",outcome=\"\($o)\"} \($a[$o]? // 0)")
  ' <<<"$ST")" || return 0
  # The rollout's series exist only while the switch is on — switch off, the file is what it was.
  if [ "$rollout_on" = true ] && [ -n "$RO" ]; then
    body+=$'\n'"$(jq -r '
      "# HELP mgmt_reconcile_rollout_stage 1 for the stage the fleet rollout of target is in (canary|fleet|done|halted).",
      "# TYPE mgmt_reconcile_rollout_stage gauge",
      (.target as $t | .kind as $k | .stage as $s | ("canary","fleet","done","halted") as $x
        | "mgmt_reconcile_rollout_stage{target=\"\($t)\",kind=\"\($k)\",stage=\"\($x)\"} \(if $s == $x then 1 else 0 end)"),
      "# HELP mgmt_reconcile_rollout_started_timestamp_seconds When the current (or last) fleet rollout began.",
      "# TYPE mgmt_reconcile_rollout_started_timestamp_seconds gauge",
      "mgmt_reconcile_rollout_started_timestamp_seconds{target=\"\(.target)\"} \(.started_at)",
      "# HELP mgmt_reconcile_rollout_halted 1 while the rollout is halted, by reason (differential = MgmtRolloutDifferential firing, unreadable = the box could not read it, workload-health = a workload went unhealthy since the rollout started (FU-278), workload-health-unreadable = the workload read failed, kata-probe = a Docker pod does not work on the first kata node of this target, kata-probe-unreadable = that probe could not run).",
      "# TYPE mgmt_reconcile_rollout_halted gauge",
      (. as $r | ("differential","unreadable","workload-health","workload-health-unreadable","kata-probe","kata-probe-unreadable") as $x
        | "mgmt_reconcile_rollout_halted{reason=\"\($x)\"} \(if $r.stage == "halted" and $r.halt_reason == $x then 1 else 0 end)"),
      "# HELP mgmt_reconcile_rollout_kata_probe_held 1 while the kata probe holds the rollout (G18): the node it ran on, its result (failed|unreadable) and its one line (ASCII, at most 160 chars).",
      "# TYPE mgmt_reconcile_rollout_kata_probe_held gauge",
      (if .stage == "halted" and (.halt_reason == "kata-probe" or .halt_reason == "kata-probe-unreadable") then .kata_probe else empty end
        | "mgmt_reconcile_rollout_kata_probe_held{node=\"\(.node)\",result=\"\(.result)\",detail=\"\(.detail | gsub("—"; "-") | gsub("[^ -~]"; "") | gsub("[\"\\\\]"; "") | .[0:160])\"} 1"),
      "# HELP mgmt_reconcile_rollout_workload_held 1 per workload the rollout is held on (FU-278): unhealthy now, healthy at the rollout-start snapshot.",
      "# TYPE mgmt_reconcile_rollout_workload_held gauge",
      (if .stage == "halted" and .halt_reason == "workload-health" then (.wh.held // [])[] else empty end
        | "mgmt_reconcile_rollout_workload_held{workload=\"\(.key)\",class=\"\(.class)\",revision=\"\(.revision | gsub("[\"\\\\]"; ""))\"} 1"),
      "# HELP mgmt_reconcile_rollout_canary_wait_started_timestamp_seconds When the canary stage began waiting for evidence (0 = not waiting).",
      "# TYPE mgmt_reconcile_rollout_canary_wait_started_timestamp_seconds gauge",
      "mgmt_reconcile_rollout_canary_wait_started_timestamp_seconds \(if .stage == "canary" then .canary_wait_started else 0 end)",
      "# HELP mgmt_reconcile_rollout_canary_timed_out 1 when this rollout left its canary stage on the timeout, without evidence for every canary.",
      "# TYPE mgmt_reconcile_rollout_canary_timed_out gauge",
      "mgmt_reconcile_rollout_canary_timed_out \(if .canary_timed_out and .stage != "done" then 1 else 0 end)",
      "# HELP mgmt_reconcile_rollout_canary_exercised 1 once mgmt-rollout-evidence.sh said the canary of this type was exercised on the target.",
      "# TYPE mgmt_reconcile_rollout_canary_exercised gauge",
      (.evidence as $e | .canaries | to_entries[]
        | "mgmt_reconcile_rollout_canary_exercised{node=\"\(.value)\",type=\"\(.key)\"} \(if $e[.value] then 1 else 0 end)"),
      "# HELP mgmt_reconcile_rollout_node_synced_timestamp_seconds When this rollout synced the node (to the target label).",
      "# TYPE mgmt_reconcile_rollout_node_synced_timestamp_seconds gauge",
      (.nodes | to_entries[]
        | "mgmt_reconcile_rollout_node_synced_timestamp_seconds{node=\"\(.key)\",target=\"\(.value.target)\"} \(.value.synced_at)"),
      "# HELP mgmt_reconcile_rollout_cause_info 1 per node whose CONFIRMED install diff started this rollout (axes = what drifted, key = the declared version/schematic), while the rollout is not done.",
      "# TYPE mgmt_reconcile_rollout_cause_info gauge",
      (def lbl: tostring | gsub("[^ -~]"; "") | gsub("[\"\\\\]"; "") | .[0:120];
       if .stage != "done" then (.cause.nodes // [])[] else empty end
        | "mgmt_reconcile_rollout_cause_info{node=\"\(.node | lbl)\",axes=\"\(.axes | lbl)\",key=\"\(.key | lbl)\"} 1")
    ' <<<"$RO")" || return 0
  fi
  tmp="$(mktemp "$TEXTDIR/.mgmt_reconcile.XXXXXX")" || return 0
  printf '%s\n' "$body" >"$tmp" && chmod 0644 "$tmp" && mv -f "$tmp" "$TEXTDIR/mgmt_reconcile.prom"
}

# ── 1. a sync this loop was in the middle of when it died (box reboot, unit timeout) ─────────────
# The lock is ours, so nothing is running it any more. The attempt is spent: park, never resume —
# the node may be anywhere between cordoned and half-installed, and that is a human read.
for n in $(jq -r 'to_entries[] | select(.value.state == "syncing") | .key' <<<"$ST"); do
  log "$n: found mid-sync with no running tick — PARKED (interrupted; the attempt is spent)"
  attempt_record "$n" "$(field "$n" key)" interrupted "$(jq -r --arg n "$n" '.[$n].since // empty | numbers' <<<"$ST")"
  set_node "$n" parked "$(field "$n" key)" "interrupted: the loop died mid-sync (reboot/timeout) — read the node; clears once diff zero AND node-maintenance.sh verify passes" interrupted
  close_verb_window "$n"
done
save

# ── 2. the policy: reconcile:auto nodes (default manual) + the rollout switch ────────────────────
if [ -n "${RECONCILE_MACHINES_JSON:-}" ]; then mj="$(cat "$RECONCILE_MACHINES_JSON")"
else mj="$(cd "$REPO" && mgmt_x yq -o=json machines/machines.yaml 2>/dev/null)"; fi
auto="$(jq -r '.machines[] | select(.reconcile == "auto") | .name' <<<"$mj" 2>/dev/null)" \
  || { log "FATAL machines/machines.yaml unreadable — no tick"; emit; exit 1; }
[ "$(jq -r '.reconcile_rollout.enabled // false' <<<"$mj" 2>/dev/null)" = true ] && rollout_on=true
if [ "$rollout_on" != true ]; then
  # Switch off: the pilot scope (absent = every auto node — the reconciler's original semantics).
  auto="$(jq -r --arg a "$auto" '.reconcile_rollout.pilot as $p | $a | split("\n")[] | select(length > 0)
                                 | . as $n | select($p == null or ($p | index($n)) != null)' <<<"$mj")"
fi
# A node that left `auto` (or the inventory) leaves the STATE and the metrics with it — but not the
# record of what was done to it: `.attempt` (the one-attempt rule) and `.attempts` (the counter)
# stay, so a node that comes back in scope (manual → auto, the pilot widened, the switch back on)
# is not synced a second time on the same key and its counter does not restart. An entry without
# a `state` is such a record; emit publishes nothing for it.
ST="$(jq -c --argjson keep "$(printf '%s\n' "$auto" | jq -R . | jq -sc 'map(select(length > 0))')" \
      'with_entries(if (.key as $k | $keep | index($k)) then .
                    else .value |= with_entries(select(.key == "attempt" or .key == "attempts")) end
                    | select(.value | length > 0))' <<<"$ST")"

# kubectl from the box, for the pressure taints (the windows read below keeps its own call).
kube() {
  if [ -n "${RECONCILE_KUBECTL:-}" ]; then $RECONCILE_KUBECTL "$@"; return; fi
  local kc="${KUBECONFIG:-}"; [ -f "$kc" ] || kc=/var/lib/mgmt/kubeconfig
  ( cd "$REPO" && mgmt_x kubectl --kubeconfig "$kc" "$@" )
}
# The pressure (FU-273): the listed nodes carry TAINT_KEY=<target>:PreferNoSchedule, every other node
# loses the key. Idempotent, and only this key is ever read or written. A failure is logged and
# never gates anything — the taint is a preference, the verb's gates are the gates.
reconcile_taints() {  # <target> [node...]
  local t="$1"; shift
  local want nodes n eff
  want="$(printf '%s\n' "$@" | jq -R . | jq -sc 'map(select(length > 0))')"
  if ! nodes="$(kube get nodes -o json 2>/dev/null)" || ! jq -e '.items' >/dev/null 2>&1 <<<"$nodes"; then
    log "pressure: cannot read the nodes — $TAINT_KEY not reconciled this tick (a preference, never a gate)"; return 0
  fi
  while IFS=$'\t' read -r n eff; do
    [ -n "$n" ] || continue
    if kube taint node "$n" "$TAINT_KEY:$eff-" >/dev/null 2>&1; then log "pressure: $n — $TAINT_KEY:$eff removed"
    else log "pressure: $n — removing $TAINT_KEY:$eff FAILED"; fi
  done < <(jq -r --arg k "$TAINT_KEY" --argjson w "$want" '.items[] | .metadata.name as $n
             | (.spec.taints // [])[] | select(.key == $k)
             | select(($w | index($n)) == null or .effect != "PreferNoSchedule") | "\($n)\t\(.effect)"' <<<"$nodes")
  for n in $(jq -r --arg k "$TAINT_KEY" --arg t "$t" --argjson w "$want" '.items[]
               | select(.metadata.name as $n | $w | index($n) != null)
               | select(any((.spec.taints // [])[]; .key == $k and .value == $t and .effect == "PreferNoSchedule") | not)
               | .metadata.name' <<<"$nodes"); do
    if kube taint node "$n" "$TAINT_KEY=$t:PreferNoSchedule" --overwrite >/dev/null 2>&1; then
      log "pressure: $n — tainted $TAINT_KEY=$t:PreferNoSchedule"
    else log "pressure: $n — tainting FAILED"; fi
  done
}

# Switch turned off with a rollout on record: lift its pressure and forget it (the pilot scope has
# no rollout). Only reachable when rollout.json exists, so the switch-off path is otherwise unchanged.
if [ "$rollout_on" != true ] && [ -n "$RO" ]; then
  log "rollout switch is OFF — lifting $TAINT_KEY and retiring the rollout record ($(jq -r '"\(.target) \(.stage)"' <<<"$RO"))"
  reconcile_taints "$(jq -r .target <<<"$RO")"
  RO=''; rm -f "$RO_FILE"
fi
if [ -z "$auto" ]; then log "no node declares reconcile: auto — nothing to reconcile"; save; emit stamp; exit 0; fi
log "reconcile:auto$([ "$rollout_on" = true ] && echo " (fleet rollout ON)") — $(tr '\n' ' ' <<<"$auto")"

# ── 3. the declaration: node_install_targets from main's APPLIED state ───────────────────────────
tf="$(mktemp)"; df="$(mktemp)"; trap 'rm -f "$tf" "$df" "$tf.auto"' EXIT
if [ -n "${RECONCILE_TARGETS_JSON:-}" ]; then cp "$RECONCILE_TARGETS_JSON" "$tf"
else
  [ -f "$MAIN_STATE" ] || { log "FATAL no main state at $MAIN_STATE — the reconciler runs on the box"; emit; exit 1; }
  # init EVERY run, lockfile read-only — a no-op while the cached providers match the lock, and
  # what heals them after a provider bump on master (the #2043 class; 2026-09-27 every reconcile
  # tick from 13:17Z died at the `output` below with the checkout initialised but plugins missing)
  ( cd "$REPO" && tofu -chdir=tofu init -input=false -lockfile=readonly >/dev/null 2>&1 ) \
    || { log "FATAL cannot initialise the main root — declaration unreadable"; emit; exit 1; }
  ( cd "$REPO" && tofu -chdir=tofu output -state="$MAIN_STATE" -json node_install_targets ) >"$tf" 2>/dev/null \
    || { log "FATAL tofu output node_install_targets failed"; emit; exit 1; }
fi
jq -e 'type == "object"' "$tf" >/dev/null 2>&1 || { log "FATAL node_install_targets is not a map"; emit; exit 1; }
jq -c --argjson a "$(printf '%s\n' "$auto" | jq -R . | jq -sc .)" 'with_entries(select(.key as $k | $a | index($k)))' "$tf" >"$tf.auto"
# The declaration read ONCE (one jq pass, not one per node field — the rollout reads it hundreds of
# times a tick). DECL[<node>/<field>] is exactly what `jq -r '.[$n][$f] // ""'` prints for the four
# fields read here, DKEY[<node>] what `.[$n] | "\(.version)/\(.schematic)"` prints. The cache is used
# only when every entry is an object whose four fields are strings (or absent/null) and no name or
# value holds a tab, newline, NUL or \x1f (the separator); otherwise DECL_OK stays empty and every
# read is the per-call jq below — the same output either way.
declare -A DECL=() DKEY=(); DECL_OK=""
if decl_rows="$(jq -r 'def safe: (explode | map(select(. == 0 or . == 9 or . == 10 or . == 31)) | length) == 0;
      if all(to_entries[]; (.key | safe) and (.value | type) == "object"
             and all(.value.version, .value.schematic, .value.role, .value.class;
                     . == null or (type == "string" and safe)))
      then to_entries[] | select(.key != "") | .value as $d
        | [.key, ($d.version // ""), ($d.schematic // ""), ($d.role // ""), ($d.class // ""),
           "\($d.version)/\($d.schematic)", "."] | join("\u001f")
      else error("unsafe") end' "$tf" 2>/dev/null)"; then
  while IFS=$'\x1f' read -r dn dv ds dr dc dk _; do
    [ -n "$dn" ] || continue   # {} prints nothing: the one empty line <<< still feeds
    DECL[$dn/version]="$dv"; DECL[$dn/schematic]="$ds"; DECL[$dn/role]="$dr"; DECL[$dn/class]="$dc"; DKEY[$dn]="$dk"
  done <<<"$decl_rows"
  DECL_OK=1
fi
unset decl_rows dn dv ds dr dc dk
decl_cached() { [ -n "$DECL_OK" ] && [ -n "$1" ]; }   # <node>: the empty name is never cached
keyof()  {  # <node> → version/schematic ("null/null" for a node the map lacks — jq's own answer)
  if decl_cached "$1"; then printf '%s\n' "${DKEY[$1]-null/null}"; return; fi
  jq -r --arg n "$1" '.[$n] | "\(.version)/\(.schematic)"' "$tf"
}
keyor()  {  # <node> → version/schematic, "" for a node the map lacks
  if decl_cached "$1"; then printf '%s\n' "${DKEY[$1]-}"; return; fi
  jq -r --arg n "$1" '.[$n] | if . == null then "" else "\(.version)/\(.schematic)" end' "$tf"
}
decl()   {  # <node> <field>
  if decl_cached "$1"; then case "$2" in version|schematic|role|class) printf '%s\n' "${DECL[$1/$2]-}"; return ;; esac; fi
  jq -r --arg n "$1" --arg f "$2" '.[$n][$f] // ""' "$tf"
}

# ── 4. the diff: mgmt-probe.sh's check_nodes, for the auto nodes only ────────────────────────────
# ONE diff (§MB4 layer 1: the detector first, the sync's completion condition second). DRY_RUN=1:
# this call must never overwrite the belt's own textfile.
diff_nodes() {  # <targets-file> <out>
  if [ -n "${RECONCILE_DIFF_CMD:-}" ]; then $RECONCILE_DIFF_CMD "$1" "$2"; return; fi
  # `substrate` is in the SKIP list for the same reason as the rest (FU-254): these callers want
  # the node diff, not the belt — and the substrate check reaches out to the GitHub API.
  MODE=belt DRY_RUN=1 SKIP="tofu talos ansible creds substrate" NODE_TARGETS_JSON="$1" NODE_DRIFT_OUT="$2" \
    bash "$REPO/mgmt/scripts/mgmt-probe.sh" >/dev/null 2>&1
  [ -s "$2" ]
}
# <node> <axis> → drift|ok|"": the second tab field of the FIRST line whose first field is "<node> <axis>".
# AX holds $df parsed once, by ax_load in THIS shell right after each diff (axis runs inside $(…), so a
# load there would die with the subshell). A key with a backslash goes to awk, whose -v would unescape it.
declare -A AX=()
ax_load() {
  local line k rest
  AX=()
  while IFS= read -r line || [ -n "$line" ]; do
    k="${line%%$'\t'*}"; [ -n "$k" ] || continue
    if [ "$k" = "$line" ]; then rest=""; else rest="${line#*$'\t'}"; rest="${rest%%$'\t'*}"; fi
    [ -n "${AX[$k]+x}" ] || AX[$k]="$rest"
  done <"$df"
}
axis() {
  case "$1 $2" in *\\*) awk -F'\t' -v k="$1 $2" '$1 == k {print $2; exit}' "$df"; return ;; esac
  printf '%s' "${AX[$1 $2]-}"; [ -z "${AX[$1 $2]+x}" ] || printf '\n'
}
diff_nodes "$tf.auto" "$df" || { log "FATAL the node diff produced nothing — no tick"; emit; exit 1; }
ax_load

# ── 5. per node: idle / unreadable / seen once / parked-on-this-key / candidate ─────────────────
# INSYNC (diff zero) and BEHIND (a readable, non-zero, CONFIRMED diff — parked ones included) feed the
# rollout. A diff seen once is in neither: one reading acts on nothing, the pressure taint included.
# SEEN1 = the nodes with such a first sighting. While one DECLARED AT A VERSION NEWER than the
# rollout's target waits for its second tick, the rollout is not declared done (a newer declared
# target re-keys EVERY node at once — without this the tick between the two readings would end the
# rollout and the supersede would start as a fresh one). Any other first sighting — a node of the
# same or an older version, a read that comes and goes — holds nothing open.
cands=(); INSYNC=(); BEHIND=(); SEEN1=()
# What the LAST tick left per node, read in one pass: the sighting, the attempt on record, a sync
# whose completion read is still owed. The sightings are then dropped from the state — only a tick
# that reads the same diff again writes one back, so clean, different and unreadable reads all
# reset it (seen twice, header).
declare -A SEEN_K=() SEEN_A=() SEEN_F=() SEEN_C=() ATT_K=() ATT_AT=() ATT_OUT=() UNC_K=() UNC_AT=()
while IFS=$'\x1f' read -r pn p1 p2 p3 p4 p5 p6 p7 p8 p9 _; do
  [ -n "$pn" ] || continue
  SEEN_K[$pn]="$p1"; SEEN_A[$pn]="$p2"; SEEN_F[$pn]="$p3"; SEEN_C[$pn]="$p4"
  ATT_K[$pn]="$p5"; ATT_AT[$pn]="$p6"; ATT_OUT[$pn]="$p7"; UNC_K[$pn]="$p8"; UNC_AT[$pn]="$p9"
done < <(jq -r 'to_entries[] | .value as $v
  | [.key, $v.seen.key, $v.seen.axes, $v.seen.first, $v.seen.confirmed, $v.attempt.key, $v.attempt.at, $v.attempt.outcome,
     $v.unconfirmed.key, $v.unconfirmed.at, "."] | map(. // "" | tostring) | join("\u001f")' <<<"$ST")
unset pn p1 p2 p3 p4 p5 p6 p7 p8 p9
ST="$(jq -c 'map_values(del(.seen))' <<<"$ST")"
for n in $auto; do
  key="$(keyor "$n")"
  role="$(decl "$n" role)"
  if [ -z "$key" ]; then log "$n: auto but not in node_install_targets — nothing declared to sync to"; continue; fi
  seen_k="${SEEN_K[$n]-}"; seen_a="${SEEN_A[$n]-}"; seen_f="${SEEN_F[$n]-}"; seen_c="${SEEN_C[$n]-}"
  # The attempt on record names a declared key; the declaration moving on is what retires it.
  ak="${ATT_K[$n]-}"
  if [ -n "$ak" ] && [ "$ak" != "$key" ]; then
    log "$n: the declared key moved ($ak → $key) — the attempt record on $ak is retired"
    drop "$n" attempt; ak=""
  fi
  if [ "$role" = controlplane ] && [ "$rollout_on" != true ]; then
    log "$n: declared controlplane — without the fleet rollout the reconciler never syncs a control plane (reconcile_rollout.enabled)"
    set_node "$n" parked "$key" "declared controlplane with reconcile: auto — control planes sync only through the fleet rollout (machines.yaml reconcile_rollout)" guard; continue
  fi
  for a in labels taints ephemeral_disk registered; do
    [ "$(axis "$n" "$a")" = drift ] && log "$n: $a drift — reported by the belt, not reconciled here"
  done
  r="$(axis "$n" reachable)"; v="$(axis "$n" version)"; s="$(axis "$n" schematic)"
  if [ "$r" != ok ] || [ -z "$v" ] || [ -z "$s" ]; then
    log "$n: live state unreadable (reachable=${r:-?} version=${v:-?} schematic=${s:-?}) — no action (MgmtNodeMissing owns an absent node)"
    [ -n "$(field "$n" state)" ] || set_node "$n" idle "$key" "live unreadable"
    # A sync still waiting for its completion read: that wait has an end (header: unreadable).
    uk="${UNC_K[$n]-}"; uat="${UNC_AT[$n]-}"
    if [ -n "$uk" ] && [ "$uk" = "$key" ] && [ $(( $(now) - ${uat:-0} )) -gt "$UNCONFIRMED_TIMEOUT" ]; then
      drop "$n" unconfirmed
      set_node "$n" parked "$key" "unconfirmed: the verb exited 0 at $(iso "$uat") and the completion read has been unreadable for $(( ($(now) - uat) / 60 )) min since (reachable=${r:-?} version=${v:-?} schematic=${s:-?}) - nobody can say the node runs $key. Clears like a verb-failed park: diff zero AND node-maintenance.sh verify passes" unconfirmed
      log "$n: PARKED (unconfirmed) — synced $(iso "$uat"), completion read unreadable for over ${UNCONFIRMED_TIMEOUT}s; clears once it reads zero AND node-maintenance.sh verify passes"
    fi
    continue
  fi
  # A sync whose completion read was unreadable (header: unreadable). This tick reads: settle it.
  uk="${UNC_K[$n]-}"; uat="${UNC_AT[$n]-}"
  [ -z "$uk" ] || drop "$n" unconfirmed
  [ "$uk" = "$key" ] || uk=""   # a sync to a key the declaration has left settles nothing
  if [ "$v" = ok ] && [ "$s" = ok ]; then
    if [ "$(field "$n" state)" = parked ]; then
      pc="$(park_cause "$n")"
      if [ "$pc" = verb-failed ] || [ "$pc" = interrupted ] || [ "$pc" = unconfirmed ]; then
        # The version was never what failed: diff zero says nothing about health (FU-276).
        if ! node_verify "$n"; then
          log "$n: diff is zero but the park is $pc and node-maintenance.sh verify FAILS (or cannot read) — stays PARKED, not counted synced"
          set_node "$n" parked "$(field "$n" key)" "$pc; diff zero, health check failing since $(date -u +%FT%TZ) — read the node (node-maintenance.sh verify $n)" "$pc"
          continue
        fi
        log "$n: diff is zero AND node-maintenance.sh verify passes — clearing the $pc park on $(field "$n" key)"
      else
        log "$n: diff is zero — clearing the park on $(field "$n" key)${pc:+ ($pc)}"
      fi
    fi
    if [ -n "$uk" ]; then
      log "$n: SYNCED — the completion read is back and the diff is zero at $key (the verb returned $(iso "$uat"))"
      if [ "$rollout_on" = true ] && [ -n "$RO" ] && [ "$(jq -r .target <<<"$RO")" = "$(decl "$n" version)" ]; then
        RO="$(jq -c --arg n "$n" --arg t "$(decl "$n" version)" --argjson s "$uat" '.nodes[$n] = {target:$t, synced_at:$s}' <<<"$RO")"
      fi
    fi
    [ "$(field "$n" state)" = idle ] || log "$n: in sync at $key — idle"
    set_node "$n" idle "$key" "in sync"; INSYNC+=("$n"); continue
  fi
  axes="$(a=""; [ "$v" = ok ] || a=version; [ "$s" = ok ] || a="${a:+$a,}schematic"; printf '%s' "$a")"
  if [ -n "$uk" ]; then
    # The completion read, one tick late, and it disagrees with the verb: the park it always was.
    BEHIND+=("$n")
    set_node "$n" parked "$key" "verb exited 0 but the diff is not zero (version=$v schematic=$s) — read on the first readable tick after the sync" diff-disagrees
    log "$n: PARKED — the verb said done, the diff (read a tick late) disagrees"; continue
  fi
  if [ "$(field "$n" state)" = parked ] && [ "$(field "$n" key)" = "$key" ]; then
    BEHIND+=("$n")
    log "$n: PARKED on $key ($(field "$n" reason)) — not retried; a new declared key or a human clears it"; continue
  fi
  # Seen twice (header): the same diff on the last tick confirms it; anything else is a first sighting.
  if [ "$seen_k" != "$key" ] || [ "$seen_a" != "$axes" ]; then
    ST="$(jq -c --arg n "$n" --arg k "$key" --arg a "$axes" --argjson t "$(now)" \
      '.[$n] = ((.[$n] // {}) + {seen: {key: $k, axes: $a, first: $t}})' <<<"$ST")"
    set_node "$n" pending "$key" "install diff seen once ($axes) — confirming on the next tick"
    log "$n: install diff seen ONCE (version=$v schematic=$s) → declared $key — nothing acts on one reading; confirming on the next tick"
    SEEN1+=("$n"); continue
  fi
  ST="$(jq -c --arg n "$n" --arg k "$key" --arg a "$axes" --argjson f "${seen_f:-$(now)}" --argjson c "${seen_c:-$(now)}" \
    '.[$n] = ((.[$n] // {}) + {seen: {key: $k, axes: $a, first: $f, confirmed: $c}})' <<<"$ST")"
  BEHIND+=("$n")
  # One attempt per (node, declared key), whatever became of its park (header: one attempt).
  if [ "$ak" = "$key" ]; then
    aat="${ATT_AT[$n]-}"; aout="${ATT_OUT[$n]-}"
    set_node "$n" parked "$key" "attempt-spent: the one sync of this key ran $(iso "${aat:-0}") and ended $aout; the diff is non-zero again ($axes) and a key is never synced twice. Clears on a new declared key or by hand (state.json, once the node is read); idle while the diff reads zero — the attempt stays on record" attempt-spent
    log "$n: PARKED (attempt-spent) — confirmed install diff ($axes) on $key, but its one attempt ran $(iso "${aat:-0}") and ended $aout; not synced again"
    continue
  fi
  log "$n: install diff (version=$v schematic=$s) → declared $key — confirmed (first seen $(iso "${seen_f:-0}"))"
  cands+=("$n")
done

# ── 6R. the fleet rollout (switch ON) — decides PICK, the one node this tick may sync ───────────
ro()      { jq -r "$@" <<<"$RO"; }
ro_set()  { RO="$(jq -c "$@" <<<"$RO")"; }
ro_node() { jq -r --arg n "$1" --arg f "$2" '.nodes[$n][$f] // "" | tostring' <<<"$RO"; }
vnewest() { printf '%s\n' "$@" | sed '/^$/d' | sort -V | tail -1; }
volder()  { [ "$1" != "$2" ] && [ "$(vnewest "$1" "$2")" = "$2" ]; }   # $1 older than $2
in_list() { local x="$1" y; shift; for y; do [ "$x" = "$y" ] && return 0; done; return 1; }

# The ranking: `node-maintenance.sh order`'s own rows (ORDER_FORMAT=tsv) — least risky first, and
# its GARAGE/LH columns are the storage half of a node's TYPE. Never re-derived here.
RANKED=(); declare -A STOR=()
load_rank() {
  local out risk node dv solo quorum garage lh
  if [ -n "${RECONCILE_ORDER_CMD:-}" ]; then out="$($RECONCILE_ORDER_CMD)" || return 1
  else out="$(cd "$REPO" && INSTALL_TARGETS="$tf" ORDER_FORMAT=tsv bash scripts/node-maintenance.sh order 2>/dev/null)" || return 1; fi
  [ -n "$out" ] || return 1
  while IFS=$'\t' read -r risk node dv solo quorum garage lh; do
    [ -n "$node" ] || continue
    RANKED+=("$node")
    if [ "$garage" = yes ] || { [ "${lh:-0}" -gt 0 ] 2>/dev/null; }; then STOR[$node]=storage; else STOR[$node]=compute; fi
  done <<<"$out"
  [ ${#RANKED[@]} -gt 0 ]
}
rank_sort() {  # <node...> → the same nodes, least risky first; any the ranking lacks go last
  local r x
  for r in "${RANKED[@]}"; do for x in "$@"; do [ "$x" = "$r" ] && echo "$x"; done; done
  for x in "$@"; do in_list "$x" "${RANKED[@]}" || echo "$x"; done
}
type_of() {  # class × role × schematic × storage — what one canary stands for
  printf '%s/%s/%s/%s' "$(decl "$1" class)" "$(decl "$1" role)" "$(decl "$1" schematic | cut -c1-8)" "${STOR[$1]:-compute}"
}
# mgmt-rollout-evidence.sh (FU-273's C2): 0 exercised, 1 not yet, 2 cannot tell (= not yet). A
# missing script reads "not yet" everywhere — logged once per rollout; the timeout ends the stage.
evidence() {  # <node> <since>
  if [ ! -f "$EVIDENCE" ]; then
    [ "$(ro '.evidence_missing // false')" = true ] || {
      log "rollout: $EVIDENCE does not exist — every canary reads 'not yet'; the canary stage ends on its timeout"
      ro_set '.evidence_missing = true'; }
    return 1
  fi
  local rc=0
  if [ -n "${RECONCILE_EVIDENCE:-}" ]; then bash "$EVIDENCE" "$1" "$2" || rc=$?
  else ( cd "$REPO" && bash "$EVIDENCE" "$1" "$2" ) || rc=$?; fi
  [ "$rc" = 0 ]
}
# How many MgmtRolloutDifferential alerts fire (C2's detector); a non-zero exit = unreadable.
differential() {
  if [ -n "${RECONCILE_DIFFERENTIAL_CMD:-}" ]; then $RECONCILE_DIFFERENTIAL_CMD; return; fi
  local r; r="$(curl -sS --max-time 15 --data-urlencode 'query=ALERTS{alertname="MgmtRolloutDifferential",alertstate="firing"}' "$PROM/api/v1/query")" || return 1
  jq -e '.status == "success"' >/dev/null 2>&1 <<<"$r" || return 1
  jq -r '.data.result | length' <<<"$r"
}
# The box verdict (FU-302): rc 0 ok · 2 degraded · 3 down · anything else = could not run.
verdict() {
  if [ -n "${RECONCILE_VERDICT_CMD:-}" ]; then $RECONCILE_VERDICT_CMD; return; fi
  ( cd "$REPO" && bash mgmt/scripts/mgmt-verdict.sh 2>/dev/null )   # tools from PATH + mgmt_tree_path above (FU-305)
}
# ── FU-278: the workload-health hold ────────────────────────────────────────────────────────────
# The READ is node-maintenance.sh's (generic, no service named); the baseline and the rule are here.
wh_read() {  # → every workload as ONE JSON array; non-zero = unreadable (never an empty "all fine")
  local out
  if [ -n "${RECONCILE_WORKLOAD_HEALTH_CMD:-}" ]; then out="$($RECONCILE_WORKLOAD_HEALTH_CMD)" || return 1
  else out="$(cd "$REPO" && bash scripts/node-maintenance.sh workload-health 2>/dev/null)" || return 1; fi
  jq -se 'length > 0 and all(.[]; (.key | type) == "string" and (.healthy | type) == "boolean")' >/dev/null 2>&1 <<<"$out" || return 1
  jq -sc . <<<"$out"
}
wh_snapshot() {  # the rollout-start baseline; unreadable leaves it unset, and the gate holds until one is taken
  local cur
  if ! cur="$(wh_read)"; then log "rollout: workload-health baseline UNREADABLE — held until one can be taken"; return 1; fi
  ro_set --argjson c "$cur" --argjson t "$(now)" \
    '.wh.baseline = ($c | map({key: .key, value: {healthy, revision}}) | from_entries) | .wh.baseline_at = $t'
  log "rollout: workload-health baseline — $(jq -r length <<<"$cur") workloads, $(jq -r 'map(select(.healthy | not)) | length' <<<"$cur") already unhealthy (those never hold$(jq -r 'map(select(.healthy | not) | .key) | if length > 0 then ": " + join(", ") else "" end' <<<"$cur"))"
}
# The rule, against the baseline. Sets WH_WHY ("" | workload-health | workload-health-unreadable) and
# records the held set in rollout.json (.wh.held — what the log, the pending reasons and the
# mgmt_reconcile_rollout_workload_held series name). A human ack (WH_ACK) adds everything held at
# that moment to .wh.acked for the rest of this rollout.
WH_WHY=""
wh_gate() {
  local cur ev held logged k c r rv
  WH_WHY=""
  if [ "$(ro '.wh.baseline | type')" != object ]; then
    wh_snapshot || { ro_set '.wh.held = []'; WH_WHY=workload-health-unreadable; return 0; }
  fi
  if ! cur="$(wh_read)"; then
    ro_set '.wh.held = []'; WH_WHY=workload-health-unreadable
    log "rollout: the workload-health read is UNREADABLE — held (an unreadable read is a hold)"; return 0
  fi
  ev="$(jq -c --argjson b "$(ro -c '.wh.baseline')" --argjson a "$(ro -c '.wh.acked // []')" '
    [ .[] | select(.healthy | not) | . as $w | ($b[$w.key] // null) as $s
      | select($s == null or $s.healthy == true)        # already unhealthy at the snapshot: never holds (not `// true`: false is falsy)
      | select(($a | index($w.key)) == null)            # acknowledged by a human for this rollout
      | . + { snap_revision: ($s.revision // null),
              verdict: (if .class == "platform" then "hold"
                        elif .class == "stack-important" and $s != null and $s.revision == .revision then "hold"
                        else "log" end) } ]' <<<"$cur")"
  held="$(jq -c 'map(select(.verdict == "hold") | {key, class, revision, since, reason})' <<<"$ev")"
  if [ -e "$WH_ACK" ]; then
    if [ "$held" != '[]' ]; then
      ro_set --argjson h "$held" '.wh.acked = ((.wh.acked // []) + ($h | map(.key)) | unique)'
      log "rollout: workload-health hold ACKED by a human ($WH_ACK) — $(jq -r 'map(.key) | join(", ")' <<<"$held") no longer hold this rollout"
      held='[]'
    else log "rollout: $WH_ACK present but nothing is held — ignored"; fi
    rm -f "$WH_ACK"
  fi
  # Log-only verdicts: once per workload and revision, not every tick.
  while IFS=$'\t' read -r k c rv r; do
    [ -n "$k" ] || continue
    [ "$(ro --arg k "$k" '.wh.logged[$k] // ""')" = "$rv" ] && continue
    log "rollout: $k ($c) unhealthy on revision $rv — logged, not held ($([ "$c" = stack-singleton ] && echo "a stack singleton" || echo "a new revision since the snapshot: the stack's own change")): $r"
    ro_set --arg k "$k" --arg rv "$rv" '.wh.logged[$k] = $rv'
  done < <(jq -r '.[] | select(.verdict == "log") | [.key, .class, .revision, .reason] | @tsv' <<<"$ev")
  ro_set --argjson h "$held" '.wh.held = $h'
  [ "$held" = '[]' ] || WH_WHY=workload-health
}
wh_names() { ro -r '[.wh.held[]? | "\(.key)@\(.revision) (\(.class), unhealthy since \(.since): \(.reason))"] | join("; ")'; }

# ── G18: the kata probe ─────────────────────────────────────────────────────────────────────────
# Sets KP_WHY ("" | kata-probe | kata-probe-unreadable). Owed once per TARGET, from the moment a
# kata node is on it; the record names its target, so a supersede owes a new one by itself.
KP_WHY=""
kata_gate() {
  local t n rc=0 out res ack=""
  KP_WHY=""; t="$(ro .target)"
  # An ack answers a hold that is ON RECORD for this target; any other is stale and goes, unused —
  # else one touched just after a retry passed would skip the next target's probe.
  if [ -e "$KP_ACK" ]; then
    rm -f "$KP_ACK"
    if [ "$(ro --arg t "$t" '.kata_probe | . != null and .target == $t and (.result == "failed" or .result == "unreadable")')" = true ]; then ack=1
    else log "rollout: $KP_ACK removed unused — no kata-probe hold on record for $t"; fi
  fi
  [ "$(ro .kind)" != revert ] || return 0
  [ "$(ro --arg t "$t" '.kata_probe | . != null and .target == $t and (.result == "passed" or .result == "acked")')" != true ] || return 0
  n="$(ro --arg t "$t" --argjson k "$(jq -c '[.machines[] | select(.kata == true) | .name]' <<<"$mj")" \
    '[.nodes | to_entries[] | select(.value.target == $t) | select(.key as $n | $k | index($n)) ] | sort_by(.value.synced_at) | .[0].key // ""')"
  [ -n "$n" ] || return 0   # no kata node runs the target yet: nothing to test, nothing to hold
  if [ -n "$ack" ]; then
    res=acked; out="acknowledged by a human"
    log "rollout: kata probe ACKED by a human ($KP_ACK) — $t goes on without it"
  else
    if [ -n "${RECONCILE_KATA_PROBE_CMD:-}" ]; then out="$($RECONCILE_KATA_PROBE_CMD "$n")" || rc=$?
    else out="$(cd "$REPO" && bash mgmt/scripts/mgmt-kata-probe.sh "$n")" || rc=$?; fi
    out="$(tail -1 <<<"$out")"
    case "$rc" in
      0) res=passed; log "rollout: kata probe on $t passed — $out" ;;
      1) res=failed; KP_WHY=kata-probe ;;
      *) res=unreadable; KP_WHY=kata-probe-unreadable ;;
    esac
  fi
  ro_set --arg t "$t" --arg n "$n" --arg r "$res" --arg o "${out:-the probe said nothing (exit $rc)}" --argjson at "$(now)" \
    '.kata_probe = {target: $t, node: $n, result: $r, detail: $o, at: $at}'
}
# A rollout with no node left to sync is not done while its probe is failing: <target> → 0 = held.
kata_holds_end() {
  [ "$(ro .stage)" != "done" ] || return 1
  kata_gate; [ -n "$KP_WHY" ] || return 1
  halt_rollout "$1" "$KP_WHY"
}

set_stage() {  # <stage>
  [ "$(ro .stage)" = "$1" ] && return 0
  ro_set --arg s "$1" --argjson t "$(now)" '.stage = $s | .stage_since = $t'
}
# Why a rollout moves <target>: the candidates declared at it, each with the sighting that confirmed it.
rollout_cause() {  # <target> → JSON
  local c starters=()
  for c in "${cands[@]}"; do [ "$(decl "$c" version)" = "$1" ] && starters+=("$c"); done
  jq -c --argjson w "$(printf '%s\n' "${starters[@]}" | jq -R . | jq -sc 'map(select(length > 0))')" --argjson now "$(now)" \
    '. as $st | {confirmed_at: $now, nodes: [$w[] | . as $n | ($st[$n].seen // {})
       | {node: $n, axes: (.axes // ""), key: (.key // ""), first_seen: (.first // null), confirmed_at: (.confirmed // null)}]}' <<<"$ST"
}
cause_line() { ro '[.cause.nodes[] | "\(.node) \(.axes) → \(.key) (first seen \(.first_seen // 0 | todate), confirmed \(.confirmed_at // 0 | todate))"] | join("; ")'; }
rollout_start() {  # <target> — only ever reached with cands, i.e. CONFIRMED diffs
  local t="$1" prev="" kind=forward stage=canary prior='[]' cause kp=null
  # kp names its own target: the kata probe is owed once per target, across rollouts
  if [ -n "$RO" ]; then prev="$(ro .target)"; kp="$(ro -c '.kata_probe // null')"; fi
  cause="$(rollout_cause "$t")"
  if [ -n "$prev" ] && volder "$t" "$prev"; then
    # A declared target OLDER than the last rollout's is a human revert commit: no canary (the
    # version ran before), never halted by the differential (that is what asked for it), and the
    # nodes the last rollout moved go back first.
    kind=revert; stage=fleet; prior="$(ro -c '[.nodes | keys[]]')"
  elif [ "$prev" = "$t" ]; then
    stage=fleet   # the same target as the last rollout (its deferred nodes, a cleared park): canaries proved it
  fi
  RO="$(jq -nc --arg t "$t" --arg k "$kind" --arg s "$stage" --arg p "$prev" --argjson pr "$prior" --argjson kp "$kp" --argjson now "$(now)" \
    '{kata_probe:$kp, target:$t, kind:$k, stage:$s, started_at:$now, stage_since:$now, prev_target:$p, prior:$pr,
      canaries:{}, canaries_picked:false, evidence:{}, canary_wait_started:0, canary_timed_out:false,
      halt_reason:"", halted_from:"", nodes:{}, superseded:[],
      wh:{baseline:null, baseline_at:0, acked:[], logged:{}, held:[]}}')"
  ro_set --argjson c "$cause" '.cause = $c'
  log "rollout: START $t ($kind) — stage $stage${prev:+ (previous rollout: $prev)} — cause: $(cause_line)"
  # FU-278: the workload-health baseline, before the first window. Not on a revert (never held).
  [ "$kind" = revert ] || wh_snapshot || true
}
rollout_supersede() {  # <newer target>
  local old; old="$(ro .target)"
  # The cause moves with the target: the superseded one stays on record in its superseded[] entry.
  ro_set --arg t "$1" --arg o "$old" --argjson now "$(now)" --argjson c "$(rollout_cause "$1")" \
    '.superseded += [{from:$o, to:$t, at:$now, cause:(.cause // null)}] | .cause = $c'
  log "rollout: SUPERSEDED $old → $1 — the not-yet nodes skip $old; those already on it get $1 in the next rollout; back to the canary stage — cause: $(cause_line)"
  ro_set --arg t "$1" --argjson now "$(now)" \
    '.target = $t | .kind = "forward" | .stage = "canary" | .stage_since = $now
     | .canaries = {} | .canaries_picked = false | .evidence = {} | .canary_wait_started = 0 | .canary_timed_out = false
     | .halt_reason = "" | .halted_from = ""'
}
rollout_done() {  # <why>
  [ "$(ro .stage)" = done ] && return 0
  set_stage done; log "rollout: $(ro .target) DONE — $1"
}
pick_canaries() {  # <target> <work node...> — one per non-CP type, the least risky of each
  local t="$1" n m c ty insync_t=(); shift
  declare -A seen=()
  for n in "${INSYNC[@]}"; do [ "$(decl "$n" version)" = "$t" ] && insync_t+=("$n"); done
  for n in $(rank_sort "$@"); do
    [ "$(decl "$n" role)" = controlplane ] && continue   # CPs go last; the CP verb's post-check is their predicate
    ty="$(type_of "$n")"; [ -n "${seen[$ty]:-}" ] && continue; seen[$ty]=1
    c="$n"
    # A member of this type ALREADY on the target (the tofu canary override) is the canary: it has
    # been carrying the new version, so the stage waits on its evidence instead of a second sync.
    for m in $(rank_sort "${insync_t[@]}"); do [ "$(type_of "$m")" = "$ty" ] && { c="$m"; break; }; done
    ro_set --arg ty "$ty" --arg c "$c" '.canaries[$ty] = $c'
    if [ "$c" != "$n" ]; then
      ro_set --arg c "$c" --arg t "$t" '.nodes[$c] = {target:$t, synced_at:.started_at, already:true}'
      log "rollout: canary for $ty is $c (already on $t)"
    else log "rollout: canary for $ty is $c"; fi
  done
  ro_set '.canaries_picked = true'
}

halt_release() {  # <why> → what releases it, for the pending reasons
  case "$1" in
    differential|unreadable) echo "resumes when MgmtRolloutDifferential clears" ;;
    workload-health) echo "held on $(wh_names) — resumes when they are healthy again, or on an ack (touch $WH_ACK)" ;;
    kata-probe|kata-probe-unreadable) echo "kata probe: $(ro .kata_probe.detail) — resumes when mgmt-kata-probe.sh passes on $(ro .kata_probe.node), or on an ack (touch $KP_ACK)" ;;
    workload-health-unreadable) echo "the workload-health read (node-maintenance.sh workload-health) failed — resumes when it reads" ;;
  esac
}
halt_rollout() {  # <target> <why> — stage halted, the reason recorded + logged, the pressure lifted
  local T="$1" why="$2" msg
  case "$why" in
    differential) msg="MgmtRolloutDifferential is firing" ;;
    unreadable) msg="MgmtRolloutDifferential is unreadable (an unreadable gate is a no)" ;;
    workload-health) msg="HELD on workload health (FU-278; never a revert): $(wh_names)" ;;
    kata-probe) msg="the kata probe FAILED (G18; never a revert): $(ro .kata_probe.detail)" ;;
    kata-probe-unreadable) msg="the kata probe could not run (an unreadable gate is a no): $(ro .kata_probe.detail)" ;;
    workload-health-unreadable) msg="the workload-health read failed (an unreadable read is a hold)" ;;
  esac
  if [ "$(ro .stage)" != halted ]; then
    ro_set --arg s "$(ro .stage)" '.halted_from = $s'
    log "rollout: $T HALTED — $msg; no sync starts, pressure lifted"
  elif [ "$(ro .halt_reason)" != "$why" ] || [ "${why#workload-health}" != "$why" ] || [ "${why#kata-probe}" != "$why" ]; then
    log "rollout: $T still halted — $msg"
  fi
  set_stage halted; ro_set --arg w "$why" '.halt_reason = $w'
  reconcile_taints "$T"   # no node listed: while the fleet looks worse, push no more work onto it
}

seen1_newer() {  # <target> → SEEN1_NEWER: the first sightings declared at a version newer than it
  local c; SEEN1_NEWER=()
  for c in "${SEEN1[@]}"; do volder "$1" "$(decl "$c" version)" && SEEN1_NEWER+=("$c"); done
  [ ${#SEEN1_NEWER[@]} -gt 0 ]
}
SEEN1_NEWER=()
PICK=""
rollout_plan() {
  local T c n work=() behind_t=() pend=() waiting=() ordered=() workers=() cps=() since ws f frc why
  if [ ${#cands[@]} -eq 0 ]; then
    if [ -n "$RO" ] && [ "$(ro .stage)" != "done" ] && seen1_newer "$(ro .target)"; then
      log "rollout: $(ro .target) not judged this tick — ${#SEEN1_NEWER[@]} node(s) with a NEWER declared version seen once (${SEEN1_NEWER[*]}); confirmed or dropped on the next tick"
    elif [ -n "$RO" ] && kata_holds_end "$(ro .target)"; then :
    elif [ -n "$RO" ]; then rollout_done "no node of the rollout is left to sync"; reconcile_taints "$(ro .target)"; fi
    return 0
  fi
  # ── the target: one rollout at a time; a newer declaration supersedes, an older one is a revert
  T="$(vnewest $(for c in "${cands[@]}"; do decl "$c" version; echo; done))"
  if [ -z "$RO" ] || [ "$(ro .stage)" = done ]; then rollout_start "$T"
  elif [ "$(ro .target)" != "$T" ]; then
    if volder "$T" "$(ro .target)"; then rollout_start "$T"; else rollout_supersede "$T"; fi
  fi
  for c in "${cands[@]}"; do
    if [ "$(decl "$c" version)" != "$T" ]; then
      set_node "$c" pending "$(keyof "$c")" "waits for the $T rollout to finish (one rollout at a time)"
    elif [ -n "$(ro_node "$c" target)" ] && [ "$(ro_node "$c" target)" != "$T" ]; then
      set_node "$c" pending "$(keyof "$c")" "synced to $(ro_node "$c" target) earlier in this rollout — gets $T in the next one"
    else work+=("$c"); fi
  done
  for n in "${BEHIND[@]}"; do [ "$(decl "$n" version)" = "$T" ] && behind_t+=("$n"); done
  if [ ${#work[@]} -eq 0 ]; then
    if seen1_newer "$T"; then log "rollout: $T has no confirmed node to sync, ${#SEEN1_NEWER[@]} with a NEWER declared version seen once (${SEEN1_NEWER[*]}) — not judged done this tick"; return 0; fi
    if kata_holds_end "$T"; then return 0; fi
    rollout_done "every node of $T is synced or parked"; reconcile_taints "$T"; return 0
  fi

  # ── the halt: MgmtRolloutDifferential, the workload-health hold (FU-278), the kata probe (G18) — none on a
  # revert (the differential is why it exists; the revert is the fix)
  if [ "$(ro .kind)" != revert ]; then
    frc=0; f="$(differential)" || frc=$?; why=""
    if [ "$frc" != 0 ] || ! [[ "$f" =~ ^[0-9]+$ ]]; then why=unreadable
    elif [ "$f" -gt 0 ]; then why=differential; fi
    if [ -z "$why" ]; then wh_gate; why="$WH_WHY"; fi
    if [ -z "$why" ]; then kata_gate; why="$KP_WHY"; fi
    if [ -n "$why" ]; then
      halt_rollout "$T" "$why"
      for c in "${work[@]}"; do set_node "$c" pending "$(keyof "$c")" "rollout $T halted ($why) — $(halt_release "$why")"; done
      return 0
    fi
    if [ "$(ro .stage)" = halted ]; then
      log "rollout: $T RESUMED — MgmtRolloutDifferential clear, no workload held, no kata probe failing; back to $(ro .halted_from)"
      set_stage "$(ro .halted_from)"; ro_set '.halt_reason = ""'
    fi
  fi
  reconcile_taints "$T" "${behind_t[@]}"

  if ! load_rank; then
    for c in "${work[@]}"; do set_node "$c" pending "$(keyof "$c")" "the fleet ranking is unreadable (node-maintenance.sh order) — refusing (an unreadable gate is a no)"; done
    log "rollout: cannot rank the fleet — no sync this tick"; return 0
  fi

  # ── stage 1: canaries — synced one per tick, then evidence for every one, or the timeout
  if [ "$(ro .stage)" = canary ]; then
    [ "$(ro .canaries_picked)" = true ] || pick_canaries "$T" "${work[@]}"
    for c in $(rank_sort $(ro '.canaries[]')); do in_list "$c" "${work[@]}" && pend+=("$c"); done
    if [ ${#pend[@]} -gt 0 ]; then
      PICK="${pend[0]}"
      for c in "${work[@]}"; do [ "$c" = "$PICK" ] || set_node "$c" pending "$(keyof "$c")" "canary stage of $T: queued behind the canary $PICK"; done
      return 0
    fi
    ws="$(ro .canary_wait_started)"
    if [ "$ws" = 0 ]; then
      ws="$(ro '. as $r | [.canaries[] | $r.nodes[.].synced_at // empty] | max // empty')"; [ -n "$ws" ] || ws="$(now)"
      ro_set --argjson w "$ws" '.canary_wait_started = $w'
      log "rollout: every canary of $T synced — waiting for evidence (timeout ${CANARY_TIMEOUT}s)"
    fi
    for c in $(ro '.canaries[]'); do
      [ "$(ro --arg c "$c" '.evidence[$c] // ""')" = "" ] || continue
      since="$(ro_node "$c" synced_at)"; [ -n "$since" ] || since="$(ro .started_at)"
      if evidence "$c" "$since"; then
        ro_set --arg c "$c" --argjson t "$(now)" '.evidence[$c] = $t'; log "rollout: canary $c EXERCISED on $T"
      else waiting+=("$c"); fi
    done
    if [ ${#waiting[@]} -eq 0 ]; then
      log "rollout: canary stage of $T passed — every canary exercised"; set_stage fleet
    elif [ $(( $(now) - ws )) -ge "$CANARY_TIMEOUT" ]; then
      log "rollout: canary evidence TIMED OUT after ${CANARY_TIMEOUT}s (no evidence: ${waiting[*]}) — advancing anyway (default forward; MgmtRolloutCanaryTimedOut)"
      ro_set '.canary_timed_out = true'; set_stage fleet
    else
      for c in "${work[@]}"; do set_node "$c" pending "$(keyof "$c")" "canary stage of $T: waiting for evidence on ${waiting[*]} ($(( ws + CANARY_TIMEOUT - $(now) ))s to the timeout)"; done
      return 0
    fi
  fi

  # ── stage 2: the fleet — ranked, workers first, control planes last and one at a time
  if [ "$(ro .kind)" = revert ]; then
    for c in $(rank_sort "${work[@]}"); do in_list "$c" $(ro '.prior[]') && ordered+=("$c"); done
    for c in $(rank_sort "${work[@]}"); do in_list "$c" $(ro '.prior[]') || ordered+=("$c"); done
  else
    mapfile -t ordered < <(rank_sort "${work[@]}")
  fi
  for c in "${ordered[@]}"; do if [ "$(decl "$c" role)" = controlplane ]; then cps+=("$c"); else workers+=("$c"); fi; done
  PICK="${workers[0]:-${cps[0]}}"
  for c in "${ordered[@]}"; do
    [ "$c" = "$PICK" ] && continue
    if [ "$(decl "$c" role)" = controlplane ] && [ ${#workers[@]} -gt 0 ]; then
      set_node "$c" pending "$(keyof "$c")" "control planes go last — ${#workers[@]} worker(s) of $T first"
    else set_node "$c" pending "$(keyof "$c")" "queued behind $PICK (WIP 1)"; fi
  done
}

# ── 6. WIP 1: at most one sync per tick, the rest queue ─────────────────────────────────────────
if [ "$rollout_on" = true ]; then
  rollout_plan
  if [ -z "$PICK" ]; then save; emit stamp; log "tick done — nothing to sync"; exit 0; fi
  n="$PICK"; key="$(keyof "$n")"
else
  if [ ${#cands[@]} -eq 0 ]; then save; emit stamp; log "tick done — nothing to sync"; exit 0; fi
  n="${cands[0]}"; key="$(keyof "$n")"
  for q in "${cands[@]:1}"; do set_node "$q" pending "$(keyof "$q")" "queued behind $n (WIP 1)"; done
fi

# Every live declared window is someone else's: the check runs before the verb opens ours. A
# seat's window on the target blocks too (hands-on work there must not get a sync on top) —
# unless the seat opened it with --admit-reconciler, which is the attended-sync case.
if [ -n "${RECONCILE_WINDOWS_JSON:-}" ]; then wj="$(cat "$RECONCILE_WINDOWS_JSON")"
else
  kc="${KUBECONFIG:-}"; [ -f "$kc" ] || kc=/var/lib/mgmt/kubeconfig
  if cm="$(cd "$REPO" && mgmt_x kubectl --kubeconfig "$kc" -n agent-coordinator get cm responder-window -o json 2>&1)"; then
    wj="$(jq -c --arg now "$(date -u +%Y-%m-%dT%H:%M:%SZ)" '[(.data // {}) | to_entries[] | (.value | fromjson?) // empty | select((.until // "") > $now)]' <<<"$cm")" || wj=""
  elif grep -q NotFound <<<"$cm"; then wj='[]'
  else wj=""; fi
fi
if [ -z "$wj" ]; then
  set_node "$n" pending "$key" "declared windows unreadable — refusing (an unreadable gate is a no)"
  save; emit stamp; log "$n: cannot read the declared-window record — not opening a window"; exit 0
fi
other="$(jq -r --arg n "$n" '[.[] | select((.node // "") != $n or (.admit_reconciler // false) != true) | "\(.id) (\(.by // "?"))"] | join(", ")' <<<"$wj")"
if [ -n "$other" ]; then
  set_node "$n" pending "$key" "another window is open: $other"
  save; emit stamp; log "$n: WIP 1 — a declared window is open ($other); retry next tick"; exit 0
fi

# FU-302 — the box's own verdict, right before the window opens. Not on a revert rollout.
if ! { [ "$rollout_on" = true ] && [ -n "$RO" ] && [ "$(ro .kind)" = revert ]; }; then
  vrc=0; vj="$(verdict)" || vrc=$?
  vwhy="$(jq -r '.reasons | join("; ")' <<<"$vj" 2>/dev/null)"
  case "$vrc" in
    0) ;;
    2) log "$n: box verdict degraded — proceeding (the verb's floors judge): $vwhy" ;;
    3) set_node "$n" pending "$key" "the box verdict reads the cluster DOWN — refusing: $vwhy"
       save; emit stamp; log "$n: box verdict DOWN — no sync this tick: $vwhy"; exit 0 ;;
    *) set_node "$n" pending "$key" "the box verdict could not run (rc $vrc) — refusing (an unreadable gate is a no)"
       save; emit stamp; log "$n: box verdict unreadable (rc $vrc) — no sync this tick"; exit 0 ;;
  esac
fi

# ── 7. the sync: the verb, once ─────────────────────────────────────────────────────────────────
# A control plane (reachable only with the rollout on) goes through controlplane-upgrade.sh, which
# wraps the same verb in etcd quorum + snapshot + the cilium gate and keeps its 2/4/5/1 contract.
if [ "$(decl "$n" role)" = controlplane ]; then verb=controlplane-upgrade.sh; else verb="node-maintenance.sh upgrade"; fi
set_node "$n" syncing "$key" "$verb"; save; emit stamp
log "$n: SYNC → $key — $verb (its own preflight, floors, drain, install, verify)"
rc=0
if [ "$verb" = controlplane-upgrade.sh ]; then
  if [ -n "${RECONCILE_CP_VERB:-}" ]; then $RECONCILE_CP_VERB "$n" || rc=$?
  else ( cd "$REPO" && bash scripts/controlplane-upgrade.sh "$n" ) || rc=$?; fi
elif [ -n "${RECONCILE_VERB:-}" ]; then $RECONCILE_VERB upgrade "$n" || rc=$?
else ( cd "$REPO" && bash scripts/node-maintenance.sh upgrade "$n" ) || rc=$?; fi
# The verb ran: the sighting that led to it is used up — a diff read after it is a first sighting.
[ "$rc" = 2 ] || drop "$n" seen
case "$rc" in
  0)
    # Completion is the DIFF, not the verb's word: re-read this node the same way the tick did.
    jq -c --arg n "$n" '{($n): .[$n]}' "$tf" >"$tf.auto"; : >"$df"
    attempt_record "$n" "$key" ok
    diff_ok=0; diff_nodes "$tf.auto" "$df" && diff_ok=1
    ax_load   # whatever the re-diff left, read or not: the park line below reads it, as it always did
    if [ "$diff_ok" != 1 ] || [ "$(axis "$n" reachable)" != ok ] || [ -z "$(axis "$n" version)" ] || [ -z "$(axis "$n" schematic)" ]; then
      # Unreadable is not a disagreement and not a success (header: unreadable) — re-read next tick.
      ST="$(jq -c --arg n "$n" --arg k "$key" --argjson t "$(now)" '.[$n] = ((.[$n] // {}) + {unconfirmed: {key: $k, at: $t}})' <<<"$ST")"
      set_node "$n" pending "$key" "verb exited 0; the completion read was unreadable (reachable=$(axis "$n" reachable) version=$(axis "$n" version) schematic=$(axis "$n" schematic)) — re-read next tick, never re-synced on this key"
      log "$n: the verb exited 0 but the completion read is UNREADABLE — neither synced nor parked yet; re-read next tick"
    elif [ "$(axis "$n" version)" = ok ] && [ "$(axis "$n" schematic)" = ok ]; then
      set_node "$n" idle "$key" "synced $(date -u +%FT%TZ)"; log "$n: SYNCED — diff zero at $key"
      if [ "$rollout_on" = true ] && [ -n "$RO" ]; then
        # The rollout's record of this node, and its pressure lifted now rather than next tick.
        ro_set --arg n "$n" --arg t "$(decl "$n" version)" --argjson s "$(now)" '.nodes[$n] = {target:$t, synced_at:$s}'
        kube taint node "$n" "$TAINT_KEY-" >/dev/null 2>&1 && log "pressure: $n — $TAINT_KEY removed (synced)"
      fi
    else
      set_node "$n" parked "$key" "verb exited 0 but the diff is not zero (version=$(axis "$n" version) schematic=$(axis "$n" schematic))" diff-disagrees
      log "$n: PARKED — the verb said done, the diff disagrees"
    fi ;;
  4)
    attempt_record "$n" "$key" impossible
    set_node "$n" parked "$key" "the declared version path is impossible (verb exit 4: a cross-minor downgrade or a skipped minor) — across a minor Talos rolls back only via talosctl rollback (while the fallback entry exists, i.e. shortly after the upgrade reboot) or a reinstall; fix the declaration or roll back by hand" impossible
    log "$n: PARKED — the declared path is impossible (exit 4); retrying cannot fix it" ;;
  5)
    set_node "$n" parked "$key" "the sync would change the node's schematic (extensions added/removed) and the verb refuses that without a human's flag (exit 5, nothing touched) — attended: ALLOW_SCHEMATIC_CHANGE=1 node-maintenance.sh upgrade $n inside a window (KEEP_SCHEMATIC=1 keeps the live one); clears on diff zero" needs-human
    log "$n: PARKED — the schematic change needs a human's flag (exit 5); retrying cannot pass it" ;;
  2)
    set_node "$n" pending "$key" "refused by a gate (verb exit 2, nothing touched) — retried next tick"
    log "$n: refused by a gate (exit 2) — nothing touched, retried next tick" ;;
  *)
    attempt_record "$n" "$key" failed
    set_node "$n" parked "$key" "verb exited $rc — the one attempt for this key is spent; read the journal. Clears on a new key, or once diff zero AND node-maintenance.sh verify passes" verb-failed
    log "$n: PARKED — verb exited $rc (journalctl -u mgmt-reconcile)"
    close_verb_window "$n" ;;
esac
# FU-278: the window has returned — read the workloads now, not only before the next window, so a
# hold is on record (and the pressure off) the moment a window left something broken behind it.
if [ "$rollout_on" = true ] && [ -n "$RO" ] && [ "$(ro .kind)" != revert ] && [ "$(ro .stage)" != done ] && [ "$(ro .stage)" != halted ]; then
  wh_gate
  if [ -n "$WH_WHY" ]; then halt_rollout "$(ro .target)" "$WH_WHY"
  else   # G18: the same moment, and only here can a kata node have just reached the target
    save; emit   # the probe can take minutes: a kill during it must not lose the sync just done
    kata_gate; [ -z "$KP_WHY" ] || halt_rollout "$(ro .target)" "$KP_WHY"
  fi
fi
save; emit stamp; log "tick done"
exit 0
