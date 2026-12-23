"""Dashboard numbers (M12), aggregated in SQL so years of history stay fast.

Two views of spending, both without own transfers and without the parents' refunds:
"settlements" is what the parents could refund (not personal), "mine" is everything.
Shop refunds (card or BLIK credits) reduce spending, as in settlements.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from skarbonka.db.models import (
    Account,
    Allocation,
    Category,
    Settlement,
    SettlementPayment,
    Transaction,
)
from skarbonka.domain.imports import BANK_ING
from skarbonka.domain.settlements import CREDIT_KINDS, ZERO, excluded_category_ids

View = Literal["settlements", "mine"]


@dataclass(frozen=True)
class CategorySum:
    category_id: int | None  # a top-level category; None is "no category yet"
    name: str | None
    total: Decimal
    previous_total: Decimal


@dataclass(frozen=True)
class Dashboard:
    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    total: Decimal
    previous_total: Decimal
    change: Decimal
    change_percent: Decimal | None  # None when the previous period had no spending
    categories: list[CategorySum]
    needs_review: int
    awaiting_refund: Decimal


def previous_period(date_from: date, date_to: date) -> tuple[date, date]:
    """The period of the same length that ends the day before `date_from`."""
    end = date_from - timedelta(days=1)
    return end - (date_to - date_from), end


def _sums(
    session: Session, view: View, start: date, end: date
) -> dict[tuple[int | None, str | None], Decimal]:
    parent = aliased(Category)
    top_id = func.coalesce(parent.id, Category.id)
    top_name = func.coalesce(parent.name, Category.name)
    excluded = excluded_category_ids(session)
    conditions: list[ColumnElement[bool]] = [
        Account.bank == BANK_ING,
        Transaction.transaction_date >= start,
        Transaction.transaction_date <= end,
        Transaction.id.not_in(select(SettlementPayment.transaction_id)),
        or_(Allocation.category_id.is_(None), Allocation.category_id.not_in(excluded)),
        or_(
            Allocation.amount < 0,
            and_(Allocation.amount > 0, Transaction.operation_kind.in_(CREDIT_KINDS)),
        ),
    ]
    if view == "settlements":
        conditions.append(Allocation.personal.is_(False))
    query = (
        select(top_id, top_name, -func.sum(Allocation.amount))
        .select_from(Allocation)
        .join(Transaction, Allocation.transaction_id == Transaction.id)
        .join(Account, Transaction.account_id == Account.id)
        .outerjoin(Category, Allocation.category_id == Category.id)
        .outerjoin(parent, Category.parent_id == parent.id)
        .where(*conditions)
        .group_by(top_id, top_name)
    )
    return {(row[0], row[1]): row[2] for row in session.execute(query)}


def _needs_review(session: Session, start: date, end: date) -> int:
    """Transactions with a part that has no category, as the transaction list counts them."""
    query = (
        select(func.count())
        .select_from(Transaction)
        .where(
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
            Transaction.allocations.any(Allocation.category_id.is_(None)),
        )
    )
    return session.scalar(query) or 0


def _awaiting_refund(session: Session) -> Decimal:
    """Totals of sent, unpaid settlements minus what has already come back."""
    sent = Settlement.status == "sent"
    owed = session.scalar(select(func.sum(Settlement.total)).where(sent)) or ZERO
    paid = (
        session.scalar(select(func.sum(SettlementPayment.amount)).join(Settlement).where(sent))
        or ZERO
    )
    return max(owed - paid, ZERO)


def build(session: Session, view: View, date_from: date, date_to: date) -> Dashboard:
    previous_from, previous_to = previous_period(date_from, date_to)
    current = _sums(session, view, date_from, date_to)
    before = _sums(session, view, previous_from, previous_to)
    categories = [
        CategorySum(
            category_id=key[0],
            name=key[1],
            total=current.get(key, ZERO),
            previous_total=before.get(key, ZERO),
        )
        for key in current.keys() | before.keys()
    ]
    categories.sort(key=lambda c: (-c.total, -c.previous_total, c.category_id or 0))
    total = sum(current.values(), ZERO)
    previous_total = sum(before.values(), ZERO)
    change = total - previous_total
    percent = (
        (change / previous_total * 100).quantize(Decimal("0.1")) if previous_total > 0 else None
    )
    return Dashboard(
        date_from=date_from,
        date_to=date_to,
        previous_from=previous_from,
        previous_to=previous_to,
        total=total,
        previous_total=previous_total,
        change=change,
        change_percent=percent,
        categories=categories,
        needs_review=_needs_review(session, date_from, date_to),
        awaiting_refund=_awaiting_refund(session),
    )
