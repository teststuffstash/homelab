"""Command-line shim from the `nix-registry-env`, `python-profile-env`, `context-repos-prelude` and
`claude-session-ref` replay clauses to the island.

  nix <out>                                 the NIX_CONFIG entry
  python <out> <profile> [NAME=value ...]   the python-profile entries (`-` = no profile); NAME=value = a launcher
                                            variable that is set
  context <out> [url ...]                   the clone commands before the harness
  claude <out> <project> <stack>            the claude ride's telemetry entries

Written to <out> as one shell assignment (`NIX_ENV`, `PYTHON_ENV`, `CTX_PRELUDE`, `CLAUDE_ENV`) in the layout the
fixtures' `post.sh` reads: the manifest's `        - name: X` / `          value: "Y"` lines. The layout is this
file's; every value is the component's. It translates: it holds the text of no variable and makes no choice a row of
the page makes.
"""

from __future__ import annotations

import shlex
import sys
from datetime import UTC, datetime
from pathlib import Path

from launch.pod_setup import PodSetup, SetupInputs, pod_setup

PYTHON = ("UV_DEFAULT_INDEX", "PIP_INDEX_URL", "PIP_TRUSTED_HOST", "UV_FROZEN")


def _entries(values: dict[str, object]) -> str:
    return "\n".join(f'        - name: {k}\n          value: "{str(v).replace(chr(10), chr(92) + "n")}"' for k, v in values.items())


def _setup(profile: str | None = None, harness: str = "claude", repo: str = "homelab", stack: str = "platform",
           knobs: dict[str, str] | None = None, repos: tuple[str, ...] = ()) -> PodSetup:
    flags = ["--task", "issue-1", "--recipe", ".agents/fix.yaml"]
    for url in repos:
        flags += ["--context-repo", url]
    ride = SetupInputs(repo=repo, stack=stack, namespace=repo, pod=f"agent-{repo}-issue-1-r1", base="master",
                       rail="anthropic", harness=harness, model="m", flags=flags, knobs=knobs or {},
                       egress_profile=profile)
    return pod_setup(ride, lambda _ns: False, lambda _image: None, lambda: datetime(2026, 1, 1, tzinfo=UTC))


def _assign(out: str, name: str, value: str) -> None:
    Path(out).write_text(f"{name}={shlex.quote(value)}\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    mode, out, *rest = argv
    if mode == "nix":
        _assign(out, "NIX_ENV", _entries({"NIX_CONFIG": _setup().tools["NIX_CONFIG"]}))
    elif mode == "python":
        profile, *pairs = rest
        tools = _setup(None if profile == "-" else profile, knobs=dict(p.split("=", 1) for p in pairs)).tools
        _assign(out, "PYTHON_ENV", _entries({k: tools[k] for k in PYTHON if k in tools}))
    elif mode == "context":
        _assign(out, "CTX_PRELUDE", _setup(repos=tuple(rest)).clones)
    else:
        project, stack = rest
        _assign(out, "CLAUDE_ENV", _entries(_setup(repo=project, stack=stack).telemetry))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
