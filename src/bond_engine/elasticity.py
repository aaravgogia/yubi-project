"""Institutional debt demand curves, price elasticity, and clearing equilibrium."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Protocol

from bond_engine.conventions import DECIMAL_PRECISION
from bond_engine.models import BondSpec, ElasticityMetrics
from bond_engine.pricer import price_bond, solve_ytm

_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
_EPS = Decimal("1e-8")


class DemandCurve(Protocol):
    """Protocol for institutional bond demand curves."""

    def demand_at_price(self, price: Decimal) -> Decimal:
        """Return quantity demanded at `price`."""

    def point_elasticity(self, price: Decimal) -> Decimal:
        """Return point price elasticity of demand (dQ/dP) * (P/Q)."""

    def clearing_price(self, supply: Decimal) -> Decimal:
        """Return market-clearing price P* such that Q(P*) == supply."""


@dataclass(frozen=True, slots=True)
class ConstantElasticityDemandCurve:
    """Isoelastic institutional demand curve: Q(P) = Q0 * (P / P0)^(-epsilon)."""

    reference_price: Decimal
    reference_demand: Decimal
    elasticity_magnitude: Decimal

    def __post_init__(self) -> None:
        if self.reference_price <= _ZERO:
            raise ValueError("reference_price must be positive")
        if self.reference_demand <= _ZERO:
            raise ValueError("reference_demand must be positive")
        if self.elasticity_magnitude <= _ZERO:
            raise ValueError("elasticity_magnitude must be positive")

    def demand_at_price(self, price: Decimal) -> Decimal:
        if price <= _ZERO:
            raise ValueError(f"price must be positive, got {price}")
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            ratio = price / self.reference_price
            return self.reference_demand * (ratio ** (-self.elasticity_magnitude))

    def point_elasticity(self, price: Decimal) -> Decimal:
        if price <= _ZERO:
            raise ValueError(f"price must be positive, got {price}")
        return -self.elasticity_magnitude

    def clearing_price(self, supply: Decimal) -> Decimal:
        if supply <= _ZERO:
            raise ValueError(f"supply must be positive, got {supply}")
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            inv_eps = -_ONE / self.elasticity_magnitude
            return self.reference_price * ((supply / self.reference_demand) ** inv_eps)


@dataclass(frozen=True, slots=True)
class LinearDemandCurve:
    """Linear institutional demand curve: Q(P) = Q0 - slope * (P - P0)."""

    reference_price: Decimal
    reference_demand: Decimal
    slope_magnitude: Decimal

    def __post_init__(self) -> None:
        if self.reference_price <= _ZERO:
            raise ValueError("reference_price must be positive")
        if self.reference_demand <= _ZERO:
            raise ValueError("reference_demand must be positive")
        if self.slope_magnitude <= _ZERO:
            raise ValueError("slope_magnitude must be positive")

    def demand_at_price(self, price: Decimal) -> Decimal:
        if price <= _ZERO:
            raise ValueError(f"price must be positive, got {price}")
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            q = self.reference_demand - self.slope_magnitude * (price - self.reference_price)
            if q <= _ZERO:
                raise ValueError(f"Price {price} exceeds linear demand choke price")
            return q

    def point_elasticity(self, price: Decimal) -> Decimal:
        q = self.demand_at_price(price)
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            return -self.slope_magnitude * (price / q)

    def clearing_price(self, supply: Decimal) -> Decimal:
        if supply <= _ZERO:
            raise ValueError(f"supply must be positive, got {supply}")
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            p_star = self.reference_price + (self.reference_demand - supply) / self.slope_magnitude
            if p_star <= _ZERO:
                raise ValueError(f"Supply {supply} implies non-positive clearing price")
            return p_star


@dataclass(frozen=True, slots=True)
class OrderBookLevel:
    """Single institutional limit-order bid level (price, quantity)."""

    limit_price: Decimal
    quantity: Decimal

    def __post_init__(self) -> None:
        if self.limit_price <= _ZERO:
            raise ValueError("limit_price must be positive")
        if self.quantity <= _ZERO:
            raise ValueError("quantity must be positive")


class PiecewiseOrderBookCurve:
    """Piecewise-linear institutional order-book cumulative demand curve.

    Aggregates limit-order bids sorted descending by price so cumulative
    demand Q(P) is strictly decreasing across active price levels.
    """

    def __init__(self, levels: list[OrderBookLevel]) -> None:
        if len(levels) < 2:
            raise ValueError("PiecewiseOrderBookCurve requires at least 2 price levels")

        # Aggregate duplicate price levels and sort descending by price.
        aggregated: dict[Decimal, Decimal] = {}
        for lvl in levels:
            aggregated[lvl.limit_price] = aggregated.get(lvl.limit_price, _ZERO) + lvl.quantity

        sorted_prices = sorted(aggregated.keys(), reverse=True)
        if len(sorted_prices) < 2:
            raise ValueError("Order book must contain at least 2 distinct price levels")

        self._prices: list[Decimal] = sorted_prices
        self._cum_demands: list[Decimal] = []
        running = _ZERO
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            for p in sorted_prices:
                running += aggregated[p]
                self._cum_demands.append(running)

    @property
    def min_price(self) -> Decimal:
        return self._prices[-1]

    @property
    def max_price(self) -> Decimal:
        return self._prices[0]

    @property
    def min_demand(self) -> Decimal:
        return self._cum_demands[-1] if not self._cum_demands else self._cum_demands[0]

    @property
    def max_demand(self) -> Decimal:
        return self._cum_demands[-1]

    def _segment_for_price(self, price: Decimal) -> int:
        for i in range(len(self._prices) - 1):
            if price >= self._prices[i + 1]:
                return i
        return len(self._prices) - 2

    def demand_at_price(self, price: Decimal) -> Decimal:
        if price <= _ZERO:
            raise ValueError(f"price must be positive, got {price}")
        if price > self._prices[0]:
            # Above highest bid: extrapolate with top segment slope, floored at 0.
            idx = 0
        elif price < self._prices[-1]:
            idx = len(self._prices) - 2
        else:
            idx = self._segment_for_price(price)

        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            p_hi, p_lo = self._prices[idx], self._prices[idx + 1]
            q_lo_p_hi, q_hi_p_lo = self._cum_demands[idx], self._cum_demands[idx + 1]
            slope = (q_hi_p_lo - q_lo_p_hi) / (p_lo - p_hi)  # < 0
            demand = q_lo_p_hi + slope * (price - p_hi)
            if demand <= _ZERO:
                raise ValueError(f"Price {price} exceeds maximum willingness-to-pay")
            return demand

    def point_elasticity(self, price: Decimal) -> Decimal:
        if price <= _ZERO:
            raise ValueError(f"price must be positive, got {price}")
        idx = self._segment_for_price(price)
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            p_hi, p_lo = self._prices[idx], self._prices[idx + 1]
            q_lo_p_hi, q_hi_p_lo = self._cum_demands[idx], self._cum_demands[idx + 1]
            slope = (q_hi_p_lo - q_lo_p_hi) / (p_lo - p_hi)  # dQ/dP < 0
            q = self.demand_at_price(price)
            return slope * (price / q)

    def clearing_price(self, supply: Decimal) -> Decimal:
        if supply < self._cum_demands[0] or supply > self._cum_demands[-1]:
            raise ValueError(
                f"Supply {supply} outside order-book depth [{self._cum_demands[0]}, {self._cum_demands[-1]}]"
            )
        with localcontext() as ctx:
            ctx.prec = DECIMAL_PRECISION
            for i in range(len(self._cum_demands) - 1):
                q_start, q_end = self._cum_demands[i], self._cum_demands[i + 1]
                if q_start <= supply <= q_end:
                    p_hi, p_lo = self._prices[i], self._prices[i + 1]
                    frac = (supply - q_start) / (q_end - q_start)
                    return p_hi + frac * (p_lo - p_hi)
            return self._prices[-1]


def compute_arc_elasticity(
    p1: Decimal,
    q1: Decimal,
    p2: Decimal,
    q2: Decimal,
) -> Decimal:
    """Compute symmetric midpoint arc price elasticity of demand."""
    if p1 == p2:
        raise ValueError("p1 and p2 must differ to compute arc elasticity")
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        dq = q2 - q1
        dp = p2 - p1
        q_mid = (q1 + q2) / _TWO
        p_mid = (p1 + p2) / _TWO
        return (dq / q_mid) / (dp / p_mid)


def analyze_demand_elasticity(
    bond: BondSpec,
    settlement_date: date,
    base_ytm: Decimal,
    curve: DemandCurve,
    price_shock_pct: Decimal = Decimal("0.01"),
    supply_shock_qty: Decimal | None = None,
    holidays: frozenset[date] | None = None,
) -> ElasticityMetrics:
    """Compute point/arc elasticity, yield-spread sensitivity, and clearing price/yield."""
    if price_shock_pct == _ZERO:
        raise ValueError("price_shock_pct must be non-zero")

    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        base_res = price_bond(bond, settlement_date, base_ytm, holidays=holidays)
        base_price = base_res.clean_price
        shocked_price = base_price * (_ONE + price_shock_pct)
        shocked_yield = solve_ytm(
            bond, settlement_date, shocked_price, is_clean=True, holidays=holidays
        )

        base_demand = curve.demand_at_price(base_price)
        shocked_demand = curve.demand_at_price(shocked_price)

        point_el = curve.point_elasticity(base_price)
        arc_el = compute_arc_elasticity(base_price, base_demand, shocked_price, shocked_demand)

        dy = shocked_yield - base_ytm
        if dy == _ZERO:
            yield_sens = _ZERO
        else:
            pct_dq = (shocked_demand - base_demand) / base_demand
            yield_sens = pct_dq / dy

        if supply_shock_qty is not None:
            clearing_p = curve.clearing_price(supply_shock_qty)
            clearing_y = solve_ytm(
                bond, settlement_date, clearing_p, is_clean=True, holidays=holidays
            )
        else:
            clearing_p = base_price
            clearing_y = base_ytm

        return ElasticityMetrics(
            base_price=base_price,
            base_yield=base_ytm,
            base_demand=base_demand,
            shocked_price=shocked_price,
            shocked_yield=shocked_yield,
            shocked_demand=shocked_demand,
            point_elasticity=point_el,
            arc_elasticity=arc_el,
            yield_spread_sensitivity=yield_sens,
            clearing_price=clearing_p,
            clearing_yield=clearing_y,
        )
