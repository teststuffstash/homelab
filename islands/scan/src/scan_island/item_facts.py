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


class Refusal(Exception):
    """The issue is held (exit 3) or unreadable (exit 4): `line` is the one line printed on standard output."""

    def __init__(self, code: int, line: str) -> None:
        super().__init__(line)
        self.code = code
        self.line = line


def parse_body(item: str, body: str) -> tuple[dict, str]:
    """The one parser run: (the parser's answer, its standard error) for `body`.

    Raises `Refusal` for a held block (3) or an unreadable parser (4); writes nothing.
    """

    def unreadable(what: str) -> Refusal:
        return Refusal(4, f"UNREADABLE: {item} {what}")

    parser = _parser()
    if not parser.is_file():  # CPython exits 2 on a script it cannot open — never let that read as a hold
        raise unreadable(f"the body parser {parser} is absent")
    try:
        parsed = subprocess.run(
            [sys.executable, str(parser), "json", "--ref", item], input=body, capture_output=True, text=True, check=False
        )
    except OSError as e:
        raise unreadable(f"the body parser could not run: {e}") from e
    if parsed.returncode == 2:
        message = " ".join(parsed.stderr.split()) or "the parser refused the block"
        raise Refusal(3, f"HELD: {item} {message}")
    if parsed.returncode:
        raise unreadable(f"the body parser exited {parsed.returncode}")
    try:
        keys = json.loads(parsed.stdout)
    except ValueError:
        raise unreadable("the body parser answered no parseable JSON") from None
    if not isinstance(keys, dict):
        raise unreadable("the body parser answered no object")
    return keys, parsed.stderr


def read_and_parse(slug: str, n: str) -> tuple[dict, dict, str, str]:
    """One issue read and one parser run: (the issue object, the parser's answer, the parser's standard error, the body).

    Raises `Refusal` for a held block (3) or an unreadable issue / parser (4); writes nothing.
    """
    item = f"{slug}#{n}"

    def unreadable(what: str) -> Refusal:
        return Refusal(4, f"UNREADABLE: {item} {what}")

    result = gh.run("api", f"repos/{slug}/issues/{n}")
    if result.returncode:
        tail = result.stderr[-200:].replace("\n", " ").rstrip() or "no stderr"
        raise unreadable(f"gh api repos/{slug}/issues/{n} failed: {tail}")
    try:
        data = json.loads(result.stdout)
    except ValueError:
        raise unreadable("the issue read returned no parseable issue object") from None
    missing = lacking(data, ISSUE_READ)
    if missing:
        raise unreadable(f"the issue read answered {missing}")
    body = data["body"] or ""

    keys, parser_stderr = parse_body(item, body)
    return data, keys, parser_stderr, body


def main(slug: str, n: str) -> int:
    try:
        data, keys, parser_stderr, _body = read_and_parse(slug, n)
    except Refusal as r:
        print(r.line)
        return r.code
    if parser_stderr:  # the parser's LEGACY-GRAMMAR meter passes through
        sys.stderr.write(parser_stderr)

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
