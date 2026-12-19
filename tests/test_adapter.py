"""The adapter must satisfy FinanceToolkit's real contract, not a guess at it.

Every test here runs against an installed FinanceToolkit. The shape rules were
read off its source (``normalization_model.initialize_statements_and_normalization``):
two index levels with the ticker first, periods as columns.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from concall_intel.schemas.financials import FinancialPeriod, FinancialSeries

from equity_research.adapter import (
    balance_frame,
    income_frame,
    statement_frames,
)


def _period(day: str, **kw) -> FinancialPeriod:
    y, m, d = (int(part) for part in day.split("-"))
    base = {"ticker": "LUPIN", "period_end": date(y, m, d), "fy": 2027, "quarter": 2}
    base.update(kw)
    return FinancialPeriod(**base)


def _series(*periods: FinancialPeriod) -> FinancialSeries:
    return FinancialSeries(ticker="LUPIN", periods=list(periods))


LUPIN_Q2 = _period(
    "2026-09-30",
    revenue=7_827_260_000,
    pat=1_155_300_000,
    equity=240_511_500_000,
    total_assets=240_511_500_000,
    cfo=2_906_000_000,
    share_capital=914_600_000,
    face_value=2.0,
)
LUPIN_Q1 = _period(
    "2026-06-30",
    revenue=8_276_890_000,
    pat=1_410_000_000,
    total_assets=238_000_000_000,
    cfo=2_700_000_000,
)


# -- shape contract ---------------------------------------------------------

def test_frames_have_ticker_as_first_index_level():
    """FinanceToolkit raises ValueError on a single-level index."""
    frame = income_frame(_series(LUPIN_Q2, LUPIN_Q1))
    assert frame.index.nlevels == 2
    assert frame.index.get_level_values(0).unique().tolist() == ["LUPIN"]


def test_periods_are_columns_most_recent_first():
    frame = income_frame(_series(LUPIN_Q1, LUPIN_Q2))
    assert list(frame.columns) == [
        pd.Timestamp("2026-09-30"),
        pd.Timestamp("2026-06-30"),
    ]


def test_line_items_use_financetoolkit_generic_names():
    frame = income_frame(_series(LUPIN_Q2))
    assert "Revenue" in frame.index.get_level_values(1)
    assert "Net Income" in frame.index.get_level_values(1)
    # Our own field names must not leak through.
    assert "revenue" not in frame.index.get_level_values(1)


def test_undisclosed_line_is_absent_not_zero():
    """A row of None is a data gap; a row of 0 would be read as a real balance."""
    frame = balance_frame(_series(LUPIN_Q2))
    items = frame.index.get_level_values(1)
    assert "Inventory" not in items  # never set on this period
    assert "Total Assets" in items
    assert frame.loc[("LUPIN", "Total Assets")].iloc[0] == pytest.approx(240_511_500_000)


def test_empty_series_yields_empty_frames():
    empty = _series()
    assert income_frame(empty).empty
    assert statement_frames(empty) == {}


# -- share statistics -------------------------------------------------------
#
# Shares live on the income statement, under the label FinanceToolkit reads
# ("Weighted Average Shares"). There is no statistics= argument, so a separate
# frame would be silently ignored and every per-share output would have no
# denominator.

def test_shares_are_a_weighted_average_row_on_the_income_statement():
    frame = income_frame(_series(LUPIN_Q2))
    assert ("LUPIN", "Weighted Average Shares") in frame.index
    # 914,600,000 / 2, not 240,511,500,000 / 2.
    assert frame.loc[("LUPIN", "Weighted Average Shares")].iloc[0] == pytest.approx(
        457_300_000
    )


def test_shares_absent_when_no_period_discloses_them():
    bare = _period("2026-09-30", revenue=1_000.0)
    frame = income_frame(_series(bare))
    assert "Weighted Average Shares" not in frame.index.get_level_values(1)


# -- integration: does FinanceToolkit actually accept these frames? ----------
#
# The shape tests above assert what FinanceToolkit's source says it wants. These
# hand the frames to a real Toolkit, which is the only proof that matters - a
# frame can satisfy every stated rule and still be rejected in practice.

def test_toolkit_accepts_adapter_output():
    from financetoolkit import Toolkit

    frames = statement_frames(_series(LUPIN_Q2, LUPIN_Q1))
    toolkit = Toolkit(
        tickers=["LUPIN"],
        quarterly=True,
        start_date="2026-01-01",
        **frames,
    )
    statement = toolkit.get_income_statement()

    assert "Revenue" in statement.index
    # Values must arrive unchanged, not rescaled or reordered.
    revenue = statement.loc["Revenue"]
    assert revenue.loc[pd.Period("2026Q3", freq="Q-DEC")] == pytest.approx(7_827_260_000)
    assert revenue.loc[pd.Period("2026Q2", freq="Q-DEC")] == pytest.approx(8_276_890_000)


def test_toolkit_rejects_a_frame_without_the_ticker_level():
    """The failure mode the ticker level exists to prevent."""
    from financetoolkit import Toolkit

    frames = statement_frames(_series(LUPIN_Q2))
    stripped = {name: frame.droplevel(0) for name, frame in frames.items()}

    with pytest.raises(ValueError, match="two index levels"):
        Toolkit(tickers=["LUPIN"], quarterly=True, start_date="2026-01-01", **stripped)



def test_ticker_mismatch_silently_empties_the_statements():
    """The trap this guard exists for: no error, just nothing.

    Prices need ``LUPIN.NS`` while our XBRL arrives as ``LUPIN``. Passing the
    suffixed symbol to Toolkit() while the frames carry the bare code returns an
    **empty** income statement without raising, so every figure vanishes quietly.
    """
    from financetoolkit import Toolkit

    mismatched = statement_frames(_series(LUPIN_Q2, LUPIN_Q1))  # keyed "LUPIN"
    toolkit = Toolkit(
        tickers=["LUPIN.NS"], quarterly=True, start_date="2025-01-01", **mismatched
    )
    assert toolkit.get_income_statement().empty


def test_ticker_override_keeps_frames_visible_to_the_toolkit():
    """Passing the price symbol to statement_frames() is the fix."""
    from financetoolkit import Toolkit

    frames = statement_frames(_series(LUPIN_Q2, LUPIN_Q1), ticker="LUPIN.NS")
    assert frames["income"].index.get_level_values(0).unique().tolist() == ["LUPIN.NS"]

    toolkit = Toolkit(
        tickers=["LUPIN.NS"], quarterly=True, start_date="2025-01-01", **frames
    )
    statement = toolkit.get_income_statement()
    assert not statement.empty
    assert "Revenue" in statement.index