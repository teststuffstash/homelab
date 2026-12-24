"""RETRO-BELT (specs/harvest.md): push the series' success sample, once more after a failure, and say so in the PR body.

Standard library only. It starts no program and writes no file: a request goes through the caller's sender, the wait through the
caller's wait, the time comes from the caller's clock. The edit of the PR is the caller's too.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

URL = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro/series/"
TIMEOUT_SECONDS = 10
RETRY_WAIT_SECONDS = 3
ATTEMPTS = 2
WARNING = (
    "⚠ **PUSHGATEWAY PUSH FAILED** — the RetroReportOverdue alert will fire stale until the next successful push. "
    "The report itself landed successfully."
)

# (method, url, body, timeout in seconds) -> the HTTP status, or None when there was no answer within the timeout.
Send = Callable[[str, str, str, int], int | None]


class Attempted(NamedTuple):
    attempts: int
    landed: bool


class Pushed(NamedTuple):
    """`amended_body` is what the report PR's body is set to; None = the body stays as it is."""

    attempts: int
    landed: bool
    amended_body: str | None


def push_sample(url: str, *, send: Send, wait: Callable[[int], object], clock: Callable[[], float]) -> Attempted:
    """One success sample to `url`, once more after a failed attempt, each with its own attempt's time."""
    for attempt in range(1, ATTEMPTS + 1):
        if attempt > 1:
            wait(RETRY_WAIT_SECONDS)
        status = send("POST", url, f"retro_report_last_success_timestamp {int(clock())}\n", TIMEOUT_SECONDS)
        if status is not None and 200 <= status <= 299:
            return Attempted(attempt, True)
    return Attempted(ATTEMPTS, False)


def push_success(series: str, pr_body: str, *, send: Send, wait: Callable[[int], object], clock: Callable[[], float]) -> Pushed:
    """Push `series`' sample. `pr_body` is the body this run gives a new PR. A failed push is an answer, never an error."""
    attempts, landed = push_sample(URL + series, send=send, wait=wait, clock=clock)
    return Pushed(attempts, landed, None if landed else f"{pr_body}\n\n{WARNING}")
