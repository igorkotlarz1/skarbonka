"""Settlements: what the parents refund for a period, to the grosz (M9).

- A line is one allocation: ING only, not personal, not in an excluded category, not in
  another settlement. Debits count; credits count only when they are card or BLIK
  (shop refunds), never money received by transfer.
- Periods are inclusive and use the transaction date (a calendar date in Europe/Warsaw),
  not the booking date.
- A draft owns nothing: its lines are recomputed on every read. Sending claims the
  allocations (`allocations.settlement_id`), freezes the total and locks them.
- A purchase dated inside an already sent period but imported later is "late": it joins
  the next settlement and is shown as such.
- The refund: an incoming ING transfer after the period equal to the total is matched
  automatically; a near amount is only suggested; the owner can link several by hand.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from skarbonka.db.models import (
    Account,
    Allocation,
    AuditLog,
    Category,
    Merchant,
    Settlement,
    SettlementPayment,
    Transaction,
)
from skarbonka.domain.imports import BANK_ING

DATE_BASIS = "transaction_date"
CREDIT_KINDS = ("card", "blik")  # positive rows of these kinds are shop refunds
REFUND_KIND = "transfer"
NEAR_SHARE = Decimal("0.10")  # a transfer within ±10% of the total is suggested
GROSZ = Decimal("0.01")
ZERO = Decimal("0.00")
CLAIMED = ("sent", "paid")


class SettlementError(Exception):
    """The settlement is not in a state that allows this."""


class LockedError(SettlementError):
    """The allocation belongs to a sent settlement and cannot change."""


@dataclass(frozen=True)
class Line:
    allocation_id: int
    transaction_id: int
    transaction_date: date
    counterparty: str
    title: str
    merchant: str | None
    category_id: int | None
    amount: Decimal
    late: bool


@dataclass(frozen=True)
class CategoryTotal:
    category_id: int | None
    total: Decimal
    previous_total: Decimal


@dataclass(frozen=True)
class Summary:
    period_start: date
    period_end: date
    lines: list[Line]
    total: Decimal
    categories: list[CategoryTotal]
    previous_id: int | None
    previous_total: Decimal
    uncategorized: int


@dataclass(frozen=True)
class Candidate:
    transaction_id: int
    transaction_date: date
    counterparty: str
    title: str
    amount: Decimal
    exact: bool
    suggested: bool


def to_refund(amounts: Iterable[Decimal]) -> Decimal:
    """What the parents owe for these allocation amounts: debits are negative."""
    return (-sum(amounts, ZERO)).quantize(GROSZ) + ZERO  # + ZERO turns -0.00 into 0.00


def ensure_unlocked(allocations: Iterable[Allocation]) -> None:
    """Only sent or paid settlements claim allocations, so any claim means locked."""
    if any(a.settlement_id is not None for a in allocations):
        raise LockedError("allocation is in a sent settlement; reopen it to edit")


def excluded_category_ids(session: Session) -> set[int]:
    categories = list(session.scalars(select(Category)))
    excluded = {c.id for c in categories if c.excluded_from_settlement}
    return excluded | {c.id for c in categories if c.parent_id in excluded}


def current_draft(session: Session) -> Settlement | None:
    return session.scalars(select(Settlement).where(Settlement.status == "draft")).first()


def previous_settlement(
    session: Session, before: date, exclude_id: int | None = None
) -> Settlement | None:
    """The latest sent or paid settlement that ended before `before`."""
    query = select(Settlement).where(Settlement.period_end < before, Settlement.status.in_(CLAIMED))
    if exclude_id is not None:
        query = query.where(Settlement.id != exclude_id)
    return session.scalars(query.order_by(Settlement.period_end.desc())).first()


def default_period_start(session: Session, today: date, exclude_id: int | None = None) -> date:
    """The day after the latest settlement ends; the first of this month for the first one."""
    query = select(Settlement.period_end)
    if exclude_id is not None:
        query = query.where(Settlement.id != exclude_id)
    last = session.scalars(query.order_by(Settlement.period_end.desc())).first()
    return last + timedelta(days=1) if last is not None else today.replace(day=1)


def _claimed_periods(session: Session) -> list[tuple[date, date]]:
    rows = session.execute(
        select(Settlement.period_start, Settlement.period_end).where(Settlement.status.in_(CLAIMED))
    )
    return [(start, end) for start, end in rows]


LineQuery = Select[Allocation, Transaction, str]  # merchant name is None for no merchant


def _rows(session: Session, query: LineQuery) -> list[tuple[Allocation, Transaction, str | None]]:
    return [(a, t, m) for a, t, m in session.execute(query)]


def _base_query() -> LineQuery:
    return (
        select(Allocation, Transaction, Merchant.name)
        .join(Transaction, Allocation.transaction_id == Transaction.id)
        .outerjoin(Merchant, Transaction.merchant_id == Merchant.id)
        .order_by(Transaction.transaction_date, Transaction.id, Allocation.id)
    )


def _line(a: Allocation, t: Transaction, merchant: str | None, start: date) -> Line:
    return Line(
        allocation_id=a.id,
        transaction_id=t.id,
        transaction_date=t.transaction_date,
        counterparty=t.counterparty.strip(),
        title=t.title.strip(),
        merchant=merchant,
        category_id=a.category_id,
        amount=a.amount,
        late=t.transaction_date < start,
    )


def live_lines(session: Session, start: date, end: date) -> list[Line]:
    """Allocations that would go into a new settlement for [start, end] right now."""
    periods = _claimed_periods(session)
    earliest = min([start, *(s for s, _ in periods)])
    excluded = excluded_category_ids(session)
    paid_with = select(SettlementPayment.transaction_id)
    query = (
        _base_query()
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Account.bank == BANK_ING,
            Allocation.personal.is_(False),
            Allocation.settlement_id.is_(None),
            or_(Allocation.category_id.is_(None), Allocation.category_id.not_in(excluded)),
            or_(
                Allocation.amount < 0,
                and_(Allocation.amount > 0, Transaction.operation_kind.in_(CREDIT_KINDS)),
            ),
            Transaction.id.not_in(paid_with),
            Transaction.transaction_date >= earliest,
            Transaction.transaction_date <= end,
        )
    )

    def wanted(day: date) -> bool:
        if day >= start:
            return True
        # Late: dated inside a period that was already sent.
        return any(s <= day <= e for s, e in periods)

    return [
        _line(a, t, m, start) for a, t, m in _rows(session, query) if wanted(t.transaction_date)
    ]


def claimed_lines(session: Session, settlement: Settlement) -> list[Line]:
    query = _base_query().where(Allocation.settlement_id == settlement.id)
    return [_line(a, t, m, settlement.period_start) for a, t, m in _rows(session, query)]


def _by_category(lines: Sequence[Line]) -> dict[int | None, Decimal]:
    grouped: dict[int | None, list[Decimal]] = defaultdict(list)
    for line in lines:
        grouped[line.category_id].append(line.amount)
    return {category: to_refund(amounts) for category, amounts in grouped.items()}


def summarize(
    session: Session, start: date, end: date, settlement: Settlement | None = None
) -> Summary:
    """Lines, total and per-category totals beside the previous settlement's."""
    if start > end:
        raise ValueError("period_start is after period_end")
    if settlement is not None and settlement.status in CLAIMED:
        lines = claimed_lines(session, settlement)
    else:
        lines = live_lines(session, start, end)
    previous = previous_settlement(session, start, settlement.id if settlement else None)
    previous_lines = claimed_lines(session, previous) if previous is not None else []
    current, before = _by_category(lines), _by_category(previous_lines)
    categories = [
        CategoryTotal(category_id, total, before.get(category_id, ZERO))
        for category_id, total in current.items()
    ]
    categories.sort(key=lambda c: (-c.total, c.category_id or 0))
    return Summary(
        period_start=start,
        period_end=end,
        lines=lines,
        total=to_refund(line.amount for line in lines),
        categories=categories,
        previous_id=previous.id if previous is not None else None,
        previous_total=to_refund(line.amount for line in previous_lines),
        uncategorized=sum(1 for line in lines if line.category_id is None),
    )


