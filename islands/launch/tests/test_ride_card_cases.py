"""The labelled LAUNCH-CARD-FACTS cases of "The ride a dispatch's card is written for".

A row's `dispatch` cell is the default dispatch plus its changes; the component answers the ride and its card;
`ride?` is the ride's inputs that differ from the default ride's, and `card?` the card's parts for that ride.
Both are asserted, the card against the lines `card_facts.py` gives for the row's ride, not the component's.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import allure
import pytest

from conftest import rule
from gh_worlds import load_gh_world
from launch.arm import base_and_no_arm
from launch.card import HEADING
from launch.directive import Deferral
from launch.duplicate import open_prs_call
from launch.goal_walk import UNREADABLE_LINE, parent_call
from launch.ground_rules import UNAVAILABLE
from launch.ride_card import NOT_SET, Dispatch, ride_card
from page import table_under
from test_base_read_cases import PARSER
from test_card_cases import DEFAULT_RIDE, DEFAULT_RULES, card_of, ended
from test_card_facts_cases import inputs_of
from test_docker_daemon_cases import fp_conflict as _docker_fp
from test_goal_walk_chain_cases import answers_of
from test_ground_rules_cases import CASES as GROUND_CASES
from test_specs_process_cases import WHEEL, fp_conflict

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("The ride a dispatch's card is written for", page=CONTEXT)
D = "sha256:d0e86892e2ded179be6588904a20ed0131ce89669e536f4fddcd6fe990bea3f0"
Z = "sha256:" + "0" * 64
DEFAULT_DISPATCH = inputs_of(
    "docker_flag: not passed; claim_read: answers; fixer_docker: (not declared); docker_paths: (not declared); "
    "image_volumes: (not declared); egress_enforce: true; egress_profile: (not declared); mcp_endpoint: (not declared); specs_field: absent; extra_specs: (not declared); readme: —; pin: —; not_served: —; task: (not set); preflight: on; touches: —; reach: —; "
    "ref: —; declared: —; recipe: fix; no_arm_flag: —; work_branch: —; work_branch_pr: —; context_repos: none; round: —; rounds_max: 3; proxy_vars: (not set); harness: claude; model: m1; ground_rules_file: present; parent_reads: no parent")
REPO = "teststuffstash/homelab"
RULES_PATH = "agents/ground-rules.md"
TASK = re.compile(r"(?:issue-([0-9]+)|research-([0-9]+)-[a-z0-9-]+)")
TITLE = "Goal: a goal"
BODY = "## Acceptance\na"
MAJOR = "#3056 with its labels replaced by the one label major, not armed (auto_merge null)"
LISTED = {"#4226, as recorded: no label, auto-merge armed", MAJOR, "the list read fails", "none"}
# The default ride's list, in its order (the names `ride?` may use).
ORDER = ["docker", "docker_paths", "context_repos", "task", "preflight", "mcp_endpoint", "harness", "model",
         "base_image", "egress", "profile", "round", "rounds_max", "recipe", "base", "armed", "proxy_vars",
         "image_volumes", "ground_rules", "goal", "specs_process"]
PIN_PATH = "gateway/scripts/lib/snippets.sh"
LINK = ("[RULES.md @ v{v}](https://github.com/teststuffstash/allure-behavior-snippets/blob/v{v}/"
        "allure_behavior_snippets/process/RULES.md)\n")
DIGEST = "sha256:" + "a" * 64


def _specs_field(cell: str) -> dict[str, str] | None:
    return None if cell in ("absent", "—") else dict(re.findall(r"(\w+): ([^,{}]+)", cell))


def _extra_specs(cell: str) -> list[dict[str, str]]:
    if cell in ("(not declared)", "—"):
        return []
    return [dict(re.findall(r"(\w+): ([^,{}]+)", entry)) for entry in re.findall(r"\{[^{}]*\}", cell)]


def _read_file(cells: dict[str, str]):
    def read(path: str) -> str:
        if path == PIN_PATH and cells["pin"] != "—":
            if cells["pin"] == "no readable SNIPPETS_WHEEL=":
                raise FileNotFoundError(path)
            assert cells["pin"].startswith("v"), cells["pin"]
            return WHEEL.format(v=cells["pin"][1:])
        head, sep, tail = cells["readme"].partition(": ")
        if sep and head == path:
            return "# specs\n" if tail == "no link" else LINK.format(v=tail[1:])
        pytest.fail(f"a file was read that no cell states: {path}")
    return read


def _digests(text: str) -> str:
    return text.replace("sha256:D", D).replace("sha256:Z", Z)


def _launcher_vars(cells: dict[str, str]) -> dict[str, str]:
    """The launcher's variables as one set: `ROUNDS_MAX`, `AGENT_BASE_IMAGE` and `GROUND_RULES_FILE` beside the proxy variables."""
    out = {} if cells["rounds_max"] == "(not set)" else {"ROUNDS_MAX": cells["rounds_max"]}
    if cells.get("base_image", "(not set)") != "(not set)":
        out["AGENT_BASE_IMAGE"] = cells["base_image"]
    if cells["ground_rules_file"] != "(not set)":
        out["GROUND_RULES_FILE"] = RULES_PATH
    if cells["proxy_vars"] != "(not set)":
        for item in cells["proxy_vars"].split(", "):
            name, sep, value = item.partition("=")
            assert sep and name.startswith("AGENT_"), item
            out[name] = value
    return out


