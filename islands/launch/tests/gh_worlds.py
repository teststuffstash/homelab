"""The strict reader for the GitHub worlds recorded into the island (homelab#4056).

`load_gh_world(id)` reads `<root>/<id>/provenance.json` and the files it names; `GhWorld.answer(call)`
answers the parsed JSON of the file the provenance maps `call` to, and raises for any other call —
never a default.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from worlds import WorldError

GH_WORLDS = Path(__file__).resolve().parent.parent / "specs" / "worlds" / "github"


@dataclass(frozen=True)
class GhWorld:
    id: str
    provenance: dict[str, Any]
    answers: dict[str, Any]

    def answer(self, call: str) -> Any:
        if call not in self.answers:
            raise WorldError(f"world {self.id}: no recorded answer for call {call!r}")
        return self.answers[call]


def gh_world_ids(root: Path = GH_WORLDS) -> list[str]:
    return sorted(p.name for p in Path(root).iterdir() if p.is_dir())


def _read_json(path: Path, world_id: str) -> Any:
    if not path.is_file():
        raise WorldError(f"world {world_id}: file {path.name!r} does not exist")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise WorldError(f"world {world_id}: file {path.name!r} is not JSON: {exc}") from exc


def load_gh_world(world_id: str, root: Path = GH_WORLDS) -> GhWorld:
    base = Path(root) / world_id
    prov = _read_json(base / "provenance.json", world_id)
    if not isinstance(prov, dict):
        raise WorldError(f"world {world_id}: provenance is not an object")
    for key in ("recorded_at", "source", "calls"):
        if key not in prov:
            raise WorldError(f"world {world_id}: provenance lacks {key!r}")
    if not isinstance(prov["calls"], list):
        raise WorldError(f"world {world_id}: provenance 'calls' is not a list")
    answers: dict[str, Any] = {}
    for entry in prov["calls"]:
        if not isinstance(entry, dict) or "call" not in entry or "file" not in entry:
            raise WorldError(f"world {world_id}: a calls entry lacks 'call' or 'file': {entry!r}")
        answers[entry["call"]] = _read_json(base / entry["file"], world_id)
    return GhWorld(world_id, prov, answers)


def world_answers(worlds: str) -> dict[str, dict]:
    """The recorded worlds' calls as the stand-in answers them: a parent read with no parent is GitHub's 404."""
    out: dict[str, dict] = {}
    for name in [w.strip() for w in worlds.split("·") if w.strip() and w.strip() != "launcher-vars"]:
        world = load_gh_world(name)
        for call, answer in world.answers.items():
            path = call.removeprefix("GET ")
            if answer is None:
                out[path] = {"status": 404, "body": '{"message":"No parent issue found","status":"404"}', "exit": 1}
            else:
                out[path] = {"status": 200, "body": json.dumps(answer), "exit": 0}
    return out
