# Macpower CNC Machines (NSE: MACPOWER)

**Analysis date:** 20 December 2026
**Latest results:** Q2 / H1 FY27, quarter ended 30 September 2026
**Latest concall:** 27 October 2026 (transcript filed 30 October 2026)
**Accounts basis:** standalone — the company files no consolidated statements
**Currency:** INR; ₹1 crore = ₹10 million

---

## Summary

Macpower is a growing Indian CNC machine-tool maker with a strong order book and
management guiding 25–30% revenue growth for three years. The business is
genuinely performing: Q2 FY27 revenue grew 40.4% y-o-y with EBITDA margin
expanding to 16.6%.

**It cannot be valued on a DCF from the public filings, and this report does not
present a DCF value.** The reason is not missing data in the ordinary sense — the
income statement, balance sheet and cash flow are all filed. The problem is that
the free cash flow history is unusable as a base (`−₹9cr` to `₹14cr`, a 916%
spread across the two filed full years), so the model output depends almost
entirely on which year is chosen as the starting point.

The DCF tool was run and it returns numbers. **Those numbers are not a target
price and are not used as one here.** The single value ranges from ₹71 to ₹294
per share depending only on the base year, against a market price of ₹2,535 —
a range too wide to support any conclusion about whether the stock is cheap or
expensive.

What can be said with confidence is narrower and more useful: the company is
growing fast, the order book is real and disclosed, the cash conversion is
currently poor, and the market is paying ~6.3× trailing revenue and ~59× trailing
earnings for it. Whether that is justified is a question about future margins and
cash conversion, not about a discounted cash flow.

---

## 1. Business

Macpower CNC Machines makes CNC turning centres and machining centres, sold
largely into Indian manufacturing — auto components, general engineering,
and increasingly defence and aerospace. Average realisation per machine is
**₹20.36 lakh** (concall, Q2 FY27).

Two facts about the filings matter for everything that follows:

- **Standalone only.** Every one of the company's seven NSE filings carries
  `'consolidated': 'Standalone'`. Group data does not exist to read.
- **No interest expense is disclosed in the XBRL** across the periods read,
  even though the balance sheet carries ₹7.1cr of debt. This is the single most
  consequential data gap in this analysis and is treated in §4.

---

## 2. Q2 / H1 FY27 results

Management's opening remarks, verified against the transcript:

| Metric | Q2 FY27 | Growth y-o-y |
|---|---|---|
| Revenue | ₹120.33cr | **+40.4%** |
| EBITDA | ₹19.94cr | **+40.8%** |
| EBITDA margin | 16.6% | — |
| PAT | ₹13.47cr | **+43.7%** |
| PAT margin | 11.2% | +26 bps |
| EPS | ₹13.47 | +43.8% |

H1 FY27: net profit margin 10.7% (+120 bps y-o-y), EPS ₹23.05 (+65.5% y-o-y).

Management described Q2 and H1 as **"the highest ever performance in Macpower's
history in terms of revenue, EBITDA and PAT."**

**Order book (Q2 FY27):**

| Item | Value | Note |
|---|---|---|
| Pending order book | **₹476cr** | **+36% y-o-y** |
| NEXA series share of order book | ~40% | higher-value product mix |
| Domestic bids submitted | ₹745cr | not yet orders |
| Government tender bids | ₹194cr | |
| Total bids in pipeline | ₹939cr | |

The distinction between **order book (₹476cr)** and **bids in pipeline (₹939cr)**
matters: only the first is contracted. A reader who treats ₹939cr as backlog would
overstate committed revenue by roughly a year's turnover.

---

## 3. Management guidance

Verbatim from the 27 October 2026 call, because guidance paraphrased is guidance
softened:

- **FY27:** *"in last first quarter we committed 30% growth and I think we
  delivered that growth in quarter 2 and now I am increasing our guidance for
  this year growth is nearly **35%**."*
- **FY27–FY29:** *"I think we will continue our growth journey like **25% to 30%**
  … on coming three years visibility is very much clear. With the new existing
  plant, we are able to deliver the more machines and the guidance for the coming
  three years is 25% to 30%."*
- **Margin inflection:** *"When your new capacity is built, not next year, but
  after that, you can put a margin of over **20%**."*
