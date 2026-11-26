import sqlglot
from sqlglot import exp

from atlas.models import SchemaInfo


class PolicyError(ValueError):
    pass


def validate_sql(sql: str, schema: SchemaInfo) -> None:
    try:
        statements = sqlglot.parse(sql, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise PolicyError("SQL no analizable") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise PolicyError("Solo se admite un SELECT")
    tree = statements[0]
    if (tree.find(exp.With) or tree.find(exp.Subquery) or tree.find(exp.Union)
            or tree.find(exp.Into) or tree.args.get("locks")
            or len(list(tree.find_all(exp.Select))) != 1):
        raise PolicyError("Construcción SQL no admitida")
    allowed = {table.name: {col.name for col in table.columns} for table in schema.tables}
    used_tables = set()
    for table in tree.find_all(exp.Table):
        if table.name not in allowed or table.db not in (None, schema.schema_name):
            raise PolicyError("Tabla no autorizada")
        used_tables.add(table.name)
    if not used_tables:
        raise PolicyError("Consulta sin tabla")
    aliases = {alias.alias for alias in tree.expressions if isinstance(alias, exp.Alias)}
    for column in tree.find_all(exp.Column):
        if not column.table and column.name in aliases and column.find_ancestor(exp.Order):
            continue
        if not column.table or column.table not in used_tables or column.name not in allowed[column.table]:
            raise PolicyError("Columna no autorizada")
    for function in tree.find_all(exp.Func):
        if not isinstance(function, (exp.Count, exp.Sum, exp.Avg, exp.Cast)):
            raise PolicyError("Función no autorizada")
