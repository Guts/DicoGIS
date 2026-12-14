# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

DicoGIS scans a folder tree (and/or PostGIS databases via `pg_service.conf`) for
geospatial datasets, extracts their metadata (CRS, geometry type, fields, extent,
size, etc.) using GDAL/OGR, and exports the result as an Excel workbook (`.xlsx`),
JSON (optionally in "udata" flavor for publishing to a uData catalog) or ISO 19139
XML (for publishing to a GeoNetwork 4.4 catalog). It ships
both a PyQt6 desktop GUI (`dicogis-gui`) and a Typer-based CLI (`dicogis-cli`),
distributed as PyInstaller executables for Windows/Linux.

## Common commands

### Environment setup

GDAL system libraries must be installed before the Python `gdal` package (version
must match `gdal-config --version`). See `docs/development/environment.md` for
OS-specific system requirements.

```sh
python -m pip install -U pip setuptools wheel
python -m pip install -U gdal=="$(gdal-config --version).*"
python -m pip install -U -e .[gdal,dev,gui,test]
pre-commit install
```

On Windows only, prebuilt wheels from
[Geospatial Wheels Index](https://geospatial-wheels-index.readthedocs.io/en/latest/)
(a third-party index, not an official PyPI channel) can replace the `gdal==...`
line: `python -m pip install --index-url https://gisidx.github.io/gwi gdal`. It
serves no Linux/macOS wheels.

### Running the app

```sh
dicogis-cli --help
dicogis-cli inventory --input-folder ./tests/fixtures --language EN
dicogis-gui
```

### Tests

Tests need fixture data and a PostGIS instance (see `docs/development/tests.md`):

```sh
git clone --depth=1 https://github.com/qgis/QGIS-Training-Data.git ./tests/fixtures/qgisdata
python -m pip install -U gisdata -t ./tests/fixtures
docker compose -f "tests/container/docker-compose.dev.yml" up -d --build
```

Run the full suite (config lives in `[tool.pytest.ini_options]` in `pyproject.toml`;
coverage is enabled by default via `addopts`):

```sh
pytest
```

Run a single test file or test:

```sh
pytest tests/test_utils_formatters.py
pytest tests/test_georeader_postgis.py::test_name -v
```

`tests/dev/` and `tests/_wip/` are excluded from collection (dev scratch scripts,
not part of the suite). PostGIS-related tests expect
`PGSERVICEFILE=./tests/fixtures/database/pg_service.conf`.

### Lint / format

Formatting/linting is enforced through pre-commit (ruff check, ruff-format and
pyupgrade). `ruff check` runs with `--fix`, not `--fix-only`: whatever it can't
fix fails the hook, so the rules of `[tool.ruff]` in `pyproject.toml` must hold
on every commit — fix the code, or add a `# noqa: <rule>` with the reason when
the rule is deliberately bypassed (tests have their own `per-file-ignores`).
Run everything pre-commit would run:

```sh
pre-commit run --all-files
```

Line length: 88 (ruff-format), docstrings are Google-style.

## Architecture

### Two entry points, one pipeline

`dicogis-cli` (`dicogis/cli/main.py`, a Typer app with `inventory` and `publish`
subcommands) and `dicogis-gui` (`dicogis/ui/main.py`, PyQt6) are thin wrappers
around the same core pipeline in `dicogis/georeaders`, `dicogis/listing`,
`dicogis/export` and `dicogis/publishing` (uData publication). When changing
core processing logic, check both entry points for how they call into it — the
GUI additionally wires up progress bars/counters and runs long-running work in
`QThread` workers (`dicogis/ui/workers.py`) that the CLI passes as `None`.

`dicogis/cli` holds the Typer commands only: nothing outside it may import it,
nor `typer`, `rich` or `click` (`tests/test_cli_isolation.py`), since the GUI
must also run inside QGIS, where Typer and Rich aren't available. Logic needed by
both entry points goes in a core package (e.g.
`dicogis/export/output_path.py::determine_output_path()`,
`dicogis/publishing/udata.py::publish_metadata_folder()`); in the GUI, use the
standard library or Qt instead (`dicogis/utils/app_dir.py::get_config_dir()`/
`get_log_dir()` for the settings/logs folders, `QDesktopServices.openUrl()` to open a file).

GDAL is an optional extra (`pip install dicogis[gdal]`), so `dicogis-cli`/
`dicogis-gui` must stay importable without it (e.g. installed via `pipx` on a
system without GDAL): `dicogis/cli/cmd_inventory.py` and `dicogis/ui/main.py`
guard the GDAL-dependent imports (`ProcessingFiles`, `ReadPostGIS`, `DicoGIS`)
behind `GDAL_IS_AVAILABLE` (`dicogis/utils/environment.py`) and defer them into
the function/entry point body rather than importing eagerly at module scope —
keep new GDAL-dependent imports deferred the same way. See
`docs/usage/installation.md` for the pipx/GDAL install story.

PyQt6 is likewise an optional dependency (the `gui` extra) — `dicogis-cli`
does not import anything from `dicogis/ui`, so it works fully without it.
`dicogis-gui` (`dicogis/ui/main.py::dicogis_gui()`) imports `QtWidgets`
lazily and exits with a clear message if it's missing; `dicogis/ui/__init__.py`
is kept empty so importing `dicogis.ui`/`dicogis.ui.main` doesn't pull in PyQt6
before that guard runs (see `tests/test_ui_optional_pyqt6.py`).

### Hosted by QGIS: leave the process as QGIS set it

The QGIS plugin lives in its own repository (`Guts/dicogis-qgis-plugin`): it embeds the
`dicogis` wheel and opens `DicoGIS(parent)` in the process of QGIS. Anything global to
the process is QGIS's there: GDAL's exceptions mode and error handlers are set for the
time of a read only (`gdal_scoped` on the readers' methods calling GDAL; only the CLI and
standalone GUI call `use_gdal_exceptions()`), the window changes no locale inside QGIS
and removes its translators when it closes, and the end of a run goes through the
`run_finished` signal (no system notification inside QGIS). Dependencies QGIS doesn't
ship and the plugin doesn't embed (notify-py) are imported where used.
`tests/qgis/` checks it in a running `QgsApplication` (workflow `tester_qgis.yml`).

### Qt binding: always through `dicogis.ui.qt_compat`

The GUI is meant to be reusable as a QGIS (>= 4.4, Qt >= 6.8) plugin, where Qt
must be reached through `qgis.PyQt`. GUI modules therefore never import `PyQt6`
(or any other binding) directly, but the matching submodule of
`dicogis/ui/qt_compat/`, which mirrors the `qgis.PyQt` layout:
`from dicogis.ui.qt_compat.QtWidgets import QWidget`,
`from dicogis.ui.qt_compat import uic`. The binding is picked once, at first
import, from `DICOGIS_QT_API` (`auto`: `qgis.PyQt` if a `QgsApplication` is
running — QGIS merely imported isn't enough, pgserviceparser >= 3 imports it on
its own when installed —, PyQt6 otherwise; `qgis`/`pyqt6` force it). Add a submodule there when a new Qt
module is needed. `tests/test_ui_qt_compat.py` fails on any direct binding
import under `dicogis/ui`. Don't use Qt APIs newer than 6.8.

### GUI widgets: `.ui` files + naming convention

GUI widgets are defined as Qt Designer `.ui` files, loaded dynamically at
runtime with `uic.loadUi()` (from `dicogis.ui.qt_compat`) — not built up imperatively in Python. Each
widget/dialog module has a matching `.ui` file of the same stem
(`dicogis/ui/wdg_tab_files.py` + `dicogis/ui/wdg_tab_files.ui`), loaded via
`Utilities().resolve_internal_path()` (so it resolves both from source and
from a frozen PyInstaller build) rather than `Path(__file__).parent`. Widgets
named in the `.ui` file (`objectName`) become attributes on `self` after
`loadUi()` — dynamic content (translated strings, values only known at
runtime, table rows) is still applied in Python after the load call. The
project's own widgets (tab pages, `SettingsWidget`, `ScrollableTable`) are placed
in the `.ui` files by promotion too (`<customwidgets>`, header = Python module
path such as `dicogis.ui.wdg_scrollable_table`), never instantiated and added
to a layout in Python: `tests/test_ui_widgets_in_ui_files.py` fails on any Qt
widget/layout or `dicogis.ui.wdg_*` class instantiated under `dicogis/ui`
(dialogs opened at runtime and `__main__` blocks aside).

Icons are Lucide SVG files (`dicogis/ui/icons/`, ISC license in `LICENSE.txt`, from
`lucide-static`), declared in the `.ui` file by the dynamic property `dicogis_icon`
(`stdset="0"`, the SVG name without extension) of a widget, tab page or action, and
applied by `apply_icons(self)` right after `loadUi()`
(`dicogis/ui/themed_icons.py`). They're drawn in the text color of the palette,
read at paint time, so they follow a light or dark theme; an icon that changes with
a state (primary button, Show/Hide) is set with `themed_icon()`. An icon never
replaces a text. To add one, copy the SVG of the same `lucide-static` version
(`tests/ui/test_themed_icons.py` checks the names).

File naming follows a prefix convention:

- `dlg_` — `QDialog` subclasses (`dicogis/ui/dialogs/dlg_settings.py`,
  `dlg_about.py`, `dlg_pg_services.py`)
- `wdg_` — `QWidget` subclasses, including notebook tab pages
  (`wdg_tab_files.py`, `wdg_settings.py`, `wdg_scrollable_table.py`, …)
- `mw_` — the `QMainWindow` (`dicogis/ui/mw_dicogis.py`)

Plain, unprefixed modules (`workers.py`, `main.py`) hold non-widget code
(QThread workers, the app entry point) and have no `.ui` counterpart.

Widget names (`objectName` in `.ui` files, and Python attributes holding
widgets) are snake_case and start with their class prefix: `cbx_` checkbox,
`cbb_` combo box, `lne_` line edit, `lbl_` label, `btn_` push/tool button,
`grp_` group box, `sbx_` spin box, `wdg_` plain or custom widget (tab pages are
`wdg_tab_*`, like their module), `act_` action… The full table is in `CONTRIBUTING.md` and
`tests/test_ui_widget_naming.py` enforces it on `.ui` files. Dict keys such as
`get_filters_state()`'s `opt_*` are `options.ini` keys, not widget names: don't
rename them, saved settings depend on them.

A field label `lbl_<x>` is the `buddy` of its field (`lne_<x>`, `cbb_<x>`…), and
no widget gets a hard-coded color or style sheet: a warning or an error goes
through `DicoGIS.set_status_message(message, StatusLevel.…)`, which adds an icon
and a prefix (`tests/test_ui_accessibility.py` checks both). The only color is the red
of the errors, set in the palette by `dicogis/ui/error_color.py::set_error_color()`
(the status, `lbl_form_error`) and picked from the light or dark palette.

### Processing pipeline

1. **Listing** (`dicogis/listing/geodata_listing.py`) — `find_geodata_files()`
   walks a folder tree and buckets file paths by format (shapefiles, MapInfo TAB,
   KML, GML, GeoJSON, GXT, rasters/GeoTIFF, CAD/DXF, file geodatabases: Esri
   FileGDB / SpatiaLite / GeoPackage). `check_usable_pg_services()` cross-checks
   requested PostgreSQL service names against `pg_service.conf` via
   `pgserviceparser`.
2. **Reading** (`dicogis/georeaders/`) — `GeoReaderBase` (`base_georeader.py`)
   holds shared GDAL/OGR setup (error handling via `GdalErrorHandler`, CRS/SRS
   introspection, extent, field listing, dependency-file discovery, dataset size).
   Format-specific readers (`read_vector_flat_dataset.py`,
   `read_vector_flat_geodatabase.py`, `read_raster.py`, `read_dxf.py`,
   `read_postgis.py`) subclass it and populate a `MetaDataset`
   (`dicogis/models/metadataset.py`) dataclass — the canonical in-memory
   representation of one dataset's metadata.
3. **Orchestration** (`dicogis/georeaders/process_files.py`) —
   `ProcessingFiles` maps each supported format to its reader class via
   `MATRIX_FORMAT_GEOREADER`, iterates the file lists produced by the listing
   step, wraps each in a `DatasetToProcess`, invokes the matching reader, and
   feeds the resulting `MetaDataset` into a serializer. `opt_analyze_*` flags
   (derived from the `--formats`/GUI checkboxes) gate which formats actually get
   processed; `opt_quick_fail` controls whether errors abort the run or get
   recorded per-dataset and skipped.
4. **Serialization** (`dicogis/export/`) — `MetadatasetSerializerBase`
   (`base_serializer.py`) defines `pre_serializing()` / `serialize_metadaset()` /
   `post_serializing()` and a factory,
   `get_serializer_from_parameters()`, that picks `MetadatasetSerializerXlsx`
   (`to_xlsx.py`), `MetadatasetSerializerJson` (`to_json.py`, with a `flavor`
   of `"dicogis"` or `"udata"`) or `MetadatasetSerializerIso19139`
   (`to_iso19139.py`) based on `OutputFormats`. The Excel sheets declare their columns
   (`to_xlsx.py::SHEETS`, `XlsxColumn`: header key, kind setting the number format,
   maximal width) and a dataset makes a row of values keyed like them: never write
   a cell by its column letter. `docs/reference_tables.py` documents them from there.
   The first sheet, the summary (`xlsx_summary.py`), is counted while the rows are
   written and written as values, not formulas (openpyxl doesn't compute them),
   again at each save, like the sheets of the fields after the datasets' ones
   (`xlsx_attributes.py`: a row per field, and the attribute dictionary, a row per
   field name); its context (`dicogis/models/inventory_context.py::InventoryContext`:
   folder, services, formats, start time) is given by both entry points through
   `get_serializer_from_parameters(inventory_context=...)`. Add a new output format here plus
   in `dicogis/constants.py::OutputFormats` and, if it writes one file per dataset,
   in `dicogis/export/output_path.py::FOLDER_OUTPUT_FORMATS`.

Adding a new file format means: add it to `dicogis/constants.py`
(`FormatsVector`/`FormatsRaster`/`SUPPORTED_FORMATS`), extend
`find_geodata_files()` to detect it, register it (and its `opt_analyze_*` flag)
in `ProcessingFiles.MATRIX_FORMAT_GEOREADER`, and reuse or extend an existing
`GeoReaderBase` subclass.

### Catalog records and publication

`dicogis/export/catalog_record.py::CatalogRecord` is the pivot between a `MetaDataset` and the catalog formats, and the single list of the fields managed by DicoGIS. It never holds an absolute path unless asked to: don't build it from `MetaDataset.as_markdown_description`, which lists them. `dicogis/export/to_iso19139.py` serializes it and declares `ISO19139_FIELDS` / `ISO19139_SEQUENCES`, which `complete_record()` relies on to fill the empty fields of a catalog record at the place the XSD expects them. A record is identified by `MetaDataset.uuid`, derived from `stable_location`: changing either changes the identifier of what's already published.

`dicogis/publishing/` holds one module per catalog (`udata.py`, `geonetwork.py`), each with a `publish_metadata_folder()` returning a `PublishReport` (`report.py`) and depending on neither Typer nor Qt. They reach the network through `dicogis/utils/http/`, never `requests` directly: `HttpClient` is a Protocol implemented by `RequestsHttpClient` (CLI, standalone GUI) and `QgisHttpClient` (`QgsBlockingNetworkRequest`), `get_http_client()` picking one at runtime from `DICOGIS_HTTP_BACKEND`, on the model of `DICOGIS_QT_API`. Clients are stateless, cookies included: each backend's cookie jar otherwise overrides the `Cookie` header given by the caller, which is why `GeonetworkSession` handles the CSRF token explicitly.

The GUI binds a publication to its form in `_prepare_publication()`, in the GUI thread, then runs it in a `QThread` (`PublishWorker`), or in a `QgsTask` inside QGIS (`dicogis/publishing/qgis_task.py`, out of `dicogis/ui` since it imports `qgis.core` and GUI modules can't import a binding, even lazily). Both report and cancel through `ProgressReporter`; canceling ends the run between two files and still returns a report.

`tests/integration/` runs against a real GeoNetwork, skipped unless `DICOGIS_TEST_GEONETWORK_URL` is set (see `.github/workflows/tester_geonetwork_publish.yml`), with the `requests` backend. The QGIS backend and the `QgsTask` are only tested with fakes: nothing runs them in a real QGIS.

### PostGIS path

Independent of the file pipeline: `ReadPostGIS` (`read_postgis.py`) connects using
a named `pg_service` (via GDAL's `PG:service=...` + `GDAL_POSTGIS_OPEN_OPTIONS`
from `constants.py`), iterates OGR layers, and serializes each with the same
serializer interface used by files. `dicogis/models/database_connection.py` holds
connection state/errors. Each table is judged on its own (`infos_dataset()` resets
the GDAL messages; an empty table keeps its structure, flagged `err_nobjet`), and
the reader is `close()`d after reading: GDAL reads in a transaction whose locks would
hold the tables. Its tests load `tests/fixtures/database/scenarios.sql`, one
relation per edge case, and check results, not only types.

### Local database

`dicogis/storage/` holds DicoGIS's own state from one run to the next (tracking of the inventoried datasets), in one SQLite file through the standard `sqlite3` (no new dependency, works inside QGIS): `DICOGIS_DATABASE_PATH`, by default `dicogis.sqlite` in `get_data_dir()`. `open_database()` upgrades its schema with the scripts of `storage/migrations.py::MIGRATIONS`, the version reached kept by `PRAGMA user_version`: a released script never changes, a schema change is a new script appended, and tables are prefixed by the feature owning them (`tracking_`). The reference metadata (recurring attributes) is a separate, independent store, not in this file.

### Reference of recurring attributes

`dicogis/reference/` reads a reference describing recurring attributes (INSEE code, SIREN…), an independent store that DicoGIS only reads: an `index.json` listing Frictionless Table Schema files per BCP 47 locale (`fr`, `fr-FR`…), from a folder or a URL (through `dicogis/utils/http/`, cached in `get_cache_dir()/reference`, stale cache used when the network fails). `ReferenceCatalog.lookup()` matches a field by `normalize_name()` (same contract as the reference's validator: don't change one without the other) on the name and the aliases, the first locale asked for winning. A name may describe several attributes of a locale, each with its own context (table name, other fields): `lookup()` gets the table and fields of the dataset and picks the most precise met context, a tie describing nothing. Whether an attribute whose context isn't met still applies is DicoGIS's choice, not the reference's: `ContextMode` (`strict`/`lenient`), resolved by `policy.py::ContextPolicy` (`DICOGIS_REFERENCE_CONTEXT_MODE`/`_RULES`). The index versions the data (`version`, CalVer) apart from the format (`format_version`, SemVer; up to 0.2.0 `version` was the format's): the loader refuses a reference whose format is more recent than `loader.py::SUPPORTED_FORMAT` (`ReferenceVersionError`), whatever its data version. Dataset models (`models.py`, format 0.4) point to published Table Schemas and tell how to recognize a dataset following one: `ReferenceCatalog.match_model()` checks their criteria, then downloads the schemas of the candidates only (through the reader of the reference, cached in `get_cache_dir()/reference/schemas`) and requires the share `min_share` of their fields, geometry fields apart; the same `ContextMode` applies (`model:<id>=mode` rules). `enrich.py::ReferenceEnricher` applies both to a dataset read: the schema of a recognized model describes its fields first, `lookup()` the others, in the `reference_*` attributes of `AttributeField` (a description read in the dataset is never replaced) and `MetaVectorDataset.dataset_model`; none of them is hashed, so the signature and the identifier of a dataset don't depend on the reference. Settings: `ReferenceSettings.from_environment()` (`DICOGIS_REFERENCE_*`). `open_enricher()` reads the reference and raises when it can't, `load_enricher()` logs and goes on without it (CLI); the GUI uses the former to tell why in its indicator (`btn_reference_state` of the main window). Neither Typer nor Qt there: `dicogis/cli/cmd_reference.py` holds the `reference show`/`lookup`/`match` commands.

### i18n

Two separate mechanisms cover two separate concerns, split by whether GUI (PyQt6)
is involved:

- **CLI + shared processing pipeline** (`dicogis/export`, `dicogis/georeaders`,
  and anything reachable from `dicogis-cli`): `dicogis/utils/texts.py::TextsManager`
  loads strings from `dicogis/locale/lang_{EN,ES,FR}.xml` keyed by
  `AvailableLocales` (`dicogis/constants.py`) into a `localized_strings` dict,
  passed down explicitly through the processing pipeline (e.g. to
  `ProcessingFiles`, `MetadatasetSerializerBase`). This has no PyQt6 dependency,
  matching the CLI's own requirement to run without the `gui` extra installed.
  New pipeline-output strings (Excel/JSON field labels, error messages) should go
  through this mechanism rather than being hardcoded.
- **GUI widget text** (`dicogis/ui/*`, including dialogs): plain Qt native
  i18n — `self.tr("English source text")` calls, extracted into
  `dicogis/ui/i18n/dicogis_{fr,es}.ts` with `pylupdate6`, translated in Qt
  Linguist (or by hand), compiled to `.qm` with `lrelease`, and loaded via a
  `QTranslator` installed on the `QApplication` (`DicoGIS._install_qt_translator()`
  in `mw_dicogis.py`, called from `retranslate_ui()` before any `self.tr()` call,
  including the one done at startup and on every language-dropdown change). New
  widget-visible text should use `self.tr(...)` — never `TextsManager` — and the
  `.ts` files regenerated with (`pylupdate6` reads the `.py` and `.ui` files of the package):

  ```sh
  for lang in fr es; do pylupdate6 dicogis --ts dicogis/ui/i18n/dicogis_$lang.ts; done
  # then fill in <translation> entries, and compile (.qm are not versioned):
  for lang in fr es; do lrelease dicogis/ui/i18n/dicogis_$lang.ts -qm dicogis/ui/i18n/dicogis_$lang.qm; done
  ```

  There is no English `.ts`: English is the source language, so untranslated
  `self.tr()` calls already return the English text with no `.qm` installed. The `.qm` files are not
  versioned: CI compiles them from the `.ts` before tests and packaging
  (see the `Compile translations` steps of the workflows), and they ship in the package/frozen
  executables (`pyproject.toml` package-data), not the `.ts` sources.

### Cross-cutting utilities (`dicogis/utils/`)

- `journalizer.py::LogManager` — sets up console + rotating file logging.
- `app_dir.py` — per-user folders following each OS's conventions (XDG on Linux,
  `%APPDATA%`/`%LOCALAPPDATA%` on Windows, `~/Library` on macOS), each overridable
  by an environment variable: `get_config_dir()` (`options.ini`), `get_data_dir()`
  (database, installation id; local, not roaming, on Windows), `get_cache_dir()`
  (anything that can be downloaded again), `get_log_dir()`. `get_app_dir()` is the
  single folder of DicoGIS <= 4.2 (`~/.dicogis`, `%APPDATA%\DicoGIS`): store nothing
  new there; `adopt_legacy_file()` moves a file from it on first use.
- `options.py` / `db_conf_reader.py` — read/write the `options.ini` config
  (template: `options_TPL.ini`) and `pg_service.conf` entries.
- `formatters.py`, `slugger.py`, `check_path.py`, `str2bound.py` — small pure helpers (size formatting, slugifying, path
  validation) used across readers/exporters; covered directly by unit tests
  named `test_utils_*.py`.
- `notifier.py` — cross-platform desktop notification (`notify-py`) at the end of
  a run.

### Packaging

`builder/` contains the PyInstaller specs/scripts for Windows and Ubuntu, for
both the CLI and GUI executables. The Windows scripts embed a version resource
(file properties: version, author, description…) built from `dicogis/__about__.py`
by `builder/win_version_info.py`. CI's
`builder_releaser.yml` workflow builds and publishes these. The version is
derived from the git tags by setuptools-scm (`[tool.setuptools_scm]` in
`pyproject.toml`), which writes it to `dicogis/_version.py` (gitignored) at
build/install time; `dicogis/__about__.py::__version__` reads it, falling back
to the installed metadata, then `0.0.0.dev0`. Never hardcode a version: a release
is a tag, not a commit. Versions are PEP 440 (`4.2.0b1`, `4.1.1.dev3+g23e24de`),
so don't assume `__version_info__` holds three integers (parse with
`packaging.version.Version`, like `win_version_info.py`). Any CI job that builds
or installs the package and needs the right version checks out with
`fetch-depth: 0`; the Docker build context has no `.git` (`.dockerignore`), so
`docker_builder.yml` computes the version and passes it as the `DICOGIS_VERSION`
build argument. `docs/conf.py` sets `version` to the current (development)
version and `release` to the latest git tag (last published version), both
available as MyST substitutions.

