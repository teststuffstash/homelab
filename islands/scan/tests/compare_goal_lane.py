"""The `goal` replay family's decompose and trigger (a), (c), (e) rows as a comparison (Goal #4884, child #4888; the mechanism of
tests/compare_goal.py, one fact).

For a row, two answers to one question — *what does the goal lane decide?* — the facts compared (never the unit's `<Base>`, which the
old member's unit does not carry, nor the numbers of a theme, which the lift renumbers):

- **units** — which of `goal-checkpoint` / `goal-decompose` are emitted (trigger rows: `goal-checkpoint`; decompose rows: `goal-decompose`,
  the old member's `goal-checkpoint` for the family's Goal #29 being a row of the trigger table);
- **reasons** (trigger rows) — the checkpoint's reasons in order, normalised to `findings <k>`, `child-set complete pre-launch`,
  `members <k>`, `theme complete`;
- **c held** (trigger rows) — trigger (c) is held by its set marker (old: a `goal-checkpoint-c … HELD` orphan line; new: `report goal-checkpoint-c-held`);
- **adopted orphan** (trigger rows) — a line names an `adopted` open member without a state label;
- **held** (trigger rows) — a read that failed held a trigger (old: a `⚠ … HELD` line; new: a `warning:` line);
- **assembled** (trigger rows) — the Goal is announced assembly-complete (old: the `ADR-102 midpoint: goal #… → assembly-complete` line of the
  midpoint block; new: `report goal-assembly-complete`, whose label and comment are the midpoint stage's);
- **refused** (decompose rows) — the queued Goal was refused (old: the `⛔` orphan line; new: `report goal-decompose-refused`).

old — the old member run on the family's own world through the replay adapter (`old_subjects.old_goal`). new — `scan_island.scan.clauses.goal_lane`
over the recorded world `goal-tree` (trigger rows) or `issue-board` (decompose rows), on the row's answers lifted onto it:
the family's Goal #29 is #4884; the answer lists the family holds (its open list, its all-states list, its comments of #29, the theme's issue read,
the list of pull requests of a head) REPLACE the recorded lists' contents (a recorded list cannot hold a family's element otherwise), every
element carrying the fields the recorded read has; a theme branch `goal/29-<slug>` is `goal/4884-x`, the one branch the world records; the
family's injected `STUB_GH_<call>=fail` is a fault of the fake on the same read; the Goal's `Base:` is lifted onto the one of the two recorded
merged lists that holds the family's merged pull requests of that branch (a Goal that declares none takes the head of its assembly pull request,
if the family holds one), `goal/4884-scan-goal-lane`, or the recorded empty one, `goal/4884-x`, the trailer `Assembly-for: #29` becoming `#4884`.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .old_subjects import GOAL_DIR, old_goal
from .replay import ReplayRed, Row, load_family, load_rows, materialise, run_row
from .test_scan_goal_lane import (
    BOARD_LIST,
    BOARD_WORLD,
    BUILT_BRANCH,
    COMMENTS,
    COMPONENT,
    EMPTY_BRANCH,
    EVENTS,
    GOAL_READ,
    ISSUE_URL,
    LIST,
    MERGED,
    QUEUED_GOAL,
    SOURCE,
    THEME,
    THEME_READ,
    TREE,
    TREE_WORLD,
    G,
    body_of,
    labelled,
    only_goal,
)
from .world import World

RULINGS_FILE = Path(__file__).resolve().parent / "comparison" / "goal-lane.rulings"
TRIGGER_IDS = [
    "checkpoint-due",
    "bare-members-inert",
    "undispositioned-wakes",
    "deferred-excluded",
    "adopted-open-unlabelled",
    "dispositions-unreadable",
    "goal-checkpoint-c-held",
    "goal-checkpoint-c-new-member",
    "goal-checkpoint-c-ruled",
    "theme-complete",
    "theme-complete-pr-exists",
    "theme-complete-deferred-pruned",
    "theme-complete-open-grandchild-holds",
    "theme-complete-store-unreadable",
    "assembly-complete",
    "nonassembly-merge-inert",
    "goal-branch-tree-empty-unchanged",
    "master-goal-tree-empty",
    "master-goal-post-launch-quiet",
]
DECOMPOSE_IDS = ["base-master-pass", "base-required"]
IDS = [*TRIGGER_IDS, *DECOMPOSE_IDS]
HEAD_READ = "pr-list.head.goal.4884-x.json"
FAMILY_GOAL = 29


@dataclass
class Facts:
    units: frozenset[str]
    reasons: tuple[str, ...]
    c_held: bool
    adopted_orphan: bool
    held: bool
    refused: bool
    note: str = ""  # why a side could not decide
    assembled: bool = False

    def key(self) -> tuple:
        return (self.units, self.reasons, self.c_held, self.adopted_orphan, self.held, self.refused, self.assembled)

    def describe(self) -> str:
        return (
            f"units {sorted(self.units)}, reasons {list(self.reasons)}, c held {self.c_held}, adopted orphan {self.adopted_orphan}, "
            f"held {self.held}, refused {self.refused}, assembled {self.assembled}" + (f" ({self.note})" if self.note else "")
        )


def family_row(row_id: str) -> tuple:
    fam = load_family(GOAL_DIR)
    [row] = [r for r in load_rows(fam) if r.id == row_id]
    return fam, row


def normalise(reasons: str) -> tuple[str, ...]:
    out = []
    for r in reasons.split(" + "):
        if m := re.fullmatch(r"findings (\d+) undispositioned", r):
            out.append(f"findings {m.group(1)}")
        elif m := re.fullmatch(r"members (\d+) undispositioned", r):
            out.append(f"members {m.group(1)}")
        elif r == "child-set complete pre-launch":
            out.append(r)
        elif re.fullmatch(r"theme (#\d+ ?)+complete", r):
            out.append("theme complete")
        else:
            out.append(f"? {r}")
    return tuple(out)


_OLD: dict[str, tuple[Facts, bool]] = {}


def old_facts(row_id: str) -> tuple[Facts, bool]:
    """(the facts of the old stream, the stream equals the family's expected file)."""
    if row_id not in _OLD:
        fam, row = family_row(row_id)
        actual, expected = run_row(fam, row, old_goal(fam, row))
        text = actual.decode("utf-8")
        units: set[str] = set()
        for line in text.splitlines():
            if line.startswith("OUT UNITS "):
                units |= {u.split("|")[0] for u in line.removeprefix("OUT UNITS ").split() if "|" in u}
        due = re.search(r"CHECKPOINT due \((.*?); store ", text)
        orphans = "\n".join(line for line in text.splitlines() if line.startswith("OUT ORPHANS"))
        _OLD[row_id] = (
            Facts(
                frozenset(units),
                normalise(due.group(1)) if due else (),
                bool(re.search(r"goal-checkpoint-c:\w+`.*\bHELD|members \d+ undispositioned HELD", orphans)),
                "adopted-open member(s)" in orphans,
                bool(re.search(r"⚠ .*HELD this pass", text)),
                "⛔ goal #" in orphans,
                assembled="ADR-102 midpoint: goal #" in text and "→ assembly-complete" in text,
            ),
            actual == expected,
        )
    return _OLD[row_id]


def _replace(w: World, file: str, items: list) -> None:
    """The lift: the family's list is the answer (the recorded list's contents are replaced, its fields kept per element)."""
    answer = w._answer(file)  # noqa: SLF001 — the lift is the one caller that fills a list the recording holds otherwise
    answer[:] = items


def _num(n: int) -> int:
    return G if n == FAMILY_GOAL else n


def lift_trigger(fam, row: Row) -> World:
    with tempfile.TemporaryDirectory() as t:
        synth = materialise(fam, row, Path(t).resolve()) / "world"
        read = lambda p: json.loads((synth / p).read_text("utf-8"))  # noqa: E731
        openall, kids = read("openall.json"), read("gh/issue-list.json")
        comments = read("gh/api-repos-teststuffstash-circles-issues-29-comments-per-page-100.json")
        theme_views = {p.name: read(f"gh/{p.name}") for p in (synth / "gh").glob("issue-view-*.json")}
        heads = read("gh/pr-list-all.json") if (synth / "gh" / "pr-list-all.json").exists() else []
        merged = read("gh/pr-list-merged.json") if (synth / "gh" / "pr-list-merged.json").exists() else []
    w = World(TREE_WORLD)
    goal = next(e for e in openall if e["number"] == FAMILY_GOAL)
    open_entry = w.get(LIST, (next(i for i, e in enumerate(w.get(LIST, ())) if e["number"] == G),))
    only_goal(w, G)
    # the open list: the recorded list with the Goal's entry carrying the family's labels (everything else of the family's open list is not read)
    i = next(i for i, e in enumerate(w.get(LIST, ())) if e["number"] == G)
    w.set(LIST, (i, "labels"), labelled(open_entry, [x["name"] for x in goal["labels"]]))
    w.set(GOAL_READ, ("body",), lift_base(w, goal["body"], merged))
    # the tree: the family's all-states list under the recorded element shape
    template = w.get(TREE, (0,))
    tree = []
    for e in kids:
        p = e["parent"]
        tree.append(
            {
                **template,
                "number": _num(e["number"]),
                "title": e["title"],
                "state": e["state"],
                "closedAt": e["closedAt"],
                "parent": None if p is None else {**template["parent"], "number": _num(p["number"]), "url": f"{ISSUE_URL}{_num(p['number'])}"},
                "labels": [{**template["labels"][0], **x} for x in e["labels"]] if template["labels"] else e["labels"],
            }
        )
    # an element the recording has no number clash with (the recorded members #4888-#4890 leave the tree: the family's tree replaces it)
    _replace(w, TREE, tree)
    base = w.get(COMMENTS, (0,))
    _replace(w, COMMENTS, [{**base, "id": c["id"], "body": c["body"], "created_at": f"2026-08-08T08:{n:02d}:00Z"} for n, c in enumerate(comments)])
    # a theme's issue read: the family's, its branch `goal/29-<slug>` the recorded `goal/4884-x`
    for name, view in theme_views.items():
        n = int(re.fullmatch(r"issue-view-(\d+)\.json", name).group(1))
        if n == 29:
            continue
        body = re.sub(r"(?m)^(Base: goal/)29-.*$", rf"\g<1>{G}-x", view.get("body") or "")
        w.set(THEME_READ, ("body",), body)
        _theme_number(w, n)
    _replace(w, HEAD_READ, [{"number": h["number"]} for h in heads])
    env = row.env
    if "STUB_GH_api_repos_teststuffstash_circles_issues_29_comments_per_page_100=fail" in env:
        w.fault(COMMENTS, "fail", occurrence=None)
    return w


def lift_base(w: World, body: str, merged: list) -> str:
    """The Goal's body with its `Base:` lifted onto a recorded branch, the merged list of that branch filled with the family's (see the module text)."""
    trailer = re.compile(rf"(?m)^Assembly-for: #{FAMILY_GOAL}[ \t]*$")
    declared = re.search(r"(?m)^Base:[ \t]*(\S+)[ \t]*$", body)
    assembly = [p["headRefName"] for p in merged if trailer.search(p["body"] or "")]
    if declared and declared[1].startswith("goal/"):
        branch = declared[1]
    elif not declared and assembly:
        branch = assembly[0]
    else:
        return body  # no `goal/**` base: the entry reads no merged list
    items = [
        {"number": p["number"], "body": re.sub(rf"(?m)^(Assembly-for: #){FAMILY_GOAL}\b", rf"\g<1>{G}", p["body"] or ""), "mergedAt": p["mergedAt"]}
        for p in merged
        if p["headRefName"] == branch
    ]
    lifted = BUILT_BRANCH if items else EMPTY_BRANCH
    _replace(w, MERGED[lifted], items)
    return re.sub(r"(?m)^Base:.*$", f"Base: {lifted}", body) if declared else f"{body}Base: {lifted}\n"


def _theme_number(w: World, n: int) -> None:
    """The recorded theme read is `api issues/<THEME>`; the family's theme is #n: serve the same answer for it."""
    if n != THEME:
        w.provenance["reads"].append({"argv": ["api", f"repos/{w.provenance['repo']}/issues/{n}"], "file": THEME_READ, "auth": "token"})


def lift_decompose(fam, row: Row) -> World:
    w = World(BOARD_WORLD)
    only_goal(w, 0)
    base_raw = re.search(r"QBASE_RAW=(\S+)", row.env).group(1)
    entry = BOARD_LIST[SOURCE]
    w.add(
        LIST,
        (),
        copy_of=SOURCE,
        changes={
            ("number",): QUEUED_GOAL,
            ("title",): "Goal: a queued Goal",
            ("labels",): labelled(entry, ["task/goal", "agent-fix", "agent/queued"]),
            ("body",): body_of([] if base_raw == "-" else [f"Base: {base_raw}"]),
        },
    )
    assert w.get(EVENTS, ())
    return w


def new_facts(row_id: str) -> Facts:
    fam, row = family_row(row_id)
    try:
        w = lift_decompose(fam, row) if row_id in DECOMPOSE_IDS else lift_trigger(fam, row)
    except (ReplayRed, ValueError, KeyError, StopIteration) as e:
        return Facts(frozenset(), (), False, False, False, False, f"not liftable: {e!r}")
    run = w.run([*COMPONENT])
    if run.rc != 0:
        return Facts(frozenset(), (), False, False, False, False, f"the component answered rc {run.rc}: {run.stderr.strip()}")
    out = run.stdout.splitlines()
    reasons: tuple[str, ...] = ()
    for line in out:
        if m := re.match(r"report goal-checkpoint-due \S+ (.*); store ", line):
            reasons = normalise(m.group(1))
    return Facts(
        frozenset(line.split()[1].split("|")[0] for line in out if line.startswith("unit ")),
        reasons,
        any(line.startswith("report goal-checkpoint-c-held ") for line in out),
        False,  # the orphan line of an `adopted` open member without a state label is not built (the page's 🚧 WIP)
        any(x.startswith("warning:") for x in run.stderr.splitlines()),
        any(line.startswith("report goal-decompose-refused ") for line in out),
        assembled=any(line.startswith("report goal-assembly-complete ") for line in out),
    )


def compared(row_id: str) -> tuple[Facts, Facts]:
    """The two sides' facts for the question each row asks (a decompose row: the decompose facts only; a trigger row: the checkpoint's)."""
    old, new = old_facts(row_id)[0], new_facts(row_id)
    if row_id in DECOMPOSE_IDS:
        pick = lambda f: Facts(f.units & {"goal-decompose"}, (), False, False, False, f.refused, f.note)  # noqa: E731
    else:
        pick = lambda f: Facts(f.units & {"goal-checkpoint"}, f.reasons, f.c_held, f.adopted_orphan, f.held, False, f.note, f.assembled)  # noqa: E731
    return pick(old), pick(new)


def load_rulings(known: set[str]) -> dict[str, tuple[str, str]]:
    from .compare import parse_rulings

    return parse_rulings(RULINGS_FILE.read_text("utf-8"), known, RULINGS_FILE.name)


def differs(old: Facts, new: Facts) -> bool:
    return bool(new.note) or old.key() != new.key()


def verdict(old: Facts, new: Facts, ruling: tuple[str, str] | None) -> str | None:
    """None when the row passes: the facts agree and no ruling stands, or they differ and a ruling does."""
    if differs(old, new) and ruling is None:
        return f"unruled difference — old: {old.describe()}; new: {new.describe()}; rule it spec/old/new in {RULINGS_FILE.name}"
    if not differs(old, new) and ruling is not None:
        return f"ruling `{ruling[0]}` for a row that does not differ — remove it"
    return None
