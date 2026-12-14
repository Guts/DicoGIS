#! python3  # noqa E265

"""
Tests for the summary sheet of the Excel workbook: first sheet, the context of the
inventory, the counts of each kind of dataset and their distributions, each a table
with its chart.

Usage from the repo root folder:
    pytest tests/test_export_xlsx_summary.py
"""

# standard library
import zipfile
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

# 3rd party
import pytest
from openpyxl import load_workbook

# project
from dicogis.export.to_xlsx import MetadatasetSerializerXlsx
from dicogis.export.xlsx_summary import (
    DEFAULT_ACTION,
    ERROR_ACTIONS,
    ERRORS_HELP_URL,
    MAX_DISTRIBUTION_VALUES,
    MAX_ERRORS_ENV_VAR,
    SummaryCounts,
    SummaryWriter,
    _top,
)
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.inventory_context import InventoryContext
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaRasterDataset,
    MetaVectorDataset,
)
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals #############
# ################################


@lru_cache
def _texts(language: str = "EN") -> dict:
    """Real localized strings, loaded once."""
    return TextsManager(locale_folder=Path("locale")).load_texts(language_code=language)


def _vector(**overrides) -> MetaVectorDataset:
    kwargs = dict(
        name="parcels",
        path=Path("data/parcels.shp"),
        parent_folder_name="data",
        dataset_type="flat_vector",
        format_gdal_long_name="ESRI Shapefile",
        feature_attributes=[AttributeField(name="id", data_type="Integer")],
        features_objects_count=100,
        geometry_type="Polygon",
        crs_name="RGF93 v1 / Lambert-93",
        crs_registry_code="2154",
        storage_size=2_000,
        processing_succeeded=True,
    )
    kwargs.update(overrides)
    return MetaVectorDataset(**kwargs)


def _geopackage() -> MetaDatabaseFlat:
    return MetaDatabaseFlat(
        name="network",
        path=Path("data/network.gpkg"),
        parent_folder_name="data",
        dataset_type="flat_database",
        format_gdal_long_name="GeoPackage",
        storage_size=5_000,
        layers=[
            _vector(
                name="roads", features_objects_count=7, geometry_type="Line String"
            ),
            _vector(
                name="nodes",
                features_objects_count=0,
                geometry_type="Point",
                processing_succeeded=False,
                processing_error_type="err_nobjet",
            ),
        ],
    )


def _table() -> MetaDatabaseTable:
    return MetaDatabaseTable(
        name="public.roads",
        dataset_type="sgbd_postgis",
        schema_name="public",
        format_gdal_long_name="PostgreSQL/PostGIS",
        features_objects_count=3,
        geometry_type="Line String",
        crs_name="WGS 84",
        crs_registry_code="4326",
    )


def _summary_rows(path: Path, language: str = "EN") -> dict:
    """Rows of the summary sheet, keyed by their first cell."""
    sheet = load_workbook(path)[_texts(language)["sheet_summary"]]
    return {row[0]: row[1:] for row in sheet.iter_rows(values_only=True) if row[0]}


def _write(tmp_path: Path, context: InventoryContext | None = None, **kwargs) -> Path:
    """A workbook of a shapefile, a GeoPackage of two layers and a table."""
    output = tmp_path / "inventory.xlsx"
    serializer = MetadatasetSerializerXlsx(
        localized_strings=_texts(kwargs.get("language", "EN")),
        output_path=output,
        context=context,
    )
    serializer.serialize_metadaset(_vector())
    serializer.serialize_metadaset(_geopackage())
    serializer.serialize_metadaset(_table())
    serializer.post_serializing()
    return output


# ############################################################################
# ########## Tests #############
# ################################


def test_summary_is_the_first_and_active_sheet(tmp_path):
    workbook = load_workbook(_write(tmp_path))

    assert workbook.sheetnames[0] == "Summary"
    assert workbook.active.title == "Summary"


def test_summary_is_translated(tmp_path):
    workbook = load_workbook(_write(tmp_path, language="FR"))

    assert workbook.sheetnames[0] == "Résumé"


