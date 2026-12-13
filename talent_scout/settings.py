"""Application settings, loaded from environment variables and ``.env``.

Field names map to upper-case env vars automatically (pydantic-settings), e.g.
``google_api_key`` <- ``GOOGLE_API_KEY``. Missing values are allowed at import
time; the components that need them raise a clear error when used.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Primary LLM provider: "gemini" or "groq".
    llm_provider: str = "gemini"
    google_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"

    adzuna_app_id: str | None = None
    adzuna_app_key: str | None = None
    adzuna_country: str = "in"

    @property
    def adzuna_configured(self) -> bool:
        return bool(self.adzuna_app_id and self.adzuna_app_key)


def get_settings() -> Settings:
    """Return freshly loaded settings (cheap; reads env/.env each call)."""
    return Settings()
