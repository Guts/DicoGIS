#! python3  # noqa: E265


"""
:Name: Workers
:Purpose: QThread-based workers running long tasks off the GUI thread, plus a
    Qt-signal-based implementation of the ProgressReporter protocol.
:Author: Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
import threading
from collections.abc import Callable
from pathlib import Path

# project
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.georeaders.process_files import ProcessingFiles
from dicogis.georeaders.read_postgis import ReadPostGIS
from dicogis.listing.geodata_listing import find_geodata_files
from dicogis.ui.qt_compat.QtCore import QObject, pyqtSignal
from dicogis.utils.progress import OperationCanceled, ProgressReporter


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Classes ###############
# ##################################


class QtProgressReporter(QObject):
    """Qt-signal-based implementation of the ProgressReporter protocol.

    Safe to instanciate and drive from a worker thread: signals emitted here are
    delivered to slots connected from the GUI thread through Qt's automatic
    cross-thread queued connections.
    """

    message_changed = pyqtSignal(str)
    progress_incremented = pyqtSignal(int)
    total_changed = pyqtSignal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        """Initialize the progress reporter."""
        super().__init__(parent)
        self._count = 0
        self._count_lock = threading.Lock()
        self._cancel_requested = threading.Event()

    def set_message(self, message: str) -> None:
        """Update the currently displayed status message."""
        self.message_changed.emit(message)

    def increment(self, amount: int = 1) -> None:
        """Increment the progress counter."""
        with self._count_lock:
            self._count += amount
            current_count = self._count
        self.progress_incremented.emit(current_count)

    def set_total(self, total: int) -> None:
        """Set the total/maximum value of the progress counter."""
        self.total_changed.emit(total)

    def request_cancel(self) -> None:
        """Ask the running operation to stop at its next cancellation check.

        Called from the GUI thread (a cancel button); the operation itself
        polls is_canceled() from its own thread(s), hence the Event.
        """
        self._cancel_requested.set()

    def is_canceled(self) -> bool:
        """Whether a cancellation has been requested."""
        return self._cancel_requested.is_set()


class FolderScanWorker(QObject):
    """Worker listing geodata files under a folder structure, off the GUI thread."""

    status_message = pyqtSignal(str)
    finished = pyqtSignal(tuple)
    error = pyqtSignal(str)
    canceled = pyqtSignal()

    def __init__(
        self,
        target_folder: str | Path,
        parallel_scan: bool = False,
        max_workers: int | None = None,
        progress_reporter: ProgressReporter | None = None,
        parent: QObject | None = None,
    ) -> None:
        """Initialize the worker.

        Args:
            target_folder: folder to walk into to look for geographic datasets.
            parallel_scan: see find_geodata_files()' parallel_scan argument.
            max_workers: see find_geodata_files()' max_workers argument.
            progress_reporter: see find_geodata_files()' progress_reporter
                argument. Also what makes the scan cancellable.
            parent: Qt parent object.
        """
        super().__init__(parent)
        self.target_folder = target_folder
        self.parallel_scan = parallel_scan
        self.max_workers = max_workers
        self.progress_reporter = progress_reporter

    def run(self) -> None:
        """Run the folder scan and emit the resulting lists of files."""
        try:
            self.status_message.emit(f"Scanning: {self.target_folder}")
            result = find_geodata_files(
                start_folder=self.target_folder,
                parallel_scan=self.parallel_scan,
                max_workers=self.max_workers,
                progress_reporter=self.progress_reporter,
            )
            self.finished.emit(result)
        except OperationCanceled:
            logger.info(f"Folder scan canceled: {self.target_folder}")
            self.canceled.emit()
        except Exception as err:
            logger.error(f"Folder scan failed. Trace: {err}")
            self.error.emit(str(err))


class ProcessingWorker(QObject):
    """Worker processing a queue of geodata files, off the GUI thread."""

    finished = pyqtSignal(int)
    error = pyqtSignal(str)
    canceled = pyqtSignal()

    def __init__(
        self, processor: ProcessingFiles, parent: QObject | None = None
    ) -> None:
        """Initialize the worker.

        Args:
            processor: pre-configured files processor to run. It's cancelled
                through the progress reporter it was built with.
            parent: Qt parent object.
        """
        super().__init__(parent)
        self.processor = processor

    def run(self) -> None:
        """Run the files processing and emit the total number of files processed."""
        try:
            self.processor.process_datasets_in_queue()
            self.finished.emit(self.processor.total_files or 0)
        except OperationCanceled:
            # whatever was processed before the cancellation has still been
            # written out by process_datasets_in_queue()
            logger.info("Files processing canceled.")
            self.canceled.emit()
        except Exception as err:
            logger.error(f"Files processing failed. Trace: {err}")
            self.error.emit(str(err))


class PostgisProcessingWorker(QObject):
    """Worker processing PostGIS tables/views, off the GUI thread."""

    finished = pyqtSignal(int)
    error = pyqtSignal(str)
    canceled = pyqtSignal()

    def __init__(
        self,
        sgbd_reader: ReadPostGIS,
        serializer: MetadatasetSerializerBase,
        progress_reporter: ProgressReporter | None = None,
        parent: QObject | None = None,
    ) -> None:
        """Initialize the worker.

        Args:
            sgbd_reader: pre-connected PostGIS reader.
            serializer: output serializer to write metadata into.
            progress_reporter: progress reporter to notify. Defaults to None.
            parent: Qt parent object.
        """
        super().__init__(parent)
        self.sgbd_reader = sgbd_reader
        self.serializer = serializer
        self.progress_reporter = progress_reporter

    def run(self) -> None:
        """Iterate over PostGIS layers, serialize their metadata and emit progress."""
        try:
            # but the tables of the ignored schemas
            layers = self.sgbd_reader.layers()
            total_layers = len(layers)
            if self.progress_reporter is not None:
                self.progress_reporter.set_total(total_layers)

            canceled = False
            for idx_layer, layer in enumerate(layers):
                # cooperative cancellation, between two layers
                if (
                    self.progress_reporter is not None
                    and self.progress_reporter.is_canceled()
                ):
                    logger.info(
                        f"PostGIS processing canceled after {idx_layer} layer(s)."
                    )
                    canceled = True
                    break

                if self.progress_reporter is not None:
                    self.progress_reporter.set_message(f"Reading: {layer.GetName()}")
                metadataset = self.sgbd_reader.infos_dataset(layer)
                logger.debug(f"Table examined: {metadataset.name}")
                self.serializer.serialize_metadaset(metadataset=metadataset)
                logger.debug(f"Layer metadata stored into workbook: {metadataset.name}")
                if self.progress_reporter is not None:
                    self.progress_reporter.increment()

            # save what has been serialized so far, cancellation included
            self.serializer.post_serializing()
            if canceled:
                self.canceled.emit()
            else:
                self.finished.emit(total_layers)
        except Exception as err:
            logger.error(f"PostGIS processing failed. Trace: {err}")
            self.error.emit(str(err))
        finally:
            self.sgbd_reader.close()


class PublishWorker(QObject):
    """Worker running a publication off the GUI thread, whatever the catalog."""

    finished = pyqtSignal(object)  # PublishReport
    error = pyqtSignal(str)

    def __init__(
        self,
        publish_function: Callable[[], object],
        parent: QObject | None = None,
    ) -> None:
        """Initialize the worker.

        Args:
            publish_function: runs the publication and returns its PublishReport.
            parent: Qt parent object.
        """
        super().__init__(parent)
        self.publish_function = publish_function

    def run(self) -> None:
        """Run the publication and emit the resulting report."""
        try:
            self.finished.emit(self.publish_function())
        except Exception as err:
            logger.error(f"Publication failed. Trace: {err}")
            self.error.emit(str(err))
