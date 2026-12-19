"""India-specific adaptations for FinanceToolkit.

FinanceToolkit is built around US and euro-area assumptions. Four of them are
wrong for an Indian company, and three fail *silently* rather than raising:

===================  ===================  ===============================  =======
Assumption           Default              Problem in India                 Silent?
===================  ===================  ===============================  =======
Risk-free rate       US 10Y Treasury      IN 10Y G-Sec is ~6.5-7% vs ~4%   yes
Benchmark            ``SPY``              S&P 500 betas are meaningless     yes
Price symbol         ``LUPIN``            Yahoo needs ``LUPIN.NS``          no
Currency             USD-converted        statements are INR                yes
===================  ===================  ===============================  =======

Only the price symbol errors loudly. The other three change every number while
looking entirely plausible, which is why they are pinned here as explicit
constants rather than left to defaults.

The risk-free rate is the sharpest case: FinanceToolkit's ``risk_free_rate``
argument accepts **only** ``13w``/``5y``/``10y``/``30y`` (US Treasury) and the
``eur_*`` euro-area curve. An Indian rate cannot be expressed through it at all -
``risk_free_rate="inr_10y"`` raises ``InvalidArgumentError`` - so any WACC or CAPM
computed with the default is using the wrong country's rate.
"""

from __future__ import annotations

from equity_research.assumptions import RiskFree

#: Yahoo appends ``.NS`` for NSE and ``.BO`` for BSE. FinanceToolkit passes the
#: ticker straight through to Yahoo, so an NSE symbol must carry the suffix or the
#: price lookup fails.
NSE_SUFFIX = ".NS"
BSE_SUFFIX = ".BO"

#: A sensible NSE benchmark. ``^NSEI`` is the Nifty 50. FinanceToolkit defaults to
#: ``SPY``, whose betas say nothing about an Indian stock's sensitivity to the
#: Indian market.
NIFTY_50 = "^NSEI"

#: India 10-year G-Sec yield, as of 2026-12-18.
#:
#: This is a *pinned reference value*, not a live feed. No free source is wired up
#: (Yahoo's ``IN10Y`` symbols all return empty), so the caller should pass a current
#: rate where it matters. It exists so the default is at least the right country's
#: number rather than the US 10Y.
INDIA_10Y_G_SEC = 0.0690

#: The closest thing FinanceToolkit will accept. Its options are US Treasury and
#: euro-area maturities only, so an Indian rate cannot be named - the caller must
#: either accept this proxy or compute the rate-dependent figure directly.
FALLBACK_RISK_FREE_RATE = "10y"


def yahoo_symbol(ticker: str, exchange: str = "NSE") -> str:
    """``LUPIN`` -> ``LUPIN.NS``. Idempotent: an already-suffixed code is returned.

    FinanceToolkit takes whatever string it is given and hands it to Yahoo, so an
    unsuffixed NSE code silently yields no prices - or, worse, resolves to a
    same-named security on another exchange.
    """
    code = ticker.strip().upper()
    if not code:
        raise ValueError("ticker must not be empty")
    if code.endswith((NSE_SUFFIX, BSE_SUFFIX)):
        return code
    suffix = {"NSE": NSE_SUFFIX, "BSE": BSE_SUFFIX}.get(exchange.upper())
    if suffix is None:
        raise ValueError(f"unsupported exchange {exchange!r}; use 'NSE' or 'BSE'")
    return f"{code}{suffix}"


def toolkit_kwargs(
    *,
    benchmark: str = NIFTY_50,
    risk_free_rate: str = FALLBACK_RISK_FREE_RATE,
) -> dict[str, str]:
    """Keyword arguments that orient FinanceToolkit towards India.

    Deliberately does **not** include the risk-free rate silently: the caller passes
    it, so choosing a US proxy is a visible decision rather than an invisible one.
    """
    return {"benchmark_ticker": benchmark, "risk_free_rate": risk_free_rate}


def india_capm(
    *,
    beta: float,
    equity_risk_premium: float,
    risk_free: RiskFree | float,
    assume_clean: bool = False,
) -> float:
    """CAPM cost of equity in INR terms.

    Computed here rather than through FinanceToolkit because its CAPM cannot take an
    Indian risk-free rate at all - ``risk_free_rate`` accepts only US Treasury and
    euro-area maturities.

    ``risk_free`` should be a :class:`RiskFree`, whose clean/raw split is what keeps
    the sovereign default spread from being counted twice. **A raw G-Sec yield is
    not a risk-free rate**: using 7.24% where the clean rate is 5.37% overstated
    LUPIN's cost of equity by 1.90 percentage points.

    A bare ``float`` is refused unless ``assume_clean=True``, because a rate in this
    range is unverifiable by inspection - 5.37% and 7.24% both look like rates.

    Returns a decimal, e.g. 0.13 for 13%.
    """
    if beta is None or equity_risk_premium is None:
        raise ValueError("beta and equity_risk_premium are both required")

    if isinstance(risk_free, RiskFree):
        rate = risk_free.clean
    elif assume_clean:
        rate = float(risk_free)
    else:
        raise TypeError(
            "risk_free must be a RiskFree, or a float with assume_clean=True. A bare "
            "G-Sec yield here double-counts India's sovereign risk: clean it by "
            "subtracting the default spread (see RiskFree.from_gsec)."
        )
    return rate + beta * equity_risk_premium


def wacc(
    *,
    cost_of_equity: float,
    cost_of_debt: float,
    equity_value: float,
    debt_value: float,
    tax_rate: float,
) -> float:
    """Weighted average cost of capital, with the tax shield on debt.

    Not delegated to FinanceToolkit for the same reason as :func:`india_capm`: its
    inputs include a risk-free rate that cannot be Indian.
    """
    total = equity_value + debt_value
    if total <= 0:
        raise ValueError("equity_value + debt_value must be positive")
    equity_weight = equity_value / total
    debt_weight = debt_value / total
    return equity_weight * cost_of_equity + debt_weight * cost_of_debt * (1 - tax_rate)
