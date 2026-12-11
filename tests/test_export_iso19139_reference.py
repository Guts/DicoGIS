#! python3  # noqa: E265

"""Tests for the reference of attributes in the ISO 19139 records: keywords and
conformity to the schemas followed, without GDAL.

Usage from the repo root folder:
    pytest tests/test_export_iso19139_reference.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
from pathlib import Path

# 3rd party
from lxml import etree

# project
from dicogis.export.catalog_record import CatalogRecord, SchemaConformity
from dicogis.export.to_iso19139 import (
    ISO19139_NAMESPACES,
)
from dicogis.models.dataset_model import FollowedModel
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import MetaDatabaseFlat, MetaVectorDataset


# ##############################################################################
# ########## Globals ###############
# ##################################

QUALITY = "gmd:dataQualityInfo/gmd:DQ_DataQuality"
RESULT = (
    f"{QUALITY}/gmd:report/gmd:DQ_DomainConsistency/gmd:result/gmd:DQ_ConformanceResult"
)
KEYWORDS = (
    "gmd:identificationInfo/gmd:MD_DataIdentification/gmd:descriptiveKeywords/"
    "gmd:MD_Keywords/gmd:keyword/gco:CharacterString"
)


def _model(version: str | None = "2.0.0", share: float = 0.92) -> FollowedModel:
    return FollowedModel(
        id="fr-FR/cnig/friches",
        title="Friches",
        schema_url="https://example.org/friches/2.0.0/schema.json",
        version=version,
        share=share,
    )


def _vector(name: str = "friches", model: FollowedModel | None = None):
    return MetaVectorDataset(
        name=name,
        path=Path(f"data/{name}.shp"),
        format_gdal_long_name="ESRI Shapefile",
        format_gdal_short_name="ESRI Shapefile",
        feature_attributes=[
            AttributeField(name="comm_insee", reference_keywords=("commune", "COG")),
            AttributeField(name="site_id"),
        ],
        dataset_model=model,
    )


def _texts(root: etree._Element, xpath: str) -> list[str]:
    return [node.text for node in root.findall(xpath, ISO19139_NAMESPACES)]


# ##############################################################################
# ########## Tests #################
# ##################################


def test_record_of_a_dataset_following_a_model():
    record = CatalogRecord.from_metadataset(_vector(model=_model()))

    (conformity,) = record.conformities
    assert conformity == SchemaConformity(
        title="Friches",
        url="https://example.org/friches/2.0.0/schema.json",
        version="2.0.0",
        share=0.92,
    )
    assert record.keywords == ("ESRI Shapefile", "Friches", "commune", "COG")


def test_record_without_reference():
    dataset = _vector()
    dataset.feature_attributes = [AttributeField(name="id")]

    record = CatalogRecord.from_metadataset(dataset)

    assert record.conformities == ()
    assert record.keywords == ("ESRI Shapefile",)


def test_layers_of_a_flat_database():
    database = MetaDatabaseFlat(
        name="sites",
        path=Path("data/sites.gpkg"),
        format_gdal_long_name="GeoPackage",
        layers=[
            _vector("friches_a", _model(share=0.85)),
            _vector("friches_b", _model(share=0.95)),
            _vector("autre"),
        ],
    )

    record = CatalogRecord.from_metadataset(database)

    (conformity,) = record.conformities
    assert conformity.share == 0.95
    assert record.keywords.count("commune") == 1
