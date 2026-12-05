**Submission Header:** Problem 1 - High-Precision Bond Pricing Engine

**Candidate Name:** Aarav Gogia 

**Institution & Roll Identifier:** Vellore Institute Of Technology, BHOPAL | 23BCE11282

**GitHub Repository Link:** https://github.com/aaravgogia/yubi-project

**Target Commit Hash:** 28d23abc69ae17481d2a7876edaed4576048fd24

---

## 1. Problem Definition
Institutional bond platforms require deterministic, auditable valuation across diverse term-sheet conventions—day-count fractions, coupon frequencies, business-day rolls, and front-stub periods—paired with fast YTM inversion and demand-elasticity modeling. IEEE-754 `float64` introduces cumulative rounding drift, while standard root-finders can stall on distressed or negative-yield bonds.

## 2. Solution Approach with usecase
**Workflow:**
1. Define an immutable `BondSpec` (notional, coupon, dates, frequency, day-count, business-day roll).
2. `schedule.py` constructs chronological `CashFlow` periods backward from maturity, handling EOM alignment and short/long front stubs.
3. `pricer.py` computes accrued interest, dirty/clean price, Macaulay/modified duration, convexity, `DV01`, and solves YTM.
4. `elasticity.py` evaluates institutional demand curves (linear or piecewise order-book) under price and supply shocks to find clearing $(P^*, y^*)$.

**Trade-off:** 28-digit `decimal.Decimal` was chosen over `float64` to guarantee exact accounting parity and zero float leakage at the cost of higher per-operation CPU overhead.

## 3. User Interface Design wherever applicable
The CLI (`python -m bond_engine.main` / `make run`) runs the `pytest` suite, prices a 4-bond portfolio (`MUNI-GO-2032`, `CORP-ZCB-2031`, `TREAS-QTR-2027`, `DIST-HY-2029`) with `DV01` and YTM error, prints linear and order-book elasticity scenarios, and executes a 50,000-bond benchmark.

## 4. System Architecture & Technical Approach
- **Models & Conventions (`models.py`, `conventions.py`):** Frozen dataclasses enforce input invariants. Exact `Decimal` day-count fractions (`30/360 US`, `30E/360`, `ACT/360`, `ACT/365F`, `ACT/ACT ISDA`) and `FOLLOWING`/`PRECEDING` rolls execute in a 28-digit `localcontext`.
- **DCF & Halley YTM Solver (`pricer.py`):** Dirty price $P(y) = \sum CF_i (1 + y/m)^{-t_i}$ uses $df_i = df_{i-1} / (1 + y/m)$ (one `pow()` per bond) and outputs analytical `DV01`. `solve_ytm` uses 3rd-order Halley's method—leveraging both $P'(y) = -P \cdot D_{\text{mod}}$ and $P''(y) = P \cdot C$—with a pure-`Decimal` bisection fallback on $[y_{\min}, y_{\max}]$.
- **Demand Elasticity (`elasticity.py`):** `LinearDemandCurve` and `PiecewiseOrderBookCurve` compute point elasticity, midpoint arc elasticity, yield-spread sensitivity, and clearing $(P^*, y^*)$.

## 5. Invariants, Concurrency & Edge Conditions
- **Invariants:** `Clean + Accrued == Dirty` (`< 10^-12`); par-bond parity; `Price(YTM(Price)) == Price` round-trip parity; strict monotonicity ($dP/dy < 0$); `DV01` finite-difference parity; zero float leakage (`isinstance(x, Decimal)`).
- **Edge Cases:** `settlement >= maturity`, negative yields, `0%` coupon, distressed yields, leap-day EOM rolls, `30E/360` clamping, `PRECEDING`/`MODIFIED_PRECEDING` rolls, front stubs, and out-of-depth order-book shocks.
- **Concurrency:** Stateless functions and frozen dataclasses ensure thread/process safety.

## 6. Empirical Benchmarks & Performance Metrics
- **Environment:** Python 3.12 (`python:3.12-slim` Docker / local), 28-digit `Decimal` context, `numpy==2.1.3` for latency percentiles.
- **Correctness:** Automated `pytest` suite verifies all financial invariants, convention rules, `DV01` parity, and `LinearDemandCurve` clearing.
- **Throughput:** Discount-factor recurrence avoids $N-1$ `Decimal.__pow__` calls, completing 50,000-bond valuation well within the 3-minute limit.

## 7. Trade-Off Analysis & Scalability Limits
- **Trade-offs:** Pure-Python `Decimal` provides audit-grade determinism without C-extension build friction, whereas `float64` arrays would be faster but violate exact accounting parity.
- **10x Scale Bottleneck & Remediation:** At 500,000+ bonds, single-threaded Python execution becomes CPU-bound. Remediation: shard batches across `multiprocessing` workers or compile the DCF loop in Cython/Rust `decimal128`.

## 8. AI Assistance Audit Log (Mandatory)
- **Tools Used:** Antigravity AI coding assistant for Halley YTM solver implementation, `LinearDemandCurve`, test generation, and documentation.
- **Bug Diagnosed & Fixed:** In `solve_ytm`, Halley's method divides by $2(P')^2 - f \cdot P''$; when `denom == 0` or the step overshoots `[lo, hi]` on extreme distressed yields, the solver must fall back cleanly to `_bisect_decimal`. Verified via `test_stress.py` across negative and distressed yield regimes.
