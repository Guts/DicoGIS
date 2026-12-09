#! python3  # noqa: E265


"""
Tests for the per-user folders of DicoGIS.

Usage from the repo root folder:
    pytest tests/test_utils_app_dir.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import os
import sys
from collections.abc import Callable
from pathlib import Path

# 3rd party
import pytest
import typer

# project
from dicogis.utils import app_dir
from dicogis.utils.app_dir import (
    SQLITE_SIDECAR_SUFFIXES,
    adopt_legacy_file,
    folder_to_show,
    get_app_dir,
    get_cache_dir,
    get_config_dir,
    get_data_dir,
    get_log_dir,
)


# ##############################################################################
# ########## Globals ###############
# ##################################

ENV_VARS = (
    "APPDATA",
    "LOCALAPPDATA",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "XDG_STATE_HOME",
    "DICOGIS_CONFIG_DIR",
    "DICOGIS_DATA_DIR",
    "DICOGIS_CACHE_DIR",
    "DICOGIS_LOG_DIR",
)


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """No variable of this module set, whatever the environment of the tests."""
    for env_var in ENV_VARS:
        monkeypatch.delenv(env_var, raising=False)
    return monkeypatch


def _set_home(monkeypatch: pytest.MonkeyPatch, home: str) -> None:
    """Fix the home folder whatever the OS: on Windows, Path.home() reads
    USERPROFILE and ignores HOME, so setting HOME alone isn't enough."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: cls(home)))


# ##############################################################################
# ########## Tests ##################
# ##################################


# -- Former folder --


@pytest.mark.parametrize("app_name", ["DicoGIS", "Foo Bar"])
def test_same_folder_as_typer_on_this_platform(app_name: str) -> None:
    """Earlier versions used typer.get_app_dir(force_posix=True): existing
    settings and logs must be found at the same place."""
    assert get_app_dir(app_name) == Path(
        typer.get_app_dir(app_name=app_name, force_posix=True)
    )


def test_default_app_name_is_dicogis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    _set_home(monkeypatch, "/home/someone")

    assert get_app_dir() == Path("/home/someone/.dicogis")


def test_posix_name_is_lowercase_and_hyphenated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    _set_home(monkeypatch, "/Users/someone")

    assert get_app_dir("Foo  Bar") == Path("/Users/someone/.foo-bar")


def test_windows_uses_appdata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", "/roaming")

    assert get_app_dir("DicoGIS") == Path("/roaming", "DicoGIS")


def test_windows_falls_back_to_home_without_appdata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("APPDATA", raising=False)
    _set_home(monkeypatch, "/home/someone")

    assert get_app_dir("DicoGIS") == Path("/home/someone", "DicoGIS")


# -- Folders of the OS --


@pytest.mark.parametrize(
    ("getter", "expected"),
    [
        (get_config_dir, "/home/someone/.config/dicogis"),
        (get_data_dir, "/home/someone/.local/share/dicogis"),
        (get_cache_dir, "/home/someone/.cache/dicogis"),
        (get_log_dir, "/home/someone/.local/state/dicogis/logs"),
    ],
)
def test_linux_xdg_defaults(
    clean_env: pytest.MonkeyPatch, getter: Callable[[], Path], expected: str
) -> None:
    clean_env.setattr(sys, "platform", "linux")
    _set_home(clean_env, "/home/someone")

    assert getter() == Path(expected)


@pytest.mark.parametrize(
    ("getter", "env_var", "expected"),
    [
        (get_config_dir, "XDG_CONFIG_HOME", "dicogis"),
        (get_data_dir, "XDG_DATA_HOME", "dicogis"),
        (get_cache_dir, "XDG_CACHE_HOME", "dicogis"),
        (get_log_dir, "XDG_STATE_HOME", "dicogis/logs"),
    ],
)
def test_linux_xdg_variables(
    clean_env: pytest.MonkeyPatch,
    tmp_path: Path,
    getter: Callable[[], Path],
    env_var: str,
    expected: str,
) -> None:
    """tmp_path rather than /xdg, which isn't absolute on Windows (no drive)."""
    clean_env.setattr(sys, "platform", "linux")
    _set_home(clean_env, "/home/someone")
    clean_env.setenv(env_var, str(tmp_path))

    assert getter() == tmp_path / expected


def test_linux_relative_xdg_variable_is_ignored(
    clean_env: pytest.MonkeyPatch,
) -> None:
    """The XDG specification says a relative path is invalid."""
    clean_env.setattr(sys, "platform", "linux")
    _set_home(clean_env, "/home/someone")
    clean_env.setenv("XDG_CONFIG_HOME", "relative/config")

    assert get_config_dir() == Path("/home/someone/.config/dicogis")


@pytest.mark.parametrize(
    ("getter", "expected"),
    [
        (get_config_dir, "/Users/someone/Library/Application Support/DicoGIS"),
        (get_data_dir, "/Users/someone/Library/Application Support/DicoGIS"),
        (get_cache_dir, "/Users/someone/Library/Caches/DicoGIS"),
        (get_log_dir, "/Users/someone/Library/Logs/DicoGIS"),
    ],
)
def test_macos(
    clean_env: pytest.MonkeyPatch, getter: Callable[[], Path], expected: str
) -> None:
    clean_env.setattr(sys, "platform", "darwin")
    _set_home(clean_env, "/Users/someone")

    assert getter() == Path(expected)


