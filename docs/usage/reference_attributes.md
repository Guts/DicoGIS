# Reference of recurring attributes

Many datasets share the same attributes: an INSEE code of a commune, a SIREN number, a cadastral parcel identifier… DicoGIS can read a reference describing them once (title, description, type, unit, source, aliases), kept apart from DicoGIS so that other tools can use it too.

The reference also holds dataset models: schemas published elsewhere, such as the CNIG standards on schema.data.gouv.fr, with how to recognize a dataset following one.

When a reference is set, each inventory uses it to describe the fields of the vector datasets and tell the dataset model they follow (see [Enriching the inventories](#enriching-the-inventories)). The command line also shows the reference, tells which attribute describes a field and which model a dataset follows.

## Format of the reference

The reference is a folder (or the URL of a folder) holding an `index.json` file, which lists the schemas and the files of dataset models per locale:

```json
{
  "name": "geo-metadata-reference-db",
  "version": "2026.12.0",
  "format_version": "0.4.0",
  "locales": {
    "fr": ["schemas/fr/commun.json"],
    "fr-FR": ["schemas/fr-FR/administratif.json", "schemas/fr-FR/cadastre.json"]
  },
  "models": {
    "fr-FR": ["models/fr-FR/cnig.json"]
  }
}
```

Each schema is a [Frictionless Table Schema](https://specs.frictionlessdata.io/table-schema/), as on [schema.data.gouv.fr](https://schema.data.gouv.fr), whose fields describe the recurring attributes. Besides `name`, `title`, `description`, `type` and `constraints.pattern`, DicoGIS reads the `id`, `aliases`, `unit`, `source`, `keywords` and `context` properties. A field without `name` or `description` is skipped, with a warning.

The `id` of an attribute, such as `fr-FR/cadastre/numero-parcelle`, identifies it for good: two attributes may share a name, never an identifier.

`version` is the release of the data (CalVer: year, month, release), `format_version` the version of the format. DicoGIS reads the references of format `0.4` and before (dataset models came with `0.4`); up to `0.2.0`, the index had only `version`, which was the format's. A more recent format (`0.5.0`, `1.0.0`) may describe attributes in a way DicoGIS would misread: it's refused, with a warning telling to update DicoGIS, and DicoGIS goes on as without a reference. New data in the same format (`2027.01.0`) is always read.

## Finding the attribute of a field

A field matches an attribute when their names, or the name of the field and one of the aliases of the attribute, are the same once normalized: accents removed, case ignored, any character other than a letter or a digit turned into `_`. So `Code INSEE`, `code_insee` and `CODE-INSEE` all match `CODE_INSEE`.

Some names mean different things from a dataset to another: `NUMERO` is the number of an address in an address table, the number of a parcel in a cadastral one. The reference then describes the same name several times, each with a context: the table or layer (`tables`, whole words of its name: `pci_parcelle_33` holds `parcelle`) and the other fields of the dataset (`fields_all`, all of them; `fields_any`, one of them at least). In a locale:

1. among the attributes having the field's name or alias, the ones whose context is met are kept, the most precise winning (each of `tables`, each name of `fields_all` and `fields_any` counting as one criterion); a tie describes nothing, and the candidates are written to the log so that the reference can be completed;
2. otherwise, the attribute of that name without context applies, if any;
3. otherwise, the next locale is looked in.

Locales are read in their order, the first describing a field wins: with `fr-BE;fr`, a Belgian definition comes before the common French one. Locales not asked for are never read. Without locales, they follow the language of DicoGIS: `fr-FR;fr` in French, `en-GB;en` in English, `es-ES;es` in Spanish.

## Using an attribute whose context isn't met

The reference only describes contexts: whether an attribute whose context isn't met still describes a field is up to you, with two modes:

| Mode | Attribute whose context isn't met | Several attributes of that name, no context met |
| :--- | :-------------------------------- | :---------------------------------------------- |
| `strict` (default) | never applied | no description |
| `lenient` | applied if it's the only one of its name in the locale | no description |

In both modes, a met context wins, and a real ambiguity describes nothing. The mode is set at three levels, the most precise winning:

1. in general: `DICOGIS_REFERENCE_CONTEXT_MODE=strict` or `lenient`;
2. by dataset: rules `pattern=mode` of `DICOGIS_REFERENCE_CONTEXT_RULES`, the pattern (as in `fnmatch`, case ignored, `/` or `\` alike) applying to the path of the file or to `service/schema.table` for PostGIS, the first matching rule winning;
3. by attribute: rules `attribute:<id>=mode` of the same variable.

```sh
DICOGIS_REFERENCE_CONTEXT_RULES="*/bdtopo/*=lenient;*/cadastre/*=strict;attribute:fr-FR/bati/hauteur=strict"
```

An invalid rule or mode is ignored, with a warning in the log.

## Recognizing a dataset following a schema

A dataset model points to a published schema (Table Schema) and tells how to recognize a dataset following it: criteria on its table and fields, as for a context, then the share of the fields of the schema it holds, `min_share` (`0.8` by default, or `DICOGIS_REFERENCE_MIN_SHARE` when the model gives none). Names are compared once normalized, the aliases of the model included (names cut by a Shapefile, for instance), and the fields standing for the geometry (`geometry`) are not counted, a GIS format holding it apart.

The schema of a model is downloaded only when its criteria are met, one file per version listed, and kept in the `reference/schemas` folder of the cache. A dataset follows a model when the share is reached for one of its versions: the version holding the most fields of the dataset, the most recent on a tie. When several models are met, the one holding the most fields of the dataset wins; a tie recognizes nothing, and the candidates are written to the log. A schema that can't be read (no network, no cache) is skipped, with a warning.

A recognized dataset gets the descriptions of its fields from the schema, the name and version of the schema, the fields of the schema it lacks, and the data packages (`datapackage`) the model is a part of: a GeoPackage whose layers follow the tables of the CNIG standard on economic sites is attached to that standard.

The modes of the contexts apply to the models too: `strict` requires the share, `lenient` only the criteria of the model, and rules `model:<id>=mode` of `DICOGIS_REFERENCE_CONTEXT_RULES` set the mode of one model:

```sh
DICOGIS_REFERENCE_CONTEXT_RULES="model:fr-FR/cnig/friches=lenient"
```

Recognizing a dataset is a presumption on the names of its fields: DicoGIS doesn't check the values. [Validata](https://validata.fr) validates a file against its schema.

## Enriching the inventories

With a reference set (`DICOGIS_REFERENCE_SOURCE`, `--reference-source` of `dicogis-cli inventory`, or the `Recurring attributes` setting of the GUI), each vector dataset read, file, layer of a file database or PostGIS table, is described before it's written, whatever the output format and the interface (command line, GUI, QGIS plugin):

- a dataset following a dataset model gets the descriptions of its fields from the schema of the model, and the model itself (title, version, link to the schema, share of its fields);
- its other fields get the attribute of the reference describing them, if any, with the contexts and modes above, the location of the dataset being its path (or `service/schema.table` for PostGIS).

In the GUI, under the output settings of the main window, an indicator tells whether the recurring attributes are used: enabled, disabled (no reference set, or turned off in the settings), or reference unreadable at the last run, its tooltip telling why. A reference that can't be read never stops an inventory: it's run without it. Clicking the indicator opens the settings.

A description read in the dataset (alias, comment of a column) is never replaced: the one of the reference is kept apart, and only shown in the table of the fields of the Markdown description (uData, ISO 19139) for a field that has none. The signature and the identifier of a dataset don't depend on the reference: enriching an inventory doesn't make a published dataset look changed.

In the ISO 19139 records, the dataset models followed and the keywords of the attributes describing the fields (`commune`, `COG` for an INSEE code) are added to the keywords, and each model followed makes a conformity report (`DQ_DomainConsistency`): the schema, its version and URL as specification, the share of its fields found as explanation, and a result declared unknown (`pass` with `gco:nilReason="unknown"`) since the values aren't checked. When completing a record already in GeoNetwork, it's only added if the record has no quality section.

In the uData flavor of the JSON export, the same keywords are added to the tags, and the dataset model followed goes into the extras: `dicogis_schema_id` (identifier in the reference), `dicogis_schema_version`, `dicogis_schema_url` and `dicogis_schema_share` (share of its fields found, 0 to 1). A file database whose layers follow several models gets the one whose fields are the most present.

A reference that can't be read (unreachable URL with no cache, format more recent than DicoGIS) is left aside with a warning: the inventory goes on without it. `--no-reference` (`DICOGIS_REFERENCE_ENABLED=false`), or the `Recurring attributes` group unchecked in the settings of the GUI, disables it while keeping its source.

## Reading from a URL

A reference given by its URL is read through the same network stack as the publication (that of QGIS inside QGIS) and kept in a cache, in the `reference` folder of the [cache folder](./settings.md) (`%LOCALAPPDATA%\DicoGIS\Cache` on Windows, `~/Library/Caches/DicoGIS` on macOS, `~/.cache/dicogis` on Linux, or `DICOGIS_CACHE_DIR`), for `DICOGIS_REFERENCE_CACHE_HOURS` hours. When the network fails, DicoGIS uses the cache, even out of date, and says so in the log.

## Command line

```sh
# the attributes of the reference, in the locales read
dicogis-cli reference show --source ./geo-metadata-reference-db

# the attribute describing a field, exit code 1 if none
dicogis-cli reference lookup "Code INSEE" --source ./geo-metadata-reference-db --locales "fr-FR;fr"

# the same, in the context of a dataset: its table and other fields
dicogis-cli reference lookup NUMERO --table parcelle --with-fields "section,prefixe" --source ./geo-metadata-reference-db

# the dataset model a dataset follows, given its fields, exit code 1 if none
dicogis-cli reference match "site_id,site_nom,site_identif_date,comm_insee,..." --source ./geo-metadata-reference-db
```

See [the command-line reference](./cli.md) for every option and [settings](./settings.md#reference-of-recurring-attributes) for the environment variables.
