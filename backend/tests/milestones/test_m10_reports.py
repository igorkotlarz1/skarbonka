"""M10 gate: the settlement as a PDF for the parents and an Excel file in the notebook layout."""

import io
from dataclasses import replace
from datetime import date
from decimal import Decimal
from itertools import count
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from skarbonka.categorization.seed import load_seed, seed
from skarbonka.db.models import Allocation
from skarbonka.domain.categories import category_by_path
from skarbonka.domain.imports import import_ing_file
from skarbonka.importers.synthetic_ing import (
    MAIN_ACCOUNT,
    Kind,
    SyntheticTransaction,
    generate_export,
    render_csv,
)

SNACKS = "Jedzenie/Przekąski"
_numbers = count(10_000_001)


def row(kind: Kind, day: int, counterparty: str, amount: str) -> SyntheticTransaction:
    when = date(2026, 6, day)
    return SyntheticTransaction(
        kind, when, when, counterparty, " Płatność kartą Nr karty 4246xx1234", "", "",
        f"'{next(_numbers)}'", Decimal(amount), MAIN_ACCOUNT,
    )  # fmt: skip


def load(session: Session, name: str, *rows: SyntheticTransaction) -> None:
    base = generate_export(seed=1010, start=date(2026, 6, 1), end=date(2026, 6, 30))
    import_ing_file(session, name, render_csv(replace(base, transactions=rows)), model=None)
    # Fixture setup: the one unknown shop gets a category by hand.
    snacks = category_by_path(session, SNACKS).id
    for a in session.scalars(select(Allocation).where(Allocation.category_id.is_(None))):
        a.category_id = snacks
    session.commit()


ROWS = (
    row("card", 3, " LIDL SKLEP  GLIWICE  POL ", "-100.00"),
    row("card", 10, " PIEKARNIA ŻUREK  ŁÓDŹ  POL ", "-12.40"),
    row("card", 12, " ZABKA Z1234  GLIWICE  POL ", "-9.99"),  # personal: not in the report
    row("refund", 14, " LIDL SKLEP  GLIWICE  POL ", "20.00"),
    row("card", 20, " ORLEN STACJA 12  KATOWICE  POL ", "-200.00"),
)
TOTAL = Decimal("292.40")  # 100.00 + 12.40 - 20.00 + 200.00


@pytest.fixture
def settlement(db: Session, client: TestClient) -> dict[str, Any]:
    seed(db, load_seed())
    load(db, "june.csv", *ROWS)
    body = {"period_start": "2026-06-01", "period_end": "2026-06-30"}
    response = client.post("/settlements", json=body)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    assert Decimal(created["total"]) == TOTAL
    return created


def download(client: TestClient, settlement: dict[str, Any], kind: str) -> tuple[bytes, str]:
    response = client.get(f"/settlements/{settlement['id']}/report.{kind}")
    assert response.status_code == 200, response.text
    return response.content, response.headers["content-disposition"]


def sheet_rows(content: bytes) -> list[tuple[Any, ...]]:
    sheet = load_workbook(io.BytesIO(content)).worksheets[0]
    return [tuple(cell.value for cell in r) for r in sheet.iter_rows()]


def sums(rows: list[tuple[Any, ...]]) -> dict[str, Decimal]:
    """Rows below the list: category (column C) → amount (column D), SUMA included."""
    blank = next(i for i, r in enumerate(rows) if all(v is None for v in r))
    return {r[2]: Decimal(str(r[3])).quantize(Decimal("0.01")) for r in rows[blank + 1 :] if r[2]}


def test_pdf_has_total_and_polish_text(settlement: dict[str, Any], client: TestClient) -> None:
    """The PDF builds with 2 pages (summary, list); its text has the total and intact Polish."""
    content, disposition = download(client, settlement, "pdf")
    assert content.startswith(b"%PDF")
    assert 'filename="rozliczenie_1.6-30.6.2026.pdf"' in disposition
    reader = PdfReader(io.BytesIO(content))
    assert len(reader.pages) == 2
    text = " ".join(page.extract_text() for page in reader.pages).replace("\xa0", " ")
    assert "292,40 zł" in text
    assert "Zakupy spożywcze" in text
    assert "Przekąski" in text
    assert "żurek" in text.casefold()
    assert "zabka" not in text.casefold()  # personal spending never reaches the parents


def test_excel_notebook_layout(settlement: dict[str, Any], client: TestClient) -> None:
    """Columns Data, Sklep, Kategoria, Kwota; the list; per-category sums; SUMA; the file name."""
    content, disposition = download(client, settlement, "xlsx")
    assert 'filename="rozliczenie_1.6-30.6.2026.xlsx"' in disposition
    rows = sheet_rows(content)
    assert rows[0] == ("Data", "Sklep", "Kategoria", "Kwota")
    listed = rows[1 : 1 + 4]
    assert [r[0].date() for r in listed] == [date(2026, 6, d) for d in (3, 10, 14, 20)]
    assert sums(rows) == {
        "Transport/Paliwo": Decimal("200.00"),
        "Jedzenie/Zakupy spożywcze": Decimal("80.00"),
        SNACKS: Decimal("12.40"),
        "SUMA": TOTAL,
    }


def test_excel_values_are_numbers_and_match_total(
    settlement: dict[str, Any], client: TestClient
) -> None:
    """Amounts are numbers with a złoty format, not text or formulas; SUMA equals the total."""
    content, _ = download(client, settlement, "xlsx")
    sheet = load_workbook(io.BytesIO(content)).worksheets[0]
    amounts = [r[3] for r in sheet.iter_rows(min_row=2) if r[3].value is not None]
    assert amounts
    for cell in amounts:
        assert isinstance(cell.value, int | float), cell.value
        assert "zł" in cell.number_format
    listed = [Decimal(str(c.value)) for c in amounts[:4]]
    assert sum(listed, Decimal(0)).quantize(Decimal("0.01")) == TOTAL
    assert sums(sheet_rows(content))["SUMA"] == TOTAL


def test_report_of_sent_settlement_is_frozen(
    settlement: dict[str, Any], client: TestClient, db: Session
) -> None:
    """After sending, a purchase imported later does not change the report already sent."""
    assert client.post(f"/settlements/{settlement['id']}/send").status_code == 200
    load(db, "late.csv", row("card", 25, " LIDL SKLEP  GLIWICE  POL ", "-7.77"))
    content, _ = download(client, settlement, "xlsx")
    rows = sheet_rows(content)
    assert sums(rows)["SUMA"] == TOTAL
    assert not any(r[3] == pytest.approx(7.77) for r in rows)
