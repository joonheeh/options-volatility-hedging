# Options volatility hedging: completed evaluation review

6 November 2026. Based on `evaluation_v22_options_review 8.zip`. This review is offline; no API calls, additional purchases, source modifications or evaluation-rule changes were made.

## Main finding

Constrained SSVI fits held-out option prices substantially better than the flat-by-strike baseline. That improvement does not translate into a clear improvement over own-contract implied-volatility hedging under sticky-strike. The apparent advantage of sticky-log-moneyness is highly dependent on the 2025 Q2 block. The prespecified primary aggregate comparison remains withheld because +5% call coverage fails the frozen gate.

These are descriptive findings from this sample, not a definitive statement that any hedge model is superior in general.

## Verified completion and numerical checks

All 775 option batches are processed; all export hashes match their receipts. Source-manifest hashes and exported-output hashes for all five analysis variants match. The runner reports acquisition and analysis complete. Futures evidence covers 138 dates in 23 retained six-observation windows, from 24 intended windows across six quarterly blocks.

The primary results file contains 48,744 scenario/model/path rows, not 48,744 independent observations. It includes repeated execution assumptions and overlapping one-session paths. Maximum recorded hedge-ledger reconciliation error is approximately 5.46e-12. Recomputing the primary coverage and sample variances from exported outcomes reproduces the saved result; maximum variance discrepancy is 4.66e-10, consistent with CSV rounding.

This is an output/logic review, not an independent reproduction of every optimizer fit or raw market event. Hash agreement verifies consistency with recorded artifacts, not economic validity of all assumptions.

## Frozen methodology refresher

Targets are log-moneyness k = log(K/F) of -0.05, -0.025, 0, +0.025 and +0.05, selected at entry and held as fixed contracts. Negative targets are puts; zero and positive targets are calls. The main path contains five holding intervals and six daily observations. All four hedge models are compared on matched surviving paths for each target: flat volatility by strike (with maturity structure), SSVI sticky-strike, SSVI sticky-log-moneyness, and the held option's own implied volatility.

The primary execution scenario uses a 60-second delay, fractional futures hedges and $2.50 per-side fees as implemented in the ledger. The primary score is equal-target-weighted, centered sample variance of net hedge error, with n-1 denominators. Prices, executable spreads, displayed-size checks and frozen contract identities matter; a better volatility fit alone does not guarantee a better hedge. Quote availability is not proof that a real order would fill.

The preregistered-in-code coverage gate requires each target to have at least 20 of 24 intended windows and at least three windows in every quarterly block. No threshold was relaxed for this review. The v2 primary model contrast is SSVI sticky-strike versus own-IV; the original flat-volatility research comparison remains a prominent secondary contrast.

## Why primary coverage failed

The first four targets each retain 23 windows and pass. The +0.05 call target retains 19 and has only two in 2026 Q1, failing both requirements. One definition-excluded window, 2026q2_w1, affects all targets. Four additional call paths fail quote-quality rules:

| Window | Evidence causing exclusion in the primary scenario |
|---|---|
| 2025q4_w1 | October 10 decision quote has 52.17% relative spread, exceeding 20%. An October 7 delayed quote is also stale, but the full-path exclusion is already triggered by the decision observation. |
| 2026q1_w1 | January 12 option execution quote at 20:46 UTC has side age 118.38 seconds, exceeding 60 seconds. |
| 2026q1_w2 | January 16 decision quote age is 171.20 seconds; January 20 decision spread is 33.33%. |
| 2026q3_w3 | July 29 decision spread is 26.67%. |

These quoted observations have valid book states and pass the implemented Black-bound check; they fail age or spread filters. There are no recorded primary calibration failures. Removing these paths selectively changes the sample: availability is connected to option liquidity and price. Do not impute successful execution or purchase replacement windows solely to make the gate pass.

## Price fit versus hedge performance

Across 138 dates, SSVI has lower held-out price RMSE than flat on every date. The unweighted average of daily held-out RMSE is 1.07 option price points for SSVI versus 14.26 for flat. This is a mean of daily RMSEs, not a pooled RMSE. Mean daily held-out inside-spread fractions are 23.97% and 1.13%, respectively. SSVI's relative fit advantage is strong, but most held-out predictions still lie outside quoted spreads; that warrants diagnostics rather than declaring pricing accuracy solved.

The following table uses matched primary-scenario paths separately for each target. Positive values mean lower centered net-error variance for the candidate; negative values mean higher variance. These are descriptive target-level comparisons, not substitutes for the failed aggregate primary test.

