"""The 7 rows of LAUNCH-POD-IDENTITY "The pod's name and fields" — one case per row, id = the row's
description. Every cell is read from the page at collection; what the component answers is validated
against `metadata` and `spec` of `pod.schema.json`."""

from __future__ import annotations

import json

import allure
import jsonschema
import pytest
from pod_identity_rows import FIELD_ROWS

from conftest import SPECS, rule
from launch.launcher_admission import Admitted
from launch.pod_identity import pod_identity

SCHEMA = json.loads((SPECS / "pod.schema.json").read_text(encoding="utf-8"))


def _deadline(cell: str) -> str | None:
    return None if cell == "—" else cell


def _labels(cell: str) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in cell.split(", "))


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-IDENTITY"), id=i) for i in FIELD_ROWS])
def test_pod_name_and_fields(case_id: str) -> None:
    row = FIELD_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given the bind {row['bind']}, session {row['session']}, size {row['size']}, deadline {row['deadline']}"):
        pod = pod_identity(Admitted({}, row["bind"], "tok"), row["session"], row["size"], _deadline(row["deadline"]))
    namespace, name = row["pod?"].split("/")
    with allure.step(f"then the pod is {row['pod?']}, run as {row['account?']}"):
        assert (pod.namespace, pod.name) == (namespace, name)
        assert pod.service_account == row["account?"]
    with allure.step(f"then the labels are exactly {row['labels?']}"):
        assert pod.labels == _labels(row["labels?"])
    with allure.step(f"then the deadline is {row['deadline?']} and the pod never restarts"):
        assert pod.active_deadline_seconds == int(row["deadline?"])
        assert pod.restart_policy == "Never"
    with allure.step("then metadata and spec validate against pod.schema.json"):
        jsonschema.validate(pod.metadata(), SCHEMA["properties"]["metadata"])
        jsonschema.validate(pod.spec(), SCHEMA["properties"]["spec"])
