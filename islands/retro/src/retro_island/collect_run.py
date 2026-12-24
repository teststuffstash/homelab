"""RETRO-COLLECT-RUN (specs/collect.md): one collection run over the shared activity state.

Joins the island's parts: the store, the pass and the prune. Standard library and `retro_island` only. The one write,
`activity.json`, is the run's last act, so a refused run and a run that raises leave the store as it was. What the store
holds is checked before GitHub is asked anything. GitHub gets GETs only: `get(path, query) -> (status, body)`,
`(None, None)` = no answer.
"""

from __future__ import annotations

import json
import subprocess
from datetime import timedelta
from pathlib import Path

from retro_island.activity_collect import collect
from retro_island.activity_prune import prune, prune_floor
from retro_island.window import week_end

STATE = "activity.json"
ORG = "teststuffstash"
CLAIMS_COMMAND = ["kubectl", "get", "agentstacks.platform.teststuff.net", "-o", "json"]
CLAIMS_TIMEOUT = 30
EXPLICIT = "explicit repo scope"
LIVE = "live claims over committed mirror"
MIRROR = "committed mirror (live claim read unavailable)"


class RunRefused(ValueError):
    """The run is refused; nothing is written."""


def live_claims():
    """One claim read: `(exit code, stdout)`, or `None` when it cannot start or has not ended in 30 s."""
    try:
        p = subprocess.run(CLAIMS_COMMAND, capture_output=True, text=True, errors="replace", check=False, timeout=CLAIMS_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.returncode, p.stdout


def _names(value) -> bool:
    return isinstance(value, list) and all(isinstance(n, str) and n for n in value)


def _claimed(answer) -> dict | None:
    """{claim name: its repos} of a claim read; `None` when the read is unavailable — as a whole, never per claim."""
    if answer is None or answer[0] != 0:
        return None
    try:
        items = json.loads(answer[1])["items"]
        if not isinstance(items, list):
            return None
        claimed = {}
        for claim in items:
            name, repos = claim["metadata"]["name"], claim["spec"]["repos"]
            if not isinstance(repos, list):
                return None
            names = [r["name"] for r in repos]
            if not _names([name]) or not _names(names):
                return None
            claimed[name] = names
    except (ValueError, KeyError, TypeError):
        return None
    return claimed


def _mirrored(path) -> dict:
    """{stack name: its repos} of the committed mirror."""
    stacks = {s["name"]: s["repos"] for s in json.loads(Path(path).read_text(encoding="utf-8"))["stacks"]}
    if not all(_names(repos) for repos in stacks.values()):
        raise RunRefused(f"{path} holds a stack without a list of repos")
    return stacks


def _full(repos) -> list[str]:
    return sorted({r if "/" in r else f"{ORG}/{r}" for r in repos})


def scope(given: list[str], claims, mirror) -> tuple[list[str], str]:
    """The repos in scope and their `scope_source`; `claims` and `mirror` are read only without a given repo."""
    if given:
        return _full(given), EXPLICIT
    stacks = _mirrored(mirror)
    claimed = _claimed(claims())
    if claimed is None:
        source = MIRROR
    else:
        stacks.update(claimed)
        source = LIVE
    return _full(r for repos in stacks.values() for r in repos), source


def _held(store):
    """The held state, or `None` on a first run."""
    missing = object()
    held = store.get(STATE, missing)
    if held is missing:
        return None
    if not isinstance(held, dict) or not isinstance(held.get("collected_until"), str):
        raise RunRefused(f"{STATE} holds no `collected_until`")
    return held


def _floor(store) -> dict | None:
    checkpoints = []
    for key in store.checkpoints():
        held = store.get(key, None)
        if not isinstance(held, dict) or not isinstance(held.get("until"), str) or not isinstance(held.get("covered_at"), str):
            raise RunRefused(f"{key} holds no `until` and `covered_at`")
        checkpoints.append(held)
    return prune_floor(checkpoints)


def collect_run(repos: list[str], store, get, claims, mirror, wait, now: str) -> str:
    """Run it; returns the line to print on stdout."""
    state = _held(store)
    floor = _floor(store)
    in_scope, source = scope(repos, claims, mirror)
    since = state["collected_until"] if state else (week_end(now) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def ask(path: str, query: dict):
        status, body = get(path, query)
        return None if status is None else (status, body)

    answered = collect(state, in_scope, source, since, now, now, ask, wait)
    store.put(STATE, prune(answered, floor))
    return f"activity collection persisted through {now}"
