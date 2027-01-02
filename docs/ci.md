# CI / forges — the two-tier model

_How CI and source hosting are split in this homelab. Decided 2026-06-24 (replaces the earlier
"act_runner is the one CI seam" plan in `slsa.md`/`follow-ups.md`)._

We want **GitHub's reach** (public exposure + SaaS integrations: Renovate, CodeRabbit, Blacksmith,
Chainguard) **and** a **local-first fallback** (own runner, own git copy). Full GitHub↔Forgejo PR/
comment mirroring isn't mature, so instead of forcing one forge we run **two tiers**, picked per
project:

| | **Tier A — GitHub-canonical** | **Tier B — Forgejo-only** |
|---|---|---|
| Source of truth | GitHub (`teststuffstash/*`) | Forgejo (`forgejo.teststuff.net`) |
| CI runner | **ARC** (Actions Runner Controller), `runs-on: homelab-ephemeral` | **act_runner** (`runs-on: docker`) |
| Registry | **ghcr.io** | Forgejo registry |
| Local copy | Forgejo **push copy** in org `teststuffstash-mirror`, every 6 h (ADR-173; DR only) | n/a (already local) |
| For | projects that want exposure / SaaS (sleep-tracking, snore-recorder) | fully-private, self-contained projects |

Both runners are **in-cluster, privileged (DinD) namespaces**. The **ARC** pool stays on the
ephemeral tier (`homelab.io/ephemeral`, now a per-node `arc` flag) so CI noise and privilege stay
off the service nodes. The **Forgejo** runner was unpinned on 2026-09-20 (operator): Forgejo is the
GitHub-outage fallback, not a live read path, so its mostly-idle runner (two replicas since 2026-09-28, ADR-140) does not earn a tier
— it keeps the ephemeral toleration (so the tainted boxes stay available to it) and no selector.

## The one rule that makes this cheap: the `devbox run` seam

**Workflows stay thin — they call `devbox run <task>` and nothing else.** All build/test/scan logic
+ tool versions live in the repo's `devbox.json` (+ `scripts/`), not in CI YAML. Consequences:

