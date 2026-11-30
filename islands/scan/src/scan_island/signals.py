"""The scan's signals to the pushgateway: the phase marker and the board (specs/signals.md).

    python -m scan_island.signals phase <dispatch|deterministic>
    python -m scan_island.signals board          # class rows on standard input: `<repo> <item> <class> <who> <base>`

Standard library only. Every push is a report, never a gate: the exit is 0 in every case. Neither entry
reads GitHub or runs kubectl. Every HTTP request has a 5 s timeout and no proxy is taken from the environment.
"""

from __future__ import annotations

import http.client
import os
import re
import sys
import time
import urllib.error
import urllib.request

DEFAULT_GATEWAY = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091"
NAMESPACE_FILE = "/var/run/secrets/kubernetes.io/serviceaccount/namespace"
TIMEOUT = 5
HELP = {
    "agent_scan_in_deterministic": "1 = running the deterministic pass; 0 = blocked streaming a dispatched session.",
    "agent_scan_phase_start_timestamp": "Unix epoch at which this coordinate scan entered its current phase.",
    "agent_item_class": "1 = the scan classified this item in this class this tick.",
    "agent_item_class_since_timestamp_seconds": "Unix epoch at which this item was classified into this class.",
}
LABELS = ("repo", "item", "class", "who", "base")
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_SAMPLE = re.compile(r"^([A-Za-z_:][A-Za-z0-9_:]*)\{(.*)\}\s+(\S+)(?:\s+-?\d+)?$")
_LABEL = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)="((?:[^"\\]|\\.)*)"')


def warn(msg: str) -> None:
    print(f"scan_island.signals: {msg}", file=sys.stderr)


def escape(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def unescape(v: str) -> str:
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) == "n" else m.group(1), v)


def surroundings() -> tuple[str | None, str | None, str]:
    """(gateway, pod, namespace); gateway/pod None → nothing is pushed."""
    gateway = os.environ.get("AGENT_PUSHGATEWAY_URL")
    if gateway is None:
        gateway = DEFAULT_GATEWAY
    pod = os.environ.get("SCAN_PHASE_POD") or os.environ.get("HOSTNAME") or None
    ns = os.environ.get("SCAN_PHASE_NS")
    if not ns:
        try:
            with open(NAMESPACE_FILE, encoding="utf-8") as f:
                ns = f.read().strip() or "unknown"
        except OSError:
            ns = "unknown"
    return (gateway or None), pod, ns


def block(name: str, samples: list[str]) -> str:
    return f"# TYPE {name} gauge\n# HELP {name} {HELP[name]}\n" + "".join(s + "\n" for s in samples)


def push(gateway: str, path: str, body: str) -> None:
    req = urllib.request.Request(gateway.rstrip("/") + path, data=body.encode("utf-8"), method="POST")
    try:
        with _OPENER.open(req, timeout=TIMEOUT):
            pass
    except urllib.error.HTTPError as e:
        warn(f"push to {path} refused: HTTP {e.code}")
    except (OSError, ValueError, http.client.HTTPException) as e:
        warn(f"push to {path} failed: {e}")


def phase(argv: list[str]) -> int:
    value = {"dispatch": "0", "deterministic": "1"}.get(argv[0] if argv else "")
    if value is None:
        warn(f"unknown phase {argv[0] if argv else ''!r}: nothing pushed")
        return 0
    gateway, pod, ns = surroundings()
    if gateway is None or pod is None:
        return 0
    lab = f'{{pod="{escape(pod)}"}}'
    body = block("agent_scan_in_deterministic", [f"agent_scan_in_deterministic{lab} {value}"])
    body += block("agent_scan_phase_start_timestamp", [f"agent_scan_phase_start_timestamp{lab} {int(time.time())}"])
    push(gateway, f"/metrics/job/agent_scan_phase/namespace/{ns}", body)
    return 0


def previous_since(gateway: str, ns: str) -> dict[tuple[str, ...], str]:
    """The previous since-timestamps of the pass's namespace, as the gateway printed them; {} when unreadable."""
    try:
        with _OPENER.open(gateway.rstrip("/") + "/metrics", timeout=TIMEOUT) as r:
            text = r.read().decode("utf-8", "replace")
    except (OSError, ValueError, http.client.HTTPException):  # unreadable: every row gets the wall clock (no line on standard error)
        return {}
    out: dict[tuple[str, ...], str] = {}
    for ln in text.splitlines():
        m = _SAMPLE.match(ln)
        if not m or m.group(1) != "agent_item_class_since_timestamp_seconds":
            continue
        lab = {k: unescape(v) for k, v in _LABEL.findall(m.group(2))}
        if lab.get("job") == "agent_board" and lab.get("namespace") == ns and all(k in lab for k in LABELS):
            out.setdefault(tuple(lab[k] for k in LABELS), m.group(3))
    return out


def board() -> int:
    rows: list[tuple[str, ...]] = []
    for line in sys.stdin.read().splitlines():
        f = line.split()
        if len(f) >= 5 and tuple(f[:5]) not in rows:
            rows.append(tuple(f[:5]))
    gateway, pod, ns = surroundings()
    if not rows or gateway is None or pod is None:
        return 0
    prev = previous_since(gateway, ns)
    now = str(int(time.time()))
    classes, sinces = [], []
    for row in rows:
        lab = "{" + ",".join(f'{k}="{escape(v)}"' for k, v in zip(LABELS, row, strict=True)) + "}"
        classes.append(f"agent_item_class{lab} 1")
        sinces.append(f"agent_item_class_since_timestamp_seconds{lab} {prev.get(row, now)}")
    body = block("agent_item_class", classes) + block("agent_item_class_since_timestamp_seconds", sinces)
    push(gateway, f"/metrics/job/agent_board/namespace/{ns}", body)
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["phase"]:
        return phase(argv[1:])
    if argv[:1] == ["board"]:
        return board()
    print("usage: python -m scan_island.signals phase <phase> | board", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
