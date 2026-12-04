#! python3

"""
Tests for the dialogs opened from the menus: settings and about.

Usage from the repo root folder:
    pytest tests/ui/test_dialogs.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# package
from dicogis.__about__ import __version__
from dicogis.ui.dialogs.dlg_about import AboutDialog
from dicogis.ui.dialogs.dlg_settings import SettingsDialog
from dicogis.ui.qt_compat.QtWidgets import QApplication, QDialog


# #############################################################################
# ########## Tests ##################
# ##################################


def test_about_dialog_lists_the_versions(qtbot):
    dialog = AboutDialog()
    qtbot.addWidget(dialog)

    table = dialog.wdg_versions.tbw_content
    names = [table.item(row, 0).text() for row in range(table.rowCount())]
    assert names[:3] == ["DicoGIS", "GDAL", "PROJ"]
    assert table.item(0, 1).text() == __version__
    assert __version__ in dialog.lbl_app_name.text()


def test_about_dialog_copies_the_versions_for_a_bug_report(qtbot):
    dialog = AboutDialog()
    qtbot.addWidget(dialog)

    dialog.btn_copy_versions.click()

    copied = QApplication.clipboard().text()
    assert f"- DicoGIS: {__version__}" in copied
    assert "- GDAL: " in copied


def test_settings_dialog_cancel_restores_the_form(qtbot, monkeypatch):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    dialog.wdg_settings.cbx_open_output.setChecked(False)

    def _exec():
        dialog.wdg_settings.cbx_open_output.setChecked(True)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(dialog, "exec", _exec)

    assert dialog.edit() is False
    assert dialog.wdg_settings.cbx_open_output.isChecked() is False


def test_settings_dialog_holds_the_open_output_option(qtbot, monkeypatch):
    """Off by default, unlike the command line: the main window has an Open
    button."""
    monkeypatch.delenv("DICOGIS_OPEN_OUTPUT", raising=False)
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)

    assert dialog.wdg_settings.cbx_open_output.isChecked() is False
    assert dialog.wdg_settings.get_export_options()["open_output"] is False
