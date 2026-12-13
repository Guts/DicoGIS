#! python3  # noqa: E265

"""Metadaset models."""

# ############################################################################
# ######### Libraries #############
# #################################

# Standard library
import logging
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import uuid5

# package
from dicogis.constants import DICOGIS_UUID_NAMESPACE
from dicogis.models.database_connection import DatabaseConnection
from dicogis.models.dataset_model import FollowedModel
from dicogis.models.feature_attributes import AttributeField
from dicogis.utils.formatters import convert_octets
from dicogis.utils.paths import absolute_path
from dicogis.utils.slugger import sluggy


# ############################################################################
# ########## Globals ###############
# ##################################


logger = logging.getLogger(__name__)

# attributes hashed by MetaDataset.signature(), published as `dicogis_signature`
# (uData): changing them changes the signature of every dataset already published
SIGNATURE_ATTRIBUTES: tuple[str, ...] = (
    "bands_count",
    "crs_name",
    "crs_type",
    "dataset_type",
    "envelope",
    "features_objects_count",
    "feature_attributes",
    "format_gdal_long_name",
    "geometry_type",
    "name",
    "path_as_str",
    "schema_name",
    "storage_type",
)
# where a dataset lives rather than what it holds: left out of content_signature(), so
# that a dataset moved or renamed keeps it
LOCATION_ATTRIBUTES: tuple[str, ...] = ("name", "path_as_str", "schema_name")


# ############################################################################
# ######### Classes #############
# ###############################


