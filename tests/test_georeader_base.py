#! python3  # noqa: E265

"""
Usage from the repo root folder:
    python -m unittest tests.test_georeader_base
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import unittest

# 3rd party
from osgeo import ogr, osr

# package
from dicogis.georeaders.base_georeader import _field_text
from dicogis.georeaders.read_vector_flat_dataset import ReadVectorFlatDataset


# #############################################################################
# ########## Functions #############
# ##################################


def _memory_layer(
    spatial_ref: osr.SpatialReference,
) -> tuple[ogr.DataSource, ogr.Layer]:
    """Create an in-memory layer with the given spatial reference.

    The datasource is returned too: the layer is only valid while it lives.
    """
    datasource = ogr.GetDriverByName("Memory").CreateDataSource("srs_test")
    layer = datasource.CreateLayer("srs_test", srs=spatial_ref)
    return datasource, layer


# #############################################################################
# ########## Classes ###############
# ##################################


class TestGetSrsDetails(unittest.TestCase):
    """Test GeoReaderBase.get_srs_details()."""

    def setUp(self):
        self.georeader = ReadVectorFlatDataset()

    def test_epsg_crs_is_identified(self):
        spatial_ref = osr.SpatialReference()
        spatial_ref.ImportFromEPSG(2154)
        _datasource, layer = _memory_layer(spatial_ref)

        crs_name, crs_registry, crs_code, crs_type = self.georeader.get_srs_details(
            dataset_or_layer=layer
        )

        # the name comes from the PROJ database, which renames CRSs across versions
        # ("ETRS89-FRA [RGF93 v1] / Lambert-93" since PROJ 9.9)
        self.assertEqual(crs_name, spatial_ref.GetName())
        self.assertIn("Lambert-93", crs_name)
        self.assertEqual((crs_registry, crs_code), ("EPSG", "2154"))
        self.assertEqual(crs_type, "srs_proj")

    def test_crs_without_epsg_equivalent_is_still_described(self):
        """A CRS that AutoIdentifyEPSG() can't match raises with GDAL exceptions
        enabled: the dataset must still be described, not dropped."""
        spatial_ref = osr.SpatialReference()
        spatial_ref.ImportFromProj4("+proj=ortho +lat_0=40 +lon_0=-5 +ellps=WGS84")
        _datasource, layer = _memory_layer(spatial_ref)

        crs_name, _crs_registry, crs_code, crs_type = self.georeader.get_srs_details(
            dataset_or_layer=layer
        )

        self.assertEqual(crs_name, spatial_ref.GetName())
        self.assertEqual(crs_code, "srs_no_epsg")
        self.assertEqual(crs_type, "srs_proj")


class TestGetSrsType(unittest.TestCase):
    """Test GeoReaderBase.get_srs_type()."""

    def test_type_of_the_crs(self):
        """The type is the kind of the CRS: a projected or geographic CRS on a
        dynamic datum (WGS 84) is projected or geographic, not dynamic."""
        expected_types = {
            2154: "srs_proj",  # RGF93 v1 / Lambert-93
            32633: "srs_proj",  # WGS 84 / UTM zone 33N, dynamic datum
            4326: "srs_geog",  # WGS 84, dynamic datum
            4269: "srs_geog",  # NAD83
            4978: "srs_geoc",  # WGS 84 geocentric
            5703: "srs_vert",  # NAVD88 height
            7415: "srs_comp",  # Amersfoort / RD New + NAP height
        }
        georeader = ReadVectorFlatDataset()
        for epsg, expected_type in expected_types.items():
            with self.subTest(epsg=epsg):
                spatial_ref = osr.SpatialReference()
                spatial_ref.ImportFromEPSG(epsg)

                self.assertEqual(georeader.get_srs_type(spatial_ref), expected_type)


# #############################################################################
# ##### Main #######################
# ##################################
if __name__ == "__main__":
    unittest.main()


class TestGetFieldsDetails(unittest.TestCase):
    """Test GeoReaderBase.get_fields_details()."""

    def test_alias_and_description_are_read(self):
        _datasource, layer = _memory_layer(osr.SpatialReference())
        described = ogr.FieldDefn("insee", ogr.OFTString)
        described.SetAlternativeName("Code INSEE")
        described.SetComment("Code officiel géographique")
        layer.CreateField(described)
        layer.CreateField(ogr.FieldDefn("plain", ogr.OFTInteger))

        fields = ReadVectorFlatDataset().get_fields_details(layer.GetLayerDefn())

        self.assertEqual(
            [(field.name, field.alias, field.description) for field in fields],
            [
                ("insee", "Code INSEE", "Code officiel géographique"),
                ("plain", None, None),
            ],
        )

    def test_text_unknown_to_this_gdal_version_is_none(self):
        """GetComment() only exists since GDAL 3.7."""

        class FieldOfAnOlderGdal:
            def GetName(self) -> str:  # noqa: N802 - mimics ogr.FieldDefn
                return "insee"

        self.assertIsNone(_field_text(FieldOfAnOlderGdal(), "GetComment"))
