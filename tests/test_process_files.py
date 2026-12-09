#! python3  # noqa E265

"""
Usage from the repo root folder:

.. code-block:: bash
    # for whole tests
    python -m unittest tests.test_process_files
    # for specific test
    python -m unittest tests.test_process_files.TestReadDataset.test_success_marks_processed_and_returns_metadataset
"""

# standard library
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock

# project
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.export.to_xlsx import MetadatasetSerializerXlsx

# ProgressReporter now lives in dicogis.utils.progress but must stay importable
# from here: it was part of this module's public surface (see test below).
from dicogis.georeaders.process_files import (
    DatasetToProcess,
    ProcessingFiles,
    ProgressReporter,
)
from dicogis.listing.geodata_listing import find_geodata_files
from dicogis.models.metadataset import MetaDataset, MetaVectorDataset
from dicogis.utils.progress import (
    OperationCanceled,
    ProgressReporter as ProgressReporterCanonical,
)
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals #############
# ################################


class FakeSerializer(MetadatasetSerializerBase):
    """In-memory serializer recording calls instead of writing any file."""

    def __init__(self, fail_on_serialize: bool = False):
        super().__init__(localized_strings={})
        self.fail_on_serialize = fail_on_serialize
        self.pre_serializing_calls: list[dict] = []
        self.serialize_calls: list[MetaDataset] = []
        self.post_serializing_call_count = 0

    def pre_serializing(self, **kwargs):
        self.pre_serializing_calls.append(kwargs)

    def post_serializing(self, **kwargs):
        self.post_serializing_call_count += 1

    def serialize_metadaset(self, metadataset: MetaDataset) -> None:
        if self.fail_on_serialize:
            raise RuntimeError("boom exporting dataset")
        self.serialize_calls.append(metadataset)


class SucceedingGeoReader:
    """Fake georeader returning a canned MetaDataset."""

    def __init__(self, localized_strings: dict | None = None) -> None:
        self.localized_strings = localized_strings

    def infos_dataset(self, source_path: str) -> MetaDataset:
        return MetaDataset(name=source_path)


class FailingGeoReader:
    """Fake georeader that always raises while reading."""

    dataset_type = "flat_vector"

    def __init__(self, localized_strings: dict | None = None) -> None:
        self.localized_strings = localized_strings

    def infos_dataset(self, source_path: str) -> MetaDataset:
        raise RuntimeError("boom reading dataset")


class FailingRasterGeoReader(FailingGeoReader):
    """Fake raster georeader that always raises while reading."""

    dataset_type = "flat_raster"


def _make_processor(serializer: MetadatasetSerializerBase | None = None, **overrides):
    """Build a ProcessingFiles with every file-list empty by default."""
    kwargs = dict(
        serializer=serializer if serializer is not None else FakeSerializer(),
        localized_strings={},
        li_cdao=[],
        li_dxf=[],
        li_flat_geodatabase_esri_filegdb=[],
        li_flat_geodatabase_geopackage=[],
        li_flat_geodatabase_spatialite=[],
        li_geojson=[],
        li_gxt=[],
        li_gml=[],
        li_kml=[],
        li_mapinfo_tab=[],
        li_shapefiles=[],
        li_vectors=[],
        li_rasters=[],
        li_file_databases=[],
    )
    kwargs.update(overrides)
    return ProcessingFiles(**kwargs)


# ############################################################################
# ########## Classes #############
# ################################


class TestDatasetToProcess(unittest.TestCase):
    """Test the DatasetToProcess model."""

    def test_file_name_from_a_string_path(self):
        """The listing provides plain strings (os.path.join), not Paths."""
        dataset = DatasetToProcess(
            file_path=str(Path("data", "vectors", "parcels.shp")),
            file_format="esri_shapefile",
            georeader=MagicMock(),
        )

        self.assertEqual(dataset.file_name, "parcels.shp")

    def test_file_name_from_a_path(self):
        dataset = DatasetToProcess(
            file_path=Path("data", "vectors", "parcels.shp"),
            file_format="esri_shapefile",
            georeader=MagicMock(),
        )

        self.assertEqual(dataset.file_name, "parcels.shp")


