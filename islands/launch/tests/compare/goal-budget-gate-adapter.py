"""Command-line shim from the `goal-budget-gate` replay clause to `goal_step.goal_step`.

  <slug> <issue> <goal> <parser>, and the ledger on descriptor 3
      the dispatched issue is `<slug>#<issue>`; <goal> is the bridge's GOAL_PARENT; the ledger is what its `gb_ledger` printed (lines
      `<project> <issue> <usd>`); <parser> is the path of `agents/issue_body.py`, called in place.

The reads are the old launcher's calls, made through the `gh` on PATH (the harness's stub):
  the parent read         `gh issue view <goal> --repo <slug> --json body,labels`, handed on once as the parent
                          whose number is <goal> and whose `repository_url` is that of `<slug>`, the fixture's repo;
                          a second parent read fails
  a sub-issue read        `gh api repos/<owner>/<repo>/issues/<k>/sub_issues`, no `Link` header, each item's
                          `state` in lower case and its `body` replaced by one of 2 000 characters, the size
                          the estimate reserves what the bridge's `gb_cap` prints for; a call that fails is a
                          read that fails
  the ledger              each line is the entry of `<org>/<project>#<issue>`; `0.0000` is a subscription ride's
                          entry; no output is a read that fails
  the comments            list, create and patch as the `goal-budget-refusal` adapter makes them
Each line the step answers goes to stderr; a refusal ends with its code; a deferral ends with 3 (no row defers).
It translates: it holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from decimal import Decimal

from launch.goal_children import LedgerEntry
from launch.goal_step import Reads, Writes, goal_step

BODY = "x" * 2000


def _gh(*args: str) -> str:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise OSError(done.stderr)
    return done.stdout


def main(argv: list[str]) -> int:
    slug, issue, goal, parser = argv
    with open(3, encoding="utf-8") as handle:
        ledger_text = handle.read()
    org = slug.split("/")[0]
    parent_asked: list[str] = []

    def read_parent(call: str) -> dict:
        if parent_asked:
            raise OSError(f"a second parent read: {call}")
        parent_asked.append(call)
        answer = json.loads(_gh("issue", "view", goal, "--repo", slug, "--json", "body,labels"))
        return {"number": int(goal), "repository_url": f"https://api.github.com/repos/{slug}",
                "labels": answer["labels"], "body": answer["body"]}

    def read_sub_issues(call: str) -> tuple[list, None]:
        m = re.fullmatch(r"GET /repos/([^/]+/[^/]+)/issues/([0-9]+)/sub_issues(?:\?per_page=100)?", call)
        assert m, call
        items = json.loads(_gh("api", f"repos/{m[1]}/issues/{m[2]}/sub_issues"))
        for item in items:
            item["state"] = str(item["state"]).lower()
            item["body"] = BODY
        return items, None

    def read_ledger(keys: tuple[str, ...]) -> dict[str, LedgerEntry]:
        if not ledger_text.strip():
            raise OSError("the ledger read gave nothing")
        held: dict[str, LedgerEntry] = {}
        for line in ledger_text.splitlines():
            project, number, usd = line.split()
            amount = Decimal(usd)
            held[f"{org}/{project}#{number}"] = LedgerEntry(amount, amount == 0)
        return held

    def list_comments(key: str) -> list[tuple[int, str]]:
        repo, number = key.split("#")
        answer = json.loads(_gh("api", f"repos/{repo}/issues/{number}/comments", "--paginate"))
        return [(c["id"], c.get("body") or "") for c in answer]

    def create(key: str, text: str) -> None:
        repo, number = key.split("#")
        _gh("api", "--method", "POST", f"repos/{repo}/issues/{number}/comments", "-f", f"body={text}")

    def patch(key: str, cid: int, text: str) -> None:
        _gh("api", "--method", "PATCH", f"repos/{key.split('#')[0]}/issues/comments/{cid}", "-f", f"body={text}")

    answer = goal_step(slug, int(issue),
                       Reads(read_parent, read_sub_issues, read_ledger, list_comments),
                       Writes(create, patch), parser)
    for line in answer.lines:
        print(line, file=sys.stderr)
    if answer.deferred:
        print("ADAPTER: the step deferred", file=sys.stderr)
        return 3
    return answer.rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
