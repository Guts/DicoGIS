#! python3  # noqa: E265

"""
Name:         ui_language
Purpose:      Language of the GUI at opening.

Inside QGIS, DicoGIS speaks the language of QGIS; standalone, the one chosen last
time, else the one of the system. DICOGIS_UI_LANGUAGE imposes it in both cases. The
language switcher still changes it afterwards.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging

# project
from dicogis.constants import AvailableLocales
from dicogis.ui.imposed_settings import get_env_value
from dicogis.ui.qt_compat.QtCore import QLocale
from dicogis.utils.qgis_runtime import qgis_locale


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

UI_LANGUAGE_ENV_VAR = "DICOGIS_UI_LANGUAGE"
DEFAULT_LANGUAGE = AvailableLocales.english.value

# ##############################################################################
# ########## Functions #############
# ##################################


def supported_language(locale_name: str | None) -> str | None:
    """Language of the GUI matching a locale or a language code.

    Args:
        locale_name: locale (fr_FR, fr-FR) or language code (fr, FR)

    Returns:
        the 2 letters code of a language of the GUI (FR), None if it has none
    """
    if not locale_name:
        return None
    code = locale_name.strip()[:2].upper()
    return code if AvailableLocales.has_value(code) else None


def startup_language(saved_language: str | None = None) -> str:
    """Language of the GUI at opening.

    Args:
        saved_language: language saved in options.ini, None at first use

    Returns:
        2 letters code of a language of the GUI (EN, FR, ES)
    """
    if imposed := get_env_value(UI_LANGUAGE_ENV_VAR):
        if language := supported_language(imposed):
            return language
        logger.warning(
            f"{UI_LANGUAGE_ENV_VAR}={imposed}: language not available, ignored."
        )

    # inside QGIS: the language of QGIS, when DicoGIS has it
    if language := supported_language(qgis_locale()):
        return language

    return (
        supported_language(saved_language)
        or supported_language(QLocale.system().name())
        or DEFAULT_LANGUAGE
    )
