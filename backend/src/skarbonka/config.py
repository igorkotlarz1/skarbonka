"""Application settings, read from SKARBONKA_* environment variables or `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# The repo keeps one `.env` at its root (shared with docker compose), while commands run from
# `backend/`. Read the root file first; a `.env` in the working directory overrides it.
# Missing files are ignored, so an installed package simply falls back to the environment.
REPO_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
REPO_MODELS_DIR = Path(__file__).resolve().parents[3] / "models"
# Gmail credentials never live in the repo. The owner puts Google's client secret file here
# and `skarbonka gmail-auth` stores the token next to it.
GMAIL_CONFIG_DIR = Path("~/.config/skarbonka").expanduser()
GMAIL_TOKEN_PATH = GMAIL_CONFIG_DIR / "gmail_token.json"
GMAIL_CLIENT_SECRET_PATH = GMAIL_CONFIG_DIR / "gmail_client_secret.json"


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
    # Gmail drafts (M11): comma separated addresses of the parents; empty means no draft.
    gmail_recipients: str = ""
    gmail_token_path: Path = GMAIL_TOKEN_PATH
    gmail_client_secret_path: Path = GMAIL_CLIENT_SECRET_PATH


@lru_cache
def get_settings() -> Settings:
    """Settings singleton for the running app (tests build their own)."""
    return Settings()
