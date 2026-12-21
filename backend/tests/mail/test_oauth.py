"""The one-time Gmail authorization: PKCE, the consent URL and the code exchange (M11).

Every request to Google goes through an `httpx.MockTransport`; the only real socket is
the loopback one the local server opens, which the test drives itself.
"""

import base64
import hashlib
import json
import secrets
import stat
import threading
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from skarbonka.mail.gmail import (
    GmailApiError,
    GmailAuthError,
    GmailConfig,
    Token,
)
from skarbonka.mail.oauth import (
    AUTH_URL,
    SCOPE,
    authorize,
    build_auth_url,
    exchange_code,
    pkce_pair,
)
from tests.mail.helpers import (
    ACCESS,
    CLIENT_ID,
    CLIENT_SECRET,
    REFRESH,
    TOKEN_URI,
    token_response,
    write_client_secret,
)

CODE = "synthetic-authorization-code"
VERIFIER = "synthetic-code-verifier"
REDIRECT = "http://127.0.0.1:51234"
STATE = "synthetic-state"


def client() -> Any:
    """The `Client` the app reads from the client secret file."""
    from skarbonka.mail.gmail import Client

    return Client(CLIENT_ID, CLIENT_SECRET, TOKEN_URI)


def secret_free(text: str) -> bool:
    """True when the text holds none of the values that must never leak."""
    return not any(
        secret in text
        for secret in (CODE, VERIFIER, CLIENT_SECRET, ACCESS, REFRESH, "ya29.", "1//")
    )


# --- PKCE --------------------------------------------------------------------------------------


def test_pkce_pair_challenge_is_the_s256_hash_of_the_verifier() -> None:
    """The challenge is base64url(SHA-256(verifier)) without padding, as RFC 7636 says."""
    verifier, challenge = pkce_pair()
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    assert challenge == base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    assert "=" not in challenge


def test_pkce_pair_verifier_is_long_and_different_every_time() -> None:
    """Two pairs differ: the verifier is random and long enough for the RFC's maximum."""
    first, first_challenge = pkce_pair()
    second, second_challenge = pkce_pair()
    assert first != second
    assert first_challenge != second_challenge
    assert 43 <= len(first) <= 128
    assert len(second) <= 128


# --- the consent URL ----------------------------------------------------------------------------


def test_build_auth_url_asks_for_drafts_only_and_a_refresh_token() -> None:
    """The scope is `gmail.compose` alone, with `offline` access and a fresh consent."""
    url = build_auth_url(client(), REDIRECT, STATE, "the-challenge")
    assert url.startswith(f"{AUTH_URL}?")
    query = dict(parse_qsl(urlsplit(url).query))
    assert query["scope"] == SCOPE
    assert query["scope"] == "https://www.googleapis.com/auth/gmail.compose"
    assert query["access_type"] == "offline"
    assert query["prompt"] == "consent"
    assert query["code_challenge_method"] == "S256"
    assert query["code_challenge"] == "the-challenge"
    assert query["state"] == STATE
    assert query["redirect_uri"] == REDIRECT
    assert query["response_type"] == "code"
    assert query["client_id"] == CLIENT_ID


def test_build_auth_url_asks_for_nothing_but_drafts() -> None:
    """No reading, no sending: the scope list has exactly one entry."""
    url = build_auth_url(client(), REDIRECT, STATE, "the-challenge")
    scope = dict(parse_qsl(urlsplit(url).query))["scope"]
    assert len(scope.split()) == 1


# --- the code exchange --------------------------------------------------------------------------


def test_exchange_code_returns_a_token_with_the_refresh_token() -> None:
    """A good answer becomes a token that carries the refresh token and an expiry."""
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    token = exchange_code(client(), CODE, VERIFIER, REDIRECT, transport=transport)
    assert isinstance(token, Token)
    assert token.access_token == ACCESS
    assert token.refresh_token == REFRESH
    assert token.expires_at > 0


