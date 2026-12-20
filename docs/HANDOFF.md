# Handoff — equity-research (2026-12-19)

Everything needed to continue after a chat compaction. Figures here were measured
against the repos and live data, not recalled.

**Status: v1 done, plus a v2 increment in progress.** All seven phases are built and
verified. Phase 1 of the v2 work (country-weighted λ groundwork) is done; **Phase 3
(DCF bridge) is scoped but not started** — see §8.

Both repos are **level with their remotes**. `equity-research` is at `7fdc097`.

---

## 1. Thirty-second summary

`equity-research` values Indian companies from the exchange's own XBRL, correcting
the US-centric assumptions in FinanceToolkit. It is not a new valuation engine: the
maths is FinanceToolkit's (MIT); what is ours is the *data* and the *India
corrections*. It also exposes an MCP server so an agent can drive it.

Two repos matter:

| Repo | Role | State |
|---|---|---|
| `concall-intelligence` | XBRL parser, signals, ingestion | `3cac0dc`, **pushed**, 656 tests |
| `equity-research` | Valuation, peers, India adapters, MCP server | `7fdc097`+bridge, **pushed**, 214 tests |

`equity-research` depends on `concall-intelligence` **by commit ref**
(`@9855644`) — option C, no core repo. Bump the pin deliberately.

---

## 2. Phase status — v1 all done

| Phase | What | State |
|---|---|---|
| **A** | `RiskFree` + clean risk-free rate | ✅ `33472f3` |
| **C** | λ revenue exposure | ✅ `exposure.py`, 17 tests |
| **B** | Verification vs Damodaran | ✅ `verification.py`, 11 tests |
| **D** | DCF + capped terminal growth | ✅ `dcf.py`, 26 tests |
| **E** | Bottom-up global beta | ✅ `global_beta.py`, 19 tests |
| **F** | MCP server | ✅ `server.py`, 10 tests |

Order agreed with the user: **A → C → B → D → E → F**. B sits before D so the cost
of capital is locked before `dcf.py` discounts with it. F is last so its schemas
reflect the final `RiskFree` / `RevenueExposure` / `ValuationUnavailable` types.

### v2 increment

| # | What | State |
|---|---|---|
| **1** | Country CRPs for weighted λ | ✅ `parse_damodaran` both layouts, 9 tests |
| **2** | DCF parity vs Zomato | ✅ `bridge.py` + parity to 1e-6, 19 tests |

**v1 is complete and λ stays manual by decision** (§8). The DCF bridge now exists and
is verified to 1e-6 against Damodaran's Zomato sheet, but its optional items are not
yet auto-populated from XBRL (§8).



---

## 3. The bugs that mattered (all fixed)

Five silent bugs were caught by testing against live data. Each produced a
*plausible number*, which is why none would have surfaced from code review.

### 3.1 Sovereign risk counted twice (the biggest)

A G-Sec yield carries India's default risk, and the ERP's country premium prices the
same risk again. Using both double-counted it:

```
G-Sec (CCIL 2026-12-18)   7.2413%
India default spread      1.8678%   (Damodaran col D, Moody's Baa3)
Clean risk-free           5.3735%

Cost of equity   11.50% -> 9.63%    (-1.87pp)
WACC             10.37% -> 8.89%    (-1.48pp)
```

`RiskFree` makes the mistake unrepresentable: it carries `clean`, `raw`,
`default_spread`, and `__post_init__` rejects any object where
`raw - default_spread != clean` (tolerance `1e-9`). `india_capm` refuses a bare
float unless `assume_clean=True`, because 5.37% and 7.24% are indistinguishable by
inspection.

### 3.2 Book equity used as gearing in Hamada

Yahoo's `debtToEquity` divides by *book* equity, catastrophically wrong for a company
trading far above book:

```
peer   debtToEquity/100   totalDebt/marketCap
NVS    1.286              0.172     <- 7.5x overstatement
GSK    1.296              0.247
```

Median unlevered beta: **0.226 (book) vs 0.354 (market)** — 57% understated.
Always use `totalDebt / marketCap`.

