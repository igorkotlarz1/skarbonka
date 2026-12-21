"""M11 gate: a Gmail draft with the PDF and Excel attached; never a sent mail (Gmail is mocked)."""

import base64
import json
import logging
import stat
import time
from collections.abc import Callable
from decimal import Decimal
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import skarbonka
from skarbonka.api.deps import get_gmail_config, get_gmail_transport
from skarbonka.categorization.seed import load_seed, seed
from skarbonka.db.models import Settlement
from skarbonka.mail.gmail import GmailAuthError, GmailConfig, create_draft, default_token_path
from skarbonka.mail.message import build_message
from skarbonka.reports.model import pln
from tests.milestones.test_m10_reports import ROWS, TOTAL, load

RECIPIENTS = ("mama@example.test", "tata@example.test")
ACCESS = "ya29.SECRET-ACCESS-TOKEN"
NEW_ACCESS = "ya29.SECRET-REFRESHED-TOKEN"
REFRESH = "1//SECRET-REFRESH-TOKEN"
CLIENT_SECRET = "SECRET-CLIENT-SECRET"  # noqa: S105
DRAFTS_URL = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
SECRETS = (ACCESS, NEW_ACCESS, REFRESH, CLIENT_SECRET)


class FakeGmail:
    """An httpx transport that records every request and answers like Google."""

    def __init__(
        self,
        *,
        refresh_error: str | None = None,
        draft_status: int = 200,
        draft_error: str = "nope",
    ) -> None:
        self.requests: list[httpx.Request] = []
        self.refresh_error = refresh_error
        self.draft_status = draft_status
        self.draft_error = draft_error
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url) == TOKEN_URL:
            if self.refresh_error:
                return httpx.Response(400, json={"error": self.refresh_error})
            return httpx.Response(200, json={"access_token": NEW_ACCESS, "expires_in": 3599})
        if str(request.url) == DRAFTS_URL:
            if self.draft_status != 200:
                return httpx.Response(
                    self.draft_status, json={"error": {"message": self.draft_error}}
                )
            return httpx.Response(200, json={"id": "r123", "message": {"id": "m456"}})
        return httpx.Response(404)

    @property
    def draft_calls(self) -> list[httpx.Request]:
        return [r for r in self.requests if str(r.url) == DRAFTS_URL]

    @property
    def token_calls(self) -> list[httpx.Request]:
        return [r for r in self.requests if str(r.url) == TOKEN_URL]

    def sent_message(self) -> EmailMessage:
        raw = json.loads(self.draft_calls[-1].content)["message"]["raw"]
        parsed = message_from_bytes(base64.urlsafe_b64decode(raw + "=="), policy=policy.default)
        assert isinstance(parsed, EmailMessage)
        return parsed


def write_credentials(tmp_path: Path, *, expires_in: int) -> GmailConfig:
    """A client secret file (Google's "installed" format) and a stored token."""
    secret = tmp_path / "client_secret.json"
    secret.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "client-id.apps.googleusercontent.com",
                    "client_secret": CLIENT_SECRET,
                    "token_uri": TOKEN_URL,
                }
            }
        )
    )
    token = tmp_path / "token.json"
    token.write_text(
        json.dumps(
            {
                "access_token": ACCESS,
                "refresh_token": REFRESH,
                "expires_at": time.time() + expires_in,
            }
        )
    )
    token.chmod(0o600)
    return GmailConfig(recipients=RECIPIENTS, token_path=token, client_secret_path=secret)


@pytest.fixture
def config(tmp_path: Path) -> GmailConfig:
    return write_credentials(tmp_path, expires_in=3600)


def sample_message() -> EmailMessage:
    return build_message(
        recipients=RECIPIENTS,
        subject="Rozliczenie 1.06–30.06.2026",
        body="Cześć, w załączeniu rozliczenie.",
        attachments=[
            ("rozliczenie_1.6-30.6.2026.pdf", "application/pdf", b"%PDF-1.7 fake"),
            (
                "rozliczenie_1.6-30.6.2026.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                b"PK fake",
            ),
        ],
    )


# --- the library -------------------------------------------------------------------------------


