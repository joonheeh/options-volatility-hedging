"""One fixed, authorized Databento definition request; candidate inventory only."""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import gzip
import hashlib
import json
import math
import zipfile
from collections import Counter

QUERY = dict(dataset="GLBX.MDP3", schema="definition", symbols="ALL_SYMBOLS",
             stype_in="raw_symbol", start="2024-01-02T00:00:00Z",
             end="2024-01-03T00:00:00Z")


def acquire(client, destination, maximum):
    if not math.isfinite(maximum) or maximum <= 0:
        raise ValueError("Use a finite positive estimate limit")
    if destination.exists():
        print("Reusing existing definitions; no download request sent.")
        return None
    estimate = float(client.metadata.get_cost(**QUERY))
    if not math.isfinite(estimate) or estimate < 0 or estimate > maximum:
        raise ValueError(f"Download stopped: estimate ${estimate:.6f} exceeds limit ${maximum:.2f}, or is invalid")
    print(f"Fresh request estimate: ${estimate:.6f}; downloading this fixed request.", flush=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".partial")
    if partial.exists():
        raise ValueError(f"Partial file exists: {partial}. Inspect it before retrying")
    client.timeseries.get_range(**QUERY, path=str(partial))
    if not partial.exists() or partial.stat().st_size == 0:
        raise ValueError("No data file written; stop and inspect the request")
    partial.rename(destination)
    return estimate


def main():
    import databento as db
    import pandas as pd
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-estimated-cost", type=float, default=1.0)
    args = parser.parse_args()
    raw = Path("data/raw/glbx_2024-01-02_definitions.dbn")
    estimate = acquire(db.Historical(), raw, args.max_estimated_cost)
    out = Path("outputs"); out.mkdir(exist_ok=True)
    candidate = out / "es_candidate_definitions.csv.gz"
    asset_counts, group_counts = Counter(), Counter()
    rows = selected = 0; columns = []
    store = db.DBNStore.from_file(raw)
    with gzip.open(candidate, "wt", newline="") as sink:
        wrote_header = False
        for chunk in store.to_df(count=50000):
            columns = list(chunk.columns)
            rows += len(chunk)
            mask = pd.Series(False, index=chunk.index)
            for field in ("asset", "underlying", "security_group"):
                if field in chunk:
                    values = chunk[field].astype("string").str.strip()
                    mask |= values.eq("ES").fillna(False)
            for field in ("raw_symbol", "symbol", "underlying"):
                if field in chunk:
                    values = chunk[field].astype("string").str.strip()
                    mask |= values.str.startswith(("ES", "EW"), na=False)
            if "asset" in chunk:
                asset_counts.update(chunk["asset"].astype(str))
            if "security_group" in chunk:
                group_counts.update(chunk["security_group"].astype(str))
            subset = chunk.loc[mask]
            selected += len(subset)
            subset.to_csv(sink, index=True, header=not wrote_header)
            wrote_header = True
    digest = hashlib.sha256()
    with raw.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    report = dict(created_at_utc=datetime.now(timezone.utc).isoformat(), query=QUERY,
                  fresh_estimated_usd=estimate, maximum_estimated_usd=args.max_estimated_cost,
                  raw_bytes=raw.stat().st_size, raw_sha256=digest.hexdigest(),
                  definition_rows=rows, candidate_rows=selected, columns=columns,
                  top_assets=asset_counts.most_common(30),
                  top_security_groups=group_counts.most_common(30),
                  selection="Candidate heuristic: exact ES asset/underlying/group, or ES/EW prefix in raw_symbol/symbol/underlying. Includes possible spreads; not a verified universe.",
                  note="Estimate limit is not a provider-enforced billing cap. Credit balance and actual debit not checked. No quote data downloaded.")
    inventory = out / "definition_inventory.json"
    inventory.write_text(json.dumps(report, indent=2) + "\n")
    bundle = out / "definition_review.zip"
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(candidate, candidate.name)
        archive.write(inventory, inventory.name)
    print(f"Saved {rows:,} definition rows; {selected:,} candidate rows.")
    print(f"Return {bundle} ({bundle.stat().st_size / 1024 / 1024:.2f} MiB).")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Provider exceptions may contain request/auth details: show class only.
        if isinstance(exc, (ValueError, FileNotFoundError)):
            print(f"Stopped: {exc}")
        else:
            print(f"Stopped ({type(exc).__name__}). Send this error class; do not send credentials.")
        raise SystemExit(1)
