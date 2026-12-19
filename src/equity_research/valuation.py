"""The valuation boundary: one symbol, checked inputs, fail-loud construction.

Everything that can go quietly wrong when wiring our XBRL into FinanceToolkit is
concentrated here, so callers do not each have to remember it.

The failure modes this module exists for, all observed rather than imagined:

**A mismatched ticker empties the statements.** ``Toolkit(tickers=["LUPIN.NS"])``
against frames keyed ``"LUPIN"`` returns an *empty* income statement with no
error. Every figure vanishes silently.

**A forgotten benchmark is still a full benchmark.** ``benchmark_ticker`` defaults
to ``SPY``, which returns every row for an Indian stock. Nothing is missing, so no
data-presence check can catch it - the benchmark is simply the wrong index. This
module verifies the *configured* benchmark rather than the presence of data.

**Missing shares leave every per-share figure undefined.** FinanceToolkit reads
shares off the income statement; without the row it still produces statements, and
the per-share outputs quietly have no denominator.
"""

from __future__ import annotations

import logging

import pandas as pd
from concall_intel.schemas.financials import FinancialSeries
from financetoolkit import Toolkit

from equity_research.adapter import statement_frames
from equity_research.assumptions import IndiaAssumptions
from equity_research.india import NIFTY_50, yahoo_symbol

logger = logging.getLogger(__name__)

#: The line FinanceToolkit reads shares from when statements are supplied.
SHARES_LINE = "Weighted Average Shares"

#: Below this the regression inputs are too thin to trust.
MIN_PRICE_OBSERVATIONS = 30


class ValuationUnavailable(RuntimeError):
    """The inputs cannot support a valuation, and saying so beats guessing.

    Raised for conditions that would otherwise yield statements that are empty,
    or populated but missing a denominator.
    """


def _check_statements(toolkit: Toolkit, symbol: str) -> None:
    """Every supplied statement must survive construction with rows."""
    empty = [
        name
        for name, getter in (
            ("income", toolkit.get_income_statement),
            ("balance", toolkit.get_balance_sheet_statement),
        )
        if (statement := getter()) is None or statement.empty
    ]
    if empty:
        raise ValuationUnavailable(
            f"FinanceToolkit returned no {', '.join(empty)} statement for {symbol}. "
            "The usual cause is a ticker mismatch between the frames and "
            "Toolkit(tickers=...); both must be the same symbol."
        )


def _check_shares(toolkit: Toolkit, symbol: str) -> None:
    """Per-share output needs a denominator; absence is an error, not a zero."""
    income = toolkit.get_income_statement()
    if SHARES_LINE not in income.index:
        raise ValuationUnavailable(
            f"{SHARES_LINE!r} is missing for {symbol}, so every per-share figure "
            "and the reverse DCF would have no denominator. The filing likely "
            "lacks both face value and EPS for the periods supplied."
        )
    if pd.isna(income.loc[SHARES_LINE]).all():
        raise ValuationUnavailable(
            f"{SHARES_LINE!r} is present but entirely null for {symbol}"
        )


def _check_benchmark(toolkit: Toolkit, expected: str, symbol: str) -> None:
    """The benchmark must be the index we asked for, not merely non-empty.

    ``SPY`` returns a full series for an NSE stock, so a presence check passes on
    exactly the case that matters - a forgotten ``benchmark_ticker``. The configured
    value is therefore compared directly.
    """
    configured = getattr(toolkit, "_benchmark_ticker", None)
    if configured != expected:
        raise ValuationUnavailable(
            f"benchmark is {configured!r} but {expected!r} was requested; betas "
            "against the wrong index look entirely valid"
        )

    prices = toolkit.get_historical_data()
    if prices is None or prices.empty:
        raise ValuationUnavailable(
            f"no price history returned for {symbol} and benchmark {expected}"
        )
    if not isinstance(prices.columns, pd.MultiIndex):
        raise ValuationUnavailable("price history did not return the expected shape")

    try:
        close = prices.xs("Close", axis=1, level=0)
    except KeyError as exc:
        raise ValuationUnavailable("price history carries no Close column") from exc
    if "Benchmark" not in close.columns:
        raise ValuationUnavailable(
            f"benchmark {expected} returned no series alongside {symbol}"
        )

    # Overlap matters more than length: two series of 200 rows sharing no date
    # cannot produce a beta, and FinanceToolkit does not say so.
    overlap = close[[symbol, "Benchmark"]].dropna()
    if len(overlap) < MIN_PRICE_OBSERVATIONS:
        raise ValuationUnavailable(
            f"only {len(overlap)} dates where {symbol} and {expected} both have "
            f"prices (need {MIN_PRICE_OBSERVATIONS}); a regression beta would be "
            "built on too little overlap to trust"
        )



def build(
    series: FinancialSeries,
    *,
    assumptions: IndiaAssumptions,
    exchange: str = "NSE",
    benchmark: str = NIFTY_50,
    start_date: str | None = None,
) -> Toolkit:
    """Construct a checked Toolkit from our XBRL and a yfinance price feed.

    ``assumptions`` is required, not defaulted: a valuation built on an unstated
    risk-free rate is worse than no valuation. It stamps the result and warns when
    stale.

    Raises :class:`ValuationUnavailable` for the silent-failure conditions listed in
    the module docstring.
    """
    if assumptions is None:
        raise TypeError("assumptions is required; load it with load_assumptions()")
    assumptions.warn_if_stale()

    if exchange.upper() == "BSE":
        # Deliberate: the interface is kept so callers do not break, but the BSE
        # path is untested and the suffix/index mapping for it is unverified.
        raise NotImplementedError(
            "BSE support is not implemented; pass exchange='NSE'. ^BSESN and .BO "
            "mapping need verification against real filings first."
        )

    symbol = yahoo_symbol(series.ticker, exchange=exchange)
    frames = statement_frames(series, ticker=symbol)

    if start_date is None:
        oldest = min(p.period_end for p in series.periods)
        start_date = oldest.isoformat()

    toolkit = Toolkit(
        tickers=[symbol],
        quarterly=True,
        start_date=start_date,
        benchmark_ticker=benchmark,
        **frames,
    )

    _check_statements(toolkit, symbol)
    _check_shares(toolkit, symbol)
    _check_benchmark(toolkit, benchmark, symbol)

    logger.info(
        "built valuation inputs for %s against %s; %s",
        symbol,
        benchmark,
        assumptions.describe(),
    )
    return toolkit

