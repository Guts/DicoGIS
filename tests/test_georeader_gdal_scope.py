#! python3  # noqa: E265

"""GDAL settings are switched for the time of a read only.

Usage from the repo root folder:
    pytest tests/test_georeader_gdal_scope.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from pathlib import Path

# 3rd party
import pytest
from osgeo import gdal, ogr, osr

# package
from dicogis.georeaders.gdal_exceptions_handler import (
    GDAL_MODULES,
    GdalErrorHandler,
    gdal_errors_captured,
)
from dicogis.georeaders.read_vector_flat_dataset import ReadVectorFlatDataset


# #############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def without_exceptions():
    """GDAL in its legacy mode, as a host application such as QGIS may set it."""
    previous = {module: module.GetUseExceptions() for module in GDAL_MODULES}
    for module in GDAL_MODULES:
        module.DontUseExceptions()
    yield
    for module, used in previous.items():
        if used:
            module.UseExceptions()


@pytest.fixture
def geojson_file(tmp_path: Path) -> Path:
    """A small GeoJSON file to read."""
    path = tmp_path / "point.geojson"
    path.write_text(
        '{"type": "FeatureCollection", "features": [{"type": "Feature", '
        '"properties": {"name": "a"}, '
        '"geometry": {"type": "Point", "coordinates": [2.35, 48.85]}}]}',
        encoding="utf-8",
    )
    return path


# #############################################################################
# ########## Tests #################
# ##################################


@pytest.mark.usefixtures("without_exceptions")
def test_exceptions_on_within_the_block_only():
    handler = GdalErrorHandler()
    with gdal_errors_captured(handler.handler):
        assert gdal.GetUseExceptions()
        assert ogr.GetUseExceptions()
        assert osr.GetUseExceptions()
    assert not gdal.GetUseExceptions()
    assert not ogr.GetUseExceptions()
    assert not osr.GetUseExceptions()


@pytest.mark.usefixtures("without_exceptions")
def test_handler_receives_messages_then_is_removed():
    handler = GdalErrorHandler()
    with gdal_errors_captured(handler.handler):
        gdal.Error(gdal.CE_Warning, 42, "inside the block")
    assert handler.err_msg == "inside the block"

    # the handler no longer receives what happens after the block
    gdal.PushErrorHandler("CPLQuietErrorHandler")
    gdal.Error(gdal.CE_Warning, 43, "after the block")
    gdal.PopErrorHandler()
    assert handler.err_msg == "inside the block"


def test_exceptions_mode_already_on_is_kept():
    gdal.UseExceptions()
    with gdal_errors_captured(GdalErrorHandler().handler):
        pass
    assert gdal.GetUseExceptions()


@pytest.mark.usefixtures("without_exceptions")
def test_reading_a_dataset_leaves_gdal_as_it_was(geojson_file: Path):
    reader = ReadVectorFlatDataset()
    metadataset = reader.infos_dataset(source_path=geojson_file)
    assert metadataset.features_objects_count == 1
    assert not gdal.GetUseExceptions()
    assert not ogr.GetUseExceptions()


@pytest.mark.usefixtures("without_exceptions")
def test_reading_a_broken_dataset_leaves_gdal_as_it_was(tmp_path: Path):
    broken = tmp_path / "broken.geojson"
    broken.write_text("not json", encoding="utf-8")
    reader = ReadVectorFlatDataset()
    reader.infos_dataset(source_path=broken)
    assert not gdal.GetUseExceptions()
    assert not ogr.GetUseExceptions()
