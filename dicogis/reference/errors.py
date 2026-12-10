#! python3  # noqa: E265

"""Errors reading the reference."""

# ##############################################################################
# ########## Classes ###############
# ##################################


class ReferenceSourceError(Exception):
    """The reference, or a file it points to, can't be read from its source."""


class ReferenceVersionError(ReferenceSourceError):
    """The reference is more recent than what DicoGIS knows how to read."""
