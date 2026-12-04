# Quickstart

## Command line

Describe the datasets of a folder tree in an Excel workbook:

```sh
dicogis-cli inventory --input-folder ./my_data
```

The workbook is written in the current folder, named after the input folder and the date (`--output-path` to choose another one), and opened at the end (`--no-opt-open-output` to skip it).

Same for the tables of a PostgreSQL database, given the name of a service of `pg_service.conf`:

```sh
dicogis-cli inventory --pg-services my_database
```

Other output formats: `--output-format json`, `udata` or `iso19139`, one file per dataset in a folder.

## Graphical interface

1. Run `dicogis-gui`
1. In the `Files` tab, pick the folder: DicoGIS lists the datasets it finds and counts them by format
1. Uncheck the formats to leave out, pick the output format and name below the tabs
1. `Analyze`

## Next

- [Inventory of files](./inventory_files.md)
- [Inventory of PostGIS databases](./inventory_postgis.md)
- [Graphical interface](./gui.md)
- Publishing to [uData](./publish_udata.md) or [GeoNetwork](./publish_geonetwork.md)
