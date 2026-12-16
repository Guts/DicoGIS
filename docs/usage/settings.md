# Settings

## Options file

The GUI saves its choices in `options.ini`, at each run and when the settings are validated, the size and position of its window when closing, and restores them at the next start. It's in the settings folder (see below). The command line doesn't read it.

## Where DicoGIS keeps its files

DicoGIS follows the conventions of each operating system, and keeps apart its settings, its data, what can be downloaded again and its logs:

| Kind | Content | Windows | macOS | Linux |
| :--- | :------ | :------ | :---- | :---- |
| Settings | `options.ini` | `%APPDATA%\DicoGIS` | `~/Library/Application Support/DicoGIS` | `$XDG_CONFIG_HOME/dicogis` (`~/.config/dicogis`) |
| Data | `dicogis.sqlite`, `instance_id` | `%LOCALAPPDATA%\DicoGIS` | `~/Library/Application Support/DicoGIS` | `$XDG_DATA_HOME/dicogis` (`~/.local/share/dicogis`) |
| Cache | files that can be downloaded again | `%LOCALAPPDATA%\DicoGIS\Cache` | `~/Library/Caches/DicoGIS` | `$XDG_CACHE_HOME/dicogis` (`~/.cache/dicogis`) |
| Logs | one file per entry point (`dicogis-gui.log`…) | `%LOCALAPPDATA%\DicoGIS\Logs` | `~/Library/Logs/DicoGIS` | `$XDG_STATE_HOME/dicogis/logs` (`~/.local/state/dicogis/logs`) |

The data stays on the workstation on Windows (`Local`, not `Roaming`): the database and the identifier of the installation shouldn't follow a roaming profile to another workstation. DicoGIS uses the same folders when it runs inside QGIS.

Each folder can be set by an environment variable: `DICOGIS_CONFIG_DIR`, `DICOGIS_DATA_DIR`, `DICOGIS_CACHE_DIR` and `DICOGIS_LOG_DIR`. `DICOGIS_DATABASE_PATH` sets the path of the database file itself, e.g. to share it on a network drive.

Up to version 4.2, everything was in a single folder: `%APPDATA%\DicoGIS` on Windows, `~/.dicogis` elsewhere. The first time it needs them, DicoGIS moves `options.ini`, the database and the identifier of the installation found there to their new folder, unless a file already exists there. If one can't be moved, it's used where it is. The former logs stay in the former folder, which can be deleted afterwards.

## Using environment variables

Some options and arguments can be set with environment variables.

In the GUI, a variable imposes its setting over `options.ini`, in `File > Settings…`, in the `Publish` tab and for the output format: the field shows its value, locked, and says which variable sets it, a secret staying hidden. The value isn't saved: `options.ini` keeps its own for when the variable is unset.

### Shared (CLI and GUI)

| Variable name                       | Corresponding CLI argument                       | Default value |
| :---------------------------------- | :----------------------------------------------: | :-----------: |
| `DICOGIS_DEBUG`                     | `--verbose`                                      | `false`       |
| `DICOGIS_ENABLE_NOTIFICATION_SOUND` | `--opt-notify-sound` / `--no-opt-notify-sound`   | `true`        |
| `DICOGIS_EXPORT_RAW_PATH`           | `--opt-raw-path`                                 | `false`       |
| `DICOGIS_EXPORT_SIZE_PRETTIFY`      | `--opt-prettify-size` / `--no-opt-prettify-size` | `false`       |
| `DICOGIS_LISTING_MAX_WORKERS`       | `--listing-max-workers`                          | unset (auto, based on CPU count) |
| `DICOGIS_LISTING_PARALLEL_SCAN`     | `--opt-parallel-scan` / `--no-opt-parallel-scan` | `false`       |
| `DICOGIS_OPEN_OUTPUT`               | `--opt-open-output` / `--no-opt-open-output`     | `true` (CLI), `false` (GUI, which has an `Open` button) |
| `DICOGIS_OUTPUT_FORMAT`             | `--output-format` (`excel`, `json`, `udata` or `iso19139`) | `excel` |
| `DICOGIS_POSTGRES_EXCLUDED_SCHEMAS` | `--pg-excluded-schemas` (separated by spaces or commas) | none, see [Inventory of PostGIS](./inventory_postgis.md) |
| `DICOGIS_QUICK_FAIL`                | `--opt-quick-fail`                               | `false`       |
| `DICOGIS_XLSX_SUMMARY_MAX_ERRORS`   | none: datasets in error listed on the summary of the Excel workbook, the others counted | `50` |

