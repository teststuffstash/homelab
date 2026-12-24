"""RETRO-ACCEPT-QUEUE (specs/findings.md), RETRO-RECONCILE-RUN (specs/reconcile.md), RETRO-COLLECT-RUN (specs/collect.md) and
RETRO-BUNDLE-FROZEN (specs/pipeline.md): the command line of the pipeline's actions the island holds.

    python3 -m retro_island.pipeline collect [--repo R …] [--store DIR] [--now T]
    python3 -m retro_island.pipeline prepare [--series S] [--store DIR] [--now T] [--output FILE] [--min-tasks N] [--no-ledger]
    python3 -m retro_island.pipeline reconcile [--series S] [--store DIR] [--now T]
    python3 -m retro_island.pipeline accept --decisions <file> [--series S] [--store DIR] [--batch URL] [--apply] [--now T]
    python3 -m retro_island.pipeline publish --bundle FILE --report MODEL=PATH [--report MODEL=PATH …] --pr URL [--series S] [--store DIR] [--now T]

`main(argv, get, send)` returns the exit code: `get` and `send` are the two callables `GitHubPort` is given
(`gh_transport.get` / `gh_transport.send` unless the caller gives its own). `collect` also takes `claims` (the claim
read), `mirror` (the path of the stacks mirror) and `wait` (the way to wait), each the live one unless given. The
machine-block parser is `parse_block` of `agents/issue_body.py`, and the mirror `agents/stacks.json`, both in the
checkout above `islands/retro/`. `prepare` reads the names of the committed reports and the commit from that checkout.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from retro_island import gh_transport
from retro_island.accept_entry import accept
from retro_island.activity_collect import CollectError
from retro_island.activity_score import score
from retro_island.collect_run import collect_run, live_claims
from retro_island.github_port import GitHubPort, Unread, Unsent
from retro_island.prepare import QuietWindow, prepare
from retro_island.publish import publish
from retro_island.reconcile_run import reconcile_run
from retro_island.store import BucketStore, DirStore, StoreError

REPO = Path(__file__).resolve().parents[4]
FAILED = "retro pipeline failed: "


def load_parser():
    """(parse_block, IssueBodyError) of the checkout's `agents/issue_body.py`."""
    path = REPO / "agents" / "issue_body.py"
    spec = importlib.util.spec_from_file_location("retro_issue_body", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.parse_block, mod.IssueBodyError


def _series(text: str) -> str:
    if re.fullmatch("[a-z0-9-]+", text) is None:
        raise argparse.ArgumentTypeError("invalid series")
    return text


def _min_tasks(text: str) -> int:
    if re.fullmatch("[0-9]+", text) is None:
        raise argparse.ArgumentTypeError("--min-tasks must be a whole number of 0 or more")
    return int(text)


def _args(argv):
    ap = argparse.ArgumentParser(prog="python3 -m retro_island.pipeline")
    ap.add_argument("action", choices=["accept", "collect", "prepare", "publish", "reconcile"])
    ap.add_argument("--series", type=_series)
    ap.add_argument("--repo", action="append", default=[])
    ap.add_argument("--store")
    ap.add_argument("--now", default=None)
    ap.add_argument("--decisions")
    ap.add_argument("--batch")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--bundle")
    ap.add_argument("--report", action="append", default=[])
    ap.add_argument("--pr")
    ap.add_argument("--output")
    ap.add_argument("--min-tasks", type=_min_tasks)
    ap.add_argument("--no-ledger", action="store_true")
    a = ap.parse_args(argv)
    if a.action != "prepare":
        given = [name for name, is_given in (("--output", a.output is not None), ("--min-tasks", a.min_tasks is not None), ("--no-ledger", a.no_ledger)) if is_given]
        if given:
            ap.error(f"{a.action} takes no {', '.join(given)}")
    if a.action == "collect":
        given = [f"--{name}" for name in ("series", "decisions", "batch", "apply", "bundle", "report", "pr") if getattr(a, name) not in (None, False, [])]
        if given:
            ap.error(f"collect takes no {', '.join(given)}")
    elif a.repo:
        ap.error(f"{a.action} takes no --repo")
    if a.action == "prepare":
        given = [f"--{name}" for name in ("decisions", "batch", "apply", "bundle", "report", "pr") if getattr(a, name) not in (None, False, [])]
        if given:
            ap.error(f"prepare takes no {', '.join(given)}")
        a.output = "/work/bundle.json" if a.output is None else a.output
        a.min_tasks = 8 if a.min_tasks is None else a.min_tasks
    a.series = a.series or "platform"
    if a.action == "publish":
        if not a.bundle or not a.report or not a.pr:
            ap.error("publish requires --bundle, at least one --report and --pr")
        for entry in a.report:
            model, eq, path = entry.partition("=")
            if not (model and eq and path):
                ap.error(f"--report must be MODEL=PATH: {entry}")
    if a.action == "accept" and not a.decisions:
        ap.error("accept requires --decisions; --apply explicitly authorizes filing/queueing")
    return a


def _collect(a, now, get, claims, mirror, wait) -> int:
    try:
        store = DirStore(a.store) if a.store else BucketStore(os.environ.get("AGENT_TS_BUCKET", "agent-transcripts"))
        line = collect_run(a.repo, store, get or gh_transport.get, claims or live_claims, mirror or REPO / "agents" / "stacks.json", wait or time.sleep, now)
    except (OSError, ValueError, StoreError, CollectError, KeyError, TypeError, AttributeError) as e:
        print(FAILED + str(e), file=sys.stderr)
        return 1
    print(line)
    return 0


def _reconcile(a, now, get) -> int:
    try:
        store = DirStore(a.store) if a.store else BucketStore(os.environ.get("AGENT_TS_BUCKET", "agent-transcripts"))
        line = reconcile_run(a.series, store, get or gh_transport.get, now, sys.stderr)
    except (OSError, ValueError, StoreError, KeyError, TypeError) as e:
        print(FAILED + str(e), file=sys.stderr)
        return 1
    print(line)
    return 0


def _prepare(a, now) -> int:
    try:
        store = DirStore(a.store) if a.store else BucketStore(os.environ.get("AGENT_TS_BUCKET", "agent-transcripts"))
        reports = [p.name for p in (REPO / "docs" / "agents" / "retros").glob("*.md")]
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
        bundle = prepare(a.series, now, store, sample=score, ledger=store.ledger, reports=reports, revision=revision, no_ledger=a.no_ledger, min_tasks=a.min_tasks)
        Path(a.output).write_text(json.dumps(bundle, separators=(",", ":")) + "\n", encoding="utf-8")
    except QuietWindow as e:
        print(str(e), file=sys.stderr)
        return 3
    except (OSError, ValueError, StoreError, subprocess.SubprocessError, KeyError, TypeError, AttributeError) as e:
        print(FAILED + " ".join(str(e).split()), file=sys.stderr)  # one line: a store's text holds the run's stderr
        return 1
    held_id = bundle.get("bundle_id") if isinstance(bundle, dict) else None
    print(f"frozen activity bundle {'none' if held_id is None else held_id}")
    return 0


def _publish(a, now) -> int:
    try:
        bundle = json.loads(Path(a.bundle).read_text(encoding="utf-8"))
        if not isinstance(bundle, dict):
            raise ValueError("the bundle file does not hold one JSON object")
        window = bundle.get("window")
        if not isinstance(window, dict) or "since" not in window or "until" not in window:
            raise ValueError("the bundle holds no window")
        for field in ("storage_key", "prepared_at", "run_id"):
            if field not in bundle:
                raise ValueError(f"the bundle holds no {field}")
        reports = []
        for entry in a.report:
            model, path = entry.split("=", 1)
            reports.append((model, Path(path).read_text(encoding="utf-8")))
        store = DirStore(a.store) if a.store else BucketStore(os.environ.get("AGENT_TS_BUCKET", "agent-transcripts"))
        publish(a.series, now, store, bundle=bundle, reports=reports, pr=a.pr)
    except (OSError, ValueError, StoreError, KeyError, TypeError) as e:
        print(FAILED + str(e), file=sys.stderr)
        return 1
    print("published evidence coverage through " + window["until"])
    return 0


def main(argv=None, get=None, send=None, claims=None, mirror=None, wait=None) -> int:
    try:
        a = _args(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2
    now = a.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if a.action == "collect":
        return _collect(a, now, get, claims, mirror, wait)
    if a.action == "reconcile":
        return _reconcile(a, now, get)
    if a.action == "publish":
        return _publish(a, now)
    if a.action == "prepare":
        return _prepare(a, now)
    parse_block, block_error = load_parser()
    try:
        given = json.loads(Path(a.decisions).read_text(encoding="utf-8"))
        if not isinstance(given, dict):
            raise ValueError("the decisions file does not hold one JSON object")
        store = DirStore(a.store) if a.store else BucketStore(os.environ.get("AGENT_TS_BUCKET", "agent-transcripts"))
        gh = GitHubPort(get or gh_transport.get, send or gh_transport.send)
        answer = accept(a.series, given, store, gh, parse_block, a.batch, a.apply, now)
    except (OSError, ValueError, StoreError, Unread, Unsent, block_error) as e:
        print(FAILED + str(e), file=sys.stderr)
        return 1
    if answer["plan"] is not None:
        print(json.dumps(answer["plan"], indent=2))
    if answer["error"] is not None:
        print(FAILED + answer["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
