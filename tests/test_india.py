"""India-specific adaptations: symbol mapping, CAPM/WACC, and the risk-free trap."""

from __future__ import annotations

import pytest

from equity_research.assumptions import RiskFree
from equity_research.india import (
    NIFTY_50,
    india_capm,
    toolkit_kwargs,
    wacc,
    yahoo_symbol,
)

# -- symbol mapping ---------------------------------------------------------

def test_nse_symbol_gets_the_suffix():
    assert yahoo_symbol("LUPIN") == "LUPIN.NS"


def test_bse_symbol_gets_the_bse_suffix():
    assert yahoo_symbol("500257", exchange="BSE") == "500257.BO"


def test_already_suffixed_symbol_is_unchanged():
    """Idempotent - doubling the suffix would break the price lookup."""
    assert yahoo_symbol("LUPIN.NS") == "LUPIN.NS"
    assert yahoo_symbol("lupin.ns") == "LUPIN.NS"


def test_lowercase_input_is_normalised():
    assert yahoo_symbol("lupin") == "LUPIN.NS"


def test_empty_ticker_is_rejected():
    with pytest.raises(ValueError, match="must not be empty"):
        yahoo_symbol("   ")


def test_unknown_exchange_is_rejected():
    with pytest.raises(ValueError, match="unsupported exchange"):
        yahoo_symbol("LUPIN", exchange="NYSE")


# -- toolkit orientation ----------------------------------------------------

def test_toolkit_kwargs_use_an_indian_benchmark():
    """SPY is the default and is meaningless for an NSE stock."""
    kwargs = toolkit_kwargs()
    assert kwargs["benchmark_ticker"] == NIFTY_50
    assert kwargs["benchmark_ticker"] != "SPY"


# -- CAPM and WACC ----------------------------------------------------------

def test_capm_uses_the_indian_risk_free_rate():
    clean = RiskFree(clean=0.053735, raw=0.072413, default_spread=0.018678)
    cost = india_capm(risk_free=clean, beta=1.2, equity_risk_premium=0.07)
    # 0.053735 + 1.2 * 0.07
    assert cost == pytest.approx(0.137735)


def test_capm_rejects_a_bare_float_risk_free():
    """A raw G-Sec yield here double-counts sovereign risk, and 5.4% vs 7.2% is
    not distinguishable by inspection."""
    with pytest.raises(TypeError, match="RiskFree"):
        india_capm(risk_free=0.072413, beta=1.2, equity_risk_premium=0.07)


def test_capm_accepts_a_float_only_when_declared_clean():
    assert india_capm(
        risk_free=0.05, beta=1.0, equity_risk_premium=0.07, assume_clean=True
    ) == pytest.approx(0.12)


def test_capm_rejects_missing_inputs():
    with pytest.raises(ValueError, match="required"):
        india_capm(
            risk_free=RiskFree(0.05, 0.05, 0.0), beta=None, equity_risk_premium=0.07
        )


def test_wacc_applies_the_debt_tax_shield():
    result = wacc(
        cost_of_equity=0.15,
        cost_of_debt=0.09,
        equity_value=700.0,
        debt_value=300.0,
        tax_rate=0.25,
    )
    # 0.7 * 0.15 + 0.3 * 0.09 * 0.75
    assert result == pytest.approx(0.105 + 0.02025)


def test_wacc_rejects_zero_capital():
    with pytest.raises(ValueError, match="must be positive"):
        wacc(
            cost_of_equity=0.15, cost_of_debt=0.09,
            equity_value=0.0, debt_value=0.0, tax_rate=0.25,
        )


def test_financetoolkit_rejects_an_indian_rate_string():
    """Why india_capm exists: the rate cannot be named through FinanceToolkit.

    If a future version starts accepting India, this test fails and the note in
    ``india.py`` should be revisited rather than quietly going stale.
    """
    from financetoolkit import Toolkit

    with pytest.raises(Exception, match="valid risk free rate"):
        Toolkit(tickers=["LUPIN.NS"], risk_free_rate="inr_10y")
