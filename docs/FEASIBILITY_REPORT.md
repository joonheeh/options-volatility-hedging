# Does better volatility-surface fit improve hedging?

Research design and feasibility report for Joonhee Han  
Prepared 28 September 2026. Status: proposed protocol; no empirical results and no data purchases.

## Recommendation

Proceed, subject to a small historical-quote audit. Study **European-style options on E-mini S&P 500 futures, hedged with the exact futures contract specified by each option**. Compare a flat implied-volatility curve across strikes with a constrained SSVI smile, while separately changing the assumed response of that smile to a futures-price move. Start with daily hedging, moderate maturities, and positions closed before expiry.

This is an independent options research project. Your earlier ES work helps with timestamps, quotes, and execution accounting, but its five-day dataset cannot establish options-hedging performance. Your pro-rata research supplies neither the model nor the hypothesis here.

The main uncertainty is data quality and cost, not whether the mathematics is tractable. The final study is feasible in roughly 60–90 focused hours over 8–12 weeks if usable data are obtained early. That is a planning assumption, not a time guarantee.

## 1. Refine the question

Use this question:

> For liquid European ES options with moderate remaining maturity, does a constrained smile fit reduce subsequent five-trading-day replication loss relative to a flat-volatility baseline, when both use the same hedge schedule and cost assumptions? How much does the answer depend on the assumed response of implied volatility to changes in the futures price?

An option's **implied volatility** is the volatility input that makes a chosen pricing formula reproduce its observed price. A **smile** describes how that input varies across strikes for one expiration; a **surface** also varies expiration. Neither is automatically a forecast of realized volatility.

A **delta** is an option-price sensitivity to the hedge instrument. It depends on what else is held fixed. Holding an option's implied volatility fixed and letting that volatility change along a fitted smile give different deltas, even with exactly the same current prices.

There are therefore three different objects:

1. A description of today's prices.
2. An assumption or estimate of how those prices respond to market changes.
3. A trading rule that implements the resulting hedge with delay and costs.

Our modest extension is a controlled empirical comparison that separates these objects, using matched contracts and auditable execution accounting. This is not a claim of methodological novelty. Better pricing versus better hedging is already an established research question.

The main comparison holds the volatility-movement convention fixed. A second comparison holds the fitted surface fixed. A plot relating fit improvement to hedge improvement is descriptive: liquidity, maturity, and market conditions can affect both. Two models on one market cannot establish a universal or causal relationship between fit and hedge quality.

## 2. Primary literature inspected and what it supports

Access is stated explicitly. Full-paper inspection below means relevant sections were inspected, not that every proof was independently verified. Bibliographic links appear in the source register.

| Primary source | Material inspected | Established result or contribution | Consequence for this project |
|---|---|---|---|
| Black (1976), *The Pricing of Commodity Contracts* [1] | Publisher abstract and bibliographic record | Develops futures-based option valuation under specified assumptions. | Use a futures-based pricing formula; distinguish futures gains from buying an asset outright. |
| Dumas, Fleming and Whaley (1998), *Implied Volatility Functions: Empirical Tests* [2] | Publisher abstract; attempted working-paper PDF was inaccessible | In their 1988–1993 S&P 500 option sample, a deterministic volatility-function model did not outperform an ad hoc implied-volatility smoothing approach in prediction and hedging. | Strong motivation, not evidence about our modern ES sample. Accurate cross-sectional calibration is insufficient. |
| Hagan, Kumar, Lesniewski and Woodward (2002), *Managing Smile Risk* [3] | Paper PDF, especially section 2's smile-movement discussion and delta correction | Demonstrates how an inappropriate smile response can undermine local-volatility hedges; develops SABR. | Specify the volatility response explicitly. Its market-dynamics discussion should not be treated as a universal empirical law for ES. |
| Gatheral and Jacquier (2014), *Arbitrage-Free SVI Volatility Surfaces* [4] | Author preprint, sections 2–4, particularly SSVI and its sufficient conditions | Gives conditions preventing static butterfly and calendar arbitrage in SVI-related surfaces. | Choose constrained SSVI, rather than an unrestricted polynomial that may imply impossible option prices. |
| Boyle and Emanuel (1980), *Discretely Adjusted Option Hedges* [5] | Publisher abstract retrieved through search; full paper unavailable in this audit | Studies the distribution of hedged returns with discrete rebalancing. | Discrete hedge errors are an object to measure, not automatically evidence of a coding error. |
| Leland (1985), *Option Pricing and Replication with Transactions Costs* [6] | Publisher abstract and references | Studies the interaction of trading costs and rebalancing frequency, including a modified replication rule. | More frequent hedging is not automatically preferable after costs. Do not apply its asymptotic conclusions outside their assumptions. |
| Hull and White (2017), *Optimal Delta Hedging for Options* [7] | Publisher/search-accessible abstract and extracts; author PDF and repository fetches were unsuccessful | Their minimum-variance hedge incorporates the relationship between underlying-price moves and implied-volatility moves. | A fitted pricing delta need not minimize real-world hedge variance. An empirical correction is a later extension, not a prerequisite. |

The conceptual distinction is between the **risk-neutral distribution**, used to price discounted claims consistently, and the **real-world distribution**, under which historical hedge losses occur. A surface constrains risk-neutral marginal distributions; it does not uniquely identify real-world transitions or volatility/return covariances.

For centered, financing-adjusted one-period changes, minimizing conditional hedge variance gives

\[
h_t^{\mathrm{MV}}=\frac{\operatorname{Cov}_t(\Delta V,\Delta F)}{\operatorname{Var}_t(\Delta F)}.
\]

