#! python3  # noqa E265

"""
Tests for the Excel export: each value in the column of its header, with the number
format of its kind, warnings in the last column, a row per layer of a file database,
and the layout of the sheets (table, widths, printing).

Rows are read by header, never by column letter.

Usage from the repo root folder:
    pytest tests/test_export_xlsx.py
"""

# standard library
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

# 3rd party
import pytest
from openpyxl import load_workbook

# project
from dicogis.export.to_xlsx import (
    ATTRIBUTES_SHEET,
    CELL_MAX_LENGTH,
    CHANGES_SHEET,
    DATASET_MODEL,
    DICTIONARY_SHEET,
    SHEETS,
    TRACKING_STATUS,
    WARNING_STYLE,
    MetadatasetSerializerXlsx,
)
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.inventory_context import InventoryContext
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaDataset,
    MetaRasterDataset,
    MetaVectorDataset,
)
from dicogis.tracking.tracker import ChangedAspect, DatasetChange, TrackingStatus
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals #############
# ################################


@lru_cache
def _en_texts() -> dict:
    """Real EN localized strings, loaded once and shared across tests."""
    return TextsManager(locale_folder=Path("locale")).load_texts(language_code="EN")


def _serializer(**overrides) -> MetadatasetSerializerXlsx:
    kwargs = dict(localized_strings=_en_texts())
    kwargs.update(overrides)
    return MetadatasetSerializerXlsx(**kwargs)


def _row(serializer: MetadatasetSerializerXlsx, sheet_id: str, row_index: int) -> dict:
    """Cells of a row, keyed by the key of their column."""
    _, columns = SHEETS[sheet_id]
    sheet = serializer.sheets[sheet_id]
    return {
        column.key: sheet.cell(row=row_index, column=index)
        for index, column in enumerate(columns, start=1)
    }


def _vector(**overrides) -> MetaVectorDataset:
    kwargs = dict(
        name="parcels",
        path=Path("data/parcels.shp"),
        parent_folder_name="data",
        dataset_type="flat_vector",
        format_gdal_long_name="ESRI Shapefile",
        feature_attributes=[AttributeField(name="id", data_type="Integer")],
        features_objects_count=12345,
        geometry_type="Polygon",
        crs_name="RGF93 v1 / Lambert-93",
        crs_registry_code="2154",
        crs_type="srs_proj",
        bbox_wgs84=(3.1, 43.2, 3.9, 43.8),
        storage_date_updated=datetime(2024, 5, 1, 10, 30, tzinfo=timezone.utc),
        storage_size=2_500_000,
        files_dependencies=[Path("data/parcels.dbf"), Path("data/parcels.shx")],
        processing_succeeded=True,
    )
    kwargs.update(overrides)
    return MetaVectorDataset(**kwargs)


# ############################################################################
# ########## Tests #############
# ################################


def test_sheets_created_with_translated_headers():
    serializer = _serializer()

    serializer.pre_serializing(has_vector=True, has_sgbd=True)
    serializer.pre_serializing(has_vector=True)

    assert list(serializer.sheets) == ["vector", "sgbd"]
    assert serializer.workbook.sheetnames == ["Vectors", "PostGIS"]
    headers = [cell.value for cell in serializer.sheets["vector"][1]]
    assert headers[:3] == ["Filename", "Path", "Folder"]
    assert "West (WGS84)" in headers
    assert serializer.sheets["sgbd"]["A1"].value == "Table"


@pytest.mark.parametrize("sheet_id", SHEETS)
def test_headers_are_unique(sheet_id):
    """An Excel table needs unique headers."""
    serializer = _serializer()
    headers = [cell.value for cell in serializer.get_sheet(sheet_id)[1]]

    assert len(set(headers)) == len(headers)


def test_vector_values_in_their_columns():
    serializer = _serializer()

    row_index = serializer.serialize_metadaset(_vector())

    row = _row(serializer, "vector", row_index)
    assert row["nomfic"].value == "parcels"
    assert row["theme"].value == "data"
    assert row["num_objets"].value == 12345
    assert row["num_objets"].number_format == "#,##0"
    assert row["geometrie"].value == "Polygon"
    assert row["codepsg"].value == "EPSG:2154"
    assert row["srs_type"].value == "Projected"
    assert [row[key].value for key in ("bbox_west", "bbox_north")] == [3.1, 43.8]
    assert row["bbox_west"].number_format == "0.0000"
    assert row["format"].value == "ESRI Shapefile"
    assert row["li_chps"].value.startswith("id (")
    assert row["gdal_warn"].value is None


