#! python3  # noqa: E265


"""
Tests for the PostgreSQL schemas ignored by ReadPostGIS, without a database.

Usage from the repo root folder:
    pytest tests/test_georeader_postgis_schemas.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# 3rd party
import pytest


pytest.importorskip("osgeo", reason="GDAL (gdal extra) required")

from osgeo import ogr  # noqa: E402

# project
from dicogis.georeaders.read_postgis import ReadPostGIS, schema_of  # noqa: E402
from dicogis.listing.geodata_listing import parse_schemas  # noqa: E402


# ##############################################################################
# ########## Fixtures ##############
# ##################################


def _reader(excluded_schemas) -> ReadPostGIS:
    """A reader whose connection is an in-memory datasource standing for a database
    with tables in several schemas, public included."""
    datasource = ogr.GetDriverByName("Memory").CreateDataSource("fake_database")
    for name in (
        "tiger.county",
        "tiger_data.ma_county",
        "topology.topology_layer",
        "cadastre.parcels",
        "roads",  # GDAL names the tables of the public schema without it
    ):
        datasource.CreateLayer(name, geom_type=ogr.wkbPoint)
    reader = ReadPostGIS(service="fake", excluded_schemas=excluded_schemas)
    reader.conn = datasource
    return reader


# ##############################################################################
# ########## Tests ##################
# ##################################


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (None, ()),
        ("", ()),
        ("tiger, topology", ("tiger", "topology")),
        ("tiger,topology ,, tiger", ("tiger", "topology")),
        # an environment variable split by the CLI on spaces, commas inside
        (["tiger", "tiger_data,topology"], ("tiger", "tiger_data", "topology")),
    ],
)
def test_parse_schemas(values, expected):
    assert parse_schemas(values) == expected


def test_schema_of():
    assert schema_of("cadastre.parcels") == "cadastre"
    assert schema_of("roads") == "public"


def test_layers_without_the_ignored_schemas():
    reader = _reader("tiger, tiger_data,topology")

    assert [layer.GetName() for layer in reader.layers()] == [
        "cadastre.parcels",
        "roads",
    ]


def test_every_layer_without_ignored_schema():
    assert len(_reader(None).layers()) == 5


def test_public_schema_can_be_ignored():
    reader = _reader("public")

    assert "roads" not in [layer.GetName() for layer in reader.layers()]
