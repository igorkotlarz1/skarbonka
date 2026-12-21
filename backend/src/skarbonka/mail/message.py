"""The settlement mail as an `EmailMessage`: a plain-text body with the PDF and Excel attached."""

from collections.abc import Sequence
from email.message import EmailMessage
from functools import lru_cache

from jinja2 import Environment, PackageLoader, select_autoescape

from skarbonka.reports.excel import render_xlsx
from skarbonka.reports.model import Report, day, filename, pln
from skarbonka.reports.pdf import render_pdf


def build_message(
    *,
    recipients: Sequence[str],
    subject: str,
    body: str,
    attachments: Sequence[tuple[str, str, bytes]],
) -> EmailMessage:
    """A plain-text UTF-8 mail; each attachment is (file name, "maintype/subtype", bytes).

    There is no `From`: Gmail fills in the owner's address when it creates the draft.
    """
    message = EmailMessage()
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    for name, content_type, content in attachments:
        maintype, _, subtype = content_type.partition("/")
        message.add_attachment(content, maintype=maintype, subtype=subtype, filename=name)
    return message


@lru_cache(maxsize=1)
def _environment() -> Environment:
    # Escaping is for HTML only: a plain-text body must show "zł" and the dashes as written.
    env = Environment(
        loader=PackageLoader("skarbonka.mail", "templates"),
        autoescape=select_autoescape(["html"]),
    )
    env.globals.update(pln=pln, day=day)
    return env


def settlement_message(report: Report, recipients: Sequence[str]) -> EmailMessage:
    """The settlement mail for `report`: the body from `templates/body.txt`, the subject
    `Rozliczenie 1.6-30.6.2026` (the date pieces of `reports.model.filename`), and the PDF
    and Excel reports attached under their notebook file names."""
    start, end = report.period_start, report.period_end
    body = _environment().get_template("body.txt").render(r=report)
    # The MIME types are those of `api.settlements.REPORT_TYPES`; that table cannot be
    # imported here because the API imports this module.
    return build_message(
        recipients=recipients,
        subject=f"Rozliczenie {start.day}.{start.month}-{end.day}.{end.month}.{end.year}",
        body=body,
        attachments=[
            (filename(start, end, "pdf"), "application/pdf", render_pdf(report)),
            (
                filename(start, end, "xlsx"),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                render_xlsx(report),
            ),
        ],
    )
