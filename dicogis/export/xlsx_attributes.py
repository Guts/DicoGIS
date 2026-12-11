#! python3  # noqa: E265

"""Fields of the datasets written in the Excel workbook: collected while the rows are
written, for the sheet of the attributes (a row per field of each dataset) and the
attribute dictionary (a row per field name, with the datasets holding it), computed by
DicoGIS rather than a pivot table, which openpyxl can't create.
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# project
from dicogis.models.feature_attributes import AttributeField


# ##############################################################################
# ########## Globals ###############
# ##################################

# between the descriptions of a field name meaning different things depending on the
# datasets (LIBELLE of a zone, of a prescription...)
REFERENCE_SEPARATOR = " | "

# ##############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class AttributeRecord:
    """A field of a dataset.

    Attributes:
        sheet_id: id of the sheet of the dataset (vector, filedb, cad, sgbd)
        dataset: name of the dataset: file, table
        layer: name of the layer, for a file database
        path: path of the dataset, None for a table
        field: the field
    """

    sheet_id: str
    dataset: str
    layer: str | None
    path: Path | None
    field: AttributeField

    @property
    def dataset_label(self) -> str:
        """Name of the dataset, with its layer.

        Returns:
            dataset, or dataset / layer
        """
        return f"{self.dataset} / {self.layer}" if self.layer else self.dataset


@dataclass(frozen=True)
class DictionaryEntry:
    """A field name and the datasets holding it.

    Attributes:
        name: name of the field, its most common spelling
        datasets_count: datasets holding it, a layer of a file database counting as a
            dataset
        types: its types, the most common first, with their counts when several
        lengths: its length, or the range of its lengths
        datasets: the datasets holding it
        reference_ids: identifiers of the attributes of the reference describing
            it, several when it means different things depending on the datasets
        reference_titles: their titles
        reference_descriptions: their descriptions
    """

    name: str
    datasets_count: int
    types: str
    lengths: str
    datasets: str
    reference_ids: str = ""
    reference_titles: str = ""
    reference_descriptions: str = ""


@dataclass
class AttributesCollector:
    """Fields of the datasets written, collected while writing.

    Attributes:
        records: the fields, in the order of the datasets
    """

    records: list[AttributeRecord] = field(default_factory=list)

    def add(
        self,
        sheet_id: str,
        dataset: str,
        layer: str | None,
        path: Path | None,
        fields: object,
    ) -> None:
        """Collect the fields of a dataset.

        Args:
            sheet_id: id of the sheet of the dataset
            dataset: name of the dataset
            layer: name of the layer, for a file database
            path: path of the dataset
            fields: its fields, anything but a sequence of fields being ignored
        """
        if not isinstance(fields, (list, tuple)):
            return
        self.records.extend(
            AttributeRecord(sheet_id, dataset, layer, path, attribute)
            for attribute in fields
            if isinstance(attribute, AttributeField) and attribute.name
        )

    def dictionary(self) -> list[DictionaryEntry]:
        """A row per field name, names differing by their case only gathered (NOM,
        nom): the most held first.

        Returns:
            entries of the dictionary
        """
        groups: dict[str, list[AttributeRecord]] = {}
        for record in self.records:
            groups.setdefault(record.field.name.casefold(), []).append(record)

        entries = []
        for records in groups.values():
            spellings = Counter(record.field.name for record in records)
            types = Counter(record.field.data_type or "?" for record in records)
            lengths = sorted(
                {record.field.length for record in records if record.field.length}
            )
            datasets = list(dict.fromkeys(record.dataset_label for record in records))
            # homonym files (lines.shp in several folders) are distinct datasets
            datasets_count = len(
                {
                    (record.sheet_id, record.path, record.dataset, record.layer)
                    for record in records
                }
            )
            references = list(
                dict.fromkeys(
                    (
                        record.field.reference_id or "",
                        record.field.reference_title or "",
                        record.field.reference_description or "",
                    )
                    for record in records
                    if record.field.reference_description
                )
            )
            entries.append(
                DictionaryEntry(
                    name=spellings.most_common(1)[0][0],
                    datasets_count=datasets_count,
                    types=", ".join(
                        f"{data_type} ({count})" if len(types) > 1 else data_type
                        for data_type, count in types.most_common()
                    ),
                    lengths=(
                        ""
                        if not lengths
                        else str(lengths[0])
                        if len(lengths) == 1
                        else f"{lengths[0]}-{lengths[-1]}"
                    ),
                    datasets="; ".join(datasets),
                    reference_ids=REFERENCE_SEPARATOR.join(
                        reference[0] for reference in references
                    ),
                    reference_titles=REFERENCE_SEPARATOR.join(
                        reference[1] for reference in references
                    ),
                    reference_descriptions=REFERENCE_SEPARATOR.join(
                        reference[2] for reference in references
                    ),
                )
            )
        return sorted(entries, key=lambda entry: (-entry.datasets_count, entry.name))
