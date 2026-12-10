#! python3  # noqa: E265

"""Dataset models of the reference: recognizing a dataset that follows a schema.

A dataset model points to a schema published elsewhere (a Table Schema of
schema.data.gouv.fr, an internal one) and tells how to recognize a dataset following
it: criteria on its table and fields, like the context of an attribute, then the share
of the fields of the schema found in the dataset (min_share). The schema itself is read
only when the criteria are met, once per version, through the reader of the reference.

A dataset follows a model, for one of its versions, when the criteria are met and the
share reached: the version holding the most fields of the dataset wins, the most recent
on a tie. When several models are met, the one holding the most fields of the dataset
wins; a tie recognizes nothing. With the lenient mode, the share isn't required.

It's a presumption on the names of the fields, not a validation of the values.
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from os import getenv
from typing import TYPE_CHECKING

# project
from dicogis.reference.catalog import (
    ContextMode,
    ReferenceAttribute,
    ReferenceContext,
    _text,
    _texts,
    normalize_name,
)
from dicogis.reference.errors import ReferenceSourceError


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping


# ##############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

DEFAULT_MIN_SHARE: float = 0.8
TABLE_SCHEMA = "tableschema"
DATA_PACKAGE = "datapackage"


# ##############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class ModelSchema:
    """Where the schema of a model is published.

    Attributes:
        type: tableschema or datapackage
        url: URL or path of the schema file, {version} standing for a version
        catalog: catalog publishing it, e.g. schema.data.gouv.fr
        name: name of the schema in its catalog, e.g. cnigfr/schema-friches
        versions: versions described by the model, oldest first
    """

    type: str
    url: str
    catalog: str | None = None
    name: str | None = None
    versions: tuple[str, ...] = ()

    def urls(self) -> list[tuple[str | None, str]]:
        """List the schema file of each version.

        Returns:
            (version, URL or path), oldest first; a single (None, url) without
            versions
        """
        if not self.versions:
            return [(None, self.url)]
        return [
            (version, self.url.replace("{version}", version))
            for version in self.versions
        ]


@dataclass(frozen=True)
class DatasetModel:
    """A dataset model of the reference.

    Attributes:
        id: stable identifier, e.g. fr-FR/cnig/friches
        title: what the schema describes
        locale: locale of the file of models
        schema: where the schema is published
        match: criteria of a dataset following it, None for a data package
        min_share: share of the fields of the schema a dataset must hold
        geometry: normalized names of the fields of the schema standing for the
            geometry, not looked for in a dataset
        aliases: normalized other name -> normalized name of the field of the schema
        parts: identifiers of the models of the tables of a data package
    """

    id: str
    title: str
    locale: str
    schema: ModelSchema
    match: ReferenceContext | None = None
    min_share: float = DEFAULT_MIN_SHARE
    geometry: frozenset[str] = frozenset()
    aliases: dict[str, str] = field(default_factory=dict, compare=False, hash=False)
    parts: tuple[str, ...] = ()

    @classmethod
    def from_descriptor(cls, descriptor: dict, locale: str) -> DatasetModel | None:
        """Read a model of a file of models.

        Args:
            descriptor: model, as read from the file
            locale: locale of the file

        Returns:
            the model, None if it lacks what DicoGIS needs: the reference's own
            validation refuses it, a consumer just skips it
        """
        model_id = _text(descriptor.get("id"))
        schema = descriptor.get("schema")
        url = _text(schema.get("url")) if isinstance(schema, dict) else None
        schema_type = _text(schema.get("type")) if isinstance(schema, dict) else None
        if not model_id or not url or schema_type not in (TABLE_SCHEMA, DATA_PACKAGE):
            logger.warning(
                f"Reference {locale}: dataset model '{model_id}' without an id, a "
                "schema URL or a known schema type, skipped."
            )
            return None
        match = descriptor.get("match")
        aliases = descriptor.get("aliases")
        return cls(
            id=model_id,
            title=_text(descriptor.get("title")) or model_id,
            locale=locale,
            schema=ModelSchema(
                type=schema_type,
                url=url,
                catalog=_text(schema.get("catalog")),
                name=_text(schema.get("name")),
                versions=_texts(schema.get("versions")),
            ),
            match=ReferenceContext.from_descriptor(match),
            min_share=_min_share(
                match.get("min_share") if isinstance(match, dict) else None
            ),
            geometry=frozenset(
                normalize_name(name) for name in _texts(descriptor.get("geometry"))
            ),
            aliases={
                normalize_name(other): normalize_name(name)
                for name, others in (
                    aliases if isinstance(aliases, dict) else {}
                ).items()
                for other in _texts(others)
            },
            parts=_texts(descriptor.get("parts")),
        )


@dataclass(frozen=True)
class SchemaFields:
    """Fields of a version of a table schema.

    Attributes:
        names: normalized names of its fields, geometry fields apart
        attributes: normalized name -> the field, as an attribute, when it has a
            description
    """

    names: frozenset[str]
    attributes: dict[str, ReferenceAttribute] = field(compare=False, hash=False)


@dataclass(frozen=True)
class ModelMatch:
    """A dataset recognized as following a model.

    Attributes:
        model: the model
        version: version of the schema followed, None if the model has no versions
        url: URL or path of the schema file of that version
        share: share of the fields of the schema found in the dataset
        fields: name of a field of the dataset -> the field of the schema it is
        missing: fields of the schema absent from the dataset, normalized
        packages: data packages the model is a part of
    """

    model: DatasetModel
    version: str | None
    url: str
    share: float
    fields: dict[str, ReferenceAttribute]
    missing: tuple[str, ...]
    packages: tuple[DatasetModel, ...] = ()


class ModelMatcher:
    """Recognizes the datasets following the models of the reference."""

    def __init__(
        self,
        models: Mapping[str, list[DatasetModel]],
        locales: tuple[str, ...],
        read_schema: Callable[[str], dict],
    ) -> None:
        """Prepare the recognition.

        Args:
            models: models by locale
            locales: locales, in the order they're looked up in
            read_schema: reads a schema file from its URL or path
        """
        self.models = models
        self.locales = locales
        self.read_schema = read_schema
        # URL or path -> its fields, None if it can't be read
        self._schemas: dict[str, SchemaFields | None] = {}

    def match(
        self,
        field_names: Iterable[str],
        table_name: str | None = None,
        mode: ContextMode = ContextMode.STRICT,
        model_modes: Mapping[str, ContextMode] | None = None,
    ) -> ModelMatch | None:
        """Find the model a dataset follows.

        Args:
            field_names: names of the fields of the dataset
            table_name: name of its table or layer, if known
            mode: strict: the share of the fields is required; lenient: the
                criteria are enough
            model_modes: mode by model id, overriding the one above

        Returns:
            the model followed, None if none, or several as well
        """
        names = {normalize_name(name): name for name in field_names}
        table = normalize_name(table_name) if table_name else None
        for locale in self.locales:
            matches = [
                found
                for model in self.models.get(locale, [])
                if (
                    found := self._match_model(
                        model, names, table, (model_modes or {}).get(model.id, mode)
                    )
                )
            ]
            if not matches:
                continue
            most = max(len(found.fields) for found in matches)
            winners = [found for found in matches if len(found.fields) == most]
            if len(winners) > 1:
                logger.info(
                    "Reference: the dataset follows several models as well, none "
                    f"used: {', '.join(found.model.id for found in winners)}."
                )
                return None
            return self._with_packages(winners[0])
        return None

    def schema_fields(self, url: str, model: DatasetModel) -> SchemaFields | None:
        """Read the fields of a schema file, once.

        Args:
            url: URL or path of the schema file
            model: model it belongs to

        Returns:
            its fields, None if it can't be read
        """
        if url not in self._schemas:
            self._schemas[url] = self._read_fields(url, model)
        return self._schemas[url]

    def _read_fields(self, url: str, model: DatasetModel) -> SchemaFields | None:
        """Read the fields of a schema file.

        Args:
            url: URL or path of the schema file
            model: model it belongs to

        Returns:
            its fields, None if it can't be read
        """
        try:
            schema = self.read_schema(url)
        except ReferenceSourceError as err:
            logger.warning(f"Reference: schema {url} of {model.id} skipped: {err}")
            return None
        descriptors = [
            descriptor
            for descriptor in schema.get("fields", [])
            if isinstance(descriptor, dict) and _text(descriptor.get("name"))
        ]
        attributes = {}
        for descriptor in descriptors:
            name = normalize_name(descriptor["name"])
            if name in model.geometry:
                continue
            attribute = ReferenceAttribute.from_descriptor(
                descriptor, locale=model.locale, schema=model.id
            )
            if attribute:
                attributes[name] = attribute
        return SchemaFields(
            names=frozenset(normalize_name(item["name"]) for item in descriptors)
            - model.geometry,
            attributes=attributes,
        )

    def _match_model(
        self,
        model: DatasetModel,
        names: dict[str, str],
        table: str | None,
        mode: ContextMode,
    ) -> ModelMatch | None:
        """Tell if a dataset follows a model, and which version.

        Args:
            model: the model
            names: normalized name -> name of the fields of the dataset
            table: normalized name of its table, if known
            mode: whether the share of the fields is required

        Returns:
            the version followed, None if the dataset doesn't follow the model
        """
        if model.schema.type != TABLE_SCHEMA or model.match is None:
            return None
        # names of the dataset, as fields of the schema
        mapped = {model.aliases.get(name, name): field for name, field in names.items()}
        if model.match.matches(table, frozenset(mapped)) is None:
            return None

        best: tuple[int, int, ModelMatch] | None = None
        for position, (version, url) in enumerate(model.schema.urls()):
            fields = self.schema_fields(url, model)
            if not fields or not fields.names:
                continue
            found = fields.names & set(mapped)
            share = len(found) / len(fields.names)
            if mode is ContextMode.STRICT and share < model.min_share:
                continue
            candidate = ModelMatch(
                model=model,
                version=version,
                url=url,
                share=share,
                fields={
                    mapped[name]: fields.attributes[name]
                    for name in sorted(found)
                    if name in fields.attributes
                },
                missing=tuple(sorted(fields.names - found)),
            )
            if best is None or (len(found), position) > best[:2]:
                best = (len(found), position, candidate)
        return best[2] if best else None

    def _with_packages(self, found: ModelMatch) -> ModelMatch:
        """Add the data packages a recognized model is a part of.

        Args:
            found: the dataset recognized

        Returns:
            the same, with its data packages
        """
        packages = tuple(
            model
            for model in self.models.get(found.model.locale, [])
            if found.model.id in model.parts
        )
        if not packages:
            return found
        return ModelMatch(
            model=found.model,
            version=found.version,
            url=found.url,
            share=found.share,
            fields=found.fields,
            missing=found.missing,
            packages=packages,
        )


# ##############################################################################
# ########## Functions #############
# ##################################


def _min_share(value: object) -> float:
    """Determine the share of the fields of a schema a dataset must hold.

    Args:
        value: min_share of the model, if any

    Returns:
        the one of the model, otherwise the DICOGIS_REFERENCE_MIN_SHARE environment
        variable, otherwise 0.8
    """
    if (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and 0 < value <= 1
    ):
        return float(value)
    configured = getenv("DICOGIS_REFERENCE_MIN_SHARE")
    if configured:
        try:
            share = float(configured)
        except ValueError:
            share = -1.0
        if 0 < share <= 1:
            return share
        logger.warning(
            f"Invalid DICOGIS_REFERENCE_MIN_SHARE value: '{configured}'. Using "
            f"{DEFAULT_MIN_SHARE}."
        )
    return DEFAULT_MIN_SHARE