def test_dates_without_time_zone_nor_time():
    serializer = _serializer()

    row = _row(serializer, "vector", serializer.serialize_metadaset(_vector()))

    assert row["date_actu"].value == datetime(2024, 5, 1, 10, 30)
    assert row["date_actu"].number_format == "yyyy-mm-dd"
    assert row["date_crea"].value is None


@pytest.mark.parametrize(
    ("prettify", "expected"),
    [
        (True, '[<1000000]0.0," KB";[<1000000000]0.0,," MB";0.0,,," GB"'),
        (False, "#,##0"),
    ],
)
def test_size_is_a_number_in_units_or_bytes(prettify, expected):
    serializer = _serializer(opt_size_prettify=prettify)

    row = _row(serializer, "vector", serializer.serialize_metadaset(_vector()))

    assert row["tot_size"].value == 2_500_000
    assert row["tot_size"].number_format == expected


def test_size_units_translated():
    texts = TextsManager(locale_folder=Path("locale")).load_texts(language_code="FR")
    serializer = _serializer(localized_strings=texts)

    assert '" Mo"' in serializer.size_number_format


def test_path_as_link_to_the_folder_or_as_text():
    linked = _serializer()
    raw = _serializer(opt_raw_path=True)

    link = _row(linked, "vector", linked.serialize_metadaset(_vector()))["path"]
    text = _row(raw, "vector", raw.serialize_metadaset(_vector()))["path"]

    assert link.value.startswith('=HYPERLINK("')
    assert str(Path("data").resolve()) in link.value
    assert text.value == str(Path("data/parcels.shp"))


def test_unknown_crs_markers_not_shown():
    serializer = _serializer()
    metadataset = _vector(
        crs_name="srs_undefined",
        crs_registry="srs_undefined",
        crs_registry_code="srs_no_epsg",
        crs_type="srs_nr",
        bbox_wgs84=None,
    )

    row = _row(serializer, "vector", serializer.serialize_metadaset(metadataset))

    assert row["srs"].value == "Not specified"
    assert row["srs_type"].value == "Not specified"
    assert row["codepsg"].value is None
    assert row["bbox_west"].value is None


def test_warning_in_the_last_column_without_erasing_values():
    """Regression: the message replaced the folder (C), on every sheet."""
    serializer = _serializer()
    metadataset = _vector(
        processing_succeeded=False,
        processing_error_type="1",
        processing_error_msg="could not open dataset",
    )

    row = _row(serializer, "vector", serializer.serialize_metadaset(metadataset))

    assert row["theme"].value == "data"
    assert row["gdal_warn"].value == "1: could not open dataset"
    assert row["nomfic"].style == WARNING_STYLE
    assert row["gdal_warn"].style == WARNING_STYLE


def test_warning_translated_when_its_type_is_a_key():
    serializer = _serializer()
    metadataset = _vector(
        processing_succeeded=False, processing_error_type="err_nobjet"
    )

    row = _row(serializer, "vector", serializer.serialize_metadaset(metadataset))

    assert row["gdal_warn"].value == _en_texts()["err_nobjet"].strip()


def test_translated_warning_keeps_the_message_of_gdal():
    """A file GDAL can't open: the translated type, then what GDAL said."""
    serializer = _serializer()
    metadataset = _vector(
        processing_succeeded=False,
        processing_error_type="err_corrupt",
        processing_error_msg="not recognized as being in a supported file format",
    )

    row = _row(serializer, "vector", serializer.serialize_metadaset(metadataset))

    assert row["gdal_warn"].value == (
        f"{_en_texts()['err_corrupt'].strip()}: "
        "not recognized as being in a supported file format"
    )


def test_text_gdal_could_not_decode_is_saved(tmp_path):
    """A field name of a MapInfo table in Latin-1, a surrogate in Python: repaired,
    or the workbook fails to save."""
    output = tmp_path / "inventory.xlsx"
    serializer = _serializer(output_path=output)
    metadataset = _vector(
        feature_attributes=[AttributeField(name="D\udce9signation", data_type="String")]
    )

    row = _row(serializer, "vector", serializer.serialize_metadaset(metadataset))
    serializer.post_serializing()

    assert row["li_chps"].value.startswith("D\u00e9signation")
    assert output.is_file()


def test_cad_dataset_in_its_sheet():
    serializer = _serializer()

    serializer.serialize_metadaset(_vector(dataset_type="flat_cad"))

    assert list(serializer.sheets) == ["cad"]


