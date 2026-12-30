"""Read-only five-minute price and return trace for Dec 24, 2026 UTC.

Run: python -m fx_research.report_december_24_five_minute_trace
Reads price_bars only. No writes, updates, or deletes.
"""
import math
from datetime import datetime, timedelta, timezone

from fx_research.db import get_connection

SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
START = datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
INTERVAL = timedelta(minutes=5)


def valid_ohlc(values):
    try:
        o, h, low, c = (float(v) for v in values)
    except (TypeError, ValueError):
        return False
    return (
        all(math.isfinite(v) and v > 0 for v in (o, h, low, c))
        and h >= low and h >= max(o, c) and low <= min(o, c)
    )


def load_bars():
    query = """
        SELECT timestamp, symbol, open, high, low, close
        FROM price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY timestamp, symbol
    """
    # Include one prior interval so the first return can be calculated.
    query_start = START - INTERVAL
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (query_start, END, list(SYMBOLS)))
            rows = cur.fetchall()

    bars = {symbol: {} for symbol in SYMBOLS}
    for ts, symbol, o, h, low, close in rows:
        if symbol in bars and valid_ohlc((o, h, low, close)):
            bars[symbol][ts] = float(close)
    return bars


def build_returns(bars):
    returns = {symbol: {} for symbol in SYMBOLS}
    for symbol in SYMBOLS:
        ordered = sorted(bars[symbol].items())
        for (t0, c0), (t1, c1) in zip(ordered, ordered[1:]):
            if t1 - t0 == INTERVAL and c0 > 0 and START < t1 <= END:
                change = (c1 / c0 - 1.0) * 100.0
                if math.isfinite(change):
                    returns[symbol][t1] = change
    return returns


def fmt(value):
    return f"{value:+.5f}%" if value is not None else "   N/A   "


def report():
    bars = load_bars()
    returns = build_returns(bars)
    timestamps = sorted({
        ts for symbol in SYMBOLS for ts in returns[symbol]
        if START < ts <= END
    })

    print("=" * 116)
    print("PROJECT ORION: DECEMBER 24 FIVE-MINUTE PRICE TRACE")
    print("Window: 2026-12-24 17:00 to 2026-12-25 00:00 UTC")
    print("Japan time: 2026-12-25 02:00 to 09:00 JST")
    print("Database mode: READ ONLY | Source table: price_bars")
    print("Returns: close-to-close; only exact consecutive 5-minute bars are used")
    print("=" * 116)

    print("\n1) FIVE-PAIR RETURNS AT EACH OBSERVED TIMESTAMP")
    print("UTC TIME   JST TIME   AUD/JPY     EUR/JPY     EUR/USD     USD/JPY     AUD/USD   FOCUS")
    focus_opposite = []
    for ts in timestamps:
        vals = [returns[s].get(ts) for s in SYMBOLS]
        a, e = vals[0], vals[1]
        opposite = a is not None and e is not None and a * e < 0
        if opposite:
            focus_opposite.append((ts, a, e))
        utc_label = ts.strftime("%H:%M")
        jst_label = (ts + timedelta(hours=9)).strftime("%H:%M")
        flag = "OPPOSITE" if opposite else ""
        print(
            f"{utc_label:8s} {jst_label:8s} "
            + " ".join(f"{fmt(v):>11s}" for v in vals)
            + f" {flag}"
        )

    print("\n2) FOCUS-PAIR DIRECTION SUMMARY")
    valid_both = [
        (ts, returns[SYMBOLS[0]][ts], returns[SYMBOLS[1]][ts])
        for ts in sorted(set(returns[SYMBOLS[0]]) & set(returns[SYMBOLS[1]]))
        if START < ts <= END
    ]
    same = sum(1 for _, a, e in valid_both if a * e > 0)
    opposite = sum(1 for _, a, e in valid_both if a * e < 0)
    flat = len(valid_both) - same - opposite
    print(f"Shared AUD/JPY and EUR/JPY return timestamps: {len(valid_both)}")
    print(f"Same direction: {same}")
    print(f"Opposite direction: {opposite}")
    print(f"At least one exactly zero: {flat}")
    print("\nOpposite-direction timestamps (UTC / JST / AUD/JPY / EUR/JPY):")
    for ts, a, e in focus_opposite:
        jst = ts + timedelta(hours=9)
        print(f"{ts:%Y-%m-%d %H:%M} / {jst:%Y-%m-%d %H:%M} / {fmt(a)} / {fmt(e)}")

    print("\n3) PER-PAIR COVERAGE AND LARGEST ABSOLUTE FIVE-MINUTE MOVES")
    for symbol in SYMBOLS:
        items = [(ts, value) for ts, value in returns[symbol].items()
                 if START < ts <= END]
        largest = sorted(items, key=lambda item: abs(item[1]), reverse=True)[:5]
        print(f"\n{symbol}: {len(items)} valid returns")
        for ts, value in largest:
            print(f"  {ts:%H:%M} UTC / {(ts + timedelta(hours=9)):%H:%M} JST: {fmt(value)}")

    print("\n4) INTERPRETATION GUARDRAILS")
    print("- A return is calculated only when two valid bars are exactly five minutes apart.")
    print("- Missing bars are not bridged or filled.")
    print("- Opposite signs show direction disagreement, not which pair caused it.")
    print("- The table is descriptive; it does not establish an external cause.")
    print("- No data was written, updated, or deleted.")
    print("=" * 116)


if __name__ == "__main__":
    report()
