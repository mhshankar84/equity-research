"""Cost of debt and tax rate for Indian filings.

Both are inputs to WACC, and both are easy to get silently wrong on Indian
interim filings, in ways that produce plausible numbers rather than errors.

**Balance sheets are semi-annual, not quarterly.** LUPIN's filings carry one at
Q2 and Q4 only; Q1 and Q3 have none. Verified across eight filings:

    2026-03-31 -> 2026-09-30: 6.0 months  (q4 -> q2)
    2025-09-30 -> 2026-03-31: 6.0 months  (q2 -> q4)

So a cost-of-debt that divides quarterly interest by a quarter-end debt balance
is wrong twice over: the interest is a three-month flow measured against a stock,
and the stock is missing in half the periods. Coercing a missing balance to zero -
which ``(x or 0)`` does - reports a company as debt-free in those quarters.

**Tax needs two numbers, not one.** The effective rate (what was actually paid on
the reported PBT) drives near-term FCFF; the statutory rate drives the interest
tax shield on new debt. Using either for both is a common and quiet error.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from concall_intel.schemas.financials import FinancialPeriod

#: Statutory corporate tax rate for a domestic company under section 115BAA
#: (22% + 10% surcharge + 4% cess = 25.168%). Many companies sit here now, but
#: older or ineligible ones may be on 30%, the 15% section 115BAB rate, or MAT
#: under section 115JB. Treat this as a default to be overridden, not a fact.
STATUTORY_TAX_RATE_INDIA = 0.25168

#: A debt balance and the interest it earns must bracket the flow. The real
#: cadence is six months, so the band accepts 6-18: wide enough for the semi-annual
#: gap, narrow enough to reject a same-date pair or a multi-year pair.
_BRACKET_MONTHS = (6, 18)

#: TTM needs four quarters of a flow.
_TTM_QUARTERS = 4

_DAYS_PER_MONTH = 30.4375


@dataclass(frozen=True)
class CostOfDebt:
    """Cost of debt with the inputs that produced it, so it can be checked."""

    rate: float
    interest_ttm: float
    average_debt: float
    opening_date: date
    closing_date: date

    def describe(self) -> str:
        return (
            f"{self.rate:.2%} = interest {self.interest_ttm:,.0f} / "
            f"avg debt {self.average_debt:,.0f} "
            f"({self.opening_date} to {self.closing_date})"
        )


@dataclass(frozen=True)
class TaxProfile:
    """Effective and statutory rates, kept apart because they serve different uses."""

    effective: float | None
    statutory: float
    ttm_tax: float | None
    ttm_pbt: float | None

    def describe(self) -> str:
        effective = f"{self.effective:.2%}" if self.effective is not None else "n/a"
        return f"effective {effective}, statutory {self.statutory:.2%}"


def _has_balance_sheet(period: FinancialPeriod) -> bool:
    """A real balance sheet, not a zero-filled stand-in.

    Requires total assets *and* at least one borrowings line. Q1/Q3 filings carry
    neither, and ``None`` means "not disclosed" - never zero.
    """
    has_borrowings = (
        period.borrowings_current is not None
        or period.borrowings_noncurrent is not None
    )
    return period.total_assets is not None and has_borrowings


def _total_debt(period: FinancialPeriod) -> float:
    return (period.borrowings_current or 0.0) + (period.borrowings_noncurrent or 0.0)


def _months_between(earlier: FinancialPeriod, later: FinancialPeriod) -> float:
    return (later.period_end - earlier.period_end).days / _DAYS_PER_MONTH


def _bracket(
    periods: list[FinancialPeriod],
) -> tuple[FinancialPeriod, FinancialPeriod] | None:
    """The opening and closing balance sheets that bracket a TTM flow.

    Chosen from the snapshots **around the flow window**, not from the extremes of
    the whole set. Taking the outermost pair is what a first attempt did, and with
    four semi-annual snapshots it spans 18 months and always trips the upper bound,
    so cost of debt silently returned ``None`` for every company.

    Preference order: the pair immediately bracketing the TTM window (closing at or
    after the newest flow, opening at or before the oldest), then the most recent
    adjacent pair that still fits the band. ``None`` when nothing fits, which is a
    data gap to report rather than a number to invent.
    """
    snapshots = sorted(
        (p for p in periods if _has_balance_sheet(p)),
        key=lambda p: p.period_end,
    )
    if len(snapshots) < 2:
        return None

    flows = sorted(
        (p for p in periods if p.finance_cost is not None),
        key=lambda p: p.period_end,
        reverse=True,
    )[:_TTM_QUARTERS]
    low, high = _BRACKET_MONTHS

    def fits(opening: FinancialPeriod, closing: FinancialPeriod) -> bool:
        return low <= _months_between(opening, closing) <= high

    if flows:
        newest, oldest = max(p.period_end for p in flows), min(p.period_end for p in flows)
        closings = [s for s in snapshots if s.period_end >= newest]
        openings = [s for s in snapshots if s.period_end <= oldest]
        if closings and openings:
            closing, opening = closings[0], openings[-1]
            if fits(opening, closing):
                return opening, closing

    # Fall back to the most recent adjacent pair that fits the band, so a cache
    # missing the exact bracketing filing still yields a defensible average.
    for earlier, later in reversed(list(pairwise(snapshots))):
        if fits(earlier, later):
            return earlier, later
    return None



def cost_of_debt(periods: list[FinancialPeriod]) -> CostOfDebt | None:
    """Pre-tax cost of debt from TTM interest over average debt.

    ``None`` when it cannot be computed honestly: fewer than four quarters of
    finance cost, or no pair of balance sheets six to eighteen months apart.
    Returning ``None`` rather than zero matters - a missing balance sheet read as
    zero debt makes a levered company look debt-free and collapses its WACC.
    """
    flows = [p for p in periods if p.finance_cost is not None]
    if len(flows) < _TTM_QUARTERS:
        return None
    bracket = _bracket(periods)
    if bracket is None:
        return None

    recent = sorted(flows, key=lambda p: p.period_end, reverse=True)[:_TTM_QUARTERS]
    interest_ttm = sum(p.finance_cost or 0.0 for p in recent)

    opening, closing = bracket
    average_debt = (_total_debt(opening) + _total_debt(closing)) / 2
    if average_debt <= 0:
        # Genuinely debt-free is possible, but then a cost of debt is undefined
        # rather than zero; the caller should use no debt weight at all.
        return None

    rate = interest_ttm / average_debt
    if not 0 <= rate <= 1:
        # Interest above the average balance means the bracket or the units are
        # wrong, so refuse it instead of returning a 250% cost of debt.
        return None
    return CostOfDebt(
        rate=rate,
        interest_ttm=interest_ttm,
        average_debt=average_debt,
        opening_date=opening.period_end,
        closing_date=closing.period_end,
    )


#: Above this, a cost of debt is more likely a denominator problem than a real
#: borrowing rate: on 21 Dec 2026 the Indian 10-year G-Sec is ~7%, so a mid-cap
#: manufacturer paying several hundred basis points over that is unusual. It is
#: not impossible - a distressed borrower or a heavy bill-discounting book can
#: get there - so this warns rather than refuses.
IMPLAUSIBLE_DEBT_RATE = 0.12


def debt_rate_note(cost: CostOfDebt, periods: list[FinancialPeriod]) -> str | None:
    """Explain a cost of debt too high to be the rate on the borrowings shown.

    The rate divides trailing finance cost by the average of two balance-sheet
    dates. When the interest is consistent but the rate is not plausible, the
    denominator is the suspect: Indian filings separate ``borrowings_current``
    and ``borrowings_noncurrent`` from bill discounting, working-capital demand
    loans and acceptances, and companies finance a lot of inventory through the
    latter. Those flows pay interest that lands in finance cost without appearing
    in either borrowings line.

    SSWL shows this plainly. Its finance cost is about Rs 32cr every quarter -
    Rs 127cr a year - against roughly Rs 870cr of reported borrowings, which
    arithmetically is 14.6%. At a market 9% the same interest implies Rs 1,410cr
    of facilities. The gap is off-balance-sheet working-capital finance, not a
    punitive borrowing rate.

    The note deliberately does not substitute a rate. Guessing which figures are
    real is worse than flagging the one that is not, because the resulting WACC
    would silently move a DCF by more than a percentage point.
    """
    if cost.rate <= IMPLAUSIBLE_DEBT_RATE:
        return None

    implied_at_9 = cost.interest_ttm / 0.09
    return (
        f"cost of debt is {cost.rate:.1%}: finance cost {cost.interest_ttm:,.0f} "
        f"against average borrowings of {cost.average_debt:,.0f}. At a market 9% "
        f"that interest implies roughly {implied_at_9:,.0f} of facilities, so the "
        "excess is probably bill discounting or working-capital lines that pay "
        "interest without sitting in the borrowings lines. Override with "
        "Rf + credit spread to see how much of the DCF this drives"
    )


def tax_profile(
    periods: list[FinancialPeriod],
    *,
    statutory: float = STATUTORY_TAX_RATE_INDIA,
) -> TaxProfile:
    """Effective (TTM tax / TTM PBT) and statutory tax rates.

    The effective rate is ``None`` when PBT is not disclosed or is not positive: a
    loss-making window produces a meaningless ratio, and substituting the statutory
    rate would overstate near-term cash taxes.
    """
    taxes = [p for p in periods if p.tax is not None]
    profits = [p for p in periods if p.pbt is not None]
    if len(taxes) < _TTM_QUARTERS or len(profits) < _TTM_QUARTERS:
        return TaxProfile(None, statutory, None, None)

    recent_tax = sorted(taxes, key=lambda p: p.period_end, reverse=True)[:_TTM_QUARTERS]
    recent_pbt = sorted(profits, key=lambda p: p.period_end, reverse=True)[
        :_TTM_QUARTERS
    ]
    ttm_tax = sum(p.tax or 0.0 for p in recent_tax)
    ttm_pbt = sum(p.pbt or 0.0 for p in recent_pbt)

    if ttm_pbt <= 0:
        return TaxProfile(None, statutory, ttm_tax, ttm_pbt)

    effective = ttm_tax / ttm_pbt
    # A negative or absurd effective rate means the periods do not line up;
    # report the raw inputs but no rate.
    if not 0 <= effective <= 0.6:
        return TaxProfile(None, statutory, ttm_tax, ttm_pbt)
    return TaxProfile(effective, statutory, ttm_tax, ttm_pbt)

