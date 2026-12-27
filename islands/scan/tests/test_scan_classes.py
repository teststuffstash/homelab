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
PR_WAIT_ARGS, PR_WAIT_ROWS = params(TABLES, "Who ends a wait on an issue with a pull request?")
CHECK_ARGS, CHECK_ROWS = params(TABLES, "Which checks must a pull request show?")
WORLD, SLUG = "issue-board", "teststuffstash/homelab"
BOTH, ALSO = "issue-board, pr-board", "pr-board"
RULES_FILE = f"{ALSO}/api.rules.branches.master.json"
RULES_CALL = ["api", f"repos/{SLUG}/rules/branches/master"]
ISSUES, PRS = "issue-list.json", "pr-list.json"


def body(*block: str) -> str:
    return "---\n" + "".join(f"{line}\n" for line in block) + "\n---\n## Deliverable\n"


def the_board(also: str | None = None) -> World:
    """The world with no label on any open issue."""
    world = World(WORLD, also=also)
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


def rules_reads(run) -> int:
    """The calls are the two lists, then nothing but rules reads; how many of those."""
    assert [a[:2] for a in run.argvs[:2]] == [["issue", "list"], ["pr", "list"]]
    assert all(a == RULES_CALL for a in run.argvs[2:]), run.argvs
    return len(run.argvs) - 2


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
        if fault == "the open issue list read fails":
            board.fault(ISSUES, "fail")
        elif fault != "none":
            assert fault == "the open pull request #3901 has no `latestReviews`"
            board.fault(PRS, "absent", field=(at(board, PRS, 3901), "latestReviews"))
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


GREEN = ["ci", "approve / approve", "iac-sentinel", "management-sentinel", "opnsense-test-vm"]
STATUSES = ("iac-sentinel", "management-sentinel", "opnsense-test-vm")
CONCLUDED = {"ci": "SUCCESS", "approve / approve": "SKIPPED"}


def decode_checks(cell: str) -> list[tuple[str, dict]]:
    """`green`, `none`, ``no `<name>` `` or changes of `green`: (check name, value overrides of the recorded check)."""
    if cell == "none":
        return []
    checks = [(name, {}) for name in GREEN]
    if cell == "green":
        return checks
    if cell.startswith("no "):
        [gone] = ticks(cell)
        assert gone in GREEN
        return [c for c in checks if c[0] != gone]
    for part in cell.split(", "):
        name, word = ticks(part)
        if name in STATUSES:
            change = {"state": word}
        elif word in ("QUEUED", "IN_PROGRESS", "WAITING"):
            change = {"status": word, "conclusion": ""}
        else:
            change = {"status": "COMPLETED", "conclusion": word}
        if part.startswith("a second "):
            checks.append((name, change))
        else:
            checks[GREEN.index(name)] = (name, change)
    return checks


def set_checks(board: World, number: int, cell: str) -> None:
    """The pull request's checks: copies of the five recorded on #3901, changed as the cell says."""
    i = at(board, PRS, number)
    recorded = World(WORLD)
    green = recorded.get(PRS, (at(recorded, PRS, 3901), "statusCheckRollup"))
    names = [c.get("name") or c.get("context") for c in green]
    assert sorted(names) == sorted(GREEN)
    assert all(c["conclusion"] == CONCLUDED[n] if n in CONCLUDED else c["state"] == "SUCCESS" for n, c in zip(names, green, strict=True))
    source = recorded.get(PRS, ())
    source[i]["statusCheckRollup"] = green
    board.copy_read(PRS, ["unused", "recorded-checks"], "recorded-checks.json", answer=source)
    board.set(PRS, (i, "statusCheckRollup"), [])
    for k, (name, change) in enumerate(decode_checks(cell)):
        board.add(PRS, (i, "statusCheckRollup"), names.index(name), source="recorded-checks.json")
        for key, value in change.items():
            board.set(PRS, (i, "statusCheckRollup", k, key), value)


