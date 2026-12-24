"""RETRO-GUARD-RUN (specs/guard.md): the guard step as one command.

    python3 -m retro_island.guard --stack S [--series NAME] [--guard-expr Q] [--min-tasks N] --work DIR

Joins the island's built parts and states none of their rules a second time: the busy namespace is guard_busy's, what an
exit code of `prepare` means guard_ledger's, what a Prometheus answer means guard_expr's, the quiet push guard_quiet's.
The freeze is started through the entry point, `bin/pipeline.sh` of this checkout.
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from retro_island import guard_busy, guard_expr, guard_ledger, guard_quiet

REPO = Path(__file__).resolve().parents[4]
ENTRY = REPO / "islands" / "retro" / "bin" / "pipeline.sh"
QUERY_URL = "http://prometheus-operated.monitoring.svc.cluster.local:9090/api/v1/query"
QUERY_TIMEOUT_SECONDS = 20
PROBE_TIMEOUT_SECONDS = 30
REFUSED = "GUARD REFUSED: "
FAILED = "GUARD FAILED: "


class Failed(Exception):
    """A failed run: exit 1. No file is written, except that a quiet push that does not land leaves both outputs."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Failed(f"usage: {message}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer outside 200 to 299, never followed."""

    def redirect_request(self, *args, **kwargs):
        return None


def _request(request: urllib.request.Request, timeout: int) -> tuple[int | None, str | None]:
    """`(status, body)`; `(None, None)` = no answer."""
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as answer:
            return answer.status, answer.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:  # an HTTP status is an answer
        return e.code, None
    except (OSError, ValueError, http.client.HTTPException):
        return None, None


def http_get(url: str, query: dict[str, str], timeout: int) -> tuple[int | None, str | None]:
    return _request(urllib.request.Request(f"{url}?{urllib.parse.urlencode(query)}"), timeout)


def http_send(method: str, url: str, body: str, timeout: int) -> int | None:
    return _request(urllib.request.Request(url, data=body.encode("utf-8"), method=method), timeout)[0]


def _args(argv):
    ap = _Parser(prog="retro_island.guard", allow_abbrev=False, add_help=False)
    ap.add_argument("--stack", required=True)
    ap.add_argument("--series", default="")
    ap.add_argument("--guard-expr", default="")
    ap.add_argument("--min-tasks", default="8")
    ap.add_argument("--work", required=True)
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9]+", a.min_tasks):
        raise Failed(f"--min-tasks is not digits alone: {a.min_tasks!r}")
    if not a.work or not Path(a.work).is_dir():
        raise Failed(f"--work is no directory: {a.work!r}")
    return a


def _probe_failed(namespace: str, answer: guard_busy.Answer) -> guard_busy.Answer:
    reason = " ".join(answer.stderr.split())
    print(f"guard: the probe of {namespace} failed (exit {answer.exit}): {reason}", flush=True)
    return answer


def _probe(run):
    """The probe guard_busy decides on; why a probe failed is said here, as the refusal line does not carry it."""

    def probe(namespace: str) -> guard_busy.Answer:
        argv = ["kubectl", "get", "pods", "-n", namespace, "-l", "app=agent-session", "--no-headers"]
        try:
            p = run(argv, capture_output=True, text=True, errors="replace", check=False, timeout=PROBE_TIMEOUT_SECONDS)
        except (OSError, subprocess.TimeoutExpired) as e:  # a probe that did not end is a failed one
            return _probe_failed(namespace, guard_busy.Answer(1, "", str(e)))
        answer = guard_busy.Answer(p.returncode, p.stdout, p.stderr)
        return _probe_failed(namespace, answer) if p.returncode != 0 else answer

    return probe


def _freeze(run, series: str, output: Path, how: list[str]) -> int:
    """One start of the entry point's `prepare`; its streams are passed on, its exit code returned.

    `prepare` words a quiet week (exit 3) as a refusal; in the step's log a refusal is the busy namespace's alone.
    """
    argv = ["bash", str(ENTRY), "prepare", "--series", series, "--output", str(output), *how]
    p = run(argv, capture_output=True, text=True, errors="replace", check=False)
    for stream, text in ((sys.stdout, p.stdout), (sys.stderr, p.stderr)):
        if p.returncode == guard_expr.QUIET:
            text = re.sub(f"(?m)^{re.escape(REFUSED)}", "guard: ", text)
        if text:
            stream.write(text if text.endswith("\n") else f"{text}\n")
            stream.flush()
    return p.returncode


def _ledger_verdict(run, series: str, output: Path, min_tasks: str) -> bool:
    """True = a quiet week, False = a fire; a failed run raises."""
    code = _freeze(run, series, output, ["--min-tasks", min_tasks])
    verdict = guard_ledger.decide(code).verdict
    if verdict == guard_expr.FAIL:
        raise Failed(f"prepare exited {code}")
    return verdict == guard_expr.QUIET


def _expr_verdict(run, get, query: str, series: str, output: Path) -> bool:
    """As `_ledger_verdict`, from one instant query; after a fire every exit of the freeze but 0 is a failed run."""
    status, body = get(QUERY_URL, {"query": query}, QUERY_TIMEOUT_SECONDS)
    if status is None:
        raise Failed("the guard query got no answer from Prometheus")
    if not 200 <= status <= 299:
        raise Failed(f"Prometheus answered the guard query with status {status}")
    verdict, reason = guard_expr.verdict(body)
    if verdict == guard_expr.FAIL:
        raise Failed(f"the guard query: {reason}")
    if verdict == guard_expr.QUIET:
        print(f"guard: quiet week — {reason}; the window rolls forward", flush=True)
        return True
    print(f"guard: FIRE — {reason}", flush=True)
    code = _freeze(run, series, output, ["--no-ledger"])
    if code != 0:
        raise Failed(f"prepare --no-ledger exited {code} after a fire")
    return False


def _guard(a, run, get, send, wait, clock) -> int:
    series = a.series or a.stack
    work = Path(a.work)
    output = work / "bundle.json"
    busy = guard_busy.decide(a.stack, _probe(run))
    if busy.namespace is None:
        raise Failed(f"unknown stack {a.stack!r}: no ride namespace")
    if busy.rc is not None:
        print(f"{REFUSED}the ride namespace {busy.namespace} is busy, or its probe failed")
        return busy.rc
    if a.guard_expr:
        quiet = _expr_verdict(run, get, a.guard_expr, series, output)
    else:
        quiet = _ledger_verdict(run, series, output, a.min_tasks)
    if not quiet:
        (work / "quiet").write_text("false\n", encoding="utf-8")
        return 0
    output.write_text(json.dumps(guard_quiet.EVIDENCE) + "\n", encoding="utf-8")
    (work / "quiet").write_text(f"{guard_quiet.QUIET}\n", encoding="utf-8")
    week = guard_quiet.quiet_week(series, send=send, wait=wait, clock=clock)
    if week.rc != 0:
        raise Failed(f"quiet week, but the Pushgateway push did not land in {week.attempts} attempts")
    return week.rc


def main(argv=None, *, run=None, get=None, send=None, wait=None, clock=None) -> int:
    """`run` is `subprocess.run`'s shape and starts both the probe and the entry point."""
    try:
        return _guard(_args(argv), run or subprocess.run, get or http_get, send or http_send, wait or time.sleep, clock or time.time)
    except Exception as e:  # noqa: BLE001 - every failed run ends on its one line
        reason = str(e)
        if not isinstance(e, Failed):  # nobody worded this one: say what it is and where it came from
            traceback.print_exc()
            reason = f"{type(e).__name__}: {reason}"
        print(FAILED + " ".join(reason.split()), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
