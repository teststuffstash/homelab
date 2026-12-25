"""RETRO-CELL-RUN (specs/cell.md): one cell of a retro as one command.

    python3 -m retro_island.cell --stack S [--series NAME] --cell CELL [--bundle FILE] [--review FILE] [--deep-dive-k K] --log FILE

It joins the built parts and states none of their rules: the run id and the task key (`run_id`), the path and its
transition models (`cell_path`), the ride namespace (`guard_busy`), the report floor (`report_floor`) and the step's
verdict (`cell_step`). Its own are the brief, the ride command and its ceiling, the hand-off, the log and the review.
It reads its templates, harness sources and launcher from its own checkout and starts nothing but the launcher.
Exit 0 = a report or a review, or an empty cell; 1 = `CELL FAILED: …` last on stderr; 2 = `CELL REFUSED: …`.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from retro_island.cell_path import cell_path
from retro_island.cell_step import cell_step
from retro_island.guard_busy import RIDE_NAMESPACE
from retro_island.report_floor import content_lines, is_reason, last_block, read_input, report_floor
from retro_island.run_id import cell_run_id

ROOT = Path(__file__).resolve().parents[4]
LAUNCHER = "agents/agent-session.sh"
RETROS = "docs/agents/retros"
SOURCES = ("agents/coordinator/README.md", "agents/estimate_budget.py")
SOURCE_LINES = 60
MAIN_REPO = {"platform": "teststuffstash/homelab", "oracle": "teststuffstash/oracle-fleet", "sleep": "teststuffstash/sleep-tracking"}
# A harness's ride command, less its message. The pod's shell reads CLAUDE_MAX_TURNS.
RIDE_COMMAND = {
    "claude": "claude -p --dangerously-skip-permissions --max-turns ${CLAUDE_MAX_TURNS:-200}",
    "goose": "GOOSE_MAX_TOKENS=16384 goose run --text",
}
CEILING_BYTES = 131072  # Linux MAX_ARG_STRLEN: one argv string, its NUL included
GATEWAY_ENV = {"AGENT_GATEWAY": "sessions", "AGENT_GATEWAY_ROLE": "retro", "AGENT_GATEWAY_FALLBACK_EXIT": "75"}
SUBSCRIPTION_HARNESS = "claude"  # the one old-proxy ride that needs no OpenRouter key
REVIEW_BEGIN, REVIEW_END = "BEGIN-RETRO-REVIEW", "END-RETRO-REVIEW"
_PLACEHOLDER = re.compile(r"\{\{([^{}\n]*)\}\}")


class CellFailed(RuntimeError):
    """A step failed; the run ends there."""


class CellRefused(RuntimeError):
    """A usage error, or a cell that step 1 refuses."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        raise CellRefused(f"usage: {message}")


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    ap = _Parser(prog="python3 -m retro_island.cell", allow_abbrev=False, add_help=False)
    for name in ("--stack", "--cell", "--log"):
        ap.add_argument(name, required=True)
    ap.add_argument("--series", default="")
    ap.add_argument("--bundle")
    ap.add_argument("--review")
    ap.add_argument("--deep-dive-k", default="8")
    a = ap.parse_args(argv)
    a.named = a.series not in ("", a.stack)
    if not a.log:
        ap.error("--log is empty")
    if not re.fullmatch(r"([a-z]+(:[^ ]+)?)?", a.cell):
        ap.error(f"--cell {a.cell!r} is neither <harness> nor <harness>:<model>")
    if not re.fullmatch(r"[a-z0-9-]*", a.series):
        ap.error(f"--series {a.series!r} must match [a-z0-9-]+")
    if not re.fullmatch(r"[0-9]*[1-9][0-9]*", a.deep_dive_k):
        ap.error(f"--deep-dive-k {a.deep_dive_k!r} is no positive whole number")
    if a.bundle is None and a.review is None:
        ap.error("--bundle is required without --review")
    if a.bundle is None and a.named:
        ap.error("a named series' cross-review needs --bundle")
    return a


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="surrogateescape")


def _bytes(text: str) -> bytes:
    return text.encode("utf-8", errors="surrogateescape")


