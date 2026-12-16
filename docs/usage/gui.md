# Graphical interface

Run `dicogis-gui`, or the GUI executable.

```{image} ../static/img/dicogis_gui_files_light.png
:alt: DicoGIS GUI - Files tab
:class: only-light
```

```{image} ../static/img/dicogis_gui_files_dark.png
:alt: DicoGIS GUI - Files tab
:class: only-dark
```

The window holds a tab per task, then the output, the progression and the button running what the current tab is for:

| Tab        | Button                                                       |
| :-------- | :----------------------------------------------------------- |
| `Files`    | `Analyze` the datasets of the folder, see [Inventory of files](./inventory_files.md) |
| `Database` | `Analyze` the database of the service, see [Inventory of PostGIS databases](./inventory_postgis.md) |
| `Publish`  | `Publish` a folder of metadata to a catalog, see [uData](./publish_udata.md) and [GeoNetwork](./publish_geonetwork.md) |

`Ctrl+Return` runs it too. A missing or wrong field is told at the top of its tab and in the progression, and gets the focus. While running, the button turns into `Cancel`. Closing the window during a run asks for a confirmation first; what's already processed stays in the output.

At the end of an analysis, `Open` opens the output with the default application. The settings can open it each time.

## Output

In the `Output` group, below the tabs, `Output format` picks an Excel workbook, JSON files, JSON files for uData or ISO 19139 XML files. The output name is set when the folder is picked, from its name and the date, and follows the format: a `.xlsx` file for a workbook, a folder for the others. A relative name is relative to the analyzed folder. For a database, the default name comes from the service and the date, in the working folder. A name typed in the field, or picked with `Browse…`, is kept. A publication writes no output: the group is hidden in the `Publish` tab.

At the bottom of the group, an indicator tells whether the [recurring attributes](./reference_attributes.md#enriching-the-inventories) describe the fields: enabled, disabled, or reference unreadable at the last run, the tooltip telling why. Clicking it opens the settings.

## Settings

```{image} ../static/img/dicogis_gui_options_light.png
:alt: DicoGIS GUI - Settings
:class: only-light
```

```{image} ../static/img/dicogis_gui_options_dark.png
:alt: DicoGIS GUI - Settings
:class: only-dark
```

`File > Settings…` holds the interface style and its appearance (as the system, light or dark; both hidden inside QGIS, which sets them), the notification sound and the debug logs, the analysis options (stop at the first error, parallel folder scan), the output options (opening at the end of a run, sizes, paths), the reference of recurring attributes and the mode of its contexts, the contact and the topic category of the ISO 19139 records, the network timeout of the publication, and the tracking of the changes between inventories (experimental) with its database. `OK` saves them, `Cancel` puts back the previous ones.

They match the options and environment variables of the command line, see [settings](./settings.md). A setting given by an environment variable is locked and says so; the environment variables of DicoGIS are listed at the bottom, secrets hidden.

## Help

The `Help` menu opens the documentation (`F1`), the issue tracker, the settings folder and the logs folder, and `About DicoGIS` shows the versions of DicoGIS and of its dependencies, to copy in a bug report.

## Language

The dropdown at the right of the menu bar switches the interface and the output between English, Français and Español.

At opening, DicoGIS uses the language of QGIS when it runs inside QGIS, otherwise the language chosen last time, or the language of the system at first use. English is used when the language isn't available. `DICOGIS_UI_LANGUAGE` (`EN`, `FR`, `ES`) imposes the language at opening in both cases.

## Settings and logs

Choices are saved at each run and when the settings are validated, in `options.ini`, and restored at the next start, with the size and position of the window, saved when closing. API keys and passwords are never saved: `Show` displays the one typed, to check it.

`options.ini` and the logs are stored in the folders of the operating system, listed in [settings](./settings.md#where-dicogis-keeps-its-files). `Help > Open the settings folder` and `Help > Open the logs folder` open them.
