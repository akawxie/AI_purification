#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/setup-model.sh
uv venv --python 3.11 --allow-existing .venv
uv pip install --python .venv/bin/python -r requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
echo "Installed. Start with: bash scripts/run.sh (Linux/macOS) or .\\scripts\\run.ps1 (Windows)"
