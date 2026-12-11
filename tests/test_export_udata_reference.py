#! python3  # noqa: E265

"""Tests for the reference of attributes in the uData flavor of the JSON export:
schema extras and tags, without GDAL.

Usage from the repo root folder:
    pytest tests/test_export_udata_reference.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
from pathlib import Path

# 3rd party
import pytest

# project
from dicogis.export.to_json import MetadatasetSerializerJson
from dicogis.models.dataset_model import FollowedModel
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import MetaDatabaseFlat, MetaVectorDataset


# ##############################################################################
# ########## Functions #############
# ##################################


def _model(
    title: str = "Friches", version: str | None = "2.0.0", share: float = 0.92
) -> FollowedModel:
    return FollowedModel(
        id=f"fr-FR/cnig/{title.lower()}",
        title=title,
        schema_url=f"https://example.org/{title.lower()}/schema.json",
        version=version,
        share=share,
    )


def _vector(name: str = "friches", model: FollowedModel | None = None):
    return MetaVectorDataset(
        name=name,
        path=Path(f"data/{name}.shp"),
        format_gdal_long_name="ESRI Shapefile",
        format_gdal_short_name="ESRI Shapefile",
        crs_name="RGF93 v1 / Lambert-93",
        feature_attributes=[
            AttributeField(name="comm_insee", reference_keywords=("commune", "COG")),
            AttributeField(name="insee_dep", reference_keywords=("COG",)),
        ],
        dataset_model=model,
    )


# ##############################################################################
# ########## Tests #################
# ##################################


@pytest.fixture
def serializer(tmp_path: Path) -> MetadatasetSerializerJson:
    return MetadatasetSerializerJson(flavor="udata", output_path=tmp_path)


def test_extras_and_tags_of_a_dataset_following_a_model(serializer):
    payload = serializer.as_udata(_vector(model=_model()))

    assert payload["extras"]["dicogis_schema_id"] == "fr-FR/cnig/friches"
    assert payload["extras"]["dicogis_schema_version"] == "2.0.0"
    assert payload["extras"]["dicogis_schema_url"] == (
        "https://example.org/friches/schema.json"
    )
    assert payload["extras"]["dicogis_schema_share"] == 0.92
    assert payload["tags"] == [
        "ESRI Shapefile",
        "RGF93 v1 / Lambert-93",
        "Friches",
        "commune",
        "COG",
    ]


def test_dataset_without_reference_keeps_its_payload(serializer):
    dataset = _vector()
    dataset.feature_attributes = [AttributeField(name="id")]

    payload = serializer.as_udata(dataset)

    assert not any(key.startswith("dicogis_schema") for key in payload["extras"])
    assert payload["tags"] == ["ESRI Shapefile", "RGF93 v1 / Lambert-93"]


def test_model_without_version_has_no_version_extra():
    extras = MetadatasetSerializerJson.udata_schema_extras(
        _vector(model=_model(version=None))
    )

    assert "dicogis_schema_version" not in extras
    assert extras["dicogis_schema_id"] == "fr-FR/cnig/friches"


def test_flat_database_gets_the_most_followed_schema():
    database = MetaDatabaseFlat(
        name="sites",
        path=Path("data/sites.gpkg"),
        format_gdal_long_name="GeoPackage",
        layers=[
            _vector("friches", _model("Friches", share=0.8)),
            _vector("zonages", _model("Zonages", share=0.95)),
            _vector("autres"),
        ],
    )

    extras = MetadatasetSerializerJson.udata_schema_extras(database)

    assert extras["dicogis_schema_id"] == "fr-FR/cnig/zonages"
    assert extras["dicogis_schema_share"] == 0.95
