"""MCP server: Indian equity valuation for a local agent client.

Run it with ``equity-mcp`` (stdio, what a desktop client spawns) or
``equity-mcp --transport http --port 8080`` for a long-lived endpoint.

Design rules
------------
**stdout belongs to the protocol.** MCP's stdio transport writes JSON-RPC frames to
stdout, so a stray ``print`` - or a library that logs there - corrupts the stream and
the client sees a server that connects but never answers. Every diagnostic here goes
to stderr, and the ``_quiet`` context manager redirects anything a dependency prints.

**Every result carries its provenance.** A rate without its date is a rumour: the
risk-free rate is quoted with the G-Sec it came from and the default spread removed,
the ERP with its mature/country split, and each payload with the age of the
assumptions behind it. An agent quoting a number cannot help but see how old it is.

**Refusals are data, not errors.** Where a valuation genuinely cannot be made - a
bank, a base year of negative cash flow - the tool returns ``ok: false`` with a
reason rather than raising, so a caller can branch instead of catching.

**Capabilities, not a wrapper.** These tools compute; they do not shell out to the
CLI. A tool that quietly ran a subprocess would be unusable in a sandbox.
"""

from __future__ import annotations

import logging
import os
import sys
from contextlib import contextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer

from equity_research.assumptions import AssumptionsMissing, load_assumptions
from equity_research.dcf import (
    DCFError,
    UnsupportedBusiness,
    check_business_type,
    classify_wacc_materiality,
    resolve_wacc,
    wacc_sensitivity,
)
from equity_research.formatting import crore
from equity_research.valuation import ValuationUnavailable

#: Raised when the exchange has no consolidated filing for a symbol - an answer
#: rather than a fault, and the usual result of passing a company name where a
#: ticker was expected.
try:
    from concall_intel.ingestion.financials import FinancialsUnavailable
except ImportError:  # pragma: no cover - the dependency is mandatory in practice
    class FinancialsUnavailable(RuntimeError):
        """Placeholder so the tool wrappers import without concall_intel."""

mcp = MCPServer(
    name="equity-research",
    version="0.1.0",
    instructions=(
        "Indian equity valuation from the exchange's own XBRL. Cost of capital is "
        "built from a clean risk-free rate (G-Sec less India's sovereign default "
        "spread) and a country-risk-adjusted ERP. Every response reports its "
        "provenance and the age of its assumptions; a stale figure is labelled as "
        "such rather than hidden. Tools refuse rather than guess: a bank is not "
        "valued on FCFF, and a negative cash flow base is not given an enterprise "
        "value."
    ),
)


def _log(message: str) -> None:
    """Diagnostics go to stderr; stdout carries MCP frames and must stay clean."""
    print(message, file=sys.stderr, flush=True)


#: Tools catch broadly, because a raised exception would kill the stdio stream and
#: take the session with it. The cost of that breadth is that the traceback is lost
#: the moment the reason string is returned - "InvalidURL" with no line number sent
#: a debugging session through the proxy, the environment and the symbol resolver
#: before the real call site turned up. Every caught exception is logged in full
#: here instead, so the payload can stay terse and the detail survives.
_logger = logging.getLogger("equity_research")


def _configure_logging() -> None:
    """Set this module's level and let records propagate to the host's handler.

    The MCP runtime already installs a stderr handler on the root logger (a
    RichHandler, via ``mcp.server.mcpserver.utilities.logging``). Adding a second
    handler here prints every line twice, once in each format. So this only sets
    the level: stderr routing, formatting and redirection stay with the host,
    which is also what lets a test's ``caplog`` or an embedder's own handler see
    these records.

    ``EQUITY_LOG_LEVEL`` raises the level when a session needs the noise back.
    stderr is the only safe destination because stdout carries MCP frames.
    """
    _logger.setLevel(os.environ.get("EQUITY_LOG_LEVEL", "INFO").upper())
    _logger.propagate = True


def _sanitise_no_proxy() -> None:
    """Drop bracketed IPv6 entries from ``NO_PROXY``, which httpx cannot parse.

    OpenWork launches the server with ``NO_PROXY=localhost,127.0.0.1,::1,[::1]``.
    ``httpx.Client`` reads that through ``trust_env`` and splits each entry on the
    last ``:``, so ``[::1]`` becomes host ``[`` and port ``:1]``. The client raises
    ``httpx.InvalidURL: Invalid port: ':1]'`` **at construction**, before any
    request, which is why every XBRL-backed tool failed with no network involved.

    The bracketed form is redundant: ``::1`` already appears unbracketed in the
    same list and covers the same address. Removing it is the narrowest change that
    makes the variable parseable, and it is a no-op when the variable is absent or
    already clean.
    """
    raw = os.environ.get("NO_PROXY") or os.environ.get("no_proxy")
    if not raw:
        return
    entries = [e.strip() for e in raw.split(",") if e.strip()]
    kept = [e for e in entries if not (e.startswith("[") and e.endswith("]"))]
    if len(kept) == len(entries):
        return
    cleaned = ",".join(kept)
    os.environ["NO_PROXY"] = cleaned
    os.environ["no_proxy"] = cleaned
    dropped = sorted(set(entries) - set(kept))
    _logger.warning(
        "dropped %s from NO_PROXY: httpx reads the bracketed IPv6 form as a port "
        "and refuses to build a client (Invalid port)",
        ", ".join(dropped),
    )




def _refuse(tool: str, exc: Exception, *, expected: bool = False) -> dict[str, Any]:
    """Log a caught exception and build the ``ok: False`` payload.

    ``expected`` marks the refusals the domain raises on purpose - no XBRL filed, a
    bank asked for an FCFF, a missing assumption. They are a normal answer, so they
    log at ``INFO`` without a traceback. Anything else is a defect and logs at
    ``ERROR`` with the traceback attached, because the payload returned to the
    caller carries only the message.
    """
    _configure_logging()
    if expected:
        _logger.info("%s refused: %s: %s", tool, type(exc).__name__, exc)
    else:
        _logger.error(
            "%s failed: %s: %s", tool, type(exc).__name__, exc, exc_info=exc
        )
    return {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}



@contextmanager
def _quiet():
    """Silence libraries that write to stdout, which would corrupt the stream.

    yfinance and FinanceToolkit both log progress freely. Under stdio any of that
    reaching stdout breaks the protocol, so it is redirected for the duration of a
    tool call.

    Only *other* loggers are muted. ``logging.disable`` is process-wide and would
    swallow this module's own records too, including the refusal logged by
    :func:`_refuse` while inside the block - which is exactly when it is needed.
    """
    saved = sys.stdout
    sys.stdout = sys.stderr
    noisy = [
        name for name in logging.root.manager.loggerDict
        if not name.startswith("equity_research")
    ]
    previous = {name: logging.getLogger(name).level for name in noisy}
    for name in noisy:
        logging.getLogger(name).setLevel(logging.ERROR)
    try:
        yield
    finally:
        sys.stdout = saved
        for name, level in previous.items():
            logging.getLogger(name).setLevel(level)


