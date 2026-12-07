#! python3  # noqa: E265

"""Migrations of the DicoGIS database schema.

Each script of `MIGRATIONS` upgrades the schema by one version: the first one to
version 1, and so on. The version reached is kept in the database itself
(`PRAGMA user_version`), so that only the scripts it hasn't run yet are applied.

A script, once released, never changes: a change of schema is a new script appended
to the tuple. Tables are prefixed by the feature owning them (`tracking_`,
`attribute_`...).
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
import sqlite3


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

# SQL scripts, in the order they are applied
MIGRATIONS: tuple[str, ...] = ()


# ############################################################################
# ########## Classes ###############
# ##################################


class DatabaseTooRecentError(RuntimeError):
    """The database was upgraded by a more recent DicoGIS than the running one."""


# ############################################################################
# ########## Functions #############
# ##################################


def get_schema_version(connection: sqlite3.Connection) -> int:
    """Read the version of the schema of a database.

    Args:
        connection: connection to the database

    Returns:
        version of the schema, 0 for a new database
    """
    return connection.execute("PRAGMA user_version").fetchone()[0]


def apply_migrations(
    connection: sqlite3.Connection, migrations: tuple[str, ...] = MIGRATIONS
) -> int:
    """Upgrade the schema of a database to the last version.

    Each script runs in its own transaction with the update of the version: a
    script that fails leaves the database at the previous version.

    Args:
        connection: connection to the database
        migrations: SQL scripts, the first one upgrading to version 1

    Raises:
        DatabaseTooRecentError: if the schema is more recent than the last script
        sqlite3.Error: if a script fails

    Returns:
        version of the schema after the upgrade
    """
    version = get_schema_version(connection)
    if version > len(migrations):
        raise DatabaseTooRecentError(
            f"The database schema is at version {version}, this DicoGIS knows "
            f"up to version {len(migrations)}: upgrade DicoGIS."
        )

    for number, script in enumerate(migrations[version:], start=version + 1):
        logger.info(f"Upgrading the database schema to version {number}.")
        try:
            connection.executescript(
                f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;"
            )
        except sqlite3.Error:
            if connection.in_transaction:
                connection.rollback()
            raise

    return get_schema_version(connection)
