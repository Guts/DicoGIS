#! python3

"""
Smoke tests for the PyQt6 main window.

Usage from the repo root folder:
    pytest tests/ui/test_main_window_smoke.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# standard library
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

# 3rd party
import pytest

# package
from dicogis.constants import OutputFormats
from dicogis.export.to_json import MetadatasetSerializerJson
from dicogis.export.to_xlsx import MetadatasetSerializerXlsx
from dicogis.tracking.tracker import DatasetChange, TrackingStatus
from dicogis.ui.mw_dicogis import (
    TAB_DATABASE,
    TAB_FILES,
    TAB_PUBLISH,
    DicoGIS,
    StatusLevel,
)
from dicogis.ui.qt_compat.QtCore import QCoreApplication
from dicogis.ui.qt_compat.QtWidgets import QApplication, QDialog
from dicogis.ui.workers import QtProgressReporter


# #############################################################################
# ########## Tests ##################
# ##################################


def test_main_window_constructs(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)

    # one tab per task: the settings and the credits moved to dialogs
    assert window.tab_main.count() == 3
    assert window.tab_main.widget(TAB_FILES) is window.wdg_tab_files
    assert window.tab_main.widget(TAB_DATABASE) is window.wdg_tab_database
    # the publication form is the tallest: it scrolls rather than stretch the window
    assert window.tab_main.widget(TAB_PUBLISH) is window.scr_publish
    assert window.scr_publish.widget() is window.wdg_tab_publish


def test_main_window_tabs_enabled_offline(qtbot, monkeypatch):
    """Without internet, a local PostGIS, the settings or an intranet catalog are
    still reachable: no tab may be disabled at startup."""

    def _no_network(*args: object, **kwargs: object) -> None:
        raise OSError("network is unreachable")

    monkeypatch.setattr("socket.create_connection", _no_network)
    monkeypatch.setattr("socket.gethostbyname", _no_network)
    window = DicoGIS()
    qtbot.addWidget(window)

    assert all(
        window.tab_main.isTabEnabled(index) for index in range(window.tab_main.count())
    )


def test_main_window_translates_the_texts_of_qt_itself(qtbot):
    """Standard buttons (Cancel, Yes...) follow the language of the GUI."""
    window = DicoGIS()
    qtbot.addWidget(window)

    try:
        window.set_selected_language("FR")
        window.retranslate_ui()
        assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "Annuler"
        assert window.tab_main.tabText(TAB_FILES) == "Fichiers"
    finally:
        # the translators are installed on the application, shared by the tests
        window.set_selected_language("EN")
        window.retranslate_ui()
    assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "Cancel"


def test_main_window_leaves_the_texts_of_qt_to_qgis(qtbot, monkeypatch):
    """Inside QGIS, the language of Qt's own texts is the one of QGIS."""
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.qgis_application_is_running", lambda: True
    )
    window = DicoGIS()
    qtbot.addWidget(window)

    try:
        window.set_selected_language("FR")
        window.retranslate_ui()
        assert window._qt_base_translator is None
    finally:
        window.set_selected_language("EN")
        window.retranslate_ui()


def test_main_window_removes_its_translators_when_closed(qtbot, monkeypatch):
    """Inside QGIS, the application outlives the window: its translators go with it."""
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.qgis_application_is_running", lambda: True
    )
    window = DicoGIS()
    qtbot.addWidget(window)
    window.set_selected_language("FR")
    window.retranslate_ui()
    translator = window._qt_translator
    assert translator is not None

    window.close()

    assert window._qt_translator is None
    # no longer installed: there's nothing to remove
    assert not QApplication.instance().removeTranslator(translator)


def test_main_window_does_not_touch_the_user_settings(qtbot, isolated_user_settings):
    """Guard of the conftest fixture: the window reads and writes the options.ini
    of the test, never the one of the machine running it."""
    window = DicoGIS()
    qtbot.addWidget(window)

    assert Path(window.settings.confile) == isolated_user_settings.resolve()
    assert window.settings.first_use


def test_main_window_retranslate_ui_all_languages(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)

    for language_code in ("EN", "FR", "ES", "EN"):
        window.set_selected_language(language_code)
        window.retranslate_ui()

        assert window.btn_process.text()
        assert window.get_selected_language() == language_code


