"""M11 gate: a Gmail draft with both reports attached; never a sent email.

Gmail is replaced at the HTTP boundary: the real client runs against a fake session,
so the request it would make (URL and payload) is what the tests check.
"""

import base64
import email
import email.policy
import json
import logging
import stat
from decimal import Decimal
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from skarbonka.api.deps import get_gmail, get_mail_config
from skarbonka.config import REPO_ROOT, Settings
from skarbonka.reports.gmail import (
    DRAFTS_URL,
    SCOPES,
    TOKEN_FILE,
    GmailClient,
    MailConfig,
    load_credentials,
    save_token,
)
from tests.milestones.test_m10_reports import TOTAL, settlement  # noqa: F401  (fixture)

PARENTS = ["mama@example.com", "tata@example.com"]
TEMPLATE = "Temat: Zakupy {{ period }}\n\nCześć! Do zwrotu: {{ total }}.\nIgor\n"
TOKEN = "ya29.secret-access-token"  # noqa: S105 (fake)


class FakeResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._payload


class FakeSession:
    """Stands in for google-auth's AuthorizedSession: records every request."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, json: dict[str, Any]) -> FakeResponse:
        self.calls.append((method, url, json))
        return FakeResponse({"id": "r-draft-1", "message": {"id": "m-1"}})


@pytest.fixture
def gmail(client: TestClient) -> FakeSession:
    fake = FakeSession()
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    overrides[get_gmail] = lambda: GmailClient(fake)
    overrides[get_mail_config] = lambda: MailConfig(to=PARENTS, template=TEMPLATE)
    return fake


def send(client: TestClient, settlement: dict[str, Any]) -> None:  # noqa: F811
    response = client.post(f"/settlements/{settlement['id']}/send")
    assert response.status_code == 200, response.text


def drafted_message(fake: FakeSession) -> EmailMessage:
    [(_, _, payload)] = fake.calls
    raw = base64.urlsafe_b64decode(payload["message"]["raw"])
    parsed = email.message_from_bytes(raw, policy=email.policy.default)  # decodes headers
    return parsed


def test_message_has_both_attachments_and_template_body(
    client: TestClient,
    settlement: dict[str, Any],  # noqa: F811
    gmail: FakeSession,
) -> None:
    send(client, settlement)
    response = client.post(f"/settlements/{settlement['id']}/gmail-draft")
    assert response.status_code == 200, response.text

    message = drafted_message(gmail)
    assert message["To"] == ", ".join(PARENTS)
    assert message["Subject"] == "Zakupy 1.06–30.06.2026"
    body = next(p for p in message.walk() if p.get_content_type() == "text/plain")
    text = body.get_content()
    assert "Do zwrotu: 292,40\xa0zł." in text
    attachments = {
        p.get_filename(): p.get_content_type() for p in message.walk() if p.get_filename()
    }
    assert attachments == {
        "rozliczenie_1.6-30.6.2026.pdf": "application/pdf",
        "rozliczenie_1.6-30.6.2026.xlsx": (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    }
    pdf = next(p for p in message.walk() if p.get_filename(failobj="").endswith(".pdf"))
    assert pdf.get_content().startswith(b"%PDF")


def test_creates_draft_never_sends(
    client: TestClient,
    db: Session,
    settlement: dict[str, Any],  # noqa: F811
    gmail: FakeSession,
) -> None:
    send(client, settlement)
    response = client.post(f"/settlements/{settlement['id']}/gmail-draft")
    assert response.status_code == 200, response.text

    assert [(method, url) for method, url, _ in gmail.calls] == [("POST", DRAFTS_URL)]
    assert DRAFTS_URL.endswith("/users/me/drafts")
    assert not hasattr(GmailClient, "send")
    out = response.json()
    assert out["gmail_draft_id"] == "r-draft-1"
    assert out["drafted_at"] is not None
    # Creating the draft does not touch the money.
    assert Decimal(out["total"]) == TOTAL


def test_draft_only_for_sent_settlement(
    client: TestClient,
    settlement: dict[str, Any],  # noqa: F811
    gmail: FakeSession,
) -> None:
    response = client.post(f"/settlements/{settlement['id']}/gmail-draft")
    assert response.status_code == 409
    assert gmail.calls == []


def test_token_outside_repo_and_never_logged(
    client: TestClient,
    settlement: dict[str, Any],  # noqa: F811
    gmail: FakeSession,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    with pytest.raises(ValidationError, match="outside the repository"):
        Settings(database_url="postgresql://x", gmail_dir=REPO_ROOT / "secrets")

    folder = tmp_path / "skarbonka"
    token = {
        "token": TOKEN,
        "refresh_token": "1//refresh-secret",
        "client_id": "client.apps.googleusercontent.com",
        "client_secret": "client-secret",
        "scopes": SCOPES,
        "expiry": "2999-01-01T00:00:00Z",
    }
    with caplog.at_level(logging.DEBUG):
        save_token(folder, json.dumps(token))
        credentials = load_credentials(folder)
        send(client, settlement)
        response = client.post(f"/settlements/{settlement['id']}/gmail-draft")
    assert response.status_code == 200, response.text
    assert credentials.token == TOKEN
    assert stat.S_IMODE((folder / TOKEN_FILE).stat().st_mode) == 0o600
    for secret in (TOKEN, "1//refresh-secret", "client-secret", str(folder)):
        assert secret not in caplog.text
