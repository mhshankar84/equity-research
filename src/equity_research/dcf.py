"""A FCFF discounted cash flow, with the India-specific guards.

Three things here are easy to get wrong on Indian filings, and all three are
handled explicitly rather than assumed away.

**Cash flow is semi-annual, and the span label lies.** Q1 and Q3 filings carry no
cash-flow statement at all, so a four-quarter TTM sum yields ``None``. Worse, every
period reports ``statement_months = 3`` while the cash-flow figures are cumulative:

    2025-03-31  cfo =  4,299cr   <- full year, span 12
    2025-09-30  cfo = 27,888cr   <- half year, span 6
    2026-03-31  cfo = 75,456cr   <- full year, span 12
    2026-09-30  cfo = 29,062cr   <- half year, span 6

Summing "the last two periods" therefore adds a half year to a full year and
produces a number roughly 2x too large. The window is built from
``months_for(field)``, which does carry the truth, and scaled to exactly 12 months.

**Terminal growth cannot exceed the clean risk-free rate.** A perpetual growth rate
above the long-run nominal rate the currency supports implies the company eventually
becomes the whole economy. In INR terms the ceiling is the clean rate (§RiskFree),
not the raw G-Sec yield.

**Banks and NBFCs cannot be valued this way.** For a lender, debt is raw material
rather than financing, so capex, working capital and WACC all lose their meaning.
That is refused outright. Cyclicals are only warned about, since a DCF still works
with mid-cycle margins - blocking them would be over-correction.
"""

from __future__ import annotations

from dataclasses import dataclass

from concall_intel.schemas.financials import FinancialPeriod

from equity_research.bridge import EquityBridge
from equity_research.india import wacc

#: A DCF cannot run without at least this many months of cash-flow history.
MIN_MONTHS = 12

#: Below this share of capital, debt is rounding rather than financing. A company
#: carrying a few crore of lease liabilities against tens of thousands of crore of
#: cash is net-cash; refusing it because its interest cost cannot be measured would
#: block exactly the companies whose capital structure is simplest.
MATERIAL_DEBT_WEIGHT = 0.05

#: **A modelling convention, not an established economic rule.** At or below this
#: debt weight, an unobservable cost of debt is approximated at zero and the result
#: is labelled ``estimated`` rather than refused. Above it, the rate is withheld.
#:
#: Nothing in finance fixes this at 0.5%. It is chosen because the debt
#: contribution to WACC at that weight is under a basis point for plausible rates,
#: which is below the precision of a beta estimate, so refusing the valuation would
#: signal a false precision about the inputs that are measurable. A different
#: analyst could defend 0.2% or 2%. It is exposed as ``materiality_threshold`` on
#: :func:`resolve_wacc` so a caller can set another without editing this module.
#:
#: The number is a floor for *labelling*, never a claim that the cost of debt was
#: observed: a company inside the threshold is still ``estimated``.
ROUNDING_DEBT_WEIGHT = 0.005

#: A base year this far from the multi-year average makes the per-share figure a
#: statement about one year rather than about the business. At half or double the
#: average, every rupee of the terminal value is being projected from a year that
#: may be a peak or a trough.
VOLATILE_BASE_RANGE = 0.5

#: Terminal growth must not exceed the clean risk-free rate; see the module docstring.
MAX_TERMINAL_YEARS = 10


class DCFError(ValueError):
    """The inputs cannot support a DCF, and a number would be misleading."""


class UnsupportedBusiness(DCFError):
    """Banks and NBFCs, whose FCFF is meaningless rather than merely awkward."""


@dataclass(frozen=True)
class CyclicalWarning:
    """A DCF still runs, but the margin should be a mid-cycle one."""

    message: str = (
        "cyclical business: project mid-cycle operating margins rather than recent "
        "ones, since a trough or peak margin extrapolated for ten years is not a "
        "forecast"
    )


@dataclass(frozen=True)
class CashFlowWindow:
    """Twelve months of a flow line, with the periods it was built from."""

    field: str
    value: float
    months: int
    periods: tuple

    def describe(self) -> str:
        sources = ", ".join(str(p.period_end) for p in self.periods)
        return f"{self.field} {self.value:,.0f} over {self.months}m from {sources}"


def twelve_months(
    periods: list[FinancialPeriod], field: str, *, target_months: int = MIN_MONTHS
) -> CashFlowWindow | None:
    """The most recent ``target_months`` of a flow line, by reported span.

    Uses :meth:`FinancialPeriod.months_for`, not a count of quarters: the cash-flow
    statement is cumulative to the half year even when the P&L is quarterly, and the
    ``statement_months`` attribute names the P&L span.

    A single period covering the whole window is preferred over a sum, because a
    filed full year is exact and a sum of half years is subject to span rounding.
    When spans do not land exactly on the target the total is scaled, and the
    window records that it did so.
    """
    ordered = sorted(periods, key=lambda p: p.period_end, reverse=True)
    total = 0.0
    months = 0
    used: list[FinancialPeriod] = []

    for period in ordered:
        span = period.months_for(field)
        value = getattr(period, field, None)
        if span is None or value is None:
            continue
        if span == target_months:
            return CashFlowWindow(field, float(value), span, (period,))
        total += float(value)
        months += span
        used.append(period)
        if months >= target_months:
            break

    if months < target_months or not used:
        return None
    if months != target_months:
        total *= target_months / months
    return CashFlowWindow(field, total, target_months, tuple(used))


