#! python3  # noqa: E265


"""
Tests for the tracking of datasets from one scan to the next.

Usage from the repo root folder:
    pytest tests/test_tracking_tracker.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import os
import sqlite3
from collections.abc import Iterable, Iterator
from pathlib import Path

# 3rd party
import pytest

# project
from dicogis.models.database_connection import DatabaseConnection
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaDataset,
    MetaVectorDataset,
)
from dicogis.storage.database import open_database
from dicogis.tracking.tracker import (
    ChangedAspect,
    DatasetChange,
    ScanTracker,
    TrackingStatus,
)


# ##############################################################################
# ########## Globals ###############
# ##################################

SHP = "esri_shapefile"
GPKG = "file_geodatabase_geopackage"


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Tracking database."""
    connection = open_database(tmp_path / "dicogis.sqlite")
    yield connection
    connection.close()


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """Folder inventoried."""
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


def _write(path: Path, content: str = "data", mtime_ns: int = 1_000_000_000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    os.utime(path, ns=(mtime_ns, mtime_ns))
    return path


def _vector(path: Path, features: int = 3, **kwargs: object) -> MetaVectorDataset:
    return MetaVectorDataset(
        name=path.stem,
        path=path,
        features_objects_count=features,
        processing_succeeded=True,
        **kwargs,
    )


def _scan(
    connection: sqlite3.Connection,
    tmp_path: Path,
    datasets: Iterable[tuple[MetaDataset, str]],
    formats: Iterable[str] = (SHP, GPKG),
    scope: str = "/data",
    completed: bool = True,
) -> dict[str, DatasetChange]:
    tracker = ScanTracker(connection, scope, formats, app_dir=tmp_path)
    tracker.start_scan()
    for metadataset, format_name in datasets:
        tracker.record(metadataset, format_name)
    changes = tracker.end_scan(completed=completed)
    return {change.location: change for change in changes}


def _status(changes: dict[str, DatasetChange], path: Path) -> TrackingStatus:
    return changes[MetaDataset(path=path).stable_location].status


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_first_scan_finds_new_datasets(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")

    changes = _scan(connection, tmp_path, [(_vector(shp), SHP)])

    assert _status(changes, shp) == TrackingStatus.NEW


def test_same_dataset_is_unchanged(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp), SHP)])

    changes = _scan(connection, tmp_path, [(_vector(shp), SHP)])

    assert _status(changes, shp) == TrackingStatus.UNCHANGED


def test_file_saved_again_with_same_content_is_touched(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp), SHP)])

    _write(shp, mtime_ns=2_000_000_000)
    changes = _scan(connection, tmp_path, [(_vector(shp), SHP)])

    assert _status(changes, shp) == TrackingStatus.TOUCHED


def test_content_change_is_modified(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp, features=3), SHP)])

    changes = _scan(connection, tmp_path, [(_vector(shp, features=4), SHP)])

    assert _status(changes, shp) == TrackingStatus.MODIFIED


def test_same_content_elsewhere_is_moved(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    before = _write(data / "a" / "parcels.shp")
    _scan(connection, tmp_path, [(_vector(before), SHP)])

    after = _write(data / "b" / "parcels_2024.shp")
    changes = _scan(connection, tmp_path, [(_vector(after), SHP)])

    change = changes[MetaDataset(path=after).stable_location]
    assert change.status == TrackingStatus.MOVED
    assert change.moved_from == MetaDataset(path=before).stable_location
    assert MetaDataset(path=before).stable_location not in changes


def test_missing_dataset_is_gone(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    kept = _write(data / "kept.shp")
    removed = _write(data / "removed.shp")
    _scan(connection, tmp_path, [(_vector(kept), SHP), (_vector(removed, 9), SHP)])

    changes = _scan(connection, tmp_path, [(_vector(kept), SHP)])

    assert _status(changes, removed) == TrackingStatus.GONE


def test_unchecked_format_is_not_gone(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp), SHP)], formats=(SHP, GPKG))

    changes = _scan(connection, tmp_path, [], formats=(GPKG,))

    assert changes == {}


