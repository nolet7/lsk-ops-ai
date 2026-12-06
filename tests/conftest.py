import os
import tempfile
from pathlib import Path

import pytest

_tmp = Path(tempfile.mkdtemp())
os.environ.setdefault("LSK_API_KEY", "test-key")
os.environ.setdefault("LSK_JWT_SECRET", "test-secret-at-least-32-bytes-long!!")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ.setdefault("LSK_MODEL_DIR", str(_tmp / "models"))
os.environ["LLM_PROVIDER"] = "none"
# Point service URLs at a closed port so agent tools exercise the in-process fallback.
os.environ["VALIDATOR_URL"] = "http://127.0.0.1:9"
os.environ["FORECAST_URL"] = "http://127.0.0.1:9"


@pytest.fixture
def headers() -> dict:
    return {"X-API-Key": "test-key"}
