"""Command-line shim from the `preflight-malformed-block` and `base-arm-authoring` replay families' clauses to
`base_read.py` (and `arm.py` for the arming line).

  get <key> <ref> <parser>                       body on stdin: the value on stdout, meter / degrade lines on stderr, exit 0;
                                                 a refusal: nothing printed, exit 1
  refuse <ref>                                   the refusal's one line on stderr, exit with its code
  base <out> <ref> <parser> <issue> <base_ref> <no_arm>
                                                 body on stdin: the arming lines on stdout, the meter / degrade lines on
                                                 stderr, `BASE_REF` / `NO_ARM` as shell assignments to <out>; a refusal:
                                                 its line on stderr and its code

It translates: it holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

from launch.arm import arm_lines, base_and_no_arm
from launch.base_read import Refusal, read_base, read_key, refusal


def main(argv: list[str]) -> int:
    verb, args = argv[0], argv[1:]
    if verb == "refuse":
        r = refusal(args[0])
        print(r.stderr, file=sys.stderr)
        return r.rc
    if verb == "get":
        key, ref, parser = args
        got = read_key(key, ref, sys.stdin.read(), parser)
        if isinstance(got, Refusal):
            return got.rc
        if got.value is not None:
            print(got.value)
        for line in got.stderr:
            print(line, file=sys.stderr)
        return 0
    assert verb == "base", verb
    out, ref, parser, issue, base_ref, no_arm = args
    got = read_base(ref, sys.stdin.read(), parser)
    if isinstance(got, Refusal):
        Path(out).write_text("", encoding="utf-8")
        print(got.stderr, file=sys.stderr)
        return got.rc
    flag_ref = None if base_ref == "master" else base_ref
    for line in arm_lines(flag_ref, got.declared, "fix", no_arm != "", int(issue)):
        print(line)
    for line in got.stderr:
        print(line, file=sys.stderr)
    base, derived = base_and_no_arm(flag_ref, got.declared, "fix", no_arm != "")
    Path(out).write_text(f"BASE_REF={shlex.quote(base)}\nNO_ARM={shlex.quote(derived)}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
