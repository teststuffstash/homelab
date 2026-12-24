"""Gate checks of LAUNCH-POD-IDENTITY — carry no rule() label."""

from __future__ import annotations

import pytest
from pod_identity_rows import FIELD_ROWS, GATE_ROWS, assert_row_per_case, missing_and_extra
from test_pod_identity_gate_cases import run_row

from launch.launcher_admission import Admitted, LauncherAdmission
from launch.pod_identity import deadline_seconds, pod_identity
from worlds import load_stack_world


def _case_ids(test) -> set[str]:
    marks = [m for m in test.pytestmark if m.name == "parametrize"]
    return {p.id for p in marks[0].args[1]}


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    import test_pod_identity_fields_cases as fields
    import test_pod_identity_gate_cases as gate

    assert len(FIELD_ROWS) == 10 and len(GATE_ROWS) == 13
    assert_row_per_case(FIELD_ROWS, _case_ids(fields.test_pod_name_and_fields))
    assert_row_per_case(GATE_ROWS, _case_ids(gate.test_create_gate))


def test_a_row_without_a_case_and_a_case_without_a_row_are_found() -> None:
    row = next(iter(GATE_ROWS.values()))
    rows = {**GATE_ROWS, "a row nobody wrote a case for": row}
    assert missing_and_extra(rows, set(GATE_ROWS)) == ({"a row nobody wrote a case for"}, set())
    with pytest.raises(AssertionError, match="rows without a case"):
        assert_row_per_case(rows, set(GATE_ROWS))
    with pytest.raises(AssertionError, match="cases without a row"):
        assert_row_per_case(GATE_ROWS, set(GATE_ROWS) | {"a case nobody wrote a row for"})


def test_the_pod_is_the_pod_the_admission_bound() -> None:
    stack = load_stack_world("stack-platform").get("row")
    admitted = LauncherAdmission(lambda r: None, lambda p: "tok", lambda s: "m", clock=lambda: "010203").admit(
        {}, stack, "homelab", "issue-7", round="2", run="x")
    assert isinstance(admitted, Admitted)
    pod = pod_identity(admitted, "s-9", "standard")
    assert f"{pod.namespace}/{pod.service_account}/{pod.name}" == admitted.bind
    clock = LauncherAdmission(lambda r: None, lambda p: "tok", lambda s: "m", clock=lambda: "010203").admit(
        {}, stack, "homelab", "retro-1", run="x")
    assert pod_identity(clock, "s-9", "large").name == "agent-homelab-010203"


@pytest.mark.parametrize("value", ["٣", "+5", " 5", "5\n", "1.5", "-1", "00", "0"])
def test_a_deadline_that_is_not_digits_of_one_or_more_is_not_set(value) -> None:
    assert deadline_seconds(value) == 14400


def test_a_clock_named_ride_is_not_read_first() -> None:
    row = GATE_ROWS["a ride named by the clock starts at the create"]
    _result, fake = run_row(row)
    assert [argv[3] for argv, _ in fake.calls] == ["create"]
