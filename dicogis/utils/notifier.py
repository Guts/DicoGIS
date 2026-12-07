#! python3  # noqa: E265


# ##############################################################################
# ########## Libraries #############
# ##################################


# standard library
from __future__ import annotations

import logging
import platform
from shutil import which
from typing import TYPE_CHECKING

# package
from dicogis.__about__ import __icon_path__, __notification_sound_path__, __title__
from dicogis.utils.utils import Utilities


if TYPE_CHECKING:
    from notifypy import Notify

# ##############################################################################
# ############ Globals ############
# #################################


# LOG
logger = logging.getLogger(__name__)

dicogis_utils = Utilities()


# ##############################################################################
# ############ Functions ##########
# #################################


def build_notification() -> Notify | None:
    """Build a notify-py notification with DicoGIS defaults (name, icon).

    A new one per notification, rather than a module-level one: options such as
    the sound would otherwise carry over from one notification to the next.

    notify-py is imported here, when a notification is sent: it may be missing where
    DicoGIS runs embedded, inside QGIS for instance, which has its own message bar.

    Returns:
        notification, or None if no notification backend is available
    """
    try:
        from notifypy import Notify
    except ImportError as err:
        logger.info(
            f"System notifications are unavailable: notify-py is missing ({err})."
        )
        return None

    try:
        return Notify(
            default_notification_application_name=__title__,
            default_notification_icon=dicogis_utils.resolve_internal_path(
                internal_path=__icon_path__
            ),
        )
    except Exception as err:
        # e.g. notify-py raises UnsupportedPlatform on Windows releases it doesn't
        # recognize (Windows Server editions): degrade to a no-op rather than
        # crashing at the end of a run.
        logger.warning(
            f"System notifications are unavailable on this platform. Trace: {err}"
        )
        return None


def sound_player_is_available() -> bool:
    """Tell if notify-py can play a sound on this system.

    notify-py relies on the system to play sounds on Windows and macOS, but on
    `aplay` (ALSA utilities) anywhere else, and fails the whole notification,
    not only its sound, when it's missing.

    Returns:
        True if notify-py has what it needs to play a sound
    """
    if platform.system() in ("Darwin", "Windows"):
        return True
    return which("aplay") is not None


def send_system_notify(
    notification_message: str, notification_title: str, notification_sound: bool = True
) -> None:
    """Send a notification to the system.

    Args:
        notification_message: notification message
        notification_title: notification title
        notification_sound: play the DicoGIS notification sound. Defaults to True.
    """
    notification = build_notification()
    if notification is None:
        logger.info(
            "Notification skipped (unavailable on this platform): "
            f"{notification_title=}: {notification_message=}"
        )
        return

    notification.title = notification_title
    notification.message = notification_message
    if notification_sound and not sound_player_is_available():
        logger.warning(
            "Notification sound skipped: notify-py plays it with 'aplay', which "
            "isn't installed (package 'alsa-utils' on most Linux distributions)."
        )
    elif notification_sound:
        notification.audio = str(
            dicogis_utils.resolve_internal_path(
                internal_path=__notification_sound_path__
            ).resolve()
        )

    logger.debug(
        f"Sending notification: {notification_title=}: {notification_message=}, "
        f"audio={notification.audio}"
    )
    try:
        # notify-py catches the backend errors itself (in its own thread, with its
        # logging disabled): a failure mostly shows up as a False return value
        sent = notification.send()
    except Exception as err:
        logger.warning(f"Sending a system notification failed. Trace: {err}")
        return
    if not sent:
        logger.warning(
            "Sending a system notification failed. To get the reason, run again "
            "with the notifypyEnableLogging environment variable set (e.g. to 1): "
            "notify-py then prints its own trace to the console."
        )
