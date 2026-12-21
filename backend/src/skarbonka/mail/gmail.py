"""A Gmail draft of the settlement mail (M11).

`create_draft` only ever creates a draft: the owner reads it in Gmail and sends it
themselves. The OAuth token stored by `skarbonka gmail-auth` is refreshed here when it
is about to expire. Tokens, the client secret and the mail itself never appear in a log
line or an exception message, so nothing in this module is logged.
"""

import base64
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

import httpx

from skarbonka.config import GMAIL_TOKEN_PATH, Settings

DRAFTS_URL = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
# The Gmail web UI opens a draft by the id of its message, not by the id of the draft.
DRAFTS_WEB_URL = "https://mail.google.com/mail/u/0/#drafts?compose="
REFRESH_MARGIN = 60.0  # a token that expires within this many seconds is refreshed first
NO_AUTH = "Brak autoryzacji Gmaila: uruchom `skarbonka gmail-auth`"
AUTH_EXPIRED = "Autoryzacja Gmaila wygasła: uruchom `skarbonka gmail-auth`"
NO_CLIENT_FILE = "Brak pliku client_secret.json: uruchom `skarbonka gmail-auth`"
NO_CONNECTION = "Brak połączenia z Gmailem"
UNREADABLE = "Gmail returned an unreadable answer"
# A Google error code, matched in full: letters and "_" only, so no free text can get through.
ERROR_CODE = re.compile(r"[A-Za-z_]{1,40}")


@dataclass(frozen=True)
class GmailConfig:
    """What `create_draft` needs: the parents' addresses and where the credentials are."""

    recipients: tuple[str, ...]
    token_path: Path
    client_secret_path: Path


@dataclass(frozen=True)
class Draft:
    """A draft in the owner's Gmail."""

    id: str
    url: str  # opens the draft in a browser


class GmailAuthError(Exception):
    """The owner has to run `skarbonka gmail-auth`; the message tells them so in Polish."""


class GmailApiError(Exception):
    """Google answered with an error that is not an authorization problem, or did not answer."""


@dataclass(frozen=True)
class Token:
    """The token file written by `skarbonka gmail-auth`."""

    access_token: str
    refresh_token: str
    expires_at: float  # epoch seconds


@dataclass(frozen=True)
class Client:
    """The "installed" application in Google's client secret file."""

    client_id: str
    client_secret: str
    token_uri: str


def default_token_path() -> Path:
    """Where `skarbonka gmail-auth` stores the token: outside the repo, never in git."""
    return GMAIL_TOKEN_PATH


def load_gmail_config(settings: Settings) -> GmailConfig:
    """The settings as a `GmailConfig`; blank addresses in `gmail_recipients` are dropped."""
    recipients = tuple(a.strip() for a in settings.gmail_recipients.split(",") if a.strip())
    return GmailConfig(
        recipients=recipients,
        token_path=settings.gmail_token_path,
        client_secret_path=settings.gmail_client_secret_path,
    )


def create_draft(
    config: GmailConfig,
    message: EmailMessage,
    *,
    transport: httpx.BaseTransport | None = None,
) -> Draft:
    """Create a draft of `message` in the owner's Gmail. Nothing is ever sent."""
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    with httpx.Client(transport=transport, timeout=30) as http:
        try:
            token = _access_token(config, http)
            response = http.post(
                DRAFTS_URL,
                headers={"Authorization": f"Bearer {token.access_token}"},
                json={"message": {"raw": raw}},
            )
        except httpx.HTTPError:
            # Google is unreachable (offline, DNS, timeout). `from None` keeps the request and
            # its URL out of the message; the endpoint turns this into a 502.
            raise GmailApiError(NO_CONNECTION) from None
    if response.status_code == httpx.codes.UNAUTHORIZED:
        raise GmailAuthError(AUTH_EXPIRED)
    if not response.is_success:
        raise GmailApiError(_error_message(response))
    document: object = _json(response)
    draft_id = _field(document, "id")
    message_id = _field(document, "message", "id")
    if not isinstance(draft_id, str) or not isinstance(message_id, str):
        raise GmailApiError("Gmail returned HTTP 200 without the draft id")
    return Draft(id=draft_id, url=DRAFTS_WEB_URL + message_id)


