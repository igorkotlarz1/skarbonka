"""M9 gate: settlements for a period, totals to the grosz, locking, refund matching."""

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
from skarbonka.db.models import Account, Allocation, ImportBatch, Transaction
from skarbonka.domain.categories import category_by_path
from skarbonka.domain.imports import import_ing_file
from skarbonka.importers.synthetic_ing import (
    MAIN_ACCOUNT,
    SAVINGS_ACCOUNT,
    Kind,
    SyntheticTransaction,
    generate_export,
    render_csv,
)

GROCERIES = "Jedzenie/Zakupy spożywcze"
FURNITURE = "Dom/Meble i wyposażenie"
OTHER = "Inne"

_numbers = count(9_000_001)


def row(
    kind: Kind,
    day: date,
    counterparty: str,
    amount: str,
    *,
    booked: date | None = None,
    account: str = MAIN_ACCOUNT,
    title: str = " Płatność kartą Nr karty 4246xx1234",
) -> SyntheticTransaction:
    return SyntheticTransaction(
        kind, day, booked or day, counterparty, title, "", "", f"'{next(_numbers)}'",
        Decimal(amount), account,
    )  # fmt: skip


def card(day: date, counterparty: str, amount: str, *, booked: date | None = None) -> Any:
    return row("card", day, counterparty, amount, booked=booked)


def transfer_in(day: date, amount: str) -> SyntheticTransaction:
    return row("transfer_in", day, " JAN TESTOWY ", amount, title=" Zwrot za zakupy ")


def export(*rows: SyntheticTransaction) -> bytes:
    base = generate_export(
        seed=909, accounts=(MAIN_ACCOUNT, SAVINGS_ACCOUNT),
        start=date(2026, 5, 1), end=date(2026, 7, 31),
    )  # fmt: skip
    return render_csv(replace(base, transactions=rows))


def load(session: Session, name: str, *rows: SyntheticTransaction) -> None:
    import_ing_file(session, name, export(*rows), model=None)
    # Fixture setup, not the code under test: anything left uncategorized becomes "Inne".
    other = category_by_path(session, OTHER).id
    for a in session.scalars(select(Allocation).where(Allocation.category_id.is_(None))):
        a.category_id = other
    session.commit()


JUNE_1, JUNE_30 = date(2026, 6, 1), date(2026, 6, 30)
ROWS = (
    card(date(2026, 5, 31), " LIDL SKLEP  GLIWICE  POL ", "-10.00", booked=JUNE_1),  # May
    card(JUNE_1, " LIDL SKLEP  GLIWICE  POL ", "-100.00", booked=date(2026, 6, 3)),  # in
    card(JUNE_30, " JMP S.A. BIEDRONKA 6279  KATOWICE ", "-50.55", booked=date(2026, 7, 2)),  # in
    card(date(2026, 7, 1), " LIDL SKLEP  GLIWICE  POL ", "-20.00"),  # July
    card(date(2026, 6, 10), " ZABKA Z1234  GLIWICE  POL ", "-15.99"),  # personal (rule)
    row("refund", date(2026, 6, 12), " LIDL SKLEP  GLIWICE  POL ", "30.10"),  # shop refund
    transfer_in(date(2026, 6, 15), "200.00"),  # money in, not a purchase
    row("internal", date(2026, 6, 16), " ANNA TESTOWA ", "-500.00", title=" Przelew własny "),
    row(
        "internal",
        date(2026, 6, 16),
        " ANNA TESTOWA ",
        "500.00",
        title=" Przelew własny ",
        account=SAVINGS_ACCOUNT,
    ),
    card(date(2026, 6, 20), " IKEA KATOWICE  KATOWICE  POL ", "-300.00"),  # split below
    row("blik", date(2026, 6, 8), " SKLEP INTERNETOWY XYZ ", "-25.25", title=" Płatność BLIK "),
)
# 100.00 + 50.55 - 30.10 + 250.00 (IKEA, non-personal part) + 25.25, worked out by hand.
JUNE_TOTAL = Decimal("395.70")