class TestReadDataset(unittest.TestCase):
    """Test ProcessingFiles.read_dataset()."""

    def test_success_marks_processed_and_returns_metadataset(self):
        """A successful read marks the dataset processed and returns metadata."""
        processor = _make_processor()
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
        )

        result_dataset, metadataset = processor.read_dataset(dataset_to_process=dataset)

        self.assertTrue(result_dataset.processed)
        self.assertIsNone(result_dataset.process_error)
        self.assertIsInstance(metadataset, MetaDataset)

    def test_georeader_gets_the_run_localized_strings(self):
        """Readers write their error messages in the run's language (--language
        or the GUI's), not in the system locale's."""
        for quick_fail in (True, False):
            with self.subTest(quick_fail=quick_fail):
                localized_strings = {"err_corrupt": "Fichier corrompu"}
                processor = _make_processor(
                    localized_strings=localized_strings, opt_quick_fail=quick_fail
                )
                georeader = MagicMock()
                dataset = DatasetToProcess(
                    file_path="parcels.shp",
                    file_format="esri_shapefile",
                    georeader=georeader,
                )

                processor.read_dataset(dataset_to_process=dataset)

                georeader.assert_called_once_with(localized_strings=localized_strings)

    def test_georeader_signs_the_objects_when_asked_for(self):
        for hash_features in (True, False):
            with self.subTest(hash_features=hash_features):
                processor = _make_processor(opt_hash_features=hash_features)
                georeader = MagicMock()
                dataset = DatasetToProcess(
                    file_path="parcels.shp",
                    file_format="esri_shapefile",
                    georeader=georeader,
                )

                processor.read_dataset(dataset_to_process=dataset)

                self.assertIs(georeader.return_value.hash_features, hash_features)

    def test_failure_is_caught_and_recorded_when_not_quick_fail(self):
        """A reading error is swallowed: dataset is marked processed with an error."""
        processor = _make_processor(opt_quick_fail=False)
        dataset = DatasetToProcess(
            file_path="broken.shp",
            file_format="esri_shapefile",
            georeader=FailingGeoReader,
        )

        result_dataset, metadataset = processor.read_dataset(dataset_to_process=dataset)

        self.assertTrue(result_dataset.processed)
        self.assertIsNotNone(result_dataset.process_error)
        # described as a failed dataset, rather than dropped from the output
        self.assertIsInstance(metadataset, MetaVectorDataset)
        self.assertEqual(metadataset.dataset_type, "flat_vector")
        self.assertEqual(metadataset.name, "broken")
        self.assertEqual(metadataset.parent_folder_name, Path.cwd().name)
        self.assertIs(metadataset.processing_succeeded, False)
        self.assertEqual(metadataset.processing_error_type, "RuntimeError")
        self.assertEqual(metadataset.processing_error_msg, "boom reading dataset")

    def test_quick_fail_propagates_exception(self):
        """With opt_quick_fail, a reading error is not caught."""
        processor = _make_processor(opt_quick_fail=True)
        dataset = DatasetToProcess(
            file_path="broken.shp",
            file_format="esri_shapefile",
            georeader=FailingGeoReader,
        )

        with self.assertRaises(RuntimeError):
            processor.read_dataset(dataset_to_process=dataset)

    def test_works_without_a_progress_reporter(self):
        """No progress_reporter configured must not raise."""
        processor = _make_processor(progress_reporter=None)
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
        )

        # should not raise
        processor.read_dataset(dataset_to_process=dataset)

    def test_progress_reporter_receives_messages_but_no_increment(self):
        """A configured progress_reporter gets the phase messages.

        It is not incremented here: the counter counts datasets, and
        process_datasets_in_queue() steps it once per dataset. Incrementing
        on each successful phase, as this used to, advanced it twice per
        dataset -- against a maximum of one per dataset.
        """
        reporter = MagicMock()
        processor = _make_processor(progress_reporter=reporter)
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
        )

        processor.read_dataset(dataset_to_process=dataset)

        self.assertGreaterEqual(reporter.set_message.call_count, 2)
        reporter.increment.assert_not_called()


