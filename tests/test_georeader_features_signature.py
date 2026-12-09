#! python3  # noqa: E265


"""
Tests for the signature of the objects of the vector layers read.

Usage from the repo root folder:
    pytest tests/test_georeader_features_signature.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
from pathlib import Path

# 3rd party
from osgeo import ogr

# project
from dicogis.georeaders.read_vector_flat_dataset import ReadVectorFlatDataset
from dicogis.georeaders.read_vector_flat_geodatabase import ReadFlatDatabase
from tests.fixtures.fixture_data_generator import generate_simple_vector_dataset


# ##############################################################################
# ########## Functions #############
# ##################################


def _read(path: Path, hash_features: bool = True):
    reader = ReadVectorFlatDataset()
    reader.hash_features = hash_features
    return reader.infos_dataset(source_path=path)


def _rename_first_feature(path: Path, name: str) -> None:
    dataset = ogr.Open(str(path), 1)
    layer = dataset.GetLayer()
    feature = layer.GetNextFeature()
    feature.SetField("name", name)
    layer.SetFeature(feature)
    dataset = None


# ##############################################################################
# ########## Tests #################
# ##################################


def test_objects_unsigned_unless_asked_for(tmp_path: Path) -> None:
    path = generate_simple_vector_dataset("GeoJSON", tmp_path / "points.geojson")

    assert _read(path, hash_features=False).features_signature is None


def test_same_objects_same_signature(tmp_path: Path) -> None:
    path = generate_simple_vector_dataset("GeoJSON", tmp_path / "points.geojson")

    first = _read(path)

    assert isinstance(first.features_signature, str)
    assert _read(path).features_signature == first.features_signature


def test_a_value_changed_is_seen(tmp_path: Path) -> None:
    """The summary (fields, extent, count) stays the same, the signature doesn't."""
    path = generate_simple_vector_dataset("GPKG", tmp_path / "points.gpkg")
    reader = ReadFlatDatabase()
    reader.hash_features = True
    before = reader.infos_dataset(source_path=path).layers[0]

    _rename_first_feature(path, "renamed")
    after = reader.infos_dataset(source_path=path).layers[0]

    assert after.content_signature() == before.content_signature()
    assert after.features_signature != before.features_signature
