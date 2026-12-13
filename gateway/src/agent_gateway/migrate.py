"""`python -m agent_gateway migrate --from <sqlite path> --to <postgresql URI>` (GW-STORE, Goal homelab#4465 pin 9).

Copies a SQLite store into an empty Postgres one — every table, the codex OAuth record included — in ONE
transaction, so a failure leaves the target exactly as empty as it was found. Then, on a fresh connection,
verifies what landed: the row count of every table against the source and the codex record read back
field for field. Exit 0 only when all of it matches.

* a target holding any row in any table is refused before a byte is written (a second run never doubles a copy);
* the target's schema is the gateway's own (`Store(uri)` applies it), so the copy cannot drift from what the
  gateway reads; a source column the target lacks, or a source table the target lacks, refuses the copy;
* a source from before an additive column copies by the columns it has — the target's defaults fill the rest;
* each identity column is moved past the largest copied id, so the first row the gateway inserts afterwards
  does not collide with a copied one.

The source is opened read-only and never changed. Run it in the window with the gateway scaled to zero
(gateway/README.md §Migrating the PVC store to Postgres): rows written while it copies are not copied.
"""

from __future__ import annotations

import argparse
import contextlib
import sqlite3
import sys
from pathlib import Path

from .pg_oauth import _DDL as CODEX_DDL
from .store import Store, _where, is_postgres

CODEX_TABLE = "codex_oauth"
BATCH = 1000


class Refused(Exception):
    """The migration will not (or cannot) start: nothing was written."""


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _source_tables(src: sqlite3.Connection) -> dict[str, list[str]]:
    """table → its columns, for every user table of the source."""
    names = [r[0] for r in src.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY name")]
    return {n: [r[1] for r in src.execute(f"PRAGMA table_info({_q(n)})")] for n in names}


def _target_tables(conn) -> dict[str, list[str]]:
    rows = conn.execute("SELECT table_name, column_name FROM information_schema.columns "
                        "WHERE table_schema = current_schema() ORDER BY table_name, ordinal_position").fetchall()
    out: dict[str, list[str]] = {}
    for table, column in rows:
        out.setdefault(table, []).append(column)
    return out


def _counts(execute, tables) -> dict[str, int]:
    return {t: execute(f"SELECT count(*) FROM {_q(t)}").fetchone()[0] for t in sorted(tables)}


def _open_source(path: str) -> sqlite3.Connection:
    p = Path(path)
    if not p.is_file():
        raise Refused(f"source {path!r} is not a file")
    try:
        src = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
        src.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.Error as e:
        raise Refused(f"source {path!r} is not a readable SQLite database: {e}") from e
    return src


def migrate(source: str, target: str, out=print) -> bool:
    """Copy `source` (a SQLite file) into `target` (a postgresql:// URI), verify it; True only when every check holds.
    Raises Refused when it will not start, and lets a copy failure through — in both cases the target is untouched."""
    import psycopg

    if not is_postgres(target):
        raise Refused("--to must be a postgresql:// URI")
    if is_postgres(source):
        raise Refused("--from must be a SQLite file path")
    src = _open_source(source)
    store = Store(target)  # applies the gateway's own schema (idempotent, additive) on the target
    try:
        if not store.ping():
            raise Refused(f"target {_where(target)} does not answer")
    finally:
        store.close()
    try:
        with psycopg.connect(target, autocommit=True, connect_timeout=5) as conn:
            conn.execute(CODEX_DDL)  # the codex record's table: the codex store makes it, not the Store
            have = _target_tables(conn)
            full = {t: n for t, n in _counts(conn.execute, have).items() if n}
            if full:
                raise Refused(f"target {_where(target)} is not empty ({', '.join(f'{t}={n}' for t, n in full.items())}) — "
                              "migrate into a fresh database")
            tables = _source_tables(src)
            for t, cols in tables.items():
                if t not in have:
                    raise Refused(f"source table {t!r} does not exist on the target — a source newer than this gateway?")
                if missing := [c for c in cols if c not in have[t]]:
                    raise Refused(f"source column(s) {t}.{', '.join(missing)} do not exist on the target")
            src.execute("BEGIN")  # one read snapshot: the counts below describe the rows that were copied
            src_counts = _counts(src.execute, tables)
            with conn.transaction():
                for t, cols in tables.items():
                    sql = f"INSERT INTO {_q(t)} ({', '.join(map(_q, cols))}) VALUES ({', '.join(['%s'] * len(cols))})"
                    cur = src.execute(f"SELECT {', '.join(map(_q, cols))} FROM {_q(t)}")
                    with conn.cursor() as pg:
                        while batch := cur.fetchmany(BATCH):
                            pg.executemany(sql, batch)
                for t in (t for t, cols in tables.items() if "id" in cols):  # identity columns: the next id is past every copied one
                    seq = conn.execute("SELECT pg_get_serial_sequence(%s, 'id')", (_q(t),)).fetchone()[0]
                    if seq:
                        conn.execute("SELECT setval(%s, (SELECT COALESCE(max(id), 0) + 1 FROM " + _q(t) + "), false)", (seq,))
            codex_src = (src.execute(f"SELECT * FROM {CODEX_TABLE} ORDER BY id").fetchall() if CODEX_TABLE in tables else [])
    finally:
        with contextlib.suppress(sqlite3.Error):
            src.close()

    ok = True
    with psycopg.connect(target, autocommit=True, connect_timeout=5) as conn:  # a fresh connection: what is committed
        landed = _counts(conn.execute, have)
        for t in sorted(have):
            want = src_counts.get(t, 0)
            match = landed[t] == want
            ok &= match
            out(f"{'ok  ' if match else 'FAIL'} {t}: source {want} rows, target {landed[t]}")
        cols = tables.get(CODEX_TABLE) or []
        read_back = (conn.execute(f"SELECT {', '.join(map(_q, cols))} FROM {CODEX_TABLE} ORDER BY id").fetchall() if cols else [])
        match = [tuple(r) for r in codex_src] == [tuple(r) for r in read_back]
        ok &= match
        out(f"{'ok  ' if match else 'FAIL'} codex record read back: {'present, every field equal' if read_back and match else ('absent on both sides' if match else 'differs')}")
    out("migrated: every table's row count and the codex record match" if ok else "FAILED: the target does not match the source")
    return ok


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m agent_gateway migrate",
                                 description="copy a SQLite gateway store into an empty Postgres one, then verify it")
    ap.add_argument("--from", dest="source", required=True, help="the SQLite store file (the PVC's gateway.db)")
    ap.add_argument("--to", dest="target", required=True, help="the postgresql:// URI of an empty database")
    args = ap.parse_args(argv)
    try:
        return 0 if migrate(args.source, args.target) else 1
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