@dataclass(frozen=True)
class WACCResolution:
    """WACC, or the reason it has no value. Never a silent assumption.

    ``rate`` is ``None`` only for ``status="unavailable"``. A caller that values a
    business must branch on ``status``: an ``"estimated"`` rate is usable but must
    be labelled, and an ``"unavailable"`` one must not be valued on at all.
    """

    rate: float | None
    #: ``"calculated"``, ``"estimated"`` or ``"unavailable"``.
    status: str
    debt_weight: float
    #: Why the rate is what it is. Always set for ``"estimated"`` and
    #: ``"unavailable"``, so the disclosure cannot be omitted by accident.
    reason: str | None
    #: The approximation relied on, named, when ``status`` is ``"estimated"``.
    #: ``None`` when nothing was assumed. A report must quote this verbatim.
    assumption: str | None = None

    @property
    def is_usable(self) -> bool:
        return self.rate is not None

    @property
    def is_calculated(self) -> bool:
        return self.status == "calculated"


@dataclass(frozen=True)
class DCFResult:
    """Enterprise and equity value, with every assumption that produced them."""

    enterprise_value: float
    equity_value: float
    value_per_share: float | None
    terminal_value: float
    terminal_share: float
    wacc: float
    terminal_growth: float
    years: int
    base_fcff: float
    warning: str | None = None

    def describe(self) -> str:
        per_share = (
            f"{self.value_per_share:,.2f}" if self.value_per_share is not None else "n/a"
        )
        note = f" [{self.warning}]" if self.warning else ""
        return (
            f"EV {self.enterprise_value:,.0f} -> equity {self.equity_value:,.0f} "
            f"-> {per_share}/share; WACC {self.wacc:.2%}, g {self.terminal_growth:.2%}, "
            f"terminal is {self.terminal_share:.0%} of value{note}"
        )


def resolve_wacc(
    *,
    cost_of_equity: float,
    cost_of_debt: float | None,
    equity_value: float,
    debt_value: float,
    tax_rate: float,
    materiality_threshold: float | None = None,
) -> WACCResolution:
    """Build WACC, or explain precisely why it cannot be built.

    This is the one place the decision is made, so no caller can quietly assume a
    discount rate.

    **``calculated``** means every input was measured. **``estimated``** means a
    stated approximation was needed, and ``assumption`` says which. **``unavailable``**
    means no usable rate exists and a caller must not value on it.

    A genuinely debt-free company is ``calculated``: with a debt weight of exactly
    zero, WACC *equals* the cost of equity as a result of the weights, and no
    approximation is involved.

    A company with debt too small to measure is ``estimated``, **not**
    ``calculated``, however immaterial the effect. The cost of debt was not
    observed, so claiming every input was measured would be false; immateriality
    licenses an approximation and does not turn it into a measurement.

    ``materiality_threshold`` is a modelling convention, not an economic constant.
    At or below it, an unobservable cost of debt is approximated at zero and the
    result is labelled; above it, the rate is refused. It defaults to
    :data:`ROUNDING_DEBT_WEIGHT`.
    """
    threshold = (
        ROUNDING_DEBT_WEIGHT if materiality_threshold is None else materiality_threshold
    )
    total = equity_value + debt_value
    if total <= 0:
        return WACCResolution(
            rate=None,
            status="unavailable",
            debt_weight=0.0,
            reason="equity and debt are both zero, so no capital weights exist",
        )

    debt_weight = debt_value / total

    # Genuinely debt-free: no debt weight, so WACC is the cost of equity by
    # construction. Nothing is approximated and nothing is substituted.
    if debt_value <= 0:
        return WACCResolution(
            rate=cost_of_equity,
            status="calculated",
            debt_weight=0.0,
            reason=(
                "no debt, so the capital is entirely equity and WACC equals the cost "
                "of equity as a result of the weights, not as a substitution"
            ),
        )

    if cost_of_debt is None:
        if debt_weight > MATERIAL_DEBT_WEIGHT:
            return WACCResolution(
                rate=None,
                status="unavailable",
                debt_weight=debt_weight,
                reason=(
                    f"debt is {debt_weight:.1%} of capital but its interest cost could "
                    "not be measured, so the debt weight in WACC is unknown"
                ),
            )
        if debt_weight > threshold:
            return WACCResolution(
                rate=wacc(
                    cost_of_equity=cost_of_equity,
                    cost_of_debt=0.0,
                    equity_value=equity_value,
                    debt_value=debt_value,
                    tax_rate=tax_rate,
                ),
                status="estimated",
                debt_weight=debt_weight,
                reason=(
                    f"cost of debt could not be measured and debt is "
                    f"{debt_weight:.2%} of capital, so it is carried at 0%; WACC is "
                    "an estimate, not a calculated figure"
                ),
                assumption="cost of debt carried at 0%",
            )
        # Below the materiality threshold the debt contribution is smaller than the
        # rounding on the equity side, so zero is a defensible approximation - but
        # it is still an approximation, not a measurement. Calling this
        # "calculated" would assert that every input was observed, which is false:
        # no cost of debt was found. The immateriality is what licenses the guess,
        # not the existence of a number.
        return WACCResolution(
            rate=wacc(
                cost_of_equity=cost_of_equity,
                cost_of_debt=0.0,
                equity_value=equity_value,
                debt_value=debt_value,
                tax_rate=tax_rate,
            ),
            status="estimated",
            debt_weight=debt_weight,
            reason=(
                f"cost of debt was not observable and debt is {debt_weight:.2%} of "
                f"capital, below the {threshold:.1%} materiality threshold; it is "
                "approximated at 0% as an immaterial-debt approximation, which moves "
                "WACC by less than a basis point here. WACC is an estimate, not a "
                "calculated figure"
            ),
            assumption="immaterial-debt approximation: cost of debt carried at 0%",
        )

    return WACCResolution(
        rate=wacc(
            cost_of_equity=cost_of_equity,
            cost_of_debt=cost_of_debt,
            equity_value=equity_value,
            debt_value=debt_value,
            tax_rate=tax_rate,
        ),
        status="calculated",
        debt_weight=debt_weight,
        reason=None,
    )


