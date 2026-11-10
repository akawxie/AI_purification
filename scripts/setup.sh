#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p vendor
MODEL_COMMIT=4dc835219baad18c2e705274ac54d49597703966
if [[ ! -d vendor/MolGpKa/.git ]]; then
  git clone https://github.com/Xundrug/MolGpKa.git vendor/MolGpKa
  git -C vendor/MolGpKa checkout --detach "$MODEL_COMMIT"
fi
if [[ "$(git -C vendor/MolGpKa rev-parse HEAD)" != "$MODEL_COMMIT" ]]; then
  echo "MolGpKa revision differs from the tested revision. Review before updating." >&2
  exit 1
fi
uv venv --python 3.11 --allow-existing .venv
uv pip install --python .venv/bin/python -r requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
echo "Installed. Start with: bash scripts/run.sh"
