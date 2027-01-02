#!/usr/bin/env bash
# THE gate for the review island: `bash islands/review/scripts/ci.sh` from the repo root (diff-ci's
# `-- bash islands/review/scripts/ci.sh` row reaches it). It enters the island's OWN devbox, then:
# uv sync --frozen → ruff → pytest (raw Allure results in allure-results/, local only).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -z "${REVIEW_ISLAND_IN_DEVBOX:-}" ]; then
  export REVIEW_ISLAND_IN_DEVBOX=1
  exec devbox run -- bash scripts/ci.sh
fi

echo "== review island ci: $(pwd)"
export UV_PYTHON_PREFERENCE="${UV_PYTHON_PREFERENCE:-only-system}"

echo "== uv sync --frozen"
bash ../../scripts/uv-sync-retry.sh --frozen --quiet   # one retry on the shared-cache lock race

echo "== ruff check"
uv run --frozen --no-sync ruff check src tests scripts

echo "== pytest"
uv run --frozen --no-sync pytest -q

echo "== review island ci: green"
