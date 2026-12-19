"""The email to the parents: subject and body from a template, both reports attached (M11)."""

from datetime import date
from email.message import EmailMessage
from importlib.resources import files

from jinja2 import Environment, StrictUndefined

from skarbonka.reports.model import Report, filename, pln

SUBJECT_PREFIX = "Temat:"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def default_template() -> str:
    return files("skarbonka.reports").joinpath("templates/email.txt").read_text("utf-8")


def period_label(start: date, end: date) -> str:
    """1.06–30.06.2026; the year is repeated only when the period spans two years."""
    head = f"{start.day}.{start.month:02}" + (f".{start.year}" if start.year != end.year else "")
    return f"{head}–{end.day}.{end.month:02}.{end.year}"


def items(n: int) -> str:
    """Polish plural: 1 pozycja, 2 pozycje, 5 pozycji, 22 pozycje, 12 pozycji."""
    if n == 1:
        return "1 pozycja"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} pozycje"
    return f"{n} pozycji"


def render(report: Report, template: str) -> tuple[str, str]:
    """(subject, body). The template's first line is `Temat: ...`, then a blank line."""
    text = (
        Environment(undefined=StrictUndefined, keep_trailing_newline=True)  # noqa: S701 (plain text)
        .from_string(template)
        .render(
            period=period_label(report.period_start, report.period_end),
            total=pln(report.total),
            count=len(report.lines),
            items=items(len(report.lines)),
            previous=pln(report.previous_total) if report.has_previous else "",
        )
    )
    first, _, rest = text.partition("\n")
    if not first.startswith(SUBJECT_PREFIX):
        raise ValueError(f"the email template must start with '{SUBJECT_PREFIX} ...'")
    return first.removeprefix(SUBJECT_PREFIX).strip(), rest.lstrip("\n")


def build_message(
    report: Report, to: list[str], template: str, pdf: bytes, xlsx: bytes
) -> EmailMessage:
    subject, body = render(report, template)
    message = EmailMessage()
    message["To"] = ", ".join(to)
    message["Subject"] = subject
    message.set_content(body)
    start, end = report.period_start, report.period_end
    message.add_attachment(
        pdf, maintype="application", subtype="pdf", filename=filename(start, end, "pdf")
    )
    maintype, subtype = XLSX.split("/")
    message.add_attachment(
        xlsx, maintype=maintype, subtype=subtype, filename=filename(start, end, "xlsx")
    )
    return message
