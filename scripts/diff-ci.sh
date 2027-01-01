#!/bin/bash
# diff-ci — run only the CI gates the current diff can affect (#518, 2026-08-31): the local
# pre-flight for agents and the seat. Same devbox tasks CI runs, scoped by a path→task map.
#
# ONE HOME: this map is the canonical statement of "which paths feed which gate".
# `.github/workflows/ci.yaml`'s changed-paths step eval-extracts PROM_PATHS/CLAUSE_PATHS from
# THIS file (the scripts/pin-only-lint.sh one-home pattern; the #518 flip landed 2026-08-31) —
# edit trigger sets here, never inline there. Since 2026-10-09 CI's PR skip map is the WHOLE MAP
# (`--ci-outputs` below), so a too-narrow row CAN merge a defect a PR run skipped — the master push
# runs every gate regardless, so the miss reds master on the next push and the fix is a wider row.
# The PR-context gates (pin-only-lint, governance-lint, the ADR-103
# ratchet) need the PR's base/author and do not run here.
#
# Usage: devbox run diff-ci [base-ref]
#   Compares merge-base(base-ref, HEAD)..worktree (staged + unstaged + untracked included);
#   base-ref defaults to origin/master.
#        devbox run diff-ci -- --coverage-only
#   Runs ONLY the coverage belt below (no git base needed) and exits 0/2. This is the CI
#   form (#2072): the belt was local-only and rotted the first time a ci.yaml step landed
#   without a MAP row (#2026's pin-only-lint-test — every worker's pre-flight went red on
#   pristine master). With ci.yaml running it, a new step without a row reds the PR that
#   adds the step, not the next person's pre-flight.
#        devbox run diff-ci -- --rerun-delta <pr-changed-files> <out>
#   The updater-rerun rule alone (below), for the gate-drift report: exit 0, the green sha on stdout.
#        devbox run diff-ci -- --ci-outputs <changed-files>
#   The CI skip map (2026-10-09): one `<key>=true|false` line per MAP row for $GITHUB_OUTPUT,
#   key = ci_key(task) below. Every ci.yaml gate step reads its own key with
#   `if: steps.diff.outputs.<key> != 'false'` — absent (push / dispatch: the diff step is skipped)
#   means RUN, so master pushes run everything (the net). Fails open: an empty/unreadable list,
#   or a change to ci.yaml, prints true for every row. The other shared inputs below are read for
#   WHAT changed (2026-11-13 — ~40 % of the full runs were a one-task edit; numbers in
#   docs/spikes/ci-runtime-2026-11.md), each failing open when the base side cannot be read:
#     devbox.json   only `shell.scripts` entries changed → the rows of those tasks, of every task
#                   whose script calls one, and of every tracked file that calls one (`devbox run
#                   <task>`; prose and recorded data excluded: *.md, *.json, *.txt, fixtures/,
#                   worlds/); any other key → every row
#     devbox.lock   every row except the gateway island's (its tasks run in gateway/'s own devbox;
#                   any task whose script runs `cd gateway &&`; the root closure is proven by
#                   the warm step every run pays)
#     diff-ci.sh    the rows whose task or regex differ from the base's (`--dump-map` below)
#     agent-image pin files (PIN_FILES below — the deploy-pin's CLAUSE_PATHS inputs)
#                   a pure tag swap (every changed line an agent-image pin line, in place, same
#                   image name, only the tag differs) is not a clause-replay input: the replays run
#                   devbox tools, never the pinned image, and the two FU-328 fixtures that read
#                   these files check the image name and the line layout, which a swap keeps
#                   (homelab#4661: replays were 622 s of a 644 s job). Every other row, and any
#                   other edit to these files, is selected as before.
#                   The updater-rerun rule: when the PR head is a merge of the base branch that
#                   GitHub itself made (update-branch: two parents, committed and signed by
#                   web-flow) and the commit under it already carries a green `ci`, a row the PR
#                   selects runs only if the base branch's own changes since that green commit
#                   match the row too. The green run tested the PR's content; the merge adds only
#                   the base's changes, and a row they cannot reach has nothing new to test. Any
#                   doubt keeps the PR's full selection: an unreadable API, a hand-made merge, no
#                   green commit within 12 merges, 300+ changed paths, or devbox.json,
#                   devbox.lock, diff-ci.sh or ci.yaml on either side. DIFF_CI_RERUN_NARROW=0
#                   turns the rule off. docs/ci.md §Updater reruns.
#   The base side is origin/master in a full clone, else the PR base via the API
#   (GITHUB_BASE_REF + GITHUB_REPOSITORY + GH_TOKEN, all present in ci.yaml's diff step).
set -euo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"   # absolute: --ci-outputs re-invokes itself after the cd
cd "$(dirname "$0")/.."

# Single-line assignments — ci.yaml `eval "$(grep -m1 '^PROM_PATHS=' scripts/diff-ci.sh)"`s
# these verbatim (the #518 flip, live 2026-08-31); keep them one line, single-quoted, eval-safe.
PROM_PATHS='^(argocd/|tofu/|scripts/prometheus-rules-lint\.sh|devbox\.(json|lock)$)'
# CLAUSE_PATHS carries the agent-images pin pair (FU-328): the images-env-concurrent-pins and
# agent-images-not-public replays read it, and a deploy-pin PR touches nothing under agents/.
# The var-run-argo suite (homelab#4204) scans every Argo manifest: the two outside agents/ and the lint ride too.
CLAUSE_PATHS='^(agents/|argocd/components/agent-images/|argocd/resources/(agentstack/composition|version-sets/probe-argo)\.yaml$|scripts/var-run-argo-lint\.py$|devbox\.(json|lock)$)'
# The agent-gateway island's suite + everything it feeds (gateway-ci, gateway-evidence and its
# bucket publish): gateway/, the shared `uv sync` retry helper its ci.sh calls, and the
# deployed policy the suite loads. ONE copy — the
# PR-close purge (gateway-specs-pr-purge.yaml) deliberately has no paths filter so it cannot drift.
GATEWAY_PATHS='^(gateway/|scripts/uv-sync-retry\.sh$|argocd/resources/agent-gateway/policy\.json$)'
# #1315: the Composition, the two cluster pins it renders with (functions + provider version),
# the gate's own script/fixtures, and the devbox closure that ships the nix provider.
PUBLICROUTE_PATHS='^(argocd/resources/publicroute/|argocd/resources/crossplane/(providerconfig|functions)\.yaml$|argocd/platform/crossplane\.yaml$|scripts/publicroute-tf-validate\.sh$|scripts/xr-render-lib\.sh$|scripts/fixtures/publicroute/|devbox\.(json|lock)$)'
# xr-render (G4 class gate): every XRD/Composition + the committed XRs/claims it discovers + the two
# cluster pins it renders with + the tool itself. Claims outside these dirs are the master-push net's.
XR_RENDER_PATHS='^(argocd/resources/(agentstack|publicroute|crossplane)/|argocd/platform/crossplane\.yaml$|agents/fixer/.*agentstack\.yaml$|scripts/xr-render|scripts/fixtures/(publicroute|agentstack-provision)/|devbox\.(json|lock)$)'
# the management box's policy + its readers (ADR-131): the stage-1 fixtures + the fail-closed reads.
# + Renovate's config and the substrate-window lint (ADR-180): mgmt-window-test.sh runs that lint over
# the committed pair, so a schedule edit reaches GitHub's `ci` through the existing step.
# + the two files mgmt-kata-probe.sh reads: the launch island's docker-run volume, the dind image pin.
MGMT_PATHS='^(policy/mgmt/|islands/launch/src/launch/pod_place\.py$|argocd/components/agent-images/images\.env$|mgmt/scripts/mgmt-[a-z-]*\.sh$|mgmt/scripts/mgmt-root-env/|scripts/iac-sentinel\.sh$|scripts/maintenance-window\.sh$|scripts/substrate-window-lint\.sh$|\.github/renovate-global\.json$|devbox\.(json|lock)$)'

