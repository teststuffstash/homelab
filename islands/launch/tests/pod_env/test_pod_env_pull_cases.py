"""The 5 rows of LAUNCH-POD-ENV-PULL "What the pull does before the harness" — one case per row, id = the row's
description. The admission's own `PULL_PRELUDE` runs in a shell (bash, as the pod's command does), with the HTTP
call answered by the row: a stand-in `curl` first on the PATH prints the row's answer, or fails."""

from __future__ import annotations

import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import allure
import pytest
from pod_env_rows import PULL_ROWS, pairs

from conftest import rule
from launch.gateway_admit import PULL_PRELUDE

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="jq is the pod's own dependency")

PROBE = 'for v in A B C; do eval "[ \\"\\${$v+set}\\" ] && printf \'%s=%s\\n\' $v \\"\\$$v\\""; done; echo HARNESS-STARTED'


def run_pull(tmp_path: Path, answer: str, keys: str) -> subprocess.CompletedProcess[str]:
    """The prelude as it is (only the token's path moved into the sandbox), then the harness's stand-in."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text(textwrap.dedent("""\
        #!/bin/sh
        cat >/dev/null
        [ "$ROW_ANSWER" = fails ] && exit 22
        printf '%s' "$ROW_ANSWER"
        """))
    curl.chmod(0o755)
    token = tmp_path / "token"
    token.write_text("placeholder-pod-token")
    prelude = PULL_PRELUDE.replace("/var/run/secrets/agent-gateway/token", str(token))
    env = {k: v for k, v in os.environ.items() if k not in ("A", "B", "C")}
    env.update(PATH=f"{bin_dir}:{os.environ['PATH']}", ROW_ANSWER=answer, AGENT_GATEWAY_ENV_KEYS=keys,
               AGENT_GATEWAY_PULL_URL="http://gw.example/sessions/s-1/env")
    return subprocess.run(["bash", "-c", prelude + PROBE], env=env, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-POD-ENV-PULL"), id=i) for i in PULL_ROWS])
def test_the_pull_before_the_harness(case_id: str, tmp_path: Path) -> None:
    row = PULL_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given the answer {row['answer']} to the pull"):
        proc = run_pull(tmp_path, row["answer"], "A,B")
    started = "HARNESS-STARTED" in proc.stdout
    with allure.step(f"then the pod {'exits ' + row['exit?'] if row['exit?'] != '—' else 'goes on to the harness'}"):
        assert started == (row["exit?"] == "—"), (proc.returncode, proc.stdout, proc.stderr)
        assert proc.returncode == (0 if row["exit?"] == "—" else int(row["exit?"]))
    with allure.step(f"then the harness sees {row['exported?']}"):
        seen = dict(ln.split("=", 1) for ln in proc.stdout.splitlines() if ln != "HARNESS-STARTED")
        assert seen == pairs(row["exported?"])
