import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

from atlas.config import Settings


@pytest.fixture
def pg_settings():
    return Settings(database_url=os.getenv(
        "ATLAS_TEST_DATABASE_URL",
        "postgresql+psycopg://atlas_reader:atlas_dev_reader@127.0.0.1:5438/atlas_demo",
    ))


@pytest.fixture
def pg_engine(pg_settings):
    engine = create_engine(pg_settings.database_url, connect_args={"connect_timeout": 2})
    try:
        with engine.connect():
            pass
    except SQLAlchemyError:
        pytest.skip("PostgreSQL de demostración no está disponible")
    yield engine
    engine.dispose()
