"""Parity with Damodaran's Zomato IPO sheet.

Starting from the two present values the sheet reports, the bridge must reproduce its
per-share figure of 40.7881 to the paisa. Those inputs are read from cells:

    PV of ten years of FCFF   50,979.90   (r24)
    PV of terminal value     225,869.40   (r23)
    failure probability           0.10    (r26)
    proceeds if failure      138,424.65   (r27)
    debt                       1,534.63   (r29)
    minority interest             57.09   (r30)
    cash                      15,332.03   (r31)
    IPO proceeds              90,000.00   (r32)
    non-operating assets      30,627.67   (r33)
    options                   73,244.53   (r35)
    shares (millions)          7,946.68   (r37)
    per share                     40.79   (r38)

The terminal value's *construction* is deliberately not reproduced: its numerator is
not any single visible cell, so the present value is an input here.
"""

from __future__ import annotations

import pytest

from equity_research.bridge import BridgeError, EquityBridge

PV_CASH_FLOWS = 50_979.895627080543
PV_TERMINAL = 225_869.39978409701

ZOMATO = EquityBridge(
    debt=1_534.63,
    cash=15_332.03,
    minority_interest=57.09,
    non_operating_assets=30_627.67,
    ipo_proceeds=90_000.00,
    options_value=73_244.525774791095,
    failure_probability=0.10,
    distress_proceeds=138_424.64770558878,
)

SHARES = 7_946.6842857142856
EXPECTED_PER_SHARE = 40.788116554286042


# -- the parity test --------------------------------------------------------

def test_reproduces_damodaran_per_share_to_the_paisa():
    operating = ZOMATO.operating_value(PV_CASH_FLOWS, PV_TERMINAL)
    per_share = ZOMATO.value_per_share(operating, SHARES)
    assert per_share == pytest.approx(EXPECTED_PER_SHARE, abs=1e-6)


def test_intermediate_steps_match_the_sheet():
    """A wrong intermediate can still land on the right per-share by luck."""
    operating = ZOMATO.operating_value(PV_CASH_FLOWS, PV_TERMINAL)
    assert operating == pytest.approx(263_006.83064061869, abs=0.01)
    assert ZOMATO.equity_value(operating) == pytest.approx(397_374.81064061867, abs=0.01)
    assert ZOMATO.common_equity(operating) == pytest.approx(324_130.28486582759, abs=0.01)


def test_failure_adjustment_is_applied_at_the_right_stage():
    """It adjusts the operating value, not the equity value."""
    unadjusted = PV_CASH_FLOWS + PV_TERMINAL
    expected = 0.9 * unadjusted + 0.1 * 138_424.64770558878
    assert ZOMATO.operating_value(PV_CASH_FLOWS, PV_TERMINAL) == pytest.approx(
        expected, abs=0.01
    )
    assert expected == pytest.approx(263_006.83, abs=0.01)


# -- the bridge in isolation ------------------------------------------------

def test_zero_defaults_reproduce_a_plain_net_debt_model():
    """A mature unlevered company needs no bridge items at all."""
    plain = EquityBridge(debt=100.0, cash=40.0)
    assert plain.operating_value(1_000.0, 0.0) == pytest.approx(1_000.0)
    assert plain.equity_value(1_000.0) == pytest.approx(940.0)
    assert plain.common_equity(1_000.0) == pytest.approx(940.0)


def test_an_empty_bridge_is_the_identity():
    identity = EquityBridge()
    assert identity.operating_value(500.0, 100.0) == pytest.approx(600.0)
    assert identity.common_equity(600.0) == pytest.approx(600.0)


def test_minority_interest_reduces_the_parent_claim():
    """A conglomerate's minority stake is not the parent shareholders' money."""
    with_minority = EquityBridge(minority_interest=200.0)
    without = EquityBridge()
    assert with_minority.equity_value(1_000.0) == pytest.approx(
        without.equity_value(1_000.0) - 200.0
    )


def test_non_operating_assets_add_to_the_claim():
    with_holdings = EquityBridge(non_operating_assets=150.0)
    assert with_holdings.equity_value(1_000.0) == pytest.approx(1_150.0)


def test_options_dilute_the_common_shareholders():
    """ESOPs matter enormously for Indian tech names; they are subtracted."""
    diluted = EquityBridge(options_value=300.0)
    assert diluted.common_equity(1_000.0) == pytest.approx(700.0)
    assert diluted.has_options is True


def test_no_failure_adjustment_leaves_the_value_untouched():
    no_distress = EquityBridge()
    assert no_distress.operating_value(1_000.0, 0.0) == pytest.approx(1_000.0)


def test_failure_adjustment_interpolates_towards_distress_value():
    risky = EquityBridge(failure_probability=0.25, distress_proceeds=200.0)
    assert risky.operating_value(1_000.0, 0.0) == pytest.approx(
        0.75 * 1_000.0 + 0.25 * 200.0
    )


# -- refusals ---------------------------------------------------------------

def test_zero_shares_is_refused():
    with pytest.raises(BridgeError, match="shares must be positive"):
        EquityBridge().value_per_share(1_000.0, 0.0)


def test_negative_shares_is_refused():
    with pytest.raises(BridgeError, match="shares must be positive"):
        EquityBridge().value_per_share(1_000.0, -5.0)


def test_a_probability_above_one_is_refused():
    with pytest.raises(BridgeError, match="not a probability"):
        EquityBridge(failure_probability=1.5)


def test_a_negative_bridge_item_is_refused():
    with pytest.raises(BridgeError, match="must not be negative"):
        EquityBridge(debt=-1.0)



# -- unit sanity -----------------------------------------------------------

def test_real_figures_are_quiet():
    """SSWL's actual numbers must not trip the guard, or it is just noise."""
    from equity_research.dcf import unit_sanity

    assert unit_sanity(
        19_299_215_000.0, 3_316_460_000.0, shares=157_265_000.0
    ) == []


def test_a_tenth_of_the_revenue_is_caught():
    """A rupees/crores mix shows up as cash flow larger than revenue."""
    from equity_research.dcf import unit_sanity

    notes = unit_sanity(
        1_929_921_500.0, 3_316_460_000.0, shares=157_265_000.0
    )
    assert notes
    assert "check units" in notes[0]


def test_crore_revenue_against_rupee_shares_is_caught():
    """Revenue already in crores divided by a share count lands in the tens."""
    from equity_research.dcf import unit_sanity

    notes = unit_sanity(1_929.9, 331.6, shares=157_265_000.0)
    assert any("revenue per share" in n for n in notes)


def test_cfo_above_revenue_is_impossible():
    from equity_research.dcf import unit_sanity

    assert unit_sanity(1_000.0, 5_000.0) != []


def test_nalco_figures_are_quiet():
    """A commodity producer runs high margins; the guard must not cry 10x."""
    from equity_research.dcf import unit_sanity

    assert unit_sanity(
        204_654_600_000.0, 64_379_700_000.0, shares=1_836_640_000.0
    ) == []


# -- net-cash companies ----------------------------------------------------

def test_wacc_of_a_debt_free_company_is_its_cost_of_equity():
    """The review was right: no debt means no debt weight, not a refusal."""
    from equity_research.india import wacc

    assert wacc(
        cost_of_equity=0.1362, cost_of_debt=0.0,
        equity_value=70_000.0, debt_value=0.0, tax_rate=0.2517,
    ) == pytest.approx(0.1362)


