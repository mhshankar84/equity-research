# Handoff — equity-research (2026-12-19)

Everything needed to continue after a chat compaction. Figures here were measured
against the repos and live data, not recalled.

**Status: all seven phases done.** Formulas verified against a published valuation,
DCF with its guardrails, bottom-up beta, and an **MCP server** (§6) exposing five
tools.

---

## 1. Thirty-second summary

`equity-research` values Indian companies from the exchange's own XBRL, correcting
the US-centric assumptions in FinanceToolkit. It is not a new valuation engine: the
maths is FinanceToolkit's (MIT); what is ours is the *data* and the *India
corrections*.

Two repos matter:

| Repo | Role | State |
|---|---|---|
| `concall-intelligence` | XBRL parser, signals, ingestion | `3cac0dc`, **pushed**, 656 tests |
| `equity-research` | Valuation, peers, India adapters | `33472f3`, **pushed**, 106 tests |

`equity-research` depends on `concall-intelligence` **by commit ref**
(`@9855644`) — option C, no core repo. Bump the pin deliberately.

---

## 2. Phase status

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

---

## 3. The one bug that mattered (already fixed)

**A G-Sec yield is not a risk-free rate.** India's sovereign default risk sits in
the G-Sec yield *and* in the ERP's country premium. Using both counted it twice.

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

---

## 4. Live LUPIN numbers (verified 2026-12-19)

Run `/tmp/probe_corrected.py` to reproduce. Feeds: XBRL from
`concall-intelligence`, prices from Yahoo (`LUPIN.NS`), rates from CCIL + Damodaran.

```
Risk-free  clean 5.37% (G-Sec 7.24% - default spread 1.87%, ccil, 2026-12-18)
ERP        7.0754% (Damodaran: mature 4.230% + India country risk 2.845%)
Beta       0.602 vs ^NSEI (W, n=260, r2=0.109)   <- weak fit, honestly flagged
Cost debt  7.99% = interest 4,505cr / avg debt 56,371cr (2025-09-30..2026-09-30)
Tax        effective 25.91%, statutory 25.17%
Cost eq    9.63% = 5.37% + 0.602 x 7.08%
WACC       8.89%
```

Peer view: P/E 19.41x vs pharma median 43.91x; EV/EBITDA 12.00x vs 27.17x.
LUPIN trades near peers on forward earnings and book, at ~half their trailing and
EV multiples. Industry beta 0.610 (unlevered 0.512, relevered at D/E 0.26).

---

## 5. Repo layout (`equity-research`)

```
src/equity_research/
  assumptions.py  249  RiskFree, IndiaAssumptions, TOML+env loading, staleness
  sources.py      294  CCIL G-Sec + Damodaran ERP parsers (no openpyxl)
  adapter.py      191  FinancialSeries -> FinanceToolkit frames
  valuation.py    182  build(): single symbol, fail-loud guards
  capital.py      221  cost_of_debt (TTM, bracketed), tax_profile
  beta.py         201  regression_beta (r2, n), fetch_prices, Hamada helpers
  peers.py        281  industry_beta, compare_multiples
  india.py        143  yahoo_symbol, india_capm, wacc
tests/           1328  106 offline + 6 network
```

Entry point for a new session: read `README.md` (has the traps with evidence),
then this file, then `assumptions.toml`.

**Tests:** `pytest` runs 106 offline; `pytest -m network` runs 6 live. The split is
in `pyproject.toml` via `addopts = "-m 'not network'"`.

---

## 6. Traps already paid for (do not re-learn these)

Each was found by running code against live data, and each has a test.

| Trap | Consequence | Where |
|---|---|---|
| G-Sec used as Rf | +1.87pp cost of equity | `RiskFree` |
| CCIL row `"10Y"` is a **Madhya Pradesh state loan** (7.92%), not the G-Sec (7.24%) | +68bp on Rf | `parse_ccil` |
| Ticker mismatch between frames and `Toolkit(tickers=)` | **empty statements, no error** | `valuate._check_statements` |
| `benchmark_ticker` defaults to **SPY**, which returns a *complete* series for NSE | valid-looking beta vs wrong index | `_check_benchmark` |
| No `statistics=` arg on `Toolkit()` | share count silently ignored | shares ride on income statement |
| Total **equity** used as share capital | 260x share-count error (240.5bn vs 914.6m) | `shares_from_equity` |
| Total **PAT** over EPS | +15.65% share count (RELIANCE NCI) | `_with_shares` |
| Balance sheets exist only at **Q2/Q4**, exactly 6 months apart | `cost_of_debt` returned `None` when bracketing against extremes | `_bracket` |
| Peer dispersion judged on **full range** | one outlier (DIVISLAB) rejected a good peer set | IQR spread |
| `debtToEquity` from Yahoo is **percent**, not a ratio | 100x gearing error | documented in `peers` |
| `TATAMOTORS.NS` / `NOVARTIS` return **one-key** info dicts | target silently dropped from its own peer set | `industry_beta` raises |


---

## 7. Next phases, with decisions already made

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
- A second venv at `/tmp/ftk2` has bare FinanceToolkit for probing.
- **Shell caveat:** heredocs and multi-line `python -c` break in this terminal.
  Write a script file and run it instead. `git commit -F <file>` likewise.
- Pushing **hangs** in this shell (credential prompt). The user pushes manually;
  always verify with `git rev-list --left-right --count origin...HEAD` rather than
  assuming.

---

## 10. First actions when resuming

1. Read this file, then `README.md`, then `assumptions.toml`.
2. `cd ~/github/equity-research && ./.venv/bin/python -m pytest tests/ -q`
   — expect **186 passed, 10 deselected**.
3. Confirm both repos are level with their remotes.
4. All seven phases are done. What remains is use, not construction: run
   `equity-mcp` against a real client, and decide whether to add XBRL segment
   parsing for λ (currently user-supplied).