def test_exchange_code_sends_the_code_the_verifier_and_the_client_id() -> None:
    """The token request carries the PKCE verifier and the redirect URI."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=token_response())

    exchange_code(
        client(),
        CODE,
        VERIFIER,
        REDIRECT,
        transport=httpx.MockTransport(handler),
    )
    assert len(seen) == 1
    body = parse_qsl(seen[0].content.decode())
    fields = dict(body)
    assert fields["grant_type"] == "authorization_code"
    assert fields["code"] == CODE
    assert fields["code_verifier"] == VERIFIER
    assert fields["redirect_uri"] == REDIRECT
    assert fields["client_id"] == CLIENT_ID


def test_exchange_code_without_a_refresh_token_is_an_auth_error() -> None:
    """Google that sends no refresh token means "run it again", not a crash."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=token_response(refresh_token=None))
    )
    with pytest.raises(GmailAuthError) as caught:
        exchange_code(client(), CODE, VERIFIER, REDIRECT, transport=transport)
    assert secret_free(str(caught.value))
    assert "odświeżania" in str(caught.value)


def test_exchange_code_with_an_empty_refresh_token_is_an_auth_error() -> None:
    """An empty refresh token is as good as none."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=token_response(refresh_token=""))
    )
    with pytest.raises(GmailAuthError):
        exchange_code(client(), CODE, VERIFIER, REDIRECT, transport=transport)


def test_exchange_code_rejected_by_google_is_an_auth_error() -> None:
    """HTTP 400 from the token endpoint is an authorization problem."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(400, json={"error": "invalid_grant"})
    )
    with pytest.raises(GmailAuthError) as caught:
        exchange_code(client(), CODE, VERIFIER, REDIRECT, transport=transport)
    assert "400" in str(caught.value)
    assert secret_free(str(caught.value))


def test_exchange_code_without_a_connection_is_an_api_error() -> None:
    """No route to Google is an API error, and the message says nothing about the request."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(GmailApiError) as caught:
        exchange_code(client(), CODE, VERIFIER, REDIRECT, transport=httpx.MockTransport(handler))
    assert secret_free(str(caught.value))


def test_exchange_code_errors_never_leak_the_secrets() -> None:
    """No error message holds the code, the verifier, the client secret or a token."""
    cases = [
        httpx.MockTransport(lambda request: httpx.Response(400, json={"error": "invalid_grant"})),
        httpx.MockTransport(
            lambda request: httpx.Response(200, json=token_response(refresh_token=None))
        ),
    ]
    for transport in cases:
        with pytest.raises((GmailAuthError, GmailApiError)) as caught:
            exchange_code(client(), CODE, VERIFIER, REDIRECT, transport=transport)
        message = str(caught.value)
        assert CODE not in message
        assert VERIFIER not in message
        assert CLIENT_SECRET not in message
        assert ACCESS not in message
        assert REFRESH not in message


# --- the console flow ---------------------------------------------------------------------------


def config_for(tmp_path: Path) -> GmailConfig:
    """A `GmailConfig` that keeps everything under `tmp_path`, never in the real home."""
    secret = write_client_secret(tmp_path / "client_secret.json")
    return GmailConfig(
        recipients=("mama@example.test",),
        token_path=tmp_path / "config" / "gmail_token.json",
        client_secret_path=secret,
    )


def paste(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    """The owner pastes the address the browser ended on."""
    monkeypatch.setattr("builtins.input", lambda prompt="": text)


def test_authorize_console_rejects_a_redirect_from_another_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A state that does not match this run is refused before any code is used."""
    config = config_for(tmp_path)
    paste(monkeypatch, f"http://127.0.0.1:1234/?code={CODE}&state=someone-elses-state")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    with pytest.raises(GmailAuthError) as caught:
        authorize(config, console=True, transport=transport, say=lambda text: None)
    assert "nie pasuje" in str(caught.value)
    assert secret_free(str(caught.value))
    assert not config.token_path.exists()


