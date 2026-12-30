"""Read-only Yahoo vs fresh Dukascopy OHLC comparison for Dec 24, 2026.

Dukascopy CSV files are downloaded by the workflow and inspected locally.
Yahoo rows are read from Neon. No database writes are performed.
"""
import csv
from datetime import datetime, timezone
from pathlib import Path

from fx_research.db import get_connection

START = datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
FOCUS_START = datetime(2026, 12, 24, 21, 45, tzinfo=timezone.utc)
FOCUS_END = datetime(2026, 12, 24, 22, 30, tzinfo=timezone.utc)

PAIRS = {
    "AUD/JPY": ("audjpy", "download/audjpy-20261224-compare.csv"),
    "EUR/JPY": ("eurjpy", "download/eurjpy-20261224-compare.csv"),
    "EUR/USD": ("eurusd", "download/eurusd-20261224-compare.csv"),
    "USD/JPY": ("usdjpy", "download/usdjpy-20261224-compare.csv"),
    "AUD/USD": ("audusd", "download/audusd-20261224-compare.csv"),
}


def read_dukascopy(path):
    result = {}
    p = Path(path)
    if not p.exists():
        return result, "CSV FILE NOT FOUND"
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"timestamp", "open", "high", "low", "close"}
        if not required.issubset(set(reader.fieldnames or [])):
            return result, f"UNEXPECTED COLUMNS: {reader.fieldnames}"
        for row in reader:
            try:
                ts = datetime.fromtimestamp(
                    int(row["timestamp"]) / 1000, tz=timezone.utc
                )
                values = tuple(float(row[k]) for k in
                               ("open", "high", "low", "close"))
                if all(v > 0 for v in values):
                    result[ts] = values
            except (ValueError, TypeError, OverflowError, KeyError):
                continue
    return result, "OK"


def read_yahoo():
    symbols = list(PAIRS)
    query = """
        SELECT timestamp, symbol, open, high, low, close
        FROM price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY timestamp, symbol
    """
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (START, END, symbols))
            rows = cur.fetchall()
    data = {symbol: {} for symbol in symbols}
    for ts, symbol, o, h, low, c in rows:
        try:
            values = tuple(float(v) for v in (o, h, low, c))
            if all(v > 0 for v in values):
                data[symbol][ts] = values
        except (TypeError, ValueError):
            pass
    return data


def fmt(values):
    if values is None:
        return "NO DATA"
    return "/".join(f"{v:.6f}" for v in values)


def is_flat(values):
    return values is not None and values[0] == values[1] == values[2] == values[3]


def main():
    yahoo = read_yahoo()
    duka = {}
    statuses = {}
    for symbol, (_, path) in PAIRS.items():
        duka[symbol], statuses[symbol] = read_dukascopy(path)

    print("=" * 150)
    print("PROJECT ORION: DECEMBER 24 FIVE-PAIR YAHOO / DUKASCOPY RAW OHLC COMPARISON")
    print("Window: 2026-12-24 17:00 to 2026-12-25 00:00 UTC")
    print("Focus: 2026-12-24 21:45 to 22:30 UTC")
    print("Yahoo: Neon price_bars READ ONLY | Dukascopy: freshly downloaded CSV")
    print("Database writes: NONE | No records inserted, updated, or deleted")
    print("OHLC order: OPEN / HIGH / LOW / CLOSE")
    print("=" * 150)

    print("\\n1) COVERAGE AND FLAT-BAR SUMMARY")
    for symbol in PAIRS:
        y = yahoo[symbol]
        d = duka[symbol]
        print(
            f"{symbol:7s} Yahoo={len(y):3d} "
            f"Yahoo_flat={sum(is_flat(v) for v in y.values()):2d} | "
            f"Dukascopy={len(d):3d} "
            f"Dukascopy_flat={sum(is_flat(v) for v in d.values()):2d} | "
            f"CSV={statuses[symbol]}"
        )
        if d:
            times = sorted(d)
            print(f"         Duka first={times[0]:%H:%M} last={times[-1]:%H:%M} UTC")

    print("\\n2) RAW OHLC SIDE-BY-SIDE: 21:45-22:30 UTC")
    print("UTC   SYMBOL   YAHOO O/H/L/C                                      DUKASCOPY O/H/L/C")
    all_times = sorted({
        ts
        for symbol in PAIRS
        for source in (yahoo[symbol], duka[symbol])
        for ts in source
        if FOCUS_START <= ts <= FOCUS_END
    })
    for ts in all_times:
        for symbol in PAIRS:
            y = yahoo[symbol].get(ts)
            d = duka[symbol].get(ts)
            if y is None and d is None:
                continue
            flags = []
            if is_flat(y):
                flags.append("YAHOO_FLAT")
            if is_flat(d):
                flags.append("DUKA_FLAT")
            if y is not None and d is not None and y != d:
                flags.append("OHLC_DIFF")
            flag_text = ",".join(flags) if flags else "-"
            print(f"{ts:%H:%M} {symbol:7s} "
                  f"{fmt(y):48s} {fmt(d):48s} {flag_text}")

    print("\\n3) EXACT-TIMESTAMP OVERLAP")
    for symbol in PAIRS:
        shared = sorted(set(yahoo[symbol]) & set(duka[symbol]))
        equal = sum(yahoo[symbol][t] == duka[symbol][t] for t in shared)
        unequal = len(shared) - equal
        print(f"{symbol:7s} overlap={len(shared):3d} "
              f"identical_OHLC={equal:3d} different_OHLC={unequal:3d}")

    print("\\n4) INTERPRETATION NOTES")
    print("- Flat OHLC is an observed data property, not proof that the real market was inactive.")
    print("- Yahoo/Dukascopy disagreement identifies a source discrepancy; neither source is assumed correct.")
    print("- Missing timestamps are not filled or interpolated.")
    print("- This report performs no database writes.")
    print("=" * 150)


if __name__ == "__main__":
    main()
