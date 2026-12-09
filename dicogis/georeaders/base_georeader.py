#! python3  # noqa: E265


# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from locale import getlocale
from math import isfinite
from pathlib import Path
from typing import Literal

# 3rd party libraries
from osgeo import gdal, ogr, osr

# project
from dicogis.constants import GDAL_POSTGIS_OPEN_OPTIONS
from dicogis.georeaders.gdal_exceptions_handler import GdalErrorHandler
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import MetaDataset
from dicogis.tracking.features import FeaturesHasher
from dicogis.utils.check_path import check_var_can_be_path
from dicogis.utils.formatters import repair_gdal_text
from dicogis.utils.texts import TextsManager


# ############################################################################
# ######### Globals ############
# ##############################

logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Classes ###############
# ##################################


class GeoReaderBase:
    """Base class for geographic dataset readers."""

    def __init__(
        self,
        dataset_type: Literal[
            "flat_cad",
            "flat_database",
            "flat_database_esri",
            "flat_raster",
            "flat_vector",
            "sgbd_postgis",
        ],
        localized_strings: dict | None = None,
    ) -> None:
        """Initialization.

        Args:
            dataset_type: type of dataset to read
            localized_strings: translated strings
        """
        # store args as attributes
        self.dataset_type = dataset_type

        # i18n
        self.localized_strings = localized_strings
        if self.localized_strings is None:
            self.localized_strings = TextsManager().load_texts(
                language_code=getlocale()
            )
        # attributes to be used later
        self.counter_alerts: int = 0
        # sign the objects of the vector layers read, see get_features_signature()
        self.hash_features: bool = False

        # GDAL error handling: installed by the methods reading through GDAL only
        # (see gdal_scoped), so that GDAL behaves as before for whoever shares the
        # process, QGIS above all
        gdal.AllRegister()
        self.gdal_err = GdalErrorHandler()

    def calc_size_full_dataset(
        self, source_path: Path | str, dependencies: list[Path] | None = None
    ) -> int:
        """Calculate size of dataset and its dependencies.

        Args:
            source_path (str): path to the dataset or a folder.
            dependencies (list, optional): list of dataset's dependencies.
                Defaults to None.

        Returns:
            int: size in octets
        """
        if isinstance(source_path, str):
            check_var_can_be_path(input_var=source_path, raise_error=True)
            source_path = Path(source_path)

        if dependencies is None:
            dependencies = []

        if source_path.is_file():
            total_size = (
                sum(f.stat().st_size for f in dependencies) + source_path.stat().st_size
            )
        elif source_path.is_dir():
            total_size = sum(
                f.stat().st_size for f in source_path.rglob("*") if f.is_file()
            )
        else:
            total_size = 0

        return total_size

    def erratum(
        self,
        target_container: dict | MetaDataset,
        src_path: str | None = None,
        src_dataset_layer: ogr.Layer | None = None,
        err_type: int = 1,
        err_msg: str = "",
    ):
        """Store error messages in container object.

        Args:
            target_container (Union[dict, MetaDataset]): object where to store error message and type
            src_path (Optional[str], optional): source path. Defaults to None.
            src_dataset_layer (Optional[ogr.Layer], optional): source dataset layer. Defaults to None.
            err_type (int, optional): _description_. Defaults to 1.
            err_msg (str, optional): _description_. Defaults to "".
        """
        if self.dataset_type == "flat":
            # local variables
            target_container.name = Path(src_path).name
            target_container.parent_folder_name = str(Path(src_path).parent)
            target_container.processing_error_type = err_type
            target_container.processing_error_msg = err_msg
            # method end
            return target_container
        elif self.dataset_type == "postgis":
            if isinstance(src_dataset_layer, ogr.Layer):
                target_container.name = src_dataset_layer.GetName()
            else:
                target_container.name = "No OGR layer."
            target_container.processing_error_type = err_type
            target_container.processing_error_msg = err_msg
            # method end
            return target_container

    def _flag_failure(
        self, metadataset: MetaDataset, err_type: str, err_msg: str
    ) -> None:
        """Flag the dataset, layer or table as not processed, or processed with a
        warning.

        Args:
            metadataset: metadataset of the table
            err_type: type of the error, a key of the translated strings when there
                is one (err_nobjet...)
            err_msg: message of the error
        """
        self.counter_alerts += 1
        metadataset.processing_succeeded = False
        metadataset.processing_error_type = err_type
        metadataset.processing_error_msg = err_msg

    def get_extent_as_tuple(
        self, dataset_or_layer: ogr.Layer | gdal.Dataset
    ) -> tuple[float | None, float | None, float | None, float | None]:
        """Get spatial extent (bounding box).

        Told apart by their type, not by a GetExtent() method: rasters have one too
        since GDAL 3.12, returning None when not georeferenced.

        Args:
            dataset_or_layer: OGR layer or raster dataset

        Returns:
            (xmin, xmax, ymin, ymax) of a layer, (xmin, ymin, xmax, ymax) of a raster,
            Nones for a raster without geotransform (a mere image)
        """
        if isinstance(dataset_or_layer, ogr.Layer):
            return (
                round(dataset_or_layer.GetExtent()[0], 2),
                round(dataset_or_layer.GetExtent()[1], 2),
                round(dataset_or_layer.GetExtent()[2], 2),
                round(dataset_or_layer.GetExtent()[3], 2),
            )
        elif isinstance(dataset_or_layer, gdal.Dataset):
            if dataset_or_layer.GetGeoTransform(can_return_null=True) is None:
                return (None, None, None, None)
            """
            Returns the minimum and maximum coordinate values in the sequence expected
            by, e.g., the `-te` switch in various GDAL utiltiies:
            (xmin, ymin, xmax, ymax).
            """
            gt = dataset_or_layer.GetGeoTransform()
            xsize = dataset_or_layer.RasterXSize  # Size in the x-direction
            ysize = dataset_or_layer.RasterYSize  # Size in the y-direction
            xr = abs(gt[1])  # Resolution in the x-direction
            yr = abs(gt[-1])  # Resolution in the y-direction
            return (gt[0], gt[3] - (ysize * yr), gt[0] + (xsize * xr), gt[3])
        else:
            return (None, None, None, None)

    def get_extent_wgs84(
        self, dataset_or_layer: ogr.Layer | gdal.Dataset
    ) -> tuple[float, float, float, float] | None:
        """Get the spatial extent as WGS84 longitudes and latitudes.

        Computed from the source extent rather than from
        get_extent_as_tuple(), which rounds it and whose coordinates order depends on
        the object and on the GDAL version. The edges are densified since, once
        reprojected, a straight edge bulges: its corners alone underestimate the extent.

        Args:
            dataset_or_layer: input OGR layer or raster dataset

        Returns:
            (west, south, east, north), or None if the dataset has no CRS, or no extent
            that can be reprojected. West is greater than east across the antimeridian.
        """
        try:
            source_srs = dataset_or_layer.GetSpatialRef()
            if not source_srs:
                return None
            if source_srs.IsLocal():
                # engineering CRS (MapInfo "Non-Earth", image without geocoding...):
                # no relation to the Earth
                logger.debug(
                    f"No WGS 84 extent for a local CRS: {repair_gdal_text(source_srs.GetName())}"
                )
                return None
            source_srs = self._srs_with_repaired_name(source_srs)

            if isinstance(dataset_or_layer, ogr.Layer):
                xmin, xmax, ymin, ymax = dataset_or_layer.GetExtent()
            else:
                xmin, ymin, xmax, ymax = self._raster_extent(dataset_or_layer)

            target_srs = osr.SpatialReference()
            target_srs.ImportFromEPSG(4326)
            target_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            # the source keeps its own axis mapping: it's the one its coordinates use
            transformation = osr.CoordinateTransformation(source_srs, target_srs)
            west, south, east, north = transformation.TransformBounds(
                xmin, ymin, xmax, ymax, 21
            )
        except Exception as err:
            logger.info(f"Unable to compute the extent in WGS84. Trace: {err}")
            return None

        if not all(isfinite(value) for value in (west, south, east, north)):
            logger.info("Extent in WGS84 is out of bounds of the source CRS.")
            return None

        return (
            round(west, 6),
            round(max(south, -90.0), 6),
            round(east, 6),
            round(min(north, 90.0), 6),
        )

    @staticmethod
    def _srs_with_repaired_name(srs: osr.SpatialReference) -> osr.SpatialReference:
        """CRS whose name GDAL can't hand to PROJ: a .prj in Latin-1 makes a name
        that isn't UTF-8, and the creation of a transformation fail.

        Args:
            srs: CRS

        Returns:
            the CRS, or a copy of it with its name decoded in Windows-1252
        """
        name = srs.GetName()
        repaired = repair_gdal_text(name)
        node = (
            "PROJCS" if srs.IsProjected() else "GEOGCS" if srs.IsGeographic() else None
        )
        if repaired == name or node is None:
            return srs
        renamed = srs.Clone()
        renamed.SetAttrValue(node, repaired)
        return renamed

    @staticmethod
    def _raster_extent(dataset: gdal.Dataset) -> tuple[float, float, float, float]:
        """Compute the extent of a raster from its geotransform, rotation included.

        Args:
            dataset: input raster dataset

        Returns:
            (xmin, ymin, xmax, ymax), in the CRS of the dataset
        """
        origin_x, pixel_x, skew_x, origin_y, skew_y, pixel_y = dataset.GetGeoTransform()
        columns, rows = dataset.RasterXSize, dataset.RasterYSize
        xs = [
            origin_x + col * pixel_x + row * skew_x
            for col in (0, columns)
            for row in (0, rows)
        ]
        ys = [
            origin_y + col * skew_y + row * pixel_y
            for col in (0, columns)
            for row in (0, rows)
        ]
        return min(xs), min(ys), max(xs), max(ys)

    def get_fields_details(
        self, ogr_layer_definition: ogr.FeatureDefn
    ) -> tuple[AttributeField]:
        """Get feature attributes from layer definition.

        The alias and the description come from the dataset itself, when its format
        stores them: the alternative name and the comment of an OGR field (a
        PostgreSQL column comment, the data columns of a GeoPackage, an alias of a
        file geodatabase...).

        Args:
            ogr_layer_definition: definition of the layer

        Returns:
            fields of the layer, in their order
        """
        li_feature_attributes: list[AttributeField] = []
        for i in range(ogr_layer_definition.GetFieldCount()):
            field = ogr_layer_definition.GetFieldDefn(i)  # fields ordered
            li_feature_attributes.append(
                AttributeField(
                    # a MapInfo table in Latin-1 without its charset...
                    name=repair_gdal_text(field.GetName()),
                    alias=_field_text(field, "GetAlternativeName"),
                    data_type=field.GetTypeName(),
                    description=_field_text(field, "GetComment"),
                    length=field.GetWidth(),
                    precision=field.GetPrecision(),
                )
            )

        # end of function
        return tuple(li_feature_attributes)

    def get_features_signature(self, layer: ogr.Layer) -> str | None:
        """Signature of the values and geometries of the objects of a layer, see
        FeaturesHasher. Reads every object: only computed when hash_features is set.

        Args:
            layer: OGR layer

        Returns:
            hexdigest, or None if not asked for or the objects can't be read
        """
        if not self.hash_features:
            return None
        hasher = FeaturesHasher()
        try:
            layer.ResetReading()
            for feature in layer:
                hasher.add(
                    values=[
                        feature.GetField(idx) for idx in range(feature.GetFieldCount())
                    ],
                    geometries=self._feature_geometries(feature),
                )
        except Exception as err:
            logger.warning(
                f"Signing the objects of {layer.GetName()} failed, left unsigned. "
                f"Trace: {err}"
            )
            return None
        finally:
            layer.ResetReading()
        return hasher.hexdigest()

    @staticmethod
    def _feature_geometries(feature: ogr.Feature) -> list[bytes | None]:
        """Geometries of an object, as ISO WKB.

        Args:
            feature: OGR feature

        Returns:
            one per geometry field, None for an empty one
        """
        geometries: list[bytes | None] = []
        for idx in range(feature.GetGeomFieldCount()):
            geometry = feature.GetGeomFieldRef(idx)
            geometries.append(None if geometry is None else geometry.ExportToIsoWkb())
        return geometries

    def get_geometry_type(self, layer: ogr.Layer) -> str | None:
        """Get geometry type for a given ogr layer.

        Args:
            layer: OGR layer

        Returns:
            geometry type or None
        """
        geometry_type: str | None = None
        try:
            geometry_type = ogr.GeometryTypeToName(layer.GetGeomType())
        except Exception as err:
            logger.info(
                f"Unable to determine geometry type using 'ogr.GeometryTypeToName' on "
                f"'layer.GetGeomType()'. Trace: {err}"
            )

        if (
            geometry_type is not None
            and isinstance(geometry_type, str)
            and "unknown" not in geometry_type.lower()
        ):
            return geometry_type

        try:
            first_feature_object: ogr.Feature = layer.GetNextFeature()
        except AttributeError as err:
            logger.error(
                f"Impossible to get next feature on layer {layer.GetName()}. "
                f"Trace: {err}"
            )
            return None

        if first_feature_object is None:
            # an empty layer of a format storing no geometry type (GeoJSON...)
            logger.info(f"No feature to tell the geometry type of {layer.GetName()}.")
            return None

        # named like the declared types ("Line String"), not in WKT ("LINESTRING")
        layer_geometry_ref = first_feature_object.GetGeometryRef()
        if layer_geometry_ref is not None:
            return ogr.GeometryTypeToName(layer_geometry_ref.GetGeometryType())

        return None

    def get_srs_details(
        self, dataset_or_layer: ogr.Layer | gdal.Dataset
    ) -> tuple[str, str, str, str]:
        """Get coordinates system name, type and registry code.

        Args:
            dataset_or_layer (Union[ogr.Layer, gdal.Dataset]): input dataset or OGR
                layer

        Returns:
            crs_name, crs_registry, crs_code, crs_type
        """
        layer_spatial_ref: osr.SpatialReference | None = None
        srs_code: str | None = None
        srs_name: str | None = None
        srs_registry: str | None = None
        srs_type: str | None = None

        try:
            layer_spatial_ref: osr.SpatialReference = dataset_or_layer.GetSpatialRef()
        except Exception as err:
            logger.error(
                "Error occurred getting spatial reference for "
                f"'{dataset_or_layer.GetName()}'. Trace: {err}"
            )
        if not layer_spatial_ref:
            return (
                "srs_undefined",
                "srs_undefined",
                "srs_no_epsg",
                "srs_nr",
            )

        # with GDAL exceptions enabled, a CRS without EPSG equivalent (custom
        # projection, ESRI WKT...) raises instead of returning an error code
        try:
            layer_spatial_ref.AutoIdentifyEPSG()
        except RuntimeError as err:
            logger.debug(
                "No EPSG code identified for "
                f"'{repair_gdal_text(layer_spatial_ref.GetName())}': {err}"
            )
        # only the root node's authority identifies the CRS: GetAttrValue("AUTHORITY")
        # would return the first one found, e.g. its datum's or ellipsoid's code
        srs_code = layer_spatial_ref.GetAuthorityCode(None) or "srs_no_epsg"

        # registry
        srs_registry = layer_spatial_ref.GetAuthorityName(None)
        if not srs_registry and srs_code:
            srs_registry = "EPSG"

        # srs type
        srs_type = self.get_srs_type(object_spatial_reference=layer_spatial_ref)

        # handling exceptions in srs names'encoding
        srs_name = self.get_srs_name(object_spatial_reference=layer_spatial_ref)

        return (srs_name, srs_registry, srs_code, srs_type)

    def get_srs_name(self, object_spatial_reference: osr.SpatialReference) -> str:
        """Get SRS name from an osr object.

        Args:
            object_spatial_reference: osr object. Typically obtained with
                ogr.Layer.GetSpatialReference()

        Returns:
            name of spatial reference
        """

        if object_spatial_reference.GetName() is not None:
            srs_name = object_spatial_reference.GetName()
        elif (
            object_spatial_reference.IsGeographic()
            and object_spatial_reference.GetAttrValue("GEOGCS")
        ):
            srs_name = object_spatial_reference.GetAttrValue("GEOGCS").replace("_", " ")
        elif (
            object_spatial_reference.IsProjected()
            and object_spatial_reference.GetAttrValue("PROJCS")
        ):
            srs_name = object_spatial_reference.GetAttrValue("PROJCS").replace("_", " ")
        else:
            srs_name = object_spatial_reference.GetAttrValue("PROJECTION").replace(
                "_", " "
            )

        return repair_gdal_text(srs_name)

    def get_srs_type(self, object_spatial_reference: osr.SpatialReference) -> str:
        """Get SRS type from an osr object.

        Args:
            object_spatial_reference: osr object. Typically obtained with
                ogr.Layer.GetSpatialReference()

        Returns:
            type of spatial reference
        """
        srs_type = "srs_nr"
        # the first match wins: a compound CRS is also projected or geographic, a
        # derived geographic one also geographic. Dynamic is not a type but a property
        # of the datum (WGS 84, ITRF...): a projected CRS can be dynamic.
        srs_types_matrix = (
            (object_spatial_reference.IsCompound(), "srs_comp"),
            (object_spatial_reference.IsProjected(), "srs_proj"),
            (object_spatial_reference.IsDerivedGeographic(), "srs_derg"),
            (object_spatial_reference.IsGeographic(), "srs_geog"),
            (object_spatial_reference.IsGeocentric(), "srs_geoc"),
            (object_spatial_reference.IsVertical(), "srs_vert"),
            (object_spatial_reference.IsLocal(), "srs_loca"),
        )
        # searching for a match with one of srs types
        for srs_type_check in srs_types_matrix:
            if srs_type_check[0] == 1:
                srs_type = srs_type_check[1]
                break

        return srs_type

    def list_dependencies(
        self,
        main_dataset: Path | str | gdal.Dataset,
    ) -> list[Path]:
        """List dependant files around a main file.

        Args:
            main_dataset: gdal.Dataset or ogr.Layer or path to the source dataset

        Returns:
            list of file paths related to the main dataset
        """
        if isinstance(main_dataset, str):
            check_var_can_be_path(input_var=main_dataset, raise_error=True)
            main_dataset = Path(main_dataset)

        file_dependencies: list[Path] = []

        if isinstance(main_dataset, Path):
            for f in main_dataset.parent.iterdir():
                if not f.is_file():
                    continue
                if f.stem == main_dataset.stem and f != main_dataset:
                    file_dependencies.append(f)
        elif isinstance(main_dataset, gdal.Dataset):
            file_dependencies = [
                Path(filepath) for filepath in main_dataset.GetFileList()
            ]
            # GetFileList includes the main dataset file in first position
            if len(file_dependencies):
                file_dependencies.pop(0)

        return file_dependencies

    def open_dataset_with_gdal(self, source_dataset: Path | str) -> gdal.Dataset:
        """Open dataset with GDAL (OGR).

        Args:
            source_dataset (Union[Path, str]): path or connection string to the dataset

        Returns:
            gdal.Dataset: opened dataset
        """
        if isinstance(source_dataset, Path):
            source_dataset = str(source_dataset.resolve())

        # customize GDAL flags
        gdal_flags = gdal.OF_READONLY | gdal.OF_VERBOSE_ERROR
        if self.dataset_type in (
            "flat_cad",
            "flat_database_esri",
            "flat_vector",
            "sgbd_postgis",
        ):
            gdal_flags += gdal.OF_VECTOR
        elif self.dataset_type in ("flat_raster",):
            gdal_flags += gdal.OF_RASTER

        # customize GDAL open options
        gdal_open_options = []
        if self.dataset_type == "sgbd_postgis":
            gdal_open_options.extend(GDAL_POSTGIS_OPEN_OPTIONS)
            if self.views_included:
                gdal_open_options.append("SKIP_VIEWS=NO")
                logger.info("PostgreSQL views enabled.")
            else:
                gdal_open_options.append("SKIP_VIEWS=YES")
                logger.info("PostgreSQL views disabled.")

        # open it
        dataset: gdal.Dataset = gdal.OpenEx(
            source_dataset, gdal_flags, gdal_open_options
        )
        logger.debug(
            f"Opening '{source_dataset}' with GDAL "
            f"{dataset.GetDriver().LongName} succeeded."
        )
        return dataset


# ##############################################################################
# ########## Functions #############
# ##################################


def _field_text(field: ogr.FieldDefn, getter: str) -> str | None:
    """Read a text of a field that GDAL may not know, such as its comment (3.7).

    Args:
        field: definition of the field
        getter: name of the method of ogr.FieldDefn returning the text

    Returns:
        the text, None if it's empty or if this version of GDAL can't read it
    """
    read = getattr(field, getter, None)
    if read is None:
        return None
    text = repair_gdal_text(read())
    return text.strip() or None if text else None
