import os
import tempfile

# TEST_DATABASE_URL lets a machine without Postgres run the suite on a throwaway SQLite file.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://rebuilt:rebuilt@127.0.0.1:5432/rebuilt_test"
)
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="rd-api-")
os.environ["JWT_SECRET"] = "test-secret"
os.environ["DS_AI_OFF"] = "1"
os.environ["REPO_ROOT"] = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

import pytest
from fastapi.testclient import TestClient

from api.app.db import engine
from api.app.models import Base
from api.app.main import app


@pytest.fixture(scope="session")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def auth(client):
    response = client.post("/api/auth/login", json={"email": "joel@joels.example", "password": "demo1234"})
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}