@pytest.fixture
def loaded(db: Session, client: TestClient) -> Session:
    seed(db, load_seed())
    load(db, "may-july.csv", *ROWS)
    ikea = find(db, "IKEA", "-300.00")
    parts = [
        {"amount": "-250.00", "category": FURNITURE, "personal": False},
        {"amount": "-50.00", "category": FURNITURE, "personal": True},
    ]
    assert client.put(f"/transactions/{ikea.id}/splits", json={"parts": parts}).status_code == 200
    # An account from another bank: never part of a settlement.
    revolut = Account(bank="revolut", name="Revolut", currency="PLN")
    db.add(revolut)
    db.flush()
    batch = db.scalars(select(ImportBatch)).first()
    assert batch is not None
    t = Transaction(
        account_id=revolut.id, import_batch_id=batch.id, dedup_key="rev:1",
        transaction_date=date(2026, 6, 5), amount=Decimal("-999.99"), currency="PLN",
        counterparty="TRIP SHOP",
    )  # fmt: skip
    t.allocations.append(
        Allocation(amount=t.amount, category_id=category_by_path(db, GROCERIES).id)
    )
    db.add(t)
    db.commit()
    return db


def find(session: Session, marker: str, amount: str) -> Transaction:
    return session.scalars(
        select(Transaction).where(
            Transaction.counterparty.contains(marker), Transaction.amount == Decimal(amount)
        )
    ).one()


