#!/usr/bin/env bash
# mgmt-ansible — the management box's bracket around an UNATTENDED ansible apply (ADR-152's program,
# ROADMAP §Deploy paths step 2; docs/management-box.md §"Ansible applies — Matchbox first"). SOURCED by
# mgmt/scripts/mgmt-apply.sh after mgmt-lib.sh, never run on its own; mgmt-ansible-test.sh sources it
# and stubs the seams. The helm bracket (mgmt-helm.sh, FU-301) is the model: preflight refusals →
# window + ⚓ lease → apply → confirm → STOP on bad, never a revert or a retry.
#
# What admits a group: a `policy/mgmt/plan-input.yaml` `apply_ansible.<group>` row (read from MASTER,
# codeowner-gated) whose `paths` globs match a file any commit in the master span touched. One group:
#   1 toolchain   ansible-core as the clone's devbox.lock pins it, read as DATA (mgmt_lock_tool — FU-305:
#                 devbox never runs in a gate loop; a bad lock fails THIS step with its reason)
#   2 target      `--check --diff` of every play at master. changed=0 everywhere → live already IS master:
#                 nothing to apply (the hand path converged it, or the change is a no-op) — confirmed
#   3 drift       the same plays at the sha this group was last CONFIRMED at ($ADIR/ansible-confirmed-<g> —
#                 written by every check that read live == a declaration, in any mode: a clean target
#                 (= master), a clean drift read (= that sha), a confirmed apply; the previous master
#                 when none) must be changed=0 on live: if live already differs from
#                 what was declared before this span, a human looks first (`ansible-live-drift`, the
#                 `helm-live-drift` analogue — the box never applies on top of a state nobody declared).
#                 A check that errors or does not reach a host refuses too (`ansible-check-failed`,
#                 `ansible-unreachable`): "could not look" is never "clean"
#   shadow        (row `mode: shadow`) stops here: the would-be apply in the journal + the metrics, no
#                 lease, no window, no status — the span still stamps (MGMT_SHADOW's precedent, per row)
#   4 begin       a stale lease of this group = a STOP (the actor died); a declared window (the reconciler
#                 and the apply loop wait it out) + ⚓ upgrade-lease-ansible-<group, `_`→`-`> (ans_lease_name; subject ansible/<g>,
#                 from/to = the confirmed sha / master; ADR-150 — the box arms, verifies, deletes)
#   5 apply       every play, in order, each under MGMT_ANSIBLE_TIMEOUT
#   6 confirm     a second `--check` is changed=0 AND the row's `health` reads pass (HTTP answers, units
#                 `active` on the row's hosts, read over the play's own ssh) → lease deleted, window
#                 closed, $ADIR/ansible-confirmed-<g> = master, status success. Anything else → STOP:
#                 lease + window KEPT, $ADIR/ansible-stopped (→ mgmt_apply_ansible_stopped →
#                 MgmtAnsibleApplyStopped) refuses every later ansible apply until a human removes it.
#   7 MASTER      a `target: carp-backup` row (the router) with `master: shadow|on`: once the BACKUP part
#                 confirmed (6, or 2's clean), the MASTER through CARP maintenance — ans_master_step below
#                 (docs/management-box.md §"Router config converge — the rolling path")
# Never: a revert, a retry, a second apply. The lease loop reads an `ansible/` lease past its deadline as
# outcome `ansible_stopped` (mgmt-lease.sh) — no revert PR, the second arm of the same alert.
#
# Return codes of ans_bracket: 0 done (confirmed / nothing to do / shadow) · 2 STOPPED (the apply
# happened — the caller stamps) · 3 REFUSED (refuse() already called — the caller exits 0) · 1 PROBE-FAIL
# (nothing changed; no stamp, the next tick retries).

ANS_TIMEOUT="${MGMT_ANSIBLE_TIMEOUT:-900}"            # per play per phase
# the record dirs: $MGMT_ANSIBLE_DIR, else $ADIR/ansible — read at bracket time (mgmt-apply.sh sets ADIR after sourcing)
ANS_LEASE_NS="${MGMT_LEASE_NS:-agent-coordinator}"
ANS_LEASE_LABEL="${MGMT_LEASE_LABEL:-homelab.teststuff.net/upgrade-lease}"
ANS_STORE_NAME='python3\.[0-9]+-ansible-core'        # devbox `ansible` = nixpkgs ansible-core (mgmt_lock_tool)

# ── seams (mgmt-ansible-test.sh overrides these) ────────────────────────────────────────────────
_akc() { local kc="${KUBECONFIG:-}"; [ -f "$kc" ] || kc=/var/lib/mgmt/kubeconfig; printf '%s' "$kc"; }
_ak()   { ( cd "$REPO" && mgmt_x kubectl --kubeconfig "$(_akc)" --request-timeout=30s "$@" ); }
_awin() { KUBECONFIG="$(_akc)" SEAT_WINDOW_BY=mgmt-apply bash "$REPO/agents/seat-window.sh" "$@"; }
# The per-bracket run context (ans_bracket sets it from the row; empty = the Matchbox shape):
#   ANS_LIMIT        the one inventory host every play is limited to (a router row: the CARP BACKUP)
#   ANS_PY           the controller interpreter (a `runner: opnsense` row: ansible/controller-env, httpx)
#   ANS_SCRIPT_ENV   a file of KEY=value lines the opnsense/*.py "plays" run under (the node's
#                    `opnsense-router-node.sh script-env`); OPN_API_KEY/SECRET come from the unit's env
ANS_LIMIT=""; ANS_PY=""; ANS_SCRIPT_ENV=""
# _ans_playbook <tree> <play> [args…] — one play from <tree>, its own ansible.cfg (inventory, roles).
# A `*.py` play is an opnsense/ API script: run with the context's env, `--check` → OPN_CHECK=1 (its
# read-only diff + an ansible-shaped recap line, opnsense/dnsmasq-dhcp.py's contract).
_ans_playbook() {
  local tree="$1" play="$2" chk=0; shift 2
  case "$play" in
    *.py)
      case " $* " in *" --check "*) chk=1 ;; esac
      # A script that does not implement OPN_CHECK would IGNORE it and write: never run one in a check
      # phase. (2026-10-26, the first shadow smoke: the drift read ran the PREVIOUS master's
      # dnsmasq-dhcp.py + kea-dhcp.py — written before OPN_CHECK existed — as a real rebuild against
      # the prod BACKUP. Same data, so no harm; the class is closed here, fail-closed: no recap = failed.)
      if [ "$chk" = 1 ] && ! grep -q 'OPN_CHECK' "$tree/$play" 2>/dev/null; then
        echo "fatal: [$play]: no OPN_CHECK support in this tree's copy — not run in a check phase (it would write)"
        return 1
      fi
      ( cd "$tree" || exit 1
        if [ -n "$ANS_SCRIPT_ENV" ]; then
          while IFS= read -r kv; do [ -n "$kv" ] && export "${kv%%=*}=${kv#*=}"; done <"$ANS_SCRIPT_ENV"
        fi
        OPN_CHECK=$chk timeout "$ANS_TIMEOUT" "${ANS_PY:-python3}" "$tree/$play" ) ;;
    *)
      local -a extra=()
      [ -n "$ANS_LIMIT" ] && extra+=(--limit "$ANS_LIMIT")
      [ -n "$ANS_PY" ] && extra+=(-e "ansible_python_interpreter=$ANS_PY")
      ( cd "$tree" && ANSIBLE_CONFIG="$tree/ansible/ansible.cfg" ANSIBLE_NOCOLOR=1 ANSIBLE_FORCE_COLOR=0 \
          timeout "$ANS_TIMEOUT" ansible-playbook "$tree/$play" "${extra[@]}" "$@" ) ;;
  esac
}
# _ans_api <host> <path> — a READ of a router node's API with the unit's pair (GET); the pair goes in a
# curl config on stdin, never on the command line (ps would show it)
_ans_api() {
  printf 'user = "%s:%s"\n' "${OPN_API_KEY:-}" "${OPN_API_SECRET:-}" | curl -sfk --max-time 20 -K - "https://$1/api/$2"
}
# _ans_node <ip> <sh…> — root on a router node over the seed key (= the pve key, opnsense-router-node.sh node_ssh)
_ans_node() {
  local ip="$1"; shift
  local -a guard=()
  if [ -n "${ANS_SSH_TIMEOUT:-}" ]; then guard=(timeout -s KILL "$ANS_SSH_TIMEOUT"); fi
  "${guard[@]}" ssh -i "${PVE_SSH_KEY:-$HOME/.claude/homelab-pve-ssh/id_ed25519}" -o BatchMode=yes -o ConnectTimeout=10 \
    -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "root@$ip" "$@"
}
# _ans_node_check <verb-node> — the read-only serving-rules check (opnsense-router-node.sh check)
_ans_node_check() {
  ( cd "$REPO" && OPN_TEST_PVE_KEY="${PVE_SSH_KEY:-$HOME/.claude/homelab-pve-ssh/id_ed25519}" \
      timeout 300 bash "$REPO/scripts/opnsense-router-node.sh" check "$1" )
}
_ans_script_env() { ( cd "$REPO" && bash "$REPO/scripts/opnsense-router-node.sh" script-env "$1" ); }
# _ans_runner_opnsense → ANS_PY set + the collection present; rc 1 + why on stderr
_ans_runner_opnsense() {
  [ -n "${OPN_API_KEY:-}" ] && [ -n "${OPN_API_SECRET:-}" ] || { echo "no OPN_API_KEY/OPN_API_SECRET in the unit's env" >&2; return 1; }
  # the haproxy/system roles' one ssh read/write (anti-lockout, hostname) takes OPN_SSH_KEY, else
  # $HOME/.claude/… — the jail's path; on the box (HOME=/root) that file does not exist (the first box
  # shadow tick, 2026-10-26 23:39Z: both plays failed their ssh read). The node's root key IS the pve key.
  export OPN_SSH_KEY="${OPN_SSH_KEY:-${PVE_SSH_KEY:-$HOME/.claude/homelab-pve-ssh/id_ed25519}}"
  local out
  out="$(cd "$REPO" && NIX_CONFIG="experimental-features = nix-command flakes" timeout 600 \
         nix build --no-link --print-out-paths "path:$REPO/ansible/controller-env" 2>&1)" \
    || { echo "controller-env build failed: $(tail -1 <<<"$out")" >&2; return 1; }
  ANS_PY="$(tail -1 <<<"$out")/bin/python3"
  [ -x "$ANS_PY" ] || { echo "controller-env has no bin/python3 ($ANS_PY)" >&2; return 1; }
  ( cd "$REPO" && timeout 300 ansible-galaxy collection install -r "$REPO/ansible/collections/requirements.yml" >/dev/null 2>&1 ) \
    || { echo "ansible-galaxy collection install failed" >&2; return 1; }
}
# _ans_units <hosts> <units…> → rc 0 when every unit is active on every host (the play's own ssh)
_ans_units() {
  local hosts="$1"; shift
  ( cd "$REPO" && ANSIBLE_CONFIG="$REPO/ansible/ansible.cfg" ANSIBLE_NOCOLOR=1 \
      timeout 120 ansible "$hosts" -m ansible.builtin.command -a "systemctl is-active $*" )
}
_ans_http() { curl -sf -m 10 -o /dev/null "$1"; }
_ans_date() { date -u -d "$1" +%Y-%m-%dT%H:%M:%SZ; }
# The lease ConfigMap's NAME for a group: a k8s name is RFC 1123 (no `_`), a policy group key may carry
# one (`garage_backup`) — the 2026-12-13 first apply died on "lease not created". The lease's `subject`
# keeps the group key as written.
ans_lease_name() { printf 'upgrade-lease-ansible-%s' "${1//_/-}"; }
_ans_now() { date +%s; }
_ans_sleep() { [ "${1:-0}" -gt 0 ] && sleep "$1"; return 0; }