This follows by differentiating \(\operatorname{Var}_t(\Delta V-h\Delta F)\). Minimizing uncentered mean squared loss instead gives a ratio of second moments; they coincide only under suitable mean assumptions. With a first-order expansion, the variance hedge is approximately

\[
h_t^{\mathrm{MV}}\approx V_F+V_\sigma\frac{\operatorname{Cov}_t(\Delta\sigma,\Delta F)}{\operatorname{Var}_t(\Delta F)}.
\]

This derivation explains why an accurate price fit alone cannot settle the question. It does not assume that the local approximation is exact for overnight moves or jumps.

## 3. Underlying and contract universe

| Universe | Exercise and settlement | Dividends and hedge instrument | Data and experimental consequences |
|---|---|---|---|
| **European ES weekly/EOM options — recommended** | Selected weekly/EOM families are European. Exercise creates a position in the specified ES future; the fixing that determines exercise is distinct from daily futures settlement. Exclude American quarterly/serial families. [8] | Hedge the exact deliverable future. Dividends affect its market price but there is no stock-dividend payment in the hedge ledger. | CME data or Databento; requires point-in-time option-to-future mapping and a quote-quality pilot. Avoids a spot/futures hedge mismatch. |
| **SPXW — fallback** | European and cash settled, with PM settlement; standard SPX AM settlement is different. Multiplier $100. [9] | The index itself cannot be bought. ES introduces basis risk: futures and cash index do not move identically. SPY introduces tracking, dividend, and share-financing issues. | Several OPRA providers. Attractive surface coverage, but index observations and a tradeable hedge require separate verification. Never treat an index print as an executable price. |
| **SPY options** | ETF options are generally American and physically deliver shares; verify ordinary SPY contract specifications before use. [10] | SPY shares provide a direct hedge, but discrete distributions and possible early exercise matter. | Broad OPRA coverage. A European Black–Scholes fit can contain early-exercise error; closing early does not remove that error from observed option prices. Requires an American pricing model or a carefully justified restricted universe. |
| **Single-stock options** | Generally American and physically settled. [10] | Direct share hedge; dividends, borrow, earnings jumps, and corporate actions add complications. | Interesting later extension; too many additional explanations for a first model comparison. |

**Proposed ES selection.** Use European weekly and EOM families identified from reference data, not ticker heuristics alone. Calibrate expirations with 14–60 calendar days remaining, grouped by their exact underlying future. Initially use expirations near 21–45 days and evaluate one expiry closest to 30 days. Drop a date if no eligible expiry exists; never substitute an American option.

Across quarterly boundaries, different options may deliver different futures. Do not combine those into one surface as though they shared an identical underlying. Fit each group separately. Within a five-day hedge path keep the same option and same deliverable future. There is no continuous-futures roll or back-adjustment inside a path.

Prefer near-the-money options and moderately out-of-the-money puts/calls. **Moneyness** compares strike with the current underlying price; use \(k=\log(K/F)\). Deep wings and near-expiry contracts are poor first tests because small quote errors and abrupt delta changes can dominate.

## 4. Historical data audit

This is a **documentation-level audit as of 28 September 2026**, not a sample-file quality certification. No authenticated downloads, paid requests, subscriptions, or purchases were made. Provider advertisements establish offered capabilities, not complete coverage of our requested contracts.

| Provider/access route | Verified from inspected primary documentation | Unresolved before acquisition | Decision |
|---|---|---|---|
| **Databento, GLBX.MDP3** [11–13] | Documentation demonstrates historical futures/options joins, BBO-1m data, timestamped definitions, and cost estimation using `metadata.get_cost`. | Exact European option roots and date coverage; reference-field completeness; quote-age reconstruction; request cost; exchange/license charges; relevant data incidents. | First route to investigate given your previous workflow. Estimate exact requests before buying. No dollar total is verified here. |
| **CME DataMine** [14] | Exchange historical futures/options datasets and a licensing/order process are documented. | Exact top-of-book schema, available timestamps, definition history, delivery format, and a quote for this scope. Settlement-only data are insufficient. | Alternative source for ES and official settlement data. Price unknown. |
| **Cboe DataShop** [15] | EOD product provides 15:45 ET and closing NBBO snapshots with sizes, from January 2012; excludes futures options. Stock/ETF underlying quotes are included, index values are not included by default. | Exact SPXW coverage, snapshot age, requested interval price, and separate index/hedge feed. | SPX/SPY route only. The page lists CGI license fees starting at **$1,000/month**, but this is not the price of an options extract or proof that this license is the cheapest suitable index-data route. |
| **ThetaData** [16] | Retail options page lists Value **$40/month**, Standard **$80/month**, Pro **$160/month**; respectively 4/8/12 years advertised. Standard explicitly lists tick data and every OPRA NBBO quote. | Endpoint entitlements, actual SPXW history, separate index or stock subscription, quote-condition handling, and permitted publication of derived results. | Potential SPX alternative. These are displayed plan prices on the audit date, not a complete project quote or a guarantee of coverage. |
| **OptionMetrics IvyDB US / Intraday** [17–18] | Daily US equity/index/ETF options from January 1996; bid/ask, volume, open interest and underlying prices. Intraday product advertises snapshots from January 2018. | University subscription, your access during leave, exact quote synchronization, intraday entitlement, export and publication terms. | Check institutional access before spending. **Princeton access and your eligibility have not been verified.** Daily data alone support a narrower experiment. |
| **New York Fed SOFR** [19] | Official historical reference-rate data are available. | None about its existence; historical publication timing must be respected. It is not an OIS term curve or your actual brokerage financing rate. | Use as a transparent short-rate proxy, with financing sensitivities. |

