"""Command-line shim from the `specs-process` replay family's clauses to the island.

  volume <out> <ref> <parser> <org> <project> <base_ref> <footprint.sh> <specs-json> <extra-json>
                     the issue body on stdin; `SPECS_PROCESS=<state>` as a shell assignment to <out>; the body read's
                     meter / degrade lines on stderr; a refusal: its line on stderr and its code
  card <state>       the card's spec-process line on stdout, nothing for a state with no line

The claim: an empty <specs-json> is a claim with no `specs` field, an empty <extra-json> one with no `extraSpecs`;
otherwise the text is the JSON value of the field. The footprint is `Touches:` read by `base_read.py`. A file is read by
the old launcher's `gh api` call through the fixture's `gh`; an image by the fixture's `iv_digest_of`, called with the
reference cut into host, repository and tag. It translates: it holds the text of no line and makes no choice a row of
the page makes. `IV_MOUNT`, `IV_VOLUME` and `IV_CARD` are not its: the island has no source for them.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

from launch.base_read import Refusal, read_key
from launch.card import specs_process_line
from launch.specs_process import specs_process


def main(argv: list[str]) -> int:
    if argv[0] == "card":
        line = specs_process_line(argv[1])
        if line is not None:
            print(line)
        return 0
    assert argv[0] == "volume", argv[0]
    out, ref, parser, org, project, base_ref, footprint, specs_json, extra_json = argv[1:]
    got = read_key("Touches", ref, sys.stdin.read(), parser)
    if isinstance(got, Refusal):
        Path(out).write_text("", encoding="utf-8")
        print(got.stderr, file=sys.stderr)
        return got.rc
    for line in got.stderr:
        print(line, file=sys.stderr)

    def reaches(touches: str, roots: str) -> bool:
        return subprocess.run(["bash", "-c", 'source "$1"; fp_conflict "$2" "$3"', "_", footprint, touches, roots],
                              check=False).returncode == 0

    def read_pin(path: str) -> str:
        done = subprocess.run(
            ["gh", "api", f"repos/{org}/{project}/contents/{path}?ref={base_ref}", "-H", "Accept: application/vnd.github.raw"],
            capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise OSError(path)
        return done.stdout

    def manifest(image: str) -> str | None:
        host, _, rest = image.partition("/")
        repo, _, tag = rest.partition(":")
        done = subprocess.run(["bash", "-c", 'iv_digest_of "$@"', "iv_digest_of", host, repo, tag],
                              capture_output=True, text=True, check=False)
        return done.stdout.strip() or None if done.returncode == 0 else None

    specs = json.loads(specs_json) if specs_json else None
    extra = json.loads(extra_json) if extra_json else []
    state = specs_process(specs, got.value or "", reaches, read_pin, manifest, extra).state
    Path(out).write_text(f"SPECS_PROCESS={shlex.quote(state)}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