# ── pure reads (the test feeds them files) ──────────────────────────────────────────────────────
# ans_groups_touched <policy> (files on stdin) → the apply_ansible groups whose `paths` match, sorted.
# rc 1 = the policy could not be read (fail closed: never "touches nothing" — that path STAMPS).
ans_groups_touched() {
  local pol="$1" rows g pat f
  rows="$(_yq -o=json -I=0 '.apply_ansible // {} | to_entries[] | {"g": .key, "p": (.value.paths // [])}' "$pol")" \
    || { echo "policy: apply_ansible unreadable ($pol)" >&2; return 1; }
  local -a files=(); mapfile -t files
  [ -n "$rows" ] || return 0
  while IFS= read -r r; do
    g="$(jq -r .g <<<"$r")"
    while IFS= read -r pat; do
      [ -n "$pat" ] || continue
      for f in "${files[@]}"; do
        [ -n "$f" ] || continue
        # shellcheck disable=SC2254  # the policy's glob, on purpose
        case "$f" in $pat) printf '%s\n' "$g"; continue 3 ;; esac
      done
    done < <(jq -r '.p[]' <<<"$r")
  done <<<"$rows"
}
ans_row() { _yq -o=json -I=0 ".apply_ansible.\"$2\" // \"\"" "$1"; }

# ans_recap <play> <rc> <output-file> → one line per host in the play's PLAY RECAP:
#   <play>\t<host>\t<changed>\t<unreachable>\t<failed>\t<rc>
# A play with no recap (it died before any host: syntax, inventory, interpreter) → one line, host `-`,
# failed 1 — "could not look" is never clean. Connect-error task failures read as unreachable (the
# OPNsense modules run `connection: local`, so a dead node is a task failure — mgmt-probe.sh's rule).
ANS_CONNECT_RE='Got timeout calling|Unable to connect|Connection refused|No route to host|timed out|Name or service not known'
ans_recap() {
  local play="$1" rc="$2" f="$3" clean recap line host counts ch un fl mine
  clean="$(sed -e 's/\x1b\[[0-9;]*m//g' -e 's/\r//g' "$f" 2>/dev/null)"
  recap="$(printf '%s\n' "$clean" | awk '/PLAY RECAP/{f=1; next} f && / : ok=/')"
  if [ -z "$recap" ]; then printf '%s\t-\t0\t0\t1\t%s\n' "$play" "$rc"; return 0; fi
  while IFS= read -r line; do
    host="$(awk '{print $1}' <<<"$line")"; counts="${line#*:}"
    ch="$(sed -n 's/.*changed=\([0-9]*\).*/\1/p' <<<"$counts")"
    un="$(sed -n 's/.*unreachable=\([0-9]*\).*/\1/p' <<<"$counts")"
    fl="$(sed -n 's/.*failed=\([0-9]*\).*/\1/p' <<<"$counts")"
    if [ "${fl:-0}" -gt 0 ] && [ "${un:-0}" = 0 ]; then
      mine="$(printf '%s\n' "$clean" | grep -E "^(failed|fatal): \[$host\]" || true)"
      if [ -n "$mine" ] && ! grep -vqE "$ANS_CONNECT_RE" <<<"$mine"; then un=1; fl=0; fi
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$play" "$host" "${ch:-0}" "${un:-0}" "${fl:-0}" "$rc"
  done <<<"$recap"
}
# ans_judge <recap-file> → ONE line: `clean` | `changed\t<play:host=N …>` | `unreachable\t<play:host …>`
# | `failed\t<play:host …>` (precedence failed > unreachable > changed; a play rc≠0 that is not an
# unreachable host is failed — a timeout kill leaves a partial recap at best)
ans_judge() {
  awk -F'\t' '
    $5 > 0 || ($6 != 0 && $4 == 0) { f = f (f ? " " : "") $1 ":" $2; next }
    $4 > 0 { u = u (u ? " " : "") $1 ":" $2; next }
    $3 > 0 { c = c (c ? " " : "") $1 ":" $2 "=" $3 }
    END { if (f) print "failed\t" f; else if (u) print "unreachable\t" u; else if (c) print "changed\t" c; else print "clean" }' "$1"
}

# ans_run <dir> <phase> <tree> <plays-json> [ansible args…] → runs every play, writes <dir>/<phase>.recap
# (+ one log per play) and prints ans_judge's line. Never fails on its own: the verdict is the line.
ans_run() {
  local d="$1" phase="$2" tree="$3" plays="$4" p log rc; shift 4
  : >"$d/$phase.recap"
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    log="$d/$phase-$(basename "$p" .yml).log"
    _ans_playbook "$tree" "$p" "$@" >"$log" 2>&1; rc=$?
    ans_recap "$p" "$rc" "$log" >>"$d/$phase.recap"
  done < <(jq -r '.[]' <<<"$plays")
  ans_judge "$d/$phase.recap"
}

# ans_health <row-json> → rc 0 every read passed; else one finding per line on stdout
ans_health() {
  local row="$1" u hosts units bad=0
  while IFS= read -r u; do
    [ -n "$u" ] || continue
    _ans_http "$u" || { echo "http: $u did not answer 2xx"; bad=1; }
  done < <(jq -r '.health.http[]?' <<<"$row")
  if [ "$(jq -r '.health.router_node_check // false' <<<"$row")" = true ]; then
    if [ -z "${ANS_NODE:-}" ]; then echo "router_node_check: no target node"; bad=1
    elif ! _ans_node_check "${ANS_NODE#opnsense-}" >"${ANS_D:-/tmp}/node-check.log" 2>&1; then
      echo "router node check: $(grep -c FAIL "${ANS_D:-/tmp}/node-check.log") FAIL line(s) — $(grep FAIL "${ANS_D:-/tmp}/node-check.log" | head -2 | sed 's/^ *FAIL *//' | tr '\n' ';')"; bad=1
    fi
  fi
  hosts="$(jq -r '.hosts // ""' <<<"$row")"; units="$(jq -r '(.health.units // []) | join(" ")' <<<"$row")"
  if [ -n "$units" ]; then
    if [ -z "$hosts" ]; then echo "units: the row names units but no hosts"; bad=1
    elif ! _ans_units "$hosts" $units >/dev/null 2>&1; then echo "units: not all active on $hosts: $units"; bad=1; fi
  fi
  return $bad
}

# ans_tools → ansible-playbook on PATH: the box resolves the clone's devbox.lock pin as data; the jail's
# devbox shell already has it. rc 1 + why on stderr.
ans_tools() {
  if [ -n "${MGMT_BOX:-}" ]; then
    local p; p="$(mgmt_lock_tool "$REPO" ansible ansible-playbook "$ANS_STORE_NAME")" || return 1
    PATH="$p/bin:$PATH"; export PATH
  fi
  command -v ansible-playbook >/dev/null 2>&1 || { echo "ansible-playbook not on PATH" >&2; return 1; }
}

# ans_lease_check <group> → rc 0 none; 1 a LIVE one (in flight); 2 PAST DUE → STOP marker written; 3 unreadable
ans_lease_check() {
  local g="$1" j e m now_
  j="$(_ak -n "$ANS_LEASE_NS" get cm "$(ans_lease_name "$g")" -o json 2>&1)" || { grep -q NotFound <<<"$j" && return 0; return 3; }
  e="$(jq -r '.data["expected-end"] // ""' <<<"$j")"; m="$(jq -r '.data["max-end"] // ""' <<<"$j")"
  [ -n "$m" ] && [ "$e" \> "$m" ] && e="$m"
  now_="$(_ans_date now)"
  [ -n "$e" ] && [ "$e" \> "$now_" ] && return 1
  printf '%s\t%s\t%s\t%s\n' "$(jq -r '.data.sha // "?"' <<<"$j")" "ansible/$g" "-" \
    "stale lease $(ans_lease_name "$g") by $(jq -r '.data.by // "?"' <<<"$j"), expected-end $e passed with no confirm — its actor died or stopped; read the record, then clear (marker + lease)" >"$ADIR/ansible-stopped"
  log "ansible: STOP — lease $(ans_lease_name "$g") is past due ($e) with no actor confirming it; $ADIR/ansible-stopped written"
  return 2
}

# ans_mark <group> <mode> <outcome> <changed-count> — the per-group record emit_metrics publishes
ans_mark() { printf '%s\t%s\t%s\t%s\n' "$(_ans_now)" "$2" "$3" "${4:-0}" >"$ADIR/ansible-last-$1"; }
# ans_post_success <group> <sha> <description> — the group's SUCCESS, the only thing that ends its standing
# refusal on the wire (github-exporter's state model). The re-read marker goes only once the post landed:
# a failed post (or no App token) re-arms it as `success-unposted`, so the next idle tick's re-read reads
# clean again and re-posts — never a refusal left standing with nothing armed to end it.
ans_post_success() {
  if mgmt_post_status "$2" "$CTX" success "$3"; then rm -f "$ADIR/ansible-reread-$1"; return 0; fi
  local first; first="$(cut -f3 "$ADIR/ansible-reread-$1" 2>/dev/null)"
  printf '%s\t%s\t%s\t%s\n' "$2" success-unposted "${first:-$(_ans_epoch)}" "$(_ans_epoch)" >"$ADIR/ansible-reread-$1"
  log "ansible $1: the success post failed — re-read re-armed (success-unposted), the next idle tick re-posts"
  return 1
}
# ans_reread_arm <group> <sha> <rule> — a group refusal the box can RE-VERIFY arms the hourly re-read:
# live drift, a check that failed or did not reach a host, an unhealthy pair, a runner/toolchain the box
# could not start, a STOP (read only after a human clears the marker + lease — ans_reread skips while they
# stand). Those are the refusals whose truthful end is the group reading clean: $ADIR/ansible-reread-<g> = "<sha>\t<rule>", its mtime
# the last read. NOT the security boundary: the row's plays exclude the denied ones, so a clean read of
# them says nothing about what the human owes — that refusal ends with the human apply's stamp.
# Marker fields: <sha>\t<rule>\t<first refused epoch>\t<last posted epoch>. A restatement keeps the first
# epoch (one run); the last-posted epoch drives the re-post below.
ans_reread_arm() {
  # inside a re-read the marker keeps the sha of the refusal it stands for (the waiting-mode match)
  [ "${ANS_REREAD:-0}" = 1 ] && [ -f "$ADIR/ansible-reread-$1" ] && return 0
  local first; first="$(cut -f3 "$ADIR/ansible-reread-$1" 2>/dev/null)"
  printf '%s\t%s\t%s\t%s\n' "$2" "$3" "${first:-$(_ans_epoch)}" "$(_ans_epoch)" >"$ADIR/ansible-reread-$1"
}
_ans_epoch() { date +%s; }   # seam
# A group refusal is not restated after a human stamp, and a still-dirty re-read posts nothing — so its
# only record would age out of the exporter's cold walk (≤500 master commits, ~19 days). Every
# ANS_REPOST_DAYS a still-dirty re-read RE-POSTS it on the commit it read, carrying the run's first epoch
# (`refused since <epoch>`) so the exporter keeps the age (same subject = same run) — never refused-rev.
ANS_REPOST_DAYS="${MGMT_ANSIBLE_REPOST_DAYS:-7}"
_ans_count() { [ "${1%%$'\t'*}" = changed ] || { echo 0; return; }; tr ' ' '\n' <<<"${1#*$'\t'}" | sed -n 's/.*=\([0-9]*\)$/\1/p' | awk '{s+=$1} END {print s+0}'; }