def test_raster_values_in_their_columns():
    serializer = _serializer()
    metadataset = MetaRasterDataset(
        name="dem",
        path=Path("data/dem.tif"),
        dataset_type="flat_raster",
        rows_count=240,
        columns_count=360,
        pixel_width=0.017,
        bands_count=1,
        crs_registry_code="4326",
        storage_size=86854,
    )

    row = _row(serializer, "raster", serializer.serialize_metadaset(metadataset))

    assert (row["size_Y"].value, row["size_X"].value) == (240, 360)
    assert row["pixel_w"].value == 0.017
    assert row["num_bands"].value == 1
    assert row["codepsg"].value == "EPSG:4326"
    assert row["tot_size"].value == 86854


def test_file_database_a_row_per_layer_repeating_the_file():
    serializer = _serializer()
    metadataset = MetaDatabaseFlat(
        name="network",
        path=Path("data/network.gpkg"),
        parent_folder_name="data",
        dataset_type="flat_database",
        format_gdal_long_name="GeoPackage",
        storage_size=231553,
        layers=[
            _vector(name="roads", features_objects_count=7),
            _vector(
                name="nodes",
                features_objects_count=0,
                processing_succeeded=False,
                processing_error_type="err_nobjet",
            ),
        ],
    )

    last_row = serializer.serialize_metadaset(metadataset)

    first, second = (_row(serializer, "filedb", index) for index in (2, last_row))
    assert last_row == 3
    for row, layer in ((first, "roads"), (second, "nodes")):
        assert row["nomfic"].value == "network"
        assert row["format"].value == "GeoPackage"
        assert row["tot_size"].value == 231553
        assert row["feats_class"].value == layer
    assert first["gdal_warn"].value is None
    assert second["gdal_warn"].value == _en_texts()["err_nobjet"].strip()


def test_file_database_without_layers_makes_a_row():
    serializer = _serializer()
    metadataset = MetaDatabaseFlat(
        name="broken",
        path=Path("data/broken.gdb"),
        dataset_type="flat_database_esri",
        processing_succeeded=False,
        processing_error_type="1",
        processing_error_msg="unreadable",
    )

    row = _row(serializer, "filedb", serializer.serialize_metadaset(metadataset))

    assert row["nomfic"].value == "broken"
    assert row["gdal_warn"].value == "1: unreadable"


def test_postgis_table_values_in_their_columns():
    serializer = _serializer()
    metadataset = MetaDatabaseTable(
        name="public.roads",
        dataset_type="sgbd_postgis",
        schema_name="public",
        description="Road network",
        feature_attributes=[AttributeField(name="id", data_type="Integer")],
        features_objects_count=7,
        geometry_type="LineString",
        crs_registry_code="2154",
        processing_succeeded=False,
        processing_error_type="err_nobjet",
    )

    row = _row(serializer, "sgbd", serializer.serialize_metadaset(metadataset))

    assert row["table_name"].value == "public.roads"
    assert row["schema"].value == "public"
    assert row["description"].value == "Road network"
    assert row["codepsg"].value == "EPSG:2154"
    assert row["gdal_err"].value == _en_texts()["err_nobjet"].strip()
    assert row["conn_chain"].style != "Hyperlink"


def test_long_or_illegal_text_kept_writable():
    """A text over 32,767 characters, or with a control character (a PostgreSQL
    comment...), made a workbook Excel can't open, or crashed openpyxl."""
    serializer = _serializer()
    metadataset = MetaDatabaseTable(
        name="public.wide",
        dataset_type="sgbd_postgis",
        description="a\x0bcomment",
        feature_attributes=[
            AttributeField(name=f"field_{index}", data_type="String", length=255)
            for index in range(2000)
        ],
    )

    row = _row(serializer, "sgbd", serializer.serialize_metadaset(metadataset))

    assert row["description"].value == "acomment"
    assert len(row["li_chps"].value) == CELL_MAX_LENGTH
    assert row["li_chps"].value.endswith("…")


def test_unknown_dataset_writes_nothing():
    serializer = _serializer()

    assert serializer.serialize_metadaset(MetaDataset(name="mystery")) is None
    assert serializer.sheets == {}


def _notes() -> set[str]:
    """Keys of the comments explaining a header, in every sheet."""
    sheets = [*SHEETS.values(), ATTRIBUTES_SHEET, DICTIONARY_SHEET, CHANGES_SHEET]
    columns = [column for _, sheet_columns in sheets for column in sheet_columns]
    return {column.note for column in (*columns, DATASET_MODEL) if column.note}


@pytest.mark.parametrize("language", ["EN", "FR", "ES"])
def test_header_notes_translated(language: str):
    texts = TextsManager(locale_folder=Path("locale")).load_texts(
        language_code=language
    )

    for key in (*_notes(), "sum_warnings_note"):
        assert texts.get(key), key


