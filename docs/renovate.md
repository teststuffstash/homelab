# Renovate — dependency updates + supply-chain hardening (the S2C2F consumer leg)

Self-hosted Renovate keeps our dependencies current **and** is our first line of defence for the
things we *ingest* — the consumer side of the supply chain, which [`slsa.md`](slsa.md) names
**S2C2F**. It has opened, gated and merged PRs on every lane since 2026-09-27 (ADR-141; the remaining
lane work is homelab#1985, open).

This doc owns how Renovate runs, the supply-chain baseline, and the rules for handling a Renovate
PR. It does **not** own:

- which dependency class rides which lane, and what is still moved by hand —
  [`dependency-classes.yaml`](dependency-classes.yaml), rendered in
  [`dependency-upgrades.md`](dependency-upgrades.md) §The dependency inventory;
- which lane has actually merged end to end — [`dependency-upgrades.md`](dependency-upgrades.md)
  §"Last proven end to end". A lane is trusted only once that table carries a merge for it.

**Liveness is the `github_renovate_last_pr_timestamp` gauge → `RenovateSilent`** (no new
`renovate/*` PR anywhere in the org for 14 days), never the workflow's own verdict: the workflow
stayed green through a stretch in which Renovate opened nothing
([`dependency-upgrades.md`](dependency-upgrades.md) §Ground truth). A registry outage is the same
shape — Renovate skips the whole repository (`External host error causing abort`) and the workflow
is green; what softens it is [§The package cache](#the-package-cache).

## Shape

| Piece | What it does |
|---|---|
| `.github/workflows/renovate.yaml` | A GitHub Actions workflow on the ARC runner tier (`homelab-ephemeral`), every 6 hours (`0 */6 * * *`) or by `workflow_dispatch` (with a `dryRun` input). It mints a token for the `homelab-renovate` App and runs the pinned `renovatebot/github-action` with `RENOVATE_AUTODISCOVER`, so it walks every repo the App is installed on. Not the Mend hosted App. |
| `.github/renovate-global.json` | The global config (`RENOVATE_CONFIG_FILE`): the supply-chain baseline **and** the lane classification, applied to every repo. `onboarding: false` + `requireConfig: optional` — a repo needs no config of its own to be classified. It also holds homelab's own extraction (the `argocd` / `kubernetes` file patterns, the `customManagers`); homelab has no `renovate.json`. |
| `<repo>/renovate.json` (optional) | A stack's extraction coverage and automerge preferences (§Scope). |
| automerge stamp (in-cluster, no per-repo file) | [`agents/automerge-stamp.sh`](../agents/automerge-stamp.sh) (MP-T15, ADR-170): the `homelab-reviewer` App approves a Renovate/deploy App PR (or a verified revert) labelled `automerge` + `dependencies` and not `major`, once per head. That satisfies the required approval on repos that have one, and GitHub auto-merge lands the PR on green CI. |
| the review reflex + the coordinator | Everything that is not mechanical: `deps-review` and `major` PRs ([`agents/merge-path.md`](agents/merge-path.md); §Coordinator × Renovate PRs). |

PR pacing is `prHourlyLimit: 3` per repo per run, so a backlog drains over days instead of landing
as one wave on the reviewer and the shared App rate-limit pool (FU-290). The workflow rings no
coordinator doorbell for the same reason; the per-stack `coordinate-<stack>` crons pick the PRs up
on their own schedule.

The `homelab-renovate` App identity also opens the weekly `devbox-update` PRs and the deploy-pin
PRs (`deploy/*` branches), so a PR's author does not say "Renovate proposed this" — the
`renovate/*` branch does.

### Scope

- The baseline **fails closed**: every non-major update a named rule does not place lands in
  `deps-review`, armed — so every ecosystem has a reader with no platform work (the catch-all rules in
  `renovate-global.json`; their description says how they avoid the `addLabels` union).
- Explicit rules only **lower** cost (a class → mechanical `automerge`, or dev vs runtime tiers), and are
  added when a pattern appears in ≥2 stacks.
- One blessed variant per language gets first-class lanes (Python = uv, i.e. the `pep621` manager);
  other variants work at review cost.
- A stack's `renovate.json` owns **extraction** coverage (`managerFilePatterns`, `customManagers`,
  `ignorePaths` for repo-specific files — e.g. dropping the `**/tests/**` preset skip) plus automerge
  preferences, and never overrides a lane (majors → `automerge` is out of contract).
- A lane hole a stack finds is a baseline bug — report it to homelab (homelab#1988's no-lane class;
  `devbox run renovate-lane-lint` is the check).

"Add a repo to Renovate" = install the `homelab-renovate` App on it (autodiscover does the rest).
Which repos Renovate has opened a PR on is the gauge's `repo` label. The App's permissions are
declared in [`github-apps.yaml`](github-apps.yaml); bootstrap is
`scripts/github-app-bootstrap.sh homelab-renovate`.

## Threat model — mitigate a Trivy-style compromise

The Trivy compromise (March 2026): attackers hijacked the repo to publish **backdoored binaries**
(v0.69.4+) and **re-pointed 76/77 action tags** (`aquasecurity/trivy-action` `0.0.1…0.34.2`) to a
credential-stealing payload; a separately stolen Docker Hub push token **overwrote the
`aquasec/trivy` image tags** (`0.69.4` + `latest` 2026-03-19, `0.69.5`/`0.69.6` 03-22 — exposed
until 03-23, CVE-2026-33634). A naive "always take the latest tag" pipeline would have ingested it
immediately. Our baseline blunts both vectors:

| Mitigation (`renovate-global.json`) | What it stops | Idea from |
|---|---|---|
| **Cooldown** — `minimumReleaseAge: "7 days"` | Adopting a freshly-compromised version inside the detection window (Trivy was caught in days). Non-security only. Timestamp-optional for pins, digests and the Docker datasource (a Docker Hub tag's date is its LAST PUSH, not its release; other registries carry none), and off for the crossplane chart (its index re-stamps every entry) — CI and the revert are the gate there. Docker's 7 days (14 for a homelab minor/major) come instead from **the image clock** below — the Trivy image vector. On homelab a minor/major waits **14 days** — the ADR-166 lead offset for the stacks (not the cluster substrate, which no stack tests first: 7 days at every update type). | pnpm `minimumReleaseAge` |
| **SHA-pin Actions** — `helpers:pinGitHubActionDigests` | **Tag re-pointing** — a hijacked `@v4` can't inject if we're on the immutable commit SHA. Renovate keeps the SHA current (+ the tag in a comment). | SLSA / pinning |
| **OSV alerts** — `osvVulnerabilityAlerts` | Known-vulnerable **direct** deps already on the base branch; raises fix PRs from OSV (no GitHub Dependabot dependency — self-host ethos). **Security fixes bypass the cooldown** (get them in fast, CI still gates). Since Renovate 44.221.0 (pep621, renovatebot/renovate#47482) it DOES raise fix PRs for transitive `uv.lock` dependencies — the 2026-11-05 wave of 15 — so the fast-track now moves transitives too, and a fix PR's re-lock can pull other fresh versions along (openrouter-operator#111: virtualenv published 0.9 d before). It never judges what a PR brings in — that is the next row, which a repo without `lock-intake-lint` in its `ci` does not have. | SLSA S2C2F |
| **Lockfile intake** — `lock-intake-lint` in `ci` ([ADR-143](adr.md)) | What a PR's lockfile change brings in, transitive included: fails an OSV-flagged (incl. `MAL-`), <7-day-old or install-script-bearing version. Static — reads lockfiles + registry metadata, runs nothing — so it decides before any step executes dependency code. Covers `deno.lock`, `package-lock.json` and `uv.lock`; any other lockfile type fails closed until it has an extractor. A too-new version in a `uv.lock` is fixed in the PR, never waited for: set `[tool.uv] exclude-newer` (a cutoff at least 7 days old) in the project's `pyproject.toml` and run `uv lock` — a resolver age cutoff is ADR-143 (1)'s own mechanism applied at lock time, not the override (3) forbids (operator ruling on PR #3400, 2026-11-15). Nothing moves that date on its own: the PR that relocks moves it (the comment above each project's `exclude-newer`). `python3 scripts/lock-intake-lint.py --uv-floor` checks the cutoff offline on every `uv.lock` a change touches, and a ride's `pr-gate` runs it on any `uv.lock` change (the row in `scripts/diff-ci.sh`). | the #2032 lodash-es miss |

**Renovate's own image floats** (`ghcr.io/renovatebot/renovate:45` — the default of the pinned
`renovatebot/github-action`, which moved from `:44` with its v48, merged 2026-12-13; the run of
2026-12-27 logged 45.55.0) — operator
2026-11-21: take its security fixes at once. Known cost: a behaviour change arrives unannounced
(44.221.0 began raising transitive `uv.lock` security PRs, 2026-11-05) and the run's version is read
from its log, not git. Pinning was weighed and rejected; the downstream gates (`lock-intake-lint`) are
what catch a changed proposal.

Not built: **verifying SLSA provenance / signatures** on consumed artifacts
(`cosign verify-attestation`), which would reject a backdoored artifact even *inside* the cooldown.
It needs the upstream to publish verifiable provenance plus a verify step in CI; the plan is
[`slsa.md`](slsa.md)'s, as a later phase.

## The image clock

Renovate's docker datasource has no usable release time: on Docker Hub it reads `tag_last_pushed`,
which every rebuild resets (`postgres:18-alpine` is re-pushed weekly), and ghcr/quay/… give none.
Requiring a timestamp would hold a current tag back forever; making it optional (above) admits a
Docker version the day it is published. So the platform keeps its own clock —
[`scripts/image-clock.py`](../scripts/image-clock.py), run by `.github/workflows/renovate.yaml`
around every Renovate run (ADR-166):

1. **Before Renovate**, `image-clock rules` lists the tags of every docker package the previous
   run reported (`universe.json`) and records each tag's FIRST sighting in `clock.json` — both on
   the `image-clock` side branch, never master. First sighting = Docker Hub's `tag_last_pushed`
   at that moment (an upper bound on the tag's age), elsewhere the sighting time; a package's very
   first sighting dates its candidate tags by the image config's `created`. A rebuild after that
   never moves the date.
2. It writes the **effective config**: `renovate-global.json` plus one `allowedVersions` rule per
   (repo, package, tag family — the tag minus its version, `-alpine`) admitting only tags whose
   first sighting is ≥ the cooldown old (7 days), or ≥ the platform offset (the rule with
   `matchRepositories` + a longer `minimumReleaseAge`: 14 days on homelab) when the tag is a
   minor/major step from what the repo runs. Both numbers are read from `renovate-global.json` —
   change them there.
3. **After Renovate**, `image-clock ingest` turns the run's `reportType: file` report into the
   next universe, and the side branch is pushed.

**Fails closed.** The list is positive: a tag the clock has not seen (a failed listing, a push
between the clock and Renovate's lookup) is not admitted, and a crashed clock stops the run.
Docker Hub answers only the 1000 most recently updated tags; anything older stays unseen, i.e. out
— a supported tag is rebuilt often enough to be in that window. `devbox run image-clock -- show
--store <dir> <package>` reads the clock (`git worktree add /tmp/ic origin/image-clock`).

**Limits.** A package is clocked from the run after it first appears in a report — a brand-new
docker dependency gets one unclocked run (it arrived by a human/agent commit, not an update). A
per-repo `renovate.json` rule setting `allowedVersions` on the same package overrides the clock's
(repo config merges after global). Digest moves of a tag already pinned are not clocked: the pin
cannot be overwritten under us, and a digest PR rides CI + the revert. The clock dates a tag NAME
once: a tag re-pushed after its first sighting (a mutable tag, or an overwrite of an admitted one)
is not re-dated — the clock holds back new tags, not new content under an old name.

## The package cache

Renovate keeps what its datasources answer in a file cache, and for some lookups it serves an entry
up to 7 days old (`cacheHardTtlMinutes`, the default) when the registry errors instead of
answering. Our run is a `docker run --rm` on an ephemeral runner, so that cache started empty every
time: one `503` from Ansible Galaxy ended homelab's whole run (2026-12-27, `result:
external-host-error`), the workflow green.

So the workflow carries the one directory across runs
([`scripts/renovate-cache.sh`](../scripts/renovate-cache.sh), `restore` before Renovate and `save`
after it): `<cacheDir>/renovate/renovate-cache-v1`, as one object
(`package-cache-v1.tar.gz`) in the `renovate-cache` Garage bucket
(`argocd/resources/renovate-cache/garage-workspace.yaml`). Nothing else of `cacheDir` is mounted
from the runner. Each run's page carries a `Renovate package cache` annotation: restored yes/no,
size, entries, age.

**What it buys — and what it does not.** Only a lookup whose source says `fallback: true` answers
from a stale entry, and only one that was written to the cache in the first place. Read at Renovate
45.55.0 (`git grep 'fallback: true' lib/modules/datasource`; the image floats, so re-read before
leaning on a row):

| Lookup | During an outage of its registry |
|---|---|
| Ansible Galaxy collections, Terraform/OpenTofu providers and modules, `git-refs` / `git-tags` | answered from the cache, up to 7 days old |
| Docker **digests**, any registry | answered from the cache |
| Docker **tag lists** on Docker Hub | answered from the cache |
| Docker tag lists on ghcr, quay, mcr, `registry.k8s.io` | **not covered** — only Docker Hub counts as public, so the list is never stored |
| Helm chart indexes | **not covered** — cached for minutes, no fallback |
| `github-tags`, `github-releases` | **not covered** — their own cache, no fallback |
| npm on `registry.npmjs.org`, PyPI | **not covered** — npmjs aborts on error by host rule, PyPI is not cached |

An uncovered lookup fails as before; whether that ends the repository's run is the datasource's own
choice. The 7 days count from the last successful lookup of that package, so the first run after
this lands has nothing to fall back on, and neither has an outage longer than a week. A stale answer
can only hold a proposal back — the next successful lookup replaces it.

**It fails open.** No credential, no object, an S3 error, a damaged or oversized archive: one
logged line, an empty cache, a run exactly as before. After a failed read `save` leaves the stored
archive alone (a cache built from nothing must not replace a week of fallback data); the cap is
256 MiB, the bucket 1 Gi.

**Trust.** The archive is public release metadata — Renovate does not cache a lookup it knows to
be private unless `cachePrivatePackages` is set, and it is not. But an entry is believed as if the
registry had said it, so write access to the bucket is the power to steer a proposal. The bucket
has one key, held as a secret of the master-only `release` environment beside the App key
([`github-setup.md`](github-setup.md); the copy is `scripts/github-secrets-sync.sh`'s
`RENOVATE_CACHE_S3` row). The mounted directory is also written by what Renovate runs in its
container (the three `allowedCommands` scripts, its tool installs), all of it master's content.
Every proposal still meets the image clock, `lock-intake-lint`, `pin-only-lint`, CI and its
review lane.

**Dropping it** (a suspect entry, a proposal that makes no sense):
`gh workflow run renovate.yaml --repo teststuffstash/homelab -f packageCache=reset` deletes the
stored archive before Renovate starts and stores that run's cache as the new one. `packageCache=off`
runs once without it and leaves the store untouched.

## The automerge vs review split — "is there anything a human can actually review?"

The principles, which every lane applies; **the per-class rulings themselves live in ONE place,
[`dependency-classes.yaml`](dependency-classes.yaml) (rendered as the register in
[`dependency-upgrades.md`](dependency-upgrades.md) §The dependency inventory) — this doc does not
restate them, and a lane question is answered there, cell by cell.**

- **Digest bumps are mechanical** (`@sha256`, SHA-pinned Actions): a human comparing two hashes is
  theatre; the gates are the cooldown, CI on the head and the reviewer reflex (`automerge` label →
  automerge stamp → CI-green auto-merge).
- **Reviewable bumps go to the LLM reviewer, not a human** (`deps-review`, armed): the merge-path
  review reflex + the migration lens read the changelog; APPROVED merges, CHANGES_REQUESTED or a
  red head brings a worker to adapt the code on the Renovate branch (§Coordinator × Renovate PRs).
- **Majors are un-armed by default and ARM per class on evidence** (ADR-141): an armed class keeps
  the `major` label and gets no `automerge` label, so the automerge stamp refuses it and the lens's
  APPROVED completes the merge — behind that class's own detector + revert pair (the register's
  columns). An un-armed major is the coordinator's and ends on a human
  ([`agents/coordinator/README.md`](../agents/coordinator/README.md) §Dependency major bumps).
  GitHub Actions majors ride the mechanical lane, grouped; one graduates to its own ungrouped
  `major` PR the first time a revert names it, its PR goes red, or a review asks for an adaptation.
  A chart major arms itself when it is packaging-only (`appVersion: unchanged`,
  `agents/major-handoff.sh`). The marker must not leak: Renovate MERGES `addLabels` across rules,
  so every mechanical rule is restricted to non-major update types.
- **The [management box](management-box.md) is the gate where a merge is an apply** (tofu
  providers, tofu-managed charts): the sentinel's plan-on-PR must be empty or a default backfill
  (ADR-131); the lens is the merge gate for majors; the box's bracket is the deploy edge, forward
  only.
- **Security fixes** (OSV) fast-track: no cooldown, labels `security` + `automerge`, auto-approved,
  auto-merged. One that is also a major keeps `major` and rides the major lane.

Each merge that touches a deploy path (`uv.lock`, `Dockerfile`, …) flows through the automated
deploy (ADR-084), so a hands-off dep bump reaches prod on its own.

## Coordinator × Renovate PRs — "close" is NOT a terminal action

A Renovate PR is **not** an agent PR, so the coordinator's usual escalation verbs differ — Renovate,
not the coordinator, owns whether an update should exist. The coordinator's own procedure is
[`agents/coordinator/README.md`](../agents/coordinator/README.md) §Dependency major bumps; the
rules that follow from how Renovate behaves:

- **A stuck PR gets a worker on the Renovate branch, not a close.** The review reflex reads green
  heads only, so the scan's `unarmed-major` unit owns the rest: an un-armed `major` in any state,
  an armed `deps-review` PR that is red or changes-requested, and an armed `automerge` PR that is
  red at a settled head (gap G12b) or has sat untouched for a day (ADR-162). The bound is five
  rides, then `agent/arbitrate` for a human. Never close a `deps-review` PR; a hopeless mechanical
  one is closed with an issue naming the failing step, because the bump comes back on Renovate's
  next run and the issue is the record. **Not on the GitHub Actions lane** (ADR-141): those PRs
  are grouped per repo per wave, and the reviewer reads one as a batch member with no fixer behind
  it.
- **Renovate owns its PRs' currency, conflicts and autoclose (ADR-153).**
  `rebaseWhen: behind-base-branch` is the org default: Renovate keeps every UNTOUCHED PR current,
  re-extracts master on each rebase (a call site added after the PR opened is bumped on the next
  rebase), rebases on conflict and autocloses a superseded PR — and it stops maintaining a branch
  the moment anyone else pushes to it (its edited-PR rule: one foreign commit makes the PR
  "Edited/Blocked", neither rebased nor autoclosed). So:
  - The in-cluster updater keeps its hands off an untouched Renovate PR, with ONE exception: a
    merge-ready one (armed + approved + green, currency the only gap) it updates, so the fast path
    keeps the updater's 15-minute currency instead of Renovate's 6-hour run.
  - **When that update misses** — master moves again before the merge, or the update pulls a red
    in — the branch carries the updater's merge commit, so the updater **hands it back**: it
    ticks Renovate's rebase/retry checkbox and Renovate's next run rebuilds the branch as its own
    (`agents/renovate-currency.sh` `renovate_handback`, one predicate shared by the updater and
    the scan). The hand-back reaches every armed Renovate PR, behind or not: a merged-into PR
    whose CI has concluded red, or a red codeowner park, is handed back without waiting for master
    to move; in-flight or absent checks wait.
  - An untouched PR with a merge conflict gets the same checkbox tick from the scan — never
    `update-branch`.
  - **A worker-adapted branch is never handed back** — Renovate's rebuild would drop the worker's
    commit. It moves by merging master into it.
- **Closing a Renovate PR is not "done."** With Renovate's default `recreateWhen: auto`, a manually
  closed PR is *not* recreated for the **same** version (close = "reject this version"), but Renovate
  DOES open a fresh PR when a **newer** version lands → a reject→close→new-version→reject **churn**; and
  **vulnerability PRs are recreated even when closed**. So a bare close never durably abandons an upgrade.
- **To abandon an upgrade durably, change the Renovate CONFIG, not the PR:** `ignoreDeps`, a
  `matchPackageNames … "enabled": false` rule, or an `allowedVersions`/`matchCurrentVersion` pin. That is
  the coordinator's (or human's) "don't do this bump" verb for Renovate PRs.

## devbox — the weekly `devbox-update` job

**`@latest` devbox/nix pins are un-trackable**, so Renovate mis-resolves them (it once proposed
downgrading gitleaks to a dead 5-year-old release). The `nix`/`devbox` managers are **disabled**;
devbox updates are owned by the weekly **`devbox-update`** job (`scripts/devbox-update.sh` /
`.github/workflows/devbox-update.yaml`, Mondays 03:00 UTC), which keeps `@latest` but re-resolves
*all* matrix repos' locks in one pass so the shared toolchain aligns (nix cache + agent-base bake
hits) — alignment a per-repo Renovate bump can't give. The devbox binary's own version is a
separate pin: the runner image ARG (homelab) and agent-base's `jetpackio/devbox` tag (agent-runtime) are
two per-repo Renovate PRs that the `devbox CLI` rule keeps on one lane and one release-age clock, so
they open in the same run; claude-jail's `ENV DEVBOX_USE_VERSION`, the operator host and the box follow by
hand in the same week (FU-240).

- **Non-major lock moves are armed and mechanical.** The PR body carries a second section —
  same-major downgrades + compatibility-line moves of python3/opentofu/kubectl/openssl — that the
  migration lens answers line by line; it informs, never un-arms (gap G17).
- **A lock MAJOR is armed too** (`major` kept, the lens's APPROVED completes the merge). The one
  exception is an opentofu major, which stays un-armed for a human: no lock revert can undo a
  state-format change.
- **A reverted lock version is refused for 30 days** by `pin-only-lint` check (i), which holds the
  WHOLE weekly PR red. The lever out is a `devbox.json` pin of that one package
  (`"<pkg>": {"version": "<x.y.z>"}`), dropped once nixpkgs moves on. The stamp's claude-code is
  the exception: it is not a devbox package ([ADR-179](adr.md)), so its lever is one `x.y.z` line
  in `version-sets/claude-code.pin`, removed once Anthropic's `latest` moves on.
- **Files generated from a pinned tool's output** (today: the replay `gh-json-fields` allowlist)
  are re-rendered from the new lock on the same PR, so a tool bump does not red its own weekly PR.
- **A locked build must be downloadable** (`scripts/lock-cache-check.sh`): devbox installs a
  locked store path from the binary cache and BUILDS it from source when no substituter has it, so
  one uncached package turns every CI warm step into a compile that the runner's memory limit
  kills. The weekly job puts such a package back to its previous lock entry (named in its own PR
  body section; it retries next week), and `ci`'s first step runs the same check before the first
  `devbox run`, so a lock from any other source reds in seconds with the package named. The remedy
  is always the lock entry, never the runner's limit.

## Gotchas

- **The substrate schedule and the substrate window are two hand edits: `devbox run
  substrate-window-lint`.** The class-6 `schedule` / `automergeSchedule` crons must name the same
  Saturdays as `substrate_window` in `policy/mgmt/plan-input.yaml`
  ([management-box.md §MB6](management-box.md) "The slot", ADR-180). Offline, ~2 s; the pre-push
  hook runs it on an edit of either file, and `mgmt-policy-test` runs it in `ci`.
- **Validate the LANES, not just the syntax: `devbox run renovate-lane-lint`** before landing a change
  to `renovate-global.json`. Renovate arms a grouped branch only when EVERY member has
  `automerge: true` while labels are the UNION — a rule gap on one member produces a lane-labelled,
  un-armed PR nobody reads (gap G15). The verb runs Renovate itself
  (`--platform=local --dry-run=lookup`, trace log) over the checkout and asserts one lane per branch;
  ~2 min of datasource lookups over the WAN, so it is a seat verb, not a CI step (CI's WAN egress
  stays locked down). `--self-test` replays the fixture; `--trace FILE` re-asserts a saved run.
- **`postUpgradeTasks` run in the SLIM image, with no shell.** The pinned `renovatebot/github-action`
  runs `ghcr.io/renovatebot/renovate:<version>` — containerbase + `jq`, no helm/yq/python — and executes
  each command via execa (no `&&`, no pipes unless `allowShellExecutorForPostUpgradeCommands`, which we
  do not set). So:
  - tools come from a runtime `install-tool <tool> <ver>` command, called by the script itself (a
    no-op for the seat, where `install-tool` is absent);
  - every command string must match the global `allowedCommands` exactly (compiled as a Handlebars
    template first);
  - `fileFilters` is the ONLY way a generated file reaches the commit (never `git add`);
  - a tool version the script needs lives in the script (`HELM_VERSION=v<x.y.z>`, proposed by a
    `customManager` over that line), never in `renovate-global.json`: `/.github/` is
    codeowner-gated, so a pin there parks every patch on a human;
  - a dry run (`workflow_dispatch` → `dryRun`) still executes the commands and logs
    `DRY-RUN: Would commit files`, but only when a branch is (re)built — an up-to-date branch runs
    nothing.

  The three consumers: `scripts/upstream-alerts-refresh.sh` (the kube-prometheus-stack rule
  re-renders the upstream alert list on its branch), `scripts/vendor-kyverno-policies.sh`
  (re-fetches `policy/component/` on a `KYVERNO_POLICIES_SHA` bump) and
  `scripts/vendor-garage-chart.sh` (rebuilds `argocd/charts/garage` with its local patches on a
  `GARAGE_CHART_TAG` bump, and rewrites the backup LXC's `garage_version` + `garage_sha256` in
  `ansible/group_vars/garage_backup.yml` — both paths in the rule's `fileFilters`). All are bash/curl/sed/awk (the last also git + tar) only, for exactly
  this container.
- **`schedule` bounds when a branch is BORN, not when it merges.** With `platformAutomerge` Renovate
  enables GitHub auto-merge at PR creation, and GitHub merges when `ci` and the approval land;
  `automergeSchedule` limits only Renovate's own merge attempt and never cancels GitHub's (read in
  Renovate 44.262.1, `getPlatformPrOptions`). The one scheduled lane is the cluster substrate
  ([`dependency-upgrades.md`](dependency-upgrades.md) §1 Propose): its armed Talos patch is born
  in the slot and normally merges the same day, but a review round that outlasts the weekend
  merges when it ends. Cron schedules AND day-of-month with day-of-week (`* * 1-7 * 6` is the
  first Saturday), and the minute field must be `*`.
- **`pinGitHubActionDigests` pins our OWN reusable workflows too**, which would freeze every
  `teststuffstash/homelab/.github/workflows/*.reusable.yml@master` caller at one homelab commit and
  queue a digest PR per master move. First-party `teststuffstash/**` refs are excluded in the
  global config; `@master` is the contract.
- **Don't double-manage Docker digests** — the built-in `dockerfile` manager already updates
  `FROM …@sha256`; a `customManagers` regex on the same line just produces "could not determine new
  digest" warnings.
- **The Dependency Dashboard is off, and two things keep it off.** `dependencyDashboard: false`
  alone does not: `config:recommended` re-enables it at repo level, and any *Repository Problem*
  makes Renovate ensure a dashboard issue regardless. So the global config sets it under `force`,
  and the App declares `vulnerability_alerts: read` ([`github-apps.yaml`](github-apps.yaml)) —
  OSV stays the vulnerability source, the grant only removes the `Cannot access vulnerability
  alerts` warning that counts as a Repository Problem. No dashboard issue is open in the org
  (2026-11-12).