# task:trigger-regex (first `:` splits; task may carry args and is word-split at run time).
# Buckets are deliberately COARSE (agents/ runs the whole agents suite, ~10 quick tasks) —
# precision is only worth chasing on the expensive rows (the two heavies + the self-tests
# scoped to their deployment dir).
MAP=(
  # + the backup Garage LXC's version: vendor-garage-chart.sh --verify holds it to the in-cluster pin
  "argocd-validate-pins:^(argocd/|scripts/(argocd-validate-pins|vendor-garage-chart)\\.sh$|ansible/group_vars/garage_backup\\.yml$)"
  # report-only workload standards over every Application's RENDERED manifests (charts included —
  # iac-lane.md L0b's render pass, standing alone): the vendored+local policies, the checker, and
  # everything the ArgoCD layer applies. Exit 0 in --report mode; no ci.yaml step yet (operator-direct).
  # (+ the backup LXC's group_vars: vendor-garage-chart.sh --check is what proves garage_sha256)
  "component-check:^(argocd/|policy/component/|scripts/(component-check|vendor-kyverno-policies|vendor-garage-chart)\.sh$|ansible/group_vars/garage_backup\.yml$)"
  "manifest-lint:^argocd/"
  "agentstack-rbac-lint:^argocd/resources/(agentstack|crossplane)/"
  "sentinel-smoke:^(policy/iac(-audit)?/|scripts/iac-sentinel(-test)?\.sh|scripts/iac-policy-test\.sh|scripts/fixtures/iac-policy/|devbox\.(json|lock)$)"
  "mgmt-policy-test:$MGMT_PATHS"
  # Renovate's substrate schedule names the substrate window's own Saturdays (ADR-180, management-box.md
  # §MB6 "The slot"): ~2 s, offline. `.github/renovate-global.json` is operator-direct, and
  # mgmt-policy-test is PUSH_HEAVY, so THIS row is what the pre-push hook runs on a schedule edit.
  # No ci.yaml step: GitHub's `ci` runs the same lint inside mgmt-policy-test (mgmt-window-test.sh).
  "substrate-window-lint:^(\\.github/renovate-global\\.json$|policy/mgmt/plan-input\\.yaml$|scripts/substrate-window-lint\\.sh$|mgmt/scripts/mgmt-(lib|tools)\\.sh$)"
  "prometheus-rules-lint:$PROM_PATHS"
  "exporter-self-test:^argocd/resources/github-exporter/"
  # the chart-revert receiver's unittest suite (fu-1990 design Parts 4 + 7). Until 2026-12-21 no gate
  # ran it at all. No ci.yaml step yet (ci.yaml is pin-only-guarded; operator-direct).
  "chart-revert-self-test:^argocd/resources/chart-revert/"
  # live pages renderer (ADR-171): stdlib unittest over pages/ templates + a fake Prometheus
  "-- python3 argocd/resources/live-pages/render_test.py:^argocd/resources/live-pages/"
  "edge-probe-self-test:^argocd/resources/cloudflare-exporter/"
  "spend-probe-self-test:^argocd/resources/cloudflare-exporter/"
  # the version-set probe's parsers + exposition (homelab#2014), plus python-set.py: the root devbox python
  # and every python:X.Y image pin under argocd/resources/ + scripts/ agree on one major.minor — so any
  # file under those trees (where a pin can move) and the devbox pair select it.
  "version-sets-selftest:^(argocd/resources/|scripts/|devbox\.(json|lock)$)"
  "publicroute-tf-validate:$PUBLICROUTE_PATHS"
  # ci.yaml runs it PR-only as `xr-render -- --diff <base>` (base↔head render diff); locally the
  # row renders every input at the worktree. Its ci.yaml step lands operator-direct (pin-only-guarded).
  "xr-render:$XR_RENDER_PATHS"
  "argo-lint:^agents/coordinator/"
  # the users role's key plan (one pair on every router node) — ci.yaml step landed operator-direct 2026-11-27
  "opnsense-users-self-test:^(ansible/roles/opnsense-users/|scripts/opnsense-api-users)"
  "router-self-test:^argocd/resources/openrouter-proxy/"
  "proxy-self-test:^argocd/resources/openrouter-proxy/"
  # The gateway island's ONE gate (gateway/scripts/ci.sh via its own devbox: uv sync, ruff, pytest
  # + evidence, spec gate) — ADR-139 / context-and-autonomy.md P2. Scoped to the island dir plus
  # the deployed policy the suite loads (test_model_resolve / test_codex_oauth read
  # argocd/resources/agent-gateway/policy.json — an edit to it must run the rows that check it).
  "gateway-ci:$GATEWAY_PATHS"
  # The island's specs-site publish (gateway/scripts/specs-publish.sh — mkdocs build + mirror to the
  # gateway-specs bucket; soft-skips without GATEWAY_SPECS_S3_* creds, so locally it is the dogfood
  # build). Same trigger as the gate it rides behind in ci.yaml. WAN-bound (uv fetches the mkdocs
  # pins) → PUSH_HEAVY below keeps it off the pre-push hook.
  "gateway-specs-publish:^gateway/"
  # ADR-156 step 4: the reviewer's evidence pack from the gateway suite's raw Allure results; it
  # rides the gateway-ci step's skip key in ci.yaml (no suite run, no results). WAN-bound (uv fetches
  # the pinned snippets wheel) → PUSH_HEAVY. Same trigger as gateway-ci (the suite it packs).
  "gateway-evidence:$GATEWAY_PATHS"
  # …and its upload to the gateway-specs bucket (gateway/scripts/evidence-publish.sh; ci.yaml keys it
  # off the gateway-evidence step's outcome). Soft-skips without creds; WAN/LAN-bound → PUSH_HEAVY.
  "gateway-evidence-publish:$GATEWAY_PATHS"
  # The island's rendered-browser specs-site leg (gateway/scripts/e2e-specs-site.sh → playwright image
  # via docker: every spec page's Mermaid diagrams render, every flowchart node link lands on its
  # requirement heading — the oracle-fleet e2e-specs-site shape). Inputs: the site config, the
  # staged renderer init, any spec page, the build and the leg itself. Docker pull + WAN → PUSH_HEAVY.
  "gateway-specs-site-e2e:^gateway/(mkdocs\.yml$|site-assets/|specs/.*\.md$|scripts/(specs-build|e2e-specs-site)\.sh$|scripts/lib/site-build\.sh$|scripts/e2e/test_specs_site\.py$)"
  "responder-behaviour-test:^agents/"
  # the retro collector/pipeline contract tests: their only inputs are the two modules + the two tests (FU-058)
  "retro-test:^agents/retro[_-](activity|pipeline)"
  # + the island intake selector: intake is the dig's consumer and its harness runs in this gate (FU-320)
  "deep-dig-test:^(agents/|islands/intake/|gateway/[^/]+\.md$|docs/intake/|docs/agents/retros/ISLAND-RULES-BRIEF\.md$)"
  "estimate-budget -- --self-test:^agents/"
  "rail-degrade-replay:^agents/"
  "state-fp-replay:^agents/"
  "clause-replay:$CLAUSE_PATHS"
  "goal-findings-self-test:^agents/"
  "footprint-test:^agents/"
  "touches-check-test:^agents/"
  "model-id-test:^(agents/|argocd/resources/openrouter-proxy/)"
  "merge-path-lint:^(agents/|scripts/merge-path-lint\.py|docs/agents/)"
  "agents-registration-lint:^(agents/|tofu/github/|scripts/agents-registration-lint|argocd/resources/agent-gateway/git-broker-rbac)"
  "github-apps-lint:^(agents/|scripts/|docs/github-apps|argocd/resources/github-mirror/)"
  "prompt-transport-lint:^(agents/|argocd/|scripts/)"
  "py-compile-lint:\.py$"
  # every tracked shell file + the lint itself (the replay suite also runs it, fixtures/sigpipe-lint/)
  "sigpipe-lint:(\.(sh|bash)$|^scripts/sigpipe-lint\.py$|^githooks/|^agents/replay/stubs/)"
  # ShellCheck -S warning over the same tracked shell, ratcheted by its baseline (ADR-113, FU-185);
  # ~50s on 8 cores (the 7k-line clause files dominate). Its ci.yaml step lands operator-direct
  # (ci.yaml is pin-only-guarded); the row is ready for it.
  "shellcheck-lint:(\.(sh|bash)$|^scripts/shellcheck-(lint\.py|baseline\.txt)$|^githooks/)"
  "shim-self-test:^scripts/claude-model-shim\.py"
  # the self-test's only inputs are scripts/pin-only-lint.sh + scripts/pin-only-lint-test.sh (#2072)
  "pin-only-lint-test:^scripts/pin-only-lint"
  # the self-test's inputs: the CLI + its test, and the vendored hook copy it asserts byte-identical (ADR-150)
  "upgrade-lease-test:^(agents/upgrade-lease|argocd/resources/kube-prometheus-stack-lease/upgrade-lease\.sh)"
  "devbox-update-test:^scripts/devbox-update|^scripts/lock-cache-check|^scripts/fixtures/devbox-update/"
  # the self-test's only inputs are scripts/governance-lint.sh + scripts/governance-lint-test.sh (FU-296)
  "governance-lint-test:^scripts/governance-lint"
  # the lint, its test, and the member table the lint reads (ADR-178)
  "old-launcher-lint-test:^(scripts/old-launcher-lint|islands/launch/README\.md$)"
  # the keep-set's selection rule; its only input is the script itself (FU-274)
  "registry-keep-set-test:^scripts/registry-keep-set"
  # who may push where on the first-party registry: the deployed nginx config in a real nginx (from
  # the devbox closure) against a stub upstream, the htpasswd files rendered from the deployed
  # ExternalSecret template, and the mint verb against a stub writer. ~20s, no network. No ci.yaml
  # step yet (ci.yaml is pin-only-guarded; operator-direct) — until then `devbox run diff-ci` and
  # the pre-push hook run this row; GitHub's `ci` does not.
  "registry-auth-test:^(argocd/resources/registry/(registry|htpasswd-externalsecret)\\.yaml$|scripts/registry-(auth-test|push-mint)\\.sh$|scripts/fixtures/registry-auth/|devbox\\.(json|lock)$)"
  # the belt's own CI invocation, covered by the belt: ci.yaml's `devbox run diff-ci -- --coverage-only`
  # is extracted below as task `diff-ci` and matches this row's first word. Locally this is one
  # level of recursion (a belt-only run, no git base) that exits in well under a second.
  "diff-ci -- --coverage-only:^(scripts/diff-ci(-test)?\.sh|\.github/workflows/ci\.yaml)$"
  # every input and output of the lint, not machines/ alone: the generated version line (README.md,
  # CLAUDE.md) reads tofu/variables.tf, and check 2 holds the three PXE/USB Talos pins to it. A
  # substrate bump touches only these — under the machines/-only row its PR skipped the one gate
  # that proves the bump is whole (the Renovate class-6 lane, .github/renovate-global.json).
  "machines-lint:^(machines/|mgmt/nixos/hosts/mgmt/bmc\.json$|tofu/variables\.tf$|tofu/provisioning/variables\.tf$|ansible/group_vars/matchbox\.yml$|scripts/(machines-lint|talos-usb)\.sh$|README\.md$|CLAUDE\.md$)"
  # the scan island's gate (homelab#3389, islands/scan/): ruff + pytest incl. the replay-family adapter.
  # The `-- <cmd>` form because the root devbox.json is codeowner-author (no named root task). CI runs it
  # as the "Scan island suite" step (#3391).
  "-- bash islands/scan/scripts/ci.sh:^(islands/scan/|scripts/uv-sync-retry\.sh$|agents/replay/(fixtures/(major-handoff|updater|stale-armed-retry|review-pick|assembly-review-dispatch|assembly-cr-(emit|themed-emit|no-trailer|debounced|merge-debounced|dispatch-marker)|assembly-ci-red|c9-rearm|reflex-breaker|goal|dispatch-phase|item-class|item-class-batch|scan-phase-marker|session-atomic-gate|fu146-resumable-quoted|queued-body-tsv|queued-derivation|scan-lane-walk|scan-touches-footprint-hold|footprint-hold-goal-exempt|footprint-hold-writerless|pr-cap-per-base|session-belt|live-worker-pod|clause-coverage|c4c5-open-pr-link|c4c5-pod-liveness|coordinator-pod-manifest|changes-requested|merge-conflict|cr-merge-conflict-deadlock|arbitrate|ci-red-arbitrate-belt|ci-red-fleet-hold|ci-red-goal-head-excluded|ci-red-human-ruling-hold|ci-red-rounds-sibling-mention|ci-red-rounds-two-channels|ci-red-stale-sha-escalates|ci-red-stale-sha-hold|unarmed-major|fleet-reader-rekey|fleet-fault-unlatch-[a-z-]+|doorbell|fu143-goal-child-closeout|merged-closeout-[a-z0-9-]+|unit-fast-path-author|unit-fast-path-blocked-on|fu143-fast-path-goal-head|renovate-rebase-tick-(adapted|already-ticked|no-checkbox|unticked))/|stubs/|run\.sh$)|agents/(major-handoff|update-pr-branch|renovate-currency|machine-comment|review-reflex|pr-last-edited|pr-same-patch|coordinator-scan|coordinator-session|touches-check|kube|footprint)\.sh$|agents/issue_body\.py$)"
  # the scan island's browsable specs site (islands/scripts/specs-site.sh: the suite for its evidence,
  # the mkdocs build, the mirror to the scan-specs bucket; soft-skips the upload without
  # GATEWAY_SPECS_S3_* creds, so locally it is the dogfood build). Inputs: the island, the script, and
  # the gateway pieces it shares (config, assets, the build/upload/evidence libs). WAN-bound and
  # minutes long → kept off the pre-push hook by PUSH_HEAVY_CMDS below.
  "-- bash islands/scripts/specs-site.sh publish scan:^(islands/(scan|scripts)/|gateway/(mkdocs\.yml$|site-assets/|site-overrides/|scripts/allure-report\.sh$|scripts/lib/(site-build|s3-publish|snippets)\.sh$))"
  "maint-self-test:^(scripts/(maintenance-window|node-maintenance\.sh$|host-maintenance\.sh$)|agents/seat-window\.sh$)"
  # the self-test drives the verb against stubs; mgmt-tf's `summary` line format is its plan-scope input.
  # Its ci.yaml step lands operator-direct (ci.yaml is pin-only-guarded); the row is ready for it.
  "runner-maint-self-test:^(scripts/runner-maintenance|mgmt/scripts/mgmt-tf\.sh$|tofu/ci-runner\.tf$|machines/machines\.yaml$)"
  # `node-maintenance.sh recreate` against stubs: the plan-scope input is mgmt-tf's `summary` line, the
  # declaration it reads is var.nodes. No ci.yaml step yet (ci.yaml is pin-only-guarded; operator-direct).
  "node-recreate-self-test:^(scripts/node-maintenance\.sh$|scripts/node-recreate-self-test\.sh$|mgmt/scripts/mgmt-tf\.sh$|tofu/variables\.tf$)"
  # the jail-cluster verb + its admission policy (ADR-167): render, the policy decision table, the verb vs a
  # fake kubectl. Scoped to the rig's OWN files — the rig is optional (ADR-108), so an edit elsewhere
  # (agents/agent-session.sh, argocd/components/agent-images/images.env) never runs it; no ci.yaml step.
  "jail-cluster-self-test:^(scripts/jail-cluster|scripts/fixtures/jail-cluster/|argocd/resources/jail-clusters/)"
  # the ESO tenancy guards' decision table (ADR-168): kyverno over the policy file, no cluster.
  "-- bash scripts/eso-guard-test.sh:^(scripts/eso-guard-test\.sh$|scripts/fixtures/eso-guard/|argocd/resources/extras/eso-guard\.yaml$)"
  # the workbench loop-home guards' decision table (workbench Workflows never run as agentstack-loop).
  "-- bash scripts/workbench-guard-test.sh:^(scripts/workbench-guard-test\.sh$|scripts/fixtures/workbench-guard/|argocd/resources/agentstack/workbench-workflow-guard\.yaml$)"
  # AgentStack repos[].provision (ADR-169): fixtures render through the pinned pipeline, the rendered
  # Terraform parses, every adoption is equivalent to the legacy module it takes over, the guards refuse.
  # Fetches the engine/function binaries through the LAN mirrors like xr-render (seconds once cached).
  # No ci.yaml step yet (ci.yaml is pin-only-guarded; operator-direct).
  "-- bash scripts/agentstack-provision-test.sh:^(argocd/resources/(agentstack|crossplane)/|argocd/platform/crossplane\.yaml$|scripts/(agentstack-provision-test\.sh|provision-adopt-check\.py|xr-render-lib\.sh)$|scripts/fixtures/agentstack-provision/|devbox\.(json|lock)$)"
  # Garage metadata peer seed: the init container's script against fixture dirs + a fake nc, and the
  # seat script against a fake kubectl (which runs the real script's `pick`). No ci.yaml step yet
  # (ci.yaml is pin-only-guarded; operator-direct) — until then `devbox run diff-ci` and the
  # pre-push hook's --push-gates run these rows; GitHub's `ci` does not.
  "-- bash argocd/resources/garage-meta-rotation/meta-rotate-test.sh:^(argocd/resources/garage-meta-rotation/meta-rotate|scripts/garage-meta-seed)"
  "-- bash scripts/garage-meta-seed-test.sh:^(argocd/resources/garage-meta-rotation/meta-rotate\.sh$|scripts/garage-meta-seed)"
  # the runner-image pre-pull pool gate: the script daemonset.yaml deploys, run once per zone against a
  # stand-in Prometheus (it must HOLD when it must). No ci.yaml step yet (operator-direct), as above.
  "-- bash argocd/resources/runner-image-prepull/gate-test.sh:^argocd/resources/runner-image-prepull/"
  # the fstrim guard: the script fstrim.yaml deploys, against stubbed wget/fstrim (it must TRIM when
  # the pool's meter is stale). No ci.yaml step yet (operator-direct), as above.
  "-- bash argocd/resources/node-fstrim/guard-test.sh:^argocd/resources/node-fstrim/"
  # the GitHub → Forgejo mirror script against local bare repos + a stub API (no prune, no repo
  # creation, the metrics contract). ci.yaml runs it as the "github-mirror script test" step.
  "github-mirror-test:^argocd/resources/github-mirror/mirror(-test)?\.sh$"
  # the python suites' shared `uv sync` (one retry on the shared uv-cache lock race; the five suite
  # rows above/below carry the helper in their triggers) against a stub uv; its only inputs are the
  # helper + its test. No ci.yaml step yet (ci.yaml is pin-only-guarded; operator-direct).
  "-- bash scripts/uv-sync-retry-test.sh:^scripts/uv-sync-retry"
  # the self-test's only inputs are scripts/pr-wait.sh + scripts/pr-wait-test.sh (2026-10-04)
  "pr-wait-test:^scripts/pr-wait"
  # The launch island's gate (islands/launch/scripts/ci.sh: uv sync, ruff, the 12 gateway-admit replay rows
  # as rule()-labelled cases + the stub control; enters the island's own devbox). CI runs it as the
  # "Launch island suite" step (#3391). Island-only trigger: an agents/replay/ change does not re-run it.
  "-- bash islands/launch/scripts/ci.sh:^(islands/launch/|scripts/uv-sync-retry\.sh$)"
  # island intake's SPEC ROOT gate (islands/intake/scripts/ci.sh: uv sync, ruff, the access page's
  # rule()-labelled cases; enters islands/intake/specs-tests/'s own devbox). Its inputs are the island's
  # spec root + tests root and the declared records the access rows read: the rulesets, the sitting's
  # workflow and the token's mint site, the App declaration, the gateway policy. Not in GitHub CI yet
  # (a ci.yaml step is an operator-direct change, the #3627 pattern).
  # The facts page's cases also read the facts check, the selector's island list and the facts files.
  # The transcripts and metrics rows read the transcripts Workspace, the egress policy and the launcher.
  # The sitting cases (specs-tests/tests/test_sitting.py, `_tree`) run the launcher from a copy of these
  # paths: every file directly under agents/, islands/intake/ (all of it — the copy leaves tests/ out,
  # which a POSIX ERE cannot say), docs/intake/ and the gateway's alert rules.
  "-- bash islands/intake/scripts/ci.sh:^(scripts/uv-sync-retry\.sh$|islands/intake/|agents/[^/]+$|argocd/resources/agent-gateway/prometheusrule\.yaml$|docs/intake/|tofu/github/|agents/coordinator/(island-intake-argo|git-token|intake-git|intake-read-git|garage-workspace|egress-cnp)\.yaml$|docs/github-apps\.yaml$|argocd/resources/agent-gateway/policy\.json$)"
  # bash -n + the jq predicates of the specs reviewer's tick on fixtures (ADR-155) + the pack
  # reduction's cases; its inputs are the script, the helper it sources and agents/specs-pack/. Its ci.yaml step lands operator-direct (ci.yaml is pin-only-guarded); the row is ready for it.
  "specs-review-self-test:^agents/(specs-reviewer-session\.sh$|pr-last-edited\.sh$|specs-pack/)"
  # pr-open's refusals, stamp and base against a throwaway repo + stubbed devbox/gh (workflow.md
  # §Gate A); its only input is the script. Its ci.yaml step lands operator-direct, like the row above.
  "pr-open-self-test:^agents/pr-open\.sh$"
  "-- tofu fmt -check -recursive tofu/:^tofu/"
  # the retro island's tests root (Goal #3384): uv sync --frozen + ruff + pytest over the replay oracle.
  # CI runs it as the "Retro island suite" step (#3391).
  "-- bash islands/retro/scripts/ci.sh:^(islands/retro/|scripts/uv-sync-retry\.sh$|agents/(issue_body|retro_activity|retro_findings|retro_guard_expr|retro_pipeline|retro_queue)\.py$|agents/(retro-project|retro-report-floor|retro-session|retro-cadence-test)\.sh$|agents/retro-(activity|findings|pipeline)-test\.py$|agents/coordinator/retro-argo\.yaml$|agents/replay/(run\.sh$|stubs/|fixtures/retro-(quiet-guard|cell-report|activity-window|harvest|harvest-push|harvest-publish|push-belt)/)|docs/agents/retros/2026-11-16-platform-r12-opus\.md$|gateway/scripts/lib/snippets\.sh$|docs/agents/retros/(BRIEF|SERIES-BRIEF|CROSS-REVIEW)\.md$|agents/coordinator/README\.md$|agents/estimate_budget\.py$|agents/(argv-guard|kube)\.sh$)"
  "follow-ups-lint:^docs/"
  # docs-graph-lint's INPUTS are wider than .md: checks #4/#4b read §-code refs out of
  # *.md/*.sh/*.py/*.yaml/*.yml (code comments included) and resolve them against living .md,
  # so a YAML comment can red it. The .md-only row let exactly that through on #2575 — a
  # sigiled code in prometheusrule.yaml, no .md in the diff, PR run SKIPPED the gate, master
  # push ran it and redded every open PR (#2576). Row widened to the gate's real input set;
  # ~7s, so the wider trigger is cheap. Keep this row and scripts/docs-graph-lint.sh's greps
  # in step — that disagreement is the defect class, not the one comment.
  # Widened again to EVERY path (2026-10-31): check #5 scans all tracked text files for committed
  # merge-conflict markers (#2946's sat on master until #3071), so any changed file is an input.
  "docs-graph-lint:."
  "mermaid-lint:(\.md$|^scripts/mermaid-lint)"
  "lock-intake-lint-test:^scripts/lock-intake-lint"
  # the OFFLINE half of lock-intake-lint's 7-day floor, for uv projects (homelab#3425): every uv.lock
  # the change touches carries `[options] exclude-newer` at least 7 days old. The full lint stays PR_ONLY below (it needs
  # the PR's base, api.osv.dev and the registries — a worker pod reaches none of the last two), so
  # without this row a ride's pr-gate was green on a fresh lock that `ci` then refused (PR #3400).
  # The `-- <cmd>` form because the root devbox.json is codeowner-author; no ci.yaml step — `ci`
  # runs the full lint.
  "-- python3 scripts/lock-intake-lint.py --uv-floor:(^|/)uv\.lock$"
  "image-clock-test:^scripts/image-clock"
  # The Renovate package cache's restore/save (docs/renovate.md §The package cache): both verbs
  # against a directory store and a stub aws, ~2 s, no network. The `-- <cmd>` form because the
  # root devbox.json is codeowner-author; no ci.yaml step yet (ci.yaml is operator-direct) — until
  # then `devbox run diff-ci` and the pre-push hook run this row, GitHub's `ci` does not.
  "-- bash scripts/renovate-cache.sh --self-test:^scripts/renovate-cache\.sh$"
  # the cnpg-operator PreSync backup hook's script: the Job it builds and how it reads a Job's
  # status, no API call. Same `-- <cmd>` form and the same gap: no ci.yaml step yet.
  "-- python3 argocd/resources/cnpg-operator/hooks/presync-backup.py --self-test:^argocd/resources/cnpg-operator/hooks/presync-backup\.py$"
  # request-flow-self-test renders docs/patterns/request-flow/{platform,example-*}.yaml with
  # scripts/request-flow-render.py and byte-compares the committed example-*-rendered.md — those
  # are its only inputs (#1390; the round-5 worker on PR#1386 proposed an `agents/` arm too, which
  # nothing in the self-test reads).
  "request-flow-self-test:^(scripts/request-flow-render\.py|docs/patterns/request-flow/|devbox\.(json|lock)$)"
)
# Gates that exist in ci.yaml but are PR-context-only (base/author) — exempt from the
# coverage belt below, with the reason on the record.
PR_ONLY="pin-only-lint governance-lint lock-intake-lint"

