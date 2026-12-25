"""SCAN-SIGNAL-CLASS, the classification (specs/signals.md §Which class does an open issue get? and the two tables after it).

One case per row; the description cell is the case id verbatim, every other header cell a parameter (tests/page.py). The entry runs
as a process over the recorded world `issue-board`, with the row's cells applied as value overrides.
"""

from __future__ import annotations

import json
import re
import sys

import allure
import pytest

from scan_island.scan import classes

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "signals.md")
ISSUE_ARGS, ISSUE_ROWS = params(TABLES, "Which class does an open issue get?")
PR_ARGS, PR_ROWS = params(TABLES, "Which class does an open pull request get?")
REPO_ARGS, REPO_ROWS = params(TABLES, "What does a repository's classification print?")
WAIT_ARGS, WAIT_ROWS = params(TABLES, "Who ends a wait on another issue?")
WORLD, SLUG = "issue-board", "teststuffstash/homelab"
ISSUES, PRS = "issue-list.json", "pr-list.json"


def body(*block: str) -> str:
    return "---\n" + "".join(f"{line}\n" for line in block) + "\n---\n## Deliverable\n"


def the_board() -> World:
    """The world with no label on any open issue."""
    world = World(WORLD)
    for i in range(len(world.get(ISSUES, ()))):
        world.set(ISSUES, (i, "labels"), [])
    return world


def labelled(world: World, names: list[str]) -> list[dict]:
    """Labels of these names, each a copy of a recorded issue label with the name replaced."""
    fresh = World(WORLD)
    recorded = fresh.get(ISSUES, (at(fresh, ISSUES, 3887), "labels", 0))
    return [{**recorded, "name": name} for name in names]


def at(world: World, file: str, number: int) -> int:
    [i] = [i for i, e in enumerate(world.get(file, ())) if e["number"] == number]
    return i


def an_issue(world: World, number: int, labels: list[str], block: str) -> None:
    i = at(world, ISSUES, number)
    world.set(ISSUES, (i, "labels"), labelled(world, labels))
    world.set(ISSUES, (i, "body"), block)


def classify(tmp_path, world: World, lines: str, live: list[int], sessions: list[int] | None = None):
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps({"live_workers": live, "session_pods": sessions or []}), "utf-8")
    with allure.step("When the classification runs"):
        run = world.run([sys.executable, "-m", "scan_island.scan.classes", SLUG, "--default-branch", "master", "--facts", str(facts)], stdin=lines)
        allure.attach(run.stdout + run.stderr, "output", allure.attachment_type.TEXT)
    return run


def assert_two_lists(run) -> None:
    assert [a[:2] for a in run.argvs] == [["issue", "list"], ["pr", "list"]]


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(ISSUE_ARGS, ISSUE_ROWS)
def test_the_class_of_an_issue(world, labels, block, pass_line, live, linked_by_an_open_pull_request, expected_class_who_and_base, tmp_path):
    with allure.step(f"Given {world}: #3887 with {labels}, block {block}, pass line {pass_line}, live {live}, linked {linked_by_an_open_pull_request}"):
        assert world == WORLD and live in ("yes", "no") and linked_by_an_open_pull_request in ("yes", "no")
        board = the_board()
        assert not any(re.search(r"#3887(?![0-9])", p["body"] or "") for p in board.get(PRS, ()))
        an_issue(board, 3887, ticks(labels), body("Base: goal/x", "Base: goal/x") if block == "refused" else body(*ticks(block)))
        if linked_by_an_open_pull_request == "yes":
            board.add(PRS, (), copy_of=0, changes={("number",): 4001, ("body",): "Implements #3887"})
        lines = "" if pass_line == "none" else ticks(pass_line)[0] + "\n"
    run = classify(tmp_path, board, lines, [3887] if live == "yes" else [])
    with allure.step(f"Then class, who and base = {expected_class_who_and_base}"):
        printed = run.stdout.splitlines()
        if expected_class_who_and_base == "no row":
            assert printed == [], run.stderr
        else:
            want = ticks(expected_class_who_and_base)[0]
            assert printed == [f"homelab issue-3887 {want}"], run.stderr
            assert tuple(want.split()[:2]) in classes.PRINTED
        assert run.rc == 0, run.stderr
        assert_two_lists(run)


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(PR_ARGS, PR_ROWS)
def test_the_class_of_a_pull_request(world, labels, pass_line, expected_row, tmp_path):
    with allure.step(f"Given {world}: #3901 with {labels}, pass line {pass_line}"):
        assert world == WORLD
        board = the_board()
        i = at(board, PRS, 3901)
        assert board.get(PRS, (i, "baseRefName")) == "goal/3878-scan-review-reflex"
        board.set(PRS, (i, "labels"), labelled(board, [] if labels == "none" else ticks(labels)))
        lines = "" if pass_line == "none" else ticks(pass_line)[0] + "\n"
    run = classify(tmp_path, board, lines, [])
    with allure.step(f"Then row = {expected_row}"):
        want = [] if expected_row == "none" else ticks(expected_row)
        assert run.stdout.splitlines() == want, run.stderr
        assert all(tuple(row.split()[2:4]) in classes.PRINTED for row in want)
        assert run.rc == 0, run.stderr
        assert_two_lists(run)