def wacc_sensitivity(
    *,
    cost_of_equity: float,
    equity_value: float,
    debt_value: float,
    tax_rate: float,
    rates: tuple[float, ...] = (0.0, 0.06, 0.08, 0.10, 0.12, 0.15),
) -> list[dict[str, float]]:
    """WACC across a range of plausible borrowing costs.

    This answers the only question that matters when the cost of debt was
    approximated: *does the assumption change the answer?* If WACC moves by a basis
    point between a 6% and a 15% cost of debt, the approximation is safe and saying
    so is more useful than either quoting a single figure or refusing outright. If
    it moves materially, the approximation is load-bearing and the valuation must
    not be presented as if it were measured.

    Returned as data rather than prose so a report can show the table and a reader
    can see the width rather than being told it is narrow.
    """
    total = equity_value + debt_value
    if total <= 0:
        return []
    out: list[dict[str, float]] = []
    for rate in rates:
        value = wacc(
            cost_of_equity=cost_of_equity,
            cost_of_debt=rate,
            equity_value=equity_value,
            debt_value=debt_value,
            tax_rate=tax_rate,
        )
        out.append({"cost_of_debt": rate, "wacc": value})
    return out


#: Materiality of an *approximation* on the answer, kept deliberately separate from
#: the validity of the calculation. These are different questions:
#:
#:   status                  was every input measured?     calculated / estimated / unavailable
#:   assumption_materiality  how much does the guess matter? low / moderate / high / undetermined
#:
#: A low materiality NEVER upgrades an estimate into a measurement. It says the guess
#: does not change the answer much; it does not say the input was observed. An
#: ``unavailable`` status overrides any materiality, because a rate that does not
#: exist cannot be made usable by showing a hypothetical one would have mattered
#: little.
MATERIALITY_LOW = "low"
MATERIALITY_MODERATE = "moderate"
MATERIALITY_HIGH = "high"
MATERIALITY_UNDETERMINED = "undetermined"

#: Basis-point spelling of the WACC spread bounding "low". Ten basis points is below
#: the noise of the inputs that *were* measured - the beta alone carries a standard
#: error several times larger - so a guess moving WACC by less than this cannot
#: change a conclusion the measured inputs already cannot reach.
LOW_MATERIALITY_WACC_SPREAD = 0.0010

#: A valuation move above this fraction means the approximation could flip a
#: buy/hold decision on its own. Used only when a DCF value exists and is valid.
HIGH_MATERIALITY_VALUE_SPREAD = 0.10

#: Repeated verbatim wherever materiality is reported, because the likeliest
#: misreading of a "low" label is that it upgrades the input.
LOW_MATERIALITY_DISCLOSURE = (
    "Low materiality means the approximation does not materially change WACC or the "
    "valuation. It does NOT mean the input was measured: the cost of debt remains "
    "unobservable, WACC remains an estimate, and the calculation status stays "
    "'estimated'."
)


@dataclass(frozen=True)
class AssumptionMateriality:
    """How much an approximation moves the answer. Not a statement of validity.

    Reported beside ``status`` and never replacing it. The two interact in only one
    direction: an ``unavailable`` status overrides any materiality.
    """

    level: str
    #: WACC observed across the sensitivity at plausible borrowing costs.
    wacc_spread: float | None
    #: Valuation observed across the same range. ``None`` when the DCF did not pass
    #: its other validity gates, because a spread across an invalid valuation says
    #: nothing about anything.
    value_spread: float | None
    #: What was measured, in words, so the level is auditable rather than asserted.
    basis: str
    #: Mandatory restatement that low materiality is not a measurement.
    note: str
    #: True when a DCF value existed and was valid, so the valuation spread is real.
    value_assessed: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "level": self.level,
            "wacc_spread_bp": (
                None if self.wacc_spread is None else round(self.wacc_spread * 10_000, 2)
            ),
            "value_spread_pct": (
                None if self.value_spread is None else round(self.value_spread * 100, 2)
            ),
            "value_assessed": self.value_assessed,
            "basis": self.basis,
            "note": self.note,
        }


