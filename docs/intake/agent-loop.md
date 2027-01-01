# Island facts — the agent loop

> The §Island facts block for the **agent-loop** island. The rules are ONE home —
> [`islands/intake/rules/intake.md`](../../islands/intake/rules/intake.md); this file holds only the island's facts, under
> `## Sources` the island's own rows of its §What you read table, and under `## What a ride can do`
> the recipe, write tier, gates and reach. Island list + owning docs:
> [`spikes/context-and-autonomy.md`](../spikes/context-and-autonomy.md) §C7.

Body shape: edit

- **Repo** `teststuffstash/homelab`; island root `agents/` (+ `docs/agents/`, `.agents/`,
  `tofu/github/`, `argocd/resources/openrouter-proxy/`, `argocd/resources/agentstack/`). Its sibling
  repos (`agent-runtime`, `openrouter-operator`) are outside the selector's reach — a sitting on
  them is the seat's.
- **Membership** — `island_members agent-loop` in
  [`intake-select.sh`](../../islands/intake/scripts/intake-select.sh): title `scan:` / `coordinator` /
  `reviewer:` / `ride:` / `arbitrate` / `responder` / `dig` / `fixer` / `epic dispositions` /
  `agent-session` / `model scout` / `ADR-103` …, or every `Touches` entry under the prefixes. Last
  in precedence: a `garage:` title touching `agents/` is the substrate's.
