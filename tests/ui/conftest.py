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
import os
from pathlib import Path

# 3rd party
import pytest

# package
from dicogis.ui.qt_compat import QT_API_ENV_VAR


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
