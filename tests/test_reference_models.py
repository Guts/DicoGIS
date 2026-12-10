#! python3  # noqa: E265

"""Tests for the dataset models of the reference: recognizing a dataset following a
schema, without GDAL.

Usage from the repo root folder:
    pytest tests/test_reference_models.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import json
import logging
from pathlib import Path

# 3rd party
import pytest
from typer.testing import CliRunner

# project
from dicogis.cli.main import dicogis_cli
from dicogis.reference.catalog import ContextMode
from dicogis.reference.loader import ReferenceSettings, load_reference
from dicogis.reference.models import DEFAULT_MIN_SHARE, DatasetModel
from dicogis.reference.policy import ContextPolicy
from tests.fixtures.fake_http_client import FakeHttpClient


# ##############################################################################
# ########## Globals ###############
# ##################################

SCHEMA_URL = "https://example.org/schemas/friches/{version}/schema.json"

FIELDS_V1 = ["site_id", "site_nom", "site_type", "comm_insee", "bati_nombre"]
FIELDS_V2 = [*FIELDS_V1, "site_url"]


def _table_schema(names: list[str], geometry: tuple[str, ...] = ("geompoint",)) -> dict:
    """Build a Table Schema.

    Args:
        names: names of its fields, geometry apart
        geometry: names of its geometry fields

    Returns:
        the schema
    """
    return {
        "name": "friches",
        "fields": [
            {"name": name, "title": name, "description": f"Description of {name}."}
            for name in (*names, *geometry)
        ],
    }


MODELS = {
    "locale": "fr-FR",
    "name": "cnig",
    "title": "CNIG",
    "models": [
        {
            "id": "fr-FR/cnig/friches",
            "title": "Friches",
            "schema": {
                "type": "tableschema",
                "catalog": "schema.data.gouv.fr",
                "name": "cnigfr/schema-friches",
                "versions": ["1.0.0", "2.0.0"],
                "url": SCHEMA_URL,
            },
            "match": {"fields_all": ["site_id", "site_nom"]},
            "geometry": ["geompoint"],
            "aliases": {"comm_insee": ["insee_com"]},
        },
        {
            "id": "fr-FR/cnig/terrain",
            "title": "Terrain",
            "schema": {"type": "tableschema", "url": "schemas/terrain.json"},
            "match": {"fields_all": ["terr_id"], "min_share": 0.5},
        },
        {
            "id": "fr-FR/cnig/sites",
            "title": "Sites",
            "schema": {"type": "datapackage", "url": "https://example.org/dp.json"},
            "parts": ["fr-FR/cnig/friches", "fr-FR/cnig/terrain"],
        },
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
    """Write a reference with dataset models in a folder.

    Returns:
        folder holding index.json
    """
    root = tmp_path / "reference"
    files = {
        "index.json": {
            "name": "test-reference",
            "version": "2026.12.0",
            "format_version": "0.4.0",
            "locales": {"fr-FR": []},
            "models": {"fr-FR": ["models/fr-FR/cnig.json"]},
        },
        "models/fr-FR/cnig.json": MODELS,
        "schemas/terrain.json": _table_schema(["terr_id", "terr_usage"], ()),
    }
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    return root


@pytest.fixture
def schemas() -> FakeHttpClient:
    """Serve the two versions of the schema of the friches.

    Returns:
        client answering their URLs
    """
    client = FakeHttpClient()
    for version, names in (("1.0.0", FIELDS_V1), ("2.0.0", FIELDS_V2)):
        client.add(
            "GET",
            SCHEMA_URL.replace("{version}", version),
            json_body=_table_schema(names),
        )
    return client


def _load(reference_folder: Path, client: FakeHttpClient, tmp_path: Path):
    """Read the reference of the tests.

    Returns:
        the reference
    """
    return load_reference(
        ReferenceSettings(str(reference_folder), ("fr-FR",)),
        http_client=client,
        cache_folder=tmp_path / "cache",
    )


# ##############################################################################
# ########## Tests #################
# ##################################


def test_models_are_read(reference_folder: Path, schemas, tmp_path: Path):
    catalog = _load(reference_folder, schemas, tmp_path)

    assert [model.id for model in catalog.models] == [
        "fr-FR/cnig/friches",
        "fr-FR/cnig/terrain",
        "fr-FR/cnig/sites",
    ]
    assert catalog.models[0].min_share == DEFAULT_MIN_SHARE
    assert schemas.calls == []


def test_dataset_following_a_model(reference_folder: Path, schemas, tmp_path: Path):
    catalog = _load(reference_folder, schemas, tmp_path)

    found = catalog.match_model([*FIELDS_V2, "commentaire_interne"])

    assert (found.model.id, found.version) == ("fr-FR/cnig/friches", "2.0.0")
    assert found.share == 1
    assert found.fields["site_url"].description == "Description of site_url."
    assert "commentaire_interne" not in found.fields
    assert [package.id for package in found.packages] == ["fr-FR/cnig/sites"]


def test_version_holding_the_most_fields(
    reference_folder: Path, schemas, tmp_path: Path
):
    catalog = _load(reference_folder, schemas, tmp_path)

    # all the fields of 1.0.0, 5 out of 6 of 2.0.0: 2.0.0 holds as many fields
    # and is more recent
    assert catalog.match_model(FIELDS_V1).version == "2.0.0"


def test_geometry_fields_are_not_counted(
    reference_folder: Path, schemas, tmp_path: Path
):
    catalog = _load(reference_folder, schemas, tmp_path)

    found = catalog.match_model(FIELDS_V2)

    assert found.missing == ()
    assert "geompoint" not in found.fields


def test_aliases_of_a_model(reference_folder: Path, schemas, tmp_path: Path):
    fields = [name if name != "comm_insee" else "INSEE_COM" for name in FIELDS_V2]
    catalog = _load(reference_folder, schemas, tmp_path)

    found = catalog.match_model(fields)

    assert found.fields["INSEE_COM"].name == "comm_insee"


def test_criteria_not_met(reference_folder: Path, schemas, tmp_path: Path):
    catalog = _load(reference_folder, schemas, tmp_path)

    assert catalog.match_model(["site_nom", "site_type", "comm_insee"]) is None
    assert schemas.calls == []


def test_share_below_the_minimum(reference_folder: Path, schemas, tmp_path: Path):
    catalog = _load(reference_folder, schemas, tmp_path)
    fields = ["site_id", "site_nom", "site_type"]

    assert catalog.match_model(fields) is None
    lenient = catalog.match_model(fields, mode=ContextMode.LENIENT)
    assert lenient.version == "2.0.0"
    assert lenient.missing == ("bati_nombre", "comm_insee", "site_url")
    by_rule = catalog.match_model(
        fields, model_modes={"fr-FR/cnig/friches": ContextMode.LENIENT}
    )
    assert by_rule.model.id == "fr-FR/cnig/friches"


def test_min_share_from_the_environment(
    reference_folder: Path, schemas, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DICOGIS_REFERENCE_MIN_SHARE", "0.5")
    catalog = _load(reference_folder, schemas, tmp_path)

    assert catalog.match_model(["site_id", "site_nom", "site_type"]) is not None
    # the model's own min_share wins
    assert catalog.models[1].min_share == 0.5


def test_internal_schema_relative_to_the_index(
    reference_folder: Path, schemas, tmp_path: Path
):
    catalog = _load(reference_folder, schemas, tmp_path)

    found = catalog.match_model(["terr_id", "autre"], table_name="terrains")

    assert (found.model.id, found.version, found.share) == (
        "fr-FR/cnig/terrain",
        None,
        0.5,
    )
    assert found.missing == ("terr_usage",)


def test_the_model_holding_the_most_fields_wins(
    reference_folder: Path, schemas, tmp_path: Path
):
    catalog = _load(reference_folder, schemas, tmp_path)

    found = catalog.match_model([*FIELDS_V2, "terr_id", "terr_usage"])

    assert found.model.id == "fr-FR/cnig/friches"


def test_models_met_as_well_recognize_nothing(
    reference_folder: Path, schemas, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO)
    catalog = _load(reference_folder, schemas, tmp_path)

    found = catalog.match_model(
        ["site_id", "site_nom", "terr_id", "terr_usage"], mode=ContextMode.LENIENT
    )

    assert found is None
    assert "several models" in caplog.text


def test_unreadable_version_is_skipped(
    reference_folder: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    client = FakeHttpClient()
    client.add(
        "GET",
        SCHEMA_URL.replace("{version}", "1.0.0"),
        json_body=_table_schema(FIELDS_V1),
    )
    catalog = _load(reference_folder, client, tmp_path)

    found = catalog.match_model(FIELDS_V1)

    assert found.version == "1.0.0"
    assert "skipped" in caplog.text


def test_schemas_are_read_once_and_cached(
    reference_folder: Path, schemas, tmp_path: Path
):
    catalog = _load(reference_folder, schemas, tmp_path)
    catalog.match_model(FIELDS_V2)
    catalog.match_model(FIELDS_V1)
    assert len(schemas.calls) == 2

    offline = FakeHttpClient()
    catalog = _load(reference_folder, offline, tmp_path)

    assert catalog.match_model(FIELDS_V2).version == "2.0.0"
    assert offline.calls == []


def test_reference_without_models(tmp_path: Path):
    (tmp_path / "index.json").write_text(
        json.dumps({"name": "old", "version": "0.3.0", "locales": {"fr-FR": []}}),
        encoding="utf-8",
    )

    catalog = load_reference(ReferenceSettings(str(tmp_path), ("fr-FR",)))

    assert catalog.models == []
    assert catalog.match_model(FIELDS_V2) is None


def test_model_without_schema_url_is_skipped():
    assert DatasetModel.from_descriptor({"id": "fr-FR/x/y"}, "fr-FR") is None


def test_model_rules_of_the_policy():
    policy = ContextPolicy.from_environment(
        rules="model:fr-FR/cnig/friches=lenient;attribute:fr-FR/bati/hauteur=strict"
    )

    assert policy.model_modes == {"fr-FR/cnig/friches": ContextMode.LENIENT}
    assert policy.attribute_modes == {"fr-FR/bati/hauteur": ContextMode.STRICT}


def test_cli_match(
    reference_folder: Path, schemas, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setattr("dicogis.reference.loader.get_http_client", lambda: schemas)
    monkeypatch.setenv("DICOGIS_CACHE_DIR", str(tmp_path / "cache"))

    result = CliRunner().invoke(
        dicogis_cli,
        [
            "reference",
            "match",
            ",".join(FIELDS_V2),
            "--source",
            str(reference_folder),
            "--locales",
            "fr-FR",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "fr-FR/cnig/friches" in result.output
    assert "cnigfr/schema-friches 2.0.0" in result.output
    assert "Part of: fr-FR/cnig/sites" in result.output


def test_cli_match_nothing(reference_folder: Path):
    result = CliRunner().invoke(
        dicogis_cli,
        [
            "reference",
            "match",
            "nom,prenom",
            "--source",
            str(reference_folder),
            "--locales",
            "fr-FR",
        ],
    )

    assert result.exit_code == 1


def test_cli_show_lists_the_models(reference_folder: Path):
    result = CliRunner().invoke(
        dicogis_cli,
        ["reference", "show", "--source", str(reference_folder), "--locales", "fr-FR"],
    )

    assert result.exit_code == 0, result.output
    assert "fr-FR/cnig/friches" in result.output
