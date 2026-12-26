"""The `gateway-admit` family run through `agents/replay/run.sh` from a throwaway copy of the harness.

`streams(target)` copies `agents/replay/` into a temp root, puts `target` at the old member's path
`agents/gateway-admit.sh`, empties the copy's expected-action templates (so run.sh prints what the
target DID instead of judging it against the recorded stream), runs the whole family once and returns
row id → action stream (run.sh's scrubbed `CALL` / `OUT` / `ERR` lines). The repo's `agents/` is
read, never written.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ISLAND = Path(__file__).resolve().parents[2]
REPO = ISLAND.parent.parent
REPLAY = REPO / "agents" / "replay"
FAMILY = "gateway-admit"
OLD_MEMBER = "agents/gateway-admit.sh"
COMPARE = Path(__file__).resolve().parent

def row_ids(family: str = FAMILY) -> list[str]:
    psv = REPLAY / "fixtures" / family / "rows.psv"
    if not psv.exists():  # an actions-mode fixture is one stream: its id is its name
        return [family]
    return [ln.split("|", 1)[0].strip() for ln in psv.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]


def streams(target: Path, extra_env: dict[str, str] | None = None, family: str = FAMILY,
            member: str = OLD_MEMBER, extra_files: dict[str, Path] | None = None) -> dict[str, list[str]]:
    """Row id → action stream (an actions-mode fixture's one stream is under the family's name).
    `extra_files`: copy-relative path → a checkout file copied, unedited, into the throwaway copy."""
    return parse(_run(target, extra_env, family, member, extra_files, empty_expected=True), family)


def judged(target: Path, family: str, member: str, extra_files: dict[str, Path] | None = None) -> str:
    """run.sh's own verdict text with the recorded expectations in place (what `streams` empties)."""
    return re.sub(r"\x1b\[[0-9;]*m", "", _run(target, None, family, member, extra_files, empty_expected=False))


def _run(target: Path, extra_env: dict[str, str] | None, family: str, member: str,
         extra_files: dict[str, Path] | None, empty_expected: bool) -> str:
    import os

    with tempfile.TemporaryDirectory(prefix="launch-compare-") as tmp:
        root = Path(tmp)
        (root / "agents").mkdir()
        shutil.copytree(REPLAY, root / "agents" / "replay", symlinks=True)
        shutil.copyfile(target, root / member)
        for dest, src in (extra_files or {}).items():
            shutil.copyfile(src, root / dest)
        fx = root / "agents" / "replay" / "fixtures" / family
        for tpl in (fx / "expected").glob("*.txt") if empty_expected else ():
            tpl.write_text("", encoding="utf-8")
        env = {**os.environ, "LAUNCH_COMPARE_DIR": str(COMPARE), "LAUNCH_PYTHON": sys.executable, "PYTHONPATH": str(ISLAND / "src"),
               **(extra_env or {})}
        proc = subprocess.run(["bash", str(root / "agents" / "replay" / "run.sh"), str(fx)],
                              cwd=root, capture_output=True, text=True, check=False, env=env)
    return proc.stdout + proc.stderr


def parse(out: str, family: str = FAMILY) -> dict[str, list[str]]:
    """run.sh prints a block per row (header, then the diff of an empty expectation against what the
    target did): the `+` lines of a block are that row's action stream."""
    result: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in out.splitlines():
        plain = re.sub(r"\x1b\[[0-9;]*m", "", line)
        m = re.match(rf"^\s*\S+ {family}(?:/(?P<id>[A-Za-z0-9_-]+))? ", plain)
        if m:
            current = result.setdefault(m["id"] or family, [])
        elif current is not None and re.match(r"^ {8}\+(?!\+\+)", plain):
            current.append(plain[9:])
    return result


def fixture_dirs(family: str) -> list[str]:
    """The actions-mode fixtures of a family, as paths under `fixtures/` (`family` or `family/<leg>`)."""
    root = REPLAY / "fixtures" / family
    own = [family] if (root / "fixture.yaml").exists() else []
    return own + sorted(f"{family}/{p.parent.name}" for p in root.glob("*/fixture.yaml"))


def action_streams(target: Path, fixtures: list[str], member: str = "agents/agent-session.sh", empty: bool = True,
                   ground_rules: Path | None = REPO / "agents" / "ground-rules.md",
                   extra_files: dict[str, Path] | None = None) -> dict[str, tuple[int, list[str]]]:
    """fixture path → (run.sh's exit code, its action stream) for actions-mode fixtures, each run from a throwaway
    copy of the harness with `target` at `member` and `ground_rules` copied, not edited, to `agents/ground-rules.md`.
    With `empty` the recorded expectations are emptied, so run.sh prints what the target DID; without it, run.sh judges.
    `extra_files`: copy-relative path → a checkout file copied, unedited, into the throwaway copy."""
    import os

    result: dict[str, tuple[int, list[str]]] = {}
    with tempfile.TemporaryDirectory(prefix="launch-compare-") as tmp:
        root = Path(tmp)
        (root / "agents").mkdir()
        shutil.copytree(REPLAY, root / "agents" / "replay", symlinks=True)
        shutil.copyfile(target, root / member)
        if ground_rules is not None:
            shutil.copyfile(ground_rules, root / "agents" / "ground-rules.md")
        for dest, src in (extra_files or {}).items():
            shutil.copyfile(src, root / dest)
        env = {**os.environ, "LAUNCH_COMPARE_DIR": str(COMPARE), "LAUNCH_PYTHON": sys.executable,
               "PYTHONPATH": str(ISLAND / "src")}
        for fx_path in fixtures:
            fx = root / "agents" / "replay" / "fixtures" / fx_path
            if empty:
                for tpl in (fx / "expected").glob("*.txt"):
                    tpl.write_text("", encoding="utf-8")
            proc = subprocess.run(["bash", str(root / "agents" / "replay" / "run.sh"), str(fx)],
                                  cwd=root, capture_output=True, text=True, check=False, env=env)
            result[fx_path] = (proc.returncode, parse_actions(proc.stdout + proc.stderr))
    return result


def parse_actions(out: str) -> list[str]:
    """An actions-mode fixture's block under run.sh's `<mark> <name> (actions)` header: its `+` lines."""
    stream: list[str] = []
    inside = False
    for line in out.splitlines():
        plain = re.sub(r"\x1b\[[0-9;]*m", "", line)
        if re.match(r"^\s*\S+ \S+ \(actions\)", plain):
            inside = True
        elif inside and re.match(r"^ {8}\+(?!\+\+)", plain):
            stream.append(plain[9:])
    return stream


def holds(target: Path, fixtures: list[str], member: str = "agents/agent-session.sh",
          extra_files: dict[str, Path] | None = None) -> dict[str, bool]:
    """fixture path → does run.sh report it holds against its recorded stream (target at `member`, expectations in place)."""
    return {fx: rc == 0 for fx, (rc, _) in action_streams(target, fixtures, member, empty=False, extra_files=extra_files).items()}
