"""equity-research: valuation tooling over concall-intelligence's XBRL statements.

The valuation maths is FinanceToolkit's (JerBouma/FinanceToolkit, MIT). What this
package adds is the data: FinanceToolkit defaults to Yahoo, which returns little
for Indian mid-caps, whereas concall-intelligence already parses the exchange's
own Ind AS XBRL. :mod:`equity_research.adapter` turns those statements into the
frames FinanceToolkit accepts, and :mod:`equity_research.valuation` drives it.
"""

from equity_research.adapter import (
    balance_frame,
    cash_frame,
    income_frame,
    statement_frames,
)
from equity_research.assumptions import (
    AssumptionsMissing,
    IndiaAssumptions,
    load_assumptions,
)
from equity_research.beta import (
    Beta,
    fetch_prices,
    regression_beta,
    relever_beta,
    unlever_beta,
)
from equity_research.capital import (
    STATUTORY_TAX_RATE_INDIA,
    CostOfDebt,
    TaxProfile,
    cost_of_debt,
    tax_profile,
)
from equity_research.india import (
    INDIA_10Y_G_SEC,
    NIFTY_50,
    india_capm,
    toolkit_kwargs,
    wacc,
    yahoo_symbol,
)
from equity_research.valuation import (
    SHARES_LINE,
    ValuationUnavailable,
    build,
)

__all__ = [
    "INDIA_10Y_G_SEC",
    "NIFTY_50",
    "SHARES_LINE",
    "STATUTORY_TAX_RATE_INDIA",
    "AssumptionsMissing",
    "Beta",
    "CostOfDebt",
    "IndiaAssumptions",
    "TaxProfile",
    "ValuationUnavailable",
    "balance_frame",
    "build",
    "cash_frame",
    "cost_of_debt",
    "fetch_prices",
    "income_frame",
    "india_capm",
    "load_assumptions",
    "regression_beta",
    "relever_beta",
    "statement_frames",
    "tax_profile",
    "toolkit_kwargs",
    "unlever_beta",
    "wacc",
    "yahoo_symbol",
]
