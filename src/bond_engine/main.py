"""CLI entrypoint for sample portfolio valuation, demand elasticity, and benchmark."""

from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal

from bond_engine.benchmark import run_throughput_benchmark
from bond_engine.elasticity import (
    LinearDemandCurve,
    OrderBookLevel,
    PiecewiseOrderBookCurve,
    analyze_demand_elasticity,
)
from bond_engine.models import (
    BondSpec,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)
from bond_engine.pricer import price_bond, solve_ytm


def run_sample_portfolio() -> None:
    """Evaluate a diverse sample portfolio and demand elasticity scenarios."""
    settlement = date(2025, 11, 3)
    portfolio: list[tuple[str, BondSpec, Decimal]] = [
        (
            "Municipal GO (Semi-Annual, 30/360 US)",
            BondSpec(
                bond_id="MUNI-GO-2032",
                face_value=Decimal("1000"),
                coupon_rate=Decimal("0.048"),
                issue_date=date(2024, 4, 1),
                maturity_date=date(2032, 4, 1),
                frequency=CouponFrequency.SEMI_ANNUAL,
                day_count=DayCountConvention.THIRTY_360_US,
                business_day_convention=BusinessDayConvention.MODIFIED_FOLLOWING,
            ),
            Decimal("0.0435"),
        ),
        (
            "Corporate Zero-Coupon (ACT/ACT ISDA)",
            BondSpec(
                bond_id="CORP-ZCB-2031",
                face_value=Decimal("1000"),
                coupon_rate=Decimal("0"),
                issue_date=date(2024, 6, 15),
                maturity_date=date(2031, 6, 15),
                frequency=CouponFrequency.ZERO_COUPON,
                day_count=DayCountConvention.ACT_ACT_ISDA,
            ),
            Decimal("0.0560"),
        ),
        (
            "Treasury Front-Stub (Quarterly, ACT/365F)",
            BondSpec(
                bond_id="TREAS-QTR-2027",
                face_value=Decimal("1000"),
                coupon_rate=Decimal("0.0525"),
                issue_date=date(2024, 8, 10),
                maturity_date=date(2027, 12, 15),
                frequency=CouponFrequency.QUARTERLY,
                day_count=DayCountConvention.ACT_365F,
                business_day_convention=BusinessDayConvention.FOLLOWING,
            ),
            Decimal("0.0490"),
        ),
        (
            "Distressed High-Yield (Annual, 30E/360)",
            BondSpec(
                bond_id="DIST-HY-2029",
                face_value=Decimal("1000"),
                coupon_rate=Decimal("0.0875"),
                issue_date=date(2023, 9, 15),
                maturity_date=date(2029, 9, 15),
                frequency=CouponFrequency.ANNUAL,
                day_count=DayCountConvention.THIRTY_E_360,
            ),
            Decimal("0.2400"),
        ),
    ]

    print("=== Yubi High-Precision Bond Pricing Engine ===")
    print(f"Settlement Date: {settlement.isoformat()}\n")
    print(
        f"{'Bond ID':<15} {'Clean':>10} {'Accrued':>9} {'Dirty':>10} "
        f"{'ModDur':>8} {'DV01':>8} {'YTM Err':>11}"
    )
    print("-" * 78)

    for _, bond, ytm in portfolio:
        res = price_bond(bond, settlement, ytm)
        ytm_rt = solve_ytm(bond, settlement, res.clean_price, is_clean=True)
        ytm_err = abs(ytm_rt - ytm)
        print(
            f"{bond.bond_id:<15} {res.clean_price:>10.4f} {res.accrued_interest:>9.4f} "
            f"{res.dirty_price:>10.4f} {res.modified_duration:>8.4f} "
            f"{res.dv01:>8.4f} {ytm_err:>11.2e}"
        )

    # Demand Elasticity Scenarios on Municipal GO Bond
    ig_bond, ig_ytm = portfolio[0][1], portfolio[0][2]
    ig_res = price_bond(ig_bond, settlement, ig_ytm)
    lin_curve = LinearDemandCurve(
        reference_price=ig_res.clean_price,
        reference_demand=Decimal("600000"),
        slope_magnitude=Decimal("1200"),
    )
    lin_metrics = analyze_demand_elasticity(
        ig_bond,
        settlement,
        ig_ytm,
        lin_curve,
        price_shock_pct=Decimal("0.01"),
        supply_shock_qty=Decimal("640000"),
    )

    book_curve = PiecewiseOrderBookCurve(
        [
            OrderBookLevel(Decimal("1060"), Decimal("150000")),
            OrderBookLevel(Decimal("1040"), Decimal("200000")),
            OrderBookLevel(Decimal("1020"), Decimal("250000")),
            OrderBookLevel(Decimal("995"), Decimal("300000")),
        ]
    )
    book_metrics = analyze_demand_elasticity(
        ig_bond,
        settlement,
        ig_ytm,
        book_curve,
        price_shock_pct=Decimal("-0.01"),
        supply_shock_qty=Decimal("450000"),
    )

    print("\n=== Institutional Demand Elasticity Scenarios ===")
    print(
        f"[Linear Demand]    Base P={lin_metrics.base_price:.4f} | "
        f"Point El={lin_metrics.point_elasticity:.4f} | "
        f"Arc El={lin_metrics.arc_elasticity:.4f} | "
        f"Clearing P*={lin_metrics.clearing_price:.4f} (YTM*={lin_metrics.clearing_yield:.4%})"
    )
    print(
        f"[Order-Book Depth] Base P={book_metrics.base_price:.4f} | "
        f"Point El={book_metrics.point_elasticity:.4f} | "
        f"Arc El={book_metrics.arc_elasticity:.4f} | "
        f"Clearing P*={book_metrics.clearing_price:.4f} (YTM*={book_metrics.clearing_yield:.4%})"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Yubi High-Precision Bond Pricing & Elasticity Engine"
    )
    parser.add_argument(
        "--bonds",
        type=int,
        default=50_000,
        help="Number of bond valuations for the throughput benchmark (default: 50000)",
    )
    parser.add_argument(
        "--skip-benchmark",
        action="store_true",
        help="Skip the throughput benchmark and run portfolio valuation only",
    )
    args = parser.parse_args(argv)

    run_sample_portfolio()

    if not args.skip_benchmark:
        report = run_throughput_benchmark(num_bonds=args.bonds)
        print("\n=== Throughput Benchmark ===")
        print(
            f"Evaluated {report.total_bonds:,} bonds in {report.elapsed_seconds:.3f}s "
            f"({report.bonds_per_sec:,.0f} bonds/sec)"
        )
        print(
            f"Latency (us): p50={report.p50_us:.2f} | "
            f"p95={report.p95_us:.2f} | p99={report.p99_us:.2f}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
