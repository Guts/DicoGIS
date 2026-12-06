#! python3  # noqa: E265

"""Formats enums."""

# standard library
from enum import Enum
from uuid import UUID


# namespace of the UUIDs identifying datasets (see MetaDataset.uuid), derived once
# from uuid5(NAMESPACE_URL, "https://github.com/Guts/DicoGIS"). Must never change:
# published metadata records are updated through these identifiers.
DICOGIS_UUID_NAMESPACE: UUID = UUID("4153fd9e-10a6-51f2-bed8-004e872b02c5")

# open options of every PostgreSQL connection, SKIP_VIEWS added per connection
GDAL_POSTGIS_OPEN_OPTIONS: tuple[str, ...] = ()

# what GeoReaderBase.get_srs_details() returns when it can't tell the CRS, its code
# or its type: markers, never to show as such
UNDEFINED_CRS_VALUES: frozenset[str] = frozenset(
    {"srs_undefined", "srs_no_epsg", "srs_nr"}
)

# PostgreSQL schemas whose tables are ignored, read by the CLI and the GUI
PG_EXCLUDED_SCHEMAS_ENV_VAR = "DICOGIS_POSTGRES_EXCLUDED_SCHEMAS"

# values of the MD_TopicCategoryCode enumeration of ISO 19139, from
# schemas.opengis.net/iso/19139/20070417/gmd/identification.xsd
ISO_TOPIC_CATEGORIES: tuple[str, ...] = (
    "farming",
    "biota",
    "boundaries",
    "climatologyMeteorologyAtmosphere",
    "economy",
    "elevation",
    "environment",
    "geoscientificInformation",
    "health",
    "imageryBaseMapsEarthCover",
    "intelligenceMilitary",
    "inlandWaters",
    "location",
    "oceans",
    "planningCadastre",
    "society",
    "structure",
    "transportation",
    "utilitiesCommunication",
)


class ExtendedEnum(Enum):
    """Custom Enum with extended methods."""

    @classmethod
    def has_key(cls, name: str) -> bool:
        """Check if a certain key is present in enum.

        Source: https://stackoverflow.com/a/62065380/2556577

        Args:
            name (str): key to check.

        Returns:
            bool: True if the key exists.
        """
        return name in cls.__members__

    @classmethod
    def has_value(cls, value: str) -> bool:
        """Check if a certain value is present in enum.

        Source: https://stackoverflow.com/a/43634746/2556577

        Args:
            value (str): value to check

        Returns:
            bool: True is the value exists.
        """
        return value in cls._value2member_map_


class AvailableLocales(str, ExtendedEnum):
    """Supported locale."""

    english = "EN"
    french = "FR"
    spanish = "ES"


class JsonFlavors(str, ExtendedEnum):
    """JSON flavors."""

    dicogis = "dicogis"
    udata = "udata"


class OutputFormats(str, ExtendedEnum):
    """Supported output formats."""

    excel = "excel"
    json = "json"
    udata = "udata"
    iso19139 = "iso19139"


class PublishTargets(str, ExtendedEnum):
    """Supported kinds of catalogs to publish to."""

    udata = "udata"
    geonetwork = "geonetwork"


class GeonetworkUpdateModes(str, ExtendedEnum):
    """How to deal with a record already in a GeoNetwork catalog."""

    overwrite = "overwrite"  # replace it
    complete = "complete"  # only fill its empty fields


class FormatsVector(ExtendedEnum):
    """Supported vectors formats. Key=name, value = extension."""

    dgn = ".dgn"
    esri_shapefile = ".shp"
    file_geodatabase_esri = ".gdb"
    file_geodatabase_geopackage = ".gpkg"
    file_geodatabase_spatialite = ".sqlite"
    geojson = ".geojson"
    gml = ".gml"
    gxt = ".gxt"
    kml = ".kml"
    mapinfo_tab = ".tab"


class FormatsRaster(ExtendedEnum):
    """Supported raster formats. Key=name, value = extension."""

    ecw = ".ecw"
    geotiff = ".geotiff"
    jpeg = ".jpeg"
    jpeg2000 = ".jp2"


SUPPORTED_FORMATS: list[ExtendedEnum] = [*FormatsVector, *FormatsRaster]

# GDAL/OGR driver short names required to read each supported format, keyed by
# the corresponding FormatsVector/FormatsRaster member name. Some formats can be
# read by more than one driver (e.g. KML via "LIBKML" or the older "KML"
# driver): any one of them being registered is enough. Used to detect formats
# that the installed GDAL build cannot actually read (some drivers, like
# "Geoconcept" or "ECW", are optional/plugin drivers not included in every
# GDAL packaging) and disable them in the GUI/CLI accordingly.
FORMAT_TO_GDAL_DRIVERS: dict[str, tuple[str, ...]] = {
    "dgn": ("DGN", "DXF"),  # the single "cdao" flag covers DXF/DWG/DGN files
    "esri_shapefile": ("ESRI Shapefile",),
    "file_geodatabase_esri": ("OpenFileGDB", "ESRI FileGDB"),
    "file_geodatabase_geopackage": ("GPKG",),
    "file_geodatabase_spatialite": ("SQLite",),
    "geojson": ("GeoJSON",),
    "gml": ("GML",),
    "gxt": ("Geoconcept",),
    "kml": ("LIBKML", "KML"),
    "mapinfo_tab": ("MapInfo File",),
    "ecw": ("ECW",),
    "geotiff": ("GTiff",),
    "jpeg": ("JPEG",),
    "jpeg2000": ("JP2OpenJPEG", "JP2ECW", "JP2KAK", "JP2MrSID"),
}
