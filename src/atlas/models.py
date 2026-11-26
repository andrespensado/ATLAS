from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuestionInput(StrictModel):
    question: str = Field(min_length=1, max_length=2000)


class ColumnInfo(StrictModel):
    name: str
    type: str
    nullable: bool
    comment: str | None = None


class ForeignKeyInfo(StrictModel):
    columns: list[str]
    referred_table: str
    referred_columns: list[str]


class TableInfo(StrictModel):
    name: str
    comment: str | None = None
    columns: list[ColumnInfo]
    primary_key: list[str]
    foreign_keys: list[ForeignKeyInfo]


class SchemaInfo(StrictModel):
    schema_name: str
    tables: list[TableInfo]


class Projection(StrictModel):
    column: str | None = None
    aggregate: Literal["count", "sum", "avg"] | None = None
    alias: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")

    @model_validator(mode="after")
    def valid_projection(self):
        if self.column is None and self.aggregate != "count":
            raise ValueError("Only COUNT may omit a column")
        return self


class Filter(StrictModel):
    column: str
    operator: Literal["eq", "ne", "lt", "lte", "gt", "gte", "between", "in"]
    value: Any


class Sort(StrictModel):
    column: str
    direction: Literal["asc", "desc"] = "asc"


class QueryPlan(StrictModel):
    from_table: str
    joins: list[str] = Field(default_factory=list, max_length=2)
    select: list[Projection] = Field(min_length=1, max_length=12)
    filters: list[Filter] = Field(default_factory=list, max_length=12)
    group_by: list[str] = Field(default_factory=list, max_length=8)
    order_by: list[Sort] = Field(default_factory=list, max_length=4)
    limit: int = Field(default=100, ge=1, le=1000)


class PlanResponse(StrictModel):
    status: Literal["query", "clarify", "unsupported"]
    plan: QueryPlan | None = None
    message: str | None = None

    @model_validator(mode="after")
    def valid_status(self):
        if self.status == "query" and self.plan is None:
            raise ValueError("Query response requires a plan")
        if self.status != "query" and (self.plan is not None or not self.message):
            raise ValueError("Clarification or limitation requires only a message")
        return self


class Answer(StrictModel):
    status: Literal["ok", "clarify", "unsupported", "error"]
    message: str | None = None
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    request_id: str