# ── the router row's reads and its LOCAL revert (ADR-152 (2)–(4), step 3) ──────────────────────
# ans_deny_hits <row-json> <files…> → the span files matching the row's `deny_paths` (the security
# boundary: WAN firewall, port forwards, WireGuard, ACME/DNS credentials — a human applies those),
# one per line. The policy-file shape of the sentinel's `deny_paths`, per row (ruled 2026-10-26).
ans_deny_hits() {
  local row="$1" pat f; shift
  while IFS= read -r pat; do
    [ -n "$pat" ] || continue
    for f in "$@"; do
      # shellcheck disable=SC2254  # the policy's glob, on purpose
      case "$f" in $pat) printf '%s\n' "$f" ;; esac
    done
  done < <(jq -r '.deny_paths[]?' <<<"$row") | sort -u
}
# ans_carp_map <vip> → one "<inventory-host>\t<ip>\t<MASTER|BACKUP|…>" line per router node, LIVE (the
# API's CARP status of <vip> — never a static name: which node is BACKUP is the pair's state, not
# config). rc 1 + why on stdout: a node that does not answer, a status unreadable, or hasync's
# config sync switched on (XMLRPC would overwrite a BACKUP-only converge from the un-converged
# MASTER — the BACKUP must hold its own config for ADR-152 (3)'s canary to mean anything).
ans_carp_map() {
  local vip="$1" inv="$REPO/ansible/router-nodes/inventory.yml" rows h ip st sync
  rows="$(_yq -r '.all.children.opnsense.hosts | to_entries[] | "\(.key) \(.value.ansible_host)"' "$inv")" \
    && [ -n "$rows" ] || { echo "router-nodes inventory unreadable"; return 1; }
  while read -r h ip; do
    st="$(_ans_api "$ip" diagnostics/interface/get_vip_status | jq -r --arg v "$vip" \
          '[.rows[]? | select(.subnet == $v and .mode == "carp") | .status] | first // ""')" || st=""
    [ -n "$st" ] || { echo "$h ($ip): CARP status of $vip unreadable"; return 1; }
    sync="$(_ans_api "$ip" core/hasync/get | jq -r '.hasync.synchronizetoip // "?"')" || sync="?"
    [ "$sync" = "?" ] && { echo "$h ($ip): hasync settings unreadable"; return 1; }
    [ -z "$sync" ] || { echo "$h ($ip): hasync config sync to $sync is ON — a BACKUP-only converge would be overwritten"; return 1; }
    printf '%s\t%s\t%s\n' "$h" "$ip" "$st"
  done <<<"$rows"
}
# ans_carp_backup <map> → "<host>\t<ip>" of THE backup; rc 1 + why unless exactly one MASTER + one BACKUP
ans_carp_backup() {
  local m b
  m="$(awk -F'\t' '$3 == "MASTER"' <<<"$1" | grep -c .)"; b="$(awk -F'\t' '$3 == "BACKUP"' <<<"$1" | grep -c .)"
  [ "$m" = 1 ] && [ "$b" = 1 ] && [ "$(grep -c . <<<"$1")" = 2 ] \
    || { echo "the pair is not one MASTER + one BACKUP: $(cut -f1,3 <<<"$1" | tr '\t\n' '= ')"; return 1; }
  awk -F'\t' '$3 == "BACKUP" {print $1 "\t" $2}' <<<"$1"
}

# ── CARP maintenance — the ONE home (the router-config MASTER step below and the firmware MASTER leg,
# mgmt-router-firmware-master.sh). `carp_set_status.php maintenance` over the node's root ssh is a TOGGLE
# that writes `virtualip_carp_maintenancemode` into config.xml; the boot hook rc.syshook.d/early/90-carp
# re-applies demotion 240 at boot, so a node in maintenance comes back from any reboot still in it.
# ans_carp_swap <map> → the same map with MASTER/BACKUP exchanged (what maintenance on the MASTER reads as)
ans_carp_swap() { awk -F'\t' -v OFS='\t' '{ if ($3 == "MASTER") $3 = "BACKUP"; else if ($3 == "BACKUP") $3 = "MASTER"; print }' <<<"$1"; }
# ans_maint_toggle <enter|leave> <demotion> <config flag count> → noop | toggle | inconsistent | unread
#   In maintenance = demotion ≥ 240. FreeBSD's other demotion factors (ifdown, senderr, pfsync bulk —
#   net.inet.carp.*_demotion_factor) are 240 too, so a node demoted for another reason reads ≥ 240 with no
#   flag → `inconsistent` → no toggle (fail closed). The config flag is what the php toggle reads; when the two disagree the toggle's direction is unknowable, so nothing is toggled.
ans_maint_toggle() {
  [[ "$2" =~ ^[0-9]+$ ]] && [[ "$3" =~ ^[0-9]+$ ]] || { echo unread; return; }
  local in=0 cfg=0
  [ "$2" -ge 240 ] && in=1
  [ "$3" -gt 0 ] && cfg=1
  [ "$in" = "$cfg" ] || { echo inconsistent; return; }
  case "$1:$in" in enter:1|leave:0) echo noop ;; enter:0|leave:1) echo toggle ;; *) echo unread ;; esac
}
# ans_skew_preferred <target advskew> <peer advskew> → ok | not-preferred | unread
#   "leave → map == original" relies on the target taking `.1` back by its LOWER advskew (preempt on). A
#   MASTER that is not the skew-preferred node means the pair is failed over (a demoted peer, a link
#   down): a human reads why — nothing enters maintenance on it.
ans_skew_preferred() {
  [[ "$1" =~ ^[0-9]+$ ]] && [[ "$2" =~ ^[0-9]+$ ]] || { echo unread; return; }
  [ "$1" -lt "$2" ] && echo ok || echo not-preferred
}
# ans_skew <ip> → the node's CARP advskew (its ifconfig, root ssh); empty = unread
ans_skew() { _ans_node "$1" 'ifconfig' 2>/dev/null | sed -n 's/.*carp: [A-Z]* vhid [0-9]* advbase [0-9]* advskew \([0-9]*\).*/\1/p' | head -1; }
_ans_maint_state() {
  ANS_SSH_TIMEOUT="$2" _ans_node "$1" 'sysctl -n net.inet.carp.demotion && { grep -c "<virtualip_carp_maintenancemode" /conf/config.xml || test $? -eq 1; }' 2>/dev/null
}
# ans_carp_maint <ip> <enter|leave> [wait-seconds] — CARP maintenance over the node's root ssh, state read first,
# demotion verified after. rc 0 = the node is in the goal state; rc 1 = nothing was toggled (state unread /
# inconsistent / timed out); rc 2 = the toggle was SENT and did not settle — UNCERTAIN: the remote php may
# outlive ssh and still land, so a caller sends no further toggle on it (a second one on top of a pending
# one flips the node the wrong way) and STOPs. Why in ANS_MAINT_WHY. Called directly, never in $(…) — its
# log lines are stdout.
ans_carp_maint() {
  local ip="$1" goal="$2" r dem flg a i
  ANS_MAINT_WHY=""
  # Firmware handback may need to wait out a second 240 from pfsync.
  # Decide from one paired read. Only reads are retryable, never the toggle.
  local wait_s="${3:-0}" remaining deadline=$((SECONDS + ${3:-0}))
  while :; do
    remaining=$((deadline - SECONDS))
    if (( wait_s > 0 && remaining <= 0 )); then
      ANS_MAINT_WHY="maintenance $goal on $ip timed out waiting for readable state and pfsync"; return 1
    fi
    if (( remaining > 10 || wait_s == 0 )); then remaining=10; fi
    r="$(_ans_maint_state "$ip" "$remaining")" || r=""
    dem="$(sed -n 1p <<<"$r")"; flg="$(sed -n 2p <<<"$r")"
    a="$(ans_maint_toggle "$goal" "$dem" "$flg")"
    (( wait_s > 0 )) || break
    remaining=$((deadline - SECONDS))
    (( remaining > 0 )) || continue
    if [ "$a" != unread ] && [ "$dem" != 480 ]; then
      case "$dem" in 0|240) break ;; esac
      ANS_MAINT_WHY="unexpected demotion on $ip: $dem"; return 1
    fi
    log "$ip: demotion ${dem:-unread}, waiting for readable state and pfsync"
    _ans_sleep "$((remaining < 15 ? remaining : 15))"
  done
  case "$a" in
    noop) log "$ip: already $( [ "$goal" = enter ] && echo in || echo out of) maintenance (demotion $dem) — not toggling"; return 0 ;;
    toggle) ;;
    *) ANS_MAINT_WHY="maintenance state on $ip $a (demotion '${dem:-?}', config flag '${flg:-?}') — not toggling"; return 1 ;;
  esac
  ANS_SSH_TIMEOUT=15 _ans_node "$ip" '/usr/local/bin/php /usr/local/opnsense/scripts/interfaces/carp_set_status.php maintenance' >/dev/null 2>&1 ||
    log "WARN the maintenance toggle on $ip returned non-zero — the demotion read decides"
  # A lost reply can mean success. Only observe after the single attempt.
  deadline=$((SECONDS + 25))
  for ((i=1; i<=20; i++)); do
    _ans_sleep 1
    remaining=$((deadline - SECONDS))
    (( remaining > 0 )) || break
    if (( remaining > 5 )); then remaining=5; fi
    r="$(_ans_maint_state "$ip" "$remaining")" || r=""
    (( SECONDS < deadline )) || break
    dem="$(sed -n 1p <<<"$r")"; flg="$(sed -n 2p <<<"$r")"
    [ "$(ans_maint_toggle "$goal" "$dem" "$flg")" = noop ] && { log "maintenance $goal on $ip: demotion $dem (after $i probes)"; return 0; }
  done
  ANS_MAINT_WHY="maintenance $goal on $ip did not settle (demotion '${dem:-?}', config flag '${flg:-?}')"; return 2
}
# ans_live_judge <dns answer> <http code> <bgp established> <bgp baseline> → ok | why — the LIVE half of a
#   router canary / as-MASTER confirm (the serving-rules `check` reads config only). The box rides `.1`: a DNS
#   answer through the VIP and ANY HTTP status over HTTPS through it (never a rate-limited endpoint's 200 —
#   the LAN shares one NAT address) prove the node holding MASTER resolves, forwards and NATs; its BGP must
#   hold at least the sessions it held at preflight.
ans_live_judge() {
  local why=""
  [ -n "$1" ] || why="no DNS answer through the VIP"
  [[ "$2" =~ ^[1-5][0-9][0-9]$ ]] || why="${why:+$why; }HTTPS through the VIP got no HTTP reply ('${2:-nothing}')"
  if [[ "$3" =~ ^[0-9]+$ ]] && [[ "$4" =~ ^[0-9]+$ ]]; then
    [ "$3" -ge "$4" ] || why="${why:+$why; }BGP established $3 < $4 at preflight"
  else why="${why:+$why; }BGP sessions unread ('${3:-}' vs '${4:-}')"; fi
  echo "${why:-ok}"
}
# ans_bgp <node ip> → the node's Established BGP session count (empty = unread)
ans_bgp() { _ans_node "$1" 'vtysh -c "show bgp summary json" 2>/dev/null' 2>/dev/null | jq -r '[.ipv4Unicast.peers[]? | select(.state == "Established")] | length' 2>/dev/null; }
# ans_live <vip> <node ip> <bgp baseline> → ok | why (one retry: the read lands right after a failover)
ans_live() {
  local d h r i
  for i in 1 2; do
    d="$(dig +short +time=3 +tries=2 "@$1" github.com A 2>/dev/null | head -1)"
    h="$(curl -sS -o /dev/null -w '%{http_code}' -m 15 https://github.com/ 2>/dev/null)"
    r="$(ans_live_judge "$d" "$h" "$(ans_bgp "$2")" "$3")"
    [ "$r" = ok ] || [ "$i" = 2 ] && break
    _ans_sleep 15
  done
  echo "$r"
}
# ans_wait_carp <vip> <want map> <deadline-s> — until the pair's CARP map reads <want>; prints the last read.
# Counted in 10 s reads (never a wall-clock loop: the fixtures stub the sleep).
ans_wait_carp() {   # also bounded by the WALL CLOCK: a slow API read must not stretch "300 s" past the lease
  local m="" i=0 n=$(( ($3 + 9) / 10 )) end=$(( $(_ans_now) + $3 ))
  while [ "$i" -lt "$n" ] && [ "$(_ans_now)" -le "$end" ]; do
    m="$(ans_carp_map "$1" 2>/dev/null)" && [ "$m" = "$2" ] && { printf '%s' "$m"; return 0; }
    i=$((i + 1)); _ans_sleep 10
  done
  printf '%s' "$m"; return 1
}

