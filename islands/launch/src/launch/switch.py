"""The switch-over's Python half — LAUNCH-SWITCH-SELECT / -SHADOW (specs/switch-over.md).

Run by `islands/launch/bin/member.sh` as `python3 -m launch.switch admit|shadow --out FILE …`. It is
written for CPython 3.11 (the launcher pods' interpreter): the standard library and this island only,
no syntax newer than 3.11.

The process hands its verdict back in the `--out` file, never through its exit code (a Python crash
ends with 1, which is also a defer): records `NAME NUL VALUE NUL`, the verdict record last. A file
without it is "no verdict" and the shell says so. The caller token is read from its file per request
and kept nowhere; it is on no argv and in no line written here.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.request

from launch.gateway_admit import (
    Admission,
    CallerTokenError,
    GatewayAdmit,
    Reply,
    Request,
    TransportError,
)

DEFAULT_URL = "http://agent-gateway.agent-egress.svc.cluster.local:8080"
DEFAULT_TOKEN_FILE = "/var/run/secrets/agent-gateway/token"

OUTPUTS = (
    "GW_SESSION_ID", "GW_RAIL", "GW_HARNESS", "GW_MODEL", "GW_WIRE_MODEL", "GW_CONTEXT_TOKENS",
    "GW_EXPIRES_AT", "GW_ENV_KEYS", "GW_PULL_URL", "GW_PULL_PRELUDE", "GW_DEFER_REASON", "GW_RETRY_AFTER",
)
# compared on rc 0, and on rc 1 (LAUNCH-SWITCH-SHADOW); on rc 3 the head of GW_DEFER_REASON only
COMPARED_DISPATCH = (
    "GW_SESSION_ID", "GW_RAIL", "GW_HARNESS", "GW_MODEL", "GW_WIRE_MODEL", "GW_CONTEXT_TOKENS",
    "GW_ENV_KEYS", "GW_PULL_URL",
)
COMPARED_DEFER = ("GW_DEFER_REASON", "GW_RETRY_AFTER")
OLD_PREFIX = "LAUNCH_ISLAND_OLD_"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is a non-200: the caller token goes to no address but the gateway's."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _decode(raw: bytes):
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def http_transport(base_url: str):
    opener = urllib.request.build_opener(_NoRedirect)

    def send(req: Request) -> Reply:
        base = (req.base or base_url).rstrip("/")
        data = None if req.body is None else json.dumps(req.body).encode("utf-8")
        wire = urllib.request.Request(base + req.path, data=data, headers=dict(req.headers), method=req.method)
        timeout = 20 if req.method == "POST" else 10
        try:
            with opener.open(wire, timeout=timeout) as resp:
                return Reply(resp.status, _decode(resp.read(1_000_000)))
        except urllib.error.HTTPError as err:
            try:
                raw = err.read(1_000_000)
            except OSError:
                raw = b""
            return Reply(err.code, _decode(raw))
        except (OSError, http.client.HTTPException, ValueError):
            raise TransportError("no answer") from None

    return send


def caller_token() -> str:
    path = os.environ.get("AGENT_GATEWAY_CALLER_TOKEN_FILE") or DEFAULT_TOKEN_FILE
    try:
        with open(path, encoding="utf-8") as fh:
            token = fh.read().strip()
    except (OSError, ValueError):
        raise CallerTokenError("token file unreadable") from None
    if not token:
        raise CallerTokenError("token file empty")
    return token


def flag(argv: list[str], name: str) -> str:
    """The value of `--name`, the way gw_admit reads its argv: pairs, the last one wins."""
    found = ""
    i = 0
    while i + 1 < len(argv):
        if argv[i] == "--" + name:
            found = argv[i + 1]
        i += 2
    return found


def write_records(path: str, records: list[tuple[str, str]]) -> None:
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        for name, value in records:
            fh.write(name.encode("utf-8") + b"\0" + value.encode("utf-8", errors="replace") + b"\0")
    os.replace(tmp, path)


def say(line: str) -> None:
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


def run_admit(out: str, argv: list[str]) -> int:
    base = os.environ.get("AGENT_GATEWAY_URL") or DEFAULT_URL
    adm = GatewayAdmit(http_transport(base), caller_token, base)
    result = adm.admit(argv)
    for line in result.stderr:
        say(line)
    records = [(name, result.outputs.get(name, "")) for name in OUTPUTS]
    records.append(("GW_RC", str(result.rc)))  # the verdict, last
    write_records(out, records)
    return 0


# ── the shadow run ────────────────────────────────────────────────────────────────────────────────


class _Unreadable(Exception):
    pass


def _one_line(value: object) -> str:
    return str(value).replace("\n", " ")


def _head(reason: str) -> str:
    return re.split(r"[:,]", reason, maxsplit=1)[0]


def _old_request(path: str):
    if path == "":
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.loads(fh.read())
    except (OSError, ValueError):
        raise _Unreadable("request file") from None


def _reply(status_word: str, path: str) -> Reply | None:
    """The reply handed over; None = no answer (status 000)."""
    if status_word == "000":
        return None
    if not re.fullmatch(r"[0-9]{3}", status_word):
        raise _Unreadable("status")
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        raise _Unreadable("reply file") from None
    return Reply(int(status_word), _decode(raw))


def compare(old_rc: int, old_request, old_out: dict[str, str], new: Admission, new_request) -> list[tuple[str, str, str]]:
    """The differing fields in the page's order, each (field, old, new)."""
    diffs: list[tuple[str, str, str]] = []

    def show(value) -> str:
        return "none" if value is None else json.dumps(value, sort_keys=True, separators=(",", ":"))

    if old_request != new_request:
        diffs.append(("request", show(old_request), show(new_request)))
    if old_rc != new.rc:
        diffs.append(("rc", str(old_rc), str(new.rc)))
        return diffs
    if new.rc == 3:
        old_head, new_head = _head(old_out["GW_DEFER_REASON"]), _head(new.outputs.get("GW_DEFER_REASON", ""))
        if old_head != new_head:
            diffs.append(("GW_DEFER_REASON", old_head, new_head))
        return diffs
    names = COMPARED_DISPATCH if new.rc == 0 else COMPARED_DEFER if new.rc == 1 else ()
    for name in names:
        if old_out[name] != new.outputs.get(name, ""):
            diffs.append((name, old_out[name], new.outputs.get(name, "")))
    return diffs