def _assumption_payload() -> dict[str, Any]:
    """The assumptions, their derivation, and how stale they are."""
    loaded = load_assumptions()
    risk_free = loaded.risk_free
    return {
        "ok": True,
        "risk_free": {
            "clean": risk_free.clean,
            "gsec": risk_free.raw,
            "default_spread": risk_free.default_spread,
            "source": risk_free.source,
            "derivation": risk_free.describe(),
        },
        "equity_risk_premium": {
            "total": loaded.erp,
            "source": loaded.erp_source,
        },
        "as_of": loaded.as_of.isoformat(),
        "age_days": loaded.age_days,
        "stale": loaded.is_stale,
        "note": (
            "The clean rate is the G-Sec less India's sovereign default spread. "
            "Using the raw G-Sec instead double-counts sovereign risk, since the "
            "country premium is already inside the ERP."
        ),
    }


@mcp.tool()
def get_assumptions() -> dict[str, Any]:
    """Current risk-free rate and equity risk premium, with their provenance.

    The risk-free rate is **clean**: the G-Sec yield less India's rating-based
    sovereign default spread. Check ``stale`` and ``age_days`` before relying on
    it; the underlying figures are refreshed manually.
    """
    with _quiet():
        try:
            return _assumption_payload()
        except AssumptionsMissing as exc:
            return _refuse("get_assumptions", exc, expected=True)


@mcp.tool()
def cost_of_capital(
    ticker: str, exchange: str = "NSE", basis: str = "consolidated"
) -> dict[str, Any]:
    """Cost of equity and WACC for an Indian company.

    Uses a weekly regression beta against the Nifty, the company's own effective
    and statutory tax rates, and its cost of debt from trailing interest over
    average debt. A beta with a low r-squared is reported as weak rather than
    hidden, since it is only weakly determined.

    Args:
        ticker: NSE symbol without an exchange suffix, e.g. ``LUPIN``
        exchange: ``NSE`` only; BSE is not implemented
        basis: ``consolidated`` (default, the group accounts) or ``standalone``.
            A company with no subsidiaries files standalone only - every one of
            MACPOWER's seven NSE filings says ``Standalone`` - and asking for
            consolidated refuses with "no consolidated XBRL" even though the data
            exists. Pass ``standalone`` for those; the payload says which basis it
            used, because standalone excludes subsidiaries and joint ventures.
    """
    with _quiet():
        try:
            return _cost_of_capital(ticker, exchange, basis)
        except (AssumptionsMissing, ValuationUnavailable, FinancialsUnavailable) as exc:
            # A symbol with no filing on this basis is an answer, not a fault; the
            # commonest causes are a company name where a ticker was expected, or
            # a standalone-only filer asked for consolidated accounts.
            return _refuse("cost_of_capital", exc, expected=True)
        except Exception as exc:  # noqa: BLE001 - a tool must not crash the stream
            # An unknown ticker, a network fault, a malformed filing: the caller
            # gets a reason rather than a broken transport, and the traceback goes
            # to the log rather than being dropped with the exception.
            return _refuse("cost_of_capital", exc)


def _cost_of_capital(ticker: str, exchange: str, basis: str = "consolidated") -> dict[str, Any]:
    import yfinance as yf
    from concall_intel.ingestion.financials import fetch_xbrl_periods

    from equity_research.beta import fetch_prices, regression_beta
    from equity_research.capital import cost_of_debt, tax_profile
    from equity_research.india import india_capm, yahoo_symbol

    assumptions = load_assumptions()
    symbol = yahoo_symbol(ticker, exchange=exchange)
    periods = fetch_xbrl_periods(ticker.upper(), limit=8, basis=basis)

    stock, index = fetch_prices(symbol, frequency="W", years=5)
    beta = regression_beta(stock, index, frequency="W", benchmark="^NSEI")

    cod = cost_of_debt(periods)
    tax = tax_profile(periods)
    cost_of_equity = india_capm(
        risk_free=assumptions.risk_free,
        beta=beta.value,
        equity_risk_premium=assumptions.erp,
    )

    info = yf.Ticker(symbol).info
    equity_value = info.get("marketCap")
    gearing = (info.get("totalDebt") or 0) / equity_value if equity_value else 0.0
    debt_value = equity_value * gearing if equity_value else 0.0

    # Same rule as the DCF: a missing cost of debt is either measured, disclosed
    # as an estimate, or reported as unavailable. It is never silently set to zero
    # and never replaced by the cost of equity.
    wacc_resolution = resolve_wacc(
        cost_of_equity=cost_of_equity,
        cost_of_debt=None if cod is None else cod.rate,
        equity_value=equity_value,
        debt_value=debt_value,
        tax_rate=tax.statutory,
    )
    capital = wacc_resolution.rate

    return {
        "ok": True,
        "ticker": ticker.upper(),
        "symbol": symbol,
        # Which accounts these figures came from. A standalone number excludes
        # subsidiaries and joint ventures, so a reader comparing it with a group
        # consolidated figure would be comparing two different things.
        "basis": basis,
        "cost_of_equity": cost_of_equity,
        "wacc": capital,
        # A null WACC is a finding, not a blank: the tool says which inputs were
        # missing and whether the rate may be used at all.
        "wacc_status": wacc_resolution.status,
        "wacc_note": wacc_resolution.reason,
        "wacc_assumption": wacc_resolution.assumption,
        "wacc_usable": wacc_resolution.is_usable,
        "debt_weight": wacc_resolution.debt_weight,
        # Separate from the status above: how much the approximation matters. A
        # "low" here does not upgrade "estimated" to "calculated".
        "assumption_materiality": classify_wacc_materiality(
            status=wacc_resolution.status,
            sensitivity=wacc_sensitivity(
                cost_of_equity=cost_of_equity,
                equity_value=equity_value,
                debt_value=debt_value,
                tax_rate=tax.statutory,
            ),
        ).as_dict(),
        "cost_of_equity_is_not_wacc": (
            "cost of equity is not a substitute for WACC; a levered business is "
            "valued at the weighted average cost of capital"
        ),
        "beta": {
            "value": beta.value,
            "r_squared": beta.r_squared,
            "observations": beta.observations,
            "weak_fit": beta.is_weak,
            "benchmark": beta.benchmark,
        },
        "cost_of_debt": None if cod is None else cod.rate,
        "tax": {
            "effective": tax.effective,
            "statutory": tax.statutory,
        },
        "assumptions": {
            "risk_free_clean": assumptions.risk_free.clean,
            "erp": assumptions.erp,
            "as_of": assumptions.as_of.isoformat(),
            "age_days": assumptions.age_days,
            "stale": assumptions.is_stale,
        },
        "caveats": [
            note
            for note in (
                # "omitted" was wrong once the immaterial-debt approximation
                # existed: the rate is present, it is just not measured. The
                # caveat must match what wacc_status says, or a reader sees a
                # number beside a sentence claiming there is none.
                None if cod is not None else (
                    f"cost of debt not observable; WACC is {wacc_resolution.status}, "
                    "not calculated"
                    if wacc_resolution.is_usable
                    else "cost of debt not observable; WACC unavailable"
                ),
                "beta is weakly determined (low r-squared)"
                if beta.is_weak
                else None,
            )
            if note
        ],
    }



