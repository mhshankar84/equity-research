"""Peer-relative valuation: Hamada correction, guards, and multiple medians.

The Hamada tests deliberately change gearing, because relevering at the same ratio
returns the input unchanged - a test that did not vary gearing would pass even if
the maths were inverted.
"""

from __future__ import annotations

import pytest

from equity_research.beta import Beta
from equity_research.peers import (
    MIN_PEERS,
    MultipleComparison,
    PeerSetError,
    compare_multiples,
    industry_beta,
    peer_beta,
)

TAX = 0.25168


def _beta(value: float, *, r2: float = 0.2) -> Beta:
    return Beta(
        value=value, r_squared=r2, observations=260,
        frequency="W", benchmark="^NSEI",
    )


# -- Hamada through peer_beta ----------------------------------------------

def test_relevering_to_higher_gearing_raises_the_beta():
    """The whole point of Hamada: financial risk moves the beta."""
    result = peer_beta([_beta(0.5), _beta(0.5), _beta(0.5)], tax_rate=TAX,
                       debt_to_equity=0.0)
    geared = peer_beta([_beta(0.5), _beta(0.5), _beta(0.5)], tax_rate=TAX,
                       debt_to_equity=1.0)
    assert geared.relevered > result.relevered


def test_zero_gearing_leaves_the_median_unchanged():
    result = peer_beta([_beta(0.5), _beta(0.6), _beta(0.7)], tax_rate=TAX,
                       debt_to_equity=0.0)
    assert result.relevered == pytest.approx(0.6)


def test_median_is_used_not_mean():
    """One high peer must not drag the industry beta."""
    result = peer_beta(
        [_beta(0.50), _beta(0.55), _beta(0.60), _beta(0.65), _beta(0.90)],
        tax_rate=TAX, debt_to_equity=0.0,
    )
    assert result.unlevered_median == pytest.approx(0.60)


def test_spread_is_reported():
    result = peer_beta([_beta(0.5), _beta(0.6), _beta(0.7)], tax_rate=TAX,
                       debt_to_equity=0.0)
    assert result.spread == pytest.approx(0.2)


# -- guards -----------------------------------------------------------------

def test_too_few_peers_is_refused():
    with pytest.raises(PeerSetError, match=f"need {MIN_PEERS}"):
        peer_beta([_beta(0.5), _beta(0.6)], tax_rate=TAX, debt_to_equity=0.0)


def test_dispersed_peers_are_refused():
    """Companies genuinely spanning a wide range are not one industry."""
    with pytest.raises(PeerSetError, match="interquartile spread"):
        peer_beta(
            [_beta(0.20), _beta(0.90), _beta(1.10), _beta(1.30), _beta(1.40)],
            tax_rate=TAX, debt_to_equity=0.0,
        )


def test_a_single_outlier_does_not_reject_the_peer_set():
    """Pharma's real shape: one high name, the rest tightly clustered.

    Full range 0.258, interquartile 0.079 - the outlier is DIVISLAB, not the
    industry. Judging on the full range would refuse a usable peer set.
    """
    result = peer_beta(
        [_beta(0.519), _beta(0.560), _beta(0.602), _beta(0.639), _beta(0.777)],
        tax_rate=TAX, debt_to_equity=0.0,
    )
    # It was accepted, and both spreads are visible so the outlier stays apparent.
    assert result.peer_count == 5
    assert result.raw_spread == pytest.approx(0.258)
    assert result.spread < result.raw_spread


def test_no_peer_beta_exists_without_passing_validation():
    """Reliability is enforced by raising, not carried as a flag to be ignored."""
    with pytest.raises(PeerSetError):
        peer_beta([_beta(0.5), _beta(0.6)], tax_rate=TAX, debt_to_equity=0.0)
    with pytest.raises(PeerSetError):
        peer_beta(
            [_beta(0.20), _beta(0.90), _beta(1.10), _beta(1.30), _beta(1.40)],
            tax_rate=TAX, debt_to_equity=0.0,
        )


def test_target_absent_from_the_peer_set_is_refused():
    """The TATAMOTORS case: a classifier that drops the target silently."""
    with pytest.raises(PeerSetError, match="absent from the peer set"):
        industry_beta(
            {"A": _beta(0.5), "B": _beta(0.6), "C": _beta(0.7)},
            tax_rate=TAX,
            gearing_by_ticker={"A": 0.1, "B": 0.2, "C": 0.3},
            target="MISSING",
        )


# -- multiples --------------------------------------------------------------

def test_multiples_compare_against_the_peer_median():
    fundamentals = {
        "T": {"trailingPE": 20.0},
        "A": {"trailingPE": 40.0},
        "B": {"trailingPE": 42.0},
        "C": {"trailingPE": 44.0},
    }
    result = compare_multiples("T", fundamentals)
    comparison = result["trailing_pe"]
    assert comparison.peer_median == pytest.approx(42.0)
    assert comparison.peer_count == 3
    assert comparison.premium_to_peers == pytest.approx(20.0 / 42.0 - 1)


