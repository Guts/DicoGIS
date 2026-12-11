#! python3  # noqa: E265

# ############################################################################
# ########## Libraries #############
# ##################################

# standard lib
import logging
from datetime import datetime
from locale import getlocale
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

# 3rd party
import typer
from rich import print as rich_print

# project
from dicogis.__about__ import __package_name__
from dicogis.constants import (
    PG_EXCLUDED_SCHEMAS_ENV_VAR,
    SUPPORTED_FORMATS,
    AvailableLocales,
    FormatsRaster,
    OutputFormats,
)
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.export.output_path import determine_output_path
from dicogis.listing.geodata_listing import (
    check_usable_pg_services,
    find_geodata_files,
    parse_schemas,
)
from dicogis.models.inventory_context import InventoryContext
from dicogis.reference.enrich import load_enricher
from dicogis.storage.database import DATABASE_PATH_ENV_VAR
from dicogis.tracking.features import HASH_FEATURES_ENV_VAR
from dicogis.tracking.scan import (
    POSTGIS_FORMAT,
    TRACKING_ENV_VAR,
    folder_scope,
    pg_service_scope,
    record_dataset,
    summarize_changes,
    tracked_scan,
)
from dicogis.tracking.tracker import ScanTracker
from dicogis.utils.app_dir import get_log_dir
from dicogis.utils.environment import (
    GDAL_IS_AVAILABLE,
    get_available_gdal_drivers,
    is_format_supported_by_gdal,
    use_gdal_exceptions,
)
from dicogis.utils.journalizer import LogManager
from dicogis.utils.notifier import send_system_notify
from dicogis.utils.texts import TextsManager


# GDAL is an optional dependency (see pyproject.toml `gdal` extra): importing the
# georeaders modules here at module level would break `dicogis-cli` entirely
# (even --help/--version) when GDAL isn't installed, e.g. under pipx. So the
# imports below are deferred into `inventory()`, guarded by GDAL_IS_AVAILABLE.
# Type-checking-only imports are not executed at runtime, so they are safe here.
if TYPE_CHECKING:
    from dicogis.georeaders.read_postgis import ReadPostGIS

# ############################################################################
# ########## Globals ###############
# ##################################

state = {"verbose": False}
logger = logging.getLogger(__name__)
default_formats = ",".join([f.name for f in SUPPORTED_FORMATS])
# ############################################################################
# ########## Functions #############
# ##################################


def report_tracking(
    tracker: ScanTracker | None,
    scope: str,
    output_serializer: MetadatasetSerializerBase,
) -> None:
    """Print the status of the datasets of a tracked scan and pass it to the output.

    Args:
        tracker: tracker of the ended scan, None if untracked
        scope: folder or PostgreSQL service scanned
        output_serializer: serializer of the inventory, writing the statuses at its
            next save
    """
    if tracker is None:
        return
    summary = summarize_changes(tracker.changes) or "no dataset"
    rich_print(f"Tracking of {scope}: {summary}")
    output_serializer.write_tracking(tracker.changes)


def serialize_pg_service_layers(
    sgbd_reader: "ReadPostGIS",
    output_serializer: MetadatasetSerializerBase,
    tracker: ScanTracker | None = None,
) -> int:
    """Serialize the metadata of every layer exposed by a connected PostGIS service.

    Args:
        sgbd_reader: PostGIS reader with an already opened connection
        output_serializer: serializer to write each layer's metadata into
        tracker: tracker of the scan of the service. Defaults to None (untracked).

    Returns:
        number of layers read from this service
    """
    layers = sgbd_reader.layers()
    layers_count: int = len(layers)
    logger.info(f"{layers_count} tables found in PostGIS database.")

    for layer in layers:
        metadataset = sgbd_reader.infos_dataset(layer=layer)
        logger.info(f"Table examined: {metadataset.name}")
        record_dataset(tracker, metadataset, POSTGIS_FORMAT)
        output_serializer.serialize_metadaset(metadataset=metadataset)
        logger.debug("Layer metadata stored into workbook.")

    return layers_count


