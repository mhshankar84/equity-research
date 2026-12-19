"""Verification against a published valuation.

Tier 1 must match tightly: the inputs are Damodaran's own, so any difference is a
formula error. Tier 2 must *not* be asserted to match - it compares live inputs with
a 2021 case, and the point is attribution, not equality.
"""

from __future__ import annotations

import pytest

from equity_research.assumptions import RiskFree
from equity_research.verification import DAMODARAN_ZOMATO as Z
from equity_research.verification import (
    PARITY_TOLERANCE_BP,
    DriftLine,
    drift_report,
    parity_check,
)

RF = RiskFree(clean=Z["risk_free"], raw=Z["risk_free"], default_spread=0.0)


def _run(**overrides):
    args = {
        "risk_free": RF,
        "beta": Z["beta_levered"],
        "erp": Z["erp"],
        "pre_tax_cost_of_debt": Z["pre_tax_cost_of_debt"],
        "tax_rate": Z["tax_rate"],
        "equity_weight": Z["equity_weight"],
        "debt_weight": Z["debt_weight"],
        "expected_cost_of_equity": Z["cost_of_equity"],
        "expected_wacc": Z["wacc"],
    }
    args.update(overrides)
    return parity_check(**args)


# -- tier 1: formula parity ------------------------------------------------

def test_cost_of_equity_matches_damodaran_to_under_a_basis_point():
    """Our CAPM reproduces his Zomato cost of equity exactly."""
    result = _run()
    assert abs(result.cost_of_equity_error_bp) < 0.1, result.describe()


def test_wacc_matches_damodaran_to_under_a_basis_point():
    """His weights carry rounding (they sum to 1.0000044), so allow a hair."""
    result = _run()
    assert abs(result.wacc_error_bp) < 0.1, result.describe()


def test_parity_reports_a_match():
    assert _run().matched is True


def test_a_wrong_risk_free_breaks_parity():
    """Feeding the raw yield instead of the clean one must not look like a match."""
    off = RiskFree(clean=0.05, raw=0.05, default_spread=0.0)
    result = _run(risk_free=off)
    assert result.matched is False
    assert result.cost_of_equity_error_bp > 40


def test_a_wrong_beta_breaks_parity():
    result = _run(beta=1.2)
    assert result.matched is False


def test_a_wrong_erp_breaks_parity():
    result = _run(erp=0.06)
    assert result.matched is False


def test_the_tolerance_is_where_promised():
    assert PARITY_TOLERANCE_BP == 2.0


# -- tier 2: drift attribution ---------------------------------------------

def test_drift_attributes_the_dominant_input_first():
    """Beta, not rates, explains LUPIN vs Zomato."""
    report = drift_report(
        our_cost_of_equity=0.09633,
        reference=Z,
        our_inputs={
            "risk_free": 0.053735,
            "erp": 0.070754,
            "beta_levered": 0.602,
            "pre_tax_cost_of_debt": 0.0799,
            "tax_rate": 0.2517,
        },
    )
    first = report.attribute()[0]
    assert first.name == "levered beta"
    assert first.difference < 0


def test_drift_reports_the_cost_of_equity_gap():
    report = drift_report(
        our_cost_of_equity=0.09633, reference=Z, our_inputs={"risk_free": 0.053735}
    )
    assert report.difference_bp == pytest.approx(-64.0, abs=1.0)


def test_drift_ignores_inputs_absent_from_the_reference():
    """A reference with no tax rate must not yield a spurious zero comparison."""
    report = drift_report(
        our_cost_of_equity=0.10, reference=Z, our_inputs={"tax_rate": 0.25, "made_up": 1.0}
    )
    assert [line.name for line in report.inputs] == ["tax rate"]


def test_drift_line_describes_itself_in_basis_points():
    line = DriftLine(name="risk-free rate", ours=0.0537, reference=0.0425)
    assert "+112" in line.describe()
