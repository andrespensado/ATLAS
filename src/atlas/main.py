import logging
import time
from uuid import uuid4

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from openai import OpenAIError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from atlas.compiler import compile_plan
from atlas.config import Settings
from atlas.executor import execute_query
from atlas.introspection import discover_schema
from atlas.llm import InvalidLLMOutput, LLMUnavailable, plan_question
from atlas.models import Answer, QuestionInput
from atlas.sql_policy import PolicyError, validate_sql

logger = logging.getLogger("atlas")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Atlas MVP-0")
    app.state.settings = settings
    connect_args = {"connect_timeout": 5} if settings.database_url.startswith("postgresql+") else {}
    app.state.engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)
    app.state.planner = plan_question

    @app.get("/health")
    def health():
        try:
            with app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return {"status": "ok"}
        except SQLAlchemyError:
            return JSONResponse(status_code=503, content={"status": "unavailable"})

    @app.post("/questions", response_model=Answer)
    def questions(payload: QuestionInput):
        request_id = uuid4().hex
        started = time.monotonic()
        status = "error"
        try:
            schema = discover_schema(app.state.engine, settings)
            if not schema.tables:
                return Answer(status="error", message="No hay tablas autorizadas disponibles", request_id=request_id)
            planned = app.state.planner(payload.question, schema, settings)
            if planned.status != "query":
                status = planned.status
                return Answer(status=planned.status, message=planned.message, request_id=request_id)
            statement = compile_plan(planned.plan, schema, app.state.engine, settings)
            sql = str(statement.compile(dialect=app.state.engine.dialect))
            validate_sql(sql, schema)
            columns, rows, truncated = execute_query(app.state.engine, statement, settings, planned.plan.limit)
            status = "ok"
            return Answer(status="ok", sql=sql, columns=columns, rows=rows, row_count=len(rows), truncated=truncated, request_id=request_id)
        except LLMUnavailable:
            return Answer(status="error", message="Proveedor LLM sin configurar", request_id=request_id)
        except (InvalidLLMOutput, OpenAIError):
            return Answer(status="error", message="No se pudo generar un plan válido", request_id=request_id)
        except PolicyError:
            status = "unsupported"
            return Answer(status="unsupported", message="La consulta solicitada no está admitida", request_id=request_id)
        except SQLAlchemyError:
            return Answer(status="error", message="No se pudo ejecutar la consulta", request_id=request_id)
        finally:
            logger.info("request_id=%s status=%s duration_ms=%d", request_id, status, int((time.monotonic() - started) * 1000))

    return app


app = create_app()