class TestExportMetadataset(unittest.TestCase):
    """Test ProcessingFiles.export_metadataset()."""

    def test_success_calls_serializer_and_marks_exported(self):
        """A successful export marks the dataset exported and serializes it."""
        serializer = FakeSerializer()
        processor = _make_processor(serializer=serializer)
        dataset = DatasetToProcess(
            file_path="parcels.shp", file_format="esri_shapefile", georeader=object
        )
        metadataset = MetaDataset(name="parcels")

        result_dataset, _ = processor.export_metadataset(
            dataset_to_process=dataset, metadataset_to_serialize=metadataset
        )

        self.assertTrue(result_dataset.exported)
        self.assertEqual(serializer.serialize_calls, [metadataset])

    def test_quick_fail_propagates_exception(self):
        """With opt_quick_fail, a serialization error is not caught."""
        serializer = FakeSerializer(fail_on_serialize=True)
        processor = _make_processor(serializer=serializer, opt_quick_fail=True)
        dataset = DatasetToProcess(
            file_path="parcels.shp", file_format="esri_shapefile", georeader=object
        )

        with self.assertRaises(RuntimeError):
            processor.export_metadataset(
                dataset_to_process=dataset,
                metadataset_to_serialize=MetaDataset(name="parcels"),
            )

    def test_failure_sets_exported_false_and_records_export_error(self):
        """On export failure, exported stays False and export_error holds
        the exception (previously exported was overwritten with the
        exception instance instead, and export_error was never set)."""
        serializer = FakeSerializer(fail_on_serialize=True)
        processor = _make_processor(serializer=serializer, opt_quick_fail=False)
        dataset = DatasetToProcess(
            file_path="parcels.shp", file_format="esri_shapefile", georeader=object
        )

        result_dataset, _ = processor.export_metadataset(
            dataset_to_process=dataset,
            metadataset_to_serialize=MetaDataset(name="parcels"),
        )

        self.assertFalse(result_dataset.exported)
        self.assertIsInstance(result_dataset.export_error, RuntimeError)


class TestProgressMessages(unittest.TestCase):
    """Reading and exporting report the same message pattern, in both modes:
    "<step> <file name>..." then "<step> <file name>: OK" or ": FAIL"."""

    @staticmethod
    def _dataset(georeader: type = SucceedingGeoReader) -> DatasetToProcess:
        # a string, as the listing provides: messages show the name only
        return DatasetToProcess(
            file_path=str(Path("data", "parcels.shp")),
            file_format="esri_shapefile",
            georeader=georeader,
        )

    @staticmethod
    def _messages(reporter: MagicMock) -> list[str]:
        return [call.args[0] for call in reporter.set_message.call_args_list]

    def test_reading_messages(self):
        for quick_fail in (True, False):
            with self.subTest(quick_fail=quick_fail):
                reporter = MagicMock()
                processor = _make_processor(
                    progress_reporter=reporter, opt_quick_fail=quick_fail
                )

                processor.read_dataset(dataset_to_process=self._dataset())

                self.assertEqual(
                    self._messages(reporter),
                    ["Reading parcels.shp...", "Reading parcels.shp: OK"],
                )

    def test_reading_failure_message(self):
        reporter = MagicMock()
        processor = _make_processor(progress_reporter=reporter, opt_quick_fail=False)

        processor.read_dataset(dataset_to_process=self._dataset(FailingGeoReader))

        self.assertEqual(
            self._messages(reporter),
            ["Reading parcels.shp...", "Reading parcels.shp: FAIL"],
        )

    def test_export_messages(self):
        for quick_fail in (True, False):
            with self.subTest(quick_fail=quick_fail):
                reporter = MagicMock()
                processor = _make_processor(
                    serializer=FakeSerializer(),
                    progress_reporter=reporter,
                    opt_quick_fail=quick_fail,
                )

                processor.export_metadataset(
                    dataset_to_process=self._dataset(),
                    metadataset_to_serialize=MetaDataset(name="parcels"),
                )

                self.assertEqual(
                    self._messages(reporter),
                    [
                        "Exporting metadata of parcels.shp...",
                        "Exporting metadata of parcels.shp: OK",
                    ],
                )

    def test_export_failure_message(self):
        reporter = MagicMock()
        processor = _make_processor(
            serializer=FakeSerializer(fail_on_serialize=True),
            progress_reporter=reporter,
            opt_quick_fail=False,
        )

        processor.export_metadataset(
            dataset_to_process=self._dataset(),
            metadataset_to_serialize=MetaDataset(name="parcels"),
        )

        self.assertEqual(
            self._messages(reporter),
            [
                "Exporting metadata of parcels.shp...",
                "Exporting metadata of parcels.shp: FAIL",
            ],
        )


