"""The merged-closeout replay families as a comparison (Goal #4884, child #4890; the mechanism of tests/compare_assembly.py).

Families: `merged-closeout-label-free`, `merged-closeout-ilg06-detect`, `merged-closeout-ilg06-detect-beyond-window`,
`merged-closeout-default-branch` (actions families; the row id is the family's name) and every row of the table family `fu143-goal-child-closeout`
(the row id is `fu143-goal-child-closeout/<row>`).

old — the family replayed through the adapter (`replay.run_actions_case`; the table family: its composed clause run by `replay.run_row`).
new — `python -m scan_island.scan.clauses.merged_closeout teststuffstash/homelab` over the recorded world `closeout`, on the family's answers lifted onto it.

The lift REPLACES the content of the recorded lists with the family's elements, each carrying the fields the recorded read has (the field a
family lacks keeps the recording's value, except those below): the closed lists (both labels' reads) take the family's closed issue list; the open
`agent/review` list takes the family's open candidates labelled `agent/review` (the old member reads `agent/in-progress` too, the new entry does
not: the unread ones are the difference the rulings name); the merged list takes the family's merged pull requests, and the open pull request list
the family's open bodies. The family's merge dates (2026-09 and 2026-11) are long outside the 21-day window, and its closed issues carry
`updatedAt` 2099: the lift sets every `mergedAt` to one day before the run, so what the comparison reads is the strong-link logic, not the window
(the window is the row `window-21-days`'s). A candidate's body is the family's (a goal child's `Base:` is read through the parser).

The facts compared are the decisions of each side, each `unit:<n>`, `mention:<n>` (the report that a merged pull request only mentions the
issue), `claimed:<n>` (the old member's hold for a merge the issue's `agent/in-progress` claim post-dates) or `held:<n>` (the old goal-child leg's
orphan line), in the order printed; the old member's other lines are not compared.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .replay import FIXTURES, ROOT, load_family, load_rows, materialise, run_actions_case, run_row
from .world import World

REPO = "teststuffstash/homelab"
RULINGS_FILE = Path(__file__).resolve().parent / "comparison" / "closeout.rulings"
WORLD = "closeout"
ENTRY = [sys.executable, "-m", "scan_island.scan.clauses.merged_closeout", REPO]
CLOSED = ["issue-list.closed.agent.in-progress.json", "issue-list.closed.agent.review.json"]
CLOSED_TEMPLATE = "issue-list.closed.agent.review.json"
OPEN = "issue-list.open.agent.review.json"
MERGED = "pr-list.merged.master.json"
OPEN_PRS = "pr-list.json"
ACTIONS = ["merged-closeout-label-free", "merged-closeout-ilg06-detect", "merged-closeout-ilg06-detect-beyond-window", "merged-closeout-default-branch"]
TABLE = "fu143-goal-child-closeout"
TABLE_ROWS = [r.id for r in load_rows(load_family(FIXTURES / TABLE))]
IDS = [*ACTIONS, *(f"{TABLE}/{r}" for r in TABLE_ROWS)]


@dataclass(frozen=True)
class Facts:
    decisions: tuple[str, ...]
    note: str = ""

    def key(self) -> tuple:
        return self.decisions

    def describe(self) -> str:
        return (", ".join(self.decisions) or "no decision") + (f" ({self.note})" if self.note else "")


def _ago(days: float) -> str:
    return (dt.datetime.now(dt.UTC) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _composed(fam) -> Path:
    """The table family's clause as `agents/replay/run.sh` composes it (as `old_subjects.old_goal` does for the `goal` family)."""
    from .old_subjects import _extract

    source = ROOT / fam.scalars["source"]
    text = "set -euo pipefail\n" + _extract("config-defaults", source) + "\n"
    for part in fam.lists["parts"]:
        kind, _, name = part.partition(":")
        text += (_extract(name, source) if kind == "block" else (fam.dir / name).read_text("utf-8")) + "\n"
    d = Path(tempfile.mkdtemp(prefix="old-closeout-"))
    out = d / "composed.sh"
    out.write_text(text, "utf-8")
    return out


_COMPOSED: dict[str, Path] = {}


def old_facts(row_id: str) -> tuple[Facts, bool]:
    """(the facts of the old stream, the stream equals the family's expected file)."""
    if row_id in ACTIONS:
        actual, expected = run_actions_case(FIXTURES / row_id)
        text = actual.decode("utf-8")
        found = []
        for line in text.splitlines():
            if m := re.match(r"OUT UNIT merged-closeout\|[a-z0-9-]+\|issue-(\d+)$", line):
                found.append(f"unit:{m[1]}")
            elif m := re.match(r"OUT ORPHAN .* issue #(\d+) — a merged PR into \S+ MENTIONS it", line):
                found.append(f"mention:{m[1]}")
            elif m := re.match(r"OUT ORPHAN .* issue #(\d+) — merged strong-link PR already CLAIMED", line):
                found.append(f"claimed:{m[1]}")
        return Facts(tuple(found)), actual == expected
    fam = load_family(FIXTURES / TABLE)
    row = next(r for r in load_rows(fam) if r.id == row_id.split("/")[1])
    if TABLE not in _COMPOSED:
        _COMPOSED[TABLE] = _composed(fam)
    actual, expected = run_row(fam, row, ["bash", str(_COMPOSED[TABLE])])
    text = actual.decode("utf-8")
    found = [f"unit:{n}" for n in re.findall(r"(\d+)\|", re.search(r"OUT C6G \[(.*)\]", text)[1])]
    found += [f"held:{m[1]}" for line in text.splitlines() if (m := re.match(r"OUT ORPHAN .*?(?:issue|goal child) #(\d+) ", line))]
    return Facts(tuple(found)), actual == expected


