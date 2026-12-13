"""`python -m agent_gateway` — uvicorn on :8080."""

from __future__ import annotations

import logging
import os
import time

import uvicorn

from .app import create_served_app
from .codex import CodexBackend
from .config import Settings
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
    app = create_served_app(settings, codex_backend=backend)
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("GATEWAY_PORT", "8080")), log_config=None, access_log=False)


if __name__ == "__main__":
    main()
