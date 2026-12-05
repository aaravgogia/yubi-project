"""Deterministic DCF bond pricer, risk sensitivities, and hybrid YTM solver."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

from bond_engine.conventions import DECIMAL_PRECISION, day_count_fraction
from bond_engine.models import BondSpec, CashFlow, CouponFrequency, PricingResult
from bond_engine.schedule import generate_schedule

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_DEFAULT_TOL = Decimal("1e-14")


def _compounding_frequency(bond: BondSpec) -> int:
    if bond.frequency == CouponFrequency.ZERO_COUPON:
        return 2
    return bond.frequency.value


def compute_accrued_interest(
    bond: BondSpec,
    settlement_date: date,
    schedule: list[CashFlow] | None = None,
) -> Decimal:
    """Compute exact accrued interest as of `settlement_date`."""
    if (
        bond.frequency == CouponFrequency.ZERO_COUPON
        or settlement_date <= bond.issue_date
        or settlement_date >= bond.maturity_date
    ):
        return _ZERO

    flows = schedule if schedule is not None else generate_schedule(bond)
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        for cf in flows:
            if cf.accrual_start <= settlement_date < cf.accrual_end:
                accrued_frac = day_count_fraction(
                    cf.accrual_start, settlement_date, bond.day_count
                )
                period_frac = day_count_fraction(
                    cf.accrual_start, cf.accrual_end, bond.day_count
                )
                if period_frac == _ZERO:
                    return _ZERO
                return cf.coupon_amount * (accrued_frac / period_frac)
    return _ZERO


def _future_flows_and_periods(
    bond: BondSpec,
    settlement_date: date,
    schedule: list[CashFlow],
) -> tuple[list[CashFlow], list[Decimal], int]:
    """Return future cash flows and their discounted time in compounding periods."""
    if settlement_date >= bond.maturity_date:
        raise ValueError(
            f"settlement_date ({settlement_date}) must precede maturity_date ({bond.maturity_date})"
        )

    m = _compounding_frequency(bond)
    future_flows = [cf for cf in schedule if cf.accrual_end > settlement_date]
    if not future_flows:
        raise ValueError("No future cash flows remaining after settlement_date")

    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        if bond.frequency == CouponFrequency.ZERO_COUPON:
            t0 = day_count_fraction(settlement_date, bond.maturity_date, bond.day_count) * Decimal(m)
            return future_flows, [t0], m

        cf0 = future_flows[0]
        if settlement_date >= cf0.accrual_start:
            rem_frac = day_count_fraction(settlement_date, cf0.accrual_end, bond.day_count)
            full_frac = day_count_fraction(cf0.accrual_start, cf0.accrual_end, bond.day_count)
            if cf0.is_stub:
                t0 = rem_frac * Decimal(m)
            else:
                t0 = rem_frac / full_frac
        else:
            t0 = day_count_fraction(settlement_date, cf0.accrual_end, bond.day_count) * Decimal(m)

        periods = [t0 + Decimal(i) for i in range(len(future_flows))]
        return future_flows, periods, m


def _evaluate_dcf(
    future_flows: list[CashFlow],
    periods: list[Decimal],
    m: int,
    ytm: Decimal,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Evaluate dirty price, Macaulay duration, modified duration, and convexity."""
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        m_dec = Decimal(m)
        base = _ONE + ytm / m_dec
        if base <= _ZERO:
            raise ValueError(f"Yield {ytm} implies non-positive compounding factor {base}")

        dirty_price = _ZERO
        weighted_time = _ZERO
        conv_sum = _ZERO

        # Discount factor recurrence: df_i = df_{i-1} / base avoids N-1 transcendental pow() calls.
        df = base ** (-periods[0])
        step_df = _ONE / base

        for idx, (cf, t) in enumerate(zip(future_flows, periods)):
            if idx > 0:
                df = df * step_df
            pv = cf.total_amount * df
            dirty_price += pv
            weighted_time += (t / m_dec) * pv
            conv_sum += (t * (t + _ONE) / (m_dec * m_dec)) * pv

        macaulay_dur = weighted_time / dirty_price
        modified_dur = macaulay_dur / base
        convexity = conv_sum / (dirty_price * base * base)
        return dirty_price, macaulay_dur, modified_dur, convexity


