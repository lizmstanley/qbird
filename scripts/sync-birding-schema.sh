#!/usr/bin/env bash
set -euo pipefail

TAG="${1:-v0.1.0}"
REPO="lizmstanley/birding-schema"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY_DEST="${ROOT_DIR}/qbird/core/birding_schema"
CASES_DEST="${ROOT_DIR}/tests/fixtures/birding_schema"
MANIFEST="${PY_DEST}/MANIFEST.json"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

TARBALL="${TMP_DIR}/birding-schema.tar.gz"
URL="https://github.com/${REPO}/archive/refs/tags/${TAG}.tar.gz"

echo "Downloading ${REPO} ${TAG}..."
curl -fsSL "${URL}" -o "${TARBALL}"

SRC_DIR="${TMP_DIR}/src"
mkdir -p "${SRC_DIR}"
tar -xzf "${TARBALL}" --strip-components=1 -C "${SRC_DIR}"

rm -rf "${PY_DEST}" "${CASES_DEST}"
mkdir -p "${PY_DEST}" "${CASES_DEST}"

cp -R "${SRC_DIR}/generated/python/birding_schema/." "${PY_DEST}/"
cp -R "${SRC_DIR}/cases/." "${CASES_DEST}/"

python3 - "${ROOT_DIR}" "${REPO}" "${TAG}" "${MANIFEST}" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
repo = sys.argv[2]
tag = sys.argv[3]
manifest_path = Path(sys.argv[4])

files: dict[str, str] = {}
for base in (root / "qbird/core/birding_schema", root / "tests/fixtures/birding_schema"):
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path == manifest_path:
            continue
        rel = path.relative_to(root).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        files[rel] = digest

manifest = {
    "repo": repo,
    "tag": tag,
    "files": files,
}
manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY

echo "Synced ${REPO}@${TAG} and wrote ${MANIFEST}"
