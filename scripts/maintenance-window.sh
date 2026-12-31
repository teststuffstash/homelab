#!/usr/bin/env bash
# maintenance-window — the mechanical half of the /maintenance-window skill.
#
#   bash scripts/maintenance-window.sh open  --reason "<what you are doing>" [--alerts A,B,C] [--hours N] [--node <n> [--admit-reconciler]] [--admit-apply] [--expect A,B] [--no-ci] [--scope-ip <ip> [--scope-vm <n>] [--scope-prefix <P>]]
#   bash scripts/maintenance-window.sh check [--id <window-id>]       # also RENEWS the window's lease; new-alert diff drops Watchdog/InfoInhibitor + the window's claims
#   bash scripts/maintenance-window.sh watch [--id <window-id>] [--replace] [--tick <s>] [--ticks <n>]   # the background alert watch: one per window, prints each NEW name once, renews the lease every tick
#   bash scripts/maintenance-window.sh renew [--id <window-id>]       # the lease alone — `watch` calls it every tick
#   bash scripts/maintenance-window.sh claim [--id <window-id>] --alert <name> (--match 'k=v,k=~re' | --fp <fp>)   # also records the name for check/close
#   bash scripts/maintenance-window.sh close [--id <window-id>] [--force]   # mutex released now, triage tail ${MAINT_TAIL_MIN:-20}m
#   bash scripts/maintenance-window.sh list              # the windows this tool has open (its state slots)
#   bash scripts/maintenance-window.sh cilium-check      # probe 3 alone, no baseline needed
#   bash scripts/maintenance-window.sh snapshot          # probes 1–4 as JSON on stdout; exit 1 if any read failed
#   bash scripts/maintenance-window.sh compare <file> [--node <n>[,<n>…]] [--expect A,B]   # probes 1–4 now vs a `snapshot` file; exit 2 on regression
#
# ONE STATE SLOT PER WINDOW: `open` keeps its baseline under $STATE_DIR/<window-id>/, keyed by the
# seat-window id it prints. `check`/`close` take `--id`; without it they use the ONE open slot and
# REFUSE (listing them) when there are several — never a guess. The first cut kept a single
# per-user slot, so on 2026-09-22 a seat and its subagent with windows open at once clobbered each
# other: the second `open` overwrote the first's baseline and window id, and the first `close`
# would have closed the subagent's window (GAPS maintenance-window-G1). A slot lives until its
# `close` succeeds, so a stale one from a dead session makes the no-`--id` form refuse: `list`,
# then `close --id <it> --force`.
#
# THE WINDOW IS A LEASE (operator ruling 2026-10-09, FU-230 — agents/seat-window.sh §OWNERSHIP BY
# SILENCE). `open` without `--hours` declares for MAINT_LEASE_MIN (30) and the seat keeps it alive:
# `check` and `renew` push `until` (and every claim's silence) to now+lease, so a dead session's
# window lapses within one lease instead of a fixed term that can end mid-window — window 2 of
# 2026-10-08 declared `--hours 2`, lapsed ~20:59Z while the work ran to 05:21Z, and the 04:57Z
# KubePodNotReady burst drew ~8 sessions. An unattended caller (runner-maintenance.sh,
# helm-release-evidence.sh) has no watch to renew, so it passes `--hours` and keeps a fixed term.
# `claim` turns a new `now` alert into the window's own (an Alertmanager silence on its labels,
# under the lease) — the outcome the responder's grace waits for. `close` TAILS instead of deleting.
#
# THE WATCH IS A VERB (GAPS maintenance-window-G2, 2026-10-26). Seven hand-typed copies of the alert
# watch between 2026-09-21 and 10-23 each had their own defect — zsh word-split, no dedupe, a dead
# probe, seeded from the terminal instead of the baseline, two copies at once. `watch` is the one
# copy: ONE process per window (a pidfile in the slot; a second refuses, `--replace` stops the old
# one), seeded from the slot's baseline.json, reading the SAME alert source `check` reads, printing
# each NEW name ONCE (a seen-set), saying `WATCH BLIND <n> empty reads` after MAINT_WATCH_BLIND
# consecutive failed/empty reads instead of staying silent (and WHICH half broke — the probe or the
# parser), renewing the lease every tick, and exiting when the slot is gone (`close`).
#
# EXPECTED ALERTS do not block (GAPS maintenance-window-G4/G5, 2026-10-26). Three bins beside CLAIMED:
#   declared         `open --expect A,B` (or `compare <file> --expect A,B`) — names the seat KNOWS the act produces (the detector it
#                    is firing on purpose). Recorded in the slot, NOT an Alertmanager silence: the
#                    responder still sees the alert; only this tool's gate stops blocking on it.
#   node consequence a window opened `--node <n>`, or `compare <file> --node <n>[,<n>…]` (the
#                    unattended caller names every node its act configures): an alert whose NAME is
#                    in CONSEQUENCE_ALERTS and whose EVERY firing instance is pinned to one of the
#                    named nodes (`node` label, `instance` = a node's InternalIP — NodeRebooted
#                    carries only that —, a pod of a node's DaemonSets, the `fstrim-guard-<n>`
#                    CronJob, or — ControlPlaneComponentRestarted, which carries no node label — a
#                    kube-system pod named `<component>-<n>`, the static-pod name shape). One
#                    instance on any other node and the name is NEW: the planned act's own fallout
#                    is expected, another node's is not. Six windows closed `--force` on exactly
#                    this before.
#   outside          a rule labelled `scope: vendor` reads a vendor's own status page, not this
#                    cluster (GithubVendorOutage, AnthropicVendorDegraded): no act here can raise
#                    it, so a name whose EVERY firing instance carries the label prints and passes
#                    in check, close, watch and compare alike. The responder and Alertmanager are
#                    untouched — the label is read by this diff only.
#
# `snapshot` + `compare` are the UNATTENDED form — no window, no CI probe (the caller has no gh):
# the management box's apply loop brackets a Talos config apply with them (mgmt/scripts/mgmt-apply.sh,
# docs/management-box.md §MB3 "Talos config applies"). Same probes, same verdicts, one home.
#
# WHY. `agents/seat-window.sh` declares a window to the responder and `node-maintenance.sh`
# opens the Alertmanager silences — both only ever wired for NODE maintenance. Everything else
# the seat does to live infrastructure (a tofu apply, a talosctl patch, a rollout restart, an
# upgrade) had neither, and no before/after comparison at all. On 2026-09-20 a control-plane
# config apply took the cluster's control plane down and the SEAT did not notice: the operator
# did, from Alertmanager, while the session reported success. Nodes stayed `Ready` throughout.
#
# So this does the one thing a human cannot do reliably by eye: it SNAPSHOTS the cluster's
# health signals before the change and DIFFS them afterwards. `check` is the gate — run it
# during and after, and treat any new firing alert as a stop signal, not a footnote.
#
# The checks are the paid lessons of that day, in order of what actually broke:
#   1. firing alert names  — new names since baseline
#   2. sum(up)             — scrape targets lost (48 -> 0 went unnoticed for ~30 min)
#   3. cilium k8s backend  — EVERY apiserver restart drops the 10.96.0.1:443 backend on every
#                            node and Cilium does NOT re-sync it; pods then get "connection
#                            refused" to the API while nodes still read Ready. Seen twice.
#                            Also callable alone (`cilium-check`) and shared with
#                            scripts/controlplane-upgrade.sh, which restarts an apiserver by
#                            construction — see docs/spikes/cilium-apiserver-restart-backend-loss.md.
#   4. non-Running pods    — controllers crashlooping on a broken API path
#   5. stranded CI         — ARC listeners restart during cluster work and do not re-claim jobs
#                            queued during the gap; they sit in `queued` forever (CiDispatchStalled)
set -euo pipefail