# ── router mutual exclusion: the config converge (this file) vs the firmware legs ──────────────────
# Both sides apply to the same two nodes, so neither starts while the other's lease or STOP stands. The
# ansible records live in $ADIR (MGMT_APPLY_DIR, the apply unit's), the firmware ones in
# $MGMT_ROUTER_DIR/firmware (the firmware unit's) — both units run as root on the box, so each reads the
# other's by its default path.
ANS_FW_LEASES="upgrade-lease-router-firmware-backup upgrade-lease-router-firmware-master"
ans_fw_dir() { printf '%s/firmware' "${MGMT_ROUTER_DIR:-/var/lib/mgmt-router}"; }
ans_apply_dir() { printf '%s' "${ADIR:-${MGMT_APPLY_DIR:-/var/lib/mgmt/apply}}"; }
# ans_lease_state <lease> → rc 0 absent | 1 present (prints "by …, expected-end …") | 2 unreadable
ans_lease_state() {
  local lj
  lj="$(_ak -n "$ANS_LEASE_NS" get cm "$1" -o json 2>&1)"
  if [ $? = 0 ]; then printf '%s, expected-end %s, max-end %s' "$(jq -r '.data.by // "?"' <<<"$lj")" "$(jq -r '.data["expected-end"] // "?"' <<<"$lj")" "$(jq -r '.data["max-end"] // "?"' <<<"$lj")"; return 1; fi
  grep -q NotFound <<<"$lj" && return 0
  return 2
}
# ans_lease_due <ans_lease_state text> → rc 1 in flight (expected-end a timestamp ahead, max-end not
#   passed) | 3 past due — a missing / non-timestamp end reads as PAST DUE (never an endless in-flight)
ans_lease_due() {
  local e x now ts='^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'
  e="${1##*expected-end }"; e="${e%%,*}"; x="${1##*max-end }"; now="$(_ans_date now)"
  [[ "$e" =~ $ts ]] && [ "$e" \> "$now" ] || return 3
  [[ "$x" =~ $ts ]] && [ "$now" \> "$x" ] && return 3
  return 1
}
# ans_router_fw_gate → for the router config converge: rc 0 no firmware lease; 1 a firmware leg in
# flight (expected-end ahead); 3 one past its expected-end (a leg that died or STOPPED — it keeps its
# lease); 2 unreadable. The why on stdout.
ans_router_fw_gate() {
  local l li e
  for l in $ANS_FW_LEASES; do
    li="$(ans_lease_state "$l")"; case $? in
      0) ;;
      1) printf 'router firmware lease %s stands (%s)' "$l" "$li"
         ans_lease_due "$li"; return $? ;;
      *) printf 'router firmware lease %s unreadable' "$l"; return 2 ;;
    esac
  done
}
# ans_router_fw_stopped → rc 0 + the marker's head when a firmware leg's STOP marker stands; rc 1 none
ans_router_fw_stopped() {
  local f
  for f in "$(ans_fw_dir)/backup-stopped" "$(ans_fw_dir)/master-stopped"; do
    [ -s "$f" ] && { printf '%s: %s' "${f##*/}" "$(head -c 200 "$f")"; return 0; }
  done
  return 1
}
# ans_router_cfg_gate [<group>] → for the firmware legs: rc 0 the router config converge is idle; 1 busy
# (why on stdout: its lease — the row's or its MASTER step's — or an ansible STOP naming the router
# row); 2 a lease unreadable
ans_router_cfg_gate() {
  local g="${1:-opnsense}" l li st
  for l in "$(ans_lease_name "$g")" "$(ans_lease_name "$g-master")"; do
    li="$(ans_lease_state "$l")"; case $? in
      0) ;;
      1) printf 'router config lease %s stands (%s)' "$l" "$li"; return 1 ;;
      *) printf 'router config lease %s unreadable' "$l"; return 2 ;;
    esac
  done
  st="$(ans_apply_dir)/ansible-stopped"
  if [ -s "$st" ] && case "$(cut -f2 "$st" | head -1)" in "ansible/$g"|"ansible/$g-master") true ;; *) false ;; esac; then
    printf 'router config converge STOPPED (%s): %s' "$st" "$(cut -f4 "$st" | head -c 200)"; return 1
  fi
  return 0
}

# ── the MASTER step's pure decisions (fixture-tested) ──────────────────────────────────────────────
# ans_master_mode <row mode, after backup-only→on and MGMT_SHADOW> <the row's `master:`> → off | shadow | on
#   The MASTER never runs ahead of its row: a shadow row (or the loop's own shadow) shadows the step too.
ans_master_mode() {
  case "${2:-off}" in
    off) echo off ;;
    shadow) echo shadow ;;
    on) [ "$1" = on ] && echo on || echo shadow ;;
    *) echo invalid ;;
  esac
}
# ans_master_action <mode> <MASTER --check of master> <drift read at its confirmed sha> <preflight>
#   → off | converged | refused\t<rule> | shadow | run
#   check/drift are ans_judge's first word (clean|changed|failed|unreachable; `-` = not read); preflight is
#   `ok` or the refusal's rule. Only a MASTER that differs from master AND held its last declaration
#   AND passes the preflight is converged through maintenance — the BACKUP bracket's rules, per node.
ans_master_action() {
  local mode="$1" ck="$2" dr="$3" pf="$4"
  [ "$mode" = off ] && { echo off; return; }
  case "$ck" in
    clean) echo converged; return ;;
    changed) ;;
    unreachable) printf 'refused\tansible-unreachable\n'; return ;;
    *) printf 'refused\tansible-check-failed\n'; return ;;
  esac
  case "$dr" in
    clean) ;;
    changed) printf 'refused\tansible-live-drift\n'; return ;;
    unreachable) printf 'refused\tansible-unreachable\n'; return ;;
    *) printf 'refused\tansible-check-failed\n'; return ;;
  esac
  [ "$pf" = ok ] || { printf 'refused\t%s\n' "${pf:-ansible-master-preflight}"; return; }
  case "$mode" in shadow) echo shadow ;; on) echo run ;; *) echo off ;; esac
}
# The node-local restore (ADR-152 (2)): armed BEFORE the converge, ON the node, so it fires whether or
# not the box (whose own path rides the router) is still there. Arm = copy the live config.xml aside
# and start a sleeper that, unless cancelled, restores it and reboots the node at its deadline — a
# BACKUP reboot is the pair's proven move (router-move.md drills); it comes back as BACKUP (its skew)
# on the config it had before this apply. The box's ⚓ lease is the OUTER timer (cap_min > revert_min).
# Not reboot-proof (a sleeper, the FU-308 dead-man's shape): a node that reboots mid-bracket comes up
# on the CONVERGED config with nothing armed — the box's confirm then reads it and STOPs on a bad one.
ANS_REVERT_FLAG=/conf/box-revert.armed; ANS_REVERT_COPY=/conf/box-revert.xml
ANS_REVERT_SH=/root/box-revert.sh; ANS_REVERT_PID=/tmp/box-revert.pid; ANS_REVERT_LOG=/root/box-revert.log
ans_revert_arm() {  # <ip> <seconds> <sha> → rc 0 armed (prints the history head it copied over)
  local ip="$1" secs="$2" sha="$3"
  printf '%s\n' '#!/bin/sh' \
    "# armed $(date -u +%FT%TZ) by mgmt/scripts/mgmt-ansible.sh (box BACKUP converge to ${sha:0:12}, ADR-152 (2))" \
    "sleep $secs" \
    "if [ -f $ANS_REVERT_FLAG ]; then" \
    "  echo \"\$(date -u +%FT%TZ) box-revert FIRED after ${secs}s: restoring $ANS_REVERT_COPY (the pre-apply config) and rebooting\" >> $ANS_REVERT_LOG" \
    "  rm -f $ANS_REVERT_FLAG; cp $ANS_REVERT_COPY /conf/config.xml && sync && /sbin/shutdown -r now" \
    "fi" \
    "rm -f $ANS_REVERT_PID" \
  | _ans_node "$ip" "[ -f $ANS_REVERT_FLAG ] && { echo 'a box-revert is already armed'; exit 1; }
      cp /conf/config.xml $ANS_REVERT_COPY && touch $ANS_REVERT_FLAG && cat > $ANS_REVERT_SH && chmod +x $ANS_REVERT_SH || exit 1
      nohup $ANS_REVERT_SH >/dev/null 2>&1 </dev/null & echo \$! > $ANS_REVERT_PID; sleep 0.3
      kill -0 \$(cat $ANS_REVERT_PID) 2>/dev/null || { rm -f $ANS_REVERT_FLAG; echo 'sleeper did not start'; exit 1; }
      echo \"\$(date -u +%FT%TZ) armed (${secs}s, ${sha:0:12}); history head \$(ls -t /conf/backup | head -1)\" >> $ANS_REVERT_LOG
      echo \"armed; history head \$(ls -t /conf/backup | head -1)\""
}
ans_revert_cancel() {  # <ip> → rc 0 cancelled (nothing armed is also rc 0, said so)
  _ans_node "$1" "rm -f $ANS_REVERT_FLAG; p=\$(cat $ANS_REVERT_PID 2>/dev/null); [ -n \"\$p\" ] && kill \$p 2>/dev/null
    rm -f $ANS_REVERT_PID $ANS_REVERT_COPY; echo \"\$(date -u +%FT%TZ) cancelled (confirmed)\" >> $ANS_REVERT_LOG; echo cancelled"
}

# ── the bracket ─────────────────────────────────────────────────────────────────────────────────
# ans_reread <policy> <sha> [<refused-sha>] — the STANDING-REFUSAL RE-READ (docs/management-box.md §Ansible
# applies). A group refusal the box can re-verify (ans_reread_arm) is otherwise re-read only when a later
# span touches the group's paths — after a hand converge that can be weeks, and the refusal stands on the
# wire all that time. So on an idle tick (the caller: mgmt-apply.sh), at most ONE armed group whose last
# read is older than its row's `reread_min` (default 60) runs ans_bracket's own target read with
# ANS_REREAD=1 and an empty span: clean → the bracket's clean branch (confirmed sha = <sha>, the group's
# success posted on <sha>); still dirty → nothing posted. Skipped while ansible applies are STOPPED or the
# group's lease is held. <refused-sha>: the loop is waiting on a refusal — only the group refused AT that
# sha qualifies, and a clean read lifts refused-rev so the next tick runs the span on. Returns 0 always.
ans_reread() {
  local pol="$1" sha="$2" refused="${3:-}" f g row every m now due="" oldest=""
  now="$(date +%s)"
  for f in "$ADIR"/ansible-reread-*; do
    [ -f "$f" ] || continue
    g="${f##*/ansible-reread-}"
    if [ -n "$refused" ]; then   # waiting: only the group whose refusal wrote refused-rev at that sha
      [ "$(cut -f1 "$f")" = "$refused" ] && case "$(cat "$ADIR/refused-desc" 2>/dev/null)" in "ansible $g: "*) true ;; *) false ;; esac || continue
    fi
    row="$(ans_row "$pol" "$g" 2>/dev/null)" && [ -n "$row" ] && [ "$row" != '""' ] || continue
    every="$(jq -r '.reread_min // 60' <<<"$row")"; m="$(stat -c %Y "$f")"
    [ $(( now - m )) -ge $(( every * 60 )) ] || continue
    if [ -z "$due" ] || [ "$m" -lt "$oldest" ]; then due="$g"; oldest="$m"; fi
  done
  [ -n "$due" ] || return 0
  g="$due"; touch "$ADIR/ansible-reread-$g"
  [ -s "$ADIR/ansible-stopped" ] && { log "ansible $g: re-read skipped — ansible applies are STOPPED"; return 0; }
  ans_lease_check "$g" || { log "ansible $g: re-read skipped — lease $(ans_lease_name "$g") held or unreadable"; return 0; }
  log "ansible $g: re-reading the standing refusal ($(cut -f2 "$ADIR/ansible-reread-$g")) against ${sha:0:8}"
  # a subshell: the bracket's refusal paths LOG here (a still-refused re-read posts nothing, writes no refused-rev)
  ( refuse() { log "ansible $g: re-read: still refused — $2 (nothing posted)"; }
    ANS_REREAD=1 ans_bracket "$pol" "$g" "$sha" "$sha" ) || true
  [ -n "$refused" ] && [ ! -e "$ADIR/ansible-reread-$g" ] && rm -f "$ADIR/refused-rev"
  # still standing and not merely an unposted success: re-post every ANS_REPOST_DAYS (the age travels along)
  local f="$ADIR/ansible-reread-$g" rule first lastp
  if [ -e "$f" ]; then
    IFS=$'\t' read -r _ rule first lastp <"$f"
    if [ "$rule" != success-unposted ] && [ $(( $(_ans_epoch) - ${lastp:-0} )) -ge $(( ANS_REPOST_DAYS * 86400 )) ]; then
      if mgmt_post_status "$sha" "$CTX" failure "ansible $g: $rule still stands (re-read: live differs from master) — refused since ${first:-0} — human"; then
        printf '%s\t%s\t%s\t%s\n' "$(cut -f1 "$f")" "$rule" "$first" "$(_ans_epoch)" >"$f"
      fi
    fi
  fi
  return 0
}

