#!/usr/bin/env bash
# Builds the QGIS plugin zip containing only qbird/ plus LICENSE, with metadata.txt version stamped.
# Usage: scripts/build-plugin-zip.sh <version-or-tag> [output-zip]
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 ]]; then
  printf 'Usage: %s <version-or-tag> [output-zip]\n' "$0" >&2
  exit 1
fi

raw_version="$1"
version="${raw_version#v}"

if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$ ]]; then
  printf 'build-plugin-zip: invalid version "%s" (expected e.g. 0.1.0 or v0.1.0)\n' "$raw_version" >&2
  exit 1
fi

repo_root="$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")/..")"
output_arg="${2:-$repo_root/dist/qbird-$version.zip}"
output_zip="$(python3 -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "$output_arg")"

tmp_dir="$(mktemp -d)"
trap 'rm -rf -- "$tmp_dir"' EXIT

cp -R -- "$repo_root/qbird" "$tmp_dir/qbird"
cp -- "$repo_root/LICENSE" "$tmp_dir/qbird/LICENSE"

find "$tmp_dir/qbird" -type d -name '__pycache__' -exec rm -rf -- {} +
find "$tmp_dir/qbird" -type f \( -name '*.pyc' -o -name '*.pyo' -o -name '.DS_Store' \) -delete

python3 - "$tmp_dir/qbird/metadata.txt" "$version" "$tmp_dir" "$output_zip" <<'PY'
import re
import sys
import zipfile
from pathlib import Path

metadata_path = Path(sys.argv[1])
version = sys.argv[2]
staging_root = Path(sys.argv[3])
output_zip = Path(sys.argv[4])

content = metadata_path.read_text(encoding="utf-8")
updated, count = re.subn(r"(?m)^version=.*$", f"version={version}", content)
if count != 1:
    sys.exit(f"build-plugin-zip: expected 1 version= line in metadata.txt, found {count}")
metadata_path.write_text(updated, encoding="utf-8")

output_zip.parent.mkdir(parents=True, exist_ok=True)
plugin_dir = staging_root / "qbird"
with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for path in sorted(plugin_dir.rglob("*")):
        if path.is_file():
            zf.write(path, path.relative_to(staging_root).as_posix())
PY

printf 'Built %s (version %s)\n' "$output_zip" "$version"
