#! python3  # noqa: E265


"""
Tests for ReadPostGIS.infos_dataset() on in-memory OGR layers, without a database:
each table judged on its own, whatever the tables read before.

Usage from the repo root folder:
    pytest tests/test_georeader_postgis_layers.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
from unittest.mock import MagicMock

# 3rd party
import pytest


pytest.importorskip("osgeo", reason="GDAL (gdal extra) required")

from osgeo import gdal, ogr, osr  # noqa: E402

# project
from dicogis.georeaders.read_postgis import ReadPostGIS  # noqa: E402


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def reader() -> ReadPostGIS:
    """A reader whose connection is an in-memory datasource standing for a database:
    an empty table, a table with objects, a table of the public schema."""
    driver = ogr.GetDriverByName("Memory")
    datasource = driver.CreateDataSource("fake_database")
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    for name, count in (
        ("scenarios.empty_points", 0),
        ("scenarios.points", 2),
        ("public_points", 1),
    ):
        layer = datasource.CreateLayer(name, srs=srs, geom_type=ogr.wkbPoint)
        layer.CreateField(ogr.FieldDefn("label", ogr.OFTString))
        for index in range(count):
            feature = ogr.Feature(layer.GetLayerDefn())
            feature.SetField("label", f"point {index}")
            feature.SetGeometry(ogr.CreateGeometryFromWkt(f"POINT ({index} 43)"))
            layer.CreateFeature(feature)

    pg_reader = ReadPostGIS(service="fake", localized_strings={"err_nobjet": "Empty."})
    pg_reader.conn = datasource
    # what get_connection() and the first table would have queried
    pg_reader.db_connection.sgbd_schemas = {"scenarios", "public"}
    pg_reader.db_connection.sgbd_version = "fake"
    pg_reader._relations_comments = {
        "scenarios.points": "Points.",
        "public.public_points": "Points of the public schema.",
    }
    return pg_reader


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_empty_table_doesnt_fail_the_next_ones(reader: ReadPostGIS):
    """Regression: an alert counter shared by every table flagged all the tables
    read after an empty one as failed, with an empty message."""
    empty = reader.infos_dataset(reader.conn.GetLayerByName("scenarios.empty_points"))
    points = reader.infos_dataset(reader.conn.GetLayerByName("scenarios.points"))

    assert empty.processing_succeeded is False
    assert empty.processing_error_type == "err_nobjet"
    assert empty.processing_error_msg == "Empty."
    assert points.processing_succeeded is True
    assert points.processing_error_type == ""
    assert points.features_objects_count == 2


def test_empty_table_keeps_its_structure(reader: ReadPostGIS):
    empty = reader.infos_dataset(reader.conn.GetLayerByName("scenarios.empty_points"))

    assert empty.geometry_type == "Point"
    assert empty.crs_registry_code == "4326"
    assert [attribute.name for attribute in empty.feature_attributes] == ["label"]
    assert empty.bbox is None


def test_gdal_message_of_a_previous_table_isnt_blamed(reader: ReadPostGIS):
    reader.gdal_err.handler(gdal.CE_Failure, 1, "error of the previous table")

    points = reader.infos_dataset(reader.conn.GetLayerByName("scenarios.points"))

    assert points.processing_succeeded is True
    assert points.processing_error_msg == ""


def test_schema_and_comment(reader: ReadPostGIS):
    points = reader.infos_dataset(reader.conn.GetLayerByName("scenarios.points"))
    public_points = reader.infos_dataset(reader.conn.GetLayerByName("public_points"))

    assert (points.schema_name, points.description) == ("scenarios", "Points.")
    # GDAL names the tables of the public schema without it
    assert (public_points.schema_name, public_points.description) == (
        "public",
        "Points of the public schema.",
    )


def test_table_that_cant_be_read(reader: ReadPostGIS):
    layer = MagicMock(spec=ogr.Layer)
    layer.GetName.return_value = "scenarios.secret"
    layer.GetFeatureCount.side_effect = RuntimeError(
        "ERROR: permission denied for table secret\ndetails"
    )

    secret = reader.infos_dataset(layer)
    points = reader.infos_dataset(reader.conn.GetLayerByName("scenarios.points"))

    assert secret.processing_succeeded is False
    assert secret.processing_error_msg == "ERROR: permission denied for table secret"
    assert points.processing_succeeded is True


def test_not_a_layer(reader: ReadPostGIS):
    metadataset = reader.infos_dataset(None)

    assert metadataset.processing_succeeded is False
    assert "Not a OGR layer" in metadataset.processing_error_msg
