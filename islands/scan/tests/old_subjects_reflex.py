"""The `c9-rearm` family's old subject: the C9 re-arm block of `agents/review-reflex.sh`, composed as `agents/replay/run.sh` composes it."""

from __future__ import annotations

import atexit
import shutil
import tempfile
from pathlib import Path

from .old_subjects import _extract
from .replay import FIXTURES, ROOT, Family, Row

C9_REARM_DIR = FIXTURES / "c9-rearm"
_COMPOSED: dict[str, Path] = {}


def old_rearm(fam: Family, row: Row) -> list[str]:
    """`set -euo pipefail`, the source's config-defaults block if it has one (review-reflex.sh has none), then the
    family's `parts:` in order, run with bash. The composed script is the same for every row."""
    if fam.name not in _COMPOSED:
        source = ROOT / fam.scalars["source"]
        text = "set -euo pipefail\n"
        if "# >>>REPLAY:config-defaults>>>" in source.read_text("utf-8"):
            text += _extract("config-defaults", source) + "\n"
        for part in fam.lists["parts"]:
            kind, _, name = part.partition(":")
            text += (_extract(name, source) if kind == "block" else (fam.dir / name).read_text("utf-8")) + "\n"
        d = Path(tempfile.mkdtemp(prefix="old-rearm-"))
        atexit.register(shutil.rmtree, d, ignore_errors=True)
        (d / "composed.sh").write_text(text, "utf-8")
        _COMPOSED[fam.name] = d / "composed.sh"
    return ["bash", str(_COMPOSED[fam.name])]
