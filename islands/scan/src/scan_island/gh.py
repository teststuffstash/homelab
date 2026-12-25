"""The island's single GitHub CLI transport."""

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

# The directory a pass keeps its list reads in (SCAN-LANE-WALK, **One pass reads a list once**). scan/run.py sets it for the
# stages before the writers; unset, every read is sent.
KEPT = "SCAN_ISLAND_KEPT_READS"


def run(*args: str, token: str | None = None) -> subprocess.CompletedProcess[str]:
    """`gh <args>`; `token` overrides GH_TOKEN for this one call (the label identity, UPDATER_LABEL_TOKEN)."""
    env = {**os.environ, "GH_TOKEN": token} if token else None
    kept = _kept_file(args) if token is None else None
    if kept is not None and kept.is_file():
        return subprocess.CompletedProcess(["gh", *args], 0, kept.read_bytes().decode("utf-8"), "")
    result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False, env=env)
    if kept is not None and result.returncode == 0:
        _keep(kept, result.stdout)
    return result


def _kept_file(args: tuple[str, ...]) -> Path | None:
    """Where this call's answer is kept: a list read inside a pass, else nowhere."""
    directory = os.environ.get(KEPT)
    if not directory or args[:2] not in (("issue", "list"), ("pr", "list")):
        return None
    return Path(directory) / hashlib.sha256(json.dumps(args).encode()).hexdigest()


def _keep(kept: Path, stdout: str) -> None:
    """Written whole or not at all; an answer that cannot be kept is only read again."""
    try:
        with tempfile.NamedTemporaryFile(dir=kept.parent, delete=False) as part:
            part.write(stdout.encode("utf-8"))
        os.replace(part.name, kept)
    except OSError:
        pass