@mcp.tool()
def dcf(
    ticker: str,
    growth_rate: float,
    terminal_growth: float,
    years: int = 10,
    exchange: str = "NSE",
    base: str = "latest",
    basis: str = "consolidated",
) -> dict[str, Any]:
    """Discounted cash flow on free cash flow to the firm.

    Refuses rather than guesses: a lender (bank, NBFC) is declined outright because
    debt is raw material for it, and a negative cash-flow base is declined because
    an enterprise value from it would be fiction. Cyclicals are valued with a
    mid-cycle margin warning attached.

    Terminal growth is capped at the clean risk-free rate. A perpetuity growing
    faster than the rate it is discounted at outgrows the economy it sells into.

    **A volatile base year does not support a single target price.** When the filed
    full years disagree by more than half their average, the payload carries
    ``value_per_share_envelope`` - the per-share value from the trough, average and
    peak year - and ``base_year_note`` explains why. Quote the envelope, never one
    number from it. SSWL spans Rs 123-269/share on the same discount rate purely
    from the choice of base year.

    Args:
        ticker: NSE symbol, e.g. ``LUPIN``
        growth_rate: annual FCFF growth over the explicit forecast, as a decimal
        terminal_growth: perpetual growth after the forecast, as a decimal
        years: explicit forecast length, 1-40
        exchange: ``NSE`` only
        base: ``latest`` (grow the most recent filed full year; the default and
            unchanged behaviour) or ``average`` (grow the mean of the filed full
            years, the standard mid-cycle normalisation)
        basis: ``consolidated`` (default) or ``standalone``. Use ``standalone`` for
            a company that files no consolidated accounts - APSEZ-scale groups
            aside, many small caps file standalone only - otherwise the tool
            refuses with "no consolidated XBRL" while the data exists. Standalone
            excludes subsidiaries and joint ventures, so the resulting value is of
            the standalone entity only.
    """
    with _quiet():
        try:
            return _dcf(
                ticker, growth_rate, terminal_growth, years, exchange, base, basis
            )
        except (AssumptionsMissing, DCFError, UnsupportedBusiness,
                ValuationUnavailable, FinancialsUnavailable) as exc:
            return _refuse("dcf", exc, expected=True)
        except Exception as exc:  # noqa: BLE001 - a tool must not crash the stream
            return _refuse("dcf", exc)


def _dcf_without_wacc(
    *,
    ticker: str,
    basis: str,
    reason: str,
    cost_of_equity: float,
    debt_weight: float,
    periods,
    assumption,
    base_fcff: float,
    growth_rate: float,
    terminal_growth: float,
    years: int,
) -> dict[str, Any]:
    """What a DCF can honestly say when there is no discount rate.

    It cannot say what the business is worth, because value *is* the discounted
    cash flow and the discount rate is missing. So this returns no
    ``value_per_share``, no ``upside`` and no envelope - every field a reader
    might mistake for a valuation is absent or explicitly ``None``.

    What it does return is the undiscounted projection: the cash-flow path the
    caller's assumptions imply, with no price attached. That is a legitimate
    thing to look at - it shows what the business has to do to justify any given
    value - as long as it is labelled illustrative, which it is, in
    ``valuation_status``, ``warning`` and ``illustrative_projections``.
    """
    from equity_research.dcf import twelve_months

    # Undiscounted projection on the same base and growth rate the DCF would have
    # used. Deliberately not discounted: a discount rate here is exactly the thing
    # that is missing, and using one would produce the valuation this function
    # exists to withhold.
    projections = [base_fcff * (1 + growth_rate) ** year for year in range(1, years + 1)]
    cfo = twelve_months(periods, "cfo")
    capex = twelve_months(periods, "capex")

    return {
        "ok": False,
        "valuation_status": "unavailable",
        "ticker": ticker.upper(),
        "basis": basis,
        "reason": (
            f"WACC could not be established: {reason}. A DCF is the discounted cash "
            "flow, so without a defensible discount rate there is no valuation - only "
            "cash-flow projections whose rate of return is unknown."
        ),
        # Stated explicitly so no downstream reader has to infer it from absence.
        "valid_for_investment_decision": False,
        "value_per_share": None,
        "value_per_share_envelope": None,
        "upside": None,
        "wacc": None,
        "wacc_status": "unavailable",
        # Reported as undetermined, never low: a rate that does not exist cannot be
        # made usable by showing a hypothetical one would have mattered little.
        "assumption_materiality": {
            "level": "undetermined",
            "wacc_spread_bp": None,
            "value_spread_pct": None,
            "value_assessed": False,
            "basis": "WACC is unavailable, so there is no rate whose sensitivity exists",
            "note": (
                "Materiality is not assessed for an unavailable WACC. A narrow spread "
                "cannot make a rate that does not exist usable, and no scenario makes "
                "this valuation valid."
            ),
        },
        "cost_of_equity": cost_of_equity,
        "debt_weight": debt_weight,
        # Why cost of equity is present but not used as the discount rate: for a
        # levered company it understates the required return, and substituting it
        # is the specific error this guard exists to prevent.
        "cost_of_equity_note": (
            "cost of equity is reported for context only. It is not a substitute for "
            "WACC: an FCFF DCF must be discounted at the weighted average cost of "
            "capital, and using the cost of equity would overstate the value of a "
            "levered business."
        ),
        "illustrative_projections": {
            "labelled": "ILLUSTRATIVE - not a valuation",
            "note": (
                "undiscounted FCFF on the same base and growth rate the DCF would "
                "have used; no discount rate is applied because none could be "
                "established"
            ),
            "base_fcff_cr": crore(base_fcff),
            "growth_rate": growth_rate,
            "terminal_growth": terminal_growth,
            "years": years,
            "path_cr": [crore(v) for v in projections],
            "window_rupees": {
                "cfo": None if cfo is None else cfo.value,
                "capex": None if capex is None else capex.value,
            },
        },
        "what_would_make_this_valuable": [
            "a filed interest expense covering twelve months, so cost of debt is measurable",
            "a debt schedule showing the rate paid, if the XBRL omits finance cost",
        ],
        "assumptions": {
            "risk_free_clean": assumption.risk_free.clean,
            "erp": assumption.erp,
            "as_of": assumption.as_of.isoformat(),
            "stale": assumption.is_stale,
        },
        "warning": (
            "No valuation is reported. The cash-flow path is illustrative and is not "
            "a fair value, a target price, or a basis for an investment decision."
        ),
    }


