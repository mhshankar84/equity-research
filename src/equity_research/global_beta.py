"""Bottom-up beta from global industry peers, in Indian terms.

A single Indian stock's regression beta is weakly determined - LUPIN's r-squared is
0.109, so the Nifty explains about a tenth of its movement. The standard remedy is
to borrow the industry's beta instead, unlever it, and relever it at the target's own
capital structure and tax rate.

**Gearing must be market value, not book value.** Yahoo's ``debtToEquity`` is
book-debt over *book* equity, and for a company trading far above book that
overstates leverage badly. Measured across five global pharma peers, the two
measures disagree by up to 7.5x:

    ticker  debtToEquity/100   totalDebt/marketCap
    NVS     1.286              0.172
    GSK     1.296              0.247

Unlevering with the book ratio gave a median beta of 0.226 against 0.354 on market
values - a 57% understatement, which would have flowed straight into the cost of
equity. ``totalDebt / marketCap`` is used for exactly that reason.

**Tax is the statutory marginal rate, not the accounting effective rate.** Hamada's
``t`` is the tax shield on interest expense. Yahoo's ``taxRate`` is a backward-looking
accounting figure that goes negative under patent-box regimes and spikes in
restructuring years, and a negative ``t`` distorts the shield. A small per-country
table is deterministic and offline-safe.

**Two benchmarks are reported.** Peer betas against the broad market are the
Damodaran-standard construction, and the median across peers is what makes a noisy
individual fit usable. A sector-ETF beta is computed as a cross-check because its fit
is far better - and a widening gap between the two is a signal that something is off.
"""

from __future__ import annotations

import statistics
import warnings
from dataclasses import dataclass, field

from equity_research.beta import Beta, relever_beta, unlever_beta

#: A peer floor below which a median is a handful of companies, not an industry.
MIN_GLOBAL_PEERS = 5

#: Above this gap between the market and sector beta, say so loudly.
MAX_BETA_SPREAD = 0.15

#: Statutory headline corporate tax rates for major peer jurisdictions.
#:
#: National headline rates, before province or canton variations, because Hamada
#: wants the marginal rate that shields interest. Override where a company clearly
#: sits elsewhere.
STATUTORY_TAX = {
    "US": 0.21,
    "GB": 0.25,
    "CH": 0.149,
    "FR": 0.258,
    "DE": 0.30,
    "JP": 0.306,
    "IN": 0.25168,
    "NL": 0.258,
    "IE": 0.125,
    "DK": 0.22,
    "SE": 0.206,
    "CA": 0.265,
    "AU": 0.30,
}

#: Dual listings of one company. Counting both would weight a single firm twice in
#: a five-peer median.
ADR_ALIASES = {
    "NOVN": "NVS",
    "NOVN.SW": "NVS",
    "AZN.L": "AZN",
    "GSK.L": "GSK",
    "SAN.PA": "SNY",
}


class GlobalBetaError(ValueError):
    """The peer set cannot produce a bottom-up beta worth using."""


@dataclass(frozen=True)
class PeerBetaInput:
    """One peer's levered beta, gearing and jurisdiction."""

    ticker: str
    beta: Beta
    #: Market-value debt/equity. Never a book ratio; see the module docstring.
    debt_to_equity: float
    country: str


@dataclass(frozen=True)
class GlobalBeta:
    """A bottom-up beta relevered to the Indian target, with its diagnostics."""

    unlevered_median: float
    relevered: float
    peer_count: int
    spread: float
    sector_beta: float | None
    sector_gap: float | None
    india_tax: float
    target_gearing: float
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_thin(self) -> bool:
        return self.peer_count < MIN_GLOBAL_PEERS

    @property
    def benchmarks_disagree(self) -> bool:
        return self.sector_gap is not None and abs(self.sector_gap) > MAX_BETA_SPREAD

    def describe(self) -> str:
        lines = [
            (
                f"unlevered median {self.unlevered_median:.3f} from "
                f"{self.peer_count} peers (spread {self.spread:.3f}), relevered to "
                f"{self.relevered:.3f} at D/E {self.target_gearing:.2f}, India tax "
                f"{self.india_tax:.2%}"
            )
        ]
        if self.sector_beta is not None:
            lines.append(
                f"  sector cross-check {self.sector_beta:.3f} "
                f"(gap {self.sector_gap:+.3f})"
            )
        for note in self.warnings:
            lines.append(f"  warning: {note}")
        return "\n".join(lines)


