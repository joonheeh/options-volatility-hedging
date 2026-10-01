"""Fixed Jan-2-2024 ES data-quality pilot. No model performance inference."""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import gzip
import hashlib
import json
import math
import zipfile

import numpy as np
import pandas as pd

START = "2024-01-02T20:20:00Z"
END = "2024-01-02T21:00:00Z"
SELECT = pd.Timestamp("2024-01-02T20:30:00Z")
EXPIRIES = ["2024-01-19", "2024-01-31", "2024-02-16"]


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n")


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def query(symbols):
    return dict(dataset="GLBX.MDP3", schema="mbp-1", stype_in="instrument_id",
                symbols=[str(x) for x in symbols], start=START, end=END)


class Acquisition:
    def __init__(self, client, root, maximum):
        if not math.isfinite(maximum) or maximum <= 0:
            raise ValueError("Use a finite positive estimate limit")
        self.client, self.root, self.maximum = client, root, maximum
        self.used = 0.0
        self.receipts = []
        root.mkdir(parents=True, exist_ok=True)

    def get(self, label, request):
        path = self.root / (label + ".dbn")
        receipt_path = self.root / (label + ".receipt.json")
        partial = self.root / (label + ".partial.dbn")
        if path.exists():
            if not receipt_path.exists():
                raise ValueError(f"Existing data lacks receipt: {path}; stop for inspection")
            receipt = json.loads(receipt_path.read_text())
            if receipt["query"] != request or receipt["sha256"] != sha256(path):
                raise ValueError("Existing pilot data do not match request or checksum")
            print(f"Reusing {label}; no download request.", flush=True)
        else:
            if partial.exists() or receipt_path.exists():
                raise ValueError(f"Unfinished acquisition for {label}; stop for inspection")
            estimate = float(self.client.metadata.get_cost(**request))
            if not math.isfinite(estimate) or estimate < 0:
                raise ValueError("Invalid provider estimate")
            print(f"{label}: fresh estimate ${estimate:.6f}", flush=True)
            if self.used + estimate > self.maximum:
                raise ValueError(f"Pilot estimate would exceed ${self.maximum:.2f}; no further download")
            receipt = dict(query=request, estimated_usd=estimate,
                           requested_at_utc=datetime.now(timezone.utc).isoformat(),
                           status="request_started", note="Estimate, not actual account debit")
            # Record the attempt before the billable call, so interrupted runs do not silently retry.
            write_json(receipt_path, receipt)
            self.client.timeseries.get_range(**request, path=str(partial))
            if not partial.exists() or not partial.stat().st_size:
                raise ValueError("No nonempty data file returned")
            receipt.update(status="complete", sha256=sha256(partial), bytes=partial.stat().st_size)
            partial.rename(path)
            write_json(receipt_path, receipt)
        self.used += float(receipt["estimated_usd"])
        if self.used > self.maximum:
            raise ValueError("Existing pilot estimated total exceeds current limit")
        self.receipts.append(receipt)
        return path


def select_anchor(frame):
    """Latest completed event BEFORE selection, then validate; never backfill a bad latest state."""
    if not frame.index.is_monotonic_increasing:
        raise ValueError("Futures rows are out of receive-time order")
    prior = frame.loc[(frame.index < SELECT) & ((frame["flags"].astype(int) & 128) != 0)]
    if prior.empty:
        raise ValueError("No completed futures event before selection time")
    row = prior.iloc[-1]
    b, a = float(row.bid_px_00), float(row.ask_px_00)
    if int(row.instrument_id) != 17077 or int(row.publisher_id) != 1:
        raise ValueError("Unexpected futures identifier/publisher")
    if int(row["flags"]) & (32 | 8 | 4):
        raise ValueError("Latest futures event is a snapshot or has a data-quality flag")
    age = (SELECT - prior.index[-1]).total_seconds()
    if not (math.isfinite(b) and math.isfinite(a) and 0 < b < a and a-b <= 1
            and row.bid_sz_00 > 0 and row.ask_sz_00 > 0 and 0 <= age <= 5):
        raise ValueError("Latest futures state fails the pilot anchor check")
    # Event age is only used for strike selection here; it is NOT a quote-update-age measurement.
    return (b+a)/2, dict(ts_recv=str(prior.index[-1]), bid=b, ask=a, event_age_seconds=age)


