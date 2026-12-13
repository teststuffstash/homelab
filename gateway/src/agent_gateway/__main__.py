"""`python -m agent_gateway` — uvicorn on :8080, draining on SIGTERM (drain.py, GW-HEALTH §The drain on SIGTERM)."""

from __future__ import annotations

import logging
import os
import time

from .app import create_served_app
from .codex import CodexBackend
from .config import Settings
from .drain import build_server
from .logging import configure
from .native_oauth import NativeRefresh
from .sqlite_oauth import SqliteStore
from .store import is_postgres


def main() -> None:
    configure(os.environ.get("GATEWAY_LOG_LEVEL", "INFO"))
    settings = Settings.from_env()
    seed = os.environ.get("CODEX_SEED_FILE", "")
    backend = None
    if settings.upstreams.get("codex") and seed:
        if is_postgres(settings.db_path):
            # The codex OAuth record on Postgres (advisory-lock fencing) is homelab#4470; until it lands the
            # rail has no credential backend under a postgresql:// GATEWAY_DB rather than a SQLite file named after the URI.
            logging.getLogger("gateway.main").error("codex: no credential backend — the OAuth store does not run on Postgres yet (homelab#4470)")
        else:
            backend = CodexBackend(SqliteStore(settings.db_path, seed), NativeRefresh(time.time))
    app = create_served_app(settings, codex_backend=backend)  # a StoreGate under a postgresql:// GATEWAY_DB — it carries the same drain
    # The drain budget is the upstream read budget: an open stream may take that long to end. uvicorn's
    # graceful-shutdown timeout is set to it too (build_server); the Deployment's grace is budget + 60 s.
    server = build_server(app, settings.read_timeout_s, host="0.0.0.0", port=int(os.environ.get("GATEWAY_PORT", "8080")),
                          log_config=None, access_log=False)
    server.run()


if __name__ == "__main__":
    main()
