#! python3  # noqa: E265

"""
Name:         error_color
Purpose:      Error messages in red, a red fitting the light or dark palette.

Qt's palette has no error role: the red is picked from the lightness of the text of
the palette, dark red on a light theme, light red on a dark one, both with a contrast
of 4.5:1 at least on the backgrounds of the window and of the tabs. It's set in the
palette of the label (no style sheet), the other colors still inherited, and comes on
top of the icon and of the "Error:" prefix: the color is never the only cue.

A child widget with a palette of its own isn't told when the palette of the
application changes: the window holding the labels calls refresh_error_colors().

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# project
from dicogis.ui.qt_compat.QtGui import QColor, QGuiApplication, QPalette
from dicogis.ui.qt_compat.QtWidgets import QLabel, QWidget


# ##############################################################################
# ############ Globals ############
# #################################

# 5.7:1 on #efefef, 5.1:1 on #4a4c50 (tab pane of Fusion in dark)
ERROR_COLOR_ON_LIGHT = "#b3261e"
ERROR_COLOR_ON_DARK = "#ffb4ab"
PROPERTY_NAME = "dicogis_error_color"

# ##############################################################################
# ########## Functions #############
# ##################################


def error_color(palette: QPalette) -> QColor:
    """Pick the red of the errors fitting a palette.

    Args:
        palette: palette of the application or of a widget

    Returns:
        dark red when the text is dark (light theme), light red otherwise
    """
    text = palette.color(QPalette.ColorRole.WindowText)
    return QColor(
        ERROR_COLOR_ON_DARK if text.lightness() > 127 else ERROR_COLOR_ON_LIGHT
    )


def _apply(label: QLabel) -> None:
    """Set the red in the palette of a label, the other colors still inherited.

    Args:
        label: label telling an error
    """
    palette = QPalette()
    palette.setColor(
        QPalette.ColorRole.WindowText, error_color(QGuiApplication.palette())
    )
    label.setPalette(palette)


def set_error_color(label: QLabel, error: bool) -> None:
    """Show the text of a label in the red of the errors, or in the color of the
    palette again.

    Args:
        label: label telling a message
        error: True for an error
    """
    label.setProperty(PROPERTY_NAME, error)
    if error:
        _apply(label)
    else:
        label.setPalette(QPalette())


def refresh_error_colors(window: QWidget) -> None:
    """Pick the red again of the labels in error of a window, after a change of the
    application palette (light / dark theme switched).

    Args:
        window: window holding labels in error
    """
    for label in window.findChildren(QLabel):
        if label.property(PROPERTY_NAME):
            _apply(label)
