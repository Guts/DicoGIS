#! python3  # noqa: E265

"""
Tests for GeoReaderBase.get_extent_wgs84().

Usage from the repo root folder:
    pytest tests/test_georeader_extent_wgs84.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
from pathlib import Path

# 3rd party
import pytest
from osgeo import gdal, ogr, osr

# project
from dicogis.georeaders.base_georeader import GeoReaderBase
from dicogis.georeaders.read_raster import ReadRasters
from dicogis.georeaders.read_vector_flat_dataset import ReadVectorFlatDataset


# ##############################################################################
# ########## Globals ###############
# ##################################

GISDATA = Path(__file__).parent / "fixtures" / "gisdata" / "data" / "good"

# ##############################################################################
# ########## Functions #############
# ##################################


def _srs(epsg: int) -> osr.SpatialReference:
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def _memory_layer(wkt: str, srs: osr.SpatialReference | None):
    """Build an in-memory layer holding a single geometry.

    Returns:
        the dataset, to keep alive, and its layer
    """
    dataset = gdal.GetDriverByName("MEM").Create("", 0, 0, 0, gdal.GDT_Unknown)
    layer = dataset.CreateLayer("test", srs=srs, geom_type=ogr.wkbUnknown)
    feature = ogr.Feature(layer.GetLayerDefn())
    feature.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
    layer.CreateFeature(feature)
    return dataset, layer


# ##############################################################################
# ########## Tests ##################
# ##################################


@pytest.fixture
def reader() -> GeoReaderBase:
    return GeoReaderBase(dataset_type="flat_vector", localized_strings={})


def test_layer_in_wgs84_is_returned_as_is(reader):
    _dataset, layer = _memory_layer(
        "MULTIPOINT((-81.5 13.25),(-81.25 13.5))", _srs(4326)
    )

    assert reader.get_extent_wgs84(layer) == (-81.5, 13.25, -81.25, 13.5)


def test_projected_layer_is_reprojected_with_longitude_first(reader):
    _dataset, layer = _memory_layer(
        "MULTIPOINT((652000 6861000),(653000 6862000))", _srs(2154)
    )

    west, south, east, north = reader.get_extent_wgs84(layer)

    assert 2.3 < west < east < 2.4
    assert 48.8 < south < north < 48.9


def test_reprojection_takes_bulging_edges_into_account(reader):
    """In Lambert-93, the top edge of this box reaches further north in its middle
    than at its corners, by about 20 km."""
    _dataset, layer = _memory_layer(
        "MULTIPOINT((100000 6100000),(1200000 7100000))", _srs(2154)
    )

    _west, _south, _east, north = reader.get_extent_wgs84(layer)

    assert north == pytest.approx(50.9958, abs=0.001)


def test_no_crs_means_no_extent(reader):
    _dataset, layer = _memory_layer("POINT(1 2)", None)

    assert reader.get_extent_wgs84(layer) is None


def test_extent_is_more_precise_than_bbox():
    metadataset = ReadVectorFlatDataset().infos_dataset(
        source_path=GISDATA / "vector/san_andres_y_providencia_coastline.shp"
    )

    assert metadataset.bbox == (-81.4, -81.35, 13.32, 13.39)
    assert metadataset.bbox_wgs84 == pytest.approx(
        (-81.396294, 13.320289, -81.349025, 13.385961)
    )


def test_raster_extent_order_does_not_depend_on_gdal_version():
    metadataset = ReadRasters().infos_dataset(
        source_path=GISDATA / "raster/relief_san_andres.tif"
    )

    assert metadataset.bbox_wgs84 == pytest.approx((-84.0, 11.0, -78.0, 15.0))


def test_raster_extent_includes_rotation(reader):
    dataset = gdal.GetDriverByName("MEM").Create("", 10, 10)
    dataset.SetGeoTransform((0.0, 1.0, 1.0, 0.0, 1.0, -1.0))
    dataset.SetSpatialRef(_srs(4326))

    assert reader.get_extent_wgs84(dataset) == (0.0, -10.0, 20.0, 10.0)


def test_raster_without_crs_means_no_extent(reader):
    dataset = gdal.GetDriverByName("MEM").Create("", 10, 10)

    assert reader.get_extent_wgs84(dataset) is None


def test_raster_without_geotransform_has_no_bbox(reader):
    """A mere image (GDAL >= 3.12 gives rasters a GetExtent() returning None)."""
    dataset = gdal.GetDriverByName("MEM").Create("", 10, 10)

    assert reader.get_extent_as_tuple(dataset) == (None, None, None, None)


def test_image_without_georeferencing_is_read(tmp_path):
    """An image found among the rasters is described, not a crash of the run."""
    image = tmp_path / "photo.tif"
    gdal.GetDriverByName("GTiff").Create(str(image), 12, 8).Close()

    metadataset = ReadRasters().infos_dataset(image)

    assert metadataset.processing_succeeded is not False
    assert metadataset.bbox == (None, None, None, None)
    assert metadataset.bbox_wgs84 is None


def test_local_crs_means_no_extent(reader):
    """An engineering CRS (MapInfo "Non-Earth") has no relation to the Earth."""
    srs = osr.SpatialReference()
    srs.SetLocalCS("Nonearth")
    _dataset, layer = _memory_layer("POINT (10 20)", srs)

    assert reader.get_extent_wgs84(layer) is None


def test_crs_named_in_latin1_is_reprojected(tmp_path):
    """A .prj in Latin-1 makes a CRS name GDAL can't hand to PROJ: repaired, the
    extent is computed and the name readable."""
    shapefile = tmp_path / "rivers.shp"
    dataset = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(str(shapefile))
    layer = dataset.CreateLayer("rivers", geom_type=ogr.wkbPoint)
    feature = ogr.Feature(layer.GetLayerDefn())
    feature.SetGeometry(ogr.CreateGeometryFromWkt("POINT (980000 2370000)"))
    layer.CreateFeature(feature)
    dataset = None
    shapefile.with_suffix(".prj").write_bytes(
        'PROJCS["NTF_Lambert_II_\u00c9tendu",GEOGCS["GCS_NTF",DATUM["D_NTF",'
        'SPHEROID["Clarke_1880_IGN",6378249.2,293.46602]],PRIMEM["Greenwich",0.0],'
        'UNIT["Degree",0.0174532925199433]],PROJECTION["Lambert_Conformal_Conic"],'
        'PARAMETER["False_Easting",600000.0],PARAMETER["False_Northing",2200000.0],'
        'PARAMETER["Central_Meridian",2.3372291667],'
        'PARAMETER["Standard_Parallel_1",45.8989188889],'
        'PARAMETER["Standard_Parallel_2",47.6960144444],'
        'PARAMETER["Latitude_Of_Origin",46.8],UNIT["Meter",1.0]]'.encode("cp1252")
    )

    metadataset = ReadVectorFlatDataset().infos_dataset(shapefile)

    assert metadataset.crs_name == "NTF_Lambert_II_\u00c9tendu"
    west, south, _east, _north = metadataset.bbox_wgs84
    assert 7 < west < 8 and 48 < south < 49


# ##############################################################################
# ##### Stand alone program ########
# ##################################
if __name__ == "__main__":
    pytest.main([__file__])