def test_headers_explained_by_a_comment():
    sheet = _tracked_serializer().get_sheet("vector")

    comments = {
        cell.value: cell.comment.text for cell in sheet[1] if cell.comment is not None
    }
    texts = _en_texts()
    assert comments[texts["tracking_status"]] == texts["tracking_status_note"]
    assert comments[texts["codepsg"]] == texts["codepsg_note"]
    assert comments[texts["bbox_west"]] == texts["bbox_note"]
    assert texts["nomfic"] not in comments


def test_saved_workbook_layout(tmp_path: Path):
    serializer = _serializer(output_path=tmp_path / "inventory.xlsx")
    serializer.pre_serializing(has_vector=True, has_raster=True)
    serializer.serialize_metadaset(_vector(name="a_rather_long_dataset_name"))

    serializer.post_serializing()

    workbook = load_workbook(tmp_path / "inventory.xlsx")
    assert workbook.properties.creator.startswith("DicoGIS")
    assert workbook.properties.title == _en_texts()["workbook_title"]
    vectors = workbook["Vectors"]
    _, columns = SHEETS["vector"]
    assert vectors.tables["DicoGIS_vector"].ref == f"A1:T{vectors.max_row}"
    assert vectors.freeze_panes == "B2"
    assert vectors.sheet_properties.pageSetUpPr.fitToPage is True
    assert vectors.page_setup.fitToWidth == 1
    assert str(vectors.page_setup.paperSize) == vectors.PAPERSIZE_A4
    # a sheet without rows still makes a valid table, of an empty row
    assert workbook["Rasters"].tables["DicoGIS_raster"].ref.endswith("2")
    # headers whole; values up to the maximal width of their column
    for index, column in enumerate(columns, start=1):
        header = vectors.cell(1, index)
        width = vectors.column_dimensions[header.column_letter].width
        assert width >= len(header.value) + 4
        assert width <= max(column.max_width, len(header.value) + 4)


# ############################################################################
# ########## Tracking #############
# ################################


def _tracked_serializer(**overrides) -> MetadatasetSerializerXlsx:
    return _serializer(
        context=InventoryContext(interface="test", opt_tracking=True), **overrides
    )


def _headers(sheet) -> list:
    return [cell.value for cell in sheet[1]]


def test_status_column_only_when_tracked():
    untracked, tracked = _serializer(), _tracked_serializer()

    assert TRACKING_STATUS not in untracked.columns_of("vector")
    assert tracked.columns_of("vector")[1] is TRACKING_STATUS
    assert _headers(tracked.get_sheet("vector"))[:3] == [
        "Filename",
        "Since last inventory",
        "Path",
    ]
    # the warnings stay in the last column
    assert tracked.columns_of("sgbd")[-1].key == "gdal_err"


def test_status_written_in_the_row_of_each_dataset():
    serializer = _tracked_serializer()
    dataset = _vector(path=Path("data/parcels.shp").absolute())
    database = MetaDatabaseFlat(
        name="network",
        path=Path("data/network.gpkg").absolute(),
        dataset_type="flat_database",
        layers=[_vector(name="roads"), _vector(name="nodes")],
    )
    vector_row = serializer.serialize_metadaset(dataset)
    serializer.serialize_metadaset(database)

    serializer.write_tracking(
        [
            DatasetChange(dataset.stable_location, TrackingStatus.MODIFIED),
            DatasetChange(database.stable_location, TrackingStatus.TOUCHED),
            DatasetChange(
                database.layer_location(database.layers[1]), TrackingStatus.NEW
            ),
            DatasetChange("/data/old.shp", TrackingStatus.GONE),
        ]
    )

    vectors, databases = serializer.sheets["vector"], serializer.sheets["filedb"]
    assert vectors.cell(row=vector_row, column=2).value == "modified"
    # a row per layer: the status of the layer, not of the database
    assert databases.cell(row=2, column=2).value is None
    assert databases.cell(row=3, column=2).value == "new"


def test_untracked_workbook_keeps_its_columns():
    serializer = _serializer()
    dataset = _vector(path=Path("data/parcels.shp").absolute())
    row_index = serializer.serialize_metadaset(dataset)

    serializer.write_tracking(
        [DatasetChange(dataset.stable_location, TrackingStatus.MODIFIED)]
    )

    assert _row(serializer, "vector", row_index)["path"].value is not None
    assert "modified" not in [
        cell.value for cell in serializer.sheets["vector"][row_index]
    ]


