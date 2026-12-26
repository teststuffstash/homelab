#!/usr/bin/env python3
"""chart-revert — the chart-pin revert receiver, OUTSIDE Argo Workflows' dependency cone.

The deterministic revert chain (agents/coordinator/deploy-revert-argo.yaml: one Argo Events
Sensor + four WorkflowTemplates) RUNS ON Argo Workflows, so a chart bump that breaks the Argo
controller also breaks the chain that would revert it (docs/dependency-upgrades.md §4 Rollout,
the dependency-cone rule). This receiver is the chain's shape re-hosted as a plain Deployment:
Alertmanager POSTs `ArgoControllerSilent` here directly (receiver `chart-revert`, route with
`continue: true` so the responder still sees the alert), and the revert logic — candidate query,
pin-only predicate, branch-name ledger, preemptive-auth clone, `git revert --no-edit`, the
`automerge`+`dependencies` PR the automerge stamp (MP-T15) approves — runs in this pod on the
chain's own image and credential (the `coordinator-git` Secret in agent-coordinator, mounted as a
file: the token lives ~1h and ESO refreshes it, so every run RE-READS the file, never an env
snapshot). Design: docs/designs/fu-1990-workflow-pin-revert.md Part 4. Operator ruling 2026-10-05
(after the seat's read of PR #2254): argo-workflows chart majors merge on their own the way
terraform provider majors do (ADR-141 as amended 2026-10-04) — a detector (`ArgoControllerSilent`,
step 1) + this revert actor (step 2) behind them.

SECOND TARGET KIND (2026-10-31, homelab#1988's base-image post-merge half): the coordinator IMAGE
pin. A deploy-pin of `registry.teststuff.net/agent-coordinator` that breaks the image at runtime
reddens every loop workflow (`AgentLoopWorkflowsFailing`, the per-loop-namespace failure belt) —
and the four chain templates RUN ON that image, so the chain would revert itself out of existence.
This receiver does not: its own image tag is pinned in ITS kustomization, which the deploy-pin
never writes (it does not list the agent-images Component), so it keeps running the tag it ran
before the bump. The revert is `git revert` of the deploy-pin squash commit (every changed line an
agent-coordinator pin: the Component's `- { name: …agent-coordinator, newTag: <tag> }` line,
`AGENT_COORDINATOR_IMAGE=`, `image: …agent-coordinator:<tag>`), which restores exactly the PREVIOUS
tag the bump replaced. The Component's file carries the agent-base pin too, so an agent-base
deploy-pin also touches it: a candidate that moved only ANOTHER image's pin line there is passed
over for the next older one (pick_image_candidate). Memory: `reverted-coordinator: <tag>` →
pin-only-lint check (k), keyed on the tag's `-g<sha>` source commit (a weekly rebuild of the same
source is the same version).
The ONSET legs of the same candidate predicate (operator ruling 2026-12-21, after #4744 reverted
#4742 and #4558 reverted #4553 — every failure the alert counted had run the PREVIOUS tag): a
coordinator pin is a candidate only if (1) at least one Failed/Error workflow the alert counted (the
alert's `exported_namespace`, finished inside the rule's 1 h range) STARTED after the pin merged —
read from the Argo server's workflow list (ARGO_SERVER, `server` auth mode: no credential) — and
(2) its removed and added tags differ in `-g<hex>` source: a same-source rebuild cannot be the cause.
Design: docs/designs/fu-1990-workflow-pin-revert.md Part 7.

Runs from a ConfigMap (the repo's DIY pattern — github-exporter, openrouter-proxy; kustomize's
configMapGenerator hash rolls the pod on edits). The operator flagged ConfigMap-shipped scripts as
an IMAGE candidate; at ~10 KiB this one is accepted here as is. Stdlib only; `git` and `gh` come
from the image (registry.teststuff.net/agent-coordinator — the same one the chain's templates
run; its `gh` is a wrapper that reads $GH_TOKEN_FILE per call).

HTTP (:8080):
  POST /alert    Alertmanager webhook v4 payload. Every alert with status=firing and an alertname
                 in TARGETS is QUEUED (one worker thread, serial — a clone+revert takes longer
                 than a webhook should block; Alertmanager re-POSTs on timeout and a second run is
                 made idempotent by the ledger anyway) and the request returns 200 at once.
                 Everything else is ignored, 200. Malformed JSON → 400.
                 DRILL: labels drill="true" + drill_pr=<n> (label or annotation) skips the
                 120-minute window and targets that MERGED PR — still pin-only, still ledgered.
  GET  /metrics  Prometheus text: chart_revert_alerts_total{outcome=...} (every outcome
                 pre-initialised at 0 so increase() sees the first one — the pod-admission lesson),
                 chart_revert_last_run_timestamp_seconds, chart_revert_webhooks_total{result=...}.
                 Gap G10 (the chain's report-only branch reports to nobody) is why the counter is
                 the durable report; every decision is also one JSON line on stdout (Alloy → Loki).
  GET  /healthz  200 once the server is up.

Outcomes (the `outcome` label):
  reverted      the revert PR is open, labelled automerge+dependencies and armed
  already       branch revert-chart-<sha8> / revert-coord-<sha8> exists (a racing/previous instance
                owns it), or master's pin is no longer the bumped version (already reverted or
                bumped again — stale alert)
  no_candidate  no merged PR in the window touched the target's pin file (not a rollback case —
                responder/operator lane owns it), or the alert has no target; image target: no pin in
                the window has a counted failure that started after its merge, or each is a
                same-source rebuild
  not_pin_only  chart: the squash commit changed something besides `targetRevision:` (+ comments)
                in that one file; image: a changed line that is not an agent-coordinator pin, or
                not exactly one tag moved — outside the revert class, a human reads it
  conflict      `git revert` conflicted — never forced, nothing pushed
  error         a read failed (gh/git/Argo server unreadable, no token, a drill without a merged PR,
                an image alert without exported_namespace): no revert on bad data, fail closed

Config (env): REPO_SLUG (teststuffstash/homelab), REVERT_WINDOW_MIN (120), ARGO_SERVER
(http://argo-workflows-server.argo.svc:2746 — the image target's workflow read), GH_TOKEN_FILE
(/var/run/coordinator-git/GH_TOKEN; GH_TOKEN env is the fallback), WORKDIR (/work — an emptyDir;
the clone, HOME and TMPDIR live under it because the root filesystem is read-only), PORT (8080).
"""

