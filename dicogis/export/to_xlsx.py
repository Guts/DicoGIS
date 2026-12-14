#! python3  # noqa: E265

"""
Name:         to_xlsx
Purpose:      Inventory written as an Excel workbook, a sheet per kind of dataset.

Each sheet declares its columns (XlsxColumn): its header (a key of the translated
strings), the kind of its values, which sets their number format, and its maximal
width. A dataset makes a row of values keyed like the columns, so no value lands in
the column of another. Each sheet is an Excel table (banded rows, filters), with
numbers kept as numbers (sizes, counts, coordinates) and formatted, columns sized
from their content, and a print setup fitting the width of a page.

Author:       Julien Moura (@geojulien)
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

# 3rd party library
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

# project
from dicogis.__about__ import __title__, __version__
from dicogis.constants import UNDEFINED_CRS_VALUES
from dicogis.export.base_serializer import MetadatasetSerializerBase
from dicogis.export.xlsx_attributes import AttributesCollector
from dicogis.export.xlsx_summary import KINDS, SummaryCounts, SummaryWriter, note
from dicogis.models.inventory_context import InventoryContext
from dicogis.models.metadataset import (
    MetaDatabaseFlat,
    MetaDatabaseTable,
    MetaDataset,
    MetaRasterDataset,
    MetaVectorDataset,
)
from dicogis.tracking.tracker import ChangedAspect, DatasetChange, TrackingStatus
from dicogis.utils.formatters import repair_gdal_text


# ##############################################################################
# ############ Globals ############
# #################################

logger = logging.getLogger(__name__)

# a longer text makes Excel tell the workbook is corrupt
CELL_MAX_LENGTH = 32767
WARNING_STYLE = "Warning Text"
TABLE_STYLE = "TableStyleMedium2"

NUMBER_FORMATS: dict[str, str] = {
    "int": "#,##0",
    # shown as is: an optional decimals format leaves a separator after an integer
    "float": "General",
    "coord": "0.0000",
    "date": "yyyy-mm-dd",
    "datetime": "yyyy-mm-dd hh:mm",
}


@dataclass(frozen=True)
class XlsxColumn:
    """Column of a sheet.

    Attributes:
        key: key of its header in the translated strings, and of the values
        kind: kind of the values, setting their number format
        max_width: maximal width, in characters: a longer value is cut on screen,
            whole in the cell
        note: key in the translated strings of a comment on its header, explaining
            the column
    """

    key: str
    kind: Literal[
        "text", "int", "float", "coord", "date", "datetime", "size", "link"
    ] = "text"
    max_width: int = 30
    note: str | None = None


NAME = XlsxColumn("nomfic", max_width=40)
PATH = XlsxColumn("path", kind="link", max_width=60)
FOLDER = XlsxColumn("theme", max_width=25)
FIELDS_COUNT = XlsxColumn("num_attrib", kind="int", max_width=12)
OBJECTS_COUNT = XlsxColumn("num_objets", kind="int", max_width=14)
GEOMETRY = XlsxColumn("geometrie", max_width=20)
CRS = (
    XlsxColumn("srs", max_width=40),
    XlsxColumn("srs_type", max_width=14),
    XlsxColumn("codepsg", max_width=14, note="codepsg_note"),
)
EXTENT_KEYS = ("bbox_west", "bbox_south", "bbox_east", "bbox_north")
EXTENT = tuple(
    XlsxColumn(key, kind="coord", max_width=14, note="bbox_note") for key in EXTENT_KEYS
)
DATES = (
    XlsxColumn("date_crea", kind="date", max_width=14, note="date_crea_note"),
    XlsxColumn("date_actu", kind="date", max_width=14, note="date_actu_note"),
)
FORMAT = XlsxColumn("format", max_width=24)
DEPENDENCIES = XlsxColumn("li_depends", max_width=60, note="li_depends_note")
SIZE = XlsxColumn("tot_size", kind="size", max_width=14, note="tot_size_note")
FIELDS = XlsxColumn("li_chps", max_width=60, note="li_chps_note")
GDAL_WARNINGS = XlsxColumn("gdal_warn", max_width=60, note="gdal_warn_note")
# status since the previous inventory, second column of each sheet when tracked
TRACKING_STATUS = XlsxColumn(
    "tracking_status", max_width=16, note="tracking_status_note"
)
# with a reference: dataset model followed, before the errors in the sheets of vector
# datasets, and the description of the fields in the sheets of the attributes
DATASET_MODEL = XlsxColumn("dataset_model", max_width=40, note="dataset_model_note")
REFERENCE_COLUMNS = (
    XlsxColumn("attr_ref_id", max_width=30),
    XlsxColumn("attr_ref_title", max_width=30),
    XlsxColumn("attr_ref_description", max_width=60),
    XlsxColumn("attr_ref_source", max_width=40),
)

VECTOR_COLUMNS: tuple[XlsxColumn, ...] = (
    NAME,
    PATH,
    FOLDER,
    FIELDS_COUNT,
    OBJECTS_COUNT,
    GEOMETRY,
    *CRS,
    *EXTENT,
    *DATES,
    FORMAT,
    DEPENDENCIES,
    SIZE,
    FIELDS,
    GDAL_WARNINGS,
)

# sheet id -> key of its title in the translated strings, columns; the last column
# tells the errors and warnings
SHEETS: dict[str, tuple[str, tuple[XlsxColumn, ...]]] = {
    "vector": ("sheet_vectors", VECTOR_COLUMNS),
    "raster": (
        "sheet_rasters",
        (
            NAME,
            PATH,
            FOLDER,
            XlsxColumn("size_Y", kind="int", max_width=12),
            XlsxColumn("size_X", kind="int", max_width=12),
            XlsxColumn("pixel_w", kind="float", max_width=14),
            XlsxColumn("pixel_h", kind="float", max_width=14),
            XlsxColumn("origin_x", kind="float", max_width=14),
            XlsxColumn("origin_y", kind="float", max_width=14),
            *CRS,
            *EXTENT,
            *DATES,
            XlsxColumn("num_bands", kind="int", max_width=10),
            FORMAT,
            XlsxColumn("compression", kind="int", max_width=14),
            XlsxColumn("coloref", max_width=16),
            DEPENDENCIES,
            SIZE,
            GDAL_WARNINGS,
        ),
    ),
    "filedb": (
        "sheet_filedb",
        (
            NAME,
            PATH,
            FOLDER,
            FORMAT,
            SIZE,
            *DATES,
            XlsxColumn("feats_class", max_width=40),
            FIELDS_COUNT,
            OBJECTS_COUNT,
            GEOMETRY,
            *CRS,
            *EXTENT,
            FIELDS,
            GDAL_WARNINGS,
        ),
    ),
    "cad": ("sheet_cdao", VECTOR_COLUMNS),
    "sgbd": (
        "sheet_postgis",
        (
            XlsxColumn("table_name", max_width=40),
            XlsxColumn("conn_chain", max_width=30),
            XlsxColumn("schema", max_width=20),
            XlsxColumn("description", max_width=50),
            FIELDS_COUNT,
            OBJECTS_COUNT,
            GEOMETRY,
            *CRS,
            *EXTENT,
            FORMAT,
            FIELDS,
            XlsxColumn("gdal_err", max_width=60, note="gdal_warn_note"),
        ),
    ),
}

# sheets of the fields, after the sheets of the datasets: key of their title, columns
ATTRIBUTES_SHEET: tuple[str, tuple[XlsxColumn, ...]] = (
    "sheet_attributes",
    (
        XlsxColumn("attr_kind", max_width=20),
        XlsxColumn("attr_dataset", max_width=40),
        XlsxColumn("attr_layer", max_width=30),
        XlsxColumn("attr_field", max_width=30),
        XlsxColumn("attr_alias", max_width=30),
        # read in the dataset, apart from the description of the reference
        XlsxColumn("attr_description", max_width=60, note="attr_description_note"),
        XlsxColumn("attr_type", max_width=18),
        XlsxColumn("attr_length", kind="int", max_width=10),
        XlsxColumn("attr_precision", kind="int", max_width=10),
        XlsxColumn("path", kind="link", max_width=60),
    ),
)
DICTIONARY_SHEET: tuple[str, tuple[XlsxColumn, ...]] = (
    "sheet_dictionary",
    (
        XlsxColumn("attr_field", max_width=30),
        XlsxColumn("attr_datasets_count", kind="int", max_width=12),
        XlsxColumn("attr_types", max_width=30, note="attr_types_note"),
        XlsxColumn("attr_lengths", max_width=14),
        XlsxColumn("attr_datasets", max_width=80),
    ),
)

# sheet of the changes since the previous inventory, when tracked: every status but
# unchanged, the most telling first
CHANGES_SHEET: tuple[str, tuple[XlsxColumn, ...]] = (
    "sheet_changes",
    (
        TRACKING_STATUS,
        XlsxColumn("attr_dataset", max_width=40),
        XlsxColumn("tracking_details", max_width=50),
        XlsxColumn(
            "tracking_compared_to",
            kind="datetime",
            max_width=18,
            note="tracking_compared_to_note",
        ),
        XlsxColumn("tracking_location", max_width=80),
        XlsxColumn("tracking_moved_from", max_width=80),
    ),
)
CHANGES_ORDER: tuple[TrackingStatus, ...] = (
    TrackingStatus.MODIFIED,
    TrackingStatus.MOVED,
    TrackingStatus.NEW,
    TrackingStatus.GONE,
    TrackingStatus.ERROR,
    TrackingStatus.TOUCHED,
    TrackingStatus.UNCHANGED,
)

# ##############################################################################
# ########## Classes ###############
# ##################################


class MetadatasetSerializerXlsx(MetadatasetSerializerBase):
    """Export into a XLSX workbook."""

    def __init__(
        self,
        # inherited
        localized_strings: dict | None = None,
        output_path: Path | None = None,
        opt_raw_path: bool = False,
        opt_size_prettify: bool = True,
        context: InventoryContext | None = None,
    ) -> None:
        """Store metadata into Excel worksheets.

        Args:
            localized_strings: translated strings. Defaults to the system locale's.
            output_path: path of the workbook to write
            opt_raw_path: write the paths as text rather than as links to their folder
            opt_size_prettify: show the sizes in KB, MB or GB rather than in bytes;
                numbers either way
            context: context of the inventory, written in the summary sheet
        """
        self.workbook = Workbook(iso_dates=True)
        # deleting the default worksheet
        self.workbook.remove(worksheet=self.workbook.active)

        super().__init__(
            localized_strings=localized_strings,
            output_path=output_path,
            opt_raw_path=opt_raw_path,
            opt_size_prettify=opt_size_prettify,
        )

        # sheet id -> sheet, created on demand
        self.sheets: dict[str, Worksheet] = {}
        # sheet id -> widest value of each column, in characters
        self._widths: dict[str, list[int]] = {}
        self.context = context
        # counted while writing, for the summary sheet
        self.summary = SummaryCounts()
        # fields of the datasets, for the sheets of the attributes
        self.attributes = AttributesCollector()
        # tracking: status column in each sheet, row of each dataset by location,
        # changes of the scans ended (one per PostgreSQL service)
        self.opt_tracking = context is not None and context.opt_tracking
        self._rows: dict[str, tuple[str, int]] = {}
        self.changes: list[DatasetChange] = []

    # ------------ Setting workbook ---------------------

    def pre_serializing(
        self,
        has_vector: bool = False,
        has_raster: bool = False,
        has_filedb: bool = False,
        has_cad: bool = False,
        has_sgbd: bool = False,
    ) -> None:
        """Create the sheets of the kinds of datasets to come.

        Args:
            has_vector: vector files to come. Defaults to False.
            has_raster: raster files to come. Defaults to False.
            has_filedb: file databases to come. Defaults to False.
            has_cad: CAD files to come. Defaults to False.
            has_sgbd: PostGIS tables to come. Defaults to False.
        """
        for sheet_id, wanted in (
            ("vector", has_vector),
            ("raster", has_raster),
            ("filedb", has_filedb),
            ("cad", has_cad),
            ("sgbd", has_sgbd),
        ):
            if wanted:
                self.get_sheet(sheet_id)

    def columns_of(self, sheet_id: str) -> tuple[XlsxColumn, ...]:
        """Columns of a sheet of datasets, the status since the previous inventory
        second when tracked, the dataset model followed before the errors with a
        reference.

        Args:
            sheet_id: id of the sheet, a key of SHEETS

        Returns:
            columns of the sheet
        """
        _, columns = SHEETS[sheet_id]
        if self.enricher is not None and sheet_id != "raster":
            columns = (*columns[:-1], DATASET_MODEL, columns[-1])
        if self.opt_tracking:
            return (columns[0], TRACKING_STATUS, *columns[1:])
        return columns

    def get_sheet(self, sheet_id: str) -> Worksheet:
        """Sheet of a kind of datasets, created with its headers on first use.

        Args:
            sheet_id: id of the sheet, a key of SHEETS

        Returns:
            the sheet
        """
        if sheet_id not in self.sheets:
            title_key, _ = SHEETS[sheet_id]
            columns = self.columns_of(sheet_id)
            sheet = self.workbook.create_sheet(
                title=self.localized_strings.get(title_key, sheet_id)
            )
            self._write_headers(sheet, columns)
            self.sheets[sheet_id] = sheet
            self._widths[sheet_id] = [0] * len(columns)
        return self.sheets[sheet_id]

    def _write_headers(self, sheet: Worksheet, columns: Iterable[XlsxColumn]) -> None:
        """Write the headers of a sheet in its first row, with the comment explaining
        a column when it has one.

        Args:
            sheet: empty sheet
            columns: its columns
        """
        columns = tuple(columns)
        sheet.append([self.localized_strings.get(col.key, col.key) for col in columns])
        for index, column in enumerate(columns, start=1):
            if column.note and (text := self.localized_strings.get(column.note)):
                sheet.cell(row=1, column=index).comment = note(text)

    def post_serializing(self) -> None:
        """Lay out the sheets, write the sheets of the attributes and the summary, and
        save the workbook."""
        self.tune_workbook()
        self.write_attributes_sheets()
        self.write_changes_sheet()
        SummaryWriter(
            workbook=self.workbook,
            localized_strings=self.localized_strings,
            sheet_titles={
                sheet_id: sheet.title for sheet_id, sheet in self.sheets.items()
            },
            size_number_format=self.size_number_format,
        ).write(
            summary=self.summary,
            context=self.context,
            reference=self.reference_summary(),
            tracking=self.tracking_summary(),
            options=[
                self.localized_strings.get(key, key)
                for key in (
                    "ctx_size_pretty" if self.opt_size_prettify else "ctx_size_bytes",
                    "ctx_path_raw" if self.opt_raw_path else "ctx_path_link",
                )
            ],
        )
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.workbook.save(filename=self.output_path)
        logger.info(f"Workbook saved under {self.output_path}")

    def reference_summary(self) -> list[tuple[str, object]]:
        """Rows of the summary telling the reference used, if any.

        Returns:
            (key of the label, value): the reference and its version, the fields it
            describes out of those written
        """
        if self.enricher is None:
            return []
        catalog = self.enricher.catalog
        fields = [record.field for record in self.attributes.records]
        described = sum(bool(field.reference_description) for field in fields)
        return [
            ("ctx_reference", f"{catalog.name} {catalog.version}".strip()),
            ("ctx_reference_fields", f"{described} / {len(fields)}"),
        ]

    def tune_workbook(self) -> None:
        """Make each sheet an Excel table, size its columns, freeze its first row and
        column, and set its printing up."""
        self.workbook.properties.creator = f"{__title__} {__version__}"
        self.workbook.properties.title = self.localized_strings.get(
            "workbook_title", __title__
        )
        for sheet_id, sheet in self.sheets.items():
            self.lay_out_sheet(
                sheet,
                self.columns_of(sheet_id),
                self._widths[sheet_id],
                f"{__title__}_{sheet_id}",
            )

    @staticmethod
    def lay_out_sheet(
        sheet: Worksheet,
        columns: tuple[XlsxColumn, ...],
        widths: list[int],
        table_name: str,
    ) -> None:
        """Make a sheet an Excel table, size its columns, freeze its first row and
        column, and set its printing up.

        Args:
            sheet: sheet, its headers in the first row
            columns: its columns
            widths: widest value of each column, in characters
            table_name: name of its table, unique in the workbook
        """
        # a table needs a row besides its headers
        table_range = f"A1:{get_column_letter(len(columns))}{max(sheet.max_row, 2)}"
        # the CLI saves the workbook after the files, then after the tables
        if table_name in sheet.tables:
            sheet.tables[table_name].ref = table_range
        else:
            table = Table(displayName=table_name, ref=table_range)
            table.tableStyleInfo = TableStyleInfo(name=TABLE_STYLE, showRowStripes=True)
            sheet.add_table(table)

        for index, (column, width, header) in enumerate(
            zip(columns, widths, sheet[1], strict=True), start=1
        ):
            # the header whole, with room for its filter button; the values up to
            # the maximal width of the column
            sheet.column_dimensions[get_column_letter(index)].width = max(
                len(str(header.value)) + 4, min(column.max_width, width + 2), 8
            )
        sheet.freeze_panes = sheet["B2"]

        # printing: the width of a page, landscape A4, headers on each page
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.page_setup.orientation = sheet.ORIENTATION_LANDSCAPE
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.print_title_rows = "1:1"
        # not the long texts overflowing the last columns
        sheet.print_area = table_range

    def with_reference(
        self,
        sheet_definition: tuple[str, tuple[XlsxColumn, ...]],
        reference_columns: tuple[XlsxColumn, ...] = REFERENCE_COLUMNS,
    ) -> tuple[str, tuple[XlsxColumn, ...]]:
        """Add the columns of the reference to a sheet of the fields, with a reference.

        Args:
            sheet_definition: key of its title, columns
            reference_columns: columns of the reference to add

        Returns:
            the same, the columns of the reference last
        """
        if self.enricher is None:
            return sheet_definition
        title_key, columns = sheet_definition
        return title_key, (*columns, *reference_columns)

    def write_attributes_sheets(self) -> None:
        """Write the sheet of the attributes, a row per field of each dataset, and the
        attribute dictionary, a row per field name, after the sheets of the datasets.
        Written again at each save, like the summary."""
        attributes_rows = [
            {
                "attr_kind": self.localized_strings.get(
                    KINDS[record.sheet_id], record.sheet_id
                ),
                "attr_dataset": record.dataset,
                "attr_layer": record.layer,
                "attr_field": record.field.name,
                "attr_alias": record.field.alias,
                "attr_description": record.field.description,
                "attr_type": record.field.data_type,
                "attr_length": record.field.length,
                "attr_precision": (
                    int(record.field.precision)
                    if record.field.precision is not None
                    else None
                ),
                "path": record.path,
                "attr_ref_id": record.field.reference_id,
                "attr_ref_title": record.field.reference_title,
                "attr_ref_description": record.field.reference_description,
                "attr_ref_source": record.field.reference_source,
            }
            for record in self.attributes.records
        ]
        dictionary_rows = [
            {
                "attr_field": entry.name,
                "attr_datasets_count": entry.datasets_count,
                "attr_types": entry.types,
                "attr_lengths": entry.lengths,
                "attr_datasets": entry.datasets,
                "attr_ref_id": entry.reference_ids,
                "attr_ref_title": entry.reference_titles,
                "attr_ref_description": entry.reference_descriptions,
            }
            for entry in self.attributes.dictionary()
        ]
        self.write_derived_sheet(
            "attributes", self.with_reference(ATTRIBUTES_SHEET), attributes_rows
        )
        self.write_derived_sheet(
            "dictionary",
            # a field name has no single source
            self.with_reference(DICTIONARY_SHEET, REFERENCE_COLUMNS[:3]),
            dictionary_rows,
        )

    def write_changes_sheet(self) -> None:
        """Write the sheet of the changes since the previous inventory, a row per
        dataset not unchanged, the most telling first, its name linked to its row.
        Written again at each save."""
        changes = sorted(
            (
                change
                for change in self.changes
                if change.status != TrackingStatus.UNCHANGED
            ),
            key=lambda change: (CHANGES_ORDER.index(change.status), change.location),
        )
        rows = [
            {
                TRACKING_STATUS.key: self.status_label(change.status),
                "attr_dataset": self.dataset_name(change.location),
                "tracking_details": self.change_details(change),
                "tracking_compared_to": self.compared_to(change.compared_to),
                "tracking_location": change.location,
                "tracking_moved_from": change.moved_from,
            }
            for change in changes
        ]
        sheet = self.write_derived_sheet("changes", CHANGES_SHEET, rows)
        if sheet is None:
            return
        for row_index, change in enumerate(changes, start=2):
            if change.location in self._rows:
                sheet_id, row = self._rows[change.location]
                cell = sheet.cell(row=row_index, column=2)
                cell.hyperlink = Hyperlink(
                    ref=cell.coordinate,
                    location=f"'{self.sheets[sheet_id].title}'!A{row}",
                )
                cell.style = "Hyperlink"

    def tracking_summary(self) -> list[tuple[str, int]]:
        """Datasets by status since the previous inventory, for the summary.

        Returns:
            (translated status, count), in the order of the statuses, empty when
            untracked
        """
        counts = Counter(change.status for change in self.changes)
        return [
            (self.status_label(status), counts[status])
            for status in CHANGES_ORDER
            if counts[status]
        ]

    @staticmethod
    def dataset_name(location: str) -> str:
        """Name of a dataset, from its location.

        Args:
            location: location, as tracked: path, PostgreSQL URI, or a layer of a
                file database after a `#`

        Returns:
            name of its file or table, with its layer
        """
        base, _, layer = location.partition("#")
        name = base.rstrip("/").rsplit("/", 1)[-1]
        return f"{name} / {layer}" if layer else name

    def change_details(self, change: DatasetChange) -> str | None:
        """What changed in a dataset modified, as text.

        Args:
            change: change of the dataset

        Returns:
            the aspects changed, separated by commas, None when not modified
        """
        details = []
        for aspect in change.changed:
            text = self.localized_strings.get(f"tracking_{aspect.value}", aspect.value)
            if aspect == ChangedAspect.FEATURES_COUNT and change.features_count:
                after, before = change.features_count
                text = text.format(before=before, after=after)
            details.append(text)
        return ", ".join(details) or None

    def compared_to(self, started_at: str | None) -> datetime | str:
        """Start of the scan a change compares to, in local time.

        Args:
            started_at: ISO 8601 date, in UTC, None for the first scan of a scope

        Returns:
            the local date and time, or the text telling a first scan
        """
        if started_at is None:
            return self.localized_strings.get("tracking_first_scan", "-")
        return datetime.fromisoformat(started_at).astimezone()

    def write_derived_sheet(
        self,
        name: str,
        sheet_definition: tuple[str, tuple[XlsxColumn, ...]],
        rows: list[dict],
    ) -> Worksheet | None:
        """Write a sheet computed from the datasets written, replacing its previous
        version, after the sheets of the datasets. No sheet without rows.

        Args:
            name: name of the sheet, in the name of its table
            sheet_definition: key of its title, columns
            rows: values keyed like the columns

        Returns:
            the sheet, None without rows
        """
        title_key, columns = sheet_definition
        title = self.localized_strings.get(title_key, title_key)
        if title in self.workbook.sheetnames:
            self.workbook.remove(self.workbook[title])
        if not rows:
            return None
        sheet = self.workbook.create_sheet(title=title)
        self._write_headers(sheet, columns)
        widths = [0] * len(columns)
        for row_index, values in enumerate(rows, start=2):
            for index, column in enumerate(columns):
                value = values.get(column.key)
                if value is None or value == "":
                    continue
                cell = sheet.cell(row=row_index, column=index + 1)
                widths[index] = max(
                    widths[index], len(self._set_cell(cell, column, value))
                )
        self.lay_out_sheet(sheet, columns, widths, f"{__title__}_{name}")
        return sheet

    # ------------ Tracking ---------------------

    def status_label(self, status: TrackingStatus) -> str:
        """Translated label of a status since the previous inventory.

        Args:
            status: status of a dataset

        Returns:
            its label
        """
        return self.localized_strings.get(f"tracking_{status.value}", status.value)

    def write_tracking(self, changes: Iterable[DatasetChange]) -> None:
        """Fill the status column of the rows of the datasets of an ended scan, and
        keep the changes for their sheet, written at the next save.

        Args:
            changes: status of each dataset of the scan
        """
        changes = list(changes)
        self.changes.extend(changes)
        if not self.opt_tracking:
            return
        for change in changes:
            if change.location not in self._rows:
                continue
            sheet_id, row_index = self._rows[change.location]
            column_index = self.columns_of(sheet_id).index(TRACKING_STATUS)
            cell = self.sheets[sheet_id].cell(row=row_index, column=column_index + 1)
            label = self._set_cell(
                cell, TRACKING_STATUS, self.status_label(change.status)
            )
            widths = self._widths[sheet_id]
            widths[column_index] = max(widths[column_index], len(label))

    # ------------ Formatting values ---------------------

    @staticmethod
    def format_as_hyperlink(target: str | Path, label: str) -> str:
        """Format a cell hyperlink with a target and a label.

        Args:
            target: link destination
            label: display text

        Returns:
            cell formula of the hyperlink
        """
        if isinstance(target, Path):
            target = str(target.resolve())
        return f'=HYPERLINK("{target}", "{label}")'

    def format_feature_attributes(self, metadataset: MetaVectorDataset) -> str:
        """Format vector feature attributes in an unique string.

        Args:
            metadataset: metadataset

        Returns:
            fields with their type, length and precision, separated by semicolons
        """
        if not isinstance(metadataset.feature_attributes, (list, tuple)):
            return ""

        attributes = []
        for feature_attribute in metadataset.feature_attributes:
            data_type = feature_attribute.data_type.lower()
            if "integer" in data_type:
                type_label = self.localized_strings.get("entier")
            elif data_type == "real":
                type_label = self.localized_strings.get("reel")
            elif data_type == "string":
                type_label = self.localized_strings.get("string")
            elif data_type in ("date", "datetime"):
                type_label = self.localized_strings.get("date")
            elif data_type == "binary":
                type_label = self.localized_strings.get("binary")
            else:
                type_label = feature_attribute.data_type
                logger.warning(
                    f"Layer: {metadataset.name} - {feature_attribute.name} has an "
                    f"untranslated type: {feature_attribute.data_type}"
                )
            attributes.append(
                f"{feature_attribute.name} ({type_label}"
                f"{self.localized_strings.get('longueur')}{feature_attribute.length}"
                f"{self.localized_strings.get('precision')}"
                f"{feature_attribute.precision})"
            )
        return "; ".join(attributes)

    @property
    def size_number_format(self) -> str:
        """Number format of the sizes: in KB, MB or GB, or in bytes.

        Returns:
            Excel number format
        """
        if not self.opt_size_prettify:
            return NUMBER_FORMATS["int"]
        kb, mb, gb = (
            self.localized_strings.get(key, default)
            for key, default in (
                ("unit_kb", "KB"),
                ("unit_mb", "MB"),
                ("unit_gb", "GB"),
            )
        )
        # each comma divides by 1000
        return f'[<1000000]0.0," {kb}";[<1000000000]0.0,," {mb}";0.0,,," {gb}"'

    def crs_values(self, metadataset: MetaDataset) -> dict:
        """Values of the CRS columns, the markers of an unknown CRS translated or
        left out.

        Args:
            metadataset: metadataset

        Returns:
            values of the srs, srs_type and codepsg columns
        """
        code = metadataset.crs_registry_code
        known_code = code not in (None, "") and str(code) not in UNDEFINED_CRS_VALUES
        return {
            "srs": (
                self.localized_strings.get("srs_nr")
                if metadataset.crs_name in UNDEFINED_CRS_VALUES
                else metadataset.crs_name
            ),
            "srs_type": self.localized_strings.get(
                metadataset.crs_type, metadataset.crs_type
            ),
            "codepsg": (
                f"{metadataset.crs_registry or 'EPSG'}:{code}" if known_code else None
            ),
        }

    @staticmethod
    def extent_values(metadataset: MetaDataset) -> dict:
        """Values of the extent columns, in WGS84: comparable from a dataset to
        another, whatever its CRS.

        Args:
            metadataset: metadataset

        Returns:
            values of the bbox_west, bbox_south, bbox_east and bbox_north columns
        """
        bbox = metadataset.bbox_wgs84 or (None, None, None, None)
        return dict(zip(EXTENT_KEYS, bbox, strict=True))

    def error_message(self, metadataset: MetaDataset) -> str | None:
        """Message of a dataset not read, or read with a warning.

        Args:
            metadataset: metadataset

        Returns:
            translated message when its type is a key of the translated strings,
            None when the dataset was read without error
        """
        if metadataset.processing_succeeded is not False:
            return None
        translated = self.localized_strings.get(str(metadataset.processing_error_type))
        if translated:
            # with the message of GDAL, when it tells more
            message = (metadataset.processing_error_msg or "").strip()
            if message and message != translated.strip():
                return f"{translated.strip()}: {message}"
            return translated.strip()
        return (
            f"{metadataset.processing_error_type}: {metadataset.processing_error_msg}"
        )

    # ------------ Rows ---------------------

    @staticmethod
    def file_values(metadataset: MetaDataset) -> dict:
        """Values of the columns describing a file.

        Args:
            metadataset: metadataset of a file

        Returns:
            values keyed by column
        """
        return {
            "nomfic": metadataset.name,
            "path": metadataset.path,
            "theme": metadataset.parent_folder_name,
            "format": metadataset.format_gdal_long_name,
            "date_crea": metadataset.storage_date_created,
            "date_actu": metadataset.storage_date_updated,
            "li_depends": " | ".join(
                str(dependency) for dependency in metadataset.files_dependencies or []
            ),
            "tot_size": metadataset.storage_size,
        }

    def layer_values(self, metadataset: MetaVectorDataset) -> dict:
        """Values of the columns describing a vector layer.

        Args:
            metadataset: metadataset of a vector file, a layer or a table

        Returns:
            values keyed by column
        """
        return {
            "num_attrib": metadataset.count_feature_attributes,
            "num_objets": metadataset.features_objects_count,
            "geometrie": metadataset.geometry_type,
            **self.crs_values(metadataset),
            **self.extent_values(metadataset),
            "li_chps": self.format_feature_attributes(metadataset),
            **self.dataset_model_values(metadataset),
        }

    @staticmethod
    def dataset_model_values(metadataset: MetaVectorDataset) -> dict:
        """Values telling the dataset model a vector dataset follows.

        Args:
            metadataset: metadataset of a vector file, a layer or a table

        Returns:
            the dataset_model column, and the model and its version for the summary,
            empty if it follows none
        """
        model = metadataset.dataset_model
        if model is None:
            return {}
        title = f"{model.title} {model.version}" if model.version else model.title
        return {
            DATASET_MODEL.key: f"{title} ({model.share:.0%})",
            "dataset_model_title": title,
        }

    def raster_values(self, metadataset: MetaRasterDataset) -> dict:
        """Values of the columns describing a raster.

        Args:
            metadataset: metadataset of a raster

        Returns:
            values keyed by column
        """
        return {
            "size_Y": metadataset.rows_count,
            "size_X": metadataset.columns_count,
            "pixel_w": metadataset.pixel_width,
            "pixel_h": metadataset.pixel_height,
            "origin_x": metadataset.origin_x,
            "origin_y": metadataset.origin_y,
            **self.crs_values(metadataset),
            **self.extent_values(metadataset),
            "num_bands": metadataset.bands_count,
            "compression": metadataset.compression_rate,
            "coloref": metadataset.color_space,
        }

    def table_values(self, metadataset: MetaDatabaseTable) -> dict:
        """Values of the columns describing a PostGIS table.

        Args:
            metadataset: metadataset of a table

        Returns:
            values keyed by column
        """
        return {
            "table_name": metadataset.name,
            "conn_chain": metadataset.path_as_str,
            "schema": metadataset.schema_name,
            "description": metadataset.description,
            "format": metadataset.format_gdal_long_name,
            **self.layer_values(metadataset),
        }

    def write_row(
        self,
        sheet_id: str,
        values: dict,
        warning: str | None,
        error_type: object = None,
    ) -> int:
        """Write a row of values at the end of a sheet, each in its column.

        Args:
            sheet_id: id of the sheet
            values: values keyed like the columns, the missing ones left empty
            warning: message of an error or a warning, shown in the last column
                and flagging the row
            error_type: type of the error or the warning, picking the action
                suggested in the summary

        Returns:
            index of the row written
        """
        sheet = self.get_sheet(sheet_id)
        columns = self.columns_of(sheet_id)
        row_index = sheet.max_row + 1
        widths = self._widths[sheet_id]
        self.summary.add_row(sheet_id, values, warning, row_index, error_type)
        if warning:
            values = {**values, columns[-1].key: warning}

        for index, column in enumerate(columns):
            value = values.get(column.key)
            if value is None or value == "":
                continue
            cell = sheet.cell(row=row_index, column=index + 1)
            widths[index] = max(widths[index], len(self._set_cell(cell, column, value)))

        if warning:
            sheet.cell(row=row_index, column=1).style = WARNING_STYLE
            sheet.cell(row=row_index, column=len(columns)).style = WARNING_STYLE
        return row_index

    def _set_cell(self, cell: Cell, column: XlsxColumn, value: object) -> str:
        """Fill a cell according to the kind of its column.

        Args:
            cell: cell to fill
            column: its column
            value: value to write

        Returns:
            text shown, roughly, to size the column
        """
        if column.kind == "link":
            if self.opt_raw_path:
                cell.value = str(value)
                return cell.value
            label = self.localized_strings.get("browse", "")
            cell.value = self.format_as_hyperlink(
                target=Path(value).parent, label=label
            )
            cell.style = "Hyperlink"
            return label
        if column.kind in ("date", "datetime") and isinstance(value, datetime):
            # Excel stores no time zone
            cell.value = value.replace(tzinfo=None)
            cell.number_format = NUMBER_FORMATS[column.kind]
            return NUMBER_FORMATS[column.kind]
        if column.kind == "size":
            cell.value = value
            cell.number_format = self.size_number_format
            return "000.0 XX" if self.opt_size_prettify else f"{value:,}"
        if column.kind in NUMBER_FORMATS:
            cell.value = value
            cell.number_format = NUMBER_FORMATS[column.kind]
            return f"{value:,}" if isinstance(value, int) else str(value)

        # bytes GDAL couldn't decode would make the workbook fail to save
        text = ILLEGAL_CHARACTERS_RE.sub("", repair_gdal_text(str(value)))
        if len(text) > CELL_MAX_LENGTH:
            text = f"{text[: CELL_MAX_LENGTH - 1]}…"
        cell.value = text
        return text

    # ------------ Writing metadata ---------------------

    def serialize_metadaset(self, metadataset: MetaDataset) -> int | None:
        """Write a dataset in the sheet of its kind: a row, or a row per layer for a
        file database.

        Args:
            metadataset: metadaset to serialize

        Returns:
            index of the (last) row written, None for an unknown kind of dataset
        """
        self.enrich(metadataset)
        sheet_id = self.sheet_id_of(metadataset)
        if sheet_id is None:
            logger.error(
                f"No matching serializer for {metadataset.name} "
                f"(in {metadataset.path_as_str}): {metadataset.dataset_type}"
            )
            return None

        self.summary.add_dataset(sheet_id, size=metadataset.storage_size)
        self.collect_attributes(sheet_id, metadataset)
        warning = self.error_message(metadataset)
        if sheet_id == "filedb":
            return self.store_md_flat_geodatabases(metadataset, warning=warning)
        if sheet_id == "sgbd":
            values = self.table_values(metadataset)
        elif sheet_id == "raster":
            values = {
                **self.file_values(metadataset),
                **self.raster_values(metadataset),
            }
        else:
            values = {**self.file_values(metadataset), **self.layer_values(metadataset)}
        row_index = self.write_row(
            sheet_id,
            values,
            warning=warning,
            error_type=metadataset.processing_error_type,
        )
        self._remember_row(metadataset.stable_location, sheet_id, row_index)
        return row_index

    def _remember_row(self, location: str | None, sheet_id: str, row: int) -> None:
        """Keep the row of a dataset, to fill its status once the scan ends.

        Args:
            location: location of the dataset, as tracked
            sheet_id: id of its sheet
            row: index of its row
        """
        if location is not None:
            self._rows[location] = (sheet_id, row)

    def collect_attributes(self, sheet_id: str, metadataset: MetaDataset) -> None:
        """Collect the fields of a dataset, of each layer of a file database.

        Args:
            sheet_id: id of the sheet of the dataset
            metadataset: metadataset
        """
        if sheet_id == "filedb":
            for layer in metadataset.layers or ():
                self.attributes.add(
                    sheet_id,
                    metadataset.name,
                    layer.name,
                    metadataset.path,
                    layer.feature_attributes,
                )
        elif sheet_id != "raster":
            self.attributes.add(
                sheet_id,
                metadataset.name,
                None,
                None if sheet_id == "sgbd" else metadataset.path,
                getattr(metadataset, "feature_attributes", None),
            )

    @staticmethod
    def sheet_id_of(metadataset: MetaDataset) -> str | None:
        """Sheet of a dataset, from its kind.

        Args:
            metadataset: metadataset

        Returns:
            id of its sheet, a key of SHEETS, None for an unknown kind of dataset
        """
        if isinstance(metadataset, MetaDatabaseTable):
            return "sgbd"
        if isinstance(metadataset, MetaDatabaseFlat):
            return "filedb"
        if isinstance(metadataset, MetaRasterDataset):
            return "raster"
        if isinstance(metadataset, MetaVectorDataset) and metadataset.dataset_type in (
            "flat_vector",
            "flat_cad",
        ):
            return "cad" if metadataset.dataset_type == "flat_cad" else "vector"
        return None

    def store_md_flat_geodatabases(
        self, metadataset: MetaDatabaseFlat, warning: str | None
    ) -> int:
        """Write a file database, a row per layer repeating the file: a row stays
        meaningful once sorted or filtered.

        Args:
            metadataset: metadataset of the file database
            warning: message of an error on the whole database

        Returns:
            index of the last row written
        """
        file_values = self.file_values(metadataset)
        layers = metadataset.layers
        if warning or not isinstance(layers, Iterable) or not layers:
            if not warning:
                logger.warning(
                    f"'{metadataset.name}' ({metadataset.path_as_str}) has no layers."
                )
            row_index = self.write_row(
                "filedb",
                file_values,
                warning=warning,
                error_type=metadataset.processing_error_type,
            )
            self._remember_row(metadataset.stable_location, "filedb", row_index)
            return row_index

        row_index = 0
        for layer in layers:
            row_index = self.write_row(
                "filedb",
                {**file_values, "feats_class": layer.name, **self.layer_values(layer)},
                warning=self.error_message(layer),
                error_type=layer.processing_error_type,
            )
            self._remember_row(metadataset.layer_location(layer), "filedb", row_index)
        return row_index