- **Capacity utilisation:** *"we are at around **95%** utilization."*
- **New plant:** capacity at the newly acquired **13 acres (9 + 4)** adjacent to
  the existing plant *"has started and it is expanded to come into operation by
  end of quarter 2 2027–2028."*
- **Q2 capex:** ₹2.89cr.

**Read the guidance in sequence.** FY27 is guided at 35%, then decelerating to
25–30% for the following two years. The 20%+ margin is explicitly *conditional on
capacity that will not be operational until Q2 FY28*. So the honest model is: two
more years of ~25–30% growth at roughly current margins, then a margin step-up
that depends on a plant not yet running.

**Guided growth is not free cash flow growth.** This distinction is the core of
the valuation problem in §4.

---

## 4. Valuation: why there is no DCF value

### 4.1 The discount rate is an estimate, not a calculation

`dcf` and `cost_of_capital` both return **`wacc_status: "estimated"`**, and the
tool states the assumption explicitly:

> `wacc_assumption`: "immaterial-debt approximation: cost of debt carried at 0%"
>
> `wacc_note`: "cost of debt was not observable and debt is 0.28% of capital,
> below the 0.5% materiality threshold; it is approximated at 0% as an
> immaterial-debt approximation, which moves WACC by less than a basis point
> here. WACC is an estimate, not a calculated figure."

This is stated plainly rather than buried:

| Input | Value | Status |
|---|---|---|
| Cost of equity (CAPM) | 13.83% | computed |
| Beta | 1.195 | **weakly determined (R² 0.085)** |
| Cost of debt | **not observable** | **approximated at 0%** |
| Debt weight | 0.28% | measured |
| Effective tax | 25.09% (statutory 25.17%) | measured |
| **WACC** | **13.79%** | **`estimated`** |

Two independent judgements are reported, and they must not be confused:

| Field | Question | Value here |
|---|---|---|
| `wacc_status` | was every input measured? | **`estimated`** |
| `assumption_materiality.level` | how much does the approximation matter? | **`low`** |

**`low` materiality is not a measurement.** It says the approximation does not
change the answer materially. It does **not** say the cost of debt was observed —
it was not — and it does not upgrade the calculation to `calculated`. The tool
carries this as a mandatory note beside the grade:

> "Low materiality means the approximation does not materially change WACC or the
> valuation. It does NOT mean the input was measured: the cost of debt remains
> unobservable, WACC remains an estimate, and the calculation status stays
> 'estimated'."

The grade rests on WACC alone here, because the DCF did not pass its other
validity gates (§4.3), so `value_assessed` is `false`. The tool says so in `basis`:
*"WACC moves 3.12bp across plausible borrowing costs, within the 10bp low bound;
valuation not assessed."* A valuation spread is deliberately not reported, since a
range across an invalid valuation would measure nothing.

**The 0.5% debt threshold and the 10bp materiality bound are modelling
conventions, not economic constants.** Nothing in finance fixes them there. The
debt threshold is used because at that weight the debt contribution to WACC is
smaller than the precision of the beta estimate, so a refusal would imply a false
precision about the inputs that *are* measurable. A different analyst could defend
0.2% or 2%. Both are configurable.

### 4.2 Does the approximation change the answer? No.

This is the question that decides whether an estimated WACC may be used at all, and
it is answerable rather than arguable:

| Cost of debt assumed | WACC |
|---|---|
| 0% (used) | 13.7899% |
| 6% | 13.8023% |
| 8% | 13.8065% |
| 10% | 13.8106% |
| 12% | 13.8148% |
| 15% | 13.8210% |

**Full spread: 3.12 basis points** across borrowing costs from free to 15%. The
approximation is immaterial to WACC by a factor of roughly thirty compared with the
±80bp uncertainty in the beta alone. Using it is defensible *because* the
sensitivity is this narrow — not because zero is the true borrowing cost.

### 4.3 The valuation is still unavailable, for a different reason

Here is the part that overrides §4.2. The WACC is usable; **the base cash flow is
not.**

| Filed full year | FCFF |
|---|---|
| Earlier year | **−₹9cr** |
| Latest year | **+₹14cr** |

The tool's own guard flags this:

> `base_year_note`: "free cash flow ranged −89,987,000–140,290,000 over 2 years
> (916% of the average): the per-share figure depends on which year is projected.
> Re-run on a mid-cycle base."