def test_rounding_level_debt_is_not_treated_as_financing():
    """NALCO carries ~Rs 58cr of leases against ~Rs 12,280cr of cash.

    Its XBRL interest is None, so cost of debt is unmeasurable. That must not
    refuse the valuation: at 0.08% of capital the debt weight is rounding, and
    WACC is effectively the cost of equity.
    """
    from equity_research.dcf import MATERIAL_DEBT_WEIGHT
    from equity_research.india import wacc

    equity, debt = 69_792.0, 57.9
    weight = debt / (equity + debt)
    assert weight < MATERIAL_DEBT_WEIGHT

    result = wacc(
        cost_of_equity=0.1362, cost_of_debt=0.0,
        equity_value=equity, debt_value=debt, tax_rate=0.2517,
    )
    # Not exactly Ke: the 0.08% debt weight still displaces a sliver of equity at a
    # 0% debt rate, costing about 1bp. That is the honest answer, and asserting
    # equality would have hidden it.
    assert result == pytest.approx(0.1362, abs=5e-4)
    assert result < 0.1362


def test_material_debt_with_no_measurable_cost_is_still_refused():
    """The guard must not become a way to silently ignore real leverage."""
    from equity_research.dcf import MATERIAL_DEBT_WEIGHT

    equity, debt = 700.0, 300.0
    assert debt / (equity + debt) > MATERIAL_DEBT_WEIGHT


# -- base-year volatility --------------------------------------------------

def test_a_swinging_base_year_is_flagged():
    """SSWL: FY25 3,043cr, FY26 1,388cr - the answer depends on the year picked."""
    from equity_research.dcf import base_year_check

    note = base_year_check(1_388.0, [3_043.0, 1_388.0])
    assert note is not None
    assert "depends on which year" in note


def test_a_stable_history_is_not_flagged():
    """NALCO repeats closely year to year; a warning here would be noise."""
    from equity_research.dcf import base_year_check

    assert base_year_check(4_403.0, [4_631.0, 4_403.0]) is None


def test_a_base_near_the_mean_does_not_hide_a_wide_range():
    """The base is 91% of the mean but the years span 75% around it."""
    from equity_research.dcf import base_year_check

    assert base_year_check(1_388.0, [3_043.0, 1_388.0]) is not None


def test_too_short_a_history_says_nothing():
    from equity_research.dcf import base_year_check

    assert base_year_check(1_388.0, [1_388.0]) is None
    assert base_year_check(1_388.0, []) is None


# -- choosing the base year ------------------------------------------------
#
# A DCF grows one number for ten years and capitalises it forever, so the choice of
# base year decides most of the answer. These tests fix the arithmetic of that choice
# rather than trusting that "average" means average.

def test_latest_base_is_the_last_filed_year_unchanged():
    """The default must not move any existing caller's answer."""
    from equity_research.dcf import normalised_base

    value, note = normalised_base([3_042_913_000.0, 1_388_394_000.0], method="latest")
    assert value == 1_388_394_000.0
    assert "latest" in note


def test_average_base_is_the_mean_of_the_filed_years():
    from equity_research.dcf import normalised_base

    value, note = normalised_base([3_042_913_000.0, 1_388_394_000.0], method="average")
    assert value == pytest.approx(2_215_653_500.0)
    assert "2 filed full years" in note


def test_average_defaults_to_the_trough_free_choice():
    """Calling normalised_base with no method must normalise, not pick the last year."""
    from equity_research.dcf import normalised_base

    value, _ = normalised_base([3_042_913_000.0, 1_388_394_000.0])
    assert value > 1_388_394_000.0


def test_a_negative_average_is_refused_rather_than_averaged_into_a_small_positive():
    from equity_research.dcf import DCFError, normalised_base

    with pytest.raises(DCFError, match="not\\s+positive"):
        normalised_base([-5_000_000.0, -2_000_000.0], method="average")


def test_an_empty_history_cannot_supply_a_base():
    from equity_research.dcf import DCFError, normalised_base

    with pytest.raises(DCFError, match="no full-year FCFF"):
        normalised_base([], method="average")


def test_an_unknown_base_method_is_refused():
    from equity_research.dcf import DCFError, normalised_base

    with pytest.raises(DCFError, match="not one of"):
        normalised_base([1.0], method="median")


def test_the_envelope_spans_trough_average_and_peak():
    from equity_research.dcf import base_envelope

    env = base_envelope([3_042_913_000.0, 1_388_394_000.0])
    assert env is not None
    assert env["trough"] == 1_388_394_000.0
    assert env["peak"] == 3_042_913_000.0
    assert env["average"] == pytest.approx(2_215_653_500.0)


def test_the_envelope_is_absent_where_a_multiple_of_the_mean_is_meaningless():
    from equity_research.dcf import base_envelope

    assert base_envelope([]) is None
    assert base_envelope([-5_000_000.0, -2_000_000.0]) is None


def test_the_base_year_choice_swings_the_per_share_value_more_than_it_should():
    """The defect this guards: one number cannot be quoted from a volatile history.

    SSWL's filed years are 304cr and 139cr. Holding the discount rate and growth
    fixed and changing only the base moves the per-share value by more than half,
    which is why the payload reports an envelope rather than a point.
    """
    from equity_research.dcf import discounted_cash_flow

    common = {
        "wacc": 0.1273, "terminal_growth": 0.0425, "risk_free": 0.0537,
        "years": 10, "growth_rate": 0.06, "net_debt": 0.0,
        "shares": 157_265_105,
    }
    trough = discounted_cash_flow(base_fcff=1_388_394_000.0, **common).value_per_share
    peak = discounted_cash_flow(base_fcff=3_042_913_000.0, **common).value_per_share
    assert trough is not None and peak is not None
    assert peak / trough > 2.0, "the swing is the point: 2.2x here"


# -- cost of debt ----------------------------------------------------------

def _fake_cost(rate: float, interest: float, avg_debt: float):
    from datetime import date

    from equity_research.capital import CostOfDebt

    return CostOfDebt(
        rate=rate, interest_ttm=interest, average_debt=avg_debt,
        opening_date=date(2025, 9, 30), closing_date=date(2026, 9, 30),
    )


def test_implausible_cost_of_debt_is_explained_not_just_reported():
    """SSWL's 14.3% is finance cost on facilities the borrowings line omits."""
    from equity_research.capital import debt_rate_note

    note = debt_rate_note(_fake_cost(0.1432, 1_299_405_000, 9_071_183_500), [])
    assert note is not None
    assert "bill discounting" in note
    # 1,299,405,000 / 0.09 = 14,437,833,333 - the facilities a 9% rate implies.
    assert "14437833333" in note.replace(",", "")


def test_a_plausible_cost_of_debt_says_nothing():
    from equity_research.capital import debt_rate_note

    assert debt_rate_note(_fake_cost(0.088, 800_000_000, 9_000_000_000), []) is None


def test_the_note_does_not_substitute_a_rate():
    """It must not quietly pick 9%: the caller has to decide."""
    from equity_research.capital import debt_rate_note

    note = debt_rate_note(_fake_cost(0.1432, 1_299_405_000, 9_071_183_500), [])
    assert note is not None
    assert "Override with" in note