def test_changes_sheet_lists_every_status_but_unchanged(tmp_path: Path):
    serializer = _tracked_serializer(output_path=tmp_path / "inventory.xlsx")
    serializer.pre_serializing(has_vector=True)
    serializer.write_tracking(
        [
            DatasetChange("/data/a.shp", TrackingStatus.UNCHANGED),
            DatasetChange("/data/b.shp", TrackingStatus.MOVED, "/old/b.shp"),
            DatasetChange("/data/c.shp", TrackingStatus.GONE),
        ]
    )

    serializer.post_serializing()
    # saved again, by a second scan: written once
    serializer.write_tracking([DatasetChange("/data/d.shp", TrackingStatus.NEW)])
    serializer.post_serializing()

    workbook = load_workbook(tmp_path / "inventory.xlsx")
    assert workbook.sheetnames.count("Changes") == 1
    rows = [[cell.value for cell in row] for row in workbook["Changes"].iter_rows()]
    assert [[row[0], row[1], row[4], row[5]] for row in rows] == [
        ["Since last inventory", "Dataset", "Location", "Moved from"],
        ["moved", "b.shp", "/data/b.shp", "/old/b.shp"],
        ["new", "d.shp", "/data/d.shp", None],
        ["gone", "c.shp", "/data/c.shp", None],
    ]


def test_changes_sheet_tells_what_changed_and_when(tmp_path: Path):
    serializer = _tracked_serializer(output_path=tmp_path / "inventory.xlsx")
    dataset = _vector(path=Path("data/parcels.shp").absolute())
    row_index = serializer.serialize_metadaset(dataset)
    serializer.write_tracking(
        [
            DatasetChange(
                dataset.stable_location,
                TrackingStatus.MODIFIED,
                changed=(ChangedAspect.FIELDS, ChangedAspect.FEATURES_COUNT),
                features_count=(4, 3),
                compared_to="2026-12-01T08:30:00+00:00",
            ),
            DatasetChange("/data/gpkg.gpkg#roads", TrackingStatus.NEW),
        ]
    )

    serializer.post_serializing()

    sheet = load_workbook(tmp_path / "inventory.xlsx")["Changes"]
    modified, new = sheet[2], sheet[3]
    assert modified[1].value == "parcels.shp"
    assert modified[1].hyperlink.location == f"'Vectors'!A{row_index}"
    assert modified[2].value == "fields, objects: 3 → 4"
    expected = datetime(2026, 12, 1, 8, 30, tzinfo=timezone.utc).astimezone()
    assert modified[3].value == expected.replace(tzinfo=None)
    assert modified[3].number_format == "yyyy-mm-dd hh:mm"
    assert new[1].value == "gpkg.gpkg / roads"
    assert new[1].hyperlink is None
    assert new[3].value == "first scan"


def test_summary_counts_the_statuses(tmp_path: Path):
    serializer = _tracked_serializer(output_path=tmp_path / "inventory.xlsx")
    serializer.write_tracking(
        [
            DatasetChange("/data/a.shp", TrackingStatus.UNCHANGED),
            DatasetChange("/data/b.shp", TrackingStatus.UNCHANGED),
            DatasetChange("/data/c.shp", TrackingStatus.MODIFIED),
        ]
    )

    assert serializer.tracking_summary() == [("modified", 1), ("unchanged", 2)]
    serializer.post_serializing()
    values = [
        cell.value
        for row in load_workbook(tmp_path / "inventory.xlsx")["Summary"]
        for cell in row
    ]
    assert "Since last inventory" in values


def test_no_changes_sheet_without_changes(tmp_path: Path):
    serializer = _tracked_serializer(output_path=tmp_path / "inventory.xlsx")
    serializer.pre_serializing(has_vector=True)
    serializer.write_tracking([DatasetChange("/data/a.shp", TrackingStatus.UNCHANGED)])

    serializer.post_serializing()

    assert "Changes" not in load_workbook(tmp_path / "inventory.xlsx").sheetnames


@pytest.mark.parametrize("status", TrackingStatus)
def test_status_labels_translated(status):
    for language in ("EN", "FR", "ES"):
        texts = TextsManager(locale_folder=Path("locale")).load_texts(language)
        assert texts.get(f"tracking_{status.value}")


@pytest.mark.parametrize("language", ["EN", "FR", "ES"])
def test_changes_strings_translated(language: str):
    texts = TextsManager(locale_folder=Path("locale")).load_texts(
        language_code=language
    )

    for key in (
        "tracking_details",
        "tracking_compared_to",
        "tracking_first_scan",
        "by_tracking_status",
        *(f"tracking_{aspect.value}" for aspect in ChangedAspect),
    ):
        assert texts.get(key), key
    assert "{before}" in texts["tracking_features_count"]
