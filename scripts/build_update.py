#!/usr/bin/env python3
"""
Combine the latest ETF + macro downloads into the single data/market_timing_update.json
that the Market Plan page loads.

Every run:
  1. adds the newest downloads to the permanent history ("etfs" and "macros"),
     updating a value if the same date comes back revised;
  2. rebuilds the page's "u" section (one entry per month) from that history,
     so the file is always consistent no matter how many runs happened.

What the page expects in "u" (keyed by month index = (year-1954)*12 + month-1):
  p  S&P 500 price of that month          t  TLT price of that month
  f  Fed funds rate (%)                   c  credit spread, Baa - 10Y (pts)
  b  Fed balance sheet in BILLIONS ($B)   m  margin debt change from a year earlier (%)
  fin  true once the month is over and its prices are month-end closes
The page reads f, c, b and m one month after they happen, so they are stamped
with the data month + 1. Prices (p, t) are stamped with their own month.
"""

import calendar
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

OUTPUT_DIR = Path("data")
UPDATE_FILE = OUTPUT_DIR / "market_timing_update.json"
ETF_FILE = OUTPUT_DIR / "etfs_latest.json"
MACRO_FILE = OUTPUT_DIR / "macros_latest.json"

NOTE = "Single data file loaded by the Market Plan page. New months are added while previous data is kept."
KEEP_MONTHS = 36  # how many months back the "u" section carries

# Same limits the page applies. A number outside them is dropped by the page anyway.
LIM = {"p": (100, 100000), "t": (10, 1000), "f": (0, 25),
       "c": (-1, 15), "b": (500, 50000), "m": (-95, 500)}

# download name -> page field
ETF_LIVE = {"GSPC": "p", "^GSPC": "p", "SPX": "p", "^SPX": "p", "SP500": "p", "TLT": "t"}
MACRO_LIVE = {"FEDFUNDS": "f", "WALCL": "b", "FINRA_MARGIN_YOY": "m", "BAA10Y": "c"}


# ---------- small helpers ----------

def month_index(year, month):
    return (year - 1954) * 12 + (month - 1)


def num(v):
    if isinstance(v, bool):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def parse_ym(date):
    """'2026-11-30' -> (2026, 11), or None."""
    try:
        y, m = int(date[:4]), int(date[5:7])
    except (TypeError, ValueError, IndexError):
        return None
    return (y, m) if 1 <= m <= 12 else None


def in_range(field, v):
    lo, hi = LIM[field]
    if lo <= v <= hi:
        return True
    print(f"  skipped {field}={v}: outside the page's limits {lo}..{hi}")
    return False


def load_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except Exception as e:
        print(f"  could not read {path}: {e}")
        return default


def ensure_list(value):
    """Old single-dict format -> list. Anything else that is not a list -> empty."""
    if isinstance(value, list):
        return [x for x in value if isinstance(x, dict)]
    if isinstance(value, dict) and "date" in value:
        return [value]
    return []


def as_points(raw, key):
    """Accept one {'date', key} dict or a list of them -> [(date, value)]."""
    items = raw if isinstance(raw, list) else [raw]
    out = []
    for x in items:
        if not isinstance(x, dict):
            continue
        d, v = x.get("date"), num(x.get(key))
        if isinstance(d, str) and parse_ym(d) and v is not None:
            out.append((d[:10], v))
    return out


def merge_points(history, name, key, points):
    """Add points to history[name]. Same date -> value is replaced (revisions)."""
    lst = history.setdefault(name, [])
    for d, v in points:
        for x in lst:
            if x.get("date") == d:
                x[key] = v
                break
        else:
            lst.append({"date": d, key: v})
    lst.sort(key=lambda x: x.get("date", ""))


def latest_per_month(points, key):
    """{(y, m): (date, value)} keeping the latest date in each month."""
    best = {}
    for p in points:
        d, v = p.get("date"), num(p.get(key))
        ym = parse_ym(d) if isinstance(d, str) else None
        if ym is None or v is None:
            continue
        if ym not in best or d > best[ym][0]:
            best[ym] = (d, v)
    return best


def near_month_end(date, ym):
    """True if the date is in the last 5 calendar days of its month (a month-end close)."""
    last = calendar.monthrange(*ym)[1]
    try:
        return int(date[8:10]) >= last - 4
    except ValueError:
        return False


def computed_yoy(macro_history):
    """Margin debt change from a year earlier (%), from FINRA_MARGIN_DEBT history."""
    debt = {ym: v for ym, (_, v) in latest_per_month(macro_history.get("FINRA_MARGIN_DEBT", []), "value").items()}
    out = {}
    for (y, m), v in debt.items():
        prev = debt.get((y - 1, m))
        if prev:
            out[(y, m)] = (v / prev - 1) * 100
    return out


