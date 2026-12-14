#! python3  # noqa E265

"""
Usage from the repo root folder:

.. code-block:: bash
    # for whole tests
    python -m unittest tests.test_cli_inventory
    # for specific test
    python -m unittest tests.test_cli_inventory.TestInventoryEarlyValidation.test_gdal_unavailable_exits
"""

# standard library
import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

# 3rd party
import typer

# project
from dicogis.cli.cmd_inventory import inventory
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.models.database_connection import DatabaseConnection
from dicogis.models.metadataset import MetaDatabaseTable
from dicogis.storage.database import open_database
from dicogis.tracking.tracker import ScanTracker
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals #############
# ################################


def _stub_georeader_modules(processing_files_mock=None, read_postgis_mock=None):
    """Install fake dicogis.georeaders.process_files/read_postgis modules in
    sys.modules so inventory()'s deferred, GDAL-gated imports succeed
    without a real GDAL install, and so ProcessingFiles/ReadPostGIS can be
    inspected/controlled from the test.
    """
    process_files_module = types.ModuleType("dicogis.georeaders.process_files")
    process_files_module.ProcessingFiles = (
        processing_files_mock if processing_files_mock is not None else MagicMock()
    )
    read_postgis_module = types.ModuleType("dicogis.georeaders.read_postgis")
    read_postgis_module.ReadPostGIS = (
        read_postgis_mock if read_postgis_mock is not None else MagicMock()
    )
    return patch.dict(
        sys.modules,
        {
            "dicogis.georeaders.process_files": process_files_module,
            "dicogis.georeaders.read_postgis": read_postgis_module,
        },
    )


# ############################################################################
# ########## Classes #############
# ################################


class TestInventoryEarlyValidation(unittest.TestCase):
    """Test inventory()'s guard clauses that run before any GDAL-gated import."""

    def test_missing_input_folder_and_pg_services_exits(self):
        with self.assertRaises(typer.Exit) as raised:
            inventory(input_folder=None, pg_services=None)

        self.assertEqual(raised.exception.exit_code, 1)

    @patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", False)
    def test_gdal_unavailable_exits(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            with self.assertRaises(typer.Exit) as raised:
                inventory(input_folder=Path(tmpdirname))

        self.assertEqual(raised.exception.exit_code, 1)


class TestInventoryFormatFlagDerivation(unittest.TestCase):
    """Test how inventory() derives ProcessingFiles' opt_analyze_* flags
    from the --formats option (a comma-joined string checked with `in`)."""

    def _run_with_formats(self, formats: str, processing_files_mock: MagicMock):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            # at least one real dataset, or inventory() exits before ever
            # instantiating ProcessingFiles
            for suffix in (".shp", ".dbf", ".shx"):
                (input_folder / f"parcels{suffix}").touch()
            output_path = input_folder / "out.xlsx"
            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch("dicogis.cli.cmd_inventory.send_system_notify"),
                _stub_georeader_modules(processing_files_mock=processing_files_mock),
            ):
                inventory(
                    input_folder=input_folder,
                    formats=formats,
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                    opt_open_output=False,
                )

    def test_mapinfo_tab_flag_matches_mapinfo_tab_format(self):
        """opt_analyze_mapinfo_tab is derived from "mapinfo_tab" in formats
        (previously checked "geojson" instead, a copy-paste artifact)."""
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 0

        # mapinfo_tab requested, geojson excluded: MapInfo TAB analysis
        # must be enabled regardless of geojson's presence.
        self._run_with_formats("mapinfo_tab,esri_shapefile", processing_files_mock)

        _, kwargs = processing_files_mock.call_args
        self.assertTrue(kwargs["opt_analyze_mapinfo_tab"])

    def test_cdao_flag_matches_default_formats(self):
        """opt_analyze_cdao is derived from "dgn" in formats (the actual
        SUPPORTED_FORMATS member representing CAD/DAO; previously checked
        "dxf", which is never a member name, so it never matched)."""
        from dicogis.constants import SUPPORTED_FORMATS

        default_formats = ",".join(f.name for f in SUPPORTED_FORMATS)
        self.assertIn("dgn", default_formats)

        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 0

        self._run_with_formats(default_formats, processing_files_mock)

        _, kwargs = processing_files_mock.call_args
        self.assertTrue(kwargs["opt_analyze_cdao"])

    def test_unsupported_format_is_dropped_with_a_warning(self):
        """A requested format whose GDAL driver isn't installed (e.g.
        Geoconcept, an optional/plugin driver) is dropped from `formats`
        before deriving opt_analyze_* flags, instead of failing later while
        actually processing files."""
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 0

        def fake_is_supported(format_name, available_drivers=None):
            return format_name != "gxt"

        with patch(
            "dicogis.cli.cmd_inventory.is_format_supported_by_gdal",
            side_effect=fake_is_supported,
        ):
            self._run_with_formats("esri_shapefile,gxt", processing_files_mock)

        _, kwargs = processing_files_mock.call_args
        self.assertFalse(kwargs["opt_analyze_gxt"])
        self.assertTrue(kwargs["opt_analyze_shapefiles"])

    def test_supported_formats_are_all_kept(self):
        """When every requested format is reported as supported, none is
        dropped."""
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 0

        with patch(
            "dicogis.cli.cmd_inventory.is_format_supported_by_gdal",
            return_value=True,
        ):
            self._run_with_formats("esri_shapefile,gxt", processing_files_mock)

        _, kwargs = processing_files_mock.call_args
        self.assertTrue(kwargs["opt_analyze_gxt"])
        self.assertTrue(kwargs["opt_analyze_shapefiles"])


