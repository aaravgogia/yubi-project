# Deterministic Fixed-Income Pricing & Market-Clearing Engine

A 28-digit `decimal.Decimal` fixed-income valuation, 3rd-order Halley YTM solver, and institutional demand-elasticity engine with zero external API dependencies.

## System Architecture

```text
  [CLI & Batch Benchmark: bond_engine.main / bond_engine.benchmark]
                 |                                |
                 v                                v
  [Day-Count & Schedule Builder]         [Demand Elasticity Module]
   - 30/360 US, 30E/360, ACT/360          - Linear Demand Curve
   - ACT/365F, ACT/ACT ISDA               - Isoelastic & Order-Book
   - Following / Preceding Rolls          - Point & Arc Elasticity
   - Short & Long Front Stubs             - Clearing (P*, YTM*)
                 |                                |
                 +---------------+----------------+
                                 v
                  [DCF Valuation & Halley YTM]
                   - Discount-Factor Recurrence
                   - Clean/Dirty Price, Accrued, DV01
                   - 3rd-Order Halley + Bisection YTM
```

## Key Components

- **Day-Count & Business-Day Rules (`conventions.py`, `schedule.py`)**: Exact `Decimal` year fractions (`30/360 US`, `30E/360`, `ACT/360`, `ACT/365F`, `ACT/ACT ISDA`) and `UNADJUSTED`, `FOLLOWING`, `MODIFIED_FOLLOWING`, `PRECEDING`, `MODIFIED_PRECEDING` rolls.
- **DCF Pricer & Halley YTM Solver (`pricer.py`)**: Uses a discount-factor recurrence $df_i = df_{i-1} / (1 + y/m)$ to avoid $N-1$ `pow()` calls, computes `DV01`, duration, and convexity, and solves YTM via 3rd-order Halley's method (using both $P'$ and $P''$) with a pure-`Decimal` bisection fallback.
- **Demand Elasticity (`elasticity.py`)**: Supports `LinearDemandCurve`, `ConstantElasticityDemandCurve`, and `PiecewiseOrderBookCurve` to compute point/arc elasticity, yield-spread sensitivity, and clearing $(P^*, y^*)$.

## Execution

Run tests, sample portfolio valuation, elasticity scenarios, and the 50,000-bond benchmark:

```bash
make run
```

Or run in Docker:

```bash
docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
```
