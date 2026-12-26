#!/usr/bin/env python3
"""Record the pushgateway world `push-scan` of the scan island (specs/worlds/README.md §Recorded pushgateway worlds).

    devbox run -- python3 islands/scan/scripts/record_push_world.py push-scan

Run from the repository root in the root devbox; standard library only. The one world accepted is
`push-scan`; any other argument exits 2 before any request. It makes ONE request,
`GET http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics`, through an opener that uses no
proxy, with a 30-second timeout and no header of its own; it issues no PUT, POST or DELETE.

The answer is the Prometheus text exposition of every stack's groups, some of them private repositories'.
`metrics.txt` keeps, in the answer's order and byte for byte, only
  - each sample line whose `job` is one of JOBS, which names the platform stack (`namespace` is
    `platform-agents`, or `project` is `homelab`) and carries no `repo` label other than `homelab`
    (a line that names neither a namespace nor a project names no stack and is dropped), and
  - each `# HELP` / `# TYPE` line of a metric name with at least one kept sample.
Exit 3, nothing written, when no sample line is kept. Optional: `--gateway <url>` and `--out <dir>` (the
directory that receives the world's directory) so that the suite can run it.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ISLAND = Path(__file__).resolve().parent.parent
WORLDS = ISLAND / "specs" / "worlds"
WORLD = "push-scan"
GATEWAY = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091"
TIMEOUT = 30
JOBS = ["agent_scan_phase", "agent_board", "agent_dispatch_phase"]
STACK = {"namespace": "platform-agents", "project": "homelab"}
REPO = "homelab"

_SAMPLE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(.*)\})? (.*)$")
_LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')
_COMMENT = re.compile(r"^# (HELP|TYPE) ([a-zA-Z_:][a-zA-Z0-9_:]*)(?: |$)")
_UNESCAPE = {"\\\\": "\\", '\\"': '"', "\\n": "\n"}


def parse_sample(line: str) -> tuple[str, dict[str, str], str] | None:
    """(name, labels, rest) of a sample line, or None for a comment, a blank or a line that is no sample."""
    m = _SAMPLE.match(line)
    if not m:
        return None
    labels = {k: re.sub(r"\\[\\\"n]", lambda e: _UNESCAPE[e.group(0)], v) for k, v in _LABEL.findall(m.group(2) or "")}
    return m.group(1), labels, m.group(3)


def keep_sample(line: str) -> bool:
    """The rule of acceptance 2 for one sample line."""
    s = parse_sample(line)
    if s is None:
        return False
    _, labels, _ = s
    if labels.get("job") not in JOBS:
        return False
    if labels.get("namespace") != STACK["namespace"] and labels.get("project") != STACK["project"]:
        return False
    return labels.get("repo", REPO) == REPO


def keep(lines: list[str]) -> list[str]:
    names = {s[0] for s in map(parse_sample, lines) if s is not None}
    kept_names = {s[0] for ln in lines if keep_sample(ln) and (s := parse_sample(ln)) is not None}
    out = []
    for ln in lines:
        if ln.startswith("#"):
            c = _COMMENT.match(ln)
            if c and c.group(2) in kept_names and c.group(2) in names:
                out.append(ln)
        elif keep_sample(ln):
            out.append(ln)
    return out


def commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=ISLAND).stdout.strip()


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="record_push_world.py", description=__doc__.splitlines()[0])
    ap.add_argument("world", choices=[WORLD])
    ap.add_argument("--gateway", default=GATEWAY)
    ap.add_argument("--out", type=Path, default=WORLDS)
    args = ap.parse_args(argv)  # a bad argument exits 2 here, before any request
    gateway = args.gateway.rstrip("/")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(gateway + "/metrics", method="GET"), timeout=TIMEOUT) as resp:
            text = resp.read().decode("utf-8")
    except (urllib.error.URLError, OSError) as e:
        print(f"record_push_world.py: GET {gateway}/metrics failed: {e}", file=sys.stderr)
        return 1
    lines = text.splitlines()
    kept = keep(lines)
    if not any(keep_sample(ln) for ln in kept):
        print("record_push_world.py: no sample line is kept; nothing written", file=sys.stderr)
        return 3
    recorded_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = args.out / WORLD
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.txt").write_bytes(("\n".join(kept) + "\n").encode("utf-8"))
    j = json.dumps
    prov = [
        "# Written by scripts/record_push_world.py — re-record, never hand-edit. Every value is JSON (valid YAML).",
        f"world: {j(WORLD)}",
        f"gateway: {j(gateway)}",
        f"recorded_at: {j(recorded_at)}",
        'recorder: "islands/scan/scripts/record_push_world.py"',
        f"recorder_commit: {j(commit())}",
        f"lines_read: {j(len(lines))}",
        f"lines_kept: {j(len(kept))}",
        f"kept: {j({'job': JOBS, 'stack': STACK, 'repo': REPO})}",
        "reads:",
        '  - method: "GET"',
        '    path: "/metrics"',
        '    file: "metrics.txt"',
        "writes:",
        '  - op: "push"',
        '    methods: ["POST", "PUT"]',
        '    path: "/metrics/job/{job}"',
        f"    jobs: {j(JOBS)}",
        '    statuses: ["200"]',
        "",
    ]
    (out / "provenance.yaml").write_text("\n".join(prov), "utf-8")
    print(f"recorded {len(kept)} of {len(lines)} line(s) into {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
