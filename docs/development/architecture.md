# Architecture

## Two entry points, one pipeline

`dicogis-cli` (`dicogis/cli`, Typer) and `dicogis-gui` (`dicogis/ui`, PyQt6) are thin wrappers around the same core packages:

```{mermaid}
flowchart LR
    cli["dicogis-cli<br/>dicogis.cli"] --> listing
    gui["dicogis-gui<br/>dicogis.ui"] --> listing
    listing["Listing<br/>dicogis.listing"] --> readers["Reading<br/>dicogis.georeaders"]
    pg[("PostGIS<br/>pg_service.conf")] --> readers
    readers --> md["MetaDataset<br/>dicogis.models"]
    md --> export["Serialization<br/>dicogis.export"]
    export --> xlsx[".xlsx"]
    export --> json["JSON"]
    export --> iso["ISO 19139"]
    json --> udata["uData<br/>dicogis.publishing"]
    iso --> gn["GeoNetwork<br/>dicogis.publishing"]
```

When changing the core, check how both entry points call it: the GUI runs the long tasks in `QThread` workers (`dicogis/ui/workers.py`) and wires the progress bars, where the CLI passes `None`.

Rules enforced by tests:

- nothing outside `dicogis/cli` imports it, nor Typer, Rich or Click (`tests/test_cli_isolation.py`): the GUI must also run inside QGIS, which ships none of them. Logic needed by both goes into a core package.
- GDAL is optional (the `gdal` extra): the GDAL-dependent imports of the entry points are deferred into the functions, behind `GDAL_IS_AVAILABLE` (`dicogis/utils/environment.py`)
- PyQt6 is optional (the `gui` extra): `dicogis/ui/__init__.py` stays empty, `dicogis-gui` imports `QtWidgets` lazily (`tests/test_ui_optional_pyqt6.py`)

## Processing pipeline

1. **Listing** (`dicogis/listing/geodata_listing.py`): `find_geodata_files()` walks the folder tree and sorts the files by format. `check_usable_pg_services()` checks the requested services against `pg_service.conf`.
1. **Reading** (`dicogis/georeaders/`): `GeoReaderBase` holds the shared GDAL logic (errors, CRS, extent, fields, companion files, size). Each format-specific reader subclasses it and fills a `MetaDataset` (`dicogis/models/metadataset.py`), the in-memory description of one dataset.
1. **Orchestration** (`dicogis/georeaders/process_files.py`): `ProcessingFiles` maps each format to its reader (`MATRIX_FORMAT_GEOREADER`), reads the listed files and feeds each `MetaDataset` to a serializer. `ReadPostGIS` does the same for the layers of a database.
1. **Serialization** (`dicogis/export/`): `MetadatasetSerializerBase` and its factory `get_serializer_from_parameters()` pick the serializer of the output format: `to_xlsx.py`, `to_json.py` (flavors `dicogis` and `udata`), `to_iso19139.py`.

Adding a file format means: adding it to `dicogis/constants.py` (`FormatsVector`/`FormatsRaster`, `FORMAT_TO_GDAL_DRIVERS`), detecting it in `find_geodata_files()`, registering it in `MATRIX_FORMAT_GEOREADER` with its `opt_analyze_*` flag, and reusing or extending a reader.

Adding an output format means: a serializer in `dicogis/export`, registered in the factory and in `OutputFormats` (`dicogis/constants.py`), and in `FOLDER_OUTPUT_FORMATS` (`dicogis/export/output_path.py`) if it writes one file per dataset.

## Catalog records and publication

`CatalogRecord` (`dicogis/export/catalog_record.py`) is the pivot between a `MetaDataset` and the catalog formats: the single list of the fields DicoGIS manages. It holds the location of the dataset only when asked for. A record is identified by `MetaDataset.uuid`, derived from the location of the dataset: changing it changes the identifier of what's already published.

`dicogis/publishing/` holds one module per catalog (`udata.py`, `geonetwork.py`), each with a `publish_metadata_folder()` returning a `PublishReport`, depending on neither Typer nor Qt. They reach the network through `dicogis/utils/http/`, never `requests` directly: `HttpClient` is implemented by `RequestsHttpClient` and `QgisHttpClient` (network stack of QGIS), picked at runtime from `DICOGIS_HTTP_BACKEND`.

The GUI runs a publication in a `QThread`, or in a `QgsTask` inside QGIS (`dicogis/publishing/qgis_task.py`). Both report and cancel through `ProgressReporter`.

## Local database

`dicogis/storage/` holds the state of DicoGIS from one run to the next, in a SQLite file read through the standard `sqlite3` module, so that it works inside QGIS without a new dependency. Its schema and how it's upgraded: see [local database](./database.md).

## Reference of recurring attributes

`dicogis/reference/` reads a reference of recurring attributes, a separate store DicoGIS only reads (see [the guide](../usage/reference_attributes.md)), from a folder or a URL through `dicogis/utils/http/`, cached in the cache folder. `ReferenceCatalog.lookup()` finds the attribute describing a field, `ReferenceCatalog.match_model()` the dataset model a dataset follows, and `ReferenceEnricher` (`enrich.py`) applies both to a dataset read, before it's serialized. `normalize_name()` follows the same contract as the validator of the reference: change one with the other. Neither Typer nor Qt there: the `reference` commands are in `dicogis/cli/cmd_reference.py`.

## GUI

The GUI is meant to be reusable inside QGIS (>= 4.4, Qt >= 6.8), where Qt is reached through `qgis.PyQt`:

- Qt is always imported through `dicogis.ui.qt_compat`, which mirrors the `qgis.PyQt` layout and picks the binding at first import (`DICOGIS_QT_API`). `tests/test_ui_qt_compat.py` fails on a direct import of a binding.
- widgets are defined in Qt Designer `.ui` files, loaded with `uic.loadUi()`, the project's own widgets placed by promotion. `tests/test_ui_widgets_in_ui_files.py` fails on a widget built in Python.
- modules and widgets follow naming conventions (`dlg_`, `wdg_`, `mw_` modules; `btn_`, `cbx_`, `lne_`... widgets), see [the contributing guidelines](./contribute.md)

## Hosted by QGIS

The QGIS plugin ([Guts/dicogis-qgis-plugin](https://github.com/Guts/dicogis-qgis-plugin)) embeds the `dicogis` package published on PyPI and opens its main window, `dicogis.ui.mw_dicogis.DicoGIS(parent)`, inside QGIS. DicoGIS then shares the process of QGIS and must leave it as QGIS set it:

- GDAL: the exceptions mode of the bindings and the error handler of a reader are set for the time of a read only (`gdal_scoped`, `dicogis/georeaders/gdal_exceptions_handler.py`). Only the processes DicoGIS owns, the CLI and the standalone GUI, set the exceptions mode for good (`use_gdal_exceptions()`).
- locales: inside QGIS, the window changes neither the Qt locale nor the one of the process.
- translators: removed from the application when the window closes.
- end of a run: the window emits `run_finished(summary)`, which the plugin shows in the message bar of QGIS; it only sends a system notification when DicoGIS runs on its own. notify-py is imported when a notification is sent, so the plugin doesn't embed it.

`tests/qgis/` checks it within a running `QgsApplication` (collected only where QGIS is installed), in the `qgis/qgis` container image of the [Tester inside QGIS workflow](../../.github/workflows/tester_qgis.yml), which also runs `tests/ui` with Qt reached through `qgis.PyQt`.

## Translations

The output and the CLI use `TextsManager` (`dicogis/locale/lang_*.xml`), the GUI Qt translations (`self.tr()`): see [translations](./translation.md).
