#! python3  # noqa: E265

"""Tests for the reference of attributes in the Excel workbook: the dataset model
followed, the description of the fields, the summary.

Usage from the repo root folder:
    pytest tests/test_export_xlsx_reference.py
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# standard library
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

# 3rd party
import pytest
from openpyxl import load_workbook

# project
from dicogis.export.to_xlsx import MetadatasetSerializerXlsx
from dicogis.export.xlsx_attributes import AttributesCollector
from dicogis.models.dataset_model import FollowedModel
from dicogis.models.feature_attributes import AttributeField
from dicogis.models.metadataset import (
    MetaDataset,
    MetaRasterDataset,
    MetaVectorDataset,
)
from dicogis.utils.texts import TextsManager


# ############################################################################
# ########## Globals #############
# ################################

# what the stub reference tells of the fields: name -> (id, title, description)
DESCRIPTIONS = {
    "code_insee": ("fr-FR/administratif/code-insee", "Code INSEE", "Commune."),
    "libelle": ("fr-FR/urbanisme/libelle-zone", "Libellé de zone", "Nom court."),
}


class _StubEnricher:
    """Describes the fields named in DESCRIPTIONS, the zones following a model."""

    catalog = SimpleNamespace(name="test-reference", version="2026.12.0")

    def enrich(self, metadataset: MetaDataset) -> MetaDataset:
        for field in getattr(metadataset, "feature_attributes", None) or []:
            if field.name in DESCRIPTIONS:
                (
                    field.reference_id,
                    field.reference_title,
                    field.reference_description,
                ) = DESCRIPTIONS[field.name]
                field.reference_source = "https://example.org/"
        if metadataset.name == "zones":
            metadataset.dataset_model = FollowedModel(
                id="fr-FR/cnig/plu",
                title="PLU",
                schema_url="https://example.org/plu.json",
                version="2024",
                share=0.92,
            )
        return metadataset


@lru_cache
def _texts() -> dict:
    """Real EN localized strings, loaded once."""
    return TextsManager(locale_folder=Path("locale")).load_texts(language_code="EN")


def _vector(name: str, *field_names: str) -> MetaVectorDataset:
    return MetaVectorDataset(
        name=name,
        path=Path("data", f"{name}.shp"),
        parent_folder_name="data",
        dataset_type="flat_vector",
        format_gdal_long_name="ESRI Shapefile",
        feature_attributes=[
            AttributeField(name=field, data_type="String", length=10)
            for field in field_names
        ],
        processing_succeeded=True,
    )


def _write(tmp_path: Path, enricher: object | None, *metadatasets: MetaDataset) -> Path:
    output = tmp_path / "inventory.xlsx"
    serializer = MetadatasetSerializerXlsx(
        localized_strings=_texts(), output_path=output, opt_raw_path=True
    )
    serializer.enricher = enricher
    serializer.pre_serializing(has_vector=True, has_raster=True)
    for metadataset in metadatasets:
        serializer.serialize_metadaset(metadataset)
    serializer.post_serializing()
    return output


def _rows(path: Path, title: str) -> list[dict]:
    """Rows of a sheet, keyed by their header."""
    rows = list(load_workbook(path)[title].iter_rows(values_only=True))
    return [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]


def _headers(path: Path, title: str) -> list:
    return [cell.value for cell in load_workbook(path)[title][1]]


def _summary(path: Path) -> dict:
    """Label -> value of the first two columns of the summary."""
    sheet = load_workbook(path)[_texts()["sheet_summary"]]
    return {
        row[0]: row[1]
        for row in sheet.iter_rows(values_only=True)
        if row[0] is not None
    }


# ############################################################################
# ########## Tests #############
# ################################


def test_no_reference_no_column(tmp_path: Path):
    output = _write(tmp_path, None, _vector("zones", "libelle"))

    texts = _texts()
    assert texts["dataset_model"] not in _headers(output, texts["sheet_vectors"])
    assert texts["attr_ref_id"] not in _headers(output, texts["sheet_attributes"])
    assert texts["attr_ref_id"] not in _headers(output, texts["sheet_dictionary"])
    assert texts["ctx_reference"] not in _summary(output)


def test_dataset_model_before_the_errors(tmp_path: Path):
    output = _write(
        tmp_path, _StubEnricher(), _vector("zones", "libelle"), _vector("roads", "id")
    )

    texts = _texts()
    headers = _headers(output, texts["sheet_vectors"])
    assert headers[-2:] == [texts["dataset_model"], texts["gdal_warn"]]
    rows = _rows(output, texts["sheet_vectors"])
    assert [row[texts["dataset_model"]] for row in rows] == ["PLU 2024 (92%)", None]
    # rasters have no fields, hence no model
    assert texts["dataset_model"] not in _headers(output, texts["sheet_rasters"])


def test_fields_described_by_the_reference(tmp_path: Path):
    output = _write(tmp_path, _StubEnricher(), _vector("communes", "code_insee", "pop"))

    texts = _texts()
    rows = {
        row[texts["attr_field"]]: row
        for row in _rows(output, texts["sheet_attributes"])
    }
    insee = rows["code_insee"]
    assert insee[texts["attr_ref_id"]] == "fr-FR/administratif/code-insee"
    assert insee[texts["attr_ref_title"]] == "Code INSEE"
    assert insee[texts["attr_ref_description"]] == "Commune."
    assert insee[texts["attr_ref_source"]] == "https://example.org/"
    # the native description stays empty
    assert insee[texts["attr_description"]] is None
    assert rows["pop"][texts["attr_ref_id"]] is None


def test_native_description_explained_in_its_header(tmp_path: Path):
    output = _write(tmp_path, None, _vector("communes", "code_insee"))

    texts = _texts()
    sheet = load_workbook(output)[texts["sheet_attributes"]]
    headers = [cell for cell in sheet[1] if cell.comment is not None]
    assert [cell.value for cell in headers] == [texts["attr_description"]]
    assert texts["attr_ref_description"] in headers[0].comment.text


def test_dictionary_sheet(tmp_path: Path):
    output = _write(
        tmp_path,
        _StubEnricher(),
        _vector("zones", "libelle"),
        _vector("prescriptions", "libelle"),
    )

    texts = _texts()
    headers = _headers(output, texts["sheet_dictionary"])
    assert texts["attr_ref_source"] not in headers
    (libelle,) = _rows(output, texts["sheet_dictionary"])
    assert libelle[texts["attr_ref_title"]] == "Libellé de zone"
    assert libelle[texts["attr_ref_description"]] == "Nom court."


def test_summary_tells_the_reference(tmp_path: Path):
    output = _write(
        tmp_path,
        _StubEnricher(),
        _vector("zones", "libelle", "id"),
        _vector("communes", "code_insee"),
        MetaRasterDataset(name="ortho", dataset_type="flat_raster"),
    )

    summary = _summary(output)
    texts = _texts()
    assert summary[texts["ctx_reference"]] == "test-reference 2026.12.0"
    assert summary[texts["ctx_reference_fields"]] == "2 / 3"
    assert summary["PLU 2024"] == 1


def test_dictionary_lists_each_description():
    collector = AttributesCollector()
    for dataset, description in (
        ("zones", "Nom court de la zone."),
        ("prescriptions", "Description de la prescription."),
        ("secteurs", "Nom court de la zone."),
        ("routes", None),
    ):
        field = AttributeField(
            name="LIBELLE",
            reference_id=f"fr-FR/urbanisme/{dataset}" if description else None,
            reference_title=dataset if description else None,
            reference_description=description,
        )
        collector.add("vector", dataset, None, None, [field])

    (entry,) = collector.dictionary()

    assert entry.reference_descriptions == (
        "Nom court de la zone. | Description de la prescription. | "
        "Nom court de la zone."
    )
    assert entry.reference_titles == "zones | prescriptions | secteurs"


@pytest.mark.parametrize("language", ["EN", "FR", "ES"])
def test_reference_strings_translated(language: str):
    texts = TextsManager(locale_folder=Path("locale")).load_texts(
        language_code=language
    )

    for key in (
        "attr_ref_id",
        "attr_ref_title",
        "attr_ref_description",
        "attr_ref_source",
        "attr_description_note",
        "dataset_model",
        "ctx_reference",
        "ctx_reference_fields",
        "by_model",
    ):
        assert texts.get(key), key