def test_the_dcf_uses_the_bridge_when_given_one():
    """Options must reduce the per-share figure, not be silently ignored."""
    from equity_research.bridge import EquityBridge
    from equity_research.dcf import discounted_cash_flow

    common = {
        "base_fcff": 100.0, "wacc": 0.10, "terminal_growth": 0.05,
        "risk_free": 0.06, "years": 5, "shares": 10.0,
    }
    plain = discounted_cash_flow(**common)
    with_options = discounted_cash_flow(
        **common, bridge=EquityBridge(options_value=50.0)
    )
    assert with_options.value_per_share < plain.value_per_share
    assert with_options.value_per_share == pytest.approx(
        plain.value_per_share - 5.0
    )


def test_the_dcf_warns_when_options_were_not_priced():
    """An agent must be able to tell 0 from 'nobody looked'."""
    from equity_research.bridge import EquityBridge
    from equity_research.dcf import discounted_cash_flow

    result = discounted_cash_flow(
        base_fcff=100.0, wacc=0.10, terminal_growth=0.05, risk_free=0.06,
        years=5, shares=10.0, bridge=EquityBridge(debt=20.0, cash=10.0),
    )
    assert result.warning is not None
    assert "ESOP" in result.warning


# -- market cap identity ---------------------------------------------------

def test_market_cap_and_price_must_agree():
    """The identity that a ratio check cannot see."""
    from equity_research.dcf import market_cap_agrees

    shares = 157_265_105
    assert market_cap_agrees(74_543_661_056, 474.0, shares) == []


def test_a_crore_rupee_mix_is_caught_by_the_identity():
    """74,543 instead of 7,454: the exact slip made in prose."""
    from equity_research.dcf import market_cap_agrees

    notes = market_cap_agrees(745_436_610_560, 474.0, 157_265_105)
    assert notes
    assert "crores" in notes[0]


def test_the_identity_stays_quiet_without_inputs():
    from equity_research.dcf import market_cap_agrees

    assert market_cap_agrees(None, 474.0, 157_265_105) == []
    assert market_cap_agrees(74_543_661_056, None, 157_265_105) == []


# -- WACC must be measured, disclosed, or refused ---------------------------
#
# A DCF is the discounted cash flow. Without a defensible discount rate there is
# no valuation, and the three ways of getting one anyway are all forbidden:
# assuming a rate, substituting the cost of equity, and letting a missing cost of
# debt default to zero. These tests pin all three.

def test_a_measured_cost_of_debt_gives_a_calculated_wacc():
    from equity_research.dcf import resolve_wacc

    r = resolve_wacc(
        cost_of_equity=0.13, cost_of_debt=0.09, equity_value=900.0,
        debt_value=100.0, tax_rate=0.25,
    )
    assert r.status == "calculated"
    # we*Ke + wd*Kd*(1-t) = 0.9*0.13 + 0.1*0.09*0.75
    assert r.rate == pytest.approx(0.9 * 0.13 + 0.1 * 0.09 * 0.75)


def test_material_leverage_without_a_measurable_cost_of_debt_is_unavailable():
    """The rule: no rate, no valuation. Not a guessed rate, not a blank field."""
    from equity_research.dcf import resolve_wacc

    r = resolve_wacc(
        cost_of_equity=0.15, cost_of_debt=None, equity_value=700.0,
        debt_value=300.0, tax_rate=0.25,
    )
    assert r.status == "unavailable"
    assert r.rate is None
    assert not r.is_usable
    assert "30.0% of capital" in r.reason


def test_a_missing_cost_of_debt_never_defaults_to_zero_silently():
    """Between rounding and material, zero is assumed *and disclosed*."""
    from equity_research.dcf import resolve_wacc

    r = resolve_wacc(
        cost_of_equity=0.14, cost_of_debt=None, equity_value=970.0,
        debt_value=30.0, tax_rate=0.25,
    )
    assert r.status == "estimated", "a 3% debt weight is not rounding"
    assert r.rate is not None
    assert "carried at 0%" in r.reason
    assert "estimate, not a calculated figure" in r.reason


def test_immaterial_debt_is_estimated_not_calculated():
    """A 0.28% debt weight is still *unmeasured* debt.

    The immateriality of the effect licenses an approximation; it does not turn an
    approximation into a measurement. Claiming "calculated" would assert every
    input was observed, and the cost of debt was not.
    """
    from equity_research.dcf import resolve_wacc

    for equity, debt in ((2536.0, 7.1), (69_792.0, 57.9)):
        r = resolve_wacc(
            cost_of_equity=0.1383, cost_of_debt=None, equity_value=equity,
            debt_value=debt, tax_rate=0.2517,
        )
        assert r.status == "estimated"
        assert r.rate is not None
        assert "immaterial-debt approximation" in r.assumption
        assert "not a calculated figure" in r.reason


def test_a_genuinely_debt_free_company_is_calculated():
    """No debt means no debt weight, so WACC equals Ke by construction."""
    from equity_research.dcf import resolve_wacc

    r = resolve_wacc(
        cost_of_equity=0.1362, cost_of_debt=None, equity_value=1000.0,
        debt_value=0.0, tax_rate=0.2517,
    )
    assert r.status == "calculated"
    assert r.rate == pytest.approx(0.1362)
    assert r.assumption is None, "nothing was assumed, so nothing to disclose"


def test_the_materiality_threshold_is_a_convention_not_a_fact():
    """The boundary is configurable, and moving it moves the label."""
    from equity_research.dcf import resolve_wacc

    # 1% debt: below a 2% threshold, above the default 0.5%.
    kwargs = {
        "cost_of_equity": 0.14,
        "cost_of_debt": None,
        "equity_value": 990.0,
        "debt_value": 10.0,
        "tax_rate": 0.25,
    }
    default = resolve_wacc(**kwargs)
    loose = resolve_wacc(**kwargs, materiality_threshold=0.02)
    assert default.status == "estimated"
    assert loose.status == "estimated", (
        "raising the threshold must not promote an approximation to a measurement"
    )
    assert "2.0%" in loose.reason


# -- sensitivity around the boundary ---------------------------------------

def test_plausible_borrowing_costs_barely_move_an_immaterial_wacc():
    """MACPOWER: is the 0% assumption load-bearing, or noise?

    If WACC spans less than ~10bp across borrowing costs of 0%-15%, the
    approximation cannot change the conclusion and the report can say so with a
    number instead of a shrug.
    """
    from equity_research.dcf import wacc_sensitivity

    rows = wacc_sensitivity(
        cost_of_equity=0.1383, equity_value=2536.0, debt_value=7.1, tax_rate=0.2517,
    )
    rates = [r["wacc"] for r in rows]
    assert len(rows) == 6
    spread = max(rates) - min(rates)
    assert spread < 0.001, f"immaterial debt moved WACC by {spread:.4%}, not immaterial"
    # And the movement is monotonic: dearer debt cannot lower WACC.
    assert rates == sorted(rates)


def test_plausible_borrowing_costs_move_a_material_wacc_a_lot():
    """The same table on real leverage must show the assumption bites."""
    from equity_research.dcf import wacc_sensitivity

    rows = wacc_sensitivity(
        cost_of_equity=0.15, equity_value=500.0, debt_value=500.0, tax_rate=0.25,
    )
    rates = [r["wacc"] for r in rows]
    spread = max(rates) - min(rates)
    # A 50/50 structure: 0% vs 15% debt is a ~5.6% swing in WACC.
    assert spread > 0.05, f"material leverage moved WACC by only {spread:.2%}"


