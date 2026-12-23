"""The spend ledger read — LAUNCH-PREFLIGHT-LEDGER (specs/ledger.md).

`read_ledger(keys)` asks the Pushgateway once (`GET <address>/metrics`) and answers
`{key: LedgerEntry}` for each asked key (`<owner>/<repo>#<n>`) the ledger holds, which is what
`goal_step` takes as its `read_ledger`. A read that fails raises `LedgerReadError`. The address is
`AGENT_PUSHGATEWAY_URL`, a set-but-empty value taking the default.
"""

from __future__ import annotations

import os
import re
import time
import urllib.request
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from launch.goal_children import LedgerEntry

DEFAULT_ADDRESS = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091"
TIMEOUT_SECONDS = 30
COST = "agent_run_cost_usd"
RIDE = ("agent_run_tokens_in", "agent_run_turns")

_LINE = re.compile(r"^(agent_run_cost_usd|agent_run_tokens_in|agent_run_turns)\{(.*)\}[ \t]+(\S+)")
_LABEL = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)="((?:[^"\\]|\\.)*)"')


class LedgerReadError(Exception):
    """The read failed: no answer, a status other than 200, a timeout, or a cost that is no amount."""


def _fetch(address: str) -> str:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    try:
        with urllib.request.urlopen(address.rstrip("/") + "/metrics", timeout=TIMEOUT_SECONDS) as resp:
            if resp.status != 200:
                raise LedgerReadError(f"the Pushgateway answered {resp.status}")
            chunks = []
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    raise LedgerReadError(f"the Pushgateway read took more than {TIMEOUT_SECONDS}s")
    except LedgerReadError:
        raise
    except Exception as e:  # HTTPError (non-2xx), URLError, timeout, reset, a bad address
        raise LedgerReadError(f"the Pushgateway read failed: {e}") from e
    return b"".join(chunks).decode("utf-8", errors="replace")


def _split(key: str) -> tuple[str, str]:
    """`<owner>/<repo>#<n>` → (repo name, number)."""
    repo, _, number = key.rpartition("#")
    return repo.rpartition("/")[2], number


def parse_ledger(text: str, keys: Iterable[str]) -> dict[str, LedgerEntry]:
    asked = {_split(k): k for k in keys}
    spend: dict[tuple[str, str], Decimal] = {}
    rode: set[tuple[str, str]] = set()
    for line in text.splitlines():
        m = _LINE.match(line)
        if m is None:
            continue
        name, raw_labels, raw_value = m.groups()
        labels = dict(_LABEL.findall(raw_labels))
        pair = (labels.get("project", ""), labels.get("issue", ""))
        if pair not in asked:
            continue
        if name == COST:
            try:
                value = Decimal(raw_value)
            except InvalidOperation:
                value = Decimal("NaN")
            if not value.is_finite() or value < 0:
                raise LedgerReadError(f"{COST} of {asked[pair]} is no amount: {raw_value}")
            spend[pair] = spend.get(pair, Decimal(0)) + value
        else:
            rode.add(pair)
    out: dict[str, LedgerEntry] = {}
    for pair, key in asked.items():
        if pair in spend:
            out[key] = LedgerEntry(spend[pair], False)
        elif pair in rode:
            out[key] = LedgerEntry(Decimal(0), True)
    return out


def read_ledger(keys: Iterable[str]) -> dict[str, LedgerEntry]:
    address = os.environ.get("AGENT_PUSHGATEWAY_URL") or DEFAULT_ADDRESS
    return parse_ledger(_fetch(address), tuple(keys))