def _dispatch(cells: dict[str, str]) -> tuple[Dispatch, set[str], str]:
    def declared(name: str) -> str | None:
        return None if cells[name] in ("(not declared)", "—") else cells[name]

    fixer = None
    if cells["claim_read"] == "answers":
        fixer = {}
        enforce, profile = cells["egress_enforce"], cells["egress_profile"]
        assert profile in ("none", "python", "node", "(not declared)", "—"), f"egress_profile: {profile!r}"
        if enforce not in ("(not declared)", "—"):
            fixer.setdefault("egress", {})["enforce"] = json.loads(enforce)
        if profile not in ("(not declared)", "—"):
            fixer.setdefault("egress", {})["profile"] = profile
        if cells["fixer_docker"] != "(not declared)":
            fixer["docker"] = json.loads(cells["fixer_docker"])
        if cells["docker_paths"] != "(not declared)":
            fixer["dockerPaths"] = json.loads(cells["docker_paths"])
        if cells["image_volumes"] != "(not declared)":
            fixer["imageVolumes"] = json.loads(_digests(cells["image_volumes"]))
    else:
        assert cells["claim_read"] == "fails"
        assert cells["egress_enforce"] == "—" and cells["egress_profile"] == "—" and cells["mcp_endpoint"] == "—"
        assert cells["specs_field"] == "—" and cells["extra_specs"] == "—"
    mcp = None if cells["mcp_endpoint"] in ("(not declared)", "—") else json.loads(cells["mcp_endpoint"])
    not_served = set() if cells["not_served"] == "—" else set(_digests(cells["not_served"]).split(", "))
    dispatch = Dispatch(
        docker_flag=cells["docker_flag"] == "passed",
        fixer=fixer,
        mcp_endpoint=mcp,
        task="" if cells["task"] == "(not set)" else cells["task"],
        preflight=cells["preflight"] == "on",
        touches=declared("touches"),
        ref=declared("ref"),
        declared="" if cells["declared"] == "—" else cells["declared"],
        recipe=cells["recipe"],
        no_arm_flag=cells["no_arm_flag"] == "passed",
        work_branch="" if cells["work_branch"] == "—" else cells["work_branch"],
        specs=_specs_field(cells["specs_field"]),
        extra_specs=_extra_specs(cells["extra_specs"]),
        context_repos=[] if cells["context_repos"] == "none" else cells["context_repos"].split(", "),
        round=1 if cells["round"] == "—" else cells["round"],
        launcher_vars=_launcher_vars(cells),
    )
    base_image = cells.get("base_image", "(not set)")
    assert base_image == "(not set)" or ":" in base_image.rsplit("/", 1)[-1], f"base_image: {base_image!r}"
    return dispatch, not_served, cells["reach"], base_image


def _parent_answers(cells: dict[str, str]) -> tuple[list, list[str]]:
    """The parent reads the row states and the calls the walk must make; none when the task names no issue."""
    m = TASK.fullmatch("" if cells["task"] == "(not set)" else cells["task"])
    if m is None:
        return [], []
    n = int(m.group(1) or m.group(2))
    answers = answers_of(cells["parent_reads"])
    for a in answers:
        if isinstance(a, dict):
            a["title"] = TITLE
            a["body"] = a["body"].removesuffix("x\n") + BODY  # each issue of `answers_of` names its own repo
    calls: list[str] = []
    at = n
    for a in answers:
        calls.append(parent_call(REPO, at))
        if isinstance(a, dict):
            at = a["number"]
    return answers, calls


