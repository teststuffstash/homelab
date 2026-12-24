"""Command-line shim from the `goal-budget-refusal` replay clause to `goal_step.refusal_body` and `keep_refusal`.

  <slug> <goal> <budget> <sum>   the goal is `<slug>#<goal>`; the terms of the sum are the split the fixture's
                                 `GB_ROWS` gives (#35 settled $0.75, #36 a live cap $1, no dispatched issue: $0),
                                 and must add up to <sum>

The comment list is the old launcher's call, `gh api repos/<slug>/issues/<goal>/comments --paginate`, through
the `gh` on PATH (the harness's stub); its answer is handed on as `(id, body)` pairs in its order, a call that
fails is an `OSError`. A create and a patch are the old launcher's calls. Prints `REFUSED_LINE` on stderr.
It translates: it holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal

from launch.budget_refusal import keep_refusal
from launch.goal_step import REFUSED_LINE, Terms, refusal_body

SETTLED, LIVE_CAPS, THIS_DISPATCH = Decimal("0.75"), Decimal("1"), Decimal("0")


def _gh(*args: str) -> str:
    done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise OSError(done.stderr)
    return done.stdout


def main(argv: list[str]) -> int:
    slug, goal, budget, total = argv[0], argv[1], Decimal(argv[2]), Decimal(argv[3])
    assert SETTLED + LIVE_CAPS + THIS_DISPATCH == total, "the terms do not add up to the sum"
    body = refusal_body(budget, Terms(SETTLED, LIVE_CAPS, THIS_DISPATCH, total))

    def listed() -> list[tuple[int, str]]:
        try:
            answer = json.loads(_gh(f"repos/{slug}/issues/{goal}/comments", "--paginate"))
        except ValueError as e:
            raise OSError(str(e)) from e
        return [(c["id"], c.get("body") or "") for c in answer]

    keep_refusal(
        body,
        listed,
        lambda text: _gh("--method", "POST", f"repos/{slug}/issues/{goal}/comments", "-f", f"body={text}"),
        lambda cid, text: _gh("--method", "PATCH", f"repos/{slug}/issues/comments/{cid}", "-f", f"body={text}"),
    )
    print(REFUSED_LINE.format(goal=f"#{goal}"), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
