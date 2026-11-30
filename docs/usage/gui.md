# Graphical interface

Run `dicogis-gui`, or the GUI executable.

![DicoGIS GUI - Files tab](../static/img/dicogis_gui_files.png)

The window holds a tab per task, then the progression, the output and the buttons. `Go!` runs what the current tab is for:

| Tab        | `Go!`                                                        |
| :-------- | :----------------------------------------------------------- |
| `Files`    | analyzes the datasets of the folder, see [Inventory of files](./inventory_files.md) |
| `Database` | analyzes the database of the service, see [Inventory of PostGIS databases](./inventory_postgis.md) |
| `Settings` | nothing                                                      |
| `Publish`  | publishes a folder of metadata to a catalog, see [uData](./publish_udata.md) and [GeoNetwork](./publish_geonetwork.md) |
| `Credits`  | nothing                                                      |

`Cancel` stops the running analysis or publication.

## Output

In the `Output file` group, below the tabs, `Output format` picks an Excel workbook, JSON files, JSON files for uData or ISO 19139 XML files. The output name is set when the folder is picked, from its name and the date, and follows the format: a `.xlsx` file for a workbook, a folder for the others. A relative name is relative to the analyzed folder. For a database, the default name comes from the service and the date, in the working folder. A name typed in the field is kept.

## Settings

![DicoGIS GUI - Settings tab](../static/img/dicogis_gui_options.png)

The `Settings` tab holds the interface style, the export options (sizes, paths, quick fail), the notification sound, the debug logs and the parallel folder scan. They match the options of the command line, see [settings](./settings.md).

## Language

The dropdown at the top right switches the interface and the output between English, French and Spanish.

## Settings and logs

Choices are saved at each launch and when closing, in `options.ini`, and restored at the next start. API keys and passwords are never saved.

`options.ini` and the logs (`logs` subfolder) are stored in `%APPDATA%\DicoGIS` on Windows, `~/.dicogis` elsewhere. The `Application folder` button opens it.
