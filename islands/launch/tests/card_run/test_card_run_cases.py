"""LAUNCH-CARD-RUN: the 27 rows of the page's four tables — one case per row, each starting the command as a
process. `gh` is a stand-in on PATH (the recorded worlds, or the row's own answer); the registry is a stand-in
server on 127.0.0.1; no case reaches a live address and none sees a token in its output or on a `gh` argv.
"""

from __future__ import annotations

import json
import re

import allure
import pytest
from card_run_support import (
    CLAIMS,
    FOOTPRINT,
    PARSER,
    SCHEMA,
    SECRET,
    R,
    Result,
    argv_cell,
    calls_cell,
    issue_json,
    rows,
    run_card,
    world_answers,
)

from conftest import rule
from launch.card import HEADING, SPEC_PROCESS_MOUNTED, SPEC_PROCESS_UNMOUNTED
from launch.card_facts import (
    BASE_ARMED,
    BASE_NOT_ARMED,
    DOCKER_NO,
    DOCKER_YES,
    EGRESS_MONITORED,
    ISSUE_CONTEXT,
    egress_line,
    round_line,
)
from launch.goal_card import FIRST_LINE

WHICH = rows("Which card a run writes")
NONE = rows("When a run gives no card")
SAYS = rows("What gh's output says")
VOLUMES = rows("A claim's image volumes")


def _block(cell: str) -> str:
    if cell == "a block with the unknown key Nope: x":
        return "---\nNope: x\n---\n\nFix it.\n"
    if cell == "no block":
        return "Fix it.\n"
    keys = cell.split("; ")
    assert all(re.fullmatch(r"[A-Za-z]+: .+", k) for k in keys), cell
    return "---\n" + "\n".join(keys) + "\n---\n\nFix it.\n"


def _task_number(argv: list[str]) -> int | None:
    if "--task" not in argv:
        return None
    m = re.fullmatch(r"(?:issue-([0-9]+)|research-([0-9]+)-[a-z0-9-]+)", argv[argv.index("--task") + 1])
    return int(m.group(1) or m.group(2)) if m else None


def _no_secret(result: Result) -> None:
    assert SECRET not in result.streams
    assert all(SECRET not in part for part in (v for _, v in result.records))
    assert all(SECRET not in word for entry in result.asked for word in entry)


def _no_writes(result: Result) -> None:
    assert all(entry[:3] == ["api", "--include", entry[2]] and len(entry) == 3 for entry in result.asked)
    assert all(call.startswith("/repos/") for call in result.calls)


