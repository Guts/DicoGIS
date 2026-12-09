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

# version 1: tracking of the inventoried datasets, one state per dataset and scan
_TRACKING_TABLES = """
CREATE TABLE tracking_scan (
    id INTEGER PRIMARY KEY,
    -- folder or PostgreSQL service inventoried: a scan compares to the previous
    -- completed one of the same scope
    scope TEXT NOT NULL,
    -- formats analyzed, sorted and separated by commas: a dataset is only gone
    -- if its format was analyzed by both scans
    formats TEXT NOT NULL,
    dicogis_version TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'completed', 'canceled'))
);
CREATE INDEX tracking_scan_by_scope ON tracking_scan (scope, status, id);

CREATE TABLE tracking_dataset (
    -- MetaDataset.stable_location, or MetaDatabaseFlat.layer_location()
    location TEXT PRIMARY KEY,
    uuid TEXT,
    dataset_type TEXT,
    format TEXT,
    first_seen_scan INTEGER NOT NULL REFERENCES tracking_scan (id),
    last_seen_scan INTEGER NOT NULL REFERENCES tracking_scan (id)
);

CREATE TABLE tracking_state (
    scan_id INTEGER NOT NULL REFERENCES tracking_scan (id) ON DELETE CASCADE,
    location TEXT NOT NULL REFERENCES tracking_dataset (location),
    storage_fingerprint TEXT,
    content_signature TEXT,
    schema_signature TEXT,
    features_signature TEXT,
    storage_size INTEGER,
    features_count INTEGER,
    processing_succeeded INTEGER,
    error_type TEXT,
    -- compared to the previous scan of the same scope, set at the end of the scan
    status TEXT CHECK (
        status IN (
            'new', 'unchanged', 'touched', 'modified', 'moved', 'gone', 'error'
        )
    ),
    -- location the dataset had before it moved
    moved_from TEXT,
    PRIMARY KEY (scan_id, location)
);
"""

# version 2: installations of DicoGIS reading or writing the database (shared file)
_TRACKING_INSTANCES = """
CREATE TABLE tracking_instance (
    -- UUID of the installation, kept in its application folder
    id TEXT PRIMARY KEY,
    hostname TEXT,
    -- account of the operating system, unless DICOGIS_TRACKING_RECORD_USER=false
    user_name TEXT,
    os TEXT,
    -- last versions seen
    dicogis_version TEXT,
    qgis_version TEXT,
    first_seen_at TEXT NOT NULL,
    -- read: the database consulted; write: a scan recorded
    last_read_at TEXT,
    last_write_at TEXT
);
ALTER TABLE tracking_scan ADD COLUMN instance_id TEXT REFERENCES tracking_instance (id);
"""

# SQL scripts, in the order they are applied
MIGRATIONS: tuple[str, ...] = (_TRACKING_TABLES, _TRACKING_INSTANCES)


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
