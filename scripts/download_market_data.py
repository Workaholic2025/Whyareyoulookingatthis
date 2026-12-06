#!/usr/bin/env python3
"""
Download all market-timing data and produce ONE JSON file
that can be dragged into the Blind Market Timing game.
Includes: all ETFs + FEDFUNDS + WALCL + FINRA Margin Debt YoY.
"""

import csv
import json
import re
import time
from datetime import datetime
from pathlib import Path

import requests

OUTPUT_DIR = Path("data")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

YAHOO_SYMBOLS = {
    "GSPC": "^GSPC",
    "VOO":  "VOO",
    "SSO":  "SSO",
    "SPXL": "SPXL",
    "TLT":  "TLT",
    "UBT":  "UBT",
    "TMF":  "TMF",
    "SGOV": "SGOV",
}


def yahoo_monthly(symbol: str):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": "1d", "range": "max", "events": "history", "includeAdjustedClose": "true"}
    r = requests.get(url, params=params, headers=HEADERS, timeout=45)
    r.raise_for_status()
    result = r.json()["chart"]["result"][0]
    timestamps = result["timestamp"]
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose")
    if not adj:
        adj = result["indicators"]["quote"][0]["close"]

    monthly = {}
    for ts, price in zip(timestamps, adj):
        if price is None:
            continue
        dt = datetime.utcfromtimestamp(ts)
        key = (dt.year, dt.month)
        monthly[key] = (dt.strftime("%Y-%m-%d"), round(float(price), 4))
    return [monthly[k] for k in sorted(monthly.keys())]


def fred_series(series_id: str):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    rows = []
    for row in csv.DictReader(r.text.strip().splitlines()):
        date = row.get("DATE") or row.get("observation_date")
        value = row.get(series_id) or row.get("VALUE") or list(row.values())[-1]
        if value in (".", "", None):
            continue
        rows.append((date, float(value)))
    return rows


def finra_margin_debt():
    """
    Scrape the FINRA margin statistics page.
    Returns list of (YYYY-MM-DD, debit_millions) oldest → newest.
    """
    url = "https://www.finra.org/rules-guidance/key-topics/margin-accounts/margin-statistics"
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    html = r.text

    # Parse the main table rows: Month/Year | Debit Balances | ...
    # Example cells: Oct-26 | 1,448,360 | ...
    pattern = re.compile(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-(\d{2})\s*</t[dh]>\s*"
        r"<t[dh][^>]*>\s*([\d,]+)",
        re.IGNORECASE
    )

    month_map = {
        "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
        "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12
    }

    rows = []
    for m in pattern.finditer(html):
        mon_str, yy, debit = m.groups()
        month = month_map[mon_str.capitalize()]
        year = 2000 + int(yy)
        if year > datetime.utcnow().year + 1:  # safety
            year -= 100
        date_str = f"{year:04d}-{month:02d}-01"
        value = float(debit.replace(",", ""))
        rows.append((date_str, value))

    # Sort oldest → newest and remove duplicates
    rows = sorted(set(rows), key=lambda x: x[0])
    print(f"  FINRA: found {len(rows)} months")
    return rows


def month_index(year: int, month: int) -> int:
    return (year - 1954) * 12 + (month - 1)


def yoy(series):
    """Compute year-over-year % change. series = [(date, value), ...]"""
    lookup = {d[:7]: v for d, v in series}
    result = []
    for date, value in series:
        y, m = map(int, date[:7].split("-"))
        prev_key = f"{y-1:04d}-{m:02d}"
        if prev_key in lookup and lookup[prev_key] != 0:
            change = (value / lookup[prev_key] - 1) * 100
            result.append((date, round(change, 2)))
    return result


def main():
    print("=== Downloading ETF / Index prices ===")
    prices = {}
    for name, symbol in YAHOO_SYMBOLS.items():
        try:
            print(f"  {name}")
            prices[name] = yahoo_monthly(symbol)
            time.sleep(1.2)
        except Exception as e:
            print(f"  ERROR {name}: {e}")
            prices[name] = []

    print("\n=== Downloading FRED ===")
    fedfunds = fred_series("FEDFUNDS")
    walcl = fred_series("WALCL")

    print("\n=== Downloading FINRA Margin Debt ===")
    try:
        margin_raw = finra_margin_debt()
        margin_yoy = yoy(margin_raw)
    except Exception as e:
        print(f"  FINRA error: {e}")
        margin_raw, margin_yoy = [], []

    # ---------- Build the single file ----------
    live_u = {}

    def add(series, key, transform=lambda x: x, last_n=18):
        for date_str, value in series[-last_n:]:
            y, m = map(int, date_str[:7].split("-"))
            idx = str(month_index(y, m))
            live_u.setdefault(idx, {})[key] = transform(value)

    add(prices.get("GSPC", []), "p")                 # S&P price
    add(prices.get("TLT",  []), "t")                 # TLT price
    add(fedfunds, "f")                               # Fed funds %
    add(walcl, "b", lambda v: round(v / 1000, 3))    # Balance sheet $T
    add(margin_yoy, "m")                             # Margin debt YoY %

    # Full history sections
    etf_history = {
        name: [{"date": d, "adj_close": p} for d, p in series]
        for name, series in prices.items()
    }
    macros = {
        "FEDFUNDS": [{"date": d, "value": v} for d, v in fedfunds],
        "WALCL":    [{"date": d, "value": v} for d, v in walcl],
        "FINRA_MARGIN_DEBT": [{"date": d, "value": v} for d, v in margin_raw],
        "FINRA_MARGIN_YOY":  [{"date": d, "value": v} for d, v in margin_yoy],
    }

    payload = {
        "u": live_u,
        "prev": None,
        "etfs": etf_history,
        "macros": macros,
        "updated": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "note": "Drag this single file into the game’s Restore box. It updates S&P, TLT, Fed Funds, Balance Sheet and Margin Debt YoY."
    }

    out_path = OUTPUT_DIR / "market_timing_update.json"
    with open(out_path, "w") as f:
        json.dump(payload, f, indent=2)

    print(f"\n✅ Single drag-and-drop file ready → {out_path}")


if __name__ == "__main__":
    main()
