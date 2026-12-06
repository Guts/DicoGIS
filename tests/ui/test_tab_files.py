#! python3

"""
Tests for the TabFiles widget (folder/format filters tab).

Usage from the repo root folder:
    pytest tests/ui/test_tab_files.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# standard library
from unittest.mock import patch

# package
from dicogis.ui.wdg_tab_files import CHECKBOX_TO_FORMAT, RASTER_FORMATS, TabFiles


# #############################################################################
# ########## Tests ##################
# ##################################


def test_every_format_is_checked_on_first_launch(qtbot):
    """Without an options.ini to restore the filters from, every format is
    analyzed, as the CLI does by default, instead of none ("Any format
    selected" error on the very first run)."""
    with patch(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal", return_value=True
    ):
        widget = TabFiles()
    qtbot.addWidget(widget)

    assert all(widget.get_filters_state().values()), widget.get_filters_state()


def test_formats_supported_by_the_installed_gdal_stay_enabled(qtbot):
    """With every format reported as supported, no checkbox is touched."""
    with patch(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal", return_value=True
    ):
        widget = TabFiles()
    qtbot.addWidget(widget)

    for checkbox_name in (*CHECKBOX_TO_FORMAT, "cbx_rast"):
        checkbox = getattr(widget, checkbox_name)
        assert checkbox.isEnabled(), checkbox_name
        assert checkbox.toolTip() == "", checkbox_name


def test_format_unsupported_by_gdal_disables_its_checkbox(qtbot):
    """A format whose driver is missing gets its checkbox unchecked, disabled
    and given an explanatory tooltip (e.g. Geoconcept/.gxt on a GDAL build
    without the optional Geoconcept driver)."""

    def fake_is_supported(format_name, available_drivers=None):
        return format_name != "gxt"

    with patch(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal",
        side_effect=fake_is_supported,
    ):
        widget = TabFiles()
    qtbot.addWidget(widget)

    assert widget.cbx_gxt.isEnabled() is False
    assert widget.cbx_gxt.isChecked() is False
    assert widget.cbx_gxt.toolTip() != ""

    # unrelated checkboxes are left untouched
    assert widget.cbx_shp.isEnabled() is True
    assert widget.cbx_shp.toolTip() == ""


def test_raster_checkbox_disabled_when_no_raster_driver_available(qtbot):
    """cbx_rast covers every raster format at once: it is only disabled when
    none of them is supported."""
    with patch(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal", return_value=False
    ):
        widget = TabFiles()
    qtbot.addWidget(widget)

    assert widget.cbx_rast.isEnabled() is False
    assert widget.cbx_rast.isChecked() is False


def test_raster_checkbox_enabled_when_at_least_one_raster_driver_available(qtbot):
    def fake_is_supported(format_name, available_drivers=None):
        return format_name == "geotiff"

    with patch(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal",
        side_effect=fake_is_supported,
    ):
        widget = TabFiles()
    qtbot.addWidget(widget)

    assert widget.cbx_rast.isEnabled() is True


def test_checkbox_to_format_mapping_matches_raster_formats_constant():
    """Sanity check: RASTER_FORMATS lists exactly the FormatsRaster member
    names, kept separate from CHECKBOX_TO_FORMAT since cbx_rast has no
    single format of its own."""
    assert set(RASTER_FORMATS) == {"ecw", "geotiff", "jpeg", "jpeg2000"}
    assert "cbx_rast" not in CHECKBOX_TO_FORMAT


def test_typed_folder_path_is_handed_over_once(qtbot, tmp_path):
    """A folder typed or pasted is scanned like a browsed one, and leaving the
    field again without changing it doesn't start the same scan twice."""
    widget = TabFiles()
    qtbot.addWidget(widget)
    selected_folders = []
    widget.folder_selected.connect(selected_folders.append)

    widget.lne_target.setText(str(tmp_path))
    widget.lne_target.editingFinished.emit()
    widget.lne_target.editingFinished.emit()

    assert selected_folders == [str(tmp_path)]


def test_typed_path_of_a_missing_folder_is_not_handed_over(qtbot, tmp_path):
    widget = TabFiles()
    qtbot.addWidget(widget)
    selected_folders = []
    widget.folder_selected.connect(selected_folders.append)

    widget.lne_target.setText(str(tmp_path / "missing"))
    widget.lne_target.editingFinished.emit()

    assert selected_folders == []


def test_canceling_the_folder_picker_tells_nothing(qtbot, monkeypatch):
    """Canceling is a choice of the user: no message box, no scan."""
    widget = TabFiles()
    qtbot.addWidget(widget)
    monkeypatch.setattr(
        "dicogis.ui.wdg_tab_files.QFileDialog.getExistingDirectory",
        staticmethod(lambda *args, **kwargs: ""),
    )
    selected_folders = []
    widget.folder_selected.connect(selected_folders.append)

    assert widget.on_browse_get_initial_listing_folder_path() is None
    assert selected_folders == []


# #############################################################################
# ##### Main #######################
# ##################################
if __name__ == "__main__":
    import sys

    sys.exit(__import__("pytest").main([__file__]))


def test_checked_formats_for_the_summary(qtbot):
    """All the formats the installed GDAL can read checked: "all", None; else the
    labels of the checked ones."""
    with patch(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal",
        side_effect=lambda format_name, available_drivers=None: format_name != "gxt",
    ):
        widget = TabFiles()
    qtbot.addWidget(widget)
    widget.set_filters_state(dict.fromkeys(widget.get_filters_state(), True))

    # the Geoconcept checkbox, disabled, doesn't count
    assert widget.get_checked_formats() is None

    widget.cbx_shp.setChecked(False)

    formats = widget.get_checked_formats()
    assert widget.cbx_shp.text() not in formats
    assert widget.cbx_gpkg.text().replace("&", "") in formats