# Rows that githooks/pre-push's push-time gate (--push-gates below) must NEVER select, even
# when their path matches — too slow or network-dependent for a hook that runs on every direct
# master push, from anywhere, in well under the ~2 minute budget. CI is unaffected: these still
# run there under the ordinary skip map above. Keyed to the FIRST WORD of a MAP task (matches
# the coverage-belt's own convention below); re-measure before adding a row — this is a cutoff
# call, not a guess. Measured 2026-10-10 in a jail clone, warm .devbox, no docker daemon, LAN
# reachable:
#   argocd-validate-pins    `helm pull` straight from ghcr.io — real WAN on every run.
#   manifest-lint           kubeconform's `default` schema-location falls back to a network
#                           fetch for any CRD this repo hasn't vendored a schema for (the FU-197
#                           flake class) — a WAN risk, not a timing call (it was 1-2s here).
#   mgmt-policy-test        >40s locally with no network at all — just too slow for this gate
#                           (its own fixture suite; mgmt/ changes are rare on the direct lane).
#   prometheus-rules-lint   33s here, 112-126s in ci.yaml's own wall-time accounting — the exact
#                           class CI backgrounds instead of running inline (#518).
#   publicroute-tf-validate  \
#   xr-render                } both pull pinned Crossplane/Cilium function binaries through the
#                           ADR-091 LAN pull-through mirror (192.168.40.21/.20) by digest — fast
#                           and WAN-free when it hits (3-8s measured), but curl's own worst case
#                           (`--connect-timeout 10 -m 300`) is a 5-MINUTE hang per blob on a dead
#                           mirror or an off-LAN push, which blows the budget and the "works from
#                           anywhere" requirement outright.
#   gateway-specs-publish   `uv run --no-project --with mkdocs…` resolves three pins from PyPI on a
#                           cold cache — real WAN on the first run (measured 2026-10-16: ~40s cold).
#   gateway-specs-site-e2e  the same mkdocs build, then a docker pull of the playwright image (LAN
#                           mirror) and `pip install playwright` inside it — minutes, never on a hook.
#   component-check         `helm template` pulls every third-party chart pin (ghcr.io, jetstack,
#                           prometheus-community, cloudsmith, …) — real WAN on every run, ~2 min
#                           wall measured 2026-10-25 in a jail clone (69 Applications, ~860 docs).
PUSH_HEAVY="argocd-validate-pins component-check manifest-lint mgmt-policy-test prometheus-rules-lint publicroute-tf-validate xr-render gateway-specs-publish gateway-evidence gateway-evidence-publish gateway-specs-site-e2e"
# The same exclusion for `-- <cmd>` rows, which have no task name to list above: a prefix per line.
PUSH_HEAVY_CMDS="-- bash islands/scripts/specs-site.sh "

