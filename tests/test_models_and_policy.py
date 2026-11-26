import pytest
from pydantic import ValidationError

from atlas.models import ColumnInfo, PlanResponse, Projection, QueryPlan, SchemaInfo, TableInfo
from atlas.sql_policy import PolicyError, validate_sql


@pytest.fixture
def schema():
    return SchemaInfo(schema_name="public", tables=[
        TableInfo(name="clientes", columns=[ColumnInfo(name="id", type="INTEGER", nullable=False)], primary_key=["id"], foreign_keys=[]),
    ])


def test_plan_contract():
    plan = QueryPlan(from_table="clientes", select=[Projection(column="clientes.id")])
    assert PlanResponse(status="query", plan=plan).plan == plan
    assert PlanResponse(status="clarify", message="¿Qué criterio?").status == "clarify"
    with pytest.raises(ValidationError):
        PlanResponse(status="query")
    with pytest.raises(ValidationError):
        QueryPlan.model_validate({"from_table": "clientes", "select": [{"column": "clientes.id", "sql": "DROP TABLE clientes"}]})


@pytest.mark.parametrize("sql", [
    "DELETE FROM public.clientes",
    "SELECT public.clientes.id FROM public.clientes; DROP TABLE public.clientes",
    "SELECT public.clientes.id FROM private.clientes",
    "SELECT public.clientes.other FROM public.clientes",
    "SELECT pg_sleep(1) FROM public.clientes",
    "WITH x AS (SELECT public.clientes.id FROM public.clientes) SELECT x.id FROM x",
    "SELECT public.clientes.id INTO public.clientes FROM public.clientes",
    "SELECT public.clientes.id FROM public.clientes FOR UPDATE",
])
def test_policy_rejects_unsafe_sql(schema, sql):
    with pytest.raises(PolicyError):
        validate_sql(sql, schema)


def test_policy_accepts_parameterized_select(schema):
    validate_sql("SELECT public.clientes.id FROM public.clientes WHERE public.clientes.id = %(id_1)s LIMIT %(param_1)s", schema)
