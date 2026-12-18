"""What a settlement report shows, independent of the file format (M10).

Amounts are "to refund", as the parents read them: a purchase is positive and a shop
refund negative (the bank's sign flipped).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from skarbonka.db.models import Settlement
from skarbonka.domain.categories import category_path
from skarbonka.domain.settlements import Summary, refresh

NO_CATEGORY = "Bez kategorii"
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class ReportLine:
    day: date
    shop: str
    category: str
    amount: Decimal
    late: bool


@dataclass(frozen=True)
class ReportCategory:
    name: str
    total: Decimal
    previous_total: Decimal


@dataclass(frozen=True)
class Report:
    period_start: date
    period_end: date
    status: str
    total: Decimal
    previous_total: Decimal
    has_previous: bool
    categories: list[ReportCategory]
    lines: list[ReportLine]


def flip(amount: Decimal) -> Decimal:
    """Bank sign to "to refund": -12.30 → 12.30; never -0.00."""
    return -amount + ZERO


def from_summary(summary: Summary, status: str, paths: dict[int, str]) -> Report:
    def name(category_id: int | None) -> str:
        return paths.get(category_id, NO_CATEGORY) if category_id is not None else NO_CATEGORY

    return Report(
        period_start=summary.period_start,
        period_end=summary.period_end,
        status=status,
        total=summary.total,
        previous_total=summary.previous_total,
        has_previous=summary.previous_id is not None,
        categories=[
            ReportCategory(name(c.category_id), c.total, c.previous_total)
            for c in summary.categories
        ],
        lines=[
            ReportLine(
                day=line.transaction_date,
                shop=line.merchant or line.counterparty or line.title,
                category=name(line.category_id),
                amount=flip(line.amount),
                late=line.late,
            )
            for line in summary.lines
        ],
    )


def build_report(session: Session, settlement: Settlement) -> Report:
    """A sent settlement reports its frozen lines; a draft its live ones."""
    summary = refresh(session, settlement)
    ids = {line.category_id for line in summary.lines} | {c.category_id for c in summary.categories}
    paths = {i: p for i in ids if i is not None and (p := category_path(session, i))}
    return from_summary(summary, settlement.status, paths)


def filename(start: date, end: date, extension: str) -> str:
    """The notebook's name pattern: rozliczenie_1.6-30.6.2026.xlsx."""
    return f"rozliczenie_{start.day}.{start.month}-{end.day}.{end.month}.{end.year}.{extension}"


def pln(amount: Decimal) -> str:
    """1234.5 → "1 234,50 zł" (Polish grouping with a no-break space, decimal comma)."""
    sign = "−" if amount < 0 else ""
    whole, fraction = f"{abs(amount):.2f}".split(".")
    grouped = f"{int(whole):,}".replace(",", "\u00a0")
    return f"{sign}{grouped},{fraction}\u00a0zł"


def day(value: date) -> str:
    return value.strftime("%d.%m.%Y")