def _dcf(
    ticker: str,
    growth_rate: float,
    terminal_growth: float,
    years: int,
    exchange: str,
    base: str = "latest",
    basis: str = "consolidated",
) -> dict[str, Any]:
    import yfinance as yf
    from concall_intel.ingestion.financials import fetch_xbrl_periods

    from equity_research.beta import fetch_prices, regression_beta
    from equity_research.capital import cost_of_debt, debt_rate_note, tax_profile
    from equity_research.dcf import (
        base_envelope,
        base_year_check,
        discounted_cash_flow,
        market_cap_agrees,
        normalised_base,
        price_to_sales_agrees,
        resolve_wacc,
        twelve_months,
        unit_sanity,
    )
    from equity_research.formatting import crore, rupee_crore_agrees
    from equity_research.india import india_capm, yahoo_symbol

    symbol = yahoo_symbol(ticker, exchange=exchange)
    info = yf.Ticker(symbol).info

    # Refuse a lender before doing any work, so the reason is unambiguous.
    check_business_type(info.get("sector"), info.get("industry"))

    assumptions = load_assumptions()
    periods = fetch_xbrl_periods(ticker.upper(), limit=8, basis=basis)

    cfo = twelve_months(periods, "cfo")
    capex = twelve_months(periods, "capex")
    if cfo is None or capex is None:
        return {
            "ok": False,
            "reason": (
                "no twelve-month cash-flow window; Indian filings report cash flow "
                "semi-annually, so at least a full year or two half-years are needed"
            ),
        }
    window_fcff = cfo.value - capex.value

    # Every annual FCFF in the filed history, for the base-year guard. A company
    # whose free cash flow halved and then doubled gives a very different answer
    # depending on which year is projected, and the model has no way to know it
    # picked a trough.
    fcff_history = [
        p.cfo - p.capex
        for p in sorted(periods, key=lambda x: x.period_end)
        if p.cfo is not None and p.capex is not None and p.months_for("cfo") == 12
    ]

    # Which base the model grows. ``latest`` is the historical behaviour and stays
    # the default so no existing caller's answer moves; ``average`` is the mid-cycle
    # normalisation. When no filed full year exists the window is the only base, and
    # the note says so rather than presenting it as a filed figure.
    if fcff_history:
        base_fcff, base_source = normalised_base(fcff_history, method=base)
    else:
        base_fcff, base_source = window_fcff, "twelve-month window (no filed full year)"

    # Twelve-month revenue, for the unit guard. Built from the same periods the
    # cash-flow window came from, so a scaling error in one shows up against the
    # other rather than cancelling out.
    revenue_window = twelve_months(periods, "revenue")
    ttm_revenue = revenue_window.value if revenue_window else None

    stock, index = fetch_prices(symbol, frequency="W", years=5)
    beta = regression_beta(stock, index, frequency="W", benchmark="^NSEI")
    cod = cost_of_debt(periods)
    tax = tax_profile(periods)
    debt_value = info.get("totalDebt") or 0.0
    cod_note = debt_rate_note(cod, periods) if cod is not None else None


    # A debt-free company has no cost of debt to measure, and that is not a reason
    # to refuse the valuation: with no debt weight, WACC is simply the cost of
    # equity. Refusing here used to block net-cash companies - NALCO among them -
    # whose capital structure is the easy case, not the hard one.
    #
    # The test is the debt *weight*, not whether Yahoo lists a debt figure. NALCO
    # carries about Rs 58cr of lease liabilities against Rs 12,280cr of cash, so
    # Yahoo reports a non-zero totalDebt while XBRL reports none and no interest.
    # Treating that rounding error as unmeasurable debt would refuse the company
    # for the sake of 0.5% of its cash.
    equity_value = info.get("marketCap") or 0.0
    debt_value = info.get("totalDebt") or 0.0

    cost_of_equity = india_capm(
        risk_free=assumptions.risk_free, beta=beta.value,
        equity_risk_premium=assumptions.erp,
    )
    # The one place the discount rate is decided. A missing cost of debt is never
    # turned into a silent zero: resolve_wacc either measures it, labels the
    # result as an estimate, or refuses. Valuing on an assumed rate would make the
    # output look like a fair value when it is a guess wearing a number.
    wacc_resolution = resolve_wacc(
        cost_of_equity=cost_of_equity,
        cost_of_debt=None if cod is None else cod.rate,
        equity_value=equity_value,
        debt_value=debt_value,
        tax_rate=tax.statutory,
    )
    if not wacc_resolution.is_usable:
        # No discount rate, no valuation. The cash-flow projections are still
        # returned so the work is not wasted, but they are explicitly not a value.
        return _dcf_without_wacc(
            ticker=ticker,
            basis=basis,
            reason=wacc_resolution.reason or "WACC could not be established",
            cost_of_equity=cost_of_equity,
            debt_weight=wacc_resolution.debt_weight,
            periods=periods,
            assumption=assumptions,
            base_fcff=base_fcff,
            growth_rate=growth_rate,
            terminal_growth=terminal_growth,
            years=years,
        )

    capital = wacc_resolution.rate

    result = discounted_cash_flow(
        base_fcff=base_fcff,
        wacc=capital,
        terminal_growth=terminal_growth,
        risk_free=assumptions.risk_free.clean,
        years=years,
        growth_rate=growth_rate,
        net_debt=debt_value - (info.get("totalCash") or 0.0),
        shares=info.get("sharesOutstanding"),
        cyclical=check_business_type(info.get("sector"), info.get("industry")) is not None,
    )

    # The envelope needs the levels computed once, so compute them here rather than
    # inside the dict literal and again for the guard.
    levels = base_envelope(fcff_history)
    base_year_note = base_year_check(base_fcff, fcff_history)
    # When the base is unrepresentative the single value_per_share is not a target
    # price, only the centre of an envelope. Saying so on the warning means a reader
    # who quotes the headline number cannot miss that it depends on one year.
    warning = result.warning
    if base_year_note:
        caveat = (
            "the base year is unrepresentative, so value_per_share is one point "
            "inside value_per_share_envelope, not a target price"
        )
        warning = f"{warning}; {caveat}" if warning else caveat

    # The WACC sensitivity is computed once: the table reported to the caller and
    # the spread the materiality grade is derived from must not diverge.
    materiality_sensitivity = wacc_sensitivity(
        cost_of_equity=cost_of_equity,
        equity_value=equity_value,
        debt_value=debt_value,
        tax_rate=tax.statutory,
    )

    # Per-share values at the ends of that WACC range, so the materiality grade can
    # reflect the valuation and not only the rate. Computed only when the DCF is
    # otherwise valid: with a base_year_note the per-share figure already depends on
    # an arbitrary choice of starting year, and with no shares it does not exist.
    materiality_values: tuple[float, float] | None = None
    if base_year_note is None and info.get("sharesOutstanding") and len(materiality_sensitivity) >= 2:
        wacc_rates = [row["wacc"] for row in materiality_sensitivity]
        try:
            low = discounted_cash_flow(
                base_fcff=base_fcff,
                wacc=max(wacc_rates),
                terminal_growth=terminal_growth,
                risk_free=assumptions.risk_free.clean,
                years=years,
                growth_rate=growth_rate,
                net_debt=debt_value - (info.get("totalCash") or 0.0),
                shares=info.get("sharesOutstanding"),
                cyclical=check_business_type(info.get("sector"), info.get("industry")) is not None,
            )
            high = discounted_cash_flow(
                base_fcff=base_fcff,
                wacc=min(wacc_rates),
                terminal_growth=terminal_growth,
                risk_free=assumptions.risk_free.clean,
                years=years,
                growth_rate=growth_rate,
                net_debt=debt_value - (info.get("totalCash") or 0.0),
                shares=info.get("sharesOutstanding"),
                cyclical=check_business_type(info.get("sector"), info.get("industry")) is not None,
            )
            if low.value_per_share is not None and high.value_per_share is not None:
                materiality_values = (low.value_per_share, high.value_per_share)
        except DCFError:
            # A rate at the end of the range can violate the terminal-growth bound.
            # Leave the valuation unassessed rather than reporting a spread built
            # from a run that failed.
            materiality_values = None

    price = info.get("currentPrice")
    # The market cap, in every unit a report might need. A report that says
    # "market cap 25,360cr" for a Rs 2,535 price on 1.00cr shares has divided
    # rupees by 1e7 and slipped one power of ten: the answer is 2,536cr, and
    # nothing in a bare rupee figure stops the reader writing the wrong one.
    # Emitting ``market_cap_cr`` as a field means the report has a crore figure
    # to quote and never performs the division itself - which is the whole fix.
    # ``equity_value`` is the DCF's own output and must not be confused with
    # this: at MACPOWER they are Rs 71cr and Rs 2,536cr respectively.
    market_cap = info.get("marketCap")
    return {
        "ok": True,
        "ticker": ticker.upper(),
        # Which accounts were valued. Standalone excludes subsidiaries, so this is
        # the value of the standalone entity, not the group.
        "basis": basis,
        # DCF output. Named for what it is, because a bare "equity_value" reads
        # like a market cap and the two differ by an order of magnitude.
        "dcf_equity_value_rupees": result.equity_value,
        "dcf_equity_value_cr": crore(result.equity_value),
        # Market facts. ``market_cap_cr`` is the number a report should quote.
        "market_cap_rupees": market_cap,
        "market_cap_cr": crore(market_cap),
        "shares_outstanding": info.get("sharesOutstanding"),
        "value_per_share": result.value_per_share,
        "market_price": price,
        "upside": (
            result.value_per_share / price - 1
            if result.value_per_share and price
            else None
        ),
        "wacc": result.wacc,
        # Whether that rate was measured end to end or carries a disclosed
        # assumption. A reader must not have to guess which. This is CALCULATION
        # VALIDITY and is decided before anything below.
        "wacc_status": wacc_resolution.status,
        "wacc_note": wacc_resolution.reason,
        # The approximation named, when there is one. A report quoting an estimated
        # WACC must state what it assumed, and this is the field to quote.
        "wacc_assumption": wacc_resolution.assumption,
        # Does the approximated borrowing cost actually change the answer? Shown as
        # a table so the width is visible rather than asserted in prose.
        "wacc_sensitivity": materiality_sensitivity,
        # How much the approximation matters, which is a SEPARATE question from
        # whether the rate was measured. "low" here never promotes "estimated" to
        # "calculated": wacc_status above remains authoritative.
        #
        # The valuation spread is assessed only when this DCF is otherwise valid.
        # A base_year_note means the per-share figure already depends on an
        # arbitrary choice of starting year, so re-running it across a WACC range
        # would measure the sensitivity of a number that is not a valuation.
        "assumption_materiality": classify_wacc_materiality(
            status=wacc_resolution.status,
            sensitivity=materiality_sensitivity,
            value_low=materiality_values[0] if materiality_values else None,
            value_high=materiality_values[1] if materiality_values else None,
            value_assessed=bool(materiality_values) and base_year_note is None,
        ).as_dict(),
        "terminal_growth": result.terminal_growth,
        "terminal_share": result.terminal_share,
        # Every rupee amount carries its unit in the key. A bare "base_fcff":
        # 1388394000 asks the reader to infer rupees, and grouping the leading
        # digits gives 1,388 - a million-fold slip that still looks plausible
        # beside a share price. The *_cr fields are the only ones a report
        # should quote.
        "base_fcff_rupees": result.base_fcff,
        "window_rupees": {
            "cfo": cfo.value,
            "capex": capex.value,
            "months": cfo.months,
            "fcff": cfo.value - capex.value,
        },
        # The window FCFF and the base FCFF answer different questions, and a
        # report that quotes one beside the other invites the reader to see a
        # unit error where there is only a span difference. ELECON prints
        # 1,947cr (window) next to 195cr (base) and 366cr (prior year); the
        # 1,947cr came from summing a half-year to reach twelve months, while
        # the history admits filed full years only. Both are correct rupees and
        # only one is the number the model grew.
        "window_fcff_cr": crore(cfo.value - capex.value),
        "span_note": (
            f"window FCFF {crore(cfo.value - capex.value)} is built from "
            f"{cfo.months} months of flows (cfo {crore(cfo.value)} less capex "
            f"{crore(capex.value)}) and is not comparable to the base year; the "
            f"fcff_history admits filed full-year periods only, and the model "
            f"grows base_fcff_cr {crore(result.base_fcff)}"
        ),
        "warning": warning,
        "unit_checks": unit_sanity(
            ttm_revenue, cfo.value, shares=info.get("sharesOutstanding")
        )
        + market_cap_agrees(
            market_cap,
            price,
            info.get("sharesOutstanding"),
            implied_shares=info.get("impliedSharesOutstanding"),
        )
        # The payload's own crore fields, checked against their rupee source. If
        # market_cap_cr and market_cap_rupees ever disagree the report is quoting
        # a figure this tool did not produce, and saying so is cheaper than
        # discovering it in a published number.
        + rupee_crore_agrees(
            {
                "market_cap": (market_cap, crore(market_cap)),
                "dcf_equity_value": (result.equity_value, crore(result.equity_value)),
            }
        )
        # The coarsest check, and the only one that can catch a slip applied
        # consistently to a derived figure. Run against trailing revenue.
        + price_to_sales_agrees(market_cap, ttm_revenue)
        + rupee_crore_agrees(
            {
                "base_fcff": (base_fcff, crore(base_fcff)),
                "window_fcff": (cfo.value - capex.value, crore(cfo.value - capex.value)),
                **{
                    f"fcff_history[{i}]": (v, c)
                    for i, (v, c) in enumerate(
                        zip(fcff_history, [crore(v) for v in fcff_history], strict=True)
                    )
                },
            }
        ),
        "base_year_note": base_year_note,
        "base_fcff_source": base_source,
        # The scenarios. A single point estimate from a volatile history presents one
        # of three possible answers as if it were *the* answer, and the output looks
        # equally certain whichever year was picked. These re-run the same model on
        # the trough, average and peak filed year so a report can quote a width.
        # ``None`` when the history offers nothing to span.
        "base_fcff_levels_cr": (
            None if levels is None else {k: crore(v) for k, v in levels.items()}
        ),
        "value_per_share_envelope": _value_envelope(
            levels,
            wacc=capital,
            terminal_growth=terminal_growth,
            risk_free=assumptions.risk_free.clean,
            years=years,
            growth_rate=growth_rate,
            net_debt=debt_value - (info.get("totalCash") or 0.0),
            shares=info.get("sharesOutstanding"),
            cyclical=check_business_type(info.get("sector"), info.get("industry"))
            is not None,
        ),
        "fcff_history_rupees": fcff_history,
        "fcff_history_cr": [crore(v) for v in fcff_history],
        "base_fcff_cr": crore(base_fcff),
        "cost_of_debt_note": cod_note,
        "assumptions": {
            "risk_free_clean": assumptions.risk_free.clean,
            "erp": assumptions.erp,
            "as_of": assumptions.as_of.isoformat(),
            "stale": assumptions.is_stale,
        },
    }


