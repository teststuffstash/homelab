"""The bundle's index and files — LAUNCH-BUNDLE-DIRECTIVE and the table "What the index lists"
(specs/context.md).

`assemble(directive, fix_round, ci_red)` takes what the three reads left — the directive (or its
`Deferral`), the fix round's items (`None` when the ride is not a fix round) and the ci-red item
(`None` when that read was not made) — and answers a `Bundle` (the lines of `index.txt` and the
bundle's files as `(name, text)` pairs) or the first `Deferral`, in the order of the reads. It reads
nothing, prints nothing and ends no process.

Not built here: running the three reads one after the other, knowing that a ride is a fix round and
which PR is its open PR, and the delivery of the files (`delivery.py`).
"""

from __future__ import annotations

from dataclasses import dataclass

from launch.ci_red import CiFailure
from launch.directive import Deferral, Directive
from launch.fix_round import FixRound


@dataclass(frozen=True)
class Bundle:
    index: tuple[str, ...]
    files: tuple[tuple[str, str], ...]


def assemble(
    directive: Directive | Deferral,
    fix_round: FixRound | Deferral | None,
    ci_red: CiFailure | Deferral | None,
) -> Bundle | Deferral:
    if isinstance(directive, Deferral):
        return directive
    index = ["index.txt  OK", "issue.md  OK"]
    files = [("issue.md", directive.issue_md)]
    if fix_round is not None:
        if isinstance(fix_round, Deferral):
            return fix_round
        if isinstance(ci_red, Deferral):
            return ci_red
        index.extend(fix_round.index)
        items = [
            ("pr.md", fix_round.pr_md),
            ("reviews.md", fix_round.reviews_md),
            ("arbitration.md", fix_round.arbitration_md),
        ]
        if ci_red is not None:
            index.append(ci_red.index)
            items.append(("ci-failure.md", ci_red.ci_failure_md))
        files.extend((name, text) for name, text in items if text is not None)
    index_txt = "".join(f"{line}\n" for line in index)
    return Bundle(tuple(index), (("index.txt", index_txt), *files))
