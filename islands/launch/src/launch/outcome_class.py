"""How a headless ride ended — LAUNCH-OUTCOME-CLASSIFY (specs/outcome.md).

`classify(log, harness, pod)` answers whether the ride has ended, its class and its kind, and what the
report needs from the stats line. The caller reads the log and the pod and hands both in; nothing here
reads, prints, asks the clock or ends a process. Standard library only (CPython 3.11).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

NONE = "none"
STRIKE, KEY_RETRY, NEITHER = "strike", "key retry", "neither"
ENDED_PHASES = ("Succeeded", "Failed", "gone")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_STATS = re.compile(r"AGENT_RUN_STATS (.*)")

_STATS_CLASSES = ("harness-death", "harness-fault", "auth-storm", "timeout", "provider-5xx", "no-pr", "turn-cap", "tool-loop")
_EXIT_CLASSES = {"harness-death": "harness-death", "auth-storm": "auth-storm", "timeout": "timeout", "no-artifact": "no-pr"}
_BUDGET = {"budget-exhausted-key": "budget-403-key", "budget-exhausted-account": "budget-403-account",
           "http-403-other": "http-403-other"}
_STRIKE_WITH_PR = ("harness-death", "harness-fault", "auth-storm", "timeout", "quota", "budget-403-account",
                   "http-403-other", "turn-cap", "oom")

_CONFIG = re.compile(r"Configuration is invalid|Unrecognized key", re.I)
_GOOSE_CODE = re.compile(r"(^|[^A-Za-z0-9_`-])-32602([ :,]|$)")
_TRUNCATED = re.compile(r"EOF while parsing|response may have been truncated|context_length_exceeded|panicked at", re.I)
_SERVER_ERROR = re.compile(r'"name": "UnknownError"|Unexpected server error')
_QUOTA = re.compile(r"429.*(quota|limit)|monthly.*limit.*reached|rate limit exceeded", re.I)
_KEY = re.compile(r"key limit exceeded|check your account with your provider to add more credits", re.I)
_ACCOUNT = re.compile(r"insufficient credit|insufficient fund|402 payment|payment required|out of credit", re.I)
_RESIDUAL = re.compile(r"insufficient quota|quota exceeded|budget exceeded", re.I)
_CAP_FIRST = re.compile(r"Warning: Response reached the model['’]s output-token limit")
_CAP_SECOND = re.compile(r"You MUST call the [\"'`‘’]?final_output[\"'`‘’]? tool NOW")
_AUTH = re.compile(r"authentication failed|401 unauthorized|403 forbidden|invalid api key|no auth credentials", re.I)
_TIMEOUT = re.compile(r"context deadline exceeded|request timed out|operation timed out", re.I)


@dataclass(frozen=True)
class Pod:
    """The pod's answer, read by the caller. `phase` is Running, Succeeded, Failed, `gone` (no such pod) or
    `unreadable` (the read failed); the reasons are the pod's and the `agent` container's terminated one ('');
    the exit codes are the `agent` container's and the `dind` sidecar's terminated ones (''), and `runtime` is
    the pod's runtime class ('')."""

    phase: str
    reason: str = ""
    agent_reason: str = ""
    agent_exit: str = ""
    dind_exit: str = ""
    runtime: str = ""


@dataclass(frozen=True)
class Outcome:
    ended: bool
    cls: str  # a class, or "none"
    kind: str  # strike | key retry | neither | none
    exit_status: str = ""
    error_class: str = ""
    salvaged_branch: str = ""
    salvage_undetermined: bool = False
    pr_url: str = ""


def last_stats(log: str) -> dict | None:
    """The last `AGENT_RUN_STATS …` line's JSON object; a last such line that is not JSON is no stats line."""
    found = None
    for line in log.splitlines():
        m = _STATS.search(line)
        if m:
            found = m.group(1)
    if found is None:
        return None
    try:
        stats = json.loads(found)
    except ValueError:
        return None
    return stats if isinstance(stats, dict) else None


def _text(stats: dict, key: str) -> str:
    v = stats.get(key)
    return v if isinstance(v, str) else ""


