# Graphical interface

Run `dicogis-gui`, or the GUI executable.

![DicoGIS GUI - Files tab](../static/img/dicogis_gui_files.png)

The window holds a tab per task, then the output, the progression and the button running what the current tab is for:

| Tab        | Button                                                       |
| :-------- | :----------------------------------------------------------- |
| `Files`    | `Analyze` the datasets of the folder, see [Inventory of files](./inventory_files.md) |
| `Database` | `Analyze` the database of the service, see [Inventory of PostGIS databases](./inventory_postgis.md) |
| `Publish`  | `Publish` a folder of metadata to a catalog, see [uData](./publish_udata.md) and [GeoNetwork](./publish_geonetwork.md) |

`Ctrl+Return` runs it too. While running, the button turns into `Cancel`. Closing the window during a run asks for a confirmation first; what's already processed stays in the output.

At the end of an analysis, `Open` opens the output with the default application. The settings can open it each time.

## Output

In the `Output` group, below the tabs, `Output format` picks an Excel workbook, JSON files, JSON files for uData or ISO 19139 XML files. The output name is set when the folder is picked, from its name and the date, and follows the format: a `.xlsx` file for a workbook, a folder for the others. A relative name is relative to the analyzed folder. For a database, the default name comes from the service and the date, in the working folder. A name typed in the field is kept. A publication writes no output: the group is hidden in the `Publish` tab.

## Settings

![DicoGIS GUI - Settings](../static/img/dicogis_gui_options.png)

`File > Settings…` holds the interface style, the export options (sizes, paths, quick fail), the notification sound, the opening of the output at the end of a run, the debug logs and the parallel folder scan. They match the options of the command line, see [settings](./settings.md). `OK` saves them, `Cancel` puts back the previous ones.

## Help

The `Help` menu opens the documentation (`F1`), the issue tracker and the application folder, and `About DicoGIS` shows the versions of DicoGIS and of its dependencies, to copy in a bug report.

## Language

The dropdown at the right of the menu bar switches the interface and the output between English, French and Spanish.

## Settings and logs

Choices are saved at each run and when the settings are validated, in `options.ini`, and restored at the next start. API keys and passwords are never saved.

`options.ini` and the logs (`logs` subfolder) are stored in `%APPDATA%\DicoGIS` on Windows, `~/.dicogis` elsewhere. `Help > Open the application folder` opens it.
