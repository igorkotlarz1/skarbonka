"""`/settlements`: preview, sending, the parents' refund (M9) and the Gmail draft (M11)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from skarbonka.api.deps import get_gmail_config, get_gmail_transport, get_now
from skarbonka.api.imports import SessionDep
from skarbonka.api.transactions import atomic, category_paths
from skarbonka.db.models import Settlement
from skarbonka.domain import settlements as domain
from skarbonka.domain.settlements import DATE_BASIS, SettlementError, Summary
from skarbonka.mail.gmail import GmailApiError, GmailAuthError, GmailConfig, create_draft
from skarbonka.mail.message import settlement_message
from skarbonka.reports.excel import render_xlsx
from skarbonka.reports.model import build_report, filename
from skarbonka.reports.pdf import PdfUnavailableError, render_pdf

router = APIRouter(prefix="/settlements", tags=["settlements"])

NowDep = Annotated[datetime, Depends(get_now)]
GmailConfigDep = Annotated[GmailConfig, Depends(get_gmail_config)]
GmailTransportDep = Annotated[httpx.BaseTransport | None, Depends(get_gmail_transport)]


class LineOut(BaseModel):
    allocation_id: int
    transaction_id: int
    transaction_date: date
    counterparty: str
    title: str
    merchant: str | None
    category: str | None
    amount: Decimal
    late: bool


class CategoryTotalOut(BaseModel):
    category: str | None
    total: Decimal
    previous_total: Decimal


class PaymentOut(BaseModel):
    transaction_id: int
    transaction_date: date
    amount: Decimal
    matched_by: str


class SummaryOut(BaseModel):
    period_start: date
    period_end: date
    date_basis: str = DATE_BASIS
    total: Decimal
    previous_id: int | None
    previous_total: Decimal
    uncategorized: int
    categories: list[CategoryTotalOut]
    lines: list[LineOut]


class SettlementOut(SummaryOut):
    id: int
    status: str
    created_at: datetime
    sent_at: datetime | None
    paid_at: datetime | None
    paid_amount: Decimal
    payments: list[PaymentOut]


class SettlementListItem(BaseModel):
    id: int
    period_start: date
    period_end: date
    status: str
    total: Decimal
    sent_at: datetime | None
    paid_at: datetime | None
    paid_amount: Decimal


class CreateIn(BaseModel):
    period_start: date | None = None
    period_end: date


class CandidateOut(BaseModel):
    transaction_id: int
    transaction_date: date
    counterparty: str
    title: str
    amount: Decimal
    exact: bool
    suggested: bool


class LinkIn(BaseModel):
    transaction_ids: list[int] = Field(default_factory=list, max_length=20)
    mark_paid: bool = False


class MatchResult(BaseModel):
    matched: int


class GmailDraftOut(BaseModel):
    draft_id: str
    url: str  # opens the draft in Gmail


def _summary_fields(session: SessionDep, summary: Summary) -> dict[str, object]:
    paths = category_paths(session)

    def path(category_id: int | None) -> str | None:
        return paths.get(category_id) if category_id is not None else None

    return {
        "period_start": summary.period_start,
        "period_end": summary.period_end,
        "total": summary.total,
        "previous_id": summary.previous_id,
        "previous_total": summary.previous_total,
        "uncategorized": summary.uncategorized,
        "categories": [
            CategoryTotalOut(
                category=path(c.category_id), total=c.total, previous_total=c.previous_total
            )
            for c in summary.categories
        ],
        "lines": [
            LineOut(
                allocation_id=line.allocation_id,
                transaction_id=line.transaction_id,
                transaction_date=line.transaction_date,
                counterparty=line.counterparty,
                title=line.title,
                merchant=line.merchant,
                category=path(line.category_id),
                amount=line.amount,
                late=line.late,
            )
            for line in summary.lines
        ],
    }


def _paid(s: Settlement) -> Decimal:
    return sum((p.amount for p in s.payments), Decimal("0.00"))


def _out(session: SessionDep, s: Settlement, summary: Summary) -> SettlementOut:
    return SettlementOut(
        id=s.id,
        status=s.status,
        created_at=s.created_at,
        sent_at=s.sent_at,
        paid_at=s.paid_at,
        paid_amount=_paid(s),
        payments=[
            PaymentOut(
                transaction_id=p.transaction_id,
                transaction_date=p.transaction.transaction_date,
                amount=p.amount,
                matched_by=p.matched_by,
            )
            for p in s.payments
        ],
        **_summary_fields(session, summary),  # type: ignore[arg-type]
    )


def _get(session: SessionDep, settlement_id: int) -> Settlement:
    s = session.get(Settlement, settlement_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such settlement")
    return s


def _conflict(exc: SettlementError) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.get("")
def list_settlements(session: SessionDep) -> list[SettlementListItem]:
    rows = session.scalars(select(Settlement).order_by(Settlement.period_end.desc()))
    return [
        SettlementListItem(
            id=s.id,
            period_start=s.period_start,
            period_end=s.period_end,
            status=s.status,
            total=s.total,
            sent_at=s.sent_at,
            paid_at=s.paid_at,
            paid_amount=_paid(s),
        )
        for s in rows
    ]


@router.get("/preview")
def preview(
    session: SessionDep, now: NowDep, period_end: date, period_start: date | None = None
) -> SummaryOut:
    """What a new settlement for the period would contain; nothing is saved."""
    start = period_start or domain.default_period_start(session, now.date())
    try:
        summary = domain.summarize(session, start, period_end)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return SummaryOut(**_summary_fields(session, summary))  # type: ignore[arg-type]


@router.post("", status_code=status.HTTP_201_CREATED)
def create(body: CreateIn, session: SessionDep, now: NowDep) -> SettlementOut:
    try:
        with atomic(session):
            s = domain.create_draft(session, body.period_start, body.period_end, now.date())
    except SettlementError as exc:
        raise _conflict(exc) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _out(session, s, domain.refresh(session, s))


@router.post("/match-refunds")
def match_refunds(session: SessionDep, now: NowDep) -> MatchResult:
    """Link incoming transfers equal to a sent settlement's total (also runs after imports)."""
    with atomic(session):
        matched = domain.match_refunds(session, now)
    return MatchResult(matched=matched)


