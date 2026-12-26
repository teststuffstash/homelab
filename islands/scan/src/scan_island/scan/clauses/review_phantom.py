"""`review-phantom` (report-only belt) owns an `agent/review` issue whose PR is not frozen."""

from ..snapshot import has_frozen_pr, label_names

NAME = "review-phantom"


def owns(issue, snapshot, facts) -> bool:
    names = label_names(issue)
    return "agent/review" in names and "agent/in-progress" not in names and not names & {"agent/error", "agent/blocked"} and not has_frozen_pr(issue, snapshot)
