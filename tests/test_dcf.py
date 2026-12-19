"""DCF: the cash-flow window, the terminal-growth cap, and the business-type guards.

The window tests use the real filing shape, because the trap is structural: Indian
filings report cash flow semi-annually while labelling ``statement_months`` as 3.
"""

from __future__ import annotations

from datetime import date

import pytest
from concall_intel.schemas.financials import FinancialPeriod

from equity_research.dcf import (
    DCFError,
    UnsupportedBusiness,
    check_business_type,
    check_terminal_growth,
    discounted_cash_flow,
    twelve_months,
)


def _p(day: str, *, cfo=None, capex=None, months=3) -> FinancialPeriod:
    y, m, d = (int(x) for x in day.split("-"))
    period = FinancialPeriod(
        ticker="LUPIN", period_end=date(y, m, d), fy=y + 1, quarter=2,
        cfo=cfo, capex=capex,
    )
    if cfo is not None:
        period.field_months["cfo"] = months
    if capex is not None:
        period.field_months["capex"] = months
    return period


#: The real LUPIN cash-flow pattern: annual at Q4, half-year at Q2, nothing at Q1/Q3.
LUPIN_CASH_FLOW = [
    _p("2026-09-30", cfo=29_062_500_000, capex=6_921_000_000, months=6),
    _p("2026-06-30"),  # Q1: no cash-flow statement
    _p("2026-03-31", cfo=75_456_300_000, capex=20_548_500_000, months=12),
    _p("2025-09-30", cfo=27_888_300_000, capex=5_738_000_000, months=6),
]


# -- the twelve-month window ------------------------------------------------

def test_a_filed_full_year_is_used_directly():
    window = twelve_months(LUPIN_CASH_FLOW, "cfo")
    assert window is not None
    # The year ended 2026-03-31 is exact, so it wins over summing half years.
    assert window.value == pytest.approx(75_456_300_000)
    assert window.periods[0].period_end == date(2026, 3, 31)


def test_window_does_not_add_a_half_year_to_a_full_year():
    """The trap: summing the two most recent periods gives ~2x the truth."""
    window = twelve_months(LUPIN_CASH_FLOW, "cfo")
    naive = 29_062_500_000 + 75_456_300_000
    assert window.value != pytest.approx(naive)
    assert window.value < naive


def test_window_falls_back_to_summing_half_years():
    """With no full year in the set, two half years must be added."""
    half_years = [
        _p("2026-09-30", cfo=29_062_500_000, months=6),
        _p("2026-03-31", cfo=27_888_300_000, months=6),
    ]
    window = twelve_months(half_years, "cfo")
    assert window is not None
    assert window.value == pytest.approx(29_062_500_000 + 27_888_300_000)
    assert window.months == 12


def test_window_returns_none_when_history_is_too_short():
    short = [_p("2026-09-30", cfo=1_000, months=6)]
    assert twelve_months(short, "cfo") is None


def test_window_returns_none_when_the_field_is_absent():
    assert twelve_months(LUPIN_CASH_FLOW, "not_a_field") is None


# -- terminal growth --------------------------------------------------------

def test_terminal_growth_at_the_risk_free_rate_is_allowed():
    check_terminal_growth(0.0537, 0.0537)


def test_terminal_growth_above_the_risk_free_rate_is_refused():
    """A perpetuity growing faster than its discount anchor outgrows the economy."""
    with pytest.raises(DCFError, match="exceeds the risk-free rate"):
        check_terminal_growth(0.08, 0.0537)


def test_negative_terminal_growth_is_refused():
    with pytest.raises(DCFError, match="negative"):
        check_terminal_growth(-0.01, 0.0537)


# -- business type ----------------------------------------------------------

def test_a_bank_is_refused():
    with pytest.raises(UnsupportedBusiness, match="lender"):
        check_business_type("Financial Services", "Banks - Regional")


def test_an_nbfc_is_refused_too():
    """Bajaj Finance is not a bank, but its loans are equally raw material."""
    with pytest.raises(UnsupportedBusiness, match="lender"):
        check_business_type("Financial Services", "Credit Services")


def test_a_cyclical_warns_but_is_allowed():
    warning = check_business_type("Basic Materials", "Steel")
    assert warning is not None
    assert "mid-cycle" in warning


def test_an_ordinary_business_passes_silently():
    assert check_business_type("Healthcare", "Drug Manufacturers") is None


def test_missing_metadata_is_allowed_not_blocked():
    """Refusing to value a company because Yahoo lacks a label is over-correction."""
    assert check_business_type(None, None) is None



# -- the DCF arithmetic -----------------------------------------------------

def _dcf(**overrides):
    args = {
        "base_fcff": 100.0, "wacc": 0.10, "terminal_growth": 0.05,
        "risk_free": 0.06, "years": 5, "growth_rate": 0.0, "shares": 10.0,
    }
    args.update(overrides)
    return discounted_cash_flow(**args)


def test_zero_growth_dcf_matches_the_closed_form():
    """Compared with the formula worked out independently."""
    result = _dcf()
    explicit = sum(100 / 1.10**year for year in range(1, 6))
    terminal = (100 * 1.05 / (0.10 - 0.05)) / 1.10**5
    assert result.enterprise_value == pytest.approx(explicit + terminal)


def test_growth_raises_the_value():
    assert _dcf(growth_rate=0.05).enterprise_value > _dcf(growth_rate=0.0).enterprise_value


def test_higher_wacc_lowers_the_value():
    assert _dcf(wacc=0.12).enterprise_value < _dcf(wacc=0.09).enterprise_value


def test_net_debt_reduces_equity_value_but_not_enterprise_value():
    with_debt, without = _dcf(net_debt=200.0), _dcf()
    assert with_debt.enterprise_value == pytest.approx(without.enterprise_value)
    assert with_debt.equity_value == pytest.approx(without.equity_value - 200.0)


def test_value_per_share_splits_equity_over_shares():
    result = _dcf(shares=10.0, net_debt=0.0)
    assert result.value_per_share == pytest.approx(result.equity_value / 10.0)


def test_no_shares_leaves_per_share_undefined():
    assert _dcf(shares=None).value_per_share is None


def test_terminal_share_is_reported():
    """A DCF dominated by its terminal value is not a forecast; say so."""
    assert 0.0 < _dcf().terminal_share < 1.0


def test_negative_base_fcff_is_refused():
    with pytest.raises(DCFError, match="not positive"):
        _dcf(base_fcff=-1.0)


def test_wacc_at_or_below_terminal_growth_is_refused():
    """The perpetuity has no finite value, so an answer would be fiction."""
    with pytest.raises(DCFError, match="must exceed terminal growth"):
        _dcf(wacc=0.05, terminal_growth=0.05)


def test_terminal_growth_above_risk_free_is_refused_through_the_dcf():
    with pytest.raises(DCFError, match="risk-free rate"):
        _dcf(terminal_growth=0.08, risk_free=0.0537)


def test_absurd_projection_length_is_refused():
    with pytest.raises(DCFError, match="outside 1-40"):
        _dcf(years=60)


def test_cyclical_flag_attaches_a_warning():
    result = _dcf(cyclical=True)
    assert result.warning is not None
    assert "mid-cycle" in result.warning


def test_a_normal_business_carries_no_warning():
    assert _dcf().warning is None