# EGRESS_NEEDS — `task:host`, space-separated: the one host a task cannot run without (the task is
# the first word of its MAP row). The run loop below probes the host before the task and SKIPS the
# task, by name, when the host does not answer: behind an egress allowlist (an agent ride's pod —
# homelab#3088) these gates cannot tell "the tree is wrong" from "the network said no", and their
# red made pr-open refuse every PR touching argocd/. A skip is printed and summed up, never
# counted as a failure. pr-open prints the gate's output only on red, so on a green ride the
# skip is in its gate.log, not on the worker's screen. CI does not go through this loop:
#   argocd-validate-pins  the version-set leg: `helm show chart --repo` at prometheus-community.
#                         CI runs it as its own step (--ci-outputs): a skip here loses nothing.
#   component-check       the kyverno-policies chart, rendered first (exit 2 without it). It has
#                         no CI step (see its MAP row) and is report-only: skipped here, it runs
#                         nowhere for that PR.
# The probe asks only for the host a task cannot start without: a task whose host answers runs
# as before, whatever its other hosts do.
# DIFF_CI_EGRESS_PROBE replaces the probe command (it gets the host as its one argument) — the
# seam scripts/diff-ci-test.sh drives; `--egress-probe` prints what the loop would decide now.
EGRESS_NEEDS="argocd-validate-pins:prometheus-community.github.io component-check:kyverno.github.io"
egress_ok() {
  if [ -n "${DIFF_CI_EGRESS_PROBE:-}" ]; then "$DIFF_CI_EGRESS_PROBE" "$1" >/dev/null 2>&1; return; fi
  curl -s -o /dev/null --connect-timeout 5 -m 10 "https://$1/"
}
# egress_need <task> — the host the task needs, or nothing
egress_need() {
  local en
  for en in $EGRESS_NEEDS; do
    if [ "${en%%:*}" = "${1%% *}" ]; then printf '%s\n' "${en#*:}"; fi
  done
}
if [ "${1:-}" = "--egress-probe" ]; then
  for en in $EGRESS_NEEDS; do
    if egress_ok "${en#*:}"; then echo "${en%%:*} RUN (${en#*:} answers)"; else echo "${en%%:*} SKIP (${en#*:} does not answer)"; fi
  done
  exit 0