def test_main_window_check_fields_requires_folder(qtbot, monkeypatch):
    window = DicoGIS()
    qtbot.addWidget(window)

    window.wdg_tab_files.set_target_path("")
    assert window.check_fields(tab_data_type=TAB_FILES) is False
    assert window.wdg_tab_files.has_form_error()


def test_main_window_check_fields_requires_format(qtbot, monkeypatch):
    window = DicoGIS()
    qtbot.addWidget(window)

    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QMessageBox.critical",
        staticmethod(lambda *args, **kwargs: None),
    )

    window.wdg_tab_files.set_target_path("/tmp")
    window.wdg_tab_files.set_filters_state(
        {key: "0" for key in window.wdg_tab_files.get_filters_state()}
    )
    assert window.check_fields(tab_data_type=TAB_FILES) is False


def test_main_window_check_fields_accepts_any_single_format(
    qtbot, monkeypatch, tmp_path
):
    """Ticking one single format filter, whichever it is, is enough to run.

    Regression: check_fields() enumerated the filters by hand and had left
    "opt_gxt" out, so a Geoconcept-only selection was rejected with "Any
    format selected". Looping over every filter keeps this honest when a
    format is added.
    """
    window = DicoGIS()
    qtbot.addWidget(window)

    window.wdg_tab_files.set_target_path(str(tmp_path))

    all_filters_off = {key: "0" for key in window.wdg_tab_files.get_filters_state()}
    assert len(all_filters_off) > 1, "no format filter found to check"

    for filter_name in all_filters_off:
        window.wdg_tab_files.set_filters_state(all_filters_off)
        window.wdg_tab_files.set_filters_state({filter_name: "1"})

        assert window.check_fields(tab_data_type=TAB_FILES) is True, (
            f"a selection limited to {filter_name} was rejected"
        )
        assert not window.wdg_tab_files.has_form_error()


def test_main_window_check_fields_requires_publish_input_folder(qtbot, monkeypatch):
    window = DicoGIS()
    qtbot.addWidget(window)

    window.wdg_tab_publish.set_input_folder("")
    assert window.check_fields(tab_data_type=TAB_PUBLISH) is False
    assert window.wdg_tab_publish.has_form_error()


def test_main_window_check_fields_requires_publish_api_key(
    qtbot, monkeypatch, tmp_path
):
    window = DicoGIS()
    qtbot.addWidget(window)

    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QMessageBox.critical",
        staticmethod(lambda *args, **kwargs: None),
    )

    window.wdg_tab_publish.set_input_folder(str(tmp_path))
    window.wdg_tab_publish.lne_udata_api_key.setText("")
    assert window.check_fields(tab_data_type=TAB_PUBLISH) is False


def test_main_window_status_level_is_not_told_by_color_alone(qtbot):
    """A warning or an error gets an icon and a prefix: a color alone is lost on
    colorblind users and on dark palettes."""
    window = DicoGIS()
    qtbot.addWidget(window)

    window.set_status_message("disk full", StatusLevel.ERROR)
    # isHidden() rather than isVisible(): the window itself is never shown
    assert window.lbl_status_icon.isHidden() is False
    assert not window.lbl_status_icon.pixmap().isNull()
    assert window.lbl_status.text() == "Error: disk full"

    window.set_status_message("2 failed", StatusLevel.WARNING)
    assert window.lbl_status_icon.isHidden() is False
    assert window.lbl_status.text() == "Warning: 2 failed"

    window.set_status_message("Publishing...")
    assert window.lbl_status_icon.isHidden() is True
    assert window.lbl_status.text() == "Publishing..."


def test_main_window_missing_pg_service_is_an_error(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)
    window.wdg_tab_database.cbb_pg_services.clear()

    assert window.check_fields(tab_data_type=TAB_DATABASE) is False
    assert window.lbl_status_icon.isHidden() is False
    assert "PostgreSQL service" in window.lbl_status.text()


def test_main_window_unlabelled_widgets_have_an_accessible_name(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)

    assert window.cbb_lang.accessibleName()
    assert window.prg_layers.accessibleName()