### 3.3 Terminal value double-discounted

The first DCF built the perpetuity from the *present value* of the final year and
discounted again. LUPIN read **Rs 1,769/share instead of 3,096** — 75% low. Caught
only by a closed-form comparison test.

### 3.4 Cumulative cash flow treated as quarterly

Every period reports `statement_months = 3`, but cash flow is cumulative:

```
2026-03-31  cfo 75,456cr   (span 12)
2026-09-30  cfo 29,062cr   (span 6)
```

Summing the two most recent doubles the truth. `twelve_months()` windows by
`months_for(field)`, which carries the real span.

### 3.5 A state loan read as the benchmark G-Sec

CCIL's table has two plausible "10-year" rows; the `10Y` label is a Madhya Pradesh
state loan at 7.92%, 68bp above the 7.24% G-Sec. `parse_ccil` requires both the
`9Y-10Y` bucket and `GS <year>` in the name, and rejects `SGS`.


---

## 4. Live LUPIN numbers (verified 2026-12-19)

Reproduce with `.venv/bin/python /tmp/probe_server.py` (calls the MCP tools directly).
Feeds: XBRL from `concall-intelligence`, prices from Yahoo (`LUPIN.NS`), rates from
CCIL + Damodaran.

```
Risk-free  clean 5.37% (G-Sec 7.24% - default spread 1.87%, ccil, 2026-12-18)
ERP        7.0754% (Damodaran: mature 4.230% + India country risk 2.845%)
Beta       0.602 vs ^NSEI (W, n=260, r2=0.109)   <- weak_fit: true
Cost debt  7.99% = interest 4,505cr / avg debt 56,371cr (2025-09-30..2026-09-30)
Tax        effective 25.91%, statutory 25.17%
Cost eq    9.63% = 5.37% + 0.602 x 7.08%
WACC       9.43%   (server, market-cap weights from Yahoo)
```

Note the WACC appears as 8.89% in some earlier probe output. That figure came from a
hand-supplied capital structure; **9.43% is the one the server reports** and is the
number to quote.

Peer view: P/E **19.41x vs pharma median 43.91x**; EV/EBITDA **12.00x vs 27.17x**.
LUPIN trades near peers on forward earnings and book, at ~half their trailing and
EV multiples.

Bottom-up beta: unlevered median **0.354** from 5 global peers, relevered to
**0.422** at D/E 0.26. Sector cross-check 0.553 (gap −0.198, warned). Local
regression 0.602 — the 0.180 spread between local and bottom-up is worth reviewing.

DCF: FCFF **5,491cr** (CFO 75,456cr − capex 20,549cr, both 12-month windows), TTM
revenue 30,746cr, FCFF margin **17.9%**. The model lands above market at every growth
assumption tried (Rs 2,586–4,538 vs market 2,285), terminal value 61–72% of total.

---

## 5. Repo layout (`equity-research`)

```
src/equity_research/                                                3,291 lines
  assumptions.py  249  RiskFree, IndiaAssumptions, TOML+env loading, staleness
  sources.py      294  CCIL G-Sec + Damodaran ERP parsers (no openpyxl needed)
  adapter.py      191  FinancialSeries -> FinanceToolkit frames
  valuation.py    182  build(): single symbol, fail-loud guards
  capital.py      221  cost_of_debt (TTM, bracketed), tax_profile
  beta.py         217  regression_beta (r2, n, market param), fetch_prices, Hamada
  peers.py        281  industry_beta, compare_multiples (Indian peers)
  global_beta.py  257  bottom-up beta from global peers, STATUTORY_TAX, dedup
  exposure.py      88  RevenueExposure (lambda), from_breakdown()
  dcf.py          284  twelve_months(), discounted_cash_flow(), business-type guards
  bridge.py       134  EquityBridge: failure adjustment, EV->equity, options
  verification.py 186  parity_check() vs Damodaran Zomato, drift_report()
  server.py       504  MCP server: five tools, stdout discipline, refusals as data
  india.py        172  yahoo_symbol, india_capm (exposure-aware), wacc
  __init__.py     165  66 exports
tests/           2216  195 offline + 10 network
```

