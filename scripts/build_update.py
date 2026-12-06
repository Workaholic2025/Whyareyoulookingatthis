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


def ensure_list(value):
    """Convert old single-dict format into a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and "date" in value:
        return [value]
    return []


def main():
    # Load existing file if it exists
    if UPDATE_FILE.exists():
        payload = json.loads(UPDATE_FILE.read_text())
    else:
        payload = {
            "u": {},
            "prev": None,
            "etfs": {},
            "macros": {},
            "updated": None,
            "note": "Single drag-and-drop file. New months are added while previous data is kept."
        }

    live_u = payload.get("u", {}) or {}
    etf_history = payload.get("etfs", {}) or {}
    macro_history = payload.get("macros", {}) or {}

    # Make sure every ETF entry is a list
    for name in list(etf_history.keys()):
        etf_history[name] = ensure_list(etf_history[name])

    for key in list(macro_history.keys()):
        macro_history[key] = ensure_list(macro_history[key])

    # ----- Load newest downloads -----
    etf_path = OUTPUT_DIR / "etfs_latest.json"
    macro_path = OUTPUT_DIR / "macros_latest.json"

    newest_etfs = {}
    if etf_path.exists():
        newest_etfs = json.loads(etf_path.read_text()).get("etfs", {}) or {}

    newest_macros = {}
    if macro_path.exists():
        newest_macros = json.loads(macro_path.read_text()) or {}

    # ----- Merge ETF prices -----
    for name, info in newest_etfs.items():
        if not isinstance(info, dict) or "date" not in info:
            continue

        date = info["date"]
        price = info["adj_close"]

        if name not in etf_history:
            etf_history[name] = []

        # Add only if this date is not already present
        if not any(isinstance(x, dict) and x.get("date") == date for x in etf_history[name]):
            etf_history[name].append({"date": date, "adj_close": price})
            etf_history[name].sort(key=lambda x: x.get("date", ""))

        # Update live section for the game
        try:
            y, m = map(int, date[:7].split("-"))
            idx = str(month_index(y, m))
            live_u.setdefault(idx, {})
            if name == "GSPC":
                live_u[idx]["p"] = price
            if name == "TLT":
                live_u[idx]["t"] = price
        except Exception:
            pass

    # ----- Merge macros -----
    def add_macro(key, date, value, live_key=None):
        if not date:
            return
        if key not in macro_history:
            macro_history[key] = []

        if not any(isinstance(x, dict) and x.get("date") == date for x in macro_history[key]):
            macro_history[key].append({"date": date, "value": value})
            macro_history[key].sort(key=lambda x: x.get("date", ""))

        if live_key:
            try:
                y, m = map(int, date[:7].split("-"))
                idx = str(month_index(y, m))
                live_u.setdefault(idx, {})[live_key] = value
            except Exception:
                pass

    if isinstance(newest_macros.get("FEDFUNDS"), dict):
        d = newest_macros["FEDFUNDS"]
        add_macro("FEDFUNDS", d.get("date"), d.get("value"), live_key="f")

    if isinstance(newest_macros.get("WALCL"), dict):
        d = newest_macros["WALCL"]
        add_macro("WALCL", d.get("date"), d.get("value"), live_key="b")

    if isinstance(newest_macros.get("FINRA_MARGIN_DEBT"), dict):
        d = newest_macros["FINRA_MARGIN_DEBT"]
        add_macro("FINRA_MARGIN_DEBT", d.get("date"), d.get("value"))

    if newest_macros.get("FINRA_MARGIN_YOY") is not None and isinstance(newest_macros.get("FINRA_MARGIN_DEBT"), dict):
        d = newest_macros["FINRA_MARGIN_DEBT"]
        add_macro("FINRA_MARGIN_YOY", d.get("date"), newest_macros["FINRA_MARGIN_YOY"], live_key="m")

    # ----- Save -----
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