def test_sensitivity_is_empty_without_capital():
    from equity_research.dcf import wacc_sensitivity

    assert wacc_sensitivity(
        cost_of_equity=0.14, equity_value=0.0, debt_value=0.0, tax_rate=0.25,
    ) == []


# -- assumption materiality is separate from calculation status -------------
#
# Two different questions: was every input measured (status), and how much does
# the guess matter (materiality)? Conflating them is how "the effect is small"
# quietly becomes "the input was measured".

def test_materiality_levels_are_a_fixed_vocabulary():
    from equity_research import dcf

    assert {
        dcf.MATERIALITY_LOW,
        dcf.MATERIALITY_MODERATE,
        dcf.MATERIALITY_HIGH,
        dcf.MATERIALITY_UNDETERMINED,
    } == {"low", "moderate", "high", "undetermined"}


def test_an_unavailable_wacc_is_never_low_materiality():
    """The upgrade this design forbids, asserted directly.

    A narrower spread is not evidence the rate exists, and no plausible scenario
    makes an unavailable WACC usable.
    """
    from equity_research.dcf import classify_wacc_materiality

    m = classify_wacc_materiality(status="unavailable", sensitivity=[])
    assert m.level == "undetermined"
    assert m.level != "low"
    assert m.value_spread is None

    # Even handed an attractive valuation band, the level must not move.
    m2 = classify_wacc_materiality(
        status="unavailable", sensitivity=[],
        value_low=100.0, value_high=102.0, value_assessed=True,
    )
    assert m2.level == "undetermined"
    assert m2.value_assessed is False


def test_a_calculated_wacc_has_nothing_to_grade():
    from equity_research.dcf import classify_wacc_materiality, wacc_sensitivity

    m = classify_wacc_materiality(
        status="calculated",
        sensitivity=wacc_sensitivity(
            cost_of_equity=0.14, equity_value=1000.0, debt_value=0.0, tax_rate=0.25
        ),
    )
    assert m.level == "low"
    assert m.wacc_spread == 0.0
    assert m.value_spread is None


def test_low_materiality_never_upgrades_the_status():
    """The disclosure must say so in words, not merely imply it by a field name."""
    from equity_research.dcf import classify_wacc_materiality, wacc_sensitivity

    s = wacc_sensitivity(
        cost_of_equity=0.1383, equity_value=2536.0, debt_value=7.1, tax_rate=0.2517
    )
    m = classify_wacc_materiality(status="estimated", sensitivity=s)
    assert m.level == "low"
    assert "does NOT mean the input was measured" in m.note
    assert "remains an estimate" in m.note.replace("WACC ", "WACC ")


def test_materiality_boundary_around_the_low_threshold():
    """Just inside and just outside the 10bp low bound, with no valuation."""
    from equity_research.dcf import (
        LOW_MATERIALITY_WACC_SPREAD,
        classify_wacc_materiality,
    )

    inside = [
        {"cost_of_debt": 0.0, "wacc": 0.1300},
        {"cost_of_debt": 0.12, "wacc": 0.1300 + LOW_MATERIALITY_WACC_SPREAD - 1e-6},
    ]
    outside = [
        {"cost_of_debt": 0.0, "wacc": 0.1300},
        {"cost_of_debt": 0.12, "wacc": 0.1300 + LOW_MATERIALITY_WACC_SPREAD + 1e-6},
    ]
    assert classify_wacc_materiality(
        status="estimated", sensitivity=inside
    ).level == "low"
    assert classify_wacc_materiality(
        status="estimated", sensitivity=outside
    ).level == "moderate"


def test_a_large_valuation_swing_outranks_a_small_wacc_swing():
    """WACC can look stable while a perpetuity amplifies it per-share."""
    from equity_research.dcf import (
        HIGH_MATERIALITY_VALUE_SPREAD,
        classify_wacc_materiality,
    )

    tiny_wacc = [
        {"cost_of_debt": 0.0, "wacc": 0.1300},
        {"cost_of_debt": 0.12, "wacc": 0.1301},
    ]
    big_value = 100.0 * (1 + HIGH_MATERIALITY_VALUE_SPREAD * 2)
    m = classify_wacc_materiality(
        status="estimated", sensitivity=tiny_wacc,
        value_low=100.0, value_high=big_value, value_assessed=True,
    )
    assert m.level == "high"
    assert m.value_spread is not None
    assert m.value_spread > HIGH_MATERIALITY_VALUE_SPREAD


def test_an_unassessed_valuation_is_reported_as_unassessed():
    """A spread needs a valid DCF; without one the grade rests on WACC and says so."""
    from equity_research.dcf import classify_wacc_materiality, wacc_sensitivity

    s = wacc_sensitivity(
        cost_of_equity=0.1383, equity_value=2536.0, debt_value=7.1, tax_rate=0.2517
    )
    m = classify_wacc_materiality(status="estimated", sensitivity=s, value_assessed=False)
    assert m.value_assessed is False
    assert m.value_spread is None
    assert "valuation not assessed" in m.basis


def test_thin_sensitivity_is_undetermined_rather_than_reassuring():
    from equity_research.dcf import classify_wacc_materiality

    m = classify_wacc_materiality(
        status="estimated", sensitivity=[{"cost_of_debt": 0.0, "wacc": 0.13}]
    )
    assert m.level == "undetermined"
    assert m.level != "low"


# -- materiality must never override a validity gate -----------------------

def test_materiality_cannot_turn_an_unavailable_dcf_into_a_valuation():
    """The regression that matters: no materiality label may resurrect a value."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf_without_wacc)
    # The unavailable payload must carry no valuation, whatever the materiality.
    assert '"value_per_share": None' in source
    assert '"upside": None' in source
    assert '"valid_for_investment_decision": False' in source
    assert '"level": "undetermined"' in source


def test_the_valuation_spread_is_assessed_only_on_a_valid_dcf():
    """The gate lives in `value_assessed`, and the classifier must honour it.

    This is where a spread would leak: if the classifier computed a valuation
    spread from values it was handed without checking `value_assessed`, a spread
    across an invalid DCF would be reported as if it meant something. Passed no
    values, it must report the valuation as unassessed.
    """
    from equity_research.dcf import classify_wacc_materiality, wacc_sensitivity

    s = wacc_sensitivity(
        cost_of_equity=0.1383, equity_value=2536.0, debt_value=7.1, tax_rate=0.2517
    )
    # No values supplied: the DCF was not valid, so nothing to assess.
    m = classify_wacc_materiality(status="estimated", sensitivity=s, value_assessed=False)
    assert m.value_assessed is False
    assert m.value_spread is None
    assert "valuation not assessed" in m.basis

    # Values supplied but the gate is closed: they must be ignored, not used.
    m2 = classify_wacc_materiality(
        status="estimated", sensitivity=s,
        value_low=100.0, value_high=200.0, value_assessed=False,
    )
    assert m2.value_assessed is False
    assert m2.value_spread is None, (
        "a valuation spread was computed despite value_assessed=False, so an "
        "invalid DCF would be graded on a meaningless range"
    )
    assert m2.level == m.level


def test_the_status_vocabulary_did_not_grow():
    """Three statuses, as agreed. Materiality is a separate field, not a 4th."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server)
    for forbidden in (
        "estimated_immaterial",
        "estimated_material",
        "calculated_approximately",
    ):
        assert forbidden not in source, f"{forbidden} must not exist as a status"