Entry point for a new session: read `README.md` (traps with evidence), then this
file, then `assumptions.toml`.

**Tests:** `pytest` → 214 passed, 10 deselected. `pytest -m network` → 10 passed (224
collected). Split is in `pyproject.toml` via `addopts = "-m 'not network'"`.

`tests/test_country_rows.py` is **network-gated in practice**: it reads
`/tmp/ctryprem.xlsx` and skips when absent. Not committed because it is third-party.

**Dependencies:** pandas, pydantic, fastmcp, mcp, financetoolkit, and
`concall-intelligence` pinned by git commit. Console script: `equity-mcp`.


---

## 6. Traps already paid for (do not re-learn these)

Each was found by running code against live data, and each has a test.

| Trap | Consequence | Where |
|---|---|---|
| G-Sec used as Rf | +1.87pp cost of equity | `RiskFree` |
| CCIL row `"10Y"` is a **Madhya Pradesh state loan** (7.92%), not the G-Sec (7.24%) | +68bp on Rf | `parse_ccil` |
| Ticker mismatch between frames and `Toolkit(tickers=)` | **empty statements, no error** | `valuation._check_statements` |
| `benchmark_ticker` defaults to **SPY**, which returns a *complete* series for NSE | valid-looking beta vs wrong index | `_check_benchmark` |
| No `statistics=` arg on `Toolkit()` | share count silently ignored | shares ride on income statement |
| Total **equity** used as share capital | 260x share-count error (240.5bn vs 914.6m) | `shares_from_equity` |
| Total **PAT** over EPS | +15.65% share count (RELIANCE NCI) | `_with_shares` |
| Balance sheets exist only at **Q2/Q4**, exactly 6 months apart | `cost_of_debt` returned `None` when bracketing against extremes | `_bracket` |
| Peer dispersion judged on **full range** | one outlier (DIVISLAB) rejected a good peer set | IQR spread |
| `debtToEquity` from Yahoo is **percent**, not a ratio | 100x gearing error | `peers`, `server` |
| `debtToEquity` uses **book** equity | 57% understated unlevered beta (NVS 1.286 vs 0.172) | use `totalDebt/marketCap` |
| `TATAMOTORS.NS` / `NOVARTIS` return **one-key** info dicts | target silently dropped from its own peer set | `industry_beta` raises |
| **Terminal value from a discounted cash flow** | double-discounted, 75% low | `nominal[-1]`, closed-form test |
| `statement_months` says 3 while cash flow is cumulative | 2x on FCFF | `twelve_months` uses `months_for` |
| Global peer beta vs `^GSPC` | r² 0.081 — barely determined; sector ETF gives 0.364 | report both, warn on gap |
| `WEAK_R2 = 0.10` | flagged nothing in a market where all names sit 0.109–0.456 | raised to 0.20 |
| Ind AS 108 geographic tags in Integrated Filing XML | **they do not exist** — business segments only | λ stays manual |
| Damodaran country sheet has **two row layouts** | unrated rows have no CRP column; reading them as rated gave Russia a 5.57% mature premium | `parse_damodaran` refuses them |



---

## 7. Each phase, with the decisions taken

### Phase C — λ revenue exposure ✅ DONE

Built as `exposure.py`: `RevenueExposure(lambda_, source, breakdown)` with
`from_breakdown({region: share})`. `india_capm` now takes
`equity_risk_premium: float | CountryERP` and `exposure: RevenueExposure | None`.

Verified: TCS at λ=0.05 gives Ke 9.12% against 11.44% domestic (−2.32pp).

**Decisions embodied:**
- λ scales the **country premium only**, never the mature premium.
- A plain `float` ERP **disables** scaling (split unrecoverable) — tested.
- Omitting `exposure` warns and assumes 1.0.
- No Yahoo `revenueByRegion` scraping: manual only, per the user's instruction.
- `INDIA_10Y_G_SEC` deleted; no longer exported.

