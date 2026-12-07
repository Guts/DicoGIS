#! python3  # noqa: E265

"""
Fixtures of the tests run inside a QGIS application, as the QGIS plugin hosts
DicoGIS. Not collected where QGIS isn't installed: see the "Tester inside QGIS" workflow.

Usage from the repo root folder, in a Python environment with QGIS:
    pytest tests/qgis
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# standard library
from pathlib import Path

# 3rd party
import pytest


try:
    from qgis.testing import start_app
except ImportError:
    # not collected without QGIS: the tests below need a QgsApplication
    start_app = None
    collect_ignore_glob = ["test_*.py"]

# #############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture(scope="session", autouse=True)
def qgis_application():
    """A running QgsApplication, started before any Qt application: what DicoGIS
    finds when it runs as a QGIS plugin.

    Returns:
        the QGIS application
    """
    return start_app()


@pytest.fixture(autouse=True)
def isolated_user_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Read and write an options.ini of the test, never the one of the machine.

    Returns:
        path of the options.ini used by the test
    """
    ini_path = tmp_path / "user_settings" / "options.ini"
    monkeypatch.setattr("dicogis.utils.options.DEFAULT_OPTIONS_FILEPATH", ini_path)
    return ini_path
