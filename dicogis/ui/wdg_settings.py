#! python3  # noqa: E265


"""
Name:         SettingsWidget
Purpose:      Settings of DicoGIS, shown in the settings dialog (and later in the
              DicoGIS page of the QGIS options).

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from os import environ, getenv
from pathlib import Path

# project
from dicogis.__about__ import __uri_homepage__
from dicogis.constants import ISO_TOPIC_CATEGORIES
from dicogis.ui.qt_compat import uic
from dicogis.ui.qt_compat.QtCore import QUrl
from dicogis.ui.qt_compat.QtGui import QDesktopServices
from dicogis.ui.qt_compat.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLineEdit,
    QSpinBox,
    QStyleFactory,
    QWidget,
)
from dicogis.utils.str2bool import str2bool
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# setting (options.ini key, in the [basics] section) -> widget holding it, environment
# variable giving it, default value written like the variable's. A variable set in
# the environment imposes its value: the widget shows it, locked, and it's not saved.
SETTINGS: dict[str, tuple[str, str, str]] = {
    "notification_sound": (
        "cbx_end_process_notification_sound",
        "DICOGIS_ENABLE_NOTIFICATION_SOUND",
        "True",
    ),
    "debug": ("cbx_debug", "DICOGIS_DEBUG", "False"),
    "quick_fail": ("cbx_quick_fail", "DICOGIS_QUICK_FAIL", "False"),
    "listing_parallel_scan": (
        "cbx_parallel_scan",
        "DICOGIS_LISTING_PARALLEL_SCAN",
        "False",
    ),
    "listing_max_workers": ("sbx_max_workers", "DICOGIS_LISTING_MAX_WORKERS", "0"),
    # off by default, unlike the command line: the main window has an Open button
    "open_output": ("cbx_open_output", "DICOGIS_OPEN_OUTPUT", "False"),
    "export_prettify_size": (
        "cbx_export_size_prettify",
        "DICOGIS_EXPORT_SIZE_PRETTIFY",
        "True",
    ),
    "export_raw_path": ("cbx_export_raw_path", "DICOGIS_EXPORT_RAW_PATH", "False"),
    "iso_contact_email": ("lne_iso_contact_email", "DICOGIS_ISO_CONTACT_EMAIL", ""),
    "iso_contact_organisation": (
        "lne_iso_contact_organisation",
        "DICOGIS_ISO_CONTACT_ORGANISATION",
        "",
    ),
    "iso_topic_category": (
        "cbb_iso_topic_category",
        "DICOGIS_ISO_TOPIC_CATEGORY",
        "",
    ),
    "iso_include_original_path": (
        "cbx_iso_include_original_path",
        "DICOGIS_ISO_INCLUDE_ORIGINAL_PATH",
        "False",
    ),
    "publish_timeout": ("sbx_publish_timeout", "DICOGIS_PUBLISH_TIMEOUT", "30"),
}

# environment variable picking the interface style, saved in the [ui] section
UI_STYLE_ENV_VAR = "DICOGIS_UI_STYLE"

# words in the name of a variable holding a secret, never shown
SECRET_ENV_VAR_WORDS: tuple[str, ...] = ("KEY", "PASSWORD", "SECRET", "TOKEN")

# ##############################################################################
# ########## Classes ###############
# ##################################


class SettingsWidget(QWidget):
    """Form of the end-user settings, shown by the settings dialog."""

    def __init__(
        self,
        parent: QWidget | None = None,
    ):
        """Initializes the form of the end-user options.

        Args:
            parent: Qt parent widget
        """
        super().__init__(parent)
        uic.loadUi(
            Utilities().resolve_internal_path(internal_path=Path("ui/wdg_settings.ui")),
            self,
        )

        # setting -> value of the environment variable imposing it
        self._imposed: dict[str, str] = {}

        self.cbb_iso_topic_category.addItem("", "")
        for topic_category in ISO_TOPIC_CATEGORIES:
            self.cbb_iso_topic_category.addItem(topic_category, topic_category)

        self._init_interface_options()
        self._init_settings()
        self._init_env_vars()

        self.cbx_debug.toggled.connect(self.apply_debug_logging)
        self.cbx_parallel_scan.toggled.connect(self._update_dependent_widgets)
        self._update_dependent_widgets()

        self.retranslate_ui()

    def _init_interface_options(self) -> None:
        """Populate and wire the interface style combobox."""
        self.cbb_ui_style.addItems(QStyleFactory.keys())
        current_style = getenv(UI_STYLE_ENV_VAR) or self.style().objectName()
        style_idx = self.cbb_ui_style.findText(current_style)
        if style_idx < 0:
            style_idx = next(
                (
                    i
                    for i in range(self.cbb_ui_style.count())
                    if self.cbb_ui_style.itemText(i).lower() == current_style.lower()
                ),
                -1,
            )
        if style_idx >= 0:
            self.cbb_ui_style.setCurrentIndex(style_idx)
        if getenv(UI_STYLE_ENV_VAR):
            self._imposed["style"] = getenv(UI_STYLE_ENV_VAR)
        self.cbb_ui_style.currentTextChanged.connect(self.apply_ui_style)

    def _init_settings(self) -> None:
        """Set every setting to its default value, or to the value of its
        environment variable, which then imposes it."""
        for key, (widget_name, env_var, default) in SETTINGS.items():
            env_value = getenv(env_var)
            if env_value is not None and env_value.strip():
                self._imposed[key] = env_value
                self._set_widget_value(getattr(self, widget_name), env_value)
            else:
                self._set_widget_value(getattr(self, widget_name), default)

    def _init_env_vars(self) -> None:
        """List the DicoGIS environment variables and link to their documentation."""
        self.btn_doc_env_vars.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(
                    f"{__uri_homepage__}usage/settings.html#using-environment-variables"
                )
            )
        )

        for var_name, var_value in sorted(environ.items()):
            if not var_name.startswith("DICOGIS_"):
                continue
            if any(word in var_name for word in SECRET_ENV_VAR_WORDS):
                var_value = "********"
            logger.debug(f"{var_name}={var_value}")
            self.wdg_env_vars.add_row(var_name, var_value)
        self.wdg_env_vars.tbw_content.resizeColumnToContents(0)

    # -- Values of the widgets -------------------------------------------------------

    @staticmethod
    def _set_widget_value(widget: QWidget, value: str | bool | int | float) -> None:
        """Show a value in a widget, whatever its kind.

        Args:
            widget: widget holding a setting
            value: value, as read from the environment or options.ini, or typed
        """
        if isinstance(widget, QCheckBox):
            widget.setChecked(bool(str2bool(value)))
        elif isinstance(widget, QSpinBox):
            try:
                widget.setValue(int(float(value)))
            except (TypeError, ValueError):
                logger.warning(f"Invalid value for {widget.objectName()}: '{value}'.")
        elif isinstance(widget, QComboBox):
            index = widget.findData(str(value).strip())
            if index < 0:
                logger.warning(f"Invalid value for {widget.objectName()}: '{value}'.")
                index = 0
            widget.setCurrentIndex(index)
        elif isinstance(widget, QLineEdit):
            widget.setText(str(value).strip())

    @staticmethod
    def _get_widget_value(widget: QWidget) -> bool | int | str:
        """Read the value of a setting from its widget.

        Args:
            widget: widget holding a setting

        Returns:
            value of the setting
        """
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        if isinstance(widget, QSpinBox):
            return widget.value()
        if isinstance(widget, QComboBox):
            return widget.currentData()
        return widget.text().strip()

    def _update_dependent_widgets(self) -> None:
        """Enable the number of parallel workers only along the parallel scan."""
        self.sbx_max_workers.setEnabled(
            self.cbx_parallel_scan.isChecked()
            and "listing_max_workers" not in self._imposed
        )

    def _mark_imposed_settings(self) -> None:
        """Lock the settings imposed by an environment variable and tell it in their
        label, not only in a tooltip."""
        for key, env_value in self._imposed.items():
            if key == "style":
                widget, label, env_var = (
                    self.cbb_ui_style,
                    self.lbl_ui_style,
                    UI_STYLE_ENV_VAR,
                )
            else:
                widget_name, env_var, _ = SETTINGS[key]
                widget = getattr(self, widget_name)
                # field labels are named after their field (lbl_<x> for lne_<x>...)
                label = (
                    widget
                    if isinstance(widget, QCheckBox)
                    else getattr(self, f"lbl_{widget_name.split('_', 1)[1]}")
                )
            widget.setEnabled(False)
            widget.setToolTip(
                self.tr("Set by the environment variable {variable}={value}").format(
                    variable=env_var, value=env_value
                )
            )
            label.setText(
                self.tr("{label} (set by {variable})").format(
                    label=label.text().rstrip(" :"), variable=env_var
                )
            )

    # -- Live-apply handlers ---------------------------------------------------------

    def apply_ui_style(self, style_name: str) -> None:
        """Apply the selected Qt style immediately to the running application.

        Args:
            style_name: name of a Qt style, as listed by QStyleFactory.keys().
        """
        if app := QApplication.instance():
            app.setStyle(style_name)

    def apply_debug_logging(self, enabled: bool) -> None:
        """Toggle root logger verbosity immediately.

        Args:
            enabled: whether debug (verbose) logging should be enabled.
        """
        level = logging.DEBUG if enabled else logging.INFO
        root_logger = logging.getLogger()
        root_logger.setLevel(level)
        for handler in root_logger.handlers:
            handler.setLevel(level)

    # -- Accessors used by OptionsManager and the main window ------------------------

    def imposed_settings(self) -> frozenset[str]:
        """Settings imposed by an environment variable: not to be saved.

        Returns:
            keys of the settings, `style` for the interface style
        """
        return frozenset(self._imposed)

    def get_settings(self) -> dict[str, bool | int | str]:
        """Return the settings, as shown.

        Returns:
            setting -> value
        """
        return {
            key: self._get_widget_value(getattr(self, widget_name))
            for key, (widget_name, _, _) in SETTINGS.items()
        }

    def set_settings(self, values: dict) -> None:
        """Show settings, from options.ini or saved before an edit. The ones imposed
        by an environment variable keep its value.

        Args:
            values: setting -> value; unknown settings are ignored
        """
        for key, value in values.items():
            if key in SETTINGS and key not in self._imposed:
                self._set_widget_value(getattr(self, SETTINGS[key][0]), value)
        self._update_dependent_widgets()

    def get_listing_scan_kwargs(self) -> dict:
        """Return parallel_scan/max_workers kwargs ready for
        find_geodata_files() (translating the spinbox's 0 = 'Auto' into the
        None that find_geodata_files() expects)."""
        max_workers = self.sbx_max_workers.value()
        return {
            "parallel_scan": self.cbx_parallel_scan.isChecked(),
            "max_workers": max_workers if max_workers > 0 else None,
        }

    def get_publish_timeout(self) -> float:
        """Return how long to wait for a catalog.

        Returns:
            timeout, in seconds
        """
        return float(self.sbx_publish_timeout.value())

    def get_ui_options(self) -> dict:
        """Return interface options as a dict."""
        return {"style": self.cbb_ui_style.currentText()}

    def set_ui_options(self, values: dict) -> None:
        """Apply interface options from a dict, unless imposed by the environment."""
        if "style" in self._imposed:
            return
        if style := values.get("style"):
            idx = self.cbb_ui_style.findText(style)
            if idx >= 0:
                self.cbb_ui_style.setCurrentIndex(idx)

    def _topic_category_labels(self) -> dict[str, str]:
        """Label of each ISO topic category, in the order of ISO_TOPIC_CATEGORIES.

        Returns:
            topic category code -> label
        """
        labels = {
            "farming": self.tr("Farming"),
            "biota": self.tr("Biota"),
            "boundaries": self.tr("Boundaries"),
            "climatologyMeteorologyAtmosphere": self.tr(
                "Climatology, meteorology, atmosphere"
            ),
            "economy": self.tr("Economy"),
            "elevation": self.tr("Elevation"),
            "environment": self.tr("Environment"),
            "geoscientificInformation": self.tr("Geoscientific information"),
            "health": self.tr("Health"),
            "imageryBaseMapsEarthCover": self.tr("Imagery, base maps, earth cover"),
            "intelligenceMilitary": self.tr("Intelligence, military"),
            "inlandWaters": self.tr("Inland waters"),
            "location": self.tr("Location"),
            "oceans": self.tr("Oceans"),
            "planningCadastre": self.tr("Planning, cadastre"),
            "society": self.tr("Society"),
            "structure": self.tr("Structure"),
            "transportation": self.tr("Transportation"),
            "utilitiesCommunication": self.tr("Utilities, communication"),
        }
        return {code: labels[code] for code in ISO_TOPIC_CATEGORIES}

    def retranslate_ui(self) -> None:
        """Update widgets texts for the currently active language."""
        self.grp_application.setTitle(self.tr("Application"))
        self.lbl_ui_style.setText(self.tr("Interface &style:"))
        self.cbx_end_process_notification_sound.setText(
            self.tr("Notification sound at the end of a run")
        )
        self.cbx_debug.setText(self.tr("Verbose (debug) logging"))

        self.grp_analysis.setTitle(self.tr("Analysis"))
        self.cbx_quick_fail.setText(self.tr("Stop at the first error"))
        self.cbx_parallel_scan.setText(self.tr("Parallelize folder scan"))
        self.cbx_parallel_scan.setToolTip(
            self.tr(
                "Recommended only for network-mounted / high-latency storage; can be "
                "slower on local/fast storage"
            )
        )
        self.lbl_max_workers.setText(self.tr("Parallel workers:"))
        self.sbx_max_workers.setSpecialValueText(self.tr("Auto"))

        self.grp_export.setTitle(self.tr("Output"))
        self.cbx_open_output.setText(self.tr("Open the output when processing ends"))
        self.cbx_export_size_prettify.setText(
            self.tr("Readable file sizes (KB, MB, GB)")
        )
        self.cbx_export_raw_path.setText(
            self.tr("Paths as plain text rather than links (Excel)")
        )

        self.grp_iso19139.setTitle(self.tr("ISO 19139 records"))
        self.lbl_iso_contact_email.setText(self.tr("Contact email:"))
        self.lbl_iso_contact_organisation.setText(self.tr("Contact organisation:"))
        self.lbl_iso_topic_category.setText(self.tr("Topic category:"))
        self.cbb_iso_topic_category.setItemText(0, self.tr("None"))
        for index, label in enumerate(self._topic_category_labels().values(), 1):
            self.cbb_iso_topic_category.setItemText(index, label)
        self.cbx_iso_include_original_path.setText(
            self.tr("Include the original location of the datasets")
        )

        self.grp_publication.setTitle(self.tr("Publication"))
        self.lbl_publish_timeout.setText(self.tr("Network timeout:"))

        self.grp_environment.setTitle(self.tr("Environment variables"))
        self.lbl_env_vars.setText(
            self.tr(
                "A setting given by an environment variable can't be changed here. "
                "DICOGIS_QT_API, DICOGIS_HTTP_BACKEND and DICOGIS_UUID_NAMESPACE only "
                "exist as variables."
            )
        )
        self.wdg_env_vars.tbw_content.setHorizontalHeaderLabels(
            [self.tr("Variable"), self.tr("Value")]
        )
        self.btn_doc_env_vars.setText(self.tr("See supported variables"))

        self._mark_imposed_settings()


# #############################################################################
# ##### Stand alone program ########
# ##################################

if __name__ == "__main__":
    """To test"""
    import sys

    app = QApplication(sys.argv)
    widget = SettingsWidget()
    widget.show()
    sys.exit(app.exec())