def _value_envelope(
    levels: dict[str, float] | None,
    *,
    wacc: float,
    terminal_growth: float,
    risk_free: float,
    years: int,
    growth_rate: float,
    net_debt: float,
    shares: float | None,
    cyclical: bool,
) -> dict[str, float] | None:
    """Per-share value from the trough, average and peak filed year.

    Same discount rate, same growth, same bridge - the only thing that changes is the
    base year. That isolates the base-year choice as a source of disagreement, which
    is the honest way to show a reader why one number cannot be quoted.

    ``None`` when there is no history to span or no share count to divide by, and a
    single ``DCFError`` base (a non-positive year) is skipped rather than aborting
    the whole payload - the trough may be negative while the average is not.
    """
    if levels is None or not shares:
        return None
    from equity_research.dcf import discounted_cash_flow

    out: dict[str, float] = {}
    for label, base in levels.items():
        try:
            r = discounted_cash_flow(
                base_fcff=base,
                wacc=wacc,
                terminal_growth=terminal_growth,
                risk_free=risk_free,
                years=years,
                growth_rate=growth_rate,
                net_debt=net_debt,
                shares=shares,
                cyclical=cyclical,
            )
        except DCFError:
            continue
        if r.value_per_share is not None:
            out[label] = r.value_per_share
    return out or None