**To pick up here:** the λ *values* are user-supplied. An XBRL segment parser
would be the honest source, but the exchange XBRL read here does not carry
geographic splits.

### Phase B — verification ✅ DONE

Built as `verification.py`: `parity_check()` (Tier 1) and `drift_report()` (Tier 2).
The reference case is `DAMODARAN_ZOMATO`, hard-coded from the workbook.

**Tier 1 result: MATCH.** Ke −0.0000bp, WACC −0.0027bp, both inside a 2bp
tolerance. The WACC residual is Damodaran's own weight rounding (his weights sum to
1.0000044), not a formula difference. Three tests assert a wrong Rf, beta or ERP
each *break* parity, so the check cannot pass vacuously.

**Tier 2 result:** our 2026 inputs vs his 2021 case differ by −64bp on Ke, and the
attribution names **beta** (−3041bp) as the dominant cause, not the rates. That is
the expected shape — LUPIN is a lower-beta business than Zomato was.

**Fixture:** `/tmp/ZomatoIPO.xlsx` is **not committed** (third-party, 180KB). The
inputs are frozen in `DAMODARAN_ZOMATO`, so tests run offline without it. To
re-verify against the live workbook, re-download from
`http://www.stern.nyu.edu/~adamodar/pc/blog/ZomatoIPO.xlsx`.

**Caveat:** Zomato is July 2021 and pre-profit. That is why it is a good parity
fixture — cost of capital is isolated from terminal-value assumptions — but it says
nothing about DCF mechanics, which is Phase D.

### Phase D — DCF ✅ DONE

Built as `dcf.py`: `twelve_months()`, `discounted_cash_flow()`,
`check_terminal_growth()`, `check_business_type()`.

**The cash-flow window is the non-obvious part.** Indian filings report cash flow
semi-annually while `statement_months` says 3 for every period, so a naive sum of the
two most recent periods doubles the truth. `twelve_months()` windows by
`months_for(field)` and prefers a filed full year over summed halves. Tests use the
real LUPIN pattern (annual at Q4, half-year at Q2, absent at Q1/Q3).

**A 75% bug the closed-form test caught.** The first version built the perpetuity
from the *present value* of the final year and discounted again — double-counting the
factor. LUPIN read Rs 1,769/share instead of 3,096. Nothing but a comparison against
an independently derived formula would have found it; the number was plausible.

**Guards:** `terminal_growth > rf_clean` raises; `wacc <= terminal_growth` raises;
negative FCFF raises. Banks/NBFCs raise `UnsupportedBusiness`; cyclicals return a
`mid-cycle margins` warning. Missing Yahoo metadata is allowed through rather than
blocked — over-correction.

**Open concern for the next session:** LUPIN's DCF lands **above** market at every
growth assumption (Rs 2,586–4,538 vs 2,285), with terminal value 61–72% of total.
The starting FCFF is sound — 5,491cr against TTM revenue of 30,746cr is a 17.9%
margin, a 5.25% yield on market cap — so the excess is a growth/terminal assumption
problem, not a bad cash flow. Two improvements would firm this up:

1. **Normalise the base FCFF** across several years rather than anchoring on one, so a
   working-capital swing cannot compound into perpetuity.
2. **Derive growth from reinvestment** (`g = reinvestment rate × ROIC`) instead of
   assuming it, which self-limits growth to what the capital base can support.

*Correction: an earlier version of this file said "3.07kcr of revenue". The figure is
30,746cr — the number was misread by a factor of ten when dividing by 1e7.*

### Phase E — bottom-up beta ✅ DONE

Built as `global_beta.py`: `PeerBetaInput`, `global_beta()`, `deduplicate()`,
`cash_adjust()`, `unlevered_from_peer()`, `canonical_ticker()`, `STATUTORY_TAX`.

**The bug that mattered — book vs market gearing.** Yahoo's `debtToEquity` divides by
*book* equity, which is wildly wrong for a company trading far above book:

    peer   debtToEquity/100   totalDebt/marketCap
    NVS    1.286              0.172     <- 7.5x overstatement
    GSK    1.296              0.247

