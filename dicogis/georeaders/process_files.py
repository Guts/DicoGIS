#! python3  # noqa: E265


# ##############################################################################
# ########## Libraries #############
# ##################################


# standard library
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from locale import getlocale
from pathlib import Path
from typing import TYPE_CHECKING

# package
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.georeaders.read_dxf import ReadCadDxf
from dicogis.georeaders.read_raster import ReadRasters
from dicogis.georeaders.read_vector_flat_dataset import ReadVectorFlatDataset
from dicogis.georeaders.read_vector_flat_geodatabase import ReadFlatDatabase
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDataset,
    MetaRasterDataset,
    MetaVectorDataset,
)
from dicogis.tracking.scan import record_dataset
from dicogis.tracking.tracker import ScanTracker
from dicogis.utils.paths import absolute_path

# ProgressReporter used to be defined here; it now lives in a GDAL-free module
# so dicogis.listing can use it too (this module imports GDAL-backed readers
# above). Re-exported for backward compatibility with existing imports.
from dicogis.utils.progress import (  # noqa: F401
    OperationCanceled,
    ProgressReporter,
    raise_if_canceled,
)
from dicogis.utils.texts import TextsManager
from dicogis.utils.utils import Utilities


if TYPE_CHECKING:
    from dicogis.georeaders.base_georeader import GeoReaderBase


# ##############################################################################
# ############ Globals ############
# #################################

txt_manager = TextsManager()
utils_global = Utilities()

# LOG
logger = logging.getLogger(__name__)

# ############################################################################
# ########## Functions #############
# ##################################


def _reading_outcome(
    dataset_to_process: "DatasetToProcess", metadataset: MetaDataset | None
) -> str:
    """Log message of a dataset read: a dataset GDAL couldn't open is read without
    raising, but not successfully.

    Args:
        dataset_to_process: dataset read
        metadataset: its metadata

    Returns:
        log message
    """
    if getattr(metadataset, "processing_succeeded", None) is False:
        return (
            f"Reading {dataset_to_process.file_path}: flagged as failed "
            f"({metadataset.processing_error_type}: "
            f"{metadataset.processing_error_msg})"
        )
    return f"Reading {dataset_to_process.file_path} succeeded."


# ##############################################################################
# ############ Classes ############
# #################################


@dataclass
class DatasetToProcess:
    """Model of a geofile to process."""

    file_path: Path
    file_format: str
    georeader: object
    processed: bool = False
    process_error: str | None = None
    exported: bool = False
    export_error: str | None = None

    @property
    def file_name(self) -> str:
        """Name of the dataset file, without its folders, to keep progress
        messages short.

        file_path is typed as a Path but the listing actually provides plain
        strings (os.path.join), so both are accepted.

        Returns:
            file name, extension included
        """
        return Path(self.file_path).name