@mcp.tool()
def peer_comparison(ticker: str, peers: list[str], exchange: str = "NSE") -> dict[str, Any]:
    """Compare an Indian company's multiples against a peer set.

    The target is excluded from its own benchmark, and negative or missing
    multiples are dropped before the median, since a loss-making peer has no
    meaningful P/E. A comparison flagged ``outside_peer_range`` is a fact to
    investigate, not a data error.

    Args:
        ticker: NSE symbol of the company being valued
        peers: NSE symbols to compare against; the target must be among them
        exchange: ``NSE`` only
    """
    with _quiet():
        try:
            return _peer_comparison(ticker, peers, exchange)
        except Exception as exc:  # noqa: BLE001 - a tool must not crash the stream
            return _refuse("peer_comparison", exc)


def _peer_comparison(ticker: str, peers: list[str], exchange: str) -> dict[str, Any]:
    import datetime as _dt

    import yfinance as yf

    from equity_research.india import yahoo_symbol
    from equity_research.peers import (
        PeerSetError,
        compare_multiples,
        earnings_direction,
    )

    target = yahoo_symbol(ticker, exchange=exchange)
    symbols = {p: yahoo_symbol(p, exchange=exchange) for p in peers}
    if target not in symbols.values():
        symbols[ticker] = target

    fundamentals = {sym: yf.Ticker(sym).info for sym in symbols.values()}
    try:
        comparisons = compare_multiples(target, fundamentals)
    except PeerSetError as exc:
        return {"ok": False, "reason": str(exc)}

    # Reverse map so a per-peer table names the ticker the caller passed, not the
    # Yahoo symbol, which carries an exchange suffix the caller never typed.
    symbol_to_ticker = {sym: name for name, sym in symbols.items()}
    direction = earnings_direction(target, fundamentals)

    return {
        "ok": True,
        "ticker": ticker.upper(),
        "peer_count": len(fundamentals) - 1,
        # Multiples are live-quoted and drift daily. Without a date a reader cannot
        # tell a genuine discount from a week-old snapshot, and cannot reconcile a
        # broker's dated table against this one. The review asked for exactly this.
        "as_of": _dt.date.today().isoformat(),
        "source": "Yahoo Finance .NS info, live quote",
        "multiples": {
            name: {
                "target": comp.target,
                "peer_median": comp.peer_median,
                "premium_to_peers": comp.premium_to_peers,
                "peer_range": [comp.peer_min, comp.peer_max],
                "outside_peer_range": comp.is_outlier,
                "description": comp.describe(),
                # Every peer that fed the median, named. A range with no names
                # cannot be checked, and hides which single name moves the centre.
                "peers": {
                    symbol_to_ticker.get(sym, sym): value
                    for sym, value in comp.peer_values
                },
            }
            for name, comp in comparisons.items()
        },
        # When the target's earnings are expected to fall, its trailing multiple is
        # not comparable with growing peers and the "discount" is mostly the market
        # pricing that decline. Stated here rather than left for the reader to spot.
        "earnings_direction": direction,
        "note": (
            "A premium or discount is a prompt to investigate, not a verdict. "
            "Multiples ignore growth, capital intensity and accounting differences."
            + ("" if direction is None else " " + direction)
        ),
    }