def test_counts_by_kind_of_dataset(tmp_path):
    rows = _summary_rows(_write(tmp_path))

    # sheet, datasets, layers, features, size, warnings
    assert rows["Vector files"] == ("Vectors", 1, None, 100, 2_000, None)
    # a file of two layers, one empty
    assert rows["File databases"] == ("File databases", 1, 2, 7, 5_000, 1)
    # a table has no file, so no size
    assert rows["PostGIS tables"] == ("PostGIS", 1, None, 3, None, None)
    assert rows["Total"][1:] == (3, 2, 110, 7_000, 1)
    assert "Raster files" not in rows


def test_warnings_header_explained(tmp_path):
    output = _write(tmp_path)

    texts = _texts()
    sheet = load_workbook(output)[texts["sheet_summary"]]
    comments = {
        cell.value: cell.comment.text
        for row in sheet.iter_rows()
        for cell in row
        if cell.comment is not None
    }
    assert comments == {texts["sum_warnings"]: texts["sum_warnings_note"]}


def test_datasets_in_error_by_reason_with_an_action(tmp_path):
    rows = _summary_rows(_write(tmp_path))

    texts = _texts()
    assert rows[texts["err_reason"]] == (
        texts["sum_datasets"],
        texts["err_action"],
        *[None] * 4,
    )
    assert rows["No feature in this data."][:2] == (1, texts["fix_empty"])


def test_dataset_in_error_linked_to_its_row_and_folder(tmp_path):
    sheet = load_workbook(_write(tmp_path))["Summary"]
    (name,) = (cell for cell in sheet["A"] if cell.value == "network / nodes")

    assert name.hyperlink.location == "'File databases'!A3"
    folder = sheet.cell(name.row, 2)
    assert folder.value == _texts()["browse"]
    assert folder.hyperlink.target == Path("data").absolute().as_uri()
    assert sheet.cell(name.row, 3).value == "No feature in this data."
    (help_link,) = (c for c in sheet["A"] if c.value == _texts()["errors_help"])
    assert help_link.hyperlink.target == ERRORS_HELP_URL


def test_warnings_link_to_the_datasets_in_error(tmp_path):
    sheet = load_workbook(_write(tmp_path))["Summary"]
    (heading,) = (c for c in sheet["A"] if c.value == _texts()["summary_errors"])

    warnings = [cell for cell in sheet["G"] if cell.hyperlink is not None]
    assert [cell.value for cell in warnings] == [1]
    assert warnings[0].hyperlink.location == f"'Summary'!A{heading.row}"


def test_datasets_in_error_listed_up_to_a_maximum(tmp_path, monkeypatch):
    monkeypatch.setenv(MAX_ERRORS_ENV_VAR, "0")

    rows = _summary_rows(_write(tmp_path))

    assert "network / nodes" not in rows
    assert _texts()["errors_more"].format(1) in rows


def test_no_datasets_in_error_no_section(tmp_path):
    output = tmp_path / "inventory.xlsx"
    serializer = MetadatasetSerializerXlsx(
        localized_strings=_texts(), output_path=output
    )
    serializer.serialize_metadaset(_vector())
    serializer.post_serializing()

    assert _texts()["summary_errors"] not in _summary_rows(output)


def test_reason_of_an_error():
    writer = SummaryWriter(None, _texts(), {}, "0")

    assert writer.reason("err_corrupt") == "Corrupt file"
    assert writer.reason("4") == "GDAL: CPLE_OpenFailed"
    assert writer.reason("PermissionError") == "PermissionError"
    assert writer.reason(None) == _texts()["sum_unknown"]


@pytest.mark.parametrize("language", ["EN", "FR", "ES"])
def test_actions_and_errors_translated(language: str):
    texts = _texts(language)

    for key in (
        *ERROR_ACTIONS.values(),
        DEFAULT_ACTION,
        "summary_errors",
        "errors_help",
        "err_reason",
        "err_action",
        "err_message",
        "err_postgis_layer",
    ):
        assert texts.get(key), key
    assert "{}" in texts["errors_more"]


def test_kind_of_dataset_links_to_its_sheet(tmp_path):
    sheet = load_workbook(_write(tmp_path))["Summary"]
    links = {
        cell.value: cell.hyperlink.location
        for cell in sheet["B"]
        if cell.hyperlink is not None
    }

    assert links["Vectors"] == "'Vectors'!A1"
    assert links["File databases"] == "'File databases'!A1"