def classify_wacc_materiality(
    *,
    status: str,
    sensitivity: list[dict[str, float]],
    value_low: float | None = None,
    value_high: float | None = None,
    value_assessed: bool = False,
    low_wacc_spread: float = LOW_MATERIALITY_WACC_SPREAD,
    high_value_spread: float = HIGH_MATERIALITY_VALUE_SPREAD,
) -> AssumptionMateriality:
    """Grade how much an approximated WACC assumption changes the answer.

    ``status`` gates everything:

    - ``calculated`` returns ``low`` with nothing assumed.
    - ``unavailable`` returns ``undetermined``, deliberately **not** ``low``. An
      approximation that was never usable has no narrower a range of outcomes for
      being immaterial, and letting this read ``low`` would invite exactly the
      upgrade the status rules forbid.
    - ``estimated`` is graded from the spread.

    ``value_low``/``value_high`` are per-share values at the ends of the WACC
    sensitivity, supplied **only** when the DCF passed its other validity gates.
    When absent the grade rests on WACC alone and says so, because a valuation
    spread computed on an invalid DCF is a number without meaning.

    Returns ``undetermined`` when the sensitivity is too thin to compute a spread,
    rather than defaulting to ``low``. Silence is not reassurance.
    """
    if status == "calculated":
        return AssumptionMateriality(
            level=MATERIALITY_LOW,
            wacc_spread=0.0,
            value_spread=None,
            basis="no input was approximated, so there is no assumption to quantify",
            note="WACC was calculated from measured inputs; no approximation applies.",
            value_assessed=False,
        )

    if status != "estimated":
        return AssumptionMateriality(
            level=MATERIALITY_UNDETERMINED,
            wacc_spread=None,
            value_spread=None,
            basis=(
                f"WACC status is '{status}', so there is no usable rate whose "
                "sensitivity could be quantified"
            ),
            note=(
                "Materiality is not assessed for an unavailable WACC. A narrow "
                "spread cannot make a rate that does not exist usable."
            ),
            value_assessed=False,
        )

    rates = [row["wacc"] for row in sensitivity if row.get("wacc") is not None]
    if len(rates) < 2:
        return AssumptionMateriality(
            level=MATERIALITY_UNDETERMINED,
            wacc_spread=None,
            value_spread=None,
            basis="sensitivity returned fewer than two rates, so no spread exists",
            note=LOW_MATERIALITY_DISCLOSURE,
            value_assessed=False,
        )

    wacc_spread = max(rates) - min(rates)

    value_spread: float | None = None
    if (
        value_assessed
        and value_low is not None
        and value_high is not None
        and value_low > 0
    ):
        value_spread = abs(value_high - value_low) / value_low

    suffix = (
        f"; valuation moves {value_spread:.1%}"
        if value_spread is not None
        else "; valuation not assessed"
    )

    # The valuation dominates when assessed: WACC can look stable while a
    # long-dated perpetuity amplifies it into a large per-share swing.
    if value_spread is not None and value_spread > high_value_spread:
        level = MATERIALITY_HIGH
        basis = (
            f"valuation moves {value_spread:.1%} across the WACC range "
            f"({wacc_spread * 10_000:.2f}bp of WACC), above {high_value_spread:.0%}"
        )
    elif wacc_spread <= low_wacc_spread:
        level = MATERIALITY_LOW
        basis = (
            f"WACC moves {wacc_spread * 10_000:.2f}bp across plausible borrowing "
            f"costs, within the {low_wacc_spread * 10_000:.0f}bp low bound{suffix}"
        )
    else:
        level = MATERIALITY_MODERATE
        basis = (
            f"WACC moves {wacc_spread * 10_000:.2f}bp across plausible borrowing "
            f"costs, beyond the {low_wacc_spread * 10_000:.0f}bp low bound{suffix}"
        )

    return AssumptionMateriality(
        level=level,
        wacc_spread=wacc_spread,
        value_spread=value_spread,
        basis=basis,
        note=LOW_MATERIALITY_DISCLOSURE,
        value_assessed=value_assessed,
    )


# -- lenders: residual income, not FCFF -------------------------------------
#
# A bank cannot be valued on FCFF: its debt is inventory, so enterprise value and
# WACC both lose their meaning. What replaces them is the residual-income
# relationship, which states the same economics through equity:
#
#     P/B = (ROE - g) / (Ke - g)
#
# It is the stable-growth special case of a residual income model, and it is
# deliberately published as a GRID rather than inverted to a fair value. Inverting
# it would produce a single number resting on three unmeasured inputs (sustainable
# ROE, g, Ke), which is exactly the failure this module exists to prevent.

#: Growth rates the grid spans. Not forecasts: a bank's g is bounded by
#: ROE x (1 - payout), so a constant g alongside a constant ROE is a modelling
#: device, and the grid is a sensitivity surface rather than five scenarios.
DEFAULT_GROWTH_GRID = (0.04, 0.05, 0.06, 0.07, 0.08)

#: The g used when the market's implied ROE is quoted. Mid-grid, and named in the
#: payload so a reader can see which column the figure came from.
DEFAULT_IMPLIED_GROWTH = 0.06

#: Below this the spread between ROE and g is too thin for the formula to be stable.
MIN_ROE_GROWTH_SPREAD = 0.001


