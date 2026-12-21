"""Synthetic credentials and a fake Google for the mail tests.

Nothing here is real: the client id, the secret and the tokens are made up, and every
request goes to an `httpx.MockTransport`. No test touches the network or the real home
directory.
"""

import json
import time
from pathlib import Path
from typing import Any

CLIENT_ID = "client-id.apps.googleusercontent.com"
CLIENT_SECRET = "synthetic-client-secret"  # noqa: S105
TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105
ACCESS = "synthetic-access-token"
REFRESH = "synthetic-refresh-token"
DRAFTS_URL = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"


def write_client_secret(path: Path) -> Path:
    """Google's client secret file for a Desktop ("installed") app."""
    path.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": CLIENT_ID,
                    "client_secret": CLIENT_SECRET,
                    "token_uri": TOKEN_URI,
                    "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                    "redirect_uris": ["http://localhost"],
                }
            }
        ),
        encoding="utf-8",
    )
    return path


def token_response(
    *,
    refresh_token: str | None = REFRESH,
    access_token: str = ACCESS,
    expires_in: int = 3600,
) -> dict[str, Any]:
    """The JSON Google answers the token endpoint with."""
    document: dict[str, Any] = {"access_token": access_token, "expires_in": expires_in}
    if refresh_token is not None:
        document["refresh_token"] = refresh_token
    return document


def write_token_file(path: Path, *, expires_in: int = 3600) -> Path:
    """A stored token file, as `write_token` would leave it."""
    path.write_text(
        json.dumps(
            {
                "access_token": ACCESS,
                "refresh_token": REFRESH,
                "expires_at": time.time() + expires_in,
            }
        ),
        encoding="utf-8",
    )
    path.chmod(0o600)
    return path