Unlevering on book ratios gave median 0.226; on market values 0.354 — a **57%**
understatement heading straight into Ke. Use `totalDebt / marketCap`, never
`debtToEquity / 100`.

**Sector-rescaled is a cross-check, not the primary.** Market-based (^GSPC) is the
Damodaran-standard construction and the median across peers is what makes each noisy
fit usable. Sector ETF betas fit far better (r² 0.364 vs 0.081) but estimation errors
compound when two OLS betas are multiplied, so it is reported alongside with a
warning when the gap exceeds 0.15.

**Live result:** unlevered median 0.354 from 5 peers, relevered to 0.422 at D/E 0.26;
sector cross-check 0.553 (gap −0.198, warned); local regression 0.602. The spread of
0.180 between local and bottom-up is itself worth reviewing.

**Open question:** is a *global* peer set right for an Indian pharma at all? An
India-specific or emerging-market peer set would avoid importing US pharma's risk
profile. Damodaran's `Industry Average Beta (Global)` sheet is available as a
cross-check.

### Phase F — MCP server ✅ DONE

Built as `server.py` on `mcp.server.mcpserver.MCPServer`, mirroring
`concall-intelligence/mcp_server.py` conventions. Console entrypoint `equity-mcp`.

Five tools: `get_assumptions`, `cost_of_capital`, `dcf`, `peer_comparison`,
`statements_for`. (`refresh_assumptions` was dropped: refreshing writes to
`assumptions.toml`, which is a file mutation an agent should not trigger silently.)

**Verified over a real stdio session** — `initialize` then `tools/call` returns
`ok: true` with `clean 5.37% (G-Sec 7.24% - default spread 1.87%, ccil)`. All five
tools advertised, 4,379 bytes of clean JSON-RPC, no protocol corruption.

**Two rules that shape the file:**
- **stdout belongs to the protocol.** `_quiet()` redirects dependency output to
  stderr for the duration of a call; a stray `print` would break the stream.
- **Refusals are data.** Every tool returns `{"ok": false, "reason": ...}` for a bad
  ticker, a bank, or a missing window, with a catch-all so an unexpected fault cannot
  crash the transport.

**A threshold corrected while building it:** `WEAK_R2` was 0.10, which flagged
nothing in a market where every measured name sits at 0.109–0.456. Raised to 0.20, so
LUPIN (0.109) is flagged weak and TCS (0.245) is not.


---

## 8. Loose ends and open questions

**Automated λ is not possible from this XBRL — verified, not assumed.** The
suggestion was to read Ind AS 108 geographic segment revenue from the XBRL instance.
Probed across four companies (LUPIN, TCS, RELIANCE, HINDUNILVR), the filings carry
**business** segments only, never geographic:

| Company | Reportable segments (from the filing) | Geographic revenue tags |
|---|---|---|
| LUPIN | `a) Pharmaceuticals`, `b) Others` | **none** |
| TCS | `Banking, Financial Services and Insurance` | **none** |
| RELIANCE | `Oil to Chemicals (O2C)` | **none** |
| HINDUNILVR | `Home Care` | **none** |

The single geographic-looking element is
`AdjustmentsForUnrealisedForeignExchangeLossesGains`, an FX adjustment unrelated to
revenue. There is one `SegmentRevenue` fact per filing and no domestic/outside-India
split.

So λ stays user-supplied, which is why `RevenueExposure` warns when defaulted. To
automate it later, the source would have to be the **annual report PDF or its own
XBRL**, not the integrated-filing instance this package reads. Options, in order of
effort:

1. Manual λ from the annual report's geographic note (what the code supports today).
2. Parse the annual-report XBRL, which does carry Ind AS 108 geographic
   disaggregation — a different document from the quarterly integrated filing. Note
   that `financials.list_financial_filings` returns only `Integrated Filing-
   Financials` and `Integrated Filing- Governance`, so this needs a different NSE
   endpoint or the annual report itself; it is not a small change.
3. Derive λ from a filing *proxy* such as export incentives or FX gains, which is
   inferential and should not be presented as disclosed data.

