#! python3

"""
Tests for the fields (secrets shown on demand, output picked), the window kept from a
run to the next and the numbers written in the language of the GUI.

Usage from the repo root folder:
    pytest tests/ui/test_fields_window_numbers.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# 3rd party
import pytest

# package
from dicogis.publishing.report import PublishReport
from dicogis.ui.locale_format import format_number
from dicogis.ui.mw_dicogis import DicoGIS
from dicogis.ui.qt_compat.QtCore import QLocale
from dicogis.ui.qt_compat.QtWidgets import QLineEdit
from dicogis.ui.wdg_tab_publish import TabPublish
from dicogis.utils.options import OptionsManager


# #############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def window(qtbot) -> DicoGIS:
    main_window = DicoGIS()
    qtbot.addWidget(main_window)
    return main_window


@pytest.fixture
def english_numbers(window):
    """The locale and the translators are the application's, shared by the tests:
    put English back after the test."""
    yield
    window.set_selected_language("EN")
    window.retranslate_ui()
    QLocale.setDefault(QLocale("en_GB"))


# #############################################################################
# ########## Tests ##################
# ##################################


def test_secret_shown_on_demand(qtbot):
    tab = TabPublish()
    qtbot.addWidget(tab)
    assert tab.lne_udata_api_key.echoMode() == QLineEdit.EchoMode.Password
    assert "API key" in tab.btn_show_udata_api_key.accessibleName()

    tab.btn_show_udata_api_key.click()
    assert tab.lne_udata_api_key.echoMode() == QLineEdit.EchoMode.Normal
    assert tab.btn_show_udata_api_key.text() == "Hide"

    tab.btn_show_udata_api_key.click()
    assert tab.lne_udata_api_key.echoMode() == QLineEdit.EchoMode.Password


def test_imposed_secret_never_shown(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_GEONETWORK_PASSWORD", "s3cret")
    tab = TabPublish()
    qtbot.addWidget(tab)

    assert tab.btn_show_geonetwork_password.isEnabled() is False
    assert tab.btn_show_udata_api_key.isEnabled() is True


def test_output_workbook_picked(window, monkeypatch, tmp_path):
    """The workbook gets its .xlsx extension, a folder is picked for the files."""
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QFileDialog.getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(tmp_path / "inventory"), "")),
    )
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QFileDialog.getExistingDirectory",
        staticmethod(lambda *args, **kwargs: str(tmp_path / "records")),
    )

    window.set_selected_output_format("excel")
    window.btn_browse_output.click()
    assert window.lne_outxl_filename.text() == str(tmp_path / "inventory.xlsx")

    window.set_selected_output_format("iso19139")
    window.btn_browse_output.click()
    assert window.lne_outxl_filename.text() == str(tmp_path / "records")


def test_output_picker_canceled_changes_nothing(window, monkeypatch):
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QFileDialog.getSaveFileName",
        staticmethod(lambda *args, **kwargs: ("", "")),
    )
    window.set_selected_output_format("excel")
    window.lne_outxl_filename.setText("kept.xlsx")

    window.btn_browse_output.click()

    assert window.lne_outxl_filename.text() == "kept.xlsx"


def test_window_geometry_kept_from_a_run_to_the_next(qtbot, tmp_path, monkeypatch):
    """The geometry goes through options.ini; saving and restoring it is Qt's job."""
    ini_path = tmp_path / "options.ini"
    window = DicoGIS()
    qtbot.addWidget(window)
    window.settings = OptionsManager(str(ini_path))
    saved_geometry = window.get_window_geometry()

    window.close()

    restored = []
    other_window = DicoGIS()
    qtbot.addWidget(other_window)
    monkeypatch.setattr(other_window, "set_window_geometry", restored.append)
    other_window.settings = OptionsManager(str(ini_path))
    other_window.settings.load_settings(other_window)
    assert restored == [saved_geometry]


def test_invalid_window_geometry_ignored(window, caplog):
    window.set_window_geometry("not base64 of a geometry")

    assert "Invalid window geometry" in caplog.text


@pytest.mark.usefixtures("english_numbers")
def test_numbers_written_in_the_language_of_the_gui(window, qtbot):
    window.set_selected_language("EN")
    window.retranslate_ui()
    assert format_number(12345) == "12,345"

    window.set_selected_language("FR")
    window.retranslate_ui()
    assert format_number(12345) not in ("12345", "12,345")
    assert format_number(12345).replace(" ", " ").replace("\xa0", " ") == "12 345"

    window.wdg_tab_publish.show_report(PublishReport(published=12345))
    assert format_number(12345) in window.wdg_tab_publish.lbl_publish_summary.text()


@pytest.mark.usefixtures("english_numbers")
def test_numbers_inside_qgis_follow_qgis(window, monkeypatch):
    """Inside QGIS, the locale of the application is the one of QGIS."""
    QLocale.setDefault(QLocale("en_GB"))
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.qgis_application_is_running", lambda: True
    )

    window.set_selected_language("FR")
    window.retranslate_ui()

    assert format_number(12345) == "12,345"


def test_process_locale_inside_qgis_is_kept(window, monkeypatch):
    """Inside QGIS, the locale of the process is QGIS's too: the window leaves it."""
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.qgis_application_is_running", lambda: True
    )
    calls = []
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.locale.setlocale", lambda *args: calls.append(args)
    )

    window.set_selected_language("FR")
    window.retranslate_ui()

    assert calls == []
