"""M11 hardening gate: Google failures become clean API errors; the token file is written safely.

Complements `test_m11_gmail_draft.py` (the happy path) with the paths a real Google answers on.
"""

import os
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import requests
from fastapi.testclient import TestClient
from google.auth.exceptions import RefreshError

from skarbonka.api.deps import get_gmail, get_mail_config
from skarbonka.reports.gmail import TOKEN_FILE, GmailClient, MailConfig, save_token
from tests.milestones.test_m10_reports import settlement  # noqa: F401  (fixture)
from tests.milestones.test_m11_gmail_draft import PARENTS, TEMPLATE, TOKEN, send

GOOGLE_TEXT = f"Google says no, here is a secret: {TOKEN}"


class FailingSession:
    """A session whose Gmail call fails the way `requests` fails."""

    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls = 0

    def request(self, method: str, url: str, json: dict[str, Any]) -> Any:
        self.calls += 1
        raise self.error


def http_error(status_code: int) -> requests.HTTPError:
    return requests.HTTPError(GOOGLE_TEXT, response=SimpleNamespace(status_code=status_code))


def draft_with(client: TestClient, settlement: dict[str, Any], error: Exception) -> Any:  # noqa: F811
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    overrides[get_gmail] = lambda: GmailClient(FailingSession(error))
    overrides[get_mail_config] = lambda: MailConfig(to=PARENTS, template=TEMPLATE)
    send(client, settlement)
    return client.post(f"/settlements/{settlement['id']}/gmail-draft")


def test_a_google_error_is_a_502_without_googles_text(
    client: TestClient,
    settlement: dict[str, Any],  # noqa: F811
) -> None:
    """A Gmail error answers 502 with the status only: its text could echo a secret."""
    response = draft_with(client, settlement, http_error(500))
    assert response.status_code == 502, response.text
    assert TOKEN not in response.text
    assert "500" in response.json()["detail"]


def test_a_rejected_token_asks_for_a_new_sign_in(
    client: TestClient,
    settlement: dict[str, Any],  # noqa: F811
) -> None:
    """Google answering 401 (revoked or 7-day token) is a 409 that names `gmail-auth`."""
    response = draft_with(client, settlement, http_error(401))
    assert response.status_code == 409, response.text
    assert "gmail-auth" in response.json()["detail"]
    assert TOKEN not in response.text


def test_no_connection_is_a_502_without_the_error_text(
    client: TestClient,
    settlement: dict[str, Any],  # noqa: F811
) -> None:
    """A dropped connection is a 502 too, never a 500 with a traceback."""
    response = draft_with(client, settlement, requests.ConnectionError(GOOGLE_TEXT))
    assert response.status_code == 502, response.text
    assert TOKEN not in response.text


def test_token_is_replaced_atomically_and_privately(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new token goes to a 0600 temp file in the same folder, then is renamed over the old."""
    folder = tmp_path / "gmail"
    folder.mkdir(mode=0o700)
    old = folder / TOKEN_FILE
    old.write_text("old")
    old.chmod(0o644)  # a wide-open file left from before
    seen: list[tuple[str, int]] = []
    real_replace = os.replace

    def spy(src: str | Path, dst: str | Path) -> None:
        seen.append((str(Path(src).parent), stat.S_IMODE(os.stat(src).st_mode)))
        real_replace(src, dst)

    monkeypatch.setattr("skarbonka.reports.gmail.os.replace", spy)
    save_token(folder, '{"token": "new"}')
    assert seen == [(str(folder), 0o600)]
    assert stat.S_IMODE(old.stat().st_mode) == 0o600
    assert old.read_text() == '{"token": "new"}'
    assert [p.name for p in folder.iterdir()] == [TOKEN_FILE]  # no temp file left behind


def test_a_refresh_google_refuses_asks_for_a_new_sign_in(
    client: TestClient,
    settlement: dict[str, Any],  # noqa: F811
) -> None:
    """After a 401 google-auth refreshes by itself; if Google refuses (access removed): 409."""
    response = draft_with(client, settlement, RefreshError(GOOGLE_TEXT))  # type: ignore[no-untyped-call]
    assert response.status_code == 409, response.text
    assert "gmail-auth" in response.json()["detail"]
    assert TOKEN not in response.text