Do not infer a usable historical chain from a free website showing today's options. Trade bars, last trades, vendor Greeks alone, or theoretical settlement prices do not substitute for synchronized bid/ask data. Compute your own IVs and deltas; vendor analytics are a cross-check.

### Required fields

| Data | Required contents and purpose |
|---|---|
| Option definitions | Instrument ID, raw symbol, strike and price scaling, put/call, expiration timestamp/timezone, last trade time, exercise style, multiplier, premium/margin convention, exact underlying futures ID; definitions as known at each date. |
| Option quotes | Bid, ask, both sizes, event and receive timestamps where supplied, quote conditions/status, corrections, and sufficient history to establish the live BBO and its last update. |
| Futures | Same quote fields for each exact deliverable future; official daily settlement for variation-margin accounting. Actual outright prices, not continuous adjusted series. |
| Calendars and rates | Exchange sessions, early closes, holidays, daylight-saving conversions; point-in-time rate observations and day-count conventions. |
| Costs and expiry metadata | Dated broker/exchange fee schedule if available, otherwise explicitly labeled fee scenarios; official exercise/fixing rules and values if extending to expiration. |

A futures multiplier of $50 per index point is the intended ES contract convention; verify it and the option multiplier against the acquired definitions. Premium-paid-upfront treatment is the initial accounting assumption and must be confirmed for every selected family. CME explicitly distinguishes premium-style and futures-style margining, whose accounting and pricing differ. [20–21]

### Smallest useful dataset

**Engineering pilot:** 20 consecutive ordinary trading sessions; one eligible European expiry per session closest to 30 days; roughly 15–30 distinct strikes around the money; both put and call quotes where available; exact ES hedge quotes; rates and definitions. Use two observations around 15:45 and 15:46 New York time daily, plus enough quote history to check staleness. This permits one-day replay and exposes mapping, timestamp and calibration failures. It cannot support a reliable economic conclusion.

**Small empirical study:** 12 consecutive months, at least three usable expirations per relevant futures group where available, 15–30 strikes per expiry. Six months development, three validation, three test is possible but produces weak regime and tail evidence. Report it as a limited pilot if that is the budget limit.

**Recommended study:** January 2024–December 2025, subject to coverage, with 2024 H1 development, 2024 H2 validation, and all of 2025 untouched test. A full calendar-year test is materially more useful than thousands of highly correlated option rows over a few days. Dates are proposed without inspecting performance.

A compact analysis table with 500 sessions × 4 expiries × 30 strikes × 2 rights × 2 observation times contains about 240,000 rows. This is a planning calculation, not a vendor-size estimate: raw quote acquisition and warm-up can be much larger. Narrow daily time windows can save storage, but a last quote before the window may still be needed. Inspect BBO interval semantics; an interval label is not necessarily the quote's last-update timestamp.

## 5. Initial models and their hedge ratios

Let \(F\) be the price of the actual underlying future, \(K\) strike, \(\tau\) time to option expiry, and \(D(t,T)\) the discount factor. For a premium-style European call use Black's formula

\[
C=D[FN(d_1)-KN(d_2)],\qquad
d_1=\frac{\log(F/K)+\tfrac12\sigma^2\tau}{\sigma\sqrt\tau},\quad
d_2=d_1-\sigma\sqrt\tau.
\]

The put is \(P=D[KN(-d_2)-FN(-d_1)]\). Here \(N\) is the standard normal distribution function and \(\phi\) its density. Holding volatility and the discount curve fixed,

\[
\delta_B^C=DN(d_1),\qquad
\delta_B^P=D[N(d_1)-1],\qquad
\nu=DF\phi(d_1)\sqrt\tau.
\]

Vega \(\nu\) measures price change per **one unit** of volatility, not per one percentage point. A futures position has zero initial contract value but subsequent gains/losses; it is not purchased for \(F\).

**Baseline A: flat volatility across strikes, with a term structure.** Fit one volatility per expiry, using all eligible calibration quotes with the same loss weights as the richer model. Require increasing total variance across maturities of the same future. Use the fitted volatility in \(\delta_B\). Under an infinitesimal futures bump, volatility is fixed. Recalibrate at each scheduled observation; do not interpret daily recalibration as a continuous-time volatility model.

**Richer fit: constrained SSVI.** Set \(k=\log(K/F)\), total variance \(w=\sigma^2\tau\), and

\[
w(k,\theta)=\frac{\theta}{2}\left[1+\rho\varphi(\theta)k+
\sqrt{(\varphi(\theta)k+\rho)^2+1-\rho^2}\right],
\qquad \varphi(\theta)=\frac{\eta}{\sqrt\theta}.
\]

Use expiry-specific ATM total variance \(\theta\), shared \(\rho\in(-1,1)\) and \(\eta\ge0\) within each same-future surface. Enforce nondecreasing \(\theta\), \(\eta\sqrt{\theta_{\max}}(1+|\rho|)<4\), and \(\eta^2(1+|\rho|)\le4\), with numerical slack. These specialize the sufficient SSVI conditions over the fitted maturity domain. [4] Do not extrapolate indefinitely or impose these calendar constraints across different futures. Linearly interpolate total variance in maturity if needed; first implementation evaluates only listed expiries.

Two different hedge rules accompany the **same** fitted SSVI prices:

**B: sticky strike.** A fixed strike retains its current implied volatility when \(F\) is bumped. Therefore \(\partial\sigma(K,T)/\partial F=0\) and the delta is \(\delta_B\), evaluated at SSVI volatility. In code, hold the evaluated volatility fixed during the bump; holding SSVI parameters fixed is a different rule.

