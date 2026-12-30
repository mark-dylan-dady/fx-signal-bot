"""Classify five-minute close-to-close movement by source for Dec 24, 2026.

Yahoo is read from Neon in a read-only transaction.
Dukascopy is read from freshly downloaded CSV files.
No database writes or data repairs are performed.
"""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fx_research.db import get_connection

START = datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
FOCUS_START = datetime(2026, 12, 24, 21, 45, tzinfo=timezone.utc)
FOCUS_END = datetime(2026, 12, 24, 22, 30, tzinfo=timezone.utc)
STEP = timedelta(minutes=5)

PAIRS = {
    "AUD/JPY": "download/audjpy-20261224-classify.csv",
    "EUR/JPY": "download/eurjpy-20261224-classify.csv",
    "EUR/USD": "download/eurusd-20261224-classify.csv",
    "USD/JPY": "download/usdjpy-20261224-classify.csv",
    "AUD/USD": "download/audusd-20261224-classify.csv",
}

# Any non-zero close-to-close change is classified as movement.
# A tiny tolerance only avoids floating-point representation noise.
MOVE_EPSILON = 1e-12

CATEGORIES = (
    "BOTH_MOVING",
    "YAHOO_ONLY_MOVING",
    "DUKASCOPY_ONLY_MOVING",
    "BOTH_FLAT",
)


def read_dukascopy(path):
    points = {}
    p = Path(path)
    if not p.exists():
        return points, "CSV FILE NOT FOUND"
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"timestamp", "open", "high", "low", "close"}
        if not required.issubset(set(reader.fieldnames or [])):
            return points, f"UNEXPECTED COLUMNS: {reader.fieldnames}"
        for row in reader:
            try:
                ts = datetime.fromtimestamp(
                    int(row["timestamp"]) / 1000, tz=timezone.utc
                )
                close = float(row["close"])
                if close > 0:
                    points[ts] = close
            except (ValueError, TypeError, OverflowError, KeyError):
                continue
    return points, "OK"


def read_yahoo():
    symbols = list(PAIRS)
    query = """
        SELECT timestamp, symbol, close
        FROM price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY timestamp, symbol
    """
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            # Include one bar before START so the first in-window return
            # can be calculated without filling any missing timestamps.
            cur.execute(query, (START - STEP, END, symbols))
            rows = cur.fetchall()

    data = {symbol: {} for symbol in symbols}
    for ts, symbol, close in rows:
        try:
            value = float(close)
            if value > 0:
                data[symbol][ts] = value
        except (TypeError, ValueError):
            continue
    return data


def close_returns(points):
    returns = {}
    for ts, close in points.items():
        previous_time = ts - STEP
        previous_close = points.get(previous_time)
        if previous_close is None:
            continue
        returns[ts] = (close / previous_close - 1.0) * 100.0
    return returns


def classify(yahoo_return, duka_return):
    if yahoo_return is None or duka_return is None:
        return "MISSING_ONE_OR_BOTH"
    yahoo_moves = abs(yahoo_return) > MOVE_EPSILON
    duka_moves = abs(duka_return) > MOVE_EPSILON
    if yahoo_moves and duka_moves:
        return "BOTH_MOVING"
    if yahoo_moves and not duka_moves:
        return "YAHOO_ONLY_MOVING"
    if not yahoo_moves and duka_moves:
        return "DUKASCOPY_ONLY_MOVING"
    return "BOTH_FLAT"


def pct(value):
    return "N/A" if value is None else f"{value:+.6f}%"