@pytest.mark.parametrize("row", [pytest.param(r, marks=rule("LAUNCH-CARD-FACTS"), id=r.id) for r in ROWS])
def test_the_ride_a_dispatchs_card_is_written_for(row) -> None:
    allure.dynamic.title(row.id)
    allure.dynamic.parameter("world", row["world"])
    cells = {**DEFAULT_DISPATCH, **({} if row["dispatch"] == "—" else inputs_of(row["dispatch"]))}
    dispatch, not_served, reach, base_image = _dispatch(cells)
    asked: list[str] = []
    pr_cell = cells["work_branch_pr"]
    if row["world"] == "homelab-open-prs":
        assert pr_cell in LISTED, f"work_branch_pr not in the Legend: {pr_cell!r}"
    world = load_gh_world(row["world"]) if row["world"] == "homelab-open-prs" else None
    calls: list[str] = []

    def read(call: str):
        calls.append(call)
        assert world is not None and call == open_prs_call(REPO)
        if pr_cell == "the list read fails":
            raise RuntimeError("boom")
        answer = world.answer(call)
        if pr_cell == MAJOR:
            answer = copy.deepcopy(answer)
            (pr,) = [p for p in answer if p["number"] == 3056]
            pr["labels"] = [{"name": "major"}]
        return answer

    def served(reference: str) -> bool:
        asked.append(reference)
        return reference not in not_served

    docker_entries = ", ".join(json.loads(cells["docker_paths"])) if cells["docker_paths"] not in (
        "(not declared)", "—") else None

    def reaches(touches: str, paths: str) -> bool:
        if paths == docker_entries:  # the Docker reach: the row's `reach` cell is checked against the scan's
            assert reach != "—"
            assert _docker_fp(touches, paths) == (reach == "reaches")
            return reach == "reaches"
        return fp_conflict(touches, paths)  # a spec-root reach: the scan's own predicate decides, in place

    answers, want_calls = _parent_answers(cells)
    remaining = list(answers)
    parent_calls: list[str] = []

    def read_parent(call: str):
        parent_calls.append(call)
        if not remaining:
            pytest.fail(f"a parent read the row does not state: {call}")
        a = remaining.pop(0)
        if a == "the read fails":
            raise RuntimeError("the read fails")
        return a

    rule_reads: list[str] = []
    state = cells["ground_rules_file"]

    def read_rules(path: str) -> bytes:
        rule_reads.append(path)
        assert state != "(not set)"
        if state == "absent":
            raise FileNotFoundError(path)
        if state == "unreadable (read refused)":
            raise PermissionError(path)
        return b"" if state == "zero bytes" else DEFAULT_RULES.encode()

    admission = {"GW_HARNESS": cells["harness"], "GW_MODEL": cells["model"], "GW_WIRE_MODEL": "unused"}
    with allure.step("when the dispatch's ride and card are derived"):
        result = ride_card(dispatch, admission, reaches, served, read_parent, read_rules, str(PARSER), read,
                           _read_file(cells), lambda image: DIGEST)

    with allure.step("then the parent reads made are the ones the row states, each once"):
        assert parent_calls == want_calls
    if row["ride?"] == "no card: the dispatch defers":
        assert row["card?"] == row["ride?"]
        failed = parent_calls[-1]
        assert result == Deferral(0, UNREADABLE_LINE.format(call=failed))
        return
    assert not isinstance(result, Deferral)

    want = {} if row["ride?"] == "—" else inputs_of(_digests(row["ride?"]))
    with allure.step("then the ride differs from the default ride in the row's inputs, in the default's order"):
        default_inputs = {**DEFAULT_RIDE, "docker_paths": None}
        differs = {k: result.ride[k] for k in ORDER if k in result.ride and default_inputs.get(k) != result.ride[k]}
        assert list(differs) == list(want)
        assert differs == want

    ground = UNAVAILABLE if "ground_rules" in want else DEFAULT_RULES
    inputs = {k: v for k, v in {**DEFAULT_RIDE, **want}.items() if k not in ("ground_rules", "goal")}
    _, texts = card_of(inputs, ground, "goal" in want, want.get("specs_process", ""))
    expected = HEADING + "\n\n" + "".join(
        ended(texts[name]) for name in row["card?"].split(" + ") if name != "heading")
    with allure.step("then the card is the row's parts, each ended by one line break"):
        assert result.card == expected
        assert result.card.endswith("\n") and not result.card.endswith("\n\n")

    template = GROUND_CASES["env-card-ground-rules/missing"]["stderr?"]
    path = NOT_SET if state == "(not set)" else RULES_PATH
    with allure.step("then the answer carries the ground-rules line the row's file state gives, and the file is read once"):
        assert result.stderr == (None if state == "present" else template.replace("<path>", path))
        assert rule_reads == ([] if state == "(not set)" else [RULES_PATH])

    # the list is read once for a row whose arming it can change, never otherwise
    no_read = dispatch.work_branch == "" or base_and_no_arm(
        dispatch.ref, dispatch.declared, dispatch.recipe, dispatch.no_arm_flag)[1] != ""
    with allure.step("then the open-PR list is read only when it can change the arming"):
        assert calls == ([] if no_read else [open_prs_call(REPO)])