def test_main_window_close_requests_cancellation(qtbot):
    """Closing the window must ask the running operation to stop.

    Regression: closeEvent() only called QThread.quit(), which asks a thread's
    event loop to return -- something a worker blocked inside its own run()
    never reaches. Closing during a scan froze the window for the whole
    wait() timeout and still left the thread running.
    """
    window = DicoGIS()
    qtbot.addWidget(window)
    window._progress_reporter = QtProgressReporter(window)
    assert window._progress_reporter.is_canceled() is False

    window.close()

    assert window._progress_reporter.is_canceled() is True


def test_main_window_close_without_a_running_operation(qtbot):
    """No operation ever started: closing must not raise on the absent
    progress reporter."""
    window = DicoGIS()
    qtbot.addWidget(window)
    assert window._progress_reporter is None

    window.close()


def test_main_window_primary_button_cancels_while_running(qtbot, monkeypatch):
    """The primary button turns into Cancel along a run, at the same place, and
    every path out of a run turns it back.

    Regression: each handler hid the cancel button on its own and the PostGIS
    one had been forgotten, so it stayed after a successful database run.
    """
    window = DicoGIS()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "_open_output", lambda: None)
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.send_system_notify", lambda **kwargs: None
    )
    window.serializer = MagicMock()
    canceled = []
    monkeypatch.setattr(window, "_on_cancel_clicked", lambda: canceled.append(True))

    for end_of_run in (
        lambda: window._on_db_processing_finished(total_layers=3),
        lambda: window._on_files_processing_finished(total_files=3),
        lambda: window._on_processing_canceled(),
    ):
        window._enable_cancel_button(True)
        assert window.btn_process.text() == "Cancel"
        assert window.btn_process.isEnabled() is True

        end_of_run()

        assert window.btn_process.text() == "Analyze"
        assert window.btn_process.isEnabled() is True

    window._enable_cancel_button(True)
    window.btn_process.click()
    assert canceled == [True]


@pytest.mark.parametrize("inside_qgis", [False, True])
def test_main_window_tells_the_end_of_a_run(qtbot, monkeypatch, inside_qgis):
    """The end of a run is emitted for a host application; the system is notified
    only when DicoGIS runs on its own, QGIS having its message bar."""
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.qgis_application_is_running", lambda: inside_qgis
    )
    notified = []
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.send_system_notify",
        lambda **kwargs: notified.append(kwargs["notification_message"]),
    )
    window = DicoGIS()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "_open_output", lambda: None)
    window.serializer = MagicMock()

    with qtbot.waitSignal(window.run_finished) as signal:
        window._on_files_processing_finished(total_files=3)

    assert signal.args == ["3 files processed."]
    assert notified == ([] if inside_qgis else ["3 files processed."])


def test_main_window_tells_the_changes_since_the_last_inventory(qtbot, monkeypatch):
    """A tracked run ends with its changes, in the status bar and its summary."""
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.qgis_application_is_running", lambda: True
    )
    window = DicoGIS()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "_open_output", lambda: None)
    window.serializer = MagicMock()

    window._on_tracking_ended(
        [
            DatasetChange("/data/a.shp", TrackingStatus.NEW),
            DatasetChange("/data/b.shp", TrackingStatus.NEW),
            DatasetChange("/data/c.shp", TrackingStatus.UNCHANGED),
            DatasetChange("/data/d.shp", TrackingStatus.GONE),
        ]
    )
    with qtbot.waitSignal(window.run_finished) as signal:
        window._on_files_processing_finished(total_files=3)

    expected = "Since the last inventory: 2 new, 1 gone, 1 unchanged."
    assert signal.args == [f"3 files processed. {expected}"]
    assert window._status_text == expected


def test_main_window_primary_button_follows_the_tab(qtbot):
    """The primary button tells what it does, and the output group only shows
    for the tabs writing an output."""
    window = DicoGIS()
    qtbot.addWidget(window)

    window.tab_main.setCurrentIndex(TAB_PUBLISH)
    assert window.btn_process.text() == "Publish"
    assert window.grp_output.isHidden() is True

    window.tab_main.setCurrentIndex(TAB_DATABASE)
    assert window.btn_process.text() == "Analyze"
    assert window.grp_output.isHidden() is False