def price_bond(
    bond: BondSpec,
    settlement_date: date,
    ytm: Decimal,
    holidays: frozenset[date] | None = None,
    long_front_stub: bool = False,
) -> PricingResult:
    """Price a bond deterministically given an annualized YTM."""
    schedule = generate_schedule(bond, holidays=holidays, long_front_stub=long_front_stub)
    future_flows, periods, m = _future_flows_and_periods(bond, settlement_date, schedule)

    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        accrued = compute_accrued_interest(bond, settlement_date, schedule)
        dirty, mac_dur, mod_dur, conv = _evaluate_dcf(future_flows, periods, m, ytm)
        clean = dirty - accrued
        dv01 = dirty * mod_dur * Decimal("0.0001")
        pv_per_100 = (clean / bond.face_value) * _HUNDRED

        return PricingResult(
            bond_id=bond.bond_id,
            settlement_date=settlement_date,
            ytm=ytm,
            clean_price=clean,
            accrued_interest=accrued,
            dirty_price=dirty,
            macaulay_duration=mac_dur,
            modified_duration=mod_dur,
            convexity=conv,
            dv01=dv01,
            pv_per_100=pv_per_100,
        )


def _bisect_decimal(
    fn,
    a: Decimal,
    b: Decimal,
    tol: Decimal,
    max_iter: int = 120,
) -> Decimal:
    """Pure-Decimal bisection root-finding method on bracket [a, b]."""
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        fa = fn(a)
        fb = fn(b)
        if fa == _ZERO:
            return a
        if fb == _ZERO:
            return b
        if fa * fb > _ZERO:
            raise ValueError("Root is not bracketed in [a, b]")

        lo, hi = a, b
        flo = fa
        for _ in range(max_iter):
            mid = (lo + hi) / Decimal("2")
            fmid = fn(mid)
            if abs(fmid) <= tol or (hi - lo) / Decimal("2") <= tol:
                return mid
            if flo * fmid <= _ZERO:
                hi = mid
            else:
                lo, flo = mid, fmid
        return (lo + hi) / Decimal("2")


def solve_ytm(
    bond: BondSpec,
    settlement_date: date,
    target_price: Decimal,
    is_clean: bool = True,
    holidays: frozenset[date] | None = None,
    long_front_stub: bool = False,
    tol: Decimal = _DEFAULT_TOL,
    max_halley_iter: int = 25,
) -> Decimal:
    """Solve for annualized YTM using 3rd-order Halley's method with bisection fallback."""
    if target_price <= _ZERO:
        raise ValueError(f"target_price must be positive, got {target_price}")

    schedule = generate_schedule(bond, holidays=holidays, long_front_stub=long_front_stub)
    future_flows, periods, m = _future_flows_and_periods(bond, settlement_date, schedule)

    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        accrued = compute_accrued_interest(bond, settlement_date, schedule)
        target_dirty = target_price + accrued if is_clean else target_price
        if target_dirty <= _ZERO:
            raise ValueError(f"Target dirty price must be positive, got {target_dirty}")

        lo = -Decimal(m) + Decimal("0.0001")
        hi = Decimal("2.0")

        def objective(y: Decimal) -> Decimal:
            dirty, _, _, _ = _evaluate_dcf(future_flows, periods, m, y)
            return dirty - target_dirty

        # Expand upper bracket if needed for extreme distressed deep-discount bonds.
        while objective(hi) > _ZERO and hi < Decimal("100.0"):
            hi *= Decimal("2")

        # Initial guess clamped inside (lo, hi).
        y = bond.coupon_rate if lo < bond.coupon_rate < hi else (lo + hi) / Decimal("2")

        for _ in range(max_halley_iter):
            dirty, _, mod_dur, conv = _evaluate_dcf(future_flows, periods, m, y)
            diff = dirty - target_dirty
            if abs(diff) <= tol:
                return y

            deriv1 = -dirty * mod_dur
            deriv2 = dirty * conv
            denom = Decimal("2") * deriv1 * deriv1 - diff * deriv2
            if deriv1 == _ZERO or denom == _ZERO:
                break

            y_next = y - (Decimal("2") * diff * deriv1) / denom
            if y_next <= lo or y_next >= hi:
                break

            if diff > _ZERO:
                lo = max(lo, y)
            else:
                hi = min(hi, y)

            if abs(y_next - y) <= tol:
                if abs(objective(y_next)) <= tol:
                    return y_next
            y = y_next

        # Guaranteed convergence fallback via pure-Decimal bisection.
        return _bisect_decimal(objective, lo, hi, tol=tol)
