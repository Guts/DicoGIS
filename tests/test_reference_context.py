#! python3  # noqa: E265

"""Tests for the contexts of the reference's attributes and DicoGIS's policy.

Usage from the repo root folder:
    pytest tests/test_reference_context.py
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
from dicogis.reference.catalog import (
    ContextMode,
    ReferenceAttribute,
    ReferenceCatalog,
    ReferenceContext,
)
from dicogis.reference.loader import (
    ReferenceSettings,
    ReferenceSourceError,
    ReferenceVersionError,
    check_version,
    load_reference,
)
from dicogis.reference.policy import ContextPolicy


# ##############################################################################
# ########## Globals ###############
# ##################################

LENIENT, STRICT = ContextMode.LENIENT, ContextMode.STRICT

PARCELLE_CONTEXT = {"tables": ["parcelle"], "fields_all": ["section", "prefixe"]}
FR_FR_FIELDS = [
    {
        "id": "fr-FR/adresse/numero-adresse",
        "name": "NUMERO",
        "title": "Numéro de l'adresse",
        "description": "Numéro de l'adresse dans la voie.",
        "type": "integer",
        "context": {"fields_any": ["voie_nom", "toponyme"]},
    },
    {
        "id": "fr-FR/cadastre/numero-parcelle",
        "name": "NUMERO",
        "title": "Numéro de la parcelle",
        "description": "Numéro de la parcelle dans sa section.",
        "type": "string",
        "context": PARCELLE_CONTEXT,
    },
    {
        "id": "fr-FR/bati/hauteur",
        "name": "HAUTEUR",
        "title": "Hauteur du bâtiment",
        "description": "Hauteur du bâtiment en mètres.",
        "type": "number",
        "aliases": ["HAUT_BATI"],
        "context": {"tables": ["batiment"]},
    },
    {
        "id": "fr-FR/transport/nature-troncon",
        "name": "NATURE",
        "title": "Nature du tronçon",
        "description": "Nature du tronçon de route.",
        "type": "string",
        "context": {"tables": ["troncon_de_route"]},
    },
    {
        "id": "fr-FR/bati/nature-batiment",
        "name": "NATURE",
        "title": "Nature du bâtiment",
        "description": "Nature du bâtiment.",
        "type": "string",
        "context": {"tables": ["batiment"]},
    },
    {
        "id": "fr-FR/cadastre/section",
        "name": "SECTION",
        "title": "Section cadastrale",
        "description": "Section cadastrale, sur 2 caractères.",
        "type": "string",
    },
    {
        "id": "fr-FR/cadastre/section-parcelle",
        "name": "SECTION",
        "title": "Section de la parcelle",
        "description": "Section de la parcelle.",
        "type": "string",
        "context": {"tables": ["parcelle"]},
    },
]
FR_FIELDS = [
    {
        "id": "fr/commun/hauteur",
        "name": "HAUTEUR",
        "title": "Hauteur",
        "description": "Hauteur, en mètres.",
        "type": "number",
    }
]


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
    ):
        monkeypatch.delenv(name, raising=False)


def _catalog(locales: tuple[str, ...] = ("fr-FR",)) -> ReferenceCatalog:
    """Build a catalog from the fields above.

    Args:
        locales: locales looked up, in order

    Returns:
        the catalog
    """
    catalog = ReferenceCatalog("test", "0.2.0", "memory", locales)
    for locale, fields in (("fr-FR", FR_FR_FIELDS), ("fr", FR_FIELDS)):
        catalog.add(
            ReferenceAttribute.from_descriptor(field, locale, "test")
            for field in fields
        )
    return catalog


def _write_reference(
    root: Path, version: str = "2026.12.0", format_version: str | None = "0.3.0"
) -> Path:
    """Write a reference holding the fields above in a folder.

    Args:
        root: folder to write in
        version: version of the data of the reference
        format_version: version of its format, None for none (up to 0.2.0)

    Returns:
        the folder
    """
    files = {
        "index.json": {
            "name": "test-reference",
            "version": version,
            **({"format_version": format_version} if format_version else {}),
            "locales": {"fr-FR": ["schemas/fr-FR/test.json"]},
        },
        "schemas/fr-FR/test.json": {"name": "test", "fields": FR_FR_FIELDS},
    }
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")
    return root


# ##############################################################################
# ########## Tests #################
# ##################################


def test_context_is_read_normalized():
    context = ReferenceContext.from_descriptor(
        {"tables": ["Parcelle"], "fields_all": ["Préfixe", "SECTION"]}
    )

    assert context == ReferenceContext(
        tables=("parcelle",), fields_all=frozenset({"prefixe", "section"})
    )
    assert context.criteria == 3
    assert context.describe() == "tables: parcelle; fields_all: prefixe, section"


@pytest.mark.parametrize("value", [None, "parcelle", {}, {"unknown": ["x"]}])
def test_no_context(value):
    assert ReferenceContext.from_descriptor(value) is None


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("parcelle", True),
        ("pci_parcelle_33", True),
        ("parcelles", False),
        ("sous_parcelle_x", True),
        (None, False),
    ],
)
def test_table_matches_whole_words(table, expected):
    context = ReferenceContext(tables=("parcelle",))

    assert (context.matches(table, frozenset()) is not None) is expected


def test_without_context_only_attributes_without_context_apply():
    catalog = _catalog()

    assert catalog.lookup("NUMERO") is None
    assert catalog.lookup("HAUTEUR") is None
    assert catalog.lookup("SECTION").id == "fr-FR/cadastre/section"


@pytest.mark.parametrize(
    ("table", "fields", "expected"),
    [
        ("adresses", ["voie_nom", "suffixe"], "fr-FR/adresse/numero-adresse"),
        ("parcelle", ["section", "prefixe"], "fr-FR/cadastre/numero-parcelle"),
        ("parcelle", ["section"], None),
        ("lots", ["section", "prefixe"], None),
    ],
)
def test_context_picks_the_attribute(table, fields, expected):
    attribute = _catalog().lookup("numero", table_name=table, field_names=fields)

    assert (attribute.id if attribute else None) == expected


def test_most_precise_context_wins():
    # both contexts are met: the parcel's has 3 criteria, the address's 1
    attribute = _catalog().lookup(
        "NUMERO", table_name="parcelle", field_names=["section", "prefixe", "toponyme"]
    )

    assert attribute.id == "fr-FR/cadastre/numero-parcelle"


def test_met_context_wins_over_no_context():
    catalog = _catalog()

    assert catalog.lookup("SECTION", table_name="parcelle").id == (
        "fr-FR/cadastre/section-parcelle"
    )
    assert catalog.lookup("SECTION", table_name="lots").id == "fr-FR/cadastre/section"


def test_tie_describes_nothing(caplog: pytest.LogCaptureFixture):
    catalog = _catalog()
    catalog.add(
        [
            ReferenceAttribute.from_descriptor(
                {
                    "id": "fr-FR/test/nature-batiment-bis",
                    "name": "NATURE",
                    "description": "Same context.",
                    "context": {"tables": ["batiment"]},
                },
                "fr-FR",
                "test",
            )
        ]
    )

    with caplog.at_level(logging.INFO):
        assert catalog.lookup("NATURE", table_name="batiment") is None
    assert "fr-FR/test/nature-batiment-bis" in caplog.text


def test_context_applies_to_aliases():
    catalog = _catalog()

    assert catalog.lookup("haut_bati", table_name="batiment").id == "fr-FR/bati/hauteur"


def test_unmet_context_looks_in_the_next_locale():
    catalog = _catalog(("fr-FR", "fr"))

    assert catalog.lookup("HAUTEUR", table_name="arbres").id == "fr/commun/hauteur"
    assert catalog.lookup("HAUTEUR", table_name="batiment").id == "fr-FR/bati/hauteur"


def test_lenient_applies_the_only_attribute_of_a_name():
    catalog = _catalog()

    assert catalog.lookup("HAUTEUR", mode=LENIENT).id == "fr-FR/bati/hauteur"
    # several attributes of that name: still ambiguous
    assert catalog.lookup("NATURE", mode=LENIENT) is None
    assert catalog.lookup("NUMERO", mode=LENIENT) is None


def test_mode_by_attribute_wins():
    catalog = _catalog()

    assert (
        catalog.lookup("HAUTEUR", attribute_modes={"fr-FR/bati/hauteur": LENIENT}).id
        == "fr-FR/bati/hauteur"
    )
    assert (
        catalog.lookup(
            "HAUTEUR", mode=LENIENT, attribute_modes={"fr-FR/bati/hauteur": STRICT}
        )
        is None
    )


@pytest.mark.parametrize(
    "version", ["0.1.0", "0.2.0", "0.2.9", "v0.2.1", "0.3.0", "0.3.4", "0.4.0"]
)
def test_supported_versions(version: str):
    check_version(version, "test")


@pytest.mark.parametrize("version", ["0.5.0", "1.0.0"])
def test_more_recent_version_is_refused(version: str, caplog: pytest.LogCaptureFixture):
    with pytest.raises(ReferenceVersionError, match="more recent"):
        check_version(version, "test")
    assert "Update DicoGIS" in caplog.text


def test_unknown_version_is_read(caplog: pytest.LogCaptureFixture):
    check_version("", "test")

    assert "unknown" in caplog.text


def test_load_refuses_a_more_recent_reference(tmp_path: Path):
    _write_reference(tmp_path, format_version="0.5.0")

    with pytest.raises(ReferenceSourceError):
        load_reference(ReferenceSettings(str(tmp_path), ("fr-FR",)))


def test_load_reads_new_data_in_a_known_format(tmp_path: Path):
    _write_reference(tmp_path, version="2027.01.0")

    catalog = load_reference(ReferenceSettings(str(tmp_path), ("fr-FR",)))

    assert (catalog.version, catalog.format_version) == ("2027.01.0", "0.3.0")


def test_load_reads_a_reference_without_format_version(tmp_path: Path):
    _write_reference(tmp_path, version="0.2.0", format_version=None)

    catalog = load_reference(ReferenceSettings(str(tmp_path), ("fr-FR",)))

    assert (catalog.version, catalog.format_version) == ("0.2.0", "0.2.0")


def test_load_refuses_an_old_reference_of_a_more_recent_format(tmp_path: Path):
    # a single version standing for the format, as up to 0.2.0
    _write_reference(tmp_path, version="0.5.0", format_version=None)

    with pytest.raises(ReferenceVersionError):
        load_reference(ReferenceSettings(str(tmp_path), ("fr-FR",)))


def test_load_reads_ids_and_contexts(tmp_path: Path):
    catalog = load_reference(
        ReferenceSettings(str(_write_reference(tmp_path)), ("fr-FR",))
    )

    attribute = catalog.lookup(
        "NUMERO", table_name="parcelle", field_names=["section", "prefixe"]
    )
    assert attribute.id == "fr-FR/cadastre/numero-parcelle"
    assert attribute.context.tables == ("parcelle",)


def test_policy_defaults():
    policy = ContextPolicy.from_environment()

    assert policy == ContextPolicy()
    assert policy.mode_for("/data/x.shp") is STRICT


def test_policy_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DICOGIS_REFERENCE_CONTEXT_MODE", "Lenient")
    monkeypatch.setenv(
        "DICOGIS_REFERENCE_CONTEXT_RULES",
        "*/cadastre/*=strict; */BDTOPO/*=lenient ;"
        "attribute:fr-FR/bati/hauteur=strict;;",
    )

    policy = ContextPolicy.from_environment()

    assert policy.mode is LENIENT
    assert policy.dataset_rules == (("*/cadastre/*", STRICT), ("*/BDTOPO/*", LENIENT))
    assert policy.attribute_modes == {"fr-FR/bati/hauteur": STRICT}


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("/data/cadastre/parcelles.shp", STRICT),
        (r"C:\data\BDTopo\batiment.shp", LENIENT),
        ("bdtopo/public.batiment", STRICT),
        ("cadastre_service/cadastre/public.parcelle", STRICT),
        (None, LENIENT),
    ],
)
def test_policy_mode_by_dataset(location, expected):
    policy = ContextPolicy.from_environment(
        mode="lenient", rules="*/cadastre/*=strict;*/bdtopo/*=lenient;bdtopo/*=strict"
    )

    assert policy.mode_for(location) is expected


def test_policy_ignores_invalid_values(caplog: pytest.LogCaptureFixture):
    policy = ContextPolicy.from_environment(
        mode="sometimes", rules="*.shp;=strict;*.gpkg=maybe;*.tab=lenient"
    )

    assert policy == ContextPolicy(dataset_rules=(("*.tab", LENIENT),))
    assert caplog.text.count("Invalid") == 4


def test_cli_lookup_with_a_context(tmp_path: Path):
    source = str(_write_reference(tmp_path))
    runner = CliRunner(env={"DICOGIS_REFERENCE_LOCALES": "fr-FR"})
    arguments = ["reference", "lookup", "numero", "--source", source]

    assert runner.invoke(dicogis_cli, arguments).exit_code == 1
    result = runner.invoke(
        dicogis_cli,
        [*arguments, "--table", "parcelle", "--with-fields", "section, prefixe"],
    )
    assert result.exit_code == 0, result.output
    assert "Id: fr-FR/cadastre/numero-parcelle" in result.output
    assert "Context: tables: parcelle; fields_all: prefixe, section" in result.output


def test_cli_lookup_lenient(tmp_path: Path):
    source = str(_write_reference(tmp_path))
    arguments = ["reference", "lookup", "hauteur", "--source", source]
    runner = CliRunner(env={"DICOGIS_REFERENCE_LOCALES": "fr-FR"})

    result = runner.invoke(dicogis_cli, [*arguments, "--context-mode", "lenient"])
    assert result.exit_code == 0, result.output
    assert "Id: fr-FR/bati/hauteur" in result.output

    result = runner.invoke(
        dicogis_cli,
        arguments,
        env={"DICOGIS_REFERENCE_CONTEXT_RULES": "attribute:fr-FR/bati/hauteur=lenient"},
    )
    assert result.exit_code == 0, result.output


def test_cli_show_ids_and_contexts(tmp_path: Path):
    result = CliRunner().invoke(
        dicogis_cli,
        ["reference", "show", "--source", str(_write_reference(tmp_path))],
        env={"COLUMNS": "250", "DICOGIS_REFERENCE_LOCALES": "fr-FR"},
    )

    assert result.exit_code == 0, result.output
    assert "test-reference 2026.12.0 (format 0.3.0)" in result.output
    assert "fr-FR/cadastre/numero-parcelle" in result.output
    assert "tables: parcelle; fields_all: prefixe, section" in result.output
