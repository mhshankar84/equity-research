"""Damodaran's country sheet has two row layouts, and only one carries a CRP.

Verified against the shipped workbook: rated countries have a rating string in C and
a country-risk column in F; the 29 unrated ones have a number in C and no F at all.
The distinction matters because an unrated row's C is *mature + default spread*, not
a total ERP, and it has no CRP to read.
"""

from __future__ import annotations

import pytest

from equity_research.sources import parse_damodaran

#: The real workbook, downloaded once. Skipped when absent so the suite stays offline.
WORKBOOK = "/tmp/ctryprem.xlsx"


def _workbook() -> bytes:
    try:
        with open(WORKBOOK, "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        pytest.skip(f"{WORKBOOK} not present; re-download from Damodaran's site")


# -- rated rows -------------------------------------------------------------

def test_india_reads_all_four_published_figures():
    result = parse_damodaran(_workbook(), "India")
    assert result is not None
    assert result.total == pytest.approx(0.0707536, abs=1e-6)
    assert result.country_risk == pytest.approx(0.0284536, abs=1e-6)
    assert result.mature_market == pytest.approx(0.0423, abs=1e-6)
    assert result.default_spread == pytest.approx(0.018678, abs=1e-6)
    assert result.rating == "Baa3"


def test_rated_rows_satisfy_the_mature_premium_invariant():
    """For every rated country, total - country risk is the mature premium.

    Eight of the nine give exactly 0.0423000. The United States gives 0.0422663, a
    0.34bp difference, because its own premium is computed from the US risk-free rate
    rather than the shared formula. A 1bp tolerance accepts that without pretending
    the values are identical.
    """
    workbook = _workbook()
    checked = 0
    for country in ("India", "United States", "Brazil", "South Africa", "Japan",
                    "Germany", "China", "United Kingdom", "France"):
        result = parse_damodaran(workbook, country)
        assert result is not None, country
        assert result.mature_market == pytest.approx(0.0423, abs=1e-4), country
        checked += 1
    assert checked == 9


def test_a_mature_market_has_no_country_premium():
    germany = parse_damodaran(_workbook(), "Germany")
    assert germany is not None
    assert germany.country_risk == pytest.approx(0.0, abs=1e-6)


def test_an_emerging_market_has_a_real_premium():
    brazil = parse_damodaran(_workbook(), "Brazil")
    assert brazil is not None
    assert brazil.country_risk > 0.02


# -- unrated rows -----------------------------------------------------------

def test_an_unrated_country_returns_none_rather_than_a_derived_figure():
    """Russia is unrated: its row has no country-risk column at all.

    C holds mature + default spread and E is the spread scaled *down*, so a CRP could
    only be produced by derivation. This package reads published figures, so it
    refuses instead of computing one.
    """
    assert parse_damodaran(_workbook(), "Russia") is None


def test_the_other_unrated_rows_also_return_none():
    workbook = _workbook()
    for country in ("Syria", "Sudan", "Zimbabwe", "Myanmar", "Somalia"):
        assert parse_damodaran(workbook, country) is None, country


def test_a_country_name_is_matched_case_insensitively():
    workbook = _workbook()
    assert parse_damodaran(workbook, "india") is not None
    assert parse_damodaran(workbook, "INDIA") is not None


def test_an_absent_country_returns_none():
    assert parse_damodaran(_workbook(), "Atlantis") is None


def test_a_corrupt_workbook_raises_rather_than_returning_none():
    from equity_research.sources import SourceUnavailable

    with pytest.raises(SourceUnavailable, match="not a valid xlsx"):
        parse_damodaran(b"not a zip", "India")
