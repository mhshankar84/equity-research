"""Convert concall-intelligence XBRL periods into FinanceToolkit statement frames.

`FinancialPeriod <concall-intel>` carries our taxonomy field names
(``revenue``, ``pat``, ``cfo``). FinanceToolkit works in its own generic line-item
names and expects a specific frame shape, both verified against FinanceToolkit
2.4.5 rather than assumed:

* **Two index levels**, ticker then line item. FinanceToolkit raises
  ``ValueError`` without the ticker level; ``pd.concat({ticker: frame})`` adds it.
* **Periods as columns**, as datetimes. They are read back as ``pd.Period``.
* **Descending order works** - FinanceToolkit sorts - and most-recent-first is
  what a human reading the frame expects.

Because the line items are named in FinanceToolkit's own vocabulary, the
``normalization/`` CSVs are not needed. That is deliberate: they exist to map an
unfamiliar vocabulary onto theirs, and this adapter can just emit theirs.
"""

from __future__ import annotations

import pandas as pd
from concall_intel.schemas.financials import FinancialPeriod, FinancialSeries

#: Our field name -> the FinanceToolkit line item it becomes.
#:
#: Only fields FinanceToolkit actually reads are listed. An unrecognised label
#: would put a row in the frame that no ratio could use.
INCOME_ITEMS: dict[str, str] = {
    "revenue": "Revenue",
    "raw_material_cost": "Cost of Goods Sold",
    "depreciation": "Depreciation and Amortization",
    "finance_cost": "Interest Expense",
    "tax": "Income Tax Expense",
    "pat": "Net Income",
}

BALANCE_ITEMS: dict[str, str] = {
    "cash": "Cash and Cash Equivalents",
    "trade_receivables": "Accounts Receivable",
    "inventories": "Inventory",
    "ppe": "Property, Plant and Equipment",
    "cwip": "Capital Work in Progress",
    "total_assets": "Total Assets",
    "current_liabilities": "Total Current Liabilities",
    "trade_payables": "Accounts Payable",
    "borrowings_current": "Short Term Debt",
    "borrowings_noncurrent": "Long Term Debt",
    # FinanceToolkit's ratio engine checks for this exact label ("Total
    # Shareholder Equity"), not "Total Equity", when computing dirty surplus and
    # other equity-based measures.
    "equity": "Total Shareholder Equity",
}

CASH_ITEMS: dict[str, str] = {
    "cfo": "Operating Cash Flow",
    "capex": "Capital Expenditure",
    "dividends_paid": "Dividends Paid",
}

#: Share count goes on the **income statement**, as a weighted-average line.
#:
#: There is no ``statistics=`` argument to ``Toolkit()`` - its signature takes only
#: ``income``, ``balance`` and ``cash``. FinanceToolkit reads shares from the income
#: statement under these two names (per its ``normalization/income.csv``:
#: ``weightedAverageShsOut`` / ``weightedAverageShsOutDil``), and falls back to the
#: basic line when the diluted one is absent.
SHARES_LABEL = "Weighted Average Shares"
SHARES_DILUTED_LABEL = "Weighted Average Shares Diluted"



def _frame(
    periods: list[FinancialPeriod],
    mapping: dict[str, str],
    *,
    ticker: str,
) -> pd.DataFrame:
    """One statement as FinanceToolkit wants it: items x periods, ticker level 0.

    ``None`` is dropped rather than filled. A company that files no inventory must
    present no inventory row, not a zero one - a zero is a real balance and would
    be read as such.
    """
    if not periods:
        return pd.DataFrame()

    # Most recent first, the conventional order for a statement.
    ordered = sorted(periods, key=lambda p: p.period_end, reverse=True)
    columns = pd.to_datetime([p.period_end for p in ordered])

    data: dict[str, list[float | None]] = {}
    for field, label in mapping.items():
        values = [getattr(p, field, None) for p in ordered]
        if all(v is None for v in values):
            # No period discloses this line; an all-empty row carries no meaning.
            continue
        data[label] = values

    if not data:
        return pd.DataFrame()

    frame = pd.DataFrame(data, index=columns).T
    frame.index.name = "line_item"
    frame.columns.name = "period"
    return pd.concat({ticker: frame})