The same workflow publishes the package to PyPI: its `build-python-package` job
builds the sdist and the wheel, runs `twine check --strict` and, on a tag,
refuses a tag that doesn't match the built version; its `release-pypi` job (Trusted
Publishing, `pypi` GitHub environment, no API token) then uploads them, and the
`release` job attaches them to the GitHub release. `tests/test_packaging.py`
fails when a `.ui` or `.qm` file isn't covered by
`[tool.setuptools.package-data]`: add the pattern there when introducing a new
UI subfolder or kind of data file. setuptools-scm is also a build-time file
finder, adding every git-tracked file to the distributions: the wheel is kept to
the `package-data` patterns by `include-package-data = false` (otherwise it ships
the `.ts` translation sources; `tests/test_packaging.py` checks it), and the
sdist to the package and its tests by `MANIFEST.in`, a whitelist (`exclude *` at
the root, `prune` of the dev folders): prune any new top-level folder there. The
release procedure is in `docs/development/releasing.md`.

A root-level `Dockerfile` (multi-stage, based on the official
`ghcr.io/osgeo/gdal:ubuntu-small-*` image so GDAL's Python bindings are
already present and version-matched — no `gdal` extra to compile) packages
`dicogis-cli` only, entrypoint `dicogis-cli`. Runtime dependencies are
installed with exact `==` pins (the versions `pyproject.toml`'s ranges
currently resolve to) before `pip install --no-deps .`, so the image is
reproducible instead of re-resolving ranges on every build — regenerate the
pins by rebuilding the image and copying the versions pip resolves. CI's
`docker_builder.yml` workflow builds it, smoke-tests `--version`/`--help`,
and pushes to `ghcr.io/guts/dicogis` (tags: `X.Y.Z`/`X.Y` on releases, `edge`
on `master`) via `docker/build-push-action` (pinned to a commit SHA, like the
other third-party actions it uses).

