"""`frozen-open-pr` (report-only belt) owns an `agent/review` issue whose open PR is frozen."""

from ..snapshot import has_frozen_pr, label_names

NAME = "frozen-open-pr"


def owns(issue, snapshot, facts) -> bool:
    names = label_names(issue)
    return "agent/review" in names and "agent/in-progress" not in names and has_frozen_pr(issue, snapshot)
