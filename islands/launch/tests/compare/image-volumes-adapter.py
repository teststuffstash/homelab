"""Command-line shim from the `image-volumes` replay family's `resolve_image_volumes` clause to the island.

  <out> set <text>   `IV_CLAIM_JSON` is set to <text>: text that parses as JSON is the claim's `fixer.imageVolumes`
                     value, text that does not is that text, a string
  <out> unset        `IV_CLAIM_JSON` is not set: a claim that declares no `fixer.imageVolumes`

The registry is the fixture's `iv_probe` function (exported by the clause), called with the reference cut as the old
clause cuts it — host before the first `/`, repository between it and the `@`, digest after the `@`; a call that
fails is a reference the registry does not serve. `IV_CARD` is the lines `card_facts.py` gives, each ended by a line
break; `IV_MOUNT` and `IV_VOLUME` are left empty: the island has no source for them. Written to <out> as shell
assignments. It translates: it holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from launch.card_facts import image_volume_lines
from launch.image_volumes import image_volume_outcomes


def _claim(mode: str, text: str) -> dict[str, Any]:
    if mode == "unset":
        return {}
    try:
        return {"imageVolumes": json.loads(text)}
    except ValueError:
        return {"imageVolumes": text}


def _served(reference: str) -> bool:
    host, _, rest = reference.partition("/")
    repo, _, digest = rest.partition("@")
    return subprocess.run(["bash", "-c", 'iv_probe "$@"', "iv_probe", host, repo, digest], check=False).returncode == 0


def main(argv: list[str]) -> int:
    out, mode, text = argv[0], argv[1], (argv[2] if len(argv) > 2 else "")
    lines = image_volume_lines(image_volume_outcomes(_claim(mode, text), _served))
    card = "".join(f"{ln}\n" for ln in lines)
    Path(out).write_text(f"IV_CARD={shlex.quote(card)}\nIV_MOUNT=''\nIV_VOLUME=''\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