ROOT="${DEVBOX_PROJECT_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
LEASE_MIN="${MAINT_LEASE_MIN:-30}"   # the declared window's lease (header §THE WINDOW IS A LEASE)
TAIL_MIN="${MAINT_TAIL_MIN:-20}"     # close's triage-only tail ≈ the longest `for:` of a window's `now` alerts
STATE_DIR="${MAINT_STATE_DIR:-$HOME/.claude/maintenance-window}"
# Per-window slot: $STATE_DIR/<key>/{baseline.json,window-id,meta.json,claimed,watch.pid}. <key> IS the seat-window
# id for every slot `open` writes; `window-id` inside is the id close hands to seat-window.sh (it
# can be empty only for a migrated pre-slot state whose open never recorded one). BASE/WID are set
# by use_slot() once the verb has resolved which window it is acting on.
BASE=""
WID=""
SLOT=""
PROM="${PROM_URL:-http://192.168.40.13:9090}"
export KUBECONFIG="${KUBECONFIG:-$ROOT/tofu/kubeconfig}"
export TALOSCONFIG="${TALOSCONFIG:-$ROOT/tofu/talosconfig}"
# ON THE MANAGEMENT BOX the client configs live in /var/lib/mgmt/, not in the checkout, and
# `devbox run` exports devbox.json's KUBECONFIG/TALOSCONFIG=$PWD/tofu/* regardless — a path that
# does not exist there. kubectl then fell back to localhost:8080 and every box-side run of the
# upgrade verbs failed (found 2026-09-21; the only box run before was the LAB=1 rehearsal, which
# passed explicit paths). So a configured path that does not exist yields to the box's copy.
# Same three lines in node-maintenance.sh, controlplane-upgrade.sh, maintenance-window.sh.
[ -f "$KUBECONFIG" ] || { [ -f /var/lib/mgmt/kubeconfig ] && export KUBECONFIG=/var/lib/mgmt/kubeconfig; }
[ -f "$TALOSCONFIG" ] || { [ -f /var/lib/mgmt/talosconfig ] && TALOSCONFIG=/var/lib/mgmt/talosconfig; }
export TALOSCONFIG

# FAIL LOUDLY on a missing kubeconfig. Caught building this script: run from a git worktree, ROOT
# had no tofu/kubeconfig (gitignored, so a fresh worktree lacks it), kubectl fell through to
# localhost:8080, and `open` recorded a cheerful baseline of nodes=0, cilium_backends=0/0 —
# a check that passes because it measured NOTHING. That is precisely the failure class this
# script exists to prevent, so it refuses instead of guessing.
[ -r "$KUBECONFIG" ] || {
  echo "maintenance-window: no readable kubeconfig at $KUBECONFIG" >&2
  echo "  set KUBECONFIG=/path/to/tofu/kubeconfig (a worktree does not have one — use the main checkout)" >&2
  exit 1
}
# The repos whose CI can be stranded by cluster work. Override for a wider sweep.
MAINT_REPOS="${MAINT_REPOS:-homelab oracle-fleet oracle-iac sleep-tracking snore-recorder sleep-iac}"

# The classes a maintenance window structurally produces. Same default as node-maintenance.sh's
# DECLARED_ALERTS plus the control-plane names the 2026-09-20 apply produced.
DEFAULT_ALERTS="KubeAPIDown,KubeletInstanceUnreachable,KubeNodeNotReady,KubeNodeUnreachable,KubePodNotReady,KubeSchedulerInstanceUnreachable,KubeControllerManagerInstanceUnreachable,KubeAggregatedAPIDown,KubeDeploymentReplicasMismatch,KubeDaemonSetRolloutStuck,KubeDaemonSetMisScheduled,CiliumUnreachableNodes,CiliumAgentScrapeDown,TargetDown"

# Names the new-alert diff NEVER counts (GAPS maintenance-window-G4, promoted 2026-10-26): the two
# stock kube-prometheus-stack meta-alerts. `Watchdog` always fires; `InfoInhibitor` flaps with any
# `info` alert that lacks a warning sibling — it landed between `open` and `check` in window after
# window and `close` refused on it as NEW. The Alertmanager route drops both; so does this diff.
META_ALERTS='["Watchdog","InfoInhibitor"]'
# Alert NAMES the seat `claim`ed under the window being checked (GAPS maintenance-window-G5, promoted
# 2026-10-26): `claim` records each under $STATE_DIR/<id>/claimed, cmd_check loads them here, and the
# diff prints them as the window's own instead of blocking `close` on them — a claim is the seat
# saying "this one is mine", and refusing to close on it only bought a 30-min wait or a `--force`.
# Empty for the unattended `compare` (no window, no claims).
CLAIMED='[]'
# The two EXPECTED bins (header §EXPECTED ALERTS), loaded from the slot's meta.json by load_slot_meta;
# empty for a bare `compare`, so the unattended gate stays strict unless its caller names the nodes it
# configured (`compare --node`). CONSEQUENCE_ALERTS is the closed class an act on a node structurally
# fires: the reboot (NodeRebooted on its instance), the pods the power-off kills (PodSigkilled on its
# DaemonSet pods), the node itself (KubeNodeNotReady), the mesh losing it (CiliumUnreachableNodes),
# its own fstrim CronJob missing a run, and a control plane's static pods restarting with its kubelet
# (ControlPlaneComponentRestarted). WIN_NODE is the node — or, from `compare --node`, a comma list.
EXPECTED='[]'
WIN_NODE=""
# The label that marks a rule as about a VENDOR, not this cluster (header §EXPECTED ALERTS, `outside`).
VENDOR_LABEL_KEY="scope"; VENDOR_LABEL_VALUE="vendor"
# SCOPE (`--scope-ip <ip> [--scope-vm <name>] [--scope-prefix <P>]`, on `open` and `compare`): an act on
# ONE machine outside the cluster (a ci-runner VM) can only raise alerts about that machine, so a new
# name counts only if one of its firing instances is in scope — `instance` host == ip, a `vm`, `name`
# (the pve guest alerts: PveVmIoError, PveGuestSwapped) or `host` label == the vm name, or the alert
# name starts with the prefix. Out-of-scope names print and pass; the responder still sees them.
# The hard-failed-pod check is scoped the same way: such a machine runs no pod, so under a scope a
# failed pod counts only if it runs on it (its node is the vm, or its hostIP is the ip) — any other
# pod failing elsewhere prints OUT OF SCOPE and passes (2026-12-30: an agent pod's Error failed the
# ci-runner-01 recreate and held the management box).
# Empty (the default) = every new name counts, as before. Never set without an ip (fail closed).
SCOPE='{}'

CONSEQUENCE_ALERTS="${MAINT_CONSEQUENCE_ALERTS:-NodeRebooted,PodSigkilled,KubeNodeNotReady,CiliumUnreachableNodes,CronJobNotSucceeding,ControlPlaneComponentRestarted}"
WATCH_TICK="${MAINT_WATCH_TICK:-45}"    # s between watch reads
WATCH_BLIND="${MAINT_WATCH_BLIND:-3}"   # consecutive failed/empty reads before the watch says BLIND
# Hard bound (s) on one `kubectl exec` into a cilium agent. An agent on a node whose kubelet
# accepts the connection but never answers (memory thrash, #3107) holds the exec open forever;
# `--request-timeout` does not bound a streaming exec, so the bound is `timeout`. A timed-out exec
# is an exec that did not answer — `unknown`, the existing three-way split's "could not tell".
EXEC_TO="${MAINT_EXEC_TIMEOUT:-20}"

# EVERY read distinguishes "queried and found nothing" from "the query failed" — and returns
# non-zero for the latter. Caught in review (#1804): the first cut piped `curl … 2>/dev/null` into
# jq, and on a failed curl jq iterates an empty stream, exits 0 and prints nothing. That empty
# result flowed through as "no new firing alerts" — `ok`. Same for a transient `kubectl get pods`
# failure. So a network hiccup to Prometheus mid-maintenance, exactly when this runs, silently
# downgraded a check to a false pass and `close` (which gates purely on check's exit) would let
# the window close on a signal nobody ever read. That is this script's own stated failure class —
# "a check that passes because it measured NOTHING" — so all three reads now fail loudly instead.

# Prometheus JSON, validated for shape. Non-zero if the read failed or the answer is not an
# `{"status":"success"}` envelope — an HTML error page or a truncated body must never parse as data.
prom_get() {
  local out
  out="$(curl -sS --max-time 20 "$@" 2>/dev/null)" || return 1
  [ -n "$out" ] || return 1
  jq -e '.status == "success"' >/dev/null 2>&1 <<<"$out" || return 1
  printf '%s' "$out"
}
# Every firing alert WITH its labels — `[{alertname, labels}]`. The labels are what the node-
# consequence bin reads (header §EXPECTED ALERTS); `firing` keeps the unique-name view every other
# reader (mgmt-verdict.sh sources this file) always had.
firing_alerts() {
  local out; out="$(prom_get "$PROM/api/v1/alerts")" || return 1
  jq -e 'has("data") and (.data|has("alerts"))' >/dev/null 2>&1 <<<"$out" || return 1
  jq -c '[.data.alerts[]|select(.state=="firing")|{alertname:.labels.alertname, labels:.labels}]' <<<"$out"
}
firing() {
  local f; f="$(firing_alerts)" || return 1
  jq -c '[.[].alertname]|unique' <<<"$f"
}
targets_up() {
  local out; out="$(prom_get --data-urlencode 'query=sum(up)' "$PROM/api/v1/query")" || return 1
  # An empty result vector is a real answer (nothing is up) and stays 0; a failed read returned above.
  jq -r '.data.result[0].value[1] // "0"' <<<"$out"
}

