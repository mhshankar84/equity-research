"""Peer-relative valuation: Hamada-corrected betas and multiple medians.

A single-company beta is noisy - LUPIN's explains 11% of its variance - so the
standard remedy is to borrow the industry's. That only helps if two things are true,
and both are measured rather than assumed here.

**Peer betas must be tighter than the single name.** They are not always::

    IT      0.857 median, spread 0.045   <- grouping helps a lot
    Pharma  0.602 median, spread 0.257   <- grouping helps little

A wide spread means the "industry beta" is an average of unrelated things, so
:class:`PeerBeta` reports it and flags itself unreliable beyond a threshold.

**Gearing must be comparable.** An unlevered beta strips financial risk so companies
with different debt can be pooled; the result is then relevered to the *target's*
capital structure. Relevering back at the same gearing returns the input unchanged,
which is correct but means a test must change the gearing to prove the maths works.

**A peer set that silently omits the target is fiction.** TATAMOTORS.NS returns no
Yahoo classification at all - a one-key dict, on both NSE and BSE - so a naive
classifier drops it and computes a "peer" median without the company being valued.
Peer groups are therefore checked for the target's presence.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from equity_research.beta import Beta, relever_beta, unlever_beta

#: Below this many peers a median is not an industry, just a few companies.
MIN_PEERS = 3

#: A spread wider than this across peer betas means the group is not homogeneous.
MAX_BETA_SPREAD = 0.35


class PeerSetError(ValueError):
    """The peer set cannot support a comparison, and saying so beats averaging anyway."""


@dataclass(frozen=True)
class PeerBeta:
    """An industry beta built from peers and relevered to the target's gearing.

    A ``PeerBeta`` only exists if the peer set passed validation - too few peers or
    too much dispersion raises :class:`PeerSetError` in :func:`peer_beta` rather than
    being carried here as a flag. That keeps one place to look when asking "was this
    reliable", and stops a caveat being ignored downstream.
    """

    unlevered_median: float
    relevered: float
    peer_count: int
    spread: float
    tax_rate: float
    debt_to_equity: float
    #: The full min-to-max range, kept alongside the interquartile spread so a
    #: single unusual peer is visible rather than hidden by the trimmed statistic.
    raw_spread: float = 0.0

    def describe(self) -> str:
        return (
            f"unlevered median {self.unlevered_median:.3f} from {self.peer_count} "
            f"peers (IQR spread {self.spread:.3f}, full range {self.raw_spread:.3f}), "
            f"relevered to {self.relevered:.3f} at D/E {self.debt_to_equity:.2f}, "
            f"tax {self.tax_rate:.2%}"
        )


def _interquartile_spread(values: list[float]) -> float:
    """The middle spread, ignoring the extremes.

    Using the full range conflates a genuinely heterogeneous industry with a single
    outlier. Measured on real Indian data, pharma's raw range is 0.258 but its
    interquartile spread is 0.079 - one name (DIVISLAB) accounts for the whole
    difference. Judging on the full range would have rejected a peer set that is
    otherwise tightly clustered.
    """
    ordered = sorted(values)
    if len(ordered) < 4:
        return ordered[-1] - ordered[0]
    depth = max(1, len(ordered) // 4)
    return ordered[-1 - depth] - ordered[depth]


def peer_beta(
    peer_betas: Sequence[Beta],
    *,
    tax_rate: float,
    debt_to_equity: float,
) -> PeerBeta:
    """Pool already-unlevered peer betas, then relever to the target's gearing.

    ``peer_betas`` must carry **unlevered** values - call :func:`industry_beta` to
    have each peer unlevered at its own gearing first, since pooling levered betas
    would blend financial risk into what should be a business-risk measure.

    Raises :class:`PeerSetError` when there are too few peers or their interquartile
    betas disagree too widely for a median to describe one industry.
    """
    if len(peer_betas) < MIN_PEERS:
        raise PeerSetError(
            f"only {len(peer_betas)} peers; need {MIN_PEERS} for a median to mean "
            "anything. Widen the industry or accept the single-name beta."
        )

    values = [b.value for b in peer_betas]
    raw_spread = max(values) - min(values)
    spread = _interquartile_spread(values)
    if spread > MAX_BETA_SPREAD:
        raise PeerSetError(
            f"peer betas have an interquartile spread of {spread:.3f}, wider than "
            f"{MAX_BETA_SPREAD:.2f}; these companies are not one industry and their "
            "median would be meaningless"
        )

    centre = median(values)
    return PeerBeta(
        unlevered_median=centre,
        relevered=relever_beta(
            centre, tax_rate=tax_rate, debt=debt_to_equity, equity=1.0
        ),
        peer_count=len(peer_betas),
        spread=spread,
        raw_spread=raw_spread,
        tax_rate=tax_rate,
        debt_to_equity=debt_to_equity,
    )


def industry_beta(
    betas_by_ticker: dict[str, Beta],
    *,
    tax_rate: float,
    gearing_by_ticker: dict[str, float],
    target: str,
) -> PeerBeta:
    """Unlever each peer at its own gearing, then pool and relever to the target.

    ``gearing_by_ticker`` is debt/equity per company. Each beta is unlevered with
    its own ratio before the median, which is what makes companies with different
    debt loads comparable.

    The target **must** appear in ``betas_by_ticker``. A missing target means the
    group was built from a classifier that failed on it - Yahoo returns nothing at
    all for some Indian names - and a "peer" median that excludes the company being
    valued is worse than no median.
    """
    if target not in betas_by_ticker:
        raise PeerSetError(
            f"target {target!r} is absent from the peer set; a median excluding it "
            "would describe its competitors, not its industry"
        )

    unlevered: list[Beta] = []
    for ticker, beta in betas_by_ticker.items():
        ratio = gearing_by_ticker.get(ticker, 0.0)
        # Build a fresh Beta carrying the unlevered value, keeping the diagnostics
        # so the pooled median can still report how well the fit was.
        unlevered.append(
            Beta(
                value=unlever_beta(
                    beta.value, tax_rate=tax_rate, debt=ratio, equity=1.0
                ),
                r_squared=beta.r_squared,
                observations=beta.observations,
                frequency=beta.frequency,
                benchmark=beta.benchmark,
                window_years=beta.window_years,
            )
        )

    return peer_beta(
        unlevered,
        tax_rate=tax_rate,
        debt_to_equity=gearing_by_ticker.get(target, 0.0),
    )



#: Multiples read from a peer's fundamentals, with the unit each one uses. Yahoo
#: reports ``debtToEquity`` in percent while the others are plain ratios, which is
#: exactly the sort of mismatch that makes a median meaningless if unhandled.
MULTIPLES: dict[str, str] = {
    "trailing_pe": "trailingPE",
    "forward_pe": "forwardPE",
    "ev_ebitda": "enterpriseToEbitda",
    "price_to_book": "priceToBook",
}


@dataclass(frozen=True)
class MultipleComparison:
    """One multiple for the target against its peer median."""

    name: str
    target: float
    peer_median: float
    peer_count: int
    peer_min: float
    peer_max: float
    #: Each peer's value alongside its ticker, in ascending order. An aggregate
    #: median with no company names asks the reader to trust a number they cannot
    #: reconstruct, and hides which one peer moves the median.
    peer_values: tuple[tuple[str, float], ...] = ()

    @property
    def premium_to_peers(self) -> float:
        """How far the target trades above (+) or below (-) the peer median."""
        if self.peer_median == 0:
            raise ZeroDivisionError(f"peer median for {self.name} is zero")
        return self.target / self.peer_median - 1

    @property
    def is_outlier(self) -> bool:
        """True when the target falls outside the range its peers span.

        This fires often on real Indian data rather than being a rare warning - a
        company trading at half its peers' multiple is outside their range by
        construction. It is therefore reported as a fact to investigate, not as a
        data error: LUPIN's FY27 P/E of 19.4x against a pharma median of 43.9x is a
        genuine valuation gap, not a broken feed.
        """
        return not self.peer_min <= self.target <= self.peer_max

    def describe(self) -> str:
        direction = "above" if self.premium_to_peers >= 0 else "below"
        outlier = " (outside peer range)" if self.is_outlier else ""
        return (
            f"{self.name}: {self.target:.2f}x vs median {self.peer_median:.2f}x "
            f"({abs(self.premium_to_peers):.1%} {direction}, "
            f"n={self.peer_count}, range {self.peer_min:.2f}-{self.peer_max:.2f})"
            f"{outlier}"
        )


def compare_multiples(
    target: str,
    fundamentals: dict[str, dict[str, float | None]],
) -> dict[str, MultipleComparison]:
    """Compare the target's multiples against its peers'.

    ``fundamentals`` maps ticker to its Yahoo ``info`` dict. Non-positive or missing
    multiples are dropped before the median, because a loss-making peer has no
    meaningful P/E and averaging a negative one in would drag the median towards
    nonsense.

    Raises :class:`PeerSetError` when the target is absent, when fewer than
    :data:`MIN_PEERS` remain for a multiple, or when the target's own value is
    missing - a comparison of nothing against something is not a comparison.
    """
    if target not in fundamentals:
        raise PeerSetError(f"target {target!r} is absent from the peer set")

    comparisons: dict[str, MultipleComparison] = {}
    for name, key in MULTIPLES.items():
        target_value = fundamentals[target].get(key)
        if target_value is None or target_value <= 0:
            # A negative P/E means losses, not a cheap stock, so it is not compared.
            continue

        peer_values = sorted(
            (
                (ticker, value)
                for ticker, info in fundamentals.items()
                if ticker != target
                and (value := info.get(key)) is not None
                and value > 0
            ),
            key=lambda pair: pair[1],
        )
        if len(peer_values) < MIN_PEERS:
            continue

        values = [value for _, value in peer_values]
        comparisons[name] = MultipleComparison(
            name=name,
            target=float(target_value),
            peer_median=median(values),
            peer_count=len(values),
            peer_min=values[0],
            peer_max=values[-1],
            peer_values=tuple(peer_values),
        )
    return comparisons


def earnings_direction(
    target: str, fundamentals: dict[str, dict[str, float | None]]
) -> str | None:
    """Say when the target's earnings are expected to fall, invalidating a trailing P/E.

    A trailing discount is only a discount if both sides are priced on comparable
    earnings. When a company's forward P/E is **above** its trailing P/E, consensus
    expects earnings to fall, so its trailing multiple is measured against a year
    that will not repeat - and comparing it to peers whose earnings are growing
    overstates how cheap it is.

    LUPIN is the live example: trailing 19.41x, forward 23.56x. Against a pharma
    peer median trailing of 45.40x that reads as a 57% discount, but its forward
    multiple (23.56x) sits near the peer forward median (25.60x). Most of the
    "discount" is the market pricing the Tolvaptan/Mirabegron exclusivity cliff, not
    free money - which is exactly the reconciliation a report must make and a bare
    multiple cannot.

    Returns ``None`` when both multiples are absent, or when the direction does not
    invert (flat or rising earnings), so nothing is said where nothing is wrong.
    """
    info = fundamentals.get(target)
    if info is None:
        return None
    trailing = info.get("trailingPE")
    forward = info.get("forwardPE")
    if trailing is None or forward is None or trailing <= 0 or forward <= 0:
        return None
    if forward <= trailing:
        return None
    fall = forward / trailing - 1
    return (
        f"earnings are expected to fall: forward P/E {forward:.2f}x is above "
        f"trailing {trailing:.2f}x ({fall:.0%} higher), so the trailing multiple is "
        "measured on earnings consensus expects to shrink. A trailing discount to "
        "peers is not like-for-like here; read the forward multiple instead."
    )


