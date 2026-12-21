"""`gmail.create_draft`: what happens when Google says no (M11).

The happy path and the API endpoint are covered by the M11 milestone gate; this file
covers the error paths of `create_draft` itself.
"""

import json
from email.message import EmailMessage
from pathlib import Path

import httpx
import pytest

from skarbonka.mail.gmail import (
    DRAFTS_URL,
    GmailApiError,
    GmailAuthError,
    GmailConfig,
    create_draft,
)
from tests.mail.helpers import ACCESS, write_token_file
from tests.mail.helpers import DRAFTS_URL as HELPERS_DRAFTS_URL

RECIPIENTS = ("mama@example.test", "tata@example.test")


@pytest.fixture
def config(tmp_path: Path) -> GmailConfig:
    """A config with a stored token, all under `tmp_path`."""
    from tests.mail.helpers import write_client_secret

    secret = write_client_secret(tmp_path / "client_secret.json")
    token = write_token_file(tmp_path / "gmail_token.json")
    return GmailConfig(recipients=RECIPIENTS, token_path=token, client_secret_path=secret)


def message() -> EmailMessage:
    """A small plain-text message; the attachments do not matter here."""
    from skarbonka.mail.message import build_message

    return build_message(
        recipients=RECIPIENTS,
        subject="Rozliczenie 1.6-30.6.2026",
        body="Cześć, w załączeniu rozliczenie.",
        attachments=[],
    )


def assert_no_secret(text: str) -> None:
    """The message holds neither the token nor the client's secret."""
    assert ACCESS not in text
    assert "synthetic-client-secret" not in text


# --- the error paths ----------------------------------------------------------------------------


def test_create_draft_without_a_connection_is_an_api_error(config: GmailConfig) -> None:
    """No route to Gmail: the message says so and mentions no request detail."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=httpx.MockTransport(handler))
    assert str(caught.value) == "Brak połączenia z Gmailem"
    assert_no_secret(str(caught.value))


def test_create_draft_without_a_connection_says_no_connection(
    config: GmailConfig,
) -> None:
    """The Polish wording is the one the API shows the owner."""
    with pytest.raises(GmailApiError, match="Brak połączenia z Gmailem"):
        create_draft(config, message(), transport=httpx.MockTransport(_refuse))


def _refuse(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


def test_create_draft_with_401_is_an_auth_error(config: GmailConfig) -> None:
    """A rejected token means "run `skarbonka gmail-auth` again"."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(401, json={"error": {"message": "Invalid Credentials"}})
    )
    with pytest.raises(GmailAuthError) as caught:
        create_draft(config, message(), transport=transport)
    assert "gmail-auth" in str(caught.value)
    assert_no_secret(str(caught.value))


def test_create_draft_with_500_names_the_status_and_drops_googles_free_text(
    config: GmailConfig,
) -> None:
    """A server error names the status code; Google's free text is never repeated."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            500, json={"error": {"message": "Internal error encountered."}}
        )
    )
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    text = str(caught.value)
    assert "HTTP 500" in text
    assert "Internal error encountered." not in text
    assert_no_secret(text)


def test_create_draft_with_500_never_repeats_text_that_holds_a_secret(
    config: GmailConfig,
) -> None:
    """A message that echoes the token is dropped, so no secret can reach the API's `detail`."""
    secret_text = f"boom {ACCESS} synthetic-client-secret"
    transport = httpx.MockTransport(
        lambda request: httpx.Response(500, json={"error": {"message": secret_text}})
    )
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    text = str(caught.value)
    assert secret_text not in text
    assert ACCESS not in text
    assert "synthetic-client-secret" not in text


def test_create_draft_with_a_google_error_code_names_the_status_and_the_code(
    config: GmailConfig,
) -> None:
    """A machine code (`error.status`) is the only free-form text that gets through."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            403,
            json={"error": {"status": "PERMISSION_DENIED", "message": "no access for you"}},
        )
    )
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    text = str(caught.value)
    assert text == "HTTP 403: PERMISSION_DENIED"
    assert "no access for you" not in text
    assert_no_secret(text)


def test_create_draft_with_500_without_json_names_only_the_status(
    config: GmailConfig,
) -> None:
    """A proxy's HTML page leaves nothing to say but the status code."""
    transport = httpx.MockTransport(lambda request: httpx.Response(500, text="<html>nope</html>"))
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    assert str(caught.value) == "HTTP 500"


def test_create_draft_without_a_draft_id_is_an_api_error(config: GmailConfig) -> None:
    """A 200 that names no draft is an error, not an empty draft."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"message": {"id": "m1"}})
    )
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    assert "HTTP 200" in str(caught.value)
    assert_no_secret(str(caught.value))


def test_create_draft_with_a_200_that_is_not_json_is_an_api_error(config: GmailConfig) -> None:
    """A proxy's HTML page with a 200 is an error with a fixed message and no body text."""
    body = "<html><body>secret-free placeholder</body></html>"
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    text = str(caught.value)
    assert text == "Gmail returned an unreadable answer"
    assert body not in text
    assert "<html>" not in text
    assert_no_secret(text)


