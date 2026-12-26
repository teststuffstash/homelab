#!/usr/bin/env bash
# THE gate for the scan island (run inside its devbox: `cd islands/scan && devbox run ci`):
#   uv sync --frozen → ruff → pytest (4 xdist workers). Modelled on gateway/scripts/ci.sh without its site/evidence legs.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "== scan island ci: $(pwd)"
export UV_PYTHON_PREFERENCE="${UV_PYTHON_PREFERENCE:-only-system}"

echo "== uv sync --frozen"
bash ../../scripts/uv-sync-retry.sh --frozen --quiet   # one retry on the shared-cache lock race

echo "== ruff check"
uv run --frozen --no-sync ruff check src tests scripts

echo "== pytest"
uv run --frozen --no-sync pytest -q -n 4
