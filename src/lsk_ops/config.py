"""Central settings, read once from environment variables (12-factor style)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str) -> str:
    # strip() guards against secrets saved with a trailing \r or \n (e.g. created on Windows)
    return os.getenv(name, default).strip()


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: _env("LSK_ENV", "dev"))
    api_key: str = field(default_factory=lambda: _env("LSK_API_KEY", "dev-api-key"))
    jwt_secret: str = field(
        default_factory=lambda: _env("LSK_JWT_SECRET", "dev-jwt-secret-change-me-32-bytes-min")
    )
    database_url: str = field(
        default_factory=lambda: _env("DATABASE_URL", f"sqlite:///{ROOT / 'data' / 'lsk_ops.db'}")
    )
    data_dir: Path = field(default_factory=lambda: Path(_env("LSK_DATA_DIR", str(ROOT / "data"))))
    model_dir: Path = field(
        default_factory=lambda: Path(_env("LSK_MODEL_DIR", str(ROOT / "models")))
    )
    validator_url: str = field(
        default_factory=lambda: _env("VALIDATOR_URL", "http://localhost:8001")
    )
    forecast_url: str = field(default_factory=lambda: _env("FORECAST_URL", "http://localhost:8002"))
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "none"))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "gemini-2.5-flash"))
    gcp_project: str = field(default_factory=lambda: _env("GOOGLE_CLOUD_PROJECT", ""))
    gcp_region: str = field(default_factory=lambda: _env("GOOGLE_CLOUD_LOCATION", "us-central1"))
    vector_backend: str = field(default_factory=lambda: _env("VECTOR_BACKEND", "numpy"))
    rate_limit_per_minute: int = field(
        default_factory=lambda: int(_env("RATE_LIMIT_PER_MINUTE", "120"))
    )

    @property
    def demo_dir(self) -> Path:
        return self.data_dir / "demo"

    @property
    def docs_dir(self) -> Path:
        return self.data_dir / "docs"


@lru_cache
def get_settings() -> Settings:
    return Settings()