### Country-weighted λ: 9 of 10 jurisdictions, Russia not among them

`parse_damodaran(workbook, country)` reads per-country CRPs, which is what a
country-weighted λ needs. The sheet has **two row layouts** and they are not
equivalent:

```
rated    C=rating            D=default spread  E=total ERP  F=country risk
unrated  C=mature+spread     D=default spread  E=spread x 0.6564   (no F, no G)
```

The 29 unrated countries, **Russia among them**, have no country-risk column. Their
`C` is mature-plus-spread rather than a total, and `E` is the spread scaled *down*.
An attempt to read them as rated rows gave Russia a 5.57% mature premium instead of
4.23%. `parse_damodaran` therefore returns `None` for them deliberately: deriving a
CRP as `spread x relative volatility` is a calculation, not a reading.

Available for weighting: India, US, Brazil, South Africa, Japan, Germany, China, UK,
France. **Not** Russia — a caller needing it must supply the CRP explicitly.

### DCF parity: the Zomato sheet supports it (inspected 2026-12-19)

`ZomatoIPO.xlsx` → `Valuation output` contains a fully itemised bridge that
reconciles to the paisa:

```
Value of operating assets      263,006.83
  - Debt                         1,534.63
  - Minority interests              57.09
  + Cash                        15,332.03
  + IPO Proceeds (stay in firm) 90,000.00
  + Non-operating assets        30,627.67
= Value of equity              397,374.81
  - Value of options            73,244.53
= Equity in common stock       324,130.28
  / Shares (7,946.68m)
= Per share                         40.79
```

Also present: PV of ten FCFF years (50,979.90), PV of terminal (225,869.40), the
probability-of-failure adjustment (`0.9 x sum + 0.1 x proceeds = 263,006.83`),
terminal cost of capital 8.97%, and cost of capital 10.2525%.

**`discounted_cash_flow()` supports none of the bridge beyond `net_debt`.** It has no
minority interest, non-operating assets, options, IPO proceeds, or failure
adjustment. So a parity test would fail today — not because the discounting is wrong
(Phase B proved Ke and WACC) but because the bridge is missing.

### The bridge is now built and verified ✅

`bridge.py` implements it, and `discounted_cash_flow(bridge=...)` uses it. Starting
from the two present values the sheet reports, the walk reproduces **40.788117** to
1e-6. Live effect on LUPIN: **Rs 3,174 → Rs 2,692** per share, a 15% overstatement
removed.

**The terminal value is deliberately not reproduced.** Its numerator is not any single
visible cell — `PV(terminal)` in the sheet is `TV x L17`, and `TV` itself does not
reconcile to `M13 / (M16 - M2)`. Since the numerator cannot be read, the present value
of the terminal is an input. Testing the bridge is meaningful; reverse-engineering
Damodaran's cell internals would not be.

**Still manual:** `NonControllingInterest` and
`InvestmentsAccountedForUsingEquityMethod` exist in the filings but are **not** in
`concall-intelligence`'s `_XBRL_FIELDS`, so `FinancialPeriod` never sees them. Wiring
them means changing that repo on a pinned commit. Options, failure probability and
non-operating assets are never inferable from XBRL at all.



**Open decisions the user has not yet answered:**

1. Whether Phase F should be narrowed to the three ready tools now, or wait until
   D/E land. (Asked; no answer — superseded, all five are built.)
2. Which exact Damodaran valuation to match in Phase B — Zomato is the default
   because the workbook is verified downloadable.


**Known loose ends in the code:**

- `INDIA_10Y_G_SEC` was deleted in Phase C. Any external code importing it will
  break; it had no consumers inside either repo.
- `concall-intelligence/docs/EXTRACTION_PLAN.md` still says "pass an India G-Sec
  rate" for WACC. That advice is now **incomplete** — the G-Sec must first be
  cleaned of the default spread, per §3. Worth a one-line correction there when
  convenient; not urgent, since that repo does no valuation itself.