def _audit(session: Session, settlement: Settlement, action: str, **after: object) -> None:
    session.flush()
    session.add(
        AuditLog(
            entity="settlement",
            entity_id=settlement.id,
            action=action,
            before=None,
            after={k: str(v) for k, v in after.items()},
        )
    )


def create_draft(session: Session, start: date | None, end: date, today: date) -> Settlement:
    if current_draft(session) is not None:
        raise SettlementError("a draft settlement already exists; send or delete it first")
    start = start or default_period_start(session, today)
    summary = summarize(session, start, end)
    settlement = Settlement(period_start=start, period_end=end, status="draft", total=summary.total)
    session.add(settlement)
    _audit(session, settlement, "create", period_start=start, period_end=end)
    return settlement


def refresh(session: Session, settlement: Settlement) -> Summary:
    """The settlement's summary; a draft's total follows the live lines."""
    summary = summarize(session, settlement.period_start, settlement.period_end, settlement)
    if settlement.status == "draft":
        settlement.total = summary.total
    return summary


def send(session: Session, settlement: Settlement, now: datetime) -> Summary:
    if settlement.status != "draft":
        raise SettlementError("only a draft can be sent")
    summary = refresh(session, settlement)
    if summary.uncategorized:
        raise SettlementError(f"{summary.uncategorized} line(s) have no category yet")
    if not summary.lines:
        raise SettlementError("nothing to settle in this period")
    ids = [line.allocation_id for line in summary.lines]
    for allocation in session.scalars(select(Allocation).where(Allocation.id.in_(ids))):
        allocation.settlement_id = settlement.id
    settlement.status, settlement.sent_at, settlement.total = "sent", now, summary.total
    _audit(session, settlement, "send", total=summary.total, lines=len(ids))
    return summary


