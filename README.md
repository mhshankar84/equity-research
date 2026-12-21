# equity-research

Valuation and research tooling over Indian equity filings.

The valuation maths is [FinanceToolkit](https://github.com/JerBouma/FinanceToolkit)
(MIT). What this package adds is the data: FinanceToolkit defaults to Yahoo, which
returns little for Indian mid-caps, whereas
[`concall-intelligence`](https://github.com/mhshankar84/concall-intelligence)
already parses the exchange's own Ind AS XBRL.

**Continuing after a break?** Read [`docs/HANDOFF.md`](docs/HANDOFF.md) first — it
has the phase status, the traps already paid for, and the decisions taken.

## The sovereign-risk double-count (fixed)

**A G-Sec yield is not a risk-free rate.** It carries India's sovereign default
risk, and the country risk premium in the ERP already prices that same risk. Using
the raw yield alongside the full ERP counts it twice.

```
G-Sec (CCIL)            7.2413%
India default spread    1.8678%   (Damodaran col D, Moody's Baa3)
Clean risk-free         5.3735%

Cost of equity   before 11.50%  ->  after 9.63%   (-1.87pp)
WACC             before 10.37%  ->  after 8.89%   (-1.48pp)
```

`RiskFree` makes the mistake unrepresentable rather than documented: it carries
`clean`, `raw` and `default_spread`, and `__post_init__` rejects any object where
`raw - default_spread != clean`. `india_capm` refuses a bare float unless
`assume_clean=True`, because 5.37% and 7.24% are indistinguishable by inspection.

## Revenue exposure (λ)

The country premium applies in full only to a domestic business. TCS earns most of
its revenue abroad, so charging it India's whole 2.85% country risk overstates its
cost of equity. `RevenueExposure` scales **the country premium only** — the mature
market premium is not India-specific:

```
Ke = Rf_clean + β × [mature_premium + (country_premium × λ)]
```

Live, same sourced rates, illustrative splits:

| | λ | Ke |
|---|---|---|
| LUPIN, assumed domestic | 1.00 | 9.63% |
| LUPIN, 40% India | 0.40 | 8.61% (−1.03pp) |
| TCS, assumed domestic | 1.00 | 11.44% |
| TCS, 5% India | 0.05 | 9.12% (−2.32pp) |

**There is no automatic λ.** Indian geographic revenue segments are not in the
exchange XBRL, and Yahoo's regional breakdown is sparse and stale for NSE names.
Omitting `exposure` warns and assumes 1.0. Build one from segments where you have
them:

```python
from equity_research import RevenueExposure

exposure = RevenueExposure.from_breakdown({"India": 5, "US": 55, "Europe": 30, "RoW": 10})
```

Passing a plain `float` ERP disables the adjustment, because the mature/country
split is then unrecoverable — the docstring says so, and a test pins it.

## Verified against a published valuation

`verification.py` checks our formulas against Damodaran's **Zomato IPO**
cost-of-capital worksheet, which publishes both inputs and outputs.

**Tier 1 — exact parity.** His inputs into our engine:

```
Ke    10.272857%  vs his 10.272857%   (-0.0000bp)
WACC  10.252490%  vs his 10.252518%   (-0.0027bp)
```

Both far inside a 2bp tolerance. The tiny WACC residual is his own weight
rounding (his weights sum to 1.0000044, not 1.0), not a formula difference.
Three tests prove the parity test isn't vacuous: a wrong Rf, beta or ERP each
breaks it.

**Tier 2 — drift attribution.** Our 2026 inputs against his 2021 case:

```
our Ke 9.633% vs reference 10.273% (-64bp); inputs by movement:
  levered beta           60.20%  vs 90.61%   (-3040.9bp)
  tax rate               25.17%  vs 30.00%   ( -483.0bp)
  pre-tax cost of debt    7.99%  vs  5.96%   ( +203.0bp)
  risk-free rate          5.37%  vs  4.25%   ( +112.4bp)
  equity risk premium     7.08%  vs  6.65%   (  +42.8bp)
```

A difference here is **expected** — five years of rates have moved — so the point
is attribution, not equality. Note it names **beta** as the dominant cause, not the
rates; LUPIN is simply a lower-beta business than Zomato was.

## DCF, with the Indian-filing guardrails

`discounted_cash_flow()` values a business on FCFF. Three things bite on Indian
filings and each is handled rather than assumed away:

**Cash flow is semi-annual, and `statement_months` lies.** Q1/Q3 filings carry no
cash-flow statement, and every period reports `statement_months = 3` while the
figures are cumulative:

```
2026-03-31  cfo 75,456cr   <- full year, span 12
2026-09-30  cfo 29,062cr   <- half year, span 6
```

Summing the two most recent periods gives ~2× the truth. `twelve_months()` windows
by `months_for(field)`, which does carry the real span, and prefers a filed full
year over a sum of halves.

**Terminal growth is capped at the clean risk-free rate.** Above it, the perpetuity
outgrows the economy the currency represents. The cap is the *clean* rate (5.37%),
not the G-Sec (7.24%).

**Lenders are refused, cyclicals only warned.** For a bank or NBFC, debt is raw
material, so capex, working capital and WACC are meaningless — `check_business_type`
raises. A cyclical (steel, chemicals) still gets valued, but with a
`mid-cycle margins` warning attached rather than being blocked.

### A bug the closed-form test caught

The first implementation computed the perpetuity from the *present value* of the
final year's cash flow and discounted it again — applying the discount factor twice.
That understated LUPIN's value by 75% (Rs 1,769 vs Rs 3,096). A test comparing
against an independently-derived closed form caught it; nothing else would have,
because the number stayed plausible.

### The result, and why it needs caution

```
FCFF 5,491cr   WACC 8.89%   terminal 61-72% of value
```

| growth | g_term 4% | g_term 5% |
|---|---|---|
| 2% | 2,586 | 2,943 |
| 4% | 2,958 | 3,392 |
| 6% | 3,395 | 3,920 |

Market price is **2,285**. The model sits above at every assumption, from +13% to
+98%. That is a signal to interrogate the assumptions, not a conclusion. The starting
FCFF is sound — 5,491cr against TTM revenue of 30,746cr is a 17.9% margin, and a
5.25% FCFF yield on market cap — so the excess comes from the growth and terminal
assumptions rather than from bad cash flow. A DCF that only ever says "undervalued"
is still usually an assumption problem.

Damodaran's guard against exactly this: do not anchor a ten-year DCF on one year of
raw FCFF. Normalise it — multi-year average operating margin, and a reinvestment rate
derived from `g / ROIC` — so a working-capital windfall in the base year cannot
compound into perpetuity.

## Bottom-up beta, and the book-equity trap

`global_beta()` borrows the industry's beta when a single stock's regression is too
noisy — LUPIN's r² is 0.109.

**Gearing must be market value.** Yahoo's `debtToEquity` divides by *book* equity,
which badly overstates leverage for a company trading far above book:

| Peer | `debtToEquity/100` | `totalDebt/marketCap` |
|---|---|---|
| NVS | 1.286 | **0.172** |
| GSK | 1.296 | **0.247** |

For Novartis that is a **7.5× overstatement**. Unlevering with the book ratio gave a
median beta of **0.226** against **0.354** on market values — a 57% understatement
that would have flowed straight into the cost of equity.

**Tax is statutory, not accounting.** Hamada's `t` is the marginal shield on interest.
Yahoo's `taxRate` is a backward-looking effective rate that goes negative under
patent-box regimes; a negative `t` distorts the shield. `STATUTORY_TAX` covers 13
jurisdictions and raises on an unknown country rather than falling back.

**Dual listings are deduplicated** — `NVS` and `NOVN.SW` are one company, and counting
both would weight it 40% of a five-peer median.

### Two benchmarks, reported together

| Benchmark | avg r² | betas |
|---|---|---|
| `^GSPC` S&P 500 | 0.081 | 0.32–0.50 |
| `XLV` healthcare sector | 0.364 | 0.84–0.95 |

Market-based is **primary** (Damodaran-standard, and the median across peers is what
makes each noisy fit usable); sector-based is the **cross-check**, because its fit is
far better and a widening gap is a signal. Live LUPIN result:

```
unlevered median 0.354 from 5 peers (spread 0.105), relevered to 0.422
sector cross-check 0.553 (gap -0.198)  <- warns: exceeds 0.15
local 0.602 vs bottom-up 0.422, spread -0.180
```

The gap warning fired, which is the guard doing its job: two defensible methods
disagree by 0.198, so neither should be trusted without review.

## The EV → equity bridge

`EquityBridge` turns a value of *operating assets* into a share price. `net_debt`
alone ignores minority interests, non-operating holdings, and the option pool — and
the option pool is what makes a per-share figure wrong for exactly the Indian names
people value.

**Verified against Damodaran's Zomato sheet**, starting from the two present values
it reports:

```
PV(CF 10y) 50,979.90 + PV(terminal) 225,869.40  =  276,849.30
× (1 − 0.10) + 0.10 × 138,424.65                =  263,006.83
− 1,534.63 debt − 57.09 minority
+ 15,332.03 cash + 90,000 IPO + 30,627.67 non-op  =  397,374.81
− 73,244.53 options                              =  324,130.28
÷ 7,946.68m shares                               =       40.79
```

Reproduced to **1e-6**. The terminal value's *construction* is deliberately not
reproduced — its numerator is not any single visible cell — so its present value is
an input. Testing the bridge is meaningful; reverse-engineering Damodaran's cell
internals would not be.

**Live effect on LUPIN:** Rs 3,174/share net-debt-only → **Rs 2,692** with the bridge.
A 15% overstatement, corrected.

```python
from equity_research import EquityBridge, discounted_cash_flow

bridge = EquityBridge(
    debt=54_958_000_000, cash=19_390_700_000,
    minority_interest=6_900_000, non_operating_assets=297_900_000,
)
result = discounted_cash_flow(..., bridge=bridge, shares=457_300_000)
```

Optional items default to 0.0, but `unpriced_notes()` reports which were left at zero
so a zero options value cannot be mistaken for "there are no options". The DCF
surfaces those notes as its `warning`.

**Not yet auto-populated from XBRL.** `NonControllingInterest` and
`InvestmentsAccountedForUsingEquityMethod` exist in the filings but are not in
`concall-intelligence`'s `_XBRL_FIELDS`, so they never reach `FinancialPeriod`. Wiring
them is a change to that repo, on a pinned commit.

## MCP server

```bash
equity-mcp                      # stdio, what a desktop client spawns
equity-mcp --transport http --port 8080
```

Register under `mcp.<name>` with `"type": "local"` — a **flat** map, no `servers`
wrapper. Put it in the **global** config so every workspace sees it:

```
~/.config/opencode/opencode.jsonc
```

For a single project instead, use `<project>/opencode.json(c)` or
`<project>/.opencode/opencode.json(c)` (highest precedence). MCP servers are scoped
to the config file that declares them — a project file is invisible from every other
workspace, which is the usual reason a server "disappears".

```jsonc
// ~/.config/opencode/opencode.jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "equity-research": {
      "type": "local",
      "command": ["/Users/you/github/equity-research/.venv/bin/equity-mcp"],
      "cwd": "/Users/you/github/equity-research"
    }
  }
}
```

**The shape matters and the failure is silent.** OpenWork reads `config.mcp` and
takes each key whose value is an object as a server. A `"mcp": {"servers": {...}}`
wrapper — which the opencode V2 documentation shows — makes it register one server
literally named `servers`, and the real names never appear. The symptom is a
server missing from the catalog with no error anywhere.

The files read, lowest precedence first:

```
~/.config/opencode/opencode.json(c)          global
<project>/opencode.json(c)                    project root
<project>/.opencode/opencode.json(c)          project, highest precedence
```

**Not `.opencode/openwork.json`.** That file is the desktop app's internal state,
not an opencode config; opencode never reads it.

Skills are separate: global skills go in `~/.config/opencode/skills/<id>/SKILL.md`,
project skills in `<project>/.opencode/skills/<id>/SKILL.md`.

Restart OpenWork afterwards. Confirm with `pgrep -fl equity-mcp` rather than
trusting the UI.

### `InvalidURL: Invalid port: ':1]'` — fixed

If every XBRL-backed tool (`cost_of_capital`, `dcf`, `statements_for`) fails with
this while `peer_comparison` still works, the cause is `NO_PROXY` containing a
**bracketed IPv6** entry:

```
NO_PROXY=localhost,127.0.0.1,::1,[::1]
```

`httpx.Client` reads that via `trust_env` and splits each entry on the last colon,
so `[::1]` parses as host `[` and port `:1]`. It raises **at client construction**,
before any request — which is why the error names a URL that was never fetched and
why `peer_comparison` (curl_cffi via yfinance) was unaffected while everything on
the XBRL path died.

The server now drops bracketed entries from `NO_PROXY` at startup
(`_sanitise_no_proxy`) and warns once. The exclusion is not lost: `::1` appears
unbracketed in the same list and covers the same address.


Every tool failure is logged to **stderr** — the only safe channel, because stdout
carries MCP frames. Expected refusals (no XBRL filed, a bank asked for an FCFF) log
one `INFO` line naming the tool and the exception type. Anything unexpected logs
`ERROR` with the full traceback.

This matters because the `ok: false` payload a caller receives carries **only the
message**. `{"reason": "InvalidURL"}` with no line number is indistinguishable from
a malformed ticker, a proxy fault or a library bug, and sent one debugging session
through all three before the real call site surfaced.

```bash
EQUITY_LOG_LEVEL=DEBUG ./equity-mcp     # more detail than INFO
```

When a tool returns `ok: false` and the reason is not self-explanatory, the
traceback is in the log rather than lost with the exception.

Five tools:

| Tool | Returns |
|---|---|
| `get_assumptions` | Clean Rf with its G-Sec derivation, ERP, `as_of`, `age_days`, `stale` |
| `cost_of_capital` | Ke, WACC, beta with `r_squared`/`weak_fit`, cost of debt, effective vs statutory tax |
| `dcf` | EV, equity, per-share, `terminal_share`, `upside` vs market, `market_cap_cr`, `dcf_equity_value_cr`, `wacc_status`, `value_per_share_envelope` across base years, mid-cycle warning |
| `peer_comparison` | Multiples vs peer median, per-peer values, `as_of`, `earnings_direction`, `outside_peer_range` flag |
| `statements_for` | Twelve-month window and shares, from the exchange XBRL |
| `lender_valuation` | Banks and NBFCs: ROE trajectory, justified P/B grid, implied sustainable ROE. Refuses a non-lender |

**A DCF without a defensible WACC is not a valuation.** `dcf` reports
`wacc_status` as `calculated`, `estimated` or `unavailable`, and a *separate*
`assumption_materiality` grading how much any approximation matters (`low`,
`moderate`, `high`, `undetermined`). The two are independent: materiality says how
much a guess moves the answer, never whether the input was measured, and a `low`
grade never promotes `estimated` to `calculated`. An `unavailable` WACC is always
`undetermined` materiality — no scenario makes a rate that does not exist usable.

When the cost of debt cannot be measured and debt is more than 5% of capital, there
is no discount rate, so `ok` is `false` and `value_per_share`, `upside` and the
envelope are all `null` — the tool returns undiscounted cash-flow projections
labelled illustrative instead of inventing a number. Between 0.5% and 5% debt the
rate is carried at 0% and labelled `estimated`; below 0.5% it is still `estimated`
via an immaterial-debt approximation, and the materiality grade shows the effect is
a few basis points. Cost of equity is never substituted for WACC: FCFF is
discounted at WACC, and using Ke would overstate the value of a levered business.

**A bank is refused by `dcf`, and `lender_valuation` is the replacement.** A lender's
debt is inventory, so enterprise value and WACC are not interpretable. The
replacement is the residual-income relationship `P/B = (ROE - g) / (Ke - g)`, at
Ke = CAPM cost of equity, published as a **grid** plus `implied_sustainable_roe` —
the ROE the observed price requires. It deliberately returns no target price:
inverting the relation to a fair value would rest on three unmeasured inputs, which
is the failure the FCFF path exists to prevent.

The interpretable output is the inverted one. HDFC Bank at 2.21x book, Ke 12.8%,
g 6% implies a **21.1%** sustainable ROE against **13.83%** filed for FY26 and
17.01% pre-merger — a **7.3pp** gap, and the opposite of "peer-average P/B, therefore
fairly valued". A P/B percentile is not a valuation conclusion.

An earlier version of this section said 8.90% actual and a 12.2pp gap. That figure
came from the vendor's equity, not the filings; the correction is the single most
important one in this adapter's history and is recorded here so it is not
reintroduced from an old copy of the README.

The payload states how the ROE was measured, because a bare ROE is not comparable:

| Field | Meaning |
|---|---|
| `latest_roe` | the ROE of the most recent **window** (typically the latest half-year) |
| `roe_trajectory` | each window's `profit`, `avg_equity`, `roe`, `window_months`, `period_end` |
| `roe_basis` | prose: what was divided by what |
| `roe_measurement` | `period`, `window_months`, `denominator`, `basis`, `annualised` |

`latest_roe` is the latest **window**, not the latest fiscal year, and the two are
different numbers. For HDFCBANK the latest window is FY27 H1 at **13.48%** while FY26
as a whole is **13.83%**. Both are right; a report must state which it prices, or a
reader will read a period-definition difference as a data error.

ROE is computed from the filed bank taxonomy on average shareholders' equity, over
half-year windows — no vendor `returnOnEquity` and no manual figure. Indian bank
filings carry a balance sheet only in the September and March instances, so ROE is a
half-yearly measure. This closes the gap that previously forced `roe=` to be
supplied by hand: the industrial mapper returned zero equity for HDFCBANK and
ICICIBANK because lenders file under a different taxonomy (`in-capmkt`), which is
now mapped, with four accounting identities reconciled to the rupee. `roe=` with a
mandatory `roe_source=` remains available to override, for a normalised or
management-stated figure.

The filed figures differ materially from the vendor's. HDFCBANK FY26 ROE is
**13.83%** from the filings against **8.90%** implied by the vendor's equity, whose
`Stockholders Equity` runs about 1.3x the filed shareholders' equity; leverage is
flat at 8.4–8.6x, not a collapse. Do not mix the two bases in one report.

**NII, PPOP and provisions are filed, but behind a second accessor.**
`fetch_xbrl_periods` returns `FinancialPeriod`, which has the industrial schema and
therefore no field for a bank's PPOP, NII or provisions — those figures have no
industrial analogue to live in, and the mapper refuses to smuggle them into
`ebit`/`finance_cost` where the names would mislead. They are returned by
**`bank_period_detail`** instead, alongside the accounting-identity reconciliation.
Reading only `fetch_xbrl_periods` therefore *looks* like the data is absent. It is
not: this is how an earlier version of the HDFC note came to report PPOP, NII and
credit cost as unavailable when they were filed all along. That was an analytical
coverage failure caused by the extraction path, not a data-quality problem — worth
remembering before concluding any figure is not disclosed.

A skipped identity is `ok: False, skipped: True`, never `ok: True`. The June and
December instances carry no balance sheet, so two of the four identities cannot be
checked there; reporting those as passes would be the silent-success failure this
module exists to prevent.

**Consolidated is the default, standalone is available.** `cost_of_capital`, `dcf`
and `statements_for` each take `basis="consolidated" | "standalone"`. A company
with no subsidiaries files standalone only — all seven of MACPOWER's NSE filings
say `Standalone` — so asking for consolidated refuses with *"No consolidated XBRL
financial filings"* while the data sits one parameter away. That refusal reads as
missing data and is actually the wrong stream. Every payload echoes the `basis` it
used, because a standalone number excludes subsidiaries and joint ventures and is
not comparable with a group figure.

**A volatile base year becomes an envelope, not a target price.** `dcf` grows one
FCFF for ten years and capitalises it forever, so the choice of base year decides
most of the answer. When the filed full years disagree by more than half their
average, the payload carries `value_per_share_envelope` — the value from the
trough, average and peak year on the same discount rate — and the `warning` says
`value_per_share` is one point inside it. SSWL spans ₹66–₹212/share this way.
A skill reading the payload quotes the range; it cannot mistake one trough-year
number for a verdict.

**A trailing discount is reconciled against forward earnings.** `peer_comparison`
returns `earnings_direction` when the target's forward P/E sits above its trailing,
i.e. consensus expects earnings to fall. LUPIN reads as 57% below its peer median on
trailing P/E (19.41x vs 45.40x) but only 8% below on forward (23.56x vs 25.60x): the
discount is the market pricing an exclusivity cliff, not free money. The payload
says so rather than leaving a bare multiple to be misread.

**Every payload carries its provenance** — the rate with the yield it came from, the
assumptions with their age, multiples with their quote date. An agent quoting a
number cannot help but see how old it is.

**Refusals are data, not errors.** A bank, a negative cash-flow base, an unknown
ticker: all return `ok: false` with a reason, because a raised exception over a
protocol transport is a broken connection rather than a usable answer.

**stdout belongs to the protocol.** Dependencies log freely; `_quiet()` redirects
anything they print to stderr for the duration of a call. A stray `print` would
corrupt the JSON-RPC stream and the client would see a server that connects but never
answers.

Verified by an interactive stdio session: `initialize` → `tools/call` returns
`ok: true` with `clean 5.37% (G-Sec 7.24% - default spread 1.87%, ccil)`.

## Status

**v1 complete.** Six phases built: sourced assumptions, checked construction,
regression beta, honest cost-of-debt/tax, live source parsers, peer-relative
comparison, a guarded DCF, bottom-up global betas, and an MCP server exposing five
tools. Both rates come from published sources rather than constants:

```
Rf   5.3735%   CCIL G-Sec 7.2413% less 1.8678% sovereign default spread
ERP  7.0750%   Damodaran = mature 4.230% + India country risk 2.845%
```

Refresh them with `fetch_gsec()` and `fetch_erp("India")`, then update
`assumptions.toml`. The loader warns once assumptions are older than 90 days.

**What is not done**, recorded so it is not mistaken for finished:

- **λ is manual.** Geographic revenue is not in the Integrated Filing XBRL — those
  carry business segments only, verified across four companies. λ comes from the
  annual report, entered by hand. A country-weighted helper is possible: per-country
  CRPs read for 9 of 10 major jurisdictions (Russia is unrated in the source).
- **The DCF bridge now exists** (§ The EV → equity bridge) and is verified against
  Damodaran's Zomato sheet to 1e-6. What remains: **auto-populating it from XBRL**.
  `NonControllingInterest` and `InvestmentsAccountedForUsingEquityMethod` are in the
  filings but not mapped in `concall-intelligence`, so they must be passed by hand.
  Options, non-operating assets and failure probability are never inferable from the
  XBRL at all.
- **The DCF is validated only at the bridge.** `parity` covers the failure adjustment
  and the EV→equity walk. The *terminal value* is not reproduced — its numerator is
  not any single visible cell — so a per-share figure is exact given the present
  values fed in, not given the cash-flow forecast.

`docs/HANDOFF.md` has the full state, the traps, and where to pick up.
`docs/NETWORK.md` separates a proxy misconfiguration from an NSE/CCIL refusal, which
look alike but share no fix.



## The CCIL state-loan trap

CCIL's tenor-wise table has **two** rows that look like a 10-year rate:

```
9Y-10Y   6.94% GS 2036                7.2413   <- the benchmark G-Sec
10Y      7.92% MADHYA PRADESH SGS 2037  7.92     <- a state loan
```

Keying on "10Y" picks the state loan and overstates the risk-free rate by 68bp,
which understates every cost of equity. `parse_ccil` requires both the `9Y-10Y`
bucket **and** `GS <year>` in the security name, and rejects anything containing
`SGS`. With only the state-loan row present it returns `None` rather than falling
back.

## Beta is reported with its fit quality

`regression_beta` returns `r_squared` and `observations`, and flags itself weak
below `r² 0.10` or 30 observations. This is not decoration. Measured on five
Indian names over five years of weekly returns:

```
LUPIN.NS       beta 0.602   r2 0.109   <- flagged weak
SUNPHARMA.NS   beta 0.639   r2 0.182
HINDUNILVR.NS  beta 0.643   r2 0.180
TCS.NS         beta 0.857   r2 0.245
RELIANCE.NS    beta 1.107   r2 0.456
```

An r² near 0.11 means the index explains about a tenth of the stock's movement.
That is normal here rather than a data fault, which is why the number is surfaced
instead of hidden. Daily versus weekly was tested and does **not** bias beta one
way — LUPIN 0.608 daily against 0.575 weekly, but RELIANCE 1.097 against 1.179 —
so the frequency is a documented choice, not a correction. Weekly is the default.

`regression_beta` refuses `SPY`/`^GSPC` outright, and refuses to fit when there are
too few overlapping dates.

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

## Usage

```python
from concall_intel.ingestion.financials import fetch_xbrl_periods
from concall_intel.schemas.financials import FinancialSeries

from equity_research import (
    build, cost_of_debt, fetch_erp, fetch_gsec, fetch_prices, india_capm,
    load_assumptions, regression_beta, tax_profile, yahoo_symbol,
)

series = FinancialSeries(ticker="LUPIN", periods=fetch_xbrl_periods("LUPIN"))
assumptions = load_assumptions()          # from assumptions.toml

# Refresh from the sources (network):
print(fetch_gsec().describe())            # 7.2413% 6.94% GS 2036 (9Y-10Y, ...)
print(fetch_erp("India").describe())      # 7.08% = mature 4.23% + country risk 2.85%

toolkit = build(series, assumptions=assumptions)   # checks all the traps
print(assumptions.describe())             # Rf, ERP, sources, age

stock, index = fetch_prices(yahoo_symbol("LUPIN"), frequency="W", years=5)
beta = regression_beta(stock, index, frequency="W", benchmark="^NSEI")
print(beta.describe())                    # reports n and r2, flags a weak fit

cod = cost_of_debt(series.periods)        # None when it cannot be computed honestly
tax = tax_profile(series.periods)
coe = india_capm(risk_free=assumptions.rf_10y, beta=beta.value,
                 equity_risk_premium=assumptions.erp)
print(f"cost of equity {coe:.2%}")
```

`build()` raises `ValuationUnavailable` rather than returning something plausible when:

- a statement comes back **empty** (the ticker-mismatch trap)
- the benchmark is not the index requested (a forgotten `benchmark_ticker` silently
  uses `SPY`, which returns a *complete* series for an NSE stock)
- `Weighted Average Shares` is missing, so per-share output has no denominator
- there is too little date overlap between stock and benchmark to regress a beta

Network tests are excluded by default: `pytest` runs offline, `pytest -m network`
runs the live ones.

## Peer-relative valuation

`industry_beta` unlevers each peer at its own gearing, takes the median, and
relevers to the target's capital structure. Hamada matters: LUPIN's raw peer
median of 0.602 becomes **0.610** once unlevered to 0.512 and relevered at its
D/E of 0.26.

`compare_multiples` puts the target against peer medians for P/E, EV/EBITDA and
P/B. Live LUPIN output:

```
trailing_pe:  19.41x vs median 43.91x (-55.8%, n=4) (outside peer range)
forward_pe:   23.56x vs median 25.59x ( -7.9%, n=4)
ev_ebitda:    12.00x vs median 27.17x (-55.8%, n=4) (outside peer range)
price_to_book: 4.34x vs median  4.73x ( -8.1%, n=4)
```

LUPIN trades near peers on forward earnings and book but at roughly half their
trailing and EV multiples. That gap is a finding to investigate, not a data error.

### Two guards worth knowing

**Dispersion is judged on the interquartile range, not the full range.** Real
pharma betas span 0.285 end to end but only 0.117 between the quartiles —
one name (DIVISLAB) accounts for the difference. A full-range guard would refuse
a perfectly usable peer set because of a single outlier.

**A peer set must contain the target.** `TATAMOTORS.NS` returns no Yahoo
classification at all — a one-key dict on both NSE and BSE — so a naive
classifier drops it and computes a "peer" median excluding the company being
valued. `industry_beta` raises rather than doing that.

Negative P/Es are dropped before the median (a loss-maker has no meaningful
multiple), and the target is excluded from its own benchmark.

## Adapting FinanceToolkit for India

FinanceToolkit is built around US and euro-area assumptions. Four are wrong here,
and **three fail silently** — they change every number while looking plausible:

| Assumption | Default | Problem | Silent? |
|---|---|---|---|
| Risk-free rate | US 10Y (~4%) | India 10Y G-Sec is ~6.9% | **yes** |
| Benchmark | `SPY` | S&P 500 beta is meaningless for NSE | **yes** |
| Price symbol | `LUPIN` | Yahoo needs `LUPIN.NS` | no |
| Frame ticker | — | Must match the Toolkit ticker exactly | **yes** |
| Currency | USD-converted | Statements are INR | **yes** |

`equity_research.india` handles what it can:

```python
from equity_research import india_capm, statement_frames, wacc, yahoo_symbol

symbol = yahoo_symbol("LUPIN")            # "LUPIN.NS"
frames = statement_frames(series, ticker=symbol)   # same symbol - see below
toolkit = Toolkit(tickers=[symbol], benchmark_ticker="^NSEI", **frames)

coe  = india_capm(beta=1.0, equity_risk_premium=0.07)   # 13.90%
cap  = wacc(cost_of_equity=coe, cost_of_debt=0.09,
            equity_value=equity, debt_value=debt, tax_rate=0.25)  # 12.77%
```

### The risk-free rate cannot be expressed at all

`risk_free_rate` accepts **only** `13w`/`5y`/`10y`/`30y` (US Treasury) and the
`eur_*` curve. `risk_free_rate="inr_10y"` raises `InvalidArgumentError`. So
`india_capm` and `wacc` are computed here rather than delegated — there is no
supported way to tell FinanceToolkit about India. A test pins this, so if a future
version adds support it fails and the workaround gets revisited.

### The frame-ticker trap

If the ticker in your frames differs from `Toolkit(tickers=[...])`, you get **empty
statements with no warning** — every figure silently gone. Since prices need
`.NS` and our XBRL uses the bare code, this is the normal case, not an edge case.
Always pass the same symbol to both; two tests cover it.

### What still needs a decision

- **Risk-free rate source.** No free live India G-Sec feed is wired up; the
  constant is a pinned reference (6.90%) and should be refreshed or overridden.
- **Equity risk premium.** 7% is a placeholder. India's ERP is materially above
  the US ~5%; use a sourced figure before trusting a valuation.
- **Currency conversion.** For cross-ticker comparison, decide whether to convert
  or keep everything in INR.


```bash
pip install -e '.[dev]'
```

`concall-intelligence` is pinned by commit in `pyproject.toml`, since it is not
published. Bump the pin deliberately.
