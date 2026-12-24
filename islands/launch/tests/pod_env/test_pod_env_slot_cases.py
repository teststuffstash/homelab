"""The 2 rows of LAUNCH-POD-ENV-PULL "The LLM env slot" — one case per row, id = the row's description. Every
cell is read from the page at collection; what the component answers validates against `env` and `volumes`
of `pod.schema.json`."""

from __future__ import annotations

import json

import allure
import jsonschema
import pytest
from pod_env_rows import SLOT_ROWS, pairs, pull_url

from conftest import SPECS, rule
from launch.launcher_admission import Admitted
from launch.pod_env import pod_env

SCHEMA = json.loads((SPECS / "pod.schema.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-ENV-PULL"), id=i) for i in SLOT_ROWS])
def test_the_llm_env_slot(case_id: str) -> None:
    row = SLOT_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    keys = row["env_keys"].split(", ")
    with allure.step(f"given the dispatch's pull_url {row['pull_url']} and env_keys {row['env_keys']}"):
        env = pod_env(Admitted({}, "homelab/agentstack-worker/agent-homelab-issue-42-r1", "tok"), pull_url(row["pull_url"]), keys)
    with allure.step(f"then the slot is exactly {row['llm_env?']}"):
        assert env.llm_env == {k: pull_url(v) for k, v in pairs(row["llm_env?"]).items()}
        assert list(env.llm_env) == ["AGENT_GATEWAY_PULL_URL", "AGENT_GATEWAY_ENV_KEYS"]
    audience, seconds, mount = row["token?"].split(", ")
    with allure.step(f"then the token is for {audience}, {seconds} s, read-only at {mount}"):
        volume = env.schema_volumes()["gateway-token"]
        assert (volume["audience"], volume["expirationSeconds"], volume["mountPath"], volume["readOnly"]) == (
            audience, int(seconds), mount, True)
        assert (env.token_volume["name"], env.token_volume["path"]) == ("gateway-token", "token")
    with allure.step("then env and volumes validate against pod.schema.json"):
        jsonschema.validate(env.schema_env(), SCHEMA["properties"]["env"])
        jsonschema.validate(env.schema_volumes(), SCHEMA["properties"]["volumes"])