def _frozen_run_id(bundle: str, path: str) -> str | None:
    value = json.loads(bundle)
    if not isinstance(value, dict):
        raise CellFailed(f"the bundle {path} is no JSON object")
    run_id = value.get("run_id")
    if run_id is not None and not isinstance(run_id, str):
        raise CellFailed(f"invalid frozen run id: {run_id!r}")
    return run_id


def _counted_run_id(retros: Path, series: str) -> str:
    """`r` and the highest `<N>` of the series' committed reports, plus one."""
    report = re.compile(rf"[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}-{re.escape(series)}-r([0-9]+)-.+\.md")
    names = os.listdir(retros) if retros.is_dir() else []
    return f"r{max((int(m[1]) for name in names if (m := report.fullmatch(name))), default=0) + 1}"


def _excerpts(root: Path) -> str:
    out = ""
    for source in (root / s for s in SOURCES):
        if not source.is_file():
            continue
        lines = _text(source).split("\n")
        if lines[-1] == "":
            lines.pop()
        body = "".join(line + "\n" for line in lines[:SOURCE_LINES])
        out += f"### {source.name} (excerpt)\n```\n{body}```\n\n"
    return out


def _brief(template: Path, values: Mapping[str, str]) -> str:
    """The template without its header, each placeholder replaced once: a value is never read for placeholders."""
    text = _text(template)
    _header, end, rest = text.partition("-->")

    def value(match: re.Match) -> str:
        if match[1] not in values:
            raise CellFailed(f"{template.name} holds {match[0]}, which has no value in this run")
        return values[match[1]]

    return _PLACEHOLDER.sub(value, rest.lstrip() if end else text)


