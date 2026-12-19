"""Assumptions carry their provenance and their age, so staleness is visible."""

from __future__ import annotations

import warnings
from datetime import date, timedelta

import pytest

from equity_research.assumptions import (
    STALE_AFTER_DAYS,
    AssumptionsMissing,
    IndiaAssumptions,
    load_assumptions,
)


def _assumptions(**kw) -> IndiaAssumptions:
    base = {"rf_10y": 0.0724, "erp": 0.0645, "as_of": date.today()}
    base.update(kw)
    return IndiaAssumptions(**base)


# -- the percent / decimal trap ---------------------------------------------

def test_rate_passed_as_a_percentage_is_rejected():
    """7.24 instead of 0.0724 is a silent 100x error in every DCF."""
    with pytest.raises(ValueError, match="decimals"):
        _assumptions(rf_10y=7.24)


def test_erp_passed_as_a_percentage_is_rejected():
    with pytest.raises(ValueError, match="decimals"):
        _assumptions(erp=6.45)


def test_negative_rate_is_rejected():
    with pytest.raises(ValueError, match="decimals"):
        _assumptions(rf_10y=-0.5)


def test_non_numeric_rate_is_rejected():
    with pytest.raises(TypeError, match="must be a number"):
        _assumptions(rf_10y="7.24")


def test_bool_is_not_accepted_as_a_rate():
    """True is an int in Python and would silently become 1.0 = 100%."""
    with pytest.raises(TypeError, match="must be a number"):
        _assumptions(rf_10y=True)


def test_as_of_must_be_a_date():
    with pytest.raises(TypeError, match="as_of must be a date"):
        _assumptions(as_of="2026-12-18")


# -- staleness --------------------------------------------------------------

def test_fresh_assumptions_are_not_stale():
    assert _assumptions().is_stale is False


def test_assumptions_older_than_the_threshold_are_stale():
    old = date.today() - timedelta(days=STALE_AFTER_DAYS + 1)
    assert _assumptions(as_of=old).is_stale is True


def test_future_dated_assumptions_are_stale():
    """A future as_of means a typo, not a fresh figure."""
    ahead = date.today() + timedelta(days=5)
    assert _assumptions(as_of=ahead).is_stale is True


def test_warn_if_stale_warns():
    old = date.today() - timedelta(days=STALE_AFTER_DAYS + 10)
    with pytest.warns(UserWarning, match="days old"):
        _assumptions(as_of=old).warn_if_stale()


def test_warn_if_stale_is_silent_when_fresh():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _assumptions().warn_if_stale()


def test_describe_reports_sources_and_age():
    text = _assumptions(rf_source="ccil", erp_source="damodaran").describe()
    assert "ccil" in text and "damodaran" in text and "7.24%" in text


# -- loading ----------------------------------------------------------------

def test_missing_config_raises_rather_than_defaulting(tmp_path, monkeypatch):
    """No file and no env must not invent a risk-free rate."""
    for name in ("EQUITY_RF_10Y", "EQUITY_ERP", "EQUITY_ASOF"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(AssumptionsMissing, match="no valuation assumptions"):
        load_assumptions(tmp_path / "absent.toml")


def test_env_overrides_the_file(tmp_path, monkeypatch):
    config = tmp_path / "assumptions.toml"
    config.write_text(
        '[india]\nrf_10y = 0.0650\nerp = 0.0600\nas_of = 2026-01-01\n'
        'rf_source = "ccil"\nerp_source = "damodaran"\n'
    )
    monkeypatch.setenv("EQUITY_RF_10Y", "0.0724")
    loaded = load_assumptions(config)
    assert loaded.rf_10y == pytest.approx(0.0724)
    assert loaded.erp == pytest.approx(0.0600)


def test_shipped_config_loads_and_is_fresh():
    """The repo's own assumptions.toml must parse and not be stale."""
    shipped = load_assumptions()
    assert 0.04 < shipped.rf_10y < 0.10
    assert 0.03 < shipped.erp < 0.12
    assert shipped.rf_source == "ccil"
    assert shipped.is_stale is False
