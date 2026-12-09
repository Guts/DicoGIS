#! python3  # noqa: E265

"""Model of the context of an inventory: what was analyzed, how, and when. Written in
the summary of the Excel workbook."""

# ############################################################################
# ######### Libraries #############
# #################################

# Standard library
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


# ############################################################################
# ######### Classes #############
# ###############################
@dataclass
class InventoryContext:
    """Context of an inventory, given by the command line or the graphical interface.

    Attributes:
        interface: program run, e.g. dicogis-cli
        input_folder: folder analyzed, None for databases only
        formats: formats analyzed, None for all of them
        pg_services: PostgreSQL connection services analyzed
        pg_excluded_schemas: schemas left out of the databases
        language: language of the output
        opt_quick_fail: stop at the first error, rather than recording it
        opt_tracking: datasets tracked from one inventory to the next
            (experimental)
        started_at: start of the inventory, to tell its duration
    """

    interface: str
    input_folder: Path | None = None
    formats: list[str] | None = None
    pg_services: list[str] = field(default_factory=list)
    pg_excluded_schemas: list[str] = field(default_factory=list)
    language: str | None = None
    opt_quick_fail: bool = False
    opt_tracking: bool = False
    started_at: datetime = field(default_factory=datetime.now)
