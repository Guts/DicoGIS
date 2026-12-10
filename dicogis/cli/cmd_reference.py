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
from dicogis.reference.catalog import ContextMode, ReferenceCatalog
from dicogis.reference.loader import (
    ReferenceSettings,
    ReferenceSourceError,
    load_reference,
)
from dicogis.reference.policy import ContextPolicy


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
    """Show the reference: its version, the locales read, their attributes and models.

    Args:
        source: where the reference is
        locales: locales to read
        language: language giving the default locales
    """
    catalog = _load(source, locales, language)
    console_out.print(
        f"{catalog.name} {catalog.version} (format {catalog.format_version}), "
        f"read from {catalog.source}\n"
        f"Locales: {', '.join(catalog.locales) or 'none'}"
    )
    table = Table("Id", "Name", "Title", "Aliases", "Context")
    for attribute in catalog.attributes:
        table.add_row(
            attribute.id or f"{attribute.locale}/{attribute.schema}",
            attribute.name,
            attribute.title,
            ", ".join(attribute.aliases),
            attribute.context.describe() if attribute.context else "",
        )
    console_out.print(table)
    if catalog.models:
        models = Table("Id", "Title", "Schema", "Versions")
        for model in catalog.models:
            models.add_row(
                model.id,
                model.title,
                model.schema.name or model.schema.url,
                ", ".join(model.schema.versions),
            )
        console_out.print(models)


@reference_cli.command()
def lookup(
    field_name: Annotated[str, typer.Argument(help="Name of a field, e.g. INSEE_COM.")],
    table: Annotated[
        str | None,
        typer.Option(
            "--table", help="Name of the table or layer holding the field, if any."
        ),
    ] = None,
    with_fields: Annotated[
        str | None,
        typer.Option(
            "--with-fields",
            help="Other fields of the dataset, separated by ',' (e.g. "
            "'section,prefixe').",
        ),
    ] = None,
    context_mode: Annotated[
        ContextMode | None,
        typer.Option(
            "--context-mode",
            envvar="DICOGIS_REFERENCE_CONTEXT_MODE",
            help="Use an attribute whose context isn't met: never (strict) or when "
            "it's the only one of its name (lenient). Rules by attribute of "
            "DICOGIS_REFERENCE_CONTEXT_RULES apply too.",
        ),
    ] = None,
    source: SourceOption = None,
    locales: LocalesOption = None,
    language: LanguageOption = None,
) -> None:
    """Tell which attribute of the reference describes a field, if any.

    Args:
        field_name: name of the field
        table: name of the table or layer holding the field
        with_fields: other fields of the dataset, separated by ','
        context_mode: use of an attribute whose context isn't met
        source: where the reference is
        locales: locales to read
        language: language giving the default locales

    Raises:
        typer.Exit: with code 1 if no attribute describes the field
    """
    policy = ContextPolicy.from_environment(
        mode=context_mode.value if context_mode else None
    )
    attribute = _load(source, locales, language).lookup(
        field_name,
        table_name=table,
        field_names=[name for name in (with_fields or "").split(",") if name.strip()],
        mode=policy.mode,
        attribute_modes=policy.attribute_modes,
    )
    if attribute is None:
        console_err.print(f"No attribute of the reference describes '{field_name}'.")
        raise typer.Exit(code=1)

    console_out.print(
        f"[bold]{attribute.name}[/bold] ({attribute.locale}/{attribute.schema}): "
        f"{attribute.title}"
    )
    console_out.print(attribute.description, markup=False)
    details = {
        "Id": attribute.id,
        "Context": attribute.context.describe() if attribute.context else None,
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


@reference_cli.command()
def match(
    field_names: Annotated[
        str,
        typer.Argument(
            help="Fields of the dataset, separated by ',' (e.g. 'site_id,site_nom')."
        ),
    ],
    table: Annotated[
        str | None,
        typer.Option("--table", help="Name of the table or layer, if any."),
    ] = None,
    context_mode: Annotated[
        ContextMode | None,
        typer.Option(
            "--context-mode",
            envvar="DICOGIS_REFERENCE_CONTEXT_MODE",
            help="Recognize a dataset holding less than the share of the fields of "
            "the schema: never (strict) or when the criteria of the model are met "
            "(lenient). Rules by model of DICOGIS_REFERENCE_CONTEXT_RULES apply too.",
        ),
    ] = None,
    source: SourceOption = None,
    locales: LocalesOption = None,
    language: LanguageOption = None,
) -> None:
    """Tell which dataset model of the reference a dataset follows, if any.

    The schemas of the models whose criteria are met are downloaded, and cached.

    Args:
        field_names: fields of the dataset, separated by ','
        table: name of the table or layer
        context_mode: whether the share of the fields of the schema is required
        source: where the reference is
        locales: locales to read
        language: language giving the default locales

    Raises:
        typer.Exit: with code 1 if the dataset follows no model
    """
    policy = ContextPolicy.from_environment(
        mode=context_mode.value if context_mode else None
    )
    found = _load(source, locales, language).match_model(
        [name for name in field_names.split(",") if name.strip()],
        table_name=table,
        mode=policy.mode,
        model_modes=policy.model_modes,
    )
    if found is None:
        console_err.print("The dataset follows no dataset model of the reference.")
        raise typer.Exit(code=1)

    model = found.model
    console_out.print(f"[bold]{model.id}[/bold]: {model.title}")
    details = {
        "Schema": " ".join(filter(None, (model.schema.name, found.version))),
        "Catalog": model.schema.catalog,
        "URL": found.url,
        "Share of its fields": f"{found.share:.0%}",
        "Described fields": ", ".join(found.fields),
        "Missing fields": ", ".join(found.missing),
        "Part of": ", ".join(package.id for package in found.packages),
    }
    for label, value in details.items():
        if value:
            console_out.print(f"{label}: {value}", markup=False)
