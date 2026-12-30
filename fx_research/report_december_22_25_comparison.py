"""Read-only comparison of ORION FX behavior, 2026-12-22 through 2026-12-25 UTC.

Run: python -m fx_research.report_december_22_25_comparison
Reads price_bars only. No writes, updates, or deletes.
"""
import math
from datetime import datetime, timedelta, timezone
from itertools import combinations

from fx_research.db import get_connection

SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
START = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 23, 55, tzinfo=timezone.utc)
INTERVAL = timedelta(minutes=5)
MOVE_THRESHOLD_PCT = 0.01
MIN_CORRELATION_SAMPLES = 30


def valid_ohlc(values):
    try:
        o, h, low, c = (float(v) for v in values)
    except (TypeError, ValueError):
        return False
    return (all(math.isfinite(v) and v > 0 for v in (o, h, low, c))
            and h >= low and h >= max(o, c) and low <= min(o, c))


def pearson(xs, ys):
    n = len(xs)
    if n < 2:
        return None
    xm, ym = math.fsum(xs) / n, math.fsum(ys) / n
    xd, yd = [x - xm for x in xs], [y - ym for y in ys]
    xx, yy = math.fsum(x*x for x in xd), math.fsum(y*y for y in yd)
    if xx <= 0 or yy <= 0:
        return None
    return max(-1.0, min(1.0, math.fsum(x*y for x, y in zip(xd, yd)) / math.sqrt(xx*yy)))


def load_rows():
    query = """
        SELECT timestamp, symbol, open, high, low, close
        FROM price_bars
        WHERE timestamp >= %s AND timestamp <= %s
          AND symbol = ANY(%s)
        ORDER BY symbol, timestamp
    """
    with get_connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        with conn.cursor() as cur:
            cur.execute(query, (START, END, list(SYMBOLS)))
            return cur.fetchall()


def analyze(rows):
    bars = {s: {} for s in SYMBOLS}
    rejected = {s: 0 for s in SYMBOLS}
    for ts, symbol, o, h, low, c in rows:
        if symbol not in bars:
            continue
        if not valid_ohlc((o, h, low, c)):
            rejected[symbol] += 1
            continue
        bars[symbol][ts] = float(c)

    returns = {s: {} for s in SYMBOLS}
    for symbol in SYMBOLS:
        ordered = sorted(bars[symbol].items())
        for (t0, c0), (t1, c1) in zip(ordered, ordered[1:]):
            if t1 - t0 == INTERVAL and c0 > 0:
                value = (c1 / c0 - 1.0) * 100.0
                if math.isfinite(value):
                    returns[symbol][t1] = value
    return bars, returns, rejected


def group_for(day):
    return "NORMAL (Dec 22-23)" if day in ("2026-12-22", "2026-12-23") else "HOLIDAY PERIOD (Dec 24-25)"


def report():
    bars, returns, rejected = analyze(load_rows())
    print("=" * 100)
    print("PROJECT ORION: DECEMBER 22-25 FX BEHAVIOR COMPARISON")
    print("Window: 2026-12-22 00:00 through 2026-12-25 23:55 UTC")
    print("Database mode: READ ONLY | Source table: price_bars")
    print("=" * 100)

    print("\nDAILY COVERAGE AND RETURN SUMMARY")
    print("DATE       PAIR      BARS  RETURNS  MEAN ABS %  STDDEV %  MAX ABS %  REJECTED")
    for day_offset in range(4):
        day = (START + timedelta(days=day_offset)).date().isoformat()
        lo = START + timedelta(days=day_offset)
        hi = lo + timedelta(days=1)
        for symbol in SYMBOLS:
            day_bars = [v for t, v in bars[symbol].items() if lo <= t < hi]
            day_returns = [v for t, v in returns[symbol].items() if lo <= t < hi]
            mean_abs = math.fsum(abs(v) for v in day_returns) / len(day_returns) if day_returns else None
            if len(day_returns) > 1:
                mean = math.fsum(day_returns) / len(day_returns)
                std = math.sqrt(math.fsum((v-mean)**2 for v in day_returns) / (len(day_returns)-1))
            else:
                std = None
            max_abs = max((abs(v) for v in day_returns), default=None)
            fmt = lambda x: f"{x:.5f}" if x is not None else "N/A"
            print(f"{day} {symbol:8s} {len(day_bars):5d} {len(day_returns):8d} "
                  f"{fmt(mean_abs):>11s} {fmt(std):>9s} {fmt(max_abs):>10s} {rejected[symbol]:8d}")

    print("\nFIVE-PAIR SIMULTANEOUS MOVEMENT")
    print(f"Movement threshold: absolute return >= {MOVE_THRESHOLD_PCT:.3f}% per pair per 5 minutes")
    for group, days in (("NORMAL (Dec 22-23)", {"2026-12-22", "2026-12-23"}),
                        ("HOLIDAY PERIOD (Dec 24-25)", {"2026-12-24", "2026-12-25"})):
        common = sorted(set.intersection(*(set(returns[s]) for s in SYMBOLS)))
        common = [t for t in common if t.date().isoformat() in days]
        counts = [sum(abs(returns[s][t]) >= MOVE_THRESHOLD_PCT for s in SYMBOLS) for t in common]
        print(f"{group}: all-five valid return timestamps={len(common)}")
        for n in range(5, 0, -1):
            print(f"  {n}/5 pairs moved above threshold: {sum(x == n for x in counts)} intervals")
        print(f"  at least 3/5 moved: {sum(x >= 3 for x in counts)} intervals")

    print("\nPAIRWISE SAME-TIME CORRELATION BY PERIOD")
    print("PAIR                    PERIOD                         N      PEARSON r")
    for first, second in combinations(SYMBOLS, 2):
        for group, days in (("NORMAL (Dec 22-23)", {"2026-12-22", "2026-12-23"}),
                            ("HOLIDAY (Dec 24-25)", {"2026-12-24", "2026-12-25"})):
            common = sorted(set(returns[first]) & set(returns[second]))
            common = [t for t in common if t.date().isoformat() in days]
            xs, ys = [returns[first][t] for t in common], [returns[second][t] for t in common]
            r = pearson(xs, ys) if len(common) >= MIN_CORRELATION_SAMPLES else None
            label = f"{r:+.4f}" if r is not None else "N/A (insufficient/undefined)"
            print(f"{first:8s}-{second:8s}  {group:29s} {len(common):5d}  {label}")

    print("\nINTERPRETATION GUARDRAILS")
    print("- Returns require exact consecutive five-minute bars; missing intervals are never bridged.")
    print("- Correlations use pairwise shared timestamps; N/A means fewer than 30 samples or zero variance.")
    print("- Simultaneous-movement counts require all five pairs to have valid returns at that timestamp.")
    print("- Daily summary is descriptive; differing coverage can bias period comparisons.")
    print("- Holiday-period results must not be interpreted as evidence of market closure or causation.")
    print("- No data was written, updated, or deleted.")
    print("=" * 100)


if __name__ == "__main__":
    report()
