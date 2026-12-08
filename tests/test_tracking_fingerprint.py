#! python3  # noqa: E265


"""
Tests for the storage fingerprint of a dataset.

Usage from the repo root folder:
    pytest tests/test_tracking_fingerprint.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import os
from pathlib import Path

# project
from dicogis.models.metadataset import MetaDatabaseTable, MetaVectorDataset
from dicogis.tracking.fingerprint import (
    dataset_storage_fingerprint,
    storage_fingerprint,
)


# ##############################################################################
# ########## Functions #############
# ##################################


def _write(path: Path, content: str = "data", mtime_ns: int = 1_000_000_000) -> Path:
    path.write_text(content)
    os.utime(path, ns=(mtime_ns, mtime_ns))
    return path


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_same_files_same_fingerprint(tmp_path: Path):
    shp = _write(tmp_path / "parcels.shp")
    dbf = _write(tmp_path / "parcels.dbf")

    assert storage_fingerprint([shp, dbf]) == storage_fingerprint([dbf, shp])


def test_modified_date_changes_fingerprint(tmp_path: Path):
    shp = _write(tmp_path / "parcels.shp")
    before = storage_fingerprint([shp])

    _write(shp, mtime_ns=2_000_000_000)

    assert storage_fingerprint([shp]) != before


def test_size_changes_fingerprint(tmp_path: Path):
    shp = _write(tmp_path / "parcels.shp")
    before = storage_fingerprint([shp])

    _write(shp, content="more data")

    assert storage_fingerprint([shp]) != before


def test_dependency_change_changes_fingerprint(tmp_path: Path):
    shp = _write(tmp_path / "parcels.shp")
    dbf = _write(tmp_path / "parcels.dbf")
    before = storage_fingerprint([shp, dbf])

    _write(dbf, mtime_ns=2_000_000_000)

    assert storage_fingerprint([shp, dbf]) != before


def test_folder_counts_by_its_files(tmp_path: Path):
    gdb = tmp_path / "base.gdb"
    gdb.mkdir()
    table = _write(gdb / "a00000001.gdbtable")
    before = storage_fingerprint([gdb])

    _write(table, mtime_ns=2_000_000_000)

    assert before is not None
    assert storage_fingerprint([gdb]) != before


def test_location_does_not_count(tmp_path: Path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()

    assert storage_fingerprint(
        [_write(tmp_path / "a" / "parcels.shp")]
    ) == storage_fingerprint([_write(tmp_path / "b" / "parcels.shp")])


def test_missing_files_give_none(tmp_path: Path):
    assert storage_fingerprint([tmp_path / "missing.shp"]) is None
    assert storage_fingerprint([]) is None


def test_dataset_with_its_dependencies(tmp_path: Path):
    shp = _write(tmp_path / "parcels.shp")
    dbf = _write(tmp_path / "parcels.dbf")
    metadataset = MetaVectorDataset(path=shp, files_dependencies=[dbf])

    assert dataset_storage_fingerprint(metadataset) == storage_fingerprint([shp, dbf])


def test_database_table_has_no_storage_fingerprint():
    assert dataset_storage_fingerprint(MetaDatabaseTable(name="parcels")) is None
