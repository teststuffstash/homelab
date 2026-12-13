"""`python -m agent_gateway` — uvicorn on :8080, draining on SIGTERM (drain.py, GW-HEALTH §The drain on SIGTERM)."""

from __future__ import annotations

import os
import time

from .app import create_app
from .codex import CodexBackend
from .config import Settings
from .drain import build_server
from .logging import configure
from .native_oauth import NativeRefresh
from .sqlite_oauth import SqliteStore


def main() -> None:
    configure(os.environ.get("GATEWAY_LOG_LEVEL", "INFO"))
    settings = Settings.from_env()
    seed = os.environ.get("CODEX_SEED_FILE", "")
    backend = (CodexBackend(SqliteStore(settings.db_path, seed), NativeRefresh(time.time))
               if settings.upstreams.get("codex") and seed else None)
    app = create_app(settings, codex_backend=backend)
    # The drain budget is the upstream read budget: an open stream may take that long to end. uvicorn's
    # graceful-shutdown timeout is set to it too (build_server); the Deployment's grace is budget + 60 s.
    server = build_server(app, settings.read_timeout_s, host="0.0.0.0", port=int(os.environ.get("GATEWAY_PORT", "8080")),
                          log_config=None, access_log=False)
    server.run()


if __name__ == "__main__":
    main()
