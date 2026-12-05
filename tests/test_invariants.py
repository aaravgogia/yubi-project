"""Automated invariant verification suite for schedule, pricing, and YTM solver."""

from datetime import date
from decimal import Decimal

import pytest

from bond_engine.models import (
    BondSpec,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)
from bond_engine.pricer import price_bond, solve_ytm
from bond_engine.schedule import generate_schedule

TOL = Decimal("1e-12")


def _sample_corporate_bond(
    freq: CouponFrequency = CouponFrequency.SEMI_ANNUAL,
    day_count: DayCountConvention = DayCountConvention.THIRTY_360_US,
    coupon_rate: Decimal = Decimal("0.065"),
    issue_date: date = date(2024, 1, 15),
    maturity_date: date = date(2029, 1, 15),
) -> BondSpec:
    return BondSpec(
        bond_id="CORP-2029",
        face_value=Decimal("1000"),
        coupon_rate=coupon_rate,
        issue_date=issue_date,
        maturity_date=maturity_date,
        frequency=freq,
        day_count=day_count,
        business_day_convention=BusinessDayConvention.MODIFIED_FOLLOWING,
    )


@pytest.mark.parametrize(
    "freq",
    [
        CouponFrequency.ANNUAL,
        CouponFrequency.SEMI_ANNUAL,
        CouponFrequency.QUARTERLY,
        CouponFrequency.MONTHLY,
        CouponFrequency.ZERO_COUPON,
    ],
)
@pytest.mark.parametrize(
    "day_count",
    [
        DayCountConvention.THIRTY_360_US,
        DayCountConvention.ACT_360,
        DayCountConvention.ACT_365F,
        DayCountConvention.ACT_ACT_ISDA,
    ],
)
def test_clean_plus_accrued_equals_dirty(
    freq: CouponFrequency, day_count: DayCountConvention
) -> None:
    bond = _sample_corporate_bond(
        freq=freq,
        day_count=day_count,
        coupon_rate=Decimal("0") if freq == CouponFrequency.ZERO_COUPON else Decimal("0.0725"),
    )
    settlement = date(2025, 4, 10)
    res = price_bond(bond, settlement, ytm=Decimal("0.068"))
    assert abs((res.clean_price + res.accrued_interest) - res.dirty_price) < TOL


@pytest.mark.parametrize(
    "freq",
    [
        CouponFrequency.ANNUAL,
        CouponFrequency.SEMI_ANNUAL,
        CouponFrequency.QUARTERLY,
        CouponFrequency.MONTHLY,
    ],
)
def test_par_bond_parity_on_coupon_date(freq: CouponFrequency) -> None:
    coupon = Decimal("0.08")
    bond = _sample_corporate_bond(freq=freq, coupon_rate=coupon)
    # On issue_date (exact coupon boundary), accrued = 0 and clean_price == face_value
    res = price_bond(bond, settlement_date=bond.issue_date, ytm=coupon)
    assert res.accrued_interest == Decimal("0")
    assert abs(res.clean_price - bond.face_value) < TOL
    assert abs(res.pv_per_100 - Decimal("100")) < TOL


@pytest.mark.parametrize(
    "ytm",
    [
        Decimal("-0.015"),
        Decimal("0.0"),
        Decimal("0.045"),
        Decimal("0.08"),
        Decimal("0.25"),
        Decimal("0.55"),
    ],
)
def test_ytm_round_trip_parity(ytm: Decimal) -> None:
    bond = _sample_corporate_bond()
    settlement = date(2025, 8, 20)
    priced = price_bond(bond, settlement, ytm=ytm)
    recovered_ytm = solve_ytm(bond, settlement, priced.clean_price, is_clean=True)
    repriced = price_bond(bond, settlement, ytm=recovered_ytm)
    assert abs(recovered_ytm - ytm) < Decimal("1e-11")
    assert abs(repriced.clean_price - priced.clean_price) < TOL


def test_zero_coupon_bond_pricing_and_ytm_round_trip() -> None:
    zcb = _sample_corporate_bond(
        freq=CouponFrequency.ZERO_COUPON,
        day_count=DayCountConvention.ACT_ACT_ISDA,
        coupon_rate=Decimal("0"),
    )
    settlement = date(2025, 1, 15)
    ytm = Decimal("0.06")
    res = price_bond(zcb, settlement, ytm=ytm)
    assert res.accrued_interest == Decimal("0")
    assert res.clean_price == res.dirty_price
    recovered = solve_ytm(zcb, settlement, res.clean_price, is_clean=True)
    assert abs(recovered - ytm) < Decimal("1e-12")


