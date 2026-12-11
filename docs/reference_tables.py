#! python3  # noqa: E265

"""Tables of the metadata read (usage/metadata.md) and of the outputs
(usage/outputs.md), generated from the code so they follow it: the columns of the
Excel workbook, their labels and the fields of the ISO 19139 records come from the
code, their examples from the workbook of the sample datasets (samples.py), only their
descriptions are written here. A column or a field without description makes the
build fail (with -W).
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# standard
from pathlib import Path

# 3rd party
from sphinx.util import logging

# project
from dicogis.export.to_iso19139 import ISO19139_FIELDS
from dicogis.export.to_xlsx import SHEETS
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

# sheet id of dicogis.export.to_xlsx.SHEETS -> kind of dataset, what its rows describe
XLSX_SHEETS_CONTENTS: dict[str, tuple[str, str]] = {
    "vector": (
        "Vector files",
        "Esri Shapefile, MapInfo TAB, KML, GML, GeoJSON, Geoconcept: one row per file.",
    ),
    "raster": ("Raster files", "ECW, GeoTIFF, JPEG: one row per file."),
    "filedb": (
        "File databases",
        "Esri FileGDB, GeoPackage, SpatiaLite: one row per layer, repeating the "
        "file, so that a row stays meaningful once sorted or filtered.",
    ),
    "cad": ("CAD files", "DXF, DWG, DGN: one row per file."),
    "sgbd": ("PostGIS tables", "One row per table or view."),
}

# sheet id -> column naming the dataset of a row, to title its example
EXAMPLE_TITLES: dict[str, str] = {"filedb": "feats_class", "sgbd": "table_name"}

XLSX_COLUMNS_DESCRIPTIONS: dict[str, str] = {
    "codepsg": "code of the CRS, as `EPSG:2154`, empty when unknown",
    "coloref": "color space (`COLORSPACE` metadata of ECW files)",
    "compression": "target compression rate (`COMPRESSION_RATE_TARGET` metadata of ECW "
    "files)",
    "conn_chain": "service and database",
    "date_actu": "last modification date of the file, from the file system",
    "date_crea": "creation date of the file, from the file system",
    "description": "comment of the table (`COMMENT ON`)",
    "bbox_east": "east of the extent, in WGS 84 decimal degrees",
    "bbox_north": "north of the extent, in WGS 84 decimal degrees",
    "bbox_south": "south of the extent, in WGS 84 decimal degrees",
    "bbox_west": "west of the extent, in WGS 84 decimal degrees: comparable from a "
    "dataset to another, whatever its CRS",
    "feats_class": "name of the layer",
    "format": "format, as named by GDAL",
    "gdal_err": "errors and warnings while reading: an empty table...",
    "gdal_warn": "errors and warnings while reading: an empty layer, an unreadable "
    "file... The name of the dataset is highlighted",
    "geometrie": "geometry type",
    "li_chps": "fields: name (type, length, precision)",
    "li_depends": "companion files (`.dbf`, `.prj`... of a shapefile)",
    "nomfic": "name of the file",
    "num_attrib": "number of fields",
    "num_bands": "number of bands",
    "num_objets": "number of features",
    "origin_x": "X of the origin, in the CRS",
    "origin_y": "Y of the origin, in the CRS",
    "path": "link to the parent folder (`--opt-raw-path`: path as text)",
    "pixel_h": "pixel height, in the units of the CRS",
    "pixel_w": "pixel width, in the units of the CRS",
    "schema": "schema of the table",
    "size_X": "number of columns of pixels",
    "size_Y": "number of rows of pixels",
    "srs": "name of the coordinate reference system (CRS)",
    "srs_type": "projected, geographic, compound...",
    "theme": "name of the parent folder",
    "table_name": "name of the table or of the view, with its schema",
    "tot_size": "size of the file and its companion files, a number shown in KB, MB "
    "or GB with `--opt-prettify-size`, in bytes otherwise",
}

ISO19139_FIELDS_DESCRIPTIONS: dict[str, str] = {
    "abstract": "technical metadata of the dataset, as text",
    "bbox_wgs84": "extent in WGS 84, declared unknown when the dataset doesn't tell",
    "contact": "contact of the metadata: `DICOGIS_ISO_CONTACT_ORGANISATION`, "
    "`DICOGIS_ISO_CONTACT_EMAIL`",
    "crs_codes": "CRS, as `EPSG:2154`",
    "dates": "creation and last modification dates, from the file system",
    "formats": "format, as named by GDAL",
    "conformities": "conformity to the schemas recognized with the reference of "
    "attributes: title, version and URL of the schema, share of its fields found, "
    'result declared unknown (`pass` with `gco:nilReason="unknown"`)',
    "keywords": "format and CRS names, with a reference of attributes the dataset "
    "models followed and the keywords of the attributes describing the fields",
    "language": "language picked for the export (`--language`)",
    "original_path": "location of the dataset, with `--opt-include-original-path` only",
    "resource_contact": "contact of the dataset, the same as the metadata one",
    "spatial_representation": "`vector` or `grid`",
    "title": "name of the dataset",
    "topic_category": "`DICOGIS_ISO_TOPIC_CATEGORY`",
}


# ############################################################################
# ########## Functions #############
# ##################################


def _description(descriptions: dict[str, str], key: str, what: str) -> str:
    """Return the description of a column or a field, warning when it's missing.

    Args:
        descriptions: descriptions by key
        key: column or field
        what: what the key is, for the warning

    Returns:
        description, empty if missing
    """
    if key not in descriptions:
        logger.warning(f"{what} {key!r} has no description in {Path(__file__).name}")
    return descriptions.get(key, "")


def xlsx_columns_tables(examples: dict[str, list[dict[str, str]]]) -> str:
    """Build the tables of the columns of each sheet of the Excel workbook, with
    their English labels and examples.

    Args:
        examples: by sheet id, the rows read from the workbook of the samples:
            value by column key. A sheet may have none (PostGIS without database).

    Returns:
        Markdown tables, one section per kind of dataset
    """
    labels = TextsManager().load_texts(language_code="EN")
    sections = []
    for sheet_id, (title_key, columns) in SHEETS.items():
        heading, contents = XLSX_SHEETS_CONTENTS[sheet_id]
        rows = examples.get(sheet_id, [])
        name_key = EXAMPLE_TITLES.get(sheet_id, columns[0].key)
        # list-table rather than a Markdown table: the widths of its columns are set,
        # so that the descriptions aren't squeezed by the examples
        cells = [["Column", "Content", *(row[name_key] for row in rows)]]
        cells += [
            [
                # "# fields": a heading at the start of a list item
                labels.get(column.key, column.key).replace("#", "\\#"),
                _description(XLSX_COLUMNS_DESCRIPTIONS, column.key, "Column"),
                *(row.get(column.key, "") for row in rows),
            ]
            for column in columns
        ]
        examples_width = 50 // len(rows) if rows else 0
        widths = " ".join(
            str(width)
            for width in (18, 32 if rows else 82, *[examples_width] * len(rows))
        )
        table = "\n".join(
            "\n".join(
                f"{'* -' if index == 0 else '  -'} {cell}".rstrip()
                for index, cell in enumerate(line)
            )
            for line in cells
        )
        sheet = labels.get(title_key, title_key)
        sections.append(
            f"## {heading}\n\n{contents} Sheet `{sheet}` of the workbook.\n\n"
            f"```{{list-table}}\n:header-rows: 1\n:class: dicogis-examples\n:width: 100%\n:widths: {widths}\n\n{table}\n```\n"
        )
    return "\n".join(sections)


def iso19139_fields_table() -> str:
    """Build the table of the fields DicoGIS fills in an ISO 19139 record.

    Returns:
        Markdown table
    """
    rows = "\n".join(
        f"| `{xpath}` | "
        f"{_description(ISO19139_FIELDS_DESCRIPTIONS, field, 'ISO 19139 field')} |"
        for field, xpath in ISO19139_FIELDS.items()
    )
    return f"| Element (from `gmd:MD_Metadata`) | Content |\n| :--- | :--- |\n{rows}\n"
