"""The bundle's index and files — LAUNCH-BUNDLE-DIRECTIVE and the table "What the index lists"
(specs/context.md).

`assemble(directive, fix_round, ci_red)` takes what the three reads left — the directive (or its
`Deferral`), the fix round's items (`None` when the ride is not a fix round) and the ci-red item
(`None` when that read was not made) — and answers a `Bundle` (the lines of `index.txt` and the
bundle's files as `(name, text)` pairs) or the first `Deferral`, in the order of the reads. It reads
nothing, prints nothing and ends no process.

`read_bundle(repo, issue, work_branch, pr, read, read_text)` makes the reads one after the other for
one ride — the directive's two reads, then on a fix round the fix round's reads and the ci-red read —
and answers the joined `Bundle` or the first `Deferral`. A ride is a fix round when `work_branch` is
not empty and `pr` is not `None`; a read that defers ends the reads. It prints nothing, reads no
environment variable and ends no process.

Not built here: which PR is the issue's open PR (`pr` is given), and the delivery of the files
(`delivery.py`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from launch.ci_red import CiFailure, read_ci_failure
from launch.directive import Deferral, Directive, read_directive_and_comments
from launch.fix_round import FixRound, read_fix_round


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


def read_bundle(
    repo: str,
    issue: int,
    work_branch: str,
    pr: int | None,
    read: Callable[[str], Any],
    read_text: Callable[[str], str],
) -> Bundle | Deferral:
    directive, comments = read_directive_and_comments(repo, issue, read)
    if isinstance(directive, Deferral):
        return directive
    if work_branch == "" or pr is None:
        return assemble(directive, None, None)
    fix_round = read_fix_round(repo, pr, comments, read)
    if isinstance(fix_round, Deferral):
        return fix_round
    return assemble(directive, fix_round, read_ci_failure(repo, pr, read, read_text))