def canonical_ticker(ticker: str) -> str:
    """Collapse a dual listing onto one name, so a company is counted once."""
    code = ticker.strip().upper()
    return ADR_ALIASES.get(code, code)


def deduplicate(peers: list[PeerBetaInput]) -> list[PeerBetaInput]:
    """Drop duplicate listings, keeping the first.

    Novartis appears as both ``NVS`` and ``NOVN.SW`` with identical figures; leaving
    both in a five-peer median would weight one company at 40%.
    """
    seen: set[str] = set()
    unique: list[PeerBetaInput] = []
    for peer in peers:
        key = canonical_ticker(peer.ticker)
        if key in seen:
            continue
        seen.add(key)
        unique.append(peer)
    return unique


def unlevered_from_peer(peer: PeerBetaInput) -> float:
    """Unlever one peer at **its own** statutory tax and market gearing."""
    tax = STATUTORY_TAX.get(peer.country.upper())
    if tax is None:
        raise GlobalBetaError(
            f"no statutory tax rate for {peer.country!r} (peer {peer.ticker}); add it "
            "to STATUTORY_TAX rather than falling back to an accounting rate"
        )
    if peer.debt_to_equity < 0:
        raise GlobalBetaError(f"negative gearing for {peer.ticker}")
    return unlever_beta(
        peer.beta.value, tax_rate=tax, debt=peer.debt_to_equity, equity=1.0
    )


def cash_adjust(unlevered: float, *, cash: float, firm_value: float) -> float:
    """Strip the zero-beta effect of a cash pile out of an unlevered beta.

    ``beta_pure = beta_unlevered / (1 - cash / firm value)``. Global pharma and tech
    peers often hold large net cash, which drags their raw beta down; the operating
    business is more cyclical than the total suggests.

    Returns the input unchanged when cash is zero or the ratio is implausible, rather
    than dividing by nearly zero.
    """
    if firm_value <= 0:
        raise GlobalBetaError("firm value must be positive to cash-adjust a beta")
    weight = cash / firm_value
    if not 0 < weight < 0.9:
        return unlevered
    return unlevered / (1 - weight)


def global_beta(
    peers: list[PeerBetaInput],
    *,
    india_tax: float,
    target_gearing: float,
    sector_unlevered: float | None = None,
) -> GlobalBeta:
    """Median unlevered peer beta, relevered to the Indian target.

    ``target_gearing`` must be **market-value** debt/equity, matching how the peers
    were measured.

    Raises :class:`GlobalBetaError` when no peers remain after deduplication, or when
    they disagree too widely for a median to mean anything. A thin set warns rather
    than raising, so the local regression beta remains available.
    """
    unique = deduplicate(peers)
    if not unique:
        raise GlobalBetaError("no peers supplied")
    if target_gearing < 0:
        raise GlobalBetaError("target_gearing must not be negative")

    values = [unlevered_from_peer(peer) for peer in unique]
    spread = max(values) - min(values)
    if spread > MAX_BETA_SPREAD * 2:
        raise GlobalBetaError(
            f"unlevered peer betas span {spread:.3f}; these are not one industry and "
            "their median would be meaningless"
        )

    centre = statistics.median(values)
    notes: list[str] = []
    if len(unique) < MIN_GLOBAL_PEERS:
        note = (
            f"only {len(unique)} peers resolved (want {MIN_GLOBAL_PEERS}); the median "
            "is a handful of companies rather than an industry - prefer the local "
            "regression beta or widen the peer set"
        )
        notes.append(note)
        warnings.warn(note, stacklevel=2)

    gap = None
    if sector_unlevered is not None:
        gap = centre - sector_unlevered
        if abs(gap) > MAX_BETA_SPREAD:
            note = (
                f"market-based unlevered beta {centre:.3f} differs from the sector "
                f"cross-check {sector_unlevered:.3f} by {gap:+.3f}; investigate before "
                "relying on either"
            )
            notes.append(note)
            warnings.warn(note, stacklevel=2)

    return GlobalBeta(
        unlevered_median=centre,
        relevered=relever_beta(
            centre, tax_rate=india_tax, debt=target_gearing, equity=1.0
        ),
        peer_count=len(unique),
        spread=spread,
        sector_beta=sector_unlevered,
        sector_gap=gap,
        india_tax=india_tax,
        target_gearing=target_gearing,
        warnings=tuple(notes),
    )

