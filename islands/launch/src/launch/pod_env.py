"""What the worker pod holds for the model and for git — LAUNCH-POD-ENV-PULL and LAUNCH-POD-CRED (specs/pod.md).

`pod_env(admitted, pull_url, env_keys, knobs)` answers, for a ride the gateway admitted:

- the LLM env slot: `AGENT_GATEWAY_PULL_URL` (the dispatch's `pull_url`) and `AGENT_GATEWAY_ENV_KEYS` (its
  `env_keys` joined by commas, in the order given) — two plain values, no credential;
- the projected ServiceAccount token the pod proves itself with at the pull (volume `gateway-token`);
- the git broker's address, `GIT_CRED_BROKER_URL` = `<broker>/git-token?ns=<namespace>`, the namespace being
  the admission's bind (read from it, never computed a second time).

No `OPENROUTER_API_KEY` and no `OPENROUTER_HOST` is ever answered, and no value names a Secret or holds a
token. The pull itself is the admission's `PULL_PRELUDE` (`gateway_admit.py`); this module does not write it.
Nothing here reads the environment: the knob `AGENT_GIT_BROKER` is in the mapping the caller hands in.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from launch.launcher_admission import Admitted

DEFAULT_GIT_BROKER = "http://git-broker.agent-egress.svc.cluster.local:8080"
TOKEN_VOLUME = "gateway-token"
TOKEN_AUDIENCE = "agent-gateway"
TOKEN_SECONDS = 600
TOKEN_FILE = "token"
TOKEN_MOUNT = "/var/run/secrets/agent-gateway"


@dataclass(frozen=True)
class PodEnv:
    llm_env: dict[str, str]  # the whole LLM env slot, in order
    git_env: dict[str, str]  # the git entry of the pod's env
    token_volume: dict[str, Any]  # the projected token: volume and mount

    def env(self) -> dict[str, str]:
        """Every entry of the pod's env this component answers."""
        return {**self.llm_env, **self.git_env}

    def schema_env(self) -> dict[str, Any]:
        """`env` of pod.schema.json: the slot grouped under `gateway`, the git entry beside it."""
        return {"gateway": dict(self.llm_env), **self.git_env}

    def schema_volumes(self) -> dict[str, Any]:
        """`volumes` of pod.schema.json."""
        return {
            self.token_volume["name"]: {
                "audience": self.token_volume["audience"],
                "expirationSeconds": self.token_volume["expirationSeconds"],
                "path": self.token_volume["path"],
                "mountPath": self.token_volume["mountPath"],
                "readOnly": self.token_volume["readOnly"],
            }
        }


def git_broker_url(namespace: str, knobs: Mapping[str, str]) -> str:
    """`<broker>/git-token?ns=<namespace>`; the broker is `AGENT_GIT_BROKER`, or the default when it is not set or empty."""
    broker = knobs.get("AGENT_GIT_BROKER") or DEFAULT_GIT_BROKER
    return f"{broker}/git-token?ns={namespace}"


def pod_env(admitted: Admitted, pull_url: str, env_keys: Sequence[str], knobs: Mapping[str, str] | None = None) -> PodEnv:
    namespace = admitted.bind.split("/")[0]
    return PodEnv(
        llm_env={"AGENT_GATEWAY_PULL_URL": pull_url, "AGENT_GATEWAY_ENV_KEYS": ",".join(env_keys)},
        git_env={"GIT_CRED_BROKER_URL": git_broker_url(namespace, knobs or {})},
        token_volume={
            "name": TOKEN_VOLUME,
            "audience": TOKEN_AUDIENCE,
            "expirationSeconds": TOKEN_SECONDS,
            "path": TOKEN_FILE,
            "mountPath": TOKEN_MOUNT,
            "readOnly": True,
        },
    )
