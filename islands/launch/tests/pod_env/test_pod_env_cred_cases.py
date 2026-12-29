"""The 6 rows of LAUNCH-POD-CRED "What the pod holds for git and for the model" — one case per row, id = the row's
description. Every cell is read from the page at collection; what the component answers validates against `env`
of `pod.schema.json`."""

from __future__ import annotations

import json

import allure
import jsonschema
import pytest
from pod_env_rows import CRED_ROWS, knob

from conftest import SPECS, rule
from launch.launcher_admission import Admitted
from launch.pod_env import pod_env

SCHEMA = json.loads((SPECS / "pod.schema.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-CRED"), id=i) for i in CRED_ROWS])
def test_what_the_pod_holds_for_git_and_the_model(case_id: str) -> None:
    row = CRED_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    bind = f"{row['namespace']}/agentstack-worker/agent-{row['namespace']}-issue-42-r1"
    with allure.step(f"given a {row['harness']} ride in {row['namespace']}, AGENT_GIT_BROKER {row['AGENT_GIT_BROKER']}"):
        env = pod_env(Admitted({"harness": row["harness"]}, bind, "tok"),
                      "http://gw.example/sessions/s-1/env", ["A"], knob(row["AGENT_GIT_BROKER"]))
    with allure.step(f"then the OpenRouter entries it has are: {row['openrouter?']}"):
        held = [n for n in ("OPENROUTER_API_KEY", "OPENROUTER_HOST") if n in env.env()]
        assert (", ".join(held) or "none") == row["openrouter?"]
    with allure.step(f"then the git broker's address is {row['git_broker?']}"):
        assert env.git_env == {"GIT_CRED_BROKER_URL": row["git_broker?"]}
    with allure.step("then env validates against pod.schema.json"):
        jsonschema.validate(env.schema_env(), SCHEMA["properties"]["env"])
