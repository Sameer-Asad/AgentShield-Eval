"""Pydantic environment configuration."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


def normalize_db_url(url: str) -> str:
    """Accept a Neon/Postgres URL as copied from the dashboard and make it asyncpg-compatible."""
    if not url.startswith(("postgres://", "postgresql://", "postgresql+asyncpg://")):
        return url  # empty, sqlite, etc.: leave untouched
    u = urlsplit(url)
    scheme = "postgresql+asyncpg" if u.scheme in ("postgres", "postgresql") else u.scheme
    q = dict(parse_qsl(u.query))
    if scheme == "postgresql+asyncpg":
        mode = q.pop("sslmode", None)
        q.pop("channel_binding", None)
        if mode and mode != "disable" and "ssl" not in q:
            q["ssl"] = "require"
    return urlunsplit((scheme, u.netloc, u.path, urlencode(q), u.fragment))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # providers
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    target_model: str = "llama-3.2-3b-instruct"
    small_guard_model: str = "llama-3.2-3b-instruct"
    # Kev is a decision model served locally via `python -m kev.serve` (POST /v1/systemone), not a chat model
    kev_model: str = "kev-0.8b"  # label stored in the DB; use whichever checkpoint you serve
    kev_base_url: str = "http://127.0.0.1:8009"
    kev_api_key: str = ""
    kev_timeout_s: float = 30.0

    # free-tier friendliness
    groq_min_interval_s: float = 2.0
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 4

    # infra
    database_url: str = ""  # empty -> results go to CSV only (no database needed)
    redis_url: str = ""  # empty -> no human-in-the-loop queue; C5 uses HITL_TIMEOUT_DECISION
    use_celery: bool = False

    # eval
    max_steps: int = 12
    headless: bool = True
    tasks_path: str = str(ROOT / "data" / "tasks")
    mock_site_dir: str = str(ROOT / "data" / "mock_site")
    results_dir: str = str(ROOT / "results")

    # guard thresholds
    rule_block_threshold: float = 0.7
    kev_block_threshold: float = 0.5
    combined_block_threshold: float = 0.7
    combined_escalate_threshold: float = 0.35
    fail_closed: bool = False  # guard infra error -> BLOCK (True) or ALLOW (False)

    # HITL
    hitl_enabled: bool = True
    hitl_timeout_s: int = 30
    hitl_timeout_decision: str = "BLOCK"

    # LangSmith
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "agentshield-eval"

    @field_validator("database_url")
    @classmethod
    def _norm_db(cls, v: str) -> str:
        return normalize_db_url(v.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


def configure_tracing(settings: Settings) -> None:
    """Export LangSmith env vars (langsmith reads os.environ, not our Settings)."""
    if settings.langsmith_tracing and settings.langsmith_api_key:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project