# Options v2 freshness recovery — 26 October 2026

The first Cloud Shell launch stopped before any option downloads. Its report records zero receipts and zero paid option requests. One cached batch estimate crossed the six-hour freshness limit by about two seconds while the runner prepared the first request.

This patch refreshes the remaining plan ten minutes early, then checks the entire remaining set again. It allows at most three refresh sweeps if timestamps continue to age. It preserves the original six-hour request rule, budget caps, frozen query scope and disk guard. Existing estimates and the zero-request ledger are retained.

The attached release is designed to install only over the reviewed zero-request checkpoint. It backs up the affected files and handles interruption while committing the small set of updated source/identity files. Reinstalling after later receipts exist leaves them untouched. The disk report is read-only.

The full futures report, option inventories and review outputs are intentionally excluded from this source-control commit. They remain in the user's local Cloud Shell checkpoint and the separately delivered recovery ZIP.

## Validation

Five targeted tests passed: near-expiry early refresh, aging while a refresh sweep is in progress, bounded retries, unchanged six-hour boundary, and guarded install/reinstall that preserves later receipts. No live API calls were made. Cloud Shell had SciPy 1.18.1 installed after the launcher's offline test caught it missing.

## Cloud Shell handoff

The full fix ZIP remains the easiest way to transfer the installer and disk report. Run its README instructions from the existing project home, then return the generated disk report before resuming acquisition. No data cleanup or paid request is triggered by this patch.