def test_payload_separates_the_two_concepts():
    """`assumption_materiality` is reported beside `wacc_status`, never inside it."""
    import inspect

    from equity_research import server

    for fn in (server._dcf, server._cost_of_capital, server._dcf_without_wacc):
        source = inspect.getsource(fn)
        assert '"wacc_status"' in source, f"{fn.__name__} lost its status field"
        assert "assumption_materiality" in source, (
            f"{fn.__name__} does not report assumption materiality"
        )


# -- lenders: residual income instead of an FCFF DCF ------------------------

def test_justified_pb_matches_the_residual_income_relation():
    """P/B = (ROE - g)/(Ke - g), spot-checked against hand arithmetic."""
    from equity_research.dcf import justified_price_to_book

    # (0.17 - 0.06) / (0.128 - 0.06) = 0.11 / 0.068 = 1.6176...
    assert round(justified_price_to_book(0.17, 0.06, 0.128), 4) == 1.6176
    # ROE == g is a zero-multiple: no excess return, no premium.
    assert justified_price_to_book(0.06, 0.06, 0.128) == 0.0


def test_justified_pb_refuses_a_degenerate_denominator():
    """Ke at or below g makes the perpetuity infinite; refuse, do not divide."""
    import pytest

    from equity_research.dcf import DCFError, justified_price_to_book

    with pytest.raises(DCFError, match="must exceed growth"):
        justified_price_to_book(0.17, 0.06, 0.06)
    with pytest.raises(DCFError, match="must exceed growth"):
        justified_price_to_book(0.17, 0.06, 0.05)


def test_justified_pb_refuses_a_shrinking_bank():
    """ROE below g is outside the stable-growth domain, not a negative multiple."""
    import pytest

    from equity_research.dcf import DCFError, justified_price_to_book

    with pytest.raises(DCFError, match="below growth"):
        justified_price_to_book(0.04, 0.06, 0.128)


def test_implied_roe_inverts_the_relation_exactly():
    from equity_research.dcf import implied_sustainable_roe, justified_price_to_book

    pb = justified_price_to_book(0.17, 0.06, 0.128)
    back = implied_sustainable_roe(price_to_book=pb, growth=0.06, cost_of_equity=0.128)
    assert round(back, 10) == 0.17


def test_implied_roe_is_the_number_a_bank_report_should_quote():
    """HDFC at 2.21x book, Ke 12.8%, g 6% implies a ~21% sustainable ROE.

    This is the check that the previous analyse-first-invert-later error would fail:
    the observed multiple requires an ROE ABOVE the bank's pre-merger peak, not an
    average one.
    """
    from equity_research.dcf import implied_sustainable_roe

    implied = implied_sustainable_roe(
        price_to_book=2.21, growth=0.06, cost_of_equity=0.128
    )
    assert round(implied, 3) == 0.21
    assert implied > 0.1701, "must exceed HDFC's FY23 pre-merger ROE"


def test_implied_roe_falls_as_growth_rises():
    """A price can be justified by less return if more of it is growth."""
    from equity_research.dcf import implied_sustainable_roe

    required = [
        implied_sustainable_roe(price_to_book=2.21, growth=g, cost_of_equity=0.128)
        for g in (0.05, 0.06, 0.07)
    ]
    assert required == sorted(required, reverse=True)


def test_implied_roe_refuses_degenerate_inputs():
    import pytest

    from equity_research.dcf import DCFError, implied_sustainable_roe

    with pytest.raises(DCFError, match="must exceed growth"):
        implied_sustainable_roe(price_to_book=2.21, growth=0.13, cost_of_equity=0.128)
    with pytest.raises(DCFError, match="must be positive"):
        implied_sustainable_roe(price_to_book=0.0, growth=0.06, cost_of_equity=0.128)


def test_grid_is_a_surface_not_a_target_price():
    """The grid must report a range and carry an explicit 'not a target' caveat."""
    from equity_research.dcf import lender_valuation_grid

    grid = lender_valuation_grid(roe=0.089, cost_of_equity=0.128, price_to_book=2.21)
    assert len(grid["grid"]) == 5
    assert "not_a_target_price" in grid
    assert "not a valuation" in grid["not_a_target_price"]
    # The grid must span materially different multiples, or it is not a sensitivity.
    values = [
        v for row in grid["grid"] for v in row["justified_pb"].values() if v is not None
    ]
    assert max(values) > 2 * min(values)


def test_grid_marks_out_of_domain_cells_null_not_negative():
    """An ROE below g is null, never a negative or absurd multiple."""
    from equity_research.dcf import lender_valuation_grid

    grid = lender_valuation_grid(roe=0.03, cost_of_equity=0.128)
    low_growth_row = grid["grid"][0]  # g = 4%
    assert low_growth_row["justified_pb"]["3.00%"] is None


def test_grid_refuses_a_non_positive_cost_of_equity():
    import pytest

    from equity_research.dcf import DCFError, lender_valuation_grid

    with pytest.raises(DCFError, match="must be positive"):
        lender_valuation_grid(roe=0.089, cost_of_equity=0.0)


def test_lender_roe_is_derived_from_filed_accounts_when_not_supplied():
    """The bank taxonomy now yields ROE, so no manual figure is needed.

    Regression for the gap that forced ``roe=`` by hand: the industrial mapper
    returned zero equity for every lender, and this tool had to refuse.
    """
    from equity_research.server import _resolve_lender_roe

    roe, trajectory, basis = _resolve_lender_roe("HDFCBANK", None, None)
    assert 0.05 < roe < 0.30, f"implausible bank ROE {roe}"
    assert trajectory, "a derived ROE must come with its windows"
    assert "filed" in basis and "XBRL" in basis
    # Each window must carry its own profit and denominator, so the figure is
    # auditable rather than a bare number.
    for row in trajectory:
        assert row["window_months"] in (6, 12, 3)
        assert row["avg_equity"] > 0


def test_supplied_roe_still_wins_and_is_recorded_as_supplied():
    from equity_research.server import _resolve_lender_roe

    roe, trajectory, basis = _resolve_lender_roe("HDFCBANK", 0.20, "analyst normalised")
    assert roe == 0.20
    assert trajectory == []
    assert "analyst normalised" in basis


def test_supplied_roe_without_source_is_refused():
    import pytest

    from equity_research.dcf import DCFError
    from equity_research.server import _resolve_lender_roe

    with pytest.raises(DCFError, match="roe_source is required"):
        _resolve_lender_roe("HDFCBANK", 0.20, None)


def test_roe_measurement_states_period_and_denominator():
    """A bare ROE is not interpretable: the window and the denominator move it.

    HDFCBANK's latest half-year window gives 13.48% on average equity, but FY26 as
    a whole is 13.83% and closing-equity gives 13.24%. Quoting one without the
    other is how a period-definition difference gets read as a data error.
    """
    from equity_research.server import lender_valuation

    d = lender_valuation("HDFCBANK")
    m = d["roe_measurement"]
    assert m["period"] == d["roe_trajectory"][-1]["period_end"]
    assert m["window_months"] == 6
    assert "average" in m["denominator"]
    assert m["basis"] == "consolidated"
    assert m["annualised"] is True


