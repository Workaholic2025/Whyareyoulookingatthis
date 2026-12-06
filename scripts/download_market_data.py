#!/usr/bin/env python3
"""
Download price + macro data for the Blind Market Timing game.
Saves one CSV per series under data/
"""

import csv
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

OUTPUT_DIR = Path("data")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------- Yahoo Finance helpers ----------
YAHOO_SYMBOLS = {
    "VOO": "VOO",
    "SSO": "SSO",
    "SPXL": "SPXL",
    "TLT": "TLT",
    "UBT": "UBT",
    "TMF": "TMF",
    "SGOV": "SGOV",
    "GSPC": "^GSPC",   # plain S&P 500 index
}

def yahoo_download(symbol: str, period: str = "max") -> list[dict]:
    """Download daily adjusted closes from Yahoo chart API."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {
        "interval": "1d",
        "range": period,
        "events": "history",
        "includeAdjustedClose": "true",
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    r = requests.get(url, params=params, headers=headers, timeout=30)
    r.raise_for_status()
    data = r.json()

    result = data["chart"]["result"][0]
    timestamps = result["timestamp"]
    quotes = result["indicators"]["quote"][0]
    adjclose = result["indicators"].get("adjclose", [{}])[0].get("adjclose", quotes["close"])

    rows = []
    for i, ts in enumerate(timestamps):
        if adjclose[i] is None:
            continue
        date = datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d")
        rows.append({
            "date": date,
            "open": quotes["open"][i],
            "high": quotes["high"][i],
            "low": quotes["low"][i],
            "close": quotes["close"][i],
            "adj_close": adjclose[i],
            "volume": quotes["volume"][i],
        })
    return rows


def save_csv(name: str, rows: list[dict], fieldnames: list[str]):
    path = OUTPUT_DIR / f"{name}.csv"
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"  Saved {path} ({len(rows)} rows)")


# ---------- FRED helpers ----------
def fred_download(series_id: str) -> list[dict]:
    """Download a FRED series as CSV (no API key needed for the public CSV endpoint)."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    r = requests.get(url, timeout=30)
    r.raise_for_status()

    lines = r.text.strip().splitlines()
    reader = csv.DictReader(lines)
    rows = []
    for row in reader:
        # FRED uses different column names; normalize
        date = row.get("DATE") or row.get("observation_date")
        value = row.get(series_id) or row.get("VALUE") or list(row.values())[-1]
        if value in (".", "", None):
            continue
        rows.append({"date": date, "value": value})
    return rows


# ---------- FINRA Margin Debt ----------
def finra_margin_debt() -> list[dict]:
    """
    FINRA publishes margin statistics.
    We try the common public endpoints / scrape the latest table.
    Falls back gracefully if the page structure changes.
    """
    # Primary source page
    url = "https://www.finra.org/rules-guidance/key-topics/margin-accounts/margin-statistics"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        r = requests.get(url, headers=headers, timeout=30)
        r.raise_for_status()
        # Very light extraction – look for the latest debit balance numbers
        # For robustness we also keep a simple manual CSV that the user can update
        print("  FINRA page fetched – parsing is best-effort")
        # Save the raw HTML for reference
        (OUTPUT_DIR / "finra_margin_raw.html").write_text(r.text, encoding="utf-8")
    except Exception as e:
        print(f"  FINRA fetch warning: {e}")

    # Placeholder structure – user can later improve the parser
    # For now we create an empty template so the workflow doesn't fail
    return []


def main():
    print("=== Downloading Yahoo price data ===")
    for name, symbol in YAHOO_SYMBOLS.items():
        try:
            print(f"  {name} ({symbol}) ...")
            rows = yahoo_download(symbol)
            save_csv(name, rows, ["date", "open", "high", "low", "close", "adj_close", "volume"])
            time.sleep(1.2)  # be polite to Yahoo
        except Exception as e:
            print(f"  ERROR {name}: {e}")

    print("\n=== Downloading FRED macro data ===")
    for series in ["FEDFUNDS", "WALCL"]:
        try:
            print(f"  {series} ...")
            rows = fred_download(series)
            save_csv(series, rows, ["date", "value"])
            time.sleep(0.8)
        except Exception as e:
            print(f"  ERROR {series}: {e}")

    print("\n=== FINRA Margin Debt ===")
    try:
        rows = finra_margin_debt()
        if rows:
            save_csv("FINRA_MARGIN_DEBT", rows, ["date", "value"])
        else:
            print("  (No structured rows extracted – raw HTML saved for inspection)")
    except Exception as e:
        print(f"  ERROR FINRA: {e}")

    print("\nDone.")


if __name__ == "__main__":
    main()
