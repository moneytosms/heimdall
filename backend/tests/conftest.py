from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import Base


@pytest.fixture
def client(tmp_path: Path):
    database = tmp_path / "api-test.db"
    engine = make_engine(f"sqlite:///{database}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES ('0001_initial')")
        )
    app = create_app(
        Settings(
            database_url=f"sqlite:///{database}",
            operator_token="test-operator-token",
            flagsmith_api_url="http://flagsmith.invalid/api/v1/",
            flagsmith_management_token_ref=None,
            allowed_model_profiles=frozenset({"default"}),
            allowed_tools=frozenset({"lookup_order", "lookup_policy"}),
        ),
        engine=engine,
    )
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


@pytest.fixture
def operator_headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-operator-token"}
