"""The structural hold (SCAN-HOLD-STRUCTURAL, specs/scan-decision.md).

    python -m scan_island.scan.holds.structural <owner/repo>

Reads `unit <unit> <base>` lines on standard input and prints each one unchanged, or — for a `queued-dispatch`
unit whose footprint lands on the pin-only GUARDED set, is operator-lane, or lands on the GOVERNANCE set — the
`hold structural <reason> <owner/repo>#<n>` line that replaces it. Overlap is `fp_conflict_strict` and the
classification is `classify_touches_repo`, both of `agents/footprint.sh`, run in bash. Writes nothing to GitHub.
For another repository only the guarded set is tested: the `GUARD_SET:` line of its `.github/workflows/ci.yaml`,
read through the contents API once, and only when a `queued-dispatch` unit is on standard input. An unreadable read:
nothing on standard output, `UNREADABLE: ` on standard error, exit 4.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from ... import gh
from ...strict import lacking
from ..snapshot import read_or_exit
from .footprint import CLAUSE, UNIT_ISSUE_SHAPE, footprint_of, footprint_script, unreadable

HOMELAB = "teststuffstash/homelab"
REMOTE_CI = ".github/workflows/ci.yaml"


def unescape(part: str) -> str:
    return re.sub(r"\\(.)", r"\1", part, flags=re.S)


def declaration(path: Path, prefix: str) -> str | None:
    """The text between the first and last `'` of the first line starting `prefix`; None when unreadable."""
    try:
        text = path.read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    for line in text.splitlines():
        if line.startswith(prefix):
            if line.count("'") < 2:
                return None
            return line[line.index("'") + 1 : line.rindex("'")]
    return None


def guarded_set(root: Path) -> list[str] | None:
    named = os.environ.get("SCAN_PIN_ONLY_LINT")
    inner = declaration(Path(named) if named else root / "scripts" / "pin-only-lint.sh", "GUARDED=")
    if inner is None:
        return None
    return [p for p in (unescape(x) for x in inner.split("|")) if p] or None


def remote_guarded_set(repo: str) -> list[str] | None:
    """The paths of the first `GUARD_SET:` line of the repository's `ci.yaml`, read through the contents API.

    [] when nothing is declared (no such line, a line with no path, or the file is missing: HTTP 404); None when the read fails
    otherwise or answers something that is not a file's content.
    """
    r = gh.run("api", f"repos/{repo}/contents/{REMOTE_CI}")
    if r.returncode:
        return [] if "(HTTP 404)" in r.stderr else None
    try:
        answer = json.loads(r.stdout)
        if not isinstance(answer, dict) or answer.get("type") != "file" or answer.get("encoding") != "base64":
            return None
        text = base64.b64decode(answer["content"]).decode("utf-8")
    except (ValueError, KeyError, TypeError, binascii.Error):
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("GUARD_SET:"):
            return stripped.removeprefix("GUARD_SET:").split()
    return []


def governance_set(root: Path) -> list[str] | None:
    named = os.environ.get("CLASSIFY_GOVERNANCE_LINT")
    inner = declaration(Path(named) if named else root / "scripts" / "governance-lint.sh", "GOVERNANCE=")
    if inner is None:
        return None
    inner = inner.removeprefix("^(").removesuffix(")")
    parts = []
    for x in inner.split("|"):
        x = unescape(x.removesuffix("$"))
        if x:
            parts.append(x)
    return parts or None


def bash(repo: str, what: str, script: str, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["bash", "-c", script, "bash", *args], capture_output=True, text=True, check=False)
    except OSError as e:
        raise unreadable(repo, f"{what} could not run: {e}") from e


def kept_entries(footprint: str) -> list[str]:
    entries = [e.strip() for e in footprint.split(",")]
    return [e for e in entries if e.split("*", 1)[0] != ""]


def overlapping(repo: str, fp_sh: Path, footprint: str, paths: list[str]) -> list[str]:
    kept = kept_entries(footprint)
    if not kept:
        return []
    joined = ",".join(kept)
    hits = []
    for path in paths:
        r = bash(repo, "fp_conflict_strict", '. "$1"; fp_conflict_strict "$2" "$3"', str(fp_sh), joined, path)
        if r.returncode not in (0, 1):
            raise unreadable(repo, f"fp_conflict_strict exited {r.returncode}")
        if r.returncode == 0:
            hits.append(path)
    return hits


def operator_lane(repo: str, fp_sh: Path, footprint: str) -> bool:
    r = bash(repo, "classify_touches_repo", '. "$1"; classify_touches_repo "$2" "$3"', str(fp_sh), repo, footprint)
    if r.returncode != 0:
        raise unreadable(repo, f"classify_touches_repo exited {r.returncode}")
    return r.stdout.strip() == "codeowner-author"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.holds.structural")
    ap.add_argument("repo")
    repo = ap.parse_args(argv).repo
    remote = repo != HOMELAB
    snapshot = read_or_exit(repo)
    by_number = {i["number"]: i for i in snapshot.issues}
    lines = sys.stdin.read().splitlines()
    fp_sh = footprint_script()
    root = fp_sh.parent.parent
    guarded, governance = (None, None) if remote else (guarded_set(root), governance_set(root))
    read_remote = False
    out: list[str] = []
    for raw in lines:
        parts = raw.split(" ")
        unit = parts[1].split("|") if len(parts) == 3 and parts[0] == "unit" else []
        if len(unit) < 4 or unit[0] != CLAUSE:
            out.append(raw)
            continue
        found = re.fullmatch(r"issue-([0-9]+)", unit[2])
        if not found:
            raise unreadable(repo, f"the unit {parts[1]!r} names no issue-<n>")
        n = int(found[1])
        if remote and not read_remote:
            guarded, read_remote = remote_guarded_set(repo), True
        issue = by_number.get(n)
        if issue is None:
            out.append(raw)
            continue
        missing = lacking(issue, UNIT_ISSUE_SHAPE)
        if missing:
            raise unreadable(repo, f"the open issue list entry #{n} answered {missing}")
        footprint = footprint_of(repo, issue)
        ref = f"{repo}#{n}"
        if guarded is None:
            out.append(f"hold structural guarded-set-unreadable {ref}")
        elif remote:
            g = overlapping(repo, fp_sh, footprint, guarded)
            out.append(f"hold structural pin-only-guarded {ref} guarded={','.join(g)}" if g else raw)
        elif governance is None:
            out.append(f"hold structural governance-set-unreadable {ref}")
        elif g := overlapping(repo, fp_sh, footprint, guarded):
            out.append(f"hold structural pin-only-guarded {ref} guarded={','.join(g)}")
        elif operator_lane(repo, fp_sh, footprint):
            out.append(f"hold structural operator-lane {ref}")
        elif v := overlapping(repo, fp_sh, footprint, governance):
            out.append(f"hold structural governance {ref} governance={','.join(v)}")
        else:
            out.append(raw)
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
