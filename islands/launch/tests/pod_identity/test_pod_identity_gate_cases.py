"""The 16 rows of LAUNCH-POD-IDENTITY "The create gate" — one case per row, id = the row's description.

The row's cells are read from the page at collection. `kubectl` is injected: the fake answers each
call from the row's cells, records it, and refuses a call the row says is not made. A case asserts the
calls in order, the exit code, the lines and what becomes of the context bundle.
"""

from __future__ import annotations

import allure
import pytest
from pod_identity_rows import GATE_ROWS

from conftest import rule
from launch.pod_gate import GateResult, Kubectl, PodGate

NAMESPACE = "homelab"
MANIFEST = "kind: Pod\n"


def _pod(cell: str) -> tuple[str, str]:
    """(pod name, task) of the row's `pod` cell."""
    if cell == "120000":
        return "agent-homelab-120000", "retro-3"
    assert cell == "issue-42-r1"
    return "agent-homelab-issue-42-r1", "issue-42"


def _read(cell: str) -> Kubectl:
    if cell == "fails":
        return Kubectl(1, "", "the read failed")
    return Kubectl(0, "" if cell == "none" else cell)


def _create(cell: str) -> Kubectl:
    if cell == "ok":
        return Kubectl(0)
    if cell == "fails with no text":
        return Kubectl(1)
    assert cell.startswith("fails: ")
    return Kubectl(1, "", "".join(f"{line}\n" for line in cell.removeprefix("fails: ").split(" + ")))


class Fake:
    """Answers `get`, `delete` and `create` from the row, and records every call."""

    def __init__(self, row) -> None:
        self.reads = [_read(row[c]) for c in ("first read", "second read") if row[c] != "—"]
        self.delete = None if row["delete"] == "—" else Kubectl(0 if row["delete"] == "ok" else 1, "", "")
        create = row["create"]
        self.create = None if create == "—" else _create(create)
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv, stdin):
        self.calls.append((list(argv), stdin))
        verb = argv[3]
        if verb == "get":
            assert self.reads, "a read the row does not make"
            return self.reads.pop(0)
        answer = {"delete": self.delete, "create": self.create}[verb]
        assert answer is not None, f"a {verb} the row does not make"
        return answer


def run_row(row) -> tuple[GateResult, Fake]:
    name, task = _pod(row["pod"])
    fake = Fake(row)
    return PodGate(fake).create(NAMESPACE, name, task, MANIFEST), fake


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-IDENTITY"), id=i) for i in GATE_ROWS])
def test_create_gate(case_id: str) -> None:
    row = GATE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    name, _task = _pod(row["pod"])
    with allure.step(f"given pod {NAMESPACE}/{name}; first read {row['first read']}, delete {row['delete']}, "
                     f"create {row['create']}, second read {row['second read']}"):
        result, fake = run_row(row)
    with allure.step(f"then the calls are {row['calls?']}"):
        assert [argv[3] for argv, _ in fake.calls] == row["calls?"].split(", ")
        for argv, stdin in fake.calls:
            assert argv[:3] == ["kubectl", "-n", NAMESPACE] and "apply" not in argv
            if argv[3] == "create":
                assert argv[4:] == ["-f", "-"] and stdin == MANIFEST
            else:
                assert stdin is None and argv[4:6] == ["pod", name]
            if argv[3] == "get":
                assert argv[6:] == ["--ignore-not-found", "-o", "jsonpath={.status.phase}"]
            if argv[3] == "delete":
                assert argv[6:] == ["--ignore-not-found"]
    with allure.step(f"then the exit is {row['rc?']}"):
        assert result.rc == int(row["rc?"])
    with allure.step(f"then the lines are {row['lines?']}"):
        assert list(result.lines) == ([] if row["lines?"] == "none" else [row["lines?"]])
    with allure.step(f"then the bundle {row['bundle?']}"):
        assert result.bundle == (None if row["bundle?"] == "—" else row["bundle?"])
