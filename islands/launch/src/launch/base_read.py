"""The launcher's `Base:` read — LAUNCH-PREFLIGHT-BODY (specs/dispatch.md).

`read_base(ref, body, parse)` takes the issue's ref (`<owner/repo>#<n>`), its body text and an
injected parser call `parse(key, ref, body) -> (exit code, stdout, stderr)`, and answers the
declared base, whether the PR arms and the meter lines — or a `Refusal` (exit code 1 and the one
stderr line `PREFLIGHT REFUSED: malformed machine block on <ref>`). It ends no process.

The parser's exit 2 is the malformed block. Not built in this leg: a parser that cannot be
started or exits with another code than 0 or 2 (no row decides it); the parser's own diagnostic
is not passed on.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

Parse = Callable[[str, str, str], tuple[int, str, str]]


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


@dataclass
class BaseRead:
    base: str
    arm: bool
    meter: list[str] = field(default_factory=list)


def arms(base: str) -> bool:
    """A declared base that is `master` or a `goal/**` branch arms; any other does not."""
    return base == "master" or base.startswith("goal/")


def read_base(ref: str, body: str, parse: Parse) -> BaseRead | Refusal:
    rc, out, err = parse("Base", ref, body)
    if rc == 2:
        return Refusal(1, f"PREFLIGHT REFUSED: malformed machine block on {ref}")
    base = out.strip() or "master"
    meter = [ln for ln in err.splitlines() if ln.startswith("LEGACY-GRAMMAR")]
    return BaseRead(base, arms(base), meter)
