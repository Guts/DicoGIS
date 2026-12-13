#! python3  # noqa E265

"""
Tests for the sheets of the attributes of the Excel workbook: a row per field of each
dataset, and the attribute dictionary, a row per field name.

Usage from the repo root folder:
    pytest tests/test_export_xlsx_attributes.py
"""

# standard library
from functools import lru_cache
from pathlib import Path

# 3rd party
import pytest
from openpyxl import load_workbook

# project
from dicogis.export.to_xlsx import (
    ATTRIBUTES_SHEET,
    DICTIONARY_SHEET,
    MetadatasetSerializerXlsx,
)
from dicogis.export.xlsx_attributes import AttributesCollector
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaDataset,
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


def _field(name: str, data_type: str = "String", length: int = 10) -> AttributeField:
    return AttributeField(name=name, data_type=data_type, length=length, precision=0)


def _vector(name: str, folder: str = "data", fields=None) -> MetaVectorDataset:
    return MetaVectorDataset(
        name=name,
        path=Path(folder, f"{name}.shp"),
        parent_folder_name=folder,
        dataset_type="flat_vector",
        format_gdal_long_name="ESRI Shapefile",
        feature_attributes=fields or [_field("id", "Integer", 9), _field("name")],
        processing_succeeded=True,
    )


def _rows(path: Path, title: str) -> list[dict]:
    """Rows of a sheet, keyed by their header."""
    rows = list(load_workbook(path)[title].iter_rows(values_only=True))
    return [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]


def _write(tmp_path: Path, *metadatasets: MetaDataset) -> Path:
    output = tmp_path / "inventory.xlsx"
    serializer = MetadatasetSerializerXlsx(
        localized_strings=_texts(), output_path=output, opt_raw_path=True
    )
    for metadataset in metadatasets:
        serializer.serialize_metadaset(metadataset)
    serializer.post_serializing()
    return output


# ############################################################################
# ########## Tests #############
# ################################


def test_dictionary_gathers_names_differing_by_their_case():
    collector = AttributesCollector()
    collector.add("vector", "roads", None, Path("a/roads.shp"), [_field("NAME")])
    collector.add("vector", "rivers", None, Path("a/rivers.shp"), [_field("name")])
    collector.add(
        "vector", "lakes", None, Path("a/lakes.shp"), [_field("name", length=50)]
    )
    collector.add(
        "vector", "lakes", None, Path("a/lakes.shp"), [_field("id", "Integer")]
    )

    entries = collector.dictionary()

    assert [entry.name for entry in entries] == ["name", "id"]
    assert entries[0].datasets_count == 3
    assert entries[0].lengths == "10-50"
    assert entries[0].datasets == "roads; rivers; lakes"


def test_dictionary_tells_the_types_with_their_counts_when_several():
    collector = AttributesCollector()
    for index, data_type in enumerate(("Integer", "Integer", "String")):
        collector.add("vector", f"d{index}", None, None, [_field("id", data_type)])

    entry = collector.dictionary()[0]

    assert entry.types == "Integer (2), String (1)"


def test_dictionary_counts_homonym_files_apart():
    """lines.shp in two folders: two datasets, one name."""
    collector = AttributesCollector()
    collector.add("vector", "lines", None, Path("roads/lines.shp"), [_field("id")])
    collector.add("vector", "lines", None, Path("rails/lines.shp"), [_field("id")])

    entry = collector.dictionary()[0]

    assert entry.datasets_count == 2
    assert entry.datasets == "lines"


def test_attributes_of_each_kind_of_dataset(tmp_path):
    geopackage = MetaDatabaseFlat(
        name="network",
        path=Path("data/network.gpkg"),
        dataset_type="flat_database",
        layers=[
            MetaVectorDataset(name="roads", feature_attributes=[_field("lanes")]),
        ],
    )
    table = MetaDatabaseTable(
        name="public.parcels",
        dataset_type="sgbd_postgis",
        feature_attributes=[_field("code")],
    )
    raster = MetaRasterDataset(name="dem", path=Path("data/dem.tif"))

    rows = _rows(
        _write(tmp_path, _vector("roads"), geopackage, table, raster), "Attributes"
    )

    assert [(row["Dataset"], row["Layer"], row["Field"]) for row in rows] == [
        ("roads", None, "id"),
        ("roads", None, "name"),
        ("network", "roads", "lanes"),
        ("public.parcels", None, "code"),
    ]
    assert rows[0]["Type"] == "Integer"
    assert rows[0]["Length"] == 9
    assert rows[0]["Path"] == str(Path("data/roads.shp"))
    assert rows[3]["Path"] is None


def test_alias_and_description_of_the_fields(tmp_path):
    described = AttributeField(
        name="insee",
        alias="Code INSEE",
        data_type="String",
        description="Code officiel géographique",
    )
    rows = _rows(
        _write(tmp_path, _vector("towns", fields=[described, _field("name")])),
        "Attributes",
    )

    assert (rows[0]["Alias"], rows[0]["Description (data)"]) == (
        "Code INSEE",
        "Code officiel géographique",
    )
    assert (rows[1]["Alias"], rows[1]["Description (data)"]) == (None, None)


def test_dictionary_sheet(tmp_path):
    output = _write(
        tmp_path, _vector("roads"), _vector("rivers", fields=[_field("NAME")])
    )

    rows = _rows(output, "Attribute dictionary")

    assert rows[0]["Field"] == "name"
    assert rows[0]["# datasets"] == 2
    assert rows[0]["Datasets"] == "roads; rivers"


def test_sheets_of_the_attributes_come_last_saved_twice(tmp_path):
    """The CLI saves after the files, then after the tables: the sheets of the
    attributes stay after the sheets of the datasets, once."""
    output = tmp_path / "inventory.xlsx"
    serializer = MetadatasetSerializerXlsx(
        localized_strings=_texts(), output_path=output
    )
    serializer.serialize_metadaset(_vector("roads"))
    serializer.post_serializing()
    serializer.serialize_metadaset(
        MetaDatabaseTable(
            name="public.parcels",
            dataset_type="sgbd_postgis",
            feature_attributes=[_field("code")],
        )
    )
    serializer.post_serializing()

    assert load_workbook(output).sheetnames == [
        "Summary",
        "Vectors",
        "PostGIS",
        "Attributes",
        "Attribute dictionary",
    ]
    assert len(_rows(output, "Attributes")) == 3


def test_no_field_no_sheet_of_the_attributes(tmp_path):
    output = _write(tmp_path, MetaRasterDataset(name="dem", path=Path("data/dem.tif")))

    assert "Attributes" not in load_workbook(output).sheetnames


@pytest.mark.parametrize("language", ["EN", "FR", "ES"])
@pytest.mark.parametrize("sheet", [ATTRIBUTES_SHEET, DICTIONARY_SHEET])
def test_headers_are_unique(language, sheet):
    """An Excel table needs unique headers, in every language."""
    _, columns = sheet
    headers = [_texts(language).get(column.key, column.key) for column in columns]

    assert len(set(headers)) == len(headers)
