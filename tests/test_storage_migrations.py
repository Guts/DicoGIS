#! python3  # noqa: E265


"""
Tests for the migrations of the database schema.

Usage from the repo root folder:
    pytest tests/test_storage_migrations.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import sqlite3
from collections.abc import Iterator

# 3rd party
import pytest

# project
from dicogis.storage.migrations import (
    MIGRATIONS,
    DatabaseTooRecentError,
    apply_migrations,
    get_schema_version,
)


# ##############################################################################
# ########## Globals ###############
# ##################################

SCRIPTS: tuple[str, ...] = (
    "CREATE TABLE test_first (id INTEGER PRIMARY KEY);",
    "CREATE TABLE test_second (id INTEGER PRIMARY KEY);",
)


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def connection() -> Iterator[sqlite3.Connection]:
    """In-memory database."""
    connection = sqlite3.connect(":memory:")
    yield connection
    connection.close()


def _tables(connection: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_new_database_is_at_version_0(connection: sqlite3.Connection):
    assert get_schema_version(connection) == 0


def test_every_script_is_applied_in_order(connection: sqlite3.Connection):
    assert apply_migrations(connection, SCRIPTS) == 2
    assert _tables(connection) == {"test_first", "test_second"}


def test_only_new_scripts_are_applied(connection: sqlite3.Connection):
    apply_migrations(connection, SCRIPTS[:1])

    # the first script would fail if run again: the table exists
    assert apply_migrations(connection, SCRIPTS) == 2


def test_up_to_date_database_is_left_as_is(connection: sqlite3.Connection):
    apply_migrations(connection, SCRIPTS)

    assert apply_migrations(connection, SCRIPTS) == 2


def test_failing_script_keeps_the_previous_version(connection: sqlite3.Connection):
    scripts = (
        SCRIPTS[0],
        "CREATE TABLE test_partial (id INTEGER); SELECT * FROM missing_table;",
    )

    with pytest.raises(sqlite3.OperationalError):
        apply_migrations(connection, scripts)

    assert get_schema_version(connection) == 1
    assert _tables(connection) == {"test_first"}
    assert not connection.in_transaction


def test_more_recent_database_is_refused(connection: sqlite3.Connection):
    apply_migrations(connection, SCRIPTS)

    with pytest.raises(DatabaseTooRecentError):
        apply_migrations(connection, SCRIPTS[:1])


def test_released_migrations_apply_to_a_new_database(connection: sqlite3.Connection):
    assert apply_migrations(connection) == len(MIGRATIONS)