@dataclass
class MetaDataset:
    """Dataset abstraction model."""

    name: str | None = None
    description: str | None = None  # e.g. PostgreSQL COMMENT ON TABLE/VIEW
    path: Path | None = None  # empty if storage_type == database
    parent_folder_name: str | None = None  # empty if storage_type == database
    dataset_type: (
        None
        | Literal[
            "flat_cad",
            "flat_database",
            "flat_database_esri",
            "flat_raster",
            "flat_vector",
            "sgbd_postgis",
        ]
    ) = None
    # format
    format_gdal_long_name: str | None = None
    format_gdal_short_name: str | None = None
    files_dependencies: list[Path] | None = None
    # storage
    storage_date_created: datetime | None = None
    storage_date_updated: datetime | None = None
    storage_size: int | None = None
    storage_type: str | None = None
    # data
    bbox: tuple[float] | None = None
    # (west, south, east, north) in degrees, None if the CRS is unknown: what
    # catalogs expect, unlike bbox which is in the dataset's own CRS
    bbox_wgs84: tuple[float, float, float, float] | None = None
    envelope: tuple[float] | None = None
    crs_name: str | None = None
    crs_registry: str = "EPSG"
    crs_registry_code: str | None = None
    crs_type: str | None = None

    # related objects

    # properties
    is_3d: bool = False
    # processing
    processing_succeeded: bool | None = None
    processing_error_msg: str | None = ""
    processing_error_type: str | None = ""

    @property
    def as_markdown_description(self) -> str:
        """Concatenate some informations as a markdown description.

        Returns:
            markdown description of the metadataset
        """
        description = f"- Dataset type: {self.dataset_type}\n"

        if self.description:
            description += f"- Description: {self.description}\n"

        if self.format_gdal_long_name:
            description += f"- Format: {self.format_gdal_long_name}\n"

        if isinstance(self, MetaVectorDataset) and self.geometry_type:
            description += f"- Geometry type: {self.geometry_type}\n"

        if isinstance(self, MetaVectorDataset) and self.features_objects_count:
            description += f"- Features objects count: {self.features_objects_count}\n"

        if isinstance(self, MetaVectorDataset) and self.dataset_model:
            description += f"{self.as_markdown_dataset_model}\n"

        if (
            (self.crs_name and self.crs_name != "srs_undefined")
            or self.crs_registry
            or self.crs_registry_code
            or self.crs_type
        ):
            description += (
                f"- Spatial Reference System: {self.crs_name} {self.crs_type}\n"
            )
            if self.crs_registry_code:
                description += f"{self.crs_registry}:{self.crs_registry_code}\n"
            else:
                description += "\n"

        if self.storage_size:
            description += f"- Size: {convert_octets(self.storage_size)}\n"

        if self.files_dependencies:
            description += (
                "- Related files: "
                + f"{', '.join([str(filepath.resolve()) for filepath in self.files_dependencies])}\n"
            )

        if isinstance(self, MetaVectorDataset) and self.feature_attributes:
            description += (
                f"\n\n## {self.count_feature_attributes} Feature attributes\n"
            )
            description += self.as_markdown_feature_attributes
        elif isinstance(self, MetaRasterDataset):
            description += "\n\n### Image metadata\n"
            description += self.as_markdown_image_metadata

        return description

    @property
    def path_as_str(self) -> str | None:
        """Helper to have an universal path resolver independent of source type.

        Returns:
            str | None: path or connection uri (without password)
        """
        if isinstance(self.path, Path):
            return f"{self.path.resolve()}"
        elif isinstance(self, MetaDatabaseTable) and isinstance(
            self.database_connection, DatabaseConnection
        ):
            if self.database_connection.service_name is not None:
                out_connection_string = (
                    self.database_connection.pg_connection_uri.split(
                        "&application_name="
                    )[0]
                )
            else:
                out_connection_string = (
                    f"postgresql://{self.database_connection.user_name}"
                    f"@{self.database_connection.host}"
                    f":{self.database_connection.port}"
                    f"/{self.database_connection.database_name}"
                )
            return out_connection_string

        return None

    @property
    def slug(self) -> str:
        """Concatenate some attributes to build a slug.

        Returns:
            slugified metadataset name and other attributes
        """
        to_slug = ""

        if isinstance(self, MetaDatabaseTable):
            if self.database_connection.database_name:
                to_slug += f" {self.database_connection.database_name} "
            elif self.database_connection.service_name:
                to_slug += f" {self.database_connection.service_name} "
            to_slug += f" {self.schema_name} "
        elif isinstance(self, (MetaVectorDataset, MetaRasterDataset)):
            to_slug += f" {self.parent_folder_name} "

        to_slug += f" {self.name}"

        return sluggy(to_slug)

    @property
    def stable_location(self) -> str | None:
        """Where the dataset lives, in a form that survives its content changing.

        Basis of `uuid`: anything added here changes the identifier of every dataset,
        hence the catalog records already published.

        Returns:
            absolute path of the dataset, or None if it has no path of its own (e.g.
            a layer of a flat database)
        """
        if isinstance(self.path, Path):
            return absolute_path(self.path).as_posix()
        return None

    @property
    def uuid(self) -> str | None:
        """Identifier of the dataset, stable across inventories.

        Derived from its location rather than from `signature()`, which changes with
        the content (objects count, extent...): a catalog record must keep the same
        identifier when its dataset is updated.

        Returns:
            UUID, or None if the dataset has no location to derive it from
        """
        location = self.stable_location
        if location is None:
            return None
        return str(uuid5(DICOGIS_UUID_NAMESPACE, location))

    def signature(
        self,
        hashable_attributes: tuple[str, ...] = SIGNATURE_ATTRIBUTES,
    ) -> str:
        """Calculate a hash cumulating certain attributes values.

        hashable_attributes: object attributes to include in hash.
        """
        # instanciate the hash
        hasher = sha256(usedforsecurity=False)

        # parse attributes
        for obj_attribute in hashable_attributes:
            attr_value = getattr(self, obj_attribute, None)
            if attr_value is not None:
                try:
                    if isinstance(attr_value, str):
                        hasher.update(attr_value.encode("UTF-8"))
                    elif isinstance(attr_value, (float, int)):
                        hasher.update(str(attr_value).encode("UTF-8"))
                    elif isinstance(attr_value, dict):
                        for key, value in sorted(attr_value.items(), key=str):
                            hasher.update(f"{key}={value}".encode())
                    elif (
                        isinstance(attr_value, (list, tuple))
                        and obj_attribute == "feature_attributes"
                    ):
                        for feature_attribute in attr_value:
                            hasher.update(feature_attribute.signature.encode("UTF-8"))
                    elif isinstance(attr_value, (list, tuple)):
                        for item in attr_value:
                            hasher.update(str(item).encode("UTF-8"))
                    else:
                        hasher.update(str(attr_value).encode("UTF-8"))
                except TypeError as err:
                    logger.info(
                        f"Impossible to hash {obj_attribute} value "
                        f"({attr_value, type(attr_value)}). Trace: {err}",
                    )

        return hasher.hexdigest()

    def content_signature(self) -> str:
        """Signature of what the dataset holds, wherever it lives.

        Unlike `signature()`, it leaves out the name and the location
        (`LOCATION_ATTRIBUTES`): the same content found under another location is
        a dataset that moved.

        Returns:
            hexdigest of the content attributes
        """
        return self.signature(
            hashable_attributes=tuple(
                attribute
                for attribute in SIGNATURE_ATTRIBUTES
                if attribute not in LOCATION_ATTRIBUTES
            )
        )


