"""Gate checks of LAUNCH-BUNDLE-RUN — carry no rule() label."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import jsonschema
from bundle_run_rows import (
    AFTER_ROWS,
    BUNDLE,
    COMMAND_ROWS,
    CREATE_ROWS,
    NAMESPACE,
    NOW,
    POD,
    World,
    assert_row_per_case,
    case_ids,
)

from conftest import SPECS
from launch.bundle_run import BundleRun

SRC = Path(__file__).resolve().parents[2] / "src" / "launch" / "bundle_run.py"
SCHEMA = json.loads((SPECS / "bundle-run.schema.json").read_text(encoding="utf-8"))


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    import test_bundle_run_cases as cases

    assert (len(CREATE_ROWS), len(COMMAND_ROWS), len(AFTER_ROWS)) == (11, 2, 9)
    assert_row_per_case(CREATE_ROWS, case_ids(cases.test_what_the_create_meets))
    assert_row_per_case(COMMAND_ROWS, case_ids(cases.test_what_the_command_writes))
    assert_row_per_case(AFTER_ROWS, case_ids(cases.test_what_becomes_of_the_configmap))


def test_what_the_component_answers_passes_the_schema() -> None:
    props = SCHEMA["properties"]
    for creates in (["ok"], ["forbidden"]):
        created = BundleRun(World(creates), lambda: NOW).create(NAMESPACE, POD, BUNDLE)
        jsonschema.validate(created.configmap, props["configmap"])
        jsonschema.validate(created.mode, props["mode"])
        jsonschema.validate(created.command_text, props["command_text"])
        for line in created.lines:
            jsonschema.validate(line, props["lines"]["items"])


def test_the_schema_names_the_requirement_on_every_path() -> None:
    assert set(SCHEMA["x-requirements"]) == {f"/properties/{p}" for p in SCHEMA["properties"]}
    assert all(v == ["LAUNCH-BUNDLE-RUN"] for v in SCHEMA["x-requirements"].values())


def test_the_component_imports_the_standard_library_and_the_island_only() -> None:
    import sys

    tree = ast.parse(SRC.read_text(encoding="utf-8"), feature_version=(3, 11))
    mods = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    mods |= {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert mods <= set(sys.stdlib_module_names) | {"launch"}, mods


def test_the_component_reads_no_environment_and_ends_no_process() -> None:
    text = SRC.read_text(encoding="utf-8")
    assert not re.search(r"os\.environ|getenv|sys\.exit|SystemExit|\bexit\(|time\.time|datetime\.now|print\(", text)


def test_the_mode_and_the_index_are_deliverys() -> None:
    text = SRC.read_text(encoding="utf-8")
    assert "deliver(" in text and "ARGV_FILES" not in text and "MISSING" not in text
