#! python3  # noqa: E265


"""
Tests for the tables of the tracking of inventoried datasets.

Usage from the repo root folder:
    pytest tests/test_storage_migrations_tracking.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import sqlite3
from collections.abc import Iterator
from pathlib import Path

# 3rd party
import pytest

# project
from dicogis.storage.database import open_database


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Database with the released migrations."""
    connection = open_database(tmp_path / "dicogis.sqlite")
    yield connection
    connection.close()


def _add_scan(connection: sqlite3.Connection) -> int:
    return connection.execute(
        "INSERT INTO tracking_scan (scope, formats, dicogis_version, started_at) "
        "VALUES ('/data', 'esri_shapefile', '4.3.0', '2026-12-08T10:00:00')"
    ).lastrowid


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_scan_starts_running(connection: sqlite3.Connection):
    scan_id = _add_scan(connection)

    status = connection.execute(
        "SELECT status FROM tracking_scan WHERE id = ?", (scan_id,)
    ).fetchone()["status"]

    assert status == "running"


def test_unknown_status_is_refused(connection: sqlite3.Connection):
    scan_id = _add_scan(connection)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "UPDATE tracking_scan SET status = 'whatever' WHERE id = ?", (scan_id,)
        )


def test_state_needs_a_known_dataset(connection: sqlite3.Connection):
    scan_id = _add_scan(connection)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO tracking_state (scan_id, location) VALUES (?, '/data/a.shp')",
            (scan_id,),
        )


def test_state_of_a_dataset(connection: sqlite3.Connection):
    scan_id = _add_scan(connection)
    connection.execute(
        "INSERT INTO tracking_dataset (location, first_seen_scan, last_seen_scan) "
        "VALUES ('/data/a.shp', ?, ?)",
        (scan_id, scan_id),
    )
    connection.execute(
        "INSERT INTO tracking_state (scan_id, location, status) "
        "VALUES (?, '/data/a.shp', 'new')",
        (scan_id,),
    )

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "UPDATE tracking_state SET status = 'whatever' WHERE scan_id = ?",
            (scan_id,),
        )
