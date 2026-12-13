#! python3  # noqa: E265

"""JSON serializer."""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import json
import logging
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
from os import getenv
from pathlib import Path
from typing import Literal

# project
from dicogis.__about__ import __version__
from dicogis.constants import JsonFlavors
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.export.catalog_record import reference_keywords, schema_conformities
from dicogis.models.metadataset import MetaDataset
from dicogis.tracking.tracker import DatasetChange
from dicogis.utils.slugger import sluggy


# ##############################################################################
# ############ Globals ############
# #################################

# LOG
logger = logging.getLogger(__name__)


# ##############################################################################
# ########## Classes ###############
# ##################################


class MetadatasetSerializerJson(MetadatasetSerializerBase):
    """Export to JSON."""

    def __init__(
        self,
        # custom
        flavor: Literal[JsonFlavors.dicogis, JsonFlavors.udata] = "dicogis",
        # inherited
        localized_strings: dict | None = None,
        output_path: Path | None = None,
        opt_size_prettify: bool = True,
    ) -> None:
        """Store metadata into JSON files."""
        if output_path is None:
            raise ValueError(
                "output_path is required to serialize metadatasets as JSON files."
            )
        output_path.mkdir(parents=True, exist_ok=True)
        self.flavor = flavor

        super().__init__(
            localized_strings=localized_strings,
            opt_size_prettify=opt_size_prettify,
            output_path=output_path,
        )
        # file written for each dataset, by location, to add its status once the
        # scan has ended
        self._files: dict[str, Path] = {}

    def json_encoder_for_unsupported_types(self, obj_to_encode: object) -> str:
        """Encode objects which are not serializable as they are by json.dump.
        Typically: pathlib.Path.

        Args:
            obj_to_encode: object to encode in JSON

        Returns:
            encoded object as string
        """
        if isinstance(obj_to_encode, Path):
            return str(obj_to_encode)
        if isinstance(obj_to_encode, datetime):
            return obj_to_encode.isoformat()
        if isinstance(obj_to_encode, (set, frozenset)):
            return sorted(obj_to_encode)
        raise TypeError(
            f"Object of type {type(obj_to_encode).__name__} is not JSON serializable"
        )

    def as_udata(self, metadataset: MetaDataset) -> dict:
        """Serialize metadaset in a data structure matching udata dataset schema.

        Args:
            metadataset: input metadataset to serialize

        Returns:
            serialized as dict
        """
        out_dict = {
            "title": metadataset.name,
            "slug": sluggy(text_to_slugify=metadataset.slug),
            "description": metadataset.as_markdown_description,
            "extras": {
                "dicogis_original_path": metadataset.path_as_str,
                "dicogis_signature": metadataset.signature(),
                "dicogis_version": __version__,
            },
            # empty values are dropped: the format names are None when GDAL couldn't
            # read the dataset, and uData answers a null tag with an HTTP 500
            "tags": [
                tag
                for tag in (
                    metadataset.format_gdal_long_name,
                    metadataset.format_gdal_short_name,
                    metadataset.crs_name if metadataset.crs_name else "srs_undefined",
                )
                if tag
            ],
        }

        out_dict["extras"].update(self.udata_schema_extras(metadataset))
        out_dict["tags"] = list(
            dict.fromkeys(
                [
                    *out_dict["tags"],
                    *(
                        conformity.title
                        for conformity in schema_conformities(metadataset)
                    ),
                    *reference_keywords(metadataset),
                ]
            )
        )

        # add udata organization if set as environment variable
        if udata_organization_id := getenv("DICOGIS_UDATA_ORGANIZATION_ID"):
            out_dict["organization"] = f"{udata_organization_id}"

        return out_dict

    @staticmethod
    def udata_schema_extras(metadataset: MetaDataset) -> dict[str, str | float]:
        """Extras telling the schema a dataset was recognized as following.

        A flat database whose layers follow several schemas gets the one whose fields
        are the most present.

        Args:
            metadataset: dataset to describe

        Returns:
            dicogis_schema_* extras, empty if no schema was recognized
        """
        conformities = schema_conformities(metadataset)
        if not conformities:
            return {}
        best = max(conformities, key=lambda conformity: conformity.share)
        extras: dict[str, str | float] = {
            "dicogis_schema_url": best.url,
            "dicogis_schema_share": round(best.share, 2),
        }
        if best.identifier:
            extras["dicogis_schema_id"] = best.identifier
        if best.version:
            extras["dicogis_schema_version"] = best.version
        return extras

    def serialize_metadaset(self, metadataset: MetaDataset) -> Path:
        """Serialize input metadataset as JSON file stored in output_path.

        Args:
            metadataset: metadataset to serialize

        Returns:
            path to the generated JSON file
        """
        self.enrich(metadataset)
        if not metadataset.name:
            raise ValueError(
                "metadataset.name must be set to serialize it as JSON "
                f"(got: {metadataset.name!r})."
            )
        if self.flavor not in ("dicogis", "udata"):
            raise ValueError(f"Unsupported JSON flavor: {self.flavor!r}")

        output_json_filepath = self.output_path.joinpath(
            self.unique_output_filename(metadataset.name, ".json")
        )

        with output_json_filepath.open(mode="w", encoding="UTF-8") as out_json:
            if self.flavor == "dicogis":
                json.dump(
                    asdict(metadataset),
                    out_json,
                    default=self.json_encoder_for_unsupported_types,
                    sort_keys=True,
                )
            else:  # "udata"
                json.dump(
                    self.as_udata(metadataset),
                    out_json,
                    default=self.json_encoder_for_unsupported_types,
                    sort_keys=True,
                )

        logger.debug(
            f"Metadataset {metadataset.path} serialized into JSON file "
            f"{output_json_filepath}"
        )
        if metadataset.stable_location is not None:
            self._files[metadataset.stable_location] = output_json_filepath
        return output_json_filepath

    def write_tracking(self, changes: Iterable[DatasetChange]) -> None:
        """Add the status since the last inventory to the file of each dataset of an
        ended scan: `dicogis_tracking_status` and, for a dataset moved, its former
        location `dicogis_tracking_moved_from`, next to `dicogis_signature` in the
        extras for uData.

        A dataset gone has no file, a layer of a file database neither: only the
        status of the database is written.

        Args:
            changes: status of each dataset of the scan
        """
        for change in changes:
            json_path = self._files.get(change.location)
            if json_path is None:
                continue
            content = json.loads(json_path.read_text(encoding="UTF-8"))
            target = content["extras"] if self.flavor == "udata" else content
            target["dicogis_tracking_status"] = change.status.value
            if change.moved_from:
                target["dicogis_tracking_moved_from"] = change.moved_from
            json_path.write_text(json.dumps(content, sort_keys=True), encoding="UTF-8")