class TestProcessDatasetsInQueue(unittest.TestCase):
    """Test ProcessingFiles.process_datasets_in_queue()."""

    def test_already_processed_dataset_is_skipped(self):
        """A dataset already marked processed is left untouched."""
        serializer = FakeSerializer()
        processor = _make_processor(serializer=serializer)
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
            processed=True,
        )
        processor.li_files_to_process = [dataset]

        processor.process_datasets_in_queue()

        self.assertEqual(serializer.serialize_calls, [])
        self.assertEqual(serializer.post_serializing_call_count, 1)

    def test_dataset_that_fails_to_read_is_exported_as_an_error(self):
        """When reading fails, the dataset still reaches the output, flagged
        as failed, instead of silently disappearing from it."""
        serializer = FakeSerializer()
        processor = _make_processor(serializer=serializer)
        dataset = DatasetToProcess(
            file_path="broken.shp",
            file_format="esri_shapefile",
            georeader=FailingGeoReader,
        )
        processor.li_files_to_process = [dataset]

        processor.process_datasets_in_queue()

        self.assertEqual(len(serializer.serialize_calls), 1)
        self.assertIs(serializer.serialize_calls[0].processing_succeeded, False)
        self.assertTrue(dataset.exported)

    def test_raster_that_fails_to_read_gets_an_error_row_in_its_sheet(self):
        """End to end with the real xlsx serializer: the failed raster lands in
        the raster sheet, highlighted, with the error message."""
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            serializer = MetadatasetSerializerXlsx(
                localized_strings=TextsManager().load_texts(language_code="EN"),
                output_path=Path(tmpdirname, "inventory.xlsx"),
            )
            processor = _make_processor(
                serializer=serializer, li_rasters=["broken.tif"]
            )
            processor.count_files_to_process()
            processor.li_files_to_process[0].georeader = FailingRasterGeoReader

            processor.process_datasets_in_queue()

        sheet = serializer.sheets["raster"]
        self.assertEqual(sheet["A2"].value, "broken")
        self.assertEqual(sheet["A2"].style, "Warning Text")
        # the message in the last column, the warnings one
        self.assertIn("boom reading dataset", sheet.cell(2, sheet.max_column).value)

    def test_successful_dataset_is_read_and_exported(self):
        """A dataset that reads successfully is serialized."""
        serializer = FakeSerializer()
        processor = _make_processor(serializer=serializer)
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
        )
        processor.li_files_to_process = [dataset]

        processor.process_datasets_in_queue()

        self.assertTrue(dataset.exported)
        self.assertEqual(len(serializer.serialize_calls), 1)

    def test_tracker_records_each_dataset_read_with_its_format(self):
        """Each dataset read is recorded by the tracker of the scan."""
        processor = _make_processor()
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
        )
        processor.li_files_to_process = [dataset]
        tracker = MagicMock()

        processor.process_datasets_in_queue(tracker=tracker)

        tracker.record.assert_called_once()
        metadataset, format_name = tracker.record.call_args.args
        self.assertTrue(metadataset.name.endswith("parcels.shp"))
        self.assertEqual(format_name, "esri_shapefile")

    @staticmethod
    def _reporter_never_canceling() -> MagicMock:
        """A progress reporter double: a bare MagicMock would make
        is_canceled() truthy and stop the run at its first check."""
        reporter = MagicMock()
        reporter.is_canceled.return_value = False
        return reporter

    def test_progress_advances_once_per_successful_dataset(self):
        """Regression: read and export each incremented on success, so a queue
        of N readable datasets advanced the counter up to 2N against a maximum
        of N -- the GUI progress bar hit 100% halfway through and stayed there.
        """
        reporter = self._reporter_never_canceling()
        serializer = FakeSerializer()
        processor = _make_processor(
            serializer=serializer,
            progress_reporter=reporter,
            li_shapefiles=["ok_a.shp", "ok_b.shp", "ok_c.shp"],
        )
        # count_files_to_process() fills the queue, so the fake georeaders can
        # only be attached afterwards
        total_files = processor.count_files_to_process()
        for dataset in processor.li_files_to_process:
            dataset.georeader = SucceedingGeoReader

        processor.process_datasets_in_queue()

        self.assertEqual(total_files, 3)
        self.assertEqual(reporter.increment.call_count, 3)
        self.assertEqual(len(serializer.serialize_calls), 3)

    def test_progress_advances_once_per_dataset_whatever_the_outcome(self):
        """The counter must reach exactly count_files_to_process() even when
        some datasets are unreadable or already processed: those used to
        advance it not at all, leaving the bar short of its maximum."""
        reporter = self._reporter_never_canceling()
        serializer = FakeSerializer()
        processor = _make_processor(
            serializer=serializer,
            progress_reporter=reporter,
            li_shapefiles=["ok_a.shp", "broken.shp", "ok_b.shp", "already_done.shp"],
        )

        total_files = processor.count_files_to_process()
        self.assertEqual(total_files, 4)

        # one dataset fails to read, another is already marked processed
        for dataset in processor.li_files_to_process:
            dataset.georeader = (
                FailingGeoReader
                if dataset.file_path == "broken.shp"
                else SucceedingGeoReader
            )
            if dataset.file_path == "already_done.shp":
                dataset.processed = True

        processor.process_datasets_in_queue()

        self.assertEqual(reporter.increment.call_count, total_files)
        # the already processed one is skipped, the unreadable one is exported
        # as an error
        self.assertEqual(len(serializer.serialize_calls), 3)

    def test_post_serializing_called_even_with_empty_queue(self):
        """post_serializing() runs even when there is nothing to process."""
        serializer = FakeSerializer()
        processor = _make_processor(serializer=serializer)

        processor.process_datasets_in_queue()

        self.assertEqual(serializer.post_serializing_call_count, 1)


