#! python3  # noqa: E265


"""
Name:         Options Manager
Purpose:      Load & save settings of a parent module

Author:       Julien Moura (@geojulien)
"""

# #############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import configparser
import logging
import platform
from pathlib import Path
from typing import TYPE_CHECKING

from dicogis.utils.app_dir import adopt_legacy_file, get_config_dir
from dicogis.utils.check_path import check_path
from dicogis.utils.str2bool import str2bool


if TYPE_CHECKING:
    from dicogis.ui.mw_dicogis import DicoGIS


# #############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

# default location: the per-user settings folder of the OS, see get_config_dir()
DEFAULT_OPTIONS_FILEPATH = get_config_dir() / "options.ini"

# #############################################################################
# ############ Classes #############
# ##################################


class OptionsManager:
    def __init__(self, confile: str | Path | None = None):
        """
        Main window constructor
        Creates 1 frame and 2 labelled subframes

        Args:
            confile: path to the options.ini file to load/save. Defaults to
                DEFAULT_OPTIONS_FILEPATH (a per-platform user config folder).
        """
        self.confile = str(
            Path(confile).resolve()
            if confile
            else adopt_legacy_file(DEFAULT_OPTIONS_FILEPATH).resolve()
        )
        # first use or not
        if not check_path(
            input_path=self.confile,
            must_exists=True,
            must_be_a_file=True,
            must_be_readable=True,
            raise_error=False,
        ):
            logger.info("No options.ini file found. First use: welcome!")
            self.first_use = 1
        else:
            logger.info("Options.ini file found. ")
            self.first_use = 0

        # using safe parser
        self.config = configparser.ConfigParser()
        self.config.read(self.confile)

    def load_settings(self, parent: "DicoGIS") -> None:
        """load settings from last execution"""
        # the window first: closing before any run saves it alone
        parent.set_window_geometry(self.config.get("ui", "geometry", fallback=""))
        if not self.config.has_section("basics"):
            return

        # basics
        parent.set_selected_language(self.config.get("basics", "def_codelang"))
        parent.wdg_tab_files.listing_initial_folder_path = Path(
            self.config.get("basics", "def_rep")
        )
        parent.set_active_tab_index(int(self.config.get("basics", "def_tab")))
        # backward compatibility: older options.ini files predate the output format
        if output_format := self.config.get("basics", "output_format", fallback=""):
            parent.set_selected_output_format(output_format)
        # settings of the settings dialog: one key per setting in [basics], older
        # options.ini files lacking the newer ones
        parent.wdg_settings.set_settings(
            {
                key: self.config.get("basics", key)
                for key in parent.wdg_settings.get_settings()
                if self.config.has_option("basics", key)
            }
        )

        # interface settings
        parent.wdg_settings.set_ui_options(
            {
                "style": self.config.get("ui", "style", fallback=""),
                "color_scheme": self.config.get("ui", "color_scheme", fallback=""),
            }
        )

        # uData publication settings (backward compatibility: older options.ini files
        # predate the "udata" section)
        if self.config.has_section("udata"):
            parent.wdg_tab_publish.set_publish_options(
                {
                    "input_folder": self.config.get(
                        "udata", "input_folder", fallback=""
                    ),
                    "udata_api_url_base": self.config.get(
                        "udata", "api_url_base", fallback=""
                    ),
                    "udata_api_version": self.config.get(
                        "udata", "api_version", fallback=""
                    ),
                    "udata_organization_id": self.config.get(
                        "udata", "organization_id", fallback=""
                    ),
                }
            )

        # GeoNetwork publication settings (same backward compatibility)
        if self.config.has_section("geonetwork"):
            parent.wdg_tab_publish.set_publish_options(
                {
                    f"geonetwork_{key}": value
                    for key, value in self.config.items("geonetwork")
                }
            )
        parent.wdg_tab_publish.set_publish_options(
            {"publish_target": self.config.get("basics", "publish_target", fallback="")}
        )

        # filters
        parent.wdg_tab_files.set_filters_state(dict(self.config.items("filters")))

        # database settings
        last_used_pg_service = self.config.get("database", "last_used_pg_service")
        parent.wdg_tab_database.set_selected_pg_service(last_used_pg_service)
        parent.wdg_tab_database.set_views_enabled(
            bool(str2bool(self.config.get("database", "opt_views")))
        )
        parent.wdg_tab_database.set_excluded_schemas(
            self.config.get("database", "excluded_schemas", fallback="")
        )

        # log
        logger.info("Last options loaded")

    def save_window_geometry(self, parent: "DicoGIS") -> bool:
        """Save the size and position of the window only, when it closes: the other
        settings are saved at each run and when validated.

        Args:
            parent: main window

        Returns:
            True if saved
        """
        if not self.config.has_section("ui"):
            self.config.add_section("ui")
        self.config.set("ui", "geometry", parent.get_window_geometry())
        return self._write()

    def _set_database_settings(self, parent: "DicoGIS") -> None:
        """Set the settings of the Database tab, but the ones imposed by an
        environment variable.

        Args:
            parent: main window
        """
        database_tab = parent.wdg_tab_database
        self.config.set(
            "database", "last_used_pg_service", database_tab.get_selected_pg_service()
        )
        self.config.set("database", "opt_views", str(database_tab.get_views_enabled()))
        if "excluded_schemas" not in database_tab.imposed_settings():
            self.config.set(
                "database", "excluded_schemas", database_tab.get_excluded_schemas()
            )

    def save_settings(self, parent: "DicoGIS") -> bool:
        """save last options in order to make the next excution more easy"""

        # add sections (guard against re-running save_settings within the same
        # session, e.g. processing multiple times without recreating this
        # OptionsManager instance, which left self.first_use stale)
        for section_name in (
            "config",
            "basics",
            "filters",
            "database",
            "ui",
            "udata",
            "geonetwork",
        ):
            if not self.config.has_section(section_name):
                self.config.add_section(section_name)

        # config
        self.config.set("config", "DicoGIS_version", parent.package_about.__version__)
        self.config.set("config", "OS", platform.platform())

        # basics
        self.config.set("basics", "def_codelang", parent.get_selected_language())
        target_path = parent.wdg_tab_files.get_target_path()
        if target_path:
            self.config.set("basics", "def_rep", target_path)
        else:
            self.config.set(
                "basics",
                "def_rep",
                str(parent.wdg_tab_files.listing_initial_folder_path.resolve()),
            )
        self.config.set("basics", "def_tab", str(parent.get_active_tab_index()))
        if not parent.output_format_imposed():
            self.config.set(
                "basics", "output_format", parent.get_selected_output_format().value
            )

        # settings of the settings dialog, but the ones imposed by an environment
        # variable: the value saved before stays for when the variable is unset
        imposed_settings = parent.wdg_settings.imposed_settings()
        for key, value in parent.wdg_settings.get_settings().items():
            if key not in imposed_settings:
                self.config.set("basics", key, str(value))

        # interface settings
        self.config.set("ui", "geometry", parent.get_window_geometry())
        ui_options = parent.wdg_settings.get_ui_options()
        for key in ("style", "color_scheme"):
            if key not in imposed_settings:
                self.config.set("ui", key, ui_options[key])

        # publication settings (the API key and the password are never persisted,
        # for security), but the ones imposed by an environment variable
        imposed_publish_options = parent.wdg_tab_publish.imposed_settings()
        publish_options = {
            key: value
            for key, value in parent.wdg_tab_publish.get_publish_options().items()
            if key not in imposed_publish_options
        }
        for key, option_name in (
            ("input_folder", "input_folder"),
            ("udata_api_url_base", "api_url_base"),
            ("udata_api_version", "api_version"),
            ("udata_organization_id", "organization_id"),
        ):
            if key in publish_options:
                self.config.set("udata", option_name, publish_options[key])
        if "publish_target" in publish_options:
            self.config.set(
                "basics", "publish_target", publish_options["publish_target"]
            )
        # "%" would be read as an interpolation by the config parser
        for option_name, value in publish_options.items():
            if option_name.startswith("geonetwork_"):
                self.config.set(
                    "geonetwork",
                    option_name.removeprefix("geonetwork_"),
                    str(value).replace("%", "%%"),
                )

        # filters
        for key, value in parent.wdg_tab_files.get_filters_state().items():
            self.config.set("filters", key, str(int(value)))

        self._set_database_settings(parent)

        # proxy settings of former versions, never applied to the network requests
        self.config.remove_section("proxy")

        return self._write()

    def _write(self) -> bool:
        """Write the options to options.ini.

        Returns:
            True if written
        """
        Path(self.confile).parent.mkdir(parents=True, exist_ok=True)
        with Path(self.confile).open(mode="w", encoding="UTF-8") as configfile:
            try:
                self.config.write(configfile)
                logger.info(f"Options saved to {self.confile}")
                return True
            except Exception as err:
                logger.error(f"Options couldn't be saved because of: {err}")
                return False
