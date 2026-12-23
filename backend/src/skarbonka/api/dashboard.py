"""`/dashboard`: tiles and category totals for a period (M12)."""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict

from skarbonka.api.imports import SessionDep
from skarbonka.domain import dashboard as domain

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class CategorySumOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category_id: int | None
    name: str | None
    total: Decimal
    previous_total: Decimal


class DashboardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    total: Decimal
    previous_total: Decimal
    change: Decimal
    change_percent: Decimal | None
    categories: list[CategorySumOut]
    needs_review: int
    awaiting_refund: Decimal


@router.get("")
def get_dashboard(
    session: SessionDep, date_from: date, date_to: date, view: domain.View = "settlements"
) -> DashboardOut:
    if date_from > date_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "date_from is after date_to")
    return DashboardOut.model_validate(domain.build(session, view, date_from, date_to))
