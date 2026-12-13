#! python3  # noqa: E265

"""Enrich the datasets read with the reference: describe their fields, tell the
dataset model they follow.

The descriptions read in a dataset (alias, comment) are never replaced: those of the
reference go to the `reference_*` attributes of its fields. A dataset recognized as
following a model gets its fields described by the schema of the model first, the
other fields by the attributes of the reference.

Neither Typer nor Qt here: the CLI, the GUI and the QGIS plugin share it.
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

# project
from dicogis.models.dataset_model import FollowedModel
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaDataset,
    MetaVectorDataset,
)
from dicogis.reference.errors import ReferenceSourceError, ReferenceVersionError
from dicogis.reference.loader import ReferenceSettings, load_reference
from dicogis.reference.policy import ContextPolicy


if TYPE_CHECKING:
    from dicogis.models.feature_attributes import AttributeField
    from dicogis.reference.catalog import ReferenceAttribute, ReferenceCatalog
    from dicogis.reference.models import ModelMatch
    from dicogis.utils.http import HttpClient


# ##############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class ReferenceEnricher:
    """Describes the datasets read with a reference.

    Attributes:
        catalog: the reference, as read by `load_reference()`
        policy: how the contexts of the reference are used
    """

    catalog: ReferenceCatalog
    policy: ContextPolicy = field(default_factory=ContextPolicy)

    def enrich(self, metadataset: MetaDataset) -> MetaDataset:
        """Describe the fields of a dataset and tell the dataset model it follows.

        Rasters are left as they are; the layers of a flat database (GeoPackage,
        FileGDB...) are enriched one by one, each with its own name.

        Args:
            metadataset: dataset read, changed in place

        Returns:
            the same dataset
        """
        if isinstance(metadataset, MetaDatabaseFlat):
            for layer in metadataset.layers or ():
                self.enrich_vector(layer, location=metadataset.path_as_str)
        elif isinstance(metadataset, MetaVectorDataset):
            self.enrich_vector(metadataset, location=dataset_location(metadataset))
        return metadataset

    def enrich_vector(
        self, dataset: MetaVectorDataset, location: str | None = None
    ) -> None:
        """Describe the fields of a vector dataset or layer.

        Args:
            dataset: dataset or layer, changed in place
            location: where it lives, for the rules of the policy
        """
        fields = dataset.feature_attributes or []
        if not fields:
            return
        names = [feature_attribute.name for feature_attribute in fields]
        mode = self.policy.mode_for(location)

        match = self.catalog.match_model(
            names, dataset.name, mode, self.policy.model_modes
        )
        if match is not None:
            dataset.dataset_model = followed_model(match)
            logger.debug(
                f"{dataset.name}: follows the dataset model {match.model.id} "
                f"{match.version or ''} ({match.share:.0%} of its fields)."
            )

        described = 0
        for feature_attribute in fields:
            attribute = match.fields.get(feature_attribute.name) if match else None
            source = match.url if attribute is not None else None
            if attribute is None:
                attribute = self.catalog.lookup(
                    feature_attribute.name,
                    dataset.name,
                    names,
                    mode,
                    self.policy.attribute_modes,
                )
            if attribute is not None:
                describe_field(feature_attribute, attribute, source)
                described += 1
        logger.debug(
            f"{dataset.name}: {described}/{len(fields)} fields described by the "
            "reference."
        )


# ##############################################################################
# ########## Functions #############
# ##################################


def open_enricher(
    language: str | tuple | None = None,
    source: str | None = None,
    enabled: bool | None = None,
    context_mode: str | None = None,
    http_client: HttpClient | None = None,
) -> ReferenceEnricher | None:
    """Read the reference for an inventory, and the policy of its contexts.

    Args:
        language: language of the inventory, giving the default locales
        source: where the reference is. Defaults to the DICOGIS_REFERENCE_SOURCE
            environment variable.
        enabled: use the reference. Defaults to the DICOGIS_REFERENCE_ENABLED
            environment variable, true when unset.
        context_mode: use of an attribute whose context isn't met, strict or
            lenient. Defaults to the DICOGIS_REFERENCE_CONTEXT_MODE environment
            variable, then to strict.
        http_client: client reading a URL. Defaults to the one of the environment.

    Returns:
        the enricher, None if no reference is set or it's disabled

    Raises:
        ReferenceSourceError: if the reference can't be read
        ReferenceVersionError: if its format is more recent than supported
    """
    settings = ReferenceSettings.from_environment(
        language=language, source=source, enabled=enabled
    )
    if settings is None:
        return None
    catalog = load_reference(settings, http_client=http_client)
    return ReferenceEnricher(catalog, ContextPolicy.from_environment(mode=context_mode))


def load_enricher(
    language: str | tuple | None = None,
    source: str | None = None,
    enabled: bool | None = None,
    context_mode: str | None = None,
    http_client: HttpClient | None = None,
) -> ReferenceEnricher | None:
    """Read the reference for an inventory, like open_enricher(), but an inventory
    never fails because of the reference: one that can't be read is logged and left
    aside.

    Args:
        language: language of the inventory, giving the default locales
        source: where the reference is. Defaults to the DICOGIS_REFERENCE_SOURCE
            environment variable.
        enabled: use the reference. Defaults to the DICOGIS_REFERENCE_ENABLED
            environment variable, true when unset.
        context_mode: use of an attribute whose context isn't met, strict or
            lenient. Defaults to the DICOGIS_REFERENCE_CONTEXT_MODE environment
            variable, then to strict.
        http_client: client reading a URL. Defaults to the one of the environment.

    Returns:
        the enricher, None if no reference is set, it's disabled or it can't be read
    """
    try:
        return open_enricher(
            language=language,
            source=source,
            enabled=enabled,
            context_mode=context_mode,
            http_client=http_client,
        )
    except (ReferenceSourceError, ReferenceVersionError) as err:
        logger.warning(f"Reference of attributes not used: {err}")
        return None


def dataset_location(metadataset: MetaDataset) -> str | None:
    """Give where a dataset lives, the way the rules of the policy read it.

    Args:
        metadataset: dataset

    Returns:
        path of the file, service/schema.table (or database/schema.table) for a
        PostGIS table, None if unknown
    """
    if isinstance(metadataset, MetaDatabaseTable):
        connection = metadataset.database_connection
        database = (
            (connection.service_name or connection.database_name)
            if connection is not None
            else None
        )
        if database and metadataset.name:
            return f"{database}/{metadataset.schema_name}.{metadataset.name}"
        return None
    return metadataset.path_as_str


def describe_field(
    feature_attribute: AttributeField,
    attribute: ReferenceAttribute,
    source: str | None = None,
) -> None:
    """Copy the description of the reference to a field, its own left untouched.

    Args:
        feature_attribute: field of the dataset, changed in place
        attribute: attribute of the reference describing it
        source: where the description comes from when the attribute has no source
            of its own, e.g. the schema of a dataset model
    """
    feature_attribute.reference_id = attribute.id
    feature_attribute.reference_title = attribute.title
    feature_attribute.reference_description = attribute.description
    feature_attribute.reference_source = attribute.source or source
    feature_attribute.reference_keywords = attribute.keywords


def followed_model(match: ModelMatch) -> FollowedModel:
    """Summarize a recognized dataset model for the dataset.

    Args:
        match: the model recognized

    Returns:
        what the dataset keeps of it
    """
    return FollowedModel(
        id=match.model.id,
        title=match.model.title,
        schema_url=match.url,
        version=match.version,
        schema_name=match.model.schema.name,
        catalog=match.model.schema.catalog,
        share=match.share,
        missing_fields=tuple(match.missing),
        packages=tuple(package.id for package in match.packages),
    )
