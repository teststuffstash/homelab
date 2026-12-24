"""RETRO-STORE-READ (specs/pipeline.md): the series' store — `get(key, default)`, `put(key, value)`, `publications(series)`,
`checkpoints()` and `ledger()` over the bucket (`BucketStore`) and over a directory (`DirStore`).

A key nobody wrote reads as the default (a first run); any other failure raises `StoreError`, so a fault never
resets a checkpoint. The bucket store makes one `s5cmd` run per call through the `run` it is given
(`run(args, key) -> (exit, stdout, stderr) | None`, `key` = `"reader"` | `"writer"`; `None` = no answer);
`live_run` is the one it uses when given none.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

PREFIX = "_retro/"
LEDGER = "_ledger.jsonl"  # beside `_retro/`, not one of the series' keys
MISSING = ("NoSuchKey", "specified key does not exist")
TIMEOUT = 120


class StoreError(Exception):
    """Every raise of a store."""


def _missing(stderr: str) -> bool:
    return any(s in stderr for s in MISSING) or ("given object" in stderr and "not found" in stderr)


def _parse(text: str, where: str):
    try:
        return json.loads(text)
    except ValueError as e:
        raise StoreError(f"{where} holds a value that is not JSON: {e}") from e


def _rows(text: str, where: str) -> list:
    """One JSON value per line; a blank line is no row."""
    return [_parse(line, where) for line in text.split("\n") if line.strip()]


def _env(name: str) -> str:
    try:
        return os.environ[name]
    except KeyError:
        raise StoreError(f"{name} is not set") from None


def live_run(args: list[str], key: str):
    """One `s5cmd` run with the reader or the writer key; `None` when it cannot start or has not ended in 120 s."""
    role = "WRITER" if key == "writer" else "READER"
    env = dict(os.environ, AWS_REGION="garage", AWS_ACCESS_KEY_ID=_env(f"AGENT_TS_{role}_ID"), AWS_SECRET_ACCESS_KEY=_env(f"AGENT_TS_{role}_SECRET"))
    try:
        p = subprocess.run(["s5cmd", "--endpoint-url", _env("AGENT_TS_ENDPOINT"), *args], env=env, capture_output=True, text=True, errors="replace", check=False, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.returncode, p.stdout, p.stderr


class BucketStore:
    def __init__(self, bucket: str, run=None):
        self.prefix = f"s3://{bucket}/{PREFIX}"
        self.ledger_object = f"s3://{bucket}/{LEDGER}"
        self.run = run or live_run

    def get(self, key: str, default=None):
        obj = self.prefix + key
        out = self._cat(obj)
        return default if out is None else _parse(out, obj)

    def ledger(self) -> list:
        """The rows of the task ledger, in the order of its lines; a ledger the bucket does not hold has none."""
        return _rows(self._cat(self.ledger_object) or "", self.ledger_object)

    def _cat(self, obj: str) -> str | None:
        """What one `cat` of the object writes; `None` when the bucket does not hold it."""
        answer = self.run(["cat", obj], "reader")
        if answer is None:
            raise StoreError(f"read of {obj} gave no answer")
        code, out, err = answer
        if code != 0:
            if _missing(err or ""):
                return None
            raise StoreError(f"read of {obj} failed ({code}): {err}")
        return out or ""

    def publications(self, series: str) -> list[str]:
        """The keys `<series>/runs/<until>/publication.json` the bucket holds, in ascending order."""
        runs = f"{series}/runs/"
        return sorted(runs + name for name in self._list(f"{self.prefix}{runs}*/publication.json"))

    def checkpoints(self) -> list[str]:
        """The keys `<series>/checkpoint.json` the bucket holds, in ascending order."""
        return sorted(self._list(f"{self.prefix}*/checkpoint.json"))

    def _list(self, pattern: str) -> list[str]:
        """The last word of each line of one `ls`: the object's key after the pattern's wildcard-free prefix."""
        answer = self.run(["ls", pattern], "reader")
        if answer is None:
            raise StoreError(f"list of {pattern} gave no answer")
        code, out, err = answer
        if code != 0:
            if "no object found" in (err or ""):
                return []
            raise StoreError(f"list of {pattern} failed ({code}): {err}")
        return [line.split()[-1] for line in (out or "").splitlines() if line.strip()]

    def put(self, key: str, value) -> None:
        obj = self.prefix + key
        try:
            text = json.dumps(value)
        except (TypeError, ValueError) as e:
            raise StoreError(f"value for {obj} is not JSON: {e}") from e
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "data.json"
            f.write_text(text, encoding="utf-8")
            answer = self.run(["cp", str(f), obj], "writer")
        if answer is None:
            raise StoreError(f"write of {obj} gave no answer")
        if answer[0] != 0:
            raise StoreError(f"write of {obj} failed ({answer[0]}): {answer[2]}")


class DirStore:
    def __init__(self, root):
        self.root = Path(root)

    def get(self, key: str, default=None):
        p = self.root / key
        if not p.exists():
            return default
        return _parse(self._read(p), str(p))

    def ledger(self) -> list:
        """The rows of the task ledger, in the order of its lines; a directory without the file has none."""
        p = self.root / LEDGER
        return _rows(self._read(p), str(p)) if p.exists() else []

    def _read(self, p: Path) -> str:
        try:
            return p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise StoreError(f"read of {p} failed: {e}") from e

    def publications(self, series: str) -> list[str]:
        """The keys `<series>/runs/<until>/publication.json` the directory holds, in ascending order."""
        return self._list(self.root / series / "runs", "*/publication.json")

    def checkpoints(self) -> list[str]:
        """The keys `<series>/checkpoint.json` the directory holds, in ascending order."""
        return self._list(self.root, "*/checkpoint.json")

    def _list(self, under: Path, pattern: str) -> list[str]:
        try:
            return sorted(p.relative_to(self.root).as_posix() for p in under.glob(pattern) if p.is_file())
        except OSError as e:
            raise StoreError(f"list of {under} failed: {e}") from e

    def put(self, key: str, value) -> None:
        p = self.root / key
        try:
            text = json.dumps(value, indent=2) + "\n"
            p.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=p.name + ".", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(text)
                os.replace(tmp, p)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
        except (OSError, TypeError, ValueError) as e:
            raise StoreError(f"write of {p} failed: {e}") from e
