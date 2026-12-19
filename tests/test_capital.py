"""Cost of debt and tax on Indian filings.

Every case here is one that produces a *plausible number* rather than an error, so
each test pins a value that would otherwise be silently wrong.
"""

from __future__ import annotations

from datetime import date

import pytest
from concall_intel.schemas.financials import FinancialPeriod

from equity_research.capital import (
    STATUTORY_TAX_RATE_INDIA,
    _bracket,
    _has_balance_sheet,
    cost_of_debt,
    tax_profile,
)


def _p(year: int, month: int, day: int = 30, quarter: int = 2, **kw) -> FinancialPeriod:
    return FinancialPeriod(
        ticker="LUPIN", period_end=date(year, month, day), fy=year + 1, quarter=quarter, **kw
    )


#: Semi-annual balance sheets with quarterly flows, as LUPIN actually files:
#: Q1 and Q3 carry no balance sheet at all.
def _lupin_series() -> list[FinancialPeriod]:
    return [
        _p(2026, 9, quarter=2, total_assets=399e9,
           borrowings_current=41.5e9, borrowings_noncurrent=13.4e9,
           finance_cost=1.057e9, tax=4.243e9, pbt=15.7959e9),
        _p(2026, 6, quarter=1, finance_cost=1.0964e9, tax=6.0038e9, pbt=20.1738e9),
        _p(2026, 3, 31, quarter=4, total_assets=383.6e9,
           borrowings_current=42.7e9, borrowings_noncurrent=16.4e9,
           finance_cost=1.2016e9, tax=4.5933e9, pbt=19.28e9),
        _p(2025, 12, 31, quarter=3, finance_cost=1.1498e9, tax=3.4153e9, pbt=15.2204e9),
        _p(2025, 9, quarter=2, total_assets=370e9,
           borrowings_current=40.0e9, borrowings_noncurrent=17.8e9,
           finance_cost=1.0759e9, tax=5.2214e9, pbt=20.0697e9),
        _p(2025, 6, quarter=1, finance_cost=1.05e9, tax=4.0e9, pbt=18.0e9),
    ]


# -- balance sheet detection ------------------------------------------------

def test_period_without_balance_sheet_is_not_zero_debt():
    """Q1/Q3 must read as absent, never as a debt-free company."""
    q1 = _p(2026, 6, quarter=1, finance_cost=1.0e9)
    assert _has_balance_sheet(q1) is False


def test_balance_sheet_requires_assets_and_borrowings():
    only_assets = _p(2026, 9, total_assets=399e9)
    assert _has_balance_sheet(only_assets) is False


# -- bracketing -------------------------------------------------------------

def test_bracket_uses_the_pair_around_the_ttm_window():
    """Regression: the outermost pair spans 18 months and always fails the band.

    Taking ``snapshots[0]``/``[-1]`` from a four-snapshot set gives an 18.004-month
    span, just over the 18-month ceiling, so cost of debt returned None for every
    company. The pair must be chosen around the flow window instead.
    """
    bracket = _bracket(_lupin_series())
    assert bracket is not None
    opening, closing = bracket
    months = (closing.period_end - opening.period_end).days / 30.4375
    assert 6 <= months <= 18
    assert opening.period_end == date(2025, 9, 30)
    assert closing.period_end == date(2026, 9, 30)


def test_bracket_none_without_balance_sheets():
    flows_only = [_p(2026, 9, finance_cost=1.0e9)]
    assert _bracket(flows_only) is None


# -- cost of debt -----------------------------------------------------------

def test_cost_of_debt_annualises_interest_over_average_debt():
    """TTM interest over the average of two bracketing balances, not one quarter."""
    cod = cost_of_debt(_lupin_series())
    assert cod is not None
    # TTM finance cost: 1.057 + 1.0964 + 1.2016 + 1.1498 = 4.5048bn
    assert cod.interest_ttm == pytest.approx(4.5048e9)
    # Matches the live run: ~7.99%, just above the 7.24% G-Sec.
    assert 0.07 < cod.rate < 0.09


def test_cost_of_debt_is_none_without_four_quarters_of_interest():
    """Three quarters is not a TTM; annualising it understates the cost."""
    assert cost_of_debt(_lupin_series()[:3]) is None


def test_cost_of_debt_is_none_when_no_balance_sheet_brackets_the_flows():
    flows_only = [_p(2026, 9, finance_cost=1.0e9) for _ in range(4)]
    assert cost_of_debt(flows_only) is None


def test_cost_of_debt_is_none_for_a_debt_free_company():
    """Zero debt means undefined, not 0% - the caller should use no debt weight."""
    periods = [
        _p(2026, 9, total_assets=399e9, finance_cost=1.0e9,
           borrowings_current=0.0, borrowings_noncurrent=0.0),
        _p(2026, 3, 31, total_assets=383e9, finance_cost=1.0e9,
           borrowings_current=0.0, borrowings_noncurrent=0.0),
    ] + [_p(2026, 6, quarter=1, finance_cost=1.0e9) for _ in range(3)]
    assert cost_of_debt(periods) is None


# -- tax --------------------------------------------------------------------

def test_effective_tax_is_ttm_tax_over_ttm_pbt():
    profile = tax_profile(_lupin_series())
    assert profile.effective == pytest.approx(0.2591, abs=1e-3)
    assert profile.statutory == STATUTORY_TAX_RATE_INDIA
    assert profile.ttm_pbt > 0


def test_effective_tax_is_none_on_a_loss():
    """A loss window gives a meaningless ratio; substituting statutory overstates."""
    loss = [
        _p(2026, 9, tax=1.0e9, pbt=-5.0e9),
        _p(2026, 6, quarter=1, tax=1.0e9, pbt=-4.0e9),
        _p(2026, 3, 31, tax=1.0e9, pbt=-3.0e9),
        _p(2025, 12, 31, tax=1.0e9, pbt=-2.0e9),
    ]
    profile = tax_profile(loss)
    assert profile.effective is None
    assert profile.statutory == STATUTORY_TAX_RATE_INDIA


def test_effective_tax_is_none_when_pbt_is_not_disclosed():
    no_pbt = [_p(2026, 9, tax=1.0e9) for _ in range(4)]
    assert tax_profile(no_pbt).effective is None


def test_statutory_rate_is_the_115baa_rate():
    """22% base + 10% surcharge + 4% cess."""
    assert STATUTORY_TAX_RATE_INDIA == pytest.approx(0.25168)

