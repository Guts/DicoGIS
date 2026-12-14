# Local database

DicoGIS keeps its own state from one run to the next in a SQLite file, `dicogis.sqlite` in the data folder (see [where DicoGIS keeps its files](../usage/settings.md#where-dicogis-keeps-its-files)), or `DICOGIS_DATABASE_PATH`. For now, it holds the [tracking of the datasets](../usage/settings.md#tracking-of-the-datasets-experimental) only. The reference of recurring attributes is not in it.

The schema is created and upgraded by the scripts of `MIGRATIONS` (`dicogis/storage/migrations.py`), the version reached being kept by `PRAGMA user_version`. A released script never changes: a change of schema is a new script appended. Tables are prefixed by the feature owning them (`tracking_`). A database upgraded by a more recent DicoGIS is left aside (`DatabaseTooRecentError`).

The model below is generated from the migrations when the documentation is built (`docs/database_model.py`), the descriptions being the SQL comments of the columns.

```{include} _database_model.md
```
