"""Command-line shim from the `goal-ancestor` replay clause to `goal_walk.walk` and `goal_card.goal_card`.

  <slug> <issue> <parser> <out-dir>
      the dispatched issue is `<slug>#<issue>`; <parser> is the path of `agents/issue_body.py`, called in place;
      <out-dir> is where the walk's subject (`subject`) and the Goal lines' quoted lines (`card`) are written.

The reads are the old launcher's calls, made through the `gh` on PATH (the harness's stub), their stderr dropped:
  a parent answer   `gh api repos/<slug>/issues/<k>/parent`, then `gh issue view <number> --repo <slug> --json labels,body`;
                    handed on as a 200 with the parent file's `number` and `title` and the view's `labels` and `body`;
                    a call that prints `null`, or is refused, is handed on as GitHub's answer for an issue with no parent
  the parser        `agents/issue_body.py get <key> --ref <ref>`, its stderr to ours
`goal_card` is handed the parent answer the walk was handed for the walk's subject. The quoted lines of the Goal
lines go to `card`, each without its two spaces, `>` and one space. A line the walk answers goes to stderr and the
script ends with the walk's code. It translates: it holds the text of no line and makes no choice a row makes.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from launch.goal_card import goal_card
from launch.goal_walk import NO_PARENT_MESSAGE, Refusal, Walk, parent_read, walk

PREFIX = "  > "


def _gh(*args: str) -> tuple[int, str]:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    return done.returncode, done.stdout


def main(argv: list[str]) -> int:
    slug, issue, parser, out_dir = argv
    held: dict[int, dict] = {}

    def get(call: str) -> tuple[int, str]:
        k = call.split("/")[-2]
        rc, out = _gh("api", f"repos/{slug}/issues/{k}/parent")
        if rc != 0 or out.strip() == "null":
            return 404, json.dumps({"message": NO_PARENT_MESSAGE})
        parent = json.loads(out)
        rc, view = _gh("issue", "view", str(parent["number"]), "--repo", slug, "--json", "labels,body")
        if rc != 0:
            return 500, "{}"
        answer = json.loads(view)
        body = {"number": parent["number"], "title": parent["title"], "labels": answer["labels"], "body": answer["body"]}
        held[parent["number"]] = body
        return 200, json.dumps(body)

    def parse(key: str, ref: str, body: str) -> tuple[int, str, str]:
        p = subprocess.run(["python3", parser, "get", key, "--ref", ref], input=body,
                           capture_output=True, text=True, check=False)
        sys.stderr.write(p.stderr)
        return p.returncode, p.stdout, ""

    walked = walk(slug, int(issue), parent_read(get), parse)
    if not isinstance(walked, Walk):
        print(walked.stderr if isinstance(walked, Refusal) else walked.line, file=sys.stderr)
        return walked.rc
    if walked.subject is None:
        return 0
    lines = goal_card(held[walked.subject]).split("\n")
    quoted = [ln[len(PREFIX):] for ln in lines if ln.startswith(PREFIX)]
    out = Path(out_dir)
    (out / "subject").write_text(str(walked.subject), encoding="utf-8")
    (out / "card").write_text("\n".join(quoted), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
