"""M12 gate: the dashboard numbers match the database, in both views."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from itertools import count
from typing import Any

import pytest
from fastapi.testclient import TestClient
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

_numbers = count(12_000_001)


def row(kind: Kind, month: int, day: int, counterparty: str, amount: str) -> SyntheticTransaction:
    when = date(2026, month, day)
    return SyntheticTransaction(
        kind, when, when, counterparty, " Płatność kartą Nr karty 4246xx1234", "", "",
        f"'{next(_numbers)}'", Decimal(amount), MAIN_ACCOUNT,
    )  # fmt: skip


ROWS = (
    # May 2026: the previous period of June (30 days: 2.05 - 31.05).
    row("card", 5, 1, " ORLEN STACJA 12  KATOWICE  POL ", "-999.00"),  # outside: 1.05
    row("card", 5, 2, " LIDL SKLEP  GLIWICE  POL ", "-50.00"),
    # June 2026.
    row("card", 6, 3, " LIDL SKLEP  GLIWICE  POL ", "-100.00"),
    row("card", 6, 12, " ZABKA Z1234  GLIWICE  POL ", "-9.99"),  # personal
    row("refund", 6, 14, " LIDL SKLEP  GLIWICE  POL ", "20.00"),
    row("card", 6, 20, " ORLEN STACJA 12  KATOWICE  POL ", "-200.00"),
    row("card", 6, 21, " NIEZNANY SKLEP XYZ  GLIWICE  POL ", "-7.00"),  # needs review
)


@pytest.fixture
def loaded(db: Session) -> None:
    seed(db, load_seed())
    base = generate_export(seed=1212, start=date(2026, 5, 1), end=date(2026, 6, 30))
    import_ing_file(db, "two-months.csv", render_csv(replace(base, transactions=ROWS)), model=None)
    db.commit()


def dashboard(client: TestClient, view: str, start: str, end: str) -> dict[str, Any]:
    response = client.get("/dashboard", params={"view": view, "date_from": start, "date_to": end})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    ("view", "total"),
    [
        ("settlements", "287.00"),  # 100 - 20 + 200 + 7, without the personal 9.99
        ("mine", "296.99"),
    ],
)
def test_category_totals_sum_to_period_total(
    client: TestClient, loaded: None, view: str, total: str
) -> None:
    body = dashboard(client, view, "2026-06-01", "2026-06-30")
    assert Decimal(body["total"]) == Decimal(total)
    assert sum(Decimal(c["total"]) for c in body["categories"]) == Decimal(total)
    assert "Przelewy własne" not in {c["name"] for c in body["categories"]}


def test_change_is_against_an_equal_length_period(client: TestClient, loaded: None) -> None:
    body = dashboard(client, "settlements", "2026-06-01", "2026-06-30")
    assert (body["previous_from"], body["previous_to"]) == ("2026-05-02", "2026-05-31")
    assert Decimal(body["previous_total"]) == Decimal("50.00")
    assert Decimal(body["change"]) == Decimal("237.00")


def test_tiles_match_the_database(client: TestClient, db: Session, loaded: None) -> None:
    body = dashboard(client, "settlements", "2026-06-01", "2026-06-30")
    missing = db.scalars(select(Allocation).where(Allocation.category_id.is_(None))).all()
    assert body["needs_review"] == len(missing) == 1
    assert Decimal(body["awaiting_refund"]) == Decimal("0.00")

    # A sent May settlement is money the parents still owe.
    snacks = category_by_path(db, "Jedzenie/Przekąski").id
    for allocation in missing:
        allocation.category_id = snacks
    db.commit()
    created = client.post(
        "/settlements", json={"period_start": "2026-05-02", "period_end": "2026-05-31"}
    ).json()
    assert client.post(f"/settlements/{created['id']}/send").status_code == 200

    body = dashboard(client, "settlements", "2026-06-01", "2026-06-30")
    assert body["needs_review"] == 0
    assert Decimal(body["awaiting_refund"]) == Decimal("50.00")
