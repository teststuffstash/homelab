"""The ride's end told to the gateway, the session released, the round maybe tried again —
LAUNCH-OUTCOME-GATEWAY (specs/outcome.md).

`OutcomeReport(transport, caller_token, read_pod).report(outcome, ride, admission, base, bind)` takes the
answer of `outcome_class.classify`, what the launcher knows of its ride (`Ride`) and the admission's session,
sends at most one `POST /sessions/{id}/outcome`, then lets `ExitRelease.on_exit` (the pod created) read the
pod and decide the release — the one rule that releases a session — and decides from that same pod read
whether the round is tried again. It answers what it sent, the class of the strike the gateway counted, the
attempt to run at or the condition that forbids another, and the lines to print.

The gateway transport, the caller-token source and the pod read are injected (the shapes `gateway_admit.py`,
`exit_release.py` and `same_key.py` define). Nothing here starts a process, asks the clock or ends one: running the
launcher again is the caller's. The caller token goes to the transport inside a request's headers and is kept
and printed nowhere; the answer carries no header.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from launch.exit_release import ExitRelease
from launch.gateway_admit import Admission, CallerToken, CallerTokenError, Reply, Request, TransportError
from launch.outcome_class import KEY_RETRY, NEITHER, NONE, STRIKE, Outcome
from launch.same_key import PodRead, PodReadError

_TASKED = ("issue-", "pr-")
_SENT_AS_ITSELF = ("harness-death", "harness-fault", "auth-storm", "timeout", "provider-5xx", "no-pr", "unknown",
                   "turn-cap", "tool-loop")
_SUBCLASS_MAX = 128  # the supplier's `subclass.maxLength`
_ENDED_PHASES = ("Succeeded", "Failed")
DELIBERATE_STOP = "worker-stop-report"


@dataclass(frozen=True)
class Ride:
    """What the launcher knows of the ride the outcome is about."""

    task: str  # `issue-42`, `pr-7`, `adhoc-<stamp>`, `canary-<cell>`
    canary: bool = False  # launched with AGENT_GATEWAY_CANARY
    attempt: int = 1
    cap: int = 2  # AGENT_GATEWAY_AUTO_ATTEMPTS
    work_branch: bool = False  # the ride had a --work-branch

    @property
    def tasked(self) -> bool:
        return self.task.startswith(_TASKED)


@dataclass(frozen=True)
class Sent:
    method: str
    path: str
    body: dict[str, Any] | None = None


@dataclass
class Report:
    sent: list[Sent] = field(default_factory=list)
    struck: str = ""  # the class of the strike the gateway's answer counted, '' = none
    uncounted: str = ""  # an anthropic ride's non-clean class whose request succeeded with `strike` null (#5045); '' = none
    again: int | None = None  # the attempt to run the launcher again at
    blocked: str = ""  # after a counted strike with no re-admission: the condition that failed
    lines: list[str] = field(default_factory=list)


def salvage_verdict(outcome: Outcome, ride: Ride) -> str:
    if outcome.cls == "oom":
        return "unknown"
    if outcome.salvaged_branch or outcome.salvage_undetermined or ride.work_branch:
        return "resumable"
    return "none"


def _subclass(outcome: Outcome, sent_class: str) -> str:
    sub = (outcome.error_class or outcome.cls)[:_SUBCLASS_MAX]
    return "" if sub == sent_class else sub


def outcome_body(outcome: Outcome, ride: Ride) -> dict[str, Any] | None:
    """The `POST /sessions/{id}/outcome` body this end is reported as, or None: nothing is sent."""
    if not outcome.ended:
        return None
    if not (ride.tasked or ride.canary):
        return {"class": "clean"} if outcome.exit_status == "clean" else None
    if ride.canary and not ride.tasked and not (outcome.exit_status or outcome.error_class):
        return None  # a canary with no stats line reports nothing
    if outcome.kind == NONE:
        body: dict[str, Any] = {"class": "clean"}
        if outcome.exit_status == "blocked-deliberate":
            body["subclass"] = DELIBERATE_STOP
        return body
    if outcome.kind in (KEY_RETRY, NEITHER):
        if not ride.canary:
            return None
        sent = "unknown"
    elif outcome.kind == STRIKE:
        sent = "harness-gave-up" if outcome.cls == "quota" else outcome.cls if outcome.cls in _SENT_AS_ITSELF else "unknown"
    else:
        return None
    body = {"class": sent}
    if sub := _subclass(outcome, sent):
        body["subclass"] = sub
    return body


def post_outcome(transport: Callable[[Request], Reply], caller_token: CallerToken, sid: str, body: dict[str, Any],
                 base: str) -> tuple[str, bool, str]:
    """One `POST /sessions/{sid}/outcome` with a fresh caller token: the class of the strike the gateway's answer
    counted ('' = none), whether the report was accepted, and the line to print. It is not sent again."""
    warn = f"WARN gateway(sessions): outcome {body['class']} for {sid} NOT reported — no strike counted from this ride"
    try:
        headers = {"Authorization": f"Bearer {caller_token()}", "Content-Type": "application/json"}
        reply = transport(Request("POST", f"/sessions/{sid}/outcome", headers, body, base))
    except (TransportError, CallerTokenError):
        return "", False, warn
    if reply.status != 200:
        return "", False, warn
    strike = reply.body.get("strike") if isinstance(reply.body, dict) else None
    struck = strike.get("class") if isinstance(strike, dict) else None
    struck = struck if isinstance(struck, str) and struck else ""
    return struck, True, (f"→ gateway(sessions): outcome {body['class']} reported for {sid}"
                          + (f" — strike {struck} counted" if struck else ""))


class OutcomeReport:
    def __init__(self, transport: Callable[[Request], Reply], caller_token: CallerToken, read_pod: PodRead) -> None:
        self._transport = transport
        self._caller_token = caller_token
        self._read_pod = read_pod

    def report(self, outcome: Outcome, ride: Ride, admission: Admission, base: str, bind: str) -> Report:
        """`bind` is `<namespace>/<serviceaccount>/<pod>`; the pod was created by this launch."""
        answer = Report()
        if not admission.session_id:
            return answer  # the launcher holds no session: nothing to report, nothing to release
        sid = admission.session_id
        body = outcome_body(outcome, ride)
        if body is not None:
            answer.sent.append(Sent("POST", f"/sessions/{sid}/outcome", body))
            answer.struck, ok, line = post_outcome(self._transport, self._caller_token, sid, body, base)
            answer.lines.append(line)
            if ok and not answer.struck and body["class"] != "clean" and admission.outputs.get("GW_RAIL") == "anthropic":
                answer.uncounted = body["class"]

        pod: list[str | None] = []

        def read(namespace: str, name: str) -> str | None:
            try:
                phase = self._read_pod(namespace, name)
            except PodReadError:
                pod.append("unreadable")
                raise
            pod.append(phase)
            return phase

        def send(req: Request) -> Reply:
            answer.sent.append(Sent(req.method, req.path, req.body))
            return self._transport(req)

        decision = ExitRelease(send, read).on_exit(admission, self._caller_token, base, bind, True)
        if decision.stderr:
            answer.lines.append(decision.stderr)
        if answer.struck or answer.uncounted:
            self._again(answer, outcome, ride, pod[-1] if pod else "unreadable")
        return answer

    def _again(self, answer: Report, outcome: Outcome, ride: Ride, phase: str | None) -> None:
        salvage = salvage_verdict(outcome, ride)
        ended = phase is None or phase in _ENDED_PHASES
        if not ride.tasked:
            answer.blocked = "the ride is untasked"
        elif not ended:
            answer.blocked = "the pod has not ended"
        elif salvage != "none":
            answer.blocked = "the salvage verdict"
        elif ride.attempt > ride.cap:
            answer.blocked = "the attempt cap"
        what = f"strike {answer.struck}" if answer.struck else f"no strike counted for {answer.uncounted}"
        if answer.blocked:
            answer.lines.append(f"→ gateway(sessions): {what} at attempt {ride.attempt} — no automatic "
                                f"re-admission ({answer.blocked}; salvage {salvage}, cap {ride.cap}); the coordinator decides")
            return
        answer.again = ride.attempt + 1
        answer.lines.append(f"→ gateway(sessions): {what} — re-admitting at attempt {answer.again} "
                            "(the gateway excludes the struck cell; no coordinator hop)")
