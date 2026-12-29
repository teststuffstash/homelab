"""Command-line shim from the `gateway-env-pull` and `cred-inject-unconditional` replay clauses to the island.

  pull <out> <pod> <ns> <session> <pull_url> <env_keys>   a ride the gateway admitted: the fixture's variables are
                                                          the dispatch and the bind
  cred <out> <harness> <ns>                               the credential fixtures' harness and namespace, handed on
                                                          as a gateway dispatch (the old-path fixtures are rides the
                                                          island does not build; this shows what the same ride holds)
  none <out>                                              a launch without a dispatch: the island answers no env slot

Written to <out> as shell assignments in the layout the fixtures' `post.sh` prints: `LLM_ENV`, `GW_TOKEN_MOUNT`,
`GW_TOKEN_VOLUME` and `SUB_LABEL`, or `OR_KEY_ENV`, `CRED_BROKER_ENV` and `OC_INJECT`. The layout is this file's;
every value is the component's. It translates: it holds the text of no line and makes no choice a row of the
page makes.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

from launch.launcher_admission import Admitted
from launch.pod_env import PodEnv, pod_env
from launch.pod_identity import pod_identity


def _env_entries(entries: dict[str, str]) -> str:
    return "\n".join(f'        - name: {k}\n          value: "{v}"' for k, v in entries.items())


def _assign(out: str, values: dict[str, str]) -> None:
    Path(out).write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in values.items()), encoding="utf-8")


def _admitted(ns: str, pod: str) -> Admitted:
    return Admitted({}, f"{ns}/agentstack-worker/{pod}", "unused")


def _pull(out: str, pod: str, ns: str, session: str, pull_url: str, env_keys: str) -> None:
    admitted = _admitted(ns, pod)
    env: PodEnv = pod_env(admitted, pull_url, env_keys.split(","))
    volume = env.token_volume
    labels = pod_identity(admitted, session, "standard").labels
    label = labels["homelab.teststuff.net/gateway-session"]
    _assign(out, {
        "LLM_ENV": _env_entries(env.llm_env),
        "GW_TOKEN_MOUNT": f"\n        - {{ name: {volume['name']}, mountPath: {volume['mountPath']}, readOnly: true }}",
        "GW_TOKEN_VOLUME": (f"\n    - name: {volume['name']}\n      projected:\n        sources:\n"
                            f"          - serviceAccountToken: {{ audience: {volume['audience']}, "
                            f"expirationSeconds: {volume['expirationSeconds']}, path: {volume['path']} }}"),
        "SUB_LABEL": f', "homelab.teststuff.net/gateway-session": "{label}"',
    })


def _cred(out: str, harness: str, ns: str) -> None:
    env = pod_env(Admitted({"harness": harness}, f"{ns}/agentstack-worker/agent-{ns}-issue-1-r1", "unused"), "", [])
    _assign(out, {"OR_KEY_ENV": _env_entries({k: v for k, v in env.env().items() if k.startswith("OPENROUTER_")}), "CRED_BROKER_ENV": _env_entries(env.git_env), "OC_INJECT": ""})


def main(argv: list[str]) -> int:
    mode, out, *rest = argv
    if mode == "pull":
        _pull(out, *rest)
    elif mode == "cred":
        _cred(out, *rest)
    else:
        _assign(out, {"LLM_ENV": "", "GW_TOKEN_MOUNT": "", "GW_TOKEN_VOLUME": ""})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
