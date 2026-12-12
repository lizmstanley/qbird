# qbird

QGIS plugin (Python 3.10+) for loading eBird hotspots and sightings and running Christmas Bird Count (CBC) circle and area tools. See `README.md` for user installation, QGIS setup, and eBird Terms of Use.

## Commands

| Command | Purpose / notes |
| --- | --- |
| `uv sync --locked` | Install pinned dev tools from `uv.lock` |
| `uv run ruff format --check` | Check Python formatting (`qbird/core/birding_schema/` excluded) |
| `uv run ruff check` | Lint Python files (enforces `qbird/core/` import rules via `TID251`) |
| `uv run mypy` | Strict typecheck on `qbird/` and `tests/` (target Python 3.10) |
| `uv run shellcheck scripts/*.sh` | Lint shell scripts |
| `uv run pytest` | Run tests (CI runs inside `qgis/qgis` container with `--system-site-packages` for QGIS bindings) |
| `scripts/link-plugin.sh` | Link `qbird/` into the local QGIS plugins directory |
| `scripts/sync-birding-schema.sh` | Refresh vendored `birding-schema` Python types and test fixtures |

## Layout

- `qbird/`: QGIS plugin entrypoint (`plugin.py`), dialogs (`*_dialog.py`), credential helper (`auth.py`), and map layer loaders (`circle_layer.py`, `hotspots.py`, `sightings.py`, `area_coverage.py`, `area_summary.py`).
- `qbird/core/`: GIS-host-agnostic geometry, area, circle, and eBird client logic.
- `qbird/core/birding_schema/`: Vendored frozen dataclasses and `MANIFEST.json` from `birding-schema`. Do not hand-edit; update with `scripts/sync-birding-schema.sh`.
- `tests/`: Pytest suite (`test_*.py`) and vendored fixtures under `tests/fixtures/birding_schema/`.
- `scripts/`: Local QGIS plugin linking and schema sync scripts.

## Rules and invariants

- Keep `qbird/core/` free of `qgis`, `PyQt5`, and `PyQt6` imports so core logic can serve other GIS hosts (enforced by Ruff `TID251`).
- Keep runtime dependencies empty (`pyproject.toml` `dependencies = []`) and stay compatible with Python 3.10, since QGIS runs plugins on its bundled Python.
- Keep QGIS plugin entrypoint names (`classFactory`, `initGui`) exact; QGIS looks them up by name.
- Follow eBird API and Data Access Terms of Use: non-commercial use only, bring-your-own API key stored in QGIS's encrypted credential store (never ship a key or proxy), load eBird data into in-memory layers for the current session only with no persistent local cache, attribute `eBird.org` with a link wherever clickable, and use no Cornell Lab or eBird logos.

## CI

`.github/workflows/ci.yml` runs `ruff format --check`, `ruff check`, `mypy`, and `shellcheck scripts/*.sh` in `lint`, and `pytest` inside the `qgis/qgis` container in `test` on PRs and pushes to `main`.
