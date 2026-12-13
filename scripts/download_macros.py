#!/usr/bin/env python3
"""Download latest FEDFUNDS, WALCL, FINRA Margin Debt (with YoY) and the credit spread (Baa - 10Y)."""

import csv
import json
import re
import time
from datetime import datetime
from pathlib import Path

import requests

OUTPUT_DIR = Path("data")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def fred_latest(series_id: str):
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
    return rows[-1] if rows else None   # most recent only


def _fred_rows(series_id: str, tries: int = 3):
    """All (date, value) rows of a FRED series. Same plain request as fred_latest (no custom
    headers), retried, and raises with a readable message if it still fails."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    last = None
    for attempt in range(1, tries + 1):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            rows = []
            for row in csv.DictReader(r.text.strip().splitlines()):
                date = row.get("DATE") or row.get("observation_date")
                value = row.get(series_id) or row.get("VALUE") or list(row.values())[-1]
                if value in (".", "", None):
                    continue
                rows.append((date, float(value)))
            if rows:
                return rows
            last = f"no data rows, response began: {r.text[:120]!r}"
        except Exception as e:
            last = e
        print(f"  {series_id} attempt {attempt} failed: {last}")
        time.sleep(5 * attempt)
    raise RuntimeError(f"{series_id}: {last}")


def fred_recent(series_id: str, n: int = 24):
    """Last n monthly (date, value) points of a monthly FRED series, oldest first."""
    return _fred_rows(series_id)[-n:]


def fred_daily_to_monthly(series_id: str, n: int = 24):
    """Fallback: average a daily FRED series by month (skips the current, unfinished month)."""
    this_month = datetime.utcnow().strftime("%Y-%m")
    by = {}
    for date, v in _fred_rows(series_id):
        ym = date[:7]
        if ym != this_month:
            by.setdefault(ym, []).append(v)
    return [(f"{ym}-01", round(sum(v) / len(v), 4)) for ym, v in sorted(by.items())][-n:]


def finra_margin():
    url = "https://www.finra.org/rules-guidance/key-topics/margin-accounts/margin-statistics"
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    html = r.text

    pattern = re.compile(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-(\d{2})\s*</t[dh]>\s*"
        r"<t[dh][^>]*>\s*([\d,]+)", re.I
    )
    month_map = {"Jan":1,"Feb":2,"Mar":3,"Apr":4,"May":5,"Jun":6,
                 "Jul":7,"Aug":8,"Sep":9,"Oct":10,"Nov":11,"Dec":12}

    rows = []
    for m in pattern.finditer(html):
        mon, yy, debit = m.groups()
        month = month_map[mon.capitalize()]
        year = 2000 + int(yy)
        if year > datetime.utcnow().year + 1:
            year -= 100
        date = f"{year:04d}-{month:02d}-01"
        rows.append((date, float(debit.replace(",", ""))))

    rows = sorted(set(rows), key=lambda x: x[0])
    if len(rows) < 13:
        return None, None

    # Latest and the value 12 months earlier for YoY
    latest_date, latest_val = rows[-1]
    year_ago = rows[-13][1] if len(rows) >= 13 else None
    yoy = round((latest_val / year_ago - 1) * 100, 2) if year_ago else None
    return (latest_date, latest_val), yoy


def main():
    print("FEDFUNDS...")
    ff = fred_latest("FEDFUNDS")
    print("WALCL...")
    wl = fred_latest("WALCL")
    print("FINRA...")
    margin, yoy = finra_margin()
    print("Credit spread (Baa - 10Y)...")
    cs = []   # last 24 months, so the history fills in on the first run
    for sid, fetch in (("BAA10YM", fred_recent), ("BAA10Y", fred_daily_to_monthly)):
        try:
            cs = fetch(sid, 24)
            if cs:
                print(f"  credit spread from {sid}: {len(cs)} months, latest {cs[-1]}")
                break
        except Exception as e:   # try the next source; never stop the other numbers
            print(f"  credit spread via {sid} failed: {e}")
    if not cs:
        print("::warning::Credit spread could not be downloaded this run (see the log above). "
              "The other macro numbers were still saved.")

    data = {
        "updated": datetime.utcnow().isoformat() + "Z",
        "FEDFUNDS": {"date": ff[0], "value": ff[1]} if ff else None,
        "WALCL": {"date": wl[0], "value": round(wl[1]/1000, 3)} if wl else None,  # WALCL is millions of $, so this is $ billions
        "FINRA_MARGIN_DEBT": {"date": margin[0], "value": margin[1]} if margin else None,
        "FINRA_MARGIN_YOY": yoy,
        "BAA10Y": [{"date": d, "value": v} for d, v in cs] if cs else None,
    }

    out = OUTPUT_DIR / "macros_latest.json"
    with open(out, "w") as f:
        json.dump(data, f, indent=2)
    print(f"Saved → {out}")


if __name__ == "__main__":
    main()
