#! python3  # noqa: E265

"""
Fixtures shared by the GUI tests.

Usage from the repo root folder:
    pytest tests/ui
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# standard library
import json
import os
import sys
import types
from pathlib import Path

# 3rd party
import pytest

# package
from dicogis.ui.qt_compat import QT_API_ENV_VAR
from dicogis.ui.qt_compat.QtCore import pyqtSignal
from dicogis.ui.qt_compat.QtWidgets import QLineEdit


# #############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture(autouse=True)
def isolated_user_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run every GUI test with the default settings, whatever the machine.

    The main window loads the options.ini of the user (and saves into it when
    launching a run), and its widgets take their defaults from the DICOGIS_*
    environment variables: both made the tests depend on the machine (an
    options.ini with `output_format = json` failed the tests expecting Excel).
    Each test gets an options.ini path of its own, not created, and none of these
    variables but the one picking the Qt binding, read once at import.

    Returns:
        path of the options.ini used by the test
    """
    ini_path = tmp_path / "user_settings" / "options.ini"
    monkeypatch.setattr("dicogis.utils.options.DEFAULT_OPTIONS_FILEPATH", ini_path)
    for env_var in os.environ:
        if env_var.startswith("DICOGIS_") and env_var != QT_API_ENV_VAR:
            monkeypatch.delenv(env_var)
    return ini_path


class FakeAuthConfigSelect(QLineEdit):
    """Stand-in for QgsAuthConfigSelect, outside QGIS."""

    selectedConfigIdChanged = pyqtSignal(str)  # noqa: N815 - QGIS's name

    def setConfigId(self, config_id: str) -> None:  # noqa: N802 - QGIS's name
        """Select a configuration, as picked in the selector."""
        self.setText(config_id)
        self.selectedConfigIdChanged.emit(config_id)

    def configId(self) -> str:  # noqa: N802 - QGIS's name
        """Return the identifier of the selected configuration."""
        return self.text()


@pytest.fixture
def fake_qgis_auth_select(
    monkeypatch: pytest.MonkeyPatch,
) -> list[FakeAuthConfigSelect]:
    """Replace the module creating the selector of QGIS, which imports QGIS.

    Returns:
        the selectors created
    """
    selectors: list[FakeAuthConfigSelect] = []

    def _create(parent):
        selectors.append(FakeAuthConfigSelect(parent))
        return selectors[-1]

    fake_module = types.ModuleType("dicogis.publishing.qgis_auth_select")
    fake_module.create_auth_config_select = _create
    monkeypatch.setitem(sys.modules, "dicogis.publishing.qgis_auth_select", fake_module)
    return selectors


@pytest.fixture
def reference_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write a reference of one attribute in a folder, its cache kept in tmp_path.

    Returns:
        folder holding index.json
    """
    monkeypatch.setenv("DICOGIS_CACHE_DIR", str(tmp_path / "cache"))
    for variable in ("DICOGIS_REFERENCE_SOURCE", "DICOGIS_REFERENCE_ENABLED"):
        monkeypatch.delenv(variable, raising=False)
    root = tmp_path / "reference"
    files = {
        "index.json": {
            "name": "test-reference",
            "version": "2026.12.0",
            "format_version": "0.4.0",
            "locales": {"fr-FR": ["schemas/fr-FR/commun.json"]},
        },
        "schemas/fr-FR/commun.json": {
            "locale": "fr-FR",
            "name": "commun",
            "title": "Commun",
            "fields": [
                {
                    "id": "fr-FR/commun/code-insee",
                    "name": "CODE_INSEE",
                    "title": "Code INSEE",
                    "description": "Code officiel géographique de la commune.",
                    "type": "string",
                }
            ],
        },
    }
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    return root
