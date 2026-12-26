"""Command-line shim from the `argv-payload` replay clause to the island: `<pod> <limit>`, the command on standard
input. The component measures; its lines go to standard error and its exit code is the shim's. It translates: it
holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import sys

from launch.pod_manifest import command_length


def main(argv: list[str]) -> int:
    pod, limit = argv
    rc, lines = command_length(pod, sys.stdin.buffer.read().decode("utf-8"), int(limit))
    for line in lines:
        sys.stderr.buffer.write(f"{line}\n".encode())
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
