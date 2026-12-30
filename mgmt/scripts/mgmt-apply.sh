#!/usr/bin/env bash
# mgmt-apply — the management box's apply loop: master moved → plan → apply-allowlist check →
# apply (ADR-131 phase B/C, docs/management-box.md §MB1 + §MB3). The residue the box may apply
# unattended is policy/mgmt/plan-input.yaml `apply_addresses` (read from MASTER); every changed
# address must match, or the box REFUSES and says so (status `management-apply` on the commit).
#
#   first run   stamps the current master as the baseline — nothing is ever applied on a first run
#   each run    fetch; new master sha? → roots with apply:true touched since the last applied sha →
#               stage 1 over the master diff too (an admin push bypasses the PR gate) → plan -out →
#               show -json → allowlist → `tofu apply plan.bin` (never re-planned in between) → stamp
#   refusal     status failure + refused-rev (no re-plan every tick; a NEW master sha re-evaluates)
#   Talos       a talos_machine_configuration_apply change must ALSO pass mgmt_talos_gate (no_reboot,
#               in-place, worker unless apply_controlplane_config) and is bracketed by the health
#               gate: baseline before, bounded post-check after — a regression = status failure +
#               mgmt_apply_post_check_failed, never a revert. Clear by hand: rm $ADIR/post-check-failed
#   windows    a span that would PLAN waits while any live declared window holds it (FU-300,
#               mgmt_apply_window_gate): no plan, no apply, no stamp, no status — one DEFERRED line,
#               exit 0, mgmt_apply_deferred_window 1. A window opened with --admit-apply does not hold
#               it. An unreadable registry defers too, as a PROBE-FAIL (exit 1). A span touching no
#               apply root still stamps: it changes nothing a window could be watching.
#   verdict    then the BOX VERDICT (FU-302, mgmt-verdict.sh — Prometheus-free): DOWN defers exactly as a
#               window does (no plan/apply/stamp/status, exit 0, mgmt_apply_deferred_verdict 1); a verdict
#               that cannot run defers as a PROBE-FAIL (exit 1); ok/degraded proceed. A NEW gate, ANDed
#               with the window gate — there was no cluster read here before. The Talos bracket's
#               post-check also requires the verdict no worse than its baseline (ANDed with `compare`).
#   providers  a successful apply that CHANGED addresses records, per root, the locked version of each
#               provider owning one ($ADIR/exercised-<root>.tsv); an apply that ERRORS while such a
#               provider's locked version is not the exercised one publishes
#               mgmt_apply_errored_unexercised{root,provider,exercised,locked} (S9 #1988) — a provider
#               bump plans empty, so this is the first moment its apply path runs
#   helm       a helm_release change (FU-301) must be an `apply_helm` row of the policy and pass
#               mgmt_helm_gate (in-place update, the only change in the plan), and is bracketed by
#               mgmt/scripts/mgmt-helm.sh: preflight refusals (declared-vs-live; longhorn: volumes healthy +
#               a fresh restore point) → window + ⚓ lease + evidence → apply → (longhorn engines, ordered)
#               → verdict. Good = lease deleted, status success. Bad = STOP: lease + window kept,
#               $ADIR/helm-stopped (→ MgmtHelmApplyStopped) refuses every later helm apply until a human
#               removes it. Never a revert. The record goes to s3://helm-evidence on the backup Garage.
#               Row fields: `bump: patch` (the gate's helm-bump: only an X.Y.Z → X.Y.Z' upgrade with the
#               values untouched), `require_ok` (box-verdict checks that must read ok before and after),
#               `mode: shadow` (gate + preflight reads in the journal, then refused to a human — helm-shadow)
#   split      `roots.<root>.apply_split: on` — a plan whose ONLY gate hit is `helm-not-alone` is applied in
#               STEPS, one per tick (mgmt_split_step): first everything except the helm releases, then each
#               release alone. A step is a re-plan with `-exclude` (plan-<root>-step.bin) whose changed set
#               must EQUAL the expected one (else refused), run through the same gates and the same bracket.
#               A step never stamps and ends the tick; the last, unscoped apply stamps. A step whose Talos
#               post-check regressed halts the sequence ($ADIR/split-halted-<root>) until a human clears
#               post-check-failed + refused-rev. Absent/off = refused as before
#   ansible    a span whose files match a policy `apply_ansible` row's `paths` runs that group's bracket
#               (mgmt/scripts/mgmt-ansible.sh, ADR-152 program step 2) behind the same window/verdict gates,
#               after the tofu roots: --check of master (changed=0 → nothing to do) → the plays as last
#               confirmed must be clean on live (else REFUSED: drift, a human looks first) → window + ⚓
#               lease → apply → confirm (--check changed=0 + the row's health). Bad = STOP: lease + window
#               kept, $ADIR/ansible-stopped (→ MgmtAnsibleApplyStopped). Row `mode: shadow` = the checks
#               and the would-be apply in the journal, nothing applied. Never a revert, never a retry.
#   VM recreate  a plan whose only out-of-allowlist changes are the recreate of `apply_vm_recreate` VMs (the
#               plan replaces the VM, or re-creates a cloud-init seed file it references — FU-306's runner
#               VMs ignore their seed id, so a template edit plans no VM diff) runs mgmt/scripts/mgmt-runner.sh
#               for ONE VM: a scoped `-target/-replace` plan → scripts/runner-maintenance.sh run <id> <vm>
#               (window, drain, apply, verify). No stamp: the next tick re-plans (the next VM, or the
#               final unscoped apply that stamps). Row `mode: off` = refused as before; `shadow`
#               = the scoped plan + scope check in the journal, then refused as before
#   talosconfig  a successful apply of `main` rewrites the box's own $TALOSCONFIG from the state it just
#               wrote (mgmt-lib.sh mgmt_refresh_talosconfig) — the file's endpoint list is config, and a
#               copy of it must follow the declaration. Never changes the apply's verdict.
#   MGMT_SHADOW=1  plan + check, log the would-be apply, no apply, no status, no stamp
# Usage: mgmt/scripts/mgmt-apply.sh   (the timer's unit). Env: mgmt/scripts/mgmt-lib.sh + MGMT_APPLY_DIR.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=mgmt-lib.sh
. "$HERE/mgmt-lib.sh"
# shellcheck source=mgmt-helm.sh
. "$HERE/mgmt-helm.sh"
# shellcheck source=mgmt-ansible.sh
. "$HERE/mgmt-ansible.sh"
# shellcheck source=mgmt-runner.sh
. "$HERE/mgmt-runner.sh"
# A Type=oneshot unit is `activating` for the whole run of its script (`is-active` exits 3 on it), so
# the engines unit read as NOT running on every tick of its first live run (2026-10-11 07:22→, 42 moves)
# and was "started" again each minute — a coalesced no-op in systemd, but a lying log line.
_mgmt_unit_active() { case "$(systemctl show -p ActiveState --value "$1" 2>/dev/null)" in active|activating|reloading) return 0 ;; *) return 1 ;; esac; }   # seam
_mgmt_unit_start()  { systemctl start --no-block "$1"; }

