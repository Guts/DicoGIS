#! python3  # noqa: E265

"""
Name:         color_scheme
Purpose:      Light or dark appearance of the GUI, outside QGIS.

The setting (system, light or dark) is asked to Qt (QStyleHints.setColorScheme(),
Qt 6.8), at startup and as soon as it's picked; a platform not supporting it
(offscreen, some Linux desktops) ignores it. Inside QGIS, the theme is QGIS's: the
setting is hidden and never applied.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# project
from dicogis.ui.qt_compat import QT_API
from dicogis.ui.qt_compat.QtCore import Qt
from dicogis.ui.qt_compat.QtGui import QGuiApplication


# ##############################################################################
# ############ Globals ############
# #################################

# environment variable imposing the appearance, saved in the [ui] section
UI_COLOR_SCHEME_ENV_VAR = "DICOGIS_UI_COLOR_SCHEME"
COLOR_SCHEMES: dict[str, Qt.ColorScheme] = {
    "system": Qt.ColorScheme.Unknown,
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}

# ##############################################################################
# ########## Functions #############
# ##################################


def apply_color_scheme(scheme: str | None) -> None:
    """Show the application light, dark, or as the system does. Never inside QGIS,
    which sets the theme of the application. A platform not supporting it (offscreen,
    some Linux desktops) ignores it.

    Args:
        scheme: system, light or dark; anything else falls back to the system
    """
    if QT_API == "qgis":
        return
    color_scheme = COLOR_SCHEMES.get(
        str(scheme).strip().lower(), Qt.ColorScheme.Unknown
    )
    if color_scheme == Qt.ColorScheme.Unknown:
        QGuiApplication.styleHints().unsetColorScheme()
    else:
        QGuiApplication.styleHints().setColorScheme(color_scheme)
