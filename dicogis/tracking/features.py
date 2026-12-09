#! python3  # noqa: E265

"""Signature of the objects of a vector dataset: values of their attributes and
geometries, to tell a value changed that the summary of the dataset (fields, CRS,
extent, count of objects) doesn't show.

Optional, off unless asked for (`DICOGIS_TRACKING_HASH_FEATURES`), since it reads
every object. The reading itself (GDAL) is the readers' part, this
module only combines what they read, without GDAL.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from collections.abc import Iterable
from hashlib import sha256


# ############################################################################
# ########## Globals ###############
# ##################################

HASH_FEATURES_ENV_VAR = "DICOGIS_TRACKING_HASH_FEATURES"

# signatures of the objects are added modulo 2**256, the size of a SHA-256 digest
_MODULUS = 1 << 256
# separators of the values and of the geometries of an object
_VALUE_SEPARATOR = b"\x1f"
_GEOMETRY_SEPARATOR = b"\x1e"


# ############################################################################
# ########## Classes ###############
# ##################################


class FeaturesHasher:
    """Signature of a set of objects, whatever the order they are read in.

    Each object gets its own SHA-256 digest, and the digests are added up modulo
    2**256: the order of the objects doesn't matter (a database gives no order
    without ORDER BY, a file saved again may store them differently), unlike the
    count of each object, so that a duplicated object changes the signature.
    Nothing is kept per object: the memory used doesn't depend on their number.
    """

    def __init__(self) -> None:
        """Start with no object."""
        self._sum = 0
        self.count = 0

    def add(self, values: Iterable[object], geometries: Iterable[bytes | None]) -> None:
        """Add an object.

        Args:
            values: values of its attributes, in the order of the fields
            geometries: its geometries as ISO WKB, in the order of the geometry
                fields, None for an empty one
        """
        hasher = sha256(usedforsecurity=False)
        for value in values:
            # repr: None, 0 and "0" differ
            hasher.update(repr(value).encode("UTF-8"))
            hasher.update(_VALUE_SEPARATOR)
        for geometry in geometries:
            hasher.update(geometry or b"")
            hasher.update(_GEOMETRY_SEPARATOR)
        self._sum = (self._sum + int.from_bytes(hasher.digest(), "big")) % _MODULUS
        self.count += 1

    def hexdigest(self) -> str:
        """Signature of the objects added.

        Returns:
            hexdigest, depending on the objects and their count only
        """
        return sha256(
            f"{self.count}:{self._sum:064x}".encode(), usedforsecurity=False
        ).hexdigest()
