"""The five facts of an issue from one read (specs/github-grammar.md §SCAN-GH-ONE-BLOCK).

    python -m scan_island.item_facts <owner/repo> <n>

One `gh api repos/<owner/repo>/issues/<n>` read; class and budget come from the machine block through the one
parser (`agents/issue_body.py json`, never a parser of this island's own), admission / state / verdict from the
labels. One JSON line on standard output, exit 0; the reader writes nothing. A block the parser refuses holds
(`HELD: …`, exit 3); an unreadable issue or parser prints `UNREADABLE: …` (exit 4) and no default is substituted.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import gh
from .strict import Nullable, lacking

# The fields of the issue read that github-grammar.schema.json requires (`/properties/issue_read`).
ISSUE_READ = {"number": int, "labels": [{"name": str}], "body": Nullable(str)}
STATES = ("in-progress", "review", "blocked", "done", "error", "arbitrate")
VERDICTS = ("validated", "reverted", "abandoned")


def _parser() -> Path:
    """`SCAN_ISSUE_BODY` when set, else `agents/issue_body.py` under the checkout's root (the directory holding `islands/`)."""
    named = os.environ.get("SCAN_ISSUE_BODY")
    if named:
        return Path(named)
    root = next((p for p in Path(__file__).resolve().parents if (p / "islands").is_dir()), Path(__file__).resolve().parents[4])
    return root / "agents" / "issue_body.py"


def main(slug: str, n: str) -> int:
    item = f"{slug}#{n}"

    def unreadable(what: str) -> int:
        print(f"UNREADABLE: {item} {what}")
        return 4

    result = gh.run("api", f"repos/{slug}/issues/{n}")
    if result.returncode:
        tail = result.stderr[-200:].replace("\n", " ").rstrip() or "no stderr"
        return unreadable(f"gh api repos/{slug}/issues/{n} failed: {tail}")
    try:
        data = json.loads(result.stdout)
    except ValueError:
        return unreadable("the issue read returned no parseable issue object")
    missing = lacking(data, ISSUE_READ)
    if missing:
        return unreadable(f"the issue read answered {missing}")
    body = data["body"] or ""

    parser = _parser()
    if not parser.is_file():  # CPython exits 2 on a script it cannot open — never let that read as a hold
        return unreadable(f"the body parser {parser} is absent")
    try:
        parsed = subprocess.run(
            [sys.executable, str(parser), "json", "--ref", item], input=body, capture_output=True, text=True, check=False
        )
    except OSError as e:
        return unreadable(f"the body parser could not run: {e}")
    if parsed.returncode == 2:
        message = " ".join(parsed.stderr.split()) or "the parser refused the block"
        print(f"HELD: {item} {message}")
        return 3
    if parsed.returncode:
        return unreadable(f"the body parser exited {parsed.returncode}")
    try:
        keys = json.loads(parsed.stdout)
    except ValueError:
        return unreadable("the body parser answered no parseable JSON")
    if not isinstance(keys, dict):
        return unreadable("the body parser answered no object")
    if parsed.stderr:  # the parser's LEGACY-GRAMMAR meter passes through
        sys.stderr.write(parsed.stderr)

    names = {label["name"] for label in data["labels"]}
    facts = {
        "admission": "queued" if "agent/queued" in names else "inert",
        "class": keys.get("Class"),
        "budget": keys.get("Budget"),
        "state": [s for s in STATES if f"agent/{s}" in names],
        "verdict": [v for v in VERDICTS if f"goal/{v}" in names],
    }
    print(json.dumps(facts))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