def test_authorize_console_refuses_when_the_owner_denied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`error=access_denied` from Google is an authorization error, not a wrong-state one."""
    config = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))

    def fake_input(prompt: str = "") -> str:
        return f"http://127.0.0.1:1234/?error=access_denied&state={_last_state(monkeypatch)}"

    monkeypatch.setattr("builtins.input", fake_input)
    with pytest.raises(GmailAuthError) as caught:
        authorize(config, console=True, transport=transport, say=lambda text: None)
    assert "zgody" in str(caught.value)
    assert secret_free(str(caught.value))
    assert not config.token_path.exists()


def test_authorize_console_prints_the_challenge_but_never_the_verifier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The printed address holds the challenge; the verifier stays inside the app."""
    gmail = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    said: list[str] = []

    def fake_input(prompt: str = "") -> str:
        return f"http://127.0.0.1:1234/?code={CODE}&state={_last_state(monkeypatch)}"

    monkeypatch.setattr("builtins.input", fake_input)
    authorize(gmail, console=True, transport=transport, say=said.append)

    url = next(line for line in said if line.startswith(AUTH_URL))
    verifier = _LAST_STATE["verifier"]
    assert verifier not in url
    # The challenge is the hash, so it cannot be turned back into the verifier.
    assert dict(parse_qsl(urlsplit(url).query))["code_challenge"] != verifier