def test_main_window_offers_to_open_the_output(qtbot, monkeypatch):
    """The Open button shows at the end of a run; the output only opens by
    itself when the settings ask for it."""
    window = DicoGIS()
    qtbot.addWidget(window)
    opened = []
    monkeypatch.setattr(window, "_open_output", lambda: opened.append(True))
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.send_system_notify", lambda **kwargs: None
    )
    window.serializer = MagicMock()

    window.wdg_settings.cbx_open_output.setChecked(False)
    window._on_files_processing_finished(total_files=3)
    assert window.btn_open_output.isHidden() is False
    assert opened == []

    window.wdg_settings.cbx_open_output.setChecked(True)
    window._on_files_processing_finished(total_files=3)
    assert opened == [True]


def test_main_window_restores_a_removed_tab_as_the_first_one(qtbot):
    """An options.ini saved with the Settings (2) or Credits (4) tab active."""
    window = DicoGIS()
    qtbot.addWidget(window)
    window.tab_main.setCurrentIndex(TAB_PUBLISH)

    window.set_active_tab_index(4)

    assert window.get_active_tab_index() == TAB_FILES


def test_main_window_asks_before_quitting_during_a_run(qtbot, monkeypatch):
    """Closing during a run stops it only once confirmed."""
    window = DicoGIS()
    qtbot.addWidget(window)
    window._progress_reporter = QtProgressReporter(window)
    monkeypatch.setattr(window, "_is_running", lambda: True)
    answers = [False, True]
    monkeypatch.setattr(window, "_confirm_quit", lambda: answers.pop(0))
    window.show()

    window.close()
    assert window.isVisible() is True
    assert window._progress_reporter.is_canceled() is False

    window.close()
    assert window.isVisible() is False
    assert window._progress_reporter.is_canceled() is True


def test_main_window_settings_dialog_cancel_restores_the_settings(qtbot, monkeypatch):
    """Canceling the settings dialog puts back what it showed when opened."""
    window = DicoGIS()
    qtbot.addWidget(window)
    window.wdg_settings.cbx_quick_fail.setChecked(False)
    saved = []
    monkeypatch.setattr(window.settings, "save_settings", saved.append)

    def _edit_then(code):
        def _exec():
            window.wdg_settings.cbx_quick_fail.setChecked(True)
            return code

        return _exec

    monkeypatch.setattr(
        window.dlg_settings, "exec", _edit_then(QDialog.DialogCode.Rejected)
    )
    window.edit_settings()
    assert window.wdg_settings.cbx_quick_fail.isChecked() is False
    assert saved == []

    monkeypatch.setattr(
        window.dlg_settings, "exec", _edit_then(QDialog.DialogCode.Accepted)
    )
    window.edit_settings()
    assert window.wdg_settings.cbx_quick_fail.isChecked() is True
    assert saved == [window]


def test_main_window_iso_records_take_the_settings(qtbot, tmp_path, monkeypatch):
    """The ISO 19139 records get the contact and the topic category of the settings
    dialog; a field left empty falls back to its environment variable."""
    monkeypatch.setenv("DICOGIS_ISO_CONTACT_ORGANISATION", "From the environment")
    window = DicoGIS()
    qtbot.addWidget(window)
    settings = window.wdg_settings
    settings.lne_iso_contact_email.setText("sig@example.org")
    settings.cbb_iso_topic_category.setCurrentIndex(
        settings.cbb_iso_topic_category.findData("planningCadastre")
    )
    settings.cbx_iso_include_original_path.setChecked(True)
    window.set_selected_output_format("iso19139")

    window._build_serializer(tmp_path / "records")

    record_settings = window.serializer.settings
    assert record_settings.contact_email == "sig@example.org"
    assert record_settings.contact_organisation == "From the environment"
    assert record_settings.topic_category == "planningCadastre"
    assert record_settings.include_original_path is True


def test_main_window_languages_by_their_own_name(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)

    names = [window.cbb_lang.itemText(i) for i in range(window.cbb_lang.count())]
    assert names == ["English", "Français", "Español"]
    window.set_selected_language("ES")
    assert window.get_selected_language() == "ES"
    assert window.cbb_lang.currentText() == "Español"


def test_main_window_output_format_imposed_by_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_OUTPUT_FORMAT", "iso19139")
    window = DicoGIS()
    qtbot.addWidget(window)

    window.set_selected_output_format("excel")

    assert window.get_selected_output_format() == "iso19139"
    assert window.output_format_imposed() is True
    assert window.cbb_output_format.isEnabled() is False
    assert "DICOGIS_OUTPUT_FORMAT" in window.lbl_output_format.text()


