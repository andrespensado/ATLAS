from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import MetaData, Table, and_, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.sql import Select
from sqlalchemy.sql.sqltypes import Date, DateTime, Integer, Numeric, String, Text

from atlas.config import Settings
from atlas.models import QueryPlan, SchemaInfo
from atlas.sql_policy import PolicyError


def _value_for_column(value, column):
    if value is None or isinstance(value, (dict, list, bool)):
        raise PolicyError("Valor de filtro inválido")
    kind = column.type
    if isinstance(kind, (Integer, Numeric)):
        if not isinstance(value, (int, float)):
            raise PolicyError("Se esperaba un número")
        if isinstance(kind, Integer):
            if isinstance(value, float) and not value.is_integer():
                raise PolicyError("Se esperaba un entero")
            return int(value)
        return Decimal(str(value))
    if isinstance(kind, DateTime):
        if not isinstance(value, str):
            raise PolicyError("Se esperaba una fecha/hora")
        try:
            return datetime.fromisoformat(value)
        except ValueError as exc:
            raise PolicyError("Fecha/hora inválida") from exc
    if isinstance(kind, Date):
        if not isinstance(value, str):
            raise PolicyError("Se esperaba una fecha")
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise PolicyError("Fecha inválida") from exc
    if isinstance(kind, (String, Text)) and isinstance(value, str) and len(value) <= 500:
        return value
    raise PolicyError("Tipo de filtro no admitido")


def compile_plan(plan: QueryPlan, schema: SchemaInfo, engine: Engine, settings: Settings) -> Select:
    known = {table.name: table for table in schema.tables}
    names = [plan.from_table, *plan.joins]
    if len(set(names)) != len(names) or any(name not in known for name in names):
        raise PolicyError("Tabla no autorizada o repetida")
    metadata = MetaData()
    tables = {name: Table(name, metadata, autoload_with=engine, schema=schema.schema_name) for name in names}
    allowed_columns = {name: {col.name for col in known[name].columns} for name in names}

    def get_col(ref: str):
        parts = ref.split(".")
        if len(parts) != 2 or parts[0] not in tables or parts[1] not in allowed_columns[parts[0]]:
            raise PolicyError("Columna no autorizada")
        return tables[parts[0]].c[parts[1]]

    source = tables[plan.from_table]
    joined = {plan.from_table}
    for name in plan.joins:
        candidates = []
        for existing in joined:
            for fk in known[name].foreign_keys:
                if fk.referred_table == existing:
                    candidates.append(and_(*(tables[name].c[a] == tables[existing].c[b] for a, b in zip(fk.columns, fk.referred_columns))))
            for fk in known[existing].foreign_keys:
                if fk.referred_table == name:
                    candidates.append(and_(*(tables[existing].c[a] == tables[name].c[b] for a, b in zip(fk.columns, fk.referred_columns))))
        if len(candidates) != 1:
            raise PolicyError("JOIN sin una relación FK única")
        source = source.join(tables[name], candidates[0])
        joined.add(name)

    group_refs = set(plan.group_by)
    group_columns = [get_col(ref) for ref in plan.group_by]
    has_aggregate = any(item.aggregate for item in plan.select)
    if group_refs and not has_aggregate:
        raise PolicyError("GROUP BY requiere agregación")
    projections = []
    aliases = {}
    for item in plan.select:
        column = get_col(item.column) if item.column else None
        if item.aggregate is None:
            if has_aggregate and item.column not in group_refs:
                raise PolicyError("Columna no agrupada")
            expression = column
        elif item.aggregate == "count":
            expression = func.count(column) if column is not None else func.count()
        else:
            if not isinstance(column.type, (Integer, Numeric)):
                raise PolicyError("Agregación requiere columna numérica")
            expression = func.sum(column) if item.aggregate == "sum" else func.avg(column)
        if item.alias:
            if item.alias in aliases or item.alias in {col.name for table in tables.values() for col in table.columns}:
                raise PolicyError("Alias repetido o ambiguo")
            expression = expression.label(item.alias)
            aliases[item.alias] = expression
        projections.append(expression)
    statement = select(*projections).select_from(source)
    for item in plan.filters:
        column = get_col(item.column)
        if item.operator in ("between", "in"):
            if not isinstance(item.value, list) or not item.value or len(item.value) > 20:
                raise PolicyError("Lista de filtro inválida")
            if item.operator == "between" and len(item.value) != 2:
                raise PolicyError("BETWEEN requiere dos valores")
            values = [_value_for_column(value, column) for value in item.value]
            condition = column.between(*values) if item.operator == "between" else column.in_(values)
        else:
            value = _value_for_column(item.value, column)
            condition = {
                "eq": lambda: column == value,
                "ne": lambda: column != value,
                "lt": lambda: column < value,
                "lte": lambda: column <= value,
                "gt": lambda: column > value,
                "gte": lambda: column >= value,
            }[item.operator]()
        statement = statement.where(condition)
    if group_columns:
        statement = statement.group_by(*group_columns)
    for sort in plan.order_by:
        if sort.column in aliases:
            target = aliases[sort.column]
        else:
            target = get_col(sort.column)
            if has_aggregate and sort.column not in group_refs:
                raise PolicyError("Orden por columna no agrupada")
        statement = statement.order_by(target.desc() if sort.direction == "desc" else target.asc())
    return statement.limit(min(plan.limit, settings.max_rows) + 1)
