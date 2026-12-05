"""Tests for institutional debt demand elasticity and market-clearing equilibrium."""

from datetime import date
from decimal import Decimal

import pytest

from bond_engine.elasticity import (
    ConstantElasticityDemandCurve,
    OrderBookLevel,
    PiecewiseOrderBookCurve,
    analyze_demand_elasticity,
    compute_arc_elasticity,
)
from bond_engine.models import (
    BondSpec,
    CouponFrequency,
    DayCountConvention,
)

TOL = Decimal("1e-12")


def _sample_bond() -> BondSpec:
    return BondSpec(
        bond_id="ELAS-2030",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        issue_date=date(2024, 1, 15),
        maturity_date=date(2030, 1, 15),
        frequency=CouponFrequency.SEMI_ANNUAL,
        day_count=DayCountConvention.THIRTY_360_US,
    )


def test_constant_elasticity_law_of_demand_and_clearing() -> None:
    curve = ConstantElasticityDemandCurve(
        reference_price=Decimal("1000"),
        reference_demand=Decimal("100000"),
        elasticity_magnitude=Decimal("2.5"),
    )
    prices = [Decimal("900"), Decimal("950"), Decimal("1000"), Decimal("1050"), Decimal("1100")]
    demands = [curve.demand_at_price(p) for p in prices]

    # Law of demand: dQ/dP < 0
    for i in range(len(demands) - 1):
        assert demands[i] > demands[i + 1]

    for p in prices:
        assert curve.point_elasticity(p) == Decimal("-2.5")

    # Clearing equilibrium round-trip: Q(P*(S)) == S
    for supply in [Decimal("75000"), Decimal("100000"), Decimal("140000")]:
        p_star = curve.clearing_price(supply)
        assert abs(curve.demand_at_price(p_star) - supply) < Decimal("1e-10")


def test_piecewise_order_book_law_of_demand_and_clearing() -> None:
    # Intentionally unsorted + duplicate price level to verify aggregation & sorting
    levels = [
        OrderBookLevel(Decimal("1010"), Decimal("100")),
        OrderBookLevel(Decimal("1050"), Decimal("200")),
        OrderBookLevel(Decimal("1030"), Decimal("150")),
        OrderBookLevel(Decimal("1030"), Decimal("50")),
        OrderBookLevel(Decimal("990"), Decimal("300")),
    ]
    book = PiecewiseOrderBookCurve(levels)

    # Strictly decreasing demand as price increases
    test_prices = [Decimal("990"), Decimal("1000"), Decimal("1020"), Decimal("1040"), Decimal("1050")]
    demands = [book.demand_at_price(p) for p in test_prices]
    for i in range(len(demands) - 1):
        assert demands[i] > demands[i + 1]
        assert book.point_elasticity(test_prices[i]) < Decimal("0")

    # Clearing price round-trip inside book depth [200, 800]
    for supply in [Decimal("250"), Decimal("400"), Decimal("650")]:
        p_star = book.clearing_price(supply)
        assert abs(book.demand_at_price(p_star) - supply) < TOL


def test_arc_elasticity_symmetry() -> None:
    p1, q1 = Decimal("1000"), Decimal("50000")
    p2, q2 = Decimal("1020"), Decimal("47500")
    e_forward = compute_arc_elasticity(p1, q1, p2, q2)
    e_backward = compute_arc_elasticity(p2, q2, p1, q1)
    assert e_forward < Decimal("0")
    assert abs(e_forward - e_backward) < TOL


def test_analyze_demand_elasticity_end_to_end_decimal_outputs() -> None:
    bond = _sample_bond()
    settlement = date(2025, 6, 16)
    curve = ConstantElasticityDemandCurve(
        reference_price=Decimal("1000"),
        reference_demand=Decimal("200000"),
        elasticity_magnitude=Decimal("1.8"),
    )
    metrics = analyze_demand_elasticity(
        bond=bond,
        settlement_date=settlement,
        base_ytm=Decimal("0.055"),
        curve=curve,
        price_shock_pct=Decimal("0.01"),
        supply_shock_qty=Decimal("220000"),
    )

    assert metrics.point_elasticity < Decimal("0")
    assert metrics.arc_elasticity < Decimal("0")
    assert metrics.shocked_demand < metrics.base_demand
    assert metrics.clearing_price < metrics.base_price
    assert metrics.clearing_yield > metrics.base_yield

    for val in (
        metrics.base_price,
        metrics.base_yield,
        metrics.base_demand,
        metrics.shocked_price,
        metrics.shocked_yield,
        metrics.shocked_demand,
        metrics.point_elasticity,
        metrics.arc_elasticity,
        metrics.yield_spread_sensitivity,
        metrics.clearing_price,
        metrics.clearing_yield,
    ):
        assert isinstance(val, Decimal)
        assert not isinstance(val, float)


def test_linear_demand_curve_and_clearing() -> None:
    """LinearDemandCurve must satisfy law of demand and exact clearing price."""
    from bond_engine.elasticity import LinearDemandCurve

    curve = LinearDemandCurve(
        reference_price=Decimal("1000"),
        reference_demand=Decimal("500000"),
        slope_magnitude=Decimal("1000"),
    )
    assert curve.demand_at_price(Decimal("1010")) < curve.demand_at_price(Decimal("1000"))
    assert curve.point_elasticity(Decimal("1000")) == Decimal("-2")
    p_star = curve.clearing_price(Decimal("550000"))
    assert p_star == Decimal("950")