def test_strict_price_yield_monotonicity_and_risk_metrics() -> None:
    bond = _sample_corporate_bond()
    settlement = date(2025, 5, 1)
    yields = [Decimal("-0.03"), Decimal("0.0"), Decimal("0.03"), Decimal("0.07"), Decimal("0.15"), Decimal("0.40")]
    results = [price_bond(bond, settlement, y) for y in yields]

    for i in range(len(results) - 1):
        assert results[i].dirty_price > results[i + 1].dirty_price
        assert results[i].clean_price > results[i + 1].clean_price

    for r in results:
        assert r.macaulay_duration > Decimal("0")
        assert r.modified_duration > Decimal("0")
        assert r.convexity > Decimal("0")


def test_stub_period_schedule_short_and_long_front() -> None:
    # Issue 2024-03-01, Maturity 2026-01-15, Semi-Annual -> Jul 15, Jan 15 -> front stub [2024-03-01, 2024-07-15]
    bond = BondSpec(
        bond_id="STUB-2026",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        issue_date=date(2024, 3, 1),
        maturity_date=date(2026, 1, 15),
        frequency=CouponFrequency.SEMI_ANNUAL,
        day_count=DayCountConvention.ACT_ACT_ISDA,
    )
    short_sched = generate_schedule(bond, long_front_stub=False)
    assert len(short_sched) == 4
    assert short_sched[0].is_stub is True
    assert short_sched[0].accrual_start == date(2024, 3, 1)
    assert short_sched[0].accrual_end == date(2024, 7, 15)

    long_sched = generate_schedule(bond, long_front_stub=True)
    assert len(long_sched) == 3
    assert long_sched[0].is_stub is True
    assert long_sched[0].accrual_start == date(2024, 3, 1)
    assert long_sched[0].accrual_end == date(2025, 1, 15)

    # Price inside stub period and verify round-trip YTM
    settlement = date(2024, 5, 10)
    res = price_bond(bond, settlement, ytm=Decimal("0.07"))
    assert abs((res.clean_price + res.accrued_interest) - res.dirty_price) < TOL
    recovered = solve_ytm(bond, settlement, res.clean_price, is_clean=True)
    assert abs(recovered - Decimal("0.07")) < Decimal("1e-11")


def test_external_reference_parity_bloomberg_style() -> None:
    """Verify exact closed-form DCF parity for a standard corporate bond:
    Face=100, Coupon=6.5%, Semi-Annual, 30/360 US, Settlement=2025-05-15,
    Maturity=2030-11-15 (11 periods), YTM=5.25%.
    """
    bond = BondSpec(
        bond_id="REF-2030",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.065"),
        issue_date=date(2020, 11, 15),
        maturity_date=date(2030, 11, 15),
        frequency=CouponFrequency.SEMI_ANNUAL,
        day_count=DayCountConvention.THIRTY_360_US,
    )
    settlement = date(2025, 5, 15)
    ytm = Decimal("0.0525")
    res = price_bond(bond, settlement, ytm=ytm)

    # Closed-form textbook values for N=11, c/2=0.0325, y/2=0.02625, F=100:
    # PV = 3.25 * (1 - 1.02625^-11) / 0.02625 + 100 * 1.02625^-11 = 105.905895...
    c_semi = Decimal("3.25")
    r_semi = Decimal("0.02625")
    one_plus_r = Decimal("1") + r_semi
    expected_pv = c_semi * (Decimal("1") - one_plus_r ** (-11)) / r_semi + Decimal("100") * (
        one_plus_r ** (-11)
    )
    expected_mac_dur = (
        sum(
            (Decimal(k) / Decimal("2")) * (c_semi + (Decimal("100") if k == 11 else Decimal("0"))) * (one_plus_r ** (-k))
            for k in range(1, 12)
        )
        / expected_pv
    )
    expected_mod_dur = expected_mac_dur / one_plus_r

    assert res.accrued_interest == Decimal("0")
    assert abs(res.dirty_price - expected_pv) < Decimal("1e-10")
    assert abs(res.clean_price - expected_pv) < Decimal("1e-10")
    assert abs(res.modified_duration - expected_mod_dur) < Decimal("1e-10")
    assert abs(solve_ytm(bond, settlement, res.clean_price, is_clean=True) - ytm) < Decimal("1e-12")

    # Off-coupon settlement (2025-07-15: 60/180 = 1/3 period accrued)
    off_settlement = date(2025, 7, 15)
    off_res = price_bond(bond, off_settlement, ytm=ytm)
    expected_accrued = Decimal("3.25") / Decimal("3")
    expected_dirty_off = expected_pv * (one_plus_r ** (Decimal("1") / Decimal("3")))
    assert abs(off_res.accrued_interest - expected_accrued) < Decimal("1e-10")
    assert abs(off_res.dirty_price - expected_dirty_off) < Decimal("1e-10")
    assert abs(off_res.clean_price - (expected_dirty_off - expected_accrued)) < Decimal("1e-10")


