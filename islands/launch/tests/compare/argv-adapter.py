"""Command-line shim from the `argv-max-turns` replay family's clause to `argv.py`.

`argv-adapter.py <out> <flag…>` hands the flags to `parse_argv`, writes the exported caps to <out> as
shell assignments (sourced by argv-adapter.sh), prints a refusal's line on stderr and exits with its code.
It translates only: it checks no flag and no value.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

from launch.argv import Refusal, parse_argv


def main(argv: list[str]) -> int:
    out, flags = Path(argv[0]), argv[1:]
    result = parse_argv(flags)
    if isinstance(result, Refusal):
        out.write_text("", encoding="utf-8")
        print(result.stderr, file=sys.stderr)
        return result.rc
    lines = []
    for name, value in (("GOOSE_MAX_TURNS", result.goose_max_turns), ("CLAUDE_MAX_TURNS", result.claude_max_turns)):
        if value is not None:
            lines.append(f"export {name}={shlex.quote(value)}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
