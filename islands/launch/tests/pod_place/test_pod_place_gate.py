"""Gate checks of LAUNCH-PLACE-SIZE, -NODES and -DOCKER — carry no rule() label: every row has a case and every case a
row, the schema's paths carry their requirements, and the component keeps to what the page and #5211 pin: standard
library and the island only, Python 3.11's grammar, no environment variable, no call, no process ended."""

from __future__ import annotations

import ast
import json
import re
import sys

import pytest
from pod_place_rows import (
    DOCKER_ROWS,
    KMSG_ROWS,
    NODE_ROWS,
    PAGE,
    SIZE_ROWS,
    assert_row_per_case,
    missing_and_extra,
)

from conftest import ISLAND, SPECS
from launch.pod_place import pod_place

COMPONENT = ISLAND / "src" / "launch" / "pod_place.py"
SCHEMA = json.loads((SPECS / "pod-place.schema.json").read_text(encoding="utf-8"))


def _case_ids(test) -> set[str]:
    marks = [m for m in test.pytestmark if m.name == "parametrize"]
    return {p.id for p in marks[0].args[1]}


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    import test_pod_place_docker_cases as docker
    import test_pod_place_nodes_cases as nodes
    import test_pod_place_size_cases as size

    assert (len(SIZE_ROWS), len(NODE_ROWS), len(DOCKER_ROWS), len(KMSG_ROWS)) == (13, 15, 6, 2)
    assert_row_per_case(SIZE_ROWS, _case_ids(size.test_a_rides_class_and_what_it_asks_for))
    assert_row_per_case(NODE_ROWS, _case_ids(nodes.test_which_nodes_and_which_names_stay_home))
    assert_row_per_case(DOCKER_ROWS, _case_ids(docker.test_what_a_docker_ride_adds))
    assert_row_per_case(KMSG_ROWS, _case_ids(docker.test_what_the_kernel_log_reader_copies))


def test_a_row_without_a_case_and_a_case_without_a_row_are_found() -> None:
    row = next(iter(SIZE_ROWS.values()))
    assert missing_and_extra({**SIZE_ROWS, "nobody wrote a case": row}, set(SIZE_ROWS)) == ({"nobody wrote a case"}, set())
    assert missing_and_extra(SIZE_ROWS, {*SIZE_ROWS, "no such row"}) == (set(), {"no such row"})
    with pytest.raises(AssertionError, match="rows without a case"):
        assert_row_per_case({**SIZE_ROWS, "nobody wrote a case": row}, set(SIZE_ROWS))


def _node(path: str) -> dict:
    node = SCHEMA["properties"]
    for part in path.split(".")[:-1]:
        node = node[part]["properties"]
    return node[path.split(".")[-1]]


def test_every_path_of_the_interface_table_carries_its_requirement_in_the_schema() -> None:
    table = re.findall(r"^\| \[(LAUNCH-PLACE-[A-Z]+)\]\(#[a-z-]+\) \| (`[^|]+`) \| — \|$", PAGE.read_text(encoding="utf-8"), re.M)
    assert [r for r, _ in table] == ["LAUNCH-PLACE-SIZE", "LAUNCH-PLACE-NODES", "LAUNCH-PLACE-DOCKER"]
    for requirement, cell in table:
        for path in re.findall(r"`([^`]+)`", cell):
            assert requirement in _node(path)["x-requirements"], (requirement, path)


def test_the_component_imports_the_standard_library_and_the_island_only() -> None:
    tree = ast.parse(COMPONENT.read_text(encoding="utf-8"), feature_version=(3, 11))
    modules = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    modules |= {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert modules <= set(sys.stdlib_module_names) | {"launch"}, modules
    assert not modules & {"os", "subprocess", "socket", "urllib", "shutil"}


def test_the_component_reads_no_variable_makes_no_call_and_ends_no_process() -> None:
    tree = ast.parse(COMPONENT.read_text(encoding="utf-8"), feature_version=(3, 11))
    named = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not named & {"environ", "getenv", "exit", "_exit", "print", "open", "run", "Popen", "system", "input"}, named


def test_the_answer_is_the_same_whatever_is_read_from_the_environment(monkeypatch) -> None:
    before = pod_place("large", {"egress": {"enforce": True}}, "opencode", True, {}).schema()
    monkeypatch.setenv("AGENT_LARGE_RIDE_NODES", "other")
    monkeypatch.setenv("AGENT_DIND_IMAGE", "registry.invalid/x:1")
    monkeypatch.setenv("AGENT_MIRROR_DOCKER_IO", "http://other")
    assert pod_place("large", {"egress": {"enforce": True}}, "opencode", True, {}).schema() == before


def test_no_address_is_a_credential_and_a_memory_request_is_its_limit() -> None:
    for docker in (False, True):
        for size in ("standard", "large"):
            place = pod_place(size, None, "goose", docker)
            for resources in place.resources.values():
                assert resources["requests"]["memory"] == resources["limits"]["memory"]
            text = json.dumps(place.schema())
            for word in ("secretKeyRef", "OPENROUTER", "token", "password"):
                assert word not in text
