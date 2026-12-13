#! python3

"""
Tests for the SettingsWidget form:

- parallel-scan options (checkbox + max workers spinbox): env var defaults,
  get/set round-trip, and the kwargs handed to
  FolderScanWorker/find_geodata_files().

Usage from the repo root folder:
    pytest tests/ui/test_wdg_settings.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# standard library
from pathlib import Path
from unittest.mock import patch

# 3rd party
import pytest

from dicogis.ui.color_scheme import apply_color_scheme

# package
from dicogis.ui.imposed_settings import set_widget_value
from dicogis.ui.qt_compat.QtCore import Qt
from dicogis.ui.wdg_settings import SettingsWidget


# #############################################################################
# ########## Tests ##################
# ##################################


def test_parallel_scan_options_default_off_and_auto(qtbot):
    """Without env vars set, parallel scan is off and max workers is 0
    ("Auto"), translating to parallel_scan=False/max_workers=None."""
    with patch.dict("os.environ", {}, clear=False):
        for var in ("DICOGIS_LISTING_PARALLEL_SCAN", "DICOGIS_LISTING_MAX_WORKERS"):
            import os

            os.environ.pop(var, None)
        widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.cbx_parallel_scan.isChecked() is False
    assert widget.sbx_max_workers.value() == 0
    assert widget.get_listing_scan_kwargs() == {
        "parallel_scan": False,
        "max_workers": None,
    }


def test_parallel_scan_options_read_from_env_vars(qtbot):
    """DICOGIS_LISTING_PARALLEL_SCAN/DICOGIS_LISTING_MAX_WORKERS seed the
    checkbox/spinbox, matching the same env vars read by dicogis-cli's
    --opt-parallel-scan/--listing-max-workers options."""
    with patch.dict(
        "os.environ",
        {
            "DICOGIS_LISTING_PARALLEL_SCAN": "True",
            "DICOGIS_LISTING_MAX_WORKERS": "12",
        },
    ):
        widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.cbx_parallel_scan.isChecked() is True
    assert widget.sbx_max_workers.value() == 12
    assert widget.get_listing_scan_kwargs() == {
        "parallel_scan": True,
        "max_workers": 12,
    }


def test_get_set_settings_round_trip_for_parallel_scan(qtbot):
    """listing_parallel_scan/listing_max_workers round-trip through
    get_settings()/set_settings(), like every other setting
    persisted by OptionsManager."""
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    widget.set_settings({"listing_parallel_scan": "True", "listing_max_workers": "5"})

    options = widget.get_settings()
    assert options["listing_parallel_scan"] is True
    assert options["listing_max_workers"] == 5
    assert widget.get_listing_scan_kwargs() == {
        "parallel_scan": True,
        "max_workers": 5,
    }


def test_environment_variable_imposes_its_setting(qtbot, monkeypatch):
    """A setting given by an environment variable is locked, says so in its label,
    and keeps its value whatever options.ini holds."""
    monkeypatch.setenv("DICOGIS_QUICK_FAIL", "true")
    monkeypatch.setenv("DICOGIS_ISO_CONTACT_EMAIL", "sig@example.org")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.cbx_quick_fail.isChecked() is True
    assert widget.cbx_quick_fail.isEnabled() is False
    assert "DICOGIS_QUICK_FAIL" in widget.cbx_quick_fail.text()
    assert widget.lne_iso_contact_email.text() == "sig@example.org"
    # read-only rather than disabled: readable in the contrast of enabled text
    assert widget.lne_iso_contact_email.isReadOnly() is True
    assert widget.lne_iso_contact_email.isEnabled() is True
    # a disabled checkbox is told about in its group, in enabled text
    assert widget.lbl_analysis_imposed.isHidden() is False
    assert "DICOGIS_QUICK_FAIL=true" in widget.lbl_analysis_imposed.text()
    assert "DICOGIS_ISO_CONTACT_EMAIL" in widget.lbl_iso_contact_email.text()
    assert widget.imposed_settings() == {"quick_fail", "iso_contact_email"}

    widget.set_settings({"quick_fail": "False", "iso_contact_email": "other@x.org"})

    assert widget.cbx_quick_fail.isChecked() is True
    assert widget.lne_iso_contact_email.text() == "sig@example.org"


def test_settings_without_variable_stay_editable(qtbot):
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.imposed_settings() == frozenset()
    assert widget.cbx_quick_fail.isEnabled() is True
    assert "(" not in widget.cbx_quick_fail.text()


def test_max_workers_only_along_the_parallel_scan(qtbot):
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    widget.cbx_parallel_scan.setChecked(False)
    assert widget.sbx_max_workers.isEnabled() is False
    widget.cbx_parallel_scan.setChecked(True)
    assert widget.sbx_max_workers.isEnabled() is True


def test_topic_category_from_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_ISO_TOPIC_CATEGORY", "planningCadastre")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.get_settings()["iso_topic_category"] == "planningCadastre"
    assert widget.cbb_iso_topic_category.currentText() == "Planning, cadastre"


def test_unknown_topic_category_falls_back_to_none(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_ISO_TOPIC_CATEGORY", "not-a-category")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.get_settings()["iso_topic_category"] == ""


def test_secrets_are_not_shown_with_the_variables(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_UDATA_API_KEY", "super-secret-key")
    monkeypatch.setenv("DICOGIS_GEONETWORK_PASSWORD", "s3cret")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    table = widget.wdg_env_vars.tbw_content
    rows = {
        table.item(row, 0).text(): table.item(row, 1).text()
        for row in range(table.rowCount())
    }
    assert rows["DICOGIS_UDATA_API_KEY"] == "********"
    assert rows["DICOGIS_GEONETWORK_PASSWORD"] == "********"  # noqa: S105 - the mask


def test_publish_timeout_from_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_PUBLISH_TIMEOUT", "12.5")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.get_publish_timeout() == 12.0


# #############################################################################
# ##### Main #######################
# ##################################
if __name__ == "__main__":
    import sys

    sys.exit(__import__("pytest").main([__file__]))


class FakeStyleHints:
    """Record what's asked of the style hints: the offscreen platform ignores it."""

    def __init__(self):
        self.calls = []

    def setColorScheme(self, scheme):  # noqa: N802 - Qt API
        self.calls.append(scheme)

    def unsetColorScheme(self):  # noqa: N802 - Qt API
        self.calls.append(None)


