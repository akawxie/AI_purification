#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/setup-model.sh
exec .venv/bin/uvicorn purification.main:app --host 127.0.0.1 --port "${PURIFICATION_PORT:-8765}"