ORG="${ORG:-teststuffstash}"; MGMT_REPO="${MGMT_REPO:-homelab}"
REPO_URL="${MGMT_REPO_URL:-https://github.com/${ORG}/${MGMT_REPO}.git}"
ADIR="${MGMT_APPLY_DIR:-/var/lib/mgmt/apply}"
REPO="$ADIR/homelab"; export REPO
CTX="management-apply"
LOCK="${MGMT_SENTINEL_DIR:-/var/lib/mgmt/sentinel}/.lock"
mkdir -p "$ADIR" "$(dirname "$LOCK")"

if [ "${MGMT_SHADOW:-0}" != 1 ] && ! mgmt_gh_token >/dev/null; then
  log "no App token — running SHADOW (no apply, no status)"; export MGMT_SHADOW=1
fi
exec 9>"$LOCK"; flock -w 600 9 || { log "PROBE-FAIL: lock busy for 10 min"; exit 1; }

mgmt_clone "$REPO" "$REPO_URL" || { log "PROBE-FAIL: clone/fetch failed"; exit 1; }
# tofu/talosctl as master's devbox.lock pins them, read as DATA — devbox never runs here (FU-305)
mgmt_tree_path "$REPO" || log "WARN a tree-locked tool is unresolvable from $REPO/devbox.lock (why above) — the steps that need it fail with that reason"
sha="$(git -C "$REPO" rev-parse origin/master)" || exit 1
deferred=0; deferred_n=0; deferred_unreadable=0   # FU-300: set by the window gate, read by emit_metrics
held=""                                            # the gate's `<id> (<by>): <reason>` lines, for mgmt_apply_deferred_window_info
deferred_verdict=0                                 # FU-302: set by the box-verdict gate
trap 'emit_metrics $?' EXIT
last=""; [ -f "$ADIR/applied-rev" ] && last="$(cat "$ADIR/applied-rev")"
refused=""; [ -f "$ADIR/refused-rev" ] && refused="$(cat "$ADIR/refused-rev")"

