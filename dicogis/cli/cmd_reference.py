#! python3  # noqa: E265

"""Commands reading the reference of recurring attributes."""

# ############################################################################
# ########## Libraries #############
# ##################################

# standard lib
import logging
from locale import getlocale
from typing import Annotated

# 3rd party
import typer
from rich.console import Console
from rich.table import Table

# project
from dicogis.constants import AvailableLocales
from dicogis.reference.catalog import ReferenceCatalog
from dicogis.reference.loader import (
    ReferenceSettings,
    ReferenceSourceError,
    load_reference,
)


# ############################################################################
# ########## Globals ###############
# ##################################

console_out = Console()
console_err = Console(stderr=True)
logger = logging.getLogger(__name__)

reference_cli = typer.Typer(
    help="Read the reference of recurring attributes (geo-metadata-reference-db).",
    no_args_is_help=True,
)

SourceOption = Annotated[
    str | None,
    typer.Option(
        "--source",
        envvar="DICOGIS_REFERENCE_SOURCE",
        help="Folder holding index.json, path of index.json or its URL.",
    ),
]
LocalesOption = Annotated[
    str | None,
    typer.Option(
        "--locales",
        envvar="DICOGIS_REFERENCE_LOCALES",
        help="Locales to read, in order, separated by ';' (e.g. 'fr-FR;fr'). "
        "Defaults to the ones of the language.",
    ),
]
LanguageOption = Annotated[
    AvailableLocales | None,
    typer.Option(
        "--language",
        envvar="DICOGIS_DEFAULT_LANGUAGE",
        help="Language giving the default locales. If not set, the current default "
        "locale is used.",
    ),
]


# ############################################################################
# ########## Functions #############
# ##################################


def _load(
    source: str | None, locales: str | None, language: AvailableLocales | None
) -> ReferenceCatalog:
    """Read the reference, or end the command with an error.

    Args:
        source: where the reference is
        locales: locales to read
        language: language giving the default locales

    Raises:
        typer.Exit: if no source is set or the reference can't be read

    Returns:
        the reference
    """
    settings = ReferenceSettings.from_environment(
        language=language.value if language else getlocale(),
        source=source,
        locales=locales,
        enabled=True,
    )
    if settings is None:
        console_err.print(
            "No reference: set --source or the DICOGIS_REFERENCE_SOURCE environment "
            "variable."
        )
        raise typer.Exit(code=1)
    try:
        return load_reference(settings)
    except ReferenceSourceError as err:
        console_err.print(f"The reference can't be read: {err}")
        raise typer.Exit(code=1) from err


@reference_cli.command()
def show(
    source: SourceOption = None,
    locales: LocalesOption = None,
    language: LanguageOption = None,
) -> None:
    """Show the reference: its version, the locales read and their attributes.

    Args:
        source: where the reference is
        locales: locales to read
        language: language giving the default locales
    """
    catalog = _load(source, locales, language)
    console_out.print(
        f"{catalog.name} {catalog.version}, read from {catalog.source}\n"
        f"Locales: {', '.join(catalog.locales) or 'none'}"
    )
    table = Table("Name", "Locale", "Schema", "Title", "Aliases")
    for attribute in catalog.attributes:
        table.add_row(
            attribute.name,
            attribute.locale,
            attribute.schema,
            attribute.title,
            ", ".join(attribute.aliases),
        )
    console_out.print(table)


@reference_cli.command()
def lookup(
    field_name: Annotated[str, typer.Argument(help="Name of a field, e.g. INSEE_COM.")],
    source: SourceOption = None,
    locales: LocalesOption = None,
    language: LanguageOption = None,
) -> None:
    """Tell which attribute of the reference describes a field, if any.

    Args:
        field_name: name of the field
        source: where the reference is
        locales: locales to read
        language: language giving the default locales

    Raises:
        typer.Exit: with code 1 if no attribute describes the field
    """
    attribute = _load(source, locales, language).lookup(field_name)
    if attribute is None:
        console_err.print(f"No attribute of the reference describes '{field_name}'.")
        raise typer.Exit(code=1)

    console_out.print(
        f"[bold]{attribute.name}[/bold] ({attribute.locale}/{attribute.schema}): "
        f"{attribute.title}"
    )
    console_out.print(attribute.description, markup=False)
    details = {
        "Type": attribute.data_type,
        "Pattern": attribute.pattern,
        "Unit": attribute.unit,
        "Aliases": ", ".join(attribute.aliases),
        "Keywords": ", ".join(attribute.keywords),
        "Source": attribute.source,
    }
    for label, value in details.items():
        if value:
            console_out.print(f"{label}: {value}", markup=False)