**C: sticky log-moneyness.** Hold the current SSVI parameters, expiry and curve fixed under a futures bump. The smile stays fixed as a function of \(k\), so a fixed strike moves along it:

\[
\frac{\partial\sigma}{\partial F}=-\frac{\sigma_k}{F},\qquad
\delta_C=\delta_B-\frac{\nu}{F}\sigma_k.
\]

Since \(\sigma=\sqrt{w/\tau}\), \(\sigma_k=w_k/(2\tau\sigma)\). For implementation,

\[
w_k=\frac{\theta\varphi}{2}\left[\rho+
\frac{\varphi k+\rho}{\sqrt{(\varphi k+\rho)^2+1-\rho^2}}\right].
\]

These derivatives are a chain-rule calculation. They specify a local sensitivity convention, not a fully specified stochastic law for future surfaces. No bump should trigger recalibration to tomorrow's data. Sticky log-moneyness is also not identical to sticky delta.

| Comparison | What changes? | Interpretation |
|---|---|---|
| **B versus A — primary** | Flat versus smile fit; both sticky strike | Does richer cross-sectional fitting help under a common movement convention? |
| **C versus B — secondary** | Same fitted prices, different futures-bump response | Can hedge performance change without any change in today's fit? |
| **C versus A — secondary** | Both fit and response change | Total practical comparison; cannot attribute the difference solely to fit. |

Also report a strong diagnostic benchmark: Black delta using each contract's own observed midpoint IV, held fixed under a bump. It exactly matches that individual quote by construction, so its zero in-sample pricing residual is not evidence of forecast skill. This prevents a victory over flat volatility from being overstated.

Defer Heston, Dupire local volatility, SABR and learned minimum-variance corrections. Heston adds parameter identification and a choice between a pricing partial derivative and a real-world variance hedge; Dupire magnifies surface-derivative noise; adding all of them would obscure the first question. No stochastic model is needed to test the stated local hedge conventions honestly.

## 6. Experiment specification

### Chronology and contract selection

Freeze dates, filters, cost scenarios, primary loss, and comparisons before opening the test-period performance output. Current-day calibration during the test is allowed; changing model design after seeing test losses is not. Later exploratory changes require a new holdout.

At 15:45 New York time on each full session, use only messages available by that instant. Choose the eligible expiry closest to 30 days, with a deterministic earlier-expiry tie break. Select strikes nearest \(k\in\{-0.05,-0.025,0,0.025,0.05\}\), without extrapolating beyond the usable chain. Use puts for negative targets and calls otherwise, and remove duplicate contracts. These are separate unit exposures, not five independent market histories.

Primary horizon: five trading days. Recompute the hedge daily; close both instruments at the scheduled fifth-day execution time. Only enter if the calendar implies at least seven calendar days remain at exit. Selection uses information available at entry, not whether the contract later has convenient quotes. Overnight and weekend moves remain in the study. Early-close sessions are excluded from new entries; ongoing positions are observed 15 minutes before the documented early close and traded one minute later, consistently across all models. If those observations cannot be acquired, exclude paths crossing a known early close based on the calendar at entry, and disclose that restriction.

Purge paths that cross development/validation/test boundaries from both adjacent evaluations. Keep all their quotes out of supervised outcome fitting across the boundary. Cross-sectional calibration itself uses only each current observation.

### Calibration and a separate pricing test

Fit prices, with weights based on bid/ask uncertainty. For calibration quote \(j\), let \(s_j=(a_j-b_j)/2\) and \(p_j=(a_j+b_j)/2\). Minimize

\[
\sum_j\left[\frac{V_j^{\mathrm{model}}-p_j}{\max(s_j,\text{one option tick}_j)}\right]^2.
\]

Use the same quotes and weights for A and SSVI. Fit one out-of-the-money price per strike where possible; do not double-weight redundant call/put information. Use available pairs as parity diagnostics. Multiple deterministic starts and prior-day warm starts are allowed; choosing the best fit to future hedge results is not.

For an honest pricing diagnostic, deterministically hold out every fifth strike rank within each expiry, keeping both rights at a held-out strike out of training. Score held-out prices before refitting to all contemporaneous eligible quotes for hedge production. Report in-sample residuals separately. This same-day interpolation test does not test future price dynamics.

Record objective, convergence, active constraints, gradient/finite-difference delta checks, parameter stability and rejected quotes. Check price monotonicity/convexity and calendar consistency as numerical diagnostics. A finite grid alone is not a proof of global absence of arbitrage.

### Observation and execution timing

Calibrate at 15:45; execute at 15:46 using the hedge decided at 15:45. At entry, buy/sell the chosen option and establish its hedge at 15:46. At later times, adjust only the future until the terminal option close. One-minute delay is a declared operational assumption; compare zero and five minutes as sensitivities.

Use the actual later bid/ask to simulate small aggressive orders. This still assumes displayed liquidity remains available long enough to trade; it is not a reconstructed fill. Reject entries if the quoted size cannot cover the proposed order. Do not claim passive fills, price improvement or market-making profitability.

A dataset with only one EOD snapshot cannot validate this delay. If it is the only affordable data, publish a daily mark-to-market replication study with hypothetical spread scenarios, explicitly downgrading execution claims.

### Quote quality and missing data

Provisional filters, to be frozen after development-only data inspection:

