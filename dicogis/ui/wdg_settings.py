#! python3  # noqa: E265


"""
Name:         SettingsWidget
Purpose:      Form of the settings of DicoGIS, shown in the settings dialog.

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
from dicogis.reference.catalog import ContextMode
from dicogis.reference.enrich import open_enricher
from dicogis.reference.errors import ReferenceSourceError, ReferenceVersionError
from dicogis.reference.loader import (
    INDEX_FILENAME,
    REFERENCE_ENABLED_ENV_VAR,
    REFERENCE_SOURCE_ENV_VAR,
    ReferenceSettings,
)
from dicogis.reference.policy import CONTEXT_MODE_ENV_VAR
from dicogis.storage.database import DATABASE_PATH_ENV_VAR, get_database_path
from dicogis.tracking.features import HASH_FEATURES_ENV_VAR
from dicogis.tracking.scan import TRACKING_ENV_VAR
from dicogis.ui.color_scheme import (
    COLOR_SCHEMES,
    UI_COLOR_SCHEME_ENV_VAR,
    apply_color_scheme,
)
from dicogis.ui.error_color import set_error_color
from dicogis.ui.imposed_settings import (
    MASKED_VALUE,
    get_env_value,
    get_widget_value,
    is_secret,
    mark_imposed,
    set_widget_value,
)
from dicogis.ui.qt_compat import QT_API, uic
from dicogis.ui.qt_compat.QtCore import Qt, QUrl
from dicogis.ui.qt_compat.QtGui import QDesktopServices
from dicogis.ui.qt_compat.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QStyleFactory,
    QWidget,
)
from dicogis.ui.themed_icons import apply_icons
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
    # unchecked: the reference is kept but not used
    "reference_enabled": ("grp_reference", REFERENCE_ENABLED_ENV_VAR, "True"),
    # empty: no reference, the inventory isn't enriched
    "reference_source": ("lne_reference_source", REFERENCE_SOURCE_ENV_VAR, ""),
    "reference_context_mode": (
        "cbb_reference_context_mode",
        CONTEXT_MODE_ENV_VAR,
        ContextMode.STRICT.value,
    ),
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
    "experimental_tracking": ("cbx_experimental_tracking", TRACKING_ENV_VAR, "False"),
    "tracking_hash_features": (
        "cbx_tracking_hash_features",
        HASH_FEATURES_ENV_VAR,
        "False",
    ),
    # empty: the default location, shown as placeholder
    "database_path": ("lne_database_path", DATABASE_PATH_ENV_VAR, ""),
}

# environment variable picking the interface style, saved in the [ui] section
UI_STYLE_ENV_VAR = "DICOGIS_UI_STYLE"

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
        apply_icons(self)

        # setting -> environment variable imposing it
        self._imposed: dict[str, str] = {}

        # language of the inventories, giving the default locales of the reference
        self.language: str | None = None

        for mode in ContextMode:
            self.cbb_reference_context_mode.addItem("", mode.value)  # retranslate_ui()

        self.cbb_iso_topic_category.addItem("", "")
        for topic_category in ISO_TOPIC_CATEGORIES:
            self.cbb_iso_topic_category.addItem(topic_category, topic_category)

        self._init_interface_options()
        self._init_settings()
        self._init_env_vars()

        self.cbx_debug.toggled.connect(self.apply_debug_logging)
        self.btn_reference_browse.clicked.connect(self.browse_reference)
        self.btn_reference_test.clicked.connect(self.test_reference)
        self.lne_reference_source.textChanged.connect(
            lambda: self.lbl_reference_test_result.setVisible(False)
        )
        self.cbx_parallel_scan.toggled.connect(self._update_dependent_widgets)
        self.cbx_experimental_tracking.toggled.connect(self._update_dependent_widgets)
        self._update_dependent_widgets()

        self.retranslate_ui()

    def _init_interface_options(self) -> None:
        """Populate and wire the interface style and appearance combo boxes. Inside
        QGIS, they're hidden: QGIS sets the style and the theme of the application."""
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
        if get_env_value(UI_STYLE_ENV_VAR) is not None:
            self._imposed["style"] = UI_STYLE_ENV_VAR
        self.cbb_ui_style.currentTextChanged.connect(self.apply_ui_style)

        for scheme in COLOR_SCHEMES:
            self.cbb_ui_color_scheme.addItem(scheme, scheme)  # text: retranslate_ui()
        if (env_value := get_env_value(UI_COLOR_SCHEME_ENV_VAR)) is not None:
            self._imposed["color_scheme"] = UI_COLOR_SCHEME_ENV_VAR
            set_widget_value(self.cbb_ui_color_scheme, env_value)
        self.cbb_ui_color_scheme.currentIndexChanged.connect(
            lambda: apply_color_scheme(self.cbb_ui_color_scheme.currentData())
        )

        if QT_API == "qgis":
            for widget in (self.cbb_ui_style, self.cbb_ui_color_scheme):
                self.application_layout.setRowVisible(widget, False)

    def _init_settings(self) -> None:
        """Set every setting to its default value, or to the value of its
        environment variable, which then imposes it."""
        for key, (widget_name, env_var, default) in SETTINGS.items():
            if (env_value := get_env_value(env_var)) is not None:
                self._imposed[key] = env_var
                set_widget_value(getattr(self, widget_name), env_value)
            else:
                set_widget_value(getattr(self, widget_name), default)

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
            if is_secret(var_name):
                var_value = MASKED_VALUE
            logger.debug(f"{var_name}={var_value}")
            self.wdg_env_vars.add_row(var_name, var_value)
        self.wdg_env_vars.tbw_content.resizeColumnToContents(0)

    def _update_dependent_widgets(self) -> None:
        """Enable the number of parallel workers only along the parallel scan, and
        the tracking database only along the tracking."""
        self.sbx_max_workers.setEnabled(
            self.cbx_parallel_scan.isChecked()
            and "listing_max_workers" not in self._imposed
        )
        # read-only rather than disabled when imposed: its value stays readable
        self.lne_database_path.setEnabled(self.cbx_experimental_tracking.isChecked())
        self.cbx_tracking_hash_features.setEnabled(
            self.cbx_experimental_tracking.isChecked()
            and "tracking_hash_features" not in self._imposed
        )
        # the field is read-only when imposed: nothing to pick
        self.btn_reference_browse.setEnabled("reference_source" not in self._imposed)

    def _mark_imposed_settings(self) -> None:
        """Lock the settings imposed by an environment variable and tell it in their
        label, not only in a tooltip."""
        for key, env_var in self._imposed.items():
            if key == "style":
                mark_imposed(self.cbb_ui_style, self.lbl_ui_style, env_var)
                continue
            if key == "color_scheme":
                mark_imposed(
                    self.cbb_ui_color_scheme, self.lbl_ui_color_scheme, env_var
                )
                continue
            widget = getattr(self, SETTINGS[key][0])
            # field labels are named after their field (lbl_<x> for lne_<x>...)
            label = (
                None
                if isinstance(widget, QCheckBox | QGroupBox)
                else getattr(self, f"lbl_{widget.objectName().split('_', 1)[1]}")
            )
            mark_imposed(widget, label, env_var)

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
            key: get_widget_value(getattr(self, widget_name))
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
                set_widget_value(getattr(self, SETTINGS[key][0]), value)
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

    def get_tracking_kwargs(self) -> dict:
        """Return enabled/database_path kwargs ready for tracked_scan() (translating
        the empty field into the None of the default location).

        Returns:
            whether to track the inventory, and in which database
        """
        database_path = self.lne_database_path.text().strip()
        return {
            "enabled": self.cbx_experimental_tracking.isChecked(),
            "database_path": Path(database_path).expanduser()
            if database_path
            else None,
        }

    def get_hash_features(self) -> bool:
        """Tell whether to sign the objects of the vector datasets: only along the
        tracking, which compares them.

        Returns:
            True to sign them
        """
        return (
            self.cbx_experimental_tracking.isChecked()
            and self.cbx_tracking_hash_features.isChecked()
        )

    def get_reference_enabled(self) -> bool:
        """Tell whether the recurring attributes enrich the inventories.

        Returns:
            True if the group of the reference is checked, or imposed checked
        """
        if self.grp_reference.isCheckable():
            return self.grp_reference.isChecked()
        # imposed by the environment: no longer checkable, see mark_imposed()
        return bool(self.grp_reference.property("dicogis_imposed_checked"))

    def get_reference_source(self) -> str | None:
        """Return the reference of attributes to enrich the inventories with.

        Returns:
            folder or URL of the reference, None when left empty: not used
        """
        return self.lne_reference_source.text().strip() or None

    def get_reference_context_mode(self) -> str:
        """Return how an attribute whose context isn't met is used.

        Returns:
            strict or lenient
        """
        return self.cbb_reference_context_mode.currentData()

    def browse_reference(self) -> None:
        """Pick the folder of a reference, holding its index.json, then test it. A
        folder without one is refused, the field left as it was."""
        current = Path(self.get_reference_source() or Path.home())
        folder = QFileDialog.getExistingDirectory(
            self,
            self.tr("Pick the folder of the reference, holding its {index}").format(
                index=INDEX_FILENAME
            ),
            str(current if current.is_dir() else Path.home()),
        )
        # canceled by the user: nothing to tell
        if not folder:
            return
        if not (Path(folder) / INDEX_FILENAME).is_file():
            self._show_reference_result(
                self.tr("No {index} in {folder}: not a reference.").format(
                    index=INDEX_FILENAME, folder=folder
                ),
                error=True,
            )
            return
        self.lne_reference_source.setText(folder)
        self.test_reference()

    def _show_reference_result(self, message: str, error: bool) -> None:
        """Show what the reference holds, or why it can't be used.

        Args:
            message: text to show
            error: whether it tells an error, shown in the error color
        """
        set_error_color(self.lbl_reference_test_result, error)
        self.lbl_reference_test_result.setText(message)
        self.lbl_reference_test_result.setVisible(True)

    def test_reference(self) -> None:
        """Read the reference of the field and tell what it holds, or why it can't
        be used."""
        source = self.get_reference_source()
        error = True
        if source is None:
            message = self.tr("No reference set: the inventories aren't enriched.")
            error = False
        else:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                enricher = open_enricher(
                    language=self.language,
                    source=source,
                    enabled=True,
                    context_mode=self.get_reference_context_mode(),
                )
            except (ReferenceSourceError, ReferenceVersionError) as err:
                message = self.tr("The reference can't be used: {error}").format(
                    error=err
                )
            else:
                catalog = enricher.catalog
                if catalog.locales:
                    message = self.tr(
                        "{name} {version}: {attributes} attributes and {models} "
                        "dataset models, for {locales}."
                    ).format(
                        name=catalog.name,
                        version=catalog.version,
                        attributes=len(catalog.attributes),
                        models=len(catalog.models),
                        locales=", ".join(catalog.locales),
                    )
                    error = False
                else:
                    asked = ReferenceSettings.from_environment(
                        language=self.language, source=source, enabled=True
                    )
                    message = self.tr(
                        "{name} {version} describes nothing for {locales}: change the "
                        "language, or set DICOGIS_REFERENCE_LOCALES."
                    ).format(
                        name=catalog.name,
                        version=catalog.version,
                        locales=", ".join(asked.locales),
                    )
            finally:
                QApplication.restoreOverrideCursor()
        self._show_reference_result(message, error)

    def get_publish_timeout(self) -> float:
        """Return how long to wait for a catalog.

        Returns:
            timeout, in seconds
        """
        return float(self.sbx_publish_timeout.value())

    def get_ui_options(self) -> dict:
        """Return interface options as a dict."""
        return {
            "style": self.cbb_ui_style.currentText(),
            "color_scheme": self.cbb_ui_color_scheme.currentData(),
        }

    def set_ui_options(self, values: dict) -> None:
        """Apply interface options from a dict, unless imposed by the environment."""
        if "color_scheme" not in self._imposed and (
            scheme := values.get("color_scheme")
        ):
            set_widget_value(self.cbb_ui_color_scheme, scheme)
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
        self.lbl_ui_color_scheme.setText(self.tr("&Appearance:"))
        for index, label in enumerate(
            (self.tr("System"), self.tr("Light"), self.tr("Dark"))
        ):
            self.cbb_ui_color_scheme.setItemText(index, label)
        self.cbx_end_process_notification_sound.setText(
            self.tr("Notification sound at the end of a run")
        )
        self.cbx_debug.setText(self.tr("Verbose (debug) logging"))

        self.grp_analysis.setTitle(self.tr("Analysis"))
        self.cbx_quick_fail.setText(self.tr("Stop at the first error"))
        self.cbx_parallel_scan.setText(self.tr("Parallelize folder scan"))
        self.lbl_parallel_scan_hint.setText(
            self.tr(
                "Recommended only for network-mounted / high-latency storage; can be "
                "slower on local/fast storage."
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

        self.grp_reference.setTitle(self.tr("Recurring attributes"))
        self.lbl_reference_hint.setText(
            self.tr(
                "Describes the fields from a reference of recurring attributes and "
                "recognizes the datasets following a published schema: folder or URL "
                "of its index.json. Left empty or unchecked, the inventories aren't "
                "enriched."
            )
        )
        self.lbl_reference_source.setText(self.tr("Reference:"))
        self.lne_reference_source.setPlaceholderText(
            self.tr("Folder or URL, e.g. https://example.org/reference/")
        )
        self.btn_reference_browse.setText(self.tr("Browse"))
        self.btn_reference_browse.setToolTip(
            self.tr("Pick the folder of a reference, holding its index.json")
        )
        self.btn_reference_test.setText(self.tr("Test"))
        self.btn_reference_test.setToolTip(
            self.tr("Read the reference and tell what it holds")
        )
        self.lbl_reference_context_mode.setText(self.tr("Context of the attributes:"))
        for index, label in enumerate(
            (
                self.tr("Required: an attribute applies only in its context"),
                self.tr("Optional: an attribute applies everywhere"),
            )
        ):
            self.cbb_reference_context_mode.setItemText(index, label)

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

        self.grp_tracking.setTitle(self.tr("Tracking (experimental)"))
        self.cbx_experimental_tracking.setText(
            self.tr("Track the changes between inventories")
        )
        self.lbl_experimental_tracking_hint.setText(
            self.tr(
                "Compares each inventory with the previous one of the same folder or "
                "PostgreSQL service: new, modified, moved or gone datasets. Kept in a "
                "local database. Signing the objects reads all of them, to see a "
                "changed value that fields, extent and count of objects don't show."
            )
        )
        self.cbx_tracking_hash_features.setText(
            self.tr("Sign the objects of the vector datasets (slower)")
        )
        self.lbl_database_path.setText(self.tr("Database:"))
        self.lne_database_path.setPlaceholderText(
            self.tr("Default: {path}").format(path=get_database_path())
        )

        self.grp_environment.setTitle(self.tr("Environment variables"))
        self.lbl_env_vars.setText(
            self.tr(
                "A setting given by an environment variable can't be changed here. "
                "DICOGIS_QT_API, DICOGIS_HTTP_BACKEND and DICOGIS_UUID_NAMESPACE only "
                "exist as variables."
            )
        )
        self.wdg_env_vars.tbw_content.setAccessibleName(
            self.tr("Environment variables of DicoGIS")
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
