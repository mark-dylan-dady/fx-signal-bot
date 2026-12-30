"""Read-only day-by-day and same-timestamp ORION comparison, 2026-12-22..25 UTC.

Run: python -m fx_research.report_december_22_25_daily_sync
Reads price_bars only. No writes, updates, or deletes.
"""
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import combinations

from fx_research.db import get_connection

SYMBOLS = ("AUD/JPY", "EUR/JPY", "EUR/USD", "USD/JPY", "AUD/USD")
START = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 25, 23, 55, tzinfo=timezone.utc)
INTERVAL = timedelta(minutes=5)
MOVE_THRESHOLD_PCT = 0.01
MIN_CORRELATION_SAMPLES = 30
DAYS = tuple((START + timedelta(days=i)).date().isoformat() for i in range(4))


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
    value = math.fsum(x * y for x, y in zip(xd, yd)) / math.sqrt(xx * yy)
    return max(-1.0, min(1.0, value))


def load_rows():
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
            cur.execute(query, (START, END, list(SYMBOLS)))
            return cur.fetchall()


def analyze(rows):
    bars = {s: {} for s in SYMBOLS}
    rejected = {s: defaultdict(int) for s in SYMBOLS}
    for ts, symbol, o, h, low, c in rows:
        if symbol not in bars:
            continue
        if not valid_ohlc((o, h, low, c)):
            rejected[symbol][ts.date().isoformat()] += 1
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


def day_times(mapping, day):
    return {ts: value for ts, value in mapping.items()
            if ts.date().isoformat() == day}


def fmt(value, digits=5):
    return f"{value:.{digits}f}" if value is not None else "N/A"


