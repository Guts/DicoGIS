#! python3  # noqa: E265

"""Per-user folders of DicoGIS: settings, data, cache and logs, following the
conventions of each operating system.

| Kind | Windows | macOS | Linux and others (XDG) |
| :--- | :------ | :---- | :--------------------- |
| config | `%APPDATA%\\DicoGIS` | `~/Library/Application Support/DicoGIS` | `$XDG_CONFIG_HOME/dicogis` |
| data | `%LOCALAPPDATA%\\DicoGIS` | `~/Library/Application Support/DicoGIS` | `$XDG_DATA_HOME/dicogis` |
| cache | `%LOCALAPPDATA%\\DicoGIS\\Cache` | `~/Library/Caches/DicoGIS` | `$XDG_CACHE_HOME/dicogis` |
| logs | `%LOCALAPPDATA%\\DicoGIS\\Logs` | `~/Library/Logs/DicoGIS` | `$XDG_STATE_HOME/dicogis/logs` |

Each one can be set by an environment variable (`DICOGIS_CONFIG_DIR`,
`DICOGIS_DATA_DIR`, `DICOGIS_CACHE_DIR`, `DICOGIS_LOG_DIR`). Data is local to the
workstation on Windows (not roaming): it holds the SQLite database and the
identifier of the installation. None of these folders is created here.
"""  # noqa: E501

# ############################################################################
# ########## Libraries #############
# ##################################

# standard lib
import logging
import shutil
import sys
from os import environ
from os.path import realpath
from pathlib import Path

# project
from dicogis.__about__ import __title__
from dicogis.utils.paths import absolute_path


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

CONFIG_DIR_ENV_VAR = "DICOGIS_CONFIG_DIR"
DATA_DIR_ENV_VAR = "DICOGIS_DATA_DIR"
CACHE_DIR_ENV_VAR = "DICOGIS_CACHE_DIR"
LOG_DIR_ENV_VAR = "DICOGIS_LOG_DIR"

# files of a SQLite database besides the main one, moved along with it
SQLITE_SIDECAR_SUFFIXES: tuple[str, ...] = ("-journal", "-wal", "-shm")


# ############################################################################
# ########## Functions #############
# ##################################


def _from_env(env_var: str) -> Path | None:
    """Folder set by an environment variable.

    Args:
        env_var: name of the environment variable

    Returns:
        absolute path, or None if the variable is unset or empty
    """
    if value := environ.get(env_var):
        return absolute_path(Path(value).expanduser())
    return None


def _xdg_base(env_var: str, default: str) -> Path:
    """Base folder of the XDG specification: a relative value is invalid, so
    ignored, as the specification says.

    Args:
        env_var: XDG variable, e.g. XDG_CONFIG_HOME
        default: path relative to the home folder used without it

    Returns:
        base folder
    """
    value = environ.get(env_var)
    if value and Path(value).is_absolute():
        return Path(value)
    return Path.home() / default


def _windows_base(env_var: str, default: str) -> Path:
    """Base folder of Windows: %APPDATA% (roaming) or %LOCALAPPDATA%.

    Args:
        env_var: APPDATA or LOCALAPPDATA
        default: path relative to the home folder used without it

    Returns:
        base folder
    """
    value = environ.get(env_var)
    return Path(value) if value else Path.home() / default


def get_config_dir() -> Path:
    """Folder of the settings (options.ini): `DICOGIS_CONFIG_DIR` or the OS one.

    Returns:
        path to the folder, which may not exist
    """
    if folder := _from_env(CONFIG_DIR_ENV_VAR):
        return folder
    if sys.platform.startswith("win"):
        return _windows_base("APPDATA", "AppData/Roaming") / __title__
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support" / __title__
    return _xdg_base("XDG_CONFIG_HOME", ".config") / __title__.lower()


def get_data_dir() -> Path:
    """Folder of the data kept between runs (database, identifier of the
    installation): `DICOGIS_DATA_DIR` or the OS one.

    Returns:
        path to the folder, which may not exist
    """
    if folder := _from_env(DATA_DIR_ENV_VAR):
        return folder
    if sys.platform.startswith("win"):
        return _windows_base("LOCALAPPDATA", "AppData/Local") / __title__
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support" / __title__
    return _xdg_base("XDG_DATA_HOME", ".local/share") / __title__.lower()


