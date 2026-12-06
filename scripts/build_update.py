#!/usr/bin/env python3
"""
Combine the latest ETF + macro files into one drag-and-drop JSON.
Keeps all previous months and only adds/updates the newest data.
"""

import json
from datetime import datetime
from pathlib import Path

OUTPUT_DIR = Path("data")
UPDATE_FILE = OUTPUT_DIR / "market_timing_update.json"


def month_index(year, month):
    return (year - 1954) * 12 + (month - 1)


def main():
    # Load existing file if it exists (this is how we keep history)
    if UPDATE_FILE.exists():
        payload = json.loads(UPDATE_FILE.read_text())
    else:
        payload = {
            "u": {},
            "prev": None,
            "etfs": {},
            "macros": {},
            "updated": None,
            "note": "Single drag-and-drop file for the Blind Market Timing game. History is kept and new months are added."
        }

    live_u = payload.get("u", {})
    etf_history = payload.get("etfs", {})
    macro_history = payload.get("macros", {})

    # ----- Load newest downloads -----
    etf_path = OUTPUT_DIR / "etfs_latest.json"
    macro_path = OUTPUT_DIR / "macros_latest.json"

    if etf_path.exists():
        newest_etfs = json.loads(etf_path.read_text()).get("etfs", {})
    else:
        newest_etfs = {}

    if macro_path.exists():
        newest_macros = json.loads(macro_path.read_text())
    else:
        newest_macros = {}

    # ----- Merge ETF prices into history + live_u -----
    for name, info in newest_etfs.items():
        date = info["date"]
        price = info["adj_close"]

        # Keep growing history
        if name not in etf_history:
            etf_history[name] = []
        # Avoid duplicate dates
        if not any(x["date"] == date for x in etf_history[name]):
            etf_history[name].append({"date": date, "adj_close": price})
            etf_history[name].sort(key=lambda x: x["date"])

        # Update the live section the game uses
        y, m = map(int, date[:7].split("-"))
        idx = str(month_index(y, m))
        live_u.setdefault(idx, {})
        if name == "GSPC":
            live_u[idx]["p"] = price
        if name == "TLT":
            live_u[idx]["t"] = price

    # ----- Merge macros -----
    def add_macro(key, date, value, live_key=None):
        if key not in macro_history:
            macro_history[key] = []
        if not any(x["date"] == date for x in macro_history[key]):
            macro_history[key].append({"date": date, "value": value})
            macro_history[key].sort(key=lambda x: x["date"])

        if live_key and date:
            y, m = map(int, date[:7].split("-"))
            idx = str(month_index(y, m))
            live_u.setdefault(idx, {})[live_key] = value

    if newest_macros.get("FEDFUNDS"):
        d = newest_macros["FEDFUNDS"]
        add_macro("FEDFUNDS", d["date"], d["value"], live_key="f")

    if newest_macros.get("WALCL"):
        d = newest_macros["WALCL"]
        add_macro("WALCL", d["date"], d["value"], live_key="b")

    if newest_macros.get("FINRA_MARGIN_DEBT"):
        d = newest_macros["FINRA_MARGIN_DEBT"]
        add_macro("FINRA_MARGIN_DEBT", d["date"], d["value"])

    if newest_macros.get("FINRA_MARGIN_YOY") is not None and newest_macros.get("FINRA_MARGIN_DEBT"):
        d = newest_macros["FINRA_MARGIN_DEBT"]
        yoy = newest_macros["FINRA_MARGIN_YOY"]
        add_macro("FINRA_MARGIN_YOY", d["date"], yoy, live_key="m")

    # ----- Write the growing file -----
    payload = {
        "u": live_u,
        "prev": None,
        "etfs": etf_history,
        "macros": macro_history,
        "updated": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "note": "Single drag-and-drop file. New months are added while previous data is kept."
    }

    with open(UPDATE_FILE, "w") as f:
        json.dump(payload, f, indent=2)

    print(f"Updated → {UPDATE_FILE}")
    print(f"Total months in live data: {len(live_u)}")


if __name__ == "__main__":
    main()
