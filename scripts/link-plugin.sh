#!/usr/bin/env bash
# Symlinks the working copy into a QGIS profile so QGIS loads edits on restart or Plugin Reloader.
# Usage: scripts/link-plugin.sh [profile]   (QGIS_PLUGINS_DIR overrides the Linux profile path)
set -euo pipefail

profile="${1:-default}"
plugins_dir="${QGIS_PLUGINS_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/QGIS/QGIS3/profiles/$profile/python/plugins}"
source_dir="$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")/../cbc_circles")"
target="$plugins_dir/cbc_circles"

if [[ -e "$target" && ! -L "$target" ]]; then
  printf 'link-plugin: %s exists and is not a symlink; remove it first\n' "$target" >&2
  exit 1
fi

mkdir -p -- "$plugins_dir"
ln -sfn -- "$source_dir" "$target"
printf 'Linked %s -> %s\n' "$target" "$source_dir"