- The same gate runs **locally and in CI**, identically (`devbox run ci` in the STACK repos —
  homelab itself is the deliberate exception: no aggregate `ci` task, the named `devbox run`
  tasks run by `.github/workflows/ci.yaml`, which also carries inline blocks (the ADR-103
  ratchet, `tofu fmt`, the ghcr pre-warm, the changed-paths skip map) that gate the workflow
  rather than the code. Since 2026-08-31 (#518) the heavy suites (`prometheus-rules-lint`,
  `clause-replay`) and the pin-bump pre-warm run **backgrounded ∥ the serial steps** with
  start/collect step pairs. Since 2027-01-02 the island suites run in a
  [second job](#the-islands-job--a-second-runner-one-required-check-2027-01-02) that `ci` waits for.
  Since 2026-10-09 **every** gate on a PR run **skips** when the PR's
  changed paths cannot affect it, by the path→task map in `scripts/diff-ci.sh`
  (`diff-ci -- --ci-outputs` → one `steps.diff.outputs.<task>` per row; #518 did this for the
  heavies only, and PR wall crept from ~2 to ~5 min while the always-run serial chain grew).
  **Master pushes run every gate** — the net that catches a too-narrow row. Locally,
  **`devbox run diff-ci`** is the pre-flight over the same map. A coverage belt inside diff-ci
  fails if ci.yaml runs a task the map doesn't know.
  **Runtime is read weekly** by the [`ci-optimizer`](../.agents/ci-optimizer.md) retro series
  (proposed; per-step timings, what-ran-vs-what-changed, measured speedups). The 2026-11 baseline,
  including why the `GithubCiWallTimeDrift` alert went blind:
  [`spikes/ci-runtime-2026-11.md`](spikes/ci-runtime-2026-11.md).
- Tier-A and Tier-B run the *same* logic under different forges — only `runs-on` + the registry differ.
- Swapping the runner later (ARC → **Blacksmith**/**Chainguard**) is a `runs-on`/host change with
  **zero logic change**.

Example (sleep-tracking): `devbox run ci` = ruff + ruff-format-check + pytest-cov; `devbox run
test-chart` = helm-unittest; `devbox run scan-secrets` = gitleaks. The workflow just lists those steps.

## Concurrency — the org-standard block (every `ci.yaml`, 2026-08-08)

Every validation workflow (`ci.yaml`; other PR-triggered checks may opt in) carries:

```yaml
concurrency:
  group: ci-${{ github.workflow }}-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

One live run per PR: a superseded PR head's run **cancels** instead of queuing; push/master runs
keep their own serial group and **never cancel** — a cancelled push run can leave a publish
(specs site, evidence bundle, image) half-written. Why it exists: `update-pr-branch` retriggers
full CI on every open PR after every master move, and on a single-slot runner (oracle's `system-test`,
then named `e2e`, on ci-runner-01) one merge cost ~one queued run per open PR (~5 min each, measured 2026-08-08;
oracle-fleet#222 → PR#224). ARC repos burn `maxRunners` slots the same way. Safe with the merge
path: branch protection + auto-merge read the LATEST head sha's checks, so a cancelled
superseded-sha run never enters any merge predicate. ⚠ Do NOT put the cancel form on
deploy/publish/bake workflows — queue-only groups there, if any.

⚠ **Known gap the block does NOT close (oracle-fleet#228, 2026-08-08): the same-sha
PR-check/post-merge-push race.** A PR's `pull_request` run (group keyed by PR number) and the
`push` run after its merge (keyed by ref) are different groups — for the same commit they run
CONCURRENTLY. On stateless ARC jobs that's just waste; on a shared-VM heavy job (oracle's `system-test`)
two concurrent runs starve each other into timeouts — masked while the runner was single-slot,
exposed the day it got two. Repos with such jobs add a JOB-level group keyed by sha
(`jobs.<heavy>.concurrency: { group: <job>-${{ github.sha }}, cancel-in-progress: false }`):
same-sha runs serialize, different PRs still use both slots.

## The `islands` job — a second runner, one required check (2027-01-02)

homelab's `ci.yaml` has two jobs (homelab#5610). `islands` runs the scan, launch and retro suites and
the scan specs site publish. `ci` runs everything else, then waits for `islands` and repeats each
suite's result in a step of the same name (`scripts/ci-wait-job.sh`). The ruleset still requires only
`ci`, which passes only when the selected island suites passed. A red suite is still
`ci/Scan island suite (islands/scan/scripts/ci.sh)`, the `<job>/<step>` the scan's fleet hold
compares between a PR, master and the `ci-cause:` markers. `ci-wait-job-test.sh` checks that the two
jobs' suite steps match.

Numbers it stood on, for a master push (every gate runs):

- The single job took 31–34 min. Scan was 521 s (median), launch 225 s, retro 70 s, the site about
  45 s: 14–15 min together. The rest, gateway included, is 17–19 min, so it is still the longer half
  and a third job for any island would not end the run sooner.
- A job's own setup is about 12 s (checkout, devbox warm, skip map). Pickup is 3 s at p90 (7 days).
- `homelab-ephemeral` has 12 runners at most; 4 are up at the median and 6 at p95 (7 days, the 3
  idle warm ones included). Each CI run now takes two. On a PR that touches no island the second is
  busy for well under a minute.

| What happens in `islands` | What `ci` does |
|---|---|
| one or more suites are red | each suite's step fails and links the log; every suite reports |
| every suite is skipped by the map | the job still runs and succeeds, so `ci` passes |
| its setup fails; it is cancelled, skipped or timed out | the wait step fails |
| a suite fails that the map of `ci` skipped | its step fails: the steps in `ci` carry no map condition |
| its runner dies, so a step has no result | that suite runs in `ci` if the map selects it; the site publish does not |
| an earlier step of `ci` is red | nothing: the wait and the suite steps are skipped |

After a dead `islands` runner, `ci` can be green beside a red, non-required `islands`. GitHub may merge
a PR that is already approved. The review reflex wants every check green, so it starts no review yet.
The run counts as dead (no failed step), so the dead-run leg of the scan re-runs the failed job on an
armed PR after an hour, at most three times per head ([ADR-162](adr.md)), and that clears the check.
The `ci-red` clause reads any red check, so it can act first, as it can on a dead `ci`.

Rejected:

- **Background the suites inside `ci`** (the #518 pattern): `ci` runners already peak at up to
  3.0 GiB of their 3 GiB limit, and about 3 in 10 runners land on a node with 4–6 CPUs, which one
  suite's 4 workers fill.
- **An aggregating job named `ci`** (`needs:` + `if: always()`): it also runs when the run is
  cancelled, and would report `failure` where `ci` reports `cancelled` today. Superseded duplicate
  runs on one head are routine, and the reviewers' green test drops a `cancelled` beside a `success`,
  not a `failure`. Its failed step would also hide every dead runner from the re-run of dead runs
  ([ADR-162](adr.md)).

Known limits: a failed setup, a cancel and a timeout of `islands` all read as the one wait step; the
site publish is skipped after a red suite, as before the split.

The cost of waiting: on a PR that only an island suite gates, the `ci` runner sits idle until the
suite ends. The wait reads the jobs API once a minute. If all 12 runners held a waiting `ci`, no
`islands` job could start, and each would go red when its wait runs out. That takes 12 runs whose
`islands` job is still queued when their `ci` chain ends; both jobs of a run queue together. The bound
is 100 min (`islands`' own 90 min timeout plus 10 min to get a runner), not longer: past it the job
cannot finish in time anyway.

## Updater reruns — a rerun runs what the base's change can reach (2026-12-23)

The [updater](agents/merge-path.md) brings a merge-ready PR current by merging the base branch
into it, and that merge starts a new `ci` run. Until this rule the run repeated the PR's whole
selection, though the earlier green run had already tested the PR's content. Measured over
2026-12-21 → 12-23 (44 h, 468 PR runs): 279 were such reruns, and a scan-island PR needed up to 14
of them because each took 9 minutes and the next merge cancelled it before it finished.

Re-measured 2027-01-01 (218 PRs merged since 12-25, 129 with an updater merge): first updater merge → merged is 6.1 min median and
19.6 min p90 (7.4 and 46 before the rule), 65.7 max.

The rule lives in `scripts/diff-ci.sh --ci-outputs` (`rerun_delta`), so ci.yaml is unchanged. It
applies when all of these hold:

- the PR head is a merge GitHub itself made (`update-branch`: two parents, committed and signed
  by `web-flow`), and the merged-in side is a commit of the base branch;
- the commit under it carries a green `ci`. A run the next merge cancelled does not count: the
  rule walks down through up to 12 stacked updater merges to the newest green commit;
- neither the PR nor the base's changes since that commit touch `devbox.json`, `devbox.lock`,
  `scripts/diff-ci.sh` or `.github/workflows/ci.yaml`, and the base moved fewer than 300 paths.

Then a row the PR selects runs only if the base's changed paths since the green commit match the
row's regex too. Anything else keeps the PR's own selection: a hand-made merge (it may carry a
conflict resolution), an unreadable API answer, a red or missing earlier run. The PR-context gates
(pin-only, governance, lock intake, the ADR-103 ratchet) run on every PR run as before, and the
master push still runs every gate. `DIFF_CI_RERUN_NARROW=0` in the diff step's environment turns
the rule off. The step log says which case applied (`diff-ci: updater rerun — …` or
`diff-ci: rerun rule off — …`).

The gate-drift report (`scripts/gate-drift.sh`, the non-failing step the reviewer's gate-change
lens reads) follows the same rule through `diff-ci.sh --rerun-delta`, asked of the base's copy of
the script. On an updater rerun where the base moved no file under `scripts/`, its block names the
green commit, says that commit's report stands, and replays nothing. Before, it replayed every
selected command twice on each rerun: 12.5 minutes of a 22-minute job on homelab#5072.

It rests on the same assumption as the PR skip map: a row's regex covers what its gate reads. A
too-narrow row can now also hide a break that needs a base change and a PR change together; the
master push run is the net for both.

## Tier A — ARC (self-hosted GitHub runner)

- ArgoCD apps: `argocd/platform/arc-controller.yaml` (operator, `arc-systems`, stable tier) +
  `arc-runners.yaml` (the `homelab-ephemeral` scale set, `arc-runners` ns, ephemeral tier,
  `containerMode: dind`; the **normal** class — fits a laptop, no kind: runner limit 3Gi + dind
  1Gi) + `arc-runners-large.yaml` (`homelab-ephemeral-large`: the **large** class — big memory
  AND big scratch, metal-only, 12Gi memory request == limit (nx-01 today) + `ephemeral-storage:
  16Gi` requested, max 2; oracle-fleet `ci` and the corpus release). Sizing evidence + the
  decision: [`spikes/arc-runner-memory-budget.md`](spikes/arc-runner-memory-budget.md) §2026-11-01
  (FU-218)) + `github-runner-secrets.yaml` →
  `argocd/resources/github-runner/` (ns + the `arc-github-app` ESO `ExternalSecret`).
  Docker/kind-heavy jobs stay on the Proxmox VM runners (ADR-082).
- Auth: a **GitHub App** on the org (permissions: Organization → Self-hosted runners: R/W, +
  Metadata: Read); creds in Infisical (`GHARC_APP_ID`/`GHARC_INSTALL_ID`/`GHARC_PRIVATE_KEY`) → ESO →
  `arc-github-app` secret → chart `githubConfigSecret`. Bootstrap is scripted:
  `scripts/github-runner-bootstrap.sh` (runbook: [`github-runner-bootstrap.md`](github-runner-bootstrap.md)).
- Registry pull: private ghcr packages need a `read:packages` token (`SLEEP_GHCR_PULL_TOKEN` in
  Infisical → ESO dockerconfigjson). CI **push** to ghcr needs no extra secret — the job's
  `GITHUB_TOKEN` with `packages: write` is enough.
- **amd64 only.** It builds the (amd64) sleep-ingester image fine; it **cannot** build
  snore-recorder's **arm64** image — the Talos node kernel has no `binfmt_misc`, so QEMU emulation
  fails. arm64 images build **off-cluster** via `devbox run build-image` on a binfmt-capable host.

Dependency automation status lives in `docs/dependency-upgrades.md` — §Ground truth for the
2026-08→09 silent stretch (FU-125, resolved 2026-09-25) and §"Last proven end to end" for which
class has merged through which lane.

## Tier B — act_runner (Forgejo-only)

`tofu/forgejo-runner.tf` — unchanged. Use it for a project that should never touch GitHub: host the
repo on Forgejo, push images to the Forgejo registry, run `.forgejo/workflows/` (same `devbox run`
seam). Repo Actions secrets that copy a cluster-minted credential (a Garage writer pair) are rows
in [`scripts/github-secrets-sync.sh`](../scripts/github-secrets-sync.sh) (`forgejo:` repos, see
[github-setup.md](github-setup.md) §Garage-read secrets), never a hand-set value. ⚠ **Copies of Tier-A repos must have Actions DISABLED** (`has_actions = false` on every
`teststuffstash-mirror` target, `tofu/forgejo/mirror-targets.tf`): Forgejo Actions also reads `.github/workflows/`, so an enabled copy
shows the GitHub workflows as perpetually-waiting runs (no runner serves them; found on the old
sleep-lab pull-mirrors 2026-07-25, deleted with FU-007). This is also where the self-hosted **SLSA** story continues (cosign + SBOM on a hosted,
not-a-laptop builder) — see `slsa.md`.

## Execution environments — VM vs container, and the nix-in-CI problem

The whole `devbox run` seam needs a **working Nix** in the runner. Whether that's easy or painful
comes down to one thing: **is the runner a VM (own kernel + an init system) or a container (shares
the node kernel, no init)?** Nix's multi-user install wants a daemon, and a daemon wants a supervisor
(systemd). A VM has that; a bare container doesn't.

```mermaid
flowchart TB
  subgraph hosted["GitHub-hosted: runs-on ubuntu-latest"]
    direction TB
    h["Ephemeral Azure VM, destroyed after the job<br/>own kernel · systemd · dockerd · passwordless sudo<br/>(Ubuntu 24.04, ~4 vCPU / 16 GB)"]
    h --> hn["nix-installer → systemd-managed daemon ✓<br/>devbox-install-action just works"]
  end
  subgraph arc["Self-hosted ARC pod: runs-on homelab-ephemeral (current)"]
    direction TB
    a["Runner is a <b>container</b> on a Talos node — no systemd"]
    a --> an["nix-installer → no init → 'docker shim' supervisor → ✗ docker 125"]
  end
  subgraph pvm["Self-hosted Proxmox VM: runs-on proxmox-vm (LIVE — ci-runner-01/-02, ADR-082)"]
    direction TB
    p["Debian/Ubuntu VM on pve<br/>own kernel · systemd · dockerd · <b>persistent /nix</b>"]
    p --> pn["nix-installer → systemd daemon ✓<br/>warm /nix ⇒ no multi-minute cold install"]
  end
```

**`ubuntu-latest` is a throwaway VM** (a fresh Azure VM per job, not a container) — that's *why* the
same `devbox-install-action` succeeds there and fails on our ARC pod. A **Proxmox VM runner** is the
self-hosted version of exactly that: a VM, so Nix installs normally, and `/nix` can persist (even
share the host store like the jail does) so there's no cold-install tax.

### Why the ARC pod can't install Nix (and the container layering)

`containerMode: dind` (our `argocd/platform/arc-runners.yaml`) gives each job a runner pod with **two
containers** sharing the node kernel. The workflow steps run in the *runner* container (no systemd);
a privileged *dind* sidecar provides a Docker daemon for steps that need `docker`. The Nix installer,
finding no init but a reachable Docker, tries to run its daemon **as a Docker container via the dind
sidecar** — and that's the step that 125s.

```mermaid
flowchart TB
  k["Talos node — ONE Linux kernel (no binfmt_misc → no arm64 emulation)"]
  k --> cd["containerd — the Kubernetes CRI (runs every pod on the node)"]
  cd --> pod
  subgraph pod["EphemeralRunner pod (namespace arc-runners, PodSecurity: privileged)"]
    direction TB
    r["<b>runner</b> container<br/>actions/runner agent = PID 1<br/>runs the workflow steps · NO systemd · NO gh"]
    d["<b>dind</b> sidecar (privileged)<br/>dockerd → embeds its OWN containerd"]
    r -. "DOCKER_HOST = tcp://localhost:2375" .-> d
  end
  r --> step["step 'Install devbox': nix-installer sees container + Docker<br/>→ launches a daemon-supervisor container via dind → docker 125 ✗"]
  step -. via .-> d
```

**"How many containerds?"** — for a job, **two container engines, one kernel**:
1. the node's **containerd** (the CRI Kubernetes uses to run *all* pods, including the runner pod), and
2. the **dockerd inside the dind sidecar**, which itself embeds a second containerd — nested one level
   down, only for the job's own `docker` commands.

(Talos also runs a separate system containerd for its own services, but that's below Kubernetes and
irrelevant here.) A **VM runner collapses this** to a single kernel + a single dockerd, no nesting —
which is the other reason the Proxmox-VM option is appealing.

### The fix that works on the ARC pod — the custom warm runner image (FU-015, LIVE 2026-07-25)

The daemon is the whole problem, so **don't install one** — and since FU-015, don't install
*anything* per job. The scale set runs a **custom runner image** (`docker/arc-runner/`, built by
`.github/workflows/runner-image.yaml` on `ubuntu-latest` — the runner image must never depend on
the scale set it provisions — pushed to `ghcr.io/teststuffstash/homelab/arc-runner`, pinned in
`argocd/platform/arc-runners.yaml`). Baked in:

- `xz`/`gh`/`jq` (the tools the slim upstream image omits),
- **single-user Nix** (`--no-daemon` — the only install that works in the container; the daemon
  installer dies under dind) + `nix.conf` with the **LAN pull-through substituter first**
  (`http://192.168.40.23`, argocd/resources/nix-cache — same upstream signatures, WAN fallback),
- a pinned **devbox** binary,
- a **warm /nix store**: the workflow stages every fleet repo's `devbox.{json,lock}` (App-token
  fetch — the repos are private) and realizes the closures at build time. Deliberately NOT
  lockfile-coupled: a stale warm store degrades to LAN-mirror delta fetches, so rebuilds are
  "when drift gets noticeable" (push to `docker/arc-runner/` or `workflow_dispatch`), not per-lock.

Workflows go straight to `devbox run <task>` — no install steps at all:

```yaml
- uses: actions/checkout@v4
- run: devbox run ci     # nix + devbox + warm store are in the runner image
```

The image build now uses buildx registry layer-cache with one layer per repo closure + a ci-gate
mirror pre-warm on pin PRs (2026-08-03) — mechanism in `.github/workflows/runner-image.yaml` +
`docker/arc-runner/Dockerfile` comments.

`cachix/install-nix-action` is a 0s no-op on the baked image (it detects existing nix), so
unmigrated workflows keep working — slimming is a speedup, never a flag-day.

**Measured** (2026-07-25): homelab `ci` 180-210s → **38s**; oracle-fleet `ci` 610s (454s of it
toolchain install) → **127s**. Decomposition of the warm job (16:33Z run): 94s devbox
`ensure-packages` — nix profile REALIZATION, CPU-bound; the store paths are baked, homelab's
smaller closure realizes in 28s — then ~12s gates+uv, 87s pytest, 87s evidence/specs-site S3
publish. Realization shrank by baking the eval cache into the image too (the Dockerfile keeps
`~/.cache/{nix,devbox}`, 2026-07-25): `ensure-packages` 94s → **5s**. The dind
sidecar is owned in `arc-runners.yaml` too (the chart appends rather than merges initContainers):
pinned `docker:dind` + `--registry-mirror` → the ADR-091 docker.io pull-through VIP
(`argocd/resources/registry-cache/`).

### Trade-offs

| | GitHub-hosted `ubuntu-latest` | ARC pod (dind), single-user nix | Proxmox VM runner |
|---|---|---|---|
| Nix/devbox install | ✓ | ✓ (`--no-daemon` + skip) | ✓ |
| Self-hosted | ✗ (Azure) | ✓ | ✓ (pve) |
| Cold-start | slow | slow until cached (LAN substituter / baked store) | **fast** (warm /nix) |
| Isolation per job | full VM, ephemeral | container, ephemeral | VM, usually persistent (pet) |
| Missing base tools | none | apt per job, or bake a custom image | none (full VM) |
| IaC fit | n/a | ArgoCD (built) | tofu Proxmox + cloud-init (like the Talos VMs) |
| arm64 builds | hosted arm runners | ✗ (no binfmt) | ✓ if VM has binfmt |

**Direction (realized 2026-07-25, FU-015):** the custom warm runner image is the live default —
per-job apt and cold-start are gone (numbers above). The **Proxmox VM runner** (ADR-082,
`tofu/ci-runner.tf`) carries the jobs a container can't (binfmt/arm64, full-VM kind gates; its
dockerd also rides the docker.io mirror via cloud-init `daemon.json`, ADR-091 /
`argocd/resources/registry-cache/`; a `docker build` with a non-Hub `FROM` instead needs the
cloud-init-created `homelab-mirrors` buildx builder — per-registry mirrors via `buildkitd.toml`,
homelab#1308, `docs/patterns/python-stack.md`); `ubuntu-latest`
remains the zero-infra escape hatch — and deliberately builds the runner image itself
(bootstrap: the image must not depend on the fleet it provisions).

**The VM runners are metered (2026-10-08).** Both (`ci-runner-01` @ .55 on pve, `ci-runner-02` @
.66 on nx-02) run Debian's `prometheus-node-exporter` from the runner cloud-init, scraped as the
static job `ci-runner-node`; the root-fs belts `CiRunnerRootFsFillingUp` (under 30 % free and the
1-day trend reaches zero within 7 days) / `CiRunnerRootFsAlmostFull` (under 10 %) and the belt's
liveness `CiRunnerNodeExporterDown` live in
[`argocd/resources/ci-runner-metrics/`](../argocd/resources/ci-runner-metrics/prometheusrule.yaml)
(promtool-fixtured on the incident's slope). Why: runner-01's disk filled to 100 % on leaked
anonymous docker volumes with no series to alert on, and every kind system-test on it failed at create.
The cause-side fix is the `kind-janitor` reaping volumes too ([`patterns/kind-ci.md`](patterns/kind-ci.md)
rule 2). Since 2026-11-08 the janitor also carries the VM's automatic cache limit
([ADR-161](adr.md)): at 70 % used, with no job on either slot, it removes unused images and build
cache oldest first and garbage-collects `/nix` if that was not enough.
`CiRunnerCacheCleanedRepeatedly` is the sizing signal. Each VM also publishes the sha256 of the
cloud-init seed it booted (`ci_runner_seed_info`), which the management box compares with the one
the tofu state holds ([`management-box.md`](management-box.md) §Non-Talos VMs). The same incident left a crashed job's ghcr.io login behind in the shared
`~/.docker/config.json`, breaking every later default-builder `docker build`, so **registry
logins are job-scoped**: each runner slot's `.env` sets its own `DOCKER_CONFIG`
(`~/.docker-slot-<n>`) and an `ACTIONS_RUNNER_HOOK_JOB_STARTED` hook
(`runner-job-started.sh`) resets that file's `auths` before every job. `BUILDX_CONFIG` stays
pinned to the shared `~/.docker/buildx`, so both slots keep the `homelab-mirrors` builder.
A template edit re-renders the snippet and replaces NO VM (FU-306, 2026-10-14); a runner VM is
replaced only by a deliberate `plan -replace`, applied through
`devbox run runner-maint -- run <plan-id> <vm>`, which drains the VM's jobs first
([`runbook.md`](runbook.md) §Replacing a ci-runner VM). ssh as `debian` with
the `homelab-forgejo` key cache for on-VM reads.
