#!/usr/bin/env python3
"""GitHub → Prometheus poller (the ONE GitHub polling mechanism — keep it that way).

Polls the GitHub REST API for (a) workflow-run conclusions across every repo in the org and
(b) month-to-date billing usage from the enhanced billing platform, and serves both as
Prometheus metrics on :9504/metrics. Why DIY instead of an off-the-shelf exporter: as of
2026-07 none polls BOTH — promhippie/github_exporter only ingests workflow runs via a public
webhook receiver (rejected: docs/agents/workflow.md, polling-first) and Labbs/
github-actions-exporter bills via the pre-enhanced-platform endpoints GitHub removed. Adding
future GitHub data = one more collect_*() here, not another deployment/token.

Runs from a ConfigMap on a stock python image (deployment.yaml next to this file; ArgoCD-managed,
kustomize's configMapGenerator hash rolls the pod on edits) — stdlib only, no state (each poll
re-reads the full window; a restart just re-polls). Repos are discovered from
the org each poll, so new repos need no config. Budget: (repos + 2) requests per poll ≈ a few
hundred/hour against the 5000/h PAT limit.

Config (env): GITHUB_TOKEN (fine-grained PAT: org Administration:read for billing + repo
Actions:read + Issues:read + Metadata:read + Pull requests:read, all repos —
scripts/github-exporter-pat-bootstrap.sh; Pull requests:read feeds collect_open_prs / the stall
detector (FU-063), Issues:read feeds collect_agent_issues / collect_issue_lifecycle), GITHUB_ORG,
POLL_INTERVAL_SECONDS (120), RUN_WINDOW_HOURS (24 — also bounds series cardinality: one series per run in window).

One thing is cached in memory, outside the poll cycle: the merged-PR window (collect_merged_window;
MERGED_WINDOW_DAYS 90, MERGED_REFRESH_SECONDS 21600). A restart re-walks it once.
"""

import base64
import json
import os
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://api.github.com"
# Repo visibility map (refreshed each runs-poll): billing "included minutes" only counts PRIVATE
# repos — public-repo hosted minutes are free (found 2026-07-24: dashboard said 2927, the GitHub
# meter 1436 = exactly the private subset). Billing metrics carry visibility=<private|public>.
_repo_private = {}


def _is_transient_http_error(exc):
    """True when an HTTP error is transient (5xx) and worth retrying within a poll window."""
    if isinstance(exc, urllib.error.HTTPError):
        return 500 <= exc.code < 600
    return False


def _urlopen_with_retry(req, timeout=30, max_retries=3, backoff_base=0.1):
    """Wrapper around urllib.request.urlopen that retries on transient 5xx errors.

    Retries up to `max_retries` times with exponential backoff (base^attempt seconds).
    Transient errors (502, 504, etc.) are retried; other errors propagate immediately.

    Every 5xx answer is counted in `_api_5xx` BEFORE the retry decision, so the counter is the
    rate GitHub answered 5xx at, where `_errors` only sees what outlived the retries. Its only
    callers are gh() and graphql(), so it counts api.github.com and nothing else."""
    global _api_5xx
    for attempt in range(max_retries):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if not _is_transient_http_error(exc):
                raise
            _api_5xx += 1
            if attempt < max_retries - 1:
                wait = backoff_base * (2 ** attempt)
                print(f"HTTP {exc.code} (transient) on attempt {attempt + 1}/{max_retries}; "
                      f"retrying in {wait:.1f}s", flush=True)
                time.sleep(wait)
            else:
                raise
# Run→runner-class memo (completed runs never change; in-flight re-checked). The jobs endpoint is
# the only place runner labels live — one request per NEW run in the window, then cached.
_run_runner = {}
# Run→job-timing-lines memo (completed runs' job metrics cached per scrape; every poll re-emits
# the cached lines while the run is still in the window). Caches the computed exposition lines
# (with run_id label for disambiguation) and re-emits them every scrape so series stay visible.
_job_timings = {}
# Completed runs whose jobs have been fetched → the run_attempt fetched (delta-only API call: one per
# new completed run ATTEMPT — a re-run reuses the run id, so a set of ids froze attempt 1's lines
# and never saw the re-run's jobs; FU-283).
_jobs_fetched = {}
ORG = os.environ.get("GITHUB_ORG", "teststuffstash")
# Absent token = fatal, but raised in __main__ rather than at import, so `--self-test` (the CI
# gate for the goal walk, #209) can import this module without inventing a fake credential. The
# pod behaviour is unchanged: no token, no serving process.
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
INTERVAL = int(os.environ.get("POLL_INTERVAL_SECONDS", "120"))
WINDOW_HOURS = int(os.environ.get("RUN_WINDOW_HOURS", "24"))
# ADR-102 goal registry (#209). The goal series ride the collect_open_prs GraphQL walk — two extra
# fields on the repo node, ZERO extra API calls (the FU-108 precedent; graphql is the pool that
# drained 2026-07-17, so a second walk or a per-goal query loop is not on the table).
# GOAL_ISSUE_WINDOW bounds the flat per-repo issue read the descendant walk runs over. Ordered
# UPDATED_AT DESC because a live goal's tree is by definition the recently-touched end of the
# list; a repo with more issues than this reports goal_tree_truncated=1 rather than quietly
# under-counting a tree whose older members fell out of the window.
GOAL_ISSUE_WINDOW = int(os.environ.get("GOAL_ISSUE_WINDOW", "100"))
GOAL_MAX = int(os.environ.get("GOAL_MAX_PER_REPO", "20"))
# Repos per page of the open-PR walk. The walk's cost is per OPEN PR (reviewDecision +
# mergeStateStatus are computed per PR on GitHub's side), and GitHub gateway-times-out a query at
# ~10 s: at 63 open PRs (2026-09-25, the Renovate wave) first:50 took 11.4 s → 502/504 on EVERY
# poll, first:10 10.6 s, first:5 4.3 s. Small pages keep each request well under the ceiling as
# the PR count grows; the price is a few more requests per poll.
PR_WALK_REPOS_PER_PAGE = int(os.environ.get("PR_WALK_REPOS_PER_PAGE", "5"))
# Closed goals age out of the panel (ADR-102: the registry stays queryable via Prometheus
# retention, not via an ever-growing default view).
GOAL_CLOSED_MAX_AGE_DAYS = int(os.environ.get("GOAL_CLOSED_MAX_AGE_DAYS", "30"))
# ADR-093 review edge-trigger: POST reviewable PRs to the Argo Events webhook so a review Workflow
# fires without the review-reflex CronJob's */5 GraphQL poll (this poll already knows the reviewable
# set — reuse it, the one-poller doctrine). Empty = disabled (dispatch stays with the CronJob).
REVIEW_WEBHOOK_URL = os.environ.get("REVIEW_WEBHOOK_URL", "").strip()
# FU-115 red edge-trigger: the /coordinate doorbell (same agent-loop EventSource) — POST it when an
# armed agent PR goes CI-RED so the coordinate scan's ci-red clause fires near-instant instead of
# only on the */10 poll (the symmetric twin of REVIEW_WEBHOOK_URL for the RED half of the FSM).
COORDINATE_WEBHOOK_URL = os.environ.get("COORDINATE_WEBHOOK_URL", "").strip()
# homelab#650 head-changed edge: the same agent-loop EventSource, a NEW endpoint. With `ci` at
# ~1m post-minRunners, the iac-sentinel status's cron poll (*/5, interim */2) became the binding
# merge wait on every push — POSTing the new head lets the sentinel Sensor evaluate it near-
# instant instead of riding the tick out. Empty = disabled (dispatch stays with the cron).
SENTINEL_WEBHOOK_URL = os.environ.get("SENTINEL_WEBHOOK_URL", "").strip()
# ADR-111 updater edge (homelab#743): /update-pr doorbell when an armed, green PR goes BEHIND —
# the in-cluster updater (agents/update-pr-branch.sh via its Sensor, #742/#744) replaces the
# GitHub-hosted cron that burned ~4,800 hosted min/mo (#698). Empty = disabled; until the #744
# Sensor lands a POST connection-refuses, carried by the dispatcher's best-effort try/except —
# the same ride-ahead-of-its-Sensor contract the sentinel edge shipped under.
UPDATE_PR_WEBHOOK_URL = os.environ.get("UPDATE_PR_WEBHOOK_URL", "").strip()
# ADR-170 (MP-T15) stamp edge: /automerge-stamp doorbell — the in-cluster automerge stamp
# (agents/automerge-stamp.sh via its Sensor) approves the mechanical lane. Empty = disabled (the
# stamp's */15 cron backstop still serves).
STAMP_WEBHOOK_URL = os.environ.get("STAMP_WEBHOOK_URL", "").strip()
# The tofu `protected_repos` four that actually carry the required `iac-sentinel` status check
# (repo_rulesets.tf, mirrored by scripts/iac-sentinel.sh's own SENTINEL_REPOS) — POSTing for a
# repo outside this set would wake a Sensor evaluation whose merge wait doesn't depend on it.
SENTINEL_REPOS = frozenset({"homelab", "sleep-iac", "oracle-iac", "circles-iac", "idp-iac"})
# The reviewer App's login (GraphQL bare; REST appends "[bot]" — stripped where compared). Feeds
# the bot_approved_head arm of the review edge-trigger, mirroring review-reflex.sh's $bot.
REVIEWER_BOT = os.environ.get("REVIEWER_BOT", "homelab-reviewer").strip()
# The SECOND review identity (ADR-155): on the repos the specs reviewer covers, the master ruleset
# requires 2 approvals and homelab-specs-reviewer approves EVERY PR there (a fixed-body mechanical
# approval when no specs/rule-test path is touched — agents/specs-reviewer-session.sh header), always
# AFTER homelab-reviewer. Until it has approved, a PR waits on a bot, not on the human codeowner.
# Mirrors SPECS_REVIEW_REPOS in agents/coordinator/specs-review-argo.yaml.
SPECS_REVIEWER_BOT = os.environ.get("SPECS_REVIEWER_BOT", "homelab-specs-reviewer").strip()
SPECS_REVIEW_REPOS = frozenset(os.environ.get("SPECS_REVIEW_REPOS", "homelab oracle-fleet").split())
# CODEOWNERS read for the codeowner-park predicate: public repos raw (rate-limit-free, the STACKS_URL
# precedent), private ones via the contents API (unreadable under today's PAT → None = legacy verdict).
RAW_BASE = os.environ.get("RAW_BASE", "https://raw.githubusercontent.com").rstrip("/")
CODEOWNERS_TTL = int(os.environ.get("CODEOWNERS_TTL_SECONDS", "600"))
# FU-100 per-stack review edge routing: repo → loop_ns for a repo of any stack, read from
# agents/stacks.json (the committed mirror — fetched raw from the public repo, the same source
# the shell emitters read from their homelab clone; this pod has no clone, and the raw fetch is
# rate-limit-free). A stack repo's POST carries {stack, loop_ns} so the review Sensor's
# per-stack trigger inlines the review INTO <loop_ns>; a failed/absent lookup fails SOFT to a
# plain {repo} POST = the global trigger, which DEFERS graduated repos to their */15 cron
# (latency, never a wrong review). Empty STACKS_URL disables the routing entirely.
STACKS_URL = os.environ.get(
    "STACKS_URL",
    "https://raw.githubusercontent.com/teststuffstash/homelab/master/agents/stacks.json",
).strip()
STACKS_TTL = int(os.environ.get("STACKS_TTL_SECONDS", "600"))
# "map": every stack repo → {"stack", "loop_ns"} (the review/coordinate edge routing).
# "stack_of": EVERY repo → stack name, from the same one fetch — the goal series carry a `stack`
# label so the convergence tile is `sum by (stack) (…)` (#209) instead of a label_replace chain
# duplicating stacks.json inside dashboard JSON.
_stacks_cache = {"at": None, "map": {}, "stack_of": {}}
# FU-084: dir of per-installation probe tokens (one file per token identity; rl-tokens.yaml).
RL_TOKEN_DIR = os.environ.get("RL_TOKEN_DIR", "/var/run/rl-tokens")
# FU-098: dir of App PRIVATE KEYS for the permission-drift belt (one subdir per declared slug,
# file `privateKey` — deployment.yaml mounts the rl-* App-key Secrets it already holds). The
# declared state rides the script ConfigMap as github-apps.json (GENERATED from
# docs/github-apps.yaml; github-apps-lint keeps them in sync).
APP_KEYS_DIR = os.environ.get("APP_KEYS_DIR", "/var/run/app-keys")
APPS_DECLARED = os.environ.get("APPS_DECLARED", "/app/github-apps.json")
# homelab#1992: the generated dependency coverage table (scripts/dependency-coverage.py → the
# committed dependency-coverage.json, shipped in the script ConfigMap like github-apps.json). The
# collector republishes its per-class facts as gauges so the table alerts instead of rotting.
COVERAGE_DECLARED = os.environ.get("COVERAGE_DECLARED", "/app/dependency-coverage.json")
# #502 acceptance 3 / FU-125: Renovate liveness — the newest `renovate/*`-headed PR per repo, read
# off each repo's RENOVATE_PR_WINDOW newest PRs of ANY state and ANY label in one small GraphQL
# walk. No label filter on purpose (PR#2028 review): security fixes carry `security`+`automerge`
# instead of `dependencies`, and `deploy/*` PRs carry `dependencies` too — a label filter would hide
# the former and let the latter fill the window. A repo whose newest Renovate PR is older than its
# RENOVATE_PR_WINDOW newest PRs emits NOTHING (absent, never a stale value); the org-wide max() is
# the liveness signal, the per-repo series is "Renovate was among this repo's recent PRs".
RENOVATE_HEAD_PREFIX = os.environ.get("RENOVATE_HEAD_PREFIX", "renovate/")
RENOVATE_PR_WINDOW = int(os.environ.get("RENOVATE_PR_WINDOW", "30"))

# The merged-PR window (collect_merged_window): the rolling figures the Teststuff consulting site
# prints (merged PRs, open-to-merge medians, the dependency bot's share merged without the operator).
# They live here because this is the one GitHub poller and its PAT already reads pull requests on
# every repo; the site's CI reads the gauges from Prometheus at build time and holds no GitHub
# credential. The walk is ~1 GraphQL point per 100 merged PRs (≈40–80 points for 90 days), far too
# slow for the 120 s cycle, so a thread of its own refreshes a cached result every
# MERGED_REFRESH_SECONDS and the collector only republishes the cache.
MERGED_WINDOW_DAYS = int(os.environ.get("MERGED_WINDOW_DAYS", "90"))
MERGED_REFRESH_S = int(os.environ.get("MERGED_REFRESH_SECONDS", "21600"))
MERGED_RETRY_S = int(os.environ.get("MERGED_RETRY_SECONDS", "900"))
OPERATOR_LOGIN = os.environ.get("OPERATOR_LOGIN", "RasmusSoot")

_lock = threading.Lock()
_merged_lines = []  # the last complete walk's sample lines; empty until the first walk finishes
_body = "# poller has not completed a cycle yet\n"
_errors = 0
_api_5xx = 0  # 5xx answers from api.github.com, counted before the retry (_urlopen_with_retry)
_last_success = 0
_dupes = 0  # duplicate sample lines collapsed by dedupe_exposition (#153) — 0 in a healthy poller
_graphql_partial_total = {}  # error class -> count: resource-limit, not-accessible, other
_carryover = {}  # collector.__name__ → its last successful lines, republished while a new cycle
                 # re-runs that collector (fixes the per-cycle no-data blinks on scrape); popped on
                 # failure so a failed walk still publishes NOTHING for its families (absent ≠ zero)
_first_successful_poll = True  # homelab#648: skip job timings backfill on first poll to avoid ~25m startup delay
_review_dispatched = set()  # (repo, number, head_sha) already POSTed this process lifetime
_cired_dispatched = set()   # (repo, number, head_sha, run_attempt) already red-doorbelled this lifetime (FU-115, homelab#1108)
_conflict_dispatched = set()  # (repo, number, head_sha) already conflict-doorbelled this lifetime (FU-144)
_sentinel_dispatched = set()  # (repo, number, head_sha) already sentinel-doorbelled this lifetime (homelab#650)
_behind_dispatched = set()    # (repo, number, head_sha) already updater-doorbelled this lifetime (ADR-111 #743)
_stamp_dispatched = set()     # (repo, number, head_sha) already stamp-doorbelled this lifetime (ADR-170)
_merged_rung = set()          # (repo, number) already merge-doorbelled this lifetime (ADR-106 (6))
_queued_prev = {}             # repo -> {dispatchable-queued issue numbers last poll} (#459: the appearance-edge's only memory)
_open_prs_prev = {}           # repo -> open PR numbers last poll; a vanished number is a merge candidate


def gh(path, token=None):
    req = urllib.request.Request(
        API + path,
        headers={
            "Authorization": f"Bearer {token or TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "homelab-github-exporter",
        },
    )
    with _urlopen_with_retry(req, timeout=30) as resp:
        return json.loads(resp.read())


def _classify_graphql_error(error_msg):
    """Classify a GraphQL error message into one of three classes.

    Returns: 'resource-limit' | 'not-accessible' | 'other'
    """
    msg_lower = (error_msg or "").lower()
    if "resource limit" in msg_lower or "node limit" in msg_lower:
        return "resource-limit"
    if "not accessible" in msg_lower or "permission" in msg_lower or "forbidden" in msg_lower:
        return "not-accessible"
    return "other"


def graphql(query, variables, strict=False):
    """strict=True raises on ANY `errors` entry: for a walk whose result is published as a complete
    count, where partial data would be an undercount (walk_merged_prs)."""
    req = urllib.request.Request(
        API + "/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "homelab-github-exporter",
        },
        method="POST",
    )
    with _urlopen_with_retry(req, timeout=30) as resp:
        payload = json.loads(resp.read())
    data = payload.get("data")
    errors = payload.get("errors")
    # Tolerate PARTIAL data: a field the PAT can't read (e.g. statusCheckRollup on a PRIVATE repo —
    # check runs are unreadable by ANY fine-grained-PAT scope, checks:read is App-only) comes back
    # as null with a FORBIDDEN error entry, but the rest of `data` is valid. Only raise when
    # there's no usable data at all. collect_open_prs fills the gap from workflow runs instead
    # (ci_state_from_runs, FU-063a). A hard/whole-query error (bad token, SAML) still raises.
    if errors and (data is None or strict):
        raise RuntimeError(errors)
    if errors:
        error_class = _classify_graphql_error(errors[0].get("message", ""))
        global _graphql_partial_total
        _graphql_partial_total[error_class] = _graphql_partial_total.get(error_class, 0) + 1
        print("graphql: partial data (%d field error(s), class=%s, e.g. %s) — continuing"
              % (len(errors), error_class, errors[0].get("message", "")), flush=True)
    return data


def gh_paged(path, key):
    """Yield items across pages (path must already contain a query string), each `id` at most once.

    The dedup is load-bearing, not hygiene (#153). These endpoints page by OFFSET over a list they
    sort NEWEST-FIRST, and the list GROWS while we walk it: a workflow run created between two page
    fetches shifts every older item one slot down, so the item that was last on page N comes back as
    the first item of page N+1 and is yielded TWICE in one poll. With ~460 runs/24h in this org
    (5 pages) and runs starting constantly, that fired in bursts — the duplicated run's two series
    were appended twice, and when its `updated_at` advanced between the two fetches while its
    status/conclusion labels did not, the second append was the SAME series with a DIFFERENT value.
    Prometheus drops those ("different value but same timestamp", `num_dropped=2..6` in its log) and
    PrometheusDuplicateTimestamps fired. Deduping here fixes every caller at the source, including
    the per-item accumulation in collect_open_prs that a later exposition-level dedup cannot repair.

    The mirror image is not fixable with offset paging: an insertion can also push an item ACROSS a
    boundary we already passed, so it is missed this poll. Harmless here — the next poll (120s) sees
    it, and every series is re-emitted from scratch each poll anyway."""
    seen = set()
    for page in range(1, 20):  # hard cap: 20 pages ≈ 2000 items, far beyond this org
        batch = gh(f"{path}&per_page=100&page={page}")
        items = batch[key] if key else batch
        for item in items:
            ident = item.get("id") if isinstance(item, dict) else None
            if ident is not None:
                if ident in seen:
                    continue
                seen.add(ident)
            yield item
        if len(items) < 100:
            return


def epoch(iso):
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def esc(value):
    return str(value).replace("\\", r"\\").replace('"', r"\"").replace("\n", r"\n")


def metric(name, labels, value):
    # Labels are emitted SORTED so that one series has exactly one textual form regardless of which
    # call site built the dict — that is what lets dedupe_exposition() key on the rendered
    # `name{labels}` prefix and have it mean "the same series" the way Prometheus means it (#153).
    inner = ",".join(f'{k}="{esc(v)}"' for k, v in sorted(labels.items()))
    return f"{name}{{{inner}}} {value}"


def dedupe_exposition(lines, count=True):
    """Collapse repeated samples of the same series, LAST WRITE WINS — the structural belt (#153).

    A series appearing twice in one exposition is exactly what Prometheus reports as "error on
    ingesting samples with different value but same timestamp": it drops them and the scrape loses
    data silently. No collector may cause that, so this pass makes it unrepresentable rather than
    relying on every present and future collector to be careful. The duplicate found in #153 was
    offset-pagination re-yield (fixed at its source in gh_paged); this catches the class.

    Line order is preserved EXACTLY — a repeat overwrites the first occurrence's slot rather than
    appending — so the published body keeps the shape Prometheus already ingests here, header lines
    ahead of the samples they describe. (A rebuild that regrouped by family would be a bigger,
    unnecessary behaviour change: collect_workflow_runs has always interleaved its two families and
    the scrape parser, which reads line by line, has always accepted it.) Identical header lines
    collapse to one, since some text parsers reject a second `# HELP` for a name. Counts what it
    collapsed into `_dupes`, which rides the exposition as a counter: if a new duplication path ever
    appears, this fixes the metrics AND says so, instead of hiding it. `count=False` skips the
    counter — for the cross-cycle carryover merge, where same-series overlap is expected."""
    global _dupes
    out, at, meta = [], {}, set()
    for line in lines:
        if line.startswith("#"):
            if line not in meta:
                meta.add(line)
                out.append(line)
            continue
        series = line.rsplit(" ", 1)[0]  # values never contain a space; label values are esc()aped
        if series in at:
            out[at[series]] = line
            if count:
                _dupes += 1
            continue
        at[series] = len(out)
        out.append(line)
    return out


