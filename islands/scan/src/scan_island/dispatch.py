"""The launcher's three entries: the item argv (specs/dispatch.md §SCAN-DISPATCH-ITEM), the atomic gate (§SCAN-DISPATCH-ATOMIC) and a no-op re-run's launch line (§SCAN-DISPATCH-RERUN).

    python -m scan_island.dispatch argv --stack <name> --repos "<repos>" --main-repo <repo> [--loop-ns <ns>]
        --unit "<clause|repo|item[|class[|parent]]>" [--work-branch <ref>]
        [--goal <n>] [--bucket <n>] [--harvest store|inert] [--bump-class automerge|deps-review] [--wip <n>]
    python -m scan_island.dispatch create --item "<item>" [--loop-ns <ns>] --manifest <file> [--main-repo <repo>]
    python -m scan_island.dispatch launch --repo <r> --task <key> --round <n> --work-branch <ref> --class <c>

Exit 0 prints one JSON array of strings — the argv that follows the launcher's name. Exit 2 refuses the unit
(one line on stderr, nothing on stdout, no read). `argv` reads the repo's worker pods and writes nothing — and reads none
when the caller gives `--wip`, the limit it has counted (`scan_island.scan.launch` counts once for a whole pass).
`create` reads the namespace's session pods, issues the gate's delete and create, and waits for the created pod to be Ready.
`launch` makes no read: it prints `["--launch", "<launch line>"]` or refuses (exit 2).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime

from . import signals

TOKEN = re.compile(r"[A-Za-z0-9._/=-]+")
ITEM = re.compile(r"(issue|pr)-[0-9]+")
CLAUSES = ("c4c5-redispatch", "arbitrate", "changes-requested", "merge-conflict", "unarmed-major", "infra-enrich", "ci-red",
           "merged-closeout", "goal-checkpoint", "goal-decompose", "queued-dispatch", "noop-rerun")
CLASSES = ("fix", "build", "goal", "research")
HARVESTS = ("store", "inert")
BUMP_CLASSES = ("automerge", "deps-review")
CEILING = 10
YOUNG_S = 30
READ_FAILED = "scan-island: dispatch: session-pod read failed"
PROBE_FAILED = "scan-island: dispatch: worker-pod probe failed"


def refuse(why: str) -> int:
    print(f"scan-island: dispatch: unit refused: {why}", file=sys.stderr)
    return 2


def parse_unit(unit: str) -> tuple[dict[str, str], str | None]:
    """The unit's tokens (in item order) or the reason it is refused."""
    f = unit.split("|")
    if not 3 <= len(f) <= 5:
        return {}, f"{len(f)} fields"
    clause, repo, item = f[:3]
    cls = f[3] if len(f) > 3 else ""
    parent = f[4] if len(f) > 4 else ""
    if not TOKEN.fullmatch(repo):
        return {}, f"repo {repo!r} is not one token"
    if not ITEM.fullmatch(item):
        return {}, f"item {item!r} is not issue-<n> or pr-<n>"
    if clause not in CLAUSES:
        return {}, f"clause {clause!r} is unknown"
    if cls and cls not in CLASSES:
        return {}, f"class {cls!r} is unknown"
    if parent and not re.fullmatch(r"[0-9]+", parent):
        return {}, f"parent {parent!r} is not digits"
    tokens = {"repo": repo, "item": item, "clause": clause}
    if cls:
        tokens["class"] = cls
    if parent:
        tokens["parent"] = parent
    return tokens, None


def check_flags(a: argparse.Namespace) -> str | None:
    """The reason the caller's disposition or bump class is refused, or None. Placed as given, never checked against the clause."""
    for name, value in (("goal", a.goal), ("bucket", a.bucket)):
        if value and not re.fullmatch(r"[0-9]+", value):
            return f"--{name} {value!r} is not digits"
    if a.harvest and a.harvest not in HARVESTS:
        return f"--harvest {a.harvest!r} is unknown"
    if a.bump_class and a.bump_class not in BUMP_CLASSES:
        return f"--bump-class {a.bump_class!r} is unknown"
    if (a.bucket or a.harvest) and not a.goal:
        return "--bucket or --harvest without --goal"
    if a.wip and (not re.fullmatch(r"[0-9]+", a.wip) or int(a.wip) < 1):
        return f"--wip {a.wip!r} is not a whole number of 1 or more"
    return None


