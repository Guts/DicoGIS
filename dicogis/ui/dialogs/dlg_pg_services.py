#! python3  # noqa: E265


"""
Name:         PgServicesDialog
Purpose:      Dialog editing the PostgreSQL connection services (pg_service.conf),
              with the editor of pgserviceparser.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from importlib.util import find_spec
from pathlib import Path

# project
from dicogis.ui.qt_compat import QT_API, uic
from dicogis.ui.qt_compat.QtWidgets import QDialog, QWidget
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Functions #############
# ##################################


def pg_service_editor_available() -> bool:
    """Tell whether the editor of pgserviceparser can run next to the GUI.

    pgserviceparser.gui takes its widgets from qgis.PyQt as soon as the QGIS bindings
    are importable, even outside QGIS, where DicoGIS runs on PyQt6: on such a
    machine (system Python with the QGIS bindings, OSGeo4W shell...) the editor would
    mix two Qt bindings. Checked without importing anything.

    Returns:
        True inside QGIS, or when the QGIS bindings aren't importable
    """
    return QT_API == "qgis" or find_spec("qgis") is None


# ##############################################################################
# ########## Classes ###############
# ##################################


class PgServicesDialog(QDialog):
    """Dialog editing the PostgreSQL connection services: create, rename, copy,
    remove, change their settings. The editor writes to pg_service.conf, the file
    libpq, QGIS and DicoGIS read, as it goes: no Cancel to offer.

    Only to open once pg_service_editor_available() said so.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Initialize the dialog.

        Args:
            parent: the parent widget.
        """
        super().__init__(parent)
        uic.loadUi(
            Utilities().resolve_internal_path(
                internal_path=Path("ui/dialogs/dlg_pg_services.ui")
            ),
            self,
        )
        self.bbx_close.rejected.connect(self.reject)
        self.setWindowTitle(self.tr("PostgreSQL services"))


# #############################################################################
# ##### Stand alone program ########
# ##################################

if __name__ == "__main__":
    """To test"""
    import sys

    from dicogis.ui.qt_compat.QtWidgets import QApplication

    app = QApplication(sys.argv)
    if pg_service_editor_available():
        PgServicesDialog().exec()