def income_frame(series: FinancialSeries, *, ticker: str | None = None) -> pd.DataFrame:
    """Income statement for FinanceToolkit's ``income=`` argument.

    The weighted-average share row is appended here rather than kept in its own
    frame, because ``Toolkit()`` has no ``statistics=`` argument and reads shares
    off the income statement. Without it, every per-share output and the reverse
    DCF have no denominator.
    """
    label = ticker or series.ticker
    frame = _frame(series.periods, INCOME_ITEMS, ticker=label)
    shares = _share_row(series)
    if shares is None:
        return frame
    if frame.empty:
        # Shares alone are still worth passing, but an income statement of nothing
        # but a share count would make every ratio meaningless.
        return pd.DataFrame()
    # Build the combined frame from values rather than pd.concat: concatenating a
    # frame with a Series whose index has a different name mixes str and Timestamp
    # labels, and FinanceToolkit then cannot order the columns.
    body = frame.droplevel(0)
    rows = {name: list(body.loc[name]) for name in body.index}
    rows[SHARES_LABEL] = list(shares)
    combined = pd.DataFrame(rows, index=body.columns).T
    combined.index.name = "line_item"
    combined.columns.name = "period"
    return pd.concat({label: combined})


def _share_row(series: FinancialSeries) -> pd.Series | None:
    """Weighted-average shares per period, or ``None`` when no period has one.

    Taken through :meth:`FinancialPeriod.shares_from_equity`, which divides
    *share capital* - never total equity - by face value, because total equity is
    reserves-inclusive and would overstate the count by orders of magnitude (260x
    for LUPIN). Falls back to the already-derived
    :attr:`FinancialPeriod.shares_outstanding`.
    """
    if not series.periods:
        return None
    ordered = sorted(series.periods, key=lambda p: p.period_end, reverse=True)
    values = [p.shares_from_equity() or p.shares_outstanding for p in ordered]
    if all(v is None for v in values):
        return None
    return pd.Series(values, index=pd.to_datetime([p.period_end for p in ordered]),
                     name=SHARES_LABEL)


def balance_frame(series: FinancialSeries, *, ticker: str | None = None) -> pd.DataFrame:
    """Balance sheet for FinanceToolkit's ``balance=`` argument."""
    return _frame(series.periods, BALANCE_ITEMS, ticker=ticker or series.ticker)


def cash_frame(series: FinancialSeries, *, ticker: str | None = None) -> pd.DataFrame:
    """Cash flow statement for FinanceToolkit's ``cash=`` argument."""
    return _frame(series.periods, CASH_ITEMS, ticker=ticker or series.ticker)



def statement_frames(
    series: FinancialSeries, *, ticker: str | None = None
) -> dict[str, pd.DataFrame]:
    """Every frame FinanceToolkit accepts, keyed by its keyword argument name.

    Only ``income``, ``balance`` and ``cash`` exist as arguments - there is no
    ``statistics=``. Blank frames are omitted, so a series with no cash-flow data
    does not pass ``cash=`` at all rather than passing an empty frame.

    ``ticker`` overrides the index label. **Pass the same symbol you give
    ``Toolkit(tickers=[...])``** — a mismatch (``"LUPIN"`` frames against a
    ``"LUPIN.NS"`` toolkit) makes FinanceToolkit return *empty statements with no
    warning*, silently discarding every figure. Since prices require the
    ``.NS`` suffix and our XBRL uses the bare code, this is the normal case rather
    than an edge case; :func:`equity_research.india.yahoo_symbol` produces the
    symbol, and passing it here keeps the two in step.
    """
    label = ticker or series.ticker
    frames = {
        "income": income_frame(series, ticker=label),
        "balance": balance_frame(series, ticker=label),
        "cash": cash_frame(series, ticker=label),
    }
    return {name: frame for name, frame in frames.items() if not frame.empty}