@pytest.mark.parametrize(
    ("getter", "expected"),
    [
        (get_config_dir, "/roaming/DicoGIS"),
        (get_data_dir, "/local/DicoGIS"),
        (get_cache_dir, "/local/DicoGIS/Cache"),
        (get_log_dir, "/local/DicoGIS/Logs"),
    ],
)
def test_windows(
    clean_env: pytest.MonkeyPatch, getter: Callable[[], Path], expected: str
) -> None:
    clean_env.setattr(sys, "platform", "win32")
    clean_env.setenv("APPDATA", "/roaming")
    clean_env.setenv("LOCALAPPDATA", "/local")

    assert getter() == Path(expected)


def test_windows_config_stays_in_the_former_folder(
    clean_env: pytest.MonkeyPatch,
) -> None:
    """options.ini doesn't move on Windows: it was already in %APPDATA%."""
    clean_env.setattr(sys, "platform", "win32")
    clean_env.setenv("APPDATA", "/roaming")

    assert get_config_dir() == get_app_dir()


def test_windows_without_variables(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setattr(sys, "platform", "win32")
    _set_home(clean_env, "/home/someone")

    assert get_config_dir() == Path("/home/someone/AppData/Roaming/DicoGIS")
    assert get_data_dir() == Path("/home/someone/AppData/Local/DicoGIS")


@pytest.mark.parametrize(
    ("getter", "env_var"),
    [
        (get_config_dir, "DICOGIS_CONFIG_DIR"),
        (get_data_dir, "DICOGIS_DATA_DIR"),
        (get_cache_dir, "DICOGIS_CACHE_DIR"),
        (get_log_dir, "DICOGIS_LOG_DIR"),
    ],
)
@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
def test_environment_variable_wins(
    clean_env: pytest.MonkeyPatch,
    tmp_path: Path,
    getter: Callable[[], Path],
    env_var: str,
    platform: str,
) -> None:
    clean_env.setattr(sys, "platform", platform)
    clean_env.setenv(env_var, str(tmp_path / "sub" / ".." / "custom"))

    assert getter() == tmp_path / "custom"


# -- Folder shown in the file manager --


def test_folder_to_show_is_created(tmp_path: Path) -> None:
    folder = tmp_path / "DicoGIS" / "Logs"

    assert folder_to_show(folder) == Path(os.path.realpath(folder))
    assert folder.is_dir()


def test_folder_to_show_is_the_real_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Python of the Microsoft Store: realpath() gives the redirected folder."""
    redirected = tmp_path / "Packages" / "LocalCache" / "DicoGIS"
    monkeypatch.setattr(app_dir, "realpath", lambda _path: str(redirected))

    assert folder_to_show(tmp_path / "DicoGIS") == redirected


# -- Files of the former folder --


@pytest.fixture
def legacy_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Former folder of DicoGIS, in a temporary folder."""
    folder = tmp_path / "legacy"
    folder.mkdir()
    monkeypatch.setattr(app_dir, "get_app_dir", lambda: folder)
    return folder


def test_adopt_moves_the_file(legacy_folder: Path, tmp_path: Path) -> None:
    (legacy_folder / "options.ini").write_text("[basics]", encoding="UTF-8")
    new_path = tmp_path / "config" / "options.ini"

    assert adopt_legacy_file(new_path) == new_path
    assert new_path.read_text(encoding="UTF-8") == "[basics]"
    assert not (legacy_folder / "options.ini").exists()


def test_adopt_moves_the_sidecar_files(legacy_folder: Path, tmp_path: Path) -> None:
    (legacy_folder / "dicogis.sqlite").write_bytes(b"db")
    (legacy_folder / "dicogis.sqlite-journal").write_bytes(b"journal")
    new_path = tmp_path / "data" / "dicogis.sqlite"

    adopt_legacy_file(new_path, sidecar_suffixes=SQLITE_SIDECAR_SUFFIXES)

    assert new_path.read_bytes() == b"db"
    assert (tmp_path / "data" / "dicogis.sqlite-journal").read_bytes() == b"journal"
    assert list(legacy_folder.iterdir()) == []


def test_adopt_keeps_an_existing_new_file(legacy_folder: Path, tmp_path: Path) -> None:
    (legacy_folder / "options.ini").write_text("old", encoding="UTF-8")
    new_path = tmp_path / "options.ini"
    new_path.write_text("new", encoding="UTF-8")

    assert adopt_legacy_file(new_path) == new_path
    assert new_path.read_text(encoding="UTF-8") == "new"
    assert (legacy_folder / "options.ini").is_file()


def test_adopt_without_former_file(legacy_folder: Path, tmp_path: Path) -> None:
    new_path = tmp_path / "config" / "options.ini"

    assert adopt_legacy_file(new_path) == new_path
    assert not new_path.parent.exists()


def test_adopt_same_location_does_nothing(legacy_folder: Path) -> None:
    (legacy_folder / "options.ini").write_text("[basics]", encoding="UTF-8")

    assert adopt_legacy_file(legacy_folder / "options.ini") == (
        legacy_folder / "options.ini"
    )


def test_adopt_falls_back_to_the_former_file(
    legacy_folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (legacy_folder / "options.ini").write_text("[basics]", encoding="UTF-8")

    def _fail(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(app_dir.shutil, "move", _fail)

    assert adopt_legacy_file(tmp_path / "config" / "options.ini") == (
        legacy_folder / "options.ini"
    )


# ##############################################################################
# ##### Stand alone program ########
# ##################################
if __name__ == "__main__":
    sys.exit(pytest.main([__file__]))