def test_main_window_unknown_output_format_variable_imposes_nothing(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_OUTPUT_FORMAT", "csv")
    window = DicoGIS()
    qtbot.addWidget(window)

    assert window.output_format_imposed() is False
    assert window.cbb_output_format.isEnabled() is True


def test_main_window_folder_selected_sets_default_output_name(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)

    window.on_folder_selected("/tmp/some_folder")

    assert window.lne_outxl_filename.text().startswith("DicoGIS_some_folder_")
    assert window._scan_thread is not None

    with qtbot.waitSignal(window._scan_thread.finished, timeout=5000):
        pass


def test_main_window_opens_the_output_with_the_desktop(
    qtbot, monkeypatch, tmp_path, caplog
):
    """The output is opened through Qt, not Typer, so the GUI also runs where
    Typer isn't installed (QGIS); a failure is logged rather than raised."""
    window = DicoGIS()
    qtbot.addWidget(window)
    window.serializer = MagicMock()
    window.serializer.output_path = tmp_path / "out.xlsx"
    opened_urls = []

    def _fake_open_url(url):
        opened_urls.append(url)
        return False

    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QDesktopServices.openUrl", staticmethod(_fake_open_url)
    )

    window._open_output()

    # compared as paths: QUrl.toLocalFile() uses "/" even on Windows
    assert [Path(url.toLocalFile()) for url in opened_urls] == [
        (tmp_path / "out.xlsx").resolve()
    ]
    assert "Opening" in caplog.text


def test_main_window_opens_the_logs_folder_even_missing(qtbot, monkeypatch, tmp_path):
    """The file manager fails on a missing folder: it's created first."""
    log_dir = tmp_path / "DicoGIS" / "Logs"
    monkeypatch.setenv("DICOGIS_LOG_DIR", str(log_dir))
    window = DicoGIS()
    qtbot.addWidget(window)
    opened_urls = []
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QDesktopServices.openUrl",
        staticmethod(lambda url: opened_urls.append(url) or True),
    )

    window.act_open_log_dir.trigger()

    assert log_dir.is_dir()
    assert [Path(url.toLocalFile()) for url in opened_urls] == [log_dir.resolve()]


def test_main_window_opens_a_folder_that_cant_be_created(
    qtbot, monkeypatch, tmp_path, caplog
):
    """Still opened as is, the failure logged."""

    def _fail(_folder: Path) -> Path:
        raise PermissionError("read-only")

    monkeypatch.setattr("dicogis.ui.mw_dicogis.folder_to_show", _fail)
    monkeypatch.setenv("DICOGIS_CONFIG_DIR", str(tmp_path / "config"))
    window = DicoGIS()
    qtbot.addWidget(window)
    opened_urls = []
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QDesktopServices.openUrl",
        staticmethod(lambda url: opened_urls.append(url) or True),
    )

    window.act_open_config_dir.trigger()

    assert [Path(url.toLocalFile()) for url in opened_urls] == [tmp_path / "config"]
    assert "can't be created" in caplog.text


def test_main_window_output_format_defaults_to_excel(qtbot, monkeypatch):
    monkeypatch.delenv("DICOGIS_OUTPUT_FORMAT", raising=False)
    window = DicoGIS()
    qtbot.addWidget(window)

    assert window.cbb_output_format.count() == len(OutputFormats)
    assert window.get_selected_output_format() == OutputFormats.excel


def test_main_window_output_format_from_environment_variable(qtbot, monkeypatch):
    """Same variable, same values as the CLI's --output-format."""
    monkeypatch.setenv("DICOGIS_OUTPUT_FORMAT", "udata")
    window = DicoGIS()
    qtbot.addWidget(window)

    assert window.get_selected_output_format() == OutputFormats.udata


def test_main_window_unknown_output_format_is_ignored(qtbot, caplog):
    window = DicoGIS()
    qtbot.addWidget(window)
    window.set_selected_output_format("json")

    window.set_selected_output_format("csv")

    assert window.get_selected_output_format() == OutputFormats.json
    assert "Unsupported output format" in caplog.text


def test_main_window_output_format_labels_are_translated(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)
    window.set_selected_output_format("excel")

    window.set_selected_language("FR")
    window.retranslate_ui()

    assert window.cbb_output_format.currentText() == "Classeur Excel (.xlsx)"
    # translating the labels leaves the underlying values untouched
    assert window.get_selected_output_format() == OutputFormats.excel


