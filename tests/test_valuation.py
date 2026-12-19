"""The valuation boundary: guards for failures that are otherwise silent.

The three conditions tested here all produce *plausible output* rather than an
error when unguarded, which is why each has an explicit test:

* a ticker mismatch returns empty statements
* a forgotten benchmark returns a full SPY series for an NSE stock
* missing shares leave per-share figures without a denominator

Network tests are marked and deselected by default; run with ``-m network``.
"""

from __future__ import annotations

from datetime import date

import pytest
from concall_intel.schemas.financials import FinancialPeriod, FinancialSeries

from equity_research.assumptions import IndiaAssumptions
from equity_research.valuation import (
    MIN_PRICE_OBSERVATIONS,
    SHARES_LINE,
    ValuationUnavailable,
    _check_benchmark,
    _check_shares,
    _check_statements,
    build,
)

OFFLINE = pytest.mark.network
_ASSUMPTIONS = IndiaAssumptions(
    rf_10y=0.0724, erp=0.0645, as_of=date.today(), rf_source="test", erp_source="test"
)


def _series(*, with_shares: bool = True) -> FinancialSeries:
    """Four quarters of minimal but complete data."""
    ends = [(2026, 9, 30), (2026, 6, 30), (2026, 3, 31), (2025, 12, 31)]
    periods = []
    for year, month, day in ends:
        kw: dict = {
            "revenue": 7.8e9, "pat": 1.15e9, "cfo": 2.9e9,
            "total_assets": 240e9, "equity": 160e9, "tax": 4.2e9, "pbt": 15.8e9,
            "finance_cost": 1.05e9,
            "borrowings_current": 10e9, "borrowings_noncurrent": 20e9,
        }
        if with_shares:
            kw.update(share_capital=914.6e6, face_value=2.0)
        periods.append(
            FinancialPeriod(
                ticker="LUPIN", period_end=date(year, month, day), fy=2027, quarter=2, **kw
            )
        )
    return FinancialSeries(ticker="LUPIN", periods=periods)


# -- argument handling ------------------------------------------------------

def test_assumptions_are_required():
    """A valuation without a stated risk-free rate is worse than none."""
    with pytest.raises(TypeError, match="assumptions is required"):
        build(_series(), assumptions=None)


def test_bse_raises_rather_than_silently_using_nse():
    with pytest.raises(NotImplementedError, match="BSE support is not implemented"):
        build(_series(), assumptions=_ASSUMPTIONS, exchange="BSE")


# -- offline guards ---------------------------------------------------------

def test_shares_guard_rejects_a_statement_without_the_line():
    class _Stub:
        def get_income_statement(self):
            import pandas as pd

            return pd.DataFrame({"a": [1]}, index=["Revenue"])

    with pytest.raises(ValuationUnavailable, match="no denominator"):
        _check_shares(_Stub(), "LUPIN.NS")


def test_shares_guard_rejects_an_all_null_line():
    import pandas as pd

    class _Stub:
        def get_income_statement(self):
            frame = pd.DataFrame({SHARES_LINE: [None, None]})
            return frame.T

    with pytest.raises(ValuationUnavailable, match="entirely null"):
        _check_shares(_Stub(), "LUPIN.NS")


def test_statements_guard_names_the_empty_statement():
    class _Stub:
        def get_income_statement(self):
            import pandas as pd

            return pd.DataFrame()

        def get_balance_sheet_statement(self):
            import pandas as pd

            return pd.DataFrame({"a": [1]})

    with pytest.raises(ValuationUnavailable, match="no income statement"):
        _check_statements(_Stub(), "LUPIN.NS")


def test_benchmark_guard_rejects_the_spy_default():
    """SPY returns every row, so only the configured value can catch this."""

    class _Stub:
        _benchmark_ticker = "SPY"

        def get_historical_data(self):
            raise AssertionError("must not get this far")

    with pytest.raises(ValuationUnavailable, match="but '\\^NSEI' was requested"):
        _check_benchmark(_Stub(), "^NSEI", "LUPIN.NS")


def test_benchmark_guard_rejects_thin_overlap():
    import pandas as pd

    class _Stub:
        _benchmark_ticker = "^NSEI"

        def get_historical_data(self):
            idx = pd.date_range("2026-01-01", periods=MIN_PRICE_OBSERVATIONS - 1)
            cols = pd.MultiIndex.from_product(
                [["Close"], ["LUPIN.NS", "Benchmark"]]
            )
            return pd.DataFrame(1.0, index=idx, columns=cols)

    with pytest.raises(ValuationUnavailable, match="too little overlap"):
        _check_benchmark(_Stub(), "^NSEI", "LUPIN.NS")


# -- network ----------------------------------------------------------------

@OFFLINE
def test_build_returns_a_usable_toolkit():
    toolkit = build(_series(), assumptions=_ASSUMPTIONS)
    income = toolkit.get_income_statement()
    assert not income.empty
    assert SHARES_LINE in income.index
    assert float(income.loc[SHARES_LINE].iloc[-1]) == pytest.approx(457_300_000)


@OFFLINE
def test_build_fails_loudly_when_shares_are_absent():
    with pytest.raises(ValuationUnavailable, match="no denominator"):
        build(_series(with_shares=False), assumptions=_ASSUMPTIONS)
