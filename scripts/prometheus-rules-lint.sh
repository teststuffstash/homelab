#!/bin/bash
# prometheus-rules-lint — FU-158's CHECK half: every PrometheusRule's exprs run through
# `promtool check rules` (operator ruling 2026-08-11: promtool over per-file self-tests — the
# self-test pattern's third instance proved the shape, promtool adds real PromQL parse +
# duplicate detection none of them model). Extraction: each manifest's `spec.groups` lifted
# verbatim into a promtool rules file (a PrometheusRule's groups ARE the upstream format).
#
# This checks SYNTAX + expr parse, not behaviour. Behaviour tests (`promtool test rules`
# fixtures per rule file — `for:`/time-series semantics) are FU-158's remaining leg.
#
# Refuses to report success when it validated nothing (the manifest-lint rule: a green that
# saw nothing is the FU-125/FU-108 class).
set -euo pipefail
cd "$(dirname "$0")/.."

# severity:info check (homelab#769 / S4 #762) — kube-prometheus-stack's stock InfoInhibitor
# inhibit rule holds every `severity: info` alert `suppressed` in Alertmanager: it fires in
# Prometheus and is dispatched to NOTHING (not the responder, not the HA webhook — proven live
# 2026-08-06; runbook §Meta-session probe & triage discipline). A rule that WANTS to be
# dashboard/API-only acknowledges it with an `info_suppressed_ack` annotation saying why;
# anything else is a decoration shipped as an alert and REDS here. Args: <rules-json> <label>.
check_info_severity() {
  local inf
  inf=$(jq -r '[.groups[].rules[]? | select(.alert) | select(.labels.severity == "info")
                | select((.annotations.info_suppressed_ack // "") == "") | .alert] | join(", ")' "$1" 2>/dev/null || true)
  [ -z "$inf" ] && return 0
  echo "  FAIL $2: severity: info is SILENTLY SUPPRESSED (InfoInhibitor) — these dispatch to NOTHING: $inf" >&2
  echo "        use severity: warning, or annotate info_suppressed_ack: \"<why dashboard-only is intended>\"" >&2
  return 1
}

# triage check (operator decision 2026-10-03): every alert we OWN carries `triage` — none (no in-cluster
# investigation can change what anyone does), now (acute: a real-time responder session), or dig
# (the default: a deep investigation if it stands or recurs unexplained). Missing or any other value
# REDS. Upstream chart rules get theirs from argocd/platform/values/kube-prometheus-stack-triage.yaml
# (the TRIAGE MAP leg below). Args: <rules-json> <label>.
check_triage() {
  local bad
  bad=$(jq -r '[.groups[].rules[]? | select(.alert)
                | select((.labels.triage // "") | IN("none","now","dig") | not)
                | "\(.alert)=\(.labels.triage // "<missing>")"] | join(", ")' "$1" 2>/dev/null || true)
  [ -z "$bad" ] && return 0
  echo "  FAIL $2: alert(s) without a valid triage label (none|now|dig): $bad" >&2
  return 1
}
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
files=$(grep -rl "^kind: PrometheusRule" argocd/ tofu/ 2>/dev/null | sort || true)
[ -n "$files" ] || { echo "prometheus-rules-lint: FAIL — found no PrometheusRule manifests at all" >&2; exit 2; }

checked=0; rules=0; rc=0
for f in $files; do
  # collapse all PrometheusRule docs in the file into one groups list (JSON is valid YAML)
  yq eval-all -o=json 'select(.kind=="PrometheusRule") | .spec.groups' "$f" 2>/dev/null \
    | jq -s '{groups: (map(select(type=="array")) | add // [])}' > "$tmp/r.json"
  n=$(jq '[.groups[].rules[]? | select(.alert or .record)] | length' "$tmp/r.json")
  [ "$n" -gt 0 ] || { echo "  ⚠ $f: kind matched but zero rules extracted — check the manifest shape"; rc=1; continue; }
  if out=$(promtool check rules "$tmp/r.json" 2>&1); then
    echo "  ok  $f ($n rule(s))"
  else
    echo "  FAIL $f:"; printf '%s\n' "$out" | sed 's/^/    /'
    rc=1
  fi
  check_info_severity "$tmp/r.json" "$f" || rc=1
  check_triage "$tmp/r.json" "$f" || rc=1
  jq -r '.groups[].rules[]? | select(.alert) | .alert' "$tmp/r.json" >> "$tmp/our-alerts"
  checked=$((checked+1)); rules=$((rules+n))
done
[ "$checked" -gt 0 ] && echo "prometheus-rules-lint: $checked file(s), $rules rule(s) checked$( [ $rc -eq 0 ] && echo ' — all parse' )"

# LEG 2 — Helm-VALUES-defined alerts (homelab#504): the values-defined exprs (18 at fix time) in chart VALUES files
# (argocd/platform/values/kube-prometheus-stack.yaml's additionalPrometheusRulesMap: cilium, cnpg,
# longhorn, node-health, office-plants, ...) were invisible to leg 1's `^kind: PrometheusRule` grep
# and got ZERO parse protection. The chart inlines each additionalPrometheusRulesMap entry's content
# VERBATIM as a PrometheusRule's spec.groups, so extracting the map with yq and promtool-checking
# the extracted groups validates byte-identical content — hermetic, NO `helm template`, NO network
# (a chart pull per CI run is FU-130's WAN class and blows the operator's 2-minute-CI target). The
# annotations legitimately carry raw Prometheus templating (`{{ $labels.instance }}` etc.) — promtool
# accepts these natively; nothing here helm-evaluates them.
vfiles=$(grep -rl "additionalPrometheusRulesMap" argocd/ 2>/dev/null | sort || true)
vchecked=0; vgroups=0; valerts=0
for f in $vfiles; do
  # each top-level key under additionalPrometheusRulesMap is a `groups:`-shaped document
  if ! entries=$(yq -o=json '.additionalPrometheusRulesMap' "$f" 2>/dev/null | jq -r 'if type=="object" then keys[] else empty end'); then
    echo "  FAIL $f: yq could not parse additionalPrometheusRulesMap — check the values file YAML" >&2
    rc=1; continue
  fi
  [ -n "$entries" ] || { echo "  FAIL $f: additionalPrometheusRulesMap present but zero entries extracted — must be a non-empty map" >&2; rc=1; continue; }
  fg=0; fa=0; file_rc=0
  while IFS= read -r e; do
    [ -n "$e" ] || continue
    out="$tmp/$(printf '%s' "$(basename "$f" .yaml)-$e" | tr -c 'A-Za-z0-9._-' '_').json"
    if ! yq -o=json ".additionalPrometheusRulesMap[\"$e\"]" "$f" > "$out" 2>/dev/null; then
      echo "  FAIL $f (entry '$e'): yq could not parse — check the values file YAML" >&2
      rc=1; file_rc=1; continue
    fi
    g=$(jq '[.groups[]?] | length' "$out" 2>/dev/null || echo 0)
    a=$(jq '[.groups[].rules[]? | select(.alert or .record)] | length' "$out" 2>/dev/null || echo 0)
    fg=$((fg+g)); fa=$((fa+a))
    if [ "$g" -eq 0 ] || [ "$a" -eq 0 ]; then
      echo "  FAIL $f (entry '$e'): yielded $g group(s), $a alert(s) — must be ≥1 of each (validated nothing)" >&2
      rc=1; file_rc=1; continue
    fi
    if pout=$(promtool check rules "$out" 2>&1); then
      echo "  ok  $f (values '$e': $a alert(s))"
    else
      echo "  FAIL $f (entry '$e'):"; printf '%s\n' "$pout" | sed 's/^/    /'
      rc=1; file_rc=1
    fi
    check_info_severity "$out" "$f (entry '$e')" || { rc=1; file_rc=1; }
    check_triage "$out" "$f (entry '$e')" || { rc=1; file_rc=1; }
    jq -r '.groups[].rules[]? | select(.alert) | .alert' "$out" >> "$tmp/our-alerts"
  done <<EOF
$entries
EOF
  if [ "$file_rc" -eq 0 ] && [ "$fg" -eq 0 ]; then
    echo "  FAIL $f: additionalPrometheusRulesMap extracted $fg group(s), $fa alert(s) — validated nothing" >&2
    rc=1; continue
  fi
  [ "$file_rc" -eq 0 ] || continue
  vchecked=$((vchecked+1)); vgroups=$((vgroups+fg)); valerts=$((valerts+fa))
done
[ "$vchecked" -gt 0 ] && echo "prometheus-rules-lint: values-defined rules: $vchecked file(s), $vgroups group(s), $valerts alert(s) checked"
[ "$checked" -gt 0 ] || [ "$vchecked" -gt 0 ] || { echo "prometheus-rules-lint: FAIL — validated nothing" >&2; exit 2; }

# TRIAGE — the rules leg 1's `^kind:` grep cannot see: the AgentStack composition templates a
# PrometheusRule per stack (indented, Go-templated — not parseable as YAML here), so its alerts are
# checked as text: every `- alert:` must carry a `triage:` label with a valid value before the next rule.
# shellcheck disable=SC2043  # a one-entry list today; another templated-rule file joins it
for f in argocd/resources/agentstack/composition.yaml; do
  [ -f "$f" ] || continue
  bad=$(awk '
    /^[[:space:]]*- (alert|record):/ { if (a != "" && !ok) print a; a=""; ok=0 }
    /^[[:space:]]*- alert:/ { a=$3 }
    a != "" && /^[[:space:]]*triage:[[:space:]]*"?(none|now|dig)"?[[:space:]]*(#.*)?$/ { ok=1 }
    END { if (a != "" && !ok) print a }' "$f" | tr '\n' ' ')
  if [ -n "$bad" ]; then echo "  FAIL $f: templated alert(s) without a valid triage label: $bad" >&2; rc=1
  else echo "  ok  $f (templated alerts carry triage)"; fi
  grep -E '^[[:space:]]*- alert:' "$f" | awk '{print $3}' >> "$tmp/our-alerts"
done

# TRIAGE MAP — the UPSTREAM rules' labels (operator decision 2026-10-03, option B: alert relabelling).
# The map is kube-prometheus-stack-triage.yaml; the names it must cover are
# kube-prometheus-stack-upstream-alerts.txt, rendered from the PINNED chart by
# scripts/upstream-alerts-refresh.sh. Hermetic (no helm template here): a chart bump moves
# targetRevision away from the list's recorded version and REDS until the list is re-rendered and
# every new name classified — the one moment new upstream names can arrive.
tmap=argocd/platform/values/kube-prometheus-stack-triage.yaml
tlist=argocd/platform/values/kube-prometheus-stack-upstream-alerts.txt
tapp=argocd/platform/kube-prometheus-stack.yaml
if [ -f "$tmap" ] && [ -f "$tlist" ]; then
  pinned=$(yq -r '.spec.sources[] | select(.chart == "kube-prometheus-stack") | .targetRevision' "$tapp")
  listed=$(sed -n 's/^# chart: kube-prometheus-stack \([^ ]*\) .*/\1/p' "$tlist")
  if [ -z "$pinned" ] || [ "$pinned" != "$listed" ]; then
    echo "  FAIL $tlist: rendered for chart '${listed:-?}', $tapp pins '${pinned:-?}' — run scripts/upstream-alerts-refresh.sh and classify any new name in $tmap" >&2; rc=1
  fi
  # The rendered set also moves with OUR `defaultRules` (disable/re-add, e.g. KubeJobFailed) — pin that subtree too.
  # TWIN of the fingerprint in scripts/upstream-alerts-refresh.sh (yq-free so the Renovate container can
  # compute it — G12): the `defaultRules:` subtree as TEXT, comments/blank lines stripped. Keep identical.
  dr_now=$(awk '/^defaultRules:/{f=1; print; next} f&&/^[^[:space:]#]/{exit} f' argocd/platform/values/kube-prometheus-stack.yaml | grep -vE '^[[:space:]]*(#|$)' | sha256sum | cut -c1-12)
  dr_listed=$(sed -n 's/^# defaultRules: \([0-9a-f]*\)$/\1/p' "$tlist")
  if [ "$dr_now" != "$dr_listed" ]; then
    echo "  FAIL $tlist: rendered for defaultRules '${dr_listed:-?}', the values file now hashes '$dr_now' — run scripts/upstream-alerts-refresh.sh" >&2; rc=1
  fi
  yq -o=json '.prometheus.prometheusSpec.additionalAlertRelabelConfigs' "$tmap" > "$tmp/tmap.json"
  # shape: fill-if-empty only — triage first among the source labels, regex anchored on an EMPTY triage
  shape=$(jq -r '[.[] | select((.source_labels[0] != "triage") or ((.regex // "") | startswith(";") | not)
                   or (((.regex // "") | split(";") | length) != (.source_labels | length))
                   or (.target_label != "triage") or ((.replacement // "") | IN("none","now","dig") | not)) | .regex] | join(", ")' "$tmp/tmap.json")
  [ -z "$shape" ] || { echo "  FAIL $tmap: entries not of the fill-if-empty shape (or a value outside none|now|dig): $shape" >&2; rc=1; }
  jq -r '.[] | select(.source_labels == ["triage","alertname"]) | .regex | ltrimstr(";")' "$tmp/tmap.json" | sort > "$tmp/mapped"
  grep -v '^#' "$tlist" | sed '/^$/d' | sort > "$tmp/listed"
  dup=$(uniq -d "$tmp/mapped" | tr '\n' ' ')
  missing=$(comm -13 "$tmp/mapped" "$tmp/listed" | tr '\n' ' ')
  stale=$(comm -23 "$tmp/mapped" "$tmp/listed" | tr '\n' ' ')
  ours=$(comm -12 "$tmp/mapped" <(sort -u "$tmp/our-alerts" 2>/dev/null) | tr '\n' ' ')
  [ -z "$dup" ] || { echo "  FAIL $tmap: alert(s) mapped twice: $dup" >&2; rc=1; }
  [ -z "$missing" ] || { echo "  FAIL $tmap: upstream alert(s) with no triage entry: $missing" >&2; rc=1; }
  [ -z "$stale" ] || { echo "  FAIL $tmap: entries for alert(s) the pinned chart does not render: $stale" >&2; rc=1; }
  [ -z "$ours" ] || { echo "  FAIL $tmap: maps alert(s) WE own — their rule carries the label: $ours" >&2; rc=1; }
  [ -z "$dup$missing$stale$ours" ] && echo "  ok  $tmap ($(wc -l < "$tmp/mapped") upstream alert(s), chart $pinned)"
else
  echo "  FAIL triage map or upstream list missing ($tmap, $tlist)" >&2; rc=1
fi

# KMSG PATTERN fixtures (S9, 2026-10-10): KernelOopsCaptured's counter is fed by an Alloy stage.regex, so
# the rule's promtool fixture cannot see WHICH lines count — the 10-01/10-02/10-06 firings were memcg
# OOM-kill dumps matched by the old `Call Trace:` marker. Each argocd/resources/loki/<name>.kmsg-test holds
# real kmsg records with the contract's verdict per line; the regex whose named group is <name> (`-` → `_`)
# is EXTRACTED from the ConfigMap (no copy to drift) and applied per record, as Alloy does. A `1:<value>`
# verdict also asserts what the group captured (KataSandboxOomKilled joins on it). Python `re` stands in
# for RE2: the sets are literals, classes and named/non-capturing groups, which both engines read alike.
kc=argocd/resources/loki/alloy-config.yaml
# The fixtures of the stages that feed an alert are REQUIRED by name: a deleted one fails here, it
# does not pass because another fixture still exists. Any other *.kmsg-test found is run as well.
for kreq in kernel-oops sandbox-pod-uid; do
  [ -f "argocd/resources/loki/$kreq.kmsg-test" ] || { echo "  FAIL argocd/resources/loki/$kreq.kmsg-test missing (the pattern fixture of the $(tr '-' '_' <<<"$kreq") stage)" >&2; rc=1; }
done
mapfile -t kfs < <(find argocd/resources/loki -name '*.kmsg-test' 2>/dev/null | sort)
if [ "${#kfs[@]}" -gt 0 ] && [ -f "$kc" ]; then
  yq '.data["config.alloy"]' "$kc" > "$tmp/config.alloy"
  for kf in "${kfs[@]}"; do
    kg=$(basename "$kf" .kmsg-test | tr '-' '_')
    if out=$(python3 - "$tmp/config.alloy" "$kf" "$kg" <<'PY2' 2>&1
import re, sys
cfg, fx, group = open(sys.argv[1]).read(), sys.argv[2], sys.argv[3]
m = re.findall(r'expression\s*=\s*"([^"]*\(\?P<' + re.escape(group) + r'>[^"]*)"', cfg)
if len(m) != 1:
    sys.exit(f"expected exactly one stage.regex with group {group} in config.alloy, found {len(m)}")
rx = re.compile(m[0].replace('\\\\', '\\'))
bad, n = [], 0
for i, line in enumerate(open(fx).read().split("\n"), 1):
    if not line.strip() or line.startswith("#"):
        continue
    want, _, rec = line.partition("\t")
    verdict, _, value = want.partition(":")
    if verdict not in ("0", "1") or (value and verdict == "0"):
        sys.exit(f"line {i}: first column must be 0, 1 or 1:<captured value>")
    hit = rx.search(rec)
    got = "1" if hit else "0"
    n += 1
    if got != verdict:
        bad.append(f"line {i}: want {verdict} got {got}: {rec[:120]}")
    elif value and hit.group(group) != value:
        bad.append(f"line {i}: captured {hit.group(group)!r}, want {value!r}")
if bad:
    sys.exit("\n".join(bad))
print(f"{n} record(s)")
PY2
    ); then
      echo "  ok  $kf ($out)"
    else
      echo "  FAIL $kf:"; printf '%s\n' "$out" | sed 's/^/    /'
      rc=1
    fi
  done
else
  echo "  FAIL kmsg pattern fixtures or alloy-config missing (argocd/resources/loki/*.kmsg-test, $kc)" >&2; rc=1
fi

# LOCK-PLANE LITERALS (2026-12-22): ArgoLockPlaneWedged carries two numbers it cannot read from a
# metric — the semaphore's limit (the subscription-capacity ConfigMap's `claude`) and the anthropic
# rail's admission threshold (the gateway policy's utilization_thresholds). Its predecessor read the
# old proxy's semaphore_max, which stayed 5 after the pool went to 15; pin both to their homes.
lr=argocd/resources/argo-workflows-alerts/prometheusrule.yaml; lc=agents/coordinator/reflexes-argo.yaml
lp=argocd/resources/agent-gateway/policy.json
lexpr=$(yq -r '.spec.groups[].rules[] | select(.alert == "ArgoLockPlaneWedged") | .expr' "$lr")
llimit=$(yq eval-all -r 'select(.kind == "ConfigMap" and .metadata.name == "subscription-capacity") | .data.claude' "$lc")
lthr=$(jq -r '[.rails.anthropic.admission.utilization_thresholds[]] | unique | if length == 1 then .[0] else "mixed" end' "$lp")
if [ -n "$llimit" ] && grep -qF "locks_held{lock_name=\"subscription-capacity/claude\"}) < $llimit " <<<"$lexpr" \
   && grep -qE "\) < $lthr\$" <<<"$lexpr"; then
  echo "  ok  $lr ArgoLockPlaneWedged literals (limit $llimit = $lc, threshold $lthr = $lp)"
else
  echo "  FAIL $lr: ArgoLockPlaneWedged must compare held < ${llimit:-?} ($lc subscription-capacity.claude) and utilization < $lthr ($lp rails.anthropic.admission.utilization_thresholds)" >&2; rc=1
fi

# FU-158 behaviour half (PR#310's deferred codeowner hook): run every promtool BEHAVIOUR fixture.
# Fixture pairs live beside their PrometheusRule as <name>.promtool-{rules,test} (deliberately not
# *.yaml — manifest-lint kubeconforms every yaml under argocd/resources/). `promtool test rules`
# resolves rule_files relative to the test file's directory, so run each in place.
# Fixtures are independent — run them ∥ (one per core), report in sorted order. Serial, the suite was
# ~280 s of CI wall on 2026-10-09 (63 fixtures; two long-horizon ones are ~190 s of it).
tests=0
mapfile -t tfs < <(find argocd -name '*.promtool-test' 2>/dev/null | sort)
if [ "${#tfs[@]}" -gt 0 ]; then
  for i in "${!tfs[@]}"; do printf '%s\t%s\0' "$i" "${tfs[$i]}"; done \
    | xargs -0 -P "$(nproc)" -I{} bash -c 'i="${1%%$(printf "\t")*}"; tf="${1#*$(printf "\t")}"; ( cd "$(dirname "$tf")" && promtool test rules "$(basename "$tf")" ) > "$2/bt.$i.out" 2>&1; echo $? > "$2/bt.$i.rc"' _ {} "$tmp"
  for i in "${!tfs[@]}"; do
    tf="${tfs[$i]}"
    if [ "$(cat "$tmp/bt.$i.rc" 2>/dev/null)" = 0 ]; then
      echo "  ok  $tf (behaviour)"
    else
      echo "  FAIL $tf:"; sed 's/^/    /' "$tmp/bt.$i.out" 2>/dev/null
      rc=1
    fi
    tests=$((tests+1))
  done
fi
[ "$tests" -gt 0 ] && echo "prometheus-rules-lint: $tests behaviour fixture(s) run"

# DRIFT PIN (homelab#337, operator-lane; made BIDIRECTIONAL in #375): every *.promtool-rules file is
# a HAND COPY of its CR's groups, and a stale copy makes the behaviour fixtures pass vacuously. For
# each directory with a rules copy: extract every alert from every PrometheusRule doc in that dir's
# *.yaml (eval-all — blackbox.yaml is MULTI-DOC).
#
# CR→copy (unchanged from #337): for each alert name present in BOTH the CR and the copy, assert
# expr+for equality. ANY-match per alert name: the copy may carry extra same-named variants (probes'
# hand-rendered SLO group) and witness groups; the pin asserts the CR's exact (expr, for) appears
# among the copy's entries for every shared name. Annotations are legitimately deleted by some
# recipes, so only expr+for are pinned.
#
# copy→CR (#375's reverse walk): an alert name present in the COPY but absent from the CR is a stale
# entry — a renamed/deleted CR alert would otherwise sit unexamined (exactly #337's own failure
# class). Every copy-only name must be EXPLICITLY DECLARED witness-only via a marker comment in the
# copy file: `# witness-only: <AlertName>[, <AlertName>…]` for a per-name declaration, or
# `# witness-only: all` for a file whose every alert is witness-only. An undeclared copy-only name
# is a DRIFT. A file with no CR-shared rule of either kind is NAMED in the summary, not counted
# as pinned. The record pass (#1563) mirrors both walks below on `.record` -> `.expr`.
pins=0; rpins=0; unpinned=""
name_lines() { printf '%s' "$1" | tr ' ' '\n' | sed '/^$/d' | sort -u; }
for rf in $(find argocd -name '*.promtool-rules' | sort); do
  d=$(dirname "$rf")
  crs=$(find "$d" -maxdepth 1 -name '*.yaml' | sort)
  [ -n "$crs" ] || continue
  cr_json="$tmp/cr-alerts.json"; cp_json="$tmp/cp-alerts.json"
  # shellcheck disable=SC2086
  yq eval-all -o=json '[.] | map(select(.kind == "PrometheusRule")) | map(.spec.groups[].rules[]) | flatten | map(select(.alert)) | map({"alert": .alert, "expr": .expr, "for": .for})' $crs 2>/dev/null | jq -s 'flatten | unique_by(.alert)' > "$cr_json" || continue
  yq -o=json '[.groups[].rules[] | select(.alert)] | map({"alert": .alert, "expr": .expr, "for": .for})' "$rf" 2>/dev/null > "$cp_json" || continue
  # CR→copy: the #337 assertion, unchanged.
  drift=$(jq -n --slurpfile cr "$cr_json" --slurpfile cp "$cp_json" '
    ($cp[0] | map(.alert) | unique) as $names
    | $cr[0] | map(select(.alert as $a | $names | index($a)))
    | map(select(. as $want | $cp[0] | map(select(. == $want)) | length == 0) | .alert)
    | unique | join(" ")')
  drift=$(printf '%s' "$drift" | tr -d '"')
  if [ -n "$drift" ]; then
    echo "  DRIFT $rf: alert(s) [$drift] differ from the CR in $d — re-run the header's yq recipe"
    rc=1
  fi
  # copy→CR reverse walk: every copy-side name absent from the CR must be declared witness-only.
  copy_only=$(comm -13 <(jq -r '.[].alert' "$cr_json" | sort -u) <(jq -r '.[].alert' "$cp_json" | sort -u) | tr '\n' ' ')
  undeclared=""
  if [ -n "$copy_only" ]; then
    declared=""
    while IFS= read -r line; do
      body=$(printf '%s' "${line#*witness-only:}" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
      if [ "$body" = "all" ]; then
        declared=$(jq -r '.[].alert' "$cp_json" | sort -u | tr '\n' ' ')
        break
      fi
      declared="$declared $(printf '%s' "$body" | tr ',' ' ')"
    done < <(grep -E '^# witness-only:' "$rf" || true)
    undeclared=$(comm -23 <(name_lines "$copy_only") <(name_lines "$declared") | tr '\n' ' ')
    if [ -n "$undeclared" ]; then
      crs_msg=$(printf '%s' "$crs" | tr '\n' ' ')
      echo "  DRIFT $rf: alert(s) [$undeclared] exist only in this copy and are not declared witness-only (CR: $crs_msg) — delete/rename them CR-side or add a 'witness-only:' declaration to the copy"
      rc=1
    fi
  fi
  # RECORD PASS (#1563): the same two walks keyed on `.record` -> `.expr` (recording rules carry no
  # `for`; labels are not pinned, matching the alert pass's expr+for scope). A recording-only copy
  # used to sit behind a green lint with no pin at all. The ONE declaration grammar is reused:
  # `# witness-only: <name>[, <name>…]` declares record names too; `all` covers both kinds.
  rcr_json="$tmp/cr-records.json"; rcp_json="$tmp/cp-records.json"
  # shellcheck disable=SC2086
  yq eval-all -o=json '[.] | map(select(.kind == "PrometheusRule")) | map(.spec.groups[].rules[]) | flatten | map(select(.record)) | map({"record": .record, "expr": .expr})' $crs 2>/dev/null | jq -s 'flatten | unique_by(.record)' > "$rcr_json" || continue
  yq -o=json '[.groups[].rules[] | select(.record)] | map({"record": .record, "expr": .expr})' "$rf" 2>/dev/null > "$rcp_json" || continue
  rdrift=$(jq -n -r --slurpfile cr "$rcr_json" --slurpfile cp "$rcp_json" '
    ($cp[0] | map(.record) | unique) as $names
    | $cr[0] | map(select(.record as $a | $names | index($a)))
    | map(select(. as $want | $cp[0] | map(select(. == $want)) | length == 0) | .record)
    | unique | join(" ")')
  if [ -n "$rdrift" ]; then
    echo "  DRIFT $rf: record(s) [$rdrift] differ from the CR in $d — re-render this file from the CR"
    rc=1
  fi
  rcopy_only=$(comm -13 <(jq -r '.[].record' "$rcr_json" | sort -u) <(jq -r '.[].record' "$rcp_json" | sort -u) | tr '\n' ' ')
  rundeclared=""
  if [ -n "$rcopy_only" ]; then
    rdeclared=""
    while IFS= read -r line; do
      body=$(printf '%s' "${line#*witness-only:}" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
      if [ "$body" = "all" ]; then
        rdeclared=$(jq -r '.[].record' "$rcp_json" | sort -u | tr '\n' ' ')
        break
      fi
      rdeclared="$rdeclared $(printf '%s' "$body" | tr ',' ' ')"
    done < <(grep -E '^# witness-only:' "$rf" || true)
    rundeclared=$(comm -23 <(name_lines "$rcopy_only") <(name_lines "$rdeclared") | tr '\n' ' ')
    if [ -n "$rundeclared" ]; then
      crs_msg=$(printf '%s' "$crs" | tr '\n' ' ')
      echo "  DRIFT $rf: record(s) [$rundeclared] exist only in this copy and are not declared witness-only (CR: $crs_msg) — delete/rename them CR-side or add a 'witness-only:' declaration to the copy"
      rc=1
    fi
  fi
  # Counting: a file with >=1 CR-shared alert name carries an alert pin; >=1 CR-shared record name a
  # record pin (a file may carry both). A file with neither is NAMED, never bucketed.
  apin=0; rpin=0
  [ -n "$(comm -12 <(jq -r '.[].alert' "$cr_json" | sort -u) <(jq -r '.[].alert' "$cp_json" | sort -u))" ] && apin=1
  [ -n "$(comm -12 <(jq -r '.[].record' "$rcr_json" | sort -u) <(jq -r '.[].record' "$rcp_json" | sort -u))" ] && rpin=1
  pins=$((pins+apin)); rpins=$((rpins+rpin))
  if [ "$apin" = 0 ] && [ "$rpin" = 0 ]; then
    if { [ -n "$copy_only" ] || [ -n "$rcopy_only" ]; } && [ -z "$undeclared" ] && [ -z "$rundeclared" ]; then
      unpinned="$unpinned    $rf — witness-only: no CR counterpart, fully declared
"
    else
      unpinned="$unpinned    $rf — no alert or record rule shared with a CR (asserts nothing against it)
"
    fi
  fi
done
[ "$pins" -gt 0 ] && echo "prometheus-rules-lint: $pins hand-copy file(s) drift-pinned against their CRs (alerts)"
[ "$rpins" -gt 0 ] && echo "prometheus-rules-lint: $rpins hand-copy file(s) drift-pinned against their CRs (recording rules)"
if [ -n "$unpinned" ]; then
  echo "prometheus-rules-lint: copies with no CR-shared rule — each NAMED, not bucketed:"
  printf '%s' "$unpinned"
fi
exit $rc
