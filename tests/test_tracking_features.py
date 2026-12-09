#! python3  # noqa: E265


"""
Tests for the signature of the objects of a vector dataset.

Usage from the repo root folder:
    pytest tests/test_tracking_features.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# project
from dicogis.tracking.features import FeaturesHasher


# ##############################################################################
# ########## Functions #############
# ##################################


def _signature(*features: tuple[list, list]) -> str:
    hasher = FeaturesHasher()
    for values, geometries in features:
        hasher.add(values, geometries)
    return hasher.hexdigest()


# ##############################################################################
# ########## Tests #################
# ##################################


def test_same_objects_in_another_order() -> None:
    first = ([1, "Lyon"], [b"\x01\x01"])
    second = ([2, "Paris"], [b"\x01\x02"])

    assert _signature(first, second) == _signature(second, first)


def test_a_value_changed() -> None:
    assert _signature(([1, "Lyon"], [b"\x01"])) != _signature(([1, "Lyons"], [b"\x01"]))


def test_a_geometry_changed() -> None:
    assert _signature(([1], [b"\x01"])) != _signature(([1], [b"\x02"]))


def test_null_zero_and_text_differ() -> None:
    signatures = {_signature(([value], [])) for value in (None, 0, "0", "")}

    assert len(signatures) == 4


def test_values_are_not_shifted() -> None:
    """A value can't move to the next field unnoticed."""
    assert _signature((["ab", "c"], [])) != _signature((["a", "bc"], []))


def test_a_duplicated_object_counts() -> None:
    feature = ([1], [b"\x01"])

    assert _signature(feature) != _signature(feature, feature)


def test_empty_geometry_and_no_object() -> None:
    hasher = FeaturesHasher()
    assert hasher.count == 0
    empty = hasher.hexdigest()

    hasher.add([1], [None])

    assert hasher.count == 1
    assert hasher.hexdigest() != empty