def _age_s(pod: dict) -> float | None:
    ts = pod.get("metadata", {}).get("creationTimestamp")
    try:
        return (datetime.now(UTC) - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds()
    except (AttributeError, ValueError):
        return None


def live(pod: dict) -> bool:
    """SCAN-HOLD-TRANSIENT's live worker."""
    status = pod.get("status", {})
    phase = status.get("phase")
    if phase in ("Succeeded", "Failed"):
        return False
    for c in status.get("containerStatuses", []):
        if c.get("name") == "agent" and "terminated" in (c.get("state") or {}):
            return False
    if phase == "Pending":
        unschedulable = any(
            c.get("type") == "PodScheduled" and c.get("status") == "False" and c.get("reason") == "Unschedulable"
            for c in status.get("conditions", [])
        )
        age = _age_s(pod)
        if unschedulable and age is not None and age >= YOUNG_S:
            return False
    return True


def live_workers(repo: str) -> int | None:
    """The repo's live worker count, or None when the read fails or its answer is not a pod list."""
    argv = ["kubectl", "-n", repo, "get", "pods", "-l", f"app=agent-session,project={repo}",
            "--field-selector=status.phase!=Succeeded,status.phase!=Failed", "-o", "json"]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError:
        return None
    if p.returncode:
        return None
    try:
        items = json.loads(p.stdout)["items"]
        return sum(1 for pod in items if live(pod))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def ceiling() -> int:
    try:
        n = int(os.environ.get("REPO_MAX_WIP", ""))
    except ValueError:
        return CEILING
    return n if n >= 1 else CEILING


def pod_name(item: str) -> str | None:
    """`coordinator-<repo>-<item key>` from the item's repo= and item= tokens, or None when either is missing."""
    kv = dict(t.split("=", 1) for t in item.split() if "=" in t)
    if not kv.get("repo") or not kv.get("item"):
        return None
    clean = lambda v: re.sub(r"[^a-z0-9-]", "-", v)  # noqa: E731
    return f"coordinator-{clean(kv['repo'])}-{clean(kv['item'])}"


def create(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="scan_island.dispatch create")
    ap.add_argument("--item", required=True)
    ap.add_argument("--loop-ns", default="agent-coordinator")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--main-repo", default="")
    a = ap.parse_args(argv)
    ns = a.loop_ns

    pod = pod_name(a.item)
    if pod is None:
        print("scan-island: dispatch: item refused: no repo= or item= token", file=sys.stderr)
        return 2
    try:
        with open(a.manifest, encoding="utf-8") as f:
            manifest = json.load(f)
        if not isinstance(manifest, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as e:
        print(f"scan-island: dispatch: manifest refused: {e}", file=sys.stderr)
        return 2

    read = ["kubectl", "-n", ns, "get", "pods", "-l", "app=agent-coordinator", "-o", "json"]
    began = time.time()
    try:
        p = subprocess.run(read, capture_output=True, text=True, check=False)
        if p.returncode:
            raise ValueError("read failed")
        items = json.loads(p.stdout)["items"]
        if not isinstance(items, list):
            raise ValueError("items is not a list")
    except (OSError, ValueError, KeyError, TypeError):
        print(READ_FAILED, file=sys.stderr)
        return 4
    holder = next((i for i in items if isinstance(i, dict) and i.get("metadata", {}).get("name") == pod), None)
    if holder is not None:
        phase = holder.get("status", {}).get("phase")
        if phase not in ("Succeeded", "Failed"):
            print(f"PREFLIGHT REFUSED: pod {pod} is live (phase {phase})", file=sys.stderr)
            return 3
        subprocess.run(["kubectl", "-n", ns, "delete", "pod", pod, "--ignore-not-found"],
                       capture_output=True, text=True, check=False)

    manifest.setdefault("metadata", {})["name"] = pod
    c = subprocess.run(["kubectl", "-n", ns, "create", "-f", "-"], input=json.dumps(manifest),
                       capture_output=True, text=True, check=False)
    if c.returncode:
        print(f"PREFLIGHT REFUSED (atomic): {c.stderr.strip()}", file=sys.stderr)
        return 3
    try:
        w = subprocess.run(["kubectl", "-n", ns, "wait", "--for=condition=Ready", f"pod/{pod}", "--timeout=180s"],
                           capture_output=True, text=True, check=False)
        not_ready = bool(w.returncode)
    except OSError:
        not_ready = True
    if not_ready:
        print(f"scan-island: dispatch: pod not Ready: {pod}", file=sys.stderr)
    gateway = os.environ.get("AGENT_PUSHGATEWAY_URL")
    if gateway is None:
        gateway = signals.DEFAULT_GATEWAY
    if a.main_repo and gateway:
        sample = f'agent_dispatch_phase_seconds{{phase="coordinator-spinup"}} {int(time.time() - began)}'
        signals.push(gateway, f"/metrics/job/agent_dispatch_phase/project/{a.main_repo}/role/coordinator",
                     signals.block("agent_dispatch_phase_seconds", [sample]))
    print(f"created {ns}/{pod}")
    return 0


def launch(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="scan_island.dispatch launch")
    for flag in ("repo", "task", "round", "work-branch", "class"):
        ap.add_argument(f"--{flag}")
    a = ap.parse_args(argv)
    repo, task, rnd, branch, cls = a.repo, a.task, a.round, a.work_branch, a.__dict__["class"]

    def refused(why: str) -> int:
        print(f"scan-island: dispatch: launch refused: {why}", file=sys.stderr)
        return 2

    for name, value in (("repo", repo), ("task", task), ("round", rnd), ("work-branch", branch), ("class", cls)):
        if not value:
            return refused(f"--{name} is missing")
    if not TOKEN.fullmatch(repo):
        return refused(f"repo {repo!r} is not one token")
    if not TOKEN.fullmatch(branch):
        return refused(f"work branch {branch!r} is not one token")
    if not ITEM.fullmatch(task):
        return refused(f"task {task!r} is not issue-<n> or pr-<n>")
    if not re.fullmatch(r"[0-9]+", rnd):
        return refused(f"round {rnd!r} is not digits")
    if cls not in CLASSES:
        return refused(f"class {cls!r} is unknown")
    line = f"{repo} --task {task} --round {rnd} --work-branch {branch} --recipe /work/{repo}/.agents/{cls}.yaml"
    print(json.dumps(["--launch", line]))
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["create"]:
        return create(argv[1:])
    if argv[:1] == ["launch"]:
        return launch(argv[1:])
    ap = argparse.ArgumentParser(prog="scan_island.dispatch")
    ap.add_argument("mode", choices=["argv"])
    ap.add_argument("--stack", required=True)
    ap.add_argument("--repos", required=True)
    ap.add_argument("--main-repo", required=True)
    ap.add_argument("--loop-ns")
    ap.add_argument("--unit", required=True)
    ap.add_argument("--work-branch")
    ap.add_argument("--goal")
    ap.add_argument("--bucket")
    ap.add_argument("--harvest")
    ap.add_argument("--bump-class")
    ap.add_argument("--wip")
    a = ap.parse_args(argv)

    tokens, why = parse_unit(a.unit)
    if why:
        return refuse(why)
    why = check_flags(a)
    if why:
        return refuse(why)
    repo = tokens["repo"]

    if a.work_branch:
        if TOKEN.fullmatch(a.work_branch):
            tokens["work-branch"] = a.work_branch
        else:
            print(f"scan-island: dispatch: work branch refused: {a.work_branch!r}", file=sys.stderr)

    for key, value in (("goal", a.goal), ("bucket", a.bucket), ("harvest", a.harvest), ("bump-class", a.bump_class)):
        if value:
            tokens[key] = value

    if a.wip:
        wip = int(a.wip)
    else:
        count = live_workers(repo)
        if count is None:
            print(f"{PROBE_FAILED}: {repo}", file=sys.stderr)
            wip = 1
        else:
            wip = min(count + 1, ceiling())

    out = ["--stack", a.stack, "--repos", a.repos, "--main-repo", a.main_repo]
    if a.loop_ns:
        out += ["--loop-ns", a.loop_ns]
    out += ["--wip", str(wip), "--detach", "--item", " ".join(f"{k}={v}" for k, v in tokens.items())]
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