def serialize_pg_services(
    pg_services: list[str],
    output_serializer: MetadatasetSerializerBase,
    localized_strings: dict,
    excluded_schemas: list[str] | None = None,
    opt_tracking: bool = False,
    database_path: Path | None = None,
    opt_hash_features: bool = False,
) -> tuple[int, list[str]]:
    """Serialize the layers of every PostgreSQL service, skipping the ones whose
    connection fails.

    Args:
        pg_services: names of the PostgreSQL services to read
        output_serializer: serializer to write each layer's metadata into
        localized_strings: translated strings
        excluded_schemas: schemas whose tables are ignored. Defaults to None.
        opt_tracking: track each service as a scan of its own. Defaults to False.
        database_path: tracking database. Defaults to None (default location).
        opt_hash_features: sign the objects of each table. Defaults to False.

    Returns:
        number of layers read, names of the services whose connection failed
    """
    # deferred like in inventory(): GDAL is optional
    from dicogis.georeaders.read_postgis import ReadPostGIS

    # counted across every service, not just the last one
    total_layers: int = 0
    failed_pg_services: list[str] = []

    for pg_service in pg_services:
        rich_print(f"Start processing using PostgreSQL service: {pg_service}")

        # testing connection settings
        sgbd_reader = ReadPostGIS(
            service=pg_service,
            excluded_schemas=excluded_schemas,
            localized_strings=localized_strings,
            hash_features=opt_hash_features,
        )
        sgbd_reader.get_connection()

        # check connection state
        if sgbd_reader.conn is None:
            fail_reason = sgbd_reader.db_connection.state_msg
            logger.error(
                f"Connection failed using pg_service {pg_service}. Trace: {fail_reason}."
            )
            # the CLI installs no console log handler, so a failed service
            # would otherwise only show up in the log file
            rich_print(
                "[bold yellow]Warning: connection failed using PostgreSQL service "
                f"{pg_service}, it is skipped. Trace: {fail_reason}[/bold yellow]"
            )
            failed_pg_services.append(pg_service)
            continue

        # show must go on: parse the layers of this service
        scope = pg_service_scope(pg_service)
        try:
            with tracked_scan(
                scope, {POSTGIS_FORMAT}, database_path, enabled=opt_tracking
            ) as tracker:
                total_layers += serialize_pg_service_layers(
                    sgbd_reader=sgbd_reader,
                    output_serializer=output_serializer,
                    tracker=tracker,
                )
        finally:
            sgbd_reader.close()
        report_tracking(tracker, scope, output_serializer)

    return total_layers, failed_pg_services