def _permission_pair(lines: list[str], harness: str) -> bool:
    if harness != "opencode":
        return False
    plain = [_ANSI.sub("", ln) for ln in lines]
    asked = any(ln.startswith("! permission requested: ") and "; auto-rejecting" in ln[len("! permission requested: "):]
                for ln in plain)
    refused = any(ln.startswith("Error: The user rejected permission to use this specific tool call") for ln in plain)
    return asked and refused


def _output_cap(lines: list[str], harness: str) -> bool:
    return harness == "goose" and any(
        _CAP_FIRST.match(a) and _CAP_SECOND.match(b) for a, b in zip(lines, lines[1:], strict=False))


def _any(pat: re.Pattern[str], lines: list[str]) -> bool:
    return any(pat.search(ln) for ln in lines)


def _signature(lines: list[str], harness: str, stats_line: bool) -> str:
    """The log's signatures, first match; '' when none. With a stats line only the config line, the permission
    pair and the server-error line are read (rules 4, 5 and 7); with none, rules 4–14 of "With no stats line"."""
    if _any(_CONFIG, lines):
        return "harness-death"
    if _permission_pair(lines, harness):
        return "harness-fault"
    if not stats_line and ((harness == "goose" and _any(_GOOSE_CODE, lines)) or _any(_TRUNCATED, lines)):
        return "harness-death"
    if _any(_SERVER_ERROR, lines):
        return "harness-death"
    if stats_line:
        return ""
    for pat, cls in ((_QUOTA, "quota"), (_KEY, "budget-403-key"), (_ACCOUNT, "budget-403-account"),
                     (_RESIDUAL, "budget-403")):
        if _any(pat, lines):
            return cls
    if _output_cap(lines, harness):
        return "turn-cap"
    if sum(1 for ln in lines if _AUTH.search(ln)) >= 3:
        return "auth-storm"
    if _any(_TIMEOUT, lines):
        return "timeout"
    return ""


def _stats_class(stats: dict, lines: list[str], harness: str) -> str:
    status, err = _text(stats, "exit_status"), _text(stats, "error_class")
    if status in ("clean", "blocked-deliberate"):
        return NONE
    if status == "budget-403":
        return _BUDGET.get(err, "budget-403")
    if status in ("failed", "ci-failed"):
        cls = "unknown"
    elif err in _STATS_CLASSES:
        return err
    else:
        cls = _EXIT_CLASSES.get(status, "unknown")
    return (_signature(lines, harness, True) or "unknown") if cls == "unknown" else cls


def _pod_class(lines: list[str], harness: str, pod: Pod) -> str:
    if pod.reason == "DeadlineExceeded":
        return "timeout"
    if pod.agent_reason == "OOMKilled":
        return "oom"
    if pod.runtime.startswith("kata") and pod.agent_reason == "Error" and pod.agent_exit == "255" and pod.dind_exit == "255":
        return "oom"
    return _signature(lines, harness, False) or "unknown"


def _kind(cls: str, has_pr: bool) -> tuple[str, str]:
    if cls == NONE:
        return NONE, NONE
    if cls == "budget-403-key":
        return cls, KEY_RETRY
    if cls == "budget-403":
        return cls, NEITHER
    if has_pr and cls not in _STRIKE_WITH_PR:
        return NONE, NONE
    return cls, STRIKE


def classify(log: str, harness: str, pod: Pod) -> Outcome:
    stats = last_stats(log)
    if stats is None and pod.phase not in ENDED_PHASES:
        return Outcome(False, NONE, NONE)
    lines = log.splitlines()
    if stats is None:
        cls, kind = _kind(_pod_class(lines, harness, pod), False)
        return Outcome(True, cls, kind)
    pr_url = _text(stats, "pr_url")
    cls, kind = _kind(_stats_class(stats, lines, harness), bool(pr_url))
    return Outcome(True, cls, kind, _text(stats, "exit_status"), _text(stats, "error_class"),
                   _text(stats, "salvaged_branch"), stats.get("salvage_undetermined") is True, pr_url)