A 916% spread across two data points is not a business with a stable cash-flow
trajectory; it is two observations that disagree. Discounting either one for ten
years and capitalising it in perpetuity produces a number whose precision is
entirely fictional.

### 4.4 What the model outputs, and why none of it is a target price

Both bases were run, for transparency:

| Base | FCFF | Value/share | vs ₹2,535 |
|---|---|---|---|
| Latest filed year | ₹14cr | ₹294 | −88% |
| Average of filed years | ₹3cr | ₹71 | −97% |

**Range: ₹71–₹294 per share from the same model, same WACC, same growth rate.**
The only thing that changes is which year is chosen as the starting point.

**These figures are not used in this report's conclusion.** They are presented to
show *why* the DCF is not decision-useful: a 4× spread from a single input choice
cannot inform an investment decision, and quoting either endpoint alone would
mislead.

Note also that the trailing FCFF of ₹14cr is inflated by a **capex of ₹0** in the
twelve-month window — the XBRL reports no capital expenditure for that period
despite management disclosing ₹2.89cr of capex in Q2 alone. Treating ₹14cr as
maintainable free cash flow would embed a zero-capex assumption that the
concall directly contradicts.

### 4.5 What the doubt is really about

Guided revenue growth is 25–35%. Guided *cash-flow* growth is not stated, and the
2023–26 record suggests the two have diverged: revenue has compounded while FCFF
went from negative to modestly positive. That divergence is the real question. It
is a question about working capital and capital intensity, and no discount rate
can answer it.

---

## 5. Market multiples

| Metric | Value | Source |
|---|---|---|
| Share price | ₹2,535 | quote feed |
| Shares outstanding | 1,00,04,200 | XBRL, 30 Sep 2026 |
| **Market cap** | **₹2,536cr** | price × shares, cross-checked against vendor |
| Trailing revenue (TTM) | ₹402cr | four quarters, XBRL |
| **P/S** | **6.31×** | |
| **Trailing P/E** | **58.98×** | |
| DCF equity value (average base) | ₹71cr | **not a valuation — see §4** |

At 6.3× revenue and ~59× earnings, the market is pricing in a substantial portion
of the guided growth. That is a demanding multiple for a machinery maker, and it
leaves little room for the margin step-up to arrive late.

**A note on market cap.** An earlier draft of this analysis stated ₹25,360cr —
a 10× error from reading ₹25.36 **billion** as if it were already crores. The
correct figure is **₹2,536cr**, confirmed three ways: ₹2,535 × 1,00,04,200 =
₹25,36,06,47,000; the vendor's own `marketCap` field agrees to within ₹100; and
6.31× on ₹402cr of revenue closes exactly. The 10× error was caught because a
₹25,360cr market cap implied 63× revenue, which is implausible on its face for
this business.

---

## 6. Risks and what would falsify this view

**Risks**

1. **Cash conversion.** Revenue is compounding but FCFF has swung from negative to
   modestly positive. Working capital consumed the growth in at least one year. If
   that continues, the reported profit growth does not become distributable cash.
2. **Zero-capex artefact.** The XBRL shows ₹0 capex in the TTM window while
   management reports ₹2.89cr in Q2 alone. Either the tag is missing or capex is
   being capitalised elsewhere; either way, reported FCFF overstates reality.
3. **Capacity timing.** The 20%+ margin depends on a plant commissioned by Q2 FY28.
   Slippage delays the margin step-up and leaves the ~59× multiple exposed.
4. **Weak beta.** R² of 0.085 means the regression explains 8.5% of the stock's
   variance. The cost of equity carries more uncertainty than any other single
   number here.
5. **Guidance deceleration is already signalled.** 35% for FY27, then 25–30%. The
   market may be capitalising the first number rather than the second.
6. **Order book vs pipeline.** ₹476cr contracted against ₹939cr in bids. Only the
   former is revenue.

**What would falsify the cautious reading**

- Two consecutive years of positive FCFF that grow with revenue, showing working
  capital has stabilised.
- Capex disclosed consistently in the XBRL, allowing a real FCFF base.
- The new capacity commissioned on schedule **with** the 20%+ margin delivered.
- A share price at a multiple that does not require the margin step-up to justify.

