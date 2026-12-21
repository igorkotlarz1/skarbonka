"""The one-time Gmail authorization behind `skarbonka gmail-auth` (M11).

OAuth 2.0 for an installed app with PKCE: the owner consents in a browser, Google redirects it to
a local server on the loopback interface, and the code in that redirect is exchanged for a token
that has a refresh token. The scope is `gmail.compose` alone, but Google grants it more than this
code uses: create, read, update, delete and send drafts and messages. The stored token must
therefore be guarded like a password. The code, the PKCE verifier and the tokens never appear in
a log line, an exception message or the page the local server shows, so nothing in this module is
logged.
"""

import base64
import hashlib
import secrets
import time
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx

from skarbonka.mail.gmail import (
    NO_CONNECTION,
    Client,
    GmailApiError,
    GmailAuthError,
    GmailConfig,
    Token,
    read_client,
    write_token,
)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
# The scope also allows sending mail; only this code keeps to creating a draft.
SCOPE = "https://www.googleapis.com/auth/gmail.compose"
LOOPBACK = "127.0.0.1"
AGAIN = ": uruchom `skarbonka gmail-auth` ponownie"
NOT_GRANTED = "Nie udzielono zgody na dostęp do Gmaila" + AGAIN
BAD_STATE = "Odpowiedź Google nie pasuje do tego uruchomienia" + AGAIN
TIMED_OUT = "Nie dokończono autoryzacji Gmaila w {} s" + AGAIN
NO_PASTE = "Nie podano adresu z przeglądarki" + AGAIN
CODE_REJECTED = "Google odrzucił kod autoryzacji (HTTP {})" + AGAIN
NO_REFRESH_TOKEN = "Google nie zwrócił tokena odświeżania (HTTP {})" + AGAIN
PAGE = (
    '<!doctype html><html lang="pl"><head><meta charset="utf-8"><title>Skarbonka</title>'
    "</head><body><p>{}</p></body></html>"
)
# One text for every redirect that carries a code or an error: the state is checked and the code
# is exchanged only after this page was sent, so the page can never say "done" or "failed".
RESULT_IN_TERMINAL = "Wróć do terminala: tam jest wynik autoryzacji. Możesz zamknąć kartę."


