"""Application settings and model configuration loaded from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)


def _split_csv(val: str) -> list[str]:
    return [item.strip() for item in val.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    """Runtime configuration with safe defaults and zero hardcoded secrets."""

    base_dir: Path = BASE_DIR
    data_dir: Path = field(
        default_factory=lambda: BASE_DIR / os.getenv("DATA_DIR", "trip_planner_synthetic_data")
    )
    db_path: Path = field(
        default_factory=lambda: BASE_DIR / os.getenv("APP_DB_PATH", "generated/trip_planner.db")
    )
    exports_dir: Path = field(default_factory=lambda: BASE_DIR / "generated" / "trip_summaries")
    prompts_dir: Path = field(default_factory=lambda: BASE_DIR / "prompts")

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_primary_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_PRIMARY_MODEL", "gemini-3.5-flash-lite").strip()
    )
    gemini_fallback_models: list[str] = field(
        default_factory=lambda: _split_csv(
            os.getenv("GEMINI_FALLBACK_MODELS", "gemini-2.5-flash,gemini-2.0-flash")
        )
    )

    openrouter_api_key: str = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY", "").strip())
    openrouter_fallback_models: list[str] = field(
        default_factory=lambda: _split_csv(
            os.getenv(
                "OPENROUTER_FALLBACK_MODELS",
                "google/gemma-3-27b-it:free,meta-llama/llama-3.3-70b-instruct:free",
            )
        )
    )

    llm_primary_provider: str = field(
        default_factory=lambda: os.getenv("LLM_PRIMARY_PROVIDER", "gemini").strip().lower()
    )
    llm_enable_openrouter_fallback: bool = field(
        default_factory=lambda: os.getenv("LLM_ENABLE_OPENROUTER_FALLBACK", "true").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    llm_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SECONDS", "25"))
    )
    llm_max_retries: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_RETRIES", "2")))


def get_settings() -> Settings:
    """Return fresh settings snapshot reading current environment variables."""
    return Settings()