def reopen(session: Session, settlement: Settlement) -> None:
    """Back to a draft for corrections; impossible once it is paid."""
    if settlement.status != "sent":
        raise SettlementError("only a sent, unpaid settlement can be reopened")
    if current_draft(session) is not None:
        raise SettlementError("another draft exists; send or delete it first")
    for allocation in session.scalars(
        select(Allocation).where(Allocation.settlement_id == settlement.id)
    ):
        allocation.settlement_id = None
    settlement.status, settlement.sent_at = "draft", None
    _audit(session, settlement, "reopen")


def delete_draft(session: Session, settlement: Settlement) -> None:
    if settlement.status != "draft":
        raise SettlementError("only a draft can be deleted")
    _audit(session, settlement, "delete")
    session.delete(settlement)


def refund_candidates(session: Session, settlement: Settlement) -> list[Candidate]:
    """Incoming ING transfers from the end of the period on, not linked to any settlement."""
    excluded = excluded_category_ids(session)
    internal = select(Allocation.transaction_id).where(Allocation.category_id.in_(excluded))
    rows = session.scalars(
        select(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Account.bank == BANK_ING,
            Transaction.amount > 0,
            Transaction.operation_kind == REFUND_KIND,
            Transaction.transaction_date >= settlement.period_end,
            Transaction.id.not_in(select(SettlementPayment.transaction_id)),
            Transaction.id.not_in(internal),
        )
        .order_by(Transaction.transaction_date, Transaction.id)
    )
    total = settlement.total
    return [
        Candidate(
            transaction_id=t.id,
            transaction_date=t.transaction_date,
            counterparty=t.counterparty.strip(),
            title=t.title.strip(),
            amount=t.amount,
            exact=t.amount == total,
            suggested=abs(t.amount - total) <= total * NEAR_SHARE,
        )
        for t in rows
    ]


def _mark_paid_if_covered(settlement: Settlement, now: datetime, force: bool = False) -> None:
    paid = sum((p.amount for p in settlement.payments), ZERO)
    if settlement.status == "sent" and (force or paid >= settlement.total):
        settlement.status, settlement.paid_at = "paid", now


def match_refunds(session: Session, now: datetime) -> int:
    """Link an exactly equal transfer to each sent settlement that has no payment yet."""
    matched = 0
    pending = session.scalars(
        select(Settlement).where(Settlement.status == "sent").order_by(Settlement.period_end)
    )
    for settlement in list(pending):
        if settlement.payments:
            continue
        exact = next((c for c in refund_candidates(session, settlement) if c.exact), None)
        if exact is None:
            continue
        settlement.payments.append(
            SettlementPayment(
                transaction_id=exact.transaction_id, amount=exact.amount, matched_by="auto"
            )
        )
        _mark_paid_if_covered(settlement, now)
        _audit(session, settlement, "refund_matched", transaction_id=exact.transaction_id)
        matched += 1
    return matched


def link_payments(
    session: Session,
    settlement: Settlement,
    transaction_ids: Sequence[int],
    now: datetime,
    mark_paid: bool = False,
) -> None:
    """The owner's manual link: several transfers, rounded amounts, or "paid anyway"."""
    if settlement.status not in CLAIMED:
        raise SettlementError("send the settlement before linking its refund")
    available = {c.transaction_id: c for c in refund_candidates(session, settlement)}
    unknown = sorted(set(transaction_ids) - available.keys())
    if unknown:
        raise ValueError(f"not an unlinked incoming transfer: {unknown}")
    for transaction_id in dict.fromkeys(transaction_ids):
        settlement.payments.append(
            SettlementPayment(
                transaction_id=transaction_id,
                amount=available[transaction_id].amount,
                matched_by="manual",
            )
        )
    _mark_paid_if_covered(settlement, now, force=mark_paid)
    _audit(session, settlement, "refund_linked", transactions=list(transaction_ids))
