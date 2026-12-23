"""RETRO-ACCEPT-QUEUE (specs/findings.md) and RETRO-RECONCILE-RUN (specs/reconcile.md): the command line of the pipeline's actions the island holds.

    python3 -m retro_island.pipeline reconcile [--series S] [--store DIR] [--now T]
    python3 -m retro_island.pipeline accept --decisions <file> [--series S] [--store DIR] [--batch URL] [--apply] [--now T]

`main(argv, get, send)` returns the exit code: `get` and `send` are the two callables `GitHubPort` is given
(`gh_transport.get` / `gh_transport.send` unless the caller gives its own). The machine-block parser is
`parse_block` of `agents/issue_body.py` in the checkout above `islands/retro/`.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from retro_island import gh_transport
from retro_island.accept_entry import accept
from retro_island.github_port import GitHubPort, Unread, Unsent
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


def _args(argv):
    ap = argparse.ArgumentParser(prog="python3 -m retro_island.pipeline")
    ap.add_argument("action", choices=["accept", "reconcile"])
    ap.add_argument("--series", type=_series, default="platform")
    ap.add_argument("--store")
    ap.add_argument("--now", default=None)
    ap.add_argument("--decisions")
    ap.add_argument("--batch")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "accept" and not a.decisions:
        ap.error("accept requires --decisions; --apply explicitly authorizes filing/queueing")
    return a


def _reconcile(a, now, get) -> int:
    try:
        store = DirStore(a.store) if a.store else BucketStore(os.environ.get("AGENT_TS_BUCKET", "agent-transcripts"))
        line = reconcile_run(a.series, store, get or gh_transport.get, now, sys.stderr)
    except (OSError, ValueError, StoreError, KeyError, TypeError) as e:
        print(FAILED + str(e), file=sys.stderr)
        return 1
    print(line)
    return 0


def main(argv=None, get=None, send=None) -> int:
    try:
        a = _args(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2
    now = a.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if a.action == "reconcile":
        return _reconcile(a, now, get)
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
