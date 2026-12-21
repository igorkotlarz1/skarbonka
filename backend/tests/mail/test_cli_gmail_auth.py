"""`skarbonka gmail-auth`: the exit code and what the command prints (M11).

`authorize` is replaced: this test is about the command, not about the OAuth flow
(that is `test_oauth.py`).
"""

import json
from pathlib import Path

import pytest

from skarbonka.cli import gmail_auth_command, main
from skarbonka.mail.gmail import GmailApiError, GmailAuthError, GmailConfig


@pytest.fixture
def gmail_config(tmp_path: Path) -> GmailConfig:
    """A config whose paths are all under `tmp_path`, never in the real home."""
    secret = tmp_path / "client_secret.json"
    secret.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "client-id.apps.googleusercontent.com",
                    "client_secret": "synthetic-client-secret",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        ),
        encoding="utf-8",
    )
    return GmailConfig(
        recipients=("mama@example.test",),
        token_path=tmp_path / "gmail_token.json",
        client_secret_path=secret,
    )


def install_config(monkeypatch: pytest.MonkeyPatch, wanted: GmailConfig) -> GmailConfig:
    """The command reads its config from the settings; point them at `tmp_path`."""
    from skarbonka.config import get_settings
    from skarbonka.mail import gmail as gmail_module

    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "gmail_recipients",
        ", ".join(wanted.recipients),
        raising=False,
    )
    monkeypatch.setattr(settings, "gmail_token_path", wanted.token_path, raising=False)
    monkeypatch.setattr(
        settings, "gmail_client_secret_path", wanted.client_secret_path, raising=False
    )
    monkeypatch.setattr(gmail_module, "GMAIL_TOKEN_PATH", wanted.token_path, raising=False)
    return wanted


def test_gmail_auth_succeeds_and_prints_the_token_path(
    gmail_config: GmailConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A good authorization ends with 0 and says where the token was stored."""
    wanted = install_config(monkeypatch, gmail_config)
    called: list[bool] = []
    seen: list[GmailConfig] = []

    def fake_authorize(cfg: GmailConfig, *, console: bool = False) -> None:
        called.append(console)
        seen.append(cfg)

    monkeypatch.setattr("skarbonka.mail.oauth.authorize", fake_authorize)
    status = gmail_auth_command(console=False)
    out = capsys.readouterr()
    assert status == 0
    assert called == [False]
    # The command really read the settings: the token path is the one under tmp_path.
    assert seen[0].token_path == wanted.token_path
    assert str(wanted.token_path) in out.out
    assert out.err == ""


def test_gmail_auth_from_the_command_line_passes_the_console_flag(
    gmail_config: GmailConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`skarbonka gmail-auth --console` asks for the paste flow."""
    install_config(monkeypatch, gmail_config)
    called: list[bool] = []

    def fake_authorize(cfg: GmailConfig, *, console: bool = False) -> None:
        called.append(console)

    monkeypatch.setattr("skarbonka.mail.oauth.authorize", fake_authorize)
    assert main(["gmail-auth", "--console"]) == 0
    assert called == [True]


def test_gmail_auth_with_an_auth_error_fails_with_the_message_on_stderr(
    gmail_config: GmailConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An authorization problem ends with 1 and the Polish message on stderr."""
    install_config(monkeypatch, gmail_config)

    def fake_authorize(cfg: GmailConfig, *, console: bool = False) -> None:
        raise GmailAuthError("Brak autoryzacji Gmaila: uruchom `skarbonka gmail-auth`")

    monkeypatch.setattr("skarbonka.mail.oauth.authorize", fake_authorize)
    status = gmail_auth_command(console=False)
    out = capsys.readouterr()
    assert status == 1
    assert "gmail-auth" in out.err
    assert out.out == ""


def test_gmail_auth_with_an_api_error_fails_with_the_message_on_stderr(
    gmail_config: GmailConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A connection problem also ends with 1 and the message on stderr."""
    install_config(monkeypatch, gmail_config)

    def fake_authorize(cfg: GmailConfig, *, console: bool = False) -> None:
        raise GmailApiError("Brak połączenia z Gmailem")

    monkeypatch.setattr("skarbonka.mail.oauth.authorize", fake_authorize)
    status = gmail_auth_command(console=False)
    out = capsys.readouterr()
    assert status == 1
    assert "Brak połączenia z Gmailem" in out.err
    assert out.out == ""