@dataclass
class MetaVectorDataset(MetaDataset):
    """Vector dataset abstraction model."""

    feature_attributes: list[AttributeField] | None = None
    features_objects_count: int = 0
    # hash of the values and geometries of the objects, only computed when asked for
    # (DICOGIS_TRACKING_HASH_FEATURES): not part of signature() nor content_signature()
    features_signature: str | None = None
    geometry_type: str | None = None
    # dataset model of the reference the dataset follows, if any: not hashed either
    dataset_model: FollowedModel | None = None

    @property
    def count_feature_attributes(self) -> int | None:
        """Return the length of 'feature_attributes' attribute.

        Returns:
            int | None: number of attribute fields related to the layer or None if no
            feature atttributes listed
        """
        if self.feature_attributes is not None:
            return len(self.feature_attributes)

        return None

    @property
    def schema_signature(self) -> str | None:
        """Signature of the list of fields only: name, type, length, precision.

        Tells a change of structure from a change of content (objects count,
        extent...), both of which change `content_signature()`.

        Returns:
            hexdigest of the fields signatures, in their order, or None if the fields
            are unknown
        """
        if self.feature_attributes is None:
            return None
        hasher = sha256(usedforsecurity=False)
        for feature_attribute in self.feature_attributes:
            hasher.update(feature_attribute.signature.encode("UTF-8"))
        return hasher.hexdigest()

    @property
    def as_markdown_dataset_model(self) -> str:
        """Tell the dataset model the dataset follows, as a Markdown list item.

        Returns:
            the item, with the link to the schema, empty if the dataset follows none
        """
        model = self.dataset_model
        if model is None:
            return ""
        title = f"{model.title} {model.version}" if model.version else model.title
        link = (
            f"[{title}]({model.schema_url})"
            if model.schema_url.startswith(("http://", "https://"))
            else title
        )
        return f"- Dataset model: {link} ({model.share:.0%} of its fields)"

    @property
    def as_markdown_feature_attributes(self) -> str:
        """Return feature attributes as a Markdown table.

        The alias and description columns are only added when a field has one. A field
        without a description of its own gets the one of the reference, if any.

        Returns:
            string containing markdown table
        """
        if self.feature_attributes is None:
            return ""

        described = any(
            feature_attribute.alias
            or feature_attribute.description
            or feature_attribute.reference_description
            for feature_attribute in self.feature_attributes
        )
        headers = ["name", "type", "length", "precision"]
        alignments = [":---", ":--:", ":----:", ":-------:"]
        if described:
            headers[1:1] = ["alias", "description"]
            alignments[1:1] = [":---", ":---"]

        out_markdown = f"\n| {' | '.join(headers)} |\n"
        out_markdown += f"| {' | '.join(alignments)} |\n"
        for feature_attribute in self.feature_attributes:
            cells = [
                feature_attribute.name,
                feature_attribute.data_type,
                feature_attribute.length,
                feature_attribute.precision,
            ]
            if described:
                cells[1:1] = [
                    _markdown_cell(feature_attribute.alias),
                    _markdown_cell(
                        feature_attribute.description
                        or feature_attribute.reference_description
                    ),
                ]
            out_markdown += f"| {' | '.join(str(cell) for cell in cells)} |\n"

        return out_markdown


