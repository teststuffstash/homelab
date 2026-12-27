#!/usr/bin/env bash
# mgmt-sentinel-test — the management sentinel END TO END over a fake world, for the substrate
# window's classifier (ADR-180, docs/management-box.md §MB6 build order 1).
#
# The REAL mgmt-sentinel.sh runs one whole pass in shadow mode: its own clone of a throwaway origin,
# the open PR list from a stub `curl` (the GitHub API), stage 1 over the committed policy, stage 2
# through a stub `tofu` whose "plan" is the tree's own tofu/fake-plan.json (so a PR head changes the
# plan by changing that file, and master's own plan is master's copy), the live half of the install
# impact through a stub mgmt-probe.sh in the fixture repo (the sentinel runs MASTER's copy — the
# real seam). Nothing of the sentinel is stubbed or sourced.
#
# What it proves:
#   1. the classifier's line, per plan shape and per "not held" case of §MB6 "What counts as a
#      substrate PR", the two replays included (the 2026-12-26 Talos bump, #5579's Kubernetes head);
#   2. THE STATUS IS UNTOUCHED: every scenario's posted state + description is asserted as a literal.
#      Those literals are what the sentinel posted BEFORE the classifier existed — produced by running
#      this same harness against master's engine (MGMT_SENTINEL_TEST_SCRIPT, below), and for the two
#      replays they are the descriptions the box really posted on b8aa257f and 7b87e1cf;
#   3. the classifier fails SOFT: with the classifier made to die (mutated copies of the engine: an
#      `exit` or an unbound variable put inside it, at three depths) every status is byte-identical
#      and the line reads "could not classify".
# No box, no network.   devbox run mgmt-policy-test   (or: bash mgmt/scripts/mgmt-sentinel-test.sh)
#
# MGMT_SENTINEL_TEST_LOGS=<dir>  keep every pass's log (the would-be statuses and comments).
# MGMT_SENTINEL_TEST_SCRIPT=<path to another mgmt-sentinel.sh>  run THAT engine over the same worlds
#   and only print its statuses (no assertions on the line) — how the literals in (2) were produced
#   and how a reviewer re-derives them:  MGMT_SENTINEL_TEST_SCRIPT=<master checkout>/mgmt/scripts/mgmt-sentinel.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SENTINEL="${MGMT_SENTINEL_TEST_SCRIPT:-$HERE/mgmt-sentinel.sh}"
OTHER=0; [ -n "${MGMT_SENTINEL_TEST_SCRIPT:-}" ] && OTHER=1
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
pass=0; fail=0
eq() {  # <name> <want> <got>
  if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1"
  else fail=$((fail+1)); echo "FAIL $1"; echo "     want [$2]"; echo "     got  [$3]"; fi
}

# ── stubs ────────────────────────────────────────────────────────────────────────────────────────
export FAKE="$T/fake"; mkdir -p "$FAKE" "$T/bin"
# curl: the three GitHub calls the pass makes — the App token, the PR list, master's sha (404: the
# clone then falls back to a fetch). Anything else is a 500, loudly.
cat >"$T/bin/curl" <<'EOF'
#!/usr/bin/env bash
o=""; url=""; w=0
while [ $# -gt 0 ]; do
  case "$1" in -o) o="$2"; shift ;; -w) w=1; shift ;; --max-time|-X|-H|--data) shift ;; -*) ;; *) url="$1" ;; esac
  shift
done
emit() { if [ -n "$o" ]; then printf '%s' "$2" >"$o"; else printf '%s' "$2"; fi; [ $w = 1 ] && printf '%s' "$1"; exit 0; }
case "$url" in
  */access_tokens) emit 201 '{"token":"fake"}' ;;
  */pulls\?state=open*page=1) emit 200 "$(cat "$FAKE_PRS")" ;;
  */branches/master) emit 404 '{}' ;;
  *) echo "fake curl: unexpected $url" >>"$FAKE/curl-unexpected"; emit 500 '{}' ;;
esac
EOF
# tofu: `plan` copies the tree's fake-plan.json to -out and exits as tofu would (0 no changes, 2
# changes, 1 on {"fake_error":true}); `show -json` prints it. A plan of MASTER ALONE (the
# classifier's second plan, in a wtm-* worktree) is counted, and fails while $FAKE/master-plan-fails exists.
cat >"$T/bin/tofu" <<'EOF'
#!/usr/bin/env bash
dir=""; cmd=""; out=""; rest=()
for a in "$@"; do
  case "$a" in -chdir=*) dir="${a#-chdir=}" ;; -out=*) out="${a#-out=}" ;; -*) ;; *) if [ -z "$cmd" ]; then cmd="$a"; else rest+=("$a"); fi ;; esac
