"""equity-research: valuation tooling over concall-intelligence's XBRL statements.

The valuation maths is FinanceToolkit's (JerBouma/FinanceToolkit, MIT). What this
package adds is the data: FinanceToolkit defaults to Yahoo, which returns little
for Indian mid-caps, whereas concall-intelligence already parses the exchange's
own Ind AS XBRL. :mod:`equity_research.adapter` turns those statements into the
frames FinanceToolkit accepts, and :mod:`equity_research.valuation` drives it.
"""

from equity_research.adapter import (
    balance_frame,
    cash_frame,
    income_frame,
    statement_frames,
)

__all__ = [
    "balance_frame",
    "cash_frame",
    "income_frame",
    "statement_frames",
]