| Target k | Windows | SSVI strike vs flat | SSVI strike vs own-IV | SSVI moneyness vs SSVI strike |
|---|---:|---:|---:|---:|
| -0.05 | 23 | 33.44% | 0.17% | 56.13% |
| -0.025 | 23 | 21.58% | 0.31% | 29.24% |
| 0 | 23 | 3.83% | 0.95% | 18.09% |
| +0.025 | 23 | -6.88% | -0.34% | 44.27% |
| +0.05 | 19 | -44.13% | -1.27% | 59.95% |

SSVI sticky-strike helps relative to flat on the put targets and slightly at the money, but worsens the call-target sample variances. Relative to own-IV, its variance differences are small at every target. This separates the value of accounting for strike-dependent volatility from any incremental value of fitting the constrained surface.

## Exploratory aggregate and robustness diagnostics

The production primary aggregate remains null. For diagnosis only, recomputing equal-target contrasts on available matched paths gives approximately 4.68% lower variance for SSVI strike versus flat, 0.018% higher variance versus own-IV, and 39.91% lower variance for SSVI moneyness versus SSVI strike. These post-run descriptive calculations do not pass or replace the primary gate.

The moneyness advantage reverses when 2025 Q2 is omitted: its variance becomes 81.24% higher than sticky-strike. Omitting other quarterly blocks leaves reductions of roughly 40–50%. This identifies concentration in the Q2 block; it does not establish which particular event or mechanism caused the effect. The strike-versus-flat reduction ranges from 1.48% to 25.48% across block omissions; its magnitude is also unstable. Strike versus own-IV remains near zero, between about -0.11% and +0.08% reduction.

Matched-sample sensitivity results, in percent variance reduction:

| Variant | Matched target-window cells | Strike vs flat | Strike vs own-IV | Moneyness vs strike |
|---|---:|---:|---:|---:|
| Primary | 111 | 4.68 | -0.02 | 39.91 |
| Age <=15 seconds | 92 | -4.30 | 0.07 | 50.23 |
| Fixed tick weighting | 111 | 3.10 | 0.03 | 39.75 |
| Pricing rate 0% | 111 | 4.74 | 0.31 | 39.29 |
| Pricing rate 10% | 111 | 4.62 | -0.34 | 40.51 |

The stricter age result changes sample composition. Primary results restricted to those same 92 cells already show -3.98%, +0.06%, and +50.29%, respectively. Thus much of the difference from the full primary sample is selection, not altered fitting on identical paths.

Zero-delay execution passes coverage, whereas 60- and 300-second execution do not. At zero delay the descriptive strike-versus-flat and moneyness-versus-strike reductions are 4.34% and 43.08%. Zero delay is a sensitivity, not a justification to switch the primary execution assumption after observing results. Scenario comparisons with different surviving samples must not be interpreted as pure delay effects.

## Interpretation and next work

The supported conclusion is narrower than 'SSVI improves hedging': SSVI improves cross-strike price fit in this dataset; sticky-strike hedge improvement over flat varies by target and is negligible versus own-IV; sticky-log-moneyness produces a large but block-sensitive descriptive change. Better fit cannot be claimed to cause better hedge performance.

Do not expand the sample or weaken filters now merely to rescue significance or coverage. First preserve this completed evaluation as a coverage-limited study. The most useful next offline work is a window-level attribution of the 2025 Q2 influence, combined with reviewing the sticky-log-moneyness delta formula, hedge traces and systematic bias. Then draft the research note with the failed primary gate prominent. Any new experiment should have its own prospectively frozen design and genuinely new evaluation data.

## Concise Project Recovery Brief

- Status: acquisition and five analysis variants complete; primary statistical coverage insufficient. No further Cloud Shell commands or purchases needed for this review.
- Decisions preserved: 775 batches; 23 retained windows; fixed targets and dates; paired models; 60-second primary execution; unchanged quality and coverage gates; no post-result model/threshold selection.
- Environment: user's working interpreter /home/joonheehan06/.venv/bin/python; Databento 0.83.0, DBN 0.65.0, pandas 3.0.5, NumPy 2.5.2, SciPy 1.18.1. Use explicit interpreter for future local runs.
- Budget: $45.880735862978 reserved/completed estimate, including uncertain interrupted attempts; not a verified provider invoice.
- Unresolved issues: +5% call liquidity exclusions; Q2 influence; low absolute inside-spread fit fraction; six-block uncertainty; simulated execution and fractional contracts; pricing-rate/cash-financing assumptions; no independent full raw-event replay in this review.
- Precise next step: offline Q2 window attribution and sticky-log-moneyness hedge-trace audit, using existing saved outputs. Preserve the completed ZIP and do not rerun acquisition.