# Only HARD-failed pods. Deliberately not "everything that is not Running": a cluster with an
# agent loop in it always has pods in ContainerCreating/Init/Pending, and a gate that cries wolf
# on normal churn is a gate people stop reading. The states below do not clear on their own.
POD_BAD_STATES='CrashLoopBackOff|ImagePullBackOff|ErrImagePull|CreateContainerError|InvalidImageName|^Error$|Init:Error|Init:CrashLoopBackOff'
pods_bad_list() {
  local out
  out="$(kubectl get pods -A --no-headers 2>/dev/null)" || return 1
  # A cluster with zero pods is not a thing; an empty body here means the read, not the cluster.
  [ -n "$out" ] || return 1
  awk -v re="$POD_BAD_STATES" '$4 ~ re {print $1"/"$2" ("$4")"}' <<<"$out"
}
# pods_bad_scoped → every hard-failed pod (pods_bad_list's line), each prefixed `IN ` when it runs on the SCOPE
# machine (its node is the vm, or its hostIP the ip) and `OUT ` otherwise — one read of each list; rc 1 = a read
# failed or answered empty (a cluster with failed pods always has pods: an empty answer is the read, not the cluster).
pods_bad_scoped() {
  local bad where vm ip
  bad="$(pods_bad_list)" || return 1
  [ -n "$bad" ] || return 0
  where="$(kubectl get pods -A --no-headers -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name,NODE:.spec.nodeName,HOST:.status.hostIP 2>/dev/null)" || return 1
  [ -n "$where" ] || return 1
  vm="$(jq -r '.vm // ""' <<<"$SCOPE")"; ip="$(jq -r '.ip // ""' <<<"$SCOPE")"
  awk -v vm="$vm" -v ip="$ip" 'NR==FNR { if (($3 != "" && $3 == vm) || ($4 != "" && $4 == ip)) on[$1"/"$2]=1; next }
       NF { print (on[$1] ? "IN " : "OUT ") $0 }' <(printf '%s\n' "$where") <(printf '%s\n' "$bad")
}
node_count() {
  local out
  out="$(kubectl get nodes --no-headers 2>/dev/null)" || { echo 0; return 0; }
  # awk, not `grep -c`: grep EXITS 1 on a zero count, which under `set -e` aborted the whole
  # snapshot mid-way and left a truncated baseline behind (caught by the self-test).
  printf '%s\n' "$out" | awk 'NF{n++} END{print n+0}'
}

# How many cilium agents still hold a backend for the in-cluster apiserver Service.
# Prints "<have> <missing> <unknown>". The three-way split is deliberate: a `kubectl exec` into a
# cilium agent fails intermittently, and counting a flaky exec as "backend missing" produced a
# false ⚠ the first time this ran. An unreliable gate is a gate that gets ignored, so "could not
# tell" is reported as itself and never as a failure. Each agent gets two attempts.
# But "could not tell" about the WHOLE fleet is not a caveat, it is an unread check — cmd_check
# blocks on have=0 with unknown>0, and cmd_open refuses to bank such a baseline (#1804 round 5).
# Non-zero if the AGENT LIST itself could not be read — distinct from an individual exec failing,
# which is what `unknown` covers. Missed on the first pass (review, #1804): a failing
# `kubectl get pod -l k8s-app=cilium` made the loop iterate zero times, returned "0 0 0", and
# cmd_check printed `ok  cilium apiserver backend: have=0 missing=0 unknown=0` — a false pass on
# the one check this whole tool exists for, and likeliest during exactly the apiserver
# instability that makes the list call flaky in the first place.
cilium_backends() {
  local have=0 missing=0 unknown=0 p out ok pods
  pods="$(kubectl -n kube-system get pod -l k8s-app=cilium -o name 2>/dev/null)" || return 1
  # A cluster running Cilium always has agents; an empty list means the read, not the fleet.
  [ -n "$pods" ] || return 1
  for p in $pods; do
    ok=0; out=""
    for _ in 1 2; do
      if out="$(timeout -k 5 "$EXEC_TO" kubectl -n kube-system exec -i "$p" -c cilium-agent -- cilium-dbg service list 2>/dev/null)" \
         && [ -n "$out" ]; then ok=1; break; fi
      sleep 1
    done
    if [ "$ok" -ne 1 ]; then unknown=$((unknown+1)); continue; fi
    if awk '$2=="10.96.0.1:443/TCP"' <<<"$out" | grep -q '=>'; then have=$((have+1)); else missing=$((missing+1)); fi
  done
  echo "$have $missing $unknown"
}

# The VERDICT on one cilium_backends reading — ONE home, two callers: `check` below and the
# post-rejoin gate in scripts/controlplane-upgrade.sh, which reads the exit code to decide
# whether a `rollout restart ds/cilium` is warranted. Copying this three-way logic into the CP
# verb is precisely what the spike's mitigation §2 says not to do: "a flaky kubectl exec must
# never read as a missing backend" has to mean the same thing in both places, forever.
#
# The exit codes ARE the contract, and 2 vs 3 is the whole point:
#   0  every responsive agent holds the backend for 10.96.0.1:443
#   2  at least one agent is genuinely MISSING it — the known, remediable signature
#   3  the reading says nothing (agent list unreadable, or every exec failed twice) — NOT
#      remediable: rolling the DaemonSet on a reading nobody could take is acting blind, and
#      the likeliest cause of an unreadable fleet is apiserver trouble a restart will not fix.
cilium_verdict() { # <ok:true|false> <have> <missing> <unknown>
  local ok="$1" have="$2" missing="$3" unknown="$4"
  if [ "$ok" != true ]; then
    echo "  ⚠ cilium UNREADABLE — could not list the cilium agents; the backend check did NOT run"
    return 3
  fi
  if [ "$missing" -gt 0 ]; then
    echo "  ⚠ cilium: $missing agent(s) have NO backend for 10.96.0.1:443 (have=$have unknown=$unknown)"
    echo "       → pods get 'connection refused' to the API. Fix: kubectl -n kube-system rollout restart ds/cilium"
    return 2
  fi
  if [ "$have" -eq 0 ] && [ "$unknown" -gt 0 ]; then
    # unknown == the WHOLE fleet (missing is 0 here, so have+unknown is every agent): every exec
    # failed, so this check answered nothing about a single node and must not read as `ok`. The
    # footnote below is the right response only while SOME agent answered — then missing=0 is a
    # real reading of the responsive ones. Review, #1804 round 5.
    echo "  ⚠ cilium UNREADABLE — every agent's exec failed twice ($unknown agent(s)); the backend check did NOT run"
    echo "       → re-run the check. If it keeps failing, the apiserver path itself is likely the problem."
    return 3
  fi
  echo "  ok  cilium apiserver backend: have=$have missing=0 unknown=$unknown"
  [ "$unknown" -gt 0 ] && echo "       (unknown = exec did not answer twice; re-run rather than acting on it)"
  return 0
}

# Runs stuck in `queued` for longer than the grace period — the ARC-stranded class.
# Prints stranded runs as plain lines and any repo whose read FAILED as `UNREADABLE:<repo>`.
# The second half was missing (review, #1804): `gh … || true` plus `[ -n "$out" ] || continue`
# swallowed an auth failure, a rate limit or a network blip as "nothing stranded" — and a GitHub
# token problem during an incident is precisely when that lie costs something.
stranded_ci() {
  local grace="${1:-600}" now r out
  now="$(date -u +%s)"
  for r in $MAINT_REPOS; do
    if ! out="$(gh run list --repo "teststuffstash/$r" --limit 30 \
            --json status,createdAt,databaseId,name,headBranch \
            -q '.[]|select(.status=="queued")|"\(.createdAt) \(.databaseId) \(.name) [\(.headBranch)]"' 2>/dev/null)"; then
      echo "UNREADABLE:$r"; continue
    fi
    [ -n "$out" ] || continue
    while read -r line; do
      [ -n "$line" ] || continue
      local ts age
      ts="$(date -u -d "${line%% *}" +%s 2>/dev/null)" || continue
      age=$(( now - ts ))
      [ "$age" -gt "$grace" ] && echo "  $r $line (queued ${age}s)"
    done <<EOF
$out
EOF
  done
  # UNCONDITIONAL. Without it the function's exit status is whatever the last
  # `[ "$age" -gt "$grace" ] && echo` left behind — so a LAST repo whose newest queued run is
  # younger than the grace period (an ordinary, healthy state) returned 1, and `ci_all="$(…)"`
  # is a bare assignment, so `set -e` killed cmd_check before the CI line ever printed: no ⚠, no
  # message, just a dead process. `close` survived the same input only by accident (it calls
  # cmd_check under `||`, which suspends -e). Review, #1804 round 3.
  return 0
}