def test_end_of_month_roll_integrity() -> None:
    """Semi-annual bond maturing on leap day 2028-02-29 must snap to Aug 31 and Feb 28/29."""
    bond = BondSpec(
        bond_id="EOM-2028",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        issue_date=date(2025, 8, 31),
        maturity_date=date(2028, 2, 29),
        frequency=CouponFrequency.SEMI_ANNUAL,
        day_count=DayCountConvention.THIRTY_360_US,
    )
    sched = generate_schedule(bond)
    expected_ends = [
        date(2026, 2, 28),
        date(2026, 8, 31),
        date(2027, 2, 28),
        date(2027, 8, 31),
        date(2028, 2, 29),
    ]
    assert [cf.accrual_end for cf in sched] == expected_ends
    assert all(not cf.is_stub for cf in sched)


def test_near_maturity_and_coupon_date_boundaries() -> None:
    from datetime import timedelta

    bond = _sample_corporate_bond()
    sched = generate_schedule(bond)

    # Accrued interest is strictly 0 on every coupon accrual boundary
    for cf in sched:
        res_on_date = price_bond(bond, settlement_date=cf.accrual_start, ytm=Decimal("0.06"))
        assert res_on_date.accrued_interest == Decimal("0")

    # 1 day before maturity: pricing and YTM round-trip remain exact
    near_mat = bond.maturity_date - timedelta(days=1)
    res_near = price_bond(bond, settlement_date=near_mat, ytm=Decimal("0.08"))
    assert res_near.dirty_price > Decimal("0")
    recovered = solve_ytm(bond, near_mat, res_near.clean_price, is_clean=True)
    assert abs(recovered - Decimal("0.08")) < Decimal("1e-10")


def test_no_float_leakage_in_outputs() -> None:
    bond = _sample_corporate_bond()
    sched = generate_schedule(bond)
    res = price_bond(bond, date(2025, 4, 10), ytm=Decimal("0.065"))

    for cf in sched:
        for val in (cf.coupon_amount, cf.principal_amount, cf.total_amount, cf.period_fraction):
            assert isinstance(val, Decimal)
            assert not isinstance(val, float)

    for val in (
        res.ytm,
        res.clean_price,
        res.accrued_interest,
        res.dirty_price,
        res.macaulay_duration,
        res.modified_duration,
        res.convexity,
        res.pv_per_100,
    ):
        assert isinstance(val, Decimal)
        assert not isinstance(val, float)


def test_dv01_matches_finite_difference_bump() -> None:
    """Analytical DV01 must closely match a 1bp central finite-difference price bump."""
    bond = BondSpec(
        bond_id="DV01-TEST",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        issue_date=date(2023, 6, 15),
        maturity_date=date(2030, 6, 15),
        frequency=CouponFrequency.SEMI_ANNUAL,
        day_count=DayCountConvention.THIRTY_E_360,
    )
    settlement = date(2025, 9, 15)
    ytm = Decimal("0.055")
    bp = Decimal("0.0001")

    res = price_bond(bond, settlement, ytm)
    up = price_bond(bond, settlement, ytm + bp)
    down = price_bond(bond, settlement, ytm - bp)
    fd_dv01 = (down.dirty_price - up.dirty_price) / Decimal("2")

    assert isinstance(res.dv01, Decimal)
    assert abs(res.dv01 - fd_dv01) < Decimal("1e-4")
