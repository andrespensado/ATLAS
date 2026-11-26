import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, func
from sqlalchemy.exc import SQLAlchemyError

from atlas.executor import execute_query
from atlas.introspection import discover_schema
from atlas.main import create_app
from atlas.models import Filter, PlanResponse, Projection, QueryPlan, Sort


def test_introspection_and_permissions(pg_engine, pg_settings):
    schema = discover_schema(pg_engine, pg_settings)
    tables = {table.name: table for table in schema.tables}
    assert set(tables) == {"clientes", "pedidos", "devoluciones"}
    assert any(fk.referred_table == "clientes" for fk in tables["pedidos"].foreign_keys)
    assert "importe" in {column.name for column in tables["pedidos"].columns}
    assert all(table.name in pg_settings.allowed_tables for table in schema.tables)
    with pg_engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM public.clientes")).scalar() == 3
    with pytest.raises(SQLAlchemyError):
        with pg_engine.begin() as conn:
            conn.execute(text("INSERT INTO public.clientes VALUES (99, 'Intruso', 'X')"))


def test_question_api_and_truncation(pg_engine, pg_settings):
    app = create_app(pg_settings)
    app.state.planner = lambda question, schema, settings: PlanResponse(
        status="query", plan=QueryPlan(
            from_table="clientes", select=[Projection(column="clientes.nombre")],
            order_by=[], limit=1,
        ),
    )
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.post("/questions", json={"question": "Lista clientes"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["row_count"] == 1
    assert body["truncated"] is True
    assert body["columns"] == ["nombre"]
    assert "SELECT" in body["sql"]


def test_ambiguity_and_unsupported(pg_engine, pg_settings):
    app = create_app(pg_settings)
    app.state.planner = lambda question, schema, settings: PlanResponse(status="clarify", message="¿Qué significa mejores?")
    with TestClient(app) as client:
        body = client.post("/questions", json={"question": "Mejores clientes"}).json()
        assert body["status"] == "clarify"
        assert body["sql"] is None
        app.state.planner = lambda question, schema, settings: PlanResponse(
            status="query", plan=QueryPlan(from_table="clientes", select=[Projection(column="clientes.password")]),
        )
        body = client.post("/questions", json={"question": "Muestra passwords"}).json()
        assert body["status"] == "unsupported"


def test_join_aggregate_on_demo_data(pg_engine, pg_settings):
    app = create_app(pg_settings)
    app.state.planner = lambda question, schema, settings: PlanResponse(
        status="query", plan=QueryPlan(
            from_table="pedidos", joins=["clientes"],
            select=[Projection(column="clientes.nombre"), Projection(column="pedidos.importe", aggregate="sum", alias="total")],
            filters=[Filter(column="pedidos.estado", operator="eq", value="COMPLETADO")],
            group_by=["clientes.nombre"], order_by=[Sort(column="total", direction="desc")],
        ),
    )
    with TestClient(app) as client:
        body = client.post("/questions", json={"question": "Importe completado por cliente"}).json()
    assert body["status"] == "ok"
    assert body["columns"] == ["nombre", "total"]
    assert body["rows"] == [
        {"nombre": "Ana", "total": "120.00"},
        {"nombre": "Luis", "total": "80.00"},
        {"nombre": "Sara", "total": "40.00"},
    ]


def test_statement_timeout(pg_engine, pg_settings):
    short = pg_settings.model_copy(update={"statement_timeout_ms": 100})
    with pytest.raises(SQLAlchemyError):
        execute_query(pg_engine, select(func.pg_sleep(0.3)), short)


def test_result_byte_limit(pg_engine, pg_settings):
    small = pg_settings.model_copy(update={"max_result_bytes": 1000})
    statement = select(func.repeat("x", 600).label("text")).union_all(select(func.repeat("y", 600).label("text")))
    # This test targets the executor's byte cap; policy validation is tested separately.
    columns, rows, truncated = execute_query(pg_engine, statement, small)
    assert columns == ["text"]
    assert len(rows) == 1
    assert truncated is True