def choose_contracts(definitions, forward):
    d = definitions.copy()
    d["ts_recv"] = pd.to_datetime(d.ts_recv, utc=True, format="mixed")
    d["expiration"] = pd.to_datetime(d.expiration, utc=True, format="mixed")
    if not d.instrument_id.is_unique or (d.ts_recv > SELECT).any():
        raise ValueError("Candidate definitions must be unique and known by selection")
    if not (d.underlying_id.eq(17077) & d.underlying.eq("ESH4")
            & d.cfi.isin(["OCEFPS", "OPEFPS"]) & d.instrument_class.isin(["C", "P"])
            & d.unit_of_measure_qty.eq(50) & d.currency.eq("USD")
            & d.exchange.eq("XCME") & d.leg_count.eq(0)
            & d.security_type.eq("OOF") & d.asset.isin(["EW", "EW3"])).all():
        raise ValueError("Candidate contract terms failed validation")
    parts = []
    for expiry in EXPIRIES:
        sub = d[d.expiration.eq(pd.Timestamp(expiry + "T21:00:00Z"))]
        paired = sub.groupby("strike_price").instrument_class.agg(lambda v: set(v) == {"C", "P"})
        strikes = np.sort(paired[paired].index.to_numpy(float))
        strikes = strikes[(strikes > 0) & (np.abs(np.log(strikes/forward)) <= .07)]
        if len(strikes) < 21:
            raise ValueError(f"Insufficient nearby paired strikes for {expiry}")
        targets = np.linspace(-.06, .06, 21)
        selected = sorted(set(float(strikes[np.argmin(np.abs(np.log(strikes/forward)-k))]) for k in targets))
        if len(selected) < 15:
            raise ValueError("Too few distinct pilot strikes after nearest-strike mapping")
        part = sub[sub.strike_price.isin(selected)]
        if part.duplicated(["strike_price", "instrument_class"]).any():
            raise ValueError("Ambiguous option contract at a strike")
        parts.append(part)
    return pd.concat(parts).sort_values(["expiration", "strike_price", "instrument_class"])


def export_csv(db, path, output):
    counts = {}; rows = 0; header = True
    with gzip.open(output, "wt", newline="") as stream:
        for chunk in db.DBNStore.from_file(path).to_df(count=50000):
            chunk.to_csv(stream, index=True, header=header)
            header = False; rows += len(chunk)
            for instrument, n in chunk.instrument_id.value_counts().items():
                key = str(instrument); counts[key] = counts.get(key, 0) + int(n)
    return dict(rows=rows, rows_by_instrument=counts, csv_bytes=output.stat().st_size)


def main():
    import databento as db
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-estimated-cost", type=float, default=5.0)
    args = parser.parse_args()
    out = Path("outputs/pilot_2024-01-02"); out.mkdir(parents=True, exist_ok=True)
    report = dict(purpose="Data-quality pilot, not a hedging result", start=START, end=END,
                  selection_time=str(SELECT), observation_time="2024-01-02T20:45:00Z",
                  planned_execution_time="2024-01-02T20:46:00Z",
                  estimate_limit_usd=args.max_estimated_cost,
                  note="Estimate limit is not a provider-enforced billing cap. No account balance checked.")
    client = db.Historical()
    condition = client.metadata.get_dataset_condition(dataset="GLBX.MDP3",
                    start_date="2024-01-02", end_date="2024-01-02")
    report["dataset_condition"] = condition
    write_json(out / "pilot_report.json", report)
    if not condition or any(row.get("condition") != "available" for row in condition):
        raise ValueError("Dataset condition is not available; return outputs/pilot_2024-01-02/pilot_report.json")
    acquisition = Acquisition(client, Path("data/raw/pilot_2024-01-02"), args.max_estimated_cost)
    future = acquisition.get("esh4", query([17077]))
    frame = db.DBNStore.from_file(future).to_df()
    forward, anchor = select_anchor(frame)
    del frame
    definitions = pd.read_csv("config/pilot_contract_candidates.csv.gz", low_memory=False)
    selected = choose_contracts(definitions, forward)
    selected.to_csv(out / "selected_contracts.csv", index=False)
    report.update(forward_anchor=forward, anchor_event=anchor, option_contracts=len(selected),
                  query_options=query(selected.instrument_id.astype(int).tolist()),
                  acquisition_receipts=acquisition.receipts)
    write_json(out / "pilot_report.json", report)
    options = acquisition.get("options", report["query_options"])
    report["acquisition_receipts"] = acquisition.receipts
    report["total_estimated_usd"] = acquisition.used
    report["futures_export"] = export_csv(db, future, out / "futures_mbp1.csv.gz")
    report["options_export"] = export_csv(db, options, out / "options_mbp1.csv.gz")
    present = set(report["options_export"]["rows_by_instrument"])
    report["requested_ids_without_records"] = sorted(set(selected.instrument_id.astype(str)) - present)
    write_json(out / "pilot_report.json", report)
    bundle = Path("outputs/pilot_review.zip")
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ["pilot_report.json", "selected_contracts.csv", "futures_mbp1.csv.gz", "options_mbp1.csv.gz"]:
            z.write(out / name, name)
    print(f"Pilot complete. Return {bundle} ({bundle.stat().st_size/1024**2:.2f} MiB).")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if isinstance(exc, (ValueError, FileNotFoundError)):
            print(f"Stopped: {exc}")
        else:
            print(f"Stopped ({type(exc).__name__}); report this class without credentials.")
        raise SystemExit(1)
