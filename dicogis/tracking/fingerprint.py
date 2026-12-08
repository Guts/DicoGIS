#! python3  # noqa: E265

"""Storage fingerprint of a dataset: what changed on disk, without reading it.

Size and modification date of the files making the dataset: its main file (or the
files of its folder, for a FileGDB) and the files it depends on (.dbf, .prj,
world file...). Cheap to compute: no file is opened.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from collections.abc import Iterable
from hashlib import sha256
from pathlib import Path

# project
from dicogis.models.metadataset import MetaDataset


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)


# ############################################################################
# ########## Functions #############
# ##################################


def _files_of(path: Path) -> list[Path]:
    """Files making a path: itself, or those of its folder (e.g. a FileGDB).

    Args:
        path: file or folder

    Returns:
        files, the folder's ones not recursively
    """
    if path.is_dir():
        return [child for child in path.iterdir() if child.is_file()]
    return [path]


def storage_fingerprint(paths: Iterable[Path]) -> str | None:
    """Hash the name, size and modification date of files.

    Names rather than paths: the fingerprint compares two states of the same
    dataset, and a dataset moved is told by its location, not by this.

    Args:
        paths: files or folders making the dataset, in any order

    Returns:
        hexdigest, or None if no file exists
    """
    entries: list[str] = []
    for path in paths:
        try:
            for file_path in _files_of(path):
                stat = file_path.stat()
                entries.append(f"{file_path.name}|{stat.st_size}|{stat.st_mtime_ns}")
        except OSError as err:
            logger.debug(f"No storage fingerprint for {path}: {err}")

    if not entries:
        return None

    hasher = sha256(usedforsecurity=False)
    for entry in sorted(entries):
        hasher.update(f"{entry}\n".encode())
    return hasher.hexdigest()


def dataset_storage_fingerprint(metadataset: MetaDataset) -> str | None:
    """Storage fingerprint of a dataset read from files.

    Args:
        metadataset: dataset

    Returns:
        hexdigest, or None if the dataset has no path (e.g. a PostGIS table) or its
        files are gone
    """
    if not isinstance(metadataset.path, Path):
        return None
    return storage_fingerprint(
        [metadataset.path, *(metadataset.files_dependencies or ())]
    )
