"""Gate checks of LAUNCH-SETUP-TOOLS, -REPORT and -DISK — carry no rule() label: every row has a case and every
case a row; no value the function answers is a credential; the component imports the standard library and the island
only, parses at Python 3.11's grammar, reads no environment variable and ends no process."""

from __future__ import annotations

import ast
import sys

import pytest
from pod_setup_rows import (
    CLONE_ROWS,
    MOUNT_ROWS,
    NOW,
    PROCESS_IMAGE,
    PYTHON_ROWS,
    RUNS_ROWS,
    TOOLS_ROWS,
    WHO_ROWS,
    assert_row_per_case,
    case_ids,
    inputs,
    missing_and_extra,
    run,
)

from conftest import ISLAND
from launch.pod_setup import pod_setup

SOURCE = ISLAND / "src" / "launch" / "pod_setup.py"
TRANSCRIPT_KEYS = {"AGENT_TS_ACCESS_KEY_ID": "writer_access_key_id", "AGENT_TS_SECRET_ACCESS_KEY": "writer_secret_access_key"}


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    import test_pod_setup_disk_cases as disk
    import test_pod_setup_report_cases as report
    import test_pod_setup_tools_cases as tools

    assert (len(TOOLS_ROWS), len(PYTHON_ROWS), len(WHO_ROWS), len(RUNS_ROWS), len(MOUNT_ROWS), len(CLONE_ROWS)) == (22, 4, 11, 4, 7, 2)
    assert_row_per_case(TOOLS_ROWS, case_ids(tools.test_what_every_ride_has))
    assert_row_per_case(PYTHON_ROWS, case_ids(tools.test_the_python_package_index))
    assert_row_per_case(WHO_ROWS, case_ids(report.test_who_the_ride_says_it_is))
    assert_row_per_case(RUNS_ROWS, case_ids(report.test_what_the_ride_says_it_runs_on))
    assert_row_per_case(MOUNT_ROWS, case_ids(disk.test_what_the_pod_mounts))
    assert_row_per_case(CLONE_ROWS, case_ids(disk.test_which_repos_are_cloned))


def test_a_row_without_a_case_and_a_case_without_a_row_are_found() -> None:
    row = next(iter(CLONE_ROWS.values()))
    assert missing_and_extra({**CLONE_ROWS, "nobody wrote a case": row}, set(CLONE_ROWS)) == ({"nobody wrote a case"}, set())
    assert missing_and_extra(CLONE_ROWS, {*CLONE_ROWS, "no such row"}) == (set(), {"no such row"})
    with pytest.raises(AssertionError, match="rows without a case"):
        assert_row_per_case({**CLONE_ROWS, "nobody wrote a case": row}, set(CLONE_ROWS))
    with pytest.raises(AssertionError, match="cases without a row"):
        assert_row_per_case(CLONE_ROWS, {*CLONE_ROWS, "no such row"})


def _setups():
    yield run(inputs())
    yield run(inputs(egress_profile="python", images=[("a", "/corpus/a", "ghcr.io/teststuffstash/a@sha256:" + "c" * 64, "mounted")],
                     process_image=PROCESS_IMAGE, bundle="configmap"), uv=True, served=True)
    yield run(inputs(harness="opencode", rail="opencode", model="opencode-go/m", flags=[*inputs().flags, "--work-branch", "fix/x"], no_arm=True))


@pytest.mark.parametrize("setup", list(_setups()), ids=["plain", "python with every mount", "opencode"])
def test_no_value_is_a_credential(setup) -> None:
    """The two transcript keys are references to the Secret `agent-transcripts-s3`; every other variable is a plain
    value or the node's own name, and no plain value looks like a token."""
    for name, value in setup.env().items():
        if name in TRANSCRIPT_KEYS:
            assert value == {"valueFrom": {"secretKeyRef": {"name": "agent-transcripts-s3", "key": TRANSCRIPT_KEYS[name], "optional": True}}}
        elif name == "NODE_NAME":
            assert value == {"valueFrom": {"fieldRef": {"fieldPath": "spec.nodeName"}}}
        else:
            assert isinstance(value, str), (name, value)
            for word in ("secretKeyRef", "gws_", "sk-", "ref:", "token", "Bearer"):
                assert word not in value, (name, word)
    assert not {"OPENROUTER_API_KEY", "OPENROUTER_HOST", "OPENROUTER_KEY_HASH", "AGENT_REPORT_URL", "AGENT_SESSION_KEY"} & set(setup.env())
    assert "secretKeyRef" not in repr(setup.volumes) + repr(setup.annotations) + setup.clones


def test_a_variable_that_is_a_secret_reference_other_than_the_two_is_found() -> None:
    """The check above bites: an entry of any other name, with a reference, would fail it."""
    setup = run(inputs())
    forged = {**setup.env(), "SOME_TOKEN": {"valueFrom": {"secretKeyRef": {"name": "x", "key": "y"}}}}
    stray = [n for n, v in forged.items() if isinstance(v, dict) and n not in (*TRANSCRIPT_KEYS, "NODE_NAME")]
    assert stray == ["SOME_TOKEN"]


def test_the_component_imports_the_standard_library_and_the_island_only() -> None:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"), feature_version=(3, 11))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            roots.add((node.module or "").split(".")[0])
    assert roots <= set(sys.stdlib_module_names) | {"launch"}, roots


def test_the_component_reads_no_environment_variable_and_ends_no_process() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    tree = ast.parse(text, feature_version=(3, 11))
    attrs = {(n.value.id, n.attr) for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not {a for a in attrs if a[0] == "os" or a in {("sys", "exit"), ("sys", "argv")}}, attrs
    assert not {"environ", "getenv", "exit", "_exit", "input", "open", "print", "subprocess"} & names
    assert "os" not in names


def test_the_clock_is_read_once_and_the_reads_are_the_callers() -> None:
    clock, claims, asked = [], [], []

    def read_clock():
        clock.append(1)
        return NOW

    pod_setup(inputs(), lambda ns: claims.append(ns) or False, lambda image: asked.append(image) or None, read_clock)
    assert (len(clock), claims, asked) == (1, ["homelab"], ["ghcr.io/teststuffstash/homelab/devbox-cache:latest"])


def test_a_refused_flag_list_is_an_error_not_an_exit() -> None:
    with pytest.raises(ValueError, match="unknown arg"):
        run(inputs(flags=["--no-such-flag"]))
