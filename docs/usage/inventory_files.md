# Inventory of files

DicoGIS walks the folder tree, sorts the files by format, then opens each dataset with GDAL to read its metadata: CRS, geometry type, fields, extent, number of features, size... What is read depends on the kind of dataset, see [Metadata read](./metadata.md).

```sh
dicogis-cli inventory --input-folder ./my_data --formats esri_shapefile,geojson,file_geodatabase_geopackage
```

## Formats

`--formats` takes the formats to analyze, comma separated, all of them by default. In the GUI, they are the checkboxes of the `Files` tab.

| `--formats`                   | GUI checkbox   | Files                       |
| :---------------------------- | :------------- | :-------------------------- |
| `esri_shapefile`              | `.shp`         | `.shp`                      |
| `mapinfo_tab`                 | `.tab`         | `.tab`                      |
| `kml`                         | `.kml`         | `.kml`, `.kmz`              |
| `gml`                         | `.gml`         | `.gml`                      |
| `geojson`                     | `.geojson`     | `.geojson`                  |
| `gxt`                         | `.gxt`         | `.gxt`                      |
| `ecw`, `geotiff`, `jpeg`, `jpeg2000` | `rasters` | `.ecw`, `.tif`, `.tiff`, `.geotiff`, `.jp2`, `.jpg`, `.jpeg` |
| `dgn`                         | `DXF`          | `.dxf`, `.dwg`, `.dgn`      |
| `file_geodatabase_esri`       | `Esri FileGDB` | `.gdb` folders              |
| `file_geodatabase_geopackage` | `GeoPackage`   | `.gpkg`                     |
| `file_geodatabase_spatialite` | `Spatialite`   | `.sqlite`                   |

Rasters go together: one raster format given to `--formats` analyzes all of them. Same for the CAD files with `dgn`.

A JPEG file is listed only when georeferenced, by a world file (`.jgw`, `.jpgw`, `.jpegw` or `.wld`) or a `.aux.xml` next to it: the others are most likely photos.

A format whose GDAL driver is missing from the installed GDAL (ECW and Geoconcept are not in every build) is disabled.

A file geodatabase (Esri FileGDB, GeoPackage, SpatiaLite) is one dataset, covering all its layers.

## Output

`--output-format` (or the selector below the tabs of the GUI):

- `excel` (default): an Excel workbook, one sheet per kind of dataset: vectors, rasters, file databases, CAD, PostGIS
- `json`: one JSON file per dataset, in a folder
- `udata`: one JSON file per dataset, shaped for a uData catalog, see [Publishing to uData](./publish_udata.md)
- `iso19139`: one ISO 19139 XML file per dataset, see [Publishing to GeoNetwork](./publish_geonetwork.md)

Without `--output-path`, the output is written in the current folder (the scanned folder from the GUI), named after the scanned folder and the date.

In the workbook, paths are hyperlinks to the parent folder: `--opt-raw-path` writes them as text. Sizes are numbers, shown in bytes, or in KB, MB or GB with `--opt-prettify-size`: sortable and summable either way.

## Errors

A dataset GDAL can't open is recorded with its error and the analysis goes on. `--opt-quick-fail` stops at the first error instead, to debug.

## Network shares

On a network share, `--opt-parallel-scan` speeds up the listing of a deep folder tree. On a local disk, it slows it down: see [the settings](./settings.md#about-the-parallel-folder-scan).
