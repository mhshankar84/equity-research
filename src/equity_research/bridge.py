"""The EV -> equity bridge, and why a per-share figure needs one.

``discounted_cash_flow`` produces a value of *operating assets*. Turning that into a
share price means walking a bridge that Damodaran's own spreadsheets itemise, and
that a net-debt-only model gets badly wrong for exactly the companies people value:

* an Indian tech or consumer name with a large ESOP pool (Zomato, Paytm, Swiggy) -
  options dilute the common shareholders, so they are subtracted;
* a conglomerate with minority stakes and cross-holdings (Reliance, Tata Motors,
  Bajaj Finserv) - the minority interest is not the parent's, so it is subtracted,
  while unconsolidated holdings the parent does own are added.

Verified against Damodaran's Zomato IPO sheet, starting from the two present values
it reports (50,979.90 of ten-year FCFF and 225,869.40 of terminal value)::

    PV(CF) + PV(terminal)                      276,849.30
    x (1 - p_fail) + p_fail x distress          263,006.83
    - debt, - minority, + cash,
      + IPO proceeds, + non-operating           397,374.81
    - options                                   324,130.28
    / shares (7,946.68m)                             40.79

Every step reconciles to the paisa. The **terminal value itself is not reproduced**:
its numerator is not any single cell in the sheet, so this module takes the present
value of the terminal as an input rather than recomputing it. Testing the bridge is
therefore meaningful in a way that reverse-engineering Damodaran's cell internals
would not be.
"""

from __future__ import annotations

from dataclasses import dataclass


class BridgeError(ValueError):
    """The bridge cannot produce a meaningful share price."""


@dataclass(frozen=True)
class EquityBridge:
    """The items between a value of operating assets and a value per share.

    Every field defaults to 0.0 so a mature, unlevered, single-entity company can
    pass nothing. The defaults are **not** silent though: :meth:`unpriced_notes`
    reports which optional items were left at zero, so a caller can distinguish
    "there are no options" from "nobody priced them".
    """

    #: Total debt, including lease liabilities under Ind AS 116.
    debt: float = 0.0
    #: Cash and marketable securities.
    cash: float = 0.0
    #: Non-controlling interest - not the parent shareholders' claim.
    minority_interest: float = 0.0
    #: Cross-holdings, surplus property, unconsolidated joint ventures.
    non_operating_assets: float = 0.0
    #: Cash raised and staying in the firm, as in an IPO whose proceeds fund growth.
    ipo_proceeds: float = 0.0
    #: Employee options and similar dilutive claims, valued as the sheet does.
    options_value: float = 0.0
    #: Probability the business fails, 0 to 1.
    failure_probability: float = 0.0
    #: What the operating assets are worth if it does fail.
    distress_proceeds: float = 0.0

    def __post_init__(self) -> None:
        if not 0 <= self.failure_probability <= 1:
            raise BridgeError(
                f"failure_probability {self.failure_probability!r} is not a probability"
            )
        for name in ("debt", "cash", "minority_interest", "non_operating_assets",
                     "ipo_proceeds", "options_value", "distress_proceeds"):
            if getattr(self, name) < 0:
                raise BridgeError(f"{name} must not be negative")

    @property
    def has_options(self) -> bool:
        return self.options_value > 0

    def operating_value(self, present_value: float, terminal_present_value: float) -> float:
        """Sum of the discounted cash flows, adjusted for the chance of failure."""
        unadjusted = present_value + terminal_present_value
        if self.failure_probability == 0:
            return unadjusted
        return (
            (1 - self.failure_probability) * unadjusted
            + self.failure_probability * self.distress_proceeds
        )

    def equity_value(self, operating_value: float) -> float:
        """Operating assets, less debt and minorities, plus cash and non-operating items."""
        return (
            operating_value
            - self.debt
            - self.minority_interest
            + self.cash
            + self.ipo_proceeds
            + self.non_operating_assets
        )

    def common_equity(self, operating_value: float) -> float:
        """Equity after the option holders' claim is removed."""
        return self.equity_value(operating_value) - self.options_value

    def value_per_share(
        self, operating_value: float, shares: float
    ) -> float:
        """Value attributable to each common share.

        Raises :class:`BridgeError` when shares are not positive, since a per-share
        figure divided by nothing is worse than no figure.
        """
        if shares is None or shares <= 0:
            raise BridgeError(f"shares must be positive, got {shares!r}")
        return self.common_equity(operating_value) / shares

    def unpriced_notes(self) -> tuple[str, ...]:
        """Optional items left at zero, so a caller knows what was not modelled."""
        notes = []
        if not self.has_options:
            notes.append(
                "options_value is 0: ESOP dilution is not priced. For a company with "
                "a material option pool this overstates the value per share."
            )
        if self.non_operating_assets == 0:
            notes.append(
                "non_operating_assets is 0: cross-holdings and unconsolidated stakes "
                "are not included."
            )
        if self.failure_probability == 0:
            notes.append(
                "failure_probability is 0: no distress adjustment is applied."
            )
        return tuple(notes)
