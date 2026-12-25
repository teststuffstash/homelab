"""The stand-ins of one cell run (RETRO-CELL-RUN): a scratch checkout whose launcher records what it is started with and
prints what a case gives it. No case starts the real launcher, `kubectl` or a model."""

from __future__ import annotations

import base64
import os
import re
from dataclasses import dataclass
from pathlib import Path

from retro_island import cell

RETROS = "docs/agents/retros"
README, ESTIMATE = "agents/coordinator/README.md", "agents/estimate_budget.py"
TEMPLATES = {
    "BRIEF.md": "a <!-- {{STACK}} --> S={{STACK}} R={{RUN_ID}} M={{MAIN_REPO}} K={{DEEP_DIVE_K}} L={{LEDGER_JSON}} H={{HARNESS_SRC}}\n",
    "SERIES-BRIEF.md": "a <!-- {{SERIES}} --> S={{STACK}} N={{SERIES}} R={{RUN_ID}} M={{MAIN_REPO}}\n",
    "CROSS-REVIEW.md": "a <!-- {{REPORT}} --> S={{STACK}} R={{RUN_ID}} M={{MAIN_REPO}} P={{REPORT}}\n",
}
# Records its arguments and environment under $RECORD, prints out.<n> and exits rc.<n> of its n-th start.
RECORDER = """#!/usr/bin/env bash
n=$(( $(cat "$RECORD/n" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$RECORD/n"
printf '%s\\0' "$@" > "$RECORD/argv.$n"
env -0 > "$RECORD/env.$n"
cat "$RECORD/out.$n" 2>/dev/null
exit "$(cat "$RECORD/rc.$n" 2>/dev/null || echo 0)"
"""
_RIDE = re.compile(r"printf '%s' '([A-Za-z0-9+/=]*)'")


@dataclass(frozen=True)
class Start:
    argv: list[str]
    env: dict[str, str]

    def option(self, name: str) -> str | None:
        # --run is last and its value is free text, so the options are read before it
        head = self.argv[: self.argv.index("--run")]
        return head[head.index(name) + 1] if name in head else None

    @property
    def ride(self) -> str:
        return self.argv[self.argv.index("--run") + 1]

    @property
    def brief(self) -> str:
        return base64.b64decode(_RIDE.match(self.ride)[1]).decode("utf-8")


def starts(record: Path) -> list[Start]:
    count = int((record / "n").read_text()) if (record / "n").exists() else 0
    out = []
    for n in range(1, count + 1):
        argv = (record / f"argv.{n}").read_text(encoding="utf-8").split("\0")[:-1]
        env = dict(e.split("=", 1) for e in (record / f"env.{n}").read_text(encoding="utf-8").split("\0") if "=" in e)
        out.append(Start(argv, env))
    return out


def excerpt(name: str, body: str) -> str:
    return f"### {name} (excerpt)\n```\n{body}```\n\n"


class Checkout:
    """A scratch checkout under `tmp`: the stand-in templates and sources, the recorder as its launcher, and a record directory."""

    def __init__(self, tmp: Path, reports: tuple[str, ...] = (), sources: dict[str, str] | None = None) -> None:
        self.root, self.record = tmp / "checkout", tmp / "record"
        self.record.mkdir()
        files = {f"{RETROS}/{name}": text for name, text in TEMPLATES.items()}
        files |= {f"{RETROS}/2026-12-21-{series_run}-opus.md": "a report\n" for series_run in reports}
        files |= {README: "c\n", ESTIMATE: "e\n"} if sources is None else sources
        files["agents/agent-session.sh"] = RECORDER
        for name, text in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text, encoding="utf-8")

    def hand_off(self, n: int, rc: int, out: str) -> None:
        (self.record / f"rc.{n}").write_text(str(rc))
        (self.record / f"out.{n}").write_bytes(out.encode("utf-8"))

    def env(self, **extra: str) -> dict[str, str]:
        return {"PATH": os.environ["PATH"], "RECORD": str(self.record), **extra}

    def run(self, argv: list[str], **extra: str) -> int:
        return cell.main(argv, root=self.root, env=self.env(**extra))

    def starts(self) -> list[Start]:
        return starts(self.record)
