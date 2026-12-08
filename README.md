# QBird

A QGIS plugin for birders and Christmas Bird Count (CBC) compilers.

- **eBird data in QGIS:** load eBird hotspots and recent and notable sightings as map layers, using your own eBird API key.
- **CBC tools:** draw a count circle (always 15 miles across), check that the count's areas cover it with no gaps or overlaps, see hotspots and recent sightings by area, and print one map per area for field teams.

QBird is not affiliated with or endorsed by the Cornell Lab of Ornithology. eBird data comes from [eBird.org](https://ebird.org) under the [eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), which allow non-commercial use only.

Status: early. The plugin loads and adds a QBird toolbar button and menu entry. The features above come next.

## Requirements

- QGIS 3.44 or later
- [uv](https://docs.astral.sh/uv/) for development

## Development

The QGIS Python bindings come with QGIS, not from PyPI. Create the venv from the Python QGIS uses, with system packages visible:

```sh
uv venv --system-site-packages --python /usr/bin/python3
uv sync
```

Checks:

```sh
uv run ruff format --check
uv run ruff check
uv run mypy
uv run shellcheck scripts/*.sh
uv run pytest
```

Tests start QGIS headless, so they need no display.

## Load the working copy in QGIS

```sh
scripts/link-plugin.sh [profile]
```

This symlinks `qbird/` into the profile's plugins folder (`default` profile when none is given). Restart QGIS and enable QBird under Plugins > Manage and Install Plugins. The script uses the Linux profile path; set `QGIS_PLUGINS_DIR` to the plugins folder on other systems.

## License

- **Code** (the `qbird/` plugin, scripts, tests, and project config): [GPL-2.0-or-later](LICENSE). QGIS and its plugin repository require a GPL-compatible license.
- **Documentation** (this README and anything under `docs/`): [CC BY-NC 4.0](LICENSE-CC-BY-NC.txt). Credit Liz Stanley; no commercial use. Documentation stays out of the plugin package.
