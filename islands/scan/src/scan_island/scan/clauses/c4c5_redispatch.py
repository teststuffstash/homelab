"""`c4c5-redispatch` owns an abandoned `agent/in-progress` issue: no live worker pod, no item session pod,
no open PR that strongly links it."""

from ..snapshot import label_names, strongly_links

NAME = "c4c5-redispatch"


def owns(issue, snapshot, facts) -> bool:
    names = label_names(issue)
    n = issue["number"]
    if "agent/in-progress" not in names or names & {"agent/error", "agent/blocked"}:
        return False
    if n in facts["live_workers"] or n in facts["session_pods"]:
        return False
    return not any(strongly_links(pr, n) for pr in snapshot.prs)