snapshot() {
  # A zero node count means kubectl answered nothing useful — the apiserver is unreachable, which
  # is the WORST case this tool exists for, not a reason to say less about it. So it is a FLAG like
  # every other read, never a script-level `exit`: the first cut exited here, and because cmd_open
  # calls snapshot by redirection while cmd_check calls it in a command substitution, the identical
  # cluster state produced a full five-probe breakdown under `close` and a single bare stderr line
  # under `check` — no header, no ⚠ lines, nothing about the alerts/pods/CI reads that all still
  # worked. Same call-site accident as round 3's `stranded_ci`. Review, #1804 round 4.
  local n nodes_ok=true; n="$(node_count)"
  [ "${n:-0}" -gt 0 ] || nodes_ok=false
  local cil cilium_ok=true; cil="$(cilium_backends)" || { cil="0 0 0"; cilium_ok=false; }
  # Each read carries an *_ok flag. A false flag is never "0" or "clean" — cmd_check reports it
  # as unreadable and fails, because "we did not look" must not be indistinguishable from "fine".
  local alerts alerts_ok=true up up_ok=true pods pods_ok=true pods_out firing_j
  if firing_j="$(firing_alerts)"; then alerts="$(jq -c '[.[].alertname]|unique' <<<"$firing_j")"
  else firing_j='[]'; alerts='[]'; alerts_ok=false; fi
  up="$(targets_up)" || { up=0;        up_ok=false; }
  if pods_out="$(pods_bad_list)"; then
    pods="$(printf '%s\n' "$pods_out" | awk 'NF{n++} END{print n+0}')"
  else
    pods=0; pods_ok=false
  fi
  jq -n --argjson alerts "$alerts" --argjson alerts_ok "$alerts_ok" --argjson firing "$firing_j" \
        --arg up "$up" --argjson up_ok "$up_ok" \
        --arg pods "$pods" --argjson pods_ok "$pods_ok" \
        --arg have "${cil%% *}" --arg missing "$(cut -d' ' -f2 <<<"$cil")" \
        --arg unknown "${cil##* }" --arg nodes "$n" --argjson cilium_ok "$cilium_ok" \
        --argjson nodes_ok "$nodes_ok" \
        --arg at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        '{at:$at, alerts:$alerts, alerts_ok:$alerts_ok, firing:$firing, up:($up|tonumber), up_ok:$up_ok,
          pods_bad:($pods|tonumber), pods_ok:$pods_ok, cilium_ok:$cilium_ok,
          cilium_have:($have|tonumber), cilium_missing:($missing|tonumber),
          cilium_unknown:($unknown|tonumber), nodes:($nodes|tonumber), nodes_ok:$nodes_ok}'
}

# Is a snapshot file a baseline worth banking? Non-zero + the unread flags on stderr if not.
baseline_readable() { # <snapshot-file>
  jq -e '.alerts_ok and .up_ok and .pods_ok and .cilium_ok and .nodes_ok
         and (.cilium_have > 0 or .cilium_unknown == 0)' >/dev/null "$1" && return 0
  jq -r '"  UNREADABLE at baseline: alerts_ok=\(.alerts_ok) up_ok=\(.up_ok) pods_ok=\(.pods_ok) cilium_ok=\(.cilium_ok) nodes_ok=\(.nodes_ok) cilium[have=\(.cilium_have) unknown=\(.cilium_unknown)]"' "$1" >&2
  return 1
}

# scope_json <ip> <vm> <prefix> → the SCOPE object; rc 64 on a malformed value or a scope without an ip.
scope_json() {
  [ -z "$1$2$3" ] && { echo '{}'; return 0; }
  [ -n "$1" ] || { echo "--scope-vm/--scope-prefix need --scope-ip (a scope never widens by name alone)" >&2; return 64; }
  case "$1$2$3" in *[!A-Za-z0-9_.:-]*) echo "scope values are an ip, a host name and an alert-name prefix (got '$1' '$2' '$3')" >&2; return 64 ;; esac
  jq -cn --arg ip "$1" --arg vm "$2" --arg p "$3" '{ip:$ip, vm:$vm, prefix:$p}'
}

cmd_open() {
  local reason="" alerts="$DEFAULT_ALERTS" hours="" node="" admit="" admit_apply="" expect="" no_ci=false s_ip="" s_vm="" s_pre=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --admit-reconciler) admit=1; shift ;;
      --admit-apply) admit_apply=1; shift ;;   # the box's apply loop may apply inside it (FU-300)
      --reason) reason="$2"; shift 2 ;;
      --alerts) alerts="$2"; shift 2 ;;
      --hours)  hours="$2";  shift 2 ;;
      --node)   node="$2";   shift 2 ;;
      --expect) expect="${2:-}"; shift 2 ;;   # names check/close report EXPECTED (declared) — header §EXPECTED ALERTS
      --no-ci)  no_ci=true; shift ;;          # check/close skip the stranded-CI probe (needs gh; not every act's signal)
      --scope-ip) s_ip="${2:-}"; shift 2 ;;   # the new-alert diff counts only this machine's alerts (SCOPE above)
      --scope-vm) s_vm="${2:-}"; shift 2 ;;
      --scope-prefix) s_pre="${2:-}"; shift 2 ;;
      *) echo "unknown arg: $1" >&2; exit 64 ;;
    esac
  done
  [ -n "$reason" ] || { echo "open: --reason is required (it is what the responder reads)" >&2; exit 64; }
  # Alert names only: the list lands in a JSON array and is matched by equality, never a regex.
  case "$expect" in *[!A-Za-z0-9_,]*) echo "open: --expect takes alert NAMES, comma-separated (got '$expect')" >&2; exit 64 ;; esac
  local expect_j; expect_j="$(jq -cn --arg e "$expect" '$e|split(",")|map(select(length>0))|unique')"
  local scope_j; scope_j="$(scope_json "$s_ip" "$s_vm" "$s_pre")" || exit 64
  mkdir -p "$STATE_DIR"
  # The baseline is taken BEFORE the window exists (the window id is minted by seat-window.sh),
  # so it lands in a pending slot and is renamed to the id once the window is open.
  local pend; pend="$(mktemp -d "$STATE_DIR/.pending.XXXXXX")"
  BASE="$pend/baseline.json"
  echo "== baseline =="
  snapshot > "$BASE"
  jq -r '"  at=\(.at) targets_up=\(.up) alerts=\(.alerts|length) hard_failed_pods=\(.pods_bad) cilium[have=\(.cilium_have) missing=\(.cilium_missing) unknown=\(.cilium_unknown)] nodes=\(.nodes)"' "$BASE"
  # A baseline built from failed reads is worse than no baseline: every later check compares
  # favourably against it. Refuse rather than bank one.
  # `cilium_have == 0 and cilium_unknown > 0` is the same thing as an unread signal: no agent
  # answered, so the baseline knows nothing about the backend the whole tool is built around.
  baseline_readable "$BASE" || {
    echo "open: refusing to bank a baseline with unread signals — fix the read and re-run" >&2
    rm -rf "$pend"; exit 1
  }
  # No --hours = a LEASE the session renews (header); --hours = a fixed term for an unattended caller.
  local term=(--minutes "$LEASE_MIN") until_; until_="$(date -u -d "+${LEASE_MIN} minutes" +%Y-%m-%dT%H:%M:%SZ)"
  if [ -n "$hours" ]; then term=(--hours "$hours"); until_="$(date -u -d "+${hours} hours" +%Y-%m-%dT%H:%M:%SZ)"; fi
  local tnote="a ${LEASE_MIN}m lease renewed by check/renew"; [ -z "$hours" ] || tnote="a fixed ${hours}h term"
  local args=(open --reason "$reason" --alerts "$alerts" "${term[@]}"
              --note "opened by scripts/maintenance-window.sh; baseline in $STATE_DIR/<this id>/; $tnote")
  [ -n "$node" ] && args+=(--node "$node")
  [ -n "$admit" ] && args+=(--admit-reconciler)
  [ -n "$admit_apply" ] && args+=(--admit-apply)
  local out id
  out="$(bash "$ROOT/agents/seat-window.sh" "${args[@]}")" || { rm -rf "$pend"; exit 1; }
  printf '%s\n' "$out"
  id="$(printf '%s' "$out" | sed -n 's/^✓ window \([^ ]*\) open.*/\1/p' | sed -n 1p)"
  # No id means no slot key and nothing close could target: say so loudly rather than bank an
  # anonymous slot that every later no-`--id` call would have to guess about.
  if [ -z "$id" ] || [ -e "$STATE_DIR/$id" ]; then
    echo "open: could not record the window id (got '${id}') — the window MAY be open; baseline kept at $BASE" >&2
    echo "  'bash agents/seat-window.sh list' to find it" >&2
    exit 1
  fi
  printf '%s' "$id" > "$pend/window-id"
  jq -n --arg id "$id" --arg reason "$reason" --arg at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        --arg until "$until_" --argjson lease "$([ -n "$hours" ] && echo false || echo true)" \
        --arg node "$node" --argjson expect "$expect_j" --argjson no_ci "$no_ci" --argjson scope "$scope_j" \
        '{id:$id, reason:$reason, opened_at:$at, until:$until, lease:$lease, node:$node, expect:$expect, no_ci:$no_ci, scope:$scope}' > "$pend/meta.json"
  mv "$pend" "$STATE_DIR/$id"
  echo "  maintenance-window slot: $id — pass '--id $id' to check/renew/claim/close if any other session may have a window open"
  [ "$expect_j" = '[]' ] || echo "  expecting $(jq -r 'join(", ")' <<<"$expect_j") — check/close report them EXPECTED (declared), not blocking; NOT a silence, the responder still sees them"
  [ -z "$node" ] || echo "  node $node — its own consequences ($CONSEQUENCE_ALERTS, every instance pinned to $node) report EXPECTED (node consequence)"
  [ -n "$hours" ] || echo "  a ${LEASE_MIN}m LEASE: the background watch must call 'renew --id $id' ('watch --id $id' does, every tick; check renews too) or the declaration lapses"
}