import base64
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# alertname → the pin it guards. kind=chart: the file ArgoCD reads the pin from and the chart name
# the `reverted-charts:` memory line names (pin-only-lint reads exactly that line from merged
# `revert-chart-*` PRs — check (h)). kind=image: the agent images' kustomize pin file (the
# agent-images Component, FU-328/FU-152 — one flow-style line per image) — a candidate must touch it
# — and the image every changed line must name; the memory line is `reverted-coordinator:` on
# `revert-coord-*` PRs (check (k)).
TARGETS = {
    "ArgoControllerSilent": {"kind": "chart", "file": "argocd/platform/argo-workflows.yaml", "chart": "argo-workflows"},
    "AgentLoopWorkflowsFailing": {"kind": "image", "file": "argocd/components/agent-images/kustomization.yaml",
                                  "image": "registry.teststuff.net/agent-coordinator", "chart": "agent-coordinator"},
}
OUTCOMES = ("reverted", "already", "no_candidate", "not_pin_only", "conflict", "error")
WEBHOOK_RESULTS = ("queued", "ignored", "bad_request")
BRANCH_PREFIX = "revert-chart-"
BRANCH_PREFIXES = {"chart": BRANCH_PREFIX, "image": "revert-coord-"}
PIN_LINE_RE = re.compile(r"^targetRevision:\s*(\S+)\s*(#.*)?$")
TAG = r"([A-Za-z0-9._-]+)"
PR_URL_RE = re.compile(r"/pull/(\d+)\s*$")
# A tag's SOURCE commit — pin-only-lint's coord_source (check (k)): the last `-g<hex>` (7+ hex) not
# followed by more hex; a tag without one is its own source.
SOURCE_RE = re.compile(r".*-(g[0-9a-f]{7,})(?![0-9a-f])")
NAMESPACE_RE = re.compile(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?")
# The AgentLoopWorkflowsFailing rule's range (argocd/resources/argo-workflows-alerts/prometheusrule.yaml,
# `increase(...[1h])`): a failure the alert counted finished inside it.
COUNTED_RANGE_MIN = 60

REPO_SLUG = os.environ.get("REPO_SLUG", "teststuffstash/homelab")
REVERT_WINDOW_MIN = int(os.environ.get("REVERT_WINDOW_MIN", "120"))
ARGO_SERVER = os.environ.get("ARGO_SERVER", "http://argo-workflows-server.argo.svc:2746").rstrip("/")
GH_TOKEN_FILE = os.environ.get("GH_TOKEN_FILE", "/var/run/coordinator-git/GH_TOKEN")
WORKDIR = os.environ.get("WORKDIR", "/work")
PORT = int(os.environ.get("PORT", "8080"))


def log(**fields):
    fields.setdefault("ts", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    print(json.dumps(fields, sort_keys=True), flush=True)


class RunError(Exception):
    """A read or write the receiver cannot trust — maps to outcome `error`, never a revert."""


class Outcome(Exception):
    """A terminal decision reached before the revert: carries the outcome label + the reason."""

    def __init__(self, outcome, reason):
        super().__init__(reason)
        self.outcome, self.reason = outcome, reason


# ── pure functions (unit-tested; no gh, no git) ──────────────────────────────────────────────


def select_alerts(payload):
    """The firing alerts whose alertname has a target. Raises ValueError on a malformed payload."""
    if not isinstance(payload, dict) or not isinstance(payload.get("alerts"), list):
        raise ValueError("payload is not an Alertmanager webhook body ({alerts: [...]})")
    out = []
    for a in payload["alerts"]:
        if not isinstance(a, dict) or a.get("status") != "firing":
            continue
        labels = a.get("labels") or {}
        if labels.get("alertname") in TARGETS:
            out.append(a)
    return out


def drill_target(alert):
    """The PR number a drill alert names, or None for a real alert. A drill WITHOUT a usable
    drill_pr raises — it must never fall through to the time-window path."""
    labels = alert.get("labels") or {}
    if str(labels.get("drill", "")).lower() != "true":
        return None
    raw = labels.get("drill_pr") or (alert.get("annotations") or {}).get("drill_pr")
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        raise RunError(f"drill alert without a numeric drill_pr (got {raw!r})")
    if n <= 0:
        raise RunError(f"drill_pr must be positive (got {n})")
    return n


def pick_candidate(prs, target_file, cutoff):
    """Newest MERGED PR at/after `cutoff` (ISO-8601 Z string) whose files include `target_file`.
    `revert-*` heads are never candidates (a revert of a revert ping-pongs). None = no candidate."""
    best = None
    for pr in prs:
        if not isinstance(pr, dict):
            continue
        head = pr.get("headRefName") or ""
        merged = pr.get("mergedAt") or ""
        oid = (pr.get("mergeCommit") or {}).get("oid") or ""
        files = [f.get("path") for f in (pr.get("files") or []) if isinstance(f, dict)]
        if head.startswith("revert-") or not oid or merged < cutoff or target_file not in files:
            continue
        if best is None or merged > best["mergedAt"]:
            best = pr
    return best


def classify_commit(files, target_file):
    """The pin-only predicate over a commit's `files` (the GitHub commits API shape: filename,
    status, patch). Returns ("pin_only", old, new) or raises Outcome(not_pin_only|error).

    Pin-only = the commit touched exactly `target_file`, and every changed line that is not a
    `#` comment is a `targetRevision:` line (#2254's diff rewrote the pin's comment block — that
    is allowed; a values edit, a blank line, any other key, any other file is not). Exactly one
    version removed and one added, and they differ. An absent patch is a read failure (fail
    closed), never 'no offending lines found'."""
    if not isinstance(files, list) or not files:
        raise RunError("commit has no files[] — cannot classify")
    names = sorted({f.get("filename", "") for f in files if isinstance(f, dict)})
    if names != [target_file]:
        raise Outcome("not_pin_only", f"commit touches {names}, not only {target_file}")
    patch = files[0].get("patch")
    if not patch or not isinstance(patch, str):
        raise RunError(f"commit's patch for {target_file} is empty/unreadable")
    removed, added, offending = [], [], []
    for line in patch.splitlines():
        if not line or line[0] not in "+-":
            continue
        content = line[1:].strip()
        if content.startswith("#"):
            continue
        m = PIN_LINE_RE.match(content)
        if not m:
            offending.append(line)
            continue
        (removed if line[0] == "-" else added).append(m.group(1))
    if offending:
        raise Outcome("not_pin_only", "changed lines outside the pin grammar: " + " | ".join(offending[:5]))
    if len(removed) != 1 or len(added) != 1:
        raise Outcome("not_pin_only", f"expected one targetRevision pair, got -{removed} +{added}")
    if removed[0] == added[0]:
        raise Outcome("not_pin_only", f"targetRevision unchanged ({added[0]}) — nothing to revert")
    return "pin_only", removed[0], added[0]


def flow_pin_re(image):
    """The Component's pin line for `image` — `- { name: <image>, newTag: <tag> }`, the one-line
    flow shape the deploy-pins rewrite by name (argocd/components/agent-images/kustomization.yaml)."""
    return re.compile(r"^-\s*\{\s*name:\s*" + re.escape(image) + r",\s*newTag:\s*" + TAG + r"\s*\}$")


ANY_FLOW_PIN_RE = re.compile(r"^-\s*\{\s*name:\s*\S+,\s*newTag:\s*" + TAG + r"\s*\}$")


def image_line_tag(content, filename, target):
    """The tag a deploy-pin line names, or None. The three shapes the deploy-pin sweep writes:
    the Component's `- { name: <image>, newTag: <tag> }` (only in the target's pin file — another
    app's newTag is not this image, nor is the agent-base line beside it),
    `AGENT_COORDINATOR_IMAGE=<image>:<tag>` (images.env) and `[- ]image: <image>:<tag>`."""
    if filename == target["file"]:
        m = flow_pin_re(target["image"]).match(content)
        if m:
            return m.group(1)
    img = re.escape(target["image"])
    m = re.match(r"^(?:(?:-\s*)?image:\s*|AGENT_COORDINATOR_IMAGE=)" + img + ":" + TAG + r"$", content)
    return m.group(1) if m else None


def classify_image_commit(files, target):
    """The image pin-only predicate over a commit's `files`. Returns ("pin_only", old, new) or
    raises Outcome(not_pin_only) / RunError.

    Pin-only = the commit touched the target's pin file, and in EVERY file every changed line that
    is not a `#` comment names the target image's tag in one of image_line_tag's shapes; across the
    whole commit exactly one tag removed and one added, and they differ (a deploy-pin moves one tag
    everywhere at once — #3040 touched four files). An absent patch fails closed."""
    if not isinstance(files, list) or not files:
        raise RunError("commit has no files[] — cannot classify")
    names = sorted({f.get("filename", "") for f in files if isinstance(f, dict)})
    if target["file"] not in names:
        raise Outcome("not_pin_only", f"commit touches {names}, not the pin file {target['file']}")
    removed, added, offending = set(), set(), []
    for f in files:
        if not isinstance(f, dict):
            continue
        patch = f.get("patch")
        if not patch or not isinstance(patch, str):
            raise RunError(f"commit's patch for {f.get('filename')} is empty/unreadable")
        for line in patch.splitlines():
            if not line or line[0] not in "+-":
                continue
            content = line[1:].strip()
            if content.startswith("#"):
                continue
            tag = image_line_tag(content, f.get("filename"), target)
            if tag is None:
                offending.append(f"{f.get('filename')}: {line}")
                continue
            (removed if line[0] == "-" else added).add(tag)
    if offending:
        raise Outcome("not_pin_only", "changed lines outside the image-pin grammar: " + " | ".join(offending[:5]))
    if len(removed) != 1 or len(added) != 1:
        raise Outcome("not_pin_only", f"expected one tag moved, got -{sorted(removed)} +{sorted(added)}")
    old, new = removed.pop(), added.pop()
    if old == new:
        raise Outcome("not_pin_only", f"tag unchanged ({new}) — nothing to revert")
    return "pin_only", old, new


def pin_moves(files, target):
    """Read a commit's pin lines leniently (a missing patch is skipped — classify_image_commit is the
    fail-closed reader): (removed target tags, added target tags, whether ANOTHER image's pin line
    in the target's pin file changed)."""
    removed, added, other = set(), set(), False
    for f in files if isinstance(files, list) else []:
        if not isinstance(f, dict) or not isinstance(f.get("patch"), str):
            continue
        for line in f["patch"].splitlines():
            if not line or line[0] not in "+-" or line[1:].strip().startswith("#"):
                continue
            content = line[1:].strip()
            tag = image_line_tag(content, f.get("filename"), target)
            if tag is not None:
                (removed if line[0] == "-" else added).add(tag)
            elif f.get("filename") == target["file"] and ANY_FLOW_PIN_RE.match(content):
                other = True
    return removed, added, other


def other_image_pin(files, target):
    """True when the commit moved ANOTHER image's pin through the shared pin file (an agent-base
    deploy-pin: a `- { name: <other>, newTag: … }` line changed in the target's file) and names no
    tag of the target image anywhere — not this target's candidate at all. A mixed commit, or any
    other edit of the pin file, stays a candidate and classifies as not_pin_only (a human reads it)."""
    removed, added, other = pin_moves(files, target)
    return other and not (removed or added)


def tag_source(tag):
    m = SOURCE_RE.match(tag)
    return m.group(1) if m else tag


def same_source_rebuild(files, target):
    """True when the commit moved the target's tag from one build to another of the SAME `-g<hex>`
    source (a weekly rebuild): the code did not change, so it cannot be the cause (#4744/#4558)."""
    removed, added, _ = pin_moves(files, target)
    if len(removed) != 1 or len(added) != 1:
        return False
    old, new = next(iter(removed)), next(iter(added))
    return old != new and tag_source(old) == tag_source(new)


def counted_failure_starts(workflows, now, range_min=COUNTED_RANGE_MIN):
    """The startedAt of every Failed/Error workflow the alert counted: finished inside the rule's
    range ending `now` (ISO-8601 Z strings, compared as strings like mergedAt/cutoff)."""
    since = (now - timedelta(minutes=range_min)).strftime("%Y-%m-%dT%H:%M:%SZ")
    starts = []
    for w in workflows if isinstance(workflows, list) else []:
        st = (w.get("status") or {}) if isinstance(w, dict) else {}
        if st.get("phase") in ("Failed", "Error") and (st.get("finishedAt") or "") > since and st.get("startedAt"):
            starts.append(st["startedAt"])
    return starts


def pick_image_candidate(prs, target, cutoff, commit_files, failure_starts):
    """The image-target pick_candidate: walk the merged PRs touching the pin file newest-first and
    return (pr, files) for the first that could have caused the counted failures — at least one of
    `failure_starts()` (the counted Failed/Error workflows' startedAt) is AFTER its merge, it is not
    another image's pin (other_image_pin) and not a same-source rebuild (same_source_rebuild).
    `commit_files(sha)` reads the squash commit's files[]; both readers are called only once a PR in
    the window touches the pin file. (None, None) = no candidate."""
    rest = list(prs)
    while True:
        pr = pick_candidate(rest, target["file"], cutoff)
        if pr is None:
            return None, None
        rest = [p for p in rest if p is not pr]
        if not any(s > pr["mergedAt"] for s in failure_starts()):
            continue  # every counted failure started before this merge — it ran the previous image
        files = commit_files(pr["mergeCommit"]["oid"])
        if not other_image_pin(files, target) and not same_source_rebuild(files, target):
            return pr, files


def revert_branch(sha, kind="chart"):
    return BRANCH_PREFIXES[kind] + sha[:8]


def pin_in_file(text):
    """The `targetRevision:` value of a chart Application file (one pin per file by design)."""
    pins = [m.group(1) for m in (PIN_LINE_RE.match(line.strip()) for line in text.splitlines()) if m]
    if len(pins) != 1:
        raise RunError(f"expected exactly one targetRevision in the file, found {len(pins)}")
    return pins[0]


def image_tag_in_file(text, image):
    """The Component's newTag for `image` (exactly one flow-style pin line per image by design)."""
    rx = flow_pin_re(image)
    tags = [m.group(1) for m in (rx.match(line.strip()) for line in text.splitlines()) if m]
    if len(tags) != 1:
        raise RunError(f"expected exactly one `{{ name: {image}, newTag: … }}` line in the file, found {len(tags)}")
    return tags[0]


def image_pr_title(name, new, old, alertname):
    return f"revert: {name} image {new} → {old} ({alertname})"


def image_pr_body(name, new, old, alertname, starts_at, pr_number, pr_title_text, window_min, drill):
    """The image revert PR body. The LAST line is the one machine line pin-only-lint check (k) reads."""
    how = ("DRILL — the alert was synthetic and named this PR" if drill
           else f"the merge was within {window_min}m of the alert")
    return (
        f"Deterministic coordinator-image rollback (homelab#1988, the base-image post-merge half): "
        f"**{alertname}** fired (startsAt {starts_at}) and {how}. The squash commit of #{pr_number} "
        f"changed only `{name}` image pins, so reverting it restores the PREVIOUS tag {new} → {old} "
        f"and ArgoCD re-syncs every coordinator/reviewer/reflex pod onto it. A correlation, by "
        f"design — the revert is the cheap probe: if the loop stays red on {old}, the image was not "
        f"the cause and the failure stays with the responder/operator (re-pin {new} by editing the "
        f"memory line out of this body). A deploy-pin of a tag built from the same source commit "
        f"(`-g<sha>`) is refused by pin-only-lint check (k) for 30 days — a fixed agent-coordinator "
        f"commit builds a new source and passes. Mechanical lane: `automerge` + `dependencies` → the "
        f"reflex approves, CI is the gate. Actor: the `chart-revert` receiver (argocd/resources/"
        f"chart-revert/), whose own image tag the deploy-pin never moves — it runs the tag it ran "
        f"before the bump (docs/designs/fu-1990-workflow-pin-revert.md Part 7).\n\n"
        f"**Reverted PR:** #{pr_number} — {pr_title_text}\n"
        f"**Alert:** {alertname} startsAt {starts_at}\n\n"
        f"reverted-coordinator: {new}"
    )


def pr_title(chart, new, old, alertname):
    return f"revert: {chart} chart {new} → {old} ({alertname})"


def pr_body(chart, new, old, alertname, starts_at, pr_number, pr_title_text, window_min, drill):
    """The revert PR body. The LAST line is the one machine line pin-only-lint reads."""
    how = ("DRILL — the alert was synthetic and named this PR" if drill
           else f"the merge was within {window_min}m of the alert")
    return (
        f"Deterministic chart-pin rollback (ADR-141 as amended, operator ruling 2026-10-05): "
        f"**{alertname}** fired (startsAt {starts_at}) and {how}. The squash commit of #{pr_number} "
        f"changed only `targetRevision:` (+ comments) in `{TARGETS[alertname]['file']}`, so reverting "
        f"it restores chart `{chart}` {new} → {old} and ArgoCD re-syncs the previous release. "
        f"A Renovate PR that re-proposes the reverted version is refused by pin-only-lint "
        f"(the `reverted-charts:` memory) until Renovate proposes a newer one. Mechanical lane: "
        f"`automerge` + `dependencies` → the reflex approves, CI is the gate. Actor: the "
        f"`chart-revert` receiver (argocd/resources/chart-revert/, outside Argo Workflows' cone — "
        f"docs/designs/fu-1990-workflow-pin-revert.md Part 4).\n\n"
        f"**Reverted PR:** #{pr_number} — {pr_title_text}\n"
        f"**Alert:** {alertname} startsAt {starts_at}\n\n"
        f"reverted-charts: {chart}@{new}"
    )


def render_metrics(counters, webhooks, last_run):
    lines = [
        "# HELP chart_revert_alerts_total Decisions of the chart-pin revert receiver, by outcome.",
        "# TYPE chart_revert_alerts_total counter",
    ]
    for o in OUTCOMES:
        lines.append(f'chart_revert_alerts_total{{outcome="{o}"}} {counters.get(o, 0)}')
    lines += [
        "# HELP chart_revert_webhooks_total Alertmanager POSTs to /alert, by what became of them.",
        "# TYPE chart_revert_webhooks_total counter",
    ]
    for r in WEBHOOK_RESULTS:
        lines.append(f'chart_revert_webhooks_total{{result="{r}"}} {webhooks.get(r, 0)}')
    lines += [
        "# HELP chart_revert_last_run_timestamp_seconds Unix time of the last completed decision (0 = none yet).",
        "# TYPE chart_revert_last_run_timestamp_seconds gauge",
        f"chart_revert_last_run_timestamp_seconds {last_run}",
    ]
    return "\n".join(lines) + "\n"


# ── the runner (gh + git); replaced by a fake in the tests ───────────────────────────────────


class Runner:
    def run(self, cmd, cwd=None, env=None, timeout=600):
        full_env = dict(os.environ)
        full_env.update(env or {})
        p = subprocess.run(cmd, cwd=cwd, env=full_env, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr

    def read_token(self):
        try:
            with open(GH_TOKEN_FILE, encoding="utf-8") as fh:
                tok = fh.read().strip()
        except OSError:
            tok = os.environ.get("GH_TOKEN", "").strip()
        if not tok:
            raise RunError(f"no GitHub token ({GH_TOKEN_FILE} unreadable, GH_TOKEN unset) — refusing an anonymous run")
        return tok

    def read_file(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def fresh_dir(self, path):
        """Remove a previous clone; the parent must exist (git clone creates the leaf)."""
        shutil.rmtree(path, ignore_errors=True)
        os.makedirs(os.path.dirname(path), exist_ok=True)


def gh_json(runner, args):
    rc, out, err = runner.run(["gh", *args])
    if rc != 0:
        raise RunError(f"gh {' '.join(args[:3])} failed rc={rc}: {err.strip()[:300]}")
    try:
        return json.loads(out)
    except ValueError as exc:
        raise RunError(f"gh {' '.join(args[:3])} returned non-JSON: {exc}")


def argo_workflows(runner, namespace, server=ARGO_SERVER):
    """The namespace's workflows from the Argo server's list API (gh_json's shape: curl through the
    runner, fail closed). A good answer always carries `metadata` (`items` is null when empty) — its
    absence is a read failure, never 'no failures'."""
    if not isinstance(namespace, str) or not NAMESPACE_RE.fullmatch(namespace):
        raise RunError(f"alert carries no usable exported_namespace (got {namespace!r}) — cannot read its workflows")
    url = (f"{server}/api/v1/workflows/{namespace}?fields=metadata.resourceVersion,items.metadata.name,"
           "items.status.phase,items.status.startedAt,items.status.finishedAt")
    rc, out, err = runner.run(["curl", "-sSf", "--max-time", "30", url])
    if rc != 0:
        raise RunError(f"argo workflow list {namespace} failed rc={rc}: {err.strip()[:300]}")
    try:
        body = json.loads(out)
    except ValueError as exc:
        raise RunError(f"argo workflow list {namespace} returned non-JSON: {exc}")
    if not isinstance(body, dict) or not isinstance(body.get("metadata"), dict):
        raise RunError(f"argo workflow list {namespace} has no metadata — not a list response")
    return body.get("items") or []


def auth_header(token):
    b64 = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return f"Authorization: Basic {b64}"


def handle_alert(alert, runner, now=None, slug=REPO_SLUG, window_min=REVERT_WINDOW_MIN, workdir=WORKDIR,
                 argo_server=ARGO_SERVER):
    """One decision for one firing alert. Returns (outcome, reason)."""
    now = now or datetime.now(timezone.utc)
    labels = alert.get("labels") or {}
    alertname = labels.get("alertname", "")
    starts_at = alert.get("startsAt", "?")
    target = TARGETS.get(alertname)
    if not target:
        return "no_candidate", f"no target for alertname {alertname!r}"
    cand_files = None
    try:
        drill_pr = drill_target(alert)
        token = runner.read_token()
        fields = "number,title,headRefName,mergedAt,mergeCommit,files,state"
        if drill_pr:
            pr = gh_json(runner, ["pr", "view", str(drill_pr), "--repo", slug, "--json", fields])
            if pr.get("state") != "MERGED":
                raise RunError(f"drill_pr #{drill_pr} is {pr.get('state')}, not MERGED")
            files = [f.get("path") for f in pr.get("files") or []]
            if target["file"] not in files:
                raise Outcome("no_candidate", f"drill_pr #{drill_pr} does not touch {target['file']}")
            cand = pr
        else:
            cutoff = (now - timedelta(minutes=window_min)).strftime("%Y-%m-%dT%H:%M:%SZ")
            prs = gh_json(runner, ["pr", "list", "--repo", slug, "--state", "merged", "--limit", "30", "--json", fields])
            if target.get("kind") == "image":
                starts = []

                def failure_starts():  # one Argo read per alert, only once a pin is in the window
                    if not starts:
                        wfs = argo_workflows(runner, labels.get("exported_namespace"), argo_server)
                        starts.append(counted_failure_starts(wfs, now))
                    return starts[0]

                cand, cand_files = pick_image_candidate(
                    prs, target, cutoff, lambda oid: gh_json(runner, ["api", f"repos/{slug}/commits/{oid}"]).get("files"),
                    failure_starts)
            else:
                cand = pick_candidate(prs, target["file"], cutoff)
            if cand is None:
                raise Outcome("no_candidate", f"no merged PR since {cutoff} touched {target['file']}"
                              + (" with a counted failure started after it, from a new source" if target.get("kind") == "image" else "")
                              + " — not a rollback case")
        sha = cand["mergeCommit"]["oid"]
        number, title = cand["number"], cand.get("title", "")
        kind = target.get("kind", "chart")
        branch = revert_branch(sha, kind)
        url = f"https://github.com/{slug}.git"
        hdr = auth_header(token)
        # Ledger: the deterministic branch name. rc 0 = exists, rc 2 = absent, anything else = unreadable.
        rc, _, err = runner.run(["git", "-c", f"http.extraHeader={hdr}", "ls-remote", "--exit-code", "--heads", url, branch])
        if rc == 0:
            raise Outcome("already", f"branch {branch} exists — #{number} @ {sha[:8]} already handled")
        if rc != 2:
            raise RunError(f"git ls-remote failed rc={rc}: {err.strip()[:200]}")
        if kind == "image":
            if cand_files is None:
                cand_files = gh_json(runner, ["api", f"repos/{slug}/commits/{sha}"]).get("files")
            _, old, new = classify_image_commit(cand_files, target)
        else:
            commit = gh_json(runner, ["api", f"repos/{slug}/commits/{sha}"])
            _, old, new = classify_commit(commit.get("files"), target["file"])
        repo = os.path.join(workdir, "repo")
        runner.fresh_dir(repo)
        # Preemptive auth (homelab#1136: token-in-URL clones are anonymous-first and get throttled);
        # full history with blobs on demand — a drill PR can be days old, a fixed depth would miss it.
        rc, _, err = runner.run(["git", "clone", "-c", f"http.extraHeader={hdr}", "--filter=blob:none", url, repo])
        if rc != 0:
            raise RunError(f"git clone failed rc={rc}: {err.strip()[:200]}")
        for args in (["config", "http.extraHeader", hdr],
                     ["config", "user.name", "chart-revert (ADR-141)"],
                     ["config", "user.email", "noreply@teststuff.net"]):
            rc, _, err = runner.run(["git", *args], cwd=repo)
            if rc != 0:
                raise RunError(f"git {args[0]} failed: {err.strip()[:200]}")
        # Stale-alert guard: master must still pin the version the candidate introduced.
        text = runner.read_file(os.path.join(repo, target["file"]))
        current = image_tag_in_file(text, target["image"]) if kind == "image" else pin_in_file(text)
        if current != new:
            raise Outcome("already", f"master pins {target['chart']} at {current}, not {new} — already reverted or bumped again")
        rc, _, err = runner.run(["git", "checkout", "-b", branch], cwd=repo)
        if rc != 0:
            raise RunError(f"git checkout -b failed: {err.strip()[:200]}")
        rc, _, err = runner.run(["git", "revert", "--no-edit", sha], cwd=repo)
        if rc != 0:
            runner.run(["git", "revert", "--abort"], cwd=repo)
            raise Outcome("conflict", f"git revert {sha[:8]} conflicted — human/coordinator lane, nothing pushed")
        rc, _, err = runner.run(["git", "push", "origin", branch], cwd=repo)
        if rc != 0:
            raise RunError(f"git push failed: {err.strip()[:200]}")
        body_fn, title_fn = (image_pr_body, image_pr_title) if kind == "image" else (pr_body, pr_title)
        body = body_fn(target["chart"], new, old, alertname, starts_at, number, title, window_min, bool(drill_pr))
        rc, out, err = runner.run(["gh", "pr", "create", "--repo", slug, "--base", "master", "--head", branch,
                                   "--title", title_fn(target["chart"], new, old, alertname), "--body", body], cwd=repo)
        m = PR_URL_RE.search(out or "")
        if rc != 0 or not m:
            raise RunError(f"gh pr create failed rc={rc}: {(err or out).strip()[:200]}")
        new_pr = m.group(1)
        # Labels BEFORE arming — the automerge stamp (MP-T15) selects on this label pair.
        rc, _, err = runner.run(["gh", "pr", "edit", new_pr, "--repo", slug, "--add-label", "automerge", "--add-label", "dependencies"])
        if rc != 0:
            raise RunError(f"revert PR #{new_pr} opened but NOT labelled (rc={rc}: {err.strip()[:200]}) — a human must label it")
        rc, _, err = runner.run(["gh", "pr", "merge", "--auto", "--squash", new_pr, "--repo", slug])
        if rc != 0:
            raise RunError(f"revert PR #{new_pr} labelled but NOT armed (rc={rc}: {err.strip()[:200]})")
        return "reverted", f"#{new_pr} reverts #{number} ({target['chart']} {new} → {old}) on {branch}, labelled + armed"
    except Outcome as o:
        return o.outcome, o.reason
    except RunError as e:
        return "error", str(e)
    except Exception as e:  # noqa: BLE001 — fail closed on anything unexpected, keep serving
        return "error", f"{type(e).__name__}: {e}"


# ── the server ───────────────────────────────────────────────────────────────────────────────


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.counters = {o: 0 for o in OUTCOMES}
        self.webhooks = {r: 0 for r in WEBHOOK_RESULTS}
        self.last_run = 0
        self.q = queue.Queue()

    def bump(self, table, key):
        with self.lock:
            table[key] = table.get(key, 0) + 1

    def metrics(self):
        with self.lock:
            return render_metrics(self.counters, self.webhooks, self.last_run)


STATE = State()


def worker(runner):
    while True:
        alert = STATE.q.get()
        labels = alert.get("labels") or {}
        t0 = time.time()
        outcome, reason = handle_alert(alert, runner)
        STATE.bump(STATE.counters, outcome)
        with STATE.lock:
            STATE.last_run = int(time.time())
        log(event="decision", alertname=labels.get("alertname"), outcome=outcome, reason=reason,
            drill=str(labels.get("drill", "")).lower() == "true", startsAt=alert.get("startsAt"),
            seconds=round(time.time() - t0, 1))
        STATE.q.task_done()


class Handler(BaseHTTPRequestHandler):
    server_version = "chart-revert/1"

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # one JSON line per request instead of the stdlib's access log
        log(event="http", method=self.command, path=self.path, msg=fmt % args)

    def do_GET(self):
        if self.path == "/metrics":
            return self._send(200, STATE.metrics(), "text/plain; version=0.0.4")
        if self.path == "/healthz":
            return self._send(200, '{"ok":true}')
        self._send(404, '{"error":"not found"}')

    def do_POST(self):
        if self.path != "/alert":
            return self._send(404, '{"error":"not found"}')
        try:
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(n) or b"{}")
            alerts = select_alerts(payload)
        except (ValueError, UnicodeDecodeError) as exc:
            STATE.bump(STATE.webhooks, "bad_request")
            log(event="webhook", result="bad_request", reason=str(exc)[:200])
            return self._send(400, json.dumps({"error": f"bad payload: {exc}"[:300]}))
        if not alerts:
            STATE.bump(STATE.webhooks, "ignored")
            log(event="webhook", result="ignored", alerts=len(payload.get("alerts", [])),
                names=sorted({(a.get("labels") or {}).get("alertname", "?") for a in payload["alerts"] if isinstance(a, dict)}))
            return self._send(200, '{"queued":0}')
        for a in alerts:
            STATE.q.put(a)
        STATE.bump(STATE.webhooks, "queued")
        log(event="webhook", result="queued", queued=len(alerts))
        self._send(200, json.dumps({"queued": len(alerts)}))


def main():
    for sub in ("home", "tmp"):
        os.makedirs(os.path.join(WORKDIR, sub), exist_ok=True)
    os.environ.setdefault("HOME", os.path.join(WORKDIR, "home"))
    os.environ["TMPDIR"] = os.path.join(WORKDIR, "tmp")
    os.environ.setdefault("GH_NO_UPDATE_NOTIFIER", "1")
    os.environ.setdefault("GH_PROMPT_DISABLED", "1")
    threading.Thread(target=worker, args=(Runner(),), daemon=True, name="revert-worker").start()
    log(event="start", port=PORT, repo=REPO_SLUG, window_min=REVERT_WINDOW_MIN, argo_server=ARGO_SERVER,
        targets=sorted(TARGETS))
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
