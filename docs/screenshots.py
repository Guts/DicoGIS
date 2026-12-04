#! python3  # noqa: E265

"""Take the screenshots of the GUI used by the documentation.

Renders the main window offscreen, on the QGIS training data, and saves a PNG per
tab into docs/static/img/. Meant to run in the GDAL container image, so that the
paths and the user name shown are neutral: see docs/development/documentation.md.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# standard
from __future__ import annotations

import logging
import sys
import tempfile
import time
from os import environ
from pathlib import Path
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from collections.abc import Callable

    from dicogis.ui.qt_compat.QtWidgets import QApplication, QWidget


# ############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

OUTPUT_FOLDER = Path(
    environ.get("DICOGIS_SCREENSHOTS_OUTPUT", Path(__file__).parent / "static/img")
)
DATA_FOLDER = environ.get("DICOGIS_SCREENSHOTS_DATA", "/data/qgis_training_data")
WINDOW_SIZE = (1100, 680)

# before any Qt or DicoGIS import: no display, fresh settings, neutral user
environ.setdefault("QT_QPA_PLATFORM", "offscreen")
environ["HOME"] = tempfile.mkdtemp()
environ["USER"] = environ["LOGNAME"] = "dicogis"
environ.setdefault("DICOGIS_UI_STYLE", "Fusion")

# ############################################################################
# ########## Functions #############
# ##################################


def wait_for(
    app: QApplication, condition: Callable[[], bool], timeout: float = 120
) -> None:
    """Process the Qt events until a condition is met.

    Args:
        app: Qt application
        condition: callable returning True when done
        timeout: seconds before giving up

    Raises:
        TimeoutError: if the condition isn't met in time
    """
    start = time.monotonic()
    while not condition():
        app.processEvents()
        if time.monotonic() - start > timeout:
            raise TimeoutError("The GUI didn't get ready in time.")
        time.sleep(0.05)


def save(window: QWidget, name: str) -> None:
    """Grab the window and save it as PNG.

    Args:
        window: main window
        name: file name, without extension
    """
    output = OUTPUT_FOLDER / f"{name}.png"
    window.grab().save(str(output), "PNG")
    logger.warning(f"Saved {output}")


def main() -> None:
    """Take the screenshots."""
    from dicogis.ui.mw_dicogis import TAB_DATABASE, TAB_FILES, TAB_PUBLISH, DicoGIS
    from dicogis.ui.qt_compat.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setStyle(environ["DICOGIS_UI_STYLE"])
    window = DicoGIS()
    window.resize(*WINDOW_SIZE)
    window.show()

    # Files: pick the folder, wait for the end of the listing
    window.wdg_tab_files.set_target_path(DATA_FOLDER)
    window.wdg_tab_files.folder_selected.emit(DATA_FOLDER)
    wait_for(app, lambda: getattr(window, "_scan_thread", None) is None)
    window.tab_main.setCurrentIndex(TAB_FILES)
    wait_for(app, lambda: True)
    save(window, "dicogis_gui_files")

    window.tab_main.setCurrentIndex(TAB_DATABASE)
    app.processEvents()
    save(window, "dicogis_gui_postgis")

    # File > Settings...
    window.dlg_settings.show()
    app.processEvents()
    save(window.dlg_settings, "dicogis_gui_options")
    window.dlg_settings.hide()

    window.tab_main.setCurrentIndex(TAB_PUBLISH)
    for target in ("udata", "geonetwork"):
        window.wdg_tab_publish.set_publish_target(target)
        app.processEvents()
        save(window, f"dicogis_gui_publish_{target}")


# ############################################################################
# #### Stand alone program ########
# #################################
if __name__ == "__main__":
    main()
