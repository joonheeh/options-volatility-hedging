# Databento handoff and next data gate

Status, 30 September 2026: no API credential in this workspace, no authenticated metadata estimate, no historical downloads, no credit consumed, no purchase. The user reports $100 credit and permits less than $50 additional spending if needed. Actual account expiry/eligibility remains unverified.

## One material specification correction

The inspected [Databento BBO schema](https://databento.com/docs/schemas-and-data-formats/bbo) states that BBO-1m `ts_recv` is the interval-end timestamp and `ts_event` is the last trade's event time. Trades can cause records with carried-forward quotes. Therefore neither field is a reliable last-BBO-update timestamp. An unchanged quote is not automatically stale, and a new interval record is not automatically fresh.

The strict primary freshness test requires event-level reconstruction, or a separately verified timestamp source. Price an MBP-1 extract around the daily decision window, including preceding state. A sampled BBO study remains possible but must be explicitly described as unable to implement the same age filter. Never rename a BBO trade timestamp to `quote_time`. This correction takes precedence over any earlier suggestion that minute records alone might suffice for strict quote-age checks.

Our `quotes.snapshot` helper consumes already reconstructed quote states. It does not decode Databento messages, sentinels, flags, or exchanges' book-update semantics. An actual adapter remains to be implemented and checked against a real sample. Invalid latest states remain invalid; they are not replaced by older convenient quotes.

## Run the non-purchasing cost probe

Unzip the project into your existing cloud or local Python workspace and change into `options_hedging`. Use a virtual environment. Install the research packages with `python -m pip install -r requirements.txt`. The optional metadata script additionally needs `python -m pip install databento`.

The script uses the existing `DATABENTO_API_KEY` environment variable. Keep the key in your environment; return only the output JSON, never the key.

Offline validation, no network request:

```bash
python scripts/estimate_data_cost.py config/definitions_probe.json
```

Authenticated metadata estimate, still no data download or purchase:

```bash
python scripts/estimate_data_cost.py config/definitions_probe.json --query --output outputs/cost_estimates.json
```

This estimates **one UTC day of definitions across GLBX.MDP3**, a discovery step. It is not an options-data price or a quote for the full project. The probe explicitly limits broad definition discovery to one day. After the discovery cost is known, obtain definitions through a separately reviewed request, identify actual European ES families and their underlying IDs, then quote a narrow one-session option/futures pilot. Do not assume `ES.OPT` includes the required European weekly families: the inspected documentation uses it as a quarterly-options example.

The estimator calls only `metadata.get_cost`. It has no time-series, batch submission or subscription methods. Mock-client tests verify this restriction; successful mock estimates are not provider quotes. Live integration is untested here because credentials and the optional SDK are absent.

The [metadata API documentation](https://databento.com/docs/api-reference-historical/metadata/metadata-get-cost) notes estimates can be inaccurate for intervals not in ten-minute multiples, and definition estimates require full-day multiples. The probe uses exactly one UTC day. Requested quotes should include explicit symbols, schema, inclusive start and exclusive end, and no continuous futures.

## Acquisition order

1. Check credit expiry and balance in the account.
2. Estimate the one-day definition request; allocate a provisional maximum of $10 credit for discovery plus the pilot, not an expected price.
3. Inspect acquired definitions for European exercise, premium convention, exact expiry, multiplier, strike scale and underlying futures mapping.
4. Quote and acquire one session of selected option/futures MBP-1; reconstruct states and hand-check three contract observations. Include status messages or other needed reference fields in the acquisition quote if reconstruction requires them.
5. Expand to twenty sessions, then decide whether quote availability supports the research universe and filters.
6. Price 12- and 24-month extracts. Prefer fewer daily observations and narrower chains over losing calendar coverage. Preserve a credit reserve for corrections; optional cash remains uncommitted.

All date selection remains chronological. Initial pilot data are from the development period, not the untouched 2025 test. Do not choose a pilot date or strike range because later hedge results look favorable. Maturity/strike selection uses information known at each decision time.

## What is still required before an empirical result

The exchange/provider adapter, verified historical definitions, live quote-state semantics, official settlement inputs, rates, actual calendar handling, five-day real-data replay, fitted-model fallback statistics, sample-attrition analysis and untouched test run. Synthetic tests do not replace any of these gates.