- Positive bid and ask sizes, nonnegative prices, ask strictly above bid; exclude crossed and locked observations in the main sample and count them separately.
- Positive option bid; full option spread at most 20% of midpoint. Use stricter 10% and looser 30% checks. Reject prices materially outside discounted intrinsic/upper bounds, allowing one tick for rounding.
- Last option quote update within 60 seconds, futures within one second, if true event timestamps support these checks. Sensitivities: 10/30/120 seconds for options and tighter futures matching. Lack of update is a staleness diagnostic, not proof the quote was unavailable.
- At least 15 usable distinct strikes per expiry, spanning both sides of the underlying, and at least three expiries for the full surface study. With one expiry, label the result a smile-slice experiment.
- Carry live quotes forward only with documented timestamps and age limits. Never use nearest-time joins that can select future messages. Preserve exchange sequence/status semantics.

Track losses of data by date, maturity, moneyness and market volatility. Tight filters can select calm periods. Do not silently forward-fill missing option prices or mark an illiquid exit at the model's own value.

If a held position temporarily loses a valid hedge quote, retain the old hedge and flag it. If the terminal option quote is missing, search a prespecified 15-minute window for the first valid quote, carrying risk and costs until then; if still unavailable, mark the path unresolved. Report its count and bid/ask-based bounds where possible. All models share the same market-data mask. Material unresolved outcomes prevent an economic conclusion rather than disappearing from the results.

### Self-financing accounting

Use one signed option position \(n\): \(+1\) long, \(-1\) short. Let \(m_o,m_f\) be option/future dollar multipliers. The target number of futures is

\[
h_i=-n\frac{m_o}{m_f}\delta_i.
\]

For a short call, the usual hedge is therefore long futures. In the research comparison allow fractional hedge units as a normalization convention. They are not executable single-contract trades. Separately aggregate a fixed-size book and round to whole futures; report the effect and check displayed size. Do not silently assume fractional futures are tradeable.

Initialize a cash ledger from the **same market premium** for every model. Do not fund one hedge with the flat model's price and another with SSVI's price. That would confound initial pricing error with hedging.

For intuition, an idealized ledger that settles futures gains at each hedge time has

\[
B_0=-n m_o O_0^{\mathrm{exec}}-TC_0,\qquad
B_{i+1}=B_i A_i+m_f h_i(F_{i+1}-F_i)-TC_{i+1},
\]

and terminal P&L \(\Pi=B_H+n m_o O_H^{\mathrm{exec}}\), including final hedge liquidation and fees. Here the \(F_i\) are midpoint marks and futures spread costs are in \(TC\). \(A_i\) is cash accumulation; take different borrowing and lending factors when appropriate. If option bid/ask execution is already in \(O^{\mathrm{exec}}\), do not also deduct that spread in \(TC\). Likewise, a ledger using futures execution prices directly must not deduct the same futures spread twice.

The empirical ledger should use actual cash events: option premium settlement, futures trades, official daily futures settlement, variation margin, financing, and liquidation. Maintain each future's entry/last-settlement basis and unrealized gain between cash settlements. A trade costs spread/fees but does not require payment of futures notional. Reconcile terminal cash plus unrealized value against cumulative marked gains. The compact recurrence is a learning approximation, not a claim about actual clearing times. CME's money-calculation guide supplies the distinction. [21]

Use the latest publicly available SOFR at decision time as a flat short-rate proxy for Black discounting. For cash accrual use a specified historical overnight benchmark convention and weekend day counts. Test a 100-basis-point borrowing spread and ±100-basis-point pricing-curve shifts. Discounting with the subsequent realized average rate would introduce lookahead into calibration.

Initial margin is collateral, not a trading loss or free capital. Base research results assume access to funding, then report collateral funding as a scenario, for example a fixed declared collateral amount \(M\) at an annual opportunity-cost spread \(s\). Deduct \(Ms\Delta t\). Do not report a return on margin or a realistic capital-constrained strategy without historical margin and funding rules. This project does not need a broker-exact margin engine.

### Costs and settlement

Report gross midpoint results, futures-cost-only results, and full option-plus-futures execution results. For a futures change \(\Delta h\), a simple cost model is

\[
TC^F=m_f|\Delta h|\frac{F^{ask}-F^{bid}}{2}+c_f|\Delta h|.
\]

Use observed half-spreads and a prespecified **assumed** fee grid of $0, $1.50 and $3.00 per contract per side, separately configurable for options and futures. These are sensitivity values, not verified broker quotes. Repeat with one additional futures tick per execution and doubled observed spreads. Include initial hedges, every rebalance and final liquidation. Set market impact beyond those scenarios to zero only for the small-order experiment.

Version one closes before expiry. An expiry extension must use official exercise rules and model the future delivered at strike, then its liquidation and funding. The ES exercise fixing is not a cash payment equal to intrinsic value followed by no position. For SPXW, by contrast, use its official cash settlement value and payment date. These differences are reasons to exclude expiry from the first result.

## 7. Evaluation rules fixed before results

### Keep three scorecards

| Question | Metric | What it does not establish |
|---|---|---|
| How accurately are contemporaneous prices described? | Held-out midpoint RMSE in dollars, IV RMSE in volatility percentage points, spread-scaled residuals, proportion of fitted values inside bid/ask | Future hedge quality or executable mispricing |
| How accurately is the option replicated? | Discounted five-day replication error from a common market premium; RMSE, mean bias, standard deviation, MAE; gross and cost-adjusted versions | A profitable short-volatility strategy |
| What is the economic consequence? | Net P&L, hedge turnover, total costs, 95% downside expected shortfall, fraction of unresolved paths; long and short views | A reliable annualized return without a capital model |

For short-option accounting let replication error be \(e_m=-D(0,H)\Pi_m\), scaled per one option contract and discounted to entry with a common benchmark accumulation convention. Long/short midpoint errors are opposites in a linear frictionless ledger; costs destroy that symmetry. The primary operational test uses the short exposure and reports the long-side sensitivity.