def test_the_target_is_excluded_from_its_own_peer_median():
    fundamentals = {
        "T": {"trailingPE": 5.0},
        "A": {"trailingPE": 40.0},
        "B": {"trailingPE": 42.0},
        "C": {"trailingPE": 44.0},
    }
    # A cheap target must not drag down the median it is judged against.
    assert compare_multiples("T", fundamentals)["trailing_pe"].peer_median == 42.0


def test_negative_peers_are_excluded_from_the_median():
    """A loss-making peer has no meaningful P/E."""
    fundamentals = {
        "T": {"trailingPE": 20.0},
        "A": {"trailingPE": 40.0},
        "B": {"trailingPE": 44.0},
        "C": {"trailingPE": 42.0},
        "D": {"trailingPE": -15.0},
    }
    result = compare_multiples("T", fundamentals)["trailing_pe"]
    assert result.peer_count == 3
    assert result.peer_median == 42.0


def test_a_missing_target_multiple_is_skipped_not_guessed():
    fundamentals = {"T": {"trailingPE": None}, "A": {"trailingPE": 40.0},
                    "B": {"trailingPE": 42.0}, "C": {"trailingPE": 44.0}}
    assert "trailing_pe" not in compare_multiples("T", fundamentals)


def test_comparison_outside_the_peer_range_is_flagged():
    comparison = MultipleComparison(
        name="trailing_pe", target=19.4, peer_median=43.9,
        peer_count=4, peer_min=41.25, peer_max=99.86,
    )
    assert comparison.is_outlier is True
    assert "outside peer range" in comparison.describe()


# -- per-peer values and the trailing-versus-forward trap ------------------
#
# A median with no names asks the reader to trust a number they cannot check. And a
# trailing discount against peers is only a discount if both sides' earnings are
# comparable - when a company's forward P/E sits above its trailing, consensus
# expects earnings to fall and the discount is the market pricing that decline.

def test_every_peer_that_fed_the_median_is_named():
    """A range without names cannot be reconstructed, and hides a single mover."""
    fundamentals = {
        "T.NS": {"trailingPE": 20.0},
        "A.NS": {"trailingPE": 40.0},
        "B.NS": {"trailingPE": 45.0},
        "C.NS": {"trailingPE": 100.0},
    }
    comparison = compare_multiples("T.NS", fundamentals)["trailing_pe"]
    names = dict(comparison.peer_values)
    assert names == {"A.NS": 40.0, "B.NS": 45.0, "C.NS": 100.0}
    assert comparison.peer_count == 3


def test_per_peer_values_are_ordered_and_exclude_the_target():
    fundamentals = {
        "T.NS": {"trailingPE": 20.0},
        "A.NS": {"trailingPE": 45.0},
        "B.NS": {"trailingPE": 40.0},
        "C.NS": {"trailingPE": 100.0},
    }
    comparison = compare_multiples("T.NS", fundamentals)["trailing_pe"]
    order = [value for _, value in comparison.peer_values]
    assert order == sorted(order)
    assert "T.NS" not in dict(comparison.peer_values)


def test_the_median_still_agrees_with_the_per_peer_values():
    """The aggregate must be reproducible from the names it was built from."""
    from statistics import median

    fundamentals = {
        "T.NS": {"trailingPE": 20.0},
        "A.NS": {"trailingPE": 45.0},
        "B.NS": {"trailingPE": 40.0},
        "C.NS": {"trailingPE": 100.0},
    }
    comparison = compare_multiples("T.NS", fundamentals)["trailing_pe"]
    assert comparison.peer_median == median([v for _, v in comparison.peer_values])


def test_falling_earnings_are_called_out_against_a_trailing_discount():
    """LUPIN live: trailing 19.41x, forward 23.56x - the discount is a cliff."""
    from equity_research.peers import earnings_direction

    note = earnings_direction(
        "LUPIN.NS",
        {"LUPIN.NS": {"trailingPE": 19.41, "forwardPE": 23.56}},
    )
    assert note is not None
    assert "expected to fall" in note
    assert "not like-for-like" in note


def test_rising_earnings_leave_the_trailing_multiple_comparable():
    from equity_research.peers import earnings_direction

    assert earnings_direction(
        "A.NS", {"A.NS": {"trailingPE": 30.0, "forwardPE": 22.0}}
    ) is None


def test_flat_earnings_say_nothing():
    from equity_research.peers import earnings_direction

    assert earnings_direction(
        "A.NS", {"A.NS": {"trailingPE": 25.0, "forwardPE": 25.0}}
    ) is None


def test_a_missing_forward_multiple_says_nothing_rather_than_guessing():
    from equity_research.peers import earnings_direction

    assert earnings_direction("A.NS", {"A.NS": {"trailingPE": 25.0}}) is None
    assert earnings_direction("MISSING.NS", {"A.NS": {"trailingPE": 25.0}}) is None

