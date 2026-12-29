"""The recorded world `github-activity` as the way to ask GitHub (strict reader `retro_island.worlds`): a request is
answered by the entry that holds that request, with the ONE change a row names; a request no entry holds fails the case."""

from __future__ import annotations

import json

from retro_island import worlds

DIR = worlds.WORLDS / "github-activity"
S = "teststuffstash/sleep-iac"
H = "teststuffstash/homelab"
NOW = "2026-12-24T00:35:00Z"
SINCE = "2026-12-22T00:00:00Z"

PR_HEAD = {80: "ee1ee488d690f24eaab58fae36c3f29a42b695e3", 186: "7a5d2103fbd5f67daee135dcab39ee7c227b6f88"}
PR_COMMITS = {80: ["495b80a21540ec3d498be8b95f8267c875f2bfab", "7e16f2847a87f9c8e823bc441afe991bbe8ccf94",
                   "ee1ee488d690f24eaab58fae36c3f29a42b695e3"],
              186: ["7a5d2103fbd5f67daee135dcab39ee7c227b6f88"]}
RECORDED = object()


def _index():
    out = {}
    for path in sorted(DIR.glob("*.json")):
        entry = worlds.load_path(path)
        out[(entry.request.path, tuple(sorted(entry.request.query.items())))] = (path.stem, entry)
    return out


INDEX = _index()


def body(name):
    """The parsed body of the entry `name`."""
    return json.loads(worlds.load(DIR.name, name).body)


class World:
    """`ask(path, query)` over the entries. `answers` = {entry name: [answer, …]}: the n-th ask of that entry gets the n-th
    answer (the last one when there are fewer), `RECORDED` = as the world recorded it, `None` = no answer."""

    def __init__(self, answers=None):
        self.answers = answers or {}
        self.asked: list[str] = []
        self.waits: list[int] = []

    def ask(self, path, query):
        found = INDEX.get((path, tuple(sorted(query.items()))))
        assert found is not None, f"the world holds no entry for GET {path} {query}"
        name, entry = found
        nth = self.asked.count(name)
        self.asked.append(name)
        given = self.answers.get(name)
        if given is not None:
            answer = given[min(nth, len(given) - 1)]
            if answer is not RECORDED:
                return answer
        return None if entry.status is None else (entry.status, entry.body)

    def wait(self, seconds):
        self.waits.append(seconds)  # a wait that takes no time
