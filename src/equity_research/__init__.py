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
from equity_research.exposure import DOMESTIC, RevenueExposure
from equity_research.india import (
    NIFTY_50,
    india_capm,
    toolkit_kwargs,
    wacc,
    yahoo_symbol,
)
from equity_research.peers import (
    MIN_PEERS,
    MULTIPLES,
    MultipleComparison,
    PeerBeta,
    PeerSetError,
    compare_multiples,
    industry_beta,
    peer_beta,
)
from equity_research.sources import (
    CCIL_URL,
    DAMODARAN_URL,
    CountryERP,
    GSecYield,
    SourceUnavailable,
    fetch_erp,
    fetch_gsec,
    parse_ccil,
    parse_damodaran,
)
from equity_research.valuation import (
    SHARES_LINE,
    ValuationUnavailable,
    build,
)

__all__ = [
    "CCIL_URL",
    "DAMODARAN_URL",
    "DOMESTIC",
    "MIN_PEERS",
    "MULTIPLES",
    "NIFTY_50",
    "SHARES_LINE",
    "STATUTORY_TAX_RATE_INDIA",
    "AssumptionsMissing",
    "Beta",
    "CostOfDebt",
    "CountryERP",
    "GSecYield",
    "IndiaAssumptions",
    "MultipleComparison",
    "PeerBeta",
    "PeerSetError",
    "RevenueExposure",
    "SourceUnavailable",
    "TaxProfile",
    "ValuationUnavailable",
    "balance_frame",
    "build",
    "cash_frame",
    "compare_multiples",
    "cost_of_debt",
    "fetch_erp",
    "fetch_gsec",
    "fetch_prices",
    "income_frame",
    "india_capm",
    "industry_beta",
    "load_assumptions",
    "parse_ccil",
    "parse_damodaran",
    "peer_beta",
    "regression_beta",
    "relever_beta",
    "statement_frames",
    "tax_profile",
    "toolkit_kwargs",
    "unlever_beta",
    "wacc",
    "yahoo_symbol",
]
