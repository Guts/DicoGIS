#! python3  # noqa: E265


"""
Name:         AboutDialog
Purpose:      About dialog: version, credits, links, versions of the dependencies.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
import platform
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

# 3rd party
from lxml import __version__ as lxml_version
from openpyxl import __version__ as openpyxl_version

# project
from dicogis.__about__ import (
    __copyright__,
    __license__,
    __title__,
    __uri_homepage__,
    __uri_tracker__,
    __version__,
)
from dicogis.ui.qt_compat import uic
from dicogis.ui.qt_compat.QtCore import PYQT_VERSION_STR, qVersion
from dicogis.ui.qt_compat.QtGui import QPixmap
from dicogis.ui.qt_compat.QtWidgets import QApplication, QDialog, QWidget
from dicogis.ui.themed_icons import apply_icons
from dicogis.utils.environment import get_gdal_version, get_proj_version
from dicogis.utils.utils import Utilities


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Classes ###############
# ##################################


class AboutDialog(QDialog):
    """About dialog of DicoGIS."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Initialize the about dialog.

        Args:
            parent: the parent widget.
        """
        super().__init__(parent)
        utils = Utilities()
        uic.loadUi(
            utils.resolve_internal_path(internal_path=Path("ui/dialogs/dlg_about.ui")),
            self,
        )
        apply_icons(self)

        self.lbl_logo.setPixmap(
            QPixmap(
                str(utils.resolve_internal_path("bin/img") / "DicoGIS_logo_200px.png")
            ).scaledToWidth(120)
        )
        title_font = self.lbl_app_name.font()
        title_font.setPointSizeF(title_font.pointSizeF() * 1.5)
        title_font.setBold(True)
        self.lbl_app_name.setFont(title_font)

        for name, value in self.get_versions().items():
            self.wdg_versions.add_row(name, value)

        self.btn_copy_versions.clicked.connect(self.copy_versions)
        self.bbx_close.rejected.connect(self.reject)
        self.retranslate_ui()

    @staticmethod
    def get_versions() -> dict[str, str]:
        """Versions of DicoGIS, of its main dependencies and of the system.

        Returns:
            name -> version
        """
        # not a dependency of DicoGIS but of the GDAL bindings, which may be missing
        try:
            numpy_version = version("numpy")
        except PackageNotFoundError:
            numpy_version = "-"
        return {
            __title__: __version__,
            "GDAL": str(get_gdal_version()),
            "PROJ": str(get_proj_version()),
            "Qt": f"{qVersion()} (PyQt {PYQT_VERSION_STR})",
            "Python": platform.python_version(),
            "LXML": lxml_version,
            "OpenPyXL": openpyxl_version,
            "NumPy": numpy_version,
            "OS": platform.platform(),
        }

    def copy_versions(self) -> None:
        """Copy the versions to the clipboard, ready to paste in a bug report."""
        QApplication.clipboard().setText(
            "\n".join(
                f"- {name}: {value}" for name, value in self.get_versions().items()
            )
        )
        self.btn_copy_versions.setText(self.tr("Copied"))

    def retranslate_ui(self) -> None:
        """Update the dialog's texts for the currently active language."""
        self.setWindowTitle(self.tr("About DicoGIS"))
        self.lbl_app_name.setText(f"{__title__} {__version__}")
        self.lbl_description.setText(
            self.tr(
                "Inventory of the geographic datasets of a folder tree or of PostGIS "
                "databases, published to data catalogs."
            )
        )
        self.lbl_copyright.setText(
            self.tr("{copyright} - license {license}").format(
                copyright=__copyright__, license=__license__
            )
        )
        self.lbl_links.setText(
            " - ".join(
                f'<a href="{url}">{text}</a>'
                for url, text in (
                    (__uri_homepage__, self.tr("Documentation")),
                    (__uri_tracker__, self.tr("Report an issue")),
                    (f"{__uri_homepage__}misc/funding.html", self.tr("Support")),
                )
            )
        )
        self.grp_environment.setTitle(self.tr("Environment"))
        self.btn_copy_versions.setText(self.tr("Copy for a bug report"))
        self.wdg_versions.tbw_content.setAccessibleName(
            self.tr("Versions of DicoGIS and of its dependencies")
        )
        self.wdg_versions.tbw_content.setHorizontalHeaderLabels(
            [self.tr("Component"), self.tr("Version")]
        )


# #############################################################################
# ##### Stand alone program ########
# ##################################

if __name__ == "__main__":
    """To test"""
    import sys

    app = QApplication(sys.argv)
    dialog = AboutDialog()
    dialog.exec()