def main():
    yahoo_points = read_yahoo()
    duka_points = {}
    csv_status = {}
    for symbol, path in PAIRS.items():
        duka_points[symbol], csv_status[symbol] = read_dukascopy(path)

    yahoo_returns = {
        symbol: close_returns(points)
        for symbol, points in yahoo_points.items()
    }
    duka_returns = {
        symbol: close_returns(points)
        for symbol, points in duka_points.items()
    }

    print("=" * 120)
    print("PROJECT ORION: DECEMBER 24 FIVE-PAIR SOURCE MOVEMENT CLASSIFICATION")
    print("Method: exact 5-minute close-to-close returns; no gap filling")
    print("Yahoo: Neon price_bars READ ONLY | Dukascopy: downloaded CSV")
    print("Database writes: NONE")
    print("Movement: any non-zero return beyond floating-point tolerance")
    print("=" * 120)

    print("\\n1) SUMMARY FOR FOCUS WINDOW: 21:45-22:30 UTC")
    print("Counts include only timestamps where BOTH sources have a valid return.")
    print("SYMBOL  BOTH_MOVING  YAHOO_ONLY  DUKA_ONLY  BOTH_FLAT  MISSING")
    for symbol in PAIRS:
        counts = {name: 0 for name in CATEGORIES}
        missing = 0
        for ts in sorted(set(yahoo_returns[symbol]) | set(duka_returns[symbol])):
            if not (FOCUS_START <= ts <= FOCUS_END):
                continue
            category = classify(
                yahoo_returns[symbol].get(ts),
                duka_returns[symbol].get(ts),
            )
            if category == "MISSING_ONE_OR_BOTH":
                missing += 1
            else:
                counts[category] += 1
        print(
            f"{symbol:7s} "
            f"{counts['BOTH_MOVING']:11d} "
            f"{counts['YAHOO_ONLY_MOVING']:11d} "
            f"{counts['DUKASCOPY_ONLY_MOVING']:10d} "
            f"{counts['BOTH_FLAT']:10d} "
            f"{missing:8d}"
        )
        print(f"         CSV={csv_status[symbol]} | "
              f"Yahoo returns={len(yahoo_returns[symbol])} | "
              f"Dukascopy returns={len(duka_returns[symbol])}")

    print("\\n2) TIMESTAMP-BY-TIMESTAMP: 21:45-22:30 UTC")
    print("UTC   SYMBOL   CLASSIFICATION             YAHOO_RETURN   DUKASCOPY_RETURN")
    for ts in sorted({
        t for symbol in PAIRS
        for source in (yahoo_returns[symbol], duka_returns[symbol])
        for t in source
        if FOCUS_START <= t <= FOCUS_END
    }):
        for symbol in PAIRS:
            y = yahoo_returns[symbol].get(ts)
            d = duka_returns[symbol].get(ts)
            if y is None and d is None:
                continue
            category = classify(y, d)
            print(f"{ts:%H:%M} {symbol:7s} {category:26s} "
                  f"{pct(y):>13s} {pct(d):>18s}")

    print("\\n3) FULL WINDOW COUNTS: 17:00-00:00 UTC")
    print("SYMBOL  BOTH_MOVING  YAHOO_ONLY  DUKA_ONLY  BOTH_FLAT  MISSING")
    for symbol in PAIRS:
        counts = {name: 0 for name in CATEGORIES}
        missing = 0
        times = sorted(set(yahoo_returns[symbol]) | set(duka_returns[symbol]))
        for ts in times:
            if not (START < ts <= END):
                continue
            category = classify(
                yahoo_returns[symbol].get(ts),
                duka_returns[symbol].get(ts),
            )
            if category == "MISSING_ONE_OR_BOTH":
                missing += 1
            else:
                counts[category] += 1
        print(
            f"{symbol:7s} "
            f"{counts['BOTH_MOVING']:11d} "
            f"{counts['YAHOO_ONLY_MOVING']:11d} "
            f"{counts['DUKASCOPY_ONLY_MOVING']:10d} "
            f"{counts['BOTH_FLAT']:10d} "
            f"{missing:8d}"
        )

    print("\\n4) NOTES")
    print("- A flat return means consecutive close prices are equal; it does not prove the market was inactive.")
    print("- Missing means at least one source lacks the exact current or previous 5-minute close.")
    print("- Both moving does not require the return directions or magnitudes to agree.")
    print("- The report does not infer which source is correct and does not modify database records.")
    print("=" * 120)


if __name__ == "__main__":
    main()
