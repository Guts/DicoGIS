#! python3  # noqa: E265

"""Take the screenshots of the GUI used by the documentation.

Renders the main window offscreen, on the QGIS training data, and saves a PNG per
tab and per theme (light, dark) into docs/static/img/. Meant to run in the GDAL
container image, so that the paths and the user name shown are neutral: see
docs/development/documentation.md.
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

    from dicogis.ui.mw_dicogis import DicoGIS
    from dicogis.ui.qt_compat.QtGui import QPalette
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
environ.setdefault("DICOGIS_UI_LANGUAGE", "EN")  # captures in English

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


def save(window: QWidget, name: str, theme: str) -> None:
    """Grab the window and save it as PNG.

    Args:
        window: main window
        name: file name, without extension nor theme
        theme: light or dark, appended to the file name
    """
    output = OUTPUT_FOLDER / f"{name}_{theme}.png"
    window.grab().save(str(output), "PNG")
    logger.warning(f"Saved {output}")


def dark_palette() -> QPalette:
    """Dark palette of the Fusion style, the one Qt uses on a platform in dark mode.
    The offscreen platform has no color scheme (QStyleHints.setColorScheme() does
    nothing there): the palette is set on the application instead, which is what the
    icons and the red of the errors of the GUI read.

    Returns:
        dark palette
    """
    from dicogis.ui.qt_compat.QtGui import QColor, QPalette

    window_text = QColor(240, 240, 240)
    background = QColor(50, 50, 50)
    mid = background.darker(130)
    dark = background.darker(150)
    palette = QPalette(
        window_text,  # window text
        background,  # button
        background.lighter(150),  # light
        dark,
        mid,
        window_text,  # text
        QColor(255, 255, 255),  # bright text
        background.darker(140),  # base
        background,  # window
    )
    role = QPalette.ColorRole
    palette.setColor(role.Midlight, mid.lighter(110))
    palette.setColor(role.Button, background)
    palette.setColor(role.Shadow, dark.darker(135))
    palette.setColor(role.Highlight, QColor(48, 140, 198))
    palette.setColor(role.HighlightedText, window_text)
    palette.setColor(role.Link, QColor(110, 175, 230))
    placeholder = QColor(window_text)
    placeholder.setAlpha(128)
    palette.setColor(role.PlaceholderText, placeholder)
    disabled = QPalette.ColorGroup.Disabled
    for text_role in (role.Text, role.WindowText, role.ButtonText):
        palette.setColor(disabled, text_role, QColor(130, 130, 130))
    palette.setColor(disabled, role.Base, background)
    palette.setColor(disabled, role.Highlight, QColor(145, 145, 145))
    return palette


def take_screenshots(app: QApplication, window: DicoGIS, theme: str) -> None:
    """Take the screenshot of each tab and of the settings, in a theme.

    Args:
        app: Qt application, its palette already set
        window: main window, files already listed
        theme: light or dark, appended to the file names
    """
    from dicogis.ui.error_color import refresh_error_colors
    from dicogis.ui.mw_dicogis import TAB_DATABASE, TAB_FILES, TAB_PUBLISH

    refresh_error_colors(window)

    window.tab_main.setCurrentIndex(TAB_FILES)
    app.processEvents()
    save(window, "dicogis_gui_files", theme)

    window.tab_main.setCurrentIndex(TAB_DATABASE)
    app.processEvents()
    save(window, "dicogis_gui_postgis", theme)

    # File > Settings..., the appearance shown as the one of the screenshot
    combo = window.wdg_settings.cbb_ui_color_scheme
    combo.setCurrentIndex(combo.findData(theme))
    refresh_error_colors(window.dlg_settings)
    window.dlg_settings.show()
    app.processEvents()
    save(window.dlg_settings, "dicogis_gui_options", theme)
    window.dlg_settings.hide()

    window.tab_main.setCurrentIndex(TAB_PUBLISH)
    for target in ("udata", "geonetwork"):
        window.wdg_tab_publish.set_publish_target(target)
        app.processEvents()
        save(window, f"dicogis_gui_publish_{target}", theme)


def main() -> None:
    """Take the screenshots, in the light then the dark theme."""
    from dicogis.ui.mw_dicogis import TAB_FILES, DicoGIS
    from dicogis.ui.qt_compat.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setStyle(environ["DICOGIS_UI_STYLE"])
    light_palette = app.palette()
    window = DicoGIS()
    window.resize(*WINDOW_SIZE)
    window.show()

    # Files: pick the folder, wait for the end of the listing
    window.wdg_tab_files.set_target_path(DATA_FOLDER)
    window.wdg_tab_files.folder_selected.emit(DATA_FOLDER)
    wait_for(app, lambda: getattr(window, "_scan_thread", None) is None)
    window.tab_main.setCurrentIndex(TAB_FILES)
    wait_for(app, lambda: True)

    for theme, palette in (("light", light_palette), ("dark", dark_palette())):
        app.setPalette(palette)
        app.processEvents()
        take_screenshots(app, window, theme)


# ############################################################################
# #### Stand alone program ########
# #################################
if __name__ == "__main__":
    main()