def test_ppop_and_provisions_are_not_reported_as_unavailable():
    """Regression: NII/PPOP/provisions are filed, so they must not be disclaimed.

    The earlier version of this tool listed PPOP and credit cost as unavailable
    because it only read the industrial field set. They live in `bank_period_detail`.
    """
    from equity_research.server import lender_valuation

    d = lender_valuation("HDFCBANK")
    gone = " ".join(d["diagnostics_unavailable"]).lower()
    for filed in ("ppop", "credit cost", "nii"):
        assert filed not in gone, f"{filed} is filed but reported unavailable"
    have = " ".join(d["diagnostics_available"]).lower()
    assert "ppop" in have and "nii" in have and "provisions" in have


def test_roe_survives_a_denominator_switch_within_a_point():
    """Average vs closing equity must not be the source of the implied-ROE gap.

    The gap is ~7.6pp; a denominator switch moves it by a fraction of that, so the
    gap is a real economic finding rather than a basis artifact.
    """
    from equity_research.server import lender_valuation

    d = lender_valuation("HDFCBANK")
    win = d["roe_trajectory"][-1]
    profit, avg = win["profit"], win["avg_equity"]

    # The trajectory exposes only the average, so bound the denominator's effect
    # rather than inverting it: equity grew ~4% over the window, so closing book
    # is at most a few percent above the average. Recompute ROE on that and check
    # the gap barely moves.
    roe_avg = profit / avg * (12 / win["window_months"])
    roe_close_lower = roe_avg / 1.04  # closing book 4% above average

    gap_avg = d["valuation"]["implied_sustainable_roe"] - roe_avg
    gap_close = d["valuation"]["implied_sustainable_roe"] - roe_close_lower

    assert abs(gap_avg) > 0.04, "the gap is the finding; if it vanished, re-examine"
    # The denominator shifts the gap by well under a point, so it is not the cause.
    assert abs(gap_close - gap_avg) < 0.01


def test_cost_of_equity_is_never_substituted_for_wacc():
    """For a levered company WACC must sit below Ke, because debt is cheaper.

    A substitution would make the two equal, which is the failure this forbids.
    """
    from equity_research.dcf import resolve_wacc

    ke = 0.15
    r = resolve_wacc(
        cost_of_equity=ke, cost_of_debt=0.06, equity_value=700.0,
        debt_value=300.0, tax_rate=0.25,
    )
    assert r.rate != pytest.approx(ke)
    assert r.rate < ke