def _check_card(card: str, facts: str) -> None:
    got = {}
    for part in facts.split("; "):
        key = "issue context" if part.startswith("issue context ") else part.split(" ", 1)[0]
        got[key] = part.removeprefix(key + " ")
    assert card.startswith(HEADING + "\n\n")
    checks = {
        "docker": lambda v: (DOCKER_YES if v == "yes" else DOCKER_NO) in card,
        "egress": lambda v: (EGRESS_MONITORED if v == "monitored" else egress_line(True, v.split(", ")[1])) in card,
        "process": lambda v: (SPEC_PROCESS_MOUNTED in card) if v == "mounted" else (
            SPEC_PROCESS_MOUNTED not in card and SPEC_PROCESS_UNMOUNTED not in card),
        "mcp": lambda v: ("Feedback tool: available" in card) == (v == "yes"),
        "round": lambda v: round_line(int(v), None) in card,
    }
    assert checks["docker"](got["docker"])
    assert checks["egress"](got["egress"])
    assert checks["process"](got["process"])
    assert checks["mcp"](got["mcp"])
    assert checks["round"](got["round"])
    assert (ISSUE_CONTEXT in card) == (got["issue context"] == "yes")
    base = got["base"]
    if base == "master":
        assert "Base branch:" not in card
    else:
        name, _, arming = base.partition(", ")
        assert ((BASE_ARMED if arming == "armed" else BASE_NOT_ARMED).replace("<base>", name)) in card
    goal = got["goal"]
    if goal == "none":
        assert FIRST_LINE not in card
    else:
        assert FIRST_LINE in card and "  > " + goal + " — " in card


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-RUN"), id=r.id) for r in WHICH])
def test_which_card_a_run_writes(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    argv, env = argv_cell(row["argv"])
    answers = world_answers(row["world"])
    n = _task_number(argv)
    if row["issue"] != "—":
        answers[R + f"/issues/{n}"] = {"status": 200, "body": issue_json(n, _block(row["issue"])), "exit": 0}
    claims = None if row["claims"] == "none" else CLAIMS[row["claims"]]
    with allure.step(f"when the command is started with {row['argv']} and the claims {row['claims']}"):
        result = run_card(argv, answers, claims, env_extra=env)
    with allure.step("then the answer is a card, every read is one the row states, and no token shows"):
        assert result.outcome == "card", result.records
        assert result.card is not None
        assert result.lines == []
        assert result.unanswered == []
        assert result.calls == calls_cell(row["calls?"])
        _no_secret(result)
        _no_writes(result)
    with allure.step(f"then the card tells: {row['card?']}"):
        _check_card(result.card, row["card?"])


def _volume_line(key: str) -> str:
    schema = json.loads((SCHEMA.parent / "context.schema.json").read_text(encoding="utf-8"))
    (volumes,) = _values(schema, "image_volumes", key)
    entry = CLAIMS["C3"]["items"][0]["spec"]["repos"][0]["fixer"]["imageVolumes"][0]
    for name in ("name", "mountPath", "reference"):
        volumes = volumes.replace(f"<{name}>", entry[name])
    return volumes


def _values(node, name: str, key: str) -> list[str]:
    if not isinstance(node, dict):
        return []
    own = [node[name][key]] if isinstance(node.get(name), dict) and key in node[name] else []
    return own + [v for child in node.values() for v in _values(child, name, key)]


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-RUN"), id=r.id) for r in VOLUMES])
def test_a_claims_image_volumes(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    argv, env = argv_cell(row["argv"])
    with allure.step(f"when the command is started with {row['argv']} and the LAN registry answers {row['manifest']}"):
        result = run_card(argv, {}, CLAIMS[row["claims"]], env_extra=env, lan_manifest=int(row["manifest"]))
    with allure.step(f"then the card has the {row['volume_line?']} of the entry, and gh is asked for nothing"):
        assert result.outcome == "card", result.records
        assert _volume_line(row["volume_line?"]) in result.card.splitlines()
        assert result.asked == []
        assert len(result.lan_seen) == 1 and result.registry_seen == []
        assert row["lines?"] == "none"
        assert result.lines == []


def _files(cell: str) -> tuple[str, str]:
    if cell == "both":
        return str(PARSER), str(FOOTPRINT)
    if cell == "no parser at /none":
        return "/none", str(FOOTPRINT)
    assert cell == "no predicate at /none"
    return str(PARSER), "/none"


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-RUN"), id=r.id) for r in NONE])
def test_when_a_run_gives_no_card(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    argv, env = argv_cell(row["argv"])
    parser, footprint = _files(row["files"])
    answers: dict[str, dict] = {}
    n = _task_number(argv)
    issue = row["issue"]
    if issue == "the read answers 503":
        answers[R + f"/issues/{n}"] = {"status": 503, "body": "{}", "exit": 1}
    elif issue != "—":
        answers[R + f"/issues/{n}"] = {"status": 200, "body": issue_json(n, _block(issue)), "exit": 0}
    if row["parent"] != "—":
        answers[R + f"/issues/{n}/parent"] = {"status": int(row["parent"]), "body": "{}", "exit": 1}
    with allure.step(f"when the command is started with {row['argv']} and the claims {row['claims']}"):
        result = run_card(argv, answers, CLAIMS[row["claims"]], env_extra=env, parser=parser, footprint=footprint)
    with allure.step("then OUTCOME is no-card, with no CARD and the one LINE the row states"):
        assert result.outcome == "no-card"
        assert result.card is None
        assert result.lines == [row["line?"]]
        assert [k for k, _ in result.records] == ["LINE", "OUTCOME"]
    with allure.step("then the reads made are the ones the row states"):
        assert result.unanswered == []
        assert result.calls == calls_cell(row["calls?"])
        _no_secret(result)


_CALL = re.compile(r"(\d{3}), (.*), exit ([0-9])")


def _gh_answer(cell: str, n: int) -> dict | None:
    if cell == "—":
        return None
    if cell.startswith("nothing"):
        return {"status": None, "body": "", "exit": int(cell[-1])}
    m = _CALL.fullmatch(cell)
    assert m, cell
    status, body, code = int(m.group(1)), m.group(2), int(m.group(3))
    if body == "an issue":
        body = issue_json(n, "Fix it.\n")
    elif body == "an issue whose body is null":
        body = issue_json(n, None)
    return {"status": status, "body": body, "exit": code}


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-RUN"), id=r.id) for r in SAYS])
def test_what_ghs_output_says(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    argv = ["homelab", "--task", "issue-4300", "--recipe", ".agents/fix.yaml"]
    answers = {}
    issue = _gh_answer(row["issue call"], 4300)
    parent = _gh_answer(row["parent call"], 4300)
    answers[R + "/issues/4300"] = issue
    if parent is not None:
        answers[R + "/issues/4300/parent"] = parent
    with allure.step(f"when gh prints {row['issue call']} for the issue and {row['parent call']} for its parent"):
        result = run_card(argv, answers, CLAIMS["C1"])
    with allure.step(f"then OUTCOME is {row['outcome?']}"):
        assert result.outcome == row["outcome?"]
        assert (result.card is not None) == (row["outcome?"] == "card")
        assert result.unanswered == []
        want = [R + "/issues/4300"] + ([] if parent is None else [R + "/issues/4300/parent"])
        assert result.calls == want
        _no_secret(result)

