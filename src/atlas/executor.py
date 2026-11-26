import json
from datetime import date, datetime
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy.engine import Engine
from sqlalchemy.sql import Select

from atlas.config import Settings
from atlas.sql_policy import PolicyError


def execute_query(engine: Engine, statement: Select, settings: Settings, row_limit: int | None = None):
    row_limit = min(row_limit or settings.max_rows, settings.max_rows)
    with engine.connect() as connection:
        with connection.begin():
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            connection.exec_driver_sql(f"SET LOCAL statement_timeout = '{settings.statement_timeout_ms}ms'")
            result = connection.execute(statement)
            columns = list(result.keys())
            if len(columns) != len(set(columns)):
                raise PolicyError("Nombres de columnas duplicados")
            rows = []
            size = 0
            truncated = False
            for row in result.fetchmany(row_limit + 1):
                if len(rows) >= row_limit:
                    truncated = True
                    break
                item = jsonable_encoder(dict(row._mapping), custom_encoder={Decimal: str, date: lambda v: v.isoformat(), datetime: lambda v: v.isoformat()})
                item_size = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
                if size + item_size > settings.max_result_bytes:
                    if not rows:
                        raise PolicyError("Una fila supera el límite de respuesta")
                    truncated = True
                    break
                rows.append(item)
                size += item_size
            return columns, rows, truncated