**What would confirm it**

- Further revenue growth with FCFF staying near zero or negative.
- Margin dilution as the lower-margin NEXA volume mix grows.
- Capacity commissioning slipping beyond Q2 FY28.

---

## 7. Conclusion

Macpower is a genuinely growing business with a disclosed, expanding order book and
credible management guidance. On the operating evidence, the story is real.

**It cannot be valued from the public filings, and this report does not value it.**
The WACC is usable — `estimated` at 13.79% via a disclosed immaterial-debt
approximation graded `low` materiality, moving WACC by only 3.12bp — but the free
cash flow base is not: −₹9cr to ₹14cr across two filed years, a 916% spread. Low
materiality of the *discount-rate* assumption does not rescue the *cash-flow*
assumption, and the report keeps the two separate. The DCF returns ₹71–₹294 per
share depending only on the base year, and neither endpoint is a target price.

The honest position is that the investment case rests on whether 25–35% revenue
growth converts into cash, and on whether the 20%+ margin arrives with the new
plant. At 6.3× revenue and ~59× earnings, the market has already paid for a
substantial part of that answer. That is a judgement about execution, not a
conclusion a discounted cash flow can deliver.

---

## Sources and method

**Data**

- Financial statements: NSE XBRL, **standalone** basis, 7 quarterly filings through
  Q2 FY27 (30 Sep 2026), read via `fetch_xbrl_periods(basis="standalone")`.
- Q2/H1 FY27 concall: NSE transcript filed 30 Oct 2026
  (`..._Q2H1FY27_Conference_Call_dated_27102026_Transcript.pdf`), 58,754 characters
  extracted. Verified as the Q2 call from its own text: *"Q2 & H1 FY27 Post
  Earnings Conference Call … results for the quarter and half ended on September
  30, 2026."*
- Market price, market cap, trailing P/E and P/S: quote feed (yfinance),
  cross-checked against price × shares from the XBRL.

**Valuation tooling**

- `equity-research` MCP: `statements_for`, `cost_of_capital`, `dcf`, all called with
  `basis="standalone"`.
- `dcf` returned `wacc_status = "estimated"`; the assumption is disclosed verbatim
  in §4.1 and its sensitivity is quantified in §4.2.
- **No valuation output marked invalid by the tool is used in §7.** The ₹71–₹294
  range appears only in §4.4, labelled as the reason the DCF is not decision-useful.

**Corrections applied to earlier drafts of this analysis**

1. **Market cap**: ₹25,360cr → **₹2,536cr** (10× units error).
2. **P/S and P/E**: 63× / 590× → **6.31× / 58.98×**.
3. **Concall quarter**: an earlier draft used the Q1 FY27 transcript while labelling
   it Q2 FY27, caused by a transcript-resolver bug that mapped a filing date to the
   quarter it was *filed* in rather than the quarter it *reports*. Fixed; this
   report cites only the verified Q2/H1 FY27 document.
4. **WACC status**: previously reported as `calculated`; corrected to `estimated`,
   because an approximated cost of debt is not a measured one.
5. **DCF framing**: previously presented a per-share figure as a valuation;
   corrected to present the range as evidence the DCF is unusable.
6. **Materiality separated from validity**: the report now reports
   `assumption_materiality: low` beside `wacc_status: estimated` rather than
   treating a small effect as a measurement. Low materiality is disclosed as "the
   approximation does not change the answer much", never as "the input was
   observed". The valuation spread is unassessed because the DCF fails its base-year
   gate, and the report says that rather than quoting a spread across a number that
   is not a valuation.

**Known gaps in this report**

- **Promoter identity is not verified.** A prior draft described Lakshmi Machine
  Works as parent. NSE's shareholding API returned no promoter names for this symbol
  and the claim could not be substantiated, so it has been **removed**. Promoter
  holding is not stated here rather than stated without support.
- **No third-party broker research was attached or consulted.** The guidance in §3
  is management's, from the concall, not a broker consensus.
- **Interest expense is absent from the XBRL**, so the true cost of debt is unknown.
- **Capex is reported as ₹0** in the TTM window despite disclosed Q2 capex of
  ₹2.89cr; FCFF is therefore overstated.
- **Only two filed full years** are available to build a base year from, which is
  the root cause of the unusable DCF.