def inventory(
    input_folder: Annotated[
        Path | None,
        typer.Option(
            dir_okay=True,
            envvar="DICOGIS_START_FOLDER",
            file_okay=False,
            help="Starting folder for listing files. "
            "The folder must exist and be readable. "
            "If None, files listing is ignored. Defaults to None.",
            readable=True,
            resolve_path=True,
        ),
    ] = None,
    formats: Annotated[
        str,
        typer.Option(
            envvar="DICOGIS_FORMATS_LIST",
            help="List of files extensions to include into listing. "
            "Must be part of supported formats. "
            "Defaults to every supported formats.",
        ),
    ] = default_formats,
    pg_services: Annotated[
        list[str] | None,
        typer.Option(
            envvar="DICOGIS_POSTGRES_SERVICES",
            help="name(s) of PostgreSQL services to use. It's a repeatable option. "
            "If None, database listing is ignored. Defaults to None.",
        ),
    ] = None,
    pg_excluded_schemas: Annotated[
        list[str] | None,
        typer.Option(
            envvar=PG_EXCLUDED_SCHEMAS_ENV_VAR,
            help="PostgreSQL schemas whose tables are ignored (tiger, topology...). "
            "Repeatable, or separated by commas. Defaults to None.",
        ),
    ] = None,
    output_path: Annotated[
        Path | None,
        typer.Option(
            dir_okay=True,
            envvar="DICOGIS_OUTPUT_FILEPATH",
            file_okay=True,
            help="Output file (excel) or folder (json, udata, iso19139). If not set, it's "
            "created in the current working directory (cwd), named after the input "
            "folder or PostgreSQL services and the date.",
            resolve_path=True,
            writable=True,
        ),
    ] = None,
    output_format: Annotated[
        OutputFormats,
        typer.Option(
            case_sensitive=False,
            envvar="DICOGIS_OUTPUT_FORMAT",
            help="Output format: excel for a Microsoft Excel workbook (.xlsx), json "
            "for one JSON file per dataset, udata for JSON files shaped for a uData "
            "catalog (see the publish command), iso19139 for one ISO 19139 XML "
            "metadata file per dataset.",
        ),
    ] = "excel",
    opt_include_original_path: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_ISO_INCLUDE_ORIGINAL_PATH",
            help="Include the location of the datasets in iso19139 metadata files. "
            "Disabled by default: these files are meant to be published.",
        ),
    ] = False,
    opt_notify_sound: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_ENABLE_NOTIFICATION_SOUND",
            help="Enable/disable notification's sound at the end of processing.",
        ),
    ] = True,
    opt_open_output: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_OPEN_OUTPUT",
            help="Enable/disable auto opening output file when processing has finished.",
        ),
    ] = True,
    opt_prettify_size: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_EXPORT_SIZE_PRETTIFY",
            help="Show the sizes of the Excel workbook in KB, MB or GB rather than in "
            "bytes: numbers either way.",
        ),
    ] = False,
    opt_quick_fail: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_QUICK_FAIL",
            help="Enable quick fail instead of passing errors. Useful for debug.",
        ),
    ] = False,
    opt_experimental_tracking: Annotated[
        bool,
        typer.Option(
            "--experimental-tracking/--no-experimental-tracking",
            envvar=TRACKING_ENV_VAR,
            help="Experimental: track the datasets from one inventory to the next "
            "(new, unchanged, touched, modified, moved, gone, error) in a local "
            "database. Disabled by default.",
        ),
    ] = False,
    database_path: Annotated[
        Path | None,
        typer.Option(
            "--database",
            dir_okay=False,
            envvar=DATABASE_PATH_ENV_VAR,
            help="SQLite database of the tracking. Defaults to dicogis.sqlite in the "
            "data folder of DicoGIS.",
            resolve_path=True,
        ),
    ] = None,
    opt_hash_features: Annotated[
        bool,
        typer.Option(
            "--hash-features/--no-hash-features",
            envvar=HASH_FEATURES_ENV_VAR,
            help="Sign the values and geometries of the objects of the vector "
            "datasets, so that the tracking sees a changed value the summary doesn't "
            "show. Reads every object: slower. Disabled by default.",
        ),
    ] = False,
    opt_reference: Annotated[
        bool,
        typer.Option(
            "--reference/--no-reference",
            envvar="DICOGIS_REFERENCE_ENABLED",
            help="Describe the fields of the datasets with the reference of recurring "
            "attributes, and recognize the dataset models they follow. Only with a "
            "reference (--reference-source). Enabled by default.",
        ),
    ] = True,
    reference_source: Annotated[
        str | None,
        typer.Option(
            "--reference-source",
            envvar="DICOGIS_REFERENCE_SOURCE",
            help="Reference of recurring attributes: folder holding index.json, path "
            "of index.json or its URL. None by default: no description added.",
        ),
    ] = None,
    opt_raw_path: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_EXPORT_RAW_PATH",
            help="Enable raw path instead of hyperlink in formats which support it.",
        ),
    ] = False,
    opt_parallel_scan: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_LISTING_PARALLEL_SCAN",
            help="Scan top-level subfolders in parallel worker threads instead of "
            "a single sequential walk. Only beneficial on high-latency storage "
            "(e.g. network-mounted shares) with a deep folder tree - can be slower "
            "on local/fast storage. Disabled by default.",
        ),
    ] = False,
    listing_max_workers: Annotated[
        int | None,
        typer.Option(
            envvar="DICOGIS_LISTING_MAX_WORKERS",
            help="Maximum worker threads used when --opt-parallel-scan is enabled. "
            "Ignored otherwise. Defaults to ThreadPoolExecutor's own default "
            "(based on CPU count).",
        ),
    ] = None,
    language: Annotated[
        AvailableLocales | None,
        typer.Option(
            case_sensitive=False,
            envvar="DICOGIS_DEFAULT_LANGUAGE",
            help="Force language to use. If not set, the current default locale is used.",
        ),
    ] = None,
    verbose: Annotated[
        bool,
        typer.Option(
            envvar="DICOGIS_DEBUG",
            help="Increase verbosity to show debug logs.",
        ),
    ] = False,
):
    """List, extract metadata from geospatial datasets (files or database) and store it
    as files.

    Make an inventory of geodata files starting from a folder and/or
    databases using connection listed in pg_service.conf and store everything in an
    output file.
    \f
    Args:
        input_folder: starting folder for files. Defaults to None.
        formats: List of files extensions to include into listing. Defaults to every
            supported formats.
        pg_services: name(s) of PostgreSQL services to use. Repeatable. If None,
            database listing is ignored. Defaults to None.
        pg_excluded_schemas: PostgreSQL schemas whose tables are ignored. Repeatable,
            or separated by commas. Defaults to None.
        language: language code to use. If not set, the current default locale is used.
            Defaults to None.
        opt_reference: describe the datasets with the reference. Defaults to True.
        reference_source: where the reference is. Defaults to None: none.
        verbose: enable verbose mode. Defaults to False.
    """
    # start logging
    if verbose:
        state["verbose"] = True

    logmngr = LogManager(
        console_level=logging.DEBUG if verbose else logging.WARNING,
        file_level=logging.DEBUG if verbose else logging.INFO,
        label=f"{__package_name__}-cli-inventory",
        folder=get_log_dir(),
    )
    # add headers
    logmngr.headers()
    logger.debug(
        f"CLI passed parameters: {input_folder=} - {formats=} - {pg_services=} - "
        f"{pg_excluded_schemas=} - "
        f"{verbose=} -{language=}"
    )

    # duration of the inventory, in the summary of the Excel workbook
    started_at = datetime.now()

    # check minimal parameters
    # note: pg_services defaults to [] not to None
    if input_folder is None and not pg_services:
        rich_print(
            "[bold red]Error: You must provide at least one of the options: "
            "input_folder or pg_services[/bold red]"
        )
        raise typer.Exit(code=1)

    if not GDAL_IS_AVAILABLE:
        rich_print(
            "[bold red]Error: GDAL (and its Python bindings) is required to run an "
            "inventory but is not installed.[/bold red]\n"
            "See https://guts.github.io/DicoGIS/usage/installation.html for how to "
            "install it, including with pipx."
        )
        raise typer.Exit(code=1)
    use_gdal_exceptions()

    # imported here rather than at module level: GDAL is an optional dependency
    # (see pyproject.toml `gdal` extra), so importing it eagerly would break every
    # dicogis-cli invocation, even --help/--version, when GDAL isn't installed
    from dicogis.georeaders.process_files import ProcessingFiles

    # drop requested formats the installed GDAL build can't actually read
    # (some drivers, e.g. Geoconcept or ECW, are optional/plugin drivers not
    # included in every GDAL packaging)
    # all of them, those of the installed GDAL: "all" in the summary of the workbook
    all_formats = formats == default_formats
    requested_formats = [fmt.strip() for fmt in formats.split(",") if fmt.strip()]
    available_gdal_drivers = get_available_gdal_drivers()
    unsupported_formats = [
        fmt
        for fmt in requested_formats
        if not is_format_supported_by_gdal(fmt, available_gdal_drivers)
    ]
    if unsupported_formats:
        rich_print(
            "[bold yellow]Warning: the installed GDAL build does not support the "
            f"following requested format(s), they will be ignored: "
            f"{', '.join(unsupported_formats)}[/bold yellow]"
        )
        formats = ",".join(
            fmt for fmt in requested_formats if fmt not in unsupported_formats
        )

    # i18n
    if language is None:
        language = getlocale()
    localized_strings = TextsManager().load_texts(language_code=language)

    # checked first: the name of the output depends on the usable services
    if pg_services:
        pg_services = check_usable_pg_services(requested_pg_services=pg_services)
        if not len(pg_services):
            logger.error("None of the specified pg_services is available.")
            raise typer.Exit(1)

    # a single output for the files and the databases: the serializer adds their
    # sheets (or files) to the same workbook (or folder)
    output_path = determine_output_path(
        output_path=output_path,
        output_format=output_format,
        input_folder=input_folder,
        pg_services=pg_services,
    )
    output_serializer = MetadatasetSerializerBase.get_serializer_from_parameters(
        enricher=load_enricher(
            language=language, source=reference_source, enabled=opt_reference
        ),
        format_or_serializer=output_format,
        localized_strings=localized_strings,
        output_path=output_path,
        opt_prettify_size=opt_prettify_size,
        opt_raw_path=opt_raw_path,
        language=language,
        opt_include_original_path=opt_include_original_path,
        inventory_context=InventoryContext(
            interface="dicogis-cli",
            input_folder=input_folder,
            formats=None if all_formats else formats.split(","),
            pg_services=list(pg_services or []),
            pg_excluded_schemas=list(parse_schemas(pg_excluded_schemas)),
            # an AvailableLocales, or the system locale: (code, encoding)
            language=getattr(language, "value", language)
            if not isinstance(language, tuple)
            else language[0],
            opt_quick_fail=opt_quick_fail,
            opt_tracking=opt_experimental_tracking,
            started_at=started_at,
        ),
    )

    # look for geographic data files
    if input_folder is not None:
        li_vectors = []
        (
            num_folders,
            li_shapefiles,
            li_mapinfo_tab,
            li_kml,
            li_gml,
            li_geojson,
            li_geotiff,
            li_gxt,
            li_raster,
            li_file_database_esri,
            li_dxf,
            li_dwg,
            li_dgn,
            li_cdao,
            li_file_databases,
            li_file_database_spatialite,
            li_file_database_geopackage,
        ) = find_geodata_files(
            start_folder=input_folder,
            parallel_scan=opt_parallel_scan,
            max_workers=listing_max_workers,
        )

        rich_print(
            "Found: "
            f"{len(li_shapefiles)} shapefiles - "
            f"{len(li_mapinfo_tab)} tables (MapInfo) - "
            f"{len(li_kml)} KML - "
            f"{len(li_gml)} GML - "
            f"{len(li_geojson)} GeoJSON - "
            f"{len(li_gxt)} GXT - "
            f"{len(li_raster)} rasters - "
            f"{len(li_file_databases)} file databases - "
            f"{len(li_cdao)} CAO/DAO - "
            f"in {num_folders}{localized_strings.get('log_numfold')}"
        )

        # grouping vectors lists
        li_vectors.extend(li_shapefiles)
        li_vectors.extend(li_mapinfo_tab)
        li_vectors.extend(li_kml)
        li_vectors.extend(li_gml)
        li_vectors.extend(li_geojson)
        li_vectors.extend(li_gxt)

        # check if there are some layers into the folder structure
        if not (
            len(li_vectors) + len(li_raster) + len(li_file_databases) + len(li_cdao)
        ):
            logger.error(localized_strings.get("nodata"))
            # the databases may still have some
            if not pg_services:
                raise typer.Exit(1)
        else:
            # instanciate geofiles processor
            geofiles_processor = ProcessingFiles(
                serializer=output_serializer,
                localized_strings=localized_strings,
                # list by tabs
                li_vectors=li_vectors,
                li_rasters=li_raster,
                li_file_databases=li_file_databases,
                li_cdao=li_cdao,
                # list by formats
                li_dxf=li_dxf,
                li_flat_geodatabase_esri_filegdb=li_file_database_esri,
                li_flat_geodatabase_spatialite=li_file_database_spatialite,
                li_flat_geodatabase_geopackage=li_file_database_geopackage,
                li_geojson=li_geojson,
                li_gml=li_gml,
                li_gxt=li_gxt,
                li_kml=li_kml,
                li_mapinfo_tab=li_mapinfo_tab,
                li_shapefiles=li_shapefiles,
                # options
                opt_analyze_cdao="dgn" in formats,
                opt_analyze_esri_filegdb="file_geodatabase_esri" in formats,
                opt_analyze_geopackage="file_geodatabase_geopackage" in formats,
                opt_analyze_geojson="geojson" in formats,
                opt_analyze_gml="gml" in formats,
                opt_analyze_gxt="gxt" in formats,
                opt_analyze_kml="kml" in formats,
                opt_analyze_mapinfo_tab="mapinfo_tab" in formats,
                opt_analyze_raster=any([fmt.name in formats for fmt in FormatsRaster]),
                opt_analyze_shapefiles="esri_shapefile" in formats,
                opt_analyze_spatialite="file_geodatabase_spatialite" in formats,
                # misc
                opt_quick_fail=opt_quick_fail,
                opt_hash_features=opt_hash_features,
            )

            # sheets and progress bar
            total_files = geofiles_processor.count_files_to_process()
            rich_print(f"Start analyzing {total_files} files...")

            scope = folder_scope(input_folder)
            with tracked_scan(
                scope,
                geofiles_processor.analyzed_formats(),
                database_path,
                enabled=opt_experimental_tracking,
            ) as tracker:
                geofiles_processor.process_datasets_in_queue(tracker=tracker)
            report_tracking(tracker, scope, output_serializer)
            if tracker is not None:
                # saved once more: the statuses are known once the scan has ended
                output_serializer.post_serializing()

            send_system_notify(
                notification_title="DicoGIS analysis ended",
                notification_message=f"DicoGIS successfully processed {total_files} files.",
                notification_sound=opt_notify_sound,
            )

    # look for geographic database
    if pg_services:
        rich_print("Start looking for geographic table in PostGIS...")
        # configure output workbook
        output_serializer.pre_serializing(has_sgbd=True)

        total_layers, failed_pg_services = serialize_pg_services(
            pg_services=pg_services,
            output_serializer=output_serializer,
            localized_strings=localized_strings,
            excluded_schemas=pg_excluded_schemas,
            opt_tracking=opt_experimental_tracking,
            database_path=database_path,
            opt_hash_features=opt_hash_features,
        )

        # nothing could be read: fail instead of writing an empty inventory and
        # reporting success, which a calling script would take at face value
        if len(failed_pg_services) == len(pg_services):
            logger.error(
                "Connection failed for every requested PostgreSQL service: "
                f"{', '.join(failed_pg_services)}."
            )
            rich_print(
                "[bold red]Error: connection failed for every requested PostgreSQL "
                f"service ({', '.join(failed_pg_services)}).[/bold red]"
            )
            raise typer.Exit(code=1)

        output_serializer.post_serializing()

        send_system_notify(
            notification_title="DicoGIS analysis ended",
            notification_message="DicoGIS successfully processed "
            f"{total_layers} PostGIS tables. "
            "\nOpen the application to save the workbook.",
            notification_sound=opt_notify_sound,
        )

    if opt_open_output:
        typer.launch(url=f"{output_path.resolve()}")

    logger.info(f"Logs stored in {get_log_dir()}")