def test_main_window_default_output_name_follows_the_format(qtbot):
    """An Excel workbook is a .xlsx file, a JSON export a folder."""
    window = DicoGIS()
    qtbot.addWidget(window)
    window.set_selected_output_format("json")

    window.on_folder_selected("/tmp/some_folder")
    with qtbot.waitSignal(window._scan_thread.finished, timeout=5000):
        pass

    assert window.lne_outxl_filename.text() == f"DicoGIS_some_folder_{date.today()}"


def test_main_window_output_name_is_adapted_on_format_change(qtbot):
    window = DicoGIS()
    qtbot.addWidget(window)
    window.set_selected_output_format("excel")
    window.lne_outxl_filename.setText("my_inventory.xlsx")

    window.set_selected_output_format("udata")
    assert window.lne_outxl_filename.text() == "my_inventory"

    window.set_selected_output_format("excel")
    assert window.lne_outxl_filename.text() == "my_inventory.xlsx"


def _postgis_output_path(window, monkeypatch) -> Path:
    """Run process_db() up to the serializer and return the output path it got."""

    class SerializerBuiltError(Exception):
        pass

    def build_serializer(output_path: Path, context=None) -> None:
        raise SerializerBuiltError(output_path)

    monkeypatch.setattr(window, "_build_serializer", build_serializer)
    monkeypatch.setattr(
        window.wdg_tab_database, "get_selected_pg_service", lambda: "srv_a"
    )
    try:
        window.process_db(sgbd_reader=MagicMock())
    except SerializerBuiltError as built:
        return built.args[0]
    raise AssertionError("process_db() didn't build the serializer")


def test_main_window_postgis_keeps_the_output_name_typed(qtbot, monkeypatch):
    """Regression: the name was always replaced by the default one."""
    window = DicoGIS()
    qtbot.addWidget(window)
    window.set_selected_output_format("excel")
    window.lne_outxl_filename.setText("my_tables.xlsx")

    assert _postgis_output_path(window, monkeypatch) == Path("my_tables.xlsx")


def test_main_window_postgis_replaces_the_default_name_of_the_folder(
    qtbot, monkeypatch
):
    window = DicoGIS()
    qtbot.addWidget(window)
    window.set_selected_output_format("excel")
    window._fill_default_output_name(input_folder=Path("/tmp/some_folder"))

    assert _postgis_output_path(window, monkeypatch) == Path(
        f"DicoGIS_PostGIS_srv_a_{date.today()}.xlsx"
    )


def test_main_window_builds_the_serializer_of_the_selected_format(qtbot, tmp_path):
    window = DicoGIS()
    qtbot.addWidget(window)

    window.set_selected_output_format("excel")
    window._build_serializer(tmp_path / "inventory")
    assert isinstance(window.serializer, MetadatasetSerializerXlsx)
    assert window.serializer.output_path == tmp_path / "inventory.xlsx"

    for output_format in ("json", "udata"):
        window.set_selected_output_format(output_format)
        window._build_serializer(tmp_path / "inventory.xlsx")
        assert isinstance(window.serializer, MetadatasetSerializerJson)
        assert window.serializer.flavor == (
            "udata" if output_format == "udata" else "dicogis"
        )
        assert window.serializer.output_path == tmp_path / "inventory"
        assert window.serializer.output_path.is_dir()


def test_main_window_no_json_folder_without_geodata(qtbot, monkeypatch, tmp_path):
    """The JSON serializer creates its folder when instanciated: it must not be
    built before checking there's something to process."""
    window = DicoGIS()
    qtbot.addWidget(window)
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.QMessageBox.critical",
        staticmethod(lambda *args, **kwargs: None),
    )
    window.set_selected_output_format("json")
    window.wdg_tab_files.set_target_path(str(tmp_path))
    window._scanned_folder = tmp_path
    window.lne_outxl_filename.setText("inventory")

    window.process_files()

    assert not (tmp_path / "inventory").exists()


