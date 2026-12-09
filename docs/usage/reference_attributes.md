# Reference of recurring attributes

Many datasets share the same attributes: an INSEE code of a commune, a SIREN number, a cadastral parcel identifier… DicoGIS can read a reference describing them once (title, description, type, unit, source, aliases), kept apart from DicoGIS so that other tools can use it too.

For now, the command line shows the reference and tells which attribute describes a field. Using it to complete the records of an inventory comes next.

## Format of the reference

The reference is a folder (or the URL of a folder) holding an `index.json` file, which lists the schemas per locale:

```json
{
  "name": "geo-metadata-reference-db",
  "version": "0.1.0",
  "locales": {
    "fr": ["schemas/fr/commun.json"],
    "fr-FR": ["schemas/fr-FR/administratif.json", "schemas/fr-FR/cadastre.json"]
  }
}
```

Each schema is a [Frictionless Table Schema](https://specs.frictionlessdata.io/table-schema/), as on [schema.data.gouv.fr](https://schema.data.gouv.fr), whose fields describe the recurring attributes. Besides `name`, `title`, `description`, `type` and `constraints.pattern`, DicoGIS reads the `aliases`, `unit`, `source` and `keywords` properties. A field without `name` or `description` is skipped, with a warning.

## Finding the attribute of a field

A field matches an attribute when their names, or the name of the field and one of the aliases of the attribute, are the same once normalized: accents removed, case ignored, any character other than a letter or a digit turned into `_`. So `Code INSEE`, `code_insee` and `CODE-INSEE` all match `CODE_INSEE`.

Locales are read in their order, the first describing a field wins: with `fr-BE;fr`, a Belgian definition comes before the common French one. Locales not asked for are never read. Without locales, they follow the language of DicoGIS: `fr-FR;fr` in French, `en-GB;en` in English, `es-ES;es` in Spanish.

## Reading from a URL

A reference given by its URL is read through the same network stack as the publication (that of QGIS inside QGIS) and kept in a cache, in the `reference` folder of the settings folder (`%APPDATA%\DicoGIS` on Windows, `~/.dicogis` elsewhere), for `DICOGIS_REFERENCE_CACHE_HOURS` hours. When the network fails, DicoGIS uses the cache, even out of date, and says so in the log.

## Command line

```sh
# the attributes of the reference, in the locales read
dicogis-cli reference show --source ./geo-metadata-reference-db

# the attribute describing a field, exit code 1 if none
dicogis-cli reference lookup "Code INSEE" --source ./geo-metadata-reference-db --locales "fr-FR;fr"
```

See [the command-line reference](./cli.md) for every option and [settings](./settings.md#reference-of-recurring-attributes) for the environment variables.