stamp() { [ "${MGMT_SHADOW:-0}" = 1 ] && { log "[shadow] would stamp ${1:0:8}"; return; }; printf '%s' "$1" >"$ADIR/applied-rev"; rm -f "$ADIR/refused-rev" "$ADIR/refused-addresses" "$ADIR/refused-desc" "$ADIR/refused-outside" "$ADIR/unapplied.tsv"; }
refuse() {  # <sha> <desc> <comment-lines>
  log "REFUSED ${1:0:8}: $2"; [ -n "${3:-}" ] && printf '%s\n' "$3" | sed 's/^/    /'
  mgmt_post_status "$1" "$CTX" failure "$2"
  [ "${MGMT_SHADOW:-0}" = 1 ] && return
  printf '%s' "$1" >"$ADIR/refused-rev"
  printf '%s\n' "$2" >"$ADIR/refused-desc"   # which subject refused (the re-read's waiting-mode match)
  # the address count, when the refusal has one ("N address(es) outside the apply allowlist")
  grep -o '^[^:]*: [0-9]* address' <<<"$2" | grep -o '[0-9]*' >"$ADIR/refused-addresses" || echo 0 >"$ADIR/refused-addresses"
  # … and the addresses themselves, for the dashboard (mgmt_apply_refused_address) — an allowlist refusal only:
  # every other refusal's comment lines are log tails, not addresses
  if [[ "$2" == *"outside the apply allowlist"* ]] && [ -n "${3:-}" ]; then printf '%s\n' "$3" >"$ADIR/refused-outside"; else rm -f "$ADIR/refused-outside"; fi
}
# plan_tally — the output changes and the +/~/- counts of $out/$changes, as the loop's lines below read them
plan_tally() {
  outs="$(mgmt_plan_outputs "$out")"; o=0; [ -n "$outs" ] && o=$(grep -c . <<<"$outs")
  osuf=""; [ "$o" -gt 0 ] && osuf=" ⇢$o output"   # ${o:+…} would print "⇢0 output": "0" is SET
  read -r a c d r <<<"$(printf '%s\n' "$changes" | mgmt_plan_counts)"; rs=""; [ "${r:-0}" -gt 0 ] && rs="×$r"
}
# split_plan <mgmt_split_step output> — apply_split's step for this tick (docs/management-box.md §MB3 "Helm
# release applies"): re-plan $root through mgmt_plan_root with the step's -exclude set into its OWN plan
# file, and require the scoped plan's changed set to EQUAL the expected one. rc 0 = $out / $changes / $outs /
# the counts are now the STEP's (the caller sends them through the same gates as master's plan) and $step /
# $step_waits are set. rc 1 = refused (refuse() called). The full plan's files stay for the journal.
split_plan() {
  local dec="$1" kind expect sch src n m diff sout="$ADIR/plan-$root-step.bin"
  local -a excl=()
  kind="$(awk -F'\t' '$1 == "kind" { print $2 }' <<<"$dec")"
  mapfile -t excl < <(awk -F'\t' '$1 == "exclude" { print $2 }' <<<"$dec")
  expect="$(awk -F'\t' '$1 == "expect" { print $2 "\t" $3 }' <<<"$dec")"; n=$(grep -c . <<<"$expect")
  if [ ${#excl[@]} -eq 0 ] || [ "$n" = 0 ]; then refuse "$sha" "$root: helm-not-alone and the split is not clean ($n expected, ? planned) — human apply" "$dec"; return 1; fi
  log "$root: helm-not-alone — apply_split: this tick's step is $([ "$kind" = rest ] && echo "everything except the helm releases" || echo "the first helm release alone") ($n change(s) expected); excluded: ${excl[*]}"
  rm -f "$sout" "$sout".{log,planned,outputs,talos,helm,json,excluded,install.json}
  mgmt_plan_root "$REPO" "$POL" "$root" "$sout" true "${excl[@]/#/-exclude=}"; src=$?
  if [ $src = 1 ]; then
    refuse "$sha" "$root: helm-not-alone and the split is not clean ($n expected, ? planned — the step's plan errored) — human apply" "$(tail -5 "$sout.log")"; return 1
  fi
  if ! sch="$(mgmt_plan_changes "$REPO" "$POL" "$root" "$sout")"; then
    refuse "$sha" "$root: helm-not-alone and the split is not clean ($n expected, ? planned — the step's plan summary failed) — human apply"; return 1
  fi
  m=$(grep -c . <<<"$sch")
  if ! diff="$(mgmt_split_scope_ok "$expect" "$sch")"; then
    refuse "$sha" "$root: helm-not-alone and the split is not clean ($n expected, $m planned) — human apply" "$diff"; return 1
  fi
  step="$kind"; step_waits="$(printf '%s, ' "${excl[@]}" | sed 's/, $//')"
  out="$sout"; changes="$sch"; plan_tally
  log "$root: split step plan in scope — $m change(s), exactly the expected set; $step_waits not planned"
}

# FU-252 — the metric a STANDING refusal needs (docs/management-box.md §"A standing refusal is a
# THIRD verdict shape"): the AGE of the oldest master commit this loop has not accounted for, not
# liveness. A commit touching no apply root is stamped on the next tick, so only a refusal (or a
# loop that keeps failing) lets that age grow — and it ratchets exactly as the 09-14..09-18
# refusal did. Written on EVERY exit through node_exporter's textfile collector (the box's
# node_exporter, scraped as job mgmt-node — argocd/resources/mgmt-metrics/). A PROBE-FAIL exit
# (rc≠0) leaves last-ok-tick alone, so a loop that cannot fetch reads as stale, not as fresh.
TEXTDIR="${MGMT_TEXTFILE_DIR:-/var/lib/node-exporter-textfile}"
emit_metrics() {
  local rc=$1 a r n=0 oldest=0 isref=0 addrs=0 okt=0 pcf=0 tmp astop
  [ -d "$TEXTDIR" ] || return 0
  [ "$rc" = 0 ] && date +%s >"$ADIR/last-ok-tick"
  a="$(cat "$ADIR/applied-rev" 2>/dev/null)"; r="$(cat "$ADIR/refused-rev" 2>/dev/null)"
  [ -n "$r" ] && { isref=1; addrs="$(cat "$ADIR/refused-addresses" 2>/dev/null)"; addrs="${addrs:-0}"; }
  okt="$(cat "$ADIR/last-ok-tick" 2>/dev/null)"; okt="${okt:-0}"
  [ -s "$ADIR/post-check-failed" ] && pcf=1
  hstop=0; [ -s "$ADIR/helm-stopped" ] && hstop=1
  astop=0; [ -s "$ADIR/ansible-stopped" ] && astop=1
  if [ -n "$a" ] && [ -n "${sha:-}" ] && [ "$a" != "$sha" ]; then
    n="$(git -C "$REPO" rev-list --count "$a..$sha" 2>/dev/null)" || n=0
    oldest="$(git -C "$REPO" log --reverse --format=%ct "$a..$sha" 2>/dev/null | sed -n 1p)"
  fi
  tmp="$(mktemp "$TEXTDIR/.mgmt_apply.XXXXXX")" || return 0
  cat >"$tmp" <<PROM
# HELP mgmt_apply_last_ok_tick_timestamp_seconds Last tick of the apply loop that completed its evaluation (any verdict).
# TYPE mgmt_apply_last_ok_tick_timestamp_seconds gauge
mgmt_apply_last_ok_tick_timestamp_seconds ${okt:-0}
# HELP mgmt_apply_refused 1 while master's head is REFUSED and waits for a human apply.
# TYPE mgmt_apply_refused gauge
mgmt_apply_refused $isref
# HELP mgmt_apply_refused_addresses Addresses outside the apply allowlist in the standing refusal (0 = not an allowlist refusal).
# TYPE mgmt_apply_refused_addresses gauge
mgmt_apply_refused_addresses ${addrs:-0}
# HELP mgmt_apply_unapplied_commits Master commits past the last applied baseline.
# TYPE mgmt_apply_unapplied_commits gauge
mgmt_apply_unapplied_commits ${n:-0}
# HELP mgmt_apply_unapplied_oldest_timestamp_seconds Commit time of the oldest master commit past the baseline (0 = none).
# TYPE mgmt_apply_unapplied_oldest_timestamp_seconds gauge
mgmt_apply_unapplied_oldest_timestamp_seconds ${oldest:-0}
# HELP mgmt_apply_post_check_failed 1 while the last Talos config apply's post-apply health check regressed (cleared by the next clean one, or by hand).
# TYPE mgmt_apply_post_check_failed gauge
mgmt_apply_post_check_failed $pcf
# HELP mgmt_apply_helm_stopped 1 while the box's helm applies are STOPPED after a bad verdict (FU-301; cleared by hand: rm \$ADIR/helm-stopped).
# TYPE mgmt_apply_helm_stopped gauge
mgmt_apply_helm_stopped ${hstop:-0}
# HELP mgmt_apply_ansible_stopped 1 while the box's ansible applies are STOPPED after a bad confirm (ADR-152 step 2; cleared by hand: rm \$ADIR/ansible-stopped).
# TYPE mgmt_apply_ansible_stopped gauge
mgmt_apply_ansible_stopped ${astop:-0}
# HELP mgmt_apply_deferred_window 1 while the last tick DEFERRED a plan because a declared window held it (or the window registry was unreadable).
# TYPE mgmt_apply_deferred_window gauge
mgmt_apply_deferred_window $deferred
# HELP mgmt_apply_deferred_windows Live declared windows holding the apply loop at the last tick (0 when unreadable — see the next series).
# TYPE mgmt_apply_deferred_windows gauge
mgmt_apply_deferred_windows $deferred_n
# HELP mgmt_apply_deferred_window_unreadable 1 while the last tick deferred because the declared-window registry could not be read.
# TYPE mgmt_apply_deferred_window_unreadable gauge
mgmt_apply_deferred_window_unreadable $deferred_unreadable
# HELP mgmt_apply_deferred_verdict 1 while the last tick DEFERRED a plan because the box verdict read the cluster DOWN or could not run (FU-302).
# TYPE mgmt_apply_deferred_verdict gauge
mgmt_apply_deferred_verdict $deferred_verdict
# HELP mgmt_apply_errored_unexercised 1 per provider while master's standing refusal is an apply ERROR in <root> and that provider owns a changed address at a version no successful changing apply has run yet (exercised = the last one that did, or unknown).
# TYPE mgmt_apply_errored_unexercised gauge
PROM
  # the last evaluation of each apply_ansible group (mgmt-ansible.sh ans_mark): when, in which mode, what
  # it came to (converged | shadow | applied | refused | stopped) and how many tasks the --check of master
  # would have changed — the shadow read the operator flips a row on
  local af; for af in "$ADIR"/ansible-last-*; do
    [ -s "$af" ] || continue
    awk -F'\t' -v g="${af##*/ansible-last-}" 'NR==1 {
      printf "mgmt_apply_ansible_last_run_timestamp_seconds{group=\"%s\",mode=\"%s\",outcome=\"%s\"} %s\n", g, $2, $3, $1
      printf "mgmt_apply_ansible_would_change{group=\"%s\"} %s\n", g, $4 }' "$af" >>"$tmp.ans"
  done
  if [ -s "$tmp.ans" ]; then
    { echo "# HELP mgmt_apply_ansible_last_run_timestamp_seconds Last evaluation of an apply_ansible group (mgmt-ansible.sh), by mode and outcome."
      echo "# TYPE mgmt_apply_ansible_last_run_timestamp_seconds gauge"
      grep '^mgmt_apply_ansible_last_run' "$tmp.ans"
      echo "# HELP mgmt_apply_ansible_would_change Tasks the last --check of master reported changed for the group (0 = live matched)."
      echo "# TYPE mgmt_apply_ansible_would_change gauge"
      grep '^mgmt_apply_ansible_would_change' "$tmp.ans"; } >>"$tmp"
  fi
  rm -f "$tmp.ans"
  # what holds the box, by name: the stopped runner verb and each window the last tick deferred behind (mgmt-lib.sh)
  mgmt_apply_holders_prom "$ADIR" "$deferred" "$held" >>"$tmp" || true   # its stderr (the marker-cleared line) reaches the journal
  [ -s "$ADIR/apply-unexercised" ] && [ -n "$r" ] && awk -F'\t' '{printf "mgmt_apply_errored_unexercised{root=\"%s\",provider=\"%s\",exercised=\"%s\",locked=\"%s\"} 1\n", $1, $2, $3, $4}' "$ADIR/apply-unexercised" >>"$tmp"
  # what is blocked, by name (mgmt-lib.sh) — appended only when the whole block rendered
  if mgmt_apply_blocked_prom "$ADIR" "$a" "${sha:-}" >"$tmp.blk" 2>/dev/null; then cat "$tmp.blk" >>"$tmp"; fi
  rm -f "$tmp.blk"
  chmod 0644 "$tmp" && mv -f "$tmp" "$TEXTDIR/mgmt_apply.prom"
}

mgmt_post_human_stamp   # a human stamp since the last tick → its `baseline:` success (mgmt-lib.sh)

# The standing-refusal re-read (mgmt-ansible.sh ans_reread) on an IDLE tick — master applied, or the loop
# waiting on a group's re-verifiable refusal at this sha. Never while a declared window holds the loop;
# off the shared lock like the bracket.
reread_idle() {  # [<refused-sha>]
  compgen -G "$ADIR/ansible-reread-*" >/dev/null || return 0
  mgmt_apply_window_gate >/dev/null 2>&1 || { log "re-read: a declared window holds the loop (or its registry is unreadable) — not now"; return 0; }
  local pol; pol="$(mgmt_policy_load "$REPO" "${MGMT_POLICY_REF:-origin/master}")" || { log "re-read: policy unreadable — not now"; return 0; }
  flock -u 9 2>/dev/null || true
  ans_reread "$pol" "$sha" "${1:-}"
  rm -f "$pol"
  # never go on into a span without the shared lock the sentinel and lease loops rely on
  flock -w 600 9 2>/dev/null || { log "PROBE-FAIL: lock busy re-taking it after the re-read — next tick"; exit 1; }
}

if [ -z "$last" ]; then
  log "first run — baseline set at ${sha:0:8}, nothing applied"; stamp "$sha"; exit 0
fi
if [ "$sha" = "$last" ]; then
  # FU-301 — a longhorn chart applied with v1 volumes still on the old engine: START the engine bracket in
  # its OWN unit (mgmt-helm-engines.service, mgmt/scripts/mgmt-helm-engines.sh) and return — the moves can
  # take hours and the apply loop stays a 1-minute tick. Never while a STOP marker stands, never twice
  # (a oneshot that is already active is not restarted). Declared windows gate it inside the unit.
  if [ "${MGMT_SHADOW:-0}" != 1 ] && [ ! -s "$ADIR/helm-stopped" ] && POL="$(mgmt_policy_load "$REPO" "${MGMT_POLICY_REF:-origin/master}")"; then
    if dr="$(helm_lh_drift "$POL" main)" && [ -n "$dr" ]; then
      if _mgmt_unit_active mgmt-helm-engines.service; then log "helm: engines unit running (${dr%%$'\t'*} volume(s) left)"
      else log "helm: ${dr%%$'\t'*} v1 volume(s) off the manager's engine — starting mgmt-helm-engines.service"; _mgmt_unit_start mgmt-helm-engines.service || log "helm: WARN could not start mgmt-helm-engines.service"; fi
    fi
    rm -f "$POL"
  fi
  reread_idle
  log "master at ${sha:0:8} = applied — nothing to do"; exit 0
fi
if [ "$sha" = "$refused" ]; then
  reread_idle "$refused"
  [ -e "$ADIR/refused-rev" ] && { log "master at ${sha:0:8} was REFUSED — waiting for a new commit or a human apply"; exit 0; }
  log "master at ${sha:0:8}: the refusing group re-read clean — running the span on"
fi

[ "${MGMT_SHADOW:-0}" = 1 ] || rm -f "$ADIR/apply-unexercised"   # a new master sha re-judges; the old verdict's attribution goes with it
# … and so does a refusal of an OLDER sha: it said "master's head is refused", and that head is no longer
# master. Without this a tick that ends without a verdict of its own — an apply_split step (no stamp), a
# deferral — left mgmt_apply_refused = 1 with the old reason on the dashboard (2026-12-10: "REFUSED · 4
# addresses" beside a step that had just applied). A refusal of THIS sha is rewritten by refuse() below.
if [ "${MGMT_SHADOW:-0}" != 1 ] && [ -n "$refused" ] && [ "$refused" != "$sha" ]; then
  log "the standing refusal was of ${refused:0:8}, master is ${sha:0:8} — its marker goes, this tick re-judges"
  rm -f "$ADIR/refused-rev" "$ADIR/refused-addresses" "$ADIR/refused-desc" "$ADIR/refused-outside"
fi
POL="$(mgmt_policy_load "$REPO" "${MGMT_POLICY_REF:-origin/master}")" || exit 1  # MGMT_POLICY_REF: a TEST knob only (a branch's policy before it lands) — production reads master
trap 'rc=$?; rm -f "$POL"; emit_metrics $rc' EXIT
# FAIL CLOSED, no stamp (the #1631 third round): a failed diff or classifier read must never look
# like "touches no apply root" — that path STAMPS the sha as applied and the loop would advance its
# baseline past a master push it never classified. `$(…) ||`, never `mapfile < <(…)` (rc discarded).
# The span's surface is EVERY file any commit in it touched (`git log --name-only`), never the
# endpoint diff (2026-09-28, the tofu-image-revert drill #2085/#2086): a bad image tag and its
# revert net to ZERO files between the baseline and master, so the endpoint diff read "touches no
# apply:true root" and this loop STAMPED past a span whose first half had already reached the
# cluster (the apply of the bad tag errored on the rollout wait — "half-applied? human" — and
# the object was updated regardless). The plan is the only honest read of what the cluster holds;
# a span that contained a tofu change plans, whatever its endpoints say.
# Both reads FAIL CLOSED on their own (review round 3 on PR#2087): a failed span read must never
# downgrade to the endpoint diff this comment says cannot be trusted alone — `$(…) ||`, never
# `|| true`, and "empty" is only ever a successful read's answer. The union is what plans.
log_files="$(git -C "$REPO" log --name-only --format= "${last}..${sha}" --)" || { log "PROBE-FAIL: log ${last:0:8}..${sha:0:8} failed — not stamping, next run retries"; exit 1; }
diff_files="$(git -C "$REPO" diff --name-only "$last" "$sha" --)" || { log "PROBE-FAIL: diff ${last:0:8}..${sha:0:8} failed — not stamping, next run retries"; exit 1; }
files_out="$(printf '%s\n%s\n' "$log_files" "$diff_files" | grep . | sort -u || true)"
files=(); [ -n "$files_out" ] && mapfile -t files <<<"$files_out"
roots_out="$(printf '%s\n' "${files[@]}" | mgmt_roots_touched "$POL")" || { log "PROBE-FAIL: classifier failed (policy unreadable) — not stamping, next run retries"; exit 1; }
roots=(); [ -n "$roots_out" ] && mapfile -t roots <<<"$roots_out"
apply_roots=()
for r in "${roots[@]}"; do
  ap="$(mgmt_root_apply "$POL" "$r")" || { log "PROBE-FAIL: apply flag of $r unreadable — not stamping, next run retries"; exit 1; }
  [ "$ap" = true ] && apply_roots+=("$r")
done
# the apply_ansible groups whose paths the span touched (mgmt-ansible.sh) — the same fail-closed read
ans_out="$(printf '%s\n' "${files[@]}" | ans_groups_touched "$POL")" || { log "PROBE-FAIL: apply_ansible classifier failed (policy unreadable) — not stamping, next run retries"; exit 1; }
ans_groups=(); [ -n "$ans_out" ] && mapfile -t ans_groups <<<"$ans_out"
if [ ${#apply_roots[@]} -eq 0 ] && [ ${#ans_groups[@]} -eq 0 ]; then
  log "${last:0:8}..${sha:0:8} touches no apply:true root and no apply_ansible group (${#files[@]} files) — stamping"; stamp "$sha"; exit 0
fi
log "${last:0:8}..${sha:0:8} touches:${apply_roots[*]:+ ${apply_roots[*]}}${ans_groups[*]:+ ansible: ${ans_groups[*]}}"
# which commits of the span wait on this verdict (mgmt_apply_unapplied_commit_timestamp_seconds) — written
# once per span, a report only: a failed read leaves no file and never touches the verdict
if { echo "#${last}..${sha}"; mgmt_unapplied_rows "$REPO" "$POL" "$last" "$sha"; } >"$ADIR/unapplied.tsv.tmp" 2>/dev/null; then
  mv -f "$ADIR/unapplied.tsv.tmp" "$ADIR/unapplied.tsv"
else rm -f "$ADIR/unapplied.tsv.tmp"; fi

# FU-300 — WIP 1 across windows this loop did not open (it opens none), BEFORE anything plans or
# posts: a deferral is not a verdict, so no refusal, no status, no stamp — the next tick re-reads.
# Here, not earlier: a span that touches no apply root stamped above and changes nothing a window
# could be watching. docs/management-box.md §MB3 "Declared windows hold the apply loop".
held="$(mgmt_apply_window_gate)"; wrc=$?
if [ "$wrc" = 2 ]; then
  deferred=1; deferred_n="$(grep -c . <<<"$held")"
  log "DEFERRED ${sha:0:8}: $deferred_n declared window(s) open — $(tr '\n' ';' <<<"$held" | sed 's/;$//; s/;/; /g') — no plan, no apply, no stamp; next tick re-reads"
  exit 0
elif [ "$wrc" != 0 ]; then
  deferred=1; deferred_unreadable=1
  log "PROBE-FAIL: declared-window registry (agent-coordinator/responder-window) unreadable — DEFERRING ${sha:0:8} (an unreadable gate is a no): no plan, no stamp; next run retries"
  exit 1
fi

# FU-302 — the box's OWN verdict on the cluster, read without Prometheus (mgmt-verdict.sh): an apply
# onto a cluster the box reads as DOWN waits, like a window — a deferral, not a verdict on the commit.
# docs/management-box.md §"The box verdict".
vj="$(mgmt_verdict 2>"$ADIR/verdict.err")"; vrc=$?
vwhy="$(jq -r '.reasons | join("; ")' <<<"$vj" 2>/dev/null)"
case "$vrc" in
  0|2) log "box verdict: $(mgmt_verdict_name "$vrc")${vwhy:+ — $vwhy}" ;;
  3) deferred_verdict=1
     log "DEFERRED ${sha:0:8}: the box verdict reads the cluster DOWN — $vwhy — no plan, no apply, no stamp; next tick re-reads"
     exit 0 ;;
  *) deferred_verdict=1
     log "PROBE-FAIL: the box verdict could not run (rc $vrc: $(tail -1 "$ADIR/verdict.err" 2>/dev/null)) — DEFERRING ${sha:0:8} (an unreadable gate is a no); next run retries"
     exit 1 ;;
