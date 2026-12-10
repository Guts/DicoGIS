#! python3  # noqa: E265

"""Tests for the reading of the reference of recurring attributes, without GDAL.

Usage from the repo root folder:
    pytest tests/test_reference.py
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# standard library
import json
import os
import time
from pathlib import Path

# 3rd party
import pytest
from typer.testing import CliRunner

# project
from dicogis.cli.main import dicogis_cli
from dicogis.reference import loader
from dicogis.reference.catalog import ReferenceAttribute, normalize_name
from dicogis.reference.loader import (
    DEFAULT_CACHE_HOURS,
    ReferenceSettings,
    ReferenceSourceError,
    load_reference,
    resolve_locales,
)
from tests.fixtures.fake_http_client import FakeHttpClient


# ##############################################################################
# ########## Globals ###############
# ##################################

INDEX_URL = "https://example.org/reference/v0.1.0/index.json"
ENV_VARS = (
    "DICOGIS_REFERENCE_SOURCE",
    "DICOGIS_REFERENCE_LOCALES",
    "DICOGIS_REFERENCE_ENABLED",
    "DICOGIS_REFERENCE_CACHE_HOURS",
)

INDEX = {
    "name": "test-reference",
    "version": "0.1.0",
    "license": {"name": "etalab-2.0"},
    "locales": {
        "fr": ["schemas/fr/commun.json"],
        "fr-FR": ["schemas/fr-FR/administratif.json"],
        "fr-BE": ["schemas/fr-BE/administratif.json"],
    },
}
SCHEMAS = {
    "schemas/fr/commun.json": {
        "locale": "fr",
        "name": "commun",
        "fields": [
            {
                "name": "LATITUDE",
                "title": "Latitude",
                "description": "Latitude en degrés décimaux.",
                "type": "number",
                "unit": "°",
            },
            {
                "name": "CODE_INSEE",
                "title": "Code INSEE (commun)",
                "description": "Never read before the one of fr-FR.",
                "type": "string",
            },
        ],
    },
    "schemas/fr-FR/administratif.json": {
        "locale": "fr-FR",
        "name": "administratif",
        "fields": [
            {
                "name": "CODE_INSEE",
                "title": "Code officiel géographique de la commune",
                "description": "Code INSEE de la commune, sur 5 caractères.",
                "type": "string",
                "constraints": {"pattern": "^([0-9]{2}|2[AB])[0-9]{3}$"},
                "aliases": ["INSEE_COM", "CODGEO"],
                "source": "https://www.insee.fr/fr/information/2560452",
                "keywords": ["commune", "COG"],
            },
            {"name": "NO_DESCRIPTION", "title": "Skipped", "type": "string"},
        ],
    },
    "schemas/fr-BE/administratif.json": {
        "locale": "fr-BE",
        "name": "administratif",
        "fields": [
            {
                "name": "CODE_INS",
                "title": "Code INS",
                "description": "Code de Statbel de la commune.",
                "type": "string",
            }
        ],
    },
}


# ##############################################################################
# ########## Fixtures ##############
# ##################################


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate the tests from the environment variables of the reference."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def reference_folder(tmp_path: Path) -> Path:
    """Write the reference in a folder.

    Returns:
        folder holding index.json
    """
    root = tmp_path / "reference"
    for relative_path, content in {"index.json": INDEX, **SCHEMAS}.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    return root


def _served_reference() -> FakeHttpClient:
    """Serve the reference over HTTP.

    Returns:
        client answering the URLs of the reference
    """
    client = FakeHttpClient()
    client.add("GET", INDEX_URL, json_body=INDEX)
    for relative_path, content in SCHEMAS.items():
        client.add(
            "GET",
            f"https://example.org/reference/v0.1.0/{relative_path}",
            json_body=content,
        )
    return client


# ##############################################################################
# ########## Tests #################
# ##################################


@pytest.mark.parametrize(
    "spelling", ["CODE_INSEE", "Code INSEE", "code-insee", "_code__insee_"]
)
def test_spellings_of_a_name_are_equal(spelling: str):
    assert normalize_name(spelling) == "code_insee"


def test_accents_are_dropped():
    assert normalize_name("Numéro_Département") == "numero_departement"


@pytest.mark.parametrize("source", ["folder", "index"])
def test_load_from_a_folder_or_its_index(reference_folder: Path, source: str):
    path = reference_folder if source == "folder" else reference_folder / "index.json"
    catalog = load_reference(ReferenceSettings(str(path), ("fr-FR", "fr")))

    assert (catalog.name, catalog.version, catalog.locales) == (
        "test-reference",
        "0.1.0",
        ("fr-FR", "fr"),
    )
    # by locale, in the order they're looked up in
    assert [(a.locale, a.name) for a in catalog.attributes] == [
        ("fr-FR", "CODE_INSEE"),
        ("fr", "LATITUDE"),
        ("fr", "CODE_INSEE"),
    ]


def test_lookup_by_name_or_alias(reference_folder: Path):
    catalog = load_reference(ReferenceSettings(str(reference_folder), ("fr-FR", "fr")))

    attribute = catalog.lookup("insee-com")
    assert attribute is catalog.lookup("CODE_INSEE")
    assert (attribute.locale, attribute.schema) == ("fr-FR", "administratif")
    assert attribute.pattern == "^([0-9]{2}|2[AB])[0-9]{3}$"
    assert attribute.aliases == ("INSEE_COM", "CODGEO")
    assert attribute.keywords == ("commune", "COG")
    assert catalog.lookup("Latitude").unit == "°"
    assert catalog.lookup("population") is None
    assert catalog.lookup(None) is None


def test_first_locale_wins(reference_folder: Path):
    catalog = load_reference(ReferenceSettings(str(reference_folder), ("fr", "fr-FR")))

    assert catalog.lookup("CODE_INSEE").locale == "fr"
    # the alias of fr-FR still points to its own attribute
    assert catalog.lookup("CODGEO").locale == "fr-FR"


def test_locales_not_asked_for_are_not_read(reference_folder: Path):
    catalog = load_reference(ReferenceSettings(str(reference_folder), ("fr-FR",)))

    assert catalog.lookup("CODE_INS") is None
    assert catalog.lookup("LATITUDE") is None


def test_locale_absent_from_the_reference_is_ignored(reference_folder: Path):
    catalog = load_reference(ReferenceSettings(str(reference_folder), ("de-DE", "fr")))

    assert catalog.locales == ("fr",)


def test_field_without_description_is_skipped(reference_folder: Path):
    catalog = load_reference(ReferenceSettings(str(reference_folder), ("fr-FR",)))

    assert catalog.lookup("NO_DESCRIPTION") is None


def test_missing_source(tmp_path: Path):
    with pytest.raises(ReferenceSourceError, match="can't be read"):
        load_reference(ReferenceSettings(str(tmp_path / "nowhere"), ("fr",)))


def test_invalid_index(reference_folder: Path):
    (reference_folder / "index.json").write_text("[]", encoding="utf-8")

    with pytest.raises(ReferenceSourceError, match="JSON object"):
        load_reference(ReferenceSettings(str(reference_folder), ("fr",)))


def test_field_without_name_is_skipped():
    assert ReferenceAttribute.from_descriptor({"description": "x"}, "fr", "s") is None


def test_malformed_json(reference_folder: Path):
    (reference_folder / "index.json").write_text("{", encoding="utf-8")

    with pytest.raises(ReferenceSourceError, match="invalid JSON"):
        load_reference(ReferenceSettings(str(reference_folder), ("fr",)))


def test_index_without_locales(reference_folder: Path):
    (reference_folder / "index.json").write_text('{"name": "x"}', encoding="utf-8")

    with pytest.raises(ReferenceSourceError, match="no locale"):
        load_reference(ReferenceSettings(str(reference_folder), ("fr",)))


def test_url_read_with_the_client_of_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(loader, "get_http_client", _served_reference)

    catalog = load_reference(
        ReferenceSettings(INDEX_URL, ("fr-FR",)), cache_folder=tmp_path
    )

    assert catalog.lookup("CODE_INSEE") is not None


def test_url_cached_in_the_cache_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DICOGIS_CACHE_DIR", str(tmp_path / "cache"))

    load_reference(
        ReferenceSettings(INDEX_URL, ("fr-FR",)), http_client=_served_reference()
    )

    assert list((tmp_path / "cache" / "reference").rglob("*"))


def test_load_from_a_url(tmp_path: Path):
    client = _served_reference()

    catalog = load_reference(
        ReferenceSettings(INDEX_URL, ("fr-FR", "fr")),
        http_client=client,
        cache_folder=tmp_path,
    )

    assert catalog.lookup("INSEE_COM").name == "CODE_INSEE"
    assert len(client.calls) == 3


def test_recent_cache_avoids_the_network(tmp_path: Path):
    settings = ReferenceSettings(INDEX_URL, ("fr-FR",))
    load_reference(settings, http_client=_served_reference(), cache_folder=tmp_path)
    offline = FakeHttpClient()

    catalog = load_reference(settings, http_client=offline, cache_folder=tmp_path)

    assert catalog.lookup("CODE_INSEE") is not None
    assert offline.calls == []


def test_old_cache_is_used_when_the_network_fails(tmp_path: Path):
    settings = ReferenceSettings(INDEX_URL, ("fr-FR",), cache_hours=1)
    load_reference(settings, http_client=_served_reference(), cache_folder=tmp_path)
    two_hours_ago = time.time() - 2 * 3600
    for cached in tmp_path.rglob("*"):
        if cached.is_file():
            os.utime(cached, (two_hours_ago, two_hours_ago))
    failing = FakeHttpClient()
    failing.add_transport_error("GET", INDEX_URL)

    catalog = load_reference(settings, http_client=failing, cache_folder=tmp_path)

    assert catalog.lookup("CODE_INSEE") is not None
    assert failing.calls_to("GET", INDEX_URL)


def test_url_without_cache_fails(tmp_path: Path):
    with pytest.raises(ReferenceSourceError, match="can't be read"):
        load_reference(
            ReferenceSettings(INDEX_URL, ("fr",)),
            http_client=FakeHttpClient(),
            cache_folder=tmp_path,
        )


@pytest.mark.parametrize(
    ("locales", "language", "expected"),
    [
        ("fr-BE;fr", None, ("fr-BE", "fr")),
        (" fr-FR ; fr ; fr-FR ", None, ("fr-FR", "fr")),
        (["en-CA"], "FR", ("en-CA",)),
        (None, "FR", ("fr-FR", "fr")),
        ("", "ES", ("es-ES", "es")),
        (None, None, ("en-GB", "en")),
    ],
)
def test_resolve_locales(locales, language, expected):
    assert resolve_locales(locales, language) == expected


def test_settings_need_a_source():
    assert ReferenceSettings.from_environment(language="FR") is None


def test_settings_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DICOGIS_REFERENCE_SOURCE", "/data/reference")
    monkeypatch.setenv("DICOGIS_REFERENCE_LOCALES", "fr-BE;fr")
    monkeypatch.setenv("DICOGIS_REFERENCE_CACHE_HOURS", "2")

    assert ReferenceSettings.from_environment(language="FR") == ReferenceSettings(
        "/data/reference", ("fr-BE", "fr"), cache_hours=2
    )


def test_settings_disabled(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DICOGIS_REFERENCE_SOURCE", "/data/reference")
    monkeypatch.setenv("DICOGIS_REFERENCE_ENABLED", "false")

    assert ReferenceSettings.from_environment() is None
    assert ReferenceSettings.from_environment(enabled=True) is not None


def test_invalid_cache_hours(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DICOGIS_REFERENCE_CACHE_HOURS", "soon")

    settings = ReferenceSettings.from_environment(source="/data/reference")

    assert settings.cache_hours == DEFAULT_CACHE_HOURS


def test_cli_lookup(reference_folder: Path):
    result = CliRunner().invoke(
        dicogis_cli,
        ["reference", "lookup", "Code INSEE", "--source", str(reference_folder)],
        env={"DICOGIS_REFERENCE_LOCALES": "fr-FR;fr"},
    )

    assert result.exit_code == 0, result.output
    assert "CODE_INSEE (fr-FR/administratif)" in result.output
    assert "Pattern: ^([0-9]{2}|2[AB])[0-9]{3}$" in result.output


def test_cli_lookup_of_an_unknown_field(reference_folder: Path):
    result = CliRunner().invoke(
        dicogis_cli,
        ["reference", "lookup", "population", "--source", str(reference_folder)],
        env={"DICOGIS_REFERENCE_LOCALES": "fr-FR"},
    )

    assert result.exit_code == 1


def test_cli_show(reference_folder: Path):
    result = CliRunner().invoke(
        dicogis_cli,
        ["reference", "show", "--source", str(reference_folder), "--language", "FR"],
    )

    assert result.exit_code == 0, result.output
    assert "test-reference 0.1.0" in result.output
    assert "Locales: fr-FR, fr" in result.output


def test_cli_without_source():
    result = CliRunner().invoke(dicogis_cli, ["reference", "show"])

    assert result.exit_code == 1


def test_cli_with_an_unreadable_source(tmp_path: Path):
    result = CliRunner().invoke(
        dicogis_cli, ["reference", "show", "--source", str(tmp_path / "nowhere")]
    )

    assert result.exit_code == 1
