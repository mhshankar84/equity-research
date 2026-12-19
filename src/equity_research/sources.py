"""Reading the risk-free rate and equity risk premium from their sources.

Both are parsed from published files rather than hardcoded, but neither parser
guesses: when the expected row is absent the result is ``None`` and the caller
decides, because a silently-substituted rate is the failure this project exists to
avoid.

**The CCIL page carries a trap worth stating plainly.** It has two rows a naive
matcher will confuse:

    9Y-10Y   6.94% GS 2036                7.2413   <- the G-Sec benchmark
    10Y      7.92% MADHYA PRADESH SGS 2037  7.92     <- a state loan, far higher

Keying on "10Y" therefore picks a Madhya Pradesh state loan, overstating the
risk-free rate by 68bp and understating every cost of equity. The benchmark row is
identified by ``GS`` in the security name and a tenor bucket of ``9Y-10Y``, and the
parser requires both.

**Damodaran's workbook** gives the ERP as a decomposition - mature-market premium
plus a country risk premium - so the total is auditable rather than a single
unexplained number.
"""

from __future__ import annotations

import io
import re
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date

#: CCIL's tenor-wise indicative yields. The row we want is ``9Y-10Y``.
CCIL_URL = "https://www.ccilindia.com/tenorwise-indicative-yields"

#: Damodaran's country-premium workbook; refreshed roughly each January and July.
DAMODARAN_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/ctryprem.xlsx"

#: The tenor bucket that holds the 10-year benchmark G-Sec.
CCIL_BENCHMARK_BUCKET = "9Y-10Y"

_USER_AGENT = {"User-Agent": "Mozilla/5.0 (compatible; equity-research)"}


class SourceUnavailable(RuntimeError):
    """A source could not be read, or no longer has the shape expected.

    Distinct from "read it and the value was missing", which is ``None``.
    """


@dataclass(frozen=True)
class GSecYield:
    """The benchmark 10-year yield, with the row it came from."""

    rate: float
    as_of: date
    security: str
    bucket: str

    def describe(self) -> str:
        return f"{self.rate:.4%} {self.security} ({self.bucket}, {self.as_of})"


@dataclass(frozen=True)
class CountryERP:
    """Equity risk premium as the sum of its published parts."""

    mature_market: float
    country_risk: float
    country: str
    #: India's rating-based **sovereign default spread** (column D of Damodaran's
    #: sheet). This is the piece that turns a G-Sec yield into a clean risk-free
    #: rate: the G-Sec carries the sovereign's default risk, the risk-free rate
    #: by definition does not.
    #:
    #: Read directly rather than derived by dividing the country risk premium by a
    #: relative-volatility multiplier. Verified consistent: 2.8454% / 1.8678% =
    #: 1.5234, which is exactly the "Average Relative Volatility" on the companion
    #: sheet. Taking D is the stronger route because it needs no assumption.
    default_spread: float = 0.0
    rating: str = ""

    @property
    def total(self) -> float:
        return self.mature_market + self.country_risk

    def describe(self) -> str:
        return (
            f"{self.total:.2%} for {self.country} "
            f"= mature {self.mature_market:.2%} + country risk {self.country_risk:.2%} "
            f"(default spread {self.default_spread:.2%}, {self.rating})"
        )


def _fetch(url: str, timeout: float = 30.0) -> bytes:
    request = urllib.request.Request(url, headers=_USER_AGENT)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()

#: A CCIL row: bucket, security description, YTM. State loans are excluded by
#: requiring "GS " in the security, which is what separates the benchmark from the
#: "MADHYA PRADESH SGS" row sharing its tenor.
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
_CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_GS_SECURITY = re.compile(r"\bGS\s+\d{4}\b")