@mcp.tool()
def lender_valuation(
    ticker: str,
    exchange: str = "NSE",
    growth: float = 0.06,
    roe: float | None = None,
    roe_source: str | None = None,
) -> dict[str, Any]:
    """Residual-income relationship for a bank or NBFC, instead of an FCFF DCF.

    A lender's debt is inventory, so enterprise value and WACC are meaningless and
    ``dcf`` refuses it. This tool supplies the replacement: justified P/B against
    sustainable ROE, at Ke = the CAPM cost of equity, plus the ROE the observed
    price implies.

    **It does not return a target price, deliberately.** Inverting the relationship
    would give a single fair value resting on three unmeasured inputs (sustainable
    ROE, g, Ke) - the exact failure the DCF path exists to prevent. It returns a
    sensitivity grid and ``implied_sustainable_roe``, which is a testable claim:
    "this price assumes the bank sustains X% ROE".

    ROE is computed from the filed bank taxonomy on **average shareholders'
    equity**, over half-year windows. Indian bank filings carry a balance sheet only
    in the September and March instances, so ROE is a half-yearly measure, not a
    quarterly one. Nothing is read from a vendor `returnOnEquity` field: for
    HDFCBANK that field implied a ROE of 8.90% against 13.83% from the filings,
    because the vendor's equity runs about 1.3x the filed figure.

    Refuses a non-lender: an industrial company has a WACC-valuable capital
    structure, and applying this relationship to it would be a category error.

    Args:
        ticker: NSE symbol, e.g. ``HDFCBANK``
        exchange: ``NSE`` only
        growth: sustainable growth for the implied-ROE inversion, as a decimal.
            Defaults to 6%. The grid spans 4-8% regardless.
        roe: override the computed ROE, as a decimal. Use this for a normalised or
            management-stated figure, or a period beyond the XBRL window. The tool
            otherwise derives it from filings.
        roe_source: where ``roe`` came from, in words. Required whenever ``roe`` is
            supplied, because an unexplained ROE is the input this whole model turns
            on. The payload echoes it verbatim.
    """
    with _quiet():
        try:
            return _lender_valuation(ticker, exchange, growth, roe, roe_source)
        except (UnsupportedBusiness, DCFError, ValuationUnavailable,
                FinancialsUnavailable, AssumptionsMissing) as exc:
            return _refuse("lender_valuation", exc, expected=True)
        except Exception as exc:  # noqa: BLE001 - a tool must not crash the stream
            return _refuse("lender_valuation", exc)

def _resolve_lender_roe(
    ticker: str, roe: float | None, roe_source: str | None
) -> tuple[float, list[dict[str, object]], str]:
    """ROE to price, and the basis it rests on. Never a silent vendor fallback.

    Prefers a caller-supplied ROE, because a caller may have a better basis than we
    can derive - a management-stated normalised ROE, or a filed figure from a period
    the XBRL window does not reach. ``roe_source`` is mandatory in that case, so the
    figure is auditable rather than merely present.

    Otherwise computes it from the filed bank taxonomy, on **average equity**, over
    half-year or full-year windows. A single June or December quarter has no balance
    sheet in the filing, so it yields no denominator and is skipped rather than
    averaged against a carry-forward.
    """
    if roe is not None:
        if not roe_source:
            raise DCFError(
                "roe_source is required when roe is supplied: the ROE is the input "
                "this model turns on, and an unexplained figure cannot be audited or "
                "revised"
            )
        return roe, [], f"supplied by the caller - {roe_source}"

    from itertools import pairwise

    from concall_intel.ingestion.financials import fetch_xbrl_periods

    periods = sorted(
        fetch_xbrl_periods(ticker.upper(), limit=8, basis="consolidated"),
        key=lambda p: p.period_end,
    )
    with_equity = [p for p in periods if p.equity is not None and p.equity > 0]
    if len(with_equity) < 2:
        raise FinancialsUnavailable(
            "fewer than two filed periods carry both profit and shareholders' "
            "equity for this lender, so ROE cannot be computed on average equity. "
            "Indian bank filings carry a balance sheet only in the September and "
            "March half-year instances, so at least two of those are needed. A "
            "vendor trailing ROE is deliberately NOT substituted - its equity basis "
            "and minority-interest treatment are opaque, and for HDFCBANK the vendor "
            "figure runs about 1.3x the filed shareholders' equity. Supply roe= and "
            "roe_source= explicitly if you have a better basis."
        )

    # Pair consecutive balance-sheet periods. Each pair bounds one half-year or
    # year, and the profit summed between them matches that window.
    trajectory: list[dict[str, object]] = []
    for prev, cur in pairwise(with_equity):
        window = [p for p in periods if prev.period_end < p.period_end <= cur.period_end]
        if not window:
            continue
        profit = 0.0
        complete = True
        for p in window:
            if p.pat is None:
                complete = False
                break
            # Each filing's PAT is already for its own span (statement_months), so
            # summing across the window needs no rescaling - only the window total
            # is annualised below.
            profit += p.pat
        if not complete:
            continue
        avg_equity = (prev.equity + cur.equity) / 2
        months_total = sum((p.statement_months or 3) for p in window)
        annualised = profit * 12 / months_total if months_total else profit
        trajectory.append(
            {
                "period_end": cur.period_end.isoformat(),
                "profit": profit,
                "window_months": months_total,
                "annualised_profit": annualised,
                "avg_equity": avg_equity,
                "roe": annualised / avg_equity,
            }
        )
    if not trajectory:
        raise FinancialsUnavailable(
            "no complete window of filed periods yielded a ROE for this lender"
        )

    basis = (
        "annualised filed profit attributable to shareholders / average shareholders' "
        "equity (share capital + reserves), computed from the NSE bank XBRL"
    )
    return trajectory[-1]["roe"], trajectory, basis


