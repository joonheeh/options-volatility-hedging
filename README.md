# Options volatility fitting and hedging

## Completed evaluation — 6 November 2026

The historical v2.2 evaluation and forensic audit are complete. Start with [reproduction instructions](research/v22/README.md) and the [research note](research/v22/RESEARCH_NOTE.md).

- 775/775 option batches processed; 23 retained windows, 138 dates.
- Primary coverage gate failed for +5% calls; no confirmatory aggregate model winner is claimed.
- SSVI improves price fit; sticky-strike results are close to own-IV. The descriptive sticky-log-moneyness advantage reverses without one April 2025 window.
- Essential source, tests and offline reproduction/audit scripts are in `research/v22/`.
- Exact empirical reproduction also requires the separately retained completed review ZIP; downloaded market data and recovery snapshots are not stored here.

## Original foundations (historical documentation)

The following September 2026 status is retained as historical context and is superseded by the completed evaluation above.

# Options volatility fitting and hedging

Status: **synthetic foundations implemented; historical data gate blocked**.
Prepared 30 September 2026. No market findings, profitability claim or data purchase.

The project asks whether a better fit to current option prices improves subsequent delta hedging after costs. It separates the fitted surface from the assumed movement of that surface.

The planned empirical universe is European ES weekly/EOM options, hedged in the exact underlying future. Compare a flat-by-strike term structure against constrained SSVI, then compare sticky-strike and sticky-log-moneyness deltas on the same SSVI fit. The attached feasibility report remains the larger research protocol; `docs/DATA_HANDOFF.md` records a subsequent quote-timestamp correction.

## Run

From this directory in Python 3.10 or later:

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/run_synthetic.py
python scripts/estimate_data_cost.py config/definitions_probe.json
```

The first three commands need no Databento account. The fourth validates the cost manifest offline; it does not contact Databento. See the handoff document for the optional authenticated metadata-only command. Commands assume the working directory is this extracted project root. `outputs/environment.json` records the versions used for the supplied results; dependency ranges allow installation on other machines and are not a guarantee of bitwise equality.

## Files and implemented scope

| File | Purpose |
|---|---|
| `options_hedging/black.py` | Vectorized premium-style prices, delta/gamma/vega, scalar bracketed IV inversion |
| `options_hedging/smile.py` | Constrained SSVI, flat-volatility baseline, multi-start weighted-price calibration, two deltas |
| `options_hedging/ledger.py` | Single-future FIFO lots, trade cashflows, variation settlement and interest, option cashflows |
| `options_hedging/quotes.py` | Backward receipt-time join and filters for normalized quote states; **not** a provider adapter |
| `options_hedging/evaluation.py` | Paired moving-block bootstrap for already aggregated date-level losses |
| `scripts/run_synthetic.py` | Fixed-seed Black convergence study, smile-recovery check, illustrative cash ledger |
| `scripts/estimate_data_cost.py` | Offline request validation or authenticated cost metadata; no purchase/download calls |
| `tests/` | Pricing, derivative, calibration, accounting, as-of, inference and cost-call tests |
| `docs/DERIVATIONS.md` | Worked mathematics and units |
| `docs/DATA_HANDOFF.md` | Data gate, BBO timestamp caveat, cost-estimate command |
| `docs/CHECKPOINT.md` | Results, limitations and exact resume point |

## Interpretation rules

All supplied results are synthetic. The Black simulation assumes lognormal futures, constant volatility/rates, frictionless theoretical option entry/payoff, fractional futures and an idealized settlement at every rebalance. Its cost scenario uses assumed futures spreads/fees. It does not reproduce exchange expiration delivery or historical margin timing.

The smile-recovery experiment is generated from SSVI plus tiny synthetic price noise. A superior SSVI fit is expected by construction and validates calibration plumbing, not market superiority. The event ledger separately checks actual-versus-unrealized accounting on synthetic events; it is not automatically a broker-exact ledger.

Use only one underlying-future group per fitted surface. Contract prices are index points; dollar multipliers belong in the ledger. Never mix a model price into initial trade cashflows. Never reuse an interval's last-trade timestamp as the last quote update. Never count options on the same date as independent market histories.

No scheduled/background job is running. Progress resumes when a run is initiated. The next required input is an account-side metadata estimate or usable historical sample; an API key should remain in the user's own environment.

This is AI-assisted research code for inspection and extension. Independently work through the derivation note and hand ledger before presenting the implementation as a project you can defend.