fi

# --coverage-only: run the belt and stop (the CI form — see the header). Parsed before the
# base-ref positional so `devbox run diff-ci -- --coverage-only` needs no origin/master.
COVERAGE_ONLY=false
if [ "${1:-}" = "--coverage-only" ]; then COVERAGE_ONLY=true; shift; fi
# ci_key <task> — the GITHUB_OUTPUT key for a MAP row's task: non-alnum runs → '-', trimmed
# (`mgmt-policy-test` → itself, `estimate-budget -- --self-test` → `estimate-budget-self-test`).
ci_key() { printf '%s' "$1" | tr -cs 'a-zA-Z0-9' '-' | sed -e 's/^-*//' -e 's/-*$//'; }
# --dump-map: one `task<TAB>regex` line per MAP row — what --ci-outputs diffs a base copy of this
# script against when the PR edits the MAP.
if [ "${1:-}" = "--dump-map" ]; then
  for entry in "${MAP[@]}"; do printf '%s\t%s\n' "${entry%%:*}" "${entry#*:}"; done
  exit 0
fi
# base_file <path> — the base side's copy on stdout; non-zero when it cannot be read (→ fail open).
base_file() {
  local ref="${DIFF_CI_BASE_GIT_REF:-origin/master}"
  if git cat-file -e "$ref:$1" 2>/dev/null; then git show "$ref:$1"; return; fi
  [ -n "${GITHUB_BASE_REF:-}" ] && [ -n "${GITHUB_REPOSITORY:-}" ] || return 1
  gh api -H 'Accept: application/vnd.github.raw' "repos/$GITHUB_REPOSITORY/contents/$1?ref=$GITHUB_BASE_REF"
}
# devbox_changed_tasks <base devbox.json> — the changed script names + every task whose script calls
# one, transitively; exit 3 when anything outside shell.scripts differs (→ every row).
devbox_changed_tasks() {
  python3 - "$1" devbox.json <<'PY'
import json, re, sys
base, head = (json.load(open(p)) for p in sys.argv[1:3])
def rest(d):
    d = json.loads(json.dumps(d)); d.get("shell", {}).pop("scripts", None); return d
if rest(base) != rest(head):
    sys.exit(3)
bs, hs = base.get("shell", {}).get("scripts", {}), head.get("shell", {}).get("scripts", {})
changed = {k for k in set(bs) | set(hs) if bs.get(k) != hs.get(k)}
text = {k: json.dumps(v) for k, v in hs.items()}
grew = True
while grew:
    grew = False
    for k, t in text.items():
        if k not in changed and any(re.search(r"devbox run (-- )?%s\b" % re.escape(c), t) for c in changed):
            changed.add(k); grew = True
print("\n".join(sorted(changed)))
PY
}
# The agent-image pin files a deploy-pin PR changes that CLAUSE_PATHS selects (header).
PIN_FILES='^(argocd/components/agent-images/(images\.env|kustomization\.yaml)|argocd/resources/agentstack/composition\.yaml)$'
# pin_normalize <file> — the file with the tag of every agent-image pin LINE replaced by <tag>. The
# three line shapes the deploy-pins write; the tag grammar is pin-only-lint.sh's COORD_PIN_ADDED
# group, which covers only the coordinator's two env/Component shapes and only an added `+` line, so
# it cannot be reused whole. Whole-line anchored with a strict tag: anything else on the line (a
# `$(…)` after the tag, a moved line, a host or name change) survives the normalization and differs.
pin_normalize() {
  local img='registry\.teststuff\.net/agent-(base|coordinator)' tag='[A-Za-z0-9._-]+'
  sed -E \
    -e "s#^(AGENT_(BASE|COORDINATOR)_IMAGE=${img}:)${tag}\$#\\1<tag>#" \
    -e "s#^([[:space:]]*image:[[:space:]]*${img}:)${tag}\$#\\1<tag>#" \
    -e "s#^([[:space:]]*-[[:space:]]*\\{[[:space:]]*name:[[:space:]]*${img},[[:space:]]*newTag:[[:space:]]*)${tag}([[:space:]]*\\})\$#\\1<tag>\\3#" \
    "$1"
}
# pin_swap_only <base copy> <path> — 0 when <path> differs from the base copy only in pin-line tags
# (same lines, same positions, same image names); 1 otherwise, a missing head included.
pin_swap_only() {
  [ -f "$2" ] || return 1
  cmp -s <(pin_normalize "$1") <(pin_normalize "$2")
}
# api <path> — one GET under repos/$GITHUB_REPOSITORY. DIFF_CI_API_DIR (diff-ci-test's seam) serves
# canned answers instead: one file per path, every character outside [A-Za-z0-9._-] as `_`.
api() {
  if [ -n "${DIFF_CI_API_DIR:-}" ]; then cat "$DIFF_CI_API_DIR/$(printf '%s' "$1" | tr -c 'A-Za-z0-9._-' '_')"
  else gh api "repos/$GITHUB_REPOSITORY/$1"; fi
}
# Paths whose change selects every row: on either side of an updater rerun they switch the rule off.
EVERY_ROW='^(devbox\.(json|lock)|\.github/workflows/ci\.yaml|scripts/diff-ci\.sh)$'
# rerun_delta <pr-list> <out> — the updater-rerun rule (header). 0 = it applies and <out> holds the
# base branch's changed paths since the newest green commit under the head's merge(s); 1 = it does
# not, with the reason on stderr unless the head is simply not a merge.
rerun_delta() {
  local list="$1" out="$2" ev="${GITHUB_EVENT_PATH:-}" head base c j p1 p2 m="" ahead depth=0
  RERUN_GREEN=""
  [ "${DIFF_CI_RERUN_NARROW:-1}" != 0 ] && [ -n "$ev" ] && [ -r "$ev" ] || return 1
  [ -n "${GITHUB_REPOSITORY:-}" ] || [ -n "${DIFF_CI_API_DIR:-}" ] || return 1
  head=$(jq -r '.pull_request.head.sha // empty' "$ev" 2>/dev/null) || return 1
  base=$(jq -r '.pull_request.base.sha // empty' "$ev" 2>/dev/null) || return 1
  [ -n "$head" ] && [ -n "$base" ] || return 1
  if grep -qE "$EVERY_ROW" "$list"; then return 1; fi
  c="$head"
  while [ "$depth" -lt 12 ]; do
    depth=$((depth + 1))
    j=$(api "commits/$c" 2>/dev/null) || { echo "diff-ci: rerun rule off — commit $c unreadable" >&2; return 1; }
    if [ "$(jq -r '[(.parents | length) == 2, .committer.login == "web-flow", .commit.verification.verified == true] | all' <<<"$j" 2>/dev/null)" != true ]; then
      [ "$c" = "$head" ] || echo "diff-ci: rerun rule off — no green ci under the merge(s) before ${c:0:9}, which GitHub did not merge" >&2
      return 1
    fi
    p1=$(jq -r '.parents[0].sha' <<<"$j"); p2=$(jq -r '.parents[1].sha' <<<"$j")
    # the merged-in side must be the base branch: its tip, or a commit behind it
    ahead=$(api "compare/$base...$p2" 2>/dev/null | jq -r '.ahead_by' 2>/dev/null) || ahead=""
    [ "$ahead" = 0 ] || { echo "diff-ci: rerun rule off — ${c:0:9} merges ${p2:0:9}, not a commit of the base branch" >&2; return 1; }
    [ -n "$m" ] || m="$p2"
    j=$(api "commits/$p1/check-runs?check_name=ci" 2>/dev/null) || { echo "diff-ci: rerun rule off — check runs of $p1 unreadable" >&2; return 1; }
    if [ "$(jq -r '[.check_runs[] | select(.app.slug == "github-actions")] | (any(.conclusion == "success")) and (all(.conclusion != "failure" and .conclusion != "timed_out" and .conclusion != "action_required" and .status == "completed"))' <<<"$j" 2>/dev/null)" = true ]; then
      j=$(api "compare/$p1...$m" 2>/dev/null) || { echo "diff-ci: rerun rule off — compare $p1...$m unreadable" >&2; return 1; }
      [ "$(jq -r '.files | length' <<<"$j" 2>/dev/null || echo 300)" -lt 300 ] || { echo "diff-ci: rerun rule off — the base moved 300+ paths since ${p1:0:9}" >&2; return 1; }
      jq -r '.files[] | .filename, (.previous_filename // empty)' <<<"$j" >"$out"
      [ -s "$out" ] || { echo "diff-ci: rerun rule off — no base changes listed since ${p1:0:9}" >&2; return 1; }
      if grep -qE "$EVERY_ROW" "$out"; then echo "diff-ci: rerun rule off — the base changed $(grep -E "$EVERY_ROW" "$out" | tr '\n' ' ')since ${p1:0:9}" >&2; return 1; fi
      RERUN_GREEN="$p1"
      echo "diff-ci: updater rerun — ${p1:0:9} is green and the head only merges the base over it; rows run where the base's $(grep -c . "$out") changed path(s) since then reach them" >&2
      return 0
    fi
    c="$p1"
  done
  echo "diff-ci: rerun rule off — no green ci within 12 merges under the head" >&2
  return 1
}
# --rerun-delta <pr-changed-files> <out>: the updater-rerun rule alone, for scripts/gate-drift.sh
# (which runs the BASE copy of this file). Exit 0 with the green commit's sha on stdout and the
# base's changed paths in <out> when the rule applies; exit 1 when it does not.
if [ "${1:-}" = "--rerun-delta" ]; then
  rerun_delta "${2:?usage: --rerun-delta <pr-changed-files> <out>}" "${3:?usage: --rerun-delta <pr-changed-files> <out>}" || exit 1
  printf '%s\n' "$RERUN_GREEN"; exit 0