def _access_token(config: GmailConfig, http: httpx.Client) -> Token:
    """The stored token, refreshed and stored again first when it is about to expire."""
    token = _read_token(config.token_path)
    if token.expires_at - time.time() < REFRESH_MARGIN:
        token = _refresh(token, read_client(config.client_secret_path), http)
        write_token(config.token_path, token)
    return token


def _read_token(path: Path) -> Token:
    try:
        stored: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # no file, unreadable, or not JSON
        raise GmailAuthError(NO_AUTH) from None
    access_token = _field(stored, "access_token")
    refresh_token = _field(stored, "refresh_token")
    expires_at = _field(stored, "expires_at")
    if not isinstance(access_token, str) or not isinstance(refresh_token, str):
        raise GmailAuthError(NO_AUTH)
    if not isinstance(expires_at, (int, float)):
        raise GmailAuthError(NO_AUTH)
    return Token(access_token, refresh_token, expires_at)


def read_client(path: Path) -> Client:
    """Google's client secret file for a Desktop app, the one with an "installed" section."""
    try:
        document: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise GmailAuthError(NO_CLIENT_FILE) from None
    client_id = _field(document, "installed", "client_id")
    client_secret = _field(document, "installed", "client_secret")
    token_uri = _field(document, "installed", "token_uri")
    if isinstance(client_id, str) and isinstance(client_secret, str) and isinstance(token_uri, str):
        return Client(client_id, client_secret, token_uri)
    raise GmailAuthError(NO_CLIENT_FILE)


def _refresh(token: Token, client: Client, http: httpx.Client) -> Token:
    """A new access token for the same refresh token: Google does not send that one again."""
    try:
        response = http.post(
            client.token_uri,
            data={
                "grant_type": "refresh_token",
                "refresh_token": token.refresh_token,
                "client_id": client.client_id,
                "client_secret": client.client_secret,
            },
        )
    except httpx.HTTPError:
        raise GmailApiError(NO_CONNECTION) from None
    # invalid_grant: the refresh token was revoked, or was a 7-day token of an app in "Testing"
    if response.status_code == httpx.codes.BAD_REQUEST:
        raise GmailAuthError(AUTH_EXPIRED)
    if not response.is_success:
        raise GmailApiError(_error_message(response))
    document: object = _json(response)
    access_token = _field(document, "access_token")
    expires_in = _field(document, "expires_in")
    if not isinstance(access_token, str) or not isinstance(expires_in, (int, float)):
        raise GmailApiError("Google returned HTTP 200 without a new access token")
    return Token(access_token, token.refresh_token, time.time() + expires_in)


def write_token(path: Path, token: Token) -> None:
    """Replace the token file atomically, readable by the owner only (mode 0600)."""
    stored = {
        "access_token": token.access_token,
        "refresh_token": token.refresh_token,
        "expires_at": token.expires_at,
    }
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(fd, 0o600)
            json.dump(stored, handle)
            handle.flush()
            os.fsync(fd)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)  # a no-op once the file was moved into place


def _json(response: httpx.Response) -> object:
    """The parsed JSON body of a successful answer.

    A body that is not JSON (a proxy's HTML page, a cut-off answer) is an error with a fixed
    message: the body itself never gets into an exception.
    """
    try:
        return response.json()
    except ValueError:  # JSONDecodeError and UnicodeDecodeError are both ValueErrors
        raise GmailApiError(UNREADABLE) from None


def _error_message(response: httpx.Response) -> str:
    """The status code and, when Google sent an error code, that code.

    Google's free text (the Gmail `message`, the token endpoint's `error_description`) is never
    repeated: it could echo a secret from the request, and this text ends up in the API's
    `detail`. Only a code made of letters and "_" is accepted, so nothing else can slip through.
    """
    try:
        document: object = response.json()
    except ValueError:  # not JSON, for example a proxy's HTML page
        document = None
    status = f"HTTP {response.status_code}"
    # The Gmail API names the error in `error.status` (PERMISSION_DENIED, NOT_FOUND, ...); the
    # token endpoint has the code in `error` itself (invalid_grant, ...).
    for code in (_field(document, "error", "status"), _field(document, "error")):
        if isinstance(code, str) and ERROR_CODE.fullmatch(code):
            return f"{status}: {code}"
    return status


def _field(document: object, *path: str) -> object:
    """The member at `path` in a parsed JSON document, or None when there is no such member."""
    for key in path:
        if not isinstance(document, dict):
            return None
        document = document.get(key)
    return document
