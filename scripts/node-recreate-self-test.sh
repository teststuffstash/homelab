#!/usr/bin/env bash
# Self-test for `scripts/node-maintenance.sh recreate` / `recreate-config` — no cluster, no box, no
# hypervisor.
#
# Fake `kubectl`, `talosctl` and `curl` on PATH answer from a state dir; stub mgmt-tf /
# maintenance-window / seat-window scripts stand in for the box and the window, and the acting
# sub-verbs (down / up / verify) are a stub too (NM_SELF) — they are node-maintenance's existing
# verbs, not what is under test. The declaration is the real one (tofu/variables.tf: wk-02 and
# wk-04 workers, cp-01 a control plane, hp-01 not a VM). The cases pin what the verb exists for:
# every refusal lands BEFORE a window opens or a node is touched, the plan must be exactly the
# named VM's recreate, a failure after acting leaves the window open, and the maintenance-mode
# config never reaches the output or outlives the call.
#
#   devbox run node-recreate-self-test
set -uo pipefail

ROOT="${DEVBOX_PROJECT_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
SUT="$ROOT/scripts/node-maintenance.sh"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fails=0
ok()  { echo "  ok $*"; }
bad() { echo "  FAIL $*"; fails=$((fails + 1)); }
mkdir -p "$TMP/bin" "$TMP/state" "$TMP/tmp"
export FAKE="$TMP/state"

cat > "$TMP/bin/kubectl" <<'EOF'
#!/usr/bin/env bash
a=" $* "
case "$a" in
  *" get node "*jsonpath*) cat "$FAKE/ready" 2>/dev/null || true ;;
  *" get node "*"-o json"*)
    [ -f "$FAKE/node-unreadable" ] && exit 1
    if [ -f "$FAKE/cp-label" ]; then echo '{"metadata":{"labels":{"node-role.kubernetes.io/control-plane":""}}}'
    else echo '{"metadata":{"labels":{"kubernetes.io/os":"linux"}}}'; fi ;;
  *" get replicas.longhorn.io -o name "*) [ -f "$FAKE/lh-fail" ] && exit 1; exit 0 ;;
  *" get volumes.longhorn.io -o json "*)  cat "$FAKE/volumes.json" ;;
  *" get replicas.longhorn.io -o json "*) cat "$FAKE/replicas.json" ;;
  *" get nodes.longhorn.io "*) cat "$FAKE/lh-node.json" 2>/dev/null || true ;;
  *) echo "fake kubectl: unexpected $*" >&2; exit 1 ;;
esac
EOF
cat > "$TMP/bin/talosctl" <<'EOF'
#!/usr/bin/env bash
a=" $* "
case "$a" in
  *" get disks --insecure "*) echo "talosctl probe $*" >> "$FAKE/calls"; [ -f "$FAKE/maintenance" ] ;;
  *" validate "*) exit "$(cat "$FAKE/validate-rc" 2>/dev/null || echo 0)" ;;
  *" apply-config "*)
    f=""; while [ $# -gt 0 ]; do [ "$1" = -f ] && f="$2"; shift; done
    echo "talosctl apply-config" >> "$FAKE/calls"
    # What the node would have received, and how the file was held while it existed.
    printf '%s\n' "$f" > "$FAKE/applied-path"
    stat -c '%a' "$f" > "$FAKE/applied-mode"; stat -c '%a' "$(dirname "$f")" > "$FAKE/applied-dirmode"
    cp "$f" "$FAKE/applied-copy"
    [ "$(cat "$FAKE/apply-config-rc" 2>/dev/null || echo 0)" = 0 ] || exit 1
    rm -f "$FAKE/maintenance"; echo True > "$FAKE/ready" ;;
  *) echo "fake talosctl: unexpected $*" >&2; exit 1 ;;
esac
EOF
cat > "$TMP/bin/curl" <<'EOF'
#!/usr/bin/env bash
q=""; while [ $# -gt 0 ]; do [ "$1" = --data-urlencode ] && q="$2"; shift; done
echo "$q" >> "$FAKE/prom-queries"
case "$(cat "$FAKE/pool" 2>/dev/null)" in
  fail) exit 7 ;;
  none) printf '{"status":"success","data":{"result":[]}}\n' ;;
  *) printf '{"status":"success","data":{"result":[{"metric":{},"value":[0,"%s"]}]}}\n' "$(cat "$FAKE/pool")" ;;