## Contributing

Full guidelines: `CONTRIBUTING.md`. What matters most for changes made here:

- **Commit messages** follow [Conventional Commits](https://www.conventionalcommits.org/):
  `<type>(<scope>): <description>` (scope optional), e.g.
  `fix(cli,gui): defer GDAL imports so dicogis-cli/gui work without it`. Common
  types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`, `build`.
- **Branch names** are prefixed to drive auto-labeling and release-notes
  categorization (`.github/labeler.yml` / `.github/release.yml`): `fix/…` or
  `hotfix/…` (bug fix), `feature/…` or `improve/…` (enhancement), `docs/…`,
  `packaging/…`, `tooling/…`, `cli/…`.
- **Pull requests** should fill out `.github/PULL_REQUEST_TEMPLATE.md`
  (auto-filled on GitHub) — including the "Type of change" checklist and
  confirming `pre-commit run --all-files` / `pytest` were run where relevant.
- **AI/LLM disclosure is required**: any PR/commit produced with AI assistance
  must disclose the transparency level (per
  [VisiData's scale](https://www.visidata.org/blog/2026/ai/), summarized as a
  table in `CONTRIBUTING.md`'s "AI/LLM-assisted contributions" section), the
  model used, and a link to the session — in the PR description's "AI/LLM
  disclosure" section and/or as commit trailers (`AI-Level:`, `AI-Model:`,
  `Co-Authored-By:`, `Claude-Session:` — see recent commit history for the
  exact trailer format). A human must still have reviewed and tested the
  change themselves, whatever the level.

## Conventions

- Paths: `pathlib`, not `os.path` (ruff's `PTH` rules, enforced like the
  others). To make a path absolute, use
  `dicogis/utils/paths.py::absolute_path()` (abspath semantics), not
  `Path.resolve()`, which follows symlinks and expands Windows 8.3 short names.
  The listing's per-file loop keeps `os.path` on purpose (performance, see the
  comment there); `os.walk` stays too, as `Path.walk()` needs Python 3.12.
- Files start with the shebang comment `#! python3  # noqa: E265` and use the
  `# ###...` section-banner comment style (Libraries / Globals / Classes /
  Functions) seen throughout `dicogis/`; new files should follow the same layout
  for consistency.
- Google-style docstrings.
- GDAL/OGR objects require `gdal.UseExceptions()` / `ogr.UseExceptions()` (set up
  in `GeoReaderBase.__init__`) — don't re-open datasets without going through a
  `GeoReaderBase` subclass, since error handling and open-flag/option logic lives
  there.
- Prefer the standard library over new third-party dependencies where practical
  (see `CONTRIBUTING.md` "Security" section) given the project targets
  large-scale IT infrastructures.
- GUI widgets: `.ui` files loaded with `uic.loadUi()`, not built up in Python —
  see "GUI widgets: `.ui` files + naming convention" above.
- Markdown prose (`docs/**/*.md`, PR descriptions, commit bodies): don't hard-wrap
  lines at a fixed column — one line per paragraph/list item, as the existing
  `docs/**/*.md` files already do (see e.g. `docs/development/documentation.md`).