# ---- slot resolution --------------------------------------------------------------------------
# A pre-slot state (baseline.json + window-id directly in $STATE_DIR, written by the single-slot
# version) becomes a slot of its own, so a window opened before the upgrade still closes cleanly.
migrate_legacy() {
  [ -f "$STATE_DIR/baseline.json" ] || return 0
  local id=""; [ -s "$STATE_DIR/window-id" ] && id="$(cat "$STATE_DIR/window-id")"
  local key="${id:-legacy}"
  [ -e "$STATE_DIR/$key" ] && return 0
  mkdir -p "$STATE_DIR/$key"
  mv "$STATE_DIR/baseline.json" "$STATE_DIR/$key/baseline.json"
  printf '%s' "$id" > "$STATE_DIR/$key/window-id"
  rm -f "$STATE_DIR/window-id"
}
slots() { # one key per line, oldest first
  [ -d "$STATE_DIR" ] || return 0
  local d
  for d in "$STATE_DIR"/*/; do
    [ -f "$d/baseline.json" ] || continue
    d="${d%/}"; printf '%s %s\n' "$(jq -r '.at // ""' "$d/baseline.json" 2>/dev/null)" "${d##*/}"
  done | sort | awk '{print $NF}'
}
slot_line() { # <key>
  local m="$STATE_DIR/$1/meta.json" now; now="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  if [ -f "$m" ]; then
    jq -r --arg now "$now" '"  \(.id)  opened \(.opened_at)  until \(.until)\(if .until < $now then " (EXPIRED — stale?)" else "" end)\n      reason: \(.reason)"' "$m"
  else
    printf '  %s  (pre-slot state, baseline at %s)\n' "$1" "$(jq -r .at "$STATE_DIR/$1/baseline.json")"
  fi
}
use_slot() { # <verb> [<id>] — sets BASE/WID, or exits naming why it will not choose
  local verb="$1" id="${2:-}"
  migrate_legacy
  if [ -n "$id" ]; then
    # A key is a seat-window id: never a path. `--id ..` must not resolve outside the state dir.
    case "$id" in .*|*/*|*[!A-Za-z0-9._-]*) echo "$verb: '$id' is not a window id" >&2; exit 64 ;; esac
    [ -f "$STATE_DIR/$id/baseline.json" ] || {
      echo "$verb: no maintenance-window slot for '$id'" >&2
      local k; for k in $(slots); do slot_line "$k" >&2; done
      exit 1
    }
  else
    local all n; all="$(slots)"; n="$(printf '%s' "$all" | awk 'NF{c++} END{print c+0}')"
    if [ "$n" -eq 0 ]; then echo "$verb: no baseline — run 'open' first" >&2; exit 1; fi
    if [ "$n" -gt 1 ]; then
      echo "$verb: REFUSING — $n maintenance windows are open from this user; name one with --id:" >&2
      local k; for k in $all; do slot_line "$k" >&2; done
      echo "  (a subagent's window is one of these; a stale one closes with '$verb --id <id> --force')" >&2
      exit 1
    fi
    id="$all"
  fi
  SLOT="$id"
  BASE="$STATE_DIR/$id/baseline.json"
  WID="$STATE_DIR/$id/window-id"
}

cmd_list() {
  migrate_legacy
  local all; all="$(slots)"
  [ -n "$all" ] || { echo "no maintenance window open from this tool"; return 0; }
  local k; for k in $all; do slot_line "$k"; done
}

# The node context for the node-consequence bin: each named node's InternalIP and DaemonSet pod
# names (WIN_NODE is one node or a comma list), read lazily — only when a consequence-class name is
# off baseline. Non-zero = a read failed for at least one node; the caller says so, and whatever that
# read would have pinned is NOT pinned (a failed IP read leaves that node's `instance` unmatched, a
# failed pod read its `pod`s); the `node` label and the name-shaped pins need no context and still
# pin. Fail-closed: what could not be read is never "expected".
NODE_IPS='[]'; NODE_DS_PODS='[]'
node_context() {
  local rc=0 pods n ip ds nodes
  NODE_IPS='[]'; NODE_DS_PODS='[]'
  IFS=, read -ra nodes <<<"$WIN_NODE"
  for n in "${nodes[@]}"; do
    [ -n "$n" ] || continue
    ip="$(kubectl get node "$n" -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}' 2>/dev/null)" || ip=""
    if [ -n "$ip" ]; then NODE_IPS="$(jq -c --arg ip "$ip" '. + [$ip]' <<<"$NODE_IPS")"; else rc=1; fi
    if pods="$(kubectl get pods -A --field-selector "spec.nodeName=$n" -o json 2>/dev/null)" \
       && ds="$(jq -c '[.items[]|select((.metadata.ownerReferences // [])|any(.kind=="DaemonSet"))|.metadata.name]' <<<"$pods" 2>/dev/null)"; then
      NODE_DS_PODS="$(jq -c --argjson d "$ds" '. + $d' <<<"$NODE_DS_PODS")"
    else rc=1; fi
  done
  return "$rc"
}

# THE ONE classifier for names firing in <now> and absent from <baseline>, minus the meta-alerts:
# `{claimed, declared, node, vendor, scoped_out, new, ctx_unread}` — the first five print and pass,
# `new` is the regression, `ctx_unread` says a node-context read failed (printed as ⚠ by both callers; it runs
# in a command substitution, so the flag travels in the JSON, not a global). Shared by `check`/
# `close` (baseline = the slot's) and `watch` (baseline = its seen-set), so the two can never
# disagree about which names block. The node bin needs every firing INSTANCE of the name pinned to
# one of WIN_NODE's nodes, the vendor bin every instance labelled as a vendor's (header §EXPECTED
# ALERTS); <now>.firing carries the labels.
classify_off_baseline() { # <baseline-json> <now-json>
  local cand cons unread=false
  cand="$(jq -c --argjson b "$1" --argjson meta "$META_ALERTS" \
          '[.alerts[]|select(. as $a | (($b.alerts + $meta)|index($a))|not)]' <<<"$2")"
  cons="$(jq -cn --arg c "$CONSEQUENCE_ALERTS" '$c|split(",")|map(select(length>0))')"
  if [ -n "$WIN_NODE" ] && jq -e --argjson c "$cons" 'any(.[]; . as $a | ($c|index($a)) != null)' <<<"$cand" >/dev/null; then
    node_context || unread=true
  fi
  jq -cn --argjson cand "$cand" --argjson now "$2" --argjson cl "$CLAIMED" --argjson exp "$EXPECTED" --argjson unread "$unread" --argjson scope "$SCOPE" \
         --argjson cons "$cons" --arg node "$WIN_NODE" --argjson ips "$NODE_IPS" --argjson ds "$NODE_DS_PODS" \
         --arg vk "$VENDOR_LABEL_KEY" --arg vv "$VENDOR_LABEL_VALUE" '
    ($node | split(",") | map(select(length > 0))) as $nodes |
    def pinned($n; $l): ($nodes | length) > 0 and (
        (($l.node // "") as $x | $x != "" and (($nodes | index($x)) != null))
        or ((($l.instance // "") | split(":")[0] // "") as $i | $i != "" and (($ips | index($i)) != null))
        or (($l.pod // "") as $p | $p != "" and (($ds | index($p)) != null))
        or ($n == "CronJobNotSucceeding" and (($l.cronjob // "") as $c | any($nodes[]; ("fstrim-guard-" + .) == $c)))
        or ($n == "ControlPlaneComponentRestarted" and ($l.namespace // "") == "kube-system"
            and (($l.pod // "") as $p | any($nodes[]; . as $nd | $p | endswith("-" + $nd)))));
    def inst($n): [ ($now.firing // [])[] | select(.alertname == $n) ];
    def inscope($n; $l): (($scope.prefix // "") != "" and ($n | startswith($scope.prefix)))
        or ((($l.instance // "") | split(":")[0]) == $scope.ip)
        or (($scope.vm // "") != "" and ([$l.vm, $l.name, $l.host] | index($scope.vm)) != null);
    reduce $cand[] as $a ({claimed:[], declared:[], node:[], vendor:[], scoped_out:[], new:[], ctx_unread:$unread};
      if ($cl|index($a)) != null then .claimed += [$a]
      elif ($exp|index($a)) != null then .declared += [$a]
      elif (($cons|index($a)) != null) and (inst($a)|length) > 0 and all(inst($a)[]; pinned($a; .labels)) then .node += [$a]
      elif (inst($a)|length) > 0 and all(inst($a)[]; (.labels[$vk] // "") == $vv) then .vendor += [$a]
      elif ($scope.ip // "") != "" and (inst($a)|length) > 0 and (any(inst($a)[]; inscope($a; .labels)) | not) then .scoped_out += [$a]
      else .new += [$a] end)'
}

# The slot's recorded context for the gate: claimed names (cmd_claim appends), the `--expect` list
# and the `--node` (cmd_open writes meta.json). Idempotent; `watch` calls it every tick for claims.
load_slot_meta() {
  CLAIMED='[]'; NO_CI=false; SCOPE='{}'
  [ ! -s "$STATE_DIR/$SLOT/claimed" ] || CLAIMED="$(jq -Rsc 'split("\n")|map(select(length>0))|unique' "$STATE_DIR/$SLOT/claimed")"
  [ ! -f "$STATE_DIR/$SLOT/meta.json" ] || {
    EXPECTED="$(jq -c '.expect // []' "$STATE_DIR/$SLOT/meta.json")"
    WIN_NODE="$(jq -r '.node // ""' "$STATE_DIR/$SLOT/meta.json")"
    NO_CI="$(jq -r '.no_ci // false' "$STATE_DIR/$SLOT/meta.json")"
    SCOPE="$(jq -c '.scope // {}' "$STATE_DIR/$SLOT/meta.json")"; }
}

# The cluster half of `check`: probes 1–4 of <now> against <baseline>, one ok/⚠ line each.
# rc 2 on any regression or unread probe, else 0. Shared by `check` and `compare`.
compare_snapshots() { # <baseline-json> <now-json>
  local b="$1" now="$2" rc=0

  # The precondition, not a sixth check: did kubectl answer at all? Reported like the probes so a
  # dead apiserver still yields the full breakdown instead of killing the run (review, #1804 r4).
  if [ "$(jq -r .nodes_ok <<<"$now")" != true ]; then
    echo "  ⚠ nodes UNREADABLE — 'kubectl get nodes' returned 0 nodes; the apiserver is not answering"; rc=2
  else
    local n0 n1; n0="$(jq -r .nodes <<<"$b")"; n1="$(jq -r .nodes <<<"$now")"
    if [ "$n1" -lt "$n0" ]; then echo "  ⚠ nodes LEFT the API: $n0 -> $n1"; rc=2
    else echo "  ok  nodes: $n0 -> $n1"; fi
  fi

  # An unreadable probe fails the check. It is NOT "ok", and it is NOT "0" — the whole point is
  # that "we could not look" is a distinct, blocking answer (review, #1804).
  if [ "$(jq -r .alerts_ok <<<"$now")" != true ]; then
    echo "  ⚠ alerts UNREADABLE — Prometheus $PROM/api/v1/alerts did not answer; the new-alert check did NOT run"; rc=2
  else
    # Bins for a name firing now and absent at baseline (classify_off_baseline): a stock meta-alert
    # (dropped, as the Alertmanager route drops it), a name this window CLAIMED, one DECLARED with
    # `open --expect`, a NODE CONSEQUENCE of the window's `--node` (or `compare --node`), one whose
    # rule says it is about a VENDOR, one OUT OF SCOPE — each printed and not blocking — or NEW, the only bin that is a regression. Everything else about the diff stays strict.
    local bins new claimed a
    bins="$(classify_off_baseline "$b" "$now")"
    claimed="$(jq -r '.claimed|join(", ")' <<<"$bins")"
    [ -z "$claimed" ] || echo "  ok  firing but CLAIMED under this window (its own fallout, not blocking): $claimed"
    for a in $(jq -r '.declared[]' <<<"$bins"); do echo "  ok  EXPECTED $a (declared)"; done
    for a in $(jq -r '.node[]' <<<"$bins"); do echo "  ok  EXPECTED $a (node consequence)"; done
    [ "$(jq -r .ctx_unread <<<"$bins")" != true ] || echo "  ⚠ node context for $WIN_NODE UNREADABLE (InternalIP / DaemonSet pods) — consequence alerts not pinned by a node label count as NEW"
    a="$(jq -r '.vendor|join(", ")' <<<"$bins")"
    [ -z "$a" ] || echo "  ok  firing but OUTSIDE the cluster (vendor): $a"
    a="$(jq -r '.scoped_out|join(", ")' <<<"$bins")"
    [ -z "$a" ] || echo "  ok  firing but OUT OF SCOPE (not about $(jq -r 'if (.vm // "") != "" then .vm else .ip end' <<<"$SCOPE")): $a"
    new="$(jq -r '.new|join(", ")' <<<"$bins")"
    if [ -n "$new" ]; then echo "  ⚠ NEW firing alerts: $new"; rc=2; else echo "  ok  no new firing alerts"; fi
  fi

  if [ "$(jq -r .up_ok <<<"$now")" != true ]; then
    echo "  ⚠ scrape targets UNREADABLE — Prometheus query failed; the target count was NOT compared"; rc=2
  else
    local u0 u1; u0="$(jq -r .up <<<"$b")"; u1="$(jq -r .up <<<"$now")"
    if [ "$(printf '%.0f' "$u1")" -lt "$(printf '%.0f' "$u0")" ]; then
      echo "  ⚠ scrape targets DOWN: $u0 -> $u1"; rc=2
    else echo "  ok  scrape targets: $u0 -> $u1"; fi
  fi

  # The cilium reading is judged by cilium_verdict (above), shared with the CP verb. Any of its
  # non-zero verdicts — genuinely missing (2) or unread (3) — is this gate's single rc=2.
  cilium_verdict "$(jq -r .cilium_ok <<<"$now")" "$(jq -r .cilium_have <<<"$now")" \
                 "$(jq -r .cilium_missing <<<"$now")" "$(jq -r .cilium_unknown <<<"$now")" || rc=2

  if [ "$(jq -r .pods_ok <<<"$now")" != true ]; then
    echo "  ⚠ pods UNREADABLE — 'kubectl get pods -A' failed; the pod check did NOT run"; rc=2
  else
    local p0 p1 ps; p0="$(jq -r .pods_bad <<<"$b")"; p1="$(jq -r .pods_bad <<<"$now")"
    if [ "$p1" -gt "$p0" ] && [ "$(jq -r '.ip // ""' <<<"$SCOPE")" != "" ]; then
      # SCOPE: only a failed pod ON the machine counts (header §SCOPE)
      local who; who="$(jq -r 'if (.vm // "") != "" then .vm else .ip end' <<<"$SCOPE")"
      if ! ps="$(pods_bad_scoped)"; then
        echo "  ⚠ pods UNREADABLE — the scoped pod read failed or answered empty; the pod check did NOT run"; rc=2
      elif grep -q '^IN ' <<<"$ps"; then
        echo "  ⚠ hard-failed pods on $who: $(grep -c '^IN ' <<<"$ps")"
        sed -n 's/^IN /       /p' <<<"$ps"; rc=2
      else
        echo "  ok  hard-failed pods: $p0 -> $p1, but OUT OF SCOPE (none on $who)"
        sed -n 's/^OUT /       /p' <<<"$ps"
      fi
    elif [ "$p1" -gt "$p0" ]; then
      echo "  ⚠ hard-failed pods: $p0 -> $p1"
      pods_bad_list 2>/dev/null | sed 's/^/       /'
      rc=2
    else echo "  ok  hard-failed pods: $p0 -> $p1"; fi
  fi
  return $rc
}

cmd_check() {
  local b; b="$(cat "$BASE")"
  local now; now="$(snapshot)"
  local rc=0
  # The names this window claimed, declared with --expect, and its --node — honoured by the diff.
  load_slot_meta
  echo "== check vs baseline ($(jq -r .at <<<"$b"), window $SLOT) =="
  compare_snapshots "$b" "$now" || rc=$?

  # `open --no-ci`: the act's own verb owns its health and CI outcomes are not its signal (the runner
  # verb: docs/management-box.md §Non-Talos VMs) — and the box, which runs it unattended, has no gh.
  if [ "$NO_CI" = true ]; then echo "  ok  CI probe skipped (window opened --no-ci)"; return $rc; fi
  local ci_all ci ci_unread; ci_all="$(stranded_ci 600)"
  ci_unread="$(printf '%s\n' "$ci_all" | sed -n 's/^UNREADABLE://p' | tr '\n' ' ' | sed 's/ *$//')"
  ci="$(printf '%s\n' "$ci_all" | grep -v '^UNREADABLE:' || true)"
  if [ -n "$ci_unread" ]; then
    echo "  ⚠ CI status UNREADABLE for: $ci_unread — gh did not answer; those repos were NOT checked"; rc=2
  fi
  if [ -n "$(printf '%s' "$ci" | tr -d '[:space:]')" ]; then
    echo "  ⚠ CI runs stranded in queued (ARC listeners do not re-claim across a restart):"
    echo "$ci"
    echo "       → gh run cancel <id> --repo teststuffstash/<r>; wait for completed/cancelled; gh run rerun <id>"
    rc=2
  elif [ -z "$ci_unread" ]; then echo "  ok  no CI runs stranded in queued"; fi

  return $rc
}

cmd_close() {
  echo "== final check =="
  local rc=0; cmd_check || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo
    echo "REFUSING to close: the cluster is not back to baseline. Fix the ⚠ lines above, re-run"
    echo "check, and close only when it is clean (or close --force if you are deliberately"
    echo "leaving a known-open item, and SAY SO)."
    [ "${FORCE:-0}" = 1 ] || return "$rc"
  fi
  # Close only the window this tool opened: `--all` also closed windows other sessions had
  # declared (a spike's close removed a concurrent seat window, 2026-09-21).
  if [ -s "$WID" ]; then
    bash "$ROOT/agents/seat-window.sh" close --id "$(cat "$WID")" --tail-min "$TAIL_MIN"
  else
    echo "close: no recorded window id — closing none; 'bash agents/seat-window.sh list' to find it" >&2
  fi
  # Renamed first, then deleted: a watch's renew writes meta.json.n into the slot, and an `rm -rf` that
  # meets that write ends with "Directory not empty" — the slot stays and the watch never sees the close.
  local gone="${STATE_DIR:?}/.closed-${SLOT:?}-$$"
  mv "${STATE_DIR:?}/${SLOT:?}" "$gone" || return 1
  rm -rf "$gone" || echo "  ⚠ $gone was not deleted — the window IS closed; remove it by hand" >&2
}

# The lease (header): extend the declared window and its claims. Non-zero = the record is gone,
# closed or LAPSED — the declaration no longer covers this window, which the seat must hear.
cmd_renew() {
  [ -s "$WID" ] || { echo "renew: no recorded window id for slot $SLOT — nothing to renew" >&2; return 1; }
  bash "$ROOT/agents/seat-window.sh" renew --id "$(cat "$WID")" --minutes "$LEASE_MIN" || {
    echo "  ⚠ the declared window $(cat "$WID") is NOT live any more — the responder triages its named alerts at once" >&2
    echo "    and claims lapse; 'close --id $SLOT --force' and re-open if the work continues" >&2
    return 1; }
  [ ! -f "$STATE_DIR/$SLOT/meta.json" ] || {
    local u; u="$(date -u -d "+${LEASE_MIN} minutes" +%Y-%m-%dT%H:%M:%SZ)"
    jq --arg u "$u" 'if .until < $u then .until = $u else . end' "$STATE_DIR/$SLOT/meta.json" > "$STATE_DIR/$SLOT/meta.json.n" \
      && mv "$STATE_DIR/$SLOT/meta.json.n" "$STATE_DIR/$SLOT/meta.json"; }
}
cmd_claim() {
  [ -s "$WID" ] || { echo "claim: no recorded window id for slot $SLOT" >&2; return 1; }
  local out; out="$(bash "$ROOT/agents/seat-window.sh" claim --id "$(cat "$WID")" "$@")" || { printf '%s\n' "$out"; return 1; }
  printf '%s\n' "$out"
  # Record the claimed NAME in the slot so check/close honour it (header §CLAIMED). The name comes
  # from seat-window's own `✓ claimed <name> under window` line (a `--fp` claim derives it from the
  # alert's labels, so the caller may never have typed it); the `--alert` argument is the fallback.
  local name="" prev=""
  name="$(sed -n 's/^✓ claimed \([^ ]*\) under window .*/\1/p' <<<"$out" | sed -n 1p)"
  if [ -z "$name" ]; then for a in "$@"; do [ "$prev" = --alert ] && name="$a"; prev="$a"; done; fi
  if [ -n "$name" ]; then printf '%s\n' "$name" >> "$STATE_DIR/$SLOT/claimed"
  else echo "  ⚠ could not tell which alert was claimed — check/close will still count it as NEW" >&2; fi
}

