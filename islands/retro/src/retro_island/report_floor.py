"""RETRO-REPORT-FLOOR (specs/cell.md): what a retro report is.

Same definitions as the old member `agents/retro-report-floor.sh`. The functions are pure; `main` is the command over them.
"""

from __future__ import annotations

import re
import sys

BEGIN = "BEGIN-RETRO-REPORT"
END = "END-RETRO-REPORT"
FLOOR = 20

_NON_CONTENT = re.compile(r"^[ \t\r\n\f\v]*$|^#")


def _lines(text: str) -> list[str]:
    """Split on `\\n` only (awk/grep records), never `\\r`, `\\f` or U+2028; the trailing empty piece is dropped."""
    parts = text.split("\n")
    if parts[-1] == "":
        parts.pop()
    return parts


def _last_block(log: str) -> str:
    """The LAST complete BEGIN/END block, markers and inter-block text dropped (the old awk pass)."""
    buf: list[str] = []
    last: list[str] = []
    inside = False
    for line in _lines(log):
        if BEGIN in line:
            buf, inside = [], True
        elif END in line:
            inside, last, buf = False, buf, []
        elif inside:
            buf.append(line + "\n")
    return "".join(last)


def content_lines(text: str) -> int:
    """Lines that are neither whitespace-only nor start with `#` in column 0."""
    return sum(1 for line in _lines(text) if not _NON_CONTENT.match(line))


def report_floor(text: str, kind: str) -> str:
    """Return the report, or exactly one reason line: `no-markers`, `empty`, `under-floor: N content lines < 20`.

    `kind` is the caller's declaration: `log` (a ride log, both marker strings required) or `report` (used as-is).
    """
    if kind == "log":
        if BEGIN not in text or END not in text:
            return "no-markers"
        report = _last_block(text)
    elif kind == "report":
        report = text
    else:
        raise ValueError(f"kind must be 'log' or 'report', not {kind!r}")
    if not report:
        return "empty"
    n = content_lines(report)
    if n < FLOOR:
        return f"under-floor: {n} content lines < {FLOOR}"
    return report


def is_reason(result: str) -> bool:
    """True when `result` is a reason line rather than a report."""
    return result in ("no-markers", "empty") or result.startswith("under-floor: ")


USAGE = "usage: python3 -m retro_island.report_floor <in> <out> <log|report>"


def main(argv: list[str] | None = None) -> int:
    """The command: `<in> <out> <log|report>`, the arguments of `agents/retro-report-floor.sh`.

    A report is written to `<out>` (exit 0); a reason is the one stderr line (exit 1, `<out>` untouched);
    fewer than three arguments, or a kind that is neither `log` nor `report`, is usage (exit 2).
    """
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 3 or args[2] not in ("log", "report"):
        print(USAGE, file=sys.stderr)
        return 2
    src, out, kind = args[0], args[1], args[2]
    try:
        with open(src, encoding="utf-8", errors="surrogateescape", newline="") as f:
            text = f.read()
    except OSError:
        text = None
    result = "empty" if text is None else report_floor(text, kind)
    if is_reason(result):
        print(result, file=sys.stderr)
        return 1
    with open(out, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
