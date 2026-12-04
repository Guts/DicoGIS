#! python3  # noqa: E265

"""
Name:         PgServicesWidget
Purpose:      Editor of the PostgreSQL connection services (pg_service.conf), from
              pgserviceparser.

Imported by uic when loading dlg_pg_services.ui only: importing pgserviceparser.gui
imports qgis.PyQt as soon as the QGIS bindings are importable, which
dlg_pg_services.pg_service_editor_available() checks first.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# 3rd party
from pgserviceparser.gui import PGServiceParserWidget

# project
from dicogis.ui.qt_compat.QtWidgets import QWidget


# ##############################################################################
# ########## Classes ###############
# ##################################


class PgServicesWidget(PGServiceParserWidget):
    """Editor of pgserviceparser, built like the widgets promoted in .ui files: uic
    passes the parent as first argument, which pgserviceparser takes for the path of
    pg_service.conf."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Edit the pg_service.conf file libpq uses (PGSERVICEFILE...).

        Args:
            parent: Qt parent widget
        """
        super().__init__(conf_file_path=None, parent=parent)
