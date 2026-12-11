# QBird

QGIS plugin for eBird hotspots and sightings plus Christmas Bird Count (CBC) tools. See `README.md` for user installation, eBird data terms, and usage.

## Commands

| Command | Purpose |
| --- | --- |
| `uv venv --system-site-packages --python /usr/bin/python3 && uv sync --locked` | Create `.venv` with access to system QGIS bindings (`qgis` is not on PyPI; without `--system-site-packages`, `pytest` fails to import `qgis`). Add `--clear` if `.venv` already exists. |
| `uv run ruff format --check` | Check Python formatting (excludes `qbird/core/birding_schema/`). |
| `uv run ruff check` | Lint Python code (`TID251` enforces no QGIS/PyQt imports in `qbird/core/`). |
| `uv run mypy` | Run strict type checks on `qbird/` and `tests/` (Python 3.10 target). |
| `uv run shellcheck scripts/*.sh` | Lint shell scripts. |
| `uv run pytest` | Run the test suite against headless QGIS (`tests/conftest.py` sets `QT_QPA_PLATFORM=offscreen`). |
| `scripts/link-plugin.sh [profile]` | Symlink `qbird/` into a local QGIS profile's `python/plugins/` (default profile: `default`; override path with `QGIS_PLUGINS_DIR`). |
| `scripts/build-plugin-zip.sh <version-or-tag> [output-zip]` | Package `qbird/` and `LICENSE` into `dist/qbird-<version>.zip` and stamp `version=` in the staged `metadata.txt` without modifying the working tree. |
| `scripts/sync-birding-schema.sh [tag]` | Download `lizmstanley/birding-schema` (default `v0.1.0`) from GitHub into `qbird/core/birding_schema/` and `tests/fixtures/birding_schema/` and rewrite `MANIFEST.json`. |

## Layout

- `qbird/` — QGIS plugin package (entry points, dialogs, layer builders, `metadata.txt`).
- `qbird/core/` — Pure-Python domain logic (eBird client, geometry, CBC circle/area/summary/map-export); host-agnostic.
- `qbird/core/birding_schema/` and `tests/fixtures/birding_schema/` — Vendored from `lizmstanley/birding-schema`. Do not edit by hand; update with `scripts/sync-birding-schema.sh`.
- `tests/` — Pytest suite; `tests/conftest.py` boots a session-scoped offscreen `QgsApplication`.

## Rules and invariants

### Runtime and packaging

- Target Python 3.10+ with zero third-party runtime dependencies (`dependencies = []` in `pyproject.toml`); QGIS runs plugins on its own bundled Python.
- Minimum supported QGIS version is `3.44` (`qbird/metadata.txt`).
- Keep exactly one `version=` line in `qbird/metadata.txt`; `scripts/build-plugin-zip.sh` fails if the count is not 1.

### `qbird/core/`

- Never import `qgis`, `PyQt5`, or `PyQt6` in `qbird/core/` (enforced by Ruff `TID251` and `tests/test_birding_schema_vendor.py`).

### `qbird/`

- Keep `classFactory` and `initGui` names intact; QGIS looks them up by exact name.

### Vendored schema

- Never edit files under `qbird/core/birding_schema/` or `tests/fixtures/birding_schema/` directly. `tests/test_birding_schema_vendor.py` verifies every file's SHA-256 against `qbird/core/birding_schema/MANIFEST.json` and checks the pinned tag (`v0.1.0` in both `MANIFEST.json` and the test).

## CI and release

- CI (`.github/workflows/ci.yml`) runs on PRs and pushes to `main`: `lint` (`ruff format --check`, `ruff check`, `mypy`, `shellcheck scripts/*.sh`) and `test` (`pytest` inside the `qgis/qgis` 3.44 container).
- Release (`.github/workflows/release.yml`) triggers on `v*` tags, builds `dist/qbird-<version>.zip` via `scripts/build-plugin-zip.sh`, and creates a GitHub release.