done
case "$cmd" in
  init|state) exit 0 ;;
  plan)
    case "$dir" in */wtm-*) echo "$dir" >>"$FAKE_MASTER_PLANS"; [ -e "$FAKE/master-plan-fails" ] && { echo "Error: master plan fails (fixture)"; exit 1; } ;; esac
    [ -f "$dir/fake-plan.json" ] || { echo "Error: no fake plan in $dir"; exit 1; }
    if jq -e '.fake_error == true' "$dir/fake-plan.json" >/dev/null; then echo "Error: Unsupported block type"; exit 1; fi
    cp "$dir/fake-plan.json" "$out"
    if jq -e '([.resource_changes[]? | select(.change.actions != ["no-op"])] | length) + ([.output_changes[]? | select(.actions != ["no-op"])] | length) > 0' "$out" >/dev/null; then exit 2; fi
    exit 0 ;;
  show) cat "${rest[1]:-${rest[0]}}" ;;
  *) echo "fake tofu: unexpected $*" >&2; exit 1 ;;
esac
EOF
chmod +x "$T/bin/curl" "$T/bin/tofu"
openssl genrsa -out "$T/app-key.pem" 2048 >/dev/null 2>&1 || { echo "FAIL setup — openssl genrsa"; exit 1; }

# ── the plan fixtures ────────────────────────────────────────────────────────────────────────────
# The fleet as machines/machines.yaml names it on 2026-12-27 (14 nodes; `.node` = the VMs, `.metal`
# = the metal nodes; three control planes). Schematic ids, installers and disks are SYNTHETIC — the
# real ones never leave the box.
# mkplan <talos before> <talos after> <k8s before> <k8s after> <cilium before> <cilium after> [<jq opts json>]
#   → a `tofu show -json` plan of `main` against the applied state. opts:
#   over         {node: version} — per-node `talos_version` overrides at the head
#   kout         "absent" = the plan has no kubernetes_version output (a tree before build order 1)
#   config_only  true = every Talos config apply updates although no version moves
#   schematic    the head's schematic for every node (default sch-a = applied)
#   disk         {node: disk} — the head's install disk
#   cilium_vals  true = the Cilium release's values change
#   extra        more resource_changes, verbatim
#   nit_unknown  true = the whole node_install_targets output is known only after apply
# One line (jq -c): stage 1 reads every added line of a head's diff under tofu/, and a pretty-printed
# 14-node plan made each head cost ~10 s there.
mkplan() {
  jq -cn --arg tb "$1" --arg ta "$2" --arg kb "$3" --arg ka "$4" --arg cb "$5" --arg ca "$6" --argjson o "${7:-{\}}" '
    ["cp-01","cp-02","wk-01","wk-02","wk-03","wk-04"] as $vms
    | ["cp-03","hp-01","m70s","nx-01","wk-metal-01","wk-metal-02","wk-metal-03","wk-metal-04"] as $metal
    | def role: if test("^cp-") then "controlplane" else "worker" end;
      def node($n; $v; $s; $d): {ip: "192.0.2.1", class: "x", installer: "factory.invalid/installer/\($s):\($v)", schematic: $s,
                                version: $v, role: ($n | role), install_disk: $d, ephemeral: {max_size: null, disk_selector: null}};
      ([$vms[], $metal[]] | map({key: ., value: node(.; $tb; "sch-a"; "/dev/a")}) | from_entries) as $before
    | ([$vms[], $metal[]] | map(. as $n | {key: $n, value: node($n; ($o.over[$n] // $ta); ($o.schematic // "sch-a"); ($o.disk[$n] // "/dev/a"))}) | from_entries) as $after
    | ([$vms[], $metal[]] | map(select($before[.] != $after[.]))) as $moved
    | (if ($ta != $tb) or ($kb != $ka) or ($o.config_only == true) or (($o.schematic // "sch-a") != "sch-a") then [$vms[], $metal[]] else $moved end) as $cfg
    | def talos($n): (if ($vms | index($n)) then "node" else "metal" end) as $r
        | {address: "talos_machine_configuration_apply.\($r)[\"\($n)\"]", mode: "managed", type: "talos_machine_configuration_apply", index: $n,
           change: {actions: ["update"], before: {apply_mode: "no_reboot"}, after: {apply_mode: "no_reboot"}, after_unknown: {}}};
      def img($res; $k; $act): {address: "proxmox_download_file.\($res)[\"\($k)\"]", mode: "managed", type: "proxmox_download_file",
           change: {actions: [$act], before: (if $act == "delete" then {} else null end), after: (if $act == "create" then {} else null end), after_unknown: {}}};
      {resource_changes: (
          [$cfg[] | talos(.)]
          + (if $ta != $tb then [("talos", "talos_nx02") as $r | ("longhorn", "plain") as $k | img($r; "\($k)-\($tb)"; "delete"), img($r; "\($k)-\($ta)"; "create")] else [] end)
          + [{address: "helm_release.cilium", mode: "managed", type: "helm_release",
              change: {actions: (if ($cb != $ca) or ($o.cilium_vals == true) then ["update"] else ["no-op"] end),
                       before: {name: "cilium", namespace: "kube-system", version: $cb, values: ["a: 1\n"]},
                       after: {name: "cilium", namespace: "kube-system", version: $ca, values: [(if $o.cilium_vals == true then "a: 2\n" else "a: 1\n" end)]}, after_unknown: {}}}]
          + ($o.extra // [])),
       output_changes: (
          {node_install_targets: (if $o.nit_unknown == true then {actions: ["update"], before: $before, after: null, after_unknown: true}
                                  else {actions: (if ($moved | length) > 0 then ["update"] else ["no-op"] end), before: $before, after: $after, after_unknown: false} end)}
          + (if $o.kout == "absent" then {} else {kubernetes_version: {actions: (if $kb == "" then ["create"] elif $kb != $ka then ["update"] else ["no-op"] end),
                                               before: (if $kb == "" then null else $kb end), after: $ka, after_unknown: false}} end))}'
}
CM_UPDATE='[{"address":"kubernetes_config_map.dashboards","mode":"managed","type":"kubernetes_config_map","change":{"actions":["update"],"before":{},"after":{},"after_unknown":{}}}]'
VM_UPDATE='[{"address":"proxmox_virtual_environment_vm.node[\"wk-01\"]","mode":"managed","type":"proxmox_virtual_environment_vm","change":{"actions":["update"],"before":{},"after":{},"after_unknown":{}}}]'
MATCHBOX_REPLACE='{"resource_changes":[{"address":"matchbox_profile.talos_worker","mode":"managed","type":"matchbox_profile","change":{"actions":["delete","create"],"before":{},"after":{},"after_unknown":{}}}],"output_changes":{}}'
NOOP_PROV='{"resource_changes":[{"address":"matchbox_profile.talos_worker","mode":"managed","type":"matchbox_profile","change":{"actions":["no-op"],"before":{},"after":{},"after_unknown":{}}}],"output_changes":{}}'
APPLIED() { mkplan v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4; }   # nothing moves: master = the applied state

# ── the fixture origin: master as a box-held tree ────────────────────────────────────────────────
W="$T/work"; git -C "$T" init -q -b master work
mkdir -p "$W/policy/mgmt" "$W/machines" "$W/mgmt/scripts" "$W/tofu/provisioning" "$W/docs"
echo '{}' >"$W/devbox.json"; echo doc >"$W/docs/a.md"
cp "$HERE/../../policy/mgmt/plan-input.yaml" "$W/policy/mgmt/plan-input.yaml"   # the policy as committed HERE
printf 'reconcile_rollout:\n  enabled: true\n' >"$W/machines/machines.yaml"
echo '# main' >"$W/tofu/main.tf"; echo '# provisioning' >"$W/tofu/provisioning/main.tf"
APPLIED >"$W/tofu/fake-plan.json"; printf '%s\n' "$NOOP_PROV" >"$W/tofu/provisioning/fake-plan.json"
# the live half: what each node RUNS (FAKE/live.json), compared with the head's declaration exactly
# as mgmt-probe.sh's check_nodes answers the sentinel — "<node> <axis>\t<ok|drift>" per line
cat >"$W/mgmt/scripts/mgmt-probe.sh" <<'EOF'
#!/usr/bin/env bash
jq -r --slurpfile live "$FAKE/live.json" 'to_entries[] | .key as $n | ($live[0][$n] // $live[0].default) as $l
  | "\($n) version\t\(if .value.version == $l.version then "ok" else "drift" end)",
    "\($n) schematic\t\(if .value.schematic == $l.schematic then "ok" else "drift" end)"' "$NODE_TARGETS_JSON" >"$NODE_DRIFT_OUT"
EOF
git -C "$W" add -A && git -C "$W" commit -q -m master
git clone -q --bare "$W" "$T/origin.git"; git -C "$W" remote add origin "$T/origin.git"
# every node runs what is applied — except wk-metal-04, which already runs v1.14.5 (the "codifies
# what already runs" case needs a node whose live differs from the applied declaration)
echo '{"default":{"version":"v1.14.1","schematic":"sch-a"},"wk-metal-04":{"version":"v1.14.5","schematic":"sch-a"}}' >"$FAKE/live.json"

PRS='[]'; declare -A SHA=()
# pr <number> <name> <base> <shell run in the work tree, on a branch off master>
pr() {
  local n="$1" name="$2" base="$3" s
  git -C "$W" checkout -q -B "pr-$n" master
  ( cd "$W" && eval "$4" ) >/dev/null 2>&1
  git -C "$W" add -A && git -C "$W" commit -q -m "$name" || { echo "FAIL setup — PR $n ($name) has no change"; exit 1; }
  s="$(git -C "$W" rev-parse HEAD)"; SHA[$name]="$s"
  git -C "$W" push -q origin "HEAD:refs/pull/$n/head"
  PRS="$(jq -c --argjson n "$n" --arg s "$s" --arg b "$base" '. + [{number: $n, head: {sha: $s, repo: {full_name: "o/r"}}, base: {ref: $b, repo: {full_name: "o/r"}}}]' <<<"$PRS")"
  git -C "$W" checkout -q master
}
# plan_pr <number> <name> <mkplan args…> — a head whose plan of `main` is that fixture
plan_pr() { local n="$1" name="$2"; shift 2; mkplan "$@" >"$T/plan-$n.json" || { echo "FAIL setup — mkplan $name"; exit 1; }; pr "$n" "$name" master "cp '$T/plan-$n.json' tofu/fake-plan.json"; }

# run_pass <world> [<sentinel script>] → one whole sentinel pass over $PRS, fresh state dir; log in $T/<world>.log
run_pass() {
  local w="$1" script="${2:-$SENTINEL}"
  printf '%s' "$PRS" >"$FAKE/prs-$w.json"; : >"$FAKE/master-plans-$w"
  mkdir -p "$T/state-$w/main" "$T/state-$w/provisioning"
  echo '{"serial":7}' >"$T/state-$w/main/terraform.tfstate"; echo '{"serial":1}' >"$T/state-$w/provisioning/terraform.tfstate"
  env -u MGMT_BOX PATH="$T/bin:$PATH" FAKE_PRS="$FAKE/prs-$w.json" FAKE_MASTER_PLANS="$FAKE/master-plans-$w" MGMT_SHADOW=1 ORG=o MGMT_REPO=r MGMT_REPO_URL="$T/origin.git" \
    MGMT_SENTINEL_DIR="$T/sdir-$w" MGMT_STATE_DIR="$T/state-$w" TF_PLUGIN_CACHE_DIR="$T/pc" TOFU_VAR_DIR="$T/none" \
    MGMT_GH_APP_ID=1 MGMT_GH_APP_INSTALLATION_ID=1 MGMT_GH_APP_KEY_FILE="$T/app-key.pem" \
    bash "$script" >"$T/$w.log" 2>&1
  echo $? >"$T/$w.rc"
}
# status_of <world> <name> → "<state>|<description without the engine tag>" as the pass would have posted it
status_of() {
  local s="${SHA[$2]:0:8}"
  sed -n "s/^[0-9:]* \[shadow\] status management-sentinel=\([a-z]*\) on $s: \(\[e:[0-9a-f]*\] \)\{0,1\}\(.*\)\$/\1|\3/p" "$T/$1.log"
}
# line_of <world> <pr number> → the substrate line of that PR's verdict comment (empty = none)
line_of() {
  awk -v n="$2" '$0 ~ ("\\[shadow\\] comment on #" n " \\(") { f = 1; next } f && /^    / { print substr($0, 5); next } f { exit }' "$T/$1.log" \
    | grep -F '**Substrate window**' || true
}
HEAD_L='**Substrate window** (ADR-180 — classification only; nothing is held and this context is unchanged):'
NONE_L="$HEAD_L no substrate change at this head (nothing the window would hold: no node's Talos upgrade to a version live does not run, no Cilium chart version move, no Kubernetes version move)."
UNREAD_L="$HEAD_L could not classify this head — the verdict above is as it would be without this line."
# expect <world> <pr number> <name> <status literal> <line literal>
expect() {
  eq "$1:$3:status" "$4" "$(status_of "$1" "$3")"
  [ $OTHER = 1 ] || eq "$1:$3:line" "$5" "$(line_of "$1" "$2")"
}

# ═ WORLD 1 — master is fully applied (its own plan is empty) ═════════════════════════════════════
pr 1 docs-only master 'echo more >> docs/a.md'
git -C "$W" push -q origin master:refs/heads/goal/x
pr 2 goal-child goal/x 'echo "# child" >> tofu/main.tf'
pr 3 stage1-refused master 'echo "#!/bin/sh" > tofu/apply.sh'
pr 4 clean master 'echo "# comment" >> tofu/main.tf'
plan_pr 5 configmap v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 "{\"extra\":$CM_UPDATE}"
# REPLAY — the Talos bump of 2026-12-26 (#5571 @ b8aa257f, merged as 8cb10354f: v1.14.1 → v1.14.8).
# Derived from the box's own verdict of that head, not from a saved plan (the sentinel keeps none):
# its PR comment (22 changed addresses of `main` — 14 config applies, 4 image files replaced — the
# `node_install_targets` output, 14 nodes "version / differs / upgrade"; `provisioning`: one
# replace), and the description it posted, which is the literal asserted here.
mkplan v1.14.1 v1.14.8 1.36.1 1.36.1 1.20.4 1.20.4 >"$T/plan-6.json"
pr 6 talos-replay master "cp '$T/plan-6.json' tofu/fake-plan.json; printf '%s\n' '$MATCHBOX_REPLACE' > tofu/provisioning/fake-plan.json"
# REPLAY — #5579's Kubernetes head (v1.36.1 → v1.36.8; 7b87e1cf / 3aeb9b21). From the box's verdict
# comment of that head (14 config applies, nothing else, "Install impact: none") and its posted
# description. 8 = that plan as the box saw it on 2026-12-26, with no `kubernetes_version` output —
# the status literal is the real one; 7 = the same head once the output exists (it adds "⇢1 output":
# the output's own change, which a plan shows with or without a classifier).
plan_pr 7 k8s-replay v1.14.1 v1.14.1 1.36.1 1.36.8 1.20.4 1.20.4
plan_pr 8 k8s-replay-no-output v1.14.1 v1.14.1 1.36.1 1.36.8 1.20.4 1.20.4 '{"kout":"absent"}'
plan_pr 9 cilium-patch v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.6
plan_pr 10 talos-and-k8s v1.14.1 v1.14.8 1.36.1 1.36.8 1.20.4 1.20.4
pr 11 plan-errors master 'echo "{\"fake_error\":true}" > tofu/fake-plan.json'
plan_pr 12 talos-minor v1.14.1 v1.15.0 1.36.1 1.36.1 1.20.4 1.20.4
plan_pr 13 talos-downgrade v1.14.1 v1.14.0 1.36.1 1.36.1 1.20.4 1.20.4
plan_pr 14 talos-config-only v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 '{"config_only":true}'
plan_pr 15 schematic-only v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 '{"schematic":"sch-b"}'
plan_pr 16 install-disk v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 '{"disk":{"nx-01":"/dev/b"}}'
plan_pr 17 cilium-values-only v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 '{"cilium_vals":true}'
plan_pr 18 vm-sizing v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 "{\"extra\":$VM_UPDATE}"
plan_pr 19 talos-patch-box-refuses v1.14.1 v1.14.8 1.36.1 1.36.1 1.20.4 1.20.4 "{\"extra\":$VM_UPDATE}"
plan_pr 20 talos-hostile-version v1.14.1 'v1.14.8 @evil <b>' 1.36.1 1.36.1 1.20.4 1.20.4
plan_pr 21 codifies-live v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 '{"over":{"wk-metal-04":"v1.14.5"}}'
plan_pr 22 one-node-override v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 '{"over":{"wk-03":"v1.14.2"}}'
plan_pr 23 k8s-minor v1.14.1 v1.14.1 1.36.1 1.37.0 1.20.4 1.20.4
plan_pr 24 cilium-minor v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.21.0
plan_pr 26 version-and-disk v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 '{"over":{"nx-01":"v1.14.8"},"disk":{"nx-01":"/dev/b"}}'
plan_pr 25 install-unknown v1.14.1 v1.14.8 1.36.1 1.36.1 1.20.4 1.20.4 '{"nit_unknown":true}'
run_pass w1
eq "w1:pass-rc" 0 "$(cat "$T/w1.rc")"
eq "w1:no-unexpected-api-call" "" "$(cat "$FAKE/curl-unexpected" 2>/dev/null)"

# Status literals: what master's engine posts for each head (see the header, 2). Line literals: the
# contract — §MB6 "What counts as a substrate PR", each derived beside its case.
expect w1 1 docs-only        "success|no box-held surface touched" ""
expect w1 2 goal-child       "success|base goal/x — box surface judged at the assembly PR to master" ""
expect w1 3 stage1-refused   "failure|stage 1: deny_paths on apply.sh — human plan" ""
expect w1 4 clean            "success|main: +0 ~0 -0 " "$NONE_L"
expect w1 5 configmap        "success|main: +0 ~1 -0 " "$NONE_L"
# 14 nodes move v1.14.1 → v1.14.8, none runs it; same minor, higher patch; reconcile_rollout.enabled
# is true and the box would apply the plan whole (the real apply did) → patch
expect w1 6 talos-replay     "success|main: +4 ~14 -4  ⇢1 output · install: 14 windows provisioning: +0 ~0 -0 ×1" \
  "$HEAD_L this head changes talos 1.14.1→1.14.8 (14 nodes) — class **patch**: the window's clock would release it."
# every Kubernetes change is attended: there is no box path (§MB6 "Kubernetes")
expect w1 7 k8s-replay       "success|main: +0 ~14 -0  ⇢1 output" \
  "$HEAD_L this head changes kubernetes 1.36.1→1.36.8 — class **attended** (kubernetes: a patch, but no unattended box path): a person would release it."
expect w1 8 k8s-replay-no-output "success|main: +0 ~14 -0 " \
  "$HEAD_L could not classify this head (this plan's version values could not be read) — the verdict above is as it would be without this line."
# Cilium is attended until its apply_helm row reads `mode: on` — it reads `shadow` in the committed policy
expect w1 9 cilium-patch     "success|main: +0 ~1 -0 " \
  "$HEAD_L this head changes cilium 1.20.4→1.20.6 — class **attended** (cilium: a patch, but no unattended box path): a person would release it."
# two components: never released by the clock, whatever each is alone; the key is the sorted set
expect w1 10 talos-and-k8s   "success|main: +4 ~14 -4  ⇢2 outputs · install: 14 windows" \
  "$HEAD_L this head changes kubernetes 1.36.1→1.36.8, talos 1.14.1→1.14.8 (14 nodes) — class **attended** (2 components — one release is one component): a person would release it."
expect w1 11 plan-errors     "failure|plan errored: main — see the PR comment" ""
expect w1 12 talos-minor     "success|main: +4 ~14 -4  ⇢1 output · install: 14 windows" \
  "$HEAD_L this head changes talos 1.14.1→1.15.0 (14 nodes) — class **attended** (talos: a minor): a person would release it."
expect w1 13 talos-downgrade "success|main: +4 ~14 -4  ⇢1 output · install: 14 windows" \
  "$HEAD_L this head changes talos 1.14.1→1.14.0 (14 nodes) — class **attended** (talos: a downgrade): a person would release it."
# NOT HELD: a Talos config change with no version move; a schematic-only change (an upgrade window,
# but not of the version axis); a reinstall-class axis; a Cilium values change at the same chart
# version; VM sizing
expect w1 14 talos-config-only "success|main: +0 ~14 -0 " "$NONE_L"
expect w1 15 schematic-only  "success|main: +0 ~14 -0  ⇢1 output · install: 14 windows" "$NONE_L"
expect w1 16 install-disk    "success|main: +0 ~1 -0  ⇢1 output · install: nx-01 reinstall" "$NONE_L"
expect w1 17 cilium-values-only "success|main: +0 ~1 -0 " "$NONE_L"
expect w1 18 vm-sizing       "success|main: +0 ~1 -0 " "$NONE_L"
# a patch whose plan the box would refuse (an address outside the apply allowlist) → attended
expect w1 19 talos-patch-box-refuses "success|main: +4 ~15 -4  ⇢1 output · install: 14 windows" \
  "$HEAD_L this head changes talos 1.14.1→1.14.8 (14 nodes) — class **attended** (the box would not apply this plan whole after the merge (1 address(es) outside the apply allowlist)): a person would release it."
# a version is PR-controlled text: one that is not a plain token is never echoed, and is attended
expect w1 20 talos-hostile-version "success|main: +4 ~14 -4  ⇢1 output · install: 14 windows" \
  "$HEAD_L this head changes talos 1.14.1→? (14 nodes) — class **attended** (talos: the version it moves to is not a plain X.Y.Z): a person would release it."
# NOT HELD: a head that only codifies what already runs (wk-metal-04 runs v1.14.5) moves nothing against live
expect w1 21 codifies-live   "success|main: +0 ~1 -0  ⇢1 output" "$NONE_L"
# one node's talos_version override is a Talos change like the fleet default
expect w1 22 one-node-override "success|main: +0 ~1 -0  ⇢1 output · install: wk-03 upgrade" \
  "$HEAD_L this head changes talos 1.14.1→1.14.2 (1 node) — class **patch**: the window's clock would release it."
# NOT HELD, and the line must not claim "no version moves": nx-01's version AND install disk move — a
# reinstall-class window (a human's by construction, §MB6), so no Talos shape; the line names what was checked
expect w1 26 version-and-disk "success|main: +0 ~1 -0  ⇢1 output · install: nx-01 reinstall" "$NONE_L"
expect w1 23 k8s-minor       "success|main: +0 ~14 -0  ⇢1 output" \
  "$HEAD_L this head changes kubernetes 1.36.1→1.37.0 — class **attended** (kubernetes: a minor): a person would release it."
expect w1 24 cilium-minor    "success|main: +0 ~1 -0 " \
  "$HEAD_L this head changes cilium 1.20.4→1.21.0 — class **attended** (cilium: a minor): a person would release it."
expect w1 25 install-unknown "success|main: +4 ~14 -4  ⇢1 output · install: UNKNOWN" \
  "$HEAD_L could not classify this head (the install impact could not be read) — the verdict above is as it would be without this line."
if [ $OTHER = 0 ]; then
  eq "w1:hostile-version-never-echoed-by-the-line" "" "$(line_of w1 20 | grep -o 'evil\|<b>\|@')"
  # master's own plan is made ONCE for the pass (keyed by master sha + state serial), not once per
  # head that shows a shape (heads 6 7 9 10 12 13 19 20 22 23 24 = eleven; 26's move is no shape)
  eq "w1:master-planned-once" 1 "$(grep -c . "$FAKE/master-plans-w1")"
fi
status_dump() { local n; for n in "${!SHA[@]}"; do printf '%s\t%s\n' "$n" "$(status_of "$1" "$n")"; done | LC_ALL=C sort; }
status_dump w1 >"$T/w1.statuses"

# ═ FAIL SOFT — the classifier dies; every verdict stands ═════════════════════════════════════════
# Mutated copies of the engine: one statement — an `exit` (as a crash would), or a read of an unbound
# variable (the script runs `set -u`) — put first in a classifier function, at three depths: the
# first lib call, the sentinel's own glue, the renderer. Each pass must end 0, post the SAME status on
# every head as the unmutated pass above, and say "could not classify" where the classifier died.
# Of world 1's 26 heads, 22 plan and summarize `main` (not docs-only, goal-child, stage1-refused,
# plan-errors) and carry exactly one line each. The three passes run side by side (own state dirs).
if [ $OTHER = 0 ]; then
  SHAPES_L="$HEAD_L could not classify this head (this plan's version values could not be read) — the verdict above is as it would be without this line."
  # <world>|<file>|<function>|<statement put first in it>|<heads that carry the line>|<the line>
  # shapes: every planned head but install-unknown, which stops earlier on the install impact's own
  #   line (21). glue: all 22. renderer: the heads that reach it — not install-unknown, not
  #   k8s-replay-no-output, which both stop on a line of their own (20).
  MUTS="soft-shapes|mgmt-lib.sh|mgmt_substrate_shapes|exit 7|21|$SHAPES_L
soft-glue|mgmt-sentinel.sh|substrate_classify|echo \"\$__no_such_variable__\"|22|$UNREAD_L
soft-render|mgmt-lib.sh|mgmt_substrate_line|exit 7|20|$UNREAD_L"
  while IFS='|' read -r w mf mfn mut _ _; do
    m="$T/$w.d"; mkdir -p "$m"; cp "$HERE/mgmt-sentinel.sh" "$HERE/mgmt-lib.sh" "$HERE/mgmt-tools.sh" "$m/"
    MUT="$mut" FN="$mfn" awk '{ print } $0 == (ENVIRON["FN"] "() {") { print "  " ENVIRON["MUT"]; n++ } END { exit n != 1 }' "$HERE/$mf" >"$m/$mf" \
      || { fail=$((fail+1)); echo "FAIL $w — the mutation did not apply ($mfn moved, or its header is not one line)"; rm -f "$m/mgmt-sentinel.sh"; continue; }
    run_pass "$w" "$m/mgmt-sentinel.sh" &
  done <<<"$MUTS"
  wait
  while IFS='|' read -r w _ _ _ mn mline; do
    eq "$w:pass-rc" 0 "$(cat "$T/$w.rc" 2>/dev/null)"
    status_dump "$w" >"$T/$w.statuses"
    eq "$w:every-status-identical" "" "$(diff "$T/w1.statuses" "$T/$w.statuses")"
    eq "$w:statuses-posted" 26 "$(grep -c . "$T/$w.statuses")"
    eq "$w:line-could-not-classify" "$mn" "$(grep -cxF "    $mline" "$T/$w.log")"
    eq "$w:one-line-per-planned-head" 22 "$(grep -cF '**Substrate window**' "$T/$w.log")"
  done <<<"$MUTS"
fi

# ═ WORLD 3 — master's own plan is UNREADABLE ═════════════════════════════════════════════════════
# §MB6: "Master's plan unreadable → error … never pending". In build order 1 that is the line saying
# the classification could not be read; the status is the one master's engine posts (asserted).
PRS='[]'
plan_pr 40 talos-master-unreadable v1.14.1 v1.14.8 1.36.1 1.36.1 1.20.4 1.20.4
plan_pr 41 clean-master-unreadable v1.14.1 v1.14.1 1.36.1 1.36.1 1.20.4 1.20.4 "{\"extra\":$CM_UPDATE}"
: >"$FAKE/master-plan-fails"; run_pass w3; rm -f "$FAKE/master-plan-fails"
eq "w3:pass-rc" 0 "$(cat "$T/w3.rc")"
expect w3 40 talos-master-unreadable "success|main: +4 ~14 -4  ⇢1 output · install: 14 windows" \
  "$HEAD_L could not classify this head (master's own plan could not be read) — the verdict above is as it would be without this line."
# a head that shows no shape never asks for master's plan, so an unreadable master does not touch it
expect w3 41 clean-master-unreadable "success|main: +0 ~1 -0 " "$NONE_L"

# ═ WORLD 2 — master carries a Talos bump that is merged and NOT YET APPLIED ══════════════════════
# §MB6: "a head is classified by what IT changes, never by what master still owes". Master's own
# plan now IS the v1.14.1 → v1.14.8 bump; every head merged onto it plans that bump too.
git -C "$W" checkout -q master; cp "$T/plan-6.json" "$W/tofu/fake-plan.json"
git -C "$W" commit -q -am 'master: talos v1.14.8 merged, unapplied' && git -C "$W" push -q origin master
PRS='[]'
# an unrelated head: its plan is master's pending bump and nothing else → not this head's change
pr 30 unrelated-on-pending master 'echo "# comment" >> tofu/main.tf'
# a head that moves Talos further: `from` is what MASTER declares (1.14.8), not the applied 1.14.1
plan_pr 31 talos-further-on-pending v1.14.1 v1.14.9 1.36.1 1.36.1 1.20.4 1.20.4
# a Kubernetes head while master's Talos bump is pending: one component is this head's, the other master's
plan_pr 32 k8s-on-pending v1.14.1 v1.14.8 1.36.1 1.36.8 1.20.4 1.20.4
run_pass w2
eq "w2:pass-rc" 0 "$(cat "$T/w2.rc")"
expect w2 30 unrelated-on-pending "success|main: +4 ~14 -4  ⇢1 output · install: 14 windows" \
  "$HEAD_L no substrate change at this head — master already carries talos 1.14.8, not yet applied (not this head's change)."
expect w2 31 talos-further-on-pending "success|main: +4 ~14 -4  ⇢1 output · install: 14 windows" \
  "$HEAD_L this head changes talos 1.14.8→1.14.9 (14 nodes) — class **patch**: the window's clock would release it."
expect w2 32 k8s-on-pending "success|main: +4 ~14 -4  ⇢2 outputs · install: 14 windows" \
  "$HEAD_L this head changes kubernetes 1.36.1→1.36.8 — class **attended** (kubernetes: a patch, but no unattended box path): a person would release it; master already carries talos 1.14.8, not yet applied (not this head's change)."
[ $OTHER = 1 ] || eq "w2:master-planned-once-for-three-heads" 1 "$(grep -c . "$FAKE/master-plans-w2")"

if [ $OTHER = 1 ]; then
  echo "── statuses of $SENTINEL (world 1) ──"; cat "$T/w1.statuses"
fi
# MGMT_SENTINEL_TEST_LOGS=<dir>: keep every pass's log (the would-be statuses and comments) for a reader
[ -z "${MGMT_SENTINEL_TEST_LOGS:-}" ] || { mkdir -p "$MGMT_SENTINEL_TEST_LOGS" && cp "$T"/*.log "$T"/*.statuses "$MGMT_SENTINEL_TEST_LOGS"/ 2>/dev/null; }
echo "mgmt-sentinel-test: PASS $pass/$((pass+fail))"
[ $fail = 0 ]