esac

hits="$(mgmt_stage1 "$POL" "$REPO" "$last" "$sha")" || { log "PROBE-FAIL: stage 1 could not run (policy unreadable) — not applying, not stamping; next run retries"; exit 1; }
# The provider-pin shape (ADR-131 amended 2026-09-27) is ADMITTED on a master span exactly as on a
# PR head: stage 1 prints an `admitted` line for a lockfile / versions.tf diff that is only version,
# constraint and hash lines (mgmt_provider_pin_shape), and the sentinel separates those from the
# hits (mgmt-sentinel.sh). This loop did not — an admitted line read as a hit, so EVERY master after
# an auto-merged provider bump was refused ("stage 1: admitted on master diff — human apply";
# 2026-09-28: #2075's merge parked #2077/#2079/#2080 and everything after, until a human apply).
# The PR-time sentinel already required the pin head to plan EMPTY merged onto master; here the
# plan below and the apply allowlist are the gate — a provider whose schema moves an address
# outside the allowlist refuses like any other change, and `init` (every run, #2045) verifies the
# new provider against the lockfile's hashes and the registry's signature before anything plans.
admitted="$(grep $'^admitted\t' <<<"$hits" || true)"; hits="$(grep -v $'^admitted\t' <<<"$hits" || true)"
[ -n "$admitted" ] && log "provider-pin master diff — stage 1 admitted: $(awk -F'\t' '{printf "%s ", $2}' <<<"$admitted")"
if [ -n "$hits" ]; then
  first="$(head -1 <<<"$hits")"; rule="${first%%$'\t'*}"
  refuse "$sha" "stage 1: $rule on master diff — human apply" "$hits"; exit 0
