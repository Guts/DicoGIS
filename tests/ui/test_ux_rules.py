#! python3

"""
Tests for the UI/UX rules of the GUI audit that need a running window: what's told
only in a tooltip or a placeholder, the hints of the imposed settings, the
accessible names, the status message.

Usage from the repo root folder:
    pytest tests/ui/test_ux_rules.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# 3rd party
import pytest

# package
from dicogis.ui.mw_dicogis import TAB_PUBLISH, DicoGIS
from dicogis.ui.qt_compat.QtWidgets import QGroupBox, QLabel, QWidget
from dicogis.ui.wdg_settings import SETTINGS
from dicogis.ui.wdg_tab_files import TabFiles
from dicogis.ui.wdg_tab_publish import PUBLISH_SETTINGS


# #############################################################################
# ########## Functions #############
# ##################################


def _group_hint(widget: QWidget) -> QLabel | None:
    """Hint of the group holding a widget, where its imposing variable is told.

    Args:
        widget: widget holding a setting

    Returns:
        the hint label, None if there's none
    """
    group = widget.parentWidget()
    while group is not None and not isinstance(group, QGroupBox):
        group = group.parentWidget()
    if group is None:
        return None
    return group.findChild(
        QLabel, f"lbl_{group.objectName().removeprefix('grp_')}_imposed"
    )


# #############################################################################
# ########## Tests ##################
# ##################################


@pytest.fixture
def window(qtbot) -> DicoGIS:
    main_window = DicoGIS()
    qtbot.addWidget(main_window)
    return main_window


def test_every_imposable_setting_has_a_group_hint(window):
    """A setting an environment variable can impose sits in a group with a hint
    telling it: a disabled checkbox or combo box can't tell it in enabled text."""
    widgets = [
        *(getattr(window.wdg_settings, name) for name, _, _ in SETTINGS.values()),
        *(
            getattr(window.wdg_tab_publish, name)
            for name, _, _ in PUBLISH_SETTINGS.values()
        ),
        window.cbb_output_format,
        window.wdg_settings.cbb_ui_style,
    ]

    missing = [w.objectName() for w in widgets if _group_hint(w) is None]

    assert not missing, f"no hint in the group of: {missing}"


def test_parallel_scan_advice_is_visible_text(window):
    hint = window.wdg_settings.lbl_parallel_scan_hint

    assert hint.isHidden() is False
    assert "network" in hint.text()


def test_unavailable_formats_are_explained_in_visible_text(qtbot, monkeypatch):
    monkeypatch.setattr(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal",
        lambda format_name, available_drivers=None: format_name != "gxt",
    )
    tab = TabFiles()
    qtbot.addWidget(tab)

    assert tab.cbx_gxt.isEnabled() is False
    assert tab.lbl_formats_hint.isHidden() is False
    assert "GDAL" in tab.lbl_formats_hint.text()


def test_no_hint_when_every_format_is_available(qtbot, monkeypatch):
    monkeypatch.setattr(
        "dicogis.ui.wdg_tab_files.is_format_supported_by_gdal",
        lambda format_name, available_drivers=None: True,
    )
    tab = TabFiles()
    qtbot.addWidget(tab)

    assert tab.lbl_formats_hint.isHidden() is True


def test_optional_field_says_so_in_its_label(window):
    """A placeholder vanishes once typing, in a low contrast: examples only."""
    tab = window.wdg_tab_publish

    assert "optional" in tab.lbl_geonetwork_categories.text()
    assert "optional" not in tab.lne_geonetwork_categories.placeholderText()


def test_tables_have_an_accessible_name(window, qtbot):
    from dicogis.ui.dialogs.dlg_about import AboutDialog

    about = AboutDialog(window)
    qtbot.addWidget(about)

    for table in (
        window.wdg_tab_publish.wdg_publish_errors.tbw_content,
        window.wdg_settings.wdg_env_vars.tbw_content,
        about.wdg_versions.tbw_content,
    ):
        assert table.accessibleName(), table.parentWidget().objectName()


def test_long_status_message_is_elided_but_kept_whole(window):
    """A long path mustn't widen the window nor be cut at its end."""
    window.resize(820, 600)
    window.show()
    # the minimum width depends on the style and its fonts (874 px on Windows):
    # the message mustn't change it, whatever it is
    minimum_width = window.minimumSizeHint().width()
    message = "Output: /" + "/".join(["a_folder_with_a_long_name"] * 10) + "/out.xlsx"

    window.set_status_message(message)

    assert window.lbl_status.text() != message
    assert window.lbl_status.text().endswith("out.xlsx")
    assert window.lbl_status.toolTip() == message
    assert window.lbl_status.accessibleName() == message
    assert window.minimumSizeHint().width() == minimum_width


@pytest.fixture
def no_message_box(monkeypatch) -> None:
    """Fail on any message box: a mistake the user can fix is told in the form."""
    for kind in ("critical", "information", "warning"):
        monkeypatch.setattr(
            f"dicogis.ui.mw_dicogis.QMessageBox.{kind}",
            staticmethod(lambda *args, **kwargs: pytest.fail("message box shown")),
        )


@pytest.mark.usefixtures("no_message_box")
def test_form_error_told_in_the_form_and_focused(window, monkeypatch, tmp_path):
    """A missing field is told at the top of its tab, prefixed, in the status, and
    in the accessible description of the field, which gets the focus once the tab
    is enabled again; editing the form removes it."""
    monkeypatch.setattr(window.settings, "save_settings", lambda parent: None)
    window.show()
    window.tab_main.setCurrentIndex(TAB_PUBLISH)
    tab = window.wdg_tab_publish
    tab.set_publish_target("udata")
    tab.set_input_folder(str(tmp_path))
    tab.lne_udata_api_key.setText("")

    window.process()

    assert tab.has_form_error()
    assert tab.lbl_form_error.text().startswith("Error: ")
    assert "uData API key" in window.lbl_status.text()
    assert tab.lne_udata_api_key.accessibleDescription()
    # focusWidget(): an offscreen window is never active, hasFocus() stays False
    assert window.focusWidget() is tab.lne_udata_api_key

    tab.lne_udata_api_key.textEdited.emit("k")

    assert not tab.has_form_error()
    assert tab.lne_udata_api_key.accessibleDescription() == ""


@pytest.mark.usefixtures("no_message_box")
def test_connection_failure_told_in_the_database_tab(window, monkeypatch):
    class _FailingReader:
        def __init__(self, **kwargs) -> None:
            self.conn = None
            self.db_connection = type("C", (), {"state_msg": "server unreachable"})

        def get_connection(self) -> None:
            pass

    monkeypatch.setattr("dicogis.ui.mw_dicogis.ReadPostGIS", _FailingReader)

    assert window.test_connection() is None
    assert "server unreachable" in window.wdg_tab_database.lbl_form_error.text()
    assert "server unreachable" in window.lbl_status.text()