def test_draft_message_has_both_attachments_and_the_body(config: GmailConfig) -> None:
    """Builds a MIME message with both attachments, their file names and the template body."""
    fake = FakeGmail()
    create_draft(config, sample_message(), transport=fake.transport)
    message = fake.sent_message()
    assert message["To"] == ", ".join(RECIPIENTS)
    assert message["Subject"] == "Rozliczenie 1.06–30.06.2026"
    body = message.get_body(preferencelist=("plain",))
    assert body is not None
    assert "w załączeniu rozliczenie" in body.get_content()
    attachments = {a.get_filename(): a for a in message.iter_attachments()}
    assert set(attachments) == {"rozliczenie_1.6-30.6.2026.pdf", "rozliczenie_1.6-30.6.2026.xlsx"}
    assert attachments["rozliczenie_1.6-30.6.2026.pdf"].get_content() == b"%PDF-1.7 fake"
    assert attachments["rozliczenie_1.6-30.6.2026.xlsx"].get_content() == b"PK fake"


def test_only_drafts_create_is_called_never_send(config: GmailConfig) -> None:
    """Calls drafts.create exactly once and never messages.send or drafts.send."""
    fake = FakeGmail()
    draft = create_draft(config, sample_message(), transport=fake.transport)
    assert len(fake.draft_calls) == 1
    assert fake.draft_calls[0].method == "POST"
    assert fake.draft_calls[0].headers["authorization"] == f"Bearer {ACCESS}"
    assert not any("send" in str(r.url).lower() for r in fake.requests)
    assert draft.id == "r123"
    assert "m456" in draft.url or "r123" in draft.url


