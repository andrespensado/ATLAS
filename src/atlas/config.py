from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATLAS_", env_file=".env", extra="ignore")

    database_url: str = Field(default="postgresql+psycopg://atlas_reader:atlas_dev_reader@127.0.0.1:5438/atlas_demo", repr=False)
    llm_api_key: str = Field(default="", repr=False)
    llm_model: str = ""
    llm_base_url: str = ""
    allowed_schema: str = "public"
    allowed_tables: tuple[str, ...] = ("clientes", "pedidos", "devoluciones")
    max_rows: int = Field(default=100, ge=1, le=1000)
    max_result_bytes: int = Field(default=1_000_000, ge=1000)
    statement_timeout_ms: int = Field(default=5000, ge=100, le=60000)
