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
    QCheckBox,
    QComboBox,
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
SECRET_MASK = "********"  # noqa: S105 - shown instead of a secret, not one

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
    if isinstance(widget, QCheckBox):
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
    if isinstance(widget, QCheckBox):
        return widget.isChecked()
    if isinstance(widget, QSpinBox):
        return widget.value()
    if isinstance(widget, QComboBox):
        return widget.currentData()
    return widget.text().strip()


def mark_imposed(widget: QWidget, label: QLabel | None, env_var: str) -> None:
    """Lock a setting imposed by an environment variable and tell it, in its label
    and not only in a tooltip. To call after each translation of the label.

    Args:
        widget: widget holding the setting
        label: its label; None for a checkbox, which is its own label
        env_var: name of the variable imposing it
    """
    value = SECRET_MASK if is_secret(env_var) else getenv(env_var, "")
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