class TestInventoryParallelScanOptions(unittest.TestCase):
    """Test that --opt-parallel-scan/--listing-max-workers (and their
    DICOGIS_LISTING_PARALLEL_SCAN/DICOGIS_LISTING_MAX_WORKERS env vars, via
    Typer's envvar= support) are forwarded to find_geodata_files()."""

    # a find_geodata_files()-shaped, all-empty result: (num_folders, then 16
    # per-format lists/tuples in its documented return order)
    _EMPTY_FIND_RESULT = (
        0,
        (),
        (),
        (),
        (),
        (),
        [],
        (),
        [],
        (),
        (),
        (),
        (),
        (),
        (),
        (),
        (),
    )

    def test_parallel_scan_and_max_workers_are_forwarded(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            output_path = input_folder / "out.xlsx"

            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch(
                    "dicogis.cli.cmd_inventory.find_geodata_files",
                    return_value=self._EMPTY_FIND_RESULT,
                ) as mock_find,
                _stub_georeader_modules(),
                self.assertRaises(typer.Exit),
            ):
                inventory(
                    input_folder=input_folder,
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                    opt_parallel_scan=True,
                    listing_max_workers=4,
                )

        mock_find.assert_called_once_with(
            start_folder=input_folder, parallel_scan=True, max_workers=4
        )

    def test_defaults_are_off_and_auto(self):
        """Without the flags, parallel_scan defaults to False and
        max_workers to None (ThreadPoolExecutor's own auto-sized default)."""
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            output_path = input_folder / "out.xlsx"

            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch(
                    "dicogis.cli.cmd_inventory.find_geodata_files",
                    return_value=self._EMPTY_FIND_RESULT,
                ) as mock_find,
                _stub_georeader_modules(),
                self.assertRaises(typer.Exit),
            ):
                inventory(
                    input_folder=input_folder,
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                )

        mock_find.assert_called_once_with(
            start_folder=input_folder, parallel_scan=False, max_workers=None
        )


class TestInventoryNoDataFound(unittest.TestCase):
    """Test inventory()'s behavior when the input folder has no geodata."""

    def test_nodata_branch_exits_without_calling_processing_files(self):
        """When no geodata is found, inventory() now actually raises
        typer.Exit(1) instead of constructing and discarding it, so
        ProcessingFiles is never instantiated."""
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 0

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)  # empty: no geodata files at all
            output_path = input_folder / "out.xlsx"
            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch("dicogis.cli.cmd_inventory.send_system_notify"),
                _stub_georeader_modules(processing_files_mock=processing_files_mock),
                self.assertRaises(typer.Exit) as raised,
            ):
                inventory(
                    input_folder=input_folder,
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                    opt_open_output=False,
                )

        self.assertEqual(raised.exception.exit_code, 1)
        processing_files_mock.assert_not_called()


