#! python3  # noqa: E265

"""
Name:         qgis_auth_select
Purpose:      Selector of the authentication configurations of QGIS.

Imports QGIS: to be imported only once running inside QGIS. Out of dicogis.ui, whose
modules can't import a Qt binding, QGIS included, even lazily.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# 3rd party
from qgis.gui import QgsAuthConfigSelect
from qgis.PyQt.QtWidgets import QWidget


# ##############################################################################
# ########## Functions #############
# ##################################


def create_auth_config_select(parent: QWidget) -> QgsAuthConfigSelect:
    """Create the selector of an authentication configuration of QGIS: it lists the
    configurations, edits and adds them, rather than typing an identifier.

    Args:
        parent: widget holding it

    Returns:
        the selector; its `selectedConfigIdChanged` signal gives the identifier
    """
    return QgsAuthConfigSelect(parent)
