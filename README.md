# QBird

A QGIS plugin for birders and Christmas Bird Count (CBC) compilers.

- **eBird data in QGIS:** load eBird hotspots and recent and notable sightings as map layers, using your own eBird API key.
- **CBC tools:** draw a count circle (always 15 miles across), check that the count's areas cover it with no gaps or overlaps, see hotspots and recent sightings by area, and print one map per area for field teams.

QBird is not affiliated with or endorsed by the Cornell Lab of Ornithology. See [eBird data](#ebird-data) below for the terms that apply before you load any data.

## Install

Once published on the [QGIS Plugins Repository](https://plugins.qgis.org/), install QBird inside QGIS under **Plugins > Manage and Install Plugins** (enable **Show also Experimental Plugins** while QBird is marked experimental).

You can also download `qbird-<version>.zip` from a [GitHub Release](https://github.com/lizmstanley/qbird/releases) and install it via **Plugins > Manage and Install Plugins > Install from ZIP**.

## eBird data

eBird data comes from [eBird.org](https://ebird.org) and is governed by the [eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), the [eBird Data Access Terms of Use](https://www.birds.cornell.edu/home/ebird-data-access-terms-of-use/), and the [Cornell Lab Terms of Use](https://www.birds.cornell.edu/home/terms-of-use/). When eBird loading is implemented, QBird will handle eBird data as follows:

- **Non-commercial use only.** You may use eBird data loaded in QBird only for non-commercial purposes (such as personal birding, research, education, or non-profit conservation). Under eBird's terms, commercial purposes include any use by, on behalf of, or to assist a for-profit entity, or use by a non-profit to generate revenue, unless you have prior written permission from `ebird@cornell.edu` ([eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), §2; [eBird Data Access Terms of Use](https://www.birds.cornell.edu/home/ebird-data-access-terms-of-use/)).
- **Your own API key.** QBird ships no eBird API key and calls no shared proxy or service. Each user requests their own key from eBird, stores it in QGIS's encrypted credential store, and must not share it with anyone else ([eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), §1–§2).
- **Attribution and no logos.** Wherever QBird displays eBird data — map layers, per-area tables, and printed maps — it attributes `eBird.org` with a link to [eBird.org](https://ebird.org) where clickable ([eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), §3; [eBird Data Access Terms of Use](https://www.birds.cornell.edu/home/ebird-data-access-terms-of-use/)). QBird uses no Cornell Lab of Ornithology or eBird logos and is not affiliated with or endorsed by the Cornell Lab of Ornithology ([eBird Data Access Terms of Use](https://www.birds.cornell.edu/home/ebird-data-access-terms-of-use/)).
- **What QBird stores and for how long.** QBird fetches eBird data on demand into in-memory QGIS layers for the current session only; reloading replaces the layer instead of stacking copies, and QBird keeps no persistent local cache or database of eBird records. Do not redistribute raw eBird data; if you share derived outputs such as printed maps or summary tables, keep eBird attribution and the same non-commercial terms ([eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), §2; [eBird Data Access Terms of Use](https://www.birds.cornell.edu/home/ebird-data-access-terms-of-use/)).
- **No mirroring, notices kept, data as-is.** QBird never frames or mirrors `ebird.org` or its API sites; it links to [eBird.org](https://ebird.org) and individual hotspot pages instead, and preserves any notices in API content ([eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), §5; [Cornell Lab Terms of Use](https://www.birds.cornell.edu/home/terms-of-use/), §II.4). All eBird data is provided "as-is" without warranties from the Cornell Lab of Ornithology ([eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/), §4; [eBird Data Access Terms of Use](https://www.birds.cornell.edu/home/ebird-data-access-terms-of-use/)).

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

## Release

Push a version tag (`vX.Y.Z`) to trigger the release workflow (`.github/workflows/release.yml`), which builds `qbird-X.Y.Z.zip` via `scripts/build-plugin-zip.sh` and attaches it to a GitHub Release. The maintainer then uploads that zip to `https://plugins.qgis.org/plugins/add/` using her OSGeo ID.

## License

- **Code** (the `qbird/` plugin, scripts, tests, and project config): [GPL-2.0-or-later](LICENSE). QGIS and its plugin repository require a GPL-compatible license.
- **Documentation** (this README and anything under `docs/`): [CC BY-NC 4.0](LICENSE-CC-BY-NC.txt). Credit Liz Stanley; no commercial use. Documentation stays out of the plugin package.
