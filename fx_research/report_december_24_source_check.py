"""Read-only Yahoo vs Dukascopy return comparison for Dec 24, 2026.

Run: python -m fx_research.report_december_24_source_check
Reads price_bars and dukascopy_price_bars only. Never writes to the database.
"""
from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection

SYMBOLS = ("AUD/JPY", "EUR/JPY")
START = datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
INTERVAL = timedelta(minutes=5)
FOCUS_START = datetime(2026, 12, 24, 21, 40, tzinfo=timezone.utc)
FOCUS_END = datetime(2026, 12, 24, 22, 20, tzinfo=timezone.utc)


def load_source_rows():
    query = """
        SELECT 'YAHOO' AS source, timestamp, symbol, open, high, low, close
        FROM price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        UNION ALL
        SELECT 'DUKASCOPY' AS source, timestamp, symbol, open, high, low, close
        FROM dukascopy_price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY timestamp, symbol, source
    """
    query_start = START - INTERVAL
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(
                query,
                (query_start, END, list(SYMBOLS),
                 query_start, END, list(SYMBOLS)),
            )
            return cur.fetchall()


def valid_ohlc(row):
    try:
        o, h, low, c = (float(v) for v in row)
    except (TypeError, ValueError):
        return False
    return (
        all(v > 0 for v in (o, h, low, c))
        and h >= max(o, c, low)
        and low <= min(o, c, h)
    )


def build_returns(rows):
    bars = {(source, symbol): {} for source in ("YAHOO", "DUKASCOPY")
            for symbol in SYMBOLS}
    for source, ts, symbol, o, h, low, close in rows:
        if symbol in SYMBOLS and valid_ohlc((o, h, low, close)):
            bars[(source, symbol)][ts] = float(close)

    returns = {key: {} for key in bars}
    for key, points in bars.items():
        ordered = sorted(points.items())
        for (t0, c0), (t1, c1) in zip(ordered, ordered[1:]):
            if t1 - t0 == INTERVAL and START < t1 <= END:
                returns[key][t1] = (c1 / c0 - 1.0) * 100.0
    return bars, returns


def pct(value):
    return "   N/A   " if value is None else f"{value:+.5f}%"


def report():
    rows = load_source_rows()
    bars, returns = build_returns(rows)

    print("=" * 112)
    print("PROJECT ORION: DECEMBER 24 YAHOO / DUKASCOPY SOURCE CHECK")
    print("Window: 2026-12-24 17:00 to 2026-12-25 00:00 UTC")
    print("Database mode: READ ONLY | Tables: price_bars, dukascopy_price_bars")
    print("Comparison: exact 5-minute close-to-close returns; no gap filling")
    print("=" * 112)

    print("\n1) SOURCE COVERAGE")
    for symbol in SYMBOLS:
        for source in ("YAHOO", "DUKASCOPY"):
            count = len(returns[(source, symbol)])
            points = bars[(source, symbol)]
            first = min(points).strftime("%H:%M") if points else "none"
            last = max(points).strftime("%H:%M") if points else "none"
            print(f"{symbol:7s} {source:9s} bars={len(points):3d} "
                  f"valid_returns={count:3d} first={first} last={last}")

    print("\n2) EXACT-TIMESTAMP RETURN AGREEMENT")
    for symbol in SYMBOLS:
        y = returns[("YAHOO", symbol)]
        d = returns[("DUKASCOPY", symbol)]
        shared = sorted(set(y) & set(d))
        if not shared:
            print(f"{symbol}: no exact overlapping return timestamps")
            continue
        diffs = [abs(y[t] - d[t]) for t in shared]
        mean_abs = sum(diffs) / len(diffs)
        max_i = max(range(len(diffs)), key=diffs.__getitem__)
        print(f"{symbol}: shared={len(shared)} "
              f"mean_abs_return_difference={mean_abs:.5f} percentage-points "
              f"max_abs_difference={diffs[max_i]:.5f} pp "
              f"at {shared[max_i]:%H:%M} UTC")

    print("\n3) FOCUS WINDOW: 21:40-22:20 UTC")
    print("UTC   SYMBOL   YAHOO_RETURN   DUKASCOPY_RETURN   ABS_DIFF(pp)")
    for ts in sorted({
        t for symbol in SYMBOLS
        for source in ("YAHOO", "DUKASCOPY")
        for t in returns[(source, symbol)]
        if FOCUS_START < t <= FOCUS_END
    }):
        for symbol in SYMBOLS:
            y = returns[("YAHOO", symbol)].get(ts)
            d = returns[("DUKASCOPY", symbol)].get(ts)
            if y is None and d is None:
                continue
            diff = abs(y - d) if y is not None and d is not None else None
            diff_text = "N/A" if diff is None else f"{diff:.5f}"
            print(f"{ts:%H:%M} {symbol:7s} {pct(y):>13s} "
                  f"{pct(d):>17s} {diff_text:>13s}")

    print("\n4) INTERPRETATION")
    print("- Exact timestamp overlap exists; compare the printed returns to assess source agreement.")
    print("- Agreement supports, but does not prove, that the move was market-wide.")
    print("- Disagreement flags a source/data issue for further inspection.")
    print("- This report does not update or delete any database records.")
    print("=" * 112)


if __name__ == "__main__":
    report()