@pytest.fixture
def style_hints(monkeypatch) -> FakeStyleHints:
    hints = FakeStyleHints()
    monkeypatch.setattr(
        "dicogis.ui.color_scheme.QGuiApplication.styleHints", lambda: hints
    )
    # DicoGIS on its own, whatever the binding the tests run with: inside QGIS,
    # the color scheme is QGIS's (test_color_scheme_left_to_qgis)
    monkeypatch.setattr("dicogis.ui.color_scheme.QT_API", "pyqt6")
    return hints


@pytest.mark.parametrize(
    ("scheme", "expected"),
    [
        ("light", Qt.ColorScheme.Light),
        ("DARK", Qt.ColorScheme.Dark),
        ("system", None),
        ("pink", None),
        (None, None),
    ],
)
def test_color_scheme_asked_to_qt(style_hints, scheme, expected):
    apply_color_scheme(scheme)

    assert style_hints.calls == [expected]


def test_color_scheme_left_to_qgis(style_hints, monkeypatch):
    monkeypatch.setattr("dicogis.ui.color_scheme.QT_API", "qgis")

    apply_color_scheme("dark")

    assert style_hints.calls == []


def test_color_scheme_applied_when_picked(qtbot, style_hints):
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    set_widget_value(widget.cbb_ui_color_scheme, "dark")

    assert style_hints.calls[-1] == Qt.ColorScheme.Dark
    assert widget.get_ui_options()["color_scheme"] == "dark"


def test_color_scheme_imposed_by_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_UI_COLOR_SCHEME", "light")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    widget.set_ui_options({"color_scheme": "dark"})

    assert widget.get_ui_options()["color_scheme"] == "light"
    assert "color_scheme" in widget.imposed_settings()
    assert not widget.cbb_ui_color_scheme.isEnabled()


def test_style_and_color_scheme_hidden_inside_qgis(qtbot, monkeypatch):
    monkeypatch.setattr("dicogis.ui.wdg_settings.QT_API", "qgis")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    for combo in (widget.cbb_ui_style, widget.cbb_ui_color_scheme):
        assert not widget.application_layout.isRowVisible(combo)


