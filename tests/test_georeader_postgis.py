#! python3

"""
Tests of the PostGIS reader against a database (tests/container), with the gisdata
shapefiles and the scenarios of tests/fixtures/database/scenarios.sql: one relation
per case a reader must handle (empty table, no SRID, views...).

Usage from the repo root folder:

    PGSERVICEFILE=./tests/fixtures/database/pg_service.conf pytest tests/test_georeader_postgis.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import unittest
from collections.abc import Iterator
from os import environ, unsetenv
from pathlib import Path

# 3rd party
import pytest
from openpyxl import load_workbook
from osgeo import gdal
from typer.testing import CliRunner

# package
from dicogis.cli.main import dicogis_cli
from dicogis.georeaders.read_postgis import ReadPostGIS
from dicogis.models.metadataset import MetaDatabaseTable, MetaDataset


# #############################################################################
# ########## Globals ###############
# ##################################

PG_SERVICE = "dicogis_test"
PG_SERVICE_FILE = Path("tests/fixtures/database/pg_service.conf")
SCENARIOS_SQL = Path("tests/fixtures/database/scenarios.sql")
SCENARIOS = "dicogis_scenarios"
CLEAN_SCENARIOS_SQL = (
    "DROP SCHEMA IF EXISTS dicogis_scenarios CASCADE;"
    "DROP TABLE IF EXISTS public.scenario_public_points;"
    "DELETE FROM spatial_ref_sys WHERE srid = 990001;"
)

# table -> (read without error, objects, geometry type, schema)
EXPECTED_SCENARIOS: dict[str, tuple[bool, int, str, str]] = {
    f"{SCENARIOS}.empty_points": (False, 0, "Point", SCENARIOS),
    f"{SCENARIOS}.points_4326": (True, 3, "Point", SCENARIOS),
    f"{SCENARIOS}.lines_2154": (True, 1, "Line String", SCENARIOS),
    f"{SCENARIOS}.polygons_no_srid": (True, 1, "Polygon", SCENARIOS),
    f"{SCENARIOS}.points_custom_srid": (True, 1, "Point", SCENARIOS),
    f"{SCENARIOS}.points_3d": (True, 1, "3D Point", SCENARIOS),
    f"{SCENARIOS}.curves": (True, 1, "Curve Polygon", SCENARIOS),
    f"{SCENARIOS}.two_geometries": (True, 1, "Point", SCENARIOS),
    f"{SCENARIOS}.Réseau Routier": (True, 1, "Line String", SCENARIOS),
    f"{SCENARIOS}.v_active_points": (True, 2, "Point", SCENARIOS),
    f"{SCENARIOS}.mv_big_points": (True, 3, "Point", SCENARIOS),
    f"{SCENARIOS}.generated_points": (True, 5000, "Point", SCENARIOS),
    # GDAL names the tables of the public schema without it
    "scenario_public_points": (True, 1, "Point", "public"),
}


# #############################################################################
# ########## Classes ###############
# ##################################


class TestGeoReaderPostgis(unittest.TestCase):
    """Test info extractor for PostGIS datasets."""

    @classmethod
    def setUpClass(cls):
        # fixtures
        cls.pg_connection_string = "PG:service=dicogis_test"
        cls.fixture_pgservice_conf = Path("tests/fixtures/database/pg_service.conf")
        cls.fixture_good_vector = Path("tests/fixtures/gisdata/data/good/vector/")
        assert cls.fixture_pgservice_conf.exists(), (
            "The required fixture pg_service.conf file is missing: "
            f"{cls.fixture_pgservice_conf}"
        )
        cls.textos = {
            "srs_comp": "Compound",
            "srs_geoc": "Geocentric",
            "srs_geog": "Geographic",
            "srs_loca": "Local",
            "srs_proj": "Projected",
            "srs_vert": "Vertical",
            "geom_point": "Point",
            "geom_ligne": "Line",
            "geom_polyg": "Polygon",
        }
        # check connection
        environ["PGSERVICEFILE"] = f"{cls.fixture_pgservice_conf.resolve()}"
        pg_conn: gdal.Dataset = gdal.OpenEx(
            "PG:service=dicogis_test",
            gdal.OF_VECTOR | gdal.OF_UPDATE | gdal.OF_VERBOSE_ERROR,
        )

        pg_conn.ExecuteSQL("CREATE SCHEMA IF NOT EXISTS dicogis_unittests;")

        cls.commented_table_comment = "A table with a comment for tests purposes."
        cls.commented_table_name = None

        # load shapefiles to PostGIS
        gdal.SetConfigOption("PG_USE_COPY", "YES")
        for shapefile in cls.fixture_good_vector.glob("**/*.shp"):
            print(f"Loading {shapefile} into tests database.")
            # Open the Shapefile
            src_shp: gdal.Dataset = gdal.OpenEx(
                f"{shapefile.resolve()}", gdal.OF_READONLY | gdal.OF_VECTOR
            )
            if src_shp is None:
                print(f"Failed to open {shapefile}.")
                continue
            # Options for VectorTranslate
            options = gdal.VectorTranslateOptions(
                accessMode="overwrite",
                format="PostgreSQL",
                layerName=f"dicogis_unittests.{shapefile.stem}",
                skipFailures=True,
            )

            # Load the Shapefile into the PostGIS database
            gdal.VectorTranslate(
                destNameOrDestDS=cls.pg_connection_string,
                srcDS=src_shp,
                options=options,
            )

            if cls.commented_table_name is None:
                cls.commented_table_name = f"dicogis_unittests.{shapefile.stem}"

        # set a comment on one table, to test comment retrieval
        if cls.commented_table_name is not None:
            pg_conn.ExecuteSQL(
                f"COMMENT ON TABLE {cls.commented_table_name} IS "
                f"'{cls.commented_table_comment}';"
            )

    @classmethod
    def tearDownClass(cls) -> None:
        """Executed just before the test module is shutdown."""
        # clean up database
        pg_conn = gdal.OpenEx(
            "PG:service=dicogis_test",
            gdal.OF_VECTOR | gdal.OF_UPDATE | gdal.OF_VERBOSE_ERROR,
        )

        pg_conn.ExecuteSQL("DROP SCHEMA IF EXISTS dicogis_unittests CASCADE;")
        # rm custom environment variable
        unsetenv("PGSERVICEFILE")

    # -- TESTS --

    def test_postgis_reader(self):
        """Test PostGIS Georeader."""
        pg_reader = ReadPostGIS(service="dicogis_test")
        pg_reader.get_connection()
        # its transaction would lock the tables dropped afterwards, failure included
        self.addCleanup(pg_reader.close)
        self.assertIsInstance(pg_reader.get_postgis_version(), str)
        pg_schemas = pg_reader.get_schemas()
        self.assertIsInstance(pg_schemas, set, type(pg_schemas))
        self.assertIn("dicogis_unittests", pg_schemas)

        print(
            f"{pg_reader.conn.GetLayerCount()} tables found in "
            f"{pg_reader.conn.GetDescription()}."
        )

        # parse layers: every table of the database, the empty ones of the tiger
        # schema of the PostGIS image included, read before the loaded ones
        loaded_tables = 0
        for idx_layer in range(pg_reader.conn.GetLayerCount()):
            layer = pg_reader.conn.GetLayerByIndex(idx_layer)
            metadaset = pg_reader.infos_dataset(layer=layer)
            self.assertIsInstance(metadaset, MetaDatabaseTable)
            self.assertIsInstance(metadaset, MetaDataset)
            if metadaset.name.startswith("dicogis_unittests."):
                loaded_tables += 1
                # the shapefiles loaded aren't empty: read without error
                self.assertTrue(metadaset.processing_succeeded, metadaset.name)
                self.assertGreater(metadaset.features_objects_count, 0)
                self.assertEqual(metadaset.schema_name, "dicogis_unittests")
        self.assertGreater(loaded_tables, 0)

    def test_postgis_reader_relation_comment(self):
        """Test that a PostgreSQL relation's comment (COMMENT ON TABLE) is retrieved
        and stored into the metadataset description."""
        pg_reader = ReadPostGIS(service="dicogis_test")
        pg_reader.get_connection()
        # its transaction would lock the tables dropped afterwards, failure included
        self.addCleanup(pg_reader.close)

        relations_comments = pg_reader.get_relations_comments()
        self.assertIsInstance(relations_comments, dict)
        self.assertEqual(
            relations_comments.get(self.commented_table_name),
            self.commented_table_comment,
        )

        commented_layer = pg_reader.conn.GetLayerByName(self.commented_table_name)
        metadaset = pg_reader.infos_dataset(layer=commented_layer)
        self.assertEqual(metadaset.description, self.commented_table_comment)


# #############################################################################
# ########## Scenarios #############
# ##################################


@pytest.fixture(scope="module")
def pg_scenarios() -> Iterator[dict]:
    """Load the scenarios into the database, read every table of it in its order, and
    remove the scenarios afterwards.

    Yields:
        table name -> metadataset, for every table of the database
    """
    environ["PGSERVICEFILE"] = f"{PG_SERVICE_FILE.resolve()}"
    connection = gdal.OpenEx(
        f"PG:service={PG_SERVICE}", gdal.OF_VECTOR | gdal.OF_UPDATE
    )
    connection.ExecuteSQL(SCENARIOS_SQL.read_text(encoding="UTF-8"))
    connection = None

    reader = ReadPostGIS(service=PG_SERVICE, localized_strings={"err_nobjet": "Empty."})
    reader.get_connection()
    metadatasets = {}
    for index in range(reader.conn.GetLayerCount()):
        metadataset = reader.infos_dataset(layer=reader.conn.GetLayerByIndex(index))
        metadatasets[metadataset.name] = metadataset
    # its transaction would lock the tables dropped afterwards
    reader.close()

    yield metadatasets

    connection = gdal.OpenEx(
        f"PG:service={PG_SERVICE}", gdal.OF_VECTOR | gdal.OF_UPDATE
    )
    connection.ExecuteSQL(CLEAN_SCENARIOS_SQL)


@pytest.mark.parametrize("table", EXPECTED_SCENARIOS)
def test_scenario(pg_scenarios: dict, table: str):
    succeeded, objects, geometry_type, schema = EXPECTED_SCENARIOS[table]
    metadataset = pg_scenarios[table]

    assert metadataset.processing_succeeded is succeeded, (
        metadataset.processing_error_msg
    )
    assert metadataset.features_objects_count == objects
    assert metadataset.geometry_type == geometry_type
    assert metadataset.schema_name == schema


def test_scenario_empty_table_told_and_described(pg_scenarios: dict):
    empty = pg_scenarios[f"{SCENARIOS}.empty_points"]

    assert empty.processing_error_type == "err_nobjet"
    assert empty.processing_error_msg == "Empty."
    assert empty.crs_registry_code == "4326"
    # the primary key is the FID of GDAL, not a field
    assert [field.name for field in empty.feature_attributes] == ["label"]


def test_scenario_comments(pg_scenarios: dict):
    assert pg_scenarios[f"{SCENARIOS}.points_4326"].description == (
        "Cities; a comment with 'quotes', a semicolon and\na new line."
    )
    assert pg_scenarios[f"{SCENARIOS}.v_active_points"].description == "Active cities."
    assert pg_scenarios["scenario_public_points"].description == (
        "A table of the public schema."
    )


def test_scenario_column_comments(pg_scenarios: dict):
    fields = {
        field.name: field.description
        for field in pg_scenarios[f"{SCENARIOS}.points_4326"].feature_attributes
    }
    assert fields["population"] == "Number of inhabitants."
    assert fields["name"] is None


def test_scenario_crs(pg_scenarios: dict):
    assert pg_scenarios[f"{SCENARIOS}.lines_2154"].crs_registry_code == "2154"
    assert pg_scenarios[f"{SCENARIOS}.points_4326"].bbox_wgs84 is not None


def test_scenario_table_without_geometry_not_listed(pg_scenarios: dict):
    assert f"{SCENARIOS}.no_geometry" not in pg_scenarios


def test_scenario_cli_inventory_to_excel(pg_scenarios: dict, tmp_path: Path):
    """The whole chain, as a user runs it: the PostGIS sheet of the workbook."""
    output_path = tmp_path / "inventory.xlsx"

    result = CliRunner().invoke(
        dicogis_cli,
        [
            "inventory",
            "--pg-services",
            PG_SERVICE,
            "--output-path",
            str(output_path),
            "--language",
            "EN",
            "--no-opt-open-output",
            "--no-opt-notify-sound",
        ],
    )

    assert result.exit_code == 0, result.output
    sheet = load_workbook(output_path)["PostGIS"]
    rows = {row[0].value: row for row in sheet.iter_rows(min_row=2)}
    for table, (succeeded, _, _, schema) in EXPECTED_SCENARIOS.items():
        row = rows[table]
        # flagged as a warning only when the table couldn't be read
        assert (row[0].style == "Warning Text") is not succeeded, table
        assert row[2].value == schema, table
    assert "No feature" in rows[f"{SCENARIOS}.empty_points"][-1].value


def test_scenario_objects_signed_when_asked_for(pg_scenarios: dict):
    """Unsigned by default; signed the same way at each reading."""
    assert pg_scenarios[f"{SCENARIOS}.points_4326"].features_signature is None

    signatures = []
    for _ in range(2):
        reader = ReadPostGIS(service=PG_SERVICE, hash_features=True)
        reader.get_connection()
        try:
            layer = reader.conn.GetLayerByName(f"{SCENARIOS}.points_4326")
            signatures.append(reader.infos_dataset(layer=layer).features_signature)
        finally:
            reader.close()

    assert signatures[0] is not None
    assert signatures[0] == signatures[1]
