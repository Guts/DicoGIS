#! python3  # noqa: E265

"""Model of the local database (development/database.md), generated from its
migrations so that it follows them: a Mermaid entity-relationship diagram, then a
table per table, the description of a column being the SQL comment written above it
in the migration.
"""

# ############################################################################
# ########## Libraries #############
# ##################################

# standard
import re
import sqlite3

# project
from dicogis.storage.migrations import MIGRATIONS, apply_migrations


# ############################################################################
# ########## Functions #############
# ##################################


def column_comments(sql: str, columns: list[str]) -> dict[str, str]:
    """Read the comments written above the columns of a CREATE TABLE statement.

    Args:
        sql: statement, as kept by SQLite (comments included)
        columns: names of the columns of the table

    Returns:
        column name -> comment, for the columns having one
    """
    comments: dict[str, str] = {}
    pending: list[str] = []
    for line in sql.splitlines():
        line = line.strip().lstrip(",").strip()
        if line.startswith("--"):
            pending.append(line.removeprefix("--").strip())
            continue
        name = line.split(" ", 1)[0]
        if name in columns and pending:
            comments[name] = " ".join(pending)
        pending = []
    return comments


def column_values(sql: str) -> dict[str, list[str]]:
    """Read the values allowed by the `CHECK (column IN (...))` constraints of a
    CREATE TABLE statement.

    Args:
        sql: statement, as kept by SQLite

    Returns:
        column name -> values allowed
    """
    return {
        match["column"]: re.findall(r"'([^']*)'", match["values"])
        for match in re.finditer(
            r"\b(?P<column>\w+)\s[^,]*?CHECK\s*\(\s*(?P=column)\s+IN\s*"
            r"\((?P<values>[^)]*)\)",
            sql,
        )
    }


def database_model() -> str:
    """Describe the schema reached by the migrations.

    Returns:
        Markdown: Mermaid diagram, then a table per table
    """
    connection = sqlite3.connect(":memory:")
    version = apply_migrations(connection, MIGRATIONS)
    tables = connection.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY name"
    ).fetchall()

    diagram = ["```{mermaid}", "erDiagram"]
    sections = []
    for table, sql in tables:
        # cid, name, type, notnull, default, pk
        columns = connection.execute(f"PRAGMA table_info({table})").fetchall()
        # id, seq, table, from, to...
        foreign_keys = {
            key[3]: key[2]
            for key in connection.execute(f"PRAGMA foreign_key_list({table})")
        }
        comments = column_comments(sql, [column[1] for column in columns])
        values = column_values(sql)

        diagram.append(f"    {table} {{")
        rows = [
            "| Column | Type | Constraints | Description |",
            "| :----- | :--- | :---------- | :---------- |",
        ]
        for _, name, sql_type, not_null, default, primary_key in columns:
            keys = ", ".join(
                key
                for key, applies in (("PK", primary_key), ("FK", name in foreign_keys))
                if applies
            )
            diagram.append(f"        {sql_type} {name} {keys}".rstrip())
            constraints = []
            if primary_key:
                constraints.append("primary key")
            if not_null and not primary_key:
                constraints.append("not null")
            if default is not None:
                constraints.append(f"default `{default}`")
            if name in values:
                constraints.append(
                    "one of " + ", ".join(f"`{value}`" for value in values[name])
                )
            if name in foreign_keys:
                constraints.append(f"→ `{foreign_keys[name]}`")
            rows.append(
                f"| `{name}` | `{sql_type}` | {', '.join(constraints)} "
                f"| {comments.get(name, '')} |"
            )
        diagram.append("    }")
        sections.append(f"## `{table}`\n\n" + "\n".join(rows))

        for name, target in foreign_keys.items():
            optional = not next(column[3] for column in columns if column[1] == name)
            cardinality = "|o" if optional else "||"
            diagram.append(f'    {target} {cardinality}--o{{ {table} : "{name}"')

    diagram.append("```")
    connection.close()
    return (
        f"Schema version {version} (`PRAGMA user_version`).\n\n"
        + "\n".join(diagram)
        + "\n\n"
        + "\n\n".join(sections)
        + "\n"
    )
