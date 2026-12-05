#! python3

"""
Tests for the red of the error messages: picked from the palette, set and removed
with the error, picked again by the main window when the palette of the application
changes.

Usage from the repo root folder:
    pytest tests/ui/test_error_color.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# 3rd party
import pytest

# project
from dicogis.ui.error_color import (
    ERROR_COLOR_ON_DARK,
    ERROR_COLOR_ON_LIGHT,
    error_color,
    set_error_color,
)
from dicogis.ui.mw_dicogis import TAB_FILES, DicoGIS, StatusLevel
from dicogis.ui.qt_compat.QtGui import QColor, QPalette
from dicogis.ui.qt_compat.QtWidgets import QApplication, QLabel


# #############################################################################
# ########## Fixtures ##############
# ##################################


def palette_with_text(color: str) -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.WindowText, QColor(color))
    return palette


@pytest.fixture
def app_palette(qapp):
    """Give back the palette of the application, global, after the test."""
    palette = QApplication.palette()
    yield
    QApplication.setPalette(palette)


@pytest.fixture
def window(qtbot) -> DicoGIS:
    main_window = DicoGIS()
    qtbot.addWidget(main_window)
    return main_window


def text_color(label: QLabel) -> str:
    return label.palette().color(QPalette.ColorRole.WindowText).name()


# #############################################################################
# ########## Tests #################
# ##################################


def test_error_color_follows_the_text_of_the_palette():
    assert error_color(palette_with_text("#000000")).name() == ERROR_COLOR_ON_LIGHT
    assert error_color(palette_with_text("#e6e6e6")).name() == ERROR_COLOR_ON_DARK


def test_error_color_set_then_removed(qtbot):
    label = QLabel()
    qtbot.addWidget(label)
    inherited = text_color(label)

    set_error_color(label, True)
    assert text_color(label) == error_color(label.palette()).name()

    set_error_color(label, False)
    assert text_color(label) == inherited


@pytest.mark.usefixtures("app_palette")
def test_errors_of_the_window_picked_again_when_the_theme_changes(window):
    QApplication.setPalette(palette_with_text("#000000"))
    window.wdg_tab_files.lne_target.clear()
    window.check_fields(TAB_FILES)
    assert text_color(window.wdg_tab_files.lbl_form_error) == ERROR_COLOR_ON_LIGHT

    QApplication.setPalette(palette_with_text("#e6e6e6"))
    QApplication.processEvents()  # the window is told through the event queue

    assert text_color(window.wdg_tab_files.lbl_form_error) == ERROR_COLOR_ON_DARK
    assert text_color(window.lbl_status) == ERROR_COLOR_ON_DARK


def test_form_error_and_status_in_red_until_cleared(window):
    tab = window.wdg_tab_files
    tab.lne_target.clear()

    window.check_fields(TAB_FILES)

    assert text_color(tab.lbl_form_error) == error_color(tab.palette()).name()
    assert text_color(window.lbl_status) == error_color(window.palette()).name()

    tab.clear_form_error()
    window.set_status_message("done", StatusLevel.INFO)

    assert text_color(tab.lbl_form_error) == text_color(tab)
    assert text_color(window.lbl_status) == text_color(window)