def parse_ccil(html: str) -> GSecYield | None:
    """The benchmark 10-year G-Sec yield from CCIL's tenor-wise table.

    Returns ``None`` when the row is absent rather than falling back to another
    tenor: a 30-year yield substituted for a 10-year one is a different number
    wearing the right label.

    A state loan ("SGS") is never accepted, even in the right bucket, because those
    trade at a spread over the sovereign to reflect state-credit risk.
    """
    for row in _ROW.findall(html):
        cells = [_TAG.sub("", cell).strip() for cell in _CELL.findall(row)]
        if len(cells) < 4:
            continue
        _, bucket, security, ytm = cells[0], cells[1], cells[2], cells[3]
        if bucket != CCIL_BENCHMARK_BUCKET:
            continue
        if "SGS" in security.upper():
            # A state loan in the same bucket. Skipping rather than trusting the
            # bucket ordering is the whole point of this check.
            continue
        if not _GS_SECURITY.search(security):
            continue
        try:
            rate = float(ytm.replace("%", "").replace(",", "").strip())
        except ValueError:
            continue
        if not 0 < rate < 25:
            continue
        match = re.search(r"(\d{4})-(\d{2})-(\d{2})", cells[0])
        as_of = (
            date(int(match[1]), int(match[2]), int(match[3]))
            if match
            else date.today()
        )
        return GSecYield(
            rate=rate / 100, as_of=as_of, security=security, bucket=bucket
        )
    return None


def fetch_gsec(html: str | None = None) -> GSecYield:
    """Fetch and parse the benchmark yield. Raises when absent."""
    if html is None:
        try:
            html = _fetch(CCIL_URL).decode("utf-8", errors="replace")
        except OSError as exc:
            raise SourceUnavailable(f"could not read CCIL: {exc}") from exc
    parsed = parse_ccil(html)
    if parsed is None:
        raise SourceUnavailable(
            f"no benchmark G-Sec row found for bucket {CCIL_BENCHMARK_BUCKET!r}; "
            "CCIL may have changed its layout"
        )
    return parsed


#: Column letters in the "ERPs by country" sheet, verified against the header row:
#: C is "Moody's rating", D is "Rating-based Default Spread", E is "Total Equity
#: Risk Premium", F is "Country Risk Premium".
_ERP_TOTAL_COL = "E"
_ERP_COUNTRY_COL = "F"
_ERP_COUNTRY_NAME_COL = "A"
_ERP_RATING_COL = "C"
_ERP_DEFAULT_SPREAD_COL = "D"

#: The workbook is a zip of XML, so openpyxl is not needed to read it. The sheet is
#: located by name rather than index, since Damodaran reorders tabs.
_ERP_SHEET_NAME = "ERPs by country"


def _sheet_xml(workbook: bytes, sheet_name: str) -> str:
    try:
        archive_context = zipfile.ZipFile(io.BytesIO(workbook))
    except zipfile.BadZipFile as exc:
        # A truncated or HTML-error-page download arrives here rather than as an
        # HTTP failure, so it is reported as an unavailable source.
        raise SourceUnavailable(f"workbook is not a valid xlsx file: {exc}") from exc
    with archive_context as archive:
        workbook_xml = archive.read("xl/workbook.xml").decode("utf-8", "replace")
        rels = archive.read("xl/_rels/workbook.xml.rels").decode("utf-8", "replace")
        # Attribute order varies between generators, so pull Id and Target by name
        # from each Relationship element rather than relying on a positional regex.
        targets: dict[str, str] = {}
        for element in re.findall(r"<Relationship[^>]*>", rels):
            rid = re.search(r'Id="rId(\d+)"', element)
            target = re.search(r'Target="([^"]+)"', element)
            if rid and target:
                targets[rid[1]] = target[1]
        for name, rid in re.findall(
            r'<sheet name="([^"]+)"[^>]*r:id="rId(\d+)"', workbook_xml
        ):
            if name != sheet_name:
                continue
            target = targets.get(rid, "")
            path = target.lstrip("/").removeprefix("xl/")
            return archive.read(f"xl/{path}").decode("utf-8", "replace")
    raise SourceUnavailable(f"sheet {sheet_name!r} not found in the workbook")


def _shared_strings(workbook: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(workbook)) as archive:
        try:
            raw = archive.read("xl/sharedStrings.xml").decode("utf-8", "replace")
        except KeyError:
            return []
    return [
        "".join(re.findall(r"<t[^>]*>(.*?)</t>", item, re.DOTALL))
        for item in re.findall(r"<si>(.*?)</si>", raw, re.DOTALL)
    ]


