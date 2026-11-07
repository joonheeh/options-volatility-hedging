# Smile fit, hedge dynamics, and event concentration in ES options

**Completed v2 evaluation and forensic audit — 6 November 2026**

## Abstract

This study compares constrained SSVI and flat-by-strike volatility surfaces for European-style E-mini S&P 500 futures options, separating smile calibration from the assumed response of volatility to futures-price moves. All 775 planned quote batches were acquired and the analysis completed. SSVI reduced mean daily held-out price RMSE from 14.26 to 1.07 price points. However, the primary hedge comparison failed its frozen coverage gate because the +5% log-moneyness call target had only 19 valid windows and two in 2026 Q1. Descriptive matched-sample results show almost no variance difference between SSVI sticky-strike and own-option implied-volatility hedges. Sticky-log-moneyness produces substantially lower variance in the available sample, but that ranking reverses when the April 7–14, 2025 window is removed. A numerical delta and hedge-P&L audit reproduces this result without identifying a sign or ledger discrepancy. The evidence supports improved cross-sectional fit and strong sensitivity to hedge dynamics and event composition, not a robust claim of superior hedging.

## 1. Research question and preserved design

The original question is whether constrained SSVI improves hedging relative to flat volatility, and how results depend on sticky-strike versus sticky-log-moneyness assumptions. The v2 protocol additionally designated SSVI sticky-strike versus the held option's own implied volatility as its primary contrast. Flat remains a prominent secondary benchmark. This distinction is preserved rather than choosing a favorable benchmark after observing results.

There are 24 intended windows across six quarterly blocks, 2025 Q2 through 2026 Q3. One definition window was excluded before the evaluation; 23 windows and 138 daily observations were retained. Each primary hedge path spans five intervals between six observations. Five entry targets use k=log(K/F): -0.05, -0.025, 0, +0.025, +0.05; negative targets are puts and the others calls. Contracts and path dates are fixed. Flat means flat across strike within maturity; it is not a single constant volatility across all maturities.

The main scenario uses 15:45 New York decision quotes, futures execution 60 seconds later, fractional hedges and $2.50 per-side fees as implemented. Model comparisons use matched surviving paths within each target. The metric averages target-specific centered net-error sample variances equally, using n-1 denominators. Repeated scenarios and overlapping one-session paths are not independent observations. Pricing assumes 5% with rate sensitivities; the cash ledger uses zero financing. Quote/depth checks are a simulation assumption, not evidence of actual fills.

Coverage requires every target to have at least 20 of 24 intended windows and at least three per quarterly block. No rule was relaxed in this audit.

## 2. Completion, coverage, and data quality

The completed review ZIP reports acquisition and all five analysis variants complete. All 775 compact-export hashes and source-manifest entries match; all variant export hashes match their completion records. Recomputed primary variances agree with the saved statistics to CSV floating-point precision. Recorded ledger reconciliation is below 6e-12 dollars.

The first four targets retain 23 windows each. The +0.05 call retains 19, with only two in 2026 Q1. Thus the primary aggregate remains withheld. Four additional call paths were excluded for observable quote-quality failures:

| Window | Principal failing observation |
|---|---|
| 2025q4_w1 | October 10 decision spread: 52.17% of mid, versus 20% limit |
| 2026q1_w1 | January 12 delayed execution quote age: 118.38 seconds, versus 60-second limit |
| 2026q1_w2 | January 16 decision age: 171.20 seconds; January 20 decision spread: 33.33% |
| 2026q3_w3 | July 29 decision spread: 26.67% |

The fifth missing call window is the previously excluded 2026q2_w1 definition window. These are liquidity/quote-quality exclusions, not recorded primary calibration failures. Availability may be related to price and liquidity, so missing paths cannot be treated as random observations. Redownloading identical quotes does not fix the coverage gate.

## 3. Better price fit is not sufficient for better hedging

SSVI has lower held-out RMSE on all 138 dates. The unweighted average of daily RMSE is 1.07 points for SSVI and 14.26 for flat. Average daily inside-spread fractions are 23.97% and 1.13%. These are averages of daily measures, not pooled measures. The low absolute inside-spread fraction for SSVI remains a diagnostic concern despite its strong relative advantage.

Descriptive variance reductions below compare matched primary-scenario paths within target. Positive means lower variance for the named candidate; negative means worse. These do not substitute for the failed overall primary test.

