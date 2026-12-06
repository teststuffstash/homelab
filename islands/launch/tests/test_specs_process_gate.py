"""Gate check of the specs-process cases — carries no rule() label."""

from __future__ import annotations

import pytest

import test_specs_process_extra_cases as extra
from launch.specs_process import SpecsProcess, specs_process
from page import table_under
from test_specs_process_cases import CASES, CONTEXT, DIGEST, ROWS, WHEEL, fp_conflict

PAIR = {"root": "gateway/specs", "tests": "gateway/tests"}
LAUNCH = [{"root": "islands/launch/specs"}]
LINK_V069 = extra.LINK.format(v="0.6.9")


def _fails(*_args):
    pytest.fail("called though it must not be")


def test_every_specs_process_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 5
    assert set(CASES) == {r.id for r in ROWS}


def test_every_further_root_row_has_a_case_and_every_case_a_row() -> None:
    rows = table_under("A further root", page=CONTEXT)
    assert len(rows) == 8
    params = extra.test_specs_process_extra.pytestmark[0].args[1]
    assert [p.id for p in params] == [r.id for r in rows]
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(r["world"] == "launcher-vars" for r in rows)


def test_unreadable_readme_falls_back_to_the_pin() -> None:
    def read(path: str) -> str:
        if path == "islands/launch/specs/README.md":
            raise PermissionError(path)
        assert path == "gateway/scripts/lib/snippets.sh", path
        return WHEEL.format(v="0.6.5")

    got = specs_process(PAIR, "islands/launch/specs/x.md", fp_conflict, read, lambda image: DIGEST, LAUNCH)
    assert got == SpecsProcess("mounted", f"{extra.IMAGE}:v0.6.5@{DIGEST}")


def test_unpublished_readme_version_is_unmounted() -> None:
    got = specs_process(None, "islands/launch/specs/x.md", fp_conflict, lambda path: LINK_V069,
                        lambda image: None, LAUNCH)
    assert got == SpecsProcess("unmounted")


def test_no_extra_specs_argument_answers_as_before() -> None:
    assert specs_process(None, "islands/launch/specs/x.md", fp_conflict, _fails, _fails) == SpecsProcess("")


def test_an_entry_without_tests_has_no_tests_root() -> None:
    got = specs_process(None, "islands/launch/tests/test_x.py", fp_conflict, _fails, _fails, LAUNCH)
    assert got == SpecsProcess("")
