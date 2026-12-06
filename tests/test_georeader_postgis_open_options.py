#! python3  # noqa: E265

"""Open options of the PostgreSQL connections, without a database: GDAL's
OpenEx is mocked.

Usage from the repo root folder:
    pytest tests/test_georeader_postgis_open_options.py
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# standard library
from unittest.mock import PropertyMock, patch

# project
from dicogis.constants import GDAL_POSTGIS_OPEN_OPTIONS
from dicogis.georeaders.read_postgis import ReadPostGIS
from dicogis.models.database_connection import DatabaseConnection


# ############################################################################
# ########## Functions #############
# ##################################


def _open_options(views_included: bool = True, gdal_version: str = "3110000") -> list:
    """Open a connection and return the open options given to GDAL."""
    reader = ReadPostGIS(service="srv_a", views_included=views_included)
    with (
        # no pg_service.conf needed: the URI reads it to check the service
        patch.object(
            DatabaseConnection,
            "pg_connection_uri",
            new_callable=PropertyMock,
            return_value="postgresql://?service=srv_a",
        ),
        patch("dicogis.georeaders.read_postgis.gdal.OpenEx") as mock_open,
        # SKIP_VIEWS needs GDAL >= 3.7
        patch(
            "dicogis.georeaders.read_postgis.gdal.VersionInfo",
            return_value=gdal_version,
        ),
    ):
        reader.get_connection()
    return mock_open.call_args.kwargs["open_options"]


# ############################################################################
# ########## Tests ##################
# ##################################


def test_open_options_dont_pile_up_from_a_connection_to_the_next():
    """Regression: SKIP_VIEWS was appended to the global list, once per
    connection."""
    assert _open_options(views_included=True) == ["SKIP_VIEWS=NO"]
    assert _open_options(views_included=False) == ["SKIP_VIEWS=YES"]
    assert GDAL_POSTGIS_OPEN_OPTIONS == ()


def test_views_option_from_gdal_3_7_gdal_4_included():
    """Regression: the version was compared major and minor apart, GDAL 4.0 failed
    the minor >= 7 check."""
    assert _open_options(gdal_version="4000000") == ["SKIP_VIEWS=NO"]
    assert _open_options(gdal_version="3070000") == ["SKIP_VIEWS=NO"]
    assert _open_options(gdal_version="3060000") == []
