#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

MODEL_COMMIT=4dc835219baad18c2e705274ac54d49597703966
MODEL_PATH=vendor/MolGpKa
MODEL_URL=https://github.com/Xundrug/MolGpKa.git

mkdir -p vendor
if [[ ! -e "$MODEL_PATH" ]]; then
  git clone --quiet "$MODEL_URL" "$MODEL_PATH"
elif [[ ! -d "$MODEL_PATH/.git" ]]; then
  echo "Model directory exists but is not a Git checkout: $MODEL_PATH" >&2
  exit 1
fi

current_commit=$(git -C "$MODEL_PATH" rev-parse HEAD)
if [[ "$current_commit" != "$MODEL_COMMIT" ]]; then
  if [[ -n "$(git -C "$MODEL_PATH" status --porcelain)" ]]; then
    echo "MolGpKa has local changes; preserve or resolve them before switching to pinned commit $MODEL_COMMIT." >&2
    exit 1
  fi
  git -C "$MODEL_PATH" fetch --quiet origin "$MODEL_COMMIT"
  git -C "$MODEL_PATH" checkout --quiet --detach "$MODEL_COMMIT"
fi

verify_hash() {
  local file=$1 expected=$2 actual
  if [[ ! -f "$MODEL_PATH/models/$file" ]]; then
    echo "Required MolGpKa model file is missing: $MODEL_PATH/models/$file" >&2
    exit 1
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$MODEL_PATH/models/$file" | cut -d ' ' -f 1)
  elif command -v shasum >/dev/null 2>&1; then
    actual=$(shasum -a 256 "$MODEL_PATH/models/$file" | cut -d ' ' -f 1)
  else
    echo "Install sha256sum or shasum to verify the MolGpKa model files." >&2
    exit 1
  fi
  if [[ "$actual" != "$expected" ]]; then
    echo "MolGpKa model checksum mismatch for $file: expected $expected, got $actual." >&2
    exit 1
  fi
}

verify_hash weight_acid.pth e0cb05874937f17a4df6943f37beff1c76d14d760787c57d553ac56390147b39
verify_hash weight_base.pth 212021f43168208bd67a5c15750f9a176cf4d5906d73a85718f4b15ff8d4b95d
if [[ ! -f "$MODEL_PATH/src/utils/smarts_pattern.tsv" ]]; then
  echo "Required MolGpKa site-pattern file is missing: $MODEL_PATH/src/utils/smarts_pattern.tsv" >&2
  exit 1
fi

echo "MolGpKa is ready at pinned commit $MODEL_COMMIT."