fi

git -C "$REPO" reset --hard --quiet "$sha" || { log "PROBE-FAIL: reset to $sha failed"; exit 1; }
for root in "${apply_roots[@]}"; do
  rel="$(mgmt_root_dir "$POL" "$root")" && [ -n "$rel" ] && [ "$rel" != null ] || { refuse "$sha" "$root: dir unreadable from the policy — human"; exit 0; }
  out="$ADIR/plan-$root.bin"; rm -f "$out" "$out.log" "$out.planned" "$out.outputs"
  mgmt_plan_root "$REPO" "$POL" "$root" "$out" true; rc=$?
  if [ $rc = 1 ]; then refuse "$sha" "$root: plan errored — see the box journal" "$(tail -5 "$out.log")"; exit 0; fi
  if ! changes="$(mgmt_plan_changes "$REPO" "$POL" "$root" "$out")"; then refuse "$sha" "$root: plan summary failed — see the box journal"; exit 0; fi
  # An OUTPUT-ONLY plan is rc=2 with zero resource changes — legitimate, not the silent zero
  # #1629 ruled on (#1774, the `node_install_targets` output). It must still be APPLIED: outputs
  # live in the state, so an unapplied one leaves the drift belt (mgmt-probe's plan → rc 2)
  # alarming on main forever. No address is touched, so the apply allowlist has nothing to judge
  # and the apply changes no infrastructure ("save these new output values … without changing any
  # real infrastructure").
  plan_tally
  if [ $rc = 2 ] && [ -z "$changes" ] && [ -z "$outs" ]; then refuse "$sha" "$root: plan exit 2 but an empty summary — inconsistent, human"; exit 0; fi
  if [ -z "$changes" ] && [ -z "$outs" ]; then log "$root: no changes"; continue; fi
  # Non-Talos VM recreates (mgmt-runner.sh): admitted only when EVERYTHING else in the plan is the box's
  # anyway (mgmt_runner_admit — a pending helm release does not stand it down). The rest is applied by
  # the following unscoped ticks, after the last VM.
  # Rows all `off` → not read at all: the loop is byte-for-byte the old one.
  rlive="$(mgmt_runner_live "$POL" "$root")" || rlive=unreadable
  if [ -n "$changes" ] && [ "$rlive" != 0 ]; then
    [ "$rlive" = unreadable ] && { refuse "$sha" "$root: apply_vm_recreate unreadable — human apply"; exit 0; }
    rcand="$(mgmt_runner_candidates "$POL" "$root" "$out")" || { refuse "$sha" "$root: VM recreate candidates unreadable (plan JSON or apply_vm_recreate) — human apply"; exit 0; }
    ract="$(awk -F'\t' '$4 == "on" || $4 == "shadow"' <<<"$rcand")"
    if [ -n "$ract" ]; then
      rwhy="$(printf '%s\n' "$changes" | mgmt_runner_admit "$POL" "$root" "$out" "$ract")"; arc=$?
      [ $arc = 2 ] && { refuse "$sha" "$root: $rwhy — human apply"; exit 0; }
      if [ $arc = 0 ]; then
        runner_bracket "$POL" "$root" "$sha" "$rel" "$ract"; brc=$?
        case "$brc" in
          0|3) exit 0 ;;     # one VM recreated (no stamp — the next tick re-plans) / REFUSED
          1) exit 1 ;;       # PROBE-FAIL
        esac                 # 4: not taken (shadow) — the ordinary path below refuses the seed file as before
      else
        log "$root: VM recreate pending ($(cut -f2 <<<"$ract" | tr '\n' ' ' | sed 's/ $//')) but the rest of the plan is not the box's alone ($rwhy) — the ordinary path decides"
      fi
    fi
  fi
  # apply_split: a step whose Talos post-check regressed HALTS the sequence — the helm release it left for
  # the next tick must not follow five minutes later. Stands while the marker does and no stamp moved the
  # baseline; a human clears it: rm $ADIR/post-check-failed $ADIR/refused-rev.
  if [ -n "$changes" ] && [ -s "$ADIR/post-check-failed" ] && [ "$(cat "$ADIR/split-halted-$root" 2>/dev/null)" = "$last" ]; then
    refuse "$sha" "$root: split halted — the previous step's post-check regressed — human" "$(cat "$ADIR/post-check-failed")"; exit 0
  fi
  step=""; step_waits=""
  while :; do   # the gates — once over master's plan, once more over an apply_split step's scoped plan
    if [ -n "$changes" ]; then
      outside="$(printf '%s\n' "$changes" | mgmt_apply_allowed "$POL" "$root" whole)" || { refuse "$sha" "$root: apply allowlist unreadable — human apply"; exit 0; }
      if [ -n "$outside" ]; then
        n=$(wc -l <<<"$outside")
        refuse "$sha" "$root: $n address(es) outside the apply allowlist — human apply" "$outside"; exit 0
      fi
      # Inside the allowlist is not enough for a Talos config apply: the PRECONDITION (no_reboot,
      # in-place, a worker unless apply_controlplane_config) — mgmt_talos_gate, §MB3.
      thits="$(mgmt_talos_gate "$POL" "$root" "$out")" || { refuse "$sha" "$root: Talos precondition unreadable — human apply"; exit 0; }
      if [ -n "$thits" ]; then
        trule="$(head -1 <<<"$thits" | cut -f1)"; n=$(wc -l <<<"$thits")
        refuse "$sha" "$root: $trule — $n Talos config change(s) fail the auto-apply precondition — human apply" "$thits"; exit 0
      fi
    fi
    # FU-301 — a helm_release change: the gate, the STOP marker, then (below) the bracket.
    helm_n=0; [ -s "$out.helm" ] && helm_n=$(grep -c . "$out.helm")
    if [ "$helm_n" -gt 0 ]; then
      hhits="$(printf '%s\n' "$changes" | mgmt_helm_gate "$POL" "$root" "$out")" || { refuse "$sha" "$root: helm precondition unreadable — human apply"; exit 0; }
      if [ -n "$hhits" ]; then
        # apply_split: the only hit is `helm-not-alone` → this tick takes ONE step (split_plan) and its scoped
        # plan goes round these same gates once more. Switch absent/off, or any other helm rule → refused below.
        if [ -z "$step" ] && sdec="$(printf '%s\n' "$changes" | mgmt_split_step "$hhits" "$out.helm")"; then
          ssw="$(mgmt_root_split "$POL" "$root")" || { refuse "$sha" "$root: apply_split unreadable — human apply"; exit 0; }
          if [ "$ssw" = on ]; then split_plan "$sdec" || exit 0; continue; fi
        fi
        refuse "$sha" "$root: $(head -1 <<<"$hhits" | cut -f1) — the helm change fails the auto-apply precondition — human apply" "$hhits"; exit 0
      fi
      if [ -s "$ADIR/helm-stopped" ]; then
        refuse "$sha" "$root: helm applies STOPPED since a bad verdict ($(cut -f2,3 "$ADIR/helm-stopped" | tr '\t' ' ')) — a human reads the record, then rm $ADIR/helm-stopped"; exit 0
      fi
    fi
    break
  done
  # Talos config applies ride the post-apply health gate; nothing else in the residue does.
  talos_n=0; [ -s "$out.talos" ] && talos_n=$(grep -c . "$out.talos")
  log "$root: +$a ~$c -$d ${rs}${osuf} — all inside the apply allowlist"
  [ -n "$changes" ] && printf '%s\n' "$changes" | sed 's/^/    /'
  [ -n "$outs" ] && printf '%s\n' "$outs" | sed 's/^/    output /'
  adesc="+$a ~$c -$d${osuf} applied by the management box"; hstep=""
  if [ -n "$step" ]; then adesc="step applied (+$a ~$c -$d${osuf}), $step_waits waits for the next tick"; hstep=" — a step, $step_waits waits for the next tick"; fi
  if [ "${MGMT_SHADOW:-0}" = 1 ]; then
    tsuf=""; [ "$talos_n" -gt 0 ] && tsuf=" ($talos_n Talos config apply(s) — health baseline + post-check)"
    [ "$helm_n" -gt 0 ] && tsuf=" ($(cut -f1,5,6 "$out.helm" | tr '\t' ' ') — helm preflight + window + lease + evidence + verdict)"
    [ -n "$step" ] && tsuf="$tsuf — an apply_split step: $step_waits excluded, left for the next tick; no stamp"
    log "[shadow] would apply $root now$tsuf"; continue
  fi
  # The health BASELINE, before any Talos config apply (the /maintenance-window `open`, unattended).
  # An unreadable one is not a refusal — it is a probe failure: no apply, no stamp, the next tick
  # retries (a check that measured nothing must never be the "before" of a comparison).
  hbase="$ADIR/health-baseline.json"; rm -f "$hbase"; vbase=""
  if [ "$talos_n" -gt 0 ]; then
    # The verdict's baseline, fresh (the gate's read above is a plan old): the post-check ANDs it.
    vbase=0; mgmt_verdict >"$ADIR/verdict-baseline.json" 2>/dev/null || vbase=$?
    if [ "$(mgmt_verdict_rank "$vbase")" -ge 2 ]; then
      log "PROBE-FAIL: box verdict $(mgmt_verdict_name "$vbase") before $talos_n Talos config apply(s) — not applying, not stamping; next run retries"; exit 1
    fi
    if ! mgmt_health snapshot >"$hbase" 2>"$hbase.err"; then
      log "PROBE-FAIL: health baseline unreadable before $talos_n Talos config apply(s) — not applying, not stamping; next run retries"
      sed 's/^/    /' "$hbase.err"; exit 1
    fi
    log "$root: health baseline taken ($(jq -r '"alerts=\(.alerts|length) up=\(.up) pods_bad=\(.pods_bad) cilium_have=\(.cilium_have) nodes=\(.nodes)"' "$hbase"); box verdict $(mgmt_verdict_name "$vbase"))"
  fi
  # FU-301 — the helm bracket's first half: preflight refusals, then window + lease + evidence. A
  # preflight REFUSAL waits for a new commit or a human (refused-rev: a failed restore point must not
  # re-run a backup every tick); an unreadable read is a PROBE-FAIL the next tick retries.
  hdir=""; horder=""
  if [ "$helm_n" -gt 0 ]; then
    IFS=$'\t' read -r haddr _ hrel hns hfrom hto _ <"$out.helm"; hname="${haddr#helm_release.}"
    hrow="$(mgmt_helm_row "$POL" "$root" "$haddr")" && [ -n "$hrow" ] || { refuse "$sha" "$root: apply_helm row for $haddr unreadable — human apply"; exit 0; }
    hcap="$(jq -r '.cap_min // 120' <<<"$hrow")"; horder="$(jq -r '(.engine_order // []) | join(",")' <<<"$hrow")"
    # the row's `require_ok` (box-verdict checks that must read ok before AND after) and its `mode`:
    # shadow = the gate and every preflight READ run, then the release is refused to a human as it was
    # before it had a row — nothing written to the cluster, no window, no lease, no apply
    hreq="$(jq -r '(.require_ok // []) | join(",")' <<<"$hrow")"
    hmode="$(mgmt_helm_row_mode "$hrow")" || { refuse "$sha" "$root: apply_helm row for $haddr has an unknown mode — human apply"; exit 0; }
    hro=0; [ "$hmode" = shadow ] && hro=1
    hdir="$HELM_EVIDENCE_ROOT/$(date -u +%Y%m%dT%H%M%SZ)-box-$hrel-$hto"
    # The long half (a longhorn restore point can take an hour) runs WITHOUT the loops' shared lock, so
    # the sentinel and the lease loop keep their cadence; the saved plan is the guard — tofu refuses
    # it if the state serial moved meanwhile. The unit itself is a oneshot: no second apply tick.
    flock -u 9
    pre="$(HELM_PREFLIGHT_READONLY=$hro helm_preflight "$hname" "$hrel" "$hns" "$hdir/preflight" "$hto" "$hreq")"; prc=$?
    flock -w 600 9 || { log "PROBE-FAIL: lock busy for 10 min after the helm preflight"; exit 1; }
    if [ "$prc" = 1 ]; then log "PROBE-FAIL: helm preflight could not read: $pre — not applying, not stamping; next run retries"; exit 1; fi
    if [ "$prc" = 2 ]; then refuse "$sha" "$root: helm preflight refused $haddr: $(head -1 <<<"$pre" | cut -f1) — human" "$pre"; exit 0; fi
    log "$root: helm preflight clean for $haddr ($hfrom → $hto)"
    if [ "$hmode" = shadow ]; then
      refuse "$sha" "$root: helm-shadow — $haddr $hfrom → $hto passed the gate and the preflight reads; its apply_helm row is mode: shadow, so the box does not apply it — human apply, or flip the row"; exit 0
    fi
    helm_begin "$hdir" "$hname" "$hrel" "$hns" "$sha" "$hfrom" "$hto" "$hcap" apply 0 "$hreq" \
      || { log "PROBE-FAIL: helm bracket could not begin — not applying, not stamping; next run retries"; exit 1; }
  fi
  # ⚠ a saved plan does NOT carry the -state= override (found on the box, 2026-09-13: apply read
  # the default path, an empty state, "Saved plan does not match the given state") — repeat it.
  stateargs=""; [ -f "$REPO/$rel/backend.tf" ] || stateargs="-state=$MGMT_STATE_DIR/$root/terraform.tfstate"
  # shellcheck disable=SC2086
  if ( cd "$REPO" && tofu -chdir="$rel" apply -no-color -input=false $stateargs "$out" ) >"$out.apply.log" 2>&1; then
    log "$root: APPLIED (+$a ~$c -$d${osuf})"
    # the providers this apply EXERCISED (their create/update/delete code ran) — see mgmt_unexercised
    if [ -n "$changes" ] && locks="$(mgmt_lock_versions "$REPO/$rel/.terraform.lock.hcl")"; then
      printf '%s\n' "$locks" >"$ADIR/locks.tmp"; printf '%s\n' "$changes" >"$ADIR/changes.tmp"
      mgmt_record_exercised "$ADIR/locks.tmp" "$ADIR/exercised-$root.tsv" "$ADIR/changes.tmp" || log "$root: WARN could not record the exercised provider versions"
    fi
    # A dated, verified snapshot of the state this apply just wrote (docs/tofu-state.md
    # §Snapshots). Still inside this loop's lock (fd 9), hence --lock-held. A failed snapshot is
    # logged, never allowed to turn a successful apply into a refusal.
    snap="${MGMT_SNAPSHOT:-/var/lib/homelab/mgmt/scripts/mgmt-state-snapshot.sh}"
    if [ -x "$snap" ]; then "$snap" --lock-held "$root" || log "$root: WARN snapshot failed — the apply itself succeeded"; fi
    # main's state now holds the talosconfig this apply rendered (its endpoint list = the control
    # planes as declared): rewrite the box's own copy from it, so the copy cannot outlive a
    # control-plane change (2026-12-09). Fail-soft by contract — it always returns 0.
    [ "$root" = main ] && mgmt_refresh_talosconfig "$REPO/$rel" "$MGMT_STATE_DIR/$root/terraform.tfstate"
    if [ -n "$hdir" ]; then
      # the bracket's second half, off the lock (the settle alone is minutes). Forward only: the sha is
      # stamped below either way, because the apply HAPPENED.
      flock -u 9
      if helm_end "$hdir" 0 "$horder"; then
        mgmt_post_status "$sha" "$CTX" success "$root: $haddr $hfrom → $hto applied by the management box · helm verdict clean$hstep"
      else
        mgmt_post_status "$sha" "$CTX" failure "$root: $haddr $hfrom → $hto applied, STOPPED on the verdict: $(tr '\n' ';' <"$hdir/verdict.txt" | sed 's/;$//; s/;/; /g' | head -c 300)"
      fi
      flock -w 600 9 || log "WARN: lock busy re-taking it after the helm verdict"
    elif [ "$talos_n" -gt 0 ]; then
      # The post-apply health gate. A regression reports — status failure naming it, the
      # post-check-failed marker (→ mgmt_apply_post_check_failed → MgmtApplyPostCheckFailed) — and
      # does NOT revert (FU-273: default forward; a revert is a human commit). The apply HAPPENED,
      # so the sha is still stamped below.
      # The nodes this plan configured ride along: their own consequence-class alerts are the apply's
      # fallout, any other node's are a regression (mgmt_post_check, `compare --node`).
      if regress="$(mgmt_post_check "$hbase" "$vbase" "$(mgmt_talos_nodes "$out")")"; then
        rm -f "$ADIR/post-check-failed"
        mgmt_post_status "$sha" "$CTX" success "$root: $adesc · post-check clean"
      else
        log "$root: POST-CHECK REGRESSED after $talos_n Talos config apply(s):"; printf '%s\n' "$regress" | sed 's/^/    /'
        printf '%s\t%s\n' "$sha" "$(printf '%s' "$regress" | tr '\n' ';')" >"$ADIR/post-check-failed"
        [ -n "$step" ] && printf '%s' "$last" >"$ADIR/split-halted-$root"   # the rest of the split waits for a human
        mgmt_post_status "$sha" "$CTX" failure "$root: applied, POST-CHECK regressed: $(printf '%s' "$regress" | tr '\n' ';' | sed 's/;/; /g')"
      fi
    else
      mgmt_post_status "$sha" "$CTX" success "$root: $adesc"
    fi
    # apply_split: a step never stamps and ends the tick — the next one re-plans master from scratch (the
    # next step, or the last, unscoped apply, which stamps). Its bracket's verdict is already posted above.
    if [ -n "$step" ]; then log "$root: split step done — NOT stamping; $step_waits waits for the next tick's plan of master"; exit 0; fi
  else
    tail -5 "$out.apply.log" | sed 's/^/    /'
    # FU-301: an errored helm apply still gets its record and its STOP (never a retry) — the refusal
    # below says "half-applied? human", the marker keeps every later helm apply out until one reads it
    if [ -n "$hdir" ]; then flock -u 9; helm_end "$hdir" 1 "$horder" || true; flock -w 600 9 || true; fi
    # Was a provider in this apply NEW to applies? (S9 #1988) — the attribution the revert chain
    # keys on. Unreadable lock, or no record yet (a box that has not completed a changing apply
    # since this landed — seed it by hand, §MB3), = no attribution: never a guessed one.
    unex=""
    if [ -n "$changes" ] && [ -f "$ADIR/exercised-$root.tsv" ] && locks="$(mgmt_lock_versions "$REPO/$rel/.terraform.lock.hcl")"; then
      printf '%s\n' "$locks" >"$ADIR/locks.tmp"; printf '%s\n' "$changes" >"$ADIR/changes.tmp"
      unex="$(mgmt_unexercised "$ADIR/locks.tmp" "$ADIR/exercised-$root.tsv" "$ADIR/changes.tmp")" || unex=""
    fi
    if [ -n "$unex" ]; then
      awk -F'\t' -v r="$root" '{printf "%s\t%s\t%s\t%s\n", r, $1, $2, $3}' <<<"$unex" >"$ADIR/apply-unexercised"
      refuse "$sha" "$root: apply errored on a provider no apply had run yet: $(awk -F'\t' '{printf "%s%s %s→%s", (NR>1?", ":""), $1, $2, $3}' <<<"$unex") — see the box journal (half-applied? human)"; exit 0
    fi
    refuse "$sha" "$root: apply errored — see the box journal (half-applied? human)"; exit 0
  fi
done
# ADR-152 step 2 — the ansible groups, after the roots, one bracket each (mgmt-ansible.sh). The runs take
# minutes and touch no tofu state, so they run OFF the loops' shared lock (the sentinel and the lease
# loop keep their cadence); the oneshot unit serialises apply ticks by itself.
for g in "${ans_groups[@]}"; do
  flock -u 9 2>/dev/null || true
  ans_bracket "$POL" "$g" "$sha" "$last"; arc=$?
  flock -w 600 9 2>/dev/null || log "WARN: lock busy re-taking it after the ansible bracket"
  case "$arc" in
    0|2) ;;                    # done / STOPPED (the apply happened — the sha is stamped, the marker refuses the next)
    3) exit 0 ;;               # REFUSED — refuse() wrote refused-rev and the status
    *) exit 1 ;;               # PROBE-FAIL — nothing changed, no stamp; the next tick retries
  esac
done
[ "${MGMT_SHADOW:-0}" = 1 ] || { stamp "$sha"; date +%s >"$ADIR/last-run"; }
log "done"