class TestInventoryHappyPath(unittest.TestCase):
    """Test inventory()'s orchestration when geodata files are found."""

    def _make_shapefile_trio(self, folder: Path) -> None:
        for suffix in (".shp", ".dbf", ".shx"):
            (folder / f"parcels{suffix}").touch()

    def test_processing_files_is_driven_and_notified(self):
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 1

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            self._make_shapefile_trio(input_folder)
            output_path = input_folder / "out.xlsx"

            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch("dicogis.cli.cmd_inventory.send_system_notify") as mock_notify,
                patch("typer.launch") as mock_launch,
                _stub_georeader_modules(processing_files_mock=processing_files_mock),
            ):
                inventory(
                    input_folder=input_folder,
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                    opt_open_output=True,
                    opt_notify_sound=False,
                )

        processing_files_mock.assert_called_once()
        _, kwargs = processing_files_mock.call_args
        self.assertEqual(kwargs["li_shapefiles"], (str(input_folder / "parcels.shp"),))
        self.assertTrue(kwargs["opt_analyze_shapefiles"])

        processing_files_mock.return_value.count_files_to_process.assert_called_once()
        processing_files_mock.return_value.process_datasets_in_queue.assert_called_once()

        mock_notify.assert_called_once()
        self.assertEqual(mock_notify.call_args.kwargs["notification_sound"], False)
        mock_launch.assert_called_once_with(url=f"{output_path.resolve()}")

    def test_geotiff_is_passed_once_in_the_raster_list(self):
        """find_geodata_files() already merges GeoTIFFs into its raster list:
        inventory() must not append them a second time."""
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 1

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            (input_folder / "ortho.tif").touch()

            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch("dicogis.cli.cmd_inventory.send_system_notify"),
                _stub_georeader_modules(processing_files_mock=processing_files_mock),
            ):
                inventory(
                    input_folder=input_folder,
                    output_path=input_folder / "out.xlsx",
                    output_format="excel",
                    language="EN",
                    opt_open_output=False,
                    opt_notify_sound=False,
                )

        _, kwargs = processing_files_mock.call_args
        self.assertEqual(list(kwargs["li_rasters"]), [str(input_folder / "ortho.tif")])

    def test_opt_open_output_false_does_not_launch(self):
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 1

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            self._make_shapefile_trio(input_folder)
            output_path = input_folder / "out.xlsx"

            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch("dicogis.cli.cmd_inventory.send_system_notify"),
                patch("typer.launch") as mock_launch,
                _stub_georeader_modules(processing_files_mock=processing_files_mock),
            ):
                inventory(
                    input_folder=input_folder,
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                    opt_open_output=False,
                )

        mock_launch.assert_not_called()


