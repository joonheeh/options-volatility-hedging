# Completed options-volatility hedging evaluation (v2.2)

The evaluation and audit are finished. This is a coverage-limited research result, not a claim that SSVI is generally superior. Read RESEARCH_NOTE.md and RESULTS_SUMMARY.json first.

All 775 quote batches and five analysis variants completed. The +5% call target failed the frozen coverage gate (19 windows, including only two in 2026 Q1), so the primary aggregate remains withheld. Better SSVI price fit did not establish better sticky-strike hedging than own-IV. A descriptive sticky-log-moneyness variance advantage is dominated by April 7–14, 2025 and reverses when that window is omitted.

## What is stored here

- pipeline/: exact final mathematical, acquisition, compaction, replay and scoring source plus tests. Core pricing/fitting/ledger code is preserved.
- ORIGINAL_V2_DESIGN.md: earlier design; subsequent expanded/frozen selections are in the verified review ZIP's source/evidence. The final design and exceptions are documented in RESEARCH_NOTE.md.
- acquisition_history/: historical definitions/discovery/preflight/futures algorithms and tests; not recovery patches. ARCHIVES.json identifies original packages needed for their historical configuration/evidence dependencies.
- reproduce.py: safe offline replay from the completed dataset, validating source, scope and all compact-export hashes before recalibration.
- audit.py: numerical delta/P&L attribution audit from the completed ZIP. Run in a separate output directory.
- requirements.txt: recorded production package versions, not a full transitive environment lock.

## Exact reproduction requires the retained data artifact

Market data, compact exports, per-day fits and operational checkpoints are deliberately not committed. Keep evaluation_v22_options_review 8.zip separately; DATA_MANIFEST.json records its SHA256 and ChatGPT Library identifier. It contains all frozen inputs needed for replay. A Git clone alone cannot recreate the empirical results without those data. GitHub is not a backup of Cloud Shell data.

With Python 3.12 and the dependencies installed:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r research/v22/requirements.txt
python research/v22/reproduce.py '/path/to/evaluation_v22_options_review 8.zip' --workdir work/v22
```

The replay starts with no cached fits, uses existing paid compact quotes, and makes no API calls. Outputs go to work/v22/data/analysis. It deliberately refuses an existing work directory. Numerical optimizer results may differ slightly across environments; frozen coverage and qualitative findings must be reviewed, not silently forced to match.

For validation without recalibration:

```bash
python research/v22/reproduce.py '/path/to/evaluation_v22_options_review 8.zip' --workdir work/check --prepare-only
python -m unittest discover -s work/check/source/tests -v
python work/check/source/tests/verify_sdk.py
```

For the forensic audit:

```bash
mkdir -p work/audit
cd work/audit
../../.venv/bin/python ../../research/v22/audit.py '/path/to/evaluation_v22_options_review 8.zip'
```

## Acquisition history and future work

The paid workflow was definitions → entry discovery → expansion preflight → frozen discovery → futures/batch partitioning → option quotes → offline replay. Historical stage code is included to preserve the algorithms; the archived configuration and checkpoint inputs are not duplicated. Restore the corresponding original archive (hashes in acquisition_history/ARCHIVES.json) to reproduce an earlier stage. Do not execute historical paid launchers just to reproduce this completed study.

Final run.py is a checkpoint-bound historical runner, including exact interrupted-charge reservations. It is not a fresh-account acquisition launcher. A new paid study needs a separate prospective design, credentials, fresh cost estimates and environment setup. Do not erase receipts or bypass identity checks. Never commit Databento keys or .env files.

Research is complete for this evaluation. New confirmatory evidence would be a separate phase. No further downloads are necessary to read, audit or reproduce the completed result from its retained artifact.
