#! python3  # noqa: E265


"""
Tests for the installations recorded in the tracking database.

Usage from the repo root folder:
    pytest tests/test_tracking_instance.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

# 3rd party
import pytest

# project
from dicogis.storage.database import open_database
from dicogis.tracking.instance import (
    INSTANCE_ID_FILENAME,
    RECORD_USER_ENV_VAR,
    get_instance_id,
    register_instance,
)


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Tracking database."""
    connection = open_database(tmp_path / "dicogis.sqlite")
    yield connection
    connection.close()


def _instance(connection: sqlite3.Connection) -> sqlite3.Row:
    return connection.execute("SELECT * FROM tracking_instance").fetchone()


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_instance_id_is_created_then_kept(tmp_path: Path):
    instance_id = get_instance_id(tmp_path)

    assert UUID(instance_id)
    assert get_instance_id(tmp_path) == instance_id
    assert (tmp_path / INSTANCE_ID_FILENAME).read_text() == instance_id


def test_instance_id_of_the_former_folder_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Moved from the folder of DicoGIS <= 4.2 to the data folder, unchanged."""
    legacy_folder = tmp_path / "legacy"
    legacy_folder.mkdir()
    former_id = "12345678-1234-5678-1234-567812345678"
    (legacy_folder / INSTANCE_ID_FILENAME).write_text(former_id)
    monkeypatch.setattr("dicogis.utils.app_dir.get_app_dir", lambda: legacy_folder)
    monkeypatch.setattr(
        "dicogis.tracking.instance.get_data_dir", lambda: tmp_path / "data"
    )

    assert get_instance_id() == former_id
    assert (tmp_path / "data" / INSTANCE_ID_FILENAME).read_text() == former_id
    assert not (legacy_folder / INSTANCE_ID_FILENAME).exists()


def test_corrupted_instance_id_is_replaced(tmp_path: Path):
    (tmp_path / INSTANCE_ID_FILENAME).write_text("not a uuid")

    assert UUID(get_instance_id(tmp_path))


def test_write_is_traced_apart_from_read(
    connection: sqlite3.Connection, tmp_path: Path
):
    instance_id = register_instance(connection, "write", app_dir=tmp_path)

    row = _instance(connection)
    assert row["id"] == instance_id
    assert row["hostname"]
    assert row["os"]
    assert row["dicogis_version"]
    assert row["qgis_version"] is None
    assert row["last_write_at"] is not None
    assert row["last_read_at"] is None


def test_read_keeps_the_first_seen_date_and_the_last_write(
    connection: sqlite3.Connection, tmp_path: Path
):
    register_instance(connection, "write", app_dir=tmp_path)
    first = _instance(connection)

    register_instance(connection, "read", app_dir=tmp_path)

    row = _instance(connection)
    assert row["first_seen_at"] == first["first_seen_at"]
    assert row["last_write_at"] == first["last_write_at"]
    assert row["last_read_at"] is not None
    assert (
        connection.execute("SELECT COUNT(*) FROM tracking_instance").fetchone()[0] == 1
    )


def test_user_is_recorded_by_default(
    connection: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv(RECORD_USER_ENV_VAR, raising=False)
    monkeypatch.setattr("getpass.getuser", lambda: "jdoe")

    register_instance(connection, "write", app_dir=tmp_path)

    assert _instance(connection)["user_name"] == "jdoe"


def test_user_opt_out(
    connection: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv(RECORD_USER_ENV_VAR, "false")
    monkeypatch.setattr("getpass.getuser", lambda: "jdoe")

    register_instance(connection, "write", app_dir=tmp_path)

    assert _instance(connection)["user_name"] is None


def test_unknown_user_is_left_empty(
    connection: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def _no_user() -> str:
        raise OSError("no account")

    monkeypatch.delenv(RECORD_USER_ENV_VAR, raising=False)
    monkeypatch.setattr("getpass.getuser", _no_user)

    register_instance(connection, "write", app_dir=tmp_path)

    assert _instance(connection)["user_name"] is None


def test_qgis_version_inside_qgis(
    connection: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "dicogis.tracking.instance.qgis_application_is_running", lambda: True
    )
    monkeypatch.setitem(
        sys.modules,
        "qgis.core",
        SimpleNamespace(Qgis=SimpleNamespace(version=lambda: "4.4.0-Norrköping")),
    )

    register_instance(connection, "read", app_dir=tmp_path)

    assert _instance(connection)["qgis_version"] == "4.4.0-Norrköping"