**Primary statistic:** for each entry date average \(e_m^2\) across its selected contracts, then average equally across entry dates. Compare B with A using

\[
G=1-\frac{\overline{e_B^2}}{\overline{e_A^2}}.
\]

Use full observed spreads and the declared $1.50-per-side fee scenario for the primary cost-adjusted metric, with the other scenarios visible beside it. Also report the gross statistic, centered variance reduction and raw dollars. Squared net error penalizes drift as well as variability; that is intentional for replication, and is not the same objective as maximizing expected trading P&L. Large positive short-volatility profits can also enlarge a squared replication error.

For maturity/moneyness comparisons additionally scale errors by an ex ante exposure such as \(m_oF_0\). Do not divide by tiny option premiums as the sole normalization.

### Uncertainty and dependence

The same underlying move affects every option, and five-day paths starting on successive days overlap. Ten thousand contract rows are not ten thousand independent trials.

Use paired loss differences on the identical eligible paths. Bootstrap consecutive **blocks of entry dates**, keeping every contract and every model within a date together. Primary block length: 20 trading days; sensitivities: 10 and 40 days. Resample the date-level outcome vectors, not isolated contract rows. Give 95% confidence intervals for loss differences and \(G\), and show calendar-month results. A short test period or a small number of effective blocks means wide uncertainty, not a reason to use an independent-row t-test.

For the relationship between pricing improvement and subsequent hedge improvement, prespecify a date-level scatter/rank association and a small regression controlling for maturity, moneyness, spread and contemporaneous volatility. Cluster through the same date-block method. Treat this as secondary descriptive evidence, especially with only two surface families.

### Decision criteria

The 5% threshold below is a proposed research materiality threshold, not a fact from the literature.

- **Support for useful improvement:** B improves held-out pricing and its after-cost replication-MSE reduction has a 95% lower confidence bound above 5%. Report tail losses and turnover even if this passes.
- **Evidence against a material hedge benefit:** the 95% upper bound for \(G\) is below 5%. If below zero, B is worse under the primary specification. A better pricing fit alongside this outcome directly challenges the proposed implication in this sample.
- **Inconclusive:** the interval crosses the materiality threshold. Failure to reject zero is not proof of equivalence.
- **Premise fails:** B does not improve held-out pricing. Then the experiment has not tested “better fit implies better hedge” as intended; investigate calibration or narrow the claim.
- **Implementation fails:** optimizer failures exceed 5% of eligible dates, fewer than 80% of pilot dates have the required quotes, or more than 5% of entered paths have unresolved outcomes. Repair the pipeline or simplify before interpreting performance.

Freeze a deterministic fallback for live hedge production: on SSVI failure use A, and count the fallback. Report that implementable rule on all eligible dates and the common-success sample separately. Otherwise the richer model may appear superior by disappearing on difficult days.

Mandatory robustness checks are the prespecified cost, latency and quote-age scenarios; calls/puts and moneyness groups; high/low volatility states defined using only trailing information; whole-futures rounding; and the observed-IV benchmark. Where available, repeat selection at expiries closest to 21 and 45 days as two prespecified maturity sensitivities, without replacing the primary 30-day selection. A second hedge frequency or empirically fitted volatility-response coefficient is optional, and may be evaluated only as a clearly labeled extension. Avoid searching dozens of variants and reporting the winner.

Simplify to a single-expiry smile if calendar coverage is poor. Simplify to daily diagnostic replication if quote timestamps are inadequate. Use simulated surfaces if no suitable history is affordable, but then change the claim to a numerical study of assumptions; simulation cannot validate real-market hedge performance.

## 8. An 8–12 week work plan

Assume 6–8 focused hours in an ordinary week, with some missed sessions. Each milestone produces a small durable checkpoint that can be resumed after duty interruptions.

| Weeks | Work | Concrete deliverable and completion condition |
|---|---|---|
| **1–2** | Derive the Black hedge and cash ledger; implement synthetic tests; specify the data request and pilot audit. | A short derivation note, your own pricing/IV/ledger modules, deterministic test output, and a request manifest with cost still unapproved. No full backtester yet. |
| **3** | After a data decision, audit 20 sessions; verify definitions, futures mapping, quote ages, spreads and availability. | Data dictionary and exclusion funnel; three manually reconciled contract-days; explicit proceed/simplify decision. |
| **4** | Implement one-day A and observed-IV hedges, then five-day replay. | First small empirical version with a hand-checkable cash ledger. No SSVI claims yet. |
| **5–6** | Implement constrained SSVI, held-out strike pricing tests, and both delta conventions. | Calibration notebook and failure report; analytic/bump delta agreement; synthetic constraint tests. |
| **7** | Run development/validation periods; freeze hyperparameters, data policy and evaluation. | Versioned protocol, configuration and signed-off data manifest; final test untouched. |
| **8–9** | Run locked test once; paired date-block inference and required sensitivities. | Main pricing/hedging/cost tables, intervals, failure counts, regime diagnostics. |
| **10** | Explain results, limitations and failed hypotheses; reconcile selected paths independently. | A concise research paper, reproducible figures and an interview explanation of one important judgment call. |
| **11–12, optional** | One justified extension: empirical volatility response or second rebalance frequency. | Clearly separate exploratory appendix and a new holdout if model design changes. |

If you have only eight weeks, cut the optional extension and reduce model breadth, not quote validation or the independent test period. A negative or inconclusive hedge result is a legitimate endpoint.

### Mathematics to derive yourself

