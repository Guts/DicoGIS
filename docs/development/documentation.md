# Documentation

Project uses Sphinx to generate documentation from docstrings (documentation in-code) and custom pages written in Markdown (through the [MyST parser](https://myst-parser.readthedocs.io/en/latest/)).

## Build documentation website

To build it:

```sh
# install aditionnal dependencies (gui: PyQt6, needed to document dicogis.ui)
python -m pip install -e .[doc,gui]
# build it, failing on warnings like the CI
sphinx-build -b html -d docs/_build/cache -j auto -q -W --keep-going docs docs/_build/html
```

Open `docs/_build/html/index.html` in a web browser.

Check the links:

```sh
sphinx-build -b linkcheck -d docs/_build/cache -q docs docs/_build/linkcheck
```

## Write documentation using live render

```sh
sphinx-autobuild -b html docs/ docs/_autobuild/ --delay 3 --open-browser --ignore docs/misc/dependencies.md --ignore docs/_samples
```

Your default web browser should be automatically opened on <http://localhost:8000> displaying the HTML render which will be updated when a file is saved.

## Generated pages

Some pages are generated from the code when the build starts (`builder-inited` events in `docs/conf.py`), never versioned:

| Page | Generated from |
| :--- | :------------- |
| `docs/_apidoc/` | the docstrings, by `sphinx-apidoc` |
| `docs/usage/_cli_reference.md` | the Typer commands, by `typer dicogis.cli.main utils docs` |
| `docs/_samples/` | sample datasets made up by `docs/samples.py`, and the outputs of DicoGIS on them: files to download, examples of the metadata read |
| `docs/usage/_xlsx_columns.md`, `docs/usage/_iso19139_fields.md` | the serializers, by `docs/reference_tables.py`, which holds the descriptions of the columns and fields; the examples come from the workbook of the samples |
| `docs/usage/_samples_command.md` | the command run on the samples |
| `docs/development/_database_model.md` | the migrations of the local database, by `docs/database_model.py` |
| `docs/misc/dependencies.md`, `docs/misc/licenses.md` | the installed packages, by pipdeptree and pip-licenses, in the CI only |

A column of the workbook or a field of the ISO 19139 records added without its description in `docs/reference_tables.py` makes the build fail.

The samples are made again when `docs/samples.py` or DicoGIS changes. Their PostGIS tables are written in the database of the PostgreSQL connection service named by `DICOGIS_DOCS_PG_SERVICE`, in the schema `dicogis_samples`, dropped and created again: the other schemas of the database are left out of the inventory. Without it, the PostGIS examples are left out. With the database of the tests (see [tests](./tests.md)):

```sh
PGSERVICEFILE=./tests/fixtures/database/pg_service.conf DICOGIS_DOCS_PG_SERVICE=dicogis_test \
    sphinx-build -b html -d docs/_build/cache -j auto -q -W --keep-going docs docs/_build/html
```

## Screenshots

The screenshots of the GUI (`docs/static/img/dicogis_gui_*.png`) are taken by `docs/screenshots.py`, offscreen, on the [QGIS training data](https://github.com/qgis/QGIS-Training-Data) of the test fixtures (see [tests](./tests.md)). Each one is taken in the light and the dark theme (`*_light.png`, `*_dark.png`), and the documentation shows the one matching its own theme (`only-light` and `only-dark` classes of Furo). The offscreen platform ignores the appearance asked to Qt, so the dark theme is the dark palette of Fusion, set on the application. It runs in the GDAL container image, from the last commit, so that the paths and the user name shown are neutral:

```sh
docker run --rm \
    -v "$(pwd)":/src:ro \
    -v "$(pwd)/tests/fixtures/qgisdata":/data/qgis_training_data:ro \
    -v "$(pwd)/docs/static/img":/out \
    -e DICOGIS_SCREENSHOTS_OUTPUT=/out \
    -e PGSERVICEFILE=/work/tests/fixtures/database/pg_service.conf \
    ghcr.io/osgeo/gdal:ubuntu-small-3.11.0 bash -c '
        apt-get update && apt-get install -y --no-install-recommends git python3-venv \
            libfontconfig1 libfreetype6 libgl1 libegl1 libxkbcommon0 libdbus-1-3 libglib2.0-0t64 fonts-dejavu-core
        git config --global --add safe.directory "*"
        git clone -q /src /work && cd /work
        python3 -m venv --system-site-packages /opt/venv && /opt/venv/bin/pip install .[gui]
        /opt/venv/bin/python docs/screenshots.py
        chown --reference=/out /out/dicogis_gui_*.png'
```

## Writing

- English only
- one line per paragraph or list item: no hard wrap
- for diagrams, [Mermaid](https://mermaid.js.org/) (`{mermaid}` directive)
- options, variables, files, values: in code spans
- the CLI options are documented once, in their help: the reference is generated from it

## Deploy documentation website

The workflow `docs_builder.yml` builds the documentation on every pull request changing it (or the code, `pyproject.toml`, the locale files), and publishes it on GitHub Pages for every commit pushed on `master` and every tag.
