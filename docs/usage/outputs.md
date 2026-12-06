# Outputs

What DicoGIS writes for each output format (`--output-format`, or the selector below the tabs of the GUI). Labels follow the language picked for the export: they are given here in English.

## Excel workbook

`excel`: one `.xlsx` file, with one sheet per kind of dataset analyzed.

Each sheet is an Excel table: banded rows, a filter on each column, first row and column frozen. Counts, sizes, coordinates and dates are numbers, formatted but sortable. The extent is in WGS 84, comparable from a dataset to another. A dataset read with an error or a warning (an empty layer...) has its name highlighted and the message in the last column. Printed, a sheet fits the width of an A4 page, in landscape, with its headers on each page.

```{include} _xlsx_columns.md
```

## JSON files

`json`: one JSON file per dataset, named after it, holding every attribute DicoGIS read: see {py:class}`~dicogis.models.metadataset.MetaDataset` and its subclasses in the code documentation.

`udata`: one JSON file per dataset, shaped as a uData dataset: title, slug, description, tags and DicoGIS extras. See [Publishing to uData](./publish_udata.md).

## ISO 19139 XML files

`iso19139`: one ISO 19139 record per dataset, a file geodatabase making one record covering all its layers. The record is identified (`gmd:fileIdentifier`) by a UUID derived from the location of the dataset, and holds its language and date (`gmd:dateStamp`). The fields filled by DicoGIS:

```{include} _iso19139_fields.md
```

Records are valid against the XSD. For the ISO 19115 rules checked by GeoNetwork, see [Publishing to GeoNetwork](./publish_geonetwork.md#validity).
