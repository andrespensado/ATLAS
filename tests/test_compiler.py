import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.dialects import postgresql

from atlas.compiler import compile_plan
from atlas.config import Settings
from atlas.models import ColumnInfo, Filter, ForeignKeyInfo, Projection, QueryPlan, SchemaInfo, Sort, TableInfo
from atlas.sql_policy import PolicyError, validate_sql


@pytest.fixture
def demo():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT)"))
        conn.execute(text("CREATE TABLE pedidos (id INTEGER PRIMARY KEY, cliente_id INTEGER REFERENCES clientes(id), importe NUMERIC)"))
    schema = SchemaInfo(schema_name="main", tables=[
        TableInfo(name="clientes", columns=[ColumnInfo(name="id", type="INTEGER", nullable=False), ColumnInfo(name="nombre", type="TEXT", nullable=True)], primary_key=["id"], foreign_keys=[]),
        TableInfo(name="pedidos", columns=[ColumnInfo(name="id", type="INTEGER", nullable=False), ColumnInfo(name="cliente_id", type="INTEGER", nullable=True), ColumnInfo(name="importe", type="NUMERIC", nullable=True)], primary_key=["id"], foreign_keys=[ForeignKeyInfo(columns=["cliente_id"], referred_table="clientes", referred_columns=["id"])]),
    ])
    return engine, schema, Settings(allowed_schema="main", allowed_tables=("clientes", "pedidos"))


def test_compiles_join_aggregate_filter_and_order(demo):
    engine, schema, settings = demo
    plan = QueryPlan(
        from_table="pedidos", joins=["clientes"],
        select=[Projection(column="clientes.nombre"), Projection(column="pedidos.importe", aggregate="sum", alias="total")],
        filters=[Filter(column="pedidos.importe", operator="gte", value=10)],
        group_by=["clientes.nombre"], order_by=[Sort(column="total", direction="desc")], limit=5,
    )
    statement = compile_plan(plan, schema, engine, settings)
    compiled = statement.compile(dialect=postgresql.dialect())
    assert "JOIN main.clientes" in str(compiled)
    assert "10" not in str(compiled)
    assert 10 in compiled.params.values()
    validate_sql(str(compiled), schema)


def test_filter_value_is_bound_not_interpolated(demo):
    engine, schema, settings = demo
    attack = "Ana'; DROP TABLE clientes; --"
    plan = QueryPlan(from_table="clientes", select=[Projection(column="clientes.id")], filters=[Filter(column="clientes.nombre", operator="eq", value=attack)])
    compiled = compile_plan(plan, schema, engine, settings).compile(dialect=postgresql.dialect())
    assert attack not in str(compiled)
    assert attack in compiled.params.values()
    validate_sql(str(compiled), schema)


@pytest.mark.parametrize("plan", [
    QueryPlan(from_table="secret", select=[Projection(column="secret.id")]),
    QueryPlan(from_table="clientes", select=[Projection(column="clientes.unknown")]),
    QueryPlan(from_table="clientes", select=[Projection(column="clientes.id")], joins=["clientes"]),
    QueryPlan(from_table="pedidos", select=[Projection(column="pedidos.id")], filters=[Filter(column="pedidos.id", operator="eq", value=1.5)]),
    QueryPlan(from_table="pedidos", select=[Projection(column="pedidos.id"), Projection(aggregate="count")]),
])
def test_rejects_invalid_plan(demo, plan):
    engine, schema, settings = demo
    with pytest.raises(PolicyError):
        compile_plan(plan, schema, engine, settings)
