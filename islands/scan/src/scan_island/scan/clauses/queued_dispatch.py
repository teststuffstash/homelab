"""`queued-dispatch` owns an `agent/queued` issue (the class and `agent-fix` are not read)."""

from ..snapshot import label_names

NAME = "queued-dispatch"


def owns(issue, snapshot, facts) -> bool:
    names = label_names(issue)
    return "agent/queued" in names and not names & {"agent/error", "agent/blocked"}