def test_distributions_count_the_layers(tmp_path):
    """A layer of a file database counts as a dataset."""
    rows = _summary_rows(_write(tmp_path))

    assert rows["GeoPackage"][0] == 2
    assert rows["ESRI Shapefile"][0] == 1
    assert rows["EPSG:2154 RGF93 v1 / Lambert-93"][0] == 3
    assert rows["EPSG:4326 WGS 84"][0] == 1
    assert rows["Line String"][0] == 2


def test_distributions_are_tables_with_a_chart(tmp_path):
    sheet = load_workbook(_write(tmp_path))["Summary"]

    # counts, datasets in error by reason and each of them, 3 distributions
    assert len(sheet.tables) == 6
    # charts aren't read back by openpyxl: counted in the archive
    with zipfile.ZipFile(tmp_path / "inventory.xlsx") as archive:
        charts = [name for name in archive.namelist() if "charts/chart" in name]
    assert len(charts) == 3


def test_context_of_the_inventory(tmp_path):
    context = InventoryContext(
        interface="dicogis-cli",
        input_folder=Path("/data/gis"),
        formats=["esri_shapefile", "geopackage"],
        pg_services=["gis"],
        pg_excluded_schemas=["tiger", "topology"],
        language="EN",
        started_at=datetime.now() - timedelta(seconds=75),
    )

    rows = _summary_rows(_write(tmp_path, context=context))

    assert "(dicogis-cli)" in rows["Generated by"][0]
    assert rows["Folder"][0] == str(Path("/data/gis"))
    assert rows["PostGIS services"][0] == "gis"
    assert rows["Ignored schemas"][0] == "tiger, topology"
    assert rows["Formats"][0] == "esri_shapefile, geopackage"
    assert rows["Duration"][0].startswith("1 min 1")
    assert "errors recorded" in rows["Options"][0]


def test_without_context_only_what_the_workbook_knows(tmp_path):
    rows = _summary_rows(_write(tmp_path))

    assert "Generated on" in rows
    assert "Options" in rows
    assert "Folder" not in rows
    assert "Duration" not in rows


def test_saved_twice_keeps_one_summary(tmp_path):
    """The CLI saves the workbook after the files, then after the tables."""
    output = tmp_path / "inventory.xlsx"
    serializer = MetadatasetSerializerXlsx(
        localized_strings=_texts(), output_path=output
    )
    serializer.serialize_metadaset(_vector())
    serializer.post_serializing()
    serializer.serialize_metadaset(_table())
    serializer.post_serializing()

    workbook = load_workbook(output)
    assert workbook.sheetnames.count("Summary") == 1
    assert _summary_rows(output)["Total"][1] == 2


def test_rasters_only(tmp_path):
    """Rasters have no features, no fields, no geometry: nothing told of them, and no
    note about the layers of file databases."""
    output = tmp_path / "inventory.xlsx"
    serializer = MetadatasetSerializerXlsx(
        localized_strings=_texts(),
        output_path=output,
        context=InventoryContext(interface="dicogis-cli"),
    )
    for name in ("dem", "ortho"):
        serializer.serialize_metadaset(
            MetaRasterDataset(
                name=name,
                path=Path(f"data/{name}.tif"),
                format_gdal_long_name="GeoTIFF",
                storage_size=1_000,
            )
        )
    serializer.post_serializing()

    rows = _summary_rows(output)
    sheet = load_workbook(output)["Summary"]

    # datasets, layers, features, size, warnings
    assert rows["Total"][1:6] == (2, None, None, 2_000, None)
    assert "By geometry type" not in rows
    assert "a layer of a file database counts as a dataset" not in [
        cell.value for cell in sheet["B"]
    ]
    # a run under a second: its end came before its start once the time rounded
    assert not rows["Duration"][0].startswith("-")


def test_long_distribution_sums_up_the_others():
    counter = SummaryCounts().formats
    for index in range(MAX_DISTRIBUTION_VALUES + 3):
        counter[f"format {index}"] += index + 1

    items = _top(counter, "Other")

    assert len(items) == MAX_DISTRIBUTION_VALUES
    assert items[-1][0] == "Other"
    assert sum(count for _, count in items) == sum(counter.values())