# ---------- build the page's "u" section from history ----------

def rebuild_live(old_u, etf_history, macro_history, now):
    cur = month_index(now.year, now.month)
    lo = cur - KEEP_MONTHS
    u = {}

    def slot(i):
        return u.setdefault(i, {})

    # Keep earlier prices and final flags. Macro numbers are NOT kept: they are
    # rebuilt below from macro history, which also repairs any wrongly stamped ones.
    for k, e in (old_u or {}).items():
        try:
            i = int(k)
        except (TypeError, ValueError):
            continue
        if i < lo or not isinstance(e, dict):
            continue
        for f in ("p", "t"):
            v = num(e.get(f))
            if v is not None and LIM[f][0] <= v <= LIM[f][1]:
                slot(i)[f] = v
        if e.get("fin") is True:
            slot(i)["fin"] = True

    # Prices: the latest price dated in each month. A month becomes final once it is
    # over and its last price is a month-end close.
    ends = {}
    for name, pts in etf_history.items():
        f = ETF_LIVE.get(str(name).upper())
        if not f:
            continue
        for (y, m), (d, v) in latest_per_month(pts, "adj_close").items():
            i = month_index(y, m)
            if i < lo or i > cur or not in_range(f, v):
                continue
            slot(i)[f] = round(v, 4)
            ends.setdefault(i, {})[f] = near_month_end(d, (y, m))
    for i, flags in ends.items():
        if i < cur and flags.get("p") and flags.get("t", True):
            u[i]["fin"] = True

    # Macros: stamped one month after the month they describe.
    yoy = computed_yoy(macro_history)
    for key, f in MACRO_LIVE.items():
        best = latest_per_month(macro_history.get(key, []), "value")
        if key == "FINRA_MARGIN_YOY":
            for ym, v in yoy.items():
                best.setdefault(ym, ("", v))
        for (y, m), (_, v) in best.items():
            if f == "b" and v > LIM["b"][1]:
                v = v / 1000  # FRED WALCL is in millions of dollars; the page wants billions
            i = month_index(y, m) + 1
            if i < lo or i > cur + 1 or not in_range(f, v):
                continue
            slot(i)[f] = round(v, 4)

    return {str(i): u[i] for i in sorted(u)}


# ---------- main ----------

def main():
    now = datetime.now(timezone.utc)

    # Never overwrite a history file that exists but cannot be read.
    if UPDATE_FILE.exists():
        try:
            payload = json.loads(UPDATE_FILE.read_text())
            if not isinstance(payload, dict):
                raise ValueError("not a JSON object")
        except Exception as e:
            sys.exit(f"ERROR: {UPDATE_FILE} exists but cannot be read ({e}). Not overwriting it.")
    else:
        payload = {}

    etf_history = {k: ensure_list(v) for k, v in (payload.get("etfs") or {}).items()}
    macro_history = {k: ensure_list(v) for k, v in (payload.get("macros") or {}).items()}
    old_u = payload.get("u") if isinstance(payload.get("u"), dict) else {}

    # ----- newest ETF download -----
    newest_etfs = (load_json(ETF_FILE, {}) or {}).get("etfs", {}) or {}
    for name, info in newest_etfs.items():
        pts = as_points(info, "adj_close")
        if pts:
            merge_points(etf_history, name, "adj_close", pts)

    # ----- newest macro download -----
    raw = load_json(MACRO_FILE, {}) or {}
    src = raw.get("macros", raw) if isinstance(raw, dict) else {}
    for key, val in src.items():
        if key == "FINRA_MARGIN_YOY":
            continue
        pts = as_points(val, "value")
        if pts:
            merge_points(macro_history, key, "value", pts)

    yo = src.get("FINRA_MARGIN_YOY")
    if isinstance(yo, (dict, list)):
        pts = as_points(yo, "value")
    else:
        v = num(yo)
        debt = as_points(src.get("FINRA_MARGIN_DEBT"), "value")
        pts = [(debt[-1][0], v)] if v is not None and debt else []
    if pts:
        merge_points(macro_history, "FINRA_MARGIN_YOY", "value", pts)

    # ----- rebuild and save -----
    live_u = rebuild_live(old_u, etf_history, macro_history, now)

    out = {
        "u": live_u,
        "prev": None,
        "etfs": etf_history,
        "macros": macro_history,
        "updated": now.strftime("%Y-%m-%d %H:%M UTC"),
        "note": NOTE,
    }
    OUTPUT_DIR.mkdir(exist_ok=True)
    tmp = UPDATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=2))
    tmp.replace(UPDATE_FILE)

    print(f"Updated -> {UPDATE_FILE}")
    print(f"Months in live data: {len(live_u)}")
    for i in list(live_u)[-4:]:
        print(f"  {i}: {live_u[i]}")


if __name__ == "__main__":
    main()
