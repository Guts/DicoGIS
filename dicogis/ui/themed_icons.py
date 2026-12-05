#! python3  # noqa: E265

"""
Name:         themed_icons
Purpose:      Icons of the GUI, Lucide SVG drawn in the color of the palette.

The icons (dicogis/ui/icons/, Lucide, ISC license) are monochrome, drawn in
`currentColor`: an engine draws them in the color of the text of the application
palette, read when painting, so they stay readable in a light or dark theme and
follow a change of theme. A widget, a tab page or an action gets its icon from the
dynamic property `dicogis_icon` of its .ui file (name of the SVG, without extension),
applied by apply_icons() after loadUi(). The icon always comes with a text.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from functools import cache
from pathlib import Path

# project
from dicogis.ui.qt_compat.QtCore import QByteArray, QObject, QRect, QRectF, QSize, Qt
from dicogis.ui.qt_compat.QtGui import (
    QAction,
    QColor,
    QGuiApplication,
    QIcon,
    QIconEngine,
    QPainter,
    QPalette,
    QPixmap,
)
from dicogis.ui.qt_compat.QtSvg import QSvgRenderer
from dicogis.ui.qt_compat.QtWidgets import QTabWidget, QWidget
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

ICONS_FOLDER = Path("ui/icons")
PROPERTY_NAME = "dicogis_icon"

# ##############################################################################
# ########## Classes ###############
# ##################################


class ThemedSvgIconEngine(QIconEngine):
    """Draw a monochrome SVG in the color of the text of the application palette."""

    def __init__(self, svg: bytes) -> None:
        """Keep the SVG to draw.

        Args:
            svg: content of the SVG, drawn in currentColor
        """
        super().__init__()
        self._svg = svg
        self._pixmaps: dict[tuple, QPixmap] = {}

    @staticmethod
    def color(mode: QIcon.Mode) -> QColor:
        """Pick the color of the icon from the application palette, read now: a
        change of theme changes it.

        Args:
            mode: mode of the icon

        Returns:
            disabled text when disabled, highlighted text when selected, text
            otherwise (a focused button or a highlighted menu item included)
        """
        palette = QGuiApplication.palette()
        if mode == QIcon.Mode.Disabled:
            return palette.color(
                QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText
            )
        if mode == QIcon.Mode.Selected:
            return palette.color(QPalette.ColorRole.HighlightedText)
        return palette.color(QPalette.ColorRole.WindowText)

    def svg_in_color(self, color: QColor) -> bytes:
        """Give the SVG drawn in a color.

        Args:
            color: color of the strokes

        Returns:
            content of the SVG
        """
        return self._svg.replace(b"currentColor", color.name().encode("ascii"))

    def scaledPixmap(  # noqa: N802 - Qt override
        self, size: QSize, mode: QIcon.Mode, state: QIcon.State, scale: float
    ) -> QPixmap:
        """Draw the icon at a size, for a screen scale.

        Args:
            size: size in device-independent pixels
            mode: mode of the icon
            state: state of the icon
            scale: device pixel ratio of the screen

        Returns:
            the icon drawn
        """
        color = self.color(mode)
        key = (size.width(), size.height(), scale, color.rgba())
        if key not in self._pixmaps:
            pixmap = QPixmap(size * scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            QSvgRenderer(QByteArray(self.svg_in_color(color))).render(
                painter, QRectF(pixmap.rect())
            )
            painter.end()
            pixmap.setDevicePixelRatio(scale)
            self._pixmaps[key] = pixmap
        return self._pixmaps[key]

    def pixmap(  # noqa: D102 - Qt override
        self, size: QSize, mode: QIcon.Mode, state: QIcon.State
    ) -> QPixmap:
        return self.scaledPixmap(size, mode, state, 1.0)

    def paint(  # noqa: D102 - Qt override
        self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State
    ) -> None:
        scale = painter.device().devicePixelRatioF() if painter.device() else 1.0
        painter.drawPixmap(rect, self.scaledPixmap(rect.size(), mode, state, scale))

    def clone(self) -> "ThemedSvgIconEngine":  # noqa: D102 - Qt override
        return ThemedSvgIconEngine(self._svg)


# ##############################################################################
# ########## Functions #############
# ##################################


def icon_path(name: str) -> Path:
    """Path of the SVG of an icon.

    Args:
        name: name of the icon, as in dicogis/ui/icons/, without extension

    Returns:
        path of the SVG, from the source or the frozen executable
    """
    return Utilities().resolve_internal_path(ICONS_FOLDER / f"{name}.svg")


@cache
def themed_icon(name: str) -> QIcon:
    """Icon drawn in the color of the palette.

    Args:
        name: name of the icon, as in dicogis/ui/icons/, without extension

    Returns:
        the icon, empty if there's no such SVG
    """
    path = icon_path(name)
    if not path.is_file():
        logger.warning(f"No icon named {name}: {path} is missing.")
        return QIcon()
    return QIcon(ThemedSvgIconEngine(path.read_bytes()))


def apply_icons(root: QWidget) -> None:
    """Give their icon to the widgets, tab pages and actions of a widget loaded
    from a .ui file, named by their dynamic property dicogis_icon.

    Args:
        root: widget whose .ui file is loaded
    """
    objects: list[QObject] = [
        root,
        *root.findChildren(QWidget),
        *root.findChildren(QAction),
    ]
    for item in objects:
        name = item.property(PROPERTY_NAME)
        if not name:
            continue
        icon = themed_icon(name)
        tab_widget = _tab_widget_of(item)
        if tab_widget is not None:
            tab_widget.setTabIcon(tab_widget.indexOf(item), icon)
        else:
            item.setIcon(icon)


def _tab_widget_of(item: QObject) -> QTabWidget | None:
    """Give the tab widget a page belongs to.

    Args:
        item: widget or action

    Returns:
        the tab widget if the item is one of its pages, None otherwise
    """
    if not isinstance(item, QWidget) or item.parentWidget() is None:
        return None
    tab_widget = item.parentWidget().parentWidget()  # pages are in a stack
    if isinstance(tab_widget, QTabWidget) and tab_widget.indexOf(item) >= 0:
        return tab_widget
    return None