esac
EOF
chmod +x "$TMP/bin/kubectl" "$TMP/bin/talosctl" "$TMP/bin/curl"

cat > "$TMP/mgmt-tf" <<'EOF'
#!/usr/bin/env bash
case "$1" in
  summary) echo "mgmt-tf summary $2" >> "$FAKE/calls"
           [ -f "$FAKE/summary" ] || exit 1; echo "noise from the box"; printf 'MGMT_SUMMARY %s\r\n' "$(cat "$FAKE/summary")" ;;
  apply)   echo "mgmt-tf apply $2 yes=${MGMT_YES:-}" >> "$FAKE/calls"
           rc="$(cat "$FAKE/apply-rc" 2>/dev/null || echo 0)"; [ "$rc" = 0 ] || exit "$rc"
           # The fresh VM: tofu's own config apply brings it Ready, or it waits in maintenance mode.
           if [ "$(cat "$FAKE/after-apply" 2>/dev/null)" = maintenance ]; then touch "$FAKE/maintenance"; else echo True > "$FAKE/ready"; fi ;;
  console) echo "mgmt-tf console ref=${MGMT_REF:-unset} expr=$(cat)" >> "$FAKE/calls"
           [ -f "$FAKE/console-fail" ] && { echo "mgmt-tf: lock busy" >&2; exit 1; }
           printf '<<EOT\nversion: v1alpha1\nmachine:\n  type: %s\n  token: SECRET-TOKEN\nEOT\n' "$(cat "$FAKE/console-type" 2>/dev/null || echo worker)" ;;
esac
EOF
cat > "$TMP/maint" <<'EOF'
#!/usr/bin/env bash
echo "maint $*" >> "$FAKE/calls"
case "$1" in
  open) printf '== baseline ==\n  maintenance-window slot: w-1 — pass --id\n' ;;
  check) exit "$(cat "$FAKE/check-rc" 2>/dev/null || echo 0)" ;;
  close) exit 0 ;;
esac
EOF
cat > "$TMP/seatwin" <<'EOF'
#!/usr/bin/env bash
if [ -f "$FAKE/live-window" ]; then echo "  w-9  seat  node=wk-01"; else echo "no live seat window"; fi
EOF
cat > "$TMP/nm" <<'EOF'
#!/usr/bin/env bash
echo "nm $*" >> "$FAKE/calls"
case "$1" in
  down)   rc="$(cat "$FAKE/down-rc" 2>/dev/null || echo 0)"
          [ "$rc" = 0 ] && [ ! -f "$FAKE/down-stays-ready" ] && echo False > "$FAKE/ready"; exit "$rc" ;;
  up)     exit "$(cat "$FAKE/up-rc" 2>/dev/null || echo 0)" ;;
  verify) exit "$(cat "$FAKE/verify-rc" 2>/dev/null || echo 0)" ;;
esac
EOF
chmod +x "$TMP/mgmt-tf" "$TMP/maint" "$TMP/seatwin" "$TMP/nm"
: > "$TMP/kubeconfig"