def test_token_lives_outside_the_repo_and_is_never_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The default token path is outside the repo; tokens stay out of logs and errors, mode 0600."""
    repo = Path(skarbonka.__file__).resolve().parents[3]
    assert not default_token_path().resolve().is_relative_to(repo)

    expired = write_credentials(tmp_path, expires_in=-60)
    fake = FakeGmail()
    caplog.set_level(logging.DEBUG)
    create_draft(expired, sample_message(), transport=fake.transport)
    assert len(fake.token_calls) == 1  # the expired access token was refreshed first
    assert fake.draft_calls[0].headers["authorization"] == f"Bearer {NEW_ACCESS}"
    stored = json.loads(expired.token_path.read_text())
    assert stored["access_token"] == NEW_ACCESS
    assert stored["refresh_token"] == REFRESH  # Google does not send it again; keep ours
    assert stat.S_IMODE(expired.token_path.stat().st_mode) == 0o600
    for secret in SECRETS:
        assert secret not in caplog.text


def test_revoked_refresh_token_is_a_clear_error_without_secrets(tmp_path: Path) -> None:
    """A 7-day "Testing" refresh token that Google rejects raises GmailAuthError, no secrets."""
    expired = write_credentials(tmp_path, expires_in=-60)
    fake = FakeGmail(refresh_error="invalid_grant")
    with pytest.raises(GmailAuthError) as caught:
        create_draft(expired, sample_message(), transport=fake.transport)
    assert not fake.draft_calls
    for secret in SECRETS:
        assert secret not in str(caught.value)


def test_missing_token_file_is_an_auth_error(tmp_path: Path) -> None:
    """No stored token means "run skarbonka gmail-auth", not a crash."""
    config = write_credentials(tmp_path, expires_in=3600)
    config.token_path.unlink()
    fake = FakeGmail()
    with pytest.raises(GmailAuthError, match="gmail-auth"):
        create_draft(config, sample_message(), transport=fake.transport)
    assert not fake.requests


# --- the API -----------------------------------------------------------------------------------


@pytest.fixture
def gmail_api(
    client: TestClient, config: GmailConfig
) -> Callable[[FakeGmail | None, GmailConfig | None], None]:
    def install(fake: FakeGmail | None, override: GmailConfig | None = None) -> None:
        app = client.app
        app.dependency_overrides[get_gmail_config] = lambda: override or config  # type: ignore[attr-defined]
        app.dependency_overrides[get_gmail_transport] = lambda: fake.transport if fake else None  # type: ignore[attr-defined]

    return install


def make_settlement(db: Session, client: TestClient, *, send: bool) -> dict[str, Any]:
    seed(db, load_seed())
    load(db, "june.csv", *ROWS)
    body = {"period_start": "2026-06-01", "period_end": "2026-06-30"}
    response = client.post("/settlements", json=body)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    assert Decimal(created["total"]) == TOTAL
    if send:
        assert client.post(f"/settlements/{created['id']}/send").status_code == 200
    return created


def test_endpoint_creates_a_draft_with_the_real_report(
    db: Session,
    client: TestClient,
    gmail_api: Callable[[FakeGmail | None, GmailConfig | None], None],
) -> None:
    """POST /settlements/{id}/gmail-draft puts the PDF, the Excel and the total in one draft."""
    s = make_settlement(db, client, send=True)
    fake = FakeGmail()
    gmail_api(fake, None)
    response = client.post(f"/settlements/{s['id']}/gmail-draft")
    assert response.status_code == 200, response.text
    assert response.json()["draft_id"] == "r123"
    assert len(fake.draft_calls) == 1
    message = fake.sent_message()
    names = sorted(str(a.get_filename()) for a in message.iter_attachments())
    assert names == ["rozliczenie_1.6-30.6.2026.pdf", "rozliczenie_1.6-30.6.2026.xlsx"]
    by_name = {a.get_filename(): a.get_content() for a in message.iter_attachments()}
    assert by_name["rozliczenie_1.6-30.6.2026.pdf"].startswith(b"%PDF")
    assert by_name["rozliczenie_1.6-30.6.2026.xlsx"].startswith(b"PK")
    body = message.get_body(preferencelist=("plain",))
    assert body is not None
    text = body.get_content()
    assert pln(TOTAL) in text
    assert "01.06.2026" in text
    assert "30.06.2026" in text
    assert message["To"] == ", ".join(RECIPIENTS)


def test_endpoint_refuses_an_unsent_settlement(
    db: Session,
    client: TestClient,
    gmail_api: Callable[[FakeGmail | None, GmailConfig | None], None],
) -> None:
    """A draft settlement is still live, so no mail is built from it (409, nothing called)."""
    s = make_settlement(db, client, send=False)
    fake = FakeGmail()
    gmail_api(fake, None)
    response = client.post(f"/settlements/{s['id']}/gmail-draft")
    assert response.status_code == 409
    assert not fake.requests


def test_endpoint_without_authorization_says_what_to_run(
    db: Session,
    client: TestClient,
    config: GmailConfig,
    gmail_api: Callable[[FakeGmail | None, GmailConfig | None], None],
) -> None:
    """Missing or revoked token gives 409 with a Polish hint naming `skarbonka gmail-auth`."""
    s = make_settlement(db, client, send=True)
    config.token_path.unlink()
    fake = FakeGmail()
    gmail_api(fake, None)
    response = client.post(f"/settlements/{s['id']}/gmail-draft")
    assert response.status_code == 409
    assert "gmail-auth" in response.json()["detail"]
    assert not fake.draft_calls


def test_endpoint_without_recipients_is_a_409(
    db: Session,
    client: TestClient,
    config: GmailConfig,
    gmail_api: Callable[[FakeGmail | None, GmailConfig | None], None],
) -> None:
    """No configured recipients means no draft rather than a draft to nobody."""
    s = make_settlement(db, client, send=True)
    fake = FakeGmail()
    gmail_api(fake, GmailConfig((), config.token_path, config.client_secret_path))
    response = client.post(f"/settlements/{s['id']}/gmail-draft")
    assert response.status_code == 409
    assert not fake.requests


def test_google_error_text_never_reaches_the_api_response(
    db: Session,
    client: TestClient,
    gmail_api: Callable[[FakeGmail | None, GmailConfig | None], None],
) -> None:
    """A Google error is a 502 with its status only: the free text could echo a secret."""
    s = make_settlement(db, client, send=True)
    fake = FakeGmail(draft_status=500, draft_error=f"boom {ACCESS} {REFRESH} {CLIENT_SECRET}")
    gmail_api(fake, None)
    response = client.post(f"/settlements/{s['id']}/gmail-draft")
    assert response.status_code == 502
    for secret in SECRETS:
        assert secret not in response.text
    assert "500" in response.json()["detail"]


def test_endpoint_refuses_a_paid_settlement(
    db: Session,
    client: TestClient,
    gmail_api: Callable[[FakeGmail | None, GmailConfig | None], None],
) -> None:
    """Only a sent settlement has a mail: a paid one is a 409 and nothing reaches Gmail."""
    s = make_settlement(db, client, send=True)
    settlement = db.get(Settlement, s["id"])
    assert settlement is not None
    settlement.status = "paid"
    db.flush()
    fake = FakeGmail()
    gmail_api(fake, None)
    response = client.post(f"/settlements/{s['id']}/gmail-draft")
    assert response.status_code == 409
    assert not fake.requests