def test_create_draft_with_a_200_that_is_not_json_never_repeats_the_body(
    config: GmailConfig,
) -> None:
    """The body of a 2xx that is not JSON never reaches the exception."""
    body = f"<html>{ACCESS} synthetic-client-secret</html>"
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    text = str(caught.value)
    assert body not in text
    assert ACCESS not in text
    assert "synthetic-client-secret" not in text


def test_create_draft_with_a_204_without_a_body_is_an_api_error(config: GmailConfig) -> None:
    """An empty 2xx has no draft id either: a fixed message, no body text."""
    transport = httpx.MockTransport(lambda request: httpx.Response(204))
    with pytest.raises(GmailApiError) as caught:
        create_draft(config, message(), transport=transport)
    text = str(caught.value)
    assert text == "Gmail returned an unreadable answer"
    assert_no_secret(text)


# --- the token refresh ----------------------------------------------------------------------------


def expired_config(tmp_path: Path) -> GmailConfig:
    """A config whose stored token has already expired, so it gets refreshed first."""
    from tests.mail.helpers import write_client_secret

    secret = write_client_secret(tmp_path / "client_secret.json")
    token = write_token_file(tmp_path / "gmail_token.json", expires_in=-60)
    return GmailConfig(recipients=RECIPIENTS, token_path=token, client_secret_path=secret)


def test_create_draft_with_an_expired_token_and_an_unreadable_refresh_answer(
    tmp_path: Path,
) -> None:
    """The token endpoint's 2xx that is not JSON is a fixed error, with no body text."""
    body = "<html>not json at all</html>"
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    with pytest.raises(GmailApiError) as caught:
        create_draft(expired_config(tmp_path), message(), transport=transport)
    text = str(caught.value)
    assert text == "Gmail returned an unreadable answer"
    assert body not in text
    assert_no_secret(text)


def test_create_draft_with_an_expired_token_and_invalid_grant_is_an_auth_error(
    tmp_path: Path,
) -> None:
    """A revoked refresh token (`invalid_grant`) means "run `skarbonka gmail-auth` again"."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(400, json={"error": "invalid_grant"})
    )
    with pytest.raises(GmailAuthError) as caught:
        create_draft(expired_config(tmp_path), message(), transport=transport)
    text = str(caught.value)
    assert "gmail-auth" in text
    assert_no_secret(text)


def test_create_draft_with_an_expired_token_and_a_free_text_refresh_error(
    tmp_path: Path,
) -> None:
    """A refresh error that is not a machine code keeps only the status code."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            400,
            json={
                "error": "invalid_request",
                "error_description": f"the token {ACCESS} is not valid",
            },
        )
    )
    with pytest.raises(GmailAuthError) as caught:
        create_draft(expired_config(tmp_path), message(), transport=transport)
    text = str(caught.value)
    assert ACCESS not in text
    assert "is not valid" not in text
    assert_no_secret(text)


# --- the request itself --------------------------------------------------------------------------


def test_create_draft_posts_to_the_drafts_endpoint_with_the_bearer_token(
    config: GmailConfig,
) -> None:
    """The draft is created in Gmail with the stored access token."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "r1", "message": {"id": "m1"}})

    draft = create_draft(config, message(), transport=httpx.MockTransport(handler))
    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert str(seen[0].url) == DRAFTS_URL
    assert seen[0].headers["authorization"] == f"Bearer {ACCESS}"
    assert draft.id == "r1"
    assert "m1" in draft.url


def test_create_draft_never_sends_anything(config: GmailConfig) -> None:
    """Only `drafts.create` is called; nothing is ever sent."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "r1", "message": {"id": "m1"}})

    create_draft(config, message(), transport=httpx.MockTransport(handler))
    assert [str(r.url) for r in seen] == [DRAFTS_URL]
    assert not any("send" in str(r.url).lower() for r in seen)


def test_create_draft_sends_the_message_as_base64_raw(config: GmailConfig) -> None:
    """Gmail gets the MIME message base64url encoded in `message.raw`."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "r1", "message": {"id": "m1"}})

    create_draft(config, message(), transport=httpx.MockTransport(handler))
    body = json.loads(seen[0].content)
    assert set(body) == {"message"}
    assert isinstance(body["message"]["raw"], str)
    assert body["message"]["raw"]


def test_draft_url_opens_the_message_in_the_gmail_web_ui(config: GmailConfig) -> None:
    """The URL is the Gmail web UI and it names the id of the message, not of the draft."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"id": "r123", "message": {"id": "m456"}})
    )
    draft = create_draft(config, message(), transport=transport)
    assert draft.id == "r123"
    assert draft.url == "https://mail.google.com/mail/u/0/#drafts?compose=m456"


def test_helpers_and_the_module_agree_on_the_drafts_url() -> None:
    """The test helper and the module name the same endpoint."""
    assert HELPERS_DRAFTS_URL == DRAFTS_URL