def justified_price_to_book(roe: float, growth: float, cost_of_equity: float) -> float:
    """P/B consistent with a sustainable ROE, for a lender.

    Raises :class:`DCFError` rather than returning a negative or explosive multiple:
    an ROE below g means the bank is shrinking, which the stable-growth formula
    cannot represent, and a Ke at or below g makes the denominator non-positive.
    """
    if cost_of_equity <= growth:
        raise DCFError(
            f"cost of equity {cost_of_equity!r} must exceed growth {growth!r}; "
            "otherwise the perpetuity has no finite value"
        )
    if roe - growth < -MIN_ROE_GROWTH_SPREAD:
        raise DCFError(
            f"sustainable ROE {roe!r} is below growth {growth!r}: the bank would be "
            "shrinking its book, which this stable-growth form cannot represent"
        )
    return (roe - growth) / (cost_of_equity - growth)


def implied_sustainable_roe(
    *, price_to_book: float, growth: float, cost_of_equity: float
) -> float:
    """The ROE a bank must sustain forever to justify its observed P/B.

    This is the question an investor actually has: not "what is it worth" but
    "what return does this price assume, and is that credible against what the bank
    earns?" Inverting P/B = (ROE-g)/(Ke-g) gives ROE = P/B x (Ke-g) + g.
    """
    if cost_of_equity <= growth:
        raise DCFError(
            f"cost of equity {cost_of_equity!r} must exceed growth {growth!r}"
        )
    if price_to_book <= 0:
        raise DCFError(f"price-to-book {price_to_book!r} must be positive")
    return price_to_book * (cost_of_equity - growth) + growth


def lender_valuation_grid(
    *,
    roe: float,
    cost_of_equity: float,
    growth_rates: tuple[float, ...] = DEFAULT_GROWTH_GRID,
    price_to_book: float | None = None,
) -> dict[str, object]:
    """Justified P/B across a ROE and growth grid, plus what the price implies.

    Returned as data with every input named, so a report can show the surface and a
    reader can see how far the answer moves. A single fair value is deliberately not
    produced: ``implied_sustainable_roe`` is the interpretable output, because it
    turns the model into a testable claim about the bank's returns rather than a
    price target resting on three guesses.
    """
    if cost_of_equity <= 0:
        raise DCFError(f"cost of equity {cost_of_equity!r} must be positive")

    rows: list[dict[str, object]] = []
    for growth in growth_rates:
        cells: dict[str, float | None] = {}
        for scenario_roe in (roe, 0.11, 0.14, 0.17, 0.20, 0.22):
            key = f"{scenario_roe:.2%}"
            try:
                cells[key] = justified_price_to_book(
                    scenario_roe, growth, cost_of_equity
                )
            except DCFError:
                # Below the formula's domain. Reported as null, not as a number
                # that happens to be negative or enormous.
                cells[key] = None
        rows.append({"growth": growth, "justified_pb": cells})

    implied = None
    if price_to_book is not None:
        implied = implied_sustainable_roe(
            price_to_book=price_to_book,
            growth=DEFAULT_IMPLIED_GROWTH,
            cost_of_equity=cost_of_equity,
        )

    return {
        "basis": "residual income, stable growth: P/B = (ROE - g) / (Ke - g)",
        "actual_roe": roe,
        "cost_of_equity": cost_of_equity,
        "price_to_book": price_to_book,
        "grid": rows,
        "implied_roe_at_growth": DEFAULT_IMPLIED_GROWTH if implied is not None else None,
        "implied_sustainable_roe": implied,
        "roe_gap_to_implied": None if implied is None else implied - roe,
        "not_a_target_price": (
            "This is a relationship, not a valuation. It returns a justified P/B for "
            "a GIVEN sustainable ROE, and it does not establish what that ROE will be. "
            "Do not invert it to a fair value without evidence for ROE, g and Ke."
        ),
        "limits": [
            "stable growth: a bank mid-integration or mid-recovery is not in steady state",
            (
                "constant g with constant ROE is self-inconsistent; g is bounded by "
                "ROE x (1 - payout), so read the grid as a sensitivity surface"
            ),
            (
                "ROE here is SUSTAINABLE, not trailing; the trailing figure is an "
                "input, not the answer"
            ),
            (
                "book value is accounting, not economic - a smaller limitation for a "
                "lender than for an industrial, but not zero"
            ),
        ],
    }


def check_terminal_growth(terminal_growth: float, risk_free: float) -> None:
    """Refuse a perpetual growth rate the currency cannot support.

    The ceiling is the **clean** risk-free rate. Growing faster than that forever
    implies the company outgrows the economy it sells into, which is arithmetically
    possible only for a firm that eventually becomes the whole economy.
    """
    if terminal_growth < 0:
        raise DCFError(
            f"terminal growth {terminal_growth!r} is negative; a perpetuity cannot "
            "shrink forever"
        )
    if terminal_growth > risk_free:
        raise DCFError(
            f"terminal growth {terminal_growth:.2%} exceeds the risk-free rate "
            f"{risk_free:.2%}; a perpetuity growing faster than the discount "
            "anchor outgrows the economy it sells into. Cap it at or below Rf."
        )


