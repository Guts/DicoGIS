#! python3

"""
Tests for the Database tab and the editor of the PostgreSQL services.

Every test works on a pg_service.conf of its own (PGSERVICEFILE).

Usage from the repo root folder:
    pytest tests/ui/test_tab_database.py
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# standard library
from pathlib import Path

# 3rd party
import pgserviceparser
import pytest

# package
from dicogis.ui.dialogs import dlg_pg_services
from dicogis.ui.dialogs.dlg_pg_services import (
    PgServicesDialog,
    pg_service_editor_available,
)
from dicogis.ui.wdg_tab_database import TabDatabaseServer


# #############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture
def pg_service_file(tmp_path, monkeypatch) -> Path:
    """A pg_service.conf with one service, used instead of the user's."""
    conf_path = tmp_path / "pg_service.conf"
    conf_path.write_text(
        "[first]\nhost=localhost\nport=5432\ndbname=gis\n", encoding="UTF-8"
    )
    monkeypatch.setenv("PGSERVICEFILE", str(conf_path))
    return conf_path


# #############################################################################
# ########## Tests ##################
# ##################################


@pytest.mark.parametrize(
    ("qt_api", "qgis_importable", "expected"),
    [
        ("qgis", True, True),
        ("pyqt6", False, True),
        # the editor would take its widgets from qgis.PyQt, next to PyQt6
        ("pyqt6", True, False),
    ],
)
def test_editor_available_with_a_single_qt_binding(
    monkeypatch, qt_api, qgis_importable, expected
):
    monkeypatch.setattr(dlg_pg_services, "QT_API", qt_api)
    monkeypatch.setattr(
        dlg_pg_services,
        "find_spec",
        lambda name: object() if qgis_importable else None,
    )

    assert pg_service_editor_available() is expected


def test_editor_button_disabled_when_unavailable(qtbot, pg_service_file, monkeypatch):
    monkeypatch.setattr(
        "dicogis.ui.wdg_tab_database.pg_service_editor_available", lambda: False
    )
    tab = TabDatabaseServer()
    qtbot.addWidget(tab)

    assert tab.btn_edit_services.isEnabled() is False
    # a disabled button can't take the focus: its reason is visible text
    assert tab.lbl_edit_services_hint.isHidden() is False
    assert str(pg_service_file) in tab.lbl_edit_services_hint.text()


def test_editor_dialog_edits_the_services_file(qtbot, pg_service_file):
    dialog = PgServicesDialog()
    qtbot.addWidget(dialog)

    services_list = dialog.wdg_pg_services.lstServices
    assert [services_list.item(row).text() for row in range(services_list.count())] == [
        "first"
    ]


def test_services_listed_again_after_editing(qtbot, pg_service_file, monkeypatch):
    """The editor writes to pg_service.conf as it goes: the tab lists the services
    again when it closes, keeping the selected one."""
    tab = TabDatabaseServer()
    qtbot.addWidget(tab)
    tab.set_selected_pg_service("first")

    def _edit(dialog) -> int:
        pgserviceparser.write_service(
            service_name="second",
            settings={"host": "db.example", "dbname": "other"},
            create_if_not_found=True,
        )
        return 0

    monkeypatch.setattr(PgServicesDialog, "exec", _edit)
    tab.edit_services()

    assert tab.pg_services_names == ["first", "second"]
    assert tab.get_selected_pg_service() == "first"


def test_excluded_schemas_typed(qtbot, pg_service_file):
    tab = TabDatabaseServer()
    qtbot.addWidget(tab)

    tab.set_excluded_schemas(" tiger, topology ")

    assert tab.get_excluded_schemas() == "tiger, topology"
    assert tab.imposed_settings() == frozenset()


def test_excluded_schemas_imposed_by_the_environment(
    qtbot, pg_service_file, monkeypatch
):
    monkeypatch.setenv("DICOGIS_POSTGRES_EXCLUDED_SCHEMAS", "tiger")
    tab = TabDatabaseServer()
    qtbot.addWidget(tab)

    # options.ini doesn't override it
    tab.set_excluded_schemas("topology")

    assert tab.get_excluded_schemas() == "tiger"
    assert tab.lne_pg_excluded_schemas.isReadOnly()
    assert "DICOGIS_POSTGRES_EXCLUDED_SCHEMAS" in tab.lbl_pg_excluded_schemas.text()
    assert tab.imposed_settings() == {"excluded_schemas"}
