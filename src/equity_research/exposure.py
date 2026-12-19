"""How much of a company's revenue carries a country's risk.

The country premium in CAPM is not the same for every Indian company, so it is
scaled by lambda. See :class:`RevenueExposure`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RevenueExposure:
    """How much of a company's revenue is exposed to a country's risk.

    The CAPM country premium is not the same for every Indian company. A domestic
    bank faces India's full country risk, so ``lambda_ = 1``. An IT exporter earning
    mostly in dollars faces much less of it. Damodaran's term for this weighting is
    lambda, and it scales the **country risk premium only** - never the mature
    market premium, which is not India-specific.

    ``lambda_`` may be supplied directly, or derived from a revenue breakdown by
    region. Both are kept because the two arrive at different moments: a breakdown is
    what an annual report gives you, while a direct lambda is what you use once you
    have already done that arithmetic.

    **There is no automatic source for this.** Indian geographic revenue segments
    are not in the exchange XBRL the rest of this package reads, and Yahoo's regional
    breakdown is sparse and stale for NSE names. So the default is 1.0 - full
    domestic exposure - and using it warns, because assuming an exporter is domestic
    overstates its cost of equity.
    """

    lambda_: float = 1.0
    source: str = "assumed domestic"
    #: ``{region: revenue_share}`` when known, purely for provenance and reporting.
    breakdown: dict[str, float] | None = None

    def __post_init__(self) -> None:
        if isinstance(self.lambda_, bool) or not isinstance(self.lambda_, (int, float)):
            raise TypeError("lambda_ must be a number")
        if not 0 <= self.lambda_ <= 2:
            # Above 2 implies more exposure than a purely domestic firm, which is
            # possible only with contrived operations; treat it as a mistake.
            raise ValueError(
                f"lambda_ {self.lambda_!r} is outside [0, 2]; 1.0 is a fully "
                "domestic company and 0 is no exposure at all"
            )

    @classmethod
    def from_breakdown(
        cls, breakdown: dict[str, float], *, home: str = "India", source: str = "segments"
    ) -> RevenueExposure:
        """Derive lambda from a ``{region: share}`` revenue split.

        Lambda is the **home** share: the fraction of revenue carrying Indian
        country risk. Shares are normalised, so they may be decimals or percentages
        and need not sum to exactly 1.
        """
        if not breakdown:
            raise ValueError("breakdown must not be empty")
        if any(share < 0 for share in breakdown.values()):
            raise ValueError("revenue shares must not be negative")
        total = sum(breakdown.values())
        if total <= 0:
            raise ValueError("revenue shares must sum to a positive number")
        home_share = sum(
            share for region, share in breakdown.items() if region.strip().lower() == home.lower()
        )
        return cls(
            lambda_=home_share / total,
            source=source,
            breakdown=dict(breakdown),
        )

    def describe(self) -> str:
        detail = ""
        if self.breakdown:
            total = sum(self.breakdown.values())
            parts = ", ".join(
                f"{region} {share / total:.0%}" for region, share in self.breakdown.items()
            )
            detail = f" from {parts}"
        return f"lambda {self.lambda_:.2f} ({self.source}{detail})"


#: A company assumed to earn all its revenue in India. Using this warns.
DOMESTIC = RevenueExposure(lambda_=1.0, source="assumed domestic")