def discounted_cash_flow(
    *,
    base_fcff: float,
    wacc: float,
    terminal_growth: float,
    risk_free: float,
    years: int = MAX_TERMINAL_YEARS,
    growth_rate: float = 0.0,
    net_debt: float = 0.0,
    shares: float | None = None,
    cyclical: bool = False,
    bridge: EquityBridge | None = None,
) -> DCFResult:
    """Value a business on its free cash flow to the firm.

    ``base_fcff`` is the most recent twelve months, from :func:`twelve_months`.
    ``growth_rate`` applies to each of ``years`` explicit periods, after which the
    terminal value uses ``terminal_growth`` in perpetuity.

    ``risk_free`` is the clean rate, used only to bound ``terminal_growth``.

    **``net_debt`` alone is only right for a simple company.** It subtracts debt net
    of cash and nothing else, so it ignores minority interests, non-operating
    holdings and - most importantly for Indian tech and consumer names - the option
    pool. Pass a :class:`~equity_research.bridge.EquityBridge` via ``bridge`` to walk
    the full bridge; ``net_debt`` then serves as the fallback when no bridge is given.

    Raises :class:`DCFError` for a growth rate above the risk-free anchor, a WACC at
    or below terminal growth (the perpetuity diverges), or a non-positive base.
    """
    if base_fcff <= 0:
        raise DCFError(
            f"base FCFF {base_fcff:,.0f} is not positive; a DCF on negative cash flow "
            "needs a different model, not a negative enterprise value"
        )
    if wacc <= terminal_growth:
        raise DCFError(
            f"WACC {wacc:.2%} must exceed terminal growth {terminal_growth:.2%}, or the "
            "perpetuity has no finite value"
        )
    check_terminal_growth(terminal_growth, risk_free)
    if not 1 <= years <= 40:
        raise DCFError(f"projection of {years} years is outside 1-40")

    projected = []
    nominal = []
    cash = base_fcff
    for year in range(1, years + 1):
        cash *= 1 + growth_rate
        nominal.append(cash)
        projected.append(cash / (1 + wacc) ** year)

    # The perpetuity starts from the year-`years` cash flow in **nominal** terms.
    # Using the discounted figure here and dividing by (1+wacc)**years again applies
    # the discount factor twice, which understated the terminal value by a factor of
    # (1+wacc)**years - a 25% error at 10% over 5 years.
    terminal = nominal[-1] * (1 + terminal_growth) / (wacc - terminal_growth)
    terminal_present = terminal / (1 + wacc) ** years

    discounted = sum(projected)

    if bridge is not None:
        # The full bridge: failure adjustment, then debt, minorities, cash,
        # non-operating items, and the option claim.
        enterprise = bridge.operating_value(discounted, terminal_present)
        equity = bridge.common_equity(enterprise)
        per_share = bridge.value_per_share(enterprise, shares) if shares else None
        notes = bridge.unpriced_notes()
        warning = "; ".join(notes) if notes else None
    else:
        enterprise = discounted + terminal_present
        equity = enterprise - net_debt
        per_share = equity / shares if shares else None
        warning = None

    if cyclical:
        cyclical_note = CyclicalWarning().message
        warning = f"{warning}; {cyclical_note}" if warning else cyclical_note

    return DCFResult(
        enterprise_value=enterprise,
        equity_value=equity,
        value_per_share=per_share,
        terminal_value=terminal,
        terminal_share=terminal_present / enterprise if enterprise else 0.0,
        wacc=wacc,
        terminal_growth=terminal_growth,
        years=years,
        base_fcff=base_fcff,
        warning=warning,
    )



#: Industries where FCFF is meaningless rather than merely awkward. For a lender,
#: debt is raw material, so capex, working capital and WACC all lose their meaning -
#: these are valued on FCFE, DDM, or P/B against ROE.
FINANCIAL_INDUSTRIES = (
    "banks",
    "credit services",
    "insurance",
    "mortgage",
    "capital markets",
)

#: Industries whose cash flow swings with a commodity cycle. A DCF still works, but
#: only on mid-cycle margins, so these warn rather than being refused.
CYCLICAL_INDUSTRIES = (
    "steel",
    "aluminum",
    "copper",
    "oil & gas",
    "coal",
    "chemicals",
    "shipping",
    "paper",
    "cement",
    "mining",
)


def check_business_type(sector: str | None, industry: str | None) -> str | None:
    """Refuse lenders; warn on cyclicals; otherwise allow.

    Returns the cyclical warning text, or ``None`` when nothing needs saying.

    Matching is on ``industry`` as well as ``sector`` because the sector label is too
    coarse: Yahoo files both HDFC Bank and Bajaj Finance under "Financial Services",
    and the second is an NBFC whose loans are equally raw material.

    Raises :class:`UnsupportedBusiness` for a lender. A missing label is allowed
    through rather than blocked - refusing to value a company because Yahoo lacks
    metadata would be over-correction.
    """
    haystack = f"{sector or ''} {industry or ''}".lower()
    for name in FINANCIAL_INDUSTRIES:
        if name in haystack:
            raise UnsupportedBusiness(
                f"{industry or sector} is a lender: debt is raw material, not "
                "financing, so FCFF, capex and WACC are all meaningless. Value it on "
                "FCFE or a dividend discount model, and check P/B against ROE."
            )
    if any(name in haystack for name in CYCLICAL_INDUSTRIES):
        return CyclicalWarning().message
    return None


# -- unit sanity ------------------------------------------------------------

#: Cash flow as a share of revenue. Outside this band the figures are suspect.
MIN_CFO_TO_REVENUE = 0.0
MAX_CFO_TO_REVENUE = 0.8

#: Revenue as a multiple of shares - a crude "is this per-share or in crores?" guard.
MIN_REVENUE_PER_SHARE = 1.0
MAX_REVENUE_PER_SHARE = 50_000.0

