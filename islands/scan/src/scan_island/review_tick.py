"""One run of the review reflex over a stack's repos (specs/review-reflex.md SCAN-REFLEX-RUN, goal #4140).

    python3 -m scan_island.review_tick          (no argument; the inputs are the environment)

The run does what the old tick does around the component: the stack's repos from the stacks file, the gate's two
helpers (`agents/slo-teeth.sh --filter`, `agents/reviewer-optout.sh --filter`, called, not rebuilt), the reap of finished
reviewer pods, one read of the live ones, the review reflex's decision per repo (`review_reflex.rearm`, `.pick`,
`.breakers`, `.dispatch_line`, unchanged), and the reviewer launches (`agents/reviewer-session.sh`), at most
`REVIEW_CONCURRENCY` at a time. Exit 0, or 4 when an open list was unreadable.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import gh, review_reflex
from .review_reflex import OPEN_LIST_ENTRY, UNREADABLE
from .strict import lacking
from .updater import LIST_FIELDS

ROOT = Path(__file__).resolve().parents[4]
SELECTOR = "app=agent-reviewer"
LIVE_FIELD_SELECTOR = "--field-selector=status.phase!=Succeeded,status.phase!=Failed"


def _say(text: str) -> None:
    print(f"review-tick: {text}", file=sys.stderr)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name) or default


def _stacks() -> list[dict]:
    path = Path(_env("SCAN_ISLAND_STACKS_FILE", str(ROOT / "agents" / "stacks.json")))
    try:
        stacks = json.loads(path.read_text("utf-8"))["stacks"]
        return [s for s in stacks if isinstance(s, dict)]
    except (OSError, ValueError, KeyError, TypeError):
        _say(f"the stacks file {path} is unreadable — no repos")
        return []


def repos() -> list[str]:
    """The repos of the stack named by SCAN_STACK; else AGENT_REPOS, else every stack's, without the graduated stacks'."""
    stacks, stack = _stacks(), _env("SCAN_STACK")
    if stack:
        return sorted({r for s in stacks if s.get("name") == stack for r in s.get("repos", [])})
    explicit = _env("AGENT_REPOS").split()
    chosen = explicit or sorted({r for s in stacks for r in s.get("repos", [])})
    graduated = {r for s in stacks if s.get("graduated") is True for r in s.get("repos", [])}
    return [r for r in chosen if r not in graduated]


def _helper(script: str, names: list[str]) -> list[str]:
    """The repos a gate helper keeps (stdout words); its stderr reaches ours and its exit code is not read."""
    p = subprocess.run(["bash", str(ROOT / "agents" / script), "--filter", *names], stdout=subprocess.PIPE, text=True, check=False)
    return p.stdout.split()


def _kubectl(ns: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["kubectl", "-n", ns, *args], capture_output=True, text=True, check=False)


def reap(ns: str) -> None:
    for phase in ("Succeeded", "Failed"):
        _kubectl(ns, "delete", "pod", "-l", SELECTOR, "--field-selector", f"status.phase=={phase}", "--ignore-not-found")


def live(ns: str) -> dict[str, set[int]]:
    """The pull requests under review, by project; an unreadable answer is none under review, with one warning."""
    p = _kubectl(ns, "get", "pods", "-l", SELECTOR, LIVE_FIELD_SELECTOR, "-o", "json")
    items = None
    if p.returncode == 0:
        try:
            answer = json.loads(p.stdout)
            items = answer.get("items") if isinstance(answer, dict) else None
        except ValueError:
            pass
    if not isinstance(items, list):
        _say(f"the live reviewer pods of {ns} are unreadable — treating none as under review")
        return {}
    out: dict[str, set[int]] = {}
    for item in items:
        labels = ((item or {}).get("metadata") or {}).get("labels") or {}
        try:
            out.setdefault(str(labels["project"]), set()).add(int(labels["pr"]))
        except (KeyError, ValueError, TypeError):
            continue
    return out


def decide(slug: str, reviewing: set[int]) -> list[list[str]] | None:
    """The review reflex's decision for one repo: the launcher arguments after `<repo>` of each launch, or None when
    its open list is unreadable (nothing launched)."""
    bot = _env("REVIEWER_LOGIN", "homelab-reviewer")
    worker = _env("WORKER_AUTHOR", "app/homelab-agents-1234")
    default = _env("DEFAULT_BRANCH", "master")
    listing = gh.run("pr", "list", "--repo", slug, "--state", "open", "--limit", "100", "--json", LIST_FIELDS)
    if listing.returncode:
        sys.stderr.write(listing.stderr)
        _say(f"{slug}: the open list is unreadable (gh exited {listing.returncode}) — nothing launched")
        return None
    try:
        prs = json.loads(listing.stdout)
    except ValueError:
        _say(f"{slug}: the open list is not JSON — nothing launched")
        return None
    missing = lacking(prs, [OPEN_LIST_ENTRY])
    if missing:
        _say(f"{slug}: the open list answered {missing} — nothing launched")
        return None
    review_reflex.rearm(slug, prs, worker, default)
    launches = []
    for pr, base in review_reflex.pick(slug, prs, reviewing, bot, default):
        n = pr["number"]
        print(f"pick {slug} #{n} base={base}", flush=True)
        if review_reflex.breakers(slug, n, bot, review_reflex._cap()):
            launches.append([slug.split("/", 1)[1], str(n), *review_reflex.dispatch_line(slug, n, pr["headRefName"]).split()[3:]])
    return launches


def _concurrency() -> int:
    try:
        return max(1, int(_env("REVIEW_CONCURRENCY", "2")))
    except ValueError:
        _say("REVIEW_CONCURRENCY is not a number — using 2")
        return 2


def launch(launches: list[list[str]], stack: str) -> None:
    """Start each launcher in order, at most REVIEW_CONCURRENCY running at once; return when all have exited."""
    cap, running = _concurrency(), []
    tail = ["--loop-ns", f"{stack}-agents"] if stack else []
    for args in launches:
        while len(running) >= cap:
            running = [p for p in running if p.poll() is None]
            if len(running) >= cap:
                time.sleep(0.05)
        sys.stdout.flush()
        running.append(subprocess.Popen(["bash", str(ROOT / "agents" / "reviewer-session.sh"), *args, *tail]))  # noqa: S603
    for p in running:
        p.wait()


def main() -> int:
    stack = _env("SCAN_STACK")
    org = _env("ORG", "teststuffstash")
    ns = _env("REVIEWER_NS", f"{stack}-agents" if stack else "agent-coordinator")
    names = repos()
    kept = _helper("slo-teeth.sh", names) if names else []
    kept = _helper("reviewer-optout.sh", kept) if kept else []
    if not kept:
        _say("no repo is clear to review this pass")
        return 0
    reap(ns)
    reviewing = live(ns)
    launches, erred = [], False
    for name in kept:
        got = decide(f"{org}/{name}", reviewing.get(name, set()))
        if got is None:
            erred = True
        else:
            launches += got
    launch(launches, stack)
    return UNREADABLE if erred else 0


if __name__ == "__main__":
    sys.exit(main())