- **Attribution inputs** (`kind: attribution`): this sitting also receives every issue no island
  claims — bot-filed (the loop's own filings leave component attribution to intake) and the
  human-filed ones the seat adds from the `none` list — name its island(s) first, then rule your part and `split` the rest out to their islands
  ([`intake.md`](../../islands/intake/rules/intake.md) step 0, outcome `split`).
- **Read set = the item's SLICE**: the owning doc SECTION the item names + the script it changes —
  never `docs/agents/` as a corpus (the design-agents read is operator-typed only;
  [`agents/jail-seat-card.md`](../../agents/jail-seat-card.md) §Design questions). A fact outside the
  slice that the decision stands on is read with the narrowest GET (intake.md §What you read);
  any other goes under `Unverified`, never a wider read.
- **New or re-grouped loop machinery** (a coordinator clause, a responder lane, a dig, a reviewer
  change of shape) is **`seat`**, never `queue`/`goal` — it is designed against the component's
  slice by the seat (same card, "a proposed change to a LOOP component IS the stop-and-ask trigger").
- **Codeowner-merge still queues**: the PR parks for the seat's ADR-110 read
  ([`adr.md`](../adr.md) ADR-110). Say so in the body (`## Out of scope` or a note: "lands through the
  ADR-110 seat read"), so nobody reads the park as a stall.
- **Clause edits ship a replay fixture in the same PR** (ADR-103's ratchet — `agents/replay/**`;
  CI reds without it). A queue-ready body that touches a clause file (`coordinator-scan.sh`,
  `agent-session.sh`, `review-reflex.sh`, …) names the fixture in `Touches` and an acceptance line
  for it. Body grammar: [`agents/coordinator/README.md`](../../agents/coordinator/README.md)
  §Authoring an issue body.
  A `fixture.yaml` under `agents/replay/fixtures/` lists in `pins:` the IDs of the FSM transitions
  its fixture proves. A family with its own root `fixture.yaml` (such as `fix-debounce/fixture.yaml`)
  has its `pins:` read from that file only, whether or not fixtures sit below it; only a family
  without one is read fixture by fixture, each fixture one level down carrying its own list (such as
  `arbitrate/first-tick/fixture.yaml`). The IDs
  name transitions in [`docs/agents/issue-lifecycle-fsm.yaml`](../agents/issue-lifecycle-fsm.yaml)
  (`IL-T…`), [`docs/agents/merge-path-fsm.yaml`](../agents/merge-path-fsm.yaml) (`MP-T…`), or
  [`docs/agents/iac-lane-fsm.yaml`](../agents/iac-lane-fsm.yaml) (`IAC-T…`).
  A queue-ready body changing what a fixture expects reads every transition in its `pins:`; a change
  to what a whole family expects (a file its fixtures share) reads every `pins:` list the family is
  read from. For each transition, read its `name:`, `when:`, and each guard's and belt's `desc:`, and
  carry the new text of every line the change makes false as acceptance lines. List the model YAML
  and its generated `.md` in `Touches`, and add an acceptance line running
  `devbox run merge-path-lint -- --write`.
  Among its checks, `merge-path-lint` checks that guard and belt anchor patterns still match the
  code, the generated `.md` matches the YAML, and `pins:` agrees with each transition's `replay:`
  list. It does not check whether a `name:`, `when:`, or `desc:` sentence remains true, so green
  `ci` does not reveal stale text. A fixture with no `pins:` list or an empty one asks for none of
  this; in a family with no root `fixture.yaml`, check each fixture's list; in a family with one,
  check that root file's list.
- **The old launcher is closed to work that can wait** ([ADR-178](../adr.md)). Its files are the member
  table of [`islands/launch/README.md`](../../islands/launch/README.md) §What this replaces. An item
  that would change one is queue-ready only when it is an outage, the old proxy's retirement, a
  switch-over's preparing step, or an operator ruling that names the change. Any other is `forward` to the
  launch island as a row or a gap of its page, never `standing` here. A queued one names in
  `Touches` the page under `islands/launch/specs/` that holds the behaviour, and its acceptance asks
  for the pull request description's two lines (`Old-launcher: <reason> #<n>`, and
  `Launch-spec: none — <why>` when no page holds it): `scripts/old-launcher-lint.sh` fails `ci` without them.
  The page edit rides with this item; it is no `split`. A page's rows can be the test cases of the island's own
  code: when the fix changes such a row, `Touches` also names the island's module and test file, and the
  acceptance runs `islands/launch/scripts/ci.sh`. A launch member's own switch-over stays the seat's.
- **Gate / deploy**: CI + the code reviewer; the coordinator/worker pods `git clone --depth 1 master`,
  so a merge IS the deploy for scripts; ArgoCD syncs `argocd/**` on merge.
- **Operator-only**: Goal admission (breaker #1 — a Goal is the human's to queue),
  credential/App-permission changes (`docs/github-apps.yaml`, minted tokens), model/rail rulings
  (subscription order, worker model — the tracker marks them), anything `.agents/**` or
  `.github/**`.

## Sources

`<ns>` is the repo's ride namespace — the repo name (`homelab`). How a sitting runs a Prometheus
query or a kube read: the LIVE READS block of
[`sitting.sh`](../../islands/intake/scripts/sitting.sh).

| question | read | note |
|---|---|---|
| A repo namespace's storage quota, as declared | [`agents/fixer/openrouter-operator/agentstack.yaml`](../../agents/fixer/openrouter-operator/agentstack.yaml), the repo's `storage:` block (`spec.repos[].storage`) | one size per storage class; `scratch` is what a docker ride's volume draws on. The other stacks' claims are in their `-iac` repos (not this island's) |
| The same, as deployed | Prometheus `kube_resourcequota{namespace="<ns>",resourcequota="agentstack-storage"}` | `type="hard"` is the cap, `type="used"` the draw, one series per storage class. The object: `kubectl -n <ns> get resourcequota agentstack-storage -o json`; **experiment** |
| The claim as the cluster holds it (has the merge synced?) | `kubectl get agentstacks.platform.teststuff.net platform -o json` | cluster-scoped; `.spec.repos[]` is the file above once ArgoCD has applied it |
| What dispatches a reviewer session on a PR | two dispatchers with mirrored predicates: the reflex pick in [`agents/review-reflex.sh`](../../agents/review-reflex.sh) (the platform stack runs `islands/scan/bin/review-reflex.sh`, the old script behind `SCAN_ISLAND_FALLBACK`) and the exporter's review edge, `maybe_dispatch_review` in [`github-exporter.py`](../../argocd/resources/github-exporter/github-exporter.py) | a change to who gets reviewed touches BOTH, or the other one re-dispatches |
| Does a branch share history with master | `gh api repos/teststuffstash/<repo>/compare/master...<sha>` (`merge_base_commit`, `status`) | never `git merge-base` in the shallow shared checkout: a depth-1 clone has no history to find one in |
| Concurrent rides allowed per repo | [`agents/coordinator-scan.sh`](../../agents/coordinator-scan.sh), `REPO_MAX_WIP` (`grep -n 'REPO_MAX_WIP=' agents/coordinator-scan.sh`); the scan island reads the same variable in [`dispatch.py`](../../islands/scan/src/scan_island/dispatch.py) | a launcher default: an env override would be in the scan's workflow, `kubectl -n <stack>-agents get cronworkflows -o json` |
| How long a finished ride pod (and its scratch volume) stays | every stack in `SCAN_ISLAND_STACKS` (all five): [`pods.py`](../../islands/scan/src/scan_island/scan/pods.py), `RIDE_GRACE` (the pod stage, `SCAN-LANE-WALK`): `Succeeded` 30 min and `Failed` 1 h after the agent container ended. The "deleting terminal ride pod" block of `agents/coordinator-scan.sh` and `RIDE_ENDED_JANITOR_S` still apply beside it until the report run is dropped | `RIDE_GRACE` is hard-coded and ignores `RIDE_ENDED_JANITOR_S`; the block's comment gives the old grace per phase and why |
| Scratch-disk room (the scratch class selects the `scratch` tag) | `kubectl -n longhorn-system get nodes.longhorn.io -o json` — the disks whose tags include `scratch`, `storageMaximum` / `storageScheduled` / `storageAvailable` under `.status.diskStatus` — and **`live/storage.md`** in the checkout (STOR-TIER-SHAPE's `scratch` row is nx-01's disk; wk-metal-01's `mx500` carries `bulk` too and reads under `bulk`; [ADR-171](../adr.md)) | the ledger's §Amendment, 2026-12-25 owns why and the sizing; the live page owns today's numbers |
| Ride pods over time | Prometheus `kube_pod_status_phase{namespace="<ns>",pod=~"agent-.*"}` | value 1 on the pod's current phase; a range query gives how many ran at once; **experiment** |
| Ride pods and their volumes now | `kubectl -n <ns> get pods -l app=agent-session -o json`; `kubectl -n <ns> get pvc` | a terminal pod still holds its `*-docker-lib` claim until the janitor row above |
| The loop's schedules, as deployed | `kubectl get cronworkflows -A` | declared in `agents/coordinator/*-argo.yaml` and the Composition ([`argocd/resources/agentstack/composition.yaml`](../../argocd/resources/agentstack/composition.yaml)) |
| The loop's alert rules | `argocd/resources/{pushgateway,agentstack,openrouter-proxy,github-exporter,argo-workflows-alerts}/prometheusrule.yaml`; as deployed `kubectl get prometheusrules -A` | the file is the proposal, the deployed object is what fires |
| What a GitHub App may do (the grants register) | [`docs/github-apps.yaml`](../github-apps.yaml) | declared; a quiet `GithubAppPermissionDrift` means declared == live. A change to it is operator-only |

Never: `docs/agents/` as a corpus, Secrets and ConfigMaps (the sitting's identity reads neither).

## What a ride can do

- **Recipe**: [`.agents/fix.yaml`](../../.agents/fix.yaml) (a `task/build` item: [`.agents/build.yaml`](../../.agents/build.yaml)).
  Both refuse `.github/**`, `.agents/**`, `devbox.json|lock`, `mgmt/scripts/**` and the three box
  verbs; `docs/follow-ups.md` is never a ride's file.
- **Write tier** (`classify_touches` in [`agents/footprint.sh`](../../agents/footprint.sh), run 2026-11-20):
  `agents/**` (incl. `agents/coordinator/README.md`, `agents/replay/**`, the claim file) and
  `tofu/github/**` = `codeowner-merge`; `.agents/**` = `codeowner-author` (a `seat` surface);
  `docs/agents/**`, `argocd/resources/openrouter-proxy/**`, `argocd/resources/agentstack/**`,
  `argocd/platform/agent-coordinator.yaml`, `argocd/platform/agent-fixer.yaml` = `machine-merge`.
- **Gates**: `pr-open` runs `devbox run pr-gate` — the CI gates the diff selects plus
  `scan-secrets`. The map is [`scripts/diff-ci.sh`](../../scripts/diff-ci.sh)
  (`bash scripts/diff-ci.sh --ci-outputs <file of changed paths>` prints it per path). `agents/**`
  selects the replay and self-test suites (`clause-replay`, `deep-dig-test`,
  `responder-behaviour-test`, `footprint-test`, `merge-path-lint`, …); `argocd/resources/**`
  selects `manifest-lint`, `argocd-validate-pins`, `component-check`, `prometheus-rules-lint`,
  and for the Composition `xr-render` + `agentstack-rbac-lint`. Then CI and the code reviewer.
- **Reach** — the tiers of [`agentstack.md`](../agents/agentstack.md) §The egress dial that this
  repo's `fixer.egress` block in the claim turns on (`profile: python`, three `extraFQDNs`,
  `enforce: true`; no `spec.mcp`, no `ownServices`). This list serves every island of the repo:
  - baseline: the kube API, kube-dns, the registry mirrors (docker.io, ghcr, mcr, pypi, npm), the
    egress proxy and git-credential broker (`agent-egress`), nix-cache, devbox-search, Garage, the
    `monitoring` namespace (Pushgateway; Prometheus and Alertmanager by service DNS), `github.com`,
    `api.github.com`, `codeload.github.com`, `*.githubusercontent.com`, `cache.nixos.org`;
  - profile `python`: `pypi.org`, `files.pythonhosted.org`;
  - `extraFQDNs`: `raw.githubusercontent.com`, `ghcr.io`,
    `results-receiver.actions.githubusercontent.com`;
  - docker rides only (`fixer.dockerPaths` — `Touches` reaching `gateway/**`, or none declared):
    the kata LAN-VIP belt and `ghcr.io` for the daemon's own pulls;
  - kube reads: `agent-read-infra`, bound in namespace `homelab` only
    ([`agents/coordinator/agent-read-rbac.yaml`](../../agents/coordinator/agent-read-rbac.yaml)).
- **Not reachable, so intake reads it and writes it into the body**: any kube object outside
  namespace `homelab` — every row above that names another namespace or a cluster-scoped kind
  (the quota of another repo, the Longhorn node disks, the claim object, the cron workflows, the
  deployed rules) — plus resource quotas, Secrets and ConfigMaps anywhere, Loki, and any host not
  listed.
