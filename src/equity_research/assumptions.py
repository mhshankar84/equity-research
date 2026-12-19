"""Valuation assumptions, loaded from a versioned config rather than hardcoded.

The two numbers that decide every discounted cash flow - the risk-free rate and
the equity risk premium - were previously module constants. A stale G-Sec yield
then propagated into valuations with nothing on the output to say so; the pinned
6.90% was already 34bp behind CCIL's 7.2413%.

Here they carry their provenance (``source``) and their date (``as_of``), and
every valuation result reports :attr:`IndiaAssumptions.age_days` so a stale
assumption is visible instead of silent.

Config format (``assumptions.toml``)::

    [india]
    rf_10y = 0.0724
    erp = 0.0645
    as_of = 2026-12-18
    rf_source = "ccil"
    erp_source = "damodaran"

Environment overrides exist for CI and for a quick refresh without an edit:
``EQUITY_RF_10Y``, ``EQUITY_ERP``, ``EQUITY_ASOF``.
"""

from __future__ import annotations

import os
import tomllib
import warnings
from dataclasses import dataclass
from datetime import date
from pathlib import Path

#: Above this age the assumptions warn. The G-Sec moves daily and Damodaran
#: refreshes semi-annually, so anything past a quarter has drifted meaningfully.
STALE_AFTER_DAYS = 90

#: Rates are decimals, so anything outside this band means a percent/decimal mix-up.
_PLAUSIBLE_RATE = (-0.05, 0.5)


class AssumptionsMissing(RuntimeError):
    """No assumptions available, and none were supplied.

    Raised rather than falling back to a constant: a valuation built on an
    unstated risk-free rate is worse than no valuation.
    """


@dataclass(frozen=True)
class RiskFree:
    """The INR risk-free rate, split into the part that is truly risk-free.

    **A G-Sec yield is not a risk-free rate.** It carries India's sovereign default
    risk, so using it directly both overstates the cost of equity and, when the
    country risk premium is also applied to the ERP, counts that risk twice.

    Measured on 2026-12-18 data: raw G-Sec 7.2413%, India default spread 1.8678%,
    so clean Rf 5.3735%. Using the raw yield overstated LUPIN's cost of equity by
    1.90 percentage points.

    All three figures are kept so the derivation survives into a report. A bare
    float cannot be checked - 5.37% and 7.24% are both plausible-looking rates - so
    the type makes the mistake unrepresentable rather than relying on a range test.
    """

    clean: float
    raw: float
    default_spread: float
    source: str = "manual"
    as_of: date | None = None

    def __post_init__(self) -> None:
        # The identity is the whole point of the type: if it does not hold, the
        # object was built by hand and cannot be trusted.
        if abs((self.raw - self.default_spread) - self.clean) > 1e-9:
            raise ValueError(
                f"inconsistent RiskFree: raw {self.raw!r} - default spread "
                f"{self.default_spread!r} != clean {self.clean!r}"
            )
        if self.default_spread < 0:
            raise ValueError(
                f"default_spread {self.default_spread!r} must not be negative"
            )
        if not -0.05 <= self.clean <= 0.5:
            raise ValueError(f"clean rate {self.clean!r} is not a plausible decimal")

    @classmethod
    def from_gsec(
        cls, gsec_yield: float, default_spread: float, *, source: str, as_of: date | None = None
    ) -> RiskFree:
        """Strip a country's default spread out of a government bond yield."""
        return cls(
            clean=gsec_yield - default_spread,
            raw=gsec_yield,
            default_spread=default_spread,
            source=source,
            as_of=as_of,
        )

    def describe(self) -> str:
        stamp = f", as of {self.as_of}" if self.as_of else ""
        return (
            f"clean {self.clean:.2%} (G-Sec {self.raw:.2%} "
            f"- default spread {self.default_spread:.2%}, {self.source}{stamp})"
        )


