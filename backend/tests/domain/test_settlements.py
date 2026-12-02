"""Pure parts of settlements: the refund sum and the lock rule."""

from decimal import Decimal

import pytest

from skarbonka.db.models import Allocation
from skarbonka.domain.settlements import LockedError, ensure_unlocked, to_refund


@pytest.mark.parametrize(
    ("amounts", "expected"),
    [
        (["-100.00", "-50.55"], "150.55"),
        (["-100.00", "30.10"], "69.90"),  # a shop refund lowers what is owed
        ([], "0.00"),
        (["-0.10", "-0.20"], "0.30"),  # Decimal, never 0.30000000000000004
        (["12.00", "-12.00"], "0.00"),  # not "-0.00"
    ],
)
def test_to_refund(amounts: list[str], expected: str) -> None:
    result = to_refund(Decimal(a) for a in amounts)
    assert str(result) == expected


def test_locked_only_when_claimed() -> None:
    ensure_unlocked([Allocation(amount=Decimal("-1.00"))])
    with pytest.raises(LockedError):
        ensure_unlocked([Allocation(amount=Decimal("-1.00"), settlement_id=7)])
