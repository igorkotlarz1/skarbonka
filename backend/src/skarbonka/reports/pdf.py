"""The parents' PDF: one summary page (total, comparison, charts) and the list (M10)."""

from functools import lru_cache

from jinja2 import Environment, PackageLoader, select_autoescape

from skarbonka.reports.charts import bars_svg, colour, pie_svg
from skarbonka.reports.model import Report, day, pln


@lru_cache(maxsize=1)
def _environment() -> Environment:
    env = Environment(
        loader=PackageLoader("skarbonka.reports", "templates"),
        autoescape=select_autoescape(["html"]),
    )
    env.globals.update(pln=pln, day=day, colour=colour)
    return env


def render_html(report: Report) -> str:
    template = _environment().get_template("settlement.html")
    return template.render(
        r=report,
        pie=pie_svg(report.categories),
        bars=bars_svg(report.categories, with_previous=report.has_previous),
    )


class PdfUnavailableError(RuntimeError):
    """WeasyPrint is installed but the OS lacks Pango/HarfBuzz."""


def render_pdf(report: Report) -> bytes:
    # Imported here so the API and the Excel report keep working on a machine
    # without the system libraries; only the PDF endpoint then fails, clearly.
    try:
        from weasyprint import HTML
    except OSError as exc:
        raise PdfUnavailableError(str(exc)) from exc
    pdf: bytes = HTML(string=render_html(report)).write_pdf()
    return pdf
