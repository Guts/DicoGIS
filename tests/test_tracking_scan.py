#! python3  # noqa: E265


"""
Tests for the tracking of an inventory, as both entry points run it.

Usage from the repo root folder:
    pytest tests/test_tracking_scan.py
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
from dicogis.models.metadataset import MetaVectorDataset
from dicogis.storage.database import open_database
from dicogis.tracking.scan import (
    TRACKING_ENV_VAR,
    folder_scope,
    pg_service_scope,
    record_dataset,
    summarize_changes,
    tracked_scan,
    tracking_is_enabled,
)
from dicogis.tracking.tracker import DatasetChange, ScanTracker, TrackingStatus


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture(autouse=True)
def app_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep the identifier of the installation out of the user's folders, the
    former one included."""
    folder = tmp_path / "app"
    folder.mkdir()
    monkeypatch.setattr("dicogis.tracking.instance.get_data_dir", lambda: folder)
    monkeypatch.setattr("dicogis.utils.app_dir.get_app_dir", lambda: folder / "old")
    return folder


@pytest.fixture
def database(tmp_path: Path) -> Path:
    """Tracking database, not created yet."""
    return tmp_path / "dicogis.sqlite"


def _dataset(path: Path) -> MetaVectorDataset:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("data")
    return MetaVectorDataset(
        name=path.stem, path=path, features_objects_count=1, processing_succeeded=True
    )


def _scans(database: Path) -> list[tuple[str, str]]:
    connection = open_database(database)
    try:
        return [
            (row["scope"], row["status"])
            for row in connection.execute(
                "SELECT scope, status FROM tracking_scan ORDER BY id"
            )
        ]
    finally:
        connection.close()


# ##############################################################################
# ########## Tests #################
# ##################################


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, False), ("false", False), ("0", False), ("true", True), ("1", True)],
)
def test_tracking_is_enabled_by_its_variable(
    monkeypatch: pytest.MonkeyPatch, value: str | None, expected: bool
) -> None:
    if value is None:
        monkeypatch.delenv(TRACKING_ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(TRACKING_ENV_VAR, value)
    assert tracking_is_enabled() is expected


def test_scopes(tmp_path: Path) -> None:
    assert folder_scope(tmp_path) == tmp_path.absolute().as_posix()
    assert pg_service_scope("prod") == "postgresql://service=prod"


def test_disabled_scan_touches_no_database(database: Path) -> None:
    with tracked_scan("scope", {"esri_shapefile"}, database, enabled=False) as tracker:
        assert tracker is None
    assert not database.exists()


def test_completed_scans_compare(tmp_path: Path, database: Path) -> None:
    dataset = _dataset(tmp_path / "data" / "roads.shp")

    with tracked_scan("scope", {"esri_shapefile"}, database) as tracker:
        record_dataset(tracker, dataset, "esri_shapefile")
    assert tracker.changes == [
        DatasetChange(dataset.stable_location, TrackingStatus.NEW)
    ]

    with tracked_scan("scope", {"esri_shapefile"}, database) as tracker:
        record_dataset(tracker, dataset, "esri_shapefile")
    (change,) = tracker.changes
    assert change.status == TrackingStatus.UNCHANGED
    # compared to the start of the first scan
    assert change.compared_to is not None
    assert _scans(database) == [("scope", "completed"), ("scope", "completed")]


def test_scan_raising_is_canceled(tmp_path: Path, database: Path) -> None:
    dataset = _dataset(tmp_path / "data" / "roads.shp")

    with (
        pytest.raises(KeyboardInterrupt),
        tracked_scan("scope", {"esri_shapefile"}, database) as tracker,
    ):
        record_dataset(tracker, dataset, "esri_shapefile")
        raise KeyboardInterrupt

    assert tracker.changes == []
    assert _scans(database) == [("scope", "canceled")]


def test_unusable_database_leaves_the_scan_untracked(tmp_path: Path) -> None:
    # a folder where the database file should be
    database = tmp_path / "folder.sqlite"
    database.mkdir()

    with tracked_scan("scope", {"esri_shapefile"}, database) as tracker:
        assert tracker is None


def test_failure_after_opening_closes_the_database(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(self: ScanTracker) -> int:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ScanTracker, "start_scan", fail)
    with tracked_scan("scope", {"esri_shapefile"}, database) as tracker:
        assert tracker is None


def test_failure_at_the_end_does_not_raise(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(self: ScanTracker, completed: bool = True) -> list:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ScanTracker, "end_scan", fail)
    with tracked_scan("scope", {"esri_shapefile"}, database) as tracker:
        assert tracker is not None


def test_record_without_tracker_does_nothing(tmp_path: Path) -> None:
    record_dataset(None, _dataset(tmp_path / "roads.shp"), "esri_shapefile")


def test_record_failing_does_not_raise(tmp_path: Path, database: Path) -> None:
    connection = open_database(database)
    tracker = ScanTracker(connection, "scope", {"esri_shapefile"})
    tracker.start_scan()
    connection.close()

    record_dataset(tracker, _dataset(tmp_path / "roads.shp"), "esri_shapefile")


def test_summarize_changes() -> None:
    changes = [
        DatasetChange("a", TrackingStatus.MODIFIED),
        DatasetChange("b", TrackingStatus.NEW),
        DatasetChange("c", TrackingStatus.NEW),
    ]
    assert summarize_changes(changes) == "2 new, 1 modified"
    assert summarize_changes([]) == ""
