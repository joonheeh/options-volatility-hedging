# Options-volatility hedging: evaluation v2 design

8 October 2026 · Design and metadata preflight; new acquisition/replay not yet implemented.

## Decision and budget

Continue the existing model comparison with a new historical sample whose hedge outcomes have not been examined in this project. Treat all 2024 data already analyzed as development evidence. Keep its unsuccessful primary evaluation on record.

Budget interpretation: **$100 maximum new data value, including the reported $68 remaining credit**. That implies at most approximately $32 additional cash if the credit applies in full; actual credit eligibility, expiry, taxes and billing must be checked in the account. This is a conservative interpretation of “100 total,” not permission to spend $168. Aim to stay within $68. Reserve $20 of the $100 for failed requests, retries and estimate uncertainty, leaving at most $80 of planned successful requests. The cap applies across discovery and quotes together, including uncertain interrupted attempts. No data has been purchased for this design.

The old completed quote estimates were about $20.57 for 54 dates; discovery plus its reserve was about $6.02. Doubling dates and scaling the maximum daily calibration inventory from 126 to 196 options gives roughly $64 for quotes plus $12 for discovery, or **$76 before new reserves**. This is only a planning calculation: event rates, selected strikes, fixed inventories and market activity change the price. It does not establish affordability or coverage. Exact selected-contract estimates control.

## Questions and success criteria

Preserve the established primary comparison: **SSVI sticky-strike versus contract-specific implied volatility (`own_iv`)**, using five-session net residual P&L variance. Do not change to the easier flat baseline because the already-observed sample favored it.

Report the original research question prominently as a planned secondary comparison: SSVI sticky-strike versus fitted flat volatility. Also compare sticky-log-moneyness with sticky-strike on the same contracts. Keep all four models in every comparison cohort. Report net MSE, gross MSE, mean residual, costs, turnover and fit quality alongside variance. A lower variance with a worse mean or MSE must be visible.

This is a small pre-specified replication, not a powered test of a 2% improvement. Eighteen windows and six calendar blocks cannot establish general superiority. Do not manufacture a power calculation from the large number of repeated scenario rows. No p-value or formal significance threshold is designated; show paired effect sizes, target/block results and leave-one-window/block-out influence.

## Sample selected by calendar

Use the six most recent fully completed calendar quarters as of October 8, 2026: 2025 Q2 through 2026 Q3. In each quarter, begin on the first Monday on or after the fifth day of its first month and take 18 regular afternoon observation dates. Exclude Good Friday 2025 and MLK Day 2026. Exact dates and disjoint windows are recorded in `manifest.json`.

| Block | Observation dates, inclusive | Intended future | Windows |
| --- | --- | --- | ---: |
| 2025 Q2 | April 7–May 1; omit April 18 | ESM5 | 3 |
| 2025 Q3 | July 7–30 | ESU5 | 3 |
| 2025 Q4 | October 6–29 | ESZ5 | 3 |
| 2026 Q1 | January 5–29; omit January 19 | ESH6 | 3 |
| 2026 Q2 | April 6–29 | ESM6 | 3 |
| 2026 Q3 | July 6–29 | ESU6 | 3 |

Within each block, use observation positions 0–5, 6–11 and 12–17: six observations and five holding intervals per window. Holiday gaps are included in elapsed time; no path crosses blocks or windows. This gives 18 windows, 90 intended target paths and 108 daily observations. These are historical holdouts relative to this analysis, not genuinely future data. The dates do not imply comprehensive regime coverage. Confirm that you have not analyzed these option outcomes elsewhere before treating them as unseen.

CME's holiday notices corroborate the named excluded holidays. A release check must still verify each selected afternoon's equity-index trading hours, dataset conditions and intended underlying. Metadata availability alone is not an exchange-session calendar. If this reveals a calendar specification error, issue a dated correction before acquiring option outcomes. Do not silently substitute dates after quote failures or poor results.

## Universe: keep held contracts inside a stable calibration design

