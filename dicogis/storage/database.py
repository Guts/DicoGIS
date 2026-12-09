#! python3  # noqa: E265

"""Local SQLite database of DicoGIS.

One file, shared by the features needing to keep data from one run to the next
(tracking of the inventoried datasets, recurring attributes...). It relies on the
standard library only, so that it also works inside QGIS.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import sqlite3
from os import getenv
from pathlib import Path

# project
from dicogis.storage.migrations import MIGRATIONS, apply_migrations
from dicogis.utils.app_dir import (
    SQLITE_SIDECAR_SUFFIXES,
    adopt_legacy_file,
    get_data_dir,
)
from dicogis.utils.paths import absolute_path


# ############################################################################
# ########## Globals ###############
# ##################################

DATABASE_PATH_ENV_VAR = "DICOGIS_DATABASE_PATH"
DATABASE_FILENAME = "dicogis.sqlite"


# ############################################################################
# ########## Functions #############
# ##################################


def get_database_path() -> Path:
    """Path of the database: `DICOGIS_DATABASE_PATH`, or in the data folder.

    Returns:
        absolute path of the database file, which may not exist yet
    """
    if env_value := getenv(DATABASE_PATH_ENV_VAR):
        return absolute_path(Path(env_value).expanduser())
    return get_data_dir() / DATABASE_FILENAME


def open_database(
    database_path: Path | None = None, migrations: tuple[str, ...] = MIGRATIONS
) -> sqlite3.Connection:
    """Open the database, creating it if needed, with its schema up to date.

    Args:
        database_path: path of the database file. Defaults to `get_database_path()`.
        migrations: SQL scripts upgrading the schema, see `apply_migrations()`.

    Returns:
        connection to the database, whose rows are `sqlite3.Row`. To close by the
        caller.
    """
    if database_path is None:
        database_path = adopt_legacy_file(
            get_database_path(), sidecar_suffixes=SQLITE_SIDECAR_SUFFIXES
        )
    database_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(database_path)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        apply_migrations(connection, migrations)
    except Exception:
        connection.close()
        raise
    return connection