@dataclass
class MetaDatabaseFlat(MetaDataset):
    """Database table abstraction model."""

    layers: list[MetaVectorDataset] | None = None

    @property
    def cumulated_count_feature_attributes(self) -> int | None:
        """Calculate the total number of attribute fields of every layer.

        Returns:
            int | None: total number of attribute fields or None if no layers listed
        """
        if self.layers is not None:
            return sum([layer.count_feature_attributes for layer in self.layers])

        return None

    @property
    def cumulated_count_feature_objects(self) -> int | None:
        """Calculate the total number of feature objects of every layer.

        Returns:
            int | None: total number of feature objects or None if no layers listed
        """
        if self.layers is not None:
            return sum([layer.features_objects_count for layer in self.layers])

        return None

    def layer_location(self, layer: MetaVectorDataset) -> str | None:
        """Where a layer of the database lives: the database's location and its name.

        A layer has no path of its own, hence no `stable_location`: this one tells
        apart the layers of a database, and the homonym layers of two databases.

        Args:
            layer: layer of the database

        Returns:
            `<location of the database>#<layer name>`, or None if either is unknown
        """
        if self.stable_location is None or not layer.name:
            return None
        return f"{self.stable_location}#{layer.name}"

    def content_signature(self) -> str:
        """Signature of what the database holds, its layers included.

        Each layer counts by its name, the place it has in the database, and its
        own content signature.

        Returns:
            hexdigest of the content attributes of the database and its layers
        """
        hasher = sha256(super().content_signature().encode(), usedforsecurity=False)
        for layer in self.layers or ():
            hasher.update(f"{layer.name}={layer.content_signature()}".encode())
        return hasher.hexdigest()

    @property
    def count_layers(self) -> int | None:
        """Calculate the total number of layers.

        Returns:
            int | None: total number of layers or None if no layers listed
        """
        if self.layers is not None:
            return len(self.layers)

        return None


@dataclass
class MetaDatabaseTable(MetaVectorDataset):
    """Database table abstraction model."""

    database_connection: DatabaseConnection | None = None
    schema_name: str = "public"

    @property
    def stable_location(self) -> str | None:
        """Where the table lives: server, database, schema and table.

        Unlike `path_as_str`, it names the table, without which all the tables of a
        database would share one identifier, and leaves the user out, without which
        each account would get its own one.

        Returns:
            location of the table, or None if its connection or name is unknown
        """
        connection = self.database_connection
        if not isinstance(connection, DatabaseConnection) or not self.name:
            return None
        server = (
            f"service={connection.service_name}"
            if connection.service_name
            else f"{connection.host}:{connection.port}/{connection.database_name}"
        )
        relation = self.name if "." in self.name else f"{self.schema_name}.{self.name}"
        return f"postgresql://{server}/{relation}"


@dataclass
class MetaRasterDataset(MetaDataset):
    """Raster dataset abstraction model."""

    bands_count: int | None = None
    data_type: str | None = None
    columns_count: int | None = None
    rows_count: int | None = None
    pixel_height: int | None = None
    pixel_width: int | None = None
    origin_x: float | None = None
    origin_y: float | None = None
    orientation: float | None = None
    color_space: str | None = None
    compression_rate: int | None = None

    @property
    def as_markdown_image_metadata(self) -> str:
        """Return raster metadata as a Markdown table.

        Returns:
            string containing markdown table
        """
        out_markdown = "\n| Key | value |\n"
        out_markdown += "| :---- | :-: |\n"
        out_markdown += f"| Bands count | {self.bands_count}\n"
        out_markdown += f"| Columns count | {self.columns_count}\n"
        out_markdown += f"| Rows count | {self.rows_count}\n"
        out_markdown += f"| Compression rate | {self.compression_rate}\n"

        return out_markdown


# ############################################################################
# ########## Functions #############
# ##################################


def _markdown_cell(text: str | None) -> str:
    """Make a text fit in a cell of a Markdown table.

    Args:
        text: text, possibly empty or on several lines

    Returns:
        the text on a single line, its pipes escaped; empty for no text
    """
    if not text:
        return ""
    return " ".join(text.split()).replace("|", "\\|")


# ############################################################################
# #### Stand alone program ########
# #################################
if __name__ == "__main__":
    """standalone execution"""