| Target k | Windows | SSVI strike vs flat | SSVI strike vs own-IV | SSVI moneyness vs SSVI strike |
|---|---:|---:|---:|---:|
| -0.05 | 23 | 33.44% | 0.17% | 56.13% |
| -0.025 | 23 | 21.58% | 0.31% | 29.24% |
| 0 | 23 | 3.83% | 0.95% | 18.09% |
| +0.025 | 23 | -6.88% | -0.34% | 44.27% |
| +0.05 | 19 | -44.13% | -1.27% | 59.95% |

Smile fitting improves on flat for puts but not uniformly across targets. Sticky-strike SSVI and own-IV hedge variances differ by less than about 1.3% in each target. The data do not support a material incremental sticky-strike hedging benefit from surface fitting over using each option's implied volatility.

## 4. Delta audit: derivation and independent numerical check

Let B(F,K,tau,sigma,D) be the discounted Black futures-option price. Hold K, tau, D and the fitted surface parameters fixed during a futures bump. For k=log(K/F), dk/dF=-1/F.

- Sticky-strike freezes the held strike's volatility: delta_SS = B_F.
- Sticky-log-moneyness keeps the function sigma(k,tau) fixed while the held contract moves along it: delta_SLM = B_F - B_sigma * sigma_k / F.

The implemented correction is therefore -vega*sigma_k/F. For negative skew this increases delta: a call hedge becomes more positive and a put hedge less negative. This is a stipulated instantaneous surface-motion convention; it is not an estimated stochastic law for tomorrow's surface or proof that the market follows it. In this experiment the surface is recalibrated on each decision date.

Using saved primary surfaces and observations, the audit checked all **1,110 recorded SSVI deltas** (111 matched target-window cells, five hedge decisions, two SSVI conventions). A separate scalar Black formula based on the normal CDF via erf was evaluated at F±F*1e-5. Sticky-strike freezes sigma; sticky-log-moneyness reevaluates sigma(log(K/F),tau) at each bump.

| Check | Maximum absolute discrepancy |
|---|---:|
| Recorded versus recalculated analytical delta | 1.12e-16 |
| Analytical versus independent central finite difference | 1.04e-8 |
| Gross model-P&L difference versus incremental-delta attribution | 3.64e-12 dollars |
| Net model-P&L difference after cost differences | 2.28e-12 dollars |

These checks find no convention-sign, recorded-delta, or ledger discrepancy for the audited paths. They do not independently validate every raw quote, fitted-surface assumption or optimizer solution.

## 5. The apparent advantage is concentrated in one window

For diagnosis only, the equal-target available-sample variance reduction of sticky-log-moneyness versus sticky-strike is **39.91%**. It is not a publishable primary estimate under the frozen gate. Omitting 2025 Q2 reverses it to **-81.24%**. Omitting just **2025q2_w1, April 7–14**, reverses it to **-103.88%**: sticky-log-moneyness then has about 2.04 times sticky-strike's variance.

| Matched descriptive sample | Sticky-strike variance | Sticky-log-moneyness variance | Reduction |
|---|---:|---:|---:|
| All available primary paths | 811,238 | 487,510 | 39.91% |
| Excluding April 7–14 window | 220,281 | 449,106 | -103.88% |

Variances are dollars squared, averaged equally across targets. Omitting a window is an influence diagnostic, not a revised primary design. The influential window should remain in the reported sample; dropping it merely because it changes the ranking would be another form of selection.

### Direct P&L explanation

For the same held option, the option leg cancels between the two SSVI models. With futures multiplier 50 and fractional holdings h, the gross difference is exactly:

`P&L_SLM - P&L_SS = 50 * sum((h_SLM[t] - h_SS[t]) * (F[t+1] - F[t]))`.

Net differences additionally subtract the differences in futures spread and fee costs. The audit independently reconstructs this identity for all 111 matched target-window cells.

During the April 8–9 interval, saved execution midpoints rose **513.875 futures points**. Sticky-log-moneyness held an average **0.115116 additional futures contracts** across the five targets. This generated an average **+$2,957.76** gross P&L difference per target. On April 9–10, the -218.75-point move instead generated **-$987.81**. The five intervals together produced approximately **+$2,608.67** gross difference per target; net improvement was about **+$2,609.05** after cost differences.

The mean net hedge error across that window's five targets was approximately **-$3,691.03** under sticky-strike and **-$1,081.97** under sticky-log-moneyness. This is a large reduction in an unusually negative error, not a claim that the moneyness strategy earned positive profit. The next Q2 window had worse mean net error under moneyness (-$1,588.95 versus -$1,010.12), illustrating the opposite effect in another path.

