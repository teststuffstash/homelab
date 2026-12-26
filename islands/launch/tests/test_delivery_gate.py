"""Gate for LAUNCH-BUNDLE-DELIVERY's cases: the table's shape, and what the rows' cells do not reach."""

from __future__ import annotations

import os

import test_delivery_cases as cases
from launch.delivery import Delivery, deliver
from test_delivery_cases import CASES, ROWS


def test_table_shape() -> None:
    assert len(ROWS) == 4
    params = cases.test_how_the_bundle_arrives.pytestmark[0].args[1]
    assert [p.id for p in params] == list(CASES)
    assert all(any(m.name == "rule" for m in p.marks) for p in params)
    assert all(r["world"] == "launcher-vars" for r in ROWS)


def test_refused_with_only_argv_files_is_unchanged() -> None:
    assert deliver("fix-round", ["index.txt  OK", "issue.md  OK"], lambda: False).index == ("index.txt  OK", "issue.md  OK")


def test_configmap_path_other_index() -> None:
    idx = ["index.txt  OK", "issue.md  OK", "pr.md  MISSING  not fetched"]
    assert deliver("fix-round", idx, lambda: True) == Delivery("configmap", (), tuple(idx))


def test_create_called_once_only_when_a_bundle_rides() -> None:
    calls: list[int] = []

    def create() -> bool:
        calls.append(1)
        return True
    deliver("fix-round", ["index.txt  OK"], create)
    assert len(calls) == 1
    deliver("interactive", [], create)
    assert len(calls) == 1


def test_no_environment_no_output(monkeypatch, capsys) -> None:
    for key in list(os.environ):
        monkeypatch.delenv(key)
    assert deliver("preflight-off", [], lambda: True) == Delivery("none", (), ())
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""
