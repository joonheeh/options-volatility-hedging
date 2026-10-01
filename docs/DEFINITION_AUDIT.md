# ES definition audit — 1 October 2026

The user ran the authorized January 2, 2024 definition request in Cloud Shell. The reported estimate was $0.641955602914. The actual account debit and remaining credit were not inspected. The returned raw file is 25,520,622 bytes and its reported SHA-256 is 5982a81922c2224f021546e19670be11ba8e8de941f8f991cb5e1aec240b9217. There were 779,745 exchange-wide definition records, with 22,798 records in the broad candidate export. These are records, not counts of distinct eligible options.

## Point-in-time selection

Use only definition records with ts_recv at or before 2024-01-02 20:30 UTC (15:30 New York), stably ordered by receipt, keeping the latest per publisher/instrument. No deletion records remained in this latest-state candidate set. The broad candidate export has 21,845 distinct instruments at this cutoff and contains unrelated products and spreads. The broad ES/EW prefix is a discovery heuristic, not an eligibility rule.

For this pilot require outright calls/puts, XCME, USD, security_type OOF, no legs, underlying ESH4 with underlying_id 17077, European-call/put CFI values OCEFPS/OPEFPS, and the selected EW/EW3 families. Futures instrument 17077 is ESH4, expires 2024-03-15 at 13:30 UTC, has a 0.25 index-point tick and unit_of_measure_qty 50.

| Option expiry | Family / symbol prefix | Available paired strikes | Available contracts | Approximate calendar DTE |
|---|---|---:|---:|---:|
| 2024-01-19 21:00 UTC | EW3 / EW3F4 | 238 | 476 | 17 |
| 2024-01-31 21:00 UTC | EW / EWF4 | 229 | 458 | 29 |
| 2024-02-16 21:00 UTC | EW3 / EW3G4 | 223 | 446 | 45 |

All 1,380 candidate contracts map to ESH4 and have unit_of_measure_qty 50. These counts describe available definitions, not liquid contracts. We have not observed any option quotes, calibrated a historical surface, or measured historical hedge P&L.

## Exercise and settlement

CME identifies EW1–EW4 as Friday European options and EW as European end-of-month options, each with a $50 multiplier. Exercise delivers a futures position. CME's underlying rule is the nearest expiring quarterly ES future as of the option's expiry. The observed ESH4 mapping is consistent with that rule. The exchange's expiry fixing determines exercise; it is distinct from the futures' daily settlement. The initial study will close before expiry. The current sources corroborate family conventions, while historical definitions determine actual January 2024 listings; current listing counts are not applied retrospectively.

## Important adapter findings

- `raw_symbol` is populated; the additional mapped `symbol` field is empty in the returned candidate file.
- The field is named `group`, not `security_group`. Here `group=EW` also includes American ES options, so group alone cannot establish exercise style.
- `contract_multiplier=2147483647` is an unusable sentinel in this extract. Use the verified $50-per-index-point convention, consistent with `unit_of_measure_qty=50`.
- `min_price_increment` is missing for these options; `tick_rule=15` is present. A missing fixed tick does not prove invalid quotes. Verify the applicable variable tick schedule before any tick-based rounding.
- Prices and strikes from `to_df()` are already converted to decimal price units. Do not blindly multiply them by display_factor a second time.
- `maturity_day=255` is not a calendar day. Use the explicit expiration timestamp.
- Receipt timestamps have mixed fractional-second precision. Parse with pandas `format='mixed'` and UTC.

## First quote pilot

The sample is January 2, 2024, 20:20–21:00 UTC (15:20–16:00 New York). It includes 10 minutes before strike selection and 25 minutes before the planned 15:45 observation. It is a 40-minute data-quality pilot, not a full-session backtest.

First retrieve ESH4 MBP-1. Use its last completed event strictly before 15:30 as the strike-selection anchor, rejecting invalid, flagged or old latest events. This event-age check is only an anchor diagnostic; it does not establish the last quote-update time. For each of the three expiries, select the nearest paired strikes to 21 evenly spaced targets in log(K/F) from -0.06 through +0.06. Limit available strikes to +/-0.07 log-moneyness and require at least 15 distinct selections. At most 126 options are requested, with both puts and calls retained for later parity checks. Contract selection uses no option prices and no information after 15:30.

Retrieve those options as MBP-1 over the same 40-minute window. Preserve all rows, flags, actions, sequence numbers and timestamps in the review export. Check the dataset-condition API before paid requests; a non-available condition stops the script for investigation. The available label is not a substitute for quote-level checks. Total pilot requests must have cumulative estimates no greater than $5, separate from the prior definition acquisition. This is an estimate guard, not a provider-enforced billing cap. Receipts prevent silent repeated downloads, including after an interrupted request. No live request has been made from the assistant environment.

The script's four tests passed: no-future-data anchor selection/invalid-latest rejection, cumulative estimate and cached-request identity checks, interrupted-request retry prevention, and selection/term validation against the actual definitions. At a synthetic 4750 anchor, 126 distinct contracts are selected; this is a code check, not an observed futures price.

## Next analysis after the pilot upload

Inspect all event flags and update semantics, establish quote changes independently of trades, reconstruct as-of states at 15:45 and 15:46, quantify valid two-sided coverage and spreads, reconcile three hand-selected option/futures observations, and test price/strike units and put-call consistency. Do not infer a clean quote-update timestamp merely from a new trade. Preserve unknown age at the start of the window until an actual state change is observed. Only then implement the data adapter and decide whether to expand to twenty development sessions. A one-day slice cannot answer the hedging question.

## Inspected primary sources

- CME product codes and exercise styles: https://www.cmegroup.com/trading/equity-index/files/es-options-product-codes-and-listing-calendar.pdf (table on PDF page 2).
- CME weekly/EOM FAQ, questions 4, 6–8: https://www.cmegroup.com/trading/equity-index/weekly-eom-options-faq.html
- CME Tuesday/Thursday FAQ, questions 1, 4–8: https://www.cmegroup.com/articles/faqs/e-mini-s-p-500-tuesday-and-thursday-options-frequently-asked-questions.html
- Databento definition schema: https://databento.com/docs/schemas-and-data-formats/instrument-definitions
- Databento contract-size conventions and caveats: https://databento.com/docs/examples/instrument-definitions/contract-notional
- Databento MBP-1: https://databento.com/docs/schemas-and-data-formats/mbp-1
- Databento flags/actions: https://databento.com/docs/standards-and-conventions/common-fields-enums-types
