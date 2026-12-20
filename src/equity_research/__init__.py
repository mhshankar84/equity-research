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
from equity_research.bridge import BridgeError, EquityBridge
from equity_research.capital import (
    STATUTORY_TAX_RATE_INDIA,
    CostOfDebt,
    TaxProfile,
    cost_of_debt,
    tax_profile,
)
from equity_research.dcf import (
    DCFError,
    DCFResult,
    UnsupportedBusiness,
    base_envelope,
    base_year_check,
    check_business_type,
    check_terminal_growth,
    discounted_cash_flow,
    normalised_base,
    twelve_months,
    unit_sanity,
)
from equity_research.exposure import DOMESTIC, RevenueExposure
from equity_research.global_beta import (
    MIN_GLOBAL_PEERS,
    STATUTORY_TAX,
    GlobalBeta,
    GlobalBetaError,
    PeerBetaInput,
    canonical_ticker,
    cash_adjust,
    deduplicate,
    global_beta,
    unlevered_from_peer,
)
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
    earnings_direction,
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
from equity_research.verification import (
    DAMODARAN_ZOMATO,
    DriftReport,
    ParityResult,
    drift_report,
    parity_check,
)

__all__ = [
    "CCIL_URL",
    "DAMODARAN_URL",
    "DAMODARAN_ZOMATO",
    "DOMESTIC",
    "MIN_GLOBAL_PEERS",
    "MIN_PEERS",
    "MULTIPLES",
    "NIFTY_50",
    "SHARES_LINE",
    "STATUTORY_TAX",
    "STATUTORY_TAX_RATE_INDIA",
    "AssumptionsMissing",
    "Beta",
    "BridgeError",
    "CostOfDebt",
    "CountryERP",
    "DCFError",
    "DCFResult",
    "DriftReport",
    "EquityBridge",
    "GSecYield",
    "GlobalBeta",
    "GlobalBetaError",
    "IndiaAssumptions",
    "MultipleComparison",
    "ParityResult",
    "PeerBeta",
    "PeerBetaInput",
    "PeerSetError",
    "RevenueExposure",
    "SourceUnavailable",
    "TaxProfile",
    "UnsupportedBusiness",
    "ValuationUnavailable",
    "balance_frame",
    "base_envelope",
    "base_year_check",
    "build",
    "canonical_ticker",
    "cash_adjust",
    "cash_frame",
    "check_business_type",
    "check_terminal_growth",
    "compare_multiples",
    "cost_of_debt",
    "deduplicate",
    "discounted_cash_flow",
    "drift_report",
    "earnings_direction",
    "fetch_erp",
    "fetch_gsec",
    "fetch_prices",
    "global_beta",
    "income_frame",
    "india_capm",
    "industry_beta",
    "load_assumptions",
    "normalised_base",
    "parity_check",
    "parse_ccil",
    "parse_damodaran",
    "peer_beta",
    "regression_beta",
    "relever_beta",
    "statement_frames",
    "tax_profile",
    "toolkit_kwargs",
    "twelve_months",
    "unit_sanity",
    "unlever_beta",
    "unlevered_from_peer",
    "wacc",
    "yahoo_symbol",
]