# The background alert watch (header §THE WATCH IS A VERB). Runs in the foreground of ITS process —
# the seat starts it as a background task — and prints one line per event, timestamped:
#   NEW <name>                          a name off the seen-set, in no non-blocking bin (once)
#   EXPECTED <name> (declared|node consequence)   same bins as check, once
#   OUTSIDE <name> (vendor)             a vendor-labelled name (header §EXPECTED ALERTS), once
#   WATCH BLIND <n> empty reads (...)   n consecutive reads failed (probe) or parsed to no alert at all
#                                       (parser — Watchdog always fires, so an empty set is a broken read)
#   watch: window <id> closed — exiting the slot is gone (close ran)
# Claimed names and the meta-alerts join the seen-set silently. --ticks N bounds the run (the
# self-test's seam; 0 = until the window closes); --tick 0 is legal for the same reason.
cmd_watch() {
  local pf="$STATE_DIR/$SLOT/watch.pid" old
  if [ -s "$pf" ] && old="$(cat "$pf")" && [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then
    if [ "${REPLACE:-0}" = 1 ]; then
      kill "$old" 2>/dev/null || true
      local i=0; while kill -0 "$old" 2>/dev/null && [ $i -lt 50 ]; do sleep 0.1; i=$((i+1)); done
      kill -0 "$old" 2>/dev/null && { echo "watch: pid $old did not stop — refusing to start a second watch for $SLOT" >&2; return 1; }
      echo "watch: replaced the previous watch for $SLOT (pid $old)"
    else
      echo "watch: a watch for $SLOT is already running (pid $old) — two watches make the dead one's output read as a finding; 'watch --id $SLOT --replace' stops it first" >&2
      return 1
    fi
  fi
  printf '%s' "$$" > "$pf"
  # Only the pidfile WE wrote is ours to remove — a --replace successor has overwritten it by then.
  trap '[ "$(cat "'"$pf"'" 2>/dev/null)" = "$$" ] && rm -f "'"$pf"'"' EXIT
  local seen; seen="$(jq -c '.alerts' "$BASE")"
  load_slot_meta
  ts() { date -u +%H:%M:%SZ; }
  echo "$(ts) watch: window $SLOT, pid $$, seeded from baseline ($(jq length <<<"$seen") firing at $(jq -r .at "$BASE")), tick ${WATCH_TICK}s, blind after $WATCH_BLIND empty reads$( [ -z "$WIN_NODE" ] || printf ', node %s' "$WIN_NODE")$( [ "$EXPECTED" = '[]' ] || printf ', expecting %s' "$(jq -r 'join(",")' <<<"$EXPECTED")")"
  local n=0 blind=0 half="" f names now bins a
  while :; do
    [ -d "$STATE_DIR/$SLOT" ] || { echo "$(ts) watch: window $SLOT closed — exiting"; return 0; }
    load_slot_meta
    if f="$(firing_alerts)"; then
      if [ "$(jq length <<<"$f")" -eq 0 ]; then blind=$((blind+1)); half="parser: the read answered with NO alert at all, not even Watchdog"
      else
        blind=0
        names="$(jq -c '[.[].alertname]|unique' <<<"$f")"
        now="$(jq -cn --argjson a "$names" --argjson f "$f" '{alerts:$a, firing:$f}')"
        bins="$(classify_off_baseline "{\"alerts\":$seen}" "$now")"
        for a in $(jq -r '.new[]' <<<"$bins"); do echo "$(ts) NEW $a"; done
        for a in $(jq -r '.declared[]' <<<"$bins"); do echo "$(ts) EXPECTED $a (declared)"; done
        for a in $(jq -r '.node[]' <<<"$bins"); do echo "$(ts) EXPECTED $a (node consequence)"; done
        for a in $(jq -r '.vendor[]' <<<"$bins"); do echo "$(ts) OUTSIDE $a (vendor)"; done
        [ "$(jq -r .ctx_unread <<<"$bins")" != true ] || echo "$(ts) ⚠ node context for $WIN_NODE UNREADABLE — consequence alerts not pinned by a node label count as NEW"
        seen="$(jq -c --argjson n "$names" '. + $n | unique' <<<"$seen")"
      fi
    else blind=$((blind+1)); half="probe: $PROM/api/v1/alerts did not answer with a Prometheus envelope"; fi
    if [ "$blind" -ge "$WATCH_BLIND" ] && [ $((blind % WATCH_BLIND)) -eq 0 ]; then
      echo "$(ts) WATCH BLIND $blind empty reads ($half) — the watch is NOT seeing alerts; verify against Prometheus by hand"
    fi
    # The lease, every tick (seat-window prints its ✓ on stdout — noise here; its ⚠ stays on stderr).
    cmd_renew >/dev/null || true
    n=$((n+1))
    [ "${TICKS:-0}" -eq 0 ] || [ "$n" -lt "$TICKS" ] || { echo "$(ts) watch: $n tick(s) done — exiting (--ticks)"; return 0; }
    sleep "$WATCH_TICK"
  done
}

# The cilium backend probe on its own, with no baseline and no window — for a caller that has
# just restarted an apiserver and needs the answer NOW (scripts/controlplane-upgrade.sh). It
# reports and exits; deciding what to do about a 2 is the caller's business.
cmd_cilium() {
  local cil ok=true have missing unknown
  cil="$(cilium_backends)" || { cil="0 0 0"; ok=false; }
  read -r have missing unknown <<<"$cil"
  echo "== cilium apiserver backend =="
  cilium_verdict "$ok" "$have" "$missing" "$unknown"
}

# The unattended pair (header). `snapshot` refuses — exit 1, flags on stderr, JSON still on
# stdout — exactly where `open` refuses to bank a baseline: a caller must never compare against a
# reading that measured nothing. `compare` is `check` minus the window and the CI probe.
cmd_snapshot() {
  local tmp; tmp="$(mktemp)"
  snapshot > "$tmp"
  cat "$tmp"
  baseline_readable "$tmp" || { rm -f "$tmp"; return 1; }
  rm -f "$tmp"
}
cmd_compare() {
  [ -s "${1:-}" ] || { echo "compare: no baseline file '${1:-}'" >&2; return 1; }
  local b; b="$(cat "$1")"
  # `--expect A,B`: the declared bin for the unattended pair — a verb names what its own act structurally
  # makes noise on, exactly as `open --expect` does for a window (no slot here, so it rides the call).
  # `--scope-ip/-vm/-prefix`: the same one-machine scope `open` records (SCOPE above).
  # `--node n1,n2`: the nodes the caller's act configured — the node-consequence bin over that SET
  # (header §EXPECTED ALERTS). Node NAMES only: they reach kubectl as arguments and jq as strings.
  local s_ip="" s_vm="" s_pre=""; shift
  while [ $# -gt 0 ]; do
    case "$1" in
      --node) case "${2:-}" in ""|*[!A-Za-z0-9.,-]*|,*|*,|*,,*|-*|*,-*) echo "compare: --node takes node NAMES, comma-separated (got '${2:-}')" >&2; return 64 ;; esac
              WIN_NODE="$2"; shift 2 ;;
      --expect) case "${2:-}" in ""|*[!A-Za-z0-9_,]*) echo "compare: --expect takes alert NAMES, comma-separated (got '${2:-}')" >&2; return 64 ;; esac
                EXPECTED="$(jq -cn --arg e "$2" '$e|split(",")|map(select(length>0))')"; shift 2 ;;
      --scope-ip) s_ip="${2:-}"; shift 2 ;;
      --scope-vm) s_vm="${2:-}"; shift 2 ;;
      --scope-prefix) s_pre="${2:-}"; shift 2 ;;
      *) echo "compare: unknown arg '$1'" >&2; return 64 ;;
    esac
  done
  SCOPE="$(scope_json "$s_ip" "$s_vm" "$s_pre")" || return 64
  echo "== compare vs baseline ($(jq -r .at <<<"$b")) =="
  compare_snapshots "$b" "$(snapshot)"
}