def test_main_window_check_fields_requires_an_existing_folder(
    qtbot, monkeypatch, tmp_path
):
    window = DicoGIS()
    qtbot.addWidget(window)
    window.wdg_tab_files.set_target_path(str(tmp_path / "missing"))

    assert window.check_fields(tab_data_type=TAB_FILES) is False
    assert "missing" in window.wdg_tab_files.lbl_form_error.text()


def test_main_window_processes_only_the_scanned_folder(qtbot, monkeypatch, tmp_path):
    """Regression: the folder field could be edited without being scanned again,
    so the output went to the typed folder with the datasets of the browsed one.
    """
    window = DicoGIS()
    qtbot.addWidget(window)
    started_scans = []
    monkeypatch.setattr(window, "_start_folder_scan", started_scans.append)
    monkeypatch.setattr(
        window,
        "_build_serializer",
        lambda output_path: pytest.fail("processing started on an unscanned folder"),
    )
    browsed_folder = tmp_path / "browsed"
    typed_folder = tmp_path / "typed"
    typed_folder.mkdir()
    window._scanned_folder = browsed_folder
    window.li_vectors = [str(browsed_folder / "layer.shp")]
    window.wdg_tab_files.set_target_path(str(typed_folder))

    window.process_files()

    assert started_scans == [str(typed_folder)]
    assert "being scanned" in window.lbl_status.text()
    assert window.btn_process.isEnabled()


def test_main_window_prefills_publish_folder_after_udata_export(
    qtbot, monkeypatch, tmp_path
):
    window = DicoGIS()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "_open_output", lambda: None)
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.send_system_notify", lambda **kwargs: None
    )
    window.serializer = MagicMock(flavor="udata", output_path=tmp_path / "out")

    for end_of_run in (
        lambda: window._on_files_processing_finished(total_files=1),
        lambda: window._on_db_processing_finished(total_layers=1),
    ):
        window.wdg_tab_publish.set_input_folder("")

        end_of_run()

        assert window.wdg_tab_publish.get_input_folder() == str(tmp_path / "out")


def test_main_window_keeps_publish_folder_after_other_exports(
    qtbot, monkeypatch, tmp_path
):
    window = DicoGIS()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "_open_output", lambda: None)
    monkeypatch.setattr(
        "dicogis.ui.mw_dicogis.send_system_notify", lambda **kwargs: None
    )
    window.wdg_tab_publish.set_input_folder("previous")

    for serializer in (
        MagicMock(spec=["output_path"], output_path=tmp_path / "out.xlsx"),
        MagicMock(flavor="dicogis", output_path=tmp_path / "out"),
    ):
        window.serializer = serializer
        window._on_files_processing_finished(total_files=1)

        assert window.wdg_tab_publish.get_input_folder() == "previous"


def test_main_window_tells_whether_the_reference_is_used(
    qtbot, monkeypatch, reference_folder
):
    window = DicoGIS()
    qtbot.addWidget(window)

    assert "disabled" in window.btn_reference_state.text()

    window.wdg_settings.lne_reference_source.setText(str(reference_folder))
    window._update_reference_state()

    assert "enabled" in window.btn_reference_state.text()
    assert str(reference_folder) in window.btn_reference_state.toolTip()
    assert window._open_enricher().catalog.name == "test-reference"

    # turned off in the settings: the reference is kept but not used
    window.wdg_settings.grp_reference.setChecked(False)
    window._update_reference_state()
    assert "disabled" in window.btn_reference_state.text()
    assert "Turned off" in window.btn_reference_state.toolTip()
    assert window._open_enricher() is None
    window.wdg_settings.grp_reference.setChecked(True)

    # a reference that can't be read is left aside, and the indicator tells why
    window.wdg_settings.lne_reference_source.setText(
        str(reference_folder / "missing" / "index.json")
    )

    assert window._open_enricher() is None
    assert "unreadable" in window.btn_reference_state.text()
    assert "index.json" in window.btn_reference_state.toolTip()

    # the settings canceled: nothing changed, the error stays
    monkeypatch.setattr(window.dlg_settings, "edit", lambda: False)
    window.edit_settings()
    assert "unreadable" in window.btn_reference_state.text()

    # the settings validated: the error is forgotten until the next run
    monkeypatch.setattr(window.dlg_settings, "edit", lambda: True)
    monkeypatch.setattr(window.settings, "save_settings", lambda parent: None)
    window.edit_settings()
    assert "enabled" in window.btn_reference_state.text()