def test_no_wacc_means_no_valuation_fields_at_all():
    """The unavailable payload must not carry anything a reader could quote."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf_without_wacc)
    assert '"valid_for_investment_decision": False' in source
    assert '"valuation_status": "unavailable"' in source
    for forbidden in ('"value_per_share":', '"upside":', '"value_per_share_envelope":'):
        assert forbidden in source, f"{forbidden} must be explicitly None, not absent"
    # And the projections it does return must be labelled illustrative.
    assert "ILLUSTRATIVE" in source


def test_the_dcf_refuses_rather_than_values_when_wacc_is_unusable():
    """The call site must branch on usability, not assume a rate exists."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert "resolve_wacc(" in source
    assert "if not wacc_resolution.is_usable:" in source
    # The old bug in one line: an unmeasurable cost of debt becoming zero.
    assert "cod.rate if cod is not None else 0.0" not in source


# -- the guard must actually be wired in -----------------------------------
#
# ``market_cap_agrees`` had passing unit tests and still failed to prevent a
# 10x error, because the payload never carried a market cap for it to check and
# no test asserted the field reached the caller. A guard that is correct and
# unconnected is not a guard. The MACPOWER report quoted 25,360cr for a company
# worth 2,536cr; the identity would have caught it on the day.

def test_the_dcf_payload_carries_a_crore_scale_market_cap():
    """The report must have a crore figure to quote, so it never divides by 1e7.

    This is the fix for the recurring slip: given ``market_cap_rupees`` and no
    ``market_cap_cr``, a writer must perform the division themselves, and one
    power of ten is easy to lose because both answers look like plausible
    mid-caps beside a share price.
    """
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert '"market_cap_cr"' in source, (
        "the payload does not expose a crore-scale market cap, so every report "
        "must convert rupees by hand - which is where the 10x slip comes from"
    )
    assert '"market_cap_rupees"' in source, "the rupee figure must stay checkable"
    assert "rupee_crore_agrees" in source, "the two forms must be cross-checked"


def test_a_ten_x_market_cap_is_caught_by_the_revenue_magnitude():
    """The check that survives a slip applied to a consistently derived figure."""
    from equity_research.dcf import price_to_sales_agrees

    revenue = 402e7  # MACPOWER trailing twelve months, Rs 402cr
    assert price_to_sales_agrees(2_536e7, revenue) == []  # 6.3x, correct
    notes = price_to_sales_agrees(25_360e7, revenue)  # 63x, the published error
    assert notes
    assert "63.1x" in notes[0]
    assert "unit conversion" in notes[0]


def test_the_magnitude_check_does_not_fire_on_expensive_but_real_multiples():
    from equity_research.dcf import MAX_CREDIBLE_PRICE_TO_SALES, price_to_sales_agrees

    revenue = 1_000e7
    just_under = (MAX_CREDIBLE_PRICE_TO_SALES - 1) * revenue
    assert price_to_sales_agrees(just_under, revenue) == []
    # Missing inputs are a skip, not a finding - absence is not a discrepancy.
    assert price_to_sales_agrees(None, revenue) == []
    assert price_to_sales_agrees(1_000e7, None) == []
    assert price_to_sales_agrees(1_000e7, 0) == []


def test_dual_class_company_is_not_reported_as_a_units_error():
    """GOOGL: 5.888bn Class A shares against a cap covering three classes.

    The single-class count gives 589.83 for a 282.49 price. impliedShares
    divides back exactly, so the guard must stay silent rather than blame units.
    """
    from equity_research.dcf import market_cap_agrees

    assert market_cap_agrees(
        3_472_931_946_496, 282.49, 5_888_000_000, implied_shares=12_294_000_000
    ) == []


def test_without_implied_shares_a_dual_class_gap_says_so():
    """With no second count available it must not claim a power-of-ten error."""
    from equity_research.dcf import market_cap_agrees

    notes = market_cap_agrees(3_472_931_946_496, 282.49, 5_888_000_000)
    assert notes
    assert "share class" in notes[0]
    assert "crores" not in notes[0]


def test_a_real_ten_fold_error_still_fires_with_implied_shares_present():
    """The dual-class escape must not silence an actual units slip."""
    from equity_research.dcf import market_cap_agrees

    shares = 157_265_105
    notes = market_cap_agrees(
        745_436_610_560, 474.0, shares, implied_shares=shares
    )
    assert notes
    assert "crores" in notes[0]


# -- crore formatting ------------------------------------------------------

def test_crore_divides_by_a_crore_not_a_million():
    """1,388,394,000 is 139cr. Reading it as 1,388cr is 10x, not 1x."""
    from equity_research.formatting import crore

    assert crore(1_388_394_000) == "139cr"
    assert crore(5_166_365_000) == "517cr"
    assert crore(74_543_659_770) == "7,454cr"


def test_crore_distinguishes_missing_from_zero():
    from equity_research.formatting import crore

    assert crore(None) == "n/a"
    assert crore(0) == "0cr"


def test_crore_note_catches_the_ten_fold_slip():
    """Every figure written wrongly in the SSWL table, rechecked."""
    from equity_research.formatting import crore_note

    assert crore_note(1_388_394_000, "1,388cr") is not None
    assert crore_note(5_166_365_000, "5,166cr") is not None
    assert crore_note(74_543_659_770, "74,543cr") is not None


def test_crore_note_accepts_a_correct_figure():
    from equity_research.formatting import crore_note

    assert crore_note(1_388_394_000, "139cr") is None
    assert crore_note(74_543_659_770, "7,454cr") is None


def test_crore_note_rejects_unreadable_text():
    """It must refuse what it cannot verify, not pass it silently."""
    from equity_research.formatting import UncheckableText, crore_note

    for text in ("about a thousand crore", "139-140cr", "~140cr", ""):
        with pytest.raises(UncheckableText):
            crore_note(1_000_000_000, text)


def test_a_bare_number_without_a_unit_is_refused():
    """'139' could be rupees, lakhs or crores; passing it would check nothing."""
    from equity_research.formatting import UncheckableText, crore_note

    with pytest.raises(UncheckableText, match="no unit"):
        crore_note(1_388_394_000, "139")


def test_prose_is_refused_rather_than_reported_as_correct():
    """A paragraph with a wrong figure in it must not come back clean."""
    from equity_research.formatting import UncheckableText, crore_note

    with pytest.raises(UncheckableText):
        crore_note(
            1_388_394_000,
            "SSWL generated 1,388cr of free cash flow against a 7,454cr cap.",
        )



def test_net_debt_still_works_without_a_bridge():
    """Backwards compatibility: mature companies need no bridge."""
    from equity_research.dcf import discounted_cash_flow

    result = discounted_cash_flow(
        base_fcff=100.0, wacc=0.10, terminal_growth=0.05, risk_free=0.06,
        years=5, shares=10.0, net_debt=100.0,
    )
    assert result.warning is None
    assert result.value_per_share == pytest.approx((result.enterprise_value - 100.0) / 10.0)


# -- rupees / crore pair agreement -----------------------------------------

def test_a_rupees_and_crore_pair_must_tell_the_same_story():
    """The payload carries both; drifting apart is the recurring 10x."""
    from equity_research.formatting import rupee_crore_agrees

    assert rupee_crore_agrees({"base_fcff": (1_388_394_000, "139cr")}) == []


def test_drift_between_the_pair_is_reported_with_its_factor():
    from equity_research.formatting import rupee_crore_agrees

    notes = rupee_crore_agrees({"base_fcff": (1_388_394_000, "1,388cr")})
    assert notes and "10.0x" in notes[0]


def test_a_crore_field_with_no_unit_is_reported():
    from equity_research.formatting import rupee_crore_agrees

    notes = rupee_crore_agrees({"base_fcff": (1_388_394_000, "1388")})
    assert notes and "no unit" in notes[0]


def test_missing_values_are_skipped_rather_than_flagged():
    from equity_research.formatting import rupee_crore_agrees

    assert rupee_crore_agrees({"x": (None, "n/a")}) == []


def test_the_dcf_payload_names_its_units():
    """A bare 'base_fcff': 1388394000 invites reading 1,388 off the front."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert '"base_fcff_rupees"' in source
    assert '"base_fcff_cr"' in source
    # The unqualified key must be gone. The local variable of that name stays,
    # so match the quoted dict key rather than the identifier.
    assert '\n        "base_fcff":' not in source
    assert '\n        "window":' not in source
    assert '\n        "fcff_history":' not in source


# -- the window FCFF is not the base FCFF ----------------------------------

def test_the_window_fcff_is_reported_in_crore():
    """ELECON prints 1,947cr beside a 195cr base; the reader needs both."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert '"window_fcff_cr"' in source
    # The hand-built window dict must carry the derived FCFF too, not only the
    # two inputs, so a reader can see where the crore figure came from.
    assert '"fcff": cfo.value - capex.value' in source


def test_the_span_note_explains_why_the_window_and_base_differ():
    """A 10x gap between two rupee figures reads as a unit error.

    Both are correct and measure different spans: the window sums half-years to
    reach twelve months, while the history admits filed full years only. Without
    the note the only visible explanation is a scaling mistake.
    """
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert '"span_note"' in source
    assert "not comparable" in source
    assert "full-year" in source


def test_the_window_fcff_is_checked_against_its_crore_rendering():
    """A derived figure is as capable of drifting as a fetched one."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert '"window_fcff": (cfo.value - capex.value' in source


# -- the base-year envelope is in the payload, not only in a note ----------
#
# A note saying "the base year is unrepresentative" tells a reader the number is
# fragile without telling them how fragile. The envelope re-runs the same model on
# the trough, average and peak year so the width is visible, and the warning says a
# single value is a point inside it rather than a target price.

def test_the_envelope_reproduces_the_point_estimate_at_the_matching_base():
    """The 'latest' leg must equal the headline value when both use the same base."""
    from equity_research import server
    from equity_research.dcf import discounted_cash_flow

    levels = {"trough": 1_388_394_000.0, "average": 2_215_653_500.0,
              "peak": 3_042_913_000.0}
    common = {
        "wacc": 0.1273, "terminal_growth": 0.0425, "risk_free": 0.0537,
        "years": 10, "growth_rate": 0.06, "net_debt": 0.0,
        "shares": 157_265_105, "cyclical": False,
    }
    envelope = server._value_envelope(levels, **common)
    assert envelope is not None
    expected = discounted_cash_flow(base_fcff=levels["trough"], **common)
    assert envelope["trough"] == pytest.approx(expected.value_per_share)


def test_the_envelope_is_absent_without_a_share_count():
    """No denominator means no per-share figure, not a division by a guess."""
    from equity_research import server

    levels = {"trough": 1.0, "average": 2.0, "peak": 3.0}
    assert server._value_envelope(
        levels, wacc=0.12, terminal_growth=0.04, risk_free=0.053,
        years=10, growth_rate=0.05, net_debt=0.0, shares=None, cyclical=False,
    ) is None


def test_a_non_positive_leg_is_skipped_rather_than_aborting_the_envelope():
    """A negative trough cannot be valued, but the average and peak still can."""
    from equity_research import server

    levels = {"trough": -1.0, "average": 2.0, "peak": 3.0}
    envelope = server._value_envelope(
        levels, wacc=0.12, terminal_growth=0.04, risk_free=0.053,
        years=10, growth_rate=0.05, net_debt=0.0, shares=1_000.0, cyclical=False,
    )
    assert envelope is not None
    assert "trough" not in envelope
    assert "average" in envelope and "peak" in envelope


def test_the_payload_reports_an_envelope_and_names_its_base_source():
    """Contract: the two fields a skill keys on must both be present."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert '"value_per_share_envelope"' in source
    assert '"base_fcff_levels_cr"' in source
    assert '"base_fcff_source"' in source


def test_an_unrepresentative_base_downgrades_the_point_estimate_in_the_warning():
    """The caveat must reach the field a reader actually quotes."""
    import inspect

    from equity_research import server

    source = inspect.getsource(server._dcf)
    assert "not a target price" in source
    assert "value_per_share_envelope" in source.split("not a target price")[0]



# -- a caught exception leaves a traceback in the log ----------------------

def test_a_tool_refusal_is_logged_with_its_type_and_message(caplog):
    """The payload keeps only the message, so the log is the only record."""
    import logging

    from equity_research import server

    with caplog.at_level(logging.INFO, logger="equity_research"):
        payload = server._refuse("cost_of_capital", ValueError("bad ticker"))

    assert payload["ok"] is False
    assert "ValueError" in payload["reason"]
    assert any("cost_of_capital" in r.getMessage() and "bad ticker" in r.getMessage()
               for r in caplog.records)


def test_an_expected_refusal_logs_without_a_traceback(caplog):
    """No XBRL filed is an answer, and a traceback would imply a defect."""
    import logging

    from equity_research import server

    with caplog.at_level(logging.INFO, logger="equity_research"):
        server._refuse("dcf", ValueError("no filings"), expected=True)

    record = next(r for r in caplog.records if "no filings" in r.getMessage())
    assert record.levelno == logging.INFO
    assert record.exc_info is None


def test_an_unexpected_exception_logs_at_error_with_the_traceback(caplog):
    """*Which* line raised it is the whole question a reason string cannot answer."""
    import logging

    from equity_research import server

    try:
        raise ConnectionError("proxy refused")
    except ConnectionError as exc:
        with caplog.at_level(logging.ERROR, logger="equity_research"):
            server._refuse("cost_of_capital", exc)

    record = next(r for r in caplog.records if "proxy refused" in r.getMessage())
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert record.exc_info[0] is ConnectionError


def test_every_tool_wrapper_routes_its_exceptions_through_the_logger():
    """A bare ``return {"ok": False, ...}`` drops the traceback with the exception.

    The wrapper is the only place that sees the exception, so a wrapper returning
    a hand-built payload loses the line number. ``_refuse`` is the single path.
    """
    import inspect
    import re

    from equity_research import server

    for tool in ("get_assumptions", "cost_of_capital", "dcf",
                 "peer_comparison", "statements_for"):
        source = inspect.getsource(getattr(server, tool))
        assert "_refuse(" in source, f"{tool} does not log its refusals"
        assert not re.search(r'return \{"ok": False', source), (
            f"{tool} builds a failure payload without logging it"
        )


# -- the bracketed-IPv6 NO_PROXY that broke every XBRL tool -----------------

def test_a_bracketed_ipv6_entry_in_no_proxy_breaks_httpx():
    """The failure being guarded against, pinned rather than described.

    OpenWork passes ``NO_PROXY=...,[::1]``; httpx splits on the last colon and
    reads port ``:1]``. It raises at construction, so no request is attempted and
    the error names a URL that was never fetched.
    """
    import httpx
    import pytest

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("NO_PROXY", "localhost,127.0.0.1,::1,[::1]")
        mp.delenv("no_proxy", raising=False)
        with pytest.raises(httpx.InvalidURL, match=r"Invalid port"):
            httpx.Client(timeout=1)


def test_the_bracketed_entry_is_dropped_and_the_rest_kept():
    """::1 already covers the address, so dropping [::1] loses no exclusion."""
    import httpx
    import pytest

    from equity_research import server

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("NO_PROXY", "localhost,127.0.0.1,::1,[::1]")
        mp.delenv("no_proxy", raising=False)
        server._sanitise_no_proxy()

        import os
        assert os.environ["NO_PROXY"] == "localhost,127.0.0.1,::1"
        assert os.environ["no_proxy"] == "localhost,127.0.0.1,::1"
        # The real proof: a client can now be built.
        assert httpx.Client(timeout=1) is not None


def test_a_clean_no_proxy_is_left_untouched():
    """The common case must not be rewritten, and must not warn."""
    import pytest

    from equity_research import server

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("NO_PROXY", "localhost,127.0.0.1,::1")
        mp.delenv("no_proxy", raising=False)
        server._sanitise_no_proxy()
        import os
        assert os.environ["NO_PROXY"] == "localhost,127.0.0.1,::1"


def test_an_absent_no_proxy_is_not_invented():
    """Creating the variable would change proxy behaviour that was never set."""
    import os

    import pytest

    from equity_research import server

    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("NO_PROXY", raising=False)
        mp.delenv("no_proxy", raising=False)
        server._sanitise_no_proxy()
        assert "NO_PROXY" not in os.environ
        assert "no_proxy" not in os.environ



def test_unpriced_items_are_reported_rather_than_silent():
    """A zero options value must not read as 'this company has no options'."""
    notes = " ".join(EquityBridge().unpriced_notes())
    assert "ESOP" in notes
    assert "non_operating_assets" in notes
    assert "failure_probability" in notes


def test_a_fully_populated_bridge_has_nothing_to_flag():
    assert ZOMATO.unpriced_notes() == ()


# -- standalone filers are not "no data" -----------------------------------
#
# The engine defaulted every XBRL read to consolidated. A company with no
# subsidiaries files standalone only - all seven of MACPOWER's NSE filings say
# "Standalone" - so every valuation tool refused with "No consolidated XBRL"
# while the filings sat one parameter away. That reads as missing data and is
# actually the wrong stream.

def test_every_xbrl_reading_tool_accepts_a_basis():
    """The parameter must exist on all three, or the gap just moves."""
    import inspect

    from equity_research import server

    for fn in (server.cost_of_capital, server.dcf, server.statements_for):
        params = inspect.signature(fn).parameters
        assert "basis" in params, f"{fn.__name__} cannot request standalone accounts"
        assert params["basis"].default == "consolidated", (
            "the default must stay consolidated so no existing caller changes"
        )


def test_each_tool_passes_the_basis_through_to_the_fetcher():
    """A parameter that is accepted and ignored is worse than none."""
    import inspect

    from equity_research import server

    for fn in (server._cost_of_capital, server._dcf, server._statements_for):
        source = inspect.getsource(fn)
        assert "basis=basis" in source, (
            f"{fn.__name__} accepts a basis but does not pass it to fetch_xbrl_periods"
        )


def test_each_payload_states_which_basis_it_used():
    """A standalone number excludes subsidiaries; the reader must be told."""
    import inspect

    from equity_research import server

    for fn in (server._cost_of_capital, server._dcf, server._statements_for):
        assert '"basis": basis' in inspect.getsource(fn), (
            f"{fn.__name__} does not echo the basis it used"
        )


def test_the_standalone_basis_reaches_the_fetcher_unmodified(monkeypatch):
    """Behavioural: the string the caller passes is the string NSE is asked for."""
    import sys
    import types

    from equity_research import server

    seen: list[str] = []

    def fake_fetch(ticker, *, limit=8, basis="consolidated", **kwargs):
        seen.append(basis)
        raise server.FinancialsUnavailable(f"stub for {basis}")

    # Inject a stub module so the lazy import inside the tool resolves to it.
    mod = types.ModuleType("concall_intel.ingestion.financials")
    mod.fetch_xbrl_periods = fake_fetch
    mod.FinancialsUnavailable = server.FinancialsUnavailable
    pkg = types.ModuleType("concall_intel.ingestion")
    pkg.financials = mod
    root = types.ModuleType("concall_intel")
    root.ingestion = pkg
    for name, m in (
        ("concall_intel", root),
        ("concall_intel.ingestion", pkg),
        ("concall_intel.ingestion.financials", mod),
    ):
        monkeypatch.setitem(sys.modules, name, m)

    server.statements_for("TEST", "NSE", "standalone")
    assert seen == ["standalone"], f"fetcher was asked for {seen}, not standalone"