class TestProcessDatasetsCancellation(unittest.TestCase):
    """Test cooperative cancellation of ProcessingFiles."""

    class _CancelingReporter:
        """Reports a cancellation from the very first check."""

        def set_message(self, message: str) -> None: ...

        def increment(self, amount: int = 1) -> None: ...

        def set_total(self, total: int) -> None: ...

        def is_canceled(self) -> bool:
            return True

    def test_cancellation_stops_before_processing_and_still_saves(self):
        """Nothing is read, but post_serializing() still runs so that what
        was already exported isn't lost, and OperationCanceled is raised so
        the caller can't mistake it for a completed run."""
        serializer = FakeSerializer()
        processor = _make_processor(
            serializer=serializer, progress_reporter=self._CancelingReporter()
        )
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
        )
        processor.li_files_to_process = [dataset]

        with self.assertRaises(OperationCanceled):
            processor.process_datasets_in_queue()

        self.assertFalse(dataset.processed)
        self.assertEqual(serializer.post_serializing_call_count, 1)

    def test_no_reporter_runs_to_completion(self):
        """dicogis-cli passes no reporter: nothing to cancel with."""
        serializer = FakeSerializer()
        processor = _make_processor(serializer=serializer, progress_reporter=None)
        dataset = DatasetToProcess(
            file_path="parcels.shp",
            file_format="esri_shapefile",
            georeader=SucceedingGeoReader,
        )
        processor.li_files_to_process = [dataset]

        processor.process_datasets_in_queue()

        self.assertTrue(dataset.exported)


class TestProgressReporterReexport(unittest.TestCase):
    """ProgressReporter moved to dicogis.utils.progress (a GDAL-free module,
    so dicogis.listing can import it too) but must stay importable from its
    original location."""

    def test_reexported_symbol_is_the_canonical_one(self):
        self.assertIs(ProgressReporter, ProgressReporterCanonical)


