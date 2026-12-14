#! python3  # noqa: E265

"""Summary sheet of the Excel workbook: the context of the inventory, the counts of
each kind of dataset, and their distributions by format, CRS and geometry type, each a
table and its chart.

The counts are made while the rows are written (SummaryCounts), and written as values,
not formulas: openpyxl doesn't compute formulas, a tool reading the workbook without
Excel would find no value.
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

# 3rd party library
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.comments import Comment
from openpyxl.drawing.line import LineProperties
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.table import Table, TableStyleInfo

# project
from dicogis.__about__ import __title__, __version__
from dicogis.utils.environment import get_gdal_version


if TYPE_CHECKING:
    from collections.abc import Sequence

    from openpyxl import Workbook
    from openpyxl.worksheet.worksheet import Worksheet

    from dicogis.models.inventory_context import InventoryContext


# ##############################################################################
# ############ Globals ############
# #################################

TABLE_STYLE = "TableStyleLight9"
# a single series: one hue, no legend, values at the end of the bars
BAR_COLOR = "257DE0"
AXIS_COLOR = "D9D9D9"
MUTED_COLOR = "666666"
# values of a distribution shown, the others summed up as "Other"
MAX_DISTRIBUTION_VALUES = 8

# size of the comment explaining a header, in points
NOTE_SIZE = (320, 120)

# sheet id -> key of the kind of dataset in the translated strings
KINDS: dict[str, str] = {
    "vector": "kind_vector",
    "raster": "kind_raster",
    "filedb": "kind_filedb",
    "cad": "kind_cad",
    "sgbd": "kind_sgbd",
}


# ##############################################################################
# ########## Classes ###############
# ##################################


@dataclass
class KindCounts:
    """Counts of a kind of dataset.

    Attributes:
        datasets: datasets: files, tables
        layers: rows written: layers of the file databases
        features: features
        size: size of the files, in bytes
        warnings: rows written with an error or a warning
    """

    datasets: int = 0
    layers: int = 0
    features: int = 0
    size: int = 0
    warnings: int = 0


@dataclass
class SummaryCounts:
    """Counts of the datasets written in the workbook, made while writing.

    Attributes:
        kinds: counts by sheet id
        formats: rows by format, None for a dataset not read
        crs: rows by CRS, as (code, name), None when unknown
        geometries: rows by geometry type
        models: rows by dataset model followed, with its version
    """

    kinds: dict[str, KindCounts] = field(default_factory=dict)
    formats: Counter = field(default_factory=Counter)
    crs: Counter = field(default_factory=Counter)
    geometries: Counter = field(default_factory=Counter)
    models: Counter = field(default_factory=Counter)

    def add_dataset(self, sheet_id: str, size: int | None) -> None:
        """Count a dataset.

        Args:
            sheet_id: id of its sheet
            size: size of its files, in bytes
        """
        counts = self.kinds.setdefault(sheet_id, KindCounts())
        counts.datasets += 1
        counts.size += size or 0

    def add_row(self, sheet_id: str, values: dict, warning: str | None) -> None:
        """Count a row written: a dataset, or a layer of a file database, which
        counts as a dataset in the distributions.

        Args:
            sheet_id: id of its sheet
            values: values of the row, keyed like the columns
            warning: message of an error or a warning
        """
        counts = self.kinds.setdefault(sheet_id, KindCounts())
        counts.layers += 1
        counts.features += values.get("num_objets") or 0
        counts.warnings += bool(warning)
        self.formats[values.get("format") or None] += 1
        code, name = values.get("codepsg"), values.get("srs")
        self.crs[(code, name) if code or name else None] += 1
        if values.get("geometrie"):
            self.geometries[values["geometrie"]] += 1
        if values.get("dataset_model_title"):
            self.models[values["dataset_model_title"]] += 1


# ##############################################################################
# ########## Functions #############
# ##################################


def note(text: str) -> Comment:
    """Comment explaining a header, shown when hovering its cell.

    Args:
        text: explanation

    Returns:
        comment to set on the cell
    """
    comment = Comment(text, __title__)
    comment.width, comment.height = NOTE_SIZE
    return comment


def _duration(seconds: float) -> str:
    """Duration, as 2.4 s or 3 min 12 s.

    Args:
        seconds: duration in seconds

    Returns:
        duration as text
    """
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes} min {seconds:02d} s"


def _top(counter: Counter, other: str) -> list[tuple]:
    """Most common values, the others summed up.

    Args:
        counter: counts by value
        other: label of the other values

    Returns:
        (value, count), most common first
    """
    items = counter.most_common()
    if len(items) > MAX_DISTRIBUTION_VALUES:
        kept = MAX_DISTRIBUTION_VALUES - 1
        items = [*items[:kept], (other, sum(count for _, count in items[kept:]))]
    return items


class SummaryWriter:
    """Write the summary sheet of a workbook."""

    def __init__(
        self,
        workbook: Workbook,
        localized_strings: dict,
        sheet_titles: dict[str, str],
        size_number_format: str,
    ) -> None:
        """Writer of the summary sheet.

        Args:
            workbook: workbook, its sheets of datasets already written
            localized_strings: translated strings
            sheet_titles: title of each sheet of datasets, by sheet id
            size_number_format: number format of the sizes
        """
        self.workbook = workbook
        self.strings = localized_strings
        self.sheet_titles = sheet_titles
        self.size_number_format = size_number_format
        self.sheet: Worksheet | None = None
        self.row = 1
        self.layer_note: str | None = None

    def text(self, key: str) -> str:
        """Translated string.

        Args:
            key: key of the string

        Returns:
            translated string, the key when missing
        """
        return self.strings.get(key, key)

    def write(
        self,
        summary: SummaryCounts,
        context: InventoryContext | None,
        options: list[str],
        reference: Sequence[tuple[str, object]] = (),
    ) -> None:
        """Write the summary sheet, first of the workbook, replacing the one written
        at a previous save (the CLI saves after the files, then after the tables).

        Args:
            summary: counts of the datasets written
            context: context of the inventory, None when unknown
            options: options of the workbook, as text (sizes, paths)
            reference: rows telling the reference of attributes used, (key of the
                label, value). Defaults to none: no reference.
        """
        title = self.text("sheet_summary")
        if title in self.workbook.sheetnames:
            self.workbook.remove(self.workbook[title])
        self.sheet = self.workbook.create_sheet(title=title, index=0)
        self.workbook.active = 0
        self.sheet.sheet_view.showGridLines = False
        for column, width in zip("ABCDEFG", (44, 18, 12, 12, 14, 14, 12), strict=True):
            self.sheet.column_dimensions[column].width = width

        self.sheet["A1"] = self.text("summary_title")
        self.sheet["A1"].font = Font(size=18, bold=True)
        self.sheet["A2"] = self.text("summary_subtitle")
        self.sheet["A2"].font = Font(color=MUTED_COLOR)
        self.row = 4

        # only where layers of file databases are counted
        self.layer_note = (
            self.text("sum_layer_note") if "filedb" in summary.kinds else None
        )
        self.write_context(context, options, reference)
        self.write_counts(summary)
        other = self.text("sum_other")
        self.write_distribution(
            "by_format",
            self.text("format"),
            [
                (value or self.text("sum_not_read"), count)
                for value, count in _top(summary.formats, other)
            ],
            "formats",
        )
        self.write_distribution(
            "by_crs",
            self.text("sum_crs"),
            [
                (
                    " ".join(filter(None, value))
                    if isinstance(value, tuple)
                    else value or self.text("sum_unknown"),
                    count,
                )
                for value, count in _top(summary.crs, other)
            ],
            "crs",
        )
        self.write_distribution(
            "by_geometry",
            self.text("geometrie"),
            _top(summary.geometries, other),
            "geometries",
        )
        self.write_distribution(
            "by_model",
            self.text("dataset_model"),
            _top(summary.models, other),
            "models",
        )

        # printing: the width of a portrait A4 page
        self.sheet.sheet_properties.pageSetUpPr.fitToPage = True
        self.sheet.page_setup.fitToWidth = 1
        self.sheet.page_setup.fitToHeight = 0
        self.sheet.page_setup.orientation = self.sheet.ORIENTATION_PORTRAIT
        self.sheet.page_setup.paperSize = self.sheet.PAPERSIZE_A4

    def heading(self, key: str, note: str | None = None) -> None:
        """Write the heading of a section.

        Args:
            key: key of its text
            note: note written beside it
        """
        self.sheet.cell(self.row, 1, self.text(key)).font = Font(size=13, bold=True)
        if note:
            self.sheet.cell(self.row, 2, note).font = Font(
                color=MUTED_COLOR, italic=True
            )
        self.row += 1

    def add_table(self, name: str, ref: str) -> None:
        """Make a range an Excel table.

        Args:
            name: name of the table, unique in the workbook
            ref: range, headers included
        """
        table = Table(displayName=f"{__title__}_summary_{name}", ref=ref)
        table.tableStyleInfo = TableStyleInfo(name=TABLE_STYLE, showRowStripes=True)
        self.sheet.add_table(table)

    def write_context(
        self,
        context: InventoryContext | None,
        options: list[str],
        reference: Sequence[tuple[str, object]] = (),
    ) -> None:
        """Write how and when the inventory was made.

        Args:
            context: context of the inventory, None when unknown
            options: options of the workbook, as text (sizes, paths)
            reference: rows telling the reference of attributes used
        """
        # the duration from the exact time: without its microseconds, the end of a
        # run under a second came before its start
        end = datetime.now()
        now = end.replace(microsecond=0)
        rows: list[tuple[str, object]] = [
            (
                "ctx_generated_by",
                f"{__title__} {__version__}"
                + (f" ({context.interface})" if context else "")
                + f", GDAL {get_gdal_version()}",
            ),
            ("ctx_generated_on", now),
        ]
        if context:
            options = [
                *options,
                self.text("ctx_quick_fail" if context.opt_quick_fail else "ctx_go_on"),
            ]
            rows += [
                ("ctx_duration", _duration((end - context.started_at).total_seconds())),
                ("ctx_folder", str(context.input_folder or "")),
                ("ctx_pg_services", ", ".join(context.pg_services)),
                ("ctx_excluded_schemas", ", ".join(context.pg_excluded_schemas)),
                (
                    "ctx_formats",
                    ", ".join(context.formats)
                    if context.formats
                    else self.text("ctx_all"),
                ),
                ("ctx_language", context.language or ""),
            ]
        rows += list(reference)
        rows.append(("ctx_options", "; ".join(options)))

        self.heading("summary_context")
        for key, value in rows:
            if value in (None, ""):
                continue
            self.sheet.cell(self.row, 1, self.text(key)).font = Font(color=MUTED_COLOR)
            cell = self.sheet.cell(self.row, 2, value)
            if isinstance(value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm"
                cell.alignment = Alignment(horizontal="left")
            self.row += 1
        self.row += 1

    def write_counts(self, summary: SummaryCounts) -> None:
        """Write the counts of each kind of dataset, linked to its sheet, and their
        totals.

        Args:
            summary: counts of the datasets written
        """
        self.heading("summary_datasets")
        headers = (
            "sum_kind",
            "sum_sheet",
            "sum_datasets",
            "sum_layers",
            "sum_features",
            "sum_size",
            "sum_warnings",
        )
        first = self.row
        for column, key in enumerate(headers, start=1):
            cell = self.sheet.cell(self.row, column, self.text(key))
            if text := self.strings.get(f"{key}_note"):
                cell.comment = note(text)

        rows_values = []
        for sheet_id, kind_key in KINDS.items():
            if sheet_id not in summary.kinds:
                continue
            counts = summary.kinds[sheet_id]
            self.row += 1
            self.sheet.cell(self.row, 1, self.text(kind_key))
            link = self.sheet.cell(self.row, 2, self.sheet_titles[sheet_id])
            link.hyperlink = Hyperlink(
                ref=link.coordinate, location=f"'{self.sheet_titles[sheet_id]}'!A1"
            )
            link.style = "Hyperlink"
            values = (
                counts.datasets,
                counts.layers if sheet_id == "filedb" else None,
                # rasters have no features, tables no files
                counts.features if sheet_id != "raster" else None,
                counts.size if sheet_id != "sgbd" else None,
                counts.warnings or None,
            )
            rows_values.append(values)
            for column, value in enumerate(values, start=3):
                cell = self.sheet.cell(self.row, column, value)
                cell.number_format = self.size_number_format if column == 6 else "#,##0"
        # a table needs a row besides its headers
        self.add_table("datasets", f"A{first}:G{max(self.row, first + 1)}")
        # wide enough for the translated headers, with their filter button, and the
        # titles of the sheets
        for column in range(2, len(headers) + 1):
            texts = [
                value
                for row in range(first, self.row + 1)
                if isinstance(value := self.sheet.cell(row, column).value, str)
            ]
            dimension = self.sheet.column_dimensions[get_column_letter(column)]
            dimension.width = max(dimension.width, *(len(text) + 4 for text in texts))

        self.row += 1
        self.sheet.cell(self.row, 1, self.text("sum_total")).font = Font(bold=True)
        # a total where a row has a value: rasters have no features, tables no size
        totals = [
            sum(value for value in column if value) if any(column) else None
            for column in zip(*rows_values, strict=True)
        ]
        for column, value in enumerate(totals, start=3):
            cell = self.sheet.cell(self.row, column, value)
            cell.font = Font(bold=True)
            cell.number_format = self.size_number_format if column == 6 else "#,##0"
        self.row += 2

    def write_distribution(
        self, heading_key: str, label: str, items: list[tuple], name: str
    ) -> None:
        """Write a distribution: a table and its bar chart, beside it.

        Args:
            heading_key: key of the heading
            label: header of the values
            items: (value, count), most common first
            name: name of its table
        """
        if not items:
            return
        self.heading(heading_key, note=self.layer_note)
        first = self.row
        self.sheet.cell(first, 1, label)
        self.sheet.cell(first, 2, self.text("sum_datasets"))
        for offset, (value, count) in enumerate(items, start=1):
            self.sheet.cell(first + offset, 1, str(value))
            self.sheet.cell(first + offset, 2, count).number_format = "#,##0"
        last = first + len(items)
        self.add_table(name, f"A{first}:B{last}")

        chart = BarChart()
        chart.type = "bar"
        chart.legend = None
        chart.add_data(
            Reference(self.sheet, min_col=2, min_row=first, max_row=last),
            titles_from_data=True,
        )
        chart.set_categories(
            Reference(self.sheet, min_col=1, min_row=first + 1, max_row=last)
        )
        # the most common on top, no value axis: the values are at the bars' end
        chart.x_axis.scaling.orientation = "maxMin"
        chart.x_axis.delete = False
        chart.y_axis.delete = True
        chart.y_axis.majorGridlines = None
        chart.x_axis.graphicalProperties = GraphicalProperties(
            ln=LineProperties(solidFill=AXIS_COLOR)
        )
        chart.gapWidth = 60
        series = chart.series[0]
        series.graphicalProperties = GraphicalProperties(
            solidFill=BAR_COLOR, ln=LineProperties(noFill=True)
        )
        series.dLbls = DataLabelList()
        series.dLbls.showVal = True
        series.dLbls.position = "outEnd"
        for attribute in ("showSerName", "showCatName", "showLegendKey", "showPercent"):
            setattr(series.dLbls, attribute, False)
        # in cm: a bar per value, at least the height of the table
        chart.height = max(4.0, 0.75 * len(items) + 1.2)
        chart.width = 14
        self.sheet.add_chart(chart, f"C{first}")

        # below the table and the chart (a row is about 0.5 cm high)
        self.row = max(last, first + int(chart.height / 0.5)) + 2
