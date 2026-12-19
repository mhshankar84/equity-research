"""Revenue exposure (lambda) and its effect on the cost of equity.

Lambda scales the **country** premium only. The mature-market premium is not
India-specific, so scaling it too would be wrong - that is the main thing these
tests pin.
"""

from __future__ import annotations

import warnings

import pytest

from equity_research.assumptions import RiskFree
from equity_research.exposure import DOMESTIC, RevenueExposure
from equity_research.india import india_capm
from equity_research.sources import CountryERP

RISK_FREE = RiskFree(clean=0.053735, raw=0.072413, default_spread=0.018678)
ERP = CountryERP(mature_market=0.0423, country_risk=0.028454, country="India")


# -- the breakdown route ----------------------------------------------------

def test_india_share_becomes_lambda():
    exposure = RevenueExposure.from_breakdown({"India": 0.3, "US": 0.5, "Europe": 0.2})
    assert exposure.lambda_ == pytest.approx(0.3)


def test_percentage_shares_are_normalised():
    exposure = RevenueExposure.from_breakdown({"India": 30, "US": 70})
    assert exposure.lambda_ == pytest.approx(0.3)


def test_shares_need_not_sum_to_one():
    exposure = RevenueExposure.from_breakdown({"India": 40, "US": 40})
    assert exposure.lambda_ == pytest.approx(0.5)


def test_home_region_matching_is_case_insensitive():
    exposure = RevenueExposure.from_breakdown({"india": 0.25, "US": 0.75})
    assert exposure.lambda_ == pytest.approx(0.25)


def test_empty_breakdown_is_rejected():
    with pytest.raises(ValueError, match="must not be empty"):
        RevenueExposure.from_breakdown({})


def test_negative_share_is_rejected():
    with pytest.raises(ValueError, match="must not be negative"):
        RevenueExposure.from_breakdown({"India": -0.2, "US": 0.8})


def test_zero_total_is_rejected():
    with pytest.raises(ValueError, match="positive"):
        RevenueExposure.from_breakdown({"India": 0.0, "US": 0.0})


def test_lambda_outside_the_plausible_band_is_rejected():
    with pytest.raises(ValueError, match=r"outside \[0, 2\]"):
        RevenueExposure(lambda_=3.0)


def test_describe_shows_the_breakdown():
    text = RevenueExposure.from_breakdown({"India": 30, "US": 70}).describe()
    assert "lambda 0.30" in text
    assert "India 30%" in text


# -- lambda through CAPM ----------------------------------------------------

def test_domestic_lambda_reproduces_the_plain_capm():
    domestic = india_capm(
        risk_free=RISK_FREE, beta=0.602,
        equity_risk_premium=ERP, exposure=RevenueExposure(1.0),
    )
    plain = RISK_FREE.clean + 0.602 * ERP.total
    assert domestic == pytest.approx(plain)


def test_no_exposure_gives_the_mature_premium_only():
    """lambda 0 means no Indian country risk at all."""
    cost = india_capm(
        risk_free=RISK_FREE, beta=1.0,
        equity_risk_premium=ERP, exposure=RevenueExposure(0.0),
    )
    assert cost == pytest.approx(RISK_FREE.clean + ERP.mature_market)


def test_the_country_premium_scales_but_the_mature_one_does_not():
    """The whole point: a half-exposed firm halves the CRP, not the whole ERP."""
    half = india_capm(
        risk_free=RISK_FREE, beta=1.0,
        equity_risk_premium=ERP, exposure=RevenueExposure(0.5),
    )
    expected = RISK_FREE.clean + ERP.mature_market + 0.5 * ERP.country_risk
    assert half == pytest.approx(expected)
    # Had the whole premium been scaled, the answer would be lower.
    assert half > RISK_FREE.clean + 0.5 * ERP.total


def test_lower_lambda_lowers_the_cost_of_equity():
    def cost(lam: float) -> float:
        return india_capm(
            risk_free=RISK_FREE, beta=0.602,
            equity_risk_premium=ERP, exposure=RevenueExposure(lam),
        )

    assert cost(1.0) > cost(0.7) > cost(0.4) > cost(0.0)


def test_exporter_pays_less_than_a_domestic_peer():
    exporter = RevenueExposure.from_breakdown({"India": 30, "US": 70})
    domestic = RevenueExposure(1.0)
    keyword = {"risk_free": RISK_FREE, "beta": 0.602, "equity_risk_premium": ERP}
    assert india_capm(**keyword, exposure=exporter) < india_capm(**keyword, exposure=domestic)


def test_missing_exposure_warns_loudly():
    """Assuming a company is domestic overstates an exporter's cost of equity."""
    with pytest.warns(UserWarning, match="lambda = 1.0"):
        india_capm(risk_free=RISK_FREE, beta=0.602, equity_risk_premium=ERP)


def test_no_warning_when_exposure_is_supplied():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        india_capm(
            risk_free=RISK_FREE, beta=0.602,
            equity_risk_premium=ERP, exposure=DOMESTIC,
        )


def test_a_float_erp_disables_scaling_and_is_documented_as_such():
    """The split is unrecoverable, so lambda cannot be honoured."""
    keyword = {"risk_free": RISK_FREE, "beta": 0.602}
    unscaled = india_capm(
        **keyword, equity_risk_premium=ERP.total, exposure=RevenueExposure(0.3)
    )
    assert unscaled == pytest.approx(RISK_FREE.clean + 0.602 * ERP.total)

