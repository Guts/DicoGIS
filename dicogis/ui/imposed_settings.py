#! python3  # noqa: E265

"""
Name:         imposed_settings
Purpose:      Settings an environment variable imposes over options.ini in the GUI.

A DICOGIS_* variable set in the environment imposes its setting: the widget shows its
value, locked, says which variable sets it, and the value isn't saved, options.ini
keeping its own for when the variable is unset. Shared by the settings form, the
Publish tab and the output format of the main window.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from os import getenv

# project
from dicogis.ui.qt_compat.QtCore import QCoreApplication
from dicogis.ui.qt_compat.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QWidget,
)
from dicogis.utils.str2bool import str2bool


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# words in the name of a variable holding a secret, never shown
SECRET_ENV_VAR_WORDS: tuple[str, ...] = ("KEY", "PASSWORD", "SECRET", "TOKEN")
SECRET_MASK = "********"  # noqa: S105  # nosec B105  # shown instead of a secret

# ##############################################################################
# ########## Functions #############
# ##################################


def is_secret(env_var: str) -> bool:
    """Tell whether an environment variable holds a secret, never to show.

    Args:
        env_var: name of the variable

    Returns:
        True for an API key, a password...
    """
    return any(word in env_var for word in SECRET_ENV_VAR_WORDS)


def get_env_value(env_var: str) -> str | None:
    """Read the value an environment variable imposes.

    Args:
        env_var: name of the variable

    Returns:
        its value, None if it's unset or blank
    """
    value = getenv(env_var)
    return value if value is not None and value.strip() else None


def set_widget_value(widget: QWidget, value: str | bool | int | float) -> None:
    """Show a value in a widget, whatever its kind.

    Args:
        widget: widget holding a setting
        value: value, as read from the environment or options.ini, or typed
    """
    if isinstance(widget, QCheckBox | QGroupBox):
        widget.setChecked(bool(str2bool(value)))
    elif isinstance(widget, QSpinBox):
        try:
            widget.setValue(int(float(value)))
        except (TypeError, ValueError):
            logger.warning(f"Invalid value for {widget.objectName()}: '{value}'.")
    elif isinstance(widget, QComboBox):
        index = widget.findData(str(value).strip().lower())
        if index < 0:
            index = widget.findData(str(value).strip())
        if index < 0:
            logger.warning(f"Invalid value for {widget.objectName()}: '{value}'.")
            index = 0
        widget.setCurrentIndex(index)
    elif isinstance(widget, QLineEdit):
        widget.setText(str(value).strip())


def get_widget_value(widget: QWidget) -> bool | int | str:
    """Read the value of a setting from its widget.

    Args:
        widget: widget holding a setting

    Returns:
        value of the setting
    """
    if isinstance(widget, QCheckBox | QGroupBox):
        return widget.isChecked()
    if isinstance(widget, QSpinBox):
        return widget.value()
    if isinstance(widget, QComboBox):
        return widget.currentData()
    return widget.text().strip()


def mark_imposed(widget: QWidget, label: QLabel | None, env_var: str) -> None:
    """Lock a setting imposed by an environment variable and tell it in plain text,
    not only in a tooltip. To call after each translation of the label.

    A text or number field becomes read-only: its value stays readable, in the
    contrast of the enabled text, and reachable with the keyboard. A checkbox or a
    combo box, which Qt can't make read-only, is disabled: the hint of its group,
    enabled text, lists the variables of the group and their values. A checkable
    group loses its checkbox, which would disable its fields along: once imposed
    unchecked, its fields are disabled one by one, its hint apart.

    Args:
        widget: widget holding the setting
        label: its label; None for a checkbox or a group, which hold their own
        env_var: name of the variable imposing it
    """
    value = SECRET_MASK if is_secret(env_var) else getenv(env_var, "")
    if isinstance(widget, QGroupBox):
        _impose_group(widget, env_var, value)
        return
    if isinstance(widget, QLineEdit):
        widget.setReadOnly(True)
    elif isinstance(widget, QAbstractSpinBox):
        widget.setReadOnly(True)
        widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    else:
        widget.setEnabled(False)
    widget.setToolTip(
        QCoreApplication.translate(
            "ImposedSettings", "Set by the environment variable {variable}={value}"
        ).format(variable=env_var, value=value)
    )
    label = label or widget
    label.setText(
        QCoreApplication.translate(
            "ImposedSettings", "{label} (set by {variable})"
        ).format(label=label.text().rstrip(" :"), variable=env_var)
    )
    _show_in_group_hint(widget, f"{env_var}={value}")


def _impose_group(group: QGroupBox, env_var: str, value: str) -> None:
    """Lock a checkable group imposed by an environment variable.

    Args:
        group: checkable group holding the setting
        env_var: name of the variable imposing it
        value: its value, as shown
    """
    # once per group: called again at each translation, when it's no longer checkable
    if group.isCheckable():
        checked = group.isChecked()
        group.setCheckable(False)
        group.setProperty("dicogis_imposed_checked", checked)
    hint_name = f"lbl_{group.objectName().removeprefix('grp_')}_imposed"
    if not group.property("dicogis_imposed_checked"):
        for child in group.findChildren(QWidget):
            if child.objectName() != hint_name:
                child.setEnabled(False)
    group.setToolTip(
        QCoreApplication.translate(
            "ImposedSettings", "Set by the environment variable {variable}={value}"
        ).format(variable=env_var, value=value)
    )
    group.setTitle(
        QCoreApplication.translate(
            "ImposedSettings", "{label} (set by {variable})"
        ).format(label=group.title(), variable=env_var)
    )
    _show_in_group_hint(group, f"{env_var}={value}")


def _show_in_group_hint(widget: QWidget, assignment: str) -> None:
    """Add a variable to the hint of the group holding a widget: the QLabel named
    after the group (lbl_<x>_imposed in grp_<x>), hidden until then.

    Args:
        widget: widget holding an imposed setting
        assignment: variable and its value, as `NAME=value`
    """
    group = widget if isinstance(widget, QGroupBox) else widget.parentWidget()
    while group is not None and not isinstance(group, QGroupBox):
        group = group.parentWidget()
    if group is None:
        logger.warning(f"{widget.objectName()} isn't in a group: no hint to update.")
        return
    hint_name = f"lbl_{group.objectName().removeprefix('grp_')}_imposed"
    hint = group.findChild(QLabel, hint_name)
    if hint is None:
        # not the value: it may be a secret
        logger.warning(f"No {hint_name} label for {widget.objectName()}.")
        return

    assignments = list(hint.property("dicogis_imposed") or [])
    if assignment not in assignments:
        assignments.append(assignment)
        hint.setProperty("dicogis_imposed", assignments)
    hint.setText(
        QCoreApplication.translate(
            "ImposedSettings", "Set by the environment, not editable here: {variables}"
        ).format(variables=", ".join(assignments))
    )
    hint.setVisible(True)