#: A quoted market cap and a quoted share price must agree to within this fraction.
#: Rupees against crores is the usual cause of a ten-fold disagreement, which is far
#: outside any genuine rounding.
MARKET_CAP_TOLERANCE = 0.02


def unit_sanity(
    revenue: float | None,
    cfo: float | None,
    *,
    shares: float | None = None,
) -> list[str]:
    """Obvious unit or scaling errors in a period's figures, as human-readable notes.

    A ten-fold error is the classic failure when mixing rupees with crores, and it
    survives every downstream check that only looks at ratios: a DCF fed ten times
    the cash flow produces ten times the value, which then looks plausible against
    a share price that was scaled the same way. That is why the guards here are on
    absolute magnitudes as well as ratios.

    ``revenue_per_share`` is the useful tell, because it is independent of the
    cash-flow statement: a rupee revenue divided by a share count lands in the
    thousands for a real company, so a value in the tens means the revenue is
    probably already in crores.

    Returns an empty list when nothing looks wrong. It does not raise, because an
    implausible figure is a caveat on a valuation rather than a reason to refuse
    one - and a genuine net-cash commodity producer can put CFO comfortably above
    the ratio band's usual range.
    """
    notes: list[str] = []

    if revenue is None or revenue <= 0:
        notes.append(f"revenue is {revenue!r}: cannot check scale")
        return notes

    if cfo is not None:
        ratio = cfo / revenue
        if not (MIN_CFO_TO_REVENUE <= ratio <= MAX_CFO_TO_REVENUE):
            notes.append(
                f"CFO is {ratio:.2f}x revenue, outside "
                f"{MIN_CFO_TO_REVENUE:.1f}-{MAX_CFO_TO_REVENUE:.1f}: check units"
            )

    if shares:
        per_share = revenue / shares
        if not (MIN_REVENUE_PER_SHARE <= per_share <= MAX_REVENUE_PER_SHARE):
            notes.append(
                f"revenue per share is {per_share:,.1f}, outside "
                f"{MIN_REVENUE_PER_SHARE:,.0f}-{MAX_REVENUE_PER_SHARE:,.0f}: "
                "revenue and shares are probably in different units"
            )

    return notes


#: A market cap more than this many times trailing revenue is not impossible, but
#: it is far enough from ordinary that a report should justify it rather than
#: state it. 50x covers the most expensive quality names in the index; a 10x
#: units slip routinely lands at 60x or more, which is how the MACPOWER error
#: (25,360cr on 402cr of revenue = 63x) announced itself and was ignored.
MAX_CREDIBLE_PRICE_TO_SALES = 50.0


def price_to_sales_agrees(
    market_cap: float | None,
    revenue: float | None,
    *,
    label: str = "market cap",
) -> list[str]:
    """Flag a market cap that implies an implausible multiple of revenue.

    This is the coarsest check in the module and the one that catches a slip no
    identity check can: when the same wrong factor is applied to a *derived*
    figure, ``market_cap / price / shares`` still closes perfectly, because all
    three were computed from the same mis-scaled number. Magnitude against a
    quantity that was *not* derived from it is what breaks the tie.

    A 10x-too-large market cap does not look absurd next to a share price. It
    looks absurd next to revenue, which is why this is worth asking.
    """
    if not market_cap or not revenue or revenue <= 0:
        return []
    multiple = market_cap / revenue
    if multiple <= MAX_CREDIBLE_PRICE_TO_SALES:
        return []
    return [
        (
            f"{label} implies {multiple:,.1f}x trailing revenue, above "
            f"{MAX_CREDIBLE_PRICE_TO_SALES:,.0f}x: the figure, the revenue, or a "
            "unit conversion is wrong. A factor-of-ten slip lands here."
        )
    ]


def market_cap_agrees(
    market_cap: float | None,
    price: float | None,
    shares: float | None,
    *,
    implied_shares: float | None = None,
    currency: str = "INR",
) -> list[str]:
    """Check that a quoted market cap is consistent with price and share count.

    This is the identity that catches a written-up figure rather than a computed
    one: a valuation table can be entirely correct and the sentence beside it can
    still say "74,543cr" where the data says Rs 74,543,659,770, which is 7,454cr.
    Dividing rupees by a crore is a 10**7 shift and getting it wrong by one power
    of ten produces a number that is still plausible in isolation - Rs 7,454cr is
    a mid-cap, Rs 74,543cr is a large-cap, and nothing about either figure looks
    impossible next to a share price.

    **Share basis.** The identity only means anything when all three inputs
    describe the same shares, and a vendor's numbers often do not agree. Google
    reports 5.888bn Class A shares against a market cap covering all three
    classes, so ``market_cap / shares`` comes out at 589.83 for a 282.49 price -
    a 109% gap that is a share-class mismatch, not a units error. The same holds
    for Meta (15%) and Berkshire's B shares (51%). In every one of those,
    ``impliedSharesOutstanding`` divides the market cap back to the quoted price
    exactly, which is what makes it the right denominator.

    So ``implied_shares`` is tried first and silences the check when it agrees.
    A mismatch is only reported when no candidate reproduces the price, which
    keeps the guard aimed at a real factor-of-ten slip instead of firing on
    every dual-class listing. ADRs are unaffected: the vendor keeps a single
    consistent basis per symbol, so INFY.NS and INFY both agree as quoted.

    ``currency`` only labels the note; the units are whatever the caller used, as
    long as all inputs are in the same one.
    """
    if not market_cap or not price:
        return []

    candidates = [
        ("shares outstanding", shares),
        ("implied shares outstanding", implied_shares),
    ]
    usable = [(name, n) for name, n in candidates if n]
    if not usable:
        return []

    for _name, count in usable:
        if abs(market_cap / count - price) / price <= MARKET_CAP_TOLERANCE:
            return []

    name, count = usable[-1]
    implied = market_cap / count
    error = abs(implied - price) / price
    direction = "above" if implied > price else "below"

    # A whole-share-class gap looks nothing like a power of ten, so say which
    # one this is rather than blaming units for a dual-class listing.
    hint = (
        "If the company has more than one share class, no single count will "
        "reproduce the price and this check cannot be used."
        if error < 5
        else f"A factor near 10 means one figure is in {currency} and the other in crores."
    )
    return [
        (
            f"market cap {market_cap:,.0f} and price {price:,.2f} disagree: "
            f"{market_cap:,.0f} over {name} {count:,.0f} is {implied:,.2f}, "
            f"{error:.0%} {direction} the quoted price. {hint}"
        )
    ]