class TestInventoryPgServices(unittest.TestCase):
    """Test inventory()'s PostgreSQL-services branch."""

    @patch("dicogis.cli.cmd_inventory.check_usable_pg_services", return_value=[])
    def test_no_usable_pg_service_exits(self, mock_check):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                _stub_georeader_modules(),
                self.assertRaises(typer.Exit) as raised,
            ):
                inventory(
                    input_folder=None,
                    pg_services=["not_a_real_service"],
                    output_path=Path(tmpdirname) / "out.xlsx",
                    language="EN",
                )

        self.assertEqual(raised.exception.exit_code, 1)

    def test_usable_pg_service_is_processed_and_notified(self):
        fake_layer = MagicMock()
        fake_conn = MagicMock()
        fake_conn.GetLayerCount.return_value = 1
        fake_conn.GetLayerByIndex.return_value = fake_layer

        read_postgis_mock = MagicMock()
        fake_reader = read_postgis_mock.return_value
        fake_reader.conn = fake_conn
        fake_reader.layers.return_value = [fake_layer]
        fake_metadataset = MetaDatabaseTable(
            name="public.roads", dataset_type="sgbd_postgis"
        )
        fake_reader.infos_dataset.return_value = fake_metadataset

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            output_path = Path(tmpdirname) / "out.xlsx"
            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch(
                    "dicogis.cli.cmd_inventory.check_usable_pg_services",
                    return_value=["srv_a"],
                ),
                patch("dicogis.cli.cmd_inventory.send_system_notify") as mock_notify,
                patch("typer.launch"),
                _stub_georeader_modules(read_postgis_mock=read_postgis_mock),
            ):
                inventory(
                    input_folder=None,
                    pg_services=["srv_a"],
                    pg_excluded_schemas=["tiger,topology"],
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                    opt_open_output=False,
                )

        read_postgis_mock.assert_called_once_with(
            service="srv_a",
            excluded_schemas=["tiger,topology"],
            localized_strings=TextsManager().load_texts("EN"),
            hash_features=False,
        )
        fake_reader.infos_dataset.assert_called_once_with(layer=fake_layer)
        mock_notify.assert_called_once()

    @staticmethod
    def _fake_reader(layers_count: int | None):
        """Build a stub ReadPostGIS instance.

        layers_count None means the connection failed: get_connection() leaves
        `conn` at None and the reason is read from db_connection.state_msg.
        """
        fake_reader = MagicMock()
        if layers_count is None:
            fake_reader.conn = None
            fake_reader.db_connection.state_msg = "connection refused"
            return fake_reader

        fake_conn = MagicMock()
        fake_conn.GetLayerCount.return_value = layers_count
        fake_conn.GetLayerByIndex.side_effect = lambda index: MagicMock(
            name=f"l{index}"
        )
        fake_reader.conn = fake_conn
        fake_reader.layers.return_value = [
            MagicMock(name=f"l{index}") for index in range(layers_count)
        ]
        fake_reader.infos_dataset.side_effect = lambda layer: MetaDatabaseTable(
            name="public.roads", dataset_type="sgbd_postgis"
        )
        return fake_reader

    def _run_with_services(self, services_layers: dict[str, int | None]):
        """Run inventory() over several stubbed services.

        Maps each service name to its layer count, or to None for a service
        whose connection fails.

        Returns:
            the send_system_notify mock, whether the output file was written
            (checked before the temporary folder is cleaned up) and the exit
            code, 0 when inventory() returned without raising typer.Exit.
        """
        read_postgis_mock = MagicMock()
        read_postgis_mock.side_effect = [
            self._fake_reader(layers_count) for layers_count in services_layers.values()
        ]
        exit_code = 0

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            output_path = Path(tmpdirname) / "out.xlsx"
            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch(
                    "dicogis.cli.cmd_inventory.check_usable_pg_services",
                    return_value=list(services_layers),
                ),
                patch("dicogis.cli.cmd_inventory.send_system_notify") as mock_notify,
                patch("typer.launch"),
                _stub_georeader_modules(read_postgis_mock=read_postgis_mock),
            ):
                try:
                    inventory(
                        input_folder=None,
                        pg_services=list(services_layers),
                        output_path=output_path,
                        output_format="excel",
                        language="EN",
                        opt_open_output=False,
                    )
                except typer.Exit as err:
                    exit_code = err.exit_code

            # inside the context manager: the folder is gone right after
            output_written = output_path.is_file()

        return mock_notify, output_written, exit_code

    def test_notification_counts_layers_of_every_service(self):
        """Regression: the count was read back from the last reader only, so
        tables inventoried through the other services went unreported."""
        mock_notify, _, exit_code = self._run_with_services({"srv_a": 2, "srv_b": 3})

        self.assertEqual(exit_code, 0)
        self.assertIn(
            "5 PostGIS tables", mock_notify.call_args.kwargs["notification_message"]
        )

    def test_last_service_failing_to_connect_does_not_crash(self):
        """Regression: the final notification dereferenced the last reader's
        `conn`, which a failed connection leaves at None -- an AttributeError
        at the very end of an otherwise successful run."""
        mock_notify, output_written, exit_code = self._run_with_services(
            {"srv_ok": 2, "srv_ko": None}
        )

        self.assertEqual(exit_code, 0)
        self.assertIn(
            "2 PostGIS tables", mock_notify.call_args.kwargs["notification_message"]
        )
        self.assertTrue(output_written)

    def test_every_service_failing_exits_without_writing_the_output(self):
        """Nothing could be read: exit non-zero rather than report success over
        an empty workbook, which a calling script would take at face value."""
        mock_notify, output_written, exit_code = self._run_with_services(
            {"srv_ko_1": None, "srv_ko_2": None}
        )

        self.assertEqual(exit_code, 1)
        mock_notify.assert_not_called()
        self.assertFalse(output_written)


