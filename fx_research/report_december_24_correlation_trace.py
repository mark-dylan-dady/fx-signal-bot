"""Read-only hourly and rolling-window correlation trace for Dec 24, 2026 UTC.

Run: python -m fx_research.report_december_24_correlation_trace
Reads price_bars only. No writes, updates, or deletes.
"""
import math
from datetime import datetime, timedelta, timezone
from itertools import combinations

from fx_research.db import get_connection

SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
FOCUS = ("AUD/JPY", "EUR/JPY")
START = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 24, 23, 55, tzinfo=timezone.utc)
INTERVAL = timedelta(minutes=5)
ROLLING_HOURS = 3
MIN_ROLLING_SAMPLES = 30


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
    xd = [x - xm for x in xs]
    yd = [y - ym for y in ys]
    xx = math.fsum(x * x for x in xd)
    yy = math.fsum(y * y for y in yd)
    if xx <= 0 or yy <= 0:
        return None
    r = math.fsum(x * y for x, y in zip(xd, yd)) / math.sqrt(xx * yy)
    return max(-1.0, min(1.0, r))


def load_returns():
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
            rows = cur.fetchall()

    closes = {s: {} for s in SYMBOLS}
    for ts, symbol, o, h, low, c in rows:
        if symbol in closes and valid_ohlc((o, h, low, c)):
            closes[symbol][ts] = float(c)

    returns = {s: {} for s in SYMBOLS}
    for symbol in SYMBOLS:
        ordered = sorted(closes[symbol].items())
        for (t0, c0), (t1, c1) in zip(ordered, ordered[1:]):
            if t1 - t0 == INTERVAL and c0 > 0:
                value = (c1 / c0 - 1.0) * 100.0
                if math.isfinite(value):
                    returns[symbol][t1] = value
    return returns


def shared_values(returns, first, second, start, end, days=None):
    shared = sorted(set(returns[first]) & set(returns[second]))
    if days is not None:
        shared = [ts for ts in shared if ts.date().isoformat() in days]
    shared = [ts for ts in shared if start <= ts < end]
    return ([returns[first][ts] for ts in shared],
            [returns[second][ts] for ts in shared], len(shared))


def fmt(value, digits=4):
    return f"{value:+.{digits}f}" if value is not None else "N/A"


def report():
    returns = load_returns()
    focus_name = f"{FOCUS[0]}-{FOCUS[1]}"
    print("=" * 108)
    print("PROJECT ORION: DECEMBER 24 CORRELATION TRACE")
    print("Target: AUD/JPY vs EUR/JPY | UTC | 5-minute close-to-close returns")
    print("Database mode: READ ONLY | Source table: price_bars")
    print("Baseline: same UTC window pooled across Dec 22 and Dec 23")
    print("=" * 108)

    print("\n1) FOCUS PAIR: HOURLY TRACE (12 expected observations/hour)")
    print("HOUR_UTC  N24   R24   N_BASE  R_BASE  DELTA")
    first, second = FOCUS
    for hour in range(24):
        lo = datetime(2026, 12, 24, hour, 0, tzinfo=timezone.utc)
        hi = lo + timedelta(hours=1)
        xs, ys, n = shared_values(returns, first, second, lo, hi)
        r24 = pearson(xs, ys) if n >= 2 else None
        bxs, bys = [], []
        for baseline_day in (22, 23):
            blo = datetime(2026, 12, baseline_day, hour, 0, tzinfo=timezone.utc)
            bhi = blo + timedelta(hours=1)
            bx, by, _ = shared_values(returns, first, second, blo, bhi)
            bxs.extend(bx)
            bys.extend(by)
        bn = len(bxs)
        rb = pearson(bxs, bys) if bn >= 30 else None
        delta = r24 - rb if r24 is not None and rb is not None else None
        print(f"{hour:02d}:00    {n:3d}  {fmt(r24):>7s} {bn:7d} {fmt(rb):>7s} {fmt(delta):>7s}")

    print("\n2) THREE-HOUR ROLLING WINDOWS: ALL TEN PAIR RELATIONSHIPS")
    print("Each window starts hourly and spans 3 hours. Dec 24 is compared with Dec 22-23")
    print("pooled over the same UTC hours. Correlations require >=30 shared returns.")
    print("PAIR                 WINDOW_UTC  N24  R24    N_BASE R_BASE  DELTA")
    pair_results = []
    for first, second in combinations(SYMBOLS, 2):
        pair = f"{first}-{second}"
        for hour in range(22):
            lo24 = datetime(2026, 12, 24, hour, 0, tzinfo=timezone.utc)
            hi24 = lo24 + timedelta(hours=ROLLING_HOURS)
            xs, ys, n = shared_values(returns, first, second, lo24, hi24)
            r24 = pearson(xs, ys) if n >= MIN_ROLLING_SAMPLES else None

            # Pool the matching UTC window from Dec 22 and Dec 23.
            bx, by = [], []
            for day in (22, 23):
                blo = datetime(2026, 12, day, hour, 0, tzinfo=timezone.utc)
                bhi = blo + timedelta(hours=ROLLING_HOURS)
                xday, yday, _ = shared_values(returns, first, second, blo, bhi)
                bx.extend(xday)
                by.extend(yday)
            bn = len(bx)
            rb = pearson(bx, by) if bn >= MIN_ROLLING_SAMPLES else None
            delta = r24 - rb if r24 is not None and rb is not None else None
            pair_results.append((pair, hour, n, r24, bn, rb, delta))
            if pair == focus_name or (r24 is not None and rb is not None and abs(delta) >= 0.25):
                print(f"{pair:20s} {hour:02d}:00-{hour+3:02d}:00 "
                      f"{n:3d} {fmt(r24):>7s} {bn:6d} {fmt(rb):>7s} {fmt(delta):>7s}")

    print("\n3) LARGEST ABSOLUTE 3-HOUR CORRELATION CHANGES")
    candidates = [x for x in pair_results if x[6] is not None]
    candidates.sort(key=lambda x: abs(x[6]), reverse=True)
    print("PAIR                 WINDOW_UTC  N24  R24    R_BASE  DELTA")
    for pair, hour, n, r24, bn, rb, delta in candidates[:15]:
        print(f"{pair:20s} {hour:02d}:00-{hour+3:02d}:00 "
              f"{n:3d} {fmt(r24):>7s} {fmt(rb):>7s} {fmt(delta):>7s}")

    print("\n4) INTERPRETATION GUARDRAILS")
    print("- Hourly correlations use about 12 observations and are exploratory only.")
    print("- Three-hour windows overlap; adjacent rows are not independent evidence.")
    print("- Baseline pools Dec 22 and Dec 23 at matching UTC hours; it is descriptive.")
    print("- Missing five-minute bars are not bridged; only exact consecutive bars form returns.")
    print("- Correlation change does not establish cause or statistical significance.")
    print("- Unequal coverage can bias results; missing bars do not imply market closure.")
    print("- No data was written, updated, or deleted.")
    print("=" * 108)


if __name__ == "__main__":
    report()