def base_year_check(base_fcff: float, history: list[float]) -> str | None:
    """Warn when the projected base year is not representative of the history.

    A DCF grows one number for ten years and then capitalises it forever, so the
    choice of base year decides most of the answer. On a company whose free cash
    flow halves and then doubles, the same model returns wildly different values
    from the same discount rate - SSWL swings from Rs 66 to Rs 212 per share
    between its weak and its strong year - and the output carries no sign that it
    did.

    The check is about dispersion, not about the base's distance from the mean:
    SSWL's base year sits at 91% of its two-year average, which looks harmless,
    while one year is 137% of the mean and the other 54%. The same model returns
    Rs 66 from one and Rs 212 from the other. A base close to the average is no
    comfort when the years either side of it are far apart.
    """
    usable = [v for v in history if v is not None and v != 0]
    if len(usable) < 2:
        return None
    average = sum(usable) / len(usable)
    if average <= 0:
        return (
            "free cash flow changes sign across the reported years, so a single "
            "base year is not representative"
        )
    spread = (max(usable) - min(usable)) / abs(average)
    if spread > VOLATILE_BASE_RANGE:
        return (
            f"free cash flow ranged {min(usable):,.0f}-{max(usable):,.0f} over "
            f"{len(usable)} years ({spread:.0%} of the average): the per-share "
            "figure depends on which year is projected. Re-run on a mid-cycle base."
        )
    return None


#: How a DCF base year is chosen from the filed history.
#:
#: ``latest`` is what a naive model does: grow the most recent twelve months. It is
#: the right choice for a stable business and a trap for a cyclical one, since the
#: most recent year may be a peak or a trough. ``average`` projects the mean of the
#: filed full years, which is the standard normalisation and the only base that does
#: not depend on which year happens to be last in the feed.
BASE_LATEST = "latest"
BASE_AVERAGE = "average"
BASE_METHODS = (BASE_LATEST, BASE_AVERAGE)


def normalised_base(
    history: list[float], *, method: str = BASE_AVERAGE
) -> tuple[float, str]:
    """A base FCFF from the filed full years, with a note naming how it was chosen.

    ``method="average"`` returns the mean of the usable years and refuses when that
    mean is non-positive, because averaging a loss-making and a profitable year into
    a small positive number would be a fabricated base rather than a normalised one.
    ``method="latest"`` returns the most recent usable year unchanged, which keeps
    every existing caller's answer identical.

    The note is returned alongside the value so a payload can state *which* base it
    grew without the caller having to reconstruct the choice from the number.
    """
    if method not in BASE_METHODS:
        raise DCFError(
            f"base method {method!r} is not one of {BASE_METHODS}"
        )
    usable = [float(v) for v in history if v is not None]
    if not usable:
        raise DCFError(
            "the filed history carries no full-year FCFF, so no base year can be "
            "chosen; a half-year window is not a substitute for a filed year"
        )

    if method == BASE_LATEST:
        value = usable[-1]
        if value <= 0:
            raise DCFError(
                f"the most recent full year's FCFF is {value:,.0f}, which is not "
                "positive; averaging would hide a loss, so pick a different model"
            )
        return value, "latest filed full year"

    average = sum(usable) / len(usable)
    if average <= 0:
        raise DCFError(
            f"the {len(usable)}-year average FCFF is {average:,.0f}, which is not "
            "positive; a DCF on it would be fiction"
        )
    return average, f"mean of {len(usable)} filed full years"


def base_envelope(history: list[float]) -> dict[str, float] | None:
    """The trough, average and peak of the filed full years.

    A single point estimate from a volatile history presents one of three possible
    answers as if it were *the* answer. This returns all three to the caller so a
    payload can show the width instead. Returns ``None`` when there is nothing to
    span - fewer than one usable year, or a non-positive average (where a multiple of
    the mean is meaningless).
    """
    usable = [float(v) for v in history if v is not None]
    if not usable:
        return None
    average = sum(usable) / len(usable)
    if average <= 0:
        return None
    return {"trough": min(usable), "average": average, "peak": max(usable)}


