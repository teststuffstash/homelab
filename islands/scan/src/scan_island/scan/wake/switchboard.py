"""The doorbell's switchboard (SCAN-WAKE-DOORBELL, specs/scan-decision.md).

    python -m scan_island.scan.wake.switchboard [--repo R] [--unit U] [--loop-ns N] [--source S] [--rail R] [--stack S]

The ring is the arguments. The stacks come from the stacks file (`SCAN_ISLAND_STACKS_FILE`, else `agents/stacks.json`,
the shape `review_tick.py` reads); each ring is one `POST <AGENT_LOOP_WEBHOOK>/coordinate`, its body JSON. It lists no
GitHub state, reads no wake kind and no latch.

- a ring that carries a `loop_ns`: nothing rung (routed per stack already);
- a capacity ring (`source` `capacity`): each stack of the file is rung with `{source, rail, stack, loop_ns}`; an empty
  `rail` rings nothing;
- a unit ring (a `unit` other than `-`): the repo of the unit resolves to the stack that lists it, rung with the same
  `unit`; a repo no stack lists rings nothing and prints `report switchboard-unrouted <repo>`;
- a full ring whose `repo` is empty or `all`: each stack of the file is rung with `{stack, loop_ns, unit: "-"}`;
- a full ring whose `repo` is any other text: the stack that lists it is rung with `{stack, loop_ns, unit: "-"}`, and no
  other; a repo no stack lists rings nothing and prints `report switchboard-unrouted <repo>`.

A stack's `loop_ns` is `<stack>-agents`. A refused ring prints `report switchboard-ring-refused <stack>`; the other
stacks are still rung. The exit is 0 in every case; an unreadable stacks file exits 4.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
DEFAULT_WEBHOOK = "http://agent-loop-eventsource-svc.agent-coordinator.svc.cluster.local:12000"


def load_stacks() -> list[dict]:
    path = Path(os.environ.get("SCAN_ISLAND_STACKS_FILE") or ROOT / "agents" / "stacks.json")
    try:
        stacks = json.loads(path.read_text("utf-8"))["stacks"]
        if not isinstance(stacks, list) or not all(isinstance(s, dict) and isinstance(s.get("name"), str) for s in stacks):
            raise TypeError("stacks is not a list of named objects")
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"UNREADABLE: the stacks file {path}: {e}", file=sys.stderr)
        raise SystemExit(4) from None
    return stacks


def ring(stack: str, body: dict) -> None:
    url = os.environ.get("AGENT_LOOP_WEBHOOK") or DEFAULT_WEBHOOK
    req = urllib.request.Request(
        f"{url}/coordinate", data=json.dumps(body, separators=(",", ":")).encode(), method="POST",
        headers={"Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the ring never rides the egress proxy
    try:
        with opener.open(req, timeout=5) as r:
            ok = 200 <= r.status < 300
    except (urllib.error.URLError, OSError):
        ok = False
    print(f"rung {stack}" if ok else f"report switchboard-ring-refused {stack}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.wake.switchboard")
    for name in ("repo", "unit", "loop-ns", "source", "rail", "stack"):
        ap.add_argument(f"--{name}", default="")
    a = ap.parse_args(argv)
    stacks = load_stacks()
    if a.loop_ns not in ("", "-"):
        return 0
    if a.source == "capacity":
        if a.rail:
            for s in stacks:
                ring(s["name"], {"source": "capacity", "rail": a.rail, "stack": s["name"], "loop_ns": f"{s['name']}-agents"})
        return 0
    unit_ring = a.unit not in ("", "-")
    if unit_ring or a.repo not in ("", "all"):
        repo = a.repo
        if unit_ring:
            repo = a.unit.split("|")[1] if "|" in a.unit else ""
        owner = next((s for s in stacks if repo in (s.get("repos") or [])), None)
        if owner is None:
            print(f"report switchboard-unrouted {repo}")
        else:
            ring(owner["name"], {"stack": owner["name"], "loop_ns": f"{owner['name']}-agents", "unit": a.unit if unit_ring else "-"})
        return 0
    for s in stacks:
        ring(s["name"], {"stack": s["name"], "loop_ns": f"{s['name']}-agents", "unit": "-"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