@router.get("/{settlement_id}")
def get_settlement(settlement_id: int, session: SessionDep) -> SettlementOut:
    s = _get(session, settlement_id)
    with atomic(session):
        summary = domain.refresh(session, s)
    return _out(session, s, summary)


@router.delete("/{settlement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(settlement_id: int, session: SessionDep) -> Response:
    s = _get(session, settlement_id)
    try:
        with atomic(session):
            domain.delete_draft(session, s)
    except SettlementError as exc:
        raise _conflict(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{settlement_id}/send")
def send(settlement_id: int, session: SessionDep, now: NowDep) -> SettlementOut:
    """Freeze the total and lock its allocations (the email itself comes in M11)."""
    s = _get(session, settlement_id)
    try:
        with atomic(session):
            summary = domain.send(session, s, now)
    except SettlementError as exc:
        raise _conflict(exc) from exc
    return _out(session, s, summary)


@router.post("/{settlement_id}/reopen")
def reopen(settlement_id: int, session: SessionDep) -> SettlementOut:
    """Back to a draft for corrections (unlocks its allocations); not once it is paid."""
    s = _get(session, settlement_id)
    try:
        with atomic(session):
            domain.reopen(session, s)
    except SettlementError as exc:
        raise _conflict(exc) from exc
    return _out(session, s, domain.refresh(session, s))


@router.get("/{settlement_id}/refund-candidates")
def refund_candidates(settlement_id: int, session: SessionDep) -> list[CandidateOut]:
    s = _get(session, settlement_id)
    return [CandidateOut(**vars(c)) for c in domain.refund_candidates(session, s)]


@router.post("/{settlement_id}/payments")
def link_payments(
    settlement_id: int, body: LinkIn, session: SessionDep, now: NowDep
) -> SettlementOut:
    """Link transfers by hand (two transfers, a rounded amount) or mark it paid anyway."""
    s = _get(session, settlement_id)
    try:
        with atomic(session):
            domain.link_payments(session, s, body.transaction_ids, now, mark_paid=body.mark_paid)
    except SettlementError as exc:
        raise _conflict(exc) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _out(session, s, domain.refresh(session, s))


REPORT_TYPES = {
    "pdf": ("application/pdf", render_pdf),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", render_xlsx),
}


def _pdf_unavailable(exc: PdfUnavailableError) -> HTTPException:
    """503 naming the system packages the server lacks; the Excel report keeps working."""
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "PDF needs Pango: sudo apt install libpango-1.0-0 libpangoft2-1.0-0 "
        "libharfbuzz-subset0 fonts-dejavu-core",
    )


@router.get(
    "/{settlement_id}/report.{kind}",
    response_class=Response,
    responses={200: {"content": {media: {} for media, _ in REPORT_TYPES.values()}}},
)
def report(settlement_id: int, kind: str, session: SessionDep) -> Response:
    """The report for the parents: PDF or Excel. A draft reports its live lines."""
    if kind not in REPORT_TYPES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "report is pdf or xlsx")
    s = _get(session, settlement_id)
    with atomic(session):
        content = build_report(session, s)
    media_type, render = REPORT_TYPES[kind]
    name = filename(s.period_start, s.period_end, kind)
    try:
        body = render(content)
    except PdfUnavailableError as exc:
        raise _pdf_unavailable(exc) from exc
    return Response(
        body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/{settlement_id}/gmail-draft")
def gmail_draft(
    settlement_id: int,
    session: SessionDep,
    config: GmailConfigDep,
    transport: GmailTransportDep,
) -> GmailDraftOut:
    """Put the settlement mail, PDF and Excel attached, in the owner's Gmail as a draft.

    Nothing is sent: the owner reads the draft and sends it themselves. Only a sent
    settlement has a mail, because its total is frozen.
    """
    s = _get(session, settlement_id)
    if s.status != "sent":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Szkic maila można utworzyć tylko dla rozliczenia oznaczonego jako wysłane",
        )
    if not config.recipients:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Brak adresatów: ustaw SKARBONKA_GMAIL_RECIPIENTS w .env"
        )
    with atomic(session):
        content = build_report(session, s)
    try:
        message = settlement_message(content, config.recipients)
    except PdfUnavailableError as exc:
        raise _pdf_unavailable(exc) from exc
    try:
        draft = create_draft(config, message, transport=transport)
    except GmailAuthError as exc:  # the message says which command to run
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except GmailApiError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return GmailDraftOut(draft_id=draft.id, url=draft.url)
