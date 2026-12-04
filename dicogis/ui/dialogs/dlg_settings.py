#! python3  # noqa: E265


"""
Name:         SettingsDialog
Purpose:      Dialog holding the settings of DicoGIS (File > Settings...).

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from pathlib import Path

# project
from dicogis.ui.qt_compat import uic
from dicogis.ui.qt_compat.QtWidgets import QDialog, QWidget
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Classes ###############
# ##################################


class SettingsDialog(QDialog):
    """Dialog holding the settings form.

    Created once with the main window, which reads the settings from its form
    (`wdg_settings`) when running: only its visibility follows the dialog.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Initialize the settings dialog.

        Args:
            parent: the parent widget.
        """
        super().__init__(parent)
        uic.loadUi(
            Utilities().resolve_internal_path(
                internal_path=Path("ui/dialogs/dlg_settings.ui")
            ),
            self,
        )
        self.bbx_ok_cancel.accepted.connect(self.accept)
        self.bbx_ok_cancel.rejected.connect(self.reject)
        self.retranslate_ui()

    def edit(self) -> bool:
        """Show the dialog and keep what's changed only if validated.

        The interface style and the debug logging are applied while editing, to
        see them: canceling puts the settings shown before back, which applies
        them back too.

        Returns:
            True if the settings were validated
        """
        export_options = self.wdg_settings.get_export_options()
        ui_options = self.wdg_settings.get_ui_options()
        if self.exec() == QDialog.DialogCode.Accepted:
            return True

        self.wdg_settings.set_export_options(export_options)
        self.wdg_settings.set_ui_options(ui_options)
        return False

    def retranslate_ui(self) -> None:
        """Update the dialog's texts for the currently active language."""
        self.setWindowTitle(self.tr("DicoGIS settings"))
        self.wdg_settings.retranslate_ui()


# #############################################################################
# ##### Stand alone program ########
# ##################################

if __name__ == "__main__":
    """To test"""
    import sys

    from dicogis.ui.qt_compat.QtWidgets import QApplication

    app = QApplication(sys.argv)
    dialog = SettingsDialog()
    dialog.edit()
