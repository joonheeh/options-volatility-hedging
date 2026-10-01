"""Databento metadata only. This file contains no download or purchase call.

Default: validate and print requests offline.
--query: call metadata.get_cost, using DATABENTO_API_KEY from the environment.
Prices are request estimates, NOT remaining credit or all-in billing quotes.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timezone


def validate_manifest(doc):
    requests=doc.get("requests")
    if not isinstance(requests,list) or not requests:
        raise ValueError("Provide a nonempty requests list")
    names=set()
    allowed={"dataset","schema","symbols","stype_in","start","end"}
    cleaned=[]
    for item in requests:
        label=item.get("label")
        if not isinstance(label,str) or not label or label in names:
            raise ValueError("Each request needs a unique nonempty label")
        names.add(label)
        q=item.get("query",{})
        if set(q)!=allowed or q["dataset"]!="GLBX.MDP3":
            raise ValueError("Explicit GLBX.MDP3 request with all six query fields required")
        if q["schema"] not in ["definition","bbo-1m","mbp-1","statistics"]:
            raise ValueError("Schema outside initial project scope")
        if q["stype_in"] not in ["raw_symbol","instrument_id","parent"]:
            raise ValueError("Explicit-contract symbology required; no continuous series")
        symbols=q["symbols"]
        if symbols=="ALL_SYMBOLS":
            if q["schema"]!="definition": raise ValueError("Broad quote requests prohibited")
        elif not isinstance(symbols,list) or not symbols or any(not isinstance(s,(str,int)) for s in symbols):
            raise ValueError("Use explicit symbols, or ALL_SYMBOLS only for definitions")
        elif any(str(s) in ["","ALL_SYMBOLS"] or "<" in str(s) or "TODO" in str(s) for s in symbols):
            raise ValueError("Resolve actual symbols before estimation")
        a,b=[datetime.fromisoformat(q[x].replace("Z","+00:00")) for x in ["start","end"]]
        if a.tzinfo is None or b.tzinfo is None or b<=a:
            raise ValueError("Use ordered timezone-aware endpoints")
        if symbols=="ALL_SYMBOLS" and (b-a).total_seconds()>86400:
            raise ValueError("Broad definition probe limited to one day")
        cleaned.append((label,q))
    return cleaned


def main(argv=None, client=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    p.add_argument("--query",action="store_true",help="Query metadata estimates; no data purchase")
    p.add_argument("--output",type=Path,default=Path("outputs/cost_estimates.json"))
    args=p.parse_args(argv)
    doc=json.loads(args.manifest.read_text()); requests=validate_manifest(doc)
    if not args.query:
        print(json.dumps({"mode":"offline validation only","requests":[{"label":x,"query":q} for x,q in requests]},indent=2))
        return 0
    if client is None:
        if not os.environ.get("DATABENTO_API_KEY"):
            raise ValueError("Set DATABENTO_API_KEY in your own environment; do not paste it into chat")
        try:
            import databento as db
        except ImportError:
            raise ValueError("Install optional databento package in your environment") from None
        client=db.Historical()
    estimates=[]
    for label,q in requests:
        try:
            cost=float(client.metadata.get_cost(**q))
        except Exception as exc:
            # Do not print arbitrary provider exception text, which could contain
            # request/authentication details. No automatic retry/download.
            raise RuntimeError(f"Metadata estimate failed for {label} ({type(exc).__name__})") from None
        if not 0<=cost<float("inf"):
            raise ValueError("Invalid cost estimate")
        estimates.append({"label":label,"estimated_usd":cost,"query":q})
    output={"queried_at_utc":datetime.now(timezone.utc).isoformat(),"mode":"metadata only",
            "estimates":estimates,"sum_estimated_usd":sum(x["estimated_usd"] for x in estimates),
            "credits_checked":False,"downloaded":False,
            "note":"Only listed requests priced; NOT a quote for the whole project. No time-series request was sent."}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(output,indent=2)+"\n")
    print(json.dumps(output,indent=2))
    return 0


if __name__=="__main__":
    try: sys.exit(main())
    except (ValueError,RuntimeError,OSError,json.JSONDecodeError) as e:
        print(f"Stopped: {e}",file=sys.stderr); sys.exit(1)
