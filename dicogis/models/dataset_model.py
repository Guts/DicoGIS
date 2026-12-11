#! python3  # noqa: E265

"""Dataset model (published schema) followed by a dataset."""

# ############################################################################
# ######### Libraries #############
# #################################

# Standard library
from dataclasses import dataclass


# ############################################################################
# ######### Classes #############
# ###############################


@dataclass
class FollowedModel:
    """Dataset model of the reference that a dataset was recognized as following.

    Set by `dicogis.reference.enrich`, from the names of the fields only: the values
    aren't checked.

    Attributes:
        id: identifier of the model in the reference, e.g. fr-FR/cnig/friches
        title: what the schema describes
        schema_url: URL or path of the schema file of the version followed
        version: version of the schema followed, None if the model has no versions
        schema_name: name of the schema in its catalog, e.g. cnigfr/schema-friches
        catalog: catalog publishing the schema, e.g. schema.data.gouv.fr
        share: share of the fields of the schema found in the dataset, 0 to 1
        missing_fields: fields of the schema absent from the dataset
        packages: identifiers of the data packages the model is a part of
    """

    id: str
    title: str
    schema_url: str
    version: str | None = None
    schema_name: str | None = None
    catalog: str | None = None
    share: float = 0.0
    missing_fields: tuple[str, ...] = ()
    packages: tuple[str, ...] = ()