def _lender_valuation(
    ticker: str,
    exchange: str,
    growth: float = 0.06,
    roe: float | None = None,
    roe_source: str | None = None,
) -> dict[str, Any]:
    import yfinance as yf

    from equity_research.beta import fetch_prices, regression_beta
    from equity_research.dcf import implied_sustainable_roe, lender_valuation_grid
    from equity_research.india import india_capm, yahoo_symbol

    symbol = yahoo_symbol(ticker, exchange=exchange)
    info = yf.Ticker(symbol).info or {}

    # Refuse a non-lender. check_business_type RAISES for a lender and returns None
    # otherwise, so None here means the opposite of what this tool is for.
    try:
        check_business_type(info.get("sector"), info.get("industry"))
    except UnsupportedBusiness:
        pass  # a lender: exactly what this tool is for
    else:
        # check_business_type returns rather than raises for a non-financial.
        raise UnsupportedBusiness(
            f"{info.get('industry') or info.get('sector') or 'this company'} is not a "
            "lender. A non-financial has a WACC-valuable capital structure and belongs "
            "in `dcf`; the residual-income relationship would be a category error."
        )

    if roe is not None and not roe_source:
        raise DCFError(
            "roe_source is required when roe is supplied: the ROE is the input this "
            "model turns on, and an unexplained figure cannot be audited or revised"
        )

    assumptions = load_assumptions()
    stock, index = fetch_prices(symbol, frequency="W", years=5)
    beta = regression_beta(stock, index, frequency="W", benchmark="^NSEI")
    cost_of_equity = india_capm(
        risk_free=assumptions.risk_free,
        beta=beta.value,
        equity_risk_premium=assumptions.erp,
    )

    latest_roe, trajectory, roe_basis = _resolve_lender_roe(ticker, roe, roe_source)
    price_to_book = info.get("priceToBook")

    grid = lender_valuation_grid(
        roe=latest_roe, cost_of_equity=cost_of_equity, price_to_book=price_to_book
    )
    if price_to_book is not None:
        implied = implied_sustainable_roe(
            price_to_book=price_to_book, growth=growth, cost_of_equity=cost_of_equity
        )
        grid["implied_sustainable_roe"] = implied
        grid["implied_roe_at_growth"] = growth
        grid["roe_gap_to_implied"] = implied - latest_roe

    return {
        "ok": True,
        "ticker": ticker.upper(),
        "symbol": symbol,
        "business_type": "lender",
        "fcff_not_applicable": (
            "a bank's debt is inventory, so enterprise value and WACC are not "
            "interpretable; use this relationship rather than `dcf`"
        ),
        "roe_trajectory": trajectory,
        "latest_roe": latest_roe,
        "roe_basis": roe_basis,
        "roe_measurement": {
            "period": (
                trajectory[-1]["period_end"] if trajectory else "caller-supplied"
            ),
            "window_months": trajectory[-1]["window_months"] if trajectory else None,
            "denominator": (
                "average shareholders' equity (mean of the two bracketing filed "
                "balance-sheet instants)"
                if trajectory
                else "as stated in roe_source"
            ),
            "basis": "consolidated",
            "annualised": True,
            "why_it_matters": (
                "ROE differs by period window and denominator basis; a figure "
                "quoted without these is not comparable to another. The latest "
                "window and the latest full fiscal year are not the same number."
            ),
        },
        "cost_of_equity": cost_of_equity,
        "beta": {
            "value": beta.value,
            "r_squared": beta.r_squared,
            "observations": beta.observations,
            "weak_fit": beta.is_weak,
            "r_squared_is_not_validation": (
                "a low r-squared means beta is imprecisely estimated; it is a "
                "caution about the cost of equity, not a check on it"
            ),
        },
        "valuation": grid,
        "diagnostics_unavailable": [
            "CASA ratio", "slippage ratio", "provision coverage", "CET1/CRAR",
            "cost of deposits", "GNPA/NNPA as ratios",
        ],
        "diagnostics_available": [
            "NII (interest earned - expended)",
            "PPOP (OperatingProfitBeforeProvisionAndContingencies)",
            "provisions / credit cost",
            "operating expenses",
            "net interest margin on average TOTAL assets (a lower bound)",
            "deposits, advances, borrowings",
        ],
        "bank_period_detail": (
            "the per-quarter NII/PPOP/provisions/identity payload is "
            "`bank_period_detail` in the ingestion layer, not this tool. Reading "
            "only `fetch_xbrl_periods` misses it, because those figures have no "
            "industrial field to live in - which is why an earlier version of the "
            "HDFC note reported them as unavailable when they were filed all along."
        ),
        "diagnostics_note": (
            "Whether ROE fell from operating spreads, credit costs or asset mix "
            "needs the NII/PPOP/provisions decomposition, which `bank_period_detail` "
            "makes possible; ROE alone cannot distinguish them and each implies a "
            "different forward path."
        ),
        "caveats": [
            note
            for note in (
                (
                    "ROE is trailing, not sustainable; the grid prices a sustainable "
                    "figure that is not observable"
                ),
                (
                    "a bank mid-integration is not in stable growth, so the grid "
                    "bounds the answer rather than predicting it"
                ),
                "beta is weakly determined (low r-squared)" if beta.is_weak else None,
            )
            if note
        ],
    }




def statements_for(
    ticker: str, exchange: str = "NSE", basis: str = "consolidated"
) -> dict[str, Any]:
    """Twelve-month statements and shares outstanding, from the exchange's XBRL.

    Cash flow is reported semi-annually in Indian filings even when the P&L is
    quarterly, so the window is built from reported spans rather than a count of
    quarters. Bars are in rupees.

    Args:
        ticker: NSE symbol, e.g. ``LUPIN``
        exchange: ``NSE`` only
        basis: ``consolidated`` (default) or ``standalone``, for a company that
            files no group accounts. The payload echoes the basis used.
    """
    with _quiet():
        try:
            return _statements_for(ticker, exchange, basis)
        except FinancialsUnavailable as exc:
            return _refuse("statements_for", exc, expected=True)
        except Exception as exc:  # noqa: BLE001 - a tool must not crash the stream
            return _refuse("statements_for", exc)


def _statements_for(ticker: str, exchange: str, basis: str = "consolidated") -> dict[str, Any]:
    from concall_intel.ingestion.financials import fetch_xbrl_periods

    from equity_research.dcf import twelve_months
    from equity_research.india import yahoo_symbol

    periods = fetch_xbrl_periods(ticker.upper(), limit=8, basis=basis)
    latest = max(
        (p for p in periods if p.total_assets is not None),
        key=lambda p: p.period_end,
        default=None,
    )
    cfo = twelve_months(periods, "cfo")
    capex = twelve_months(periods, "capex")

    return {
        "ok": True,
        "ticker": ticker.upper(),
        "symbol": yahoo_symbol(ticker, exchange=exchange),
        "basis": basis,
        "periods": [
            {
                "period_end": p.period_end.isoformat(),
                "quarter": p.quarter,
                "statement_months": p.statement_months,
                "revenue": p.revenue,
                "ebitda": p.ebitda,
                "pat": p.pat,
                "shares_outstanding": p.shares_outstanding,
            }
            for p in sorted(periods, key=lambda p: p.period_end, reverse=True)
        ],
        "twelve_month": {
            "cfo": None if cfo is None else cfo.value,
            "capex": None if capex is None else capex.value,
            "fcff": None
            if (cfo is None or capex is None)
            else cfo.value - capex.value,
        },
        "balance_sheet_at": latest.period_end.isoformat() if latest else None,
        "note": "Figures are rupees. Cash flow exists only in the half-yearly filings.",
    }


def main() -> None:
    """Console entrypoint: ``equity-mcp``.

    Defaults to stdio because that is what a desktop MCP client spawns. HTTP is
    opt-in for a long-lived endpoint; the port is only meaningful there, so it is
    reported as ignored under stdio rather than silently doing nothing.
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="equity-mcp",
        description="MCP server for Indian equity valuation.",
    )
    parser.add_argument(
        "--transport", choices=("stdio", "http"), default="stdio",
        help="stdio (default; what a desktop client spawns) or http",
    )
    parser.add_argument("--port", type=int, default=8080, help="Port for --transport http")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address for --transport http")
    args = parser.parse_args()

    _configure_logging()
    # Before any tool runs: httpx.Client reads NO_PROXY at construction, so a
    # poisoned value here fails every XBRL-backed tool with no network involved.
    _sanitise_no_proxy()

    if args.transport == "stdio":
        if args.port != 8080:
            _log("--port is ignored with --transport stdio")
        _log("equity-research MCP server listening on stdio")
        mcp.run(transport="stdio")
        return

    _log(f"equity-research MCP server listening on http://{args.host}:{args.port}")
    mcp.run(transport="streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()

