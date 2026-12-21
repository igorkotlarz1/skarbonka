"""The settlement mail: the MIME message and the body from the template (M11).

The PDF is replaced by a few bytes: WeasyPrint needs Pango and HarfBuzz, which a CI
machine may not have, and the PDF itself is the reports' business, not the mail's.
"""

from decimal import Decimal
from email.message import EmailMessage

import pytest

from skarbonka.mail import message as message_module
from skarbonka.mail.message import build_message, settlement_message
from skarbonka.reports.model import Report, ReportCategory, ReportLine, pln

RECIPIENTS = ("mama@example.test", "tata@example.test")
START = "2026-06-01"
END = "2026-06-30"
TOTAL = Decimal("1234.50")


def report() -> Report:
    """A small hand-made report: one category and one line."""
    from datetime import date

    return Report(
        period_start=date(2026, 6, 1),
        period_end=date(2026, 6, 30),
        status="sent",
        total=TOTAL,
        previous_total=Decimal("1000.00"),
        has_previous=True,
        categories=[
            ReportCategory(name="Zakupy spożywcze", total=TOTAL, previous_total=Decimal("1000.00"))
        ],
        lines=[
            ReportLine(
                day=date(2026, 6, 3),
                shop="Sklep Testowy",
                category="Zakupy spożywcze",
                amount=Decimal("34.50"),
                late=False,
            )
        ],
    )


@pytest.fixture(autouse=True)
def fake_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    """The PDF is a few bytes: no Pango, no HarfBuzz, no slow rendering."""
    monkeypatch.setattr(message_module, "render_pdf", lambda report: b"%PDF-1.7 synthetic")


def body_of(message: EmailMessage) -> str:
    """The plain-text body of the message."""
    part = message.get_body(preferencelist=("plain",))
    assert part is not None
    return str(part.get_content())


# --- build_message ------------------------------------------------------------------------------


def test_build_message_sets_the_recipients_the_subject_and_the_body() -> None:
    """The message has the recipients, the subject and the body it was given."""
    message = build_message(
        recipients=RECIPIENTS,
        subject="Rozliczenie 1.6-30.6.2026",
        body="Cześć, w załączeniu rozliczenie.",
        attachments=[],
    )
    assert message["To"] == ", ".join(RECIPIENTS)
    assert message["Subject"] == "Rozliczenie 1.6-30.6.2026"
    assert "w załączeniu rozliczenie" in body_of(message)


def test_build_message_adds_every_attachment_with_its_type_and_name() -> None:
    """Each attachment keeps its file name, its MIME type and its bytes."""
    message = build_message(
        recipients=RECIPIENTS,
        subject="Rozliczenie",
        body="Treść",
        attachments=[
            ("rozliczenie.pdf", "application/pdf", b"%PDF-1.7 synthetic"),
            (
                "rozliczenie.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                b"PK synthetic",
            ),
        ],
    )
    attachments = {a.get_filename(): a for a in message.iter_attachments()}
    assert set(attachments) == {"rozliczenie.pdf", "rozliczenie.xlsx"}
    assert attachments["rozliczenie.pdf"].get_content_type() == "application/pdf"
    assert attachments["rozliczenie.pdf"].get_content() == b"%PDF-1.7 synthetic"
    assert (
        attachments["rozliczenie.xlsx"].get_content_type()
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert attachments["rozliczenie.xlsx"].get_content() == b"PK synthetic"


def test_build_message_without_attachments_has_no_attachment() -> None:
    """A message without attachments stays a plain one."""
    message = build_message(
        recipients=RECIPIENTS, subject="Rozliczenie", body="Treść", attachments=[]
    )
    assert list(message.iter_attachments()) == []


def test_build_message_writes_the_body_as_utf8() -> None:
    """The Polish letters of the body survive the trip through the MIME encoding."""
    message = build_message(
        recipients=RECIPIENTS,
        subject="Rozliczenie",
        body="Do zwrotu: 1\u00a0234,50\u00a0zł",
        attachments=[],
    )
    assert "1\u00a0234,50\u00a0zł" in body_of(message)


# --- settlement_message ---------------------------------------------------------------------------


def test_settlement_message_subject_names_the_period() -> None:
    """The subject is the period of the report: `Rozliczenie 1.6-30.6.2026`."""
    message = settlement_message(report(), RECIPIENTS)
    assert message["Subject"] == "Rozliczenie 1.6-30.6.2026"


def test_settlement_message_body_has_the_total_and_both_dates() -> None:
    """The body says how much and for which days."""
    text = body_of(settlement_message(report(), RECIPIENTS))
    assert pln(TOTAL) in text
    # `pln` groups with a no-break space and puts one before "zł".
    assert "1\u00a0234,50\u00a0zł" in text
    assert "01.06.2026" in text
    assert "30.06.2026" in text


def test_settlement_message_attaches_the_pdf_and_the_excel_report() -> None:
    """Both reports are attached under the notebook's file names."""
    message = settlement_message(report(), RECIPIENTS)
    attachments = {a.get_filename(): a for a in message.iter_attachments()}
    assert set(attachments) == {
        "rozliczenie_1.6-30.6.2026.pdf",
        "rozliczenie_1.6-30.6.2026.xlsx",
    }
    assert attachments["rozliczenie_1.6-30.6.2026.pdf"].get_content_type() == "application/pdf"
    assert attachments["rozliczenie_1.6-30.6.2026.pdf"].get_content() == b"%PDF-1.7 synthetic"
    assert attachments["rozliczenie_1.6-30.6.2026.xlsx"].get_content().startswith(b"PK")


def test_settlement_message_addresses_the_parents() -> None:
    """The parents are the recipients."""
    message = settlement_message(report(), RECIPIENTS)
    assert message["To"] == ", ".join(RECIPIENTS)


def test_settlement_message_without_recipients_has_an_empty_to() -> None:
    """No recipients is an empty `To`, not a crash."""
    message = settlement_message(report(), ())
    assert message["To"] == ""
