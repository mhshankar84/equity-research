"""MCP server: tool registration, payload shape, and that refusals are data.

The tools themselves are exercised live in the ``network`` tests. The offline tests
pin the contract: every tool returns a dict, refusals carry ``ok: false`` with a
reason rather than raising, and no tool lets a stray ``print`` reach stdout.
"""

from __future__ import annotations

import sys

import pytest

from equity_research import server

OFFLINE = pytest.mark.network


def _tool_names() -> set[str]:
    return {
        name for name in dir(server)
        if callable(getattr(server, name, None))
        and not name.startswith("_")
        and name in {"get_assumptions", "cost_of_capital", "dcf",
                     "peer_comparison", "statements_for"}
    }


# -- registration -----------------------------------------------------------

def test_all_five_tools_exist():
    assert _tool_names() == {
        "get_assumptions", "cost_of_capital", "dcf", "peer_comparison",
        "statements_for",
    }


def test_server_is_named_equity_research():
    assert server.mcp.name == "equity-research"


def test_main_is_the_console_entrypoint():
    assert callable(server.main)


# -- stdout discipline ------------------------------------------------------

def test_quiet_redirects_stdout_to_stderr(capsys):
    """Anything a dependency prints must not reach the protocol stream."""
    saved = sys.stdout
    with server._quiet():
        assert sys.stdout is not saved
        print("noise from a dependency")
    assert sys.stdout is saved
    captured = capsys.readouterr()
    assert "noise from a dependency" not in captured.out
    assert "noise from a dependency" in captured.err


# -- refusals are data ------------------------------------------------------

def test_dcf_refuses_a_bank_without_raising():
    """A lender cannot be valued on FCFF; the caller gets a reason, not a traceback."""
    result = server.dcf("HDFCBANK", growth_rate=0.05, terminal_growth=0.04)
    assert result["ok"] is False
    assert "lender" in result["reason"]


def test_cost_of_capital_returns_a_reason_not_an_exception_on_bad_ticker():
    result = server.cost_of_capital("NOTAREALTICKER")
    assert result["ok"] is False
    assert result["reason"]


# -- live tool behaviour ----------------------------------------------------

@OFFLINE
def test_get_assumptions_reports_its_derivation():
    result = server.get_assumptions()
    assert result["ok"] is True
    risk_free = result["risk_free"]
    # The clean rate must be the G-Sec less the default spread, not the raw yield.
    assert risk_free["clean"] < risk_free["gsec"]
    assert risk_free["clean"] == pytest.approx(
        risk_free["gsec"] - risk_free["default_spread"], abs=1e-12
    )
    assert "as_of" in result


@OFFLINE
def test_cost_of_capital_flags_a_weak_beta():
    result = server.cost_of_capital("LUPIN")
    assert result["ok"] is True
    assert result["cost_of_equity"] > result["assumptions"]["risk_free_clean"]
    assert 0 < result["beta"]["value"] < 3
    if result["beta"]["weak_fit"]:
        assert any("weak" in note for note in result["caveats"])


@OFFLINE
def test_statements_report_a_twelve_month_window():
    result = server.statements_for("LUPIN")
    assert result["ok"] is True
    window = result["twelve_month"]
    assert window["cfo"] is not None
    assert window["fcff"] == pytest.approx(window["cfo"] - window["capex"])


@OFFLINE
def test_peer_comparison_excludes_the_target_from_its_benchmark():
    result = server.peer_comparison(
        "LUPIN", ["LUPIN", "SUNPHARMA", "CIPLA", "DRREDDY", "DIVISLAB"]
    )
    assert result["ok"] is True
    # Five names supplied, so four remain once the target is excluded.
    assert result["peer_count"] == 4
    for entry in result["multiples"].values():
        assert entry["peer_range"][0] <= entry["peer_median"] <= entry["peer_range"][1]
