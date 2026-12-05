#! python3

"""
Tests for the icons of the GUI: the names declared exist, each module applies the
icons of its .ui file, the color comes from the palette, and the icons follow the
state of the buttons. Drawing the SVG is Qt's job, not tested here.

Usage from the repo root folder:
    pytest tests/ui/test_themed_icons.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import re
import xml.etree.ElementTree as ET
from pathlib import Path

# 3rd party
import pytest

# project
from dicogis.ui.mw_dicogis import TAB_FILES, TAB_PUBLISH, DicoGIS
from dicogis.ui.qt_compat.QtGui import QColor, QIcon, QPalette
from dicogis.ui.themed_icons import (
    PROPERTY_NAME,
    ThemedSvgIconEngine,
    icon_path,
    themed_icon,
)


# #############################################################################
# ########## Globals ###############
# ##################################

UI_FOLDER = Path(__file__).parents[2] / "dicogis" / "ui"
UI_FILES = sorted(UI_FOLDER.rglob("*.ui"))


def declared_icons(ui_file: Path) -> dict[str, str]:
    """Icons declared in a .ui file: object name -> icon name."""
    icons = {}
    for element in ET.parse(ui_file).iter():  # noqa: S314 (repo files, trusted)
        if element.tag not in ("widget", "action"):
            continue
        for prop in element.findall("property"):
            if prop.get("name") == PROPERTY_NAME:
                icons[element.get("name")] = prop.findtext("string")
    return icons


# #############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def window(qtbot) -> DicoGIS:
    main_window = DicoGIS()
    qtbot.addWidget(main_window)
    return main_window


# #############################################################################
# ########## Tests #################
# ##################################


@pytest.mark.parametrize("ui_file", UI_FILES, ids=lambda path: path.name)
def test_icons_declared_in_ui_files_exist(ui_file: Path):
    for object_name, icon_name in declared_icons(ui_file).items():
        assert icon_path(icon_name).is_file(), f"{object_name}: no icon {icon_name}"


@pytest.mark.parametrize("ui_file", UI_FILES, ids=lambda path: path.name)
def test_icon_names_not_to_translate(ui_file: Path):
    """pylupdate6 extracts the strings of a .ui file, but the notr ones."""
    tree = ET.parse(ui_file)  # noqa: S314 (repo files, trusted)
    for prop in tree.iter("property"):
        if prop.get("name") == PROPERTY_NAME:
            assert prop.find("string").get("notr") == "true", prop.findtext("string")


def test_icons_named_in_python_exist():
    for module in UI_FOLDER.rglob("*.py"):
        source = module.read_text(encoding="UTF-8")
        for icon_name in re.findall(r'themed_icon\("([\w-]+)"\)', source):
            assert icon_path(icon_name).is_file(), f"{module.name}: no {icon_name}"
        for pair in re.findall(
            r'themed_icon\("([\w-]+)" if .+? else "([\w-]+)"\)', source
        ):
            for icon_name in pair:
                assert icon_path(icon_name).is_file(), f"{module.name}: {icon_name}"


@pytest.mark.parametrize(
    "ui_file",
    [path for path in UI_FILES if declared_icons(path)],
    ids=lambda path: path.name,
)
def test_module_applies_the_icons_of_its_ui_file(ui_file: Path):
    module = ui_file.with_suffix(".py")
    assert "apply_icons(self)" in module.read_text(encoding="UTF-8"), module.name


def test_svg_drawn_in_the_given_color():
    engine = ThemedSvgIconEngine(b'<svg stroke="currentColor"><path/></svg>')

    assert engine.svg_in_color(QColor("#b3261e")) == (
        b'<svg stroke="#b3261e"><path/></svg>'
    )


def test_icon_color_read_from_the_palette(qapp):
    palette = qapp.palette()
    color = ThemedSvgIconEngine.color

    assert color(QIcon.Mode.Normal) == palette.color(QPalette.ColorRole.WindowText)
    assert color(QIcon.Mode.Active) == palette.color(QPalette.ColorRole.WindowText)
    assert color(QIcon.Mode.Selected) == palette.color(
        QPalette.ColorRole.HighlightedText
    )
    assert color(QIcon.Mode.Disabled) == palette.color(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText
    )


def test_unknown_icon_is_empty(caplog):
    assert themed_icon("no-such-icon").isNull()
    assert "No icon named no-such-icon" in caplog.text


def test_icons_applied_to_the_tabs_and_actions(window):
    declared = declared_icons(UI_FOLDER / "mw_dicogis.ui")
    for index in range(window.tab_main.count()):
        page = window.tab_main.widget(index)
        if page.objectName() in declared:
            assert not window.tab_main.tabIcon(index).isNull(), page.objectName()
    for name in declared:
        if name.startswith("act_"):
            assert not getattr(window, name).icon().isNull(), name


def test_primary_button_icon_follows_what_it_does(window):
    window.tab_main.setCurrentIndex(TAB_PUBLISH)
    assert window.btn_process.icon().cacheKey() == themed_icon("send").cacheKey()

    window.tab_main.setCurrentIndex(TAB_FILES)
    assert window.btn_process.icon().cacheKey() == themed_icon("scan-search").cacheKey()

    window._enable_cancel_button(True)
    assert window.btn_process.icon().cacheKey() == themed_icon("x").cacheKey()


def test_secret_button_icon_follows_the_secret(window):
    tab = window.wdg_tab_publish
    button = tab.btn_show_udata_api_key

    button.click()
    assert button.icon().cacheKey() == themed_icon("eye-off").cacheKey()

    button.click()
    assert button.icon().cacheKey() == themed_icon("eye").cacheKey()
