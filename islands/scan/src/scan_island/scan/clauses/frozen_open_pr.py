"""`frozen-open-pr` (report-only belt) owns an `agent/review` issue whose open PR is frozen."""

from ..snapshot import has_frozen_pr, label_names

NAME = "frozen-open-pr"


def owns(issue, snapshot, facts) -> bool:
    return "agent/review" in label_names(issue) and has_frozen_pr(issue, snapshot)
