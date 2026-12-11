#! python3  # noqa: E265


# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

# project
from dicogis.constants import OutputFormats
from dicogis.utils.slugger import sluggy
from dicogis.utils.texts import TextsManager


if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from dicogis.export.catalog_record import CatalogRecordSettings
    from dicogis.models.inventory_context import InventoryContext
    from dicogis.models.metadataset import MetaDataset
    from dicogis.reference.enrich import ReferenceEnricher
    from dicogis.tracking.tracker import DatasetChange


# ############################################################################
# ######### Globals ############
# ##############################

logger = logging.getLogger(__name__)

# ##############################################################################
# ########## Classes ###############
# ##################################


class MetadatasetSerializerBase:
    """Base class for metadataset serializers."""

    def __init__(
        self,
        localized_strings: dict | None = None,
        output_path: Path | None = None,
        opt_raw_path: bool = False,
        opt_size_prettify: bool = True,
    ) -> None:
        """Initialize object."""
        self.localized_strings = localized_strings
        if self.localized_strings is None:
            self.localized_strings = TextsManager().load_texts()

        # output path
        self.output_path = output_path

        # options
        self.opt_raw_path = opt_raw_path
        self.opt_size_prettify = opt_size_prettify

        # file names written during this run, to tell homonym datasets apart
        self.written_filenames: set[str] = set()

        # describes the datasets with the reference before they're written, if any
        self.enricher: ReferenceEnricher | None = None

    def unique_output_filename(self, dataset_name: str, extension: str) -> str:
        """Pick the name of a per-dataset output file, unique within this run.

        Datasets are often homonyms (lines.shp in several folders): suffixed with a
        counter rather than overwriting the one written before.

        Args:
            dataset_name: name of the dataset, slugified to build the file name (a
                PostGIS table: schema.table)
            extension: file extension, with its leading dot

        Returns:
            file name, not used yet during this run and now reserved
        """
        # a dot separates words, sluggy() would drop it: "schema.table" would give
        # "schematable"
        file_stem = sluggy(dataset_name.replace(".", " "))
        filename, counter = f"{file_stem}{extension}", 1
        while filename in self.written_filenames:
            counter += 1
            filename = f"{file_stem}-{counter}{extension}"
        self.written_filenames.add(filename)
        return filename

    def enrich(self, metadataset: MetaDataset) -> MetaDataset:
        """Describe a dataset with the reference, if the serializer has one.

        Called first by `serialize_metadaset()` of each serializer, so that every
        entry point (CLI, GUI, QGIS plugin) gets the same descriptions.

        Args:
            metadataset: dataset read, changed in place

        Returns:
            the same dataset
        """
        if self.enricher is not None:
            self.enricher.enrich(metadataset)
        return metadataset

    def pre_serializing(self, **kwargs: object) -> None:
        """Operations to run before serialization."""
        pass

    def post_serializing(self, **kwargs: object) -> None:
        """Operations to run after serialization."""
        pass

    def write_tracking(self, changes: Iterable[DatasetChange]) -> None:
        """Write the status of the datasets of an ended scan, compared to the
        previous one. Nothing by default: the Excel workbook and the JSON files show
        them.

        Args:
            changes: status of each dataset of the scan
        """
        pass

    @classmethod
    def get_serializer_from_parameters(
        cls,
        format_or_serializer: (
            str
            | OutputFormats.excel
            | OutputFormats.json
            | OutputFormats.udata
            | OutputFormats.iso19139
            | MetadatasetSerializerBase
        ),
        output_path: Path | None = None,
        opt_raw_path: bool = False,
        opt_prettify_size: bool = True,
        localized_strings: dict | None = None,
        language: str | tuple | None = None,
        opt_include_original_path: bool | None = None,
        catalog_record_settings: CatalogRecordSettings | None = None,
        inventory_context: InventoryContext | None = None,
        enricher: ReferenceEnricher | None = None,
    ) -> MetadatasetSerializerBase:
        """Initiate the adequat serializer depending on parameters.

        Args:
            format_or_serializer: output format or serializer
            output_path: output path
            opt_raw_path: option to serialize dataset raw path without any sugar syntax
            opt_prettify_size: option to prettify size in octets (typically: 1 ko instead
                of 1024 octects)
            localized_strings: localized texts. Defaults to None.
            language: language of the metadata records (iso19139). Defaults to None,
                which means English.
            opt_include_original_path: publish the location of the datasets in the
                metadata records (iso19139). Defaults to the
                DICOGIS_ISO_INCLUDE_ORIGINAL_PATH environment variable.
            catalog_record_settings: settings of the metadata records (iso19139),
                built by the caller. Replaces language and opt_include_original_path,
                and the environment variables.
            inventory_context: context of the inventory, written in the summary of
                the Excel workbook. Defaults to None: no context.
            enricher: describes the datasets with the reference before they're
                written (`load_enricher()`). Defaults to None: no reference.

        Returns:
            serializer already initialized
        """
        # import only now to avoid circular imports
        from dicogis.export.catalog_record import CatalogRecordSettings
        from dicogis.export.to_iso19139 import MetadatasetSerializerIso19139
        from dicogis.export.to_json import MetadatasetSerializerJson
        from dicogis.export.to_xlsx import MetadatasetSerializerXlsx

        if isinstance(format_or_serializer, MetadatasetSerializerBase):
            return format_or_serializer

        if isinstance(format_or_serializer, str):
            format_or_serializer = OutputFormats(format_or_serializer)

        if format_or_serializer == OutputFormats.excel:
            # creating the Excel workbook
            output_serializer = MetadatasetSerializerXlsx(
                localized_strings=localized_strings,
                opt_raw_path=opt_raw_path,
                opt_size_prettify=opt_prettify_size,
                output_path=output_path,
                context=inventory_context,
            )
        elif format_or_serializer == OutputFormats.json:
            output_serializer = MetadatasetSerializerJson(
                localized_strings=localized_strings,
                opt_size_prettify=opt_prettify_size,
                output_path=output_path,
            )
        elif format_or_serializer == OutputFormats.udata:
            output_serializer = MetadatasetSerializerJson(
                flavor="udata",
                localized_strings=localized_strings,
                opt_size_prettify=opt_prettify_size,
                output_path=output_path,
            )
        elif format_or_serializer == OutputFormats.iso19139:
            output_serializer = MetadatasetSerializerIso19139(
                settings=catalog_record_settings
                or CatalogRecordSettings.from_environment(
                    language=language,
                    include_original_path=opt_include_original_path,
                ),
                localized_strings=localized_strings,
                opt_size_prettify=opt_prettify_size,
                output_path=output_path,
            )
        else:
            raise NotImplementedError(
                f"Specified output format '{format_or_serializer}' is not available."
            )

        output_serializer.enricher = enricher
        return output_serializer