def test_tracking_off_by_default_in_the_default_database(qtbot, monkeypatch):
    monkeypatch.delenv("DICOGIS_EXPERIMENTAL_TRACKING", raising=False)
    monkeypatch.delenv("DICOGIS_DATABASE_PATH", raising=False)
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.get_tracking_kwargs() == {"enabled": False, "database_path": None}
    assert widget.lne_database_path.isEnabled() is False
    assert "dicogis.sqlite" in widget.lne_database_path.placeholderText()

    widget.cbx_experimental_tracking.setChecked(True)
    widget.lne_database_path.setText(" /srv/sig/tracking.sqlite ")

    assert widget.lne_database_path.isEnabled() is True
    assert widget.get_tracking_kwargs() == {
        "enabled": True,
        "database_path": Path("/srv/sig/tracking.sqlite"),
    }


def test_tracking_imposed_by_the_environment(qtbot, monkeypatch, tmp_path):
    database = tmp_path / "shared.sqlite"
    monkeypatch.setenv("DICOGIS_EXPERIMENTAL_TRACKING", "true")
    monkeypatch.setenv("DICOGIS_DATABASE_PATH", str(database))
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.imposed_settings() == {"experimental_tracking", "database_path"}
    assert widget.cbx_experimental_tracking.isEnabled() is False
    assert widget.lne_database_path.isReadOnly() is True
    assert widget.lne_database_path.isEnabled() is True
    assert "DICOGIS_EXPERIMENTAL_TRACKING=true" in widget.lbl_tracking_imposed.text()
    assert widget.get_tracking_kwargs() == {"enabled": True, "database_path": database}


def test_no_reference_by_default(qtbot, monkeypatch):
    monkeypatch.delenv("DICOGIS_REFERENCE_SOURCE", raising=False)
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.get_reference_source() is None
    assert widget.lbl_reference_source.buddy() is widget.lne_reference_source

    widget.lne_reference_source.setText(" https://example.org/reference/ ")

    assert widget.get_reference_source() == "https://example.org/reference/"
    assert widget.get_settings()["reference_source"] == (
        "https://example.org/reference/"
    )


