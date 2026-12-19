"""Regression beta against an Indian index, with the diagnostics that decide trust.

FinanceToolkit computes betas internally when it can, but defaults the benchmark to
``SPY`` and offers no way to see whether the regression was any good. A beta is an
input to the cost of equity, so a bad one silently misprices the whole valuation.

The diagnostics matter more than the point estimate here. Measured on Indian
large and mid caps over five years of weekly returns::

    LUPIN.NS       beta 0.602   r2 0.109
    SUNPHARMA.NS   beta 0.639   r2 0.182
    HINDUNILVR.NS  beta 0.643   r2 0.180
    TCS.NS         beta 0.857   r2 0.245
    RELIANCE.NS    beta 1.107   r2 0.456

An r-squared near 0.11 means the index explains roughly a tenth of the stock's
movement, so the beta is weakly determined. That is normal for this market rather
than a data fault, which is precisely why it is reported instead of hidden.

Daily versus weekly was tested and does **not** move the beta in one direction -
LUPIN 0.608 daily against 0.575 weekly, but RELIANCE 1.097 against 1.179 - so the
frequency is a documented choice rather than a correction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

Frequency = Literal["D", "W", "M"]

#: Yahoo's interval strings for each frequency.
_INTERVALS: dict[str, str] = {"D": "1d", "W": "1wk", "M": "1mo"}

#: Below this many return observations a beta is reported as untrustworthy.
MIN_OBSERVATIONS = 30

#: Below this r-squared the index explains too little for the beta to carry weight.
#:
#: Measured on five Indian names over five years of weekly returns - LUPIN 0.109,
#: SUNPHARMA 0.182, HINDUNILVR 0.180, TCS 0.245, RELIANCE 0.456 - so 0.20 separates
#: the ones whose beta is barely determined from those that are usable. A threshold
#: of 0.10 would flag almost nothing in this market, which would make the warning
#: decorative.
WEAK_R2 = 0.20

#: US indices. Refused as a benchmark for an Indian stock, but correct for a US
#: one - which is what a global peer beta is regressed against.
US_INDEXES = {"SPY", "^GSPC", "^DJI", "^IXIC", "VOO", "IVV"}


@dataclass(frozen=True)
class Beta:
    """A regression beta together with what it was fitted on."""

    value: float
    r_squared: float
    observations: int
    frequency: Frequency
    benchmark: str
    window_years: float | None = None

    @property
    def is_weak(self) -> bool:
        """True when the index explains little, or the sample is thin.

        A weak beta is still returned - the caller may have no alternative - but it
        is marked so a report can present it as indicative rather than precise.
        """
        return self.r_squared < WEAK_R2 or self.observations < MIN_OBSERVATIONS

    def describe(self) -> str:
        flag = " (weak fit)" if self.is_weak else ""
        window = f", {self.window_years:.1f}y" if self.window_years else ""
        return (
            f"beta {self.value:.3f} vs {self.benchmark} "
            f"({self.frequency}, n={self.observations}, "
            f"r2={self.r_squared:.3f}{window}){flag}"
        )


def _returns(prices: pd.Series) -> pd.Series:
    """Log returns, which add across periods and ignore the price level.

    Non-positive prices are dropped before the log, since a zero from a bad tick
    becomes ``-inf`` and would dominate the regression.
    """
    clean = prices.astype(float).replace([np.inf, -np.inf], np.nan)
    clean = clean[clean > 0].dropna()
    return np.log(clean / clean.shift()).replace(
        [np.inf, -np.inf], np.nan
    ).dropna()


def regression_beta(
    stock_prices: pd.Series,
    benchmark_prices: pd.Series,
    *,
    frequency: Frequency = "W",
    benchmark: str = "^NSEI",
    window_years: float | None = None,
    market: str = "IN",
) -> Beta:
    """Ordinary least squares of stock returns on index returns.

    ``frequency`` is documentation, not computation: the caller supplies prices at
    that interval (see :func:`fetch_prices`). It is recorded so a report can say
    which basis the beta was fitted on.

    Raises :class:`ValueError` when there is nothing to regress. Returning a number
    from two series that share no dates would be the failure this module exists to
    avoid, so it is refused rather than approximated.

    The benchmark series must be the index actually intended. No fallback to another
    index is attempted: a beta against the wrong market looks perfectly valid.

    ``market`` declares which market the *stock* trades in, and defaults to
    ``"IN"`` because that is the case this project exists for. A US benchmark is
    refused for an Indian stock — the mistake worth preventing — but is allowed for
    a US stock, which is what global peer betas need.
    """
    if frequency not in _INTERVALS:
        raise ValueError(f"unsupported frequency {frequency!r}; use D, W or M")
    if market.upper() in {"IN", "INDIA"} and benchmark.strip().upper() in US_INDEXES:
        # Guarding the specific mistake this project was built to prevent: a US
        # index explains little of an NSE stock's movement, and the resulting beta
        # looks entirely valid.
        raise ValueError(
            f"benchmark {benchmark!r} is a US index; an Indian beta needs ^NSEI or "
            "^BSESN. Pass the Indian index, or pass market='US' for a US stock."
        )

    stock = _returns(stock_prices)
    index = _returns(benchmark_prices)

    # Inner join: a return only counts on a date both series actually traded.
    joined = pd.concat({"s": stock, "b": index}, axis=1, sort=True).dropna()
    if len(joined) < MIN_OBSERVATIONS:
        raise ValueError(
            f"only {len(joined)} overlapping returns; need {MIN_OBSERVATIONS}. "
            "Check the two series cover the same dates and the same exchange."
        )

    stock_var = float(joined["b"].var(ddof=1))
    if stock_var <= 0:
        raise ValueError(f"benchmark {benchmark} has no variance; cannot fit a beta")

    covariance = float(joined["s"].cov(joined["b"]))
    beta_value = covariance / stock_var

    fitted = joined["s"].mean() + beta_value * (joined["b"] - joined["b"].mean())
    residuals = joined["s"] - fitted
    total = float(((joined["s"] - joined["s"].mean()) ** 2).sum())
    r_squared = 1 - float((residuals**2).sum()) / total if total > 0 else 0.0

    return Beta(
        value=beta_value,
        r_squared=r_squared,
        observations=len(joined),
        frequency=frequency,
        benchmark=benchmark,
        window_years=window_years,
    )



def fetch_prices(
    symbol: str,
    *,
    frequency: Frequency = "W",
    years: float = 5.0,
    benchmark: str = "^NSEI",
) -> tuple[pd.Series, pd.Series]:
    """Prices for a stock and its index, at the interval the beta is fitted on.

    Returns ``(stock, benchmark)``, both indexed by date. Yahoo's interval string is
    what actually sets the frequency, so it is chosen here rather than by resampling
    afterwards - resampling weekly closes loses the intraweek path a beta depends on.
    """
    import yfinance as yf  # imported here: only this function needs the network

    if frequency not in _INTERVALS:
        raise ValueError(f"unsupported frequency {frequency!r}; use D, W or M")
    interval = _INTERVALS[frequency]
    period = f"{round(years)}y"

    def _close(ticker: str) -> pd.Series:
        history = yf.Ticker(ticker).history(period=period, interval=interval)
        if history is None or history.empty or "Close" not in history:
            raise ValueError(
                f"no {interval} prices for {ticker}; check the symbol resolves on Yahoo"
            )
        return history["Close"].astype(float).dropna()

    return _close(symbol), _close(benchmark)


def unlever_beta(levered_beta: float, *, tax_rate: float, debt: float, equity: float) -> float:
    """Hamada: strip the financial risk out of a beta.

    Needed to compare companies with different gearing. A pure function with no
    network and no state, so it can be composed once peer data exists.
    """
    if equity <= 0:
        raise ValueError("equity must be positive to unlever a beta")
    return levered_beta / (1 + (1 - tax_rate) * (debt / equity))


def relever_beta(unlevered_beta: float, *, tax_rate: float, debt: float, equity: float) -> float:
    """Hamada in reverse: put the target capital structure's financial risk back in."""
    if equity <= 0:
        raise ValueError("equity must be positive to relever a beta")
    return unlevered_beta * (1 + (1 - tax_rate) * (debt / equity))