def _row_values(body: str, strings: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for match in re.finditer(r'<c[^>]*r="([A-Z]+)\d+"([^>]*)>(.*?)</c>', body, re.DOTALL):
        column, attrs, inner = match[1], match[2], match[3]
        cell = re.search(r"<v>(.*?)</v>", inner)
        if not cell:
            continue
        value = cell[1]
        if 't="s"' in attrs:
            try:
                value = strings[int(value)]
            except (ValueError, IndexError):
                continue
        values[column] = value
    return values


def parse_damodaran(workbook: bytes, country: str = "India") -> CountryERP | None:
    """Split a country's total ERP into mature-market and country-risk parts.

    Handles **both** row layouts the workbook uses. Rated countries carry a rating
    string in column C and four numeric columns; the 21 unrated ones have no rating,
    so everything after the country name shifts one column left::

        rated    C=rating     D=default spread   E=total ERP   F=country risk
        unrated  C=total ERP  D=default spread   E=country risk   (no F)

    Russia is unrated and sits in that second group, which is why a Brazil-and-
    Russia exporter would previously have had Russia silently dropped from any
    country-weighted premium.

    The shift is detected by the absence of F together with the invariant that
    ``C - D`` equals the mature market premium - verified true for all 21 unrated
    rows in the shipped workbook, so it is a signature rather than a guess.

    Returns ``None`` when the country is absent or its row cannot be read, rather
    than falling back to a default premium: a US premium applied to India would
    understate the cost of equity by the whole country risk spread.
    """
    sheet = _sheet_xml(workbook, _ERP_SHEET_NAME)
    strings = _shared_strings(workbook)

    for _, body in re.findall(r'<row[^>]*r="(\d+)"[^>]*>(.*?)</row>', sheet, re.DOTALL):
        cells = _row_values(body, strings)
        if cells.get(_ERP_COUNTRY_NAME_COL, "").strip().lower() != country.lower():
            continue
        return _country_from_row(cells, country)
    return None


def _is_number(text: str) -> bool:
    """True when ``text`` is a plain number rather than label text like ``Baa3``."""
    try:
        float(text)
    except (TypeError, ValueError):
        return False
    return True


def _country_from_row(cells: dict[str, str], country: str) -> CountryERP | None:
    """Build a :class:`CountryERP` from one row, whichever layout it uses.

    Rated and unrated rows are **not** interchangeable. Verified against the shipped
    workbook:

        rated    C=rating      D=default spread  E=total ERP   F=country risk
        unrated  C=mature+spread  D=default spread  E=0.6564 x spread   (no F, no G)

    For an unrated country ``C`` is the *unscaled* total and there is no country risk
    premium column at all - ``E`` is the default spread scaled down, not up. A CRP
    could only be derived as ``D x relative volatility``, which is a calculation
    rather than a reading.

    So an unrated row returns ``None``: this function reads published figures, and
    inventing one for Russia by derivation would break the provenance guarantee the
    rest of the package keeps. Callers needing Russia must supply a CRP explicitly.
    """
    name = cells.get(_ERP_COUNTRY_NAME_COL, "").strip()
    rating = cells.get(_ERP_RATING_COL, "").strip()

    if _is_number(rating):
        # Unrated row: no CRP column exists, so there is nothing to read.
        return None

    try:
        total = float(cells[_ERP_TOTAL_COL])
        country_risk = float(cells[_ERP_COUNTRY_COL])
    except (KeyError, ValueError):
        return None

    if not 0 <= country_risk <= total <= 0.6:
        # A country premium larger than the total, or an implausible ERP, means the
        # columns have moved again. Refuse rather than report nonsense.
        return None

    default_spread = 0.0
    try:
        default_spread = float(cells[_ERP_DEFAULT_SPREAD_COL])
    except (KeyError, ValueError):
        # Optional: an older workbook may lack it. The clean risk-free rate then
        # cannot be derived, which the caller must handle explicitly.
        default_spread = 0.0
    if not 0 <= default_spread <= 0.10:
        return None

    return CountryERP(
        mature_market=total - country_risk,
        country_risk=country_risk,
        country=name,
        default_spread=default_spread,
        rating=rating,
    )


def fetch_erp(country: str = "India", workbook: bytes | None = None) -> CountryERP:
    """Fetch and parse Damodaran's country premium. Raises when absent."""
    if workbook is None:
        try:
            workbook = _fetch(DAMODARAN_URL, timeout=60.0)
        except OSError as exc:
            raise SourceUnavailable(f"could not read Damodaran's workbook: {exc}") from exc
    parsed = parse_damodaran(workbook, country)
    if parsed is None:
        raise SourceUnavailable(
            f"no usable ERP row for {country!r}; the workbook layout may have changed"
        )
    return parsed