def waiting_on_a_pull_request(
    blocker: str, pull_request: str, author: str, labels: str, decision: str, reviews: str, merge_state: str, checks: str,
    second: str,
) -> World:
    """#3887 waiting on #3448, whose pull request has the cells' state."""
    board = the_board(also=ALSO)
    an_issue(board, 3887, ["agent/queued"], body("Base: goal/x"))
    board.set(ISSUES, (at(board, ISSUES, 3448), "labels"), labelled(board, ticks(blocker)))
    assert not any(re.search(r"#(3448|3887)(?![0-9])", p["body"] or "") for p in board.get(PRS, ()))
    [number] = numbers(pull_request)
    assert number in (3901, 3147)
    i = at(board, PRS, number)
    assert (board.get(PRS, (i, "autoMergeRequest")) is None) == (number == 3147)
    board.set(PRS, (i, "body"), "Implements #3448")
    login = "app/homelab-agents-1234" if author == "worker" else ticks(author)[0]
    board.set(PRS, (i, "author", "login"), login)
    board.set(PRS, (i, "labels"), labelled(board, [] if labels == "none" else ticks(labels)))
    board.set(PRS, (i, "reviewDecision"), "" if decision == "empty" else ticks(decision)[0])
    recorded = World(WORLD)
    review = recorded.get(PRS, (at(recorded, PRS, 3901), "latestReviews", 0))
    board.set(PRS, (i, "latestReviews"), [] if reviews == "none" else [{**review, "state": s} for s in ticks(reviews)])
    board.set(PRS, (i, "mergeStateStatus"), ticks(merge_state)[0])
    set_checks(board, number, checks)
    if second != "none":
        assert numbers(second) == [3900]
        j = at(board, PRS, 3900)
        assert board.get(PRS, (j, "labels")) == [] and board.get(PRS, (j, "reviewDecision")) == "CHANGES_REQUESTED"
        board.set(PRS, (j, "body"), "Implements #3448")
    return board


def assert_who(run, expected_who: str) -> None:
    want = f"homelab issue-3887 parked-blocked {ticks(expected_who)[0]} goal/x"
    assert [x for x in run.stdout.splitlines() if x.startswith("homelab issue-3887 ")] == [want], run.stderr
    assert run.rc == 0, run.stderr


WAITING_LINE = f"hold transient queued-blocked {SLUG}#3887 waiting=#3448\n"


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(PR_WAIT_ARGS, PR_WAIT_ROWS)
def test_who_ends_a_wait_on_an_issue_with_a_pull_request(
    world, blocker, pull_request, author, labels, decision, reviews, merge_state, checks, other_pass_lines, ridden,
    second_pull_request, expected_who, tmp_path,
):
    with allure.step(f"Given {world}: #3448 with {blocker}, {pull_request} by {author}, labels {labels}, {decision}, reviews {reviews}"):
        assert world == BOTH and ridden in ("worker", "session", "no")
        board = waiting_on_a_pull_request(
            blocker, pull_request, author, labels, decision, reviews, merge_state, checks, second_pull_request
        )
        lines = WAITING_LINE
        if other_pass_lines != "none":
            lines += "".join(f"{line}\n" for line in ticks(other_pass_lines))
    with allure.step(f"And merge state {merge_state}, checks {checks}, lines {other_pass_lines}, ridden {ridden}"):
        run = classify(tmp_path, board, lines, [3448] if ridden == "worker" else [], [3448] if ridden == "session" else [])
    with allure.step(f"Then who = {expected_who}"):
        assert_who(run, expected_who)
        assert rules_reads(run) <= 1


@rule("SCAN-SIGNAL-CLASS")
@pytest.mark.parametrize(CHECK_ARGS, CHECK_ROWS)
def test_which_checks_a_pull_request_must_show(
    world, required_contexts, checks, reviews, expected_rules_reads, expected_who, tmp_path
):
    with allure.step(f"Given {world}: required contexts {required_contexts}, checks {checks}, reviews {reviews}"):
        assert world == BOTH
        board = waiting_on_a_pull_request(
            "`agent/review`", "#3901", "worker", "none", "`REVIEW_REQUIRED`", reviews, "`BLOCKED`", checks, "none"
        )
        [rule_at] = [i for i, r in enumerate(board.get(RULES_FILE, ())) if r["type"] == "required_status_checks"]
        where = (rule_at, "parameters", "required_status_checks")
        assert sorted(c["context"] for c in board.get(RULES_FILE, where)) == ["ci", *STATUSES]
        if required_contexts == "none":
            board.set(RULES_FILE, where, [])
        elif required_contexts == "the read fails":
            board.fault(RULES_FILE, "fail")
        else:
            assert required_contexts == "as recorded"
    run = classify(tmp_path, board, WAITING_LINE, [])
    with allure.step(f"Then rules reads = {expected_rules_reads}, who = {expected_who}"):
        assert_who(run, expected_who)
        assert rules_reads(run) == int(expected_rules_reads)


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