1. Black pricing from a discounted expectation with a lognormal futures price under deterministic rates; put–call parity \(C-P=D(F-K)\).
2. Futures delta, gamma and vega, with units and multipliers; the chain rule for sticky-strike and sticky-log-moneyness deltas.
3. The self-financing ledger, including why futures notional is not paid, cash accrual, variation margin and terminal liquidation.
4. A local discrete P&L expansion showing delta cancellation and the residual gamma, theta and vega terms. Explain the error from ignoring higher-order terms and jumps.
5. The conditional minimum-variance hedge above, and why risk-neutral calibration does not estimate the required real-world covariance.
6. SSVI derivative and parameter constraints; understand the meaning of nonnegative butterfly density and calendar consistency, without needing to reproduce the entire Gatheral–Jacquier proof.

### Code to implement yourself

Write the pricing formulas, implied-volatility bracketing wrapper, quote joins and filters, model calibration objective, hedge conventions, position/cash ledger, and paired evaluation. Use SciPy for root finding and constrained optimization, NumPy for arrays, and pandas/Polars plus Parquet for data handling. Reimplementing an optimizer or normal CDF contributes little here.

Use notebooks for inspection and figures; keep the calculation code in small importable modules. Preserve immutable raw data, normalized tables, parameter/configuration files, exact code revisions and output manifests. Publish code and permitted aggregates, not licensed raw quotes. Batch work by date with resumable outputs and logs; a long unattended process is useful only if its inputs and stopping conditions are fixed.

## 9. First learning and implementation milestone

**Goal:** in 6–10 focused hours, explain and verify what a delta hedge actually finances, before acquiring a large dataset. This report specifies the work; it does not build the project.

**Written work, approximately 2–3 hours.** Derive \(C,P,\delta,\nu\) and parity. Derive both volatility-response deltas. Write a one-option, two-hedge-date cash ledger in dollars, then show how the same calculation changes for a long versus a short option. Mark every modeling assumption.

**Implementation, approximately 3–5 hours.** Create `black.py`, `implied_vol.py`, and `ledger.py`, plus one small synthetic notebook. Implement price/Greeks, a bounded IV inversion, and cash-event accounting for a synthetic futures path. The initial notebook needs no real data and no surface optimizer.

**Acceptance tests, approximately 1–2 hours.**

- Put–call parity and call/put delta difference \(D\) hold numerically.
- Price-to-IV-to-price round trips work for sensible positive-volatility inputs; impossible prices are rejected rather than returning arbitrary IVs.
- Analytic delta matches central finite differences with the specified quantities held fixed; analytic vega uses decimal-volatility units.
- A flat smile makes sticky-strike and sticky-log-moneyness deltas identical; nonzero skew produces the chain-rule difference.
- A no-price-change, zero-rate ledger loses exactly its stated costs. A short option produces the correct premium and hedge signs.
- Discounted terminal cash reconciles with accumulated gains minus costs on a hand-worked path. A futures notional purchase must never appear.
- In a simulated Black world, replication errors shrink in aggregate as rebalancing becomes finer when costs are zero; do not demand monotonic improvement path by path. With costs included, record turnover and explain why the same conclusion need not hold.

Finish with a one-page explanation answering: “Why can two models price an option equally well today and still recommend different hedges?” That is the conceptual foundation of the study.

## 10. Provisional assumptions and decisions still needed

| Item | Provisional choice | Status |
|---|---|---|
| Market | European ES weekly/EOM; exact ES futures hedge | Recommended; confirm historical family definitions and quotes |
| Model scope | Flat term structure versus constrained SSVI; two smile-response conventions | Proposed and intentionally limited |
| Dates | 2024 development/validation; 2025 test | Proposed; no result-based selection |
| Horizon | Five trading days; daily recalibration and hedging; close before expiry | Proposed |
| Funding | Premium-style accounting, point-in-time SOFR proxy; explicit borrowing/collateral scenarios | Confirm contract convention; financing remains a declared approximation |
| Trading | Small aggressive orders; fractional units for research, whole-unit sensitivity | Not a claim of broker-executable unit trades |
| Costs | Observed spreads plus declared fee/latency scenarios | Exact broker costs unknown |
| Data | Databento preferred; user reports no other data access | Confirmed by user on 28 September 2026; exact extract not yet priced |
| Budget | $100 remaining Databento credit plus strictly less than $50 cash | User-reported credit; target credit-only acquisition and verify expiry/applicability in account |
| Result interpretation | Replication study, with no required profitability outcome | Fixed objective |

The user has resolved the access and budget questions: Databento is the preferred route, with $100 reported remaining credit, no other data access, and willingness to spend strictly less than $50 cash if necessary. This sets a ceiling below $150 of credit-eligible usage if the full credit remains valid and applicable, with any other charges counted against the cash ceiling. It is not evidence that the proposed 24-month extract fits that budget. No purchase has been made.

**Budget-aware acquisition order:** estimate definitions and a one-session quote audit first, then the 20-session pilot, then twelve- and twenty-four-month extracts. Use metadata cost estimates before time-series requests. Set a provisional $10 credit allowance for initial definitions and the pilot, a target of at most $80 credit for the main extract, and retain $10 credit for repairs. These are planning allocations, not provider quotes; if the pilot alone exceeds its allowance, redesign it before proceeding. Keep the optional cash allowance uncommitted until exact costs are known.

Compare BBO-1m with short-window MBP-1 acquisition around the decision/execution times, including enough prior state to establish the BBO. Check whether interval records retain the event timestamps needed for age filtering. Ask for top-of-book data, not MBP-10 or full-depth options chains. Keep only necessary roots, expirations and strikes, with selection based on information available at each historical date. Reserve event-level quotes for a small quality audit if full-period event data are too expensive. Do not claim quote-age validation from interval timestamps alone.

