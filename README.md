# DicoGIS

[![Build 📦 and release 🚀](https://github.com/Guts/DicoGIS/actions/workflows/builder_releaser.yml/badge.svg)](https://github.com/Guts/DicoGIS/actions/workflows/builder_releaser.yml)
[![Tester 🎳](https://github.com/Guts/DicoGIS/actions/workflows/tester.yml/badge.svg)](https://github.com/Guts/DicoGIS/actions/workflows/tester.yml)
[![📚 Documentation Builder](https://github.com/Guts/DicoGIS/actions/workflows/docs_builder.yml/badge.svg)](https://github.com/Guts/DicoGIS/actions/workflows/docs_builder.yml)
[![Build 🐳 and publish container image](https://github.com/Guts/DicoGIS/actions/workflows/docker_builder.yml/badge.svg)](https://github.com/Guts/DicoGIS/actions/workflows/docker_builder.yml)
[![codecov](https://codecov.io/gh/Guts/DicoGIS/branch/master/graph/badge.svg?token=phiBV8BfPA)](https://codecov.io/gh/Guts/DicoGIS)

[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit&logoColor=white)](https://github.com/pre-commit/pre-commit)
[![pre-commit.ci status](https://results.pre-commit.ci/badge/github/Guts/DicoGIS/master.svg)](https://results.pre-commit.ci/latest/github/Guts/DicoGIS/master)

![GitHub all releases](https://img.shields.io/github/downloads/guts/dicogis/total)

Automatize the creation of a dictionnary of geographic data in a folders structure or PostGIS databases. The output dictionary is an Excel file (.xlsx), JSON or ISO 19139 XML files, which can be published to a [uData](https://github.com/opendatateam/udata) or a [GeoNetwork](https://guts.github.io/DicoGIS/usage/publish_geonetwork.html) catalog.

For further information, see [the documentation](https://guts.github.io/DicoGIS/).

## Installation

DicoGIS relies on GDAL, declared as an optional dependency so that `pipx install dicogis` (or `pip install dicogis`) always succeeds, even without GDAL. Getting GDAL into a pipx-managed virtual environment needs a couple of extra steps depending on your OS. See the [pipx installation guide](https://guts.github.io/DicoGIS/usage/installation.html).

PyQt6, needed only for the `dicogis-gui` desktop app, is likewise an optional dependency (the `gui` extra): `pip install dicogis[gui]` / `pipx inject dicogis PyQt6`. `dicogis-cli` never needs it.

If you'd rather avoid Python/GDAL packaging altogether, standalone CLI/GUI executables (Windows and Ubuntu) that embed GDAL are published on the [latest release](https://github.com/Guts/DicoGIS/releases/latest), and a `dicogis-cli` container image (GDAL included) is published to the [GitHub Container Registry](https://github.com/Guts/DicoGIS/pkgs/container/dicogis):

```sh
docker run --rm -v "$(pwd)":/data ghcr.io/guts/dicogis:latest \
    inventory --input-folder /data --output-path /data/dicogis_inventory.xlsx
```
