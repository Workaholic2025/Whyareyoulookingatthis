#!/usr/bin/env python3
"""Combine the latest ETF + macro files into one drag-and-drop JSON."""

import json
from datetime import datetime
from pathlib import Path

OUTPUT_DIR = Path("data")

def month_index(year, month):
    return (year - 1954) * 12 + (month - 1)

def main():
    etfs = {}
    macros = {}

    etf_path = OUTPUT_DIR / "etfs_latest.json"
    macro_path = OUTPUT_DIR / "macros_latest.json"

    if etf_path.exists():
        etfs = json.loads(etf_path.read_text()).get("etfs", {})
    if macro_path.exists():
        macros = json.loads(macro_path.read_text())

    live_u = {}

    # S&P and TLT
    if "GSPC" in etfs:
        d = etfs["GSPC"]["date"]
        y, m = map(int, d[:7].split("-"))
        live_u.setdefault(str(month_index(y, m)), {})["p"] = etfs["GSPC"]["adj_close"]

    if "TLT" in etfs:
        d = etfs["TLT"]["date"]
        y, m = map(int, d[:7].split("-"))
        live_u.setdefault(str(month_index(y, m)), {})["t"] = etfs["TLT"]["adj_close"]

    # Macros
    if macros.get("FEDFUNDS"):
        d = macros["FEDFUNDS"]["date"]
        y, m = map(int, d[:7].split("-"))
        live_u.setdefault(str(month_index(y, m)), {})["f"] = macros["FEDFUNDS"]["value"]

    if macros.get("WALCL"):
        d = macros["WALCL"]["date"]
        y, m = map(int, d[:7].split("-"))
        live_u.setdefault(str(month_index(y, m)), {})["b"] = macros["WALCL"]["value"]

    if macros.get("FINRA_MARGIN_YOY") is not None and macros.get("FINRA_MARGIN_DEBT"):
        d = macros["FINRA_MARGIN_DEBT"]["date"]
        y, m = map(int, d[:7].split("-"))
        live_u.setdefault(str(month_index(y, m)), {})["m"] = macros["FINRA_MARGIN_YOY"]

    payload = {
        "u": live_u,
        "prev": None,
        "etfs": etfs,
        "macros": {
            "FEDFUNDS": macros.get("FEDFUNDS"),
            "WALCL": macros.get("WALCL"),
            "FINRA_MARGIN_DEBT": macros.get("FINRA_MARGIN_DEBT"),
            "FINRA_MARGIN_YOY": macros.get("FINRA_MARGIN_YOY"),
        },
        "updated": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "note": "Single drag-and-drop file for the Blind Market Timing game."
    }

    out = OUTPUT_DIR / "market_timing_update.json"
    with open(out, "w") as f:
        json.dump(payload, f, indent=2)
    print(f"Created → {out}")


if __name__ == "__main__":
    main()
