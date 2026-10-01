# Project checkpoint — 30 September 2026

## Current objective and decisions

Investigate whether better implied-volatility fitting improves subsequent delta hedging after costs. Research judgment and an explainable implementation are the goals; profitability is not required. This is independent of the pro-rata research.

Preferred market: European ES weekly/EOM options, with exact underlying ES futures. Models: flat-by-strike maturity term structure and constrained SSVI; compare sticky strike for both, then sticky log-moneyness for SSVI. Proposed empirical horizon: five trading days with daily hedging, initially close before expiry. Development/validation: 2024; untouched test: 2025, subject to affordable data coverage. No test-period performance has been viewed.

Budget: user reports $100 remaining Databento credit, no other data access, and willingness to spend less than $50 cash if needed. No credit balance or expiry was authenticated. Nothing was purchased or downloaded.

## Completed in this run

- Black prices and delta/gamma/vega, with premium-style discounting, put–call parity, expiry/zero-volatility limits and bracketed implied-volatility inversion.
- Constrained SSVI calibration plus flat baseline, with price-weighted loss and deterministic multi-start optimization. Analytic smile slopes and both delta conventions.
- Event-based futures ledger: FIFO lot bases, partial closes/reversals, variation margin, cash interest and option premium/close cashflows. No futures-notional debit.
- Receipt-time as-of joins on normalized quote states and explicit missing/stale/invalid state handling. This is not yet a Databento adapter.
- Paired date-block bootstrap primitive for the later evaluation.
- Metadata-only cost estimator with offline validation and mock-client tests proving no purchase/download calls.
- Worked derivation note, research README, sample walkthrough notebook, saved figures and machine-readable synthetic results.

**Validation: 21 unittest tests passed.** Checks include independent numerical expectation integration, finite-difference Greeks/deltas, IV recovery, synthetic calibration recovery, accounting identities, future-message exclusion, rejection of stale/unknown-age states, and metadata-only API behavior. A grid inside a test is not counted as multiple independent tests.

## Synthetic results — not market findings

Black simulation: 8,000 common random paths, seed 20260930, F0=K=5,000, sigma=20%, r=4%, T=30/252 years, multiplier $50/point. Same fine paths are subsampled for each hedge schedule. Fractional futures, idealized variation settlement at each hedge time, no option bid/ask costs, no jumps. Cost scenario assumes 0.125 futures points half-spread and $1.50 per full contract per side. Initial and final hedge costs are included. Values below are discounted dollars per option.

| Rebalances | Gross replication RMSE | RMSE after assumed costs | Mean trading cost |
|---:|---:|---:|---:|
| 5 | $2,531.69 | $2,532.87 | $12.33 |
| 20 | $1,305.84 | $1,307.26 | $18.26 |
| 80 | $658.04 | $659.60 | $29.30 |
| 320 | $336.12 | $342.02 | $51.14 |
| 1,280 | $168.46 | $196.62 | $94.63 |

Gross RMSE approximately halves as the number of rebalances quadruples, consistent with the expected scaling in this idealized experiment. Costs increase with turnover. Net RMSE still decreases over the tested range: this run does **not** identify an optimal rebalancing frequency or demonstrate that costs reverse the ranking. Saved output includes mean P&L, sample standard deviation and mean-P&L standard error; it is not a historical performance report.

Synthetic calibration uses three maturities and 31 strikes each, generated from SSVI with small independent price noise. Every fifth strike rank is withheld. Held-out price RMSE is 12.9132 points for the flat baseline and 0.02663 points for SSVI. Because SSVI generated the data, this is a calibration recovery test, not evidence for the research hypothesis. The plotted SSVI sticky-strike and sticky-moneyness deltas differ while current fitted prices are identical.

The sample event ledger ends with $45.76094 cash and zero futures after a synthetic two-day sequence. The separate zero-cost hand example reconciles exactly to $50 profit. Neither is a trading result.

## Data finding that changes implementation

Databento BBO-1m `ts_event` refers to the last trade; `ts_recv` is the interval boundary. Those fields do not establish the last BBO update. Strict quote-age filtering therefore requires another verified source or event-level reconstruction. The primary request should price a small MBP-1 window with sufficient preceding state. If only minute snapshots are affordable, label the experiment as having unknown quote age rather than applying a fictitious age filter.

## Blocker and exact resume point

There is no `DATABENTO_API_KEY` in this workspace, and the optional Databento SDK is not installed. No account-side request estimate can be made here. Public documentation cannot determine the user's exact quote or credit balance. All numerical cost values used in unit tests are mocks, not provider prices.

The immediate handoff is to run the metadata-only probe in the user's existing Databento environment:

```bash
python -m pip install databento
python scripts/estimate_data_cost.py config/definitions_probe.json --query --output outputs/cost_estimates.json
```

Return `outputs/cost_estimates.json`, with no credentials. The probe prices only one day of contract definitions. From that result, next obtain definitions, identify actual European roots and underlying contracts, estimate and inspect one session of quotes, then expand to the twenty-session quality pilot. The earlier instruction not to purchase data has been preserved: no downloader has been included or executed.

## Milestone status

| Milestone | Status |
|---|---|
| Pricing/hedge mathematics and synthetic implementation | Complete as an initial scaffold; user learning/independent review remains |
| Historical-data feasibility and twenty-session audit | Blocked on account-side estimate and data |
| Real one-day/five-day hedge replay | Not implemented against real data |
| SSVI and delta code | Implemented and synthetically tested; historical calibration stability untested |
| Evaluation tools | Bootstrap primitive tested; no empirical inference performed |
| Protocol freeze and untouched test | Pending successful data pilot |
| Final empirical report | Pending |

Remaining limitations: no provider decoder, contract-reference reconciliation, rates acquisition, exchange calendar integration, historical settlement/expiry adapter, margin engine or live broker execution. The synthetic simulation and event ledger use different explicitly stated settlement assumptions for different validation purposes. No background research or download process is running.

## Files needed to resume elsewhere

The ZIP contains all source, tests, cost manifest, derivations, data handoff, notebook, synthetic results, figures, environment versions, this checkpoint and a copy of the feasibility report. It also contains a SHA-256 manifest for its files. Run `python -m unittest discover -s tests -v` from the extracted project root before modifying code. Raw market data are absent.
