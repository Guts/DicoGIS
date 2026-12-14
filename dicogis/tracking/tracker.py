#! python3  # noqa: E265

"""Tracking of the inventoried datasets from one scan to the next.

A scan records the state of each dataset read (fingerprints and signatures), then,
once completed, compares it to the previous completed scan of the same scope (folder
or PostgreSQL service) and sets the status of each dataset: new, unchanged, touched,
modified, moved, gone or in error. A canceled scan is never a reference.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

# project
from dicogis.__about__ import __version__
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDataset,
    MetaVectorDataset,
)
from dicogis.tracking.fingerprint import dataset_storage_fingerprint
from dicogis.tracking.instance import register_instance


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)


# ############################################################################
# ########## Classes ###############
# ##################################


class TrackingStatus(StrEnum):
    """Status of a dataset compared to the previous scan of the same scope."""

    NEW = "new"  # never seen in this scope
    UNCHANGED = "unchanged"  # same files on disk, same content
    TOUCHED = "touched"  # files saved again, same content
    MODIFIED = "modified"  # content changed (fields, CRS, extent, objects...)
    MOVED = "moved"  # same content, found under another location
    GONE = "gone"  # seen by the previous scan, not by this one
    ERROR = "error"  # could not be read


class ChangedAspect(StrEnum):
    """What changed in a dataset modified."""

    FIELDS = "fields"  # fields added, removed, renamed or retyped
    FEATURES_COUNT = "features_count"  # number of objects
    FEATURES = "features"  # objects, as many of them
    OTHER = "other"  # extent, coordinate reference system, geometry type, format...


@dataclass(frozen=True)
class DatasetChange:
    """Status of a dataset at the end of a scan.

    Attributes:
        location: where the dataset lives, see `MetaDataset.stable_location`
        status: compared to the previous scan
        moved_from: previous location of a dataset that moved
        changed: what changed in a dataset modified
        features_count: number of objects, at this scan and at the previous one,
            for a dataset modified
        compared_to: start of the previous scan, ISO 8601 in UTC, None for the
            first scan of its scope
    """

    location: str
    status: TrackingStatus
    moved_from: str | None = None
    changed: tuple[ChangedAspect, ...] = ()
    features_count: tuple[int | None, int | None] | None = None
    compared_to: str | None = None


class ScanTracker:
    """Record the datasets of a scan and compare them to the previous one.

    Usage: `start_scan()`, `record()` for each dataset read, then `end_scan()`.
    """

    def __init__(
        self,
        connection: sqlite3.Connection,
        scope: str,
        formats: Iterable[str],
        app_dir: Path | None = None,
    ) -> None:
        """Prepare a scan.

        Args:
            connection: connection to the tracking database, see `open_database()`
            scope: folder or PostgreSQL service inventoried
            formats: formats analyzed: a dataset is only gone if its format was
                analyzed by both scans
            app_dir: folder keeping the identifier of the installation. Defaults
                to `get_data_dir()`.
        """
        self.connection = connection
        self.scope = scope
        self.formats: frozenset[str] = frozenset(formats)
        self.app_dir = app_dir
        self.scan_id: int | None = None
        self.changes: list[DatasetChange] = []

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="seconds")

    def start_scan(self) -> int:
        """Record the start of the scan.

        Returns:
            identifier of the scan
        """
        instance_id = register_instance(self.connection, "write", self.app_dir)
        self.scan_id = self.connection.execute(
            "INSERT INTO tracking_scan "
            "(scope, formats, dicogis_version, started_at, instance_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                self.scope,
                ",".join(sorted(self.formats)),
                __version__,
                self._now(),
                instance_id,
            ),
        ).lastrowid
        self.connection.commit()
        return self.scan_id

    def record(self, metadataset: MetaDataset, format_name: str | None = None) -> None:
        """Record the state of a dataset read by the scan.

        A flat database is recorded with each of its layers, a layer by
        `MetaDatabaseFlat.layer_location()`. A dataset without location is skipped.

        Args:
            metadataset: dataset read
            format_name: format of the dataset, as named in the formats of the scan
        """
        if self.scan_id is None:
            raise RuntimeError("start_scan() must be called before record().")

        self._record_state(
            metadataset.stable_location,
            metadataset,
            format_name,
            dataset_storage_fingerprint(metadataset),
        )
        if isinstance(metadataset, MetaDatabaseFlat):
            for layer in metadataset.layers or ():
                self._record_state(
                    metadataset.layer_location(layer), layer, format_name, None
                )
        self.connection.commit()

    def _record_state(
        self,
        location: str | None,
        metadataset: MetaDataset,
        format_name: str | None,
        storage_fingerprint: str | None,
    ) -> None:
        if location is None:
            logger.debug(f"{metadataset.name} has no location: not tracked.")
            return

        self.connection.execute(
            "INSERT INTO tracking_dataset "
            "(location, uuid, dataset_type, format, first_seen_scan, last_seen_scan) "
            "VALUES (:location, :uuid, :dataset_type, :format, :scan, :scan) "
            "ON CONFLICT (location) DO UPDATE SET uuid = :uuid, "
            "dataset_type = :dataset_type, format = :format, last_seen_scan = :scan",
            {
                "location": location,
                "uuid": metadataset.uuid,
                "dataset_type": metadataset.dataset_type,
                "format": format_name,
                "scan": self.scan_id,
            },
        )
        self.connection.execute(
            "INSERT OR REPLACE INTO tracking_state "
            "(scan_id, location, storage_fingerprint, content_signature, "
            "schema_signature, features_signature, storage_size, features_count, "
            "processing_succeeded, error_type) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.scan_id,
                location,
                storage_fingerprint,
                metadataset.content_signature(),
                metadataset.schema_signature
                if isinstance(metadataset, MetaVectorDataset)
                else None,
                metadataset.features_signature
                if isinstance(metadataset, MetaVectorDataset)
                else None,
                metadataset.storage_size,
                metadataset.features_objects_count
                if isinstance(metadataset, MetaVectorDataset)
                else None,
                metadataset.processing_succeeded,
                metadataset.processing_error_type or None,
            ),
        )

    def _reference_scan(self) -> sqlite3.Row | None:
        """Previous completed scan of the same scope.

        Returns:
            the scan, or None if this is the first one
        """
        return self.connection.execute(
            "SELECT id, formats, started_at FROM tracking_scan "
            "WHERE scope = ? AND status = 'completed' AND id < ? "
            "ORDER BY id DESC LIMIT 1",
            (self.scope, self.scan_id),
        ).fetchone()

    def _states(self, scan_id: int) -> dict[str, dict]:
        """States recorded by a scan, those of datasets gone left out.

        Args:
            scan_id: identifier of the scan

        Returns:
            state of each dataset with its format, by location
        """
        return {
            row["location"]: dict(row)
            for row in self.connection.execute(
                "SELECT s.*, d.format FROM tracking_state s "
                "JOIN tracking_dataset d USING (location) "
                "WHERE s.scan_id = ? AND (s.status IS NULL OR s.status != 'gone')",
                (scan_id,),
            )
        }

    def compare(self) -> list[DatasetChange]:
        """Compare the datasets of this scan to those of the reference scan.

        Returns:
            status of each dataset, those gone included, sorted by location
        """
        current = self._states(self.scan_id)
        reference = self._reference_scan()
        previous = self._states(reference["id"]) if reference else {}
        previous_formats = (
            frozenset(reference["formats"].split(",")) if reference else frozenset()
        )
        compared_to = reference["started_at"] if reference else None

        # gone: seen by the reference scan, not by this one, while its format was
        # analyzed by both (otherwise unchecking a format would make it gone)
        gone: dict[str, dict] = {
            location: state
            for location, state in previous.items()
            if location not in current
            and (
                state["format"] in self.formats & previous_formats
                if state["format"]
                else self.formats == previous_formats
            )
        }

        changes: list[DatasetChange] = []
        for location, state in current.items():
            # None: no reader said, as for a dataset read without error
            if state["processing_succeeded"] == 0:
                change = DatasetChange(location, TrackingStatus.ERROR)
            elif location in previous:
                change = self._change(location, state, previous[location])
            elif moved_from := self._moved_from(state, gone):
                del gone[moved_from]
                change = DatasetChange(location, TrackingStatus.MOVED, moved_from)
            else:
                change = DatasetChange(location, TrackingStatus.NEW)
            changes.append(replace(change, compared_to=compared_to))

        changes.extend(
            DatasetChange(location, TrackingStatus.GONE, compared_to=compared_to)
            for location in gone
        )
        return sorted(changes, key=lambda change: change.location)

    @staticmethod
    def _same_content(state: dict, previous: dict) -> bool:
        """Tell whether two states of datasets hold the same content: same summary
        and, when both signed their objects, same objects.

        Args:
            state: state of a dataset
            previous: state of a dataset at a previous scan

        Returns:
            False if the content changed
        """
        if state["content_signature"] != previous["content_signature"]:
            return False
        # objects signed by one scan only (DICOGIS_TRACKING_HASH_FEATURES turned on
        # or off in between): nothing to compare them to
        if state["features_signature"] and previous["features_signature"]:
            return state["features_signature"] == previous["features_signature"]
        return True

    @classmethod
    def _compare(cls, state: dict, previous: dict) -> TrackingStatus:
        if not cls._same_content(state, previous):
            return TrackingStatus.MODIFIED
        if state["storage_fingerprint"] != previous["storage_fingerprint"]:
            return TrackingStatus.TOUCHED
        return TrackingStatus.UNCHANGED

    @classmethod
    def _change(cls, location: str, state: dict, previous: dict) -> DatasetChange:
        """Status of a dataset seen by both scans, with what changed if modified.

        Args:
            location: location of the dataset
            state: its state at this scan
            previous: its state at the previous scan

        Returns:
            its change
        """
        status = cls._compare(state, previous)
        if status != TrackingStatus.MODIFIED:
            return DatasetChange(location, status)
        count, previous_count = state["features_count"], previous["features_count"]
        changed = []
        if state["schema_signature"] != previous["schema_signature"]:
            changed.append(ChangedAspect.FIELDS)
        if count != previous_count:
            changed.append(ChangedAspect.FEATURES_COUNT)
        elif (
            state["features_signature"]
            and previous["features_signature"]
            and state["features_signature"] != previous["features_signature"]
        ):
            changed.append(ChangedAspect.FEATURES)
        if not changed:
            changed.append(ChangedAspect.OTHER)
        return DatasetChange(
            location,
            status,
            changed=tuple(changed),
            features_count=(count, previous_count)
            if ChangedAspect.FEATURES_COUNT in changed
            else None,
        )

    @classmethod
    def _moved_from(cls, state: dict, gone: dict[str, dict]) -> str | None:
        for location, previous in gone.items():
            if cls._same_content(state, previous):
                return location
        return None

    def end_scan(self, completed: bool = True) -> list[DatasetChange]:
        """Record the end of the scan and, if completed, the status of each dataset.

        Args:
            completed: False if the scan was canceled or failed: it is then never
                a reference, and no status is set

        Returns:
            status of each dataset, empty if the scan was not completed, also kept
            in `changes`
        """
        if self.scan_id is None:
            raise RuntimeError("start_scan() must be called before end_scan().")

        changes = self.compare() if completed else []
        self.changes = changes
        for change in changes:
            self.connection.execute(
                "INSERT INTO tracking_state (scan_id, location, status, moved_from) "
                "VALUES (:scan, :location, :status, :moved_from) "
                "ON CONFLICT (scan_id, location) DO UPDATE SET status = :status, "
                "moved_from = :moved_from",
                {
                    "scan": self.scan_id,
                    "location": change.location,
                    "status": change.status.value,
                    "moved_from": change.moved_from,
                },
            )
        self.connection.execute(
            "UPDATE tracking_scan SET status = ?, ended_at = ? WHERE id = ?",
            ("completed" if completed else "canceled", self._now(), self.scan_id),
        )
        self.connection.commit()
        return changes