def run_shadow(out: str, old_rc_word: str, request_path: str, status_word: str, reply_path: str, argv: list[str]) -> int:
    head = "launch-shadow: admit stack={} role={} task={}".format(
        flag(argv, "stack") or "none", flag(argv, "role") or "none", flag(argv, "task") or "none"
    )
    try:
        if not re.fullmatch(r"[0-3]", old_rc_word):
            raise _Unreadable("old rc")
        old_rc = int(old_rc_word)
        old_request = _old_request(request_path)
        reply = _reply(status_word, reply_path)
        old_out = {name: os.environ.get(OLD_PREFIX + name, "") for name in OUTPUTS}
        sent: list[Request] = []

        def answer(req: Request) -> Reply:
            if req.method != "POST":
                return Reply(200, {})  # a release: the shadow sends nothing
            sent.append(req)
            if reply is None:
                raise TransportError("no answer")
            return reply

        new = GatewayAdmit(answer, lambda: "shadow").admit(argv)
        new_request = sent[0].body if sent else None
        diffs = compare(old_rc, old_request, old_out, new, new_request)
    except _Unreadable:
        write_records(out, [("RESULT", "unreadable"), ("DIFFERENCES", "0"), ("LINE", head + " result=unreadable")])
        return 0
    records = [("RESULT", "differs" if diffs else "match"), ("DIFFERENCES", str(len(diffs)))]
    if diffs:
        records.append(("LINE", head + " result=differs fields=" + ",".join(d[0] for d in diffs)))
        for field_name, old, new_value in diffs:
            records.append(("LINE", f"launch-shadow: difference {field_name} old={_one_line(old)} new={_one_line(new_value)}"))
    else:
        records.append(("LINE", head + " result=match"))
    write_records(out, records)
    return 0


def main(argv: list[str]) -> int:
    mode = argv[0] if argv else ""
    if mode == "admit" and len(argv) >= 4 and argv[1] == "--out" and argv[3] == "--":
        return run_admit(argv[2], argv[4:])
    if mode == "shadow" and len(argv) >= 8 and argv[1] == "--out" and argv[7] == "--":
        return run_shadow(argv[2], argv[3], argv[4], argv[5], argv[6], argv[8:])
    sys.stderr.write("usage: launch.switch admit --out FILE -- <argv…> | shadow --out FILE <rc> <req> <status> <reply> -- <argv…>\n")
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