class TestInventoryFilesAndPgServices(unittest.TestCase):
    """Test inventory() given an input folder and PostgreSQL services together.

    Regression: each branch determined the output path and built its own
    serializer, so the PostGIS workbook overwrote the one of the files.
    """

    def _run(self, input_folder: Path, output_path: Path | None = None):
        """Run inventory() over the folder and one stubbed service.

        The stubbed ProcessingFiles writes a vectors sheet through the
        serializer it's given, like the real one.

        Returns:
            the ProcessingFiles mock, the typer.launch mock and the exit code
        """
        processing_files_mock = MagicMock()

        def process_datasets_in_queue(tracker: object = None) -> None:
            serializer = processing_files_mock.call_args.kwargs["serializer"]
            serializer.pre_serializing(has_vector=True)
            serializer.post_serializing()

        processing_files_mock.return_value.count_files_to_process.return_value = 1
        processing_files_mock.return_value.process_datasets_in_queue.side_effect = (
            process_datasets_in_queue
        )
        read_postgis_mock = MagicMock(
            return_value=TestInventoryPgServices._fake_reader(layers_count=1)
        )
        exit_code = 0

        with (
            patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
            patch(
                "dicogis.cli.cmd_inventory.check_usable_pg_services",
                return_value=["srv_a"],
            ),
            patch("dicogis.cli.cmd_inventory.send_system_notify"),
            patch("typer.launch") as mock_launch,
            _stub_georeader_modules(
                processing_files_mock=processing_files_mock,
                read_postgis_mock=read_postgis_mock,
            ),
        ):
            try:
                inventory(
                    input_folder=input_folder,
                    pg_services=["srv_a"],
                    output_path=output_path,
                    output_format="excel",
                    language="EN",
                    opt_open_output=True,
                )
            except typer.Exit as err:
                exit_code = err.exit_code

        return processing_files_mock, mock_launch, exit_code

    def test_files_and_tables_end_up_in_the_same_workbook(self):
        from openpyxl import load_workbook

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            for suffix in (".shp", ".dbf", ".shx"):
                (input_folder / f"parcels{suffix}").touch()
            output_path = input_folder / "out.xlsx"

            _, mock_launch, exit_code = self._run(input_folder, output_path)

            self.assertEqual(exit_code, 0)
            # after the summary
            self.assertEqual(
                load_workbook(output_path).sheetnames[1:], ["Vectors", "PostGIS"]
            )
        mock_launch.assert_called_once()

    def test_default_output_is_named_after_the_folder(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname) / "my_data"
            input_folder.mkdir()
            for suffix in (".shp", ".dbf", ".shx"):
                (input_folder / f"parcels{suffix}").touch()

            with patch(
                "dicogis.cli.cmd_inventory.determine_output_path",
                return_value=Path(tmpdirname) / "out.xlsx",
            ) as mock_output_path:
                self._run(input_folder)

        mock_output_path.assert_called_once()
        self.assertEqual(
            mock_output_path.call_args.kwargs["input_folder"], input_folder
        )
        self.assertEqual(mock_output_path.call_args.kwargs["pg_services"], ["srv_a"])

    def test_empty_folder_does_not_stop_the_databases(self):
        from openpyxl import load_workbook

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)  # empty: no geodata files at all
            output_path = input_folder / "out.xlsx"

            processing_files_mock, _, exit_code = self._run(input_folder, output_path)

            self.assertEqual(exit_code, 0)
            processing_files_mock.assert_not_called()
            # after the summary
            self.assertEqual(load_workbook(output_path).sheetnames[1:], ["PostGIS"])


