"""Verification: exact parity, then drift attribution.

Two tiers, because they answer different questions:

**Tier 1 — parity.** Feed Damodaran's own snapshot inputs into our engine. If the
answer differs, a *formula* is wrong. Ts are tight (1-2bp) because nothing external
is involved.

**Tier 2 — drift.** Run our live fetched inputs against his published case and
attribute the difference line by line: Rf, ERP, beta, Kd, tax. Here a difference is
*expected* - his case is from 2021 and five years of rates have moved - so the point
is to say where the difference comes from, not to minimise it.

The Zomato workbook is the reference because it is a real Indian valuation whose
inputs and outputs are both published, and because it is pre-profit, so the cost of
capital is isolated from terminal-value assumptions.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from equity_research.assumptions import RiskFree
from equity_research.india import india_capm, wacc

#: Damodaran's Zomato IPO cost-of-capital worksheet, read 2026-12-19.
#: ``ZomatoIPO.xlsx`` -> sheet "Cost of capital worksheet".
DAMODARAN_ZOMATO = {
    "risk_free": 0.0425,
    "beta_levered": 0.90609213839661695,
    "erp": 0.0664706883318639,
    "cost_of_equity": 0.10272856813131367,
    "pre_tax_cost_of_debt": 0.0596,
    "tax_rate": 0.30,
    "equity_weight": 0.9966661703997596,
    "debt_weight": 0.0033382960024040685,
    "wacc": 0.1025251759610092,
}

#: A cost-of-equity match within this many basis points counts as exact parity.
PARITY_TOLERANCE_BP = 2.0


@dataclass(frozen=True)
class ParityResult:
    """Our reproduction of a published valuation, and whether it matched."""

    cost_of_equity: float
    expected_cost_of_equity: float
    wacc: float
    expected_wacc: float
    tolerance_bp: float = PARITY_TOLERANCE_BP

    @property
    def cost_of_equity_error_bp(self) -> float:
        return (self.cost_of_equity - self.expected_cost_of_equity) * 1e4

    @property
    def wacc_error_bp(self) -> float:
        return (self.wacc - self.expected_wacc) * 1e4

    @property
    def matched(self) -> bool:
        return (
            abs(self.cost_of_equity_error_bp) <= self.tolerance_bp
            and abs(self.wacc_error_bp) <= self.tolerance_bp
        )

    def describe(self) -> str:
        verdict = "MATCH" if self.matched else "MISMATCH"
        return (
            f"{verdict}: Ke {self.cost_of_equity:.6%} vs {self.expected_cost_of_equity:.6%} "
            f"({self.cost_of_equity_error_bp:+.4f}bp), "
            f"WACC {self.wacc:.6%} vs {self.expected_wacc:.6%} "
            f"({self.wacc_error_bp:+.4f}bp), tolerance {self.tolerance_bp}bp"
        )


def parity_check(
    *,
    risk_free: RiskFree,
    beta: float,
    erp: float,
    pre_tax_cost_of_debt: float,
    tax_rate: float,
    equity_weight: float,
    debt_weight: float,
    expected_cost_of_equity: float,
    expected_wacc: float,
) -> ParityResult:
    """Run our formulas on supplied inputs and compare with the published result.

    No network, no live data: everything comes from the reference case, so a
    non-match is unambiguously a formula error.
    """
    cost_of_equity = india_capm(risk_free=risk_free, beta=beta, equity_risk_premium=erp)
    capital = wacc(
        cost_of_equity=cost_of_equity,
        cost_of_debt=pre_tax_cost_of_debt,
        equity_value=equity_weight,
        debt_value=debt_weight,
        tax_rate=tax_rate,
    )
    return ParityResult(
        cost_of_equity=cost_of_equity,
        expected_cost_of_equity=expected_cost_of_equity,
        wacc=capital,
        expected_wacc=expected_wacc,
    )


@dataclass(frozen=True)
class DriftLine:
    """One input's contribution to the difference between our result and a reference."""

    name: str
    ours: float
    reference: float

    @property
    def difference(self) -> float:
        return self.ours - self.reference

    def describe(self) -> str:
        return f"{self.name}: {self.ours:.4%} vs {self.reference:.4%} ({self.difference * 1e4:+.1f}bp)"


@dataclass(frozen=True)
class DriftReport:
    """Why our live cost of capital differs from a published one."""

    our_cost_of_equity: float
    reference_cost_of_equity: float
    inputs: list[DriftLine] = field(default_factory=list)

    @property
    def difference_bp(self) -> float:
        return (self.our_cost_of_equity - self.reference_cost_of_equity) * 1e4

    def attribute(self) -> list[DriftLine]:
        """Inputs sorted by how much they moved, largest first.

        Sorting matters: a reader wants the dominant cause, and a stale risk-free
        rate usually swamps everything else.
        """
        return sorted(self.inputs, key=lambda line: abs(line.difference), reverse=True)

    def describe(self) -> str:
        head = (
            f"our Ke {self.our_cost_of_equity:.3%} vs reference "
            f"{self.reference_cost_of_equity:.3%} ({self.difference_bp:+.0f}bp); "
            "inputs by movement:"
        )
        return "\n".join([head, *(f"  {line.describe()}" for line in self.attribute())])


def drift_report(
    *,
    our_cost_of_equity: float,
    reference: dict[str, float],
    our_inputs: dict[str, float],
) -> DriftReport:
    """Compare live inputs with a published case, input by input.

    Only inputs present in both are compared, so a reference case that lacks one
    does not produce a spurious zero. A difference here is **expected** when the
    reference is years old; the report is for attribution, not adjudication.
    """
    names = {
        "risk_free": "risk-free rate",
        "erp": "equity risk premium",
        "beta_levered": "levered beta",
        "pre_tax_cost_of_debt": "pre-tax cost of debt",
        "tax_rate": "tax rate",
    }
    lines = [
        DriftLine(name=label, ours=our_inputs[key], reference=reference[key])
        for key, label in names.items()
        if key in our_inputs and key in reference
    ]
    return DriftReport(
        our_cost_of_equity=our_cost_of_equity,
        reference_cost_of_equity=reference["cost_of_equity"],
        inputs=lines,
    )