class TestAddFilesToProcessQueue(unittest.TestCase):
    """Test ProcessingFiles.add_files_to_process_queue()."""

    def test_adds_datasets_with_resolved_georeader(self):
        """Datasets are queued with the georeader mapped for their format."""
        processor = _make_processor()

        added = processor.add_files_to_process_queue(
            list_of_datasets=["a.shp", "b.shp"], dataset_format="esri_shapefile"
        )

        self.assertEqual(len(added), 2)
        self.assertEqual(processor.li_files_to_process, added)
        for dataset in added:
            self.assertIs(
                dataset.georeader,
                ProcessingFiles.MATRIX_FORMAT_GEOREADER["esri_shapefile"],
            )

    def test_accumulates_across_multiple_calls(self):
        """Repeated calls append to the same processing queue."""
        processor = _make_processor()

        processor.add_files_to_process_queue(
            list_of_datasets=["a.shp"], dataset_format="esri_shapefile"
        )
        processor.add_files_to_process_queue(
            list_of_datasets=["b.kml"], dataset_format="kml"
        )

        self.assertEqual(len(processor.li_files_to_process), 2)

    def test_unmapped_format_resolves_to_none_georeader(self):
        """An unregistered format resolves to a None georeader (dict.get default)."""
        processor = _make_processor()

        added = processor.add_files_to_process_queue(
            list_of_datasets=["plan.dxf"], dataset_format="not_a_registered_format"
        )

        self.assertIsNone(added[0].georeader)


class TestAnalyzedFormats(unittest.TestCase):
    """Formats analyzed, as the tracking needs them."""

    def test_formats_are_named_as_in_the_queue(self):
        processor = _make_processor()
        self.assertEqual(
            processor.analyzed_formats(),
            set(ProcessingFiles.MATRIX_FORMAT_GEOREADER) - {"geotiff"},
        )

    def test_disabled_formats_are_left_out(self):
        processor = _make_processor(
            opt_analyze_shapefiles=False, opt_analyze_raster=False
        )
        self.assertNotIn("esri_shapefile", processor.analyzed_formats())
        self.assertNotIn("raster", processor.analyzed_formats())
        self.assertIn("mapinfo_tab", processor.analyzed_formats())


class TestCountFilesToProcess(unittest.TestCase):
    """Test ProcessingFiles.count_files_to_process()."""

    def test_disabled_option_is_not_counted_or_queued(self):
        """A format whose analysis flag is off contributes nothing."""
        processor = _make_processor(
            li_shapefiles=["a.shp", "b.shp"], opt_analyze_shapefiles=False
        )

        total = processor.count_files_to_process()

        self.assertEqual(total, 0)
        self.assertEqual(processor.li_files_to_process, [])

    def test_enabled_formats_are_summed_and_queued(self):
        """Multiple enabled formats are summed into total_files and queued."""
        serializer = FakeSerializer()
        processor = _make_processor(
            serializer=serializer,
            li_shapefiles=["a.shp"],
            li_kml=["b.kml", "c.kml"],
        )

        total = processor.count_files_to_process()

        self.assertEqual(total, 3)
        self.assertEqual(processor.total_files, 3)
        self.assertEqual(len(processor.li_files_to_process), 3)
        self.assertTrue(
            any(call.get("has_vector") for call in serializer.pre_serializing_calls)
        )

    def test_raster_files_are_queued_with_resolved_georeader(self):
        """Rasters are queued from li_rasters with a real georeader resolved
        (previously referenced an undefined self.li_tif attribute)."""
        processor = _make_processor(li_rasters=["ortho.tif"])

        total = processor.count_files_to_process()

        self.assertEqual(total, 1)
        self.assertEqual(len(processor.li_files_to_process), 1)
        self.assertIs(
            processor.li_files_to_process[0].georeader,
            ProcessingFiles.MATRIX_FORMAT_GEOREADER["raster"],
        )

    def test_geotiff_found_by_the_listing_is_queued_once(self):
        """find_geodata_files() already merges GeoTIFFs into its raster list:
        fed with it, as both entry points do, a GeoTIFF is processed once."""
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            Path(tmpdirname, "ortho.tif").touch()
            listing = find_geodata_files(start_folder=tmpdirname)
        li_raster = listing[8]

        total = _make_processor(li_rasters=li_raster).count_files_to_process()

        self.assertEqual(total, 1)

    def test_cdao_files_are_queued_with_dxf_georeader(self):
        """CAD/DAO files are queued with the "dxf" format, which resolves to
        a real georeader class (previously used the unregistered
        "file_cad" format, leaving georeader=None)."""
        processor = _make_processor(li_cdao=["plan.dxf"])

        processor.count_files_to_process()

        self.assertEqual(len(processor.li_files_to_process), 1)
        self.assertIs(
            processor.li_files_to_process[0].georeader,
            ProcessingFiles.MATRIX_FORMAT_GEOREADER["dxf"],
        )


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
