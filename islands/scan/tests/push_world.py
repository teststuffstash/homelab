"""Serve one recorded pushgateway world (`specs/worlds/<name>/`) to a process through the island's fake pushgateway.

    w = PushWorld("push-scan")
    w.set("agent_scan_in_deterministic", {"job": "agent_scan_phase", ...}, "0")   # one sample's value
    w.add("agent_board_x", labels, {"item": "issue-1"}, value="1")                # a copy right after its original
    w.fault("push", "status", status=503)
    run = w.run([sys.executable, "-m", "scan_island.signals"])      # AGENT_PUSHGATEWAY_URL = the fake
    with w.serve() as served:                                       # compose with World/KubeWorld
        World("pr-board").run(argv, env={"AGENT_PUSHGATEWAY_URL": served.url})

The world on disk is never written and no method removes a sample: a push is recorded, never applied.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from .fake_pushgateway import FakePushgateway
from .world import SCRUB, WORLDS, OverrideRefused, Run, UnrecordedCall, parse_provenance

__all__ = ["PushWorld", "UnrecordedCall", "OverrideRefused"]

_spec = importlib.util.spec_from_file_location("record_push_world", Path(__file__).resolve().parent.parent / "scripts" / "record_push_world.py")
assert _spec and _spec.loader
_rec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rec)
FAULT_KINDS = ("fail", "status")


def _render(name: str, labels: dict[str, str], value: str) -> str:
    inner = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
    return f"{name}{{{inner}}} {value}" if labels else f"{name} {value}"


def _escape(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class PushWorld:
    def __init__(self, name: str, root: Path = WORLDS) -> None:
        self.name = name
        self.dir = root / name
        self.provenance = parse_provenance((self.dir / "provenance.yaml").read_text("utf-8"))
        self._lines = (self.dir / "metrics.txt").read_text("utf-8").split("\n")
        if self._lines and self._lines[-1] == "":
            self._lines.pop()
        self._faults: list[dict] = []

    def _find(self, name: str, labels: dict[str, str]) -> int | None:
        for i, ln in enumerate(self._lines):
            s = _rec.parse_sample(ln)
            if s is not None and s[0] == name and s[1] == labels:
                return i
        return None

    @staticmethod
    def _text(value: object) -> str:
        if not isinstance(value, str):
            raise OverrideRefused(f"a value is text, written verbatim; got {type(value).__name__}")
        return value

    def set(self, name: str, labels: dict[str, str], value: str) -> PushWorld:
        """Change the value of the one recorded sample `name` with exactly `labels`."""
        value = self._text(value)
        i = self._find(name, labels)
        if i is None:
            raise OverrideRefused(f"{self.name}: no sample {name} with labels {labels}")
        m = _rec._SAMPLE.match(self._lines[i])
        assert m
        self._lines[i] = self._lines[i][: m.start(3)] + value
        return self

    def add(self, name: str, labels: dict[str, str], changes: dict[str, str], value: str | None = None) -> PushWorld:
        """Append, directly after the recorded sample (`name`, `labels`), a copy with label values `changes` applied."""
        if value is not None:
            value = self._text(value)
        i = self._find(name, labels)
        if i is None:
            raise OverrideRefused(f"{self.name}: no sample {name} with labels {labels}")
        missing = sorted(set(changes) - set(labels))
        if missing:
            raise OverrideRefused(f"{self.name}: sample {name} has no label {missing} — a copy changes labels that exist")
        new = {**labels, **changes}
        if self._find(name, new) is not None:
            raise OverrideRefused(f"{self.name}: {name} with labels {new} is already in the answer — the exposition forbids a duplicate")
        m = _rec._SAMPLE.match(self._lines[i])
        assert m
        old_value = m.group(3)
        line = _render(name, {k: _escape(v) for k, v in new.items()}, value if value is not None else old_value)
        self._lines.insert(i + 1, line)
        return self

    def fault(self, target: str, kind: str, occurrence: int | None = 1, status: int | None = None) -> PushWorld:
        """Replace one answer: `target` is `metrics.txt` or `push`, `occurrence` its n-th request (None: every one)."""
        if kind not in FAULT_KINDS:
            raise ValueError(f"fault kind {kind!r}: want one of {FAULT_KINDS}")
        if target not in ("metrics.txt", "push"):
            raise ValueError(f"{self.name}: no read file or write op {target!r}")
        if occurrence is not None and occurrence < 1:
            raise ValueError(f"occurrence {occurrence}: requests count from 1 (None for every one)")
        if kind == "status" and not isinstance(status, int):
            raise ValueError("a `status` fault names the HTTP status")
        self._faults.append({"target": target, "kind": kind, "occurrence": occurrence, "status": status})
        return self

    @contextmanager
    def serve(self) -> Iterator[FakePushgateway]:
        jobs = [j for w in self.provenance.get("writes", []) for j in w.get("jobs", [])]
        fake = FakePushgateway("\n".join(self._lines) + "\n", jobs, list(self._faults)).start()
        try:
            yield fake
        finally:
            fake.stop()
        bad = [r for r in fake.requests if r.get("unrecorded")]
        if bad:
            raise UnrecordedCall(f"world {self.name} holds no answer for: " + "; ".join(f"{r['method']} {r['path']}" for r in bad))

    def run(self, argv: Sequence[str], env: dict[str, str] | None = None, cwd: Path | None = None, input: str | None = None) -> Run:
        with self.serve() as fake:
            full = {k: v for k, v in os.environ.items() if k not in SCRUB}
            full.update(env or {})
            if "AGENT_PUSHGATEWAY_URL" not in (env or {}):
                full["AGENT_PUSHGATEWAY_URL"] = fake.url
            # `input` is the process's standard input; None is an empty one, never the test runner's own.
            p = subprocess.run(
                list(argv), env=full, cwd=cwd, input=input if input is not None else "", capture_output=True, text=True, check=False
            )
        return Run(p.returncode, p.stdout, p.stderr, fake.requests)
