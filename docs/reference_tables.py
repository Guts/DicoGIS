#! python3  # noqa: E265

"""Tables of the outputs reference (usage/outputs.md), generated from the code so
they follow it: the columns of the Excel workbook, their labels and the fields of the
ISO 19139 records come from the code, only their descriptions are written here. A
column or a field without description makes the build fail (with -W).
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
from dicogis.export.to_xlsx import MetadatasetSerializerXlsx
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

# sheet title (key of the locale files, or literal) -> columns, formats. The sheet of
# the map documents is left out: no reader fills it.
XLSX_SHEETS: tuple[tuple[str, list[str], str], ...] = (
    (
        "sheet_vectors",
        MetadatasetSerializerXlsx.li_cols_vector,
        "Esri Shapefile, MapInfo TAB, KML, GML, GeoJSON, Geoconcept: one row per file.",
    ),
    (
        "sheet_rasters",
        MetadatasetSerializerXlsx.li_cols_raster,
        "ECW, GeoTIFF, JPEG: one row per file.",
    ),
    (
        "sheet_filedb",
        MetadatasetSerializerXlsx.li_cols_filedb,
        "Esri FileGDB, GeoPackage, SpatiaLite: one row per database, with the totals, "
        "then one row per layer.",
    ),
    (
        "sheet_cdao",
        MetadatasetSerializerXlsx.li_cols_cad,
        "DXF, DWG, DGN: one row per file.",
    ),
    (
        "PostGIS",
        MetadatasetSerializerXlsx.li_cols_sgbd,
        "One row per table or view.",
    ),
)

XLSX_COLUMNS_DESCRIPTIONS: dict[str, str] = {
    "codepsg": "EPSG code of the CRS",
    "coloref": "color space (`COLORSPACE` metadata of ECW files)",
    "compression": "target compression rate (`COMPRESSION_RATE_TARGET` metadata of ECW "
    "files)",
    "conn_chain": "service and database",
    "date_actu": "last modification date of the file, from the file system",
    "date_crea": "creation date of the file, from the file system",
    "description": "comment of the table (`COMMENT ON`)",
    "emprise": "bounding box, in the CRS of the dataset",
    "feats_class": "number of layers, then the name of the layer on its row",
    "format": "format, as named by GDAL",
    "gdal_err": "errors raised by GDAL while reading",
    "gdal_warn": "warnings raised by GDAL while reading",
    "geometrie": "geometry type",
    "li_chps": "fields: name (type, length, precision)",
    "li_depends": "companion files (`.dbf`, `.prj`... of a shapefile)",
    "nomfic": "name of the file, of the layer or of the table",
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
    "tot_size": "size of the file and its companion files (`--opt-prettify-size`)",
}

ISO19139_FIELDS_DESCRIPTIONS: dict[str, str] = {
    "abstract": "technical metadata of the dataset, as text",
    "bbox_wgs84": "extent in WGS 84, declared unknown when the dataset doesn't tell",
    "contact": "contact of the metadata: `DICOGIS_ISO_CONTACT_ORGANISATION`, "
    "`DICOGIS_ISO_CONTACT_EMAIL`",
    "crs_codes": "CRS, as `EPSG:2154`",
    "dates": "creation and last modification dates, from the file system",
    "formats": "format, as named by GDAL",
    "keywords": "format and CRS names",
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


def xlsx_columns_tables() -> str:
    """Build the tables of the columns of each sheet of the Excel workbook, with
    their English labels.

    Returns:
        Markdown tables, one section per sheet
    """
    labels = TextsManager().load_texts(language_code="EN")
    sections = []
    for sheet, columns, formats in XLSX_SHEETS:
        rows = "\n".join(
            f"| {labels.get(column, column)} | "
            f"{_description(XLSX_COLUMNS_DESCRIPTIONS, column, 'Column')} |"
            for column in columns
        )
        sections.append(
            f"### {labels.get(sheet, sheet)}\n\n{formats}\n\n"
            f"| Column | Content |\n| :----- | :------ |\n{rows}\n"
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