def test_reference_imposed_by_the_environment(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("DICOGIS_REFERENCE_SOURCE", str(tmp_path))
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert "reference_source" in widget.imposed_settings()
    assert widget.lne_reference_source.isReadOnly() is True
    assert "DICOGIS_REFERENCE_SOURCE=" in widget.lbl_reference_imposed.text()
    assert widget.get_reference_source() == str(tmp_path)


def test_context_mode_strict_by_default(qtbot, monkeypatch):
    monkeypatch.delenv("DICOGIS_REFERENCE_CONTEXT_MODE", raising=False)
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.get_reference_context_mode() == "strict"
    assert widget.cbb_reference_context_mode.count() == 2
    assert widget.get_settings()["reference_context_mode"] == "strict"

    widget.set_settings({"reference_context_mode": "lenient"})

    assert widget.get_reference_context_mode() == "lenient"


def test_context_mode_imposed_by_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_REFERENCE_CONTEXT_MODE", "lenient")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert "reference_context_mode" in widget.imposed_settings()
    assert widget.get_reference_context_mode() == "lenient"
    assert "DICOGIS_REFERENCE_CONTEXT_MODE=" in widget.lbl_reference_imposed.text()


def test_reference_turned_off_with_its_group(qtbot, reference_folder):
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.grp_reference.isCheckable()
    assert widget.get_reference_enabled() is True
    assert widget.get_settings()["reference_enabled"] is True

    widget.grp_reference.setChecked(False)

    assert widget.get_reference_enabled() is False
    assert widget.get_settings()["reference_enabled"] is False
    # the source is kept, its fields disabled along
    widget.lne_reference_source.setText(str(reference_folder))
    assert widget.get_reference_source() == str(reference_folder)
    assert not widget.btn_reference_test.isEnabled()

    widget.set_settings({"reference_enabled": True})
    assert widget.get_reference_enabled() is True


def test_reference_turned_off_by_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_REFERENCE_ENABLED", "false")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert "reference_enabled" in widget.imposed_settings()
    assert not widget.grp_reference.isCheckable()
    assert widget.get_reference_enabled() is False
    assert "DICOGIS_REFERENCE_ENABLED" in widget.grp_reference.title()
    assert not widget.lne_reference_source.isEnabled()
    # the hint telling why stays readable
    assert widget.lbl_reference_imposed.isEnabled()
    assert "DICOGIS_REFERENCE_ENABLED=false" in widget.lbl_reference_imposed.text()

    # translated again: still off, the variable named once
    widget.retranslate_ui()
    assert widget.get_reference_enabled() is False
    assert widget.grp_reference.title().count("DICOGIS_REFERENCE_ENABLED") == 1


def test_reference_turned_on_by_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_REFERENCE_ENABLED", "true")
    widget = SettingsWidget()
    qtbot.addWidget(widget)
    widget.retranslate_ui()

    assert not widget.grp_reference.isCheckable()
    assert widget.get_reference_enabled() is True
    assert widget.lne_reference_source.isEnabled()


def test_reference_tested_from_the_settings(qtbot, reference_folder):
    widget = SettingsWidget()
    qtbot.addWidget(widget)
    widget.language = "FR"
    widget.show()

    widget.lne_reference_source.setText(str(reference_folder))
    widget.btn_reference_test.click()

    assert widget.lbl_reference_test_result.isVisible()
    assert "test-reference 2026.12.0" in widget.lbl_reference_test_result.text()
    assert "1 attributes" in widget.lbl_reference_test_result.text()

    # another reference typed: the result of the previous one is hidden
    widget.lne_reference_source.setText(
        str(reference_folder / "missing" / "index.json")
    )
    assert not widget.lbl_reference_test_result.isVisible()

    widget.btn_reference_test.click()

    assert "can't be used" in widget.lbl_reference_test_result.text()


def test_reference_tested_for_another_language(qtbot, reference_folder):
    widget = SettingsWidget()
    qtbot.addWidget(widget)
    widget.language = "EN"

    widget.lne_reference_source.setText(str(reference_folder))
    widget.btn_reference_test.click()

    assert "describes nothing for en-GB, en" in (
        widget.lbl_reference_test_result.text()
    )


def test_reference_picked_in_a_folder(qtbot, monkeypatch, reference_folder):
    widget = SettingsWidget()
    qtbot.addWidget(widget)
    widget.language = "FR"
    widget.show()
    module = "dicogis.ui.wdg_settings.QFileDialog.getExistingDirectory"

    # canceled: nothing changes
    monkeypatch.setattr(module, lambda *args: "")
    widget.btn_reference_browse.click()
    assert widget.get_reference_source() is None
    assert not widget.lbl_reference_test_result.isVisible()

    # a folder without index.json is refused
    monkeypatch.setattr(module, lambda *args: str(reference_folder / "schemas"))
    widget.btn_reference_browse.click()
    assert widget.get_reference_source() is None
    assert "No index.json" in widget.lbl_reference_test_result.text()

    # the folder of a reference: set, then tested
    monkeypatch.setattr(module, lambda *args: str(reference_folder))
    widget.btn_reference_browse.click()
    assert widget.get_reference_source() == str(reference_folder)
    assert widget.lbl_reference_test_result.isVisible()
    assert "test-reference 2026.12.0" in widget.lbl_reference_test_result.text()


def test_reference_not_picked_when_imposed(qtbot, monkeypatch, reference_folder):
    monkeypatch.setenv("DICOGIS_REFERENCE_SOURCE", str(reference_folder))
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert not widget.btn_reference_browse.isEnabled()


def test_reference_tested_without_one(qtbot, reference_folder):
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    widget.btn_reference_test.click()

    assert "No reference set" in widget.lbl_reference_test_result.text()


def test_objects_signed_only_along_the_tracking(qtbot, monkeypatch):
    monkeypatch.delenv("DICOGIS_EXPERIMENTAL_TRACKING", raising=False)
    monkeypatch.delenv("DICOGIS_TRACKING_HASH_FEATURES", raising=False)
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert widget.cbx_tracking_hash_features.isChecked() is False
    assert widget.cbx_tracking_hash_features.isEnabled() is False

    widget.cbx_tracking_hash_features.setChecked(True)
    assert widget.get_hash_features() is False

    widget.cbx_experimental_tracking.setChecked(True)
    assert widget.cbx_tracking_hash_features.isEnabled() is True
    assert widget.get_hash_features() is True


def test_objects_signature_imposed_by_the_environment(qtbot, monkeypatch):
    monkeypatch.setenv("DICOGIS_EXPERIMENTAL_TRACKING", "true")
    monkeypatch.setenv("DICOGIS_TRACKING_HASH_FEATURES", "true")
    widget = SettingsWidget()
    qtbot.addWidget(widget)

    assert "tracking_hash_features" in widget.imposed_settings()
    assert widget.cbx_tracking_hash_features.isEnabled() is False
    assert widget.get_hash_features() is True
    assert "DICOGIS_TRACKING_HASH_FEATURES=true" in widget.lbl_tracking_imposed.text()