def test_unreadable_dataset_is_an_error(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp), SHP)])

    broken = _vector(shp)
    broken.processing_succeeded = False
    broken.processing_error_type = "RuntimeError"
    changes = _scan(connection, tmp_path, [(broken, SHP)])

    assert _status(changes, shp) == TrackingStatus.ERROR


def test_canceled_scan_is_never_a_reference(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp, features=3), SHP)])
    assert _scan(connection, tmp_path, [(_vector(shp, 4), SHP)], completed=False) == {}

    changes = _scan(connection, tmp_path, [(_vector(shp, features=3), SHP)])

    assert _status(changes, shp) == TrackingStatus.UNCHANGED


def test_other_scope_is_not_a_reference(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp), SHP)], scope="/elsewhere")

    changes = _scan(connection, tmp_path, [(_vector(shp), SHP)], scope="/data")

    assert _status(changes, shp) == TrackingStatus.NEW


def test_layers_of_a_flat_database_are_tracked(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    gpkg = _write(data / "base.gpkg")

    def _database(features: int) -> MetaDatabaseFlat:
        return MetaDatabaseFlat(
            name="base",
            path=gpkg,
            processing_succeeded=True,
            layers=[
                MetaVectorDataset(name="kept", features_objects_count=1),
                MetaVectorDataset(name="edited", features_objects_count=features),
            ],
        )

    _scan(connection, tmp_path, [(_database(features=1), GPKG)])
    changes = _scan(connection, tmp_path, [(_database(features=2), GPKG)])

    database = _database(features=2)
    kept, edited = database.layers
    assert changes[database.layer_location(kept)].status == TrackingStatus.UNCHANGED
    assert changes[database.layer_location(edited)].status == TrackingStatus.MODIFIED
    assert changes[database.stable_location].status == TrackingStatus.MODIFIED


def test_database_table_is_tracked(connection: sqlite3.Connection, tmp_path: Path):
    table = MetaDatabaseTable(
        name="parcels",
        database_connection=DatabaseConnection(service_name="prod"),
        processing_succeeded=True,
    )

    changes = _scan(connection, tmp_path, [(table, "postgis")], scope="prod")

    assert changes[table.stable_location].status == TrackingStatus.NEW


def test_scan_is_traced_with_its_installation(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    _scan(connection, tmp_path, [(_vector(_write(data / "a.shp")), SHP)])

    scan = connection.execute(
        "SELECT s.status, s.ended_at, i.last_write_at FROM tracking_scan s "
        "JOIN tracking_instance i ON i.id = s.instance_id"
    ).fetchone()
    assert scan["status"] == "completed"
    assert scan["ended_at"] is not None
    assert scan["last_write_at"] is not None


def test_statuses_are_stored(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    removed = _write(data / "removed.shp")
    _scan(connection, tmp_path, [(_vector(removed), SHP)])
    _scan(connection, tmp_path, [])

    statuses = connection.execute(
        "SELECT scan_id, status FROM tracking_state ORDER BY scan_id"
    ).fetchall()
    assert [tuple(row) for row in statuses] == [(1, "new"), (2, "gone")]


def test_record_before_start_is_refused(connection: sqlite3.Connection):
    tracker = ScanTracker(connection, "/data", (SHP,))

    with pytest.raises(RuntimeError):
        tracker.record(MetaDataset(name="a"))


def test_dataset_without_location_is_not_tracked(
    connection: sqlite3.Connection, tmp_path: Path
):
    changes = _scan(connection, tmp_path, [(MetaVectorDataset(name="no_path"), SHP)])

    assert changes == {}


def test_end_before_start_is_refused(connection: sqlite3.Connection):
    tracker = ScanTracker(connection, "/data", (SHP,))

    with pytest.raises(RuntimeError):
        tracker.end_scan()


def test_other_content_is_new_not_moved(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    removed = _write(data / "removed.shp")
    _scan(connection, tmp_path, [(_vector(removed, features=3), SHP)])

    added = _write(data / "added.shp")
    changes = _scan(connection, tmp_path, [(_vector(added, features=4), SHP)])

    assert _status(changes, added) == TrackingStatus.NEW
    assert _status(changes, removed) == TrackingStatus.GONE


def test_objects_changed_under_the_same_summary_are_modified(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    """Signed objects tell a value changed that the summary doesn't show."""
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp, features_signature="before"), SHP)])

    _write(shp, mtime_ns=2_000_000_000)
    changes = _scan(
        connection, tmp_path, [(_vector(shp, features_signature="after"), SHP)]
    )

    assert _status(changes, shp) == TrackingStatus.MODIFIED


def test_objects_signed_by_one_scan_only_are_not_compared(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    """Turning the signature of the objects on doesn't make everything modified."""
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp), SHP)])

    changes = _scan(
        connection, tmp_path, [(_vector(shp, features_signature="signed"), SHP)]
    )

    assert _status(changes, shp) == TrackingStatus.UNCHANGED


