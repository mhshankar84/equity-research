# equity-research

Valuation and research tooling over Indian equity filings.

The valuation maths is [FinanceToolkit](https://github.com/JerBouma/FinanceToolkit)
(MIT). What this package adds is the data: FinanceToolkit defaults to Yahoo, which
returns little for Indian mid-caps, whereas
[`concall-intelligence`](https://github.com/mhshankar84/concall-intelligence)
already parses the exchange's own Ind AS XBRL.

## Status

Early. The adapter (`equity_research.adapter`) converts `FinancialSeries` into the
statement frames FinanceToolkit accepts. The MCP server is not built yet.

## What the adapter knows that is easy to get wrong

Verified against FinanceToolkit 2.4.5 and against live NSE filings, not assumed.
Several of these were wrong in the plan and only surfaced by running the code:

- **Two index levels, ticker first.** FinanceToolkit raises `ValueError` on a
  single-level index.
- **Periods are columns**, as datetimes; read back as `pd.Period`.
- **Line items use FinanceToolkit's generic names** (`Revenue`, `Net Income`), so
  no `normalization/*.csv` is needed.
- **`None` is dropped, not zero-filled.** A zero is a real balance.
- **There is no `statistics=` argument.** `Toolkit()` takes only `income`,
  `balance` and `cash`. Share count must ride on the **income statement** as
  `Weighted Average Shares`; a separate frame is silently ignored.
- **Equity is `Total Shareholder Equity`**, not `Total Equity`, for the ratio
  engine's checks.
- **Share count comes from share capital ÷ face value**, never total equity:
  LUPIN's equity is 240.5bn against 914.6m of share capital, so the latter route
  overstates the count by 260x.
- **Valuation ratios need a price feed.** FinanceToolkit pulls prices from Yahoo,
  which has no `LUPIN` (an NSE symbol) — so statement-only ratios work, but
  anything price-dependent needs a price source or a Yahoo-style ticker.

## Install

```bash
pip install -e '.[dev]'
```

`concall-intelligence` is pinned by commit in `pyproject.toml`, since it is not
published. Bump the pin deliberately.
