"""The launcher's body read — LAUNCH-PREFLIGHT-BODY (specs/dispatch.md).

`read_key(key, ref, body, parser)` asks the one parser (`parser`, the path the launcher looks for
the body parser at) for one key of the issue's body and answers a `KeyRead` — the value (`None`
= the key reads as absent), the `LEGACY-GRAMMAR` meter lines and, for an unreachable parser, the one
WARN line — or a `Refusal` (exit code 1 and the one stderr line
`PREFLIGHT REFUSED: malformed machine block on <ref>`, or for a parser that did not end
`PREFLIGHT REFUSED: the body parser did not end within 10 s on <ref>`). `read_base` is the `Base:` read: the key's
value as the declared base (`master` where none) and whether that base arms. Nothing here reads GitHub,
prints, or ends a process.

Whether the parser is there is decided before it is started (a file at the path), never from its
exit code: the parser started at a path with no file exits 2, the code of a malformed block. The
parser's exit 2 and any exit other than 0 refuse; its own diagnostic line is not passed on. A
parser that is there and cannot be started (`run` raises `OSError`: no process ran) refuses too. A
parser that has not ended within its bound (`run` raises `subprocess.TimeoutExpired`, the parser's
process ended) refuses with a line of its own. `run_process` bounds it at `PARSER_TIMEOUT` seconds.
`Base` is asked in the launcher's own legacy form (`--legacy agent-session`), the other keys in
the parser's own.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

Run = Callable[[Sequence[str], str], tuple[int, str, str]]
"""Start a process: (argv, stdin) -> (exit code, stdout, stderr)."""

LEGACY_VARIANT = {"Base": "agent-session"}
PARSER_TIMEOUT = 10


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


@dataclass
class KeyRead:
    value: str | None
    meter: list[str] = field(default_factory=list)
    warn: list[str] = field(default_factory=list)

    @property
    def stderr(self) -> list[str]:
        """Every line the read puts on stderr."""
        return [*self.warn, *self.meter]


@dataclass
class BaseRead:
    base: str
    arm: bool
    meter: list[str] = field(default_factory=list)
    warn: list[str] = field(default_factory=list)
    declared: str = ""  # the value the body declares; "" = none (`base` is then `master`)

    @property
    def stderr(self) -> list[str]:
        """Every line the read puts on stderr."""
        return [*self.warn, *self.meter]


def arms(base: str) -> bool:
    """A declared base that is `master` or a `goal/**` branch arms; any other does not."""
    return base == "master" or base.startswith("goal/")


def refusal(ref: str) -> Refusal:
    """The refusal of a read of `ref`: a function of the issue alone."""
    return Refusal(1, f"PREFLIGHT REFUSED: malformed machine block on {ref}")


def timeout_refusal(ref: str) -> Refusal:
    """The refusal of a read of `ref` whose parser did not end."""
    return Refusal(1, f"PREFLIGHT REFUSED: the body parser did not end within 10 s on {ref}")


def run_process(argv: Sequence[str], stdin: str) -> tuple[int, str, str]:
    p = subprocess.run(list(argv), input=stdin, capture_output=True, text=True, check=False,
                       timeout=PARSER_TIMEOUT)
    return p.returncode, p.stdout, p.stderr


def read_key(key: str, ref: str, body: str, parser: str, run: Run = run_process) -> KeyRead | Refusal:
    if not Path(parser).is_file():
        return KeyRead(None, warn=[f"WARN: cannot reach the body parser at {parser} — {key} reads as absent"])
    argv = [sys.executable, parser, "get", key, "--ref", ref]
    if key in LEGACY_VARIANT:
        argv += ["--legacy", LEGACY_VARIANT[key]]
    try:
        rc, out, err = run(argv, body)
    except OSError:
        return refusal(ref)
    except subprocess.TimeoutExpired:
        return timeout_refusal(ref)
    if rc != 0:
        return refusal(ref)
    meter = [ln for ln in err.splitlines() if ln.startswith("LEGACY-GRAMMAR")]
    value = out.strip()
    return KeyRead(value or None, meter)


def read_base(ref: str, body: str, parser: str, run: Run = run_process) -> BaseRead | Refusal:
    got = read_key("Base", ref, body, parser, run)
    if isinstance(got, Refusal):
        return got
    base = got.value or "master"
    return BaseRead(base, arms(base), got.meter, got.warn, got.value or "")