def decode_issues(cell: str) -> list[tuple[int, list[str], str]]:
    """`#<n>: `<label>`, …, Base `<b>`` (or `no Base`), issues separated by `;`."""
    if cell == "none":
        return []
    out = []
    for part in cell.split(";"):
        number, _, rest = part.strip().partition(": ")
        labels, sep, base = rest.partition(", Base ")
        block = body(f"Base: {ticks(base)[0]}") if sep else "## Deliverable\n"
        assert sep or rest.endswith(", no Base"), part
        out.append((int(number.removeprefix("#")), ticks(labels), block))
    return out


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(REPO_ARGS, REPO_ROWS)
def test_a_repository_s_classification(world, labelled_issues, fault, expected_rows, expected_exit, tmp_path):
    with allure.step(f"Given {world}: labelled issues {labelled_issues}, fault {fault}"):
        assert world == WORLD
        board = the_board()
        for number, labels, block in decode_issues(labelled_issues):
            an_issue(board, number, labels, block)
        if fault != "none":
            assert fault == "the open issue list read fails"
            board.fault(ISSUES, "fail")
    run = classify(tmp_path, board, "", [])
    with allure.step(f"Then rows = {expected_rows}, exit {expected_exit}"):
        want = [] if expected_rows == "none" else ticks(expected_rows)
        assert run.stdout.splitlines() == want, run.stderr
        assert run.rc == int(expected_exit), run.stderr
        if run.rc == 4:
            assert len(run.stderr.splitlines()) == 1 and run.stderr.startswith("UNREADABLE: ")


def numbers(cell: str) -> list[int]:
    return [] if cell == "none" else [int(n) for n in re.findall(r"#([0-9]+)", cell)]


def decode_blockers(cell: str) -> list[tuple[int, list[str]]]:
    """`#<n>: `<label>`, …`, issues separated by `;`."""
    if cell == "none":
        return []
    return [(numbers(head)[0], ticks(labels)) for head, _, labels in (part.partition(":") for part in cell.split(";"))]


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(WAIT_ARGS, WAIT_ROWS)
def test_who_ends_a_wait_on_another_issue(
    world, waiting, blockers, other_pass_line, live_workers, live_sessions, pull_request, expected_who, tmp_path
):
    with allure.step(f"Given {world}: #3887 waiting on {waiting}, blockers {blockers}, pass line {other_pass_line}"):
        assert world == WORLD
        board = the_board()
        an_issue(board, 3887, ["agent/queued"], body("Base: goal/x"))
        for number, labels in decode_blockers(blockers):
            i = at(board, ISSUES, number)
            board.set(ISSUES, (i, "labels"), labelled(board, labels))
        assert not any(re.search(r"#(3448|3886|3887|4242)(?![0-9])", p["body"] or "") for p in board.get(PRS, ()))
        if pull_request != "none":
            [linked] = numbers(pull_request)
            assert pull_request.startswith("links ")
            board.set(PRS, (at(board, PRS, 3901), "body"), f"Implements #{linked}")
        lines = f"hold transient queued-blocked {SLUG}#3887 waiting={ticks(waiting)[0]}\n"
        if other_pass_line != "none":
            lines += ticks(other_pass_line)[0] + "\n"
    with allure.step(f"And live workers {live_workers}, live sessions {live_sessions}, pull request {pull_request}"):
        run = classify(tmp_path, board, lines, numbers(live_workers), numbers(live_sessions))
    with allure.step(f"Then who = {expected_who}"):
        want = f"homelab issue-3887 parked-blocked {ticks(expected_who)[0]} goal/x"
        assert [x for x in run.stdout.splitlines() if x.startswith("homelab issue-3887 ")] == [want], run.stderr
        assert run.rc == 0, run.stderr
        assert_two_lists(run)


@rule("SCAN-SIGNAL-CLASS")
def test_every_class_and_who_the_entry_can_print_is_in_the_schema():
    board = json.loads((SPECS / "signals.schema.json").read_text("utf-8"))["properties"]["agent_board"]["properties"]
    assert {c for c, _ in classes.PRINTED} <= set(board["class_enum"]["enum"])
    assert {w for _, w in classes.PRINTED} <= set(board["who_enum"]["enum"])
    # The tables print every pair the entry holds, so the two checks above cover what it can print.
    cells = [r.values[-1] for r in ISSUE_ROWS] + [r.values[-1] for r in PR_ROWS] + [r.values[-2] for r in REPO_ROWS]
    shown = {tuple(t.split()[-3:-1]) for cell in cells for t in ticks(cell)}
    shown |= {("parked-blocked", ticks(r.values[-1])[0]) for r in WAIT_ROWS}
    assert shown == set(classes.PRINTED)