def get_cache_dir() -> Path:
    """Folder of the files that can be downloaded again: `DICOGIS_CACHE_DIR` or the
    OS one.

    Returns:
        path to the folder, which may not exist
    """
    if folder := _from_env(CACHE_DIR_ENV_VAR):
        return folder
    if sys.platform.startswith("win"):
        return _windows_base("LOCALAPPDATA", "AppData/Local") / __title__ / "Cache"
    if sys.platform == "darwin":
        return Path.home() / "Library/Caches" / __title__
    return _xdg_base("XDG_CACHE_HOME", ".cache") / __title__.lower()


def get_log_dir() -> Path:
    """Folder of the log files: `DICOGIS_LOG_DIR` or the OS one.

    Returns:
        path to the folder, which may not exist
    """
    if folder := _from_env(LOG_DIR_ENV_VAR):
        return folder
    if sys.platform.startswith("win"):
        return _windows_base("LOCALAPPDATA", "AppData/Local") / __title__ / "Logs"
    if sys.platform == "darwin":
        return Path.home() / "Library/Logs" / __title__
    return _xdg_base("XDG_STATE_HOME", ".local/state") / __title__.lower() / "logs"


def folder_to_show(folder: Path) -> Path:
    """Folder ready to be opened in the file manager of the OS.

    It's created if needed: the file manager fails on a missing folder, e.g. the
    logs one before anything was logged. Its real path is returned: the Python of
    the Microsoft Store writes to `%LOCALAPPDATA%` in a private copy of the folder
    (`%LOCALAPPDATA%\\Packages\\PythonSoftwareFoundation.Python…\\LocalCache`), that
    only `realpath()` reveals, and the Explorer, out of that redirection, wouldn't
    find it.

    Args:
        folder: folder to show

    Returns:
        real path of the folder, which exists
    """
    folder.mkdir(parents=True, exist_ok=True)
    return Path(realpath(folder))


def get_app_dir(app_name: str = __title__) -> Path:
    """Return the single per-user folder of DicoGIS up to 4.2, kept to find the
    files it holds and move them with `adopt_legacy_file()`. Don't store anything
    new there: use `get_config_dir()`, `get_data_dir()`, `get_cache_dir()` or
    `get_log_dir()`.

    Same location as `typer.get_app_dir(app_name, force_posix=True)`, used by
    earlier versions:

    - Windows: `%APPDATA%\\<app_name>`, or `~\\<app_name>` if APPDATA is unset
    - elsewhere: `~/.<app_name>`, lowercase, spaces replaced by hyphens

    Args:
        app_name: application name. Defaults to DicoGIS.

    Returns:
        path to the application folder
    """
    if sys.platform.startswith("win"):
        folder = environ.get("APPDATA")
        return Path(folder if folder is not None else Path.home(), app_name)

    return Path.home() / f".{'-'.join(app_name.split()).lower()}"


def adopt_legacy_file(path: Path, sidecar_suffixes: tuple[str, ...] = ()) -> Path:
    """Move a file of the folder of DicoGIS up to 4.2 to its new location, once.

    Nothing is done if the file already exists at its new location, or if there is
    no file of the same name in the former folder (`get_app_dir()`).

    Args:
        path: new location of the file
        sidecar_suffixes: suffixes of files moved along, e.g. the journal of a
            SQLite database (`SQLITE_SIDECAR_SUFFIXES`)

    Returns:
        path to use: the new one, or the former one if it couldn't be moved
    """
    legacy_path = get_app_dir() / path.name
    if path.exists() or not legacy_path.is_file() or legacy_path == path:
        return path

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in sidecar_suffixes:
            sidecar = legacy_path.with_name(legacy_path.name + suffix)
            if sidecar.is_file():
                shutil.move(sidecar, path.with_name(path.name + suffix))
        shutil.move(legacy_path, path)
    except OSError as err:
        logger.warning(f"{legacy_path} couldn't be moved to {path}, kept: {err}")
        return legacy_path

    logger.info(f"{legacy_path} moved to {path}")
    return path
