"""The `harvest` and `goal-ancestor` replay families as a comparison (Goal #4884, child #4890; the mechanism of tests/compare_assembly.py).

Rows: `harvest/<row>` (the table family `harvest`: the harvest-disposition block of the old member, `agents/coordinator-scan.sh`) and
`goal-ancestor/<row>` (the table family `goal-ancestor`: `goal_resolve_ancestor` as the launcher's block runs it).

old — the family's row replayed through the adapter (`replay.run_row`) on the composed clause (the family's `parts:`, as run.sh composes them).
new — `python -m scan_island.harvest <repo>` over a world lifted from the row's materialised old world (world, overlay, patch): the
      lift writes a recorded-world directory in a temporary root — each issue the old world answers becomes the REST issue read
      (`labels`, `body`, `state`, `title`, `parent_issue_url` from the old `/parent` answer), the Goal's old sub-issues answer its
      `sub_issues` read (`[]` when the world holds none), and the create and link answers are the hand-written answers of `goal-checkpoint`
      (the bucket's number and id those of the old world's answer for it, else the hand-written one). The unit is `unit merged-closeout|<repo>|issue-<n> master`,
      `<n>` the row's `IN_ITEM` (harvest) or `ISSUE_N` (goal-ancestor).

The facts compared: the Goal resolved (a number or none), whether a bucket is carried, and the harvest disposition (`harvest` rows only;
the `goal-ancestor` rows compare the Goal alone — the hops the old block reports are not printed by the stage).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .old_subjects import _extract
from .replay import FIXTURES, ROOT, Row, env_entries, load_family, load_rows, materialise, run_row
from .world import WORLDS, World

RULINGS_FILE = Path(__file__).resolve().parent / "comparison" / "harvest.rulings"
FAMILIES = ("harvest", "goal-ancestor")
ORG = "teststuffstash"
RESTORE = ("create-issue", "add-sub-issue")
_COMPOSED: dict[str, list[str]] = {}


def rows() -> dict[str, tuple[str, Row]]:
    return {f"{f}/{r.id}": (f, r) for f in FAMILIES for r in load_rows(load_family(FIXTURES / f))}


ROWS = rows()
IDS = list(ROWS)


@dataclass(frozen=True)
class Facts:
    goal: str  # the Goal's number, or `none`
    bucket: str  # `yes`, `no`, or `-` where the family does not ask
    harvest: str  # `store`, `inert`, `none`, or `-`
    note: str = ""

    def key(self) -> tuple:
        return (self.goal, self.bucket, self.harvest)

    def describe(self) -> str:
        return f"goal {self.goal}, bucket {self.bucket}, harvest {self.harvest}" + (f" ({self.note})" if self.note else "")


def composed(family: str) -> list[str]:
    if family not in _COMPOSED:
        fam = load_family(FIXTURES / family)
        source = ROOT / fam.scalars["source"]
        text = "set -euo pipefail\n"
        try:
            text += _extract("config-defaults", source) + "\n"
        except AssertionError:
            pass  # agent-session.sh has no such block
        for part in fam.lists["parts"]:
            kind, _, name = part.partition(":")
            text += (_extract(name, source) if kind == "block" else (fam.dir / name).read_text("utf-8")) + "\n"
        d = Path(tempfile.mkdtemp(prefix=f"old-{family}-"))
        (d / "composed.sh").write_text(text, "utf-8")
        _COMPOSED[family] = ["bash", str(d / "composed.sh")]
    return _COMPOSED[family]


def env_of(row_id: str) -> dict[str, str]:
    family, row = ROWS[row_id]
    return dict(e.partition("=")[::2] for e in env_entries(load_family(FIXTURES / family), row))


def old_facts(row_id: str) -> tuple[Facts, bool]:
    family, row = ROWS[row_id]
    fam = load_family(FIXTURES / family)
    actual, expected = run_row(fam, row, composed(family))
    text = actual.decode("utf-8")
    if family == "harvest":
        m = re.search(r"^OUT ITEM .*?clause=\S+( goal=(?P<g>\d+))?( bucket=(?P<b>\d+))?( harvest=(?P<h>\w+))?$", text, re.M)
        goal = (m["g"] if m else None) or "none"
        return Facts(goal, "yes" if m and m["b"] else "no", (m["h"] if m else None) or "none"), actual == expected
    subject = re.search(r"^OUT GATE SUBJECT: #(\d+)$", text, re.M)
    fallback = "no task/goal or Budget: ancestor" in text
    return Facts(subject[1] if subject and not fallback else "none", "-", "-"), actual == expected


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────


def _json(p: Path):
    return json.loads(p.read_text("utf-8"))


def lift(row_id: str, root: Path) -> tuple[World, str, str]:
    """The lifted world (named `lift` under `root`), its repository and the unit line."""
    family, row = ROWS[row_id]
    fam = load_family(FIXTURES / family)
    env = env_of(row_id)
    repo = env.get("IN_REPO") or env["PROJECT"]
    slug = f"{ORG}/{repo}"
    item = (env.get("IN_ITEM") or f"issue-{env['ISSUE_N']}").removeprefix("issue-")
    with tempfile.TemporaryDirectory() as t:
        synth = materialise(fam, row, Path(t))
        gh = synth / "world" / "gh"
        views = {int(m[1]): _json(p) for p in gh.glob("issue-view-*.json") if (m := re.fullmatch(r"issue-view-(\d+)\.json", p.name))}
        parents = {int(m[1]): _json(p) for p in gh.glob("api-repos-*-parent.json") if (m := re.search(r"issues-(\d+)-parent\.json", p.name))}
        subs = {int(m[1]): _json(p) for p in gh.glob("api-repos-*-sub-issues.json") if (m := re.search(r"issues-(\d+)-sub-issues\.json", p.name))}
        answers = {int(m[1]): _json(p) for p in gh.glob("api-repos-*-issues-*.json") if (m := re.fullmatch(rf"api-repos-{ORG}-{repo}-issues-(\d+)\.json", p.name))}
    numbers = {int(item), *views, *parents, *(p["number"] for p in parents.values() if p)}
    world = root / "lift"
    world.mkdir(parents=True)
    reads = []

    def put(argv: list[str], name: str, data: object) -> None:
        (world / name).write_text(json.dumps(data) + "\n", "utf-8")
        reads.append({"argv": argv, "file": name, "auth": "token"})

    for n in sorted(numbers):
        v = views.get(n, {})
        issue = {
            "number": n, "id": 7000000 + n, "title": v.get("title") or (parents.get(n) or {}).get("title") or f"issue {n}",
            "state": (v.get("state") or "OPEN").lower(), "labels": [{"name": x["name"]} for x in v.get("labels", [])], "body": v.get("body") or "",
        }
        if parents.get(n):
            issue["parent_issue_url"] = f"https://api.github.com/repos/{slug}/issues/{parents[n]['number']}"
        put(["api", f"repos/{slug}/issues/{n}"], f"issue-{n}.json", issue)
        put(["api", f"repos/{slug}/issues/{n}/sub_issues"], f"issue-{n}.sub_issues.json", subs.get(n, []))
    created = json.loads((WORLDS / "goal-checkpoint" / "writes" / "create-issue.201.json").read_text("utf-8"))
    for n, a in answers.items():  # the old world's answer for the bucket it creates
        if a and "title" in a and n not in numbers:
            created["number"], created["id"] = a["number"], a["id"]
    shutil.copytree(WORLDS / "goal-checkpoint" / "writes", world / "writes")
    (world / "writes" / "create-issue.201.json").write_text(json.dumps(created) + "\n", "utf-8")
    writes = [
        {"op": "create-issue", "method": "POST", "path": f"repos/{slug}/issues", "operation_id": "issues/create", "statuses": ["201"]},
        {"op": "add-sub-issue", "method": "POST", "path": f"repos/{slug}/issues/{{issue_number}}/sub_issues", "operation_id": "issues/add-sub-issue", "statuses": ["201", "403"]},
    ]
    lines = [f"world: {json.dumps('lift')}", f"repo: {json.dumps(slug)}", "reads:"]
    for r in reads:
        lines += [f"  - argv: {json.dumps(r['argv'])}", f"    file: {json.dumps(r['file'])}", '    auth: "token"']
    lines.append("writes:")
    for w in writes:
        lines += [f"  - op: {json.dumps(w['op'])}", "    method: \"POST\"", f"    path: {json.dumps(w['path'])}", f"    statuses: {json.dumps(w['statuses'])}"]
    (world / "provenance.yaml").write_text("\n".join(lines) + "\n", "utf-8")
    return World("lift", root=root), slug, f"unit merged-closeout|{repo}|issue-{item} master"


def new_facts(row_id: str) -> Facts:
    family = ROWS[row_id][0]
    with tempfile.TemporaryDirectory() as t:
        root = Path(t) / "worlds"
        w, slug, unit = lift(row_id, root)
        lines = Path(t) / "lines.txt"
        lines.write_text(unit + "\n")
        run = w.run(["sh", "-c", 'exec "$@" < "$LINES"', "sh", sys.executable, "-m", "scan_island.harvest", slug], env={"LINES": str(lines)})
    if run.rc != 0:
        return Facts("none", "no", "none", f"rc {run.rc}: {run.stderr.strip()}")
    line = run.stdout.strip()
    g = re.search(r" goal=(\d+)", line)
    goal = g[1] if g else "none"
    if family == "goal-ancestor":
        return Facts(goal, "-", "-")
    h = re.search(r" harvest=(\w+)", line)
    return Facts(goal, "yes" if " bucket=" in line else "no", h[1] if h else "none")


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
