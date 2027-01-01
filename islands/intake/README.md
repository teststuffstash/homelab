# intake — island intake, in one directory (island)

**This directory is running code, not a contract for a fresh build.** Island intake
([docs/glossary.md](../../docs/glossary.md) "island intake") is the island-scoped admission
sitting: once a day it reads an island's unshaped inputs — the deep dig's findings, the issue
pile and its waits, spec gap rows, review escapes — and leaves each in exactly one loop-readable
state. Its files lived in three places (`gateway/`, `gateway/scripts/`, `agents/`) and its
launcher inline in a workflow manifest; Goal #3574 gives it one home. The location is
**provisional**, like its siblings ([islands/README.md](../README.md)). Tracker: FU-320; design
and evidence: [docs/spikes/island-intake.md](../../docs/spikes/island-intake.md).

| Path | What it is |
|---|---|
| [`CONTRACT.md`](CONTRACT.md) | the one page a stack reads to turn island intake on for its repo — what it provides, what the platform provides, what a sitting writes and never does |
| [`rules/intake.md`](rules/intake.md) | the brief every sitting reads in full — outcomes, procedure, hard limits |
| [`rules/intake-escape.md`](rules/intake-escape.md), [`rules/intake-wait.md`](rules/intake-wait.md) | step E (the escape read) and step W (the wait read) of the brief |
| [`rules/intake-review-unit.md`](rules/intake-review-unit.md), [`rules/intake-review-rows.md`](rules/intake-review-rows.md) | the two lenses of the brief's §Review and repair, each its own session |
| [`scripts/intake-select.sh`](scripts/intake-select.sh) | the selector — the deterministic half; it also holds the island table (which island an issue, a path or a dig finding belongs to) and prints the islands the scheduled run walks (`--list-islands`) |
| [`scripts/sitting.sh`](scripts/sitting.sh) | the launcher script: select → admit → the author session → rulings → lenses and repair → the label belt → receipt → the `/coordinate` ring |
| [`scripts/claims-read.sh`](scripts/claims-read.sh) | the one read of the live AgentStack claims — where the stack islands are declared (§Stack islands) |
| [`scripts/listed-push.sh`](scripts/listed-push.sh) | the list step's gauge of which islands the full walk holds — the gate that keeps `IslandIntakeStale` quiet for an island that left the list |
| [`scripts/pipeline-publish.sh`](scripts/pipeline-publish.sh) | the pipeline publisher: every listed island's items, their states and waits (`intake-select.sh --source pipeline`) as one Pushgateway group, `island_intake_pipeline` — what the Islands dashboard reads |
| [`scripts/facts-check.sh`](scripts/facts-check.sh) | the one test of "this facts file can carry a sitting", run by the launcher before any session and by the harness |
| [`scripts/intake-wait-ledger.py`](scripts/intake-wait-ledger.py), [`scripts/intake-wait-cases.py`](scripts/intake-wait-cases.py) | the wait read's tally (which rule line is at the bar) and the recorded wait cases' validator |
| [`scripts/experiment.py`](scripts/experiment.py) | the experiment block's loader: `load <file\|->` reads an issue body's `## Experiment` section and prints it as validated JSON, or exits with the first fault (`2` malformed, `3` `Experiment: none — <why>`, `4` neither) |
| [`scripts/experiment-read.sh`](scripts/experiment-read.sh) | the scheduled read of the platform repo's open experiments (`experiment/open` issues): decides each, writes the verdict comment, reopens a failed one, uploads the report, pushes `island_intake_experiments_*` — the workflow's first step; `--dry-run` writes nothing |
| `devbox.json`, `devbox.lock` | the two tools the pod image lacks — promtool, yq — which the manifest's bootstrap installs and runs the launcher with (`devbox run`); the pod image (the worker base image, agent-base) pre-bakes claude, git, curl, jq, gh, kubectl, s5cmd, python3, uv and devbox itself |
| [`tests/island-intake-test.sh`](tests/island-intake-test.sh), `tests/fixtures/` | the hermetic harness and its recorded inputs (real dig and responder findings, the wait cases) |
| [`specs/`](specs/README.md) | the spec root (`INTAKE-` ids): [`access.md`](specs/access.md) — every act the rules write, the sitting's identity can perform, and nothing beyond; [`facts.md`](specs/facts.md) — which facts file can carry a sitting; [`islands.md`](specs/islands.md) — which islands get a sitting and what a name resolves to; [`wait-ledger.md`](specs/wait-ledger.md) — how the wait ledger keys a rule line and which keys reach the bar; [`sitting.md`](specs/sitting.md) — which session a sitting asks the gateway for, and what it does when it is not given one; [`pipeline.md`](specs/pipeline.md) and [`publish.md`](specs/publish.md) — the pipeline publisher's states and its one Pushgateway group; the rule files are not specified there |
| `specs-tests/`, [`scripts/ci.sh`](scripts/ci.sh) | the spec root's tests: rule-labelled pytest cases over the declared records, in their own devbox and uv project (this directory's `devbox.json` stays the sitting's); `scripts/ci.sh` is their gate, reached by `diff-ci` — the bash harness above is not part of it |

