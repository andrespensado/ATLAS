import logging

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

import atlas.main as main_module
from atlas.config import Settings
from atlas.models import ColumnInfo, PlanResponse, Projection, QueryPlan, SchemaInfo, TableInfo


def test_api_response_and_log_redaction(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "demo.sqlite"
    engine = create_engine(f"sqlite:///{db_path}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT)"))
    settings = Settings(database_url=f"sqlite:///{db_path}", allowed_schema="main", allowed_tables=("clientes",))
    app = main_module.create_app(settings)
    app.state.planner = lambda question, schema, config: PlanResponse(
        status="query", plan=QueryPlan(from_table="clientes", select=[Projection(column="clientes.id")]),
    )
    schema = SchemaInfo(schema_name="main", tables=[TableInfo(
        name="clientes", columns=[ColumnInfo(name="id", type="INTEGER", nullable=False)],
        primary_key=["id"], foreign_keys=[],
    )])
    monkeypatch.setattr(main_module, "discover_schema", lambda engine, config: schema)
    monkeypatch.setattr(main_module, "execute_query", lambda engine, statement, config, limit: (["id"], [{"id": 1}], False))
    secret = "sensitive-llm-key"
    with caplog.at_level(logging.INFO, logger="atlas"), TestClient(app) as client:
        body = client.post("/questions", json={"question": secret}).json()
    assert body["status"] == "ok"
    assert body["columns"] == ["id"]
    assert body["rows"] == [{"id": 1}]
    assert body["row_count"] == 1
    assert secret not in caplog.text
    assert secret not in str(body)
    assert "sqlite:///" not in caplog.text
