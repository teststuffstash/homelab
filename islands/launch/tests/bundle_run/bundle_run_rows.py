"""The rows of LAUNCH-BUNDLE-RUN's three tables, read from specs/bundle-run.md at collection (rule 1), and the
`kubectl` the cases answer: it answers what a row says and records every call, so a call the row does not list
shows in the case's comparison of calls."""

from __future__ import annotations

from datetime import UTC, datetime

from conftest import SPECS
from launch.bundle import Bundle
from launch.pod_gate import Kubectl
from page import Row, table_under

PAGE = SPECS / "bundle-run.md"
CREATE_ROWS = {r.id: r for r in table_under("What the create meets", PAGE)}
COMMAND_ROWS = {r.id: r for r in table_under("What the command writes", PAGE)}
AFTER_ROWS = {r.id: r for r in table_under("What becomes of the ConfigMap", PAGE)}

NAMESPACE = "homelab"
POD = "agent-homelab-issue-42-r1"
NAME = f"{POD}-context"
NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC).timestamp()
BUNDLE = Bundle(
    ("index.txt  OK", "issue.md  OK", "pr.md  OK"),
    (
        ("index.txt", "index.txt  OK\nissue.md  OK\npr.md  OK\n"),
        ("issue.md", "# Issue #42\n"),
        ("pr.md", "# PR #43\n"),
    ),
)
ERRORS = {
    "exists": f'Error from server (AlreadyExists): configmaps "{NAME}" already exists',
    "forbidden": "Error from server (Forbidden): configmaps is forbidden",
}
DASH = "—"


def stamp(age: int) -> str:
    return datetime.fromtimestamp(NOW - age, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def call_name(argv: list[str]) -> str:
    """The row's word for a call."""
    if "create" in argv:
        return "create"
    if "delete" in argv:
        return "delete configmap"
    if "patch" in argv:
        return "patch configmap"
    if "get" in argv and "configmap" in argv:
        return "get configmap"
    if "get" in argv and "pod" in argv:
        return "get pod uid" if "jsonpath={.metadata.uid}" in argv else "get pod"
    return " ".join(argv)


class World:
    """A cluster that answers the row's cells. `creates` = the answers of the creates, in order."""

    def __init__(self, creates: list[str], pod: str = DASH, bundle: str = DASH, uid: str = DASH, patch: str = DASH) -> None:
        self.creates, self.pod, self.bundle, self.uid, self.patch = list(creates), pod, bundle, uid, patch
        self.calls: list[tuple[list[str], str | None]] = []

    def names(self) -> list[str]:
        return [call_name(a) for a, _ in self.calls]

    def __call__(self, argv, stdin) -> Kubectl:
        argv = list(argv)
        self.calls.append((argv, stdin))
        word = call_name(argv)
        if word == "create":
            answer = self.creates.pop(0) if self.creates else "ok"
            return Kubectl(0) if answer == "ok" else Kubectl(1, "", ERRORS[answer] + "\nsecond line of the error")
        if word == "get pod":
            return Kubectl(1, "", "error") if self.pod == "fails" else Kubectl(0, "" if self.pod == "none" else self.pod)
        if word == "get configmap":
            if self.bundle == "fails":
                return Kubectl(1, "", "error")
            owner, _, age = self.bundle.partition(", ")
            meta: dict = {"name": NAME, "creationTimestamp": stamp(int(age))}
            if owner != "no owner":
                meta["ownerReferences"] = [{"kind": "Pod", "name": owner, "apiVersion": "v1", "uid": "u"}]
            import json
            return Kubectl(0, json.dumps({"metadata": meta}))
        if word == "get pod uid":
            return Kubectl(1, "", "error") if self.uid == "fails" else Kubectl(0, "0f1e2d3c")
        if word == "patch configmap":
            return Kubectl(1, "", "error") if self.patch == "fails" else Kubectl(0)
        return Kubectl(0)


def mode_word(cell: str) -> str:
    return {"ConfigMap": "configmap", "command": "argv-fallback"}[cell]


def listed(cell: str) -> list[str]:
    return [] if cell == "none" else cell.split(", ")


def assert_row_per_case(rows: dict[str, Row], cases: set[str]) -> None:
    assert set(rows) - cases == set(), f"rows without a case: {sorted(set(rows) - cases)}"
    assert cases - set(rows) == set(), f"cases without a row: {sorted(cases - set(rows))}"


def case_ids(test) -> set[str]:
    marks = [m for m in test.pytestmark if m.name == "parametrize"]
    return {p.id for p in marks[0].args[1]}
