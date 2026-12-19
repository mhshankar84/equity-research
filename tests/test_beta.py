"""Regression beta: correct arithmetic, and refusal to produce a meaningless one.

The arithmetic tests use constructed series with a known beta, so a sign error or a
swapped covariance numerator would fail rather than pass quietly. The refusal tests
cover the inputs that would otherwise produce a plausible number from nothing.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from equity_research.beta import (
    MIN_OBSERVATIONS,
    WEAK_R2,
    Beta,
    fetch_prices,
    regression_beta,
    relever_beta,
    unlever_beta,
)

OFFLINE = pytest.mark.network


def _series_from_returns(returns: np.ndarray, start: str = "2020-01-01") -> pd.Series:
    """Prices implied by a return series, so the beta is known by construction."""
    dates = pd.date_range(start, periods=len(returns) + 1, freq="W")
    prices = 100 * np.exp(np.concatenate([[0.0], np.cumsum(returns)]))
    return pd.Series(prices, index=dates)


def _rng(seed: int = 7) -> np.random.Generator:
    return np.random.default_rng(seed)


# -- arithmetic -------------------------------------------------------------

def test_beta_of_a_series_against_itself_is_one():
    """The identity case: covariance(x, x) / variance(x) = 1, and r2 = 1."""
    returns = _rng().normal(0, 0.02, 200)
    prices = _series_from_returns(returns)
    result = regression_beta(prices, prices, benchmark="^NSEI", window_years=4)
    assert result.value == pytest.approx(1.0)
    assert result.r_squared == pytest.approx(1.0)
    assert result.is_weak is False


def test_beta_doubles_when_returns_double():
    index_returns = _rng().normal(0, 0.01, 250)
    index = _series_from_returns(index_returns)
    stock = _series_from_returns(2 * index_returns)
    assert regression_beta(stock, index, benchmark="^NSEI").value == pytest.approx(2.0)


def test_beta_of_a_flat_stock_is_zero():
    index_returns = _rng().normal(0, 0.01, 250)
    index = _series_from_returns(index_returns)
    stock = _series_from_returns(np.zeros_like(index_returns))
    result = regression_beta(stock, index, benchmark="^NSEI")
    assert result.value == pytest.approx(0.0, abs=1e-9)


def test_negative_beta_is_reported_not_clipped():
    index_returns = _rng().normal(0, 0.01, 250)
    index = _series_from_returns(index_returns)
    stock = _series_from_returns(-1.5 * index_returns)
    assert regression_beta(stock, index, benchmark="^NSEI").value == pytest.approx(-1.5)


def test_noise_around_zero_beta_gives_low_r_squared():
    """A stock unrelated to the index must be flagged weak, not trusted."""
    rng = _rng(11)
    index = _series_from_returns(rng.normal(0, 0.01, 300))
    stock = _series_from_returns(rng.normal(0, 0.01, 300))
    result = regression_beta(stock, index, benchmark="^NSEI")
    assert result.r_squared < WEAK_R2 * 3
    assert result.is_weak is True


# -- refusal ----------------------------------------------------------------

def test_us_benchmark_is_rejected_for_an_indian_stock():
    """The exact mistake this project exists to prevent.

    A US index explains little of an NSE stock's movement, and the resulting beta
    looks entirely valid.
    """
    prices = _series_from_returns(_rng().normal(0, 0.01, 100))
    for bad in ("SPY", "spy", "^GSPC"):
        with pytest.raises(ValueError, match="US index"):
            regression_beta(prices, prices, benchmark=bad)


def test_us_benchmark_is_allowed_for_a_us_stock():
    """A global peer is regressed against its own market, which is the point.

    Refusing ^GSPC unconditionally would have blocked the entire bottom-up beta
    calculation, since global peers genuinely trade in the US.
    """
    prices = _series_from_returns(_rng().normal(0, 0.01, 100))
    result = regression_beta(
        prices, prices, benchmark="^GSPC", market="US"
    )
    assert result.value == pytest.approx(1.0)
    assert result.benchmark == "^GSPC"


def test_disjoint_dates_are_refused():
    """Two long series sharing no dates cannot produce a beta."""
    a = _series_from_returns(_rng().normal(0, 0.01, 100), start="2015-01-01")
    b = _series_from_returns(_rng().normal(0, 0.01, 100), start="2022-01-01")
    with pytest.raises(ValueError, match="overlapping returns"):
        regression_beta(a, b, benchmark="^NSEI")


def test_too_few_observations_is_refused():
    short = _series_from_returns(_rng().normal(0, 0.01, MIN_OBSERVATIONS - 5))
    with pytest.raises(ValueError, match="need 30"):
        regression_beta(short, short, benchmark="^NSEI")


def test_constant_benchmark_is_refused():
    index = pd.Series(100.0, index=pd.date_range("2020-01-01", periods=100, freq="W"))
    stock = _series_from_returns(_rng().normal(0, 0.01, 99))
    with pytest.raises(ValueError, match="no variance"):
        regression_beta(stock, index, benchmark="^NSEI")


def test_bad_frequency_is_rejected():
    prices = _series_from_returns(_rng().normal(0, 0.01, 100))
    with pytest.raises(ValueError, match="unsupported frequency"):
        regression_beta(prices, prices, frequency="Q")  # type: ignore[arg-type]


def test_zero_prices_do_not_poison_the_fit():
    """A zero price yields -inf in log space; it must be dropped, not fitted."""
    rng = _rng(3)
    index = _series_from_returns(rng.normal(0, 0.01, 120))
    stock = _series_from_returns(rng.normal(0, 0.01, 120))
    stock.iloc[10] = 0.0
    result = regression_beta(stock, index, benchmark="^NSEI")
    assert np.isfinite(result.value)


# -- Hamada -----------------------------------------------------------------

def test_unlever_then_relever_round_trips():
    levered = 1.2
    unlevered = unlever_beta(levered, tax_rate=0.25, debt=300.0, equity=700.0)
    assert unlevered < levered
    back = relever_beta(unlevered, tax_rate=0.25, debt=300.0, equity=700.0)
    assert back == pytest.approx(levered)


def test_unlevered_beta_is_unchanged_without_debt():
    assert unlever_beta(1.1, tax_rate=0.25, debt=0.0, equity=500.0) == pytest.approx(1.1)


def test_zero_equity_is_rejected():
    with pytest.raises(ValueError, match="equity must be positive"):
        unlever_beta(1.0, tax_rate=0.25, debt=100.0, equity=0.0)


# -- network ----------------------------------------------------------------

@OFFLINE
def test_live_weekly_beta_reports_diagnostics():
    stock, index = fetch_prices("LUPIN.NS", frequency="W", years=3)
    result = regression_beta(stock, index, frequency="W", benchmark="^NSEI")
    assert isinstance(result, Beta)
    assert 100 < result.observations < 400
    assert 0.2 < result.value < 2.0
    assert "beta" in result.describe()