# SOURCED (mgmt/scripts/mgmt-verdict.sh — the box verdict, FU-302) = the probes and the
# kubeconfig/talosconfig resolution above, no verb. One home for probes 3–4, two readers.
[ "${BASH_SOURCE[0]}" != "$0" ] && return 0

case "${1:-}" in
  open)  shift; cmd_open "$@" ;;
  check|close|renew|claim|watch)
    verb="$1"; shift; id=""; pass=()
    while [ $# -gt 0 ]; do
      case "$1" in
        --id)    [ -n "${2:-}" ] || { echo "$verb: --id needs a window id" >&2; exit 64; }; id="$2"; shift 2 ;;
        --force) [ "$verb" = close ] || { echo "$verb: unknown arg --force" >&2; exit 64; }; FORCE=1; shift ;;
        --replace) [ "$verb" = watch ] || { echo "$verb: unknown arg --replace" >&2; exit 64; }; REPLACE=1; shift ;;
        --tick|--ticks)
                 [ "$verb" = watch ] || { echo "$verb: unknown arg: $1" >&2; exit 64; }
                 case "${2:-}" in ''|*[!0-9]*) echo "watch: $1 needs a whole number of seconds/ticks" >&2; exit 64 ;; esac
                 if [ "$1" = --tick ]; then WATCH_TICK="$2"; else TICKS="$2"; fi; shift 2 ;;
        --alert|--match|--fp)
                 [ "$verb" = claim ] || { echo "$verb: unknown arg: $1" >&2; exit 64; }
                 [ -n "${2:-}" ] || { echo "claim: $1 needs a value" >&2; exit 64; }; pass+=("$1" "$2"); shift 2 ;;
        *) echo "$verb: unknown arg: $1" >&2; exit 64 ;;
      esac
    done
    use_slot "$verb" "$id"
    case "$verb" in
      # check renews AFTER it reads: the lease is the session saying "I am still here", and a check
      # is that. Its rc stays the cluster verdict; a lapsed lease prints its own ⚠ on stderr.
      check) rc=0; cmd_check || rc=$?; cmd_renew || true; exit "$rc" ;;
      close) cmd_close ;;
      renew) cmd_renew ;;
      claim) cmd_claim "${pass[@]}" ;;
      watch) cmd_watch ;;
    esac ;;
  list) shift; cmd_list ;;
  # `|| exit $?` so the exit CODE survives: the caller distinguishes 2 (roll the DaemonSet) from
  # 3 (do not) — under `set -e` a bare call would exit non-zero all the same, but silently
  # collapsing the two here is one refactor away from a verb that rolls cilium on a blind read.
  cilium-check) shift; cmd_cilium || exit $? ;;
  snapshot) shift; cmd_snapshot ;;
  compare)  shift; cmd_compare "$@" || exit $? ;;
  *) echo "usage: maintenance-window.sh open --reason <s> [--alerts A,B] [--hours N] [--node n [--admit-reconciler]] [--admit-apply] [--expect A,B] [--no-ci] [--scope-ip <ip> …] | check [--id <id>] | watch [--id <id>] [--replace] [--tick <s>] [--ticks <n>] | renew [--id <id>] | claim [--id <id>] --alert <name> (--match 'k=v,k=~re' | --fp <fp>) | close [--id <id>] [--force] | list | cilium-check | snapshot | compare <file> [--node n[,n…]] [--expect A,B] [--scope-ip <ip> [--scope-vm <n>] [--scope-prefix <P>]]" >&2; exit 64 ;;
esac
