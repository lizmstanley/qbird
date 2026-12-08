# CBC Circles for QGIS

A QGIS plugin for Christmas Bird Count compilers. A CBC circle is always 15 miles across. The plugin will draw count circles and split them into count sectors for field teams.

Status: early. The plugin loads and adds a CBC Circles toolbar button and menu entry. Circle and sector tools come next.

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

This symlinks `cbc_circles/` into the profile's plugins folder (`default` profile when none is given). Restart QGIS and enable CBC Circles under Plugins > Manage and Install Plugins. The script uses the Linux profile path; set `QGIS_PLUGINS_DIR` to the plugins folder on other systems.

## License

- **Code** (the `cbc_circles/` plugin, scripts, tests, and project config): [GPL-2.0-or-later](LICENSE). QGIS and its plugin repository require a GPL-compatible license.
- **Documentation** (this README and anything under `docs/`): [CC BY-NC 4.0](LICENSE-CC-BY-NC.txt). Credit Liz Stanley; no commercial use. Documentation stays out of the plugin package.
