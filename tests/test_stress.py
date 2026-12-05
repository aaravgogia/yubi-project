"""Adversarial and boundary stress tests for the bond pricing & elasticity engine."""

from datetime import date
from decimal import Decimal

import pytest

from bond_engine.elasticity import (
    ConstantElasticityDemandCurve,
    OrderBookLevel,
    PiecewiseOrderBookCurve,
)
from bond_engine.models import (
    BondSpec,
    CouponFrequency,
    DayCountConvention,
)
from bond_engine.pricer import price_bond, solve_ytm


def _base_bond(**overrides) -> BondSpec:
    params = dict(
        bond_id="STRESS-01",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        issue_date=date(2024, 1, 15),
        maturity_date=date(2029, 1, 15),
        frequency=CouponFrequency.SEMI_ANNUAL,
        day_count=DayCountConvention.THIRTY_360_US,
    )
    params.update(overrides)
    return BondSpec(**params)


def test_settlement_on_or_after_maturity_raises() -> None:
    bond = _base_bond()
    with pytest.raises(ValueError, match="must precede maturity_date"):
        price_bond(bond, settlement_date=bond.maturity_date, ytm=Decimal("0.05"))
    with pytest.raises(ValueError, match="must precede maturity_date"):
        price_bond(bond, settlement_date=date(2030, 1, 1), ytm=Decimal("0.05"))
    with pytest.raises(ValueError, match="must precede maturity_date"):
        solve_ytm(bond, settlement_date=bond.maturity_date, target_price=Decimal("1000"))


def test_invalid_bond_spec_dates_and_rates() -> None:
    with pytest.raises(ValueError, match="face_value"):
        _base_bond(face_value=Decimal("0"))
    with pytest.raises(ValueError, match="coupon_rate"):
        _base_bond(coupon_rate=Decimal("-0.01"))
    with pytest.raises(ValueError, match="maturity_date"):
        _base_bond(issue_date=date(2025, 1, 1), maturity_date=date(2024, 1, 1))


def test_zero_percent_coupon_and_distressed_50pct_yield() -> None:
    bond = _base_bond(coupon_rate=Decimal("0"), frequency=CouponFrequency.SEMI_ANNUAL)
    settlement = date(2025, 6, 16)
    distressed_ytm = Decimal("0.50")

    res = price_bond(bond, settlement, ytm=distressed_ytm)
    assert res.accrued_interest == Decimal("0")
    assert Decimal("0") < res.clean_price < bond.face_value

    recovered = solve_ytm(bond, settlement, res.clean_price, is_clean=True)
    assert abs(recovered - distressed_ytm) < Decimal("1e-11")


def test_extreme_yield_below_minus_100pct_per_period_raises() -> None:
    bond = _base_bond(frequency=CouponFrequency.ANNUAL)
    with pytest.raises(ValueError, match="non-positive compounding factor"):
        price_bond(bond, date(2025, 6, 16), ytm=Decimal("-1.0"))


def test_non_positive_target_price_in_ytm_solver_raises() -> None:
    bond = _base_bond()
    with pytest.raises(ValueError, match="target_price must be positive"):
        solve_ytm(bond, date(2025, 6, 16), target_price=Decimal("0"))
    with pytest.raises(ValueError, match="target_price must be positive"):
        solve_ytm(bond, date(2025, 6, 16), target_price=Decimal("-50"))


def test_elasticity_adversarial_inputs() -> None:
    with pytest.raises(ValueError, match="elasticity_magnitude"):
        ConstantElasticityDemandCurve(Decimal("100"), Decimal("1000"), Decimal("0"))

    with pytest.raises(ValueError, match="at least 2"):
        PiecewiseOrderBookCurve([OrderBookLevel(Decimal("100"), Decimal("500"))])

    book = PiecewiseOrderBookCurve(
        [
            OrderBookLevel(Decimal("105"), Decimal("100")),
            OrderBookLevel(Decimal("95"), Decimal("200")),
        ]
    )
    with pytest.raises(ValueError, match="outside order-book depth"):
        book.clearing_price(Decimal("500"))
