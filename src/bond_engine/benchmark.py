"""High-throughput 50,000-bond Decimal DCF benchmark with latency percentiles."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import numpy as np

from bond_engine.models import (
    BondSpec,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)
from bond_engine.pricer import (
    _compounding_frequency,
    _evaluate_dcf,
    _future_flows_and_periods,
    compute_accrued_interest,
)
from bond_engine.schedule import generate_schedule


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    """Throughput and latency summary for batch bond valuation."""

    total_bonds: int
    elapsed_seconds: float
    bonds_per_sec: float
    p50_us: float
    p95_us: float
    p99_us: float


def _build_template_pool(settlement_date: date) -> list[tuple]:
    """Build a diverse pool of pre-scheduled bond templates across conventions."""
    frequencies = [
        CouponFrequency.ANNUAL,
        CouponFrequency.SEMI_ANNUAL,
        CouponFrequency.QUARTERLY,
        CouponFrequency.MONTHLY,
        CouponFrequency.ZERO_COUPON,
    ]
    day_counts = [
        DayCountConvention.THIRTY_360_US,
        DayCountConvention.ACT_360,
        DayCountConvention.ACT_365F,
        DayCountConvention.ACT_ACT_ISDA,
    ]

    templates = []
    idx = 0
    for freq in frequencies:
        for dc in day_counts:
            coupon = Decimal("0") if freq == CouponFrequency.ZERO_COUPON else Decimal("0.0625")
            bond = BondSpec(
                bond_id=f"TPL-{idx:03d}",
                face_value=Decimal("1000"),
                coupon_rate=coupon,
                issue_date=date(2023, 3, 15),
                maturity_date=date(2028, 3, 15),
                frequency=freq,
                day_count=dc,
                business_day_convention=BusinessDayConvention.MODIFIED_FOLLOWING,
            )
            sched = generate_schedule(bond)
            future_flows, periods, _ = _future_flows_and_periods(bond, settlement_date, sched)
            m = _compounding_frequency(bond)
            accrued = compute_accrued_interest(bond, settlement_date, sched)
            templates.append((future_flows, periods, m, accrued))
            idx += 1
    return templates


def run_throughput_benchmark(num_bonds: int = 50_000) -> BenchmarkReport:
    """Price `num_bonds` bonds using 28-digit Decimal DCF and report latency percentiles."""
    if num_bonds <= 0:
        raise ValueError("num_bonds must be positive")

    settlement_date = date(2025, 6, 16)
    templates = _build_template_pool(settlement_date)
    n_tpl = len(templates)

    yield_grid = [
        Decimal("0.025") + Decimal(i) * Decimal("0.001") for i in range(100)
    ]
    n_y = len(yield_grid)

    latencies_ns = np.empty(num_bonds, dtype=np.int64)
    perf_ns = time.perf_counter_ns

    t_start = perf_ns()
    for i in range(num_bonds):
        future_flows, periods, m, accrued = templates[i % n_tpl]
        ytm = yield_grid[i % n_y]
        t0 = perf_ns()
        dirty, _, _, _ = _evaluate_dcf(future_flows, periods, m, ytm)
        _ = dirty - accrued
        latencies_ns[i] = perf_ns() - t0
    elapsed_s = (perf_ns() - t_start) / 1e9

    latencies_us = latencies_ns / 1000.0
    p50, p95, p99 = np.percentile(latencies_us, [50.0, 95.0, 99.0])

    return BenchmarkReport(
        total_bonds=num_bonds,
        elapsed_seconds=elapsed_s,
        bonds_per_sec=num_bonds / elapsed_s if elapsed_s > 0 else 0.0,
        p50_us=float(p50),
        p95_us=float(p95),
        p99_us=float(p99),
    )
