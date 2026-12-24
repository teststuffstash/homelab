"""The outcome of a ride its launcher did not outlive — LAUNCH-OUTCOME-GATEWAY, "The late report"
(specs/outcome.md).

`LateReport(transport, caller_token).report(ride, base)` takes one ended ride (`EndedRide`: its task, its pod's
name, its harness, its log or None, its pod read), lists the task's sessions, picks the ride's one and sends it
at most one `POST /sessions/{id}/outcome`. The class is `outcome_class.classify`'s and the body is
`outcome_report.outcome_body`'s: neither rule is stated here again.

The gateway transport and the caller-token source are injected; the log and the pod read's answer are values.
Nothing here reads a log or a pod, starts a process, sends a `DELETE`, runs a ride again or rings anybody. The
caller token goes to the transport inside a request's headers and is kept and printed nowhere.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from launch.gateway_admit import CallerToken, CallerTokenError, Reply, Request, TransportError
from launch.outcome_class import Pod, classify
from launch.outcome_report import Ride, Sent, outcome_body, post_outcome


@dataclass(frozen=True)
class EndedRide:
    """What the late report's caller knows of the ride."""

    task: str  # `issue-42`, `pr-7`, `adhoc-<stamp>`, `canary-<cell>`
    pod_name: str  # the name the launcher bound its session to
    harness: str
    log: str | None  # None = the pod is gone, or the caller could not read the log; "" = read, and empty
    pod: Pod  # the pod read's answer


@dataclass
class LateAnswer:
    sent: list[Sent] = field(default_factory=list)  # what was sent after the list read
    struck: str = ""  # the class of the strike the gateway's answer counted, '' = none
    lines: list[str] = field(default_factory=list)


def ride_session(rows: list[Any], pod_name: str) -> Mapping[str, Any] | None:
    """Of the listed sessions bound to `pod_name`, the one listed last: the supplier orders them by `created_at`."""
    found: Mapping[str, Any] | None = None
    for row in rows:
        if not isinstance(row, dict) or not isinstance(bind := row.get("bind"), dict) or bind.get("pod") != pod_name:
            continue
        found = row
    return found


def _awaits_a_late_report(session: Mapping[str, Any]) -> bool:
    """No outcome yet, and the gateway ended it: reaped (`pod-gone`), or expired with no release. An active session is
    its launcher's to report; a released or superseded one was ended by a launcher, expired or not."""
    return session["outcome"] is None and (
        session["release_reason"] == "pod-gone" or (session["state"] == "expired" and session["release_reason"] is None)
    )


class LateReport:
    def __init__(self, transport: Callable[[Request], Reply], caller_token: CallerToken) -> None:
        self._transport = transport
        self._caller_token = caller_token

    def report(self, ride: EndedRide, base: str) -> LateAnswer:
        answer = LateAnswer()
        tasked = Ride(ride.task)
        if not tasked.tasked or ride.log is None:
            return answer  # an untasked ride, a canary included, and a ride with no log: nothing to ask for
        rows = self._sessions(ride.task, base, answer)
        session = ride_session(rows, ride.pod_name)
        if session is None or not _awaits_a_late_report(session):
            return answer
        body = outcome_body(classify(ride.log, ride.harness, ride.pod), tasked)
        if body is None:
            return answer  # the ride has not ended, or its kind is reported by nobody
        sid = session["id"]
        answer.sent.append(Sent("POST", f"/sessions/{sid}/outcome", body))
        answer.struck, _accepted, line = post_outcome(self._transport, self._caller_token, sid, body, base)
        answer.lines.append(line)
        return answer

    def _sessions(self, task: str, base: str, answer: LateAnswer) -> list[Any]:
        """The task's listed sessions; a read that fails answers none and leaves one `WARN` line."""
        warn = f"WARN gateway(sessions): the session list of {task} NOT read — no late report for this ride"
        try:
            headers = {"Authorization": f"Bearer {self._caller_token()}"}
            reply = self._transport(Request("GET", f"/sessions?task={quote(task, safe='')}", headers, None, base))
        except (TransportError, CallerTokenError):
            answer.lines.append(warn)
            return []
        body = reply.body
        if reply.status != 200 or not isinstance(body, dict) or not isinstance(body.get("sessions"), list):
            answer.lines.append(warn)
            return []
        return body["sessions"]