If the preferred extract is too expensive, first reduce intraday observations and chain breadth while preserving enough strikes to identify the smile. Next simplify to one-expiry smile fitting. Reduce the historical span only after those changes: independent dates are more valuable for this question than dense intraday sampling. A 12-month study remains the fallback, with the limited test-period uncertainty already described above.

Databento's [usage and credits FAQ](https://databento.com/docs/faqs/usage-pricing-and-data-credits) states that credits can be used for historical data, are applied automatically before charges, and that signup credits expire after six months. Check the actual expiry in the account before spacing acquisition across the project. Its [portal documentation](https://databento.com/docs/portal) recommends `metadata.get_cost` for more accurate pricing than the generic monthly calculator. Account-specific credit expiry and any uncovered charges still require checking. This public-documentation review does not inspect the user's account. The first synthetic learning milestone can proceed independently of acquisition.

## Source register

All web sources below were inspected through retrieval on 28 September 2026. “Abstract/extract” is intentionally distinguished from full-paper sections. URLs identify the inspected source or its stable publication record. Provider details and exchange rules must be checked against the actual historical contracts used.

1. Black, F. (1976), *The Pricing of Commodity Contracts*, Journal of Financial Economics 3, 167–179. [Publisher record/abstract](https://www.sciencedirect.com/science/article/pii/0304405X76900246). Full text not inspected.
2. Dumas, B., Fleming, J., and Whaley, R. E. (1998), *Implied Volatility Functions: Empirical Tests*, Journal of Finance 53, 2059–2106. [Publisher abstract](https://onlinelibrary.wiley.com/doi/abs/10.1111/0022-1082.00083).
3. Hagan, P. S., Kumar, D., Lesniewski, A. S., and Woodward, D. E. (2002), *Managing Smile Risk*. [Paper PDF, hosted copy](https://derivativesacademy.com/storage/uploads/files/modules/resources/1702213496_hagan_kumar_lesniewski_woodward_managing_smile_risk.pdf), especially section 2. Primary paper, third-party hosting.
4. Gatheral, J., and Jacquier, A. (2014), *Arbitrage-Free SVI Volatility Surfaces*, Quantitative Finance 14, 59–71. [Author preprint](https://arxiv.org/abs/1204.0646), [PDF](https://arxiv.org/pdf/1204.0646), sections 2–4 and Corollary 4.1. Cite the published year; archive/render timestamps need not match publication.
5. Boyle, P. P., and Emanuel, D. (1980), *Discretely Adjusted Option Hedges*, Journal of Financial Economics 8, 259–282. [Publisher abstract](https://www.sciencedirect.com/science/article/abs/pii/0304405X80900033), retrieved via search.
6. Leland, H. E. (1985), *Option Pricing and Replication with Transactions Costs*, Journal of Finance 40, 1283–1301. [Publisher abstract](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1985.tb02383.x).
7. Hull, J., and White, A. (2017), *Optimal Delta Hedging for Options*, Journal of Banking & Finance 82, 180–190. [Publisher record](https://www.sciencedirect.com/science/article/pii/S0378426617301085), DOI 10.1016/j.jbankfin.2017.05.006. Publisher/search extracts inspected; full text unavailable in this audit.
8. CME Group, [Weekly and EOM Options on S&P 500 Futures FAQ](https://www.cmegroup.com/trading/equity-index/weekly-eom-options-faq.html). Exercise, underlying and fixing sections inspected; parts of the listing-cycle discussion are historical, so current/historical definitions take precedence over generalized root assumptions.
9. Cboe, [SPX fact sheet](https://cdn.cboe.com/resources/spx/spx-fact-sheet.pdf) and [SPX specifications](https://www.cboe.com/tradable-products/sp-500/spx-options/spx-specifications).
10. Options Industry Council/OCC, [Equity vs. Index Options](https://prd-web.optionseducation.org/advancedconcepts/equity-vs-index-options) and [Options Exercise](https://www.optionseducation.org/referencelibrary/faq/options-exercise).
11. Databento, [Options on futures introduction](https://databento.com/docs/examples/options/options-on-futures-introduction).
12. Databento, [Join options with underlying prices](https://databento.com/docs/examples/options/options-and-futures). Example existence inspected; its unrestricted forward-fill example is not our data-quality policy.
13. Databento, [Historical.metadata.get_cost](https://databento.com/docs/api-reference-historical/metadata/metadata-get-cost). Documentation notes potentially overstated estimates for requests not in multiples of ten minutes, and definition estimates require full-day multiples.
14. CME Group, [DataMine](https://www.cmegroup.com/datamine.html).
15. Cboe DataShop, [Option EOD Summary](https://datashop.cboe.com/option-eod-summary).
16. ThetaData, [Retail pricing](https://www.thetadata.net/pricing).
17. OptionMetrics, [IvyDB US](https://optionmetrics.com/united-states/).
18. OptionMetrics, [IvyDB US Intraday](https://optionmetrics.com/united-states-intraday/), provider description retrieved through search.
19. Federal Reserve Bank of New York, [SOFR historical reference data](https://www.newyorkfed.org/markets/reference-rates/sofr).
20. CME Group, [A Primer on Margining Styles for Options](https://www.cmegroup.com/education/articles-and-reports/a-primer-on-margining-styles-for-options).
21. CME Group, [Money Calculations for CME-cleared Futures and Options](https://www.cmegroup.com/clearing/files/CME-Money-Calculations-Futures-and-Options.pdf), particularly premium, variation and delivery accounting.
