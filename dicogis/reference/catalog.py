#! python3  # noqa: E265

"""Attributes of the reference, as DicoGIS looks them up.

A field of a dataset matches an attribute of the reference when their names are equal
once normalized, the attribute's name or one of its aliases. Locales are read in the
order asked for: the first one describing a field wins.

A name may describe several attributes of a locale, each with its own context: the
table and the other fields of the datasets it applies to. Among them, the attribute
whose context is met by the most criteria wins; a tie describes nothing. Whether an
attribute whose context isn't met still applies is DicoGIS's policy (ContextMode),
not the reference's.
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
from enum import StrEnum
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from dicogis.reference.models import DatasetModel, ModelMatch, ModelMatcher


# ##############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)


# ##############################################################################
# ########## Classes ###############
# ##################################


class ContextMode(StrEnum):
    """How an attribute whose context isn't met is used.

    Attributes:
        STRICT: never: only an attribute without context, or whose context is met,
            describes a field
        LENIENT: when it's the only attribute of that name in the locale, it describes
            the field anyway
    """

    STRICT = "strict"
    LENIENT = "lenient"


@dataclass(frozen=True)
class ReferenceContext:
    """Datasets an attribute applies to, all criteria given being required.

    Names are normalized.

    Attributes:
        tables: names of the table or layer, one of them as whole words
        fields_all: fields the dataset holds, all of them
        fields_any: fields the dataset holds, one of them at least
    """

    tables: tuple[str, ...] = ()
    fields_all: frozenset[str] = frozenset()
    fields_any: frozenset[str] = frozenset()

    @classmethod
    def from_descriptor(cls, value: object) -> ReferenceContext | None:
        """Read the context of a field descriptor.

        Args:
            value: the "context" property of the field, if any

        Returns:
            the context, None if the field has none or it holds no known criterion
        """
        if not isinstance(value, dict):
            return None
        context = cls(
            tables=tuple(normalize_name(name) for name in _texts(value.get("tables"))),
            fields_all=frozenset(
                normalize_name(name) for name in _texts(value.get("fields_all"))
            ),
            fields_any=frozenset(
                normalize_name(name) for name in _texts(value.get("fields_any"))
            ),
        )
        return context if context.criteria else None

    @property
    def criteria(self) -> int:
        """Count the criteria of the context.

        Returns:
            number of criteria: tables, each field of fields_all, fields_any
        """
        return bool(self.tables) + len(self.fields_all) + bool(self.fields_any)

    def describe(self) -> str:
        """Describe the context in a line, for people.

        Returns:
            criteria given, e.g. "tables: parcelle; fields_all: prefixe, section"
        """
        criteria = {
            "tables": self.tables,
            "fields_all": sorted(self.fields_all),
            "fields_any": sorted(self.fields_any),
        }
        return "; ".join(
            f"{key}: {', '.join(names)}" for key, names in criteria.items() if names
        )

    def matches(
        self, table_name: str | None, field_names: frozenset[str]
    ) -> int | None:
        """Tell how well a dataset meets the context.

        Args:
            table_name: name of the table or layer of the dataset, normalized
            field_names: fields of the dataset, normalized, except the one described

        Returns:
            number of criteria met, all of them, or None if one isn't met
        """
        if self.tables and not (
            table_name and any(_has_words(table_name, name) for name in self.tables)
        ):
            return None
        if not self.fields_all <= field_names:
            return None
        if self.fields_any and not self.fields_any & field_names:
            return None
        return self.criteria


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
        id: stable identifier in the reference, e.g. fr-FR/adresse/numero-adresse
        context: datasets it applies to, None if it applies to any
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
    id: str | None = None
    context: ReferenceContext | None = None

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
            id=_text(descriptor.get("id")),
            context=ReferenceContext.from_descriptor(descriptor.get("context")),
        )


@dataclass
class ReferenceCatalog:
    """Attributes of the reference, for the locales asked for.

    Attributes:
        name: name of the reference, from its index
        version: version of the data of the reference, from its index, e.g.
            2026.12.0
        source: where it was read from: folder, file or URL
        locales: locales read, in the order they're looked up in
        format_version: version of the format of the reference, e.g. 0.4.0
        model_matcher: recognizes the datasets following its dataset models
    """

    name: str
    version: str
    source: str
    locales: tuple[str, ...]
    format_version: str = ""
    model_matcher: ModelMatcher | None = field(default=None, repr=False, compare=False)
    # locale -> normalized name or alias -> attributes it describes
    _by_locale: dict[str, dict[str, list[ReferenceAttribute]]] = field(
        default_factory=dict, repr=False, compare=False
    )

    @property
    def attributes(self) -> list[ReferenceAttribute]:
        """Attributes of the reference, without duplicates.

        Returns:
            attributes, by locale in the order they're looked up in, then in the order
            they were added
        """
        return list(
            dict.fromkeys(
                attribute
                for locale in self.locales
                for attributes in self._by_locale.get(locale, {}).values()
                for attribute in attributes
            )
        )

    @property
    def models(self) -> list[DatasetModel]:
        """Dataset models of the reference.

        Returns:
            models, by locale in the order they're looked up in
        """
        if self.model_matcher is None:
            return []
        return [
            model
            for locale in self.locales
            for model in self.model_matcher.models.get(locale, [])
        ]

    def match_model(
        self,
        field_names: Iterable[str],
        table_name: str | None = None,
        mode: ContextMode = ContextMode.STRICT,
        model_modes: Mapping[str, ContextMode] | None = None,
    ) -> ModelMatch | None:
        """Find the dataset model a dataset follows.

        Args:
            field_names: names of the fields of the dataset
            table_name: name of its table or layer, if known
            mode: strict: the share of the fields of the schema is required;
                lenient: the criteria of the model are enough
            model_modes: mode by model id, overriding the one above

        Returns:
            the model followed and its version, None if none, or several as well
        """
        if self.model_matcher is None:
            return None
        return self.model_matcher.match(field_names, table_name, mode, model_modes)

    def add(self, attributes: Iterable[ReferenceAttribute]) -> None:
        """Add attributes, each to its locale.

        Args:
            attributes: attributes to add
        """
        for attribute in attributes:
            by_name = self._by_locale.setdefault(attribute.locale, {})
            for name in dict.fromkeys(
                normalize_name(name) for name in (attribute.name, *attribute.aliases)
            ):
                by_name.setdefault(name, []).append(attribute)

    def lookup(
        self,
        field_name: str | None,
        table_name: str | None = None,
        field_names: Iterable[str] = (),
        mode: ContextMode = ContextMode.STRICT,
        attribute_modes: Mapping[str, ContextMode] | None = None,
    ) -> ReferenceAttribute | None:
        """Find the attribute describing a field.

        Without a table nor other fields, only attributes without context describe a
        field (in strict mode).

        Args:
            field_name: name of the field, as read in the dataset
            table_name: name of the table or layer of the dataset, if known
            field_names: names of the fields of the dataset, if known
            mode: how an attribute whose context isn't met is used
            attribute_modes: mode by attribute id, overriding the one above

        Returns:
            the attribute, or None if the reference doesn't describe the field, or
            describes it more than one way
        """
        if not field_name:
            return None
        name = normalize_name(field_name)
        others = frozenset(normalize_name(other) for other in field_names) - {name}
        table = normalize_name(table_name) if table_name else None
        for locale in self.locales:
            candidates = self._by_locale.get(locale, {}).get(name)
            if not candidates:
                continue
            found = _pick(candidates, table, others, mode, attribute_modes or {})
            if found is not _NOT_FOUND:
                return found
        return None


# value telling that a locale doesn't describe a field: look in the next one
_NOT_FOUND = object()


# ##############################################################################
# ########## Functions #############
# ##################################


def _pick(
    candidates: list[ReferenceAttribute],
    table: str | None,
    others: frozenset[str],
    mode: ContextMode,
    attribute_modes: Mapping[str, ContextMode],
) -> ReferenceAttribute | None | object:
    """Pick, among the attributes of a locale sharing a name, the one of a field.

    Args:
        candidates: attributes of the locale having the field's name or alias
        table: normalized name of the table or layer, if known
        others: normalized names of the other fields of the dataset
        mode: how an attribute whose context isn't met is used
        attribute_modes: mode by attribute id, overriding the one above

    Returns:
        the attribute; None if it's ambiguous; _NOT_FOUND if none applies, so that
        the next locale is looked in
    """
    scored = [
        (score, attribute)
        for attribute in candidates
        if attribute.context
        and (score := attribute.context.matches(table, others)) is not None
    ]
    if scored:
        best = max(score for score, _ in scored)
        winners = [attribute for score, attribute in scored if score == best]
        if len(winners) == 1:
            return winners[0]
        logger.info(
            f"Reference: '{candidates[0].name}' matches several attributes as well, "
            f"none used: {', '.join(str(winner.id) for winner in winners)}."
        )
        return None

    without_context = [attribute for attribute in candidates if not attribute.context]
    if without_context:
        return without_context[0]

    if len(candidates) == 1:
        attribute = candidates[0]
        if attribute_modes.get(attribute.id or "", mode) is ContextMode.LENIENT:
            return attribute
        return _NOT_FOUND
    if any(
        attribute_modes.get(attribute.id or "", mode) is ContextMode.LENIENT
        for attribute in candidates
    ):
        logger.info(
            f"Reference: no context of '{candidates[0].name}' is met and it has "
            "several attributes, none used."
        )
    return _NOT_FOUND


def _has_words(text: str, words: str) -> bool:
    """Tell if a normalized name holds other normalized words, as whole words.

    Args:
        text: normalized name, e.g. bdtopo_batiment_33
        words: normalized words, e.g. batiment

    Returns:
        True if it does
    """
    return f"_{words}_" in f"_{text}_"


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
