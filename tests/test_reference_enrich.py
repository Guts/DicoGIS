#! python3  # noqa: E265

"""Tests for the enrichment of the datasets read with the reference, without GDAL.

Usage from the repo root folder:
    pytest tests/test_reference_enrich.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import json
from pathlib import Path

# 3rd party
import pytest

# project
from dicogis.constants import OutputFormats
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.models.database_connection import DatabaseConnection
from dicogis.models.dataset_model import FollowedModel
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaRasterDataset,
    MetaVectorDataset,
)
from dicogis.reference.catalog import ContextMode, ReferenceCatalog
from dicogis.reference.enrich import (
    ReferenceEnricher,
    dataset_location,
    load_enricher,
    open_enricher,
)
from dicogis.reference.errors import ReferenceSourceError
from dicogis.reference.loader import ReferenceSettings, load_reference
from dicogis.reference.policy import ContextPolicy


# ##############################################################################
# ########## Globals ###############
# ##################################

ATTRIBUTES = {
    "locale": "fr-FR",
    "name": "commun",
    "title": "Commun",
    "fields": [
        {
            "id": "fr-FR/commun/code-insee",
            "name": "CODE_INSEE",
            "title": "Code INSEE",
            "description": "Code officiel géographique de la commune.",
            "type": "string",
            "aliases": ["INSEE_COM"],
            "source": "https://www.insee.fr/",
            "keywords": ["commune", "COG"],
        },
        {
            "id": "fr-FR/commun/libelle-zone",
            "name": "LIBELLE",
            "title": "Libellé de la zone",
            "description": "Nom court de la zone.",
            "type": "string",
            "context": {"fields_all": ["IDURBA", "TYPEZONE"]},
        },
    ],
}

MODELS = {
    "locale": "fr-FR",
    "name": "cnig",
    "title": "CNIG",
    "models": [
        {
            "id": "fr-FR/cnig/terrain",
            "title": "Terrain",
            "schema": {
                "type": "tableschema",
                "catalog": "schema.data.gouv.fr",
                "name": "cnigfr/schema-terrain",
                "url": "schemas/terrain.json",
            },
            "match": {"fields_all": ["terr_id"], "min_share": 0.5},
        }
    ],
}

TERRAIN = {
    "name": "terrain",
    "fields": [
        {"name": "terr_id", "title": "Identifiant", "description": "Id du terrain."},
        {"name": "terr_usage", "title": "Usage", "description": "Usage du terrain."},
        {"name": "code_insee", "title": "Commune", "description": "Commune du site."},
        {"name": "terr_surface", "title": "Surface", "description": "Surface."},
    ],
}


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate the tests from the environment variables of the reference."""
    for name in (
        "DICOGIS_REFERENCE_SOURCE",
        "DICOGIS_REFERENCE_LOCALES",
        "DICOGIS_REFERENCE_CONTEXT_MODE",
        "DICOGIS_REFERENCE_CONTEXT_RULES",
        "DICOGIS_REFERENCE_MIN_SHARE",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def reference_folder(tmp_path: Path) -> Path:
    """Write a reference with attributes and a dataset model in a folder.

    Returns:
        folder holding index.json
    """
    root = tmp_path / "reference"
    files = {
        "index.json": {
            "name": "test-reference",
            "version": "2026.12.0",
            "format_version": "0.4.0",
            "locales": {"fr-FR": ["schemas/fr-FR/commun.json"]},
            "models": {"fr-FR": ["models/fr-FR/cnig.json"]},
        },
        "schemas/fr-FR/commun.json": ATTRIBUTES,
        "models/fr-FR/cnig.json": MODELS,
        "schemas/terrain.json": TERRAIN,
    }
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    return root


@pytest.fixture
def catalog(reference_folder: Path, tmp_path: Path) -> ReferenceCatalog:
    """Read the reference of the tests.

    Returns:
        the reference
    """
    return load_reference(
        ReferenceSettings(str(reference_folder), ("fr-FR",)),
        cache_folder=tmp_path / "cache",
    )


def _vector(name: str, *field_names: str, **values: object) -> MetaVectorDataset:
    """Build a vector dataset with fields.

    Args:
        name: name of the dataset
        field_names: names of its fields
        values: other attributes of the dataset

    Returns:
        the dataset
    """
    return MetaVectorDataset(
        name=name,
        feature_attributes=[AttributeField(name=field) for field in field_names],
        **values,
    )


def _field(dataset: MetaVectorDataset, name: str) -> AttributeField:
    """Find a field of a dataset by its name."""
    return next(field for field in dataset.feature_attributes if field.name == name)


# ##############################################################################
# ########## Tests #################
# ##################################


def test_field_described_by_an_attribute(catalog: ReferenceCatalog):
    dataset = _vector("communes", "insee_com", "population")

    ReferenceEnricher(catalog).enrich(dataset)

    insee = _field(dataset, "insee_com")
    assert insee.reference_id == "fr-FR/commun/code-insee"
    assert insee.reference_title == "Code INSEE"
    assert insee.reference_description == "Code officiel géographique de la commune."
    assert insee.reference_source == "https://www.insee.fr/"
    assert insee.reference_keywords == ("commune", "COG")
    assert _field(dataset, "population").reference_id is None
    assert dataset.dataset_model is None


def test_native_description_kept(catalog: ReferenceCatalog):
    dataset = MetaVectorDataset(
        name="communes",
        feature_attributes=[
            AttributeField(name="code_insee", alias="Commune", description="Native.")
        ],
    )

    ReferenceEnricher(catalog).enrich(dataset)

    field = dataset.feature_attributes[0]
    assert (field.alias, field.description) == ("Commune", "Native.")
    assert field.reference_title == "Code INSEE"


def test_signature_unchanged(catalog: ReferenceCatalog):
    dataset = _vector("communes", "insee_com", "population")
    before = (dataset.signature(), dataset.content_signature())

    ReferenceEnricher(catalog).enrich(dataset)

    assert _field(dataset, "insee_com").reference_id is not None
    assert (dataset.signature(), dataset.content_signature()) == before


def test_context_required_in_strict_mode(catalog: ReferenceCatalog):
    alone = _vector("zones", "libelle")
    with_context = _vector("zones", "libelle", "idurba", "typezone")

    enricher = ReferenceEnricher(catalog)
    enricher.enrich(alone)
    enricher.enrich(with_context)

    assert _field(alone, "libelle").reference_id is None
    assert _field(with_context, "libelle").reference_id == "fr-FR/commun/libelle-zone"


def test_rule_by_dataset(catalog: ReferenceCatalog):
    dataset = _vector("zones", "libelle", path=Path("/data/plu/zones.shp"))
    policy = ContextPolicy(dataset_rules=(("*/plu/*", ContextMode.LENIENT),))

    ReferenceEnricher(catalog, policy).enrich(dataset)

    assert _field(dataset, "libelle").reference_id == "fr-FR/commun/libelle-zone"


def test_dataset_following_a_model(catalog: ReferenceCatalog):
    dataset = _vector("terrains", "terr_id", "terr_usage", "code_insee", "notes")

    ReferenceEnricher(catalog).enrich(dataset)

    model = dataset.dataset_model
    assert (model.id, model.title, model.version) == (
        "fr-FR/cnig/terrain",
        "Terrain",
        None,
    )
    assert model.schema_url.endswith("schemas/terrain.json")
    assert (model.schema_name, model.catalog) == (
        "cnigfr/schema-terrain",
        "schema.data.gouv.fr",
    )
    assert model.share == 0.75
    assert model.missing_fields == ("terr_surface",)
    # the schema wins over the attributes of the reference, its URL as the source
    insee = _field(dataset, "code_insee")
    assert insee.reference_description == "Commune du site."
    assert insee.reference_source == model.schema_url
    assert _field(dataset, "terr_usage").reference_title == "Usage"
    assert _field(dataset, "notes").reference_id is None


def test_layers_of_a_flat_database(catalog: ReferenceCatalog):
    layer = _vector("communes", "insee_com")
    database = MetaDatabaseFlat(name="base", path=Path("base.gpkg"), layers=[layer])

    ReferenceEnricher(catalog).enrich(database)

    assert _field(layer, "insee_com").reference_id == "fr-FR/commun/code-insee"


def test_raster_left_as_is(catalog: ReferenceCatalog):
    raster = MetaRasterDataset(name="ortho")

    assert ReferenceEnricher(catalog).enrich(raster) is raster


def test_dataset_without_fields(catalog: ReferenceCatalog):
    dataset = MetaVectorDataset(name="empty")

    ReferenceEnricher(catalog).enrich(dataset)

    assert dataset.dataset_model is None


def test_location_of_a_postgis_table():
    table = MetaDatabaseTable(
        name="communes",
        schema_name="admin",
        database_connection=DatabaseConnection(
            database_name="gis", service_name="prod"
        ),
    )

    assert dataset_location(table) == "prod/admin.communes"
    assert dataset_location(MetaVectorDataset(name="x")) is None


def test_load_enricher_without_reference():
    assert load_enricher() is None


def test_load_enricher_disabled(reference_folder: Path):
    assert load_enricher(source=str(reference_folder), enabled=False) is None


def test_load_enricher(
    reference_folder: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv("DICOGIS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("DICOGIS_REFERENCE_SOURCE", str(reference_folder))
    monkeypatch.setenv("DICOGIS_REFERENCE_LOCALES", "fr-FR")
    monkeypatch.setenv("DICOGIS_REFERENCE_CONTEXT_MODE", "lenient")

    enricher = load_enricher()

    assert enricher.catalog.version == "2026.12.0"
    assert enricher.policy.mode == ContextMode.LENIENT


def test_load_enricher_unreadable_reference(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    enricher = load_enricher(source=str(tmp_path / "missing"), language="FR")

    assert enricher is None
    assert "Reference of attributes not used" in caplog.text


def test_open_enricher_tells_why_the_reference_is_unreadable(tmp_path: Path):
    with pytest.raises(ReferenceSourceError):
        open_enricher(source=str(tmp_path / "missing"), language="FR")


def test_context_mode_given_over_the_environment(
    reference_folder: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv("DICOGIS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("DICOGIS_REFERENCE_CONTEXT_MODE", "strict")

    enricher = open_enricher(
        source=str(reference_folder), language="FR", context_mode="lenient"
    )

    assert enricher.policy.mode == ContextMode.LENIENT


def test_serializer_enriches_the_datasets(catalog: ReferenceCatalog, tmp_path: Path):
    serializer = MetadatasetSerializerBase.get_serializer_from_parameters(
        format_or_serializer=OutputFormats.json,
        output_path=tmp_path / "out",
        enricher=ReferenceEnricher(catalog),
    )
    dataset = _vector("communes", "insee_com", path=tmp_path / "communes.shp")

    written = serializer.serialize_metadaset(dataset)

    field = json.loads(written.read_text(encoding="utf-8"))["feature_attributes"][0]
    assert field["reference_id"] == "fr-FR/commun/code-insee"
    assert field["reference_keywords"] == ["commune", "COG"]


def test_serializer_without_reference(tmp_path: Path):
    serializer = MetadatasetSerializerBase.get_serializer_from_parameters(
        format_or_serializer=OutputFormats.json, output_path=tmp_path / "out"
    )
    dataset = _vector("communes", "insee_com")

    assert serializer.enricher is None
    assert serializer.enrich(dataset) is dataset
    assert dataset.feature_attributes[0].reference_id is None


def test_markdown_description(catalog: ReferenceCatalog):
    dataset = _vector("terrains", "terr_id", "terr_usage", "code_insee", "notes")
    dataset.feature_attributes[0].description = "Native."
    assert "Dataset model" not in dataset.as_markdown_description

    ReferenceEnricher(catalog).enrich(dataset)
    dataset.dataset_model.schema_url = "https://example.org/terrain/schema.json"

    description = dataset.as_markdown_description
    assert (
        "- Dataset model: [Terrain](https://example.org/terrain/schema.json) "
        "(75% of its fields)"
    ) in description
    assert "| terr_id |  | Native. |" in description
    assert "| terr_usage |  | Usage du terrain. |" in description
    assert "| notes |  |  |" in description


def test_markdown_dataset_model_without_url():
    dataset = MetaVectorDataset(
        name="terrains",
        dataset_model=FollowedModel(
            id="x/y/z", title="Terrain", schema_url="schemas/t.json", version="1.0.0"
        ),
    )

    assert dataset.as_markdown_dataset_model == (
        "- Dataset model: Terrain 1.0.0 (0% of its fields)"
    )