def report():
    bars, returns, rejected = analyze(load_rows())
    print("=" * 104)
    print("PROJECT ORION: DECEMBER 22-25 DAILY / SAME-TIMESTAMP COMPARISON")
    print("Window: 2026-12-22 00:00 through 2026-12-25 23:55 UTC")
    print("Database mode: READ ONLY | Source table: price_bars")
    print(f"Movement threshold: abs(return) >= {MOVE_THRESHOLD_PCT:.3f}% per 5 minutes")
    print("=" * 104)

    print("\n1) DAILY PAIR COVERAGE AND RETURN BEHAVIOR")
    print("DATE       PAIR      BARS RETURNS MEAN_ABS% STDDEV% MAX_ABS% REJECTED")
    for day in DAYS:
        for symbol in SYMBOLS:
            day_bars = day_times(bars[symbol], day)
            day_returns = list(day_times(returns[symbol], day).values())
            mean_abs = (math.fsum(abs(v) for v in day_returns) / len(day_returns)
                        if day_returns else None)
            if len(day_returns) > 1:
                mean = math.fsum(day_returns) / len(day_returns)
                std = math.sqrt(math.fsum((v - mean) ** 2 for v in day_returns)
                                / (len(day_returns) - 1))
            else:
                std = None
            max_abs = max((abs(v) for v in day_returns), default=None)
            print(f"{day} {symbol:8s} {len(day_bars):5d} {len(day_returns):7d} "
                  f"{fmt(mean_abs):>9s} {fmt(std):>8s} {fmt(max_abs):>9s} "
                  f"{rejected[symbol][day]:8d}")

    print("\n2) SAME-TIMESTAMP FIVE-PAIR MOVEMENT BY DAY")
    print("DAY        COMMON_N  5/5  4/5  3/5  2/5  1/5  >=3/5  >=3/5%")
    daily_common = {}
    for day in DAYS:
        common = sorted(set.intersection(*(set(returns[s]) for s in SYMBOLS)))
        common = [ts for ts in common if ts.date().isoformat() == day]
        daily_common[day] = common
        counts = [sum(abs(returns[s][ts]) >= MOVE_THRESHOLD_PCT for s in SYMBOLS)
                  for ts in common]
        n_at_least_3 = sum(n >= 3 for n in counts)
        pct = 100.0 * n_at_least_3 / len(common) if common else None
        bins = [sum(n == k for n in counts) for k in range(5, 0, -1)]
        print(f"{day} {len(common):9d} {bins[0]:4d} {bins[1]:4d} {bins[2]:4d} "
              f"{bins[3]:4d} {bins[4]:4d} {n_at_least_3:6d} "
              f"{fmt(pct, 2):>8s}")

    print("\n3) SAME-TIMESTAMP PAIR CORRELATION BY DAY")
    print("PAIR                 DAY        N      PEARSON_R")
    daily_corr = {}
    for first, second in combinations(SYMBOLS, 2):
        pair = f"{first}-{second}"
        daily_corr[pair] = {}
        for day in DAYS:
            common = sorted(set(day_times(returns[first], day))
                            & set(day_times(returns[second], day)))
            xs = [returns[first][ts] for ts in common]
            ys = [returns[second][ts] for ts in common]
            r = pearson(xs, ys) if len(common) >= MIN_CORRELATION_SAMPLES else None
            daily_corr[pair][day] = r
            label = f"{r:+.4f}" if r is not None else "N/A"
            print(f"{pair:20s} {day} {len(common):5d} {label:>13s}")

    print("\n4) CORRELATION CHANGE VS NORMAL-DAY BASELINE")
    print("Baseline is the arithmetic mean of the Dec 22 and Dec 23 daily correlations.")
    print("PAIR                 BASELINE_R  DEC24_R  DELTA24  DEC25_R  DELTA25")
    for first, second in combinations(SYMBOLS, 2):
        pair = f"{first}-{second}"
        r22, r23 = daily_corr[pair]["2026-12-22"], daily_corr[pair]["2026-12-23"]
        r24, r25 = daily_corr[pair]["2026-12-24"], daily_corr[pair]["2026-12-25"]
        baseline = ((r22 + r23) / 2.0) if r22 is not None and r23 is not None else None
        d24 = r24 - baseline if r24 is not None and baseline is not None else None
        d25 = r25 - baseline if r25 is not None and baseline is not None else None
        print(f"{pair:20s} {fmt(baseline, 4):>10s} {fmt(r24, 4):>8s} "
              f"{fmt(d24, 4):>8s} {fmt(r25, 4):>8s} {fmt(d25, 4):>8s}")

    print("\n5) UTC HOURLY SAME-TIMESTAMP COVERAGE / MOVEMENT")
    print("Only timestamps with valid returns for all five pairs are counted.")
    print("DAY        HOUR COMMON_N >=3_MOVED >=3_MOVED%")
    for day in DAYS:
        for hour in range(24):
            times = [ts for ts in daily_common[day] if ts.hour == hour]
            counts = [sum(abs(returns[s][ts]) >= MOVE_THRESHOLD_PCT for s in SYMBOLS)
                      for ts in times]
            moved = sum(n >= 3 for n in counts)
            pct = 100.0 * moved / len(times) if times else None
            if times:
                print(f"{day} {hour:02d}:00 {len(times):8d} {moved:9d} {fmt(pct, 2):>10s}")

    print("\n6) INTERPRETATION GUARDRAILS")
    print("- Each date is analyzed separately in UTC; no cross-day return is calculated.")
    print("- A return is accepted only across exact consecutive five-minute bars.")
    print("- Pair correlations use same-timestamp returns for that pair and date.")
    print(f"- Correlation is shown only with at least {MIN_CORRELATION_SAMPLES} samples and nonzero variance.")
    print("- Five-pair movement requires valid returns for all five pairs at the same timestamp.")
    print("- Hourly rows with no five-pair common timestamps are omitted, not treated as zero movement.")
    print("- Dec 22/23 baseline is descriptive; it is not a causal or statistical-significance test.")
    print("- Unequal coverage can bias comparisons; missing bars are not assumed to mean market closure.")
    print("- No data was written, updated, or deleted.")
    print("=" * 104)


if __name__ == "__main__":
    report()
