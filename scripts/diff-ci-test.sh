#!/usr/bin/env bash
# diff-ci-test — the pinned cases of `diff-ci.sh --ci-outputs` (the PR skip map). Run by
# `diff-ci -- --coverage-only`, which CI runs on every PR whose paths reach either file.
#
# The base side is injected without network: DIFF_CI_BASE_GIT_REF points at a TREE object built
# here that holds only a modified base copy of devbox.json or diff-ci.sh. The head side is the
# working tree, so the cases hold on any checkout, shallow CI included. GITHUB_BASE_REF and
# GITHUB_REPOSITORY are unset so a missing base can never fall through to the real API.
set -euo pipefail
cd "$(dirname "$0")/.."
unset GITHUB_BASE_REF GITHUB_REPOSITORY

T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fail=0; n=0

# tree_with <path> <file> [<path> <file>…]: a tree object holding only each <path> = <file>'s content.
tree_with() {
  local blob
  while [ $# -ge 2 ]; do
    blob=$(git hash-object -w "$2")
    GIT_INDEX_FILE="$T/idx" git update-index --add --cacheinfo "100644,$blob,$1"
    shift 2
  done
  local tree; tree=$(GIT_INDEX_FILE="$T/idx" git write-tree); rm -f "$T/idx"
  printf '%s\n' "$tree"
}
# sel <base-ref> <changed-path>... : run the selection, leave key=bool lines in $T/out
sel() {
  local ref="$1"; shift
  printf '%s\n' "$@" | grep . >"$T/list" || : >"$T/list"
  DIFF_CI_BASE_GIT_REF="$ref" bash scripts/diff-ci.sh --ci-outputs "$T/list" >"$T/out"
}
is()  { n=$((n+1)); grep -qx "$2=$3" "$T/out" || { echo "diff-ci-test: FAIL [$1] expected $2=$3" >&2; fail=1; }; }
all() { n=$((n+1)); ! grep -q '=false$' "$T/out" || { echo "diff-ci-test: FAIL [$1] expected every row, skipped: $(grep '=false$' "$T/out" | cut -d= -f1 | tr '\n' ' ')" >&2; fail=1; }; }

# 1. devbox.json, a scripts-only edit to one task → that task + its callers, nothing unrelated
jq '.shell.scripts["maint-self-test"] += ["true"]' devbox.json >"$T/dj"
sel "$(tree_with devbox.json "$T/dj")" devbox.json
is scripts-only maint-self-test true
is scripts-only mgmt-policy-test true     # mgmt/scripts/mgmt-policy-test.sh calls it
is scripts-only xr-render false
is scripts-only gateway-ci false

# 2. devbox.json, any key outside shell.scripts → every row
jq '.packages += {"diff-ci-test-pkg": "latest"}' devbox.json >"$T/dj"
sel "$(tree_with devbox.json "$T/dj")" devbox.json
all package-edit

# 3. devbox.lock alone → every row except the gateway island's own-devbox tasks
sel nope devbox.lock
for g in gateway-ci gateway-evidence gateway-evidence-publish gateway-specs-publish gateway-specs-site-e2e; do
  is lock-only "$g" false
done
n=$((n+1)); [ "$(grep -c '=false$' "$T/out")" -eq 5 ] || { echo "diff-ci-test: FAIL [lock-only] expected exactly the 5 gateway rows skipped, got: $(grep '=false$' "$T/out" | cut -d= -f1 | tr '\n' ' ')" >&2; fail=1; }

# 4. diff-ci.sh, one MAP regex edited against a base that has --dump-map → that row, not others
sed 's#"machines-lint:^(machines/#"machines-lint:^(machines-base-only/|machines/#' scripts/diff-ci.sh >"$T/dc"
cmp -s "$T/dc" scripts/diff-ci.sh && { echo "diff-ci-test: FAIL [map-edit] fixture sed matched nothing — re-aim it at a live row" >&2; exit 1; }
sel "$(tree_with scripts/diff-ci.sh "$T/dc")" scripts/diff-ci.sh
is map-edit machines-lint true
is map-edit xr-render false
is map-edit diff-ci-coverage-only true    # its regex matches the script path

# 5. fail-open cases → every row
printf '#!/bin/sh\nexit 2\n' >"$T/old"
sel "$(tree_with scripts/diff-ci.sh "$T/old")" scripts/diff-ci.sh; all base-without-dump-map
sel nope devbox.json;                                              all unreadable-base
sel nope .github/workflows/ci.yaml;                                all ci-yaml
sel nope;                                                          all empty-list

# 5b. what mgmt-kata-probe.sh reads outside mgmt/ selects its fixture
sel nope islands/launch/src/launch/pod_place.py;     is kata-probe-volume mgmt-policy-test true
sel nope argocd/components/agent-images/images.env;  is kata-probe-image mgmt-policy-test true
sel nope islands/scan/src/scan_island/grammar.py;     is exporter-grammar-row exporter-self-test true

# 6. a docs-only change stays narrow (the selection is not "every row" by accident)
sel nope docs/ci.md
is docs-only xr-render false
is docs-only follow-ups-lint true

# 7. the egress skip (homelab#3088): a task whose host does not answer is skipped by name
out=$(DIFF_CI_EGRESS_PROBE=false bash scripts/diff-ci.sh --egress-probe)
n=$((n+1)); [ "$(printf '%s\n' "$out" | grep -c ' SKIP ')" = 2 ] || { echo "diff-ci-test: FAIL [egress-skip] expected 2 SKIP lines, got: $out" >&2; fail=1; }
out=$(DIFF_CI_EGRESS_PROBE=true bash scripts/diff-ci.sh --egress-probe)
n=$((n+1)); [ "$(printf '%s\n' "$out" | grep -c ' RUN ')" = 2 ] || { echo "diff-ci-test: FAIL [egress-run] expected 2 RUN lines, got: $out" >&2; fail=1; }

# 8. the run loop itself: an argocd/ diff and a probe that says no -> both tasks skipped by name,
#    the summary line printed, exit 0. A scratch repo and a stub devbox: no real task runs.
R="$T/loop"; mkdir -p "$R/scripts" "$R/.github/workflows" "$R/argocd" "$T/bin"
cp scripts/diff-ci.sh "$R/scripts/"; cp .github/workflows/ci.yaml "$R/.github/workflows/"
printf '#!/bin/sh\nexit 0\n' >"$T/bin/devbox"; chmod +x "$T/bin/devbox"
git -C "$R" init -q; git -C "$R" add scripts .github
git -C "$R" -c user.name=diff-ci-test -c user.email=diff-ci-test@localhost commit -q -m base
: >"$R/argocd/x.yaml"
rc=0; out=$(PATH="$T/bin:$PATH" DIFF_CI_EGRESS_PROBE=false bash "$R/scripts/diff-ci.sh" HEAD 2>&1) || rc=$?
n=$((n+1)); [ "$rc" = 0 ] || { echo "diff-ci-test: FAIL [egress-loop] expected exit 0, got $rc: $out" >&2; fail=1; }
n=$((n+1)); [ "$(printf '%s\n' "$out" | grep -c '^   SKIP (')" = 2 ] || { echo "diff-ci-test: FAIL [egress-loop] expected 2 loop SKIP lines, got: $out" >&2; fail=1; }
n=$((n+1)); grep -q '^diff-ci: NOT RUN — egress: argocd-validate-pins component-check (' <<< "$out" || { echo "diff-ci-test: FAIL [egress-loop] no NOT RUN summary line, got: $out" >&2; fail=1; }

# 8b. the skip-if belt reads every job's steps (#5610): a gate in the `islands` job that lost its
#     skip key is refused by name. The same scratch repo; real yq and jq.
yq -i '(.jobs.islands.steps[] | select(.name == "Scan island suite*")) |= del(.if)' "$R/.github/workflows/ci.yaml"
rc=0; out=$(PATH="$T/bin:$PATH" DIFF_CI_EGRESS_PROBE=false bash "$R/scripts/diff-ci.sh" HEAD 2>&1) || rc=$?
n=$((n+1)); { [ "$rc" = 2 ] && grep -q "FAIL — ci.yaml step 'Scan island suite" <<< "$out"; } || { echo "diff-ci-test: FAIL [belt-every-job] expected exit 2 naming the step, got $rc: $out" >&2; fail=1; }

# 9. agent-image deploy-pin PRs (homelab#4661's shape): the base copies are the working tree's pin
#    files with today's coordinator tag rolled back to #4661's old one, on the same lines — so the
#    head↔base diff is #4661's, whatever tag master carries when this runs.
E=argocd/components/agent-images/images.env; K=argocd/components/agent-images/kustomization.yaml
C=argocd/resources/agentstack/composition.yaml; G=argocd/resources/registry-cache/gc-mirrors.yaml
cur=$(grep -m1 '^AGENT_COORDINATOR_IMAGE=' "$E" | sed 's/.*://')
old='2026.12.14-gbefda72bb36c.54'
[ -n "$cur" ] && [ "$cur" != "$old" ] || { echo "diff-ci-test: FAIL [pin-swap] cannot read a coordinator tag other than $old from $E" >&2; exit 1; }
rollback() { sed "s#agent-coordinator:$cur\$#agent-coordinator:$old#; s#agent-coordinator, newTag: $cur }#agent-coordinator, newTag: $old }#" "$1"; }
for f in "$E" "$K" "$C" "$G"; do
  rollback "$f" >"$T/$(basename "$f").base"
  cmp -s "$f" "$T/$(basename "$f").base" && { echo "diff-ci-test: FAIL [pin-swap] fixture rollback changed nothing in $f — re-aim it" >&2; exit 1; }
done
pinbase() { tree_with "$E" "$T/images.env.base" "$K" "$T/kustomization.yaml.base" "$C" "$T/${1:-composition.yaml.base}" "$G" "$T/gc-mirrors.yaml.base"; }
# 9a. the exact four-file tag swap → the replays skip; the rows that do read the pins still run
sel "$(pinbase)" "$E" "$K" "$C" "$G"
is pin-swap clause-replay false
is pin-swap manifest-lint true
is pin-swap xr-render true
# 9b. the same plus one non-pin line in composition.yaml → the replays run
sed '0,/command: \["bash", "-lc"\]/s//command: ["bash", "-c"]/' "$T/composition.yaml.base" >"$T/c-extra"
cmp -s "$T/c-extra" "$T/composition.yaml.base" && { echo "diff-ci-test: FAIL [pin-swap+line] fixture sed matched nothing" >&2; exit 1; }
sel "$(pinbase c-extra)" "$E" "$K" "$C" "$G"
is pin-swap+line clause-replay true
# 9c. a pin line whose registry host changes (base on ghcr) → the replays run
sed "s#^AGENT_COORDINATOR_IMAGE=registry\.teststuff\.net/#AGENT_COORDINATOR_IMAGE=ghcr.io/teststuffstash/#" "$T/images.env.base" >"$T/e-host"
cmp -s "$T/e-host" "$T/images.env.base" && { echo "diff-ci-test: FAIL [pin-host] fixture sed matched nothing" >&2; exit 1; }
sel "$(tree_with "$E" "$T/e-host")" "$E"
is pin-host clause-replay true
# 9d. a pin line added rather than swapped in place (the base lacks one) → the replays run
awk -v o="agent-coordinator:$old" 'index($0,o) && !d {d=1; next} 1' "$T/composition.yaml.base" >"$T/c-less"
sel "$(tree_with "$C" "$T/c-less")" "$C"
is pin-added clause-replay true
# 9e. a pin line moved: the base holds the two Component pins in the other order (separator kept,
#     so the FU-328 layout fixture would still pass — but a move is not a swap) → the replays run
python3 - "$T/kustomization.yaml.base" "$T/k-moved" <<'PY'
import sys
lines = open(sys.argv[1]).read().split("\n")
ci = next(i for i, l in enumerate(lines) if "name: registry.teststuff.net/agent-coordinator," in l)
bi = next(i for i, l in enumerate(lines) if "name: registry.teststuff.net/agent-base," in l)
lines[ci], lines[bi] = lines[bi], lines[ci]
open(sys.argv[2], "w").write("\n".join(lines))
PY
sel "$(tree_with "$K" "$T/k-moved")" "$K"
is pin-moved clause-replay true
# 9f. base side unreadable (no copy in the base tree, no API fallback) → the replays run
sel nope "$E" "$K" "$C" "$G"
is pin-unreadable clause-replay true
# 9g. a non-pin file under CLAUSE_PATHS beside the swap keeps the replays
sel "$(pinbase)" "$E" "$K" "$C" "$G" agents/agent-session.sh
is pin-swap+agents clause-replay true

# 10. the retro island's suite row runs for every path the suite reads outside islands/retro/ (homelab#3442)
for p in agents/issue_body.py agents/retro-project.sh agents/retro_activity.py agents/retro_findings.py agents/retro_guard_expr.py \
  agents/retro_pipeline.py agents/retro_queue.py agents/retro-report-floor.sh agents/retro-session.sh \
  agents/retro-cadence-test.sh agents/retro-activity-test.py agents/retro-findings-test.py \
  agents/retro-pipeline-test.py agents/coordinator/retro-argo.yaml agents/replay/run.sh \
  docs/agents/retros/2026-11-16-platform-r12-opus.md gateway/scripts/lib/snippets.sh \
  agents/replay/stubs/x agents/replay/fixtures/retro-quiet-guard/x \
  agents/replay/fixtures/retro-cell-report/x agents/replay/fixtures/retro-activity-window/x \
  agents/replay/fixtures/retro-harvest/x agents/replay/fixtures/retro-harvest-push/x \
  agents/replay/fixtures/retro-push-belt/x agents/replay/fixtures/retro-harvest-publish/x \
  docs/agents/retros/BRIEF.md docs/agents/retros/SERIES-BRIEF.md docs/agents/retros/CROSS-REVIEW.md \
  agents/coordinator/README.md agents/estimate_budget.py agents/argv-guard.sh agents/kube.sh \
  islands/retro/scripts/ci.sh scripts/uv-sync-retry.sh; do
  sel nope "$p"
  is "retro-row $p" bash-islands-retro-scripts-ci-sh true
done
sel nope docs/runbook.md
is retro-row-runbook bash-islands-retro-scripts-ci-sh false

# 12. the intake island's suite row runs for what its sitting cases copy (homelab#5603), and a file in
#     a subdirectory of agents/ does not select it unless the row names it
for p in agents/gateway-admit.sh agents/harness-run.sh islands/intake/rules/intake.md \
  islands/intake/scripts/experiment.py islands/intake/devbox.json islands/intake/tests/island-intake-test.sh \
  argocd/resources/agent-gateway/prometheusrule.yaml; do
  sel nope "$p"
  is "intake-row $p" bash-islands-intake-scripts-ci-sh true
done
for p in agents/coordinator/README.md agents/replay/fixtures/x; do
  sel nope "$p"
  is "intake-row-narrow $p" bash-islands-intake-scripts-ci-sh false
done


# 11. the updater-rerun rule. The API is canned (DIFF_CI_API_DIR): head H is a web-flow merge of base
#     commit M over P, P carries a green ci, and the base changed one launch-island file since P.
A="$T/api"; EV="$T/event.json"
apifile() { printf '%s' "$A/$(printf '%s' "$1" | tr -c 'A-Za-z0-9._-' '_')"; }
merge()   { printf '{"parents":[{"sha":"%s"},{"sha":"%s"}],"committer":{"login":"%s"},"commit":{"verification":{"verified":%s}}}' "$1" "$2" "${3:-web-flow}" "${4:-true}"; }
checks()  { printf '{"check_runs":[{"app":{"slug":"github-actions"},"status":"completed","conclusion":"%s"}]}' "$1"; }
files()   { printf '%s\n' "$@" | jq -R '{filename: .}' | jq -s '{files: .}'; }
world() {  # the green one-merge world; each case below overwrites one answer
  rm -rf "$A"; mkdir -p "$A"
  printf '{"pull_request":{"head":{"sha":"H"},"base":{"sha":"B"}}}' >"$EV"
  merge P M >"$(apifile commits/H)"
  printf '{"ahead_by":0}' >"$(apifile compare/B...M)"
  checks success >"$(apifile "commits/P/check-runs?check_name=ci")"
  files islands/launch/src/x.py docs/ci.md >"$(apifile compare/P...M)"
}
rsel() { printf '%s\n' "$@" >"$T/list"; GITHUB_EVENT_PATH="$EV" DIFF_CI_API_DIR="$A" DIFF_CI_BASE_GIT_REF=nope bash scripts/diff-ci.sh --ci-outputs "$T/list" >"$T/out" 2>"$T/err"; }
SCAN=bash-islands-scan-scripts-ci-sh; LAUNCH=bash-islands-launch-scripts-ci-sh
# 11a. a scan PR, the base moved only the launch island → the scan suite skips; a row both reach runs
world; rsel islands/scan/src/x.py docs/ci.md
is rerun-narrow "$SCAN" false
is rerun-narrow "$LAUNCH" false        # the PR never selected it; the base's change does not add it
is rerun-narrow docs-graph-lint true
# 11b. the base moved the scan island too → the scan suite runs
world; files islands/scan/specs/x.md >"$(apifile compare/P...M)"; rsel islands/scan/src/x.py
is rerun-overlap "$SCAN" true
# 11c–11j. every doubt keeps the PR's own selection
world; merge P M someone >"$(apifile commits/H)";                 rsel islands/scan/src/x.py; is rerun-hand-merge "$SCAN" true
world; merge P M web-flow false >"$(apifile commits/H)";          rsel islands/scan/src/x.py; is rerun-unsigned "$SCAN" true
world; printf '{"ahead_by":2}' >"$(apifile compare/B...M)";       rsel islands/scan/src/x.py; is rerun-not-base "$SCAN" true
world; checks failure >"$(apifile "commits/P/check-runs?check_name=ci")"
printf '{"parents":[{"sha":"Q"}],"committer":{"login":"x"},"commit":{"verification":{"verified":false}}}' >"$(apifile commits/P)"
rsel islands/scan/src/x.py; is rerun-red-content "$SCAN" true
world; rm "$(apifile compare/P...M)";                              rsel islands/scan/src/x.py; is rerun-api-down "$SCAN" true
world; files devbox.lock >"$(apifile compare/P...M)";              rsel islands/scan/src/x.py; is rerun-base-lock "$SCAN" true
world; seq 300 | sed 's#^#islands/launch/f#' | jq -R '{filename: .}' | jq -s '{files: .}' >"$(apifile compare/P...M)"
rsel islands/scan/src/x.py; is rerun-300-paths "$SCAN" true
world; rsel islands/scan/src/x.py; GITHUB_EVENT_PATH="$EV" DIFF_CI_API_DIR="$A" DIFF_CI_RERUN_NARROW=0 DIFF_CI_BASE_GIT_REF=nope bash scripts/diff-ci.sh --ci-outputs "$T/list" >"$T/out" 2>/dev/null
is rerun-switch-off "$SCAN" true
# 11k. two stacked updater merges, the run between them cancelled: the walk reaches the green commit
#      and reads the base's changes from there to the NEWEST merged commit
world; merge P1 M >"$(apifile commits/H)"; merge P M0 >"$(apifile commits/P1)"
printf '{"ahead_by":0}' >"$(apifile compare/B...M0)"
checks cancelled >"$(apifile "commits/P1/check-runs?check_name=ci")"
rsel islands/scan/src/x.py; is rerun-walk "$SCAN" false
n=$((n+1)); grep -q 'updater rerun' "$T/err" || { echo "diff-ci-test: FAIL [rerun-walk] no 'updater rerun' line on stderr: $(cat "$T/err")" >&2; fail=1; }
# 11m. --rerun-delta, gate-drift's read: the green sha on stdout, the base's paths in the out file
world; printf '%s\n' islands/scan/src/x.py >"$T/list"
n=$((n+1)); g=$(GITHUB_EVENT_PATH="$EV" DIFF_CI_API_DIR="$A" bash scripts/diff-ci.sh --rerun-delta "$T/list" "$T/rd" 2>/dev/null) && [ "$g" = P ] && grep -qx 'islands/launch/src/x.py' "$T/rd" \
  || { echo "diff-ci-test: FAIL [rerun-delta-mode] expected green sha P and the base's paths, got '$g': $(cat "$T/rd" 2>/dev/null)" >&2; fail=1; }
world; merge P M someone >"$(apifile commits/H)"
n=$((n+1)); ! GITHUB_EVENT_PATH="$EV" DIFF_CI_API_DIR="$A" bash scripts/diff-ci.sh --rerun-delta "$T/list" "$T/rd" >/dev/null 2>&1 \
  || { echo "diff-ci-test: FAIL [rerun-delta-mode-off] a hand-made merge must exit non-zero" >&2; fail=1; }
# 11l. no event file (a local run, a push) → the rule never engages
world; printf '%s\n' islands/scan/src/x.py >"$T/list"; DIFF_CI_API_DIR="$A" DIFF_CI_BASE_GIT_REF=nope bash scripts/diff-ci.sh --ci-outputs "$T/list" >"$T/out"
is rerun-no-event "$SCAN" true

[ "$fail" -eq 0 ] || exit 1
echo "diff-ci-test: ok ($n assertions over the --ci-outputs selection)"
