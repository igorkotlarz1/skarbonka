"""Application settings, read from SKARBONKA_* environment variables or `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The repo keeps one `.env` at its root (shared with docker compose), while commands run from
# `backend/`. Read the root file first; a `.env` in the working directory overrides it.
# Missing files are ignored, so an installed package simply falls back to the environment.
REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_ENV_FILE = REPO_ROOT / ".env"
REPO_MODELS_DIR = REPO_ROOT / "models"
# Gmail OAuth client and token (M11). A secret, so it must live outside the repository.
DEFAULT_GMAIL_DIR = Path.home() / ".config" / "skarbonka"


class Settings(BaseSettings):
    """Runtime configuration. Secrets never have defaults."""

    model_config = SettingsConfigDict(
        env_prefix="SKARBONKA_",
        env_file=(REPO_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    timezone: str = "Europe/Warsaw"
    log_level: str = "INFO"
    # Trained classifier (M6), gitignored. Below the threshold a prediction only suggests.
    models_dir: Path = REPO_MODELS_DIR
    ml_threshold: float = Field(default=0.8, ge=0, le=1)
    # Gmail draft (M11): comma-separated recipients and an optional template file.
    email_to: str = ""
    email_template: Path | None = None
    gmail_dir: Path = DEFAULT_GMAIL_DIR

    @field_validator("gmail_dir")
    @classmethod
    def _outside_repo(cls, value: Path) -> Path:
        resolved = value.expanduser().resolve()
        if resolved.is_relative_to(REPO_ROOT):
            raise ValueError("gmail_dir must be outside the repository (it holds the token)")
        return resolved

    @property
    def recipients(self) -> list[str]:
        return [a.strip() for a in self.email_to.split(",") if a.strip()]


@lru_cache
def get_settings() -> Settings:
    """Settings singleton for the running app (tests build their own)."""
    return Settings()
