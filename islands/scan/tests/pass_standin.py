"""A copy of `islands/scan/src` in which chosen stages of the pass are stand-in processes at their own module path (the module stays importable: only a run of it as a process is the stand-in).

A stand-in records its arguments and standard input (one JSON line per call, appended to the file `STANDIN_LOG`) and prints what the
spec file `STANDIN_SPEC` (JSON: module → {"stdout", "stderr", "rc"}) gives its module — nothing, with exit 0, when the file gives it none.
A hold stand-in (`echo` in the spec) prints its input. A stand-in with `reads` (a list of `gh` argument lists) makes them and records each answer. The copy is made once per test process.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

ISLAND = Path(__file__).resolve().parents[1]
SRC = ISLAND / "src"
CHECKOUT = ISLAND.parents[1]
QUIET = (
    "scan_island.scan.prs.arbitrate",
    "scan_island.scan.prs.ci_red",
    "scan_island.scan.clauses.merged_closeout",
    "scan_island.scan.prs.assembly",
    "scan_island.scan.clauses.goal_lane",
)
STUB = '''"""A stand-in stage (tests/pass_standin.py)."""
import json
import os
import sys


def main(module):
    spec = {}
    if os.environ.get("STANDIN_SPEC"):
        spec = json.loads(open(os.environ["STANDIN_SPEC"], encoding="utf-8").read())
    mine = spec.get(module, {})
    text = sys.stdin.read()
    record = {"module": module, "args": sys.argv[1:], "stdin": text}
    if mine.get("reads"):  # each read through the island's transport
        from scan_island import gh

        record["answers"] = [gh.run(*read).stdout for read in mine["reads"]]
    if os.environ.get("STANDIN_LOG"):
        with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\\n")
    sys.stdout.write(text if mine.get("echo") else mine.get("stdout", ""))
    sys.stderr.write(mine.get("stderr", ""))
    return mine.get("rc", 0)
'''
_COPIES: dict[tuple[str, ...], Path] = {}


def path_of(modules: tuple[str, ...] = QUIET) -> str:
    """The PYTHONPATH entry of a copy of src with `modules` replaced by stand-ins."""
    if modules not in _COPIES:
        root = Path(tempfile.mkdtemp(prefix="pass-standin-"))
        # the stages find the checkout's other files from their own location: the copy sits at the same depth, the rest of the checkout is linked in
        for entry in CHECKOUT.iterdir():
            if entry.name not in ("islands", ".git"):
                (root / entry.name).symlink_to(entry)
        src = root / "islands" / "scan" / "src"
        shutil.copytree(SRC, src, ignore=shutil.ignore_patterns("__pycache__"))
        (root / "islands" / "scan" / "specs").symlink_to(ISLAND / "specs")
        pkg = src / "scan_island"
        (pkg / "_standin.py").write_text(STUB, "utf-8")
        for module in modules:
            target = src / (module.replace(".", "/") + ".py")
            if not target.exists():  # a package run as `-m`: its `__main__`
                target = src / module.replace(".", "/") / "__main__.py"
            text = target.read_text("utf-8")
            hook = f'if __name__ == "__main__":  # the stand-in: run as a process, the module is not itself\n    import sys\n\n    from scan_island._standin import main\n\n    sys.exit(main("{module}"))\n'
            marker = "from __future__ import annotations\n"
            assert marker in text, module
            target.write_text(text.replace(marker, marker + hook, 1), "utf-8")
        _COPIES[modules] = src
    return str(_COPIES[modules])


def calls(log: Path) -> list[dict]:
    return [json.loads(x) for x in log.read_text("utf-8").splitlines()] if log.exists() else []
