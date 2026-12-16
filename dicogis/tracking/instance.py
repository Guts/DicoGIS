#! python3  # noqa: E265

"""Installation of DicoGIS reading or writing the tracking database.

The database may be a file shared by several workstations
(`DICOGIS_DATABASE_PATH` on a network share): each installation is recorded with
its workstation, account and versions, and the last time it read the database or
wrote a scan in it.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import getpass
import logging
import platform
import socket
import sqlite3
import sys
from datetime import UTC, datetime
from os import getenv
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

# project
from dicogis.__about__ import __version__
from dicogis.utils.app_dir import adopt_legacy_file, get_data_dir
from dicogis.utils.qgis_runtime import qgis_application_is_running
from dicogis.utils.str2bool import str2bool


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

INSTANCE_ID_FILENAME = "instance_id"
RECORD_USER_ENV_VAR = "DICOGIS_TRACKING_RECORD_USER"
# one query per access rather than a column name formatted into the SQL
_UPDATE_ACCESS: dict[str, str] = {
    "read": "UPDATE tracking_instance SET last_read_at = ? WHERE id = ?",
    "write": "UPDATE tracking_instance SET last_write_at = ? WHERE id = ?",
}


# ############################################################################
# ########## Functions #############
# ##################################


def get_instance_id(app_dir: Path | None = None) -> str:
    """Identifier of this installation, created at first call.

    Kept in the data folder rather than derived from the workstation, so
    that a renamed workstation stays the same installation.

    Args:
        app_dir: folder keeping it. Defaults to `get_data_dir()`.

    Returns:
        UUID of the installation
    """
    if app_dir is None:
        id_file = adopt_legacy_file(get_data_dir() / INSTANCE_ID_FILENAME)
    else:
        id_file = app_dir / INSTANCE_ID_FILENAME
    try:
        return str(UUID(id_file.read_text(encoding="UTF-8").strip()))
    except (OSError, ValueError):
        instance_id = str(uuid4())
        id_file.parent.mkdir(parents=True, exist_ok=True)
        id_file.write_text(instance_id, encoding="UTF-8")
        return instance_id


def _user_name() -> str | None:
    """Account of the operating system, unless the user opted out.

    Returns:
        account name, or None if not recorded or unknown
    """
    if str2bool(getenv(RECORD_USER_ENV_VAR, "true")) is False:
        return None
    try:
        return getpass.getuser()
    except Exception as err:
        logger.debug(f"Account name unknown: {err}")
        return None


def _qgis_version() -> str | None:
    """Version of the QGIS running DicoGIS, without importing QGIS.

    Returns:
        version, or None outside QGIS
    """
    if not qgis_application_is_running():
        return None
    return sys.modules["qgis.core"].Qgis.version()


def register_instance(
    connection: sqlite3.Connection,
    access: Literal["read", "write"],
    app_dir: Path | None = None,
) -> str:
    """Record this installation and its access to the database.

    Args:
        connection: connection to the tracking database
        access: read (database consulted) or write (scan recorded)
        app_dir: folder keeping the identifier. Defaults to `get_data_dir()`.

    Returns:
        identifier of the installation
    """
    instance_id = get_instance_id(app_dir)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    connection.execute(
        "INSERT INTO tracking_instance "
        "(id, hostname, user_name, os, dicogis_version, qgis_version, first_seen_at) "
        "VALUES (:id, :hostname, :user_name, :os, :dicogis_version, :qgis_version, "
        ":now) "
        "ON CONFLICT (id) DO UPDATE SET hostname = :hostname, "
        "user_name = :user_name, os = :os, dicogis_version = :dicogis_version, "
        "qgis_version = :qgis_version",
        {
            "id": instance_id,
            "hostname": socket.gethostname(),
            "user_name": _user_name(),
            "os": platform.platform(),
            "dicogis_version": __version__,
            "qgis_version": _qgis_version(),
            "now": now,
        },
    )
    connection.execute(
        _UPDATE_ACCESS[access],
        (now, instance_id),
    )
    connection.commit()
    return instance_id
