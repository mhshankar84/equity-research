"""Bottom-up beta: deduplication, statutory tax, cash adjustment, and the guards.

Every case here produced a wrong-but-plausible number when done the obvious way, which
is why each is pinned.
"""

from __future__ import annotations

import warnings

import pytest

from equity_research.beta import Beta
from equity_research.global_beta import (
    MAX_BETA_SPREAD,
    MIN_GLOBAL_PEERS,
    STATUTORY_TAX,
    GlobalBetaError,
    PeerBetaInput,
    canonical_ticker,
    cash_adjust,
    deduplicate,
    global_beta,
    unlevered_from_peer,
)

INDIA = STATUTORY_TAX["IN"]


def _beta(value: float, *, r2: float = 0.2) -> Beta:
    return Beta(
        value=value, r_squared=r2, observations=260,
        frequency="W", benchmark="^GSPC",
    )


def _peer(ticker: str, value: float, gearing: float, country: str) -> PeerBetaInput:
    return PeerBetaInput(ticker, _beta(value), gearing, country)


def _five(*values: float, gearing: float = 0.2) -> list[PeerBetaInput]:
    countries = ["US", "CH", "FR", "GB", "GB"]
    tickers = ["PFE", "NVS", "SNY", "GSK", "AZN"]
    return [
        _peer(t, v, gearing, c) for t, v, c in zip(tickers, values, countries)
    ]


# -- deduplication ----------------------------------------------------------

def test_dual_listing_is_collapsed():
    """Novartis trades as NVS and NOVN.SW; counting both weights it twice."""
    assert canonical_ticker("NOVN.SW") == "NVS"
    assert canonical_ticker("nvs") == "NVS"


def test_duplicate_peers_are_dropped():
    peers = _five(0.5, 0.5, 0.5, 0.5, 0.5)
    peers.append(_peer("NOVN.SW", 0.5, 0.2, "CH"))
    assert len(deduplicate(peers)) == MIN_GLOBAL_PEERS


def test_dedup_keeps_the_median_honest():
    """A duplicated peer must not shift a five-peer median."""
    base = _five(0.4, 0.45, 0.5, 0.55, 0.6)
    with_dupe = [*base, _peer("NOVN.SW", 0.9, 0.2, "CH")]
    assert global_beta(base, india_tax=INDIA, target_gearing=0.2).peer_count == 5
    assert global_beta(with_dupe, india_tax=INDIA, target_gearing=0.2).peer_count == 5


# -- statutory tax ----------------------------------------------------------

def test_unlevering_uses_the_peer_country_tax():
    """Swiss and US peers must not share one rate.

    A lower tax rate shields less interest, so a Swiss peer unlevers to a *lower*
    beta than an identical US peer - the direction is easy to get backwards.
    """
    us = _peer("PFE", 1.0, 0.5, "US")
    ch = _peer("NVS", 1.0, 0.5, "CH")
    assert STATUTORY_TAX["CH"] < STATUTORY_TAX["US"]
    assert unlevered_from_peer(ch) < unlevered_from_peer(us)


def test_unknown_country_is_refused():
    """Better to stop than fall back to an accounting rate."""
    with pytest.raises(GlobalBetaError, match="no statutory tax rate"):
        unlevered_from_peer(_peer("XXX", 1.0, 0.2, "ZZ"))


def test_every_table_entry_is_a_plausible_rate():
    for country, rate in STATUTORY_TAX.items():
        assert 0 < rate < 0.5, country


# -- cash adjustment --------------------------------------------------------

def test_cash_adjustment_raises_the_beta():
    """Zero-beta cash drags a raw beta down; stripping it raises the operating beta."""
    assert cash_adjust(0.5, cash=30.0, firm_value=100.0) > 0.5


def test_cash_adjustment_matches_the_formula():
    assert cash_adjust(0.5, cash=20.0, firm_value=100.0) == pytest.approx(0.5 / 0.8)


def test_no_cash_leaves_the_beta_unchanged():
    assert cash_adjust(0.5, cash=0.0, firm_value=100.0) == pytest.approx(0.5)


def test_implausible_cash_weight_is_ignored_not_divided_by_zero():
    """At 95% cash the adjustment would explode; leave the beta alone instead."""
    assert cash_adjust(0.5, cash=95.0, firm_value=100.0) == pytest.approx(0.5)



# -- relevering ------------------------------------------------------------

def test_beta_is_relevered_at_the_indian_target():
    result = global_beta(_five(1.0, 1.0, 1.0, 1.0, 1.0), india_tax=INDIA,
                         target_gearing=0.5)
    # Peers are unlevered at 0.2 gearing, so relevering at 0.5 must raise the beta.
    assert result.relevered > result.unlevered_median


def test_higher_indian_gearing_raises_the_relevered_beta():
    low = global_beta(_five(1.0, 1.0, 1.0, 1.0, 1.0), india_tax=INDIA,
                      target_gearing=0.1)
    high = global_beta(_five(1.0, 1.0, 1.0, 1.0, 1.0), india_tax=INDIA,
                       target_gearing=1.0)
    assert high.relevered > low.relevered


def test_negative_target_gearing_is_refused():
    with pytest.raises(GlobalBetaError, match="must not be negative"):
        global_beta(_five(0.5, 0.5, 0.5, 0.5, 0.5), india_tax=INDIA,
                    target_gearing=-0.1)


# -- guards ----------------------------------------------------------------

def test_thin_peer_set_warns_rather_than_raising():
    """A warning, not an error: the local regression beta is still available."""
    thin = _five(0.5, 0.5, 0.5, 0.5, 0.5)[:2]
    with pytest.warns(UserWarning, match="peers resolved"):
        result = global_beta(thin, india_tax=INDIA, target_gearing=0.2)
    assert result.is_thin is True


def test_a_full_peer_set_is_not_thin():
    result = global_beta(_five(0.5, 0.5, 0.5, 0.5, 0.5), india_tax=INDIA,
                         target_gearing=0.2)
    assert result.is_thin is False


def test_no_peers_is_refused():
    with pytest.raises(GlobalBetaError, match="no peers"):
        global_beta([], india_tax=INDIA, target_gearing=0.2)


def test_widely_dispersed_peers_are_refused():
    """These are not one industry and their median would be meaningless."""
    with pytest.raises(GlobalBetaError, match="not one industry"):
        global_beta(_five(0.2, 0.5, 0.9, 1.2, 1.5), india_tax=INDIA,
                    target_gearing=0.2)


def test_a_benchmark_gap_above_the_threshold_warns():
    """Two defensible methods disagreeing materially must be surfaced."""
    with pytest.warns(UserWarning, match="differs from the sector"):
        result = global_beta(
            _five(0.5, 0.5, 0.5, 0.5, 0.5), india_tax=INDIA, target_gearing=0.2,
            sector_unlevered=0.5 + MAX_BETA_SPREAD + 0.05,
        )
    assert result.benchmarks_disagree is True


def test_a_small_benchmark_gap_is_silent():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = global_beta(
            _five(0.5, 0.5, 0.5, 0.5, 0.5), india_tax=INDIA, target_gearing=0.2,
            sector_unlevered=0.52,
        )
    assert result.benchmarks_disagree is False
