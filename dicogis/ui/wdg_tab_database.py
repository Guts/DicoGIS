#! python3  # noqa: E265


"""
Name:         TabDatabase
Purpose:      Tab containing database widgets in DicoGIS Notebook.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from pathlib import Path

# 3rd party
import pgserviceparser

# project
from dicogis.constants import PG_EXCLUDED_SCHEMAS_ENV_VAR
from dicogis.ui.dialogs.dlg_pg_services import (
    PgServicesDialog,
    pg_service_editor_available,
)
from dicogis.ui.form_errors import FormErrorsMixin
from dicogis.ui.imposed_settings import get_env_value, mark_imposed
from dicogis.ui.qt_compat import uic
from dicogis.ui.qt_compat.QtWidgets import QWidget
from dicogis.ui.themed_icons import apply_icons
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################

# LOG
logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Classes ###############
# ##################################


class TabDatabaseServer(FormErrorsMixin, QWidget):
    """Tab form for server database connections.

    Args:
        QWidget: inherited Qt widget
    """

    def __init__(
        self,
        parent: QWidget | None = None,
    ):
        """UI tab for databases initialization.

        Args:
            parent: Qt parent widget
        """
        super().__init__(parent)
        uic.loadUi(
            Utilities().resolve_internal_path(
                internal_path=Path("ui/wdg_tab_database.ui")
            ),
            self,
        )
        apply_icons(self)

        self.pg_services_names: list[str] = []
        self.refresh_services()

        # the schemas ignored can be imposed by the environment, like the settings
        self.excluded_schemas_env_var: str | None = None
        if (env_value := get_env_value(PG_EXCLUDED_SCHEMAS_ENV_VAR)) is not None:
            self.excluded_schemas_env_var = PG_EXCLUDED_SCHEMAS_ENV_VAR
            self.lne_pg_excluded_schemas.setText(env_value)

        self.btn_edit_services.setEnabled(pg_service_editor_available())
        # a disabled button can't take the focus: its reason must be visible text
        self.lbl_edit_services_hint.setVisible(not pg_service_editor_available())
        self.btn_edit_services.clicked.connect(self.edit_services)

        self.retranslate_ui()
        self.clear_form_error_on_edit()

    def refresh_services(self) -> None:
        """List the services of pg_service.conf, keeping the selected one if it's
        still there."""
        selected_service = self.get_selected_pg_service()
        try:
            self.pg_services_names = pgserviceparser.service_names()
        except pgserviceparser.ServiceFileNotFound as err:
            logger.info(f"Unable to find the pg_service.conf file: {err}")
            self.pg_services_names = []

        self.cbb_pg_services.clear()
        self.cbb_pg_services.addItems(self.pg_services_names)
        self.set_selected_pg_service(selected_service)

    def edit_services(self) -> None:
        """Open the editor of the services, then list them again: the editor
        writes its changes to pg_service.conf as it goes."""
        PgServicesDialog(self).exec()
        self.refresh_services()

    # -- Accessors used by OptionsManager -------------------------------------------

    def get_selected_pg_service(self) -> str:
        """Return the currently selected PG service name."""
        return self.cbb_pg_services.currentText()

    def set_selected_pg_service(self, service_name: str) -> None:
        """Select a PG service by name if it exists in the combobox."""
        if service_name in self.pg_services_names:
            self.cbb_pg_services.setCurrentText(service_name)

    def get_views_enabled(self) -> bool:
        """Return whether PostGIS views are enabled."""
        return self.cbx_pg_views.isChecked()

    def set_views_enabled(self, value: bool) -> None:
        """Set whether PostGIS views are enabled."""
        self.cbx_pg_views.setChecked(bool(value))

    def get_excluded_schemas(self) -> str:
        """Return the schemas whose tables are ignored, as typed: separated by commas
        or spaces."""
        return self.lne_pg_excluded_schemas.text().strip()

    def set_excluded_schemas(self, value: str) -> None:
        """Set the schemas whose tables are ignored, unless imposed by the
        environment.

        Args:
            value: schemas names, separated by commas or spaces
        """
        if self.excluded_schemas_env_var is None:
            self.lne_pg_excluded_schemas.setText(value.strip())

    def imposed_settings(self) -> frozenset[str]:
        """Settings of the tab imposed by an environment variable: not to be saved.

        Returns:
            keys of the settings, as in options.ini
        """
        return frozenset(
            {"excluded_schemas"} if self.excluded_schemas_env_var else set()
        )

    def retranslate_ui(self) -> None:
        """Update widgets texts for the currently active language."""
        self.grp_service_picker.setTitle(self.tr("PostgreSQL connection"))
        self.cbx_pg_views.setText(self.tr("Include views"))
        self.btn_edit_services.setText(self.tr("&Manage services…"))
        self.btn_edit_services.setToolTip(
            self.tr("Create, change or remove the services of {path}").format(
                path=pgserviceparser.conf_path()
            )
        )
        self.lbl_edit_services_hint.setText(
            self.tr(
                "The services editor can't run outside QGIS next to the QGIS Python "
                "bindings: edit {path} directly."
            ).format(path=pgserviceparser.conf_path())
        )
        self.lbl_pg_services.setText(self.tr("PG &service:"))
        self.lbl_pg_excluded_schemas.setText(self.tr("&Ignored schemas:"))
        if self.excluded_schemas_env_var is not None:
            mark_imposed(
                self.lne_pg_excluded_schemas,
                self.lbl_pg_excluded_schemas,
                self.excluded_schemas_env_var,
            )


# #############################################################################
# ##### Stand alone program ########
# ##################################

if __name__ == "__main__":
    """To test"""
    import sys

    from dicogis.ui.qt_compat.QtWidgets import QApplication

    logging.basicConfig(level=logging.DEBUG)

    app = QApplication(sys.argv)
    widget = TabDatabaseServer()
    widget.show()
    sys.exit(app.exec())