def _read(p: Path):
    return json.loads(p.read_text("utf-8")) if p.exists() else None


def _replace(w: World, file: str, items: list) -> None:
    answer = w._answer(file)  # noqa: SLF001 — the lift fills a list the recording holds otherwise
    answer[:] = items


def _like(template: dict, **fields) -> dict:
    return {**template, **fields}


def _gh_files(row_id: str) -> tuple[dict[str, object], str]:
    """The family's answers by name (`closed`, `candidates`, `merged`, `open`), and the directory they came from."""
    if row_id in ACTIONS:
        gh = FIXTURES / row_id / "world" / "gh"
        bridge = (FIXTURES / row_id / "bridge.sh").read_text("utf-8")
        m = re.search(r"^goalcand='(\[.*?\])'", bridge, re.S | re.M)
        return {
            "closed": _read(gh / "issue-list.json") if row_id == "merged-closeout-label-free" else None,
            "candidates": json.loads(m[1]) if m else None,
            "merged": _read(gh / "pr-list-merged.json"),
            "open": _read(gh / "pr-list-open.json"),
        }, row_id
    fam = load_family(FIXTURES / TABLE)
    row = next(r for r in load_rows(fam) if r.id == row_id.split("/")[1])
    with tempfile.TemporaryDirectory() as t:
        gh = materialise(fam, row, Path(t)) / "world" / "gh"
        return {
            "closed": None,
            "candidates": _read(gh / "issue-list-open.json"),
            "merged": _read(gh / "pr-list-merged.json"),
            "open": _read(gh / "pr-list-open.json"),
        }, row_id


def lift(row_id: str) -> World:
    got, _ = _gh_files(row_id)
    w = World(WORLD)
    label = w.get(CLOSED_TEMPLATE, (0, "labels", 0))
    labels = lambda names: [_like(label, name=n) for n in names]  # noqa: E731
    if got["closed"] is not None:
        t = w.get(CLOSED_TEMPLATE, (0,))
        items = [_like(t, number=i["number"], title=i["title"], labels=labels(x["name"] for x in i["labels"]), updatedAt=i["updatedAt"], body="") for i in got["closed"]]
        for f in CLOSED:
            _replace(w, f, items)
    if got["candidates"] is not None:
        t = w.get(OPEN, (0,))
        reviewed = [i for i in got["candidates"] if any(x["name"] == "agent/review" for x in i["labels"])]
        _replace(w, OPEN, [_like(t, number=i["number"], title=i["title"], labels=labels(x["name"] for x in i["labels"]), updatedAt=_ago(1), body=i.get("body") or "") for i in reviewed])
    if got["merged"] is not None:
        t = w.get(MERGED, (0,))
        _replace(w, MERGED, [_like(t, number=p["number"], body=p.get("body") or "", baseRefName=p["baseRefName"], mergedAt=_ago(1)) for p in got["merged"]])
    if got["open"] is not None:
        t = w.get(OPEN_PRS, (0,))
        _replace(w, OPEN_PRS, [_like(t, number=p.get("number", 9000 + k), body=p.get("body") or "") for k, p in enumerate(got["open"])])
    return w


def new_facts(row_id: str) -> Facts:
    run = lift(row_id).run(ENTRY)
    if run.rc != 0:
        return Facts((), f"the component answered rc {run.rc}: {run.stderr.strip()}")
    found = []
    for line in run.stdout.splitlines():
        if m := re.match(r"unit merged-closeout\|[a-z0-9-]+\|issue-(\d+) ", line):
            found.append(f"unit:{m[1]}")
        elif m := re.match(r"report merged-closeout-mention-held \S+#(\d+) ", line):
            found.append(f"mention:{m[1]}")
    return Facts(tuple(found))


def compared(row_id: str) -> tuple[Facts, Facts]:
    return old_facts(row_id)[0], new_facts(row_id)


def load_rulings(known: set[str]) -> dict[str, tuple[str, str]]:
    from .compare import parse_rulings

    return parse_rulings(RULINGS_FILE.read_text("utf-8"), known, RULINGS_FILE.name)


def differs(old: Facts, new: Facts) -> bool:
    return bool(new.note) or old.key() != new.key()


def verdict(old: Facts, new: Facts, ruling: tuple[str, str] | None) -> str | None:
    if differs(old, new) and ruling is None:
        return f"unruled difference — old: {old.describe()}; new: {new.describe()}; rule it spec/old/new in {RULINGS_FILE.name}"
    if not differs(old, new) and ruling is not None:
        return f"ruling `{ruling[0]}` for a row that does not differ — remove it"
    return None
