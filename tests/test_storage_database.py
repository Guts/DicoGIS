#! python3  # noqa: E265


"""
Tests for the local SQLite database.

Usage from the repo root folder:
    pytest tests/test_storage_database.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import sqlite3
from pathlib import Path

# 3rd party
import pytest

# project
from dicogis.storage import database
from dicogis.storage.database import (
    DATABASE_FILENAME,
    DATABASE_PATH_ENV_VAR,
    get_database_path,
    open_database,
)
from dicogis.storage.migrations import get_schema_version


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_default_path_is_in_the_data_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.delenv(DATABASE_PATH_ENV_VAR, raising=False)
    monkeypatch.setattr(database, "get_data_dir", lambda: tmp_path)

    assert get_database_path() == tmp_path / DATABASE_FILENAME


def test_open_moves_the_database_of_the_former_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    legacy_folder = tmp_path / "legacy"
    legacy_folder.mkdir()
    open_database(legacy_folder / DATABASE_FILENAME).close()
    monkeypatch.delenv(DATABASE_PATH_ENV_VAR, raising=False)
    monkeypatch.setattr(database, "get_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr("dicogis.utils.app_dir.get_app_dir", lambda: legacy_folder)

    open_database().close()

    assert (tmp_path / "data" / DATABASE_FILENAME).is_file()
    assert not (legacy_folder / DATABASE_FILENAME).exists()


def test_environment_variable_sets_the_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv(
        DATABASE_PATH_ENV_VAR, str(tmp_path / "sub" / ".." / "db.sqlite")
    )

    assert get_database_path() == tmp_path / "db.sqlite"


def test_open_creates_the_folder_and_migrates(tmp_path: Path):
    database_path = tmp_path / "new_folder" / "db.sqlite"

    connection = open_database(
        database_path, migrations=("CREATE TABLE test_table (id INTEGER);",)
    )
    try:
        assert database_path.is_file()
        assert get_schema_version(connection) == 1
        assert isinstance(connection.execute("SELECT 1 AS one").fetchone(), sqlite3.Row)
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()


def test_open_uses_the_environment_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    database_path = tmp_path / "from_env.sqlite"
    monkeypatch.setenv(DATABASE_PATH_ENV_VAR, str(database_path))

    open_database(migrations=()).close()

    assert database_path.is_file()


def test_failed_migration_closes_the_connection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    connections: list[sqlite3.Connection] = []
    real_connect = sqlite3.connect

    def _recording_connect(*args: object, **kwargs: object) -> sqlite3.Connection:
        connections.append(real_connect(*args, **kwargs))
        return connections[-1]

    monkeypatch.setattr(database.sqlite3, "connect", _recording_connect)

    with pytest.raises(sqlite3.OperationalError):
        open_database(tmp_path / "db.sqlite", migrations=("SELECT * FROM missing;",))

    with pytest.raises(sqlite3.ProgrammingError):
        connections[0].execute("SELECT 1")
