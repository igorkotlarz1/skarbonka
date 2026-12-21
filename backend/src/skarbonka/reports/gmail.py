"""Gmail drafts over the REST API (M11).

Skarbonka's code only ever calls `drafts.create` and never `send`. The `gmail.compose` scope
it asks for is broader than that: Google lets its holder create, read, update and delete
drafts and send mail. The token file is therefore as sensitive as a password.

The OAuth token lives in `Settings.gmail_dir`, outside the repository, readable only by
the owner. Neither the token nor its path is ever logged.
"""

import base64
import json
import os
import tempfile
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Protocol, cast

import requests
from google.auth.exceptions import RefreshError

# The narrowest scope that can create drafts. It cannot read the mailbox, but it does allow
# sending mail, so its token must be guarded like a password. Skarbonka only calls drafts.create.
SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]
DRAFTS_URL = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
CLIENT_FILE = "gmail-client.json"
TOKEN_FILE = "gmail-token.json"  # noqa: S105 (a file name, not a secret)

# The remedy for `GmailNotAuthorizedError`, shared by every endpoint that raises it.
NOT_AUTHORIZED_MESSAGE = "Gmail is not authorized: run `uv run skarbonka gmail-auth`"


class GmailNotAuthorizedError(RuntimeError):
    """No usable token: none yet, expired, or rejected by Gmail. Run `skarbonka gmail-auth`."""


class GmailApiError(RuntimeError):
    """Gmail refused the request or could not answer.

    The text never quotes Google's answer, which may echo the token.
    """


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
        try:
            response = self._session.request("POST", DRAFTS_URL, json={"message": {"raw": raw}})
            response.raise_for_status()
        except requests.exceptions.HTTPError as exc:
            # `from None`: Google's answer, and the exception's own text, may echo the token, so
            # neither may travel into a traceback or a log with the exception raised instead.
            status: int | None = getattr(exc.response, "status_code", None)
            if status == 401:
                raise GmailNotAuthorizedError("Gmail rejected the token") from None
            raise GmailApiError(f"Gmail answered HTTP {status}") from None
        except RefreshError:
            # google-auth refreshed after a 401 and Google refused: access removed or expired.
            raise GmailNotAuthorizedError("Gmail refused to refresh the token") from None
        except requests.exceptions.RequestException:
            raise GmailApiError("No connection to Gmail") from None
        try:
            draft: object = response.json()
        except ValueError:  # the body is not JSON; requests answers with a ValueError subclass
            draft = None
        draft_id = draft.get("id") if isinstance(draft, dict) else None
        if not isinstance(draft_id, str):
            raise GmailApiError("Gmail returned an unreadable answer")
        return draft_id


def save_token(folder: Path, token_json: str) -> None:
    """Write the token readable by the owner only (0600), creating the folder (0700).

    The token goes to a 0600 temp file in the same folder, is flushed to disk and is then
    renamed over the old one, so a crash leaves either the old token or the new one, never
    a half-written mix.
    """
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=folder, prefix=f".{TOKEN_FILE}.")
    temp = Path(temp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token_json)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, folder / TOKEN_FILE)
    finally:
        temp.unlink(missing_ok=True)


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
