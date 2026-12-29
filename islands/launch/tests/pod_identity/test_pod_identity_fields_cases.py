"""The 10 rows of LAUNCH-POD-IDENTITY "The pod's name and fields" — one case per row, id = the row's
description. Every cell is read from the page at collection.

The rail reaches the island as it reaches the launcher: in the dispatch the gateway answers for the row's bind. The
pod is the whole manifest made from that dispatch, so a label any part or the join adds on a rail is seen. Its
`metadata` and `spec` fields of `pod.schema.json` are validated against that schema."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import allure
import jsonschema
import pytest
from pod_identity_rows import FIELD_ROWS

from conftest import SPECS, rule
from launch.gateway_admit import MODEL_KEY, GatewayAdmit, Reply, Request
from launch.launcher_admission import Admitted
from launch.pod_command import Dispatch, pod_command
from launch.pod_env import pod_env
from launch.pod_identity import pod_identity
from launch.pod_manifest import pod_manifest
from launch.pod_place import pod_place
from launch.pod_setup import SetupInputs, pod_setup

SCHEMA = json.loads((SPECS / "pod.schema.json").read_text(encoding="utf-8"))
HARNESS_OF_RAIL = {"anthropic": "claude", "opencode": "opencode", "openrouter": "opencode", "codex": "codex"}
NOW = datetime(2026, 12, 24, tzinfo=UTC)


def _deadline(cell: str) -> str | None:
    return None if cell == "—" else cell


def _labels(cell: str) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in cell.split(", "))


def _dispatch(bind: str, session: str, rail: str) -> dict[str, str]:
    """What the admission component answers when the gateway dispatches the row's bind on the row's rail."""
    namespace, serviceaccount, pod = bind.split("/")
    harness = HARNESS_OF_RAIL[rail]

    def gateway(request: Request) -> Reply:
        assert request.body["bind"] == {"namespace": namespace, "serviceaccount": serviceaccount, "pod": pod}
        return Reply(200, {
            "decision": "dispatch", "session": {"id": session}, "rail": rail, "harness": harness,
            "model": "the-model", "env_keys": [MODEL_KEY[harness]],
            "pull_url": f"http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/{session}/env",
        })

    admission = GatewayAdmit(gateway, lambda: "tok").admit(
        ["--stack", "platform", "--role", "worker", "--task", "the-task", "--bind", bind])
    assert admission.rc == 0, admission.stderr
    return admission.outputs


def _manifest(bind: str, size: str, deadline: str | None, gw: dict[str, str]) -> dict:
    """The pod the island's components write from the dispatch."""
    admitted = Admitted({}, bind, "tok")
    namespace, _serviceaccount, pod = bind.split("/")
    setup = pod_setup(
        SetupInputs(repo=namespace, stack="platform", namespace=namespace, pod=pod, base="master",
                    rail=gw["GW_RAIL"], harness=gw["GW_HARNESS"], model=gw["GW_MODEL"]),
        lambda _ns: False, lambda _image: None, lambda: NOW,
    )
    answer = pod_manifest(
        lambda cls: pod_identity(admitted, gw["GW_SESSION_ID"], cls, deadline),
        pod_env(admitted, gw["GW_PULL_URL"], gw["GW_ENV_KEYS"].split(",")),
        pod_command(Dispatch(gw["GW_HARNESS"], gw["GW_WIRE_MODEL"]), "title: a recipe\n", "42", "master", None, "", None),
        pod_place(size, None, gw["GW_HARNESS"], False),
        setup,
        None,
        {},
    )
    assert answer.manifest is not None, answer.lines
    return answer.manifest


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-IDENTITY"), id=i) for i in FIELD_ROWS])
def test_pod_name_and_fields(case_id: str) -> None:
    row = FIELD_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given the gateway dispatches the bind {row['bind']} on rail {row['rail']}, session "
                     f"{row['session']}; size {row['size']}, deadline {row['deadline']}"):
        gw = _dispatch(row["bind"], row["session"], row["rail"])
    with allure.step("when the pod is made from that dispatch"):
        manifest = _manifest(row["bind"], row["size"], _deadline(row["deadline"]), gw)
        metadata, spec = manifest["metadata"], manifest["spec"]
    namespace, name = row["pod?"].split("/")
    with allure.step(f"then the pod is {row['pod?']}, run as {row['account?']}"):
        assert (metadata["namespace"], metadata["name"]) == (namespace, name)
        assert spec["serviceAccountName"] == row["account?"]
    with allure.step(f"then the labels are exactly {row['labels?']}"):
        assert metadata["labels"] == _labels(row["labels?"])
    with allure.step(f"then the deadline is {row['deadline?']} and the pod never restarts"):
        assert spec["activeDeadlineSeconds"] == int(row["deadline?"])
        assert spec["restartPolicy"] == "Never"
    with allure.step("then metadata and spec validate against pod.schema.json"):
        jsonschema.validate(metadata, SCHEMA["properties"]["metadata"])
        jsonschema.validate(spec, SCHEMA["properties"]["spec"])