1. At 15:30 New York on each window's entry date, use only as-of definitions and a valid futures anchor. Verify European Friday/EOM EW-family options, intended underlying, $50 multiplier, USD, exchange and no combination legs. Numeric IDs are scoped by block and checked against full contract terms every day.
2. Select three distinct expiries with the existing targets 30, 14 and 45 calendar days. The primary expiry uses the existing 21–45-day range; other expiries use 7–60 days. Ties go to the earlier expiry. Additionally require at least seven calendar days remaining at the window's final observation. If no qualifying triplet exists, record the failed window; do not select a different product.
3. **Lock those three expiries for all six observations.** This prevents the daily maturity reselection that could leave a held option outside the calibration maturity interval. Verify definitions daily; never roll the held option during the path.
4. For each locked expiry, select paired call/put strikes nearest 31 evenly spaced log-moneyness points from −0.08 to +0.08, relative to the entry-date 15:30 future. Use only strikes within ±0.09, resolving ties to the lower strike. Require at least 25 distinct selected strikes per expiry. **Lock this strike inventory for the window.** This supplies more coverage margin than the old 21-point ±0.06 grid, without acquiring the whole parent universe.
5. Select five entry contracts on the primary expiry nearest log-moneyness −0.05, −0.025, 0, +0.025, +0.05 using that same 15:30 anchor and definitions. Negative targets use puts; zero and positive targets use calls. Require absolute target error ≤0.005 and distinct contracts, resolving ties to the lower strike. Add each target strike's call/put pair to the primary-expiry quote/calibration inventory if absent. Maximum inventory: 196 option IDs per day. This definition-based choice is made before 15:45 quote-quality filtering; a failed contract is not replaced by another strike.
6. At 15:45, retain the existing option validity, ≤60-second older-side age, ≤20% relative spread, Black bounds, OTM calibration and minimum 15 valid strikes per expiry. Assign every-fifth-strike holdouts from the fixed inventory before quote filtering; retain the existing held-out coverage checks, fit family, weighting and optimizer. Daily calibration still occurs; only the inventory is locked. Both sides are fetched so the OTM right may change.
7. Continue to forbid strike and maturity extrapolation. Each held contract must remain in the valid surface domain on every decision date. Wider acquisition does not guarantee valid tail quotes. Do not lower the 15-strike requirement or extrapolate to repair coverage.

Changing entry selection from a valid-quote search at 15:45 to a predetermined 15:30 contract is deliberate and must be labeled. Actual entry log-moneyness and all deviations from target will be reported. The contract can appear in the full calibration fit, as before; cross-sectional held-out fit statistics are a separate diagnostic, not an out-of-time forecasting test.

## Quotes and execution: bounded waiting with unchanged freshness limits

Acquire 15:20–16:00 local MBP-1 data, retaining complete-event state construction and as-of receive-time semantics. Use full UTC days for definition queries, but only definitions received by the relevant selection cutoff may influence a decision. The 40-minute quote and 24-hour definition intervals also avoid documented cost-estimation granularity problems.

Decisions and calibrations remain at exactly 15:45; a missing/invalid decision state causes exclusion. The primary hedge order becomes eligible at 15:46. At that time, use a valid completed futures state if available; otherwise wait causally for the **first** completed futures state satisfying the unchanged ≤1-second older-side age and positive displayed-size/state-validity rules, until 15:46:05 inclusive. The scheduling rule examines futures data only, not option prices, model P&L or future returns. If none qualifies, exclude the affected path.

Use this same execution timestamp for all targets and models on that date. At option entry/exit, mark executable option bid/ask from the last completed state at or before that timestamp; apply the same option filters without waiting for a better option quote. Check required sizes across every model, fee and rounding scenario; a size failure excludes that target path jointly rather than searching later. Intermediate rehedges trade futures only. Apply the same bounded waiting to 0- and 5-minute delay sensitivities and record actual waits. A strict fixed-clock comparison uses the common surviving cohort.

This causal wait rule addresses isolated stale snapshots without pretending an old quote is fresh. It changes execution timing and requires event-resolution reconstruction; the old minute-grid compact files cannot validate it. Implementation must test exact-deadline events, incomplete events, causal ordering, unknown ages, and consistent timestamps across models. It cannot be delivered merely by calling the old minute-grid replay unchanged.

Keep fractional futures primary, nearest-integer futures sensitivity, fees $0/$2.50/$5, 5% pricing discount, zero cash financing and the existing signed short-option ledger. Retain option age 15 seconds, fixed-tick weighting and pricing rates 0%/10% as secondary sensitivities. Credit the spread only once through executable prices. Quote availability is not proof of a fill.

## Coverage and endpoint

For target j, let W_j contain windows for which the same selected option and full path are valid for **all four models**. Do not require other targets to survive to retain that target's matched path. This prevents a single wing failure from discarding four useful matched observations.

Release the primary estimate only if every target has at least **15 of 18** windows and at least **2 of 3 in each of the six blocks**. If any target misses either threshold, primary status is insufficient coverage. These are completeness requirements, not a statistical-power guarantee. Show the entire 18×5 coverage matrix and exclusion causes.