fi
if [ "${1:-}" = "--ci-outputs" ]; then
  list="${2:-}"; all=false; lock=false; tasks=""; maprows=""
  match=$(mktemp); trap 'rm -f "$match" "$match".*' EXIT
  if [ -z "$list" ] || [ ! -s "$list" ]; then all=true
  elif grep -qE '^\.github/workflows/ci\.yaml$' "$list"; then all=true
  else
    grep -vE '^devbox\.json$' "$list" >"$match" || true
    grep -qE '^devbox\.lock$' "$list" && lock=true
    if grep -qE '^devbox\.json$' "$list"; then
      if base_file devbox.json >"$match.dj" 2>/dev/null && tasks=$(devbox_changed_tasks "$match.dj"); then
        # a tracked file that calls a changed task counts as changed (the mgmt fixtures' nested
        # `devbox run yq` class); prose and recorded data (markdown, JSON/text captures, replay
        # fixtures and worlds) mention task names without running them
        for t in $tasks; do
          git grep -lE "devbox run (-- )?$t([^a-zA-Z0-9-]|\$)" -- ':!*.md' ':!*.json' ':!*.txt' \
            ':!**/fixtures/**' ':!**/worlds/**' >>"$match" 2>/dev/null || true
        done
      else all=true; fi
    fi
    if ! $all && grep -qE '^scripts/diff-ci\.sh$' "$list"; then
      if base_file scripts/diff-ci.sh >scripts/.diff-ci-base.sh 2>/dev/null \
         && maprows=$(bash scripts/.diff-ci-base.sh --dump-map 2>/dev/null) && [ -n "$maprows" ]; then
        maprows=$(comm -13 <(printf '%s\n' "$maprows" | sort) <(bash "$SELF" --dump-map | sort) | cut -f1)
      else all=true; fi
      rm -f scripts/.diff-ci-base.sh
    fi
  fi
  # the clause-replay row's own list: $match minus the pin files whose diff is a tag swap
  cp "$match" "$match.clause"
  if ! $all; then
    for f in $(grep -xE "$PIN_FILES" "$list" || true); do
      if base_file "$f" >"$match.pin" 2>/dev/null && pin_swap_only "$match.pin" "$f"; then
        grep -vxF -- "$f" "$match.clause" >"$match.tmp" || true; mv "$match.tmp" "$match.clause"
      fi
    done
  fi
  delta=""
  if ! $all && rerun_delta "$list" "$match.delta"; then delta="$match.delta"; fi
  for entry in "${MAP[@]}"; do
    task="${entry%%:*}"; regex="${entry#*:}"; v=false
    rows="$match"; [ "$task" = clause-replay ] && rows="$match.clause"
    if $all || grep -qE "$regex" "$rows" \
       || grep -qxF -- "${task%% *}" <<<"$tasks" || grep -qxF -- "$task" <<<"$maprows"; then v=true
    elif $lock && ! jq -e --arg t "${task%% *}" '.shell.scripts[$t] | tostring | test("cd gateway &&")' devbox.json >/dev/null 2>&1; then v=true
    fi
    # an updater rerun: the base's changes must reach the row too
    if $v && [ -n "$delta" ] && ! grep -qE "$regex" "$delta"; then v=false; fi
    echo "$(ci_key "$task")=$v"
  done
  exit 0
