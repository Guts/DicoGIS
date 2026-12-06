# Metadata read

What DicoGIS reads from each kind of dataset, as written in the [Excel workbook](./outputs.md#excel-workbook), with examples. Labels are given in English: they follow the language picked for the export.

The examples come from small [sample datasets](#sample-files), made up and read by DicoGIS {{ version }} when this documentation was built: values are the ones of the workbook, long ones cut.

```{include} _xlsx_columns.md
```

## Sample files

Made up datasets (a town in RGF93 / Lambert-93, a GeoJSON in WGS 84, a CAD plan without CRS, a GeoPackage with an empty layer...) and what DicoGIS makes of them, generated when this documentation was built:

| File | Content |
| :--- | :------ |
| {download}`dicogis_samples.zip <../_samples/dicogis_samples.zip>` | sample datasets: vector and raster files, a file database, a CAD file |
| {download}`dicogis_samples.xlsx <../_samples/dicogis_samples.xlsx>` | Excel workbook, sizes in KB, MB or GB (`--opt-prettify-size`) |
| {download}`dicogis_samples_json.zip <../_samples/dicogis_samples_json.zip>` | JSON files (`--output-format json`) |
| {download}`dicogis_samples_udata.zip <../_samples/dicogis_samples_udata.zip>` | uData JSON files (`--output-format udata`) |
| {download}`dicogis_samples_iso19139.zip <../_samples/dicogis_samples_iso19139.zip>` | ISO 19139 XML files (`--output-format iso19139`) |

They were made with this command, run from the parent folder of `dicogis_samples`, plus `--output-format` for the JSON and XML files:

```{include} _samples_command.md
```

The PostGIS tables, a table and a view of the schema `dicogis_samples`, are in the workbook and the JSON and XML files, not in the datasets archive: they are made by `docs/samples.py`, with the other sample datasets.