class TestInventoryLocalizedOutput(unittest.TestCase):
    """Test that --language reaches the output serializer.

    Regression: inventory() built its serializer without passing
    localized_strings, so it fell back to English and --language only ever
    affected the console output, never the generated workbook.
    """

    def _run_postgis_inventory(
        self,
        language: str,
        output_path: Path,
        pg_excluded_schemas: list[str] | None = None,
    ):
        """Run inventory() over a single stubbed PostGIS layer.

        The PostGIS branch drives the serializer itself (pre_serializing,
        serialize_metadaset, post_serializing), so the workbook is really
        written to output_path and can be reopened to check its headers.
        """
        fake_conn = MagicMock()
        fake_conn.GetLayerCount.return_value = 1
        fake_conn.GetLayerByIndex.return_value = MagicMock()

        read_postgis_mock = MagicMock()
        fake_reader = read_postgis_mock.return_value
        fake_reader.conn = fake_conn
        fake_reader.layers.return_value = [MagicMock()]
        fake_reader.infos_dataset.return_value = MetaDatabaseTable(
            name="public.roads", dataset_type="sgbd_postgis"
        )

        with (
            patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
            patch(
                "dicogis.cli.cmd_inventory.check_usable_pg_services",
                return_value=["srv_a"],
            ),
            patch("dicogis.cli.cmd_inventory.send_system_notify"),
            _stub_georeader_modules(read_postgis_mock=read_postgis_mock),
        ):
            inventory(
                input_folder=None,
                pg_services=["srv_a"],
                pg_excluded_schemas=pg_excluded_schemas,
                output_path=output_path,
                output_format="excel",
                language=language,
                opt_open_output=False,
            )

    def test_workbook_headers_are_written_in_the_requested_language(self):
        """The header of the schema column of the PostGIS sheet is spelled "Schema"
        in English and "Schéma" in French."""
        from openpyxl import load_workbook

        expected_schema_header = {"EN": "Schema", "FR": "Schéma"}

        for language, expected in expected_schema_header.items():
            with self.subTest(language=language):
                with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
                    output_path = Path(tmpdirname) / f"out_{language}.xlsx"
                    self._run_postgis_inventory(
                        language=language, output_path=output_path
                    )

                    self.assertTrue(output_path.is_file())
                    worksheet = load_workbook(output_path)["PostGIS"]
                    self.assertEqual(worksheet["C1"].value, expected)

    def test_summary_tells_the_context_of_the_command(self):
        """The summary of the workbook tells the program and the options given, the
        schemas as a list whatever their typing."""
        from openpyxl import load_workbook

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            output_path = Path(tmpdirname) / "out.xlsx"
            self._run_postgis_inventory(
                language="EN",
                output_path=output_path,
                pg_excluded_schemas=["tiger,topology", "tiger_data"],
            )

            summary = {
                row[0]: row[1]
                for row in load_workbook(output_path)["Summary"].iter_rows(
                    values_only=True
                )
                if row[0]
            }
        self.assertIn("(dicogis-cli)", summary["Generated by"])
        self.assertEqual(summary["PostGIS services"], "srv_a")
        self.assertEqual(summary["Ignored schemas"], "tiger, topology, tiger_data")

    def test_serializer_receives_localized_strings_for_the_files_branch(self):
        """Same wiring for the files branch, whose serializer is driven by
        ProcessingFiles rather than by inventory() itself."""
        processing_files_mock = MagicMock()
        processing_files_mock.return_value.count_files_to_process.return_value = 0

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdirname:
            input_folder = Path(tmpdirname)
            for suffix in (".shp", ".dbf", ".shx"):
                (input_folder / f"parcels{suffix}").touch()

            with (
                patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
                patch("dicogis.cli.cmd_inventory.send_system_notify"),
                patch.object(
                    MetadatasetSerializerBase,
                    "get_serializer_from_parameters",
                    wraps=MetadatasetSerializerBase.get_serializer_from_parameters,
                ) as mock_get_serializer,
                _stub_georeader_modules(processing_files_mock=processing_files_mock),
            ):
                inventory(
                    input_folder=input_folder,
                    output_path=input_folder / "out.xlsx",
                    output_format="excel",
                    language="FR",
                    opt_open_output=False,
                )

        _, kwargs = mock_get_serializer.call_args
        self.assertEqual(kwargs["localized_strings"]["nomfic"], "Nom du fichier")


