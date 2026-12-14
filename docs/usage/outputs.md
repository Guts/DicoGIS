# Outputs

What DicoGIS writes for each output format (`--output-format`, or the selector below the tabs of the GUI). Labels follow the language picked for the export: they are given here in English.

## Excel workbook

`excel`: one `.xlsx` file, with one sheet per kind of dataset analyzed, after a summary.

The summary, first sheet, tells how the workbook was made (DicoGIS and GDAL versions, date and duration, folder, PostGIS services and ignored schemas, formats, options) and what it holds: the datasets, layers, features, size and warnings of each kind of dataset, linked to its sheet, then the [datasets to fix](#datasets-in-error), if any, then the datasets by format, by coordinate reference system and by geometry type, each a table and its bar chart. A layer of a file database counts as a dataset there. Its values are numbers, not formulas: they don't follow a change made in the other sheets.

Each sheet is an Excel table: banded rows, a filter on each column, first row and column frozen. Counts, sizes, coordinates and dates are numbers, formatted but sortable. The extent is in WGS 84, comparable from a dataset to another. A dataset read with an error or a warning (an empty layer...) has its name highlighted and the message in the last column. A comment on a header explains a column whose content isn't obvious: dates of the files rather than of the data, extent in WGS 84, code of the coordinate reference system and its registry, size with the dependencies, errors, dataset model, status since the last inventory, types of a field name in the dictionary, warnings of the summary. Printed, a sheet fits the width of an A4 page, in landscape, with its headers on each page.

After the sheets of the datasets, two sheets about their fields (vector files, layers of file databases, CAD files, PostGIS tables):

- `Attributes`: a row per field of each dataset: kind of dataset, dataset, layer (of a file database), field, alias, description (data), type, length, precision, link to the folder. The alias and the description come from the dataset itself, when its format stores them: a column comment in PostgreSQL (GDAL 3.7 or later), the data columns of a GeoPackage, the alias of a field in a file geodatabase; a Shapefile, a MapInfo TAB or a GeoJSON store none. A comment on the header of the description tells it, apart from the description of the reference of attributes (`Reference: description` column, with a reference set). Its filters answer "which datasets hold a field named `code_insee`?" or "which fields are text longer than 254 characters?".
- `Attribute dictionary`: a row per field name, the most held first: number of datasets holding it, its types (with their counts when several), its length or the range of its lengths, the datasets holding it. Names differing by their case only (`NOM`, `nom`) make one row, a layer of a file database counts as a dataset. Computed by DicoGIS rather than a pivot table, which openpyxl can't create and LibreOffice handles poorly.

With a [reference of recurring attributes](./reference_attributes.md#enriching-the-inventories), the sheets of vector datasets (files, file databases, CAD, PostGIS) have a `Dataset model` column before the errors, telling the model followed, its version and the share of its fields found (`Friches 2.0.0 (92%)`); the `Attributes` sheet gets four columns, `Reference: identifier`, `title`, `description` and `source`, the description read in the dataset staying in its own column; the `Attribute dictionary` gets the identifiers, titles and descriptions of the attributes describing each name, separated by ` | ` when a name means different things depending on the datasets; and the summary tells the reference and its version, the fields it describes, and the datasets by model followed. Without a reference, none of these columns is added.

With the [tracking of the datasets](./settings.md#tracking-of-the-datasets-experimental) enabled (experimental), each sheet of datasets has a second column, `Since last inventory`, with the status of the dataset, of the layer for a file database, and a last sheet, `Changes`, lists every dataset not unchanged, the most telling first: modified, moved (with its former location), new, gone, in error, touched. Each row gives the name of the dataset, linked to its row, what changed in a dataset modified (its fields, its number of objects with both numbers, its objects, or else its extent, CRS, geometry type or format), and the date of the inventory it was compared to, `first scan` when there was none: every dataset is then new. The summary counts the datasets by status.

The columns of each sheet, with examples: see [Metadata read](./metadata.md). Example: {download}`dicogis_samples.xlsx <../_samples/dicogis_samples.xlsx>`.

### Datasets in error

A dataset read with an error or a warning is listed on the summary, under `Datasets to fix`, after the counts (whose warnings link there): first the number of datasets by reason, each with an action suggested to fix them, then each dataset, its name linking to its row, a link to its folder and the message. The first 50 are listed, the others counted: filter the last column of the sheets to see them all (`DICOGIS_XLSX_SUMMARY_MAX_ERRORS` changes that number, see [settings](./settings.md#shared-cli-and-gui)).

| Reason | Suggested action |
| :----- | :--------------- |
| No feature in this data | Check that the data must be empty; otherwise, load it again from its source or delete it. |
| Corrupt file | Open the file in QGIS; if it fails too, restore it from a backup or its source. |
| `GDAL: CPLE_OpenFailed`, `GDAL: CPLE_FileIO`, `FileNotFoundError`, `PermissionError` | Check that the file exists, is readable by the account running DicoGIS and isn't locked by another program. |
| `GDAL: CPLE_NotSupported` | Format or variant not supported by the GDAL of DicoGIS: convert the data (GeoPackage) or upgrade GDAL. |
| `UnicodeDecodeError` | Check the encoding of the texts (`.cpg` file of a Shapefile) and save it again in UTF-8. |
| Relation unreadable as a layer (PostGIS) | Check that the relation is a table or a view readable by the account of the service (`SELECT` privilege, declared geometry). |
| Any other | Open the data in QGIS to reproduce the error; if QGIS reads it, [report a bug](https://github.com/Guts/DicoGIS/issues/) with the message. |

## JSON files

`json`: one JSON file per dataset, named after it, holding every attribute DicoGIS read: see {py:class}`~dicogis.models.metadataset.MetaDataset` and its subclasses in the code documentation.

`udata`: one JSON file per dataset, shaped as a uData dataset: title, slug, description, tags and DicoGIS extras. With the [reference of attributes](./reference_attributes.md#enriching-the-inventories), the tags get the keywords of the attributes and the extras the dataset model followed (`dicogis_schema_*`). See [Publishing to uData](./publish_udata.md).

With the [tracking of the datasets](./settings.md#tracking-of-the-datasets-experimental) enabled (experimental), the file of each dataset gets its status since the last inventory once the scan has ended: `dicogis_tracking_status` (`new`, `unchanged`, `touched`, `modified`, `moved` or `error`) and `dicogis_tracking_moved_from`, the former location of a dataset moved, in the extras for `udata`, next to `dicogis_original_path`. A layer of a file database has no file of its own: the status is the one of the database. A dataset gone has no file either: it's only listed in the `Changes` sheet of the Excel workbook. With the signature of the objects asked for (`--hash-features`), the `dicogis` flavor also holds it, `features_signature`, for a vector dataset.

Examples, made from the [sample datasets](./metadata.md#sample-files): {download}`dicogis_samples_json.zip <../_samples/dicogis_samples_json.zip>`, {download}`dicogis_samples_udata.zip <../_samples/dicogis_samples_udata.zip>`.

:::{dropdown} `json` of a shapefile

```{literalinclude} ../_samples/json_bike_stations.json
:language: json
```

:::

:::{dropdown} `udata` of a shapefile

```{literalinclude} ../_samples/udata_bike_stations.json
:language: json
```

:::

## ISO 19139 XML files

`iso19139`: one ISO 19139 record per dataset, a file geodatabase making one record covering all its layers. The record is identified (`gmd:fileIdentifier`) by a UUID derived from the location of the dataset, and holds its language and date (`gmd:dateStamp`). The fields filled by DicoGIS:

```{include} _iso19139_fields.md
```

Examples, made from the [sample datasets](./metadata.md#sample-files): {download}`dicogis_samples_iso19139.zip <../_samples/dicogis_samples_iso19139.zip>`.

:::{dropdown} `iso19139` of a shapefile

```{literalinclude} ../_samples/iso19139_bike_stations.xml
:language: xml
```

:::

Records are valid against the XSD. For the ISO 19115 rules checked by GeoNetwork, see [Publishing to GeoNetwork](./publish_geonetwork.md#validity).
