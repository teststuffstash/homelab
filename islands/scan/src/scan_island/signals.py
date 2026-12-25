"""The scan's signals to the pushgateway: the phase marker, the board and the dispatch (specs/signals.md).

    python -m scan_island.signals phase <dispatch|deterministic>
    python -m scan_island.signals board [--reads-ok]  # class rows on standard input: `<repo> <item> <class> <who> <base>`
    python -m scan_island.signals dispatch <project> --scan-start <epoch> [--mark <epoch>] [--clause <clause>] [--unit <unit>] [--base <base>]

Standard library only. Every push is a report, never a gate: the exit is 0 in every case (`dispatch` exits 2
on arguments that do not parse). No entry reads GitHub; only `dispatch` runs `kubectl`. Every HTTP request has a 5 s timeout and no proxy is taken from the environment.
"""

from __future__ import annotations

import argparse
import calendar
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

from scan_island.scan.wake.collapse import PREFIX

DEFAULT_GATEWAY = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091"
NAMESPACE_FILE = "/var/run/secrets/kubernetes.io/serviceaccount/namespace"
TIMEOUT = 5
HELP = {
    "agent_scan_in_deterministic": "1 = running the deterministic pass; 0 = blocked streaming a dispatched session.",
    "agent_scan_phase_start_timestamp": "Unix epoch at which this coordinate scan entered its current phase.",
    "agent_dispatch_phase_seconds": "Seconds one dispatch spent in a COORDINATOR-owned phase above the launcher (FU-160).",
    "agent_dispatch_edge_woken_timestamp": "Epoch of this stack's last EDGE-woken dispatch (017790c: changes() over this counts them).",
    "agent_dispatch_cron_woken_timestamp": "Epoch of this stack's last CRON-woken dispatch — each one is a dead doorbell edge with an id (017790c).",
    "agent_dispatch_wake_clause_timestamp": "Epoch of this stack's last dispatch for this clause (homelab#459 — clause/unit ride the grouping key, one sticky series per (project, clause, unit)).",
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


def push(gateway: str, path: str, body: str, report: bool = True, method: str = "POST") -> None:
    req = urllib.request.Request(gateway.rstrip("/") + path, data=body.encode("utf-8"), method=method)
    try:
        with _OPENER.open(req, timeout=TIMEOUT):
            pass
    except urllib.error.HTTPError as e:
        if report:
            warn(f"push to {path} refused: HTTP {e.code}")
    except (OSError, ValueError, http.client.HTTPException) as e:
        if report:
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
    body += block(
        "agent_scan_phase_start_timestamp", [f"agent_scan_phase_start_timestamp{lab} {int(time.time())}"]
    )
    push(gateway, f"/metrics/job/agent_scan_phase/namespace/{ns}", body)
    return 0


def previous_since(gateway: str, ns: str) -> dict[tuple[str, ...], str]:
    """The previous since-timestamps of the pass's namespace, as the gateway printed them; {} when unreadable."""
    try:
        with _OPENER.open(gateway.rstrip("/") + "/metrics", timeout=TIMEOUT) as r:
            text = r.read().decode("utf-8", "replace")
    except (
        OSError,
        ValueError,
        http.client.HTTPException,
    ):  # unreadable: every row gets the wall clock (no line on standard error)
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


def board(argv: list[str] | None = None) -> int:
    rows: list[tuple[str, ...]] = []
    for line in sys.stdin.read().splitlines():
        f = line.split()
        if len(f) >= 5 and tuple(f[:5]) not in rows:
            rows.append(tuple(f[:5]))
    gateway, pod, ns = surroundings()
    if gateway is None or pod is None:
        return 0
    if not rows:
        if "--reads-ok" in (argv or []):  # the caller vouches for every read: the board is empty, not unread
            push(gateway, f"/metrics/job/agent_board/namespace/{ns}", "", method="PUT")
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


def read_workflow(ns: str, pod: str) -> tuple[dict, list] | None:
    """(the item of `kubectl get workflows` named `pod`, every item); None when the read fails or no item has that name."""
    try:
        p = subprocess.run(
            ["kubectl", "-n", ns, "get", "workflows.argoproj.io", "-o", "json"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if p.returncode != 0:
            return None
        items = json.loads(p.stdout).get("items", [])
        wf = next((i for i in items if isinstance(i, dict) and (i.get("metadata") or {}).get("name") == pod), None)
        return None if wf is None else (wf, items)
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return None


def cron_submitted(wf: dict) -> bool:
    return bool(((wf.get("metadata") or {}).get("labels") or {}).get("workflows.argoproj.io/cron-workflow"))


def is_waiting_ring(item: object, me: str) -> bool:
    """A pending sibling as the doorbell's collapse picks one, less a cron pass and the scan's own launches' rings."""
    try:
        name = item["metadata"]["name"]
        if not name.startswith(PREFIX) or name == me or cron_submitted(item):
            return False
        if ((item.get("status") or {}).get("phase") or "Pending") != "Pending":
            return False
        params = ((item.get("spec") or {}).get("arguments") or {}).get("parameters") or []
        return not any(p.get("name") == "source" and p.get("value") == "scan-pass" for p in params)
    except (KeyError, TypeError, AttributeError):
        return False


def ring_waited(items: list, me: str) -> bool:
    """A ring was waiting for this cron-submitted scan: one its collapse deleted, or one still pending."""
    absorbed = os.environ.get("SCAN_RINGS_ABSORBED", "")
    if re.fullmatch(r"[0-9]+", absorbed) and absorbed.strip("0"):
        return True
    return any(is_waiting_ring(i, me) for i in items)


def segment(text: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "", text or "")


def dispatch(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.signals dispatch")
    ap.add_argument("project")
    ap.add_argument("--scan-start", type=int, required=True)
    ap.add_argument("--mark", type=int)
    ap.add_argument("--clause", default="")
    ap.add_argument("--unit", default="")
    ap.add_argument("--base", default="")
    a = ap.parse_args(argv)  # a usage error exits 2 before any request
    gateway, pod, ns = surroundings()
    if not a.project or gateway is None or pod is None:
        return 0
    found = read_workflow(ns, pod)
    wf, items = found if found else (None, [])
    now = int(time.time())
    mark = a.scan_start if a.mark is None else a.mark
    janitor = os.environ.get("SCAN_JANITOR") == "1"
    cron = wf is not None and cron_submitted(wf)
    phases = [f'agent_dispatch_phase_seconds{{phase="scan"}} {now - mark}']
    stamp = None
    if wf is not None and not cron:
        stamp = "agent_dispatch_edge_woken_timestamp"
        created = (wf.get("metadata") or {}).get("creationTimestamp")
        if created:
            try:
                ring = a.scan_start - calendar.timegm(time.strptime(created, "%Y-%m-%dT%H:%M:%SZ"))
                phases.insert(0, f'agent_dispatch_phase_seconds{{phase="ring-to-scan"}} {max(ring, 0)}')
            except ValueError:
                pass
    elif wf is not None:  # cron-submitted: no ring-to-scan sample, no ring submitted this Workflow
        woken = "edge" if ring_waited(items, pod) else "cron"
        stamp = f"agent_dispatch_{woken}_woken_timestamp"
    if janitor:
        stamp = None
    path = f"/metrics/job/agent_dispatch_phase/project/{a.project}/role/coordinator-scan"
    lane = segment(a.base.replace("/", "-"))
    tail = f"/base/{lane}" if lane else ""
    body = block("agent_dispatch_phase_seconds", phases)
    if stamp:
        body += block(stamp, [f"{stamp} {now}"])
    push(gateway, path + tail, body)
    clause, unit = segment(a.clause), segment(a.unit)
    if clause and not janitor:
        group = f"{path}/clause/{clause}" + (f"/unit/{unit}" if unit else "") + tail
        name = "agent_dispatch_wake_clause_timestamp"
        push(gateway, group, block(name, [f"{name} {now}"]), report=False)
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["phase"]:
        return phase(argv[1:])
    if argv[:1] == ["board"]:
        return board(argv[1:])
    if argv[:1] == ["dispatch"]:
        return dispatch(argv[1:])
    print(
        "usage: python -m scan_island.signals phase <phase> | board | dispatch <project> --scan-start <epoch>",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
