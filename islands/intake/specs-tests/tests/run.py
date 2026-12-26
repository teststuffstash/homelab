"""Run the island's real scripts from the repo root, with the sitting's environment stripped."""

from __future__ import annotations

import os
import subprocess
import sys

import decl

_STRIPPED = ("GH_TOKEN", "INTAKE_TS_DIR", "INTAKE_ISSUES_JSON")


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _STRIPPED}
    env.update(extra or {})
    return env


def script(name: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    path = decl.REPO / "islands" / "intake" / "scripts" / name
    runner = sys.executable if name.endswith(".py") else "bash"
    return subprocess.run([runner, str(path), *args], cwd=decl.REPO, capture_output=True, text=True,
                          check=False, env=clean_env(env))
