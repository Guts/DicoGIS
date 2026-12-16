#! python3  # noqa: E265


"""
DicoGIS
Automatize the creation of a dictionnary of geographic data
contained in a folders structures.
It produces an Excel output file (.xlsx)

Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import locale
import logging
from collections import Counter
from enum import Enum
from functools import partial
from pathlib import Path
from sys import platform as opersys

# Project
from dicogis import __about__
from dicogis.constants import (
    AvailableLocales,
    GeonetworkUpdateModes,
    JsonFlavors,
    OutputFormats,
    PublishTargets,
)
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.export.catalog_record import CatalogRecordSettings
from dicogis.export.output_path import (
    determine_output_path,
    match_output_path_to_format,
)
from dicogis.export.to_iso19139 import MetadatasetSerializerIso19139
from dicogis.georeaders.process_files import ProcessingFiles
from dicogis.georeaders.read_postgis import ReadPostGIS
from dicogis.listing.geodata_listing import parse_schemas
from dicogis.models.inventory_context import InventoryContext
from dicogis.publishing import geonetwork, udata
from dicogis.publishing.report import PublishReport
from dicogis.reference.enrich import ReferenceEnricher, open_enricher
from dicogis.reference.errors import ReferenceSourceError, ReferenceVersionError
from dicogis.reference.loader import ReferenceSettings
from dicogis.tracking.scan import folder_scope, pg_service_scope
from dicogis.tracking.tracker import DatasetChange, TrackingStatus
from dicogis.ui.dialogs.dlg_about import AboutDialog
from dicogis.ui.dialogs.dlg_settings import SettingsDialog
from dicogis.ui.error_color import refresh_error_colors, set_error_color
from dicogis.ui.imposed_settings import get_env_value, mark_imposed
from dicogis.ui.locale_format import LOCALE_NAMES, format_number
from dicogis.ui.qt_compat import uic
from dicogis.ui.qt_compat.QtCore import (
    QByteArray,
    QEvent,
    QLibraryInfo,
    QLocale,
    QObject,
    Qt,
    QThread,
    QTranslator,
    QUrl,
    pyqtSignal,
)
from dicogis.ui.qt_compat.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QIcon,
    QKeySequence,
    QShortcut,
)
from dicogis.ui.qt_compat.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QStyle,
    QWidget,
)
from dicogis.ui.themed_icons import apply_icons, themed_icon
from dicogis.ui.ui_language import startup_language
from dicogis.ui.workers import (
    FolderScanWorker,
    PostgisProcessingWorker,
    ProcessingWorker,
    PublishWorker,
    QtProgressReporter,
)
from dicogis.utils.app_dir import folder_to_show, get_config_dir, get_log_dir
from dicogis.utils.http import get_http_client
from dicogis.utils.notifier import send_system_notify
from dicogis.utils.options import OptionsManager
from dicogis.utils.paths import absolute_path
from dicogis.utils.progress import ProgressReporter
from dicogis.utils.qgis_runtime import qgis_application_is_running
from dicogis.utils.texts import TextsManager
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################


utils_global = Utilities()

# LOG
logger = logging.getLogger(__name__)

# tabs of the main window, in the order of mw_dicogis.ui: one per task
TAB_FILES, TAB_DATABASE, TAB_PUBLISH = 0, 1, 2

# languages of the interface, by their own name: found in any language
# environment variable imposing the output format
OUTPUT_FORMAT_ENV_VAR = "DICOGIS_OUTPUT_FORMAT"

LANGUAGE_NAMES: dict[str, str] = {"EN": "English", "FR": "Français", "ES": "Español"}


# ##############################################################################
# ############ Classes #############
# ##################################


class StatusLevel(Enum):
    """Level of a status message, told by an icon and a text rather than a color:
    a color alone is lost on colorblind users and on dark palettes."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class DicoGIS(QMainWindow):
    """Main DicoGIS GUI object.

    Args:
        QMainWindow: inherited Qt main window.
    """

    # end of an analysis or a publication, with its summary: a host application
    # (the QGIS plugin) shows it its own way, in the message bar for instance
    run_finished = pyqtSignal(str)

    # attributes
    package_about = __about__

    def __init__(self, parent: QWidget | None = None):
        """Main window constructor."""
        super().__init__(parent)
        uic.loadUi(
            utils_global.resolve_internal_path(internal_path=Path("ui/mw_dicogis.ui")),
            self,
        )
        apply_icons(self)

        # settings: a dialog created once, whose form is read when running
        self.dlg_settings = SettingsDialog(self)
        # why the reference couldn't be read at the last run, if so
        self._reference_error: str | None = None
        self.wdg_settings = self.dlg_settings.wdg_settings

        # store vars as attr
        self.txt_manager = TextsManager()
        self.dir_imgs = utils_global.resolve_internal_path(internal_path="bin/img")

        # manage settings outside the main class
        self.settings = OptionsManager()

        # basics settings
        self.setWindowTitle(f"DicoGIS {self.package_about.__version__}")
        self.setWindowIcon(QIcon(str(self.dir_imgs / "DicoGIS.ico")))

        # -- Variables --
        self.num_folders = 0
        # language at opening: QGIS's inside QGIS, else the saved one (see ui_language)
        self.def_lang = startup_language(
            saved_language=self.settings.config.get(
                "basics", "def_codelang", fallback=None
            )
        )
        self.localized_strings = {}  # texts dictionary
        # last output name filled in by default, to tell it from a name typed by
        # the user, which is kept
        self._default_output_name = ""

        # formats / type: vectors
        self.li_vectors_formats = (
            ".shp",
            ".tab",
            ".kml",
            ".gml",
            ".geojson",
        )  # vectors handled
        self.li_shapefiles = []  # list for shapefiles path
        self.li_mapinfo_tab = []  # list for MapInfo tables path
        self.li_kml = []  # list for KML path
        self.li_gml = []  # list for GML path
        self.li_geojson = []  # list for GeoJSON paths
        self.li_geotiff = []  # list for GeoJSON paths
        self.li_gxt = []  # list for GXT paths
        self.li_vectors = []  # list for all vectors
        # formats / type: rasters
        self.li_raster = []  # list for rasters paths
        self.li_raster_formats = (".ecw", ".tif", ".jp2")  # raster handled
        # formats / type: file databases
        self.li_file_databases = []  # list for all files databases
        self.li_file_database_esri = []  # list for Esri File Geodatabases
        self.li_file_database_geopackage = []
        self.li_file_database_spatialite = []  # list for Spatialite Geodatabases
        # formats / type: CAO/DAO
        self.li_cdao = []  # list for all CAO/DAO files
        self.li_dxf = []  # list for AutoCAD DXF paths
        self.li_dwg = []  # list for AutoCAD DWG paths
        self.li_dgn = []  # list for MicroStation DGN paths

        # dictionaries to store informations
        self.dico_layer = {}  # dict for vectors informations
        self.dico_fields = {}  # dict for fields informations
        self.dico_raster = {}  # dict for rasters global informations
        self.dico_bands = {}  # dict for bands informations
        self.dico_fdb = {}  # dict for Esri FileGDB
        self.dico_cdao = {}  # dict for CAO/DAO
        self.dico_err = {}  # errors list

        # metrics
        self.dico_metrics = {}
        self.global_total_layers = 0
        self.global_total_fields = 0
        self.global_total_features = 0
        self.global_total_errors = 0
        self.global_total_warnings = 0
        self.global_total_srs_proj = 0
        self.global_total_srs_geog = 0
        self.global_total_srs_none = 0
        self.global_ignored = 0  # files ignored by an user filter
        self.global_dico_fields = {}

        # folder being scanned and folder whose datasets fill the li_* lists: the
        # processing only runs on the folder of the field once it's been scanned
        self._scanning_folder: Path | None = None
        self._scanned_folder: Path | None = None

        # threads/workers references (kept to avoid premature garbage collection)
        self._scan_thread: QThread | None = None
        self._scan_worker: FolderScanWorker | None = None
        self._proc_thread: QThread | None = None
        # the running QgsTask, inside QGIS: nothing else keeps it alive on Python's side
        self._publish_task: object | None = None
        self._proc_worker: object | None = None
        self._progress_reporter: QtProgressReporter | None = None
        # changes since the last inventory, of the running analysis when tracked
        self._tracking_summary: str = ""

        # Qt translator for widget texts (self.tr()). Kept as an attribute so it can
        # be swapped out on language change without being garbage-collected.
        self._qt_translator: QTranslator | None = None
        # translator of Qt's own texts (standard buttons of the dialogs...)
        self._qt_base_translator: QTranslator | None = None

        # fillfulling text
        self.localized_strings = self.txt_manager.load_texts(
            language_code=self.def_lang
        )

        # tabs (declared in the .ui file): files, database, publish
        self.wdg_tab_files.folder_selected.connect(self.on_folder_selected)

        # language switcher
        for locale_member in AvailableLocales:
            self.cbb_lang.addItem(
                LANGUAGE_NAMES.get(locale_member.value, locale_member.value),
                locale_member.value,
            )
        self.set_selected_language(self.def_lang)
        self.cbb_lang.activated.connect(lambda _index: self.retranslate_ui())

        # output format switcher (item texts are set in retranslate_ui), imposed by
        # its environment variable like the settings (see imposed_settings)
        for output_format in OutputFormats:
            self.cbb_output_format.addItem(output_format.value, output_format.value)
        self._output_format_imposed = False
        self.set_selected_output_format(
            get_env_value(OUTPUT_FORMAT_ENV_VAR) or OutputFormats.excel.value
        )
        self._output_format_imposed = (
            get_env_value(OUTPUT_FORMAT_ENV_VAR) or ""
        ).strip().lower() == self.get_selected_output_format().value
        self.cbb_output_format.currentIndexChanged.connect(
            self._on_output_format_changed
        )

        # full status message, elided to fit its label (see _show_status_text)
        self._status_text = ""
        self.lbl_status.installEventFilter(self)

        # primary button: runs what the current tab is for, cancels while running
        self._cancellable = False
        self.btn_process.clicked.connect(self._on_primary_clicked)
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(keys), self, self._on_run_shortcut)
        self.btn_open_output.clicked.connect(self._open_output)
        self.btn_browse_output.clicked.connect(self._browse_output)
        self.btn_reference_state.clicked.connect(self.edit_settings)
        self.tab_main.currentChanged.connect(self._on_tab_changed)
        self._init_menus()

        # loading previous options
        if not self.settings.first_use:
            try:
                self.settings.load_settings(parent=self)
            except Exception as err:
                logger.error(
                    f"Load settings failed: option or section is missing. Trace: {err}"
                )
            # the saved language yields to QGIS's and to DICOGIS_UI_LANGUAGE
            self.set_selected_language(self.def_lang)

        self.retranslate_ui()

    # =================================================================================
    # -- Menus -----------------------------------------------------------------------

    def _init_menus(self) -> None:
        """Wire the menus, give their actions the platform's shortcuts and put the
        language switcher in the corner of the menu bar."""
        self.menuBar().setCornerWidget(self.wdg_lang)

        # standard shortcuts, missing on some platforms (Preferences, Quit on Windows)
        for action, standard_key, fallback in (
            (self.act_settings, QKeySequence.StandardKey.Preferences, "Ctrl+,"),
            (self.act_quit, QKeySequence.StandardKey.Quit, "Ctrl+Q"),
            (self.act_documentation, QKeySequence.StandardKey.HelpContents, "F1"),
        ):
            action.setShortcuts(standard_key)
            if action.shortcut().isEmpty():
                action.setShortcut(QKeySequence(fallback))

        about = self.package_about
        self.act_settings.triggered.connect(self.edit_settings)
        self.act_quit.triggered.connect(self.close)
        for action, url in (
            (self.act_documentation, about.__uri_homepage__),
            (self.act_report_issue, about.__uri_tracker__),
            (self.act_contact, f"mailto:{about.__email__}?subject=[{about.__title__}]"),
            (self.act_support, f"{about.__uri_homepage__}misc/funding.html"),
        ):
            action.triggered.connect(
                lambda _checked=False, url=url: self._open_url(url)
            )
        self.act_open_config_dir.triggered.connect(
            lambda: self._open_folder(get_config_dir())
        )
        self.act_open_log_dir.triggered.connect(
            lambda: self._open_folder(get_log_dir())
        )
        self.act_about.triggered.connect(lambda: AboutDialog(self).exec())

    def _open_url(self, url: str | QUrl) -> None:
        """Open a web page, an email or a folder with the desktop's default
        application.

        Args:
            url: URL to open
        """
        if not QDesktopServices.openUrl(QUrl(url)):
            logger.warning(f"Opening {url} failed.")

    def _open_folder(self, folder: Path) -> None:
        """Open a folder of DicoGIS in the file manager, creating it if needed.

        Args:
            folder: folder to open
        """
        try:
            folder = folder_to_show(folder)
        except OSError as err:
            logger.warning(f"Folder {folder} can't be created: {err}")
        self._open_url(QUrl.fromLocalFile(str(folder)))

    def edit_settings(self) -> None:
        """Open the settings dialog and save the settings once validated."""
        if self.dlg_settings.edit():
            self.settings.save_settings(self)
            self._reference_error = None
        self._update_reference_state()

    # =================================================================================

    def retranslate_ui(self) -> None:
        """Update widgets text with the language currently selected."""
        new_lang = self.get_selected_language()
        self._install_qt_translator(new_lang)
        # still needed for the shared processing pipeline (export/georeaders), which
        # has no PyQt6/Qt translator dependency of its own
        self.localized_strings = self.txt_manager.load_texts(language_code=new_lang)

        self.mnu_file.setTitle(self.tr("&File"))
        self.mnu_help.setTitle(self.tr("&Help"))
        self.act_settings.setText(self.tr("Settings…"))
        self.act_quit.setText(self.tr("Quit"))
        self.act_documentation.setText(self.tr("Documentation"))
        self.act_report_issue.setText(self.tr("Report an issue…"))
        self.act_contact.setText(self.tr("Contact the author…"))
        self.act_support.setText(self.tr("Support the project…"))
        self.act_open_config_dir.setText(self.tr("Open the settings folder"))
        self.act_open_log_dir.setText(self.tr("Open the logs folder"))
        self.act_about.setText(self.tr("About DicoGIS"))
        self.lbl_lang.setText(self.tr("&Language"))
        self.grp_output.setTitle(self.tr("Output"))
        self.grp_progress.setTitle(self.tr("Progression"))
        self.btn_open_output.setText(self.tr("Open"))
        self.btn_browse_output.setText(self.tr("Browse…"))
        # two Browse buttons can show at once: tell them apart
        self.btn_browse_output.setAccessibleName(self.tr("Browse for the output"))
        self.btn_open_output.setToolTip(
            self.tr("Open the output with the default application")
        )
        self.lbl_outxl_filename.setText(self.tr("&Name of output file:"))
        self.lbl_output_format.setText(self.tr("&Output format:"))
        if self._output_format_imposed:
            mark_imposed(
                self.cbb_output_format, self.lbl_output_format, OUTPUT_FORMAT_ENV_VAR
            )
        # widgets without a label of their own
        self.cbb_lang.setAccessibleName(self.tr("Language"))
        self.prg_layers.setAccessibleName(self.tr("Progress"))
        output_format_labels = {
            OutputFormats.excel: self.tr("Excel workbook (.xlsx)"),
            OutputFormats.json: self.tr("JSON files"),
            OutputFormats.udata: self.tr("JSON files for uData"),
            OutputFormats.iso19139: self.tr("ISO 19139 XML files"),
        }
        for index in range(self.cbb_output_format.count()):
            self.cbb_output_format.setItemText(
                index,
                output_format_labels[
                    OutputFormats(self.cbb_output_format.itemData(index))
                ],
            )

        self.wdg_settings.language = new_lang
        self._update_reference_state()

        self.tab_main.setTabText(TAB_FILES, self.tr("Files"))
        self.tab_main.setTabText(TAB_DATABASE, self.tr("Database"))
        self.tab_main.setTabText(TAB_PUBLISH, self.tr("Publish"))
        self._update_primary_button()

        self.wdg_tab_files.retranslate_ui()
        self.wdg_tab_database.retranslate_ui()
        self.wdg_tab_publish.retranslate_ui()
        self.dlg_settings.retranslate_ui()

        self._apply_locale(new_lang)

    def _install_qt_translator(self, language_code: str) -> None:
        """Install the Qt translator (.qm) matching the given language on the
        running QApplication, so every `self.tr()` call across the GUI resolves
        to that language.

        Args:
            language_code: 2 letters language code (EN, FR, ES)
        """
        app = QApplication.instance()
        if app is None:
            return

        self._remove_qt_translators()

        # source strings are already English: no .qm is shipped/needed for EN,
        # removing any previously installed translator is enough
        if language_code.upper() == "EN":
            return

        # inside QGIS, the language of Qt's own texts is the one of QGIS
        if not qgis_application_is_running():
            self._install_qt_base_translator(app, language_code)

        translator = QTranslator(self)
        qm_path = utils_global.resolve_internal_path(
            internal_path=Path(f"ui/i18n/dicogis_{language_code.lower()}.qm")
        )
        if translator.load(str(qm_path)):
            app.installTranslator(translator)
            self._qt_translator = translator
        else:
            logger.warning(f"Qt translation file not found or invalid: {qm_path}")

    def _remove_qt_translators(self) -> None:
        """Remove the translators this window installed on the running application.

        Inside QGIS, the application is QGIS's: left installed, they would keep
        translating texts once the window is closed.
        """
        app = QApplication.instance()
        for translator in (self._qt_translator, self._qt_base_translator):
            if app is not None and translator is not None:
                app.removeTranslator(translator)
        self._qt_translator = self._qt_base_translator = None

    def _install_qt_base_translator(
        self, app: QApplication, language_code: str
    ) -> None:
        """Install the translation of Qt's own texts (Cancel, Yes, No... buttons),
        shipped with the Qt binding.

        Args:
            app: running application
            language_code: 2 letters language code (FR, ES)
        """
        translator = QTranslator(self)
        if translator.load(
            f"qtbase_{language_code.lower()}",
            QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath),
        ):
            app.installTranslator(translator)
            self._qt_base_translator = translator
        else:
            logger.info(f"No translation of Qt's own texts for {language_code}.")

    def _apply_locale(self, new_lang: str) -> None:
        """Set the OS locale according to the language passed.

        Args:
            new_lang: 2 letters language code (EN, FR, ES)
        """
        # inside QGIS, the locales of the application and of the process are the
        # ones of QGIS: changing them would change how QGIS and its other plugins
        # write numbers and dates
        if qgis_application_is_running():
            logger.info(f"Language switched to: {new_lang} (locale of QGIS kept)")
            return

        # numbers written the way of the language (see format_number)
        QLocale.setDefault(QLocale(LOCALE_NAMES.get(new_lang.upper(), "en_GB")))

        try:
            if opersys == "win32":
                if new_lang.lower() == "fr":
                    locale.setlocale(locale.LC_ALL, "fra_fra")
                elif new_lang.lower() == "es":
                    locale.setlocale(locale.LC_ALL, "esp_esp")
                else:
                    locale.setlocale(locale.LC_ALL, "uk_UK")
            else:
                if new_lang.lower() == "fr":
                    locale.setlocale(locale.LC_ALL, "fr_FR.utf8")
                elif new_lang.lower() == "es":
                    locale.setlocale(locale.LC_ALL, "es_ES.utf8")
                else:
                    locale.setlocale(locale.LC_ALL, "en_GB.utf8")

            logger.info(f"Language switched to: {new_lang}")
        except locale.Error:
            logger.error("Selected locale is not installed")

    def set_status_message(
        self, message: str, level: StatusLevel = StatusLevel.INFO
    ) -> None:
        """Update the status label text, a warning or an error getting an icon and
        a prefix, an error in red too.

        Args:
            message: message to display.
            level: level of the message.
        """
        set_error_color(self.lbl_status, level == StatusLevel.ERROR)
        if level == StatusLevel.INFO:
            self.lbl_status_icon.clear()
            self.lbl_status_icon.setVisible(False)
            self._status_text = message
            self._show_status_text()
            return

        if level == StatusLevel.ERROR:
            icon = QStyle.StandardPixmap.SP_MessageBoxCritical
            text = self.tr("Error: {message}").format(message=message)
        else:
            icon = QStyle.StandardPixmap.SP_MessageBoxWarning
            text = self.tr("Warning: {message}").format(message=message)
        icon_size = self.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize)
        self.lbl_status_icon.setPixmap(
            self.style().standardIcon(icon).pixmap(icon_size, icon_size)
        )
        self.lbl_status_icon.setVisible(True)
        self._status_text = text
        self._show_status_text()

    def _show_status_text(self) -> None:
        """Show the status message, each line elided in its middle to fit the label:
        a long path mustn't widen the window nor be cut at its end. The whole
        message stays in the tooltip and in the accessible name."""
        lines = self._status_text.splitlines()
        if self.lbl_status.isVisible():
            metrics = self.lbl_status.fontMetrics()
            width = self.lbl_status.contentsRect().width()
            lines = [
                metrics.elidedText(line, Qt.TextElideMode.ElideMiddle, width)
                for line in lines
            ]
        shown = "\n".join(lines)
        self.lbl_status.setText(shown)
        elided = shown != self._status_text
        self.lbl_status.setToolTip(self._status_text if elided else "")
        self.lbl_status.setAccessibleName(self._status_text if elided else "")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Elide the status message again when its label is resized.

        Args:
            watched: object the event is for
            event: event

        Returns:
            False: the event goes on
        """
        if watched is self.lbl_status and event.type() == QEvent.Type.Resize:
            self._show_status_text()
        return super().eventFilter(watched, event)

    # =================================================================================
    # -- Folder listing (Files tab) ---------------------------------------------------

    def on_folder_selected(self, foldername: str) -> None:
        """React to a folder being picked in the Files tab: set the default output
        filename and start the background folder scan.

        Args:
            foldername: selected folder path.
        """
        self._fill_default_output_name(input_folder=Path(foldername), force=True)
        self._start_folder_scan(foldername)

    def _fill_default_output_name(
        self,
        input_folder: Path | None = None,
        pg_services: list[str] | None = None,
        force: bool = False,
    ) -> None:
        """Fill the output name with the default one of the analyzed data, unless
        the user typed their own.

        Args:
            input_folder: folder of the files
            pg_services: names of the PostgreSQL services
            force: replace the name typed by the user too
        """
        output_name = self.lne_outxl_filename.text()
        if not force and output_name and output_name != self._default_output_name:
            return

        self._default_output_name = str(
            determine_output_path(
                output_path=None,
                output_format=self.get_selected_output_format(),
                input_folder=input_folder,
                pg_services=pg_services,
            )
        )
        self.lne_outxl_filename.setText(self._default_output_name)

    def _on_output_format_changed(self) -> None:
        """Keep the output name consistent with the selected format: a .xlsx
        file for an Excel workbook, a folder for JSON files."""
        if output_name := self.lne_outxl_filename.text():
            adapted_name = str(
                match_output_path_to_format(
                    output_path=Path(output_name),
                    output_format=self.get_selected_output_format(),
                )
            )
            if output_name == self._default_output_name:
                self._default_output_name = adapted_name
            self.lne_outxl_filename.setText(adapted_name)

    def _start_folder_scan(self, target_folder: str) -> None:
        """Start a background worker listing geodata files under target_folder.

        Args:
            target_folder: folder to walk into.
        """
        self._enable_folder_picking(False)
        self._scanning_folder = absolute_path(target_folder)
        self.set_status_message(
            self.tr("Progress: parsing and retrieving compatible files")
        )
        # indeterminate: the number of folders can't be known before walking
        # the tree, so the scan reports a running count as a message instead
        self.prg_layers.setRange(0, 0)
        logger.info(f"Begin of folders parsing: {target_folder}")

        self._progress_reporter = QtProgressReporter(self)
        self._progress_reporter.message_changed.connect(self.set_status_message)
        self._enable_cancel_button(True)

        self._scan_thread = QThread(self)
        self._scan_worker = FolderScanWorker(
            target_folder,
            progress_reporter=self._progress_reporter,
            **self.wdg_settings.get_listing_scan_kwargs(),
        )
        self._scan_worker.moveToThread(self._scan_thread)
        self._scan_thread.started.connect(self._scan_worker.run)
        self._scan_worker.status_message.connect(self.set_status_message)
        self._scan_worker.finished.connect(self._on_folder_scan_finished)
        self._scan_worker.error.connect(self._on_folder_scan_error)
        self._scan_worker.canceled.connect(self._on_folder_scan_canceled)
        self._scan_worker.finished.connect(self._scan_thread.quit)
        self._scan_worker.error.connect(self._scan_thread.quit)
        self._scan_worker.canceled.connect(self._scan_thread.quit)
        self._scan_worker.finished.connect(self._scan_worker.deleteLater)
        self._scan_worker.error.connect(self._scan_worker.deleteLater)
        self._scan_worker.canceled.connect(self._scan_worker.deleteLater)
        self._scan_thread.finished.connect(self._scan_thread.deleteLater)
        self._scan_thread.finished.connect(self._clear_scan_thread_ref)
        self._scan_thread.start()

    def _clear_scan_thread_ref(self) -> None:
        """Drop the reference to the finished folder-scan thread."""
        self._scan_thread = None

    def _enable_folder_picking(self, enabled: bool) -> None:
        """Allow or prevent picking another folder: one scan at a time.

        Args:
            enabled: whether a folder can be picked.
        """
        self.wdg_tab_files.btn_browse.setEnabled(enabled)
        self.wdg_tab_files.lne_target.setEnabled(enabled)

    def _enable_cancel_button(self, enabled: bool) -> None:
        """Turn the primary button into a Cancel button along a cancellable
        operation, and back: at the same place, so the layout doesn't move.

        Args:
            enabled: whether a cancellable operation is running.
        """
        self._cancellable = enabled
        self._update_primary_button()
        self.btn_process.setEnabled(True)

    def _update_primary_button(self) -> None:
        """Name the primary button after what it does: cancel the running
        operation, publish or analyze."""
        if self._cancellable:
            self.btn_process.setText(self.tr("Cancel"))
            self.btn_process.setIcon(themed_icon("x"))
            self.btn_process.setToolTip("")
            return
        publish = self.tab_main.currentIndex() == TAB_PUBLISH
        self.btn_process.setText(self.tr("Publish") if publish else self.tr("Analyze"))
        self.btn_process.setIcon(themed_icon("send" if publish else "scan-search"))
        self.btn_process.setToolTip(self.tr("Ctrl+Return"))

    def _on_primary_clicked(self) -> None:
        """Cancel the running operation, or run what the current tab is for."""
        if self._cancellable:
            self._on_cancel_clicked()
        else:
            self.process()

    def _on_run_shortcut(self) -> None:
        """Run what the current tab is for, never cancel: pressing the shortcut
        twice must not stop what it has just launched."""
        if not self._cancellable and self.btn_process.isEnabled():
            self.process()

    def _on_tab_changed(self, index: int) -> None:
        """Fit the window to the task of the current tab.

        Args:
            index: index of the current tab
        """
        # a publication reads metadata files, it writes no output
        self.grp_output.setVisible(index != TAB_PUBLISH)
        self._update_primary_button()

    def _on_cancel_clicked(self) -> None:
        """Ask the running operation to stop at its next cancellation check."""
        if self._progress_reporter is None:
            return
        logger.info("Cancellation requested by the user.")
        self.btn_process.setEnabled(False)
        self.set_status_message(self.tr("Canceling..."))
        self._progress_reporter.request_cancel()

    def _reset_progress_after_interruption(self) -> None:
        """Put the progress widgets back to their idle state."""
        self._enable_cancel_button(False)
        self.prg_layers.setRange(0, 1)
        self.prg_layers.setValue(0)
        self._enable_folder_picking(True)

    def _on_folder_scan_canceled(self) -> None:
        """React to a folder scan interrupted by the user."""
        logger.info("Folder scan canceled by the user.")
        self._reset_progress_after_interruption()
        self.set_status_message(self.tr("Folder scan canceled."))

    def _on_folder_scan_error(self, message: str) -> None:
        """React to a folder scan failure.

        Args:
            message: error message.
        """
        logger.error(f"Folder scan failed: {message}")
        self._reset_progress_after_interruption()
        self._show_form_error(
            self.wdg_tab_files, message, self.wdg_tab_files.lne_target
        )
        self.wdg_tab_files.focus_form_error()

    def _on_folder_scan_finished(self, result: tuple) -> None:
        """React to a successful folder scan: store the resulting file lists.

        Args:
            result: tuple returned by find_geodata_files().
        """
        (
            self.num_folders,
            self.li_shapefiles,
            self.li_mapinfo_tab,
            self.li_kml,
            self.li_gml,
            self.li_geojson,
            self.li_geotiff,
            self.li_gxt,
            self.li_raster,
            self.li_file_database_esri,
            self.li_dxf,
            self.li_dwg,
            self.li_dgn,
            self.li_cdao,
            self.li_file_databases,
            self.li_file_database_spatialite,
            self.li_file_database_geopackage,
        ) = result
        self._scanned_folder = self._scanning_folder

        # end of listing
        self._enable_cancel_button(False)
        self.prg_layers.setRange(0, 1)
        self.prg_layers.setValue(0)

        # status message
        self.set_status_message(
            self.tr(
                "Shapefiles: {shp} - MapInfo tables: {tab} - KML: {kml} - "
                "GML: {gml} - GeoJSON: {geojson} - GXT: {gxt}\n"
                "Rasters: {raster} - File databases: {fdb} - CAD: {cad}\n"
                "Folders scanned: {folders}"
            ).format(
                shp=format_number(len(self.li_shapefiles)),
                tab=format_number(len(self.li_mapinfo_tab)),
                kml=format_number(len(self.li_kml)),
                gml=format_number(len(self.li_gml)),
                geojson=format_number(len(self.li_geojson)),
                gxt=format_number(len(self.li_gxt)),
                raster=format_number(len(self.li_raster)),
                fdb=format_number(len(self.li_file_databases)),
                cad=format_number(len(self.li_cdao)),
                folders=format_number(self.num_folders),
            )
        )

        # grouping vectors lists
        self.li_vectors = []
        self.li_vectors.extend(self.li_shapefiles)
        self.li_vectors.extend(self.li_mapinfo_tab)
        self.li_vectors.extend(self.li_kml)
        self.li_vectors.extend(self.li_gml)
        self.li_vectors.extend(self.li_geojson)
        self.li_vectors.extend(self.li_gxt)

        # reactivating the buttons
        self._enable_folder_picking(True)
        self.btn_process.setEnabled(True)

    # =================================================================================
    # -- Processing dispatch ------------------------------------------------------------

    def process(self) -> None:
        """Check needed info and launch different processes."""
        self.typo: int = self.tab_main.currentIndex()
        logger.info(f"Selected tab: {self.typo}")

        if self.typo not in (TAB_FILES, TAB_DATABASE, TAB_PUBLISH):
            logger.debug("Active tab does not allow execution.")
            return

        # a new attempt: the error told in the form may be fixed
        self._tab_forms()[self.typo].clear_form_error()

        # saving settings
        self.settings.save_settings(self)

        # disabling UI to avoid unattended actions
        self.btn_process.setEnabled(False)
        self.btn_open_output.setVisible(False)
        for index in range(self.tab_main.count()):
            self.tab_main.setTabEnabled(index, False)

        # check form fields
        if not self.check_fields(tab_data_type=self.typo):
            self._on_check_failed()
            return

        # uData publication has its own dedicated pipeline: no output serializer,
        # no geodata listing, no PostGIS connection needed.
        if self.typo == TAB_PUBLISH:
            if not self._confirm_publication():
                logger.info("Publication canceled by the user before it started.")
                self._enable_processing_controls()
                return
            logger.info("PROCESS LAUNCHED: publication")
            self.process_publish()
            return

        # if SGBD, check connection
        pg_reader = None
        if self.typo == TAB_DATABASE:
            pg_reader = self.test_connection()
            if pg_reader is None:
                self._on_check_failed()
                return

        # process files or PostGIS database
        if self.typo == TAB_FILES:
            self.tab_main.setCurrentIndex(TAB_FILES)
            logger.info("PROCESS LAUNCHED: files")
            self.process_files()
        elif self.typo == TAB_DATABASE:
            self.tab_main.setCurrentIndex(TAB_DATABASE)
            logger.info("PROCESS LAUNCHED: SGBD")
            self.process_db(sgbd_reader=pg_reader)
        else:
            logger.critical("Unrecognized data type to process. Report it!")

    def _build_serializer(
        self, output_path: Path, context: InventoryContext | None = None
    ) -> None:
        """Create the serializer of the selected output format.

        Called once the output path is known, not earlier: the JSON serializer
        creates its output folder as soon as it's instanciated.

        Args:
            output_path: output path, adapted to the selected output format.
            context: context of the inventory, for the summary of the workbook.
                Defaults to None: no context.
        """
        output_format = self.get_selected_output_format()
        self.serializer = MetadatasetSerializerBase.get_serializer_from_parameters(
            format_or_serializer=output_format,
            localized_strings=self.localized_strings,
            output_path=match_output_path_to_format(
                output_path=output_path, output_format=output_format
            ),
            opt_prettify_size=self.wdg_settings.cbx_export_size_prettify.isChecked(),
            opt_raw_path=self.wdg_settings.cbx_export_raw_path.isChecked(),
            catalog_record_settings=self._catalog_record_settings(),
            inventory_context=context,
            enricher=self._open_enricher(),
        )
        self.set_status_message(
            self.tr("Output: {path}").format(path=self.serializer.output_path)
        )

    def _open_enricher(self) -> ReferenceEnricher | None:
        """Read the reference of attributes of the settings. One that can't be read
        is left aside: the inventory goes on, and the reference indicator tells why.

        Returns:
            the enricher, None if no reference is set or it can't be read
        """
        self._reference_error = None
        try:
            enricher = open_enricher(
                language=self.get_selected_language(),
                source=self.wdg_settings.get_reference_source(),
                enabled=self.wdg_settings.get_reference_enabled(),
                context_mode=self.wdg_settings.get_reference_context_mode(),
            )
        except (ReferenceSourceError, ReferenceVersionError) as err:
            logger.warning(f"Reference of attributes not used: {err}")
            self._reference_error = str(err)
            enricher = None
        self._update_reference_state()
        return enricher

    def _update_reference_state(self) -> None:
        """Tell whether the recurring attributes describe the fields of the
        inventories: no reference set or turned off, reference set, or reference that
        couldn't be read at the last run."""
        source = self.wdg_settings.get_reference_source()
        enabled = self.wdg_settings.get_reference_enabled()
        if self._reference_error:
            icon, text = "book-x", self.tr("Recurring attributes: reference unreadable")
            tooltip = self.tr("The last inventory wasn't enriched: {error}").format(
                error=self._reference_error
            )
        elif (
            ReferenceSettings.from_environment(source=source, enabled=enabled)
            is not None
        ):
            icon, text = "book-check", self.tr("Recurring attributes: enabled")
            tooltip = self.tr("Fields described from the reference {source}").format(
                source=source
            )
        else:
            icon, text = "book-x", self.tr("Recurring attributes: disabled")
            tooltip = (
                self.tr("Turned off in the settings")
                if source and not enabled
                else self.tr("Set a reference of attributes in the settings")
            )
        self.btn_reference_state.setIcon(themed_icon(icon))
        self.btn_reference_state.setText(text)
        self.btn_reference_state.setToolTip(tooltip)

    def _catalog_record_settings(self) -> CatalogRecordSettings:
        """Settings of the ISO 19139 records, from the settings dialog: a field left
        empty there falls back to its environment variable, like the command line.

        Returns:
            settings of the catalog records
        """
        settings = self.wdg_settings.get_settings()
        return CatalogRecordSettings.from_environment(
            language=self.get_selected_language(),
            include_original_path=settings["iso_include_original_path"],
            contact_organisation=settings["iso_contact_organisation"] or None,
            contact_email=settings["iso_contact_email"] or None,
            topic_category=settings["iso_topic_category"] or None,
        )

    def _enable_processing_controls(self) -> None:
        """Re-enable the controls disabled while a process was running.

        Every path out of a run goes through here -- success, error and
        cancellation alike -- so the cancel button is hidden here rather than
        in each handler, where the PostGIS one had been forgotten.
        """
        self._enable_cancel_button(False)
        if self._publish_task is not None:
            # QGIS deletes a task once finished: nothing must call it anymore, closing
            # the window asks the current progress reporter to stop
            self._publish_task = None
            self._progress_reporter = None
        self.btn_process.setEnabled(True)
        for index in range(self.tab_main.count()):
            self.tab_main.setTabEnabled(index, True)

    def _on_check_failed(self) -> None:
        """React to a check_fields()/test_connection() failure."""
        self._enable_processing_controls()
        self.tab_main.setCurrentIndex(self.typo)
        # the tabs were disabled while checking: the faulty field can only take the
        # focus now
        self._tab_forms()[self.typo].focus_form_error()

    def _tab_forms(self) -> dict[int, QWidget]:
        """Forms of the tabs, whatever wraps them (the Publish tab scrolls).

        Returns:
            tab index -> form (FormErrorsMixin)
        """
        return {
            TAB_FILES: self.wdg_tab_files,
            TAB_DATABASE: self.wdg_tab_database,
            TAB_PUBLISH: self.wdg_tab_publish,
        }

    def _on_processing_error(self, message: str) -> None:
        """React to a processing worker failure.

        Args:
            message: error message.
        """
        logger.error(f"Processing failed: {message}")
        self.set_status_message(message, StatusLevel.ERROR)
        self._enable_processing_controls()
        QMessageBox.critical(self, "DicoGIS", message)

    def process_files(self) -> None:
        """Launch files processing in a background worker."""
        # the li_* lists hold the datasets of the last scanned folder: processing
        # them for another folder would mix up the output and the data
        target_folder = absolute_path(self.wdg_tab_files.get_target_path())
        if target_folder != self._scanned_folder:
            if self._scan_thread is None:
                self._start_folder_scan(str(target_folder))
            self._enable_processing_controls()
            # the scan runs: the primary button cancels it, a message box would
            # only stand in the way
            self.set_status_message(
                self.tr(
                    "The folder {folder} is being scanned. Launch the processing "
                    "again once the scan has finished."
                ).format(folder=target_folder)
            )
            return

        # check if there are some layers into the folder structure
        if not (
            len(self.li_vectors)
            + len(self.li_raster)
            + len(self.li_file_databases)
            + len(self.li_cdao)
        ):
            self._enable_processing_controls()
            self._show_form_error(
                self.wdg_tab_files,
                self.tr("No dataset of the selected formats found in {folder}.").format(
                    folder=self.wdg_tab_files.get_target_path()
                ),
                self.wdg_tab_files.lne_target,
            )
            self.wdg_tab_files.focus_form_error()
            return

        # set output path (default name when left empty) and output serializer
        self._fill_default_output_name(input_folder=target_folder)
        tracking = self.wdg_settings.get_tracking_kwargs()
        self._build_serializer(
            target_folder / self.lne_outxl_filename.text(),
            InventoryContext(
                interface="dicogis-gui",
                input_folder=target_folder,
                formats=self.wdg_tab_files.get_checked_formats(),
                language=self.get_selected_language(),
                opt_quick_fail=self.wdg_settings.cbx_quick_fail.isChecked(),
                opt_tracking=tracking["enabled"],
            ),
        )

        logger.info(f"Output path: {self.serializer.output_path.resolve()}")

        self._progress_reporter = QtProgressReporter(self)
        self._progress_reporter.message_changed.connect(self.set_status_message)
        self._progress_reporter.progress_incremented.connect(self.prg_layers.setValue)
        self._progress_reporter.total_changed.connect(self.prg_layers.setMaximum)

        # instanciate geofiles processor
        geofiles_processor = ProcessingFiles(
            serializer=self.serializer,
            localized_strings=self.localized_strings,
            # list by tabs
            li_vectors=self.li_vectors,
            li_rasters=self.li_raster,
            li_file_databases=self.li_file_databases,
            li_cdao=self.li_cdao,
            # list by formats
            li_dxf=self.li_dxf,
            li_flat_geodatabase_esri_filegdb=self.li_file_database_esri,
            li_flat_geodatabase_spatialite=self.li_file_database_spatialite,
            li_flat_geodatabase_geopackage=self.li_file_database_geopackage,
            li_gml=self.li_gml,
            li_gxt=self.li_gxt,
            li_kml=self.li_kml,
            li_shapefiles=self.li_shapefiles,
            li_mapinfo_tab=self.li_mapinfo_tab,
            li_geojson=self.li_geojson,
            # options
            opt_analyze_cdao=self.wdg_tab_files.cbx_dxf.isChecked(),
            opt_analyze_esri_filegdb=self.wdg_tab_files.cbx_egdb.isChecked(),
            opt_analyze_geopackage=self.wdg_tab_files.cbx_gpkg.isChecked(),
            opt_analyze_geojson=self.wdg_tab_files.cbx_geoj.isChecked(),
            opt_analyze_gml=self.wdg_tab_files.cbx_gml.isChecked(),
            opt_analyze_gxt=self.wdg_tab_files.cbx_gxt.isChecked(),
            opt_analyze_kml=self.wdg_tab_files.cbx_kml.isChecked(),
            opt_analyze_mapinfo_tab=self.wdg_tab_files.cbx_tab.isChecked(),
            opt_analyze_raster=self.wdg_tab_files.cbx_rast.isChecked(),
            opt_analyze_shapefiles=self.wdg_tab_files.cbx_shp.isChecked(),
            opt_analyze_spatialite=self.wdg_tab_files.cbx_spadb.isChecked(),
            # progress
            progress_reporter=self._progress_reporter,
            # misc
            opt_quick_fail=self.wdg_settings.cbx_quick_fail.isChecked(),
            opt_hash_features=self.wdg_settings.get_hash_features(),
        )

        # sheets and progress bar
        total_files = geofiles_processor.count_files_to_process()
        self.prg_layers.setMaximum(total_files)

        # launch processing in a background thread
        self._enable_cancel_button(True)
        self._proc_thread = QThread(self)
        self._proc_worker = ProcessingWorker(
            geofiles_processor,
            tracking_scope=folder_scope(target_folder) if tracking["enabled"] else None,
            database_path=tracking["database_path"],
        )
        self._proc_worker.moveToThread(self._proc_thread)
        self._proc_thread.started.connect(self._proc_worker.run)
        self._tracking_summary = ""
        self._proc_worker.tracking_ended.connect(self._on_tracking_ended)
        self._proc_worker.finished.connect(self._on_files_processing_finished)
        self._proc_worker.error.connect(self._on_processing_error)
        self._proc_worker.canceled.connect(self._on_processing_canceled)
        self._proc_worker.finished.connect(self._proc_thread.quit)
        self._proc_worker.error.connect(self._proc_thread.quit)
        self._proc_worker.canceled.connect(self._proc_thread.quit)
        self._proc_worker.finished.connect(self._proc_worker.deleteLater)
        self._proc_worker.error.connect(self._proc_worker.deleteLater)
        self._proc_worker.canceled.connect(self._proc_worker.deleteLater)
        self._proc_thread.finished.connect(self._proc_thread.deleteLater)
        self._proc_thread.finished.connect(self._clear_proc_thread_ref)
        self._proc_thread.start()

    def _offer_output(self) -> None:
        """Offer to open the output of the run that just ended, and open it right
        away if the settings ask for it."""
        self.btn_open_output.setVisible(True)
        if self.wdg_settings.cbx_open_output.isChecked():
            self._open_output()

    def _browse_output(self) -> None:
        """Pick where to write the output: a .xlsx file for a workbook, a folder for
        the other formats."""
        current = self.lne_outxl_filename.text().strip()
        start = current or str(Path.home())
        if self.get_selected_output_format() == OutputFormats.excel:
            output_path, _ = QFileDialog.getSaveFileName(
                self,
                self.tr("Pick the output workbook"),
                start,
                self.tr("Excel workbook (*.xlsx)"),
            )
        else:
            output_path = QFileDialog.getExistingDirectory(
                self, self.tr("Pick the output folder"), start
            )
        # canceled by the user: nothing to change
        if output_path:
            self.lne_outxl_filename.setText(
                str(
                    match_output_path_to_format(
                        output_path=Path(output_path),
                        output_format=self.get_selected_output_format(),
                    )
                )
            )

    def _open_output(self) -> None:
        """Open the inventory output (Excel file or JSON folder) with the
        desktop's default application."""
        output_path = self.serializer.output_path.resolve()
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(output_path))):
            logger.warning(f"Opening {output_path} failed.")

    def _prefill_publish_input_folder(self) -> None:
        """Point the Publish tab to the output of an export it can publish, so that
        publishing it is the next step."""
        if getattr(self.serializer, "flavor", None) == JsonFlavors.udata:
            self.wdg_tab_publish.set_publish_target(PublishTargets.udata.value)
        elif isinstance(self.serializer, MetadatasetSerializerIso19139):
            self.wdg_tab_publish.set_publish_target(PublishTargets.geonetwork.value)
        else:
            return
        self.wdg_tab_publish.set_input_folder(
            str(absolute_path(self.serializer.output_path))
        )

    def _on_files_processing_finished(self, total_files: int) -> None:
        """React to a successful files processing run.

        Args:
            total_files: number of files processed.
        """
        self._offer_output()
        self._prefill_publish_input_folder()
        self._notify_run_end(
            title=self.tr("DicoGIS analysis ended"),
            message=self._with_tracking_summary(
                self.tr("{count} files processed.").format(
                    count=format_number(total_files)
                )
            ),
        )
        self._enable_processing_controls()

    def _on_tracking_ended(self, changes: list[DatasetChange]) -> None:
        """Keep the changes since the last inventory for the end of the run.

        Args:
            changes: status of each dataset of the tracked scan
        """
        labels = {
            TrackingStatus.NEW: self.tr("{count} new"),
            TrackingStatus.MODIFIED: self.tr("{count} modified"),
            TrackingStatus.MOVED: self.tr("{count} moved"),
            TrackingStatus.GONE: self.tr("{count} gone"),
            TrackingStatus.TOUCHED: self.tr("{count} touched"),
            TrackingStatus.UNCHANGED: self.tr("{count} unchanged"),
            TrackingStatus.ERROR: self.tr("{count} in error"),
        }
        counts = Counter(change.status for change in changes)
        summary = ", ".join(
            label.format(count=format_number(counts[status]))
            for status, label in labels.items()
            if counts[status]
        )
        self._tracking_summary = self.tr("Since the last inventory: {summary}.").format(
            summary=summary or self.tr("no dataset")
        )
        logger.info(self._tracking_summary)
        self.set_status_message(self._tracking_summary)

    def _with_tracking_summary(self, message: str) -> str:
        """Add the changes since the last inventory to the summary of a run.

        Args:
            message: summary of the run

        Returns:
            the summary, followed by the changes when the run was tracked
        """
        if not self._tracking_summary:
            return message
        return f"{message} {self._tracking_summary}"

    def _notify_run_end(self, title: str, message: str) -> None:
        """Tell that a run ended: run_finished for a host application, and a system
        notification when DicoGIS runs on its own. Inside QGIS, QGIS's message bar
        is the place for it, not a notification of the system.

        Args:
            title: notification title
            message: summary of the run
        """
        self.run_finished.emit(message)
        if qgis_application_is_running():
            return
        send_system_notify(
            notification_title=title,
            notification_message=message,
            notification_sound=self.wdg_settings.cbx_end_process_notification_sound.isChecked(),
        )

    def _on_processing_canceled(self) -> None:
        """React to a processing run interrupted by the user.

        Whatever was processed before the cancellation has still been written
        to the output file, so it's offered rather than silently discarded.
        """
        logger.info("Processing canceled by the user.")
        self.prg_layers.setValue(0)
        self._enable_processing_controls()
        self.set_status_message(
            self.tr("Processing canceled. Partial results were saved to the output.")
        )

    def process_db(self, sgbd_reader: ReadPostGIS) -> None:
        """Launch PostGIS DB analysis in a background worker.

        Args:
            sgbd_reader: PostGIS georeader
        """
        logger.info("Start processing PostGIS tables...")

        pg_service_name = self.wdg_tab_database.get_selected_pg_service()

        # output path (default name unless the user typed one) and serializer
        self._fill_default_output_name(pg_services=[pg_service_name])
        tracking = self.wdg_settings.get_tracking_kwargs()
        self._build_serializer(
            Path(self.lne_outxl_filename.text()),
            InventoryContext(
                interface="dicogis-gui",
                pg_services=[pg_service_name],
                pg_excluded_schemas=list(
                    parse_schemas(self.wdg_tab_database.get_excluded_schemas())
                ),
                language=self.get_selected_language(),
                opt_quick_fail=self.wdg_settings.cbx_quick_fail.isChecked(),
                opt_tracking=tracking["enabled"],
            ),
        )
        self.serializer.pre_serializing(has_sgbd=1)

        self._progress_reporter = QtProgressReporter(self)
        self._progress_reporter.message_changed.connect(self.set_status_message)
        self._progress_reporter.progress_incremented.connect(self.prg_layers.setValue)
        self._progress_reporter.total_changed.connect(self.prg_layers.setMaximum)

        self._proc_thread = QThread(self)
        self._proc_worker = PostgisProcessingWorker(
            sgbd_reader=sgbd_reader,
            serializer=self.serializer,
            progress_reporter=self._progress_reporter,
            tracking_scope=(
                pg_service_scope(pg_service_name) if tracking["enabled"] else None
            ),
            database_path=tracking["database_path"],
        )
        self._enable_cancel_button(True)
        self._proc_worker.moveToThread(self._proc_thread)
        self._proc_thread.started.connect(self._proc_worker.run)
        self._tracking_summary = ""
        self._proc_worker.tracking_ended.connect(self._on_tracking_ended)
        self._proc_worker.finished.connect(self._on_db_processing_finished)
        self._proc_worker.error.connect(self._on_processing_error)
        self._proc_worker.canceled.connect(self._on_processing_canceled)
        self._proc_worker.finished.connect(self._proc_thread.quit)
        self._proc_worker.error.connect(self._proc_thread.quit)
        self._proc_worker.canceled.connect(self._proc_thread.quit)
        self._proc_worker.finished.connect(self._proc_worker.deleteLater)
        self._proc_worker.error.connect(self._proc_worker.deleteLater)
        self._proc_worker.canceled.connect(self._proc_worker.deleteLater)
        self._proc_thread.finished.connect(self._proc_thread.deleteLater)
        self._proc_thread.finished.connect(self._clear_proc_thread_ref)
        self._proc_thread.start()

    def _clear_proc_thread_ref(self) -> None:
        """Drop the reference to the finished processing thread."""
        self._proc_thread = None

    def _on_db_processing_finished(self, total_layers: int) -> None:
        """React to a successful PostGIS processing run.

        Args:
            total_layers: number of PostGIS tables processed.
        """
        self._offer_output()
        self._prefill_publish_input_folder()
        self._notify_run_end(
            title=self.tr("DicoGIS analysis ended"),
            message=self._with_tracking_summary(
                self.tr("{count} PostGIS tables processed.").format(
                    count=format_number(total_layers)
                )
            ),
        )
        self._enable_processing_controls()

    def _prepare_publication(self) -> partial:
        """Bind the publication to what's in the form: widgets can only be read here,
        in the GUI thread.

        Returns:
            publication function of the selected catalog, still waiting for its
            progress_reporter and http_client arguments
        """
        tab = self.wdg_tab_publish
        input_folder = Path(tab.get_input_folder())
        if tab.get_publish_target() == PublishTargets.geonetwork:
            return partial(
                geonetwork.publish_metadata_folder,
                input_folder=input_folder,
                url_base=tab.get_geonetwork_url_base(),
                group=tab.get_geonetwork_group(),
                # the authentication configuration of QGIS replaces them
                credentials=(
                    None
                    if tab.get_geonetwork_authcfg()
                    else geonetwork.GeonetworkCredentials(
                        tab.get_geonetwork_username(), tab.get_geonetwork_password()
                    )
                ),
                portal=tab.get_geonetwork_portal(),
                categories=tab.get_geonetwork_categories(),
                update_mode=tab.get_geonetwork_update_mode(),
                publish_to_all=tab.cbx_geonetwork_publish_to_all.isChecked(),
                reject_if_invalid=tab.cbx_geonetwork_reject_if_invalid.isChecked(),
                timeout=self.wdg_settings.get_publish_timeout(),
            )
        return partial(
            udata.publish_metadata_folder,
            input_folder=input_folder,
            udata_api_key=tab.get_udata_api_key(),
            udata_api_url_base=tab.get_udata_api_url_base(),
            udata_api_version=tab.get_udata_api_version(),
            udata_organization_id=tab.get_udata_organization_id(),
            timeout=self.wdg_settings.get_publish_timeout(),
            verbose=True,
        )

    def _confirm_publication(self) -> bool:
        """Recap what's about to be sent to the catalog and ask to go on: what a
        catalog receives can't be undone from DicoGIS.

        The default button is Cancel when records already published may be
        overwritten or made visible to everyone.

        Returns:
            True if the user confirmed the publication
        """
        tab = self.wdg_tab_publish
        input_folder = Path(tab.get_input_folder())
        risky = False
        if tab.get_publish_target() == PublishTargets.geonetwork:
            catalog_name, catalog_url = "GeoNetwork", tab.get_geonetwork_url_base()
            files_count = len(list(input_folder.glob("*.xml")))
            details = [
                self.tr("Catalog: {url}").format(url=catalog_url),
                self.tr("Metadata folder: {folder}").format(folder=input_folder),
            ]
            if tab.get_geonetwork_update_mode() == GeonetworkUpdateModes.overwrite:
                risky = True
                details.append(
                    self.tr("Records already in the catalog will be overwritten.")
                )
            else:
                details.append(
                    self.tr(
                        "Records already in the catalog: only their empty fields "
                        "will be filled."
                    )
                )
            if tab.cbx_geonetwork_publish_to_all.isChecked():
                risky = True
                details.append(self.tr("Records will be visible to everyone."))
        else:
            catalog_name, catalog_url = "uData", tab.get_udata_api_url_base()
            files_count = len(list(input_folder.glob("*.json")))
            details = [
                self.tr("Catalog: {url}").format(url=catalog_url),
                self.tr("Metadata folder: {folder}").format(folder=input_folder),
            ]

        confirmation = QMessageBox(self)
        confirmation.setWindowTitle(self.tr("Confirm the publication"))
        confirmation.setIcon(
            QMessageBox.Icon.Warning if risky else QMessageBox.Icon.Question
        )
        confirmation.setText(
            self.tr("Publish {count} metadata files to {catalog}?").format(
                count=format_number(files_count), catalog=catalog_name
            )
        )
        confirmation.setInformativeText("\n".join(details))
        # a button of its own rather than a renamed Yes: QMessageBox gives back their
        # default text to its standard buttons when the language changes
        publish_button = confirmation.addButton(
            self.tr("Publish"), QMessageBox.ButtonRole.AcceptRole
        )
        cancel_button = confirmation.addButton(QMessageBox.StandardButton.Cancel)
        confirmation.setDefaultButton(cancel_button if risky else publish_button)
        confirmation.setEscapeButton(cancel_button)
        confirmation.exec()
        return confirmation.clickedButton() is publish_button

    def process_publish(self) -> None:
        """Launch the publication in the background: in a QgsTask inside QGIS, the way
        it expects long operations to run, in a worker thread otherwise."""
        self.prg_layers.setRange(0, 0)  # indeterminate mode while fetching the catalog
        self.set_status_message(self.tr("Publishing..."))
        self.wdg_tab_publish.clear_report()
        self._enable_cancel_button(True)

        publication = self._prepare_publication()
        if qgis_application_is_running():
            self._start_publish_task(publication)
        else:
            self._start_publish_worker(publication)

    def _start_publish_task(self, publication: partial) -> None:
        """Hand the publication over to the task manager of QGIS.

        Args:
            publication: see _prepare_publication()
        """
        # needs QGIS: can't be imported any earlier
        from dicogis.publishing.qgis_task import start_publish_task

        authcfg = (
            self.wdg_tab_publish.get_geonetwork_authcfg()
            if self.wdg_tab_publish.get_publish_target() == PublishTargets.geonetwork
            else None
        )

        def _run(
            progress_reporter: ProgressReporter, feedback: object
        ) -> PublishReport:
            return publication(
                progress_reporter=progress_reporter,
                http_client=get_http_client(authcfg=authcfg, feedback=feedback),
            )

        self._publish_task = start_publish_task(
            self.tr("Publishing DicoGIS metadata"),
            _run,
            self._on_publish_finished,
            self._on_processing_error,
        )
        self._progress_reporter = self._publish_task.progress_reporter
        self._publish_task.progressChanged.connect(self._on_publish_task_progress)

    def _on_publish_task_progress(self, percentage: float) -> None:
        """React to the progress of the QgsTask.

        Args:
            percentage: progress of the task
        """
        self.prg_layers.setRange(0, 100)
        self.prg_layers.setValue(int(percentage))

    def _start_publish_worker(self, publication: partial) -> None:
        """Run the publication in a worker thread.

        Args:
            publication: see _prepare_publication()
        """
        self._progress_reporter = QtProgressReporter(self)
        self._progress_reporter.total_changed.connect(self._on_publish_total_known)
        self._progress_reporter.progress_incremented.connect(self._on_publish_progress)

        self._proc_thread = QThread(self)
        self._proc_worker = PublishWorker(
            publish_function=partial(
                publication, progress_reporter=self._progress_reporter
            )
        )
        self._proc_worker.moveToThread(self._proc_thread)
        self._proc_thread.started.connect(self._proc_worker.run)
        self._proc_worker.finished.connect(self._on_publish_finished)
        self._proc_worker.error.connect(self._on_processing_error)
        self._proc_worker.finished.connect(self._proc_thread.quit)
        self._proc_worker.error.connect(self._proc_thread.quit)
        self._proc_worker.finished.connect(self._proc_worker.deleteLater)
        self._proc_worker.error.connect(self._proc_worker.deleteLater)
        self._proc_thread.finished.connect(self._proc_thread.deleteLater)
        self._proc_thread.finished.connect(self._clear_proc_thread_ref)
        self._proc_thread.start()

    def _on_publish_total_known(self, files_total: int) -> None:
        """Leave the indeterminate mode, now that the catalog has answered.

        Args:
            files_total: total number of files to examine.
        """
        self.prg_layers.setRange(0, files_total)

    def _on_publish_progress(self, files_done: int) -> None:
        """React to a publication progress update.

        Args:
            files_done: number of files already examined.
        """
        self.prg_layers.setValue(files_done)
        self.set_status_message(
            self.tr("Publishing: {done}/{total}").format(
                done=format_number(files_done),
                total=format_number(self.prg_layers.maximum()),
            )
        )

    def _on_publish_finished(self, report: PublishReport) -> None:
        """React to a successful publication run.

        Args:
            report: outcome of the publication run.
        """
        self.prg_layers.setRange(0, max(report.total, 1))
        self.prg_layers.setValue(report.total)
        summary = self.tr(
            "{published} published, {ignored} ignored, {failed} failed."
        ).format(
            published=format_number(report.published),
            ignored=format_number(report.ignored),
            failed=format_number(report.failed),
        )
        if report.up_to_date:
            summary += " " + self.tr("{up_to_date} already complete.").format(
                up_to_date=format_number(report.up_to_date)
            )
        self.set_status_message(
            (
                self.tr("Publication canceled: {summary}").format(summary=summary)
                if report.canceled
                else summary
            ),
            (
                StatusLevel.WARNING
                if report.canceled or report.failed
                else StatusLevel.INFO
            ),
        )
        self.wdg_tab_publish.show_report(report)
        self._notify_run_end(
            title=self.tr("DicoGIS publication ended"),
            message=summary,
        )
        self._enable_processing_controls()

    def _missing_publish_field(self) -> tuple[str, QWidget] | None:
        """Look for what prevents from publishing to the selected catalog.

        Returns:
            message telling what's wrong and the field to fill, None if the form is
            complete
        """
        tab = self.wdg_tab_publish
        if not tab.get_input_folder():
            return self.tr("No folder selected."), tab.lne_input_folder

        if tab.get_publish_target() == PublishTargets.udata:
            if not tab.get_udata_api_key():
                return (
                    self.tr("A uData API key is required to publish."),
                    tab.lne_udata_api_key,
                )
            return None

        if not tab.get_geonetwork_url_base():
            return (
                self.tr("A GeoNetwork URL is required to publish."),
                tab.lne_geonetwork_url_base,
            )
        if not tab.get_geonetwork_group().isdigit():
            return (
                self.tr(
                    "GeoNetwork requires the numeric identifier of a group to publish."
                ),
                tab.lne_geonetwork_group,
            )
        if not tab.get_geonetwork_authcfg() and not (
            tab.get_geonetwork_username() and tab.get_geonetwork_password()
        ):
            return (
                self.tr("A GeoNetwork username and password are required to publish."),
                tab.lne_geonetwork_username
                if not tab.get_geonetwork_username()
                else tab.lne_geonetwork_password,
            )
        return None

    def _show_form_error(
        self, tab: QWidget, message: str, field: QWidget | None = None
    ) -> bool:
        """Tell a mistake the user can fix in the tab holding it, and in the status.

        Args:
            tab: tab holding the faulty field (FormErrorsMixin)
            message: what's wrong and how to fix it
            field: faulty field, focused once the tab is enabled again

        Returns:
            False, for the checks to return it
        """
        tab.show_form_error(message, field)
        self.set_status_message(message, StatusLevel.ERROR)
        return False

    def check_fields(self, tab_data_type: int) -> bool:
        """Check if required form fields are not empty.

        Args:
            tab_data_type: form's tab to check

        Returns:
            True if everything is OK
        """
        if tab_data_type == TAB_FILES:
            tab = self.wdg_tab_files
            if not len(tab.get_target_path()):
                return self._show_form_error(
                    tab, self.tr("No folder selected."), tab.lne_target
                )
            if not Path(tab.get_target_path()).is_dir():
                return self._show_form_error(
                    tab,
                    self.tr("This folder doesn't exist: {folder}").format(
                        folder=tab.get_target_path()
                    ),
                    tab.lne_target,
                )

            # check if at least a format has been choosen. Every value of
            # get_filters_state() is a format filter, so testing them all
            # keeps this in sync when a format is added - enumerating them
            # by hand had already let "opt_gxt" be forgotten.
            if not any(tab.get_filters_state().values()):
                return self._show_form_error(
                    tab, self.tr("No format selected."), tab.cbx_shp
                )

        elif tab_data_type == TAB_DATABASE:
            if not self.wdg_tab_database.get_selected_pg_service():
                return self._show_form_error(
                    self.wdg_tab_database,
                    self.tr("A PostgreSQL service is required."),
                    self.wdg_tab_database.cbb_pg_services,
                )

        elif tab_data_type == TAB_PUBLISH:
            if missing := self._missing_publish_field():
                return self._show_form_error(self.wdg_tab_publish, *missing)

        # no error detected: let's test connection
        logger.info("Required fields are OK.")

        return True

    def test_connection(self) -> ReadPostGIS | None:
        """Test database connection.

        Returns:
            Optional[ReadPostGIS]: PostGIS reader or None
        """
        # testing connection settings
        sgbd_reader = ReadPostGIS(
            service=self.wdg_tab_database.get_selected_pg_service(),
            views_included=self.wdg_tab_database.get_views_enabled(),
            excluded_schemas=self.wdg_tab_database.get_excluded_schemas(),
            localized_strings=self.localized_strings,
            hash_features=self.wdg_settings.get_hash_features(),
        )
        sgbd_reader.get_connection()

        # check connection state
        if sgbd_reader.conn is None:
            fail_reason = sgbd_reader.db_connection.state_msg
            self.set_status_message(
                self.tr("Connection failed: {reason}").format(reason=fail_reason),
                StatusLevel.ERROR,
            )
            logger.error(f"PostGIS connection failed: {fail_reason}.")
            self.wdg_tab_database.show_form_error(
                self.tr("Connection failed: {reason}").format(reason=fail_reason),
                self.wdg_tab_database.cbb_pg_services,
            )
            return None

        self.set_status_message(
            self.tr("{count} tables found in the PostGIS database.").format(
                count=format_number(len(sgbd_reader.layers()))
            )
        )

        return sgbd_reader

    # =================================================================================
    # -- Accessors used by OptionsManager -----------------------------------------------

    def get_selected_language(self) -> str:
        """Return the currently selected language code."""
        return self.cbb_lang.currentData()

    def set_selected_language(self, language_code: str) -> None:
        """Select a language and retranslate the UI.

        Args:
            language_code: 2 letters language code (EN, FR, ES)
        """
        index = self.cbb_lang.findData(language_code.upper())
        if index >= 0:
            self.cbb_lang.setCurrentIndex(index)

    def get_selected_output_format(self) -> OutputFormats:
        """Return the currently selected output format."""
        return OutputFormats(self.cbb_output_format.currentData())

    def set_selected_output_format(self, output_format: str) -> None:
        """Select an output format. Unknown values are logged and ignored.

        Args:
            output_format: output format (see OutputFormats: excel, json, udata)
        """
        if self._output_format_imposed:
            return
        index = self.cbb_output_format.findData(output_format.strip().lower())
        if index < 0:
            logger.warning(
                f"Unsupported output format: '{output_format}'. "
                f"Supported: {', '.join(f.value for f in OutputFormats)}."
            )
            return
        self.cbb_output_format.setCurrentIndex(index)

    def output_format_imposed(self) -> bool:
        """Tell whether the output format is imposed by its environment variable.

        Returns:
            True if DICOGIS_OUTPUT_FORMAT gives it: not to save
        """
        return self._output_format_imposed

    def get_window_geometry(self) -> str:
        """Return the size and position of the window, for options.ini.

        Returns:
            geometry, encoded in base64
        """
        return bytes(self.saveGeometry().toBase64()).decode("ascii")

    def set_window_geometry(self, geometry: str) -> None:
        """Restore the size and position of the window. Qt keeps it on a screen
        still there, so a geometry saved on a missing screen does no harm.

        Args:
            geometry: geometry from get_window_geometry()
        """
        if geometry and not self.restoreGeometry(
            QByteArray.fromBase64(geometry.encode("ascii"))
        ):
            logger.warning("Invalid window geometry in options.ini: ignored.")

    def get_active_tab_index(self) -> int:
        """Return the currently active tab index."""
        return self.tab_main.currentIndex()

    def set_active_tab_index(self, index: int) -> None:
        """Select the active tab by index.

        Args:
            index: tab index to select. An index of a tab removed since the
                options were saved (Settings, Credits) selects the first one.
        """
        index = int(index)
        self.tab_main.setCurrentIndex(
            index if 0 <= index < self.tab_main.count() else 0
        )

    # =================================================================================

    def _is_running(self) -> bool:
        """Tell whether a scan, an analysis or a publication is running.

        Returns:
            True if an operation is running
        """
        return self._publish_task is not None or any(
            thread is not None and thread.isRunning()
            for thread in (self._scan_thread, self._proc_thread)
        )

    def _confirm_quit(self) -> bool:
        """Ask whether to stop the running operation to quit.

        Returns:
            True if the user chose to stop it and quit
        """
        confirmation = QMessageBox(self)
        confirmation.setWindowTitle(self.tr("Quit DicoGIS"))
        confirmation.setIcon(QMessageBox.Icon.Warning)
        confirmation.setText(self.tr("A processing is running."))
        confirmation.setInformativeText(
            self.tr(
                "Stop it and quit DicoGIS? What's already processed stays in the "
                "output."
            )
        )
        quit_button = confirmation.addButton(
            self.tr("Stop and quit"), QMessageBox.ButtonRole.DestructiveRole
        )
        keep_button = confirmation.addButton(
            self.tr("Continue the processing"), QMessageBox.ButtonRole.RejectRole
        )
        confirmation.setDefaultButton(keep_button)
        confirmation.setEscapeButton(keep_button)
        confirmation.exec()
        return confirmation.clickedButton() is quit_button

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        """Pick the red of the errors again when the theme changes: a label with a
        palette of its own isn't told.

        Args:
            event: change event
        """
        # the window, with no palette of its own, gets it as PaletteChange
        if event.type() in (
            QEvent.Type.ApplicationPaletteChange,
            QEvent.Type.PaletteChange,
        ):
            refresh_error_colors(self)
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt override
        """Ensure background threads are stopped before the window closes.

        A running operation is only stopped once the user confirmed it.

        quit() only asks a thread's event loop to return, which a worker
        blocked in its own run() never reaches: without the cancellation
        request below, closing during a scan or an analysis froze the window
        for the whole timeout and still left the thread running.
        """
        if self._is_running() and not self._confirm_quit():
            event.ignore()
            return

        # where and how large the window was, for the next start
        self.settings.save_window_geometry(self)

        if self._progress_reporter is not None:
            self._progress_reporter.request_cancel()

        for thread in (self._scan_thread, self._proc_thread):
            if thread is not None and thread.isRunning():
                thread.quit()
                thread.wait(3000)

        self._remove_qt_translators()
        super().closeEvent(event)
