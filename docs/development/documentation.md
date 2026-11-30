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
sphinx-autobuild -b html docs/ docs/_autobuild/ --delay 3 --open-browser --ignore docs/misc/dependencies.md
```

Your default web browser should be automatically opened on <http://localhost:8000> displaying the HTML render which will be updated when a file is saved.

## Generated pages

Some pages are generated from the code when the build starts (`builder-inited` events in `docs/conf.py`), never versioned:

| Page | Generated from |
| :--- | :------------- |
| `docs/_apidoc/` | the docstrings, by `sphinx-apidoc` |
| `docs/usage/_cli_reference.md` | the Typer commands, by `typer dicogis.cli.main utils docs` |
| `docs/usage/_xlsx_columns.md`, `docs/usage/_iso19139_fields.md` | the serializers, by `docs/reference_tables.py`, which holds the descriptions of the columns and fields |
| `docs/misc/dependencies.md`, `docs/misc/licenses.md` | the installed packages, by pipdeptree and pip-licenses, in the CI only |

A column of the workbook or a field of the ISO 19139 records added without its description in `docs/reference_tables.py` makes the build fail.

## Writing

- English only
- one line per paragraph or list item: no hard wrap
- for diagrams, [Mermaid](https://mermaid.js.org/) (`{mermaid}` directive)
- options, variables, files, values: in code spans
- the CLI options are documented once, in their help: the reference is generated from it

## Deploy documentation website

The workflow `docs_builder.yml` builds the documentation on every pull request changing it (or the code, `pyproject.toml`, the locale files), and publishes it on GitHub Pages for every commit pushed on `master` and every tag.
