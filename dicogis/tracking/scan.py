#! python3  # noqa: E265

"""Tracking of an inventory, as both entry points run it: experimental, off unless
asked for.

A tracking failure (database unreachable, locked, too recent...) never stops the
inventory: it is logged, and the inventory goes on untracked.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
import sqlite3
from collections import Counter
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from os import getenv
from pathlib import Path

# project
from dicogis.models.metadataset import MetaDataset
from dicogis.storage.database import open_database
from dicogis.storage.migrations import DatabaseTooRecentError
from dicogis.tracking.tracker import DatasetChange, ScanTracker, TrackingStatus
from dicogis.utils.paths import absolute_path
from dicogis.utils.str2bool import str2bool


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

TRACKING_ENV_VAR = "DICOGIS_EXPERIMENTAL_TRACKING"
# format of the tables, in the formats of a scan of a PostgreSQL service
POSTGIS_FORMAT = "postgis"

# errors of the tracking database, which leave the inventory untracked
_TRACKING_ERRORS = (sqlite3.Error, OSError, DatabaseTooRecentError)


# ############################################################################
# ########## Functions #############
# ##################################


def tracking_is_enabled() -> bool:
    """Tell whether the tracking is enabled by its environment variable.

    Returns:
        True if `DICOGIS_EXPERIMENTAL_TRACKING` is set to a true value
    """
    return str2bool(getenv(TRACKING_ENV_VAR, "false")) is True


def folder_scope(folder: Path) -> str:
    """Scope of the scan of a folder: its absolute path.

    Args:
        folder: folder inventoried

    Returns:
        scope of the scan
    """
    return absolute_path(folder).as_posix()


def pg_service_scope(service: str) -> str:
    """Scope of the scan of a PostgreSQL service, as its tables name it.

    Args:
        service: name of the PostgreSQL service

    Returns:
        scope of the scan
    """
    return f"postgresql://service={service}"


@contextmanager
def tracked_scan(
    scope: str,
    formats: Iterable[str],
    database_path: Path | None = None,
    enabled: bool = True,
) -> Iterator[ScanTracker | None]:
    """Track a scan: started on entering, ended on leaving.

    The scan is completed if the block ends normally, canceled if it raises
    (cancellation by the user included), and never a reference then.

    Args:
        scope: folder or PostgreSQL service inventoried, see `folder_scope()` and
            `pg_service_scope()`
        formats: formats analyzed
        database_path: tracking database. Defaults to `get_database_path()`.
        enabled: False to leave the scan untracked. Defaults to True.

    Yields:
        tracker to record the datasets read with `record_dataset()`, or None if
        untracked or the tracking database can't be used
    """
    if not enabled:
        yield None
        return

    connection = None
    try:
        connection = open_database(database_path)
        tracker = ScanTracker(connection, scope, formats)
        tracker.start_scan()
    except _TRACKING_ERRORS as err:
        logger.warning(f"Tracking disabled for this scan of {scope}: {err}")
        if connection is not None:
            connection.close()
        yield None
        return

    completed = False
    try:
        yield tracker
        completed = True
    finally:
        try:
            tracker.end_scan(completed=completed)
        except _TRACKING_ERRORS as err:
            logger.warning(f"Ending the tracking of the scan of {scope} failed: {err}")
        finally:
            connection.close()


def record_dataset(
    tracker: ScanTracker | None, metadataset: MetaDataset, format_name: str
) -> None:
    """Record a dataset read, unless tracking is disabled, without ever raising.

    Args:
        tracker: tracker of the scan, None if untracked
        metadataset: dataset read
        format_name: format of the dataset, as named in the formats of the scan
    """
    if tracker is None:
        return
    try:
        tracker.record(metadataset, format_name)
    except _TRACKING_ERRORS as err:
        logger.warning(f"Tracking of {metadataset.name} failed: {err}")


def summarize_changes(changes: Iterable[DatasetChange]) -> str:
    """Count the datasets by status, in a line for the end of a run.

    Args:
        changes: status of each dataset

    Returns:
        e.g. `2 new, 1 modified`, or an empty string without any dataset
    """
    counts = Counter(change.status for change in changes)
    return ", ".join(
        f"{counts[status]} {status.value}"
        for status in TrackingStatus
        if counts[status]
    )
