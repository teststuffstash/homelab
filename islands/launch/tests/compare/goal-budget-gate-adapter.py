"""Command-line shim from the `goal-budget-gate` replay clause to `goal_step.goal_step`.

  <slug> <issue> <goal> <ledger> <parser>
      the dispatched issue is `<slug>#<issue>`; <goal> is the bridge's GOAL_PARENT; <ledger> is what its `gb_ledger` printed (lines
      `<project> <issue> <usd>`); <parser> is the path of `agents/issue_body.py`, called in place.

The reads are the old launcher's calls, made through the `gh` on PATH (the harness's stub):
  the parent read         `gh issue view <goal> --repo <slug> --json body,labels`, handed on once as the parent
                          whose number is <goal>; a second parent read fails
  a sub-issue read        `gh api repos/<owner>/<repo>/issues/<k>/sub_issues`, no `Link` header, each item's
                          `state` in lower case and its `body` replaced by one of 2 000 characters, the size
                          the estimate reserves what the bridge's `gb_cap` prints for; a call that fails is a
                          read that fails
  the ledger              each line is the entry of `<org>/<project>#<issue>`; `0.0000` is a subscription ride's
                          entry; no output is a read that fails
  the comments            list, create and patch as the `goal-budget-refusal` adapter makes them
A line the step answers goes to stderr; a refusal ends with its code; a deferral ends with 3 (no row defers).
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
    slug, issue, goal, ledger_text, parser = argv
    org = slug.split("/")[0]
    parent_asked: list[str] = []

    def read_parent(call: str) -> dict:
        if parent_asked:
            raise OSError(f"a second parent read: {call}")
        parent_asked.append(call)
        answer = json.loads(_gh("issue", "view", goal, "--repo", slug, "--json", "body,labels"))
        return {"number": int(goal), "labels": answer["labels"], "body": answer["body"]}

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

    def list_comments() -> list[tuple[int, str]]:
        answer = json.loads(_gh("api", f"repos/{slug}/issues/{goal}/comments", "--paginate"))
        return [(c["id"], c.get("body") or "") for c in answer]

    def create(text: str) -> None:
        _gh("api", "--method", "POST", f"repos/{slug}/issues/{goal}/comments", "-f", f"body={text}")

    def patch(cid: int, text: str) -> None:
        _gh("api", "--method", "PATCH", f"repos/{slug}/issues/comments/{cid}", "-f", f"body={text}")

    def parse(key: str, ref: str, body: str) -> tuple[int, str, str]:
        p = subprocess.run(["python3", parser, "get", key, "--ref", ref], input=body,
                           capture_output=True, text=True, check=False)
        sys.stderr.write(p.stderr)
        return p.returncode, p.stdout, ""

    answer = goal_step(slug, int(issue),
                       Reads(read_parent, read_sub_issues, read_ledger, list_comments),
                       Writes(create, patch), parse)
    if answer.line:
        print(answer.line, file=sys.stderr)
    if answer.deferred:
        print("ADAPTER: the step deferred", file=sys.stderr)
        return 3
    return answer.rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