class _Log:
    """The ride log and the command's stdout, written together as the lines come."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.mid_line = False

    def say(self, data: bytes) -> None:
        sys.stdout.flush()
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        self.mid_line = not data.endswith(b"\n")

    def hand_off(self, line: str, argv: list[str], env: Mapping[str, str]) -> int:
        """Write the command's line, start the launcher in this process group and tee what it prints; its exit code."""
        with open(self.path, "ab") as log:

            def write(data: bytes) -> None:
                log.write(data)
                log.flush()
                self.say(data)

            write((b"\n" if self.mid_line else b"") + _bytes(line + "\n"))
            with subprocess.Popen(argv, env=dict(env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                while chunk := child.stdout.read1(65536):
                    write(chunk)
        return child.returncode if child.returncode >= 0 else 128 - child.returncode


def _review(log: str) -> str | None:
    """The last complete review block with at least one content line, or None."""
    if REVIEW_BEGIN not in log or REVIEW_END not in log:
        return None
    block = last_block(log, REVIEW_BEGIN, REVIEW_END)
    return block if content_lines(block) >= 1 else None


def _run(a: argparse.Namespace, root: Path, environ: Mapping[str, str]) -> None:
    """The seven steps, in order."""
    log = _Log(Path(a.log))
    log.path.unlink(missing_ok=True)  # the log holds this run alone

    # 1. the cell
    if not a.cell:
        return
    harness = a.cell.partition(":")[0]
    if a.stack not in RIDE_NAMESPACE:
        raise CellRefused(f"unknown stack {a.stack!r}: no ride namespace")
    if harness not in RIDE_COMMAND:
        raise CellRefused(f"harness {harness!r} has no ride command")
    # the path's own refusal, asked with a stand-in hand-off before anything is read
    if cell_path(a.stack, a.cell, False, "r1", lambda _harness, _task: 0).rc == 2:
        raise CellRefused(f"--cell {a.cell} names a model on the platform stack — the gateway serves the model")

    # 2. the run id
    series = a.series or a.stack
    retros = root / RETROS
    values = {"STACK": a.stack, "MAIN_REPO": MAIN_REPO[a.stack], "DEEP_DIVE_K": str(int(a.deep_dive_k))}
    frozen = None
    if a.bundle is not None:
        bundle = _text(Path(a.bundle))
        frozen = _frozen_run_id(bundle, a.bundle)
        values["LEDGER_JSON"] = bundle.strip()
    run_id = values["RUN_ID"] = cell_run_id(frozen, _counted_run_id(retros, series))

    # 3. the reviewed report
    cross = a.review is not None
    if cross:
        text = read_input(a.review)
        report = "empty" if text is None else report_floor(text, "report")
        if is_reason(report):
            raise CellFailed(f"--review {a.review} is no report ({report})")
        values["REPORT"] = report

    # 4. the brief
    template = "CROSS-REVIEW.md" if cross else "SERIES-BRIEF.md" if a.named else "BRIEF.md"
    if a.named:
        values["SERIES"] = series
    values["HARNESS_SRC"] = _excerpts(root)
    brief = _bytes(_brief(retros / template, values))

    # 5. the payload
    wanted = "review" if cross else "report"
    message = f"Read /tmp/retro-brief.md and execute it exactly. Your final message must contain the complete {wanted} between the markers it specifies."
    ride = f"printf '%s' '{base64.b64encode(brief).decode('ascii')}' | base64 -d > /tmp/retro-brief.md; {RIDE_COMMAND[harness]} '{message}'"
    size = len(_bytes(ride))
    if size >= CEILING_BYTES:
        raise CellFailed(
            f"the ride command of {a.stack} {run_id} is {size} bytes, at or over the {CEILING_BYTES} of one argument "
            f"(brief {len(brief)} bytes; what grows it: the bundle, --deep-dive-k, the harness excerpts, the reviewed report)"
        )

    # 6. the hand-off
    env = dict(environ)
    if template == "SERIES-BRIEF.md":  # that brief ends in a pull request
        env["AGENT_PR_OPEN"] = "1"
        env.pop("RETRO_GH_SECRET", None)
    launcher = ["bash", str(root / LAUNCHER), RIDE_NAMESPACE[a.stack]]
    codes: list[int] = []

    def gateway(harness: str, task: str) -> int:
        line = f"→ {a.stack} {run_id} cell {harness} (role retro — the gateway serves the model) — brief {len(brief)} bytes"
        argv = [*launcher, "--harness", harness, "--task", task, "--run", ride]
        codes.append(log.hand_off(line, argv, env | GATEWAY_ENV))
        return codes[-1]

    path = cell_path(a.stack, a.cell, cross, run_id, gateway, series=series if a.named else None)
    if path.old_proxy:
        old_harness, model = path.old_proxy
        secret = env.get("RETRO_OPENROUTER_SECRET", "")
        if not secret and old_harness != SUBSCRIPTION_HARNESS:
            after = f" after the gateway hand-off exited {codes[-1]}" if codes else ""
            raise CellFailed(f"an old-proxy {old_harness} ride needs RETRO_OPENROUTER_SECRET, the command mints no key{after}")
        line = f"→ {a.stack} {run_id} cell {old_harness}:{model} — brief {len(brief)} bytes"
        argv = [*launcher, "--harness", old_harness, "--model", model, "--task", path.task]
        argv += ["--openrouter-secret", secret] if secret else []
        old_env = {name: value for name, value in env.items() if name not in GATEWAY_ENV}
        codes.append(log.hand_off(line, [*argv, "--run", ride], old_env))

    # 7. the log and the verdict
    rc, text = codes[-1], _text(log.path)
    if cross:
        found = _review(text) if rc == 0 else None
        missing = f"no review between {REVIEW_BEGIN} and {REVIEW_END}"
    else:
        step = cell_step(a.cell, lambda: (rc, text))
        found = report_floor(text, "log") if step.phase == "Succeeded" else None
        missing = f"no report ({step.reason})"
    if found is None:
        raise CellFailed(f"the hand-off exited {rc}" if rc != 0 else f"{missing}; the hand-off exited 0")
    newline = "\n" if log.mid_line else ""
    log.say(_bytes(f"{newline}cell self-check: {a.cell} produced a {wanted} ({len(_bytes(found))} bytes)\n"))


def _last_line(word: str, error: Exception) -> None:
    sys.stdout.flush()
    print(f"CELL {word}: {' '.join(str(error).split())}", file=sys.stderr)


def main(argv: list[str] | None = None, *, root: Path = ROOT, env: Mapping[str, str] | None = None) -> int:
    """The command. `root` = the checkout it reads and whose launcher it starts; `env` = what the hand-off gets."""
    try:
        _run(_arguments(argv), root, os.environ if env is None else env)
    except CellRefused as refused:
        _last_line("REFUSED", refused)
        return 2
    except (CellFailed, OSError, ValueError) as failed:
        _last_line("FAILED", failed)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
