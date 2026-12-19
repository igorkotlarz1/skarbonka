"""FastAPI dependencies."""

from collections.abc import Iterator
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, sessionmaker

from skarbonka.categorization.classifier import MODEL_FILE, CategoryModel, CategoryPredictor
from skarbonka.config import get_settings
from skarbonka.db.session import make_engine, make_session_factory
from skarbonka.reports.gmail import (
    GmailDrafts,
    GmailNotAuthorizedError,
    MailConfig,
    client_from_folder,
)
from skarbonka.reports.mail import default_template


@lru_cache
def session_factory() -> sessionmaker[Session]:
    return make_session_factory(make_engine(get_settings().database_url))


def _load_model(path: Path, mtime: float) -> CategoryModel:
    return CategoryModel.load(path)


_cached_model = lru_cache(maxsize=1)(_load_model)


def get_category_model() -> CategoryPredictor | None:
    """The trained classifier from `models/`, reloaded when the file changes; None if absent."""
    path = get_settings().models_dir / MODEL_FILE
    if not path.is_file():
        return None
    return _cached_model(path, path.stat().st_mtime)


WARSAW = ZoneInfo("Europe/Warsaw")


def get_now() -> datetime:
    """Now in Europe/Warsaw, so "today" is the owner's calendar day."""
    return datetime.now(WARSAW)


def get_ml_threshold() -> float:
    return get_settings().ml_threshold


def get_session() -> Iterator[Session]:
    """One session per request; the endpoint decides when to commit."""
    with session_factory()() as session:
        yield session


def get_mail_config() -> MailConfig:
    """Recipients from SKARBONKA_EMAIL_TO; the owner's template file or the default one."""
    settings = get_settings()
    path = settings.email_template
    template = path.read_text("utf-8") if path else default_template()
    return MailConfig(to=settings.recipients, template=template)


def get_gmail() -> GmailDrafts:
    try:
        return client_from_folder(get_settings().gmail_dir)
    except GmailNotAuthorizedError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Gmail is not authorized: run `uv run skarbonka gmail-auth`"
        ) from exc
