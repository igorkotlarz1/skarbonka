"""Gmail drafts over the REST API (M11). This module can create drafts and nothing else.

The OAuth token lives in `Settings.gmail_dir`, outside the repository, readable only by
the owner. Neither the token nor its path is ever logged.
"""

import base64
import json
import os
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Protocol, cast

# The narrowest scope that can create drafts; it cannot read the mailbox.
SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]
DRAFTS_URL = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
CLIENT_FILE = "gmail-client.json"
TOKEN_FILE = "gmail-token.json"  # noqa: S105 (a file name, not a secret)


class GmailNotAuthorizedError(RuntimeError):
    """No usable token yet: run `uv run skarbonka gmail-auth` once."""


@dataclass(frozen=True)
class MailConfig:
    to: list[str]
    template: str


class _Response(Protocol):
    def raise_for_status(self) -> Any: ...
    def json(self) -> Any: ...


class HttpSession(Protocol):
    """What the client needs from google-auth's AuthorizedSession."""

    def request(self, method: str, url: str, json: dict[str, Any]) -> _Response: ...


class GmailDrafts(Protocol):
    def create_draft(self, message: EmailMessage) -> str: ...


class GmailClient:
    def __init__(self, session: HttpSession) -> None:
        self._session = session

    def create_draft(self, message: EmailMessage) -> str:
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        response = self._session.request("POST", DRAFTS_URL, json={"message": {"raw": raw}})
        response.raise_for_status()
        draft_id: str = response.json()["id"]
        return draft_id


def save_token(folder: Path, token_json: str) -> None:
    """Write the token readable by the owner only (0600), creating the folder (0700)."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / TOKEN_FILE
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(token_json)
    path.chmod(0o600)


def load_credentials(folder: Path) -> Any:
    from google.oauth2.credentials import Credentials

    path = folder / TOKEN_FILE
    if not path.is_file():
        raise GmailNotAuthorizedError("no Gmail token")
    info = json.loads(path.read_text("utf-8"))
    return Credentials.from_authorized_user_info(info, SCOPES)  # type: ignore[no-untyped-call]


def client_from_folder(folder: Path) -> GmailClient:
    """A client whose session refreshes the access token by itself when it expires."""
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import AuthorizedSession, Request

    credentials = load_credentials(folder)
    if not credentials.valid:
        try:
            credentials.refresh(Request())
        except RefreshError as exc:
            # In Google's "Testing" mode refresh tokens expire after 7 days.
            raise GmailNotAuthorizedError("Gmail token expired") from exc
        save_token(folder, credentials.to_json())
    session = AuthorizedSession(credentials)  # type: ignore[no-untyped-call]
    return GmailClient(cast(HttpSession, session))


def authorize(folder: Path) -> None:
    """One-time browser sign-in. Needs the OAuth client file from Google Cloud."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    client = folder / CLIENT_FILE
    if not client.is_file():
        raise FileNotFoundError(f"put the OAuth client JSON from Google Cloud at {client}")
    flow = InstalledAppFlow.from_client_secrets_file(str(client), SCOPES)
    credentials = flow.run_local_server(port=0, open_browser=True)
    save_token(folder, credentials.to_json())
