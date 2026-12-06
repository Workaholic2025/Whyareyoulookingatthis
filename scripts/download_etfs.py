#!/usr/bin/env python3
"""Download latest monthly prices for the ETFs used in the game."""

import json
import time
from datetime import datetime
from pathlib import Path

import requests

OUTPUT_DIR = Path("data")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

SYMBOLS = {
    "GSPC": "^GSPC",
    "VOO": "VOO",
    "SSO": "SSO",
    "SPXL": "SPXL",
    "TLT": "TLT",
    "UBT": "UBT",
    "TMF": "TMF",
    "SGOV": "SGOV",
}

def last_month_end(symbol: str):
    """Return (YYYY-MM-DD, adj_close) for the most recent month-end."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": "1d", "range": "3mo", "events": "history", "includeAdjustedClose": "true"}
    r = requests.get(url, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    result = r.json()["chart"]["result"][0]
    ts = result["timestamp"]
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose") or result["indicators"]["quote"][0]["close"]

    monthly = {}
    for t, p in zip(ts, adj):
        if p is None:
            continue
        dt = datetime.utcfromtimestamp(t)
        key = (dt.year, dt.month)
        monthly[key] = (dt.strftime("%Y-%m-%d"), round(float(p), 4))

    if not monthly:
        return None
    last_key = max(monthly.keys())
    return monthly[last_key]


def main():
    data = {}
    for name, sym in SYMBOLS.items():
        try:
            print(f"  {name}...")
            result = last_month_end(sym)
            if result:
                data[name] = {"date": result[0], "adj_close": result[1]}
            time.sleep(1.1)
        except Exception as e:
            print(f"  ERROR {name}: {e}")

    out = OUTPUT_DIR / "etfs_latest.json"
    with open(out, "w") as f:
        json.dump({"updated": datetime.utcnow().isoformat() + "Z", "etfs": data}, f, indent=2)
    print(f"Saved → {out}")


if __name__ == "__main__":
    main()