@dataclass(frozen=True)
class IndiaAssumptions:
    """The country-wide inputs a valuation depends on, with their provenance."""

    rf_10y: float
    erp: float
    as_of: date
    rf_source: str = "manual"
    erp_source: str = "manual"
    #: The G-Sec yield *before* stripping the sovereign default spread. Kept so a
    #: clean :class:`RiskFree` can be derived and both figures audited.
    gsec_yield: float | None = None
    default_spread: float | None = None

    def __post_init__(self) -> None:
        for name in ("rf_10y", "erp"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number, got {type(value).__name__}")
            low, high = _PLAUSIBLE_RATE
            # A caller passing 7.24 for 7.24% is off by 100x and the DCF would be
            # nonsense without ever raising, so it is rejected here.
            if not low <= value <= high:
                raise ValueError(
                    f"{name}={value!r} is outside a plausible decimal range; "
                    "rates are decimals (0.0724 for 7.24%), not percentage points"
                )
        if not isinstance(self.as_of, date):
            raise TypeError("as_of must be a date")

    @property
    def risk_free(self) -> RiskFree:
        """The clean risk-free rate, derived from the G-Sec and default spread.

        Falls back to treating ``rf_10y`` as already clean when the default spread
        is unknown, and says so in the source label rather than pretending the
        adjustment was made.
        """
        if self.gsec_yield is not None and self.default_spread is not None:
            return RiskFree.from_gsec(
                self.gsec_yield,
                self.default_spread,
                source=self.rf_source,
                as_of=self.as_of,
            )
        return RiskFree(
            clean=self.rf_10y,
            raw=self.rf_10y,
            default_spread=0.0,
            source=f"{self.rf_source} (assumed already clean)",
            as_of=self.as_of,
        )

    @property
    def age_days(self) -> int:
        """Days since ``as_of``. Negative when the date is in the future."""
        return (date.today() - self.as_of).days

    @property
    def is_stale(self) -> bool:
        """Stale when older than :data:`STALE_AFTER_DAYS`, or dated in the future."""
        return self.age_days > STALE_AFTER_DAYS or self.age_days < 0

    def describe(self) -> str:
        """One line for a report header, so a reader can see what was assumed."""
        return (
            f"Rf {self.rf_10y:.2%} ({self.rf_source}), "
            f"ERP {self.erp:.2%} ({self.erp_source}), as of {self.as_of} "
            f"({self.age_days}d old)"
        )

    def warn_if_stale(self) -> None:
        """Warn on the caller's line when the assumptions have drifted."""
        if not self.is_stale:
            return
        if self.age_days < 0:
            message = (
                f"Valuation assumptions are dated {self.as_of}, which is in the "
                "future; check as_of"
            )
        else:
            message = (
                f"Valuation assumptions are {self.age_days} days old "
                f"(as of {self.as_of}); refresh {self.rf_source}/{self.erp_source}"
            )
        warnings.warn(message, stacklevel=3)


def _default_config_path() -> Path:
    """``assumptions.toml`` at the repository root, if present."""
    return Path(__file__).resolve().parents[2] / "assumptions.toml"


def load_assumptions(path: str | Path | None = None) -> IndiaAssumptions:
    """Read the assumptions file, applying environment overrides last.

    Precedence is environment > file. A missing file raises
    :class:`AssumptionsMissing` rather than inventing a rate, so a fresh checkout
    cannot quietly value a company on made-up inputs.
    """
    config_path = Path(path) if path is not None else _default_config_path()
    data: dict = {}
    if config_path.is_file():
        with config_path.open("rb") as handle:
            data = tomllib.load(handle).get("india", {})

    rf = os.environ.get("EQUITY_RF_10Y", data.get("rf_10y"))
    erp = os.environ.get("EQUITY_ERP", data.get("erp"))
    as_of = os.environ.get("EQUITY_ASOF", data.get("as_of"))

    missing = [
        name
        for name, value in (("rf_10y", rf), ("erp", erp), ("as_of", as_of))
        if value is None
    ]
    if missing:
        raise AssumptionsMissing(
            f"no valuation assumptions in {config_path} and no override for "
            f"{', '.join(missing)}; set them in the file or via EQUITY_RF_10Y / "
            "EQUITY_ERP / EQUITY_ASOF"
        )

    if isinstance(as_of, str):
        as_of = date.fromisoformat(as_of)

    return IndiaAssumptions(
        rf_10y=float(rf),
        erp=float(erp),
        as_of=as_of,
        rf_source=str(data.get("rf_source", "manual")),
        erp_source=str(data.get("erp_source", "damodaran")),
        gsec_yield=(
            float(env_gsec) if (env_gsec := os.environ.get("EQUITY_GSEC")) is not None
            else (float(data["gsec_yield"]) if data.get("gsec_yield") is not None else None)
        ),
        default_spread=(
            float(data["default_spread"])
            if data.get("default_spread") is not None
            else None
        ),
    )