#### About the parallel folder scan

`DICOGIS_LISTING_PARALLEL_SCAN` scans the top-level subfolders of the target folder in parallel worker threads instead of a single sequential walk. **It is off by default, and enabling it is not always a win**: the per-file work is mostly CPU-bound Python, so on local or otherwise fast storage the threads mainly contend for the GIL and the scan gets *slower* (benchmarked at ~11x slower on a local disk). It pays off on high-latency storage, typically a network-mounted share, and the deeper the folder tree, the more it helps (~5x faster on a 32-folder tree over a simulated 3 ms/`scandir()` link).

Rule of thumb: leave it off, and turn it on only when scanning a location you know is slow to browse. `DICOGIS_LISTING_MAX_WORKERS` caps the number of worker threads used when it's enabled (it is ignored otherwise); leave it unset to let Python size the pool from the CPU count. In the GUI, the equivalent spinbox uses `0` to mean "auto".

#### About the end of processing notification

At the end of a run, DicoGIS sends a system notification through [notify-py](https://github.com/ms7m/notify-py), with a sound unless `DICOGIS_ENABLE_NOTIFICATION_SOUND` (or the matching GUI checkbox) disables it.

- On Linux, the sound is played with `aplay`: install `alsa-utils` (e.g. `sudo apt install alsa-utils`) if it's missing. Without it, DicoGIS logs a warning and shows the notification without sound.
- When a notification fails, DicoGIS logs a warning but notify-py keeps the reason to itself: set the `notifypyEnableLogging` environment variable (e.g. to `1`) to have notify-py print its own trace to the console.

### GUI only

| Variable name      | Description                                                               | Default value |
| :----------------- | :------------------------------------------------------------------------ | :-----------: |
| `DICOGIS_UI_STYLE` | UI style, imposed like the other settings. Can be any Qt style available on the running platform (e.g. `Fusion`, `Windows`) | unset (uses the Qt platform default) |
| `DICOGIS_UI_LANGUAGE` | Language of the GUI at opening: `EN`, `FR` or `ES`. Without it, the language of QGIS inside QGIS, else the one chosen last time, else the one of the system. The dropdown of the menu bar still changes it | unset |
| `DICOGIS_UI_COLOR_SCHEME` | Light or dark appearance of the GUI, imposed like the other settings: `system`, `light` or `dark`. Ignored inside QGIS, which sets its own theme, and by a platform not supporting it | `system` |
| `DICOGIS_QT_API` | Qt binding used by the GUI: `auto` uses `qgis.PyQt` when running inside QGIS and PyQt6 otherwise, `qgis` or `pyqt6` force one. Only useful for development and troubleshooting. | `auto` |

### CLI only: `inventory` subcommand

| Variable name                       | Corresponding CLI argument                       | Default value      |
| :---------------------------------- | :----------------------------------------------: | :----------------: |
| `DICOGIS_DEFAULT_LANGUAGE`          | `--language` (`en`, `fr` or `es`)                | `None` (current locale) |
| `DICOGIS_FORMATS_LIST`              | `--formats`                                      | every supported format, see [Inventory of files](./inventory_files.md#formats) |
| `DICOGIS_OUTPUT_FILEPATH`           | `--output-path`                                  | `None`             |
| `DICOGIS_POSTGRES_SERVICES`         | `--pg-services`                                  | `None`             |
| `DICOGIS_START_FOLDER`              | `--input-folder`                                 | `None`             |

### Reference of recurring attributes

| Variable name                   | Corresponding CLI argument | Default value |
| :------------------------------ | :------------------------: | :-----------: |
| `DICOGIS_REFERENCE_SOURCE`      | `--source` (`reference`), `--reference-source` (`inventory`) | `None` (folder, `index.json` file or URL) |
| `DICOGIS_REFERENCE_LOCALES`     | `--locales` (separated by `;`) | following the language: `fr-FR;fr`, `en-GB;en` or `es-ES;es` |
| `DICOGIS_REFERENCE_ENABLED`     | `--reference/--no-reference` (`inventory`) | `true` (reference used when a source is set) |
| `DICOGIS_REFERENCE_CACHE_HOURS` |                            | `24` (cache of a reference read from a URL) |
| `DICOGIS_REFERENCE_CONTEXT_MODE` | `--context-mode` (`reference lookup`, `reference match`) | `strict` (an attribute whose context isn't met never applies, a dataset holding less than the share of the fields of a schema never follows it) |
| `DICOGIS_REFERENCE_CONTEXT_RULES` |                          | `None` (rules `pattern=mode`, `attribute:<id>=mode` and `model:<id>=mode`, separated by `;`) |
| `DICOGIS_REFERENCE_MIN_SHARE` |                              | `0.8` (share of the fields of the schema a dataset must hold to follow a dataset model that gives none) |

In the GUI, the reference and the general mode of the contexts are the `Recurring attributes` settings, which `DICOGIS_REFERENCE_SOURCE` and `DICOGIS_REFERENCE_CONTEXT_MODE` impose; a reference left empty doesn't enrich the inventories. The group's checkbox turns them on or off while keeping the reference, saved in `options.ini` and imposed by `DICOGIS_REFERENCE_ENABLED`. Its `Browse` button picks the folder of a reference, refused without an `index.json`, and tests it; its `Test` button reads the reference and tells its version and how many attributes and dataset models it holds, or why it can't be used. The other variables apply as they are. See [Reference of recurring attributes](./reference_attributes.md).

### Tracking of the datasets (experimental)

With tracking enabled, each inventory of a folder, or of a PostgreSQL service, is recorded in a local SQLite database and compared to the previous complete inventory of the same folder or service: each dataset is then `new`, `unchanged`, `touched` (files saved again, same content), `modified`, `moved` (same content under another path), `gone` or in `error`. A dataset is only `gone` if its format was analyzed by both inventories, and a canceled inventory is never compared to. The command line prints the count of each status at the end of the inventory, the GUI tells it in its status bar and its end-of-run notification, and the Excel workbook and the JSON files show them (see [outputs](./outputs.md)). If the database can't be used (locked, unreachable network share, written by a more recent DicoGIS…), a warning is logged and the inventory goes on untracked.

A dataset is `modified` when its summary changed: fields, CRS, extent, count of objects… A value changed in an object doesn't change it: it's only seen, as `modified` rather than `touched`, with the signature of the objects asked for (`--hash-features`), which reads the values and geometries of every object of the vector datasets (files, layers of file databases, PostGIS tables), whatever their order, and makes the inventory slower. Their signatures are only compared when both inventories computed them, so that turning it on or off doesn't change the statuses.

In the GUI, the tracking, the signature of the objects and the database are the `Tracking (experimental)` settings, which the variables impose; the database field left empty stands for the default location.

The database also records the DicoGIS installations which wrote to it (an identifier kept in the data folder, host name, operating system, versions of DicoGIS and QGIS) and, unless disabled, the user account running them.

| Variable name                       | Corresponding CLI argument                       | Default value      |
| :---------------------------------- | :----------------------------------------------: | :----------------: |
| `DICOGIS_EXPERIMENTAL_TRACKING`     | `--experimental-tracking` / `--no-experimental-tracking` | `false`    |
| `DICOGIS_DATABASE_PATH`             | `--database`                                     | `dicogis.sqlite` in the data folder, see [where DicoGIS keeps its files](#where-dicogis-keeps-its-files) |
| `DICOGIS_TRACKING_HASH_FEATURES`    | `--hash-features` / `--no-hash-features`         | `false`            |
| `DICOGIS_TRACKING_RECORD_USER`      |                                                  | `true`: set it to `false` not to record the user account |

### ISO 19139 export

The last one is also an option of the `inventory` subcommand. In the GUI, they are the `ISO 19139 records` settings, which the variables impose; a field left empty there falls back to its variable. The contact is the one of the metadata (`gmd:contact`) and of the datasets (`gmd:pointOfContact`): without it, `gmd:contact` only holds its role, the datasets get no point of contact and a warning is logged.

The topic category is a value of the ISO 19139 `MD_TopicCategoryCode` enumeration (`environment`, `planningCadastre`, `transportation`...), the same for every record: ISO 19115 requires one for a dataset, and DicoGIS can't tell it. Without it, a warning is logged and catalogs checking it, like GeoNetwork, refuse the records when asked to reject the invalid ones. An unknown value stops the export, since no record would be valid.

The location of the datasets stays out of the records unless asked for, since they are meant to be published.

| Variable name                       | Corresponding CLI argument    | Default value |
| :---------------------------------- | :---------------------------: | :-----------: |
| `DICOGIS_ISO_CONTACT_ORGANISATION`  |                               | `None`        |
| `DICOGIS_ISO_CONTACT_EMAIL`         |                               | `None`        |
| `DICOGIS_ISO_TOPIC_CATEGORY`        |                               | `None`        |
| `DICOGIS_ISO_INCLUDE_ORIGINAL_PATH` | `--opt-include-original-path` | `false`       |

### Shared (CLI `publish` subcommand and GUI `Publish` tab)

In the GUI, they impose their field of the `Publish` tab, `DICOGIS_PUBLISH_TIMEOUT` its setting of `File > Settings…`. For security, the API key and the password typed into the GUI are never written to `options.ini`, so they must be re-entered (or re-exposed through the environment variable) on every run.

| Variable name                    | Corresponding CLI argument    | Default value                    |
| :------------------------------- | :---------------------------: | :------------------------------: |
| `DICOGIS_PUBLISH_INPUT_FOLDER`   | `--input-folder`              | `None`                           |
| `DICOGIS_UDATA_API_KEY`          | `--udata-api-key`             | `None`                           |
| `DICOGIS_UDATA_API_URL_BASE`     | `--udata-api-url-base`        | `https://demo.data.gouv.fr/api/` |
| `DICOGIS_UDATA_API_VERSION`      | `--udata-api-version`         | `1`                              |
| `DICOGIS_UDATA_ORGANIZATION_ID`  | `--udata-organization-id`     | `None`                           |
| `DICOGIS_PUBLISH_TARGET`         | `--target` (`udata` or `geonetwork`) | `udata`                   |
| `DICOGIS_PUBLISH_TIMEOUT`        | `--timeout`                   | `30` (seconds)                   |
| `DICOGIS_GEONETWORK_URL_BASE`    | `--geonetwork-url-base`       | `None` (e.g. `https://catalogue.example/geonetwork`) |
| `DICOGIS_GEONETWORK_PORTAL`      | `--geonetwork-portal`         | `srv`                            |
| `DICOGIS_GEONETWORK_USERNAME`    | `--geonetwork-username`       | `None`                           |
| `DICOGIS_GEONETWORK_PASSWORD`    | `--geonetwork-password`       | `None`                           |
| `DICOGIS_GEONETWORK_GROUP`       | `--geonetwork-group`          | `None` (mandatory, numeric)      |
| `DICOGIS_GEONETWORK_CATEGORIES`  | `--geonetwork-categories`     | `None` (identifiers, comma separated) |
| `DICOGIS_GEONETWORK_UPDATE_MODE` | `--geonetwork-update-mode` (`overwrite` or `complete`) | `overwrite` |
| `DICOGIS_GEONETWORK_PUBLISH_TO_ALL` | `--geonetwork-publish-to-all` | `false`                       |
| `DICOGIS_GEONETWORK_REJECT_IF_INVALID` | `--geonetwork-reject-if-invalid` | `false`                 |
| `DICOGIS_GEONETWORK_AUTHCFG`     |                               | `None` (QGIS only, replaces the username and the password) |
| `DICOGIS_HTTP_BACKEND`           |                               | `auto`: the network stack of QGIS when running inside QGIS, `requests` otherwise. `requests` or `qgis` force one: only useful for development and troubleshooting. |

See [Publishing to uData](./publish_udata.md) and [Publishing to GeoNetwork](./publish_geonetwork.md).

Behind a proxy, the publication follows the `HTTPS_PROXY`, `HTTP_PROXY` and `NO_PROXY` environment variables, or the proxy settings of QGIS inside QGIS.
