# Run the quote pilot

Download Options_Pilot_Step_2026-10-01.zip and upload it to your Cloud Shell home directory. Then:

```bash
cd ~/options_hedging
unzip -n ~/Options_Pilot_Step_2026-10-01.zip
source .venv/bin/activate
python -m unittest discover -s tests -p 'test_pilot_download.py' -v
python scripts/download_pilot.py --max-estimated-cost 5
cloudshell download outputs/pilot_review.zip
```

Run the download command only after the four pilot tests report OK. Your existing Databento environment variable is used. Return the generated pilot_review.zip, without credentials. If the script stops, send its exact printed message. If the dataset-condition check stops it, also return `outputs/pilot_2024-01-02/pilot_report.json`. Stop after an error rather than running the following download command on stale output.

The script makes two fixed-window MBP-1 requests, one for ESH4 and one for the selected options. It spends against the already authorized credit, subject to the cumulative $5 request-estimate gate. It does not buy a long historical extract. The actual estimate is unknown until you run it. Data are reused after success; interrupted acquisitions stop for inspection instead of silently incurring another request.

The patch does not modify your original pricing/hedging modules. Its `.gitignore` and `docs/GITHUB_SETUP.md` provide the next GitHub setup step.