def pkce_pair() -> tuple[str, str]:
    """A PKCE verifier and its S256 challenge (RFC 7636); the verifier is 128 random characters."""
    verifier = secrets.token_urlsafe(96)  # 96 random bytes make 128 characters, the RFC's maximum
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def build_auth_url(client: Client, redirect_uri: str, state: str, challenge: str) -> str:
    """Google's consent page: `gmail.compose` alone, a refresh token, consent asked each time."""
    query = urlencode(
        {
            "client_id": client.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    return f"{AUTH_URL}?{query}"


def exchange_code(
    client: Client,
    code: str,
    verifier: str,
    redirect_uri: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> Token:
    """Turn the code from the redirect into a token that has a refresh token.

    The verifier proves that the app exchanging the code is the one that asked for it. The
    messages of the errors raised here are fixed Polish text: never the code, the verifier, the
    client secret or a token.
    """
    try:
        with httpx.Client(transport=transport, timeout=30) as http:
            response = http.post(
                client.token_uri,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": verifier,
                    "redirect_uri": redirect_uri,
                    "client_id": client.client_id,
                    "client_secret": client.client_secret,
                },
            )
    except httpx.HTTPError:
        raise GmailApiError(NO_CONNECTION) from None
    if not response.is_success:
        raise GmailAuthError(CODE_REJECTED.format(response.status_code))
    try:
        document: object = response.json()
    except ValueError:  # not JSON, for example a proxy's HTML page
        document = None
    if not isinstance(document, dict):
        raise GmailAuthError(NO_REFRESH_TOKEN.format(response.status_code))
    refresh_token = document.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise GmailAuthError(NO_REFRESH_TOKEN.format(response.status_code))
    access_token = document.get("access_token")
    expires_in = document.get("expires_in")
    if not isinstance(access_token, str) or not isinstance(expires_in, (int, float)):
        raise GmailApiError("Google returned HTTP 200 without an access token")
    return Token(access_token, refresh_token, time.time() + expires_in)


def authorize(
    config: GmailConfig,
    *,
    console: bool = False,
    timeout: float = 300.0,
    transport: httpx.BaseTransport | None = None,
    open_browser: Callable[[str], object] = webbrowser.open,
    say: Callable[[str], None] = print,
) -> None:
    """Run the Gmail consent flow once and store the token where `create_draft` reads it.

    The owner consents in a browser and Google redirects it back with a code, which is exchanged
    for a token. With `console` nothing listens for that redirect: the owner pastes the address
    the browser ended on instead. `say` and `open_browser` are replaced in tests.
    """
    config.token_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    client = read_client(config.client_secret_path)
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(32)

    def announce(redirect_uri: str) -> None:
        url = build_auth_url(client, redirect_uri, state, challenge)
        say("Otwórz w przeglądarce i zezwól na dostęp do Gmaila w zakresie gmail.compose:")
        say(url)
        try:
            opened = open_browser(url)
        except Exception:  # pragma: no cover - a broken $BROWSER must not end the authorization
            opened = False
        if not opened:  # WSL without a browser, a headless server: the address is printed above
            say("Nie udało się otworzyć przeglądarki: otwórz powyższy adres ręcznie.")

    if console:
        redirect_uri = _unused_loopback_uri()
        announce(redirect_uri)
        query = _pasted_query()
    else:
        redirect_uri, query = _serve(timeout, announce)
    code = _code(query, state)
    token = exchange_code(client, code, verifier, redirect_uri, transport=transport)
    write_token(config.token_path, token)


def _serve(timeout: float, announce: Callable[[str], None]) -> tuple[str, dict[str, str]]:
    """Wait for Google's redirect on a free loopback port; serve nothing else but that page.

    Returns the redirect URI and the query of the redirect. `announce` gets the redirect URI once
    the port is known, before the waiting starts.
    """
    received: dict[str, str] | None = None

    class Redirect(BaseHTTPRequestHandler):
        """Answers the browser once. Nothing is logged: the request line carries the code."""

        timeout = 5.0  # a connection a browser opens "just in case" must not stall the real one

        def do_GET(self) -> None:
            nonlocal received
            params = dict(parse_qsl(urlsplit(self.path).query, keep_blank_values=True))
            if "code" not in params and "error" not in params:  # favicon.ico and the like
                self.send_error(404)
                return
            received = params
            self._page(RESULT_IN_TERMINAL)

        def _page(self, text: str) -> None:
            body = PAGE.format(text).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Silent on purpose: the default log line would print the authorization code."""

    server = HTTPServer((LOOPBACK, 0), Redirect)
    try:
        redirect_uri = f"http://{LOOPBACK}:{server.server_address[1]}"
        announce(redirect_uri)
        deadline = time.monotonic() + timeout
        while True:
            if received is not None:
                return redirect_uri, received
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise GmailAuthError(TIMED_OUT.format(timeout))
            server.timeout = remaining
            server.handle_request()
    finally:
        server.server_close()


def _unused_loopback_uri() -> str:
    """A loopback redirect URI for the console flow: its port is bound for an instant, then free."""
    with HTTPServer((LOOPBACK, 0), BaseHTTPRequestHandler) as server:
        return f"http://{LOOPBACK}:{server.server_address[1]}"


def _pasted_query() -> dict[str, str]:
    """The redirect the browser ended on, pasted by the owner; only the part after "?" is kept."""
    try:
        pasted = input("Wklej adres, na który przeszła przeglądarka: ")
    except EOFError:  # no terminal to read from
        raise GmailAuthError(NO_PASTE) from None
    return dict(parse_qsl(pasted.partition("?")[2], keep_blank_values=True))


def _code(query: dict[str, str], state: str) -> str:
    """The authorization code in Google's redirect, once the redirect is shown to be ours."""
    if query.get("state") != state:
        raise GmailAuthError(BAD_STATE)
    code = query.get("code")
    if "error" in query or not code:
        raise GmailAuthError(NOT_GRANTED)
    return code
