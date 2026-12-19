"""Parsing the risk-free rate and ERP from their published sources.

The fixtures here are the actual rows, because the point of these parsers is to
survive the specific shapes the sources use - including the state loan that shares
the 10-year tenor with the benchmark G-Sec.
"""

from __future__ import annotations

from datetime import date

import pytest

from equity_research.sources import (
    CountryERP,
    SourceUnavailable,
    fetch_erp,
    fetch_gsec,
    parse_ccil,
    parse_damodaran,
)

OFFLINE = pytest.mark.network


def _fetch_workbook() -> bytes:
    """The real Damodaran workbook, for the one test that checks live layout."""
    from equity_research.sources import _fetch

    return _fetch("https://pages.stern.nyu.edu/~adamodar/pc/datasets/ctryprem.xlsx")


def _row(as_of: str, bucket: str, security: str, ytm: str) -> str:
    return f"<tr><td>{as_of}</td><td>{bucket}</td><td>{security}</td><td>{ytm}</td></tr>"


def _minimal_workbook(*, country: str, total: float, country_risk: float) -> bytes:
    """A real one-sheet xlsx with the layout :func:`parse_damodaran` expects.

    Built rather than recorded so the test exercises the actual zip/XML path
    instead of a stand-in that could drift from it.
    """
    import io
    import zipfile

    def cell(ref: str, value: str, *, text: bool = False) -> str:
        kind = ' t="s"' if text else ""
        return f'<c r="{ref}"{kind}><v>{value}</v></c>'

    strings = ["Country", "Total Equity Risk Premium", "Country Risk Premium", country]
    sheet = (
        '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/'
        'spreadsheetml/2006/main"><sheetData>'
        f'<row r="8">{cell("A8", "0", text=True)}{cell("E8", "1", text=True)}'
        f'{cell("F8", "2", text=True)}</row>'
        f'<row r="9">{cell("A9", "3", text=True)}{cell("E9", str(total))}'
        f'{cell("F9", str(country_risk))}</row>'
        "</sheetData></worksheet>"
    )
    shared = (
        '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/'
        'spreadsheetml/2006/main">'
        + "".join(f"<si><t>{s}</t></si>" for s in strings)
        + "</sst>"
    )
    workbook_xml = (
        '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/'
        'spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships"><sheets>'
        '<sheet name="ERPs by country" sheetId="1" r:id="rId1"/>'
        "</sheets></workbook>"
    )
    rels = (
        '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships"><Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        'worksheet" Target="worksheets/sheet4.xml"/></Relationships>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", rels)
        archive.writestr("xl/sharedStrings.xml", shared)
        archive.writestr("xl/worksheets/sheet4.xml", sheet)
    return buffer.getvalue()



#: CCIL's real table, 2026-12-18, trimmed to the rows that matter.
CCIL_PAGE = (
    "<table><tr><th>Date</th><th>Tenor Bucket</th><th>Security</th><th>YTM</th></tr>"
    + _row("2026-12-18", "1Y-2Y", "7.06% GS 2028", "6.7066")
    + _row("2026-12-18", "9Y-10Y", "6.94% GS 2036", "7.2413")
    + _row("2026-12-18", "28Y-30Y", "7.63% GS 2056", "7.6654")
    + _row("2026-12-18", "5Y", "7.91% WEST BENGAL SGS 2031", "7.91")
    + _row("2026-12-18", "10Y", "7.92% MADHYA PRADESH SGS 2037", "7.92")
    + "</table>"
)


# -- CCIL -------------------------------------------------------------------

def test_ccil_returns_the_benchmark_gsec():
    result = parse_ccil(CCIL_PAGE)
    assert result is not None
    assert result.rate == pytest.approx(0.072413)
    assert result.security == "6.94% GS 2036"
    assert result.bucket == "9Y-10Y"
    assert result.as_of == date(2026, 12, 18)


def test_ccil_never_returns_the_state_loan():
    """The trap: a 10Y state loan sits 68bp above the benchmark G-Sec."""
    result = parse_ccil(CCIL_PAGE)
    assert result is not None
    assert result.rate != pytest.approx(0.0792)
    assert "MADHYA" not in result.security.upper()
    assert "SGS" not in result.security.upper()


def test_ccil_with_only_a_state_loan_returns_none():
    """No fallback to a nearby row: a state loan is a different instrument."""
    page = _row("2026-12-18", "10Y", "7.92% MADHYA PRADESH SGS 2037", "7.92")
    assert parse_ccil(page) is None


def test_ccil_rejects_the_benchmark_in_the_wrong_bucket():
    """Tenor is half the identifier; the bucket must match too."""
    page = _row("2026-12-18", "10Y", "6.94% GS 2036", "7.2413")
    assert parse_ccil(page) is None


def test_ccil_returns_none_when_the_table_changes_shape():
    assert parse_ccil("<table><tr><td>nothing useful</td></tr></table>") is None


def test_ccil_ignores_an_unparseable_yield():
    page = _row("2026-12-18", "9Y-10Y", "6.94% GS 2036", "n/a")
    assert parse_ccil(page) is None


def test_fetch_gsec_raises_when_the_row_is_absent():
    with pytest.raises(SourceUnavailable, match="no benchmark G-Sec row"):
        fetch_gsec(_row("2026-12-18", "5Y", "7.91% WEST BENGAL SGS 2031", "7.91"))


# -- Damodaran --------------------------------------------------------------

def test_erp_splits_into_mature_and_country_parts():
    """India's ERP is auditable because both parts are reported."""
    erp = CountryERP(mature_market=0.0423, country_risk=0.02845, country="India")
    assert erp.total == pytest.approx(0.07075)
    assert "country risk" in erp.describe()


def test_damodaran_returns_none_for_an_unknown_country():
    """A valid workbook without the country is a miss, not a fault."""
    workbook = _minimal_workbook(country="India", total=0.0707535, country_risk=0.0284535)
    assert parse_damodaran(workbook, country="Atlantis") is None


@OFFLINE
def test_damodaran_returns_the_india_row_from_the_real_workbook():
    workbook = _fetch_workbook()
    result = parse_damodaran(workbook, "India")
    assert result is not None
    assert result.country == "India"
    # 7.075% total, 2.845% country risk, so 4.23% mature.
    assert result.total == pytest.approx(0.0708, abs=5e-4)
    assert result.mature_market == pytest.approx(0.0423, abs=5e-4)


def test_damodaran_raises_on_a_corrupt_workbook():
    """A truncated download is a source fault, distinct from a missing country."""
    with pytest.raises(SourceUnavailable, match="not a valid xlsx"):
        parse_damodaran(b"not a zip at all", country="India")


# -- network ----------------------------------------------------------------

@OFFLINE
def test_live_ccil_yield_is_plausible():
    result = fetch_gsec()
    assert 0.04 < result.rate < 0.12
    assert result.bucket == "9Y-10Y"
    assert "SGS" not in result.security.upper()


@OFFLINE
def test_live_damodaran_erp_is_plausible_and_decomposed():
    erp = fetch_erp("India")
    assert 0.03 < erp.mature_market < 0.08
    assert 0.0 < erp.country_risk < erp.total
    assert 0.05 < erp.total < 0.12