The per-island facts stay in [`docs/intake/`](../../docs/intake/) (ADR-160): one rules home here,
one facts file per island there. A stack island's facts file stays in the stack's own repo
(§Stack islands).

## Schedule, and one island by hand

The CronWorkflow `island-intake` (ns `agent-coordinator`) runs daily at **05:00Z**, after the
03:30Z deep dig, and holds a sitting for **every island** `scripts/intake-select.sh --list-islands`
prints: each island that has a membership row in the selector's table and a facts file
`docs/intake/<island>.md`, in the table's order, the gateway first. A new island therefore needs
a selector row and a facts file, and no manifest edit; `commons` has no facts file and gets no
sitting.

- **Hourly ticks for the islands on `INTAKE_HOURLY_ISLANDS`** (the list step's env in the manifest).
  The same CronWorkflow also fires on the hour at 00–04Z and 08–23Z, and those runs walk only
  that list. They exist so a build island's next cut lands within the hour: on the daily edge its
  lane waited about 23 hours after each merge; the selector offers a wait whose `blocked-on:`
  target closed at once, and the hourly tick reads it. How big a cut is: [`rules/intake.md`](rules/intake.md) step 4
  (ADR-177). A tick with no input costs the experiment read and
  a bootstrap pod, no session. Ticks may overlap (`concurrencyPolicy: Allow`, so the full walk is
  never skipped); a mutex on the sitting's leaf keeps two sittings from running at once, and one on the experiment read keeps two reads from commenting twice. It is a stopgap: the manifest header's `edge` line says what replaces it.

- **The run reads experiments first** (Goal #3586). Before the island list, the workflow's `experiments`
  step runs [`scripts/experiment-read.sh`](scripts/experiment-read.sh) through this island's devbox: every
  closed issue labelled `experiment/open` has its `## Experiment` block decided from Prometheus
  (`experiment.py read`; t0 = the merge of the PR that closed it, or — no closing PR, a child merged into `goal/**` — when its branch reaches the default branch) and the verdict is written to the issue
  (`pass` / `fail` / `no data` once, marker `<!-- experiment-verdict id=<id> -->`; `pending` writes nothing). A
  failed experiment reopens its issue with the `agent/*` labels removed — or, under a Goal, goes to the Goal's
  `post-launch:` sub-issue — so the same run's sitting reads it as an undecided input. The step is
  `continueOn: failed` (the sittings still run) and a closing `experiments-failed` step fails the workflow if it
  failed. Metrics: `island_intake_experiments_*` (job `island_intake_experiments`); alerts
  `IntakeExperimentOverdue` and `IntakeExperimentReadStale`. **By hand, writing nothing:**
  `bash islands/intake/scripts/experiment-read.sh --dry-run` (needs `gh`, and `PROMETHEUS` pointing at a
  reachable Prometheus; it prints each comment, state change, report object and the metrics it would push).
- **One sitting at a time.** The workflow's `list-islands` step emits the list, then the
  `intake-retry` template runs once per name, one pod per island; `workflowSpec.parallelism: 1`
  keeps them in sequence and every sitting still takes the `subscription-capacity` semaphore.
- **A quiet island costs no session.** An empty selection prints
  `island-intake: <island> — no inputs`, pushes its metrics and exits 0.
- **Each island keeps its own records and caps**: receipts under
  `s3://agent-transcripts/homelab/intake-<island>-<day>/`, `island_intake_*` metrics with its own
  `island` label, `INTAKE_DAILY_MAX` (the manifest) apply sittings a day and ≤ 3 `queue` outcomes a sitting.
- **One island's failure does not stop the others**; the workflow ends Failed if any island did.
  `IslandIntakeStale` is per island: it fires for an island that ran before and has not for 2 days.
- **Deadlines**: one sitting has 4 h (the `intake` template, = the script's `RUN_DEADLINE_S`); the
  whole walk has 23 h. An island the walk does not reach is read by the next run.

Run one island by hand (the parameter `island` defaults to `all`):

```bash
argo -n agent-coordinator submit --from cronworkflow/island-intake -p island=scan
argo -n agent-coordinator submit --from cronworkflow/island-intake -p island=scan -p mode=dry-run   # writes nothing to GitHub
argo -n agent-coordinator submit --from cronworkflow/island-intake                                  # every island, now
```

## Stack islands

What a stack reads to turn this on is [`CONTRACT.md`](CONTRACT.md); this section is the mechanism.
A stack turns island intake on for one of its repos **in its AgentStack claim** — no homelab
commit, and no stack or stack repo named in `scripts/`, the selector or the manifest:

```yaml
spec:
  repos:
    - name: <repo>
      intake:
        facts: <path of the facts file in that repo>    # e.g. docs/intake.md
```

The field is `repos[].intake.facts` ([`argocd/resources/agentstack/xrd.yaml`](../../argocd/resources/agentstack/xrd.yaml));
absent = intake off for that repo. The island's name is **`<stack>/<repo>`** (the claim's
`metadata.name` and the repo's `name`).

- **How it reaches the run.** The `list-islands` step reads the live claims
  (`scripts/claims-read.sh`: `kubectl get agentstacks.platform.teststuff.net -o json`, the one
  `agentstacks` rule on ClusterRole `island-intake-read`) and the selector appends one name per
  declaring repo after the platform islands, by stack then repo
  (`intake-select.sh --list-islands --claims <file>`). A read that fails or answers no claim still
  walks the platform islands, prints `island-intake: claims read FAILED — stack islands not walked`
  and pushes `island_intake_claims_read_ok 0`; `IslandIntakeClaimsUnread` fires after two days at 0.
- **What the sitting does with the name** (`scripts/sitting.sh` step 0). It reads the claims again
  and resolves the name (`intake-select.sh --resolve`): the repo `<org>/<repo>` and the facts path.
  It clones that repo's default branch (`--depth 1`, push URL disabled) to `/work/island-repo`
  beside the homelab clone, with the token every sitting has, and runs `scripts/facts-check.sh` on
  the facts file there. The model sessions run in that clone, read `rules/intake.md` from the
  homelab clone, and write issues, labels and comments to the stack's repo. A name no claim
  declares, a failed clone, or a facts file that is missing or incomplete fails that island's step
  before any session; the other islands are other pods.
- **The facts file's required parts** (`scripts/facts-check.sh`): one `Body shape: spec` or
  `Body shape: edit` line; `## Sources` with a `| question | read | note |` table of at least one
  row; `## What a ride can do` with at least one line. The same test the platform's
  `docs/intake/*.md` pass.
- **Membership.** Every open issue of the repo the pile's walk calls undecided (no `agent/*`
  lifecycle label, not a Goal or a container, no standing `intake:` ruling; its waits, and a
  `standing` ruling a person has commented on since, re-read as a platform island's), minus what the facts file excludes. An optional `## Membership` section
  carries one rule per line (a leading `- ` is allowed):

  ```
  exclude label: <label>      an issue carrying exactly that label
  exclude title: <ERE>        an issue whose title matches (grep -E, case-sensitive)
  ```

  No section = no exclusion. Any other line starting with `exclude` fails the selection: a typo
  never widens the membership silently. Prose in the section is ignored.
- **What a stack island does not get.** No dig findings and no wait read (`--source dig` and
  `--source wait` select nothing and say `no dig source for a stack island`); no gap rows (it
  declares no specs root here), so no rows lens; no `/coordinate` ring — the stack's own scan
  finds what the sitting queued.
- **Records.** Receipts under `s3://agent-transcripts/homelab/intake-<stack>-<repo>-<day>/` (the
  name with `/` replaced by `-`); metrics with `island="<stack>/<repo>"`. The sitting is admitted
  as the platform's (`--stack platform`, role `coordinator`), like every sitting.
- **The stack's own copy.** Every file the sitting uploads (receipt, logs, review notes, session
  JSONL) is copied to the repo's own bucket `s3://intake-transcripts-<repo>/intake-<day>/intake-r1-<run>/`,
  which the stack reads from its namespace (Secret `intake-transcripts-s3`, read-only) — the stack
  owns the facts file and tunes it from what the sittings did. The bucket, its write-only key (in
  `agent-coordinator`, loaded by the sitting leaf by the repo half of the island) and the reader
  mirror are rendered by the AgentStack Composition from `repos[].intake`
  ([agentstack.md](../../docs/agents/agentstack.md)). A failed copy is said in the log and never fails
  the canonical upload; the copy covers what the canonical upload covers, with every value of the pod's
  credential env replaced by its name first (a literal scrub against an accidental `env` dump), and only
  when the key's Secret names the island's own stack.

Run one by hand — a dry-run writes nothing to GitHub:

```bash
argo -n agent-coordinator submit --from cronworkflow/island-intake -p island=<stack>/<repo> -p mode=dry-run
argo -n agent-coordinator submit --from cronworkflow/island-intake -p island=<stack>/<repo>
```

What the selector would list and select, from a jail (the claims file is a
`kubectl get agentstacks.platform.teststuff.net -o json` answer; `<clone>` a checkout of the repo):

```bash
bash islands/intake/scripts/intake-select.sh --list-islands --claims claims.json
bash islands/intake/scripts/intake-select.sh --island <stack>/<repo> --claims claims.json --facts <clone>/<facts path> --json
bash islands/intake/scripts/facts-check.sh <clone>/<facts path>
```

## What this replaces

Nothing. It is the same code, moved (homelab#3575): no rule sentence, selector regex, outcome,
label or schedule changed with the move. Old homes → new: the five `intake*.md` briefs in
`gateway/` → `rules/`; the three `intake-*` scripts in `gateway/scripts/` → `scripts/`; the
harness and its fixtures directory in `agents/` → `tests/`; the `args:` script of the `intake` template in
[`agents/coordinator/island-intake-argo.yaml`](../../agents/coordinator/island-intake-argo.yaml)
→ `scripts/sitting.sh`. Records written before the move keep their old paths: the wait ledger
reads a rule key on the old rules path as the new one (`canon_file` in the ledger), and a recorded
wait case names the rules file at the commit it was recorded on.

## Consumer contracts

**Read or called by:**

| Consumer | What it uses |
|---|---|
| [`agents/coordinator/island-intake-argo.yaml`](../../agents/coordinator/island-intake-argo.yaml) (CronWorkflow `island-intake`, ns `agent-coordinator`, synced by the `agent-coordinator` ArgoCD app) | its `list-islands` step runs `scripts/intake-select.sh --list-islands` in a clone of homelab `master` (parameter `island=all`, the default) and the walk starts one pod per name; with `--claims` from `scripts/claims-read.sh` for the stack islands; each pod's bootstrap clones homelab `master` to `/work/homelab`, installs this directory's devbox and runs `exec bash islands/intake/scripts/sitting.sh` inside it (`devbox run`), as ServiceAccount `island-intake` — read-only on the kube API ([`agents/coordinator/rbac.yaml`](../../agents/coordinator/rbac.yaml)). The script takes its inputs from the container's environment: `MODE`, `REVIEW` (the workflow's parameters) and `ISLAND` (the walk's item), all set as `env` in the manifest, the `INTAKE_*` knobs, `GH_TOKEN` (Secret `intake-git` — the `homelab-intake` App, island intake's own; every leaf's bootstrap refuses an empty one rather than act as anyone else; the sitting's leaf also mounts that Secret at `GH_TOKEN_FILE`, and `scripts/sitting.sh` puts a `gh` that re-reads it per call first on PATH, so a 4-hour sitting's last writes never carry the pod-start ~1h token — homelab#3812), on the sitting's leaf `INTAKE_READ_GH_TOKEN` (Secret `intake-read-git` — the same App, `contents: read` on stacks' source repos only; optional), the transcripts-bucket keys, `PUSHGATEWAY`. The author and repair sessions run with the transcripts WRITER keys (canonical and the stack's copy) unset (`SESSION_UNSET` in `scripts/sitting.sh`; the harness fails on a Secret-sourced env nobody classified), the lenses under `env -i`. That is hygiene against env dumps, not a boundary: one uid runs the whole pod, so a session with Bash can read `/proc/1/environ`. It holds no Argo template tag |
| the CronWorkflow `island-intake-pipeline` (the same manifest's second document; every 15 minutes) | runs `scripts/pipeline-publish.sh` from a clone of `master` with the `intake-git` token and `PUSHGATEWAY` — the Islands dashboard's publisher (Goal #4409); by hand: `argo -n agent-coordinator submit --from cronworkflow/island-intake-pipeline` |
| [`agents/island_rules.py`](../../agents/island_rules.py) (the island rules digest) | evaluates the island table from `scripts/intake-select.sh` (the block between its `# ── the island table` and `# ── --source dig` markers), and finds the rule files by following the manifest's `exec bash …/sitting.sh` line |
| [`agents/deep-dig-test.sh`](../../agents/deep-dig-test.sh) (`devbox run deep-dig-test`) | runs `tests/island-intake-test.sh` — intake is the dig's consumer, so its harness rides the dig's gate |
| [`.claude/skills/intake/SKILL.md`](../../.claude/skills/intake/SKILL.md) (the seat's `/intake`) | `scripts/intake-select.sh --island <i> --json` and `rules/intake.md` as each sitting subagent's brief |
| the facts files [`docs/intake/*.md`](../../docs/intake/) | each names `rules/intake.md` as the one rules home it supplies §Island facts for |
| `IslandIntakeStale` ([`argocd/resources/pushgateway/prometheusrule.yaml`](../../argocd/resources/pushgateway/prometheusrule.yaml)) | `island_intake_last_run_timestamp_seconds` per `island` label, among the `island_intake_*` gauges `scripts/sitting.sh` pushes on every exit path (job `island_intake`, grouping label `island`); the manifest's bootstrap pushes the same series at 0 for its island when the clone or the devbox install fails |
| `IslandIntakeUnruledOld` (the same file) | `island_intake_oldest_unruled_age_seconds` per `island` label — the island's KPI "an issue gets its first ruling within 72 h of filing": the age, at the sitting, of the oldest issue of the island that carried no `agent/*` label and no `intake:` ruling (0 when the sitting was offered none), pushed by `scripts/sitting.sh` from every run that read its selection. It is the one `island_intake_*` gauge a run that did not start does not push (the manifest's bootstrap sends none), so its last value stands. The target and what it was sized on: the comment above the alert |
| `IslandIntakeClaimsUnread` (the same file) | `island_intake_claims_read_ok`, pushed by `scripts/claims-read.sh --push` from the list step (job `island_intake_claims`) |
| a stack's AgentStack claim (`repos[].intake.facts`, [`argocd/resources/agentstack/xrd.yaml`](../../argocd/resources/agentstack/xrd.yaml)) | declares the stack island this directory's scripts walk — §Stack islands |
| the next sitting | the receipts under `s3://agent-transcripts/homelab/intake-<island>-<day>/`, read back by the selector as the record of what was ruled |

**Consumes** (all read from the same clone): `agents/gateway-admit.sh`
(every session's admission), `agents/harness-run.sh` (its codex arm runs a sitting's author session
or repair session when the gateway admits that session on `codex`, as the caller `coordinator`),
`agents/kube-reads.sh` (prints the kube API paragraph of the LIVE READS block in the sitting's
prompt), `agents/machine-comment.sh` (the label
write), `agents/issue_body.py` (the `Touches` parser), `agents/coordinator-scan.sh` (the
`blocked-on:` definition the selector copies), `gateway/scripts/lib/snippets.sh` (the pinned
snippets wheel for the rows lens), and each island's alert-rule file and specs index.

## Read set

A session changing this island loads, in order: this README → the file its change touches
(`rules/…` or `scripts/…`) → for a script change, the header of
[`agents/coordinator/island-intake-argo.yaml`](../../agents/coordinator/island-intake-argo.yaml)
(the machinery inventory: predicate, key, capacity, belts) and the harness section that covers
the changed step → for a rule change, [docs/spikes/island-intake.md](../../docs/spikes/island-intake.md)
at the run the rule cites. A facts question reads the one `docs/intake/<island>.md`. Never
`docs/agents/` wholesale.

## Revert class

Every sitting runs from a fresh clone of homelab `master`, so a change here is live at the next
run (daily 05:00Z, or a hand-submitted one — §Schedule above) and a revert PR on `master` reverts it the same way —
no image, no sync. The manifest's bootstrap syncs through ArgoCD (`agent-coordinator` app); a
revert PR reverts that too. A bootstrap and a script from different commits can only meet for the
length of one ArgoCD sync: the bootstrap's whole contract with the script is its path and the
container's environment.

Write tier (`classify_touches`, run 2026-11-20): `islands/intake/**` = `machine-merge`. Before the
move the launcher script (inside `agents/coordinator/island-intake-argo.yaml`) and the harness
(`agents/`) were `codeowner-merge`; the rules and the selector (`gateway/`) were `machine-merge`
already.
