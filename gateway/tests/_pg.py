"""The store contract suite's Postgres leg (GW-STORE, homelab#4469): ONE throwaway server per pytest
process, from the gateway devbox's `postgresql` package — `initdb` into a temp dir, `pg_ctl start`
listening on a unix socket and on 127.0.0.1 at a port the OS handed free at the first start (`start_server()` binds that same port again), stopped and removed
at exit. Each test that asks gets a fresh database (`fresh_db()`), so tests never share rows.

A run without the binaries FAILS — `pytest.fail`, never a skip: the Postgres leg is half the
contract, and a CI image that lost the package must go red, not quietly prove SQLite alone."""

from __future__ import annotations

import atexit
import functools
import os
import shutil
import socket
import subprocess
import tempfile
import time
import uuid
from urllib.parse import quote

import pytest

DB_USER = "gateway"
_CTL: dict[str, str] = {}  # the running server's data dir, options and log (stop_server / start_server)


@functools.cache
def _server() -> str:
    """Start the server once; return its socket directory."""
    missing = [b for b in ("initdb", "pg_ctl") if shutil.which(b) is None]
    if missing:
        pytest.fail(f"the Postgres leg needs {', '.join(missing)} on PATH — run the suite inside the gateway devbox "
                    "(`devbox run test` / `devbox run ci`; devbox.json carries `postgresql`)", pytrace=False)
    # The socket path must stay under the kernel's ~107-byte sun_path: a short /tmp dir, not $TMPDIR's depth.
    root = tempfile.mkdtemp(prefix="gwpg-", dir="/tmp" if os.path.isdir("/tmp") else None)
    data, sock = os.path.join(root, "data"), os.path.join(root, "s")
    os.mkdir(sock)
    subprocess.run(["initdb", "-D", data, "-U", DB_USER, "--auth=trust", "-E", "UTF8", "--no-sync", "--no-instructions"],
                   check=True, capture_output=True)
    with socket.socket() as probe:  # the OS hands a free port; the server binds it right after (and again at start_server())
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    opts = f"-k {sock} -p {port} -c listen_addresses=127.0.0.1 -c fsync=off -c max_connections=100"
    _CTL.update(data=data, opts=opts, log=os.path.join(root, "log"), port=str(port))
    subprocess.run(["pg_ctl", "-D", data, "-o", opts, "-l", _CTL["log"], "-w", "start"], check=True, capture_output=True)

    def _stop() -> None:
        subprocess.run(["pg_ctl", "-D", data, "-m", "immediate", "stop"], capture_output=True)
        shutil.rmtree(root, ignore_errors=True)

    atexit.register(_stop)
    return sock


def uri(dbname: str, password: str | None = None) -> str:
    """A postgresql:// URI to `dbname` on the throwaway server (over its unix socket)."""
    auth = DB_USER + (f":{password}" if password else "")
    return f"postgresql://{auth}@/{dbname}?host={quote(_server(), safe='')}&port={_CTL['port']}"


def tcp_uri(dbname: str) -> str:
    """A postgresql:// URI to `dbname` over TCP (127.0.0.1) — the transport the server-side keepalives act on."""
    _server()
    return f"postgresql://{DB_USER}@127.0.0.1:{_CTL['port']}/{dbname}"


def create_db(dbname: str) -> None:
    import psycopg

    with psycopg.connect(uri("postgres"), autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')


def fresh_db(tcp: bool = False) -> str:
    """A new, empty database on the server; its URI (over TCP when `tcp`, else the unix socket)."""
    name = "t_" + uuid.uuid4().hex[:16]
    create_db(name)
    return tcp_uri(name) if tcp else uri(name)


def terminate_backends(dbname_uri: str) -> int:
    """End every server process serving the URI's database — the connection-loss event, server side."""
    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    db = conninfo_to_dict(dbname_uri)["dbname"]
    with psycopg.connect(uri("postgres"), autocommit=True) as conn:
        rows = conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                            (db,)).fetchall()
        # pg_terminate_backend only signals: wait until the server has really ended them
        deadline = time.monotonic() + 5
        while conn.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = %s", (db,)).fetchone()[0] and time.monotonic() < deadline:
            time.sleep(0.02)
    return len(rows)


def _dbname(dbname_uri: str) -> str:
    from psycopg.conninfo import conninfo_to_dict

    return conninfo_to_dict(dbname_uri)["dbname"]


def refuse_connections(dbname_uri: str) -> None:
    """GW-STORE-OUTAGE's `refused` event: the database refuses every new connection (ALLOW_CONNECTIONS false —
    superusers included) and the ones open are ended — a store that does not answer, the server itself up."""
    import psycopg

    with psycopg.connect(uri("postgres"), autocommit=True) as conn:
        conn.execute(f'ALTER DATABASE "{_dbname(dbname_uri)}" ALLOW_CONNECTIONS false')
    terminate_backends(dbname_uri)


def allow_connections(dbname_uri: str) -> None:
    """The `refused` event's end: the database takes connections again."""
    import psycopg

    with psycopg.connect(uri("postgres"), autocommit=True) as conn:
        conn.execute(f'ALTER DATABASE "{_dbname(dbname_uri)}" ALLOW_CONNECTIONS true')


def stop_server() -> None:
    """GW-STORE-OUTAGE's `stopped` event: the whole server stops (fast shutdown — every connection ended)."""
    _server()
    subprocess.run(["pg_ctl", "-D", _CTL["data"], "-m", "fast", "-w", "stop"], check=True, capture_output=True)


def start_server() -> None:
    """The `stopped` event's end: the same server, data and socket, started again."""
    subprocess.run(["pg_ctl", "-D", _CTL["data"], "-o", _CTL["opts"], "-l", _CTL["log"], "-w", "start"],
                   check=True, capture_output=True)