# _ans_lease_json <lease> <subject> <chart> <sha> <from> <end> <window> <node> — the ⚓ lease ConfigMap
_ans_lease_json() {
  jq -n --arg n "$1" --arg ns "$ANS_LEASE_NS" --arg l "$ANS_LEASE_LABEL" --arg subj "$2" --arg chart "$3" \
        --arg sha "$4" --arg from "$5" --arg to "$4" --arg end "$6" --arg w "$7" --arg node "$8" \
    '{apiVersion:"v1", kind:"ConfigMap", metadata:{name:$n, namespace:$ns, labels:{($l):"true"}},
      data:{subject:$subj, chart:$chart, sha:$sha, from:$from, to:$to, "expected-end":$end, "max-end":$end,
            by:"mgmt-apply", reason:("box ansible bracket under window " + $w + " — forward only (ADR-152): an expired lease here is a STOP, never a revert PR" + (if $node != "" then "; target " + $node + " (its node-local restore is the revert)" else "" end))}}'
}

# ── the MASTER step (ADR-152 step 3's rolling part; docs/management-box.md §"Router config converge —
# the rolling path") ───────────────────────────────────────────────────────────────────────────────
# Runs inside ans_bracket for a `target: carp-backup` row whose `master:` is shadow|on, ONLY after the
# BACKUP part confirmed (applied + confirmed, or already clean): the converged BACKUP is the canary.
#   read      the MASTER's own `--check` of master (`--limit <master>`, its script-env): clean → nothing
#   drift     the plays at $ADIR/ansible-confirmed-<g>-master (else the previous master) clean on it —
#             the MASTER's own record: it was hand-converged, so the BACKUP's says nothing about it
#   preflight no firmware lease / STOP marker, the MASTER is the skew-preferred node, `check` ok on both
#   shadow    the would-be in the journal + ans_mark <g>-master; nothing touched
#   begin     a stale <g>-master lease = STOP; window + ⚓ lease upgrade-lease-ansible-<g>-master (master_cap_min)
#   enter     CARP maintenance on the MASTER → the map reads SWAPPED → settle → CANARY: `check` on the
#             peer, now MASTER under real load. Fail → leave, map == original, STOP (nothing applied)
#   arm       the node-local restore on the old MASTER — now BACKUP, IN maintenance, so the copy carries
#             the flag: if it fires it reboots into maintenance = BACKUP (the safe state). No arm → leave, PROBE-FAIL
#   apply     the plays its read measured changed, settle, confirm: --check clean + `check` + map still
#             swapped → cancel the restore → LEAVE → map == original → `check` as MASTER → confirmed
#   STOP      before the cancel: the restore stays ARMED, the node stays in maintenance, the peer serves.
#             After the leave: re-enter maintenance. Lease + window kept, $ADIR/ansible-stopped (subject
#             ansible/<g>-master) — MgmtAnsibleApplyStopped, the router firmware legs refuse too.
# Returns ans_bracket's codes. The helpers below read its locals (bash's dynamic scope).
_ans_mrefuse() {  # <rule> <why> → 0 (shadow: said only) | 3 (refused)
  ans_mark "$mg" "$mode" refused "${n:-0}"
  [ "$mode" = shadow ] && { log "[shadow] ansible $g MASTER step: would REFUSE — $1: $2"; return 0; }
  ans_reread_arm "$g" "$sha" "$1"
  refuse "$sha" "ansible $g: MASTER step: $1 — $2 — human"; return 3
}
_ans_mstop() {  # <why> → 2: lease + window kept, the marker, the status
  printf '%s\t%s\t%s\t%s\n' "$sha" "ansible/$mg" "$d" "$1" >"$ADIR/ansible-stopped"
  ans_mark "$mg" "$mode" stopped "${n:-0}"
  log "ansible $g: MASTER step STOPPED — $1 — lease $lease KEPT, window $wid LEFT OPEN, $ADIR/ansible-stopped written"
  ans_reread_arm "$g" "$sha" ansible-stopped
  mgmt_post_status "$sha" "$CTX" failure "ansible $g: MASTER step STOPPED: $1"
  return 2
}
_ans_munsure() {  # <enter|leave> <context> — an UNCERTAIN toggle (ans_carp_maint rc 2): STOP, nothing further sent
  _ans_mstop "$2UNCERTAIN maintenance $1 on $mnode ($ANS_MAINT_WHY) — the toggle may still land, no further toggle sent; read its demotion and the pair before anything else"
}
_ans_mback_out() {  # <why> — nothing applied yet: leave maintenance; the map back → STOP; not back → re-enter, STOP
  local c mrc=0
  ans_carp_maint "$mip" leave || mrc=$?
  if [ "$mrc" = 2 ]; then _ans_munsure leave "$1; nothing applied; backing out: "; return 2; fi
  [ "$mrc" = 0 ] || log "$ANS_MAINT_WHY"
  if c="$(ans_wait_carp "$vip" "$carp0" 300)"; then
    _ans_mstop "$1; out of maintenance, $mnode MASTER again — nothing applied"
  else
    ans_carp_maint "$mip" enter || log "$ANS_MAINT_WHY"
    _ans_mstop "$1; leaving maintenance did not restore the map ($(cut -f1,3 <<<"$c" | tr '\t\n' '= ')) — re-entered maintenance, $bnode serves"
  fi
}
ans_master_step() {
  local row="$1" g="$2" sha="$3" last="$4" rmode="$5" d="$6"
  local mode mg="$2-master" vip plays revmin mcap walerts settle carp0 carp1 c b mnode mip bnode bip
  local j n=0 ck dr="-" pf="-" pfwhy="" jb conf base act lease="" wid="" end rvline ja jc hf aplays cl ts ps
  ANS_MASTER_NOTE=""
  mode="$(ans_master_mode "$rmode" "$(jq -r '.master // "off"' <<<"$row")")"
  [ "$mode" = off ] && return 0
  vip="$(jq -r '.vip // "192.168.2.1"' <<<"$row")"; plays="$(jq -c '.plays // []' <<<"$row")"
  revmin="$(jq -r '.revert_min // 0' <<<"$row")"; mcap="$(jq -r '.master_cap_min // 75' <<<"$row")"
  walerts="$(jq -r '(.window_alerts // ["none"]) | join(",")' <<<"$row")"; settle="$(jq -r '.settle_s // 0' <<<"$row")"
  # the pair, read again (the BACKUP part's apply took minutes)
  if ! carp0="$(ans_carp_map "$vip")" || ! b="$(ans_carp_backup "$carp0")"; then
    _ans_mrefuse ansible-pair-unhealthy "${b:-$carp0}"; return $?
  fi
  bnode="${b%%$'\t'*}"; bip="${b#*$'\t'}"
  mnode="$(awk -F'\t' '$3 == "MASTER" {print $1}' <<<"$carp0")"; mip="$(awk -F'\t' '$3 == "MASTER" {print $2}' <<<"$carp0")"
  printf '%s\n' "$carp0" >"$d/master-carp-before.tsv"
  ANS_LIMIT="$mnode"; ANS_NODE="$mnode"; ANS_SCRIPT_ENV="$d/script-master.env"
  _ans_script_env "${mnode#opnsense-}" >"$ANS_SCRIPT_ENV" 2>"$d/script-master-env.err" \
    || { log "PROBE-FAIL: ansible $g: MASTER step: script-env for $mnode unreadable ($(tail -1 "$d/script-master-env.err"))"; return 1; }
  log "ansible $g: MASTER step ($mode) — target the CARP MASTER $mnode ($mip); $bnode (converged) serves while it is in maintenance"
  j="$(ans_run "$d" mtarget "$REPO" "$plays" --check --diff)"; n="$(_ans_count "$j")"; ck="${j%%$'\t'*}"
  log "ansible $g: MASTER --check at ${sha:0:8} → ${j//$'\t'/ — }"
  if [ "$ck" = clean ]; then
    ans_mark "$mg" "$mode" converged 0
    printf '%s' "$sha" >"$ADIR/ansible-confirmed-$mg"   # an observation, in any mode (the drift read's next baseline)
    ANS_MASTER_NOTE="; MASTER $mnode matches master"
    log "ansible $g: the MASTER $mnode already matches master — nothing to apply"; return 0
  fi
  # the re-read stops at the read, as the BACKUP's does: shadow is only a record, `on` keeps the refusal
  if [ "${ANS_REREAD:-0}" = 1 ]; then
    # a MASTER that is merely behind is not a refusal: only an EXISTING refusal mark is kept
    if [ "$mode" = shadow ]; then ans_mark "$mg" "$mode" shadow "$n"; return 0; fi
    [ "$(cut -f3 "$ADIR/ansible-last-$mg" 2>/dev/null)" = refused ] || { log "ansible $g: re-read: the MASTER $mnode is behind master — no refusal stands for it, the next span converges it"; return 0; }
    ans_mark "$mg" "$mode" refused "$n"
    log "ansible $g: re-read: the MASTER $mnode still differs from master — the refusal stands, nothing posted"; return 3
  fi
  if [ "$ck" = changed ]; then
    grep -hE '^(changed|---|\+\+\+|[-+@])' "$d"/mtarget-*.log 2>/dev/null | head -60 | sed 's/^/    /'
    conf="$(cat "$ADIR/ansible-confirmed-$mg" 2>/dev/null)"; conf="${conf:-$last}"
    base="$d/mbase"
    if ! git -C "$REPO" worktree add --quiet --detach "$base" "$conf" 2>"$d/mbase.err"; then
      log "PROBE-FAIL: ansible $g: MASTER step: worktree at ${conf:0:8} failed ($(tail -1 "$d/mbase.err"))"; return 1
    fi
    jb="$(ans_run "$d" mbase "$base" "$plays" --check)"
    git -C "$REPO" worktree remove --force "$base" 2>/dev/null || true
    dr="${jb%%$'\t'*}"
    log "ansible $g: MASTER --check at ${conf:0:8} (the declaration it should hold) → ${jb//$'\t'/ — }"
    [ "$dr" = clean ] && printf '%s' "$conf" >"$ADIR/ansible-confirmed-$mg"
  fi
  if [ "$ck" = changed ] && [ "$dr" = clean ]; then   # the preflight — read-only, in shadow too
    pf=ok
    local fwrc; pfwhy="$(ans_router_fw_gate)"; fwrc=$?
    case "$fwrc" in
      0) ;;
      3) pf=router-firmware-busy ;;
      *) log "PROBE-FAIL: ansible $g: MASTER step: $pfwhy — not begun; the next tick retries"; return 1 ;;
    esac
    if [ "$pf" = ok ]; then
      if pfwhy="$(ans_router_fw_stopped)"; then pf=router-firmware-stopped
      else
        ts="$(ans_skew "$mip")"; ps="$(ans_skew "$bip")"
        case "$(ans_skew_preferred "$ts" "$ps")" in
          ok) local x lv
              for x in "$mnode" "$bnode"; do
                _ans_node_check "${x#opnsense-}" >"$d/mpre-check-${x#opnsense-}.log" 2>&1 \
                  || { pf=ansible-pair-check-failed; pfwhy="$x fails the serving-rules check before any change: $(grep FAIL "$d/mpre-check-${x#opnsense-}.log" | head -2 | sed 's/^ *FAIL *//' | tr '\n' ';')"; break; }
              done
              if [ "$pf" = ok ]; then
                ANS_BGP_M="$(ans_bgp "$mip")"; ANS_BGP_B="$(ans_bgp "$bip")"
                lv="BGP unread on $mnode ('${ANS_BGP_M:-}')"
                [[ "$ANS_BGP_M" =~ ^[0-9]+$ ]] && lv="$(ans_live "$vip" "$mip" "$ANS_BGP_M")"
                [ "$lv" = ok ] && [[ "$ANS_BGP_B" =~ ^[0-9]+$ ]] \
                  || { pf=ansible-pair-check-failed; pfwhy="the live reads fail before any change (${lv}; $bnode BGP '${ANS_BGP_B:-unread}')"; }
              fi ;;
          *)  pf=ansible-master-not-preferred
              pfwhy="$mnode is not the skew-preferred MASTER (advskew '${ts:-?}' vs the peer's '${ps:-?}') — the pair is failed over" ;;
        esac
      fi
    fi
  fi
  act="$(ans_master_action "$mode" "$ck" "$dr" "$pf")"
  case "$act" in
    refused*)
      local rule="${act#*$'\t'}" why
      case "$rule" in
        ansible-live-drift) why="$mnode differs from ${conf:0:8} before this span (${jb#*$'\t'})" ;;
        ansible-check-failed|ansible-unreachable)
          if [ "$ck" != changed ]; then why="--check of master on $mnode: ${j#*$'\t'}"; else why="the plays at ${conf:0:8} on $mnode: ${jb#*$'\t'}"; fi ;;
        *) why="$pfwhy" ;;
      esac
      _ans_mrefuse "$rule" "$why"; return $? ;;
    shadow)
      ans_mark "$mg" "$mode" shadow "$n"
      log "[shadow] ansible $g: MASTER step would converge $mnode ${conf:0:8} → ${sha:0:8} — ${j#*$'\t'}: window + lease $(ans_lease_name "$mg") (${mcap}m), maintenance enter → canary check on $bnode as MASTER → restore armed (${revmin}m) → apply → confirm → cancel → leave → check as MASTER"
      return 0 ;;
    run) ;;
    *) log "ansible $g: MASTER step: no action ($act)"; return 0 ;;
  esac

  # begin: a stale lease of the step is a STOP; then the window and the lease
  ans_lease_check "$mg"; case $? in
    1) log "PROBE-FAIL: ansible $g: lease $(ans_lease_name "$mg") still in flight — MASTER step not begun"; return 1 ;;
    2) ans_reread_arm "$g" "$sha" ansible-stopped
       refuse "$sha" "ansible $g: MASTER step STOPPED — a stale lease $(ans_lease_name "$mg") (see $ADIR/ansible-stopped)"; return 3 ;;
    3) log "PROBE-FAIL: ansible $g: lease $(ans_lease_name "$mg") unreadable — MASTER step not begun"; return 1 ;;
  esac
  _awin open --reason "box ansible apply: $g on the MASTER $mnode ${conf:0:8} → ${sha:0:8} through CARP maintenance — mgmt/scripts/mgmt-ansible.sh (ADR-152 step 3)" \
    --alerts "$walerts" --minutes "$(( mcap + 30 ))" \
    --note "$bnode serves .1 while $mnode is in maintenance; a bad confirm STOPS with $mnode left in maintenance and its node-local restore armed (lease + window kept, MgmtAnsibleApplyStopped)" \
    >"$d/mwindow-open.log" 2>&1 || { log "PROBE-FAIL: ansible $g: MASTER step window did not open ($(tail -1 "$d/mwindow-open.log"))"; return 1; }
  wid="$(sed -n 's/^✓ window \([^ ]*\) open .*/\1/p' "$d/mwindow-open.log" | head -1)"
  [ -n "$wid" ] || { log "PROBE-FAIL: ansible $g: MASTER step window id unreadable"; return 1; }
  lease="$(ans_lease_name "$mg")"; end="$(_ans_date "+${mcap} minutes")"
  _ans_lease_json "$lease" "ansible/$mg" "$mg" "$sha" "$conf" "$end" "$wid" "$mnode" >"$d/mlease.json"
  if ! _ak create -f "$d/mlease.json" >/dev/null 2>"$d/mlease.err"; then
    log "PROBE-FAIL: ansible $g: MASTER step lease not created ($(tail -c 200 "$d/mlease.err")) — closing the window, not applying"
    _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1 || true; return 1
  fi
  log "ansible $g: MASTER step begun — window $wid, lease $ANS_LEASE_NS/$lease (expected-end $end)"
  if ! pfwhy="$(ans_router_fw_gate)"; then   # read again now that ours stands (as the BACKUP part does)
    log "PROBE-FAIL: ansible $g: $pfwhy — appeared while the MASTER step read; lease deleted, window closed, not begun"
    _ak -n "$ANS_LEASE_NS" delete cm "$lease" >/dev/null 2>&1 || true
    _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1 || true; return 1
  fi

  # enter maintenance → the map swaps → canary on the peer, now MASTER
  local mrc=0
  ans_carp_maint "$mip" enter || mrc=$?
  if [ "$mrc" = 2 ]; then _ans_munsure enter "nothing applied; "; return 2; fi
  if [ "$mrc" != 0 ]; then _ans_mback_out "maintenance enter failed ($ANS_MAINT_WHY)"; return 2; fi
  carp1="$(ans_carp_swap "$carp0")"
  if ! c="$(ans_wait_carp "$vip" "$carp1" 300)"; then
    _ans_mback_out "the pair did not swap in maintenance (read $(cut -f1,3 <<<"$c" | tr '\t\n' '= '))"; return 2
  fi
  log "ansible $g: $mnode in maintenance, $bnode MASTER — canary settle ${settle}s"
  _ans_sleep "$settle"
  if ! _ans_node_check "${bnode#opnsense-}" >"$d/canary-check.log" 2>&1; then
    sed 's/^/    /' "$d/canary-check.log"
    _ans_mback_out "CANARY: $bnode as MASTER failed its serving-rules check ($(grep -c FAIL "$d/canary-check.log") FAIL line(s))"; return 2
  fi
  local lv; lv="$(ans_live "$vip" "$bip" "$ANS_BGP_B")"
  [ "$lv" = ok ] || { _ans_mback_out "CANARY: $bnode as MASTER failed live ($lv)"; return 2; }
  log "ansible $g: canary ok — $bnode serves as MASTER on the converged config (check, DNS + HTTPS through .1, BGP $ANS_BGP_B)"
  # the node-local restore, armed IN maintenance (the copy carries the flag) — no arm, no apply
  # an arm failure after maintenance was entered is a STOP, never a retry: a retry would swap the pair
  # every tick (and a leftover armed flag survives a reboot)
  if ! rvline="$(ans_revert_arm "$mip" "$(( revmin * 60 ))" "$sha" 2>&1)"; then
    _ans_mback_out "the node-local restore did not arm on $mnode ($rvline) — nothing applied"; return 2
  fi
  log "ansible $g: node-local restore ARMED on $mnode — fires in ${revmin}m unless confirmed ($rvline)"

  # apply (only the plays its read measured changed) → confirm in maintenance
  aplays="$(jq -c --argjson ch "$(awk -F'\t' '$3 > 0 {print $1}' "$d/mtarget.recap" | jq -Rn '[inputs]')" \
    '[.[] | select(. as $p | $ch | index($p))]' <<<"$plays")"
  log "ansible $g: applying $(jq -r 'join(" ")' <<<"$aplays") to $mnode (the rest read changed=0)"
  ja="$(ans_run "$d" mapply "$REPO" "$aplays")"
  log "ansible $g: MASTER APPLY → ${ja//$'\t'/ — }"
  _ans_sleep "$settle"
  jc="$(ans_run "$d" mconfirm "$REPO" "$plays" --check)"
  log "ansible $g: MASTER confirm --check → ${jc//$'\t'/ — }"
  hf=""
  _ans_node_check "${mnode#opnsense-}" >"$d/mconfirm-check.log" 2>&1 \
    || hf="router node check on $mnode: $(grep -c FAIL "$d/mconfirm-check.log") FAIL line(s)"
  c="$(ans_carp_map "$vip" 2>&1)" || true
  [ "$c" = "$carp1" ] || hf="${hf:+$hf; }carp: the pair moved in maintenance — want $(cut -f1,3 <<<"$carp1" | tr '\t\n' '= ') read $(cut -f1,3 <<<"$c" | tr '\t\n' '= ')"
  { echo "box ansible MASTER step $g on $mnode ${conf:0:8} → ${sha:0:8}  window $wid  lease $lease"
    echo "== target --check: $j"; echo "== apply: $ja"; echo "== confirm --check: $jc"; echo "== health: ${hf:-ok}"; } >"$d/master-summary.txt"
  if [ "${ja%%$'\t'*}" = failed ] || [ "${ja%%$'\t'*}" = unreachable ] || [ "$jc" != clean ] || [ -n "$hf" ]; then
    _ans_mstop "apply ${ja%%$'\t'*}; confirm --check ${jc%%$'\t'*}${hf:+; $hf}; $mnode stays IN maintenance ($bnode serves) and its node-local restore stays ARMED — it restores the pre-apply config (copied in maintenance) and reboots into maintenance = BACKUP"
    return 2
  fi
  cl="$(ans_revert_cancel "$mip" 2>&1)" || cl="FAILED: $cl"
  log "ansible $g: node-local restore on $mnode: $cl"
  case "$cl" in *cancelled*) ;; *)
    _ans_mstop "confirmed in maintenance, but the node-local restore could not be cancelled ($cl) — it will restore the pre-apply config; $mnode stays in maintenance"
    return 2 ;;
  esac
  # leave → the map is the original again → the check as MASTER
  if ! ans_carp_maint "$mip" leave; then
    _ans_mstop "converged + confirmed, but leaving maintenance failed ($ANS_MAINT_WHY) — $bnode serves"; return 2
  fi
  if ! c="$(ans_wait_carp "$vip" "$carp0" 300)"; then
    ans_carp_maint "$mip" enter || log "$ANS_MAINT_WHY"
    _ans_mstop "converged + confirmed, but after leaving maintenance the map read $(cut -f1,3 <<<"$c" | tr '\t\n' '= ') — re-entered maintenance, $bnode serves"; return 2
  fi
  _ans_sleep "$settle"
  lv=ok
  _ans_node_check "${mnode#opnsense-}" >"$d/mmaster-check.log" 2>&1 \
    || lv="serving-rules check: $(grep -c FAIL "$d/mmaster-check.log") FAIL line(s)"
  [ "$lv" = ok ] && lv="$(ans_live "$vip" "$mip" "$ANS_BGP_M")"
  if [ "$lv" != ok ]; then
    local ho="re-entered maintenance, $bnode serves"
    if ! ans_carp_maint "$mip" enter; then ho="re-entering maintenance FAILED ($ANS_MAINT_WHY) — $mnode may still hold .1"
    elif ! c="$(ans_wait_carp "$vip" "$carp1" 300)"; then ho="re-entered maintenance but the pair did not swap (read $(cut -f1,3 <<<"$c" | tr '\t\n' '= ')) — $mnode may still hold .1"; fi
    _ans_mstop "as MASTER again $mnode failed ($lv) — $ho; the converged config stays (the restore was cancelled)"; return 2
  fi
  _ak -n "$ANS_LEASE_NS" delete cm "$lease" >/dev/null 2>&1 || log "ansible $g: WARN lease $lease not deleted — the lease loop reads it as ansible_stopped at expiry"
  _awin close --id "$wid" >/dev/null 2>&1 || log "ansible $g: WARN window $wid not closed — it lapses at its until"
  printf '%s' "$sha" >"$ADIR/ansible-confirmed-$mg"
  ans_mark "$mg" "$mode" applied "$n"
  ANS_MASTER_NOTE="; MASTER $mnode converged through maintenance ($n change(s))"
  log "ansible $g: MASTER step CONFIRMED ${sha:0:8} on $mnode — MASTER again, check ok; lease deleted, window closed"
  return 0
}

