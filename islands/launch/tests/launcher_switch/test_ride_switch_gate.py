"""Gate checks of the launcher switch-over cases — carry no rule() label."""

from __future__ import annotations

import ast
import json
import re
import sys

from ride_support import ISLAND, PAGE
from test_ride_report_cases import ROWS as REPORT_ROWS
from test_ride_select_cases import CLUSTER, IMPL, RUN
from test_ride_shadow_cases import ROWS as SHADOW_ROWS

from conftest import rule_pages
from launch.launcher_compare import FACTS, OLD_LABELS, OLD_VARIABLES

SCHEMA = ISLAND / "specs" / "launcher-switch.schema.json"
GLUE = ISLAND / "bin" / "launcher.sh"
REQUIREMENTS = ("LAUNCH-SWITCH-RIDE-SELECT", "LAUNCH-SWITCH-RIDE-SHADOW", "LAUNCH-SWITCH-RIDE-REPORT")


def test_every_page_row_has_a_case() -> None:
    assert (len(IMPL), len(RUN), len(CLUSTER), len(SHADOW_ROWS), len(REPORT_ROWS)) == (18, 2, 4, 46, 9)


def test_the_three_requirements_are_on_the_page_and_in_the_schema() -> None:
    assert all(rule_pages()[r] == "launcher-switch" for r in REQUIREMENTS)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert {r for reqs in schema["x-requirements"].values() for r in reqs} == set(REQUIREMENTS)
    for path in schema["x-requirements"]:
        assert path.removeprefix("/properties/") in schema["properties"], path
    text = PAGE.read_text(encoding="utf-8")
    for r in REQUIREMENTS:
        assert f"--8<-- \"{r}.md\"" in text


def test_the_facts_and_the_ruled_names_are_the_schema_s() -> None:
    shadow = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["shadow"]["properties"]
    assert shadow["facts"]["const"] == list(FACTS)
    ruled = shadow["ruled"]["const"]
    assert [x.split(" ")[0] for x in ruled["labels"]] == list(OLD_LABELS)
    assert [x.split(" ")[0] for x in ruled["env"]][:3] == list(OLD_VARIABLES)


def test_the_default_is_one_line_that_can_be_reverted() -> None:
    """`0` is what ships; `1` is the one-line revert, and it must not turn `ci` red."""
    text = GLUE.read_text(encoding="utf-8")
    assert re.findall(r"(?m)^LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=(.*)$", text) in (["0"], ["1"])


def test_the_glue_never_ends_or_re_options_its_caller() -> None:
    code = "\n".join(ln for ln in GLUE.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#"))
    for needle in ("exit ", "trap ", "set -", "set +", "shopt"):
        assert needle not in code, needle


def test_the_comparison_parses_at_python_3_11_and_imports_the_standard_library_and_the_island() -> None:
    path = ISLAND / "src" / "launch" / "launcher_compare.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 11))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert {a.name.split(".")[0] for a in node.names} <= set(sys.stdlib_module_names)
        elif isinstance(node, ast.ImportFrom):
            assert node.module.split(".")[0] in {*sys.stdlib_module_names, "launch"}