class TestInventoryTracking(unittest.TestCase):
    """Test the experimental tracking of the inventories."""

    def setUp(self):
        self.tmp_dir = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp_dir.cleanup)
        self.tmp_path = Path(self.tmp_dir.name)
        self.database = self.tmp_path / "dicogis.sqlite"
        # identifier of the installation kept out of the user's folders, the
        # former one included
        for target, folder in (
            ("dicogis.tracking.instance.get_data_dir", self.tmp_path),
            ("dicogis.utils.app_dir.get_app_dir", self.tmp_path / "old"),
        ):
            patcher = patch(target, return_value=folder)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run_folder(
        self, opt_experimental_tracking: bool, **options: object
    ) -> MagicMock:
        input_folder = self.tmp_path / "data"
        input_folder.mkdir(exist_ok=True)
        for suffix in (".shp", ".dbf", ".shx"):
            (input_folder / f"parcels{suffix}").touch()

        processing_files_mock = MagicMock()
        processor = processing_files_mock.return_value
        processor.count_files_to_process.return_value = 1
        processor.analyzed_formats.return_value = {"esri_shapefile"}

        with (
            patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
            patch("dicogis.cli.cmd_inventory.send_system_notify"),
            _stub_georeader_modules(processing_files_mock=processing_files_mock),
        ):
            inventory(
                input_folder=input_folder,
                output_path=self.tmp_path / "out.xlsx",
                output_format="excel",
                language="EN",
                opt_open_output=False,
                opt_experimental_tracking=opt_experimental_tracking,
                database_path=self.database,
                **options,
            )
        self.processing_files_mock = processing_files_mock
        return processor

    def _run_pg_service(self, **options: object) -> MagicMock:
        read_postgis_mock = MagicMock()
        fake_reader = read_postgis_mock.return_value
        fake_reader.conn = MagicMock()
        fake_reader.layers.return_value = [MagicMock()]
        fake_reader.infos_dataset.return_value = MetaDatabaseTable(
            name="roads",
            dataset_type="sgbd_postgis",
            database_connection=DatabaseConnection(service_name="srv_a"),
            processing_succeeded=True,
        )

        with (
            patch("dicogis.cli.cmd_inventory.GDAL_IS_AVAILABLE", True),
            patch(
                "dicogis.cli.cmd_inventory.check_usable_pg_services",
                return_value=["srv_a"],
            ),
            patch("dicogis.cli.cmd_inventory.send_system_notify"),
            # the workbook names the connection, read from the service file
            patch.dict(
                os.environ,
                {"PGSERVICEFILE": "tests/fixtures/database/pg_service.conf"},
            ),
            _stub_georeader_modules(read_postgis_mock=read_postgis_mock),
        ):
            inventory(
                input_folder=None,
                pg_services=["srv_a"],
                output_path=self.tmp_path / "out.xlsx",
                output_format="excel",
                language="EN",
                opt_open_output=False,
                opt_experimental_tracking=True,
                database_path=self.database,
                **options,
            )
        return read_postgis_mock

    def _query(self, sql: str) -> list[tuple]:
        connection = open_database(self.database)
        try:
            return [tuple(row) for row in connection.execute(sql)]
        finally:
            connection.close()

    def test_disabled_by_default(self):
        processor = self._run_folder(opt_experimental_tracking=False)

        processor.process_datasets_in_queue.assert_called_once_with(tracker=None)
        self.assertFalse(self.database.exists())

    def test_objects_signed_when_asked_for(self):
        for opt_hash_features in (False, True):
            with self.subTest(opt_hash_features=opt_hash_features):
                self._run_folder(
                    opt_experimental_tracking=True,
                    opt_hash_features=opt_hash_features,
                )
                read_postgis_mock = self._run_pg_service(
                    opt_hash_features=opt_hash_features
                )

                self.assertIs(
                    self.processing_files_mock.call_args.kwargs["opt_hash_features"],
                    opt_hash_features,
                )
                self.assertIs(
                    read_postgis_mock.call_args.kwargs["hash_features"],
                    opt_hash_features,
                )

    def test_folder_scan_is_tracked(self):
        processor = self._run_folder(opt_experimental_tracking=True)

        tracker = processor.process_datasets_in_queue.call_args.kwargs["tracker"]
        self.assertIsInstance(tracker, ScanTracker)
        self.assertEqual(
            self._query("SELECT scope, formats, status FROM tracking_scan"),
            [((self.tmp_path / "data").as_posix(), "esri_shapefile", "completed")],
        )

    def test_each_pg_service_is_a_scan_comparing_to_the_previous_one(self):
        self._run_pg_service()
        self._run_pg_service()

        self.assertEqual(
            self._query(
                "SELECT scan_id, location, status FROM tracking_state ORDER BY scan_id"
            ),
            [
                (1, "postgresql://service=srv_a/public.roads", "new"),
                (2, "postgresql://service=srv_a/public.roads", "unchanged"),
            ],
        )
        self.assertEqual(
            self._query("SELECT DISTINCT scope, formats FROM tracking_scan"),
            [("postgresql://service=srv_a", "postgis")],
        )

    def test_statuses_end_up_in_the_workbook(self):
        from openpyxl import load_workbook

        self._run_pg_service()

        workbook = load_workbook(self.tmp_path / "out.xlsx")
        tables = workbook["PostGIS"]
        self.assertEqual(tables.cell(row=1, column=2).value, "Since last inventory")
        self.assertEqual(tables.cell(row=2, column=2).value, "new")
        self.assertEqual(
            [cell.value for cell in workbook["Changes"][2]],
            [
                "new",
                "public.roads",
                None,
                "first scan",
                "postgresql://service=srv_a/public.roads",
                None,
            ],
        )


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