class ProcessingFiles:
    """Geofiles processor."""

    MATRIX_FORMAT_GEOREADER = {
        "dxf": ReadCadDxf,
        "esri_shapefile": ReadVectorFlatDataset,
        "file_geodatabase_esri": ReadFlatDatabase,
        "file_geodatabase_spatialite": ReadFlatDatabase,
        "file_geodatabase_geopackage": ReadFlatDatabase,
        "geotiff": ReadRasters,
        "gxt": ReadVectorFlatDataset,
        "geojson": ReadVectorFlatDataset,
        "gml": ReadVectorFlatDataset,
        "kml": ReadVectorFlatDataset,
        "mapinfo_tab": ReadVectorFlatDataset,
        "raster": ReadRasters,
    }

    # metadataset model matching each georeader's dataset_type, to describe a
    # dataset whose reading failed (see read_dataset())
    MATRIX_DATASET_TYPE_METADATASET: dict[str, type[MetaDataset]] = {
        "flat_cad": MetaVectorDataset,
        "flat_database": MetaDatabaseFlat,
        "flat_raster": MetaRasterDataset,
        "flat_vector": MetaVectorDataset,
    }

    def __init__(
        self,
        serializer: MetadatasetSerializerBase,
        localized_strings: dict | None,
        # input lists of files to process
        li_cdao: Iterable | None,
        li_dxf: Iterable | None,
        li_flat_geodatabase_esri_filegdb: Iterable | None,
        li_flat_geodatabase_geopackage: Iterable | None,
        li_flat_geodatabase_spatialite: Iterable | None,
        li_geojson: Iterable | None,
        li_gxt: Iterable | None,
        li_gml: Iterable | None,
        li_kml: Iterable | None,
        li_mapinfo_tab: Iterable | None,
        li_shapefiles: Iterable | None,
        li_vectors: Iterable | None,
        li_rasters: Iterable | None,
        li_file_databases: Iterable | None,
        # options
        opt_analyze_esri_filegdb: bool = True,
        opt_analyze_geojson: bool = True,
        opt_analyze_geopackage: bool = True,
        opt_analyze_gml: bool = True,
        opt_analyze_gxt: bool = True,
        opt_analyze_kml: bool = True,
        opt_analyze_mapinfo_tab: bool = True,
        opt_analyze_raster: bool = True,
        opt_analyze_cdao: bool = True,
        opt_analyze_shapefiles: bool = True,
        opt_analyze_spatialite: bool = True,
        # progress
        progress_reporter: ProgressReporter | None = None,
        # misc
        opt_quick_fail: bool = False,
        opt_hash_features: bool = False,
    ) -> None:
        self.serializer = serializer

        # List of files
        self.li_dxf = li_dxf
        self.li_flat_geodatabase_esri_filegdb = li_flat_geodatabase_esri_filegdb
        self.li_flat_geodatabase_geopackage = li_flat_geodatabase_geopackage
        self.li_flat_geodatabase_spatialite = li_flat_geodatabase_spatialite
        self.li_geojson = li_geojson
        self.li_gxt = li_gxt
        self.li_gml = li_gml
        self.li_kml = li_kml
        self.li_mapinfo_tab = li_mapinfo_tab
        self.li_shapefiles = li_shapefiles

        # list by family (= output tab)
        self.li_cdao = li_cdao
        self.li_file_databases = li_file_databases
        self.li_rasters = li_rasters
        self.li_vectors = li_vectors

        # Analisis options
        self.opt_analyze_esri_filegdb = opt_analyze_esri_filegdb
        self.opt_analyze_geojson = opt_analyze_geojson
        self.opt_analyze_gml = opt_analyze_gml
        self.opt_analyze_gxt = opt_analyze_gxt
        self.opt_analyze_kml = opt_analyze_kml
        self.opt_analyze_mapinfo_tab = opt_analyze_mapinfo_tab
        self.opt_analyze_raster = opt_analyze_raster
        self.opt_analyze_cdao = opt_analyze_cdao
        self.opt_analyze_shapefiles = opt_analyze_shapefiles
        self.opt_analyze_spatialite = opt_analyze_spatialite
        self.opt_analyze_esri_filegdb = opt_analyze_esri_filegdb
        self.opt_analyze_geojson = opt_analyze_geojson
        self.opt_analyze_gml = opt_analyze_gml
        self.opt_analyze_gxt = opt_analyze_gxt
        self.opt_analyze_kml = opt_analyze_kml
        self.opt_analyze_mapinfo_tab = opt_analyze_mapinfo_tab
        self.opt_analyze_raster = opt_analyze_raster
        self.opt_analyze_cdao = opt_analyze_cdao
        self.opt_analyze_shapefiles = opt_analyze_shapefiles
        self.opt_analyze_geopackage = opt_analyze_geopackage

        # others
        self.opt_quick_fail = opt_quick_fail
        # sign the objects of the vector datasets, see GeoReaderBase.hash_features
        self.opt_hash_features = opt_hash_features
        self.total_files: int | None = None
        self.li_files_to_process: list[DatasetToProcess | None] = []
        self.localized_strings = localized_strings
        if self.localized_strings is None:
            self.localized_strings = txt_manager.load_texts(language_code=getlocale())

        # progress
        self.progress_reporter = progress_reporter

    def analyzed_formats(self) -> set[str]:
        """Formats analyzed, as named in the processing queue.

        Returns:
            formats whose analysis is enabled, found in the folder or not
        """
        format_options = {
            "dxf": self.opt_analyze_cdao,
            "esri_shapefile": self.opt_analyze_shapefiles,
            "file_geodatabase_esri": self.opt_analyze_esri_filegdb,
            "file_geodatabase_geopackage": self.opt_analyze_geopackage,
            "file_geodatabase_spatialite": self.opt_analyze_spatialite,
            "geojson": self.opt_analyze_geojson,
            "gml": self.opt_analyze_gml,
            "gxt": self.opt_analyze_gxt,
            "kml": self.opt_analyze_kml,
            "mapinfo_tab": self.opt_analyze_mapinfo_tab,
            "raster": self.opt_analyze_raster,
        }
        return {name for name, analyzed in format_options.items() if analyzed}

    def process_datasets_in_queue(self, tracker: ScanTracker | None = None) -> None:
        """Process datasets in queue.

        Args:
            tracker: tracker of the scan, recording each dataset read. Defaults to
                None (untracked).

        Raises:
            OperationCanceled: if the progress reporter asked to stop. Raised
                only after post_serializing(), so whatever was processed
                before the cancellation is still written to the output file.
        """
        canceled = False
        for geofile in self.li_files_to_process:
            # cooperative cancellation: checked between datasets, the only
            # place we can stop without leaving a half-read dataset behind
            if (
                self.progress_reporter is not None
                and self.progress_reporter.is_canceled()
            ):
                logger.info(
                    "Processing canceled: stopping after "
                    f"{self.li_files_to_process.index(geofile)} dataset(s)."
                )
                canceled = True
                break

            if geofile.processed is True:
                logger.warning(f"File has already been processed: {geofile.file_path}")
            else:
                # extract dataset metadata
                geofile, metadataset = self.read_dataset(dataset_to_process=geofile)
                if metadataset is None:
                    logger.error(
                        f"Reading {geofile.file_path} failed. It can't be serialized."
                    )
                else:
                    record_dataset(tracker, metadataset, geofile.file_format)
                    # storing informations into the output file
                    geofile, metadataset = self.export_metadataset(
                        dataset_to_process=geofile,
                        metadataset_to_serialize=metadataset,
                    )

            # exactly one step per dataset, whatever its outcome: the counter
            # counts datasets, and count_files_to_process() is its maximum
            self.update_progress(increment_counter=True)

        # save what has been processed so far, cancellation included
        self.serializer.post_serializing()

        if canceled:
            raise OperationCanceled()

    def new_georeader(self, dataset_to_process: DatasetToProcess) -> "GeoReaderBase":
        """Reader of a dataset, set up with the options of the processing.

        Args:
            dataset_to_process: dataset to read

        Returns:
            reader of its format
        """
        georeader = dataset_to_process.georeader(
            localized_strings=self.localized_strings
        )
        georeader.hash_features = self.opt_hash_features
        return georeader

    def read_dataset(
        self, dataset_to_process: DatasetToProcess
    ) -> tuple[DatasetToProcess, MetaDataset | None]:
        """Read dataset and store into metadataset.

        Args:
            dataset_to_process: dataset path or URI to read

        Returns:
            dataset and metadataset, flagged as failed (processing_succeeded is
            False) if reading raised
        """
        metadataset = None

        self.update_progress(
            message_to_display=f"Reading {dataset_to_process.file_name}..."
        )
        if self.opt_quick_fail:
            metadataset = self.new_georeader(dataset_to_process).infos_dataset(
                source_path=str(absolute_path(dataset_to_process.file_path)),
            )
            logger.debug(_reading_outcome(dataset_to_process, metadataset))
            self.update_progress(
                message_to_display=f"Reading {dataset_to_process.file_name}: OK"
            )
            dataset_to_process.processed = True
            return dataset_to_process, metadataset

        georeader = None
        try:
            georeader = self.new_georeader(dataset_to_process)
            metadataset = georeader.infos_dataset(
                source_path=str(absolute_path(dataset_to_process.file_path)),
            )
            logger.debug(_reading_outcome(dataset_to_process, metadataset))
            self.update_progress(
                message_to_display=f"Reading {dataset_to_process.file_name}: OK"
            )
            dataset_to_process.processed = True
        except Exception as err:
            self.update_progress(
                message_to_display=f"Reading {dataset_to_process.file_name}: FAIL"
            )
            logger.error(
                f"Reading {dataset_to_process.file_path} "
                f"(format: {dataset_to_process.file_format}) failed. Trace: {err}"
            )
            dataset_to_process.processed = True
            dataset_to_process.process_error = err
            # still described in the output, flagged as failed, rather than
            # silently missing from it
            metadataset = self.failed_metadataset(
                dataset_to_process=dataset_to_process,
                dataset_type=getattr(georeader, "dataset_type", None),
                error=err,
            )

        return dataset_to_process, metadataset

    def failed_metadataset(
        self,
        dataset_to_process: DatasetToProcess,
        dataset_type: str | None,
        error: Exception,
    ) -> MetaDataset:
        """Describe a dataset whose reading raised, so that it can be serialized
        as an error (e.g. a highlighted row in its Excel sheet).

        Args:
            dataset_to_process: dataset which failed to be read
            dataset_type: dataset_type of the georeader used, picking the model
            error: exception raised while reading

        Returns:
            metadataset with name, path and error filled, processing_succeeded False
        """
        dataset_path = absolute_path(dataset_to_process.file_path)
        metadataset_model = self.MATRIX_DATASET_TYPE_METADATASET.get(
            dataset_type, MetaDataset
        )
        return metadataset_model(
            name=dataset_path.stem,
            path=dataset_path,
            parent_folder_name=dataset_path.parent.name,
            dataset_type=dataset_type,
            processing_succeeded=False,
            processing_error_type=type(error).__name__,
            processing_error_msg=str(error),
        )

    def export_metadataset(
        self,
        dataset_to_process: DatasetToProcess,
        metadataset_to_serialize: MetaDataset,
    ) -> tuple[DatasetToProcess, MetaDataset | None]:
        """Serialize metadataset in a generic way.

        Args:
            dataset_to_process: dataset to process used to store status
            metadataset_to_serialize: metadataset to serialize

        Returns:
            dataset to process, metadataset or None if something went wrong
        """
        self.update_progress(
            message_to_display="Exporting metadata of "
            f"{dataset_to_process.file_name}..."
        )
        if self.opt_quick_fail:
            # writing to the Excel file
            self.serializer.serialize_metadaset(metadataset=metadataset_to_serialize)
            self.update_progress(
                message_to_display="Exporting metadata of "
                f"{dataset_to_process.file_name}: OK"
            )
            logger.debug(f"Exporting metadata of {dataset_to_process.file_path}: OK")
            dataset_to_process.exported = True
            return dataset_to_process, metadataset_to_serialize

        try:
            # writing to the Excel file
            self.serializer.serialize_metadaset(metadataset=metadataset_to_serialize)
            self.update_progress(
                message_to_display="Exporting metadata of "
                f"{dataset_to_process.file_name}: OK"
            )
            logger.debug(f"Exporting metadata of {dataset_to_process.file_path}: OK")
            dataset_to_process.exported = True
        except Exception as err:
            self.update_progress(
                message_to_display="Exporting metadata of "
                f"{dataset_to_process.file_name}: FAIL"
            )
            dataset_to_process.exported = False
            dataset_to_process.export_error = err
            logger.error(
                f"Exporting metadata of {dataset_to_process.file_path} failed. "
                f"Trace: {err}"
            )

        return dataset_to_process, metadataset_to_serialize

    def add_files_to_process_queue(
        self, list_of_datasets: list, dataset_format: str
    ) -> list[DatasetToProcess]:
        """Add dataset to the processing queue.

        Args:
            list_of_datasets: list of datasets where to register the dataets
            dataset_format: _description_

        Returns:
            list of files to process
        """
        out_list: list = []

        for geofile in list_of_datasets:
            out_list.append(
                DatasetToProcess(
                    file_path=geofile,
                    file_format=dataset_format,
                    georeader=self.MATRIX_FORMAT_GEOREADER.get(dataset_format),
                )
            )

        self.li_files_to_process.extend(out_list)
        logger.debug(
            f"{len(out_list)} files (format: {dataset_format}) added to the "
            "process queue."
        )
        return out_list

    def count_files_to_process(self) -> int:
        """Count number of files to process.

        Returns:
            total of files to process
        """
        total_files: int = 0
        if self.opt_analyze_shapefiles and len(self.li_shapefiles):
            total_files += len(self.li_shapefiles)
            self.serializer.pre_serializing(has_vector=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_shapefiles, dataset_format="esri_shapefile"
            )

        if self.opt_analyze_mapinfo_tab and len(self.li_mapinfo_tab):
            total_files += len(self.li_mapinfo_tab)
            self.serializer.pre_serializing(has_vector=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_mapinfo_tab, dataset_format="mapinfo_tab"
            )

        if self.opt_analyze_kml and len(self.li_kml):
            total_files += len(self.li_kml)
            self.serializer.pre_serializing(has_vector=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_kml, dataset_format="kml"
            )

        if self.opt_analyze_gml and len(self.li_gml):
            total_files += len(self.li_gml)
            self.serializer.pre_serializing(has_vector=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_gml, dataset_format="gml"
            )

        if self.opt_analyze_geojson and len(self.li_geojson):
            total_files += len(self.li_geojson)
            self.serializer.pre_serializing(has_vector=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_geojson, dataset_format="geojson"
            )

        if self.opt_analyze_gxt and len(self.li_gxt):
            total_files += len(self.li_gxt)
            self.serializer.pre_serializing(has_vector=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_gxt, dataset_format="gxt"
            )

        # GeoTIFFs included: the listing already merges them into the rasters
        if self.opt_analyze_raster and len(self.li_rasters):
            total_files += len(self.li_rasters)
            self.serializer.pre_serializing(has_raster=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_rasters, dataset_format="raster"
            )

        if self.opt_analyze_esri_filegdb and len(self.li_flat_geodatabase_esri_filegdb):
            total_files += len(self.li_flat_geodatabase_esri_filegdb)
            self.serializer.pre_serializing(has_filedb=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_flat_geodatabase_esri_filegdb,
                dataset_format="file_geodatabase_esri",
            )

        if self.opt_analyze_geopackage and len(self.li_flat_geodatabase_geopackage):
            total_files += len(self.li_flat_geodatabase_geopackage)
            self.serializer.pre_serializing(has_filedb=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_flat_geodatabase_geopackage,
                dataset_format="file_geodatabase_geopackage",
            )

        if self.opt_analyze_spatialite and len(self.li_flat_geodatabase_spatialite):
            total_files += len(self.li_flat_geodatabase_spatialite)
            self.serializer.pre_serializing(has_filedb=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_flat_geodatabase_spatialite,
                dataset_format="file_geodatabase_spatialite",
            )

        if self.opt_analyze_cdao and len(self.li_cdao):
            total_files += len(self.li_cdao)
            self.serializer.pre_serializing(has_cad=1)
            self.add_files_to_process_queue(
                list_of_datasets=self.li_cdao, dataset_format="dxf"
            )

        self.total_files = total_files
        return total_files

    def update_progress(
        self, message_to_display: str | None = None, increment_counter: bool = False
    ):
        """Helper method to update progress bar/status/counter.

        Args:
            message_to_display: message to display. Defaults to None.
            increment_counter: option to increment progress counter. Defaults to False.
        """
        if self.progress_reporter is None:
            return
        if message_to_display is not None:
            self.progress_reporter.set_message(message_to_display)
        if increment_counter:
            self.progress_reporter.increment()