# ans_bracket <policy> <group> <sha> <last> → see the header's return codes. Uses refuse() + mgmt_post_status
# from the caller (mgmt-apply.sh) and REPO (its clone, reset to <sha>).
ans_bracket() {
  local pol="$1" g="$2" sha="$3" last="$4" row mode plays cap hosts walerts d base j jb n conf wid lease end
  local target revmin node="" nodeip="" carp0="" rvline=""
  ANS_LIMIT=""; ANS_PY=""; ANS_SCRIPT_ENV=""; ANS_NODE=""; ANS_D=""; ANS_MASTER_NOTE=""
  row="$(ans_row "$pol" "$g")" && [ -n "$row" ] && [ "$row" != '""' ] \
    || { refuse "$sha" "policy: ansible $g row unreadable — human apply"; return 3; }
  mode="$(jq -r '.mode // "shadow"' <<<"$row")"; plays="$(jq -c '.plays // []' <<<"$row")"
  cap="$(jq -r '.cap_min // 30' <<<"$row")"; hosts="$(jq -r '.hosts // ""' <<<"$row")"
  walerts="$(jq -r '(.window_alerts // ["none"]) | join(",")' <<<"$row")"
  [ "$(jq 'length' <<<"$plays")" -gt 0 ] || { refuse "$sha" "policy: ansible $g row names no plays — human"; return 3; }
  target="$(jq -r '.target // ""' <<<"$row")"; revmin="$(jq -r '.revert_min // 0' <<<"$row")"
  # backup-only = on, for a row whose target is the CARP BACKUP (ROADMAP §Deploy paths step 3); the
  # MASTER is reached ONLY by the row's `master:` key (off | shadow | on — ans_master_step), after the
  # BACKUP part confirmed
  case "$mode:$target" in
    on:|shadow:*|backup-only:carp-backup) ;;
    *) refuse "$sha" "policy: ansible $g mode '$mode' with target '${target:-none}' is not on|shadow|backup-only(carp-backup) — human"; return 3 ;;
  esac
  [ "$target" = carp-backup ] && [ "$revmin" -ge "$cap" ] && { refuse "$sha" "policy: ansible $g revert_min ($revmin) must be below cap_min ($cap) — the lease is the OUTER timer"; return 3; }
  local mkey mcap; mkey="$(jq -r '.master // "off"' <<<"$row")"; mcap="$(jq -r '.master_cap_min // 75' <<<"$row")"
  if [ "$mkey" != off ]; then
    case "$target:$mkey" in carp-backup:shadow|carp-backup:on) ;;
      *) refuse "$sha" "policy: ansible $g master '$mkey' with target '${target:-none}' is not off|shadow|on on a carp-backup row — human"; return 3 ;;
    esac
    # the MASTER step's lease is the OUTER timer of its restore too: before the arm, maintenance enter +
    # swap + the canary (≤ ~13 min); after the cancel, leave + swap back + the check as MASTER (≤ ~11)
    [ "$revmin" -gt 0 ] && [ "$mcap" -ge $(( revmin + 25 )) ] \
      || { refuse "$sha" "policy: ansible $g master_cap_min ($mcap) must be ≥ revert_min ($revmin) + 25, revert_min > 0 — the lease is the OUTER timer"; return 3; }
  fi
  [ "$mode" = backup-only ] && mode=on
  # the loop's own SHADOW (no App token, or MGMT_SHADOW=1) shadows every row: nothing is applied
  [ "${MGMT_SHADOW:-0}" = 1 ] && mode=shadow
  d="${MGMT_ANSIBLE_DIR:-$ADIR/ansible}/$(date -u +%Y%m%dT%H%M%SZ)-$g-${sha:0:8}"; mkdir -p "$d" || { log "PROBE-FAIL: ansible $g: record dir $d not writable"; return 1; }
  ANS_D="$d"
  # the security boundary (ADR-152 (4)): a span touching a row's deny_paths is a human's, whatever else it holds
  local -a span=(); local sf hits
  sf="$(git -C "$REPO" log --name-only --format= "${last}..${sha}" -- 2>/dev/null; git -C "$REPO" diff --name-only "$last" "$sha" -- 2>/dev/null)"
  [ -n "$sf" ] && mapfile -t span < <(grep . <<<"$sf" | sort -u)
  hits="$(ans_deny_hits "$row" "${span[@]}")"
  if [ -n "$hits" ]; then
    ans_mark "$g" "$mode" refused 0
    [ "$mode" = shadow ] && { log "[shadow] ansible $g: would REFUSE — security-boundary: $(tr '\n' ' ' <<<"$hits")"; return 0; }
    # subject `stage 1`: the deny_paths check is stage 1's shape (a verdict on the SPAN, not on live), so on
    # the wire it stands while restated and ends with the human apply's stamp (mgmt_post_human_stamp)
    refuse "$sha" "stage 1: security-boundary (ansible $g) — the span touches $(grep -c . <<<"$hits") denied path(s) (WAN firewall/port forwards/WireGuard/ACME-DNS creds) — a human applies" "$hits"; return 3
  fi
  if [ "$mode" = on ] && [ -s "$ADIR/ansible-stopped" ]; then
    ans_reread_arm "$g" "$sha" ansible-stopped
    refuse "$sha" "ansible $g: ansible applies STOPPED since $(cut -f2,4 "$ADIR/ansible-stopped" | tr '\t' ' ' | head -c 80) — a human reads the record, then rm $ADIR/ansible-stopped"
    return 3
  fi
  if ! ans_tools 2>"$d/tools.err"; then
    log "ansible $g: toolchain unresolvable: $(tail -1 "$d/tools.err")"
    [ "$mode" = shadow ] && { ans_mark "$g" "$mode" refused 0; log "[shadow] ansible $g: would REFUSE (toolchain)"; return 0; }
    ans_reread_arm "$g" "$sha" ansible-toolchain
    refuse "$sha" "ansible $g: ansible toolchain unresolvable from devbox.lock — see the box journal"; return 3
  fi
  if [ "$(jq -r '.runner // ""' <<<"$row")" = opnsense ] && ! _ans_runner_opnsense 2>"$d/runner.err"; then
    log "ansible $g: the opnsense runner is not ready: $(tail -1 "$d/runner.err")"
    [ "$mode" = shadow ] && { ans_mark "$g" "$mode" refused 0; log "[shadow] ansible $g: would REFUSE (opnsense runner)"; return 0; }
    ans_reread_arm "$g" "$sha" ansible-runner
    refuse "$sha" "ansible $g: opnsense runner not ready ($(tail -1 "$d/runner.err" | head -c 60)) — see the box journal"; return 3
  fi
  # the TARGET: the CARP BACKUP, read live from the pair (never a static name)
  if [ "$target" = carp-backup ]; then
    local vip fwg fwrc; vip="$(jq -r '.vip // "192.168.2.1"' <<<"$row")"
    # never while a router firmware leg holds the pair (during its MASTER leg the old MASTER IS the BACKUP)
    fwg="$(ans_router_fw_gate)"; fwrc=$?
    if [ "$fwrc" != 0 ]; then
      log "ansible $g: $fwg"
      [ "$mode" = shadow ] && { ans_mark "$g" "$mode" refused 0; log "[shadow] ansible $g: would wait — a router firmware leg holds the pair"; return 0; }
      case "$fwrc" in
        3) ans_mark "$g" "$mode" refused 0; ans_reread_arm "$g" "$sha" router-firmware-busy
           refuse "$sha" "ansible $g: router-firmware-busy — $fwg, past its expected-end (a firmware leg died or STOPPED) — human"; return 3 ;;
        *) log "PROBE-FAIL: ansible $g: a router firmware leg holds the pair (or its lease is unreadable) — not begun; the next tick retries"; return 1 ;;
      esac
    fi
    if ! carp0="$(ans_carp_map "$vip")" || ! node="$(ans_carp_backup "$carp0")"; then
      local why="${node:-$carp0}"
      log "ansible $g: no BACKUP to converge — $why"
      ans_mark "$g" "$mode" refused 0
      [ "$mode" = shadow ] && { log "[shadow] ansible $g: would REFUSE — ansible-pair-unhealthy: $why"; return 0; }
      ans_reread_arm "$g" "$sha" ansible-pair-unhealthy
      refuse "$sha" "ansible $g: ansible-pair-unhealthy — $why — human"; return 3
    fi
    nodeip="${node#*$'\t'}"; node="${node%%$'\t'*}"; ANS_LIMIT="$node"; ANS_NODE="$node"
    printf '%s\n' "$carp0" >"$d/carp-before.tsv"
    ANS_SCRIPT_ENV="$d/script.env"
    _ans_script_env "${node#opnsense-}" >"$ANS_SCRIPT_ENV" 2>"$d/script-env.err" \
      || { log "PROBE-FAIL: ansible $g: script-env for $node unreadable ($(tail -1 "$d/script-env.err"))"; return 1; }
    log "ansible $g: target = the CARP BACKUP $node ($nodeip); MASTER $(awk -F'\t' '$3 == "MASTER" {print $1}' <<<"$carp0") untouched"
  fi

  # 2 the target: --check --diff of master
  j="$(ans_run "$d" target "$REPO" "$plays" --check --diff)"
  n="$(_ans_count "$j")"
  log "ansible $g: --check at ${sha:0:8} → ${j//$'\t'/ — }"
  case "${j%%$'\t'*}" in
    clean)
      log "ansible $g: live already matches master — nothing to apply"
      ans_mark "$g" "$mode" converged 0
      # an OBSERVATION, in any mode: live holds master's declaration (the drift read's next baseline)
      printf '%s' "$sha" >"$ADIR/ansible-confirmed-$g"
      # the MASTER step (a carp-backup row with `master:` shadow|on): the BACKUP is converged, so it runs now
      if [ "$target" = carp-backup ]; then
        ans_master_step "$row" "$g" "$sha" "$last" "$mode" "$d"; local mrc=$?
        [ "$mrc" = 0 ] || return "$mrc"
      fi
      # `backup-only` was mapped to `on` above, so the router row posts it too; this success is what ENDS
      # the group's standing refusal on the wire (github-exporter, per `ansible <group>:` subject)
      if [ "$mode" = on ]; then ans_post_success "$g" "$sha" "ansible $g: live matches master (--check changed=0) — nothing to apply${ANS_MASTER_NOTE:-}" || true
      else rm -f "$ADIR/ansible-reread-$g"; fi   # shadow posts nothing: no record to retry
      return 0 ;;
    failed|unreachable)
      local rule="ansible-check-failed"; [ "${j%%$'\t'*}" = unreachable ] && rule="ansible-unreachable"
      ans_mark "$g" "$mode" refused 0
      [ "$mode" = shadow ] && { log "[shadow] ansible $g: would REFUSE — $rule: ${j#*$'\t'}"; return 0; }
      ans_reread_arm "$g" "$sha" "$rule"
      refuse "$sha" "ansible $g: $rule on --check of master (${j#*$'\t'}) — human" "$(tail -3 "$d"/target-*.log 2>/dev/null)"; return 3 ;;
  esac
  # the standing-refusal re-read (ans_reread) stops at the target read: clean took the branch above;
  # still dirty posts NOTHING new (no hourly status churn) — it refreshes the group's metric only
  if [ "${ANS_REREAD:-0}" = 1 ]; then
    ans_mark "$g" "$mode" refused "$n"
    log "ansible $g: re-read at ${sha:0:8}: live still differs from master (${j#*$'\t'}) — the refusal stands, nothing posted"
    return 0
  fi
  # the would-be diff, for the journal (names + the --diff hunks; the plays carry no secrets here)
  grep -hE '^(changed|---|\+\+\+|[-+@])' "$d"/target-*.log 2>/dev/null | head -60 | sed 's/^/    /'

  # 3 drift: the plays as last confirmed (else the previous master) must be clean on live
  conf="$(cat "$ADIR/ansible-confirmed-$g" 2>/dev/null)"; conf="${conf:-$last}"
  base="$d/base"
  if ! git -C "$REPO" worktree add --quiet --detach "$base" "$conf" 2>"$d/base.err"; then
    log "PROBE-FAIL: ansible $g: worktree at ${conf:0:8} failed ($(tail -1 "$d/base.err")) — not applying, not stamping"; return 1
  fi
  jb="$(ans_run "$d" base "$base" "$plays" --check)"
  git -C "$REPO" worktree remove --force "$base" 2>/dev/null || true
  log "ansible $g: --check at ${conf:0:8} (the declaration live should hold) → ${jb//$'\t'/ — }"
  if [ "$jb" != clean ]; then
    local brule="ansible-live-drift" bwhy="live differs from ${conf:0:8} before this span"
    case "${jb%%$'\t'*}" in
      failed) brule="ansible-check-failed"; bwhy="the plays at ${conf:0:8} could not be read clean on live" ;;
      unreachable) brule="ansible-unreachable"; bwhy="the plays at ${conf:0:8} did not reach every host" ;;
    esac
    ans_mark "$g" "$mode" refused "$n"
    [ "$mode" = shadow ] && { log "[shadow] ansible $g: would REFUSE — $brule: $bwhy (${jb#*$'\t'})"; return 0; }
    ans_reread_arm "$g" "$sha" "$brule"
    refuse "$sha" "ansible $g: $brule — $bwhy (${jb#*$'\t'}) — human looks first"; return 3
  fi
  # the drift read was clean: live holds <conf>'s declaration — recorded as an OBSERVATION, so a span
  # this tick only SHADOWS stays pending (not drift) for the next span's read: shadow → on is seamless
  printf '%s' "$conf" >"$ADIR/ansible-confirmed-$g"
  if [ "$mode" = shadow ]; then
    ans_mark "$g" "$mode" shadow "$n"
    log "[shadow] ansible $g: would apply ${conf:0:8} → ${sha:0:8} now — ${j#*$'\t'} (window + lease $(ans_lease_name "$g"), cap ${cap}m, confirm = --check changed=0 + health)"
    return 0
  fi

  # 4 begin: a stale lease is a STOP; then the window and the lease
  ans_lease_check "$g"; case $? in
    1) log "PROBE-FAIL: ansible $g: lease $(ans_lease_name "$g") still in flight — not begun"; return 1 ;;
    2) ans_reread_arm "$g" "$sha" ansible-stopped
       refuse "$sha" "ansible $g: STOPPED — a stale lease $(ans_lease_name "$g") (see $ADIR/ansible-stopped)"; return 3 ;;
    3) log "PROBE-FAIL: ansible $g: lease unreadable — not begun"; return 1 ;;
  esac
  _awin open --reason "box ansible apply: $g ${conf:0:8} → ${sha:0:8} — mgmt/scripts/mgmt-ansible.sh (ADR-152)" \
    --alerts "$walerts" --minutes "$(( cap + 30 ))" \
    --note "forward only: a bad confirm STOPS the box (lease kept, window kept, MgmtAnsibleApplyStopped) — nothing reverts" \
    >"$d/window-open.log" 2>&1 || { log "PROBE-FAIL: ansible $g: window did not open ($(tail -1 "$d/window-open.log"))"; return 1; }
  wid="$(sed -n 's/^✓ window \([^ ]*\) open .*/\1/p' "$d/window-open.log" | head -1)"
  [ -n "$wid" ] || { log "PROBE-FAIL: ansible $g: window id unreadable"; return 1; }
  lease="$(ans_lease_name "$g")"; end="$(_ans_date "+${cap} minutes")"
  _ans_lease_json "$lease" "ansible/$g" "$g" "$sha" "$conf" "$end" "$wid" "$node" >"$d/lease.json"
  if ! _ak create -f "$d/lease.json" >/dev/null 2>"$d/lease.err"; then
    log "PROBE-FAIL: ansible $g: lease not created ($(tail -c 200 "$d/lease.err")) — closing the window, not applying"
    _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1 || true; return 1
  fi
  log "ansible $g: begun — window $wid, lease $ANS_LEASE_NS/$lease (expected-end $end), record $d"
  # the router: read the firmware leases AGAIN now that ours stands — each side writes its lease before its
  # last read of the other's, so two that start together cannot both miss each other
  if [ "$target" = carp-backup ] && ! fwg="$(ans_router_fw_gate)"; then
    log "PROBE-FAIL: ansible $g: $fwg — appeared while this bracket read; lease deleted, window closed, not applying"
    _ak -n "$ANS_LEASE_NS" delete cm "$lease" >/dev/null 2>&1 || true
    _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1 || true; return 1
  fi
  # the LOCAL revert, armed BEFORE the apply (ADR-152 (2)) — no arm, no apply
  if [ "$target" = carp-backup ] && [ "$revmin" -gt 0 ]; then
    if ! rvline="$(ans_revert_arm "$nodeip" "$(( revmin * 60 ))" "$sha" 2>&1)"; then
      log "PROBE-FAIL: ansible $g: node-local restore did not arm on $node ($rvline) — lease deleted, window closed, not applying"
      _ak -n "$ANS_LEASE_NS" delete cm "$lease" >/dev/null 2>&1 || true
      _awin close --id "$wid" --tail-min 0 >/dev/null 2>&1 || true; return 1
    fi
    log "ansible $g: node-local restore ARMED on $node — fires in ${revmin}m unless confirmed ($rvline)"
  fi

  # 5 apply, 6 confirm
  local ja jc hf=""
  # only the plays the target --check MEASURED as changed (the rest are converged by that read): the
  # DHCP scripts rebuild by wipe + re-add, so a 0-diff kea-dhcp.py still restarted Kea on the standby
  # (the first BACKUP converge, 2026-10-27 00:27Z) — order kept, the confirm still checks every play
  local aplays; aplays="$(jq -c --argjson ch "$(awk -F'\t' '$3 > 0 {print $1}' "$d/target.recap" | jq -Rn '[inputs]')" \
    '[.[] | select(. as $p | $ch | index($p))]' <<<"$plays")"
  log "ansible $g: applying $(jq -r 'join(" ")' <<<"$aplays") (the rest read changed=0)"
  ja="$(ans_run "$d" apply "$REPO" "$aplays")"
  log "ansible $g: APPLY → ${ja//$'\t'/ — }"
  # settle (the row's `settle_s`): a router reconfigure restarts services the confirm then reads
  _ans_sleep "$(jq -r '.settle_s // 0' <<<"$row")"
  jc="$(ans_run "$d" confirm "$REPO" "$plays" --check)"
  log "ansible $g: confirm --check → ${jc//$'\t'/ — }"
  hf="$(ans_health "$row")" || true
  if [ "$target" = carp-backup ]; then   # CARP unchanged: the BACKUP still BACKUP, the MASTER untouched
    local carp1; carp1="$(ans_carp_map "$(jq -r '.vip // "192.168.2.1"' <<<"$row")" 2>&1)" || true
    printf '%s\n' "$carp1" >"$d/carp-after.tsv"
    [ "$carp1" = "$carp0" ] || hf="${hf:+$hf
}carp: the pair moved — before $(cut -f1,3 <<<"$carp0" | tr '\t\n' '= ') after $(cut -f1,3 <<<"$carp1" | tr '\t\n' '= ')"
  fi
  { echo "box ansible apply $g ${conf:0:8} → ${sha:0:8}  window $wid  lease $lease"
    echo "== target --check: $j"; echo "== apply: $ja"; echo "== confirm --check: $jc"
    echo "== health: ${hf:-ok}"; } >"$d/summary.txt"
  if [ "${ja%%$'\t'*}" != failed ] && [ "${ja%%$'\t'*}" != unreachable ] && [ "$jc" = clean ] && [ -z "$hf" ]; then
    if [ -n "$rvline" ]; then
      local cl; cl="$(ans_revert_cancel "$nodeip" 2>&1)" || cl="FAILED: $cl"
      log "ansible $g: node-local restore on $node: $cl"
      case "$cl" in *cancelled*) ;; *)
        hf="node-local restore NOT cancelled on $node ($cl) — it will restore the pre-apply config"
        printf '%s\t%s\t%s\t%s\n' "$sha" "ansible/$g" "$d" "confirmed, but $hf" >"$ADIR/ansible-stopped"
        ans_mark "$g" "$mode" stopped "$n"
        ans_reread_arm "$g" "$sha" ansible-stopped
        mgmt_post_status "$sha" "$CTX" failure "ansible $g: applied + confirmed, but the node-local restore could not be cancelled — STOPPED"
        return 2 ;;
      esac
    fi
    _ak -n "$ANS_LEASE_NS" delete cm "$lease" >/dev/null 2>&1 || log "ansible $g: WARN lease $lease not deleted — the lease loop reads it as ansible_stopped at expiry"
    _awin close --id "$wid" >/dev/null 2>&1 || log "ansible $g: WARN window $wid not closed — it lapses at its until"
    printf '%s' "$sha" >"$ADIR/ansible-confirmed-$g"
    ans_mark "$g" "$mode" applied "$n"
    log "ansible $g: CONFIRMED ${sha:0:8} — lease deleted, window closed"
    if [ "$target" = carp-backup ]; then   # the BACKUP is converged + confirmed: the MASTER step may run
      ans_master_step "$row" "$g" "$sha" "$last" "$mode" "$d"; local mrc=$?
      [ "$mrc" = 0 ] || return "$mrc"
    fi
    ans_post_success "$g" "$sha" "ansible $g: applied by the management box ($n change(s)) · confirm clean${ANS_MASTER_NOTE:-}" || true
    return 0
  fi
  local why
  why="apply ${ja%%$'\t'*}; confirm --check ${jc%%$'\t'*}${hf:+; $(tr '\n' ';' <<<"$hf" | sed 's/;$//')}"
  [ -n "$rvline" ] && why="$why; the node-local restore on $node stays ARMED — it restores the pre-apply config and reboots the node at its deadline"
  printf '%s\t%s\t%s\t%s\n' "$sha" "ansible/$g" "$d" "$why" >"$ADIR/ansible-stopped"
  ans_mark "$g" "$mode" stopped "$n"
  log "ansible $g: STOPPED — $why — lease $lease KEPT, window $wid LEFT OPEN, $ADIR/ansible-stopped written; the box reverts nothing"
  ans_reread_arm "$g" "$sha" ansible-stopped
  mgmt_post_status "$sha" "$CTX" failure "ansible $g: applied, STOPPED on the confirm: $why"
  return 2
}
