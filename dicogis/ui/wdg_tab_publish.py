#! python3  # noqa: E265


"""
:Name: TabPublish
:Purpose: Tab to publish previously exported metadata to a catalog (uData or
    GeoNetwork), from DicoGIS Notebook.
:Author: Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from pathlib import Path

# project
from dicogis.constants import GeonetworkUpdateModes, PublishTargets
from dicogis.publishing.report import PublishReport
from dicogis.ui.form_errors import FormErrorsMixin
from dicogis.ui.imposed_settings import (
    get_env_value,
    mark_imposed,
    set_widget_value,
)
from dicogis.ui.locale_format import format_number
from dicogis.ui.qt_compat import uic
from dicogis.ui.qt_compat.QtCore import QRegularExpression
from dicogis.ui.qt_compat.QtGui import QRegularExpressionValidator
from dicogis.ui.qt_compat.QtWidgets import QCheckBox, QFileDialog, QLineEdit, QWidget
from dicogis.ui.themed_icons import apply_icons, themed_icon
from dicogis.utils.check_path import check_path
from dicogis.utils.qgis_runtime import qgis_application_is_running
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# publication setting (key of get_publish_options()) -> widget holding it, environment
# variable giving it, default value. A variable set imposes its value, see
# dicogis.ui.imposed_settings. The API key and the password are never saved.
PUBLISH_SETTINGS: dict[str, tuple[str, str, str]] = {
    "input_folder": ("lne_input_folder", "DICOGIS_PUBLISH_INPUT_FOLDER", ""),
    "publish_target": (
        "cbb_publish_target",
        "DICOGIS_PUBLISH_TARGET",
        PublishTargets.udata.value,
    ),
    "udata_api_url_base": (
        "lne_udata_api_url_base",
        "DICOGIS_UDATA_API_URL_BASE",
        "https://demo.data.gouv.fr/api/",
    ),
    "udata_api_version": ("lne_udata_api_version", "DICOGIS_UDATA_API_VERSION", "1"),
    "udata_api_key": ("lne_udata_api_key", "DICOGIS_UDATA_API_KEY", ""),
    "udata_organization_id": (
        "lne_udata_organization_id",
        "DICOGIS_UDATA_ORGANIZATION_ID",
        "",
    ),
    "geonetwork_url_base": (
        "lne_geonetwork_url_base",
        "DICOGIS_GEONETWORK_URL_BASE",
        "",
    ),
    "geonetwork_portal": ("lne_geonetwork_portal", "DICOGIS_GEONETWORK_PORTAL", "srv"),
    "geonetwork_username": (
        "lne_geonetwork_username",
        "DICOGIS_GEONETWORK_USERNAME",
        "",
    ),
    "geonetwork_password": (
        "lne_geonetwork_password",
        "DICOGIS_GEONETWORK_PASSWORD",
        "",
    ),
    "geonetwork_authcfg": ("lne_geonetwork_authcfg", "DICOGIS_GEONETWORK_AUTHCFG", ""),
    "geonetwork_group": ("lne_geonetwork_group", "DICOGIS_GEONETWORK_GROUP", ""),
    "geonetwork_categories": (
        "lne_geonetwork_categories",
        "DICOGIS_GEONETWORK_CATEGORIES",
        "",
    ),
    "geonetwork_update_mode": (
        "cbb_geonetwork_update_mode",
        "DICOGIS_GEONETWORK_UPDATE_MODE",
        GeonetworkUpdateModes.overwrite.value,
    ),
    "geonetwork_publish_to_all": (
        "cbx_geonetwork_publish_to_all",
        "DICOGIS_GEONETWORK_PUBLISH_TO_ALL",
        "False",
    ),
    "geonetwork_reject_if_invalid": (
        "cbx_geonetwork_reject_if_invalid",
        "DICOGIS_GEONETWORK_REJECT_IF_INVALID",
        "False",
    ),
}

# ##############################################################################
# ########## Classes ###############
# ##################################


class TabPublish(FormErrorsMixin, QWidget):
    """Tab form to publish DicoGIS metadata files to a catalog.

    Args:
        QWidget: inherited Qt widget
    """

    def __init__(
        self,
        parent: QWidget | None = None,
    ):
        """Initializes UI tab for the publication.

        Args:
            parent: Qt parent widget
        """
        super().__init__(parent)
        uic.loadUi(
            Utilities().resolve_internal_path(
                internal_path=Path("ui/wdg_tab_publish.ui")
            ),
            self,
        )
        apply_icons(self)

        self.btn_browse_input_folder.clicked.connect(self.on_browse_input_folder)

        for target in PublishTargets:
            self.cbb_publish_target.addItem(target.value, target.value)
        # pages of stk_publish_target are in the same order as PublishTargets
        self.cbb_publish_target.currentIndexChanged.connect(
            self.stk_publish_target.setCurrentIndex
        )
        for update_mode in GeonetworkUpdateModes:
            self.cbb_geonetwork_update_mode.addItem(
                update_mode.value, update_mode.value
            )
        # GeoNetwork identifies a group by a number
        self.lne_geonetwork_group.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"\d*"), self)
        )

        # setting -> environment variable imposing it
        self._imposed: dict[str, str] = {}
        for key, (widget_name, env_var, default) in PUBLISH_SETTINGS.items():
            if (env_value := get_env_value(env_var)) is not None:
                self._imposed[key] = env_var
                set_widget_value(getattr(self, widget_name), env_value)
            else:
                set_widget_value(getattr(self, widget_name), default)
        self.stk_publish_target.setCurrentIndex(self.cbb_publish_target.currentIndex())
        self.btn_browse_input_folder.setEnabled("input_folder" not in self._imposed)

        self._init_geonetwork_fields()
        self.retranslate_ui()
        self.clear_form_error_on_edit()

    def _init_geonetwork_fields(self) -> None:
        """Show the GeoNetwork fields that make sense where DicoGIS runs."""
        # an authentication configuration only exists within QGIS
        in_qgis = qgis_application_is_running()
        self.lbl_geonetwork_authcfg.setVisible(in_qgis)
        self.lne_geonetwork_authcfg.setVisible(in_qgis)
        self.auth_config_select: QWidget | None = None
        if in_qgis:
            self._use_qgis_auth_config_select()

        # the secrets typed can be shown, to check them; not the ones imposed by
        # the environment, never shown
        for button, line_edit, key in (
            (self.btn_show_udata_api_key, self.lne_udata_api_key, "udata_api_key"),
            (
                self.btn_show_geonetwork_password,
                self.lne_geonetwork_password,
                "geonetwork_password",
            ),
        ):
            button.toggled.connect(
                lambda shown, line_edit=line_edit, button=button: self._show_secret(
                    line_edit, button, shown
                )
            )
            button.setEnabled(key not in self._imposed)

    def _use_qgis_auth_config_select(self) -> None:
        """Pick the authentication configuration in the selector of QGIS rather
        than typing its identifier. The field stays, hidden, holding the identifier
        for the rest of the tab and options.ini."""
        # needs QGIS: can't be imported any earlier, nor from dicogis.ui
        from dicogis.publishing.qgis_auth_select import create_auth_config_select

        selector = create_auth_config_select(self)
        selector.setObjectName("wdg_geonetwork_authcfg")
        selector.setConfigId(self.lne_geonetwork_authcfg.text())
        selector.selectedConfigIdChanged.connect(self.lne_geonetwork_authcfg.setText)

        def _select(config_id: str) -> None:
            """Follow an identifier set in the field, from options.ini..."""
            if config_id != selector.configId():
                selector.setConfigId(config_id)

        self.lne_geonetwork_authcfg.textChanged.connect(_select)
        self.geonetwork_connection_layout.replaceWidget(
            self.lne_geonetwork_authcfg, selector
        )
        self.lne_geonetwork_authcfg.setVisible(False)
        self.lbl_geonetwork_authcfg.setBuddy(selector)
        self.auth_config_select = selector

    def _show_secret(self, line_edit: QWidget, button: QWidget, shown: bool) -> None:
        """Show or hide a secret typed in a field.

        Args:
            line_edit: field of the secret
            button: button showing it
            shown: whether to show it
        """
        line_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password
        )
        button.setText(self.tr("Hide") if shown else self.tr("Show"))
        button.setIcon(themed_icon("eye-off" if shown else "eye"))

    def on_browse_input_folder(self) -> Path | None:
        """Browse and insert the path of the folder containing metadata files.

        Returns:
            selected folder path or None if something went wrong
        """
        initial_folder = Path(self.lne_input_folder.text() or Path().home())
        try:
            check_path(
                input_path=initial_folder,
                must_be_a_folder=True,
                must_be_a_file=False,
                must_exists=True,
            )
        except Exception as err:
            logger.info(
                f"Initial publish folder ({initial_folder}) is not a valid existing "
                f"folder. Fallback to user's home. Trace: {err}"
            )
            initial_folder = Path().home()

        foldername = QFileDialog.getExistingDirectory(
            self,
            self.tr("Pick the folder containing the metadata"),
            str(initial_folder),
        )

        if not foldername:
            return None

        self.lne_input_folder.setText(foldername)
        self.clear_form_error()
        return Path(foldername)

    def clear_report(self) -> None:
        """Reset the publication report (summary + details table)."""
        self.lbl_publish_summary.setText("")
        self.wdg_publish_errors.tbw_content.setRowCount(0)

    def show_report(self, report: PublishReport) -> None:
        """Display the report of a publication in the tab.

        Args:
            report: outcome of the publication run.
        """
        summary = self.tr(
            "{published} published - {ignored} ignored - {failed} failed"
        ).format(
            published=format_number(report.published),
            ignored=format_number(report.ignored),
            failed=format_number(report.failed),
        )
        if report.up_to_date:
            summary += " - " + self.tr("{up_to_date} already complete").format(
                up_to_date=format_number(report.up_to_date)
            )
        self.lbl_publish_summary.setText(summary)
        for file_name, added_fields in report.added_fields.items():
            self.wdg_publish_errors.add_row(
                file_name,
                self.tr("Added: {fields}").format(fields=", ".join(added_fields)),
            )
        for error_message in report.errors:
            self.wdg_publish_errors.add_row("", error_message)

    # -- Accessors used by the main window / OptionsManager --------------------------

    def get_publish_target(self) -> PublishTargets:
        """Return the kind of catalog to publish to."""
        return PublishTargets(self.cbb_publish_target.currentData())

    def set_publish_target(self, target: str) -> None:
        """Select the kind of catalog to publish to, unknown ones being ignored.

        Args:
            target: value of PublishTargets
        """
        if "publish_target" in self._imposed:
            return
        index = self.cbb_publish_target.findData(target.strip().lower())
        if index < 0:
            logger.warning(f"Unsupported publication target: '{target}'.")
            return
        self.cbb_publish_target.setCurrentIndex(index)
        self.stk_publish_target.setCurrentIndex(index)

    def get_input_folder(self) -> str:
        """Return the currently entered metadata folder path."""
        return self.lne_input_folder.text()

    def set_input_folder(self, folder_path: str) -> None:
        """Set the metadata folder path, unless imposed by the environment."""
        if "input_folder" in self._imposed:
            return
        self.lne_input_folder.setText(folder_path)

    def imposed_settings(self) -> frozenset[str]:
        """Publication settings imposed by an environment variable: not to be saved.

        Returns:
            keys of the settings, as in get_publish_options()
        """
        return frozenset(self._imposed)

    def get_udata_api_key(self) -> str:
        """Return the currently entered uData API key."""
        return self.lne_udata_api_key.text()

    def get_udata_api_url_base(self) -> str:
        """Return the currently entered uData API base URL."""
        return self.lne_udata_api_url_base.text()

    def get_udata_api_version(self) -> str:
        """Return the currently entered uData API version."""
        return self.lne_udata_api_version.text()

    def get_udata_organization_id(self) -> str | None:
        """Return the currently entered uData organization ID, or None if empty."""
        return self.lne_udata_organization_id.text() or None

    def get_geonetwork_url_base(self) -> str:
        """Return the currently entered GeoNetwork URL."""
        return self.lne_geonetwork_url_base.text().strip()

    def get_geonetwork_portal(self) -> str:
        """Return the currently entered GeoNetwork portal, `srv` if empty."""
        return self.lne_geonetwork_portal.text().strip() or "srv"

    def get_geonetwork_username(self) -> str:
        """Return the currently entered GeoNetwork username."""
        return self.lne_geonetwork_username.text().strip()

    def get_geonetwork_password(self) -> str:
        """Return the currently entered GeoNetwork password."""
        return self.lne_geonetwork_password.text()

    def get_geonetwork_authcfg(self) -> str | None:
        """Return the identifier of the QGIS authentication configuration to use.

        Returns:
            identifier, or None if empty or outside QGIS, where it means nothing
        """
        if not qgis_application_is_running():
            return None
        return self.lne_geonetwork_authcfg.text().strip() or None

    def get_geonetwork_group(self) -> str:
        """Return the currently entered GeoNetwork group identifier."""
        return self.lne_geonetwork_group.text().strip()

    def get_geonetwork_categories(self) -> list[str]:
        """Return the currently entered GeoNetwork category identifiers."""
        return [
            category.strip()
            for category in self.lne_geonetwork_categories.text().split(",")
            if category.strip()
        ]

    def get_geonetwork_update_mode(self) -> GeonetworkUpdateModes:
        """Return what to do with a record the catalog already has."""
        return GeonetworkUpdateModes(self.cbb_geonetwork_update_mode.currentData())

    def _set_geonetwork_update_mode(self, update_mode: str) -> None:
        """Select what to do with a record the catalog already has, unknown values
        being ignored.

        Args:
            update_mode: value of GeonetworkUpdateModes
        """
        index = self.cbb_geonetwork_update_mode.findData(update_mode.strip().lower())
        if index < 0:
            logger.warning(f"Unsupported GeoNetwork update mode: '{update_mode}'.")
            return
        self.cbb_geonetwork_update_mode.setCurrentIndex(index)

    def get_publish_options(self) -> dict:
        """Return publish options as a dict. The API key and the password are not
        included: they are not persisted to options.ini for security reasons. The
        identifier of an authentication configuration is only a reference.
        """
        return {
            "input_folder": self.get_input_folder(),
            "publish_target": self.get_publish_target().value,
            "udata_api_url_base": self.get_udata_api_url_base(),
            "udata_api_version": self.get_udata_api_version(),
            "udata_organization_id": self.get_udata_organization_id() or "",
            "geonetwork_url_base": self.get_geonetwork_url_base(),
            "geonetwork_portal": self.get_geonetwork_portal(),
            "geonetwork_username": self.get_geonetwork_username(),
            "geonetwork_authcfg": self.lne_geonetwork_authcfg.text().strip(),
            "geonetwork_group": self.get_geonetwork_group(),
            "geonetwork_categories": ",".join(self.get_geonetwork_categories()),
            "geonetwork_update_mode": self.get_geonetwork_update_mode().value,
            "geonetwork_publish_to_all": self.cbx_geonetwork_publish_to_all.isChecked(),
            "geonetwork_reject_if_invalid": (
                self.cbx_geonetwork_reject_if_invalid.isChecked()
            ),
        }

    def set_publish_options(self, values: dict) -> None:
        """Apply publish options from options.ini. Empty values and the settings
        imposed by an environment variable are left as they are.

        Args:
            values: setting -> value, keys as in get_publish_options()
        """
        for key, value in values.items():
            if key not in PUBLISH_SETTINGS or key in self._imposed:
                continue
            widget = getattr(self, PUBLISH_SETTINGS[key][0])
            if key == "publish_target":
                if value:
                    self.set_publish_target(value)
            elif key == "geonetwork_update_mode":
                if value:
                    self._set_geonetwork_update_mode(value)
            elif isinstance(widget, QCheckBox) or value:
                set_widget_value(widget, value)

    def retranslate_ui(self) -> None:
        """Update widgets texts for the currently active language."""
        self.grp_source.setTitle(self.tr("Metadata source"))
        self.lbl_publish_target.setText(self.tr("&Catalog type:"))
        self.cbb_publish_target.setItemText(
            self.cbb_publish_target.findData(PublishTargets.udata.value),
            self.tr("uData (JSON files for uData)"),
        )
        self.cbb_publish_target.setItemText(
            self.cbb_publish_target.findData(PublishTargets.geonetwork.value),
            self.tr("GeoNetwork (ISO 19139 XML files)"),
        )
        self.lbl_input_folder.setText(self.tr("&Metadata folder:"))
        self.btn_browse_input_folder.setText(self.tr("&Browse"))
        self.grp_udata.setTitle(self.tr("uData catalog"))
        self.lbl_udata_api_url_base.setText(self.tr("API URL:"))
        self.lbl_udata_api_version.setText(self.tr("API version:"))
        self.lbl_udata_api_key.setText(self.tr("API key:"))
        self.lbl_udata_organization_id.setText(self.tr("Organization ID (optional):"))
        self.grp_geonetwork_connection.setTitle(self.tr("GeoNetwork connection"))
        self.lbl_geonetwork_url_base.setText(self.tr("URL:"))
        self.lne_geonetwork_url_base.setPlaceholderText(
            "https://catalogue.example/geonetwork"
        )
        self.lbl_geonetwork_portal.setText(self.tr("Portal:"))
        self.lbl_geonetwork_username.setText(self.tr("Username:"))
        self.lbl_geonetwork_password.setText(self.tr("Password:"))
        self.lbl_geonetwork_authcfg.setText(self.tr("QGIS authentication ID:"))
        self.grp_geonetwork_destination.setTitle(self.tr("Destination"))
        self.lbl_geonetwork_group.setText(self.tr("Group ID:"))
        # placeholders are examples only: they vanish once typing, in a low contrast
        self.lne_geonetwork_group.setPlaceholderText(self.tr("e.g. 2"))
        self.lbl_geonetwork_categories.setText(
            self.tr("Category IDs (optional, comma separated):")
        )
        self.lne_geonetwork_categories.setPlaceholderText(self.tr("e.g. 2, 5"))
        self.grp_geonetwork_records.setTitle(self.tr("Records"))
        self.lbl_geonetwork_update_mode.setText(self.tr("Already in the catalog:"))
        self.cbb_geonetwork_update_mode.setItemText(
            self.cbb_geonetwork_update_mode.findData(
                GeonetworkUpdateModes.overwrite.value
            ),
            self.tr("Overwrite them"),
        )
        self.cbb_geonetwork_update_mode.setItemText(
            self.cbb_geonetwork_update_mode.findData(
                GeonetworkUpdateModes.complete.value
            ),
            self.tr("Only fill their empty fields"),
        )
        self.cbx_geonetwork_publish_to_all.setText(
            self.tr("Make the records visible to everyone")
        )
        self.cbx_geonetwork_reject_if_invalid.setText(
            self.tr("Reject the records invalid against the schema")
        )
        self.grp_report.setTitle(self.tr("Publication report"))
        self.wdg_publish_errors.tbw_content.setAccessibleName(
            self.tr("Details of the publication report")
        )
        self.wdg_publish_errors.tbw_content.setHorizontalHeaderLabels(
            [
                self.tr("File"),
                self.tr("Detail"),
            ]
        )
        for button, line_edit, secret in (
            (self.btn_show_udata_api_key, self.lne_udata_api_key, self.tr("API key")),
            (
                self.btn_show_geonetwork_password,
                self.lne_geonetwork_password,
                self.tr("password"),
            ),
        ):
            shown = line_edit.echoMode() == QLineEdit.EchoMode.Normal
            button.setText(self.tr("Hide") if shown else self.tr("Show"))
            # two Show buttons can be on screen: tell what each one shows
            button.setAccessibleName(self.tr("Show the {secret}").format(secret=secret))
        self._mark_imposed_settings()

    def _mark_imposed_settings(self) -> None:
        """Lock the settings imposed by an environment variable and tell it in their
        label."""
        for key, env_var in self._imposed.items():
            widget = getattr(self, PUBLISH_SETTINGS[key][0])
            # field labels are named after their field (lbl_<x> for lne_<x>...),
            # but the publication target's one
            label_name = (
                "lbl_publish_target"
                if key == "publish_target"
                else f"lbl_{widget.objectName().split('_', 1)[1]}"
            )
            mark_imposed(
                widget,
                None if isinstance(widget, QCheckBox) else getattr(self, label_name),
                env_var,
            )
            if key == "geonetwork_authcfg" and self.auth_config_select is not None:
                self.auth_config_select.setEnabled(False)


# #############################################################################
# ##### Stand alone program ########
# ##################################

if __name__ == "__main__":
    """To test"""
    import sys

    from dicogis.ui.qt_compat.QtWidgets import QApplication

    app = QApplication(sys.argv)
    widget = TabPublish()
    widget.show()
    sys.exit(app.exec())