def test_authorize_console_with_a_pasted_address_without_a_query(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An address without a query carries no code: the run says to paste it again."""
    gmail = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    paste(monkeypatch, "http://127.0.0.1:1234/")
    with pytest.raises(GmailAuthError) as caught:
        authorize(gmail, console=True, transport=transport, say=lambda text: None)
    assert secret_free(str(caught.value))
    assert not gmail.token_path.exists()


def test_authorize_console_stores_the_token_in_a_private_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A good paste stores the token: the file is 0600 in a 0700 directory."""
    config = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    states: list[str] = []

    def fake_input(prompt: str = "") -> str:
        states.append("asked")
        return f"http://127.0.0.1:1234/?code={CODE}&state={_last_state(monkeypatch)}"

    monkeypatch.setattr("builtins.input", fake_input)
    authorize(config, console=True, transport=transport, say=lambda text: None)

    assert config.token_path.exists()
    assert stat.S_IMODE(config.token_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(config.token_path.parent.stat().st_mode) == 0o700
    stored = json.loads(config.token_path.read_text(encoding="utf-8"))
    assert stored["access_token"] == ACCESS
    assert stored["refresh_token"] == REFRESH
    assert states == ["asked"]


def test_authorize_console_prints_an_url_with_the_state_and_the_challenge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The printed address carries the state and the challenge the run waits for."""
    config = config_for(tmp_path)
    said: list[str] = []
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))

    def fake_input(prompt: str = "") -> str:
        return f"http://127.0.0.1:1234/?code={CODE}&state={_last_state(monkeypatch)}"

    monkeypatch.setattr("builtins.input", fake_input)
    authorize(config, console=True, transport=transport, say=said.append)

    urls = [line for line in said if line.startswith(AUTH_URL)]
    assert len(urls) == 1
    query = dict(parse_qsl(urlsplit(urls[0]).query))
    assert query["code_challenge_method"] == "S256"
    assert query["scope"] == SCOPE
    assert query["state"]
    assert query["access_type"] == "offline"


def test_authorize_console_without_a_terminal_is_an_auth_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No input at all (a closed stdin) says what to do instead of raising EOFError."""

    def raise_eof(prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", raise_eof)
    config = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    with pytest.raises(GmailAuthError) as caught:
        authorize(config, console=True, transport=transport, say=lambda text: None)
    assert secret_free(str(caught.value))
    assert not config.token_path.exists()


# --- the local server flow ----------------------------------------------------------------------


_LAST_STATE: dict[str, str] = {}


def _last_state(monkeypatch: pytest.MonkeyPatch | None = None) -> str:
    """The state of the run in progress, captured from the printed URL."""
    return _LAST_STATE["state"]


@pytest.fixture(autouse=True)
def _capture_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remember the state of the current run so a fake browser can repeat it."""
    _LAST_STATE.clear()
    original = secrets.token_urlsafe

    def token_urlsafe(nbytes: int = 32) -> str:
        value = original(nbytes)
        if nbytes == 32:
            _LAST_STATE["state"] = value
        else:
            _LAST_STATE["verifier"] = value
        return value

    monkeypatch.setattr("skarbonka.mail.oauth.secrets.token_urlsafe", token_urlsafe)


def test_authorize_with_the_local_server_stores_the_token(
    tmp_path: Path,
) -> None:
    """The browser is redirected back to the loopback server; the token lands on disk."""
    config = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    pages: list[int] = []

    def open_browser(url: str) -> bool:
        """The "browser": follow the redirect to the local server with a code and the state."""
        query = dict(parse_qsl(urlsplit(url).query))
        redirect_uri = query["redirect_uri"]
        state = query["state"]

        def visit() -> None:
            # The loopback GET is a real request: the mock transport is only for Google.
            # It runs in a thread because the server starts accepting only after the
            # browser was opened, exactly as a real browser waits for the page.
            with httpx.Client(timeout=20) as browser:
                response = browser.get(redirect_uri, params={"code": CODE, "state": state})
            pages.append(response.status_code)

        threading.Thread(target=visit, daemon=True).start()
        return True

    authorize(config, transport=transport, open_browser=open_browser, say=lambda text: None)

    assert pages == [200]
    assert config.token_path.exists()
    assert stat.S_IMODE(config.token_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(config.token_path.parent.stat().st_mode) == 0o700
    stored = json.loads(config.token_path.read_text(encoding="utf-8"))
    assert stored["access_token"] == ACCESS
    assert stored["refresh_token"] == REFRESH


def test_authorize_with_the_local_server_exchanges_the_code_with_the_verifier(
    tmp_path: Path,
) -> None:
    """The token request carries the verifier of this run, not a stale one."""
    config = config_for(tmp_path)
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content)
        return httpx.Response(200, json=token_response())

    def open_browser(url: str) -> bool:
        query = dict(parse_qsl(urlsplit(url).query))
        redirect_uri = query["redirect_uri"]
        state = query["state"]

        def visit() -> None:
            with httpx.Client(timeout=20) as browser:
                browser.get(redirect_uri, params={"code": CODE, "state": state})

        threading.Thread(target=visit, daemon=True).start()
        return True

    authorize(
        config,
        transport=httpx.MockTransport(handler),
        open_browser=open_browser,
        say=lambda text: None,
    )
    assert len(bodies) == 1
    fields = dict(parse_qsl(bodies[0].decode()))
    assert fields["code"] == CODE
    assert fields["code_verifier"]
    assert fields["redirect_uri"].startswith("http://127.0.0.1:")


def test_authorize_with_the_local_server_refuses_a_redirect_with_a_wrong_state(
    tmp_path: Path,
) -> None:
    """A redirect that does not belong to this run never reaches the token endpoint."""
    config = config_for(tmp_path)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=token_response())

    def open_browser(url: str) -> bool:
        query = dict(parse_qsl(urlsplit(url).query))
        redirect_uri = query["redirect_uri"]

        def visit() -> None:
            with httpx.Client(timeout=20) as browser:
                browser.get(redirect_uri, params={"code": CODE, "state": "not-this-run"})

        threading.Thread(target=visit, daemon=True).start()
        return True

    with pytest.raises(GmailAuthError) as caught:
        authorize(
            config,
            transport=httpx.MockTransport(handler),
            open_browser=open_browser,
            say=lambda text: None,
        )
    assert "nie pasuje" in str(caught.value)
    assert not requests
    assert not config.token_path.exists()


# --- the page the local server shows -------------------------------------------------------


def _visit(
    redirect_uri: str, params: dict[str, str]
) -> tuple[list[int], list[str], threading.Thread]:
    """A fake browser: visits the loopback server once and keeps the status and the body.

    The visit runs in a thread because the server only starts accepting after `open_browser`
    returned. The caller joins the thread after `authorize` to read what the page said.
    """
    pages: list[int] = []
    bodies: list[str] = []

    def visit() -> None:
        with httpx.Client(timeout=20) as browser:
            response = browser.get(redirect_uri, params=params)
        pages.append(response.status_code)
        bodies.append(response.text)

    thread = threading.Thread(target=visit, daemon=True)
    thread.start()
    return pages, bodies, thread


def test_the_local_page_says_the_result_is_in_the_terminal(tmp_path: Path) -> None:
    """The page never says "done": it points the owner back to the terminal."""
    config = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    pages_seen: list[list[int]] = []
    bodies_seen: list[list[str]] = []
    threads: list[threading.Thread] = []

    def open_browser(url: str) -> bool:
        query = dict(parse_qsl(urlsplit(url).query))
        redirect_uri = query["redirect_uri"]
        state = query["state"]
        found_pages, found_bodies, thread = _visit(redirect_uri, {"code": CODE, "state": state})
        pages_seen.append(found_pages)
        bodies_seen.append(found_bodies)
        threads.append(thread)
        return True

    authorize(config, transport=transport, open_browser=open_browser, say=lambda text: None)
    threads[0].join(timeout=20)
    pages, bodies = pages_seen[0], bodies_seen[0]

    assert pages == [200]
    assert len(bodies) == 1
    body = bodies[0]
    assert "Wróć do terminala: tam jest wynik autoryzacji. Możesz zamknąć kartę." in body
    assert "Gotowe" not in body


def test_the_local_page_is_neutral_even_when_the_state_is_wrong(tmp_path: Path) -> None:
    """A redirect that does not belong to this run still gets the same neutral page."""
    config = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    bodies_seen: list[list[str]] = []
    threads: list[threading.Thread] = []

    def open_browser(url: str) -> bool:
        query = dict(parse_qsl(urlsplit(url).query))
        redirect_uri = query["redirect_uri"]
        _, found_bodies, thread = _visit(redirect_uri, {"code": CODE, "state": "not-this-run"})
        bodies_seen.append(found_bodies)
        threads.append(thread)
        return True

    with pytest.raises(GmailAuthError):
        authorize(config, transport=transport, open_browser=open_browser, say=lambda text: None)
    threads[0].join(timeout=20)
    bodies = bodies_seen[0]

    assert len(bodies) == 1
    body = bodies[0]
    assert "Wróć do terminala: tam jest wynik autoryzacji. Możesz zamknąć kartę." in body
    assert "Gotowe" not in body
    assert CODE not in body


def test_the_local_page_never_shows_the_code_or_the_state(tmp_path: Path) -> None:
    """The page holds neither the authorization code nor the state of the run."""
    config = config_for(tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=token_response()))
    bodies_seen: list[list[str]] = []
    threads: list[threading.Thread] = []

    def open_browser(url: str) -> bool:
        query = dict(parse_qsl(urlsplit(url).query))
        redirect_uri = query["redirect_uri"]
        state = query["state"]
        _, found_bodies, thread = _visit(redirect_uri, {"code": CODE, "state": state})
        bodies_seen.append(found_bodies)
        threads.append(thread)
        return True

    authorize(config, transport=transport, open_browser=open_browser, say=lambda text: None)
    threads[0].join(timeout=20)
    bodies = bodies_seen[0]

    assert len(bodies) == 1
    body = bodies[0]
    assert CODE not in body
    assert _last_state() not in body
    assert secret_free(body)