reset() {
  rm -rf "${FAKE:?}"/* "$TMP/tmp"/* "$TMP/evidence"
  echo True > "$FAKE/ready"                    # a healthy worker before anything acts
  echo 56.66 > "$FAKE/pool"
  echo '{"items":[]}' > "$FAKE/volumes.json"; echo '{"items":[]}' > "$FAKE/replicas.json"
  echo '{"spec":{"disks":{}}}' > "$FAKE/lh-node.json"
}
run_sut() { # <expected rc> <name> <args…>
  local want="$1" name="$2"; shift 2
  PATH="$TMP/bin:$PATH" TMPDIR="$TMP/tmp" RECREATE_POLL=1 RECREATE_BOOT_WAIT="${BW:-3}" VERIFY_TIMEOUT=0 COMPARE_SETTLE=0 \
    MGMT_TF="$TMP/mgmt-tf" MAINT_WINDOW="$TMP/maint" SEAT_WINDOW="$TMP/seatwin" NM_SELF="$TMP/nm" KUBECONFIG="$TMP/kubeconfig" \
    RECREATE_EVIDENCE_DIR="$TMP/evidence" NM_PROM=http://prom.invalid SILENCE=0 \
    bash "$SUT" "$@" > "$TMP/out" 2>&1
  local rc=$?
  if [ "$rc" = "$want" ]; then ok "$name (rc=$rc)"; else bad "$name: rc=$rc, want $want"; sed 's/^/      /' "$TMP/out"; fi
}
called() { grep -qF -- "$1" "$FAKE/calls" 2>/dev/null; }
first()  { grep -n -m1 -F -- "$1" "$FAKE/calls" | cut -d: -f1; }
untouched() { # <what> — a refusal: no window, no sub-verb, no apply
  if called 'maint open' || called 'nm ' || called 'mgmt-tf apply'; then bad "$1: something was touched: $(tr '\n' ';' < "$FAKE/calls")"
  else ok "$1: no window, no sub-verb, no apply"; fi
}

# Plan summaries, in mgmt-tf's `summary` shape (address, type, actions; `name` on VMs only).
vm()  { jq -nc --arg n "$1" --argjson a "$2" --arg r "${3:-node}" '{type:"proxmox_virtual_environment_vm", address:("proxmox_virtual_environment_vm." + $r + "[\"" + $n + "\"]"), name:$n, actions:$a}'; }
cfg() { jq -nc --arg n "$1" --argjson a "$2" --arg r "${3:-node}" '{type:"talos_machine_configuration_apply", address:("talos_machine_configuration_apply." + $r + "[\"" + $n + "\"]"), actions:$a}'; }
summary() { jq -nc --argjson c "$1" --arg sha "${PLAN_SHA-abc1234}" '{plan_id:"p", plan_ref:"origin/master", plan_sha:$sha, scoped:true, changes:$c}' > "$FAKE/summary"; }
REPL='["delete","create"]'
shape_a() { summary "[$(vm "${1:-wk-02}" "$REPL" "${2:-node}"), $(cfg "${1:-wk-02}" "$REPL")]"; }   # -replace on both
shape_b() { summary "[$(vm wk-02 "$REPL")]"; echo maintenance > "$FAKE/after-apply"; }              # -exclude: the VM alone

echo "== refusals from the declaration (no cluster read needed)"
reset; shape_a cp-01
run_sut 3 "a control plane is refused" recreate cp-01 p
grep -q 'controlplane' "$TMP/out" && ok "said it is a control plane" || bad "no reason given"
called 'mgmt-tf summary' && bad "read the plan for a control plane" || ok "refused before the plan was even read"
untouched "control plane"
reset; shape_a hp-01
run_sut 3 "a metal node (not in var.nodes) is refused" recreate hp-01 p
untouched "metal node"
reset; shape_a
run_sut 64 "a flag where the plan id belongs is usage" recreate wk-02 -replace=x
run_sut 64 "no plan id is usage" recreate wk-02

echo "== refusals from live state"
reset; shape_a; touch "$FAKE/cp-label"
run_sut 3 "a declared worker carrying the control-plane label is refused" recreate wk-02 p
untouched "control-plane label"
reset; shape_a; touch "$FAKE/node-unreadable"
run_sut 3 "an unreadable Node is refused" recreate wk-02 p
reset; shape_a; touch "$FAKE/live-window"
run_sut 3 "another live window is refused" recreate wk-02 p
untouched "live window"

echo "== plan scope"
reset; shape_a wk-01
run_sut 3 "a plan replacing the OTHER VM" recreate wk-02 p
grep -q 'wk-01' "$TMP/out" && ok "named the VM it found" || bad "no scope reason"
untouched "other VM"
reset; summary "[$(vm wk-02 "$REPL"), $(vm wk-01 '["update"]'), $(cfg wk-02 "$REPL")]"
run_sut 3 "a second VM in the plan, even updated in place" recreate wk-02 p
untouched "second VM"
reset; summary "[$(vm wk-02 "$REPL"), $(vm wk-04 "$REPL" nx02_node), $(cfg wk-02 "$REPL")]"
run_sut 3 "two VM replaces" recreate wk-02 p
reset; summary "[$(vm wk-02 '["update"]'), $(cfg wk-02 '["update"]')]"
run_sut 3 "an in-place VM update is not a recreate" recreate wk-02 p
reset; summary "[$(cfg wk-02 '["update"]')]"
run_sut 3 "no VM change at all" recreate wk-02 p
reset
run_sut 3 "an unreadable plan summary" recreate wk-02 p
reset; summary "[$(vm wk-02 "$REPL"), $(cfg wk-02 "$REPL"), $(cfg hp-01 '["update"]' metal)]"
run_sut 3 "a change keyed to another node" recreate wk-02 p
grep -qF 'talos_machine_configuration_apply.metal["hp-01"]=update' "$TMP/out" && ok "named the foreign change" || bad "foreign change not named"
untouched "foreign change"
reset; summary "[$(vm wk-02 "$REPL"), $(cfg wk-02 "$REPL"), {\"type\":\"helm_release\",\"address\":\"helm_release.cilium\",\"actions\":[\"update\"]}]"
run_sut 3 "an unkeyed change (a helm release)" recreate wk-02 p
reset; summary "[$(vm wk-02 "$REPL"), $(cfg wk-02 '["update"]')]"
run_sut 3 "the VM's config apply updated in place, not replaced" recreate wk-02 p
grep -q -- '-replace' "$TMP/out" && ok "said how to plan it" || bad "no advice"
untouched "config update-only"
reset; summary "[$(vm wk-02 "$REPL"), $(cfg wk-02 "$REPL"), {\"type\":\"proxmox_virtual_environment_download_file\",\"address\":\"proxmox_virtual_environment_download_file.talos[0]\",\"actions\":[\"create\"]}]"
run_sut 3 "an image file change is refused by default" recreate wk-02 p
RECREATE_ALLOW='^proxmox_virtual_environment_download_file\.' DRY=1 run_sut 0 "RECREATE_ALLOW admits the address the operator read" recreate wk-02 p
RECREATE_ALLOW='^helm_release\.' DRY=1 run_sut 3 "RECREATE_ALLOW admits only what it matches" recreate wk-02 p

echo "== thin pool, replicas"
reset; shape_a; echo 80 > "$FAKE/pool"
run_sut 3 "pool AT the bound (80 is not < 80)" recreate wk-02 p
untouched "pool bound"
grep -qF 'host="pve"' "$FAKE/prom-queries" && ok "read wk-02's hypervisor (pve, the declaration's default)" || bad "query: $(cat "$FAKE/prom-queries")"
reset; shape_a; echo 79.9 > "$FAKE/pool"
DRY=1 run_sut 0 "pool just below the bound passes" recreate wk-02 p
reset; shape_a; echo 85 > "$FAKE/pool"
RECREATE_POOL_MAX=90 DRY=1 run_sut 0 "RECREATE_POOL_MAX moves the bound" recreate wk-02 p
reset; shape_a; echo none > "$FAKE/pool"
run_sut 3 "no pool sample is not headroom" recreate wk-02 p
reset; shape_a; echo fail > "$FAKE/pool"
run_sut 3 "Prometheus unreadable is not headroom" recreate wk-02 p
reset; shape_a wk-04 nx02_node
DRY=1 run_sut 0 "an nx-02 VM (address .nx02_node) passes the scope" recreate wk-04 p
grep -qF 'host="nx-02"' "$FAKE/prom-queries" && ok "read wk-04's hypervisor (nx-02)" || bad "query: $(cat "$FAKE/prom-queries")"

last_replica() { # volume v1, detached, its only replica on wk-02
  echo '{"items":[{"metadata":{"name":"v1"},"spec":{"dataLocality":"disabled"},"status":{"state":"detached","kubernetesStatus":{"namespace":"ns","pvcName":"pvc"}}}]}' > "$FAKE/volumes.json"
  echo '{"items":[{"spec":{"volumeName":"v1","nodeID":"wk-02","failedAt":""},"status":{"currentState":"stopped"}}]}' > "$FAKE/replicas.json"
}
reset; shape_a; last_replica
run_sut 3 "a volume's LAST replica on the node" recreate wk-02 p
grep -q 'v1 detached ns/pvc' "$TMP/out" && ok "named the volume" || bad "volume not named"
untouched "last replica"
RECREATE_REPLICAS_OK=1 DRY=1 run_sut 0 "RECREATE_REPLICAS_OK=1 accepts it" recreate wk-02 p
reset; shape_a; last_replica   # the same replica with a healthy sibling elsewhere is not a last one
jq '.items += [{"spec":{"volumeName":"v1","nodeID":"hp-01","failedAt":""},"status":{"currentState":"stopped"}}]' "$FAKE/replicas.json" > "$FAKE/x" && mv "$FAKE/x" "$FAKE/replicas.json"
DRY=1 run_sut 0 "a replica with a healthy sibling elsewhere passes" recreate wk-02 p
reset; shape_a; touch "$FAKE/lh-fail"
run_sut 3 "unreadable replicas are not zero replicas" recreate wk-02 p
reset; shape_a; echo '{"spec":{"disks":{"default-disk-1":{"path":"/var/lib/longhorn/"}}}}' > "$FAKE/lh-node.json"
DRY=1 run_sut 0 "a registered Longhorn disk warns, does not refuse" recreate wk-02 p
grep -q 'default-disk-1=/var/lib/longhorn/' "$TMP/out" && ok "printed the registered disk" || bad "disk not printed"

echo "== DRY"
reset; shape_a
DRY=1 run_sut 0 "DRY=1 stops after the checks" recreate wk-02 p
untouched "DRY=1"

echo "== run, shape A (tofu re-creates the config apply)"
reset; shape_a
run_sut 0 "happy path" recreate wk-02 p
prev=0; order=ok
for step in "mgmt-tf summary p" "maint open" "nm down wk-02" "mgmt-tf apply p yes=1" "nm up wk-02" "nm verify wk-02" "maint check --id w-1" "maint close --id w-1"; do
  n="$(first "$step")"
  if [ -z "$n" ]; then bad "never did: $step"; order=no; elif [ "$n" -le "$prev" ]; then bad "out of order: $step"; order=no; else prev="$n"; fi
done
[ "$order" = ok ] && ok "summary → open → down → apply → up → verify → check → close, in that order"
grep -q -- '--node wk-02' "$FAKE/calls" && ok "the window is the node's (--node wk-02)" || bad "window not opened --node"
grep -q -- '--force' "$FAKE/calls" && bad "closed with --force on the happy path" || ok "closed without --force"
called 'mgmt-tf console' && bad "rendered a config although the node came up Ready" || ok "no config render when tofu configured the VM"

echo "== run, shape B (the fresh VM waits in maintenance mode)"
reset; shape_b
run_sut 0 "maintenance mode is detected and finished" recreate wk-02 p
called 'mgmt-tf console ref=abc1234 expr=nonsensitive(data.talos_machine_configuration.node["wk-02"].machine_configuration)' \
  && ok "rendered wk-02's config at the PLAN's commit" || bad "console call: $(grep console "$FAKE/calls")"
[ "$(first 'mgmt-tf apply')" -lt "$(first 'talosctl apply-config')" ] && [ "$(first 'talosctl apply-config')" -lt "$(first 'nm up')" ] \
  && ok "apply → apply-config → up" || bad "order: $(tr '\n' ';' < "$FAKE/calls")"
# What the node got is the config without the console's heredoc markers; mode 600 in a 700 dir.
printf 'version: v1alpha1\nmachine:\n  type: worker\n  token: SECRET-TOKEN\n' | cmp -s - "$FAKE/applied-copy" \
  && ok "the applied file is the config, EOT markers stripped" || bad "applied: $(cat "$FAKE/applied-copy")"
[ "$(cat "$FAKE/applied-mode")" = 600 ] && [ "$(cat "$FAKE/applied-dirmode")" = 700 ] && ok "held 0600 in a 0700 dir" || bad "modes: $(cat "$FAKE/applied-mode") $(cat "$FAKE/applied-dirmode")"
[ ! -e "$(cat "$FAKE/applied-path")" ] && [ -z "$(ls -A "$TMP/tmp")" ] && ok "nothing left on disk" || bad "left behind: $(ls -A "$TMP/tmp")"
grep -q 'SECRET-TOKEN' "$TMP/out" && bad "the config reached the output" || ok "the config never reached the output"
grep -rq 'SECRET-TOKEN' "$TMP/evidence" && bad "the config reached the evidence dir" || ok "the config never reached the evidence dir"

reset; PLAN_SHA='$(id)' shape_b
run_sut 0 "a plan sha that is not a sha is never used as a ref" recreate wk-02 p
called 'mgmt-tf console ref=unset' && ok "rendered at the default ref instead" || bad "console: $(grep console "$FAKE/calls")"

reset; shape_b; echo controlplane > "$FAKE/console-type"
run_sut 1 "a render that is not a worker config is never applied" recreate wk-02 p
called 'talosctl apply-config' && bad "applied a non-worker config" || ok "apply-config not called"
called 'maint close' && bad "closed the window" || ok "window left open"
[ -z "$(ls -A "$TMP/tmp")" ] && ok "the refused render is gone too" || bad "left behind: $(ls -A "$TMP/tmp")"
reset; shape_b; echo 1 > "$FAKE/validate-rc"
run_sut 1 "a render talosctl does not validate is never applied" recreate wk-02 p
called 'talosctl apply-config' && bad "applied an invalid config" || ok "apply-config not called"
reset; shape_b; touch "$FAKE/console-fail"
run_sut 1 "a failed render stops, window left open" recreate wk-02 p
called 'talosctl apply-config' && bad "applied after a failed render" || ok "apply-config not called"
grep -q 'lock busy' "$TMP/out" && ok "passed the box's error on" || bad "render error swallowed"
reset; shape_b; echo 1 > "$FAKE/apply-config-rc"
run_sut 1 "apply-config failing stops, window left open" recreate wk-02 p
called 'nm up' && bad "went on to up" || ok "did not go on to up"
[ -z "$(ls -A "$TMP/tmp")" ] && ok "the config is shredded on that path too" || bad "left behind: $(ls -A "$TMP/tmp")"

echo "== recreate-config alone"
reset
run_sut 1 "a node that does not answer in maintenance mode gets nothing" recreate-config wk-02
called 'mgmt-tf console' && bad "rendered a config for a configured node" || ok "no render"
reset; touch "$FAKE/maintenance"
run_sut 0 "a node in maintenance mode is configured" recreate-config wk-02
called 'mgmt-tf console ref=unset' && ok "rendered at the caller's MGMT_REF (default)" || bad "console: $(grep console "$FAKE/calls")"
reset; touch "$FAKE/maintenance"
run_sut 3 "a control plane is refused" recreate-config cp-01
called 'talosctl' && bad "probed a control plane" || ok "not even probed"

echo "== failures after acting leave the window open"
reset; shape_a; echo 2 > "$FAKE/down-rc"
run_sut 2 "down refuses → the window is closed, nothing applied" recreate wk-02 p
called 'mgmt-tf apply' && bad "applied after a refused down" || ok "nothing applied"
called 'maint close --id w-1 --force' && ok "its own window closed" || bad "window not closed"
reset; shape_a; echo 1 > "$FAKE/down-rc"
run_sut 1 "down fails → nothing applied, window left open" recreate wk-02 p
called 'mgmt-tf apply' && bad "applied after a failed down" || ok "nothing applied"
called 'maint close' && bad "closed the window" || ok "window left open"
reset; shape_a; touch "$FAKE/down-stays-ready"
run_sut 1 "a node still Ready after down is never applied over" recreate wk-02 p
called 'mgmt-tf apply' && bad "applied over a Ready node" || ok "nothing applied"
reset; shape_a; echo 1 > "$FAKE/apply-rc"
run_sut 1 "apply fails → window left open" recreate wk-02 p
called 'nm up' && bad "went on to up after a failed apply" || ok "did not go on to up"
called 'maint close' && bad "closed the window" || ok "window left open"
grep -q 're-plan' "$TMP/out" && ok "said what to do next" || bad "no instructions"
reset; shape_a; echo 1 > "$FAKE/up-rc"
run_sut 1 "up fails → window left open" recreate wk-02 p
called 'maint close' && bad "closed the window" || ok "window left open"
reset; shape_a; echo 1 > "$FAKE/verify-rc"
run_sut 1 "never verifies → window left open" recreate wk-02 p
called 'maint close' && bad "closed the window" || ok "window left open"
reset; shape_a; echo 2 > "$FAKE/check-rc"
run_sut 1 "the window's check regressed → window left open" recreate wk-02 p
called 'maint close' && bad "closed the window" || ok "window left open"

echo
if [ "$fails" -eq 0 ]; then echo "node-recreate self-test: all passed"; else echo "node-recreate self-test: $fails FAILED"; exit 1; fi
