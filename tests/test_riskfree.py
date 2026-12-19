"""RiskFree: the type that makes a sovereign double-count unrepresentable.

The numbers here are the real 2026-12-18 ones: a 7.2413% G-Sec carrying a 1.8678%
sovereign default spread, so the clean rate is 5.3735%.
"""

from __future__ import annotations

from datetime import date

import pytest

from equity_research.assumptions import IndiaAssumptions, RiskFree

GSEC = 0.072413
DEFAULT_SPREAD = 0.018678
CLEAN = GSEC - DEFAULT_SPREAD


def _risk_free(**kw) -> RiskFree:
    base = {"clean": CLEAN, "raw": GSEC, "default_spread": DEFAULT_SPREAD}
    base.update(kw)
    return RiskFree(**base)


# -- the identity -----------------------------------------------------------

def test_from_gsec_strips_the_default_spread():
    rf = RiskFree.from_gsec(GSEC, DEFAULT_SPREAD, source="ccil")
    assert rf.clean == pytest.approx(0.053735)
    assert rf.raw == pytest.approx(GSEC)
    assert rf.default_spread == pytest.approx(DEFAULT_SPREAD)


def test_inconsistent_components_are_rejected():
    """The guard that stops a malformed object being built by hand in a test."""
    with pytest.raises(ValueError, match="inconsistent RiskFree"):
        _risk_free(clean=0.07)


def test_negative_default_spread_is_rejected():
    with pytest.raises(ValueError, match="must not be negative"):
        _risk_free(default_spread=-0.01, clean=GSEC + 0.01)


def test_implausible_clean_rate_is_rejected():
    """7.24 passed as clean would be the percentage/decimal slip again."""
    with pytest.raises(ValueError, match="plausible decimal"):
        _risk_free(clean=7.24, raw=7.24, default_spread=0.0)


def test_within_tolerance_identity_is_accepted():
    """Floating-point subtraction must not trip the invariant."""
    rf = RiskFree.from_gsec(0.072413, 0.018678, source="ccil")
    assert rf.clean + rf.default_spread == pytest.approx(rf.raw)


def test_describe_shows_the_derivation():
    text = _risk_free(source="ccil").describe()
    assert "clean 5.37%" in text
    assert "G-Sec 7.24%" in text
    assert "default spread 1.87%" in text


# -- through IndiaAssumptions ----------------------------------------------

def test_assumptions_derive_the_clean_rate():
    a = IndiaAssumptions(
        rf_10y=CLEAN, erp=0.070754, as_of=date(2026, 12, 18),
        gsec_yield=GSEC, default_spread=DEFAULT_SPREAD, rf_source="ccil",
    )
    assert a.risk_free.clean == pytest.approx(CLEAN)
    assert a.risk_free.default_spread == pytest.approx(DEFAULT_SPREAD)


def test_assumptions_without_a_default_spread_say_so():
    """Not silently pretending the adjustment was made."""
    a = IndiaAssumptions(rf_10y=0.05, erp=0.07, as_of=date(2026, 12, 18))
    rf = a.risk_free
    assert rf.clean == pytest.approx(0.05)
    assert "already clean" in rf.source


def test_shipped_config_yields_the_expected_clean_rate():
    from equity_research.assumptions import load_assumptions

    a = load_assumptions()
    assert a.risk_free.clean == pytest.approx(0.053735, abs=1e-5)
    assert a.risk_free.raw == pytest.approx(0.072413, abs=1e-5)
    assert a.risk_free.default_spread > 0
