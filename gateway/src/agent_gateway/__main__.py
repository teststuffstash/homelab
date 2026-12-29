"""`python -m agent_gateway` — uvicorn on :8080, draining on SIGTERM (drain.py, GW-HEALTH §The drain on SIGTERM)."""

from __future__ import annotations

import os
import sys
import time

from .app import create_served_app
from .codex import CodexBackend
from .config import Settings
from .drain import build_server
from .logging import configure
from .native_oauth import NativeRefresh
from .pg_oauth import PostgresStore
from .sqlite_oauth import SqliteStore
from .store import is_postgres


def main() -> None:
    configure(os.environ.get("GATEWAY_LOG_LEVEL", "INFO"))
    settings = Settings.from_env()
    seed = os.environ.get("CODEX_SEED_FILE", "")
    backend = None
    if settings.upstreams.get("codex") and seed:
        # The codex OAuth record lives in the selected store (GW-CODEX-OAUTH): a postgresql:// GATEWAY_DB keeps it in
        # Postgres behind an advisory lock; a path keeps it in that SQLite file behind its flock.
        store = (PostgresStore(settings.db_path, seed) if is_postgres(settings.db_path)
                 else SqliteStore(settings.db_path, seed))
        backend = CodexBackend(store, NativeRefresh(time.time))
    app = create_served_app(settings, codex_backend=backend)  # a StoreGate under a postgresql:// GATEWAY_DB — it carries the same drain
    # The drain budget is the upstream read budget: an open stream may take that long to end. uvicorn's
    # graceful-shutdown timeout is set to it too (build_server); the Deployment's grace is budget + 60 s.
    server = build_server(app, settings.read_timeout_s, host="0.0.0.0", port=int(os.environ.get("GATEWAY_PORT", "8080")),
                          log_config=None, access_log=False)
    server.run()


def git_broker() -> None:
    """`python -m agent_gateway git-broker` — the git credential broker (git_broker.py): no settings, no store, no policy."""
    import uvicorn

    from .git_broker import create_broker_app

    configure(os.environ.get("GATEWAY_LOG_LEVEL", "INFO"))
    uvicorn.run(create_broker_app(), host="0.0.0.0", port=int(os.environ.get("GATEWAY_PORT", "8080")),
                log_config=None, access_log=False, timeout_graceful_shutdown=10)


if __name__ == "__main__":
    if sys.argv[1:2] == ["git-broker"]:
        git_broker()
        raise SystemExit(0)
    if sys.argv[1:2] == ["migrate"]:  # the one-shot SQLite → Postgres copy (migrate.py), not the server
        from .migrate import main as migrate_main

        raise SystemExit(migrate_main(sys.argv[2:]))
    main()