fi
# --push-gates <changed-files-file>: prints the MAP tasks (one per line) whose path regex
# matches the given changed-file list, MINUS PUSH_HEAVY above — the set githooks/pre-push's
# generic step runs on a direct master push. Same fail-open rule as --ci-outputs for a MISSING
# or UNREADABLE list (selects every non-heavy row); an EMPTY-but-present list (e.g. the hook's
# own bookkeeping-file filter dropped everything) selects NOTHING instead — the hook, not this
# script, decides what "nothing left to check" means for its own budget. ONE HOME: a path that
# feeds a CI gate feeds the push gate too unless it's named in PUSH_HEAVY above — the hook
# itself carries no path regex of its own.
if [ "${1:-}" = "--push-gates" ]; then
  list="${2:-}"; all=false
  if [ -z "$list" ] || [ ! -e "$list" ]; then all=true
  elif [ -s "$list" ] && grep -qE '^(devbox\.(json|lock)|\.github/workflows/ci\.yaml|scripts/diff-ci\.sh)$' "$list"; then all=true; fi
  if ! $all && [ ! -s "$list" ]; then exit 0; fi
  for entry in "${MAP[@]}"; do
    task="${entry%%:*}"; regex="${entry#*:}"
    case " $PUSH_HEAVY " in *" ${task%% *} "*) continue ;; esac
    case "$task" in "$PUSH_HEAVY_CMDS"*) continue ;; esac
    if $all || grep -qE "$regex" "$list"; then printf '%s\n' "$task"; fi
  done
  exit 0