For model m and target j, calculate sample-centered variance s²(m,j) of net residual P&L over W_j with divisor |W_j|−1. Define V(m) = (1/5) Σ_j s²(m,j). The primary contrast is V(SSVI strike) − V(own-IV), and fractional reduction is 1 − V(SSVI strike)/V(own-IV), undefined when the denominator is zero. Each target has exactly the same windows for all models; target cohorts may differ from one another. Report that calendar-composition limitation explicitly. Also show the all-five-target complete-window subset as a sensitivity, with its own counts and no substitution for a failed primary gate.

Compute secondary MSE/mean/cost measures equally within each target and then across targets. For configuration comparisons use the intersection of eligible window–target–contract identities. One-session paths can use adjacent observations within each fixed window with that window's held contracts; their shrinking maturity/changed moneyness must be labeled. They are secondary and not independent of the five-session sample. Do not add fresh overlapping five-session windows to the primary or stop acquisition when an effect looks favorable.

## Spend and release sequence

1. **Now:** run the supplied metadata-only preflight. It estimates 108 full-day definition queries, 108 explicit-future quote queries and 108 broad EW-family option envelopes. It checks provider dataset conditions and records sizes/versions. No quotes, definitions, balance or billing data are downloaded. Metadata access is documented as free.
2. Review discovery costs, available dates, query sizes and calendar/contract checks. A broad option-parent estimate is a screening envelope, not the selected 196-ID price; never download it by default. The preflight intentionally leaves `acquisition_ready=false`.
3. Implement and offline-test v2 selection, locked inventories, event-time execution and strict target-wise scoring in a new module. Test on synthetic fixtures and already-observed development data where available. Existing compact data cannot test wider missing strikes or event-time waits. Freeze source hashes and the corrected release manifest before new option acquisition.
4. Acquire definitions/futures discovery only if its fresh total estimate is at most $14 and the budget ledger passes. Use results solely for as-of mechanical selection, data quality and exact request planning; do not use future returns to alter the dates. Estimate exact selected-option requests before purchase. Require discovery spent/reserved + all remaining planned requests ≤$80, leaving $20 to the hard cap. If unaffordable, stop before options and revise the design prospectively; do not silently remove expensive dates.
5. Acquire exactly the planned IDs and times, checking current estimates before each request. Retain all uncertain-attempt reserves until reconciled, reuse verified local files/receipts and avoid duplicate paid requests. Halt before a request could exceed $100. Estimates are not a guaranteed billing ceiling: reconcile provider usage and use account spending controls where available. Do not spend extra to replace windows that fail coverage.
6. Retain full compact as-of definitions, selection anchors, per-window inventory, event-resolution execution checkpoints, minimum diagnostic event strips, hashes, receipts and exclusion evidence. Process one raw request at a time; delete raw bytes only after verified durable compact output. Use provider billable size for a disk check with decoding headroom, not as a claim about peak disk usage.
7. Audit and lock inputs, selection inventories and quote-quality rules before outcome reporting. Apply the frozen calibration/domain/delta failure rules deterministically, then run all fixed comparisons and report both failures and successes. If the gate fails, the study remains inconclusive; more money does not retroactively change its specification.

## Deliverables and precise next action

The companion ZIP contains `evaluation_v2_design/manifest.json`, its checksum, this protocol, a tested **metadata-only** preflight and Cloud Shell instructions. It intentionally contains no v2 paid downloader or claim that v2 replay is already implemented. The old project is untouched.

Run the preflight with your existing private Databento key in Cloud Shell and return `evaluation_v2_preflight_review.zip`. The live estimates are the next required input. Do not send the API key and do not run the old downloader on these new dates. After the estimates arrive, the next engineering step is the bounded v2 acquisition/replay implementation described above; no additional approval is needed merely to design/test within the authorized scope.

## Official references checked for this design

- Databento historical API, metadata pricing and estimate granularity: https://databento.com/docs/api-reference-historical/metadata/metadata-get-cost
- Databento metadata access and usage billing: https://databento.com/docs/api-reference-historical/basics/rate-limits
- CME holiday calendar (product-specific release check still required): https://www.cmegroup.com/trading-hours.html
- CME Good Friday 2025 notice: https://www.cmegroup.com/tools-information/holiday-calendar/files/2025/2025-good-friday-clearing-advisory.pdf

Local evidence: the preserved v1 protocol, `rolling_universe.py`, `rolling_analysis.py`, MBP state constructor, completed evaluation input audit and `Options_Evaluation_Results_2026-10-08.md`. No new hedge outcomes were consulted when selecting this sample.
