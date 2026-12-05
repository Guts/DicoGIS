#! python3  # noqa: E265

"""
Name:         form_errors
Purpose:      Errors of a form told in the form, rather than in a message box.

A mistake the user can fix (a folder missing, a field left empty...) is told where it
is: in the label lbl_form_error at the top of the tab, in red and prefixed so the color
isn't the only cue, and in the accessible description of the faulty field, which gets the
focus. The error goes as soon as the form is edited.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# project
from dicogis.ui.error_color import set_error_color
from dicogis.ui.qt_compat.QtCore import QCoreApplication
from dicogis.ui.qt_compat.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QLineEdit,
    QWidget,
)


# ##############################################################################
# ########## Classes ###############
# ##################################


class FormErrorsMixin:
    """Inline errors of a tab whose .ui file holds a hidden QLabel named
    lbl_form_error. Call `clear_form_error_on_edit()` once the form is loaded."""

    _error_field: QWidget | None = None

    def show_form_error(self, message: str, field: QWidget | None = None) -> None:
        """Tell an error in the form.

        Args:
            message: what's wrong and how to fix it, translated
            field: faulty field, to give the focus to (see focus_form_error())
        """
        self.clear_form_error()
        self.lbl_form_error.setText(
            QCoreApplication.translate("FormErrors", "Error: {message}").format(
                message=message
            )
        )
        set_error_color(self.lbl_form_error, True)
        self.lbl_form_error.setVisible(True)
        self._error_field = field
        if field is not None:
            field.setAccessibleDescription(message)

    def focus_form_error(self) -> None:
        """Give the focus to the faulty field, once the form is enabled again."""
        if self._error_field is not None:
            self._error_field.setFocus()

    def clear_form_error(self) -> None:
        """Remove the error told in the form."""
        self.lbl_form_error.clear()
        set_error_color(self.lbl_form_error, False)
        self.lbl_form_error.setVisible(False)
        if self._error_field is not None:
            self._error_field.setAccessibleDescription("")
            self._error_field = None

    def has_form_error(self) -> bool:
        """Tell whether an error is told in the form.

        Returns:
            True if an error is shown
        """
        return not self.lbl_form_error.isHidden()

    def clear_form_error_on_edit(self) -> None:
        """Remove the error as soon as a field of the form is edited."""
        for line_edit in self.findChildren(QLineEdit):
            line_edit.textEdited.connect(self.clear_form_error)
        for combo_box in self.findChildren(QComboBox):
            combo_box.activated.connect(self.clear_form_error)
        for button in self.findChildren(QAbstractButton):
            if button.isCheckable():
                button.clicked.connect(self.clear_form_error)
