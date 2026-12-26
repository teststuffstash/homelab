"""The migration verb — `python -m agent_gateway migrate --from <sqlite> --to <postgresql URI>` (homelab#4474, Goal
#4465 pin 9; unlabelled chassis test like test_python_version_set: GW-STORE's page names no migration row yet).
World: no gateway — each row fills a SQLite store through `Store`, then runs the verb against a fresh database on
the throwaway server tests/_pg.py starts.

| row | situation | expect |
|---|---|---|
| a populated store copies, counts and the codex record verified | sessions, requests, strikes, a codex record | exit 0; every table's count equal; the record equal |
| the identity sequences move past the copied ids | a copied store, then a new request row | the new id is above every copied one |
| a non-empty target is refused untouched | the target already holds a session | exit 2; its rows unchanged |
| a failing copy leaves the target empty | one row the target cannot hold | exit nonzero; every table still empty |
| a store without a codex record verifies absent on both sides | no codex_oauth row | exit 0 |
| a source that is not a SQLite file is refused | a text file | exit 2 |
"""

from __future__ import annotations

import sqlite3

import pytest

from agent_gateway.__main__ import main as _server_main  # noqa: F401 — the module imports clean
from agent_gateway.migrate import main
from agent_gateway.store import Store, Usage

from . import _pg

CODEX_DDL = """CREATE TABLE IF NOT EXISTS codex_oauth (
    id INTEGER PRIMARY KEY CHECK(id=1), access TEXT NOT NULL, refresh TEXT NOT NULL, account TEXT NOT NULL,
    expires REAL NOT NULL, state TEXT NOT NULL, seed_hash TEXT NOT NULL)"""


def _fields(**over) -> dict:
    base = dict(id="s1", token_hash="h1", stack="st", role="worker", task="t", rail="opencode", harness="opencode", model="m",
                created_at=1000.0, expires_at=2000.0)
    return {**base, **over}


def _source(tmp_path, codex: bool = True) -> str:
    path = str(tmp_path / "gateway.db")
    s = Store(path)
    s.create_session(**_fields())
    s.create_session(**_fields(id="s2", token_hash="h2"))
    for ts in (1100.0, 1200.0, 1300.0):
        s.record_request("s1", 200, 10, Usage(tokens_in=5, tokens_out=3), ts=ts, provider="p")
    s.add_strike("st", "t", "opencode", "m", "p", "klass", "model", "src", "s1", 1100.0)
    s.mark_set("model", "m", 3000.0)
    s.meta_set("k", 1.5)
    s.close()
    if codex:
        db = sqlite3.connect(path)
        db.execute(CODEX_DDL)
        db.execute("INSERT INTO codex_oauth VALUES (1,'acc','ref','acct',1234.5,'ready','hash')")
        db.commit()
        db.close()
    return path


def _pg_rows(uri: str, sql: str) -> list[tuple]:
    import psycopg

    with psycopg.connect(uri, autocommit=True) as c:
        return [tuple(r) for r in c.execute(sql).fetchall()]


def test_a_populated_store_copies_and_verifies(tmp_path, capsys):
    src, dst = _source(tmp_path), _pg.fresh_db()
    assert main(["--from", src, "--to", dst]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "requests: source 3 rows, target 3" in out and "codex record read back: present" in out
    assert _pg_rows(dst, "SELECT access, refresh, account, expires, state FROM codex_oauth") == [("acc", "ref", "acct", 1234.5, "ready")]
    assert _pg_rows(dst, "SELECT count(*) FROM sessions") == [(2,)]


def test_the_identity_sequences_move_past_the_copied_ids(tmp_path):
    src, dst = _source(tmp_path), _pg.fresh_db()
    assert main(["--from", src, "--to", dst]) == 0
    top = _pg_rows(dst, "SELECT max(id) FROM requests")[0][0]
    s = Store(dst)
    s.record_request("s1", 200, 10, Usage(tokens_in=1, tokens_out=1), ts=1400.0)  # would collide on id 1 had setval not run
    s.close()
    assert _pg_rows(dst, "SELECT max(id) FROM requests")[0][0] > top
    assert _pg_rows(dst, "SELECT count(*) FROM requests") == [(4,)]


def test_a_non_empty_target_is_refused_untouched(tmp_path, capsys):
    src, dst = _source(tmp_path), _pg.fresh_db()
    s = Store(dst)
    s.create_session(**_fields(id="other", token_hash="hx"))
    s.close()
    assert main(["--from", src, "--to", dst]) == 2
    assert "not empty" in capsys.readouterr().err
    assert _pg_rows(dst, "SELECT id FROM sessions") == [("other",)]


def test_a_failing_copy_leaves_the_target_empty(tmp_path):
    src, dst = _source(tmp_path), _pg.fresh_db()
    db = sqlite3.connect(src)
    db.execute("UPDATE strikes SET class = 'bad' || char(0)")  # Postgres text cannot hold NUL
    db.commit()
    db.close()
    with pytest.raises(Exception):  # noqa: B017, PT011 — psycopg's DataError, whatever its subclass
        main(["--from", src, "--to", dst])
    assert _pg_rows(dst, "SELECT (SELECT count(*) FROM sessions) + (SELECT count(*) FROM requests) + (SELECT count(*) FROM codex_oauth)") == [(0,)]


def test_a_store_without_a_codex_record_verifies_absent(tmp_path, capsys):
    src, dst = _source(tmp_path, codex=False), _pg.fresh_db()
    assert main(["--from", src, "--to", dst]) == 0
    assert "absent on both sides" in capsys.readouterr().out


def test_a_source_that_is_not_sqlite_is_refused(tmp_path, capsys):
    bad = tmp_path / "x.db"
    bad.write_text("not a database" * 100)
    assert main(["--from", str(bad), "--to", _pg.fresh_db()]) == 2
    assert "refused" in capsys.readouterr().err
