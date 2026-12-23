"""A stand-in process for the launch tests (specs/dispatch.md §SCAN-DISPATCH-ATOMIC): NOT a component.

    python tests/launch_standin.py <launcher|harvest|signals> [args…]

Appends one JSON line `{"who", "argv", "stdin", "t"}` to `$STANDIN_LOG`. The launcher exits with the n-th value of
`$STANDIN_EXITS` (comma list) for its n-th call, the harvest stage prints `$STANDIN_HARVEST` (empty: its input line
unchanged), the signals exit 0.
"""

from __future__ import annotations

import json
import os
import sys
import time


def main(argv: list[str]) -> int:
    who, args = argv[0], argv[1:]
    stdin = sys.stdin.read() if who == "harvest" else ""
    log = os.environ["STANDIN_LOG"]
    prior = [json.loads(x) for x in open(log).read().splitlines()] if os.path.exists(log) else []
    n = len([p for p in prior if p["who"] == who])
    with open(log, "a") as f:
        f.write(json.dumps({"who": who, "argv": args, "stdin": stdin, "t": int(time.time())}) + "\n")
    if who == "harvest":
        sys.stdout.write(os.environ.get("STANDIN_HARVEST") or stdin)
    if who == "launcher":
        exits = [int(x) for x in os.environ.get("STANDIN_EXITS", "0").split(",")]
        return exits[min(n, len(exits) - 1)]
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
