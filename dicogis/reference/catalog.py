#! python3  # noqa: E265

"""Attributes of the reference, as DicoGIS looks them up.

A field of a dataset matches an attribute of the reference when their names are equal
once normalized, the attribute's name or one of its aliases. Locales are read in the
order asked for: the first one describing a field wins.
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from collections.abc import Iterable


# ##############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)


# ##############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class ReferenceAttribute:
    """An attribute of the reference.

    Attributes:
        name: reference name, e.g. CODE_INSEE
        title: short label
        description: what the values are
        locale: locale of the schema describing it, e.g. fr-FR
        schema: name of that schema, e.g. administratif
        data_type: Table Schema type: string, integer, number...
        pattern: regular expression the values follow, if any
        unit: unit of the values, if any
        source: URL of the definition the description relies on, if any
        aliases: other names of the attribute in datasets
        keywords: keywords the attribute brings to a dataset holding it
    """

    name: str
    title: str
    description: str
    locale: str
    schema: str
    data_type: str | None = None
    pattern: str | None = None
    unit: str | None = None
    source: str | None = None
    aliases: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()

    @classmethod
    def from_descriptor(
        cls, descriptor: dict, locale: str, schema: str
    ) -> ReferenceAttribute | None:
        """Read a field descriptor of a Table Schema.

        Args:
            descriptor: field descriptor, as read from the schema
            locale: locale of the schema
            schema: name of the schema

        Returns:
            the attribute, None if the descriptor lacks a name or a description: the
            reference's own validation refuses it, a consumer just skips it
        """
        name = descriptor.get("name")
        description = descriptor.get("description")
        if not isinstance(name, str) or not name.strip():
            logger.warning(
                f"Reference {locale}/{schema}: field without a name skipped."
            )
            return None
        if not isinstance(description, str) or not description.strip():
            logger.warning(
                f"Reference {locale}/{schema}: field '{name}' without a description "
                "skipped."
            )
            return None
        constraints = descriptor.get("constraints")
        return cls(
            name=name,
            title=_text(descriptor.get("title")) or name,
            description=description.strip(),
            locale=locale,
            schema=schema,
            data_type=_text(descriptor.get("type")),
            pattern=(
                _text(constraints.get("pattern"))
                if isinstance(constraints, dict)
                else None
            ),
            unit=_text(descriptor.get("unit")),
            source=_text(descriptor.get("source")),
            aliases=_texts(descriptor.get("aliases")),
            keywords=_texts(descriptor.get("keywords")),
        )


@dataclass
class ReferenceCatalog:
    """Attributes of the reference, for the locales asked for.

    Attributes:
        name: name of the reference, from its index
        version: version of the reference, from its index
        source: where it was read from: folder, file or URL
        locales: locales read, in the order they're looked up in
    """

    name: str
    version: str
    source: str
    locales: tuple[str, ...]
    _by_name: dict[str, ReferenceAttribute] = field(
        default_factory=dict, repr=False, compare=False
    )

    @property
    def attributes(self) -> list[ReferenceAttribute]:
        """Attributes that a field can match, without duplicates.

        Returns:
            attributes, in the order they were added
        """
        return list(dict.fromkeys(self._by_name.values()))

    def add(self, attributes: Iterable[ReferenceAttribute]) -> None:
        """Add the attributes of a locale, after the ones already added.

        A name or an alias already known keeps its attribute: an earlier locale wins.

        Args:
            attributes: attributes to add
        """
        for attribute in attributes:
            for name in (attribute.name, *attribute.aliases):
                self._by_name.setdefault(normalize_name(name), attribute)

    def lookup(self, field_name: str | None) -> ReferenceAttribute | None:
        """Find the attribute describing a field.

        Args:
            field_name: name of the field, as read in the dataset

        Returns:
            the attribute, or None if the reference doesn't describe the field
        """
        if not field_name:
            return None
        return self._by_name.get(normalize_name(field_name))


# ##############################################################################
# ########## Functions #############
# ##################################


def normalize_name(name: str) -> str:
    """Normalize a field name the way the reference prescribes it.

    Same as normalize_name() in scripts/validate.py of geo-metadata-reference-db:
    accents dropped, case folded, any run of characters other than ASCII letters and
    digits replaced by a single "_", leading and trailing "_" dropped. "Code INSEE",
    "code-insee" and "CODE_INSEE" all give "code_insee".

    Args:
        name: field name or alias

    Returns:
        normalized name
    """
    decomposed = unicodedata.normalize("NFKD", name)
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return re.sub(r"[^0-9a-z]+", "_", without_accents.casefold()).strip("_")


def _text(value: object) -> str | None:
    """Keep a non-empty text.

    Args:
        value: value read from the schema

    Returns:
        the text, stripped, or None
    """
    return value.strip() or None if isinstance(value, str) else None


def _texts(value: object) -> tuple[str, ...]:
    """Keep the non-empty texts of a list.

    Args:
        value: value read from the schema

    Returns:
        the texts, stripped
    """
    if not isinstance(value, list):
        return ()
    return tuple(text for item in value if (text := _text(item)))