def collect_workflow_runs(lines):
    global _first_successful_poll
    since = (datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    all_repos = [r for r in gh_paged(f"/orgs/{ORG}/repos?type=all", None) if not r["archived"]]
    repos = [r["name"] for r in all_repos]
    _repo_private.update({r["name"]: bool(r.get("private")) for r in all_repos})
    if _first_successful_poll:
        print("First poll: skipping job timings backfill to keep startup under 2m (homelab#648)", flush=True)
    lines += [
        "# TYPE github_workflow_run_updated_timestamp gauge",
        "# HELP github_workflow_run_updated_timestamp Last update (epoch s) of each workflow run in the window; conclusion/status ride as labels.",
        "# TYPE github_workflow_run_duration_seconds gauge",
        "# TYPE github_workflow_run_queued_since_timestamp gauge",
        "# HELP github_workflow_run_queued_since_timestamp Creation epoch of a run still waiting for a runner (status=queued ONLY) — queued-age = time() - this. Absent once the run starts, so the alert self-resolves (FU-150).",
        "# TYPE github_ci_job_queue_seconds gauge",
        "# HELP github_ci_job_queue_seconds Job-level queue time (created_at to started_at) per (repo, workflow, ci_job, run_id, run_attempt, runner_pool) — every attempt's jobs (filter=all), each execution once. Delta-only: one /jobs call per new completed run attempt.",
        "# TYPE github_ci_job_duration_seconds gauge",
        "# HELP github_ci_job_duration_seconds Job-level execution time (started_at to completed_at) per (repo, workflow, ci_job, run_id, run_attempt, runner_pool) — every attempt (filter=all), each execution once.",
        "# TYPE github_ci_job_completed_timestamp gauge",
        "# HELP github_ci_job_completed_timestamp Completion epoch of each finished job, with the runner that ran it (runner_name = the ARC runner POD name) and the job's conclusion — the rollout's ARC exercise evidence joins it to kube_pod_info's node (mgmt/scripts/mgmt-rollout-evidence.sh, FU-273). Same series budget as the timings: one per job in the window.",
        "# TYPE github_ci_runner_busy_jobs gauge",
        "# HELP github_ci_runner_busy_jobs In-progress CI jobs per runner pool at poll time (runs-on labels via the in-flight /jobs fetch). Capacity: proxmox-vm=2 slots (tofu/ci-runner.tf), arc maxRunners=4 (argocd/platform/arc-runners.yaml). arc/proxmox-vm always emit (0 is a reading); other pools only while busy.",
    ]
    _busy_pools.clear()
    for repo in repos:
        # created=>=<ts> — GitHub search qualifier, URL-encoded
        path = f"/repos/{ORG}/{repo}/actions/runs?created=%3E%3D{since}"
        for run in gh_paged(path, "workflow_runs"):
            labels = {
                "owner": ORG,
                "repo": repo,
                "workflow": run.get("name") or "",
                "branch": run.get("head_branch") or "",
                "event": run.get("event") or "",
                "number": run.get("run_number") or 0,
                "attempt": run.get("run_attempt") or 0,
                "id": run.get("id") or 0,
                "status": run.get("status") or "",
                "conclusion": run.get("conclusion") or "",
                "runner": _runner_class(repo, run),
            }
            lines += run_series(labels, run)
            if not _first_successful_poll:
                lines += collect_job_timings(repo, run)
    # Busy-slot gauge (ask-D instrument): counts accumulated by _runner_class over this cycle's
    # in-flight runs. Fixed-capacity pools emit 0 explicitly; collector failure keeps the family
    # absent (absent ≠ zero, same doctrine as every other family here).
    for pool in sorted(set(_BUSY_ALWAYS) | set(_busy_pools)):
        lines.append(metric("github_ci_runner_busy_jobs",
                            {"owner": ORG, "runner_pool": pool},
                            _busy_pools.get(pool, 0)))


def run_series(labels, run):
    """Every metric line for ONE workflow run — pure over the API object, so `--self-test` drives
    the queued-age arm against recorded runs instead of the network.

    The queued-age series (FU-150, the OURS half) exists because a run that cannot get a runner
    never FAILS: `GithubWorkflowRunFailed` needs a conclusion, so five hours of `queued` on
    2026-08-07 produced no alert at all, and on 2026-08-11 a node's route loss starved the same
    queue with the ARC listener alive and scaling (which is why the listener-zero signal FU-150
    originally proposed was dropped for this one — see the two incidents under docs/incidents/).
    It is a TIMESTAMP, not a precomputed age, so PromQL's `time() - x` stays correct between the
    120s polls instead of aging in 2-minute steps; and it is emitted only while the run is
    waiting, so the series simply disappears at pickup and the alert self-resolves — the same
    shape as github_pull_request_reviews_recent.

    `status` is matched EXACTLY against "queued" = waiting for a runner. The other pre-start
    statuses are deliberately excluded: `waiting`/`requested` are approval gates and `pending` is
    a concurrency group (docs/ci.md §Concurrency — homelab's own master runs queue serially by
    design). Those are policy waits, not "CI cannot dispatch", and alerting on them would ring on
    a healthy queue.

    Bounded by RUN_WINDOW_HOURS like every other run series: a run queued longer than the window
    (24h) falls out of the poll, its series disappears, and the alert RESOLVES while CI is still
    dead. Left that way deliberately — it will have been ringing for a day by then, and widening
    the window multiplies the cardinality of every run family to cover a case neither incident
    came near (the longest recorded wait is ~11h, 2026-08-06)."""
    updated = epoch(run["updated_at"])
    out = [metric("github_workflow_run_updated_timestamp", labels, updated)]
    started = run.get("run_started_at")
    if started:
        out.append(metric("github_workflow_run_duration_seconds", labels, updated - epoch(started)))
    if (run.get("status") or "") == "queued" and run.get("created_at"):
        # created_at, never run_started_at: GitHub sets run_started_at = created_at on every run
        # in this org (verified over 100 runs, 2026-08-11 — all deltas 0), so it says nothing
        # about pickup. The queue starts when the run is created.
        out.append(metric("github_workflow_run_queued_since_timestamp", labels,
                          epoch(run["created_at"])))
    return out


def _pool_of(labs):
    """Runner POOL from a job's runs-on label set — finer than _runner_class's hosted/self-hosted
    split: the pool is the capacity unit (the ask-D instrument, python golden-path proposal
    2026-09-02 — queue time and busy slots must split arc vs proxmox-vm before any ci-runner-02
    decision). Closed value set to keep cardinality fixed."""
    labs = [str(x).lower() for x in (labs or [])]
    if any("proxmox-vm" in x for x in labs):
        return "proxmox-vm"
    if any("homelab-ephemeral" in x for x in labs):
        return "arc"
    if any("self-hosted" in x or "homelab" in x for x in labs):
        return "self-hosted-other"
    if labs:
        return "hosted"
    return "unknown"


# Poll-scoped in-progress job counts per pool. Reset by collect_workflow_runs each cycle, filled
# as a side effect of _runner_class's in-flight /jobs fetches — zero additional API calls. Pools
# with fixed self-hosted capacity always emit (0 is a real reading); others only when busy. A
# failed per-run jobs probe undercounts rather than guesses (rule #6).
_busy_pools = {}
_BUSY_ALWAYS = ("arc", "proxmox-vm")


def _runner_class(repo, run):
    """hosted | self-hosted | mixed | unknown — from the run's job runner labels (the runs API
    itself carries nothing). Memoized for completed runs; a failed probe returns unknown rather
    than a guess (rule #6). Side effect: counts in-progress jobs into _busy_pools (the busy-slot
    gauge rides the same fetch)."""
    rid = run.get("id")
    done = (run.get("status") == "completed")
    if rid in _run_runner and done:
        return _run_runner[rid]
    try:
        jobs = gh(f"/repos/{ORG}/{repo}/actions/runs/{rid}/jobs?per_page=100").get("jobs") or []
        kinds = set()
        for j in jobs:
            labs = [str(x).lower() for x in (j.get("labels") or [])]
            if (j.get("status") or "") == "in_progress":
                pool = _pool_of(labs)
                _busy_pools[pool] = _busy_pools.get(pool, 0) + 1
            if any("self-hosted" in x or "homelab" in x for x in labs):
                kinds.add("self-hosted")
            elif labs:
                kinds.add("hosted")
        cls = "unknown" if not kinds else ("mixed" if len(kinds) > 1 else kinds.pop())
    except Exception:
        return _run_runner.get(rid, "unknown")
    if done:
        _run_runner[rid] = cls
    return cls


def collect_job_timings(repo, run):
    """Emit job-level queue and duration metrics for a completed run (delta-only API call).

    Returns lines to be added to the exposition. Caches computed lines and re-emits them on every
    poll while the run is in the window, so job-level series stay visible across scrapes.
    One API call per new completed run attempt, ~dozens/day. Job timings: queue_seconds (created_at to
    started_at) and duration_seconds (started_at to completed_at). Emits per (repo, workflow,
    job_name, run_id, run_attempt) to support load analysis across runs (run_id disambiguates multiple runs
    of the same workflow in the window).

    Every ATTEMPT's jobs, not just the latest (FU-283): `/runs/{id}/jobs` defaults to
    filter=latest, so a job whose attempt was re-run before this poll saw the run completed was
    never emitted — runner lh5df's failed attempt-2 job (homelab run 48351943848, 2026-12-09) left
    no completion series, and the stuck pod went unseen by ArcRunnerAliveAfterJobDone. filter=all
    lists every attempt in the same one call; the `run_attempt` label keeps the attempts' series
    apart. A partial re-run ("re-run failed jobs") COPIES the jobs it did not re-run into the new
    attempt — new job id, same runner and identical timestamps (oracle-fleet run 44942917578) —
    so a copy is dropped and the original execution (lowest attempt) counted once."""
    lines = []
    rid = run.get("id")
    done = (run.get("status") == "completed")
    if not rid:
        return lines
    if not done:
        # A re-run in progress keeps the earlier attempts' series (the stuck-runner alert joins
        # on them) until the new attempt completes and the run is re-fetched.
        return _job_timings.get(rid, lines)
    attempt = run.get("run_attempt") or 0
    if _jobs_fetched.get(rid) == attempt:
        return _job_timings.get(rid, lines)
    try:
        jobs = gh(f"/repos/{ORG}/{repo}/actions/runs/{rid}/jobs?per_page=100&filter=all").get("jobs") or []
        seen = set()
        for job in sorted(jobs, key=lambda j: j.get("run_attempt") or 0):
            job_name = job.get("name") or ""
            created_at = job.get("created_at")
            started_at = job.get("started_at")
            completed_at = job.get("completed_at")
            if not (job_name and created_at and started_at and completed_at):
                continue
            execution = (job_name, job.get("runner_name") or "", started_at, completed_at)
            if execution in seen:
                continue  # a partial re-run's copy of an earlier attempt's job (docstring)
            seen.add(execution)
            labels = {
                "owner": ORG,
                "repo": repo,
                "workflow": run.get("name") or "",
                # `ci_job`, never `job`: Prometheus owns the `job` label (the scrape job) and renames a
                # target's own to `exported_job`, so a query on job="ci" silently read the scrape job
                # (the box's rollout evidence grouped by it — second jail's harvest, 2026-11-01).
                "ci_job": job_name,
                "run_id": rid,
                "run_attempt": job.get("run_attempt") or attempt,
                "runner_pool": _pool_of(job.get("labels")),
            }
            queue_seconds = epoch(started_at) - epoch(created_at)
            duration_seconds = epoch(completed_at) - epoch(started_at)
            lines.append(metric("github_ci_job_queue_seconds", labels, queue_seconds))
            lines.append(metric("github_ci_job_duration_seconds", labels, duration_seconds))
            # FU-273: WHICH runner ran it and how it ended — the only place a finished ARC job's
            # outcome survives its runner pod (deleted seconds after the job; kube-state-metrics
            # saw 6 of ~100 such terminations in 6 h). No extra API call: same /jobs response.
            if job.get("runner_name"):
                lines.append(metric("github_ci_job_completed_timestamp",
                                    {**labels, "runner_name": job["runner_name"],
                                     "conclusion": job.get("conclusion") or ""},
                                    epoch(completed_at)))
        _job_timings[rid] = lines
        _jobs_fetched[rid] = attempt
    except Exception:
        # failed to fetch jobs for this run; will retry if run re-appears in window. A failed
        # re-fetch for a NEW attempt keeps the previous attempt's lines meanwhile.
        return _job_timings.get(rid, [])
    return lines


def ci_state_from_runs(repo, sha):
    """CI state for a head SHA from workflow-run conclusions — the PRIVATE-repo path (FU-063a).

    Returns (state, max_run_attempt) — the second element is the highest run_attempt across
    all latest-per-(workflow,event) runs, used by the ci-red edge dedup (homelab#1108) so a
    rerun (same head_sha, new attempt) re-rings the doorbell.

    statusCheckRollup aggregates CHECK RUNS, and no fine-grained-PAT scope can read those on a
    private repo (`checks:read` is App-only; GitHub Actions reports check runs, never commit
    statuses — verified 2026-07-16). `/actions/runs?head_sha=` rides the PAT's existing
    Actions:read instead. Approximates the rollup: latest attempt per (workflow, event);
    anything unfinished → pending, any failure-ish conclusion → failure, all green-ish (≥1) →
    success, no runs → none (also the value for non-Actions CI, same degradation as before)."""
    if not sha:
        return ("none", 0)  # empty head_sha= would return ALL runs, not none
    runs = gh(f"/repos/{ORG}/{repo}/actions/runs?head_sha={sha}&per_page=100").get("workflow_runs") or []
    latest = {}
    max_attempt = 0
    for run in runs:
        key = (run.get("workflow_id"), run.get("event"))
        rank = (run.get("run_number") or 0, run.get("run_attempt") or 0)
        if key not in latest or rank > latest[key][0]:
            latest[key] = (rank, run)
        max_attempt = max(max_attempt, run.get("run_attempt") or 0)
    if not latest:
        return ("none", max_attempt)
    conclusions = []
    for _, run in latest.values():
        if run.get("status") != "completed":
            return ("pending", max_attempt)
        conclusions.append(run.get("conclusion") or "")
    if any(c in ("failure", "timed_out", "startup_failure", "cancelled", "action_required") for c in conclusions):
        return ("failure", max_attempt)
    if all(c in ("success", "neutral", "skipped") for c in conclusions):
        return ("success", max_attempt)
    return ("error", max_attempt)  # stale / unknown mixtures — visible rather than falsely green


def newest_nonmerge_commit_at_rest(repo, number):
    """Newest non-merge commit date for a PR via REST — the fallback where GraphQL commit objects
    FORBIDDEN-null for this fine-grained PAT (found live 2026-07-21 on PUBLIC oracle-fleet#60:
    the 2026-07-12 "commits node nulls" quirk is a GraphQL-only restriction, not private-only —
    REST /pulls/{n}/commits reads fine with the same token). Called lazily, only for a
    changes_requested PR whose GraphQL dates came back empty — one REST call per such PR per
    poll, a rare state. Returns "" on any doubt (>=100 commits could hide the newest on page 1;
    the fast path then stays off and the */15 CronWorkflow backstop owns the re-review)."""
    try:
        commits = gh(f"/repos/{ORG}/{repo}/pulls/{number}/commits?per_page=100")
        if not isinstance(commits, list) or len(commits) >= 100:
            return ""
        return max(
            ((c.get("commit") or {}).get("committer") or {}).get("date") or ""
            for c in commits
            if not ((c.get("commit") or {}).get("message") or "").startswith("Merge branch ")
        ) if commits else ""
    except Exception:
        return ""


def stack_loop_ns(repo):
    """repo → {"stack", "loop_ns"} when it belongs to a stack of stacks.json, else None (FU-100).
    stacks.json is cached STACKS_TTL seconds; a failed refresh keeps the last-good map and
    retries next TTL (stale beats absent — membership changes are rare, and the */15 per-stack
    cron backstops any routing miss). Poll-loop-only caller, so no lock needed."""
    if not STACKS_URL:
        return None
    now = time.monotonic()
    if _stacks_cache["at"] is None or now - _stacks_cache["at"] >= STACKS_TTL:
        _stacks_cache["at"] = now  # even on failure — never hammer the fetch inside one TTL
        try:
            req = urllib.request.Request(
                STACKS_URL, headers={"User-Agent": "homelab-github-exporter"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.load(resp)
            _stacks_cache["map"] = {
                r: {"stack": s["name"], "loop_ns": f"{s['name']}-agents"}
                for s in data.get("stacks", [])
                for r in s.get("repos", [])
            }
            _stacks_cache["stack_of"] = {
                r: s["name"] for s in data.get("stacks", []) for r in s.get("repos", [])
            }
        except Exception as exc:
            print(f"stacks.json refresh FAILED (per-stack review routing degraded to the "
                  f"global path): {exc}", flush=True)
    return _stacks_cache["map"].get(repo)


def stack_of(repo):
    """repo → stack name for ANY stack in stacks.json ("unknown" if absent).

    Rides stack_loop_ns' TTL-cached fetch — one stacks.json read serves both. "unknown" is
    deliberate: a repo the mirror doesn't know is honestly unattributed rather than silently
    folded into some other stack's convergence number."""
    stack_loop_ns(repo)  # refreshes both maps under the shared TTL
    return _stacks_cache["stack_of"].get(repo, "unknown")


def maybe_dispatch_cired(repo, number, head_sha, *, ci_state, armed, draft, labels, run_attempt=0):
    """FU-115 red edge-trigger (MP-T12): POST a /coordinate doorbell when an ARMED agent PR is
    CI-RED, so the coordinate scan's ci-red clause dispatches a fix round near-instant instead of
    only on the */10 poll — the symmetric twin of the green review edge. Deduped per
    (repo, number, head_sha, run_attempt): ONE wake per red (commit, attempt). A rerun (same
    head_sha, new run_attempt) re-rings the doorbell (homelab#1108). A no-op fix round pushes NO
    commit → same head_sha → no re-wake unless CI is re-run (the content-basis the old 4h
    `updatedAt` timer lacked, which reset on the no-op's own comment). The scan owns the attempt
    cap → agent/arbitrate; this only decides WHEN to look. Label exclusions mirror the ci-red scan
    predicate. Best-effort — the */10 cron is the backstop; a restart re-POSTs a still-red head,
    which the scan's attempt-count dedups anyway."""
    if not COORDINATE_WEBHOOK_URL:
        return
    red = (
        ci_state == "failure"
        and armed
        and not draft
        and not ({"agent/error", "agent/arbitrate", "major", "major/awaiting-human", "automerge"}
                 & set(labels))
    )
    if not red or not head_sha:
        return
    key = (repo, str(number), head_sha, run_attempt)
    if key in _cired_dispatched:
        return
    payload = {"repo": repo, "number": str(number), "head_sha": head_sha}
    pair = stack_loop_ns(repo)   # a stack repo → {stack, loop_ns} so it routes to the per-stack coordinate
    if pair:
        payload.update(pair)
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            COORDINATE_WEBHOOK_URL, data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        _cired_dispatched.add(key)
        print(f"cired-edge: POST /coordinate for {repo}#{number} @ {head_sha[:8]} (CI red, attempt {run_attempt})", flush=True)
    except Exception as e:
        print(f"cired-edge: POST failed for {repo}#{number}: {e}", flush=True)


def maybe_dispatch_conflict(repo, number, head_sha, *, review_decision, labels):
    """FU-144 conflict edge-trigger: POST a /coordinate doorbell when an open agent PR carries
    `merge-conflict`, so the scan's merge-conflict clause dispatches a resolution round instead of
    waiting out the */30 cron (PR#275 did exactly that on 2026-08-11).

    The row for this transition in docs/agents/workflow.md §Triggers promised an "exporter
    piggyback" from the day the table was written and it was never built — the label was already
    in this poll's `label_names`, but nothing read it. So this is the missing emitter, not a
    payload edit; every other in-repo emitter already carries {stack, loop_ns}.

    `update-pr-branch` is the actor that applies the label and it is GitHub-hosted BY DESIGN (the
    merge path must not depend on the self-hosted tier being awake), so it cannot curl the
    in-cluster webhook itself — the piggyback is the belt for exactly that off-cluster class.
    Latency becomes ≤ one poll (120 s) instead of ≤30 min.

    Predicate mirrors the scan's merge-conflict clause (coordinator-scan.sh, the `merge-conflict`
    unit loop) label for label: the label present, `agent/error`/`agent/arbitrate` absent (the
    human-first breaker and the arbitration park), and reviewDecision ≠ CHANGES_REQUESTED (that PR
    belongs to the changes-requested clause, which resolves the conflict as part of its round).
    Deliberately NOT filtered on armed/draft, because the scan's clause is not either — the
    doorbell may over-approximate (a false wake costs a scan, never an LLM tick) but a wake the
    scan then ignores as out-of-predicate is pure waste.

    Deduped per (repo, number, head_sha) like the red edge: one wake per conflicted head, so a
    resolution round that pushes nothing cannot re-wake itself, while a genuine new head that is
    STILL conflicted rings again. Best-effort — the */30 cron stays the backstop; a pod restart
    re-POSTs a still-conflicted head, which the scan's own predicate re-judges anyway."""
    if not COORDINATE_WEBHOOK_URL:
        return
    conflicted = (
        "merge-conflict" in labels
        and not ({"agent/error", "agent/arbitrate"} & set(labels))
        and review_decision != "changes_requested"
    )
    if not conflicted or not head_sha:
        return
    key = (repo, str(number), head_sha)
    if key in _conflict_dispatched:
        return
    payload = {"repo": repo, "number": str(number), "head_sha": head_sha}
    # FU-144: a stack repo's POST carries {stack, loop_ns} so the coordinator Sensor's
    # per-stack trigger scans INSIDE <loop_ns> — a plain {repo} POST takes the global trigger,
    # which SKIPS graduated stacks entirely and would leave the wake doing nothing at all (the
    # `coordinate-now` sting, workflow.md §Triggers ⚠). A failed/absent lookup fails SOFT to the
    # plain payload = today's behaviour, i.e. the cron backstop.
    pair = stack_loop_ns(repo)
    if pair:
        payload.update(pair)
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            COORDINATE_WEBHOOK_URL, data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        _conflict_dispatched.add(key)
        print(f"conflict-edge: POST /coordinate for {repo}#{number} @ {head_sha[:8]}"
              f"{' (loop_ns ' + pair['loop_ns'] + ')' if pair else ''}", flush=True)
    except Exception as e:
        print(f"conflict-edge: POST failed for {repo}#{number}: {e}", flush=True)


def maybe_dispatch_sentinel(repo, number, head_sha):
    """homelab#650 head-changed edge: POST /sentinel — a new endpoint on the same agent-loop
    EventSource the other dispatchers piggyback on — so the iac-sentinel WorkflowTemplate
    evaluates a NEW head near-instant instead of riding out the cron tick. With `ci` down to ~1m
    post-minRunners, that tick (*/5, interim */2 operator-direct 2026-08-19) became the BINDING
    merge wait on every push in a sentinel-covered repo — the exact "a status the cron services
    is a defect with an id" case (workflow.md §Triggers, ALL EVENTS HAVE DOORBELLS).

    Scoped to SENTINEL_REPOS — the tofu `protected_repos` four that actually carry the required
    `iac-sentinel` status check — so a repo whose merge wait doesn't depend on the check never
    wakes the Sensor. Repo-dumb WITHIN that set per the issue's own payload shape: no
    {stack, loop_ns} lookup, because the sentinel Sensor scores one head directly rather than
    routing into an agent loop namespace the way /coordinate and /review do.

    Deduped per (repo, number, head_sha), the same shape as the conflict/red edges: the key
    ALREADY encodes the head, so a genuinely new head is unconditionally a new key and rings —
    including a brand-new PR's first observed head (nothing to diff against, and the issue's own
    worked example: the sentinel status is what that PR's merge wait blocks on, so under-ringing
    here strands the PR, not just adds noise). A false/duplicate wake costs one ~20s evaluation —
    over-approximation is explicitly fine (the issue's own acceptance framing); best-effort, same
    contract as every sibling dispatcher — a POST failure never disturbs the metrics poll, and the
    cron backstop (dropping back to */15 once this edge is proven) owns the miss."""
    if not SENTINEL_WEBHOOK_URL or repo not in SENTINEL_REPOS or not head_sha:
        return
    key = (repo, str(number), head_sha)
    if key in _sentinel_dispatched:
        return
    payload = {"repo": repo, "pr": number, "head": head_sha}
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            SENTINEL_WEBHOOK_URL, data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        _sentinel_dispatched.add(key)
        print(f"sentinel-edge: POST /sentinel for {repo}#{number} @ {head_sha[:8]}", flush=True)
    except Exception as e:
        print(f"sentinel-edge: POST failed for {repo}#{number}: {e}", flush=True)


def maybe_dispatch_behind(repo, number, head_sha, *, merge_state, ci_state, armed):
    """ADR-111 updater edge (homelab#743): POST /update-pr when an ARMED, green PR sits BEHIND
    master, so the in-cluster updater (agents/update-pr-branch.sh, #742) brings it current
    near-instantly — the edge whose GitHub-hosted predecessor effectively WAS its own cron
    (91–96% of runs, ~4,800 hosted min/mo, #698).

    Predicate: armed ∧ BEHIND ∧ green-or-checkless. Deliberately NARROWER than the updater's own
    main pick (which has NO green gate — the 2026-07-10 wedge lesson): the edge serves the common
    case, and a red-behind PR (a base-side CI fix landing) is the */15 cron backstop's within one
    tick. Checkless ("none") rings — over-approximation is explicitly fine, the updater re-derives
    the FULL predicate (incl. the CR∧BEHIND unstrand gate) with the App token before acting, so a
    false wake costs one pr-list read, never a bad update. NB the exporter PAT's null-commit-dates
    limitation (the reason the review edge stays off on private repos) does NOT bite here — this
    predicate reads no commit objects; the commit-reading unstrand gate runs in the updater
    itself under the App token.

    Payload is repo-dumb ({repo}, + number/head for the log): this doorbell wakes the CENTRAL
    updater in agent-coordinator, not a stack loop, so no {stack, loop_ns} lookup. Deduped per
    (repo, number, head_sha) — an update CHANGES the head (merge commit), so a PR that falls
    behind again re-rings on its new head, while a serviced-or-failed ring never repeats on the
    same head (the cron retries). Best-effort, sibling contract: a POST failure never disturbs
    the metrics poll."""
    if not UPDATE_PR_WEBHOOK_URL or not head_sha:
        return
    if not (armed and merge_state == "BEHIND" and ci_state in ("success", "none")):
        return
    key = (repo, str(number), head_sha)
    if key in _behind_dispatched:
        return
    payload = {"repo": repo, "number": str(number), "head_sha": head_sha}
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            UPDATE_PR_WEBHOOK_URL, data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        _behind_dispatched.add(key)
        print(f"behind-edge: POST /update-pr for {repo}#{number} @ {head_sha[:8]}", flush=True)
    except Exception as e:
        print(f"behind-edge: POST failed for {repo}#{number}: {e}", flush=True)


def maybe_dispatch_stamp(repo, number, head_sha, *, labels):
    """ADR-170 (MP-T15) stamp edge: POST /automerge-stamp when a head not seen before appears on a
    PR in the mechanical lane — labelled `automerge` AND `dependencies`, not `major` — so the
    in-cluster stamp (agents/automerge-stamp.sh) approves it within a poll instead of the */15
    cron.

    A DOORBELL, never a verdict: the payload is {repo} (number/head ride along for the log), and
    the predicate here is the LANE only. Who authored the PR, whether a revert restores, whether
    the head is already approved — the script re-derives all of it from GitHub with the reviewer
    token, so an over-ring costs one pr-list read and can never earn an approval. Deduped per
    (repo, number, head_sha): a new push re-rings (its approval was dismissed with the old head),
    a quiet poll stays quiet. Best-effort, sibling contract: a POST failure never disturbs the
    metrics poll, and is NOT remembered, so the next poll retries."""
    if not STAMP_WEBHOOK_URL or not head_sha:
        return
    if not ("automerge" in labels and "dependencies" in labels and "major" not in labels):
        return
    key = (repo, str(number), head_sha)
    if key in _stamp_dispatched:
        return
    payload = {"repo": repo, "number": str(number), "head_sha": head_sha}
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            STAMP_WEBHOOK_URL, data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        _stamp_dispatched.add(key)
        print(f"stamp-edge: POST /automerge-stamp for {repo}#{number} @ {head_sha[:8]}", flush=True)
    except Exception as e:
        print(f"stamp-edge: POST failed for {repo}#{number}: {e}", flush=True)


def maybe_dispatch_merged(repo, vanished):
    """ADR-106 (6) merge doorbell: a MERGE previously woke nothing anywhere — reviewer rings at
    verdict, the ride at its own exit, but auto-merge completes minutes later and the
    merged-closeout/goal chain then waited out the cron (the v1.1 spike's finding 6 named the
    sibling platform repos, where this was the ONLY missing edge; the gap was in fact
    fleet-wide). The poll sees OPEN PRs, so the edge is a DISAPPEARANCE diff: a number gone from
    the repo's open set is read once via REST (`merged` is authoritative; closed-unmerged rings
    nothing and is remembered), and a merge POSTs /coordinate with the stack pair so the
    stack's own loop takes it. In-memory prev-set: a pod restart forgets one window and misses
    merges during the outage — the cron backstop owns those, same best-effort contract as the
    sibling dispatchers; over-ringing is legal (a doorbell costs a scan, and the receiver-side
    collapse absorbs bursts). Returns the numbers it could NOT settle (failed read or failed
    POST) so the caller folds them back into the tracked set and they re-diff next poll —
    without that, one transient hiccup dropped the edge FOREVER (bot review, PR#396: the
    edge-triggered diff has no natural retry, unlike the level-triggered siblings)."""
    unresolved = set()
    if not COORDINATE_WEBHOOK_URL or not vanished:
        return unresolved
    for number in vanished:
        key = (repo, str(number))
        if key in _merged_rung:
            continue
        try:
            pr = gh(f"/repos/{ORG}/{repo}/pulls/{number}")
        except Exception as e:
            print(f"merge-edge: read failed for {repo}#{number}: {e} — retrying next poll", flush=True)
            unresolved.add(number)
            continue
        if not (pr or {}).get("merged"):
            _merged_rung.add(key)  # closed without merging: settled, never re-read
            continue
        payload = {"repo": repo, "number": str(number),
                   "merged_sha": (pr.get("merge_commit_sha") or "")}
        pair = stack_loop_ns(repo)
        if pair:
            payload.update(pair)
        body = json.dumps(payload).encode()
        try:
            req = urllib.request.Request(
                COORDINATE_WEBHOOK_URL, data=body,
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
            _merged_rung.add(key)
            print(f"merge-edge: POST /coordinate for merged {repo}#{number}"
                  f"{' (loop_ns ' + pair['loop_ns'] + ')' if pair else ''}", flush=True)
        except Exception as e:
            print(f"merge-edge: POST failed for {repo}#{number}: {e} — retrying next poll", flush=True)
            unresolved.add(number)
    return unresolved


def queued_dispatchable(labels):
    """The scan's queued-dispatch clause (coordinator-scan.sh, the `queued` derivation), label for
    label: agent/queued ∧ ¬direction-change ∧ ¬agent/error. The doorbell mirrors it so
    a wake the scan then ignores as out-of-predicate is pure waste (#459) — the same doctrine
    maybe_dispatch_conflict documents for its clause. `agent-fix` is no longer part of the JOIN
    (ADR-122 (2), S8 #1432) — changed together with coordinator-scan.sh's `queued` derivation."""
    return ("agent/queued" in labels
            and "direction-change" not in labels and "agent/error" not in labels)


def maybe_dispatch_queued(repo, currently):
    """#459 label-transition doorbell: an issue newly carrying `agent/queued` is the
    ONE loop transition with no emitter. The ⚑ ALL EVENTS HAVE DOORBELLS table promised an
    "exporter piggyback" for "issue gains agent/queued" and never built one, so a human directly
    applying the labels (sleep-tracking#121; homelab#478/479/491) sat unrung until the */30
    per-stack cron backstop picked it up — the AgentDispatchCronWoken alert (the label is already
    in this poll's walk; nothing read it, the FU-144 row's exact shape).

    The edge is an APPEARANCE diff over `currently` — the dispatchable-queued issue numbers seen
    this poll (see queued_dispatchable). An issue newly present is the moment the scan CAN
    dispatch it: ring then. Staying queued does not re-ring (a scan dispatch applies
    agent/in-progress and the issue leaves the set); a genuine re-queue re-appears and rings
    again. Repo-dumb payload per the post-FU-144 emitter doctrine (workflow.md §Triggers ⚠
    block — new emitters prefer `{repo}` over learning stack mechanics): a plain {repo} POST
    wakes the global scan, whose receiver-side fan-out resolves repo → {stack, loop_ns} and
    re-rings the stack's own loop. The exporter's OLDER dispatchers predate that fan-out and
    carry the pair themselves; this one follows the current guidance.

    Failed POSTs stay OUT of the prev-set so they re-appear as new next poll — the appearance
    edge has no natural retry (the merged-edge lesson, bot review PR#396). A pod restart
    re-rings everything still queued, which is correct: those issues are genuinely still
    waiting. Best-effort — the */30 cron backstop owns misses (and a repo overflowing the
    GraphQL first:50 agent-issue window)."""
    unresolved = set()
    if not COORDINATE_WEBHOOK_URL or not currently:
        _queued_prev[repo] = currently
        return unresolved
    newly = currently - _queued_prev.get(repo, set())
    if newly:
        for number in sorted(newly):
            payload = {"repo": repo, "number": str(number)}
            body = json.dumps(payload).encode()
            try:
                req = urllib.request.Request(
                    COORDINATE_WEBHOOK_URL, data=body,
                    headers={"Content-Type": "application/json"}, method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    resp.read()
                print(f"queued-edge: POST /coordinate for {repo}#{number}", flush=True)
            except Exception as e:
                print(f"queued-edge: POST failed for {repo}#{number}: {e} — retrying next poll",
                      flush=True)
                unresolved.add(number)
    _queued_prev[repo] = currently - unresolved
    return unresolved


def maybe_dispatch_review(repo, number, head_sha, *, ci_state, review_decision, armed, draft,
                          labels, newest_commit_at="", newest_review_at="", bot_approved_at=""):
    """ADR-093 review edge-trigger: POST a reviewable PR to the Argo Events webhook so a review
    Workflow fires now, instead of waiting up to 5 min for the review-reflex CronJob's poll. The
    reviewable predicate mirrors review-reflex.sh (armed ∧ green ∧ (review_required ∨
    reviewable_again), skipping the mechanical `automerge` dep lane and any `agent/error`
    circuit-breaker). Deduped per (repo, number, head_sha) for this process lifetime — one POST per
    reviewable head; a restart re-POSTs a still-reviewable PR, which is correct (it genuinely needs
    a review), and the review Workflow's deterministic name + reviewer-session.sh's STEP-0
    self-guard backstop any in-flight race. Best-effort: a webhook failure never disturbs the
    metrics poll (the CronJob is the backstop)."""
    if not REVIEW_WEBHOOK_URL:
        return
    # review_required = fresh PR; changes_requested = a re-review round ONLY once the worker has
    # pushed new content after the verdict (dismiss-stale dismisses approvals, not change-requests,
    # so reviewDecision stays CHANGES_REQUESTED forever). That "new content landed" check is
    # review-reflex.sh's `reviewable_again` (newest NON-MERGE commit > newest verdict) and it must
    # live HERE, not be delegated to the reviewer's STEP-0 guard: on 2026-07-21 (oracle-fleet#60)
    # this poll re-POSTed a head one cycle after its CHANGES_REQUESTED verdict landed (restart at
    # 16:10 had emptied the dedup set), STEP-0 correctly refused — and its agent/error label then
    # froze the PR's own FIX round for 5 h behind the human-first breaker. Private repos
    # FORBIDDEN-null the commit objects → newest_commit_at is "" → the changes_requested fast path
    # stays off there and the review-reflex CronJob (App token, full visibility) owns re-reviews.
    reviewable_again = bool(newest_commit_at) and newest_commit_at > newest_review_at
    # bot_approved_head, mirroring review-reflex.sh / MP-T08: a codeowner-gated PR snaps BACK to
    # review_required after the bot approves (the human's approval is what's pending) — POSTing it
    # re-reviews an already-approved head, whose STEP-0 refusal latches agent/error on a PR that's
    # merely parked on a human (found live 2026-07-21, oracle-fleet#60, ~2 min after the verdict).
    # Fail CLOSED when a bot approval exists but commit dates are unreadable: the backstop
    # CronWorkflow (App token, full visibility) owns any genuinely-new head.
    bot_approved_head = bool(bot_approved_at) and (
        not newest_commit_at or bot_approved_at > newest_commit_at)
    reviewable = (
        ci_state == "success"
        and ((review_decision == "review_required" and not bot_approved_head)
             or (review_decision == "changes_requested" and reviewable_again))
        and armed
        and not draft
        and "automerge" not in labels
        and "agent/error" not in labels
        and "agent/blocked" not in labels
    )
    if not reviewable or not head_sha:
        return
    key = (repo, str(number), head_sha)
    if key in _review_dispatched:
        return
    payload = {"repo": repo, "number": str(number), "head_sha": head_sha}
    # FU-100: a stack repo's event carries {stack, loop_ns} so the review Sensor's per-stack
    # trigger routes it INTO <loop_ns>; plain payloads take the global trigger alone (which
    # defers graduated repos to their */15 cron — the belt when this lookup degrades).
    pair = stack_loop_ns(repo)
    if pair:
        payload.update(pair)
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            REVIEW_WEBHOOK_URL, data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
        _review_dispatched.add(key)
        print(f"review dispatch: {repo}#{number} @{head_sha[:8]} → webhook"
              f"{' (loop_ns ' + pair['loop_ns'] + ')' if pair else ''}", flush=True)
    except Exception as exc:
        print(f"review dispatch FAILED for {repo}#{number}: {exc}", flush=True)


# ADR-102 goal registry (#209): the goal issues themselves (body carries the `Budget:` line) plus a
# FLAT per-repo issue list with native `parent` edges — the descendant walk is then a fixpoint in
# python, exactly as coordinator-scan.sh and the launcher's budget gate do it over their one fetch.
# Deliberately NOT nested subIssues: goals×depth×breadth blows past GraphQL's 500k node ceiling,
# while flat costs (repos × GOAL_ISSUE_WINDOW) nodes and answers the same question.
_GOAL_FIELDS = """
        goalIssues: issues(labels:["task/goal"], states:[OPEN,CLOSED], first:$goals,
                           orderBy:{field:UPDATED_AT, direction:DESC}) {
          nodes { number title state stateReason closedAt body
                  labels(first:20){ nodes { name } }
                  comments { totalCount } }
        }
        issueTree: issues(states:[OPEN,CLOSED], first:$issues,
                          orderBy:{field:UPDATED_AT, direction:DESC}) {
          pageInfo { hasNextPage }
          nodes { number state createdAt closedAt parent { number } }
        }
"""

_PR_QUERY = """
query($org:String!, $cursor:String, $goals:Int!, $issues:Int!) {
  organization(login:$org) {
    repositories(first:__PAGE__, after:$cursor, orderBy:{field:NAME, direction:ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name isPrivate
        agentIssues: issues(states:OPEN, first:50,
                            labels:["agent/queued","agent/in-progress","agent/blocked","agent/error"]) {
          nodes { number labels(first:10){ nodes { name } } }
        }
__GOAL_FIELDS__
        pullRequests(states:OPEN, first:40) {
          nodes {
            number isDraft createdAt updatedAt reviewDecision baseRefName headRefName mergeStateStatus
            labels(first:15){ nodes { name } }
            reviews(last:10){ nodes { author { login } state submittedAt } }
            headRefOid
            autoMergeRequest { enabledAt }
            commits(last:5){ nodes { commit { committedDate messageHeadline statusCheckRollup { state } } } }
          }
        }
      }
    }
  }
}
"""

# The goal fields ride their OWN request, never the LOAD-BEARING PR walk (2026-09-25). Combined,
# the per-repo issueTree (first:$issues OPEN+CLOSED, `parent` per node) pushed the one query past
# GitHub's per-query resource ceiling once the first Renovate wave added ~20 open PRs: 705 field
# errors per poll, `pullRequests.nodes.*.number` among them — the whole github_pull_request_*
# family went absent (GithubExporterPartialData) and the review edge went dark. Split, each walk
# returned 0 errors on the same org. A goal-walk failure now costs only the goal panel: a
# validation rejection (schema surface) latches `goal_query_supported=0` for this process, a
# transient one skips this poll's goal trees (absent ≠ zero).
_PR_QUERY_BASE = (_PR_QUERY.replace("__GOAL_FIELDS__", "").replace(", $goals:Int!, $issues:Int!", "")
                  .replace("__PAGE__", str(PR_WALK_REPOS_PER_PAGE)))
_GOAL_QUERY = """
query($org:String!, $cursor:String, $goals:Int!, $issues:Int!) {
  organization(login:$org) {
    repositories(first:50, after:$cursor, orderBy:{field:PUSHED_AT, direction:DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name
""" + _GOAL_FIELDS + """
      }
    }
  }
}
"""
_goal_fields_ok = True
_TRANSIENT_GRAPHQL = ("rate limit", "rate_limit", "ratelimit", "timeout", "timed out",
                      "temporarily", "try again", "internal error", "service unavailable",
                      "was submitted too quickly", "loading")


def is_transient_graphql_error(exc):
    """True when a GraphQL error says "not now" rather than "not ever".

    Only the second kind may latch the goal-field fallback: a drained pool (the 2026-07-17 class)
    or a 502 is not evidence that `parent`/`stateReason` are unreadable, and a process that
    concluded so would serve an empty goal panel until someone restarted it."""
    return any(marker in str(exc).lower() for marker in _TRANSIENT_GRAPHQL)


def armed_behind_no_approval(pr):
    """True when a PR is armed ∧ BEHIND on a repo whose ruleset requires no approval (homelab#1896).

    `reviewDecision == ""` is the no-approval signal: an approval-required repo reports
    REVIEW_REQUIRED/APPROVED/CHANGES_REQUESTED, never "". Drafts are excluded (GitHub nulls their
    reviewDecision). Pure over the GraphQL node, so the self-test drives it against the recorded
    oracle-iac shape."""
    return bool(pr.get("createdAt")) and pr.get("autoMergeRequest") is not None \
        and (pr.get("mergeStateStatus") or "").upper() == "BEHIND" \
        and (pr.get("reviewDecision") or "") == "" and not pr.get("isDraft")


# ── codeowner-park precision (2026-12-22): "bot-approved + REVIEW_REQUIRED" alone read every island
# PR as parked in the window between the two bot approvals and while it re-checked BEHIND (#4882,
# #4905, #4913, #4918, #4922; BlockingCodeownerParkWaiting on #4894/#4902, both merged on bot
# approvals alone). A park now needs a CODEOWNERS-owned changed file AND every required bot's live
# approval (dismiss_stale_reviews_on_push = true on the master rulesets, so state APPROVED is live).
_codeowners_cache = {}   # (repo, base) -> (monotonic at, rules list | None)
_pr_files_cache = {}     # (repo, number, head_sha) -> [paths]
CODEOWNERS_LOCATIONS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")  # GitHub's search order


def _codeowners_glob_re(pattern):
    """One CODEOWNERS pattern → compiled regex over repo-relative paths (gitignore-style, GitHub's
    subset: no `!`, no `[]`). A leading or inner `/` anchors to the root, else any depth; a trailing
    `/` = everything beneath; a pattern naming a directory also owns its contents, except `dir/*`,
    which GitHub documents as NOT matching nested files; `*`/`?` stop at `/`, `**` crosses it."""
    anchored = pattern.startswith("/") or "/" in pattern.strip("/")
    dir_only = pattern.endswith("/")
    core = pattern.strip("/")
    out, i = [], 0
    while i < len(core):
        if core.startswith("**/", i):
            out.append("(?:.*/)?"); i += 3
        elif core.startswith("**", i):
            out.append(".*"); i += 2
        elif core[i] == "*":
            out.append("[^/]*"); i += 1
        elif core[i] == "?":
            out.append("[^/]"); i += 1
        else:
            out.append(re.escape(core[i])); i += 1
    if dir_only:
        tail = "/.*"
    elif core.endswith("/*"):
        tail = ""
    else:
        tail = "(?:/.*)?"
    return re.compile(("^" if anchored else "^(?:.*/)?") + "".join(out) + tail + "$")


def parse_codeowners(text):
    """CODEOWNERS text → [(regex, owned)] in file order. A pattern with no owners REMOVES ownership
    (the carve-out rows), so `owned` is part of the rule, not a filter."""
    rules = []
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        rules.append((_codeowners_glob_re(parts[0]), len(parts) > 1))
    return rules


def codeowned_paths(rules, paths):
    """The subset of `paths` a CODEOWNERS rule owns — LAST matching pattern wins (GitHub)."""
    owned = []
    for path in paths:
        verdict = False
        for rx, has_owner in rules:
            if rx.match(path):
                verdict = has_owner
        if verdict:
            owned.append(path)
    return owned


def fetch_codeowners(repo, base, private):
    """repo@base → parsed CODEOWNERS rules; [] = the repo has none (no codeowner gate at all); None =
    unreadable (the caller keeps the legacy verdict). TTL-cached per (repo, base)."""
    key = (repo, base)
    now = time.monotonic()
    hit = _codeowners_cache.get(key)
    if hit and now - hit[0] < CODEOWNERS_TTL:
        return hit[1]
    rules = None
    try:
        for loc in CODEOWNERS_LOCATIONS:
            try:
                if private:
                    obj = gh(f"/repos/{ORG}/{repo}/contents/{loc}?ref={urllib.parse.quote(base, safe='')}")
                    text = base64.b64decode(obj.get("content") or "").decode("utf-8", "replace")
                else:
                    req = urllib.request.Request(
                        f"{RAW_BASE}/{ORG}/{repo}/{urllib.parse.quote(base)}/{loc}",
                        headers={"User-Agent": "homelab-github-exporter"})
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        text = resp.read().decode("utf-8", "replace")
                rules = parse_codeowners(text)
                break
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
        else:
            # Every location 404s: on a public repo that IS "no CODEOWNERS"; on a private one a 404
            # can equally be a permission answer, so it stays unknown.
            rules = None if private else []
    except Exception as exc:
        print(f"codeowners read FAILED for {repo}@{base} (park verdict falls back to legacy): {exc}",
              flush=True)
        rules = None
    _codeowners_cache[key] = (now, rules)
    return rules


def fetch_pr_files(repo, number, head_sha):
    """Changed paths of one PR (renames count both sides); None = unreadable. Cached per head."""
    key = (repo, number, head_sha)
    if key in _pr_files_cache:
        return _pr_files_cache[key]
    paths = []
    try:
        for page in range(1, 31):  # GitHub serves at most 3000 files
            batch = gh(f"/repos/{ORG}/{repo}/pulls/{number}/files?per_page=100&page={page}")
            if not isinstance(batch, list):
                return None
            for f in batch:
                for k in ("filename", "previous_filename"):
                    if f.get(k):
                        paths.append(f[k])
            if len(batch) < 100:
                break
    except Exception as exc:
        print(f"pr files read FAILED for {repo}#{number}: {exc}", flush=True)
        return None
    if head_sha:
        _pr_files_cache[key] = paths
    return paths


def required_bots_approved(repo, reviews):
    """Every review identity the repo's ruleset waits on has a live APPROVED (pure)."""
    approved = {((rv.get("author") or {}).get("login") or "").removesuffix("[bot]")
                for rv in reviews if rv and rv.get("state") == "APPROVED"}
    need = {REVIEWER_BOT} | ({SPECS_REVIEWER_BOT} if repo in SPECS_REVIEW_REPOS else set())
    return need <= approved


def codeowner_park_verdict(repo, pr, private=False):
    """True when a REVIEW_REQUIRED PR waits on the HUMAN codeowner and nothing else: every required
    bot approved live AND a changed file is CODEOWNERS-owned at the base branch. An unreadable
    CODEOWNERS or file list keeps the legacy verdict (parked) — a missed real park is the worse error."""
    reviews = (pr.get("reviews") or {}).get("nodes") or []
    if not required_bots_approved(repo, reviews):
        return False
    rules = fetch_codeowners(repo, pr.get("baseRefName") or "", private)
    if rules is None:
        return True
    if not rules:
        return False
    paths = fetch_pr_files(repo, pr["number"], pr.get("headRefOid") or "")
    if paths is None:
        return True
    return bool(codeowned_paths(rules, paths))


# The `blocked-on:` marker of a worker PR (homelab#5812): a coordinator may park a PR that has changes
# requested or failed CI on an open issue/PR by comment alone, which no label series shows. A COPY of
# islands/scan/src/scan_island/grammar.py (this pod has one script, no checkout); `--self-test`
# imports the original and fails when the pattern or the reader's answers differ.
_TARGET = r"(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#)?[0-9]+"
BLOCKED_ON = re.compile(rf"blocked-on: (human|issue={_TARGET}|pr={_TARGET})")
WORKER_HEAD = re.compile(r"fix/issue-[0-9]+-.+")
BLOCKED_ON_IDLE_S = 7200
_blocked_on_cache = {}  # (repo, number) -> (updatedAt, marker) of the last SUCCESSFUL comments read


def newest_blocked_on(bodies):
    """The newest comment body that has a `blocked-on: ` line: its index and the marker of its last
    such line (None: a value outside the grammar). None when no body has such a line."""
    for i in range(len(bodies) - 1, -1, -1):
        found = [line for line in bodies[i].split("\n") if line.startswith("blocked-on: ")]
        if found:
            m = BLOCKED_ON.match(found[-1])
            return i, (m[1] if m else None)
    return None


def blocked_on_lines(lines, repo, pr, *, ci_failed):
    """Emit github_pull_request_blocked_on for one open PR, when its marker names a target that is
    open or unreadable. Comments are read only for an idle worker PR with changes requested or failed
    CI, and again only when `updatedAt` moves; the target is read once per poll. Never raises."""
    number, updated = pr["number"], pr["updatedAt"]
    if not (WORKER_HEAD.fullmatch(pr["headRefName"])
            and (ci_failed or pr["reviewDecision"] == "CHANGES_REQUESTED")
            and time.time() - epoch(updated) >= BLOCKED_ON_IDLE_S):
        return
    cached = _blocked_on_cache.get((repo, number))
    if cached and cached[0] == updated:
        marker = cached[1]
    else:
        try:
            bodies = [c.get("body") or "" for c in
                      gh_paged(f"/repos/{ORG}/{repo}/issues/{number}/comments?per_page=100", None)]
        except Exception as exc:  # not cached: the next poll reads again
            print(f"blocked-on: comments of {ORG}/{repo}#{number} unreadable: {exc}", flush=True)
            return
        found = newest_blocked_on(bodies)
        marker = found[1] if found else None
        _blocked_on_cache[(repo, number)] = (updated, marker)
    if marker is None or marker == "human":
        return
    kind, ref = marker.split("=")
    slug, _, target_number = ref.rpartition("#")  # a bare number is the PR's own repository
    try:
        state = gh(f"/repos/{slug or f'{ORG}/{repo}'}/{'issues' if kind == 'issue' else 'pulls'}/{target_number}")["state"]
        if state not in ("open", "closed"):
            raise ValueError(f"unknown state {state!r}")
    except Exception:
        state = "unreadable"
    if state != "closed":
        lines.append(metric("github_pull_request_blocked_on",
                            {"owner": ORG, "repo": repo, "number": number, "target": state}, 1))


def collect_open_prs(lines):
    """Emit per-open-PR review + CI state — the input the running-agents dashboard's stall detector
    needs (a green, unapproved PR with no reviewer acting on it = the 2.5h silent stall measured
    2026-07-09, docs/agents/observability-and-retro.md §A′). One GraphQL query/poll pulls
    reviewDecision + statusCheckRollup across every repo, then walk_goal_trees() issues a SECOND,
    separate request for the goal fields — ~2 requests/poll (split 2026-09-25: combined, they
    exceeded GitHub's per-query resource ceiling; see _GOAL_QUERY).

    Token scope: this needs the PAT to also carry `Pull requests:read` (the PR list + reviewDecision).
    CI state comes from statusCheckRollup where readable (public repos — any token) and otherwise
    from ci_state_from_runs() under `Actions:read` (private repos; no PAT scope reads their check
    runs — FU-063a). If the PAT lacks Pull requests:read the GraphQL call raises and this collector
    is skipped (the poll's try/except isolates it — billing + workflow-runs keep flowing,
    github_exporter_errors_total ticks). Grant it via scripts/github-exporter-pat-bootstrap.sh."""
    global _errors
    lines += [
        "# TYPE github_pull_request_codeowner_park gauge",
        "# HELP github_pull_request_codeowner_park One row per green undrafted REVIEW_REQUIRED PR every required review bot APPROVED that changes a CODEOWNERS-owned path — only the delegated codeowner read moves it (FU-166(a): the needs-meta clause-4 predicate on the one-poller; reviews[], never latestReviews[] — the PR#235 aside trap).",
        "# TYPE github_pull_request_reflex_wait gauge",
        "# HELP github_pull_request_reflex_wait One row per green undrafted REVIEW_REQUIRED PR with NO bot approval yet — the review reflex's own queue (the dashboard split's other half). Labels armed/merge_state say WHY a row is not progressing: armed=false is invisible to the reflex (FU-079), merge_state=dirty is skipped.",
        "# TYPE github_pull_request_open gauge",
        "# HELP github_pull_request_open 1 per open PR; review_decision (approved|changes_requested|"
        "review_required|none) + ci_state (success|failure|pending|error|none) + draft ride as labels.",
        "# TYPE github_pull_request_updated_timestamp gauge",
        "# HELP github_pull_request_updated_timestamp Last-updated epoch of each open PR (age = time()-this).",
        "# TYPE github_pull_request_blocked_on gauge",
        "# HELP github_pull_request_blocked_on 1 per idle worker PR (changes requested or failed CI) whose newest blocked-on: marker names an issue/PR that is open (target=\"open\") or cannot be read (target=\"unreadable\").",
        # Agent-loop guards (docs/agents/merge-path.md §Runaway dispatch): this is the detection
        # path INDEPENDENT of the review-reflex's own breaker — different code, different token —
        # born from the 2026-07-12 oracle-fleet#13 loop (12 duplicate reviewer approvals before the
        # subscription session limit stopped it, nothing alerted).
        "# TYPE github_pull_request_label gauge",
        "# HELP github_pull_request_label 1 per label on each open PR (agent/error = automation circuit breaker — alerted).",
        "# TYPE github_pull_request_reviews_recent gauge",
        "# HELP github_pull_request_reviews_recent APPROVED/CHANGES_REQUESTED reviews per author in the trailing hour — a healthy worker↔reviewer iteration tops ~3, a dispatch loop runs 8+.",
        "# TYPE github_pull_request_park_blocking_count gauge",
        "# HELP github_pull_request_park_blocking_count Blocking-dependency count for the closing issue of a codeowner-parked PR (absent-when-unreadable — the FU-108 read-honesty rule; hotfix=\"true\" when the closing issue title starts with 🚨).",
    ]
    cursor = None
    _AGENT_ISSUE_NUMBERS.clear()
    _GOAL_TREES.clear()
    # The walk is MULTI-PAGE (PR_WALK_REPOS_PER_PAGE), so it sorts by NAME — an immutable key. The
    # old PUSHED_AT DESC order was the GraphQL cousin of gh_paged's offset hazard: a push mid-walk
    # re-sorts, so a repo could be re-presented on a later page or SKIPPED for a poll. A repo created
    # mid-walk can still shift the name order by one; the counting below stays set-based and the
    # exposition deduped for exactly that.
    for _ in range(40):  # hard page cap (40 × PR_WALK_REPOS_PER_PAGE repos)
        data = graphql(_PR_QUERY_BASE, {"org": ORG, "cursor": cursor})
        repos = data["organization"]["repositories"]
        for repo in repos["nodes"] or []:
            if not repo:
                continue
            # FU-108: per-repo agent-label counts ride THIS walk (the REST Search API silently
            # omits private repos under the fine-grained PAT — github_agent_issue_labels had
            # never emitted for oracle-fleet/sleep-tracking; same silent-success class as FU-063).
            # Counted as a SET of issue numbers, not a running += 1: a repo visited twice in one
            # walk would otherwise inflate the gauge, and no exposition-level dedup can repair an
            # already-wrong value (#153). Sets make the count idempotent in the repo dimension.
            queued_now = set()  # #459: dispatchable-queued issue numbers this poll (the appearance edge)
            for iss in (repo.get("agentIssues") or {}).get("nodes") or []:
                if not iss:
                    continue
                iss_labels = {lb.get("name") or "" for lb in (iss.get("labels") or {}).get("nodes") or [] if lb}
                for lname in iss_labels:
                    if lname.startswith("agent/"):
                        _AGENT_ISSUE_NUMBERS.setdefault(
                            (repo["name"], lname), set()).add(iss.get("number"))
                if queued_dispatchable(iss_labels):
                    queued_now.add(iss.get("number"))
            open_now = set()
            for pr in (repo.get("pullRequests") or {}).get("nodes") or []:
                if not pr:
                    continue
                open_now.add(pr["number"])
                # Null-safe: on private repos the forbidden statusCheckRollup nulls the whole
                # commit list element (bubbles to the nullable list item), so any commits[i] can be
                # None — fall through to the workflow-run join rather than crashing the collector.
                # commits[-1] = the NEWEST commit (GraphQL last:N is chronological ascending).
                commits = (pr.get("commits") or {}).get("nodes") or []
                commit = (commits[-1] or {}).get("commit") if commits else None
                rollup = (commit or {}).get("statusCheckRollup")
                if rollup:
                    ci_state = rollup["state"].lower()
                    if ci_state == "failure":
                        # Red on the rollup path: fetch the real run_attempt so a same-head
                        # rerun re-rings the doorbell (homelab#1166). One REST call per red PR
                        # per poll — the edge that matters.
                        _, ci_run_attempt = ci_state_from_runs(repo["name"], pr.get("headRefOid") or "")
                    else:
                        ci_run_attempt = 0  # non-red: no rerun expected, skip the REST call
                else:
                    # Private repo (rollup FORBIDDEN-nulls for every PAT) or genuinely no checks:
                    # join workflow runs by head SHA under Actions:read (FU-063a). One REST call
                    # per rollup-less PR per poll — a handful against the 5000/h limit.
                    ci_state, ci_run_attempt = ci_state_from_runs(repo["name"], pr.get("headRefOid") or "")
                labels = {
                    "owner": ORG,
                    "repo": repo["name"],
                    "number": pr["number"],
                    "draft": "true" if pr["isDraft"] else "false",
                    "review_decision": (pr["reviewDecision"] or "none").lower(),
                    "ci_state": ci_state,
                    "base": pr["baseRefName"],
                    "head": pr["headRefName"],
                }
                lines.append(metric("github_pull_request_open", labels, 1))
                lines.append(metric("github_pull_request_updated_timestamp", labels, epoch(pr["updatedAt"])))
                ident = {"owner": ORG, "repo": repo["name"], "number": pr["number"]}
                # `error` is a red commit status on the rollup; from runs it is a stale/unknown mix.
                blocked_on_lines(lines, repo["name"], pr,
                                 ci_failed=ci_state == "failure" or (bool(rollup) and ci_state == "error"))
                label_names = {lab["name"] for lab in (pr.get("labels") or {}).get("nodes") or [] if lab}
                for lab in (pr.get("labels") or {}).get("nodes") or []:
                    if lab:
                        lines.append(metric("github_pull_request_label", {**ident, "label": lab["name"]}, 1))
                # homelab#1896: an armed+BEHIND PR on a repo whose ruleset requires no approval is
                # NEVER a legitimate steady state — the updater brings it current within a pass (the
                # */15 cron plus the /update-pr edge). Before #1896's fix the updater's merge-ready
                # arm required a bot approval the mechanical `automerge` classes never get
                # (docs/agents/iac-lane.md: deploy_bump "CI-only, instant"; docs/agents/merge-path.md
                # §Decisions/FU-046), so they stranded indefinitely — oracle-iac, 2026-09-21: 10 open
                # PRs, all armed+BEHIND, the oldest from 09-16, ~500 updater passes over them.
                # Value = createdAt epoch, so the alert reads age = time()-this; the series
                # disappears the moment the PR is updated (no longer BEHIND) or merged, so the alert
                # self-resolves. Absent createdAt (a partial read) emits NO series — absent, never a
                # fake 0 (the FU-108 read-honesty rule).
                if armed_behind_no_approval(pr):
                    lines.append(metric(
                        "github_pull_request_armed_behind_no_approval_timestamp",
                        {**ident, "base": pr["baseRefName"], "head": pr["headRefName"]},
                        epoch(pr["createdAt"])))
                # reviewable_again inputs, mirroring review-reflex.sh: newest NON-MERGE commit
                # (updater merge commits are not new content — the #57 nine-review loop) vs newest
                # APPROVED/CHANGES_REQUESTED verdict by ANY author; ISO-8601 UTC strings compare
                # correctly as strings. This PAT FORBIDDEN-nulls GraphQL commit objects on EVERY
                # repo (public included, found live 2026-07-21) → "" here, REST fallback below.
                commit_objs = [(c or {}).get("commit") or {} for c in commits]
                newest_commit_at = max(
                    (co.get("committedDate") or "" for co in commit_objs
                     if not (co.get("messageHeadline") or "").startswith("Merge branch ")),
                    default="")
                bot_approved_at = max(
                    (rv.get("submittedAt") or "" for rv in (pr.get("reviews") or {}).get("nodes") or []
                     if rv and rv.get("state") == "APPROVED"
                     and (((rv.get("author") or {}).get("login") or "").removesuffix("[bot]")
                          == REVIEWER_BOT)),
                    default="")
                if not newest_commit_at and (
                    (pr["reviewDecision"] or "") == "CHANGES_REQUESTED"
                    or ((pr["reviewDecision"] or "") == "REVIEW_REQUIRED" and bot_approved_at)
                ):
                    newest_commit_at = newest_nonmerge_commit_at_rest(repo["name"], pr["number"])
                newest_review_at = max(
                    (rv.get("submittedAt") or "" for rv in (pr.get("reviews") or {}).get("nodes") or []
                     if rv and rv.get("state") in ("APPROVED", "CHANGES_REQUESTED")),
                    default="")
                # ADR-093 edge-trigger: this PR is REVIEWABLE now — green, unapproved, armed, not a
                # draft, not broken/mechanical — so POST it to the review Sensor. Same predicate as
                # review-reflex.sh (armed ∧ green ∧ (review_required ∨ reviewable_again), minus
                # automerge/agent-error).
                maybe_dispatch_review(
                    repo["name"], pr["number"], pr.get("headRefOid") or "",
                    ci_state=ci_state,
                    review_decision=(pr["reviewDecision"] or "none").lower(),
                    armed=pr.get("autoMergeRequest") is not None,
                    draft=bool(pr["isDraft"]),
                    labels=label_names,
                    newest_commit_at=newest_commit_at,
                    newest_review_at=newest_review_at,
                    bot_approved_at=bot_approved_at,
                )
                # FU-115 red edge-trigger: the symmetric RED half — POST /coordinate when this armed
                # agent PR is CI-red, so the coordinate scan's ci-red clause fires now instead of on
                # the */10 poll (the green loop got its edge in ADR-093; the red loop lacked one).
                maybe_dispatch_cired(
                    repo["name"], pr["number"], pr.get("headRefOid") or "",
                    ci_state=ci_state,
                    armed=pr.get("autoMergeRequest") is not None,
                    draft=bool(pr["isDraft"]),
                    labels=label_names,
                    run_attempt=ci_run_attempt,
                )
                # FU-144 conflict edge-trigger: the third /coordinate edge — POST when this PR
                # carries `merge-conflict`, the transition whose workflow.md row promised this
                # piggyback and never had one (its actor, update-pr-branch, is GitHub-hosted by
                # design and cannot curl the in-cluster webhook).
                maybe_dispatch_conflict(
                    repo["name"], pr["number"], pr.get("headRefOid") or "",
                    review_decision=(pr["reviewDecision"] or "none").lower(),
                    labels=label_names,
                )
                # homelab#650 head-changed edge: POST /sentinel so a sentinel-covered repo's
                # required `iac-sentinel` status evaluates THIS head near-instant instead of
                # riding out the cron tick (the binding merge wait on every push since ci hit
                # ~1m). SENTINEL_REPOS-gated inside the dispatcher; no new API call — headRefOid
                # is already read above for the other three edges.
                maybe_dispatch_sentinel(repo["name"], pr["number"], pr.get("headRefOid") or "")
                # ADR-111 updater edge (#743): POST /update-pr when this armed PR sits
                # green-but-BEHIND — the in-cluster updater's wake; its GitHub-hosted
                # predecessor's cron burn is #698. mergeStateStatus rides the same walk,
                # zero extra API calls (the #209 goal-fields precedent).
                maybe_dispatch_behind(
                    repo["name"], pr["number"], pr.get("headRefOid") or "",
                    merge_state=(pr.get("mergeStateStatus") or "").upper(),
                    ci_state=ci_state,
                    armed=pr.get("autoMergeRequest") is not None,
                )
                # ADR-170 (MP-T15) stamp edge: POST /automerge-stamp on a new head of a PR in the
                # mechanical lane — labels + headRefOid already ride this walk, zero extra calls.
                maybe_dispatch_stamp(repo["name"], pr["number"], pr.get("headRefOid") or "",
                                     labels=label_names)
                # FU-166(a): the codeowner-park vs reflex-wait split, first-class series (was a
                # 600s direct-gh poll in meta-needs-attention.sh clause 4 — against the one-poller
                # doctrine and FU-084's API pool). ci green folds INTO the predicate here, so the
                # consumer needs no run-state annotation at all.
                if (pr["reviewDecision"] or "") == "REVIEW_REQUIRED" and not pr["isDraft"] \
                        and ci_state in ("success", "none"):
                    # WHY a reflex-queue row does not progress (operator ask, 2026-09-06 — two
                    # un-armed seat PRs sat in the panel a day with no column saying so): the
                    # reflex reviews ARMED PRs only (FU-079) and skips DIRTY ones (ADR-125 admits
                    # BEHIND). Both facts ride the same GraphQL walk — zero extra API calls. Added
                    # labels only; every consumer aggregates by (owner, repo, number) or counts.
                    why = dict(ident,
                               armed="true" if pr.get("autoMergeRequest") is not None else "false",
                               merge_state=(pr.get("mergeStateStatus") or "unknown").lower())
                    if bot_approved_at and not codeowner_park_verdict(
                            repo["name"], pr, private=bool(repo.get("isPrivate"))):
                        # Bot-approved but NOT a human park: the second bot's approval is still due
                        # or no changed file is CODEOWNERS-owned (GitHub flips the decision on the
                        # next re-check). Neither queue's row — the reflex refuses an approved head.
                        pass
                    elif bot_approved_at:
                        lines.append(metric("github_pull_request_codeowner_park", why, 1))
                        # #1115: blocking-edge read for PARKED PRs only — resolve the closing issue
                        # and read its blocking dependencies. One REST call per parked PR (parks are
                        # few, so the pool cost is ~0). Absent-when-unreadable (the FU-108 rule):
                        # a failed read emits NO series, never a fake zero.
                        try:
                            pr_detail = gh(f"/repos/{ORG}/{repo['name']}/pulls/{pr['number']}")
                            body = pr_detail.get("body") or ""
                            # Parse "Fixes #N" or "Closes #N" (GitHub's closing keywords)
                            closing_issue = _parse_closing_issue(body)
                            if closing_issue is not None:
                                blocking = gh(
                                    f"/repos/{ORG}/{repo['name']}/issues/{closing_issue}/dependencies/blocking?per_page=100")
                                blocking_count = len(blocking) if isinstance(blocking, list) else 0
                                block_labels = {"owner": ORG, "repo": repo["name"],
                                                "pr": str(pr["number"]),
                                                "issue": str(closing_issue)}
                                # Check if the closing issue title starts with 🚨 (hotfix)
                                try:
                                    issue_data = gh(
                                        f"/repos/{ORG}/{repo['name']}/issues/{closing_issue}")
                                    if (issue_data.get("title") or "").startswith("\U0001f6a8"):
                                        block_labels["hotfix"] = "true"
                                except Exception:
                                    pass  # issue read failure is not fatal — emit without hotfix
                                lines.append(metric(
                                    "github_pull_request_park_blocking_count",
                                    block_labels, blocking_count))
                        except Exception:
                            _errors += 1  # park-blocking read failure — make it visible
                    else:
                        lines.append(metric("github_pull_request_reflex_wait", why, 1))
                # Trailing-1h window, NOT reviews-since-head-commit: the commit OBJECT is
                # forbidden to this PAT (needs Contents:read — found live 2026-07-12, the whole
                # commits node nulls regardless of which sub-fields are selected), and a dispatch
                # loop is time-clustered anyway. ISO-8601 UTC strings compare correctly as
                # strings; the series disappears when the PR goes quiet, so the alert
                # self-resolves without any staleness handling.
                cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
                verdicts = {}
                for rv in (pr.get("reviews") or {}).get("nodes") or []:
                    if not rv or rv.get("state") not in ("APPROVED", "CHANGES_REQUESTED"):
                        continue
                    if (rv.get("submittedAt") or "") > cutoff:
                        login = (rv.get("author") or {}).get("login") or "unknown"
                        verdicts[login] = verdicts.get(login, 0) + 1
                for login, count in verdicts.items():
                    lines.append(metric("github_pull_request_reviews_recent", {**ident, "author": login}, count))
            for key in [k for k in _blocked_on_cache if k[0] == repo["name"] and k[1] not in open_now]:
                del _blocked_on_cache[key]
            # ADR-106 (6): PRs that LEFT the open set since last poll — the merge edge.
            # Unresolved numbers (transient read/POST failure) stay in the tracked set so they
            # vanish AGAIN next poll and retry — the prev-set is the only memory this edge has.
            _mdb_unresolved = maybe_dispatch_merged(
                repo["name"], _open_prs_prev.get(repo["name"], set()) - open_now)
            _open_prs_prev[repo["name"]] = open_now | _mdb_unresolved
            # #459: issues newly dispatchable-queued since last poll — the label-transition edge.
            # maybe_dispatch_queued owns the prev-set diff + retry internally.
            maybe_dispatch_queued(repo["name"], queued_now)
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]
    walk_goal_trees()


def walk_goal_trees():
    """The goal walk (#209) — its own request, after the PR walk (see _GOAL_QUERY). Never raises:
    the PR series are already emitted, and a goal-side failure must not take them down."""
    global _goal_fields_ok
    if not _goal_fields_ok:
        return
    cursor = None
    try:
        for _ in range(10):  # hard page cap
            data = graphql(_GOAL_QUERY, {"org": ORG, "cursor": cursor,
                                         "goals": GOAL_MAX, "issues": GOAL_ISSUE_WINDOW})
            repos = data["organization"]["repositories"]
            for repo in repos["nodes"] or []:
                if repo:
                    ingest_goal_tree(repo["name"], repo)
            if not repos["pageInfo"]["hasNextPage"]:
                return
            cursor = repos["pageInfo"]["endCursor"]
    except RuntimeError as exc:
        # RuntimeError is graphql()'s "GraphQL said no with no usable data". A schema/permission
        # rejection latches the fallback for this process; a transient one (drained pool, 502)
        # says nothing about the fields — skip this poll's trees instead.
        _GOAL_TREES.clear()
        if is_transient_graphql_error(exc):
            print(f"goal walk skipped this poll ({exc})", flush=True)
            return
        _goal_fields_ok = False
        print(f"goal fields rejected by GraphQL ({exc}) — goal_query_supported=0 for this "
              f"process; PR/review metrics unaffected", flush=True)
    except Exception as exc:  # transport (URLError/HTTP 5xx): absent this poll, never latched
        _GOAL_TREES.clear()
        print(f"goal walk skipped this poll ({exc})", flush=True)



_AGENT_ISSUE_NUMBERS = {}  # (repo, label) -> {issue numbers}; filled by collect_open_prs' walk (FU-108)


def collect_agent_issues(lines):
    """FU-091 queue-liveness: per-repo counts of the agent state labels, so "queued work + idle
    loop" is a Prometheus fact instead of tick-log prose (the 2026-07-18→21 three-day stall).
    FU-108: counts come from the collect_open_prs GraphQL walk (agentIssues on each repo node —
    0 extra API calls); the REST Search API was dropped because it SILENTLY omits private-repo
    results under the fine-grained PAT (30d of series proved oracle-fleet/sleep-tracking never
    emitted — AgentQueueStalled only ever watched public repos). Runs after collect_open_prs in
    the collectors tuple; if that walk failed this poll, the dict is stale-empty and no series
    emit (absent ≠ zero — honest, same rule as the subscription gauges)."""
    lines += [
        "# TYPE github_agent_issue_labels gauge",
        "# HELP github_agent_issue_labels Open issues per repo carrying each agent state label (source: the PR GraphQL walk, FU-108).",
    ]
    for (repo, label), numbers in sorted(_AGENT_ISSUE_NUMBERS.items()):
        lines.append(metric("github_agent_issue_labels",
                            {"owner": ORG, "repo": repo, "label": label}, len(numbers)))
    # FU-166 dashboard tables: one row PER issue so the cockpit can render clickable repo#N
    # links (cardinality = open agent-labelled issues, dozens at worst — same walk, no calls).
    lines += [
        "# TYPE github_agent_issue gauge",
        "# HELP github_agent_issue One row per open agent-state-labelled issue (link tables; source: the FU-108 walk).",
    ]
    for (repo, label), numbers in sorted(_AGENT_ISSUE_NUMBERS.items()):
        for n in sorted(numbers):
            lines.append(metric("github_agent_issue",
                                {"owner": ORG, "repo": repo, "label": label, "number": n}, 1))


_GOAL_TREES = {}  # repo -> {"goals": [...], "parent": {n: p}, "issue": {n: {...}}, "truncated": bool}
_BUDGET_RE = re.compile(r"^[ \t]*budget:[ \t]*(.+)$", re.IGNORECASE | re.MULTILINE)
# ADR-102 terminals as they will be recorded once the claim taxonomy carries them. Read here
# ALREADY so the panel needs no code change the day the labels land — until then a closed goal
# reports the GitHub-native close reason, which is what is actually knowable.
_VERDICT_LABELS = {"goal/validated": "validated", "goal/reverted": "reverted",
                   "goal/abandoned": "abandoned"}


def parse_budget_usd(body):
    """The goal's `Budget:` line → float USD, or None when there is no machine-parsable one.

    Mirrors the launcher gate byte for byte (agents/agent-session.sh §Σ(spend) ≤ Budget): FIRST
    `Budget:` line wins (ADR-102: "one line only" — #29 carried €12 in prose and $16 in the
    footer), any currency symbol is stripped and the number READ AS USD (the estimator and
    OpenRouter both price in USD; an FX rate is not this platform's business). A line that does
    not reduce to a bare number yields None — the series is then ABSENT, never 0, because a goal
    with an unreadable budget is unfunded-unknown, not funded-zero."""
    m = _BUDGET_RE.search(body or "")
    if not m:
        return None
    raw = re.sub(r"^[^0-9]*", "", m.group(1).strip())
    raw = re.sub(r"[ \t]", "", raw)
    m2 = re.match(r"^[0-9]+(\.[0-9]+)?$", raw)
    return float(m2.group(0)) if m2 else None


def descendants_by_depth(parent_of, root):
    """{issue: depth} for the whole DESCENDANT TREE under `root` — never direct children.

    The same fixpoint the scan's goal-review clause and the launcher's budget gate walk, for the
    same reason (FU-143 point 6): a sprout harvested from a child sits at depth 2, and ADR-102's
    post-launch bucket puts every post-merge sprout at depth 2 as well, so a direct-children read
    would miss exactly the issues that make a goal diverge. Cycle-safe by the seen-set; the depth
    cap is a second belt against a pathological parent graph (real trees run ~3)."""
    children = {}
    for node, parent in parent_of.items():
        if parent:
            children.setdefault(parent, []).append(node)
    out, seen, frontier, depth = {}, {root}, [root], 1
    while frontier and depth <= 12:
        nxt = []
        for cur in frontier:
            for kid in sorted(children.get(cur, [])):
                if kid in seen:
                    continue
                seen.add(kid)
                out[kid] = depth
                nxt.append(kid)
        frontier, depth = nxt, depth + 1
    return out


def ingest_goal_tree(repo_name, repo_node):
    """Capture one repo's goal issues + flat parent map from the collect_open_prs walk (#209).

    Pure over the GraphQL node, so the `--self-test` drives it against a recorded tree. Absent
    fields (a goal walk that was rejected or skipped) simply record nothing: absent ≠ zero, the same rule
    collect_agent_issues follows when its walk failed."""
    goals = (repo_node.get("goalIssues") or {}).get("nodes")
    tree = repo_node.get("issueTree") or {}
    if goals is None and not tree:
        return
    parent_of, issue = {}, {}
    for node in tree.get("nodes") or []:
        if not node:
            continue
        parent_of[node["number"]] = ((node.get("parent") or {}) or {}).get("number")
        issue[node["number"]] = {"state": node.get("state") or "",
                                 "createdAt": node.get("createdAt") or "",
                                 "closedAt": node.get("closedAt") or ""}
    _GOAL_TREES[repo_name] = {
        "goals": [g for g in (goals or []) if g],
        "parent": parent_of,
        "issue": issue,
        "truncated": bool((tree.get("pageInfo") or {}).get("hasNextPage")),
    }


def collect_goals(lines):
    """ADR-102 §"Convergence is a number" (#209, supersedes IL-G04's unbuilt gauge): per-goal
    burn-down + sprout inflow, and with it the goal REGISTRY — "what goals ran, with what
    verdicts, at what cost" as a query instead of archaeology (the operator could not find
    circles#17 by search).

    What is NOT here, deliberately: `goal_spent_usd`. Spend is already a Prometheus fact
    (`agent_run_cost_usd{project,issue,…}` on the pushgateway, pushed by the launcher's finalize
    leg) and this pod holds GitHub tokens only — it has no bucket credentials and must not grow
    an S3 read of `_ledger.jsonl` to restate a series Prometheus already has. So the exporter
    emits MEMBERSHIP (`goal_descendant_info`) and `goal_spent_usd` is the recording-rule join in
    prometheusrule.yaml. The `project` label carries the repo NAME precisely so that join is a
    plain `on(project, issue)` against the pushed series.

    Runs after collect_open_prs in the collectors tuple; if that walk failed this poll the dict
    is stale-empty and nothing emits (absent ≠ zero, same rule as collect_agent_issues)."""
    lines += [
        "# TYPE goal_query_supported gauge",
        "# HELP goal_query_supported 1 = the goal GraphQL fields are being read; 0 = GraphQL rejected the separate goal walk and this process latched it off (goal series are ABSENT; the PR walk is a separate request, so PR/review metrics are unaffected).",
        f"goal_query_supported {1 if _goal_fields_ok else 0}",
        "# TYPE goal_budget_usd gauge",
        "# HELP goal_budget_usd The goal's machine-parsed `Budget:` line in USD (ADR-102). ABSENT when no line parses — an unreadable budget is unfunded-unknown, never 0.",
        "# TYPE goal_descendants_open gauge",
        "# HELP goal_descendants_open Open issues in the goal's native sub-issue tree at any depth (post-launch bucket and its sprouts included).",
        "# TYPE goal_descendants_closed gauge",
        "# HELP goal_descendants_closed Closed issues in the goal's descendant tree. A GAUGE: the 7d fix rate is delta(goal_descendants_closed[7d]), not increase().",
        "# TYPE goal_sprouts_filed_total counter",
        "# HELP goal_sprouts_filed_total Descendants at depth>=2 — the harvest sprouts and post-launch bucket children whose inflow is what makes a goal diverge. Recomputed per poll from the read window, so a sprout aging out of GOAL_ISSUE_WINDOW reads as a counter reset (increase() then undercounts; goal_tree_truncated says when that window is biting).",
        "# TYPE goal_descendant_info gauge",
        "# HELP goal_descendant_info 1 per (goal, descendant) edge incl. the goal itself at depth 0 — the membership series `goal_spent_usd` joins against agent_run_cost_usd on (project, issue).",
        "# TYPE goal_verdict gauge",
        "# HELP goal_verdict 1 per goal, state enum on the `verdict` label: open | validated | reverted | abandoned (ADR-102 terminals, read from goal/* labels once the taxonomy carries them) | completed | not_planned (the GitHub-native close reason, all that is knowable until then).",
        "# TYPE goal_timeline_comments gauge",
        "# HELP goal_timeline_comments Comments on the goal issue itself. The checkpoint's write-back is the STORE (two machine comments, edited in place), so a count that climbs ride by ride is a session posting prose rulings again — the noise that pushed homelab#1640 past the 128 KiB store-read cap on 2026-09-22 (GoalTimelineNoisy).",
        "# TYPE goal_tree_truncated gauge",
        "# HELP goal_tree_truncated 1 = this repo has more issues than GOAL_ISSUE_WINDOW, so a descendant that has not been updated recently can be missing from the counts above. Not a silent cap.",
    ]
    now = datetime.now(timezone.utc)
    for repo in sorted(_GOAL_TREES):
        tree = _GOAL_TREES[repo]
        ident_repo = {"owner": ORG, "project": repo, "stack": stack_of(repo)}
        lines.append(metric("goal_tree_truncated", ident_repo, 1 if tree["truncated"] else 0))
        for goal in tree["goals"]:
            number, state = goal.get("number"), (goal.get("state") or "").upper()
            closed_at = goal.get("closedAt") or ""
            # Closed goals age out of the panel (~30d) — the registry keeps them queryable via
            # Prometheus retention rather than growing the default view forever.
            if state == "CLOSED" and closed_at:
                try:
                    if (now - datetime.strptime(closed_at, "%Y-%m-%dT%H:%M:%SZ")
                            .replace(tzinfo=timezone.utc)).days > GOAL_CLOSED_MAX_AGE_DAYS:
                        continue
                except ValueError:
                    pass  # unparseable date → keep it visible rather than hide it
            ident = {**ident_repo, "goal": number}
            names = {(lb or {}).get("name") or "" for lb in (goal.get("labels") or {}).get("nodes") or []}
            verdict = next((v for lb, v in _VERDICT_LABELS.items() if lb in names), None)
            if verdict is None:
                verdict = "open" if state == "OPEN" else {
                    "COMPLETED": "completed", "NOT_PLANNED": "not_planned",
                }.get((goal.get("stateReason") or "").upper(), "closed")
            budget = parse_budget_usd(goal.get("body"))
            if budget is not None:
                lines.append(metric("goal_budget_usd", ident, budget))
            comments = ((goal.get("comments") or {}).get("totalCount"))
            if isinstance(comments, int):
                lines.append(metric("goal_timeline_comments", ident, comments))
            depths = descendants_by_depth(tree["parent"], number)
            states = {n: tree["issue"].get(n, {}).get("state", "") for n in depths}
            lines.append(metric("goal_descendants_open", ident,
                                sum(1 for s in states.values() if s == "OPEN")))
            lines.append(metric("goal_descendants_closed", ident,
                                sum(1 for s in states.values() if s == "CLOSED")))
            lines.append(metric("goal_sprouts_filed_total", ident,
                                sum(1 for d in depths.values() if d >= 2)))
            # The goal itself is a member (depth 0): its own decompose/coordination rounds spend
            # the same budget, so leaving it out would understate every burn-down.
            for issue_number, depth in sorted({number: 0, **depths}.items()):
                lines.append(metric("goal_descendant_info",
                                    {**ident, "issue": issue_number, "depth": depth}, 1))
            # Title rides the info series so the registry panel is readable without a second
            # lookup — bounded to 80 chars, and only ever one series per goal.
            lines.append(metric("goal_verdict",
                                {**ident, "verdict": verdict,
                                 "title": (goal.get("title") or "")[:80]}, 1))


def _app_jwt(app_id, key_path):
    """RS256 App JWT via the openssl BINARY (python:slim has no crypto lib; openssl ships in the
    image). 5-min expiry — minted per poll, never stored."""
    import base64
    import subprocess

    def b64(b):
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

    now = int(time.time())
    header = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    payload = b64(json.dumps({"iat": now - 60, "exp": now + 300, "iss": str(app_id)}).encode())
    signing = f"{header}.{payload}".encode()
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_path],
                         input=signing, stdout=subprocess.PIPE, check=True).stdout
    return f"{header}.{payload}.{b64(sig)}"


_apps_md = "# GitHub Apps — no poll completed yet\n"
_apps_html = "<!doctype html><title>GitHub Apps</title><p>no poll completed yet</p>\n"


def _md_to_html(md):
    """Tiny converter for exactly the shape _render_apps_view emits (h1/h2, pipe tables,
    paragraphs) — python:slim has no markdown lib and this page needs no more. Drift rows
    (⚠) get a highlight class."""
    import html as _h
    out = ["<!doctype html><html><head><meta charset='utf-8'><title>GitHub Apps — declared vs live</title><style>",
           "body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;line-height:1.5;background:#fff;color:#1a1a1a}",
           "@media(prefers-color-scheme:dark){body{background:#111;color:#ddd}th{background:#222}td,th{border-color:#333}}",
           "table{border-collapse:collapse;margin:.5rem 0 1.5rem}td,th{border:1px solid #ccc;padding:.3rem .6rem;text-align:left}",
           "th{background:#f3f3f3}tr.drift td{background:rgba(255,160,0,.18)}h2{margin-top:2rem;border-bottom:1px solid #8884;padding-bottom:.2rem}",
           "code{font-family:ui-monospace,monospace}</style></head><body>"]
    in_table, past_header = False, False
    for line in md.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= {"-"} for c in cells):
                past_header = True
                continue
            if not in_table:
                out.append("<table>")
                in_table, past_header = True, False
            tag = "td" if past_header else "th"
            cls = " class='drift'" if "⚠" in line else ""
            out.append(f"<tr{cls}>" + "".join(f"<{tag}>{_h.escape(c)}</{tag}>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        if line.startswith("## "):
            out.append(f"<h2><code>{_h.escape(line[3:])}</code></h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{_h.escape(line[2:])}</h1>")
        elif line.strip():
            out.append(f"<p>{_h.escape(line)}</p>")
    if in_table:
        out.append("</table>")
    out.append("</body></html>")
    return "\n".join(out)


def _render_apps_view(declared, live_by_slug, installs_by_id, repos_by_slug):
    """FU-098 finale: the human-readable Apps page, SERVED (GET /apps) instead of committed —
    a generated doc in the repo needed either a CI auto-commit (a GITHUB_TOKEN push triggers no
    workflows → the PR head loses its required ci check) or manual regeneration; here it simply
    cannot go stale. Declared source stays docs/github-apps.yaml (readable, whys inline)."""
    out = ["# GitHub Apps — declared vs live",
           "",
           "Declared source: homelab docs/github-apps.yaml (change flow: PR it first; the",
           "GithubAppPermissionDrift alert rings until the grant lands). Rendered per poll by",
           "github-exporter — never committed, cannot go stale.", ""]
    for app in declared:
        slug = app.get("slug", "")
        out.append(f"## {slug}")
        out.append(str(app.get("purpose", "")).strip())
        inst = installs_by_id.get(str(app.get("app_id") or ""), {})
        sel = inst.get("repository_selection") or app.get("installs", "?")
        repos = repos_by_slug.get(slug)
        out.append(f"installs: {sel}" + (f" → {', '.join(repos)}" if repos else ""))
        live = live_by_slug.get(slug)
        out.append("")
        out.append("| permission | declared | live |")
        out.append("|---|---|---|")
        want = {k.replace("org:", "organization_"): v["level"]
                for k, v in (app.get("permissions") or {}).items()}
        seen = set()
        for perm, lvl in sorted(want.items()):
            lv = (live or {}).get(perm, "absent" if live is not None else "?")
            mark = "" if (live is None or lv == lvl) else " ⚠"
            out.append(f"| {perm} | {lvl} | {lv}{mark} |")
            seen.add(perm)
        for perm, why in (app.get("absent") or {}).items():
            lv = (live or {}).get(perm, "absent" if live is not None else "?")
            mark = "" if (live is None or lv == "absent") else " ⚠ (decided absent)"
            out.append(f"| {perm} | absent (decided) | {lv}{mark} |")
            seen.add(perm)
        for perm, lv in sorted((live or {}).items()):
            if perm not in seen and perm != "metadata":
                out.append(f"| {perm} | UNDECLARED | {lv} ⚠ |")
        out.append("")
    return "\n".join(out) + "\n"


def collect_app_permission_drift(lines):
    """FU-098: live App permissions (`GET /app`, App JWT — the API can READ but never WRITE
    permissions) vs the declared state (github-apps.json). Drift in EITHER direction is a
    mismatch: a missing declared grant blocks a consumer (the fleet#134 422 class); an
    undeclared live grant is unreviewed blast radius. Coverage = declared apps whose key is
    mounted under APP_KEYS_DIR; the change flow is: PR docs/github-apps.yaml FIRST, the alert
    rings until the operator's UI click (+ install approval) lands, then clears."""
    try:
        declared = json.load(open(APPS_DECLARED)).get("apps", [])
    except Exception as exc:
        print(f"app-permission-drift: declared file unreadable: {exc}", flush=True)
        return
    lines.append("# TYPE github_app_permission_drift gauge")
    lines.append("# HELP github_app_permission_drift 1 = the App's LIVE permissions differ from docs/github-apps.yaml (either direction); the per-permission detail rides github_app_permission_mismatch.")
    lines.append("# TYPE github_app_permission_mismatch gauge")
    live_by_slug, repos_by_slug = {}, {}
    for app in declared:
        slug = app.get("slug", "")
        key_path = os.path.join(APP_KEYS_DIR, slug, "privateKey")
        if not (slug and app.get("app_id") and os.path.exists(key_path)):
            continue  # no key mounted → this App rides the offline verify leg only
        jwt = _app_jwt(app["app_id"], key_path)
        req = urllib.request.Request("https://api.github.com/app", headers={
            "Authorization": f"Bearer {jwt}", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            live = (json.load(resp).get("permissions") or {})
        live_by_slug[slug] = live
        want = {k.replace("org:", "organization_"): v["level"]
                for k, v in (app.get("permissions") or {}).items()}
        mismatches = []
        for perm, level in want.items():
            if live.get(perm) != level:
                mismatches.append((perm, level, live.get(perm, "absent")))
        for perm, level in live.items():
            if perm not in want and perm != "metadata":
                mismatches.append((perm, "absent", level))
        # Via metric() like every other series, so the dedup in dedupe_exposition() keys on the same
        # canonical (sorted-label) rendering — a hand-rolled line is how a series escapes it (#153).
        lines.append(metric("github_app_permission_drift", {"app": slug}, 1 if mismatches else 0))
        for perm, decl, liv in mismatches:
            lines.append(metric("github_app_permission_mismatch",
                                {"app": slug, "permission": perm, "declared": decl, "live": liv}, 1))
        # /apps view: enumerate this keyed App's installed repos (the token-list guard in
        # git-token.yaml/reviewer-git.yaml — "verify the App covers each repo BEFORE adding").
        try:
            tok_req = urllib.request.Request(
                f"https://api.github.com/app/installations/{app['install_id']}/access_tokens",
                data=b"{}", method="POST",
                headers={"Authorization": f"Bearer {jwt}", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(tok_req, timeout=15) as resp:
                itok = json.load(resp).get("token", "")
            if itok:
                rr = urllib.request.Request(
                    "https://api.github.com/installation/repositories?per_page=100",
                    headers={"Authorization": f"Bearer {itok}", "Accept": "application/vnd.github+json"})
                with urllib.request.urlopen(rr, timeout=15) as resp:
                    repos_by_slug[slug] = sorted(
                        r["name"] for r in json.load(resp).get("repositories", []))
        except Exception as exc:  # noqa: BLE001 — the view degrades, the metrics never
            print(f"app-permission-drift: repo enumeration failed for {slug}: {exc}", flush=True)
    # org installations (the exporter PAT's Administration:read) — selection per app_id
    installs_by_id = {}
    try:
        for inst in gh(f"/orgs/{ORG}/installations?per_page=100").get("installations", []):
            installs_by_id[str(inst.get("app_id"))] = inst
    except Exception as exc:  # noqa: BLE001
        print(f"app-permission-drift: installations list unavailable: {exc}", flush=True)
    global _apps_md, _apps_html
    _apps_md = _render_apps_view(declared, live_by_slug, installs_by_id, repos_by_slug)
    _apps_html = _md_to_html(_apps_md)


def collect_billing(lines):
    now = datetime.now(timezone.utc)
    usage = gh(f"/organizations/{ORG}/settings/billing/usage?year={now.year}&month={now.month}")
    agg = {}
    for item in usage.get("usageItems", []):
        key = (item["product"], item["sku"], item["unitType"], item.get("repositoryName") or "")
        sums = agg.setdefault(key, [0.0, 0.0, 0.0, 0.0])
        sums[0] += item.get("quantity", 0)
        sums[1] += item.get("grossAmount", 0)
        sums[2] += item.get("discountAmount", 0)
        sums[3] += item.get("netAmount", 0)
    lines += [
        "# TYPE github_billing_usage gauge",
        "# HELP github_billing_usage Month-to-date usage quantity (unit label) per product/sku/repo.",
        "# TYPE github_billing_gross_amount gauge",
        "# TYPE github_billing_discount_amount gauge",
        "# TYPE github_billing_net_amount gauge",
        "# HELP github_billing_net_amount Month-to-date USD after discounts (>0 = actually paying).",
    ]
    for (product, sku, unit, repo), (qty, gross, discount, net) in sorted(agg.items()):
        vis = "unknown" if repo not in _repo_private else ("private" if _repo_private[repo] else "public")
        labels = {"org": ORG, "product": product, "sku": sku, "unit": unit, "repo": repo,
                  "visibility": vis}
        lines.append(metric("github_billing_usage", labels, round(qty, 6)))
        lines.append(metric("github_billing_gross_amount", labels, round(gross, 6)))
        lines.append(metric("github_billing_discount_amount", labels, round(discount, 6)))
        lines.append(metric("github_billing_net_amount", labels, round(net, 6)))


def collect_graphql_partial_stats(lines):
    """Emit counters for GraphQL partial-data errors by class (homelab#1405).

    Tracks resource-limit (GitHub's per-query node/resource exhaustion), not-accessible
    (PAT permission issues), and other errors encountered during this poll and prior.
    The counter increments once per error occurrence in any GraphQL call."""
    lines += [
        "# TYPE github_exporter_graphql_partial_total counter",
        "# HELP github_exporter_graphql_partial_total Count of GraphQL partial-data errors by class (resource-limit | not-accessible | other). Absence = zero. Increments on every partial-data response with errors.",
    ]
    for error_class in ("resource-limit", "not-accessible", "other"):
        count = _graphql_partial_total.get(error_class, 0)
        lines.append(metric("github_exporter_graphql_partial_total",
                            {"owner": ORG, "class": error_class}, count))


# 2026-09-25: the GraphQL pool as the GraphQL endpoint itself enforces it. `rateLimit` is free
# (a rateLimit-only query spends no points — measured on an idle pool: `used` held at 0 across
# five calls, dryRun and not), and
# the answer rides the x-ratelimit-* headers too, which GitHub also sends on the 403/200-with-
# RATE_LIMITED reply of an EXHAUSTED pool — the one moment the body carries no `data`.
_RL_GRAPHQL_QUERY = "{ rateLimit(dryRun: true) { limit remaining resetAt } }"


def _graphql_rate_limit(token):
    """→ {"limit", "remaining", "reset"} for the token's GraphQL pool, from the response headers
    (x-ratelimit-resource: graphql), falling back to the body. None when neither answers."""
    req = urllib.request.Request(
        API + "/graphql",
        data=json.dumps({"query": _RL_GRAPHQL_QUERY}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "homelab-github-exporter"},
        method="POST",
    )
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        headers, body = resp.headers, resp.read()
    except urllib.error.HTTPError as exc:  # an exhausted pool answers 403 — the headers still count
        headers, body = exc.headers, exc.read()
    return _parse_graphql_rate_limit(headers, body)


def _core_rate_limit(token):
    """→ {"limit", "remaining", "reset"} for the token's CORE pool, read off the headers of one
    COUNTED request (`/zen`, 1 point/poll). REST `/rate_limit` is free and, for the user PAT,
    blind: 2026-10-10 it answered core `used=0` (reset ever now+1h) while the headers of the same
    minute said 1072 used, so the jails' shared user pool drained to a 403 at ~13:59Z with this
    gauge flat at 5000. None when the reply carries no core headers (REST value stands then)."""
    req = urllib.request.Request(API + "/zen", headers={
        "Authorization": f"Bearer {token}", "User-Agent": "homelab-github-exporter"})
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        headers = resp.headers
        resp.read()
    except urllib.error.HTTPError as exc:  # an exhausted pool answers 403 — the headers still count
        headers = exc.headers
    return _parse_header_pool(headers, "core")


def _parse_header_pool(headers, resource):
    """The x-ratelimit-* headers as a pool dict, if they name `resource`; else None."""
    h = {k.lower(): v for k, v in (headers or {}).items()}
    if h.get("x-ratelimit-resource") == resource and "x-ratelimit-remaining" in h:
        return {"limit": int(h.get("x-ratelimit-limit", 0)),
                "remaining": int(h["x-ratelimit-remaining"]),
                "reset": int(h.get("x-ratelimit-reset", 0))}
    return None


def _parse_graphql_rate_limit(headers, body):
    """Pure half of _graphql_rate_limit (self-tested). Headers win: they are present on the
    exhausted-pool reply where `data.rateLimit` is null."""
    pool = _parse_header_pool(headers, "graphql")
    if pool is not None:
        return pool
    try:
        rl = (json.loads(body or b"{}").get("data") or {}).get("rateLimit")
    except ValueError:
        rl = None
    if not rl:
        return None
    reset = rl.get("resetAt")
    ts = (datetime.strptime(reset, "%Y-%m-%dT%H:%M:%SZ")
          .replace(tzinfo=timezone.utc).timestamp()) if reset else 0
    return {"limit": rl.get("limit", 0), "remaining": rl.get("remaining", 0), "reset": int(ts)}


def rate_limit_lines(name, rest_resources, graphql_pool, core_pool=None):
    """Exposition lines for ONE token. `resources.graphql` from REST `/rate_limit` is DROPPED:
    for installation tokens AND the exporter's PAT it disagrees with the pool the GraphQL endpoint
    enforces (2026-09-25, all eight identities probed side by side: REST said 60 used where
    GraphQL said 1284 on homelab-agents; the PAT read 2 vs 3412) — the gauge sat at ~4884 while
    every loop in four namespaces took "API rate limit already exceeded for installation ID
    142724430" for 12 minutes. The graphql series comes from `graphql_pool` or not at all: a hole
    (bridged by GithubRateLimitLow's min_over_time) is honest, the REST number is not.
    `core_pool` (from _core_rate_limit's counted request) likewise wins over REST core when given."""
    out = []
    pools = {k: v for k, v in (rest_resources or {}).items() if k != "graphql"}
    if core_pool is not None:
        pools["core"] = core_pool
    if graphql_pool is not None:
        pools["graphql"] = graphql_pool
    for resource, r in pools.items():
        labels = {"token": name, "resource": resource}
        out.append(metric("github_rate_limit_remaining", labels, r.get("remaining", 0)))
        out.append(metric("github_rate_limit_limit", labels, r.get("limit", 0)))
        out.append(metric("github_rate_limit_reset_timestamp", labels, r.get("reset", 0)))
    return out


def collect_rate_limits(lines):
    """FU-084: remaining/limit/reset per token per resource. Rate-limit pools are PER
    INSTALLATION (the 2026-07-17 incident drained coordinator-git's GraphQL pool to 9) — probe
    tokens for each watched installation are ESO-minted into RL_TOKEN_DIR (rl-tokens.yaml, one
    file per token name); the exporter's own PAT is always included. Two free calls per token:
    REST `/rate_limit` for core/search/…, a `rateLimit` GraphQL query for graphql (why: see
    rate_limit_lines)."""
    tokens = {"exporter-pat": TOKEN}
    for name in sorted(os.listdir(RL_TOKEN_DIR)) if os.path.isdir(RL_TOKEN_DIR) else []:
        p = os.path.join(RL_TOKEN_DIR, name)
        if os.path.isfile(p):
            tok = open(p).read().strip()
            if tok:
                tokens[name] = tok
    lines += [
        "# TYPE github_rate_limit_remaining gauge",
        "# HELP github_rate_limit_remaining Requests left in the pool (per token identity, per resource; graphql read from the GraphQL endpoint's own rateLimit, not REST /rate_limit).",
        "# TYPE github_rate_limit_limit gauge",
        "# TYPE github_rate_limit_reset_timestamp gauge",
    ]
    for name, tok in tokens.items():
        try:
            rest = gh("/rate_limit", token=tok).get("resources", {})
        except Exception as exc:  # one bad/expired token must not hide the others
            print(f"rate_limit probe {name} failed: {exc}", flush=True)
            rest = {}
        try:
            gql = _graphql_rate_limit(tok)
        except Exception as exc:
            print(f"graphql rateLimit probe {name} failed: {exc}", flush=True)
            gql = None
        try:
            core = _core_rate_limit(tok)
        except Exception as exc:
            print(f"core rate-limit probe {name} failed: {exc}", flush=True)
            core = None
        lines += rate_limit_lines(name, rest, gql, core)


GITHUBSTATUS_URL = "https://www.githubstatus.com/api/v2/components.json"
ANTHROPICSTATUS_URL = "https://status.claude.com/api/v2/components.json"
# statuspage.io status strings, worst-last — the gauge is the index, so `>= 2` = partial outage+.
VENDOR_STATUS_SCALE = ["operational", "degraded_performance", "partial_outage", "major_outage"]


def vendor_status_value(status):
    """statuspage.io status string → gauge index. Unknown → 4 (worse than major_outage): a
    threshold that assumes the scale must not silently read a new status string as healthy."""
    return VENDOR_STATUS_SCALE.index(status) if status in VENDOR_STATUS_SCALE else 4


def _emit_vendor_status(lines, series, help_text, url):
    """Fetch ONE statuspage.io components.json and emit `series{component=…}` gauges. Group rows
    and "Visit …" banner rows are skipped — they duplicate their members / are not components. A
    failed fetch raises; the poller's per-collector try/except handles it (that vendor's family
    vanishes for a poll cycle, which is exactly the hole the alerts' max_over_time bridge rides,
    #331)."""
    req = urllib.request.Request(url, headers={"User-Agent": "homelab-github-exporter"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        components = json.loads(resp.read()).get("components", [])
    lines += [f"# TYPE {series} gauge", f"# HELP {series} {help_text}"]
    for c in components:
        name = c.get("name") or ""
        if not name or c.get("group") or name.startswith("Visit "):
            continue
        lines.append(metric(series, {"component": name}, vendor_status_value(c.get("status") or "")))


def collect_vendor_status(lines):
    """FU-150 (vendor half): GitHub's OWN view of GitHub, as a gauge. During the 2026-08-07
    Actions outage every in-cluster signal looked like ours (runners idle, queues frozen, zero
    failures — a queued run never FAILS) and the operator had to check githubstatus.com by hand.
    Unauthenticated statuspage.io endpoint — no token, no rate-limit pool. A component we don't
    recognize maps to 4 (worse than major_outage): unknown is not okay."""
    _emit_vendor_status(lines, "github_vendor_component_status",
                        "githubstatus.com component state: 0 operational, 1 degraded_performance, 2 partial_outage, 3 major_outage, 4 unrecognized.",
                        GITHUBSTATUS_URL)


def collect_anthropic_status(lines):
    """homelab#555: Anthropic's OWN view of Anthropic, the sibling of collect_vendor_status. The
    whole coordination/review plane rides the Anthropic subscription (agents/coordinator), so
    status.claude.com is the "is it us or them" gauge for slow/failed subscription sessions while
    our own windows (the FU-088 latch, utilization headers) stay green. Canonical URL =
    status.claude.com, probed 2026-08-18 ~19:40Z (serves statuspage JSON; status.anthropic.com
    301-redirects to it). The gauge emits ALL components — report-only, six series — so a future
    incident on a component nobody predicted is still visible; only the alert filters
    (prometheusrule.yaml AnthropicVendorDegraded)."""
    _emit_vendor_status(lines, "anthropic_vendor_component_status",
                        "status.claude.com component state: 0 operational, 1 degraded_performance, 2 partial_outage, 3 major_outage, 4 unrecognized.",
                        ANTHROPICSTATUS_URL)


# ── FU-252: the management box's apply loop, seen from the only signal that leaves it ──────────
# THE STATE MODEL — which verdict ends which standing refusal (docs/management-box.md §"A standing
# refusal is a third verdict shape" holds the same table; the self-test walks every row):
#
#   kind       subject (the description's `<subject>:` prefix)          ends when
#   ---------  -------------------------------------------------------  ----------------------------------------
#   restated   a root (`main`), `stage 1` (incl. the security boundary   a box status on a NEWER commit (the loop
#              and its legacy `ansible <g>: security-boundary` text),    got past it); a newer commit left WITHOUT
#              `policy` (an ansible row the box cannot run as written)   a status for MGMT_APPLY_GRACE_S (stamped
#              — every refuse(): it writes refused-rev, so the box       silently); a later span-scoped verdict on
#              restates it on each new master commit until resolved     the SAME commit (the `baseline:` stamp)
#   stamped    a root failure posted AFTER an apply, then stamped       a later success of the SAME subject, or the
#              (`<root>: … applied, POST-CHECK regressed` / `… applied, `baseline:` stamp — never another root, never
#              STOPPED on the verdict`) — never restated                 a group's event
#   group      `ansible <group>` — live state or the box's means to     a later success of the SAME group (the
#              read it (drift, check-failed, unreachable, pair,         bracket's clean/confirmed branch, or the
#              runner, toolchain, STOPPED); re-posted by the box every  hourly re-read); nothing else. A re-post
#              7 days while it stands (`… refused since <epoch> …`)     continues the run: `since` = the epoch
#
# Group events never end restated/stamped refusals except as a status on a NEWER commit (the loop
# only reaches a group after the roots of that span passed; the re-read posts only on the refused sha
# or on an idle master).
MGMT_APPLY_REPO = os.environ.get("MGMT_APPLY_REPO", "homelab")
MGMT_APPLY_CONTEXT = os.environ.get("MGMT_APPLY_CONTEXT", "management-apply")
# Cold start reads at most MGMT_APPLY_WALK_PAGES × 100 master commits (once per process); every later
# cycle reads ONE page (the newest 100). A sha whose newest status changed since the last read gets its
# FULL status list over REST (the box posts several statuses on one sha; GraphQL shows only the latest).
MGMT_APPLY_WALK_PAGES = int(os.environ.get("MGMT_APPLY_WALK_PAGES", "5"))
MGMT_APPLY_KEEP_DAYS = int(os.environ.get("MGMT_APPLY_KEEP_DAYS", "45"))
MGMT_APPLY_GRACE_S = int(os.environ.get("MGMT_APPLY_GRACE_S", "1800"))
_MGMT_HISTORY_QUERY = """
query($owner:String!, $name:String!, $ctx:String!, $after:String) {
  repository(owner:$owner, name:$name) {
    ref(qualifiedName:"refs/heads/master") {
      target { ... on Commit {
        history(first:100, after:$after) {
          pageInfo { hasNextPage endCursor }
          nodes { oid committedDate status { context(name:$ctx) { state createdAt } } }
        }
      } }
    }
  }
}
"""
# Module state: _mgmt_commits sha -> commit epoch (every walked commit, status or not); _mgmt_statuses
# sha -> [(createdAt epoch, state, description)] — the FULL list, re-read when the newest changes;
# _mgmt_seen_latest sha -> the newest createdAt read; _mgmt_walk_floor = set when the cold walk stopped at
# its cap with older history unread; _mgmt_floored {subject: (first_at, floored)} — decided when a run is
# first seen (a prune never loses a standing run, so only the cold walk's cap can hide its start).
_mgmt_commits = {}
_mgmt_statuses = {}
_mgmt_seen_latest = {}
_mgmt_cold = True
_mgmt_walk_floor = False
_mgmt_floored = {}


def mgmt_subject(desc):
    """The status description's SUBJECT. Every description the box posts starts `<subject>: `
    (mgmt/scripts/mgmt-apply.sh, mgmt-ansible.sh, mgmt-runner.sh, mgmt-lib.sh): a root, `stage 1`,
    `policy`, `baseline`, or `ansible <group>`. Derived, never enumerated. The LEGACY security-boundary
    text (`ansible <g>: security-boundary — …`, posted before the box moved it under `stage 1`) is the
    same span verdict, so it reads as `stage 1`."""
    head, sep, rest = (desc or "").partition(": ")
    head = head.strip()
    if not sep or not head:
        return "-"
    if head.startswith("ansible ") and rest.startswith("security-boundary"):
        return "stage 1"
    return head


def mgmt_kind(subject, desc):
    """restated | stamped | group — the state model's rows (the table above)."""
    if subject.startswith("ansible "):
        return "group"
    if " applied, " in (desc or ""):
        return "stamped"
    return "restated"


def mgmt_standing(events, commits=None, now=None, grace=None):
    """Per-subject standing refusals. `events` = [(at, committed, sha, state, desc)] — EVERY status, any
    order; `commits` = {sha: commit epoch} of every walked commit (for the status-less-newer-commit end);
    `now`/`grace` for that end. Returns ({subject: row}, known) with row = {kind, since (commit epoch of
    the run's first failure), sha, first_at, addresses}."""
    commits = commits or {}
    now = time.time() if now is None else now
    grace = MGMT_APPLY_GRACE_S if grace is None else grace
    standing, known = {}, set()
    for at, committed, sha, state, desc in sorted(events, key=lambda e: (e[0], e[1])):
        s = mgmt_subject(desc)
        kind = mgmt_kind(s, desc)
        known.add(s)
        for k in [k for k in standing if k != s]:
            row = standing[k]
            if row["kind"] == "restated" and (committed > row["last_committed"]
                                              or (sha == row["last_sha"] and kind != "group")):
                standing.pop(k)
            elif row["kind"] == "stamped" and s == "baseline":
                standing.pop(k)
        if state == "success":
            standing.pop(s, None)
            continue
        if state not in ("failure", "error"):
            continue
        row = standing.get(s)
        if row is None:
            row = standing[s] = {"since": committed, "sha": sha, "first_at": at}
        row.update(kind=kind, last_committed=max(committed, row.get("last_committed", committed)), last_sha=sha)
        m = re.search(r"(\d+) address", desc or "")
        row["addresses"] = int(m.group(1)) if m else 0
        # the box's periodic re-post of a standing group refusal carries the run's first epoch, so the
        # age survives a cold walk that no longer reaches the original refusal (mgmt-ansible.sh ans_reread)
        m = re.search(r"refused since (\d{9,})", desc or "")
        if m:
            row["since"] = min(row["since"], int(m.group(1)))
            row["since_known"] = True
    # restated: a newer commit the box left without a status past the grace was taken silently
    with_status = {e[2] for e in events}
    for k in [k for k, r in standing.items() if r["kind"] == "restated"]:
        lc = standing[k]["last_committed"]
        if any(c > lc and c < now - grace and sha not in with_status for sha, c in commits.items()):
            standing.pop(k)
    return standing, known


def collect_mgmt_apply(lines):
    """FU-252 — the management box refuses an apply by posting a COMMIT STATUS on master
    (`mgmt/scripts/mgmt-apply.sh` → `mgmt_post_status`), and a commit STATUS is not a check-run, so
    `/commits/<sha>/check-runs` reads green while master carries a failure. What needs alerting is not
    liveness but the AGE of a standing refusal — `..._refused_since_timestamp`, read by
    MgmtApplyResidueStanding as `time() -` it.

    PER SUBJECT over EVERY status (2026-10-31 → 11-17: the router's `ansible opnsense` refusal stood on
    the box for 17 days while a newest-commit reader went 0 on unrelated clean applies and blank on
    status-less heads). The state model above says which verdict ends which refusal.

    Budget per cycle: ONE GraphQL query (the newest 100 master commits + each one's newest status) plus
    ONE REST `commits/<sha>/statuses` per sha whose newest status changed since the last cycle (0 on a
    quiet cycle, ~1 per box post). Cold start: ≤ MGMT_APPLY_WALK_PAGES queries + one REST read per
    status-bearing commit in the walk, once per process. Retention never drops a standing refusal's run;
    `_floored=1` = the cold walk's cap may hide the run's real start."""
    global _mgmt_cold, _mgmt_walk_floor
    base = {"repo": MGMT_APPLY_REPO, "context": MGMT_APPLY_CONTEXT}
    lines += [
        "# HELP github_mgmt_apply_refused 1 while the management box's refusal of <subject> stands on master (FU-252), 0 for a subject seen and not refused.",
        "# TYPE github_mgmt_apply_refused gauge",
        "# HELP github_mgmt_apply_refused_since_timestamp Commit time of the OLDEST commit carrying the subject's standing refusal.",
        "# TYPE github_mgmt_apply_refused_since_timestamp gauge",
        "# HELP github_mgmt_apply_outside_addresses Addresses outside the apply allowlist, parsed from the subject's latest refusal.",
        "# TYPE github_mgmt_apply_outside_addresses gauge",
        "# HELP github_mgmt_apply_since_floored 1 when the cold walk's cap may hide the start of the subject's refusal — the age is a LOWER bound.",
        "# TYPE github_mgmt_apply_since_floored gauge",
    ]
    after, pages, oldest = None, (MGMT_APPLY_WALK_PAGES if _mgmt_cold else 1), None
    for page in range(pages):
        data = graphql(_MGMT_HISTORY_QUERY, {"owner": ORG, "name": MGMT_APPLY_REPO,
                                             "ctx": MGMT_APPLY_CONTEXT, "after": after})
        hist = ((((data or {}).get("repository") or {}).get("ref") or {}).get("target") or {}).get("history")
        if hist is None:
            raise RuntimeError("mgmt-apply: master history unreadable")   # never a green sample
        for node in hist.get("nodes") or []:
            sha, committed = node["oid"], epoch(node["committedDate"])
            _mgmt_commits[sha] = committed
            oldest = committed if oldest is None else min(oldest, committed)
            ctx = (node.get("status") or {}).get("context")
            if ctx and _mgmt_seen_latest.get(sha) != ctx.get("createdAt"):
                full = gh(f"/repos/{ORG}/{MGMT_APPLY_REPO}/commits/{sha}/statuses?per_page=100")
                _mgmt_statuses[sha] = sorted({(epoch(st["created_at"]), (st.get("state") or "").lower(),
                                               st.get("description") or "")
                                              for st in full if st.get("context") == MGMT_APPLY_CONTEXT})
                _mgmt_seen_latest[sha] = ctx.get("createdAt")
        info = hist.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            break
        after = info.get("endCursor")
        if _mgmt_cold and page == pages - 1 and oldest is not None:
            _mgmt_walk_floor = True   # older history left unread
    _mgmt_cold = False

    def _events():
        return [(at, _mgmt_commits.get(sha, at), sha, st, d)
                for sha, sts in _mgmt_statuses.items() for at, st, d in sts]
    standing, known = mgmt_standing(_events(), _mgmt_commits)
    # retention: drop what is past the horizon, but NEVER a standing refusal's run (a group refusal is
    # not restated, so its first failure may be the only record of it)
    horizon = time.time() - MGMT_APPLY_KEEP_DAYS * 86400
    keep_from = min([r["since"] for r in standing.values()] + [horizon])
    for sha in [s for s, c in _mgmt_commits.items() if c < keep_from]:
        _mgmt_commits.pop(sha); _mgmt_statuses.pop(sha, None); _mgmt_seen_latest.pop(sha, None)
    events = _events()
    for s in [s for s in _mgmt_floored if s not in standing]:
        del _mgmt_floored[s]
    for s in sorted(known | set(standing)):
        labels = dict(base, subject=s)
        row = standing.get(s)
        lines.append(metric("github_mgmt_apply_refused", labels, 1 if row else 0))
        lines.append(metric("github_mgmt_apply_outside_addresses", labels, row["addresses"] if row else 0))
        if row:
            lines.append(metric("github_mgmt_apply_refused_since_timestamp",
                                dict(labels, since_sha=row["sha"][:8]), row["since"]))
            # floored per SUBJECT, decided once per run: the cold walk was capped and nothing read is
            # older than the run's first failure (its real start may lie in the unread history)
            if _mgmt_floored.get(s, (None,))[0] != row["first_at"]:
                _mgmt_floored[s] = (row["first_at"], _mgmt_walk_floor and not row.get("since_known")
                                    and not any(e[0] < row["first_at"] for e in events))
            lines.append(metric("github_mgmt_apply_since_floored", labels, 1 if _mgmt_floored[s][1] else 0))


_RENOVATE_QUERY = """
query($org:String!, $cursor:String) {
  organization(login:$org) {
    repositories(first:50, after:$cursor, orderBy:{field:NAME, direction:ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        pullRequests(first:__WINDOW__, orderBy:{field:CREATED_AT, direction:DESC}) {
          nodes { headRefName createdAt }
        }
      }
    }
  }
}
""".replace("__WINDOW__", str(RENOVATE_PR_WINDOW))


def renovate_last_pr_per_repo(repos):
    """{repo: epoch of its newest `renovate/*` PR} from the GraphQL repo nodes — a repo with no
    such PR among its RENOVATE_PR_WINDOW newest PRs (any state, any label) emits NOTHING (absent ≠
    zero: the alert reads the org-wide max, and a repo Renovate is not installed on — or one whose
    last Renovate PR fell out of the window — must not read as 'stalled since 1970')."""
    out = {}
    for repo in repos:
        if not repo:
            continue
        for pr in (repo.get("pullRequests") or {}).get("nodes") or []:
            if pr and (pr.get("headRefName") or "").startswith(RENOVATE_HEAD_PREFIX):
                out[repo["name"]] = max(out.get(repo["name"], 0), epoch(pr["createdAt"]))
    return out


def collect_renovate_liveness(lines):
    """FU-125 / #502 acceptance 3: `github_renovate_last_pr_timestamp` per repo — the created-at
    epoch of the newest PR Renovate opened there among the repo's RENOVATE_PR_WINDOW newest PRs
    (open OR closed, any label — security PRs are labelled `security`, not `dependencies`; a merge
    is still evidence it ran).
    The 2026-08-01 finding was 115 GREEN workflow runs and zero PRs: the workflow's own verdict is
    worthless as a liveness signal, only Renovate's OUTPUT counts. `RenovateSilent` reads
    `time() - max(...)`; `dependencyDashboard` stays off by ruling (2026-08-18), so this gauge is the
    ONLY liveness signal — never dashboard-issue-exists."""
    lines += [
        "# TYPE github_renovate_last_pr_timestamp gauge",
        "# HELP github_renovate_last_pr_timestamp Created-at epoch of the newest PR Renovate opened on the repo (head renovate/*, any state, any label) among the repo's 30 newest PRs. Absent = no Renovate PR in that window (not installed, or older than the window) — never a stale value; the org-wide liveness is max() over repos.",
    ]
    cursor = None
    last = {}
    for _ in range(20):  # 20 × 50 repos hard cap
        data = graphql(_RENOVATE_QUERY, {"org": ORG, "cursor": cursor})
        repos = data["organization"]["repositories"]
        last.update(renovate_last_pr_per_repo(repos["nodes"] or []))
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]
    else:
        # past the cap with pages left: those repos get no series, which reads exactly like "Renovate
        # not installed there" — say so rather than stay silent (PR#2028 review follow-up)
        print("renovate-liveness: repo walk hit the 20-page cap with hasNextPage=true — repos beyond it "
              "publish no github_renovate_last_pr_timestamp", flush=True)
    for repo, ts in sorted(last.items()):
        lines.append(metric("github_renovate_last_pr_timestamp", {"owner": ORG, "repo": repo}, ts))


def coverage_lines(declared):
    """The dependency-coverage.json → per-class gauge lines (pure; the self-test drives it)."""
    lines = [
        "# TYPE github_dependency_coverage_rows gauge",
        "# HELP github_dependency_coverage_rows Pinned dependencies (rows) in the class — docs/dependency-upgrades.md §The dependency inventory, generated by scripts/dependency-coverage.py (homelab#1992).",
        "# TYPE github_dependency_coverage_gap_rows gauge",
        "# HELP github_dependency_coverage_gap_rows Rows in the class with at least one ⚠ column (proposer/merge gate/deploy edge/detector/revert/canary missing) — the register's open-gap count.",
        "# TYPE github_dependency_coverage_complete gauge",
        "# HELP github_dependency_coverage_complete 1 when the class row has no ⚠ column and a proof exists (the owner rule's first half); recency is the alert's arithmetic on _last_proven_timestamp.",
        "# TYPE github_dependency_coverage_last_proven_timestamp gauge",
        "# HELP github_dependency_coverage_last_proven_timestamp Epoch of the class's newest end-to-end proof (a merged proposer PR, or the capability-ledger date for the substrate). Absent = never proven.",
    ]
    for cls in declared.get("classes") or []:
        labels = {"class": str(cls["id"]), "class_name": cls["name"]}
        lines.append(metric("github_dependency_coverage_rows", labels, cls["rows"]))
        lines.append(metric("github_dependency_coverage_gap_rows", labels, cls["gap_rows"]))
        lines.append(metric("github_dependency_coverage_complete", labels, 1 if cls["complete"] else 0))
        if cls.get("last_proven"):
            lines.append(metric("github_dependency_coverage_last_proven_timestamp", labels, epoch(cls["last_proven"])))
    return lines


def collect_dependency_coverage(lines):
    """homelab#1992: republish the generated coverage table's per-class facts. The JSON is a
    committed artifact of `devbox run dependency-coverage` (the github-apps.json pattern: the
    ConfigMap hash rolls the pod on every regeneration), so this collector makes no API call —
    an unreadable file publishes nothing (absent ≠ zero)."""
    try:
        declared = json.load(open(COVERAGE_DECLARED))
    except Exception as exc:
        print(f"dependency-coverage: declared file unreadable: {exc}", flush=True)
        return
    lines += coverage_lines(declared)


def collect_issue_lifecycle(lines):
    """Leg 2 of #628: issue-lifecycle series (queued→done wall) per closed issue.

    For issues CLOSED since the last poll, emit `github_issue_queued_at` / `github_issue_done_at`
    per (repo, issue) from the label-event timeline. The agent/queued first-applied timestamp is
    the queued_at; the close time is the done_at. Re-queues keep the FIRST queued epoch (the
    platform throughput board joins this against agent_run_* for LLM-vs-platform split).

    Uses server-side `since` filter on `updated_at` to reduce API quota usage (GitHub's Issues
    List endpoint filters by updated_at, and closing an issue updates it)."""
    global _errors
    since = (datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    all_repos = [r for r in gh_paged(f"/orgs/{ORG}/repos?type=all", None) if not r["archived"]]
    repos = [r["name"] for r in all_repos]
    lines += [
        "# TYPE github_issue_queued_at gauge",
        "# HELP github_issue_queued_at Epoch when the issue first received agent/queued label.",
        "# TYPE github_issue_done_at gauge",
        "# HELP github_issue_done_at Epoch when the issue was closed (the wall time for queued→done).",
    ]
    for repo in repos:
        # Fetch closed issues with server-side since filter on updated_at
        path = f"/repos/{ORG}/{repo}/issues?state=closed&sort=updated&direction=desc&since={since}"
        try:
            window_cutoff = epoch(since)
            for issue in gh_paged(path, None):
                if not issue or issue.get("pull_request"):
                    continue  # skip PRs (they appear in issues list too)
                number = issue.get("number")
                closed_at = issue.get("closed_at")
                if not (number and closed_at):
                    continue
                # Filter to window: only issues closed within WINDOW_HOURS
                if epoch(closed_at) < window_cutoff:
                    continue
                # Get label timeline for this issue to find first agent/queued application
                try:
                    events = list(gh_paged(f"/repos/{ORG}/{repo}/issues/{number}/events?", None))
                    if not events:
                        continue
                    queued_at = None
                    for event in events:
                        if (event.get("event") == "labeled" and
                            (event.get("label") or {}).get("name") == "agent/queued"):
                            # First labeled event with agent/queued — record the epoch and stop
                            created = event.get("created_at")
                            if created and not queued_at:
                                queued_at = epoch(created)
                    if queued_at is not None:
                        labels = {
                            "owner": ORG,
                            "repo": repo,
                            "number": number,
                        }
                        lines.append(metric("github_issue_queued_at", labels, queued_at))
                        lines.append(metric("github_issue_done_at", labels, epoch(closed_at)))
                except Exception as exc:
                    _errors += 1
                    print(f"collect_issue_lifecycle: failed to fetch events for {ORG}/{repo}#{number}: {exc}", flush=True)
        except Exception as exc:
            _errors += 1
            print(f"collect_issue_lifecycle: failed to fetch issues for {ORG}/{repo}: {exc}", flush=True)


_MERGED_REPOS_QUERY = """
query($org:String!, $cursor:String) {
  organization(login:$org) {
    repositories(first:100, after:$cursor, orderBy:{field:NAME, direction:ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { name pushedAt }
    }
  }
}
"""
_MERGED_QUERY = """
query($org:String!, $repo:String!, $cursor:String) {
  repository(owner:$org, name:$repo) {
    pullRequests(first:100, after:$cursor, states:MERGED, orderBy:{field:UPDATED_AT, direction:DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number createdAt mergedAt updatedAt author { login } mergedBy { login } }
    }
  }
}
"""


def merged_author_kind(login):
    """Who opened a PR, by login: the operator's interactive sessions (`seat`), the in-cluster agent
    Apps (`worker`), the dependency bot, the deploy bot, or anyone else (`other`: another bot, another
    person, or a deleted account, which GitHub returns as a null author)."""
    login = login or "ghost"
    if login == OPERATOR_LOGIN:
        return "seat"
    if "homelab-agent" in login or "homelab-intake" in login:
        return "worker"
    if "renovate" in login:
        return "renovate"
    if "deploy" in login:
        return "deploy"
    return "other"


def merged_window_since(now):
    """First UTC day of the window: MERGED_WINDOW_DAYS full days before today. The window is those
    days plus today so far."""
    today = datetime.fromtimestamp(now, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((today - timedelta(days=MERGED_WINDOW_DAYS)).timestamp())


def walk_merged_prs(now):
    """Every PR of the org merged inside the window, as GraphQL nodes, each once. Fails closed: any
    GraphQL error entry, null node or null node list raises, because an undercount must never be
    published as the figure. (A null `author` or `mergedBy` on a readable PR is not partial data:
    it is how GitHub returns a deleted account.)"""
    since = merged_window_since(now)
    repos, cursor = [], None
    for _ in range(20):  # 20 × 100 repos hard cap
        data = graphql(_MERGED_REPOS_QUERY, {"org": ORG, "cursor": cursor}, strict=True)
        page = ((data or {}).get("organization") or {}).get("repositories")
        if page is None or page.get("nodes") is None or any(r is None for r in page["nodes"]):
            raise RuntimeError("merged-window: the repo list came back partial")
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    else:
        raise RuntimeError("merged-window: more than 2000 repos, the repo walk was cut")
    merged = {}
    for repo in repos:
        if not repo.get("pushedAt") or epoch(repo["pushedAt"]) < since:
            continue  # nothing pushed inside the window, so nothing merged inside it
        cursor = None
        for _ in range(200):  # 200 × 100 PRs per repo hard cap
            data = graphql(_MERGED_QUERY, {"org": ORG, "repo": repo["name"], "cursor": cursor}, strict=True)
            page = ((data or {}).get("repository") or {}).get("pullRequests")
            if page is None or page.get("nodes") is None or any(n is None for n in page["nodes"]):
                raise RuntimeError(f"merged-window: {repo['name']} pull requests came back partial")
            nodes = page["nodes"]
            for n in nodes:
                if n.get("mergedAt") and epoch(n["mergedAt"]) >= since:
                    # keyed: a PR updated mid-walk can move across a page boundary and be seen twice
                    merged[(repo["name"], n["number"])] = n
            # ordered by last update, newest first: a PR merged inside the window was updated inside it
            if not page["pageInfo"]["hasNextPage"] or not nodes or epoch(nodes[-1]["updatedAt"]) < since:
                break
            cursor = page["pageInfo"]["endCursor"]
        else:
            raise RuntimeError(f"merged-window: {repo['name']} walk hit the 200-page cap")
    return list(merged.values())


def merged_window_lines(prs, now):
    """The window's sample lines from the merged-PR nodes (pure: the self-test drives it)."""
    base = {"owner": ORG, "window_days": MERGED_WINDOW_DAYS}
    by = {}
    for pr in prs:
        by.setdefault(merged_author_kind((pr.get("author") or {}).get("login")), []).append(pr)
    lines = []
    for author, group in sorted(by.items()):
        lines.append(metric("github_pull_requests_merged", {**base, "author": author}, len(group)))
        own = sum(1 for pr in group if (pr.get("mergedBy") or {}).get("login") == OPERATOR_LOGIN)
        lines.append(metric("github_pull_requests_merged_by_operator", {**base, "author": author}, own))
    # "code" is what a person or an agent wrote: the gate latency the site quotes. The dependency bot
    # is its own figure; deploy and other bots have no median anyone reads.
    for name, authors in (("code", ("seat", "worker")), ("renovate", ("renovate",))):
        waits = [epoch(pr["mergedAt"]) - epoch(pr["createdAt"]) for a in authors for pr in by.get(a, [])]
        if waits:
            lines.append(metric("github_pull_request_open_to_merge_median_seconds",
                                {**base, "authors": name}, statistics.median(waits)))
    lines.append(metric("github_pull_requests_merged_window_start_timestamp", base, merged_window_since(now)))
    lines.append(metric("github_pull_requests_merged_measured_timestamp", base, int(now)))
    return lines


def refresh_merged_window_forever():
    """The merged-window thread: walk, cache, sleep. A failed walk keeps the previous result (its
    measured timestamp says how old it is) and retries sooner; it never fails the poll cycle."""
    global _merged_lines
    while True:
        try:
            now = time.time()
            lines = merged_window_lines(walk_merged_prs(now), now)
            with _lock:
                _merged_lines = lines
            wait = MERGED_REFRESH_S
        except Exception as exc:
            print(f"merged-window: walk failed, keeping the previous result: {exc}", flush=True)
            wait = MERGED_RETRY_S
        time.sleep(wait)


def collect_merged_window(lines):
    """Republish the merged-window thread's last complete result. Nothing is emitted before the
    first walk finishes (absent ≠ zero); the reader judges age by the measured timestamp."""
    lines += [
        "# TYPE github_pull_requests_merged gauge",
        "# HELP github_pull_requests_merged Pull requests merged in the org inside the rolling window (window_days full UTC days plus today so far), by who opened them: seat = the operator's interactive sessions, worker = the in-cluster agent Apps, renovate, deploy, other = anyone else.",
        "# TYPE github_pull_requests_merged_by_operator gauge",
        "# HELP github_pull_requests_merged_by_operator Of github_pull_requests_merged, the ones whose merge the operator's own identity performed. The rest were merged by a bot identity.",
        "# TYPE github_pull_request_open_to_merge_median_seconds gauge",
        "# HELP github_pull_request_open_to_merge_median_seconds Median seconds from a PR's creation to its merge inside the window: authors=code is seat + worker PRs (gate latency, not lead time), authors=renovate the dependency bot's.",
        "# TYPE github_pull_requests_merged_window_start_timestamp gauge",
        "# HELP github_pull_requests_merged_window_start_timestamp Epoch of the first UTC day the window counts.",
        "# TYPE github_pull_requests_merged_measured_timestamp gauge",
        "# HELP github_pull_requests_merged_measured_timestamp Epoch of the walk these figures come from. Refreshed every MERGED_REFRESH_SECONDS; a failed walk keeps the previous figures and this timestamp.",
    ]
    with _lock:
        lines += _merged_lines


def _test_merged_window():
    """The window's figures from a recorded handful of merged PRs."""
    def pr(author, created, merged, merged_by):
        return {"author": {"login": author} if author else None, "createdAt": created, "mergedAt": merged,
                "mergedBy": {"login": merged_by} if merged_by else None}
    now = epoch("2027-01-02T15:00:00Z")
    assert merged_window_since(now) == epoch("2026-10-04T00:00:00Z"), "90 full UTC days before today"
    prs = [
        pr(OPERATOR_LOGIN, "2026-12-01T10:00:00Z", "2026-12-01T10:10:00Z", OPERATOR_LOGIN),      # seat, 600 s
        pr("homelab-agents", "2026-12-01T10:00:00Z", "2026-12-01T10:30:00Z", "homelab-merge"),  # worker, 1800 s
        pr("homelab-intake", "2026-12-02T10:00:00Z", "2026-12-02T11:00:00Z", "homelab-merge"),  # worker, 3600 s
        pr("homelab-renovate", "2026-12-03T10:00:00Z", "2026-12-03T10:05:00Z", "homelab-merge"),   # 300 s
        pr("homelab-renovate", "2026-12-03T10:00:00Z", "2026-12-03T10:09:00Z", OPERATOR_LOGIN),    # 540 s
        pr("homelab-deploy", "2026-12-03T10:00:00Z", "2026-12-03T10:01:00Z", "homelab-deploy"),
        pr(None, "2026-12-03T10:00:00Z", "2026-12-03T10:01:00Z", None),                          # deleted account
    ]
    got = dict(line.rsplit(" ", 1) for line in merged_window_lines(prs, now))
    def series(name, **labels):
        return metric(name, {"owner": ORG, "window_days": MERGED_WINDOW_DAYS, **labels}, "").rstrip()
    assert got[series("github_pull_requests_merged", author="seat")] == "1"
    assert got[series("github_pull_requests_merged", author="worker")] == "2", "both agent Apps are workers"
    assert got[series("github_pull_requests_merged", author="renovate")] == "2"
    assert got[series("github_pull_requests_merged", author="deploy")] == "1"
    assert got[series("github_pull_requests_merged", author="other")] == "1", "a deleted author is counted, not dropped"
    assert got[series("github_pull_requests_merged_by_operator", author="renovate")] == "1"
    assert got[series("github_pull_requests_merged_by_operator", author="worker")] == "0"
    assert float(got[series("github_pull_request_open_to_merge_median_seconds", authors="code")]) == 1800, \
        "code = seat + worker: median of 600, 1800, 3600"
    assert float(got[series("github_pull_request_open_to_merge_median_seconds", authors="renovate")]) == 420
    assert got[series("github_pull_requests_merged_measured_timestamp")] == str(now)
    # no seat or worker PR in the window: the code median is absent, never zero
    only_bot = merged_window_lines(prs[3:5], now)
    assert not any('authors="code"' in line for line in only_bot)
    # before the first walk the collector publishes no sample
    global _merged_lines
    saved, _merged_lines = _merged_lines, []
    out = []
    collect_merged_window(out)
    assert all(line.startswith("#") for line in out), "absent until measured"
    _merged_lines = ["x 1"]
    out = []
    collect_merged_window(out)
    assert out[-1] == "x 1"
    _merged_lines = saved

    # ── the walk itself, against a stubbed GitHub: fails closed on anything partial ──────────
    global graphql
    real_graphql = graphql
    repo_page = {"organization": {"repositories": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
        {"name": "alpha", "pushedAt": "2026-12-20T00:00:00Z"},
        {"name": "asleep", "pushedAt": "2026-01-01T00:00:00Z"}]}}}  # no push in the window: never queried
    def node(number, merged, updated):
        return {"number": number, "createdAt": "2026-12-01T00:00:00Z", "mergedAt": merged, "updatedAt": updated,
                "author": {"login": OPERATOR_LOGIN}, "mergedBy": {"login": OPERATOR_LOGIN}}
    def pr_page(nodes, more):
        return {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": more, "endCursor": "c1" if more else None},
                                                "nodes": nodes}}}
    def stub(pages):
        calls = []
        def fake(query, variables, strict=False):
            assert strict, "the merged-window walk must query strictly"
            calls.append(variables)
            if "repositories(" in query:
                return repo_page
            assert variables["repo"] == "alpha", "a repo with no push inside the window is skipped"
            return pages[0 if variables["cursor"] is None else 1]
        return fake, calls
    try:
        # complete: #7 moved from page 1 to page 2 mid-walk and is counted once; #3 merged before the window
        graphql, calls = stub([pr_page([node(9, "2026-12-10T00:00:00Z", "2026-12-10T00:00:00Z"),
                                        node(7, "2026-12-09T00:00:00Z", "2026-12-09T00:00:00Z")], True),
                               pr_page([node(7, "2026-12-09T00:00:00Z", "2026-12-09T00:00:00Z"),
                                        node(3, "2026-09-01T00:00:00Z", "2026-09-01T00:00:00Z")], True)])
        walked = walk_merged_prs(now)
        assert sorted(n["number"] for n in walked) == [7, 9], "each PR once; outside the window dropped"
        assert len(calls) == 3, "stops paging at the first page whose last PR was updated before the window"
        # partial: a null PR node, a null node list, an unreadable repository, a null repo node
        for label, pages in (("null PR node", [pr_page([node(9, "2026-12-10T00:00:00Z", "2026-12-10T00:00:00Z"), None], False)]),
                             ("null node list", [pr_page(None, False)]),
                             ("unreadable repository", [{"repository": None}])):
            graphql, _ = stub(pages)
            try:
                walk_merged_prs(now)
            except RuntimeError:
                pass
            else:
                raise AssertionError(f"merged-window walk must raise on a {label}")
        saved_page = repo_page["organization"]["repositories"]["nodes"]
        repo_page["organization"]["repositories"]["nodes"] = saved_page + [None]
        graphql, _ = stub([pr_page([], False)])
        try:
            walk_merged_prs(now)
        except RuntimeError:
            pass
        else:
            raise AssertionError("merged-window walk must raise on a null repo node")
        repo_page["organization"]["repositories"]["nodes"] = saved_page
    finally:
        graphql = real_graphql
    # strict graphql(): any error entry raises, even beside usable data
    global _urlopen_with_retry
    real_open = _urlopen_with_retry
    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"data": {"x": 1}, "errors": [{"message": "Resource limits exceeded"}]}).encode()
    _urlopen_with_retry = lambda req, timeout=30: _Resp()
    try:
        partial_before = dict(_graphql_partial_total)
        assert graphql("{x}", {}) == {"x": 1}, "the default keeps tolerating partial data"
        try:
            graphql("{x}", {}, strict=True)
        except RuntimeError:
            pass
        else:
            raise AssertionError("strict graphql must raise on an errors entry beside data")
    finally:
        _urlopen_with_retry = real_open
        _graphql_partial_total.clear()
        _graphql_partial_total.update(partial_before)


def _publish_with_self_metrics(published):
    global _body
    self_metrics = [
        "# TYPE github_exporter_errors_total counter",
        f"github_exporter_errors_total {_errors}",
        "# TYPE github_exporter_api_5xx_total counter",
        "# HELP github_exporter_api_5xx_total 5xx answers from api.github.com (REST and GraphQL) seen by this poller, counted before its retry. Report-only: the background rate of lone 5xx errors outside declared incidents.",
        f"github_exporter_api_5xx_total {_api_5xx}",
        "# TYPE github_exporter_last_success_timestamp gauge",
        "# HELP github_exporter_last_success_timestamp Epoch of the last fully successful poll (stale ⇒ token expired/revoked or API down).",
        f"github_exporter_last_success_timestamp {_last_success}",
        "# TYPE github_exporter_duplicate_samples_total counter",
        "# HELP github_exporter_duplicate_samples_total Duplicate sample lines collapsed out of the exposition (#153); >0 = a collector re-emitted a series and the dedup absorbed it — the poller is correct but a duplication path is back.",
        f"github_exporter_duplicate_samples_total {_dupes}",
    ]
    with _lock:
        _body = "\n".join(published + self_metrics) + "\n"


def _run_poll_cycle(collectors):
    """Run one collection cycle: iterate collectors, accumulate/dedupe lines, publish incrementally.

    Returns True iff all collectors succeeded; False if any failed. Updates module globals:
    _body (published lines + self-metrics), _dupes (dedup counter), _last_success (only on success),
    _carryover (per-collector last successful lines).

    Each publish also carries the PREVIOUS successful lines of every collector that hasn't run yet
    this cycle. Without that, the first publish of a cycle dropped all later collectors' series for
    the ~1 min the two GraphQL/Actions walks take, and any scrape landing in that window read
    "No data" on every table riding those series (the agent-running queue panels blinked every
    cycle; diagnosed 2026-08-31: 68/361 range points had github_agent_issue absent while
    collector-1 series were present, errors_total 0). A FAILED collector still publishes nothing
    for its families — its carryover is popped, keeping absent ≠ zero for the alerts."""
    global _body, _errors, _last_success, _first_successful_poll
    accumulated = []  # this cycle's deduped lines so far — dupe counting is per fresh cycle only
    pending = [c.__name__ for c in collectors]  # not yet run this cycle → carryover applies
    ok = True
    for collector in collectors:
        try:
            collector_lines = []
            collector(collector_lines)
            # Accumulate this collector's lines and deduplicate the full body so far
            accumulated.extend(collector_lines)
            before = _dupes
            published = dedupe_exposition(accumulated)  # dedupe the accumulated body
            accumulated = published  # keep only deduped lines for the next collector
            if _dupes > before:
                print(f"exposition: collapsed {_dupes - before} duplicate sample line(s) in {collector.__name__} "
                      f"(github_exporter_duplicate_samples_total={_dupes})", flush=True)
            _carryover[collector.__name__] = collector_lines
            # Clear _first_successful_poll once workflow_runs itself succeeds (not when all collectors do)
            if collector.__name__ == "collect_workflow_runs":
                _first_successful_poll = False
        except Exception as exc:  # keep the other collector alive; alert rides the metrics below
            ok = False
            _errors += 1
            print(f"{collector.__name__} failed: {exc}", flush=True)
            _carryover.pop(collector.__name__, None)  # absent ≠ zero: a failed walk publishes nothing
            published = accumulated
        # Publish: previous cycle's lines for the collectors still pending, then this cycle's fresh
        # lines (carryover first, so a series present in both resolves to the fresh value —
        # dedupe is last-write-wins). Self-metrics always appended, present even during cold start.
        pending.remove(collector.__name__)
        carry = [line for name in pending for line in _carryover.get(name, [])]
        if carry:
            _publish_with_self_metrics(dedupe_exposition(carry + published, count=False))
        else:
            _publish_with_self_metrics(published)
    # Only update _last_success on a fully successful cycle (all collectors succeeded)
    if ok:
        _last_success = int(time.time())
    return ok


def poll_forever():
    collectors = (collect_open_prs, collect_workflow_runs, collect_agent_issues, collect_goals,
                  collect_issue_lifecycle, collect_billing, collect_rate_limits,
                  collect_app_permission_drift, collect_vendor_status, collect_anthropic_status,
                  collect_mgmt_apply, collect_dependency_coverage, collect_renovate_liveness,
                  collect_merged_window, collect_graphql_partial_stats)
    while True:
        _run_poll_cycle(collectors)
        time.sleep(INTERVAL)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/metrics", "/healthz", "/", "/apps", "/apps.md"):
            self.send_error(404)
            return
        with _lock:
            body = _body.encode()
        ctype = "text/plain; version=0.0.4; charset=utf-8"
        if self.path == "/healthz":
            body = b"ok\n"
        elif self.path == "/apps":
            # FU-098: the served (never committed) declared-vs-live Apps page — HTML for humans
            body = _apps_html.encode()
            ctype = "text/html; charset=utf-8"
        elif self.path == "/apps.md":
            body = _apps_md.encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


# ── the goal-walk self-test (#209) ───────────────────────────────────────────────────────────────
# Same shape as the openrouter-proxy's (`python3 …/router.py --self-test`, `devbox run
# router-self-test`): the test lives INSIDE the shipped module and drives the pure functions
# against a RECORDED tree, so what CI checks is the code the ConfigMap ships — not a copy.
# The fixture is the two shapes ADR-102 was validated against: oracle-fleet goal-174 (a tree that
# kept sprouting 3 generations deep after close) and circles#17 (a goal closed on a machine
# "goal met" that production refuted).
# The reverted goal's close date is RELATIVE to now: closed goals age out of the panel after ~30d
# (collect_goals), and a fixed "2026-08-08" crossed that window on 2026-09-08 — the self-test lost
# its verdict="reverted" sample on every tree at once, reddening every open PR (the #953 class).
_RECENT_CLOSE = (datetime.utcnow() - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
_FIXTURE = {
    "name": "oracle-fleet",
    "goalIssues": {"nodes": [
        {"number": 174, "title": "goal-174 — absorbable tier", "state": "OPEN",
         "stateReason": None, "closedAt": None,
         "body": "Some prose about a €99 idea.\n\nBudget: $12.50\nVerdict-authority: kpi\n",
         "labels": {"nodes": [{"name": "task/goal"}]}, "comments": {"totalCount": 7}},
        {"number": 17, "title": "circles P0 MVP", "state": "CLOSED",
         "stateReason": "COMPLETED", "closedAt": _RECENT_CLOSE,
         "body": "Budget: 16\n", "labels": {"nodes": [{"name": "task/goal"},
                                                      {"name": "goal/reverted"}]}},
        {"number": 3, "title": "ancient goal", "state": "CLOSED", "stateReason": "NOT_PLANNED",
         "closedAt": "2020-01-01T00:00:00Z", "body": "Budget: 5\n", "labels": {"nodes": []}},
        {"number": 40, "title": "unfunded goal", "state": "OPEN", "stateReason": None,
         "closedAt": None, "body": "no machine line here\n", "labels": {"nodes": []}},
    ]},
    "issueTree": {"pageInfo": {"hasNextPage": True}, "nodes": [
        {"number": 174, "state": "CLOSED", "createdAt": "2026-08-01T00:00:00Z",
         "closedAt": "2026-08-07T00:00:00Z", "parent": None},
        {"number": 175, "state": "CLOSED", "createdAt": "2026-08-01T00:00:00Z",
         "closedAt": "2026-08-02T00:00:00Z", "parent": {"number": 174}},   # child, depth 1
        {"number": 176, "state": "OPEN", "createdAt": "2026-08-01T00:00:00Z",
         "closedAt": None, "parent": {"number": 174}},                      # post-launch, depth 1
        {"number": 177, "state": "OPEN", "createdAt": "2026-08-03T00:00:00Z",
         "closedAt": None, "parent": {"number": 175}},                      # sprout, depth 2
        {"number": 178, "state": "CLOSED", "createdAt": "2026-08-03T00:00:00Z",
         "closedAt": "2026-08-04T00:00:00Z", "parent": {"number": 176}},    # sprout, depth 2
        {"number": 179, "state": "OPEN", "createdAt": "2026-08-05T00:00:00Z",
         "closedAt": None, "parent": {"number": 177}},                      # sprout, depth 3
        {"number": 17, "state": "CLOSED", "createdAt": "2026-07-01T00:00:00Z",
         "closedAt": "2026-08-08T10:00:00Z", "parent": None},
        {"number": 29, "state": "OPEN", "createdAt": "2026-07-20T00:00:00Z",
         "closedAt": None, "parent": {"number": 17}},
        {"number": 900, "state": "OPEN", "createdAt": "2026-08-01T00:00:00Z",
         "closedAt": None, "parent": None},                                 # unrelated to any goal
    ]},
}


# ── the queued-age pins (FU-150 OURS half, #284) ─────────────────────────────────────────────────
# The alert that consumes github_workflow_run_queued_since_timestamp lives in the PrometheusRule
# beside this file, and `promtool test rules` cannot read a CR (its rules sit under .spec), so the
# behaviour fixture loads a COPY of the rule. Both halves are pinned here rather than trusted:
# a renamed series, an edited threshold or a fixture left behind fails CI (devbox run
# exporter-self-test) instead of rotting into a fixture that tests something nobody ships.
# The line-scan-not-YAML-parse choice is spend-probe.py's, for its reason: this pod image is
# stdlib-only, and a two-key lookup does not justify vendoring a parser.
_HERE = os.path.dirname(os.path.abspath(__file__))
RULE_FILE = os.path.join(_HERE, "prometheusrule.yaml")
FIXTURE_RULES = os.path.join(_HERE, "queued-age.promtool-rules")
GOALS_FIXTURE_RULES = os.path.join(_HERE, "agent-goals.promtool-rules")
MGMT_FIXTURE_RULES = os.path.join(_HERE, "mgmt-apply.promtool-rules")
COVERAGE_FIXTURE_RULES = os.path.join(_HERE, "dependency-coverage.promtool-rules")
ARMED_BEHIND_FIXTURE_RULES = os.path.join(_HERE, "armed-behind.promtool-rules")
QUEUED_AGE_METRIC = "github_workflow_run_queued_since_timestamp"
_ALERT_RE = re.compile(r"^\s*-\s*alert:\s*(\S+)\s*$")
# homelab#348: the goal registry's arithmetic is RECORDING rules, so the pin needs the same block
# scan keyed on `- record:`. Same shape, one regex apart — hence _rule_block below.
_RECORD_RE = re.compile(r"^\s*-\s*record:\s*(\S+)\s*$")


def _rule_block(path, pattern, name):
    """One rule's block, dedented so the CR and the promtool copy compare as equals.

    Comments and blank lines are dropped (the CR carries the reasoning, the fixture carries the
    runnable copy); everything the rule MEANS — expr, for, labels, annotations — must match."""
    out, indent, capturing = [], 0, False
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            match = pattern.match(line)
            if match:
                if capturing:
                    break              # the next rule starts: this block is complete
                if match.group(1) != name:
                    continue
                capturing, indent = True, len(line) - len(line.lstrip())
                out.append(line.strip())
                continue
            if not capturing:
                continue
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if len(line) - len(line.lstrip()) <= indent:
                break                  # dedented out of the rule
            out.append(line[indent:].rstrip())
    return out


def alert_rule(path, name):
    """One alert's rule block (see _rule_block)."""
    return _rule_block(path, _ALERT_RE, name)


def record_rule(path, name):
    """One recording rule's block (see _rule_block)."""
    return _rule_block(path, _RECORD_RE, name)


def _test_poll_forever_incremental_cycles():
    """Test _run_poll_cycle()'s incremental-cycle behavior (#676).

    Verifies that (a) _body grows monotonically across collectors, (b) _dupes counts
    each real duplicate exactly once per cycle (the #669 round-2 regression), and
    (c) _last_success advances only on a fully-successful cycle; plus the carryover
    semantics (the 2026-08-31 no-data-blink fix): (d) mid-cycle, a not-yet-rerun
    collector's previous series stay published, and (e) a FAILED collector's series
    vanish — absent ≠ zero survives. The test calls the real _run_poll_cycle() seam
    with fake collectors, asserting on MODULE GLOBALS."""
    global _body, _dupes, _last_success, _first_successful_poll, _errors, _carryover
    saved_time = time.time
    saved_first_successful_poll = _first_successful_poll
    saved_body = _body
    saved_dupes = _dupes
    saved_last_success = _last_success
    saved_errors = _errors
    saved_carryover = _carryover

    cycle_times = [1000.0]  # mutable clock for time.time() mock
    def _mock_time():
        return cycle_times[0]

    # Simulated collectors that emit lines with intentional duplicates
    def _collector1(lines):
        """First collector: emits 2 unique lines and 1 duplicate."""
        lines.append("# TYPE test_metric gauge")
        lines.append("test_metric{job=\"job1\"} 1")
        lines.append("test_metric{job=\"job2\"} 2")
        lines.append("test_metric{job=\"job1\"} 1")  # duplicate of job1

    def _collector2(lines):
        """Second collector: emits 2 unique lines, 1 duplicate from collector1."""
        lines.append("test_metric{job=\"job3\"} 3")
        lines.append("test_metric{job=\"job4\"} 4")
        lines.append("test_metric{job=\"job1\"} 1")  # duplicate from collector1

    def _collector3(lines):
        """Third collector: emits 1 unique line, 1 duplicate from collector2."""
        lines.append("test_metric{job=\"job5\"} 5")
        lines.append("test_metric{job=\"job3\"} 3")  # duplicate from collector2

    def _collector_fail(lines):
        """Failing collector: raises an exception."""
        raise RuntimeError("simulated collector failure")

    def _collector2_expects_carryover(lines):
        """Runs where _collector2 would: by now only _collector1 has re-run this cycle, so
        _collector3's PREVIOUS series (job5) must still be in the published body (d)."""
        assert 'test_metric{job="job5"} 5' in _body, \
            "carryover: collector3's previous series must survive collector1's mid-cycle publish"
        _collector2(lines)

    def _collector3_fails(lines):
        raise RuntimeError("simulated collector3 failure")
    _collector3_fails.__name__ = _collector3.__name__  # fail the collector that HAS carryover

    try:
        time.time = _mock_time

        # Test cycle 1: all collectors succeed
        _dupes = 0
        _body = "# initial\n"
        _last_success = 0
        _errors = 0
        _carryover = {}
        cycle_times[0] = 1000.0

        # Call the real _run_poll_cycle() with fake collectors
        ok = _run_poll_cycle((_collector1, _collector2, _collector3))

        # Cycle 1: all succeed, so ok should be True and _last_success should advance
        assert ok is True, "cycle 1 should succeed"
        assert _last_success == 1000, "_last_success should advance on full success (was 0, now should be 1000)"
        assert _dupes > 0, "collector1 should find duplicates (job1 appears twice)"
        assert len(_body) > len("# initial\n"), "_body should grow after cycle 1"

        # Test cycle 2: one collector fails — _last_success should NOT advance
        _dupes = 0
        _body = "# cycle 2\n"
        _last_success = 0  # reset
        _errors = 0
        cycle_times[0] = 2000.0

        # Run a cycle with a failure in the middle
        ok = _run_poll_cycle((_collector1, _collector_fail, _collector3))

        # Cycle 2: failure occurred, so ok should be False and _last_success should still be 0
        assert ok is False, "cycle 2 should fail"
        assert _last_success == 0, "_last_success should NOT advance when a collector fails"
        assert _errors > 0, "_errors should increment on collector failure"

        # Test cycle 3: all succeed again — _last_success should advance
        _dupes = 0
        _body = "# cycle 3\n"
        _last_success = 0  # reset
        _errors = 0
        cycle_times[0] = 3000.0

        ok = _run_poll_cycle((_collector1, _collector2, _collector3))

        # Cycle 3: all succeed, so ok should be True and _last_success should advance
        assert ok is True, "cycle 3 should succeed"
        assert _last_success == 3000, "_last_success should advance on full success (was 0, now should be 3000)"

        # Test cycle 4 (d): mid-cycle, collector3's previous series must still be published —
        # the probe collector asserts on _body from inside the cycle.
        cycle_times[0] = 4000.0
        ok = _run_poll_cycle((_collector1, _collector2_expects_carryover, _collector3))
        assert ok is True, "cycle 4 should succeed (carryover probe asserts inside)"

        # Test cycle 5 (e): the collector WITH carryover fails — its series must vanish
        # (absent ≠ zero), while the successful collectors' series stay.
        cycle_times[0] = 5000.0
        ok = _run_poll_cycle((_collector1, _collector2, _collector3_fails))
        assert ok is False, "cycle 5 should fail"
        assert 'test_metric{job="job5"} 5' not in _body, \
            "a failed collector's carryover must be dropped — absent ≠ zero"
        assert 'test_metric{job="job2"} 2' in _body, "successful collectors' series must stay"

    finally:
        time.time = saved_time
        _first_successful_poll = saved_first_successful_poll
        _body = saved_body
        _dupes = saved_dupes
        _last_success = saved_last_success
        _errors = saved_errors
        _carryover = saved_carryover


def _parse_closing_issue(body):
    """Extract a closing-issue number from a PR body using GitHub's closing-keyword convention.

    Returns the issue number as int, or None if no closing keyword is found.
    The leading-edge anchor ((?:^|[^a-z])) prevents false matches on words like
    'prefixes', 'unresolved', or 'disclosed' that contain the keyword as a substring.
    """
    if not body:
        return None
    m = re.search(
        r"(?i)(?:^|[^a-z])(?:clos|fix|resolv)(?:e[ds]?|ing)?\s+#(\d+)", body)
    return int(m.group(1)) if m else None


def _test_blocked_on_grammar():
    """The copied marker reader against the scan's own (homelab#5812). The bodies are the rows of
    "Where does a `blocked-on:` marker count?" in islands/scan/specs/github-grammar.md."""
    src = os.path.join(_HERE, "..", "..", "..", "islands", "scan", "src")
    sys.path.insert(0, src)
    try:
        from scan_island import grammar
    finally:
        sys.path.remove(src)
    assert (BLOCKED_ON.pattern, BLOCKED_ON.flags) == (grammar.BLOCKED_ON.pattern, grammar.BLOCKED_ON.flags), \
        "the blocked-on pattern differs from islands/scan/src/scan_island/grammar.py"
    other = "teststuffstash/agent-runtime"
    url = "https://github.com/teststuffstash/agent-runtime/issues/181"
    cases = {
        "line1": ["blocked-on: human"],
        "mid": ["a\nb\nblocked-on: issue=7"],
        "absent": ["no marker"],
        "quoted": ["> blocked-on: human"],
        "marker-read-graphql-drained": ["blocked-on: human"],
        "mid-line-mention-inert": ["the ruling said blocked-on: human yesterday"],
        "older-marker-under-newer-comment": ["blocked-on: human", "no marker"],
        "other-repository-issue": [f"blocked-on: issue={other}#181"],
        "other-repository-pr": [f"blocked-on: pr={other}#215"],
        "repository-without-owner": ["blocked-on: issue=agent-runtime#181"],
        "url-is-no-marker": [f"blocked-on: issue={url}"],
        # beyond the table: the last line of a comment wins, a newer comment replaces, CRLF bodies
        "last-line-wins": ["blocked-on: issue=1\nblocked-on: pr=2"],
        "newer-replaces": ["blocked-on: issue=1", "blocked-on: human"],
        "newer-invalid-replaces": ["blocked-on: issue=1", "blocked-on: nobody"],
        "crlf": ["blocked-on: issue=7\r\nmore"],
    }
    for name, tail in cases.items():
        bodies = ["recorded comment"] + tail
        ours, theirs = newest_blocked_on(bodies), grammar.newest_blocked_on(bodies)
        assert ours == theirs, f"blocked-on case {name}: exporter {ours} != scan {theirs}"


def _test_blocked_on_series():
    """github_pull_request_blocked_on through collect_open_prs, against a stubbed GitHub."""
    stubbed = ("gh", "graphql", "_goal_fields_ok", "_open_prs_prev", "_queued_prev", "_blocked_on_cache")
    saved = {name: globals()[name] for name in stubbed}
    old, new = "2026-01-01T00:00:00Z", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pr = {"number": 7, "isDraft": False, "createdAt": old, "updatedAt": old, "reviewDecision": "CHANGES_REQUESTED",
          "baseRefName": "master", "headRefName": "fix/issue-1-x", "headRefOid": "",
          "commits": {"nodes": [{"commit": {"committedDate": old, "statusCheckRollup": {"state": "SUCCESS"}}}]}}
    world = {"comments": [], "targets": {}}
    reads = []

    def fake_gh(path, token=None):
        reads.append(path)
        if "/issues/7/comments" in path:
            if world["comments"] is None:
                raise RuntimeError("502")
            return [{"id": i, "body": body} for i, body in enumerate(world["comments"])]
        if "/actions/runs" in path:
            return {"workflow_runs": []}
        return {"state": world["targets"][path]}  # unknown path (wrong number, pr= on an issue) raises

    def poll(pull):
        reads.clear()
        globals()["graphql"] = lambda q, v: {"organization": {"repositories": {
            "nodes": [{"name": "r", "pullRequests": {"nodes": [pull] if pull else []}}],
            "pageInfo": {"hasNextPage": False, "endCursor": None}}}}
        lines = []
        collect_open_prs(lines)
        return [ln for ln in lines if ln.startswith("github_pull_request_blocked_on{")]

    def series(target):
        return [metric("github_pull_request_blocked_on",
                       {"owner": ORG, "repo": "r", "number": 7, "target": target}, 1)]

    def comment_reads():
        return sum("/comments" in path for path in reads)

    def fresh(pull, *comments, **targets):
        _blocked_on_cache.clear()
        world["comments"] = list(comments)
        world["targets"] = {f"/repos/{ORG}/r/{k.replace('_', '/')}": v for k, v in targets.items()}
        return poll(pull)

    try:
        globals().update(gh=fake_gh, _goal_fields_ok=False, _open_prs_prev={}, _queued_prev={}, _blocked_on_cache={})
        # line 2: open / closed, for both kinds and both spellings
        assert fresh(pr, "blocked-on: issue=3", issues_3="open") == series("open")
        assert fresh(pr, "blocked-on: pr=4", pulls_4="closed") == []  # closed or merged
        assert fresh(pr, "blocked-on: issue=3", issues_3="closed") == []
        _blocked_on_cache.clear()
        world.update(comments=["blocked-on: pr=o/other#9"], targets={"/repos/o/other/pulls/9": "open"})
        assert poll(pr) == series("open")
        # line 3: a target that cannot be read
        assert fresh(pr, "blocked-on: pr=3", issues_3="open") == series("unreadable")
        assert fresh(pr, "blocked-on: issue=99") == series("unreadable")
        # line 4: human, outside the grammar, none; a newer marker replaces the older
        for comments in (["blocked-on: human"], ["blocked-on: nobody"], [], ["blocked-on: issue=3", "blocked-on: human"]):
            assert fresh(pr, *comments, issues_3="open") == [], comments
        # line 1: only an idle worker PR with changes requested or failed CI is read at all
        red = {"nodes": [{"commit": {"committedDate": old, "statusCheckRollup": {"state": "FAILURE"}}}]}
        for change, read in (({"reviewDecision": "REVIEW_REQUIRED"}, False), ({"updatedAt": new}, False),
                             ({"headRefName": "spike/x"}, False),
                             ({"reviewDecision": "REVIEW_REQUIRED", "commits": red}, True)):
            got = fresh({**pr, **change}, "blocked-on: issue=3", issues_3="open")
            assert (got, comment_reads()) == ((series("open"), 1) if read else ([], 0)), (change, got)
        # line 5: unreadable comments: no series, and the next poll tries again
        _blocked_on_cache.clear()
        world["comments"] = None
        assert poll(pr) == [] and comment_reads() == 1
        world["comments"] = ["blocked-on: issue=3"]
        assert poll(pr) == series("open") and comment_reads() == 1
        # line 6: no second comments read until updatedAt moves; one target read per poll
        assert poll(pr) == series("open") and comment_reads() == 0
        assert reads.count(f"/repos/{ORG}/r/issues/3") == 1, reads
        world["comments"] = ["blocked-on: human"]
        assert poll({**pr, "updatedAt": "2026-01-02T00:00:00Z"}) == [] and comment_reads() == 1
        poll(None)
        assert not _blocked_on_cache, "a PR that left the open set is dropped from the cache"
    finally:
        globals().update(saved)


def self_test():
    """`python3 github-exporter.py --self-test` — the descendant walk against a recorded tree."""
    assert parse_budget_usd("Budget: $12.50\n") == 12.5
    assert parse_budget_usd("budget:  €12\n") == 12.0, "currency stripped, number read as USD"
    assert parse_budget_usd("Budget: 16\nBudget: 99\n") == 16.0, "FIRST line wins (ADR-102)"
    assert parse_budget_usd("Budget: to be decided\n") is None, "unreadable ⇒ absent, never 0"
    assert parse_budget_usd(None) is None and parse_budget_usd("") is None

    _test_blocked_on_grammar()
    _test_blocked_on_series()
    _test_merged_window()

    # ── #1137: closing-keyword regex coverage ────────────────────────────────────────────────────
    # All 12 closing-keyword forms (3 roots × 4 inflections) must parse.
    _closing_forms = [
        "close", "closes", "closed", "closing",
        "fix", "fixes", "fixed", "fixing",
        "resolve", "resolves", "resolved", "resolving",
    ]
    for kw in _closing_forms:
        assert _parse_closing_issue(f"This PR {kw} #456") == 456, \
            f"'{kw}' must parse as closing keyword"
    # Also test at line start (no leading space)
    assert _parse_closing_issue("Fixes #789") == 789, "line-start keyword must parse"
    assert _parse_closing_issue("Closes #789") == 789, "line-start keyword must parse"
    assert _parse_closing_issue("Resolves #789") == 789, "line-start keyword must parse"
    # Negative controls: no keyword, non-closing refs, and false-positive substrings
    assert _parse_closing_issue("Just a reference to #456") is None, \
        "bare #N with no keyword must NOT parse"
    assert _parse_closing_issue("Refs #456") is None, \
        "'Refs #N' must NOT parse as closing"
    assert _parse_closing_issue("prefixes #456") is None, \
        "'prefixes #N' must NOT parse (false positive from unanchored regex)"
    assert _parse_closing_issue("unresolved #456") is None, \
        "'unresolved #N' must NOT parse (false positive from unanchored regex)"
    assert _parse_closing_issue("disclosed #456") is None, \
        "'disclosed #N' must NOT parse (false positive from unanchored regex)"
    assert _parse_closing_issue(None) is None, "None body must return None"
    assert _parse_closing_issue("") is None, "empty body must return None"
    assert _parse_closing_issue("No numbers here") is None, \
        "body with no #N must return None"

    # Cycle safety: the seen-set must terminate a parent graph that points back at itself.
    assert descendants_by_depth({1: 2, 2: 1}, 1) == {2: 1}, "cycle must terminate"
    assert descendants_by_depth({}, 174) == {}

    # Hermetic: seed the stacks.json cache (fresh `at` ⇒ no refresh) so the test never touches the
    # network, and assert the `stack` label the convergence tile groups by.
    _stacks_cache.update({"at": time.monotonic(), "map": {},
                          "stack_of": {"oracle-fleet": "oracle", "circles": "circles"}})
    assert stack_of("oracle-fleet") == "oracle"
    assert stack_of("some-unclaimed-repo") == "unknown", "unattributed, not folded into a stack"

    # #5543: the pair follows membership alone. The lookup reads a real stacks file (file://), so
    # the flag's three states (false, absent, true — stacks off, bare, on) go through its own read
    # rather than a hand-set map.
    global STACKS_URL
    saved_stacks_url, saved_cache = STACKS_URL, dict(_stacks_cache)
    STACKS_URL = "file://" + os.path.abspath(os.path.join(
        _HERE, "..", "..", "..", "agents", "replay", "fixtures", "ring-stack", "exporter-stacks.json"))
    _stacks_cache["at"] = None
    try:
        for name in ("off", "bare", "on"):
            assert stack_loop_ns(f"{name}-repo") == {"stack": name, "loop_ns": f"{name}-agents"}, name
        assert stack_loop_ns("some-unclaimed-repo") is None
    finally:
        STACKS_URL = saved_stacks_url
        _stacks_cache.update(saved_cache)

    _GOAL_TREES.clear()
    ingest_goal_tree("oracle-fleet", _FIXTURE)
    tree = _GOAL_TREES["oracle-fleet"]
    depths = descendants_by_depth(tree["parent"], 174)
    assert depths == {175: 1, 176: 1, 177: 2, 178: 2, 179: 3}, depths
    assert 900 not in depths, "an issue outside the tree is not a descendant"

    lines = []
    collect_goals(lines)
    body = "\n".join(dedupe_exposition(lines))

    def has(sample):
        assert sample in body, f"missing sample: {sample}\n--- exposition ---\n{body}"

    has('goal_budget_usd{goal="174",owner="teststuffstash",project="oracle-fleet",stack="oracle"} 12.5')
    has('goal_descendants_open{goal="174",owner="teststuffstash",project="oracle-fleet",stack="oracle"} 3')
    has('goal_timeline_comments{goal="174",owner="teststuffstash",project="oracle-fleet",stack="oracle"} 7')
    # a node without the comments field (the pre-#comments query shape, or a partial read) emits NO series — absent, never 0
    assert 'goal_timeline_comments{goal="17"' not in body, "goal 17 has no comments field and must not emit a count"
    has('goal_descendants_closed{goal="174",owner="teststuffstash",project="oracle-fleet",stack="oracle"} 2')
    has('goal_sprouts_filed_total{goal="174",owner="teststuffstash",project="oracle-fleet",stack="oracle"} 3')
    has('goal_tree_truncated{owner="teststuffstash",project="oracle-fleet",stack="oracle"} 1')
    # The goal itself is a member at depth 0 — its own rounds spend the same budget.
    has('goal_descendant_info{depth="0",goal="174",issue="174",owner="teststuffstash",project="oracle-fleet",stack="oracle"} 1')
    has('goal_descendant_info{depth="3",goal="174",issue="179",owner="teststuffstash",project="oracle-fleet",stack="oracle"} 1')
    # Verdict: a goal/* terminal label wins over the GitHub close reason; an open goal is "open";
    # a goal with no parsable Budget: line emits NO budget series at all.
    has('verdict="reverted"')
    has('verdict="open"')
    assert 'goal="40"' in body and 'goal_budget_usd{goal="40"' not in body, \
        "an unfunded goal must emit no budget series"
    assert 'goal="3"' not in body, "a goal closed >30d ago ages out of the panel"
    assert body.count("goal_verdict{") == 3, body.count("goal_verdict{")

    # Whatever the collectors build, the exposition may never carry a series twice (#153).
    before = _dupes
    dedupe_exposition(lines)
    assert _dupes == before, "the goal collector emitted a duplicate series"

    # The fallback query must be a VALID document: "all variables used" means the goal variable
    # declarations have to disappear with the fields they served.
    assert "$goals" not in _PR_QUERY_BASE and "$issues" not in _PR_QUERY_BASE
    assert "goalIssues" not in _PR_QUERY_BASE and "goalIssues" in _GOAL_QUERY
    assert "__GOAL_FIELDS__" not in _GOAL_QUERY and "pullRequests" not in _GOAL_QUERY
    # …and only a permanent rejection may latch it. "API rate limit exceeded" must NOT.
    assert is_transient_graphql_error(RuntimeError("API rate limit exceeded for installation"))
    assert is_transient_graphql_error(RuntimeError("Something went wrong, please try again"))
    assert not is_transient_graphql_error(
        RuntimeError("Field 'parent' doesn't exist on type 'Issue'"))

    # ── the updater edge (ADR-111 / homelab#743): armed ∧ green ∧ BEHIND rings /update-pr ────────
    global UPDATE_PR_WEBHOOK_URL
    saved_update_url = UPDATE_PR_WEBHOOK_URL
    saved_urlopen_behind = urllib.request.urlopen
    _behind_posts = []

    class _BehindResp:
        def read(self):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def _capture_behind(req, timeout=30):
        _behind_posts.append(json.loads(req.data.decode()))
        return _BehindResp()

    try:
        UPDATE_PR_WEBHOOK_URL = "http://updater.test/update-pr"
        urllib.request.urlopen = _capture_behind
        _behind_dispatched.clear()
        fire = dict(merge_state="BEHIND", ci_state="success", armed=True)
        maybe_dispatch_behind("oracle-fleet", 101, "a" * 40, **fire)
        assert _behind_posts == [{"repo": "oracle-fleet", "number": "101", "head_sha": "a" * 40}], \
            _behind_posts
        maybe_dispatch_behind("oracle-fleet", 101, "a" * 40, **fire)
        assert len(_behind_posts) == 1, "same behind head must dedup — one ring per head"
        maybe_dispatch_behind("oracle-fleet", 101, "b" * 40, **fire)
        assert len(_behind_posts) == 2, "a NEW head that is still behind rings again"
        # No-fire rows: armed∧green∧CURRENT (the issue's explicit one), unarmed, red, and no URL.
        maybe_dispatch_behind("oracle-fleet", 102, "c" * 40,
                              merge_state="CLEAN", ci_state="success", armed=True)
        maybe_dispatch_behind("oracle-fleet", 103, "d" * 40,
                              merge_state="BEHIND", ci_state="success", armed=False)
        maybe_dispatch_behind("oracle-fleet", 104, "e" * 40,
                              merge_state="BEHIND", ci_state="failure", armed=True)
        assert len(_behind_posts) == 2, "CURRENT / unarmed / red must not ring"
        maybe_dispatch_behind("oracle-fleet", 105, "f" * 40,
                              merge_state="BEHIND", ci_state="none", armed=True)
        assert len(_behind_posts) == 3, "a checkless BEHIND armed PR rings (over-approx is fine)"
        UPDATE_PR_WEBHOOK_URL = ""
        maybe_dispatch_behind("oracle-fleet", 106, "0" * 40, **fire)
        assert len(_behind_posts) == 3, "empty URL disables the edge entirely"
        # The walk carries the field the predicate reads — on BOTH query variants (the goal-field
        # fallback must not strip it; it is not a goal field).
        assert "mergeStateStatus" in _PR_QUERY_BASE
    finally:
        UPDATE_PR_WEBHOOK_URL = saved_update_url
        urllib.request.urlopen = saved_urlopen_behind
        _behind_dispatched.clear()

    # ── the armed+BEHIND no-approval detector (homelab#1896) ─────────────────────────────────────
    # The 2026-09-21 oracle-iac shape: armed ∧ BEHIND ∧ reviewDecision "" (no approval required) ∧
    # not a draft ⇒ the series exists (the alert's input). Every other axis value must NOT emit:
    # an approval-required repo reports REVIEW_REQUIRED (not ""), a CLEAN PR is not BEHIND, an
    # unarmed PR is not queued to land, a draft is excluded, and a partial read with no createdAt
    # emits nothing (absent, never a fake 0).
    _ab = dict(createdAt="2026-09-16T09:00:00Z", autoMergeRequest={"enabledAt": "x"},
               mergeStateStatus="BEHIND", reviewDecision="", isDraft=False)
    assert armed_behind_no_approval(_ab), "the oracle-iac shape must emit"
    assert not armed_behind_no_approval({**_ab, "reviewDecision": "REVIEW_REQUIRED"}), \
        "an approval-required repo (REVIEW_REQUIRED) must not emit"
    assert not armed_behind_no_approval({**_ab, "reviewDecision": "APPROVED"}), \
        "an approved PR is not the no-approval shape"
    assert not armed_behind_no_approval({**_ab, "mergeStateStatus": "CLEAN"}), \
        "a CLEAN PR is not BEHIND"
    assert not armed_behind_no_approval({**_ab, "autoMergeRequest": None}), \
        "an unarmed PR is not queued to land"
    assert not armed_behind_no_approval({**_ab, "isDraft": True}), \
        "a draft is excluded (GitHub nulls its reviewDecision)"
    assert not armed_behind_no_approval({**_ab, "createdAt": None}), \
        "a partial read with no createdAt emits nothing (absent, never a fake 0)"
    # The walk carries the field the series reads.
    assert "createdAt" in _PR_QUERY_BASE

    # ── transient HTTP error retry (homelab#652): exponential backoff for 5xx errors ──────────────
    # Test that transient 5xx errors are retried within a poll, but persistent errors fail fast.
    assert _is_transient_http_error(urllib.error.HTTPError(None, 502, "Bad Gateway", {}, None))
    assert _is_transient_http_error(urllib.error.HTTPError(None, 504, "Gateway Timeout", {}, None))
    assert not _is_transient_http_error(urllib.error.HTTPError(None, 400, "Bad Request", {}, None))
    assert not _is_transient_http_error(urllib.error.HTTPError(None, 403, "Forbidden", {}, None))
    assert not _is_transient_http_error(RuntimeError("some error"))

    # Mock Request and responses for retry testing
    _retry_attempt_count = [0]
    def _make_failing_request(code, max_attempts=2):
        """Return a callable that simulates HTTP errors then success."""
        def _mock_request(req, timeout=30):
            _retry_attempt_count[0] += 1
            if _retry_attempt_count[0] < max_attempts:
                raise urllib.error.HTTPError(None, code, f"HTTP {code}", {}, None)
            class MockResp:
                def read(self):
                    return b'{"data": "success"}'
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    pass
            return MockResp()
        return _mock_request

    saved_urlopen_for_retry = urllib.request.urlopen
    _5xx_before = globals()["_api_5xx"]
    try:
        # Test: 502 error on first attempt, success on retry
        _retry_attempt_count[0] = 0
        urllib.request.urlopen = _make_failing_request(502, max_attempts=2)
        req = urllib.request.Request("http://example.com")
        resp = _urlopen_with_retry(req, timeout=5, max_retries=3, backoff_base=0.01)
        assert resp is not None, "should succeed after retry"
        assert _retry_attempt_count[0] == 2, f"should retry once (2 attempts total), got {_retry_attempt_count[0]}"
        # One 502 then success: the retry hid it from the caller, the counter still saw it.
        assert globals()["_api_5xx"] == _5xx_before + 1, "one 502 answer = one count"

        # Test: permanent error (400) fails immediately without retry
        _retry_attempt_count[0] = 0
        urllib.request.urlopen = lambda req, timeout=30: \
            (_ for _ in ()).throw(urllib.error.HTTPError(None, 400, "Bad Request", {}, None))
        try:
            _urlopen_with_retry(req, timeout=5, max_retries=3, backoff_base=0.01)
            assert False, "should have raised for 400 error"
        except urllib.error.HTTPError as e:
            assert e.code == 400
            assert _retry_attempt_count[0] == 0, "should not retry on 400"
            # A 4xx is the caller's error, not GitHub's: the counter does not move.
            assert globals()["_api_5xx"] == _5xx_before + 1, "a 400 must not count as a 5xx"

        # Test: exhausts max retries on persistent 503
        _retry_attempt_count[0] = 0
        urllib.request.urlopen = _make_failing_request(503, max_attempts=10)
        try:
            _urlopen_with_retry(req, timeout=5, max_retries=2, backoff_base=0.01)
            assert False, "should fail after exhausting retries"
        except urllib.error.HTTPError as e:
            assert e.code == 503
            assert _retry_attempt_count[0] == 2, f"should exhaust max_retries (2), got {_retry_attempt_count[0]}"
            # max_retries=2 against a persistent 503 = two 503 answers: 1 (above) + 2 = 3.
            assert globals()["_api_5xx"] == _5xx_before + 3, "each 503 answer counts"
        # The count reaches the exposition through the publish path every scrape reads.
        _saved_body_5xx = globals()["_body"]
        _publish_with_self_metrics([])
        assert f"github_exporter_api_5xx_total {_5xx_before + 3}\n" in globals()["_body"], \
            "the 5xx counter is not in the exposition"
        globals()["_body"] = _saved_body_5xx

    finally:
        urllib.request.urlopen = saved_urlopen_for_retry
        globals()["_api_5xx"] = _5xx_before

    # ── job-level timing (#636): job queue and duration per (repo, workflow, job) ────────────────
    # Recorded runs+jobs fixture: a completed run with 3 sample jobs.
    _FIXTURE_JOBS_RUN = {
        "id": 98765432101,
        "status": "completed",
        "conclusion": "success",
        "name": "Integration Tests",
        "created_at": "2026-08-19T10:00:00Z",
        "run_started_at": "2026-08-19T10:00:15Z",
        "updated_at": "2026-08-19T10:05:00Z",
    }
    _FIXTURE_JOBS = [
        {"name": "checkout", "created_at": "2026-08-19T10:00:15Z", "started_at": "2026-08-19T10:00:20Z",
         "completed_at": "2026-08-19T10:00:30Z", "labels": ["homelab-ephemeral"]},
        {"name": "setup-python", "created_at": "2026-08-19T10:00:15Z", "started_at": "2026-08-19T10:00:35Z",
         "completed_at": "2026-08-19T10:01:45Z", "labels": ["self-hosted", "proxmox-vm"]},
        # run-tests deliberately has NO labels key: the runner_pool label must degrade to "unknown".
        {"name": "run-tests", "created_at": "2026-08-19T10:00:15Z", "started_at": "2026-08-19T10:02:00Z",
         "completed_at": "2026-08-19T10:04:50Z"},
    ]

    # Test job timing collection: queue and duration metrics (PR #645, round 2: fix regressions).
    # Regression 1: series must be emitted EVERY scrape while run is in window (caching fix).
    # Regression 2: a failed /jobs fetch must be retried, not blacklisted (exception handling).
    _job_timings.clear()
    _jobs_fetched.clear()

    saved_gh = globals()['gh']
    call_count = [0]  # mutable count for closure

    def _mock_gh_jobs_succeed(path, token=None):
        """Mock gh() that succeeds on the jobs endpoint."""
        call_count[0] += 1
        if "/jobs" in path:
            return {"jobs": _FIXTURE_JOBS}
        return {}

    def _mock_gh_jobs_fail_once(path, token=None):
        """Mock gh() that fails once on jobs, then succeeds (retry test)."""
        call_count[0] += 1
        if "/jobs" in path:
            if call_count[0] == 1:
                raise Exception("simulated /jobs API failure")
            return {"jobs": _FIXTURE_JOBS}
        return {}

    globals()['gh'] = _mock_gh_jobs_succeed
    try:
        # First scrape: populate cache.
        lines1 = collect_job_timings("homelab", _FIXTURE_JOBS_RUN)
        assert len(lines1) == 6, f"expected 6 lines (3 jobs × 2 metrics), got {len(lines1)}"
        assert _FIXTURE_JOBS_RUN["id"] in _job_timings, "lines must be cached"
        assert _FIXTURE_JOBS_RUN["id"] in _jobs_fetched, "run must be marked fetched on success"
        assert call_count[0] == 1, "API should be called once"

        # Verify run_id label is present for disambiguation.
        body1 = "\n".join(lines1)
        assert f'run_id="{_FIXTURE_JOBS_RUN["id"]}"' in body1, \
            "job series must carry run_id label to disambiguate multiple runs"

        # Ask-D instrument: the runner_pool label classifies each job's runs-on label set.
        assert 'runner_pool="arc"' in body1, "homelab-ephemeral must classify as pool arc"
        assert 'runner_pool="proxmox-vm"' in body1, "proxmox-vm label must classify as its pool"
        assert 'runner_pool="unknown"' in body1, "a job without labels must classify as unknown"

        # Second scrape: return cached lines WITHOUT calling API.
        lines2 = collect_job_timings("homelab", _FIXTURE_JOBS_RUN)
        assert lines1 == lines2, "cached lines must be identical on re-scrape"
        assert call_count[0] == 1, "API should NOT be called again (cache hit)"

        # Third scrape (same run, same cache).
        lines3 = collect_job_timings("homelab", _FIXTURE_JOBS_RUN)
        assert lines1 == lines3, "cache must return same lines every scrape"
        assert call_count[0] == 1, "API should still not be called"

        # Regression 2: failed fetch is retried.
        _job_timings.clear()
        _jobs_fetched.clear()
        call_count[0] = 0
        globals()['gh'] = _mock_gh_jobs_fail_once

        run2 = dict(_FIXTURE_JOBS_RUN)
        run2["id"] = 98765432102

        # First call fails.
        lines_fail = collect_job_timings("homelab", run2)
        assert len(lines_fail) == 0, "failed fetch should return empty lines"
        assert run2["id"] not in _jobs_fetched, \
            "run must NOT be marked fetched after API failure (retry on next scrape)"
        assert run2["id"] not in _job_timings, "cache must not store on failure"
        assert call_count[0] == 1

        # Second call succeeds (retry).
        lines_retry = collect_job_timings("homelab", run2)
        assert len(lines_retry) == 6, "retry should succeed and return 6 lines"
        assert run2["id"] in _jobs_fetched, "run must be marked fetched on success"
        assert run2["id"] in _job_timings, "lines must be cached on success"
        assert call_count[0] == 2, "API should be called again for retry"

        # Third call uses cache.
        call_count[0] = 0
        lines_cached = collect_job_timings("homelab", run2)
        assert lines_retry == lines_cached, "cache must return same lines on hit"
        assert call_count[0] == 0, "API should not be called when cached"

    finally:
        globals()['gh'] = saved_gh
        _job_timings.clear()
        _jobs_fetched.clear()

    # ── FU-283: every attempt's jobs (filter=all), each execution once, re-fetched per attempt ──────
    # Recorded shapes (gh api …/jobs?filter=all, 2026-12-13). Full re-run: homelab run 48351943848 —
    # attempt 2's job ran on lh5df (the pod that then hung 3 days) and attempt 3 was created 73 s
    # after it failed, before the 120 s poll saw the run completed; filter=latest returned only
    # attempt 3 (vmjml), so lh5df never had a completion series. Partial re-run: oracle-fleet run
    # 44942917578 — attempt 2 re-ran `ci` only and COPIED `e2e` (new id, same runner, identical
    # started/completed) into attempt 2.
    _RERUN_RUN = {"id": 48351943848, "status": "completed", "name": "CI", "run_attempt": 3}
    _RERUN_JOBS = [
        {"id": 148484772983, "name": "ci", "run_attempt": 3, "runner_name": "homelab-ephemeral-runner-vmjml",
         "conclusion": "success", "labels": ["homelab-ephemeral"], "created_at": "2026-12-09T16:53:32Z",
         "started_at": "2026-12-09T16:53:35Z", "completed_at": "2026-12-09T16:54:58Z"},
        {"id": 148476209495, "name": "ci", "run_attempt": 2, "runner_name": "homelab-ephemeral-runner-lh5df",
         "conclusion": "failure", "labels": ["homelab-ephemeral"], "created_at": "2026-12-09T16:42:16Z",
         "started_at": "2026-12-09T16:42:19Z", "completed_at": "2026-12-09T16:52:19Z"},
        {"id": 148474609498, "name": "ci", "run_attempt": 1, "runner_name": "homelab-ephemeral-runner-vb86j",
         "conclusion": "failure", "labels": ["homelab-ephemeral"], "created_at": "2026-12-09T16:40:08Z",
         "started_at": "2026-12-09T16:40:11Z", "completed_at": "2026-12-09T16:41:18Z"},
    ]
    _PARTIAL_RUN = {"id": 44942917578, "status": "completed", "name": "CI", "run_attempt": 2}
    _PARTIAL_JOBS = [
        {"id": 136963847325, "name": "e2e", "run_attempt": 1, "runner_name": "ci-runner-02-2",
         "conclusion": "success", "labels": ["self-hosted", "proxmox-vm"], "created_at": "2026-11-21T19:48:41Z",
         "started_at": "2026-11-21T19:48:43Z", "completed_at": "2026-11-21T19:58:41Z"},
        {"id": 136963846998, "name": "ci", "run_attempt": 1, "runner_name": "homelab-ephemeral-large-runner-k4fgm",
         "conclusion": "failure", "labels": ["homelab-ephemeral-large"], "created_at": "2026-11-21T19:48:41Z",
         "started_at": "2026-11-21T19:49:08Z", "completed_at": "2026-11-21T19:54:35Z"},
        {"id": 136967471812, "name": "ci", "run_attempt": 2, "runner_name": "homelab-ephemeral-large-runner-d5rbh",
         "conclusion": "success", "labels": ["homelab-ephemeral-large"], "created_at": "2026-11-21T20:02:10Z",
         "started_at": "2026-11-21T20:02:38Z", "completed_at": "2026-11-21T20:08:48Z"},
        # the copy: created at re-run time, but the runner and both timestamps are attempt 1's
        {"id": 136967472966, "name": "e2e", "run_attempt": 2, "runner_name": "ci-runner-02-2",
         "conclusion": "success", "labels": ["self-hosted", "proxmox-vm"], "created_at": "2026-11-21T20:02:10Z",
         "started_at": "2026-11-21T19:48:43Z", "completed_at": "2026-11-21T19:58:41Z"},
    ]
    _job_timings.clear()
    _jobs_fetched.clear()
    saved_gh_rerun = globals()['gh']
    jobs_paths = []

    def _mock_gh_rerun(path, token=None):
        jobs_paths.append(path)
        rid = int(path.split("/runs/")[1].split("/")[0])
        return {"jobs": {48351943848: _RERUN_JOBS, 44942917578: _PARTIAL_JOBS}[rid]}

    globals()['gh'] = _mock_gh_rerun
    try:
        rr = collect_job_timings("homelab", _RERUN_RUN)
        assert jobs_paths and all("filter=all" in p for p in jobs_paths), \
            f"the jobs fetch must ask for every attempt (filter=all): {jobs_paths}"
        done = [l for l in rr if l.startswith("github_ci_job_completed_timestamp{")]
        # three attempts, three executions, three runners — lh5df's attempt-2 job is now visible
        assert len(done) == 3, done
        lh = [l for l in done if 'runner_name="homelab-ephemeral-runner-lh5df"' in l]
        assert len(lh) == 1 and 'run_attempt="2"' in lh[0] and 'conclusion="failure"' in lh[0], lh
        assert lh[0].endswith(" " + str(epoch("2026-12-09T16:52:19Z"))), lh[0]
        # the attempts' series do not collide: three distinct queue series for the one `ci` job
        q = [l.rsplit(" ", 1)[0] for l in rr if l.startswith("github_ci_job_queue_seconds{")]
        assert len(q) == 3 and len(set(q)) == 3, q

        pr = collect_job_timings("oracle-fleet", _PARTIAL_RUN)
        pq = [l for l in pr if l.startswith("github_ci_job_queue_seconds{")]
        # 4 listed, 3 executions: ci@1, ci@2, e2e@1 — the copied e2e@2 is dropped
        assert len(pq) == 3, pq
        e2e = [l for l in pq if 'ci_job="e2e"' in l]
        assert len(e2e) == 1 and 'run_attempt="1"' in e2e[0], e2e
        # its queue is the ORIGINAL's (19:48:41 → 19:48:43 = 2 s), not the copy's 20:02:10 →
        # 19:48:43 = -807 s that filter=latest used to put in the queue-time panel
        assert e2e[0].endswith(" 2"), e2e[0]

        # same attempt again: cached, no call
        n = len(jobs_paths)
        assert collect_job_timings("homelab", _RERUN_RUN) == rr and len(jobs_paths) == n
        # a 4th attempt in progress: the earlier attempts' series stay, no call
        running = dict(_RERUN_RUN, status="in_progress", run_attempt=4)
        assert collect_job_timings("homelab", running) == rr and len(jobs_paths) == n
        # the 4th attempt completes: exactly one re-fetch (a run-id-only memo never re-fetched)
        collect_job_timings("homelab", dict(_RERUN_RUN, run_attempt=4))
        assert len(jobs_paths) == n + 1, jobs_paths
    finally:
        globals()['gh'] = saved_gh_rerun
        _job_timings.clear()
        _jobs_fetched.clear()

    # ── ask-D instrument: busy-slot counting rides _runner_class's in-flight jobs fetch ──────────
    assert _pool_of(["self-hosted", "proxmox-vm"]) == "proxmox-vm"
    assert _pool_of(["homelab-ephemeral"]) == "arc"
    assert _pool_of(["ubuntu-latest"]) == "hosted"
    assert _pool_of(["self-hosted"]) == "self-hosted-other"
    assert _pool_of([]) == "unknown" and _pool_of(None) == "unknown"

    saved_gh_busy = globals()['gh']

    def _mock_gh_busy(path, token=None):
        assert "/jobs" in path, f"busy test expects only a jobs fetch, got {path}"
        return {"jobs": [
            {"name": "e2e", "status": "in_progress", "labels": ["self-hosted", "proxmox-vm"]},
            {"name": "e2e-2", "status": "in_progress", "labels": ["self-hosted", "proxmox-vm"]},
            {"name": "gate", "status": "queued", "labels": ["homelab-ephemeral"]},
        ]}

    globals()['gh'] = _mock_gh_busy
    _busy_pools.clear()
    try:
        cls = _runner_class("test-repo", {"id": 555001, "status": "in_progress"})
        assert cls == "self-hosted", f"self-hosted label sets must classify self-hosted, got {cls}"
        assert _busy_pools.get("proxmox-vm") == 2, \
            f"two in-progress VM jobs must count 2 busy slots, got {_busy_pools}"
        assert "arc" not in _busy_pools, "a queued (not started) job must NOT count as busy"
    finally:
        globals()['gh'] = saved_gh_busy
        _busy_pools.clear()

    # ── FU-150 OURS half (#284): the queued-age series and the alert that consumes it ────────────
    ident = {"owner": ORG, "repo": "homelab", "workflow": "CI", "branch": "master",
             "event": "push", "number": 42, "attempt": 1, "id": 30122222222, "conclusion": "",
             "runner": "self-hosted"}

    def emitted(status):
        run = {"status": status, "created_at": "2026-08-07T01:05:00Z",
               # GitHub sets run_started_at = created_at on a run that has not started, which is
               # exactly why the queue clock has to be read off created_at.
               "run_started_at": "2026-08-07T01:05:00Z", "updated_at": "2026-08-07T01:05:30Z"}
        return {line.split("{")[0]: line.rsplit(" ", 1)[1]
                for line in run_series({**ident, "status": status}, run)}

    assert QUEUED_AGE_METRIC in emitted("queued"), "a run waiting for a runner must publish its age"
    assert emitted("queued")[QUEUED_AGE_METRIC] == str(epoch("2026-08-07T01:05:00Z"))
    # The two existing families are untouched by the new arm.
    assert "github_workflow_run_updated_timestamp" in emitted("queued")
    assert "github_workflow_run_duration_seconds" in emitted("completed")
    # A started or finished run is not queued, and the POLICY waits are not dispatch failures:
    # waiting/requested are approval gates, pending is a concurrency group (homelab's own master
    # runs queue serially by design, docs/ci.md §Concurrency). Alerting on those would ring on a
    # healthy queue, so only the exact "waiting for a runner" status may emit.
    for status in ("in_progress", "completed", "waiting", "requested", "pending", ""):
        assert QUEUED_AGE_METRIC not in emitted(status), f"status={status!r} must not read as queued"

    # The alert is only as good as its wiring: it must select the series this collector emits…
    shipped = alert_rule(RULE_FILE, "CiDispatchStalled")
    fixture = alert_rule(FIXTURE_RULES, "CiDispatchStalled")
    assert shipped, f"the queued-age alert is gone from {RULE_FILE}"
    expr = next((line.split("expr:", 1)[1].strip() for line in shipped
                 if line.strip().startswith("expr:")), "")
    assert QUEUED_AGE_METRIC in expr, \
        f"CiDispatchStalled no longer reads {QUEUED_AGE_METRIC}: {expr!r}"
    # …and the promtool fixture must be testing the rule that actually ships. This is the whole
    # reason the copy is allowed to exist: homelab#288 (FU-158) owns the harness that will extract
    # .spec.groups at run time and delete it, and until then a drifted copy would be a green
    # behaviour test of a rule nobody deployed.
    assert fixture, f"CiDispatchStalled not found in {FIXTURE_RULES}"
    assert shipped == fixture, (
        "the promtool fixture's copy of CiDispatchStalled has drifted from prometheusrule.yaml — "
        "re-extract it (the yq one-liner is in queued-age.promtool-rules) and re-run "
        "`promtool test rules argocd/resources/github-exporter/queued-age.promtool-test`\n"
        f"  shipped: {shipped}\n  fixture: {fixture}")

    # ── the FU-252 pin: the standing-refusal detector ────────────────────────────────────────
    # Same contract as CiDispatchStalled above. This alert exists because the condition it watches
    # was invisible for four days on three surfaces at once, so a fixture testing a rule nobody
    # deployed would reproduce exactly the failure it was built for.
    _mgmt_shipped = alert_rule(RULE_FILE, "MgmtApplyResidueStanding")
    _mgmt_fixture = alert_rule(MGMT_FIXTURE_RULES, "MgmtApplyResidueStanding")
    assert _mgmt_shipped, f"MgmtApplyResidueStanding is gone from {RULE_FILE}"
    assert any("github_mgmt_apply_refused_since_timestamp" in line for line in _mgmt_shipped), \
        "MgmtApplyResidueStanding no longer reads the residue AGE — a liveness-only rule would " \
        "have stayed green through the whole 2026-09-14 condition"
    assert _mgmt_fixture, f"MgmtApplyResidueStanding not found in {MGMT_FIXTURE_RULES}"
    assert _mgmt_shipped == _mgmt_fixture, (
        "the promtool fixture's copy of MgmtApplyResidueStanding has drifted from "
        "prometheusrule.yaml — re-extract it (the yq one-liner is in mgmt-apply.promtool-rules) "
        "and re-run `promtool test rules argocd/resources/github-exporter/mgmt-apply.promtool-test`\n"
        f"  shipped: {_mgmt_shipped}\n  fixture: {_mgmt_fixture}")

    # ── the armed-behind detector pin (homelab#1896) ─────────────────────────────────────────────
    # Same contract as CiDispatchStalled/MgmtApplyResidueStanding above: the behaviour fixture
    # loads a COPY of the rule, so a drifted copy would be a green test of a rule nobody deployed.
    _ab_shipped = alert_rule(RULE_FILE, "ArmedBehindNoApprovalStranded")
    _ab_fixture = alert_rule(ARMED_BEHIND_FIXTURE_RULES, "ArmedBehindNoApprovalStranded")
    assert _ab_shipped, f"ArmedBehindNoApprovalStranded is gone from {RULE_FILE}"
    assert any("github_pull_request_armed_behind_no_approval_timestamp" in line
               for line in _ab_shipped), \
        "ArmedBehindNoApprovalStranded no longer reads the armed+BEHIND no-approval series"
    assert _ab_fixture, f"ArmedBehindNoApprovalStranded not found in {ARMED_BEHIND_FIXTURE_RULES}"
    assert _ab_shipped == _ab_fixture, (
        "the promtool fixture's copy of ArmedBehindNoApprovalStranded has drifted from "
        "prometheusrule.yaml — re-extract it (the yq one-liner is in armed-behind.promtool-rules) "
        "and re-run `promtool test rules argocd/resources/github-exporter/armed-behind.promtool-test`\n"
        f"  shipped: {_ab_shipped}\n  fixture: {_ab_fixture}")

    # ── the agent-goals pins (homelab#348) ───────────────────────────────────────────────────────
    # Same pin, RECORDING lane. #348 found goal_budget_ratio and goal_budget_remaining_usd empty
    # for every goal since #209 — a `sum by (…)` aggregate over a raw scrape, so the plain match
    # had no pair to match — and the fix only stays fixed if the behaviour fixture keeps testing
    # the expr that actually ships. An un-pinned hand copy is #337's hazard: the fixture would go
    # on asserting the OLD expr and pass VACUOUSLY, a green that saw nothing (FU-125/FU-108).
    for _record in ("goal_spent_usd", "goal_budget_ratio", "goal_budget_remaining_usd"):
        _shipped = record_rule(RULE_FILE, _record)
        _fixture = record_rule(GOALS_FIXTURE_RULES, _record)
        assert _shipped, f"the {_record} recording rule is gone from {RULE_FILE}"
        assert _fixture, f"{_record} not found in {GOALS_FIXTURE_RULES}"
        assert _shipped == _fixture, (
            f"the promtool fixture's copy of {_record} has drifted from prometheusrule.yaml — "
            "re-extract it (the yq one-liner is in agent-goals.promtool-rules; re-fold the `>-` "
            "expr by hand) and re-run `promtool test rules "
            "argocd/resources/github-exporter/agent-goals.promtool-test`\n"
            f"  shipped: {_shipped}\n  fixture: {_fixture}")
    # The join is the whole bug: both derived rules must collapse the SCRAPED side to the
    # aggregate's label set. A plain `goal_spent_usd / goal_budget_usd` parses and returns nothing,
    # which no parse check can see — so the shape is asserted here too, not just its copy.
    for _record in ("goal_budget_ratio", "goal_budget_remaining_usd"):
        _expr = next((ln.split("expr:", 1)[1].strip() for ln in record_rule(RULE_FILE, _record)
                      if ln.strip().startswith("expr:")), "")
        assert "max by (owner, project, stack, goal) (goal_budget_usd)" in _expr, (
            f"{_record} reads goal_budget_usd without collapsing it to the aggregate's label set "
            f"— the scraped gauge carries the target labels too and the match yields NOTHING "
            f"(homelab#348): {_expr!r}")

    # ── FU-144 conflict edge-trigger (#285): the doorbell this transition never had ──────────────
    # Hermetic: urlopen is swapped for a recorder, so the predicate, the {stack, loop_ns} routing
    # and the dedup are all exercised without a socket. The dispatcher is the ONLY executable gate
    # this emitter has (agents/replay/ records coordinator-SCAN behaviour — an exporter dispatcher
    # is not a scan clause and has no fixture shape there), so every arm of the predicate is
    # pinned here.
    global COORDINATE_WEBHOOK_URL
    _stacks_cache.update({
        "at": time.monotonic(),  # fresh ⇒ stack_loop_ns never refreshes over the network
        "map": {"circles": {"stack": "circles", "loop_ns": "circles-agents"}},
        "stack_of": {"oracle-fleet": "oracle", "circles": "circles"},
    })
    posted = []

    class _Recorded:
        def read(self):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def _record(req, timeout=None):
        posted.append((req.full_url, json.loads((req.data or b"{}").decode())))
        return _Recorded()

    saved_urlopen, saved_url = urllib.request.urlopen, COORDINATE_WEBHOOK_URL
    urllib.request.urlopen = _record
    COORDINATE_WEBHOOK_URL = "http://agent-loop.invalid/coordinate"
    try:
        def conflict(repo, number, labels, review_decision="none", head_sha="deadbeefcafe"):
            del posted[:]
            maybe_dispatch_conflict(repo, number, head_sha,
                                    review_decision=review_decision, labels=set(labels))
            return list(posted)

        # Fires on the label alone — the scan's clause filters on nothing else, and the doorbell
        # may over-approximate (a false wake costs a scan run, never an LLM tick).
        fired = conflict("some-repo", 275, {"merge-conflict"})
        assert len(fired) == 1, fired
        assert fired[0][0] == COORDINATE_WEBHOOK_URL
        assert fired[0][1] == {"repo": "some-repo", "number": "275",
                               "head_sha": "deadbeefcafe"}, fired[0][1]
        # Silent without the label, and on each exclusion the scan's merge-conflict clause makes.
        assert conflict("some-repo", 276, {"agent/queued"}) == []
        assert conflict("some-repo", 277, {"merge-conflict", "agent/error"}) == []
        assert conflict("some-repo", 278, {"merge-conflict", "agent/arbitrate"}) == []
        assert conflict("some-repo", 279, {"merge-conflict"},
                        review_decision="changes_requested") == [], \
            "a changes-requested PR belongs to that clause, which resolves the conflict itself"
        # No head SHA ⇒ nothing to dedup on, so nothing is sent (the poll retries next cycle).
        assert conflict("some-repo", 280, {"merge-conflict"}, head_sha="") == []
        # A stack repo routes into its own loop_ns; an unknown one falls SOFT to {repo} (the
        # global trigger + its cron backstop) rather than inventing a namespace.
        routed = conflict("circles", 281, {"merge-conflict"})[0][1]
        assert routed["stack"] == "circles" and routed["loop_ns"] == "circles-agents", routed
        assert "stack" not in conflict("some-repo", 282, {"merge-conflict"})[0][1]
        # Dedup per (repo, number, head_sha): one wake per conflicted head — a resolution round
        # that pushes NO commit keeps the same head and must not re-ring…
        assert conflict("some-repo", 283, {"merge-conflict"}), "first call must fire"
        assert conflict("some-repo", 283, {"merge-conflict"}) == [], "repeat head must not re-ring"
        # …while a genuinely new head that is still conflicted rings again.
        assert conflict("some-repo", 283, {"merge-conflict"}, head_sha="f00df00df00d"), \
            "a new head still carrying the label is a new wake"
        # Empty webhook URL = the feature is off (the pre-FU-144 behaviour).
        COORDINATE_WEBHOOK_URL = ""
        assert conflict("some-repo", 284, {"merge-conflict"}) == []
    finally:
        urllib.request.urlopen, COORDINATE_WEBHOOK_URL = saved_urlopen, saved_url

    # ── #459 queued label-transition doorbell ─────────────────────────────────────────────────────
    # The appearance edge the triggers-table row promised and never built: a human applying
    # agent-fix+agent/queued (sleep-tracking#121, homelab#478/479/491) sat unrung until the */30
    # cron. Same seam as the conflict edge (recorded urlopen), so the predicate, the diff
    # semantics, the payload and the failed-POST retry are pinned without a socket.
    assert queued_dispatchable({"agent-fix", "agent/queued"})
    assert queued_dispatchable({"agent/queued"}), \
        "agent/queued alone is the ONE dispatch precondition (ADR-122 (2), S8 #1432)"
    assert not queued_dispatchable({"agent-fix"}), \
        "agent-fix is the backlog/opt-in marker (ADR-109) — never re-tested at dispatch"
    assert not queued_dispatchable({"agent-fix", "agent/queued", "direction-change"}), \
        "the scan's direction-change exclusion"
    assert not queued_dispatchable({"agent-fix", "agent/queued", "agent/error"}), \
        "the scan's circuit-breaker exclusion"
    assert not queued_dispatchable({"agent/queued", "agent/error"}), \
        "agent/error excludes regardless of agent-fix (#1432)"
    assert queued_dispatchable({"agent-fix", "agent/queued", "task/fix"}), \
        "other labels (task/fix) do not block dispatch"

    saved_urlopen, saved_url = urllib.request.urlopen, COORDINATE_WEBHOOK_URL
    urllib.request.urlopen = _record
    COORDINATE_WEBHOOK_URL = "http://agent-loop.invalid/coordinate"
    try:
        def queued(repo, currently):
            del posted[:]
            maybe_dispatch_queued(repo, set(currently))
            return list(posted)

        # The appearance diff: an issue newly dispatchable-queued rings once, payload is {repo,
        # number} — repo-dumb per the post-FU-144 emitter doctrine (the receiver fans out).
        fired = queued("sleep-tracking", [121])
        assert len(fired) == 1, fired
        assert fired[0][0] == COORDINATE_WEBHOOK_URL
        assert fired[0][1] == {"repo": "sleep-tracking", "number": "121"}, fired[0][1]
        # Staying queued does not re-ring (a scan dispatch moves it to agent/in-progress)…
        assert queued("sleep-tracking", [121]) == []
        # …a newly-queued sibling rings while the old one stays silent…
        assert queued("sleep-tracking", [121, 478]) == [
            (COORDINATE_WEBHOOK_URL, {"repo": "sleep-tracking", "number": "478"})], \
            "only the NEW member of the set may ring"
        # …and an issue that leaves the set then re-queues rings again (a genuine re-queue).
        assert queued("sleep-tracking", []) == []
        assert queued("sleep-tracking", [121]) == [
            (COORDINATE_WEBHOOK_URL, {"repo": "sleep-tracking", "number": "121"})]
        # A repo with nothing queued rings nothing.
        assert queued("circles", []) == []

        # A failed POST is folded OUT of the prev-set so the issue re-appears as new next poll —
        # the appearance edge has no natural retry (the merged-edge lesson, bot review PR#396).
        def _fail_once(req, timeout=None):
            raise urllib.error.URLError("simulated webhook outage")

        urllib.request.urlopen = _fail_once
        try:
            assert maybe_dispatch_queued("retry-repo", {7}) == {7}, "returns the unresolved set"
            assert _queued_prev.get("retry-repo") == set(), \
                "a failed POST must not mark the issue rung"
        finally:
            urllib.request.urlopen = _record
        retried = queued("retry-repo", [7])
        assert len(retried) == 1 and retried[0][1] == {"repo": "retry-repo", "number": "7"}, retried

        # Empty webhook URL = the feature is off (the pre-#459 behaviour).
        COORDINATE_WEBHOOK_URL = ""
        assert queued("off-repo", [999]) == []
    finally:
        urllib.request.urlopen, COORDINATE_WEBHOOK_URL = saved_urlopen, saved_url

    # ── FU-150 vendor half (#555): the status→index mapping both vendor gauges and the alerts'
    # thresholds assume. unknown → 4, never a silent 0 — a threshold that assumed the scale would
    # read an unrecognized string as healthy is the vacuous-green class.
    assert vendor_status_value("operational") == 0
    assert vendor_status_value("degraded_performance") == 1
    assert vendor_status_value("partial_outage") == 2
    assert vendor_status_value("major_outage") == 3
    assert vendor_status_value("under_maintenance") == 4, "unknown must read WORSE, not healthy"
    assert vendor_status_value("") == 4

    # ── leg 2 #628: issue lifecycle series (queued→done wall) with re-queue first-epoch rule ───────
    # Test 1: basic first-epoch rule — a re-queue records only T1.
    # Timestamps are relative to now so they remain inside any RUN_WINDOW_HOURS >= 1.
    _lc_now = datetime.now(timezone.utc)
    def _lc_ts(minutes_ago):
        return (_lc_now - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _LC_T1, _LC_T2, _LC_T3, _LC_T4 = _lc_ts(120), _lc_ts(90), _lc_ts(60), _lc_ts(30)

    _FIXTURE_ISSUE_LIFECYCLE_EVENTS = [
        {"event": "labeled", "label": {"name": "agent/queued"}, "created_at": _LC_T1},
        {"event": "unlabeled", "label": {"name": "agent/queued"}, "created_at": _LC_T2},
        {"event": "labeled", "label": {"name": "agent/queued"}, "created_at": _LC_T3},
        {"event": "closed", "created_at": _LC_T4},
    ]
    _FIXTURE_CLOSED_ISSUE = {
        "number": 637,
        "state": "closed",
        "closed_at": _LC_T4,
        "pull_request": None,
    }

    saved_gh_for_issue = globals()['gh']
    saved_gh_paged_for_issue = globals()['gh_paged']
    issue_fetch_calls = []

    def _mock_gh_issue_lifecycle(path, token=None):
        """Mock gh() for issue lifecycle testing."""
        issue_fetch_calls.append(path)
        if "/events" in path:
            return _FIXTURE_ISSUE_LIFECYCLE_EVENTS
        return {}

    def _mock_gh_paged_issue_lifecycle(path, key):
        """Mock gh_paged() for issue lifecycle testing."""
        issue_fetch_calls.append(path)
        if "/issues?" in path and "state=closed" in path:
            # The Issues List endpoint returns a bare array, so key must be None
            assert key is None, f"Issues List endpoint must use key=None (not key={key!r}) to avoid batch[key] indexing on bare arrays"
            yield _FIXTURE_CLOSED_ISSUE
        elif "/events" in path:
            # The Issue Events endpoint returns a bare array too, so key must be None
            assert key is None, f"Issue events endpoint must use key=None (not key={key!r}) to avoid batch[key] indexing on bare arrays"
            yield from _FIXTURE_ISSUE_LIFECYCLE_EVENTS
        elif "/repos?" in path:
            assert key is None, f"Repos endpoint must use key=None (not key={key!r})"
            yield {"name": "homelab", "archived": False, "private": False}

    globals()['gh'] = _mock_gh_issue_lifecycle
    globals()['gh_paged'] = _mock_gh_paged_issue_lifecycle
    try:
        lifecycle_lines = []
        collect_issue_lifecycle(lifecycle_lines)
        lifecycle_body = "\n".join(dedupe_exposition(lifecycle_lines))

        # Guard: collector must emit something before checking content
        assert lifecycle_body, \
            "collector emitted no samples (window filter may have excluded fixture)"

        # Verify the first queued_at is recorded (first-epoch rule: T1, not T3)
        first_queued_epoch = str(epoch(_LC_T1))
        done_epoch = str(epoch(_LC_T4))
        has_queued = f'github_issue_queued_at{{number="637",owner="teststuffstash",repo="homelab"}} {first_queued_epoch}'
        has_done = f'github_issue_done_at{{number="637",owner="teststuffstash",repo="homelab"}} {done_epoch}'
        assert has_queued in lifecycle_body, \
            f"first queued_at must be T1 (first-epoch rule), not T3 (re-queue). Got:\n{lifecycle_body}"
        assert has_done in lifecycle_body, \
            f"done_at must record close time. Got:\n{lifecycle_body}"

        # Test 2: server-side since filter and early break (FU-115 work, #656).
        # The API path must include the since parameter, and early break must prevent
        # unnecessary pagination when items fall out of the window.
        issue_fetch_calls.clear()
        collect_issue_lifecycle(lifecycle_lines)
        # Verify that the issues endpoint was called with since parameter
        issues_calls = [c for c in issue_fetch_calls if "/issues?" in c and "state=closed" in c]
        assert issues_calls, "issues endpoint must be called at least once"
        # Since parameter must be in the path (URL-encoded or not)
        assert any("since=" in call for call in issues_calls), \
            f"issues endpoint must include since parameter, got calls: {issues_calls}"

        # Test 3: closed_at vs updated_at divergence — post-close comments update updated_at
        # but not closed_at, so an out-of-window closed_at can sort ahead of an in-window one.
        # The filter must check closed_at, not updated_at, and must not early-break on the first
        # out-of-window closed_at (a later issue in the sort may have in-window closed_at).
        _OUT_OF_WINDOW = _lc_ts(1500)  # 25 hours ago (outside 24h window)
        _IN_WINDOW = _lc_ts(10)        # 10 minutes ago
        _FIXTURE_CLOSED_ISSUE_OOW = {
            "number": 638,
            "state": "closed",
            "closed_at": _OUT_OF_WINDOW,  # closed 5h ago
            "updated_at": _IN_WINDOW,      # but commented on 10m ago (sorts first by updated_at DESC)
            "pull_request": None,
        }
        _FIXTURE_CLOSED_ISSUE_IW = {
            "number": 639,
            "state": "closed",
            "closed_at": _IN_WINDOW,      # closed 10m ago (in window)
            "updated_at": _IN_WINDOW,
            "pull_request": None,
        }
        _FIXTURE_EVENTS_IW = [
            {"event": "labeled", "label": {"name": "agent/queued"}, "created_at": _LC_T1},
        ]

        def _mock_gh_paged_closed_at_divergence(path, key):
            """Mock gh_paged() for closed_at vs updated_at divergence test."""
            if "/issues?" in path and "state=closed" in path:
                # Return issues sorted by updated_at DESC (newest first)
                # Issue 638 has out-of-window closed_at but in-window updated_at (sorts first)
                # Issue 639 has in-window closed_at (sorts second)
                assert key is None
                yield _FIXTURE_CLOSED_ISSUE_OOW
                yield _FIXTURE_CLOSED_ISSUE_IW
            elif "/events" in path:
                assert key is None
                yield from _FIXTURE_EVENTS_IW
            elif "/repos?" in path:
                assert key is None
                yield {"name": "homelab", "archived": False, "private": False}

        globals()['gh_paged'] = _mock_gh_paged_closed_at_divergence
        lifecycle_lines_divergence = []
        collect_issue_lifecycle(lifecycle_lines_divergence)
        lifecycle_body_divergence = "\n".join(dedupe_exposition(lifecycle_lines_divergence))

        # Issue 638 is out-of-window by closed_at, should NOT emit
        assert 'number="638"' not in lifecycle_body_divergence, \
            "issue 638 (closed_at out-of-window) must not emit, even if updated_at is in-window"
        # Issue 639 is in-window by closed_at, MUST emit (the critical assertion)
        assert 'number="639"' in lifecycle_body_divergence, \
            f"issue 639 (closed_at in-window) must emit even when another issue sorts first; got:\n{lifecycle_body_divergence}"
    finally:
        globals()['gh'] = saved_gh_for_issue
        globals()['gh_paged'] = saved_gh_paged_for_issue

    # ── homelab#650 sentinel head-changed edge ─────────────────────────────────────────────────────
    # Same recorded-urlopen seam as the conflict/queued edges above: the predicate (SENTINEL_REPOS
    # gate), the payload shape and the per-(repo, number, head_sha) dedup are all exercised without
    # a socket.
    global SENTINEL_WEBHOOK_URL
    saved_urlopen, saved_url = urllib.request.urlopen, SENTINEL_WEBHOOK_URL
    urllib.request.urlopen = _record
    SENTINEL_WEBHOOK_URL = "http://agent-loop.invalid/sentinel"
    try:
        def sentinel(repo, number, head_sha):
            del posted[:]
            maybe_dispatch_sentinel(repo, number, head_sha)
            return list(posted)

        # A NEW head on a sentinel-covered repo rings once, payload {repo, pr, head} verbatim.
        fired = sentinel("homelab", 650, "deadbeefcafe")
        assert len(fired) == 1, fired
        assert fired[0][0] == SENTINEL_WEBHOOK_URL
        assert fired[0][1] == {"repo": "homelab", "pr": 650, "head": "deadbeefcafe"}, fired[0][1]
        # A repo outside SENTINEL_REPOS never rings, however plausible the head.
        assert sentinel("sleep-tracking", 42, "f00dbeef") == [], \
            "non-sentinel repos must never ring the sentinel doorbell"
        # The same head on a repeat poll must not re-ring (a quiet poll stays quiet)…
        assert sentinel("sleep-iac", 7, "cafef00d"), "first call must fire"
        assert sentinel("sleep-iac", 7, "cafef00d") == [], "repeat head must not re-ring"
        # …while a genuinely NEW head on the same PR is a new wake.
        assert sentinel("sleep-iac", 7, "f00df00d"), "a new head must re-ring"
        # A brand-new PR's first observed head counts as new (nothing to diff against) and rings —
        # under-ringing here strands the PR on the sentinel status its own merge wait blocks on.
        assert sentinel("oracle-iac", 999, "abc12300"), "a PR's first observed head must ring"
        assert sentinel("circles-iac", 1, "abc12399"), "every SENTINEL_REPOS member is covered"
        # No head SHA ⇒ nothing to dedup on, so nothing is sent (the poll retries next cycle).
        assert sentinel("homelab", 650, "") == []
        # Empty webhook URL = the feature is off.
        SENTINEL_WEBHOOK_URL = ""
        assert sentinel("homelab", 650, "0ff00ff00f") == []
    finally:
        urllib.request.urlopen, SENTINEL_WEBHOOK_URL = saved_urlopen, saved_url

    # ── ADR-170 (MP-T15) stamp edge ───────────────────────────────────────────────────────────────
    # The lane predicate (both labels, never `major`), the {repo, number, head_sha} payload and the
    # per-head dedup, on the same recorded-urlopen seam. The edge never decides trust: an
    # agent-authored PR wearing the labels still rings (the script refuses it) — pinned below so a
    # later "optimization" that reads the author here is a visible change of contract.
    global STAMP_WEBHOOK_URL
    saved_urlopen, saved_url = urllib.request.urlopen, STAMP_WEBHOOK_URL
    urllib.request.urlopen = _record
    STAMP_WEBHOOK_URL = "http://agent-loop.invalid/automerge-stamp"
    try:
        def stamp(repo, number, head_sha, labels):
            del posted[:]
            maybe_dispatch_stamp(repo, number, head_sha, labels=set(labels))
            return list(posted)

        lane = {"automerge", "dependencies"}
        fired = stamp("homelab", 4100, "a1" * 20, lane)
        assert len(fired) == 1, fired
        assert fired[0][0] == STAMP_WEBHOOK_URL
        assert fired[0][1] == {"repo": "homelab", "number": "4100", "head_sha": "a1" * 20}, fired[0][1]
        assert stamp("homelab", 4100, "a1" * 20, lane) == [], "repeat head must not re-ring"
        assert stamp("homelab", 4100, "b2" * 20, lane), "a new head must re-ring (its approval was dismissed)"
        assert stamp("homelab", 4101, "c3" * 20, {"automerge"}) == [], "one label is not the lane"
        assert stamp("homelab", 4102, "d4" * 20, {"dependencies"}) == [], "one label is not the lane"
        assert stamp("homelab", 4103, "e5" * 20, lane | {"major"}) == [], "a major is never stamped"
        assert stamp("homelab", 4104, "", lane) == [], "no head sha, nothing to dedup on"
        assert stamp("oracle-fleet", 7, "f6" * 20, lane | {"agent/queued"}), \
            "the edge rings on the lane alone; trust is the script's call"
        STAMP_WEBHOOK_URL = ""
        assert stamp("homelab", 4105, "a7" * 20, lane) == [], "empty URL = the edge is off"
    finally:
        urllib.request.urlopen, STAMP_WEBHOOK_URL = saved_urlopen, saved_url

    # ── homelab#648: first-poll job-timings skip and flag clearing ────────────────────────────────
    # Test that the _first_successful_poll branch gates job-timing collection and that the flag
    # clears once collect_workflow_runs succeeds, not when all collectors do.
    global _first_successful_poll
    _first_successful_poll = True
    _job_timings.clear()
    _jobs_fetched.clear()

    def _mock_gh_first_poll_runs(path, token=None):
        """Mock gh() for first-poll job-timings test."""
        if "/repos?" in path and "type=all" in path:
            return [{"name": "test-repo", "archived": False, "private": False}]
        if "/actions/runs?" in path:
            return {
                "workflow_runs": [{
                    "id": 999,
                    "name": "Test Workflow",
                    "status": "completed",
                    "conclusion": "success",
                    "created_at": "2026-08-19T10:00:00Z",
                    "run_started_at": "2026-08-19T10:00:15Z",
                    "updated_at": "2026-08-19T10:05:00Z",
                    "run_number": 1,
                    "run_attempt": 1,
                    "head_branch": "main",
                    "event": "push",
                }]
            }
        if "/jobs?" in path:
            # Return job details for the test run
            return {
                "jobs": [{
                    "name": "test-job",
                    "created_at": "2026-08-19T10:00:15Z",
                    "started_at": "2026-08-19T10:00:20Z",
                    "completed_at": "2026-08-19T10:00:50Z",
                    "runner_name": "homelab-ephemeral-abcde-runner-xyz12",
                    "conclusion": "success",
                }, {
                    # a job GitHub never gave a runner (skipped) has no runner_name: no
                    # completion series for it (there is no pod to join it to).
                    "name": "skipped-job",
                    "created_at": "2026-08-19T10:00:15Z",
                    "started_at": "2026-08-19T10:00:15Z",
                    "completed_at": "2026-08-19T10:00:15Z",
                    "runner_name": None,
                    "conclusion": "skipped",
                }]
            }
        return {}

    saved_gh_for_first_poll = globals()['gh']
    saved_gh_paged_for_first_poll = globals()['gh_paged']

    def _mock_gh_paged_first_poll(path, key):
        """Mock gh_paged() for first-poll test."""
        if "/actions/runs?" in path:
            assert key == "workflow_runs"
            yield {
                "id": 999,
                "name": "Test Workflow",
                "status": "completed",
                "conclusion": "success",
                "created_at": "2026-08-19T10:00:00Z",
                "run_started_at": "2026-08-19T10:00:15Z",
                "updated_at": "2026-08-19T10:05:00Z",
                "run_number": 1,
                "run_attempt": 1,
                "head_branch": "main",
                "event": "push",
            }
        elif "/repos?" in path and "type=all" in path:
            assert key is None
            yield {"name": "test-repo", "archived": False, "private": False}

    globals()['gh'] = _mock_gh_first_poll_runs
    globals()['gh_paged'] = _mock_gh_paged_first_poll
    try:
        # First poll with _first_successful_poll=True: job timings are SKIPPED
        lines_first = []
        assert _first_successful_poll, "flag must start True"
        _first_successful_poll = True  # ensure it's set
        collect_workflow_runs(lines_first)
        body_first = "\n".join(lines_first)
        # Job-timing DATA samples should NOT appear on first poll (TYPE/HELP lines are always there)
        # A sample line has format: metric{labels} value
        assert not any(line.startswith("github_ci_job_queue_seconds{") for line in lines_first), \
            "first poll must skip job-timing sample collection when _first_successful_poll=True"
        # The run_updated_timestamp samples should still be there (not a job timing)
        assert any(line.startswith("github_workflow_run_updated_timestamp{") for line in lines_first), \
            "workflow run metric samples must be emitted even on first poll"
        # The busy-slot gauge costs no extra API call, so it emits even on first poll — and the
        # fixed-capacity pools read 0 explicitly when idle (ask-D instrument).
        assert any(line.startswith('github_ci_runner_busy_jobs{') and line.endswith(" 0")
                   for line in lines_first), \
            "busy-slot gauge must emit explicit zeros for the fixed-capacity pools on an idle poll"

        # Verify _first_successful_poll is reset after collect_workflow_runs
        # (simulating what happens in poll_forever after this collector succeeds)
        _first_successful_poll = False

        # Second poll with _first_successful_poll=False: job timings ARE INCLUDED
        lines_second = []
        _first_successful_poll = False
        collect_workflow_runs(lines_second)
        # Job-timing DATA samples should appear on second poll (when run is still in window)
        assert any(line.startswith("github_ci_job_queue_seconds{") for line in lines_second), \
            "second poll must include job-timing sample collection when _first_successful_poll=False"
        assert any(line.startswith("github_ci_job_duration_seconds{") for line in lines_second), \
            "job duration metric samples must be emitted"
        # FU-273: the completion series carries the runner POD name + the conclusion, valued at
        # completed_at — the ARC exercise evidence joins it to kube_pod_info{node}.
        done = [line for line in lines_second if line.startswith("github_ci_job_completed_timestamp{")]
        assert len(done) == 1, f"one completion series (the runner-less job emits none): {done}"
        assert 'runner_name="homelab-ephemeral-abcde-runner-xyz12"' in done[0], done[0]
        assert 'conclusion="success"' in done[0], done[0]
        assert done[0].endswith(" " + str(epoch("2026-08-19T10:00:50Z"))), done[0]
    finally:
        globals()['gh'] = saved_gh_for_first_poll
        globals()['gh_paged'] = saved_gh_paged_for_first_poll
        _first_successful_poll = True  # reset to initial state
        _job_timings.clear()
        _jobs_fetched.clear()

    # ── #1138: park-blocking count pagination (per_page=100 on dependencies/blocking) ──────────────
    # The blocking-edge read for codeowner-parked PRs must request 100 items per page so the count
    # does not saturate at GitHub's default page size (30). This test exercises the full code path
    # through collect_open_prs with a mocked GraphQL response and mocked gh() calls.
    saved_graphql = globals().get('graphql')
    saved_gh_for_park = globals()['gh']
    saved_open_prs_prev = dict(_open_prs_prev)
    _open_prs_prev.clear()
    _AGENT_ISSUE_NUMBERS.clear()
    _GOAL_TREES.clear()
    gh_calls = []

    def _mock_graphql_park_blocking(query, variables):
        """Return a fixture with one repo and one PR that triggers the park blocking code path."""
        return {
            "organization": {
                "repositories": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [
                        {
                            "name": "test-repo",
                            "agentIssues": {"nodes": []},
                            "pullRequests": {
                                "nodes": [
                                    {
                                        "number": 123,
                                        "isDraft": False,
                                        "updatedAt": "2026-09-01T00:00:00Z",
                                        "reviewDecision": "REVIEW_REQUIRED",
                                        "baseRefName": "main",
                                        "headRefName": "fix/foo",
                                        "mergeStateStatus": "CLEAN",
                                        "labels": {"nodes": []},
                                        "reviews": {
                                            "nodes": [
                                                {
                                                    "author": {"login": "homelab-reviewer[bot]"},
                                                    "state": "APPROVED",
                                                    "submittedAt": "2026-09-01T00:05:00Z",
                                                }
                                            ]
                                        },
                                        "headRefOid": "abc123def",
                                        "autoMergeRequest": None,
                                        "commits": {
                                            "nodes": [
                                                {
                                                    "commit": {
                                                        "committedDate": "2026-09-01T00:00:00Z",
                                                        "messageHeadline": "fix: something",
                                                        "statusCheckRollup": {"state": "SUCCESS"},
                                                    }
                                                }
                                            ]
                                        },
                                    }
                                ]
                            },
                        }
                    ],
                }
            }
        }

    def _mock_gh_park_blocking(path, token=None):
        """Mock gh() for park blocking test: record calls and return appropriate responses."""
        gh_calls.append(path)
        # Assert full path format to catch org-less URL regressions (FU-108, #1469)
        assert path.startswith(f"/repos/{ORG}/"), \
            f"All /repos/ paths must include org segment; got: {path}"
        if "/pulls/" in path and "/files" in path:
            return [{"filename": "src/owned.py"}]
        if "/pulls/" in path and "/dependencies" not in path and "/issues/" not in path:
            return {"body": "This PR fixes #456"}
        if "/dependencies/blocking" in path:
            # Return 35 items to verify pagination doesn't saturate at default 30
            return [{"id": i} for i in range(35)]
        if "/issues/" in path and "/dependencies" not in path:
            return {"title": "Some issue"}
        return {}

    globals()['graphql'] = _mock_graphql_park_blocking
    globals()['gh'] = _mock_gh_park_blocking
    saved_fetch_codeowners = globals()['fetch_codeowners']
    globals()['fetch_codeowners'] = lambda repo, base, private: parse_codeowners("/src/ @owner")
    _pr_files_cache.clear()
    try:
        park_lines = []
        collect_open_prs(park_lines)
        park_body = "\n".join(dedupe_exposition(park_lines))

        # Verify the park blocking count metric is emitted with the correct count (35)
        assert 'github_pull_request_park_blocking_count{' in park_body, \
            f"park blocking count metric must be emitted; got:\n{park_body}"
        assert 'issue="456"' in park_body, \
            f"park blocking count must reference closing issue 456; got:\n{park_body}"
        # The count should be 35 (all items returned, not capped at 30)
        assert ' 35' in park_body.split("github_pull_request_park_blocking_count")[-1].split("\n")[0], \
            f"park blocking count must be 35 (not capped at 30); got:\n{park_body}"

        # Verify the blocking dependencies URL includes per_page=100
        blocking_calls = [c for c in gh_calls if "/dependencies/blocking" in c]
        assert len(blocking_calls) == 1, f"expected 1 blocking call, got {len(blocking_calls)}"
        assert "per_page=100" in blocking_calls[0], \
            f"blocking dependencies URL must include per_page=100; got: {blocking_calls[0]}"

        # Verify the codeowner_park metric is also emitted (the PR is parked)
        assert 'github_pull_request_codeowner_park{' in park_body, \
            f"codeowner park metric must be emitted for a bot-approved REVIEW_REQUIRED PR; got:\n{park_body}"
    finally:
        if saved_graphql:
            globals()['graphql'] = saved_graphql
        else:
            globals().pop('graphql', None)
        globals()['gh'] = saved_gh_for_park
        globals()['fetch_codeowners'] = saved_fetch_codeowners
        _pr_files_cache.clear()
        _open_prs_prev.clear()
        _open_prs_prev.update(saved_open_prs_prev)
        _AGENT_ISSUE_NUMBERS.clear()
        _GOAL_TREES.clear()

    # ── codeowner-park precision (2026-12-22): a park is a CODEOWNERS-owned changed file + EVERY
    # required bot's live approval. Driven through collect_open_prs against the COMMITTED root
    # CODEOWNERS (the contract source), so the expectations below follow from that file:
    # no `*` row and no `islands/` row → islands/** is unowned; `/.agents/ @RasmusSoot` and
    # `/agents/ @RasmusSoot` own those trees, `/.github/workflows/` (owner-less) un-owns the
    # workflows under `/.github/`; `/argocd/components/  @RasmusSoot` then the
    # owner-less carve-out `/argocd/components/agent-images/images.env` (last match wins → unowned).
    # homelab ∈ SPECS_REVIEW_REPOS → homelab-specs-reviewer's approval is required too (ADR-155).
    assert not codeowned_paths(parse_codeowners("docs/* @o"), ["docs/a/b.md"]), "docs/* is not recursive"
    assert codeowned_paths(parse_codeowners("docs/* @o"), ["docs/a.md"]), "docs/* owns its direct files"
    assert codeowned_paths(parse_codeowners("*.js @o"), ["a/b/c.js"]), "*.js matches at any depth"
    assert codeowned_paths(parse_codeowners("apps/ @o"), ["x/apps/y.txt"]), "apps/ matches any apps dir"
    assert not codeowned_paths(parse_codeowners("/apps/ @o"), ["x/apps/y.txt"]), "/apps/ is root-anchored"
    assert codeowned_paths(parse_codeowners("* @o\n/islands/"), ["a.md"]) == ["a.md"]
    assert not codeowned_paths(parse_codeowners("* @o\n/islands/"), ["islands/x.py"]), "owner-less row un-owns"
    _co_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "CODEOWNERS")
    with open(_co_path) as fh:
        _real_rules = parse_codeowners(fh.read())
    _rv = lambda login: {"author": {"login": login}, "state": "APPROVED", "submittedAt": "2026-12-22T20:00:00Z"}
    _one_bot = [_rv("homelab-reviewer")]
    _both = [_rv("homelab-reviewer"), _rv("homelab-specs-reviewer")]
    # number → (reviews, changed files, expected park)
    _cases = {
        1: (_one_bot, ["islands/scan/run.py"], False),            # island PR, one bot approval
        2: (_both, ["islands/scan/run.py", "islands/scan/specs/s.md"], False),  # both bots, no CODEOWNERS match
        3: (_both, [".agents/review.md"], True),                  # owned path, both bots → the human read
        4: (_both, ["agents/meta-events.sh", "islands/x.py"], True),  # one owned file is enough
        8: (_both, [".github/workflows/ci.yml"], False),          # owner-less /.github/workflows/ after /.github/
        5: (_one_bot, [".agents/review.md"], False),              # owned, but the specs reviewer is still due
        6: (_both, ["argocd/components/agent-images/images.env"], False),  # carve-out wins (last match)
        7: (_both, ["argocd/components/agent-images/image-paths.yaml"], True),  # the owned rest of it
    }

    def _pr_node(n, reviews):
        return {"number": n, "isDraft": False, "createdAt": "2026-12-22T19:00:00Z",
                "updatedAt": "2026-12-22T20:00:00Z", "reviewDecision": "REVIEW_REQUIRED",
                "baseRefName": "master", "headRefName": f"fix/case-{n}", "mergeStateStatus": "BEHIND",
                "labels": {"nodes": []}, "reviews": {"nodes": reviews}, "headRefOid": f"sha{n}",
                "autoMergeRequest": {"enabledAt": "2026-12-22T19:00:00Z"},
                "commits": {"nodes": [{"commit": {"committedDate": "2026-12-22T19:00:00Z",
                                                  "messageHeadline": "x",
                                                  "statusCheckRollup": {"state": "SUCCESS"}}}]}}

    def _mock_graphql_precision(query, variables):
        return {"organization": {"repositories": {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"name": "homelab", "isPrivate": False, "agentIssues": {"nodes": []},
                       "pullRequests": {"nodes": [_pr_node(n, c[0]) for n, c in _cases.items()]}}]}}}

    def _mock_gh_precision(path, token=None):
        m = re.match(rf"^/repos/{ORG}/homelab/pulls/(\d+)/files", path)
        if m:
            return [{"filename": f} for f in _cases[int(m.group(1))][1]]
        if "/pulls/" in path and "/issues/" not in path:
            return {"body": ""}
        return {}

    saved_open_prs_prev = dict(_open_prs_prev)
    saved_fetch_codeowners = globals()['fetch_codeowners']
    globals()['graphql'] = _mock_graphql_precision
    globals()['gh'] = _mock_gh_precision
    globals()['fetch_codeowners'] = lambda repo, base, private: _real_rules
    _pr_files_cache.clear()
    try:
        prec_lines = []
        collect_open_prs(prec_lines)
        parked = {int(m) for m in re.findall(
            r'^github_pull_request_codeowner_park\{[^}]*number="(\d+)"', "\n".join(prec_lines), re.M)}
        want = {n for n, c in _cases.items() if c[2]}
        assert parked == want, f"codeowner park set: got {sorted(parked)}, want {sorted(want)}"
        # an unreadable CODEOWNERS keeps the legacy verdict: a missed real park is the worse error
        globals()['fetch_codeowners'] = lambda repo, base, private: None
        _pr_files_cache.clear()
        assert codeowner_park_verdict("homelab", _pr_node(2, _both)) is True
        assert codeowner_park_verdict("homelab", _pr_node(1, _one_bot)) is False
        # a public repo with no CODEOWNERS at all has no codeowner gate
        globals()['fetch_codeowners'] = lambda repo, base, private: []
        assert codeowner_park_verdict("homelab", _pr_node(3, _both)) is False
    finally:
        if saved_graphql:
            globals()['graphql'] = saved_graphql
        else:
            globals().pop('graphql', None)
        globals()['gh'] = saved_gh_for_park
        globals()['fetch_codeowners'] = saved_fetch_codeowners
        _pr_files_cache.clear()
        _open_prs_prev.clear()
        _open_prs_prev.update(saved_open_prs_prev)
        _AGENT_ISSUE_NUMBERS.clear()
        _GOAL_TREES.clear()

    # ── #1187: cired edge-trigger coverage — real run_attempt on rollup + REST-fallback paths ──
    # The rollup path (statusCheckRollup readable, ci_state == "failure") calls ci_state_from_runs
    # to fetch the real run_attempt so a same-head rerun re-rings the doorbell (homelab#1166).
    # The REST-fallback path (rollup FORBIDDEN-null) also returns the real run_attempt from
    # ci_state_from_runs. Both paths must propagate it to maybe_dispatch_cired.
    #
    # Test 1: maybe_dispatch_cired directly — the dedup key includes run_attempt.
    _cired_dispatched.clear()
    _stacks_cache.update({
        "at": time.monotonic(),
        "map": {"circles": {"stack": "circles", "loop_ns": "circles-agents"}},
        "stack_of": {"oracle-fleet": "oracle", "circles": "circles"},
    })
    cired_posted = []

    class _CiredResp:
        def read(self):
            return b""
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False

    def _record_cired(req, timeout=None):
        cired_posted.append((req.full_url, json.loads((req.data or b"{}").decode())))
        return _CiredResp()

    saved_urlopen_cired, saved_url_cired = urllib.request.urlopen, COORDINATE_WEBHOOK_URL
    urllib.request.urlopen = _record_cired
    COORDINATE_WEBHOOK_URL = "http://agent-loop.invalid/coordinate"
    try:
        def cired(repo, number, head_sha, run_attempt=0):
            del cired_posted[:]
            maybe_dispatch_cired(
                repo, number, head_sha,
                ci_state="failure", armed=True, draft=False,
                labels=set(),
                run_attempt=run_attempt,
            )
            return list(cired_posted)

        # Fires with real run_attempt=2 — the dedup key includes it.
        fired = cired("test-repo", 1187, "deadbeefcafe", run_attempt=2)
        assert len(fired) == 1, fired
        assert fired[0][0] == COORDINATE_WEBHOOK_URL
        assert fired[0][1] == {"repo": "test-repo", "number": "1187",
                               "head_sha": "deadbeefcafe"}, fired[0][1]
        # Same (repo, number, head_sha, run_attempt) must NOT re-ring.
        assert cired("test-repo", 1187, "deadbeefcafe", run_attempt=2) == [], \
            "same (repo, number, head_sha, run_attempt) must dedup"
        # Same head_sha but NEW run_attempt (rerun) MUST re-ring (homelab#1108).
        fired_rerun = cired("test-repo", 1187, "deadbeefcafe", run_attempt=3)
        assert len(fired_rerun) == 1, f"rerun with new attempt must re-ring: {fired_rerun}"
        assert fired_rerun[0][1] == {"repo": "test-repo", "number": "1187",
                                     "head_sha": "deadbeefcafe"}, fired_rerun[0][1]
        # run_attempt=0 (no rerun expected) must NOT re-ring if already dispatched with 0.
        _cired_dispatched.clear()
        fired_zero = cired("test-repo", 1188, "f00df00d", run_attempt=0)
        assert len(fired_zero) == 1, "run_attempt=0 must fire"
        assert cired("test-repo", 1188, "f00df00d", run_attempt=0) == [], \
            "run_attempt=0 must dedup on repeat"
        # Non-red conditions must NOT fire.
        del cired_posted[:]
        maybe_dispatch_cired(
            "test-repo", 1189, "deadbeef",
            ci_state="success", armed=True, draft=False,
            labels=set(), run_attempt=0,
        )
        assert cired_posted == [], "green PR must not ring cired"
        del cired_posted[:]
        maybe_dispatch_cired(
            "test-repo", 1190, "deadbeef",
            ci_state="failure", armed=False, draft=False,
            labels=set(), run_attempt=0,
        )
        assert cired_posted == [], "unarmed PR must not ring cired"
        del cired_posted[:]
        maybe_dispatch_cired(
            "test-repo", 1191, "deadbeef",
            ci_state="failure", armed=True, draft=True,
            labels=set(), run_attempt=0,
        )
        assert cired_posted == [], "draft PR must not ring cired"
        # Exclusion labels must block.
        for excl in ("agent/error", "agent/arbitrate", "major", "major/awaiting-human", "automerge"):
            del cired_posted[:]
            maybe_dispatch_cired(
                "test-repo", 1192, "deadbeef",
                ci_state="failure", armed=True, draft=False,
                labels={excl}, run_attempt=0,
            )
            assert cired_posted == [], f"PR with label {excl!r} must not ring cired"
        # Empty webhook URL disables the edge.
        COORDINATE_WEBHOOK_URL = ""
        del cired_posted[:]
        maybe_dispatch_cired(
            "test-repo", 1193, "deadbeef",
            ci_state="failure", armed=True, draft=False,
            labels=set(), run_attempt=2,
        )
        assert cired_posted == [], "empty webhook URL must disable cired edge"
    finally:
        urllib.request.urlopen, COORDINATE_WEBHOOK_URL = saved_urlopen_cired, saved_url_cired
        _cired_dispatched.clear()

    # Test 2: rollup path in collect_open_prs — statusCheckRollup state="FAILURE" triggers
    # ci_state_from_runs to fetch the real run_attempt, which propagates to maybe_dispatch_cired.
    saved_graphql_cired = globals().get('graphql')
    saved_gh_cired = globals()['gh']
    saved_open_prs_prev_cired = dict(_open_prs_prev)
    _open_prs_prev.clear()
    _cired_dispatched.clear()
    _AGENT_ISSUE_NUMBERS.clear()
    _GOAL_TREES.clear()
    cired_collect_posted = []

    def _record_cired_collect(req, timeout=None):
        cired_collect_posted.append((req.full_url, json.loads((req.data or b"{}").decode())))
        return _CiredResp()

    def _mock_graphql_rollup_red(query, variables):
        """Return a fixture with one repo and one PR that is red on the rollup path."""
        return {
            "organization": {
                "repositories": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [
                        {
                            "name": "test-repo",
                            "agentIssues": {"nodes": []},
                            "pullRequests": {
                                "nodes": [
                                    {
                                        "number": 1187,
                                        "isDraft": False,
                                        "updatedAt": "2026-09-01T00:00:00Z",
                                        "reviewDecision": "CHANGES_REQUESTED",
                                        "baseRefName": "goal/1162-exporter",
                                        "headRefName": "fix/test",
                                        "mergeStateStatus": "CLEAN",
                                        "labels": {"nodes": []},
                                        "reviews": {"nodes": []},
                                        "headRefOid": "abc123def",
                                        "autoMergeRequest": {"enabledAt": "2026-09-01T00:00:00Z"},
                                        "commits": {
                                            "nodes": [
                                                {
                                                    "commit": {
                                                        "committedDate": "2026-09-01T00:00:00Z",
                                                        "messageHeadline": "fix: test",
                                                        "statusCheckRollup": {"state": "FAILURE"},
                                                    }
                                                }
                                            ]
                                        },
                                    }
                                ]
                            },
                        }
                    ],
                }
            }
        }

    def _mock_gh_cired_rollup(path, token=None):
        """Mock gh() for cired rollup test: return a workflow run with run_attempt=2."""
        if "/actions/runs?" in path:
            return {
                "workflow_runs": [
                    {
                        "id": 1001,
                        "name": "CI",
                        "status": "completed",
                        "conclusion": "failure",
                        "run_number": 42,
                        "run_attempt": 2,
                        "workflow_id": 1,
                        "event": "pull_request",
                    }
                ]
            }
        return {}

    urllib.request.urlopen = _record_cired_collect
    COORDINATE_WEBHOOK_URL = "http://agent-loop.invalid/coordinate"
    globals()['graphql'] = _mock_graphql_rollup_red
    globals()['gh'] = _mock_gh_cired_rollup
    try:
        rollup_lines = []
        collect_open_prs(rollup_lines)
        # The cired dispatch must have fired with the real run_attempt=2 (not 0).
        cired_calls = [p for p in cired_collect_posted
                       if p[0] == "http://agent-loop.invalid/coordinate"]
        assert len(cired_calls) >= 1, \
            f"cired dispatch must fire for red rollup PR; got {cired_collect_posted}"
        # The dedup key includes run_attempt=2, so the same call again would dedup.
        # Verify the dispatch happened by checking _cired_dispatched.
        assert ("test-repo", "1187", "abc123def", 2) in _cired_dispatched, \
            f"cired dedup key must include run_attempt=2; got {_cired_dispatched}"
        # Regression: run_attempt=0 must NOT be in the dedup set (the real value is 2).
        assert ("test-repo", "1187", "abc123def", 0) not in _cired_dispatched, \
            "run_attempt=0 must NOT be used when the real value is 2"
    finally:
        globals()['graphql'] = saved_graphql_cired if saved_graphql_cired else (globals().pop('graphql', None) or None)
        globals()['gh'] = saved_gh_cired
        _open_prs_prev.clear()
        _open_prs_prev.update(saved_open_prs_prev_cired)
        _AGENT_ISSUE_NUMBERS.clear()
        _GOAL_TREES.clear()
        _cired_dispatched.clear()

    # Test 3: REST-fallback path in collect_open_prs — null statusCheckRollup (private repo)
    # triggers ci_state_from_runs which returns the real run_attempt.
    saved_graphql_cired_fb = globals().get('graphql')
    saved_gh_cired_fb = globals()['gh']
    saved_open_prs_prev_cired_fb = dict(_open_prs_prev)
    _open_prs_prev.clear()
    _cired_dispatched.clear()
    _AGENT_ISSUE_NUMBERS.clear()
    _GOAL_TREES.clear()
    cired_fb_posted = []

    def _record_cired_fb(req, timeout=None):
        cired_fb_posted.append((req.full_url, json.loads((req.data or b"{}").decode())))
        return _CiredResp()

    def _mock_graphql_no_rollup(query, variables):
        """Return a fixture with one repo and one PR with null statusCheckRollup (private repo)."""
        return {
            "organization": {
                "repositories": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [
                        {
                            "name": "private-repo",
                            "agentIssues": {"nodes": []},
                            "pullRequests": {
                                "nodes": [
                                    {
                                        "number": 42,
                                        "isDraft": False,
                                        "updatedAt": "2026-09-01T00:00:00Z",
                                        "reviewDecision": "APPROVED",
                                        "baseRefName": "main",
                                        "headRefName": "fix/private",
                                        "mergeStateStatus": "CLEAN",
                                        "labels": {"nodes": []},
                                        "reviews": {"nodes": []},
                                        "headRefOid": "f00df00d",
                                        "autoMergeRequest": {"enabledAt": "2026-09-01T00:00:00Z"},
                                        "commits": {
                                            "nodes": [
                                                {
                                                    "commit": {
                                                        "committedDate": "2026-09-01T00:00:00Z",
                                                        "messageHeadline": "fix: private",
                                                        "statusCheckRollup": None,
                                                    }
                                                }
                                            ]
                                        },
                                    }
                                ]
                            },
                        }
                    ],
                }
            }
        }

    def _mock_gh_cired_fallback(path, token=None):
        """Mock gh() for cired REST-fallback test: return a workflow run with run_attempt=3."""
        if "/actions/runs?" in path:
            return {
                "workflow_runs": [
                    {
                        "id": 2001,
                        "name": "CI",
                        "status": "completed",
                        "conclusion": "failure",
                        "run_number": 7,
                        "run_attempt": 3,
                        "workflow_id": 1,
                        "event": "pull_request",
                    }
                ]
            }
        return {}

    urllib.request.urlopen = _record_cired_fb
    COORDINATE_WEBHOOK_URL = "http://agent-loop.invalid/coordinate"
    globals()['graphql'] = _mock_graphql_no_rollup
    globals()['gh'] = _mock_gh_cired_fallback
    try:
        fb_lines = []
        collect_open_prs(fb_lines)
        # The cired dispatch must have fired with the real run_attempt=3 (from REST fallback).
        assert ("private-repo", "42", "f00df00d", 3) in _cired_dispatched, \
            f"cired dedup key must include run_attempt=3 from REST fallback; got {_cired_dispatched}"
        # Regression: run_attempt=0 must NOT be in the dedup set.
        assert ("private-repo", "42", "f00df00d", 0) not in _cired_dispatched, \
            "run_attempt=0 must NOT be used when REST fallback returns 3"
    finally:
        if saved_graphql_cired_fb:
            globals()['graphql'] = saved_graphql_cired_fb
        else:
            globals().pop('graphql', None)
        globals()['gh'] = saved_gh_cired_fb
        _open_prs_prev.clear()
        _open_prs_prev.update(saved_open_prs_prev_cired_fb)
        _AGENT_ISSUE_NUMBERS.clear()
        _GOAL_TREES.clear()
        _cired_dispatched.clear()
        urllib.request.urlopen = saved_urlopen_cired

    # The poll loop accumulates and deduplicates across multiple collectors within each cycle.
    # A fixture-driven seam tests that (a) _body grows monotonically across collectors, (b) _dupes
    # counts each real duplicate exactly once per cycle (the #669 round-2 regression), and
    # (c) _last_success advances only on a fully-successful cycle. This test uses mocked collectors
    # to drive the three properties without network or threading.
    _test_poll_forever_incremental_cycles()

    # ── homelab#1405: GraphQL partial-data error classification and metrics collection ─────────────
    # Test that error messages are classified into the three classes and the counter increments.
    global _graphql_partial_total
    _graphql_partial_total.clear()

    assert _classify_graphql_error("Resource limits for this query exceeded") == "resource-limit"
    assert _classify_graphql_error("this query exceeded GitHub's GraphQL node limit") == "resource-limit"
    assert _classify_graphql_error("Resource not accessible by personal access token") == "not-accessible"
    assert _classify_graphql_error("API rate limit exceeded") == "other"
    assert _classify_graphql_error("") == "other"

    # Test that the partial-data fixture emits correctly: simulate partial data errors and
    # verify they increment the counter and are classified.
    lines = []
    _graphql_partial_total["resource-limit"] = 3
    _graphql_partial_total["not-accessible"] = 2
    _graphql_partial_total["other"] = 1
    collect_graphql_partial_stats(lines)
    body = "\n".join(lines)

    assert 'github_exporter_graphql_partial_total{class="resource-limit",owner="teststuffstash"} 3' in body, \
        "resource-limit counter must be emitted"
    assert 'github_exporter_graphql_partial_total{class="not-accessible",owner="teststuffstash"} 2' in body, \
        "not-accessible counter must be emitted"
    assert 'github_exporter_graphql_partial_total{class="other",owner="teststuffstash"} 1' in body, \
        "other counter must be emitted"

    _graphql_partial_total.clear()

    # ── 2026-09-25: graphql pool from the GraphQL endpoint, never REST /rate_limit ──────────────
    # Inputs are the shapes recorded that day (REST resources.graphql 60 used / GraphQL headers
    # 1284 used on the same homelab-agents token); expected values are read off the inputs.
    _rest = {"core": {"limit": 5000, "remaining": 5000, "reset": 1790333005},
             "graphql": {"limit": 5000, "remaining": 4940, "reset": 1790332277}}
    _hdr = {"X-RateLimit-Limit": "5000", "X-RateLimit-Remaining": "3716",
            "X-RateLimit-Reset": "1790332250", "X-RateLimit-Resource": "graphql"}
    _pool = _parse_graphql_rate_limit(_hdr, b'{"data":{"rateLimit":{"limit":5000,"remaining":1,"resetAt":"2026-09-25T10:30:50Z"}}}')
    assert _pool == {"limit": 5000, "remaining": 3716, "reset": 1790332250}, f"headers win: {_pool}"
    # exhausted pool: body has no data, only the headers answer
    _pool0 = _parse_graphql_rate_limit(dict(_hdr, **{"X-RateLimit-Remaining": "0"}),
                                       b'{"errors":[{"type":"RATE_LIMITED","message":"API rate limit already exceeded for installation ID 142724430."}]}')
    assert _pool0 and _pool0["remaining"] == 0, f"exhausted pool must read 0, not vanish: {_pool0}"
    # body fallback: 2026-09-25T10:30:50Z == 1790332250 (the header reset above, same reply)
    assert _parse_graphql_rate_limit({}, b'{"data":{"rateLimit":{"limit":5000,"remaining":3716,"resetAt":"2026-09-25T10:30:50Z"}}}') \
        == {"limit": 5000, "remaining": 3716, "reset": 1790332250}
    assert _parse_graphql_rate_limit({}, b"not json") is None
    _rl = "\n".join(rate_limit_lines("coordinator-git", _rest, _pool))
    assert 'github_rate_limit_remaining{resource="graphql",token="coordinator-git"} 3716' in _rl, _rl
    assert 'github_rate_limit_remaining{resource="graphql",token="coordinator-git"} 4940' not in _rl, \
        "the REST graphql number must never be emitted"
    assert 'github_rate_limit_remaining{resource="core",token="coordinator-git"} 5000' in _rl
    _rl_hole = "\n".join(rate_limit_lines("coordinator-git", _rest, None))
    assert 'resource="graphql"' not in _rl_hole, "no GraphQL answer ⇒ a hole, never the REST fallback"
    assert 'resource="core"' in _rl_hole
    # 2026-10-10: the user PAT's REST /rate_limit said core used=0 while a counted request's
    # headers said 1072 used (remaining 3928) — the header pool wins; non-core headers are ignored.
    _core = _parse_header_pool({"X-RateLimit-Limit": "5000", "X-RateLimit-Remaining": "3928",
                                "X-RateLimit-Reset": "1791644408", "X-RateLimit-Resource": "core"}, "core")
    assert _core == {"limit": 5000, "remaining": 3928, "reset": 1791644408}, _core
    assert _parse_header_pool(_hdr, "core") is None, "graphql headers must not read as core"
    _rl_core = "\n".join(rate_limit_lines("exporter-pat", _rest, _pool, _core))
    assert 'github_rate_limit_remaining{resource="core",token="exporter-pat"} 3928' in _rl_core, _rl_core
    assert 'github_rate_limit_remaining{resource="core",token="exporter-pat"} 5000' not in _rl_core, \
        "the REST core number must not be emitted when the header pool answered"

    # ── homelab#1992: the dependency coverage gauges + Renovate liveness ────────────────────────
    # Inputs are a hand-written declared file in the generator's JSON shape; every expected value
    # is read off the input, never off the collector. Class 8 (complete, proven 2026-09-27T11:34:01Z
    # = epoch 1790508841) and class 9 (three gaps, never proven → no timestamp series).
    _cov_declared = {"classes": [
        {"id": 8, "name": "GitHub Actions", "rows": 5, "gap_rows": 0, "complete": True,
         "owner_may_leave": True, "last_proven": "2026-09-27T11:34:01Z", "last_proven_pr": 2021},
        {"id": 9, "name": "Ansible collections/roles", "rows": 0, "gap_rows": 0, "complete": False,
         "owner_may_leave": False, "last_proven": None, "last_proven_pr": None},
        {"id": 2, "name": "In-cluster images, GitOps", "rows": 16, "gap_rows": 16, "complete": False,
         "owner_may_leave": False, "last_proven": None, "last_proven_pr": None},
    ]}
    _cov = "\n".join(coverage_lines(_cov_declared))
    assert 'github_dependency_coverage_rows{class="8",class_name="GitHub Actions"} 5' in _cov, _cov
    assert 'github_dependency_coverage_gap_rows{class="2",class_name="In-cluster images, GitOps"} 16' in _cov, _cov
    assert 'github_dependency_coverage_complete{class="8",class_name="GitHub Actions"} 1' in _cov, _cov
    assert 'github_dependency_coverage_complete{class="9",class_name="Ansible collections/roles"} 0' in _cov, _cov
    assert 'github_dependency_coverage_last_proven_timestamp{class="8",class_name="GitHub Actions"} 1790508841' in _cov, _cov
    assert 'github_dependency_coverage_last_proven_timestamp{class="9"' not in _cov, \
        "never proven ⇒ NO timestamp series (absent, never 0 — a 0 would read as 'stale since 1970')"
    # The committed artifact itself must be the generator's shape (the ConfigMap ships this file).
    _committed = json.load(open(os.path.join(_HERE, "dependency-coverage.json")))
    assert _committed.get("classes") and all("gap_rows" in c and "complete" in c for c in _committed["classes"]), \
        "dependency-coverage.json is not in the generator's shape — re-run devbox run dependency-coverage"
    _cov_committed = "\n".join(coverage_lines(_committed))
    assert "github_dependency_coverage_rows{" in _cov_committed
    # An unreadable declared file publishes NOTHING (absent ≠ zero).
    _saved_cov_path = globals()["COVERAGE_DECLARED"]
    globals()["COVERAGE_DECLARED"] = os.path.join(_HERE, "does-not-exist.json")
    try:
        _none = []
        collect_dependency_coverage(_none)
        assert _none == [], "an unreadable coverage file must publish nothing"
    finally:
        globals()["COVERAGE_DECLARED"] = _saved_cov_path
    # Renovate liveness: the newest renovate/* PR per repo among its newest PRs of ANY label — a
    # deploy/* PR (labelled dependencies) must not count, a security-labelled renovate/* PR must
    # (the query carries no label filter: PR#2028 review); a repo with only first-party PRs emits
    # nothing.
    assert "labels:" not in _RENOVATE_QUERY, "the liveness query must not filter by label (security PRs carry `security`, not `dependencies`)"
    assert f"first:{RENOVATE_PR_WINDOW}," in _RENOVATE_QUERY
    _rl_repos = [
        {"name": "homelab", "pullRequests": {"nodes": [
            {"headRefName": "deploy/agent-base", "createdAt": "2026-09-27T12:50:00Z"},
            {"headRefName": "fix/1992-coverage-table", "createdAt": "2026-09-27T12:40:00Z"},
            {"headRefName": "renovate/jsdom-30.x", "createdAt": "2026-09-27T09:00:00Z"},
            {"headRefName": "renovate/github-actions", "createdAt": "2026-09-27T08:00:00Z"}]}},
        {"name": "agent-runtime", "pullRequests": {"nodes": [
            {"headRefName": "deploy/agent-base", "createdAt": "2026-09-27T12:50:00Z"}]}},
        None,
    ]
    _last = renovate_last_pr_per_repo(_rl_repos)
    # 2026-09-27T09:00:00Z == 1790499600 (the jsdom PR — newer than the pin PR, older than the
    # deploy PR that must not count)
    assert _last == {"homelab": 1790499600}, _last
    _saved_graphql_rl = globals().get("graphql")
    globals()["graphql"] = lambda query, variables: {"organization": {"repositories": {
        "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": _rl_repos}}}
    try:
        _rl_lines = []
        collect_renovate_liveness(_rl_lines)
        _rl_body = "\n".join(_rl_lines)
        assert 'github_renovate_last_pr_timestamp{owner="teststuffstash",repo="homelab"} 1790499600' in _rl_body, _rl_body
        assert 'repo="agent-runtime"' not in _rl_body, "no renovate/* PR ⇒ no series for that repo"
    finally:
        globals()["graphql"] = _saved_graphql_rl
    # DependencyClassProofStale's day literal is docs/dependency-classes.yaml's proof_recent_days,
    # carried into the committed JSON — the two must agree (PR#2028 review follow-up, closed here).
    _days = _committed.get("proof_recent_days")
    _stale_expr = " ".join(ln for ln in alert_rule(RULE_FILE, "DependencyClassProofStale") if "86400" in ln)
    assert isinstance(_days, int) and f"> {_days} * 86400" in _stale_expr, (
        f"DependencyClassProofStale must compare against proof_recent_days={_days!r} × 86400; expr: {_stale_expr!r}")
    # ── FU-252 per-subject refusal tracking — the STATE MODEL (collector header), row by row ──────
    # Every expected value follows from the model table: restated ends at a status on a NEWER commit, a
    # newer commit left status-less past the grace, or a later span-scoped verdict on the SAME commit;
    # stamped ends at a same-subject success or `baseline:`; group ends only at a same-group success.
    _drift = ("ansible opnsense: ansible-live-drift — live differs from ce90ef49 before this span "
              "(opnsense/kea-dhcp.py:192.168.2.71=2) — hum")
    _deny = ("stage 1: security-boundary (ansible opnsense) — the span touches 1 denied path(s) (WAN "
             "firewall/port forwards/WireGuard/ACME-DNS creds) — a human applies")
    _deny_legacy = ("ansible opnsense: security-boundary — the span touches 1 denied path(s) (WAN firewall/port "
                    "forwards/WireGuard/ACME-DNS creds) — a human applies")
    _stamp = "baseline: stamped by a human apply (mgmt-tf plan 20261117T200000Z-abc12345) — the span is accounted for"
    _postcheck = "main: applied, POST-CHECK regressed: x"
    _conv = "ansible opnsense: live matches master (--check changed=0) — nothing to apply"
    _mbx = "ansible matchbox: live matches master (--check changed=0) — nothing to apply"
    _mainok = "main: +1 ~0 -0 applied by the management box"
    _allow = "main: 2 address(es) outside the apply allowlist — human apply"
    # (at, commit-time, sha, state, desc); commit times 100, 200, 300 … = commits c1, c2, c3 …
    _e = lambda at, c, st, d: (at, c, f"c{c}", st, d)
    def _std(evs, commits=None, now=10**6):
        return set(mgmt_standing(evs, commits or {f"c{e[1]}": e[1] for e in evs}, now=now, grace=1800)[0])
    assert mgmt_subject(_deny_legacy) == "stage 1", "legacy security-boundary text is the span verdict (finding 5)"
    assert mgmt_subject("x") == "-" and mgmt_kind("main", _postcheck) == "stamped" and mgmt_kind("ansible g", _drift) == "group"
    # restated
    assert _std([_e(1, 100, "failure", _allow), _e(2, 200, "failure", _allow)]) == {"main"}, "restated on each commit: stands"
    assert _std([_e(1, 100, "failure", _allow), _e(2, 200, "failure", _drift)]) == {"ansible opnsense"}, "a status on a newer commit ends restated"
    assert _std([_e(1, 100, "failure", _allow), _e(2, 100, "success", _stamp)]) == set(), "the stamp on the SAME commit ends restated"
    assert _std([_e(1, 100, "failure", _allow), _e(2, 100, "success", _conv)]) == {"main"}, "a group event on the same commit never does (finding 4)"
    assert _std([_e(1, 100, "failure", _allow)], {"c100": 100, "c200": 200}, now=200 + 1801) == set(), "a newer commit status-less past the grace: taken silently"
    assert _std([_e(1, 100, "failure", _allow)], {"c100": 100, "c200": 200}, now=200 + 60) == {"main"}, "inside the grace (the box has not ticked): stands"
    assert _std([_e(1, 100, "failure", _deny_legacy), _e(5, 100, "success", _stamp)]) == set(), "legacy boundary ends at the stamp (finding 5)"
    assert _std([_e(1, 100, "failure", "policy: ansible opnsense row names no plays — human"),
                 _e(2, 200, "success", _mainok)]) == set(), "a policy refusal is restated: a newer commit's verdict ends it (finding 2)"
    # stamped
    assert _std([_e(1, 100, "failure", _postcheck), _e(2, 100, "success", _mbx)]) == {"main"}, \
        "finding 4: a group success (the re-read) on the same sha does not end a stamped root failure"
    assert _std([_e(1, 100, "failure", _postcheck), _e(2, 200, "success", _mbx)]) == {"main"}, "nor on a newer commit"
    assert _std([_e(1, 100, "failure", _postcheck), _e(2, 200, "success", "provisioning: +1 ~0 -0 applied by the management box")]) == {"main"}, "nor another root"
    assert _std([_e(1, 100, "failure", _postcheck), _e(2, 300, "success", _mainok)]) == set(), "a same-root success ends it"
    assert _std([_e(1, 100, "failure", _postcheck), _e(2, 300, "success", _stamp)]) == set(), "the stamp ends it"
    # group
    assert _std([_e(1, 100, "failure", _drift), _e(2, 200, "success", _mainok), _e(3, 300, "success", _stamp)]) == {"ansible opnsense"}, \
        "neither an unrelated success nor the stamp ends a group refusal"
    assert _std([_e(1, 100, "failure", _drift), _e(2, 100, "success", _stamp)]) == {"ansible opnsense"}, \
        "finding 1's scenario: the stamp on the refused sha does not erase the group refusal"
    assert _std([_e(1, 100, "failure", _drift), _e(9, 900, "success", _conv)]) == set(), "the group's own success (bracket or hourly re-read) ends it"
    assert _std([_e(1, 100, "failure", _drift)], {"c100": 100, "c200": 200}, now=10**6) == {"ansible opnsense"}, "a group refusal survives status-less commits"
    _rp = mgmt_standing([_e(1793500000, 1793500000, "failure", _drift),
                         _e(1793900000, 1793900000, "failure", "ansible opnsense: ansible-live-drift still stands (re-read: live differs from master) — refused since 1793469849 — human")])[0]
    assert _rp["ansible opnsense"]["since"] == 1793469849, f"a re-post continues the run; its epoch can only move since EARLIER: {_rp}"

    # ── the collector end to end: EVERY status per sha (finding 1), retention (3), floored per subject (6)
    def _node(c, latest=None):
        st = {"context": {"state": "X", "createdAt": latest}} if latest else {"context": None}
        return {"oid": f"c{c}", "committedDate": datetime.fromtimestamp(c, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": st}
    _iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _T0 = 1793469849   # 2026-10-31T18:04:09Z, f50222b1's commit time
    _statuses = {}     # sha -> [(createdAt, state, desc)] — the REST answer, newest first like GitHub
    def _page(cs):
        return [_node(c, _iso(max(t for t, _, _ in _statuses[f"c{c}"])) if f"c{c}" in _statuses else None)
                for c in sorted(cs, reverse=True)]
    _mgmt_pages = {}
    _calls = {"gql": 0, "rest": 0}
    def _fake_graphql(query, variables):
        _calls["gql"] += 1
        nodes, more, cur = _mgmt_pages[variables.get("after")]
        return {"repository": {"ref": {"target": {"history": {"pageInfo": {"hasNextPage": more, "endCursor": cur}, "nodes": nodes}}}}}
    def _fake_gh(path, token=None):
        _calls["rest"] += 1
        sha = path.split("/commits/")[1].split("/")[0]
        return [{"context": "management-apply", "state": st, "description": d, "created_at": _iso(t)}
                for t, st, d in sorted(_statuses.get(sha, []), reverse=True)] + [{"context": "ci", "state": "failure", "description": "x", "created_at": _iso(_T0)}]
    _saved_mgmt = {k: globals()[k] for k in ("graphql", "gh", "MGMT_APPLY_KEEP_DAYS", "MGMT_APPLY_WALK_PAGES", "_mgmt_commits",
                                             "_mgmt_statuses", "_mgmt_seen_latest", "_mgmt_cold", "_mgmt_walk_floor", "_mgmt_floored")}
    def _reset(walk=5, keep=100000):
        globals().update(graphql=_fake_graphql, gh=_fake_gh, MGMT_APPLY_KEEP_DAYS=keep, MGMT_APPLY_WALK_PAGES=walk,
                         _mgmt_commits={}, _mgmt_statuses={}, _mgmt_seen_latest={}, _mgmt_cold=True,
                         _mgmt_walk_floor=False, _mgmt_floored={})
    def _run():
        _l = []; collect_mgmt_apply(_l); return "\n".join(_l)
    _op = 'context="management-apply",repo="homelab",subject="ansible opnsense"'
    try:
        # finding 1: the router refuses at c1, a human stamps master = c1 → two statuses on ONE sha
        _statuses.update({"c%d" % _T0: [(_T0 + 600, "failure", _drift), (_T0 + 9000, "success", _stamp)]})
        _mgmt_pages.update({None: (_page([_T0, _T0 + 3600]), False, None)})
        _reset(); _b = _run()
        assert f'github_mgmt_apply_refused{{{_op}}} 1' in _b, "finding 1: the earlier group refusal on the stamped sha stands\n" + _b
        assert ('github_mgmt_apply_refused_since_timestamp{context="management-apply",repo="homelab",'
                f'since_sha="{("c%d" % _T0)[:8]}",subject="ansible opnsense"}} {_T0}') in _b, _b
        assert 'subject="baseline"} 0' in _b, _b
        assert _calls["gql"] == 1 and _calls["rest"] == 1, f"cold: one query, one REST per status-bearing sha: {_calls}"
        # a quiet cycle: one query, no REST; the converge (re-read) posts on a NEW sha → REST for it only
        _calls.update(gql=0, rest=0); _run(); assert _calls == {"gql": 1, "rest": 0}, _calls
        _statuses["c%d" % (_T0 + 7200)] = [(_T0 + 7300, "success", _conv)]
        _mgmt_pages[None] = (_page([_T0, _T0 + 3600, _T0 + 7200]), False, None)
        _calls.update(gql=0, rest=0); _b = _run()
        assert _calls == {"gql": 1, "rest": 1}, _calls
        assert f'github_mgmt_apply_refused{{{_op}}} 0' in _b, _b
        # finding 3: a standing group refusal older than the retention horizon is KEPT
        del _statuses["c%d" % (_T0 + 7200)]
        _mgmt_pages[None] = (_page([_T0, _T0 + 3600]), False, None)
        _reset(keep=1); _run(); _b = _run()   # keep 1 day: c0 is weeks old by the wall clock
        assert f'github_mgmt_apply_refused{{{_op}}} 1' in _b, "finding 3: retention never drops a standing run\n" + _b
        assert f'github_mgmt_apply_since_floored{{{_op}}} 0' in _b, "its start was read: not floored\n" + _b
        # finding 6: a capped cold walk floors only the run whose start may be unread
        _statuses.clear()
        _statuses["c%d" % (_T0 + 3600)] = [(_T0 + 3700, "failure", _drift)]                 # oldest read → floored
        _statuses["c%d" % (_T0 + 7200)] = [(_T0 + 7300, "success", _mainok)]
        _statuses["c%d" % (_T0 + 10800)] = [(_T0 + 10900, "failure", _postcheck)]          # older events read → not
        _mgmt_pages.update({None: (_page([_T0 + 3600, _T0 + 7200, _T0 + 10800]), True, "p2")})
        _reset(walk=1); _b = _run()
        assert f'github_mgmt_apply_since_floored{{{_op}}} 1' in _b, _b
        assert 'github_mgmt_apply_since_floored{context="management-apply",repo="homelab",subject="main"} 0' in _b, \
            "finding 6: a subject whose run starts after read history is not floored\n" + _b
        # round 2, the cold-walk half of finding 3: a group refusal whose ONLY record lies beyond a capped
        # walk is invisible (no series at all) — which is why the box re-posts a standing one every 7 days
        _statuses.clear()
        _statuses["c%d" % _T0] = [(_T0 + 600, "failure", _drift)]
        _mgmt_pages.update({None: (_page([_T0 + 30 * 86400, _T0 + 31 * 86400]), True, "p2"),
                            "p2": (_page([_T0]), False, None)})
        _reset(walk=1); _b = _run()
        assert 'subject="ansible opnsense"' not in _b, "beyond the walk: unseen (the limit the re-post covers)\n" + _b
        # … and with the box's re-post inside the walk, the refusal stands with its ORIGINAL age, not floored
        _repost = f"ansible opnsense: ansible-live-drift still stands (re-read: live differs from master) — refused since {_T0} — human"
        _statuses["c%d" % (_T0 + 30 * 86400)] = [(_T0 + 30 * 86400 + 60, "failure", _repost)]
        _mgmt_pages[None] = (_page([_T0 + 30 * 86400, _T0 + 31 * 86400]), True, "p2")
        _reset(walk=1); _b = _run()
        assert f'github_mgmt_apply_refused{{{_op}}} 1' in _b, _b
        assert f'subject="ansible opnsense"}} {_T0}' in _b, "the re-post carries the run's first epoch: age kept\n" + _b
        assert f'github_mgmt_apply_since_floored{{{_op}}} 0' in _b, "its start is known: not floored\n" + _b
        # an unreadable history raises (the collector fails, its last lines carry over) — never a green sample
        globals()["graphql"] = lambda q, v: {"repository": None}
        try:
            collect_mgmt_apply([]); raise AssertionError("unreadable history must raise")
        except RuntimeError:
            pass
    finally:
        globals().update(_saved_mgmt)
    # The promtool copies of the two alerts cannot drift from the CR (the mgmt-apply pin's shape).
    for _alert in ("RenovateSilent", "DependencyClassProofStale"):
        _shipped_cov = alert_rule(RULE_FILE, _alert)
        _fixture_cov = alert_rule(COVERAGE_FIXTURE_RULES, _alert)
        assert _shipped_cov, f"{_alert} missing from prometheusrule.yaml"
        assert _shipped_cov == _fixture_cov, (
            f"{_alert} in dependency-coverage.promtool-rules has DRIFTED from prometheusrule.yaml — "
            "re-extract it (the yq one-liner is in dependency-coverage.promtool-rules)\n"
            + "\n".join(_shipped_cov) + "\n--- fixture ---\n" + "\n".join(_fixture_cov))

    # review edge: a PR parked agent/blocked is not POSTed; the same PR without the label is.
    _rv_saved, _rv_posts = (REVIEW_WEBHOOK_URL, urllib.request.urlopen), []

    class _RvResp:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def _rv_open(req, timeout=None):
        _rv_posts.append(json.loads(req.data)["number"])
        return _RvResp()

    globals()["REVIEW_WEBHOOK_URL"], urllib.request.urlopen = "http://review.invalid/review", _rv_open
    try:
        for _rv_n, _rv_labels in ((201, {"deps-review", "agent/blocked"}), (202, {"deps-review"})):
            maybe_dispatch_review(
                "selftest-review-edge", _rv_n, "a" * 40, ci_state="success",
                review_decision="changes_requested", armed=True, draft=False, labels=_rv_labels,
                newest_commit_at="2026-08-19T12:00:00Z", newest_review_at="2026-08-19T10:00:00Z")
    finally:
        globals()["REVIEW_WEBHOOK_URL"], urllib.request.urlopen = _rv_saved
    assert _rv_posts == ["202"], (
        f"review edge: expected one POST, for the PR without agent/blocked — got {_rv_posts}")
    print("github-exporter self-test: OK (graphql rate-limit pool source (2026-09-25), closing-keyword regex coverage, goal walk, budget parse, verdict, membership, "
          "fallback query, queued-age series + alert wiring, agent-goals record pins + join "
          "shape, conflict edge-trigger, queued label-transition edge-trigger, vendor status "
          "scale, job-level queue/duration metrics + caching + retry on API failure, every-attempt jobs + partial-re-run dedup (FU-283), "
          "runner-pool split + busy-slot gauge (ask-D instrument), issue "
          "lifecycle series with re-queue first-epoch rule, first-poll job-timings skip when "
          "_first_successful_poll flag is set, sentinel head-changed edge-trigger, "
          "automerge-stamp edge-trigger (ADR-170), updater behind edge-trigger (ADR-111 #743), armed+BEHIND no-approval detector (homelab#1896), "
          "cired edge-trigger direct coverage with real run_attempt dedup (homelab#1187), "
          "rollup-path run_attempt propagation through collect_open_prs, "
          "REST-fallback-path run_attempt propagation through collect_open_prs, "
          "GraphQL partial-data error classification and counter metrics (homelab#1405), "
          "poll_forever incremental-cycle behavior with monotonic _body growth, dedup counter "
          "per cycle, and _last_success-only-on-full-success, dependency coverage gauges + "
          "Renovate liveness + their alert-copy pins (homelab#1992), per-subject mgmt-apply refusals (FU-252), codeowner-park precision (CODEOWNERS match + every required bot), blocked-on marker series + grammar parity (homelab#5812))")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    if not TOKEN:
        sys.exit("github-exporter: GITHUB_TOKEN is empty/unset — refusing to start")
    threading.Thread(target=poll_forever, daemon=True).start()
    threading.Thread(target=refresh_merged_window_forever, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 9504), Handler).serve_forever()