fi

# ── coverage belt: every `devbox run <task>` in ci.yaml must appear in MAP or PR_ONLY, so a
# new CI step cannot silently rot this map (the unexecuted-gate class, ADR-103's lesson).
# Runs in CI too since #2072 (`devbox run diff-ci -- --coverage-only`), so the map cannot rot
# past the PR that adds the step.
ci_tasks=$(grep -vE '^\s*#' .github/workflows/ci.yaml | grep -oE 'devbox run [a-z][a-z0-9-]*' | awk '{print $3}' | sort -u)
for t in $ci_tasks; do
  hit=false
  for entry in "${MAP[@]}"; do [ "${entry%%:*}" = "$t" ] || [ "${entry%% *}" = "$t" ] && { hit=true; break; }; done
  for p in $PR_ONLY; do [ "$p" = "$t" ] && hit=true; done
  $hit || { echo "diff-ci: FAIL — ci.yaml runs '$t' but the map here doesn't know it; add a row (one home)" >&2; exit 2; }
done
# `devbox run -- <cmd …>` lines start with `-`, invisible to the extraction above (#1147 review
# follow-up). Match the full remainder against the MAP keys. Utility invocations that are not
# gates are exempt by FIRST TOKEN (`gh` = PR-data fetches inside PR-context steps, `true` = the
# devbox warm-up) — a new `-- <tool>` gate reds here until it gets a MAP row or a conscious
# exemption, which is the belt doing its job.
while IFS= read -r dd; do
  [ -n "$dd" ] || continue
  case "${dd#-- }" in gh\ *|true) continue;; esac
  hit=false
  for entry in "${MAP[@]}"; do [ "${entry%%:*}" = "$dd" ] && { hit=true; break; }; done
  $hit || { echo "diff-ci: FAIL — ci.yaml runs 'devbox run $dd' but the map here doesn't know it; add a row (one home)" >&2; exit 2; }
done <<EOF_DDBELT
$(grep -vE '^\s*#' .github/workflows/ci.yaml | grep -oE 'devbox run -- .*' | sed -e 's/^devbox run //' -e 's/[[:space:]]*$//' | sort -u)
EOF_DDBELT
# ── skip-if belt (2026-10-09): the diff optimization is the STANDARD, not opt-in — every ci.yaml
# step that runs a MAP task must gate on that task's own key (`if: steps.diff.outputs.<key> !=
# 'false'`, key = ci_key), so a new step cannot silently run on every PR. PR_ONLY gates and the
# utility invocations (`-- gh …`, `-- true`, the `--ci-outputs` producer itself) are exempt.
while IFS=$'\t' read -r sname sif srun; do
  while IFS= read -r inv; do
    [ -n "$inv" ] || continue
    case "$inv" in "-- gh "*|"-- true"|"diff-ci -- --ci-outputs"*) continue;; esac
    task=""
    for entry in "${MAP[@]}"; do
      t="${entry%%:*}"
      if [ "$inv" = "$t" ] || [ "${inv%% *}" = "$t" ]; then task="$t"; break; fi
    done
    [ -n "$task" ] || continue   # unknown tasks are the coverage belt's job above
    for p in $PR_ONLY; do [ "$p" = "$task" ] && task=""; done
    [ -n "$task" ] || continue
    k=$(ci_key "$task")
    case "$sif" in *"steps.diff.outputs.$k "*) ;; *)
      echo "diff-ci: FAIL — ci.yaml step '$sname' runs '$task' without \`if: steps.diff.outputs.$k != 'false'\` (the skip map is standard — add it)" >&2; exit 2;;
    esac
  done <<EOF_INV
$(printf '%s\n' "$srun" | grep -oE 'devbox run [^;|&]*' | sed -e 's/^devbox run //' -e 's/[[:space:]]*$//' || true)
EOF_INV
done <<EOF_STEPS
$(yq -o=json '.jobs.ci.steps' .github/workflows/ci.yaml | jq -r '.[] | [(.name // .uses // "?"), ((.if // "") + " "), ((.run // "") | gsub("\n"; " ; "))] | @tsv')
EOF_STEPS
belt_n=$(( $(printf '%s\n' $ci_tasks | grep -c .) + $(grep -vE '^\s*#' .github/workflows/ci.yaml | grep -oE 'devbox run -- .*' | sed -e 's/^devbox run //' -e 's/[[:space:]]*$//' | sort -u | grep -c .) ))
if $COVERAGE_ONLY; then
  echo "diff-ci: coverage belt ok (every ci.yaml devbox task — $belt_n distinct — has a MAP row or a PR_ONLY exemption, and every MAP step gates on its own skip key)"
  # The --ci-outputs selection's pinned cases ride this invocation: CI already runs it, and its
  # row matches both files, so a selection edit can never skip its own test.
  bash scripts/diff-ci-test.sh
  exit 0
fi

BASE="${1:-origin/master}"
base=$(git merge-base "$BASE" HEAD) || { echo "diff-ci: cannot find merge-base with $BASE (fetch it first?)" >&2; exit 2; }
changed=$( { git diff --name-only "$base"; git diff --name-only --cached; git status --porcelain | awk '{print $NF}'; } | sort -u | grep . || true)
[ -n "$changed" ] || { echo "diff-ci: no changes vs $BASE — nothing to run"; exit 0; }
echo "diff-ci: $(printf '%s\n' "$changed" | grep -c .) changed file(s) vs $BASE"

run=0; skipped=0; failed=""; egress_skipped=""
if grep -qE '^devbox\.(json|lock)$' <<< "$changed"; then
  echo "diff-ci: devbox pins changed — running EVERYTHING"
  match_all=true
else
  match_all=false
fi
for entry in "${MAP[@]}"; do
  task="${entry%%:*}"; regex="${entry#*:}"
  if ! $match_all && ! grep -qE "$regex" <<< "$changed"; then
    skipped=$((skipped+1)); continue
  fi
  echo "── devbox run $task"
  need="$(egress_need "$task")"
  if [ -n "$need" ] && ! egress_ok "$need"; then
    echo "   SKIP (${task%% *}: $need does not answer from here — an egress fact, not a finding about the diff)"
    egress_skipped="$egress_skipped ${task%% *}"
    continue
  fi
  t0=$SECONDS
  # shellcheck disable=SC2086  # task strings intentionally word-split (args ride along)
  if devbox run $task; then
    echo "   ok (${task%% *}, $((SECONDS-t0))s)"
  else
    echo "   FAIL (${task%% *}, $((SECONDS-t0))s)"
    failed="$failed ${task%% *}"
  fi
  run=$((run+1))
done
echo "diff-ci: $run task(s) run, $skipped skipped (PR-context gates run only in CI)"
[ -z "$egress_skipped" ] || echo "diff-ci: NOT RUN — egress:$egress_skipped (their hosts do not answer from here)"
[ -z "$failed" ] || { echo "diff-ci: FAILED:$failed" >&2; exit 1; }