def test_other_objects_elsewhere_are_new_not_moved(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    removed = _write(data / "removed.shp")
    _scan(connection, tmp_path, [(_vector(removed, features_signature="old"), SHP)])

    added = _write(data / "added.shp")
    changes = _scan(
        connection, tmp_path, [(_vector(added, features_signature="new"), SHP)]
    )

    assert _status(changes, added) == TrackingStatus.NEW
    assert _status(changes, removed) == TrackingStatus.GONE


def _change(changes: dict[str, DatasetChange], path: Path) -> DatasetChange:
    return changes[MetaDataset(path=path).stable_location]


def test_first_scan_compared_to_nothing(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")

    first = _scan(connection, tmp_path, [(_vector(shp), SHP)])
    second = _scan(connection, tmp_path, [(_vector(shp), SHP)])

    assert _change(first, shp).compared_to is None
    started_at = connection.execute(
        "SELECT started_at FROM tracking_scan ORDER BY id LIMIT 1"
    ).fetchone()[0]
    assert _change(second, shp).compared_to == started_at


def test_modified_tells_the_number_of_objects(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp, features=3), SHP)])

    change = _change(
        _scan(connection, tmp_path, [(_vector(shp, features=4), SHP)]), shp
    )

    assert change.changed == (ChangedAspect.FEATURES_COUNT,)
    assert change.features_count == (4, 3)


def test_modified_tells_the_fields(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    fields = [AttributeField(name="id", data_type="Integer")]
    _scan(connection, tmp_path, [(_vector(shp, feature_attributes=fields), SHP)])

    fields = [*fields, AttributeField(name="name", data_type="String")]
    change = _change(
        _scan(connection, tmp_path, [(_vector(shp, feature_attributes=fields), SHP)]),
        shp,
    )

    assert change.changed == (ChangedAspect.FIELDS,)
    assert change.features_count is None


def test_modified_tells_the_objects(
    connection: sqlite3.Connection, tmp_path: Path, data: Path
):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp, features_signature="before"), SHP)])

    change = _change(
        _scan(connection, tmp_path, [(_vector(shp, features_signature="after"), SHP)]),
        shp,
    )

    assert change.changed == (ChangedAspect.FEATURES,)


def test_modified_otherwise(connection: sqlite3.Connection, tmp_path: Path, data: Path):
    shp = _write(data / "a.shp")
    _scan(connection, tmp_path, [(_vector(shp, geometry_type="Point"), SHP)])

    change = _change(
        _scan(connection, tmp_path, [(_vector(shp, geometry_type="Polygon"), SHP)]),
        shp,
    )

    assert change.changed == (ChangedAspect.OTHER,)