The attribution is grounded in observed futures moves and holdings; no external news explanation is required or inferred here.

## 6. Bias, variance, and robustness

Across the available sample, equal-target mean net errors are -$224.17 for sticky-strike and -$47.44 for sticky-log-moneyness; equal-target MSEs are about 830,830 and 479,371 dollars squared. Excluding April 7–14 changes those means to -$59.79 and +$2.07, but MSEs become 217,391 and 436,278. A mean close to zero is therefore not sufficient evidence of good hedging: dispersion can still be much larger.

Write E_SLM=E_SS+X, where X is the net incremental hedge P&L. Then Var(E_SLM)-Var(E_SS)=Var(X)+2Cov(E_SS,X). Across the full sample, X adds variance but has sufficiently negative covariance with sticky-strike errors to reduce total variance. The influential April window is central to that sample relationship; it must not be interpreted as a stable structural covariance.

The earlier matched sensitivity review found:

- Stricter 15-second quote age leaves 92 target-window cells. Much of the result change is sample selection: primary outcomes restricted to those cells already have a similar ranking.
- Fixed-tick fitting weights and 0%/10% pricing rates change descriptive magnitudes without establishing a robust sticky-strike advantage over own-IV.
- Zero-delay execution passes coverage, but the frozen primary 60-second scenario does not. Switching to zero delay after seeing this would invalidate the declared primary interpretation.
- Only six quarterly blocks are present. The numerous scenario rows do not justify treating the sample as large or reporting conventional independent-row significance tests.

No confidence intervals or causal claim are supplied. The sample concentration and coverage failure are the leading limitations, not a technicality to remove.

## 7. Research conclusion

A defensible conclusion is:

> In this coverage-limited ES options sample, constrained SSVI materially improved cross-sectional option-price fit. Sticky-strike SSVI hedges were close to own-IV hedges and did not uniformly improve upon a flat-volatility benchmark across moneyness targets. Sticky-log-moneyness changed hedge outcomes substantially, but its apparent aggregate variance advantage was dominated by one April 2025 window and reversed when that window was excluded. These findings demonstrate the importance of dynamic smile assumptions and event composition; they do not establish general hedging superiority of SSVI.

This is a useful empirical result even though the intended primary aggregate is withheld. The contribution is the separation of fit quality, delta convention, quote feasibility and event concentration in a reproducible paired workflow.

## 8. Next experiment: prospective outline, not an authorized download job

Preserve this completed run as development/evaluation evidence. Do not alter its thresholds, replace failed windows, or silently redefine the primary sample.

Before spending more on a follow-up, write and freeze a separate protocol: explicitly distinguish price-fit and hedge-performance hypotheses; retain own-IV as a serious baseline; specify a feasible liquidity/target policy using only development information; choose dates independently of realized hedge performance; and declare how regime or extreme-move dependence will be reported. New held-out evaluation data are required for confirmatory claims. The present study's observed outcomes cannot become a fresh holdout by relabeling them.

For now, the useful next deliverable is a polished research manuscript and reproducibility archive, not another Cloud Shell acquisition cycle. This package supplies a draft manuscript, the audit script and exact numerical evidence. No additional user action or data expenditure was needed.

## Project Recovery Brief

- **Verified status:** all 775 batches and five analysis variants complete; 702→771→775 recovery history preserved; primary aggregate withheld for coverage. Q2 delta and P&L attribution audit complete.
- **Technical decisions:** fixed sample/targets, paired models, 60-second primary execution, equal-target centered variance, original quote filters and gate preserved. No production source edits in this audit.
- **Environment:** Cloud Shell `/home/joonheehan06/.venv/bin/python`; Databento 0.83.0, DBN 0.65.0, pandas 3.0.5, NumPy 2.5.2, SciPy 1.18.1. Audit itself needs Python, NumPy, pandas, SciPy and the completed ZIP; it makes no API calls.
- **Budget:** reserved/completed estimate $45.880735862978, including uncertain attempts; not an independently verified provider invoice. No new spending.
- **Unresolved:** primary call coverage, event concentration, absolute pricing residuals, execution realism, financing/margin assumptions and external validation. No detected delta/P&L inconsistency in the audited paths.
- **Precise next step:** use this draft and evidence bundle to prepare the final research presentation/manuscript. Any future confirmatory acquisition needs a separately frozen prospective protocol, not another recovery patch.