- `finance-toolkit`'s `get_valuation()` does not exist (use `toolkit.ratios` /
  `toolkit.models`), and price-dependent ratios need a Yahoo-resolvable symbol.

**Verified (Phase B):** the cost-of-capital formulas reproduce Damodaran's Zomato
worksheet to **0.0000bp on Ke** and **0.0027bp on WACC**. What remains unverified is
the **DCF** — no terminal value or projection has been checked against anything,
because none exists yet (Phase D).

---

## 9. Environment

- Python **3.14** venv at `equity-research/.venv`.
- Install: `pip install -e '.[dev]'`. `concall-intelligence` comes from the git pin.
  Console script: `equity-mcp` (installed by the same command).
- **Probe scripts under `/tmp` are ephemeral.** `probe_server.py`,
  `probe_corrected.py`, `probe_geo.py` and the rest were scratch files and will be
  gone after a reboot. Nothing in the package depends on them; re-derive from the
  tests if needed.
- `/tmp/ZomatoIPO.xlsx` is likewise not committed (third-party, 180KB). Its inputs
  are frozen in `DAMODARAN_ZOMATO`, so verification tests run without it.
- **Shell caveat:** heredocs and multi-line `python -c` break in this terminal.
  Write a script file and run it instead. `git commit -F <file>` likewise.
  `timeout` is not available on macOS.
- Pushing **hangs** in this shell (credential prompt). The user pushes manually;
  always verify with `git rev-list --left-right --count equity-research/main...HEAD`
  rather than assuming.

---

## 10. First actions when resuming

1. Read this file, then `README.md`, then `assumptions.toml`.
2. `cd ~/github/equity-research && ./.venv/bin/python -m pytest tests/ -q`
   — expect **214 passed, 10 deselected** (224 collected).
3. Both repos are level with their remotes: `equity-research` at `7fdc097`,
   `concall-intelligence` at `3cac0dc`.
4. **v1 is complete.** The v2 increment has one phase done and one scoped:
   - ✅ **Country-weighted λ groundwork** — `parse_damodaran` now handles both row
     layouts and refuses the 29 unrated countries deliberately. 9 of 10 major
     jurisdictions readable; Russia is not.
   - ✅ **DCF bridge** — `bridge.py`, verified to 1e-6 against the Zomato sheet (§8).
     Still manual: auto-populating minority interest and non-operating assets from
     XBRL needs a change in `concall-intelligence` (§8).
5. Two other things worth doing, unchanged from before:
   - **Normalise the DCF base year** (multi-year average FCFF, growth from
     reinvestment rate × ROIC) so LUPIN stops landing above market at every
     assumption.
   - **Wire the server into OpenWork**: `mcp.<name>`, `type: "local"`, a flat map in
     `<project>/.opencode/opencode.jsonc` or the global `~/.config/opencode/opencode.jsonc`.
     **No `servers` wrapper** — with one, OpenWork registers a single server named
     `servers` and the real name never appears in the catalog. Absolute paths; restart.

## 11. Commits, for orientation

```
7fdc097  docs: record the Phase 1 outcome and what the Zomato sheet offers
030f004  sources: stop reading unrated Damodaran rows as if they were rated
43d8a19  docs: bring the handoff up to date for a compaction
d5604b5  docs: record that automated lambda is not available from this XBRL
1fdc3b9  server: an MCP server over the valuation pipeline
964cfac  global_beta: bottom-up beta, and the book-equity trap
21a65d4  docs: correct a 10x revenue misreading and record the DCF improvement
8708318  dcf: free cash flow to the firm, with the Indian-filing guardrails
3d3faf1  verification: reproduce Damodaran's Zomato worked example
3c225bb  exposure: scale the country premium by revenue exposure
33472f3  riskfree: stop double-counting India's sovereign risk
222e6de  sources: read Rf and ERP from CCIL and Damodaran instead of pinning them
14486e2  peers: industry betas with Hamada, and multiple medians
88a47dc  valuation: a checked boundary that fails loudly instead of plausibly
efc65e3  assumptions, capital: sourced rates and an honest cost of debt
```