def create(client: TestClient, end: date, start: date | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"period_end": end.isoformat()}
    if start is not None:
        body["period_start"] = start.isoformat()
    response = client.post("/settlements", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def send(client: TestClient, settlement: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"/settlements/{settlement['id']}/send")
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def amounts(settlement: dict[str, Any]) -> list[str]:
    return sorted(line["amount"] for line in settlement["lines"])


def send_may(client: TestClient) -> dict[str, Any]:
    return send(client, create(client, date(2026, 5, 31), start=date(2026, 5, 1)))


def test_total_matches_hand_calculation(loaded: Session, client: TestClient) -> None:
    """Only non-personal ING allocations count, shop refunds subtract, total to the grosz."""
    june = create(client, JUNE_30, start=JUNE_1)
    assert Decimal(june["total"]) == JUNE_TOTAL
    assert june["total"] == "395.70"
    assert amounts(june) == sorted(["-100.00", "-50.55", "30.10", "-250.00", "-25.25"])


def test_shop_refund_reduces_but_incoming_transfer_does_not(
    loaded: Session, client: TestClient
) -> None:
    """A positive card transaction (shop refund) lowers the total; money received does not."""
    june = create(client, JUNE_30, start=JUNE_1)
    assert "30.10" in amounts(june)
    assert "200.00" not in amounts(june)
    assert "500.00" not in amounts(june)
    assert "-500.00" not in amounts(june)


def test_period_uses_transaction_date(loaded: Session, client: TestClient) -> None:
    """Boundary days are inside the period; the booking date is ignored (Europe/Warsaw dates)."""
    june = create(client, JUNE_30, start=JUNE_1)
    dates = {line["transaction_date"] for line in june["lines"]}
    assert "2026-06-01" in dates
    assert "2026-06-30" in dates
    assert "2026-05-31" not in dates
    assert "2026-07-01" not in dates
    assert june["date_basis"] == "transaction_date"


def test_default_period_starts_day_after_previous(loaded: Session, client: TestClient) -> None:
    """With no start given, the new settlement starts the day after the previous one ends."""
    send_may(client)
    preview = client.get("/settlements/preview", params={"period_end": "2026-06-30"})
    assert preview.status_code == 200, preview.text
    assert preview.json()["period_start"] == "2026-06-01"
    june = create(client, JUNE_30)
    assert june["period_start"] == "2026-06-01"
    assert june["total"] == "395.70"


def test_allocation_not_counted_twice(loaded: Session, client: TestClient) -> None:
    """An allocation already in a sent settlement never enters another one."""
    send_may(client)
    overlapping = create(client, JUNE_30, start=date(2026, 5, 15))
    assert "-10.00" not in amounts(overlapping)
    assert overlapping["total"] == "395.70"


def test_sent_settlement_locks_allocations(loaded: Session, client: TestClient) -> None:
    """After `sent`, every way of editing its allocations returns 409; a draft locks nothing."""
    june = create(client, JUNE_30, start=JUNE_1)
    lidl = find(loaded, "LIDL", "-100.00")
    allocation_id = lidl.allocations[0].id
    patch = client.patch(f"/allocations/{allocation_id}", json={"personal": False})
    assert patch.status_code == 200, patch.text

    send(client, june)
    assert client.patch(f"/allocations/{allocation_id}", json={"personal": True}).status_code == 409
    bulk = {"allocation_ids": [allocation_id], "personal": True}
    assert client.post("/allocations/bulk", json=bulk).status_code == 409
    assert client.post(f"/allocations/{allocation_id}/accept", json={}).status_code == 409
    category = {"category": OTHER}
    assert client.put(f"/transactions/{lidl.id}/category", json=category).status_code == 409
    parts = [
        {"amount": "-60.00", "category": GROCERIES, "personal": False},
        {"amount": "-40.00", "category": GROCERIES, "personal": True},
    ]
    assert client.put(f"/transactions/{lidl.id}/splits", json={"parts": parts}).status_code == 409
    loaded.expire_all()
    allocation = loaded.get_one(Allocation, allocation_id)
    assert allocation.personal is False
    assert allocation.category_id == category_by_path(loaded, GROCERIES).id


def test_uncategorized_blocks_sending(loaded: Session, client: TestClient) -> None:
    """A draft shows uncategorized lines, but cannot be sent until they get a category."""
    blik = find(loaded, "XYZ", "-25.25")
    blik.allocations[0].category_id = None
    loaded.commit()
    june = create(client, JUNE_30, start=JUNE_1)
    assert june["uncategorized"] == 1
    assert client.post(f"/settlements/{june['id']}/send").status_code == 409


def test_exact_transfer_matched_as_refund(loaded: Session, client: TestClient) -> None:
    """An incoming transfer equal to the total is matched as the refund and marks it paid."""
    june = send(client, create(client, JUNE_30, start=JUNE_1))
    load(loaded, "july-refund.csv", transfer_in(date(2026, 7, 3), "395.70"))
    assert client.post("/settlements/match-refunds").status_code == 200
    detail = client.get(f"/settlements/{june['id']}").json()
    assert detail["status"] == "paid"
    assert [(p["amount"], p["matched_by"]) for p in detail["payments"]] == [("395.70", "auto")]


def test_near_amount_suggested_then_linked_by_hand(loaded: Session, client: TestClient) -> None:
    """A near amount is only suggested; the owner can link several transfers by hand."""
    june = send(client, create(client, JUNE_30, start=JUNE_1))
    load(
        loaded, "july-parents.csv",
        transfer_in(date(2026, 7, 2), "400.00"),
        transfer_in(date(2026, 7, 4), "200.00"),
        transfer_in(date(2026, 7, 5), "195.70"),
    )  # fmt: skip
    client.post("/settlements/match-refunds")
    detail = client.get(f"/settlements/{june['id']}").json()
    assert detail["status"] == "sent"
    assert detail["payments"] == []

    candidates = client.get(f"/settlements/{june['id']}/refund-candidates").json()
    assert [c["amount"] for c in candidates if c["suggested"]] == ["400.00"]

    halves = [c["transaction_id"] for c in candidates if c["amount"] in ("200.00", "195.70")]
    linked = client.post(f"/settlements/{june['id']}/payments", json={"transaction_ids": halves})
    assert linked.status_code == 200, linked.text
    assert linked.json()["status"] == "paid"
    assert sorted(p["matched_by"] for p in linked.json()["payments"]) == ["manual", "manual"]


def test_late_transaction_goes_to_next_settlement(loaded: Session, client: TestClient) -> None:
    """A purchase booked after its period was sent lands in the next settlement, marked late."""
    send(client, create(client, JUNE_30, start=JUNE_1))
    load(loaded, "late.csv", card(date(2026, 6, 25), " LIDL SKLEP  GLIWICE  POL ", "-7.77",
                                   booked=date(2026, 7, 6)))  # fmt: skip
    july = create(client, date(2026, 7, 31))
    assert july["period_start"] == "2026-07-01"
    assert july["total"] == "27.77"
    late = [(line["amount"], line["late"]) for line in july["lines"]]
    assert sorted(late) == [("-20.00", False), ("-7.77", True)]


def test_preview_category_totals_vs_previous(loaded: Session, client: TestClient) -> None:
    """The preview gives per-category totals and the previous settlement's totals beside them."""
    send_may(client)
    preview = client.get(
        "/settlements/preview", params={"period_start": "2026-06-01", "period_end": "2026-06-30"}
    ).json()
    by_category = {c["category"]: (c["total"], c["previous_total"]) for c in preview["categories"]}
    assert by_category == {
        GROCERIES: ("120.45", "10.00"),
        FURNITURE: ("250.00", "0.00"),
        OTHER: ("25.25", "0.00"),
    }
    assert preview["previous_total"] == "10.00"
    assert sum(Decimal(t) for t, _ in by_category.values()) == JUNE_TOTAL
