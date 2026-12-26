"""Gate checks of LAUNCH-POD-ENV-PULL and LAUNCH-POD-CRED — carry no rule() label: every row has a case and
every case a row, and no value the component answers holds a token or names a Secret."""

from __future__ import annotations

import pytest
from pod_env_rows import (
    CRED_ROWS,
    PULL_ROWS,
    SLOT_ROWS,
    assert_row_per_case,
    knob,
    missing_and_extra,
    pull_url,
)

from launch.launcher_admission import Admitted
from launch.pod_env import DEFAULT_GIT_BROKER, git_broker_url, pod_env


def _case_ids(test) -> set[str]:
    marks = [m for m in test.pytestmark if m.name == "parametrize"]
    return {p.id for p in marks[0].args[1]}


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    import test_pod_env_cred_cases as cred
    import test_pod_env_pull_cases as pull
    import test_pod_env_slot_cases as slot

    assert (len(SLOT_ROWS), len(PULL_ROWS), len(CRED_ROWS)) == (2, 7, 6)
    assert_row_per_case(SLOT_ROWS, _case_ids(slot.test_the_llm_env_slot))
    assert_row_per_case(PULL_ROWS, _case_ids(pull.test_the_pull_before_the_harness))
    assert_row_per_case(CRED_ROWS, _case_ids(cred.test_what_the_pod_holds_for_git_and_the_model))


def test_a_row_without_a_case_and_a_case_without_a_row_are_found() -> None:
    row = next(iter(CRED_ROWS.values()))
    assert missing_and_extra({**CRED_ROWS, "nobody wrote a case": row}, set(CRED_ROWS)) == ({"nobody wrote a case"}, set())
    assert missing_and_extra(CRED_ROWS, {*CRED_ROWS, "no such row"}) == (set(), {"no such row"})
    with pytest.raises(AssertionError, match="rows without a case"):
        assert_row_per_case({**CRED_ROWS, "nobody wrote a case": row}, set(CRED_ROWS))


@pytest.mark.parametrize("knobs", [{}, {"AGENT_GIT_BROKER": ""}, {"AGENT_GIT_BROKER": "http://b.example:1"}])
def test_no_value_holds_a_token_or_names_a_secret(knobs) -> None:
    env = pod_env(Admitted({}, "homelab/agentstack-worker/agent-homelab-issue-42-r1", "caller-token-value"),
                  pull_url(next(iter(SLOT_ROWS.values()))["pull_url"]), ["ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"], knobs)
    values = [str(v) for v in env.env().values()] + [str(v) for v in env.token_volume.values()]
    for value in values:
        for word in ("caller-token-value", "gws_", "secretKeyRef", "Secret", "secret", "ref:"):
            if word == "secret" and value.startswith("/var/run/secrets/"):
                continue
            assert word not in value.replace("/var/run/secrets/", ""), (word, value)
    assert not {"OPENROUTER_API_KEY", "OPENROUTER_HOST"} & set(env.env())


def test_the_default_broker_is_the_git_brokers() -> None:
    assert git_broker_url("homelab", {}) == f"{DEFAULT_GIT_BROKER}/git-token?ns=homelab"
    assert knob("''") == {"AGENT_GIT_BROKER": ""} and knob("—") == {}
