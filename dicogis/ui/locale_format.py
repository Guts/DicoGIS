#! python3  # noqa: E265

"""
Name:         locale_format
Purpose:      Values shown in the language of the GUI.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# project
from dicogis.ui.qt_compat.QtCore import QLocale


# ##############################################################################
# ############ Globals ############
# #################################

# language of the GUI -> locale of its numbers
LOCALE_NAMES: dict[str, str] = {"EN": "en_GB", "FR": "fr_FR", "ES": "es_ES"}

# ##############################################################################
# ########## Functions #############
# ##################################


def format_number(number: int) -> str:
    """Write a number the way the language of the GUI does (12,345 / 12 345).

    Args:
        number: number to write

    Returns:
        the number, in the default locale, set by the main window
    """
    return QLocale().toString(number)
