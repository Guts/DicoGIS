#! python3  # noqa: E265


"""
Guards the accessibility of the GUI that can be checked from its sources.

- every field label is the buddy of its field: screen readers name the field after
  it, and its mnemonic (&) gives the field the focus;
- no hard-coded color: it ignores the palette of the style (a dark one included,
  e.g. the night theme of QGIS) and is often the only cue of a state.

Reads the .ui and .py files as text: needs neither PyQt6 nor GDAL.

Usage from the repo root folder:
    pytest tests/test_ui_accessibility.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import sys
from pathlib import Path
from xml.etree import ElementTree

# 3rd party
import pytest


# ##############################################################################
# ########## Globals ###############
# ##################################

UI_FOLDER = Path(__file__).parent.parent / "dicogis" / "ui"

# prefixes of the widgets a label names (see test_ui_widget_naming.py): lbl_<x>
# labels the field <prefix>_<x>
FIELD_PREFIXES: tuple[str, ...] = (
    "cbb_",
    "lne_",
    "lst_",
    "qfil_",
    "qsbx_",
    "sbx_",
    "txt_",
)

# ##############################################################################
# ########## Functions #############
# ##################################


def _label_field_pairs() -> list[tuple[str, ElementTree.Element, str]]:
    """List the labels of the .ui files having a field of the same suffix.

    Returns:
        (.ui file relative path, label element, field objectName) tuples
    """
    pairs = []
    for ui_path in sorted(UI_FOLDER.rglob("*.ui")):
        # noqa S314: the parsed files are the project's own interface sources
        root = ElementTree.parse(ui_path).getroot()  # noqa: S314
        names = {widget.get("name") for widget in root.iter("widget")}
        for label in root.iter("widget"):
            if label.get("class") != "QLabel":
                continue
            suffix = label.get("name").removeprefix("lbl_")
            pairs.extend(
                (str(ui_path.relative_to(UI_FOLDER)), label, prefix + suffix)
                for prefix in FIELD_PREFIXES
                if prefix + suffix in names
            )
    return pairs


# ##############################################################################
# ########## Tests ##################
# ##################################


def test_labelled_fields_are_found() -> None:
    """Guard the guard: finding no pair would make the test below pass."""
    assert len(_label_field_pairs()) > 20


@pytest.mark.parametrize(
    ("ui_file", "label", "field_name"),
    _label_field_pairs(),
    ids=lambda value: value if isinstance(value, str) else value.get("name"),
)
def test_label_is_the_buddy_of_its_field(
    ui_file: str, label: ElementTree.Element, field_name: str
) -> None:
    buddy = label.findtext("property[@name='buddy']/cstring")

    assert buddy == field_name, (
        f"{ui_file}: '{label.get('name')}' should have '{field_name}' as buddy"
    )


@pytest.mark.parametrize(
    "source_path",
    sorted([*UI_FOLDER.rglob("*.ui"), *UI_FOLDER.rglob("*.py")]),
    ids=lambda path: str(path.relative_to(UI_FOLDER)),
)
def test_no_hard_coded_color(source_path: Path) -> None:
    source = source_path.read_text(encoding="utf-8")

    assert "setStyleSheet(" not in source, (
        f"{source_path.name}: use the palette and an icon or a text, not a style sheet"
    )
    assert '<property name="styleSheet">' not in source, (
        f"{source_path.name}: use the palette and an icon or a text, not a style sheet"
    )


# ##############################################################################
# ##### Stand alone program ########
# ##################################
if __name__ == "__main__":
    sys.exit(pytest.main([__file__]))
